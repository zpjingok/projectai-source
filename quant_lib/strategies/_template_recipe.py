"""策略组装配方标准模板（以 _ 开头不会被自动扫描）。

用法：
1. 在本目录新建 `<策略配方名>.py`，从 `quant_lib.regimes`、`quant_lib.entries`、`quant_lib.exits` 分别导入组件。
2. 如需接入 Workbench 前向观察轨，在 `live_monitor/incubator/strategies/<策略名>.py` 用 10 行薄壳导入本配方即可。
"""
from __future__ import annotations

from typing import Any

# 示例：分别导入独立的状态、入场、出场模块
# from quant_lib.entries.s_curve import v1_core as entry_mod
# from quant_lib.exits.ma_spoon import v1_1 as exit_mod

STRATEGY_ID = "strat_recipe_example_v1"
LABEL = "配方示例（状态+入场+出场）"
START_DATE = "2026-11-24"
TIMEFRAMES = ("15m", "30m", "60m")
# 若提供了 EXIT_FN，则 EXIT_SCHEME 可写任意描述性标签（如 "CUSTOM_MA_SPOON"）；
# 若未提供 EXIT_FN，则必须为 "X-CH3_StepBE" | "X-CH3_Wait3R" | "X-CH3" | "X-0" | "EXIT_ALERT" | "PATTERN_BOX"
EXIT_SCHEME = "X-CH3_Wait3R"


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """可选：计算行情状态上下文（仅使用已完成 K 线）。"""
    _ = (symbol, tf, bars, bars_by_tf)
    return {}


def REGIME_GATE_FN(raw_sig: dict[str, Any], regime_ctx: dict[str, Any]) -> bool:
    """可选：按行情状态决定是否放行该入场信号。"""
    _ = (raw_sig, regime_ctx)
    return True


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """必填：调用 `quant_lib.entries` 产出入场信号列表。"""
    _ = (symbol, tf, bars, bars_by_tf)
    return []


# 可选：自定义离场挂载（不定义则自动按 EXIT_SCHEME 走公用离场尺）
# def EXIT_FN(
#     tr: dict[str, Any],
#     bars: list[dict[str, Any]],
#     prep_micro: dict[str, Any],
#     bars_by_tf: dict[str, list[dict[str, Any]]],
#     regime_ctx: Any,
# ) -> dict[str, Any]:
#     ...
