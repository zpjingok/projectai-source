"""Unit, P0 invariance, causal truncation, Gate-1 anchor & wrapper tests for `ma_puff_shrink_fsm.v1`."""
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
from quant_lib.regimes.ma_puff_shrink_fsm.v1 import (  # noqa: E402
    DEFAULT_PAIRS,
    PB1_HEALTHY_EXPAND,
    PB3_WEDGE_CHOP_EXHAUST,
    PB4_STALL_NO_NEW_HIGH,
    PS1_EXPANDING,
    PS3_DEEP_SHRINK,
    PS4_MULTI_SHRINK,
    evaluate_bar_ma_puff_shrink,
    make_regime_gate,
    precompute_ma_puff_shrink_context,
    scan_ma_puff_shrink_fsm,
)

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


class TestMaPuffShrinkFsmV1(unittest.TestCase):
    def test_ast_d75_and_zero_pnl_purity(self) -> None:
        path = _ROOT / "quant_lib/regimes/ma_puff_shrink_fsm/v1.py"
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
        bars = _load_bars("KQ.i@CZCE.SH", "10m")[-1200:]
        o, h, l, c = _bars_to_arrays(bars)
        ctx_o = precompute_ma_puff_shrink_context(o, h, l, c)
        ctx_m = precompute_ma_puff_shrink_context(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c)
        ctx_s = precompute_ma_puff_shrink_context(o * 3.7, h * 3.7, l * 3.7, c * 3.7)

        for pair in DEFAULT_PAIRS:
            fo = scan_ma_puff_shrink_fsm(ctx_o, pair=pair)
            fm = scan_ma_puff_shrink_fsm(ctx_m, pair=pair)
            fs = scan_ma_puff_shrink_fsm(ctx_s, pair=pair)
            for sd in (1, -1):
                for key in ("state_a", "state_b", "phase", "n_confirmed", "shrink_streak", "new_high_on_last"):
                    self.assertTrue(np.array_equal(fo[sd][key], fm[-sd][key]), f"mirror {pair} {sd} {key}")
                    self.assertTrue(np.array_equal(fo[sd][key], fs[sd][key]), f"scale {pair} {sd} {key}")
                for key in ("pk_ratio", "area_ratio"):
                    self.assertTrue(
                        np.allclose(fo[sd][key], fm[-sd][key], atol=1e-12, rtol=1e-12, equal_nan=True),
                        f"mirror float {pair} {sd} {key}",
                    )
                    self.assertTrue(
                        np.allclose(fo[sd][key], fs[sd][key], atol=1e-12, rtol=1e-12, equal_nan=True),
                        f"scale float {pair} {sd} {key}",
                    )

        ctx0 = precompute_ma_puff_shrink_context([], [], [], [])
        r0 = scan_ma_puff_shrink_fsm(ctx0, pair=(5, 10))
        self.assertEqual(len(r0[1]["state_a"]), 0)

    def test_strict_causal_truncation(self) -> None:
        bars = _load_bars("KQ.i@CZCE.SH", "10m")[-1000:]
        o, h, l, c = _bars_to_arrays(bars)
        n = len(c)
        ctx_full = precompute_ma_puff_shrink_context(o, h, l, c)
        cuts = [max(200, int(n * frac)) for frac in (0.40, 0.50, 0.60, 0.70, 0.78, 0.84, 0.90, 0.94, 0.97, 0.99)]

        for cut in cuts:
            ctx_cut = precompute_ma_puff_shrink_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for pair in DEFAULT_PAIRS:
                ff = scan_ma_puff_shrink_fsm(ctx_full, pair=pair)
                fc = scan_ma_puff_shrink_fsm(ctx_cut, pair=pair)
                for sd in (1, -1):
                    for key in ("state_a", "state_b", "phase", "n_confirmed", "shrink_streak", "new_high_on_last"):
                        self.assertTrue(np.array_equal(ff[sd][key][:cut], fc[sd][key]), f"cut={cut} {pair} {sd} {key}")
                    for key in ("pk_ratio", "area_ratio"):
                        self.assertTrue(
                            np.allclose(ff[sd][key][:cut], fc[sd][key], atol=1e-12, rtol=1e-12, equal_nan=True),
                            f"cut={cut} float {pair} {sd} {key}",
                        )

    def test_gate1_anchors(self) -> None:
        def _eval_at(sym: str, tf: str, utc_str: str, side: int) -> Dict[str, Any]:
            bs = _load_bars(sym, tf)
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            target = int(dt.datetime.strptime(utc_str, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
            j_glob = int(np.argmin(np.abs(ts - target)))
            self.assertEqual(int(ts[j_glob]), target, f"Missing exact bar {sym} {tf} {utc_str}")
            off = max(0, j_glob - 800)
            sub = bs[off : j_glob + 1]
            ctx = precompute_ma_puff_shrink_context(*_bars_to_arrays(sub))
            return evaluate_bar_ma_puff_shrink(ctx, j_glob - off, side=side, pair=(5, 10))

        # 1. SH 10m 2026-11-25 14:00 long -> PS4_MULTI_SHRINK & PB3_WEDGE_CHOP_EXHAUST
        s_sh10 = _eval_at("KQ.i@CZCE.SH", "10m", "2026-11-25 14:00", 1)
        self.assertEqual(s_sh10["state_a_code"], PS4_MULTI_SHRINK, s_sh10)
        self.assertEqual(s_sh10["state_b_code"], PB3_WEDGE_CHOP_EXHAUST, s_sh10)

        # 2. SH 15m 2026-11-25 11:15 long -> state_a >= PS3_DEEP_SHRINK
        s_sh15 = _eval_at("KQ.i@CZCE.SH", "15m", "2026-11-25 11:15", 1)
        self.assertGreaterEqual(s_sh15["state_a_code"], PS3_DEEP_SHRINK, s_sh15)

        # 3. JM 5m 2026-11-24 22:55 long -> PS1_EXPANDING & PB1_HEALTHY_EXPAND
        s_jm5 = _eval_at("KQ.i@DCE.jm", "5m", "2026-11-24 22:55", 1)
        self.assertEqual(s_jm5["state_a_code"], PS1_EXPANDING, s_jm5)
        self.assertEqual(s_jm5["state_b_code"], PB1_HEALTHY_EXPAND, s_jm5)

        # 4. SH 120m 2026-10-08 14:00 short -> PS1_EXPANDING & PB1_HEALTHY_EXPAND
        s_sh120 = _eval_at("KQ.i@CZCE.SH", "120m", "2026-10-08 14:00", -1)
        self.assertEqual(s_sh120["state_a_code"], PS1_EXPANDING, s_sh120)
        self.assertEqual(s_sh120["state_b_code"], PB1_HEALTHY_EXPAND, s_sh120)

    def test_regime_gate_wrapper(self) -> None:
        bs = _load_bars("KQ.i@CZCE.SH", "10m")[-900:]
        ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        target = int(dt.datetime.strptime("2026-11-25 14:00", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
        j = int(np.argmin(np.abs(ts - target)))
        ctx = precompute_ma_puff_shrink_context(*_bars_to_arrays(bs))

        gate_b = make_regime_gate(
            pair=(5, 10),
            formulation="B",
            blocked_states=(PB3_WEDGE_CHOP_EXHAUST, PB4_STALL_NO_NEW_HIGH),
        )
        gate_a = make_regime_gate(
            pair=(5, 10),
            formulation="A",
            blocked_states=(PS3_DEEP_SHRINK, PS4_MULTI_SHRINK),
        )
        self.assertFalse(gate_b(ctx, j, 1))
        self.assertFalse(gate_a(ctx, j, 1))
        self.assertTrue(gate_b(ctx, j, -1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
