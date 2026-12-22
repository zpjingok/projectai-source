"""Pure-stdlib unit tests for D13-L2-CAL30-02-CLOSEOUT V1.0 (zero third-party imports)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

CARD_ROOT = Path(__file__).resolve().parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.bounds import (
    compute_frechet_boole_family_fwer_bounds,
    compute_frechet_coverage_bounds,
    compute_support_decomposition,
)
from src.bundle import scan_public_bytes
from src.canonical import canonical_dumps, canonical_sha256
from src.guard import CloseoutReadOnlyGuard, SandboxGuardError, scan_python_tree_for_forbidden_imports
from src.wilson import binomial_tail_ge, evaluate_v2_scheme_slot, wilson_ci_95, wilson_ci_95_rounded


class TestCloseoutPureStdlib(unittest.TestCase):
    def test_01_wilson_exact_anchors(self) -> None:
        self.assertEqual(wilson_ci_95_rounded(1458, 2000, 8), [0.70909506, 0.74802693])
        self.assertEqual(wilson_ci_95_rounded(1376, 1458, 8), [0.93072484, 0.95446007])
        self.assertEqual(wilson_ci_95_rounded(1417, 1458, 8), [0.96207447, 0.97920407])
        self.assertEqual(wilson_ci_95_rounded(3269, 4000, 8), [0.80497115, 0.82892008])
        self.assertEqual(wilson_ci_95_rounded(110, 2000, 8), [0.04583479, 0.06587138])

    def test_02_binomial_tail_exact(self) -> None:
        self.assertAlmostEqual(binomial_tail_ge(0, 10, 0.5), 1.0, places=12)
        self.assertAlmostEqual(binomial_tail_ge(11, 10, 0.5), 0.0, places=12)
        self.assertAlmostEqual(binomial_tail_ge(1, 3, 0.5), 0.875, places=12)
        p_fc = 3269.0 / 4000.0
        pr1 = binomial_tail_ge(1636, 2000, p_fc)
        self.assertAlmostEqual(pr1 * pr1, 0.2298, places=3)
        p_fcd = 4096.0 / 5000.0
        pr2 = binomial_tail_ge(1636, 2000, p_fcd)
        self.assertAlmostEqual(pr2 * pr2, 0.3241, places=3)

    def test_03_support_decomposition_br020_p06_identity(self) -> None:
        d = compute_support_decomposition(
            n=2000,
            k_s=1458,
            k_s1_nom_in_s=1439,
            k_s2_nom_in_s=1449,
            k_s1_full=1376,
            k_s2_full=1417,
            k_s1_pass_without_g0=1861,
            k_s2_pass_without_g0=1914,
        )
        self.assertEqual(d["support_probability"], 0.729)
        self.assertAlmostEqual(d["slot1"]["conditional_inference_power"], 1376 / 1458.0, places=8)
        self.assertAlmostEqual(d["slot2"]["conditional_inference_power"], 1417 / 1458.0, places=8)
        self.assertLessEqual(d["slot1"]["multiplicative_identity_abs_err"], 1e-12)
        self.assertLessEqual(d["slot2"]["multiplicative_identity_abs_err"], 1e-12)

    def test_04_support_decomposition_rejects_invalid_numerator(self) -> None:
        with self.assertRaises(ValueError):
            compute_support_decomposition(
                n=2000,
                k_s=1458,
                k_s1_nom_in_s=1439,
                k_s2_nom_in_s=1449,
                k_s1_full=1861,  # impossible: > k_s
                k_s2_full=1417,
                k_s1_pass_without_g0=1861,
                k_s2_pass_without_g0=1914,
            )

    def test_05_frechet_boole_family_fwer_bounds(self) -> None:
        # Exact reconstruction when Ks == N
        fb_exact = compute_frechet_boole_family_fwer_bounds(n=2000, k_s=2000, k_fam_marginal=22, k_s1_nom_in_s=16, k_s2_nom_in_s=9)
        self.assertTrue(fb_exact["exact_reconstructed"])
        self.assertEqual(fb_exact["lower_count"], 22)
        self.assertEqual(fb_exact["upper_count"], 22)
        self.assertEqual(fb_exact["status"], "EXACT_RECONSTRUCTED_AND_PASS")

        # Non-trivial Fréchet-Boole interval under G0 < 2000 (BR020:N13 example)
        fb_br20 = compute_frechet_boole_family_fwer_bounds(n=2000, k_s=1508, k_fam_marginal=16, k_s1_nom_in_s=10, k_s2_nom_in_s=8)
        self.assertEqual(fb_br20["lower_count"], 10)
        self.assertEqual(fb_br20["upper_count"], 16)
        self.assertEqual(fb_br20["status"], "PROVABLY_PASS_FROM_EXISTING_BOUNDS")

    def test_06_frechet_coverage_bounds_pass_and_inconclusive(self) -> None:
        c_pass = compute_frechet_coverage_bounds(n=2000, k_s=1531, cond_cov_counts_4arm=[1950, 1960, 1940, 1955])
        self.assertEqual(c_pass["worst_arm_lower_count"], 1471)
        self.assertEqual(c_pass["status"], "PROVABLY_PASS_FROM_EXISTING_BOUNDS")

        c_inc = compute_frechet_coverage_bounds(n=2000, k_s=1458, cond_cov_counts_4arm=[1920, 1930, 1917, 1925])
        self.assertEqual(c_inc["worst_arm_lower_count"], 1375)
        self.assertEqual(c_inc["status"], "BOUNDS_INCONCLUSIVE_NEEDS_PER_REP_IF_CONDITIONAL_CONTRACT_ADOPTED")

    def test_07_canonical_float_formatting(self) -> None:
        self.assertEqual(canonical_dumps({"a": -0.0, "b": 0.35}), '{"a":0.000000000000,"b":0.350000000000}')
        self.assertEqual(len(canonical_sha256({"k": 1})), 64)

    def test_08_public_byte_scanner_blocks_host_paths_and_secrets(self) -> None:
        scan_public_bytes(b'{"ok":true}\n', "evidence/summary.json")
        fake_host = b"/" + b"Users" + b"/alice/synthetic_path"
        fake_cred = b"api" + b"_key=abcdef123456"
        with self.assertRaises(ValueError):
            scan_public_bytes(fake_host, "REPORT.md")
        with self.assertRaises(ValueError):
            scan_public_bytes(fake_cred, "REPORT.md")
        with self.assertRaises(ValueError):
            scan_public_bytes(b"abc", "private_local/leak.parquet")

    def test_09_pure_stdlib_ast_audit_clean(self) -> None:
        res = scan_python_tree_for_forbidden_imports(CARD_ROOT)
        self.assertTrue(res["pure_stdlib_verified"], res)
        self.assertEqual(res["ast_violations"], [])
        self.assertEqual(res["runtime_loaded_third_party_modules"], [])

    def test_10_guard_blocks_prohibited_paths(self) -> None:
        with tempfile.TemporaryDirectory(prefix="closeout_guard_ut_") as td:
            fake_repo = Path(td)
            fake_card = fake_repo / "work/evo_d13_l2_cal30_closeout_v1"
            fake_card.mkdir(parents=True)
            guard = CloseoutReadOnlyGuard(fake_repo, fake_card, allow_tempdir_writes=False)
            guard.install()
            try:
                sent = guard.verify_sentinels()
                self.assertTrue(sent["all_sentinels_blocked"], sent)
            finally:
                guard.deactivate()

    def test_11_v2_evaluator_confirm_p01_hold_and_n05b_pass(self) -> None:
        m_p01 = {
            "n_replicates": 2000,
            "cond_coverage_counts_4arm": [1906, 1926, 1920, 1917],
            "cond_coverage_min_arm_count": 1906,
            "slot1_nominal_reject_count": 1625,
            "slot2_nominal_reject_count": 1720,
        }
        ev = evaluate_v2_scheme_slot("P01", m_p01)
        self.assertEqual(ev["env_verdict"], "HOLD")
        self.assertEqual(ev["power_verdict"], "HOLD")

        m_n05b = {
            "n_replicates": 2000,
            "family_nominal_reject_count": 110,
            "family_full_g1_promote_count": 97,
            "cond_coverage_counts_4arm": [1887, 1901, 1899, 1900],
            "cond_coverage_min_arm_count": 1887,
            "bias_stats": {
                "s1_X": {"mean": 0.0001, "median": 0.0001},
                "s2_X": {"mean": -0.0001, "median": -0.0001},
            },
        }
        ev_n = evaluate_v2_scheme_slot("N05B", m_n05b)
        self.assertEqual(ev_n["env_verdict"], "PASS")


if __name__ == "__main__":
    unittest.main()
