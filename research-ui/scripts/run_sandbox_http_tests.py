"""Run the loopback HTTP test group with the project's Python interpreter.

From the project root: .venv/bin/python research-ui/scripts/run_sandbox_http_tests.py
"""
import os
from pathlib import Path
import sys
import types
import unittest

UI = Path(__file__).resolve().parents[1]
PROJECT = UI.parent
TESTS = UI / "tests"
MODULES = (
    "test_sandbox_http", "test_aesthetic_k_workers", "test_bars_etag_http",
    "test_continuous_backend", "test_chart_snapshot", "test_continuous_migration",
    "test_rule_matching", "test_post_entry_evolution", "test_snapshot_resolver",
    "test_save_dataset_cache", "test_strategy_folder_delete",
)


def main():
    temp = PROJECT / "runtime" / "tests" / "sandbox-http"
    temp.mkdir(parents=True, exist_ok=True)
    os.environ.update(TMPDIR=str(temp), TMP=str(temp), TEMP=str(temp),
                      RESEARCH_UI_TEST_TMP=str(temp), NO_PROXY="127.0.0.1,localhost",
                      no_proxy="127.0.0.1,localhost")
    sys.path[:0] = [str(UI), str(TESTS)]
    # Avoid an unrelated installed package named tests taking precedence.
    package = types.ModuleType("tests")
    package.__path__ = [str(TESTS)]
    sys.modules["tests"] = package
    suite = unittest.defaultTestLoader.loadTestsFromNames(["tests." + n for n in MODULES])
    return not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()


if __name__ == "__main__":
    sys.exit(main())
