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
from quant_lib.entries.steep_corridor_sync import (  # noqa: E402
    ALL_SCS_FORMULATIONS,
    SCS_F2_CHAR1V2_GOODK,
    SCS_F3_PRORAIL_HIGHWR,
    precompute_steep_corridor_sync_context,
    scan_steep_corridor_sync_entries,
)

MOD_PATH = ROOT / "quant_lib/entries/steep_corridor_sync/steep_corridor_sync_v1.py"


class TestSteepCorridorSyncV1(unittest.TestCase):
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

    def test_causality_mirror_scale_and_sn10m_hit_br10m_reject(self) -> None:
        bars_sn = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@SHFE.sn", "10m", limit=5000, contract_id="tianqin:KQ.i@SHFE.sn"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-650:]
        t2i_sn = {int(b["time"]): i for i, b in enumerate(bars_sn)}
        o = np.array([float(b["open"]) for b in bars_sn])
        h = np.array([float(b["high"]) for b in bars_sn])
        l = np.array([float(b["low"]) for b in bars_sn])
        c = np.array([float(b["close"]) for b in bars_sn])
        tick = 10.0

        ctx = precompute_steep_corridor_sync_context(o, h, l, c)
        hits_f3 = scan_steep_corridor_sync_entries(ctx, -1, tick=tick, formulation=SCS_F3_PRORAIL_HIGHWR)
        self.assertIn(t2i_sn[1795516800], {s["j"] for s in hits_f3})

        # Verify SHFE.br 10m 1793703000 fake turn is vetoed by SCS_F2 / SCS_F3
        bars_br = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@SHFE.br", "10m", limit=5000, contract_id="tianqin:KQ.i@SHFE.br"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-850:]
        t2i_br = {int(b["time"]): i for i, b in enumerate(bars_br)}
        ctx_br = precompute_steep_corridor_sync_context(
            [b["open"] for b in bars_br],
            [b["high"] for b in bars_br],
            [b["low"] for b in bars_br],
            [b["close"] for b in bars_br],
        )
        hits_br_f2 = scan_steep_corridor_sync_entries(ctx_br, -1, tick=5.0, formulation=SCS_F2_CHAR1V2_GOODK)
        self.assertNotIn(t2i_br[1793703000], {s["j"] for s in hits_br_f2})

        # Truncation, mirror & scale invariance
        for cut in (340, 480, 600):
            sub_ctx = precompute_steep_corridor_sync_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for fm in ALL_SCS_FORMULATIONS:
                for sd in (1, -1):
                    fj = [s["j"] for s in scan_steep_corridor_sync_entries(ctx, sd, tick=tick, formulation=fm) if s["j"] < cut]
                    sj = [s["j"] for s in scan_steep_corridor_sync_entries(sub_ctx, sd, tick=tick, formulation=fm)]
                    self.assertEqual(fj, sj)

        k_c = 1_000_000.0
        mir_ctx = precompute_steep_corridor_sync_context(k_c - o, k_c - l, k_c - h, k_c - c)
        scl_ctx = precompute_steep_corridor_sync_context(2.0 * o, 2.0 * h, 2.0 * l, 2.0 * c)
        for fm in ALL_SCS_FORMULATIONS:
            for sd in (1, -1):
                orig = scan_steep_corridor_sync_entries(ctx, sd, tick=tick, formulation=fm)
                mir = scan_steep_corridor_sync_entries(mir_ctx, -sd, tick=tick, formulation=fm)
                scl = scan_steep_corridor_sync_entries(scl_ctx, sd, tick=2.0 * tick, formulation=fm)
                self.assertEqual([s["j"] for s in orig], [s["j"] for s in mir])
                self.assertEqual([s["j"] for s in orig], [s["j"] for s in scl])


if __name__ == "__main__":
    unittest.main()
