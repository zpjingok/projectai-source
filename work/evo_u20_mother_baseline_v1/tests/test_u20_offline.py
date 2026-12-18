"""Pure Python 3.9.6 standard-library offline unit test suite for `LC5-EVO-D1.2 / CP-3 / 3A (U20)`.

Runs cleanly in ANY isolated empty `/tmp` extraction directory under:
  `/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v`
with ZERO third-party dependencies and ZERO repo access.
"""
from __future__ import annotations

import math
from pathlib import Path
import sys
import tempfile
import unittest

SANDBOX_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = SANDBOX_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2 import data as core_v2_data  # noqa: E402
from core_v2.features import check_minimal_3param_5ma  # noqa: E402
from core_v2.guards import (  # noqa: E402
    ColumnGuardError,
    CutoffViolationError,
    LockedDomainViolationError,
    WhitelistViolationError,
    audit_directory_ast,
    validate_columns_dual_lock,
    validate_cutoff_shanghai,
    validate_input_path,
    validate_symbol_d10,
)
from u20_core import (  # noqa: E402
    EXACT_01C_ACTUALS,
    FP_AMBIGUOUS_SAME_BAR,
    FP_CLEAN_ADVANCE,
    FP_EARLY_BREAKDOWN,
    FP_RIGHT_CENSORED,
    FP_UNRESOLVED_DRIFT,
    TERM_DOWN,
    TERM_FLAT,
    TERM_UP,
    WILSON_Z_95,
    compute_pure_u20_features_at_bar,
    compute_pure_world_close_h32_targets,
    evaluate_fp_gate_2000,
    evaluate_power_gate_2000,
    weighted_icc_oneway_pure,
    weighted_roc_auc_pure,
    wilson_ci_95,
)


class TestU20OfflineContracts(unittest.TestCase):
    def test_01_adv_cp2_gem_01_shallow_repo_root_safe(self) -> None:
        # Must never raise IndexError even if placed in shallow /tmp/<1dir>/src/core_v2/
        self.assertTrue(isinstance(core_v2_data.REPO_ROOT, Path))
        self.assertTrue(isinstance(core_v2_data.SANDBOX_DIR, Path))

    def test_02_adv_rt_ev02_02_intermediate_symlink_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            outside = Path(td) / "outside"
            root.mkdir()
            outside.mkdir()
            secret = outside / "secret.parquet"
            secret.write_text("secret", encoding="utf-8")
            # Create intermediate symlink inside repo pointing outside
            link_dir = root / "market-data"
            link_dir.symlink_to(outside, target_is_directory=True)
            with self.assertRaises(LockedDomainViolationError):
                validate_input_path("market-data/secret.parquet", ["market-data/secret.parquet"], root)

    def test_03_adv_rt_ev02_04_no_1e6_deadzone(self) -> None:
        # Strict inequality 1.2 < dist_m20 <= 1.75 (no 1.200001 dead-zone!)
        n = 50
        M = {p: [100.0] * n for p in (3, 5, 10, 20, 35)}
        for k in range(n):
            M[35][k] = 80.0
            M[20][k] = 95.0 + 0.1 * k
            M[10][k] = 105.0
            M[5][k] = 105.0 + 0.05 * k
            M[3][k] = 105.0 + 0.1 * k
        # Exact IEEE-754 integers: M[20][49] = 100.0, A = 10.0 -> (112.0 - 100.0) / 10.0 == 1.2 exactly!
        M[20][49] = 100.0
        M[20][46] = 99.0
        M[3][47] = M[10][47] - 0.1
        O = [100.0] * n
        A = [10.0] * n
        C = [110.0] * n
        # C[49] = 112.000005 -> dist_m20 = 1.2000005 (inside old 1e-6 dead-zone) -> MUST pass!
        C[49] = 112.000005
        self.assertTrue(check_minimal_3param_5ma(M, C, O, A, 49, side=1, strict_deep_fan=True))
        # Exact boundary (112.0 - 100.0) / 10.0 == 1.2 -> MUST be False!
        C[49] = 112.0
        self.assertFalse(check_minimal_3param_5ma(M, C, O, A, 49, side=1, strict_deep_fan=True))

    def test_04_four_hard_locks_reject_violations(self) -> None:
        with self.assertRaises(LockedDomainViolationError):
            validate_symbol_d10("CFFEX.IM")
        with self.assertRaises(WhitelistViolationError):
            validate_symbol_d10("SHFE.au")
        with self.assertRaises(CutoffViolationError):
            validate_cutoff_shanghai(1704067200)
        with self.assertRaises(CutoffViolationError):
            validate_cutoff_shanghai(None)
        with self.assertRaises(ColumnGuardError):
            validate_columns_dual_lock(["datetime", "open", "high", "low", "close", "volume"])
        with self.assertRaises(ColumnGuardError):
            validate_columns_dual_lock(
                ["datetime", "open", "high", "low", "close"],
                schema_columns=["datetime", "open", "high", "low", "close", "fp_strict_world_close"],
            )

    def test_05_ast_zero_network_and_zero_legacy_imports(self) -> None:
        res = audit_directory_ast(SRC_DIR, rel_base=SANDBOX_DIR)
        self.assertTrue(res["passed"], msg=str(res["violations"]))
        self.assertEqual(res["violation_count"], 0)

    def test_06_exact_wilson_95_gates_n2000_boundaries(self) -> None:
        # Exact RC2.1 §4.3 boundaries: FP 0..126 PASS, 127..173 HOLD, >=174 FAIL
        self.assertEqual(evaluate_fp_gate_2000(126, 2000)["verdict"], "PASS")
        self.assertEqual(evaluate_fp_gate_2000(127, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_fp_gate_2000(173, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_fp_gate_2000(174, 2000)["verdict"], "FAIL")
        self.assertLessEqual(wilson_ci_95(126, 2000, WILSON_Z_95)["high"], 0.075)
        self.assertGreater(wilson_ci_95(127, 2000, WILSON_Z_95)["high"], 0.075)

        # Exact Power boundaries: >=1636 PASS, 1565..1635 HOLD, <=1564 FAIL
        self.assertEqual(evaluate_power_gate_2000(1636, 2000)["verdict"], "PASS")
        self.assertEqual(evaluate_power_gate_2000(1635, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1565, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1564, 2000)["verdict"], "FAIL")
        self.assertGreaterEqual(wilson_ci_95(1636, 2000, WILSON_Z_95)["low"], 0.80)
        self.assertLess(wilson_ci_95(1635, 2000, WILSON_Z_95)["low"], 0.80)

    def test_07_prefix_invariance_and_mirror_symmetry_and_no_fake_zero(self) -> None:
        # Build deterministic synthetic 100-bar OHLC series (no ATR240 yet -> tests explicit missing mask!)
        n = 100
        O, H, L, C, OT = [], [], [], [], []
        px = 1000.0
        for i in range(n):
            o = px + ((i % 5) - 2) * 0.7
            c = o + math.sin(i * 0.37) * 3.5 + 0.25
            h = max(o, c) + 1.8 + (i % 3) * 0.4
            l = min(o, c) - 1.4 - ((i + 1) % 3) * 0.3
            O.append(o)
            H.append(h)
            L.append(l)
            C.append(c)
            OT.append(1500000000 + i * 3600)
            px = c

        idx = 70
        f_orig = compute_pure_u20_features_at_bar(O, H, L, C, OT, idx, "CZCE.OI", side=1)
        # Missing ATR240 must be None (NEVER 0.0!) and mask_missing_atr240 == 1.0
        self.assertIsNone(f_orig["b_log_atr60_atr240"])
        self.assertEqual(f_orig["mask_missing_atr240"], 1.0)

        # Prefix-truncation invariance: corrupt all bars > idx
        O2, H2, L2, C2 = list(O), list(H), list(L), list(C)
        for j in range(idx + 1, n):
            O2[j] *= 5.0
            H2[j] *= 9.0
            L2[j] *= 0.2
            C2[j] *= 4.0
        f_tam = compute_pure_u20_features_at_bar(O2, H2, L2, C2, OT, idx, "CZCE.OI", side=1)
        for k, v in f_orig.items():
            self.assertEqual(v, f_tam[k], msg=f"Prefix tamper leaked into {k}")

        # Exact mirror symmetry: O'=2Ct-O, H'=2Ct-L, L'=2Ct-H, C'=2Ct-C, side'=-1
        ct = C[idx]
        Om = [2.0 * ct - x for x in O]
        Hm = [2.0 * ct - x for x in L]
        Lm = [2.0 * ct - x for x in H]
        Cm = [2.0 * ct - x for x in C]
        f_mir = compute_pure_u20_features_at_bar(Om, Hm, Lm, Cm, OT, idx, "CZCE.OI", side=-1)
        for k, v in f_orig.items():
            if v is None:
                self.assertIsNone(f_mir[k])
            else:
                self.assertAlmostEqual(v, f_mir[k], places=11, msg=f"Mirror mismatch in {k}")

    def test_08_world_close_4state_subbar_tiebreak_and_censoring(self) -> None:
        # idx=0, C_0=100, A=2 -> up_wall=103 (+1.5A), dn_wall=98 (-1.0A)
        n = 40
        O = [100.0] * n
        H = [101.0] * n
        L = [99.0] * n
        C = [100.0] * n
        OT = [1500000000 + i * 3600 for i in range(n)]
        CT = [t + 3600 for t in OT]

        # Case A: Same-60m-bar dual touch at bar 2, resolved CLEAN_ADVANCE by causal 5m sub-bar
        H[2] = 103.5
        L[2] = 97.5
        subs_up_first = {
            2: [
                (OT[2], OT[2] + 300, 100.0, 103.2, 99.8, 102.5),  # hits +1.5A first
                (OT[2] + 300, OT[2] + 600, 102.5, 102.6, 97.5, 98.0),  # hits -1.0A second
            ]
        }
        r_a = compute_pure_world_close_h32_targets(O, H, L, C, OT, CT, subs_up_first, 0, 2.0, side=1)
        self.assertEqual(r_a["y_fp_4state"], FP_CLEAN_ADVANCE)
        self.assertEqual(r_a["resolved_by"], "5m_subbar")

        # Case B: Same-5m-subbar unresolved tie -> AMBIGUOUS_SAME_BAR
        subs_ambig = {2: [(OT[2], OT[2] + 300, 100.0, 103.5, 97.5, 100.0)]}
        r_b = compute_pure_world_close_h32_targets(O, H, L, C, OT, CT, subs_ambig, 0, 2.0, side=1)
        self.assertEqual(r_b["y_fp_4state"], FP_AMBIGUOUS_SAME_BAR)
        self.assertEqual(r_b["y_clean_adv"], 0)
        self.assertEqual(r_b["y_clean_adv_ambig_up"], 1)

        # Case C: Post-bar peeking sub-bar MUST raise ValueError
        subs_bad = {2: [(OT[2], CT[2] + 300, 100.0, 103.5, 99.5, 102.0)]}
        with self.assertRaises(ValueError):
            compute_pure_world_close_h32_targets(O, H, L, C, OT, CT, subs_bad, 0, 2.0, side=1)

        # Case D: Right-censored (< 32 bars remaining) cleanly separated
        r_c = compute_pure_world_close_h32_targets(O, H, L, C, OT, CT, {}, 20, 2.0, side=1)
        self.assertEqual(r_c["y_fp_4state"], FP_RIGHT_CENSORED)
        self.assertFalse(r_c["h32_complete_window"])

    def test_09_weighted_auc_and_icc_exact_math(self) -> None:
        # Perfect separation -> AUC = 1.0; constant scores -> AUC = 0.5
        self.assertAlmostEqual(weighted_roc_auc_pure([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9], [1, 1, 1, 1]), 1.0)
        self.assertAlmostEqual(weighted_roc_auc_pure([0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5], [1, 2, 3, 4]), 0.5)
        # ICC = 1.0 when within-cluster variance is zero and between-cluster variance > 0
        icc = weighted_icc_oneway_pure([1.0, 1.0, 1.0, 5.0, 5.0, 5.0], ["A", "A", "A", "B", "B", "B"])
        self.assertAlmostEqual(icc["icc"], 1.0, places=9)


if __name__ == "__main__":
    unittest.main()
