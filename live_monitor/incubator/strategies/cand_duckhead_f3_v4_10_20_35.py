"""预备役入场轨：F3_Clean (10-20-35) 首波老鸭头主力纯 SMA 算子（D-73）。

来源：Run 171 (17/17 金标, 0/37 坏卡) + Run 173 洁净消融（增加反走老律 g_ms < pk_g）：
  - Focus_5m_120m U_Gate2 Wait3R: N=974, D57 +140.65R / 2t +117.99R (+0.1211R), DD 36.30R, z=+1.98 (19/20), 2025/2026 双正
  - Macro_240m_2d U_Gate2 Wait3R: N=44, 2t +30.26R (+0.6878R), DD 5.12R
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_STRAT_DIR = Path(__file__).resolve().parent
if str(_STRAT_DIR) not in sys.path:
    sys.path.insert(0, str(_STRAT_DIR))

import _duckhead_core as dhc  # noqa: E402

STRATEGY_ID = "cand_duckhead_f3_v4_10_20_35"
LABEL = "老鸭头F3首波10-20-35"
START_DATE = "2026-11-22"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "X-CH3_Wait3R"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    _ = (tf, bars_by_tf)
    return dhc.scan_f3_clean(bars, symbol, triad=(10, 20, 35), require_no_old=True, min_stop_ticks=8.0)
