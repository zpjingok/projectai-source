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
from quant_lib.entries.s_curve.scurve_evo3_v2 import (  # noqa: E402
    ALL_EVO3_V2_FORMULATIONS,
    EVO3_V2_F3_SHIELDED_HIGHWR,
    precompute_scurve_evo3_v2_context,
    scan_scurve_evo3_v2_entries,
)

MOD_PATH = ROOT / "quant_lib/entries/s_curve/scurve_evo3_v2.py"


class TestSCurveEvo3V2(unittest.TestCase):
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

    def test_s0790_f3_exact_dj0_rescue_and_invariants(self) -> None:
        bars_sh = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@CZCE.SH", "5m", limit=5000, contract_id="tianqin:KQ.i@CZCE.SH"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-650:]
        t2i = {int(b["time"]): i for i, b in enumerate(bars_sh)}
        o = np.array([float(b["open"]) for b in bars_sh])
        h = np.array([float(b["high"]) for b in bars_sh])
        l = np.array([float(b["low"]) for b in bars_sh])
        c = np.array([float(b["close"]) for b in bars_sh])
        tick = 1.0

        ctx = precompute_scurve_evo3_v2_context(o, h, l, c)
        j_790 = t2i[1796205000]
        hits_f3 = scan_scurve_evo3_v2_entries(
            ctx, -1, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=10.0
        )
        hit_map = {s["j"]: s for s in hits_f3}
        self.assertIn(j_790, hit_map)
        self.assertEqual(hit_map[j_790]["entry_p"], 1594.0)
        self.assertEqual(hit_map[j_790]["scale"], "5_10")

        for cut in (280, 440, 600):
            sub_ctx = precompute_scurve_evo3_v2_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for fm in ALL_EVO3_V2_FORMULATIONS:
                for sd in (1, -1):
                    fj = [s["j"] for s in scan_scurve_evo3_v2_entries(ctx, sd, tick=tick, formulation=fm) if s["j"] < cut]
                    sj = [s["j"] for s in scan_scurve_evo3_v2_entries(sub_ctx, sd, tick=tick, formulation=fm)]
                    self.assertEqual(fj, sj)

        k_c = 1_000_000.0
        mir_ctx = precompute_scurve_evo3_v2_context(k_c - o, k_c - l, k_c - h, k_c - c)
        scl_ctx = precompute_scurve_evo3_v2_context(1.75 * o, 1.75 * h, 1.75 * l, 1.75 * c)
        for fm in ALL_EVO3_V2_FORMULATIONS:
            for sd in (1, -1):
                orig = scan_scurve_evo3_v2_entries(ctx, sd, tick=tick, formulation=fm)
                mir = scan_scurve_evo3_v2_entries(mir_ctx, -sd, tick=tick, formulation=fm)
                scl = scan_scurve_evo3_v2_entries(scl_ctx, sd, tick=1.75 * tick, formulation=fm)
                self.assertEqual([s["j"] for s in orig], [s["j"] for s in mir])
                self.assertEqual([s["j"] for s in orig], [s["j"] for s in scl])


if __name__ == "__main__":
    unittest.main()
