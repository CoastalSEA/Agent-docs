r"""Identify a folder of PDFs given for a project EndNote library and write the list that add.py takes. Writes nothing
to the library.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }281126$

Usage: import_pdfs.py --lib <library .enl> --folder <PDF folder> --out <folder> [--ocr-dir D] [--root <project root>]
       import_pdfs.py --version
  --folder   the PDFs to load (the *.pdf files directly in it; they are only read)
  --out      folder for import_list.csv and unresolved.csv
  --ocr-dir  folder of OCR text files <PDF stem>.txt made by ocr_pdf.py --pdfs, for PDFs without a text layer
Inputs:  the PDFs (first four pages, and the title in their metadata); the library (read only, for the files it
         holds); arXiv, CrossRef, DataCite and OpenAlex. DOIs and titles read from the PDFs are sent off the machine:
         the caller asks first.
Outputs (in --out): import_list.csv, in the columns of the add.py list (doi, record = the file name, title, pdf =
         file:<path>, and found_by, which add.py ignores), one row per identified PDF; unresolved.csv (file, reason) for the others.
Method:  a PDF whose bytes equal a file already linked in the library is reported, not listed. A PDF with neither a
         text layer nor OCR text is unresolved. Each DOI printed on the first pages, in order, is looked up (arXiv,
         CrossRef, DataCite, OpenAlex); the first record whose first author and 70 percent of whose title words are on
         the pages is taken. When none is, OpenAlex is searched with the PDF's metadata title, then with each of the
         first lines of page 1 and pairs of them (at most MAX_QUERIES searches), and the first three candidates with
         a DOI of each search are checked the same way, stopping at the first match. Anything else is unresolved
         with the services searched. add.py then checks each row again, finds papers already held (and attaches the
         PDF when the entry has none) and writes.
Exit:    0 on success; 1 for a refused read (for example a locked library); 2 for unusable input.
Version: see VERSION.
"""
import argparse
import csv
import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import libmeta as lm  # noqa: E402

VERSION = "1.1"
MAX_DOIS = 5          # DOIs printed on the first pages that are looked up per PDF
MAX_CANDIDATES = 3    # OpenAlex title candidates checked per query
LINES = 6             # first lines of page 1 tried as titles
MAX_QUERIES = 8       # title searches per PDF


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def queries_for(pdf, text):
    """Search texts for a PDF, at most MAX_QUERIES: the metadata title (three words or more), then each of the first
    lines of page 1 with 3 to 25 words, then pairs of those lines (a title that wraps)."""
    out = []
    t = lm.pdf_title(pdf)
    if len(t.split()) >= 3 and not t.lower().endswith((".pdf", ".doc", ".docx")):
        out.append(t)
    lines = [ln.strip() for ln in text.splitlines() if 3 <= len(ln.split()) <= 25][:LINES]
    for q in lines + [f"{a} {b}" for a, b in zip(lines, lines[1:])]:
        if q not in out:
            out.append(q)
    return out[:MAX_QUERIES]


def identify(pdf, text):
    """(record fields or None, how it was found, services searched)."""
    searched = []
    for doi in lm.find_dois(text)[:MAX_DOIS]:
        f, s = lm.record_for_doi(doi)
        searched += [x for x in s if x not in searched]
        if f and lm.check_pdf(text, f)[0]:
            return f, f"DOI {doi} printed on the PDF; record from {f['source']}; searched: {', '.join(searched)}", searched
    year1 = int(time.strftime("%Y")) + 1
    for q in queries_for(pdf, text):
        if "OpenAlex by title" not in searched:
            searched.append("OpenAlex by title")
        for cand in [c for c in lm.openalex(q, 1800, year1) if c.get("doi")][:MAX_CANDIDATES]:
            f, s = lm.record_for_doi(cand["doi"])
            searched += [x for x in s if x not in searched]
            if f and lm.check_pdf(text, f)[0]:
                return f, (f"OpenAlex title search; record from {f['source']} {lm.doi_text(cand['doi'])}; "
                            f"searched: {', '.join(searched)}"), searched
    return None, "", searched


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser(prog="import_pdfs.py")
    ap.add_argument("--version", action="version", version=f"import_pdfs.py {VERSION}")
    ap.add_argument("--root", default=".")
    ap.add_argument("--lib", required=True)
    ap.add_argument("--folder", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ocr-dir")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    lib = Path(a.lib) if Path(a.lib).is_absolute() else root / a.lib
    folder = Path(a.folder) if Path(a.folder).is_absolute() else root / a.folder
    out = Path(a.out) if Path(a.out).is_absolute() else root / a.out
    if not folder.is_dir():
        print(f"No folder {folder}", file=sys.stderr)
        return 2
    el = lm.load_helper()
    try:
        refs = el.read_refs(lib, include_trash=True)
    except Exception as e:      # a locked library fails to open for reading
        print(f"Refused: the library cannot be read ({e}); close it in EndNote", file=sys.stderr)
        return 1
    _, data, _ = el.paths(lib)
    held = {}
    for r in refs:
        for rel in r["files"]:
            p = data / "PDF" / rel
            if p.is_file():
                held.setdefault(sha(p), r["id"])
    listed, unresolved = [], []
    for pdf in sorted(folder.glob("*.pdf"), key=lambda p: p.name.lower()):
        if sha(pdf) in held:
            unresolved.append([pdf.name, f"the same file is already linked to entry {held[sha(pdf)]}"])
            continue
        ocr = lm.ocr_file_for(pdf, a.ocr_dir)
        try:
            text = lm.pdf_text(pdf, ocr_file=ocr)
        except Exception as e:   # a damaged or encrypted PDF
            unresolved.append([pdf.name, f"the PDF cannot be read ({e})"])
            continue
        if not lm.has_text_layer(text):
            unresolved.append([pdf.name, "no text layer: OCR it with ocr_pdf.py --pdfs and run again with --ocr-dir"])
            continue
        try:
            f, how, searched = identify(pdf, text)
        except (lm.ServiceError, OSError) as e:
            unresolved.append([pdf.name, f"lookup error, not 'no record' ({type(e).__name__}: {e}): run again"])
            continue
        if f is None:
            unresolved.append([pdf.name, "no record whose first author and title are on the PDF (searched: "
                               + (", ".join(searched) or "nothing: no DOI and no title found on the PDF") + ")"])
            continue
        listed.append({"doi": f["electronic_resource_number"], "record": pdf.name, "title": f["title"],
                       "pdf": f"file:{pdf}", "linked": "", "year_fallback": "", "note": "", "found_by": how})
        print("identified", pdf.name, "->", f["electronic_resource_number"], how, flush=True)
    out.mkdir(parents=True, exist_ok=True)
    cols = ["doi", "record", "title", "pdf", "linked", "year_fallback", "note", "found_by"]
    with open(out / "import_list.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(listed)
    with open(out / "unresolved.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "reason"])
        w.writerows(unresolved)
    print(f"identified: {len(listed)}; unresolved: {len(unresolved)}; written: {out / 'import_list.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
