"""Stage 3 unit tests for D13-MT1-EXT-V3-01 (V2.2):
V2.2 B_cruise-first 7-state conduction FSM, closed-form variance w_coil_tilde, and self-normalized rail geometry.

Verifies all Stage 3 gates (S3-G1..S3-G6) and V2.2 revisions (R1, R3):
- S3-G1: >2*p_b long trends across ALL 3 topologies:
         (a) steep V rebound (tau_act_b <= tau_break),
         (b) rounded bottom (tau_act_b > tau_break),
         (c) pre-anchor weakened fast line (tau_weak_a < tau_joint) -> PULLBACK_IN_CRUISE_AB -> S_RELAY_AB continuous handoff.
         Zero RIGHT_CENSORED_B hijack in cruise, zero undefined state holes.
- S3-G2: enumerate_coherent_ma_tuples() == 192 (contains (50,60)); Gaussian RW E[w_coil_tilde(5,10,20)] /
         E[w_coil_tilde(20,35,50,60,120,168)] in [0.85, 1.15].
- S3-G3: Narrow (G=0.16) & wide (G=1.60) rail rho_adv == 1 - dist_adv_b/G <= 1e-12; V2.2 R3 outside-rail
         hover z_adv_a <= z_hover_max eliminates narrow-rail 1/G mis-rejection; +6 ATR exhaustion island blocked.
- S3-G4: Zero-latency rail_break == True on sharp drop bar closing below SMA_b while vel_b > 0 & G > 0.
- S3-G5: Symmetric V-bottom group delay benchmarks (1.20 / 1.00 / 14/15), dual-side laminar_from_ready left-censoring
         (lag_ratio is NaN), flat step jump SIMULTANEOUS_AB (0.0) -> STEADY_CRUISE_AB (0.0), and 100% bilateral mirror (diff == 0.0).
- S3-G6: forbid_55_pair_parquet_materialization == True, live SHFE.ru2005 5m..240m full state coverage,
         and upstream 13-file SHA-256 conservation.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

CARD_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding_mt1_v3 import (
    FLOAT_ABS_TOL,
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    RuntimeInputFirewall,
    verify_dual_sha256_match,
    verify_upstream_readonly_sha256,
)
from src.ext_v3_conduction_rail_kernel import (
    ALL_MA_PAIRS_55,
    FORBID_55_PAIR_PARQUET_MATERIALIZATION,
    STATE_BROKEN_OR_OPPOSITE,
    STATE_NOT_READY,
    STATE_ORDERED_AB,
    STATE_PULLBACK_IN_CRUISE_AB,
    STATE_RIGHT_CENSORED_B,
    STATE_S_RELAY_AB,
    STATE_SIMULTANEOUS_AB,
    STATE_STEADY_CRUISE_AB,
    STATE_TRUE_REVERSED_BA,
    RailQuantileConfig,
    calibrate_rail_quantiles_pre20,
    compute_pair55_conduction,
    compute_rail_geometry,
    compute_w_coil_tilde,
    enumerate_coherent_ma_tuples,
)
from src.ext_v3_ma11_kernel import compute_ma11_bilateral_kernel, psi_close_var
from src.mt1_stream_loader import ObsBlockStream, build_obs_block_stream, load_tq_contract_stream


def _make_stream_from_close(
    c: np.ndarray,
    *,
    o: np.ndarray | None = None,
    h: np.ndarray | None = None,
    l: np.ndarray | None = None,
    tick_size: float = 0.01,
    half_spread: float = 0.5,
) -> ObsBlockStream:
    c_arr = np.asarray(c, dtype=np.float64)
    o_arr = c_arr.copy() if o is None else np.asarray(o, dtype=np.float64)
    h_arr = np.maximum(o_arr, c_arr) + half_spread if h is None else np.asarray(h, dtype=np.float64)
    l_arr = np.minimum(o_arr, c_arr) - half_spread if l is None else np.asarray(l, dtype=np.float64)
    n = len(c_arr)
    base_ts = 1546819200 - n * 900
    ots = [base_ts + i * 900 for i in range(n)]
    cts = [x + 900 for x in ots]
    return build_obs_block_stream(
        symbol="OILUSD",
        timeframe="15m",
        market_profile="FX_CFD_DAILY_SETTLE",
        tick_size=tick_size,
        open_ts=ots,
        close_ts=cts,
        contract_id=["OILUSD"] * n,
        open_prices=o_arr,
        high_prices=h_arr,
        low_prices=l_arr,
        close_prices=c_arr,
        cutoff_mode="reject",
    )


def _mirror_stream(st: ObsBlockStream) -> ObsBlockStream:
    m_val = int(np.max(st.high_int)) + int(np.min(st.low_int)) + 1_000_000
    return build_obs_block_stream(
        symbol=st.symbol,
        timeframe=st.timeframe,
        market_profile=st.market_profile,
        tick_size=st.tick_size,
        open_ts=st.open_ts,
        close_ts=st.close_ts,
        contract_id=st.contract_id,
        open_int=m_val - st.open_int,
        high_int=m_val - st.low_int,
        low_int=m_val - st.high_int,
        close_int=m_val - st.close_int,
        valid_ohlc=st.valid_ohlc,
        cutoff_mode="reject",
    )


def test_1_s3_g1_long_trends_all_3_topologies_and_r1_continuity() -> None:
    """S3-G1: 52+ bar trends across steep V (tau_act_b<=tau_break), rounded bottom (tau_act_b>tau_break),
    and pre-anchor weakening (tau_weak_a<tau_joint -> PULLBACK_IN_CRUISE_AB -> S_RELAY_AB continuity)."""
    pad = 55  # ensures ATR60 ready (streak >= 61) well before wave starts

    # Topology A: steep V rebound (tau_act_b <= tau_break) + 52+ bar cruise + pullback + S-relay
    c_steep = np.concatenate(
        [
            np.full(pad, 110.0),
            np.linspace(110.0, 100.0, 25),
            np.linspace(101.0, 175.0, 55),
            np.array([174.0, 172.5, 171.0, 170.0, 169.5]),
            np.linspace(172.0, 195.0, 15),
        ]
    )
    st_a = _make_stream_from_close(c_steep)
    ma_a = compute_ma11_bilateral_kernel(st_a, periods=(10, 20))
    res_a = compute_pair55_conduction(st_a, ma_a, pairs=((10, 20),))
    pv_a = res_a.long.pair_view(10, 20)
    tail_a = pv_a["state_code"][pad + 65 :]
    assert STATE_RIGHT_CENSORED_B not in tail_a
    assert STATE_NOT_READY not in tail_a
    assert STATE_STEADY_CRUISE_AB in tail_a
    assert STATE_PULLBACK_IN_CRUISE_AB in tail_a
    assert STATE_S_RELAY_AB in tail_a
    # Verify exact continuity on the exact transition bar PULLBACK_IN_CRUISE_AB -> S_RELAY_AB
    for t in range(pad + 65, st_a.n_bars):
        if pv_a["state_code"][t - 1] == STATE_PULLBACK_IN_CRUISE_AB and pv_a["state_code"][t] == STATE_S_RELAY_AB:
            assert abs(float(pv_a["ratio"][t]) - (float(pv_a["ratio"][t - 1]) + 1.0 / 5.0)) <= FLOAT_ABS_TOL

    # Topology B: rounded bottom (golden cross completes before slow line turns up: tau_act_b > tau_break)
    c_round = np.concatenate(
        [
            np.full(pad, 130.0),
            np.full(15, 130.0),
            np.full(12, 100.0),
            np.array([101.0, 103.0, 105.0, 107.0, 109.0, 111.0, 113.0, 115.0]),
            np.linspace(117.0, 180.0, 55),
            np.array([179.0, 177.5, 176.0, 175.0, 174.5]),
            np.linspace(177.0, 198.0, 15),
        ]
    )
    st_b = _make_stream_from_close(c_round)
    res_b = compute_pair55_conduction(st_b, pairs=((10, 20),))
    pv_b = res_b.long.pair_view(10, 20)
    early_b = list(pv_b["state_code"][pad + 20 : pad + 45])
    assert STATE_RIGHT_CENSORED_B in early_b and STATE_ORDERED_AB in early_b
    assert early_b.index(STATE_RIGHT_CENSORED_B) < early_b.index(STATE_ORDERED_AB)
    tail_b = pv_b["state_code"][pad + 80 :]
    assert STATE_RIGHT_CENSORED_B not in tail_b
    assert STATE_STEADY_CRUISE_AB in tail_b
    assert STATE_PULLBACK_IN_CRUISE_AB in tail_b
    assert STATE_S_RELAY_AB in tail_b

    # Topology C (V2.2 R1 counterexample): Fast line weakened BEFORE tau_joint -> enters PULLBACK_IN_CRUISE_AB ->
    # re-ignites -> MUST enter S_RELAY_AB continuously (ratio 1.0 -> 1.2), NEVER jump to STEADY_CRUISE_AB (0.0)!
    c_r1 = np.concatenate(
        [
            np.full(pad, 130.0),
            np.full(10, 130.0),
            np.full(10, 100.0),
            np.array([100.0, 100.0]),
            np.array([108.0, 114.0, 120.0, 120.0, 111.0, 111.5, 111.5, 111.5, 111.5, 111.5, 111.5, 111.5]),
            np.array([118.0, 113.0, 113.0, 113.0, 113.0, 113.0]),
            np.array([122.0, 125.0, 128.0]),
        ]
    )
    st_c = _make_stream_from_close(c_r1)
    res_c = compute_pair55_conduction(st_c, pairs=((10, 20),))
    pv_c = res_c.long.pair_view(10, 20)
    assert int(pv_c["state_code"][pad + 39]) == STATE_PULLBACK_IN_CRUISE_AB
    assert abs(float(pv_c["ratio"][pad + 39]) - 1.0) <= FLOAT_ABS_TOL
    assert int(pv_c["state_code"][pad + 40]) == STATE_S_RELAY_AB
    assert abs(float(pv_c["ratio"][pad + 40]) - 1.2) <= FLOAT_ABS_TOL


def test_2_s3_g5_v_bottom_step_jump_and_left_censoring() -> None:
    """S3-G5: Symmetric V-bottom (1.20 / 1.00 / 14/15), flat step-jump SIMULTANEOUS_AB(0.0)->STEADY_CRUISE_AB(0.0),
    and dual-side laminar_from_ready left-censoring sets ORDERED_AB lag_ratio to NaN."""
    # Symmetric V-bottom at idx 120 (well after ATR60 warmup)
    t_grid = np.arange(200, dtype=np.float64)
    c_v = 200.0 + np.abs(t_grid - 120.0)
    st_v = _make_stream_from_close(c_v)
    res_v = compute_pair55_conduction(st_v, pairs=((5, 10), (10, 20), (20, 35)))
    expected = {(5, 10): 1.2, (10, 20): 1.0, (20, 35): 14.0 / 15.0}
    for (pa, pb), exp_r in expected.items():
        pv = res_v.long.pair_view(pa, pb)
        ord_pos = np.flatnonzero(pv["state_code"] == STATE_ORDERED_AB)
        assert ord_pos.size > 0
        got = float(pv["ratio"][ord_pos[0]])
        assert abs(got - exp_r) <= FLOAT_ABS_TOL, f"pair={(pa, pb)} got={got} exp={exp_r}"

    # Flat step jump at idx 100 -> SIMULTANEOUS_AB (0.0) -> STEADY_CRUISE_AB (0.0) at idx 103
    c_jump = np.where(t_grid < 100.0, 100.0, 103.0)
    st_j = _make_stream_from_close(c_jump)
    res_j = compute_pair55_conduction(st_j, pairs=((5, 10),))
    pv_j = res_j.long.pair_view(5, 10)
    assert int(pv_j["state_code"][100]) == STATE_SIMULTANEOUS_AB and float(pv_j["ratio"][100]) == 0.0
    assert int(pv_j["state_code"][103]) == STATE_STEADY_CRUISE_AB and float(pv_j["ratio"][103]) == 0.0

    # Dual-side laminar_from_ready left-censoring:
    # Construct stream already rising at block start for MA10 (ready at j=60 -> laminar_from_ready_a=True),
    # while MA120 is ready at j=120 -> if MA10 stayed laminar from j=60 and MA120 turns up at j=120:
    # tau_act_a = 60 < tau_act_b = 120, ORDERED_AB at j=120 MUST have lag_ratio == NaN!
    c_lam = np.linspace(100.0, 260.0, 160)
    st_lam = _make_stream_from_close(c_lam)
    ma_lam = compute_ma11_bilateral_kernel(st_lam, periods=(10, 120))
    res_lam = compute_pair55_conduction(st_lam, ma_lam, pairs=((10, 120),))
    pv_lam = res_lam.long.pair_view(10, 120)
    assert bool(ma_lam.long.laminar_from_ready[10][120]) is True
    assert bool(ma_lam.long.laminar_from_ready[120][120]) is True
    assert int(pv_lam["state_code"][120]) == STATE_ORDERED_AB
    assert math.isnan(float(pv_lam["ratio"][120]))


def test_3_s3_g2_coherent_tuples_192_and_w_coil_tilde_homogeneity() -> None:
    """S3-G2: enumerate_coherent_ma_tuples() == 192 (contains (50,60));
    Gaussian RW E[w_coil_tilde(5,10,20)] / E[w_coil_tilde(20,35,50,60,120,168)] in [0.85, 1.15]."""
    tuples = enumerate_coherent_ma_tuples()
    assert len(tuples) == 192
    assert (50, 60) in tuples
    assert (20, 35, 50, 60, 120, 168) in tuples
    assert FORBID_55_PAIR_PARQUET_MATERIALIZATION is True

    rng = np.random.default_rng(20261223)
    short_vals = []
    long_vals = []
    for _ in range(30):
        sub = rng.normal(0.0, 1.0 / math.sqrt(16.0), size=(1200, 16))
        sub_p = np.cumsum(sub, axis=1)
        c = 1000.0 + np.cumsum(sub_p[:, -1])
        o = np.empty_like(c)
        o[0] = 1000.0
        o[1:] = c[:-1]
        h = o + np.maximum(0.0, sub_p.max(axis=1))
        l = o + np.minimum(0.0, sub_p.min(axis=1))
        st = _make_stream_from_close(c, o=o, h=h, l=l, tick_size=0.0001)
        w_s = compute_w_coil_tilde(st, (5, 10, 20))
        w_l = compute_w_coil_tilde(st, (20, 35, 50, 60, 120, 168))
        vm = (~np.isnan(w_s)) & (~np.isnan(w_l))
        short_vals.append(w_s[vm])
        long_vals.append(w_l[vm])

    mean_s = float(np.mean(np.concatenate(short_vals)))
    mean_l = float(np.mean(np.concatenate(long_vals)))
    ratio = mean_s / mean_l
    assert 0.85 <= ratio <= 1.15, f"w_coil_tilde ratio={ratio} (mean_s={mean_s}, mean_l={mean_l})"


def test_4_s3_g3_s3_g4_rail_geometry_r3_hover_island_and_zero_latency_break() -> None:
    """S3-G3 & S3-G4:
    1) Narrow (G~0.16) & wide (G~1.60) rail rho_adv == 1 - dist_adv_b/G <= 1e-12;
    2) V2.2 R3: narrow-rail healthy hover bar (+0.10 ATR above SMA_a) passes z_adv_a <= z_hover_max (no 1/G mis-rejection);
    3) Patch D: +6 ATR exhaustion island blocked by z_close_a > z_max;
    4) S3-G4: sharp drop closing below SMA_b while vel_b > 0 triggers rail_break == True with 0-bar latency."""
    cfg = RailQuantileConfig(c_open=0.05, beta=0.10, z_hover_max=0.35, z_max=2.50)

    # Build controlled stream with A_t == 1.0 ATR (constant TR == 1.0 via H - L == 1.0 on flat warmup + mild slope)
    # Part A: Narrow rail (G ~ 0.16) on (10, 20)
    # For linear slope mu, SMA_10 - SMA_20 = 5 * mu. So mu = 0.032 => G = 0.16!
    t = np.arange(100, dtype=np.float64)
    c_nar = 500.0 + 0.032 * t
    o_nar = c_nar - 0.10
    h_nar = c_nar + 0.50
    l_nar = c_nar - 0.50
    # Bar 90: pierce into narrow rail (Low = SMA_10 - 0.05 => rho_adv ~ 0.31 in [0, 0.90]), bullish reclaim close!
    sma10_90 = float(np.mean(c_nar[81:91]))
    o_nar[90] = sma10_90 + 0.02
    c_nar[90] = sma10_90 + 0.25
    h_nar[90] = c_nar[90] + 0.05
    l_nar[90] = sma10_90 - 0.05
    # Bar 92: hover slightly above narrow rail (Low = SMA_10 + 0.10 -> old rho_adv = -0.625 would fail, R3 z_adv_a ~ 0.058 PASSES!)
    sma10_92 = float(np.mean(c_nar[83:93]))
    l_nar[92] = sma10_92 + 0.10
    o_nar[92] = sma10_92 + 0.12
    c_nar[92] = sma10_92 + 0.30
    h_nar[92] = c_nar[92] + 0.05
    # Bar 95: +6 ATR overnight exhaustion island -> MUST be rejected by close_island_ok == False!
    sma10_95 = float(np.mean(c_nar[86:96]))
    c_nar[95] = sma10_95 + 6.5
    o_nar[95] = c_nar[95] - 0.2
    h_nar[95] = c_nar[95] + 0.1
    l_nar[95] = sma10_95 - 0.05

    st_nar = _make_stream_from_close(c_nar, o=o_nar, h=h_nar, l=l_nar, tick_size=0.01)
    ma_nar = compute_ma11_bilateral_kernel(st_nar, periods=(10, 20))
    rg_nar = compute_rail_geometry(st_nar, ma_nar.long, (10, 20), cfg)

    # Check exact algebraic identity rho_adv == 1 - dist_adv_b / G on all rail_open bars
    ro = rg_nar.rail_open
    assert int(np.sum(ro)) >= 20
    id_err = float(np.max(np.abs(rg_nar.rho_adv[ro] - (1.0 - ma_nar.long.dist_adv[20][ro] / rg_nar.gap_g[ro]))))
    assert id_err <= FLOAT_ABS_TOL

    # Narrow rail (~0.16..0.20) bar 90 (inside pierce) & bar 92 (outside hover +0.10 ATR) BOTH pass!
    assert 0.12 <= float(rg_nar.gap_g[90]) <= 0.25
    assert bool(rg_nar.rail_touch_valid[90]) is True
    assert bool(rg_nar.rail_open[92]) is True
    assert float(rg_nar.rho_adv[92]) < -0.35  # proves old rho_adv >= -0.30 would falsely reject!
    assert bool(rg_nar.hover_ok[92]) is True and bool(rg_nar.rail_touch_valid[92]) is True
    # +6 ATR exhaustion island at bar 95 rejected!
    assert bool(rg_nar.rail_open[95]) is True
    assert bool(rg_nar.close_island_ok[95]) is False
    assert bool(rg_nar.rail_touch_valid[95]) is False

    # Part B: Wide rail (G ~ 1.60) on (10, 20): mu = 0.32 => SMA_10 - SMA_20 = 1.60!
    c_wid = 500.0 + 0.32 * t
    o_wid = c_wid - 0.10
    h_wid = c_wid + 0.50
    l_wid = c_wid - 0.50
    sma10_w90 = float(np.mean(c_wid[81:91]))
    o_wid[90] = sma10_w90 + 0.05
    c_wid[90] = sma10_w90 + 0.35
    h_wid[90] = c_wid[90] + 0.05
    l_wid[90] = sma10_w90 - 0.50
    st_wid = _make_stream_from_close(c_wid, o=o_wid, h=h_wid, l=l_wid, tick_size=0.01)
    ma_wid = compute_ma11_bilateral_kernel(st_wid, periods=(10, 20))
    rg_wid = compute_rail_geometry(st_wid, ma_wid.long, (10, 20), cfg)
    assert 1.30 <= float(rg_wid.gap_g[90]) <= 1.90
    assert bool(rg_wid.rail_touch_valid[90]) is True

    # Part C (S3-G4): V-reversal sharp drop closing below SMA_20 while vel_20 > 0 and G > 0 -> zero-latency rail_break!
    c_brk = np.concatenate([np.full(50, 100.0), np.linspace(100.0, 130.0, 30), np.array([112.0])])
    st_brk = _make_stream_from_close(c_brk)
    ma_brk = compute_ma11_bilateral_kernel(st_brk, periods=(10, 20))
    rg_brk = compute_rail_geometry(st_brk, ma_brk.long, (10, 20), cfg)
    last_i = st_brk.n_bars - 1
    assert float(ma_brk.long.vel[20][last_i]) > 0.0
    assert float(rg_brk.gap_g[last_i]) > 0.0
    assert float(ma_brk.long.dist_c[20][last_i]) < 0.0
    assert bool(rg_brk.rail_break[last_i]) is True


def test_5_s3_g5_g6_live_shfe_ru2005_mirror_and_state_coverage() -> None:
    """S3-G5 & S3-G6: Mounted SHFE.ru2005 5m..240m full 7-state + state 0 coverage, exact 0.0 bilateral mirror,
    pre-2020 unlabeled rail calibration, and upstream 13-file SHA-256 conservation."""
    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    seen_states = set()
    with fw.active_scope("S3_TEST"):
        pre = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="pre")
        st_15 = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", "15m", repo_root=REPO_ROOT, firewall=fw)
        cfg_cal = calibrate_rail_quantiles_pre20([st_15], (10, 20))
        assert cfg_cal.c_open >= 0.0 and cfg_cal.z_max > 0.0

        for tf in ("5m", "15m", "30m", "60m", "240m"):
            st = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", tf, repo_root=REPO_ROOT, firewall=fw)
            assert st.max_close_ts is not None and st.max_close_ts < PRE20_CUTOFF_TS
            ma = compute_ma11_bilateral_kernel(st)
            cond = compute_pair55_conduction(st, ma, pairs=ALL_MA_PAIRS_55)
            assert cond.forbid_55_pair_parquet_materialization is True

            # Collect observed states on ready entries
            for sd in (cond.long, cond.short):
                valid_st = sd.state_code[sd.state_code != STATE_NOT_READY]
                seen_states.update(int(x) for x in np.unique(valid_st))

            # Exact bilateral mirror check on mirrored stream (all 55 pairs + w_coil_tilde + rail geometry!)
            st_m = _mirror_stream(st)
            ma_m = compute_ma11_bilateral_kernel(st_m)
            cond_m = compute_pair55_conduction(st_m, ma_m, pairs=ALL_MA_PAIRS_55)
            for c_orig, c_mir in ((cond.long, cond_m.short), (cond.short, cond_m.long)):
                assert np.array_equal(c_orig.state_code, c_mir.state_code)
                assert np.array_equal(c_orig.tau_break_obs_idx, c_mir.tau_break_obs_idx)
                for arr0, arr1 in ((c_orig.ratio, c_mir.ratio), (c_orig.gap_g, c_mir.gap_g)):
                    assert np.array_equal(np.isnan(arr0), np.isnan(arr1))
                    vm = ~np.isnan(arr0)
                    if np.any(vm):
                        assert float(np.max(np.abs(arr0[vm] - arr1[vm]))) == 0.0

            w0 = compute_w_coil_tilde(st, (5, 10, 20))
            w1 = compute_w_coil_tilde(st_m, (5, 10, 20))
            assert np.array_equal(np.isnan(w0), np.isnan(w1))
            vm_w = ~np.isnan(w0)
            if np.any(vm_w):
                assert float(np.max(np.abs(w0[vm_w] - w1[vm_w]))) == 0.0

            rg0 = compute_rail_geometry(st, ma.long, (10, 20), cfg_cal)
            rg1 = compute_rail_geometry(st_m, ma_m.short, (10, 20), cfg_cal)
            assert np.array_equal(rg0.rail_open, rg1.rail_open)
            assert np.array_equal(rg0.rail_touch_valid, rg1.rail_touch_valid)
            assert np.array_equal(rg0.rail_break, rg1.rail_break)
            assert np.array_equal(np.isnan(rg0.rho_adv), np.isnan(rg1.rho_adv))
            vm_r = ~np.isnan(rg0.rho_adv)
            if np.any(vm_r):
                assert float(np.max(np.abs(rg0.rho_adv[vm_r] - rg1.rho_adv[vm_r]))) == 0.0

        post = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="post")
        assert verify_dual_sha256_match(pre, post)["all_passed"] is True

    # Confirm all 8 states (0..7) observed on real mounted SHFE.ru2005 multi-TF data!
    expected_states = {
        STATE_BROKEN_OR_OPPOSITE,
        STATE_STEADY_CRUISE_AB,
        STATE_PULLBACK_IN_CRUISE_AB,
        STATE_S_RELAY_AB,
        STATE_RIGHT_CENSORED_B,
        STATE_ORDERED_AB,
        STATE_SIMULTANEOUS_AB,
        STATE_TRUE_REVERSED_BA,
    }
    assert expected_states.issubset(seen_states), f"Missing states: {expected_states - seen_states}"
