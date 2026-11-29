r"""
EndNote MCP server: read-only access to an EndNote library for sourcing references.

Inputs:  an EndNote .enl library file, named in one of two ways (there is no default):
         ENDNOTE_LIBRARY_PATH=<path to the .enl file> serves that library (the independent
         library); ENDNOTE_PROJECT_LIBRARY=1 serves the project library named in
         <project>/sources/references/library.json, found at each call from the folder the
         session started in (CLAUDE_PROJECT_DIR, else the working folder) or a folder above it.
         The file names a library file in that folder only ({"library": "<name>.enl", ...}),
         so this mode can never serve a library elsewhere.
         Test history: docs/endnote-mcp-spec.md.
Outputs: MCP tools returning bibliographic records, search results, and text
         extracted from linked files (e.g. PDFs). No field is ever written back.
Model:   none (data access only). Built against docs/endnote-mcp-spec.md.
Package: mcp 2.1.1 (Python MCP SDK, MCPServer class), pypdf for PDF text extraction.
Date:    2026-08-28.
Changed: 2026-09-27. get_reference and search_references now return EndNote's
         DOI field (column electronic_resource_number) under the key "doi",
         exactly as stored. Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }270926$
Changed: 2026-11-08. ENDNOTE_LIBRARY_PATH is required; the built-in default path
         was removed. Created using: $\text {Created using: }\ claude-sonnet-5-5-\text{v}5.5-\text {date: }081126$
Changed: 2026-11-21. Entries in the trash are left out unless include_trash is set;
         search_references takes an exact keyword filter; get_reference returns the
         entry type name and the linked files; search_by_file_name finds entries by
         the name of a linked file; read_linked_file_text takes a page range and says
         when a PDF has no text layer. One registration serves one library: a project
         library is served by a second registration (see README.md).
         Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }211126$
Changed: 2026-11-28. ENDNOTE_PROJECT_LIBRARY=1: one registration serves the project library of
         whichever project the session is in, from sources/references/library.json; a session
         outside a project gets a "no project library" error from every tool.
         Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }281126$
Changed: 2026-11-29. The names of all entry types come from
         skills/library-metadata/endnote_types.json; search_references returns them too, and
         library_info says how many were read.
         Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }291126$

Every database connection opens the .enl file with SQLite's mode=ro URI flag,
so a write attempt fails at the driver level rather than relying on this code
never issuing one. Linked files are opened for reading only.

Every tool checks up front that the library file can actually be opened.
EndNote holds an exclusive OS-level lock on a .enl file while it is open in
the application, which otherwise surfaces as an opaque driver error. That
check turns it into a clear, actionable message returned to the caller
instead. This server never tries to close EndNote itself.
"""
import json
import os
import sqlite3
import urllib.parse
from pathlib import Path

from mcp.server.mcpserver import MCPServer

LIBRARY_PATH = os.environ.get("ENDNOTE_LIBRARY_PATH")
PROJECT_MODE = os.environ.get("ENDNOTE_PROJECT_LIBRARY") == "1"
if not LIBRARY_PATH and not PROJECT_MODE:
    raise SystemExit("Neither ENDNOTE_LIBRARY_PATH nor ENDNOTE_PROJECT_LIBRARY is set. Register the server with "
                     "-e ENDNOTE_LIBRARY_PATH=<path to the .enl file>, or with -e ENDNOTE_PROJECT_LIBRARY=1 "
                     "for the project library named in sources/references/library.json.")
LIBRARY_JSON = Path("sources") / "references" / "library.json"

REF_FIELDS = [
    "id", "author", "year", "title", "abstract", "keywords", "url", "notes",
    "reference_type", "secondary_title", "volume", "number", "pages",
    "publisher", "isbn",
]

# Output key -> refs column, where the key differs from the column name.
# The DOI lives in EndNote's "Electronic Resource Number" field, not in url.
# Values are returned as stored: bare 10.x, https://doi.org/ links, doi:
# prefixes and non-DOI text all occur, so callers must normalise.
REF_COLUMNS = {"doi": "electronic_resource_number"}
REF_FIELDS.append("doi")

# Entry type names for the internal integers, from the table that the library-metadata skill writes with. The
# integers differ from those of EndNote XML export. An integer that is not in the table has no name.
TYPES_FILE = Path(__file__).resolve().parents[2] / "skills" / "library-metadata" / "endnote_types.json"


def type_names(path=TYPES_FILE) -> dict[int, str]:
    """{integer: type name}; empty when the table cannot be read (library_info then says so)."""
    try:
        table = json.loads(Path(path).read_text(encoding="utf-8"))["types"]
        return {int(v["id"]): name for name, v in table.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


TYPE_NAMES = type_names()

mcp = MCPServer("endnote")


class LibraryUnavailable(RuntimeError):
    """No library can be read; the message says why. Every tool returns it as an error."""


class LibraryLockedError(LibraryUnavailable):
    """The library file could not be opened, most likely because EndNote has it open."""


class NoProjectLibraryError(LibraryUnavailable):
    """In project mode, no usable sources/references/library.json at or above the session folder."""


def project_library(start) -> str:
    """The .enl file named in the nearest <folder>/sources/references/library.json at or above start."""
    start = Path(start).resolve()
    for d in [start, *start.parents]:
        f = d / LIBRARY_JSON
        if f.is_file():
            try:
                name = json.loads(f.read_text(encoding="utf-8")).get("library", "")
            except (ValueError, AttributeError) as exc:
                raise NoProjectLibraryError(f"{f} is not a JSON object with a 'library' name ({exc})") from exc
            if not isinstance(name, str) or not name.lower().endswith(".enl") or Path(name).name != name:
                raise NoProjectLibraryError(f"{f}: 'library' must be the name of a .enl file in that folder, "
                                            f"not a path ({name!r})")
            lib = f.parent / name
            if not lib.is_file():
                raise NoProjectLibraryError(f"{f} names {name}, which is not in {f.parent}")
            return str(lib)
    raise NoProjectLibraryError(f"No project library: there is no {LIBRARY_JSON.as_posix()} in {start} or a folder "
                                "above it. This server serves only a project library; the independent library "
                                "is read through its own registration.")


def _library() -> str:
    """The library this call reads: the fixed path, or the project library of the session folder."""
    if LIBRARY_PATH:
        return LIBRARY_PATH
    return project_library(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


def _ro_connect(path: str) -> sqlite3.Connection:
    """Open the library read-only, failing fast with a clear message if it is locked."""
    uri = "file:" + urllib.parse.quote(path) + "?mode=ro"
    con = None
    try:
        con = sqlite3.connect(uri, uri=True)
        # read a table: "select 1" need not read the file, and then does not find a lock (seen on Linux)
        con.execute("select count(*) from sqlite_master").fetchone()
    except sqlite3.OperationalError as exc:
        if con is not None:
            con.close()
        raise LibraryLockedError(
            f"Cannot open the EndNote library at '{path}': {exc}. This library is "
            "most likely open in the EndNote application, which locks the file of each "
            "open library (the lock is per library: other libraries stay readable). A "
            "library open in EndNote cannot be read. Close it in EndNote, then retry."
        ) from exc
    return con


def _pdf_root(library_path: str) -> Path:
    return Path(library_path).with_suffix(".Data") / "PDF"


def _keywords(value: str) -> list[str]:
    return [k.strip() for k in (value or "").split("\r") if k.strip()]


@mcp.tool()
def library_info() -> dict:
    """Which library this server reads: the mode, the library path, the project folder in project mode, and how
    many entry types it can name."""
    return {**_library_info(), "entry_types_named": len(TYPE_NAMES) or f"none: {TYPES_FILE} cannot be read"}


def _library_info() -> dict:
    if LIBRARY_PATH:
        return {"mode": "fixed path", "library": LIBRARY_PATH}
    start = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    try:
        return {"mode": "project library", "session_folder": start, "library": project_library(start)}
    except LibraryUnavailable as exc:
        return {"mode": "project library", "session_folder": start, "error": str(exc)}


@mcp.tool()
def search_references(query: str = "", limit: int = 20, keyword: str = "",
                      include_trash: bool = False, no_pdf: bool = False) -> list[dict]:
    """Search title, author, abstract, and keywords for a substring (an empty query matches every entry).
    keyword keeps only entries holding that exact keyword (for example read:full). no_pdf keeps only
    entries with no linked file. Each result has its entry type (integer and name). Entries in the trash are left out unless include_trash is set. Read-only."""
    try:
        con = _ro_connect(_library())
    except LibraryUnavailable as exc:
        return [{"error": str(exc)}]
    try:
        cur = con.cursor()
        like = f"%{query}%"
        trash = "" if include_trash else "trash_state = 0 and "
        if no_pdf:
            trash += "not exists (select 1 from file_res f where f.refs_id = refs.id) and "
        cur.execute(
            "select id, author, year, title, substr(abstract, 1, 300) as abstract_preview, url, "
            "electronic_resource_number as doi, keywords, reference_type, trash_state "
            f"from refs where {trash}(title like ? or author like ? or abstract like ? or keywords like ?) "
            "order by year desc",
            (like, like, like, like),
        )
        cols = [d[0] for d in cur.description]
        out = []
        for row in cur.fetchall():
            rec = dict(zip(cols, row))
            if keyword and keyword.strip() not in _keywords(rec["keywords"]):
                continue
            rec.pop("keywords")
            rec["reference_type_name"] = TYPE_NAMES.get(rec["reference_type"])
            if not include_trash:
                rec.pop("trash_state")
            out.append(rec)
            if len(out) >= limit:
                break
        return out
    finally:
        con.close()


@mcp.tool()
def search_by_file_name(name: str, limit: int = 20, include_trash: bool = False) -> list[dict]:
    """Find entries whose linked file path contains name (older notes cite papers by file name). Read-only."""
    try:
        con = _ro_connect(_library())
    except LibraryUnavailable as exc:
        return [{"error": str(exc)}]
    try:
        trash = "" if include_trash else "and r.trash_state = 0 "
        cur = con.execute(
            "select r.id, r.author, r.year, r.title, f.file_path from refs r join file_res f on f.refs_id = r.id "
            f"where f.file_path like ? {trash}order by r.id limit ?", (f"%{name}%", limit))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
    finally:
        con.close()


@mcp.tool()
def get_reference(ref_id: int) -> dict:
    """Return the full bibliographic record for one reference id. Read-only."""
    try:
        con = _ro_connect(_library())
    except LibraryUnavailable as exc:
        return {"error": str(exc)}
    try:
        cur = con.cursor()
        cols = ",".join(f"{REF_COLUMNS[f]} as {f}" if f in REF_COLUMNS else f for f in REF_FIELDS)
        cur.execute(f"select {cols}, trash_state from refs where id = ?", (ref_id,))
        row = cur.fetchone()
        if row is None:
            return {"error": f"no reference with id {ref_id}"}
        rec = dict(zip(REF_FIELDS + ["trash_state"], row))
        rec["in_trash"] = bool(rec.pop("trash_state"))
        rec["reference_type_name"] = TYPE_NAMES.get(rec["reference_type"])
    finally:
        con.close()
    try:
        rec["files"] = [f["file_path"] for f in _list_linked_files(ref_id)]
    except LibraryUnavailable as exc:
        rec["files"] = {"error": str(exc)}
    return rec


def _list_linked_files(ref_id: int) -> list[dict]:
    """Raises LibraryUnavailable if the library cannot be opened; callers must catch it."""
    con = _ro_connect(_library())
    try:
        cur = con.cursor()
        cur.execute("select file_path, file_type, file_pos from file_res where refs_id = ?", (ref_id,))
        rows = cur.fetchall()
    finally:
        con.close()
    pdf_root = _pdf_root(_library())
    results = []
    for file_path, file_type, file_pos in rows:
        resolved = pdf_root / file_path
        results.append({
            "file_path": file_path,
            "file_type": file_type,
            "file_pos": file_pos,
            "resolved_path": str(resolved),
            "exists": resolved.exists(),
        })
    return results


@mcp.tool()
def list_linked_files(ref_id: int) -> list[dict]:
    """List linked file attachments recorded for a reference id. Read-only."""
    try:
        return _list_linked_files(ref_id)
    except LibraryUnavailable as exc:
        return [{"error": str(exc)}]


@mcp.tool()
def read_linked_file_text(ref_id: int, file_index: int = 0, max_chars: int = 20000,
                          first_page: int = 1, last_page: int = 0) -> dict:
    """Extract text from one of a reference's linked files (e.g. a PDF), read-only.
    first_page and last_page (1-based, 0 for the last page) limit the pages read from a PDF."""
    try:
        files = _list_linked_files(ref_id)
    except LibraryUnavailable as exc:
        return {"error": str(exc)}
    if not files:
        return {"error": f"no linked files for reference id {ref_id}"}
    if file_index >= len(files):
        return {"error": f"file_index {file_index} out of range (0..{len(files) - 1})"}
    target = files[file_index]
    if not target["exists"]:
        return {"error": f"linked file not found on disk: {target['resolved_path']}"}
    path = target["resolved_path"]
    if path.lower().endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(path)
        pages = reader.pages[max(first_page, 1) - 1:(last_page or len(reader.pages))]
        text = "\n".join((page.extract_text() or "") for page in pages)
        if not text.strip():
            return {"file_path": target["file_path"], "text": "", "truncated": False, "pages": len(reader.pages),
                    "no_text_layer": True,
                    "message": "The PDF has no text layer in the pages read (probably a scan). Use the OCR "
                               "step of the library-metadata skill; this server does no OCR."}
    else:
        text = Path(path).read_text(errors="replace")
    return {
        "file_path": target["file_path"],
        "text": text[:max_chars],
        "truncated": len(text) > max_chars,
    }


if __name__ == "__main__":
    mcp.run()
