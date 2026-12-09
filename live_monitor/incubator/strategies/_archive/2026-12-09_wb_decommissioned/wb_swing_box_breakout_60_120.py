"""白盒席位 1：国内 15 品种 60m+120m 拧绳破箱（FSM_09 + Guard G + 宽吊灯）。"""
from __future__ import annotations

from typing import Any
from _wb_core import scan_whitebox_seat

STRATEGY_ID = "wb_swing_box_breakout_60_120"
LABEL = "白盒·拧绳破箱(60/120m)"
START_DATE = "2026-12-09"
TIMEFRAMES = ("60m", "120m")
EXIT_SCHEME = "X-CH3"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    _ = bars_by_tf
    return scan_whitebox_seat(symbol, tf, bars, seat_kind="swing_box_breakout", allowed_tfs=TIMEFRAMES)
