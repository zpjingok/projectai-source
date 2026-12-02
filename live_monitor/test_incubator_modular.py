"""Unit tests for modular Regime + Entry + Exit mounting in `live_monitor/incubator/runner.py`."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
for _p in (HERE, PROJECT_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest import core_v1 as core  # noqa: E402
from incubator import runner as inc_runner  # noqa: E402


def _make_bars(n: int = 80) -> list[dict]:
    base_ts = 1795000000
    bars = []
    for i in range(n):
        c = 100.0 + 0.5 * i
        bars.append({
            "time": base_ts + i * 3600,
            "open": c - 0.2,
            "high": c + 0.8,
            "low": c - 0.8,
            "close": c,
            "gap_before": "0",
            "is_complete": "1",
        })
    return bars


class TestIncubatorModularMounting(unittest.TestCase):
    def test_discover_and_evaluate_modular_regime_entry_exit_plugin(self) -> None:
        plugin_code = """
STRATEGY_ID = "test_modular_recipe_v1"
LABEL = "模块化测试配方"
START_DATE = "2026-11-20"
TIMEFRAMES = ("60m",)
EXIT_SCHEME = "CUSTOM_TEST_EXIT"

def REGIME_FN(symbol, tf, bars, bars_by_tf):
    return {"allow_after": 30, "exit_tag": "custom_regime_exit"}

def REGIME_GATE_FN(raw_sig, regime_ctx):
    return int(raw_sig["sig_idx"]) >= int(regime_ctx["allow_after"])

def ENTRY_FN(symbol, tf, bars, bars_by_tf):
    # Signal 0 at bar 20 should be blocked by REGIME_GATE_FN; signal 1 at bar 40 should pass.
    return [
        {"sig_idx": 20, "side": 1, "sl_price": float(bars[20]["close"]) - 2.0, "note": "blocked"},
        {"sig_idx": 40, "side": 1, "sl_price": float(bars[40]["close"]) - 2.0, "note": "allowed"},
    ]

def EXIT_FN(tr, bars, prep_micro, bars_by_tf, regime_ctx):
    entry_idx = int(tr["entry_idx"])
    exit_idx = min(len(bars) - 1, entry_idx + 2)
    exit_p = float(bars[exit_idx]["close"])
    ret_r = (exit_p - float(tr["entry_p"])) / float(tr["risk"])
    return {
        "ret_r": round(ret_r, 4),
        "net_2t_r": round(ret_r - 0.05, 4),
        "exit_idx": exit_idx,
        "exit_time": int(bars[exit_idx]["time"]),
        "exit_price": exit_p,
        "exit_reason": regime_ctx["exit_tag"],
        "bars_held": exit_idx - entry_idx,
        "still_open": False,
        "breakeven_idx": None,
    }
"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            (tmp_dir / "test_modular_recipe.py").write_text(plugin_code, encoding="utf-8")

            strats = inc_runner.discover_strategies(tmp_dir)
            self.assertEqual(len(strats), 1)
            st = strats[0]
            self.assertEqual(st["strategy_id"], "test_modular_recipe_v1")
            self.assertEqual(st["exit_scheme"], "CUSTOM_TEST_EXIT")
            self.assertTrue(callable(st["regime_fn"]))
            self.assertTrue(callable(st["regime_gate_fn"]))
            self.assertTrue(callable(st["exit_fn"]))

            bars = _make_bars(80)
            bars_cache = {("KQ.i@SHFE.rb", "60m"): bars}
            prep_cache = {}
            strict_cache = {("KQ.i@SHFE.rb", "60m"): [int(b["time"]) + 3600 for b in bars]}

            meta, records = inc_runner._evaluate_strategy(
                st,
                [{"symbol": "KQ.i@SHFE.rb", "name": "螺纹"}],
                bars_cache,
                prep_cache,
                strict_cache,
                lookback_bars=100,
                prior_file=tmp_dir / "prior.json",
            )
            self.assertEqual(meta["strategy_id"], "test_modular_recipe_v1")
            self.assertEqual(len(records), 1, "Only bar-40 signal should pass REGIME_GATE_FN")
            rec = records[0]
            self.assertEqual(rec["note"], "allowed")
            self.assertEqual(rec["model"]["reason"], "custom_regime_exit")
            self.assertEqual(rec["model"]["bars_held"], 2)
            self.assertEqual(rec["model"]["status"], "closed")

    def test_existing_incubator_plugins_still_discover(self) -> None:
        strats = inc_runner.discover_strategies()
        self.assertGreaterEqual(len(strats), 12)
        by_id = {s["strategy_id"]: s for s in strats}
        modular_specs = {
            "cand_scurve_v2_t1_5_10_20_e3": (
                ("5m", "10m", "15m", "30m", "60m", "120m"),
                "StepBE_No48_E3",
            ),
            "cand_scurve_evo2_full_routed": (
                ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d"),
                "TierRouted_W3SD2_SBTB1r",
            ),
            "cand_scurve_evo2_gold_ait_5m_2d": (
                ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"),
                "Wait3R_No48_SD2",
            ),
            "cand_scurve_evo2_full_routed_v2": (
                ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d"),
                "TierRouted_W3SD2_SBTB1r",
            ),
            "cand_scurve_evo2_gold_ait_5m_2d_v2": (
                ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"),
                "Wait3R_No48_SD2",
            ),
            "cand_cascade_v2_fs3_core_15m_1d": (
                ("15m", "30m", "60m", "120m", "240m", "1d"),
                "StageRouted_W3SD2_ORX6",
            ),
            "cand_cascade_v2_p3_fs3_swing_60m_1d": (
                ("60m", "120m", "240m", "1d"),
                "OrbitRail_ORX6_Baton",
            ),
            "cand_cascade_v3_p3_fs3_swing_60m_1d_v2": (
                ("60m", "120m", "240m", "1d"),
                "OrbitRail_ORX6_Baton",
            ),
            "cand_highwr_routed_v2_x0_3m_1d": (
                ("3m", "5m", "10m", "30m", "60m", "120m", "240m", "1d"),
                "DualSpeedV3_X0_StepBE",
            ),
            "cand_highwr_evo3_ds4_3m_1d": (
                ("3m", "5m", "10m", "30m", "60m", "120m", "240m", "1d"),
                "DualSpeedV3_DS4_ProfitLock065",
            ),
        }
        gated_modular_ids = {
            "cand_scurve_evo2_full_routed_v2",
            "cand_scurve_evo2_gold_ait_5m_2d_v2",
            "cand_cascade_v2_fs3_core_15m_1d",
            "cand_cascade_v2_p3_fs3_swing_60m_1d",
            "cand_cascade_v3_p3_fs3_swing_60m_1d_v2",
            "cand_highwr_routed_v2_x0_3m_1d",
            "cand_highwr_evo3_ds4_3m_1d",
        }
        for mid in modular_specs:
            self.assertIn(mid, by_id)
        for sid, s in by_id.items():
            self.assertTrue(callable(s["detect_signals"]))
            if sid in modular_specs:
                exp_tfs, exp_scheme = modular_specs[sid]
                self.assertTrue(callable(s["regime_fn"]))
                self.assertTrue(callable(s["exit_fn"]))
                if sid in gated_modular_ids:
                    self.assertTrue(callable(s["regime_gate_fn"]))
                self.assertEqual(s["timeframes"], exp_tfs)
                self.assertEqual(s["exit_scheme"], exp_scheme)
            else:
                self.assertIsNone(s["exit_fn"])

    def test_scurve_v2_t1_5_10_20_e3_parity_causality_and_mirror(self) -> None:
        import hashlib
        import math
        import numpy as np
        research_ui = PROJECT_ROOT / "research-ui"
        if str(research_ui) not in sys.path:
            sys.path.insert(0, str(research_ui))
        import data_adapter
        from incubator.strategies import (
            cand_scurve_v2_t1_5_10_20 as base_mod,
            cand_scurve_v2_t1_5_10_20_e3 as e3_mod,
        )
        from quant_lib.entries.s_curve import v2_core, v2_dual_track_engine as eng2
        from quant_lib.entries.s_curve.v1_core import bars_to_ohlc
        from quant_lib.exits.scurve_traj_river import v1 as stex
        from signal_detector import normalize_completed_bars

        self.assertEqual(
            hashlib.sha256(Path(eng2.__file__).resolve().read_bytes()).hexdigest()[:12],
            "ab137549843c",
        )
        self.assertEqual(
            hashlib.sha256(Path(stex.__file__).resolve().read_bytes()).hexdigest()[:12],
            "76aefdd6065b",
        )

        for sym in ("KQ.i@DCE.p", "KQ.i@GFEX.lc"):
            tf = "60m"
            raw = data_adapter.bars(
                PROJECT_ROOT, sym, tf, limit=1800, contract_id=f"tianqin:{sym}", copy_result=False
            ).get("bars") or []
            bars = normalize_completed_bars(raw, max_bars=1800)
            self.assertGreater(len(bars), 200)

            base_sigs = base_mod.detect_signals(sym, tf, bars, {tf: bars})
            e3_sigs = e3_mod.ENTRY_FN(sym, tf, bars, {tf: bars})
            self.assertEqual(e3_sigs, base_sigs)
            self.assertGreater(len(e3_sigs), 0)

            reg_ctx = e3_mod.REGIME_FN(sym, tf, bars, {tf: bars})
            self.assertTrue(reg_ctx["ready"])
            o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
            times_c = np.array([int(b["time"]) + 3600 for b in bars], dtype=np.int64)
            tick = float(v2_core.safe_tick(sym, bars))
            zeros = np.zeros(len(bars), dtype=bool)
            ctx_v2 = eng2.precompute_engine_context(
                o_raw, h_raw, l_raw, c_raw,
                np.array([int(b["time"]) for b in bars], dtype=np.int64),
                tf_sec=3600, shift_p0=True,
            )
            hits = eng2.scan_series_dual_track(ctx_v2, scale_key="5_10_20", min_j=0)["track1_b4"]
            peak_ref = {
                (int(h["j"]), int(h["side"])): (
                    float(np.max(h_raw[int(h["t0"]) : int(h["t_pk"]) + 1]))
                    if int(h["side"]) == 1
                    else float(np.min(l_raw[int(h["t0"]) : int(h["t_pk"]) + 1]))
                )
                for h in hits
            }
            cost_info = {
                "tick": tick, "pure_1t_price": tick, "pure_2t_price": 2.0 * tick,
                "d57_price": tick, "d57_on_price": tick,
            }

            closed_checks = 0
            for s in e3_sigs:
                j = int(s["sig_idx"])
                side = int(s["side"])
                entry_p = float(s["entry_p"])
                sl_p = float(s["sl_price"])
                risk = abs(entry_p - sl_p)
                tr = {
                    "symbol": sym, "sym": sym, "micro_tf": tf, "side": side,
                    "entry_idx": j, "entry_p": entry_p, "sl_p": sl_p, "risk": risk,
                }
                got = e3_mod.EXIT_FN(tr, bars, {}, {tf: bars}, reg_ctx)

                ectx_dir = stex.precompute_exit_context(
                    o_raw, h_raw, l_raw, c_raw, side, tick=tick, f=5, m=10,
                    cr_mask=zeros, dk_mask=zeros,
                )
                ref = stex.simulate_traj_river_exit_causal(
                    ectx_dir, j, len(bars) - 1, side, sl_p, risk, peak_ref[(j, side)],
                    cost_info, times_c, tf=tf, scale_f=5,
                    base_exit_mode="StepBE_No48", policy="E3_PeakRejectTight",
                )
                self.assertEqual(got["exit_idx"], ref["exit_idx"])
                self.assertEqual(got["breakeven_idx"], ref["breakeven_idx"])
                self.assertEqual(got["bars_held"], ref["bars_held"])
                self.assertAlmostEqual(got["ret_r"], ref["gross_r"], places=4)
                self.assertAlmostEqual(got["net_2t_r"], ref["net_2t_r"], places=4)
                self.assertTrue(math.isfinite(got["exit_price"]) and got["exit_price"] > 0.0)

                if ref["exit_reason"] != "end_horizon" and closed_checks < 2:
                    closed_checks += 1
                    ex_i = int(got["exit_idx"])
                    sub_bars = bars[: ex_i + 1]
                    sub_ctx = e3_mod.REGIME_FN(sym, tf, sub_bars, {tf: sub_bars})
                    got_sub = e3_mod.EXIT_FN(tr, sub_bars, {}, {tf: sub_bars}, sub_ctx)
                    self.assertEqual(got_sub, got)

                    tail_bars = bars[: j + 1]
                    tail_ctx = e3_mod.REGIME_FN(sym, tf, tail_bars, {tf: tail_bars})
                    got_tail = e3_mod.EXIT_FN(tr, tail_bars, {}, {tf: tail_bars}, tail_ctx)
                    self.assertTrue(got_tail["still_open"])
                    self.assertEqual(got_tail["status"], "OPEN")
                    self.assertEqual(got_tail["exit_reason"], "open_live_tail")
                    self.assertEqual(got_tail["exit_idx"], j)
                    self.assertEqual(got_tail["bars_held"], 0)
                    self.assertEqual(got_tail["ret_r"], 0.0)

            k_ref = 2.0 * float(np.median(c_raw))
            if k_ref <= float(np.max(h_raw)) + 50.0:
                k_ref = float(np.max(h_raw)) + 100.0
            bars_mir = [
                {
                    **b,
                    "open": k_ref - float(b["open"]),
                    "high": k_ref - float(b["low"]),
                    "low": k_ref - float(b["high"]),
                    "close": k_ref - float(b["close"]),
                }
                for b in bars
            ]
            mir_sigs = e3_mod.ENTRY_FN(sym, tf, bars_mir, {tf: bars_mir})
            mir_ctx = e3_mod.REGIME_FN(sym, tf, bars_mir, {tf: bars_mir})
            self.assertEqual(len(mir_sigs), len(e3_sigs))
            for orig_s, mir_s in zip(e3_sigs, mir_sigs):
                tr_o = {
                    "symbol": sym, "sym": sym, "micro_tf": tf, "side": int(orig_s["side"]),
                    "entry_idx": int(orig_s["sig_idx"]), "entry_p": float(orig_s["entry_p"]),
                    "sl_p": float(orig_s["sl_price"]),
                    "risk": abs(float(orig_s["entry_p"]) - float(orig_s["sl_price"])),
                }
                tr_m = {
                    "symbol": sym, "sym": sym, "micro_tf": tf, "side": int(mir_s["side"]),
                    "entry_idx": int(mir_s["sig_idx"]), "entry_p": float(mir_s["entry_p"]),
                    "sl_p": float(mir_s["sl_price"]),
                    "risk": abs(float(mir_s["entry_p"]) - float(mir_s["sl_price"])),
                }
                out_o = e3_mod.EXIT_FN(tr_o, bars, {}, {tf: bars}, reg_ctx)
                out_m = e3_mod.EXIT_FN(tr_m, bars_mir, {}, {tf: bars_mir}, mir_ctx)
                self.assertEqual(out_m["exit_idx"], out_o["exit_idx"])
                self.assertEqual(out_m["breakeven_idx"], out_o["breakeven_idx"])
                self.assertEqual(out_m["exit_reason"], out_o["exit_reason"])
                self.assertAlmostEqual(out_m["ret_r"], out_o["ret_r"], places=4)
                self.assertAlmostEqual(out_m["net_2t_r"], out_o["net_2t_r"], places=4)
                self.assertAlmostEqual(out_m["exit_price"], k_ref - out_o["exit_price"], places=2)

    def test_scurve_evo2_dual_plugins_routing_causality_and_mirror(self) -> None:
        import numpy as np
        research_ui = PROJECT_ROOT / "research-ui"
        if str(research_ui) not in sys.path:
            sys.path.insert(0, str(research_ui))
        import data_adapter
        from incubator.strategies import (
            cand_scurve_evo2_full_routed as full_mod,
            cand_scurve_evo2_gold_ait_5m_2d as gold_mod,
        )
        from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2
        from quant_lib.exits.scurve_tier_routed_exit import v1 as stre
        from signal_detector import normalize_completed_bars

        strats = {s["strategy_id"]: s for s in inc_runner.discover_strategies()}
        sym, tf = "KQ.i@DCE.jm", "5m"
        raw = data_adapter.bars(
            PROJECT_ROOT, sym, tf, limit=1600, contract_id=f"tianqin:{sym}", copy_result=False
        ).get("bars") or []
        bars = normalize_completed_bars(raw, max_bars=1600)
        self.assertGreater(len(bars), 400)

        bars_cache = {(sym, tf): bars}
        strict_cache = {(sym, tf): [int(b["time"]) + 300 for b in bars]}
        prep_cache = {}

        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            for mod, sid in ((full_mod, "cand_scurve_evo2_full_routed"), (gold_mod, "cand_scurve_evo2_gold_ait_5m_2d")):
                st = {**strats[sid], "timeframes": (tf,)}
                payload, recs = inc_runner._evaluate_strategy(
                    st, [{"symbol": sym, "name": "焦煤"}], bars_cache, prep_cache, strict_cache,
                    lookback_bars=1200, prior_file=tpath / f"{sid}.json",
                )
                self.assertGreater(len(recs), 0)
                if sid == "cand_scurve_evo2_gold_ait_5m_2d":
                    self.assertTrue(all("副B" not in r["note"] for r in recs))
                    self.assertTrue(all("主A" in r["note"] or "主C" in r["note"] for r in recs))
                else:
                    self.assertTrue(any("副B" in r["note"] for r in recs))

        # Verify stripped `tr` routing inside REGIME_FN + EXIT_FN matches exact tier policies & 1e9 mirror
        full_ctx = full_mod.REGIME_FN(sym, tf, bars, {tf: bars})
        full_sigs = full_mod.ENTRY_FN(sym, tf, bars, {tf: bars})
        gold_sigs = gold_mod.ENTRY_FN(sym, tf, bars, {tf: bars})
        gold_keys = {(s["sig_idx"], s["side"]) for s in gold_sigs}
        self.assertTrue(gold_keys.issubset({(s["sig_idx"], s["side"]) for s in full_sigs}))

        b_sigs = [s for s in full_sigs if s["evo_tier"] == evo2.EVO_TIER_B_V2_EARLY_REV]
        a_sigs = [s for s in full_sigs if s["evo_tier"] in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)]
        self.assertGreater(len(b_sigs), 0)
        self.assertGreater(len(a_sigs), 0)

        tick = float(full_ctx["tick"])
        o_raw = full_ctx["o_raw"]
        h_raw = full_ctx["h_raw"]
        l_raw = full_ctx["l_raw"]
        c_raw = full_ctx["c_raw"]
        times_c = full_ctx["times_c"]
        cost_info = full_ctx["cost_info"]

        for s_pick, exp_bm, exp_pol in (
            (b_sigs[0], "StepBE_No48", "TB1r_Bar10_StallRatchet"),
            (a_sigs[0], "Wait3R_No48", "SD2_StallDiv_Ratchet"),
        ):
            j = int(s_pick["sig_idx"])
            sd = int(s_pick["side"])
            stripped_tr = {
                "symbol": sym, "sym": sym, "micro_tf": tf, "side": sd,
                "entry_idx": j, "entry_p": float(s_pick["entry_p"]),
                "sl_p": float(s_pick["sl_price"]), "risk": float(s_pick["risk"]),
            }
            got = full_mod.EXIT_FN(stripped_tr, bars, {}, {tf: bars}, full_ctx)
            ectx = stre.precompute_tier_exit_context(o_raw, h_raw, l_raw, c_raw, sd)
            parts = [int(x) for x in s_pick["scale"].split("_")]
            ref = stre.simulate_tier_routed_exit_causal(
                ectx, j, len(bars) - 1, sd, float(s_pick["sl_price"]), float(s_pick["risk"]),
                cost_info, times_c, base_exit_mode=exp_bm, policy=exp_pol, scale_f=parts[0], scale_m=parts[1],
            )
            self.assertEqual(got["exit_idx"], ref["exit_idx"])
            self.assertAlmostEqual(got["net_2t_r"], ref["net_2t_r"], places=4)

        k_big = 1_000_000_000.0
        bars_mir = [
            {
                **b,
                "open": k_big - float(b["open"]),
                "high": k_big - float(b["low"]),
                "low": k_big - float(b["high"]),
                "close": k_big - float(b["close"]),
            }
            for b in bars
        ]
        mir_ctx = full_mod.REGIME_FN(sym, tf, bars_mir, {tf: bars_mir})
        mir_sigs = full_mod.ENTRY_FN(sym, tf, bars_mir, {tf: bars_mir})
        self.assertEqual(
            [(s["sig_idx"], s["side"], s["evo_tier"], s["scale"]) for s in full_sigs],
            [(s["sig_idx"], -s["side"], s["evo_tier"], s["scale"]) for s in mir_sigs],
        )
        ex_o = full_mod.EXIT_FN(
            {"symbol": sym, "micro_tf": tf, "side": full_sigs[0]["side"], "entry_idx": full_sigs[0]["sig_idx"],
             "entry_p": full_sigs[0]["entry_p"], "sl_p": full_sigs[0]["sl_price"], "risk": full_sigs[0]["risk"]},
            bars, {}, {tf: bars}, full_ctx,
        )
        ex_m = full_mod.EXIT_FN(
            {"symbol": sym, "micro_tf": tf, "side": mir_sigs[0]["side"], "entry_idx": mir_sigs[0]["sig_idx"],
             "entry_p": mir_sigs[0]["entry_p"], "sl_p": mir_sigs[0]["sl_price"], "risk": mir_sigs[0]["risk"]},
            bars_mir, {}, {tf: bars_mir}, mir_ctx,
        )
        self.assertEqual(ex_o["exit_idx"], ex_m["exit_idx"])
        self.assertAlmostEqual(ex_o["net_2t_r"], ex_m["net_2t_r"], places=4)

    def test_scurve_evo2_v2_v1_gate_causality_mirror_and_tier_b_invariance(self) -> None:
        import ast
        import hashlib
        research_ui = PROJECT_ROOT / "research-ui"
        if str(research_ui) not in sys.path:
            sys.path.insert(0, str(research_ui))
        import data_adapter
        from incubator.strategies import (
            cand_scurve_evo2_full_routed as full_v1_mod,
            cand_scurve_evo2_full_routed_v2 as full_v2_mod,
            cand_scurve_evo2_gold_ait_5m_2d as gold_v1_mod,
            cand_scurve_evo2_gold_ait_5m_2d_v2 as gold_v2_mod,
        )
        from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2
        from quant_lib.exits.scurve_tier_routed_exit import v1 as stre
        from quant_lib.regimes.kline_primitives import two_bar_k as tbk
        from quant_lib.strategies import (
            scurve_evo2_full_routed_5m_1d_v1 as strat_full_v1,
            scurve_evo2_full_routed_5m_1d_v2 as strat_full_v2,
            scurve_evo2_gold_ait_5m_2d_v1 as strat_gold_v1,
            scurve_evo2_gold_ait_5m_2d_v2 as strat_gold_v2,
        )
        from signal_detector import normalize_completed_bars

        frozen_shas = {
            Path(evo2.__file__).resolve(): "9ce5cabe2cfb",
            Path(stre.__file__).resolve(): "08d62ae63ccb",
            Path(tbk.__file__).resolve(): "9b218bded52a",
            Path(strat_full_v1.__file__).resolve(): "8ee37272c799",
            Path(strat_gold_v1.__file__).resolve(): "6a6def6a84a3",
            Path(full_v1_mod.__file__).resolve(): "9f82f15a0e4d",
            Path(gold_v1_mod.__file__).resolve(): "2742e31ae307",
        }
        for fpath, exp_sha in frozen_shas.items():
            got_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()[:12]
            self.assertEqual(got_sha, exp_sha, f"Frozen file modified: {fpath}")

        for v2_path in (Path(strat_full_v2.__file__).resolve(), Path(strat_gold_v2.__file__).resolve()):
            tree = ast.parse(v2_path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module and "big_ma" in node.module:
                    self.fail(f"Forbidden big_ma import in {v2_path.name}: {node.module}")
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if "big_ma" in alias.name:
                            self.fail(f"Forbidden big_ma import in {v2_path.name}: {alias.name}")

        picked = None
        for sym in ("KQ.i@SHFE.rb", "KQ.i@DCE.p", "KQ.i@CZCE.SH", "KQ.i@DCE.jm"):
            bars_by_tf_raw: dict[str, list[dict]] = {}
            for tf_k in strat_full_v2.ALL_LOAD_TFS:
                raw = data_adapter.bars(
                    PROJECT_ROOT, sym, tf_k, limit=1800, contract_id=f"tianqin:{sym}", copy_result=False
                ).get("bars") or []
                norm = normalize_completed_bars(raw, max_bars=1800)
                if norm:
                    bars_by_tf_raw[tf_k] = norm
            for tf_c in ("15m", "30m", "60m"):
                c_bars = bars_by_tf_raw.get(tf_c) or []
                if len(c_bars) < 400:
                    continue
                ctx = full_v2_mod.REGIME_FN(sym, tf_c, c_bars, bars_by_tf_raw)
                if ctx.get("vetoed_keys"):
                    sigs = full_v2_mod.ENTRY_FN(sym, tf_c, c_bars, bars_by_tf_raw)
                    b_sigs = [s for s in sigs if int(s["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV]
                    if b_sigs:
                        picked = (sym, tf_c, c_bars, bars_by_tf_raw, ctx, sigs, b_sigs)
                        break
            if picked is not None:
                break

        self.assertIsNotNone(picked, "Expected at least one symbol/tf with V1_Gold_HTF_OppTB2MA veto")
        sym, tf_c, c_bars, bars_by_tf_raw, ctx_full, sigs_full, b_sigs_full = picked
        self.assertGreater(len(ctx_full["vetoed_keys"]), 0)
        for sb in b_sigs_full:
            self.assertTrue(full_v2_mod.REGIME_GATE_FN(sb, ctx_full), "Tier_B must never be vetoed by V1")

        # Verify causal truncation zero-diff on REGIME_GATE_FN decisions
        cut_idx = len(c_bars) - 150
        cut_tc = strat_full_v2._strict_close_ts_bar_ext(c_bars[cut_idx - 1], tf_c)
        c_bars_pref = c_bars[:cut_idx]
        pref_by_tf = {
            tf_k: [
                b for b in b_list
                if strat_full_v2._strict_close_ts_bar_ext(b, tf_k) <= cut_tc
            ]
            for tf_k, b_list in bars_by_tf_raw.items()
        }
        pref_by_tf[tf_c] = c_bars_pref
        ctx_pref = full_v2_mod.REGIME_FN(sym, tf_c, c_bars_pref, pref_by_tf)
        sigs_pref = full_v2_mod.ENTRY_FN(sym, tf_c, c_bars_pref, pref_by_tf)
        full_prefix_decisions = [
            (int(s["sig_idx"]), int(s["side"]), bool(full_v2_mod.REGIME_GATE_FN(s, ctx_full)))
            for s in sigs_full
            if int(s["sig_idx"]) < cut_idx
        ]
        pref_decisions = [
            (int(s["sig_idx"]), int(s["side"]), bool(full_v2_mod.REGIME_GATE_FN(s, ctx_pref)))
            for s in sigs_pref
        ]
        self.assertEqual(full_prefix_decisions, pref_decisions)

        # Verify K=1e9 affine mirror invariance on V1 gate & EXIT_FN
        k_big = 1_000_000_000.0
        mir_by_tf = {
            tf_k: [
                {
                    **b,
                    "open": k_big - float(b["open"]),
                    "high": k_big - float(b["low"]),
                    "low": k_big - float(b["high"]),
                    "close": k_big - float(b["close"]),
                }
                for b in b_list
            ]
            for tf_k, b_list in bars_by_tf_raw.items()
        }
        c_bars_mir = mir_by_tf[tf_c]
        ctx_mir = full_v2_mod.REGIME_FN(sym, tf_c, c_bars_mir, mir_by_tf)
        sigs_mir = full_v2_mod.ENTRY_FN(sym, tf_c, c_bars_mir, mir_by_tf)
        orig_dec = [
            (int(s["sig_idx"]), int(s["side"]), int(s["evo_tier"]), bool(full_v2_mod.REGIME_GATE_FN(s, ctx_full)))
            for s in sigs_full
        ]
        mir_dec = [
            (int(s["sig_idx"]), -int(s["side"]), int(s["evo_tier"]), bool(full_v2_mod.REGIME_GATE_FN(s, ctx_mir)))
            for s in sigs_mir
        ]
        self.assertEqual(orig_dec, mir_dec)

        kept_orig = [s for s in sigs_full if full_v2_mod.REGIME_GATE_FN(s, ctx_full)]
        kept_mir = [s for s in sigs_mir if full_v2_mod.REGIME_GATE_FN(s, ctx_mir)]
        self.assertGreater(len(kept_orig), 0)
        ex_o = full_v2_mod.EXIT_FN(
            {"symbol": sym, "micro_tf": tf_c, "side": kept_orig[0]["side"], "entry_idx": kept_orig[0]["sig_idx"],
             "entry_p": kept_orig[0]["entry_p"], "sl_p": kept_orig[0]["sl_price"], "risk": kept_orig[0]["risk"]},
            c_bars, {}, bars_by_tf_raw, ctx_full,
        )
        ex_m = full_v2_mod.EXIT_FN(
            {"symbol": sym, "micro_tf": tf_c, "side": kept_mir[0]["side"], "entry_idx": kept_mir[0]["sig_idx"],
             "entry_p": kept_mir[0]["entry_p"], "sl_p": kept_mir[0]["sl_price"], "risk": kept_mir[0]["risk"]},
            c_bars_mir, {}, mir_by_tf, ctx_mir,
        )
        self.assertEqual(ex_o["exit_idx"], ex_m["exit_idx"])
        self.assertAlmostEqual(ex_o["net_2t_r"], ex_m["net_2t_r"], places=4)

        # Verify runner integration: Gold v2 count <= Gold v1 count and notes clearly tagged
        strats = {s["strategy_id"]: s for s in inc_runner.discover_strategies()}
        bars_cache = {(sym, tf_k): b_list for tf_k, b_list in bars_by_tf_raw.items()}
        strict_cache = {
            (sym, tf_k): [strat_full_v2._strict_close_ts_bar_ext(b, tf_k) for b in b_list]
            for tf_k, b_list in bars_by_tf_raw.items()
        }
        prep_cache = {}
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            _, recs_g1 = inc_runner._evaluate_strategy(
                {**strats["cand_scurve_evo2_gold_ait_5m_2d"], "timeframes": (tf_c,)},
                [{"symbol": sym, "name": sym}],
                bars_cache, prep_cache, strict_cache, lookback_bars=1200,
                prior_file=tpath / "g1.json",
            )
            _, recs_g2 = inc_runner._evaluate_strategy(
                {**strats["cand_scurve_evo2_gold_ait_5m_2d_v2"], "timeframes": (tf_c,)},
                [{"symbol": sym, "name": sym}],
                bars_cache, prep_cache, strict_cache, lookback_bars=1200,
                prior_file=tpath / "g2.json",
            )
            _, recs_f2 = inc_runner._evaluate_strategy(
                {**strats["cand_scurve_evo2_full_routed_v2"], "timeframes": (tf_c,)},
                [{"symbol": sym, "name": sym}],
                bars_cache, prep_cache, strict_cache, lookback_bars=1200,
                prior_file=tpath / "f2.json",
            )
            self.assertLessEqual(len(recs_g2), len(recs_g1))
            self.assertTrue(all("V1门控" in r["note"] for r in recs_g2))
            self.assertTrue(all("副B" not in r["note"] for r in recs_g2))
            self.assertGreater(len(recs_f2), 0)
            self.assertTrue(any("副B" in r["note"] for r in recs_f2))
            _ = gold_v2_mod

    def test_cascade_v2_fs3_dual_plugins_causality_mirror_and_stripped_tr_routing(self) -> None:
        import ast
        import hashlib
        research_ui = PROJECT_ROOT / "research-ui"
        if str(research_ui) not in sys.path:
            sys.path.insert(0, str(research_ui))
        import data_adapter
        from incubator.strategies import (
            cand_cascade_v2_fs3_core_15m_1d as fs3_core_mod,
            cand_cascade_v2_p3_fs3_swing_60m_1d as p3_sw_mod,
        )
        from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v2 import (
            simulate_orbit_rail_exit_v2_causal,
        )
        from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (
            CSV2_3_EARLY_T1_ORBIT_LEAD,
        )
        from quant_lib.strategies import (
            cascade_v2_fs3_core_15m_1d_v1 as strat_fs3_core,
            cascade_v2_p3_fs3_swing_60m_1d_v1 as strat_p3_sw,
            midtrend_cascade_v2_stage_spec_v1 as strat_fs_base,
        )
        from signal_detector import normalize_completed_bars

        self.assertEqual(
            hashlib.sha256(Path(strat_fs_base.__file__).resolve().read_bytes()).hexdigest()[:12],
            "9f7804a1f3e6",
        )
        for p_check in (Path(strat_fs3_core.__file__).resolve(), Path(strat_p3_sw.__file__).resolve()):
            tree = ast.parse(p_check.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn("big_ma", node.module)
                    self.assertNotIn("datetime", node.module)
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn("big_ma", alias.name)
                        self.assertNotIn("datetime", alias.name)

        sym, tf = "KQ.i@GFEX.lc", "60m"
        raw = data_adapter.bars(
            PROJECT_ROOT, sym, tf, limit=1800, contract_id=f"tianqin:{sym}", copy_result=False
        ).get("bars") or []
        bars = normalize_completed_bars(raw, max_bars=1800)
        self.assertGreater(len(bars), 400)

        ctx_c = fs3_core_mod.REGIME_FN(sym, tf, bars, {tf: bars})
        sigs_c = [
            s for s in fs3_core_mod.ENTRY_FN(sym, tf, bars, {tf: bars})
            if fs3_core_mod.REGIME_GATE_FN(s, ctx_c)
        ]
        ctx_p = p3_sw_mod.REGIME_FN(sym, tf, bars, {tf: bars})
        sigs_p = [
            s for s in p3_sw_mod.ENTRY_FN(sym, tf, bars, {tf: bars})
            if p3_sw_mod.REGIME_GATE_FN(s, ctx_p)
        ]
        self.assertGreater(len(sigs_c), 0)
        self.assertGreater(len(sigs_p), 0)

        # P3_FS3 on 60m must equal FS3_Core on 60m minus Early_T1
        keys_c_non_t1 = {
            (int(s["sig_idx"]), int(s["side"]))
            for s in sigs_c
            if int(s["casc_state"]) != CSV2_3_EARLY_T1_ORBIT_LEAD
        }
        keys_p = {(int(s["sig_idx"]), int(s["side"])) for s in sigs_p}
        self.assertEqual(keys_p, keys_c_non_t1)

        # Stripped `tr` parity + live tail `still_open` check
        s0 = sigs_c[0]
        j0, sd0 = int(s0["sig_idx"]), int(s0["side"])
        stripped_tr = {
            "symbol": sym,
            "sym": sym,
            "micro_tf": tf,
            "side": sd0,
            "entry_idx": j0,
            "entry_p": float(s0["entry_p"]),
            "sl_p": float(s0["sl_price"]),
            "risk": float(s0["risk"]),
        }
        got_ex = fs3_core_mod.EXIT_FN(stripped_tr, bars, {}, {tf: bars}, ctx_c)
        exp_pol = (
            "ORX1_Wait3R_SD2_Ref"
            if int(s0["casc_state"]) == CSV2_3_EARLY_T1_ORBIT_LEAD
            else "ORX6_OrbitHold_PuffV1_Baton"
        )
        ref_ex = simulate_orbit_rail_exit_v2_causal(
            ctx_c["ox2_ctx"],
            j0,
            len(bars) - 1,
            sd0,
            float(s0["sl_price"]),
            float(s0["risk"]),
            ctx_c["cost_info"],
            ctx_c["times_c"],
            policy=exp_pol,
            scale_f=int(s0["scale_f"]),
            scale_m=int(s0["scale_m"]),
        )
        self.assertEqual(got_ex["exit_idx"], ref_ex["exit_idx"])
        self.assertAlmostEqual(got_ex["net_2t_r"], ref_ex["net_2t_r"], places=4)

        tail_bars = bars[: j0 + 1]
        tail_ctx = fs3_core_mod.REGIME_FN(sym, tf, tail_bars, {tf: tail_bars})
        got_tail = fs3_core_mod.EXIT_FN(stripped_tr, tail_bars, {}, {tf: tail_bars}, tail_ctx)
        self.assertTrue(got_tail["still_open"])
        self.assertEqual(got_tail["status"], "OPEN")
        self.assertEqual(got_tail["exit_reason"], "open_live_tail")

        # Causal truncation & K=1e9 mirror invariance
        cut_i = len(bars) - 120
        bars_cut = bars[:cut_i]
        ctx_cut = fs3_core_mod.REGIME_FN(sym, tf, bars_cut, {tf: bars_cut})
        sigs_cut = [
            (int(s["sig_idx"]), int(s["side"]), round(float(s["sl_price"]), 4))
            for s in fs3_core_mod.ENTRY_FN(sym, tf, bars_cut, {tf: bars_cut})
            if fs3_core_mod.REGIME_GATE_FN(s, ctx_cut)
        ]
        sigs_pref = [
            (int(s["sig_idx"]), int(s["side"]), round(float(s["sl_price"]), 4))
            for s in sigs_c
            if int(s["sig_idx"]) < cut_i
        ]
        self.assertEqual(sigs_cut, sigs_pref)

        k_big = 1_000_000_000.0
        bars_mir = [
            {
                **b,
                "open": k_big - float(b["open"]),
                "high": k_big - float(b["low"]),
                "low": k_big - float(b["high"]),
                "close": k_big - float(b["close"]),
            }
            for b in bars
        ]
        ctx_m = fs3_core_mod.REGIME_FN(sym, tf, bars_mir, {tf: bars_mir})
        sigs_m = [
            s for s in fs3_core_mod.ENTRY_FN(sym, tf, bars_mir, {tf: bars_mir})
            if fs3_core_mod.REGIME_GATE_FN(s, ctx_m)
        ]
        self.assertEqual(
            [(int(s["sig_idx"]), int(s["side"]), int(s["casc_state"])) for s in sigs_c],
            [(int(s["sig_idx"]), -int(s["side"]), int(s["casc_state"])) for s in sigs_m],
        )


if __name__ == "__main__":
    unittest.main()
