"""Decoupled Tier-Routed Exit Simulator for Evolved S-Curve v2 (`v1`, D-72 / D-75 / D-77).

Implements strictly causal, continuous-OHLC, mirror-invariant exits cleanly separated by
Evolved S-Curve tier (`quant_lib/entries/s_curve/scurve_evolved_v2.py`):
  1. `Base`: Exact `Wait3R_No48` or `StepBE_No48` baseline (`0.0000R` unarmed identity).
  2. Extended-Trend `MA10` Stall-Divergence Exits (targeted at `Gold_Core_A_IT` / `S-0746`):
     - `SD1_StallDiv_Close`: Arms only in mature profitable trends (`bars_held >= 20`,
       `best_fav >= 3.0R`, `pk_ut10 >= 1.25`), latches `stalled_ma10` when `ut_10 <= 0.35 * pk_ut10`
       (self-disarming if `MA10` genuinely re-accelerates `ut_10 >= 0.75 * pk_ut10`). When price
       makes a new post-stall extreme (`best_fav > fav_at_stall`, `dc_10 >= 0.80 ATR`) while
       `MA10` fails to catch up (`ut_10 < 0.60 * pk_ut10`, `ut_10[i] <= ut_10[i-1]`,
       `ut_20[i] < pk_ut20`) and `net_profit > 2t`, close 100% at `Close[i]`.
     - `SD2_StallDiv_Ratchet`: Identical stall-divergence condition, but never market-dumps;
       instead ratchets SL up to `max(be_net, min(l_arr[i-1], l_arr[i]) - 2 * tick)` while `< Close[i]`.
  3. `Tier_B` Wave-1 Reversal Exits (`n_ma_pos <= 6`, targeted at post-10-bar stagnation `r20-10=+0.01`):
     - `TB1_Bar10_StallClose`: When `bars_held >= 10` and held carrier slope `ut_m < 0.35`:
       close at `Close[i]` if in net profit `> 2t` and `Close[i] < ma_f[i]`; otherwise if
       `best_fav >= 1.0R`, ratchet SL to `be_net`.
     - `TB1r_Bar10_StallRatchet`: Never market-dumps; for `bars_held >= 10` and `ut_m < 0.35`,
       when `best_fav >= 1.0R`, ratchet SL up to `max(be_net, min(l_arr[i-1], l_arr[i]) - 2 * tick)`
       while `< Close[i]`.
     - `TB3_Fixed10_Ctrl`: Diagnostic fixed 10-bar close control (`bars_held == 10`).

Exact equations, variable glossary, unselected `SD3`, and plain-Chinese explanation live in
`FORMULA.md` in the same directory.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Any, Sequence

import numpy as np

from quant_lib.exits.parabolic_danger_k import v1 as pdk

VERSION = "1.0.0-stre"

TIER_EXIT_POLICIES: tuple[str, ...] = (
    "Base",
    "SD1_StallDiv_Close",
    "SD2_StallDiv_Ratchet",
    "TB1_Bar10_StallClose",
    "TB1r_Bar10_StallRatchet",
    "TB3_Fixed10_Ctrl",
)


def _compute_ut(ma_arr: np.ndarray, atr_eff: np.ndarray, p: int) -> np.ndarray:
    """Compute strictly causal scale-normalized slope `((ma[i]-ma[i-1])/atr_eff[i])*sqrt(p)`."""
    n = len(ma_arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n <= 1:
        return out
    sqrt_p = math.sqrt(float(p))
    with np.errstate(divide="ignore", invalid="ignore"):
        valid = np.isfinite(ma_arr[1:]) & np.isfinite(ma_arr[:-1]) & np.isfinite(atr_eff[1:]) & (atr_eff[1:] > 0.0)
        vals = ((ma_arr[1:] - ma_arr[:-1]) / np.where(atr_eff[1:] > 0.0, atr_eff[1:], 1.0)) * sqrt_p
        out[1:] = np.where(valid, vals, np.nan)
    return out


def precompute_tier_exit_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
    *,
    periods: Sequence[int] = (5, 10, 20, 35),
) -> dict[str, Any]:
    """Precompute drift-free p0-shifted mirror-invariant arrays & causal MA kinematics for exits."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")

    o_f = np.asarray(o, dtype=np.float64)
    h_f = np.asarray(h, dtype=np.float64)
    l_f = np.asarray(l, dtype=np.float64)
    c_f = np.asarray(c, dtype=np.float64)
    n = len(c_f)
    p0 = float(c_f[0]) if n > 0 else 0.0

    if side == 1:
        o0_m, h0_m, l0_m, c0_m = o_f - p0, h_f - p0, l_f - p0, c_f - p0
    else:
        o0_m, h0_m, l0_m, c0_m = p0 - o_f, p0 - l_f, p0 - h_f, p0 - c_f

    atr14 = pdk.compute_atr14(h0_m, l0_m, c0_m)
    atr_eff = pdk.compute_atr_eff(h0_m, l0_m, c0_m)

    ma_by_p: dict[int, np.ndarray] = {}
    ut_by_p: dict[int, np.ndarray] = {}
    for p_raw in periods:
        p_int = int(p_raw)
        ma_p = pdk.compute_sma(c0_m, p_int)
        ma_by_p[p_int] = ma_p
        ut_by_p[p_int] = _compute_ut(ma_p, atr_eff, p_int)

    return {
        "version": VERSION,
        "side": int(side),
        "n": n,
        "p0": p0,
        "o0_m": o0_m,
        "h0_m": h0_m,
        "l0_m": l0_m,
        "c0_m": c0_m,
        "atr14": atr14,
        "atr_eff": atr_eff,
        "ma_by_p": ma_by_p,
        "ut_by_p": ut_by_p,
    }


def simulate_tier_routed_exit_causal(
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
    policy: str = "Base",
    scale_f: int = 10,
    scale_m: int = 20,
) -> dict[str, Any]:
    """Strictly causal tier-routed dynamic exit simulator on p0-shifted coordinates."""
    if policy not in TIER_EXIT_POLICIES:
        raise ValueError(f"Unsupported policy={policy!r}; expected one of {TIER_EXIT_POLICIES}")
    if base_exit_mode not in ("StepBE_No48", "Wait3R_No48"):
        raise ValueError(f"Unsupported base_exit_mode={base_exit_mode!r}")

    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    p0 = float(ectx["p0"])

    o_arr: np.ndarray = ectx["o0_m"]
    h_arr: np.ndarray = ectx["h0_m"]
    l_arr: np.ndarray = ectx["l0_m"]
    c_arr: np.ndarray = ectx["c0_m"]
    atr_eff: np.ndarray = ectx["atr_eff"]

    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else 1.0
    sl_p = (float(sl_price) - p0) if side == 1 else (p0 - float(sl_price))
    entry_p = float(c_arr[j_entry])
    be_net = entry_p + max(0.15 * r_denom, 2.0 * tick)
    pure_2t_price = float(cost_info["pure_2t_price"])
    use_stepbe = base_exit_mode == "StepBE_No48"

    is_sd = policy in ("SD1_StallDiv_Close", "SD2_StallDiv_Ratchet")
    is_tb_stall = policy in ("TB1_Bar10_StallClose", "TB1r_Bar10_StallRatchet")

    ma_10 = ectx["ma_by_p"][10]
    ut_10 = ectx["ut_by_p"][10]
    ut_20 = ectx["ut_by_p"][20]
    ma_f = ectx["ma_by_p"][int(scale_f)]
    ut_m = ectx["ut_by_p"][int(scale_m)]

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: int | None = None
    reason = "end_horizon"
    had_policy_armed = False

    pk_ut10 = float(ut_10[j_entry]) if np.isfinite(ut_10[j_entry]) else 0.0
    pk_ut20 = float(ut_20[j_entry]) if np.isfinite(ut_20[j_entry]) else 0.0
    stalled_ma10 = False
    fav_at_stall = 0.0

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

        bars_held = cur_i - j_entry
        in_net_profit = (cm - entry_p) > pure_2t_price

        if is_sd:
            u10_cur = float(ut_10[cur_i]) if np.isfinite(ut_10[cur_i]) else 0.0
            u10_prev = float(ut_10[cur_i - 1]) if np.isfinite(ut_10[cur_i - 1]) else u10_cur
            u20_cur = float(ut_20[cur_i]) if np.isfinite(ut_20[cur_i]) else 0.0
            if u10_cur > pk_ut10:
                pk_ut10 = u10_cur
            if u20_cur > pk_ut20:
                pk_ut20 = u20_cur

            if stalled_ma10 and pk_ut10 > 0.0 and u10_cur >= 0.75 * pk_ut10:
                stalled_ma10 = False

            if (not stalled_ma10) and bars_held >= 20 and best_fav >= 3.0 * r_denom and pk_ut10 >= 1.25:
                if u10_cur <= 0.35 * pk_ut10:
                    stalled_ma10 = True
                    fav_at_stall = best_fav
                    had_policy_armed = True

            if stalled_ma10:
                m10_cur = float(ma_10[cur_i])
                dc10 = (cm - m10_cur) / at_cur if np.isfinite(m10_cur) else 0.0
                div_hit = (
                    (best_fav > fav_at_stall)
                    and (dc10 >= 0.80)
                    and in_net_profit
                    and (u10_cur < 0.60 * pk_ut10)
                    and (u10_cur <= u10_prev)
                    and (u20_cur < pk_ut20)
                )
                if div_hit:
                    if policy == "SD1_StallDiv_Close":
                        final_p, final_i, reason = cm, cur_i, "ma10_stall_div_tp"
                        break
                    # SD2_StallDiv_Ratchet
                    prev_l = float(l_arr[cur_i - 1])
                    cand_r = max(be_net, min(prev_l, lm) - 2.0 * tick)
                    if cand_r > sl_p and cand_r < cm:
                        sl_p = cand_r
                        if be_i is None and sl_p >= entry_p:
                            be_i = cur_i

        elif is_tb_stall and bars_held >= 10:
            um_cur = float(ut_m[cur_i]) if np.isfinite(ut_m[cur_i]) else 0.0
            if um_cur < 0.35:
                had_policy_armed = True
                mf_cur = float(ma_f[cur_i])
                if policy == "TB1_Bar10_StallClose":
                    if in_net_profit and np.isfinite(mf_cur) and (cm < mf_cur):
                        final_p, final_i, reason = cm, cur_i, "tierb_bar10_stall_tp"
                        break
                    if best_fav >= 1.0 * r_denom and be_net > sl_p and be_net < cm:
                        sl_p = be_net
                        if be_i is None:
                            be_i = cur_i
                elif policy == "TB1r_Bar10_StallRatchet":
                    if best_fav >= 1.0 * r_denom:
                        prev_l = float(l_arr[cur_i - 1])
                        cand_r = max(be_net, min(prev_l, lm) - 2.0 * tick)
                        if cand_r > sl_p and cand_r < cm:
                            sl_p = cand_r
                            if be_i is None and sl_p >= entry_p:
                                be_i = cur_i

        elif policy == "TB3_Fixed10_Ctrl" and bars_held == 10:
            had_policy_armed = True
            final_p, final_i, reason = cm, cur_i, "tierb_fixed10_ctrl"
            break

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
        "had_policy_armed": bool(had_policy_armed),
    }


__all__ = [
    "VERSION",
    "TIER_EXIT_POLICIES",
    "precompute_tier_exit_context",
    "simulate_tier_routed_exit_causal",
]
