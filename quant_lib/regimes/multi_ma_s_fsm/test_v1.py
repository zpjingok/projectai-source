"""Unit, P0 invariance, lifecycle & Gate 1 anchor tests for `multi_ma_s_fsm` (`D-59 / D-75 / D-78`)."""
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
from quant_lib.regimes.multi_ma_s_fsm import (  # noqa: E402
    DEFAULT_TRIADS,
    SLOW_COUNTER,
    STATE_MS0_IDLE_OR_BROKEN,
    STATE_MS2_CORRIDOR_PULLBACK,
    STATE_MS3_S_TURN_CONFIRM,
    STATE_MS4_EVOLVED_ORBIT,
    evaluate_bar_multi_s,
    extract_coupled_s_events,
    make_regime_gate,
    precompute_multi_s_context,
    scan_multi_ma_s_fsm,
)

_MODULE_FILES = [
    _ROOT / "quant_lib/regimes/multi_ma_s_fsm/__init__.py",
    _ROOT / "quant_lib/regimes/multi_ma_s_fsm/v1.py",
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


class TestMultiMaSFsm(unittest.TestCase):
    def test_ast_d75_and_zero_pnl_purity(self) -> None:
        for path in _MODULE_FILES:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            doc = ast.get_docstring(tree) or ""
            self.assertGreater(len(doc), 40, f"Missing docstring in {path.name}")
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
            ctx_o = precompute_multi_s_context(o, h, l, c)
            for K in (50000.0, 1e9):
                ctx_m = precompute_multi_s_context(K - o, K - l, K - h, K - c)
                for tk in DEFAULT_TRIADS:
                    fo = scan_multi_ma_s_fsm(ctx_o, triad=tk)
                    fm = scan_multi_ma_s_fsm(ctx_m, triad=tk)
                    self.assertTrue(np.array_equal(fo["state"], fm["state"]), f"{label} K={K} {tk} dom state")
                    self.assertTrue(np.array_equal(fo["state_dir"], -fm["state_dir"]), f"{label} K={K} {tk} dom dir")
                    for sd in (1, -1):
                        for key in ("state", "subtype", "coupled_wave_num", "carrier_mode", "slow_context", "wave_decay_flag"):
                            self.assertTrue(
                                np.array_equal(fo[sd][key], fm[-sd][key]),
                                f"{label} K={K} {tk} sd={sd} {key}",
                            )

            sf = 2.75
            ctx_s = precompute_multi_s_context(o * sf, h * sf, l * sf, c * sf)
            for tk in DEFAULT_TRIADS:
                fo = scan_multi_ma_s_fsm(ctx_o, triad=tk)
                fs = scan_multi_ma_s_fsm(ctx_s, triad=tk)
                for sd in (1, -1):
                    for key in ("state", "subtype", "coupled_wave_num", "carrier_mode", "slow_context", "wave_decay_flag"):
                        self.assertTrue(np.array_equal(fo[sd][key], fs[sd][key]), f"{label} scale {tk} sd={sd} {key}")

    def test_strict_causal_truncation(self) -> None:
        bars = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        o, h, l, c = _bars_to_arrays(bars)
        n = len(c)
        ctx_full = precompute_multi_s_context(o, h, l, c)
        cuts = [max(85, int(n * frac)) for frac in (0.40, 0.48, 0.55, 0.62, 0.70, 0.78, 0.86, 0.94)]

        for cut in cuts:
            ctx_cut = precompute_multi_s_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for tk in DEFAULT_TRIADS:
                ff = scan_multi_ma_s_fsm(ctx_full, triad=tk)
                fc = scan_multi_ma_s_fsm(ctx_cut, triad=tk)
                for sd in (1, -1):
                    for key in ("state", "subtype", "coupled_wave_num", "carrier_mode", "slow_context", "wave_decay_flag"):
                        self.assertTrue(
                            np.array_equal(ff[sd][key][:cut], fc[sd][key]),
                            f"Causal diff cut={cut} {tk} sd={sd} {key}",
                        )

    def test_gate1_anchor_lifecycles_across_triads(self) -> None:
        # 1. OI 3m S-0744 (10-20-35 short): 9750..9752 pullback -> 9753 MS3 (wave=1) -> 9769 filtered out by max_wave=1
        bars_oi = _load_bars("KQ.i@CZCE.OI", "3m", "tianqin:KQ.i@CZCE.OI")
        ctx_oi = precompute_multi_s_context(*_bars_to_arrays(bars_oi))
        self.assertEqual(evaluate_bar_multi_s(ctx_oi, 9751, side=-1, triad="10_20_35")["state_code"], STATE_MS2_CORRIDOR_PULLBACK)
        ev_9753 = evaluate_bar_multi_s(ctx_oi, 9753, side=-1, triad="10_20_35")
        self.assertEqual(ev_9753["state_code"], STATE_MS3_S_TURN_CONFIRM)
        self.assertEqual(ev_9753["coupled_wave_num"], 1)
        gate_w1 = make_regime_gate(triad="10_20_35", allowed_states=(STATE_MS3_S_TURN_CONFIRM,), max_wave=1)
        self.assertTrue(gate_w1(ctx_oi, 9753, -1)[0])
        self.assertFalse(gate_w1(ctx_oi, 9769, -1)[0])

        # 2. GFEX.lc 60m S-0584 (10-20-35 long): MS3 near 2714 -> evolves into MS4_EVOLVED_ORBIT
        bars_lc = _load_bars("KQ.i@GFEX.lc", "60m", "tianqin:KQ.i@GFEX.lc")
        t_lc = np.array([int(b["time"]) for b in bars_lc], dtype=np.int64)
        j_584 = int(np.where(t_lc == 1761123600)[0][0]) - 1  # 2714
        ctx_lc = precompute_multi_s_context(*_bars_to_arrays(bars_lc[: j_584 + 35]))
        evs_lc = [e for e in extract_coupled_s_events(ctx_lc, triad="10_20_35", side=1) if abs(e["j"] - j_584) <= 5]
        self.assertGreater(len(evs_lc), 0, "Missed S-0584 MS3_S_TURN_CONFIRM")
        lc_pos = scan_multi_ma_s_fsm(ctx_lc, triad="10_20_35")[1]["state"]
        self.assertGreater(int(np.sum(lc_pos[j_584 + 1 : j_584 + 25] == STATE_MS4_EVOLVED_ORBIT)), 10)

        # 3. CFFEX.IM 3m S-0746 (10-20-35 short): check S4/MS3 or evolved orbit in 9340..9373
        bars_im = _load_bars("KQ.i@CFFEX.IM", "3m", "tianqin:KQ.i@CFFEX.IM")
        t_im = np.array([int(b["time"]) for b in bars_im], dtype=np.int64)
        j_746 = int(np.where(t_im == 1795606020)[0][0])
        ctx_im = precompute_multi_s_context(*_bars_to_arrays(bars_im[: j_746 + 30]))
        im_neg = scan_multi_ma_s_fsm(ctx_im, triad="10_20_35")[-1]["state"]
        self.assertGreater(int(np.sum(im_neg[j_746 : j_746 + 27] == STATE_MS4_EVOLVED_ORBIT)), 5)

        # 4. S-0607 (DCE.jm 15m, 5-10-20 long): MS3 with slow_context == SLOW_COUNTER
        sdir = next((_ROOT / "strategy-research-v2").glob("STR-V2-0012*")) / "系统记录/samples"
        d607 = json.loads(next(sdir.rglob("*S-0607*.json")).read_text(encoding="utf-8"))
        bars_607 = _load_bars("KQ.i@DCE.jm", d607["timeframe"], d607["contract_id"])
        t_607 = np.array([int(b["time"]) for b in bars_607], dtype=np.int64)
        anc_607 = d607.get("main_judgment_time") or d607.get("entry_time")
        j_607 = int(np.argmin(np.abs(t_607 - anc_607)))
        ctx_607 = precompute_multi_s_context(*_bars_to_arrays(bars_607[: j_607 + 20]))
        evs_607 = [e for e in extract_coupled_s_events(ctx_607, triad="5_10_20", side=1) if abs(e["j"] - j_607) <= 5]
        self.assertGreater(len(evs_607), 0, "Missed S-0607 5-10-20 MS3")
        self.assertEqual(evs_607[0]["state_code"], STATE_MS3_S_TURN_CONFIRM)

        # 5. S-0686 (SHFE.ru 10m, 10-20-35 long) & S-0687 (SHFE.ru 5m, 20-35-60 long)
        for sid, tk in (("S-0686", "10_20_35"), ("S-0687", "20_35_60")):
            dj = json.loads(next(sdir.rglob(f"*{sid}*.json")).read_text(encoding="utf-8"))
            cid = dj["contract_id"]
            sym = cid.split(":", 1)[1] if ":" in cid else cid
            bs = _load_bars(sym, dj["timeframe"], cid)
            ts_a = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            anc = dj.get("main_judgment_time") or dj.get("entry_time")
            jr = int(np.argmin(np.abs(ts_a - anc)))
            ctx_j = precompute_multi_s_context(*_bars_to_arrays(bs[: jr + 20]))
            evs_j = [e for e in extract_coupled_s_events(ctx_j, triad=tk, side=1) if (jr - 10) <= e["j"] <= (jr + 5)]
            self.assertGreater(len(evs_j), 0, f"Missed {sid} {tk} near j={jr}")

    def test_anti_dome_s0732_and_opposing_middle_guard(self) -> None:
        bars_732 = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        o, h, l, c = _bars_to_arrays(bars_732)
        t = np.array([int(b["time"]) for b in bars_732], dtype=np.int64)
        ctx7 = precompute_multi_s_context(o, h, l, c)
        dome_idx = np.where(t >= 1790208000)[0]
        for tk in DEFAULT_TRIADS:
            ms_l = scan_multi_ma_s_fsm(ctx7, triad=tk)[1]["state"]
            self.assertEqual(int(np.sum(ms_l[dome_idx] == STATE_MS3_S_TURN_CONFIRM)), 0)

        # Synthetic fast MA5 impulse + bounce while middle MA10 slopes strongly negative -> 0 MS3 long
        c_syn = np.concatenate([
            np.linspace(120.0, 100.0, 50),
            np.array([101.0, 102.0, 102.5, 101.2, 100.5, 101.8, 102.3, 102.6]),
            np.linspace(102.0, 95.0, 20),
        ])
        ctx_syn = precompute_multi_s_context(c_syn, c_syn + 0.8, c_syn - 0.8, c_syn)
        evs_syn = extract_coupled_s_events(ctx_syn, triad="5_10_20", side=1)
        self.assertEqual(len([e for e in evs_syn if e["j"] >= 45]), 0)


if __name__ == "__main__":
    unittest.main()
