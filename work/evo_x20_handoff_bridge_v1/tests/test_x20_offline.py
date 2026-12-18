"""Pure Python 3.9.6 standard-library offline unit tests for Container 4C (`X20`)."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

BUNDLE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BUNDLE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import SEALED_SANDBOX_PREFIXES, forbidden_token_hit  # noqa: E402
from verify_x20 import verify_bundle  # noqa: E402
import x20_core as xc  # noqa: E402


class TestX20Offline(unittest.TestCase):
    def test_01_wilson_fp_and_power_boundaries(self) -> None:
        self.assertEqual(xc.evaluate_fp_gate_2000(0)["verdict"], "PASS")
        self.assertEqual(xc.evaluate_fp_gate_2000(126)["verdict"], "PASS")
        self.assertEqual(xc.evaluate_fp_gate_2000(127)["verdict"], "HOLD")
        self.assertEqual(xc.evaluate_fp_gate_2000(173)["verdict"], "HOLD")
        self.assertEqual(xc.evaluate_fp_gate_2000(174)["verdict"], "FAIL")

        self.assertEqual(xc.evaluate_power_gate_2000(1636)["verdict"], "PASS")
        self.assertEqual(xc.evaluate_power_gate_2000(1635)["verdict"], "HOLD")
        self.assertEqual(xc.evaluate_power_gate_2000(1565)["verdict"], "HOLD")
        self.assertEqual(xc.evaluate_power_gate_2000(1564)["verdict"], "FAIL")

    def test_02_holm_stepdown_cross_route_union_D(self) -> None:
        p_map = {
            "E02": 1.0, "E03": 0.869807, "EV10": 1.0, "EV11": 0.6890155492225388,
            "EV16": 0.44587770611469424, "SEC10_3": 1.0, "EV14": 0.06809659517024148, "EV13": 1.0,
        }
        res = xc.holm_stepdown(p_map, alpha=0.05)
        self.assertEqual(res["m"], 8)
        self.assertEqual(res["n_rejected"], 0)
        self.assertAlmostEqual(res["bonf_first_slot_threshold"], 0.05 / 8.0, places=12)
        self.assertEqual(res["slots"]["EV14"]["rank"], 1)
        self.assertFalse(res["slots"]["EV14"]["holm_reject"])

        # Synthetic positive rejection sanity check
        res_pos = xc.holm_stepdown({"A": 0.001, "B": 0.02, "C": 0.5}, alpha=0.05)
        self.assertEqual(res_pos["n_rejected"], 2)
        self.assertTrue(res_pos["slots"]["A"]["holm_reject"])
        self.assertTrue(res_pos["slots"]["B"]["holm_reject"])
        self.assertFalse(res_pos["slots"]["C"]["holm_reject"])

    def test_03_core_v2_guards_hardening(self) -> None:
        self.assertIn("work/evo_pkg07_", SEALED_SANDBOX_PREFIXES)
        for bad in ("OOT_2025/a.parquet", "Vault-2026/b.parquet", "data/a24/c.parquet", "data/t5_sym.parquet", "x/Mt4_bar.parquet", "x_H20/card.json"):
            self.assertIsNotNone(forbidden_token_hit(bad), "Expected hit for " + bad)
        # Legitimate D10 contract containing substring 'h20' must NOT false-trigger
        self.assertIsNone(forbidden_token_hit("market-data/tq-pro-archive/raw_tq/futures_contracts/DCE_lh/DCE_lh2001_1m.parquet"))

    def test_04_cost_2t_positive_and_all_d10(self) -> None:
        for sym in xc.D10_SYMBOLS:
            c = xc.cost_2t_price_units(sym)
            self.assertGreater(c, 0.0)

    def test_05_bundle_full_verification(self) -> None:
        if (BUNDLE_DIR / "ARTIFACT_MANIFEST.json").is_file():
            res = verify_bundle(BUNDLE_DIR)
            self.assertTrue(res["ok"], "Bundle verify errors: " + json.dumps(res["errors"]))
            self.assertEqual(res["union_D_size"], 8)
            self.assertEqual(res["union_D_rejected"], 0)
            self.assertEqual(res["p1_envs_verified"], 11)


if __name__ == "__main__":
    unittest.main()
