"""Pure Python 3.9.6 standard-library offline unit tests for Package 03 (`EV10 / EV11 / EV12`).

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
import pkg03_core as pc  # noqa: E402
from u20_core import evaluate_fp_gate_2000, evaluate_power_gate_2000, weighted_roc_auc_pure  # noqa: E402


class TestCoreV2Hardening(unittest.TestCase):
    def test_01_fail_closed_repo_root_shallow(self) -> None:
        """ADV-CP2-GEM-01 + ADV-RT-U20-03: shallow or non-repo path must fail closed (None), never guess ancestor."""
        self.assertIsNone(c2_data.locate_repo_root_fail_closed(Path("/tmp/a/b")))
        self.assertIsNone(c2_data.locate_repo_root_fail_closed(Path("/tmp/x/y/z/w/v")))

    def test_02_case_insensitive_forbidden_tokens(self) -> None:
        """ADV-RT-U20-03: case/punctuation variants rejected while legitimate D10 contract names pass."""
        for bad in (
            "market-data/Mt4_x/a.parquet",
            "market-data/OOT-2025/a.parquet",
            "market-data/vault2026/a.parquet",
            "market-data/x_H20/a.parquet",
            "market-data/CFFEX_IM2401/1m.parquet",
            "quant_lib/foo.py",
        ):
            self.assertIsNotNone(c2_guards.forbidden_token_hit(bad), msg="should reject " + bad)
        for ok in (
            "market-data/tq-pro-archive/raw_tq/futures_contracts/DCE_lh/DCE_lh2001/1m.parquet",
            "market-data/tq-pro-archive/raw_tq/futures_contracts/CZCE_OI/CZCE_OI605__2016/5m.parquet",
        ):
            self.assertIsNone(c2_guards.forbidden_token_hit(ok), msg="false positive on " + ok)

    def test_03_strip_rel_prefix_only_dot_slash(self) -> None:
        self.assertEqual(c2_guards._strip_rel_prefix("./a/b"), "a/b")
        self.assertEqual(c2_guards._strip_rel_prefix("../a/b"), "../a/b")

    def test_04_realpath_symlink_denied_in_audit_hook(self) -> None:
        """ADV-RT-U20-02: /tmp symlink pointing into a locked directory is classified by realpath & denied."""
        with tempfile.TemporaryDirectory(prefix="pkg03_rt_sym_") as td:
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

    def test_05_ast_audit_clean(self) -> None:
        res = c2_guards.audit_directory_ast(SRC_DIR, rel_base=BUNDLE_DIR)
        self.assertTrue(res["passed"], msg=str(res["violations"]))


class TestPkg03FeaturesAndFixtures(unittest.TestCase):
    def test_06_t01_b0_identical_b1_changes(self) -> None:
        f0 = pc.build_t01_fixture(False)
        f1 = pc.build_t01_fixture(True)
        t = len(f0["C"]) - 1
        a0 = pc.atr_at(f0["H"], f0["L"], f0["C"], 60, t)
        a1 = pc.atr_at(f1["H"], f1["L"], f1["C"], 60, t)
        self.assertEqual(a0, a1)
        self.assertEqual(pc.atr_at(f0["H"], f0["L"], f0["C"], 240, t), pc.atr_at(f1["H"], f1["L"], f1["C"], 240, t))
        self.assertEqual(pc.atr_at(f0["H"], f0["L"], f0["C"], 14, t), pc.atr_at(f1["H"], f1["L"], f1["C"], 14, t))
        tr0, m0 = pc.segment_triples(f0["H"], f0["L"], f0["C"], t, 1, a0)
        tr1, m1 = pc.segment_triples(f1["H"], f1["L"], f1["C"], t, 1, a1)
        self.assertEqual((m0, m1), (0, 0))
        self.assertEqual(pc.lexsort_triples(tr0), pc.lexsort_triples(tr1))
        self.assertEqual(pc.endpoint32(f0["H"], f0["L"], f0["C"], t, 1, a0), pc.endpoint32(f1["H"], f1["L"], f1["C"], t, 1, a1))
        self.assertNotEqual(tr0, tr1)

    def test_07_mirror_and_prefix_invariance_ev10_ev11(self) -> None:
        f = pc.build_t01_fixture(False)
        O, H, L, C = f["O"], f["H"], f["L"], f["C"]
        t = len(C) - 10
        A = pc.atr_at(H, L, C, 60, t)
        tr_p, _ = pc.segment_triples(H, L, C, t, 1, A)
        sp_p = pc.ev11_shape_pace(C, t, 1, A)
        thr = {"flat": 0.2, "doji": 0.15, "strong": 0.6, "r1": 0.6, "r2": 1.1}
        sym_p = pc.ev11_bar_symbol(O, H, L, C, t, 1, A, thr)
        Om, Hm, Lm, Cm = pc.mirror_ohlc(O, H, L, C, C[t])
        tr_m, _ = pc.segment_triples(Hm, Lm, Cm, t, -1, A)
        sp_m = pc.ev11_shape_pace(Cm, t, -1, A)
        sym_m = pc.ev11_bar_symbol(Om, Hm, Lm, Cm, t, -1, A, thr)
        for a, b in zip(tr_p, tr_m):
            self.assertAlmostEqual(a, b, places=12)
        for k in sp_p:
            self.assertAlmostEqual(sp_p[k], sp_m[k], places=12)
        self.assertEqual(sym_p, sym_m)
        # Prefix tamper after t
        Ht, Lt, Ct = list(H), list(L), list(C)
        for j in range(t + 1, len(Ct)):
            Ht[j] *= 9.0; Lt[j] *= 0.1; Ct[j] *= 3.0
        self.assertEqual(pc.segment_triples(Ht, Lt, Ct, t, 1, A)[0], tr_p)
        self.assertEqual(pc.ev11_shape_pace(Ct, t, 1, A), sp_p)

    def test_08_t02_micro5m_order_and_mirror(self) -> None:
        """D1.2 §8.2 T02: swapping first two sub-bars flips high-before-low while unordered summary stays equal."""
        s1 = [(100.0, 103.0, 100.0, 100.0), (100.0, 100.0, 99.0, 100.0), (100.0, 101.0, 100.0, 101.0), (101.0, 102.0, 101.0, 102.0)]
        s2 = [s1[1], s1[0], s1[2], s1[3]]
        m1 = pc.micro5m_features(s1, 1, 2.0)
        m2 = pc.micro5m_features(s2, 1, 2.0)
        self.assertEqual(m1["m5_hbl_order_s"], -1.0)
        self.assertEqual(m2["m5_hbl_order_s"], 1.0)
        for k in ("m5u_mean_range", "m5u_max_range", "m5u_abs_body_sum"):
            self.assertAlmostEqual(m1[k], m2[k], places=12)
        sm = [(200.0 - o, 200.0 - l, 200.0 - h, 200.0 - c) for (o, h, l, c) in s1]
        mm = pc.micro5m_features(sm, -1, 2.0)
        for k in m1:
            self.assertAlmostEqual(m1[k], mm[k], places=12)

    def test_09_t03_ev11_pace_5bar_vs_20bar(self) -> None:
        """D1.2 §8.2 T03: same move over 5 vs 20 bars keeps net disp equal while separating duration."""
        c_fast = [100.0] * 35 + [100.0, 101.0, 102.0, 103.0, 104.0, 105.0]
        c_slow = [100.0] * 20 + [100.0 + 5.0 * i / 20.0 for i in range(21)]
        pf = pc.ev11_shape_pace(c_fast, len(c_fast) - 1, 1, 1.0)
        ps = pc.ev11_shape_pace(c_slow, len(c_slow) - 1, 1, 1.0)
        self.assertAlmostEqual(pf["sh_net_disp"], ps["sh_net_disp"], places=12)
        self.assertLess(pf["pace_elapsed"], ps["pace_elapsed"])
        self.assertAlmostEqual(pf["pace_elapsed"], 5.0 / 32.0, places=12)
        self.assertAlmostEqual(ps["pace_elapsed"], 20.0 / 32.0, places=12)

    def test_10_wilson_exact_boundaries(self) -> None:
        self.assertEqual(evaluate_fp_gate_2000(126, 2000)["verdict"], "PASS")
        self.assertEqual(evaluate_fp_gate_2000(127, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_fp_gate_2000(173, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_fp_gate_2000(174, 2000)["verdict"], "FAIL")
        self.assertEqual(evaluate_power_gate_2000(1636, 2000)["verdict"], "PASS")
        self.assertEqual(evaluate_power_gate_2000(1635, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1565, 2000)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1564, 2000)["verdict"], "FAIL")
        self.assertAlmostEqual(weighted_roc_auc_pure([0, 1, 0, 1], [0.1, 0.9, 0.4, 0.4], [1.0, 1.0, 1.0, 1.0]), 0.875, places=12)


if __name__ == "__main__":
    unittest.main()
