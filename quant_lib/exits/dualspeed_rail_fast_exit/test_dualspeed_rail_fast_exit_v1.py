from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from quant_lib.exits.dualspeed_rail_fast_exit import (  # noqa: E402
    DS1_DUALSPEED_BALANCED,
    DUALSPEED_EXIT_POLICIES,
    precompute_dualspeed_exit_context,
    simulate_dualspeed_exit_causal,
)

MOD_PATH = ROOT / "quant_lib/exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v1.py"


class TestDualSpeedRailFastExitV1(unittest.TestCase):
    def test_ast_purity_zero_entries_and_calendar(self) -> None:
        src = MOD_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names]
                mod = getattr(node, "module", "") or ""
                for bad in ("pandas", "datetime", "quant_lib.entries"):
                    self.assertNotIn(bad, mod)
                    for nm in names:
                        self.assertNotIn(bad, nm)

    def test_causality_mirror_scale_and_sn10m_runner_vs_sn60m_burst(self) -> None:
        # 1. SHFE.sn 10m 1795516800 short grand runner must ride > +8.0R (never scalped early!)
        bars_10 = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@SHFE.sn", "10m", limit=3000, contract_id="tianqin:KQ.i@SHFE.sn"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-650:]
        t2i_10 = {int(b["time"]): i for i, b in enumerate(bars_10)}
        o10 = np.array([float(b["open"]) for b in bars_10])
        h10 = np.array([float(b["high"]) for b in bars_10])
        l10 = np.array([float(b["low"]) for b in bars_10])
        c10 = np.array([float(b["close"]) for b in bars_10])
        tc10 = np.array([int(b["time"]) + 600 for b in bars_10], dtype=np.int64)
        cost_sn = {"tick": 10.0, "pure_1t_price": 10.0, "pure_2t_price": 20.0, "d57_price": 12.0, "d57_on_price": 15.0}

        ds_10 = precompute_dualspeed_exit_context(o10, h10, l10, c10)
        j_sn10 = t2i_10[1795516800]
        r_sn10 = simulate_dualspeed_exit_causal(
            ds_10, j_sn10, len(c10) - 1, -1, 316550.0, 2224.0, cost_sn, tc10, policy=DS1_DUALSPEED_BALANCED
        )
        self.assertTrue(r_sn10["ever_grand_runner"])
        self.assertGreater(r_sn10["net_2t_r"], 8.0)

        # 2. SHFE.sn 60m S-0787 (1795770000 long counter-macro) harvests local burst profitably
        bars_60 = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@SHFE.sn", "60m", limit=2000, contract_id="tianqin:KQ.i@SHFE.sn"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-450:]
        t2i_60 = {int(b["time"]): i for i, b in enumerate(bars_60)}
        o60 = np.array([float(b["open"]) for b in bars_60])
        h60 = np.array([float(b["high"]) for b in bars_60])
        l60 = np.array([float(b["low"]) for b in bars_60])
        c60 = np.array([float(b["close"]) for b in bars_60])
        tc60 = np.array([int(b["time"]) + 3600 for b in bars_60], dtype=np.int64)
        ds_60 = precompute_dualspeed_exit_context(o60, h60, l60, c60)
        j_787 = t2i_60[1795770000]
        r_787 = simulate_dualspeed_exit_causal(
            ds_60, j_787, len(c60) - 1, 1, 290500.0, 5045.0, cost_sn, tc60, policy=DS1_DUALSPEED_BALANCED
        )
        self.assertFalse(r_787["ever_grand_runner"])
        self.assertEqual(r_787["exit_reason"], "local_burst_stall_tp")
        self.assertGreater(r_787["net_2t_r"], 1.5)

        # 3. Mirror & scale invariance + truncation causality across all 5 policies
        k_c = 1_000_000.0
        ds_mir = precompute_dualspeed_exit_context(k_c - o10, k_c - l10, k_c - h10, k_c - c10)
        ds_scl = precompute_dualspeed_exit_context(2.5 * o10, 2.5 * h10, 2.5 * l10, 2.5 * c10)
        cost_scl = {k: 2.5 * v for k, v in cost_sn.items()}

        for pol in DUALSPEED_EXIT_POLICIES:
            r3550 = simulate_dualspeed_exit_causal(
                ds_10, j_sn10, len(c10) - 1, -1, 316550.0, 2224.0, cost_sn, tc10, policy=pol, scale_f=35, scale_m=50
            )
            self.assertIn("ever_grand_runner", r3550)
            ro = simulate_dualspeed_exit_causal(ds_10, j_sn10, len(c10) - 1, -1, 316550.0, 2224.0, cost_sn, tc10, policy=pol)
            rm = simulate_dualspeed_exit_causal(ds_mir, j_sn10, len(c10) - 1, 1, k_c - 316550.0, 2224.0, cost_sn, tc10, policy=pol)
            rs = simulate_dualspeed_exit_causal(ds_scl, j_sn10, len(c10) - 1, -1, 2.5 * 316550.0, 2.5 * 2224.0, cost_scl, tc10, policy=pol)
            self.assertEqual(ro["exit_idx"], rm["exit_idx"])
            self.assertEqual(ro["exit_idx"], rs["exit_idx"])
            self.assertAlmostEqual(ro["net_2t_r"], rm["net_2t_r"], places=9)
            self.assertAlmostEqual(ro["net_2t_r"], rs["net_2t_r"], places=9)

            cut = ro["exit_idx"] + 5
            if cut < len(c10):
                ds_cut = precompute_dualspeed_exit_context(o10[:cut], h10[:cut], l10[:cut], c10[:cut])
                rc = simulate_dualspeed_exit_causal(ds_cut, j_sn10, cut - 1, -1, 316550.0, 2224.0, cost_sn, tc10[:cut], policy=pol)
                self.assertEqual(ro["exit_idx"], rc["exit_idx"])
                self.assertAlmostEqual(ro["net_2t_r"], rc["net_2t_r"], places=9)


if __name__ == "__main__":
    unittest.main()
