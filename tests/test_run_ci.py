r"""Tests of tests/run_ci.py: which skipped tests make a CI run fail.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }291126$
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_ci  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


class SkippedTests(unittest.TestCase):
    def test_a_skip_in_an_endnote_module_or_for_a_package_is_not_allowed(self):
        bad = [("test_endnote_server.Server.test_x", "any reason"),
               ("setUpClass (tests.test_library_metadata.Attach)", "any reason"),
               ("test_skill_fixtures.SyntheticLibraryHelpers.test_pdf", "pypdf is not installed here")]
        other = [("test_scripts.StatusLine.test_x", "the status line script needs bash")]
        self.assertEqual(run_ci.not_allowed(bad + other), bad)
        for skip in bad:
            self.assertEqual(run_ci.exit_code(True, 500, [skip]), 1)
        self.assertEqual(run_ci.exit_code(True, 500, other), 0)

    def test_a_failed_run_or_a_run_without_tests_fails(self):
        self.assertEqual(run_ci.exit_code(True, 500, []), 0)
        self.assertEqual(run_ci.exit_code(False, 500, []), 1)
        self.assertEqual(run_ci.exit_code(True, 0, []), 1)

    def test_the_required_modules_exist_and_the_workflow_uses_the_runner(self):
        for name in run_ci.REQUIRED_MODULES:
            self.assertTrue((REPO / "tests" / f"{name}.py").is_file(), name)
        workflow = (REPO / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        for text in ("pip install -r tests/requirements-ci.txt", "python tests/run_ci.py", "fetch-depth: 0"):
            self.assertIn(text, workflow)
        needed = (REPO / "tests" / "requirements-ci.txt").read_text(encoding="utf-8")
        for package in ("mcp", "pypdf"):
            self.assertRegex(needed, rf"(?m)^{package}>=[\d.]+,<\d+$")


if __name__ == "__main__":
    unittest.main()
