"""预备役策略插件标准模板（以 _ 开头的文件不会被 runner 自动加载）。

使用方法：
1. 先将核心纯函数逻辑写入 `quant_lib/{regimes, entries, exits}/<分支>/<版本>.py`，并更新该分支 `samples_pool.json`。
2. 复制本文件到 `live_monitor/incubator/strategies/<你的策略名>.py`（不要以 _ 开头），作为薄挂载壳导入 `quant_lib` 对应版本。
3. 填写 STRATEGY_ID / LABEL / START_DATE / TIMEFRAMES / EXIT_SCHEME。
4. 严格仅使用 `bars[:i+1]`（已完成 K 线）与 `e08_backtest.core_v1.build_macro_to_micro_map` 对齐已收盘大周期 K 线，严禁前视。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# 示例：from quant_lib.entries.s_curve import v1_core as impl

STRATEGY_ID = "cand_example_v1"
LABEL = "示例预备役"
START_DATE = "2026-11-21"
TIMEFRAMES = ("60m", "120m")
# 可选公用离场尺: "X-CH3_StepBE" | "X-CH3_Wait3R" | "X-CH3" | "X-0" | "EXIT_ALERT" | "PATTERN_BOX"
EXIT_SCHEME = "X-CH3_StepBE"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """扫描已收盘 K 线 `bars`，返回候选信号列表（调用 `quant_lib` 对应版本实现）。"""
    _ = (symbol, tf, bars, bars_by_tf)
    return []
