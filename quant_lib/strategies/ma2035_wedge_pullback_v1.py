"""策略组装薄配方：MA35圆弧→MA20×MA35→首次进夹角回踩→MA3×MA5 入场（`D-72 / D-75 / D-77`）。

定位与边界：
  - 基于 `quant_lib/entries/ma2035_wedge_pullback/v1.py`（`W2_DualForwardJaw`）薄组装，
    未接 `live_monitor/incubator/strategies/`，未修改 `Run 196 V2`、`ma_primitives/arc.py` 或任何影子/实盘配置。
"""
from __future__ import annotations

from typing import Any

from quant_lib.entries.ma2035_wedge_pullback import v1 as wedge_entry

STRATEGY_ID = "strat_ma2035_wedge_pullback_v1"
LABEL = "MA35弧→20×35→首入夹角3×5"
START_DATE = "2026-11-25"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "X-CH3_StepBE"

VARIANT = "W2_DualForwardJaw"
MIN_STOP_TICKS = 8.0


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Optional regime context placeholder (wedge & MA35 arc are self-contained in ENTRY_FN)."""
    _ = (symbol, tf, bars, bars_by_tf)
    return {"ready": True}


def REGIME_GATE_FN(raw_sig: dict[str, Any], regime_ctx: dict[str, Any]) -> bool:
    """Pass-through gate."""
    _ = raw_sig
    return bool(regime_ctx.get("ready", True))


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Run decoupled `ma2035_wedge_pullback` v1 (`W2_DualForwardJaw`) entry scan."""
    _ = bars_by_tf
    return wedge_entry.scan_wedge_pullback_bars(
        bars,
        symbol,
        tf=tf,
        variant=VARIANT,
        min_stop_ticks=MIN_STOP_TICKS,
    )


detect_signals = ENTRY_FN
