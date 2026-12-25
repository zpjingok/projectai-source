#!/usr/bin/env python3
"""Dimensionless, F_t-measurable, 100% mirror-symmetric F1/F2/F3 upgrade operators
for S_Research WO-2 (`work/wo2_s05_s1/scripts/s1_feature_kernel.py`).

Fixes the four mathematical & dimensional defects identified on STR-V2-0012
(S-0868 + S-0869 revision 2) without modifying a single byte of the frozen
CORE_V1 / EXT_V1 / EXT_V2 / V2.3 (r2 & u25) foundation:

1. Exact Two-Branch Deep-Squat Reclaim Operator R_{a,b}(t):
   Captures BOTH Case-1 (fast MA turns/latches in the overshoot zone BEFORE
   crossing back across slow MA: tau_act_b < tau_act_a <= tau_break_ab < t,
   as in S-0869 pair (20, 50)) AND Case-2 (fast MA re-latches AFTER crossing
   back: tau_act_b < tau_break_ab < tau_act_a <= t), gated by live active
   impulse I_act_a(t) > 0 (eliminating SMA drop-off illusion) and scaled by
   the exact b_cruise quarantine window tau_mech = 0.5 * (p_b - p_a) from
   reclaim completion t_rec = max(tau_act_a, tau_break_ab + 1).

2. Variance-Homogeneous Multi-Tier Hinge Coupling H(p_k; t):
   Normalizes cross-interlayer gaps by the exact closed-form unit-increment
   random-walk spread standard deviation sqrt(Phi(p_k, p_c)), uses a flat-top
   Gaussian pocket envelope kappa(G_tilde) = exp(-max(0, G_tilde - 0.75)^2 / (2 * 0.75^2))
   so ceiling-kissing S-relays (0 < G_tilde <= 0.75) receive full weight 1.0,
   and replaces stale wide STEADY_CRUISE false-positives with causal turn/relay
   freshness across multi-band ceilings (seamlessly bridging both (35, 50) and
   (120, 168) internal band inversions in S-0869 revision 2).

3. Drop-Off-Immune HTF Pyramid F3 Operators + 4x MA5 Isomorphism + 60m->1d Dilation:
   - Replaces collinear htf{L}_c_minus_ma60_atr (which equaled dc20 + gap_20_60)
     with htf{L}_gap_5_20_atr = dc20 - dc5 (or preserves legacy 197 column names
     via drop-in slot option), restoring the exact 4x mapping 15m MA20 -> 60m MA5.
   - Clamps passive SMA drop-off drift (vel > 0 while i_act <= 0) to 0.0.
   - Dilates 60m's htf2=1d period tuple from (5,10,20,35,60) to weekly-equivalent
     (20,35,60,120,168) using existing U25 11-MA anchor caches, eliminating the
     225m daytime-only 240m > 1d physical scale inversion.

4. Smooth Causal Effective-Window Warmup in F1 Universal Spreads:
   Eliminates artificial 0.0 crossover steps during early-block warmup (obs_j < 59)
   while keeping 100.0% non-NaN validity for WO-2 Gate 3.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Literal, Mapping, Optional, Sequence, Tuple

import numpy as np

KernelMode = Literal["v2_nested_exact", "v1_wo2_initial"]

MA_PERIODS_11: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
ALL_MA_PAIRS_55: Tuple[Tuple[int, int], ...] = tuple(
    (a, b) for i, a in enumerate(MA_PERIODS_11) for b in MA_PERIODS_11[i + 1 :]
)
PAIR55_TO_IDX: Dict[Tuple[int, int], int] = {
    pair: idx for idx, pair in enumerate(ALL_MA_PAIRS_55)
}

STATE_NOT_READY: int = -1
STATE_BROKEN_OR_OPPOSITE: int = 0
STATE_STEADY_CRUISE_AB: int = 1
STATE_PULLBACK_IN_CRUISE_AB: int = 2
STATE_S_RELAY_AB: int = 3
STATE_RIGHT_CENSORED_B: int = 4
STATE_ORDERED_AB: int = 5
STATE_SIMULTANEOUS_AB: int = 6
STATE_TRUE_REVERSED_BA: int = 7


def _clean_z(v: float) -> float:
    return 0.0 if v == 0.0 else float(v)


def phi_spread_var(a: int, b: int) -> float:
    """Exact closed-form unit-increment RW variance of (SMA_a - SMA_b) for 1 <= a < b."""
    ai, bi = int(a), int(b)
    if ai < 1 or bi <= ai:
        raise ValueError(f"INVALID_PHI_PERIODS:a={a!r},b={b!r}")
    diff = bi - ai
    return float(diff * (2 * ai * diff + 1)) / float(6 * ai * bi)


def phi_spread_sd(a: int, b: int) -> float:
    """Exact closed-form unit-increment RW standard deviation sqrt(Phi(a, b))."""
    return math.sqrt(phi_spread_var(a, b))


P55_BAND_PAIRS: Tuple[Tuple[int, int, int, float], ...] = tuple(
    (pa_i, pb_i, PAIR55_TO_IDX[(pa_i, pb_i)], phi_spread_sd(pa_i, pb_i))
    for pa_i, pb_i in ALL_MA_PAIRS_55
    if (1.4 - 1e-12) <= (float(pb_i) / float(pa_i)) <= (4.5 + 1e-12)
)

HINGE_CANDIDATES_5: Tuple[int, ...] = (10, 20, 35, 50, 60)

HINGE_INNER_PAIRS: Dict[int, Tuple[Tuple[int, int, float], ...]] = {
    pk: tuple(
        (pa_i, PAIR55_TO_IDX[(pa_i, pk)], phi_spread_sd(pa_i, pk))
        for pa_i in MA_PERIODS_11
        if pa_i < pk and (1.5 - 1e-12) <= (float(pk) / float(pa_i)) <= (4.5 + 1e-12)
    )
    for pk in HINGE_CANDIDATES_5
}

HINGE_OUTER_PAIRS: Dict[int, Tuple[Tuple[int, int, float], ...]] = {
    pk: tuple(
        (pc_i, PAIR55_TO_IDX[(pk, pc_i)], phi_spread_sd(pk, pc_i))
        for pc_i in MA_PERIODS_11
        if pc_i > pk and (1.6 - 1e-12) <= (float(pc_i) / float(pk)) <= (4.5 + 1e-12)
    )
    for pk in HINGE_CANDIDATES_5
}

# Pre-mapped HTF period tuples:
# Standard LTFs use (5, 10, 20, 35, 60);
# For LTF == "60m", htf2 == "1d" dilates 4x onto U25's existing 11-MA anchor periods
# (20, 35, 60, 120, 168) so even 225m daytime-only contracts satisfy scale(htf2) >= 3.75 * scale(htf1).
HTF_STANDARD_TUPLE_5: Tuple[int, int, int, int, int] = (5, 10, 20, 35, 60)
HTF2_60M_WEEKLY_DILATED_TUPLE_5: Tuple[int, int, int, int, int] = (20, 35, 60, 120, 168)


def pocket_envelope_gaussian(
    g_tilde: float,
    pocket_top: float = 0.75,
    pocket_sigma: float = 0.75,
) -> float:
    """Dimensionless pocket envelope kappa(G_tilde) in [0, 1].

    - Returns 0.0 when G_tilde <= 0 (broken/inverted).
    - Returns 1.0 across the sweet-spot S-relay pocket 0 < G_tilde <= pocket_top
      (no penalty when fast MA turns cleanly right underneath slow ceiling MA).
    - Decays smoothly as exp(-(G_tilde - pocket_top)^2 / (2 * pocket_sigma^2))
      for wide over-extended spreads G_tilde > pocket_top.
    """
    if not (math.isfinite(g_tilde) and g_tilde > 0.0):
        return 0.0
    if g_tilde <= pocket_top:
        return 1.0
    excess = (g_tilde - pocket_top) / pocket_sigma
    return math.exp(-0.5 * excess * excess)


def compute_reclaim_score_at_bar(
    *,
    pa: int,
    pb: int,
    obs_j: int,
    l_act_a: int,
    l_act_b: int,
    i_act_a: float,
    gap_g_ab: float,
    tau_act_a: int,
    tau_act_b: int,
    tau_break_ab: int,
    mode: KernelMode = "v2_nested_exact",
) -> float:
    """Evaluate dimensionless deep-squat false-break reclaim score R_{a,b}(t) in [0, 1]."""
    if int(l_act_a) != 1 or int(l_act_b) != 1:
        return 0.0
    if not (math.isfinite(gap_g_ab) and gap_g_ab > 0.0):
        return 0.0

    tab = int(tau_act_b)
    tbk = int(tau_break_ab)
    taa = int(tau_act_a)

    if mode == "v1_wo2_initial":
        # Legacy buggy inequality: misses Case-1 (turn above slow MA before crossing back)
        if 0 <= tab < tbk < taa <= obs_j:
            return math.exp(-float(obs_j - taa) / (0.5 * float(pa)))
        return 0.0

    # v2_nested_exact:
    # 1) Guard against passive SMA drop-off drift on fast MA `a`
    if not (math.isfinite(i_act_a) and i_act_a > 0.0):
        return 0.0
    # 2) Slow MA `b` must have latched BEFORE the pierce (`tab < tbk < obs_j`),
    #    and fast MA `a` must have turned AFTER slow MA latched (`tab < taa <= obs_j`),
    #    covering both `taa <= tbk` (turned in overshoot zone) and `tbk < taa` (re-latched after cross).
    if 0 <= tab < tbk < obs_j and tab < taa <= obs_j:
        t_rec = taa if taa >= (tbk + 1) else (tbk + 1)
        tau_mech = 0.5 * float(pb - pa)
        return math.exp(-float(obs_j - t_rec) / tau_mech)
    return 0.0


@dataclass(frozen=True)
class SideBarConductionSnapshot:
    """Minimal causal bar-t view of MA11SideResult + Pair55SideConduction at bar index j."""

    obs_j: int
    l_act: Mapping[int, int]
    i_act: Mapping[int, float]
    z_vel: Mapping[int, float]
    z_curv: Mapping[int, float]
    laminar_from_ready: Mapping[int, bool]
    tau_act: Mapping[int, int]
    state_code_55: np.ndarray       # shape [55] at bar j
    gap_g_55: np.ndarray            # shape [55] at bar j
    tau_break_55: np.ndarray        # shape [55] at bar j
    coil_inner_cur: float
    coil_inner_min12: float
    coil_outer_cur: float
    coil_outer_min12: float


def extract_f2_pair55_features_at_bar(
    snap: SideBarConductionSnapshot,
    *,
    mode: KernelMode = "v2_nested_exact",
) -> Dict[str, np.float32]:
    """Compute all 12 Module-F2 dimensionless features at bar j (preserving exact WO-2 column names)."""
    obs_j = int(snap.obs_j)

    def _rec(pa_i: int, pb_i: int, p_idx: int) -> float:
        return compute_reclaim_score_at_bar(
            pa=pa_i,
            pb=pb_i,
            obs_j=obs_j,
            l_act_a=int(snap.l_act[pa_i]),
            l_act_b=int(snap.l_act[pb_i]),
            i_act_a=float(snap.i_act[pa_i]),
            gap_g_ab=float(snap.gap_g_55[p_idx]),
            tau_act_a=int(snap.tau_act[pa_i]),
            tau_act_b=int(snap.tau_act[pb_i]),
            tau_break_ab=int(snap.tau_break_55[p_idx]),
            mode=mode,
        )

    rec_vals: List[float] = []
    n_band_ready = 0
    n_rec_pos = 0
    n_true_rev_unrec = 0
    n_s_relay_band = 0

    for pa_i, pb_i, p_idx, _sd_ab in P55_BAND_PAIRS:
        st_c = int(snap.state_code_55[p_idx])
        if st_c < 0:
            continue
        n_band_ready += 1
        rv = _rec(pa_i, pb_i, p_idx)
        rec_vals.append(rv)
        if rv > 0.0:
            n_rec_pos += 1
        if st_c == STATE_TRUE_REVERSED_BA and rv == 0.0:
            n_true_rev_unrec += 1
        if st_c == STATE_S_RELAY_AB:
            n_s_relay_band += 1

    out: Dict[str, np.float32] = {}
    if n_band_ready > 0:
        out["p55_reclaim_max"] = np.float32(max(rec_vals))
        out["p55_reclaim_mean"] = np.float32(sum(rec_vals) / float(n_band_ready))
        out["p55_reclaim_frac"] = np.float32(float(n_rec_pos) / float(n_band_ready))
        out["p55_true_rev_unreclaimed_frac"] = np.float32(float(n_true_rev_unrec) / float(n_band_ready))
        out["p55_s_relay_band_frac"] = np.float32(float(n_s_relay_band) / float(n_band_ready))
    else:
        out["p55_reclaim_max"] = np.float32(0.0)
        out["p55_reclaim_mean"] = np.float32(0.0)
        out["p55_reclaim_frac"] = np.float32(0.0)
        out["p55_true_rev_unreclaimed_frac"] = np.float32(0.0)
        out["p55_s_relay_band_frac"] = np.float32(0.0)

    best_hinge_coup = 0.0
    best_hinge_pk = 20
    hinge_active_cnt = 0

    inner_coil_tight = (
        math.isfinite(snap.coil_inner_min12)
        and snap.coil_inner_min12 > 0.0
        and snap.coil_inner_min12 < 0.35
    )

    for pk in HINGE_CANDIDATES_5:
        i_in = 0.0
        for pa_i, p_idx, sd_ak in HINGE_INNER_PAIRS[pk]:
            st_ak = int(snap.state_code_55[p_idx])
            if st_ak < 0:
                continue
            rv_ak = _rec(pa_i, pk, p_idx)

            if mode == "v1_wo2_initial":
                if st_ak == STATE_S_RELAY_AB:
                    sc_in = 1.0
                elif rv_ak > 0.0:
                    sc_in = 0.85 * rv_ak
                elif st_ak in (STATE_ORDERED_AB, STATE_STEADY_CRUISE_AB):
                    zc_a = float(snap.z_curv[pa_i])
                    zv_a = float(snap.z_vel[pa_i])
                    if (
                        int(snap.l_act[pa_i]) == 1
                        and math.isfinite(zc_a)
                        and zc_a > 0.0
                        and math.isfinite(zv_a)
                        and zv_a > 0.0
                    ):
                        sc_in = 0.6
                    else:
                        sc_in = 0.0
                else:
                    sc_in = 0.0
            else:
                # v2_nested_exact: freshness-weighted inner ignition + drop-off guard
                ia_ok = int(snap.l_act[pa_i]) == 1 and float(snap.i_act[pa_i]) > 0.0
                g_ak = float(snap.gap_g_55[p_idx])
                g_tilde_ak = g_ak / sd_ak if (math.isfinite(g_ak) and g_ak > 0.0) else 0.0
                kap_ak = pocket_envelope_gaussian(g_tilde_ak)

                if st_ak == STATE_S_RELAY_AB and ia_ok:
                    age_a = max(0, obs_j - int(snap.tau_act[pa_i]))
                    sc_in = math.exp(-float(age_a) / (0.5 * float(pa_i))) * kap_ak
                elif rv_ak > 0.0:
                    sc_in = 0.90 * rv_ak * kap_ak
                elif st_ak == STATE_ORDERED_AB and ia_ok and not bool(snap.laminar_from_ready[pk]):
                    age_k = max(0, obs_j - int(snap.tau_act[pk]))
                    sc_in = 0.80 * math.exp(-float(age_k) / (0.5 * float(pk - pa_i))) * kap_ak
                elif (
                    st_ak == STATE_STEADY_CRUISE_AB
                    and ia_ok
                    and inner_coil_tight
                    and float(snap.z_curv[pa_i]) > 0.0
                ):
                    # Tight coil re-expansion inside steady hinge without full L_act drop
                    sc_in = 0.65 * kap_ak
                else:
                    sc_in = 0.0

            if sc_in > i_in:
                i_in = sc_in

        i_out = 0.0
        if i_in > 0.0:
            for pc_i, p_idx, sd_kc in HINGE_OUTER_PAIRS[pk]:
                if int(snap.l_act[pc_i]) != 1:
                    continue
                g_kc = float(snap.gap_g_55[p_idx])
                if not (math.isfinite(g_kc) and g_kc > 0.0):
                    continue
                st_kc = int(snap.state_code_55[p_idx])
                rv_kc = _rec(pk, pc_i, p_idx)

                if mode == "v1_wo2_initial":
                    if (
                        st_kc in (STATE_STEADY_CRUISE_AB, STATE_S_RELAY_AB, STATE_ORDERED_AB)
                        or rv_kc > 0.0
                    ):
                        th = math.tanh(g_kc)
                        if th > i_out:
                            i_out = th
                else:
                    # v2_nested_exact: RW-variance-normalized pocket envelope + outer turn freshness
                    if not (int(snap.l_act[pk]) == 1 and float(snap.i_act[pk]) > 0.0):
                        continue
                    g_tilde_kc = g_kc / sd_kc
                    kap_kc = pocket_envelope_gaussian(g_tilde_kc)
                    tau_mech_kc = 0.5 * float(pc_i - pk)

                    if st_kc == STATE_S_RELAY_AB:
                        age_k = max(0, obs_j - int(snap.tau_act[pk]))
                        psi_kc = math.exp(-float(age_k) / tau_mech_kc)
                    elif rv_kc > 0.0:
                        psi_kc = 0.90 * rv_kc
                    elif st_kc == STATE_ORDERED_AB and not bool(snap.laminar_from_ready[pc_i]):
                        age_c = max(0, obs_j - int(snap.tau_act[pc_i]))
                        psi_kc = 0.85 * math.exp(-float(age_c) / tau_mech_kc)
                    elif st_kc == STATE_STEADY_CRUISE_AB:
                        # Suppress wide stale cruise; retain small baseline only when outer coil recently compressed
                        outer_tight_factor = (
                            math.exp(-max(0.0, snap.coil_outer_min12 - 0.35) / 0.35)
                            if math.isfinite(snap.coil_outer_min12)
                            else 0.0
                        )
                        psi_kc = 0.25 * outer_tight_factor * math.exp(-0.5 * g_tilde_kc * g_tilde_kc)
                    else:
                        psi_kc = 0.0

                    sc_out = psi_kc * kap_kc
                    if sc_out > i_out:
                        i_out = sc_out

        coup = i_in * i_out
        if coup > 1e-6:
            hinge_active_cnt += 1
            if coup > best_hinge_coup:
                best_hinge_coup = coup
                best_hinge_pk = pk

    out["p55_hinge_nested_max"] = np.float32(best_hinge_coup)
    out["p55_hinge_best_log_scale"] = np.float32(
        _clean_z(math.log(float(best_hinge_pk) / 20.0)) if best_hinge_coup > 1e-6 else 0.0
    )
    out["p55_hinge_active_count"] = np.float32(float(hinge_active_cnt))

    if math.isfinite(snap.coil_inner_cur) and math.isfinite(snap.coil_inner_min12):
        wi_min = float(snap.coil_inner_min12)
        wi_exp = max(0.0, float(snap.coil_inner_cur) - wi_min)
    else:
        wi_min, wi_exp = 0.0, 0.0
    out["coil_inner_5_10_20_min12"] = np.float32(wi_min)
    out["coil_inner_5_10_20_expand12"] = np.float32(wi_exp)

    if math.isfinite(snap.coil_outer_cur) and math.isfinite(snap.coil_outer_min12):
        wo_min = float(snap.coil_outer_min12)
        wo_exp = max(0.0, float(snap.coil_outer_cur) - wo_min)
    else:
        wo_min, wo_exp = 0.0, 0.0
    out["coil_outer_10_20_35_60_min12"] = np.float32(wo_min)
    out["coil_outer_10_20_35_60_expand12"] = np.float32(wo_exp)

    return out


def clean_dropoff_velocity(vel_dir: float, i_act_dir: float, *, mode: KernelMode = "v2_nested_exact") -> float:
    """Zero out apparent pro-trend SMA velocity caused purely by old outlier drop-off."""
    if not math.isfinite(vel_dir):
        return 0.0
    if mode == "v1_wo2_initial":
        return _clean_z(vel_dir)
    if vel_dir > 0.0 and (not math.isfinite(i_act_dir) or i_act_dir <= 0.0):
        return 0.0
    return _clean_z(vel_dir)


def extract_htf_level_8_from_primitives(
    *,
    p_tuple: Tuple[int, int, int, int, int],
    dist_c_dir: Mapping[int, float],
    vel_dir: Mapping[int, float],
    i_act_dir: Mapping[int, float],
    vel_ready: Mapping[int, bool],
    mode: KernelMode = "v2_nested_exact",
) -> Tuple[float, float, float, float, float, float, float, float]:
    """Compute 8 dimensionless directional HTF features for one pyramid level (htf1 or htf2).

    `p_tuple = (p_fast5, p_fast10, p_mid20, p_mid35, p_slow60)`:
    - Standard levels: `(5, 10, 20, 35, 60)`
    - `60m` `htf2=1d` dilated weekly level (`v2_nested_exact`): `(20, 35, 60, 120, 168)`

    Slot 2 upgrade in `v2_nested_exact`:
    Replaces exact linear duplicate `dc60 === dc20 + gap_20_60` with RW-variance-scaled
    fast-to-mid spread `(dc_mid20 - dc_fast5) / sqrt(Phi(p_fast5, p_mid20))` so 15m -> 60m (4x)
    directly observes 60m MA5 vs MA20 (the exact 4x image of 15m MA20 vs MA80 in S-0869).
    """
    p1, p2, p3, p4, p5 = p_tuple

    dc1 = _clean_z(float(dist_c_dir[p1]))
    dc2 = _clean_z(float(dist_c_dir[p2]))
    dc3 = _clean_z(float(dist_c_dir[p3]))
    dc5 = _clean_z(float(dist_c_dir[p5]))

    v1 = clean_dropoff_velocity(float(vel_dir[p1]), float(i_act_dir[p1]), mode=mode)
    v2 = clean_dropoff_velocity(float(vel_dir[p2]), float(i_act_dir[p2]), mode=mode)
    v3 = clean_dropoff_velocity(float(vel_dir[p3]), float(i_act_dir[p3]), mode=mode)
    v4 = clean_dropoff_velocity(float(vel_dir[p4]), float(i_act_dir[p4]), mode=mode)
    v5 = clean_dropoff_velocity(float(vel_dir[p5]), float(i_act_dir[p5]), mode=mode)

    gap_2_3 = _clean_z(dc3 - dc2)
    gap_3_5 = _clean_z(dc5 - dc3)

    if mode == "v1_wo2_initial":
        slot2_val = dc5  # Exact linear combination dc3 + gap_3_5 (rank-deficient)
        rdy_list = [
            float(vel_dir[p]) for p in (p1, p2, p3, p4, p5) if bool(vel_ready[p])
        ]
        pro_score = (
            float(sum(1 for v in rdy_list if v > 0.0)) / float(len(rdy_list))
            if rdy_list
            else 0.5
        )
    else:
        # Non-collinear RW-variance-standardized fast5-to-mid20 gap:
        # Captures 60m MA5-MA20 (= 15m MA20-MA80 outer S-0869 structure)
        slot2_val = _clean_z((dc3 - dc1) / phi_spread_sd(p1, p3))
        rdy_clean = [
            v for v, p in ((v1, p1), (v2, p2), (v3, p3), (v4, p4), (v5, p5)) if bool(vel_ready[p])
        ]
        pro_score = (
            float(sum(1 for v in rdy_clean if v > 0.0)) / float(len(rdy_clean))
            if rdy_clean
            else 0.5
        )

    return (
        dc3,
        slot2_val,
        v2,
        v3,
        v5,
        gap_2_3,
        gap_3_5,
        pro_score,
    )


def causal_effective_fan_spread_atr(
    pref_c: np.ndarray,
    obs_j: int,
    p_fast: int,
    p_slow: int,
    direction: int,
    atr60_int: float,
) -> float:
    """Smooth causal effective-window fan spread s*(SMA_fast - SMA_slow)/ATR60 during warmup.

    Avoids discontinuous jump from fake 0.0 crossover at obs_j == p_slow - 2 to full spread
    at obs_j == p_slow - 1 while keeping 100% non-NaN completeness for Gate 3.
    """
    avail = obs_j + 1
    if avail <= p_fast or not (math.isfinite(atr60_int) and atr60_int > 0.0):
        return 0.0
    pf = min(int(p_fast), avail)
    ps = min(int(p_slow), avail)
    if ps <= pf:
        return 0.0
    sum_f = int(pref_c[avail] - pref_c[avail - pf])
    sum_s = int(pref_c[avail] - pref_c[avail - ps])
    num = int(direction) * (ps * sum_f - pf * sum_s)
    return _clean_z(float(num) / (float(pf) * float(ps) * float(atr60_int)))
