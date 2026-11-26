"""Tests for `quant_lib.regimes.climax_orbit_fsm.v1` (D-59 / D-75 / D-76 / D-77)."""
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
from quant_lib.regimes.climax_orbit_fsm.v1 import (  # noqa: E402
    STATE_R2_STEADY_ORBIT,
    STATE_R3_CLIMAX_DETACH,
    evaluate_bar_climax_orbit,
    make_regime_gate,
    precompute_climax_orbit_context,
    scan_climax_orbit_fsm,
)


def _load_bars(sym: str, cid: str, tf: str):
    return list(data_adapter.bars(PROJECT_ROOT, sym, tf, limit=0, contract_id=cid)["bars"])


def _bars_to_ohlc(bars):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class ClimaxOrbitFsmTests(unittest.TestCase):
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
                    self.assertFalse(alias.name.startswith("quant_lib.entries"))
                    self.assertFalse(alias.name.startswith("quant_lib.exits"))
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                root = mod.split(".")[0]
                self.assertNotIn(root, forbidden_mods, f"Forbidden import {mod}")
                self.assertFalse(mod.startswith("quant_lib.entries"))
                self.assertFalse(mod.startswith("quant_lib.exits"))

        for bad_tok in ("max_gap", "dt_hours", "weekday", "timestamp", "source_time", "stop_loss"):
            self.assertNotIn(bad_tok, src.lower(), f"Forbidden token {bad_tok!r} in v1.py")

    def test_causal_truncation_zero_diff(self) -> None:
        bars = _load_bars("KQ.i@CZCE.OI", "tianqin:KQ.i@CZCE.OI", "3m")[9350:9800]
        o, h, l, c = _bars_to_ohlc(bars)
        ctx_full = precompute_climax_orbit_context(o, h, l, c)
        fsm_full = scan_climax_orbit_fsm(ctx_full)

        cuts = [80, 140, 200, 260, 320, 380, 405, 407, 409, 430]
        for cut in cuts:
            ctx_c = precompute_climax_orbit_context(o[:cut], h[:cut], l[:cut], c[:cut])
            fsm_c = scan_climax_orbit_fsm(ctx_c)
            self.assertTrue(np.array_equal(fsm_c["state"], fsm_full["state"][:cut]))
            self.assertTrue(np.array_equal(fsm_c["state_dir"], fsm_full["state_dir"][:cut]))
            for sd in (1, -1):
                for key in ("state", "climax_onset", "climax_opp_bar_sig", "climax_ma3_exit_sig", "run_bars"):
                    self.assertTrue(
                        np.array_equal(fsm_c[sd][key], fsm_full[sd][key][:cut]),
                        f"Causal mismatch at cut={cut} side={sd} key={key}",
                    )

    def test_mirror_and_scale_invariance(self) -> None:
        bars = _load_bars("KQ.i@GFEX.lc", "tianqin:KQ.i@GFEX.lc", "60m")[2450:2760]
        o, h, l, c = _bars_to_ohlc(bars)
        ctx_base = precompute_climax_orbit_context(o, h, l, c)
        fsm_base = scan_climax_orbit_fsm(ctx_base)

        for k_val in (120000.0, 1_000_000_000.0):
            ctx_mir = precompute_climax_orbit_context(k_val - o, k_val - l, k_val - h, k_val - c)
            fsm_mir = scan_climax_orbit_fsm(ctx_mir)
            self.assertTrue(np.array_equal(fsm_mir["state"], fsm_base["state"]), f"Mirror K={k_val} state mismatch")
            self.assertTrue(np.array_equal(fsm_mir["state_dir"], -fsm_base["state_dir"]), f"Mirror K={k_val} dir mismatch")
            for sd in (1, -1):
                for key in ("state", "climax_onset", "climax_was_silky", "climax_opp_bar_sig", "climax_ma3_exit_sig", "run_bars"):
                    self.assertTrue(
                        np.array_equal(fsm_mir[-sd][key], fsm_base[sd][key]),
                        f"Mirror K={k_val} mismatch side={sd} key={key}",
                    )

        sf = 3.7
        ctx_sc = precompute_climax_orbit_context(o * sf, h * sf, l * sf, c * sf)
        fsm_sc = scan_climax_orbit_fsm(ctx_sc)
        self.assertTrue(np.array_equal(fsm_sc["state"], fsm_base["state"]))
        self.assertTrue(np.array_equal(fsm_sc["state_dir"], fsm_base["state_dir"]))
        for sd in (1, -1):
            for key in ("state", "climax_onset", "climax_opp_bar_sig", "climax_ma3_exit_sig"):
                self.assertTrue(np.array_equal(fsm_sc[sd][key], fsm_base[sd][key]))

    def test_oi_3m_slow_vs_climax_and_ma3_exit(self) -> None:
        bars_oi = _load_bars("KQ.i@CZCE.OI", "tianqin:KQ.i@CZCE.OI", "3m")
        times_oi = np.array([int(b["time"]) for b in bars_oi], dtype=np.int64)
        j_744 = int(np.where(times_oi == 1795467780)[0][0])  # 2026-11-23 21:03 (9753)
        off = j_744 - 300
        sub = bars_oi[off : j_744 + 25]
        ctx = precompute_climax_orbit_context(*_bars_to_ohlc(sub))
        fsm = scan_climax_orbit_fsm(ctx)[-1]

        # Slow drop segment 9730..9744 (23 bars .. 9 bars before 9753): zero climax
        s_slow0 = 300 - (j_744 - 9730)
        s_slow1 = 300 - (j_744 - 9744)
        self.assertEqual(int(np.sum(fsm["state"][s_slow0 : s_slow1 + 1] == STATE_R3_CLIMAX_DETACH)), 0)

        # Climax segment 9753..9758
        j_s = 300
        self.assertFalse(bool(fsm["climax_onset"][j_s]))          # 9753 (21:03)
        self.assertTrue(bool(fsm["climax_onset"][j_s + 2]))       # 9755 (21:09)
        self.assertEqual(int(fsm["state"][j_s + 2]), STATE_R3_CLIMAX_DETACH)
        self.assertTrue(bool(fsm["climax_opp_bar_sig"][j_s + 3])) # 9756 (21:12)
        self.assertEqual(int(fsm["state"][j_s + 4]), STATE_R3_CLIMAX_DETACH)
        self.assertTrue(bool(fsm["climax_ma3_exit_sig"][j_s + 4]))  # 9757 (21:15) C > MA3
        self.assertNotEqual(int(fsm["state"][j_s + 5]), STATE_R3_CLIMAX_DETACH)  # 9758 disarmed

        info_9757 = evaluate_bar_climax_orbit(ctx, j_s + 4, side=-1)
        self.assertEqual(info_9757["state_code"], STATE_R3_CLIMAX_DETACH)
        self.assertTrue(info_9757["climax_ma3_exit_sig"])

    def test_sh_s120m_orbit_and_climax_plus_s0584_s0746(self) -> None:
        # 1. SH s120m: Phase I 1014..1075 orbit hold, Phase II 1079..1088 climax episodes
        bars_sh = _load_bars("KQ.i@CZCE.SH", "tianqin:KQ.i@CZCE.SH", "s120m")
        sub_sh = bars_sh[900:1105]
        ctx_sh = precompute_climax_orbit_context(*_bars_to_ohlc(sub_sh))
        sh_dn = scan_climax_orbit_fsm(ctx_sh)[-1]
        p1_0, p1_1 = 1014 - 900, 1075 - 900
        self.assertEqual(int(np.sum(sh_dn["state"][p1_0 : p1_1 + 1] == STATE_R3_CLIMAX_DETACH)), 0)
        self.assertGreater(int(np.sum(sh_dn["state"][p1_0 : p1_1 + 1] == STATE_R2_STEADY_ORBIT)), 10)

        # Climax 1 (1079..1081) -> returns to R2_STEADY_ORBIT at 1082
        self.assertTrue(bool(sh_dn["climax_onset"][1079 - 900]))
        self.assertTrue(bool(sh_dn["climax_ma3_exit_sig"][1081 - 900]))
        self.assertEqual(int(sh_dn["state"][1082 - 900]), STATE_R2_STEADY_ORBIT)

        # Climax 2 (1087..1088)
        self.assertTrue(bool(sh_dn["climax_onset"][1087 - 900]))
        self.assertTrue(bool(sh_dn["climax_ma3_exit_sig"][1088 - 900]))

        # 2. S-0584 (GFEX.lc 60m, long): must hold R2_STEADY_ORBIT with 0 climax triggers
        bars_lc = _load_bars("KQ.i@GFEX.lc", "tianqin:KQ.i@GFEX.lc", "60m")
        times_lc = np.array([int(b["time"]) for b in bars_lc], dtype=np.int64)
        j_584 = int(np.where(times_lc == 1761123600)[0][0]) - 1  # 2714
        sub_lc = bars_lc[j_584 - 150 : j_584 + 35]
        ctx_lc = precompute_climax_orbit_context(*_bars_to_ohlc(sub_lc))
        lc_up = scan_climax_orbit_fsm(ctx_lc)[1]
        self.assertEqual(int(np.sum(lc_up["state"][150:175] == STATE_R3_CLIMAX_DETACH)), 0)
        self.assertGreater(int(np.sum(lc_up["state"][150:175] == STATE_R2_STEADY_ORBIT)), 15)

        # 3. S-0746 (CFFEX.IM 3m, short): must transition into R2_STEADY_ORBIT with 0 climax triggers
        bars_im = _load_bars("KQ.i@CFFEX.IM", "tianqin:KQ.i@CFFEX.IM", "3m")
        times_im = np.array([int(b["time"]) for b in bars_im], dtype=np.int64)
        j_746 = int(np.where(times_im == 1795606020)[0][0])
        sub_im = bars_im[j_746 - 150 : j_746 + 30]
        ctx_im = precompute_climax_orbit_context(*_bars_to_ohlc(sub_im))
        im_dn = scan_climax_orbit_fsm(ctx_im)[-1]
        self.assertEqual(int(np.sum(im_dn["state"][150:177] == STATE_R3_CLIMAX_DETACH)), 0)
        self.assertGreater(int(np.sum(im_dn["state"][150:177] == STATE_R2_STEADY_ORBIT)), 10)

        gate = make_regime_gate(forbid_climax=True)
        ok_im, _ = gate(ctx_im, 150, -1)
        self.assertIsInstance(ok_im, bool)


if __name__ == "__main__":
    unittest.main()
