# Changelog

Each release is an annotated git tag. A beta has a tag only, with no GitHub release page.

## Unreleased

### New

- **Project library as a PDF store.** `endnote_lib.py attach` links a PDF to an existing active entry. `add.py` attaches the PDF when the paper is held without one, and takes `pdf=oa` (the open-access PDF address OpenAlex gives for the DOI). The new `attach.py` attaches PDFs by entry id. The new `import_pdfs.py` identifies a folder of given PDFs, by the DOI printed on them or by a title search, and writes the list for `add.py`. `ocr_pdf.py --pdfs` reads scans that are not yet in the library. A download that fails its check is kept in `sources/library-pending/` with its reason.

### Changed

- `add.py`, `attach.py` and `endnote_lib.write_batch` check every row first, then write the whole batch in one transaction with one backup. One bad row refuses the batch.
- Backups of a project library leave out `pdb.eni` (EndNote's PDF search index, most of their size; the helper never writes it), and a restore leaves it alone. `restore` and `info` list the rows of that index whose file is not linked to their entry: after a restore, EndNote's PDF search can show the wrong entry. After a write that passes `check`, the most recent backup and the 2 most recent baselines are kept: the start of a task (`--baseline`), a `backup` command, and the state before a `restore`. Older dated backups are removed. **The first write after upgrading removes the older dated backups of each project library.** Other folders in `library-backups/` are left alone.
- The term list advice is now EndNote's Update List, with the help page cited; Recover Library made a copy without term lists. The message for a disagreement between the two library files no longer names an EndNote command.
- **Entry types.** `add.py` gives each record the EndNote type of its record type: reports, theses, books, edited books, datasets and standards; published conference papers as Conference Proceedings and preprints as Electronic Article. Before, it wrote reports, conference papers and preprints as Journal Articles. DataCite "text" records are held back unless the list names a type (new `type` column). The numbers come from `endnote_types.json`, measured by the new `calibrate_types.py` on EndNote 2025.4.1 (build 20759); `--types` is optional. `apply.py` changes the type of an entry only when it is a Journal Article. The series of a standard is not written, because EndNote shows that field as Section Title; the log says so.
- **`load_enw.py`** loads an EndNote Import (`.enw`) file, also without DOIs. **`check_types.py`** lists Journal Article entries whose DOI record is of another type, and changes nothing.
- A service that answers with an error (for example 429) is reported as an error, not taken as "no record".
- Each PDF of a batch has its own temporary folder (`add.py`, `attach.py`): two papers with the same shortened file name could be given the same PDF in `add.py` 1.2 and `attach.py` 1.0.
- `endnote_lib.py untag` and `retag` remove or replace keywords: a dry run unless `--apply`, prefixes, `--source` and `--log` required, and one failed row refuses the batch. The `library-metadata` skill moves an entry to a deeper reading depth from the reading records without asking; any other removal needs the user's agreement. `proj:no-pdf` is retired in favour of the attachments.
- `endnote_lib.py list --no-pdf` and the server's `search_references(no_pdf=True)` list entries with no linked file.
- When the library is open in EndNote, the `library-metadata` skill asks the user to close it and checks once more, instead of stopping.
- **One registration for every project library.** A project names its library in `sources/references/library.json` (library, log folder, keyword prefixes), which `project.py init --library` writes. `endnote-project` is registered once at user scope with `ENDNOTE_PROJECT_LIBRARY=1` and serves the library of whichever project the session is in; a new `library_info` tool names it. `endnote_lib.py` takes `--lib`, `--log` and `--prefixes` from the same file. The `endnote` registration of the independent library is unchanged.

### Script versions

`endnote_lib` 1.4, `add` 1.3, `apply` 1.2, `libmeta` 1.3, `ocr_pdf` 1.1, `attach` 1.1, `import_pdfs` 1.1, `load_enw` 1.0, `check_types` 1.0, `calibrate_types` 1.0, `project` 1.5.

### Upgrading

Add `attach`, `untag` and `retag`, and the `library.json` text, to the `endnote_lib.py` line in your `machine.md` (see `claude-md/user-files/machine.example.md`), then run `python deploy.py doctor`. For each project library: write `sources/references/library.json` (or run `project.py init --library`), replace the old path line of its "Project library" block with the one in `claude-md/project-library-block.md`, and remove its local-scope `endnote-project` registration; then register `endnote-project` once at user scope (`mcp/endnote/README.md`).

## v1.0.0-beta.2

Beta version tested on Windows and Linux.

This release now includes an option to hold an editable project library and for runs to be held in topic subfolders of the outputs folder (e.g. for phases of work in a large project); see README for further details.

### New

- **Project EndNote library.** A project can keep its papers in its own EndNote library under `sources/references/`. Writes go only through `scripts/endnote_lib.py`, which refuses any other library and any protected path, refuses while EndNote has the library open, and backs up before each write. `project.py init --library` adds the "Project library" block to the project `CLAUDE.md`. The read-only server is registered a second time for the project library (`endnote-project`). See README, "A project EndNote library".
- **`library-metadata` skill.** Finds verified metadata for library entries from their PDFs (arXiv, CrossRef, DataCite, OpenAlex), adds papers by DOI with or without a PDF, and appends keywords, writing only through `endnote_lib.py`.
- **Topic folders for run outputs.** `outputs/TOPICS.md` sets the layout: flat (`outputs/<task>/`) or topics (`outputs/<topic>/<task>/`). New `run_control.py` commands `layout`, `topics` and `where`. `project.py init --apply` in a new project takes `--topics`, `--flat` or `--layout-later`. A flat project, also one with runs, may record topic prefixes for its task names. `check_records.py` check 14 checks the file. See README, "Starting a project".
- **EndNote server.** Entries in the trash are left out by default; `search_references` takes an exact keyword filter; `search_by_file_name` finds entries by the name of a linked file; `read_linked_file_text` takes a page range and reports a PDF with no text layer.
- `deploy.py --version` and `skills/check_frontmatter.py --version`.

### Changed

- The hooks find the project root from the session folder upwards, so a session started in a subfolder of a project is covered.
- `run_control.py` and `check_records.py` read `git status` with `-z`, so a path with a space is matched to its task folder.
- The blank prompt template is rewritten. The literature-synthesis and reanalysis-triage templates take their output folder from the run control `start`.
- The project templates, the README files and the skill texts are brought up to date with the topic layout. The project template no longer has a "Project progress" section; the handoff holds that state.

### Script versions

`run_control` 1.6, `check_records` 1.5, `project` 1.4, `hook_push_check` 1.3, `hook_guard` 1.2, `hook_confirm` 1.2, `wrapup_status` 1.2, `archive_control` 1.1, `endnote_lib` 1.1, `outputs_layout` 1.1, `rotate_records` 1.1, `check_docx_skill` 1.0, `log_retention` 1.0, `deploy` 1.0.

### Tested

- 444 unit tests pass on Windows with Python 3.14. CI runs them on Windows, macOS and Linux with Python 3.12 for each push to `main`.
- A clean install on Linux (Ubuntu 24.04, Python 3.13) passed on `v1.0.0-beta.1`: the unit tests, `deploy.py init`, `apply`, `doctor` and `hooks`, a session quoting both marker lines, the data guard, and the `analysis-adversary` fixture. The project library and the topic layout came later and have been used on Windows only.
- macOS is tested by CI only. v1.0 follows a clean install on macOS.

### Upgrading from v1.0.0-beta.1

1. Run `python deploy.py status`, then `python deploy.py apply`. This installs the new scripts (`endnote_lib.py`, `outputs_layout.py`) and the `library-metadata` skill.
2. `init` never changes an existing `machine.md`. Copy the new run control line (`where`, `layout`, `topics`) and the `project.py` and `endnote_lib.py` text from `claude-md/user-files/machine.example.md` into your own `machine.md` by hand, then run `python deploy.py doctor`.
3. Existing projects keep the flat layout and need no change.

## v1.0.0-beta.1

First public beta. The scripts, the tests and a scratch install were tested on Windows, macOS and Linux with Python 3.12 (CI), and on Windows with Python 3.14. Sessions, hooks and skills had been used on Windows only.
