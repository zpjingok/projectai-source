"""Turtle Soup v4: Single-Spoon Asymmetric MTF Corridor & MA20 Non-Suppression FSM (`D-72 / D-75 / D-77 / D-78`).

Research origin:
  ZPJ's 2026-11-27 SSE.000852 (`1d`, `120m/s120m`, `60m/s60m`, `30m`, `15m`, `5m`) multi-scale synthesis:
    1. True S-Launch -> Parallel Orbit (`1d 2026-11-02..11-17`, `30m 2026-11-13..11-19`):
       Gentle time-proportional pullback where `MA20` maintains directional slope (`d*v20 > 0`) and
       `MA20-MA35` corridor stays wide (`>= 1.2 ATR`), smoothly evolving into parallel orbit where
       both Same-TF and Sub-TF continuation (`SC_evo2`, `trend_k`, `consec_k`) remain valid (`L1 / L2`).
    2. Scale-Invariant Single Fast-Spoon (`120m/s120m 2026-11-16..11-25`, `60m/s60m 2026-11-18..11-26`):
       Requiring "dual spoon" overfits `60m` because `120m MA5` == `60m MA10` == `30m MA20`. After a mature
       stretched run, a SINGLE `MA5` fast spoon (`SPOON(5,10)` + `5-10` collapse + rapid V-bounce from anchor
       `P_anc`) leaves `< 1.5 ATR_TF` of room to `P_anc` on the same timeframe (`L3_POST_SPOON_CORRIDOR`:
       Same-TF entries banned, `4x..24x` Sub-TF entries allowed while safely before `P_anc`), and once price
       reaches/sweeps `P_anc` (`L4_ANCHOR_SWEEP_DANGER`), BOTH Same-TF and Sub-TF continuation entries are
       locked out (`60m 11-25 14:00..11-26 13:00` 4-bar `trend_k` trap & `5m/15m 11-26` bottom chases).
    3. Same-TF `MA20` Non-Suppression Hollow Plunge (`30m 2026-11-23 10:00..11-25 14:30`):
       After mature stretch + violent V-snapback piercing `MA20`, price plunges back toward `P_anc` while
       `MA20` fails to turn & suppress (`d*v20 <= 0.04` or `MA20-MA35` collapses/inverts), marking a hollow
       fake-S continuation trap (`F2_MA20_NoSuppress_Hollow`).

Hard compliance:
  - Pure continuous OHLC + numpy (`D-75`, zero calendar/date/time-gap filters).
  - Strictly causal (`bars <= t` only), exact affine mirror (`P' = K - P`) and positive scale (`P' = alpha * P`)
    invariant via origin shift `p0 = c[0]` and `ATR_14` normalization.
  - Zero `entries/` or `exits/` execution imports (`D-78` pure `regimes/` state machine).
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

VERSION = "4.0.0-tsoup-v4-spoon-corridor"

STATE_L0_NEUTRAL = 0
STATE_L1_HEALTHY_S_PB = 1
STATE_L2_STEADY_ORBIT = 2
STATE_L3_POST_SPOON_CORRIDOR = 3
STATE_L4_ANCHOR_SWEEP_DANGER = 4

V4_STATES: Tuple[str, ...] = (
    "L0_NEUTRAL",
    "L1_HEALTHY_S_PB",
    "L2_STEADY_ORBIT",
    "L3_POST_SPOON_CORRIDOR",
    "L4_ANCHOR_SWEEP_DANGER",
)

V4_FORMULATIONS: Tuple[str, ...] = (
    "F1_SingleSpoon_Corridor",
    "F2_MA20_NoSuppress_Hollow",
    "F3_Combo_SpoonOrHollow",
)

SAME_TF_ENTRY_CLASSES: Tuple[str, ...] = (
    "L4_SweepDanger_SameBan",
    "L3_SpoonHollow_SameBan",
    "L2_SteadyOrbit_Allow",
    "L1_HealthyPB_Allow",
    "Counter_Into_L4_Ban",
    "Neutral_Allow",
)

MTF_ENTRY_CLASSES: Tuple[str, ...] = (
    "HTF_L4_SweepAllBan",
    "HTF_L3_ChildCorridor_Allow",
    "HTF_L2_Orbit_Allow",
    "HTF_Counter_Into_L4_Ban",
    "HTF_Neutral_Allow",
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


def _compute_persistence(
    m10: np.ndarray,
    m20: np.ndarray,
    m35: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Strictly causal carrier (`10>20 & v20_3>0`) and ribbon (`20>35 & v20_3>0`) bar counters."""
    n = len(m10)
    k_car = np.zeros(n, dtype=np.int32)
    k_rib = np.zeros(n, dtype=np.int32)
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
    return k_car, k_rib


def _base_healthy_state(
    xc_t: float,
    m5_t: float,
    m10_t: float,
    m20_t: float,
    m35_t: float,
    v20_t: float,
    at: float,
) -> int:
    """Classify non-danger baseline bar into `L2_STEADY_ORBIT`, `L1_HEALTHY_S_PB`, or `L0_NEUTRAL`."""
    g20_35 = (m20_t - m35_t) / at
    if (m10_t > m20_t + _EPS) and (g20_35 > 0.10) and (v20_t > 0.02):
        return STATE_L2_STEADY_ORBIT
    if (g20_35 >= 0.45) and (v20_t >= -0.04) and (xc_t <= m5_t + 0.15 * at) and (xc_t >= m35_t - 0.50 * at):
        return STATE_L1_HEALTHY_S_PB
    return STATE_L0_NEUTRAL


def _run_f1_single_spoon_dir(
    xc: np.ndarray,
    efwd: np.ndarray,
    eadv: np.ndarray,
    m5: np.ndarray,
    m10: np.ndarray,
    m20: np.ndarray,
    m35: np.ndarray,
    v5: np.ndarray,
    v20: np.ndarray,
    g5_10: np.ndarray,
    g20_35: np.ndarray,
    e35: np.ndarray,
    k_persist: np.ndarray,
    atr: np.ndarray,
) -> Dict[str, Any]:
    """Option A (`F1_SingleSpoon_Corridor`): Mature stretched run -> single `MA5` fast spoon ->
    `L3` pre-anchor corridor (Same-TF ban, Sub-TF allow) -> `L4` anchor-sweep danger (All-TF ban)."""
    n = len(xc)
    states = np.zeros(n, dtype=np.int8)
    anchor_arr = np.full(n, np.nan, dtype=np.float64)
    dist_anc_atr = np.full(n, np.nan, dtype=np.float64)
    l3_onset = np.zeros(n, dtype=bool)
    l4_onset = np.zeros(n, dtype=bool)

    active = False
    t_arm = -1000
    k_anc = -1000
    p_anc = np.nan
    p_reb = np.nan
    had_l4 = False

    for t in range(40, n):
        at = float(atr[t])
        if not (np.isfinite(at) and at > 0.0 and np.isfinite(m35[t])):
            continue

        # 1. Update existing single-spoon memory if active
        if active:
            age = t - t_arm
            if eadv[t] < p_reb:
                p_reb = float(eadv[t])

            # Full macro trend flip clears memory -> L0
            full_flip = (m10[t] < m20[t] - 0.15 * at) and (m20[t] < m35[t] - 0.15 * at) and (v20[t] < -0.05)
            # Decisive clean carrier breakout far beyond anchor escapes back to L2
            clean_escape = (
                (efwd[t] > p_anc + 1.80 * at)
                and (xc[t] > p_anc + 1.20 * at)
                and (m5[t] > m10[t] + _EPS)
                and (m10[t] > m20[t] + _EPS)
                and (v20[t] > 0.12)
            )
            if age > 20 or full_flip or clean_escape:
                active = False
                had_l4 = False

        # 2. Check for new mature single-spoon arming:
        # Must have mature trend (`max_kp >= 11, max_e35 >= 4.0`) AND genuine pre-anchor acceleration stretch
        # right into `cand_k` (`g5_10 >= 0.95 & v5 >= 0.45` within `[cand_k-4 .. cand_k]`)
        if not active:
            w0 = max(38, t - 16)
            max_kp = int(np.max(k_persist[w0 : t + 1]))
            max_e35 = float(np.nanmax(e35[w0 : t + 1]))

            if (max_kp >= 11) and (max_e35 >= 4.00):
                anc_lo = max(w0, t - 14)
                seg_fwd = efwd[anc_lo:t]
                if len(seg_fwd) >= 1:
                    rel_idx = int(np.argmax(seg_fwd))
                    cand_k = anc_lo + rel_idx
                    cand_anc = float(efwd[cand_k])
                    pre_lo = max(38, cand_k - 4)
                    anc_g510 = float(np.nanmax(g5_10[pre_lo : cand_k + 1]))
                    anc_v5 = float(np.nanmax(v5[pre_lo : cand_k + 1]))
                    seg_adv = eadv[cand_k : t + 1]
                    rel_min = int(np.argmin(seg_adv))
                    t_reb = cand_k + rel_min
                    cand_reb = float(eadv[t_reb])
                    reb_amp = (cand_anc - cand_reb) / at
                    reb_bars = max(1, t_reb - cand_k)
                    reb_vel = reb_amp / float(reb_bars)

                    spoon_decel = (
                        (anc_g510 >= 0.95)
                        and (anc_v5 >= 0.45)
                        and (v5[t] <= 0.10)
                        and np.isfinite(g5_10[t - 1])
                        and (g5_10[t] < g5_10[t - 1] - _EPS)
                        and (g5_10[t] <= 0.65 * anc_g510)
                        and (xc[t] < m5[t] - 0.05 * at)
                    )
                    if (reb_amp >= 2.20) and (reb_vel >= 0.50) and spoon_decel:
                        active = True
                        t_arm = t
                        k_anc = cand_k
                        p_anc = cand_anc
                        p_reb = cand_reb
                        had_l4 = False
                        l3_onset[t] = True

        # 3. Emit causal state at bar t
        if active:
            anchor_arr[t] = p_anc
            rem_c = (p_anc - xc[t]) / at
            rem_e = (p_anc - efwd[t]) / at
            dist_anc_atr[t] = rem_c
            if (rem_e <= 0.35) or (rem_c <= 0.50):
                states[t] = STATE_L4_ANCHOR_SWEEP_DANGER
                if not had_l4:
                    l4_onset[t] = True
                    had_l4 = True
            else:
                states[t] = STATE_L3_POST_SPOON_CORRIDOR
        else:
            states[t] = _base_healthy_state(
                float(xc[t]), float(m5[t]), float(m10[t]), float(m20[t]), float(m35[t]), float(v20[t]), at
            )

    return {
        "state": states,
        "anchor": anchor_arr,
        "dist_anc_atr": dist_anc_atr,
        "l3_onset": l3_onset,
        "l4_onset": l4_onset,
    }


def _run_f2_ma20_hollow_dir(
    xc: np.ndarray,
    efwd: np.ndarray,
    eadv: np.ndarray,
    m5: np.ndarray,
    m10: np.ndarray,
    m20: np.ndarray,
    m35: np.ndarray,
    v5: np.ndarray,
    v20: np.ndarray,
    g5_10_ref: np.ndarray,
    g10_20: np.ndarray,
    g20_35: np.ndarray,
    e35: np.ndarray,
    k_persist: np.ndarray,
    atr: np.ndarray,
) -> Dict[str, Any]:
    """Option B (`F2_MA20_NoSuppress_Hollow`): Mature stretched run -> violent V-snapback piercing `MA20` ->
    price plunges back toward `P_anc` while `MA20` fails to turn & suppress (`v20 <= 0.04` or `20-35` collapses)."""
    n = len(xc)
    states = np.zeros(n, dtype=np.int8)
    anchor_arr = np.full(n, np.nan, dtype=np.float64)
    dist_anc_atr = np.full(n, np.nan, dtype=np.float64)
    l3_onset = np.zeros(n, dtype=bool)
    l4_onset = np.zeros(n, dtype=bool)

    snap_armed = False
    k_anc = -1000
    p_anc = np.nan
    p_reb = np.nan
    prev_hollow = False
    had_l4 = False

    for t in range(42, n):
        at = float(atr[t])
        if not (np.isfinite(at) and at > 0.0 and np.isfinite(m35[t])):
            continue

        # 1. Expire or invalidate stale V-snapback memory
        if snap_armed:
            if eadv[t] < p_reb:
                p_reb = float(eadv[t])
            full_flip = (m10[t] < m20[t] - 0.20 * at) and (m20[t] < m35[t] - 0.25 * at) and (v20[t] < -0.08)
            clean_escape = (
                (efwd[t] > p_anc + 1.80 * at)
                and (xc[t] > p_anc + 1.20 * at)
                and (v20[t] > 0.12)
                and (g20_35[t] > 0.40)
            )
            if (t - k_anc > 32) or full_flip or clean_escape:
                snap_armed = False
                prev_hollow = False
                had_l4 = False

        # 2. Detect mature run + V-snapback piercing MA20
        if not snap_armed:
            w0 = max(38, t - 26)
            max_kp = int(np.max(k_persist[w0 : t + 1]))
            max_e35 = float(np.nanmax(e35[w0 : t + 1]))
            if (max_kp >= 11) and (max_e35 >= 4.00):
                anc_lo = max(w0, t - 20)
                seg_fwd = efwd[anc_lo:t]
                if len(seg_fwd) >= 2:
                    cand_k = anc_lo + int(np.argmax(seg_fwd))
                    cand_anc = float(efwd[cand_k])
                    if t > cand_k:
                        seg_adv = eadv[cand_k : t + 1]
                        t_reb = cand_k + int(np.argmin(seg_adv))
                        cand_reb = float(eadv[t_reb])
                        reb_amp = (cand_anc - cand_reb) / at
                        reb_vel = reb_amp / float(max(1, t_reb - cand_k))
                        pierced_m20 = bool(
                            np.any(xc[cand_k : t + 1] <= m20[cand_k : t + 1] + 0.05 * atr[cand_k : t + 1])
                            or np.any(g10_20[cand_k : t + 1] <= 0.05)
                        )
                        if (reb_amp >= 2.50) and (reb_vel >= 0.50) and pierced_m20:
                            snap_armed = True
                            k_anc = cand_k
                            p_anc = cand_anc
                            p_reb = cand_reb
                            prev_hollow = False
                            had_l4 = False

        # 3. Evaluate hollow plunge (price resuming toward P_anc while MA20/medium carrier fails to suppress)
        if snap_armed:
            span = max(p_anc - p_reb, at)
            retrace_back = (xc[t] - p_reb) / span
            resuming_with_trend = (retrace_back >= 0.35) and ((xc[t] >= m5[t] - 0.15 * at) or (v5[t] > 0.0))
            ma20_nosuppress = (v20[t] <= 0.04) or (g20_35[t] <= 0.30) or (g10_20[t] <= 0.05)
            if resuming_with_trend and ma20_nosuppress:
                anchor_arr[t] = p_anc
                rem_c = (p_anc - xc[t]) / at
                rem_e = (p_anc - efwd[t]) / at
                dist_anc_atr[t] = rem_c
                if not prev_hollow:
                    l3_onset[t] = True
                    prev_hollow = True
                if (rem_e <= 0.35) or (rem_c <= 0.50):
                    states[t] = STATE_L4_ANCHOR_SWEEP_DANGER
                    if not had_l4:
                        l4_onset[t] = True
                        had_l4 = True
                else:
                    states[t] = STATE_L3_POST_SPOON_CORRIDOR
                continue
            elif had_l4 and ((p_anc - efwd[t]) / at <= 0.35 or (p_anc - xc[t]) / at <= 0.65) and (v20[t] <= 0.18):
                # Hold L4 briefly across multi-bar bottom sweep (`11-26 09:30..14:30`)
                anchor_arr[t] = p_anc
                dist_anc_atr[t] = (p_anc - xc[t]) / at
                states[t] = STATE_L4_ANCHOR_SWEEP_DANGER
                continue

        states[t] = _base_healthy_state(
            float(xc[t]), float(m5[t]), float(m10[t]), float(m20[t]), float(m35[t]), float(v20[t]), at
        )

    return {
        "state": states,
        "anchor": anchor_arr,
        "dist_anc_atr": dist_anc_atr,
        "l3_onset": l3_onset,
        "l4_onset": l4_onset,
    }


def precompute_turtle_soup_v4(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
) -> Dict[str, Any]:
    """Precompute strictly causal `v4` (`F1`, `F2`, `F3`) arrays for both trend polarities (`up` & `down`)."""
    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    n = len(c)
    if n == 0:
        return {"n": 0, "modes": {}}

    p0 = float(c[0])
    h0 = h - p0
    l0 = l - p0
    c0 = c - p0

    atr = _compute_atr14(h0, l0, c0)
    sma5 = _compute_sma(c0, 5)
    sma10 = _compute_sma(c0, 10)
    sma20 = _compute_sma(c0, 20)
    sma35 = _compute_sma(c0, 35)

    by_dir: Dict[str, Dict[str, Dict[str, Any]]] = {"F1": {}, "F2": {}, "F3": {}}
    for d_trend, d_tag in ((1, "up"), (-1, "down")):
        xc = d_trend * c0
        efwd = h0 if d_trend == 1 else -l0
        eadv = l0 if d_trend == 1 else -h0
        m5 = d_trend * sma5
        m10 = d_trend * sma10
        m20 = d_trend * sma20
        m35 = d_trend * sma35

        with np.errstate(divide="ignore", invalid="ignore"):
            v5 = np.diff(m5, prepend=np.nan) / atr
            v20 = np.diff(m20, prepend=np.nan) / atr
            g5_10 = (m5 - m10) / atr
            g10_20 = (m10 - m20) / atr
            g20_35 = (m20 - m35) / atr
            e35 = (efwd - m35) / atr

        k_car, k_rib = _compute_persistence(m10, m20, m35)
        k_persist = np.maximum(k_car, k_rib)

        r_f1 = _run_f1_single_spoon_dir(
            xc, efwd, eadv, m5, m10, m20, m35, v5, v20, g5_10, g20_35, e35, k_persist, atr
        )
        r_f2 = _run_f2_ma20_hollow_dir(
            xc, efwd, eadv, m5, m10, m20, m35, v5, v20, g5_10, g10_20, g20_35, e35, k_persist, atr
        )

        st_f3 = np.maximum(r_f1["state"], r_f2["state"]).astype(np.int8)
        anc_f3 = np.where(r_f1["state"] >= r_f2["state"], r_f1["anchor"], r_f2["anchor"])
        dist_f3 = np.where(r_f1["state"] >= r_f2["state"], r_f1["dist_anc_atr"], r_f2["dist_anc_atr"])
        l3_f3 = np.zeros(n, dtype=bool)
        l4_f3 = np.zeros(n, dtype=bool)
        if n > 1:
            l3_f3[1:] = (st_f3[1:] == STATE_L3_POST_SPOON_CORRIDOR) & (st_f3[:-1] < STATE_L3_POST_SPOON_CORRIDOR)
            l4_f3[1:] = (st_f3[1:] == STATE_L4_ANCHOR_SWEEP_DANGER) & (st_f3[:-1] < STATE_L4_ANCHOR_SWEEP_DANGER)

        by_dir["F1"][d_tag] = r_f1
        by_dir["F2"][d_tag] = r_f2
        by_dir["F3"][d_tag] = {
            "state": st_f3,
            "anchor": anc_f3,
            "dist_anc_atr": dist_f3,
            "l3_onset": l3_f3,
            "l4_onset": l4_f3,
        }

    modes: Dict[str, Dict[str, Any]] = {}
    for code, fname in (
        ("F1", "F1_SingleSpoon_Corridor"),
        ("F2", "F2_MA20_NoSuppress_Hollow"),
        ("F3", "F3_Combo_SpoonOrHollow"),
    ):
        modes[fname] = {
            "state_up": by_dir[code]["up"]["state"],
            "state_down": by_dir[code]["down"]["state"],
            "anchor_up": by_dir[code]["up"]["anchor"],
            "anchor_down": by_dir[code]["down"]["anchor"],
            "dist_anc_up": by_dir[code]["up"]["dist_anc_atr"],
            "dist_anc_down": by_dir[code]["down"]["dist_anc_atr"],
            "l3_onset_up": by_dir[code]["up"]["l3_onset"],
            "l3_onset_down": by_dir[code]["down"]["l3_onset"],
            "l4_onset_up": by_dir[code]["up"]["l4_onset"],
            "l4_onset_down": by_dir[code]["down"]["l4_onset"],
        }

    return {"n": n, "atr14": atr, "modes": modes}


def classify_ts_v4_same_tf(
    ctx: Dict[str, Any],
    mode: str,
    j: int,
    entry_side: int,
) -> str:
    """Classify a same-timeframe candidate entry (`entry_side in {+1, -1}`) at bar `j`.

    Same-TF Rule:
      - `L4` along `entry_side`: `L4_SweepDanger_SameBan` (ban same-TF continuation at anchor sweep).
      - `L3` along `entry_side`: `L3_SpoonHollow_SameBan` (ban same-TF continuation after single spoon / MA20 hollow).
      - Opposite `L4` active (`-entry_side` in `L4`): `Counter_Into_L4_Ban` (optional counter-knife diagnostic).
      - `L2` along `entry_side`: `L2_SteadyOrbit_Allow`.
      - `L1` along `entry_side`: `L1_HealthyPB_Allow`.
      - Otherwise: `Neutral_Allow`.
    """
    m = ctx.get("modes", {}).get(mode)
    if m is None or j < 0 or j >= int(ctx.get("n", 0)):
        return "Neutral_Allow"

    same_key = "state_up" if entry_side == 1 else "state_down"
    opp_key = "state_down" if entry_side == 1 else "state_up"
    st_same = int(m[same_key][j])
    st_opp = int(m[opp_key][j])

    if st_same == STATE_L4_ANCHOR_SWEEP_DANGER:
        return "L4_SweepDanger_SameBan"
    if st_same == STATE_L3_POST_SPOON_CORRIDOR:
        return "L3_SpoonHollow_SameBan"
    if st_opp == STATE_L4_ANCHOR_SWEEP_DANGER:
        return "Counter_Into_L4_Ban"
    if st_same == STATE_L2_STEADY_ORBIT:
        return "L2_SteadyOrbit_Allow"
    if st_same == STATE_L1_HEALTHY_S_PB:
        return "L1_HealthyPB_Allow"
    return "Neutral_Allow"


def classify_ts_v4_from_htf(
    htf_ctx: Dict[str, Any],
    mode: str,
    j_htf: int,
    child_side: int,
) -> str:
    """Classify a sub-timeframe (`4x..24x` smaller) candidate entry (`child_side`) from causal completed HTF bar `j_htf`.

    Asymmetric MTF Rule (ZPJ 2026-11-27 `120m -> 5m/15m` synthesis):
      - HTF in `L4_ANCHOR_SWEEP_DANGER` along `child_side`: `HTF_L4_SweepAllBan` (anchor reached/swept -> ban child too!).
      - HTF in `L3_POST_SPOON_CORRIDOR` along `child_side`: `HTF_L3_ChildCorridor_Allow` (safely before HTF anchor ->
        same-TF was banned, but `4x..24x` child TF IS ALLOWED to trade the corridor wave back toward `P_anc`!).
      - Opposite HTF in `L4`: `HTF_Counter_Into_L4_Ban`.
      - HTF in `L2_STEADY_ORBIT` or `L1_HEALTHY_S_PB` along `child_side`: `HTF_L2_Orbit_Allow`.
      - Otherwise: `HTF_Neutral_Allow`.
    """
    m = htf_ctx.get("modes", {}).get(mode)
    if m is None or j_htf < 0 or j_htf >= int(htf_ctx.get("n", 0)):
        return "HTF_Neutral_Allow"

    same_key = "state_up" if child_side == 1 else "state_down"
    opp_key = "state_down" if child_side == 1 else "state_up"
    st_same = int(m[same_key][j_htf])
    st_opp = int(m[opp_key][j_htf])

    if st_same == STATE_L4_ANCHOR_SWEEP_DANGER:
        return "HTF_L4_SweepAllBan"
    if st_same == STATE_L3_POST_SPOON_CORRIDOR:
        return "HTF_L3_ChildCorridor_Allow"
    if st_opp == STATE_L4_ANCHOR_SWEEP_DANGER:
        return "HTF_Counter_Into_L4_Ban"
    if st_same in (STATE_L2_STEADY_ORBIT, STATE_L1_HEALTHY_S_PB):
        return "HTF_L2_Orbit_Allow"
    return "HTF_Neutral_Allow"
