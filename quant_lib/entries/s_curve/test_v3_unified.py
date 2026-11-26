"""Unit, P0 invariance, and S-0744/S-0746 regression tests for `v3_unified.py`."""
from __future__ import annotations

import ast
import pathlib
import sys
import unittest
from typing import Any, Dict, List

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.entries.s_curve.v3_unified import (  # noqa: E402
    TRIADS,
    VARIANTS,
    scan_v3_unified,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402

_V3_PATH = _ROOT / "quant_lib/entries/s_curve/v3_unified.py"
_FORBIDDEN_IMPORTS = {"datetime", "time", "zoneinfo", "pytz", "pandas", "requests", "os", "subprocess"}
_FORBIDDEN_IDENTIFIERS = ("max_gap", "calendar", "weekend", "holiday", "tz_offset")


def _load_bars(symbol: str, tf: str, cid: str) -> List[Dict[str, Any]]:
    res = data_adapter.bars(_ROOT, symbol, tf, limit=0, contract_id=cid)
    return list(res["bars"])


def _to_ohlc(bars: List[Dict[str, Any]]):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class TestV3Unified(unittest.TestCase):
    def test_ast_zero_pandas_and_zero_calendar_d75(self) -> None:
        src = _V3_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src)
        doc = ast.get_docstring(tree) or ""
        self.assertGreater(len(doc), 150)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], _FORBIDDEN_IMPORTS)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], _FORBIDDEN_IMPORTS)
            elif isinstance(node, ast.Name):
                low = node.id.lower()
                for bad in _FORBIDDEN_IDENTIFIERS:
                    self.assertNotIn(bad, low, f"Forbidden identifier {node.id}")

    def test_10_cut_causal_truncation_invariance(self) -> None:
        bars = _load_bars("KQ.i@CZCE.OI", "30m", "tianqin:KQ.i@CZCE.OI")[-1200:]
        o, h, l, c = _to_ohlc(bars)
        ctx_full = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
        cuts = np.linspace(300, len(bars) - 20, 10, dtype=int)
        for sk in TRIADS:
            for var in VARIANTS:
                full = scan_v3_unified(ctx_full, sk, variant=var)
                for cut in cuts:
                    ctx_cut = precompute_ma_primitives_context(
                        o[: cut + 1], h[: cut + 1], l[: cut + 1], c[: cut + 1], periods=(5, 10, 20, 35, 60)
                    )
                    got = [(e["j"], e["side"], e["t_pk"], e["i_min"]) for e in scan_v3_unified(ctx_cut, sk, variant=var)]
                    exp = [(e["j"], e["side"], e["t_pk"], e["i_min"]) for e in full if e["j"] <= cut]
                    self.assertEqual(got, exp, f"Truncation mismatch sk={sk} var={var} cut={cut}")

    def test_affine_mirror_and_scale_invariance(self) -> None:
        bars = _load_bars("KQ.i@SHFE.ru", "10m", "tianqin:KQ.i@SHFE.ru")[-1200:]
        o, h, l, c = _to_ohlc(bars)
        K = 1e9
        scale = 3.7
        ctx_o = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
        ctx_m = precompute_ma_primitives_context(K - o, K - l, K - h, K - c, periods=(5, 10, 20, 35, 60))
        ctx_s = precompute_ma_primitives_context(o * scale, h * scale, l * scale, c * scale, periods=(5, 10, 20, 35, 60))

        for sk in TRIADS:
            for var in VARIANTS:
                ev_o = [(e["j"], e["side"], e["t_pk"], e["i_min"]) for e in scan_v3_unified(ctx_o, sk, variant=var)]
                ev_m = sorted(
                    [(e["j"], -e["side"], e["t_pk"], e["i_min"]) for e in scan_v3_unified(ctx_m, sk, variant=var)],
                    key=lambda x: (x[0], -x[1]),
                )
                ev_s = [(e["j"], e["side"], e["t_pk"], e["i_min"]) for e in scan_v3_unified(ctx_s, sk, variant=var)]
                self.assertEqual(ev_o, ev_m, f"Mirror mismatch sk={sk} var={var}")
                self.assertEqual(ev_o, ev_s, f"Scale mismatch sk={sk} var={var}")

    def test_s0744_and_s0746_regression(self) -> None:
        cases = [
            ("S-0744", "KQ.i@CZCE.OI", "tianqin:KQ.i@CZCE.OI", 1795467780, -1, (0, 1)),
            ("S-0746", "KQ.i@CFFEX.IM", "tianqin:KQ.i@CFFEX.IM", 1795606020, -1, (0, 1)),
        ]
        for label, sym, cid, jt, side, allowed_dj in cases:
            bars = _load_bars(sym, "3m", cid)
            times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            j0 = int(np.where(times == jt)[0][0])
            off = max(0, j0 - 500)
            sub = bars[off : j0 + 30]
            j0_sub = j0 - off
            o, h, l, c = _to_ohlc(sub)
            ctx = precompute_ma_primitives_context(o, h, l, c, periods=(10, 20, 35))
            for var in VARIANTS:
                hits = scan_v3_unified(ctx, "10_20_35", variant=var, side=side)
                djs = [int(e["j"]) - j0_sub for e in hits if abs(int(e["j"]) - j0_sub) <= 2]
                self.assertTrue(
                    any(dj in allowed_dj for dj in djs),
                    f"{label} missed by {var}: hits near j0={djs}",
                )


if __name__ == "__main__":
    unittest.main()
