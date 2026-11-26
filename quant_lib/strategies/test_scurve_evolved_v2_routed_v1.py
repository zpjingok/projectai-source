"""Unit & causal/mirror invariance tests for `quant_lib.strategies.scurve_evolved_v2_routed_v1`."""
from __future__ import annotations

import pathlib
import sys
import unittest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (_ROOT, _ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.strategies import scurve_evolved_v2_routed_v1 as strat  # noqa: E402


class TestScurveEvolvedV2RoutedV1(unittest.TestCase):
    def test_causal_pipeline_and_mirror_invariance(self) -> None:
        sym = "KQ.i@DCE.jm"
        tf = "5m"
        bars = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])[-900:]
        rctx_o = strat.REGIME_FN(sym, tf, bars)
        self.assertTrue(rctx_o["ready"])

        sigs_o = strat.ENTRY_FN(sym, tf, bars, mode="full_ab_it", min_j=150)
        self.assertGreater(len(sigs_o), 0)
        # Ensure at least one Tier_C_IT event exists in JM 5m recent bars and gets a valid positive stop
        self.assertTrue(any(s["evo_tier"] == evo2.EVO_TIER_C_IT_REFINED and s["risk"] > 0.0 for s in sigs_o))

        k_big = 1_000_000_000.0
        bars_mir = [
            {
                "time": int(b["time"]),
                "open": k_big - float(b["open"]),
                "high": k_big - float(b["low"]),
                "low": k_big - float(b["high"]),
                "close": k_big - float(b["close"]),
            }
            for b in bars
        ]
        rctx_m = strat.REGIME_FN(sym, tf, bars_mir)
        sigs_m = strat.ENTRY_FN(sym, tf, bars_mir, mode="full_ab_it", min_j=150)
        self.assertEqual(
            [(s["sig_idx"], s["side"], s["evo_tier"], s["scale"]) for s in sigs_o],
            [(s["sig_idx"], -s["side"], s["evo_tier"], s["scale"]) for s in sigs_m],
        )

        # Tier-routed EXIT_FN produces identical net_2t_r and exit_idx under affine mirror
        for s_o, s_m in zip(sigs_o, sigs_m):
            self.assertAlmostEqual(s_o["risk"], s_m["risk"], places=6)
            tr_o = {**s_o, "symbol": sym, "micro_tf": tf}
            tr_m = {**s_m, "symbol": sym, "micro_tf": tf}
            ex_o = strat.EXIT_FN(tr_o, bars, {}, regime_ctx=rctx_o)
            ex_m = strat.EXIT_FN(tr_m, bars_mir, {}, regime_ctx=rctx_m)
            self.assertEqual(ex_o["exit_idx"], ex_m["exit_idx"])
            self.assertEqual(ex_o["exit_reason"], ex_m["exit_reason"])
            self.assertAlmostEqual(ex_o["net_2t_r"], ex_m["net_2t_r"], places=6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
