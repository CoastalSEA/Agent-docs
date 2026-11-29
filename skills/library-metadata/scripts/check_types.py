r"""List the Journal Article entries of an EndNote library whose DOI record is of another type. Writes nothing to the
library.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }291126$

Usage: check_types.py --lib <library .enl> --out <folder> [--root <project root>]
       check_types.py --version
Inputs:  the library (read only); arXiv, CrossRef, DataCite and OpenAlex. The DOIs of the active Journal Article
         entries are sent off the machine: the caller asks first.
Outputs: <out>/type_check.csv, one row per active Journal Article entry: id, status, record type, the service that
         gave it, the EndNote type of that record type, DOI, year, journal, title. The counts are printed.
Method:  each DOI is looked up as add.py does (record_for_doi) and its record type is mapped with type_name. Status:
         match; mismatch (the record has another EndNote type); no type (the record type has none: check by hand);
         not found (no service has the DOI); no DOI; error (a service failed: this is not "not found"). A mismatch
         shows that the service and the library differ. It does not show which of them is right.
Exit:    0 when every DOI was looked up; 1 when the library cannot be read or a look-up gave an error; 2 for unusable
         input.
Version: see VERSION.
"""
import argparse
import collections
import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import libmeta as lm  # noqa: E402

VERSION = "1.0"
CURRENT = "Journal Article"


def check(doi):
    """(status, record type, service, EndNote type) for a DOI."""
    if not doi:
        return "no DOI", "", "", ""
    try:
        f, searched = lm.record_for_doi(doi)
    except (lm.ServiceError, OSError, ValueError) as e:
        return "error", "", f"{type(e).__name__}: {e}", ""
    if f is None:
        return "not found", "", ", ".join(searched), ""
    name, _ = lm.type_name(f["record_type"])
    status = "no type" if name is None else ("match" if name == CURRENT else "mismatch")
    return status, f["record_type"], f["source"], name or ""


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser(prog="check_types.py")
    ap.add_argument("--version", action="version", version=f"check_types.py {VERSION}")
    ap.add_argument("--root", default=".")
    ap.add_argument("--lib", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    lib = Path(a.lib) if Path(a.lib).is_absolute() else root / a.lib
    out = Path(a.out) if Path(a.out).is_absolute() else root / a.out
    if not lib.is_file():
        print(f"No library {lib}", file=sys.stderr)
        return 2
    el = lm.load_helper()
    try:
        refs = el.read_refs(lib)
    except sqlite3.Error as e:
        print(f"The library cannot be read ({e}): it is probably open in EndNote", file=sys.stderr)
        return 1
    number = lm.entry_type(CURRENT)
    rows, counts = [], collections.Counter()
    for r in (r for r in refs if r["reference_type"] == number):
        doi = lm.doi_text(r["electronic_resource_number"])
        status, rtype, source, name = check(doi)
        counts[status] += 1
        rows.append([r["id"], status, rtype, source, name, doi, r["year"], r["secondary_title"], r["title"]])
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "type_check.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "status", "record_type", "service", "endnote_type", "doi", "year", "journal", "title"])
        w.writerows(rows)
    print(f"{CURRENT} entries: {len(rows)}; " + "; ".join(f"{k}: {v}" for k, v in sorted(counts.items())))
    print(f"written: {out / 'type_check.csv'}")
    return 1 if counts["error"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
