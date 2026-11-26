"""Tests for `quant_lib.exits.climax_ma3_exit.v2` early-launch climax exit gating."""
from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402

from quant_lib.entries.s_curve import v3_unified as eng3  # noqa: E402
from quant_lib.exits.climax_ma3_exit.v2 import (  # noqa: E402
    EARLY_CLIMAX_EXIT_POLICIES,
    precompute_climax_exit_context,
    simulate_early_climax_ma3_exit_causal,
)
from quant_lib.regimes.climax_orbit_fsm import v1 as co_fsm  # noqa: E402
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402


class ClimaxMa3ExitV2Tests(unittest.TestCase):
    def test_ast_d75_and_decoupling(self) -> None:
        src_path = Path(__file__).resolve().with_name("v2.py")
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

        scale = 3.7
        ectx_sc = precompute_climax_exit_context(o * scale, h * scale, l * scale, c * scale, -1)
        cost_sc = {
            "tick": tick * scale,
            "pure_1t_price": 1.0 * scale,
            "pure_2t_price": 2.0 * scale,
            "d57_price": 1.0 * scale,
            "d57_on_price": 1.0 * scale,
        }

        for bm in ("StepBE_No48", "Wait3R_No48"):
            for pol in EARLY_CLIMAX_EXIT_POLICIES:
                r_o = simulate_early_climax_ma3_exit_causal(ectx_orig, j_s, len(sub) - 1, -1, sl_p, risk, cost_info, times_c, base_exit_mode=bm, policy=pol)
                r_m = simulate_early_climax_ma3_exit_causal(ectx_mir, j_s, len(sub) - 1, 1, sl_mir, risk, cost_info, times_c, base_exit_mode=bm, policy=pol)
                r_s = simulate_early_climax_ma3_exit_causal(ectx_sc, j_s, len(sub) - 1, -1, sl_p * scale, risk * scale, cost_sc, times_c, base_exit_mode=bm, policy=pol)
                self.assertEqual(r_o["exit_idx"], r_m["exit_idx"], f"Mirror exit_idx diff on {bm} {pol}")
                self.assertEqual(r_o["exit_reason"], r_m["exit_reason"], f"Mirror reason diff on {bm} {pol}")
                # K=1e9 float64 ULP ~1.2e-7 / risk (~29) -> ~4e-9 on SL fills
                self.assertAlmostEqual(r_o["net_2t_r"], r_m["net_2t_r"], places=7, msg=f"Mirror net_2t_r diff on {bm} {pol}")
                self.assertEqual(r_o["exit_idx"], r_s["exit_idx"], f"Scale exit_idx diff on {bm} {pol}")
                self.assertAlmostEqual(r_o["net_2t_r"], r_s["net_2t_r"], places=9, msg=f"Scale net_2t_r diff on {bm} {pol}")

        r_ec1 = simulate_early_climax_ma3_exit_causal(ectx_orig, j_s, len(sub) - 1, -1, sl_p, risk, cost_info, times_c, policy="EC1_Early6_MA3Cross")
        cut = int(r_ec1["exit_idx"]) + 1
        ectx_cut = precompute_climax_exit_context(o[:cut], h[:cut], l[:cut], c[:cut], -1)
        r_cut = simulate_early_climax_ma3_exit_causal(ectx_cut, j_s, cut - 1, -1, sl_p, risk, cost_info, times_c[:cut], policy="EC1_Early6_MA3Cross")
        self.assertEqual(r_ec1["exit_idx"], r_cut["exit_idx"])
        self.assertAlmostEqual(r_ec1["net_2t_r"], r_cut["net_2t_r"], places=12)

    def test_synthetic_early_vs_late_orbit_separation(self) -> None:
        # Case A: early R3 launch k=2 with MA3 cross at k=4 (mfe < 3R) -> EC1..EC4 all cut at k=4
        n = 40
        j_entry = 20
        base_c = np.full(n, 100.0, dtype=np.float64)
        base_o = np.full(n, 100.0, dtype=np.float64)
        base_h = np.full(n, 101.0, dtype=np.float64)
        base_l = np.full(n, 99.0, dtype=np.float64)
        times_c = np.arange(n, dtype=np.int64) * 60 + 1_700_000_000
        cost_info = {"tick": 0.1, "pure_1t_price": 0.1, "pure_2t_price": 0.2, "d57_price": 0.1, "d57_on_price": 0.1}

        def _make_ectx(reg_state: np.ndarray, ma3_sig: np.ndarray, c_vals: np.ndarray, h_vals: np.ndarray, l_vals: np.ndarray, o_vals: np.ndarray | None = None) -> dict:
            p0 = float(c_vals[0])
            o_v = base_o if o_vals is None else o_vals
            return {
                "version": "2.0.0-test",
                "side": 1,
                "n": n,
                "p0": p0,
                "o0_m": o_v - p0,
                "h0_m": h_vals - p0,
                "l0_m": l_vals - p0,
                "c0_m": c_vals - p0,
                "atr_eff": np.full(n, 2.0, dtype=np.float64),
                "reg_state": reg_state,
                "dc_f": np.full(n, 3.0, dtype=np.float64),
                "climax_was_silky": np.zeros(n, dtype=bool),
                "climax_opp_bar_sig": np.zeros(n, dtype=bool),
                "climax_ma3_exit_sig": ma3_sig,
            }

        reg_a = np.full(n, co_fsm.STATE_R1_LAUNCH_OR_STEP, dtype=np.int8)
        reg_a[j_entry + 2 : j_entry + 6] = co_fsm.STATE_R3_CLIMAX_DETACH
        sig_a = np.zeros(n, dtype=bool)
        sig_a[j_entry + 4] = True
        c_a = base_c.copy()
        h_a = base_h.copy()
        l_a = base_l.copy()
        o_a = base_o.copy()
        c_a[j_entry + 1 : j_entry + 10] = 104.0
        o_a[j_entry + 1 : j_entry + 10] = 103.5
        h_a[j_entry + 1 : j_entry + 10] = 105.0
        l_a[j_entry + 1 : j_entry + 10] = 103.0
        # sl=96 (risk=4.0), fav at k=4 is 5.0 (1.25R < 3R)
        ectx_a = _make_ectx(reg_a, sig_a, c_a, h_a, l_a, o_a)
        for pol in ("CX1_FullHorizon", "EC1_Early6_MA3Cross", "EC2_Early6_OppOrMA3", "EC3_PreOrbit_MA3Cross", "EC4_Early6_Pre3R_MA3Cross"):
            ra = simulate_early_climax_ma3_exit_causal(ectx_a, j_entry, n - 1, 1, 96.0, 4.0, cost_info, times_c, policy=pol)
            self.assertEqual(ra["exit_idx"], j_entry + 4, f"Case A {pol} failed to exit at k=4")
            self.assertTrue(ra["had_policy_armed"])

        # Case B: steady orbit k=1..8 (R2_STEADY_ORBIT), then R3 onset + MA3 cross at k=12 with MFE > 3R
        reg_b = np.full(n, co_fsm.STATE_R2_STEADY_ORBIT, dtype=np.int8)
        reg_b[: j_entry + 1] = co_fsm.STATE_R1_LAUNCH_OR_STEP
        reg_b[j_entry + 10 : j_entry + 15] = co_fsm.STATE_R3_CLIMAX_DETACH
        sig_b = np.zeros(n, dtype=bool)
        sig_b[j_entry + 12] = True
        c_b = base_c.copy()
        h_b = base_h.copy()
        l_b = base_l.copy()
        o_b = base_o.copy()
        o_b[j_entry + 1 :] = 114.5
        c_b[j_entry + 1 :] = 115.0
        h_b[j_entry + 1 :] = 116.0
        l_b[j_entry + 1 :] = 114.0
        ectx_b = _make_ectx(reg_b, sig_b, c_b, h_b, l_b, o_b)
        r_b_base = simulate_early_climax_ma3_exit_causal(ectx_b, j_entry, n - 1, 1, 96.0, 4.0, cost_info, times_c, policy="Base")
        r_b_cx1 = simulate_early_climax_ma3_exit_causal(ectx_b, j_entry, n - 1, 1, 96.0, 4.0, cost_info, times_c, policy="CX1_FullHorizon")
        self.assertEqual(r_b_cx1["exit_idx"], j_entry + 12)
        self.assertEqual(r_b_base["exit_idx"], n - 1)
        for pol in ("EC1_Early6_MA3Cross", "EC2_Early6_OppOrMA3", "EC3_PreOrbit_MA3Cross", "EC4_Early6_Pre3R_MA3Cross"):
            rp = simulate_early_climax_ma3_exit_causal(ectx_b, j_entry, n - 1, 1, 96.0, 4.0, cost_info, times_c, policy=pol)
            self.assertEqual(rp["exit_idx"], r_b_base["exit_idx"], f"Case B {pol} should keep full runner")
            self.assertEqual(rp["net_2t_r"], r_b_base["net_2t_r"], f"Case B {pol} should be bit-for-bit Base")
            self.assertFalse(rp["had_policy_armed"], f"Case B {pol} should not arm")

    def test_three_anchor_samples(self) -> None:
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
            ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
            evs = eng3.scan_v3_unified(ctx_mp, "10_20_35", variant="V3b_RoleAndBar", side=side)
            ev = [e for e in evs if abs(int(e["j"]) - j0s) <= 2][0]
            j_hit = int(ev["j"])
            sl_v, rk_v = r172.compute_unified_stop(h, l, c, int(ev["t_pk"]), j_hit, side, tick)
            ectx = precompute_climax_exit_context(o, h, l, c, side)
            out_s = {}
            for bm in ("StepBE_No48", "Wait3R_No48"):
                out_s[bm] = {
                    pol: simulate_early_climax_ma3_exit_causal(ectx, j_hit, len(sub) - 1, side, sl_v, rk_v, cost_info, times_c, base_exit_mode=bm, policy=pol)
                    for pol in EARLY_CLIMAX_EXIT_POLICIES
                }
            res_map[sid] = (off, out_s)

        off744, r744 = res_map["S-0744"]
        for pol in ("CX1_FullHorizon", "EC1_Early6_MA3Cross", "EC3_PreOrbit_MA3Cross", "EC4_Early6_Pre3R_MA3Cross"):
            self.assertEqual(r744["Wait3R_No48"][pol]["exit_idx"] + off744, 9757, pol)
            self.assertGreater(r744["Wait3R_No48"][pol]["net_2t_r"], 0.90, pol)
        self.assertEqual(r744["Wait3R_No48"]["EC2_Early6_OppOrMA3"]["exit_idx"] + off744, 9756)
        self.assertAlmostEqual(r744["Wait3R_No48"]["EC2_Early6_OppOrMA3"]["net_2t_r"], 1.28, delta=0.02)

        for sid in ("S-0584", "S-0746"):
            _, rm = res_map[sid]
            for bm in ("StepBE_No48", "Wait3R_No48"):
                base_r = rm[bm]["Base"]["net_2t_r"]
                for pol in EARLY_CLIMAX_EXIT_POLICIES:
                    self.assertEqual(rm[bm][pol]["net_2t_r"], base_r, f"{sid} {bm} {pol} altered orbit trade")


if __name__ == "__main__":
    unittest.main()
