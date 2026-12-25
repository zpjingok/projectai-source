"""Pure Python 3.9.6 standard-library offline unit tests for Package 04 / EV16.

Runs cleanly in ANY empty `/tmp` extraction directory via:
  /usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
BUNDLE_DIR = TESTS_DIR.parent
SRC_DIR = BUNDLE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2 import data as c2_data  # noqa: E402
from core_v2 import guards as c2_guards  # noqa: E402
import ev16_core as ec  # noqa: E402
from u20_core import evaluate_fp_gate_2000, evaluate_power_gate_2000, weighted_roc_auc_pure  # noqa: E402


class TestCoreV2HardeningEV16(unittest.TestCase):
    def test_01_fail_closed_repo_root_shallow(self) -> None:
        self.assertIsNone(c2_data.locate_repo_root_fail_closed(Path("/tmp/a/b")))
        self.assertIsNone(c2_data.locate_repo_root_fail_closed(Path("/tmp/x/y/z/w/v")))

    def test_02_case_insensitive_forbidden_tokens(self) -> None:
        for bad in ("market-data/Mt4_x/a.parquet", "market-data/OOT-2025/a.parquet", "market-data/vault2026/a.parquet",
                    "market-data/x_H20/a.parquet", "market-data/CFFEX_IM2401/1m.parquet", "quant_lib/foo.py"):
            self.assertIsNotNone(c2_guards.forbidden_token_hit(bad))
        for ok in ("market-data/tq-pro-archive/raw_tq/futures_contracts/DCE_lh/DCE_lh2001/1m.parquet",
                   "market-data/tq-pro-archive/raw_tq/futures_contracts/CZCE_OI/CZCE_OI605__2016/5m.parquet"):
            self.assertIsNone(c2_guards.forbidden_token_hit(ok))

    def test_03_realpath_symlink_denied_in_audit_hook(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ev16_rt_sym_") as td:
            root = Path(td) / "fake_repo"
            (root / "e08_backtest" / "core_v1").mkdir(parents=True)
            (root / "e08_backtest" / "core_v1" / "sim.py").write_text("# locked\n", encoding="utf-8")
            (root / "work" / "sbx").mkdir(parents=True)
            link = Path(td) / "tmp_escape_link"
            os.symlink(str(root / "e08_backtest"), str(link))
            code = (
                "import sys; from pathlib import Path; sys.path.insert(0, %r)\n"
                "from core_v2.guards import install_runtime_audit_hook, LockedDomainViolationError\n"
                "install_runtime_audit_hook(repo_root=Path(%r), sandbox_rel='work/sbx', allow_subprocess_spawn=False)\n"
                "try:\n"
                "    open(%r, 'r').close()\n"
                "    sys.exit(2)\n"
                "except LockedDomainViolationError:\n"
                "    sys.exit(0)\n"
            ) % (str(SRC_DIR), str(root), str(link / "core_v1" / "sim.py"))
            proc = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, msg="stdout=%s stderr=%s" % (proc.stdout, proc.stderr))

    def test_04_ast_audit_clean(self) -> None:
        res = c2_guards.audit_directory_ast(SRC_DIR, rel_base=BUNDLE_DIR)
        self.assertTrue(res["passed"], msg=str(res["violations"]))


class TestEV16CausalFeaturesAndSymmetry(unittest.TestCase):
    def test_05_causal_shock_lagged_atr24_denominator(self) -> None:
        """D8_shock uses strictly lagged ATR_24(t-1): mutating bar t high/low must NOT change ATR24(t-1)."""
        fx = ec.build_synthetic_shock_fixture()
        O, H, L, C, t = fx["O"], fx["H"], fx["L"], fx["C"], fx["t"]
        d8_0, s0 = ec.causal_bar_shock_d8(O, H, L, C, t)
        self.assertIsNotNone(d8_0)
        self.assertGreaterEqual(d8_0, 1.5)
        self.assertEqual(s0, 1)
        # Mutate bar t high/low (keeping open & close fixed): ATR24(t-1) & D8_shock MUST be bit-identical!
        H2, L2 = list(H), list(L)
        H2[t] += 50.0
        L2[t] -= 50.0
        d8_1, s1 = ec.causal_bar_shock_d8(O, H2, L2, C, t)
        self.assertEqual(d8_0, d8_1)
        self.assertEqual(s0, s1)

    def test_06_mirror_symmetry_exact(self) -> None:
        """Additive OHLC reflection flips s -> -s automatically and keeps all EV16 features invariant to < 1e-12."""
        fx = ec.build_synthetic_shock_fixture()
        O, H, L, C, t, subs = fx["O"], fx["H"], fx["L"], fx["C"], fx["t"], fx["subs"]
        A = ec.atr_at(H, L, C, 60, t)
        d8_p, s_p = ec.causal_bar_shock_d8(O, H, L, C, t)
        pre_p = ec.pre_shock_structure_features(O, H, L, C, t, s_p, A)
        m5_p = ec.shock_micro5m_features(subs, s_p, A)

        c_ref = C[t]
        Om, Hm, Lm, Cm = ec.mirror_ohlc(O, H, L, C, c_ref)
        subs_m = [(2.0 * c_ref - o, 2.0 * c_ref - l, 2.0 * c_ref - h, 2.0 * c_ref - c) for (o, h, l, c) in subs]
        d8_m, s_m = ec.causal_bar_shock_d8(Om, Hm, Lm, Cm, t)
        self.assertEqual(s_m, -s_p)
        self.assertAlmostEqual(d8_p, d8_m, places=12)
        pre_m = ec.pre_shock_structure_features(Om, Hm, Lm, Cm, t, s_m, A)
        m5_m = ec.shock_micro5m_features(subs_m, s_m, A)
        for k in pre_p:
            self.assertAlmostEqual(pre_p[k], pre_m[k], places=12, msg="pre mirror fail: " + k)
        for k in m5_p:
            self.assertAlmostEqual(m5_p[k], m5_m[k], places=12, msg="m5 mirror fail: " + k)

    def test_07_prefix_truncation_tamper_zero(self) -> None:
        fx = ec.build_synthetic_shock_fixture()
        O, H, L, C, t = fx["O"], fx["H"], fx["L"], fx["C"], fx["t"]
        A = ec.atr_at(H, L, C, 60, t)
        d8_0, s0 = ec.causal_bar_shock_d8(O, H, L, C, t)
        pre_0 = ec.pre_shock_structure_features(O, H, L, C, t, s0, A)
        Ot, Ht, Lt, Ct = list(O), list(H), list(L), list(C)
        for j in range(t + 1, len(Ct)):
            Ot[j] *= 7.7; Ht[j] *= 9.9; Lt[j] *= 0.1; Ct[j] *= 3.3
        d8_t, st = ec.causal_bar_shock_d8(Ot, Ht, Lt, Ct, t)
        pre_t = ec.pre_shock_structure_features(Ot, Ht, Lt, Ct, t, st, A)
        self.assertEqual(d8_0, d8_t)
        self.assertEqual(pre_0, pre_t)

    def test_08_candidate_delta_zero_clock_or_symbol(self) -> None:
        for c in ec.EV16_CANDIDATE_DELTA_COLS:
            self.assertFalse(c.startswith("sym_"), msg=c)
            self.assertFalse(c.startswith("sess_"), msg=c)
            self.assertNotIn("hour", c)
            self.assertNotIn("clock", c)

    def test_09_weighted_ap_grouped_ties_exact(self) -> None:
        # 2 pos at score 0.9, 1 neg + 1 pos tied at 0.5, 1 neg at 0.1 (equal weights)
        # g1 (0.9): cum_pos=2, cum_all=2 => prec=1.0, drec=2/3 -> 2/3
        # g2 (0.5): cum_pos=3, cum_all=4 => prec=3/4, drec=1/3 -> 1/4
        # total AP = 2/3 + 1/4 = 11/12
        ap = ec.weighted_ap_grouped_pure([1, 1, 1, 0, 0], [0.9, 0.9, 0.5, 0.5, 0.1], [1.0] * 5)
        self.assertAlmostEqual(ap, 11.0 / 12.0, places=12)

    def test_10_wilson_exact_boundaries(self) -> None:
        self.assertEqual(evaluate_fp_gate_2000(126, 2000)["verdict"], "PASS")
        self.assertEqual(evaluate_fp_gate_2000(127, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_fp_gate_2000(173, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_fp_gate_2000(174, 2000)["verdict"], "FAIL")
        self.assertEqual(evaluate_power_gate_2000(1636, 2000)["verdict"], "PASS")
        self.assertEqual(evaluate_power_gate_2000(1635, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1565, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1564, 2000)["verdict"], "FAIL")
        self.assertAlmostEqual(weighted_roc_auc_pure([0, 1, 0, 1], [0.1, 0.9, 0.4, 0.4], [1.0] * 4), 0.875, places=12)


if __name__ == "__main__":
    unittest.main()
