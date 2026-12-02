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
from quant_lib.regimes.seq_arc_cascade_fsm import (  # noqa: E402
    ALL_SAC_FORMULATIONS,
    SAC3_WAVE12_CASCADE,
    SAC_F2_ORDERED_FAN_NOCOIL,
    SAC_F3_FOURLINE_WITH60,
    evaluate_bar_seq_arc_cascade,
    precompute_seq_arc_cascade_context,
    scan_seq_arc_cascade_for_side,
)

MOD_PATH = ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v1.py"


class TestSeqArcCascadeV1(unittest.TestCase):
    def test_ast_purity_and_zero_forbidden_imports(self) -> None:
        src = MOD_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names]
                mod = getattr(node, "module", "") or ""
                for bad in ("pandas", "datetime", "quant_lib.entries", "quant_lib.exits"):
                    self.assertNotIn(bad, mod)
                    for nm in names:
                        self.assertNotIn(bad, nm)

    def test_causal_truncation_mirror_and_scale_invariance(self) -> None:
        bars = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@INE.sc", "5m", limit=5000, contract_id="tianqin:KQ.i@INE.sc"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-600:]
        o = np.array([float(b["open"]) for b in bars])
        h = np.array([float(b["high"]) for b in bars])
        l = np.array([float(b["low"]) for b in bars])
        c = np.array([float(b["close"]) for b in bars])

        full_ctx = precompute_seq_arc_cascade_context(o, h, l, c)
        for cut in (220, 310, 455, 540):
            sub_ctx = precompute_seq_arc_cascade_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for fm in ALL_SAC_FORMULATIONS:
                for sd in (1, -1):
                    d_full = scan_seq_arc_cascade_for_side(full_ctx, sd, formulation=fm)
                    d_sub = scan_seq_arc_cascade_for_side(sub_ctx, sd, formulation=fm)
                    np.testing.assert_array_equal(d_full["state"][:cut], d_sub["state"])

        k_const = 1_000_000.0
        mir_ctx = precompute_seq_arc_cascade_context(
            k_const - o, k_const - l, k_const - h, k_const - c
        )
        scl_ctx = precompute_seq_arc_cascade_context(3.25 * o, 3.25 * h, 3.25 * l, 3.25 * c)
        for fm in ALL_SAC_FORMULATIONS:
            for sd in (1, -1):
                d_orig = scan_seq_arc_cascade_for_side(full_ctx, sd, formulation=fm)
                d_mir = scan_seq_arc_cascade_for_side(mir_ctx, -sd, formulation=fm)
                d_scl = scan_seq_arc_cascade_for_side(scl_ctx, sd, formulation=fm)
                np.testing.assert_array_equal(d_orig["state"], d_mir["state"])
                np.testing.assert_array_equal(d_orig["state"], d_scl["state"])

    def test_ine_sc_5m_both_real_benchmarks_hit_dj0(self) -> None:
        bars = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@INE.sc", "5m", limit=5000, contract_id="tianqin:KQ.i@INE.sc"
            )["bars"],
            key=lambda b: int(b["time"]),
        )
        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        o = [float(b["open"]) for b in bars]
        h = [float(b["high"]) for b in bars]
        l = [float(b["low"]) for b in bars]
        c = [float(b["close"]) for b in bars]
        ctx = precompute_seq_arc_cascade_context(o, h, l, c)

        for ts_target in (1796037600, 1796133300):
            j = t2i[ts_target]
            for fm in (SAC_F2_ORDERED_FAN_NOCOIL, SAC_F3_FOURLINE_WITH60):
                ev_bull = evaluate_bar_seq_arc_cascade(ctx, j, 1, formulation=fm)
                ev_bear = evaluate_bar_seq_arc_cascade(ctx, j, -1, formulation=fm)
                self.assertEqual(ev_bull["state"], SAC3_WAVE12_CASCADE)
                self.assertTrue(ev_bull["is_wave12_cascade"])
                self.assertFalse(ev_bear["is_wave12_cascade"])


if __name__ == "__main__":
    unittest.main()
