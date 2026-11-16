"""Model Review card stats (_cohort_stats) are reused per card until the closed-trade table is rebuilt (2026-11-15)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_review as mr  # noqa: E402


def row(sig, ret, exit_ts, river="inside_river_tangle"):
    return {"signal_id": sig, "ret_r": ret, "timeframe": "10m", "exit_close_ts": exit_ts, "symbol": "KQ.i@SHFE.sn",
            "signal_time": exit_ts - 6000, "direction": "long", "river_state": river}


class CohortCacheTest(unittest.TestCase):
    def setUp(self):
        mr._COHORT_CACHE.clear()
        self.rows = [row("a", 1.0, 1000), row("b", -0.5, 2000), row("c", 2.0, 9000)]
        patcher = mock.patch.object(mr, "_cached_on_files", side_effect=lambda *a, **k: self.rows)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(mr._COHORT_CACHE.clear)

    def test_same_card_reuses_result_until_table_rebuilt(self):
        ev = {"decision_time": 5000, "trigger_dt": "x", "pairs": [{"signal_id": "self"}]}
        fp = {"river_state": "inside_river_tangle", "active_branch": "L0_Base"}
        with mock.patch.object(mr, "_cohort_stats_uncached", wraps=mr._cohort_stats_uncached) as calc:
            first = mr._cohort_stats(Path("."), ev, fp)
            again = mr._cohort_stats(Path("."), ev, fp)
            self.assertIs(again, first)
            self.assertEqual(calc.call_count, 1)
            self.assertEqual(first["all_prior"]["n"], 2, "only trades closed before the decision bar")
            # A later decision time is another key; a rebuilt table (new object) is recomputed.
            later = mr._cohort_stats(Path("."), {**ev, "decision_time": 9500}, fp)
            self.assertEqual(later["all_prior"]["n"], 3)
            self.rows = self.rows + [row("d", 1.0, 1500)]
            fresh = mr._cohort_stats(Path("."), ev, fp)
            self.assertEqual(fresh["all_prior"]["n"], 3)
            self.assertEqual(calc.call_count, 3)

    def test_fingerprint_is_part_of_the_key(self):
        ev = {"decision_time": 5000, "trigger_dt": "x", "pairs": []}
        a = mr._cohort_stats(Path("."), ev, {"river_state": "inside_river_tangle"})
        b = mr._cohort_stats(Path("."), ev, {"river_state": "counter_river_headwind"})
        self.assertEqual(a["same_river"]["n"], 2)
        self.assertEqual(b["same_river"]["n"], 0)


if __name__ == "__main__":
    unittest.main()
