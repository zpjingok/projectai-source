"""Decoupled Tier-Routed Exit Simulator v2 (`v2`, D-72 / D-75 / D-77 / Run 230).

Extends frozen `quant_lib/exits/scurve_tier_routed_exit/v1.py` (`08d62ae63ccb`, untouched) with
an orthogonal `wick_shield` parameter for `Wait3R_No48` / `StepBE_No48` 3*ATR chandelier trailing:
  - `"NONE"`: Bit-for-bit identical to `v1.py` (intra-bar extreme chandelier `cand_hl`).
  - `"WS0_CloseUncond"`: Simple unconditional control using completed close extremum `cand_cl`.
  - `"WS1a_Close_MA35"`: Uses `cand_cl` iff `ma20_steady` and `ma3 >= ma5`, else `cand_hl`.
  - `"WS1b_Close_Ded10"`: Uses `cand_cl` iff `ma20_steady` and `c[i] > c[i-9]` & `ut10 > 0`, else `cand_hl`.
  - `"WS2a_MA10Cap_MA35"`: Non-intrusive cap at `MA10 - 2*tick` iff `ma20_steady` & `ma3 >= ma5` & `cand_hl > m10_cap`.
  - `"WS2b_MA10Cap_Ded10"`: Non-intrusive cap at `MA10 - 2*tick` iff `ma20_steady` & `ded10_ok` & `cand_hl > m10_cap`.
  - `"WS3_MA10Cap_BreakRatchet"`: `WS2` cap under `(ma35_ok or ded10_ok)`, then two-bar low ratchet upon dual break.

Exact formulas and failure boundaries are documented in `FORMULA.md`.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Any, Sequence

import numpy as np

from quant_lib.exits.scurve_tier_routed_exit import v1 as stre_v1

VERSION = "2.0.0-stre"

TIER_EXIT_POLICIES: tuple[str, ...] = stre_v1.TIER_EXIT_POLICIES

WICK_SHIELD_MODES: tuple[str, ...] = (
    "NONE",
    "WS0_CloseUncond",
    "WS1a_Close_MA35",
    "WS1b_Close_Ded10",
    "WS2a_MA10Cap_MA35",
    "WS2b_MA10Cap_Ded10",
    "WS3_MA10Cap_BreakRatchet",
)


def precompute_tier_exit_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
    *,
    periods: Sequence[int] = (3, 5, 10, 20, 35),
) -> dict[str, Any]:
    """Precompute p0-shifted mirror-invariant OHLC and causal MA kinematics (periods include 3,5,10,20,35)."""
    return stre_v1.precompute_tier_exit_context(o, h, l, c, side, periods=periods)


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
    wick_shield: str = "NONE",
    scale_f: int = 10,
    scale_m: int = 20,
) -> dict[str, Any]:
    """Strictly causal tier-routed dynamic exit simulator v2 with optional `wick_shield`."""
    if policy not in TIER_EXIT_POLICIES:
        raise ValueError(f"Unsupported policy={policy!r}; expected one of {TIER_EXIT_POLICIES}")
    if wick_shield not in WICK_SHIELD_MODES:
        raise ValueError(f"Unsupported wick_shield={wick_shield!r}; expected one of {WICK_SHIELD_MODES}")
    if base_exit_mode not in ("StepBE_No48", "Wait3R_No48"):
        raise ValueError(f"Unsupported base_exit_mode={base_exit_mode!r}")

    if wick_shield == "NONE":
        out = stre_v1.simulate_tier_routed_exit_causal(
            ectx, j_entry, max_idx, side, sl_price, risk_denom, cost_info, times_c,
            base_exit_mode=base_exit_mode, policy=policy, scale_f=scale_f, scale_m=scale_m,
        )
        out["had_ws_armed"] = False
        return out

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

    ma_3 = ectx["ma_by_p"][3]
    ma_5 = ectx["ma_by_p"][5]
    ma_10 = ectx["ma_by_p"][10]
    ut_10 = ectx["ut_by_p"][10]
    ut_20 = ectx["ut_by_p"][20]
    ma_f = ectx["ma_by_p"][int(scale_f)]
    ut_m = ectx["ut_by_p"][int(scale_m)]

    best_fav = 0.0
    best_close_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: int | None = None
    reason = "end_horizon"
    had_policy_armed = False
    had_ws_armed = False
    had_spike_shield = False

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
        cfav = cm - entry_p
        if fav > best_fav:
            best_fav = fav
        if cfav > best_close_fav:
            best_close_fav = cfav
        final_p, final_i = cm, cur_i

        u10_cur = float(ut_10[cur_i]) if np.isfinite(ut_10[cur_i]) else 0.0
        u10_prev = float(ut_10[cur_i - 1]) if np.isfinite(ut_10[cur_i - 1]) else u10_cur
        u20_cur = float(ut_20[cur_i]) if np.isfinite(ut_20[cur_i]) else 0.0
        if u10_cur > pk_ut10:
            pk_ut10 = u10_cur
        if u20_cur > pk_ut20:
            pk_ut20 = u20_cur

        in_net_profit = (cm - entry_p) > pure_2t_price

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
            cand_hl = (entry_p + best_fav) - 3.0 * at_cur
            cand_cl = (entry_p + best_close_fav) - 3.0 * at_cur
            m10_val = float(ma_10[cur_i])
            m10_cap = (m10_val - 2.0 * tick) if np.isfinite(m10_val) else cand_hl

            ma20_steady = (u20_cur > 0.0) and (u20_cur >= 0.50 * max(pk_ut20, 0.0))
            ma3_v = float(ma_3[cur_i])
            ma5_v = float(ma_5[cur_i])
            ma35_ok = bool(np.isfinite(ma3_v) and np.isfinite(ma5_v) and ma3_v >= ma5_v)
            ded10_ok = bool(cur_i >= 9 and cm > float(c_arr[cur_i - 9]) and u10_cur > 0.0)

            cand_sl = cand_hl
            if wick_shield == "WS0_CloseUncond":
                cand_sl = cand_cl
            elif wick_shield == "WS1a_Close_MA35":
                if ma20_steady and ma35_ok:
                    cand_sl = cand_cl
            elif wick_shield == "WS1b_Close_Ded10":
                if ma20_steady and ded10_ok:
                    cand_sl = cand_cl
            elif wick_shield == "WS2a_MA10Cap_MA35":
                if ma20_steady and ma35_ok and cand_hl > m10_cap:
                    cand_sl = m10_cap
            elif wick_shield == "WS2b_MA10Cap_Ded10":
                if ma20_steady and ded10_ok and cand_hl > m10_cap:
                    cand_sl = m10_cap
            elif wick_shield == "WS3_MA10Cap_BreakRatchet":
                if ma20_steady and (ma35_ok or ded10_ok):
                    if cand_hl > m10_cap:
                        had_spike_shield = True
                        cand_sl = m10_cap
                elif had_spike_shield and (not ma35_ok) and (not ded10_ok) and in_net_profit:
                    prev_l = float(l_arr[cur_i - 1])
                    cand_r = max(be_net, min(prev_l, lm) - 2.0 * tick)
                    if cand_r > cand_sl and cand_r < cm:
                        cand_sl = cand_r

            if (cand_sl != cand_hl) and (max(cand_sl, cand_hl) > sl_p):
                had_ws_armed = True
            if cand_sl > sl_p:
                sl_p = cand_sl
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        if policy == "Base":
            continue

        bars_held = cur_i - j_entry

        if is_sd:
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
        "had_ws_armed": bool(had_ws_armed),
    }


__all__ = [
    "VERSION",
    "TIER_EXIT_POLICIES",
    "WICK_SHIELD_MODES",
    "precompute_tier_exit_context",
    "simulate_tier_routed_exit_causal",
]
