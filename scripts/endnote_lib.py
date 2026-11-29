r"""Read and maintain a project EndNote library under `sources/references/` of a project.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }291126$

A project library is a project source: agents add and correct its entries through this helper. Every other
library (an independent library, such as a personal one) is never written: a write is refused unless the library
lies inside `<root>/sources/references/`, and always refused for a path listed in the protected-paths file
(`<claude folder>/rules/protected-paths.txt`, read as `hook_guard.py` reads it).

Usage: endnote_lib.py <command> [--lib <library .enl>] [options] [--root <project root>]
       endnote_lib.py --version
  --root may stand anywhere in the command line; the default is the current folder. --lib is relative to the root.
  Without --lib, the library, and the defaults for --log and --prefixes, come from
  <root>/sources/references/library.json: {"library": "<name>.enl", "log": "<folder>", "prefixes": "read:,proj:"}.
  info                        counts (active, in the trash), agreement of the two files, journal modes, lock state,
                              rows of EndNote's PDF search index whose file is not linked to that entry,
                              backups and their total size
  list [--keyword K] [--no-pdf]  active entries: id, year, first author, title (K: exact keyword; --no-pdf: only
                              entries with no linked file)
  types                       entry type integers in use, with a count, one example title and the type name
  check                       integrity of the tables this helper writes, in both files, and their agreement
  backup                      copy the .enl file and Data/sdb/ (without pdb.eni) to a timestamped backup folder,
                              marked as a baseline
  restore <tag>               restore a backup (the present state is backed up first, as a baseline); pdb.eni and
                              Data/PDF are left as they are, and index rows that no longer match are listed
  update --json F             F: {"<id>": {"<column>": value}}
  add --json F [--pdf P]      F: {"<column>": value}; P: a PDF to copy into the library
  attach --json F             F: {"<id>": "<PDF path>"}: copy each PDF into the library and link it to that active entry
  tag --csv F --prefixes P    F: columns id, keywords (separated by "; "); P: allowed prefixes, e.g. "read:,proj:"
  untag --csv F --prefixes P  F: columns id, keywords (separated by "; "): remove them. A dry run unless --apply
  retag --csv F --prefixes P  F: columns id, old, new: replace old by new in its place (only remove old when new is
                              there already). A dry run unless --apply. untag and retag need --source and --log
  Write commands (restore, update, add, attach, tag, untag, retag) take --source TEXT (the source of the values, logged),
  --log FOLDER (append each change to FOLDER/changes.csv) and --allow-type N (an entry type not yet in the library).
  update, add, attach, tag, untag and retag take --baseline: the first write of a task marks its backup as the task baseline.
Inputs:  the library file and its <name>.Data/ folder; the JSON or CSV file of a write command.
Outputs: a report on standard output; writes change the library, make a backup in
         <library folder>/library-backups/<library name>/<DDMMYY-HHMMSS>/ and, with --log, append to changes.csv.
Backups: one per write call (a batch is one call), without pdb.eni (the PDF text index, which is not written here)
         and without the PDFs. After a write that passes check, dated backups are removed except the KEEP_BACKUPS
         most recent and the KEEP_BASELINES most recent baselines. The backup of a failed write is removed when both
         files are still identical to it. Other folders in library-backups are never removed.
Exit:    0 on success; 1 for a refused write, a locked library or a failed check; 2 for an unusable path or input.
Version: see VERSION; `--version` prints it.

Rules kept by the code:
- Reads open the database read-only (mode=ro). read_refs returns active entries only (trash_state = 0).
- Gate: immediately before each write, the library must open for reading (assert_not_open). EndNote locks the
  file while the library is open, and the read then fails. When it fails the write is refused with a message
  naming EndNote; the caller stops and tells the user. There is no retry.
- One commit: Data/sdb/sdb.eni is attached to the connection of the .enl file and both are written in one
  transaction, which SQLite commits atomically when neither file is in WAL mode (refused otherwise). The integrity
  check runs inside the transaction, before the commit. On any failure the transaction is rolled back; if either
  file then differs from the backup, both are restored from it and the message says so. A PDF folder created by
  the failed call is removed; nothing else is removed. A batch (several entries added, PDFs attached) is one
  transaction: it is written whole or not at all.
- Editable columns come from EDITABLE. No function deletes an entry. Keywords are removed only by untag and retag
  (edit_keywords: a dry run unless applied; prefixes, --source and --log required; one failed row refuses the
  batch); an update of keywords must keep every keyword already there. trash_state is never written, a PDF is
  copied (never moved or overwritten), and a linked PDF is never unlinked or replaced: attach adds a link at the
  next file position of an active entry. Keywords already present are kept; new ones are appended after a
  carriage return. An entry type must already be in use in the library unless allowed by name.
- An update writes, stamps and logs only the values that differ from the library; an entry with no change is
  not written, and an update with no change at all makes no backup. log_rows appends rows (for example a per-entry check result) to the log
  without writing the library.

Facts about the EndNote library format that this helper depends on, as used by EndNote 2025.4.1 (build 20759), the
version on which they were observed (TESTED_ENDNOTE; another version may differ). Evidence: (F) the synthetic library
of tests/test_endnote_lib.py, for the behaviour of this helper; (R) a round trip on a real project library on
211126 (entries written by the earlier project copy of this helper, then opened in EndNote and checked by the
user: entries, DOI links and a keyword search were correct), for the behaviour of EndNote.
1. The .enl file and Data/sdb/sdb.eni are SQLite databases with the same reference tables; the .enl file also
   holds the groups; Data/sdb/pdb.eni (the PDF text index) is not written. (R)
2. refs_ord, ref_props, ret_watch and tag_members are kept by triggers on refs, which call EN_MAKE_SORT_KEY;
   a stand-in is registered (author key: surname in upper case for ASCII letters, initials padded to three,
   one space, per author, cut at 255; year key: the year). Names with letters outside ASCII may sort differently
   from EndNote, which sorts by the language of the operating system (EndNote help, "Sorting the Library",
   docs.endnote.com/docs/endnote/2025/v1/windows/en/content/02library/sorting_the_library.htm). Whether Library,
   Sort Library rewrites the stored keys is not tested. (F, R)
3. The collations ENCI_Base and ENCIN_Base get stand-ins; a whole-database integrity check then reports the term
   indexes as damaged, so only the tables written here are checked. (F, R)
4. A changed record gets a new stamp: ref_props.rec_stamp and the counter in misc (code 22, subcodes 0 and 1,
   bytes of the number) go up by one per record; record_last_updated and added_to_library are Unix seconds. (R)
5. Authors and keywords are one string, entries separated by a carriage return. (R)
6. Entry types are internal integers that differ from EndNote XML export numbers. Their names come from
   skills/library-metadata/endnote_types.json (calibrate_types.py). A number the library does not use yet still
   needs allow_types: almost every number from 0 to 57 is a type, so a typing error would give a wrong one. (R)
7. Attachments: file_res(refs_id, file_path, file_type=1, file_pos), file_path relative to <name>.Data/PDF/ as
   <ten digits>/<file name>, the name cut to 50 characters with .pdf. (R)
8. The term lists (table terms) and the PDF index are not updated: new authors, journals and keywords show in the
   term lists after Library, Define Term Lists, <list>, Update List, All References (EndNote help, "Manually
   Updating Term Lists", docs.endnote.com/docs/endnote/2025/v1/windows/en/content/06termlists/
   manually_updating_trmlsts.htm). Update List only adds terms. Recover Library is not the remedy: it makes a
   recovered copy without term lists. Searches use refs and are correct; Update List added the new authors and
   journals (observed 281126). EndNote's PDF search uses Data/sdb/pdb.eni, which this helper does not write. EndNote
   did not update it while a test copy was open (281126), but it differs between backups of another library, so
   something other than this helper updates it, and when is not known: a PDF search found a word in an indexed PDF but not in PDFs attached by
   EndNote or by this helper and not indexed (observed 281126). Agents read PDF text directly, not this index. (R)
9. While a library is open in EndNote, a read-only open of its .enl file fails; the lock is per library file. (R)
   sdb.eni stays readable while the library is open (observed 211126), so the check on the .enl file is the one
   that detects an open library. Not yet tested: EndNote opening a library during a write.
10. An entry moved to the trash keeps its row with trash_state = 1. (R)
11. A PDF attached to an existing entry is a file_res row at the next file_pos, as fact 7; the entry gets a new stamp
   and record_last_updated. EndNote showed and opened PDFs attached this way and left the rows unchanged (observed
   281126, on a copy of a test library). (F, R)
12. A restore can leave rows in pdb.eni for entries it removes, and a new entry can reuse such a number. EndNote's
   PDF search then showed the new entry for the text of the removed one (rows put in a test copy by hand,
   observed 291126; EndNote did not change the index while open). index_mismatches finds such rows. (F, R)
"""
import csv
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
import urllib.parse
from pathlib import Path

VERSION = "1.5"
KEEP_BACKUPS = 1            # most recent dated backups kept after a checked write
KEEP_BASELINES = 2          # most recent baselines kept as well (they may be the same folders)
NOT_BACKED_UP = {"pdb.eni"}  # files of Data/sdb/ that are neither backed up nor restored
BASELINE = "BASELINE"       # marker file in a backup folder: the state at the start of a task
STAMP = re.compile(r"^(\d{6}-\d{6})(?:-(\d+))?$")
LIBRARY_JSON = Path("sources") / "references" / "library.json"   # names the project library under the root
TESTED_ENDNOTE = "EndNote 2025.4.1 (build 20759)"
EDITABLE = ("reference_type", "author", "year", "title", "secondary_title", "volume", "number", "pages", "publisher",
            "electronic_resource_number", "url", "keywords", "abstract", "notes", "place_published", "date",
            "secondary_author", "isbn",
            # the other columns that EndNote Import tags fill (skills/library-metadata/endnote_types.json)
            "label", "language", "translated_author", "call_number", "accession_number", "alternate_title",
            "translated_title", "tertiary_title", "database_provider", "tertiary_author", "custom_1", "custom_2",
            "custom_3", "custom_4", "custom_5", "custom_6", "custom_7", "number_of_volumes", "edition",
            "type_of_work", "subsidiary_author", "short_title", "section", "original_publication",
            "reprint_edition", "reviewed_item", "author_address", "caption", "research_notes", "access_date",
            "name_of_database")
CHECKED_TABLES = ("refs", "refs_ord", "ref_props", "file_res", "misc", "ret_watch")
SCHEMAS = ("main", "sdb")


class LibraryError(RuntimeError):
    """A refused write or an unusable library; the message says why."""


# ---------- paths and guards ----------

# beside scripts/ in the repository and in the Claude folder; without the skill, types have no names
TYPES_FILE = Path(__file__).resolve().parent.parent / "skills" / "library-metadata" / "endnote_types.json"


def type_label(number):
    """The EndNote name of a type integer, or "name not known"."""
    try:
        table = json.loads(TYPES_FILE.read_text(encoding="utf-8"))["types"]
        return next((name for name, v in table.items() if int(v["id"]) == int(number)), "name not known")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "name not known"


def paths(lib):
    """(.enl file, <name>.Data folder, Data/sdb/sdb.eni) of a library."""
    enl = Path(lib).resolve()
    data = enl.with_name(enl.stem + ".Data")
    return enl, data, data / "sdb" / "sdb.eni"


def library_config(root):
    """The settings in <root>/sources/references/library.json, with "lib" the path of the library it names.
    The library must be a .enl file in that folder (a name, not a path). Raises LibraryError otherwise."""
    f = Path(root).resolve() / LIBRARY_JSON
    if not f.is_file():
        raise LibraryError(f"no --lib given and no {f}: name the library with --lib, or write library.json "
                           '({"library": "<name>.enl", "log": "<folder>", "prefixes": "read:,proj:"})')
    try:
        cfg = json.loads(f.read_text(encoding="utf-8"))
        name = cfg.get("library", "")
    except (ValueError, AttributeError) as e:
        raise LibraryError(f"{f} is not a JSON object with a 'library' name ({e})") from e
    if not isinstance(name, str) or not name.lower().endswith(".enl") or Path(name).name != name:
        raise LibraryError(f"{f}: 'library' must be the name of a .enl file in that folder, not a path ({name!r})")
    return {**cfg, "lib": f.parent / name}


def _norm(p):
    return os.path.normcase(str(Path(p).resolve())).replace("\\", "/").rstrip("/")


def _inside(p, base):
    p, base = _norm(p), _norm(base)
    return p == base or p.startswith(base + "/")


def protected_paths():
    """Paths listed in <claude folder>/rules/protected-paths.txt (the folder above this script's folder)."""
    f = Path(__file__).resolve().parent.parent / "rules" / "protected-paths.txt"
    if not f.is_file():
        return []
    return [ln.strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]


def check_location(lib, root):
    """Refuse a write to any library that is not a project library of this root, or that is protected."""
    enl, data, sdb = paths(lib)
    base = Path(root).resolve() / "sources" / "references"
    for p in protected_paths():
        if _inside(enl, p) or _inside(data, p):
            raise LibraryError(f"{enl} is a protected path (protected-paths.txt): it is never written")
    if not _inside(enl, base):
        raise LibraryError(f"{enl} is not inside {base}: only a project library under sources/references/ "
                           "is written; an independent library is read only")
    if enl.suffix.lower() != ".enl" or not enl.is_file() or not sdb.is_file():
        raise LibraryError(f"{enl} is not an EndNote library with {sdb}")


def _uri(path, mode):
    return "file:" + urllib.parse.quote(Path(path).resolve().as_posix(), safe="/:") + f"?mode={mode}"


def connect(path, write=False):
    """SQLite connection with the stand-ins for the EndNote collations and sort-key function; read-only unless write."""
    c = sqlite3.connect(_uri(path, "rw" if write else "ro"), uri=True, timeout=1, isolation_level=None)
    for name in ("ENCI_Base", "ENCIN_Base"):
        c.create_collation(name, lambda a, b: (a.casefold() > b.casefold()) - (a.casefold() < b.casefold()))
    c.create_function("EN_MAKE_SORT_KEY", 3, sort_key)
    return c


def assert_not_open(path):
    """Refuse when the file cannot be opened for reading: EndNote locks the library file while it is open."""
    try:
        c = sqlite3.connect(_uri(path, "ro"), uri=True, timeout=1)
        try:
            c.execute("select count(*) from sqlite_master").fetchone()
        finally:
            c.close()
    except sqlite3.OperationalError as e:
        raise LibraryError(f"{Path(path).name} cannot be opened ({e}): the library is probably open in EndNote. "
                           "Close it in EndNote; nothing was written") from e


def _journal_mode(path):
    c = connect(path)
    try:
        return c.execute("pragma journal_mode").fetchone()[0].lower()
    finally:
        c.close()


# ---------- reading ----------

def author_sort_key(authors):
    """Sort key of refs_ord.ro_key_2: per author the surname in upper case (ASCII letters), initials padded to three."""
    def up(s):
        return "".join(ch.upper() if "a" <= ch <= "z" else ch for ch in s)

    def initials(first):
        return "".join("-".join(p[0].upper() for p in tok.split("-") if p)
                       for tok in re.split(r"[\s.]+", first.strip()) if tok)
    key = ""
    for a in (authors or "").split("\r"):
        if a.strip():
            last, _, first = a.partition(",")
            key += up(last.strip()) + " " + initials(first).ljust(3) + " "
    return key[:255]


def sort_key(value, column, mode):
    """Stand-in for EN_MAKE_SORT_KEY: column 2 is the author key, other columns the value itself."""
    return author_sort_key(value or "") if column == 2 else (value or "")


def read_refs(lib, include_trash=False):
    """References as dictionaries (read-only), each with its linked file paths under 'files'."""
    enl, _, _ = paths(lib)
    c = connect(enl)
    try:
        c.row_factory = sqlite3.Row
        where = "" if include_trash else " where trash_state=0"
        refs = [dict(r) for r in c.execute(f"select * from refs{where} order by id")]
        files = {}
        for r in c.execute("select refs_id, file_path from file_res order by refs_id, file_pos"):
            files.setdefault(r[0], []).append(r[1])
    finally:
        c.close()
    for r in refs:
        r["files"] = files.get(r["id"], [])
    return refs


def keywords_of(value):
    return [k for k in (value or "").split("\r") if k.strip()]


def types(lib):
    """[(type integer, count, example title)] for every entry type in use, active entries first."""
    enl, _, _ = paths(lib)
    c = connect(enl)
    try:
        return c.execute("select reference_type, count(*), (select title from refs r2 where r2.reference_type="
                         "r.reference_type order by trash_state, id limit 1) from refs r group by reference_type "
                         "order by reference_type").fetchall()
    finally:
        c.close()


def index_mismatches(lib):
    """[(entry id, file path)] of the rows of pdb.eni (EndNote's PDF search index, only read here) whose file is not
    linked to that entry, the trash included; None when the index cannot be read."""
    index = paths(lib)[1] / "sdb" / "pdb.eni"
    if not index.is_file():
        return None
    linked = {(r["id"], f) for r in read_refs(lib, include_trash=True) for f in r["files"]}
    try:
        c = sqlite3.connect(_uri(index, "ro"), uri=True, timeout=1)
        try:
            rows = c.execute("select refs_id, subkey from pdf_index order by refs_id, subkey").fetchall()
        finally:
            c.close()
    except sqlite3.Error:
        return None
    return [(i, f) for i, f in rows if (i, f) not in linked]


def index_text(lib):
    """The result of index_mismatches as one line."""
    bad = index_mismatches(lib)
    if bad is None:
        return "not checked (pdb.eni cannot be read)"
    if not bad:
        return "none"
    shown = "; ".join(f"entry {i}: {f}" for i, f in bad[:10]) + (f"; and {len(bad) - 10} more" if len(bad) > 10 else "")
    return (f"{len(bad)} ({shown}). EndNote's PDF search can show these entry numbers, or entries that reuse them, for "
            "the text of another PDF. References and PDFs are not affected; no remedy has been tested")


def _summary(c, schema):
    return c.execute(f"select count(*), coalesce(max(id), 0), coalesce(sum(trash_state), 0) from {schema}.refs").fetchone()


def _check_schema(c, schema):
    for t in CHECKED_TABLES:
        r = c.execute(f"pragma {schema}.integrity_check({t})").fetchone()[0]
        if r != "ok":
            return f"{schema}.{t}: {r}"
    return "ok"


def check(lib):
    """'ok', or the first problem: integrity of the written tables in both files, then their agreement."""
    enl, _, sdb = paths(lib)
    c = connect(enl)
    try:
        c.execute("attach database ? as sdb", (_uri(sdb, "ro"),))
        for s in SCHEMAS:
            r = _check_schema(c, s)
            if r != "ok":
                return r
        a, b = _summary(c, "main"), _summary(c, "sdb")
        if a != b:
            return f"the .enl file and sdb.eni disagree (records, last id, in trash): {a} and {b}"
        return "ok"
    finally:
        c.close()


# ---------- backup and restore ----------

def backup_root(lib):
    enl, _, _ = paths(lib)
    return enl.parent / "library-backups" / enl.stem


def backup(lib, baseline=False):
    """Copy the .enl file and Data/sdb/ to library-backups/<name>/<DDMMYY-HHMMSS>/ and return that folder.
    baseline: mark it as a state to go back to (the start of a task, a backup asked for, the state before a restore):
    prune_backups keeps the KEEP_BASELINES most recent ones."""
    enl, data, _ = paths(lib)
    stamp = time.strftime("%d%m%y-%H%M%S")
    dest, n = backup_root(lib) / stamp, 1
    while dest.exists():
        n += 1
        dest = backup_root(lib) / f"{stamp}-{n}"
    (dest / "sdb").mkdir(parents=True)
    shutil.copy2(enl, dest / enl.name)
    for f in (data / "sdb").iterdir():
        if f.is_file() and f.name.lower() not in NOT_BACKED_UP:
            shutil.copy2(f, dest / "sdb" / f.name)
    if baseline:
        (dest / BASELINE).write_text("A state of the library to go back to.\n", encoding="utf-8")
    return dest


def _backup_order(folder):
    """(time, n) of a dated backup folder name DDMMYY-HHMMSS[-n], or None for any other folder."""
    m = STAMP.match(folder.name)
    if not m:
        return None
    try:
        t = time.mktime(time.strptime(m.group(1), "%d%m%y-%H%M%S"))
    except ValueError:
        return None
    return t, int(m.group(2) or 1)


def prune_backups(lib, keep=KEEP_BACKUPS, baselines_kept=KEEP_BASELINES):
    """Remove dated backups of this library except the `keep` most recent and the most recent baselines.
    Only folders named by backup() that hold the library's .enl file are touched. Returns the removed names."""
    enl, _, _ = paths(lib)
    b = backup_root(lib)
    if not b.is_dir():
        return []
    dated = sorted((p for p in b.iterdir() if p.is_dir() and _backup_order(p) and (p / enl.name).is_file()),
                   key=_backup_order)
    kept = set(dated[-keep:]) if keep > 0 else set()
    baselines = [p for p in dated if (p / BASELINE).is_file()]
    if baselines_kept > 0:
        kept.update(baselines[-baselines_kept:])
    removed = [p for p in dated if p not in kept]
    for p in removed:
        shutil.rmtree(p)
    return [p.name for p in removed]


def _copy_back(lib, folder):
    enl, data, _ = paths(lib)
    shutil.copy2(folder / enl.name, enl)
    for f in (folder / "sdb").iterdir():
        if f.name.lower() not in NOT_BACKED_UP:          # older backups hold pdb.eni
            shutil.copy2(f, data / "sdb" / f.name)


def _digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def restore(lib, root, tag, log_dir=None, source=""):
    """Restore the backup <tag>; the present state is backed up first. Returns the folder of that new backup."""
    check_location(lib, root)
    folder = backup_root(lib) / tag
    enl, _, sdb = paths(lib)
    if not (folder / enl.name).is_file():
        raise LibraryError(f"no backup {folder}")
    assert_not_open(enl)
    assert_not_open(sdb)
    before = backup(lib, baseline=True)
    _copy_back(lib, folder)
    _log(log_dir, enl, [{"action": "restore", "id": "", "field": "", "before": before.name, "after": tag}], source)
    return before


# ---------- writing ----------

def _log(log_dir, enl, rows, source):
    if not log_dir or not rows:
        return
    d = Path(log_dir)
    d.mkdir(parents=True, exist_ok=True)
    f = d / "changes.csv"
    new = not f.exists()
    with open(f, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["time", "library", "action", "ref_id", "field", "before", "after", "source"])
        now = time.strftime("%d%m%y %H:%M:%S")
        for r in rows:
            w.writerow([now, enl.name, r["action"], r["id"], r["field"], str(r["before"]).replace("\r", " | "),
                        str(r["after"]).replace("\r", " | "), r.get("source") or source])


def log_rows(log_dir, lib, rows, source=""):
    """Append rows {action, id, field, before, after[, source]} to <log_dir>/changes.csv without writing the library
    (for example one summary row per entry with the result of a check)."""
    _log(log_dir, paths(lib)[0], rows, source)


def _check_fields(fields, known_types, allow_types):
    bad = set(fields) - set(EDITABLE)
    if bad:
        raise LibraryError(f"columns not editable here: {sorted(bad)}")
    if "reference_type" in fields:
        t = int(fields["reference_type"])
        if t not in known_types and t not in set(allow_types or ()):
            raise LibraryError(f"entry type {t} ({type_label(t)}) is not in use in this library; allow it with "
                               "--allow-type if that is the type you mean")


def _stamp(c, schema, ref_id):
    cur = int(c.execute(f"select value from {schema}.misc where code=22 and subcode=0").fetchone()[0])
    c.execute(f"update {schema}.ref_props set rec_stamp=? where refs_id=?", (cur + 1, ref_id))
    for sub in (0, 1):
        c.execute(f"update {schema}.misc set value=? where code=22 and subcode=?", (str(cur + 1).encode(), sub))


def _write(lib, root, work, log_dir=None, source="", pdf_folders=(), baseline=False):
    """Run work(c, schema, now) for both files in one transaction after the guards and a backup; after the commit,
    check the library and prune old backups."""
    check_location(lib, root)
    enl, _, sdb = paths(lib)
    assert_not_open(enl)
    assert_not_open(sdb)
    for p in (enl, sdb):
        if _journal_mode(p) == "wal":
            raise LibraryError(f"{p.name} is in WAL mode, in which the two files cannot be committed together")
    folder = backup(lib, baseline)
    c = connect(enl, write=True)
    log, ok = [], False
    try:
        c.execute("attach database ? as sdb", (_uri(sdb, "rw"),))
        c.execute("begin immediate")
        for s in SCHEMAS:
            r = _check_schema(c, s)
            if r != "ok":
                raise LibraryError(f"integrity check failed before writing: {r}")
        if _summary(c, "main") != _summary(c, "sdb"):
            raise LibraryError("the .enl file and sdb.eni disagree before writing; nothing was written. Stop and report "
                               "it; a backup made before the disagreement can be restored with the command restore")
        now = int(time.time())
        for s in SCHEMAS:
            rows = work(c, s, now)
            if s == "main":
                log = rows
        for s in SCHEMAS:
            r = _check_schema(c, s)
            if r != "ok":
                raise LibraryError(f"integrity check failed after writing: {r}")
        if _summary(c, "main") != _summary(c, "sdb"):
            raise LibraryError("the .enl file and sdb.eni disagree after writing")
        c.execute("commit")
        ok = True
    except Exception as e:
        try:
            c.execute("rollback")
        except sqlite3.Error:
            pass
        c.close()
        msg = f"write failed, rolled back ({e})"
        if _digest(enl) != _digest(folder / enl.name) or _digest(sdb) != _digest(folder / "sdb" / sdb.name):
            _copy_back(lib, folder)
            msg += f"; both files restored from {folder}"
        else:
            shutil.rmtree(folder, ignore_errors=True)       # identical to both files: nothing to go back to
        gone = [p.name for p in pdf_folders if p.exists()]
        for p in pdf_folders:
            if p.exists():
                shutil.rmtree(p)
        if gone:
            msg += f"; removed the PDF folders created by this call ({', '.join(gone)})"
        raise LibraryError(msg) from e
    finally:
        if ok:
            c.close()
    _log(log_dir, enl, log, source)
    r = check(lib)
    if r != "ok":
        raise LibraryError(f"written, but the check after the commit reports: {r}. No backup was removed; the state "
                           f"before is backup {folder.name}")
    removed = prune_backups(lib)
    if removed:
        _log(log_dir, enl, [{"action": "prune", "id": "", "field": "backups", "before": " ".join(removed),
                             "after": f"kept: most recent {KEEP_BACKUPS}, most recent baselines {KEEP_BASELINES}"}], source)
    return log


def _guard(lib, root):
    """The location guard and the lock check on both files; run before any read that precedes a write."""
    check_location(lib, root)
    _, _, sdb = paths(lib)
    assert_not_open(paths(lib)[0])
    assert_not_open(sdb)


guard = _guard  # public name for callers that read before they write (the library-metadata scripts)


def _known_types(lib):
    return {t for t, _, _ in types(lib)}


def update_refs(lib, root, updates, log_dir=None, source="", allow_types=(), baseline=False):
    """updates: {ref_id: {column: value}}. Returns the change log [{action, id, field, before, after}]."""
    _guard(lib, root)
    updates = {int(k): dict(v) for k, v in updates.items()}
    sources = {i: f.pop("_source", "") for i, f in updates.items()}
    known = _known_types(lib)
    for fields in updates.values():
        _check_fields(fields, known, allow_types)
    current = {r["id"]: r for r in read_refs(lib, include_trash=True)}
    for ref_id, fields in updates.items():
        if ref_id not in current:
            raise LibraryError(f"no entry {ref_id}")
        if "keywords" in fields:
            old = {k.strip() for k in keywords_of(current[ref_id]["keywords"])}
            lost = sorted(old - {k.strip() for k in keywords_of(fields["keywords"])})
            if lost:
                raise LibraryError(f"an update may not remove keywords (entry {ref_id}: {lost}); keywords are removed "
                                   "only with untag or retag")
    # only the values that differ are written, stamped and logged; an entry with no change is left alone
    updates = {i: {k: v for k, v in f.items() if str(current[i][k]) != str(v)} for i, f in updates.items()}
    updates = {i: f for i, f in updates.items() if f}
    if not updates:
        return []

    def work(c, s, now):
        rows = []
        for ref_id, fields in updates.items():
            cols = list(fields)
            cur = c.execute(f"select {','.join(cols)} from {s}.refs where id=?", (ref_id,)).fetchone()
            if cur is None:
                raise LibraryError(f"no entry {ref_id}")
            c.execute(f"update {s}.refs set {', '.join(k + '=?' for k in cols)}, record_last_updated=? where id=?",
                      list(fields.values()) + [now, ref_id])
            _stamp(c, s, ref_id)
            rows += [{"action": "update", "id": ref_id, "field": k, "before": b, "after": fields[k],
                      "source": sources.get(ref_id, "")} for k, b in zip(cols, cur)]
        return rows
    return _write(lib, root, work, log_dir, source, baseline=baseline)


def clean_name(name):
    return re.sub(r"[^A-Za-z0-9_.\-]", "", Path(name).stem)[:46] + ".pdf"


def _copy_pdf(data, src):
    """Copy a PDF into a new Data/PDF/<ten digits>/ folder; (folder, path relative to Data/PDF)."""
    n = int(time.time() * 1000) % 10**10
    while (data / "PDF" / f"{n:010d}").exists():
        n = (n + 1) % 10**10
    folder = data / "PDF" / f"{n:010d}"
    folder.mkdir(parents=True)
    rel = f"{folder.name}/{clean_name(Path(src).name)}"
    shutil.copy2(src, data / "PDF" / rel)
    return folder, rel


def write_batch(lib, root, adds=(), attaches=None, log_dir=None, source="", allow_types=(), baseline=False):
    """Add entries and attach PDFs to active entries in one transaction with one backup.
    adds: [{"fields": {column: value}, "pdf": path or None, "source": text}];
    attaches: {ref_id: path or {"pdf": path, "source": text}} (one PDF per entry, linked at its next file position).
    Every row is checked before anything is copied or written; any problem refuses the whole batch.
    Returns {"added": [new ids in the order of adds], "log": change rows}."""
    _guard(lib, root)
    adds = [{**a, "fields": dict(a["fields"])} for a in adds]
    att = {}
    for k, v in (attaches or {}).items():
        att[int(k)] = dict(v) if isinstance(v, dict) else {"pdf": v}
    known = _known_types(lib)
    for a in adds:
        _check_fields(a["fields"], known, allow_types)
    current = {r["id"]: r for r in read_refs(lib, include_trash=True)}
    problems = []
    for rid, v in att.items():
        if rid not in current:
            problems.append(f"no entry {rid}")
        elif current[rid]["trash_state"]:
            problems.append(f"entry {rid} is in the trash")
        if not Path(v["pdf"]).is_file():
            problems.append(f"no PDF {v['pdf']}")
    problems += [f"no PDF {a['pdf']}" for a in adds if a.get("pdf") and not Path(a["pdf"]).is_file()]
    if problems:
        raise LibraryError("; ".join(problems) + "; nothing was written")
    if not adds and not att:
        return {"added": [], "log": []}
    _, data, _ = paths(lib)
    folders = []
    try:
        for item in list(adds) + list(att.values()):
            if item.get("pdf"):
                folder, item["rel"] = _copy_pdf(data, item["pdf"])
                folders.append(folder)
    except OSError as e:
        for p in folders:
            shutil.rmtree(p, ignore_errors=True)
        raise LibraryError(f"a PDF could not be copied ({e}); nothing was written") from e
    new_ids = []

    def work(c, s, now):
        rows = []
        for n, a in enumerate(adds):
            fields = a["fields"]
            cols = list(fields) + ["added_to_library", "record_last_updated"]
            vals = list(fields.values()) + [now, now]
            if s == "main":
                cur = c.execute(f"insert into main.refs ({','.join(cols)}) values ({','.join('?' * len(cols))})", vals)
                new_ids.append(cur.lastrowid)
            else:
                c.execute(f"insert into sdb.refs (id,{','.join(cols)}) values ({','.join('?' * (len(cols) + 1))})",
                          [new_ids[n]] + vals)
            rid = new_ids[n]
            _stamp(c, s, rid)
            if a.get("rel"):
                c.execute(f"insert into {s}.file_res (refs_id, file_path, file_type, file_pos) values (?,?,1,0)",
                          (rid, a["rel"]))
            rows += [{"action": "add", "id": rid, "field": k, "before": "", "after": v, "source": a.get("source", "")}
                     for k, v in fields.items()]
            if a.get("rel"):
                rows.append({"action": "add", "id": rid, "field": "pdf", "before": str(a["pdf"]), "after": a["rel"],
                             "source": a.get("source", "")})
        for rid, v in att.items():
            pos = c.execute(f"select coalesce(max(file_pos), -1) + 1 from {s}.file_res where refs_id=?",
                            (rid,)).fetchone()[0]
            c.execute(f"insert into {s}.file_res (refs_id, file_path, file_type, file_pos) values (?,?,1,?)",
                      (rid, v["rel"], pos))
            c.execute(f"update {s}.refs set record_last_updated=? where id=?", (now, rid))
            _stamp(c, s, rid)
            rows.append({"action": "attach", "id": rid, "field": "pdf", "before": str(v["pdf"]), "after": v["rel"],
                         "source": v.get("source", "")})
        return rows
    try:
        log = _write(lib, root, work, log_dir, source, pdf_folders=folders, baseline=baseline)
    except LibraryError:
        for p in folders:
            if p.exists():
                shutil.rmtree(p)
        raise
    return {"added": new_ids, "log": log}


def add_reference(lib, root, fields, pdf_path=None, log_dir=None, source="", allow_types=(), baseline=False):
    """Add one entry, with an optional PDF copied into Data/PDF/<ten digits>/. Returns the new id."""
    out = write_batch(lib, root, adds=[{"fields": fields, "pdf": pdf_path}], log_dir=log_dir, source=source,
                      allow_types=allow_types, baseline=baseline)
    return out["added"][0]


def attach_pdfs(lib, root, table, log_dir=None, source="", baseline=False):
    """table: {ref_id: PDF path}. Copies each PDF and links it to that active entry. Returns the change rows."""
    return write_batch(lib, root, attaches=table, log_dir=log_dir, source=source, baseline=baseline)["log"]


def add_keywords(lib, root, table, prefixes, log_dir=None, source="", baseline=False):
    """table: {ref_id: [keyword, ...]}. Appends the keywords not yet present; every one must start with a prefix."""
    _guard(lib, root)
    prefixes = tuple(p for p in prefixes if p)
    if not prefixes:
        raise LibraryError("give the allowed keyword prefixes")
    for rid, kws in table.items():
        bad = [k for k in kws if not k.startswith(prefixes)]
        if bad:
            raise LibraryError(f"keywords outside the vocabulary {prefixes} for entry {rid}: {bad}")
    current = {r["id"]: r for r in read_refs(lib, include_trash=True)}
    updates = {}
    for rid, kws in table.items():
        rid = int(rid)
        if rid not in current:
            raise LibraryError(f"no entry {rid}")
        have = keywords_of(current[rid]["keywords"])
        seen = {k.strip().lstrip("*") for k in have}
        add = []
        for k in kws:
            if k not in seen:
                add.append(k)
                seen.add(k)
        if add:
            updates[rid] = {"keywords": "\r".join(have + add)}
    if not updates:
        return []
    return update_refs(lib, root, updates, log_dir, source, baseline=baseline)


def _bare(k):
    """A keyword as compared: without surrounding white space or a leading '*'."""
    return k.strip().lstrip("*")


def plan_keyword_edits(lib, rows, prefixes):
    """rows: [{"id", "remove"}] (untag) or [{"id", "old", "new"}] (retag), in file order.
    Returns ({entry id: (keywords before, keywords after)}, [failures]). Nothing is written.
    A keyword removed or added must start with a prefix; a removed keyword must be in the entry (compared without
    white space or a leading '*'); the entry must be active; within one batch, a row whose old keyword is the new
    keyword of an earlier row of the same entry, or the reverse (a chain), is refused. retag replaces the first
    occurrence of old with new; when new is already there, old is only removed. Every occurrence of a removed
    keyword goes. The order of the other keywords is kept."""
    prefixes = tuple(p for p in prefixes if p)
    if not prefixes:
        return {}, ["give the allowed keyword prefixes"]
    current = {r["id"]: r for r in read_refs(lib, include_trash=True)}
    failures, work, olds, news = [], {}, {}, {}
    for n, row in enumerate(rows, start=2):
        where = f"row {n}"
        try:
            rid = int(str(row.get("id", "")).strip())
        except ValueError:
            failures.append(f"{where}: not an entry id ({row.get('id')!r})")
            continue
        if rid not in current:
            failures.append(f"{where}: no entry {rid}")
            continue
        if current[rid]["trash_state"]:
            failures.append(f"{where}: entry {rid} is in the trash")
            continue
        retag = "old" in row
        old = _bare(row.get("old" if retag else "remove", "") or "")
        new = _bare(row.get("new", "") or "") if retag else None
        if not old or (retag and not new):
            failures.append(f"{where}: entry {rid}: a keyword is missing")
            continue
        bad = [k for k in [old] + ([new] if retag else []) if not k.startswith(prefixes)]
        if bad:
            failures.append(f"{where}: entry {rid}: {bad} outside the prefixes {list(prefixes)}")
            continue
        have = work.setdefault(rid, keywords_of(current[rid]["keywords"]))
        if old not in [_bare(k) for k in have]:
            failures.append(f"{where}: entry {rid} does not hold {old!r}")
            continue
        if retag:
            if old in news.get(rid, set()) or new in olds.get(rid, set()):
                failures.append(f"{where}: entry {rid}: a chain of replacements in one batch is refused ({old} to {new})")
                continue
            olds.setdefault(rid, set()).add(old)
            news.setdefault(rid, set()).add(new)
            if new in [_bare(k) for k in have]:
                work[rid] = [k for k in have if _bare(k) != old]
            else:
                first = next(i for i, k in enumerate(have) if _bare(k) == old)
                work[rid] = [new if i == first else k for i, k in enumerate(have) if i == first or _bare(k) != old]
        else:
            work[rid] = [k for k in have if _bare(k) != old]
    plan = {rid: (current[rid]["keywords"], "\r".join(kws)) for rid, kws in work.items()
            if "\r".join(kws) != current[rid]["keywords"]}
    return plan, failures


def edit_keywords(lib, root, rows, prefixes, log_dir, source, apply=False, baseline=False):
    """Remove (untag) or replace (retag) keywords; a dry run unless apply. Returns the plan {entry id: (before, after)}.
    Refuses the whole batch when any row fails, when source is empty, or when there is no log folder. Writes in one
    transaction with one backup, through the guards of _write."""
    if not (source or "").strip():
        raise LibraryError("a keyword removal needs --source (the records or the request behind it)")
    if not log_dir:
        raise LibraryError("a keyword removal needs --log, so that each entry is logged with its keywords before and after")
    _guard(lib, root)
    plan, failures = plan_keyword_edits(lib, rows, prefixes)
    if failures:
        raise LibraryError("nothing was written; " + "; ".join(failures))
    if not apply or not plan:
        return plan
    action = "retag" if any("old" in r for r in rows) else "untag"

    def work(c, s, now):
        out = []
        for rid, (before, after) in plan.items():
            cur = c.execute(f"select keywords from {s}.refs where id=?", (rid,)).fetchone()
            if cur is None or cur[0] != before:
                raise LibraryError(f"entry {rid} changed since it was read")
            c.execute(f"update {s}.refs set keywords=?, record_last_updated=? where id=?", (after, now, rid))
            _stamp(c, s, rid)
            out.append({"action": action, "id": rid, "field": "keywords", "before": before, "after": after})
        return out
    _write(lib, root, work, log_dir, source, baseline=baseline)
    return plan


def info(lib):
    enl, data, sdb = paths(lib)
    out = {"library": str(enl), "format_facts_observed_with": TESTED_ENDNOTE}
    for name, p in (("enl", enl), ("sdb", sdb)):
        try:
            assert_not_open(p)
            out[f"{name}_lock"] = "readable"
            out[f"{name}_journal_mode"] = _journal_mode(p)
        except LibraryError as e:
            out[f"{name}_lock"] = str(e)
    if out["enl_lock"] == "readable":
        refs = read_refs(lib, include_trash=True)
        out["active"] = sum(1 for r in refs if not r["trash_state"])
        out["in_trash"] = sum(1 for r in refs if r["trash_state"])
        out["check"] = check(lib) if out["sdb_lock"] == "readable" else "not run (sdb.eni locked)"
        out["pdf_index_mismatches"] = index_text(lib)
    b = backup_root(lib)
    folders = [p for p in b.iterdir() if p.is_dir()] if b.is_dir() else []
    out["backups"] = len(folders)
    out["backup_rule"] = f"kept after a checked write: most recent {KEEP_BACKUPS}, most recent baselines {KEEP_BASELINES}"
    out["backup_size_mb"] = round(sum(f.stat().st_size for p in folders for f in p.rglob("*") if f.is_file()) / 1e6, 1)
    return out


# ---------- command line ----------

def split_root(argv):
    root, rest, i = None, [], 0
    while i < len(argv):
        if argv[i] == "--root" and i + 1 < len(argv):
            root, i = argv[i + 1], i + 2
        elif argv[i].startswith("--root="):
            root, i = argv[i].split("=", 1)[1], i + 1
        else:
            rest.append(argv[i])
            i += 1
    return root, rest


def main(argv):
    import argparse
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    root_arg, rest = split_root(argv)
    ap = argparse.ArgumentParser(prog="endnote_lib.py", description="Read and maintain a project EndNote library.")
    ap.add_argument("--version", action="version", version=f"endnote_lib.py {VERSION}")
    ap.add_argument("command", choices=("info", "list", "types", "check", "backup", "restore", "update", "add",
                                        "attach", "tag", "untag", "retag"))
    ap.add_argument("tag_name", nargs="?", help="restore: the backup folder name")
    ap.add_argument("--lib")
    ap.add_argument("--json")
    ap.add_argument("--csv")
    ap.add_argument("--pdf")
    ap.add_argument("--prefixes")
    ap.add_argument("--keyword")
    ap.add_argument("--no-pdf", action="store_true")
    ap.add_argument("--source", default="")
    ap.add_argument("--log")
    ap.add_argument("--allow-type", type=int, action="append", default=[])
    ap.add_argument("--baseline", action="store_true")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(rest)
    root = Path(root_arg).resolve() if root_arg else Path.cwd().resolve()
    if a.lib:
        lib, cfg = (Path(a.lib) if Path(a.lib).is_absolute() else root / a.lib), {}
    else:
        try:
            cfg = library_config(root)
        except LibraryError as e:
            print(f"Unusable input: {e}", file=sys.stderr)
            return 2
        lib = cfg["lib"]
    a.log = a.log or cfg.get("log")
    a.prefixes = a.prefixes if a.prefixes is not None else cfg.get("prefixes", "")
    log = (Path(a.log) if Path(a.log).is_absolute() else root / a.log) if a.log else None
    if not paths(lib)[0].is_file():
        print(f"No library {lib}", file=sys.stderr)
        return 2
    try:
        if a.command == "info":
            for k, v in info(lib).items():
                print(f"{k}: {v}")
        elif a.command == "list":
            for r in read_refs(lib):
                if a.keyword and a.keyword not in [k.strip() for k in keywords_of(r["keywords"])]:
                    continue
                if a.no_pdf and r["files"]:
                    continue
                first = r["author"].split("\r")[0].split(",")[0]
                print(f"{r['id']}\t{r['year']}\t{first}\t{r['title']}")
        elif a.command == "types":
            for t, n, title in types(lib):
                print(f"{t}\t{n}\t{title}\t{type_label(t)}")
        elif a.command == "check":
            r = check(lib)
            print(r)
            return 0 if r == "ok" else 1
        elif a.command == "backup":
            check_location(lib, root)
            print(backup(lib, baseline=True))
        elif a.command == "restore":
            if not a.tag_name:
                print("restore needs the backup folder name", file=sys.stderr)
                return 2
            print(f"restored {a.tag_name}; the state before is in {restore(lib, root, a.tag_name, log, a.source)}")
            print(f"PDF index mismatches: {index_text(lib)}")
        elif a.command in ("update", "add", "attach"):
            if not a.json:
                print(f"{a.command} needs --json", file=sys.stderr)
                return 2
            data = json.loads(Path(a.json).read_text(encoding="utf-8"))
            if a.command == "update":
                rows = update_refs(lib, root, data, log, a.source, a.allow_type, a.baseline)
                print(f"fields written: {len(rows)}")
            elif a.command == "attach":
                rows = attach_pdfs(lib, root, data, log, a.source, a.baseline)
                print(f"PDFs attached: {len(rows)}")
            else:
                print(f"added entry {add_reference(lib, root, data, a.pdf, log, a.source, a.allow_type, a.baseline)}")
        elif a.command == "tag":
            if not a.csv:
                print("tag needs --csv", file=sys.stderr)
                return 2
            table = {}
            with open(a.csv, encoding="utf-8-sig") as fh:
                for r in csv.DictReader(fh):
                    table.setdefault(int(r["id"]), []).extend(k.strip() for k in r["keywords"].split(";") if k.strip())
            rows = add_keywords(lib, root, table, a.prefixes.split(","), log, a.source, a.baseline)
            print(f"entries changed: {len(rows)}")
        elif a.command in ("untag", "retag"):
            if not a.csv:
                print(f"{a.command} needs --csv", file=sys.stderr)
                return 2
            with open(a.csv, encoding="utf-8-sig") as fh:
                table = list(csv.DictReader(fh))
            if a.command == "untag":
                rows = [{"id": r["id"], "remove": k.strip()} for r in table for k in r["keywords"].split(";") if k.strip()]
            else:
                rows = [{"id": r["id"], "old": r["old"], "new": r["new"]} for r in table]
            plan = edit_keywords(lib, root, rows, a.prefixes.split(","), log, a.source, a.apply, a.baseline)
            for rid, (before, after) in plan.items():
                print(f"{rid}\t{before.replace(chr(13), '; ')}\t->\t{after.replace(chr(13), '; ')}")
            print(f"entries {'changed' if a.apply else 'that would change'}: {len(plan)}"
                  + ("" if a.apply else "; dry run, nothing written: add --apply to write"))
    except LibraryError as e:
        print(f"Refused: {e}", file=sys.stderr)
        return 1
    except (ValueError, KeyError, json.JSONDecodeError) as e:
        print(f"Unusable input: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
