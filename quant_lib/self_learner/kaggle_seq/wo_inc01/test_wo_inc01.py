"""WO-INC-01 Positive Invariants, Control-P1 In-Memory Positive Leak Sandbox, & 5 Anti-Tamper Must-Fail Tests.

CRITICAL REQUIREMENTS:
1. Runs cleanly inside a fresh `git archive HEAD` directory with ZERO .gitignored local assets.
2. Zero skips (skipped=0), zero weakened assertions, zero trusting self-reported "PASS" strings.
3. Control-P1 runs STRICTLY in RAM and NEVER persists leaked features/predictions to disk.
4. Includes all 5 mandatory anti-tamper must-fail negative tests against cloud_recompute_verify_inc01.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from quant_lib.self_learner.kaggle_seq.batch1.adapter_r4 import features89
from quant_lib.self_learner.kaggle_seq.batch15 import isolated_data
from quant_lib.self_learner.kaggle_seq.batch15.w1_grammar import compute_w1_series_base
from quant_lib.self_learner.kaggle_seq.wo_inc01 import (
    PROTOCOL_ID,
    cloud_recompute_verify_inc01,
    extract_features_cpu,
    protocol_inc01,
    readout_and_controls,
    wave_and_leak_guard,
)


def _stage_minimal_clean_copy_inc01(dst_root: Path, src_root: Path) -> None:
    """Copy ONLY tracked files required by cloud_recompute_verify_inc01 into an isolated temp directory."""
    frz_p = src_root / "handoff" / PROTOCOL_ID / "FREEZE_INC01.json"
    frz = json.loads(frz_p.read_text(encoding="utf-8"))

    rel_paths: set[str] = set()
    rel_paths.update(frz["r3_protected_git_tracked"].keys())
    rel_paths.update(frz["readonly_tracked_files_sha256"].keys())
    rel_paths.add("runs/evolution_ledger.jsonl")
    rel_paths.add("runs/kaggle_foundation_r3/PROTECTED_BEFORE.json")
    rel_paths.add("runs/kaggle_batch15_20261214/DECISION_AT_STOP1.json")
    rel_paths.add("runs/kaggle_batch15_r2_20261215/DECISION_AT_STOP1R.json")

    for sub in (f"handoff/{PROTOCOL_ID}", f"runs/{PROTOCOL_ID}"):
        sp = src_root / sub
        if sp.is_dir():
            for f in sp.rglob("*"):
                if f.is_file() and "local_only" not in f.parts and "local_cache" not in f.parts:
                    rel_paths.add(str(f.relative_to(src_root)))

    for rel in sorted(rel_paths):
        s = src_root / rel
        if s.is_symlink():
            d = dst_root / rel
            d.parent.mkdir(parents=True, exist_ok=True)
            if d.exists() or d.is_symlink():
                d.unlink()
            os.symlink(os.readlink(s), d)
        elif s.exists() and s.is_file():
            d = dst_root / rel
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, d)


def _make_synthetic_ohlc(n: int = 750, seed: int = 20261215) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rets = rng.normal(0.0, 1.5, size=n)
    c = 2000.0 + np.cumsum(rets)
    o = np.r_[2000.0, c[:-1]] + rng.normal(0.0, 0.3, size=n)
    hi_ext = np.abs(rng.normal(0.0, 1.2, size=n)) + 0.5
    lo_ext = np.abs(rng.normal(0.0, 1.2, size=n)) + 0.5
    h = np.maximum(o, c) + hi_ext
    l = np.minimum(o, c) - lo_ext
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c})


class TestWoInc01PositiveControlsAndAntiTamper(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parents[4]

    def test_01_cloud_recompute_verify_inc01_full_pass(self):
        """Zero-local-dependency recomputation passes with FAIL=0 on current repo/archive root."""
        res = cloud_recompute_verify_inc01.verify_all_inc01(self.REPO_ROOT, clean_export_mode=True)
        self.assertEqual(res["overall_status"], "PASS", f"Verify failed: {res['fail_items']}")
        self.assertEqual(res["tier_counts"]["FAIL"], 0)
        for k, v in res["recompute_errors"].items():
            self.assertLessEqual(v, 1e-10, f"Recompute err {k}={v} > 1e-10")
        self.assertEqual(res["dual_ledger_integrity"]["status"], "PASS")
        self.assertEqual(res["freeze_integrity_crypto"]["status"], "PASS")

    def test_02_mirror_invariance_x83_t_traj_and_k_phys(self):
        """Flipping OHLC (H<->L, O/C negated around pivot) and side preserves S, T, and K_phys to <=1e-5."""
        df = _make_synthetic_ohlc(750, seed=17)
        piv = 4000.0
        df_m = pd.DataFrame({
            "open": piv - df["open"],
            "high": piv - df["low"],
            "low": piv - df["high"],
            "close": piv - df["close"],
        })
        x89, _ = features89(df)
        x89_m, _ = features89(df_m)
        b_orig = compute_w1_series_base(df["open"].to_numpy(), df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy())
        b_mirr = compute_w1_series_base(df_m["open"].to_numpy(), df_m["high"].to_numpy(), df_m["low"].to_numpy(), df_m["close"].to_numpy())

        for bi in (650, 700, 720):
            s1 = extract_features_cpu.align_x83_by_side(x89[bi, :83], +1)
            s2 = extract_features_cpu.align_x83_by_side(x89_m[bi, :83], -1)
            self.assertLessEqual(float(np.max(np.abs(s1 - s2))), 1e-5)

            t1 = extract_features_cpu.extract_t_trajectory_at_bar(b_orig, bi, +1)
            t2 = extract_features_cpu.extract_t_trajectory_at_bar(b_mirr, bi, -1)
            self.assertLessEqual(float(np.nanmax(np.abs(t1 - t2))), 1e-5)

            k1 = extract_features_cpu.extract_non_ma_candlestick_physics(
                df["open"].to_numpy(), df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy(), b_orig.atr14, bi, +1
            )
            k2 = extract_features_cpu.extract_non_ma_candlestick_physics(
                df_m["open"].to_numpy(), df_m["high"].to_numpy(), df_m["low"].to_numpy(), df_m["close"].to_numpy(), b_mirr.atr14, bi, -1
            )
            self.assertLessEqual(float(np.nanmax(np.abs(k1 - k2))), 1e-5)

    def test_03_future_perturbation_zero_lookahead(self):
        """Perturbing bars strictly after bar_idx changes S, T, and K_phys by exactly 0.0."""
        df = _make_synthetic_ohlc(750, seed=43)
        bi = 680
        df_pert = df.copy()
        df_pert.loc[bi + 1 :, ["open", "high", "low", "close"]] *= 1.5
        df_pert.loc[bi + 1 :, "high"] += 200.0

        x1, _ = features89(df)
        x2, _ = features89(df_pert)
        self.assertEqual(float(np.max(np.abs(x1[bi, :83] - x2[bi, :83]))), 0.0)

        b1 = compute_w1_series_base(df["open"].to_numpy(), df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy())
        b2 = compute_w1_series_base(df_pert["open"].to_numpy(), df_pert["high"].to_numpy(), df_pert["low"].to_numpy(), df_pert["close"].to_numpy())
        t1 = extract_features_cpu.extract_t_trajectory_at_bar(b1, bi, +1)
        t2 = extract_features_cpu.extract_t_trajectory_at_bar(b2, bi, +1)
        self.assertEqual(float(np.nanmax(np.abs(t1 - t2))), 0.0)

        k1 = extract_features_cpu.extract_non_ma_candlestick_physics(df["open"].to_numpy(), df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy(), b1.atr14, bi, +1)
        k2 = extract_features_cpu.extract_non_ma_candlestick_physics(df_pert["open"].to_numpy(), df_pert["high"].to_numpy(), df_pert["low"].to_numpy(), df_pert["close"].to_numpy(), b2.atr14, bi, +1)
        self.assertEqual(float(np.nanmax(np.abs(k1 - k2))), 0.0)

    def test_04_natural_wave_and_triple_purge_invariants(self):
        """Cross-TF wave merging, wave-equal weights, and all 3 triple-purge gates behave exactly."""
        y20 = wave_and_leak_guard.wall_year_ts(2020)
        # Events:
        # 0: clean train (far before 2020)
        # 1: train crossing outcome_end >= 2020 -> purged by Gate 1
        # 2: train sharing natural wave with val event 4 (within 16 bars of 60m) -> purged by Gate 2
        # 3: train within 128-bar embargo of first val window start -> purged by Gate 3
        # 4: val event (60m) right at start of 2020
        # 5: val event (30m) overlapping event 4 -> merged into same natural_wave_id as event 4!
        df = pd.DataFrame([
            {"event_uid": "e0", "symbol": "S1", "timeframe": "60m", "segment_key": "seg1", "bar_idx": 200, "signal_open_ts": y20 - 2000 * 3600, "signal_close_ts": y20 - 1999 * 3600, "win_start_ts": y20 - 2127 * 3600, "outcome_end_ts": y20 - 1960 * 3600},
            {"event_uid": "e1", "symbol": "S1", "timeframe": "60m", "segment_key": "seg1", "bar_idx": 500, "signal_open_ts": y20 - 10 * 3600, "signal_close_ts": y20 - 9 * 3600, "win_start_ts": y20 - 137 * 3600, "outcome_end_ts": y20 + 5 * 3600},
            {"event_uid": "e2", "symbol": "S1", "timeframe": "30m", "segment_key": "seg2", "bar_idx": 500, "signal_open_ts": y20 - 5 * 3600, "signal_close_ts": y20 - 4 * 3600, "win_start_ts": y20 - 68 * 3600, "outcome_end_ts": y20 - 1 * 3600},
            {"event_uid": "e3", "symbol": "S1", "timeframe": "60m", "segment_key": "seg1", "bar_idx": 800, "signal_open_ts": y20 - 200 * 3600, "signal_close_ts": y20 - 199 * 3600, "win_start_ts": y20 - 327 * 3600, "outcome_end_ts": y20 - 160 * 3600},
            {"event_uid": "e4", "symbol": "S1", "timeframe": "60m", "segment_key": "seg1", "bar_idx": 1000, "signal_open_ts": y20 + 1 * 3600, "signal_close_ts": y20 + 2 * 3600, "win_start_ts": y20 - 126 * 3600, "outcome_end_ts": y20 + 34 * 3600},
            {"event_uid": "e5", "symbol": "S1", "timeframe": "30m", "segment_key": "seg2", "bar_idx": 1000, "signal_open_ts": y20 + 2 * 3600, "signal_close_ts": y20 + 3 * 3600, "win_start_ts": y20 - 61 * 3600, "outcome_end_ts": y20 + 20 * 3600},
        ])
        df["natural_wave_id"] = wave_and_leak_guard.build_natural_wave_ids(df, cohort_prefix="SYN")
        # e4 (60m) and e5 (30m) overlap -> same natural wave!
        self.assertEqual(df.at[4, "natural_wave_id"], df.at[5, "natural_wave_id"])
        # Equal weights sum to exact number of unique waves
        w = wave_and_leak_guard.compute_wave_equal_weights(df["natural_wave_id"])
        self.assertAlmostEqual(float(w.sum()), float(df["natural_wave_id"].nunique()), places=12)

        tr_m, va_m, aud = wave_and_leak_guard.build_triple_purged_fold_masks(df, 2020, segment_key_col="segment_key")
        self.assertTrue(tr_m[0])
        self.assertFalse(tr_m[1])  # outcome_end >= 2020
        self.assertFalse(tr_m[2])  # shared natural_wave_id with e4/e5
        self.assertFalse(tr_m[3])  # embargo within 128 bars of first_val_win_start_ts (y20 - 126h - 128h = y20 - 254h < y20 - 199h!)
        self.assertTrue(va_m[4] and va_m[5])
        self.assertEqual(aud["n_purged_outcome_end"], 1)
        self.assertEqual(aud["n_purged_shared_wave"], 1)
        self.assertEqual(aud["n_purged_embargo_128b"], 1)

    def test_05_weighted_roc_auc_exact_vs_sklearn(self):
        """weighted_roc_auc_exact matches sklearn roc_auc_score (incl. ties) to <1e-13."""
        rng = np.random.default_rng(20261215)
        y = rng.integers(0, 2, size=500)
        s = np.round(rng.uniform(0, 1, size=500), 2)  # deliberate ties!
        w = rng.uniform(0.1, 3.0, size=500)
        got = readout_and_controls.weighted_roc_auc_exact(y, s, w)
        exp = float(roc_auc_score(y, s, sample_weight=w))
        self.assertLessEqual(abs(got - exp), 1e-13)

    def test_06_control_p1_inmemory_positive_leak_sandbox(self):
        """Control-P1 (in-memory sandbox ONLY, zero disk write): z_leak = y + N(0, 2.5^2) yields dAUC>=+0.025 & lb>+0.015."""
        res = readout_and_controls.run_control_p1_inmemory_sandbox(seed=20261215)
        self.assertFalse(res["persisted_to_disk"])
        self.assertEqual(res["status"], "PASS", f"Control-P1 failed: {res}")
        self.assertGreaterEqual(res["delta_auc"], 0.025)
        self.assertGreater(res["conservative_ci_low"], 0.015)

    def test_07_dynamic_trial_id_allocator_and_prefix_guard(self):
        """Dynamic max(trial_id)+1 never hardcodes 397 and rejects mutated baseline prefix."""
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            gpath = tdp / "global.jsonl"
            lpath = tdp / "local.jsonl"
            gpath.write_text(json.dumps({"trial_id": 615, "source_run": "seed"}) + "\n", encoding="utf-8")
            r1 = protocol_inc01.append_ledger_inc01("T1", "PASS", {"x": 1}, global_ledger_path=gpath, local_ledger_path=lpath, protocol_sha256="abc", verify_baseline_prefix=False)
            r2 = protocol_inc01.append_ledger_inc01("T2", "PASS", {"x": 2}, global_ledger_path=gpath, local_ledger_path=lpath, protocol_sha256="abc", verify_baseline_prefix=False)
            self.assertEqual(r1["trial_id"], 616)
            self.assertEqual(r2["trial_id"], 617)
            ver = protocol_inc01.verify_dual_ledger_integrity_inc01(tdp, global_ledger_path=gpath, local_ledger_path=lpath, expected_protocol_sha256="abc", check_baseline_prefix=False)
            self.assertEqual(ver["status"], "PASS")
            with self.assertRaises(RuntimeError):
                protocol_inc01.append_ledger_inc01("BAD", "PASS", {}, global_ledger_path=gpath, local_ledger_path=lpath, protocol_sha256="abc", verify_baseline_prefix=True)

    def test_08_data_boundary_blocks_2025_and_5_transfer_symbols(self):
        """Data guard rejects 2025/2026 and all 5 transfer symbols prior to any I/O."""
        for sym in ("CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"):
            with self.assertRaises(isolated_data.Batch15DataBoundaryError):
                isolated_data.assert_allowed_symbol(sym, context="test_inc01")
        with self.assertRaises(isolated_data.Batch15DataBoundaryError):
            isolated_data.assert_pre2025_date_str("2025-01-01", context="test_inc01")

    # =========================================================================
    # 5 MANDATORY ANTI-TAMPER MUST-FAIL NEGATIVE TESTS
    # =========================================================================

    def test_neg_01_delete_oof_row(self):
        """Neg 1: Deleting 1 row from inc01_oof_event_decisions.parquet MUST FAIL."""
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_inc01(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "recompute_evidence_inc01" / "inc01_oof_event_decisions.parquet"
            df = pd.read_parquet(p).iloc[:-1].reset_index(drop=True)
            df.to_parquet(p, index=False)
            res = cloud_recompute_verify_inc01.verify_all_inc01(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("OOF_ROW_COUNT_MISMATCH" in x for x in res["fail_items"]))

    def test_neg_02_duplicate_oof_row(self):
        """Neg 2: Duplicating 1 row in inc01_oof_event_decisions.parquet MUST FAIL."""
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_inc01(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "recompute_evidence_inc01" / "inc01_oof_event_decisions.parquet"
            df = pd.read_parquet(p)
            pd.concat([df, df.iloc[[0]]], ignore_index=True).to_parquet(p, index=False)
            res = cloud_recompute_verify_inc01.verify_all_inc01(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("OOF_DUPLICATE_EVENT_UID" in x or "OOF_ROW_COUNT_MISMATCH" in x for x in res["fail_items"]))

    def test_neg_03_tamper_triple_purge_or_label(self):
        """Neg 3: Violating triple purge in proof parquet OR flipping 1 y_primary label MUST FAIL."""
        # Case A: violate outcome_end_ts < fold_val_start_ts in purge proof
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_inc01(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "recompute_evidence_inc01" / "inc01_fold_purge_and_wave_proof.parquet"
            pf = pd.read_parquet(p)
            tr_idx = pf.index[pf["role_train_or_val"] == "train"][0]
            pf.at[tr_idx, "outcome_end_ts"] = int(pf.at[tr_idx, "fold_val_start_ts"])
            pf.to_parquet(p, index=False)
            res = cloud_recompute_verify_inc01.verify_all_inc01(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("OUTCOME_END_LEAK" in x for x in res["fail_items"]))

        # Case B: flip 1 y_primary label in OOF decisions
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_inc01(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "recompute_evidence_inc01" / "inc01_oof_event_decisions.parquet"
            df = pd.read_parquet(p)
            df.at[0, "y_primary"] = 1 - int(df.at[0, "y_primary"])
            df.to_parquet(p, index=False)
            res = cloud_recompute_verify_inc01.verify_all_inc01(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("PURGE_VAL_VS_OOF_MISMATCH" in x or "NESTED_OR_HOLM" in x for x in res["fail_items"]))

    def test_neg_04_tamper_reported_json_metric(self):
        """Neg 4: Perturbing reported TM_minus_T delta by +0.001 in INC01_NESTED_AND_STANDALONE_RESULTS.json MUST FAIL."""
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_inc01(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "INC01_NESTED_AND_STANDALONE_RESULTS.json"
            doc = json.loads(p.read_text(encoding="utf-8"))
            doc["BlockRidgeLR"]["Cohort_D1_MA10_20"]["comparisons"]["TM_minus_T"]["auc_wave_weighted"]["delta"] += 0.001
            p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
            res = cloud_recompute_verify_inc01.verify_all_inc01(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("NESTED_OR_HOLM_RECOMPUTE_ERR" in x for x in res["fail_items"]))

    def test_neg_05_tamper_decision_or_frozen_batch15_r2_file(self):
        """Neg 5: Altering DECISION_WO_INC01.json verdict OR flipping 1 byte of frozen batch15_r2 file MUST FAIL."""
        # Case A: alter verdict string
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_inc01(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "DECISION_WO_INC01.json"
            doc = json.loads(p.read_text(encoding="utf-8"))
            doc["recommended_verdict"] = "FAKE_TAMPERED_VERDICT"
            p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
            res = cloud_recompute_verify_inc01.verify_all_inc01(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("DECISION_TREE_MISMATCH" in x for x in res["fail_items"]))

        # Case B: flip 1 byte in a frozen Work Order A (batch15_r2) file!
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_inc01(tdp, self.REPO_ROOT)
            tp = tdp / "runs" / "kaggle_batch15_r2_20261215" / "DECISION_AT_STOP1R.json"
            os.chmod(tp, 0o644)
            raw = bytearray(tp.read_bytes())
            raw[-2] ^= 0x01
            tp.write_bytes(bytes(raw))
            res = cloud_recompute_verify_inc01.verify_all_inc01(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("FREEZE_INTEGRITY_CRYPTO_FAIL" in x for x in res["fail_items"]))


if __name__ == "__main__":
    unittest.main()
