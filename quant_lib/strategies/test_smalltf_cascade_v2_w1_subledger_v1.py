"""Unit tests for `smalltf_cascade_v2_w1_subledger_v1.py` (`3m~10m` Wave-1 empowered sub-ledger)."""
from __future__ import annotations

import ast
import gzip
import json
from pathlib import Path
import unittest

from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (
    CSV2_0_IDLE_OR_CHOP,
    CSV2_3_EARLY_T1_ORBIT_LEAD,
    CSV2_5_BRIDGE_60120_T25,
    CSV2_6_GRAND_120168_T3,
    CSV2_7_SQUAT_FLOOR_RESUME_CS6,
    scan_ma_cascade_v2_for_side,
)
from quant_lib.strategies import smalltf_cascade_v2_w1_subledger_v1 as strat_sm

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _load_sample_bars(sid: str = "S-0754") -> tuple[str, str, list[dict]]:
    sdir = PROJECT_ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"
    meta = json.loads((sdir / f"{sid}.json").read_text(encoding="utf-8"))
    snap_p = PROJECT_ROOT / meta["snapshot_path"]
    raw = json.loads(snap_p.read_text(encoding="utf-8"))
    if "sha256" in raw and "bars" not in raw:
        gz_p = PROJECT_ROOT / f"strategy-research-v2/_objects/datasets/v1/sha256/{raw['sha256']}.json.gz"
        with gzip.open(gz_p, "rt", encoding="utf-8") as fh:
            raw = json.loads(fh.read())
    cid = meta["contract_id"]
    sym = cid.split(":", 1)[1] if ":" in cid else cid
    return sym, str(meta["timeframe"]), list(raw["bars"])


class TestSmallTFCascadeV2W1SubledgerV1(unittest.TestCase):
    def test_1_ast_no_forbidden_imports_and_2x2_partition_table(self) -> None:
        src = Path(strat_sm.__file__).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn("big_ma", node.module)
                self.assertNotIn("datetime", node.module)
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("big_ma", alias.name)
                    self.assertNotIn("datetime", alias.name)

        self.assertEqual(strat_sm.TIMEFRAMES, ("3m", "5m", "10m"))
        self.assertEqual(strat_sm.select_smalltf_stage_source(CSV2_0_IDLE_OR_CHOP, True), "none")

        # SF1 (`Run 252 FS2` exact ref): unarmed T1 -> fast_s, W1 T1 -> rtg_f2, T2.5 -> rtg_f2
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_3_EARLY_T1_ORBIT_LEAD, False, smalltf_stage_mode="sf1_fs2_w1arm_twobar"
            ),
            "fast_s",
        )
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_3_EARLY_T1_ORBIT_LEAD, True, smalltf_stage_mode="sf1_fs2_w1arm_twobar"
            ),
            "rtg_f2",
        )
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_5_BRIDGE_60120_T25, False, smalltf_stage_mode="sf1_fs2_w1arm_twobar"
            ),
            "rtg_f2",
        )

        # SF2 (Wave-1 Three-Gear): unarmed T1 -> fast_s, W1 T1 -> rtg_f2, T2.5 -> rtg_f1, T3 -> rtg_f2
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_3_EARLY_T1_ORBIT_LEAD, False, smalltf_stage_mode="sf2_w1_three_gear_f1bridge"
            ),
            "fast_s",
        )
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_3_EARLY_T1_ORBIT_LEAD, True, smalltf_stage_mode="sf2_w1_three_gear_f1bridge"
            ),
            "rtg_f2",
        )
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_5_BRIDGE_60120_T25, True, smalltf_stage_mode="sf2_w1_three_gear_f1bridge"
            ),
            "rtg_f1",
        )
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_6_GRAND_120168_T3, False, smalltf_stage_mode="sf2_w1_three_gear_f1bridge"
            ),
            "rtg_f2",
        )

        # SF3 (Pure W1 Gate + F1 Bridge): unarmed T1 -> none, W1 T1 -> rtg_f2, T2.5 -> rtg_f1
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_3_EARLY_T1_ORBIT_LEAD, False, smalltf_stage_mode="sf3_pure_w1gate_f1bridge"
            ),
            "none",
        )
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_3_EARLY_T1_ORBIT_LEAD, True, smalltf_stage_mode="sf3_pure_w1gate_f1bridge"
            ),
            "rtg_f2",
        )
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_5_BRIDGE_60120_T25, False, smalltf_stage_mode="sf3_pure_w1gate_f1bridge"
            ),
            "rtg_f1",
        )

        # SF4 (Pure W1 Gate + All F2): unarmed T1 -> none, T2.5/T3/CS6 -> rtg_f2
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_3_EARLY_T1_ORBIT_LEAD, False, smalltf_stage_mode="sf4_pure_w1gate_all_f2"
            ),
            "none",
        )
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_5_BRIDGE_60120_T25, False, smalltf_stage_mode="sf4_pure_w1gate_all_f2"
            ),
            "rtg_f2",
        )
        self.assertEqual(
            strat_sm.select_smalltf_stage_source(
                CSV2_7_SQUAT_FLOOR_RESUME_CS6, False, smalltf_stage_mode="sf4_pure_w1gate_all_f2"
            ),
            "rtg_f2",
        )

    def test_2_causal_truncation_and_mirror_symmetry_zero_diff(self) -> None:
        sym, _, bars_all = _load_sample_bars("S-0754")
        tf = "5m"
        bars = bars_all[:640]
        rctx = strat_sm.REGIME_FN(sym, tf, bars)
        self.assertTrue(rctx["ready"])

        k_piv = 1_000_000_000.0
        bars_mir = [
            {
                "time": int(b["time"]),
                "open": k_piv - float(b["open"]),
                "high": k_piv - float(b["low"]),
                "low": k_piv - float(b["high"]),
                "close": k_piv - float(b["close"]),
            }
            for b in bars
        ]
        rctx_mir = strat_sm.REGIME_FN(sym, tf, bars_mir)
        self.assertTrue(rctx_mir["ready"])

        d_pos = scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], 1)
        d_neg = scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], -1)
        d_by_sd = {1: d_pos, -1: d_neg}

        for ssm in strat_sm.SMALLTF_STAGE_MODES:
            sigs = [
                s
                for s in strat_sm.ENTRY_FN(sym, tf, bars, regime_ctx=rctx, smalltf_stage_mode=ssm)
                if strat_sm.REGIME_GATE_FN(s, rctx, min_atr_ticks=1.0, exclude_evo2_pm2=False)
            ]
            self.assertGreater(len(sigs), 0, f"Expected gated entries for {ssm}")
            for s in sigs:
                j, sd = int(s["sig_idx"]), int(s["side"])
                st = int(d_by_sd[sd]["cascade_state"][j])
                w1 = bool(d_by_sd[sd]["is_wave1_ded_armed"][j])
                if ssm in ("sf3_pure_w1gate_f1bridge", "sf4_pure_w1gate_all_f2") and st == CSV2_3_EARLY_T1_ORBIT_LEAD:
                    self.assertTrue(w1, "SF3/SF4 must never fire in unarmed Early_T1")
                    self.assertTrue(str(s["trig"]).startswith("rtg_f2:"))

            # Truncation causality at cut = 515
            cut = 515
            bars_cut = bars[:cut]
            rctx_cut = strat_sm.REGIME_FN(sym, tf, bars_cut)
            sigs_cut = [
                (int(s["sig_idx"]), int(s["side"]), round(float(s["stop_price"]), 6), str(s["trig"]))
                for s in strat_sm.ENTRY_FN(sym, tf, bars_cut, regime_ctx=rctx_cut, smalltf_stage_mode=ssm)
                if strat_sm.REGIME_GATE_FN(s, rctx_cut, min_atr_ticks=1.0, exclude_evo2_pm2=False)
            ]
            sigs_pref = [
                (int(s["sig_idx"]), int(s["side"]), round(float(s["stop_price"]), 6), str(s["trig"]))
                for s in sigs
                if int(s["sig_idx"]) < cut
            ]
            self.assertEqual(sigs_cut, sigs_pref, f"Truncation mismatch in {ssm}")

            # Exact mirror symmetry (`K = 1e9`)
            sigs_mir = [
                (int(s["sig_idx"]), -int(s["side"]), round(k_piv - float(s["stop_price"]), 6), str(s["trig"]))
                for s in strat_sm.ENTRY_FN(sym, tf, bars_mir, regime_ctx=rctx_mir, smalltf_stage_mode=ssm)
                if strat_sm.REGIME_GATE_FN(s, rctx_mir, min_atr_ticks=1.0, exclude_evo2_pm2=False)
            ]
            sigs_mir.sort(key=lambda x: (x[0], -x[1]))
            sigs_orig = [
                (int(s["sig_idx"]), int(s["side"]), round(float(s["stop_price"]), 6), str(s["trig"]))
                for s in sigs
            ]
            self.assertEqual(sigs_orig, sigs_mir, f"Mirror symmetry mismatch in {ssm}")

    def test_3_exit_fn_stripped_tr_and_short_tail_safety(self) -> None:
        sym, _, bars_all = _load_sample_bars("S-0754")
        bars = bars_all[:640]
        rctx = strat_sm.REGIME_FN(sym, "5m", bars)
        sigs = [
            s
            for s in strat_sm.ENTRY_FN(sym, "5m", bars, regime_ctx=rctx, smalltf_stage_mode="sf2_w1_three_gear_f1bridge")
            if strat_sm.REGIME_GATE_FN(s, rctx, min_atr_ticks=1.0)
        ]
        self.assertGreater(len(sigs), 0)
        s0 = sigs[0]
        stripped_tr = {
            "entry_idx": int(s0["sig_idx"]),
            "side": int(s0["side"]),
            "entry_price": float(s0["entry_price"]),
            "stop_price": float(s0["stop_price"]),
            "risk": abs(float(s0["entry_price"]) - float(s0["stop_price"])),
        }
        ex_orx6 = strat_sm.EXIT_FN(stripped_tr, bars, {}, regime_ctx=rctx, exit_mode="uniform_orx6")
        self.assertIn(ex_orx6["status"], ("open", "closed"))
        if ex_orx6["status"] == "closed":
            self.assertGreaterEqual(int(ex_orx6["exit_idx"]), int(s0["sig_idx"]))
            self.assertTrue(str(ex_orx6["exit_reason"]).startswith("ORX6_OrbitHold_PuffV1_Baton:"))

        # Short-series (`<190` bars) boundary safety
        short_bars = bars[:80]
        rctx_short = strat_sm.REGIME_FN(sym, "5m", short_bars)
        self.assertFalse(rctx_short["ready"])
        ex_short = strat_sm.EXIT_FN(
            {"entry_idx": 79, "side": 1, "entry_price": 100.0, "stop_price": 99.0, "risk": 1.0},
            short_bars,
            {},
            regime_ctx=rctx_short,
        )
        self.assertEqual(ex_short["status"], "open")


if __name__ == "__main__":
    unittest.main()
