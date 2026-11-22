"""预备役入场轨：F4v2_Shl (10-20-35) 高架浅回调/空中加油独立纯 SMA 算子（D-73）。

来源：Run 172 & Run 173（严格互斥于标准老鸭头 0 < retrace < 1/3，因果同 t_pk 首根去重 + min_hist 修复）：
  - 72 卡审计坏卡漏放 0/37 (0.0%)
  - Focus_5m_120m U_Gate2 StepBE: N=257, D57 +71.78R / 2t +66.79R (+0.2599R), DD 14.81R, z=+2.14 (20/20), 2025/2026 均衡双强正
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_STRAT_DIR = Path(__file__).resolve().parent
if str(_STRAT_DIR) not in sys.path:
    sys.path.insert(0, str(_STRAT_DIR))

import _duckhead_core as dhc  # noqa: E402

STRATEGY_ID = "cand_duckhead_f4_shl_10_20_35"
LABEL = "老鸭头F4浅回调10-20-35"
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
    return dhc.scan_f4_v2(
        bars,
        symbol,
        triad=dhc.DuckHeadTriad(10, 20, 35),
        branch="shallow",
        min_stop_ticks=8.0,
    )
