"""Unit, P0 invariance, causal truncation, disjointness & Gate-1 anchor tests for `in_trend_s_fsm.v1`."""
from __future__ import annotations

import ast
import datetime as dt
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
from quant_lib.regimes.in_trend_s_fsm.v1 import (  # noqa: E402
    STATE_IT3_CONFIRM,
    evaluate_bar_in_trend_s,
    precompute_in_trend_s_context,
    scan_in_trend_s_fsm,
)
from quant_lib.regimes.multi_ma_s_fsm.v1 import DEFAULT_TRIADS, STATE_MS3_S_TURN_CONFIRM  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v2 import precompute_multi_s_v2_context, scan_multi_ma_s_v2_fsm  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v3 import TIER_T1_CORE  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v4 import precompute_multi_s_v4_context, scan_multi_ma_s_v4_fsm  # noqa: E402

_FORBIDDEN_IMPORTS = {"datetime", "time", "zoneinfo", "pytz", "pandas", "requests", "os", "subprocess"}
_FORBIDDEN_IDENTIFIERS = ("max_gap", "calendar", "weekend", "holiday", "tz_offset", "sl_price", "stop_loss")


def _load_bars(symbol: str, tf: str) -> List[Dict[str, Any]]:
    return list(data_adapter.bars(_ROOT, symbol, tf, limit=100000, contract_id=f"tianqin:{symbol}")["bars"])


def _bars_to_arrays(bars: List[Dict[str, Any]]):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class TestInTrendSFsmV1(unittest.TestCase):
    def test_ast_d75_and_zero_pnl_purity(self) -> None:
        path = _ROOT / "quant_lib/regimes/in_trend_s_fsm/v1.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        doc = ast.get_docstring(tree) or ""
        self.assertGreater(len(doc), 40)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], _FORBIDDEN_IMPORTS)
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertNotIn(top, _FORBIDDEN_IMPORTS)
                self.assertNotIn("entries", node.module)
                self.assertNotIn("exits", node.module)
            elif isinstance(node, ast.Name):
                low = node.id.lower()
                for bad in _FORBIDDEN_IDENTIFIERS:
                    self.assertNotIn(bad, low, f"Forbidden identifier {node.id}")

    def test_affine_mirror_and_scale_invariance(self) -> None:
        bars = _load_bars("KQ.i@DCE.jm", "5m")[-1200:]
        o, h, l, c = _bars_to_arrays(bars)
        ctx_o = precompute_in_trend_s_context(o, h, l, c)
        ctx_m = precompute_in_trend_s_context(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c)
        ctx_s = precompute_in_trend_s_context(o * 3.7, h * 3.7, l * 3.7, c * 3.7)

        for tk in DEFAULT_TRIADS:
            fo = scan_in_trend_s_fsm(ctx_o, triad=tk)
            fm = scan_in_trend_s_fsm(ctx_m, triad=tk)
            fs = scan_in_trend_s_fsm(ctx_s, triad=tk)
            for sd in (1, -1):
                for key in ("state", "tier", "defect_mask", "n_ma_pos", "charge_tag"):
                    self.assertTrue(np.array_equal(fo[sd][key], fm[-sd][key]), f"mirror {tk} {sd} {key}")
                    self.assertTrue(np.array_equal(fo[sd][key], fs[sd][key]), f"scale {tk} {sd} {key}")

    def test_strict_causal_truncation(self) -> None:
        bars = _load_bars("KQ.i@DCE.jm", "5m")[-1000:]
        o, h, l, c = _bars_to_arrays(bars)
        n = len(c)
        ctx_full = precompute_in_trend_s_context(o, h, l, c)
        cuts = [max(200, int(n * frac)) for frac in (0.40, 0.50, 0.60, 0.70, 0.78, 0.84, 0.90, 0.94, 0.97, 0.99)]

        for cut in cuts:
            ctx_cut = precompute_in_trend_s_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for tk in DEFAULT_TRIADS:
                ff = scan_in_trend_s_fsm(ctx_full, triad=tk)
                fc = scan_in_trend_s_fsm(ctx_cut, triad=tk)
                for sd in (1, -1):
                    for key in ("state", "tier", "defect_mask", "n_ma_pos"):
                        self.assertTrue(np.array_equal(ff[sd][key][:cut], fc[sd][key]), f"cut={cut} {tk} {sd} {key}")
                    for key in ("pk_gfm", "vm_vs", "vo_vm", "t01_p", "t23_p"):
                        self.assertTrue(
                            np.allclose(ff[sd][key][:cut], fc[sd][key], atol=1e-12, rtol=1e-12, equal_nan=True),
                            f"cut={cut} float {tk} {sd} {key}",
                        )

    def test_strict_zero_overlap_with_v2_and_v4(self) -> None:
        for sym, tf in (("KQ.i@DCE.jm", "5m"), ("KQ.i@GFEX.lc", "10m"), ("KQ.i@DCE.p", "15m")):
            bars = _load_bars(sym, tf)[-1500:]
            o, h, l, c = _bars_to_arrays(bars)
            ctx_it = precompute_in_trend_s_context(o, h, l, c)
            ctx_v2 = precompute_multi_s_v2_context(o, h, l, c)
            ctx_v4 = precompute_multi_s_v4_context(o, h, l, c)
            for tk in DEFAULT_TRIADS:
                it = scan_in_trend_s_fsm(ctx_it, tk)
                v2 = scan_multi_ma_s_v2_fsm(ctx_v2, tk)
                v4 = scan_multi_ma_s_v4_fsm(ctx_v4, tk)
                for sd in (1, -1):
                    it_mask = it[sd]["state"] == STATE_IT3_CONFIRM
                    v2_mask = v2[sd]["state"] == STATE_MS3_S_TURN_CONFIRM
                    v4_mask = v4[sd]["state"] == STATE_MS3_S_TURN_CONFIRM
                    self.assertEqual(int(np.sum(it_mask & v2_mask)), 0, f"Overlap vs v2: {sym} {tf} {tk} {sd}")
                    self.assertEqual(int(np.sum(it_mask & v4_mask)), 0, f"Overlap vs v4: {sym} {tf} {tk} {sd}")

    def test_gate1_positive_and_hard_negatives(self) -> None:
        # Positive: KQ.i@DCE.jm 5m 2026-11-24 22:55 (5_10_20 long) -> IT3_IN_TREND_CONFIRM & T1_CORE
        bs_jm5 = _load_bars("KQ.i@DCE.jm", "5m")[-800:]
        ts_jm5 = np.array([int(b["time"]) for b in bs_jm5], dtype=np.int64)
        t_pos = int(dt.datetime.strptime("2026-11-24 22:55", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
        j_pos = int(np.argmin(np.abs(ts_jm5 - t_pos)))
        ctx_jm5 = precompute_in_trend_s_context(*_bars_to_arrays(bs_jm5))
        info = evaluate_bar_in_trend_s(ctx_jm5, j_pos, side=1, triad="5_10_20")
        self.assertEqual(info["state_code"], STATE_IT3_CONFIRM, info)
        self.assertEqual(info["tier_code"], TIER_T1_CORE, info)

        # Hard negative 1: KQ.i@DCE.jm 3m 2026-11-26 09:30 (5_10_20 long premature) -> blocked
        bs_jm3 = _load_bars("KQ.i@DCE.jm", "3m")[-500:]
        ts_jm3 = np.array([int(b["time"]) for b in bs_jm3], dtype=np.int64)
        t_hn1 = int(dt.datetime.strptime("2026-11-26 09:30", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
        j_hn1 = int(np.argmin(np.abs(ts_jm3 - t_hn1)))
        ctx_jm3 = precompute_in_trend_s_context(*_bars_to_arrays(bs_jm3))
        info_hn1 = evaluate_bar_in_trend_s(ctx_jm3, j_hn1, side=1, triad="5_10_20")
        self.assertEqual(info_hn1["state_code"], 0, info_hn1)

        # Hard negative 2: KQ.i@GFEX.lc 10m 2026-11-25 13:30 (10_20_35 short L-stall) -> blocked
        bs_lc10 = _load_bars("KQ.i@GFEX.lc", "10m")[-500:]
        ts_lc10 = np.array([int(b["time"]) for b in bs_lc10], dtype=np.int64)
        t_hn2 = int(dt.datetime.strptime("2026-11-25 13:30", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
        j_hn2 = int(np.argmin(np.abs(ts_lc10 - t_hn2)))
        ctx_lc10 = precompute_in_trend_s_context(*_bars_to_arrays(bs_lc10))
        info_hn2 = evaluate_bar_in_trend_s(ctx_lc10, j_hn2, side=-1, triad="10_20_35")
        self.assertEqual(info_hn2["state_code"], 0, info_hn2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
