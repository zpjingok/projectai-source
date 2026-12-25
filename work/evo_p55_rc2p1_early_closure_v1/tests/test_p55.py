"""Pure Python 3.9.6 standard-library unit tests for Container 5B (`V40-V43` + `P55` Early Closure)."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

BUNDLE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BUNDLE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import FORBIDDEN_PATH_TOKENS, SEALED_SANDBOX_PREFIXES, audit_directory_ast, forbidden_token_hit  # noqa: E402
import p55_core as pc  # noqa: E402
from v43_spa_adapter import SurvivorBiasTamperError, evaluate_wrc_spa, run_synthetic_s_domain_suite  # noqa: E402
from verify_p55 import verify_bundle  # noqa: E402


class TestP55EarlyClosure(unittest.TestCase):
    def test_01_adv_cp4_gem_01_host_leak_detector(self) -> None:
        whitelisted_fake = "/Users/alice_fixture/demo.md"
        real_leak = "file://" + "/" + "Users" + "/bob_real/repo/file.md"
        pv_leak = "/private/" + "var/folders/x/y"
        self.assertEqual(pc.scan_text_host_leaks(whitelisted_fake, allow_test_fixture=True), [])
        self.assertTrue(len(pc.scan_text_host_leaks(whitelisted_fake, allow_test_fixture=False)) >= 1)
        self.assertTrue(len(pc.scan_text_host_leaks(real_leak, allow_test_fixture=True)) >= 1)
        self.assertTrue(len(pc.scan_text_host_leaks(pv_leak, allow_test_fixture=True)) >= 1)

    def test_02_adv_cp4_gem_02_sha256_validator(self) -> None:
        good = "a" * 64
        self.assertEqual(pc.assert_sha256_hex(good), good)
        for bad in ("A" * 64, "a" * 63, "g" * 64, "", "not-a-hash"):
            with self.assertRaises(ValueError):
                pc.assert_sha256_hex(bad)

    def test_03_core_v2_cp5_tokens_and_sealed_5a(self) -> None:
        self.assertIn("work/evo_pkg13_", SEALED_SANDBOX_PREFIXES)
        for tok in ("oot_2025", "vault_2026", "2024", "2025", "2026", "test_core_v1.py", "market-data/", ".parquet"):
            self.assertIn(tok, FORBIDDEN_PATH_TOKENS)
        self.assertIsNotNone(forbidden_token_hit("market-data/tq/x.parquet"))
        self.assertIsNotNone(forbidden_token_hit("data/oot_2025/a.json"))
        self.assertTrue(audit_directory_ast(SRC_DIR)["passed"])

    def test_04_v43_s3_survivor_bias_lock_raises(self) -> None:
        with self.assertRaises(SurvivorBiasTamperError):
            evaluate_wrc_spa([[0.1, -0.2, 0.3, 0.4] * 10], expected_trial_count=60, n_boot=200)
        with self.assertRaises(SurvivorBiasTamperError):
            evaluate_wrc_spa([], expected_trial_count=1, n_boot=200)

    def test_05_v43_s4_zero_candidate_and_degenerate_guards(self) -> None:
        r0 = evaluate_wrc_spa([], expected_trial_count=0, n_boot=200)
        self.assertEqual(r0["status"], "NO_CANDIDATE_SHORT_CIRCUIT")
        self.assertFalse(r0["significant_at_0p05"])
        r_const = evaluate_wrc_spa([[0.0] * 64, [0.5] * 64], expected_trial_count=2, n_boot=200)
        self.assertEqual(r_const["status"], "DEGENERATE_STREAM_REJECTED")
        self.assertFalse(r_const["significant_at_0p05"])
        r_nan = evaluate_wrc_spa([[float("nan")] * 64], expected_trial_count=1, n_boot=200)
        self.assertEqual(r_nan["status"], "DEGENERATE_STREAM_REJECTED")

    def test_06_v43_determinism_and_synthetic_suite_match(self) -> None:
        r_a = run_synthetic_s_domain_suite(n_boot=200, seed=20261216)
        r_b = run_synthetic_s_domain_suite(n_boot=200, seed=20261216)
        self.assertEqual(r_a, r_b)
        self.assertTrue(r_a["all_four_benchmarks_passed"])

        # Verify sealed B=1000 audit JSON satisfies all S1..S4 invariants
        sealed = json.loads((BUNDLE_DIR / "evidence/v43_synthetic_audit.json").read_text(encoding="utf-8"))
        self.assertTrue(sealed["all_four_benchmarks_passed"])
        self.assertGreaterEqual(sealed["n_boot"], 1000)
        s1 = sealed["benchmarks"]["S1_DATA_SNOOPING_NULL"]["result"]
        s2 = sealed["benchmarks"]["S2_TRUE_DOMINANT_EDGE"]["result"]
        self.assertGreater(s1["max_naive_t"], 2.5)
        self.assertGreater(s1["p_wrc_unstudentized"], 0.10)
        self.assertGreater(s1["p_spa_c"], 0.10)
        self.assertLess(s2["p_spa_c"], 0.01)
        self.assertLessEqual(s2["p_spa_c"], s2["p_wrc_studentized"])
        self.assertLessEqual(s2["p_spa_c"], s2["p_wrc_unstudentized"])
        self.assertLessEqual(s2["p_spa_l"], s2["p_spa_c"])
        self.assertLessEqual(s2["p_spa_c"], s2["p_spa_u"])

    def test_07_full_bundle_verification_passes_offline(self) -> None:
        is_repo_sandbox = (BUNDLE_DIR / "P55_CLOSURE_REVIEW.zip").is_file()
        res = verify_bundle(BUNDLE_DIR, allow_local_extras=is_repo_sandbox)
        self.assertTrue(res["ok"], msg=json.dumps(res, indent=2))
        self.assertEqual(res["final_closure_verdict"], "NO_CANDIDATE / RESEARCH_ONLY")
        self.assertEqual(res["promoted_winner_count"], 0)
        self.assertEqual(res["ledger_trial_ids"], [435, 436])


if __name__ == "__main__":
    unittest.main()
