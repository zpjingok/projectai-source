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
from quant_lib.entries.s_curve.scurve_evo3_v1 import (  # noqa: E402
    ALL_EVO3_FORMULATIONS,
    EVO3_F1_TWOMA_GOODK,
    EVO3_F2_C2_NOCOIL,
    precompute_scurve_evo3_context,
    scan_scurve_evo3_entries,
)

MOD_PATH = ROOT / "quant_lib/entries/s_curve/scurve_evo3_v1.py"


class TestSCurveEvo3V1(unittest.TestCase):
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

    def test_causality_mirror_scale_and_sn60m_s0787_rescue(self) -> None:
        bars_sn = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@SHFE.sn", "60m", limit=3000, contract_id="tianqin:KQ.i@SHFE.sn"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-500:]
        t2i = {int(b["time"]): i for i, b in enumerate(bars_sn)}
        o = np.array([float(b["open"]) for b in bars_sn])
        h = np.array([float(b["high"]) for b in bars_sn])
        l = np.array([float(b["low"]) for b in bars_sn])
        c = np.array([float(b["close"]) for b in bars_sn])
        tick = 10.0

        ctx = precompute_scurve_evo3_context(o, h, l, c)
        # S-0787 (SHFE.sn 60m 1795770000 long) was missed by Evo2_v2 & V3 due to tight-waist abort!
        j_787 = t2i[1795770000]
        hits_f1 = scan_scurve_evo3_entries(ctx, 1, tick=tick, formulation=EVO3_F1_TWOMA_GOODK)
        hits_f2 = scan_scurve_evo3_entries(ctx, 1, tick=tick, formulation=EVO3_F2_C2_NOCOIL)
        self.assertTrue(any(abs(s["j"] - j_787) <= 1 for s in hits_f1))
        self.assertTrue(any(abs(s["j"] - j_787) <= 1 for s in hits_f2))

        for cut in (260, 380, 460):
            sub_ctx = precompute_scurve_evo3_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for fm in ALL_EVO3_FORMULATIONS:
                for sd in (1, -1):
                    fj = [s["j"] for s in scan_scurve_evo3_entries(ctx, sd, tick=tick, formulation=fm) if s["j"] < cut]
                    sj = [s["j"] for s in scan_scurve_evo3_entries(sub_ctx, sd, tick=tick, formulation=fm)]
                    self.assertEqual(fj, sj)

        k_c = 1_000_000.0
        mir_ctx = precompute_scurve_evo3_context(k_c - o, k_c - l, k_c - h, k_c - c)
        scl_ctx = precompute_scurve_evo3_context(1.75 * o, 1.75 * h, 1.75 * l, 1.75 * c)
        for fm in ALL_EVO3_FORMULATIONS:
            for sd in (1, -1):
                orig = scan_scurve_evo3_entries(ctx, sd, tick=tick, formulation=fm)
                mir = scan_scurve_evo3_entries(mir_ctx, -sd, tick=tick, formulation=fm)
                scl = scan_scurve_evo3_entries(scl_ctx, sd, tick=1.75 * tick, formulation=fm)
                self.assertEqual([s["j"] for s in orig], [s["j"] for s in mir])
                self.assertEqual([s["j"] for s in orig], [s["j"] for s in scl])


if __name__ == "__main__":
    unittest.main()
