"""Unit and P0 invariance tests for `quant_lib.regimes.meso_wave_evolution.v1`."""
from __future__ import annotations

import ast
import datetime as dt
import sys
import unittest
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.regimes.meso_wave_evolution import (  # noqa: E402
    SCALES,
    evaluate_bar_meso,
    scan_all_scales,
    scan_meso_wave_evolution,
)


def _bj_ts(s: str) -> int:
    return int(dt.datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())


def _load_arrays(symbol: str, tf: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    bars = data_adapter.bars(
        PROJECT_ROOT, symbol, tf, limit=100000, contract_id=f"tianqin:{symbol}"
    )["bars"]
    t = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return t, o, h, l, c


class TestMesoWaveEvolutionV1(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sh_t, cls.sh_o, cls.sh_h, cls.sh_l, cls.sh_c = _load_arrays("KQ.i@CZCE.SH", "15m")
        cls.im_t, cls.im_o, cls.im_h, cls.im_l, cls.im_c = _load_arrays("KQ.i@CFFEX.IM", "240m")
        cls.sn_t, cls.sn_o, cls.sn_h, cls.sn_l, cls.sn_c = _load_arrays("KQ.i@SHFE.sn", "15m")

    def test_ast_pure_ohlc_no_calendar(self) -> None:
        v1_path = PROJECT_ROOT / "quant_lib/regimes/meso_wave_evolution/v1.py"
        src = v1_path.read_text(encoding="utf-8")
        tree = ast.parse(src)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        forbidden = {"datetime", "time", "calendar", "zoneinfo", "pandas", "live_monitor", "e08_backtest"}
        self.assertTrue(imported.isdisjoint(forbidden), f"Forbidden imports found: {imported & forbidden}")
        self.assertNotIn("max_gap", src)

    def test_affine_mirror_and_scale_invariance(self) -> None:
        o, h, l, c = self.sh_o[-350:], self.sh_h[-350:], self.sh_l[-350:], self.sh_c[-350:]
        K = 5000.0
        scale_factor = 2.5

        base_pos = scan_all_scales(o, h, l, c, side=1)
        mir_neg = scan_all_scales(K - o, K - l, K - h, K - c, side=-1)
        scaled_pos = scan_all_scales(scale_factor * o, scale_factor * h, scale_factor * l, scale_factor * c, side=1)

        for sk in SCALES:
            self.assertEqual(base_pos[sk]["states"], mir_neg[sk]["states"], f"Mirror states diff on {sk}")
            self.assertEqual(base_pos[sk]["subtags"], mir_neg[sk]["subtags"], f"Mirror subtags diff on {sk}")
            self.assertEqual(base_pos[sk]["states"], scaled_pos[sk]["states"], f"Scale states diff on {sk}")
            for flag in ("allow_trend_entry", "override_counter_river", "tighten_open_exit", "ban_climax_chase"):
                np.testing.assert_array_equal(base_pos[sk][flag], mir_neg[sk][flag])
                np.testing.assert_array_equal(base_pos[sk][flag], scaled_pos[sk][flag])
            for arr_key in ("vm", "vs", "vem", "ves", "ng_fm", "ng_ms", "stretch_m"):
                np.testing.assert_allclose(base_pos[sk][arr_key], mir_neg[sk][arr_key], atol=1e-12, equal_nan=True)
                np.testing.assert_allclose(base_pos[sk][arr_key], scaled_pos[sk][arr_key], atol=1e-12, equal_nan=True)

    def test_strict_causal_right_truncation(self) -> None:
        o, h, l, c = self.sh_o[-350:], self.sh_h[-350:], self.sh_l[-350:], self.sh_c[-350:]
        full_short = scan_all_scales(o, h, l, c, side=-1)
        for cut in (120, 180, 240, 290, 320, 340):
            trunc = scan_all_scales(o[:cut], h[:cut], l[:cut], c[:cut], side=-1)
            for sk in SCALES:
                self.assertEqual(trunc[sk]["states"], full_short[sk]["states"][:cut], f"Trunc states diff at {cut}/{sk}")
                self.assertEqual(trunc[sk]["subtags"], full_short[sk]["subtags"][:cut], f"Trunc subtags diff at {cut}/{sk}")
                np.testing.assert_array_equal(trunc[sk]["tighten_open_exit"], full_short[sk]["tighten_open_exit"][:cut])

    def test_sh_15m_empirical_benchmarks(self) -> None:
        res_short = scan_all_scales(self.sh_o, self.sh_h, self.sh_l, self.sh_c, side=-1)
        res_long = scan_all_scales(self.sh_o, self.sh_h, self.sh_l, self.sh_c, side=1)

        # 1. 11-23 10:45..14:30 short must trigger S3_DECAY_OR_TS on 5_10_20 (including 14:15 bar 1795443300)
        #    and 10_20_35 must catch Turtle Soup at 11:00 / 13:30
        ts_1045 = _bj_ts("2026-11-23 10:45")
        ts_1430 = _bj_ts("2026-11-23 14:30")
        idx_1415 = int(np.where(self.sh_t == 1795443300)[0][0])
        self.assertEqual(res_short["5_10_20"]["states"][idx_1415], "S3_DECAY_OR_TS")
        self.assertTrue(bool(res_short["5_10_20"]["tighten_open_exit"][idx_1415]))

        win_decay = np.where((self.sh_t >= ts_1045) & (self.sh_t <= ts_1430))[0]
        self.assertTrue(all(res_short["5_10_20"]["states"][k] == "S3_DECAY_OR_TS" for k in win_decay))
        self.assertTrue(any(res_short["10_20_35"]["states"][k] == "S3_DECAY_OR_TS" for k in win_decay))

        # 2. 11-23 22:00..22:45 and 11-24 09:15..09:45 long 10_20_35 catches S4_ARC_REVERSAL
        win_arc_1 = np.where((self.sh_t >= _bj_ts("2026-11-23 22:00")) & (self.sh_t <= _bj_ts("2026-11-23 22:45")))[0]
        win_arc_2 = np.where((self.sh_t >= _bj_ts("2026-11-24 09:15")) & (self.sh_t <= _bj_ts("2026-11-24 09:45")))[0]
        win_arc = np.concatenate([win_arc_1, win_arc_2])
        self.assertGreaterEqual(len(win_arc), 7)
        self.assertTrue(all(res_long["10_20_35"]["states"][k] == "S4_ARC_REVERSAL" for k in win_arc))
        self.assertTrue(all(bool(res_long["10_20_35"]["override_counter_river"][k]) for k in win_arc))

        # 3. 11-24 22:30..11-25 11:15 long achieves triple-scale S1_BENIGN_WALK
        win_walk = np.where((self.sh_t >= _bj_ts("2026-11-24 22:30")) & (self.sh_t <= _bj_ts("2026-11-25 11:15")))[0]
        self.assertGreaterEqual(len(win_walk), 10)
        for k in win_walk:
            ev = evaluate_bar_meso(res_long, int(k))
            for sk in SCALES:
                self.assertEqual(ev[sk]["state"], "S1_BENIGN_WALK", f"Expected S1_BENIGN_WALK at idx={k} {sk}, got {ev[sk]}")

        # 4. Climax burst 11-24 21:15..22:00 triggers S5_OVERFAST_CLIMAX on 5_10_20 without killing 10_20_35 walk
        idx_2115 = int(np.where(self.sh_t == _bj_ts("2026-11-24 21:15"))[0][0])
        self.assertEqual(res_long["5_10_20"]["states"][idx_2115], "S5_OVERFAST_CLIMAX")
        self.assertTrue(bool(res_long["5_10_20"]["ban_climax_chase"][idx_2115]))
        self.assertFalse(bool(res_long["5_10_20"]["tighten_open_exit"][idx_2115]))
        self.assertEqual(res_long["10_20_35"]["states"][idx_2115], "S1_BENIGN_WALK")

    def test_protected_fattail_benchmarks_no_false_decay(self) -> None:
        # IM 240m (+18.70R): dj=0..7 must never fire S3_DECAY_OR_TS on 5_10_20 or 10_20_35
        im_res = scan_all_scales(self.im_o, self.im_h, self.im_l, self.im_c, side=1)
        j_im = int(np.argmin(np.abs(self.im_t - 1751544000)))
        for k in range(j_im, j_im + 8):
            self.assertNotEqual(im_res["5_10_20"]["states"][k], "S3_DECAY_OR_TS")
            self.assertNotEqual(im_res["10_20_35"]["states"][k], "S3_DECAY_OR_TS")
            self.assertIn(im_res["5_10_20"]["states"][k], ("S1_BENIGN_WALK", "S2_BENIGN_RELAY"))

        # sn 15m (+5.81R): dj=0..7 must never fire S3_DECAY_OR_TS on 5_10_20 or 10_20_35
        sn_res = scan_all_scales(self.sn_o, self.sn_h, self.sn_l, self.sn_c, side=-1)
        j_sn = int(np.argmin(np.abs(self.sn_t - 1794992400)))
        for k in range(j_sn, j_sn + 8):
            self.assertNotEqual(sn_res["5_10_20"]["states"][k], "S3_DECAY_OR_TS")
            self.assertNotEqual(sn_res["10_20_35"]["states"][k], "S3_DECAY_OR_TS")
            self.assertIn(sn_res["5_10_20"]["states"][k], ("S1_BENIGN_WALK", "S2_BENIGN_RELAY"))


if __name__ == "__main__":
    unittest.main()
