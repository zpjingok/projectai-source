"""Unit tests for `midtrend_cascade_v2_stage_spec_v1.py` (`FS1..FS4` × `A1` stage-routed exit)."""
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
from quant_lib.strategies import midtrend_cascade_v2_stage_spec_v1 as strat_fs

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


class TestMidtrendCascadeV2StageSpecV1(unittest.TestCase):
    def test_1_ast_no_forbidden_imports_and_partition_table(self) -> None:
        src = Path(strat_fs.__file__).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn("big_ma", node.module)
                self.assertNotIn("datetime", node.module)
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("big_ma", alias.name)
                    self.assertNotIn("datetime", alias.name)

        self.assertEqual(strat_fs.select_stage_specialized_source(CSV2_0_IDLE_OR_CHOP, True), "none")
        # FS1: T1 -> fast_s, T2.5/T3/CS6 -> rtg_f2 regardless of w1_ded
        self.assertEqual(
            strat_fs.select_stage_specialized_source(
                CSV2_3_EARLY_T1_ORBIT_LEAD, True, stage_spec_mode="fs1_t1_fasts_mid_rtgf2"
            ),
            "fast_s",
        )
        self.assertEqual(
            strat_fs.select_stage_specialized_source(
                CSV2_5_BRIDGE_60120_T25, False, stage_spec_mode="fs1_t1_fasts_mid_rtgf2"
            ),
            "rtg_f2",
        )
        # FS2: T1 with w1_ded -> rtg_f2, T1 without w1_ded -> fast_s
        self.assertEqual(
            strat_fs.select_stage_specialized_source(
                CSV2_3_EARLY_T1_ORBIT_LEAD, False, stage_spec_mode="fs2_t1_w1lock_or_mid_rtgf2"
            ),
            "fast_s",
        )
        self.assertEqual(
            strat_fs.select_stage_specialized_source(
                CSV2_3_EARLY_T1_ORBIT_LEAD, True, stage_spec_mode="fs2_t1_w1lock_or_mid_rtgf2"
            ),
            "rtg_f2",
        )
        # FS3: 3-gear T1 -> fast_s, T2.5 -> rtg_f1, T3/CS6 -> rtg_f2
        self.assertEqual(
            strat_fs.select_stage_specialized_source(
                CSV2_3_EARLY_T1_ORBIT_LEAD, True, stage_spec_mode="fs3_three_gear_fasts_f1_f2"
            ),
            "fast_s",
        )
        self.assertEqual(
            strat_fs.select_stage_specialized_source(
                CSV2_5_BRIDGE_60120_T25, True, stage_spec_mode="fs3_three_gear_fasts_f1_f2"
            ),
            "rtg_f1",
        )
        self.assertEqual(
            strat_fs.select_stage_specialized_source(
                CSV2_6_GRAND_120168_T3, False, stage_spec_mode="fs3_three_gear_fasts_f1_f2"
            ),
            "rtg_f2",
        )
        # FS4: T1/T2.5 -> fast_s, T3/CS6 -> rtg_f2
        self.assertEqual(
            strat_fs.select_stage_specialized_source(
                CSV2_5_BRIDGE_60120_T25, True, stage_spec_mode="fs4_pret3_fasts_t3_rtgf2"
            ),
            "fast_s",
        )
        self.assertEqual(
            strat_fs.select_stage_specialized_source(
                CSV2_7_SQUAT_FLOOR_RESUME_CS6, False, stage_spec_mode="fs4_pret3_fasts_t3_rtgf2"
            ),
            "rtg_f2",
        )

    def test_2_causal_truncation_mirror_and_stage_routing_on_s0754(self) -> None:
        sym, tf, bars_all = _load_sample_bars("S-0754")
        bars = bars_all[:650]
        rctx = strat_fs.REGIME_FN(sym, tf, bars)
        self.assertTrue(rctx["ready"])

        d_by_sd = {
            1: scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], 1),
            -1: scan_ma_cascade_v2_for_side(rctx["casc_v2_ctx"], -1),
        }

        for ssm in strat_fs.STAGE_SPEC_MODES:
            sigs_full = [
                s
                for s in strat_fs.ENTRY_FN(sym, tf, bars, regime_ctx=rctx, stage_spec_mode=ssm)
                if strat_fs.REGIME_GATE_FN(s, rctx, enforce_small_tf_snr=False)
            ]
            self.assertGreater(len(sigs_full), 0, f"Expected gated entries for {ssm}")
            for s in sigs_full:
                j, sd = int(s["sig_idx"]), int(s["side"])
                st = int(d_by_sd[sd]["cascade_state"][j])
                if ssm in ("fs1_t1_fasts_mid_rtgf2", "fs3_three_gear_fasts_f1_f2", "fs4_pret3_fasts_t3_rtgf2"):
                    if st == CSV2_3_EARLY_T1_ORBIT_LEAD:
                        self.assertTrue(str(s["trig"]).startswith("fast_s:"))
                    if st == CSV2_6_GRAND_120168_T3:
                        self.assertTrue(str(s["trig"]).startswith("rtg_f2:"))

            # Truncation causality check at cut = 520
            cut = 520
            bars_cut = bars[:cut]
            rctx_cut = strat_fs.REGIME_FN(sym, tf, bars_cut)
            sigs_cut = [
                (int(s["sig_idx"]), int(s["side"]), round(float(s["stop_price"]), 6), str(s["trig"]))
                for s in strat_fs.ENTRY_FN(sym, tf, bars_cut, regime_ctx=rctx_cut, stage_spec_mode=ssm)
                if strat_fs.REGIME_GATE_FN(s, rctx_cut, enforce_small_tf_snr=False)
            ]
            sigs_pref = [
                (int(s["sig_idx"]), int(s["side"]), round(float(s["stop_price"]), 6), str(s["trig"]))
                for s in sigs_full
                if int(s["sig_idx"]) < cut
            ]
            self.assertEqual(sigs_cut, sigs_pref, f"Causal truncation mismatch in {ssm}")

        # Exact K = 1e9 mirror invariance on FS1 + EXIT_FN smoke check
        k_mir = 1_000_000_000.0
        bars_mir = [
            {
                "time": int(b["time"]),
                "open": k_mir - float(b["open"]),
                "high": k_mir - float(b["low"]),
                "low": k_mir - float(b["high"]),
                "close": k_mir - float(b["close"]),
            }
            for b in bars
        ]
        rctx_m = strat_fs.REGIME_FN(sym, tf, bars_mir)
        s_orig = [
            (int(s["sig_idx"]), int(s["side"]), str(s["trig"]))
            for s in strat_fs.ENTRY_FN(sym, tf, bars, regime_ctx=rctx, stage_spec_mode="fs1_t1_fasts_mid_rtgf2")
            if strat_fs.REGIME_GATE_FN(s, rctx, enforce_small_tf_snr=False)
        ]
        s_mir = [
            (int(s["sig_idx"]), -int(s["side"]), str(s["trig"]))
            for s in strat_fs.ENTRY_FN(sym, tf, bars_mir, regime_ctx=rctx_m, stage_spec_mode="fs1_t1_fasts_mid_rtgf2")
            if strat_fs.REGIME_GATE_FN(s, rctx_m, enforce_small_tf_snr=False)
        ]
        self.assertEqual(s_orig, s_mir)

        sigs_ex = [
            s
            for s in strat_fs.ENTRY_FN(sym, tf, bars, regime_ctx=rctx, stage_spec_mode="fs1_t1_fasts_mid_rtgf2")
            if strat_fs.REGIME_GATE_FN(s, rctx, enforce_small_tf_snr=False) and int(s["sig_idx"]) < len(bars) - 5
        ]
        ex_out = strat_fs.EXIT_FN(sigs_ex[0], bars, {}, regime_ctx=rctx)
        self.assertIn("net_2t_r", ex_out)


if __name__ == "__main__":
    unittest.main()
