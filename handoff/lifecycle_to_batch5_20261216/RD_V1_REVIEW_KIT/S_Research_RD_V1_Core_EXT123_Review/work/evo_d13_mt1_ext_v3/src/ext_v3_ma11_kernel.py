"""Stage 2 universal 11-MA bilateral dimensionally homogeneous atomic dynamics kernel
& V2.2 symmetric hysteresis dual-clock latch for D13-MT1-EXT-V3-01 (V2.2).

Strictly Stage 2 scope only (no Stage 3..4 conduction FSM or rail geometry logic here).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, Optional, Sequence, Tuple

import numpy as np

from .binding_mt1_v3 import MA_PERIODS_11, PRE20_CUTOFF_TS
from .mt1_stream_loader import ObsBlockStream


# ---------------------------------------------------------------------------
# Four Exact Closed-Form Random-Walk Variance Polynomials (Zero Approximation)
# ---------------------------------------------------------------------------


def phi_spread_var(a: int, b: int) -> float:
    """Exact unit-increment RW variance of (SMA_a - SMA_b) for 1 <= a < b."""
    ai, bi = int(a), int(b)
    if ai < 1 or bi <= ai:
        raise ValueError(f"INVALID_PHI_PERIODS:a={a!r},b={b!r}")
    diff = bi - ai
    return float(diff * (2 * ai * diff + 1)) / float(6 * ai * bi)


def psi_close_var(p: int) -> float:
    """Exact unit-increment RW variance of (C_t - SMA_{p,t}) and (SMA_{p,t-1} - C_{t-p}) for p >= 2."""
    pi = int(p)
    if pi < 2:
        raise ValueError(f"INVALID_PSI_PERIOD:p={p!r}")
    return float((pi - 1) * (2 * pi - 1)) / float(6 * pi)


def psi_plus_act_var(p: int) -> float:
    """Exact unit-increment RW variance of (C_t - SMA_{p,t-1}) = 1 + Psi(p) for p >= 2."""
    pi = int(p)
    if pi < 2:
        raise ValueError(f"INVALID_PSI_PLUS_PERIOD:p={p!r}")
    return float((pi + 1) * (2 * pi + 1)) / float(6 * pi)


def upsilon_tailwind_var(p: int, m: int) -> float:
    """Exact unit-increment RW variance of (1/m) * sum_{r=1..m} (C_t - C_{t-p+r}) for 1 <= m <= p - 1."""
    pi, mi = int(p), int(m)
    if mi < 1 or mi >= pi:
        raise ValueError(f"INVALID_UPSILON_PARAMS:p={p!r},m={m!r}")
    return float(6 * mi * pi - 4 * mi * mi - 3 * mi + 1) / float(6 * mi)


def tailwind_short_window(p: int) -> int:
    """Effective short flat-price rollout window m3 = min(3, p - 1) (Patch E)."""
    pi = int(p)
    if pi < 2:
        raise ValueError(f"INVALID_MA_PERIOD:{p!r}")
    return min(3, pi - 1)


def tailwind_prop_window(p: int) -> int:
    """Effective proportional flat-price rollout window m_prop = max(1, min(p - 1, p // 10))."""
    pi = int(p)
    if pi < 2:
        raise ValueError(f"INVALID_MA_PERIOD:{p!r}")
    return max(1, min(pi - 1, pi // 10))


# ---------------------------------------------------------------------------
# Result Containers
# ---------------------------------------------------------------------------


@dataclass
class MA11SideResult:
    """Single-direction (+1 or -1) 11-MA homogeneous dynamics and dual-clock latch state."""

    direction: int
    n_bars: int
    periods: Tuple[int, ...]

    # Per-bar directional impulse
    bar_body_atr60: np.ndarray  # float64 (NaN if streak_valid < 61)
    clv_dir: np.ndarray         # float64 (NaN if invalid bar)

    # Per-MA readiness masks
    ready_dist: Dict[int, np.ndarray]   # bool (streak_valid >= max(p, 61))
    ready_vel: Dict[int, np.ndarray]    # bool (streak_valid >= max(p + 1, 61))
    ready_curv: Dict[int, np.ndarray]   # bool (streak_valid >= max(p + k + 1, 61))

    # Per-MA level & same-denominator curvature
    sma_int: Dict[int, np.ndarray]      # float64 (NaN if streak_valid < p)
    z_curv: Dict[int, np.ndarray]       # float64

    # Dual-reference deduction & flat-price rollout tailwind
    i_act: Dict[int, np.ndarray]        # float64
    i_drop: Dict[int, np.ndarray]       # float64
    d_past: Dict[int, np.ndarray]       # float64 (-i_drop)
    vel: Dict[int, np.ndarray]          # float64 (i_act - i_drop)
    tw_m3: Dict[int, np.ndarray]        # float64
    tw_prop: Dict[int, np.ndarray]      # float64

    # Cross-p O(1) homogeneous Z statistics
    z_vel: Dict[int, np.ndarray]        # float64
    z_act: Dict[int, np.ndarray]        # float64
    z_past: Dict[int, np.ndarray]       # float64
    z_tw_m3: Dict[int, np.ndarray]      # float64
    z_tw_prop: Dict[int, np.ndarray]    # float64

    # Rail & dual Brownian distances (supporting Patch D & V2.2 R3)
    dist_c: Dict[int, np.ndarray]       # float64
    z_close: Dict[int, np.ndarray]      # float64
    dist_adv: Dict[int, np.ndarray]     # float64 (Low for s=+1, High for s=-1)
    z_adv: Dict[int, np.ndarray]        # float64

    # Symmetric hysteresis latch & V2.2 R1 dual clocks
    passive_dropoff_drift: Dict[int, np.ndarray]  # bool
    l_act: Dict[int, np.ndarray]                  # int8 (0 or 1)
    laminar_from_ready: Dict[int, np.ndarray]     # bool
    tau_act_obs_idx: Dict[int, np.ndarray]        # int64 (-1 before first ignition)
    tau_weak_obs_idx: Dict[int, np.ndarray]       # int64 (-1 before first 1 -> 0 falling edge)


@dataclass
class MA11BilateralResult:
    """Bilateral (+1 long and -1 short) 11-MA atomic dynamics result for one ObsBlockStream."""

    symbol: str
    timeframe: str
    n_bars: int
    max_close_ts: Optional[int]
    periods: Tuple[int, ...]
    long: MA11SideResult
    short: MA11SideResult

    def side(self, direction: int) -> MA11SideResult:
        if isinstance(direction, bool) or int(direction) not in (1, -1):
            raise ValueError(f"INVALID_DIRECTION:{direction!r}")
        return self.long if int(direction) == 1 else self.short


# ---------------------------------------------------------------------------
# Core Kernel Implementation
# ---------------------------------------------------------------------------


def _clean_neg_zero(arr: np.ndarray) -> np.ndarray:
    """Normalize -0.0 to +0.0 without touching NaN entries."""
    return np.where(arr == 0.0, 0.0, arr)


def _compute_single_direction(
    stream: ObsBlockStream,
    *,
    direction: int,
    periods: Tuple[int, ...],
    denom_int: np.ndarray,
) -> MA11SideResult:
    """Compute all Stage 2 features & V2.2 hysteresis latch for one direction s in (+1, -1)."""
    s_int = int(direction)
    s_flt = float(s_int)
    n = stream.n_bars

    oi = stream.open_int
    hi = stream.high_int
    li = stream.low_int
    ci = stream.close_int
    tick_i = stream.tick_int_arr
    x_adv = li if s_int == 1 else hi

    bar_body_atr60 = np.full(n, np.nan, dtype=np.float64)
    clv_dir = np.full(n, np.nan, dtype=np.float64)

    ready_dist: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=bool) for p in periods}
    ready_vel: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=bool) for p in periods}
    ready_curv: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=bool) for p in periods}

    sma_int: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    z_curv: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}

    i_act: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    i_drop: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    d_past: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    vel: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    tw_m3: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    tw_prop: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}

    z_vel: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    z_act: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    z_past: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    z_tw_m3: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    z_tw_prop: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}

    dist_c: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    z_close: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    dist_adv: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}
    z_adv: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in periods}

    passive_dropoff_drift: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=bool) for p in periods}
    l_act: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=np.int8) for p in periods}
    laminar_from_ready: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=bool) for p in periods}
    tau_act_obs_idx: Dict[int, np.ndarray] = {p: np.full(n, -1, dtype=np.int64) for p in periods}
    tau_weak_obs_idx: Dict[int, np.ndarray] = {p: np.full(n, -1, dtype=np.int64) for p in periods}

    # Precompute exact scalar normalizers per MA period
    sqrt_p_map = {p: math.sqrt(float(p)) for p in periods}
    sqrt_psi_map = {p: math.sqrt(psi_close_var(p)) for p in periods}
    sqrt_psi_plus_map = {p: math.sqrt(psi_plus_act_var(p)) for p in periods}
    m3_map = {p: tailwind_short_window(p) for p in periods}
    mprop_map = {p: tailwind_prop_window(p) for p in periods}
    sqrt_ups_m3_map = {p: math.sqrt(upsilon_tailwind_var(p, m3_map[p])) for p in periods}
    sqrt_ups_mprop_map = {p: math.sqrt(upsilon_tailwind_var(p, mprop_map[p])) for p in periods}
    k_curv_map = {p: max(1, p // 2) for p in periods}
    sqrt_2k_map = {p: math.sqrt(2.0 * float(k_curv_map[p])) for p in periods}

    for blk_s, blk_e in stream.valid_blocks:
        length = blk_e - blk_s
        if length <= 0:
            continue

        o_run = oi[blk_s:blk_e]
        h_run = hi[blk_s:blk_e]
        l_run = li[blk_s:blk_e]
        c_run = ci[blk_s:blk_e]
        xa_run = x_adv[blk_s:blk_e]
        t_run = tick_i[blk_s:blk_e]
        a_run = denom_int[blk_s:blk_e]

        # Per-bar impulse: clv_dir on every valid bar; bar_body_atr60 when streak_valid >= 61 (j >= 60)
        hl_denom = np.maximum(h_run - l_run, t_run).astype(np.float64)
        clv_num = s_int * (2 * c_run - h_run - l_run)
        clv_dir[blk_s:blk_e] = _clean_neg_zero(clv_num.astype(np.float64) / hl_denom)

        if length >= 61:
            body_num = s_int * (c_run[60:length] - o_run[60:length])
            bar_body_atr60[blk_s + 60 : blk_e] = _clean_neg_zero(body_num.astype(np.float64) / a_run[60:length])

        # Exact int64 prefix sum of closes inside this continuous obs_block
        pref_c = np.empty(length + 1, dtype=np.int64)
        pref_c[0] = 0
        np.cumsum(c_run, out=pref_c[1:])

        # Directional bar progress B_cond for j >= 1 inside block (exact int64 sign comparison)
        b_cond_run = np.zeros(length, dtype=bool)
        if length >= 2:
            b_cond_run[1:length] = ((s_int * (c_run[1:length] - c_run[0 : length - 1])) > 0) | (
                (s_int * (c_run[1:length] - o_run[1:length])) > 0
            )

        for p in periods:
            if length < p:
                continue
            pf = float(p)
            sq_p = sqrt_p_map[p]
            sq_psi = sqrt_psi_map[p]
            sq_psi_p = sqrt_psi_plus_map[p]

            # 1. Exact int64 rolling sum for local index j in [p - 1, length)
            sums_all = pref_c[p : length + 1] - pref_c[0 : length + 1 - p]
            sma_int[p][blk_s + p - 1 : blk_e] = sums_all.astype(np.float64) / pf

            # 2. Rail & Brownian distances: streak_valid >= max(p, 61) => local j >= max(p - 1, 60)
            j_dist = max(p - 1, 60)
            if length > j_dist:
                g_d = blk_s + j_dist
                ready_dist[p][g_d:blk_e] = True
                sum_d = pref_c[j_dist + 1 : length + 1] - pref_c[j_dist + 1 - p : length + 1 - p]
                a_d = a_run[j_dist:length]
                denom_d = pf * a_d
                dc_num = s_int * (p * c_run[j_dist:length] - sum_d)
                da_num = s_int * (p * xa_run[j_dist:length] - sum_d)
                dc_val = _clean_neg_zero(dc_num.astype(np.float64) / denom_d)
                da_val = _clean_neg_zero(da_num.astype(np.float64) / denom_d)
                dist_c[p][g_d:blk_e] = dc_val
                z_close[p][g_d:blk_e] = _clean_neg_zero(dc_val / sq_psi)
                dist_adv[p][g_d:blk_e] = da_val
                z_adv[p][g_d:blk_e] = _clean_neg_zero(da_val / sq_psi)

            # 3. Dual-reference deduction, velocity, flat-price tailwind & hysteresis latch:
            #    streak_valid >= max(p + 1, 61) => local j >= max(p, 60)
            j_vel = max(p, 60)
            if length > j_vel:
                g_v = blk_s + j_vel
                ready_vel[p][g_v:blk_e] = True

                c_cur = c_run[j_vel:length]
                c_old = c_run[j_vel - p : length - p]
                sum_prev = pref_c[j_vel:length] - pref_c[j_vel - p : length - p]
                a_v = a_run[j_vel:length]

                # Exact int64 numerators guarantee vel == i_act - i_drop to <= 1e-15 & exact 0.0 mirror symmetry
                num_act = s_int * (p * c_cur - sum_prev)
                num_drop = s_int * (p * c_old - sum_prev)
                num_vel = s_int * (c_cur - c_old)

                i_act_v = _clean_neg_zero(num_act.astype(np.float64) / (pf * pf * a_v))
                i_drop_v = _clean_neg_zero(num_drop.astype(np.float64) / (pf * pf * a_v))
                d_past_v = _clean_neg_zero(-i_drop_v)
                vel_v = _clean_neg_zero(num_vel.astype(np.float64) / (pf * a_v))

                i_act[p][g_v:blk_e] = i_act_v
                i_drop[p][g_v:blk_e] = i_drop_v
                d_past[p][g_v:blk_e] = d_past_v
                vel[p][g_v:blk_e] = vel_v

                # Flat-price rollout tailwind (m3 & m_prop): O(1) exact int64 prefix difference
                m3 = m3_map[p]
                roll_sum_m3 = pref_c[j_vel - p + m3 + 1 : length - p + m3 + 1] - pref_c[j_vel - p + 1 : length - p + 1]
                num_tw_m3 = s_int * (m3 * c_cur - roll_sum_m3)
                tw_m3_v = _clean_neg_zero(num_tw_m3.astype(np.float64) / (float(m3) * pf * a_v))
                tw_m3[p][g_v:blk_e] = tw_m3_v

                mp = mprop_map[p]
                roll_sum_mp = pref_c[j_vel - p + mp + 1 : length - p + mp + 1] - pref_c[j_vel - p + 1 : length - p + 1]
                num_tw_mp = s_int * (mp * c_cur - roll_sum_mp)
                tw_mp_v = _clean_neg_zero(num_tw_mp.astype(np.float64) / (float(mp) * pf * a_v))
                tw_prop[p][g_v:blk_e] = tw_mp_v

                # Cross-p O(1) homogeneous Z statistics
                z_vel[p][g_v:blk_e] = _clean_neg_zero((pf * vel_v) / sq_p)
                z_act[p][g_v:blk_e] = _clean_neg_zero((pf * i_act_v) / sq_psi_p)
                z_past[p][g_v:blk_e] = _clean_neg_zero((pf * d_past_v) / sq_psi)
                z_tw_m3[p][g_v:blk_e] = _clean_neg_zero((pf * tw_m3_v) / sqrt_ups_m3_map[p])
                z_tw_prop[p][g_v:blk_e] = _clean_neg_zero((pf * tw_mp_v) / sqrt_ups_mprop_map[p])

                # Passive drop-off drift flag (exact int64 sign comparison)
                pdd_v = (num_vel > 0) & (num_act <= 0)
                passive_dropoff_drift[p][g_v:blk_e] = pdd_v

                # Symmetric hysteresis 2-state latch & V2.2 R1 strict falling-edge tau_weak clock
                m_len = length - j_vel
                la_arr = np.zeros(m_len, dtype=np.int8)
                lam_arr = np.zeros(m_len, dtype=bool)
                ta_arr = np.full(m_len, -1, dtype=np.int64)
                twk_arr = np.full(m_len, -1, dtype=np.int64)

                b_slice = b_cond_run[j_vel:length]
                vel_gt0 = num_vel > 0
                vel_ge0 = num_vel >= 0
                act_gt0 = num_act > 0

                # First ready bar in block (local obs_idx == j_vel): laminar_from_ready initialization
                if vel_gt0[0] and act_gt0[0]:
                    l_cur = 1
                    lam_cur = True
                    t_act_cur = j_vel
                else:
                    l_cur = 0
                    lam_cur = False
                    t_act_cur = -1
                t_weak_cur = -1

                la_arr[0] = l_cur
                lam_arr[0] = lam_cur
                ta_arr[0] = t_act_cur
                twk_arr[0] = t_weak_cur

                for offset in range(1, m_len):
                    obs_j = j_vel + offset
                    if l_cur == 0:
                        if vel_gt0[offset] and act_gt0[offset] and b_slice[offset]:
                            l_cur = 1
                            t_act_cur = obs_j
                        # V2.2 Revision 1: NEVER update t_weak_cur while l_cur == 0
                    else:
                        if vel_ge0[offset] and act_gt0[offset]:
                            l_cur = 1
                        else:
                            l_cur = 0
                            lam_cur = False
                            t_weak_cur = obs_j  # strict 1 -> 0 falling edge ONLY
                    la_arr[offset] = l_cur
                    lam_arr[offset] = lam_cur
                    ta_arr[offset] = t_act_cur
                    twk_arr[offset] = t_weak_cur

                l_act[p][g_v:blk_e] = la_arr
                laminar_from_ready[p][g_v:blk_e] = lam_arr
                tau_act_obs_idx[p][g_v:blk_e] = ta_arr
                tau_weak_obs_idx[p][g_v:blk_e] = twk_arr

            # 4. Same-denominator scale-invariant second-order curvature z_curv:
            #    k = max(1, p // 2), streak_valid >= max(p + k + 1, 61) => local j >= max(p + k, 60)
            k = k_curv_map[p]
            j_curv = max(p + k, 60)
            if length > j_curv:
                g_c = blk_s + j_curv
                ready_curv[p][g_c:blk_e] = True
                num_curv = s_int * (
                    (c_run[j_curv:length] - c_run[j_curv - k : length - k])
                    - (c_run[j_curv - p : length - p] - c_run[j_curv - p - k : length - p - k])
                )
                z_curv[p][g_c:blk_e] = _clean_neg_zero(
                    num_curv.astype(np.float64) / (sqrt_2k_map[p] * a_run[j_curv:length])
                )

    return MA11SideResult(
        direction=s_int,
        n_bars=n,
        periods=periods,
        bar_body_atr60=bar_body_atr60,
        clv_dir=clv_dir,
        ready_dist=ready_dist,
        ready_vel=ready_vel,
        ready_curv=ready_curv,
        sma_int=sma_int,
        z_curv=z_curv,
        i_act=i_act,
        i_drop=i_drop,
        d_past=d_past,
        vel=vel,
        tw_m3=tw_m3,
        tw_prop=tw_prop,
        z_vel=z_vel,
        z_act=z_act,
        z_past=z_past,
        z_tw_m3=z_tw_m3,
        z_tw_prop=z_tw_prop,
        dist_c=dist_c,
        z_close=z_close,
        dist_adv=dist_adv,
        z_adv=z_adv,
        passive_dropoff_drift=passive_dropoff_drift,
        l_act=l_act,
        laminar_from_ready=laminar_from_ready,
        tau_act_obs_idx=tau_act_obs_idx,
        tau_weak_obs_idx=tau_weak_obs_idx,
    )


def compute_ma11_bilateral_kernel(
    stream: ObsBlockStream,
    *,
    periods: Sequence[int] = MA_PERIODS_11,
    cutoff_ts: int = PRE20_CUTOFF_TS,
    denom_override_int: Optional[np.ndarray] = None,
) -> MA11BilateralResult:
    """Compute full bilateral (+1 long and -1 short) Stage 2 11-MA atomic dynamics on any ObsBlockStream.

    denom_override_int is strictly optional for theoretical unit-sigma random-walk calibration tests;
    production runs leave it None to use stream.safe_atr60_int exclusively.
    """
    if stream.max_close_ts is not None and stream.max_close_ts >= int(cutoff_ts):
        raise RuntimeError(f"MA11_KERNEL_PRE20_CUTOFF_VIOLATION:{stream.max_close_ts}>={cutoff_ts}")

    p_tuple = tuple(int(p) for p in periods)
    if denom_override_int is None:
        denom = stream.safe_atr60_int
    else:
        denom = np.asarray(denom_override_int, dtype=np.float64)
        if denom.shape != (stream.n_bars,):
            raise ValueError(f"DENOM_OVERRIDE_SHAPE_MISMATCH:{denom.shape}!=({stream.n_bars},)")

    long_side = _compute_single_direction(stream, direction=+1, periods=p_tuple, denom_int=denom)
    short_side = _compute_single_direction(stream, direction=-1, periods=p_tuple, denom_int=denom)
    return MA11BilateralResult(
        symbol=stream.symbol,
        timeframe=stream.timeframe,
        n_bars=stream.n_bars,
        max_close_ts=stream.max_close_ts,
        periods=p_tuple,
        long=long_side,
        short=short_side,
    )
