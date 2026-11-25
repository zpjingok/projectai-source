"""P0 & sanity tests for `quant_lib/regimes/ma355060_conduction/v1.py`."""
from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from quant_lib.regimes.ma355060_conduction import v1 as cond  # noqa: E402
from signal_detector import normalize_completed_bars  # noqa: E402


class TestMA355060Conduction(unittest.TestCase):
    def test_d75_ast_purity(self) -> None:
        src_path = Path(cond.__file__).resolve()
        tree = ast.parse(src_path.read_text(encoding="utf-8"))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        nums = {
            n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))
        }
        self.assertNotIn("max_gap", names)
        self.assertNotIn(86400, nums)

    def test_real_market_truncation_and_mirror(self) -> None:
        for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@SHFE.sn", "10m")):
            raw = data_adapter.bars(
                PROJECT_ROOT, sym, tf, limit=1200, contract_id=f"tianqin:{sym}", copy_result=False
            ).get("bars") or []
            bars = normalize_completed_bars(raw, max_bars=1200)
            self.assertGreater(len(bars), 200)

            reg = cond.REGIME_FN(sym, tf, bars)
            self.assertTrue(reg["ready"])
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            ctx_full = reg["conduction_ctx"]

            # 1. Right-truncation invariance across 5 cuts per symbol (10 total)
            n = len(c)
            for off in range(1, 6):
                k_end = n - off * 7
                ctx_sub = cond.precompute_conduction_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end])
                for j_chk in (k_end - 1, k_end - 15):
                    for sd in (1, -1):
                        self.assertEqual(
                            cond.evaluate_bar_conduction(ctx_full, j_chk, sd),
                            cond.evaluate_bar_conduction(ctx_sub, j_chk, sd),
                        )

            # 2. Affine mirror invariance P' = K - P, side -> -side
            k_ref = 2.0 * float(np.median(c))
            if k_ref <= float(np.max(h)) + 50.0:
                k_ref = float(np.max(h)) + 100.0
            ctx_mir = cond.precompute_conduction_context(
                k_ref - o, k_ref - l, k_ref - h, k_ref - c
            )
            for j_chk in range(70, n, 17):
                for sd in (1, -1):
                    r_o = cond.evaluate_bar_conduction(ctx_full, j_chk, sd)
                    r_m = cond.evaluate_bar_conduction(ctx_mir, j_chk, -sd)
                    self.assertEqual(r_o["state"], r_m["state"])
                    self.assertEqual(r_o["suggested_weight"], r_m["suggested_weight"])
                    self.assertEqual(r_o["sv35"], r_m["sv35"])

    def test_synthetic_smooth_accel_vs_single_spike(self) -> None:
        # 1. Smooth accelerating curve -> C2_StrongConduction
        n = 110
        idx = np.arange(n, dtype=np.float64)
        c_acc = 100.0 + 0.02 * (np.maximum(0.0, idx - 25.0) ** 2)
        o_acc = c_acc - 0.5
        h_acc = c_acc + 1.0
        l_acc = c_acc - 1.0
        ctx_acc = cond.precompute_conduction_context(o_acc, h_acc, l_acc, c_acc)
        res_acc = cond.evaluate_bar_conduction(ctx_acc, n - 1, 1)
        self.assertEqual(res_acc["state"], "C2_StrongConduction")
        self.assertEqual(res_acc["suggested_weight"], 1.0)
        res_acc_short = cond.evaluate_bar_conduction(ctx_acc, n - 1, -1)
        self.assertEqual(res_acc_short["state"], "C0_NoConduction")

        # 2. Flat regime followed by 1 single extreme bar spike -> must NOT trigger C2_StrongConduction
        c_sp = np.full(n, 100.0, dtype=np.float64)
        o_sp = np.full(n, 99.8, dtype=np.float64)
        h_sp = np.full(n, 100.5, dtype=np.float64)
        l_sp = np.full(n, 99.5, dtype=np.float64)
        c_sp[-1] = 160.0
        h_sp[-1] = 161.0
        ctx_sp = cond.precompute_conduction_context(o_sp, h_sp, l_sp, c_sp)
        res_sp = cond.evaluate_bar_conduction(ctx_sp, n - 1, 1)
        self.assertNotEqual(res_sp["state"], "C2_StrongConduction")
        self.assertGreater(float(res_sp["max_step_share35"]), 0.45)


if __name__ == "__main__":
    unittest.main()
