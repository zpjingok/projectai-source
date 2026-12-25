"""Pure Python 3.9.6 standard-library offline unit tests for Package 05 / EV14 (+ conditional EV13).

Runs cleanly in ANY empty `/tmp` extraction directory via:
  /usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v
"""
from __future__ import annotations

import math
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
import pkg05_core as pc  # noqa: E402
from u20_core import evaluate_fp_gate_2000, evaluate_power_gate_2000  # noqa: E402


class TestCoreV2HardeningPkg05(unittest.TestCase):
    def test_01_fail_closed_repo_root_shallow(self) -> None:
        self.assertIsNone(c2_data.locate_repo_root_fail_closed(Path("/tmp/a/b")))
        self.assertIsNone(c2_data.locate_repo_root_fail_closed(Path("/tmp/x/y/z/w/v")))

    def test_02_case_insensitive_forbidden_tokens(self) -> None:
        for bad in (
            "market-data/Mt4_x/a.parquet", "market-data/OOT-2025/a.parquet", "market-data/vault2026/a.parquet",
            "market-data/x_H20/a.parquet", "market-data/CFFEX_IM2401/1m.parquet", "quant_lib/foo.py",
        ):
            self.assertIsNotNone(c2_guards.forbidden_token_hit(bad))
        for ok in (
            "market-data/tq-pro-archive/raw_tq/futures_contracts/DCE_lh/DCE_lh2001/1m.parquet",
            "market-data/tq-pro-archive/raw_tq/futures_contracts/CZCE_OI/CZCE_OI605__2016/5m.parquet",
        ):
            self.assertIsNone(c2_guards.forbidden_token_hit(ok))

    def test_03_realpath_symlink_and_sealed_sandbox_denied(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pkg05_rt_sym_") as td:
            root = Path(td) / "fake_repo"
            (root / "e08_backtest" / "core_v1").mkdir(parents=True)
            (root / "e08_backtest" / "core_v1" / "sim.py").write_text("# locked\n", encoding="utf-8")
            (root / "work" / "evo_pkg04_ev16_shock_v1").mkdir(parents=True)
            (root / "work" / "evo_pkg04_ev16_shock_v1" / "PROTOCOL.json").write_text("{}\n", encoding="utf-8")
            (root / "work" / "sbx").mkdir(parents=True)
            link = Path(td) / "tmp_escape_link"
            os.symlink(str(root / "e08_backtest"), str(link))
            code = (
                "import sys; from pathlib import Path; sys.path.insert(0, %r)\n"
                "from core_v2.guards import install_runtime_audit_hook, LockedDomainViolationError\n"
                "install_runtime_audit_hook(repo_root=Path(%r), sandbox_rel='work/sbx', allow_subprocess_spawn=False)\n"
                "for p in (%r, %r):\n"
                "    try:\n"
                "        open(p, 'r').close(); sys.exit(2)\n"
                "    except LockedDomainViolationError:\n"
                "        pass\n"
                "sys.exit(0)\n"
            ) % (
                str(SRC_DIR), str(root),
                str(link / "core_v1" / "sim.py"),
                str(root / "work" / "evo_pkg04_ev16_shock_v1" / "PROTOCOL.json"),
            )
            proc = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, msg="stdout=%s stderr=%s" % (proc.stdout, proc.stderr))


class TestEV14CounterexamplesT02X01(unittest.TestCase):
    def test_04_t02_swap_keeps_parent_and_multiset_changes_ordered(self) -> None:
        fx = pc.build_t02_fixture()
        pa = pc.aggregate_parent_from_children(fx["children_a"])
        pb = pc.aggregate_parent_from_children(fx["children_b"])
        self.assertEqual(pa, {"open": 100.0, "high": 103.0, "low": 99.0, "close": 102.0})
        self.assertEqual(pa, pb)
        cba = pc.candidate_blocks_with_fallback(fx["children_a"], fx["prev_close"], fx["A"], 1)
        cbb = pc.candidate_blocks_with_fallback(fx["children_b"], fx["prev_close"], fx["A"], 1)
        self.assertTrue(cba["complete"] and cbb["complete"])
        self.assertEqual(cba["multiset"], cbb["multiset"])
        self.assertNotEqual(cba["ordered"], cbb["ordered"])

    def test_05_x01_unclosed_parent_cross_contract_missing_child(self) -> None:
        fx = pc.build_t02_fixture()
        # Unclosed parent lookahead rejected
        with self.assertRaises(pc.EV14Reject) as ctx1:
            pc.map_children_to_parent(fx["parent"], fx["children_a"], fx["parent"]["close_ts"] - 1)
        self.assertEqual(ctx1.exception.code, "UNCLOSED_PARENT_LOOKAHEAD")
        # Cross-contract child splice rejected
        cross = [dict(c) for c in fx["children_a"]]
        cross[1]["contract_id"] = "SYN.FOREIGN"
        with self.assertRaises(pc.EV14Reject) as ctx2:
            pc.map_children_to_parent(fx["parent"], cross, fx["parent"]["close_ts"])
        self.assertEqual(ctx2.exception.code, "CROSS_CONTRACT_SPLICE")
        # Missing child bar: direct ordered/multiset rejected, fallback identical
        three = fx["children_a"][:3]
        fb = pc.candidate_blocks_with_fallback(three, fx["prev_close"], fx["A"], 1)
        self.assertFalse(fb["complete"])
        self.assertEqual(fb["fallback"], "PURE_PARENT_BASELINE_BOTH_ARMS")
        self.assertIsNone(fb["ordered"])
        self.assertIsNone(fb["multiset"])
        with self.assertRaises(pc.EV14Reject) as ctx3:
            pc.ordered_block(pc.child_triples(three, fx["prev_close"], fx["A"], 1))
        self.assertEqual(ctx3.exception.code, "MISSING_CHILD_NO_ORDERED_BLOCK")
        with self.assertRaises(pc.EV14Reject) as ctx4:
            pc.multiset_block(pc.child_triples(three, fx["prev_close"], fx["A"], 1))
        self.assertEqual(ctx4.exception.code, "MISSING_CHILD_NO_MULTISET_BLOCK")

    def test_06_mirror_symmetry_and_prefix_tamper_invariance(self) -> None:
        # 80 synthetic parent bars
        O, H, L, C = [], [], [], []
        px = 100.0
        for i in range(80):
            o = px + (0.2 if i % 3 == 0 else -0.15)
            c = o + (0.9 if i % 5 == 0 else (-0.6 if i % 2 == 0 else 0.4))
            h = max(o, c) + 0.5 + 0.1 * (i % 4)
            l = min(o, c) - 0.4 - 0.1 * (i % 3)
            O.append(o); H.append(h); L.append(l); C.append(c)
            px = c
        bi = 68
        fx = pc.build_t02_fixture()
        kids = fx["children_a"]
        f_pos = pc.parent_baseline_features(O, H, L, C, bi, 1, 4)
        Om, Hm, Lm, Cm = pc.mirror_ohlc(O, H, L, C, C[bi])
        f_neg = pc.parent_baseline_features(Om, Hm, Lm, Cm, bi, -1, 4)
        for nm in pc.BASE_FEATURES:
            a_, b_ = f_pos[nm], f_neg[nm]
            if not (math.isnan(a_) and math.isnan(b_)):
                self.assertAlmostEqual(a_, b_, delta=1e-12, msg=nm)
        # Child triples mirror
        A = f_pos["atr60_240m"]
        c_ref = kids[-1]["close"]
        kids_m = [{"open": 2 * c_ref - k["open"], "high": 2 * c_ref - k["low"],
                   "low": 2 * c_ref - k["high"], "close": 2 * c_ref - k["close"]} for k in kids]
        cb_p = pc.candidate_blocks_with_fallback(kids, fx["prev_close"], A, 1)
        cb_m = pc.candidate_blocks_with_fallback(kids_m, 2 * c_ref - fx["prev_close"], A, -1)
        for a_, b_ in zip(cb_p["ordered"] + cb_p["multiset"], cb_m["ordered"] + cb_m["multiset"]):
            self.assertAlmostEqual(a_, b_, delta=1e-12)
        # Prefix tamper: corrupt bars bi+1..79
        Ot = O[: bi + 1] + [x * 5.0 for x in O[bi + 1:]]
        Ht = H[: bi + 1] + [x * 9.0 for x in H[bi + 1:]]
        Lt = L[: bi + 1] + [x * 0.2 for x in L[bi + 1:]]
        Ct = C[: bi + 1] + [x * 3.0 for x in C[bi + 1:]]
        f_tam = pc.parent_baseline_features(Ot, Ht, Lt, Ct, bi, 1, 4)
        for nm in pc.BASE_FEATURES:
            a_, b_ = f_pos[nm], f_tam[nm]
            if not (math.isnan(a_) and math.isnan(b_)):
                self.assertEqual(a_, b_, msg="prefix tamper changed " + nm)

    def test_07_first_passage_child_and_subbar_tiebreak_and_censor(self) -> None:
        # Parent hits both +1.5 and -1.0 (c_t=100, A=2 -> up=103, dn=98); child 0 hits dn first -> EARLY_BREAKDOWN
        fut_eb = [{"open": 100.0, "high": 104.0, "low": 97.0, "close": 102.0, "children": [
            {"open": 100.0, "high": 101.0, "low": 97.5, "close": 99.0, "subbars": []},
            {"open": 99.0, "high": 104.0, "low": 99.0, "close": 102.0, "subbars": []},
        ]}]
        r1 = pc.first_passage_4state(1, 100.0, 2.0, 8, fut_eb, 8)
        self.assertEqual(r1["state"], pc.FP_EARLY_BREAKDOWN)
        self.assertEqual(r1["resolved_by"], "60m_child")
        # Child hits both -> 5m subbar breaks tie cleanly to CLEAN_ADVANCE
        fut_sb = [{"open": 100.0, "high": 104.0, "low": 97.0, "close": 99.0, "children": [
            {"open": 100.0, "high": 104.0, "low": 97.0, "close": 99.0, "subbars": [
                {"open": 100.0, "high": 103.5, "low": 99.5},
                {"open": 103.0, "high": 103.0, "low": 97.0},
            ]},
        ]}]
        r2 = pc.first_passage_4state(1, 100.0, 2.0, 8, fut_sb, 8)
        self.assertEqual(r2["state"], pc.FP_CLEAN_ADVANCE)
        self.assertEqual(r2["resolved_by"], "5m_subbar")
        # Same 5m subbar hits both -> AMBIGUOUS_SAME_BAR
        fut_amb = [{"open": 100.0, "high": 104.0, "low": 97.0, "close": 100.0, "children": [
            {"open": 100.0, "high": 104.0, "low": 97.0, "close": 100.0, "subbars": [
                {"open": 100.0, "high": 104.0, "low": 97.0},
            ]},
        ]}]
        r3 = pc.first_passage_4state(1, 100.0, 2.0, 8, fut_amb, 8)
        self.assertEqual(r3["state"], pc.FP_AMBIGUOUS_SAME_BAR)
        # Right-censored when rem_same < 8 and unhit
        fut_flat = [{"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "children": []} for _ in range(5)]
        r4 = pc.first_passage_4state(1, 100.0, 2.0, 8, fut_flat, 5)
        self.assertEqual(r4["state"], pc.FP_RIGHT_CENSORED)
        r5 = pc.first_passage_4state(1, 100.0, 2.0, 8, fut_flat + fut_flat[:3], 8)
        self.assertEqual(r5["state"], pc.FP_UNRESOLVED_DRIFT)

    def test_08_wilson_95_and_holm_m6(self) -> None:
        self.assertEqual(evaluate_fp_gate_2000(126)["verdict"], "PASS")
        self.assertEqual(evaluate_fp_gate_2000(127)["verdict"], "HOLD")
        self.assertEqual(evaluate_fp_gate_2000(174)["verdict"], "FAIL")
        self.assertEqual(evaluate_power_gate_2000(1636)["verdict"], "PASS")
        self.assertEqual(evaluate_power_gate_2000(1635)["verdict"], "HOLD")
        self.assertEqual(evaluate_power_gate_2000(1564)["verdict"], "FAIL")
        h = pc.holm_table({"EV10": 1.0, "EV11": 0.689, "EV13": 1.0, "EV14": 0.50, "EV16": 0.445, "SEC10_3": 1.0})
        self.assertEqual(h["m"], 6)
        self.assertEqual(h["slots"]["EV16"]["rank"], 1)
        self.assertFalse(any(v["holm_reject"] for v in h["slots"].values()))


if __name__ == "__main__":
    unittest.main()
