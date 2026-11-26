"""策略组装配方：进化版 S-Curve v2（`Gold_Core_A_IT` + 可选 `Tier_B`）× 分层路由离场（v1）。

定位与公式映射（D-72 / D-75 / D-77 / 模块解耦规范）：
  1. **入场层**（只读导入冻结 [`scurve_evolved_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/scurve_evolved_v2.py), `sha12=9ce5cabe2cfb`）：
     - `EVO_TIER_A_V2_ALIGNED (1)`：`Evo-1` 净化全栈顺排主核（`n_ma_pos >= 7`, `eff_defects <= 1`, 非 `5_10_20` 早熟）。
     - `EVO_TIER_C_IT_REFINED (2)`：`InTrend (IT3 T1+T2) & M1` 成熟趋势中继补位核（非 `V2` `+-3b`）；
       结构止损按对应尺度 `f_p = int(scale.split('_')[0])` 取因果 `scan_single_ma_s_fsm(ctx_reg, f_p)[side]["imax_idx"][j]`
       作为回撤起点 `t_pk`（回退 `max(0, j - f_p)`），严格在未平移原始 `h, l, c` 上调用 `compute_unified_stop` 并卡 `U_Gate2 >= 8.0` ticks。
     - `EVO_TIER_B_V2_EARLY_REV (3)`（当 `ENTRY_MODE == "full_ab_it"` 时纳入）：`Evo-1` 干净首浪早期反转（`n_ma_pos <= 6`）。
  2. **离场路由层**（只读导入 [`scurve_tier_routed_exit/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_tier_routed_exit/v1.py)）：
     - **`Gold_Core_A_IT`（`Tier_A` / `Tier_C_IT`）**：走 `GOLD_BASE_EXIT_MODE`（默认 `"Wait3R_No48"`）+ `GOLD_EXIT_POLICY`
       （默认 `"Base"`；可切换 `"SD1_StallDiv_Close"` 或 `"SD2_StallDiv_Ratchet"`）。
     - **`Tier_B_EarlyWave1`**：走 `TIER_B_BASE_EXIT_MODE`（默认 `"StepBE_No48"`）+ `TIER_B_EXIT_POLICY`
       （默认 `"TB1r_Bar10_StallRatchet"`；可切换 `"Base"` / `"TB1_Bar10_StallClose"` / `"TB2_TrajRiver_E3_E4b"`）。
  3. **合规声明**：纯连续 K 线棒序（`D-75`，零自然时间过滤），严格因果；仅作研究组合与 Gate 3/4 评估配方，暂不接入 `live_monitor/`。
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.entries.s_curve import v2_core  # noqa: E402
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, compute_unified_stop, safe_tick  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.exits.scurve_traj_river import v1 as str_exit  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v5_ignition_refined import precompute_multi_s_v5_context  # noqa: E402
from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm  # noqa: E402

STRATEGY_ID = "strat_scurve_evolved_v2_routed_v1"
LABEL = "进化S弯v2(Gold_Core_A_IT+Tier_B)分层路由(v1)"
START_DATE = "2026-11-26"
TIMEFRAMES = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "TierRouted_Wait3R_StepBE"

ENTRY_MODE = "full_ab_it"  # "gold_a_it" | "full_ab_it"
MIN_STOP_TICKS = 8.0
GOLD_BASE_EXIT_MODE = "Wait3R_No48"
GOLD_EXIT_POLICY = "Base"
TIER_B_BASE_EXIT_MODE = "StepBE_No48"
TIER_B_EXIT_POLICY = "TB1r_Bar10_StallRatchet"


def resolve_evolved_stop_for_event(
    h_raw: np.ndarray,
    l_raw: np.ndarray,
    c_raw: np.ndarray,
    ev: dict[str, Any],
    tick: float,
    ctx_reg: dict[str, Any] | None = None,
) -> tuple[float, float, int]:
    """Resolve structural pullback-extreme stop `(sl_p, risk, t_pk)` on unshifted raw OHLC."""
    j = int(ev["j"])
    side = int(ev["side"])
    tpk = int(ev.get("t_pk", -1))
    scale_parts = [int(x) for x in str(ev.get("scale", "10_20_35")).split("_")]
    f_p = scale_parts[0]
    if tpk < 0 or tpk > j:
        if ctx_reg is None:
            o_dummy = np.asarray(c_raw, dtype=np.float64)
            ctx_reg = precompute_multi_s_v5_context(o_dummy, h_raw, l_raw, c_raw)
        sf = scan_single_ma_s_fsm(ctx_reg, f_p)[side]
        imax = int(sf["imax_idx"][j])
        tpk = imax if 0 <= imax <= j else max(0, j - f_p)
    sl_eff, risk = compute_unified_stop(h_raw, l_raw, c_raw, tpk, j, side, float(tick))
    return float(sl_eff), float(risk), int(tpk)


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Precompute continuous-bar OHLC arrays, close timestamps, and lazy exit contexts."""
    _ = bars_by_tf
    n_bars = len(bars)
    if n_bars < 50:
        return {"ready": False}
    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return {"ready": False}

    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    tf_sec = int(v2_core._TF_SECONDS.get(tf, 3600))
    times_c = times_open + tf_sec

    cost_info = {
        "tick": tick,
        "pure_1t_price": tick,
        "pure_2t_price": 2.0 * tick,
        "d57_price": tick,
        "d57_on_price": tick,
    }
    return {
        "ready": True,
        "symbol": symbol,
        "tf": tf,
        "n_bars": n_bars,
        "o_raw": o_raw,
        "h_raw": h_raw,
        "l_raw": l_raw,
        "c_raw": c_raw,
        "times_open": times_open,
        "times_c": times_c,
        "tick": tick,
        "cost_info": cost_info,
        "stre_ctx_by_side": {},
        "tr_ctx_by_key": {},
    }


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    *,
    mode: str = ENTRY_MODE,
    min_stop_ticks: float = MIN_STOP_TICKS,
    min_j: int = 0,
) -> list[dict[str, Any]]:
    """Run strictly causal Evolved S-Curve v2 scan and resolve structural stops (`U_Gate2 >= 8t`)."""
    _ = (tf, bars_by_tf)
    if len(bars) < 60:
        return []
    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return []

    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    scan_res = evo2.scan_scurve_evolved_v2(
        o_raw,
        h_raw,
        l_raw,
        c_raw,
        times=times_open,
        mode=mode,
        min_j=int(min_j),
    )
    events = scan_res["events"]
    ctx_reg = None
    if any(int(ev.get("t_pk", -1)) < 0 for ev in events):
        ctx_reg = precompute_multi_s_v5_context(o_raw, h_raw, l_raw, c_raw)

    out: list[dict[str, Any]] = []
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
        out.append({
            "sig_idx": j,
            "entry_idx": j,
            "side": side,
            "entry_p": entry_p,
            "sl_price": sl_eff,
            "sl_p": sl_eff,
            "risk": risk,
            "t0": int(ev.get("t0", -1)),
            "t_pk": tpk,
            "scale": str(ev["scale"]),
            "track": str(ev["track"]),
            "source": str(ev["source"]),
            "evo_tier": int(ev["evo_tier"]),
            "evo_tier_name": str(ev["evo_tier_name"]),
            "n_ma_pos": int(ev.get("n_ma_pos", -1)),
            "note": f"EvoV2·{ev['evo_tier_name']}({ev['scale']}) stop={stop_t}t",
        })
    return out


detect_signals = ENTRY_FN


def _ensure_stre_ctx(regime_ctx: dict[str, Any], side: int) -> dict[str, Any]:
    cache: dict[int, dict[str, Any]] = regime_ctx["stre_ctx_by_side"]
    ctx = cache.get(side)
    if ctx is None:
        ctx = stre.precompute_tier_exit_context(
            regime_ctx["o_raw"],
            regime_ctx["h_raw"],
            regime_ctx["l_raw"],
            regime_ctx["c_raw"],
            side,
        )
        cache[side] = ctx
    return ctx


def _ensure_tr_ctx(regime_ctx: dict[str, Any], side: int, f_p: int, m_p: int) -> dict[str, Any]:
    cache: dict[tuple[int, int, int], dict[str, Any]] = regime_ctx["tr_ctx_by_key"]
    key = (int(side), int(f_p), int(m_p))
    ctx = cache.get(key)
    if ctx is None:
        ctx = str_exit.precompute_exit_context(
            regime_ctx["o_raw"],
            regime_ctx["h_raw"],
            regime_ctx["l_raw"],
            regime_ctx["c_raw"],
            side,
            tick=float(regime_ctx["tick"]),
            f=int(f_p),
            m=int(m_p),
        )
        cache[key] = ctx
    return ctx


def EXIT_FN(
    tr: dict[str, Any],
    bars: list[dict[str, Any]],
    prep_micro: dict[str, Any],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
    regime_ctx: dict[str, Any] | None = None,
    *,
    gold_base_mode: str = GOLD_BASE_EXIT_MODE,
    gold_policy: str = GOLD_EXIT_POLICY,
    tier_b_base_mode: str = TIER_B_BASE_EXIT_MODE,
    tier_b_policy: str = TIER_B_EXIT_POLICY,
) -> dict[str, Any]:
    """Route exit simulation strictly by `evo_tier` (`Gold_Core_A_IT` vs `Tier_B_EarlyWave1`)."""
    _ = prep_micro
    sym = str(tr.get("symbol") or tr.get("sym") or "")
    tf = str(tr.get("micro_tf") or "60m")
    if regime_ctx is None or not regime_ctx.get("ready") or int(regime_ctx.get("n_bars", -1)) != len(bars):
        regime_ctx = REGIME_FN(sym, tf, bars, bars_by_tf)

    side = int(tr["side"])
    entry_idx = int(tr["entry_idx"])
    entry_p = float(tr["entry_p"])
    sl_p = float(tr.get("sl_p", tr.get("sl_price")))
    risk = float(tr["risk"])
    tick = float(regime_ctx["tick"])
    n_bars = len(bars)

    scale_parts = [int(x) for x in str(tr.get("scale", "10_20_35")).split("_")]
    scale_f, scale_m = scale_parts[0], scale_parts[1]
    tier_code = int(tr.get("evo_tier", evo2.EVO_TIER_A_V2_ALIGNED))

    if tier_code == evo2.EVO_TIER_B_V2_EARLY_REV:
        base_mode = tier_b_base_mode
        pol = tier_b_policy
    else:
        base_mode = gold_base_mode
        pol = gold_policy

    if pol == "TB2_TrajRiver_E3_E4b":
        tr_ctx = _ensure_tr_ctx(regime_ctx, side, scale_f, scale_m)
        t0_i = max(0, int(tr.get("t0", entry_idx - scale_f)))
        h_raw = regime_ctx["h_raw"]
        l_raw = regime_ctx["l_raw"]
        s1_pk = float(np.max(h_raw[t0_i : entry_idx + 1])) if side == 1 else float(np.min(l_raw[t0_i : entry_idx + 1]))
        tr_pol = "E4b_CR_SmallTF_CloseTP" if tf in str_exit.SMALL_CR_TFS else "E3_PeakRejectTight"
        sim_raw = str_exit.simulate_traj_river_exit_causal(
            tr_ctx,
            entry_idx,
            n_bars - 1,
            side,
            sl_p,
            risk,
            s1_pk,
            regime_ctx["cost_info"],
            regime_ctx["times_c"],
            tf=tf,
            scale_f=scale_f,
            base_exit_mode=base_mode,
            policy=tr_pol,
        )
    else:
        ectx = _ensure_stre_ctx(regime_ctx, side)
        sim_raw = stre.simulate_tier_routed_exit_causal(
            ectx,
            entry_idx,
            n_bars - 1,
            side,
            sl_p,
            risk,
            regime_ctx["cost_info"],
            regime_ctx["times_c"],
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
