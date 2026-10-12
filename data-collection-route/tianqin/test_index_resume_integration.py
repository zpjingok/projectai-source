"""Offline crash-recovery acceptance; no provider login or network calls."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import index_pipeline as p


class Frame:
    def __init__(self, rows): self.rows = rows
    def copy(self, **_): return self
    def to_dict(self, **_): return self.rows


class ResumeAcceptance(unittest.TestCase):
    def test_raw_committed_before_checkpoint_is_recovered_without_redownload(self):
        calls = []
        rows = [dict(datetime=1789434000000000000 + n * 60_000_000_000,
                     id=n + 100, symbol="KQ.i@DCE.p", duration=60,
                     open=10, high=12, low=9, close=11, volume=100,
                     open_oi=1000, close_oi=1100) for n in range(3)]

        class FakeApi:
            def __init__(self, *_a, **_kw): pass
            def get_quote(self, symbol): return {"instrument_id": symbol}
            def get_kline_serial(self, *_a, **_kw):
                calls.append("download")
                return Frame(rows)
            def is_serial_ready(self, _): return True
            def close(self): pass

        fake_sdk = types.SimpleNamespace(TqApi=FakeApi, TqAuth=lambda *_: None,
                                         TqSim=lambda: None, __version__="offline-test")
        product = {"symbol": "KQ.i@DCE.p", "name": "test index", "enabled": True}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.multiple(p, ROOT=root, RAW_ROOT=root / "raw", REQUEST_LENGTH=3,
                                PERIODS={60: "1m"}), \
                 patch.object(p, "derive_universe", return_value=[product]), \
                 patch.object(p, "_credential_pair", return_value=("test", "test")), \
                 patch.object(p, "_calendar", return_value={"dates": []}), \
                 patch.dict("sys.modules", {"tqsdk": fake_sdk}):
                run, cp = p.create_run()
                save = p._save_checkpoint
                crashed = []

                def fail_after_raw(directory, checkpoint):
                    if checkpoint["jobs"]["KQ.i@DCE.p|1m"]["status"] == "success" and not crashed:
                        crashed.append(True)
                        raise OSError("simulated interruption after durable raw CSV")
                    return save(directory, checkpoint)

                with patch.object(p, "_save_checkpoint", side_effect=fail_after_raw):
                    self.assertEqual(p._run_collect(run, cp, False), 1)
                data = p._task_path(run, product | {"frequency": "1m"})
                self.assertTrue(data.is_file())
                original = data.read_bytes()
                original_calendar = (run / "calendar.json").read_bytes()
                original_metadata = (run / "instrument-metadata.json").read_bytes()
                restored = p.load_run(run)
                self.assertEqual(p._run_collect(run, restored, False), 0)
                self.assertEqual(calls, ["download"])
                self.assertEqual(data.read_bytes(), original)
                self.assertEqual(restored["jobs"]["KQ.i@DCE.p|1m"]["count"], 3)
                self.assertEqual((run / "calendar.json").read_bytes(), original_calendar)
                self.assertEqual((run / "instrument-metadata.json").read_bytes(), original_metadata)
                self.assertIn("attempts/", restored["artifacts"]["calendar"])
                # Replaying a completed run neither duplicates nor re-requests bars.
                self.assertEqual(p._run_collect(run, restored, False), 0)
                self.assertEqual(calls, ["download"])


if __name__ == "__main__":
    unittest.main()
