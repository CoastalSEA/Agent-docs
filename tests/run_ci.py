r"""Run all the tests, and fail when a test of the EndNote tools or of reading PDFs was skipped.

Created using: $\text {Created using: }\ claude-opus-5-5-\text{v}5.5-\text {date: }291126$

Usage: run_ci.py
       run_ci.py --version
Inputs:  the tests in this folder; the packages in requirements-ci.txt must be installed.
Outputs: the unittest report, then every skipped test with its reason, and the skipped tests that are not allowed.
Method:  a plain unittest run succeeds when tests are skipped, so a CI job without mcp or pypdf looks like one that
         ran them. A skip is not allowed for a test in REQUIRED_MODULES, or when its reason names a package in
         REQUIRED_PACKAGES. Other skips (for example no bash) are listed and allowed.
Exit:    0 when the tests pass and no such test was skipped; 1 otherwise, also when no test was found.
Version: see VERSION.
"""
import re
import sys
import unittest
from pathlib import Path

VERSION = "1.0"
REQUIRED_MODULES = ("test_endnote_lib", "test_endnote_server", "test_library_metadata")
REQUIRED_PACKAGES = ("mcp", "pypdf", "pymupdf")


def not_allowed(skipped):
    """The (test id, reason) pairs, out of those given, whose skip is not allowed."""
    modules = re.compile(r"\b(" + "|".join(REQUIRED_MODULES) + r")\b")
    packages = re.compile(r"\b(" + "|".join(REQUIRED_PACKAGES) + r")\b")
    return [(name, why) for name, why in skipped if modules.search(name) or packages.search(why)]


def exit_code(successful, tests_run, skipped):
    return 0 if successful and tests_run and not not_allowed(skipped) else 1


def main(argv):
    if argv == ["--version"]:
        print(f"run_ci.py {VERSION}")
        return 0
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    skipped = [(test.id(), why) for test, why in result.skipped]
    sys.stderr.flush()
    print(f"skipped: {len(skipped)}")
    for name, why in skipped:
        print(f"  {name}: {why}")
    bad = not_allowed(skipped)
    print(f"EndNote or PDF tests skipped: {len(bad)}" + (" (not allowed: install tests/requirements-ci.txt)" if bad else ""))
    return exit_code(result.wasSuccessful(), result.testsRun, skipped)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
