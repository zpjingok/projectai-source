"""白盒席位 4：低摩擦 6 品种 5m+10m 微谷短线（Preset B + 阶梯锁利）。"""
from __future__ import annotations

from typing import Any
from _wb_core import scan_whitebox_seat

STRATEGY_ID = "wb_short_microvalley_5_10"
LABEL = "白盒·微谷短线(5/10m)"
START_DATE = "2026-12-09"
TIMEFRAMES = ("5m", "10m")
EXIT_SCHEME = "X-CH3_StepBE"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    _ = bars_by_tf
    return scan_whitebox_seat(symbol, tf, bars, seat_kind="short_microvalley", allowed_tfs=TIMEFRAMES)
