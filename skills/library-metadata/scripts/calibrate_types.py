r"""Find EndNote's internal type numbers and the column each EndNote Import tag fills, from one test import.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }281126$

Usage: calibrate_types.py write --enw <file> [--probe]
       calibrate_types.py read --lib <library .enl> --out <endnote_types.json> [--endnote "<EndNote version>"]
       calibrate_types.py --version
  write  writes an EndNote Import (tagged, .enw) file with two records for each default reference type (the list
         in EndNote help, "Creating a Tagged EndNote Import File", without Unused 1 to 3). The first record has the
         type name as its title and every tag except %J, each holding a marker that names the tag (zqBq for %B);
         the second has the title "<type> [J]" and %J only, because %J and %B may fill the same field.
         With --probe it writes a second, small file instead: for each type a record "<type> [D]" with the year
         1987 (%D needs a number), and controls titled "Probe: <name> after <type>" for names that may not be
         recognised (an invented name after two different types, and the names that shared a number).
  read   reads a library into which that file was imported with File, Import, EndNote Import (read only), and
         writes the type number of each type name and, for each type, the column each tag filled. Entries made by
         hand in EndNote with the title "Manual: <type name>" confirm a number. A type whose number is shared with
         another name is written only when such an entry confirms it; the others go to "unresolved".
Inputs:  write: none. read: the library (read only).
Outputs: write: the .enw file (ASCII, CRLF). read: a JSON file {"endnote": ..., "_evidence": ...,
         "types": {"<type name>": {"id": <int>, "source": "import" or "manual entry",
         "imports": [tags] or null}}, "columns": {"%B":
         "<column>", ...}, "unresolved": {"<type name or tag>": "<reason>"}, "probes": {"<title>": <int>}}.
         columns holds each tag that reached the same column in every type that imported it. imports lists the
         tags the import filter loads for a type (null: not measured). A tag that is not in the list is one the
         filter drops: that does not mean that the type has no such field.
Notes:   EndNote imports a type name it does not know as a Book, without a message, and it can give a known name
         the number of another type (Electronic Book Section, EndNote 2025.4.1). A number with the source
         "import" has no manual entry behind it.
Exit:    0 when every type is resolved; 1 when some are not (they are listed); 2 for unusable input.
Version: see VERSION.
"""
import argparse
import json
import re
import sqlite3
import sys
import time
import urllib.parse
from pathlib import Path

VERSION = "1.0"
TYPES = ["Aggregated Database", "Ancient Text", "Artwork", "Audiovisual Material", "Bill", "Blog", "Book",
         "Book Section", "Case", "Catalog", "Chart or Table", "Classical Work", "Computer Program", "Conference Paper",
         "Conference Proceedings", "Dataset", "Dictionary", "Discussion Forum", "Edited Book", "Electronic Article",
         "Electronic Book", "Electronic Book Section", "Encyclopedia", "Equation", "Figure", "Film or Broadcast",
         "Generic", "Government Document", "Grant", "Hearing", "Interview", "Journal Article",
         "Legal Rule or Regulation", "Magazine Article", "Manuscript", "Map", "Multimedia Application", "Music",
         "Newspaper Article", "Online Database", "Online Multimedia", "Pamphlet", "Patent", "Personal Communication",
         "Podcast", "Press Release", "Report", "Serial", "Social Media", "Standard", "Statute", "Television Episode",
         "Thesis", "Unpublished Work", "Web Page"]
# The help page prints "Conference Proceeding"; EndNote does not know that name and imports it as a Book.
# tag -> marker code. Not included: %0 (the type), %T (the title, which names the record), %> (file attachments),
# %f (Figure, which EndNote does not import).
TAGS = {"%A": "A", "%B": "B", "%C": "C", "%D": "D", "%E": "E", "%F": "F", "%G": "G", "%H": "H", "%I": "I",
        "%J": "J", "%K": "K", "%L": "L", "%M": "M", "%N": "N", "%O": "O", "%P": "P", "%Q": "Q", "%R": "R",
        "%S": "S", "%U": "U", "%V": "V", "%W": "W", "%X": "X", "%Y": "Y", "%Z": "Z", "%1": "1", "%2": "2",
        "%3": "3", "%4": "4", "%6": "6", "%7": "7", "%8": "8", "%9": "9", "%?": "QM", "%@": "AT", "%!": "EX",
        "%#": "HS", "%$": "DL", "%]": "RB", "%&": "AM", "%(": "LP", "%)": "RP", "%*": "ST", "%+": "PL",
        "%^": "CT", "%<": "LT", "%[": "LB", "%=": "EQ", "%~": "TL"}
NAME_TAGS = {"%A", "%E", "%H", "%Y", "%?"}      # name fields: the marker is the surname
PROBE_YEAR = "1987"
PROBES = [("Zz Unknown Type", "Thesis"), ("Zz Unknown Type", "Map"), ("Conference Proceedings", "Thesis"),
          ("Conference Proceeding", "Thesis"), ("Electronic Book Section", "Thesis")]   # (name, type before it)
MARKER = re.compile(r"zq([A-Za-z0-9]+)q", re.I)
SKIP_COLUMNS = {"id", "trash_state", "text_styles", "reference_type", "title", "record_properties",
                "added_to_library", "record_last_updated", "last_modified_date"}


def marker(code):
    return f"zq{code}q"


def column_table(types):
    """({tag: column}, {tag: reason}) over the types; a tag that fills different columns is a conflict."""
    columns, conflicts = {}, {}
    for tag in TAGS:
        found = sorted({v["tags"][tag] for v in types.values() if v["tags"][tag]})
        if len(found) == 1 and "+" not in found[0]:
            columns[tag] = found[0]
        elif found:
            conflicts[tag] = f"fills different columns: {found}"
    return columns, conflicts


def write_enw(path):
    out = []
    for t in TYPES:
        rec = [f"%0 {t}", f"%T {t}"]
        for tag, code in TAGS.items():
            if tag == "%J":
                continue
            value = f"{marker(code)}, Test" if tag in NAME_TAGS else marker(code)
            rec.append(f"{tag} {value}")
        out.append("\r\n".join(rec))
        out.append("\r\n".join([f"%0 {t}", f"%T {t} [J]", f"%J {marker('J')}"]))
    Path(path).write_bytes(("\r\n\r\n".join(out) + "\r\n").encode("ascii"))
    return len(out)


def write_probe(path):
    out = [f"%0 {t}\r\n%T {t} [D]\r\n%D {PROBE_YEAR}" for t in TYPES]
    for name, before in PROBES:
        out.append(f"%0 {before}\r\n%T Before probe: {before}")
        out.append(f"%0 {name}\r\n%T Probe: {name} after {before}")
    Path(path).write_bytes(("\r\n\r\n".join(out) + "\r\n").encode("ascii"))
    return len(out)


def read_library(lib):
    uri = "file:" + urllib.parse.quote(Path(lib).resolve().as_posix(), safe="/:") + "?mode=ro"
    c = sqlite3.connect(uri, uri=True)
    c.row_factory = sqlite3.Row
    try:
        refs = [dict(r) for r in c.execute("select * from refs where trash_state = 0")]
    finally:
        c.close()
    by_title = {}
    for r in refs:
        by_title.setdefault((r["title"] or "").strip(), []).append(r)
    code_to_tag = {code.lower(): tag for tag, code in TAGS.items()}
    types, problems = {}, []
    for t in TYPES:
        main, j = by_title.get(t, []), by_title.get(f"{t} [J]", [])
        if len(main) != 1 or len(j) != 1:
            problems.append(f"{t}: {len(main)} main and {len(j)} [J] records")
            continue
        if main[0]["reference_type"] != j[0]["reference_type"]:
            problems.append(f"{t}: the two records have type numbers {main[0]['reference_type']} and "
                            f"{j[0]['reference_type']}")
        tags = {tag: None for tag in TAGS}
        for rec in (main[0], j[0]):
            for col, val in rec.items():
                if col in SKIP_COLUMNS or not isinstance(val, str):
                    continue
                for m in MARKER.finditer(val):
                    tag = code_to_tag.get(m.group(1).lower())
                    if tag and (rec is main[0]) == (tag != "%J"):
                        tags[tag] = col if tags[tag] in (None, col) else f"{tags[tag]}+{col}"
        year = by_title.get(f"{t} [D]", [])
        if len(year) == 1:
            cols = [k for k, v in year[0].items() if k not in SKIP_COLUMNS and str(v).strip() == PROBE_YEAR]
            tags["%D"] = "+".join(cols) or None
        types[t] = {"id": main[0]["reference_type"], "source": "import", "tags": tags}
    ids = {}
    for t, v in types.items():
        ids.setdefault(v["id"], []).append(t)
    manual = {}
    for title, recs in by_title.items():
        if title.lower().startswith("manual:"):
            name = title.split(":", 1)[1].strip()
            manual.setdefault(name, set()).update(r["reference_type"] for r in recs)
    unresolved = {t: "not read: " + next((p for p in problems if p.startswith(t + ":")), "no record")
                  for t in TYPES if t not in types}
    shared = {t: names for names in ids.values() if len(names) > 1 for t in names}
    for t, names in shared.items():
        if t not in manual:
            unresolved[t] = f"number {types[t]['id']} is shared by {names}; not confirmed by a manual entry"
    for name, found in manual.items():
        if len(found) != 1:
            unresolved[name] = f"manual entries with different numbers {sorted(found)}"
            continue
        number = next(iter(found))
        if name in types and types[name]["id"] == number:
            types[name]["source"] = "manual entry"
        else:                                   # the import gave another number, so its tags are of another type
            types[name] = {"id": number, "source": "manual entry", "tags": {tag: None for tag in TAGS}}
            unresolved.pop(name, None)
    for t in unresolved:
        types.pop(t, None)
    probes = {title: recs[0]["reference_type"] for title, recs in by_title.items() if title.startswith("Probe:")}
    return types, unresolved, probes


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser(prog="calibrate_types.py")
    ap.add_argument("--version", action="version", version=f"calibrate_types.py {VERSION}")
    ap.add_argument("action", choices=("write", "read"))
    ap.add_argument("--enw")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--lib")
    ap.add_argument("--out")
    ap.add_argument("--endnote", default="")
    a = ap.parse_args(argv)
    if a.action == "write":
        if not a.enw:
            print("write needs --enw", file=sys.stderr)
            return 2
        n = write_probe(a.enw) if a.probe else write_enw(a.enw)
        print(f"written: {a.enw} ({n} records, {len(TYPES)} types)")
        return 0
    if not a.lib or not a.out or not Path(a.lib).is_file():
        print("read needs --lib (an existing library) and --out", file=sys.stderr)
        return 2
    types, unresolved, probes = read_library(a.lib)
    columns, conflicts = column_table(types)
    unresolved.update(conflicts)
    for t, why in sorted(unresolved.items()):
        print(f"unresolved: {t}: {why}")
    for title, number in sorted(probes.items()):
        print(f"{title}: type number {number}")
    data = {"endnote": a.endnote, "_evidence": f"calibrate_types.py {VERSION} read on {time.strftime('%d%m%y')} from "
            f"{Path(a.lib).name}, into which calibrate_types.py write was imported with EndNote Import",
            "types": {t: {"id": v["id"], "source": v["source"],
                          "imports": [g for g, col in v["tags"].items() if col] or None} for t, v in types.items()},
            "columns": columns, "unresolved": unresolved, "probes": probes}
    Path(a.out).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"types resolved: {len(types)}; tags with a column: {len(columns)} of {len(TAGS)}; "
          f"unresolved: {len(unresolved)}")
    print(f"written: {a.out}")
    return 1 if unresolved else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
