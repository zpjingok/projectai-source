"""Unit, P0 invariance, 9/9 ZPJ clean benchmark recall & anti-sticky tests for `multi_ma_s_fsm.v2`."""
from __future__ import annotations

import ast
import json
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
from quant_lib.regimes.multi_ma_s_fsm import DEFAULT_TRIADS  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v2 import (  # noqa: E402
    STATE_MS3_S_TURN_CONFIRM,
    STATE_MS4_EVOLVED_ORBIT,
    evaluate_bar_multi_s_v2,
    extract_coupled_s_v2_events,
    precompute_multi_s_v2_context,
    scan_multi_ma_s_v2_fsm,
)

_MODULE_FILES = [
    _ROOT / "quant_lib/regimes/multi_ma_s_fsm/v2.py",
]

_FORBIDDEN_IMPORTS = {"datetime", "time", "zoneinfo", "pytz", "pandas", "requests", "os", "subprocess"}
_FORBIDDEN_IDENTIFIERS = ("max_gap", "calendar", "weekend", "holiday", "tz_offset", "sl_price", "stop_loss")


def _load_bars(symbol: str, tf: str, cid: str | None = None) -> List[Dict[str, Any]]:
    return list(data_adapter.bars(_ROOT, symbol, tf, limit=100000, contract_id=cid)["bars"])


def _bars_to_arrays(bars: List[Dict[str, Any]]):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class TestMultiMaSFsmV2(unittest.TestCase):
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
        bars_2 = _load_bars("KQ.i@SHFE.ru", "5m", "tianqin:KQ.i@SHFE.ru")[-1200:]

        for label, bars in (("DCE.p2701_1d", bars_1), ("SHFE.ru_5m", bars_2)):
            o, h, l, c = _bars_to_arrays(bars)
            ctx_o = precompute_multi_s_v2_context(o, h, l, c)
            for K in (50000.0, 1e9):
                ctx_m = precompute_multi_s_v2_context(K - o, K - l, K - h, K - c)
                for tk in DEFAULT_TRIADS:
                    fo = scan_multi_ma_s_v2_fsm(ctx_o, triad=tk)
                    fm = scan_multi_ma_s_v2_fsm(ctx_m, triad=tk)
                    self.assertTrue(np.array_equal(fo["state"], fm["state"]), f"{label} K={K} {tk} dom state")
                    self.assertTrue(np.array_equal(fo["state_dir"], -fm["state_dir"]), f"{label} K={K} {tk} dom dir")
                    for sd in (1, -1):
                        for key in ("state", "subtype", "coupled_wave_num", "carrier_mode", "slow_context", "wave_decay_flag"):
                            self.assertTrue(
                                np.array_equal(fo[sd][key], fm[-sd][key]),
                                f"{label} K={K} {tk} sd={sd} {key}",
                            )

            sf = 2.75
            ctx_s = precompute_multi_s_v2_context(o * sf, h * sf, l * sf, c * sf)
            for tk in DEFAULT_TRIADS:
                fo = scan_multi_ma_s_v2_fsm(ctx_o, triad=tk)
                fs = scan_multi_ma_s_v2_fsm(ctx_s, triad=tk)
                for sd in (1, -1):
                    for key in ("state", "subtype", "coupled_wave_num", "carrier_mode", "slow_context", "wave_decay_flag"):
                        self.assertTrue(np.array_equal(fo[sd][key], fs[sd][key]), f"{label} scale {tk} sd={sd} {key}")

    def test_strict_causal_truncation(self) -> None:
        bars = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        o, h, l, c = _bars_to_arrays(bars)
        n = len(c)
        ctx_full = precompute_multi_s_v2_context(o, h, l, c)
        cuts = [max(85, int(n * frac)) for frac in (0.40, 0.48, 0.55, 0.62, 0.70, 0.78, 0.86, 0.94)]

        for cut in cuts:
            ctx_cut = precompute_multi_s_v2_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for tk in DEFAULT_TRIADS:
                ff = scan_multi_ma_s_v2_fsm(ctx_full, triad=tk)
                fc = scan_multi_ma_s_v2_fsm(ctx_cut, triad=tk)
                for sd in (1, -1):
                    for key in ("state", "subtype", "coupled_wave_num", "carrier_mode", "slow_context", "wave_decay_flag"):
                        self.assertTrue(
                            np.array_equal(ff[sd][key][:cut], fc[sd][key]),
                            f"Causal diff cut={cut} {tk} sd={sd} {key}",
                        )

    def test_zpj_9_of_9_clean_benchmarks_and_orbit_evolution(self) -> None:
        expected = [
            ("S-0584", "10_20_35"),
            ("S-0628", "5_10_20"),
            ("S-0675", "10_20_35"),
            ("S-0676", "10_20_35"),
            ("S-0686", "10_20_35"),
            ("S-0687", "20_35_60"),
            ("S-0607", "5_10_20"),
            ("S-0730", "10_20_35"),
            ("S-0744", "10_20_35"),
        ]
        sdir = next((_ROOT / "strategy-research-v2").glob("STR-V2-0012*")) / "系统记录/samples"

        for sid, tk in expected:
            dj = json.loads(next(sdir.rglob(f"*{sid}*.json")).read_text(encoding="utf-8"))
            cid = dj["contract_id"]
            sym = cid.split(":", 1)[1] if ":" in cid else cid
            side = 1 if dj["direction"] == "long" else -1
            bs = _load_bars(sym, dj["timeframe"], cid)
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            anc = dj.get("main_judgment_time") or dj.get("entry_time")
            j_ref = int(np.argmin(np.abs(ts - anc)))
            off = max(0, j_ref - 300)
            sub = bs[off : min(len(bs), j_ref + 35)]
            j_r = j_ref - off
            ctx = precompute_multi_s_v2_context(*_bars_to_arrays(sub))
            win = max(5, DEFAULT_TRIADS[tk][0] // 2)
            evs = [
                e for e in extract_coupled_s_v2_events(ctx, triad=tk, side=side, max_wave=1)
                if (j_r - win) <= e["j"] <= (j_r + 5)
            ]
            self.assertGreater(len(evs), 0, f"v2 missed ZPJ clean sample {sid} ({tk})")

            if sid == "S-0584":
                st_arr = scan_multi_ma_s_v2_fsm(ctx, triad="10_20_35")[1]["state"]
                self.assertGreater(int(np.sum(st_arr[j_r + 1 : j_r + 25] == STATE_MS4_EVOLVED_ORBIT)), 10)

    def test_anti_dome_anti_sticky_and_anti_opposite_body(self) -> None:
        # 1. S-0732 cascade dome reversal: 0 spurious MS3
        bars_732 = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        o, h, l, c = _bars_to_arrays(bars_732)
        t = np.array([int(b["time"]) for b in bars_732], dtype=np.int64)
        ctx7 = precompute_multi_s_v2_context(o, h, l, c)
        dome_idx = np.where(t >= 1790208000)[0]
        for tk in DEFAULT_TRIADS:
            ms_l = scan_multi_ma_s_v2_fsm(ctx7, triad=tk)[1]["state"]
            self.assertEqual(int(np.sum(ms_l[dome_idx] == STATE_MS3_S_TURN_CONFIRM)), 0)

        # 2. Sticky micro crawl with gap_fm < 0.50 -> 0 MS3_S_TURN_CONFIRM in v2
        rng = np.arange(90, dtype=np.float64)
        c_st = 100.0 + 0.08 * rng
        c_st[60:64] -= np.array([0.05, 0.12, 0.14, 0.05])
        ctx_st = precompute_multi_s_v2_context(c_st - 0.02, c_st + 0.40, c_st - 0.40, c_st)
        self.assertEqual(len(extract_coupled_s_v2_events(ctx_st, triad="5_10_20", side=1)), 0)

        # 3. Opposing middle carrier -> 0 MS3
        c_opp = np.concatenate([
            np.linspace(120.0, 100.0, 50),
            np.array([101.0, 102.0, 102.5, 101.2, 100.5, 101.8, 102.3, 102.6]),
            np.linspace(102.0, 95.0, 20),
        ])
        ctx_opp = precompute_multi_s_v2_context(c_opp, c_opp + 0.8, c_opp - 0.8, c_opp)
        self.assertEqual(len([e for e in extract_coupled_s_v2_events(ctx_opp, triad="5_10_20", side=1) if e["j"] >= 45]), 0)


if __name__ == "__main__":
    unittest.main()
