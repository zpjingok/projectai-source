"""预备役入场轨：S弯v2·轨1稳加速 (5-10-20)（Run 196 · D-73 / D-77）。

来源：Run 196 (`scurve_dual_track_engine_v2.py`, `sha12=ab137549843c`, `D-75` 连续 K 线棒序)：
  - 国内 Focus StepBE: +375.53R (Wait3R +417.75R)
  - 外盘 MT4 H3+C1 XAU_OIL SharedK1 StepBE: 207t +36.82R (Harsh +27.28R, Eq15 +18.18%)
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_STRAT_DIR = Path(__file__).resolve().parent
if str(_STRAT_DIR) not in sys.path:
    sys.path.insert(0, str(_STRAT_DIR))

import _scurve_v2_core as sv2  # noqa: E402

STRATEGY_ID = "cand_scurve_v2_t1_5_10_20"
LABEL = "S弯v2·轨1稳加速5-10-20"
START_DATE = "2026-11-24"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "X-CH3_StepBE"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    _ = bars_by_tf
    return sv2.scan_scurve_v2(
        bars,
        symbol,
        tf,
        scale_key="5_10_20",
        track_key="track1_b4",
        min_stop_ticks=8.0,
    )
