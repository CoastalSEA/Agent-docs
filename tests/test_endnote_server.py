r"""Tests of mcp/endnote/endnote_server.py on the synthetic library of tests/endnote_fixture.py.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }211126$

The server needs the packages mcp and pypdf; the tests are skipped when they are not importable, except in CI, where a skip fails the run (run_ci.py).
Most tests call the tool functions directly; StartedServer starts the server and calls its tools with an MCP client.
"""
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endnote_fixture as fx  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SERVER = REPO / "mcp" / "endnote" / "endnote_server.py"


def have_packages():
    """True when mcp and pypdf can be imported. Run from the repository root without the package mcp, the name mcp
    finds the repository folder mcp/, so a module inside the package is looked for."""
    try:
        return bool(importlib.util.find_spec("mcp.server.mcpserver") and importlib.util.find_spec("pypdf"))
    except ModuleNotFoundError:
        return False


HAVE = have_packages()


@unittest.skipUnless(HAVE, "the server packages mcp and pypdf are not importable")
class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.lib = fx.make_library(Path(cls.tmp.name))
        os.environ["ENDNOTE_LIBRARY_PATH"] = str(cls.lib)
        spec = importlib.util.spec_from_file_location("endnote_server_under_test", SERVER)
        cls.srv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.srv)
        cls.srv.LIBRARY_PATH = str(cls.lib)

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("ENDNOTE_LIBRARY_PATH", None)
        cls.tmp.cleanup()

    def test_search_leaves_out_the_trash_unless_asked(self):
        hits = self.srv.search_references("Heat transport")
        self.assertEqual([h["id"] for h in hits], [1])
        hits = self.srv.search_references("Heat transport", include_trash=True)
        self.assertEqual(sorted(h["id"] for h in hits), [1, 4])

    def test_exact_keyword_filter(self):
        self.assertEqual([h["id"] for h in self.srv.search_references(keyword="read:full")], [1])
        self.assertEqual(self.srv.search_references(keyword="read:f"), [])
        self.assertEqual([h["id"] for h in self.srv.search_references(keyword="*Ocean")], [1])

    def test_every_type_of_the_table_has_its_name(self):
        table = json.loads((REPO / "skills" / "library-metadata" / "endnote_types.json").read_text(encoding="utf-8"))["types"]
        self.assertEqual(self.srv.TYPE_NAMES, {v["id"]: name for name, v in table.items()})
        self.assertEqual((len(self.srv.TYPE_NAMES), self.srv.TYPE_NAMES[28]), (55, "Electronic Article"))
        self.assertEqual(self.srv.library_info()["entry_types_named"], 55)
        con = sqlite3.connect(self.lib)
        con.create_function("EN_MAKE_SORT_KEY", 3, lambda v, c, m: v or "")
        con.create_collation("ENCIN_Base", lambda a, b: (a > b) - (a < b))
        try:
            for number, name in [(28, "Electronic Article"), (49, "Electronic Book Section"), (999, None)]:
                con.execute("update refs set reference_type=? where id=3", (number,))
                con.commit()
                self.assertEqual(self.srv.get_reference(3)["reference_type_name"], name)
                hit = self.srv.search_references("Lapse rates")[0]
                self.assertEqual((hit["reference_type"], hit["reference_type_name"]), (number, name))
        finally:
            con.execute("update refs set reference_type=0 where id=3")
            con.commit()
            con.close()

    def test_a_missing_type_table_gives_no_names_and_library_info_says_so(self):
        self.assertEqual(self.srv.type_names(Path(self.tmp.name) / "none.json"), {})
        with mock.patch.object(self.srv, "TYPE_NAMES", {}):
            self.assertIn("cannot be read", self.srv.library_info()["entry_types_named"])
            self.assertIsNone(self.srv.get_reference(1)["reference_type_name"])

    def test_no_pdf_keeps_only_entries_without_a_linked_file(self):
        self.assertEqual([h["id"] for h in self.srv.search_references(no_pdf=True)], [3])
        self.assertEqual(sorted(h["id"] for h in self.srv.search_references(no_pdf=True, include_trash=True)), [3, 4])
        self.assertEqual(self.srv.search_references("Heat transport", no_pdf=True), [])

    def test_get_reference_gives_the_type_name_files_and_trash_flag(self):
        rec = self.srv.get_reference(2)
        self.assertEqual((rec["reference_type"], rec["reference_type_name"]), (7, "Book Section"))
        self.assertEqual(rec["files"], ["2222222222/Gamma1999_chapter.pdf"])
        self.assertFalse(rec["in_trash"])
        self.assertTrue(self.srv.get_reference(4)["in_trash"])

    def test_search_by_file_name(self):
        hits = self.srv.search_by_file_name("Alpha2001")
        self.assertEqual([(h["id"], h["file_path"]) for h in hits], [(1, "1111111111/Alpha2001_heat-transport.pdf")])

    def test_text_with_a_page_range_and_a_pdf_without_text(self):
        r = self.srv.read_linked_file_text(1, first_page=1, last_page=1)
        self.assertIn("Heat transport", r["text"])
        r = self.srv.read_linked_file_text(2)
        self.assertTrue(r["no_text_layer"])
        self.assertIn("OCR", r["message"])

    def test_a_locked_library_gives_the_per_library_message(self):
        holder = sqlite3.connect(str(self.lib), timeout=1)
        holder.execute("begin exclusive")
        try:
            r = self.srv.search_references("Heat")
        finally:
            holder.rollback()
            holder.close()
        self.assertIn("lock is per library", r[0]["error"])

    def test_a_lock_that_shows_only_when_a_table_is_read_gives_the_message(self):
        class Locked:
            """A connection to a locked library on a system where "select 1" does not read the file (Linux in CI)."""
            closed = False

            def execute(self, sql, *args):
                if " from " in sql:
                    raise sqlite3.OperationalError("database is locked")
                return self

            def cursor(self):
                return self

            def fetchone(self):
                return (1,)

            def close(self):
                self.closed = True

        for call in (lambda: self.srv.search_references("Heat")[0], lambda: self.srv.search_by_file_name("Alpha")[0],
                     lambda: self.srv.get_reference(1), lambda: self.srv.read_linked_file_text(1)):
            con = Locked()
            with mock.patch.object(self.srv.sqlite3, "connect", lambda *a, **k: con):
                self.assertIn("lock is per library", call()["error"])
            self.assertTrue(con.closed)


@unittest.skipUnless(HAVE, "the server packages mcp and pypdf are not importable")
class ProjectMode(unittest.TestCase):
    """ENDNOTE_PROJECT_LIBRARY=1: the library comes from sources/references/library.json above the session folder."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.root = Path(cls.tmp.name) / "proj"
        cls.lib = fx.make_library(cls.root)
        saved = {k: os.environ.pop(k, None) for k in ("ENDNOTE_LIBRARY_PATH", "ENDNOTE_PROJECT_LIBRARY")}
        os.environ["ENDNOTE_PROJECT_LIBRARY"] = "1"
        try:
            spec = importlib.util.spec_from_file_location("endnote_server_project_mode", SERVER)
            cls.srv = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.srv)
        finally:
            os.environ.pop("ENDNOTE_PROJECT_LIBRARY", None)
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.json = self.root / "sources" / "references" / "library.json"
        self.json.unlink(missing_ok=True)
        (self.root / "sub" / "deeper").mkdir(parents=True, exist_ok=True)

    def session(self, folder):
        old = os.environ.get("CLAUDE_PROJECT_DIR")
        os.environ["CLAUDE_PROJECT_DIR"] = str(folder)
        self.addCleanup(lambda: os.environ.pop("CLAUDE_PROJECT_DIR", None) if old is None
                        else os.environ.__setitem__("CLAUDE_PROJECT_DIR", old))

    def test_the_library_is_found_from_the_session_folder_or_below_it(self):
        self.json.write_text('{"library": "Test Library.enl", "log": "logs/library"}', encoding="utf-8")
        for folder in (self.root, self.root / "sub" / "deeper"):
            self.session(folder)
            self.assertEqual([h["id"] for h in self.srv.search_references("Heat transport")], [1])
            self.assertEqual(Path(self.srv.library_info()["library"]), self.lib.resolve())   # the server gives the full path

    def test_without_library_json_every_tool_says_there_is_no_project_library(self):
        self.session(self.root)
        self.assertIn("No project library", self.srv.search_references("Heat")[0]["error"])
        self.assertIn("No project library", self.srv.get_reference(1)["error"])
        self.assertIn("No project library", self.srv.library_info()["error"])

    def test_library_json_may_name_only_a_file_in_its_own_folder(self):
        self.session(self.root)
        for bad in ('{"library": "../elsewhere.enl"}', '{"library": "D:/Elsewhere/Personal Library.enl"}',
                    '{"library": "notes.txt"}', '{"library": "Missing.enl"}', "not json"):
            self.json.write_text(bad, encoding="utf-8")
            self.assertIn("error", self.srv.library_info(), bad)
            self.assertIn("error", self.srv.search_references("Heat")[0], bad)


@unittest.skipUnless(HAVE, "the server packages mcp and pypdf are not importable")
class StartedServer(unittest.TestCase):
    """The server started as a separate process and used by an MCP client, as Claude Code does."""

    def talk(self, tmp, calls, **settings):
        """(tool names, [result of each call]) from a server started with the given environment variables."""
        import asyncio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        names = ("ENDNOTE_LIBRARY_PATH", "ENDNOTE_PROJECT_LIBRARY", "CLAUDE_PROJECT_DIR")
        env = {**{k: v for k, v in os.environ.items() if k not in names}, **settings}
        server = StdioServerParameters(command=sys.executable, args=[str(SERVER)], env=env, cwd=str(tmp))

        async def session():
            async with stdio_client(server) as (read, write), ClientSession(read, write) as client:
                await client.initialize()
                tools = [t.name for t in (await client.list_tools()).tools]
                return tools, [await client.call_tool(name, args) for name, args in calls]
        tools, results = asyncio.run(asyncio.wait_for(session(), 90))
        for r in results:
            self.assertFalse(r.is_error, r.content)
        return tools, ["".join(c.text for c in r.content) for r in results]

    def test_a_client_can_list_and_call_the_tools(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            lib = fx.make_library(Path(tmp))
            tools, (found, text) = self.talk(tmp, [("search_references", {"query": "Heat transport"}),
                                                   ("read_linked_file_text", {"ref_id": 1})],
                                             ENDNOTE_LIBRARY_PATH=str(lib))
        self.assertLessEqual({"library_info", "search_references", "search_by_file_name", "get_reference",
                              "list_linked_files", "read_linked_file_text"}, set(tools))
        self.assertIn("Journal Article", found)
        self.assertIn("Ann Alpha and Carl Beta", text)

    def test_a_started_server_finds_the_project_library_from_claude_project_dir(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            project, other = Path(tmp) / "proj", Path(tmp) / "other"
            fx.make_library(project)
            (project / "sources" / "references" / "library.json").write_text('{"library": "Test Library.enl"}', encoding="utf-8")
            (project / "sub").mkdir()
            other.mkdir()
            for folder, text in ((project / "sub", "Test Library.enl"), (other, "No project library")):
                _, (info,) = self.talk(tmp, [("library_info", {})], ENDNOTE_PROJECT_LIBRARY="1", CLAUDE_PROJECT_DIR=str(folder))
                self.assertIn(text, info)


class PackageCheck(unittest.TestCase):
    def test_the_repository_folder_mcp_is_not_taken_for_the_package(self):
        code = ("import sys; "
                f"sys.path[:0] = [{str(REPO)!r}, {str(REPO / 'tests')!r}]; import importlib.util as u; "
                "assert u.find_spec('mcp') is not None; import test_endnote_server as t; print(t.HAVE)")
        r = subprocess.run([sys.executable, "-E", "-S", "-c", code],      # without installed packages
                           capture_output=True, text=True)
        self.assertEqual((r.stdout.strip(), r.returncode), ("False", 0), r.stderr)


if __name__ == "__main__":
    unittest.main()
