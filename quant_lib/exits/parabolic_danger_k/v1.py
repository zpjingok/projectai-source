"""Parabolic Danger-K (极拉后层流破裂首 K) geometric sensor & decoupled dynamic exit engine.

Research origin:
  ZPJ's 47 STR-V2-0013 ("危险 K", groups=['K>3']) samples submitted on 2026-11-24
  (41 unique market events across 3m..8d, futures + index + mt4:OILUSD).

Why existing exits miss these bars:
  - `quant_lib/exits/ma5_exhaust/v1.py` (`TS_MA5_Exhaust`) requires a 2-wave pullback
    followed by a 2nd peak test (`11/47` coverage).
  - `quant_lib/exits/ma_spoon/v1_1.py` (`MA_Spoon_v1.1`) requires >=2 bars of MA5-MA10
    spread contraction (`7/47` coverage).
  - `Unified_Exhaust_FSM(5,10)` requires S1->S2->S3 two-wave decay (`0/47` coverage).
  In contrast, Parabolic Danger-K captures SINGLE-WAVE multi-bar parabolic surges
  where price detaches far from fast/medium MAs ("rubber-band overextension") and
  prints the FIRST candle that breaks laminar parabolic flow.

Two-part geometric model:
  1. Sensor (3 zero-lookahead continuous-bar formulations, D-75):
     - `F1_ElasticSnapback` (Primary): dual-scale rubber-band stretch
       (ATR-normalized MA5/MA10 detachment + dimensionless carrier-normalized stretch
       `Lambda_{10/20} = (P_ext - M10) / max(M10 - M20, 0.35 * ATR)`) + first laminar-break
       candle (`k_break` & `snap_m5`) while still high above MA10.
     - `F2_KinematicLead` (Contrast): 4-bar price surge velocity leading MA10 velocity
       (`v_P / max(v_M10, 0.05) >= 2.20`) + snapback K.
     - `F3_DetachedRunBreach` (Contrast): >=3 consecutive closes detached above MA5
       followed by critical MA3 keep-slope breach (`P_C[t] < P_C[t-3]` per D-71) or
       strong counter body.
  2. Decoupled Execution Policies (`simulate_pdk_exit_causal`):
     - `Base`: Exact `Wait3R_No48` or `StepBE_No48` baseline.
     - `P1_DumpAll`: Exit 100% at Close[t] when Danger-K fires with MFE >= 1.0R & open R >= 0.25.
     - `P2_BarRatchet`: Tighten SL to Danger-K opposite extreme - 2*tick (MFE >= 1.0R).
     - `P3_Chandelier18_Disarm`: Tighten chandelier to 1.8*ATR + net BE when armed; disarm
       back to 3.0*ATR if a subsequent bar closes beyond the Danger-K peak.
     - `P4_ContextRouted_H1`: Route by causal macro river (`WithRiver`: MA20>MA35>MA60
       with v35>0 & v60>0) -> non-river uses fast `P2_BarRatchet` (MFE >= 1.0R);
       with-river protects net BE / MA10 corridor floor (`M10 - 0.25*ATR`, MFE >= 1.5R)
       without choking high-altitude MA5-kiss shakeouts.
     - `P5_ContFailHalf_H3`: Arm on Danger-K (lift SL to net BE); scale out 50% ONLY on
       a second Danger-K / continuation-failure close < MA5 while armed.

Hard compliance:
  - Strictly causal (uses bars <= t only); continuous bar sequence (D-75, no calendar gap splits).
  - Exact affine mirror symmetry (`P' = K - P`) via `p0 = float(c[0])` origin translation.
  - Pure `stdlib + numpy` core; no cross-run imports.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Any, Sequence

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

VERSION = "1.0.0-pdk"
STRATEGY_ID = "exit_parabolic_danger_k_v1"
LABEL = "极拉危险K预警(v1)"
START_DATE = "2026-11-24"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "EXIT_ALERT"

VARIANTS: tuple[str, ...] = (
    "F1_ElasticSnapback",
    "F2_KinematicLead",
    "F3_DetachedRunBreach",
)

EXIT_POLICIES: tuple[str, ...] = (
    "Base",
    "P1_DumpAll",
    "P2_BarRatchet",
    "P3_Chandelier18_Disarm",
    "P4_ContextRouted_H1",
    "P5_ContFailHalf_H3",
)


def _safe_tick_size(symbol: str) -> float:
    try:
        from e08_backtest import core_v1 as core  # lazy import keeps AST pure at module level
        return float(core.get_symbol_tick(symbol))
    except Exception:
        return 1.0


def compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal SMA via exact sliding_window_view (zero cumsum drift)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p:
        out[p - 1 :] = sliding_window_view(arr.astype(np.float64), p).mean(axis=1)
    return out


def compute_atr14(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Strictly causal ATR(14) = SMA(TR, 14) on continuous bar sequence (D-75)."""
    n = len(c)
    tr = np.zeros(n, dtype=np.float64)
    if n == 0:
        return tr
    tr[0] = float(h[0] - l[0])
    if n > 1:
        pc = c[:-1]
        tr[1:] = np.maximum(
            h[1:] - l[1:],
            np.maximum(np.abs(h[1:] - pc), np.abs(l[1:] - pc)),
        )
    return compute_sma(tr, 14)


def compute_atr_eff(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    """1-bar lagged ATR14 matching Run 123/156/196 backtest exit execution convention."""
    atr14 = compute_atr14(h, l, c)
    n = len(c)
    if n == 0:
        return atr14
    atr_prev = np.r_[np.nan, atr14[:-1]]
    return np.where(np.isfinite(atr_prev) & (atr_prev > 0.0), atr_prev, atr14)


def compute_with_river_mask(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
) -> np.ndarray:
    """Causal macro river alignment: MA20 > MA35 > MA60 & dMA35 > 0 & dMA60 > 0 (directional)."""
    _ = o
    n = len(c)
    mask = np.zeros(n, dtype=bool)
    if n < 65:
        return mask
    p0 = float(c[0])
    s = float(side)
    c0 = c.astype(np.float64) - p0
    atr = compute_atr14(h.astype(np.float64) - p0, l.astype(np.float64) - p0, c0)
    m20 = s * compute_sma(c0, 20)
    m35 = s * compute_sma(c0, 35)
    m60 = s * compute_sma(c0, 60)
    v35 = np.diff(m35, prepend=np.nan)
    v60 = np.diff(m60, prepend=np.nan)
    valid = np.isfinite(m60) & np.isfinite(v60) & np.isfinite(atr) & (atr > 0.0)
    mask[valid] = (
        (m20[valid] > m35[valid])
        & (m35[valid] > m60[valid])
        & (v35[valid] > 0.0)
        & (v60[valid] > 0.0)
    )
    return mask


def scan_parabolic_danger_k(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
    *,
    tick: float = 0.0,
    min_atr_ticks: float = 6.0,
    variant: str = "F1_ElasticSnapback",
    cooldown: int = 4,
    min_j: int = 0,
) -> list[dict[str, Any]]:
    """Strictly causal single-side Parabolic Danger-K scanner across continuous OHLC bars."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side}")
    if variant not in VARIANTS:
        raise ValueError(f"Unsupported variant={variant}; expected one of {VARIANTS}")

    n = len(c)
    if n < 35:
        return []

    p0 = float(c[0])
    o0 = o.astype(np.float64) - p0
    h0 = h.astype(np.float64) - p0
    l0 = l.astype(np.float64) - p0
    c0 = c.astype(np.float64) - p0

    atr = compute_atr14(h0, l0, c0)
    m5_raw = compute_sma(c0, 5)
    m10_raw = compute_sma(c0, 10)
    m20_raw = compute_sma(c0, 20)

    s = float(side)
    so = (s * o0).tolist()
    sc = (s * c0).tolist()
    ext = (h0 if side == 1 else -l0).tolist()
    opp = (l0 if side == 1 else -h0).tolist()
    m5 = (s * m5_raw).tolist()
    m10 = (s * m10_raw).tolist()
    m20 = (s * m20_raw).tolist()
    atr_l = atr.tolist()
    h_raw = h.tolist()
    l_raw = l.tolist()

    safe_atr = np.where(atr > 0.0, atr, np.nan)
    sc_arr = s * c0
    so_arr = s * o0
    ext_arr = h0 if side == 1 else -l0
    opp_arr = l0 if side == 1 else -h0
    m5_s = s * m5_raw
    m10_s = s * m10_raw
    m20_s = s * m20_raw

    with np.errstate(divide="ignore", invalid="ignore"):
        d_ext_m5 = ((ext_arr - m5_s) / safe_atr).tolist()
        d_ext_m10 = ((ext_arr - m10_s) / safe_atr).tolist()
        d_c_m5 = ((sc_arr - m5_s) / safe_atr).tolist()
        sp10_20 = np.maximum(m10_s - m20_s, 0.35 * safe_atr)
        stretch_ratio = ((ext_arr - m10_s) / sp10_20).tolist()
        rng = np.maximum(ext_arr - opp_arr, 1e-12)
        c_pos = ((sc_arr - opp_arr) / rng).tolist()
        bdy = ((sc_arr - so_arr) / safe_atr).tolist()
        wck = ((ext_arr - np.maximum(sc_arr, so_arr)) / safe_atr).tolist()

    start_j = max(25, int(min_j))
    out: list[dict[str, Any]] = []
    last_fired = -10**9

    for j in range(start_j, n):
        if j - last_fired <= cooldown:
            continue
        aj = atr_l[j]
        if not (math.isfinite(aj) and aj > 0.0 and math.isfinite(m20[j])):
            continue
        if tick > 0.0 and (aj / tick) < min_atr_ticks:
            continue

        # Still elevated near/above MA10 (catch snapback before full trend breakdown)
        d_cm10 = (sc[j] - m10[j]) / aj
        if d_cm10 < -0.30:
            continue

        pk_m5 = max(d_ext_m5[j - 2], d_ext_m5[j - 1], d_ext_m5[j])
        pk_m10 = max(d_ext_m10[j - 2], d_ext_m10[j - 1], d_ext_m10[j])
        pk_rat = max(stretch_ratio[j - 2], stretch_ratio[j - 1], stretch_ratio[j])
        if not (math.isfinite(pk_m5) and math.isfinite(pk_m10) and math.isfinite(pk_rat)):
            continue

        imp5 = (max(ext[j - 4 : j + 1]) - min(opp[j - 5 : j + 1])) / aj
        loc_ext = ext[j] if ext[j] >= ext[j - 1] else ext[j - 1]
        rej_2b = (loc_ext - sc[j]) / aj

        bdy_j = bdy[j]
        wck_j = wck[j]
        cp_j = c_pos[j]
        k_break = (
            (bdy_j <= -0.15 and cp_j <= 0.55)
            or (wck_j >= 0.45 and cp_j <= 0.45)
            or (rej_2b >= 0.75 and cp_j <= 0.50)
        )
        if not k_break:
            continue

        snap_m5 = d_c_m5[j] < max(d_c_m5[j - 1], d_c_m5[j - 2]) - 0.25

        matched = False
        reason_tag = ""
        if variant == "F1_ElasticSnapback":
            over_ext_abs = pk_m5 >= 1.20 and pk_m10 >= 1.80 and imp5 >= 2.80
            over_ext_ratio = pk_m5 >= 1.00 and pk_m10 >= 1.20 and pk_rat >= 2.00 and imp5 >= 2.40
            if (over_ext_abs or over_ext_ratio) and snap_m5:
                matched = True
                reason_tag = "Abs+Ratio" if (over_ext_abs and over_ext_ratio) else ("AbsStretch" if over_ext_abs else "RatioStretch")
        elif variant == "F2_KinematicLead":
            vp_4 = (loc_ext - sc[j - 4]) / (4.0 * aj)
            vm10_4 = max((m10[j] - m10[j - 4]) / (4.0 * aj), 0.05)
            lead_ratio = vp_4 / vm10_4
            if vp_4 >= 0.55 and lead_ratio >= 2.20 and pk_m5 >= 1.15 and snap_m5:
                matched = True
                reason_tag = f"Lead={lead_ratio:.2f}"
        else:  # F3_DetachedRunBreach
            cnt_above = (
                (1 if sc[j - 4] > m5[j - 4] else 0)
                + (1 if sc[j - 3] > m5[j - 3] else 0)
                + (1 if sc[j - 2] > m5[j - 2] else 0)
                + (1 if sc[j - 1] > m5[j - 1] else 0)
            )
            broke_m3 = (sc[j] < sc[j - 3]) or (bdy_j <= -0.40) or (wck_j >= 0.50 and cp_j <= 0.35)
            if cnt_above >= 3 and pk_m10 >= 1.60 and imp5 >= 2.60 and broke_m3:
                matched = True
                reason_tag = f"Run={cnt_above}"

        if matched:
            last_fired = j
            pk_px = float(max(h_raw[j - 2 : j + 1]) if side == 1 else min(l_raw[j - 2 : j + 1]))
            out.append({
                "sig_idx": int(j),
                "side": int(side),
                "variant": variant,
                "reason": reason_tag,
                "ref_price": pk_px,
                "sl_price": pk_px,
                "pk_m5": round(pk_m5, 3),
                "pk_m10": round(pk_m10, 3),
                "pk_rat": round(pk_rat, 3),
                "imp5": round(imp5, 3),
                "rej_2b": round(rej_2b, 3),
                "note": f"{variant}({reason_tag}) pkM5={pk_m5:.2f}A pkM10={pk_m10:.2f}A Lam={pk_rat:.2f} imp5={imp5:.2f}A",
            })

    return out


def scan_mask(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
    *,
    tick: float = 0.0,
    min_atr_ticks: float = 6.0,
    variant: str = "F1_ElasticSnapback",
    cooldown: int = 4,
    min_j: int = 0,
) -> np.ndarray:
    """Return boolean trigger mask aligned with bar indices `0..len(c)-1`."""
    mask = np.zeros(len(c), dtype=bool)
    for ev in scan_parabolic_danger_k(
        o, h, l, c, side,
        tick=tick,
        min_atr_ticks=min_atr_ticks,
        variant=variant,
        cooldown=cooldown,
        min_j=min_j,
    ):
        mask[int(ev["sig_idx"])] = True
    return mask


def simulate_pdk_exit_causal(
    o_mir: np.ndarray,
    h_mir: np.ndarray,
    l_mir: np.ndarray,
    c_mir: np.ndarray,
    atr_eff: np.ndarray,
    ma5_mir: np.ndarray,
    ma10_mir: np.ndarray,
    dk_mask: np.ndarray,
    wr_mask: np.ndarray,
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: dict[str, float],
    times_c: np.ndarray,
    *,
    base_exit_mode: str = "Wait3R_No48",
    pdk_policy: str = "Base",
) -> dict[str, Any]:
    """
    Strictly causal single-leg exit simulator on long-normalized (`_mirror_chart_arrays`) inputs.

    Matches `run156.sim_exit_control_causal` bit-for-bit when `pdk_policy == "Base"` for
    `base_exit_mode in ("Wait3R_No48", "StepBE_No48")`.
    """
    if pdk_policy not in EXIT_POLICIES:
        raise ValueError(f"Unsupported pdk_policy={pdk_policy}; expected one of {EXIT_POLICIES}")

    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    entry_p = float(c_mir[j_entry])
    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else 1.0
    sl_p = float(sl_price) if side == 1 else -float(sl_price)
    be_net = entry_p + max(0.15 * r_denom, 2.0 * tick)

    use_stepbe = base_exit_mode == "StepBE_No48"
    use_chandelier = base_exit_mode in ("StepBE_No48", "Wait3R_No48")

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: int | None = None
    reason = "end_horizon"
    end_lim = min(j_entry + 9999, max_idx)

    # Stateful tracking for P3 / P5
    armed_p3 = False
    armed_peak_p3 = -1e18
    armed_p5 = False
    armed_peak_p5 = -1e18
    arm_bar_p5 = -1
    dipped_m5_p5 = False
    rem_frac = 1.0
    half_gross_r = 0.0
    half_i: int | None = None
    pdk_hits_on_trade = 0

    for cur_i in range(j_entry + 1, end_lim + 1):
        om = float(o_mir[cur_i])
        hm = float(h_mir[cur_i])
        lm = float(l_mir[cur_i])
        cm = float(c_mir[cur_i])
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

        # Baseline StepBE (when base_exit_mode == StepBE_No48)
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

        # Baseline 3.0 ATR chandelier once MFE >= 3.0R
        if use_chandelier and best_fav >= 3.0 * r_denom:
            cand_sl = (entry_p + best_fav) - 3.0 * at_cur
            if cand_sl > sl_p:
                sl_p = cand_sl
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        if pdk_policy == "Base":
            continue

        is_dk = bool(dk_mask[cur_i])
        if is_dk:
            pdk_hits_on_trade += 1

        # P3 Disarm if close exceeds armed peak
        if armed_p3 and cm > armed_peak_p3:
            armed_p3 = False

        # P5 state update while armed
        if armed_p5 and rem_frac == 1.0:
            if cm > armed_peak_p5:
                armed_p5 = False
                dipped_m5_p5 = False
            else:
                m5v = float(ma5_mir[cur_i])
                if math.isfinite(m5v) and (lm <= m5v or cm <= m5v):
                    dipped_m5_p5 = True
                if cur_i > arm_bar_p5 and (cm - entry_p) >= 0.30 * r_denom:
                    cont_fail = is_dk or (
                        dipped_m5_p5
                        and hm <= armed_peak_p5 + 0.50 * at_cur
                        and math.isfinite(m5v)
                        and cm < m5v
                    )
                    if cont_fail:
                        half_gross_r = (cm - entry_p) / r_denom
                        half_i = cur_i
                        rem_frac = 0.5
                        if be_net > sl_p:
                            sl_p = be_net
                            if be_i is None:
                                be_i = cur_i
                        continue

        if pdk_policy == "P1_DumpAll":
            if is_dk and best_fav >= 1.0 * r_denom and (cm - entry_p) >= 0.25 * r_denom:
                final_p, final_i, reason = cm, cur_i, "pdk_dump_all"
                break

        elif pdk_policy == "P2_BarRatchet":
            if is_dk and best_fav >= 1.0 * r_denom:
                cand_r = lm - 2.0 * tick
                if cand_r > sl_p:
                    sl_p = cand_r
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i

        elif pdk_policy == "P3_Chandelier18_Disarm":
            if is_dk and best_fav >= 1.5 * r_denom:
                armed_p3 = True
                armed_peak_p3 = max(armed_peak_p3, entry_p + best_fav)
            if armed_p3:
                cand_p3 = max(be_net, (entry_p + best_fav) - 1.8 * at_cur)
                if cand_p3 > sl_p:
                    sl_p = cand_p3
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i

        elif pdk_policy == "P4_ContextRouted_H1":
            if is_dk:
                if not bool(wr_mask[cur_i]):
                    if best_fav >= 1.0 * r_denom:
                        cand_a = lm - 2.0 * tick
                        if cand_a > sl_p:
                            sl_p = cand_a
                            if be_i is None and sl_p >= entry_p:
                                be_i = cur_i
                else:
                    if best_fav >= 1.5 * r_denom:
                        m10v = float(ma10_mir[cur_i])
                        m10_floor = (m10v - 0.25 * at_cur) if math.isfinite(m10v) else -1e18
                        cand_b = max(be_net, min(lm - 2.0 * tick, m10_floor))
                        if cand_b > sl_p:
                            sl_p = cand_b
                            if be_i is None and sl_p >= entry_p:
                                be_i = cur_i

        elif pdk_policy == "P5_ContFailHalf_H3":
            if is_dk and rem_frac == 1.0 and (not armed_p5) and best_fav >= 1.5 * r_denom:
                armed_p5 = True
                armed_peak_p5 = entry_p + best_fav
                arm_bar_p5 = cur_i
                dipped_m5_p5 = math.isfinite(float(ma5_mir[cur_i])) and (cm <= float(ma5_mir[cur_i]))
                if be_net > sl_p:
                    sl_p = be_net
                    if be_i is None:
                        be_i = cur_i

    tail_gross_r = (final_p - entry_p) / r_denom
    if half_i is not None:
        gross_r = 0.5 * half_gross_r + 0.5 * tail_gross_r
    else:
        gross_r = tail_gross_r

    c_1t_r = float(cost_info["pure_1t_price"]) / r_denom
    c_2t_r = float(cost_info["pure_2t_price"]) / r_denom

    d_e = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    d_x_tail = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    d57_tail = float(cost_info["d57_price"] if d_e == d_x_tail else cost_info["d57_on_price"])
    if half_i is not None:
        d_x_half = dt.datetime.fromtimestamp(int(times_c[half_i]), tz=dt.timezone.utc).date()
        d57_half = float(cost_info["d57_price"] if d_e == d_x_half else cost_info["d57_on_price"])
        c_d57_r = (0.5 * d57_half + 0.5 * d57_tail) / r_denom
    else:
        c_d57_r = d57_tail / r_denom

    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "pdk_hits_on_trade": int(pdk_hits_on_trade),
        "half_scaled_idx": int(half_i) if half_i is not None else None,
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_r),
        "net_1t_r": float(gross_r - c_1t_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
    }


def detect_signals(
    symbol: str,
    tf: str,
    bars: Sequence[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Incubator-compatible EXIT_ALERT entrypoint (for Workbench observation once deployed)."""
    _ = (tf, bars_by_tf)
    if len(bars) < 35:
        return []
    tick = _safe_tick_size(symbol)
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)

    hits: list[dict[str, Any]] = []
    for side in (1, -1):
        hits.extend(scan_parabolic_danger_k(o, h, l, c, side, tick=tick))
    hits.sort(key=lambda x: (int(x["sig_idx"]), -int(x["side"])))
    return hits
