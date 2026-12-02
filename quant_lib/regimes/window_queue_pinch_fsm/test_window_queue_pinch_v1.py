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
from quant_lib.regimes.window_queue_pinch_fsm import (  # noqa: E402
    ALL_WQP_FORMULATIONS,
    ALL_WQP_PAIRS,
    PAIR_5_10,
    PAIR_10_20,
    WQP3_PINCH_EXHAUSTED,
    WQP_F1_REALIZED_WOBBLE,
    WQP_F2_QUEUE_PINCH_CHAR1V2,
    evaluate_bar_window_queue_pinch,
    precompute_window_queue_pinch_context,
    scan_window_queue_pinch_for_side,
)

MOD_PATH = ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v1.py"


class TestWindowQueuePinchV1(unittest.TestCase):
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
                ROOT, "KQ.i@SHFE.br", "10m", limit=5000, contract_id="tianqin:KQ.i@SHFE.br"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-600:]
        o = np.array([float(b["open"]) for b in bars])
        h = np.array([float(b["high"]) for b in bars])
        l = np.array([float(b["low"]) for b in bars])
        c = np.array([float(b["close"]) for b in bars])

        full_ctx = precompute_window_queue_pinch_context(o, h, l, c)
        for cut in (180, 300, 440, 560):
            sub_ctx = precompute_window_queue_pinch_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for pr in ALL_WQP_PAIRS:
                for fm in ALL_WQP_FORMULATIONS:
                    for sd in (1, -1):
                        d_full = scan_window_queue_pinch_for_side(full_ctx, sd, pair=pr, formulation=fm)
                        d_sub = scan_window_queue_pinch_for_side(sub_ctx, sd, pair=pr, formulation=fm)
                        np.testing.assert_array_equal(d_full["state"][:cut], d_sub["state"])

        k_const = 1_000_000.0
        mir_ctx = precompute_window_queue_pinch_context(
            k_const - o, k_const - l, k_const - h, k_const - c
        )
        scl_ctx = precompute_window_queue_pinch_context(4.0 * o, 4.0 * h, 4.0 * l, 4.0 * c)
        for pr in ALL_WQP_PAIRS:
            for fm in ALL_WQP_FORMULATIONS:
                for sd in (1, -1):
                    d_orig = scan_window_queue_pinch_for_side(full_ctx, sd, pair=pr, formulation=fm)
                    d_mir = scan_window_queue_pinch_for_side(mir_ctx, -sd, pair=pr, formulation=fm)
                    d_scl = scan_window_queue_pinch_for_side(scl_ctx, sd, pair=pr, formulation=fm)
                    np.testing.assert_array_equal(d_orig["state"], d_mir["state"])
                    np.testing.assert_array_equal(d_orig["state"], d_scl["state"])

    def test_shfe_br_fake_turn_caught_and_fresh_winners_unblocked(self) -> None:
        bars_br = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@SHFE.br", "10m", limit=5000, contract_id="tianqin:KQ.i@SHFE.br"
            )["bars"],
            key=lambda b: int(b["time"]),
        )
        t2i_br = {int(b["time"]): i for i, b in enumerate(bars_br)}
        ctx_br = precompute_window_queue_pinch_context(
            [b["open"] for b in bars_br],
            [b["high"] for b in bars_br],
            [b["low"] for b in bars_br],
            [b["close"] for b in bars_br],
        )
        j_br = t2i_br[1793703000]
        ev_f1 = evaluate_bar_window_queue_pinch(ctx_br, j_br, -1, pair=PAIR_5_10, formulation=WQP_F1_REALIZED_WOBBLE)
        ev_f2 = evaluate_bar_window_queue_pinch(ctx_br, j_br, -1, pair=PAIR_5_10, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2)
        self.assertFalse(ev_f1["is_exhausted"])
        self.assertEqual(ev_f2["state"], WQP3_PINCH_EXHAUSTED)
        self.assertTrue(ev_f2["is_exhausted"])

        for sym, tf, ts_w, sgn in [
            ("KQ.i@INE.sc", "5m", 1796133300, 1),
            ("KQ.i@INE.sc", "5m", 1796037600, 1),
            ("KQ.i@SHFE.sn", "10m", 1795516800, -1),
        ]:
            bars_w = sorted(
                data_adapter.bars(ROOT, sym, tf, limit=5000, contract_id=f"tianqin:{sym}")["bars"],
                key=lambda b: int(b["time"]),
            )
            t2i_w = {int(b["time"]): i for i, b in enumerate(bars_w)}
            ctx_w = precompute_window_queue_pinch_context(
                [b["open"] for b in bars_w],
                [b["high"] for b in bars_w],
                [b["low"] for b in bars_w],
                [b["close"] for b in bars_w],
            )
            jw = t2i_w[ts_w]
            for pr in (PAIR_5_10, PAIR_10_20):
                ev = evaluate_bar_window_queue_pinch(ctx_w, jw, sgn, pair=pr, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2)
                self.assertFalse(ev["is_exhausted"], f"{sym} {tf} {ts_w} {pr} falsely exhausted")


if __name__ == "__main__":
    unittest.main()
