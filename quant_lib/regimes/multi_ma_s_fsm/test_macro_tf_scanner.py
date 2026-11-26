"""Unit, cross-TF causal truncation, mirror invariance & real-case tests for `macro_tf_scanner` (B)."""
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
from e08_backtest.core_v1.timeline import bar_close_ts  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.macro_tf_scanner import (  # noqa: E402
    MACRO_STATE_S_TURN_WINDOW,
    scan_macro_states_for_micro,
)

_FORBIDDEN_IMPORTS = {"datetime", "time", "zoneinfo", "pytz", "pandas", "requests", "os", "subprocess"}
_FORBIDDEN_IDENTIFIERS = ("max_gap", "calendar", "weekend", "holiday", "tz_offset", "sl_price", "stop_loss")


def _load_bars(symbol: str, tf: str) -> List[Dict[str, Any]]:
    return list(data_adapter.bars(_ROOT, symbol, tf, limit=100000, contract_id=f"tianqin:{symbol}")["bars"])


def _mirror_bars(bars: List[Dict[str, Any]], K: float = 1e9) -> List[Dict[str, Any]]:
    out = []
    for b in bars:
        out.append({
            **b,
            "open": K - float(b["open"]),
            "high": K - float(b["low"]),
            "low": K - float(b["high"]),
            "close": K - float(b["close"]),
        })
    return out


def _scale_bars(bars: List[Dict[str, Any]], sf: float = 3.7) -> List[Dict[str, Any]]:
    out = []
    for b in bars:
        out.append({
            **b,
            "open": sf * float(b["open"]),
            "high": sf * float(b["high"]),
            "low": sf * float(b["low"]),
            "close": sf * float(b["close"]),
        })
    return out


class TestMacroTfScanner(unittest.TestCase):
    def test_ast_d75_purity(self) -> None:
        path = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/macro_tf_scanner.py"
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src)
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

    def test_cross_tf_strict_causal_truncation(self) -> None:
        ds_u = _load_bars("KQ.i@DCE.jm", "15m")[-1200:]
        ds_m = _load_bars("KQ.i@DCE.jm", "60m")[-400:]
        full_long = scan_macro_states_for_micro(ds_u, ds_m, macro_tf="60m", side=1)
        full_short = scan_macro_states_for_micro(ds_u, ds_m, macro_tf="60m", side=-1)

        n = len(ds_u)
        cuts = [max(250, int(n * frac)) for frac in (0.45, 0.55, 0.65, 0.75, 0.85, 0.92, 0.96, 0.99)]
        for cut in cuts:
            u_cut = ds_u[:cut]
            # Simulate real-time cutoff where only completed 60m bars before last micro open exist
            last_u_open = int(u_cut[-1]["time"])
            m_cut = [b for b in ds_m if bar_close_ts(int(b["time"]), "60m") <= last_u_open]
            c_long = scan_macro_states_for_micro(u_cut, m_cut, macro_tf="60m", side=1)
            c_short = scan_macro_states_for_micro(u_cut, m_cut, macro_tf="60m", side=-1)
            self.assertTrue(np.array_equal(full_long["state"][:cut], c_long["state"]), f"cut={cut} long state")
            self.assertTrue(np.array_equal(full_long["macro_closed_idx"][:cut], c_long["macro_closed_idx"]), f"cut={cut} idx")
            self.assertTrue(np.array_equal(full_short["state"][:cut], c_short["state"]), f"cut={cut} short state")

    def test_mirror_and_scale_invariance(self) -> None:
        ds_u = _load_bars("KQ.i@DCE.jm", "10m")[-900:]
        ds_m = _load_bars("KQ.i@DCE.jm", "60m")[-300:]

        orig_p = scan_macro_states_for_micro(ds_u, ds_m, macro_tf="60m", side=1)["state"]
        mir_n = scan_macro_states_for_micro(_mirror_bars(ds_u), _mirror_bars(ds_m), macro_tf="60m", side=-1)["state"]
        scl_p = scan_macro_states_for_micro(_scale_bars(ds_u), _scale_bars(ds_m), macro_tf="60m", side=1)["state"]
        self.assertTrue(np.array_equal(orig_p, mir_n))
        self.assertTrue(np.array_equal(orig_p, scl_p))

    def test_gfex_lc_10m_sees_30m_ms2_s3_window(self) -> None:
        ds_10 = _load_bars("KQ.i@GFEX.lc", "10m")[-600:]
        ds_30 = _load_bars("KQ.i@GFEX.lc", "30m")[-300:]
        res = scan_macro_states_for_micro(ds_10, ds_30, macro_tf="30m", side=-1)
        ts_10 = np.array([int(b["time"]) for b in ds_10], dtype=np.int64)
        for hm in ("2026-11-26 10:50", "2026-11-26 11:00", "2026-11-26 11:10", "2026-11-26 11:20"):
            t_q = int(dt.datetime.strptime(hm, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
            j = int(np.argmin(np.abs(ts_10 - t_q)))
            self.assertEqual(int(res["state"][j]), MACRO_STATE_S_TURN_WINDOW, f"10m @ {hm} state={res['state'][j]}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
