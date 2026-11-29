r"""Tests of mcp/endnote/endnote_server.py on the synthetic library of tests/endnote_fixture.py.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }211126$

The server needs the packages mcp and pypdf; the tests are skipped when they are not importable (as in CI).
The tool functions are called directly; no MCP session is started.
"""
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endnote_fixture as fx  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SERVER = REPO / "mcp" / "endnote" / "endnote_server.py"
HAVE = importlib.util.find_spec("mcp") is not None and importlib.util.find_spec("pypdf") is not None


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
            self.assertEqual(Path(self.srv.library_info()["library"]), self.lib)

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


if __name__ == "__main__":
    unittest.main()
