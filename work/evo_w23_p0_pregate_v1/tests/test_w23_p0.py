"""Comprehensive pure-stdlib offline unit tests for LC5-EVO-D1.2.1 W23-P0 (Python 3.9+)."""

from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path

_PKG_ROOT = Path(__file__).resolve().parent.parent
if str(_PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(_PKG_ROOT))

from src.anchors import (
    build_future_tampered_series,
    generate_order_reversal_ohlc_pair,
    generate_pool_synthetic_anchors,
)
from src.binding import M_PREREGISTERED, PRICE_SCALE, SURVIVING_POOLS
from src.cal_wiring import build_cal_rev1_wiring_contract, derive_cal_seed, verify_wilson_boundaries
from src.canonical import (
    CanonicalError,
    assert_canonical_json_bytes,
    canonical_bytes,
    canonical_dumps,
    canonical_loads,
    canonical_sha256,
    format_canonical_float,
)
from src.checks import run_builtin_synthetic_self_checks
from src.exact_math import (
    additive_mirror_ohlc_int,
    exact_ceil_quantile_order_stat,
    make_causal_prefix_slice,
    quantile_summary,
    scale_ohlc_series_exact,
    std_normal_ppf,
)
from src.features_p0 import (
    M0_ALL_FEATURES,
    M0_BASE_FEATURES,
    M1_ALL_FEATURES,
    M1_ORDERED_EXTRA_FEATURES,
    M1_UNORDERED_ALL_FEATURES,
    M1_UNORDERED_EXTRA_FEATURES,
    RAW_CAUSAL_FEATURE_NAMES,
    build_feature_registry,
    fit_v1_fold_standardizer,
)
from src.five_axis import (
    compute_window_summaries_from_states,
    extract_causal_event_record,
    fit_fold_distance_model,
    score_distance_against_fold_model,
)
from src.guard import SandboxAuditGuard
from src.prereg_slots import build_preregistered_m_block, compute_se_max_row


class TestW23P0Core(unittest.TestCase):
    def test_canonical_float_and_strict_json(self) -> None:
        self.assertEqual(format_canonical_float(-0.0), "0.000000000000")
        self.assertEqual(format_canonical_float(-1e-16), "0.000000000000")
        self.assertEqual(format_canonical_float(0.01), "0.010000000000")
        with self.assertRaises(CanonicalError):
            canonical_loads('{"a":1,"a":2}')
        with self.assertRaises(CanonicalError):
            canonical_loads('{"x":NaN}')
        raw = canonical_bytes({"k": 1.25, "b": True, "n": 3})
        parsed = assert_canonical_json_bytes(raw, context="test")
        self.assertEqual(parsed["n"], 3)
        self.assertIs(parsed["b"], True)
        with self.assertRaises(CanonicalError):
            assert_canonical_json_bytes(b'{"b":true,"k":1.25,"n":3}\n', context="non_canon")

    def test_offline_guard_repo_is_none_and_sentinels(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w23p0_ut_") as td:
            root = Path(td).resolve()
            (root / "tmp").mkdir()
            g = SandboxAuditGuard(sandbox_root=root, local=False, block_private_in_sandbox=True)
            self.assertIsNone(g.repo)
            with g.activate(stage="ut"):
                res = g.run_sentinel_probes()
                self.assertTrue(res["all_passed"])
                self.assertTrue(res["repo_is_none"])
                self.assertEqual(res["probes_passed"], res["probes_total"])
                self.assertEqual(g.snapshot_audit()["unexpected_denial_count"], 0)

    def test_physical_causal_slice_and_future_tamper_invariance(self) -> None:
        o = [1000.0 + 0.2 * i for i in range(120)]
        c = [round(o[i] + (0.3 if i % 2 == 0 else -0.1), 2) for i in range(120)]
        h = [round(max(o[i], c[i]) + 2.0, 2) for i in range(120)]
        lo = [round(min(o[i], c[i]) - 2.0, 2) for i in range(120)]
        oi, hi, li, ci, _ = scale_ohlc_series_exact(o, h, lo, c, price_scale=PRICE_SCALE)
        t0 = 119
        pref = make_causal_prefix_slice(oi, hi, li, ci, None, t0)
        self.assertEqual(pref.n, t0 + 1)
        ref = extract_causal_event_record(pref, side=1, pool_name="arc_observe")
        ref_sha = canonical_sha256(ref)
        for variant in ("limit_up_rally", "limit_down_crash", "halving_whipsaw"):
            fo, fh, fl, fc = build_future_tampered_series(oi, hi, li, ci, t0, variant)
            self.assertEqual(len(fc), t0 + 1 + 36)
            rec_v = extract_causal_event_record(
                make_causal_prefix_slice(fo, fh, fl, fc, None, t0),
                side=1,
                pool_name="arc_observe",
            )
            self.assertEqual(canonical_sha256(rec_v), ref_sha)

    def test_synthetic_anchors_mirror_and_decoy_separation(self) -> None:
        for pool in SURVIVING_POOLS:
            protos, decoys = generate_pool_synthetic_anchors(pool)
            self.assertEqual(len(protos), 24)
            self.assertEqual(len(decoys), 24)
            for p in protos:
                self.assertTrue(p["protocol_invariant_ok"])
            for grp in (protos, decoys):
                for idx in range(0, len(grp), 2):
                    rl, rs = grp[idx], grp[idx + 1]
                    self.assertEqual(rl["side"], 1)
                    self.assertEqual(rs["side"], -1)
                    for fk in RAW_CAUSAL_FEATURE_NAMES:
                        self.assertAlmostEqual(rl["features"][fk], rs["features"][fk], places=12)

    def test_order_reversal_counterexample_and_permutation_invariance(self) -> None:
        rec_a, rec_b = generate_order_reversal_ohlc_pair()
        for k in M0_BASE_FEATURES:
            self.assertEqual(rec_a["features"][k], rec_b["features"][k], msg=f"M0 diff on {k}")
        for k in M1_UNORDERED_EXTRA_FEATURES:
            self.assertAlmostEqual(rec_a["features"][k], rec_b["features"][k], places=12, msg=f"M1_unordered diff on {k}")
        m1_l1 = math.fsum(abs(rec_a["features"][k] - rec_b["features"][k]) for k in M1_ORDERED_EXTRA_FEATURES)
        self.assertGreater(m1_l1, 0.5)
        self.assertEqual(rec_a["axis4_pair_labels"]["pair_touch_fm_vs_fast_turn"], "A_BEFORE_B")
        self.assertEqual(rec_b["axis4_pair_labels"]["pair_touch_fm_vs_fast_turn"], "B_BEFORE_A")

    def test_val_outlier_does_not_leak_into_train_fit(self) -> None:
        protos, _ = generate_pool_synthetic_anchors("arc_observe")
        dmod1 = fit_fold_distance_model(protos, protos)
        dmod2 = fit_fold_distance_model(protos, protos)
        outlier = [{**protos[0], "features": {k: 1e7 for k in RAW_CAUSAL_FEATURE_NAMES}}]
        _ = score_distance_against_fold_model(protos[:3], dmod1)
        _ = score_distance_against_fold_model(outlier, dmod2)
        self.assertEqual(dmod1["tau_95"], dmod2["tau_95"])
        self.assertEqual(dmod1["medians"], dmod2["medians"])
        self.assertEqual(dmod1["iqrs"], dmod2["iqrs"])

    def test_preregistered_m15_slots_and_se_max(self) -> None:
        pm = build_preregistered_m_block()
        self.assertEqual(pm["status"], "LOCKED_PREREGISTERED")
        self.assertEqual(pm["m_preregistered"], M_PREREGISTERED)
        self.assertEqual(pm["m_preregistered"], 15)
        self.assertEqual(pm["parent_slots_count"], 10)
        self.assertEqual(pm["d12_incremental_slots_count"], 5)
        self.assertEqual(len(pm["slot_manifest"]), 15)
        self.assertEqual(pm["active_w23_p0_slot_ids"], ["W_SLOT_06", "W_SLOT_07"])
        r15 = compute_se_max_row(15)
        z_a = std_normal_ppf(1.0 - 0.05 / 15.0)
        z_p = std_normal_ppf(0.80)
        self.assertAlmostEqual(r15["se_max"], 0.010 / (z_a + z_p), places=12)

    def test_cal_rev1_wiring_and_feature_registry(self) -> None:
        cal = build_cal_rev1_wiring_contract()
        self.assertEqual(cal["environment_count"], 11)
        self.assertFalse(cal["real_data_used"])
        self.assertEqual(cal["science_tickets_consumed"], 0)
        self.assertTrue(cal["wilson_boundary_audit"]["all_passed"])
        self.assertTrue(cal["synthetic_seed_disjointness_audit"]["seed_disjoint_all_passed"])
        # Confirm derive_cal_seed determinism and stage separation
        s1 = derive_cal_seed("W23_ARC_G1", "N0", "W23_ARC_G1_20261220", "search", 0, 0)
        s2 = derive_cal_seed("W23_ARC_G1", "N0", "W23_ARC_G1_20261220", "formal", 0, 0)
        self.assertNotEqual(s1, s2)
        reg = build_feature_registry()
        self.assertEqual(len(reg), len(M1_ALL_FEATURES))
        self.assertEqual(len(M0_ALL_FEATURES), 13)
        self.assertEqual(len(M1_UNORDERED_ALL_FEATURES), 44)
        self.assertEqual(len(M1_ALL_FEATURES), 71)

    def test_builtin_synthetic_self_checks_pass(self) -> None:
        res = run_builtin_synthetic_self_checks()
        self.assertTrue(res["all_passed"], msg=str(res))

    def test_outcome_regex_scanner_blocks_injected_metrics(self) -> None:
        from src.checks import _scan_forbidden_measured_recursive

        for bad in (
            {"delta_auc": 0.025},
            {"p_value": 0.001},
            {"holm_pval": 0.01},
            {"brier_score": 0.21},
            {"win_rate": 0.55},
            {"real_mae": 0.8},
            {"y_label": 1},
            {"sharpe_ratio": 1.2},
            {"observed_power": 0.85},
        ):
            errs = []
            _scan_forbidden_measured_recursive(bad, "probe", errs)
            self.assertTrue(any(e["code"] == "FORBIDDEN_MEASURED_OUTCOME" for e in errs), msg=f"missed {bad}")

        clean_errs = []
        _scan_forbidden_measured_recursive(
            {"real_auc": "NOT_MEASURED", "real_p_value": "NOT_MEASURED", "g1_parameters": {"power": 0.80, "delta": 0.01}},
            "clean",
            clean_errs,
        )
        self.assertEqual(clean_errs, [])


if __name__ == "__main__":
    unittest.main()
