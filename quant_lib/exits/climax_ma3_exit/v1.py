"""Decoupled Regime-Routed Climax MA3 Fast-Exit & Orbit-Hold Simulator (`v1`, D-72 / D-75 / D-77).

Consumes `quant_lib.regimes.climax_orbit_fsm.v1` strictly as an external regime sensor:
  - Trades whose in-trade bars stay in `R0/R1/R2_STEADY_ORBIT` remain 100% on the selected
    `base_exit_mode` (`StepBE_No48` or `Wait3R_No48`) so slow/stepwise MA orbits hold their full
    fat-tail trajectories (`0.0000R` diff vs baseline).
  - ONLY when an in-trade bar (`cur_i > j_entry`) enters `R3_CLIMAX_DETACH` (high multi-bar
    velocity + detachment from `MA10`) do the `CX1..CX4` exit policies arm:
      * `Base`: Exact `StepBE_No48` or `Wait3R_No48` baseline (`0.0000R` diff vs `r156`).
      * `CX1_Climax_MA3Cross`: Close 100% at `Close[cur_i]` when inside `R3_CLIMAX_DETACH`,
        in net profit (`open_pts > pure_2t_price`), and `Close[cur_i]` crosses back across `MA3`.
      * `CX2_Climax_OppBarOrMA3`: Close 100% at `Close[cur_i]` when inside `R3_CLIMAX_DETACH`,
        in net profit, and EITHER `climax_ma3_exit_sig` OR (`climax_opp_bar_sig` & `dc_f >= 2.0`).
      * `CX3_Climax_MA3Cross_NonSilky`: Same as `CX1`, except fires ONLY when climax onset was NOT
        already inside a `strict_silky_orbit` (`~climax_was_silky`), protecting matured silky trends.
      * `CX4_Climax_RatchetBar`: Never market-dumps; when `MFE >= 1.0R` and `R3` fires `opp_bar_high`
        or `cross_ma3`, ratchets SL up to `max(be_net, low_bar - 2 * tick)` (while `< Close`).

Plain-Chinese meaning & failure boundary:
  - 在看什么：平时完全按 `StepBE / Wait3R` 拿住慢推轨道利润；一旦持仓中途进入 `R3_CLIMAX_DETACH` 爆拉/爆跌离轨期，就在出现净盈利且收盘穿回 `MA3`（或高乖离反向 K）时果断落袋，同时自然释放 `K=1` 槽位以便后续回踩再入。
  - 怎么算：纯 `stdlib + numpy`，零日历时间过滤（`D-75`），复用 `climax_orbit_fsm` 与 `SMA(TR,14)` 1 棒滞后 `ATR_eff`；`CX1..CX4` 全程在 `p0 = closes[0]` 平移坐标中运行，保证多空仿射镜像 `0` 差。
  - 什么时候会判错：如果爆拉后仅仅横盘而不回踩 `MA3` 就继续二段主升，`CX1` 会在 `R3` 解除前若跌破 `MA3` 提前落袋，此时能否补回取决于外层入场状态机后续是否重新触发续势信号。
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Any, Sequence

import numpy as np

from quant_lib.exits.parabolic_danger_k import v1 as pdk
from quant_lib.regimes.climax_orbit_fsm import v1 as co_fsm

VERSION = "1.0.0-cx-ma3"

CLIMAX_EXIT_POLICIES: tuple[str, ...] = (
    "Base",
    "CX1_Climax_MA3Cross",
    "CX2_Climax_OppBarOrMA3",
    "CX3_Climax_MA3Cross_NonSilky",
    "CX4_Climax_RatchetBar",
)


def precompute_climax_exit_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
    *,
    triad: Sequence[int] = co_fsm.DEFAULT_TRIAD,
    reg_ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Precompute drift-free mirror-invariant exit arrays & attach `climax_orbit_fsm` states."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")

    o_f = np.asarray(o, dtype=np.float64)
    h_f = np.asarray(h, dtype=np.float64)
    l_f = np.asarray(l, dtype=np.float64)
    c_f = np.asarray(c, dtype=np.float64)
    n = len(c_f)
    p0 = float(c_f[0]) if n > 0 else 0.0

    if side == 1:
        o_mir, h_mir, l_mir, c_mir = o_f, h_f, l_f, c_f
        o0_m, h0_m, l0_m, c0_m = o_f - p0, h_f - p0, l_f - p0, c_f - p0
    else:
        o_mir, h_mir, l_mir, c_mir = -o_f, -l_f, -h_f, -c_f
        o0_m, h0_m, l0_m, c0_m = p0 - o_f, p0 - l_f, p0 - h_f, p0 - c_f

    atr14 = pdk.compute_atr14(h0_m, l0_m, c0_m)
    atr_eff = pdk.compute_atr_eff(h0_m, l0_m, c0_m)
    ma3_0 = pdk.compute_sma(c0_m, 3)

    if reg_ctx is None:
        reg_ctx = co_fsm.precompute_climax_orbit_context(o_f, h_f, l_f, c_f, triad=triad)
    fsm_side = co_fsm.scan_climax_orbit_for_side(reg_ctx, side, triad=triad)

    return {
        "version": VERSION,
        "side": int(side),
        "n": n,
        "p0": p0,
        "o_mir": o_mir,
        "h_mir": h_mir,
        "l_mir": l_mir,
        "c_mir": c_mir,
        "o0_m": o0_m,
        "h0_m": h0_m,
        "l0_m": l0_m,
        "c0_m": c0_m,
        "atr14": atr14,
        "atr_eff": atr_eff,
        "ma3_0": ma3_0,
        "reg_state": fsm_side["state"],
        "dc_f": fsm_side["dc_f"],
        "climax_was_silky": fsm_side["climax_was_silky"],
        "climax_opp_bar_sig": fsm_side["climax_opp_bar_sig"],
        "climax_ma3_exit_sig": fsm_side["climax_ma3_exit_sig"],
    }


def simulate_climax_ma3_exit_causal(
    ectx: dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: dict[str, float],
    times_c: np.ndarray,
    *,
    base_exit_mode: str = "Wait3R_No48",
    policy: str = "CX1_Climax_MA3Cross",
) -> dict[str, Any]:
    """Strictly causal dynamic exit simulator routing `R3_CLIMAX_DETACH` episodes to fast MA3/bar locks."""
    if policy not in CLIMAX_EXIT_POLICIES:
        raise ValueError(f"Unsupported policy={policy!r}; expected one of {CLIMAX_EXIT_POLICIES}")
    if base_exit_mode not in ("StepBE_No48", "Wait3R_No48"):
        raise ValueError(f"Unsupported base_exit_mode={base_exit_mode!r}")

    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    p0 = float(ectx["p0"])
    atr_eff = ectx["atr_eff"]
    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else 1.0

    use_stepbe = base_exit_mode == "StepBE_No48"
    use_shifted = policy != "Base"

    if use_shifted:
        o_arr = ectx["o0_m"]
        h_arr = ectx["h0_m"]
        l_arr = ectx["l0_m"]
        c_arr = ectx["c0_m"]
        sl_p = (float(sl_price) - p0) if side == 1 else (p0 - float(sl_price))
    else:
        o_arr = ectx["o_mir"]
        h_arr = ectx["h_mir"]
        l_arr = ectx["l_mir"]
        c_arr = ectx["c_mir"]
        sl_p = float(sl_price) if side == 1 else -float(sl_price)

    entry_p = float(c_arr[j_entry])
    be_net = entry_p + max(0.15 * r_denom, 2.0 * tick)
    pure_2t_price = float(cost_info["pure_2t_price"])

    reg_state = ectx["reg_state"]
    dc_f = ectx["dc_f"]
    climax_was_silky = ectx["climax_was_silky"]
    climax_opp_bar_sig = ectx["climax_opp_bar_sig"]
    climax_ma3_exit_sig = ectx["climax_ma3_exit_sig"]

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: int | None = None
    reason = "end_horizon"
    ever_climax = False
    end_lim = min(j_entry + 9999, max_idx)

    for cur_i in range(j_entry + 1, end_lim + 1):
        om = float(o_arr[cur_i])
        hm = float(h_arr[cur_i])
        lm = float(l_arr[cur_i])
        cm = float(c_arr[cur_i])
        at_cur = float(atr_eff[cur_i]) if np.isfinite(atr_eff[cur_i]) and atr_eff[cur_i] > 0.0 else atr_j

        if om <= sl_p:
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if lm <= sl_p:
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break

        fav = hm - entry_p
        if fav > best_fav:
            best_fav = fav
        final_p, final_i = cm, cur_i

        if use_stepbe:
            if best_fav >= 2.0 * r_denom:
                if be_net > sl_p:
                    sl_p = be_net
                    if be_i is None:
                        be_i = cur_i
            elif best_fav >= 1.4 * r_denom:
                cand_half = entry_p - 0.35 * r_denom
                if cand_half > sl_p:
                    sl_p = cand_half

        if best_fav >= 3.0 * r_denom:
            cand_sl = (entry_p + best_fav) - 3.0 * at_cur
            if cand_sl > sl_p:
                sl_p = cand_sl
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        if policy == "Base":
            continue

        if int(reg_state[cur_i]) == co_fsm.STATE_R3_CLIMAX_DETACH:
            ever_climax = True
            ep_silky = bool(climax_was_silky[cur_i])
            cross_ma3 = bool(climax_ma3_exit_sig[cur_i])
            opp_bar_high = bool(climax_opp_bar_sig[cur_i]) and (float(dc_f[cur_i]) >= 2.0)
            in_net_profit = (cm - entry_p) > pure_2t_price

            if policy == "CX1_Climax_MA3Cross":
                if in_net_profit and cross_ma3:
                    final_p, final_i, reason = cm, cur_i, "climax_ma3_tp"
                    break
            elif policy == "CX2_Climax_OppBarOrMA3":
                if in_net_profit and (opp_bar_high or cross_ma3):
                    final_p, final_i = cm, cur_i
                    reason = "climax_opp_tp" if (opp_bar_high and not cross_ma3) else "climax_ma3_tp"
                    break
            elif policy == "CX3_Climax_MA3Cross_NonSilky":
                if (not ep_silky) and in_net_profit and cross_ma3:
                    final_p, final_i, reason = cm, cur_i, "climax_ma3_nonsilky_tp"
                    break
            elif policy == "CX4_Climax_RatchetBar":
                if (best_fav >= 1.0 * r_denom) and (opp_bar_high or cross_ma3):
                    cand_r = max(be_net, lm - 2.0 * tick)
                    if cand_r > sl_p and cand_r < cm:
                        sl_p = cand_r
                        if be_i is None and sl_p >= entry_p:
                            be_i = cur_i

    gross_r = (final_p - entry_p) / r_denom
    c_1t_r = float(cost_info["pure_1t_price"]) / r_denom
    c_2t_r = pure_2t_price / r_denom
    d_e = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    d_x = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    c_d57_r = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"]) / r_denom

    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_r),
        "net_1t_r": float(gross_r - c_1t_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
        "had_climax_in_trade": bool(ever_climax),
    }
