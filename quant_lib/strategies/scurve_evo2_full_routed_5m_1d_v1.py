"""策略组装配方：进化版 S-Curve v2·全双核分层路由 (`Tier_A + Tier_C_IT + Tier_B`, `5m..1d`, D-73 预备役)。

定位与公式映射（`Run 227` · `D-72 / D-73 / D-75 / D-77`）：
  1. **入场层**（只读调用冻结 [`scurve_evolved_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/scurve_evolved_v2.py), `sha12=9ce5cabe2cfb`, `mode="full_ab_it"`）：
     - `EVO_TIER_A_V2_ALIGNED (1)`：`Evo-1` 全栈顺排主核（`n_ma_pos >= 7`, `eff_defects <= 1`, 非早熟 `5-10-20`）。
     - `EVO_TIER_C_IT_REFINED (2)`：`InTrend IT3 ∩ M1` 成熟趋势中继（非 `V2` `±3b`；结构止损按对应尺度 `f_p` 取因果 `imax_idx` 回撤极值 `±1t`，`U_Gate2 >= 8t`）。
     - `EVO_TIER_B_V2_EARLY_REV (3)`：`Evo-1` 首浪早期反转（`n_ma_pos <= 6`；建议 `0.5R` 分仓权重）。
     - 周期边界依 `Run 227` 实证设为 **`5m..1d`**（剔除 `3m` 负期望摩擦与 `2d`）。
  2. **离场分层路由**（只读调用 [`scurve_tier_routed_exit/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_tier_routed_exit/v1.py), `sha12=08d62ae63ccb`）：
     - `Tier_A` / `Tier_C_IT` → **`Wait3R_No48 + SD2_StallDiv_Ratchet`**（仅 `MA10` 失速背离时上移棘轮止损，`Top5%` 肥尾留存 `99.41%`）。
     - `Tier_B` → **`StepBE_No48 + TB1r_Bar10_StallRatchet`**（持仓满 10 根后中线失速且浮盈 `>=1R` 时棘轮收紧，保住反转大波）。
  3. **runner 集成说明**：`live_monitor/incubator/runner.py` 构造 `tr` 时会剥离自定义字段，因此本模块在 `REGIME_FN` 内将 `(entry_idx, side) -> (evo_tier, scale)` 写入 `regime_ctx["event_map"]`，供 `EXIT_FN` 零失真查找路由；同时对连续 `(REGIME_FN -> ENTRY_FN)` 复用单次扫描缓存，不改动任何冻结底层文件。
"""
from __future__ import annotations

import math
import sys
from collections import OrderedDict
from pathlib import Path
from typing import Any

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from e08_backtest import core_v1 as core  # noqa: E402
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.entries.s_curve import v2_core  # noqa: E402
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v5_ignition_refined import precompute_multi_s_v5_context  # noqa: E402
from quant_lib.strategies.scurve_evolved_v2_routed_v1 import resolve_evolved_stop_for_event  # noqa: E402

STRATEGY_ID = "cand_scurve_evo2_full_routed"
LABEL = "S弯Evo2·全双核分层路由(A+IT+B·5m-1d)"
START_DATE = "2026-11-26"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
EXIT_SCHEME = "TierRouted_W3SD2_SBTB1r"

ENTRY_MODE = "full_ab_it"
MIN_STOP_TICKS = 8.0
GOLD_BASE_EXIT_MODE = "Wait3R_No48"
GOLD_EXIT_POLICY = "SD2_StallDiv_Ratchet"
TIER_B_BASE_EXIT_MODE = "StepBE_No48"
TIER_B_EXIT_POLICY = "TB1r_Bar10_StallRatchet"

_SCAN_CACHE: "OrderedDict[tuple[Any, ...], dict[str, Any]]" = OrderedDict()
_SCAN_CACHE_MAX = 4


def _strict_close_ts_bar(bar: dict[str, Any], tf: str) -> int:
    t_open = int(bar["time"])
    t_base = t_open + int(v2_core._TF_SECONDS.get(tf, 3600))
    if tf != "2d":
        return t_base
    cands = [t_base]
    td = bar.get("trading_date")
    if isinstance(td, str) and len(td) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(f"{td[:10]}T00:00:00+08:00") + 86400)
    be = bar.get("bar_end")
    if isinstance(be, str) and len(be) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(be))
    return max(cands)


def _format_signal_note(ev: dict[str, Any], stop_t: int, mode: str) -> str:
    scale_dash = str(ev["scale"]).replace("_", "-")
    tier_code = int(ev["evo_tier"])
    is_full = mode == "full_ab_it"
    if tier_code == evo2.EVO_TIER_A_V2_ALIGNED:
        tag = "Evo2全核·[主A全栈顺排 1R]" if is_full else "Evo2单核·[主A全栈顺排]"
        ex_lbl = "W3+SD2"
    elif tier_code == evo2.EVO_TIER_C_IT_REFINED:
        tag = "Evo2全核·[主C趋势中继 1R]" if is_full else "Evo2单核·[主C趋势中继]"
        ex_lbl = "W3+SD2"
    else:
        tag = "Evo2全核·[副B首浪反转 0.5R]"
        ex_lbl = "StepBE+TB1r"
    return f"{tag}({scale_dash}) {ex_lbl} stop={stop_t}t"


def _compute_scan_bundle(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    *,
    mode: str,
    min_stop_ticks: float = MIN_STOP_TICKS,
    min_j: int = 0,
) -> dict[str, Any]:
    n_bars = len(bars)
    if n_bars < 60:
        return {"ready": False, "signals": [], "event_map": {}}
    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return {"ready": False, "signals": [], "event_map": {}}

    cache_key = (
        symbol,
        tf,
        n_bars,
        int(bars[0]["time"]),
        int(bars[-1]["time"]),
        float(bars[0]["close"]),
        float(bars[-1]["high"]),
        float(bars[-1]["low"]),
        float(bars[-1]["close"]),
        mode,
        float(min_stop_ticks),
        int(min_j),
    )
    cached = _SCAN_CACHE.get(cache_key)
    if cached is not None:
        _SCAN_CACHE.move_to_end(cache_key)
        return cached

    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([_strict_close_ts_bar(b, tf) for b in bars], dtype=np.int64)

    scan_res = evo2.scan_scurve_evolved_v2(
        o_raw, h_raw, l_raw, c_raw, times=times_open, mode=mode, min_j=int(min_j),
    )
    events = scan_res["events"]
    ctx_reg = (
        precompute_multi_s_v5_context(o_raw, h_raw, l_raw, c_raw)
        if any(int(ev.get("t_pk", -1)) < 0 for ev in events)
        else None
    )

    signals: list[dict[str, Any]] = []
    event_map: dict[tuple[int, int], dict[str, Any]] = {}
    for ev in events:
        j = int(ev["j"])
        side = int(ev["side"])
        entry_p = float(c_raw[j])
        if not (math.isfinite(entry_p) and entry_p > 0.0):
            continue
        sl_eff, risk, tpk = resolve_evolved_stop_for_event(h_raw, l_raw, c_raw, ev, tick, ctx_reg=ctx_reg)
        if not (math.isfinite(sl_eff) and sl_eff > 0.0 and math.isfinite(risk) and risk > 0.0):
            continue
        if (risk / tick) < float(min_stop_ticks):
            continue

        stop_t = int(round(risk / tick))
        tier_code = int(ev["evo_tier"])
        scale_str = str(ev["scale"])
        sig_dict = {
            "sig_idx": j,
            "entry_idx": j,
            "side": side,
            "entry_p": entry_p,
            "sl_price": sl_eff,
            "sl_p": sl_eff,
            "risk": risk,
            "t0": int(ev.get("t0", -1)),
            "t_pk": tpk,
            "scale": scale_str,
            "track": str(ev["track"]),
            "source": str(ev["source"]),
            "evo_tier": tier_code,
            "evo_tier_name": str(ev["evo_tier_name"]),
            "note": _format_signal_note(ev, stop_t, mode),
        }
        signals.append(sig_dict)
        event_map[(j, side)] = {"evo_tier": tier_code, "scale": scale_str}

    bundle = {
        "ready": True,
        "symbol": symbol,
        "tf": tf,
        "mode": mode,
        "n_bars": n_bars,
        "o_raw": o_raw,
        "h_raw": h_raw,
        "l_raw": l_raw,
        "c_raw": c_raw,
        "times_c": times_c,
        "tick": tick,
        "cost_info": {
            "tick": tick,
            "pure_1t_price": tick,
            "pure_2t_price": 2.0 * tick,
            "d57_price": tick,
            "d57_on_price": tick,
        },
        "signals": signals,
        "event_map": event_map,
        "stre_ctx_by_side": {},
    }
    _SCAN_CACHE[cache_key] = bundle
    while len(_SCAN_CACHE) > _SCAN_CACHE_MAX:
        _SCAN_CACHE.popitem(last=False)
    return bundle


def REGIME_FN_WITH_MODE(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    *,
    mode: str = ENTRY_MODE,
    min_stop_ticks: float = MIN_STOP_TICKS,
) -> dict[str, Any]:
    """Precompute OHLC arrays, close timestamps, and tier/scale lookup `event_map`."""
    _ = bars_by_tf
    return _compute_scan_bundle(symbol, tf, bars, mode=mode, min_stop_ticks=min_stop_ticks)


def ENTRY_FN_WITH_MODE(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    *,
    mode: str = ENTRY_MODE,
    min_stop_ticks: float = MIN_STOP_TICKS,
) -> list[dict[str, Any]]:
    """Return defensive copies of Evolved S-Curve v2 signals for `(symbol, tf)`."""
    _ = bars_by_tf
    bundle = _compute_scan_bundle(symbol, tf, bars, mode=mode, min_stop_ticks=min_stop_ticks)
    return [dict(s) for s in bundle["signals"]]


def EXIT_FN_WITH_MODE(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
    *,
    mode: str = ENTRY_MODE,
    gold_base_mode: str = GOLD_BASE_EXIT_MODE,
    gold_policy: str = GOLD_EXIT_POLICY,
    tier_b_base_mode: str = TIER_B_BASE_EXIT_MODE,
    tier_b_policy: str = TIER_B_EXIT_POLICY,
) -> dict[str, Any]:
    """Execute tier-routed exit simulation, restoring `(evo_tier, scale)` from `regime_ctx['event_map']`."""
    _ = prep_micro
    sym = str(tr.get("symbol") or tr.get("sym") or "")
    tf = str(tr.get("micro_tf") or "60m")
    if (
        regime_ctx is None
        or not regime_ctx.get("ready")
        or int(regime_ctx.get("n_bars", -1)) != len(bars)
        or str(regime_ctx.get("symbol", "")) != sym
        or str(regime_ctx.get("tf", "")) != tf
        or str(regime_ctx.get("mode", "")) != mode
    ):
        regime_ctx = _compute_scan_bundle(sym, tf, bars, mode=mode)

    side = int(tr["side"])
    entry_idx = int(tr["entry_idx"])
    entry_p = float(tr["entry_p"])
    sl_p = float(tr.get("sl_p", tr.get("sl_price")))
    risk = float(tr["risk"])
    tick = float(regime_ctx["tick"])
    n_bars = len(bars)

    meta = (regime_ctx.get("event_map") or {}).get((entry_idx, side), {})
    tier_code = int(tr.get("evo_tier", meta.get("evo_tier", evo2.EVO_TIER_A_V2_ALIGNED)))
    scale_str = str(tr.get("scale", meta.get("scale", "10_20_35")))
    scale_parts = [int(x) for x in scale_str.split("_")]
    scale_f, scale_m = scale_parts[0], scale_parts[1]

    if tier_code == evo2.EVO_TIER_B_V2_EARLY_REV:
        base_mode, pol = tier_b_base_mode, tier_b_policy
    else:
        base_mode, pol = gold_base_mode, gold_policy

    cache_sd: dict[int, dict[str, Any]] = regime_ctx["stre_ctx_by_side"]
    ectx = cache_sd.get(side)
    if ectx is None:
        ectx = stre.precompute_tier_exit_context(
            regime_ctx["o_raw"], regime_ctx["h_raw"], regime_ctx["l_raw"], regime_ctx["c_raw"], side,
        )
        cache_sd[side] = ectx

    strict_ts = tr.get("_strict_close_ts")
    times_c = (
        np.asarray(strict_ts, dtype=np.int64)
        if strict_ts is not None and len(strict_ts) == n_bars
        else regime_ctx["times_c"]
    )

    sim_raw = stre.simulate_tier_routed_exit_causal(
        ectx,
        entry_idx,
        n_bars - 1,
        side,
        sl_p,
        risk,
        regime_ctx["cost_info"],
        times_c,
        base_exit_mode=base_mode,
        policy=pol,
        scale_f=scale_f,
        scale_m=scale_m,
    )

    exit_idx = int(sim_raw["exit_idx"])
    reason = str(sim_raw["exit_reason"])
    still_open = bool(reason == "end_horizon" and exit_idx == (n_bars - 1))
    r_denom = max(risk, tick)
    gross_r = float(sim_raw["gross_r"])
    raw_exit_p = float(entry_p + side * gross_r * r_denom)

    return {
        "exit_idx": exit_idx,
        "exit_time": int(bars[exit_idx]["time"]),
        "exit_price": round(raw_exit_p, 4),
        "bars_held": int(sim_raw["bars_held"]),
        "breakeven_idx": sim_raw["breakeven_idx"],
        "ret_r": round(gross_r, 4),
        "net_1t_r": round(float(sim_raw["net_1t_r"]), 4),
        "net_2t_r": round(float(sim_raw["net_2t_r"]), 4),
        "exit_reason": "open_live_tail" if still_open else reason,
        "still_open": still_open,
        "status": "OPEN" if still_open else "CLOSED",
    }


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    return REGIME_FN_WITH_MODE(symbol, tf, bars, bars_by_tf, mode=ENTRY_MODE)


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    return ENTRY_FN_WITH_MODE(symbol, tf, bars, bars_by_tf, mode=ENTRY_MODE)


detect_signals = ENTRY_FN


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return EXIT_FN_WITH_MODE(tr, bars, prep_micro, bars_by_tf, regime_ctx, mode=ENTRY_MODE)
