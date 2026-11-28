r"""Add papers to a project EndNote library from a list of DOIs, with or without a PDF, through the shared helper.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }281126$

Usage: add.py --lib <library .enl> --list F --types F --log <folder> [--ocr-dir D] [--baseline] [--root <project root>]
       add.py --version
  --list F   CSV with columns doi, and optional: record (an id of the caller's records), title (the title recorded
             for the paper), pdf (url:<address> | file:<path> | oa), linked (yes when the file is linked to this
             paper in another library), year_fallback (with its source in note), note (written to the notes field)
  --types F  JSON of the library's entry types (see apply.py)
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
         named), when a recorded title is less than 85 percent similar to the record title, when the record is of a
         type other than an article, chapter, report or preprint (a dataset or a book is added by hand), or when the
         library or an earlier row of the list already holds the paper (same DOI, compared without a
         https://doi.org/ or doi: prefix and in any case, or same title; entries in the trash included: a match
         there is reported, because adding the paper would make a duplicate again; a DOI already held is found
         before any service is called). When the paper is held as an active entry with no linked PDF and the row
         gives a PDF, the PDF is checked against that entry and attached to it; an entry with a PDF is never given
         another. A PDF must show the first author's surname and 70 percent of the title words on its first four
         pages (text layer, or OCR text from --ocr-dir). A PDF without either is accepted only when linked=yes (it
         is linked to this paper in the other library), and the log says so. A book chapter takes the book-chapter
         type and the book title. A record without a year takes year_fallback only when given, and the log names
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

VERSION = "1.2"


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
    pdf, origin, downloaded = lm.fetch_pdf(src, Path(tmp) / (stem_for(fields) + ".pdf"), doi)
    if pdf is None:
        return None, "", origin, False
    ok, check = pdf_check(pdf, fields, row.get("linked", "").strip().lower() == "yes", ocr)
    if ok:
        return pdf, origin, check, downloaded
    if downloaded:
        kept = lm.keep_pending(root, pdf, check, doi)
        origin += f"; kept in {lm.PENDING.as_posix()}/{kept.name}"
    return None, origin, check, False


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
    ap.add_argument("--types", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--ocr-dir")
    ap.add_argument("--baseline", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    lib = Path(a.lib) if Path(a.lib).is_absolute() else root / a.lib
    log = Path(a.log) if Path(a.log).is_absolute() else root / a.log
    el = lm.load_helper()
    types = lm.read_types(a.types)
    with open(a.list, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    try:
        el.guard(lib, root)
        refs = el.read_refs(lib, include_trash=True)
    except el.LibraryError as e:
        print(f"Refused: {e}", file=sys.stderr)
        return 1
    ordered = sorted(refs, key=lambda r: -r["trash_state"])     # active entries last, so that they are the ones reported
    have_doi = {lm.norm_doi(r["electronic_resource_number"]): r for r in ordered if r["electronic_resource_number"].strip()}
    have_title = {lm.norm(r["title"]): r for r in ordered if r["title"].strip()}
    out = []                 # one row per list row: [new_id, record, doi, title, pdf_source, check_or_reason]
    adds, attaches = [], {}  # adds: (out index, item); attaches: {entry id: (out index, item)}
    refused = False
    with tempfile.TemporaryDirectory() as tmp:
        def held(dup, row, rec, doi, title):
            """The out row for a paper already held, planning an attach when the entry has no PDF and a PDF is given."""
            if "row" in dup:
                return ["", rec, doi, title, "", f"already in this list (row {dup['row']}): not added"]
            where = "in the trash" if dup["trash_state"] else ("active, with a PDF" if dup["files"] else "active, no PDF")
            base = f"already in the library as entry {dup['id']} ({where})"
            if dup["trash_state"] or dup["files"] or not row.get("pdf", "").strip():
                return ["", rec, doi, title, "", base + ": not added"]
            if dup["id"] in attaches:
                return ["", rec, doi, title, "", base + ": a PDF for it is already in this list; not attached"]
            pdf, origin, check, dl = get_pdf(row, dup, doi or dup["electronic_resource_number"], tmp, root, a.ocr_dir)
            if pdf is None:
                return ["", rec, doi, title, origin, base + f"; {check}: not attached"]
            attaches[dup["id"]] = (len(out), {"pdf": pdf, "downloaded": dl, "source": f"PDF from {origin}; {check}"})
            return ["", rec, doi, title, origin, f"PDF attached to entry {dup['id']}; {check}"]

        for n, row in enumerate(rows, start=2):           # n: the line of the row in the list file
            doi = row.get("doi", "").strip()
            rec = row.get("record", "")
            dup = have_doi.get(lm.norm_doi(doi)) if doi else None
            if dup:                                # checked before any service, so nothing is sent for a paper already held
                out.append(held(dup, row, rec, doi, row.get("title", "")))
                continue
            f, searched = lm.record_for_doi(doi) if doi else (None, [])
            if f is None:
                out.append(["", rec, doi, row.get("title", ""), "", "no record of the DOI (searched: " + ", ".join(searched) + "): not added"])
                continue
            if lm.needs_type_check(f["record_type"]):
                out.append(["", rec, doi, f["title"], "", f"record type {f['record_type']} ({f['source']}): add by hand with the right entry type"])
                continue
            if row.get("title") and lm.similarity(f["title"], row["title"]) < lm.RECORD_SIMILARITY:
                out.append(["", rec, doi, f["title"], "", f"title similarity {lm.similarity(f['title'], row['title']):.2f} with the recorded title: not added"])
                continue
            dup = have_doi.get(lm.norm_doi(f["electronic_resource_number"])) or have_title.get(lm.norm(f["title"]))
            if dup:
                out.append(held(dup, row, rec, doi, f["title"]))
                continue
            year_from_fallback = not f["year"]
            if not f["year"]:
                if row.get("year_fallback"):
                    f["year"] = row["year_fallback"].strip()
                else:
                    out.append(["", rec, doi, f["title"], "", f"{f['source']} gives no year and no year_fallback: not added"])
                    continue
            fields = {k: v for k, v in f.items() if k not in ("record_type", "source") and v}
            fields["reference_type"] = lm.entry_type(f["record_type"], types)
            if row.get("note"):
                fields["notes"] = row["note"].strip()
            check, origin, pdf, dl = "no PDF", "", None, False
            if row.get("pdf", "").strip():
                pdf, origin, check, dl = get_pdf(row, f, doi, tmp, root, a.ocr_dir)
                if pdf is None:
                    out.append(["", rec, doi, f["title"], origin, check + ": not added"])
                    continue
            if year_from_fallback:
                check += f"; year from year_fallback ({row.get('note', 'source not given')})"
            source = f"{f['source']} {doi}" + (f"; PDF from {origin}" if origin else "") + f"; {check}"
            adds.append((len(out), {"fields": fields, "pdf": pdf, "downloaded": dl, "source": source}))
            out.append(["", rec, doi, f["title"], origin, check])
            have_doi[lm.norm_doi(f["electronic_resource_number"])] = {"row": n}
            have_title[lm.norm(f["title"])] = {"row": n}

        planned = [i for i, _ in adds] + [i for i, _ in attaches.values()]
        if planned:
            try:
                res = el.write_batch(lib, root, adds=[item for _, item in adds],
                                     attaches={rid: item for rid, (_, item) in attaches.items()},
                                     log_dir=log, baseline=a.baseline)
                for (i, _), new_id in zip(adds, res["added"]):
                    out[i][0] = new_id
                    print("added", new_id, out[i][2], out[i][3][:60], flush=True)
                for rid, (i, _) in attaches.items():
                    print("attached a PDF to entry", rid, out[i][2], flush=True)
            except el.LibraryError as e:
                refused = True
                print(f"Refused: {e}", file=sys.stderr)
                items = [(i, item) for i, item in adds] + list(attaches.values())
                for i, item in items:
                    out[i][5] = f"refused by the helper: {e}; nothing was written"
                    p = item.get("pdf")
                    if item.get("downloaded") and Path(p).exists():
                        kept = lm.keep_pending(root, p, "write refused by the helper", out[i][2])
                        out[i][4] += f"; kept in {lm.PENDING.as_posix()}/{kept.name}"
    log.mkdir(parents=True, exist_ok=True)
    f_out = log / "added.csv"
    new = not f_out.exists()
    with open(f_out, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["new_id", "record", "doi", "title", "pdf_source", "check_or_reason"])
        w.writerows(out)
    added = sum(1 for r in out if r[0] != "")
    attached = 0 if refused else len(attaches)
    print(f"added: {added}; PDFs attached: {attached}; not added: {len(out) - added - attached}; log: {f_out}")
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
