r"""Tests of the library-metadata scripts (skills/library-metadata/scripts/) on the synthetic library, without network.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }231126$

Every service (arXiv, CrossRef, DataCite, OpenAlex) is replaced with recorded responses, and a test fails if a call
reaches the network. Tests that read PDF text need pypdf or pymupdf and are skipped without them.
"""
import contextlib
import csv
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endnote_fixture as fx  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "skills" / "library-metadata" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import libmeta as lm  # noqa: E402


def load(name):
    spec = importlib.util.spec_from_file_location(f"lm_{name}", SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


apply_mod, add_mod, lookup_mod = load("apply"), load("add"), load("lookup")
attach_mod, import_mod = load("attach"), load("import_pdfs")
enw_mod, check_mod = load("load_enw"), load("check_types")
calib = load("calibrate_types")
HAVE_PDF = bool(importlib.util.find_spec("pypdf") or importlib.util.find_spec("pymupdf"))
FILLER = ["The quick brown fox jumps over the lazy dog near the river bank today."] * 12
SICI = "10.1175/1520-0442(1993)006<0886:ETBOAA>2.0.CO;2"

ARTICLE = {"type": "journal-article", "title": ["A new paper on\n tidal <sub>flats</sub>"], "DOI": "10.9999/new.1",
           "author": [{"family": "Omega", "given": "Pat Q."}], "issued": {"date-parts": [[2015]]},
           "container-title": ["Journal of Tests"], "volume": "3", "issue": "2", "page": "1-9", "publisher": "Test Press"}
CHAPTER = {"type": "book-chapter", "title": ["4 Entropy in a box"], "DOI": "10.9999/ch.4",
           "author": [{"family": "Gamma", "given": "Dora"}], "issued": {"date-parts": [[None]]},
           "container-title": ["Series of Tests", "Book of Tests"], "publisher": "Test Press"}
DATACITE = {"doi": "10.5281/zenodo.123", "titles": [{"title": "A zenodo paper on dunes"}], "publicationYear": 2020,
            "creators": [{"familyName": "Sigma", "givenName": "Ray"}], "publisher": "Zenodo",
            "types": {"resourceTypeGeneral": "Text"}}
DATASET = {**DATACITE, "doi": "10.5281/zenodo.999", "titles": [{"title": "Dune heights"}],
           "types": {"resourceTypeGeneral": "Dataset"}}
ARXIV = {"author": "Alpha, Ann", "year": "2001", "title": "Heat transport in a model ocean", "secondary_title": "arXiv preprint",
         "volume": "", "number": "", "pages": "arXiv:2508.09353", "electronic_resource_number": "10.48550/arXiv.2508.09353",
         "publisher": "", "record_type": "preprint (arXiv)", "source": "arXiv"}
TYPES = {"journal-article": 0, "book-chapter": 7, "_evidence": "entries 1 and 2"}


@contextlib.contextmanager
def offline(crossref=None, datacite=None, openalex_work=None, arxiv=None, openalex=None, pdf_text=None, http_get=None):
    """Replace every service with recorded responses ({doi or id: record}); block the network."""
    def blocked(*a, **k):
        raise AssertionError(f"network call in a test: {a}")
    patches = [mock.patch.object(lm, "http_get", http_get or blocked),
               mock.patch.object(lm, "crossref", lambda d: (crossref or {}).get(lm.norm_doi(d))),
               mock.patch.object(lm, "datacite", lambda d: (datacite or {}).get(lm.norm_doi(d))),
               mock.patch.object(lm, "openalex_work", lambda d: (openalex_work or {}).get(lm.norm_doi(d))),
               mock.patch.object(lm, "arxiv", lambda i: (arxiv or {}).get(i)),
               mock.patch.object(lm, "openalex", lambda *a, **k: openalex or [])]
    if pdf_text is not None:
        patches.append(mock.patch.object(lm, "pdf_text", lambda *a, **k: pdf_text))
    with contextlib.ExitStack() as st:
        for p in patches:
            st.enter_context(p)
        yield


class Matching(unittest.TestCase):
    def test_check_pdf(self):
        f = {"author": "Alpha, Ann", "title": "Heat transport in a model ocean", "year": "2001"}
        self.assertTrue(lm.check_pdf("Heat transport in a model ocean by Ann Alpha", f, (2000, 2008))[0])
        ok, _, why = lm.check_pdf("Heat transport in a model ocean by Ann Beta", f)
        self.assertFalse(ok)
        self.assertIn("first author not found on the pages read", why)
        self.assertIn("title words not found on the pages read", lm.check_pdf("Alpha on something else", f)[2])
        self.assertIn("record year outside the window", lm.check_pdf("Heat transport model ocean Alpha", f, (2005, 2010))[2])

    def test_fields_from_crossref_clean_titles_and_keep_the_doi(self):
        a = lm.fields_from_crossref({**ARTICLE, "title": ["Rising CO<sub>2</sub> and\n tidal flats"], "DOI": SICI})
        self.assertEqual((a["title"], a["author"], a["year"], a["secondary_title"]),
                         ("Rising CO2 and tidal flats", "Omega, Pat Q.", "2015", "Journal of Tests"))
        self.assertEqual(a["electronic_resource_number"], SICI)
        self.assertEqual(a["source"], "CrossRef")
        c = lm.fields_from_crossref(CHAPTER)
        self.assertEqual((c["title"], c["secondary_title"], c["year"]), ("Entropy in a box", "Book of Tests", ""))

    def test_doi_forms(self):
        self.assertEqual(lm.norm_doi(" https://doi.org/" + SICI), SICI.lower())
        self.assertEqual(lm.doi_text("doi:" + SICI), SICI)
        self.assertEqual(lm.arxiv_id_from_doi("10.48550/ARXIV.2508.09353"), "2508.09353")
        self.assertIsNone(lm.arxiv_id_from_doi("10.5281/zenodo.123"))

    def test_record_for_doi_searches_widely_in_order(self):
        with offline(datacite={"10.5281/zenodo.123": DATACITE}):
            f, searched = lm.record_for_doi("10.5281/zenodo.123")
        self.assertEqual((f["source"], f["author"], f["year"], f["record_type"]), ("DataCite", "Sigma, Ray", "2020", "text"))
        self.assertEqual(searched, ["CrossRef by DOI", "DataCite by DOI"])
        with offline(arxiv={"2508.09353": ARXIV}):
            f, searched = lm.record_for_doi("10.48550/arXiv.2508.09353")
        self.assertEqual((f["source"], searched), ("arXiv", ["arXiv by DOI"]))
        work = {"doi": "https://doi.org/10.1/x", "title": "An OpenAlex work", "publication_year": 2019, "type": "article",
                "authorships": [{"author": {"display_name": "Kim Lee"}}], "biblio": {"first_page": "1", "last_page": "5"}}
        with offline(openalex_work={"10.1/x": work}):
            f, searched = lm.record_for_doi("10.1/x")
        self.assertEqual((f["source"], f["author"], f["pages"], f["electronic_resource_number"]), ("OpenAlex", "Lee, Kim", "1-5", "10.1/x"))
        with offline():
            f, searched = lm.record_for_doi("10.1/none")
        self.assertIsNone(f)
        self.assertEqual(searched, ["CrossRef by DOI", "DataCite by DOI", "OpenAlex by DOI"])

    def test_find_dois_in_text(self):
        text = (f"Cite as doi:10.9999/new.1. See (https://doi.org/10.1000/abc(12)3) and {SICI}, "
                "also 10.9999/NEW.1; and 10.5281/zenodo.123]")
        self.assertEqual(lm.find_dois(text), ["10.9999/new.1", "10.1000/abc(12)3", SICI, "10.5281/zenodo.123"])
        self.assertEqual(lm.find_dois("no identifier here"), [])

    def test_title_queries_try_single_lines_before_pairs(self):
        text = "1\nThis is the author-accepted manuscript\nFutures literacy through narrative\nAnn Alpha and Carl Beta\n"
        q = import_mod.queries_for(Path("no-such.pdf"), text)
        self.assertEqual(q[:3], ["This is the author-accepted manuscript", "Futures literacy through narrative",
                                 "Ann Alpha and Carl Beta"])
        self.assertIn("This is the author-accepted manuscript Futures literacy through narrative", q)
        self.assertLessEqual(len(q), import_mod.MAX_QUERIES)

    def test_record_types_map_to_endnote_types(self):
        for rt, name in (("journal-article", "Journal Article"), ("proceedings-article", "Conference Proceedings"),
                         ("preprint (arXiv)", "Electronic Article"), ("report", "Report"), ("dissertation", "Thesis"),
                         ("book", "Book"), ("edited-book", "Edited Book"), ("dataset", "Dataset"),
                         ("standard", "Standard"), ("book-chapter", "Book Section")):
            self.assertEqual(lm.type_name(rt), (name, ""))
        self.assertIsNone(lm.type_name("text")[0])
        self.assertEqual(lm.type_name("text", "Report")[0], "Report")
        self.assertIsNone(lm.type_name("report", "Conference Proceeding")[0])     # EndNote would make it a Book
        self.assertIsNone(lm.type_name("peer-review", "Report")[0])               # held back in any case
        self.assertTrue(all(n in lm.type_table()["types"] for n in lm.RECORD_TYPES.values()))

    def test_the_numbers_come_from_the_table_and_a_different_library_number_is_an_error(self):
        self.assertEqual([lm.entry_type(n) for n in ("Journal Article", "Conference Proceedings", "Electronic Book Section")],
                         [0, 3, 49])
        self.assertEqual(lm.entry_type("Book Section", TYPES), 7)
        with self.assertRaisesRegex(ValueError, "settle this first"):
            lm.entry_type("Book Section", {"book-chapter": 8})

    def test_every_column_of_the_tag_table_may_be_written(self):
        self.assertEqual(set(lm.type_table()["columns"].values()) - set(lm.load_helper().EDITABLE), set())

    def test_crossref_fields_of_the_new_types(self):
        base = {"DOI": "10.9999/x", "title": ["T"], "issued": {"date-parts": [[2020]]}, "publisher": "Depositor"}
        person = [{"family": "Rho", "given": "Di"}]
        t = lm.fields_from_crossref({**base, "type": "dissertation", "author": person, "degree": ["PhD"],
                                     "institution": [{"name": "Test University", "department": ["Physics"]}]})
        self.assertEqual((t["publisher"], t["secondary_title"], t["type_of_work"]), ("Test University", "Physics", "PhD"))
        r = lm.fields_from_crossref({**base, "type": "report", "institution": [{"name": "Test Agency"}]})
        self.assertEqual((r["author"], r["publisher"]), ("Test Agency,", "Test Agency"))
        e = lm.fields_from_crossref({**base, "type": "book", "editor": person, "ISBN": ["978-1"]})
        self.assertEqual((e["record_type"], e["author"], e["isbn"]), ("edited-book", "Rho, Di", "978-1"))
        q = lm.fields_from_crossref({**base, "type": "posted-content", "subtype": "preprint", "author": person})
        self.assertEqual(lm.type_name(q["record_type"])[0], "Electronic Article")
        self.assertIsNone(lm.type_name(lm.fields_from_crossref({**base, "type": "posted-content"})["record_type"])[0])
        g = lm.fields_from_crossref({**base, "type": "journal-article", "author": person + [{"name": "A Team"}]})
        self.assertEqual(g["author"], "Rho, Di")                # a group beside personal authors: as before

    def test_a_service_error_is_not_taken_as_no_record(self):
        for status in (429, 500):
            with mock.patch.object(lm, "http_get", lambda *a, **k: (status, b"")), mock.patch.object(lm.time, "sleep"):
                for call in (lm.crossref, lm.datacite, lm.openalex_work, lm.arxiv):
                    with self.assertRaisesRegex(lm.ServiceError, str(status)):
                        call("10.9999/x")
        with mock.patch.object(lm, "http_get", lambda *a, **k: (404, b"")), mock.patch.object(lm.time, "sleep"):
            self.assertEqual([c("10.9999/x") for c in (lm.crossref, lm.datacite, lm.openalex_work)], [None] * 3)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "proj"
        self.lib = fx.make_library(self.root)
        self.types = Path(self.tmp.name) / "types.json"
        self.types.write_text(json.dumps(TYPES), encoding="utf-8")
        self.el = lm.load_helper()

    def set_doi(self, ref_id, doi):
        self.el.update_refs(self.lib, self.root, {ref_id: {"electronic_resource_number": doi}})

    def log(self):
        f = self.root / "logs" / "changes.csv"
        if not f.exists():
            return []
        with open(f, encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh))

    def add(self, rows, **services):
        f = Path(self.tmp.name) / "list.csv"
        cols = ["doi", "record", "title", "pdf", "linked", "year_fallback", "note", "type"]
        with open(f, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            for r in rows:
                w.writerow({c: r.get(c, "") for c in cols})
        with offline(**services):
            code = add_mod.main(["--root", str(self.root), "--lib", str(self.lib), "--list", str(f), "--types",
                                 str(self.types), "--log", "logs"])
        with open(self.root / "logs" / "added.csv", encoding="utf-8-sig") as fh:
            return code, list(csv.DictReader(fh))


class Apply(Base):
    def run_apply(self, props):
        d = Path(self.tmp.name) / "props"
        d.mkdir(exist_ok=True)
        (d / "proposals.json").write_text(json.dumps(props), encoding="utf-8")
        with offline():
            return apply_mod.main(["--root", str(self.root), "--lib", str(self.lib), "--proposals", str(d), "--types",
                                   str(self.types), "--log", "logs"])

    def test_a_sici_doi_reaches_the_library_unchanged(self):
        props = {"3": {**lm.fields_from_crossref({**ARTICLE, "DOI": SICI, "title": ["Lapse rates without a file"],
                                                  "author": [{"family": "Delta", "given": "Eve"}]}), "_evidence": "ok"}}
        self.set_doi(3, "")
        self.assertEqual(self.run_apply(props), 0)
        self.assertEqual({r["id"]: r for r in self.el.read_refs(self.lib)}[3]["electronic_resource_number"], SICI)

    def test_an_equivalent_recorded_doi_keeps_its_form(self):
        self.set_doi(3, "https://doi.org/" + SICI)
        props = {"3": {**lm.fields_from_crossref({**ARTICLE, "DOI": SICI.lower(), "title": ["Lapse rates without a file"],
                                                  "author": [{"family": "Delta", "given": "Eve"}]}), "_evidence": "ok"}}
        self.run_apply(props)
        self.assertEqual({r["id"]: r for r in self.el.read_refs(self.lib)}[3]["electronic_resource_number"], "https://doi.org/" + SICI)
        self.assertFalse([r for r in self.log() if r["field"] == "electronic_resource_number" and r["ref_id"] == "3"])

    def test_the_series_of_a_standard_is_left_out_by_the_type_the_entry_ends_with(self):
        rec = {"title": "A standard", "secondary_title": "A series", "source": "CrossRef", "record_type": "standard",
               "_evidence": "ok"}
        self.run_apply({"2": rec, "3": rec})           # 2 is a Book Section and keeps its type; 3 becomes a Standard
        refs = {r["id"]: r for r in self.el.read_refs(self.lib)}
        self.assertEqual([(refs[i]["reference_type"], refs[i]["secondary_title"]) for i in (2, 3)],
                         [(7, "A series"), (47, "")])
        checks = {r["ref_id"]: r["after"] for r in self.log() if r["action"] == "check"}
        self.assertIn("not written: 'A series'", checks["3"])
        self.assertNotIn("not written", checks["2"])

    def test_the_type_changes_only_from_journal_article(self):
        rec = {"title": "A report", "source": "CrossRef", "record_type": "report", "_evidence": "ok"}
        self.run_apply({"2": rec, "3": rec, "1": {**rec, "record_type": "peer-review"}})
        refs = {r["id"]: r for r in self.el.read_refs(self.lib)}
        self.assertEqual([refs[i]["reference_type"] for i in (1, 2, 3)], [0, 7, 10])
        checks = {r["ref_id"]: r["after"] for r in self.log() if r["action"] == "check"}
        self.assertIn("entry type 7 kept (the record is a Report, 10)", checks["2"])
        self.assertIn("held back", checks["1"])

    def test_a_different_recorded_doi_is_flagged_and_nothing_written(self):
        before = {r["id"]: r for r in self.el.read_refs(self.lib)}[1]
        props = {"1": {**lm.fields_from_crossref({**ARTICLE, "DOI": "10.9999/other"}), "_evidence": "ok"}}
        self.run_apply(props)
        self.assertEqual({r["id"]: r for r in self.el.read_refs(self.lib)}[1], before)
        self.assertIn("flagged", [r["after"] for r in self.log() if r["action"] == "check"][0])

    def test_only_changed_fields_are_logged_with_one_summary_row_per_entry(self):
        same = {"author": "Gamma, Dora", "year": "1999", "title": "A chapter on entropy", "secondary_title": "Book of Tests",
                "record_type": "book-chapter", "source": "CrossRef", "_evidence": "ok"}
        changed = {"author": "Delta, Eve", "year": "2010", "title": "Lapse rates without a file", "volume": "12",
                   "electronic_resource_number": "10.1234/test.3", "record_type": "journal-article", "source": "CrossRef",
                   "_evidence": "ok"}
        self.run_apply({"2": same, "3": changed})
        rows = self.log()
        fields = [(r["ref_id"], r["field"]) for r in rows if r["action"] == "update"]
        self.assertEqual(fields, [("3", "volume")])
        checks = {r["ref_id"]: r["after"] for r in rows if r["action"] == "check"}
        self.assertEqual(set(checks), {"2", "3"})
        self.assertIn("fields changed: 0", checks["2"])
        self.assertIn("fields changed: 1", checks["3"])

    def test_the_arxiv_year_rule_is_named(self):
        props = {"3": {**ARXIV, "author": "Delta, Eve", "title": "Lapse rates without a file", "year": "2011",
                       "electronic_resource_number": "", "_evidence": "ok"}}
        self.run_apply(props)
        self.assertEqual({r["id"]: r for r in self.el.read_refs(self.lib)}[3]["year"], "2010")
        self.assertIn("entry year 2010 kept (arXiv year 2011", [r["after"] for r in self.log() if r["action"] == "check"][0])


class Add(Base):
    def test_rows_without_a_pdf(self):
        code, log = self.add([{"doi": "10.9999/new.1", "note": "from record R1"},
                              {"doi": "10.9999/ch.4", "year_fallback": "2005", "note": "year of the book"},
                              {"doi": "10.1234/test.1"},
                              {"doi": "10.9999/new.1x", "title": "Something quite different"},
                              {"doi": "10.9999/none"},
                              {"doi": "10.5281/zenodo.123"},
                              {"doi": "10.5281/zenodo.999"}],
                             crossref={"10.9999/new.1": ARTICLE, "10.9999/ch.4": CHAPTER, "10.9999/new.1x": ARTICLE},
                             datacite={"10.5281/zenodo.123": DATACITE, "10.5281/zenodo.999": DATASET})
        self.assertEqual(code, 0)
        self.assertEqual([r["new_id"] for r in log], ["5", "6", "", "", "", "", "7"])
        self.assertIn("already in the library as entry 1", log[2]["check_or_reason"])
        self.assertIn("title similarity", log[3]["check_or_reason"])
        self.assertIn("searched: CrossRef by DOI, DataCite by DOI, OpenAlex by DOI", log[4]["check_or_reason"])
        self.assertIn("record type text: name the EndNote type", log[5]["check_or_reason"])
        self.assertIn("type Dataset (48, from import)", log[6]["check_or_reason"])
        refs = {r["id"]: r for r in self.el.read_refs(self.lib)}
        self.assertEqual((refs[5]["notes"], refs[5]["reference_type"]), ("from record R1", 0))
        self.assertEqual((refs[6]["reference_type"], refs[6]["year"], refs[6]["secondary_title"]), (7, "2005", "Book of Tests"))
        self.assertEqual((refs[7]["author"], refs[7]["reference_type"]), ("Sigma, Ray", 48))
        self.assertIn("year_fallback", log[1]["check_or_reason"])
        self.assertTrue(any(r["source"].startswith("DataCite 10.5281/zenodo.999") for r in self.log()))

    def test_the_series_of_a_standard_is_not_written_as_its_section_title(self):
        std = {**ARTICLE, "type": "standard", "container-title": ["A series"]}
        rep = {**ARTICLE, "type": "report", "DOI": "10.9999/rep", "title": ["A report"], "container-title": ["A series"]}
        _, log = self.add([{"doi": "10.9999/new.1"}, {"doi": "10.9999/rep"}],
                          crossref={"10.9999/new.1": std, "10.9999/rep": rep})
        refs = {r["id"]: r for r in self.el.read_refs(self.lib)}
        self.assertEqual([(refs[i]["reference_type"], refs[i]["secondary_title"]) for i in (5, 6)],
                         [(47, ""), (10, "A series")])
        self.assertIn("not written: 'A series'", log[0]["check_or_reason"])
        self.assertNotIn("not written", log[1]["check_or_reason"])

    def test_the_type_column_and_a_service_error(self):
        _, log = self.add([{"doi": "10.5281/zenodo.123", "type": "Report"}, {"doi": "10.5281/zenodo.999", "type": "Reprot"}],
                          datacite={"10.5281/zenodo.123": DATACITE, "10.5281/zenodo.999": DATASET})
        self.assertEqual([r["new_id"] for r in log], ["5", ""])
        self.assertIn("'Reprot' is not the name of an EndNote type", log[1]["check_or_reason"])
        self.assertEqual({r["id"]: r for r in self.el.read_refs(self.lib)}[5]["reference_type"], 10)

        def busy(doi):
            raise lm.ServiceError("CrossRef answered 429")
        with mock.patch.object(add_mod.lm, "record_for_doi", busy):
            _, log = self.add([{"doi": "10.9999/new.1"}])
        self.assertIn("ServiceError: CrossRef answered 429", log[-1]["check_or_reason"])

    @unittest.skipUnless(HAVE_PDF, "needs pypdf or pymupdf")
    def test_two_papers_with_the_same_pdf_name_keep_their_own_pdf(self):
        title = "A very long shared title about tidal flats and coastal marshes part "
        recs, rows, size = {}, [], {}
        for part in ("one", "two"):
            f = Path(self.tmp.name) / f"{part}.pdf"
            fx.make_pdf(f, [title + part, "Pat Omega", "x" * (10 if part == "one" else 60)] + FILLER)
            doi = f"10.9999/{part}"
            recs[doi] = {**ARTICLE, "DOI": doi, "title": [title + part]}
            rows.append({"doi": doi, "pdf": f"file:{f}"})
            size[title + part] = f.read_bytes()
        _, log = self.add(rows, crossref=recs)
        self.assertEqual([r["new_id"] for r in log], ["5", "6"])
        refs = {r["id"]: r for r in self.el.read_refs(self.lib)}
        self.assertEqual(Path(refs[5]["files"][0]).name, Path(refs[6]["files"][0]).name)     # the names do clash
        for i in (5, 6):
            got = (self.el.paths(self.lib)[1] / "PDF" / refs[i]["files"][0]).read_bytes()
            self.assertEqual(got, size[refs[i]["title"]])

    def test_a_doi_recorded_with_a_prefix_is_a_duplicate(self):
        self.set_doi(3, "https://doi.org/10.9999/NEW.1")
        code, log = self.add([{"doi": "10.9999/new.1"}], crossref={"10.9999/new.1": ARTICLE})
        self.assertIn("already in the library as entry 3", log[0]["check_or_reason"])

    @unittest.skipUnless(HAVE_PDF, "needs pypdf or pymupdf")
    def test_pdf_checks(self):
        good = Path(self.tmp.name) / "good.pdf"
        fx.make_pdf(good, ["A new paper on tidal flats", "Pat Omega"] + FILLER)
        scan = Path(self.tmp.name) / "scan.pdf"
        fx.make_pdf(scan, None)
        other = {**ARTICLE, "DOI": "10.9999/new.2", "title": ["A second paper on dunes"]}
        third = {**ARTICLE, "DOI": "10.9999/new.3", "title": ["A third paper on marshes"]}
        code, log = self.add([{"doi": "10.9999/new.1", "pdf": f"file:{good}"},
                              {"doi": "10.9999/new.2", "pdf": f"file:{scan}"},
                              {"doi": "10.9999/new.3", "pdf": f"file:{scan}", "linked": "yes"}],
                             crossref={"10.9999/new.1": ARTICLE, "10.9999/new.2": other, "10.9999/new.3": third})
        self.assertEqual([r["new_id"] for r in log], ["5", "", "6"])
        self.assertIn("not linked", log[1]["check_or_reason"])
        self.assertIn("accepted: linked", log[2]["check_or_reason"])
        refs = {r["id"]: r for r in self.el.read_refs(self.lib)}
        self.assertTrue(refs[5]["files"][0].endswith("/Omega2015_a-new-paper-on-tidal-flats.pdf"))
        self.assertTrue(good.is_file())

    @unittest.skipUnless(HAVE_PDF, "needs pypdf or pymupdf")
    def test_a_held_entry_without_a_pdf_gets_it_attached_in_one_batch(self):
        good = Path(self.tmp.name) / "delta.pdf"
        fx.make_pdf(good, ["Lapse rates without a file", "Eve Delta"] + FILLER)
        new = Path(self.tmp.name) / "omega.pdf"
        fx.make_pdf(new, ["A new paper on tidal flats", "Pat Omega"] + FILLER)
        code, log = self.add([{"doi": "10.1234/test.3", "pdf": f"file:{good}"},
                              {"doi": "10.1234/test.1", "pdf": f"file:{good}"},
                              {"doi": "10.9999/new.1", "pdf": f"file:{new}"},
                              {"doi": "https://doi.org/10.9999/NEW.1"}],
                             crossref={"10.9999/new.1": ARTICLE})
        self.assertEqual(code, 0)
        self.assertIn("PDF attached to entry 3", log[0]["check_or_reason"])
        self.assertIn("entry 1 (active, with a PDF): not added", log[1]["check_or_reason"])
        self.assertEqual(log[2]["new_id"], "5")
        self.assertIn("already in this list (row 4)", log[3]["check_or_reason"])
        refs = {r["id"]: r for r in self.el.read_refs(self.lib)}
        self.assertEqual(len(refs[3]["files"]), 1)
        self.assertEqual(len(list(self.el.backup_root(self.lib).iterdir())), 1)

    @unittest.skipUnless(HAVE_PDF, "needs pypdf or pymupdf")
    def test_an_open_access_download_that_fails_the_check_is_kept_as_pending(self):
        wrong = Path(self.tmp.name) / "wrong.pdf"
        fx.make_pdf(wrong, ["Something else entirely", "Zed Other"] + FILLER)
        work = {"doi": "https://doi.org/10.9999/new.1", "best_oa_location": {"pdf_url": "https://example.org/x.pdf"}}
        code, log = self.add([{"doi": "10.9999/new.1", "pdf": "oa"}], crossref={"10.9999/new.1": ARTICLE},
                             openalex_work={"10.9999/new.1": work}, http_get=lambda url, **k: (200, wrong.read_bytes()))
        self.assertIn("PDF does not match the record", log[0]["check_or_reason"])
        self.assertIn("kept in sources/library-pending/", log[0]["pdf_source"])
        pending = self.root / "sources" / "library-pending"
        self.assertEqual(len(list(pending.glob("*.pdf"))), 1)
        with open(pending / "pending.csv", encoding="utf-8-sig") as fh:
            self.assertEqual(list(csv.DictReader(fh))[0]["doi"], "10.9999/new.1")
        self.assertEqual(len(self.el.read_refs(self.lib)), 3)

    def test_a_locked_library_is_refused(self):
        import sqlite3
        holder = sqlite3.connect(str(self.lib), timeout=1)
        holder.execute("begin exclusive")
        try:
            f = Path(self.tmp.name) / "l.csv"
            f.write_text("doi\n10.9999/new.1\n", encoding="utf-8")
            with offline():
                code = add_mod.main(["--root", str(self.root), "--lib", str(self.lib), "--list", str(f), "--types",
                                     str(self.types), "--log", "logs"])
        finally:
            holder.rollback()
            holder.close()
        self.assertEqual(code, 1)


@unittest.skipUnless(HAVE_PDF, "needs pypdf or pymupdf")
class Attach(Base):
    def run_attach(self, rows):
        f = Path(self.tmp.name) / "attach.csv"
        with open(f, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["id", "pdf", "linked"])
            w.writeheader()
            w.writerows(rows)
        with offline():
            code = attach_mod.main(["--root", str(self.root), "--lib", str(self.lib), "--list", str(f), "--log", "logs"])
        with open(self.root / "logs" / "attached.csv", encoding="utf-8-sig") as fh:
            return code, list(csv.DictReader(fh))

    def test_attach_checks_the_pdf_against_the_entry(self):
        good = Path(self.tmp.name) / "delta.pdf"
        fx.make_pdf(good, ["Lapse rates without a file", "Eve Delta"] + FILLER)
        bad = Path(self.tmp.name) / "other.pdf"
        fx.make_pdf(bad, ["Unrelated work", "Someone Else"] + FILLER)
        code, log = self.run_attach([{"id": "3", "pdf": f"file:{bad}"}, {"id": "3", "pdf": f"file:{good}"},
                                     {"id": "1", "pdf": f"file:{good}"}, {"id": "4", "pdf": f"file:{good}"},
                                     {"id": "99", "pdf": f"file:{good}"}])
        self.assertEqual(code, 0)
        reasons = [r["check_or_reason"] for r in log]
        self.assertIn("PDF does not match the record", reasons[0])
        self.assertTrue(reasons[1].startswith("attached"))
        self.assertIn("already has a linked PDF", reasons[2])
        self.assertIn("in the trash", reasons[3])
        self.assertIn("no such entry", reasons[4])
        refs = {r["id"]: r for r in self.el.read_refs(self.lib)}
        self.assertEqual(len(refs[3]["files"]), 1)
        self.assertTrue(bad.is_file() and good.is_file())
        self.assertEqual(self.el.check(self.lib), "ok")


@unittest.skipUnless(HAVE_PDF, "needs pypdf or pymupdf")
class ImportPdfs(Base):
    def test_a_folder_of_pdfs_is_identified_or_reported(self):
        folder = Path(self.tmp.name) / "given"
        fx.make_pdf(folder / "a.pdf", ["A new paper on tidal flats", "Pat Omega", "doi:10.9999/new.1"] + FILLER)
        fx.make_pdf(folder / "b.pdf", ["A short page", "Ann Alpha"])
        shutil_src = self.root / "sources" / "references" / "Test Library.Data" / "PDF" / "1111111111" / "Alpha2001_heat-transport.pdf"
        (folder / "c.pdf").write_bytes(shutil_src.read_bytes())
        fx.make_pdf(folder / "d.pdf", None)
        fx.make_pdf(folder / "e.pdf", ["A zenodo paper on dunes", "Ray Sigma"] + FILLER)
        cand = [{"doi": "https://doi.org/10.5281/zenodo.123", "title": "A zenodo paper on dunes"}]
        out = Path(self.tmp.name) / "imp"
        with offline(crossref={"10.9999/new.1": ARTICLE}, datacite={"10.5281/zenodo.123": DATACITE}, openalex=cand):
            code = import_mod.main(["--root", str(self.root), "--lib", str(self.lib), "--folder", str(folder),
                                    "--out", str(out)])
        self.assertEqual(code, 0)
        with open(out / "import_list.csv", encoding="utf-8-sig") as fh:
            listed = {r["record"]: r for r in csv.DictReader(fh)}
        with open(out / "unresolved.csv", encoding="utf-8-sig") as fh:
            unresolved = {r["file"]: r["reason"] for r in csv.DictReader(fh)}
        self.assertEqual(set(listed), {"a.pdf", "e.pdf"})
        self.assertEqual(listed["a.pdf"]["doi"], "10.9999/new.1")
        self.assertIn("printed on the PDF", listed["a.pdf"]["found_by"])
        self.assertIn("OpenAlex title search; record from DataCite", listed["e.pdf"]["found_by"])
        self.assertIn("searched: CrossRef by DOI", listed["a.pdf"]["found_by"])
        self.assertTrue(listed["a.pdf"]["pdf"].startswith("file:"))
        self.assertIn("no text layer", unresolved["b.pdf"])
        self.assertIn("already linked to entry 1", unresolved["c.pdf"])
        self.assertIn("already linked to entry 2", unresolved["d.pdf"])   # the same blank page as entry 2
        self.assertEqual(len(self.el.read_refs(self.lib)), 3)
        code, log = self.add([{k: v for k, v in listed["a.pdf"].items() if k != "found_by"}],
                             crossref={"10.9999/new.1": ARTICLE})
        self.assertEqual(log[0]["new_id"], "5")


class LoadEnw(Base):
    THESIS = ("%0 Thesis\n%A Rho, Di\n%T Waves on a shelf\n%D 1990\n%I Test University\n%9 PhD\n%Z A note\n"
              "%K waves\n%K read:full; shelf\n%> file://x.pdf\n%X An abstract\nthat wraps\n\nafter a blank line\n")

    def load(self, text, pdfs=None):
        f = Path(self.tmp.name) / "c.enw"
        f.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        args = ["--root", str(self.root), "--lib", str(self.lib), "--enw", str(f), "--log", "logs"]
        if pdfs:
            g = Path(self.tmp.name) / "pdfs.csv"
            g.write_text("record,pdf\n" + "".join(f"{n},{src}\n" for n, src in pdfs), encoding="utf-8")
            args += ["--pdfs", str(g)]
        with offline():
            code = enw_mod.main(args)
        out = self.root / "logs" / "added.csv"
        if not out.exists():
            return code, []
        with open(out, encoding="utf-8-sig") as fh:
            return code, list(csv.DictReader(fh))

    def test_a_thesis_without_a_doi_is_loaded_and_what_is_left_out_is_named(self):
        code, log = self.load(self.THESIS)
        self.assertEqual((code, [r["new_id"] for r in log]), (0, ["5"]))
        r = {x["id"]: x for x in self.el.read_refs(self.lib)}[5]
        self.assertEqual([r[k] for k in ("reference_type", "author", "year", "publisher", "type_of_work", "notes", "keywords")],
                         [2, "Rho, Di", "1990", "Test University", "PhD", "A note", "waves\rshelf"])
        self.assertEqual(r["abstract"], "An abstract that wraps after a blank line")
        self.assertIn("keyword 'read:full'", log[0]["check_or_reason"])     # reading depth never comes from a file
        self.assertIn("%>", log[0]["check_or_reason"])
        self.assertTrue(any("not checked against a service" in x["source"] for x in self.log()))
        self.assertEqual(self.el.check(self.lib), "ok")

    def test_records_that_are_not_added(self):
        _, log = self.load("%0 Conference Proceeding\n%T One\n\n%T Two has no type\n\n%0 Report\n%A A, B\n\n"
                           "%0 Report\n%T Four\n%T Five\n\n%0 Journal Article\n%T Six\n%J X\n%B Y\n\n"
                           "%0 Journal Article\n%T Other\n%R https://doi.org/10.1234/TEST.1\n\n"
                           "%0 Report\n%T Same\n\n%0 Book\n%T Same\n")
        want = ["not the name of an EndNote type", "no %0", "no title", "%T given more than once",
                "different values for secondary_title", "already in the library as entry 1", "no year in the file",
                "already in this list (row 7)"]
        self.assertEqual(len(log), len(want))
        for r, text in zip(log, want):
            self.assertIn(text, r["check_or_reason"])
        self.assertEqual([r["new_id"] for r in log if r["new_id"]], ["5"])

    def test_a_tag_endnote_drops_for_the_type_is_not_loaded(self):
        _, log = self.load("%0 Thesis\n%T T\n%D 2000\n%J A journal\n%E Ed, A\n")
        self.assertIn("not loaded: %J, %E", log[0]["check_or_reason"])
        r = {x["id"]: x for x in self.el.read_refs(self.lib)}[5]
        self.assertEqual((r["secondary_title"], r["secondary_author"]), ("", ""))

    def test_unusable_input_writes_nothing(self):
        self.assertEqual(self.load("no tag here\n")[0], 2)
        self.assertEqual(self.load("%0 Book\n%T Caf\u00e9\n".encode("latin-1"))[0], 2)
        self.assertEqual(self.load(self.THESIS, [(2, "oa")])[0], 2)
        self.assertEqual(len(self.el.read_refs(self.lib)), 3)

    @unittest.skipUnless(HAVE_PDF, "needs pypdf or pymupdf")
    def test_pdfs_are_checked_against_the_record(self):
        good, bad = Path(self.tmp.name) / "g.pdf", Path(self.tmp.name) / "b.pdf"
        fx.make_pdf(good, ["Waves on a shelf", "Di Rho"] + FILLER)
        fx.make_pdf(bad, ["Something else", "Nobody"] + FILLER)
        _, log = self.load(self.THESIS, [(1, f"file:{bad}")])
        self.assertIn("PDF does not match", log[-1]["check_or_reason"])
        _, log = self.load(self.THESIS, [(1, f"file:{good}")])
        self.assertEqual(log[-1]["new_id"], "5")
        self.assertEqual(len({x["id"]: x for x in self.el.read_refs(self.lib)}[5]["files"]), 1)


class CheckTypes(Base):
    def test_each_outcome_is_its_own_status_and_nothing_is_written(self):
        before = self.el._digest(self.lib)
        out = Path(self.tmp.name) / "chk"
        with offline(crossref={"10.1234/test.1": ARTICLE, "10.1234/test.3": {**ARTICLE, "type": "report"}}):
            self.assertEqual(check_mod.main(["--root", str(self.root), "--lib", str(self.lib), "--out", str(out)]), 0)
            self.assertEqual(check_mod.check("")[0], "no DOI")
            self.assertEqual(check_mod.check("10.1/none")[0], "not found")
        with open(out / "type_check.csv", encoding="utf-8-sig") as fh:
            rows = {r["id"]: r for r in csv.DictReader(fh)}
        self.assertEqual({i: (r["status"], r["endnote_type"]) for i, r in rows.items()},
                         {"1": ("match", "Journal Article"), "3": ("mismatch", "Report")})
        self.assertEqual(self.el._digest(self.lib), before)
        with mock.patch.object(check_mod.lm, "record_for_doi", side_effect=lm.ServiceError("CrossRef answered 429")):
            self.assertEqual(check_mod.check("10.1/x")[0], "error")


class CalibrateTypes(Base):
    """The type numbers and tag columns read from a test import, built here as EndNote was seen to write it."""
    def build(self, numbers=None, manual=(), overrides=None):
        numbers = {**{t: 100 + i for i, t in enumerate(calib.TYPES)}, **(numbers or {})}
        c = self.el.connect(self.lib, write=True)
        try:
            for t, n in numbers.items():
                col = (overrides or {}).get(t, "publisher")
                c.execute(f"insert into refs (reference_type, title, secondary_title, {col}) values (?,?,?,?)",
                          (n, t, "zqBq", "zqIq"))
                c.execute("insert into refs (reference_type, title) values (?,?)", (n, t + " [J]"))
                c.execute("insert into refs (reference_type, title, year) values (?,?,?)", (n, t + " [D]", "1987"))
            for title, n in manual:
                c.execute("insert into refs (reference_type, title) values (?,?)", (n, title))
        finally:
            c.close()

    def read(self):
        out = Path(self.tmp.name) / "types.json"
        with contextlib.redirect_stdout(io.StringIO()):
            code = calib.main(["read", "--lib", str(self.lib), "--out", str(out)])
        return code, json.loads(out.read_text(encoding="utf-8"))

    def test_every_type_is_resolved_with_one_column_per_tag(self):
        self.build()
        code, d = self.read()
        self.assertEqual((code, len(d["types"]), d["unresolved"]), (0, len(calib.TYPES), {}))
        self.assertEqual(d["columns"], {"%B": "secondary_title", "%D": "year", "%I": "publisher"})

    def test_a_shared_number_is_left_out_until_manual_entries_confirm_it(self):
        self.build({"Electronic Book": 29, "Electronic Book Section": 29})
        code, d = self.read()
        self.assertEqual((code, set(d["unresolved"])), (1, {"Electronic Book", "Electronic Book Section"}))
        self.assertFalse(set(d["unresolved"]) & set(d["types"]))

    def test_a_manual_entry_overrides_the_number_the_import_gave(self):
        self.build({"Electronic Book": 29, "Electronic Book Section": 29},
                   [("Manual: Electronic Book", 29), ("Manual: Electronic Book Section", 49)])
        code, d = self.read()
        self.assertEqual(code, 0)
        self.assertEqual(d["types"]["Electronic Book"], {"id": 29, "source": "manual entry", "imports": ["%B", "%D", "%I"]})
        self.assertEqual(d["types"]["Electronic Book Section"], {"id": 49, "source": "manual entry", "imports": None})
        self.assertEqual(d["types"]["Map"]["source"], "import")

    def test_manual_entries_that_disagree_and_a_tag_in_two_columns_are_unresolved(self):
        self.build(manual=[("Manual: Map", 11), ("Manual: Map", 12)], overrides={"Report": "volume"})
        code, d = self.read()
        self.assertEqual((code, set(d["unresolved"])), (1, {"Map", "%I"}))
        self.assertNotIn("Map", d["types"])
        self.assertNotIn("%I", d["columns"])

    def test_the_import_files_hold_two_records_per_type_and_one_year_per_type(self):
        f = Path(self.tmp.name) / "t.enw"
        self.assertEqual(calib.write_enw(f), 2 * len(calib.TYPES))
        self.assertEqual(f.read_bytes().count(b"%0 "), 2 * len(calib.TYPES))
        self.assertEqual(calib.write_probe(f), len(calib.TYPES) + 2 * len(calib.PROBES))
        self.assertEqual(f.read_bytes().count(b"%D 1987"), len(calib.TYPES))


class Lookup(Base):
    TEXT = "Heat transport in a model ocean\nAnn Alpha and Carl Beta\n" + " ".join(FILLER)
    RECORD = {**ARTICLE, "DOI": "10.1234/test.1", "title": ["Heat transport in a model ocean"],
              "author": [{"family": "Alpha", "given": "Ann"}], "issued": {"date-parts": [[2001]]}}

    def run_lookup(self, ids, **services):
        out = Path(self.tmp.name) / "out"
        with offline(pdf_text=self.TEXT, **services):
            code = lookup_mod.main(["--root", str(self.root), "--lib", str(self.lib), "--out", str(out), "--ids", ids])
        self.assertEqual(code, 0)
        with open(out / "proposals.csv", encoding="utf-8-sig") as fh:
            rows = {r["ref_id"]: r for r in csv.DictReader(fh)}
        return rows, json.loads((out / "proposals.json").read_text(encoding="utf-8"))

    def test_verified_and_flagged(self):
        rows, props = self.run_lookup("1,3", crossref={"10.1234/test.1": self.RECORD})
        self.assertEqual(rows["1"]["status"], "verified")
        self.assertEqual(rows["1"]["searched"], "CrossRef by DOI")
        self.assertEqual(rows["3"]["status"], "flag")
        self.assertIn("no linked PDF", rows["3"]["reasons"])
        self.assertEqual(list(props), ["1"])
        self.assertEqual(self.el.read_refs(self.lib)[0]["title"], "Heat transport in a model ocean")

    def test_an_arxiv_doi_is_verified_from_arxiv_with_the_year_noted(self):
        self.set_doi(1, "10.48550/arXiv.2508.09353")
        self.el.update_refs(self.lib, self.root, {1: {"year": "2002"}})
        rows, props = self.run_lookup("1", arxiv={"2508.09353": ARXIV})
        self.assertEqual((rows["1"]["status"], rows["1"]["record_source"], rows["1"]["searched"]), ("verified", "arXiv", "arXiv by DOI"))
        self.assertIn("arXiv year 2001, entry year 2002; apply.py keeps the entry year", rows["1"]["notes"])

    def test_an_unknown_doi_goes_on_to_the_title_search_and_names_the_sources(self):
        self.set_doi(1, "10.5281/zenodo.404")
        rows, _ = self.run_lookup("1")
        self.assertEqual(rows["1"]["status"], "flag")
        self.assertIn("no record found (searched: CrossRef by DOI, DataCite by DOI, OpenAlex by DOI, OpenAlex by title)",
                      rows["1"]["reasons"])
        self.assertNotIn("arXiv", rows["1"]["reasons"])

    def test_a_record_found_by_title_with_another_doi_is_flagged(self):
        self.set_doi(1, "10.5281/zenodo.404")
        cand = [{"doi": "https://doi.org/10.1234/real", "title": "Heat transport in a model ocean"}]
        rows, props = self.run_lookup("1", openalex=cand, crossref={"10.1234/real": {**self.RECORD, "DOI": "10.1234/real"}})
        self.assertEqual(rows["1"]["status"], "flag")
        self.assertIn("has DOI 10.1234/real; the entry holds 10.5281/zenodo.404", rows["1"]["reasons"])
        self.assertEqual(props, {})

    def test_duplicates_flag_active_entries_and_note_trashed_ones(self):
        self.set_doi(4, "https://doi.org/10.1234/TEST.1")
        rows, _ = self.run_lookup("1", crossref={"10.1234/test.1": self.RECORD})
        self.assertEqual(rows["1"]["status"], "verified")
        self.assertIn("a copy with the same DOI is in the trash (entry 4)", rows["1"]["notes"])
        self.set_doi(3, "10.1234/test.1")
        rows, _ = self.run_lookup("1", crossref={"10.1234/test.1": self.RECORD})
        self.assertEqual(rows["1"]["status"], "flag")
        self.assertIn("active entry 3 holds the same DOI", rows["1"]["reasons"])


class Helper(Base):
    def test_unchanged_fields_are_not_written_stamped_or_logged(self):
        def stamp():
            with contextlib.closing(self.el.connect(self.lib)) as c:
                return c.execute("select value from misc where code=22 and subcode=0").fetchone()[0]

        before = stamp()
        rows = self.el.update_refs(self.lib, self.root, {1: {"title": "Heat transport in a model ocean", "year": "2001"}},
                                   log_dir=self.root / "logs")
        self.assertEqual((rows, stamp(), self.log()), ([], before, []))
        self.assertFalse(self.el.backup_root(self.lib).exists())
        rows = self.el.update_refs(self.lib, self.root, {1: {"title": "Heat transport in a model ocean", "year": "2002"}},
                                   log_dir=self.root / "logs")
        self.assertEqual([r["field"] for r in rows], ["year"])
        self.assertEqual([r["field"] for r in self.log()], ["year"])


if __name__ == "__main__":
    unittest.main()
