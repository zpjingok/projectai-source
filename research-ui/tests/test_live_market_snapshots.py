import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from live_market_snapshots import get_snapshot, put_snapshot


class LiveMarketSnapshotsTests(unittest.TestCase):
    def test_exact_version_remains_available_after_change_and_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = {"contract_id": "tianqin:CZCE.SA701", "timeframe": "1d", "bars": [{"time": 1, "close": 10}]}
            old = put_snapshot(root, first)
            newer = put_snapshot(root, {**first, "bars": [{"time": 1, "close": 11}]})
            self.assertNotEqual(old["dataset_id"], newer["dataset_id"])
            self.assertEqual(get_snapshot(root, old["dataset_id"], first["contract_id"], "1d"), old)
            self.assertEqual(put_snapshot(root, first), old)

    def test_missing_tampered_and_wrong_identity_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = {"contract_id": "tianqin:X", "timeframe": "3m", "bars": []}
            saved = put_snapshot(root, data)
            with self.assertRaises(ValueError):
                get_snapshot(root, saved["dataset_id"], "tianqin:Y", "3m")
            path = root / "runtime/state/tianqin-live-market/chart-snapshots" / (saved["dataset_id"].split(":")[-1] + ".json")
            path.write_text('{}')
            with self.assertRaises(ValueError):
                get_snapshot(root, saved["dataset_id"], "tianqin:X", "3m")
            path.unlink()
            with self.assertRaises(ValueError):
                get_snapshot(root, saved["dataset_id"], "tianqin:X", "3m")

    def test_sample_resolver_never_substitutes_a_newer_version(self):
        import server
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = {"contract_id": "tianqin:X", "timeframe": "3m", "bars": [{"time": 1, "close": 10}]}
            saved = put_snapshot(root, first)
            put_snapshot(root, {**first, "bars": [{"time": 1, "close": 11}]})
            payload = {k: saved[k] for k in ("contract_id", "timeframe", "dataset_id")}
            with patch.object(server, "PROJECT", root), patch.object(server, "bars", side_effect=AssertionError("must not fall back")):
                self.assertEqual(server._dataset_for_new_sample(payload), saved)
                digest = saved["dataset_id"].split(":")[-1]
                (root / "runtime/state/tianqin-live-market/chart-snapshots" / (digest + ".json")).unlink()
                with self.assertRaises(server.DatasetVersionUnavailable):
                    server._dataset_for_new_sample(payload)

    def test_mt4_contract_snapshot_round_trip_and_identity_guard(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = {"contract_id": "mt4:XAUUSD", "timeframe": "30m", "bars": [{"time": 1700000000, "close": 1950.5}]}
            saved = put_snapshot(root, data)
            self.assertEqual(get_snapshot(root, saved["dataset_id"], "mt4:XAUUSD", "30m"), saved)
            with self.assertRaises(ValueError):
                get_snapshot(root, saved["dataset_id"], "mt4:OILUSD", "30m")
            with self.assertRaises(ValueError):
                put_snapshot(root, {"contract_id": "mt4:", "timeframe": "30m", "bars": []})


if __name__ == "__main__":
    unittest.main()
