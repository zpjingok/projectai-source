"""预备役日常行情识别轨：STR-V2-0010 好K·顶底连K v2（逆势连探极值 + 顺势反包/连拔 + 穿/拐MA，20/21=95.2% 命中）。

定位：平时在 Workbench 行情图上对已完成 K 线进行好K（顶底连K组）形态识别与观察（D-73），暂不作为实盘开仓/平仓依据。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_STRAT_DIR = Path(__file__).resolve().parents[1]
if str(_STRAT_DIR) not in sys.path:
    sys.path.insert(0, str(_STRAT_DIR))

import _goodk_core as gkc  # noqa: E402

STRATEGY_ID = "cand_goodk_consec_v2"
LABEL = "好K识别·顶底连K"
START_DATE = "2026-11-22"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "PATTERN_BOX"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    _ = (tf, bars_by_tf)
    return gkc.scan_goodk_consec(bars, symbol, require_ma_interact=True)
