# Changelog

Each release is an annotated git tag. A beta has a tag only, with no GitHub release page.

## Unreleased

- **CI** installs `mcp` and `pypdf` (`tests/requirements-ci.txt`) and fetches the full history. `tests/run_ci.py` fails the run when a test of the EndNote tools or of reading PDFs is skipped. New tests start the EndNote server and call its tools with an MCP client. Without the package `mcp`, the server tests are skipped, also when they are run from the repository root, where the folder `mcp/` was taken for the package.
- **EndNote server.** On Linux, the server's check did not find the lock on a library, so a tool gave a "database is locked" error instead of the message that says what to do. The check now reads a table. Beta.3 and earlier have this error, which the first CI run of the server tests found. It was not seen on Windows or macOS.
- Two tests failed when the temporary folder had a short name or was a link. They now compare full paths.

## v1.0.0-beta.3

A project EndNote library can now serve as the project's store of PDFs: the agent can download, load and attach PDFs, add sources of any of the 55 EndNote types (by DOI, from a folder of supplied PDFs or from an `.enw` file) and edit keywords, while independent libraries stay read only. One EndNote server registration now serves every project library and names all 55 types, and changes to a library are checked, written as whole batches and protected by smaller, automatically pruned backups.

### New

- **PDFs.** `endnote_lib.py attach` links a PDF to an existing active entry; a linked PDF is never replaced. `add.py` attaches a PDF to a paper that is held without one, and `pdf=oa` downloads the open-access PDF that OpenAlex gives for the DOI. `attach.py` attaches PDFs by entry id. `import_pdfs.py` identifies a folder of supplied PDFs and writes the list for `add.py`. `ocr_pdf.py --pdfs` reads scans that are not yet in the library. A PDF must match its entry. A download that fails this check is kept in `sources/library-pending/` with the reason.
- **All EndNote types.** `endnote_types.json` holds the numbers of 55 entry types and the fields of 48 EndNote Import tags, measured with `calibrate_types.py` on EndNote 2025.4.1 (build 20759). Four numbers are confirmed by manual entries; the others come from the test import. A new `type` column in the `add.py` list takes any type name, and an unknown name is refused. The server (`get_reference`, `search_references`) and `endnote_lib.py types` show the names.
- **`load_enw.py`** loads an EndNote Import (`.enw`) file, also for sources without a DOI. Its metadata is not checked against a service. `.ris` files are not read.
- **`check_types.py`** lists Journal Article entries whose DOI record is of another type, and changes nothing.
- **Keyword edits.** `endnote_lib.py untag` and `retag` remove and replace keywords. They are a dry run unless `--apply`, need `--source` and `--log`, and refuse the whole batch when one row fails. The skill records a deeper reading depth from the reading records without asking. Before any other removal it shows the dry run and waits for agreement, also when the removal was asked for.
- **`library.json`.** A project names its library, log folder and keyword prefixes in `sources/references/library.json`, which `project.py init --library` writes. `endnote_lib.py` takes `--lib`, `--log` and `--prefixes` from it. `endnote-project` is registered once, at user scope with `ENDNOTE_PROJECT_LIBRARY=1`, and serves the library of the project the session is in. The `endnote` registration of an independent library is unchanged.
- **EndNote server.** `library_info` names the library that is read. `search_references` takes `no_pdf` and returns the entry type.
- `endnote_lib.py list --no-pdf` lists the entries with no linked file.

### Changed

- **Entry types.** Reports and published conference papers were written as Journal Articles. They are now Report and Conference Proceedings. arXiv and other preprints are Electronic Article. Theses, books, edited books, datasets and standards get the type of that name; they were held back before. DataCite "text" records are held back unless the list names a type, and peer reviews and comments always are. `apply.py` changes the type only of a Journal Article. The series of a standard is not written, because EndNote shows that field as Section Title; the log says so. `--types` is optional.
- **Batches.** `add.py`, `attach.py` and `load_enw.py` check every row and leave out those that fail, with the reason. The others are written in one transaction with one backup: all of them, or none if the helper refuses.
- **Backups.** They leave out `pdb.eni` (EndNote's PDF search index, which the helper never writes), and a restore leaves it alone. After a write that passes `check`, the most recent backup and the 2 most recent baselines are kept. A baseline is the start of a task (`--baseline`), a `backup` command, or the state before a `restore`. The backup of a failed write is removed when both files still equal it. **The first checked write after upgrading removes the older dated backups of that library: copy any you want to keep first.** Other folders in `library-backups/` are left alone.
- **Restore.** EndNote's PDF search can show the wrong entry after a restore. `restore` and `info` list the index rows that can cause this. References and PDFs are not affected. No remedy has been tested.
- **Term lists.** The advice is now Update List, which only adds terms, and Delete Term for an old one. Recover Library is no longer advised: it makes a copy without term lists.
- `proofread`: its summary is a numbered list of seven lines, with set words for the statement that citation accuracy was not checked.
- A service error (for example 429, too many requests) is reported as an error, and is not taken as "no record".
- When the library is open in EndNote, the skill asks the user to close it and checks once more. The helper never retries.

### Script versions

`endnote_lib` 1.5, `project` 1.5, `deploy` 1.1. In `library-metadata`: `add` 1.3, `apply` 1.2, `libmeta` 1.3, `ocr_pdf` 1.1, and new `attach` 1.1, `import_pdfs` 1.1, `load_enw` 1.0, `check_types` 1.0 and `calibrate_types` 1.0. The other scripts are as in beta.2.

### Tested

- 500 unit tests pass on Windows with Python 3.14. CI runs them on Windows, macOS and Linux with Python 3.12 when `main` is pushed.
- Added after the release: the CI run of this version (46262503685) passed with 479 tests passed and 21 skipped on each system. CI did not install `mcp` or `pypdf`, so it skipped all 12 tests of the EndNote server and 8 tests that read PDFs; one more needs an older commit. Those 21 tests had passed on Windows only.
- On copies of a test library in EndNote 2025.4.1: attached PDFs, term lists, keyword edits, the field labels of nine entry types, and the PDF search after a restore. The skill passed fresh-session tests on Windows. Later changes to its text (Delete Term, PDF index mismatches) were not retested in a session. The server was checked in live sessions in two projects and in a folder without a library.
- Only the types that were checked in EndNote have confirmed labels. Check the first entry of any other type in EndNote, and measure the table again with `calibrate_types.py` for another EndNote version.
- `proofread` with the current Anthropic `docx` scripts: in the first runs (9 of 10 and 13 of 14 checks) both replies left out that citation accuracy is not checked. After the summary rules were made stricter, one run of each fixture passed (10 of 10 and 14 of 14). Both replies made the statement, but did not use the numbered layout or the set wording, which the fixtures do not check, so the change is not shown to be the reason. Auto mode refused the skill's own Word check in all four runs, and the replies said so; the test runner opened each file in Word without an error.
- The project library has been used on Windows only. v1.0 still waits for a clean install on macOS.
- Added after the release: **do not change a library on a Mac with this version.** The check that refuses a write while EndNote has the library open has been tested with EndNote on Windows only. On a Mac, a write to an open library may not be refused and could damage it. This also applies to beta.2, the first version with the project library. A safe first test is in `scripts/README.md` on `main`.

### Upgrading from v1.0.0-beta.2

1. Copy any library backup you want to keep out of `library-backups/<library name>/`.
2. Run `python deploy.py status`, then `python deploy.py apply`.
3. Add `attach`, `untag` and `retag`, and the `library.json` text, to the `endnote_lib.py` line of your own `machine.md` (see `claude-md/user-files/machine.example.md`). Then run `python deploy.py doctor`.
4. For each project library, write `sources/references/library.json`. `project.py init --library` writes it, but leaves an existing "Project library" block as it is: replace that block with `claude-md/project-library-block.md`. From the project root, remove a local registration with `claude mcp remove endnote-project -s local`.
5. Register `endnote-project` once, at user scope (`mcp/endnote/README.md`), and start a new session.
6. Entries already in a library keep their type. To find Journal Articles that may need another, ask for the entry type check (`check_types.py`). It sends their DOIs to arXiv, CrossRef, DataCite and OpenAlex.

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
