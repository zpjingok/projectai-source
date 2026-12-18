"""Pure Python 3.9.6 standard-library unit tests for Container 5A / Package 13 (`EV37`)."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

BUNDLE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BUNDLE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import forbidden_token_hit, is_static_locked_repo_rel  # noqa: E402
import ev37_core as ec  # noqa: E402
from query_archive import query_impact, query_lineage  # noqa: E402
from render_report import UNFORMATTED_SPEC_RE, render_all  # noqa: E402
from verify_ev37 import verify_bundle  # noqa: E402


class TestEV37MasterArchive(unittest.TestCase):
    def test_cp5_forbidden_tokens_zero_parquet_lock(self) -> None:
        must_hit = (
            "market-data/tq-pro-archive/CZCE_OI_60m.parquet",
            "work/foo/bar.parquet",
            "work/a24_holdout/x.json",
            "work/t5_holdout/x.json",
            "work/oot_2025/x.json",
            "work/vault_2026/x.json",
            "work/data_2024/x.json",
            "work/data_2025/x.json",
            "work/data_2026/x.json",
            "e08_backtest/core_v1/tests/test_core_v1.py",
        )
        for path_str in must_hit:
            self.assertIsNotNone(forbidden_token_hit(path_str), "Expected forbidden token hit for " + path_str)
        self.assertIsNone(forbidden_token_hit("work/evo_pkg13_ev37_master_archive_v1/evidence/dependency_dag.json"))
        self.assertTrue(is_static_locked_repo_rel("runs/evolution_ledger.jsonl"))
        self.assertTrue(is_static_locked_repo_rel("e08_backtest/core_v1/sim.py"))

    def test_adv_cp4_gem_01_host_path_scanner_with_fixture(self) -> None:
        # Whitelisted fake fixture prefix for tests ONLY
        fake_fixture = "/Users/alice_fixture/project/report.md"
        self.assertEqual(ec.scan_text_host_leaks(fake_fixture, allow_test_fixture=True), [])
        self.assertNotEqual(ec.scan_text_host_leaks(fake_fixture, allow_test_fixture=False), [])
        real_leak = "file://" + "/" + "Users" + "/bob_real/secret.md"
        self.assertNotEqual(ec.scan_text_host_leaks(real_leak, allow_test_fixture=True), [])
        pv_leak = "/private/" + "var/folders/x/y"
        self.assertNotEqual(ec.scan_text_host_leaks(pv_leak, allow_test_fixture=True), [])

    def test_adv_cp4_gem_02_sha256_validation(self) -> None:
        good = "a" * 64
        self.assertEqual(ec.assert_sha256_hex(good, "good"), good)
        for bad in ("A" * 64, "a" * 63, "g" * 64, "deadbeef"):
            with self.assertRaises(ValueError):
                ec.assert_sha256_hex(bad, "bad")

    def test_kahn_topological_sort_acyclic_and_cycle_detection(self) -> None:
        res_ok = ec.kahn_topological_sort(["A", "B", "C"], [("A", "B"), ("B", "C")])
        self.assertTrue(res_ok["is_acyclic"])
        self.assertEqual(res_ok["topo_order"], ["A", "B", "C"])

        res_cyc = ec.kahn_topological_sort(["A", "B", "C"], [("A", "B"), ("B", "C"), ("C", "A")])
        self.assertFalse(res_cyc["is_acyclic"])
        self.assertEqual(res_cyc["cycle_members"], ["A", "B", "C"])

    def test_holm_stepdown_exact(self) -> None:
        res = ec.holm_stepdown({"EV14": 0.068097, "EV16": 0.445878, "EV11": 0.689016, "EV10": 1.0, "EV13": 1.0, "SEC10_3": 1.0})
        self.assertEqual(res["m"], 6)
        self.assertEqual(res["n_rejected"], 0)
        self.assertAlmostEqual(res["bonf_first_slot_threshold"], 0.05 / 6.0, places=12)

    def test_query_archive_lineage_and_impact_on_live_dag(self) -> None:
        dag = json.loads((BUNDLE_DIR / "evidence/dependency_dag.json").read_text(encoding="utf-8"))
        self.assertTrue(dag["kahn_verification"]["is_acyclic"])
        lin = query_lineage(dag, "EV37")
        self.assertIn("RO_CONTRACT_BASELINE", lin["upstream_ids"])
        self.assertIn("EV21", lin["upstream_ids"])
        self.assertIn("EV36", lin["upstream_ids"])
        imp = query_impact(dag, "EV16")
        for expected in ("EV20", "EV32", "EV22", "X20", "EV37", "P55"):
            self.assertIn(expected, imp["impacted_ids"])

    def test_render_and_verify_bundle_clean(self) -> None:
        rep_txt, sum_txt = render_all(BUNDLE_DIR)
        self.assertIsNone(UNFORMATTED_SPEC_RE.search(rep_txt))
        self.assertIsNone(UNFORMATTED_SPEC_RE.search(sum_txt))
        self.assertEqual((BUNDLE_DIR / "REPORT.md").read_text(encoding="utf-8"), rep_txt)
        self.assertEqual((BUNDLE_DIR / "EV37_SUMMARY.md").read_text(encoding="utf-8"), sum_txt)
        vr = verify_bundle(BUNDLE_DIR, allow_local_extras=True)
        self.assertTrue(vr["ok"], "verify_bundle failed: " + json.dumps(vr["errors"]))
        self.assertEqual(vr["promoted_winner_count"], 0)
        self.assertTrue(vr["dag_is_acyclic"])


if __name__ == "__main__":
    unittest.main()
