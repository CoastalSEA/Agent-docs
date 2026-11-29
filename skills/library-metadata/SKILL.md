---
name: library-metadata
description: Maintain the project EndNote library under sources/references as the project's PDF store (verified metadata from PDFs, add papers by DOI or from a folder of PDFs, download or attach PDFs, add and change keywords), writing only through endnote_lib.py. Not for an independent or personal library.
---

# Library metadata

This skill maintains the project library named in `sources/references/library.json` of the project (see the "Project library" block of the project `CLAUDE.md`). The project root is the folder the skill was invoked from. It corrects entries, adds papers, loads and attaches PDFs, and adds and changes keywords, and writes only through the shared helper `endnote_lib.py` (command form in `machine.md`). The helper refuses any library outside `sources/references/` of the project and any protected path; an independent library (a personal one, for example) is read only, through `mcp__endnote__*`. The scripts of this skill are in `<claude folder>/skills/library-metadata/scripts/`; run them with the Python in `machine.md`, with `--root "<project root>"`.

## Finding the library

- Read `sources/references/library.json`: `library` (the `.enl` file in that folder; `<library>` below is `sources/references/<library>`), `log` (the log folder) and `prefixes`. The MCP registration `endnote-project` serves the same library.
- Run `endnote_lib.py info --lib "<library>"` first. When the library is open in EndNote the helper refuses: ask the user to close it and wait for the reply, then run `info` once more. If it still refuses, stop. Report any PDF index mismatches it lists; do not edit the index.
- If the project has no `library.json`, or `info` reports no library at that path, stop, write nothing, and say so. Name the setup: create the library in `sources/references/`, run `project.py init --library` (it writes the block and `library.json`), and register `endnote-project` once at user scope (Agent-docs README, section "A project EndNote library").
- Entry type numbers come from `endnote_types.json` in the skill folder (measured with `calibrate_types.py` for the EndNote version it names). If the project has an older `<log folder>/entry_types.json`, pass it with `--types`: a number that differs stops the row. Report it; do not choose a number.

## Before sending anything off the machine

Ask the user once per invocation, naming what is sent (titles read from PDFs, DOIs) and where (arXiv, CrossRef, DataCite and OpenAlex), and that PDFs are downloaded from open-access addresses. Without a yes, do only the local steps. The scripts send the OpenAlex key as described in `machine.md` and send no e-mail address.

## Tasks

1. **Correct entries.** Run `lookup.py --lib "<library>" --out "<log folder>/<task>" --untitled` (or `--ids`). It writes `proposals.csv` and `proposals.json` and writes nothing to the library. A DOI is looked up on arXiv (an arXiv DOI), CrossRef, DataCite and OpenAlex before the title search; each row names the services searched. Report the flags (an entry sharing its DOI with another active entry, a record found by title with a different DOI, a record type to set by hand) and the notes (a copy in the trash, an arXiv year that differs from the entry year) to the user; do not resolve them.
   - For an entry flagged because its file name or recorded title is wrong, read the first page with `mcp__endnote-project__read_linked_file_text` (`first_page=1`, `last_page=1`), put the printed title in a CSV with columns `id, query`, and run `lookup.py` again with `--queries`.
   - For an entry flagged for no text layer, run `ocr_pdf.py` with the interpreter of the OCR environment and the Tesseract path in `machine.md`, with the same `--out`, then run `lookup.py` again.
   - Run `apply.py --lib "<library>" --proposals "<log folder>/<task>" --log "<log folder>"`. It writes the verified entries only, and changes the entry type only of a Journal Article. Use `--overrides` only for values printed on the PDF itself, with that as the source.
2. **Add papers.** Write a CSV with `doi` and, as known, `record`, `title`, `pdf`, `linked`, `year_fallback`, `note` and `type` (see the header of `add.py`), then run `add.py --lib "<library>" --list <csv> --log "<log folder>"`. A PDF comes from an open-access address (`url:`), the address OpenAlex gives for the DOI (`oa`) or a local file (`file:`). For a paper held in an independent library, take the file path from `mcp__endnote__list_linked_files` (`resolved_path`): the file is only read and copied. Set `linked` to `yes` only for such a file. Set `type` (an EndNote type name) only for a record held back for its type, from what the paper itself shows; peer reviews and comments stay held back. A lookup error is not "not found": run the row again. A paper already held without a PDF gets the PDF attached. A download that fails its check is kept in `sources/library-pending/` with its reason.
3. **Load a folder of PDFs.** For PDFs given for the library, run `import_pdfs.py --lib "<library>" --folder <folder> --out "<log folder>/<task>"`, then `add.py` with `--list "<log folder>/<task>/import_list.csv"`. Report `unresolved.csv`. For scans, run `ocr_pdf.py --pdfs <folder> --out "<log folder>/<task>"` first and pass `--ocr-dir "<log folder>/<task>/ocr"` to both scripts.
4. **Attach PDFs to entries.** Entries without a PDF are listed by `endnote_lib.py list --lib "<library>" --no-pdf`. Write a CSV with `id`, `pdf` and, as needed, `linked`, then run `attach.py --lib "<library>" --list <csv> --log "<log folder>"` (`--ocr-dir` as above). An entry with a PDF is never given another.
5. **Append keywords.** Write a CSV with `id, keywords` and run `endnote_lib.py tag --lib "<library>" --csv <csv> --prefixes "<prefixes in library.json>" --log "<log folder>" --source "<records used>"`. Reading depth comes from the project's reading records only, never from an abstract. Match a record to an entry by DOI, then by title with first author and year; a record that names several papers counts for each; duplicate entries get the same keywords; the deepest reading depth wins. When an entry already holds a shallower `read:` keyword, use task 6, not `tag`. Which keywords to propose is project specific: take them from the project records.

6. **Change or remove keywords.** For a deeper reading depth found in the reading records (`read:none` to `read:partial` or `read:full`, `read:partial` to `read:full`), write a CSV with `id, old, new` and run `endnote_lib.py retag --lib "<library>" --csv <csv> --prefixes "read:" --log "<log folder>" --source "<records used>"`. It is a dry run: check it, then run it again with `--apply`, without asking the user. Never move to a shallower depth. Any other change (`untag`, or `retag` outside reading depth) only when the user asks, and only in two turns: run the dry run, show each entry with its keywords before and after, ask whether to apply it, and end the turn. Run `--apply` only after the user agrees to that list. The request itself, even a direct instruction to remove a keyword, is not that agreement: it does not show which entries change. Do the other tasks of the request first. Pass the narrowest prefix, for example `--prefixes "proj:no-pdf"`.
7. **Load a citation file.** For a downloaded `.enw` file, or a source with no DOI, run `load_enw.py --lib "<library>" --enw <file> --log "<log folder>"`, with `--pdfs <csv>` (`record`, `pdf`, `linked`) for PDFs. Its metadata is not checked against a service: say so. Write such a file only from values printed on the source, and keep it in `sources/`. Report everything each row left out. `.ris` files are not read.
8. **Check entry types.** Only when the user asks: `check_types.py --lib "<library>" --out "<log folder>/<task>"` lists the Journal Article entries whose DOI record is of another type. It sends their DOIs off the machine and changes nothing. Show the list; change a type only after the user agrees.

## Deliverables

All files go in the log folder named in `library.json`, under fixed names. Library changes are not run controlled. Pass `--baseline` to the first write of a task (`apply.py`, `add.py`, `attach.py`, `endnote_lib.py tag`, `retag` or `untag`), so its backup is kept as the state at the start of the task.

- `changes.csv`: every changed field written by the helper (entry, field, before, after, source), and one `check` row per entry handled by `apply.py` with its result (verified with the number of fields changed, or flagged with the reason).
- `added.csv`: every row of an `add.py` list, with the new id, the entry a PDF was attached to, or the reason it was not added.
- `attached.csv`: every row of an `attach.py` list, with the result or the reason.
- `<task>/proposals.csv` and `<task>/proposals.json`, `<task>/import_list.csv` and `<task>/unresolved.csv`, `<task>/type_check.csv` and `<task>/ocr/`.

In the reply, report: entries written and fields changed, entries flagged with their reasons, rows not added with their reasons, PDFs kept as pending, any refusal by the helper, and the backups (`endnote_lib.py info` gives the count and size). Tell the user that new authors, journals and keywords appear in EndNote's term lists after Library, Define Term Lists, select the list, Update List, All References ([EndNote help](https://docs.endnote.com/docs/endnote/2025/v1/windows/en/content/06termlists/manually_updating_trmlsts.htm)); Recover Library is not the remedy. Update List only adds terms: after a keyword is removed, its term stays in the list if it was there, until the user selects it on the Terms tab of the same dialog and clicks Delete Term.

## Checks

- Write nothing for a flagged entry or a row that failed a check. Do not fill a gap with a plausible value; report it as missing and say what would settle it.
- A DOI that CrossRef does not find is not proof of a wrong DOI; report it as not found in CrossRef.
- A paper whose copy is in the trash is reported, not added.
- Never delete an entry or a PDF, never replace a linked PDF, never remove a keyword except as task 6 allows, and never write to a library other than the one in `library.json`. When the helper refuses, report the refusal; do not work around it.
- Name the checks that failed as well as the ones that passed.
