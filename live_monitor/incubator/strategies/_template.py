"""预备役策略插件标准模板（以 _ 开头的文件不会被 runner 自动加载）。

使用方法：
1. 复制本文件到 `live_monitor/incubator/strategies/<你的策略名>.py`（不要以 _ 开头）。
2. 填写 STRATEGY_ID / LABEL / START_DATE / TIMEFRAMES / EXIT_SCHEME。
3. 在 `detect_signals` 中严格仅使用 `bars[:i+1]`（已完成 K 线）判断信号；如需大周期，
   请用 `e08_backtest.core_v1.build_macro_to_micro_map` 对齐已收盘大周期 K 线，严禁前视。
"""
from __future__ import annotations

from typing import Any

STRATEGY_ID = "cand_example_v1"
LABEL = "示例预备役"
START_DATE = "2026-11-21"
TIMEFRAMES = ("60m", "120m")
# 可选公用离场尺: "X-CH3_StepBE" | "X-CH3_Wait3R" | "X-CH3" | "X-0" | "EXIT_ALERT"（离场警示观察插件）
EXIT_SCHEME = "X-CH3_StepBE"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """扫描已收盘 K 线 `bars`，返回候选信号列表。

    每条返回字典必填字段：
      - sig_idx (int): 触发决策的已完成 K 线索引（0 <= sig_idx < len(bars)）
      - side (int): 1 做多 / -1 做空
      - sl_price (float): 初始止损价（由决策 K 及其之前数据算出）
    可选字段：
      - entry_idx (int): 默认 sig_idx + 1（下一根 K 开盘入场；若 >= len(bars) 记为待成交）
      - entry_p (float): 默认 bars[entry_idx]["open"]（或入场 K 收盘价，若 entry_idx == sig_idx）
      - note (str): 简短备注（会展示在图上 tooltip 中）
    """
    _ = (symbol, tf, bars, bars_by_tf)
    return []
