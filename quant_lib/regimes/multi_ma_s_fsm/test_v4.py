"""Unit, P0 invariance, causal truncation, frozen SHA & Gate-1 anchor tests for `multi_ma_s_fsm.v4`."""
from __future__ import annotations

import ast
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
from quant_lib.regimes.multi_ma_s_fsm.v3 import TIER_T1_CORE, TIER_T2_GOOD, decode_defect_mask  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v4 import (  # noqa: E402
    STATE_MS3_S_TURN_CONFIRM,
    evaluate_bar_multi_s_v4,
    precompute_multi_s_v4_context,
    scan_multi_ma_s_v4_fsm,
)

_MODULE_FILES = [
    _ROOT / "quant_lib/regimes/multi_ma_s_fsm/v4.py",
]

_FROZEN_SHAS = {
    "quant_lib/regimes/single_ma_s_fsm/v1.py": "eb60a34b80cd",
    "quant_lib/regimes/multi_ma_s_fsm/v1.py": "dab1f988dd06",
    "quant_lib/regimes/multi_ma_s_fsm/v2.py": "ecc8a253a37b",
    "quant_lib/regimes/multi_ma_s_fsm/v3.py": "41e7977db8da",
}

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


class TestMultiMaSFsmV4(unittest.TestCase):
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

    def test_frozen_dependencies_sha12_unchanged(self) -> None:
        for rel, exp_sha in _FROZEN_SHAS.items():
            got = hashlib.sha256((_ROOT / rel).read_bytes()).hexdigest()[:12]
            self.assertEqual(got, exp_sha, f"Frozen dependency {rel} changed: {got} != {exp_sha}")

    def test_affine_mirror_and_scale_invariance(self) -> None:
        bars_1 = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        bars_2 = _load_bars("KQ.i@SHFE.ru", "5m", "tianqin:KQ.i@SHFE.ru")[-1200:]

        int_keys = ("state", "tier", "defect_mask", "n_defects", "n_ma_pos", "wall_ahead", "charge_tag")
        flt_keys = ("atr_comp_pre", "er_pre80", "min_c_vs_mm", "vo_vm", "t01_p", "t23_p", "ma_run_p")

        for label, bars in (("DCE.p2701_1d", bars_1), ("SHFE.ru_5m", bars_2)):
            o, h, l, c = _bars_to_arrays(bars)
            ctx_o = precompute_multi_s_v4_context(o, h, l, c)
            ctx_m = precompute_multi_s_v4_context(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c)
            ctx_s = precompute_multi_s_v4_context(o * 2.75, h * 2.75, l * 2.75, c * 2.75)

            for tk in DEFAULT_TRIADS:
                fo = scan_multi_ma_s_v4_fsm(ctx_o, triad=tk)
                fm = scan_multi_ma_s_v4_fsm(ctx_m, triad=tk)
                fs = scan_multi_ma_s_v4_fsm(ctx_s, triad=tk)
                for sd in (1, -1):
                    for key in int_keys:
                        self.assertTrue(np.array_equal(fo[sd][key], fm[-sd][key]), f"{label} mirror {tk} {sd} {key}")
                        self.assertTrue(np.array_equal(fo[sd][key], fs[sd][key]), f"{label} scale {tk} {sd} {key}")
                    for key in flt_keys:
                        self.assertTrue(
                            np.allclose(fo[sd][key], fm[-sd][key], atol=1e-11, rtol=1e-11, equal_nan=True),
                            f"{label} mirror float {tk} {sd} {key}",
                        )
                        self.assertTrue(
                            np.allclose(fo[sd][key], fs[sd][key], atol=1e-11, rtol=1e-11, equal_nan=True),
                            f"{label} scale float {tk} {sd} {key}",
                        )

    def test_strict_causal_truncation(self) -> None:
        bars = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        o, h, l, c = _bars_to_arrays(bars)
        n = len(c)
        ctx_full = precompute_multi_s_v4_context(o, h, l, c)
        cuts = [max(185, int(n * frac)) for frac in (0.38, 0.46, 0.54, 0.62, 0.70, 0.78, 0.86, 0.94, 0.97, 0.99)]

        int_keys = ("state", "tier", "defect_mask", "n_defects", "n_ma_pos", "wall_ahead", "charge_tag")
        flt_keys = ("atr_comp_pre", "er_pre80", "min_c_vs_mm", "vo_vm", "t01_p", "t23_p", "ma_run_p")

        for cut in cuts:
            ctx_cut = precompute_multi_s_v4_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for tk in DEFAULT_TRIADS:
                ff = scan_multi_ma_s_v4_fsm(ctx_full, triad=tk)
                fc = scan_multi_ma_s_v4_fsm(ctx_cut, triad=tk)
                for sd in (1, -1):
                    for key in int_keys:
                        self.assertTrue(
                            np.array_equal(ff[sd][key][:cut], fc[sd][key]),
                            f"Causal int diff cut={cut} {tk} {sd} {key}",
                        )
                    for key in flt_keys:
                        self.assertTrue(
                            np.allclose(ff[sd][key][:cut], fc[sd][key], atol=1e-12, rtol=1e-12, equal_nan=True),
                            f"Causal float diff cut={cut} {tk} {sd} {key}",
                        )

    def test_d6_d2_fix_and_regression_anchors(self) -> None:
        import datetime as dt
        import json

        # 1. KQ.i@DCE.jm 3m 2026-11-26 09:45 & 14:39 -> both rescued to T1_CORE (0 defects)
        bs_jm = _load_bars("KQ.i@DCE.jm", "3m", "tianqin:KQ.i@DCE.jm")
        ts_jm = np.array([int(b["time"]) for b in bs_jm], dtype=np.int64)
        ctx_jm = precompute_multi_s_v4_context(*_bars_to_arrays(bs_jm))

        for hm in ("2026-11-26 09:45", "2026-11-26 14:39"):
            t_anc = int(dt.datetime.strptime(hm, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
            j = int(np.argmin(np.abs(ts_jm - t_anc)))
            info = evaluate_bar_multi_s_v4(ctx_jm, j, side=1, triad="10_20_35")
            self.assertEqual(info["state_code"], STATE_MS3_S_TURN_CONFIRM, hm)
            self.assertEqual(info["tier_code"], TIER_T1_CORE, f"{hm} -> {info}")
            self.assertEqual(info["n_defects"], 0, f"{hm} defects={info['defects']}")
            self.assertLess(info["vo_vm"], 0.85, hm)

        # 2. STR-V2-0012/S-0624 -> D6 rescued -> T1_CORE; S-0628 -> T1_CORE
        sdir = next((_ROOT / "strategy-research-v2").glob("STR-V2-0012*")) / "系统记录/samples"
        for sid in ("S-0624", "S-0628"):
            ms = [p for p in sdir.rglob(f"*{sid}*.json") if "revisions" not in p.parts]
            dj = json.loads(ms[0].read_text(encoding="utf-8"))
            sym = dj["contract_id"].split(":", 1)[-1]
            bs = _load_bars(sym, dj["timeframe"], dj["contract_id"])
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            anc = int(dj.get("main_judgment_time") or dj["entry_time"])
            jg = int(np.argmin(np.abs(ts - anc)))
            sd = 1 if dj["direction"] == "long" else -1
            ctx = precompute_multi_s_v4_context(*_bars_to_arrays(bs))
            fsm = scan_multi_ma_s_v4_fsm(ctx, "10_20_35")[sd]
            hits = [k for k in range(jg - 4, jg + 4) if fsm["state"][k] == STATE_MS3_S_TURN_CONFIRM]
            self.assertTrue(len(hits) >= 1, sid)
            info = evaluate_bar_multi_s_v4(ctx, hits[0], side=sd, triad="10_20_35")
            self.assertEqual(info["tier_code"], TIER_T1_CORE, f"{sid}: {info}")

        # 3. WB_20261125_SHFE_br_10m_1450_short (ut_m=0.48 < 0.50) must still flag D2_mid_angle (not T1_CORE)
        bs_br = _load_bars("KQ.i@SHFE.br", "10m", "tianqin:KQ.i@SHFE.br")
        ts_br = np.array([int(b["time"]) for b in bs_br], dtype=np.int64)
        t_br = int(dt.datetime.strptime("2026-11-25 14:50", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
        j_br = int(np.argmin(np.abs(ts_br - t_br)))
        ctx_br = precompute_multi_s_v4_context(*_bars_to_arrays(bs_br))
        info_br = evaluate_bar_multi_s_v4(ctx_br, j_br, side=-1, triad="10_20_35")
        self.assertEqual(info_br["tier_code"], TIER_T2_GOOD, info_br)
        self.assertIn("D2_mid_angle", decode_defect_mask(info_br["defect_mask"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
