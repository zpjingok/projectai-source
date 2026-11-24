#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 195 · D-75 Continuous Bar-Sequence Context Engine (`No max_gap`)
=====================================================================
Strict read-only wrapper around Run 191 (`scurve_dual_track_engine.py`):
  - Only changes `_compute_segment_lengths` to continuous bar sequence (`dt <= 0` guard ONLY,
    removing the `dt > max_gap` calendar-time segment reset).
  - Reuses Run 191 `_compute_sma_exact`, `_compute_atr14_causal`, and `scan_series_dual_track`
    verbatim so zero downstream geometry/thresholds are altered.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
if str(R191_DIR) not in sys.path:
    sys.path.insert(0, str(R191_DIR))

import scurve_dual_track_engine as eng191  # noqa: E402

SCALES: Tuple[str, ...] = ("5_10_20", "10_20_35")


def compute_segment_lengths_continuous(times: np.ndarray) -> np.ndarray:
    """D-75 continuous OHLC bar sequence: only reset on non-increasing timestamp anomaly (`dt <= 0`)."""
    n = len(times)
    seg_lens = np.ones(n, dtype=np.int32)
    for i in range(1, n):
        dt = int(times[i]) - int(times[i - 1])
        seg_lens[i] = 1 if dt <= 0 else (seg_lens[i - 1] + 1)
    return seg_lens


def precompute_engine_context_continuous(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    times: np.ndarray,
    *,
    shift_p0: bool = True,
    periods: Tuple[int, ...] = eng191.DEFAULT_PERIODS,
) -> Dict[str, Any]:
    """Build Run 191-compatible context with D-75 continuous bar-sequence SMAs and ATR14 (no `max_gap` cut)."""
    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    t = np.asarray(times, dtype=np.int64)
    if shift_p0 and len(c) > 0:
        p0 = float(c[0])
        o, h, l, c = o - p0, h - p0, l - p0, c - p0

    seg_lens = compute_segment_lengths_continuous(t)
    smas = {int(p): eng191._compute_sma_exact(c, int(p), seg_lens) for p in periods}
    atr = eng191._compute_atr14_causal(h, l, c, seg_lens, 14)
    return {
        "opens": o,
        "highs": h,
        "lows": l,
        "closes": c,
        "times": t,
        "seg_lens": seg_lens,
        "smas": smas,
        "atr": atr,
        "n": int(len(c)),
    }


def scan_series_d75_continuous(
    ctx_cont: Dict[str, Any],
    scale_key: str = "10_20_35",
    min_j: int = 0,
) -> Dict[str, List[Dict[str, Any]]]:
    """Run Run 191 `scan_series_dual_track` on continuous-bar context `ctx_cont`."""
    return eng191.scan_series_dual_track(ctx_cont, scale_key=scale_key, min_j=min_j)
