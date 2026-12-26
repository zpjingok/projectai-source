#!/usr/bin/env python3
"""Zero-Trust Verification Suite for `scale_graph_recursion_v1.py`."""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np

THIS_DIR = Path(__file__).resolve().parent
PKG_ROOT = THIS_DIR.parent
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from src.scale_graph_recursion_v1 import (  # noqa: E402
    ALL_MA_PAIRS_55,
    MA_PERIODS_11,
    PAIR55_TO_IDX,
    SCALE_RECURSION_COLS_16,
    STATE_BROKEN_OR_OPPOSITE,
    STATE_NOT_READY,
    STATE_ORDERED_AB,
    STATE_PULLBACK_IN_CRUISE_AB,
    STATE_RIGHT_CENSORED_B,
    STATE_SIMULTANEOUS_AB,
    STATE_STEADY_CRUISE_AB,
    STATE_S_RELAY_AB,
    STATE_TRUE_REVERSED_BA,
    ScaleBarInput,
    classify_nested_ablation_group_af,
    compute_scale_graph_recursion_at_bar,
    phi_spread_sd,
)


def _build_s0868_0869_bar_state(stage: str) -> ScaleBarInput:
    """Construct verified S-0868/0869 states at `11:30`, `13:45` (ignition), and `late_cruise` (Group E)."""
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
    if stage == "11:30":
        obs_j = 199
        l_act = {p: (0 if p == 10 else 1) for p in MA_PERIODS_11}
        tau_act = {3: 198, 5: 198, 10: -1, 20: 185, 35: 199, 50: 172, 60: 165, 120: 160, 168: 158, 300: 140, 600: 120}
    elif stage == "13:45":
        obs_j = 200
        l_act = {p: 1 for p in MA_PERIODS_11}
        tau_act = {3: 200, 5: 198, 10: 200, 20: 185, 35: 199, 50: 172, 60: 165, 120: 160, 168: 158, 300: 140, 600: 120}
    elif stage == "late_cruise":
        obs_j = 225
        l_act = {p: 1 for p in MA_PERIODS_11}
        tau_act = {3: 225, 5: 225, 10: 200, 20: 185, 35: 199, 50: 172, 60: 165, 120: 160, 168: 158, 300: 140, 600: 120}
    else:
        raise ValueError(stage)

    i_act = {p: (0.25 if l_act[p] == 1 else -0.05) for p in MA_PERIODS_11}
    z_vel = {p: (0.80 if l_act[p] == 1 else -0.10) for p in MA_PERIODS_11}
    z_curv = {p: 0.55 for p in MA_PERIODS_11}
    lam = {p: False for p in MA_PERIODS_11}

    st55 = np.full(55, STATE_STEADY_CRUISE_AB, dtype=np.int8)
    gap55 = np.zeros(55, dtype=np.float64)
    tb55 = np.full(55, -1, dtype=np.int64)

    if stage in ("11:30", "13:45"):
        for idx, (pa, pb) in enumerate(ALL_MA_PAIRS_55):
            g = (smas[pb] - smas[pa]) / atr
            gap55[idx] = g
            if g <= 0.0:
                st55[idx] = STATE_BROKEN_OR_OPPOSITE
                tb55[idx] = obs_j
            elif l_act[pa] == 0:
                st55[idx] = STATE_PULLBACK_IN_CRUISE_AB

        st55[PAIR55_TO_IDX[(5, 20)]] = STATE_S_RELAY_AB
        st55[PAIR55_TO_IDX[(20, 35)]] = STATE_ORDERED_AB
        st55[PAIR55_TO_IDX[(20, 60)]] = STATE_S_RELAY_AB
        st55[PAIR55_TO_IDX[(35, 60)]] = STATE_S_RELAY_AB
        st55[PAIR55_TO_IDX[(20, 50)]] = STATE_TRUE_REVERSED_BA
        tb55[PAIR55_TO_IDX[(20, 50)]] = 194
        for pa in (20, 35, 50, 60):
            for pb in (120, 168):
                st55[PAIR55_TO_IDX[(pa, pb)]] = STATE_S_RELAY_AB if pa in (20, 35) else STATE_ORDERED_AB

        if stage == "13:45":
            st55[PAIR55_TO_IDX[(5, 10)]] = STATE_ORDERED_AB
            st55[PAIR55_TO_IDX[(10, 20)]] = STATE_S_RELAY_AB
            st55[PAIR55_TO_IDX[(10, 35)]] = STATE_S_RELAY_AB
    else:
        for idx, (pa, pb) in enumerate(ALL_MA_PAIRS_55):
            gap55[idx] = 2.6 * phi_spread_sd(pa, pb)
            st55[idx] = STATE_STEADY_CRUISE_AB
        for pair in ((3, 10), (5, 10), (5, 20)):
            pidx = PAIR55_TO_IDX[pair]
            gap55[pidx] = 0.45 * phi_spread_sd(*pair)
            st55[pidx] = STATE_S_RELAY_AB

    return ScaleBarInput(
        obs_j=obs_j,
        l_act=l_act,
        i_act=i_act,
        z_vel=z_vel,
        z_curv=z_curv,
        laminar_from_ready=lam,
        tau_act=tau_act,
        state_code_55=st55,
        gap_g_55=gap55,
        tau_break_55=tb55,
    )


def test_1130_vs_1345_disambiguation_and_af_groups() -> None:
    inp_1130 = _build_s0868_0869_bar_state("11:30")
    f_1130, h1_1130 = compute_scale_graph_recursion_at_bar(inp_1130)

    inp_1345_base = _build_s0868_0869_bar_state("13:45")
    hist = np.tile(h1_1130, (6, 1))
    inp_1345 = ScaleBarInput(
        obs_j=inp_1345_base.obs_j,
        l_act=inp_1345_base.l_act,
        i_act=inp_1345_base.i_act,
        z_vel=inp_1345_base.z_vel,
        z_curv=inp_1345_base.z_curv,
        laminar_from_ready=inp_1345_base.laminar_from_ready,
        tau_act=inp_1345_base.tau_act,
        state_code_55=inp_1345_base.state_code_55,
        gap_g_55=inp_1345_base.gap_g_55,
        tau_break_55=inp_1345_base.tau_break_55,
        prev_l1_history=hist,
    )
    f_1345, _ = compute_scale_graph_recursion_at_bar(inp_1345)

    inp_late = _build_s0868_0869_bar_state("late_cruise")
    f_late, _ = compute_scale_graph_recursion_at_bar(inp_late)

    assert float(f_1345["sgr_l1_energy_mean"]) > float(f_1130["sgr_l1_energy_mean"]) + 0.03
    assert float(f_1345["sgr_l2_nested_energy_mean"]) > float(f_1130["sgr_l2_nested_energy_mean"]) + 0.02
    assert float(f_1345["sgr_l3_deep_energy_mean"]) > float(f_1130["sgr_l3_deep_energy_mean"]) + 0.01
    assert float(f_1345["sgr_temporal_momentum_qtr"]) > 0.0
    assert float(f_1345["sgr_interleaved_flux"]) > 0.0

    assert float(f_late["sgr_l1_energy_max"]) > 0.70
    assert float(f_late["sgr_l2_nested_energy_max"]) < 0.05
    assert float(f_late["sgr_stale_cruise_penalty"]) > 0.30

    grp_1345 = classify_nested_ablation_group_af(f_1345)
    grp_late = classify_nested_ablation_group_af(f_late)
    assert grp_1345 == "F_FULL_NESTED_INTERLEAVED", f"Expected F_FULL_NESTED_INTERLEAVED, got {grp_1345}"
    assert grp_late == "E_STALE_CRUISE_NO_PULLBACK", f"Expected E_STALE_CRUISE_NO_PULLBACK, got {grp_late}"


def test_octave_scale_equivariance() -> None:
    def _make_chain(chain: Tuple[int, int, int, int], *, broken_ceiling: bool = False) -> Dict[str, np.float32]:
        p0, p1, p2, p3 = chain
        obs_j = 300
        l_act = {p: (0 if (broken_ceiling and p > p3) else 1) for p in MA_PERIODS_11}
        i_act = {p: (0.30 if l_act[p] == 1 else -0.10) for p in MA_PERIODS_11}
        z_vel = {p: (0.70 if l_act[p] == 1 else -0.20) for p in MA_PERIODS_11}
        z_curv = {p: 0.40 for p in MA_PERIODS_11}
        lam = {p: False for p in MA_PERIODS_11}
        tau_act = {p: 200 for p in MA_PERIODS_11}
        tau_act[p2] = 296
        tau_act[p1] = 299
        tau_act[p0] = 300

        st55 = np.full(55, STATE_BROKEN_OR_OPPOSITE, dtype=np.int8)
        gap55 = np.full(55, -0.1, dtype=np.float64)
        tb55 = np.full(55, -1, dtype=np.int64)

        active_set = {p0, p1, p2, p3}
        for idx, (pa, pb) in enumerate(ALL_MA_PAIRS_55):
            if pa in active_set and pb in active_set:
                gap55[idx] = 0.45 * phi_spread_sd(pa, pb)
                st55[idx] = STATE_S_RELAY_AB
            elif not broken_ceiling and pb >= p3:
                # Intact macro trend background above the active nested cascade
                gap55[idx] = 1.05 * phi_spread_sd(pa, pb)
                st55[idx] = STATE_STEADY_CRUISE_AB

        inp = ScaleBarInput(
            obs_j=obs_j, l_act=l_act, i_act=i_act, z_vel=z_vel, z_curv=z_curv,
            laminar_from_ready=lam, tau_act=tau_act, state_code_55=st55,
            gap_g_55=gap55, tau_break_55=tb55,
        )
        feats, _ = compute_scale_graph_recursion_at_bar(inp)
        return feats

    f_micro = _make_chain((5, 10, 20, 50), broken_ceiling=False)
    f_macro = _make_chain((10, 20, 50, 120), broken_ceiling=False)
    f_broken = _make_chain((5, 10, 20, 50), broken_ceiling=True)

    assert float(f_micro["sgr_l2_nested_energy_max"]) > 0.55
    assert float(f_macro["sgr_l2_nested_energy_max"]) > 0.55
    assert float(f_micro["sgr_l3_deep_energy_mean"]) > 0.02
    assert float(f_macro["sgr_l3_deep_energy_mean"]) > 0.02
    assert float(f_macro["sgr_scale_centroid_log20"]) > float(f_micro["sgr_scale_centroid_log20"]) + 0.50
    assert classify_nested_ablation_group_af(f_micro) == "A_FULL_NESTED_ORDERED", classify_nested_ablation_group_af(f_micro)
    assert classify_nested_ablation_group_af(f_macro) == "A_FULL_NESTED_ORDERED", classify_nested_ablation_group_af(f_macro)
    assert classify_nested_ablation_group_af(f_broken) == "D_NESTED_BROKEN_CEILING", classify_nested_ablation_group_af(f_broken)


def _run_minimal_causal_stream(
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, tick_int: int, sd: int, target_j: int
) -> np.ndarray:
    n = int(c.shape[0])
    s_int = int(sd)

    tr = np.zeros(n, dtype=np.int64)
    tr[0] = max(int(h[0] - l[0]), tick_int)
    for i in range(1, n):
        tr[i] = max(int(h[i] - l[i]), abs(int(h[i] - c[i - 1])), abs(int(l[i] - c[i - 1])))
    pref_tr = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(tr, out=pref_tr[1:])
    atr60 = np.array(
        [max(float(pref_tr[i + 1] - pref_tr[i + 1 - min(60, i + 1)]) / float(min(60, i + 1)), float(tick_int)) for i in range(n)],
        dtype=np.float64,
    )
    pref_c = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(c, out=pref_c[1:])
    b_cond = np.zeros(n, dtype=bool)
    b_cond[1:] = ((s_int * (c[1:] - c[:-1])) > 0) | ((s_int * (c[1:] - o[1:])) > 0)

    l_act = {p: np.zeros(n, dtype=np.int8) for p in MA_PERIODS_11}
    lam = {p: np.zeros(n, dtype=bool) for p in MA_PERIODS_11}
    tau_act = {p: np.full(n, -1, dtype=np.int64) for p in MA_PERIODS_11}
    i_act = {p: np.zeros(n, dtype=np.float64) for p in MA_PERIODS_11}
    z_vel = {p: np.zeros(n, dtype=np.float64) for p in MA_PERIODS_11}
    z_curv = {p: np.zeros(n, dtype=np.float64) for p in MA_PERIODS_11}

    for p in MA_PERIODS_11:
        pf = float(p)
        jv = max(p, 60)
        if n > jv:
            c_cur = c[jv:n]
            c_old = c[jv - p : n - p]
            s_prev = pref_c[jv:n] - pref_c[jv - p : n - p]
            n_act = s_int * (p * c_cur - s_prev)
            n_vel = s_int * (c_cur - c_old)
            i_act[p][jv:n] = n_act.astype(np.float64) / (pf * pf * atr60[jv:n])
            vel_v = n_vel.astype(np.float64) / (pf * atr60[jv:n])
            z_vel[p][jv:n] = (pf * vel_v) / math.sqrt(pf)

            lc = 1 if (n_vel[0] > 0 and n_act[0] > 0) else 0
            lmc = bool(lc == 1)
            tac = jv if lc == 1 else -1
            l_act[p][jv], lam[p][jv], tau_act[p][jv] = lc, lmc, tac
            for off in range(1, n - jv):
                oj = jv + off
                if lc == 0:
                    if n_vel[off] > 0 and n_act[off] > 0 and b_cond[oj]:
                        lc, tac = 1, oj
                else:
                    if not (n_vel[off] >= 0 and n_act[off] > 0):
                        lc, lmc = 0, False
                l_act[p][oj], lam[p][oj], tau_act[p][oj] = lc, lmc, tac

    st55 = np.full((55, n), STATE_NOT_READY, dtype=np.int8)
    gap55 = np.full((55, n), np.nan, dtype=np.float64)
    tb55 = np.full((55, n), -1, dtype=np.int64)
    for p_idx, (pa, pb) in enumerate(ALL_MA_PAIRS_55):
        jr = max(pb, 60)
        if n <= jr:
            continue
        sa = pref_c[jr + 1 : n + 1] - pref_c[jr + 1 - pa : n + 1 - pa]
        sb = pref_c[jr + 1 : n + 1] - pref_c[jr + 1 - pb : n + 1 - pb]
        gn = s_int * (pb * sa - pa * sb)
        gap55[p_idx, jr:n] = gn.astype(np.float64) / (float(pa) * float(pb) * atr60[jr:n])
        tm = 0.5 * float(pb - pa)
        tb = -1
        for off in range(n - jr):
            oj = jr + off
            if gn[off] <= 0:
                tb = oj
                st55[p_idx, oj] = STATE_BROKEN_OR_OPPOSITE
                tb55[p_idx, oj] = tb
                continue
            tb55[p_idx, oj] = tb
            lai, lbi = int(l_act[pa][oj]), int(l_act[pb][oj])
            taai, tabi = int(tau_act[pa][oj]), int(tau_act[pb][oj])
            tj = tabi if tabi >= (tb + 1) else (tb + 1)
            bc = (lbi == 1) and ((oj - tj) >= tm)
            if bc:
                st55[p_idx, oj] = STATE_STEADY_CRUISE_AB if (lai == 1 and taai <= tj) else (STATE_PULLBACK_IN_CRUISE_AB if lai == 0 else STATE_S_RELAY_AB)
            else:
                st55[p_idx, oj] = STATE_RIGHT_CENSORED_B if lbi == 0 else (STATE_ORDERED_AB if (lai == 1 and taai < tabi) else (STATE_SIMULTANEOUS_AB if (lai == 1 and taai == tabi) else STATE_TRUE_REVERSED_BA))

    hist_l1: List[np.ndarray] = []
    start_eval = max(60, target_j - 45)
    feats_target: Dict[str, np.float32] = {}
    for j in range(start_eval, target_j + 1):
        prev_arr = np.asarray(hist_l1, dtype=np.float64) if hist_l1 else None
        inp = ScaleBarInput(
            obs_j=j,
            l_act={p: int(l_act[p][j]) for p in MA_PERIODS_11},
            i_act={p: float(i_act[p][j]) for p in MA_PERIODS_11},
            z_vel={p: float(z_vel[p][j]) for p in MA_PERIODS_11},
            z_curv={p: float(z_curv[p][j]) for p in MA_PERIODS_11},
            laminar_from_ready={p: bool(lam[p][j]) for p in MA_PERIODS_11},
            tau_act={p: int(tau_act[p][j]) for p in MA_PERIODS_11},
            state_code_55=st55[:, j],
            gap_g_55=gap55[:, j],
            tau_break_55=tb55[:, j],
            prev_l1_history=prev_arr,
        )
        f_j, h1_j = compute_scale_graph_recursion_at_bar(inp)
        hist_l1.append(h1_j)
        if j == target_j:
            feats_target = f_j

    return np.array([float(feats_target[col]) for col in SCALE_RECURSION_COLS_16], dtype=np.float64)


def test_gate1_tamper_gate2_mirror_and_whitelist() -> Tuple[float, float]:
    rng = np.random.default_rng(20261226)
    max_tamper = 0.0
    max_mirror = 0.0
    tick_int = 500

    for trial in range(60):
        n = 250
        t = np.arange(n, dtype=np.float64)
        wave = np.round((45.0 * np.sin(t / 7.0) + 80.0 * np.sin(t / 22.0) - 0.9 * t)) * tick_int
        c = 2000000 + np.cumsum(rng.integers(-10, 11, size=n) * tick_int) + wave.astype(np.int64)
        o = np.empty(n, dtype=np.int64)
        o[0] = c[0]
        o[1:] = c[:-1] + rng.integers(-2, 3, size=n - 1) * tick_int
        h = np.maximum(o, c) + rng.integers(0, 8, size=n) * tick_int
        l = np.minimum(o, c) - rng.integers(0, 8, size=n) * tick_int
        j = int(rng.integers(90, 220))
        sd = 1 if (trial % 2 == 0) else -1

        v_orig = _run_minimal_causal_stream(o, h, l, c, tick_int, sd, j)

        ot, ht, lt, ct = o.copy(), h.copy(), l.copy(), c.copy()
        ct[j + 1 :] = ct[j + 1 :] * 13 - 999999
        ot[j + 1 :] = ot[j + 1 :] * 7 + 444444
        ht[j + 1 :] = np.maximum(ot[j + 1 :], ct[j + 1 :]) + 888888
        lt[j + 1 :] = np.minimum(ot[j + 1 :], ct[j + 1 :]) - 777777
        v_tamp = _run_minimal_causal_stream(ot, ht, lt, ct, tick_int, sd, j)
        max_tamper = max(max_tamper, float(np.max(np.abs(v_orig - v_tamp))))

        two_m = int(2 * (int(np.max(h)) + 1000 * tick_int))
        v_inv = _run_minimal_causal_stream(two_m - o, two_m - l, two_m - h, two_m - c, tick_int, -sd, j)
        max_mirror = max(max_mirror, float(np.max(np.abs(v_orig - v_inv))))

    assert max_tamper == 0.0, f"Tamper diff: {max_tamper}"
    assert max_mirror <= 1e-13, f"Mirror diff: {max_mirror}"

    flat = np.full(140, 2000000, dtype=np.int64)
    v_flat = _run_minimal_causal_stream(flat, flat, flat, flat, tick_int, 1, 110)
    assert not np.any(np.isnan(v_flat)) and not np.any(np.isinf(v_flat))

    forbidden = (
        "open_ts", "close_ts", "entry_ts", "exit_ts", "obs_idx", "obs_block",
        "risk_ticks", "volume", "open_interest", "symbol", "contract_id",
        "strategy_tag", "timeframe", "y_garbage", "y_fattail", "net_2t_r",
        "gross_r", "mfe_alive", "_5m", "_10m", "_15m", "_30m", "_60m", "_120m", "_240m", "_1d",
    )
    for col in SCALE_RECURSION_COLS_16:
        cl = col.lower()
        assert cl not in {"oi", "tf", "side", "direction", "year"}
        assert not any(sub in cl for sub in forbidden), f"Whitelist breach: {col}"

    return max_tamper, max_mirror


def main() -> int:
    test_1130_vs_1345_disambiguation_and_af_groups()
    test_octave_scale_equivariance()
    t_diff, m_diff = test_gate1_tamper_gate2_mirror_and_whitelist()
    print(
        f"[SCALE-GRAPH RECURSION ZERO-TRUST PASSED] "
        f"11:30_vs_13:45=DISAMBIGUATED(F_INTERLEAVED) | LateCruise=GROUP_E | "
        f"OctaveEquivariance=GROUP_A_AND_D_OK | Gate1_Tamper={t_diff:.1e} | Gate2_Mirror={m_diff:.1e} | Gate3_Whitelist=OK"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
