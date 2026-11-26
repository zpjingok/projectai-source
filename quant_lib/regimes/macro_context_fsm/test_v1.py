"""Unit, P0 invariance (AST / affine mirror / scale / strict causal), and benchmark tests for `macro_context_fsm.v1`."""
from __future__ import annotations

import ast
import json
import pathlib
import sys
import unittest
from datetime import datetime, timezone
from typing import Any, Dict, List

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.regimes.macro_context_fsm.v1 import (  # noqa: E402
    STATE_M1_CONS_IGNITION,
    STATE_M2_TREND_OR_ARC,
    STATE_M3_DEEP_REV_W1,
    STATE_M4_RANGE_EDGE_CHASE,
    evaluate_bar_macro_context,
    precompute_macro_context,
    scan_macro_context_fsm,
)
from quant_lib.regimes.multi_ma_s_fsm import DEFAULT_TRIADS, SUBTYPE_DEEP_S  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v2 import (  # noqa: E402
    extract_coupled_s_v2_events,
    precompute_multi_s_v2_context,
)

_MODULE_FILES = [_ROOT / "quant_lib/regimes/macro_context_fsm/v1.py"]
_FORBIDDEN_IMPORTS = {"datetime", "time", "zoneinfo", "pytz", "pandas", "requests", "os", "subprocess"}
_FORBIDDEN_IDENTIFIERS = ("max_gap", "calendar", "weekend", "holiday", "tz_offset", "sl_price", "stop_loss")


def _load_bars(symbol: str, tf: str, cid: str | None = None, limit: int = 100000) -> List[Dict[str, Any]]:
    return list(data_adapter.bars(_ROOT, symbol, tf, limit=limit, contract_id=cid)["bars"])


def _bars_to_arrays(bars: List[Dict[str, Any]]):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class TestMacroContextFsmV1(unittest.TestCase):
    def test_ast_d75_and_zero_pnl_purity(self) -> None:
        for path in _MODULE_FILES:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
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
                        self.assertNotIn(bad, low, f"Forbidden identifier {node.id} in {path.name}")

    def test_affine_mirror_and_scale_invariance(self) -> None:
        bars_1 = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        bars_2 = _load_bars("KQ.i@SHFE.ru", "5m", "tianqin:KQ.i@SHFE.ru")[-800:]

        for label, bars in (("DCE.p2701_1d", bars_1), ("SHFE.ru_5m", bars_2)):
            o, h, l, c = _bars_to_arrays(bars)
            ctx_o = precompute_macro_context(o, h, l, c)
            fo = scan_macro_context_fsm(ctx_o)

            for K in (50000.0, 1e9):
                ctx_m = precompute_macro_context(K - o, K - l, K - h, K - c)
                fm = scan_macro_context_fsm(ctx_m)
                for sd in (1, -1):
                    self.assertTrue(np.array_equal(fo[sd]["state"], fm[-sd]["state"]), f"{label} K={K} sd={sd} state")
                    self.assertTrue(np.array_equal(fo[sd]["x20_60"], fm[-sd]["x20_60"]), f"{label} K={K} sd={sd} x20_60")
                    for key in ("er80", "pos80", "net80_atr", "rib80", "q_a60", "r2_60"):
                        a = fo[sd][key]
                        b = fm[-sd][key]
                        mask = np.isfinite(a) | np.isfinite(b)
                        if np.any(mask):
                            self.assertTrue(
                                np.allclose(a[mask], b[mask], atol=1e-7, rtol=1e-7),
                                f"{label} K={K} sd={sd} {key}",
                            )

            sf = 2.75
            ctx_s = precompute_macro_context(o * sf, h * sf, l * sf, c * sf)
            fs = scan_macro_context_fsm(ctx_s)
            for sd in (1, -1):
                self.assertTrue(np.array_equal(fo[sd]["state"], fs[sd]["state"]), f"{label} scale sd={sd} state")
                self.assertTrue(np.array_equal(fo[sd]["x20_60"], fs[sd]["x20_60"]), f"{label} scale sd={sd} x20_60")

    def test_strict_causal_truncation(self) -> None:
        bars = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        o, h, l, c = _bars_to_arrays(bars)
        n = len(c)
        ctx_full = precompute_macro_context(o, h, l, c)
        ff = scan_macro_context_fsm(ctx_full)
        cuts = [max(160, int(n * frac)) for frac in (0.40, 0.50, 0.60, 0.70, 0.80, 0.88, 0.94, 0.98)]

        for cut in cuts:
            ctx_cut = precompute_macro_context(o[:cut], h[:cut], l[:cut], c[:cut])
            fc = scan_macro_context_fsm(ctx_cut)
            for sd in (1, -1):
                self.assertTrue(
                    np.array_equal(ff[sd]["state"][:cut], fc[sd]["state"]),
                    f"Causal diff cut={cut} sd={sd} state",
                )
                self.assertTrue(
                    np.array_equal(ff[sd]["x20_60"][:cut], fc[sd]["x20_60"]),
                    f"Causal diff cut={cut} sd={sd} x20_60",
                )

    def test_benchmarks_and_two_layer_9_of_9_preservation(self) -> None:
        # 1. All 9 ZPJ clean S-curve benchmarks must NOT land in M4_RANGE_EDGE_CHASE
        #    and must NOT trigger the DEEP_S & gap_ms >= 1.20 block.
        expected = [
            ("S-0584", "10_20_35", STATE_M1_CONS_IGNITION),
            ("S-0628", "5_10_20", None),
            ("S-0675", "10_20_35", STATE_M1_CONS_IGNITION),
            ("S-0676", "10_20_35", None),
            ("S-0686", "10_20_35", STATE_M3_DEEP_REV_W1),
            ("S-0687", "20_35_60", STATE_M2_TREND_OR_ARC),
            ("S-0607", "5_10_20", STATE_M3_DEEP_REV_W1),
            ("S-0730", "10_20_35", STATE_M3_DEEP_REV_W1),
            ("S-0744", "10_20_35", STATE_M1_CONS_IGNITION),
        ]
        sdir = next((_ROOT / "strategy-research-v2").glob("STR-V2-0012*")) / "系统记录/samples"

        for sid, tk, exp_macro in expected:
            dj = json.loads(next(sdir.rglob(f"*{sid}*.json")).read_text(encoding="utf-8"))
            cid = dj["contract_id"]
            sym = cid.split(":", 1)[1] if ":" in cid else cid
            sd = 1 if dj["direction"] == "long" else -1
            bs = _load_bars(sym, dj["timeframe"], cid)
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            anc = dj.get("main_judgment_time") or dj.get("entry_time")
            jr_g = int(np.argmin(np.abs(ts - anc)))
            off = max(0, jr_g - 350)
            sub = bs[off : min(len(bs), jr_g + 25)]
            jr = jr_g - off
            ctx = precompute_multi_s_v2_context(*_bars_to_arrays(sub), periods=(3, 5, 10, 20, 35, 50, 60))
            pf = DEFAULT_TRIADS[tk][0]
            evs = [
                e for e in extract_coupled_s_v2_events(ctx, triad=tk, side=sd, max_wave=1)
                if (jr - max(5, pf // 2)) <= e["j"] <= (jr + 5)
            ]
            self.assertGreater(len(evs), 0, f"v2 missed {sid}")
            ev = min(evs, key=lambda e: abs(e["j"] - jr))
            snap = evaluate_bar_macro_context(ctx, ev["j"], sd)
            self.assertNotEqual(snap["state_code"], STATE_M4_RANGE_EDGE_CHASE, f"{sid} mislabeled M4: {snap}")
            if ev["subtype_code"] == SUBTYPE_DEEP_S:
                self.assertLess(ev["gap_ms"], 1.20, f"{sid} DEEP_S gap_ms>=1.20: {ev}")
            if exp_macro is not None:
                self.assertEqual(snap["state_code"], exp_macro, f"{sid} expected {exp_macro}, got {snap}")

        # 2. OILUSD 3m 2026-11-20 contrasts: BAD-2 -> M4, GOOD-3 -> M2, BAD-1 blocked by DEEP_S & gap_ms>=1.20
        bs_oil = _load_bars("OILUSD", "3m", "mt4:OILUSD")
        ts_oil = np.array([int(b["time"]) for b in bs_oil], dtype=np.int64)
        def _fmt(t: int) -> str:
            return datetime.fromtimestamp(int(t), tz=timezone.utc).strftime("%Y-%m-%d %H:%M")

        i_end = [i for i, t in enumerate(ts_oil) if _fmt(t) <= "2026-11-20 11:00"][-1]
        off_o = max(0, i_end - 500)
        sub_o = bs_oil[off_o : i_end + 10]
        ts_sub = ts_oil[off_o : i_end + 10]
        ctx_o = precompute_multi_s_v2_context(*_bars_to_arrays(sub_o), periods=(3, 5, 10, 20, 35, 50, 60))

        def _idx(s: str) -> int:
            return [k for k in range(len(ts_sub)) if _fmt(ts_sub[k]) == s][0]

        snap_good1 = evaluate_bar_macro_context(ctx_o, _idx("2026-11-20 06:39"), -1)
        self.assertEqual(snap_good1["state_code"], STATE_M1_CONS_IGNITION, f"GOOD-1 should be M1: {snap_good1}")

        snap_good3 = evaluate_bar_macro_context(ctx_o, _idx("2026-11-20 10:27"), -1)
        self.assertEqual(snap_good3["state_code"], STATE_M2_TREND_OR_ARC, f"GOOD-3 should be M2: {snap_good3}")

        # Verify BAD-1 (04:33) is blocked by DEEP_S & gap_ms >= 1.20
        k_bad1 = _idx("2026-11-20 04:33")
        evs_bad1 = [e for e in extract_coupled_s_v2_events(ctx_o, triad="5_10_20", side=-1, max_wave=1) if e["j"] == k_bad1]
        for e in evs_bad1:
            self.assertTrue(e["subtype_code"] == SUBTYPE_DEEP_S and e["gap_ms"] >= 1.20)

        # 3. Synthetic choppy 120-bar sine range followed by edge spike -> must classify M4_RANGE_EDGE_CHASE
        t_syn = np.arange(180, dtype=np.float64)
        c_syn = 100.0 + 1.2 * np.sin(2.0 * np.pi * t_syn / 24.0)
        c_syn[-10:] = np.linspace(100.2, 102.0, 10)
        ctx_syn = precompute_macro_context(c_syn - 0.1, c_syn + 0.5, c_syn - 0.5, c_syn)
        snap_m4 = evaluate_bar_macro_context(ctx_syn, len(c_syn) - 1, 1)
        self.assertEqual(snap_m4["state_code"], STATE_M4_RANGE_EDGE_CHASE, f"Synthetic edge chase must be M4: {snap_m4}")


if __name__ == "__main__":
    unittest.main()
