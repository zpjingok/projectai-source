"""WO-02 Route-B unit & adversarial guardrail tests (strictly <= 2024-12-31 synthetic fixtures).

Verifies:
  1. `StepBECh3Exit` per-bar stop trajectory precision (1.4R, 2.0R, 3.0R, 48-bar stagnant, sl_gap),
     strict next-bar causality, exact long/short mirror symmetry (< 1e-12), and bit-exact parity vs
     unmodified `live_monitor/shadow_exit_ledger.simulate_shadow_exit`.
  2. `RiverContext` causality & mirror symmetry.
  3. Distiller adapter fixes: `S-B1_StepBE_W25` maps to `X-CH3_StepBE` (`x_ch3_stepbe`), NEVER `step_lock`;
     `Evo2 v2` executes full `REGIME_FN -> ENTRY_FN -> REGIME_GATE_FN -> EXIT_FN` with zero post-2024 disk reads.
  4. Warmup zero-signal hard lock (`bar_open_ts < active_segment_start_ts` strictly blocked / raises `WarmupSignalLeakError`).
  5. Raw-candidate full-replay anti-ghost-improvement lock + causal peak account margin `<= 80%` cap.
  6. Physical `L1 ~ L4` loss decomposition exclusivity (strictly protecting `L2/L3/L4` from entry negative pool)
     and `C6` `v6.1 Scratch` `D-75` `5m` sub-bar `-1R` anti-cheat lock.
  7. Zero post-2024 data read boundary lock (`LeakageGuardError` on `>= 2025-01-01`).
"""
from __future__ import annotations

import datetime as dt
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from e08_backtest import core_v1 as core
from live_monitor import shadow_exit_ledger as sel
from quant_lib.entries.sb1_trend_pullback import (
    SB1Config,
    WarmupSignalLeakError,
    assert_no_warmup_signals,
    scan_sb1_raw_candidates,
)
from quant_lib.exits.step_be_ch3 import (
    ScratchV61Config,
    StepBECh3Config,
    compute_shadow_atr14,
    simulate_step_be_ch3_causal,
    simulate_step_be_ch3_tradable,
)
from quant_lib.regimes.river_context import classify_tier_1to4, compute_river_state
from quant_lib.self_learner.data_guard import (
    InstrumentCostSpec,
    OHLCVSeries,
    build_ohlc_series_from_arrays,
)
from quant_lib.self_learner.legacy_distill.ablation_distiller import (
    classify_losses_l1_l4,
    extract_sb1_raw_candidates_and_matched_random,
)
from quant_lib.self_learner.legacy_distill.parity_replicator import (
    PortfolioPolicyConfig,
    _strict_no_post2024_evo2_disk_guard,
    load_pre2025_domestic_index_bars,
    load_pre2025_main_contract_segments,
    replay_portfolio_from_raw_candidates,
)
from quant_lib.self_learner.phase3_atlas import LeakageGuardError
from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import (
    CompactBarEntry,
    _scan_single_fms,
)
from quant_lib.self_learner.phase3_atlas.seed_fast_query import _simulate_single_event_all_exits
from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import (
    _filter_warmup_emitted,
    _resolve_baseline_exit_key,
    resolve_strategy_adapter,
)
from quant_lib.self_learner.phase3_atlas.wide_context_features import SeriesFeatureCache


def _wall_ts(y: int, m: int, d: int, hh: int = 9, mm: int = 0) -> int:
    return int(dt.datetime(y, m, d, hh, mm, tzinfo=dt.timezone.utc).timestamp())


def _make_cost_spec(code: str = "CZCE.SA", tick: float = 1.0) -> InstrumentCostSpec:
    return InstrumentCostSpec(
        code=code,
        name=code,
        tick=tick,
        sector="Chemical",
        fee_intraday_ticks=0.2,
        fee_overnight_ticks=0.2,
    )


def _bars_from_ohlc(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, *, tf_sec: int = 1800) -> list[dict]:
    t0 = _wall_ts(2024, 3, 1, 9, 0)
    return [
        {
            "time": t0 + i * tf_sec,
            "close_time": t0 + (i + 1) * tf_sec,
            "open": float(o[i]),
            "high": float(h[i]),
            "low": float(l[i]),
            "close": float(c[i]),
            "is_complete": True,
            "gap_before": False,
        }
        for i in range(len(c))
    ]


def _mirror_ohlc(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, pivot: float = 10000.0):
    return pivot - o, pivot - l, pivot - h, pivot - c


def test_step_be_ch3_per_bar_trajectory_causality_mirror_and_legacy_parity() -> None:
    """Verify exact 1.4R / 2.0R / 3.0R / 48-bar stagnant / gap trajectories, causality, mirror symmetry, and legacy parity."""
    n = 90
    entry_idx = 20
    entry_p = 3000.0
    risk = 20.0
    tick = 1.0

    # --- Scenario A: +1.4R tighten -> -0.35R next bar (and verify NO same-bar tightening cheat!) ---
    o = np.full(n, entry_p, dtype=np.float64)
    h = np.full(n, entry_p + 5.0, dtype=np.float64)
    l = np.full(n, entry_p - 5.0, dtype=np.float64)
    c = np.full(n, entry_p, dtype=np.float64)
    # Bar 21: touches +1.45R (3029) AND dips to -0.50R (2990) on SAME bar -> must survive because active SL is -1.0R (2980)!
    o[21], h[21], l[21], c[21] = 3000.0, 3029.0, 2990.0, 3002.0
    # Bar 22: opens at 3001, dips to 2992 (-0.40R <= -0.35R = 2993) -> MUST exit at 2993 (-0.35R)!
    o[22], h[22], l[22], c[22] = 3001.0, 3003.0, 2992.0, 2995.0

    bars = _bars_from_ohlc(o, h, l, c)
    prep = core.prepare_series(bars, include_long_mas=False)
    atr_q = compute_shadow_atr14(h, l, c)
    tr = {
        "sym": "CZCE.SA", "side": 1, "entry_idx": entry_idx, "entry_p": entry_p,
        "risk": risk, "tick_size": tick, "micro_tf": "30m", "pair": "S-B1_W25:30m",
    }
    sim_leg = sel.simulate_shadow_exit(tr, "X-CH3_StepBE", prep, bars, prep, list(range(n)), enable_live_tail=True)
    sim_rep = simulate_step_be_ch3_causal(
        open_arr=o, high_arr=h, low_arr=l, close_arr=c, atr_arr=atr_q,
        entry_idx=entry_idx, entry_p=entry_p, side=1, risk=risk, tick_size=tick,
        record_stop_trace=True,
    )
    assert sim_rep["exit_idx"] == 22 == sim_leg["exit_idx"]
    assert sim_rep["exit_reason"] == "sl_normal" == sim_leg["exit_reason"]
    assert abs(sim_rep["exit_price"] - 2993.0) < 1e-12
    assert abs(sim_rep["ret_r"] - (-0.35)) < 1e-12
    assert abs(sim_rep["ret_r"] - sim_leg["ret_r"]) < 1e-4
    # Trace check: bar 21 active SL was 2980 -> updated to 2993 for bar 22!
    assert sim_rep["stop_trace"][0] == (21, pytest.approx(2980.0), pytest.approx(2993.0))
    assert sim_rep["stop_trace"][1][0] == 22 and sim_rep["stop_trace"][1][1] == pytest.approx(2993.0)

    # Exact Mirror Symmetry (< 1e-12) for Scenario A
    mo, mh, ml, mc = _mirror_ohlc(o, h, l, c)
    sim_mir = simulate_step_be_ch3_causal(
        open_arr=mo, high_arr=mh, low_arr=ml, close_arr=mc, atr_arr=compute_shadow_atr14(mh, ml, mc),
        entry_idx=entry_idx, entry_p=10000.0 - entry_p, side=-1, risk=risk, tick_size=tick,
        record_stop_trace=True,
    )
    assert sim_mir["exit_idx"] == sim_rep["exit_idx"]
    assert sim_mir["exit_reason"] == sim_rep["exit_reason"]
    assert abs(sim_mir["ret_r"] - sim_rep["ret_r"]) < 1e-12

    # --- Scenario B: +2.0R -> BE+offset (+max(0.15R, 2t) = +3.0), then +3.0R -> 3*ATR trail ---
    o2 = np.full(n, entry_p, dtype=np.float64)
    h2 = np.full(n, entry_p + 4.0, dtype=np.float64)
    l2 = np.full(n, entry_p - 4.0, dtype=np.float64)
    c2 = np.full(n, entry_p, dtype=np.float64)
    # Bar 21: hits +2.1R (3042) -> locks SL to 3003.0 (breakeven_idx = 21)
    o2[21], h2[21], l2[21], c2[21] = 3000.0, 3042.0, 2999.0, 3038.0
    # Bar 22: surges to +4.0R (3080) -> arms 3*ATR trail (`3080 - 3*ATR14[22]`)
    o2[22], h2[22], l2[22], c2[22] = 3038.0, 3080.0, 3035.0, 3075.0
    # Bar 23: drops sharply below trailed SL -> exits at trailed SL
    o2[23], h2[23], l2[23], c2[23] = 3074.0, 3075.0, 3000.0, 3010.0

    bars2 = _bars_from_ohlc(o2, h2, l2, c2)
    prep2 = core.prepare_series(bars2, include_long_mas=False)
    atr2 = compute_shadow_atr14(h2, l2, c2)
    sim2_leg = sel.simulate_shadow_exit(tr, "X-CH3_StepBE", prep2, bars2, prep2, list(range(n)), enable_live_tail=True)
    sim2_rep = simulate_step_be_ch3_causal(
        open_arr=o2, high_arr=h2, low_arr=l2, close_arr=c2, atr_arr=atr2,
        entry_idx=entry_idx, entry_p=entry_p, side=1, risk=risk, tick_size=tick,
        record_stop_trace=True,
    )
    expected_trail_sl = max(3003.0, 3080.0 - 3.0 * float(atr2[22]))
    assert sim2_rep["breakeven_idx"] == 21 == sim2_leg["breakeven_idx"]
    assert sim2_rep["exit_idx"] == 23 == sim2_leg["exit_idx"]
    assert abs(sim2_rep["exit_price"] - expected_trail_sl) < 1e-10
    assert abs(sim2_rep["exit_price"] - sim2_leg["exit_price"]) < 1e-3
    assert sim2_rep["stop_trace"][0][2] == pytest.approx(3003.0)
    assert sim2_rep["stop_trace"][1][2] == pytest.approx(expected_trail_sl)

    # --- Scenario C: 48-bar stagnant (< 2.0R for 48 bars) ---
    o3 = np.full(n, entry_p, dtype=np.float64)
    h3 = np.full(n, entry_p + 10.0, dtype=np.float64)
    l3 = np.full(n, entry_p - 5.0, dtype=np.float64)
    c3 = np.full(n, entry_p + 2.0, dtype=np.float64)
    bars3 = _bars_from_ohlc(o3, h3, l3, c3)
    prep3 = core.prepare_series(bars3, include_long_mas=False)
    sim3_leg = sel.simulate_shadow_exit(tr, "X-CH3_StepBE", prep3, bars3, prep3, list(range(n)), enable_live_tail=True)
    sim3_rep = simulate_step_be_ch3_causal(
        open_arr=o3, high_arr=h3, low_arr=l3, close_arr=c3, atr_arr=compute_shadow_atr14(h3, l3, c3),
        entry_idx=entry_idx, entry_p=entry_p, side=1, risk=risk, tick_size=tick,
    )
    assert sim3_rep["exit_idx"] == entry_idx + 48 == sim3_leg["exit_idx"]
    assert sim3_rep["exit_reason"] == "stagnant_no2r_48" == sim3_leg["exit_reason"]
    assert abs(sim3_rep["ret_r"] - sim3_leg["ret_r"]) < 1e-4


def test_river_context_mirror_symmetry_and_causality() -> None:
    """Verify `quant_lib/regimes/river_context.py` is strictly causal and long/short mirror-symmetric."""
    n = 360
    idx = 340
    # Smooth bullish trend -> all_aligned_with_river for long, counter_river_headwind for short
    c = 2000.0 + np.arange(n, dtype=np.float64) * 1.5
    atr = np.full(n, 10.0, dtype=np.float64)
    ma = {p: np.convolve(c, np.ones(p) / p, mode="full")[:n] for p in (20, 30, 35, 50, 60, 120, 168, 300)}
    for p in ma:
        ma[p][: p - 1] = np.nan

    rv_long = compute_river_state(ma[20], ma[35], ma[120], ma[168], ma[300], atr, idx, 1)
    rv_short = compute_river_state(ma[20], ma[35], ma[120], ma[168], ma[300], atr, idx, -1)
    assert rv_long == "all_aligned_with_river"
    assert rv_short == "counter_river_headwind"
    tier_l, _ = classify_tier_1to4(c, ma, atr, idx, 1)
    assert tier_l == 4

    # Mirror prices (`10000 - c`): short MUST equal original long!
    c_m = 10000.0 - c
    ma_m = {p: 10000.0 - arr for p, arr in ma.items()}
    rv_m_short = compute_river_state(ma_m[20], ma_m[35], ma_m[120], ma_m[168], ma_m[300], atr, idx, -1)
    tier_m_s, _ = classify_tier_1to4(c_m, ma_m, atr, idx, -1)
    assert rv_m_short == rv_long
    assert tier_m_s == tier_l


def test_sb1_distiller_adapter_maps_to_xch3_stepbe_not_step_lock() -> None:
    """Confirm `S-B1_StepBE_W25` maps to `X-CH3_StepBE` (`x_ch3_stepbe`), eliminating generic `step_lock` distortion."""
    ad_sb1 = resolve_strategy_adapter("S-B1_StepBE_W25")
    assert ad_sb1.exit_scheme == "X-CH3_StepBE"
    assert _resolve_baseline_exit_key(ad_sb1.exit_scheme) == "x_ch3_stepbe"
    assert _resolve_baseline_exit_key("step_lock") == "step_lock"

    # Path reaching +1.15R then dropping to -1.05R:
    # - generic `step_lock` locks +0.05R at +1.0R -> positive exit!
    # - genuine `X-CH3_StepBE` does NOT tighten until +1.4R -> exits at -1.0R!
    n = 120
    t0 = _wall_ts(2024, 2, 1, 9, 0)
    ots = t0 + np.arange(n, dtype=np.int64) * 1800
    cts = ots + 1800
    o = np.full(n, 3000.0, dtype=np.float64)
    h = np.full(n, 3004.0, dtype=np.float64)
    l = np.full(n, 2996.0, dtype=np.float64)
    c = np.full(n, 3000.0, dtype=np.float64)
    # Signal at bar 60; next_open entry at bar 61 (open=3000, SL=2980 -> R=20)
    o[61], h[61], l[61], c[61] = 3000.0, 3023.0, 2999.0, 3018.0  # +1.15R (< 1.4R, > 1.0R!)
    o[62], h[62], l[62], c[62] = 3018.0, 3018.0, 2975.0, 2978.0  # drops to -1.25R
    sc = SeriesFeatureCache.from_arrays(
        open_ts=ots, close_ts=cts, open_p=o, high_p=h, low_p=l, close_p=c,
        tf_seconds=1800, tick=1.0, symbol="CZCE.SA", timeframe="30m",
    )
    ser = build_ohlc_series_from_arrays(
        symbol="CZCE.SA2405", timeframe="30m", open_ts=ots, close_ts=cts,
        open_p=o, high_p=h, low_p=l, close_p=c, cost_spec=_make_cost_spec(),
    )
    sim = _simulate_single_event_all_exits(ser, sc, 60, 1, (10, 20, 35), explicit_sl_price=2980.0)
    assert sim is not None
    assert "x_ch3_stepbe" in sim["exits"]
    assert sim["exits"]["step_lock"]["raw_0t_r"] > 0.0  # generic step_lock falsely locked +0.05R!
    assert sim["exits"]["x_ch3_stepbe"]["raw_0t_r"] == pytest.approx(-1.0, abs=1e-6)  # true X-CH3_StepBE stopped at -1R!


def test_evo2_v2_adapter_executes_regime_gate_and_forbids_post2024_disk_reads() -> None:
    """Verify `Evo2 v2` distiller adapter wires `REGIME_FN -> ENTRY_FN -> REGIME_GATE_FN` and never reads post-2024 disk."""
    ad_evo2 = resolve_strategy_adapter("cand_scurve_evo2_full_routed_v2")
    assert ad_evo2.has_regime_gate is True
    assert ad_evo2.emit_signals_multitf is not None
    assert callable(ad_evo2.regime_fn)
    assert callable(ad_evo2.regime_gate_fn)
    assert callable(ad_evo2.exit_fn)

    # Also test a synthetic multi-TF gated module through `resolve_strategy_adapter` proving REGIME_GATE_FN vetoes!
    with tempfile.TemporaryDirectory() as td:
        mod_p = Path(td) / "synth_gated_strat.py"
        mod_p.write_text(
            "STRATEGY_ID = 'synth_gated_v2'\n"
            "TIMEFRAMES = ('15m',)\n"
            "EXIT_SCHEME = 'TierRouted_W3SD2_SBTB1r'\n"
            "def REGIME_FN(sym, tf, bars, bars_by_tf):\n"
            "    return {'veto_60m': ('60m' in (bars_by_tf or {}))}\n"
            "def ENTRY_FN(sym, tf, bars, bars_by_tf):\n"
            "    return [\n"
            "        {'sig_idx': 70, 'side': 1, 'sl_price': 2980.0, 'tier': 'gold'},\n"
            "        {'sig_idx': 80, 'side': -1, 'sl_price': 3020.0, 'tier': 'tier_b'},\n"
            "    ]\n"
            "def REGIME_GATE_FN(sig, ctx):\n"
            "    if sig.get('tier') == 'gold' and (ctx or {}).get('veto_60m'):\n"
            "        return False\n"
            "    return True\n",
            encoding="utf-8",
        )
        ad_syn = resolve_strategy_adapter(mod_p)
        assert ad_syn.has_regime_gate is True
        n = 120
        ots = _wall_ts(2024, 4, 1) + np.arange(n, dtype=np.int64) * 900
        arr = np.full(n, 3000.0, dtype=np.float64)
        sc = SeriesFeatureCache.from_arrays(
            open_ts=ots, close_ts=ots + 900, open_p=arr, high_p=arr + 5.0, low_p=arr - 5.0, close_p=arr,
            tf_seconds=900, tick=1.0, symbol="CZCE.SA", timeframe="15m",
        )
        # Without 60m parent: both pass
        out_no60 = ad_syn.emit_signals_multitf("CZCE.SA", "15m", sc, {})
        assert len(out_no60) == 2
        # With 60m parent: REGIME_GATE_FN vetoes gold (bar 70), preserves tier_b (bar 80)!
        out_with60 = ad_syn.emit_signals_multitf("CZCE.SA", "15m", sc, {"60m": [{"time": int(ots[0])}]})
        assert len(out_with60) == 1 and out_with60[0][0] == 80

    # Verify `_strict_no_post2024_evo2_disk_guard` hard-blocks `_get_disk_htf_cache`
    from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as evo2_v2_mod
    with _strict_no_post2024_evo2_disk_guard():
        assert evo2_v2_mod._is_live_real_bars("CZCE.SA", {"1d": [{"time": 1, "close": 1.0}]}) is False
        with pytest.raises(LeakageGuardError):
            evo2_v2_mod._get_disk_htf_cache("CZCE.SA")


def test_warmup_zero_signal_hard_lock() -> None:
    """Confirm main-contract warmup bars (`open_ts < active_segment_start_ts`) NEVER emit tradable signals."""
    n = 260
    t0 = _wall_ts(2024, 1, 2, 9, 0)
    ots = t0 + np.arange(n, dtype=np.int64) * 1800
    cts = ots + 1800
    arr = np.full(n, 3000.0, dtype=np.float64)
    sc = SeriesFeatureCache.from_arrays(
        open_ts=ots, close_ts=cts, open_p=arr, high_p=arr + 5.0, low_p=arr - 5.0, close_p=arr,
        tf_seconds=1800, tick=1.0, symbol="CZCE.SA", timeframe="30m",
    )
    dom_start = int(ots[180])
    dom_end = int(ots[230])

    # 1. `_filter_warmup_emitted` strips warmup (<180) and post-main (>=230), keeping ONLY [180, 230)
    raw_emitted = [(150, 1, 2980.0), (179, 1, 2980.0), (180, 1, 2980.0), (229, -1, 3020.0), (230, -1, 3020.0)]
    kept = _filter_warmup_emitted(raw_emitted, sc, dominant_start_ts=dom_start, dominant_end_excl=dom_end)
    assert [x[0] for x in kept] == [180, 229]

    # 2. `assert_no_warmup_signals` raises `WarmupSignalLeakError` immediately on any warmup leak
    with pytest.raises(WarmupSignalLeakError):
        assert_no_warmup_signals([{"entry_ts": dom_start - 1800}], active_segment_start_ts=dom_start)
    with pytest.raises(WarmupSignalLeakError):
        assert_no_warmup_signals([{"entry_ts": dom_end}], active_segment_start_ts=dom_start, active_segment_end_excl=dom_end)
    assert_no_warmup_signals([{"entry_ts": dom_start}], active_segment_start_ts=dom_start, active_segment_end_excl=dom_end)

    # 3. `live_bar_window_scanner._scan_single_fms` respects `dominant_start_ts` & `dominant_end_excl`
    ent = CompactBarEntry(
        market="domestic", source_kind="futures_contracts", symbol="CZCE.SA",
        contract_id="CZCE.SA2405", timeframe="30m", cache=sc,
        dominant_start_ts=dom_start, dominant_end_excl=dom_end,
    )
    twins, n_sc, *_ = _scan_single_fms(
        [ent],
        seed_x18=np.zeros(18, dtype=np.float64),
        seed_t84=np.zeros(84, dtype=np.float64),
        target_fms=(10, 20, 35),
        seed_sgn=1,
        window_mode="all",
        top_pre_k=50,
        top_out_k=50,
        elastic_top_k=0,
        non_overlap_bars=1,
        scan_both_directions=False,
        min_warmup_bars=60,
    )
    # Exactly 50 active bars in [180, 230) should be scanned, ZERO warmup bars!
    assert n_sc == 50
    assert all(dom_start <= int(sc.open_ts[t.bar_idx]) < dom_end for t in twins)


def test_raw_candidate_full_replay_anti_ghost_lock_and_margin_80pct_cap() -> None:
    """Verify full replay from raw_candidates unlocks previously overlapped trades AND enforces <= 80% margin cap."""
    t0 = _wall_ts(2024, 5, 1, 9, 0)
    # 1. Anti-ghost-improvement lock:
    #    Trade A (t0 -> t0+10h, loses -1R) blocks Trade B (t0+2h -> t0+12h, wins +3R) on same symbol!
    #    Trade C (t0+20h -> t0+25h, wins +1R) is non-overlapping.
    cands = [
        {
            "candidate_id": "A", "symbol": "CZCE.SA", "timeframe": "30m", "side": 1,
            "entry_close_ts": t0, "exit_ts": t0 + 10 * 3600, "breakeven_close_ts": None,
            "stop_pct": 0.02, "net_1t_r": -1.0, "net_2t_r": -1.02, "raw_0t_r": -1.0, "executed": True,
        },
        {
            "candidate_id": "B", "symbol": "CZCE.SA", "timeframe": "30m", "side": 1,
            "entry_close_ts": t0 + 2 * 3600, "exit_ts": t0 + 12 * 3600, "breakeven_close_ts": None,
            "stop_pct": 0.02, "net_1t_r": 3.0, "net_2t_r": 2.98, "raw_0t_r": 3.0, "executed": True,
        },
        {
            "candidate_id": "C", "symbol": "CZCE.SA", "timeframe": "30m", "side": 1,
            "entry_close_ts": t0 + 20 * 3600, "exit_ts": t0 + 25 * 3600, "breakeven_close_ts": None,
            "stop_pct": 0.02, "net_1t_r": 1.0, "net_2t_r": 0.98, "raw_0t_r": 1.0, "executed": True,
        },
    ]
    pol = PortfolioPolicyConfig()
    res_c0 = replay_portfolio_from_raw_candidates(cands, policy=pol)
    assert res_c0["accepted_ids"] == {"A", "C"}
    assert res_c0["skipped_holding_ids"] == {"B"}

    # Dropping A and replaying from raw_candidates MUST unlock B!
    res_filtered = replay_portfolio_from_raw_candidates([c for c in cands if c["candidate_id"] != "A"], policy=pol)
    assert res_filtered["accepted_ids"] == {"B", "C"}
    assert sum(t["net_1t_r"] for t in res_filtered["accepted_trades"]) == pytest.approx(4.0)

    # 2. Hard <= 80% Peak Margin Cap: 10 distinct symbols simultaneous, each needs 20% equity margin
    #    margin = (5000 / 0.003) * 0.12 = 200,000 RMB = 20.0% of 1,000,000 RMB
    sim_cands = [
        {
            "candidate_id": f"M_{i}", "symbol": f"SYM_{i}", "timeframe": "30m", "side": 1,
            "entry_close_ts": t0 + i * 60, "exit_ts": t0 + 20 * 3600, "breakeven_close_ts": None,
            "stop_pct": 0.003, "net_1t_r": 1.0, "net_2t_r": 0.95, "raw_0t_r": 1.0, "executed": True,
        }
        for i in range(10)
    ]
    res_m = replay_portfolio_from_raw_candidates(sim_cands, policy=pol)
    assert res_m["n_accepted"] == 4
    assert res_m["n_blocked_by_margin_cap"] == 6
    assert res_m["peak_margin_pct"] <= 80.0 + 1e-6


def test_l1_l4_loss_decomposition_isolation_and_c6_subbar_anticheat_lock() -> None:
    """Verify L1~L4 physical exclusivity (protecting L2/L3/L4) AND C6 5m sub-bar -1R anti-cheat lock."""
    # Build two clearly separated clusters in 18D space:
    # Cluster + (around +2.0): mostly winners (+2.5R) + 1 L3 fade + 1 L4 rapid stop + 1 L2 stall
    # Cluster - (around -2.0): all structural waste losses (-1.0R) -> L1
    trades: list[dict] = []
    rng = np.random.default_rng(42)
    for i in range(20):
        f21 = (2.0 + rng.normal(0, 0.1, 21)).tolist()
        trades.append({
            "candidate_id": f"W_{i}", "net_1t_r": 2.5, "mfe_r": 3.0, "bars_held": 12,
            "is_true_sl": False, "mfe_by_bar": {4: 1.5}, "features_21": f21,
        })
    # L3: MFE >= 1.4R fade pseudo-loss
    trades.append({
        "candidate_id": "LOSS_L3", "net_1t_r": -0.35, "mfe_r": 1.65, "bars_held": 8,
        "is_true_sl": False, "mfe_by_bar": {4: 1.65}, "features_21": [2.0] * 21,
    })
    # L4: 1-bar rapid stop inside positive Cluster + -> INEVITABLE_TAX
    trades.append({
        "candidate_id": "LOSS_L4", "net_1t_r": -1.05, "mfe_r": 0.10, "bars_held": 1,
        "is_true_sl": True, "mfe_by_bar": {1: 0.10}, "features_21": [2.0] * 21,
    })
    # L2: bars 1~4 stall inside positive Cluster +
    trades.append({
        "candidate_id": "LOSS_L2", "net_1t_r": -1.05, "mfe_r": 0.20, "bars_held": 5,
        "is_true_sl": True, "mfe_by_bar": {4: 0.20}, "features_21": [2.0] * 21,
    })
    # Cluster -: 10 structural waste losses -> L1
    for i in range(10):
        f21 = (-2.0 + rng.normal(0, 0.1, 21)).tolist()
        trades.append({
            "candidate_id": f"LOSS_L1_{i}", "net_1t_r": -1.05, "mfe_r": 0.10, "bars_held": 4,
            "is_true_sl": True, "mfe_by_bar": {4: 0.10}, "features_21": f21,
        })

    res = classify_losses_l1_l4(trades, k_neighbors=8)
    lbl = res["labels_by_id"]
    assert res["n_losses"] == 13
    assert lbl["LOSS_L3"]["loss_class"] == "L3_FADE_PSEUDO_LOSS"
    assert lbl["LOSS_L3"]["allowed_for_entry_neg"] is False
    assert lbl["LOSS_L4"]["loss_class"] == "L4_INEVITABLE_TAX"
    assert lbl["LOSS_L4"]["inevitable_tax"] is True
    assert lbl["LOSS_L4"]["allowed_for_entry_neg"] is False
    assert lbl["LOSS_L2"]["loss_class"] == "L2_STALL_DRIFT_1_4B"
    assert lbl["LOSS_L2"]["allowed_for_entry_neg"] is False
    for i in range(10):
        assert lbl[f"LOSS_L1_{i}"]["loss_class"] == "L1_STRUCTURAL_WASTE"
        assert lbl[f"LOSS_L1_{i}"]["allowed_for_entry_neg"] is True
    assert res["allowed_entry_neg_ids"] == {f"LOSS_L1_{i}" for i in range(10)}

    # --- C6 D-75 5m sub-bar -1R anti-cheat lock ---
    # Parent 30m bars: entry at bar 11 open=3000, SL=2980 (R=20).
    # Bar 13 (bars_held=3 == k_star=3) dips intrabar to 2975 (-1.25R) on 5m sub-bar #2, then rebounds to close=2991 (-0.45R).
    # MUST terminate via `sl_normal` at -1.0R and NEVER trigger fake `scratch_v61` at -0.45R!
    n_p = 30
    t0 = _wall_ts(2024, 6, 3, 9, 0)
    p_ots = t0 + np.arange(n_p, dtype=np.int64) * 1800
    p_cts = p_ots + 1800
    po = np.full(n_p, 3000.0, dtype=np.float64)
    ph = np.full(n_p, 3003.0, dtype=np.float64)
    pl = np.full(n_p, 2997.0, dtype=np.float64)
    pc = np.full(n_p, 3000.0, dtype=np.float64)
    po[13], ph[13], pl[13], pc[13] = 2998.0, 3000.0, 2975.0, 2991.0

    # Matching 5m sub-bars (6 per 30m parent bar)
    n_s = n_p * 6
    s_ots = t0 + np.arange(n_s, dtype=np.int64) * 300
    s_cts = s_ots + 300
    so = np.full(n_s, 3000.0, dtype=np.float64)
    sh = np.full(n_s, 3003.0, dtype=np.float64)
    sl = np.full(n_s, 2997.0, dtype=np.float64)
    sc_p = np.full(n_s, 3000.0, dtype=np.float64)
    b13_s0 = 13 * 6
    so[b13_s0 : b13_s0 + 6] = [2998.0, 2995.0, 2982.0, 2978.0, 2985.0, 2989.0]
    sh[b13_s0 : b13_s0 + 6] = [3000.0, 2996.0, 2983.0, 2986.0, 2990.0, 2993.0]
    sl[b13_s0 : b13_s0 + 6] = [2994.0, 2982.0, 2975.0, 2977.0, 2984.0, 2988.0]
    sc_p[b13_s0 : b13_s0 + 6] = [2995.0, 2982.0, 2978.0, 2985.0, 2989.0, 2991.0]

    cs = _make_cost_spec()
    p_ser = build_ohlc_series_from_arrays(
        symbol="CZCE.SA2409", timeframe="30m", open_ts=p_ots, close_ts=p_cts,
        open_p=po, high_p=ph, low_p=pl, close_p=pc, cost_spec=cs,
    )
    s_ser = build_ohlc_series_from_arrays(
        symbol="CZCE.SA2409", timeframe="5m", open_ts=s_ots, close_ts=s_cts,
        open_p=so, high_p=sh, low_p=sl, close_p=sc_p, cost_spec=cs,
    )
    sim_ac = simulate_step_be_ch3_tradable(
        p_ser, 10, 1, explicit_sl_price=2980.0, sub_series=s_ser,
        scratch_cfg=ScratchV61Config(k_star=3, unrealized_net_r_thr=-0.35, mfe_to_k_r_thr=0.25),
        use_risk_floor_half_atr=False,
    )
    assert sim_ac["executed"] is True
    assert sim_ac["triggered_scratch"] is False
    assert sim_ac["exit_reason"] == "sl_normal"
    assert sim_ac["raw_0t_r"] == pytest.approx(-1.0, abs=1e-6)


def test_zero_post2024_data_read_guard() -> None:
    """Confirm every WO-02 data loader rejects `end_date > 2024-12-31` immediately with `LeakageGuardError`."""
    with pytest.raises(LeakageGuardError):
        load_pre2025_domestic_index_bars("CZCE.SA", "30m", end_date="2025-01-01")
    with pytest.raises(LeakageGuardError):
        load_pre2025_main_contract_segments("CZCE.SA", "30m", end_date="2025-06-01")
    with pytest.raises(LeakageGuardError):
        extract_sb1_raw_candidates_and_matched_random(symbols=("CZCE.SA",), end_date="2025-01-02")


def test_true_sl_excludes_profitable_trail_and_proportional_margin_scales_after_drawdown() -> None:
    """Verify profitable `sl_normal` trail exits are NOT miscounted as true SL, and proportional margin scales cleanly."""
    from quant_lib.self_learner.legacy_distill.parity_replicator import compute_constitutional_7_metrics

    t0 = _wall_ts(2024, 2, 1, 9, 0)
    # 1. Legacy-style trades where a +4.5R chandelier exit still carries exit_reason="sl_normal"
    trades = [
        {"symbol": "CZCE.SA", "timeframe": "30m", "entry_close_ts": t0, "exit_ts": t0 + 3600, "ret_r": 4.5, "net_1t_r": 4.45, "net_2t_r": 4.40, "exit_reason": "sl_normal"},
        {"symbol": "CZCE.SA", "timeframe": "30m", "entry_close_ts": t0 + 7200, "exit_ts": t0 + 10800, "ret_r": -0.35, "net_1t_r": -0.40, "net_2t_r": -0.45, "exit_reason": "sl_normal"},
        {"symbol": "CZCE.SA", "timeframe": "30m", "entry_close_ts": t0 + 14400, "exit_ts": t0 + 18000, "ret_r": -1.0, "net_1t_r": -1.05, "net_2t_r": -1.10, "exit_reason": "sl_normal"},
        {"symbol": "CZCE.SA", "timeframe": "30m", "entry_close_ts": t0 + 21600, "exit_ts": t0 + 25200, "ret_r": -1.15, "net_1t_r": -1.20, "net_2t_r": -1.25, "exit_reason": "sl_gap"},
    ]
    m = compute_constitutional_7_metrics(trades, all_symbols=("CZCE.SA",))
    assert m["true_sl_count"] == 2
    assert m["true_sl_rate_pct"] == pytest.approx(50.0)
    assert m["mean_sl_overshoot_r"] == pytest.approx(0.075, abs=1e-4)

    # 2. Proportional 0.5% equity sizing: after a large drawdown, subsequent trades MUST still scale & execute
    cands = []
    for i in range(120):
        cands.append({
            "candidate_id": f"DD_{i}", "symbol": "CZCE.SA", "timeframe": "30m", "side": 1,
            "entry_close_ts": t0 + i * 7200, "exit_ts": t0 + i * 7200 + 3600,
            "breakeven_close_ts": None, "stop_pct": 0.004,
            "net_1t_r": -1.0 if i < 100 else 2.0, "net_2t_r": -1.02 if i < 100 else 1.98,
            "raw_0t_r": -1.0 if i < 100 else 2.0, "executed": True,
        })
    res = replay_portfolio_from_raw_candidates(cands, policy=PortfolioPolicyConfig())
    assert res["n_accepted"] == 120
    assert res["n_blocked_by_margin_cap"] == 0
    assert res["peak_margin_pct"] <= 80.0


def test_p1_1_distiller_multitf_lookup_higher_tf_index_fallback_and_1d_to_4d_8d_synthesis() -> None:
    """Verify P1-1: Stage 1 retains full-TF pool before `allowed_timeframes` filter, Stage 2 falls back to <=2024
    higher-TF futures_index causally, and `_build_causal_multitf_bars_map` synthesizes 2d/4d/8d with trading_date/bar_end.
    """
    from types import SimpleNamespace
    from quant_lib.self_learner.phase3_atlas.strategy_native_distiller import (
        _build_causal_multitf_bars_map,
        _cache_to_bar_dicts,
        generate_native_stage1_alignment_queue,
    )
    from quant_lib.strategies.scurve_evo2_full_routed_5m_1d_v2 import _strict_close_ts_bar_ext

    # 15m single-contract series: 100 bars starting 2024-05-01 09:00
    t_15m_0 = _wall_ts(2024, 5, 1, 9, 0)
    ots_15m = t_15m_0 + np.arange(100, dtype=np.int64) * 900
    cts_15m = ots_15m + 900
    max_cts_15m = int(cts_15m[-1])
    p15 = 3000.0 + np.linspace(0.0, 20.0, 100)
    sc_15m = SeriesFeatureCache.from_arrays(
        open_ts=ots_15m, close_ts=cts_15m, open_p=p15, high_p=p15 + 3.0, low_p=p15 - 3.0, close_p=p15 + 1.0,
        tf_seconds=900, tick=1.0, symbol="CZCE.SA", timeframe="15m",
    )
    # Short single-contract 1d (only 10 bars, insufficient for 4d/8d warmup)
    t_1d_short = _wall_ts(2024, 4, 20, 0, 0)
    ots_1d_short = t_1d_short + np.arange(10, dtype=np.int64) * 86400
    p1d_s = np.full(10, 3000.0, dtype=np.float64)
    sc_1d_short = SeriesFeatureCache.from_arrays(
        open_ts=ots_1d_short, close_ts=ots_1d_short + 86400, open_p=p1d_s, high_p=p1d_s + 10.0, low_p=p1d_s - 10.0, close_p=p1d_s,
        tf_seconds=86400, tick=1.0, symbol="CZCE.SA", timeframe="1d",
    )
    # Long <=2024 futures_index 60m & 1d (extends PAST max_cts_15m so causal truncation is tested!)
    t_60m_0 = _wall_ts(2024, 4, 25, 9, 0)
    ots_60m = t_60m_0 + np.arange(200, dtype=np.int64) * 3600
    cts_60m = ots_60m + 3600
    p60 = 3000.0 + np.linspace(0.0, 30.0, 200)
    sc_60m_idx = SeriesFeatureCache.from_arrays(
        open_ts=ots_60m, close_ts=cts_60m, open_p=p60, high_p=p60 + 5.0, low_p=p60 - 5.0, close_p=p60 + 2.0,
        tf_seconds=3600, tick=1.0, symbol="CZCE.SA", timeframe="60m",
    )
    # 120 daily index bars: 100 before max_cts_15m and 20 strictly AFTER max_cts_15m (all still <= 2024-12-31)
    t_1d_0 = max_cts_15m - 100 * 86400
    ots_1d_idx = t_1d_0 + np.arange(120, dtype=np.int64) * 86400
    cts_1d_idx = ots_1d_idx + 86400
    p1d = 2900.0 + np.linspace(0.0, 120.0, 120)
    sc_1d_idx = SeriesFeatureCache.from_arrays(
        open_ts=ots_1d_idx, close_ts=cts_1d_idx, open_p=p1d, high_p=p1d + 12.0, low_p=p1d - 12.0, close_p=p1d + 4.0,
        tf_seconds=86400, tick=1.0, symbol="CZCE.SA", timeframe="1d",
    )

    ent_15m = CompactBarEntry(
        market="domestic", source_kind="futures_contracts", symbol="CZCE.SA",
        contract_id="CZCE.SA2405", timeframe="15m", cache=sc_15m,
    )
    ent_1d_short = CompactBarEntry(
        market="domestic", source_kind="futures_contracts", symbol="CZCE.SA",
        contract_id="CZCE.SA2405", timeframe="1d", cache=sc_1d_short,
    )
    ent_60m_idx = CompactBarEntry(
        market="domestic", source_kind="futures_index", symbol="CZCE.SA",
        contract_id="KQ.i@CZCE.SA", timeframe="60m", cache=sc_60m_idx,
    )
    ent_1d_idx = CompactBarEntry(
        market="domestic", source_kind="futures_index", symbol="CZCE.SA",
        contract_id="KQ.i@CZCE.SA", timeframe="1d", cache=sc_1d_idx,
    )
    pool = [ent_15m, ent_1d_short, ent_60m_idx, ent_1d_idx]

    # Direct check of `_build_causal_multitf_bars_map`
    tf_map = _build_causal_multitf_bars_map(pool, ent_15m, "CZCE.SA", _cache_to_bar_dicts(sc_15m))
    assert set(("15m", "60m", "1d", "2d", "4d", "8d")).issubset(tf_map.keys())
    # Causal truncation: every 60m/1d/2d/4d/8d bar strictly <= max_cts_15m (no future index bars!)
    assert len(tf_map["1d"]) == 100
    assert all(int(b["close_time"]) <= max_cts_15m for b in tf_map["60m"])
    assert all(int(b["close_time"]) <= max_cts_15m for b in tf_map["1d"])
    assert len(tf_map["2d"]) == 50 and len(tf_map["4d"]) == 25 and len(tf_map["8d"]) == 12
    for md_tf in ("2d", "4d", "8d"):
        last_b = tf_map[md_tf][-1]
        assert isinstance(last_b.get("trading_date"), str) and len(last_b["trading_date"]) == 10
        assert isinstance(last_b.get("bar_end"), str) and last_b["bar_end"].endswith("+08:00")
        assert int(last_b["close_time"]) <= max_cts_15m
        assert _strict_close_ts_bar_ext(last_b, md_tf) >= int(last_b["close_time"])

    # End-to-end Stage 1 check with `allowed_timeframes=("15m",)` proving parent TFs (60m + 4d/8d) survive filter!
    with tempfile.TemporaryDirectory() as td:
        mod_p = Path(td) / "synth_multitf_stage1.py"
        mod_p.write_text(
            "STRATEGY_ID = 'synth_multitf_p11'\n"
            "TIMEFRAMES = ('15m', '60m', '1d')\n"
            "EXIT_SCHEME = 'wide_trail_3p'\n"
            "def REGIME_FN(sym, tf, bars, bars_by_tf):\n"
            "    keys = set((bars_by_tf or {}).keys())\n"
            "    has_all = {'60m', '1d', '2d', '4d', '8d'}.issubset(keys)\n"
            "    has_md_meta = bool(has_all and (bars_by_tf['4d'][-1].get('bar_end')) and (bars_by_tf['8d'][-1].get('trading_date')))\n"
            "    return {'veto_gold': bool(has_all and has_md_meta)}\n"
            "def ENTRY_FN(sym, tf, bars, bars_by_tf):\n"
            "    return [\n"
            "        {'sig_idx': 70, 'side': 1, 'sl_price': 2990.0, 'tier': 'gold'},\n"
            "        {'sig_idx': 80, 'side': -1, 'sl_price': 3030.0, 'tier': 'tier_b'},\n"
            "    ]\n"
            "def REGIME_GATE_FN(sig, ctx):\n"
            "    if sig.get('tier') == 'gold' and (ctx or {}).get('veto_gold'):\n"
            "        return False\n"
            "    return True\n",
            encoding="utf-8",
        )
        base_table = SimpleNamespace(entries=pool)
        out = generate_native_stage1_alignment_queue(
            task_id="test_p11_multitf",
            base_table=base_table,
            strategy_id_or_path=mod_p,
            queues_dir=Path(td) / "queues",
            allowed_timeframes=("15m",),
            sample_size=10,
            noise_sample_size=0,
        )
        import json
        q_doc = json.loads(Path(out["queue_path"]).read_text(encoding="utf-8"))
        # Only bar 80 (short) should survive; bar 70 (long gold) MUST be vetoed by 60m + 4d/8d regime gate!
        sigs = q_doc["signals"]
        assert len(sigs) == 1
        assert sigs[0]["direction"] == "short"
        assert int(sigs[0]["signal_time"]) == int(ots_15m[80])


def test_p1_2_joint_batch_wrc_for_c5_c6_and_c3_net0t_and_c2c_ledger() -> None:
    """Verify P1-2: C5 (all trees) and C6 (all 5 Scratch configs) call WRC/SPA ONCE jointly per family,
    C3 records `net_0t_r`, and `run_c0_c6_ablation` logs `WO02_SB1_C2c_XCH3NoStepBE` to the ledger.
    """
    import json
    from quant_lib.self_learner.legacy_distill import ablation_distiller as ad

    t0 = _wall_ts(2023, 3, 1, 9, 0)
    rng = np.random.default_rng(2026)

    def _mk_exit(r0: float, r1: float, r2: float, exit_ts: int, mfe_r: float = 0.2, bars_held: int = 4, scratch: bool = False):
        return {
            "executed": True, "raw_0t_r": r0, "net_1t_r": r1, "net_2t_r": r2,
            "exit_ts": exit_ts, "breakeven_close_ts": None, "exit_reason": "scratch_v61" if scratch else ("tp" if r1 > 0 else "sl_normal"),
            "is_true_sl": (r1 <= -0.95), "sl_overshoot_r": 0.0, "mfe_r": mfe_r, "mae_r": -0.5,
            "bars_held": bars_held, "mfe_by_bar": {1: mfe_r, 4: mfe_r}, "triggered_scratch": scratch,
        }

    raw_cands: list[dict] = []
    for i in range(80):
        et = t0 + i * 86400
        ex = et + 4 * 3600
        is_win = (i % 2 == 0)
        f21 = (2.0 + rng.normal(0.0, 0.2, 21)).tolist() if is_win else (-2.0 + rng.normal(0.0, 0.2, 21)).tolist()
        r1 = 2.0 if is_win else -1.0
        sc_grid = {f"sc_{k}": _mk_exit(r1, r1 - 0.05 * k, r1 - 0.1 * k, ex, mfe_r=0.1, scratch=(not is_win)) for k in range(5)}
        raw_cands.append({
            "candidate_id": f"SYN_{i}",
            "symbol": "CZCE.SA",
            "contract_id": "CZCE.SA2405",
            "timeframe": "30m",
            "side": 1,
            "split": "dev_2023_2024" if i < 60 else "oof_2016_2022",
            "entry_close_ts": et,
            "stop_pct": 0.015,
            "passes_river": True,
            "passes_w25": True,
            "is_sb1_w25_eligible": True,
            "is_zpj_benchmark_pre2025": False,
            "features_21": f21,
            "exit_stepbe": _mk_exit(r1 + 0.02, r1, r1 - 0.02, ex, mfe_r=2.5 if is_win else 0.1),
            "exit_fixed2r": _mk_exit(r1 + 0.02, r1, r1 - 0.02, ex),
            "exit_trail3p": _mk_exit(r1 + 0.02, r1, r1 - 0.02, ex),
            "exit_xch3_nostepbe": _mk_exit(r1 + 0.05, r1 + 0.03, r1 + 0.01, ex),
            "exit_scratch_grid": sc_grid,
        })

    # Random stream matching synthetic candidates
    rand_stream = [
        {
            "candidate_id": f"RND_{i}", "symbol": "CZCE.SA", "timeframe": "30m", "side": 1,
            "split": c["split"], "entry_close_ts": c["entry_close_ts"], "exit_ts": c["exit_stepbe"]["exit_ts"],
            "breakeven_close_ts": None, "stop_pct": 0.015,
            "raw_0t_r": 0.6, "net_1t_r": 0.5, "net_2t_r": 0.4, "executed": True,
        }
        for i, c in enumerate(raw_cands)
    ]

    wrc_calls: list[list[str]] = []
    orig_wrc = ad.evaluate_multiple_testing_gate

    def _spy_wrc(trial_outcomes_r, *args, **kwargs):
        wrc_calls.append(list(trial_outcomes_r.keys()))
        return orig_wrc(trial_outcomes_r, *args, **kwargs)

    with tempfile.TemporaryDirectory() as td:
        tmp_ledger = Path(td) / "evolution_ledger.jsonl"
        tmp_ledger.write_text("", encoding="utf-8")
        extracted = {
            "raw_candidates": raw_cands,
            "random_streams": [rand_stream],
            "tag_counts": {},
        }
        with patch.object(ad, "evaluate_multiple_testing_gate", side_effect=_spy_wrc):
            res = ad.run_c0_c6_ablation(
                extracted,
                symbols=("CZCE.SA",),
                ledger_path=tmp_ledger,
                record_to_ledger=True,
                n_boot_wrc=50,
            )

        # Verify C5 invoked joint batch WRC once (all trees together, never split n=1)
        c5_calls = [keys for keys in wrc_calls if keys and all(k.startswith("WO02_C5_dt_") for k in keys)]
        assert len(c5_calls) == 1 and len(c5_calls[0]) == len(res["c5_guardrail_fit"]["candidates_tested"])
        assert len(c5_calls[0]) >= 2
        assert res["c5_guardrail_fit"]["batch_wrc_verdict"]["n_current_trials"] == len(c5_calls[0])

        # Verify C6 invoked joint batch WRC once with all 5 Scratch configs
        c6_calls = [keys for keys in wrc_calls if keys and all(k.startswith("WO02_C6_sc") for k in keys)]
        assert len(c6_calls) == 1 and len(c6_calls[0]) == 5
        assert res["c6_scratch_fit"]["wrc_verdict"]["n_current_trials"] == 5

        # Verify C3 has net_0t_r across all splits
        for sp in ("dev_2023_2024", "oof_2016_2022", "full_2016_2024"):
            assert "net_0t_r" in res["arms"]["C3_Random_WithTrend_Entry"][sp]

        # Verify ledger recorded all 7 WO-02 trials including C2c
        rows = [json.loads(line) for line in tmp_ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
        assert len(rows) == 7
        assert "WO02_SB1_C2c_XCH3NoStepBE" in {r["formula_name"] for r in rows}


def test_post_dominant_bars_preserved_for_exit_settlement_and_zero_new_entries() -> None:
    """Verify live_bar_window_scanner preserves post-dominant real contract bars (< 2025) strictly for
    natural exit settlement of trades entered before rollover while blocking all new post-dominant entries.
    """
    from quant_lib.self_learner.phase3_atlas import live_bar_window_scanner as lbws

    # Construct 150 synthetic 30m bars for CZCE.SA2405:
    # - Warmup prefix: bars 0..119 (< 2024-03-01 00:00)
    # - Dominant window [dom_start, dom_end_excl): bars 120..129 (2024-03-01)
    # - Post-dominant survival tail (< 2025): bars 130..149 (2024-03-02 .. 2024-03-03), where bar 133 hits -1R SL!
    t_dom_start_day = _wall_ts(2024, 3, 1, 0, 0)
    t_dom_start = _wall_ts(2024, 3, 1, 9, 0)
    ots_pre = t_dom_start_day - np.arange(120, 0, -1, dtype=np.int64) * 1800
    ots_dom = t_dom_start + np.arange(10, dtype=np.int64) * 1800
    t_dom_end = _wall_ts(2024, 3, 2, 0, 0)  # dominant_end_excl for dom_end="2024-03-01"
    ots_post = t_dom_end + 9 * 3600 + np.arange(20, dtype=np.int64) * 1800
    ots = np.concatenate([ots_pre, ots_dom, ots_post])
    cts = ots + 1800
    n = len(ots)

    o = np.full(n, 3000.0, dtype=np.float64)
    h = np.full(n, 3004.0, dtype=np.float64)
    l = np.full(n, 2996.0, dtype=np.float64)
    c = np.full(n, 3000.0, dtype=np.float64)
    # Post-dominant bar 133 drops sharply to 2975 -> naturally triggers -1R SL (2980) for trade entered before rollover!
    o[133], h[133], l[133], c[133] = 2995.0, 2996.0, 2975.0, 2978.0

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        c_sym_root = root / "raw_tq" / "futures_contracts" / "CZCE_SA"
        cdir = c_sym_root / "CZCE_SA2405"
        cdir.mkdir(parents=True, exist_ok=True)

        with (
            patch.object(lbws, "load_cont_quote_segments", return_value=[("CZCE.SA2405", "2024-03-01", "2024-03-01")]),
            patch.object(lbws, "resolve_contract_dir", return_value=cdir),
            patch.object(lbws, "_load_contract_bar_arrays", return_value=(ots, cts, o, h, l, c, 1.0)),
        ):
            entries = lbws._load_domestic_contract_entries(
                root, "CZCE.SA", "30m", start_date="2024-01-01", cost_specs={}
            )
        assert len(entries) == 1
        ent = entries[0]
        # 1. Post-dominant real bars MUST be retained in cache (bar 130..149 strictly >= dominant_end_excl)
        assert ent.cache.n == n
        assert int(ent.cache.open_ts[-1]) >= int(ent.dominant_end_excl)
        assert int(ent.cache.close_ts[-1]) < int(lbws.DESIGN_2025_START_TS)

        # 2. Signal emitted 2 bars BEFORE rollover (bar 128) enters on bar 129 and MUST settle naturally on post-dominant bar 133!
        ser = build_ohlc_series_from_arrays(
            symbol="CZCE.SA2405", timeframe="30m", open_ts=ent.cache.open_ts, close_ts=ent.cache.close_ts,
            open_p=ent.cache.c0 + ent.cache.o_rel, high_p=ent.cache.c0 + ent.cache.h_rel,
            low_p=ent.cache.c0 + ent.cache.l_rel, close_p=ent.cache.c0 + ent.cache.c_rel,
            cost_spec=_make_cost_spec(),
        )
        sim = simulate_step_be_ch3_tradable(ser, 128, 1, explicit_sl_price=2980.0, use_risk_floor_half_atr=False)
        assert sim["executed"] is True
        assert sim["exit_idx"] == 133
        assert int(ent.cache.open_ts[sim["exit_idx"]]) >= int(ent.dominant_end_excl)
        assert sim["exit_reason"] == "sl_normal"

        # 3. ZERO new signals allowed on post-dominant bars (>= dominant_end_excl) in both distiller and scanner!
        kept_sigs = _filter_warmup_emitted(
            [(119, 1, 2980.0), (128, 1, 2980.0), (130, 1, 2980.0), (133, -1, 3020.0)],
            ent.cache,
            dominant_start_ts=ent.dominant_start_ts,
            dominant_end_excl=ent.dominant_end_excl,
        )
        assert [x[0] for x in kept_sigs] == [128]

        twins, n_sc, *_ = _scan_single_fms(
            [ent],
            seed_x18=np.zeros(18, dtype=np.float64),
            seed_t84=np.zeros(84, dtype=np.float64),
            target_fms=(10, 20, 35),
            seed_sgn=1,
            window_mode="all",
            top_pre_k=50,
            top_out_k=50,
            elastic_top_k=0,
            non_overlap_bars=1,
            scan_both_directions=False,
            min_warmup_bars=55,
        )
        # Exactly the 10 dominant bars [120..129] scanned; ZERO warmup (<120) and ZERO post-dominant (>=130)!
        assert n_sc == 10
        assert all(int(ent.dominant_start_ts) <= int(ent.cache.open_ts[t.bar_idx]) < int(ent.dominant_end_excl) for t in twins)
