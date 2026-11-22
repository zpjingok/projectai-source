"""预备役入场轨：F4v2_Clean (10-20-35) 二波/趋势中继老鸭头纯 SMA 算子（D-73）。

来源：Run 173 洁净消融（F4_v2 + 因果同 t_pk 首根去重 + min_hist 修复 + 去过严 mean(vS_s2) + 三跨年物理律 g_ms<pk_g / min_vf<=0 / MA5<=MA10）：
  - 72 卡审计坏卡漏放从 8/37 (21.6%) 压降至 2/37 (5.4%)
  - Focus_5m_120m U_Gate2 StepBE: N=2927, D57 +488.34R / 2t +414.67R (+0.1417R), DD 56.47R, 20/20 胜RS, 2025/2026 双强正
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_STRAT_DIR = Path(__file__).resolve().parent
if str(_STRAT_DIR) not in sys.path:
    sys.path.insert(0, str(_STRAT_DIR))

import _duckhead_core as dhc  # noqa: E402

STRATEGY_ID = "cand_duckhead_f4_trend_10_20_35"
LABEL = "老鸭头F4二波10-20-35"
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
        branch="standard",
        drop_mean_vs_s2=True,
        require_no_old=True,
        require_bent=True,
        require_nostril=True,
        min_stop_ticks=8.0,
    )
