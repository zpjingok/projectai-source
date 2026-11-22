"""预备役入场轨：F3_Clean (5-10-20) 微刻度大周期独立轨（D-73）。

来源：Run 173 三刻度平行基线（S-0607 / S-0585 / S-0613 / S-0005 4/4 J==0）：
  - 5m~120m 全部离场尺均负期望，仅限定在跨年双正的大周期生态位 (240m / 1d / 2d)：
    Macro_240m_2d U_Gate2 StepBE: N=48, D57 +24.88R / 2t +24.41R (+0.5085R), DD 12.26R, 2025/2026 双正
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_STRAT_DIR = Path(__file__).resolve().parent
if str(_STRAT_DIR) not in sys.path:
    sys.path.insert(0, str(_STRAT_DIR))

import _duckhead_core as dhc  # noqa: E402

STRATEGY_ID = "cand_duckhead_f3_5_10_20_macro"
LABEL = "老鸭头F3微刻度5-10-20(全周期)"
START_DATE = "2026-11-22"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "X-CH3_StepBE"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    _ = (tf, bars_by_tf)
    return dhc.scan_f3_clean(bars, symbol, triad=(5, 10, 20), require_no_old=True, min_stop_ticks=8.0)
