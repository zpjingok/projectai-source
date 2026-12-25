"""WO-R2-PARSIMONY-01 Positive Invariants, Zero-Torch/Zero-M3 Guard, Control-P1 Sandbox, & 5 Anti-Tamper Tests.

Python 3.11/3.12 dotted module invocation:
  python -m unittest -v quant_lib.self_learner.kaggle_seq.wo_r2_parsimony.test_wo_r2_parsimony
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from quant_lib.self_learner.kaggle_seq.wo_r2_parsimony import (
    PROTOCOL_ID,
    cloud_recompute_verify_r2p,
    feature_blocks_r2p,
    parsimony_models_r2p,
    protocol_r2p,
)


def _stage_minimal_clean_copy_r2p(dst_root: Path, src_root: Path) -> None:
    frz_p = src_root / "handoff" / PROTOCOL_ID / "FREEZE_R2P.json"
    frz = json.loads(frz_p.read_text(encoding="utf-8"))

    rel_paths: set[str] = set()
    rel_paths.update(frz["r3_protected_git_tracked"].keys())
    rel_paths.update(frz["readonly_tracked_files_sha256"].keys())
    rel_paths.add("runs/evolution_ledger.jsonl")
    rel_paths.add("runs/kaggle_foundation_r3/PROTECTED_BEFORE.json")
    rel_paths.add("runs/kaggle_batch15_20261214/DECISION_AT_STOP1.json")
    rel_paths.add("runs/kaggle_batch15_r2_20261215/DECISION_AT_STOP1R.json")
    rel_paths.add("runs/wo_inc01_20261215/DECISION_WO_INC01.json")

    for sub in (f"handoff/{PROTOCOL_ID}", f"runs/{PROTOCOL_ID}", "quant_lib/self_learner/kaggle_seq/wo_r2_parsimony"):
        sp = src_root / sub
        if sp.is_dir():
            for f in sp.rglob("*"):
                if f.is_file() and "local_only" not in f.parts and "local_cache" not in f.parts and "__pycache__" not in f.parts:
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


class TestWoR2ParsimonyPositiveAndAntiTamper(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parents[4]

    def test_01_cloud_recompute_verify_r2p_full_pass(self):
        """Zero-local-asset clean-export recomputation passes with FAIL=0 and errors <= 1e-10."""
        res = cloud_recompute_verify_r2p.verify_all_r2p(self.REPO_ROOT, clean_export_mode=True)
        self.assertEqual(res["overall_status"], "PASS", f"Verify failed: {res['fail_items']}")
        self.assertEqual(res["tier_counts"]["FAIL"], 0)
        for k, v in res["recompute_errors"].items():
            self.assertLessEqual(v, 1e-10, f"Recompute err {k}={v}")
        self.assertEqual(res["dual_ledger_integrity"]["status"], "PASS")
        self.assertEqual(res["freeze_integrity_crypto"]["status"], "PASS")

    def test_02_zero_torch_and_zero_batch1_m3_isolation(self):
        """Package never imports torch and contains zero code references to Batch 1 M3 weights or .pt files."""
        self.assertNotIn("torch", sys.modules, "torch must NEVER be imported by wo_r2_parsimony!")
        pkg = self.REPO_ROOT / "quant_lib" / "self_learner" / "kaggle_seq" / "wo_r2_parsimony"
        for fp in sorted(pkg.glob("*.py")):
            if fp.name == "test_wo_r2_parsimony.py":
                continue
            txt = fp.read_text(encoding="utf-8")
            self.assertNotRegex(txt, r"^\s*(import|from)\s+torch\b", f"torch import found in {fp.name}")
            self.assertNotRegex(txt, r"pretrained\.pt|init\.pt|load_verified_model", f"M3 weight load in {fp.name}")
            self.assertNotRegex(txt, r'npz\["[IM]_', f"I/M embedding read in {fp.name}")

    def test_03_r_decomposition_purity_and_mirror_contrast(self):
        """R_pure_plus_tf strictly excludes side & clock-hour session_oh, preserving exact mirror invariance."""
        # Build synthetic A2 row (11D: 3 tf + side + log_vol + 4 sess + native_sl + floor)
        row_long = np.array([[1.0, 0.0, 0.0, +1.0, -4.5, 1.0, 0.0, 0.0, 0.0, 1.2, 0.0]], dtype=np.float64)
        row_short = np.array([[1.0, 0.0, 0.0, -1.0, -4.5, 1.0, 0.0, 0.0, 0.0, 1.2, 0.0]], dtype=np.float64)
        d_l = feature_blocks_r2p.decompose_r_matrix(row_long, "Cohort_W2_A2_SB1_MainTF")
        d_s = feature_blocks_r2p.decompose_r_matrix(row_short, "Cohort_W2_A2_SB1_MainTF")
        # Pure subsets MUST be 100% invariant to polarity flip and have zero side/sess columns
        for pk in ("R_pure_plus_tf", "R_pure_no_tf", "R_tf_only", "R_vol_only", "R_geom_only"):
            arr_l, names, is_pure = d_l[pk]
            arr_s, _, _ = d_s[pk]
            self.assertTrue(is_pure)
            self.assertTrue(all("side" not in n and "sess_" not in n for n in names))
            self.assertEqual(float(np.max(np.abs(arr_l - arr_s))), 0.0)
        # Non-pure R_full explicitly breaks mirror invariance via side!
        self.assertFalse(d_l["R_full"][2])
        self.assertGreater(float(np.max(np.abs(d_l["R_full"][0] - d_s["R_full"][0]))), 1.0)

    def test_04_t_compact_14d_mirror_and_exact_formulas(self):
        """T_compact_14D computes exact 16-bar mean & 8-vs-8 acceleration and is deterministic."""
        T = np.zeros((2, 336), dtype=np.float64)
        # MA0: prev8 = 1.0, last8 = 3.0 -> mean16 = 2.0, accel = +2.0
        T[0, 16:24] = 1.0
        T[0, 24:32] = 3.0
        out = feature_blocks_r2p.compute_t_compact_14d(T)
        self.assertEqual(out.shape, (2, 14))
        self.assertAlmostEqual(float(out[0, 0]), 2.0, places=12)
        self.assertAlmostEqual(float(out[0, 7]), 2.0, places=12)

    def test_05_weighted_roc_auc_exact_vs_sklearn(self):
        rng = np.random.default_rng(20261215)
        y = rng.integers(0, 2, size=500)
        s = np.round(rng.uniform(0, 1, size=500), 2)
        w = rng.uniform(0.1, 3.0, size=500)
        got = parsimony_models_r2p.weighted_roc_auc_exact(y, s, w)
        exp = float(roc_auc_score(y, s, sample_weight=w))
        self.assertLessEqual(abs(got - exp), 1e-13)

    def test_06_control_p1_inmemory_positive_leak_sandbox(self):
        """Control-P1 strictly in-memory (persisted_to_disk=False): dAUC >= +0.025 & cons CI LB > +0.015."""
        res = parsimony_models_r2p.run_control_p1_inmemory_sandbox_r2p(seed=20261215)
        self.assertFalse(res["persisted_to_disk"])
        self.assertEqual(res["status"], "PASS", f"Control-P1 failed: {res}")
        self.assertGreaterEqual(res["delta_auc"], 0.025)
        self.assertGreater(res["conservative_ci_low"], 0.015)

    def test_07_dynamic_trial_id_allocator_and_312_prefix_guard(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            gpath = tdp / "global.jsonl"
            lpath = tdp / "local.jsonl"
            gpath.write_text(json.dumps({"trial_id": 700, "source_run": "seed"}) + "\n", encoding="utf-8")
            r1 = protocol_r2p.append_ledger_r2p("T1", "PASS", {"x": 1}, global_ledger_path=gpath, local_ledger_path=lpath, protocol_sha256="abc", verify_baseline_prefix=False)
            r2 = protocol_r2p.append_ledger_r2p("T2", "PASS", {"x": 2}, global_ledger_path=gpath, local_ledger_path=lpath, protocol_sha256="abc", verify_baseline_prefix=False)
            self.assertEqual(r1["trial_id"], 701)
            self.assertEqual(r2["trial_id"], 702)
            ver = protocol_r2p.verify_dual_ledger_integrity_r2p(tdp, global_ledger_path=gpath, local_ledger_path=lpath, expected_protocol_sha256="abc", check_baseline_prefix=False)
            self.assertEqual(ver["status"], "PASS")
            with self.assertRaises(RuntimeError):
                protocol_r2p.append_ledger_r2p("BAD", "PASS", {}, global_ledger_path=gpath, local_ledger_path=lpath, protocol_sha256="abc", verify_baseline_prefix=True)

    def test_08_triple_purge_observed_true_categorical_safe(self):
        """assert_triple_purge_invariants_r2p uses observed=True so sparse Categorical (cohort, fold) never creates phantom empty groups."""
        y21 = parsimony_models_r2p.wall_year_ts(2021)
        df = pd.DataFrame([
            {"cohort": "B2", "fold": np.int32(2021), "role_train_or_val": "train", "event_uid_hash": "a", "symbol_hash": "s1", "timeframe": "30m", "natural_wave_id_hash": "w1", "signal_close_ts": y21 - 500 * 1800, "win_start_ts": y21 - 627 * 1800, "outcome_end_ts": y21 - 460 * 1800, "e1_exit_ts": y21 - 450 * 1800, "fold_val_start_ts": y21, "y_primary": np.int32(1)},
            {"cohort": "B2", "fold": np.int32(2021), "role_train_or_val": "val", "event_uid_hash": "b", "symbol_hash": "s1", "timeframe": "30m", "natural_wave_id_hash": "w2", "signal_close_ts": y21 + 10 * 1800, "win_start_ts": y21 - 117 * 1800, "outcome_end_ts": y21 + 42 * 1800, "e1_exit_ts": y21 + 30 * 1800, "fold_val_start_ts": y21, "y_primary": np.int32(0)},
            {"cohort": "A2", "fold": np.int32(2020), "role_train_or_val": "train", "event_uid_hash": "c", "symbol_hash": "s1", "timeframe": "30m", "natural_wave_id_hash": "w3", "signal_close_ts": parsimony_models_r2p.wall_year_ts(2020) - 500 * 1800, "win_start_ts": parsimony_models_r2p.wall_year_ts(2020) - 627 * 1800, "outcome_end_ts": parsimony_models_r2p.wall_year_ts(2020) - 460 * 1800, "e1_exit_ts": -1, "fold_val_start_ts": parsimony_models_r2p.wall_year_ts(2020), "y_primary": np.int32(1)},
            {"cohort": "A2", "fold": np.int32(2020), "role_train_or_val": "val", "event_uid_hash": "d", "symbol_hash": "s1", "timeframe": "30m", "natural_wave_id_hash": "w4", "signal_close_ts": parsimony_models_r2p.wall_year_ts(2020) + 10 * 1800, "win_start_ts": parsimony_models_r2p.wall_year_ts(2020) - 117 * 1800, "outcome_end_ts": parsimony_models_r2p.wall_year_ts(2020) + 42 * 1800, "e1_exit_ts": -1, "fold_val_start_ts": parsimony_models_r2p.wall_year_ts(2020), "y_primary": np.int32(0)},
        ])
        df["cohort"] = df["cohort"].astype("category")
        df["timeframe"] = df["timeframe"].astype("category")
        errs = parsimony_models_r2p.assert_triple_purge_invariants_r2p(df)
        self.assertEqual(errs, [])

    # =========================================================================
    # 5 MANDATORY ANTI-TAMPER MUST-FAIL NEGATIVE TESTS
    # =========================================================================

    def test_neg_01_delete_oof_row(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_r2p(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "recompute_evidence_r2p" / "r2p_oof_predictions.parquet"
            pd.read_parquet(p).iloc[:-1].reset_index(drop=True).to_parquet(p, index=False)
            res = cloud_recompute_verify_r2p.verify_all_r2p(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("OOF_ROW_COUNT_MISMATCH" in x for x in res["fail_items"]))

    def test_neg_02_duplicate_oof_row(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_r2p(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "recompute_evidence_r2p" / "r2p_oof_predictions.parquet"
            df = pd.read_parquet(p)
            pd.concat([df, df.iloc[[0]]], ignore_index=True).to_parquet(p, index=False)
            res = cloud_recompute_verify_r2p.verify_all_r2p(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("OOF_DUPLICATE_EVENT_UID" in x or "OOF_ROW_COUNT_MISMATCH" in x for x in res["fail_items"]))

    def test_neg_03_tamper_triple_purge_or_label(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_r2p(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "recompute_evidence_r2p" / "r2p_fold_purge_proof.parquet"
            pf = pd.read_parquet(p)
            tr_i = pf.index[pf["role_train_or_val"] == "train"][0]
            pf.at[tr_i, "outcome_end_ts"] = int(pf.at[tr_i, "fold_val_start_ts"])
            pf.to_parquet(p, index=False)
            res = cloud_recompute_verify_r2p.verify_all_r2p(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("OUTCOME_END_LEAK" in x for x in res["fail_items"]))

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_r2p(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "recompute_evidence_r2p" / "r2p_oof_predictions.parquet"
            df = pd.read_parquet(p)
            df.at[0, "y_primary"] = 1 - int(df.at[0, "y_primary"])
            df.to_parquet(p, index=False)
            res = cloud_recompute_verify_r2p.verify_all_r2p(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("PURGE_VAL_VS_OOF_MISMATCH" in x for x in res["fail_items"]))

    def test_neg_04_tamper_reported_dilution_metric(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_r2p(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "R2P_DILUTION_GOVERNANCE_RESULTS.json"
            doc = json.loads(p.read_text(encoding="utf-8"))
            doc["cohorts"]["Cohort_W2_A2_SB1_MainTF"]["vs_SingleC_T624"]["TwoStage_Offset_Rpure_T624"]["auc_wave_weighted"]["delta"] += 0.001
            p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
            res = cloud_recompute_verify_r2p.verify_all_r2p(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("DILUTION_METRIC_RECOMPUTE_ERR" in x or "METRIC_RECOMPUTE_ERR" in x for x in res["fail_items"]))

    def test_neg_05_tamper_decision_or_frozen_wo_inc01_file(self):
        # Case A: alter DECISION_WO_R2_PARSIMONY.json verdict
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_r2p(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "DECISION_WO_R2_PARSIMONY.json"
            doc = json.loads(p.read_text(encoding="utf-8"))
            doc["recommended_verdict"] = "FAKE_PROMOTED_FILTER"
            p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
            res = cloud_recompute_verify_r2p.verify_all_r2p(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("DECISION_TREE_MISMATCH" in x for x in res["fail_items"]))

        # Case B: flip 1 byte of frozen upstream WO-INC-01 DECISION_WO_INC01.json!
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy_r2p(tdp, self.REPO_ROOT)
            tp = tdp / "runs" / "wo_inc01_20261215" / "DECISION_WO_INC01.json"
            os.chmod(tp, 0o644)
            raw = bytearray(tp.read_bytes())
            raw[-2] ^= 0x01
            tp.write_bytes(bytes(raw))
            res = cloud_recompute_verify_r2p.verify_all_r2p(tdp, clean_export_mode=True, fail_fast=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("FREEZE_INTEGRITY_CRYPTO_FAIL" in x for x in res["fail_items"]))


if __name__ == "__main__":
    unittest.main()
