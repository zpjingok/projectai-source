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
from quant_lib.regimes.trend_youth_vigor_fsm import (  # noqa: E402
    ALL_TYV_FORMULATIONS,
    ALL_TYV_SCALES,
    POOL_20_35_50,
    POOL_35_50_60,
    TYV2_YOUTH_VIGOR,
    TYV_F2_YOUTHDIP1_VIGOR,
    evaluate_bar_trend_youth_vigor,
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
)

MOD_PATH = ROOT / "quant_lib/regimes/trend_youth_vigor_fsm/trend_youth_vigor_v1.py"


class TestTrendYouthVigorV1(unittest.TestCase):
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

        full_ctx = precompute_trend_youth_vigor_context(o, h, l, c)
        for cut in (200, 320, 460, 550):
            sub_ctx = precompute_trend_youth_vigor_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for sc in ALL_TYV_SCALES:
                for fm in ALL_TYV_FORMULATIONS:
                    for sd in (1, -1):
                        d_full = scan_trend_youth_vigor_for_side(full_ctx, sd, scale=sc, formulation=fm)
                        d_sub = scan_trend_youth_vigor_for_side(sub_ctx, sd, scale=sc, formulation=fm)
                        np.testing.assert_array_equal(d_full["state"][:cut], d_sub["state"])
                        np.testing.assert_array_equal(d_full["dip_ord"][:cut], d_sub["dip_ord"])

        k_const = 1_000_000.0
        mir_ctx = precompute_trend_youth_vigor_context(
            k_const - o, k_const - l, k_const - h, k_const - c
        )
        scl_ctx = precompute_trend_youth_vigor_context(2.75 * o, 2.75 * h, 2.75 * l, 2.75 * c)
        for sc in ALL_TYV_SCALES:
            for fm in ALL_TYV_FORMULATIONS:
                for sd in (1, -1):
                    d_orig = scan_trend_youth_vigor_for_side(full_ctx, sd, scale=sc, formulation=fm)
                    d_mir = scan_trend_youth_vigor_for_side(mir_ctx, -sd, scale=sc, formulation=fm)
                    d_scl = scan_trend_youth_vigor_for_side(scl_ctx, sd, scale=sc, formulation=fm)
                    np.testing.assert_array_equal(d_orig["state"], d_mir["state"])
                    np.testing.assert_array_equal(d_orig["state"], d_scl["state"])

    def test_real_benchmarks_hit_youth_vigor(self) -> None:
        bars_sc = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@INE.sc", "5m", limit=5000, contract_id="tianqin:KQ.i@INE.sc"
            )["bars"],
            key=lambda b: int(b["time"]),
        )
        t2i_sc = {int(b["time"]): i for i, b in enumerate(bars_sc)}
        ctx_sc = precompute_trend_youth_vigor_context(
            [b["open"] for b in bars_sc],
            [b["high"] for b in bars_sc],
            [b["low"] for b in bars_sc],
            [b["close"] for b in bars_sc],
        )
        j_nr = t2i_sc[1796037600]
        ev_2035 = evaluate_bar_trend_youth_vigor(
            ctx_sc, j_nr, 1, scale=POOL_20_35_50, formulation=TYV_F2_YOUTHDIP1_VIGOR
        )
        ev_3550 = evaluate_bar_trend_youth_vigor(
            ctx_sc, j_nr, 1, scale=POOL_35_50_60, formulation=TYV_F2_YOUTHDIP1_VIGOR
        )
        self.assertEqual(ev_2035["state"], TYV2_YOUTH_VIGOR)
        self.assertEqual(ev_3550["state"], TYV2_YOUTH_VIGOR)
        self.assertLessEqual(ev_3550["dip_ord"], 1)

        ev_bear = evaluate_bar_trend_youth_vigor(
            ctx_sc, j_nr, -1, scale=POOL_35_50_60, formulation=TYV_F2_YOUTHDIP1_VIGOR
        )
        self.assertFalse(ev_bear["is_youth_vigor"])


if __name__ == "__main__":
    unittest.main()
