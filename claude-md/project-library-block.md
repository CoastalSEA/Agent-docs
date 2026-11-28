## Project library

- The project library is named in `sources/references/library.json`: `library` (the `.enl` file in that folder), `log` (the log folder) and `prefixes` (the keyword prefixes). Read it through the MCP server `endnote-project`; add and correct entries only through `endnote_lib.py` (in `machine.md`), which takes the library, log folder and prefixes from that file, with `--source "<source of the values>"`.
- Downloaded papers go into the library, not into loose files; this replaces the naming rule for downloaded references above. A paper cited in older notes by file name is found in the library by file name or by title and author.
- When the helper refuses because the library is open in EndNote, ask the user to close it and wait; if it still refuses, stop.
- Keywords: `read:full`, `read:partial` and `read:none` for reading depth (from the reading records, never from an abstract), and `proj:<topic>` for project topics. Select papers by keyword, not by EndNote group.
