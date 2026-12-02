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
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (  # noqa: E402
    ALL_WQP2_FORMULATIONS,
    WQP2_F1_FLAT_V1REF,
    WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
    evaluate_bar_wqp_veto_v2,
    precompute_window_queue_pinch_v2_context,
    scan_wqp_veto_v2_for_side,
)

MOD_PATH = ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v2.py"


class TestWindowQueuePinchV2(unittest.TestCase):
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

        full_ctx = precompute_window_queue_pinch_v2_context(o, h, l, c)
        for cut in (200, 350, 500, 620):
            sub_ctx = precompute_window_queue_pinch_v2_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for c_pair in (None, (5, 10), (10, 20), (20, 35)):
                for fm in ALL_WQP2_FORMULATIONS:
                    for sd in (1, -1):
                        d_f = scan_wqp_veto_v2_for_side(full_ctx, sd, carrier_pair=c_pair, formulation=fm)
                        d_s = scan_wqp_veto_v2_for_side(sub_ctx, sd, carrier_pair=c_pair, formulation=fm)
                        np.testing.assert_array_equal(d_f["is_vetoed"][:cut], d_s["is_vetoed"])

        k_const = 1_000_000.0
        mir_ctx = precompute_window_queue_pinch_v2_context(
            k_const - o, k_const - l, k_const - h, k_const - c
        )
        scl_ctx = precompute_window_queue_pinch_v2_context(4.0 * o, 4.0 * h, 4.0 * l, 4.0 * c)
        for c_pair in (None, (5, 10), (10, 20), (20, 35)):
            for fm in ALL_WQP2_FORMULATIONS:
                for sd in (1, -1):
                    d_o = scan_wqp_veto_v2_for_side(full_ctx, sd, carrier_pair=c_pair, formulation=fm)
                    d_m = scan_wqp_veto_v2_for_side(mir_ctx, -sd, carrier_pair=c_pair, formulation=fm)
                    d_x = scan_wqp_veto_v2_for_side(scl_ctx, sd, carrier_pair=c_pair, formulation=fm)
                    np.testing.assert_array_equal(d_o["is_vetoed"], d_m["is_vetoed"])
                    np.testing.assert_array_equal(d_o["is_vetoed"], d_x["is_vetoed"])

    def test_s0790_rescued_both_modes_and_shfe_br_still_vetoed(self) -> None:
        # S-0790: CZCE.SH 5m 1796205000 short -> v1 flat vetoed, v2 unvetoed in BOTH S-curve and micro-turn modes!
        bars_sh = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@CZCE.SH", "5m", limit=5000, contract_id="tianqin:KQ.i@CZCE.SH"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-800:]
        t2i_sh = {int(b["time"]): i for i, b in enumerate(bars_sh)}
        ctx_sh = precompute_window_queue_pinch_v2_context(
            [b["open"] for b in bars_sh],
            [b["high"] for b in bars_sh],
            [b["low"] for b in bars_sh],
            [b["close"] for b in bars_sh],
        )
        j_790 = t2i_sh[1796205000]
        self.assertTrue(
            evaluate_bar_wqp_veto_v2(ctx_sh, j_790, -1, carrier_pair=(5, 10), formulation=WQP2_F1_FLAT_V1REF)["is_vetoed"]
        )
        ev_scurve = evaluate_bar_wqp_veto_v2(
            ctx_sh, j_790, -1, carrier_pair=(5, 10), formulation=WQP2_F2_CARRIER_VIRGIN0_EXEMPT
        )
        ev_micro = evaluate_bar_wqp_veto_v2(
            ctx_sh, j_790, -1, carrier_pair=None, formulation=WQP2_F2_CARRIER_VIRGIN0_EXEMPT
        )
        self.assertFalse(ev_scurve["is_vetoed"])
        self.assertFalse(ev_micro["is_vetoed"])
        self.assertTrue(ev_micro["virgin_exempted"])

        # SHFE.br 10m 1793703000 fake turn (dip_ord == 1) -> STILL vetoed in micro-turn mode!
        bars_br = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@SHFE.br", "10m", limit=5000, contract_id="tianqin:KQ.i@SHFE.br"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-850:]
        t2i_br = {int(b["time"]): i for i, b in enumerate(bars_br)}
        ctx_br = precompute_window_queue_pinch_v2_context(
            [b["open"] for b in bars_br],
            [b["high"] for b in bars_br],
            [b["low"] for b in bars_br],
            [b["close"] for b in bars_br],
        )
        ev_br = evaluate_bar_wqp_veto_v2(
            ctx_br, t2i_br[1793703000], -1, carrier_pair=None, formulation=WQP2_F2_CARRIER_VIRGIN0_EXEMPT
        )
        self.assertTrue(ev_br["is_vetoed"])


if __name__ == "__main__":
    unittest.main()
