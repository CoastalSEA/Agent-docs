# endnote

MCP server providing read-only access to an EndNote library: search references, retrieve
full records, list linked files, find entries by the name of a linked file, and extract text from linked PDFs.
Entries in the trash are left out unless a tool is asked to include them.

- `endnote_server.py`: the server code
- `docs/endnote-mcp-spec.md`: the spec (allowed/prohibited/approval/verification, schema
  grounding, implementation and test status)
- `docs/endnote-mcp-prompt.md`: the prompt used to generate the spec
- `docs/endnote-cli-review.md`: comparison against the third-party `endnote-cli` alternative,
  and the acceptance-test results from bringing this server online at user (global) scope

## Setup

The server needs Python 3 with the `mcp` and `pypdf` packages (`pypdf` reads the text of linked PDFs). Install them into the interpreter that will run the server:

```
<python> -m pip install mcp pypdf
```

Register the server at user scope, with the path of your library. Run the command from a shell that keeps the `--` (Git Bash or a Unix shell; PowerShell 5.1 drops it and the registration fails):

```
claude mcp add endnote -s user -e ENDNOTE_LIBRARY_PATH="<path to the .enl file>" -- <python> "<path to this folder>/endnote_server.py"
```

Then start a new session, because a server added during a session loads only in the next one. `claude mcp get endnote` should show `Connected`, and one `search_references` call confirms that the tools work. The spec was tested with `mcp` 2.1.1; 2.3.0 starts and answers `search_references`. Do not run the check from the repository root: the `mcp/` folder here can be imported in place of the `mcp` package.

## Project library

A project that keeps its papers in a project library names it in `sources/references/library.json` (`{"library": "<name>.enl", "log": "<folder>", "prefixes": "read:,proj:"}`; `project.py init --library` writes it, see `claude-md/project-library-block.md`). One second registration of the same server, with no path, serves the project library of whichever project a session is in. The user-scope `endnote` registration, which serves the independent library, is left as it is. Register once, at user scope:

```
claude mcp add endnote-project -s user -e ENDNOTE_PROJECT_LIBRARY=1 -- <python> "<path to this folder>/endnote_server.py"
```

At each call the server looks for `sources/references/library.json` in the folder the session started in (`CLAUDE_PROJECT_DIR`, which Claude Code sets for MCP servers) or a folder above it. `library` must be the name of a `.enl` file in that folder, not a path, so this registration never serves a library elsewhere. In a folder with no such file every tool returns "No project library"; `library_info` names the library served. A local-scope `endnote-project` registration made for one project overrides this one there: remove it with `claude mcp remove endnote-project -s local` from that project root.

A session in a project then has both: `mcp__endnote__*` reads the independent library and `mcp__endnote-project__*` reads the project library. `citation-check` and `literature-search` use the project registration when the project `CLAUDE.md` names it. Start a new session after registering, and after any change to the server code: a running server is not reloaded.

The server stays read only for both. Entries of the project library are added and corrected only through `scripts/endnote_lib.py` (see `scripts/README.md`), which refuses to write to any library outside `sources/references/` of the project and to any protected path.

- `library_info` names the library the server reads or, in project mode, says why there is none. It also gives the number of entry types it can name.
- `search_references` takes `keyword` for an exact keyword (for example `read:full`; a substring search on `read:full` is loose), `no_pdf` for entries with no linked file (with an empty query, every such entry) and `include_trash`.
- `get_reference` returns the entry type name with the integer (all 55 types in `skills/library-metadata/endnote_types.json`, as `search_references` does; an integer that is not there has no name), whether the entry is in the trash, and its linked files.
- `search_by_file_name` finds entries by the name of a linked file, for notes that cite papers by file name.
- `read_linked_file_text` takes `first_page` and `last_page`, and says when a PDF has no text layer. The server does no OCR; the `library-metadata` skill has an OCR step.
- A library open in EndNote cannot be read; the lock is per library file, so the other library stays readable.
