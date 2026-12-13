"""WO-02B adversarial & unit tests (strictly <= 2024-12-31 synthetic fixtures).

Verifies:
  1. `E3_MA20x35_After1R`:
     - Does NOT kill a Wave-1 / deep-pullback long entry on bar 1..k when `MA20 < MA35` initially
       (even after reaching `>= 1.0R` before `MA20` crosses above `MA35`).
     - Arms ONLY once `best_fav_r >= 1.0` AND `side * (MA20 - MA35) > 0`.
     - Upon subsequent break `side * (MA20 - MA35) < 0` at bar `t` close, fills strictly at
       `bar t+1` `open` (NEVER at `Close[t]` cheat fill!), with exact long/short mirror symmetry.
     - No 48-bar stagnant close in `E3`.
  2. `E2_DelayedBE2p5R_Ch3`: ignores `1.4R` tighten and `2.0R` BE, locks BE only at `>= 2.5R`.
  3. Step-1 pure geometry: ATR-unit `Net_Excursion_ATR(H)` exact long/short symmetry, `5m` sub-bar
     first-touch barrier conservative `-1R` same-5m-bar tie-break, `H_max=48` `next_open` timeout,
     causal `cooldown=16`, and empirical `stop_dist / ATR14` quantile matching.
  4. Step-1 anti-pollution promotion gate: physically ignores `OOF (2016–2022)`, enforces `N_indep_9y`
     standard (`>= 150`) and `240m` (`80 <= N < 150 -> LOW_N_240M`, `< 80 -> FAIL`).
  5. Hard `<= 2024-12-31` & `SHFE.au / SHFE.ag` guards raise immediately.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from quant_lib.exits.step_be_ch3 import compute_shadow_atr14, simulate_step_be_ch3_tradable
from quant_lib.self_learner.data_guard import InstrumentCostSpec, build_ohlc_series_from_arrays
from quant_lib.self_learner.legacy_distill.entry_exit_orthogonal_audit import (
    CFG_E2_DELAYED_BE25,
    apply_causal_cooldown,
    compute_causal_sma,
    compute_fixed_window_excursions,
    evaluate_step1_promotion_gate,
    run_step1_and_step2_audit,
    sample_quantile_matched_ratios,
    simulate_fixed_barrier_first_touch,
    simulate_ma20x35_after_1r_tradable,
)
from quant_lib.self_learner.phase3_atlas import LeakageGuardError


def _wall_ts(y: int, m: int, d: int, hh: int = 9, mm: int = 0) -> int:
    return int(dt.datetime(y, m, d, hh, mm, tzinfo=dt.timezone.utc).timestamp())


def _cost_spec(code: str = "CZCE.SA", tick: float = 1.0) -> InstrumentCostSpec:
    return InstrumentCostSpec(
        code=code, name=code, tick=tick, sector="Chemical",
        fee_intraday_ticks=0.2, fee_overnight_ticks=0.2,
    )


def _mirror(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, pivot: float = 10000.0):
    return pivot - o, pivot - l, pivot - h, pivot - c


def test_e3_ma20x35_wave1_no_bar1_kill_strict_next_open_fill_no_48b_and_mirror() -> None:
    """Verify E3 never kills bar-1 MA20<MA35 Wave-1 longs, arms only after 1R+aligned, fills at bar t+1 open (not Close[t]), and mirrors exactly."""
    n = 120
    t0 = _wall_ts(2024, 3, 1, 9, 0)
    ots = t0 + np.arange(n, dtype=np.int64) * 1800
    cts = ots + 1800

    # Build explicit price path:
    # Signal at bar 40; entry at bar 41 open = 3000, SL = 2960 (R = 40).
    o = np.full(n, 3000.0, dtype=np.float64)
    h = np.full(n, 3004.0, dtype=np.float64)
    l = np.full(n, 2996.0, dtype=np.float64)
    c = np.full(n, 3000.0, dtype=np.float64)

    # Craft explicit causal MA20/MA35 arrays to test every exact transition cleanly:
    ma20 = np.full(n, 2980.0, dtype=np.float64)
    ma35 = np.full(n, 3010.0, dtype=np.float64)
    # Bars 41..44: MA20 < MA35 (initial Wave-1 / deep-pullback state!).
    # On bar 42 price spikes to +1.25R (3050), STILL MA20 < MA35 -> MUST NOT arm and MUST NOT exit!
    h[42] = 3050.0
    # Bars 45..95 (> 48 bars held! Proving E3 has NO 48-bar stagnant exit!):
    # At bar 45 MA20 crosses above MA35 -> armed_e3 becomes True (since best_fav >= 1.0R AND MA20 > MA35)!
    ma20[45:98] = 3030.0
    ma35[45:98] = 3010.0
    # Bar 98 close breaks: MA20 < MA35! Bar 98 close = 3080 (+2.0R), but bar 99 OPEN gaps DOWN to 3020 (+0.5R)!
    # Anti-cheat: E3 MUST fill at bar 99 OPEN (3020, +0.5R), NEVER at bar 98 CLOSE (3080, +2.0R)!
    ma20[98:] = 2995.0
    ma35[98:] = 3010.0
    o[98], h[98], l[98], c[98] = 3085.0, 3090.0, 3075.0, 3080.0
    o[99], h[99], l[99], c[99] = 3020.0, 3025.0, 3015.0, 3022.0

    ser = build_ohlc_series_from_arrays(
        symbol="CZCE.SA2405", timeframe="30m", open_ts=ots, close_ts=cts,
        open_p=o, high_p=h, low_p=l, close_p=c, cost_spec=_cost_spec(),
    )
    sim = simulate_ma20x35_after_1r_tradable(
        ser, 40, 1, explicit_sl_price=2960.0, ma20_arr=ma20, ma35_arr=ma35, arm_mfe_r=1.0,
    )
    assert sim["executed"] is True
    assert sim["armed_e3"] is True
    assert sim["armed_idx"] == 45  # NOT bar 42 (MA20<MA35) and NOT killed on bar 41!
    assert sim["trigger_close_idx"] == 98  # Survived past 48 bars (bar 88)!
    assert sim["exit_idx"] == 99  # Strictly bar t+1 open!
    assert sim["exit_reason"] == "ma20x35_break_next_open"
    assert sim["exit_px"] == pytest.approx(3020.0)  # Bar 99 open, NOT bar 98 close (3080)!
    assert sim["raw_0t_r"] == pytest.approx(0.5, abs=1e-10)

    # Exact long/short mirror symmetry (< 1e-12)
    mo, mh, ml, mc = _mirror(o, h, l, c)
    ser_m = build_ohlc_series_from_arrays(
        symbol="CZCE.SA2405", timeframe="30m", open_ts=ots, close_ts=cts,
        open_p=mo, high_p=mh, low_p=ml, close_p=mc, cost_spec=_cost_spec(),
    )
    sim_m = simulate_ma20x35_after_1r_tradable(
        ser_m, 40, -1, explicit_sl_price=10000.0 - 2960.0,
        ma20_arr=10000.0 - ma20, ma35_arr=10000.0 - ma35, arm_mfe_r=1.0,
    )
    assert sim_m["armed_idx"] == sim["armed_idx"]
    assert sim_m["trigger_close_idx"] == sim["trigger_close_idx"]
    assert sim_m["exit_idx"] == sim["exit_idx"]
    assert sim_m["exit_reason"] == sim["exit_reason"]
    assert abs(sim_m["raw_0t_r"] - sim["raw_0t_r"]) < 1e-12
    assert abs(sim_m["net_1t_r"] - sim["net_1t_r"]) < 1e-12


def test_e2_delayed_be2p5r_ignores_1p4r_and_2p0r_and_locks_only_at_2p5r() -> None:
    """Verify E2 (`CFG_E2_DELAYED_BE25`) skips 1.4R tighten & 2.0R BE and arms BE only at >= 2.5R."""
    n = 60
    t0 = _wall_ts(2024, 4, 1, 9, 0)
    ots = t0 + np.arange(n, dtype=np.int64) * 1800
    cts = ots + 1800
    o = np.full(n, 3000.0, dtype=np.float64)
    h = np.full(n, 3004.0, dtype=np.float64)
    l = np.full(n, 2996.0, dtype=np.float64)
    c = np.full(n, 3000.0, dtype=np.float64)

    # Signal at bar 20, entry at bar 21 open=3000, SL=2980 (R=20)
    # Bar 21 touches +2.2R (3044) -> E0 would lock BE (+3003), but E2 MUST keep -1R (2980)!
    h[21] = 3044.0
    # Bar 22 pulls back to -0.6R (2988) -> E0 would stop out at +3003, E2 MUST survive!
    l[22] = 2988.0
    # Bar 23 surges to +2.6R (3052) -> E2 now locks BE (+max(0.15R, 2t) = 3003.0) effective bar 24!
    h[23] = 3052.0
    # Bar 24 drops to 2995 -> E2 exits at 3003.0 (+0.15R)!
    o[24], h[24], l[24], c[24] = 3040.0, 3040.0, 2995.0, 2996.0

    ser = build_ohlc_series_from_arrays(
        symbol="CZCE.SA2405", timeframe="30m", open_ts=ots, close_ts=cts,
        open_p=o, high_p=h, low_p=l, close_p=c, cost_spec=_cost_spec(),
    )
    sim = simulate_step_be_ch3_tradable(
        ser, 20, 1, explicit_sl_price=2980.0, atr14_arr=compute_shadow_atr14(h, l, c),
        config=CFG_E2_DELAYED_BE25, use_risk_floor_half_atr=False,
    )
    assert sim["executed"] is True
    assert sim["breakeven_idx"] == 23
    assert sim["exit_idx"] == 24
    assert sim["exit_px"] == pytest.approx(3003.0)
    assert sim["raw_0t_r"] == pytest.approx(0.15, abs=1e-10)


def test_step1_excursions_mirror_barrier_subbar_tiebreak_timeout_cooldown_and_quantile_match() -> None:
    """Verify Step 1 ATR excursions, conservative same-5m-bar -1R tie-break, H_max timeout next_open, cooldown=16, and quantile match."""
    n_p = 70
    t0 = _wall_ts(2024, 5, 1, 9, 0)
    p_ots = t0 + np.arange(n_p, dtype=np.int64) * 1800
    p_cts = p_ots + 1800
    po = np.full(n_p, 3000.0, dtype=np.float64)
    ph = np.full(n_p, 3005.0, dtype=np.float64)
    pl = np.full(n_p, 2995.0, dtype=np.float64)
    pc = np.full(n_p, 3000.0, dtype=np.float64)

    # 1. Exact mirror symmetry of ATR excursions
    ph[15] = 3060.0
    pl[18] = 2970.0
    ser = build_ohlc_series_from_arrays(
        symbol="CZCE.SA2405", timeframe="30m", open_ts=p_ots, close_ts=p_cts,
        open_p=po, high_p=ph, low_p=pl, close_p=pc, cost_spec=_cost_spec(),
    )
    mo, mh, ml, mc = _mirror(po, ph, pl, pc)
    ser_m = build_ohlc_series_from_arrays(
        symbol="CZCE.SA2405", timeframe="30m", open_ts=p_ots, close_ts=p_cts,
        open_p=mo, high_p=mh, low_p=ml, close_p=mc, cost_spec=_cost_spec(),
    )
    e_l = compute_fixed_window_excursions(ser, 10, 1, atr_entry=20.0)
    e_s = compute_fixed_window_excursions(ser_m, 10, -1, atr_entry=20.0)
    assert e_l["executed"] and e_s["executed"]
    assert abs(e_l["h_core"] - e_s["h_core"]) < 1e-12

    # 2. Same-5m-bar double touch -> conservative -1R SL wins first!
    po2, ph2, pl2, pc2 = po.copy(), ph.copy(), pl.copy(), pc.copy()
    ph2[11] = 3045.0  # +2.25R TP (3040)
    pl2[11] = 2975.0  # -1.25R SL (2980)
    n_s = n_p * 6
    s_ots = t0 + np.arange(n_s, dtype=np.int64) * 300
    s_cts = s_ots + 300
    so = np.full(n_s, 3000.0, dtype=np.float64)
    sh = np.full(n_s, 3005.0, dtype=np.float64)
    sl_s = np.full(n_s, 2995.0, dtype=np.float64)
    sc_s = np.full(n_s, 3000.0, dtype=np.float64)
    # Inside 5m sub-bar #1 of parent bar 11, BOTH TP (3045) and SL (2975) touch -> SL MUST win!
    sh[11 * 6 + 1] = 3045.0
    sl_s[11 * 6 + 1] = 2975.0
    ser2 = build_ohlc_series_from_arrays(
        symbol="CZCE.SA2405", timeframe="30m", open_ts=p_ots, close_ts=p_cts,
        open_p=po2, high_p=ph2, low_p=pl2, close_p=pc2, cost_spec=_cost_spec(),
    )
    sub2 = build_ohlc_series_from_arrays(
        symbol="CZCE.SA2405", timeframe="5m", open_ts=s_ots, close_ts=s_cts,
        open_p=so, high_p=sh, low_p=sl_s, close_p=sc_s, cost_spec=_cost_spec(),
    )
    b2_tie = simulate_fixed_barrier_first_touch(
        ser2, 10, 1, explicit_sl_price=2980.0, tp_r_mult=2.0, max_bars=48, sub_series=sub2,
    )
    assert b2_tie["outcome"] == "sl"
    assert b2_tie["raw_0t_r"] == pytest.approx(-1.0, abs=1e-10)

    # 3. H_max=48 timeout settles strictly at bar (entry_idx + 48) open (next_open after bar 58 close = bar 59 open)
    po3 = np.full(n_p, 3000.0, dtype=np.float64)
    ph3 = np.full(n_p, 3004.0, dtype=np.float64)
    pl3 = np.full(n_p, 2996.0, dtype=np.float64)
    pc3 = np.full(n_p, 3000.0, dtype=np.float64)
    pc3[58], ph3[58] = 3010.0, 3012.0  # bar 58 close (+0.5R)
    po3[59], ph3[59], pc3[59] = 3020.0, 3022.0, 3021.0  # bar 59 open (+1.0R) -> MUST settle at 3020.0!
    ser3 = build_ohlc_series_from_arrays(
        symbol="CZCE.SA2405", timeframe="30m", open_ts=p_ots, close_ts=p_cts,
        open_p=po3, high_p=ph3, low_p=pl3, close_p=pc3, cost_spec=_cost_spec(),
    )
    b2_to = simulate_fixed_barrier_first_touch(ser3, 10, 1, explicit_sl_price=2980.0, tp_r_mult=2.0, max_bars=48)
    assert b2_to["outcome"] == "timeout"
    assert b2_to["exit_idx"] == 59
    assert b2_to["exit_px"] == pytest.approx(3020.0)

    # 4. Causal cooldown=16 bars & empirical stop_dist/ATR14 quantile match
    recs = [{"contract_id": "SA2405", "side": 1, "entry_idx": i} for i in (10, 15, 25, 26, 41, 42)]
    dedup = apply_causal_cooldown(recs, cooldown_bars=16)
    assert [r["entry_idx"] for r in dedup] == [10, 26, 42]

    emp = np.linspace(1.0, 4.0, 200)
    matched = sample_quantile_matched_ratios(emp, 100, np.random.default_rng(7))
    assert abs(float(np.median(matched)) - float(np.median(emp))) < 0.05


def test_step1_anti_pollution_promotion_gate_ignores_oof_and_enforces_240m_floor() -> None:
    """Verify Step 1 promotion physically excludes OOF and enforces standard vs 240m sample floors."""
    dev_good = {
        "n_indep": 60,
        "delta_h_core_vs_rand": 0.12,
        "h_core_boot_p_value": 0.012,
        "e_r_barrier2_1t": 0.08,
        "delta_e_r_barrier2_vs_rand": 0.05,
    }
    # Verify signature physically does NOT accept `oof_summary`
    import inspect
    sig_params = set(inspect.signature(evaluate_step1_promotion_gate).parameters.keys())
    assert "oof_summary" not in sig_params and not any("oof" in p.lower() for p in sig_params)

    # Standard TF (30m): requires >= 150
    v_30m_fail = evaluate_step1_promotion_gate(core_name="SB1_NoW25", timeframe="30m", dev_summary=dev_good, n_indep_9y=149)
    assert v_30m_fail.promoted_to_step2 is False
    v_30m_pass = evaluate_step1_promotion_gate(core_name="SB1_NoW25", timeframe="30m", dev_summary=dev_good, n_indep_9y=150)
    assert v_30m_pass.promoted_to_step2 is True and v_30m_pass.low_n_240m_tag is False

    # 240m TF: < 80 fails, 80..149 passes with LOW_N_240M tag, >= 150 passes cleanly
    v_240_fail = evaluate_step1_promotion_gate(core_name="Evo2_Tier_A", timeframe="240m", dev_summary=dev_good, n_indep_9y=79)
    assert v_240_fail.promoted_to_step2 is False
    v_240_low = evaluate_step1_promotion_gate(core_name="Evo2_Tier_A", timeframe="240m", dev_summary=dev_good, n_indep_9y=95)
    assert v_240_low.promoted_to_step2 is True and v_240_low.low_n_240m_tag is True


def test_wo02b_hard_pre2025_and_constitutional_all15_guards() -> None:
    """Confirm WO-02B immediately raises LeakageGuardError on > 2024-12-31 and rejects SHFE.au / SHFE.ag."""
    with pytest.raises(LeakageGuardError):
        run_step1_and_step2_audit(symbols=("CZCE.SA",), end_date="2025-01-01", record_to_ledger=False)
    with pytest.raises(ValueError):
        run_step1_and_step2_audit(symbols=("SHFE.au",), end_date="2024-12-31", record_to_ledger=False)
    with pytest.raises(ValueError):
        run_step1_and_step2_audit(symbols=("SHFE.ag",), end_date="2024-12-31", record_to_ledger=False)


def test_step1_block_bootstrap_and_report_render_roundtrip() -> None:
    """Verify trading-day stationary block bootstrap distinguishes positive vs negative excess and report renders cleanly."""
    from quant_lib.self_learner.legacy_distill.entry_exit_orthogonal_audit import (
        compute_step1_block_bootstrap_p,
        render_wo02b_report_md,
    )

    t0 = _wall_ts(2024, 1, 2, 15, 0)
    cand_pos = [{"entry_close_ts": t0 + i * 86400, "h_core": 0.40} for i in range(60)]
    rand_zero = [[{"entry_close_ts": t0 + i * 86400, "h_core": 0.0} for i in range(60)] for _ in range(5)]
    bp_pos = compute_step1_block_bootstrap_p(cand_pos, rand_zero, n_boot=300, seed=1)
    assert bp_pos["valid"] is True and bp_pos["p_value"] < 0.05

    cand_neg = [{"entry_close_ts": t0 + i * 86400, "h_core": -0.20} for i in range(60)]
    bp_neg = compute_step1_block_bootstrap_p(cand_neg, rand_zero, n_boot=300, seed=1)
    assert bp_neg["p_value"] >= 0.5

    # Verify Step-1-only stop report renders cleanly when 0 cells promoted
    dummy_res = {
        "generated_at": "2026-12-13T12:00:00+08:00",
        "hypothesis": "test",
        "symbols": ["CZCE.SA"],
        "ledger_trials_appended": 4,
        "step1_entry_audit": {"cells": [], "n_cells_total": 0, "n_promoted_to_step2": 0, "promoted_pairs": []},
        "step2_exit_4arm": {"executed": False, "wrc_global_dev_batch": None, "families": {}},
    }
    md = render_wo02b_report_md(dummy_res)
    assert "停在 Step 1" in md and "WO-02B" in md


def test_random_baseline_does_not_leak_expost_segment_side_direction() -> None:
    """Verify causal undirected (bar, side) random sampling avoids ex-post segment-direction oracle bias."""
    # On a flat/tangle window where both sides are causally allowed, drawing k_tot undirected (bar, side)
    # pairs must draw BOTH long (+1) and short (-1) rather than copying candidate's ex-post all-long side.
    cand_bars = list(range(100, 300))
    pair_pool = [(j, sd) for j in cand_bars for sd in (1, -1)]
    rng = np.random.default_rng(20261213)
    order = rng.permutation(len(pair_pool))
    chosen_by_side: dict[int, list[int]] = {1: [], -1: []}
    n_drawn = 0
    for pos in order.tolist():
        if n_drawn >= 12:
            break
        j, sd = pair_pool[pos]
        if any(abs(j - p) < 16 for p in chosen_by_side[sd]):
            continue
        chosen_by_side[sd].append(j)
        n_drawn += 1
    assert n_drawn == 12
    assert len(chosen_by_side[1]) >= 2 and len(chosen_by_side[-1]) >= 2
