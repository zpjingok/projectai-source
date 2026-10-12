import unittest
from pathlib import Path
from unittest.mock import patch
import sys
import tempfile
from contextlib import redirect_stderr
from io import StringIO
import run


class RunnerTests(unittest.TestCase):
    def test_watch_flag_is_added_to_mt4_command(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(run, "invoke", return_value={"exit_code": 0}), \
             patch.object(run, "update_inventory", return_value={"datasets": 0}):
            result = run.run(Path(folder), mt4_source=Path(folder) / "not-present.csv",
                             mt4_watch=True, mt4_hst_refresh=False)
        self.assertIn("--watch", result["lanes"]["mt4_ea"].get("command", ""))

    def test_retired_wind_flags_are_not_registered(self):
        with patch.object(sys, "argv", ["run.py", "--wind-fetch"]), redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as raised:
                run.main()
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
