"""预备役策略插件标准模板（以 _ 开头的文件不会被 runner 自动加载）。

支持两种挂载方式：
1. 单部件观察：导入 `quant_lib/entries/` 或 `quant_lib/exits/`，配合公用 `EXIT_SCHEME`（或 `EXIT_ALERT` / `PATTERN_BOX`）。
2. 完整配方挂载：从 `quant_lib/strategies/<配方>.py` 分别导入 `REGIME_FN` / `REGIME_GATE_FN` / `ENTRY_FN`（或 `detect_signals`） / `EXIT_FN`。

严格仅使用 `bars[:i+1]`（已完成 K 线）与 `e08_backtest.core_v1.build_macro_to_micro_map` 对齐已收盘大周期 K 线，严禁前视。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# 示例 1（单入场 + 公用离场尺）：from quant_lib.entries.s_curve import v1_core as entry_mod
# 示例 2（完整组装配方）：from quant_lib.strategies.my_recipe import ENTRY_FN, EXIT_FN, REGIME_FN, REGIME_GATE_FN

STRATEGY_ID = "cand_example_v1"
LABEL = "示例预备役"
START_DATE = "2026-11-24"
TIMEFRAMES = ("60m", "120m")
# 未定义 EXIT_FN 时，必须为: "X-CH3_StepBE" | "X-CH3_Wait3R" | "X-CH3" | "X-0" | "EXIT_ALERT" | "PATTERN_BOX"
# 定义 EXIT_FN 时，EXIT_SCHEME 可填任意描述性标签（如 "CUSTOM_MA_SPOON"）
EXIT_SCHEME = "X-CH3_StepBE"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """扫描已收盘 K 线 `bars`，返回入场信号列表（也可命名为 `ENTRY_FN`）。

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
