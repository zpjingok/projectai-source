"""策略组装配方：进化版 S-Curve v2·纯趋势单核 `Gold_Core_A_IT` (`5m..2d`, D-73 预备役)。

定位与公式映射（`Run 227` · `D-72 / D-73 / D-75 / D-77`）：
  1. **入场层**（只读调用冻结 [`scurve_evolved_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/scurve_evolved_v2.py), `sha12=9ce5cabe2cfb`, `mode="gold_a_it"`）：
     - 仅保留 **`Tier_A`（`V2` `n_ma_pos >= 7` 顺排主核）+ `Tier_C_IT`（`InTrend IT3 ∩ M1` 成熟趋势中继）**，完全剔除低胜率首浪 `Tier_B`。
     - 全 `5m..2d`（`All_9TF`）在 `Run 227` 实测 `1259t / +454.00R (+0.3606R/t, Eq15 +105.02%, z=+3.14, ShK1 +251.64R)`；剔除 `3m` 负摩擦周期。
  2. **离场层**（只读调用 [`scurve_tier_routed_exit/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_tier_routed_exit/v1.py), `sha12=08d62ae63ccb`）：
     - 统一走 **`Wait3R_No48 + SD2_StallDiv_Ratchet`**（仅 `MA10` 失速背离时上移棘轮止损，`Run 227` `All_10TF +13.95R`, `Top5% 99.41%`, `Focus +18.34R z=+3.72`）。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.strategies.scurve_evo2_full_routed_5m_1d_v1 import (  # noqa: E402
    ENTRY_FN_WITH_MODE,
    EXIT_FN_WITH_MODE,
    MIN_STOP_TICKS,
    REGIME_FN_WITH_MODE,
)

STRATEGY_ID = "cand_scurve_evo2_gold_ait_5m_2d"
LABEL = "S弯Evo2·纯趋势单核Gold_A_IT(5m-2d)"
START_DATE = "2026-11-26"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "Wait3R_No48_SD2"

ENTRY_MODE = "gold_a_it"
GOLD_BASE_EXIT_MODE = "Wait3R_No48"
GOLD_EXIT_POLICY = "SD2_StallDiv_Ratchet"


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    return REGIME_FN_WITH_MODE(
        symbol, tf, bars, bars_by_tf, mode=ENTRY_MODE, min_stop_ticks=MIN_STOP_TICKS,
    )


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    return ENTRY_FN_WITH_MODE(
        symbol, tf, bars, bars_by_tf, mode=ENTRY_MODE, min_stop_ticks=MIN_STOP_TICKS,
    )


detect_signals = ENTRY_FN


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return EXIT_FN_WITH_MODE(
        tr,
        bars,
        prep_micro,
        bars_by_tf,
        regime_ctx,
        mode=ENTRY_MODE,
        gold_base_mode=GOLD_BASE_EXIT_MODE,
        gold_policy=GOLD_EXIT_POLICY,
    )
