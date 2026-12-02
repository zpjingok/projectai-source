from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from quant_lib.entries.inflight_curv_rainbow import (  # noqa: E402
    ALL_ICR_FORMULATIONS,
    ICR_F3_SHIELDED_HIGHWR,
    precompute_inflight_curv_rainbow_context,
    scan_inflight_curv_rainbow_entries,
)

MOD_PATH = ROOT / "quant_lib/entries/inflight_curv_rainbow/inflight_curv_rainbow_v1.py"


class TestInflightCurvRainbowV1(unittest.TestCase):
    def test_ast_purity_zero_exits_and_calendar(self) -> None:
        src = MOD_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names]
                mod = getattr(node, "module", "") or ""
                for bad in ("pandas", "datetime", "quant_lib.exits"):
                    self.assertNotIn(bad, mod)
                    for nm in names:
                        self.assertNotIn(bad, nm)

    def test_causality_mirror_scale_and_both_ine_sc_benchmarks(self) -> None:
        bars = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@INE.sc", "5m", limit=5000, contract_id="tianqin:KQ.i@INE.sc"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-650:]
        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        o = np.array([float(b["open"]) for b in bars])
        h = np.array([float(b["high"]) for b in bars])
        l = np.array([float(b["low"]) for b in bars])
        c = np.array([float(b["close"]) for b in bars])
        tick = 0.1

        ctx = precompute_inflight_curv_rainbow_context(o, h, l, c)
        hits_f3 = scan_inflight_curv_rainbow_entries(ctx, 1, tick=tick, formulation=ICR_F3_SHIELDED_HIGHWR)
        js = {s["j"] for s in hits_f3}
        self.assertIn(t2i[1796133300], js)
        self.assertIn(t2i[1796037600], js)

        # Truncation causality
        for cut in (280, 450, 580):
            sub_ctx = precompute_inflight_curv_rainbow_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for fm in ALL_ICR_FORMULATIONS:
                for sd in (1, -1):
                    f_j = [s["j"] for s in scan_inflight_curv_rainbow_entries(ctx, sd, tick=tick, formulation=fm) if s["j"] < cut]
                    s_j = [s["j"] for s in scan_inflight_curv_rainbow_entries(sub_ctx, sd, tick=tick, formulation=fm)]
                    self.assertEqual(f_j, s_j)

        # Mirror & scale invariance
        k_c = 100_000.0
        mir_ctx = precompute_inflight_curv_rainbow_context(k_c - o, k_c - l, k_c - h, k_c - c)
        scl_ctx = precompute_inflight_curv_rainbow_context(2.5 * o, 2.5 * h, 2.5 * l, 2.5 * c)
        for fm in ALL_ICR_FORMULATIONS:
            for sd in (1, -1):
                orig = scan_inflight_curv_rainbow_entries(ctx, sd, tick=tick, formulation=fm)
                mir = scan_inflight_curv_rainbow_entries(mir_ctx, -sd, tick=tick, formulation=fm)
                scl = scan_inflight_curv_rainbow_entries(scl_ctx, sd, tick=2.5 * tick, formulation=fm)
                self.assertEqual([s["j"] for s in orig], [s["j"] for s in mir])
                self.assertEqual([s["j"] for s in orig], [s["j"] for s in scl])


if __name__ == "__main__":
    unittest.main()
