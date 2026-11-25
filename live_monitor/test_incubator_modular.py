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
        e3_id = "cand_scurve_v2_t1_5_10_20_e3"
        self.assertIn(e3_id, by_id)
        for sid, s in by_id.items():
            self.assertTrue(callable(s["detect_signals"]))
            if sid == e3_id:
                self.assertTrue(callable(s["regime_fn"]))
                self.assertTrue(callable(s["exit_fn"]))
                self.assertEqual(s["timeframes"], ("5m", "10m", "15m", "30m", "60m", "120m"))
                self.assertEqual(s["exit_scheme"], "StepBE_No48_E3")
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


if __name__ == "__main__":
    unittest.main()
