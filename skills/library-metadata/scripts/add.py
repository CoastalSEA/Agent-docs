r"""Add papers to a project EndNote library from a list of DOIs, with or without a PDF, through the shared helper.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }291126$

Usage: add.py --lib <library .enl> --list F --log <folder> [--types F] [--ocr-dir D] [--baseline] [--root <project root>]
       add.py --version
  --list F   CSV with columns doi, and optional: record (an id of the caller's records), title (the title recorded
             for the paper), pdf (url:<address> | file:<path> | oa), linked (yes when the file is linked to this
             paper in another library), year_fallback (with its source in note), note (written to the notes field),
             type (the name of an EndNote type, for a record whose type has none or a wrong one)
  --types F  optional JSON of the library's entry types (see apply.py): a number that differs from
             endnote_types.json stops the row
  --log      folder for changes.csv (helper) and added.csv (this script)
  --ocr-dir  folder of OCR text files <PDF stem>.txt made by ocr_pdf.py --pdfs, for local PDFs without a text layer
  --baseline mark the backup of this write as the task baseline (the first write of a task)
Inputs:  the list; the record of each DOI from arXiv (an arXiv DOI), CrossRef, DataCite or OpenAlex, in that order
         (DOIs are sent off the machine: the caller asks first); the PDFs (an open-access address, the address that
         OpenAlex gives for the DOI with pdf=oa, or a local file such as the linked file of an independent library,
         which is only read and copied); the library.
Outputs: the new entries and their PDFs, and PDFs attached to entries already held without one (through
         endnote_lib.py, in one transaction with one backup); added.csv in --log (per row: new id or empty, record,
         DOI, title, PDF source, check or reason); a downloaded PDF that is not used is kept in
         <root>/sources/library-pending/ with its reason in pending.csv there.
Method:  every row is resolved and checked first; then one helper call writes all of them, or none if the helper
         refuses. A row is skipped and logged when no service has a record of the DOI (the services searched are
         named), when a recorded title is less than 85 percent similar to the record title, when the record type
         has no EndNote type (RECORD_TYPES in libmeta.py) and the row names none (peer reviews and comments are
         always held back), when a service fails (an error is not "no record"), or when the
         library or an earlier row of the list already holds the paper (same DOI, compared without a
         https://doi.org/ or doi: prefix and in any case, or same title; entries in the trash included: a match
         there is reported, because adding the paper would make a duplicate again; a DOI already held is found
         before any service is called). When the paper is held as an active entry with no linked PDF and the row
         gives a PDF, the PDF is checked against that entry and attached to it; an entry with a PDF is never given
         another. A PDF must show the first author's surname and 70 percent of the title words on its first four
         pages (text layer, or OCR text from --ocr-dir). A PDF without either is accepted only when linked=yes (it
         is linked to this paper in the other library), and the log says so. A record without a year takes year_fallback only when given, and the log names
         its source.
Exit:    0 on success; 1 when the helper refuses (for example a locked library); 2 for unusable input.
Version: see VERSION.
"""
import argparse
import csv
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import libmeta as lm  # noqa: E402

VERSION = "1.3"


def pdf_check(pdf, fields, linked, ocr_file):
    """(ok, check or reason) for a PDF against the fields of a record or an entry."""
    text = lm.pdf_text(pdf)
    used_ocr = False
    if not lm.has_text_layer(text) and ocr_file:
        text, used_ocr = lm.pdf_text(pdf, ocr_file=ocr_file), True
    if not lm.has_text_layer(text):
        if linked:
            return True, "no text layer; accepted: linked to this paper in another library"
        return False, "no text layer and not linked to this paper in another library (OCR it with ocr_pdf.py --pdfs)"
    ok, evidence, why = lm.check_pdf(text, fields)
    if not ok:
        return False, "PDF does not match the record (" + "; ".join(why) + ")"
    return True, evidence + ("; with OCR text" if used_ocr else "")


def stem_for(fields):
    return (lm.first_surname(fields.get("author", "")).capitalize() + str(fields.get("year", "")) + "_"
            + "-".join(lm.norm(fields.get("title", "")).split()[:8]))[:46]


def get_pdf(row, fields, doi, tmp, root, ocr_dir):
    """(path, origin, check, downloaded) when the PDF of a row passes, else (None, origin, reason, False).
    A downloaded PDF that fails is moved to the pending folder and the reason says where."""
    src = row.get("pdf", "").strip()
    ocr = lm.ocr_file_for(src[5:], ocr_dir) if src.startswith("file:") else None
    folder = Path(tempfile.mkdtemp(dir=tmp))        # one folder per PDF: two papers can have the same file name
    pdf, origin, downloaded = lm.fetch_pdf(src, folder / (stem_for(fields) + ".pdf"), doi)
    if pdf is None:
        return None, "", origin, False
    ok, check = pdf_check(pdf, fields, row.get("linked", "").strip().lower() == "yes", ocr)
    if ok:
        return pdf, origin, check, downloaded
    if downloaded:
        kept = lm.keep_pending(root, pdf, check, doi)
        origin += f"; kept in {lm.PENDING.as_posix()}/{kept.name}"
    return None, origin, check, False


class Batch:
    """Rows checked one by one, then written by one helper call. out holds one row per list row:
    [new_id, record, doi, title, pdf_source, check_or_reason]."""

    def __init__(self, el, lib, root, tmp, ocr_dir=None):
        self.el, self.lib, self.root, self.tmp, self.ocr_dir = el, lib, root, tmp, ocr_dir
        el.guard(lib, root)
        # active entries last, so that they are the ones reported
        refs = sorted(el.read_refs(lib, include_trash=True), key=lambda r: -r["trash_state"])
        self.have_doi = {lm.norm_doi(r["electronic_resource_number"]): r for r in refs
                         if r["electronic_resource_number"].strip()}
        self.have_title = {lm.norm(r["title"]): r for r in refs if lm.norm(r["title"])}
        self.out, self.adds, self.attaches, self.types, self.refused = [], [], {}, set(), False

    def find(self, doi="", title=""):
        return (self.have_doi.get(lm.norm_doi(doi)) if doi else None) or (self.have_title.get(lm.norm(title)) if title else None)

    def skip(self, rec, doi, title, reason, origin=""):
        self.out.append(["", rec, doi, title, origin, reason + ": not added"])

    def held(self, dup, row, rec, doi, title):
        """A paper already held: planned as an attach when the entry has no PDF and the row gives one."""
        if "row" in dup:
            return self.skip(rec, doi, title, f"already in this list (row {dup['row']})")
        where = "in the trash" if dup["trash_state"] else ("active, with a PDF" if dup["files"] else "active, no PDF")
        base = f"already in the library as entry {dup['id']} ({where})"
        if dup["trash_state"] or dup["files"] or not (row.get("pdf") or "").strip():
            return self.skip(rec, doi, title, base)
        if dup["id"] in self.attaches:
            self.out.append(["", rec, doi, title, "", base + ": a PDF for it is already in this list; not attached"])
            return None
        pdf, origin, check, dl = get_pdf(row, dup, doi or dup["electronic_resource_number"], self.tmp, self.root, self.ocr_dir)
        if pdf is None:
            self.out.append(["", rec, doi, title, origin, base + f"; {check}: not attached"])
            return None
        self.attaches[dup["id"]] = (len(self.out), {"pdf": pdf, "downloaded": dl, "source": f"PDF from {origin}; {check}"})
        self.out.append(["", rec, doi, title, origin, f"PDF attached to entry {dup['id']}; {check}"])
        return None

    def plan(self, n, row, rec, doi, fields, type_text, source, extra=""):
        """Plan a new entry from row n. fields holds the reference_type, whose name and evidence are type_text."""
        check, origin, pdf, dl = "no PDF", "", None, False
        if (row.get("pdf") or "").strip():
            pdf, origin, check, dl = get_pdf(row, fields, doi, self.tmp, self.root, self.ocr_dir)
            if pdf is None:
                return self.skip(rec, doi, fields["title"], check, origin)
        check += extra
        text = f"{source}; {type_text}" + (f"; PDF from {origin}" if origin else "") + f"; {check}"
        self.adds.append((len(self.out), {"fields": fields, "pdf": pdf, "downloaded": dl, "source": text}))
        self.out.append(["", rec, doi, fields["title"], origin, f"{check}; {type_text}"])
        self.types.add(fields["reference_type"])
        if fields.get("electronic_resource_number"):
            self.have_doi[lm.norm_doi(fields["electronic_resource_number"])] = {"row": n}
        self.have_title[lm.norm(fields["title"])] = {"row": n}
        return None

    def commit(self, log, baseline=False):
        """Write the planned rows in one call, then append out to added.csv. Returns the exit code."""
        if self.adds or self.attaches:
            try:
                res = self.el.write_batch(self.lib, self.root, adds=[item for _, item in self.adds],
                                          attaches={rid: item for rid, (_, item) in self.attaches.items()},
                                          log_dir=log, allow_types=self.types, baseline=baseline)
                for (i, _), new_id in zip(self.adds, res["added"]):
                    self.out[i][0] = new_id
                    print("added", new_id, self.out[i][2], self.out[i][3][:60], flush=True)
                for rid, (i, _) in self.attaches.items():
                    print("attached a PDF to entry", rid, self.out[i][2], flush=True)
            except self.el.LibraryError as e:
                self.refused = True
                print(f"Refused: {e}", file=sys.stderr)
                for i, item in self.adds + list(self.attaches.values()):
                    self.out[i][5] = f"refused by the helper: {e}; nothing was written"
                    if item["downloaded"] and Path(item["pdf"]).exists():
                        kept = lm.keep_pending(self.root, item["pdf"], "write refused by the helper", self.out[i][2])
                        self.out[i][4] += f"; kept in {lm.PENDING.as_posix()}/{kept.name}"
        log.mkdir(parents=True, exist_ok=True)
        f_out = log / "added.csv"
        new = not f_out.exists()
        with open(f_out, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(["new_id", "record", "doi", "title", "pdf_source", "check_or_reason"])
            w.writerows(self.out)
        added = sum(1 for r in self.out if r[0] != "")
        attached = 0 if self.refused else len(self.attaches)
        print(f"added: {added}; PDFs attached: {attached}; not added: {len(self.out) - added - attached}; log: {f_out}")
        return 1 if self.refused else 0


def type_fields(name, types):
    """(number, text for the log) of an EndNote type name; ValueError when the library's types file disagrees."""
    number = lm.entry_type(name, types)
    return number, f"type {name} ({number}, from {lm.type_table()['types'][name]['source']})"


def add_row(b, n, row, types):
    """Check one row of the list and plan it in batch b."""
    doi, rec, title = (row.get("doi") or "").strip(), row.get("record") or "", row.get("title") or ""
    dup = b.find(doi=doi)
    if dup:                                # checked before any service, so nothing is sent for a paper already held
        return b.held(dup, row, rec, doi, title)
    f, searched = lm.record_for_doi(doi) if doi else (None, [])
    if f is None:
        return b.skip(rec, doi, title, "no record of the DOI (searched: " + ", ".join(searched) + ")")
    name, why = lm.type_name(f["record_type"], row.get("type"))
    if name is None:
        return b.skip(rec, doi, f["title"], f"{why} ({f['source']})")
    if title and lm.similarity(f["title"], title) < lm.RECORD_SIMILARITY:
        return b.skip(rec, doi, f["title"], f"title similarity {lm.similarity(f['title'], title):.2f} with the recorded title")
    dup = b.find(f["electronic_resource_number"], f["title"])
    if dup:
        return b.held(dup, row, rec, doi, f["title"])
    extra = ""
    if not f["year"]:
        if not row.get("year_fallback"):
            return b.skip(rec, doi, f["title"], f"{f['source']} gives no year and no year_fallback")
        f["year"] = row["year_fallback"].strip()
        extra = f"; year from year_fallback ({row.get('note') or 'source not given'})"
    number, type_text = type_fields(name, types)
    fields = {k: v for k, v in f.items() if k not in ("record_type", "source") and v}
    fields["reference_type"] = number
    left = lm.leave_out(fields, number)
    extra += f"; {left}" if left else ""
    if row.get("note"):
        fields["notes"] = row["note"].strip()
    return b.plan(n, row, rec, doi, fields, type_text, f"{f['source']} {doi} (record type {f['record_type']})", extra)


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser(prog="add.py")
    ap.add_argument("--version", action="version", version=f"add.py {VERSION}")
    ap.add_argument("--root", default=".")
    ap.add_argument("--lib", required=True)
    ap.add_argument("--list", required=True)
    ap.add_argument("--types")
    ap.add_argument("--log", required=True)
    ap.add_argument("--ocr-dir")
    ap.add_argument("--baseline", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    lib = Path(a.lib) if Path(a.lib).is_absolute() else root / a.lib
    log = Path(a.log) if Path(a.log).is_absolute() else root / a.log
    el = lm.load_helper()
    types = lm.read_types(a.types) if a.types else {}
    with open(a.list, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    with tempfile.TemporaryDirectory() as tmp:
        try:
            b = Batch(el, lib, root, tmp, a.ocr_dir)
        except el.LibraryError as e:
            print(f"Refused: {e}", file=sys.stderr)
            return 1
        for n, row in enumerate(rows, start=2):           # n: the line of the row in the list file
            try:
                add_row(b, n, row, types)
            except (lm.ServiceError, OSError, ValueError) as e:
                b.skip(row.get("record") or "", (row.get("doi") or "").strip(), row.get("title") or "",
                       f"{type(e).__name__}: {e}")
        return b.commit(log, a.baseline)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
