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
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (  # noqa: E402
    ALL_SAC2_FORMULATIONS,
    SAC2_F1_INNER_V1REF,
    SAC2_F2_DUAL_DOME35_FAN,
    SAC3_WAVE12_CASCADE,
    evaluate_bar_seq_arc_cascade_v2,
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)

MOD_PATH = ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v2.py"


class TestSeqArcCascadeV2(unittest.TestCase):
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
                ROOT, "KQ.i@CZCE.SH", "5m", limit=5000, contract_id="tianqin:KQ.i@CZCE.SH"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-650:]
        o = np.array([float(b["open"]) for b in bars])
        h = np.array([float(b["high"]) for b in bars])
        l = np.array([float(b["low"]) for b in bars])
        c = np.array([float(b["close"]) for b in bars])

        full_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c)
        for cut in (220, 360, 510, 620):
            sub_ctx = precompute_seq_arc_cascade_v2_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for fm in ALL_SAC2_FORMULATIONS:
                for sd in (1, -1):
                    d_full = scan_seq_arc_cascade_v2_for_side(full_ctx, sd, formulation=fm)
                    d_sub = scan_seq_arc_cascade_v2_for_side(sub_ctx, sd, formulation=fm)
                    np.testing.assert_array_equal(d_full["state"][:cut], d_sub["state"])

        k_const = 1_000_000.0
        mir_ctx = precompute_seq_arc_cascade_v2_context(
            k_const - o, k_const - l, k_const - h, k_const - c
        )
        scl_ctx = precompute_seq_arc_cascade_v2_context(3.25 * o, 3.25 * h, 3.25 * l, 3.25 * c)
        for fm in ALL_SAC2_FORMULATIONS:
            for sd in (1, -1):
                d_orig = scan_seq_arc_cascade_v2_for_side(full_ctx, sd, formulation=fm)
                d_mir = scan_seq_arc_cascade_v2_for_side(mir_ctx, -sd, formulation=fm)
                d_scl = scan_seq_arc_cascade_v2_for_side(scl_ctx, sd, formulation=fm)
                np.testing.assert_array_equal(d_orig["state"], d_mir["state"])
                np.testing.assert_array_equal(d_orig["state"], d_scl["state"])

    def test_s0790_dome35_and_ine_sc_inner_both_hit_while_br_rejects(self) -> None:
        # S-0790: CZCE.SH 5m 1796205000 short (bsr35=13 > bsr20=8, 10-20-35 arc fan)
        bars_sh = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@CZCE.SH", "5m", limit=5000, contract_id="tianqin:KQ.i@CZCE.SH"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-800:]
        t2i_sh = {int(b["time"]): i for i, b in enumerate(bars_sh)}
        ctx_sh = precompute_seq_arc_cascade_v2_context(
            [b["open"] for b in bars_sh],
            [b["high"] for b in bars_sh],
            [b["low"] for b in bars_sh],
            [b["close"] for b in bars_sh],
        )
        j_790 = t2i_sh[1796205000]
        ev_f1 = evaluate_bar_seq_arc_cascade_v2(ctx_sh, j_790, -1, formulation=SAC2_F1_INNER_V1REF)
        ev_f2 = evaluate_bar_seq_arc_cascade_v2(ctx_sh, j_790, -1, formulation=SAC2_F2_DUAL_DOME35_FAN)
        self.assertFalse(ev_f1["is_wave12_cascade"])
        self.assertEqual(ev_f2["state"], SAC3_WAVE12_CASCADE)
        self.assertTrue(ev_f2["is_dome35_branch"])

        # INE.sc 5m both inner-order benchmarks remain exact dj=0 hits
        bars_sc = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@INE.sc", "5m", limit=5000, contract_id="tianqin:KQ.i@INE.sc"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-800:]
        t2i_sc = {int(b["time"]): i for i, b in enumerate(bars_sc)}
        ctx_sc = precompute_seq_arc_cascade_v2_context(
            [b["open"] for b in bars_sc],
            [b["high"] for b in bars_sc],
            [b["low"] for b in bars_sc],
            [b["close"] for b in bars_sc],
        )
        for ts_t in (1796037600, 1796133300):
            ev_sc = evaluate_bar_seq_arc_cascade_v2(ctx_sc, t2i_sc[ts_t], 1, formulation=SAC2_F2_DUAL_DOME35_FAN)
            self.assertTrue(ev_sc["is_wave12_cascade"])
            self.assertTrue(ev_sc["is_inner_branch"])


if __name__ == "__main__":
    unittest.main()
