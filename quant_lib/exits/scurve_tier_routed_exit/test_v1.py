"""Tests for `quant_lib.exits.scurve_tier_routed_exit.v1`."""
from __future__ import annotations

import ast
import datetime as dt
import math
from pathlib import Path
import sys
import unittest

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
from quant_lib.entries.s_curve import v3_unified as eng3  # noqa: E402
from quant_lib.entries.s_curve.v1_core import compute_unified_stop  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit.v1 import (  # noqa: E402
    TIER_EXIT_POLICIES,
    precompute_tier_exit_context,
    simulate_tier_routed_exit_causal,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402


class TierRoutedExitTests(unittest.TestCase):
    def test_ast_d75_and_decoupling(self) -> None:
        src_path = Path(__file__).resolve().with_name("v1.py")
        src = src_path.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], {"pandas", "time", "zoneinfo", "pytz", "calendar"})
                    self.assertFalse(alias.name.startswith("quant_lib.entries"))
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                self.assertNotIn(mod.split(".")[0], {"pandas", "time", "zoneinfo", "pytz", "calendar"})
                self.assertFalse(mod.startswith("quant_lib.entries"))
        for bad_tok in ("max_gap", "dt_hours", "weekday", "source_time"):
            self.assertNotIn(bad_tok, src.lower())

    def test_mirror_scale_and_causal_truncation(self) -> None:
        bars = list(data_adapter.bars(PROJECT_ROOT, "KQ.i@CZCE.OI", "3m", limit=0, contract_id="tianqin:KQ.i@CZCE.OI")["bars"])
        times_oi = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        j0 = int(np.where(times_oi == 1795467780)[0][0])
        sub = bars[j0 - 200 : j0 + 60]
        o, h, l, c = r171.bars_to_arrays(sub)
        times_c = np.array([int(_strict_close_ts(b, "3m")) for b in sub], dtype=np.int64)
        j_s = 200
        tick = 1.0
        sl_p = float(c[j_s] + 29.07)
        risk = 29.07
        cost_info = {"tick": tick, "pure_1t_price": 1.0, "pure_2t_price": 2.0, "d57_price": 1.0, "d57_on_price": 1.0}

        ectx_orig = precompute_tier_exit_context(o, h, l, c, -1)
        k_big = 1_000_000_000.0
        ectx_mir = precompute_tier_exit_context(k_big - o, k_big - l, k_big - h, k_big - c, 1)
        sl_mir = k_big - sl_p

        scale_f, scale_m = 5, 10
        for bm in ("StepBE_No48", "Wait3R_No48"):
            for pol in TIER_EXIT_POLICIES:
                r_o = simulate_tier_routed_exit_causal(
                    ectx_orig, j_s, len(sub) - 1, -1, sl_p, risk, cost_info, times_c,
                    base_exit_mode=bm, policy=pol, scale_f=scale_f, scale_m=scale_m,
                )
                r_m = simulate_tier_routed_exit_causal(
                    ectx_mir, j_s, len(sub) - 1, 1, sl_mir, risk, cost_info, times_c,
                    base_exit_mode=bm, policy=pol, scale_f=scale_f, scale_m=scale_m,
                )
                self.assertEqual(r_o["exit_idx"], r_m["exit_idx"], f"Mirror exit_idx diff {bm} {pol}")
                self.assertEqual(r_o["exit_reason"], r_m["exit_reason"], f"Mirror reason diff {bm} {pol}")
                self.assertAlmostEqual(r_o["net_2t_r"], r_m["net_2t_r"], places=8, msg=f"Mirror R diff {bm} {pol}")

        # Positive scale invariance (2.75x)
        alpha = 2.75
        ectx_sc = precompute_tier_exit_context(o * alpha, h * alpha, l * alpha, c * alpha, -1)
        cost_sc = {k: v * alpha for k, v in cost_info.items()}
        for pol in TIER_EXIT_POLICIES:
            r_o = simulate_tier_routed_exit_causal(
                ectx_orig, j_s, len(sub) - 1, -1, sl_p, risk, cost_info, times_c,
                base_exit_mode="Wait3R_No48", policy=pol, scale_f=scale_f, scale_m=scale_m,
            )
            r_s = simulate_tier_routed_exit_causal(
                ectx_sc, j_s, len(sub) - 1, -1, sl_p * alpha, risk * alpha, cost_sc, times_c,
                base_exit_mode="Wait3R_No48", policy=pol, scale_f=scale_f, scale_m=scale_m,
            )
            self.assertEqual(r_o["exit_idx"], r_s["exit_idx"])
            self.assertAlmostEqual(r_o["net_2t_r"], r_s["net_2t_r"], places=10)

        # Causal truncation invariance
        r_tb1 = simulate_tier_routed_exit_causal(
            ectx_orig, j_s, len(sub) - 1, -1, sl_p, risk, cost_info, times_c,
            base_exit_mode="Wait3R_No48", policy="TB1_Bar10_StallClose", scale_f=5, scale_m=10,
        )
        cut = int(r_tb1["exit_idx"]) + 1
        ectx_cut = precompute_tier_exit_context(o[:cut], h[:cut], l[:cut], c[:cut], -1)
        r_cut = simulate_tier_routed_exit_causal(
            ectx_cut, j_s, cut - 1, -1, sl_p, risk, cost_info, times_c[:cut],
            base_exit_mode="Wait3R_No48", policy="TB1_Bar10_StallClose", scale_f=5, scale_m=10,
        )
        self.assertEqual(r_tb1["exit_idx"], r_cut["exit_idx"])
        self.assertAlmostEqual(r_tb1["net_2t_r"], r_cut["net_2t_r"], places=12)

    def test_s0746_ma10_stall_divergence_capture(self) -> None:
        bars = list(data_adapter.bars(PROJECT_ROOT, "KQ.i@CFFEX.IM", "3m", limit=0, contract_id="tianqin:KQ.i@CFFEX.IM")["bars"])
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        j0 = int(np.where(times == 1795606020)[0][0])
        off = max(0, j0 - 400)
        sub = bars[off : j0 + 80]
        j0s = j0 - off
        o, h, l, c = r171.bars_to_arrays(sub)
        times_c = np.array([int(_strict_close_ts(b, "3m")) for b in sub], dtype=np.int64)

        ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
        evs = eng3.scan_v3_unified(ctx_mp, "10_20_35", variant="V3b_RoleAndBar", side=-1)
        ev = [e for e in evs if abs(int(e["j"]) - j0s) <= 2][0]
        j_hit = int(ev["j"])
        tick = 0.2
        sl_v, rk_v = compute_unified_stop(h, l, c, int(ev["t_pk"]), j_hit, -1, tick)
        cost_info = {"tick": tick, "pure_1t_price": tick, "pure_2t_price": 2.0 * tick, "d57_price": tick, "d57_on_price": tick}

        ectx = precompute_tier_exit_context(o, h, l, c, -1)
        r_base = simulate_tier_routed_exit_causal(
            ectx, j_hit, len(sub) - 1, -1, sl_v, rk_v, cost_info, times_c,
            base_exit_mode="Wait3R_No48", policy="Base",
        )
        r_sd1 = simulate_tier_routed_exit_causal(
            ectx, j_hit, len(sub) - 1, -1, sl_v, rk_v, cost_info, times_c,
            base_exit_mode="Wait3R_No48", policy="SD1_StallDiv_Close",
        )
        r_sd2 = simulate_tier_routed_exit_causal(
            ectx, j_hit, len(sub) - 1, -1, sl_v, rk_v, cost_info, times_c,
            base_exit_mode="Wait3R_No48", policy="SD2_StallDiv_Ratchet",
        )

        # Unarmed invariance sanity check on a non-SD policy
        r_unarmed_sd = simulate_tier_routed_exit_causal(
            ectx, j_hit, len(sub) - 1, -1, sl_v, rk_v, cost_info, times_c,
            base_exit_mode="Wait3R_No48", policy="TB3_Fixed10_Ctrl",
        )
        self.assertEqual(r_unarmed_sd["exit_idx"], j_hit + 10)

        ex_dt = dt.datetime.fromtimestamp(int(sub[r_sd1["exit_idx"]]["time"]), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
        self.assertTrue(
            "2026-11-25 14:51" <= ex_dt <= "2026-11-25 14:57",
            f"Expected SD1 exit inside 2026-11-25 14:51..14:57, got {ex_dt} ({r_sd1})",
        )
        self.assertGreater(r_sd1["net_2t_r"], r_base["net_2t_r"])
        self.assertGreaterEqual(r_sd2["net_2t_r"], r_base["net_2t_r"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
