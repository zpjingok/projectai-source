"""Tests for `quant_lib.regimes.consolidation_breakout_fsm.v1` (D-59 / D-75 / D-76 / D-77)."""
from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.regimes.consolidation_breakout_fsm.v1 import (  # noqa: E402
    STATE_C0_TREND_OR_OPEN,
    STATE_C1_CONSOLIDATION,
    STATE_C2_POST_CONS_DEPARTURE,
    evaluate_bar_consolidation,
    make_regime_gate,
    precompute_consolidation_context,
    scan_consolidation_fsm,
)


def _load_bars(sym: str, cid: str, tf: str):
    return list(data_adapter.bars(PROJECT_ROOT, sym, tf, limit=0, contract_id=cid)["bars"])


def _bars_to_ohlc(bars):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class ConsolidationBreakoutFsmTests(unittest.TestCase):
    def test_ast_d75_and_decoupling(self) -> None:
        src_path = Path(__file__).resolve().with_name("v1.py")
        src = src_path.read_text(encoding="utf-8")
        tree = ast.parse(src)

        forbidden_mods = {"pandas", "datetime", "time", "zoneinfo", "pytz", "calendar"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    self.assertNotIn(root, forbidden_mods, f"Forbidden import {alias.name}")
                    self.assertFalse(alias.name.startswith("quant_lib.entries"), f"Decoupling violation: {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                root = mod.split(".")[0]
                self.assertNotIn(root, forbidden_mods, f"Forbidden import {mod}")
                self.assertFalse(mod.startswith("quant_lib.entries"), f"Decoupling violation: {mod}")
                self.assertFalse(mod.startswith("quant_lib.exits"), f"Decoupling violation: {mod}")

        for bad_tok in ("max_gap", "dt_hours", "weekday", "timestamp", "source_time", "stop_loss"):
            self.assertNotIn(bad_tok, src.lower(), f"Forbidden token {bad_tok!r} in v1.py")

    def test_causal_truncation_zero_diff(self) -> None:
        bars = _load_bars("KQ.i@CZCE.OI", "tianqin:KQ.i@CZCE.OI", "3m")[9300:9820]
        o, h, l, c = _bars_to_ohlc(bars)
        ctx_full = precompute_consolidation_context(o, h, l, c)
        fsm_full = scan_consolidation_fsm(ctx_full)

        cuts = [80, 140, 200, 260, 320, 380, 410, 435, 455, 490]
        for cut in cuts:
            ctx_c = precompute_consolidation_context(o[:cut], h[:cut], l[:cut], c[:cut])
            fsm_c = scan_consolidation_fsm(ctx_c)
            for key in ("state", "dep_dir", "cons_len", "bars_since_cons", "box_broken"):
                self.assertTrue(
                    np.array_equal(fsm_c[key], fsm_full[key][:cut]),
                    f"Causal mismatch at cut={cut} for key={key}",
                )

    def test_mirror_and_scale_invariance(self) -> None:
        bars = _load_bars("KQ.i@GFEX.lc", "tianqin:KQ.i@GFEX.lc", "60m")[2450:2760]
        o, h, l, c = _bars_to_ohlc(bars)
        ctx_base = precompute_consolidation_context(o, h, l, c)
        fsm_base = scan_consolidation_fsm(ctx_base)

        # Mirror P' = K - P (K=1e9)
        k_big = 1_000_000_000.0
        o_m = k_big - o
        h_m = k_big - l
        l_m = k_big - h
        c_m = k_big - c
        ctx_mir = precompute_consolidation_context(o_m, h_m, l_m, c_m)
        fsm_mir = scan_consolidation_fsm(ctx_mir)
        for key in ("state", "cons_len", "bars_since_cons", "box_broken"):
            self.assertTrue(np.array_equal(fsm_mir[key], fsm_base[key]), f"Mirror mismatch on {key}")
        self.assertTrue(np.array_equal(fsm_mir["dep_dir"], -fsm_base["dep_dir"]), "Mirror dep_dir not exact negation")

        # 3.7x scale invariance
        sf = 3.7
        ctx_sc = precompute_consolidation_context(o * sf, h * sf, l * sf, c * sf)
        fsm_sc = scan_consolidation_fsm(ctx_sc)
        for key in ("state", "dep_dir", "cons_len", "bars_since_cons", "box_broken"):
            self.assertTrue(np.array_equal(fsm_sc[key], fsm_base[key]), f"3.7x scale mismatch on {key}")

    def test_samples_s0744_s0584_and_s0746_contrast(self) -> None:
        gate_dir = make_regime_gate(allowed_states=(STATE_C2_POST_CONS_DEPARTURE,), require_same_dir=True, min_cons_len=10)

        # 1. S-0744: OI 3m, cons 2026-11-20 22:57 (9676) .. 2026-11-23 14:03 (9733), anchor j=9753 (1795467780), short
        bars_oi = _load_bars("KQ.i@CZCE.OI", "tianqin:KQ.i@CZCE.OI", "3m")
        times_oi = np.array([int(b["time"]) for b in bars_oi], dtype=np.int64)
        j_744 = int(np.where(times_oi == 1795467780)[0][0])
        sub_oi = bars_oi[j_744 - 300 : j_744 + 20]
        j_744_s = 300
        ctx_oi = precompute_consolidation_context(*_bars_to_ohlc(sub_oi))
        fsm_oi = scan_consolidation_fsm(ctx_oi)
        cons_slice_oi = fsm_oi["state"][j_744_s - 77 : j_744_s - 19]
        self.assertTrue(np.any(cons_slice_oi == STATE_C1_CONSOLIDATION), "S-0744 missing C1 inside consolidation window")
        info_744 = evaluate_bar_consolidation(ctx_oi, j_744_s, side=-1)
        self.assertEqual(info_744["state_code"], STATE_C2_POST_CONS_DEPARTURE)
        self.assertEqual(info_744["dep_dir"], -1)
        self.assertGreaterEqual(info_744["cons_len"], 15)
        self.assertTrue(gate_dir(ctx_oi, j_744_s, -1)[0])
        self.assertFalse(gate_dir(ctx_oi, j_744_s, 1)[0])

        # 2. S-0584: lc 60m, cons 2025-09-10 10:00 (2596) .. 2025-10-15 13:00 (2693), anchor j=2715 (1761123600), long
        bars_lc = _load_bars("KQ.i@GFEX.lc", "tianqin:KQ.i@GFEX.lc", "60m")
        times_lc = np.array([int(b["time"]) for b in bars_lc], dtype=np.int64)
        j_584 = int(np.where(times_lc == 1761123600)[0][0])
        sub_lc = bars_lc[j_584 - 300 : j_584 + 20]
        j_584_s = 300
        ctx_lc = precompute_consolidation_context(*_bars_to_ohlc(sub_lc))
        fsm_lc = scan_consolidation_fsm(ctx_lc)
        cons_slice_lc = fsm_lc["state"][j_584_s - 119 : j_584_s - 21]
        self.assertTrue(np.any(cons_slice_lc == STATE_C1_CONSOLIDATION), "S-0584 missing C1 inside consolidation window")
        info_584 = evaluate_bar_consolidation(ctx_lc, j_584_s, side=1)
        self.assertEqual(info_584["state_code"], STATE_C2_POST_CONS_DEPARTURE)
        self.assertEqual(info_584["dep_dir"], 1)
        self.assertTrue(info_584["box_broken"])
        self.assertGreaterEqual(info_584["cons_len"], 40)
        self.assertTrue(gate_dir(ctx_lc, j_584_s, 1)[0])
        self.assertFalse(gate_dir(ctx_lc, j_584_s, -1)[0])

        # 3. S-0746 contrast: IM 3m trending context (1795606020 -> j_746), must stay C0_TREND_OR_OPEN
        bars_im = _load_bars("KQ.i@CFFEX.IM", "tianqin:KQ.i@CFFEX.IM", "3m")
        times_im = np.array([int(b["time"]) for b in bars_im], dtype=np.int64)
        j_746 = int(np.where(times_im == 1795606020)[0][0])
        sub_im = bars_im[j_746 - 300 : j_746 + 10]
        j_746_s = 300
        ctx_im = precompute_consolidation_context(*_bars_to_ohlc(sub_im))
        info_746 = evaluate_bar_consolidation(ctx_im, j_746_s, side=-1)
        self.assertEqual(info_746["state_code"], STATE_C0_TREND_OR_OPEN)
        self.assertFalse(gate_dir(ctx_im, j_746_s, -1)[0])


if __name__ == "__main__":
    unittest.main()
