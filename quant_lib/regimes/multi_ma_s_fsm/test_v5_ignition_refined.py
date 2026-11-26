"""Unit, D-75 AST purity, P0 affine/mirror/scale invariance, truncation & Gate-1 tests for `v5_ignition_refined`."""
from __future__ import annotations

import ast
import datetime as dt
import hashlib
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
from quant_lib.regimes.multi_ma_s_fsm.gate1_samples_check import _parse_ui_ts, _resolve_str_sample  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v3 import TIER_T1_CORE, TIER_T2_GOOD  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v5_ignition_refined import (  # noqa: E402
    STATE_V5_IT3_REFINED,
    STATE_V5_MS3_REFINED,
    evaluate_bar_multi_s_v5,
    precompute_multi_s_v5_context,
    scan_multi_ma_s_v5_fsm,
)

_FROZEN_SHAS = {
    "quant_lib/regimes/single_ma_s_fsm/v1.py": "eb60a34b80cd",
    "quant_lib/regimes/multi_ma_s_fsm/v1.py": "dab1f988dd06",
    "quant_lib/regimes/multi_ma_s_fsm/v2.py": "ecc8a253a37b",
    "quant_lib/regimes/multi_ma_s_fsm/v3.py": "41e7977db8da",
    "quant_lib/regimes/multi_ma_s_fsm/v4.py": "59ab4d78fa19",
    "quant_lib/regimes/in_trend_s_fsm/v1.py": "92728793be2b",
    "quant_lib/regimes/pocket_drop_s_fsm/v1.py": "a18efc93c64f",
}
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


class TestMultiMaSFsmV5IgnitionRefined(unittest.TestCase):
    def test_ast_purity_d75_d78_and_frozen_shas(self) -> None:
        path = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/v5_ignition_refined.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        doc = ast.get_docstring(tree) or ""
        self.assertGreater(len(doc), 60)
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

        for rel, exp_sha in _FROZEN_SHAS.items():
            got = hashlib.sha256((_ROOT / rel).read_bytes()).hexdigest()[:12]
            self.assertEqual(got, exp_sha, f"Frozen dependency {rel} modified: {got} != {exp_sha}")

    def test_affine_mirror_and_scale_invariance(self) -> None:
        for sym, tf in (("KQ.i@CFFEX.IM", "3m"), ("KQ.i@DCE.jm", "3m")):
            bars = _load_bars(sym, tf)[-1200:]
            o, h, l, c = _bars_to_arrays(bars)
            ctx_o = precompute_multi_s_v5_context(o, h, l, c)
            ctx_m = precompute_multi_s_v5_context(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c)
            ctx_s = precompute_multi_s_v5_context(o * 2.75, h * 2.75, l * 2.75, c * 2.75)

            for tk in DEFAULT_TRIADS:
                fo = scan_multi_ma_s_v5_fsm(ctx_o, triad=tk)
                fm = scan_multi_ma_s_v5_fsm(ctx_m, triad=tk)
                fs = scan_multi_ma_s_v5_fsm(ctx_s, triad=tk)
                for sd in (1, -1):
                    for key in ("state", "tier", "passed_m1", "passed_m2", "source_route"):
                        self.assertTrue(np.array_equal(fo[sd][key], fm[-sd][key]), f"{sym} mirror {tk} {sd} {key}")
                        self.assertTrue(np.array_equal(fo[sd][key], fs[sd][key]), f"{sym} scale {tk} {sd} {key}")

    def test_causal_truncation_invariance(self) -> None:
        bars = _load_bars("KQ.i@DCE.jm", "3m")
        ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        t_anc = int(dt.datetime.strptime("2026-11-26 14:39", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
        j_anc = int(np.argmin(np.abs(ts - t_anc)))
        sub = bars[max(0, j_anc - 450) : j_anc + 60]
        jr = min(450, j_anc)
        o, h, l, c = _bars_to_arrays(sub)
        ctx_full = precompute_multi_s_v5_context(o, h, l, c)
        cuts = [jr - 25, jr - 10, jr - 3, jr, jr + 1, jr + 5, jr + 20, len(c) - 5]

        for cut in cuts:
            ctx_cut = precompute_multi_s_v5_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for tk in DEFAULT_TRIADS:
                ff = scan_multi_ma_s_v5_fsm(ctx_full, triad=tk)
                fc = scan_multi_ma_s_v5_fsm(ctx_cut, triad=tk)
                for sd in (1, -1):
                    for key in ("state", "tier", "passed_m1", "passed_m2", "source_route"):
                        self.assertTrue(np.array_equal(ff[sd][key][:cut], fc[sd][key]), f"cut={cut} {tk} {sd} {key}")

    def test_benchmark_positives_preserved(self) -> None:
        # 1. JM 3m 09:45 (10_20_35 long, @-4 from 09:57) and 14:39 (10_20_35 long, exact bar)
        bs_jm3 = _load_bars("KQ.i@DCE.jm", "3m")[-500:]
        ts_jm3 = np.array([int(b["time"]) for b in bs_jm3], dtype=np.int64)
        ctx_jm3 = precompute_multi_s_v5_context(*_bars_to_arrays(bs_jm3))
        for ts_str, st_exp in [("2026-11-26 09:45", STATE_V5_MS3_REFINED), ("2026-11-26 14:39", STATE_V5_MS3_REFINED)]:
            tt = _parse_ui_ts(ts_str)
            jj = int(np.argmin(np.abs(ts_jm3 - int(tt))))
            info = evaluate_bar_multi_s_v5(ctx_jm3, jj, side=1, triad="10_20_35")
            self.assertEqual(info["state_code"], st_exp, info)
            self.assertIn(info["tier_code"], (TIER_T1_CORE, TIER_T2_GOOD), info)

        # 2. JM 5m 2026-11-24 22:55 (5_10_20 long, IT3_REFINED)
        bs_jm5 = _load_bars("KQ.i@DCE.jm", "5m")[-600:]
        ts_jm5 = np.array([int(b["time"]) for b in bs_jm5], dtype=np.int64)
        ctx_jm5 = precompute_multi_s_v5_context(*_bars_to_arrays(bs_jm5))
        jj5 = int(np.argmin(np.abs(ts_jm5 - int(_parse_ui_ts("2026-11-24 22:55")))))
        info5 = evaluate_bar_multi_s_v5(ctx_jm5, jj5, side=1, triad="5_10_20")
        self.assertEqual(info5["state_code"], STATE_V5_IT3_REFINED, info5)
        self.assertIn(info5["tier_code"], (TIER_T1_CORE, TIER_T2_GOOD), info5)

        # 3. STR-V2-0012/S-0744 (KQ.i@CZCE.OI 3m short 10_20_35)
        meta = _resolve_str_sample("STR-V2-0012/S-0744")
        self.assertIsNotNone(meta)
        bs_oi = _load_bars("KQ.i@CZCE.OI", meta["tf"])
        ts_oi = np.array([int(b["time"]) for b in bs_oi], dtype=np.int64)
        j_oi = int(np.argmin(np.abs(ts_oi - int(meta["anchor_ts"]))))
        sub_oi = bs_oi[max(0, j_oi - 400) : j_oi + 10]
        jr_oi = min(400, j_oi)
        ctx_oi = precompute_multi_s_v5_context(*_bars_to_arrays(sub_oi))
        info_oi = evaluate_bar_multi_s_v5(ctx_oi, jr_oi, side=-1, triad="10_20_35")
        self.assertEqual(info_oi["state_code"], STATE_V5_MS3_REFINED, info_oi)
        self.assertIn(info_oi["tier_code"], (TIER_T1_CORE, TIER_T2_GOOD), info_oi)

    def test_hard_negative_leaks_eliminated(self) -> None:
        checks = [
            ("KQ.i@DCE.jm", "3m", "2026-11-26 09:30", 1, "5_10_20"),
            ("KQ.i@DCE.jm", "3m", "2026-11-26 14:21", 1, "5_10_20"),
            ("KQ.i@GFEX.lc", "10m", "2026-11-25 13:30", -1, "10_20_35"),
            ("KQ.i@SHFE.br", "10m", "2026-11-25 14:50", -1, "10_20_35"),
            ("KQ.i@SHFE.ni", "3m", "2026-11-25 13:54", -1, "5_10_20"),
        ]
        for sym, tf, ts_str, sd, tr in checks:
            bs = _load_bars(sym, tf)[-1500:]
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            jj = int(np.argmin(np.abs(ts - int(_parse_ui_ts(ts_str)))))
            sub = bs[max(0, jj - 400) : jj + 10]
            jr = min(400, jj)
            ctx = precompute_multi_s_v5_context(*_bars_to_arrays(sub))
            for dj in range(-2, 3):
                kk = jr + dj
                if 0 <= kk < len(sub):
                    info = evaluate_bar_multi_s_v5(ctx, kk, side=sd, triad=tr)
                    self.assertEqual(info["state_code"], 0, f"Leak on {sym} {tf} {ts_str} {tr} dj={dj}: {info}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
