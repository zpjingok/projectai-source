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
from quant_lib.entries.inflight_curv_rainbow.inflight_curv_rainbow_v2 import (  # noqa: E402
    ALL_ICR_V2_FORMULATIONS,
    ICR_V2_F3_SHIELDED_HIGHWR,
    precompute_inflight_curv_rainbow_v2_context,
    scan_inflight_curv_rainbow_v2_entries,
)

MOD_PATH = ROOT / "quant_lib/entries/inflight_curv_rainbow/inflight_curv_rainbow_v2.py"


class TestInflightCurvRainbowV2(unittest.TestCase):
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

    def test_s0790_and_ine_sc_hit_while_br_rejects_and_invariants_hold(self) -> None:
        # S-0790: CZCE.SH 5m 1796205000 short
        bars_sh = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@CZCE.SH", "5m", limit=5000, contract_id="tianqin:KQ.i@CZCE.SH"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-650:]
        t2i_sh = {int(b["time"]): i for i, b in enumerate(bars_sh)}
        o = np.array([float(b["open"]) for b in bars_sh])
        h = np.array([float(b["high"]) for b in bars_sh])
        l = np.array([float(b["low"]) for b in bars_sh])
        c = np.array([float(b["close"]) for b in bars_sh])
        ctx_sh = precompute_inflight_curv_rainbow_v2_context(o, h, l, c)
        hits_sh = scan_inflight_curv_rainbow_v2_entries(
            ctx_sh, -1, tick=1.0, formulation=ICR_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=8.0
        )
        self.assertIn(t2i_sh[1796205000], {s["j"] for s in hits_sh})

        # SHFE.br 10m 1793703000 fake turn rejected
        bars_br = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@SHFE.br", "10m", limit=5000, contract_id="tianqin:KQ.i@SHFE.br"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-850:]
        t2i_br = {int(b["time"]): i for i, b in enumerate(bars_br)}
        ctx_br = precompute_inflight_curv_rainbow_v2_context(
            [b["open"] for b in bars_br],
            [b["high"] for b in bars_br],
            [b["low"] for b in bars_br],
            [b["close"] for b in bars_br],
        )
        hits_br = scan_inflight_curv_rainbow_v2_entries(
            ctx_br, -1, tick=5.0, formulation=ICR_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=8.0
        )
        self.assertNotIn(t2i_br[1793703000], {s["j"] for s in hits_br})

        # Truncation, mirror & scale invariance
        for cut in (280, 460, 600):
            sub_ctx = precompute_inflight_curv_rainbow_v2_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for fm in ALL_ICR_V2_FORMULATIONS:
                for sd in (1, -1):
                    fj = [s["j"] for s in scan_inflight_curv_rainbow_v2_entries(ctx_sh, sd, tick=1.0, formulation=fm) if s["j"] < cut]
                    sj = [s["j"] for s in scan_inflight_curv_rainbow_v2_entries(sub_ctx, sd, tick=1.0, formulation=fm)]
                    self.assertEqual(fj, sj)

        k_c = 100_000.0
        mir_ctx = precompute_inflight_curv_rainbow_v2_context(k_c - o, k_c - l, k_c - h, k_c - c)
        scl_ctx = precompute_inflight_curv_rainbow_v2_context(2.5 * o, 2.5 * h, 2.5 * l, 2.5 * c)
        for fm in ALL_ICR_V2_FORMULATIONS:
            for sd in (1, -1):
                orig = scan_inflight_curv_rainbow_v2_entries(ctx_sh, sd, tick=1.0, formulation=fm)
                mir = scan_inflight_curv_rainbow_v2_entries(mir_ctx, -sd, tick=1.0, formulation=fm)
                scl = scan_inflight_curv_rainbow_v2_entries(scl_ctx, sd, tick=2.5, formulation=fm)
                self.assertEqual([s["j"] for s in orig], [s["j"] for s in mir])
                self.assertEqual([s["j"] for s in orig], [s["j"] for s in scl])


if __name__ == "__main__":
    unittest.main()
