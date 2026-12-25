"""Batch 1.5r2 Automated Positive + 5 Mandatory Anti-Tamper Must-Fail Negative Unit Tests.

CRITICAL REQUIREMENTS:
1. Runs cleanly inside a fresh `git archive HEAD` directory with ZERO .gitignored local files.
2. Zero skips (skipped=0), zero weakened assertions, zero trusting self-reported "PASS" strings.
3. Includes all 5 mandatory anti-tamper must-fail negative tests against cloud_recompute_verify_r2.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from quant_lib.self_learner.data_guard import InstrumentCostSpec, build_ohlc_series_from_arrays
from quant_lib.self_learner.kaggle_seq.batch15 import isolated_data
from quant_lib.self_learner.kaggle_seq.batch15_r2 import (
    PROTOCOL_ID,
    cloud_recompute_verify_r2,
    common_r2,
    d2_branch0_ablation_r2,
    r3_readonly_audit_adapter,
    w2_phase_b_unseal_v2,
)


def _stage_minimal_clean_copy(dst_root: Path, src_root: Path) -> None:
    """Copy ONLY the tracked files required by cloud_recompute_verify_r2 into an isolated temp copy."""
    frz_p = src_root / "handoff" / PROTOCOL_ID / "FREEZE_R2.json"
    frz = json.loads(frz_p.read_text(encoding="utf-8"))

    # Copy all tracked r3 & readonly tracked files + R2 handoff + R2 runs + global ledger
    rel_paths: set[str] = set()
    rel_paths.update(frz["r3_protected_git_tracked"].keys())
    rel_paths.update(frz["readonly_tracked_files_sha256"].keys())
    rel_paths.add("runs/evolution_ledger.jsonl")
    rel_paths.add("runs/kaggle_foundation_r3/PROTECTED_BEFORE.json")
    rel_paths.add("runs/kaggle_batch15_20261214/D1_FROZEN_GRID.json")
    rel_paths.add("runs/kaggle_batch15_20261214/D2_GEOMETRY.json")
    rel_paths.add("runs/kaggle_batch15_20261214/DECISION_AT_STOP1.json")
    rel_paths.add("runs/kaggle_batch15_20261214/recompute_evidence/d1_oof_predictions.parquet")

    for sub in (f"handoff/{PROTOCOL_ID}", f"runs/{PROTOCOL_ID}"):
        sp = src_root / sub
        if sp.is_dir():
            for f in sp.rglob("*"):
                if f.is_file() and "local_only" not in f.parts:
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


class TestBatch15R2PositiveAndAntiTamper(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parents[4]

    def test_01_cloud_recompute_verify_r2_full_pass(self):
        """Full zero-local-dependency recomputation passes with FAIL=0 on current repo/archive root."""
        res = cloud_recompute_verify_r2.verify_all_r2(self.REPO_ROOT, clean_export_mode=True)
        self.assertEqual(res["overall_status"], "PASS", f"Verify failed: {res['fail_items']}")
        self.assertEqual(res["tier_counts"]["FAIL"], 0)
        self.assertEqual(res["d1_recompute"]["comparisons_recomputed"], 72)
        self.assertLessEqual(res["d1_recompute"]["max_boot72_err"], 1e-10)
        self.assertLessEqual(res["d2_v0_v5_recompute"]["max_win_rate_err"], 1e-10)
        self.assertLessEqual(res["d2_v0_v5_recompute"]["max_3level_ci_err"], 1e-10)
        self.assertLessEqual(res["d2_geometry_recompute"]["max_deterministic_geom_err"], 1e-6)
        self.assertEqual(res["dual_ledger_integrity"]["status"], "PASS")
        self.assertEqual(res["freeze_integrity_crypto"]["status"], "PASS")

    def test_02_v4_symmetric_matcher_invariants(self):
        """V4 one-shot matcher enforces exact 50/50 Q balance per TF, L2<=0.15, |L2_diff|<=0.02, |gap_diff|<=1, 1-to-1 disjoint."""
        rng = np.random.default_rng(20261215)
        cands = []
        vecs = []
        syms = ["S1", "S2", "S3", "S4", "S5"]
        tfs = ["15m", "60m"]
        for i in range(300):
            is_p = (i % 2 == 0)
            cands.append({
                "fi": i % 10,
                "end": 300 + i * 40,
                "symbol": syms[i % 5],
                "timeframe": tfs[(i // 2) % 2],
                "close_ts": 1500000000 + i * 3600,
                "time_block": f"{syms[i % 5]}|blk0",
                "s_ref": 1,
                "is_p_first": is_p,
                "abs_gap": int(4 + (i % 3)),
            })
            vecs.append(np.full(5, 0.5) + rng.normal(0, 0.025, size=5))
        qvecs = np.clip(np.vstack(vecs), 0.01, 0.99)
        trips, st = d2_branch0_ablation_r2.match_symmetric_disjoint_triplets_v4(
            cands, qvecs, l2_limit=0.15, l2_diff_limit=0.02, gap_diff_limit=1, target=80, seed=20261215
        )
        self.assertGreaterEqual(len(trips), 20)
        self.assertTrue(st["exact_50_50_balance_overall"])
        self.assertTrue(st["exact_50_50_balance_per_tf"])
        self.assertTrue(st["strict_disjoint_3x_check"])
        self.assertLessEqual(st["max_l2_qp"], 0.15)
        self.assertLessEqual(st["max_l2_qn"], 0.15)
        self.assertLessEqual(st["max_abs_l2_diff_qp_qn"], 0.02 + 1e-12)
        self.assertLessEqual(st["max_abs_gap_diff_qp"], 1)
        self.assertLessEqual(st["max_abs_gap_diff_qn"], 1)

    def test_03_effective_n_5dim_and_3level_bootstrap(self):
        """5-dim overlap component counter and 3-level cluster bootstrap behave deterministically & conservatively."""
        rows = []
        for i in range(40):
            pk = ("5_10", "10_20", "20_60", "60_120")[i % 4]
            base_ts = 1500000000 + (i // 4) * 30 * 86400
            rows.append({
                "pair": pk,
                "q_win_hash": f"qh_{i}", "p_win_hash": f"ph_{i}", "n_win_hash": f"nh_{i}",
                "q_sym_hash": f"s{i % 5}", "p_sym_hash": f"s{(i + 1) % 5}", "n_sym_hash": f"s{(i + 2) % 5}",
                "timeframe": "60m" if i % 2 == 0 else "15m",
                "q_fi": i % 5, "p_fi": (i + 1) % 5, "n_fi": (i + 2) % 5,
                "q_bar_idx": 300 + (i % 10) * 50,  # <128 apart -> overlapping in W128!
                "p_bar_idx": 1000 + i * 300,
                "n_bar_idx": 5000 + i * 300,
                "q_win_start_ts": base_ts, "q_win_end_ts": base_ts + 7200,
                "p_win_start_ts": base_ts + 100000, "p_win_end_ts": base_ts + 107200,
                "n_win_start_ts": base_ts + 200000, "n_win_end_ts": base_ts + 207200,
                "sym_blk_q": f"sb_{i % 5}_{i // 4}",
                "sym_blk_p": f"sb_{(i + 1) % 5}_{i // 4}",
                "sym_blk_n": f"sb_{(i + 2) % 5}_{i // 4}",
                "cal_blk_max": int((base_ts + 207200) // (30 * 86400)),
            })
        df = pd.DataFrame(rows)
        eff = d2_branch0_ablation_r2.compute_effective_n_5dim(df)
        self.assertEqual(eff["dim1_nominal"]["n_triplets_total"], 40)
        self.assertLess(eff["dim2_within_series_bar_overlap"]["W128_lt_128_bars"]["endpoint_independent_clusters"], 120)
        self.assertEqual(eff["dim5_block_clusters"]["unique_global_30d_calendar_blocks_max_ts"], 10)

        vals = np.array([1.0 if i % 3 != 0 else 0.0 for i in range(40)], dtype=np.float64)
        bs1 = d2_branch0_ablation_r2.bootstrap_macro_3levels(df, vals, draws=500, seed=20261215)
        bs2 = d2_branch0_ablation_r2.bootstrap_macro_3levels(df, vals, draws=500, seed=20261215)
        self.assertEqual(bs1["conservative_ci_low"], bs2["conservative_ci_low"])
        self.assertLessEqual(bs1["conservative_ci_low"], bs1["BS_3WAY_SYM30D"]["ci_low"])
        self.assertLessEqual(bs1["conservative_ci_low"], bs1["BS_GLOBAL_CAL30D"]["ci_low"])

    def test_04_w2b_v2_cross_2024_boundary_and_sha16_guard(self):
        """W2-B v2 marks <=2023 signal crossing 1704067200 in H-bar as cross_2024_boundary & detects 1-value OHLC tamper."""
        spec = InstrumentCostSpec(code="TEST.xx", name="Test", tick=1.0, sector="Test", fee_intraday_ticks=0.5, fee_overnight_ticks=0.5)
        n = 40
        # Bars 0..15 strictly < 1704067200 (2023-12-31); bars 16..39 >= 1704067200 (2024-01-01+)
        c_ts = np.array([1704067200 - (16 - i) * 3600 for i in range(n)], dtype=np.int64)
        o_ts = c_ts - 3600
        o = np.full(n, 100.0)
        h = np.full(n, 102.0)
        l = np.full(n, 98.0)
        c = np.full(n, 100.0)
        h[20] = 130.0  # Peak occurs inside 2024!
        ser = build_ohlc_series_from_arrays("TEST.xx", "60m", o_ts, o, h, l, c, spec, close_ts=c_ts, is_24x7=True, has_price_limits=False)

        # Signal at bar 10 (close_ts < 2024): H=4 ends at bar 14 (<2024 -> clean!), H=8 ends at bar 18 (>=2024 -> cross!)
        res = w2_phase_b_unseal_v2.compute_pure_atr14_2t_net_advance_v2(ser, bar_idx=10, side=1, atr14_signal=5.0, horizons=(4, 8))
        self.assertEqual(res["fill_status"], "FILLED")
        self.assertFalse(res["by_h"][4]["cross_2024_boundary"])
        self.assertTrue(res["by_h"][8]["cross_2024_boundary"])
        self.assertGreaterEqual(res["by_h"][8]["h_end_ts"], isolated_data.CUTOFF_2024_SHANGHAI)

        # OHLC SHA16 tamper detection
        h_orig = w2_phase_b_unseal_v2.recompute_ohlc_w128_sha16(ser, 10)
        c_mod = c.copy()
        c_mod[10] += 1e-6
        ser_mod = build_ohlc_series_from_arrays("TEST.xx", "60m", o_ts, o, h, l, c_mod, spec, close_ts=c_ts, is_24x7=True, has_price_limits=False)
        h_mod = w2_phase_b_unseal_v2.recompute_ohlc_w128_sha16(ser_mod, 10)
        self.assertNotEqual(h_orig, h_mod)

    def test_05_dynamic_trial_id_allocator_and_prefix_guard(self):
        """Dynamic max(trial_id)+1 allocator never hardcodes 387 and detects prefix tamper."""
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            gpath = tdp / "global.jsonl"
            lpath = tdp / "local.jsonl"
            # Seed arbitrary max trial_id = 512 (proving zero hardcoded 387!)
            gpath.write_text(json.dumps({"trial_id": 512, "source_run": "seed"}) + "\n", encoding="utf-8")
            r1 = common_r2.append_ledger_r2("T1", "PASS", {"x": 1}, global_ledger_path=gpath, local_ledger_path=lpath, protocol_sha256="abc", verify_baseline_prefix=False)
            r2 = common_r2.append_ledger_r2("T2", "PASS", {"x": 2}, global_ledger_path=gpath, local_ledger_path=lpath, protocol_sha256="abc", verify_baseline_prefix=False)
            self.assertEqual(r1["trial_id"], 513)
            self.assertEqual(r2["trial_id"], 514)
            ver = common_r2.verify_dual_ledger_integrity_r2(tdp, global_ledger_path=gpath, local_ledger_path=lpath, expected_protocol_sha256="abc", check_baseline_prefix=False)
            self.assertEqual(ver["status"], "PASS")
            self.assertEqual(ver["r2_trial_id_min"], 513)

            # Tamper prefix when verify_baseline_prefix=True -> MUST raise!
            with self.assertRaises(RuntimeError):
                common_r2.append_ledger_r2("BAD", "PASS", {}, global_ledger_path=gpath, local_ledger_path=lpath, protocol_sha256="abc", verify_baseline_prefix=True)

    def test_06_r3_readonly_adapter_separates_pycache_and_catches_non_pyc(self):
        """External r3 adapter ignores runtime __pycache__/*.pyc noise but FAILS on any non-.pyc addition or edit."""
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy(tdp, self.REPO_ROOT)
            # Clean copy passes
            ok_res = r3_readonly_audit_adapter.audit_r3_protected_readonly(tdp, clean_export_mode=True)
            self.assertEqual(ok_res["status"], "PASS")
            # Adding a runtime .pyc in foundation_v2/__pycache__ is separated as noise (still PASS)
            pyc_p = tdp / "quant_lib" / "self_learner" / "kaggle_seq" / "foundation_v2" / "__pycache__" / "fake.cpython-312.pyc"
            pyc_p.parent.mkdir(parents=True, exist_ok=True)
            pyc_p.write_bytes(b"pyc-noise")
            noise_res = r3_readonly_audit_adapter.audit_r3_protected_readonly(tdp, clean_export_mode=True)
            self.assertEqual(noise_res["status"], "PASS")
            self.assertEqual(noise_res["r3_runtime_pycache_noise_count"], 1)
            # Adding a non-.pyc file inside protected foundation_v2 MUST FAIL!
            bad_p = tdp / "quant_lib" / "self_learner" / "kaggle_seq" / "foundation_v2" / "rogue.py"
            bad_p.write_text("# rogue\n", encoding="utf-8")
            fail_res = r3_readonly_audit_adapter.audit_r3_protected_readonly(tdp, clean_export_mode=True)
            self.assertEqual(fail_res["status"], "FAIL")
            self.assertIn("quant_lib/self_learner/kaggle_seq/foundation_v2/rogue.py", fail_res["r3_non_pyc_extra_files"])

    def test_07_w1_pair_scoped_no_order_has_zero_order_or_timing_columns(self):
        """W1_no_order_pair_scoped strictly excludes all Block A timing and Block B order columns."""
        forbidden_prefixes = ("a_turn_conf_", "a_onset_age_", "a_confirm_age_", "a_impulse_", "a_pre_slope_", "b_dtau_", "b_order_sign_", "b_sig_")
        for p, q in ((5, 10), (10, 20), (20, 60), (60, 120)):
            cols_no = d2_branch0_ablation_r2.get_w1_pair_scoped_columns(p, q, include_order_and_timing=False)
            cols_full = d2_branch0_ablation_r2.get_w1_pair_scoped_columns(p, q, include_order_and_timing=True)
            self.assertGreater(len(cols_no), 0)
            self.assertGreater(len(cols_full), len(cols_no))
            for c in cols_no:
                self.assertFalse(c.startswith(forbidden_prefixes), f"Order/timing column leaked into no_order: {c}")

    def test_08_data_boundary_blocks_2025_and_5_transfer_symbols(self):
        """Data lock rejects 2025/2026 and all 5 transfer symbols before file access."""
        for sym in ("CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"):
            with self.assertRaises(isolated_data.Batch15DataBoundaryError):
                isolated_data.assert_allowed_symbol(sym, context="test_r2")
        with self.assertRaises(isolated_data.Batch15DataBoundaryError):
            isolated_data.assert_pre2025_date_str("2025-01-01", context="test_r2")

    # =========================================================================
    # 5 MANDATORY ANTI-TAMPER MUST-FAIL NEGATIVE TESTS (Section C.9)
    # =========================================================================

    def test_neg_01_delete_oof_or_triplet_row(self):
        """Neg 1: Deleting 1 row from d1_oof_predictions OR d2_triplets_v0_v5_proof MUST be caught and FAIL."""
        # Case A: delete 1 row from d1_oof_predictions.parquet
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy(tdp, self.REPO_ROOT)
            p = tdp / "runs" / "kaggle_batch15_20261214" / "recompute_evidence" / "d1_oof_predictions.parquet"
            df = pd.read_parquet(p).iloc[:-1].reset_index(drop=True)
            df.to_parquet(p, index=False)
            res = cloud_recompute_verify_r2.verify_all_r2(tdp, clean_export_mode=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertGreater(res["tier_counts"]["FAIL"], 0)

        # Case B: delete 1 row from d2_triplets_v0_v5_proof.parquet
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "recompute_evidence_r2" / "d2_triplets_v0_v5_proof.parquet"
            df = pd.read_parquet(p).iloc[:-1].reset_index(drop=True)
            df.to_parquet(p, index=False)
            res = cloud_recompute_verify_r2.verify_all_r2(tdp, clean_export_mode=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertGreater(res["tier_counts"]["FAIL"], 0)

    def test_neg_02_duplicate_row(self):
        """Neg 2: Duplicating 1 row in d1_oof_predictions OR d2_triplets_v0_v5_proof MUST be caught and FAIL."""
        # Case A: duplicate 1 row in d1_oof_predictions.parquet
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy(tdp, self.REPO_ROOT)
            p = tdp / "runs" / "kaggle_batch15_20261214" / "recompute_evidence" / "d1_oof_predictions.parquet"
            df = pd.read_parquet(p)
            pd.concat([df, df.iloc[[0]]], ignore_index=True).to_parquet(p, index=False)
            res = cloud_recompute_verify_r2.verify_all_r2(tdp, clean_export_mode=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("D1_OOF_ROW_INTEGRITY" in x for x in res["fail_items"]))

        # Case B: duplicate 1 row in d2_triplets_v0_v5_proof.parquet
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "recompute_evidence_r2" / "d2_triplets_v0_v5_proof.parquet"
            df = pd.read_parquet(p)
            pd.concat([df, df.iloc[[0]]], ignore_index=True).to_parquet(p, index=False)
            res = cloud_recompute_verify_r2.verify_all_r2(tdp, clean_export_mode=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("DUPLICATE" in x or "ROW_COUNT" in x for x in res["fail_items"]))

    def test_neg_03_tamper_fold_purge_or_label(self):
        """Neg 3: Moving 1 train row outcome_end_ts >= fold_val_start_ts OR flipping 1 y_true label MUST FAIL."""
        # Case A: tamper outcome_end_ts in d1_fold_purge_proof.parquet
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "recompute_evidence_r2" / "d1_fold_purge_proof.parquet"
            pf = pd.read_parquet(p)
            tr_idx = pf.index[pf["role_train_or_val"] == "train"][0]
            pf.at[tr_idx, "outcome_end_ts"] = int(pf.at[tr_idx, "fold_val_start_ts"])
            pf.to_parquet(p, index=False)
            res = cloud_recompute_verify_r2.verify_all_r2(tdp, clean_export_mode=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("D1_OUTCOME_END_LEAK" in x for x in res["fail_items"]))

        # Case B: flip 1 label in d1_oof_predictions.parquet
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy(tdp, self.REPO_ROOT)
            p = tdp / "runs" / "kaggle_batch15_20261214" / "recompute_evidence" / "d1_oof_predictions.parquet"
            df = pd.read_parquet(p)
            df.at[0, "label"] = 1 - int(df.at[0, "label"])
            df.to_parquet(p, index=False)
            res = cloud_recompute_verify_r2.verify_all_r2(tdp, clean_export_mode=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("D1_PURGE_VS_OOF_LABEL_MISMATCH" in x or "D1_METRIC" in x for x in res["fail_items"]))

    def test_neg_04_tamper_reported_json_metric(self):
        """Neg 4: Perturbing any reported accuracy in D2_BRANCH0_ABLATION_V0_V5.json by +0.001 MUST FAIL."""
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "D2_BRANCH0_ABLATION_V0_V5.json"
            doc = json.loads(p.read_text(encoding="utf-8"))
            doc["V4_cohort_all_spaces"]["spaces"]["S1_V5_64d_pair_aligned_std"]["win_rate"]["macro_value"] += 0.001
            p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
            res = cloud_recompute_verify_r2.verify_all_r2(tdp, clean_export_mode=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("D2_V0_V5_RECOMPUTE_ERR" in x for x in res["fail_items"]))

    def test_neg_05_tamper_decision_branch_or_frozen_file(self):
        """Neg 5: Altering recommended_branch in DECISION_AT_STOP1R.json OR flipping 1 byte of a protected file MUST FAIL."""
        # Case A: tamper decision branch string
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy(tdp, self.REPO_ROOT)
            p = tdp / "runs" / PROTOCOL_ID / "DECISION_AT_STOP1R.json"
            doc = json.loads(p.read_text(encoding="utf-8"))
            doc["recommended_branch"] = "FAKE_TAMPERED_BRANCH"
            p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
            res = cloud_recompute_verify_r2.verify_all_r2(tdp, clean_export_mode=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("DECISION_TREE_MISMATCH" in x for x in res["fail_items"]))

        # Case B: flip 1 byte in a git-tracked PROTECTED_BEFORE.json file
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            _stage_minimal_clean_copy(tdp, self.REPO_ROOT)
            frz = json.loads((tdp / "handoff" / PROTOCOL_ID / "FREEZE_R2.json").read_text(encoding="utf-8"))
            target_rel = sorted(frz["r3_protected_git_tracked"].keys())[0]
            tp = tdp / target_rel
            os.chmod(tp, 0o644)
            raw = bytearray(tp.read_bytes())
            raw[-1] ^= 0x01
            tp.write_bytes(bytes(raw))
            res = cloud_recompute_verify_r2.verify_all_r2(tdp, clean_export_mode=True)
            self.assertEqual(res["overall_status"], "FAIL")
            self.assertTrue(any("FREEZE_INTEGRITY_CRYPTO_FAIL" in x for x in res["fail_items"]))


if __name__ == "__main__":
    unittest.main()
