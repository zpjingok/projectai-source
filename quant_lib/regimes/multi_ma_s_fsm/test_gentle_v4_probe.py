"""Unit, AST purity, invariance, causal truncation & Gate-1 anchor tests for `gentle_v4_probe`."""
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
from quant_lib.regimes.multi_ma_s_fsm.gate1_samples_check import _parse_ui_ts  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.gentle_v4_probe import (  # noqa: E402
    eval_gentle_v4_at_bar,
    precompute_multi_s_v5_context,
    scan_gentle_v4_fsm,
)

_FROZEN_SHAS = {
    "quant_lib/regimes/single_ma_s_fsm/v1.py": "eb60a34b80cd",
    "quant_lib/regimes/multi_ma_s_fsm/v1.py": "dab1f988dd06",
    "quant_lib/regimes/multi_ma_s_fsm/v2.py": "ecc8a253a37b",
    "quant_lib/regimes/multi_ma_s_fsm/v3.py": "41e7977db8da",
    "quant_lib/regimes/multi_ma_s_fsm/v4.py": "59ab4d78fa19",
    "quant_lib/regimes/multi_ma_s_fsm/v5_ignition_refined.py": "69ceb916d446",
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


class TestGentleV4Probe(unittest.TestCase):
    def test_ast_purity_and_frozen_shas(self) -> None:
        path = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/gentle_v4_probe.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        doc = ast.get_docstring(tree) or ""
        self.assertGreater(len(doc), 50)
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
            self.assertEqual(got, exp_sha, f"Frozen file {rel} changed: {got} != {exp_sha}")

    def test_affine_mirror_and_scale_invariance(self) -> None:
        bars = _load_bars("KQ.i@DCE.jm", "3m")[-1200:]
        o, h, l, c = _bars_to_arrays(bars)
        ctx_o = precompute_multi_s_v5_context(o, h, l, c)
        ctx_m = precompute_multi_s_v5_context(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c)
        ctx_s = precompute_multi_s_v5_context(o * 2.75, h * 2.75, l * 2.75, c * 2.75)

        for tk in DEFAULT_TRIADS:
            fo = scan_gentle_v4_fsm(ctx_o, triad=tk)
            fm = scan_gentle_v4_fsm(ctx_m, triad=tk)
            fs = scan_gentle_v4_fsm(ctx_s, triad=tk)
            for sd in (1, -1):
                for key in ("w1_mask", "tier", "passed_g1", "passed_g2", "passed_g3", "passed_m1"):
                    self.assertTrue(np.array_equal(fo[sd][key], fm[-sd][key]), f"mirror {tk} {sd} {key}")
                    self.assertTrue(np.array_equal(fo[sd][key], fs[sd][key]), f"scale {tk} {sd} {key}")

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
                ff = scan_gentle_v4_fsm(ctx_full, triad=tk)
                fc = scan_gentle_v4_fsm(ctx_cut, triad=tk)
                for sd in (1, -1):
                    for key in ("w1_mask", "passed_g1", "passed_g2", "passed_g3", "passed_m1"):
                        self.assertTrue(np.array_equal(ff[sd][key][:cut], fc[sd][key]), f"cut={cut} {tk} {sd} {key}")

    def test_gate1_anchors_and_wb_block(self) -> None:
        bs_jm3 = _load_bars("KQ.i@DCE.jm", "3m")[-500:]
        ts_jm3 = np.array([int(b["time"]) for b in bs_jm3], dtype=np.int64)
        ctx_jm3 = precompute_multi_s_v5_context(*_bars_to_arrays(bs_jm3))
        for ts_str in ("2026-11-26 09:45", "2026-11-26 14:39"):
            jj = int(np.argmin(np.abs(ts_jm3 - int(_parse_ui_ts(ts_str)))))
            ev = eval_gentle_v4_at_bar(ctx_jm3, 1, "10_20_35", jj)
            self.assertTrue(ev["passed_g1"], ev)

        bs_br = _load_bars("KQ.i@SHFE.br", "10m")[-1500:]
        ts_br = np.array([int(b["time"]) for b in bs_br], dtype=np.int64)
        j_br = int(np.argmin(np.abs(ts_br - int(_parse_ui_ts("2026-11-25 14:50")))))
        sub_br = bs_br[max(0, j_br - 400) : j_br + 10]
        jr_br = min(400, j_br)
        ctx_br = precompute_multi_s_v5_context(*_bars_to_arrays(sub_br))
        ev_br = eval_gentle_v4_at_bar(ctx_br, -1, "10_20_35", jr_br)
        self.assertFalse(ev_br["passed_g1"], ev_br)
        self.assertFalse(ev_br["passed_g2"], ev_br)
        self.assertFalse(ev_br["passed_g3"], ev_br)


if __name__ == "__main__":
    unittest.main(verbosity=2)
