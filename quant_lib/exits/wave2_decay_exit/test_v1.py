"""Unit & P0 invariance tests for `quant_lib/exits/wave2_decay_exit/v1.py`."""
from __future__ import annotations

import ast
import datetime as dt
import pathlib
import sys
import unittest

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.exits.wave2_decay_exit import (  # noqa: E402
    evaluate_exit_trigger,
    precompute_wave2_decay_context,
)


def _bj_ts(s: str) -> int:
    return int(dt.datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())


class TestWave2DecayExitV1(unittest.TestCase):
    def test_ast_pure_ohlc_and_docstring(self) -> None:
        src = (_ROOT / "quant_lib/exits/wave2_decay_exit/v1.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        doc = ast.get_docstring(tree) or ""
        self.assertGreater(len(doc), 100)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    self.assertNotIn(a.name.split(".")[0], {"datetime", "time", "pandas", "zoneinfo", "pytz"})
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], {"datetime", "time", "pandas", "zoneinfo", "pytz"})
            elif isinstance(node, ast.Name):
                self.assertNotIn("max_gap", node.id.lower())

    def test_affine_mirror_and_scale_invariance(self) -> None:
        bars = data_adapter.bars(_ROOT, "KQ.i@CZCE.SH", "15m", limit=100000, contract_id="tianqin:KQ.i@CZCE.SH")["bars"][-800:]
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        K = 20000.0
        scale = 2.5

        w_orig = precompute_wave2_decay_context(o, h, l, c, f=5, m=10, s=20)
        w_mir = precompute_wave2_decay_context(K - o, K - l, K - h, K - c, f=5, m=10, s=20)
        w_scl = precompute_wave2_decay_context(o * scale, h * scale, l * scale, c * scale, f=5, m=10, s=20)

        for key in ("w2_decay_mask", "ma_arctop_mask"):
            for sd in (1, -1):
                self.assertEqual(int(np.sum(w_orig[key][sd] != w_mir[key][-sd])), 0, f"{key} side={sd} mirror mismatch")
                self.assertEqual(int(np.sum(w_orig[key][sd] != w_scl[key][sd])), 0, f"{key} side={sd} scale mismatch")

    def test_strict_causal_truncation(self) -> None:
        bars = data_adapter.bars(_ROOT, "KQ.i@CZCE.SH", "15m", limit=100000, contract_id="tianqin:KQ.i@CZCE.SH")["bars"][-600:]
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        w_full = precompute_wave2_decay_context(o, h, l, c, f=5, m=10, s=20)
        for cut in (200, 300, 400, 480, 540, 580):
            w_cut = precompute_wave2_decay_context(o[:cut], h[:cut], l[:cut], c[:cut], f=5, m=10, s=20)
            for key in ("w2_decay_mask", "ma_arctop_mask"):
                for sd in (1, -1):
                    self.assertEqual(int(np.sum(w_full[key][sd][:cut] != w_cut[key][sd])), 0)

    def test_sh_15m_decay_and_ru_10m_arctop(self) -> None:
        # 1) SH 15m 2026-11-23 10:45~14:30 short Wave-2 decay
        bars_sh = data_adapter.bars(_ROOT, "KQ.i@CZCE.SH", "15m", limit=100000, contract_id="tianqin:KQ.i@CZCE.SH")["bars"]
        t_sh = np.array([int(b["time"]) for b in bars_sh], dtype=np.int64)
        o_sh = np.array([float(b["open"]) for b in bars_sh], dtype=np.float64)
        h_sh = np.array([float(b["high"]) for b in bars_sh], dtype=np.float64)
        l_sh = np.array([float(b["low"]) for b in bars_sh], dtype=np.float64)
        c_sh = np.array([float(b["close"]) for b in bars_sh], dtype=np.float64)
        w_sh = precompute_wave2_decay_context(o_sh, h_sh, l_sh, c_sh, f=5, m=10, s=20)
        win_sh = (t_sh >= _bj_ts("2026-11-23 10:45")) & (t_sh <= _bj_ts("2026-11-23 14:30"))
        self.assertGreater(int(np.sum(w_sh["w2_decay_mask"][-1][win_sh])), 0, "Expected SH 15m short w2_decay_mask hit")

        # 2) RU 10m 2026-11-24 09:40~10:10 long MA10 rounded-top rollover
        bars_ru = data_adapter.bars(_ROOT, "KQ.i@SHFE.ru", "10m", limit=100000, contract_id="tianqin:KQ.i@SHFE.ru")["bars"]
        t_ru = np.array([int(b["time"]) for b in bars_ru], dtype=np.int64)
        o_ru = np.array([float(b["open"]) for b in bars_ru], dtype=np.float64)
        h_ru = np.array([float(b["high"]) for b in bars_ru], dtype=np.float64)
        l_ru = np.array([float(b["low"]) for b in bars_ru], dtype=np.float64)
        c_ru = np.array([float(b["close"]) for b in bars_ru], dtype=np.float64)
        w_ru = precompute_wave2_decay_context(o_ru, h_ru, l_ru, c_ru, f=5, m=10, s=20)
        win_ru = (t_ru >= _bj_ts("2026-11-24 09:40")) & (t_ru <= _bj_ts("2026-11-24 10:10"))
        arc_idxs = np.where(win_ru & w_ru["ma_arctop_mask"][1])[0]
        self.assertGreater(len(arc_idxs), 0, "Expected RU 10m MA10 arctop rollover hit")
        act = evaluate_exit_trigger(w_ru, int(arc_idxs[0]), 1, policy="W2_ArcTopRollTP", current_gross_r=0.70)
        self.assertEqual(act["action"], "CLOSE_AT_BAR")


if __name__ == "__main__":
    unittest.main()
