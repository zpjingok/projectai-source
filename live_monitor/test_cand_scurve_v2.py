"""Unit & P0 causality tests for Run 196 S-Curve v2 D-73 incubator plugins."""
from __future__ import annotations

import hashlib
import math
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
for _p in (HERE, PROJECT_ROOT, RESEARCH_UI_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from incubator import runner as inc_runner  # noqa: E402
from incubator.strategies import (  # noqa: E402
    _scurve_v2_core,
    cand_scurve_v2_t1_5_10_20,
    cand_scurve_v2_t1_10_20_35,
    cand_scurve_v2_t2_5_10_20,
    cand_scurve_v2_t2_10_20_35,
)
from quant_lib.entries.s_curve import v2_core, v2_dual_track_engine  # noqa: E402
from signal_detector import normalize_completed_bars  # noqa: E402

EXPECTED_SHA256 = "ab137549843c635e3069aa67242e0c79d3fe55b86934db2a852d45ba11800f04"
PLUGINS = (
    cand_scurve_v2_t1_5_10_20,
    cand_scurve_v2_t2_5_10_20,
    cand_scurve_v2_t1_10_20_35,
    cand_scurve_v2_t2_10_20_35,
)


def _load_bars(symbol: str, tf: str, limit: int = 1200) -> list[dict]:
    cid = f"mt4:{symbol}" if symbol in ("XAUUSD", "OILUSD", "USDCNH") else f"tianqin:{symbol}"
    raw = (data_adapter.bars(PROJECT_ROOT, symbol, tf, limit=limit, contract_id=cid, copy_result=False).get("bars") or [])
    return normalize_completed_bars(raw, max_bars=limit)


class TestCandSCurveV2Incubator(unittest.TestCase):
    def test_frozen_engine_sha256_matches_run196(self) -> None:
        frozen_path = (
            PROJECT_ROOT
            / "e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"
            / "scurve_dual_track_engine_v2.py"
        )
        lib_path = Path(v2_dual_track_engine.__file__).resolve()
        frozen_sha = hashlib.sha256(frozen_path.read_bytes()).hexdigest()
        lib_sha = hashlib.sha256(lib_path.read_bytes()).hexdigest()
        self.assertEqual(frozen_sha, EXPECTED_SHA256)
        self.assertEqual(lib_sha, EXPECTED_SHA256)

    def test_discovery_and_wrapper_exports(self) -> None:
        self.assertIs(_scurve_v2_core.scan_scurve_v2, v2_core.scan_scurve_v2)
        discovered = inc_runner.discover_strategies()
        by_id = {d["strategy_id"]: d for d in discovered}
        self.assertNotIn("_scurve_v2_core", by_id)
        for mod in PLUGINS:
            self.assertIn(mod.STRATEGY_ID, by_id)
            self.assertEqual(by_id[mod.STRATEGY_ID]["exit_scheme"], mod.EXIT_SCHEME)
            self.assertEqual(by_id[mod.STRATEGY_ID]["label"], mod.LABEL)

    def test_safe_tick_domestic_and_mt4(self) -> None:
        for sym in ("KQ.i@DCE.p", "KQ.i@GFEX.lc"):
            tk = v2_core.safe_tick(sym)
            self.assertTrue(math.isfinite(tk) and tk > 0.0)

        mt4_specs = [
            ("XAUUSD", 2650.12, 0.01),
            ("OILUSD", 70.123, 0.001),
            ("USDCNH", 7.24512, 0.00001),
        ]
        for sym, base, step in mt4_specs:
            real_bars = _load_bars(sym, "60m", limit=200)
            if real_bars:
                tk = v2_core.safe_tick(sym, real_bars)
                self.assertTrue(math.isfinite(tk) and tk > 0.0, f"Invalid MT4 tick for {sym}: {tk}")
            syn_bars = [
                {
                    "time": 1795000000 + i * 3600,
                    "open": base,
                    "high": base + 2.0 * step,
                    "low": base - step,
                    "close": base + step,
                }
                for i in range(10)
            ]
            self.assertAlmostEqual(v2_core.safe_tick(sym, syn_bars), step, places=10)

    def test_real_market_unshifted_sanity_p0_truncation_and_mirror(self) -> None:
        # Both DCE.p 60m and GFEX.lc 60m produce hits on all 4 plugins; GFEX.lc 120m tests longer bars & T1(5)/T2(5/10).
        pairs = [
            ("KQ.i@DCE.p", "60m", 1800, True),
            ("KQ.i@GFEX.lc", "60m", 2500, True),
            ("KQ.i@GFEX.lc", "120m", 3000, False),
        ]
        for sym, tf, limit, require_all_nonempty in pairs:
            bars = _load_bars(sym, tf, limit=limit)
            self.assertGreater(len(bars), 200)
            tick = v2_core.safe_tick(sym, bars)
            closes = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            highs = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            k_ref = max(2.0 * float(np.median(closes)), float(np.max(highs)) + 100.0)
            # Use exact 2 * median(closes) whenever all mirrored OHLC remain strictly positive
            if 2.0 * float(np.median(closes)) > float(np.max(highs)) + 50.0:
                k_ref = 2.0 * float(np.median(closes))

            bars_mirror = [
                {
                    **b,
                    "open": k_ref - float(b["open"]),
                    "high": k_ref - float(b["low"]),
                    "low": k_ref - float(b["high"]),
                    "close": k_ref - float(b["close"]),
                }
                for b in bars
            ]

            for mod in PLUGINS:
                sigs = mod.detect_signals(sym, tf, bars, {tf: bars})
                if require_all_nonempty or mod is not cand_scurve_v2_t1_10_20_35:
                    self.assertGreater(len(sigs), 0, f"Expected signals from {mod.STRATEGY_ID} on {sym} {tf}")

                # 1. Unshifted price sanity + min_stop_ticks
                for s in sigs:
                    j = int(s["sig_idx"])
                    side = int(s["side"])
                    entry_p = float(s["entry_p"])
                    sl_p = float(s["sl_price"])
                    self.assertAlmostEqual(entry_p, float(bars[j]["close"]), places=8)
                    self.assertGreater(entry_p, 0.0)
                    self.assertGreater(sl_p, 0.0)
                    if side == 1:
                        self.assertLess(sl_p, entry_p)
                    else:
                        self.assertGreater(sl_p, entry_p)
                    self.assertGreaterEqual(abs(entry_p - sl_p) / tick + 1e-9, 8.0)

                # 2. P0 causal right-truncation invariance (check recent 5 signals + earliest)
                check_sigs = [sigs[0], *sigs[-5:]] if len(sigs) > 6 else sigs
                seen_j = set()
                for s in check_sigs:
                    j = int(s["sig_idx"])
                    if j in seen_j:
                        continue
                    seen_j.add(j)
                    sub_sigs = mod.detect_signals(sym, tf, bars[: j + 1], {tf: bars[: j + 1]})
                    expected = [(int(x["sig_idx"]), int(x["side"]), round(float(x["sl_price"]), 8)) for x in sigs if int(x["sig_idx"]) <= j]
                    got = [(int(x["sig_idx"]), int(x["side"]), round(float(x["sl_price"]), 8)) for x in sub_sigs]
                    self.assertEqual(got, expected, f"P0 truncation mismatch for {mod.STRATEGY_ID} on {sym} {tf} cut={j}")

                # 3. Affine mirror symmetry P' = K - P
                mirr_sigs = mod.detect_signals(sym, tf, bars_mirror, {tf: bars_mirror})
                self.assertEqual(
                    [(int(x["sig_idx"]), int(x["side"])) for x in sigs],
                    [(int(x["sig_idx"]), -int(x["side"])) for x in mirr_sigs],
                    f"Mirror mismatch for {mod.STRATEGY_ID} on {sym} {tf}",
                )
                for orig_s, mirr_s in zip(sigs, mirr_sigs):
                    self.assertAlmostEqual(
                        float(mirr_s["sl_price"]),
                        k_ref - float(orig_s["sl_price"]),
                        places=6,
                        msg=f"Mirrored SL mismatch for {mod.STRATEGY_ID} at j={orig_s['sig_idx']}",
                    )


if __name__ == "__main__":
    unittest.main()
