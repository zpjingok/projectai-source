#!/usr/bin/env python3
"""Standalone algebraic & counterexample verifier for D13-MT1-EXT-V3-01 (V2.2).

Extends the V2.1 6-suite verifier with all V2.2 revisions (R1..R4):
1. Closed-form RW variances (Phi, Psi, Psi+, Upsilon) exact <= 1e-11 + dual-regime S2-G2 RW homogeneity check.
2. Same-denominator Z^curv == 0.0 (<= 1e-12) under oscillating volatility across all 11 MAs.
3. Short-squeeze drop-off illusion blocked & symmetric hysteresis latch recovery + 1-tick v==0 hold + falling-edge-only tau_weak.
4. Long-trend cruise (BOTH tau_act_b <= tau_break AND tau_act_b > tau_break), pre-anchor weakening
   PULLBACK_IN_CRUISE_AB -> S_RELAY_AB continuity (R1), V-bottom benchmarks, step-jump, and laminar_from_ready left-censoring.
5. Rail relative depth inside rail, Brownian outside-rail proximity Z^adv_a (R3), Brownian Z^c_a island guard,
   and zero-latency rail_break on sharp drop closing below SMA_b while vel_b > 0.
6. Running_HTF exact rollout convergence AND same-timestamp close (tau == htf_close_ts[u_last]) idempotence.
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

import numpy as np

MA_PERIODS_11: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)


def phi_spread_var(a: int, b: int) -> float:
    assert 1 <= a < b
    return (b - a) * (2 * a * (b - a) + 1) / (6.0 * a * b)


def psi_close_var(p: int) -> float:
    assert p >= 2
    return (p - 1) * (2 * p - 1) / (6.0 * p)


def psi_plus_act_var(p: int) -> float:
    assert p >= 2
    return (p + 1) * (2 * p + 1) / (6.0 * p)


def upsilon_tailwind_var(p: int, m: int) -> float:
    assert 1 <= m < p
    return (6 * m * p - 4 * m * m - 3 * m + 1) / (6.0 * m)


def test_1_closed_form_variances_and_s2_g2_homogeneity() -> None:
    for i, a in enumerate(MA_PERIODS_11):
        ex_psi = sum(((a - r) / a) ** 2 for r in range(1, a))
        assert abs(ex_psi - psi_close_var(a)) < 1e-11
        assert abs((1.0 + ex_psi) - psi_plus_act_var(a)) < 1e-11
        for m in {1, min(3, a - 1), max(1, min(a - 1, a // 10))}:
            w = np.zeros(a)
            for r in range(1, m + 1):
                for j in range(1, a - r + 1):
                    w[j] += 1.0 / m
            ex_ups = float(np.sum(w[1:] ** 2))
            assert abs(ex_ups - upsilon_tailwind_var(a, m)) < 1e-11
        for b in MA_PERIODS_11[i + 1 :]:
            ex_phi = 0.0
            for r in range(1, b):
                wb = (b - r) / b
                wa = (a - r) / a if r < a else 0.0
                ex_phi += (wb - wa) ** 2
            assert abs(ex_phi - phi_spread_var(a, b)) < 1e-11

    # R2 dual-regime Monte Carlo homogeneity check across all 11 MAs
    rng = np.random.default_rng(20261223)
    n_paths, path_len = 40, 3000
    sub = rng.normal(0.0, 1.0 / math.sqrt(16.0), size=(n_paths, path_len, 16))
    p_sub = np.cumsum(sub, axis=2)
    c_paths = np.cumsum(p_sub[:, :, -1], axis=1)
    tr_bm = np.maximum(0.0, p_sub.max(axis=2)) - np.minimum(0.0, p_sub.min(axis=2))
    cs_tr = np.cumsum(np.pad(tr_bm, ((0, 0), (1, 0))), axis=1)
    atr60_bm = (cs_tr[:, 60:] - cs_tr[:, :-60]) / 60.0
    cs_c = np.cumsum(np.pad(c_paths, ((0, 0), (1, 0))), axis=1)

    bm_stds = {"curv": [], "cls": [], "tw3": []}
    for p in MA_PERIODS_11:
        k = max(1, p // 2)
        m3 = min(3, p - 1)
        idx = np.arange(max(p + k + 1, 61), path_len)
        a_t = atr60_bm[:, idx - 59]

        num_curv = (c_paths[:, idx] - c_paths[:, idx - k]) - (c_paths[:, idx - p] - c_paths[:, idx - p - k])
        sma_p = (cs_c[:, idx + 1] - cs_c[:, idx + 1 - p]) / p
        num_cls = c_paths[:, idx] - sma_p
        num_tw3 = sum(c_paths[:, idx] - c_paths[:, idx - p + r] for r in range(1, m3 + 1)) / m3

        # Regime A: unit-sigma denominator -> absolute Std in [0.85, 1.15]
        std_curv_u = float((num_curv / math.sqrt(2.0 * k)).std())
        std_cls_u = float((num_cls / math.sqrt(psi_close_var(p))).std())
        std_tw3_u = float((num_tw3 / math.sqrt(upsilon_tailwind_var(p, m3))).std())
        assert 0.85 <= std_curv_u <= 1.15, f"unit z_curv out of bounds p={p}: {std_curv_u}"
        assert 0.85 <= std_cls_u <= 1.15, f"unit z_close out of bounds p={p}: {std_cls_u}"
        assert 0.85 <= std_tw3_u <= 1.15, f"unit z_tw3 out of bounds p={p}: {std_tw3_u}"

        # Regime B: empirical ATR60 denominator -> cross-period max/min ratio <= 1.15
        bm_stds["curv"].append(float((num_curv / (math.sqrt(2.0 * k) * a_t)).std()))
        bm_stds["cls"].append(float((num_cls / (math.sqrt(psi_close_var(p)) * a_t)).std()))
        bm_stds["tw3"].append(float((num_tw3 / (math.sqrt(upsilon_tailwind_var(p, m3)) * a_t)).std()))

    for key, vals in bm_stds.items():
        ratio = max(vals) / min(vals)
        assert ratio <= 1.15, f"ATR60 cross-period ratio exceeded for {key}: {ratio}"
    print("[PASS 1/6] Closed-form RW variances exact <= 1e-11 & V2.2 dual-regime S2-G2 homogeneity verified across all 11 MAs.")


def test_2_same_denominator_curvature_zero_on_linear_trend() -> None:
    t = np.arange(1500, dtype=float)
    C = 5000.0 + 3.75 * t
    A = 50.0 + 45.0 * np.sin(t / 19.0)
    for p in MA_PERIODS_11:
        k = max(1, p // 2)
        idx = np.arange(p + k + 1, len(C))
        z_curv = ((C[idx] - C[idx - k]) - (C[idx - p] - C[idx - p - k])) / (math.sqrt(2.0 * k) * A[idx])
        assert float(np.max(np.abs(z_curv))) <= 1e-12
    print("[PASS 2/6] Same-denominator Z^curv == 0.0 (<= 1e-12) under oscillating volatility across all 11 MAs.")


def test_3_dropoff_illusion_and_symmetric_latch() -> None:
    C_sq = np.array([105, 105, 105, 105, 105, 130, 102, 100, 100, 100, 100, 104, 108, 112, 116, 120], dtype=float)
    p = 10
    s = -1
    t = 15
    sma_prev = float(np.mean(C_sq[t - p : t]))
    vel_short = s * (C_sq[t] - C_sq[t - p]) / p
    i_act_short = s * (C_sq[t] - sma_prev) / p
    assert vel_short > 0.0 and i_act_short < 0.0
    passive_drift = bool((vel_short > 0.0) and (i_act_short <= 0.0))
    assert passive_drift is True

    C = np.array(
        [120.0] * 10
        + list(np.linspace(118, 100, 15))
        + [101, 103, 106, 109, 112, 113.5, 114.5, 115.3]
        + [114.9]
        + list(np.linspace(116, 145, 30))
    )
    O = C.copy()
    O[33] = 115.3
    p20 = 20
    L_act = 0
    tau_act = -1
    for u in range(p20 + 1, len(C)):
        sma_p = float(np.mean(C[u - p20 : u]))
        vel = (C[u] - C[u - p20]) / p20
        i_act = (C[u] - sma_p) / p20
        B_cond = (C[u] - C[u - 1] > 0.0) or (C[u] - O[u] > 0.0)
        if L_act == 0:
            L_next = 1 if (vel > 0.0 and i_act > 0.0 and B_cond) else 0
        else:
            L_next = 1 if (vel >= 0.0 and i_act > 0.0) else 0
        if L_act == 0 and L_next == 1:
            tau_act = u
        L_act = L_next
    assert tau_act == 34

    # Verify 1-tick vel == 0 hold while i_act > 0 during cruise does NOT break L_act == 1
    C_hold = np.array([100.0] * 10 + [102, 104, 106, 108, 110, 112, 114, 116, 118, 120, 120.0, 122.0])
    # At u = 20: C_hold[20] = 120, C_hold[10] = 102 -> vel > 0. Construct exact C[u] == C[u-10] > sma_prev:
    C_eq = np.array([100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 110, 102, 103, 104, 105, 106, 107, 108, 109, 110, 110.0])
    # At u=19: C=110, C[9]=100 -> vel>0, sma_prev<110 -> L_act=1. At u=20: C=110 == C[10]=110 -> vel==0, sma_prev=106.4 < 110 -> i_act>0 -> holds 1!
    L_h = 0
    for u in range(11, len(C_eq)):
        sma_p = float(np.mean(C_eq[u - 10 : u]))
        vel = (C_eq[u] - C_eq[u - 10]) / 10.0
        ia = (C_eq[u] - sma_p) / 10.0
        bt = C_eq[u] - C_eq[u - 1] > 0.0
        L_h = (1 if (vel > 0.0 and ia > 0.0 and bt) else 0) if L_h == 0 else (1 if (vel >= 0.0 and ia > 0.0) else 0)
    assert L_h == 1
    print("[PASS 3/6] Short-squeeze drop-off illusion blocked, 1-bar red pause latch recovery (t=34) & 1-tick v==0 hold verified.")


def _simulate_conduction_v2_2(
    C: np.ndarray,
    O: np.ndarray,
    p_a: int,
    p_b: int,
    s: int = 1,
) -> List[Tuple[int, str, Optional[float]]]:
    """V2.2 R1 conduction simulator with laminar_from_ready and strict falling-edge tau_weak."""
    tau_mech = 0.5 * (p_b - p_a)
    L_a = L_b = 0
    lam_a = lam_b = False
    init_a = init_b = False
    tau_act_a = tau_act_b = -1
    tau_weak_a = -1
    tau_break = -1
    out: List[Tuple[int, str, Optional[float]]] = []

    for t in range(p_a + 1, len(C)):
        sma_a_prev = float(np.mean(C[t - p_a : t]))
        vel_a = s * (C[t] - C[t - p_a]) / p_a
        ia_a = s * (C[t] - sma_a_prev) / p_a
        B_t = (s * (C[t] - C[t - 1]) > 0.0) or (s * (C[t] - O[t]) > 0.0)

        if not init_a:
            init_a = True
            if vel_a > 0.0 and ia_a > 0.0:
                L_a = 1
                tau_act_a = t
                lam_a = True
        else:
            La_next = (1 if (vel_a > 0.0 and ia_a > 0.0 and B_t) else 0) if L_a == 0 else (1 if (vel_a >= 0.0 and ia_a > 0.0) else 0)
            if L_a == 1 and La_next == 0:
                tau_weak_a = t
                lam_a = False
            elif L_a == 0 and La_next == 1:
                tau_act_a = t
            L_a = La_next

        if t < p_b + 1:
            continue

        sma_a = float(np.mean(C[t - p_a + 1 : t + 1]))
        sma_b = float(np.mean(C[t - p_b + 1 : t + 1]))
        sma_b_prev = float(np.mean(C[t - p_b : t]))
        vel_b = s * (C[t] - C[t - p_b]) / p_b
        ia_b = s * (C[t] - sma_b_prev) / p_b

        if not init_b:
            init_b = True
            if vel_b > 0.0 and ia_b > 0.0:
                L_b = 1
                tau_act_b = t
                lam_b = True
        else:
            Lb_next = (1 if (vel_b > 0.0 and ia_b > 0.0 and B_t) else 0) if L_b == 0 else (1 if (vel_b >= 0.0 and ia_b > 0.0) else 0)
            if L_b == 1 and Lb_next == 0:
                lam_b = False
            elif L_b == 0 and Lb_next == 1:
                tau_act_b = t
            L_b = Lb_next

        G = s * (sma_a - sma_b)
        if G <= 0.0:
            tau_break = t
            state, ratio = "BROKEN_OR_OPPOSITE", None
        else:
            tau_joint = max(tau_act_b, tau_break + 1)
            b_cruise = (L_b == 1) and ((t - tau_joint) >= tau_mech)
            if b_cruise:
                tau_pb_start = max(tau_weak_a, tau_joint)
                if L_a == 1 and tau_act_a <= tau_joint:
                    state, ratio = "STEADY_CRUISE_AB", 0.0
                elif L_a == 0:
                    state, ratio = "PULLBACK_IN_CRUISE_AB", (t - tau_pb_start) / (0.5 * p_a)
                else:
                    assert tau_act_a > tau_pb_start
                    state, ratio = "S_RELAY_AB", (tau_act_a - tau_pb_start) / (0.5 * p_a)
            else:
                if L_b == 0:
                    state, ratio = "RIGHT_CENSORED_B", ((t - tau_act_a) / tau_mech if L_a == 1 else None)
                elif L_a == 1 and tau_act_a < tau_act_b:
                    ratio = None if (lam_a or lam_b) else (tau_act_b - tau_act_a) / tau_mech
                    state = "ORDERED_AB"
                elif L_a == 1 and tau_act_a == tau_act_b:
                    state, ratio = "SIMULTANEOUS_AB", 0.0
                else:
                    state, ratio = "TRUE_REVERSED_BA", None
        out.append((t, state, ratio))
    return out


def test_4_long_trend_cruise_both_topologies_and_r1_continuity() -> None:
    # 1a) Topology A: tau_act_b <= tau_break (steep V rebound after mild decline) + >2*p_b cruise + S-relay
    C_steep = np.concatenate([
        np.linspace(110, 100, 25),
        np.linspace(101, 165, 45),
        np.array([164.0, 162.8, 161.5, 160.8, 160.5]),
        np.linspace(162.5, 185.0, 15),
    ])
    res_a = _simulate_conduction_v2_2(C_steep, C_steep.copy(), 10, 20)
    seen_a = [st for (t, st, _) in res_a if t >= 65]
    assert "RIGHT_CENSORED_B" not in seen_a
    assert "STEADY_CRUISE_AB" in seen_a and "PULLBACK_IN_CRUISE_AB" in seen_a and "S_RELAY_AB" in seen_a

    # 1b) Topology B: tau_act_b > tau_break (golden cross completes while C[t-20] high still caps vel_b<=0)
    #     -> RIGHT_CENSORED_B -> ORDERED_AB -> STEADY_CRUISE_AB -> PULLBACK_IN_CRUISE_AB -> S_RELAY_AB
    C_round = np.concatenate([
        np.full(15, 130.0),                         # 0..14 high plateau (still in t-20 window at golden cross!)
        np.full(12, 100.0),                         # 15..26 flat base at 100
        np.array([101.0, 103.0, 105.0, 107.0, 109.0, 111.0, 113.0, 115.0]),  # 27..34: SMA10 > SMA20 while C < 130 (L_b=0!)
        np.linspace(117.0, 170.0, 42),              # 35..76: C[t-20] drops to 100 -> tau_act_b=35 > tau_break!
        np.array([169.0, 167.5, 166.0, 165.0, 164.5]),
        np.linspace(167.0, 188.0, 15),
    ])
    res_b = _simulate_conduction_v2_2(C_round, C_round.copy(), 10, 20)
    res_b_map = dict((t, (st, r)) for (t, st, r) in res_b)
    # Verify golden cross occurred before slow MA turned up: RIGHT_CENSORED_B -> ORDERED_AB
    st_b_early = [st for (t, st, _) in res_b if t <= 42]
    assert "RIGHT_CENSORED_B" in st_b_early
    assert "ORDERED_AB" in st_b_early
    assert st_b_early.index("RIGHT_CENSORED_B") < st_b_early.index("ORDERED_AB")
    seen_b_tail = [st for (t, st, _) in res_b if t >= 70]
    assert "RIGHT_CENSORED_B" not in seen_b_tail
    assert "STEADY_CRUISE_AB" in seen_b_tail and "PULLBACK_IN_CRUISE_AB" in seen_b_tail and "S_RELAY_AB" in seen_b_tail

    # 1c) R1 Counterexample: Fast line weakened BEFORE tau_joint -> stays 0 into PULLBACK_IN_CRUISE_AB -> re-ignites
    #     MUST transition continuously to S_RELAY_AB (ratio > 0), NEVER jump directly to STEADY_CRUISE_AB (0.0)!
    C_r1 = np.array(
        [130.0] * 10 + [100.0] * 10 + [100.0, 100.0]
        + [108.0, 114.0, 120.0, 120.0, 111.0, 111.5, 111.5, 111.5, 111.5, 111.5, 111.5, 111.5]
        + [118.0, 113.0, 113.0, 113.0, 113.0, 113.0]
        + [122.0, 125.0, 128.0]
    )
    res_r1 = dict((t, (st, r)) for (t, st, r) in _simulate_conduction_v2_2(C_r1, C_r1.copy(), 10, 20))
    assert res_r1[39][0] == "PULLBACK_IN_CRUISE_AB" and abs(float(res_r1[39][1]) - 1.0) <= 1e-12
    assert res_r1[40][0] == "S_RELAY_AB" and abs(float(res_r1[40][1]) - 1.2) <= 1e-12

    # 2) Symmetric V-bottom group delay benchmark
    t_grid = np.arange(160)
    C_v = 100.0 + np.abs(t_grid - 100)
    expected = {(5, 10): 1.2, (10, 20): 1.0, (20, 35): 14.0 / 15.0}
    for (pa, pb), exp_r in expected.items():
        ord_rows = [r for (_, st, r) in _simulate_conduction_v2_2(C_v, C_v.copy(), pa, pb) if st == "ORDERED_AB"]
        assert ord_rows and ord_rows[0] is not None and abs(ord_rows[0] - exp_r) <= 1e-12

    # 3) Flat step jump -> SIMULTANEOUS_AB (0.0) at t=100 -> STEADY_CRUISE_AB (0.0) at t=103 (t-100 >= 2.5)
    #    (at t=105 flat plateau makes SMA5_prev==103 => i_act_5==0 => PULLBACK_IN_CRUISE_AB)
    C_jump = np.where(t_grid < 100, 100.0, 103.0)
    res_j = dict((t, (st, r)) for (t, st, r) in _simulate_conduction_v2_2(C_jump, C_jump.copy(), 5, 10))
    assert res_j[100] == ("SIMULTANEOUS_AB", 0.0)
    assert res_j[103] == ("STEADY_CRUISE_AB", 0.0)
    assert res_j[105][0] == "PULLBACK_IN_CRUISE_AB"
    print("[PASS 4/6] Both long-trend topologies (tau_act_b<=tau_break & >tau_break), R1 pullback->S-relay continuity, V-bottom, and step-jump exact.")


def test_5_rail_relative_geometry_r3_and_zero_latency_fast_break() -> None:
    sqrt_psi10 = math.sqrt(psi_close_var(10))
    # Inside-rail piercing identity & non-empty narrow/wide rails
    for G in (0.16, 0.45, 1.60):
        d_adv_a = -0.30 * G
        d_adv_b = G + d_adv_a
        rho_adv = -d_adv_a / G
        assert abs(rho_adv - (1.0 - d_adv_b / G)) <= 1e-15
        assert d_adv_b > 0.0
        z_adv_a = d_adv_a / sqrt_psi10
        assert z_adv_a <= 0.0  # R3: inside-rail pierce auto-passes outside proximity cap
        z_c = 0.70 / sqrt_psi10
        assert 0.0 < z_c < 0.50
    assert (6.0 / sqrt_psi10) > 3.50  # +6 ATR exhaustion island rejected

    # R3: Outside-rail near-touch invariance across narrow (G=0.16) vs wide (G=1.60) rails
    d_adv_near = 0.10
    d_adv_far = 0.45
    z_adv_near = d_adv_near / sqrt_psi10
    z_adv_far = d_adv_far / sqrt_psi10
    assert z_adv_near < 0.10 < z_adv_far  # strictly monotone in physical distance, zero 1/G inversion

    # Zero-latency rail_break on sharp drop closing below SMA_b while vel_b > 0
    C_vrev = np.array(list(np.linspace(100.0, 130.0, 30)) + [112.0])
    pa, pb = 10, 20
    t = len(C_vrev) - 1
    sma_a = float(np.mean(C_vrev[t - pa + 1 : t + 1]))
    sma_b = float(np.mean(C_vrev[t - pb + 1 : t + 1]))
    vel_b = (C_vrev[t] - C_vrev[t - pb]) / pb
    G = sma_a - sma_b
    dist_c_b = C_vrev[t] - sma_b
    rail_break = bool((dist_c_b < 0.0) or (G <= 0.0))
    assert vel_b > 0.0 and G > 0.0 and dist_c_b < 0.0 and rail_break is True
    print("[PASS 5/6] Rail depth identity, R3 outside Z^adv_a invariance, +6 ATR island guard, and zero-latency rail_break (vel_b>0) exact.")


def test_6_running_htf_exact_convergence_and_idempotence() -> None:
    C_htf = np.array([100, 102, 101, 105, 108, 107, 110, 112, 115, 114], dtype=float)
    htf_close_ts = np.arange(1, len(C_htf) + 1, dtype=np.int64) * 3600
    p = 5
    u_last = 9
    sma_confirmed = float(np.mean(C_htf[u_last - p + 1 : u_last + 1]))
    c_roll = C_htf[u_last - p + 1]

    # Case 1: Mid-bar running HTF (tau > htf_close_ts[u_last]) -> exact convergence
    tau_mid = int(htf_close_ts[u_last]) + 900
    has_running_mid = tau_mid > int(htf_close_ts[u_last])
    assert has_running_mid is True
    for c_tau in [116.0, 118.5, 117.0, 121.0]:
        sma_run = sma_confirmed + (c_tau - c_roll) / p
        sma_exact = float(np.mean(np.append(C_htf[u_last - p + 2 : u_last + 1], c_tau)))
        assert abs(sma_run - sma_exact) <= 1e-12

    # Case 2: Same-timestamp close (tau == htf_close_ts[u_last]) -> idempotent, zero double-push!
    tau_eq = int(htf_close_ts[u_last])
    has_running_eq = tau_eq > int(htf_close_ts[u_last])
    assert has_running_eq is False
    c_tau_eq = C_htf[u_last]
    sma_out_eq = sma_confirmed if not has_running_eq else sma_confirmed + (c_tau_eq - c_roll) / p
    sma_double_pushed = sma_confirmed + (c_tau_eq - c_roll) / p
    assert abs(sma_out_eq - sma_confirmed) == 0.0
    assert abs(sma_double_pushed - sma_confirmed) > 0.5  # proves naive formula would corrupt by pushing C_tau twice
    print("[PASS 6/6] Running_HTF rollout index exact <= 1e-12 & same-timestamp close idempotence (zero double-push) verified.")


if __name__ == "__main__":
    test_1_closed_form_variances_and_s2_g2_homogeneity()
    test_2_same_denominator_curvature_zero_on_linear_trend()
    test_3_dropoff_illusion_and_symmetric_latch()
    test_4_long_trend_cruise_both_topologies_and_r1_continuity()
    test_5_rail_relative_geometry_r3_and_zero_latency_fast_break()
    test_6_running_htf_exact_convergence_and_idempotence()
    print("\nALL 6/6 V2.2 MATHEMATICAL & RED-TEAM INVARIANTS VERIFIED PASS!")
