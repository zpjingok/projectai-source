"""Stage 2 unit tests for D13-MT1-EXT-V3-01 (V2.2):
11-MA bilateral dimensionally homogeneous atomic kernel & V2.2 symmetric hysteresis dual-clock latch.

Verifies all Stage 2 gates (S2-G1..S2-G6):
- S2-G1: Exact closed-form RW variances (<= 1e-11), z_curv == 0.0 (<= 1e-12) on oscillating-vol linear trend,
         and vel == i_act - i_drop identity <= 1e-15 across all 11 MAs.
- S2-G2: V2.2 dual-regime Gaussian RW homogeneity:
         (a) unit-sigma denominator: Std(z_curv), Std(z_close), Std(z_tw_m3) in [0.85, 1.15] across p=3..600;
         (b) Brownian OHLC empirical ATR60 denominator: max_p(Std)/min_p(Std) <= 1.15 across p=3..600.
- S2-G3: 5-green-bar short-squeeze drop-off illusion -> s=-1 has L_act == 0 & passive_dropoff_drift == True.
- S2-G4: Single-red-bar pause latch recovery (0->1 next bar), 1-tick v==0 & i_act>0 hold during cruise,
         AND V2.2 R1 strict falling-edge tau_weak_obs_idx immunity to passive vel flicker while L_act == 0.
- S2-G5 & S2-G6: Mounted SHFE.ru2005 5m/15m/30m/60m/240m multi-TF check, 100% bilateral mirror symmetry
         (max_abs_diff == 0.0 across all features & clock indices), and upstream SHA-256 conservation.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import List

import numpy as np

CARD_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding_mt1_v3 import (
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    RuntimeInputFirewall,
    verify_dual_sha256_match,
    verify_upstream_readonly_sha256,
)
from src.ext_v3_ma11_kernel import (
    compute_ma11_bilateral_kernel,
    phi_spread_var,
    psi_close_var,
    psi_plus_act_var,
    tailwind_prop_window,
    tailwind_short_window,
    upsilon_tailwind_var,
)
from src.mt1_stream_loader import ObsBlockStream, build_obs_block_stream, load_tq_contract_stream


def _make_synth_stream(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    tick_size: float = 0.01,
    bar_sec: int = 900,
    symbol: str = "OILUSD",
    timeframe: str = "15m",
) -> ObsBlockStream:
    n = len(c)
    base_ts = 1546819200 - n * bar_sec  # strictly < 2020-01-01
    ots = [base_ts + i * bar_sec for i in range(n)]
    cts = [x + bar_sec for x in ots]
    return build_obs_block_stream(
        symbol=symbol,
        timeframe=timeframe,
        market_profile="FX_CFD_DAILY_SETTLE",
        tick_size=tick_size,
        open_ts=ots,
        close_ts=cts,
        contract_id=[symbol] * n,
        open_prices=o,
        high_prices=h,
        low_prices=l,
        close_prices=c,
        cutoff_mode="reject",
    )


def _mirror_stream(st: ObsBlockStream) -> ObsBlockStream:
    """Create exact price-mirrored stream P' = M - P (H' = M - L, L' = M - H)."""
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


def test_1_s2_g1_closed_form_variances_curvature_and_vel_identity() -> None:
    """S2-G1: Four closed-form RW variances exact <= 1e-11; oscillating-vol linear trend max(|z_curv|) <= 1e-12;
    vel == i_act - i_drop <= 1e-15 across all 11 MAs (including p=168)."""
    for i, a in enumerate(MA_PERIODS_11):
        ex_psi = sum(((a - r) / a) ** 2 for r in range(1, a))
        assert abs(ex_psi - psi_close_var(a)) <= 1e-11
        assert abs((1.0 + ex_psi) - psi_plus_act_var(a)) <= 1e-11
        for m in {1, tailwind_short_window(a), tailwind_prop_window(a)}:
            w = np.zeros(a)
            for r in range(1, m + 1):
                for j in range(1, a - r + 1):
                    w[j] += 1.0 / m
            ex_ups = float(np.sum(w[1:] ** 2))
            assert abs(ex_ups - upsilon_tailwind_var(a, m)) <= 1e-11
        for b in MA_PERIODS_11[i + 1 :]:
            ex_phi = 0.0
            for r in range(1, b):
                wb = (b - r) / b
                wa = (a - r) / a if r < a else 0.0
                ex_phi += (wb - wa) ** 2
            assert abs(ex_phi - phi_spread_var(a, b)) <= 1e-11

    # Linear trend with wildly oscillating volatility (ATR60 oscillates >10x)
    t = np.arange(1200, dtype=np.float64)
    c = 5000.0 + 3.75 * t
    half_rng = np.round(50.0 + 45.0 * np.sin(t / 19.0), 2)
    h = c + half_rng
    l = c - half_rng
    st = _make_synth_stream(c, h, l, c, tick_size=0.01)
    # Confirm ATR60 actually oscillates substantially
    a_ready = st.safe_atr60_int[st.streak_valid >= 61]
    assert float(np.max(a_ready) / np.min(a_ready)) > 1.5

    res = compute_ma11_bilateral_kernel(st)
    for side in (res.long, res.short):
        for p in MA_PERIODS_11:
            rc = side.ready_curv[p]
            assert int(np.sum(rc)) > 100
            max_curv = float(np.max(np.abs(side.z_curv[p][rc])))
            assert max_curv <= 1e-12, f"p={p} dir={side.direction} max_curv={max_curv}"

            rv = side.ready_vel[p]
            assert int(np.sum(rv)) > 100
            v_err = float(np.max(np.abs(side.vel[p][rv] - (side.i_act[p][rv] - side.i_drop[p][rv]))))
            assert v_err <= 1e-15, f"p={p} dir={side.direction} vel_id_err={v_err}"
            # Also verify d_past == -i_drop exactly
            assert float(np.max(np.abs(side.d_past[p][rv] + side.i_drop[p][rv]))) == 0.0


def test_2_s2_g2_dual_regime_gaussian_rw_homogeneity() -> None:
    """S2-G2 (V2.2 R2):
    Regime A (unit-sigma denominator): Std(z_curv), Std(z_close), Std(z_tw_m3) in [0.85, 1.15] for all p in 3..600;
    Regime B (Brownian OHLC empirical ATR60): cross-period max_p(Std)/min_p(Std) <= 1.15 across all 11 MAs."""
    rng = np.random.default_rng(20261223)
    n_paths, path_len = 25, 2200
    sigma = 1.0

    # Accumulate samples per p across independent paths (bounded memory, low autocorrelation bias for p=600)
    unit_samples = {k: {p: [] for p in MA_PERIODS_11} for k in ("curv", "close", "tw_m3")}
    atr_samples = {k: {p: [] for p in MA_PERIODS_11} for k in ("curv", "close", "tw_m3")}

    for _ in range(n_paths):
        sub = rng.normal(0.0, sigma / math.sqrt(16.0), size=(path_len, 16))
        sub_path = np.cumsum(sub, axis=1)
        c = 1000.0 + np.cumsum(sub_path[:, -1])
        o = np.empty_like(c)
        o[0] = 1000.0
        o[1:] = c[:-1]
        h = o + np.maximum(0.0, sub_path.max(axis=1))
        l = o + np.minimum(0.0, sub_path.min(axis=1))
        st = _make_synth_stream(o, h, l, c, tick_size=0.0001)

        # Regime A: unit-sigma theoretical denominator
        unit_denom = np.full(st.n_bars, sigma * float(PRICE_SCALE), dtype=np.float64)
        res_u = compute_ma11_bilateral_kernel(st, denom_override_int=unit_denom)
        # Regime B: empirical ATR60 denominator
        res_a = compute_ma11_bilateral_kernel(st)

        for p in MA_PERIODS_11:
            rc = res_u.long.ready_curv[p]
            rd = res_u.long.ready_dist[p]
            rv = res_u.long.ready_vel[p]
            unit_samples["curv"][p].append(res_u.long.z_curv[p][rc])
            unit_samples["close"][p].append(res_u.long.z_close[p][rd])
            unit_samples["tw_m3"][p].append(res_u.long.z_tw_m3[p][rv])
            atr_samples["curv"][p].append(res_a.long.z_curv[p][rc])
            atr_samples["close"][p].append(res_a.long.z_close[p][rd])
            atr_samples["tw_m3"][p].append(res_a.long.z_tw_m3[p][rv])

    for stat in ("curv", "close", "tw_m3"):
        atr_stds: List[float] = []
        for p in MA_PERIODS_11:
            u_std = float(np.std(np.concatenate(unit_samples[stat][p])))
            assert 0.85 <= u_std <= 1.15, f"Regime A {stat} p={p} std={u_std}"
            atr_stds.append(float(np.std(np.concatenate(atr_samples[stat][p]))))
        ratio = max(atr_stds) / min(atr_stds)
        assert ratio <= 1.15, f"Regime B {stat} max/min ratio={ratio}"


def test_3_s2_g3_short_squeeze_dropoff_illusion_blocked() -> None:
    """S2-G3: 5 green bars squeezing up while 10-bar-old spike rolls out -> s=-1 has L_act == 0 & passive_dropoff_drift == True."""
    # Prepend 60 warmup bars at 105 so ATR60 is ready before the squeeze bar
    prefix = np.full(60, 105.0)
    squeeze = np.array([105, 105, 105, 105, 105, 130, 102, 100, 100, 100, 100, 104, 108, 112, 116, 120], dtype=np.float64)
    c = np.concatenate([prefix, squeeze])
    o = np.empty_like(c)
    o[0] = 105.0
    o[1:] = c[:-1]
    h = np.maximum(o, c) + 0.5
    l = np.minimum(o, c) - 0.5
    st = _make_synth_stream(o, h, l, c, tick_size=0.01)
    res = compute_ma11_bilateral_kernel(st, periods=(10,))

    t_sq = 60 + 15  # C=120, C[t-10]=130, 5th consecutive green bar
    sh = res.short
    assert bool(sh.ready_vel[10][t_sq]) is True
    assert float(sh.vel[10][t_sq]) > 0.0
    assert float(sh.i_act[10][t_sq]) < 0.0
    assert bool(sh.passive_dropoff_drift[10][t_sq]) is True
    assert int(sh.l_act[10][t_sq]) == 0


def test_4_s2_g4_single_red_pause_recovery_v0_hold_and_r1_weak_clock() -> None:
    """S2-G4:
    1) Slow MA20 enters vel>0 & i_act>0 on single small red bar -> waits at L=0 -> next green bar latches 0->1.
    2) Single 1-tick vel==0 & i_act>0 bar during cruise keeps L_act == 1.
    3) V2.2 R1: During pullback (L_act == 0), a passive drop-off vel>0 -> vel<=0 flicker MUST NOT overwrite tau_weak_obs_idx."""
    # Case 1: Single red pause recovery on MA20 (after 60-bar warmup)
    warmup = np.full(55, 120.0)
    body = np.array(
        list(np.linspace(118.0, 100.0, 15))
        + [101.0, 103.0, 106.0, 109.0, 112.0, 113.5, 114.5, 115.3]
        + [114.9]  # idx 55 + 23 = 78: small red bar where vel>0 & i_act>0 but B_cond==False!
        + list(np.linspace(116.0, 145.0, 30))
    )
    c1 = np.concatenate([warmup, body])
    o1 = c1.copy()
    o1[78] = 115.3  # red body + lower close -> B_cond False at idx 78
    h1 = np.maximum(o1, c1) + 0.5
    l1 = np.minimum(o1, c1) - 0.5
    st1 = _make_synth_stream(o1, h1, l1, c1, tick_size=0.01)
    r1 = compute_ma11_bilateral_kernel(st1, periods=(20,)).long

    assert float(r1.vel[20][78]) > 0.0 and float(r1.i_act[20][78]) > 0.0
    assert int(r1.l_act[20][78]) == 0
    assert int(r1.l_act[20][79]) == 1
    assert int(r1.tau_act_obs_idx[20][79]) == 79

    # Case 2: Single bar with exact vel == 0 & i_act > 0 during cruise keeps L_act == 1
    c2 = np.array(
        [100.0] * 60
        + [110.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0, 108.0, 109.0, 110.0, 110.0, 112.0]
    )
    o2 = np.empty_like(c2)
    o2[0] = 100.0
    o2[1:] = c2[:-1]
    h2 = np.maximum(o2, c2) + 0.2
    l2 = np.minimum(o2, c2) - 0.2
    st2 = _make_synth_stream(o2, h2, l2, c2, tick_size=0.01)
    r2 = compute_ma11_bilateral_kernel(st2, periods=(10,)).long
    # At idx 69: C=110, C[59]=100 -> L=1. At idx 70: C=110 == C[60]=110 -> vel==0, i_act>0 -> MUST hold L=1!
    assert int(r2.l_act[10][69]) == 1
    assert float(r2.vel[10][70]) == 0.0 and float(r2.i_act[10][70]) > 0.0
    assert int(r2.l_act[10][70]) == 1
    assert int(r2.tau_weak_obs_idx[10][70]) == -1

    # Case 3 (V2.2 R1): After 1->0 falling edge sets tau_weak_obs_idx, a passive vel>0 -> vel<=0 flicker
    # while L_act == 0 MUST NOT alter tau_weak_obs_idx!
    # Setup: uptrend -> L_act=1 -> sharp drop causes 1->0 at t_drop -> low bar rolls out causing brief passive
    # vel > 0 (with i_act <= 0, so L_act stays 0!) -> next bar vel <= 0 -> tau_weak MUST stay == t_drop!
    c3 = np.concatenate(
        [
            np.full(55, 100.0),
            np.linspace(101.0, 120.0, 12),        # 55..66: strong uptrend, L_act=1 on MA10
            np.array([115.0, 95.0, 108.0, 108.0, 108.0, 108.0, 108.0, 108.0, 108.0, 108.0, 108.0]),  # 67..77: drop at 68 (95), then flat 108 < SMA10
            np.array([105.0, 105.0, 105.0]),      # 78..80: at 78, C[68]=95 rolls out -> C[78]=105 > 95 => vel>0 while C[78]=105 <= SMA10_prev=106.7 => passive drift! At 79, C[69]=108 rolls out -> C[79]=105 < 108 => vel<0!
        ]
    )
    o3 = c3.copy()
    h3 = c3 + 0.5
    l3 = c3 - 0.5
    st3 = _make_synth_stream(o3, h3, l3, c3, tick_size=0.01)
    r3 = compute_ma11_bilateral_kernel(st3, periods=(10,)).long
    # Verify falling edge occurred at idx 67 or 68, passive drift flicker occurred at idx 78, vel<0 at idx 79,
    # and tau_weak_obs_idx remained 100% frozen across 77 -> 78 -> 79!
    assert int(r3.l_act[10][66]) == 1
    assert int(r3.l_act[10][77]) == 0
    weak_before = int(r3.tau_weak_obs_idx[10][77])
    assert weak_before in (67, 68)
    assert bool(r3.passive_dropoff_drift[10][78]) is True and int(r3.l_act[10][78]) == 0
    assert float(r3.vel[10][79]) < 0.0 and int(r3.l_act[10][79]) == 0
    assert int(r3.tau_weak_obs_idx[10][78]) == weak_before
    assert int(r3.tau_weak_obs_idx[10][79]) == weak_before


def test_5_s2_g5_g6_bilateral_mirror_and_live_shfe_ru2005_multi_tf() -> None:
    """S2-G5 & S2-G6: 100% exact bilateral mirror symmetry (diff == 0.0) & live SHFE.ru2005 5m..240m audit."""
    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope("S2_TEST"):
        pre = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="pre")
        for tf in ("5m", "15m", "30m", "60m", "240m"):
            st = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", tf, repo_root=REPO_ROOT, firewall=fw)
            assert st.max_close_ts is not None and st.max_close_ts < PRE20_CUTOFF_TS
            res = compute_ma11_bilateral_kernel(st)
            st_mir = _mirror_stream(st)
            res_mir = compute_ma11_bilateral_kernel(st_mir)

            # Mirror symmetry: res.short on original === res_mir.long on mirrored stream (max_abs_diff == 0.0!)
            # and res.long on original === res_mir.short on mirrored stream!
            for orig_s, mir_s in ((res.short, res_mir.long), (res.long, res_mir.short)):
                for bar_attr in ("bar_body_atr60", "clv_dir"):
                    a0 = getattr(orig_s, bar_attr)
                    a1 = getattr(mir_s, bar_attr)
                    assert np.array_equal(np.isnan(a0), np.isnan(a1))
                    vm = ~np.isnan(a0)
                    if np.any(vm):
                        assert float(np.max(np.abs(a0[vm] - a1[vm]))) == 0.0

                for p in MA_PERIODS_11:
                    # Exact float mirror diff == 0.0 on all 13 float feature arrays
                    for attr in (
                        "z_curv",
                        "i_act",
                        "i_drop",
                        "d_past",
                        "vel",
                        "tw_m3",
                        "tw_prop",
                        "z_vel",
                        "z_act",
                        "z_past",
                        "z_tw_m3",
                        "z_tw_prop",
                        "dist_c",
                        "z_close",
                        "dist_adv",
                        "z_adv",
                    ):
                        a0 = getattr(orig_s, attr)[p]
                        a1 = getattr(mir_s, attr)[p]
                        assert np.array_equal(np.isnan(a0), np.isnan(a1))
                        vm = ~np.isnan(a0)
                        if np.any(vm):
                            assert float(np.max(np.abs(a0[vm] - a1[vm]))) == 0.0
                            assert not np.any(np.isinf(a0[vm]))

                    # Exact discrete/clock mirror equality
                    assert np.array_equal(orig_s.passive_dropoff_drift[p], mir_s.passive_dropoff_drift[p])
                    assert np.array_equal(orig_s.l_act[p], mir_s.l_act[p])
                    assert np.array_equal(orig_s.laminar_from_ready[p], mir_s.laminar_from_ready[p])
                    assert np.array_equal(orig_s.tau_act_obs_idx[p], mir_s.tau_act_obs_idx[p])
                    assert np.array_equal(orig_s.tau_weak_obs_idx[p], mir_s.tau_weak_obs_idx[p])

                    # Clock invariant: whenever L_act == 1, tau_act_obs_idx > tau_weak_obs_idx and tau_act_obs_idx >= 0
                    l1 = orig_s.l_act[p] == 1
                    if np.any(l1):
                        assert np.all(orig_s.tau_act_obs_idx[p][l1] >= 0)
                        assert np.all(orig_s.tau_act_obs_idx[p][l1] > orig_s.tau_weak_obs_idx[p][l1])

        post = verify_upstream_readonly_sha256(repo_root=REPO_ROOT, phase="post")
        assert verify_dual_sha256_match(pre, post)["all_passed"] is True
