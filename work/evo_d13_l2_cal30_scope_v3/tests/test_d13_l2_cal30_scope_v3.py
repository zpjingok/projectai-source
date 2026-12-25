"""Pure Python 3.9+ stdlib deterministic unit tests for D13-L2-CAL30-03-SCOPE V1.0."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

_CARD_ROOT = Path(__file__).resolve().parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.bundle import scan_public_bytes
from src.constants import (
    CONFIRMATION_CELL_IDS,
    CONFIRMATION_CELL_MAP,
    P01_MIN_COVER_6000_COUNT,
    P01_MIN_NOMINAL_COUNT,
    P01_N_REPS,
    SEED_NAMESPACE,
    build_all_contracts,
    build_scope_dict,
    compute_protocol_hash,
)
from src.guard import V3SandboxError, V3SandboxGuard
from src.seed_lock import V3FormalLockStore, V3SeedTracker, derive_v3_seed_u64
from src.wilson import (
    evaluate_drift_envelope,
    judge_coverage_dynamic,
    judge_fwer_dynamic,
    judge_power_dynamic,
    wilson_ci_95,
)


class TestD13L2Cal30ScopeV3(unittest.TestCase):
    def test_01_p01_6000_exact_wilson_boundaries(self) -> None:
        lo_4860, _ = wilson_ci_95(4860, P01_N_REPS)
        lo_4861, _ = wilson_ci_95(4861, P01_N_REPS)
        self.assertLess(lo_4860, 0.8000)
        self.assertGreaterEqual(lo_4861, 0.8000)
        v_4860, _ = judge_power_dynamic(4860, P01_N_REPS)
        v_4861, _ = judge_power_dynamic(4861, P01_N_REPS)
        self.assertNotEqual(v_4860, "PASS")
        self.assertEqual(v_4861, "PASS")
        self.assertEqual(P01_MIN_NOMINAL_COUNT, 4861)

    def test_02_p01_6000_coverage_boundary(self) -> None:
        lo_5647, _ = wilson_ci_95(5647, P01_N_REPS)
        lo_5648, _ = wilson_ci_95(5648, P01_N_REPS)
        self.assertLess(lo_5647, 0.9350)
        self.assertGreaterEqual(lo_5648, 0.9350)
        self.assertEqual(P01_MIN_COVER_6000_COUNT, 5648)
        self.assertEqual(judge_coverage_dynamic(5648, P01_N_REPS)[0], "PASS")
        self.assertNotEqual(judge_coverage_dynamic(5647, P01_N_REPS)[0], "PASS")

    def test_03_dynamic_denominator_fwer_and_power(self) -> None:
        # Dynamic denominator N_S = 1458 (BR020:P06 reference scale)
        self.assertEqual(judge_power_dynamic(1200, 1458)[0], "PASS")
        self.assertNotEqual(judge_power_dynamic(1180, 1458)[0], "PASS")
        self.assertEqual(judge_fwer_dynamic(75, 1458)[0], "PASS")
        self.assertNotEqual(judge_fwer_dynamic(90, 1458)[0], "PASS")

    def test_04_drift_envelope_rules(self) -> None:
        ok_p01 = evaluate_drift_envelope("SCOPE035:P01", {"theta_cond_given_g0_1_mean": {"s1_X": 0.076, "s1_Y": 0.010, "s2_X": 0.076, "s2_Y": 0.010}})
        bad_p01 = evaluate_drift_envelope("SCOPE035:P01", {"theta_cond_given_g0_1_mean": {"s1_X": 0.076, "s1_Y": 0.012, "s2_X": 0.076, "s2_Y": 0.010}})
        self.assertTrue(ok_p01["passed"])
        self.assertFalse(bad_p01["passed"])

        ok_p06 = evaluate_drift_envelope("SCOPE020:P06", {"theta_cond_given_g0_1_mean": {"s1_X": 0.128, "s1_Y": 0.020, "s2_X": 0.128, "s2_Y": 0.020}})
        bad_p06 = evaluate_drift_envelope("SCOPE020:P06", {"theta_cond_given_g0_1_mean": {"s1_X": 0.128, "s1_Y": 0.024, "s2_X": 0.128, "s2_Y": 0.020}})
        self.assertTrue(ok_p06["passed"])
        self.assertFalse(bad_p06["passed"])

        # N13 has non-zero X arms (~0.084) and true-zero Y arms
        ok_n13 = evaluate_drift_envelope("SCOPE020:N13", {"theta_cond_given_g0_1_mean": {"s1_X": 0.084, "s1_Y": -0.0007, "s2_X": 0.084, "s2_Y": -0.0007}})
        bad_n13 = evaluate_drift_envelope("SCOPE020:N13", {"theta_cond_given_g0_1_mean": {"s1_X": 0.084, "s1_Y": 0.0020, "s2_X": 0.084, "s2_Y": -0.0007}})
        self.assertTrue(ok_n13["passed"])
        self.assertFalse(bad_n13["passed"])

    def test_05_contracts_and_protocol_hash_deterministic(self) -> None:
        h1 = compute_protocol_hash()
        h2 = compute_protocol_hash()
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)
        contracts = build_all_contracts()
        self.assertEqual(len(contracts), 8)
        scope = build_scope_dict(h1)
        self.assertEqual(scope["seed_namespace"], SEED_NAMESPACE)
        self.assertEqual(scope["new_formal_cells"], 5)
        self.assertEqual(scope["new_formal_replicates"], 14000)
        self.assertEqual(CONFIRMATION_CELL_MAP["SCOPE020:P05"]["power_gate"], "DESCRIPTIVE_MDE_FLOOR")
        self.assertFalse(CONFIRMATION_CELL_MAP["SCOPE020:P05"]["power_voting"])

    def test_06_seed_tracker_zero_collision_and_determinism(self) -> None:
        ph = compute_protocol_hash()
        s1 = derive_v3_seed_u64(protocol_hash=ph, cell_id="SCOPE035:P01", target_base_rate=0.35, replicate_id=0, stream_type="DGP")
        s2 = derive_v3_seed_u64(protocol_hash=ph, cell_id="SCOPE035:P01", target_base_rate=0.35, replicate_id=1, stream_type="DGP")
        self.assertNotEqual(s1, s2)
        tr = V3SeedTracker(protocol_hash=ph)
        tr.register_range(cell_id="SCOPE035:P01", target_base_rate=0.35, rep_start=0, rep_count=10, stream_type="DGP")
        res = tr.finalize()
        self.assertTrue(res["zero_collision_verified"])
        self.assertEqual(res["intersection_v3_v1"], 0)
        self.assertEqual(res["intersection_v3_v2"], 0)
        self.assertEqual(res["intersection_v3_w23_p1"], 0)

    def test_07_formal_lock_store_one_shot_and_9_sections(self) -> None:
        ph = compute_protocol_hash()
        with tempfile.TemporaryDirectory() as td:
            store = V3FormalLockStore(Path(td) / "locks", protocol_hash=ph)
            full_p = {sec: {"ok": True} for sec in V3FormalLockStore.REQUIRED_RESULT_SECTIONS}
            bad_p = dict(full_p)
            bad_p.pop("waterfall")
            with self.assertRaises(ValueError):
                store.seal_slot(cell_id="SCOPE035:P01", env_id="P01", target_base_rate=0.35, n_replicates=6000, full_result_payload=bad_p, summary_metrics={})
            for cid in CONFIRMATION_CELL_IDS:
                spec = CONFIRMATION_CELL_MAP[cid]
                store.seal_slot(cell_id=cid, env_id=spec["env_id"], target_base_rate=spec["target_base_rate"], n_replicates=spec["n_replicates"], full_result_payload=full_p, summary_metrics={})
            with self.assertRaises(RuntimeError):
                store.seal_slot(cell_id="SCOPE035:P01", env_id="P01", target_base_rate=0.35, n_replicates=6000, full_result_payload=full_p, summary_metrics={})
            ver = store.verify_chain()
            self.assertTrue(ver["chain_valid"])
            self.assertTrue(ver["formal_lock_consumed"])
            self.assertEqual(ver["total_locked_slots"], 5)
            self.assertEqual(ver["total_locked_replicates"], 14000)

    def test_08_sandbox_guard_blocks_forbidden_domains(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            g = V3SandboxGuard(sandbox_root=root, repo_root=root, allowed_write_dirs=[root])
            with g.activate("unit_test"), g.sentinel_context():
                with self.assertRaises(V3SandboxError):
                    open(root / "market-data" / "x.parquet", "rb")
                with self.assertRaises(V3SandboxError):
                    open(root / "work" / "evo_w23_p1_calibration_v1" / "x.json", "rb")
            self.assertEqual(g.summary()["expected_sentinel_denials"], 2)
            self.assertEqual(g.summary()["unexpected_denials_count"], 0)

    def test_09_public_byte_scanner_catches_leaks(self) -> None:
        fake_host = b"/" + b"Users" + b"/alice/secret.txt"
        with self.assertRaises(ValueError):
            scan_public_bytes(fake_host, "REPORT.md")
        with self.assertRaises(ValueError):
            scan_public_bytes(b"ok", "private_local/leak.json")
        with self.assertRaises(ValueError):
            scan_public_bytes(b"ok", "evidence/leak.parquet")


if __name__ == "__main__":
    unittest.main()
