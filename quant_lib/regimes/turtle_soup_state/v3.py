"""Turtle Soup v3: Extended Non-S Wave -> Shelf Coiling -> Breakout Thrust -> Tip Reversal K (`D-72 / D-75 / D-77 / D-78`).

Research origin:
  ZPJ's 2026-11-27 SSE.000852 (`2d`, `240m`, `15m`) refinement clarifying the full causal lifecycle
  of the two-way danger zone:
    - Healthy pullback/S-resumption (`2d 2026-09-23..11-16`) -> NOT this stage (`S0_NEUTRAL_HEALTHY`).
    - Pre-breakout shelf coiling (`15m 11-20 09:30..14:15`, `15m 11-25 10:30..11-26 13:30`) -> NOT yet
      dangerous (`S2_SHELF_COILING`).
    - Post-shelf breakout beyond the coil extreme (`15m 11-20 13:30..11-23 10:45`, `15m 11-26 11:15..14:15`,
      `240m 11-13 12:00..11-26 12:00`) -> `S3_BREAKOUT_THRUST`, followed at the thrust tip by a
      reversal K-line (`15m 11-23 10:30..11:00`, `15m 11-26 14:00..14:15`, `240m 11-26 12:00..11-27 08:00`)
      -> `S4_DANGER_CLIMAX_REV` (two-way danger / no-new-entry trap).

Mathematical Formulations (pure continuous OHLC + numpy, zero calendar params, strictly causal,
exact affine mirror `P' = K - P` & scale `P' = alpha * P` invariant via origin shift `p0 = c[0]`):
  For exhausted-trend direction `d in {+1, -1}` (`d = +1`: prolonged uptrend entering top danger;
  `d = -1`: prolonged downtrend entering bottom danger):
    `xo = d * (o - p0)`, `xc = d * (c - p0)`, `efwd = h - p0` (`-(l - p0)` if `d == -1`),
    `eadv = l - p0` (`-(h - p0)` if `d == -1`), `atr = ATR_14`,
    `mP = d * SMA_P(c - p0)` for `P in {5, 10, 20, 35}`.
  1. Carrier & Ribbon Persistence (`j >= 38`):
     - `k_car_10_20[j]`: consecutive bars with `m10[j] > m20[j] + eps` and `m20[j] - m20[j-3] > eps`.
     - `k_rib_20_35[j]`: consecutive bars with `m20[j] > m35[j] + eps` and `m20[j] - m20[j-3] > eps`.
     - `s_relay[j]` (`j >= 42`): `k_rib_20_35[j] >= 6`, `m5[j] > m10[j] + eps`, `m5[j-1] <= m10[j-1] + eps`,
       `sum(m5[j-7:j] <= m10[j-7:j] + eps) >= 3`, `min(m10[j-7:j+1] - m20[j-7:j+1]) >= -0.25 * atr[j]`,
       `all(xc[j-7:j+1] > m35[j-7:j+1] - 0.10 * atr[j-7:j+1])`, and `xc[j] - xo[j] > eps`.
       `last_s_or_reset[j]` updates to `j` whenever `max(k_car_10_20[j], k_rib_20_35[j]) == 0` or `s_relay[j]`.
  2. Three Zero-Patch Competing Formulations (`V3_FORMULATIONS`):
     - `F1_RibbonNoS_BoxBreak_TipK`: `max(k_car_10_20, k_rib_20_35) >= 15`, `m20 >= m35 - 0.15 * atr`
       (at `t` or `t-1`), `wave_amp >= 6.0`, `leg1_amp >= 4.0`, and `t - last_s_or_reset[k_anc] >= 15`.
     - `F2_FastCarrier_BoxBreak_TipK`: pure fast-medium carrier `max(k_car_10_20[t], k_car_10_20[t-1]) >= 15`,
       `m20 >= m35 - 0.15 * atr` (at `t` or `t-1`), `wave_amp >= 6.0`, `leg1_amp >= 4.0` (no S-relay mask).
     - `F3_Uncond_BoxBreak_TipK_Ctrl`: `max(k_car, k_rib) >= 4`, `wave_amp >= 3.0`, unrestricted `leg1_amp`.
  3. Causal `S2_SHELF_COILING -> S3_BREAKOUT_THRUST -> S4_DANGER_CLIMAX_REV`:
     - Search shelf end `s_end in [t-1 .. max(35, t-8)]` and pivot anchor `k_anc in [max(w_start+2, s_end-22) .. s_end-3]`
       maximizing `efwd` (`shelf_fwd = efwd[k_anc]`):
       * Coil containment in `[k_anc+1 .. s_end]`: `max(efwd) <= shelf_fwd + 0.15 * atr[t]`,
         `coil_bounce = (shelf_fwd - min(eadv)) / atr[t] >= 1.20`.
       * Breakout thrust in `[s_end+1 .. t]`: `brk_atr = (thrust_peak - shelf_fwd) / atr[t] in [0.35, 4.50]`,
         `max((efwd - m10)/atr[t]) >= 1.00`, `max((efwd - m20)/atr[t]) >= 1.85`.
     - If no `S3` matches, classify `S2_SHELF_COILING` if an active `>=3`-bar shelf (`max(efwd) <= shelf_fwd + 0.25*atr`,
       `coil_bounce >= 1.00`) exists, else `S1_EXTENDED_WAVE`.
     - Inside `S3_BREAKOUT_THRUST`, trigger `S4_DANGER_CLIMAX_REV` on tip-locked (`max(efwd[t-1], efwd[t]) >= thrust_peak - 0.10*atr`)
       reversal K: `(A) 2Bar_EngulfOrSweep` OR `(B) Tip_WickAbsorb` OR `(C) Confirm_FollowThrough` (if `raw_trig[t-1]`).
       Distinct `onset` fires with `cooldown_bars = 6`; `danger_active` persists for `hold_bars = 10` bars unless
       price breaks out further (`efwd[u] > thrust_peak + 0.15 * atr[u]`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

VERSION = "3.0.0-tsoup-v3"

STATE_S0_NEUTRAL_HEALTHY = 0
STATE_S1_EXTENDED_WAVE = 1
STATE_S2_SHELF_COILING = 2
STATE_S3_BREAKOUT_THRUST = 3
STATE_S4_DANGER_CLIMAX_REV = 4

V3_STATES: Tuple[str, ...] = (
    "S0_NEUTRAL_HEALTHY",
    "S1_EXTENDED_WAVE",
    "S2_SHELF_COILING",
    "S3_BREAKOUT_THRUST",
    "S4_DANGER_CLIMAX_REV",
)

V3_FORMULATIONS: Tuple[str, ...] = (
    "F1_RibbonNoS_BoxBreak_TipK",
    "F2_FastCarrier_BoxBreak_TipK",
    "F3_Uncond_BoxBreak_TipK_Ctrl",
)

DANGER_ZONE_CLASSES: Tuple[str, ...] = (
    "DZ_LateChase",
    "DZ_CounterKnife",
    "DZ_Both",
    "S2_BoxCoil_With",
    "S3_Breakout_With",
    "Neutral",
)

_EPS = 1e-11


def _compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p:
        out[p - 1 :] = sliding_window_view(arr.astype(np.float64), p).mean(axis=1)
    return out


def _compute_atr14(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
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
    return _compute_sma(tr, 14)


def _compute_carrier_and_s_arrays(
    xo: np.ndarray,
    xc: np.ndarray,
    m5: np.ndarray,
    m10: np.ndarray,
    m20: np.ndarray,
    m35: np.ndarray,
    atr: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute causal `k_car_10_20`, `k_rib_20_35`, `s_relay`, and `last_s_or_reset`."""
    n = len(xc)
    k_car = np.zeros(n, dtype=np.int32)
    k_rib = np.zeros(n, dtype=np.int32)
    s_relay = np.zeros(n, dtype=bool)
    last_s_or_reset = np.full(n, -1000, dtype=np.int32)

    for j in range(38, n):
        if (
            np.isfinite(m10[j])
            and np.isfinite(m20[j])
            and np.isfinite(m20[j - 3])
            and (m10[j] > m20[j] + _EPS)
            and (m20[j] - m20[j - 3] > _EPS)
        ):
            k_car[j] = k_car[j - 1] + 1
        if (
            np.isfinite(m20[j])
            and np.isfinite(m35[j])
            and np.isfinite(m20[j - 3])
            and (m20[j] > m35[j] + _EPS)
            and (m20[j] - m20[j - 3] > _EPS)
        ):
            k_rib[j] = k_rib[j - 1] + 1

    cur_last = -1000
    for j in range(42, n):
        at = float(atr[j])
        if max(int(k_car[j]), int(k_rib[j])) == 0:
            cur_last = j
        elif np.isfinite(at) and at > 0.0 and k_rib[j] >= 6:
            if (m5[j] > m10[j] + _EPS) and (m5[j - 1] <= m10[j - 1] + _EPS):
                if (
                    int(np.sum(m5[j - 7 : j] <= m10[j - 7 : j] + _EPS)) >= 3
                    and float(np.min(m10[j - 7 : j + 1] - m20[j - 7 : j + 1])) >= -0.25 * at
                    and bool(np.all(xc[j - 7 : j + 1] > m35[j - 7 : j + 1] - 0.10 * atr[j - 7 : j + 1]))
                    and (xc[j] - xo[j] > _EPS)
                ):
                    s_relay[j] = True
                    cur_last = j
        last_s_or_reset[j] = cur_last

    return k_car, k_rib, s_relay, last_s_or_reset


def precompute_turtle_soup_v3(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    max_thrust_bars: int = 8,
    hold_bars: int = 10,
    cooldown_bars: int = 6,
) -> Dict[str, Any]:
    """Precompute causal, affine-mirror & scale-invariant 5-state Turtle Soup v3 masks and events."""
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    def _empty_mode() -> Dict[str, Any]:
        return {
            "state_up": np.zeros(n, dtype=np.int8),
            "state_down": np.zeros(n, dtype=np.int8),
            "raw_trig_up": np.zeros(n, dtype=bool),
            "raw_trig_down": np.zeros(n, dtype=bool),
            "onset_up": np.zeros(n, dtype=bool),
            "onset_down": np.zeros(n, dtype=bool),
            "s2_onset_up": np.zeros(n, dtype=bool),
            "s2_onset_down": np.zeros(n, dtype=bool),
            "danger_active_up": np.zeros(n, dtype=bool),
            "danger_active_down": np.zeros(n, dtype=bool),
            "events": [],
        }

    modes: Dict[str, Dict[str, Any]] = {m: _empty_mode() for m in V3_FORMULATIONS}
    if n <= 50:
        return {"n": int(n), "modes": modes}

    p0 = float(c_arr[0])
    o0 = o_arr - p0
    h0 = h_arr - p0
    l0 = l_arr - p0
    c0 = c_arr - p0

    atr = _compute_atr14(h0, l0, c0)
    sma5 = _compute_sma(c0, 5)
    sma10 = _compute_sma(c0, 10)
    sma20 = _compute_sma(c0, 20)
    sma35 = _compute_sma(c0, 35)

    for d_trend in (1, -1):
        d_f = float(d_trend)
        dir_tag = "up" if d_trend == 1 else "down"
        xo = d_f * o0
        xc = d_f * c0
        efwd = h0 if d_trend == 1 else -l0
        eadv = l0 if d_trend == 1 else -h0
        m5 = d_f * sma5
        m10 = d_f * sma10
        m20 = d_f * sma20
        m35 = d_f * sma35

        k_car, k_rib, _, last_s_or_reset = _compute_carrier_and_s_arrays(
            xo, xc, m5, m10, m20, m35, atr
        )

        for mode in V3_FORMULATIONS:
            md = modes[mode]
            st_arr: np.ndarray = md[f"state_{dir_tag}"]
            raw_arr: np.ndarray = md[f"raw_trig_{dir_tag}"]
            onset_arr: np.ndarray = md[f"onset_{dir_tag}"]
            s2_onset_arr: np.ndarray = md[f"s2_onset_{dir_tag}"]
            act_arr: np.ndarray = md[f"danger_active_{dir_tag}"]

            last_fire = -1000
            last_s2_fire = -1000
            act_until = -1
            act_peak = -1e18

            for t in range(45, n):
                at = float(atr[t])
                if not np.isfinite(at) or at <= 0.0:
                    continue

                if t <= act_until:
                    if float(efwd[t]) <= act_peak + 0.15 * at:
                        act_arr[t] = True
                    else:
                        act_until = -1

                kc_now = max(int(k_car[t]), int(k_car[t - 1]))
                kr_now = max(int(k_car[t]), int(k_car[t - 1]), int(k_rib[t]), int(k_rib[t - 1]))
                m20_35_ok = (m20[t] >= m35[t] - 0.15 * at) or (m20[t - 1] >= m35[t - 1] - 0.15 * at)

                span_len = kr_now if mode != "F2_FastCarrier_BoxBreak_TipK" else kc_now
                w_start = max(0, t - max(span_len, 25) - 3)
                cur_fmax_idx = w_start + int(np.argmax(efwd[w_start : t + 1]))
                orig_adv = float(np.min(eadv[w_start : max(w_start + 1, cur_fmax_idx + 1)]))
                wave_amp = (float(efwd[cur_fmax_idx]) - orig_adv) / at

                if mode == "F1_RibbonNoS_BoxBreak_TipK":
                    ext_ok = (kr_now >= 15) and m20_35_ok and (wave_amp >= 6.0)
                elif mode == "F2_FastCarrier_BoxBreak_TipK":
                    ext_ok = (kc_now >= 15) and m20_35_ok and (wave_amp >= 6.0)
                else:  # F3_Uncond_BoxBreak_TipK_Ctrl
                    ext_ok = (kr_now >= 4) and (wave_amp >= 3.0)

                if not ext_ok:
                    st_arr[t] = STATE_S0_NEUTRAL_HEALTHY
                    continue

                best_s3 = None
                s_lo_loop = max(35, t - int(max_thrust_bars) - 1)
                for s_end in range(t - 1, s_lo_loop - 1, -1):
                    k_lo = max(w_start + 2, s_end - 22)
                    k_hi = s_end - 3
                    if k_hi < k_lo:
                        continue
                    k_anc = k_lo + int(np.argmax(efwd[k_lo : k_hi + 1]))
                    if mode == "F1_RibbonNoS_BoxBreak_TipK":
                        if (k_anc - int(last_s_or_reset[k_anc]) < 12) and (t - int(last_s_or_reset[k_anc]) < 18):
                            continue

                    shelf_fwd = float(efwd[k_anc])
                    if float(np.max(efwd[k_anc + 1 : s_end + 1])) > shelf_fwd + 0.15 * at:
                        continue
                    coil_bounce = (shelf_fwd - float(np.min(eadv[k_anc + 1 : s_end + 1]))) / at
                    if coil_bounce < 1.20:
                        continue

                    pre_orig = float(np.min(eadv[w_start : k_anc + 1]))
                    leg1_amp = (shelf_fwd - pre_orig) / at
                    if mode != "F3_Uncond_BoxBreak_TipK_Ctrl" and leg1_amp < 4.0:
                        continue

                    thrust_slice = efwd[s_end + 1 : t + 1]
                    thrust_peak = float(np.max(thrust_slice))
                    brk_atr = (thrust_peak - shelf_fwd) / at
                    st_m10 = float(np.max((thrust_slice - m10[s_end + 1 : t + 1]) / at))
                    st_m20 = float(np.max((thrust_slice - m20[s_end + 1 : t + 1]) / at))
                    if 0.35 <= brk_atr <= 4.50 and st_m10 >= 1.00 and st_m20 >= 1.85:
                        best_s3 = (k_anc, s_end, shelf_fwd, thrust_peak, brk_atr, leg1_amp, pre_orig)
                        break

                if best_s3 is None:
                    is_coil = False
                    k_lo = max(w_start + 2, t - 22)
                    if t - 3 >= k_lo:
                        k_anc = k_lo + int(np.argmax(efwd[k_lo : t - 2]))
                        shelf_fwd = float(efwd[k_anc])
                        if float(np.max(efwd[k_anc + 1 : t + 1])) <= shelf_fwd + 0.25 * at:
                            if (shelf_fwd - float(np.min(eadv[k_anc + 1 : t + 1]))) / at >= 1.00:
                                is_coil = True
                    if is_coil:
                        st_arr[t] = STATE_S2_SHELF_COILING
                        if st_arr[t - 1] != STATE_S2_SHELF_COILING and (t - last_s2_fire >= cooldown_bars):
                            s2_onset_arr[t] = True
                            last_s2_fire = t
                    else:
                        st_arr[t] = STATE_S1_EXTENDED_WAVE
                    continue

                k_anc, s_end, shelf_fwd, thrust_peak, brk_atr, leg1_amp, pre_orig = best_s3
                pair_peak = max(float(efwd[t - 1]), float(efwd[t]))
                at_tip = pair_peak >= thrust_peak - 0.10 * at

                rng_t = max(float(efwd[t] - eadv[t]), 1e-12)
                rng_p = max(float(efwd[t - 1] - eadv[t - 1]), 1e-12)
                box_hi = max(float(efwd[t - 1]), float(efwd[t]))
                box_lo = min(float(eadv[t - 1]), float(eadv[t]))
                box_rng = max(box_hi - box_lo, 1e-12)
                prev_fwd_body = float(xc[t - 1] - xo[t - 1])
                cur_rev_body = float(xo[t] - xc[t])
                p_rev_box = (box_hi - float(xc[t])) / box_rng
                p_rev_bar = (float(efwd[t]) - float(xc[t])) / rng_t
                fwd_wick = float(efwd[t]) - max(float(xo[t]), float(xc[t]))
                absorb_ratio = (max(cur_rev_body, 0.0) + fwd_wick) / rng_t

                is_2bar = (
                    at_tip
                    and (box_rng / at >= 0.80)
                    and (prev_fwd_body / rng_p >= 0.30)
                    and (cur_rev_body / rng_t >= 0.35)
                    and (p_rev_box >= 0.65)
                    and (
                        (xc[t] < xo[t - 1] - _EPS)
                        or (
                            efwd[t] > efwd[t - 1] + _EPS
                            and (xc[t - 1] - xc[t]) / max(prev_fwd_body, 1e-12) >= 0.75
                        )
                    )
                )
                is_wick_absorb = (
                    (float(efwd[t]) >= thrust_peak - _EPS)
                    and (rng_t / at >= 0.80)
                    and (fwd_wick / rng_t >= 0.45)
                    and (p_rev_bar >= 0.45)
                    and (
                        (cur_rev_body > _EPS and absorb_ratio >= 0.78)
                        or ((float(efwd[t]) - float(xc[t])) / max(float(efwd[t]) - shelf_fwd, 1e-12) >= 0.80)
                    )
                )
                is_confirm = (
                    bool(raw_arr[t - 1])
                    and (cur_rev_body / rng_t >= 0.50)
                    and (float(xc[t]) < float(xc[t - 1]) - _EPS)
                )

                if is_2bar or is_wick_absorb or is_confirm:
                    st_arr[t] = STATE_S4_DANGER_CLIMAX_REV
                    raw_arr[t] = True
                    kind = "2Bar" if is_2bar else ("WickAbsorb" if is_wick_absorb else "Confirm")
                    if t - last_fire >= cooldown_bars:
                        onset_arr[t] = True
                        last_fire = t
                        act_until = t + int(hold_bars)
                        act_peak = float(thrust_peak)
                        act_arr[t] = True
                        wave_span = max(float(thrust_peak) - float(pre_orig), at)
                        md["events"].append(
                            {
                                "j": int(t),
                                "d_trend": int(d_trend),
                                "rev_side": int(-d_trend),
                                "kind": kind,
                                "anchor_idx": int(k_anc),
                                "s_end_idx": int(s_end),
                                "brk_atr": round(float(brk_atr), 4),
                                "leg1_atr": round(float(leg1_amp), 4),
                                "kr": int(kr_now if mode != "F2_FastCarrier_BoxBreak_TipK" else kc_now),
                                "shelf_fwd_0": round(float(d_f * shelf_fwd), 6),
                                "thrust_peak_0": round(float(d_f * thrust_peak), 6),
                                "prior_wave_span": float(wave_span),
                                "atr_t": float(at),
                            }
                        )
                else:
                    st_arr[t] = STATE_S3_BREAKOUT_THRUST

    for mode in V3_FORMULATIONS:
        modes[mode]["events"].sort(key=lambda e: (e["j"], -e["d_trend"]))
    return {"n": int(n), "modes": modes}


def classify_ts_v3_for_entry(
    ts_v3_ctx: Dict[str, Any],
    mode: str,
    j: int,
    entry_side: int,
) -> str:
    """Classify Turtle Soup v3 danger state relative to a candidate `entry_side in (+1, -1)` at bar `j`."""
    n = int(ts_v3_ctx["n"])
    if entry_side not in (1, -1) or not (0 <= j < n) or mode not in ts_v3_ctx["modes"]:
        return "Neutral"
    md = ts_v3_ctx["modes"][mode]
    with_key = "up" if entry_side == 1 else "down"
    opp_key = "down" if entry_side == 1 else "up"
    late_chase = bool(md[f"danger_active_{with_key}"][j])
    counter_knife = bool(md[f"danger_active_{opp_key}"][j])
    if late_chase and counter_knife:
        return "DZ_Both"
    if late_chase:
        return "DZ_LateChase"
    if counter_knife:
        return "DZ_CounterKnife"
    st_with = int(md[f"state_{with_key}"][j])
    if st_with == STATE_S2_SHELF_COILING:
        return "S2_BoxCoil_With"
    if st_with == STATE_S3_BREAKOUT_THRUST:
        return "S3_Breakout_With"
    return "Neutral"


__all__ = [
    "DANGER_ZONE_CLASSES",
    "STATE_S0_NEUTRAL_HEALTHY",
    "STATE_S1_EXTENDED_WAVE",
    "STATE_S2_SHELF_COILING",
    "STATE_S3_BREAKOUT_THRUST",
    "STATE_S4_DANGER_CLIMAX_REV",
    "V3_FORMULATIONS",
    "V3_STATES",
    "VERSION",
    "classify_ts_v3_for_entry",
    "precompute_turtle_soup_v3",
]
