import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import live_monitor_bridge as bridge


class ShadowNetPercentTests(unittest.TestCase):
    def test_aggregate_uses_engine_risk_and_detail_track(self):
        ledger = {"closed_count": 2, "closed_positions": [
            {"entry_p": 100, "sl_p": 98, "risk": 5, "net_2t_r": 2},
            {"entry_price": 50, "sl_price": 52, "net_2t_r": -1},
        ], "xch3_closed_count": 1, "xch3_closed_positions": [{"entry_p": 1, "entry_price": 100, "risk": 5, "net_2t_r": 2}]}
        self.assertAlmostEqual(bridge._shadow_net2t_sum_pct(ledger), 10)
        row = bridge._shadow_rows(ledger)[0]
        self.assertAlmostEqual(row["net2t_ret_r"] * row["risk_points"] / row["entry_price"] * 100, 10)
        del ledger["xch3_closed_positions"]
        self.assertAlmostEqual(bridge._shadow_net2t_sum_pct(ledger), 6)
        self.assertEqual(bridge._shadow_net2t_sum_pct({"closed_count": 0, "closed_positions": []}), 0)

    def test_missing_invalid_or_partial_data_is_unknown(self):
        base = {"entry_p": 100, "sl_p": 98, "net_2t_r": 0}
        for position in ({**base, "risk": None}, {**base, "risk": 0}, {**base, "risk": float('inf')},
                         {**base, "entry_p": 0}, {**base, "net_2t_r": float('nan')},
                         {**base, "sl_p": 100}, {"entry_p": 100, "net_2t_r": 1}):
            with self.subTest(position=position):
                self.assertIsNone(bridge._shadow_net2t_sum_pct({"closed_count": 1, "closed_positions": [position]}))
        self.assertIsNone(bridge._shadow_net2t_sum_pct({"closed_count": 2, "closed_positions": [base]}))
        self.assertIsNone(bridge._shadow_net2t_sum_pct({"closed_count": 0}))
        self.assertIsNone(bridge._shadow_net2t_sum_pct({"closed_count": 1, "closed_positions": [base], "xch3_closed_positions": []}))
        self.assertEqual(bridge._shadow_net2t_sum_pct({"closed_count": 1, "closed_positions": [base]}), 0)


if __name__ == '__main__':
    unittest.main()
