"""Early-Launch Climax MA3 Fast-Exit & Orbit-Hold Simulator (`v2`, D-68 / D-72 / D-75 / D-77).

Exact Mathematical Formulations (extending `quant_lib.exits.climax_ma3_exit.v1`):
All policies run strictly causally in `p0 = closes[0]` origin-shifted mirror-invariant coordinates
(`o0_m, h0_m, l0_m, c0_m`) on continuous OHLC bars (zero calendar time, zero `entries/` imports).
Consumes `quant_lib.regimes.climax_orbit_fsm.v1` states (`STATE_R2_STEADY_ORBIT = 2`,
`STATE_R3_CLIMAX_DETACH = 3`) and `climax_was_silky / climax_opp_bar_sig / climax_ma3_exit_sig`.

In-trade tracking for entry bar `j_entry` and bar `cur_i = j_entry + k` (`k >= 1`):
  - `ever_orbit`: initialized to `reg_state[j_entry] == R2_STEADY_ORBIT`; set `True` permanently
    whenever any in-trade bar `cur_i` enters `R2_STEADY_ORBIT`.
  - `is_r3_onset`: `(reg_state[cur_i] == R3_CLIMAX_DETACH) and (not in_r3_prev)`, where `in_r3_prev`
    tracks whether `cur_i - 1 > j_entry` was already inside `R3_CLIMAX_DETACH` (`False` before `k=1`,
    so an already-climaxing `k=1` bar also counts as in-trade launch onset).
  - M1 (Bar-Horizon Launch Window, `early_max_bars = 6`):
    `early_r3_ep_active` arms `True` on `is_r3_onset` iff `1 <= k <= early_max_bars` and remains
    `True` throughout that single continuous `R3` episode until `reg_state[cur_i] != R3_CLIMAX_DETACH`.
  - M2 (Zero-Constant Pure State-Transition Pre-Orbit Gate, D-68):
    `pre_orbit_r3_ep_active` arms `True` on `is_r3_onset` iff `(not ever_orbit) and (not climax_was_silky[cur_i])`
    and remains `True` throughout that single continuous `R3` episode. Once any bar has visited `R2_STEADY_ORBIT`,
    all subsequent `R3` episodes remain on `Base` (`0.0` float diff).
  - M3 (Early Launch + Pre-Chandelier Blind-Zone, `< 3.0R`):
    Restricts `M1` firing strictly to bars where `best_fav < 3.0 * r_denom` (before `Wait3R`/`StepBE`
    has armed its `3.0 * ATR_eff` chandelier stop).

Policies (`EARLY_CLIMAX_EXIT_POLICIES`):
  - `Base`: Exact baseline (`StepBE_No48` or `Wait3R_No48`) in `p0`-shifted mirror coordinates.
  - `CX1_FullHorizon`: Full-horizon `R3` `MA3`-cross exit (`Run 224 CX1` single-variable ablation control).
  - `EC1_Early6_MA3Cross`: M1 (`k_onset <= 6`), exit at `Close[cur_i]` when `in_net_profit` & `cross_ma3`.
  - `EC2_Early6_OppOrMA3`: M1 (`k_onset <= 6`), exit at `Close[cur_i]` when `in_net_profit` & `(opp_bar_high or cross_ma3)`.
  - `EC3_PreOrbit_MA3Cross`: M2 (pure pre-orbit, no constant `6`), exit at `Close[cur_i]` when `in_net_profit` & `cross_ma3`.
  - `EC4_Early6_Pre3R_MA3Cross`: M3 (`k_onset <= 6` & `best_fav < 3.0R`), exit at `Close[cur_i]` when `in_net_profit` & `cross_ma3`.

Plain-Chinese meaning & failure boundary:
  - 在看什么：只针对“刚入场后尚未走成均线轨道、就先爆发急拉/急跌离轨（如 `S-0744` `k=2..4`）”的早段暴冲，在净盈利跨过 `MA3` 时提前落袋并释槽再入；已走入 `MA20/35` 慢轨后段或已冲破 `3R` 触发吊灯的主升加速波段（如 `Run 224` 中被误砍的 `10m/60m` 趋势单），一律 `0` 干预交还 `Base` 死拿肥尾。
  - 怎么算：纯连续 OHLC 因果仿真，全变体统一跑在 `p0 = closes[0]` 平移坐标下保证多空仿射镜像与正比例缩放精确 `0` 差，未触发 `policy_armed` 的交易逐比特等于 `Base`。
  - 什么时候会判错：若一笔高弹性突破单在入场前 `6` 根内即暴冲 `>3.2 ATR`、但因横盘轻微触碰 `MA3` 后立刻走出 `5R~10R` 单边主升浪，`EC1/EC2/EC3` 仍会在早段落袋（`EC4` 在突破 `3.0R` 后不再误平，但 `<3.0R` 区间仍有早平折损风险）。
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Sequence

import numpy as np

from quant_lib.exits.climax_ma3_exit.v1 import precompute_climax_exit_context as _precompute_v1_ectx
from quant_lib.regimes.climax_orbit_fsm import v1 as co_fsm

VERSION = "2.0.0-early-cx-ma3"

EARLY_CLIMAX_EXIT_POLICIES: tuple[str, ...] = (
    "Base",
    "CX1_FullHorizon",
    "EC1_Early6_MA3Cross",
    "EC2_Early6_OppOrMA3",
    "EC3_PreOrbit_MA3Cross",
    "EC4_Early6_Pre3R_MA3Cross",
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
    """Reuse `climax_ma3_exit.v1` drift-free context with `v2` version tag."""
    ectx = dict(_precompute_v1_ectx(o, h, l, c, side, triad=triad, reg_ctx=reg_ctx))
    ectx["version"] = VERSION
    return ectx


def simulate_early_climax_ma3_exit_causal(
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
    policy: str = "EC1_Early6_MA3Cross",
    early_max_bars: int = 6,
) -> dict[str, Any]:
    """Strictly causal dynamic exit simulator restricting climax MA3 locks to early-launch episodes."""
    if policy not in EARLY_CLIMAX_EXIT_POLICIES:
        raise ValueError(f"Unsupported policy={policy!r}; expected one of {EARLY_CLIMAX_EXIT_POLICIES}")
    if base_exit_mode not in ("StepBE_No48", "Wait3R_No48"):
        raise ValueError(f"Unsupported base_exit_mode={base_exit_mode!r}")
    if early_max_bars < 1:
        raise ValueError(f"early_max_bars must be >= 1, got {early_max_bars!r}")

    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    p0 = float(ectx["p0"])
    atr_eff = ectx["atr_eff"]
    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else 1.0

    use_stepbe = base_exit_mode == "StepBE_No48"

    o_arr = ectx["o0_m"]
    h_arr = ectx["h0_m"]
    l_arr = ectx["l0_m"]
    c_arr = ectx["c0_m"]
    sl_p = (float(sl_price) - p0) if side == 1 else (p0 - float(sl_price))

    entry_p = float(c_arr[j_entry])
    be_net = entry_p + max(0.15 * r_denom, 2.0 * tick)
    pure_2t_price = float(cost_info["pure_2t_price"])

    reg_state = ectx["reg_state"]
    dc_f = ectx["dc_f"]
    climax_was_silky = ectx["climax_was_silky"]
    climax_opp_bar_sig = ectx["climax_opp_bar_sig"]
    climax_ma3_exit_sig = ectx["climax_ma3_exit_sig"]

    ever_orbit = int(reg_state[j_entry]) == co_fsm.STATE_R2_STEADY_ORBIT
    in_r3_prev = False
    early_r3_ep_active = False
    pre_orbit_r3_ep_active = False
    ever_any_r3 = False
    ever_policy_armed = False

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: int | None = None
    reason = "end_horizon"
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

        st_cur = int(reg_state[cur_i])
        if st_cur == co_fsm.STATE_R2_STEADY_ORBIT:
            ever_orbit = True

        if st_cur == co_fsm.STATE_R3_CLIMAX_DETACH:
            ever_any_r3 = True
            if not in_r3_prev:
                bars_in_trade = cur_i - j_entry
                early_r3_ep_active = bars_in_trade <= early_max_bars
                pre_orbit_r3_ep_active = (not ever_orbit) and (not bool(climax_was_silky[cur_i]))
            in_r3_prev = True
        else:
            in_r3_prev = False
            early_r3_ep_active = False
            pre_orbit_r3_ep_active = False

        if policy == "Base":
            continue

        if policy == "CX1_FullHorizon":
            policy_armed = st_cur == co_fsm.STATE_R3_CLIMAX_DETACH
        elif policy in ("EC1_Early6_MA3Cross", "EC2_Early6_OppOrMA3"):
            policy_armed = early_r3_ep_active
        elif policy == "EC3_PreOrbit_MA3Cross":
            policy_armed = pre_orbit_r3_ep_active
        else:  # EC4_Early6_Pre3R_MA3Cross
            policy_armed = early_r3_ep_active and (best_fav < 3.0 * r_denom)

        if not policy_armed:
            continue

        ever_policy_armed = True
        cross_ma3 = bool(climax_ma3_exit_sig[cur_i])
        opp_bar_high = bool(climax_opp_bar_sig[cur_i]) and (float(dc_f[cur_i]) >= 2.0)
        in_net_profit = (cm - entry_p) > pure_2t_price

        if not in_net_profit:
            continue

        if policy == "CX1_FullHorizon":
            if cross_ma3:
                final_p, final_i, reason = cm, cur_i, "climax_ma3_tp"
                break
        elif policy == "EC1_Early6_MA3Cross":
            if cross_ma3:
                final_p, final_i, reason = cm, cur_i, "early6_ma3_tp"
                break
        elif policy == "EC2_Early6_OppOrMA3":
            if opp_bar_high or cross_ma3:
                final_p, final_i = cm, cur_i
                reason = "early6_opp_tp" if (opp_bar_high and not cross_ma3) else "early6_ma3_tp"
                break
        elif policy == "EC3_PreOrbit_MA3Cross":
            if cross_ma3:
                final_p, final_i, reason = cm, cur_i, "preorbit_ma3_tp"
                break
        else:  # EC4_Early6_Pre3R_MA3Cross
            if cross_ma3:
                final_p, final_i, reason = cm, cur_i, "early6_pre3r_ma3_tp"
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
        "had_climax_in_trade": bool(ever_any_r3),
        "had_policy_armed": bool(ever_policy_armed),
    }
