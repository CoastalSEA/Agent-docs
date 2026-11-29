r"""Load the records of an EndNote Import (tagged, .enw) file into a project EndNote library, through the shared helper.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }291126$

Usage: load_enw.py --lib <library .enl> --enw F --log <folder> [--pdfs F] [--types F] [--ocr-dir D]
                   [--prefixes read:,proj:] [--baseline] [--root <project root>]
       load_enw.py --version
  --enw F      the file (UTF-8), as downloaded with a citation or written by hand; a DOI is not needed
  --pdfs F     CSV with columns record (the number of the record in the file, from 1), pdf (url:<address> |
               file:<path> | oa) and optional linked (see add.py)
  --types F    optional JSON of the library's entry types (see apply.py)
  --prefixes   prefixes of the project's own keywords: a keyword of the file that starts with one is not loaded
               (default: the prefixes in <root>/sources/references/library.json, and always read: and proj:)
  --log, --ocr-dir and --baseline are as in add.py.
Inputs:  the file (only read), the library, ../endnote_types.json (type numbers and tag columns measured by
         calibrate_types.py), and the PDFs. Nothing is sent off the machine, except for a PDF given as url: or oa
         (the caller asks first).
Outputs: the new entries, and PDFs attached to entries already held without one (endnote_lib.py, one transaction
         with one backup); one row per record in added.csv in --log (see add.py).
Method:  a record starts at %0, or at a tag after a blank line; any other line continues the tag above it. A record
         is not added when it has no %0 or no title, when its type name is not in the table (EndNote itself would
         make it a Book without a message), when a tag that takes one value is repeated (two records may have run
         together), when %J and %B differ, or when the library or an earlier record holds the paper (same DOI or
         title, the trash included; a PDF is attached as in add.py). The metadata is taken from the file as it is
         and is not checked against a service; a PDF must match it as in add.py. A tag is loaded only when EndNote's
         import loads it for that type (all tags with a column when that was not measured) or it is %Z (notes). A
         tag with no column, a file attachment (%>), and the project's own keywords are left out. The row names
         everything left out, and says when the record has no year.
Exit:    0 on success; 1 when the helper refuses (for example a locked library); 2 for unusable input.
Version: see VERSION.
"""
import argparse
import csv
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import libmeta as lm  # noqa: E402
from add import Batch, type_fields  # noqa: E402

VERSION = "1.0"
TAG = re.compile(r"^%(\S)(?:[ \t]+(.*))?$")
MANY = {"%A", "%E", "%Y", "%H", "%?", "%K"}        # one value per line; held as lines in one field
JOIN = {"%Z", "%X", "%U", "%<", "%+", "%@"}        # may be repeated; the values are kept as lines
OWN_PREFIXES = ("read:", "proj:")


def parse(text):
    """[[(tag, value), ...], ...]: the records of a tagged file, in order."""
    records, cur, blank = [], None, True
    for line in text.splitlines():
        if not line.strip():
            blank = True
            continue
        m = TAG.match(line)
        if m:
            tag = "%" + m.group(1)
            if cur is None or tag == "%0" or blank:
                cur = []
                records.append(cur)
            cur.append((tag, (m.group(2) or "").strip()))
        elif cur:
            tag, value = cur[-1]
            cur[-1] = (tag, f"{value} {line.strip()}".strip())
        else:
            raise ValueError(f"the file does not start with a tag: {line[:40]!r}")
        blank = False
    return records


def to_fields(record, table, prefixes):
    """(type name, fields, tags and values left out, reason or ""). The reason says why the record is not added."""
    values = {}
    for tag, value in record:
        if value:
            values.setdefault(tag, []).append(value)
    kinds = values.pop("%0", [])
    if len(kinds) != 1:
        return None, {}, [], "no %0 (reference type)" if not kinds else "more than one %0"
    name = kinds[0]
    if name not in table["types"]:
        return None, {}, [], f"{name!r} is not the name of an EndNote type"
    repeated = sorted(t for t, v in values.items() if len(v) > 1 and t not in MANY | JOIN | {"%>"})
    if repeated:
        return name, {}, [], f"{', '.join(repeated)} given more than once (two records may have run together)"
    titles = values.pop("%T", [])
    if not titles:
        return name, {}, [], "no title (%T)"
    fields, left = {"title": lm.clean(titles[0])}, []
    imports = table["types"][name]["imports"]
    for tag, vals in values.items():
        col = table["columns"].get(tag)
        if not col or (imports is not None and tag not in imports and tag != "%Z"):
            left.append(tag)
            continue
        if tag == "%K":
            words = [w for v in vals for w in re.split(r"\s*;\s*", v) if w]
            own = [w for w in words if w.lstrip("*").startswith(tuple(prefixes))]
            left += [f"keyword {w!r}" for w in own]
            vals = [w for w in words if w not in own]
        if tag == "%R":
            vals = [lm.doi_text(vals[0])]
        value = "\r".join(dict.fromkeys(vals))
        if value and fields.get(col, value) != value:
            return name, {}, [], f"two tags give different values for {col} (for example %J and %B)"
        if value:
            fields[col] = value
    return name, fields, left, ""


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser(prog="load_enw.py")
    ap.add_argument("--version", action="version", version=f"load_enw.py {VERSION}")
    ap.add_argument("--root", default=".")
    ap.add_argument("--lib", required=True)
    ap.add_argument("--enw", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--pdfs")
    ap.add_argument("--types")
    ap.add_argument("--ocr-dir")
    ap.add_argument("--prefixes")
    ap.add_argument("--baseline", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    lib = Path(a.lib) if Path(a.lib).is_absolute() else root / a.lib
    log = Path(a.log) if Path(a.log).is_absolute() else root / a.log
    el = lm.load_helper()
    try:
        records = parse(Path(a.enw).read_text(encoding="utf-8-sig"))
        types = lm.read_types(a.types) if a.types else {}
        pdfs = {}
        if a.pdfs:
            with open(a.pdfs, encoding="utf-8-sig") as fh:
                for r in csv.DictReader(fh):
                    n = int(r["record"])
                    if n in pdfs or not 1 <= n <= len(records):
                        raise ValueError(f"--pdfs: record {n} is given twice or is not in the file")
                    pdfs[n] = r
        given = a.prefixes
        if given is None and (root / el.LIBRARY_JSON).is_file():
            given = el.library_config(root).get("prefixes", "")
    except (OSError, ValueError, KeyError, el.LibraryError) as e:      # UnicodeDecodeError is a ValueError
        print(f"Unusable input: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    prefixes = {*OWN_PREFIXES, *(p.strip() for p in (given or "").split(",") if p.strip())}
    table = lm.type_table()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            b = Batch(el, lib, root, tmp, a.ocr_dir)
        except el.LibraryError as e:
            print(f"Refused: {e}", file=sys.stderr)
            return 1
        for n, record in enumerate(records, start=1):
            rec, row = f"{Path(a.enw).name} record {n}", pdfs.get(n, {})
            name, fields, left, why = to_fields(record, table, prefixes)
            doi = fields.get("electronic_resource_number", "")
            title = fields.get("title") or next((v for t, v in record if t == "%T"), "")
            try:
                if why:
                    b.skip(rec, doi, title, why)
                    continue
                dup = b.find(doi, title)
                if dup:
                    b.held(dup, row, rec, doi, title)
                    continue
                number, type_text = type_fields(name, types)
                extra = ("" if fields.get("year") else "; no year in the file") \
                    + (f"; not loaded: {', '.join(left)}" if left else "")
                b.plan(n, row, rec, doi, {**fields, "reference_type": number}, type_text,
                       f"{rec} (not checked against a service)", extra)
            except (lm.ServiceError, OSError, ValueError) as e:
                b.skip(rec, doi, title, f"{type(e).__name__}: {e}")
        return b.commit(log, a.baseline)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
