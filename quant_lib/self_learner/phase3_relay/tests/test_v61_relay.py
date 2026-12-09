"""Stage A Adversarial Unit Tests for `self_learner v6.1` Stage-1 (`UT-61-01 ~ UT-61-13`)."""
from __future__ import annotations

import gc
import resource
import sys
import unittest
import warnings
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    InstrumentCostSpec,
    OHLCVSeries,
    build_ohlc_series_from_arrays,
)
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.wide_context_features import (
    CORE_18_FEATURE_NAMES,
    SeriesFeatureCache,
    compute_wide_context_18d,
)
from quant_lib.self_learner.phase3_relay.compound_objective import (
    assert_pre2025_boundary,
    evaluate_compound_metrics,
    score_compound_candidates,
)
from quant_lib.self_learner.phase3_relay.entry_meta_learner import (
    EntryMetaLearner,
    load_v60_atlas_baseline,
)
from quant_lib.self_learner.phase3_relay.portfolio_sim_v61 import (
    PortfolioTradeCandidate,
    simulate_v61_portfolio,
)
from quant_lib.self_learner.phase3_relay.regime_exit_router import (
    ExitPolicySpec,
    FoldRegimeQuantiles,
    REGIME_I_ID,
    REGIME_II_ID,
    REGIME_III_ID,
    RegimeCapacityWarning,
    RegimeRegistry,
    RegimeSpec,
    RelayPolicySpec,
    WaveRelayEngine,
    simulate_regime_exit_trade,
    upgrade_ma_ladder,
)
from quant_lib.self_learner.phase3_relay.scale_isomorphic_dedup import (
    aggregate_wave_cluster_means,
    assign_causal_wave_clusters,
    physical_span_tuple,
)
from quant_lib.self_learner.phase3_relay.scratch_timing_learner import (
    MonotonicScratchAdvantageModel,
    ScratchTimingLearner,
    ScratchTrainingSample,
    extract_post_entry_trajectory,
)

F18 = {n: i for i, n in enumerate(CORE_18_FEATURE_NAMES)}


def _make_cost_spec(tick: float = 1.0, fee_ticks: float = 0.25) -> InstrumentCostSpec:
    return InstrumentCostSpec(
        code="TEST.sym",
        name="TestSymbol",
        tick=float(tick),
        sector="test",
        fee_intraday_ticks=float(fee_ticks),
        fee_overnight_ticks=float(fee_ticks),
    )


def _make_series(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    *,
    tf: str = "60m",
    tf_sec: int = 3600,
    start_ts: int = 1609459200,  # 2021-01-01 UTC
    tick: float = 1.0,
    fee_ticks: float = 0.25,
    limit_lock_dir: np.ndarray | None = None,
) -> OHLCVSeries:
    n = len(closes)
    o_ts = start_ts + np.arange(n, dtype=np.int64) * tf_sec
    c_ts = o_ts + tf_sec
    ser = build_ohlc_series_from_arrays(
        symbol="TEST.sym",
        timeframe=tf,
        open_ts=o_ts,
        open_p=np.asarray(opens, dtype=np.float64),
        high_p=np.asarray(highs, dtype=np.float64),
        low_p=np.asarray(lows, dtype=np.float64),
        close_p=np.asarray(closes, dtype=np.float64),
        cost_spec=_make_cost_spec(tick=tick, fee_ticks=fee_ticks),
        close_ts=c_ts,
        is_24x7=True,
        has_price_limits=False,
    )
    if limit_lock_dir is not None:
        ser = OHLCVSeries(
            symbol=ser.symbol,
            code=ser.code,
            timeframe=ser.timeframe,
            tf_seconds=ser.tf_seconds,
            open_ts=ser.open_ts,
            close_ts=ser.close_ts,
            open=ser.open,
            high=ser.high,
            low=ser.low,
            close=ser.close,
            is_limit_lock=(limit_lock_dir != 0),
            cost_spec=ser.cost_spec,
            limit_lock_dir=np.asarray(limit_lock_dir, dtype=np.int8),
            eval_window_mask=ser.eval_window_mask,
        )
    return ser


def _make_5m_sub_from_60m(
    parent: OHLCVSeries,
    *,
    override_bar_idx: int | None = None,
    override_sub_ohlc: list[tuple[float, float, float, float]] | None = None,
) -> OHLCVSeries:
    """Build exact 12 x 5m sub-bars per 60m parent bar matching parent H/L envelopes."""
    sub_o, sub_h, sub_l, sub_c, sub_ots, sub_cts = [], [], [], [], [], []
    for i in range(parent.n):
        bo = int(parent.open_ts[i])
        if override_bar_idx is not None and i == override_bar_idx and override_sub_ohlc is not None:
            assert len(override_sub_ohlc) == 12
            for m, (so, sh, sl, sc) in enumerate(override_sub_ohlc):
                sub_ots.append(bo + m * 300)
                sub_cts.append(bo + (m + 1) * 300)
                sub_o.append(so)
                sub_h.append(sh)
                sub_l.append(sl)
                sub_c.append(sc)
        else:
            op, hi, lo, cl = float(parent.open[i]), float(parent.high[i]), float(parent.low[i]), float(parent.close[i])
            for m in range(12):
                sub_ots.append(bo + m * 300)
                sub_cts.append(bo + (m + 1) * 300)
                t0 = op + (cl - op) * (m / 12.0)
                t1 = op + (cl - op) * ((m + 1) / 12.0)
                sh = hi if m == 5 else max(t0, t1)
                sl = lo if m == 6 else min(t0, t1)
                sub_o.append(t0)
                sub_h.append(sh)
                sub_l.append(sl)
                sub_c.append(t1)
    return build_ohlc_series_from_arrays(
        symbol=parent.symbol,
        timeframe="5m",
        open_ts=np.array(sub_ots, dtype=np.int64),
        open_p=np.array(sub_o, dtype=np.float64),
        high_p=np.array(sub_h, dtype=np.float64),
        low_p=np.array(sub_l, dtype=np.float64),
        close_p=np.array(sub_c, dtype=np.float64),
        cost_spec=parent.cost_spec,
        close_ts=np.array(sub_cts, dtype=np.int64),
        is_24x7=True,
        has_price_limits=False,
    )


def test_ut_61_01_intrabar_minus_1r_anti_cheat_lock() -> None:
    """UT-61-01: Bar 2 dips below -1.0R intra-bar (5m sub-bars) then recovers to -0.15R close ->
    MUST settle as -1.0R stop, NEVER eligible for a fake -0.15R close-bar scratch!"""
    n = 40
    o = np.full(n, 1000.0)
    h = np.full(n, 1005.0)
    l = np.full(n, 995.0)
    c = np.full(n, 1000.0)
    t_idx = 15
    r_struct = 20.0  # -1.0R at 980.0

    # Bar k=1 (idx 16): quiet entry open=1000, range [992, 1006], close=998
    o[16], h[16], l[16], c[16] = 1000.0, 1006.0, 992.0, 998.0
    # Bar k=2 (idx 17): dips to 976 (<-1.0R=980!) intra-bar, closes back at 997 (-0.15R!)
    o[17], h[17], l[17], c[17] = 998.0, 1002.0, 976.0, 997.0
    # Construct explicit 5m sub-bars for bar 17 showing sub-bar 3 plunging to 976 then bouncing to 997
    sub_17 = [(998.0, 1002.0, 995.0, 996.0)] * 2
    sub_17.append((996.0, 996.0, 976.0, 982.0))  # hits -1.2R (< -1.0R!)
    sub_17.extend([(982.0, 998.0, 982.0, 997.0)] * 9)

    parent = _make_series(o, h, l, c)
    sub = _make_5m_sub_from_60m(parent, override_bar_idx=17, override_sub_ohlc=sub_17)

    traj = extract_post_entry_trajectory(
        parent, t_idx, sgn=1, r_struct=r_struct, f_period=5, atr14_t=10.0, sub_series=sub
    )
    assert traj.alive_at_close[1] is True
    assert traj.alive_at_close[2] is False, "Bar 2 breached -1.0R intra-bar; MUST NOT be alive for scratch!"
    assert traj.first_stop_k == 2
    assert traj.intrabar_sl_fill_2t is not None and traj.intrabar_sl_fill_2t <= -1.0

    # Even if forced scratch_decision_k=2 on simulate_regime_exit_trade, SL must fire first!
    reg = RegimeRegistry()
    res = simulate_regime_exit_trade(
        parent, t_idx, sgn=1, r_struct=r_struct, f_period=5, atr14_t=10.0, min_wall_atr=5.0,
        regime_spec=reg.get(REGIME_II_ID), scratch_decision_k=2, sub_series=sub,
    )
    assert res.triggered_scratch is False
    assert res.exit_reason == "sl"
    assert res.net_2t_2lot <= -1.0


def test_ut_61_02_scratch_next_open_and_c05_limit_lock_deferral() -> None:
    """UT-61-02: Scratch triggered at k=2 close, bar k+1 is locked limit-down (-1) ->
    must defer fill to first unlocked bar open minus adverse slippage (C-05)."""
    n = 35
    o = np.full(n, 1000.0)
    h = np.full(n, 1004.0)
    l = np.full(n, 996.0)
    c = np.full(n, 1000.0)
    lock_dir = np.zeros(n, dtype=np.int8)

    t_idx = 15
    r_struct = 50.0  # -1.0R = 950
    # k=1 (idx 16): entry=1000, close=998
    o[16], h[16], l[16], c[16] = 1000.0, 1004.0, 996.0, 998.0
    # k=2 (idx 17): close=996 (alive, scratch triggered at close of bar 17)
    o[17], h[17], l[17], c[17] = 998.0, 1000.0, 994.0, 996.0
    # k+1 (idx 18): adverse limit-down lock at 980 -> cannot exit here!
    o[18], h[18], l[18], c[18] = 980.0, 980.0, 980.0, 980.0
    lock_dir[18] = -1
    # k+2 (idx 19): unlocks at 965 -> real deferred exit = 965 - 2*tick = 963!
    o[19], h[19], l[19], c[19] = 965.0, 970.0, 960.0, 968.0
    lock_dir[19] = 0

    parent = _make_series(o, h, l, c, tick=1.0, fee_ticks=0.25, limit_lock_dir=lock_dir)
    traj = extract_post_entry_trajectory(
        parent, t_idx, sgn=1, r_struct=r_struct, f_period=5, atr14_t=10.0
    )
    assert traj.alive_at_close[2] is True
    # Raw deferred exit = (963 - 1000) / 50 = -0.74R; 2t cost = (0.5 + 4.0) / 50 = 0.09R -> -0.83R
    expected_raw = (963.0 - 1000.0) / r_struct
    c2_r = parent.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0) / r_struct
    assert abs(traj.scratch_net_2t[2] - (expected_raw - c2_r)) < 1e-9
    assert traj.scratch_hold_bars[2] == 4  # idx 19 - idx 15 = 4 (deferred past bar 18)


def test_ut_61_03_post_entry_psi_zero_future_lookahead() -> None:
    """UT-61-03: Mutating bars > t*+k to extreme crashes/spikes leaves Psi(t*, k) bit-identical."""
    rng = np.random.default_rng(7)
    n = 60
    c = 1000.0 + np.cumsum(rng.normal(0.0, 2.0, size=n))
    o = np.roll(c, 1)
    o[0] = c[0]
    h = np.maximum(o, c) + 2.0
    l = np.minimum(o, c) - 2.0

    t_idx = 25
    k_check = 3
    r_struct = 60.0  # wide so trade stays alive through k=3

    s_orig = _make_series(o, h, l, c)
    t_orig = extract_post_entry_trajectory(s_orig, t_idx, sgn=1, r_struct=r_struct, f_period=5, atr14_t=8.0)
    assert t_orig.alive_at_close[k_check] is True

    # Violently corrupt everything strictly AFTER t_idx + k_check
    o2, h2, l2, c2 = o.copy(), h.copy(), l.copy(), c.copy()
    o2[t_idx + k_check + 1 :] *= 5.0
    h2[t_idx + k_check + 1 :] *= 6.0
    l2[t_idx + k_check + 1 :] *= 0.2
    c2[t_idx + k_check + 1 :] *= 4.0
    s_mut = _make_series(o2, h2, l2, c2)
    t_mut = extract_post_entry_trajectory(s_mut, t_idx, sgn=1, r_struct=r_struct, f_period=5, atr14_t=8.0)

    assert t_mut.alive_at_close[k_check] is True
    assert np.allclose(t_orig.psi[k_check], t_mut.psi[k_check], atol=0.0, rtol=0.0)


def test_ut_61_04_monotonic_physical_constraint() -> None:
    """UT-61-04: Deteriorating unrealized_net_r & fast_ma_support_atr MUST monotonically increase Adv_scratch."""
    rng = np.random.default_rng(123)
    n_fit = 400
    X = rng.normal(0.0, 1.0, size=(n_fit, 6))
    # Synthetic noisy label with realistic sign structure
    y = -0.8 * X[:, 0] - 0.3 * X[:, 1] + 0.4 * X[:, 3] - 0.5 * X[:, 4] + 0.3 * X[:, 5] + rng.normal(0, 0.35, n_fit)
    model = MonotonicScratchAdvantageModel(max_depth=3, max_iter=60, random_state=42).fit(X, y)

    # Hold all other features constant; degrade unrealized_net_r (+0.20 -> -0.45) and fast_ma_support (+0.30 -> -0.60)
    steps = 10
    u_seq = np.linspace(0.20, -0.45, steps)
    s_seq = np.linspace(0.30, -0.60, steps)
    probe = np.zeros((steps, 6), dtype=np.float64)
    probe[:, 0] = u_seq
    probe[:, 1] = u_seq / 2.0  # launch velocity also degrades
    probe[:, 2] = 0.25
    probe[:, 3] = 0.20
    probe[:, 4] = s_seq
    probe[:, 5] = 0.35

    preds = model.predict(probe)
    diffs = np.diff(preds)
    assert np.all(diffs >= -1e-12), f"Monotonicity violated: preds={preds}"
    assert preds[-1] > preds[0], "Deteriorated state must yield strictly higher scratch advantage"


def test_ut_61_05_mirror_symmetry_and_positive_scale_invariance() -> None:
    """UT-61-05: Mirror `P' = K - P, sgn' = -sgn` and scale `P'' = 17.3 * P` produce < 1e-10 identical outputs."""
    rng = np.random.default_rng(99)
    n = 120
    base_c = 500.0 + np.cumsum(rng.normal(0.15, 2.5, size=n))
    base_o = np.roll(base_c, 1)
    base_o[0] = base_c[0]
    base_h = np.maximum(base_o, base_c) + rng.uniform(0.5, 3.0, size=n)
    base_l = np.minimum(base_o, base_c) - rng.uniform(0.5, 3.0, size=n)

    t_idx = 85
    r_struct = 18.0
    atr14 = 6.0
    K = 5000.0
    alpha = 17.3

    s_orig = _make_series(base_o, base_h, base_l, base_c, tick=0.5, fee_ticks=0.2)
    s_mirr = _make_series(K - base_o, K - base_l, K - base_h, K - base_c, tick=0.5, fee_ticks=0.2)
    s_scal = _make_series(
        alpha * base_o, alpha * base_h, alpha * base_l, alpha * base_c,
        tick=0.5 * alpha, fee_ticks=0.2,
    )

    tr_o = extract_post_entry_trajectory(s_orig, t_idx, 1, r_struct, 5, atr14)
    tr_m = extract_post_entry_trajectory(s_mirr, t_idx, -1, r_struct, 5, atr14)
    tr_s = extract_post_entry_trajectory(s_scal, t_idx, 1, r_struct * alpha, 5, atr14 * alpha)

    for k in (1, 2, 3, 4, 5, 6, 8):
        assert tr_o.alive_at_close[k] == tr_m.alive_at_close[k] == tr_s.alive_at_close[k]
        if tr_o.alive_at_close[k]:
            assert np.allclose(tr_o.psi[k], tr_m.psi[k], atol=1e-10)
            assert np.allclose(tr_o.psi[k], tr_s.psi[k], atol=1e-10)
            assert abs(tr_o.scratch_net_2t[k] - tr_m.scratch_net_2t[k]) < 1e-10
            assert abs(tr_o.scratch_net_2t[k] - tr_s.scratch_net_2t[k]) < 1e-10

    # Also verify regime routing + exit simulation invariance
    reg = RegimeRegistry()
    q_fold = FoldRegimeQuantiles(0.2, 0.2, 0.1, 2.0, 2.0, 100, 1609459200)
    fc_o = SeriesFeatureCache.from_arrays(open_ts=s_orig.open_ts, close_ts=s_orig.close_ts, open_p=s_orig.open, high_p=s_orig.high, low_p=s_orig.low, close_p=s_orig.close)
    fc_m = SeriesFeatureCache.from_arrays(open_ts=s_mirr.open_ts, close_ts=s_mirr.close_ts, open_p=s_mirr.open, high_p=s_mirr.high, low_p=s_mirr.low, close_p=s_mirr.close)
    fc_s = SeriesFeatureCache.from_arrays(open_ts=s_scal.open_ts, close_ts=s_scal.close_ts, open_p=s_scal.open, high_p=s_scal.high, low_p=s_scal.low, close_p=s_scal.close)

    x_o = compute_wide_context_18d(fc_o, t_idx, 1, (5, 10, 20))
    x_m = compute_wide_context_18d(fc_m, t_idx, -1, (5, 10, 20))
    x_s = compute_wide_context_18d(fc_s, t_idx, 1, (5, 10, 20))
    assert np.allclose(x_o, x_m, atol=1e-10)
    assert np.allclose(x_o, x_s, atol=1e-10)

    sp_o = reg.route_pre_entry(x_o, q_fold)
    sp_m = reg.route_pre_entry(x_m, q_fold)
    sp_s = reg.route_pre_entry(x_s, q_fold)
    assert sp_o.regime_id == sp_m.regime_id == sp_s.regime_id

    ex_o = simulate_regime_exit_trade(s_orig, t_idx, 1, r_struct, 5, atr14, 5.0, regime_spec=sp_o)
    ex_m = simulate_regime_exit_trade(s_mirr, t_idx, -1, r_struct, 5, atr14, 5.0, regime_spec=sp_m)
    ex_s = simulate_regime_exit_trade(s_scal, t_idx, 1, r_struct * alpha, 5, atr14 * alpha, 5.0, regime_spec=sp_s)
    assert abs(ex_o.net_2t_2lot - ex_m.net_2t_2lot) < 1e-10
    assert abs(ex_o.net_2t_2lot - ex_s.net_2t_2lot) < 1e-10
    assert ex_o.hold_bars == ex_m.hold_bars == ex_s.hold_bars


def test_ut_61_06_scale_isomorphic_dedup_reuse() -> None:
    """UT-61-06: 30m (10,20,35) & 60m (5,10,20) same-symbol same-dir collapse to 1 WaveCluster_id."""
    @dataclass
    class _Sig:
        symbol: str
        direction: int
        decision_close_ts: int
        timeframe: str
        ma_fms: tuple[int, int, int]
        initial_stop_ticks: float
        entry_edge_score: float

    sigs = [
        _Sig("SHFE.rb", 1, 1700000000, "30m", (10, 20, 35), 14.0, 0.72),
        _Sig("SHFE.rb", 1, 1700000000, "60m", (5, 10, 20), 24.0, 0.75),
    ]
    res = assign_causal_wave_clusters(sigs, min_stop_ticks=10.0)
    assert res[0].wave_cluster_id == res[1].wave_cluster_id
    assert sum(1 for a in res if a.is_cluster_primary) == 1
    assert res[0].is_cluster_primary is True  # tighter valid micro-stop 30m preferred
    assert physical_span_tuple("30m", (10, 20, 35)) == (300, 600, 1050)
    cids, cmeans, cts = aggregate_wave_cluster_means(res, [1.5, 0.5], [1700000000, 1700000000])
    assert len(cids) == 1 and abs(float(cmeans[0]) - 1.0) < 1e-12


def test_ut_61_08_wave_relay_zero_risk_stacking_lock() -> None:
    """UT-61-08: Regime II requires 100% flat exit before relay; Regime III requires first half TP
    AND runner stop >= 0.0R + 2t (base naked risk == 0.0u); same_symbol_net_risk_u <= 1.0u always."""
    n = 90
    c = np.zeros(n, dtype=np.float64)
    for i in range(60):
        c[i] = 1000.0 + i * 2.5
    pb_vals = [1144.0, 1138.0, 1132.0, 1128.0, 1126.0, 1127.0, 1129.0, 1131.0]
    for k, v in enumerate(pb_vals):
        c[60 + k] = v
    c[68] = 1152.0
    for i in range(69, n):
        c[i] = 1152.0 + (i - 68) * 2.0
    o = np.roll(c, 1)
    o[0] = c[0]
    o[68] = 1132.0
    h = np.maximum(o, c) + 2.0
    l = np.minimum(o, c) - 2.0
    h[68] = 1153.0
    l[68] = 1131.0

    ser = _make_series(o, h, l, c, tf="60m", tf_sec=3600, tick=1.0, fee_ticks=0.2)
    atr14 = np.full(n, 20.0, dtype=np.float64)
    engine = WaveRelayEngine()

    # 1. Regime I never activates watch
    assert engine.activate_watch(
        symbol="SHFE.rb", direction=1, regime_id=REGIME_I_ID, prev_ladder=(5, 10, 20),
        exit_bar_idx=60, exit_ts=int(ser.close_ts[60]), realized_r=1.6, wave_extreme_px=1150.0,
    ) is None

    # 2. Regime II blocked before prev_exit_ts
    ws_ii = engine.activate_watch(
        symbol="SHFE.rb", direction=1, regime_id=REGIME_II_ID, prev_ladder=(5, 10, 20),
        exit_bar_idx=60, exit_ts=int(ser.open_ts[75]),
        realized_r=2.1, wave_extreme_px=1150.0, has_active_runner=False,
    )
    assert ws_ii is not None and ws_ii.next_ladder == (10, 20, 35)
    assert engine.check_reentry_at_bar(ser, 68, "SHFE.rb", 1, atr14_arr=atr14) is None

    # Regime II allowed after 100% flat exit confirmation
    engine.activate_watch(
        symbol="SHFE.rb", direction=1, regime_id=REGIME_II_ID, prev_ladder=(5, 10, 20),
        exit_bar_idx=60, exit_ts=int(ser.close_ts[60]), realized_r=2.1, wave_extreme_px=1150.0,
        has_active_runner=False,
    )
    trig_ii = engine.check_reentry_at_bar(ser, 68, "SHFE.rb", 1, atr14_arr=atr14)
    assert trig_ii is not None
    assert trig_ii.next_ladder == (10, 20, 35)
    assert trig_ii.leg_index == 2
    assert trig_ii.total_symbol_net_risk_u <= 1.0 + 1e-9

    # 3. Regime III blocked when runner stop < 0.0R + 2t
    engine.activate_watch(
        symbol="SHFE.rb", direction=1, regime_id=REGIME_III_ID, prev_ladder=(5, 10, 20),
        exit_bar_idx=60, exit_ts=int(ser.close_ts[60]), realized_r=2.0, wave_extreme_px=1150.0,
        has_active_runner=True, runner_first_half_exited=True, runner_stop_r=-0.50, cost_2t_r=0.04,
    )
    assert engine.check_reentry_at_bar(ser, 68, "SHFE.rb", 1, atr14_arr=atr14) is None

    # Regime III allowed when first half TP done AND runner stop >= 0.0R + 2t (base naked risk == 0.0u)
    engine.activate_watch(
        symbol="SHFE.rb", direction=1, regime_id=REGIME_III_ID, prev_ladder=(5, 10, 20),
        exit_bar_idx=60, exit_ts=int(ser.close_ts[60]), realized_r=2.0, wave_extreme_px=1150.0,
        has_active_runner=True, runner_first_half_exited=True, runner_stop_r=0.15, cost_2t_r=0.04,
    )
    trig_iii = engine.check_reentry_at_bar(ser, 68, "SHFE.rb", 1, atr14_arr=atr14, requested_relay_u=0.8)
    assert trig_iii is not None
    assert trig_iii.total_symbol_net_risk_u <= 1.0 + 1e-9

    # 4. Max relay legs = 3 fuse
    assert engine.activate_watch(
        symbol="SHFE.rb", direction=1, regime_id=REGIME_II_ID, prev_ladder=(10, 20, 35),
        exit_bar_idx=68, exit_ts=int(ser.close_ts[68]), realized_r=2.0, wave_extreme_px=1160.0,
        leg_index=3,
    ) is None
    assert upgrade_ma_ladder((10, 20, 35)) == (20, 35, 50)

    # 5a. Portfolio simulator blocks un-breakeven Regime III relay (base still exposed at 1.0u)
    cands = [
        PortfolioTradeCandidate(
            symbol="SHFE.rb", contract="SHFE.rb2405", timeframe="60m", ma_fms=(5, 10, 20),
            decision_close_ts=1700000000, entry_ts=1700003600, exit_ts=1700050000,
            direction=1, initial_stop_ticks=15.0, regime_id=REGIME_III_ID, hold_bars=12,
            net_1t_2lot=1.8, net_2t_2lot=1.7, net_1t_1lot=1.6, net_2t_1lot=1.5,
            risk_u=1.0, is_relay_leg=False, base_risk_u_at_entry=0.0, edge_score=0.8,
            breakeven_ts=None,
        ),
        PortfolioTradeCandidate(
            symbol="SHFE.rb", contract="SHFE.rb2405", timeframe="60m", ma_fms=(10, 20, 35),
            decision_close_ts=1700010000, entry_ts=1700013600, exit_ts=1700060000,
            direction=1, initial_stop_ticks=15.0, regime_id=REGIME_III_ID, hold_bars=10,
            net_1t_2lot=1.2, net_2t_2lot=1.1, net_1t_1lot=1.2, net_2t_1lot=1.1,
            risk_u=0.5, is_relay_leg=True, base_risk_u_at_entry=1.0, edge_score=0.7,
        ),
    ]
    pres = simulate_v61_portfolio(cands, enforce_min_clusters=False)
    assert pres.n_accepted == 1
    assert pres.block_counts["symbol_net_risk_cap"] == 1
    assert pres.max_observed_symbol_net_risk_u <= 1.0 + 1e-9

    # 5b. Portfolio simulator ADMITS legitimate Regime III relay AFTER base runner hits breakeven_ts (0.0u naked risk!)
    cands_be = [
        PortfolioTradeCandidate(
            symbol="SHFE.rb", contract="SHFE.rb2405", timeframe="60m", ma_fms=(5, 10, 20),
            decision_close_ts=1700000000, entry_ts=1700003600, exit_ts=1700080000,
            direction=1, initial_stop_ticks=15.0, regime_id=REGIME_III_ID, hold_bars=20,
            net_1t_2lot=2.5, net_2t_2lot=2.4, net_1t_1lot=2.0, net_2t_1lot=1.9,
            risk_u=1.0, is_relay_leg=False, base_risk_u_at_entry=0.0, edge_score=0.8,
            breakeven_ts=1700015000,
        ),
        PortfolioTradeCandidate(
            symbol="SHFE.rb", contract="SHFE.rb2405", timeframe="60m", ma_fms=(10, 20, 35),
            decision_close_ts=1700020000, entry_ts=1700023600, exit_ts=1700060000,
            direction=1, initial_stop_ticks=15.0, regime_id=REGIME_III_ID, hold_bars=10,
            net_1t_2lot=1.5, net_2t_2lot=1.4, net_1t_1lot=1.5, net_2t_1lot=1.4,
            risk_u=0.5, is_relay_leg=True, base_risk_u_at_entry=0.0, edge_score=0.7,
        ),
    ]
    pres_be = simulate_v61_portfolio(cands_be, enforce_min_clusters=False)
    assert pres_be.n_accepted == 2, f"Legitimate post-BE relay was wrongly blocked: {pres_be.block_counts}"
    assert pres_be.max_observed_symbol_net_risk_u <= 1.0 + 1e-9

    # 6. EntryMetaLearner <= 2024-12-31 boundary, <= 24D cap, & REAL Q2 noise cluster parsing from v6.0.3 atlas
    baseline = load_v60_atlas_baseline()
    assert baseline.n_features <= 24
    if baseline.scaler_loaded_from_disk:
        assert baseline.gold_clusters == (0,)
        assert len(baseline.excluded_noise_clusters) >= 1 and 1 in baseline.excluded_noise_clusters
        assert baseline.centroids_z is not None and baseline.centroids_z.shape[0] == 7
    eml = EntryMetaLearner(baseline=baseline)
    rng = np.random.default_rng(11)
    X_syn = rng.normal(0.0, 1.0, size=(80, baseline.n_features))
    y_syn = rng.normal(0.1, 1.0, size=80)
    ts_syn = np.full(80, 1700000000, dtype=np.int64)
    eml.fit(X_syn, y_syn, ts_syn, is_mt4=False)
    p_out = eml.predict_proba(X_syn[:3])
    assert p_out.shape == (3,) and np.all((p_out >= 0.0) & (p_out <= 1.0))
    with unittest.TestCase().assertRaises(LeakageGuardError):
        eml.fit(X_syn, y_syn, np.full(80, DESIGN_2025_START_TS + 100, dtype=np.int64), is_mt4=False)


def test_ut_61_07_regime_iii_launch_failure_auto_downgrade() -> None:
    """UT-61-07: Top-10% pre-entry compression but sluggish post-entry launch -> auto downgrade III -> II."""
    reg = RegimeRegistry()
    q_fold = FoldRegimeQuantiles(
        q75_compression=0.50,
        q75_river_space=0.50,
        q70_launch=0.40,
        q85_trend_age=2.5,
        q85_extension_z=2.0,
        n_fit_events=500,
        max_fit_close_ts=1700000000,
    )
    x_apex = np.zeros(len(CORE_18_FEATURE_NAMES), dtype=np.float64)
    x_apex[F18["htf1_trend_align"]] = 1.0
    x_apex[F18["htf2_trend_align"]] = 1.0
    x_apex[F18["dist_to_macro_ma_wall_atr"]] = 6.0
    x_apex[F18["dist_to_swing_wall_atr"]] = 6.0
    x_apex[F18["pre_break_comp_ratio"]] = 2.0
    x_apex[F18["pullback_speed_asym"]] = 1.5
    x_apex[F18["macro_vol_regime_pct"]] = 0.15

    pre = reg.route_pre_entry(x_apex, q_fold)
    assert pre.regime_id == REGIME_III_ID

    # Weak sluggish launch (S_launch = 0.6*(-0.05) + 0.4*(-0.10) = -0.07 < q70=0.40) -> downgrade to Regime II!
    final_bad, downgraded_bad = reg.confirm_or_fallback_at_launch(
        pre, {"launch_velocity_r": -0.05, "fast_ma_support_atr": -0.10}, q_fold
    )
    assert downgraded_bad is True
    assert final_bad.regime_id == REGIME_II_ID

    # Explosive launch (S_launch = 0.6*(0.80) + 0.4*(0.50) = 0.68 >= 0.40) -> keep Regime III!
    final_ok, downgraded_ok = reg.confirm_or_fallback_at_launch(
        pre, {"launch_velocity_r": 0.80, "fast_ma_support_atr": 0.50}, q_fold
    )
    assert downgraded_ok is False
    assert final_ok.regime_id == REGIME_III_ID


def test_ut_61_09_black_swan_shock_survival_regime_ii_vs_wide_trail() -> None:
    """UT-61-09: Price rallies to +2.3R then suffers -4.0 ATR overnight adverse gap on bar 18 ->
    Regime II harvests ~+2.2R early and avoids the crash, strongly beating wide chandelier hold."""
    n = 45
    o = np.full(n, 1000.0)
    h = np.full(n, 1005.0)
    l = np.full(n, 995.0)
    c = np.full(n, 1000.0)
    t_idx = 10
    r_struct = 20.0  # +2.2R = 1044.0, +2.3R = 1046.0
    atr14 = 20.0

    # Bars 11..25 gently rally from 1000 up to 1046 (+2.3R)
    for k in range(1, 16):
        px0 = 1000.0 + (k - 1) * 3.0
        px1 = 1000.0 + k * 3.0
        o[t_idx + k] = px0
        h[t_idx + k] = px1 + 1.5
        l[t_idx + k] = px0 - 1.0
        c[t_idx + k] = px1

    # Bars 26..27 hover near 1045, then bar 28 (t_idx + 18) crashes -4.0 ATR = -80 pts to 965!
    for idx_h in (26, 27):
        o[idx_h], h[idx_h], l[idx_h], c[idx_h] = 1045.0, 1046.0, 1042.0, 1044.0
    for idx_c in range(28, n):
        o[idx_c], h[idx_c], l[idx_c], c[idx_c] = 965.0, 968.0, 960.0, 962.0

    ser = _make_series(o, h, l, c, tick=0.5, fee_ticks=0.1)
    reg = RegimeRegistry()

    # Regime II exits cleanly at +2.2R on bar 15 BEFORE bar 18 black swan
    res_ii = simulate_regime_exit_trade(
        ser, t_idx, sgn=1, r_struct=r_struct, f_period=5, atr14_t=atr14, min_wall_atr=5.0,
        regime_spec=reg.get(REGIME_II_ID),
    )
    # Full naked wide-trail (simulated via apex_split with 0% base take-profit -> 100% wide runner)
    naked_trail_spec = RegimeSpec(
        regime_id="TEST_NAKED_TRAIL", cn_name="naked", priority=999, fallback_regime_id="TEST_NAKED_TRAIL",
        pre_entry_rule=lambda x, q: True, launch_confirm_rule=None,
        exit_policy=ExitPolicySpec(
            policy_mode="apex_split", split_ratio_base=0.0, split_tp1_r=2.0,
            runner_be_cushion_r=0.0, runner_trail_dist_r=1.8, runner_cap_r=6.0,
        ),
        relay_policy=RelayPolicySpec(allow_relay=False), scratch_slot="TEST_NAKED_TRAIL",
    )
    res_trail = simulate_regime_exit_trade(
        ser, t_idx, sgn=1, r_struct=r_struct, f_period=5, atr14_t=atr14, min_wall_atr=5.0,
        regime_spec=naked_trail_spec,
    )
    assert res_ii.hold_bars < 18
    assert res_ii.net_2t_2lot > 2.0
    assert res_trail.net_2t_2lot < 0.0  # gapped right through stop to -1.75R!
    assert res_ii.net_2t_2lot - res_trail.net_2t_2lot > 3.0


def test_ut_61_10_compound_objective_vetoes_low_wr_fat_tail() -> None:
    """UT-61-10: Strategy A (+120R total, 25% monthly win, w95=-22R) MUST be vetoed (-inf),
    while Strategy B (+85R total, 72%+ monthly win, w95=+38R, half hold bars) wins."""
    base_ts = int(datetime(2022, 1, 5, tzinfo=timezone.utc).timestamp())
    # Build 12 months x 10 trades = 120 trades
    ts_list = []
    for m in range(12):
        for j in range(10):
            ts_list.append(base_ts + m * 30 * 86400 + j * 86400)
    ts = np.array(ts_list, dtype=np.int64)

    # Strategy A: months 0..9 lose -0.4R/trade (100 trades = -40R), months 10..11 have 4 giant +40R tails (+160R -> net +120R, w95 negative!)
    r_a = np.full(120, -0.40, dtype=np.float64)
    r_a[[105, 108, 112, 118]] = 40.40  # total = +123.2R, but P95 cap is -0.40R -> w95 = -48R, monthly win = 2/12 = 16.7%
    hb_a = np.full(120, 40.0, dtype=np.float64)

    # Strategy B: steady +0.71R average (~+85R total), 9/12=75% positive months, w95 > +70R, half hold time
    r_b = np.full(120, 0.90, dtype=np.float64)
    for m in (2, 6, 10):
        r_b[m * 10 : (m + 1) * 10] = -0.15
    hb_b = np.full(120, 20.0, dtype=np.float64)

    m_a = evaluate_compound_metrics(r_a, hb_a, ts, min_wave_clusters=50)
    m_b = evaluate_compound_metrics(r_b, hb_b, ts, min_wave_clusters=50)
    scores = score_compound_candidates({"A_fat_tail": m_a, "B_steady": m_b})

    assert m_a.total_net_r > m_b.total_net_r
    assert m_a.hard_gate_passed is False
    assert np.isneginf(scores["A_fat_tail"])
    assert m_b.hard_gate_passed is True
    assert scores["B_steady"] > scores["A_fat_tail"]


def test_ut_61_11_post_2024_leakage_guard_fuse() -> None:
    """UT-61-11: Passing any >= 2025-01-01 timestamp to fit/calibration immediately raises LeakageGuardError."""
    ts_2025 = np.array([DESIGN_2025_START_TS + 3600], dtype=np.int64)
    with unittest.TestCase().assertRaises(LeakageGuardError):
        assert_pre2025_boundary(ts_2025, is_mt4=False, context="ut_61_11")

    learner = ScratchTimingLearner()
    dummy_ser = _make_series(np.full(20, 100.0), np.full(20, 101.0), np.full(20, 99.0), np.full(20, 100.0))
    dummy_traj = extract_post_entry_trajectory(dummy_ser, 5, 1, 10.0, 5, 2.0)
    bad_sample = ScratchTrainingSample(
        regime_slot=REGIME_II_ID,
        close_ts=int(DESIGN_2025_START_TS + 60),
        hold_net_2t=-1.0,
        hold_bars=10,
        trajectory=dummy_traj,
    )
    with unittest.TestCase().assertRaises(LeakageGuardError):
        learner.fit([bad_sample], is_mt4=False)

    from quant_lib.self_learner.phase3_relay.run_v61_oof import run_v61_stage1_oof
    with unittest.TestCase().assertRaises(LeakageGuardError):
        run_v61_stage1_oof(train_end_date="2025-01-01")


def test_ut_61_12_streaming_memory_budget_lock() -> None:
    """UT-61-12: Real streaming multi-symbol multi-TF feature + trajectory evaluation stays < 2.1 GB RSS."""
    rng = np.random.default_rng(2026)
    reg = RegimeRegistry()
    sp_ii = reg.get(REGIME_II_ID)
    for sym_i in range(15):
        for tf_name, tf_sec in (("30m", 1800), ("60m", 3600), ("120m", 7200)):
            n = 600
            c = 2000.0 + np.cumsum(rng.normal(0.0, 4.0, size=n))
            o = np.roll(c, 1)
            o[0] = c[0]
            h = np.maximum(o, c) + 3.0
            l = np.minimum(o, c) - 3.0
            ser = _make_series(o, h, l, c, tf=tf_name, tf_sec=tf_sec)
            fc = SeriesFeatureCache.from_series(ser)
            for t_i in range(280, 560, 40):
                _ = compute_wide_context_18d(fc, t_i, 1, (5, 10, 20))
                _ = extract_post_entry_trajectory(ser, t_i, 1, 20.0, 5, 8.0, tp_guard_r=None)
                _ = simulate_regime_exit_trade(ser, t_i, 1, 20.0, 5, 8.0, 5.0, regime_spec=sp_ii)
            del ser, fc
        gc.collect()

    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports ru_maxrss in bytes; Linux reports kilobytes
    rss_gb = float(ru) / (1024.0 ** 3) if sys.platform == "darwin" else float(ru) / (1024.0 ** 2)
    assert rss_gb < 2.1, f"RSS {rss_gb:.3f} GB exceeded 2.1 GB M1 budget!"


def test_ut_61_14_per_regime_tp_causality_and_1lot_independent_exit() -> None:
    """UT-61-14 (P0-2 / P1-6 regression):
    1. Explosive bar-1 surge (+2.15R) in Regime III MUST NOT be downgraded to Regime II.
    2. Regime I trade already hitting +1.2R TP on bar 1 MUST NOT be overwritten by a bar-2 scratch.
    3. Regime III apex_split returns independent 1-lot exit_ts/hold_bars AND enforces same-bar post-TP1 BE stop."""
    from quant_lib.self_learner.phase3_relay.scratch_timing_learner import RegimeScratchRule

    n = 35
    o = np.full(n, 1000.0)
    h = np.full(n, 1005.0)
    l = np.full(n, 995.0)
    c = np.full(n, 1000.0)
    t_idx = 10
    r_struct = 20.0

    # Case 1: Explosive bar-1 surge (+2.15R) -> bar-2 (+3.0R)
    o[11], h[11], l[11], c[11] = 1000.0, 1043.0, 999.0, 1042.0
    o[12], h[12], l[12], c[12] = 1042.0, 1062.0, 1040.0, 1060.0
    for j in range(13, 25):
        o[j], h[j], l[j], c[j] = 1060.0, 1065.0, 1058.0, 1062.0  # stays above +2.8R (1056) & trails runner
    ser1 = _make_series(o, h, l, c)
    traj1 = extract_post_entry_trajectory(ser1, t_idx, 1, r_struct, 5, 10.0, tp_guard_r=None)
    reg = RegimeRegistry()
    q = FoldRegimeQuantiles(0.2, 0.2, 0.3, 2.5, 2.0, 100, 1700000000)
    fin_sp, down = reg.confirm_or_fallback_at_launch(reg.get(REGIME_III_ID), traj1.launch_psi_dict(2), q)
    assert down is False and fin_sp.regime_id == REGIME_III_ID

    ex_iii = simulate_regime_exit_trade(ser1, t_idx, 1, r_struct, 5, 10.0, 6.0, regime_spec=reg.get(REGIME_III_ID))
    # 1-lot exits at +2.8R on bar 2 (hold_bars_1lot == 2), while 2-lot runner holds until later bar
    assert ex_iii.hold_bars_1lot == 2
    assert ex_iii.hold_bars > ex_iii.hold_bars_1lot
    assert ex_iii.exit_ts_1lot < ex_iii.exit_ts
    assert ex_iii.breakeven_ts == int(ser1.close_ts[11])

    # Case 2: Regime I (TP=1.2R) hits +1.4R on bar 1 then reverses on bar 2 -> scratch MUST NOT fire!
    o2 = np.full(n, 1000.0); h2 = np.full(n, 1005.0); l2 = np.full(n, 995.0); c2 = np.full(n, 1000.0)
    o2[11], h2[11], l2[11], c2[11] = 1000.0, 1028.0, 998.0, 1002.0
    o2[12], h2[12], l2[12], c2[12] = 1002.0, 1003.0, 990.0, 992.0
    ser2 = _make_series(o2, h2, l2, c2)
    traj2 = extract_post_entry_trajectory(ser2, t_idx, 1, r_struct, 5, 10.0, tp_guard_r=None)
    rule_i = RegimeScratchRule(
        regime_id=REGIME_I_ID, is_noop=False, k_checks=(2,), unrealized_max_r=0.10, fast_ma_support_max_atr=0.50,
        n_train_events=100, n_triggered_train=20, train_delta_w95_r=0.05, train_delta_pure_r=0.04,
        train_p_one_sided=0.01, hold_sl_rate_when_triggered=0.7, avg_saved_r_when_triggered=0.2, hold_bars_freed_pct=70.0,
    )
    assert rule_i.find_trigger_k(traj2, regime_tp_r=1.2) is None

    # Case 3: apex_split same-bar spike to +2.2R then crash to -0.3R close -> runner stopped on bar 1, never SL > close
    o3 = np.full(n, 1000.0); h3 = np.full(n, 1005.0); l3 = np.full(n, 995.0); c3 = np.full(n, 1000.0)
    o3[11], h3[11], l3[11], c3[11] = 1000.0, 1044.0, 992.0, 994.0  # hits +2.2R, closes -0.3R (< +0.15R BE)
    ser3 = _make_series(o3, h3, l3, c3)
    ex_sb = simulate_regime_exit_trade(ser3, t_idx, 1, r_struct, 5, 10.0, 6.0, regime_spec=reg.get(REGIME_III_ID))
    assert ex_sb.exit_reason == "apex_runner_samebar_be"
    assert ex_sb.hold_bars == 1


def test_ut_61_15_macro_wall_routing_and_zero_leak_year_aligned_transfer() -> None:
    """UT-61-15 (P0-1 / P1-3 regression):
    1. With-river pullback entry with distant macro MA wall (6.0 ATR) and nearby 5-bar micro peak (0.35 ATR)
       MUST route to Regime II/III (NEVER falsely crushed into Regime I).
    2. Year-aligned external transfer NEVER borrows future fold rules for earlier years."""
    reg = RegimeRegistry()
    q_fold = FoldRegimeQuantiles(0.40, 0.40, 0.30, 2.5, 2.0, 500, 1700000000)
    x_pb = np.zeros(len(CORE_18_FEATURE_NAMES), dtype=np.float64)
    x_pb[F18["htf1_trend_align"]] = 1.2
    x_pb[F18["htf2_trend_align"]] = 1.5
    x_pb[F18["dist_to_macro_ma_wall_atr"]] = 6.0
    x_pb[F18["dist_to_swing_wall_atr"]] = 0.35  # typical pullback micro-peak distance
    x_pb[F18["pre_break_comp_ratio"]] = 0.2
    sp = reg.route_pre_entry(x_pb, q_fold)
    assert sp.regime_id == REGIME_II_ID, f"Pullback entry wrongly forced into {sp.regime_id}"

    # Verify year-aligned transfer skips years not present in external_by_year (never borrows future 2024 fold for 2021)
    from quant_lib.self_learner.phase3_relay.run_v61_oof import _run_purged_oof_evaluation
    out_empty = _run_purged_oof_evaluation(
        [], fold_cut_years=(2021, 2022, 2023, 2024), is_mt4=True, track_label="test_align",
        external_by_year={2024: {"rules": {}, "quantiles": q_fold}},
    )
    assert out_empty["fold_artifacts_by_year"] == {}


def test_ut_61_13_open_regime_registry_dynamic_extension_and_gate_r4() -> None:
    """UT-61-13: Registering Regime IV dynamically works without editing router core, assigns
    an independent scratch slot, honors fallback_regime_id, and warns when exceeding > 6 regimes."""
    reg = RegimeRegistry()  # starts with 3 seed regimes
    assert len(reg.active_regime_ids()) == 3

    # Inject simulated Regime IV (late-trend high extension scalp) with higher priority (priority=5)
    reg_iv = RegimeSpec(
        regime_id="REGIME_IV_LATE_TREND_SCALP",
        cn_name="工况IV·高龄超乖离快跑",
        priority=5,
        fallback_regime_id=REGIME_I_ID,
        pre_entry_rule=lambda x, q: float(x[F18["trend_age_log"]]) >= 3.0 and abs(float(x[F18["htf_extension_z"]])) >= 2.5,
        launch_confirm_rule=lambda psi, q: float(psi.get("launch_velocity_r", -1.0)) >= 0.30,
        exit_policy=ExitPolicySpec(policy_mode="fixed_box", tp_r=1.3, max_hold_hours=24),
        relay_policy=RelayPolicySpec(allow_relay=False, max_relay_legs=0),
        scratch_slot="REGIME_IV_LATE_TREND_SCALP",
    )
    reg.register(reg_iv)
    assert "REGIME_IV_LATE_TREND_SCALP" in reg.scratch_slots()

    q_fold = FoldRegimeQuantiles(0.5, 0.5, 0.3, 2.5, 2.0, 200, 1700000000)
    x_late = np.zeros(len(CORE_18_FEATURE_NAMES), dtype=np.float64)
    x_late[F18["trend_age_log"]] = 3.5
    x_late[F18["htf_extension_z"]] = 3.0

    # Priority 5 hits Regime IV first
    sp = reg.route_pre_entry(x_late, q_fold)
    assert sp.regime_id == "REGIME_IV_LATE_TREND_SCALP"

    # Launch fail triggers fallback_regime_id -> REGIME_I_ID
    fb, down = reg.confirm_or_fallback_at_launch(sp, {"launch_velocity_r": 0.05}, q_fold)
    assert down is True
    assert fb.regime_id == REGIME_I_ID

    # ScratchTimingLearner automatically creates an independent slot for Regime IV
    learner = ScratchTimingLearner(registry=reg)
    rules = learner.fit([], is_mt4=False)
    assert "REGIME_IV_LATE_TREND_SCALP" in rules

    # Exceeding soft capacity (> 6 active regimes) MUST trigger RegimeCapacityWarning (Gate R4)
    with warnings.catch_warnings(record=True) as rec_warn:
        warnings.simplefilter("always")
        for extra_i in (5, 6, 7):
            reg.register(
                RegimeSpec(
                    regime_id=f"REGIME_EXTRA_{extra_i}",
                    cn_name=f"extra_{extra_i}",
                    priority=50 + extra_i,
                    fallback_regime_id=REGIME_II_ID,
                    pre_entry_rule=lambda x, q: False,
                    launch_confirm_rule=None,
                    exit_policy=ExitPolicySpec(policy_mode="fixed_box", tp_r=1.5),
                    relay_policy=RelayPolicySpec(allow_relay=False),
                    scratch_slot=f"REGIME_EXTRA_{extra_i}",
                )
            )
    assert any(issubclass(w.category, RegimeCapacityWarning) for w in rec_warn)
    assert reg.capacity_warnings_emitted >= 1


def test_ut_61_16_cusum_changepoint_f1_and_early_scratch_ban() -> None:
    """UT-61-16: Pure-OHLC CUSUM breakout surge & high-profit decay lock:
    1. Exact causality (`0.0`), mirror symmetry (`< 1e-12`), positive scale invariance (`< 1e-12`), pure-OHLC lock.
    2. Hard constitutional ban on `< +1.50R` early scratch (`CusumExitConfig(min_profit_lock_r=1.0)` raises ValueError).
    3. High-profit (`>= +1.50R`) CUSUM decay lock never fires below +1.50R and harvests cleanly after +1.60R reversal."""
    from quant_lib.self_learner.phase3_relay.cusum_changepoint import (
        CusumExitConfig,
        check_cusum_high_profit_decay_exit,
        compute_cusum_breakout_surge,
        compute_post_entry_decay_cusum_series,
    )

    # 1. Early scratch below +1.50R MUST be physically banned
    with unittest.TestCase().assertRaises(ValueError):
        CusumExitConfig(min_profit_lock_r=1.0)
    cfg = CusumExitConfig(min_profit_lock_r=1.50, kappa_decay=0.25, h_decay=1.00)
    assert check_cusum_high_profit_decay_exit(unrealized_close_r=0.80, decay_cusum_val=5.0, cfg=cfg) is False
    assert check_cusum_high_profit_decay_exit(unrealized_close_r=1.65, decay_cusum_val=1.25, cfg=cfg) is True

    # 2. Causality, mirror symmetry, scale invariance, and pure-OHLC lock
    rng = np.random.default_rng(77)
    n = 100
    c = np.full(n, 1000.0)
    c[:60] += rng.normal(0.0, 0.5, size=60)  # tight consolidation
    for k in range(60, n):
        c[k] = c[k - 1] + 4.0  # genuine structural breakout
    o = np.roll(c, 1); o[0] = c[0]
    h = np.maximum(o, c) + 0.8
    l = np.minimum(o, c) - 0.8
    s_orig = _make_series(o, h, l, c)
    s_mirr = _make_series(5000.0 - o, 5000.0 - l, 5000.0 - h, 5000.0 - c)
    s_scal = _make_series(13.7 * o, 13.7 * h, 13.7 * l, 13.7 * c, tick=13.7)

    fc_o = SeriesFeatureCache.from_series(s_orig)
    fc_m = SeriesFeatureCache.from_series(s_mirr)
    fc_s = SeriesFeatureCache.from_series(s_scal)

    with unittest.TestCase().assertRaises(ValueError):
        compute_cusum_breakout_surge(fc_o, 65, 1, volume_oi_hook=True)

    v_quiet = compute_cusum_breakout_surge(fc_o, 50, 1, (5, 10, 20))
    v_break = compute_cusum_breakout_surge(fc_o, 65, 1, (5, 10, 20))
    assert v_break > v_quiet + 1.5, f"Breakout CUSUM {v_break} failed to exceed quiet chop {v_quiet}"

    v_mir = compute_cusum_breakout_surge(fc_m, 65, -1, (5, 10, 20))
    v_scl = compute_cusum_breakout_surge(fc_s, 65, 1, (5, 10, 20))
    assert abs(v_break - v_mir) < 1e-12
    assert abs(v_break - v_scl) < 1e-12

    # Mutate bars > 65 violently (keeping valid OHLC ordering) -> bit-identical
    o_mut, h_mut, l_mut, c_mut = o.copy(), h.copy(), l.copy(), c.copy()
    o_mut[66:] *= 0.1
    h_mut[66:] *= 5.0
    l_mut[66:] *= 0.05
    c_mut[66:] *= 0.1
    fc_mut = SeriesFeatureCache.from_series(_make_series(o_mut, h_mut, l_mut, c_mut))
    assert compute_cusum_breakout_surge(fc_mut, 65, 1, (5, 10, 20)) == v_break

    d_o = compute_post_entry_decay_cusum_series(s_orig, 55, 70, 1)
    d_m = compute_post_entry_decay_cusum_series(s_mirr, 55, 70, -1)
    d_s = compute_post_entry_decay_cusum_series(s_scal, 55, 70, 1)
    assert np.allclose(d_o, d_m, atol=1e-12)
    assert np.allclose(d_o, d_s, atol=1e-12)


def test_ut_61_17_wrc_spa_ledger_gate_vetoes_data_snooping() -> None:
    """UT-61-17: Global WRC/SPA + evolution_ledger gate vetoes lucky noise among 40 random trials,
    admits genuine strong edge, and enforces append-only cumulative trial accounting."""
    import tempfile
    from quant_lib.self_learner.phase3_atlas.seed_fast_query import read_evolution_ledger_stats
    from quant_lib.self_learner.phase3_relay.wrc_ledger_gate import (
        evaluate_multiple_testing_gate,
        record_rule_or_probe_trial_to_ledger,
    )

    rng = np.random.default_rng(20261209)
    n_trades = 300
    ts = 1640995200 + np.arange(n_trades, dtype=np.int64) * 43200  # 150 days <= 2024
    base_r = rng.normal(0.05, 1.0, size=n_trades)

    with tempfile.TemporaryDirectory() as td:
        led_p = Path(td) / "evolution_ledger.jsonl"
        # 40 pure zero-mean noise perturbations -> naive best looks positive, but WRC/SPA MUST reject!
        noise_trials = {f"noise_{i}": base_r + rng.normal(0.0, 0.25, size=n_trades) for i in range(40)}
        v_noise = evaluate_multiple_testing_gate(
            noise_trials, base_r, ts, ledger_path=led_p, n_boot=600, seed=99
        )
        assert v_noise.gate_passed is False

        # Genuine strong edge (+0.35R/trade consistent uplift) -> WRC/SPA MUST pass!
        strong_trials = {"true_edge": base_r + 0.35 + rng.normal(0.0, 0.15, size=n_trades)}
        v_strong = evaluate_multiple_testing_gate(
            strong_trials, base_r, ts, ledger_path=led_p, n_boot=600, seed=99
        )
        assert v_strong.gate_passed is True

        # Weld check: failed WRC verdict overrides f3_pass=True -> verdict="REJECT" in ledger!
        e1 = record_rule_or_probe_trial_to_ledger(
            formula_name="snooped_rule", cn_name="偷看规则", seed_ids=["test"],
            f1_pass=True, f2_pass=True, f2_max_rho=0.2, f2_vif=1.2,
            f3_pass=True, f3_dom_contract_delta_auc=0.03, f3_dom_effect_dir=0.05,
            f3_mt4_effect_dir=0.04, f3_cross_market_consistent=True,
            wrc_verdict=v_noise, ledger_path=led_p,
        )
        assert e1["verdict"] == "REJECT"
        assert read_evolution_ledger_stats(led_p)["cumulative_trials"] == 1

        # Leakage fuse on >= 2025 timestamps
        with unittest.TestCase().assertRaises(LeakageGuardError):
            evaluate_multiple_testing_gate(
                strong_trials, base_r, np.full(n_trades, DESIGN_2025_START_TS + 86400, dtype=np.int64), ledger_path=led_p
            )


class TestV61Phase3RelayStageA(unittest.TestCase):
    def test_01_intrabar_minus_1r_anti_cheat_lock(self) -> None:
        test_ut_61_01_intrabar_minus_1r_anti_cheat_lock()

    def test_02_scratch_next_open_and_c05_limit_lock_deferral(self) -> None:
        test_ut_61_02_scratch_next_open_and_c05_limit_lock_deferral()

    def test_03_post_entry_psi_zero_future_lookahead(self) -> None:
        test_ut_61_03_post_entry_psi_zero_future_lookahead()

    def test_04_monotonic_physical_constraint(self) -> None:
        test_ut_61_04_monotonic_physical_constraint()

    def test_05_mirror_symmetry_and_positive_scale_invariance(self) -> None:
        test_ut_61_05_mirror_symmetry_and_positive_scale_invariance()

    def test_06_scale_isomorphic_dedup_reuse(self) -> None:
        test_ut_61_06_scale_isomorphic_dedup_reuse()

    def test_07_regime_iii_launch_failure_auto_downgrade(self) -> None:
        test_ut_61_07_regime_iii_launch_failure_auto_downgrade()

    def test_08_wave_relay_zero_risk_stacking_lock(self) -> None:
        test_ut_61_08_wave_relay_zero_risk_stacking_lock()

    def test_09_black_swan_shock_survival(self) -> None:
        test_ut_61_09_black_swan_shock_survival_regime_ii_vs_wide_trail()

    def test_10_compound_objective_vetoes_low_wr_fat_tail(self) -> None:
        test_ut_61_10_compound_objective_vetoes_low_wr_fat_tail()

    def test_11_post_2024_leakage_guard_fuse(self) -> None:
        test_ut_61_11_post_2024_leakage_guard_fuse()

    def test_12_streaming_memory_budget_lock(self) -> None:
        test_ut_61_12_streaming_memory_budget_lock()

    def test_13_open_regime_registry_dynamic_extension_and_gate_r4(self) -> None:
        test_ut_61_13_open_regime_registry_dynamic_extension_and_gate_r4()

    def test_14_per_regime_tp_causality_and_1lot_independent_exit(self) -> None:
        test_ut_61_14_per_regime_tp_causality_and_1lot_independent_exit()

    def test_15_macro_wall_routing_and_zero_leak_year_aligned_transfer(self) -> None:
        test_ut_61_15_macro_wall_routing_and_zero_leak_year_aligned_transfer()

    def test_16_cusum_changepoint_f1_and_early_scratch_ban(self) -> None:
        test_ut_61_16_cusum_changepoint_f1_and_early_scratch_ban()

    def test_17_wrc_spa_ledger_gate_vetoes_data_snooping(self) -> None:
        test_ut_61_17_wrc_spa_ledger_gate_vetoes_data_snooping()


if __name__ == "__main__":
    unittest.main()
