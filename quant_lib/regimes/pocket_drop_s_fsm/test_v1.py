"""Unit, D-75 AST purity, P0 invariance, causal truncation, disjointness & Gate-1 tests for `pocket_drop_s_fsm.v1`."""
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
from quant_lib.regimes.in_trend_s_fsm.v1 import STATE_IT3_CONFIRM, scan_in_trend_s_fsm  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v1 import DEFAULT_TRIADS, STATE_MS3_S_TURN_CONFIRM  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v3 import TIER_T1_CORE  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v4 import scan_multi_ma_s_v4_fsm  # noqa: E402
from quant_lib.regimes.pocket_drop_s_fsm.v1 import (  # noqa: E402
    STATE_PD3_CONFIRM,
    evaluate_bar_pocket_drop_s,
    precompute_pocket_drop_s_context,
    scan_pocket_drop_s_fsm,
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


class TestPocketDropSFsmV1(unittest.TestCase):
    def test_ast_purity_d75_d78(self) -> None:
        path = _ROOT / "quant_lib/regimes/pocket_drop_s_fsm/v1.py"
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
        bars = _load_bars("KQ.i@CFFEX.IM", "3m")[-1200:]
        o, h, l, c = _bars_to_arrays(bars)
        ctx_o = precompute_pocket_drop_s_context(o, h, l, c)
        ctx_m = precompute_pocket_drop_s_context(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c)
        ctx_s = precompute_pocket_drop_s_context(o * 2.75, h * 2.75, l * 2.75, c * 2.75)

        for tk in DEFAULT_TRIADS:
            fo = scan_pocket_drop_s_fsm(ctx_o, triad=tk)
            fm = scan_pocket_drop_s_fsm(ctx_m, triad=tk)
            fs = scan_pocket_drop_s_fsm(ctx_s, triad=tk)
            for sd in (1, -1):
                for key in ("state", "tier", "defect_mask", "n_ma_pos", "charge_tag", "ipk_idx"):
                    self.assertTrue(np.array_equal(fo[sd][key], fm[-sd][key]), f"mirror {tk} {sd} {key}")
                    self.assertTrue(np.array_equal(fo[sd][key], fs[sd][key]), f"scale {tk} {sd} {key}")

    def test_causal_truncation_invariance(self) -> None:
        bars = _load_bars("KQ.i@CFFEX.IM", "3m")
        ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        t_anc = int(dt.datetime.strptime("2026-11-25 13:00", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
        j_anc = int(np.argmin(np.abs(ts - t_anc)))
        sub = bars[max(0, j_anc - 450) : j_anc + 60]
        jr = min(450, j_anc)
        o, h, l, c = _bars_to_arrays(sub)
        ctx_full = precompute_pocket_drop_s_context(o, h, l, c)
        cuts = [jr - 25, jr - 10, jr - 2, jr, jr + 1, jr + 5, jr + 20, len(c) - 5]

        for cut in cuts:
            ctx_cut = precompute_pocket_drop_s_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for tk in DEFAULT_TRIADS:
                ff = scan_pocket_drop_s_fsm(ctx_full, triad=tk)
                fc = scan_pocket_drop_s_fsm(ctx_cut, triad=tk)
                for sd in (1, -1):
                    for key in ("state", "tier", "defect_mask", "n_ma_pos", "ipk_idx"):
                        self.assertTrue(np.array_equal(ff[sd][key][:cut], fc[sd][key]), f"cut={cut} {tk} {sd} {key}")

    def test_disjoint_zero_overlap_vs_v4_and_in_trend(self) -> None:
        for sym, tf in (("KQ.i@CFFEX.IM", "3m"), ("KQ.i@DCE.jm", "3m"), ("KQ.i@DCE.jm", "5m")):
            bars = _load_bars(sym, tf)[-1500:]
            o, h, l, c = _bars_to_arrays(bars)
            ctx = precompute_pocket_drop_s_context(o, h, l, c)
            for tk in DEFAULT_TRIADS:
                pd = scan_pocket_drop_s_fsm(ctx, tk)
                v4 = scan_multi_ma_s_v4_fsm(ctx, tk)
                it = scan_in_trend_s_fsm(ctx, tk)
                for sd in (1, -1):
                    pd_mask = pd[sd]["state"] == STATE_PD3_CONFIRM
                    v4_w1 = (v4[sd]["state"] == STATE_MS3_S_TURN_CONFIRM) & (v4[sd]["coupled_wave_num"] == 1)
                    it_mask = it[sd]["state"] == STATE_IT3_CONFIRM
                    self.assertEqual(int(np.sum(pd_mask & v4_w1)), 0, f"Overlap vs v4: {sym} {tf} {tk} {sd}")
                    self.assertEqual(int(np.sum(pd_mask & it_mask)), 0, f"Overlap vs IT: {sym} {tf} {tk} {sd}")

    def test_benchmark_s0746_and_hard_negatives(self) -> None:
        # 1. Positive S-0746: KQ.i@CFFEX.IM 3m 2026-11-25 13:00 (10_20_35 short) -> PD3 & T1_CORE
        bs_im = _load_bars("KQ.i@CFFEX.IM", "3m")[-500:]
        ts_im = np.array([int(b["time"]) for b in bs_im], dtype=np.int64)
        ctx_im = precompute_pocket_drop_s_context(*_bars_to_arrays(bs_im))

        t_pos = int(dt.datetime.strptime("2026-11-25 13:00", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
        j_pos = int(np.argmin(np.abs(ts_im - t_pos)))
        info = evaluate_bar_pocket_drop_s(ctx_im, j_pos, side=-1, triad="10_20_35")
        self.assertEqual(info["state_code"], STATE_PD3_CONFIRM, info)
        self.assertEqual(info["tier_code"], TIER_T1_CORE, info)

        # Late orbit chase @ 14:21 (5_10_20 short) -> blocked
        t_late = int(dt.datetime.strptime("2026-11-25 14:21", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
        j_late = int(np.argmin(np.abs(ts_im - t_late)))
        self.assertEqual(evaluate_bar_pocket_drop_s(ctx_im, j_late, side=-1, triad="5_10_20")["state_code"], 0)

        # 2. Hard negatives on DCE.jm 3m (09:30, 14:21 premature 5-10-20 & 14:42 post-v4 echo)
        bs_jm = _load_bars("KQ.i@DCE.jm", "3m")[-500:]
        ts_jm = np.array([int(b["time"]) for b in bs_jm], dtype=np.int64)
        ctx_jm = precompute_pocket_drop_s_context(*_bars_to_arrays(bs_jm))
        for ts_str, tr in [("2026-11-26 09:30", "5_10_20"), ("2026-11-26 14:21", "5_10_20"), ("2026-11-26 14:42", "10_20_35")]:
            tt = int(dt.datetime.strptime(ts_str, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
            jj = int(np.argmin(np.abs(ts_jm - tt)))
            self.assertEqual(evaluate_bar_pocket_drop_s(ctx_jm, jj, side=1, triad=tr)["state_code"], 0, f"{ts_str} {tr}")

        # 3. LC 10m L-stall & SH 15m counter-line
        bs_lc = _load_bars("KQ.i@GFEX.lc", "10m")[-400:]
        ts_lc = np.array([int(b["time"]) for b in bs_lc], dtype=np.int64)
        ctx_lc = precompute_pocket_drop_s_context(*_bars_to_arrays(bs_lc))
        j_lc = int(np.argmin(np.abs(ts_lc - int(dt.datetime.strptime("2026-11-25 13:30", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp()))))
        self.assertEqual(evaluate_bar_pocket_drop_s(ctx_lc, j_lc, side=-1, triad="10_20_35")["state_code"], 0)

        bs_sh = _load_bars("KQ.i@CZCE.SH", "15m")[-400:]
        ts_sh = np.array([int(b["time"]) for b in bs_sh], dtype=np.int64)
        ctx_sh = precompute_pocket_drop_s_context(*_bars_to_arrays(bs_sh))
        j_sh = int(np.argmin(np.abs(ts_sh - int(dt.datetime.strptime("2026-11-26 10:30", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp()))))
        self.assertEqual(evaluate_bar_pocket_drop_s(ctx_sh, j_sh, side=1, triad="20_35_60")["state_code"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
