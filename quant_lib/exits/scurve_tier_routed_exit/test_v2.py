"""Tests for `quant_lib.exits.scurve_tier_routed_exit.v2`."""
from __future__ import annotations

import ast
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
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre1  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit.v2 import (  # noqa: E402
    TIER_EXIT_POLICIES,
    WICK_SHIELD_MODES,
    precompute_tier_exit_context,
    simulate_tier_routed_exit_causal,
)
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.gate1_samples_check import _parse_ui_ts, _resolve_str_sample  # noqa: E402
from quant_lib.strategies import scurve_evolved_v2_routed_v1 as strat_routed  # noqa: E402


class TierRoutedExitV2Tests(unittest.TestCase):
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

    def test_exact_v1_parity_when_wick_shield_none(self) -> None:
        bars = list(data_adapter.bars(PROJECT_ROOT, "KQ.i@SHFE.sn", "10m", limit=0, contract_id="tianqin:KQ.i@SHFE.sn")["bars"])
        times_sn = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        j0 = int(np.where(times_sn == 1795602600)[0][0])
        sub = bars[j0 - 250 :]
        o, h, l, c = r171.bars_to_arrays(sub)
        times_c = np.array([int(_strict_close_ts(b, "10m")) for b in sub], dtype=np.int64)
        j_s = 250
        tick = 10.0
        sl_p = 303611.0
        risk = 3184.0
        cost_info = {"tick": tick, "pure_1t_price": tick, "pure_2t_price": 2.0 * tick, "d57_price": tick, "d57_on_price": tick}

        e1 = stre1.precompute_tier_exit_context(o, h, l, c, -1)
        e2 = precompute_tier_exit_context(o, h, l, c, -1)
        for bm in ("StepBE_No48", "Wait3R_No48"):
            for pol in TIER_EXIT_POLICIES:
                r1 = stre1.simulate_tier_routed_exit_causal(
                    e1, j_s, len(sub) - 1, -1, sl_p, risk, cost_info, times_c,
                    base_exit_mode=bm, policy=pol, scale_f=10, scale_m=20,
                )
                r2 = simulate_tier_routed_exit_causal(
                    e2, j_s, len(sub) - 1, -1, sl_p, risk, cost_info, times_c,
                    base_exit_mode=bm, policy=pol, wick_shield="NONE", scale_f=10, scale_m=20,
                )
                self.assertEqual(r1["exit_idx"], r2["exit_idx"])
                self.assertEqual(r1["exit_reason"], r2["exit_reason"])
                self.assertAlmostEqual(r1["net_2t_r"], r2["net_2t_r"], places=12)
                self.assertFalse(r2["had_ws_armed"])

    def test_mirror_scale_and_causal_truncation_all_wick_shields(self) -> None:
        bars = list(data_adapter.bars(PROJECT_ROOT, "KQ.i@SHFE.sn", "10m", limit=0, contract_id="tianqin:KQ.i@SHFE.sn")["bars"])
        times_sn = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        j0 = int(np.where(times_sn == 1795602600)[0][0])
        sub = bars[j0 - 250 : j0 + 60]
        o, h, l, c = r171.bars_to_arrays(sub)
        times_c = np.array([int(_strict_close_ts(b, "10m")) for b in sub], dtype=np.int64)
        j_s = 250
        tick = 10.0
        sl_p = 303611.0
        risk = 3184.0
        cost_info = {"tick": tick, "pure_1t_price": tick, "pure_2t_price": 2.0 * tick, "d57_price": tick, "d57_on_price": tick}

        eo = precompute_tier_exit_context(o, h, l, c, -1)
        k_big = 1_000_000_000.0
        em = precompute_tier_exit_context(k_big - o, k_big - l, k_big - h, k_big - c, 1)
        alpha = 2.75
        es = precompute_tier_exit_context(o * alpha, h * alpha, l * alpha, c * alpha, -1)
        cost_sc = {k: v * alpha for k, v in cost_info.items()}

        for pol in ("Base", "SD2_StallDiv_Ratchet"):
            for ws in WICK_SHIELD_MODES:
                ro = simulate_tier_routed_exit_causal(
                    eo, j_s, len(sub) - 1, -1, sl_p, risk, cost_info, times_c,
                    base_exit_mode="Wait3R_No48", policy=pol, wick_shield=ws, scale_f=10, scale_m=20,
                )
                rm = simulate_tier_routed_exit_causal(
                    em, j_s, len(sub) - 1, 1, k_big - sl_p, risk, cost_info, times_c,
                    base_exit_mode="Wait3R_No48", policy=pol, wick_shield=ws, scale_f=10, scale_m=20,
                )
                rs = simulate_tier_routed_exit_causal(
                    es, j_s, len(sub) - 1, -1, sl_p * alpha, risk * alpha, cost_sc, times_c,
                    base_exit_mode="Wait3R_No48", policy=pol, wick_shield=ws, scale_f=10, scale_m=20,
                )
                self.assertEqual(ro["exit_idx"], rm["exit_idx"], f"Mirror exit_idx {pol} {ws}")
                self.assertEqual(ro["exit_reason"], rm["exit_reason"], f"Mirror reason {pol} {ws}")
                self.assertAlmostEqual(ro["net_2t_r"], rm["net_2t_r"], places=8, msg=f"Mirror R {pol} {ws}")
                self.assertEqual(ro["exit_idx"], rs["exit_idx"], f"Scale exit_idx {pol} {ws}")
                self.assertAlmostEqual(ro["net_2t_r"], rs["net_2t_r"], places=10, msg=f"Scale R {pol} {ws}")

                cut = int(ro["exit_idx"]) + 1
                ecut = precompute_tier_exit_context(o[:cut], h[:cut], l[:cut], c[:cut], -1)
                rc = simulate_tier_routed_exit_causal(
                    ecut, j_s, cut - 1, -1, sl_p, risk, cost_info, times_c[:cut],
                    base_exit_mode="Wait3R_No48", policy=pol, wick_shield=ws, scale_f=10, scale_m=20,
                )
                self.assertEqual(ro["exit_idx"], rc["exit_idx"], f"Causal trunc {pol} {ws}")
                self.assertAlmostEqual(ro["net_2t_r"], rc["net_2t_r"], places=12)

    def test_benchmark_sn10m_jm5m_s0005_s0584(self) -> None:
        cost_table = r172.r147.r123.load_full_cost_table()

        def _run_case(sym: str, tf: str, jt: int, sd: int):
            key = sym.split("@", 1)[-1]
            cinfo = cost_table[key]
            tick = float(cinfo["tick"])
            bars = list(data_adapter.bars(PROJECT_ROOT, sym, tf, limit=0, contract_id=f"tianqin:{sym}")["bars"])
            times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            j0 = int(np.argmin(np.abs(times - jt)))
            off = max(0, j0 - 450)
            sub = bars[off:]
            j0s = j0 - off
            o, h, l, c = r171.bars_to_arrays(sub)
            t_sub = np.array([int(b["time"]) for b in sub], dtype=np.int64)
            tc = np.array([int(_strict_close_ts(b, tf)) for b in sub], dtype=np.int64)
            res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="full_ab_it", min_j=max(0, j0s - 15))
            cand = [ev for ev in res["events"] if int(ev["side"]) == sd and abs(int(ev["j"]) - j0s) <= 3]
            chosen = sorted(cand, key=lambda x: (abs(int(x["j"]) - j0s), int(x["prio"])))[0]
            j_hit = int(chosen["j"])
            ctx_reg = mma_v5.precompute_multi_s_v5_context(o, h, l, c)
            sl_v, rk_v, _ = strat_routed.resolve_evolved_stop_for_event(h, l, c, chosen, tick, ctx_reg=ctx_reg)
            ectx = precompute_tier_exit_context(o, h, l, c, sd)
            sf, sm = [int(x) for x in str(chosen["scale"]).split("_")][:2]
            return {
                ws: simulate_tier_routed_exit_causal(
                    ectx, j_hit, len(sub) - 1, sd, sl_v, rk_v, cinfo, tc,
                    base_exit_mode="Wait3R_No48", policy="SD2_StallDiv_Ratchet",
                    wick_shield=ws, scale_f=sf, scale_m=sm,
                )
                for ws in WICK_SHIELD_MODES
            }

        sn = _run_case("KQ.i@SHFE.sn", "10m", 1795602600, -1)
        self.assertEqual(sn["NONE"]["bars_held"], 17)
        self.assertAlmostEqual(sn["NONE"]["net_2t_r"], 3.3804, places=3)
        for ws in ("WS1a_Close_MA35", "WS1b_Close_Ded10", "WS2a_MA10Cap_MA35", "WS2b_MA10Cap_Ded10", "WS3_MA10Cap_BreakRatchet"):
            self.assertGreaterEqual(sn[ws]["bars_held"], 38, f"SN 10m {ws}")
            self.assertGreater(sn[ws]["net_2t_r"], 3.50, f"SN 10m {ws}")
            self.assertTrue(sn[ws]["had_ws_armed"])
        self.assertGreater(sn["WS3_MA10Cap_BreakRatchet"]["net_2t_r"], 5.50)

        jm = _run_case("KQ.i@DCE.jm", "5m", int(_parse_ui_ts("2026-11-24 22:55")), 1)
        for ws in WICK_SHIELD_MODES:
            self.assertEqual(jm[ws]["bars_held"], 29)
            self.assertAlmostEqual(jm[ws]["net_2t_r"], jm["NONE"]["net_2t_r"], places=8)

        m_s5 = _resolve_str_sample("STR-V2-0012/S-0005")
        s5 = _run_case(str(m_s5["contract_id"]).split("tianqin:", 1)[-1], str(m_s5["tf"]).lstrip("s"), int(m_s5["anchor_ts"]), 1)
        for ws in ("WS2a_MA10Cap_MA35", "WS2b_MA10Cap_Ded10", "WS3_MA10Cap_BreakRatchet"):
            self.assertAlmostEqual(s5[ws]["net_2t_r"], s5["NONE"]["net_2t_r"], places=8)


if __name__ == "__main__":
    unittest.main(verbosity=2)
