"""Unit tests for `rail_touch_goodk_v1.py` (`D-68 / D-72 / D-75 / D-78 / D-80`)."""
from __future__ import annotations

import ast
import datetime as dt
from pathlib import Path
import sys
import unittest

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve.rail_touch_goodk_v1 import (  # noqa: E402
    RTG_F1_RAIL_POCKET,
    RTG_F2_TWOBAR_PAUSE,
    RTG_F3_ONSET_OR_POCKET,
    RTG_FORMULATIONS,
    scan_rail_touch_goodk_entries,
)
from quant_lib.regimes.ma2035_orbit_fsm.test_ma2035_orbit_v2 import (  # noqa: E402
    _load_sample_bars_and_window,
)


class TestRailTouchGoodKV1(unittest.TestCase):
    def test_1_ast_purity_no_calendar_no_regimes_no_exits(self) -> None:
        src = (Path(__file__).parent / "rail_touch_goodk_v1.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for bad in ("datetime", "pandas", "exits", "big_ma", "ma_cascade"):
                    self.assertNotIn(bad, node.module)

    def test_2_mirror_scale_and_truncation_invariance_all_3_formulations(self) -> None:
        o, h, l, c, _, _, _, _ = _load_sample_bars_and_window("S-0756")
        o, h, l, c = o[-500:], h[-500:], l[-500:], c[-500:]
        tick = 10.0

        for fm in RTG_FORMULATIONS:
            ev_pos = scan_rail_touch_goodk_entries(o, h, l, c, tick=tick, formulation=fm)
            self.assertGreater(len(ev_pos), 0, f"Expected events for {fm}")

            k_big = 1e9
            ev_mir = scan_rail_touch_goodk_entries(
                k_big - o, k_big - l, k_big - h, k_big - c, tick=tick, formulation=fm
            )
            self.assertEqual(len(ev_pos), len(ev_mir))
            for a, b in zip(ev_pos, sorted(ev_mir, key=lambda d: (d["j"], d["side"]))):
                self.assertEqual(a["j"], b["j"])
                self.assertEqual(a["side"], -b["side"])
                self.assertAlmostEqual(a["risk_denom"], b["risk_denom"], places=6)

            lam = 3.7
            ev_scl = scan_rail_touch_goodk_entries(
                lam * o, lam * h, lam * l, lam * c, tick=lam * tick, formulation=fm
            )
            self.assertEqual([(e["j"], e["side"]) for e in ev_pos], [(e["j"], e["side"]) for e in ev_scl])

            for cut in (240, 340, 440):
                ev_cut = scan_rail_touch_goodk_entries(
                    o[:cut], h[:cut], l[:cut], c[:cut], tick=tick, formulation=fm, cooldown_bars=1
                )
                ev_full_nc = scan_rail_touch_goodk_entries(
                    o, h, l, c, tick=tick, formulation=fm, cooldown_bars=1
                )
                exp = [(e["j"], e["side"], round(e["risk_denom"], 6)) for e in ev_full_nc if e["j"] < cut]
                got = [(e["j"], e["side"], round(e["risk_denom"], 6)) for e in ev_cut]
                self.assertEqual(exp, got)

    def test_3_recovers_missed_wave1_and_cascade_anchors(self) -> None:
        anchors = [
            ("KQ.i@GFEX.lc", "15m", 1, 20.0, "2025-10-16 14:00", "2025-10-16 14:45", RTG_F2_TWOBAR_PAUSE),
            ("KQ.i@GFEX.lc", "s60m", 1, 20.0, "2025-10-21 14:15", "2025-10-22 14:15", RTG_F2_TWOBAR_PAUSE),
            ("SHFE.sn2612P350000", "3m", 1, 2.0, "2026-11-05 22:48", "2026-11-05 23:21", RTG_F2_TWOBAR_PAUSE),
            ("CFFEX.MO2612-C-6000", "3m", 1, 0.2, "2026-11-27 10:24", "2026-11-27 11:06", RTG_F1_RAIL_POCKET),
            ("SSE.000852", "1m", 1, 0.2, "2026-11-27 09:30", "2026-11-27 09:50", RTG_F2_TWOBAR_PAUSE),
        ]
        for sym, tf, sd, tk, w0, w1, fm in anchors:
            bars = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=20000, contract_id=f"tianqin:{sym}")["bars"]
            ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            dts = np.array([dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m-%d %H:%M") for t in ts])
            i0 = int(np.where(dts >= w0)[0][0])
            i1 = int(np.where(dts <= w1)[0][-1])
            off = max(0, i0 - 420)
            sb = bars[off : i1 + 5]
            o = np.array([float(b["open"]) for b in sb], dtype=np.float64)
            h = np.array([float(b["high"]) for b in sb], dtype=np.float64)
            l = np.array([float(b["low"]) for b in sb], dtype=np.float64)
            c = np.array([float(b["close"]) for b in sb], dtype=np.float64)
            evs = scan_rail_touch_goodk_entries(o, h, l, c, tick=tk, formulation=fm, min_stop_ticks=2.0)
            hits = [e for e in evs if e["side"] == sd and (i0 - off) <= e["j"] <= (i1 - off)]
            self.assertGreaterEqual(len(hits), 1, f"Expected {fm} hit in {sym} {tf} {w0}..{w1}")


if __name__ == "__main__":
    unittest.main()
