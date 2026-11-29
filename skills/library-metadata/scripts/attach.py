r"""Attach PDFs to entries of a project EndNote library that have none, through the shared helper.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }281126$

Usage: attach.py --lib <library .enl> --list F --log <folder> [--ocr-dir D] [--baseline] [--root <project root>]
       attach.py --version
  --list F   CSV with columns id (the entry), pdf (url:<address> | file:<path> | oa), and optional linked (yes when
             the file is linked to this paper in another library)
  --log      folder for changes.csv (helper) and attached.csv (this script)
  --ocr-dir  folder of OCR text files <PDF stem>.txt made by ocr_pdf.py --pdfs, for local PDFs without a text layer
  --baseline mark the backup of this write as the task baseline (the first write of a task)
Inputs:  the list; the entries (read through the helper); the PDFs (a local file is only read and copied; pdf=oa
         sends the entry's DOI to OpenAlex for its open-access PDF address: the caller asks first).
Outputs: the PDFs linked to their entries (through endnote_lib.py, in one transaction with one backup);
         attached.csv in --log (per row: id, PDF source, check or reason); a downloaded PDF that is not used is kept in
         <root>/sources/library-pending/ with its reason in pending.csv there.
Method:  a row is skipped and logged when the entry is not active, already has a linked PDF (a PDF is never replaced
         or added beside another), has another row in the list, or when the PDF does not show the entry's first
         author and 70 percent of its title words on its first four pages (text layer, or OCR text from --ocr-dir).
         A PDF without either is accepted only when linked=yes, and the log says so. Every row is checked first; then
         one helper call writes all of them, or none if the helper refuses.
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
from add import get_pdf  # noqa: E402

VERSION = "1.1"


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser(prog="attach.py")
    ap.add_argument("--version", action="version", version=f"attach.py {VERSION}")
    ap.add_argument("--root", default=".")
    ap.add_argument("--lib", required=True)
    ap.add_argument("--list", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--ocr-dir")
    ap.add_argument("--baseline", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    lib = Path(a.lib) if Path(a.lib).is_absolute() else root / a.lib
    log = Path(a.log) if Path(a.log).is_absolute() else root / a.log
    el = lm.load_helper()
    with open(a.list, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    try:
        el.guard(lib, root)
        refs = {r["id"]: r for r in el.read_refs(lib, include_trash=True)}
    except el.LibraryError as e:
        print(f"Refused: {e}", file=sys.stderr)
        return 1
    out, plan, refused = [], {}, False
    with tempfile.TemporaryDirectory() as tmp:
        for row in rows:
            try:
                rid = int(row["id"])
            except (KeyError, ValueError):
                out.append([row.get("id", ""), row.get("pdf", ""), "not an entry id: not attached"])
                continue
            ref = refs.get(rid)
            if ref is None or ref["trash_state"]:
                out.append([rid, "", ("in the trash" if ref else "no such entry") + ": not attached"])
                continue
            if ref["files"]:
                out.append([rid, "", f"already has a linked PDF ({ref['files'][0]}): not attached"])
                continue
            if rid in plan:
                out.append([rid, "", "another row of this list attaches a PDF to this entry: not attached"])
                continue
            pdf, origin, check, dl = get_pdf(row, ref, ref["electronic_resource_number"], tmp, root, a.ocr_dir)
            if pdf is None:
                out.append([rid, origin, check + ": not attached"])
                continue
            plan[rid] = (len(out), {"pdf": pdf, "downloaded": dl, "source": f"PDF from {origin}; {check}"})
            out.append([rid, origin, f"attached; {check}"])
        if plan:
            try:
                el.write_batch(lib, root, attaches={rid: item for rid, (_, item) in plan.items()}, log_dir=log,
                               baseline=a.baseline)
            except el.LibraryError as e:
                refused = True
                print(f"Refused: {e}", file=sys.stderr)
                for i, item in plan.values():
                    out[i][2] = f"refused by the helper: {e}; nothing was written"
                    if item["downloaded"] and Path(item["pdf"]).exists():
                        kept = lm.keep_pending(root, item["pdf"], "write refused by the helper")
                        out[i][1] += f"; kept in {lm.PENDING.as_posix()}/{kept.name}"
    log.mkdir(parents=True, exist_ok=True)
    f_out = log / "attached.csv"
    new = not f_out.exists()
    with open(f_out, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["id", "pdf_source", "check_or_reason"])
        w.writerows(out)
    done = 0 if refused else len(plan)
    print(f"PDFs attached: {done}; not attached: {len(out) - done}; log: {f_out}")
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
