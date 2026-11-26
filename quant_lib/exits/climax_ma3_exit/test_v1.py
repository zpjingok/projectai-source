"""Tests for `quant_lib.exits.climax_ma3_exit.v1` and recipe wiring."""
from __future__ import annotations

import ast
import datetime as dt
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
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402

from quant_lib.entries.s_curve import v3_unified as eng3  # noqa: E402
from quant_lib.exits.climax_ma3_exit.v1 import (  # noqa: E402
    CLIMAX_EXIT_POLICIES,
    precompute_climax_exit_context,
    simulate_climax_ma3_exit_causal,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402


class ClimaxMa3ExitTests(unittest.TestCase):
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

    def test_mirror_and_causal_truncation(self) -> None:
        bars = list(data_adapter.bars(PROJECT_ROOT, "KQ.i@CZCE.OI", "3m", limit=0, contract_id="tianqin:KQ.i@CZCE.OI")["bars"])
        times_oi = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        j0 = int(np.where(times_oi == 1795467780)[0][0])
        sub = bars[j0 - 200 : j0 + 40]
        o, h, l, c = r171.bars_to_arrays(sub)
        times_c = np.array([int(_strict_close_ts(b, "3m")) for b in sub], dtype=np.int64)
        j_s = 200
        tick = 1.0
        sl_p = float(c[j_s] + 29.07)
        risk = 29.07
        cost_info = {"tick": tick, "pure_1t_price": 1.0, "pure_2t_price": 2.0, "d57_price": 1.0, "d57_on_price": 1.0}

        ectx_orig = precompute_climax_exit_context(o, h, l, c, -1)
        k_big = 1_000_000_000.0
        ectx_mir = precompute_climax_exit_context(k_big - o, k_big - l, k_big - h, k_big - c, 1)
        sl_mir = k_big - sl_p

        for pol in CLIMAX_EXIT_POLICIES:
            if pol == "Base":
                continue
            r_o = simulate_climax_ma3_exit_causal(ectx_orig, j_s, len(sub) - 1, -1, sl_p, risk, cost_info, times_c, policy=pol)
            r_m = simulate_climax_ma3_exit_causal(ectx_mir, j_s, len(sub) - 1, 1, sl_mir, risk, cost_info, times_c, policy=pol)
            self.assertEqual(r_o["exit_idx"], r_m["exit_idx"], f"Mirror exit_idx diff on {pol}")
            self.assertEqual(r_o["exit_reason"], r_m["exit_reason"], f"Mirror reason diff on {pol}")
            self.assertAlmostEqual(r_o["net_2t_r"], r_m["net_2t_r"], places=9, msg=f"Mirror net_2t_r diff on {pol}")

        # Causal truncation: once exited at k_exit, truncating future bars >= k_exit+1 gives 0 diff
        r_cx1 = simulate_climax_ma3_exit_causal(ectx_orig, j_s, len(sub) - 1, -1, sl_p, risk, cost_info, times_c, policy="CX1_Climax_MA3Cross")
        cut = int(r_cx1["exit_idx"]) + 1
        ectx_cut = precompute_climax_exit_context(o[:cut], h[:cut], l[:cut], c[:cut], -1)
        r_cut = simulate_climax_ma3_exit_causal(ectx_cut, j_s, cut - 1, -1, sl_p, risk, cost_info, times_c[:cut], policy="CX1_Climax_MA3Cross")
        self.assertEqual(r_cx1["exit_idx"], r_cut["exit_idx"])
        self.assertAlmostEqual(r_cx1["net_2t_r"], r_cut["net_2t_r"], places=12)

    def test_base_exact_zero_diff_and_three_samples(self) -> None:
        cost_table = r172.r147.r123.load_full_cost_table()
        cases = [
            ("S-0744", "KQ.i@CZCE.OI", "tianqin:KQ.i@CZCE.OI", "3m", 1795467780, -1),
            ("S-0584", "KQ.i@GFEX.lc", "tianqin:KQ.i@GFEX.lc", "60m", 1761123600, 1),
            ("S-0746", "KQ.i@CFFEX.IM", "tianqin:KQ.i@CFFEX.IM", "3m", 1795606020, -1),
        ]
        res_map = {}
        for sid, sym, cid, tf, jt, side in cases:
            cost_info = cost_table[sym.split("@", 1)[1]]
            tick = float(cost_info["tick"])
            bars = list(data_adapter.bars(PROJECT_ROOT, sym, tf, limit=0, contract_id=cid)["bars"])
            times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            j0 = int(np.where(times == jt)[0][0])
            off = max(0, j0 - 400)
            sub = bars[off:]
            j0s = j0 - off
            o, h, l, c = r171.bars_to_arrays(sub)
            times_c = np.array([int(_strict_close_ts(b, tf)) for b in sub], dtype=np.int64)
            ch = r172.r147.r123.prepare_chart_arrays(sub)
            dummy_false = np.zeros(len(sub), dtype=bool)
            sim_cache = {}
            ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
            evs = eng3.scan_v3_unified(ctx_mp, "10_20_35", variant="V3b_RoleAndBar", side=side)
            ev = [e for e in evs if abs(int(e["j"]) - j0s) <= 2][0]
            j_hit = int(ev["j"])
            sl_v, rk_v = r172.compute_unified_stop(h, l, c, int(ev["t_pk"]), j_hit, side, tick)
            ex_std = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_hit, side, sl_v, rk_v)
            ectx = precompute_climax_exit_context(o, h, l, c, side)

            out_s = {}
            for bm in ("StepBE_No48", "Wait3R_No48"):
                r_base = simulate_climax_ma3_exit_causal(ectx, j_hit, len(sub) - 1, side, sl_v, rk_v, cost_info, times_c, base_exit_mode=bm, policy="Base")
                self.assertEqual(r_base["exit_idx"], ex_std[bm]["exit_idx"], f"{sid} {bm} exit_idx mismatch")
                self.assertAlmostEqual(r_base["net_2t_r"], ex_std[bm]["net_2t_r"], places=12, msg=f"{sid} {bm} net_2t_r mismatch")
                out_s[bm] = {
                    pol: simulate_climax_ma3_exit_causal(ectx, j_hit, len(sub) - 1, side, sl_v, rk_v, cost_info, times_c, base_exit_mode=bm, policy=pol)
                    for pol in CLIMAX_EXIT_POLICIES
                }
            res_map[sid] = (off, out_s)

        # S-0744: CX1 exits at 9757 (~+1.00R), CX2 exits at 9756 (+1.28R), Base loses -0.42R/-1.07R
        off744, r744 = res_map["S-0744"]
        self.assertEqual(r744["Wait3R_No48"]["CX1_Climax_MA3Cross"]["exit_idx"] + off744, 9757)
        self.assertGreater(r744["Wait3R_No48"]["CX1_Climax_MA3Cross"]["net_2t_r"], 0.90)
        self.assertEqual(r744["Wait3R_No48"]["CX2_Climax_OppBarOrMA3"]["exit_idx"] + off744, 9756)
        self.assertAlmostEqual(r744["Wait3R_No48"]["CX2_Climax_OppBarOrMA3"]["net_2t_r"], 1.28, delta=0.02)

        # S-0584 (+10.80R) & S-0746 (+5.80R): zero diff across all CX policies
        for sid in ("S-0584", "S-0746"):
            _, rm = res_map[sid]
            for bm in ("StepBE_No48", "Wait3R_No48"):
                base_r = rm[bm]["Base"]["net_2t_r"]
                for pol in CLIMAX_EXIT_POLICIES:
                    self.assertAlmostEqual(rm[bm][pol]["net_2t_r"], base_r, places=12, msg=f"{sid} {bm} {pol} altered orbit trade")


if __name__ == "__main__":
    unittest.main()
