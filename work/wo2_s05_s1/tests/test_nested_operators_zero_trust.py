#!/usr/bin/env python3
"""Zero-Trust Verification & Unit Test Suite for `nested_f2_f3_operators.py` and `s1_feature_kernel.py`.

Verifies:
1. Real S-0868 + S-0869 (revision 2) 15m CZCE.CF geometry at t* = 1798119000:
   - Legacy `v1_wo2_initial` produces 0.0 on pair (20, 50) reclaim and falsely counts it
     into `p55_true_rev_unreclaimed_frac`, whereas `v2_nested_exact` yields exp(-5/15) = 0.716531
     and zero false penalty.
   - Under simultaneous `(35, 50)` and `(120, 168)` internal double-band inversions (S-0869 rev 2),
     `v2_nested_exact` activates multi-tier hinges (pk=20, 35, 60) at t* while suppressing
     late wide STEADY_CRUISE_AB at t* + 25 (`H_v2(t*) >> H_v2(t* + 25)`), whereas legacy
     `v1_wo2_initial` scores higher on the late non-nested wide cruise (`H_v1(t* + 25) > H_v1(t*)`).
2. Gate 1 (`Future-Tamper == 0.0`): 60 randomized OHLC trajectories with future bars > j
   violently mutated produce exact `0.0` feature difference across all F2/F3/F1 outputs.
3. Gate 2 (`Bilateral Mirror-Symmetry <= 1e-13`): 60 randomized OHLC trajectories reflected
   via exact int64 `(O,H,L,C) -> (2M-O, 2M-L, 2M-H, 2M-C)` produce identical (+1) vs (-1) outputs.
4. Gate 3 (`Completeness, Limit-Lock Safety, Full Column Rank & Name Whitelist`):
   - Zero NaN, zero Inf even under 40 consecutive flat limit-locked bars (`H == L == C`).
   - F3 8-column matrix eliminates the exact collinearity `col2 == col1 + col7` (`rank == 8`).
   - 60m -> (240m, 1d) dilated tuple restores strict scale monotonicity on 225m daytime-only symbols.
5. U25 Real `60m` Single-Contract Stream Integration (`extract_all_features_for_contract_requests`):
   - Covers `60m -> (240m, 1d)` dilated `(20, 35, 60, 120, 168)` dynamic bridge (both full `MA168`
     `running_ready` and daytime-only 225m early-contract fallback, zero `KeyError`, plus `v1_wo2_initial`
     branch parity), Gate 1 `Future-Tamper == 0.0` across all 197 features + `seq64`, Gate 2
     `Mirror-Symmetry <= 1e-11` across all 197 features + `seq64`, and Gate 3 197-column whitelist (`198`
     columns with `sample_hash_id`).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

THIS_DIR = Path(__file__).resolve().parent
WO2_ROOT = THIS_DIR.parent
SCRIPTS_DIR = WO2_ROOT / "scripts"
REPO_ROOT = WO2_ROOT.parents[1]
R2_ROOT = REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"

for _p in (str(SCRIPTS_DIR), str(REPO_ROOT), str(R2_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from nested_f2_f3_operators import (  # noqa: E402
    ALL_MA_PAIRS_55,
    HTF2_60M_WEEKLY_DILATED_TUPLE_5,
    HTF_STANDARD_TUPLE_5,
    MA_PERIODS_11,
    PAIR55_TO_IDX,
    STATE_BROKEN_OR_OPPOSITE,
    STATE_NOT_READY,
    STATE_ORDERED_AB,
    STATE_PULLBACK_IN_CRUISE_AB,
    STATE_RIGHT_CENSORED_B,
    STATE_SIMULTANEOUS_AB,
    STATE_STEADY_CRUISE_AB,
    STATE_S_RELAY_AB,
    STATE_TRUE_REVERSED_BA,
    SideBarConductionSnapshot,
    causal_effective_fan_spread_atr,
    clean_dropoff_velocity,
    compute_reclaim_score_at_bar,
    extract_f2_pair55_features_at_bar,
    extract_htf_level_8_from_primitives,
    phi_spread_sd,
    phi_spread_var,
)
from s1_feature_kernel import (  # noqa: E402
    ALL_197_FEATURE_COLS,
    ENGINEERED_48_COLS,
    F3_HTF_COLS,
    HTF_PYRAMID_MAP,
    PUBLIC_SPECS_192,
    extract_all_features_for_contract_requests,
)
from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (  # noqa: E402
    ETA_MAX_DEFAULT,
    ORIGIN_CANONICAL_SESSION_FROM_5M,
    ORIGIN_NATIVE_1D,
    ORIGIN_NATIVE_5M,
    PRE20_CUTOFF_TS,
    TQ_CONTRACTS_ROOT_REL,
    enforce_pre20_cutoff,
)
from work.evo_d13_mt1_ext_v3_r2.src.canonical_session_aggregator import (  # noqa: E402
    aggregate_5m_to_canonical_session_bars,
)
from work.evo_d13_mt1_ext_v3_r2.src.ext_v3_conduction_rail_kernel import (  # noqa: E402
    RailQuantileConfig,
)
from work.evo_d13_mt1_ext_v3_r2.src.mt1_htf_bridge import (  # noqa: E402
    build_htf_anchor_cache_from_streams,
    eval_dynamic_htf_bridge,
)
from work.evo_d13_mt1_ext_v3_r2.src.mt1_stream_loader import (  # noqa: E402
    ObsBlockStream,
    build_obs_block_stream,
)
from work.evo_d13_mt1_ext_v3_u25.src.u25_binding_and_loader import (  # noqa: E402
    U25_TICK_SIZES,
    _read_u25_raw_parquet,
)


# ---------------------------------------------------------------------------
# Minimal Verbatim V2.3 Stage 2 & Stage 3 Reference Simulator for Exact Tests
# ---------------------------------------------------------------------------


def _run_v23_single_side_reference(
    open_int: np.ndarray,
    high_int: np.ndarray,
    low_int: np.ndarray,
    close_int: np.ndarray,
    tick_int: int,
    direction: int,
) -> Dict[str, object]:
    """Verbatim single-block V2.3 Stage-2 11-MA + Stage-3 55-pair & coil kernel for unit tests."""
    n = int(close_int.shape[0])
    s_int = int(direction)

    tr = np.zeros(n, dtype=np.int64)
    tr[0] = max(int(high_int[0] - low_int[0]), tick_int)
    for i in range(1, n):
        hl = int(high_int[i] - low_int[i])
        hc = abs(int(high_int[i] - close_int[i - 1]))
        lc = abs(int(low_int[i] - close_int[i - 1]))
        tr[i] = max(hl, hc, lc)

    pref_tr = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(tr, out=pref_tr[1:])
    atr60 = np.empty(n, dtype=np.float64)
    for i in range(n):
        w = min(60, i + 1)
        raw_a = float(pref_tr[i + 1] - pref_tr[i + 1 - w]) / float(w)
        atr60[i] = max(raw_a, float(tick_int))

    pref_c = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(close_int, out=pref_c[1:])

    b_cond = np.zeros(n, dtype=bool)
    if n >= 2:
        b_cond[1:] = ((s_int * (close_int[1:] - close_int[:-1])) > 0) | (
            (s_int * (close_int[1:] - open_int[1:])) > 0
        )

    l_act: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=np.int8) for p in MA_PERIODS_11}
    lam: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=bool) for p in MA_PERIODS_11}
    tau_act: Dict[int, np.ndarray] = {p: np.full(n, -1, dtype=np.int64) for p in MA_PERIODS_11}
    tau_weak: Dict[int, np.ndarray] = {p: np.full(n, -1, dtype=np.int64) for p in MA_PERIODS_11}
    i_act: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in MA_PERIODS_11}
    vel: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in MA_PERIODS_11}
    z_vel: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in MA_PERIODS_11}
    z_curv: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in MA_PERIODS_11}
    dist_c: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in MA_PERIODS_11}
    vel_rdy: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=bool) for p in MA_PERIODS_11}

    for p in MA_PERIODS_11:
        pf = float(p)
        j_dist = max(p - 1, 60)
        if n > j_dist:
            sum_d = pref_c[j_dist + 1 : n + 1] - pref_c[j_dist + 1 - p : n + 1 - p]
            dc_num = s_int * (p * close_int[j_dist:n] - sum_d)
            dist_c[p][j_dist:n] = dc_num.astype(np.float64) / (pf * atr60[j_dist:n])

        j_vel = max(p, 60)
        if n > j_vel:
            vel_rdy[p][j_vel:n] = True
            c_cur = close_int[j_vel:n]
            c_old = close_int[j_vel - p : n - p]
            sum_prev = pref_c[j_vel:n] - pref_c[j_vel - p : n - p]
            num_act = s_int * (p * c_cur - sum_prev)
            num_vel = s_int * (c_cur - c_old)

            i_act_v = num_act.astype(np.float64) / (pf * pf * atr60[j_vel:n])
            vel_v = num_vel.astype(np.float64) / (pf * atr60[j_vel:n])
            i_act[p][j_vel:n] = i_act_v
            vel[p][j_vel:n] = vel_v
            z_vel[p][j_vel:n] = (pf * vel_v) / math.sqrt(pf)

            m_len = n - j_vel
            if num_vel[0] > 0 and num_act[0] > 0:
                lc, lmc, tac = 1, True, j_vel
            else:
                lc, lmc, tac = 0, False, -1
            twc = -1
            l_act[p][j_vel] = lc
            lam[p][j_vel] = lmc
            tau_act[p][j_vel] = tac
            tau_weak[p][j_vel] = twc

            for off in range(1, m_len):
                oj = j_vel + off
                if lc == 0:
                    if num_vel[off] > 0 and num_act[off] > 0 and b_cond[oj]:
                        lc = 1
                        tac = oj
                else:
                    if num_vel[off] >= 0 and num_act[off] > 0:
                        lc = 1
                    else:
                        lc = 0
                        lmc = False
                        twc = oj
                l_act[p][oj] = lc
                lam[p][oj] = lmc
                tau_act[p][oj] = tac
                tau_weak[p][oj] = twc

        k = max(1, p // 2)
        j_curv = max(p + k, 60)
        if n > j_curv:
            num_curv = s_int * (
                (close_int[j_curv:n] - close_int[j_curv - k : n - k])
                - (close_int[j_curv - p : n - p] - close_int[j_curv - p - k : n - p - k])
            )
            z_curv[p][j_curv:n] = num_curv.astype(np.float64) / (
                math.sqrt(2.0 * float(k)) * atr60[j_curv:n]
            )

    n_pairs = len(ALL_MA_PAIRS_55)
    st55 = np.full((n_pairs, n), STATE_NOT_READY, dtype=np.int8)
    gap55 = np.full((n_pairs, n), np.nan, dtype=np.float64)
    tb55 = np.full((n_pairs, n), -1, dtype=np.int64)

    for p_idx, (pa, pb) in enumerate(ALL_MA_PAIRS_55):
        j_rdy = max(pb, 60)
        if n <= j_rdy:
            continue
        sum_a = pref_c[j_rdy + 1 : n + 1] - pref_c[j_rdy + 1 - pa : n + 1 - pa]
        sum_b = pref_c[j_rdy + 1 : n + 1] - pref_c[j_rdy + 1 - pb : n + 1 - pb]
        g_num = s_int * (pb * sum_a - pa * sum_b)
        gap55[p_idx, j_rdy:n] = g_num.astype(np.float64) / (float(pa) * float(pb) * atr60[j_rdy:n])

        tau_mech = 0.5 * float(pb - pa)
        tb = -1
        for off in range(n - j_rdy):
            oj = j_rdy + off
            if g_num[off] <= 0:
                tb = oj
                st55[p_idx, oj] = STATE_BROKEN_OR_OPPOSITE
                tb55[p_idx, oj] = tb
                continue
            tb55[p_idx, oj] = tb
            la_i = int(l_act[pa][oj])
            lb_i = int(l_act[pb][oj])
            taa_i = int(tau_act[pa][oj])
            tab_i = int(tau_act[pb][oj])
            tau_joint = tab_i if tab_i >= (tb + 1) else (tb + 1)
            b_cruise = (lb_i == 1) and ((oj - tau_joint) >= tau_mech)
            if b_cruise:
                if la_i == 1 and taa_i <= tau_joint:
                    st55[p_idx, oj] = STATE_STEADY_CRUISE_AB
                elif la_i == 0:
                    st55[p_idx, oj] = STATE_PULLBACK_IN_CRUISE_AB
                else:
                    st55[p_idx, oj] = STATE_S_RELAY_AB
            else:
                if lb_i == 0:
                    st55[p_idx, oj] = STATE_RIGHT_CENSORED_B
                elif la_i == 1 and taa_i < tab_i:
                    st55[p_idx, oj] = STATE_ORDERED_AB
                elif la_i == 1 and taa_i == tab_i:
                    st55[p_idx, oj] = STATE_SIMULTANEOUS_AB
                else:
                    st55[p_idx, oj] = STATE_TRUE_REVERSED_BA

    def _coil(q_tuple: Tuple[int, ...]) -> np.ndarray:
        out_c = np.full(n, np.nan, dtype=np.float64)
        q_max = q_tuple[-1]
        lo = q_max - 1
        if n <= lo:
            return out_c
        m_p = len(q_tuple) - 1
        acc = np.zeros(n - lo, dtype=np.float64)
        for k_i in range(m_p):
            qa, qb = q_tuple[k_i], q_tuple[k_i + 1]
            sc = float(qa) * float(qb) * math.sqrt(phi_spread_var(qa, qb))
            sa = pref_c[lo + 1 : n + 1] - pref_c[lo + 1 - qa : n + 1 - qa]
            sb = pref_c[lo + 1 : n + 1] - pref_c[lo + 1 - qb : n + 1 - qb]
            acc += np.abs(qb * sa - qa * sb).astype(np.float64) / (sc * atr60[lo:n])
        out_c[lo:n] = acc / float(m_p)
        return out_c

    return {
        "atr60": atr60,
        "pref_c": pref_c,
        "l_act": l_act,
        "lam": lam,
        "tau_act": tau_act,
        "i_act": i_act,
        "vel": vel,
        "z_vel": z_vel,
        "z_curv": z_curv,
        "dist_c": dist_c,
        "vel_rdy": vel_rdy,
        "st55": st55,
        "gap55": gap55,
        "tb55": tb55,
        "coil_in": _coil((5, 10, 20)),
        "coil_out": _coil((10, 20, 35, 60)),
    }


def _snapshot_at(ref: Dict[str, object], j: int) -> SideBarConductionSnapshot:
    cin = ref["coil_in"]
    cout = ref["coil_out"]
    lo = max(0, j - 12)
    cin_seg = cin[lo : j + 1]
    cout_seg = cout[lo : j + 1]
    cin_fin = cin_seg[np.isfinite(cin_seg)]
    cout_fin = cout_seg[np.isfinite(cout_seg)]
    return SideBarConductionSnapshot(
        obs_j=j,
        l_act={p: int(ref["l_act"][p][j]) for p in MA_PERIODS_11},
        i_act={p: float(ref["i_act"][p][j]) for p in MA_PERIODS_11},
        z_vel={p: float(ref["z_vel"][p][j]) for p in MA_PERIODS_11},
        z_curv={p: float(ref["z_curv"][p][j]) for p in MA_PERIODS_11},
        laminar_from_ready={p: bool(ref["lam"][p][j]) for p in MA_PERIODS_11},
        tau_act={p: int(ref["tau_act"][p][j]) for p in MA_PERIODS_11},
        state_code_55=ref["st55"][:, j],
        gap_g_55=ref["gap55"][:, j],
        tau_break_55=ref["tb55"][:, j],
        coil_inner_cur=float(cin[j]),
        coil_inner_min12=float(np.min(cin_fin)) if cin_fin.size > 0 else np.nan,
        coil_outer_cur=float(cout[j]),
        coil_outer_min12=float(np.min(cout_fin)) if cout_fin.size > 0 else np.nan,
    )


# ---------------------------------------------------------------------------
# Test 1: Exact S-0868 + S-0869 (Revision 2) Clock & Double-Band Reproduction
# ---------------------------------------------------------------------------


def test_s0868_s0869_rev2_exact_geometry() -> None:
    """Verify exact S-0868 + S-0869 (rev 2) readings at t* = 13:30 and late cruise t* + 25."""
    obs_j_star = 200
    atr = 25.13
    smas = {
        3: 15318.00,
        5: 15329.20,
        10: 15336.59,
        20: 15338.35,
        35: 15364.66,
        50: 15356.72,
        60: 15367.10,
        120: 15419.54,
        168: 15415.33,
        300: 15450.00,
        600: 15490.00,
    }
    tau_act = {
        3: 200,
        5: 197,
        10: 200,
        20: 185,
        35: 198,
        50: 172,
        60: 165,
        120: 160,
        168: 158,
        300: 140,
        600: 120,
    }
    l_act = {p: 1 for p in MA_PERIODS_11}
    i_act = {p: (smas[p] - 15291.0) / (float(p) * atr) for p in MA_PERIODS_11}
    z_vel = {p: 0.85 for p in MA_PERIODS_11}
    z_curv = {p: 0.60 for p in MA_PERIODS_11}
    lam = {p: False for p in MA_PERIODS_11}

    st55 = np.full(55, STATE_STEADY_CRUISE_AB, dtype=np.int8)
    gap55 = np.zeros(55, dtype=np.float64)
    tb55 = np.full(55, -1, dtype=np.int64)

    for idx, (pa, pb) in enumerate(ALL_MA_PAIRS_55):
        g = (smas[pb] - smas[pa]) / atr  # short direction s = -1: -(SMA_a - SMA_b)/ATR
        gap55[idx] = g
        if g <= 0.0:
            st55[idx] = STATE_BROKEN_OR_OPPOSITE
            tb55[idx] = obs_j_star

    st55[PAIR55_TO_IDX[(5, 10)]] = STATE_ORDERED_AB
    st55[PAIR55_TO_IDX[(10, 20)]] = STATE_S_RELAY_AB
    st55[PAIR55_TO_IDX[(5, 20)]] = STATE_S_RELAY_AB
    st55[PAIR55_TO_IDX[(20, 35)]] = STATE_ORDERED_AB
    st55[PAIR55_TO_IDX[(20, 60)]] = STATE_S_RELAY_AB
    st55[PAIR55_TO_IDX[(35, 60)]] = STATE_S_RELAY_AB
    st55[PAIR55_TO_IDX[(50, 60)]] = STATE_STEADY_CRUISE_AB
    assert st55[PAIR55_TO_IDX[(35, 50)]] == STATE_BROKEN_OR_OPPOSITE
    assert st55[PAIR55_TO_IDX[(120, 168)]] == STATE_BROKEN_OR_OPPOSITE
    idx_20_50 = PAIR55_TO_IDX[(20, 50)]
    st55[idx_20_50] = STATE_TRUE_REVERSED_BA
    tb55[idx_20_50] = 194

    for pa in (20, 35, 50, 60):
        for pb in (120, 168):
            if (pa, pb) in PAIR55_TO_IDX:
                st55[PAIR55_TO_IDX[(pa, pb)]] = STATE_S_RELAY_AB if pa in (20, 35) else STATE_ORDERED_AB

    snap_star = SideBarConductionSnapshot(
        obs_j=obs_j_star,
        l_act=l_act,
        i_act=i_act,
        z_vel=z_vel,
        z_curv=z_curv,
        laminar_from_ready=lam,
        tau_act=tau_act,
        state_code_55=st55,
        gap_g_55=gap55,
        tau_break_55=tb55,
        coil_inner_cur=0.691,
        coil_inner_min12=0.086,
        coil_outer_cur=0.512,
        coil_outer_min12=0.273,
    )

    f2_legacy = extract_f2_pair55_features_at_bar(snap_star, mode="v1_wo2_initial")
    f2_fixed = extract_f2_pair55_features_at_bar(snap_star, mode="v2_nested_exact")

    rec_20_50_legacy = compute_reclaim_score_at_bar(
        pa=20, pb=50, obs_j=200, l_act_a=1, l_act_b=1, i_act_a=i_act[20],
        gap_g_ab=float(gap55[idx_20_50]), tau_act_a=185, tau_act_b=172, tau_break_ab=194,
        mode="v1_wo2_initial",
    )
    rec_20_50_fixed = compute_reclaim_score_at_bar(
        pa=20, pb=50, obs_j=200, l_act_a=1, l_act_b=1, i_act_a=i_act[20],
        gap_g_ab=float(gap55[idx_20_50]), tau_act_a=185, tau_act_b=172, tau_break_ab=194,
        mode="v2_nested_exact",
    )
    assert rec_20_50_legacy == 0.0, f"Expected legacy bug 0.0, got {rec_20_50_legacy}"
    assert abs(rec_20_50_fixed - math.exp(-5.0 / 15.0)) < 1e-12
    assert float(f2_legacy["p55_reclaim_max"]) == 0.0
    assert float(f2_legacy["p55_true_rev_unreclaimed_frac"]) > 0.0
    assert float(f2_fixed["p55_reclaim_max"]) > 0.71
    assert float(f2_fixed["p55_true_rev_unreclaimed_frac"]) == 0.0

    gap55_late = np.array(
        [2.6 * phi_spread_sd(pa, pb) for pa, pb in ALL_MA_PAIRS_55], dtype=np.float64
    )
    st55_late = np.full(55, STATE_STEADY_CRUISE_AB, dtype=np.int8)
    st55_late[PAIR55_TO_IDX[(5, 20)]] = STATE_S_RELAY_AB
    tau_act_late = dict(tau_act)
    tau_act_late[5] = 225

    snap_late = SideBarConductionSnapshot(
        obs_j=225,
        l_act=l_act,
        i_act=i_act,
        z_vel=z_vel,
        z_curv=z_curv,
        laminar_from_ready=lam,
        tau_act=tau_act_late,
        state_code_55=st55_late,
        gap_g_55=gap55_late,
        tau_break_55=np.full(55, -1, dtype=np.int64),
        coil_inner_cur=1.95,
        coil_inner_min12=1.40,
        coil_outer_cur=2.60,
        coil_outer_min12=2.10,
    )
    f2_late_legacy = extract_f2_pair55_features_at_bar(snap_late, mode="v1_wo2_initial")
    f2_late_fixed = extract_f2_pair55_features_at_bar(snap_late, mode="v2_nested_exact")

    assert float(f2_late_legacy["p55_hinge_nested_max"]) > 0.99
    assert float(f2_fixed["p55_hinge_nested_max"]) > 0.60
    assert float(f2_late_fixed["p55_hinge_nested_max"]) < 0.05
    assert int(f2_fixed["p55_hinge_active_count"]) >= 3


# ---------------------------------------------------------------------------
# Test 2 & 3: Gate 1 (Future-Tamper == 0.0) & Gate 2 (Mirror-Symmetry <= 1e-13)
# ---------------------------------------------------------------------------


def _synth_ohlc_int(rng: np.random.Generator, n: int, tick_int: int = 500) -> Tuple[np.ndarray, ...]:
    steps = rng.integers(-12, 13, size=n) * tick_int
    t = np.arange(n, dtype=np.float64)
    wave = np.round((40.0 * np.sin(t / 9.0) - 0.8 * t)) * tick_int
    c = 1500000 + np.cumsum(steps) + wave.astype(np.int64)
    o = np.empty(n, dtype=np.int64)
    o[0] = c[0] + tick_int
    o[1:] = c[:-1] + rng.integers(-3, 4, size=n - 1) * tick_int
    sp_hi = rng.integers(0, 10, size=n) * tick_int
    sp_lo = rng.integers(0, 10, size=n) * tick_int
    h = np.maximum(o, c) + sp_hi
    l = np.minimum(o, c) - sp_lo
    return o, h, l, c


def _extract_full_vector_at_j(
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, tick_int: int, j: int, sd: int
) -> np.ndarray:
    ref = _run_v23_single_side_reference(o, h, l, c, tick_int, sd)
    snap = _snapshot_at(ref, j)
    f2 = extract_f2_pair55_features_at_bar(snap, mode="v2_nested_exact")

    dc_map = {p: float(ref["dist_c"][p][j]) if np.isfinite(ref["dist_c"][p][j]) else 0.0 for p in MA_PERIODS_11}
    vl_map = {p: float(ref["vel"][p][j]) if np.isfinite(ref["vel"][p][j]) else 0.0 for p in MA_PERIODS_11}
    ia_map = {p: float(ref["i_act"][p][j]) if np.isfinite(ref["i_act"][p][j]) else 0.0 for p in MA_PERIODS_11}
    vr_map = {p: bool(ref["vel_rdy"][p][j]) for p in MA_PERIODS_11}

    h1 = extract_htf_level_8_from_primitives(
        p_tuple=HTF_STANDARD_TUPLE_5,
        dist_c_dir=dc_map,
        vel_dir=vl_map,
        i_act_dir=ia_map,
        vel_ready=vr_map,
        mode="v2_nested_exact",
    )
    h2 = extract_htf_level_8_from_primitives(
        p_tuple=HTF2_60M_WEEKLY_DILATED_TUPLE_5,
        dist_c_dir=dc_map,
        vel_dir=vl_map,
        i_act_dir=ia_map,
        vel_ready=vr_map,
        mode="v2_nested_exact",
    )
    sp_eff = causal_effective_fan_spread_atr(
        ref["pref_c"], j, 20, 60, sd, float(ref["atr60"][j])
    )
    vals = [float(v) for v in f2.values()] + list(h1) + list(h2) + [sp_eff]
    return np.asarray(vals, dtype=np.float64)


def _run_gate1_future_tamper_and_gate2_mirror_symmetry() -> Tuple[float, float]:
    rng = np.random.default_rng(20261225)
    max_tamper_diff = 0.0
    max_mirror_diff = 0.0
    tick_int = 500

    for trial in range(60):
        n = 260
        o, h, l, c = _synth_ohlc_int(rng, n, tick_int=tick_int)
        j = int(rng.integers(45, 225))
        sd = 1 if (trial % 2 == 0) else -1

        v_orig = _extract_full_vector_at_j(o, h, l, c, tick_int, j, sd)

        # Gate 1: Violently tamper every bar strictly after j (`k > j`)
        o_t, h_t, l_t, c_t = o.copy(), h.copy(), l.copy(), c.copy()
        o_t[j + 1 :] = o_t[j + 1 :] * 9 + 777777
        c_t[j + 1 :] = c_t[j + 1 :] * 11 - 555555
        h_t[j + 1 :] = np.maximum(o_t[j + 1 :], c_t[j + 1 :]) + 999999
        l_t[j + 1 :] = np.minimum(o_t[j + 1 :], c_t[j + 1 :]) - 888888

        v_tamp = _extract_full_vector_at_j(o_t, h_t, l_t, c_t, tick_int, j, sd)
        max_tamper_diff = max(max_tamper_diff, float(np.max(np.abs(v_orig - v_tamp))))

        # Gate 2: Exact int64 price reflection `(2M - O, 2M - L, 2M - H, 2M - C)` with `-sd`
        two_m = int(2 * (int(np.max(h)) + 1000 * tick_int))
        o_inv = two_m - o
        h_inv = two_m - l
        l_inv = two_m - h
        c_inv = two_m - c
        v_inv = _extract_full_vector_at_j(o_inv, h_inv, l_inv, c_inv, tick_int, j, -sd)
        max_mirror_diff = max(max_mirror_diff, float(np.max(np.abs(v_orig - v_inv))))

    assert max_tamper_diff == 0.0, f"Future tamper leak: {max_tamper_diff}"
    assert max_mirror_diff <= 1e-13, f"Mirror asymmetry: {max_mirror_diff}"
    return max_tamper_diff, max_mirror_diff


def test_gate1_future_tamper_and_gate2_mirror_symmetry() -> None:
    _run_gate1_future_tamper_and_gate2_mirror_symmetry()


# ---------------------------------------------------------------------------
# Test 4: Limit-Locked Flat Bars, Drop-Off Illusion & Full Rank Verification
# ---------------------------------------------------------------------------


def test_dropoff_illusion_limit_lock_and_rank() -> None:
    assert clean_dropoff_velocity(0.62, -0.45, mode="v1_wo2_initial") == 0.62
    assert clean_dropoff_velocity(0.62, -0.45, mode="v2_nested_exact") == 0.0
    assert clean_dropoff_velocity(0.62, +0.25, mode="v2_nested_exact") == 0.62

    flat = np.full(120, 1500000, dtype=np.int64)
    v_flat = _extract_full_vector_at_j(flat, flat, flat, flat, 500, 95, 1)
    assert not np.any(np.isnan(v_flat)), "NaN detected on limit-locked flat series"
    assert not np.any(np.isinf(v_flat)), "Inf detected on limit-locked flat series"

    rng = np.random.default_rng(42)
    mat_v1 = []
    mat_v2 = []
    for _ in range(40):
        dc = {p: float(rng.normal()) for p in MA_PERIODS_11}
        vl = {p: float(rng.normal()) for p in MA_PERIODS_11}
        ia = {p: float(rng.normal()) for p in MA_PERIODS_11}
        vr = {p: True for p in MA_PERIODS_11}
        mat_v1.append(
            extract_htf_level_8_from_primitives(
                p_tuple=HTF_STANDARD_TUPLE_5, dist_c_dir=dc, vel_dir=vl, i_act_dir=ia, vel_ready=vr, mode="v1_wo2_initial"
            )
        )
        mat_v2.append(
            extract_htf_level_8_from_primitives(
                p_tuple=HTF_STANDARD_TUPLE_5, dist_c_dir=dc, vel_dir=vl, i_act_dir=ia, vel_ready=vr, mode="v2_nested_exact"
            )
        )
    r1 = int(np.linalg.matrix_rank(np.asarray(mat_v1), tol=1e-10))
    r2 = int(np.linalg.matrix_rank(np.asarray(mat_v2), tol=1e-10))
    assert r1 == 7, f"Expected legacy rank deficiency 7/8, got {r1}"
    assert r2 == 8, f"Expected upgraded full rank 8/8, got {r2}"

    htf1_span_min = 240 * max(HTF_STANDARD_TUPLE_5)                # 240m * 60 = 14,400 min
    htf2_old_span_min = 225 * max(HTF_STANDARD_TUPLE_5)            # 225m * 60 = 13,500 min (< htf1!)
    htf2_new_span_min = 225 * max(HTF2_60M_WEEKLY_DILATED_TUPLE_5)  # 225m * 168 = 37,800 min (> 2.6x htf1!)
    assert htf2_old_span_min < htf1_span_min
    assert htf2_new_span_min > 2.5 * htf1_span_min


# ---------------------------------------------------------------------------
# Test 5: U25 Real `60m` Single-Contract Stream Integration (`60m -> (240m, 1d)`)
# ---------------------------------------------------------------------------


def _build_u25_stream_from_raw(
    symbol: str,
    contract_id: str,
    target_tf: str,
    ots5: np.ndarray,
    cts5: np.ndarray,
    op5: np.ndarray,
    hp5: np.ndarray,
    lp5: np.ndarray,
    cp5: np.ndarray,
    ots1d: np.ndarray,
    cts1d: np.ndarray,
    op1d: np.ndarray,
    hp1d: np.ndarray,
    lp1d: np.ndarray,
    cp1d: np.ndarray,
) -> ObsBlockStream:
    tk = U25_TICK_SIZES[symbol]
    if target_tf == "5m":
        return build_obs_block_stream(
            symbol=symbol,
            timeframe="5m",
            market_profile="CN_FUTURES",
            tick_size=tk,
            open_ts=ots5,
            close_ts=cts5,
            contract_id=[contract_id] * int(ots5.shape[0]),
            open_prices=op5,
            high_prices=hp5,
            low_prices=lp5,
            close_prices=cp5,
            origin=ORIGIN_NATIVE_5M,
            eta_max=ETA_MAX_DEFAULT,
            cutoff_mode="truncate",
        )
    if target_tf == "1d":
        return build_obs_block_stream(
            symbol=symbol,
            timeframe="1d",
            market_profile="CN_FUTURES",
            tick_size=tk,
            open_ts=ots1d,
            close_ts=cts1d,
            contract_id=[contract_id] * int(ots1d.shape[0]),
            open_prices=op1d,
            high_prices=hp1d,
            low_prices=lp1d,
            close_prices=cp1d,
            origin=ORIGIN_NATIVE_1D,
            eta_max=ETA_MAX_DEFAULT,
            cutoff_mode="truncate",
        )

    agg = aggregate_5m_to_canonical_session_bars(
        symbol=symbol,
        source_timeframe="5m",
        target_timeframe=target_tf,
        open_ts=ots5,
        close_ts=cts5,
        contract_id=[contract_id] * int(ots5.shape[0]),
        open_prices=op5,
        high_prices=hp5,
        low_prices=lp5,
        close_prices=cp5,
        cutoff_mode="truncate",
        suppress_carry_flat=True,
        market_profile="CN_FUTURES",
    )
    return build_obs_block_stream(
        symbol=symbol,
        timeframe=target_tf,
        market_profile="CN_FUTURES",
        tick_size=tk,
        open_ts=agg.open_ts,
        close_ts=agg.close_ts,
        contract_id=agg.contract_id,
        open_int=agg.open_int,
        high_int=agg.high_int,
        low_int=agg.low_int,
        close_int=agg.close_int,
        upstream_gap_break=agg.upstream_gap_break,
        bar_minutes=agg.bar_minutes,
        bar_fill_ratio=agg.bar_fill_ratio,
        origin=ORIGIN_CANONICAL_SESSION_FROM_5M,
        eta_max=ETA_MAX_DEFAULT,
        cutoff_mode="reject",
    )


def _invert_stream_exact_int64(st: ObsBlockStream, m_pivot_int: int) -> ObsBlockStream:
    two_m = int(2 * m_pivot_int)
    inv_o = two_m - st.open_int
    inv_h = two_m - st.low_int
    inv_l = two_m - st.high_int
    inv_c = two_m - st.close_int
    ugb = np.array([g == "DATA_GAP_OR_ROLL" for g in st.gap_class], dtype=bool)
    if ugb.size > 0:
        ugb[0] = False
    return build_obs_block_stream(
        symbol=st.symbol,
        timeframe=st.timeframe,
        market_profile=st.market_profile,
        tick_size=st.tick_size,
        open_ts=st.open_ts.copy(),
        close_ts=st.close_ts.copy(),
        contract_id=list(st.contract_id),
        open_int=inv_o,
        high_int=inv_h,
        low_int=inv_l,
        close_int=inv_c,
        upstream_gap_break=ugb,
        bar_minutes=st.bar_minutes.copy(),
        bar_fill_ratio=st.bar_fill_ratio.copy(),
        origin=st.origin,
        eta_max=st.eta_max,
        cutoff_mode="reject",
    )


def _max_row_diff_197(r_a: Dict[str, Any], r_b: Dict[str, Any]) -> Tuple[float, int, int]:
    max_diff = 0.0
    ib_diffs = 0
    nan_diffs = 0
    for col in ALL_197_FEATURE_COLS:
        va, vb = r_a[col], r_b[col]
        if isinstance(va, (bool, np.bool_, int, np.int8, np.integer)):
            if int(va) != int(vb):
                ib_diffs += 1
                max_diff = max(max_diff, 1.0)
        else:
            fa, fb = float(va), float(vb)
            na, nb = math.isnan(fa), math.isnan(fb)
            if na != nb:
                nan_diffs += 1
                max_diff = max(max_diff, 1.0)
            elif not na:
                max_diff = max(max_diff, abs(fa - fb))
    return max_diff, ib_diffs, nan_diffs


def _run_u25_real_60m_contract_stream_integration() -> Tuple[float, float]:
    """End-to-end zero-trust integration test on real PRE20 U25 `60m` contract streams."""
    # Gate 3: 197-column schema & whitelist verification
    assert len(ALL_197_FEATURE_COLS) == 197
    assert "htf1_gap_fast_mid_z" in F3_HTF_COLS
    assert "htf2_gap_fast_mid_z" in F3_HTF_COLS
    assert "htf1_c_minus_ma60_atr" not in ALL_197_FEATURE_COLS
    assert "htf2_c_minus_ma60_atr" not in ALL_197_FEATURE_COLS

    v8_audit_cols = {c["name"] for c in PUBLIC_SPECS_192 if c["view"] == "V8_AUDIT_ONLY"}
    forbidden_substrings = (
        "open_ts", "close_ts", "entry_ts", "exit_ts", "obs_idx", "obs_block",
        "risk_ticks", "volume", "open_interest", "symbol", "contract_id",
        "strategy_tag", "timeframe", "y_garbage", "y_fattail", "net_2t_r",
        "gross_r", "mfe_alive", "_5m", "_10m", "_15m", "_30m", "_60m", "_120m", "_240m", "_1d",
    )
    for col in ALL_197_FEATURE_COLS:
        assert col not in v8_audit_cols, f"V8_AUDIT_ONLY leak: {col}"
        cl = col.lower()
        assert not any(tok in cl for tok in forbidden_substrings), f"Forbidden substring in {col}"
        assert cl not in ("oi", "tf", "side", "direction", "year"), f"Forbidden exact token {col}"

    rcfg = RailQuantileConfig(c_open=0.25, beta=0.50, z_hover_max=1.50, z_max=3.50)
    rng = np.random.default_rng(20261225)
    htf1_tf, htf2_tf = HTF_PYRAMID_MAP["60m"]
    assert (htf1_tf, htf2_tf) == ("240m", "1d")

    max_tamper_diff = 0.0
    max_mirror_diff = 0.0
    dilated_ready168_verified = False

    # Test both:
    # 1) SHFE.au1712 (202 PRE20 1d bars -> exercises full running_ready[168]==True on dilated 1d bridge + future bars left)
    # 2) DCE.jd1805 (225m/day daytime-only U25 contract -> exercises daytime-only 60m->(240m,1d) dilation & early fallback)
    contracts = [
        ("SHFE.au", "SHFE.au1712", "SHFE_au1712"),
        ("DCE.jd", "DCE.jd1805", "DCE_jd1805"),
    ]
    for sym, cid, cdir_name in contracts:
        tk = U25_TICK_SIZES[sym]
        rk_pts = 20.0 * tk
        cdir = REPO_ROOT / TQ_CONTRACTS_ROOT_REL / sym.replace(".", "_") / cdir_name
        ots5, cts5, op5, hp5, lp5, cp5 = _read_u25_raw_parquet(sym, cdir, "5m")
        m5, _ = enforce_pre20_cutoff(cts5, mode="truncate", source_label="5m")
        ots1, cts1, op1, hp1, lp1, cp1 = _read_u25_raw_parquet(sym, cdir, "1d")
        m1, _ = enforce_pre20_cutoff(cts1, mode="truncate", source_label="1d")
        ots5, cts5, op5, hp5, lp5, cp5 = ots5[m5], cts5[m5], op5[m5], hp5[m5], lp5[m5], cp5[m5]
        ots1, cts1, op1, hp1, lp1, cp1 = ots1[m1], cts1[m1], op1[m1], hp1[m1], lp1[m1], cp1[m1]
        assert int(cts5.max()) < PRE20_CUTOFF_TS and int(cts1.max()) < PRE20_CUTOFF_TS

        st_60 = _build_u25_stream_from_raw(sym, cid, "60m", ots5, cts5, op5, hp5, lp5, cp5, ots1, cts1, op1, hp1, lp1, cp1)
        st_240 = _build_u25_stream_from_raw(sym, cid, "240m", ots5, cts5, op5, hp5, lp5, cp5, ots1, cts1, op1, hp1, lp1, cp1)
        st_1d = _build_u25_stream_from_raw(sym, cid, "1d", ots5, cts5, op5, hp5, lp5, cp5, ots1, cts1, op1, hp1, lp1, cp1)
        anc_240 = build_htf_anchor_cache_from_streams("240m", [st_240], periods=MA_PERIODS_11)
        anc_1d = build_htf_anchor_cache_from_streams("1d", [st_1d], periods=MA_PERIODS_11)

        # Pick 2 interior probe bars per contract (early warmup + mature interior with future 5m & 1d bars remaining)
        j_early = min(75, st_60.n_bars // 3)
        j_mature = int(st_60.n_bars * 0.88)
        for j_probe, sd in ((j_early, 1), (j_mature, -1)):
            t_cut = int(st_60.close_ts[j_probe])
            assert np.any(cts5 > t_cut) and np.any(cts1 > t_cut), "Need strictly future 5m and 1d bars for Gate 1"

            req = [{"sample_hash_id": f"{cid}_{j_probe}", "close_ts": t_cut, "side": sd, "tick_size": tk, "risk_points": rk_pts}]
            rows_v2, seq_v2, vlen_v2 = extract_all_features_for_contract_requests(
                st_60, req, htf1_anchor=anc_240, htf2_anchor=anc_1d, rail_cfg_10_20=rcfg, kernel_mode="v2_nested_exact"
            )
            rows_v1, _, _ = extract_all_features_for_contract_requests(
                st_60, req, htf1_anchor=anc_240, htf2_anchor=anc_1d, rail_cfg_10_20=rcfg, kernel_mode="v1_wo2_initial"
            )
            r_v2 = rows_v2[0]
            r_v1 = rows_v1[0]

            # Verify 198 output columns (`sample_hash_id` + 197 features), allowed dtypes, 0 Inf, 0 NaN in ENGINEERED_48 + seq64
            assert list(r_v2.keys()) == ["sample_hash_id"] + list(ALL_197_FEATURE_COLS)
            assert list(r_v1.keys()) == ["sample_hash_id"] + list(ALL_197_FEATURE_COLS)
            assert seq_v2.shape == (1, 64, 6) and seq_v2.dtype == np.float32
            assert vlen_v2.shape == (1,) and int(vlen_v2[0]) >= 1
            assert not np.any(np.isnan(seq_v2)) and not np.any(np.isinf(seq_v2))
            for col in ALL_197_FEATURE_COLS:
                val = r_v2[col]
                assert isinstance(val, (bool, np.bool_, np.int8, np.float32, float, int)), f"Bad type on {col}: {type(val)}"
                if not isinstance(val, (bool, np.bool_, np.int8, int)):
                    assert not math.isinf(float(val)), f"Inf detected on {col}"
            for col in ENGINEERED_48_COLS:
                assert not math.isnan(float(r_v2[col])), f"NaN in engineered column {col}"

            # Directly verify 60m -> 1d dilated period tuple (20, 35, 60, 120, 168) on mature SHFE.au1712 bar
            br2_dil = eval_dynamic_htf_bridge(st_60, [anc_1d], periods=HTF2_60M_WEEKLY_DILATED_TUPLE_5).level("1d")
            if bool(br2_dil.running_ready[168][j_probe]):
                dilated_ready168_verified = True
                dc20_d = float(sd) * float(br2_dil.dist_c_run[20][j_probe])
                dc60_d = float(sd) * float(br2_dil.dist_c_run[60][j_probe])
                dc168_d = float(sd) * float(br2_dil.dist_c_run[168][j_probe])
                exp_slot1 = np.float32(dc60_d)
                exp_slot2 = np.float32((dc60_d - dc20_d) / phi_spread_sd(20, 60))
                exp_gap_3_5 = np.float32(dc168_d - dc60_d)
                assert abs(float(r_v2["htf2_c_minus_ma20_atr"]) - float(exp_slot1)) <= 1e-6
                assert abs(float(r_v2["htf2_gap_fast_mid_z"]) - float(exp_slot2)) <= 1e-6
                assert abs(float(r_v2["htf2_gap_20_60_atr"]) - float(exp_gap_3_5)) <= 1e-6
                assert abs(float(r_v2["htf2_c_minus_ma20_atr"]) - float(r_v1["htf2_c_minus_ma20_atr"])) > 1e-4

            # Gate 1: Violently tamper future 5m and 1d bars strictly after t_cut (`close_ts > t_cut`)
            op5_t, hp5_t, lp5_t, cp5_t = op5.copy(), hp5.copy(), lp5.copy(), cp5.copy()
            fut5 = cts5 > t_cut
            n_f5 = int(np.sum(fut5))
            mult5 = rng.uniform(4.0, 17.0, size=n_f5)
            shift5 = rng.uniform(200.0, 4000.0, size=n_f5)
            base5 = op5_t[fut5] * mult5 + shift5
            sp5 = np.abs(hp5_t[fut5] - lp5_t[fut5]) * mult5 + tk * 13.0
            lp5_t[fut5] = np.maximum(tk * 5.0, base5 - 0.5 * sp5)
            hp5_t[fut5] = base5 + 0.8 * sp5
            op5_t[fut5] = lp5_t[fut5] + 0.25 * (hp5_t[fut5] - lp5_t[fut5])
            cp5_t[fut5] = lp5_t[fut5] + 0.75 * (hp5_t[fut5] - lp5_t[fut5])

            op1_t, hp1_t, lp1_t, cp1_t = op1.copy(), hp1.copy(), lp1.copy(), cp1.copy()
            fut1 = cts1 > t_cut
            n_f1 = int(np.sum(fut1))
            mult1 = rng.uniform(5.0, 21.0, size=n_f1)
            shift1 = rng.uniform(300.0, 6000.0, size=n_f1)
            base1 = op1_t[fut1] * mult1 + shift1
            sp1 = np.abs(hp1_t[fut1] - lp1_t[fut1]) * mult1 + tk * 19.0
            lp1_t[fut1] = np.maximum(tk * 5.0, base1 - 0.5 * sp1)
            hp1_t[fut1] = base1 + 0.8 * sp1
            op1_t[fut1] = lp1_t[fut1] + 0.2 * (hp1_t[fut1] - lp1_t[fut1])
            cp1_t[fut1] = lp1_t[fut1] + 0.8 * (hp1_t[fut1] - lp1_t[fut1])

            st_60_t = _build_u25_stream_from_raw(sym, cid, "60m", ots5, cts5, op5_t, hp5_t, lp5_t, cp5_t, ots1, cts1, op1_t, hp1_t, lp1_t, cp1_t)
            st_240_t = _build_u25_stream_from_raw(sym, cid, "240m", ots5, cts5, op5_t, hp5_t, lp5_t, cp5_t, ots1, cts1, op1_t, hp1_t, lp1_t, cp1_t)
            st_1d_t = _build_u25_stream_from_raw(sym, cid, "1d", ots5, cts5, op5_t, hp5_t, lp5_t, cp5_t, ots1, cts1, op1_t, hp1_t, lp1_t, cp1_t)
            anc_240_t = build_htf_anchor_cache_from_streams("240m", [st_240_t], periods=MA_PERIODS_11)
            anc_1d_t = build_htf_anchor_cache_from_streams("1d", [st_1d_t], periods=MA_PERIODS_11)

            rows_t, seq_t, _ = extract_all_features_for_contract_requests(
                st_60_t, req, htf1_anchor=anc_240_t, htf2_anchor=anc_1d_t, rail_cfg_10_20=rcfg, kernel_mode="v2_nested_exact"
            )
            d_tamp, ib_tamp, nan_tamp = _max_row_diff_197(r_v2, rows_t[0])
            ds_tamp = float(np.max(np.abs(seq_v2[0] - seq_t[0])))
            assert ib_tamp == 0 and nan_tamp == 0
            max_tamper_diff = max(max_tamper_diff, d_tamp, ds_tamp)

            # Gate 2: Exact int64 reflection `(O,H,L,C) -> (2M-O, 2M-L, 2M-H, 2M-C)` across 60m + 240m + 1d
            m_pivot = max(int(np.max(st_60.high_int)), int(np.max(st_240.high_int)), int(np.max(st_1d.high_int))) + 1000 * int(st_60.tick_int_arr[0])
            st_60_inv = _invert_stream_exact_int64(st_60, m_pivot)
            st_240_inv = _invert_stream_exact_int64(st_240, m_pivot)
            st_1d_inv = _invert_stream_exact_int64(st_1d, m_pivot)
            anc_240_inv = build_htf_anchor_cache_from_streams("240m", [st_240_inv], periods=MA_PERIODS_11)
            anc_1d_inv = build_htf_anchor_cache_from_streams("1d", [st_1d_inv], periods=MA_PERIODS_11)

            req_inv = [{"sample_hash_id": f"{cid}_{j_probe}_inv", "close_ts": t_cut, "side": -sd, "tick_size": tk, "risk_points": rk_pts}]
            rows_inv, seq_inv, _ = extract_all_features_for_contract_requests(
                st_60_inv, req_inv, htf1_anchor=anc_240_inv, htf2_anchor=anc_1d_inv, rail_cfg_10_20=rcfg, kernel_mode="v2_nested_exact"
            )
            d_mir, ib_mir, nan_mir = _max_row_diff_197(r_v2, rows_inv[0])
            ds_mir = float(np.max(np.abs(seq_v2[0] - seq_inv[0])))
            assert ib_mir == 0 and nan_mir == 0
            max_mirror_diff = max(max_mirror_diff, d_mir, ds_mir)

    assert dilated_ready168_verified, "Expected mature 1d bar to exercise running_ready[168] == True"
    assert max_tamper_diff == 0.0, f"U25 60m Future-Tamper diff: {max_tamper_diff}"
    assert max_mirror_diff <= 1e-11, f"U25 60m Mirror-Symmetry diff: {max_mirror_diff}"
    return max_tamper_diff, max_mirror_diff


def test_u25_real_60m_contract_stream_integration() -> None:
    _run_u25_real_60m_contract_stream_integration()


def main() -> int:
    test_s0868_s0869_rev2_exact_geometry()
    t_diff, m_diff = _run_gate1_future_tamper_and_gate2_mirror_symmetry()
    test_dropoff_illusion_limit_lock_and_rank()
    u25_t_diff, u25_m_diff = _run_u25_real_60m_contract_stream_integration()
    print(
        f"[ALL ZERO-TRUST SELF-TESTS PASSED] "
        f"S-0868/0869(rev2)=OK | Synth_Gate1_FutureTamper={t_diff:.1e} | "
        f"Synth_Gate2_MirrorSymmetry={m_diff:.1e} | Gate3_Rank8_LimitLock=OK | "
        f"U25_60m_DilatedBridge=OK | U25_Gate1_FutureTamper={u25_t_diff:.1e} | "
        f"U25_Gate2_MirrorSymmetry={u25_m_diff:.1e} | U25_Gate3_Whitelist197=OK"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
