"""策略组装薄配方：MA60(圆弧→直线) + MA35(直线) + MA20(S弯)（`D-59 / D-72` 解耦拼装示例）。

公式与积木分工（未改动 `Run 196` 与 `live_monitor/`，仅研究组装验证）：
  - 背景积木 (`BG_P=60`): 调用 [`quant_lib/regimes/ma_primitives/arc.py`](../regimes/ma_primitives/arc.py)
    判定 `MA60` 刚完成顶/底翻转圆弧并切入同向稳推直线（`arc_to_line`, 窗口 `<= 1.50 * 60` 根）。
  - 载体积木 (`CARRY_P=35`): 调用 [`quant_lib/regimes/ma_primitives/line.py`](../regimes/ma_primitives/line.py)
    判定 `MA35` 当前正处于同向稳健直线巡航（`LINE_UP / LINE_DOWN`, 非平盘非失速）。
  - 入场积木 (`ENTRY_P=20`): 调用 [`quant_lib/entries/s_curve/single_ma_scurve.py`](../entries/s_curve/single_ma_scurve.py)
    抓取 `MA20` 的速度谷 S 弯拐头确认（统一包含 `SHALLOW_S` 与 `DEEP_S`，破除旧底座 `f <= 10` 上限）。
"""
from __future__ import annotations

from typing import Any

from quant_lib.entries.s_curve import single_ma_scurve as scurve_mod
from quant_lib.regimes.ma_primitives import (
    evaluate_bar_arc,
    evaluate_bar_line,
    precompute_ma_primitives_context,
)

STRATEGY_ID = "strat_ma_lego_arc60_line35_s20_v1"
LABEL = "MA积木·60圆弧转直线+35直线+20S弯"
START_DATE = "2026-11-25"
TIMEFRAMES = ("5m", "15m", "30m", "60m", "120m", "240m", "1d")
EXIT_SCHEME = "X-CH3_StepBE"

BG_P = 60
CARRY_P = 35
ENTRY_P = 20
MAX_AGE_P = 1.50


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Precompute shared MA primitives context for `(60, 35, 20)`."""
    _ = (symbol, tf, bars_by_tf)
    if len(bars) < BG_P + 20:
        return {"ready": False}
    ctx = precompute_ma_primitives_context(
        [float(b["open"]) for b in bars],
        [float(b["high"]) for b in bars],
        [float(b["low"]) for b in bars],
        [float(b["close"]) for b in bars],
        periods=(ENTRY_P, CARRY_P, BG_P),
    )
    return {"ready": True, "ctx": ctx}


def REGIME_GATE_FN(raw_sig: dict[str, Any], regime_ctx: dict[str, Any]) -> bool:
    """Gate MA20 S-curve entry on MA60 `arc_to_line` AND MA35 `line`."""
    if not regime_ctx.get("ready"):
        return False
    ctx = regime_ctx["ctx"]
    j = int(raw_sig["sig_idx"])
    sgn = int(raw_sig["side"])
    bg_ok = bool(scurve_evaluate_arc(ctx, j, sgn))
    carry_ok = bool(evaluate_bar_line(ctx, CARRY_P, j, side=sgn)["is_line_dir"])
    return bg_ok and carry_ok


def scurve_evaluate_arc(ctx: dict[str, Any], j: int, sgn: int) -> bool:
    """Helper calling Lego 2 (`arc.py`) for `MA60` recent `arc_to_line`."""
    return bool(evaluate_bar_arc(ctx, BG_P, j, side=sgn, max_age_p=MAX_AGE_P)["is_arc_to_line_dir"])


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Compose `MA60(arc->line) + MA35(line) + MA20(S-curve)` using decoupled Lego blocks."""
    regime_ctx = REGIME_FN(symbol, tf, bars, bars_by_tf)
    if not regime_ctx.get("ready"):
        return []
    raw_sigs = scurve_mod.scan_single_ma_scurve(
        regime_ctx["ctx"], ENTRY_P, dedup_same_valley=True
    )
    return [sig for sig in raw_sigs if REGIME_GATE_FN(sig, regime_ctx)]


detect_signals = ENTRY_FN
