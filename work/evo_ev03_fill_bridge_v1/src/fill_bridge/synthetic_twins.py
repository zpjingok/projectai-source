"""Deterministic pure-stdlib synthetic twin suite covering ALL 7 extreme & friction invariants
(a)-(g) PLUS open-position non-zero unrealized PnL, negative counterexamples, `ADV-01C-RT-01`,
`ADV-RT-EV02-04`, `ADV-EV30-01`, and `ADV-02B-RT-02`.

Pure Python 3.9.6 standard library ONLY.
"""
from __future__ import annotations

from decimal import Decimal
import os
from pathlib import Path
import tempfile
from typing import Any, Dict, List

from .accounting import run_synthetic_open_position_fixture, verify_ledger_conservation_exact
from .costs import FEE_BUFFER_MULT, assign_settlement_day_ids, get_canonical_d10_cost_contracts
from .engine import (
    compute_causal_atr14_pure,
    detect_limit_lock_dir_stdlib,
    evaluate_mode1_fixed_path_monotonicity,
    evaluate_mode2_closed_loop_decomposition,
    run_account_layer_replay,
    simulate_signal_path_on_segment,
)
from .guards_ext import (
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    SignalColumnGuardError,
    SymlinkPathError,
    resolve_causal_parent_240m_strict,
    validate_input_path_all_components,
    validate_market_columns_dual_lock,
    validate_signal_identity_projection,
)


def _make_synth_series(
    bars_ohlc: List[tuple],
    *,
    start_open_ts: int = 1680051600,  # 2023-03-29 09:00:00 Shanghai wall clock
    step_sec: int = 3600,
    tick: float = 1.0,
    custom_open_ts: List[int] = None,
    custom_limit_lock: List[int] = None,
) -> Dict[str, Any]:
    n = len(bars_ohlc)
    open_ts = list(custom_open_ts) if custom_open_ts is not None else [start_open_ts + i * step_sec for i in range(n)]
    close_ts = [t + step_sec for t in open_ts]
    opens = [float(b[0]) for b in bars_ohlc]
    highs = [float(b[1]) for b in bars_ohlc]
    lows = [float(b[2]) for b in bars_ohlc]
    closes = [float(b[3]) for b in bars_ohlc]
    atr14 = compute_causal_atr14_pure(highs, lows, closes)
    sdays = assign_settlement_day_ids(open_ts)
    ll = list(custom_limit_lock) if custom_limit_lock is not None else detect_limit_lock_dir_stdlib(open_ts, highs, lows, closes, tick)
    return {
        "open_ts": open_ts,
        "close_ts": close_ts,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "atr14": atr14,
        "settlement_day_ids": sdays,
        "limit_lock_dir": ll,
    }


def _warmup_bars(n: int = 20, base: float = 1000.0, rng: float = 10.0) -> List[tuple]:
    out = []
    for i in range(n):
        c = base + (1.0 if (i % 2 == 0) else -1.0)
        out.append((base, base + rng / 2.0, base - rng / 2.0, c))
    return out


def run_all_synthetic_twins() -> Dict[str, Any]:
    specs = get_canonical_d10_cost_contracts()
    results: Dict[str, Any] = {}

    # ------------------------------------------------------------------
    # Twin (a): Dual-mode 0t / 1t / 2t friction monotonicity (Mode 1 + Mode 2 path divergence)
    # ------------------------------------------------------------------
    # Craft 3 sequential trades where equity drop & per-lot risk increase across 0t->1t->2t
    # changes lot count / rejects a borderline trade in Mode 2!
    spec_lh = specs["DCE.lh"]  # mult=16, tick=5.0, tick_yuan=80, fee_intraday=49.536*1.2=59.4432
    # Warmup ATR14 ~ 40.0 -> stop_dist = 1.5*40 = 60.0 -> stop_loss_1lot = 60*16 = 960 CNY
    # With 5000 CNY budget (~1M equity * 0.5%): risk_per_lot(0t)=960+59.4432=1019.4432 -> 4 lots
    # Let's make stop_dist = 310 -> stop_loss_1lot = 4960 CNY!
    # At 0t: 4960 + 59.4432 = 5019.4432 (> 5000 -> 0 lots!)
    # Better: stop_dist = 300 -> 4800 CNY + 59.4432 = 4859.4432 (<= 5000 -> 1 lot at 0t!)
    # At 1t: 4800 + 80 + 59.4432 = 4939.4432 (<= 5000 -> 1 lot at 1t!)
    # At 2t: 4800 + 160 + 59.4432 = 5019.4432 (> 5000 -> 0 lots REJECTED at 2t -> PATH DIVERGENCE!)
    wb_lh = _warmup_bars(20, base=15000.0, rng=200.0)  # ATR14 = 200 -> 1.5*200 = 300!
    bars_a = list(wb_lh) + [
        (15000.0, 15100.0, 14900.0, 15000.0),  # idx 20: signal 1
        (15000.0, 15650.0, 14990.0, 15600.0),  # idx 21: entry 15000 -> TP +600 (+2R)
        (15600.0, 15700.0, 15500.0, 15600.0),  # idx 22: signal 2
        (15600.0, 15620.0, 15250.0, 15300.0),  # idx 23: entry 15600 -> SL -300 (-1R)
        (15300.0, 15400.0, 15200.0, 15300.0),  # idx 24
    ]
    ser_a = _make_synth_series(bars_a, tick=5.0)
    dom_end_a = ser_a["close_ts"][-1] + 3600
    sigs_a = [
        simulate_signal_path_on_segment(
            event_uid="SYN_A_1",
            symbol="DCE.lh",
            contract_id="DCE.lh2305",
            segment_key="DCE.lh2305|2023-01-01|2023-04-01",
            timeframe="60m",
            side=1,
            bar_idx=20,
            signal_open_ts=ser_a["open_ts"][20],
            signal_close_ts=ser_a["close_ts"][20],
            natural_wave_id="W1",
            series=ser_a,
            sub_5m=None,
            cost_spec=spec_lh,
            dom_end_excl_ts=dom_end_a,
        ),
        simulate_signal_path_on_segment(
            event_uid="SYN_A_2",
            symbol="DCE.lh",
            contract_id="DCE.lh2305",
            segment_key="DCE.lh2305|2023-01-01|2023-04-01",
            timeframe="60m",
            side=1,
            bar_idx=22,
            signal_open_ts=ser_a["open_ts"][22],
            signal_close_ts=ser_a["close_ts"][22],
            natural_wave_id="W2",
            series=ser_a,
            sub_5m=None,
            cost_spec=spec_lh,
            dom_end_excl_ts=dom_end_a,
        ),
    ]
    r0_a = run_account_layer_replay(sigs_a, specs, slippage_ticks=0)
    r1_a = run_account_layer_replay(sigs_a, specs, slippage_ticks=1)
    r2_a = run_account_layer_replay(sigs_a, specs, slippage_ticks=2)
    m1_a = evaluate_mode1_fixed_path_monotonicity(r1_a["ledger_rows"], {s["event_uid"]: s for s in sigs_a}, specs)
    m2_a = evaluate_mode2_closed_loop_decomposition(r0_a, r1_a, r2_a, m1_a)
    results["invariant_a_dual_mode_monotonicity"] = {
        "mode1_passed": m1_a["passed"],
        "mode2_passed": m2_a["passed"],
        "mode2_path_divergence_observed": m2_a["path_divergence_observed"],
        "mode2_n_trades_0t_1t_2t": [len(r0_a["ledger_rows"]), len(r1_a["ledger_rows"]), len(r2_a["ledger_rows"])],
        "mode2_rej_lt1_2t": r2_a["reason_counts"]["REJ_SIZE_LT_1_LOT"],
        "passed": bool(m1_a["passed"] and m2_a["passed"] and m2_a["path_divergence_observed"] and len(r2_a["ledger_rows"]) < len(r1_a["ledger_rows"])),
    }

    # ------------------------------------------------------------------
    # Twin (b): Close-Today (平今) vs Close-Overnight (平昨) + 1.2x buffer + ADV-02B-RT-02 DCE.lh sizing
    # ------------------------------------------------------------------
    # Night 21:00 -> next day 10:00 = SAME settlement day (CLOSE_TODAY); next night 21:00 = NEXT settlement day (CLOSE_OVERNIGHT)!
    day0 = 1680048000  # 2023-03-29 00:00:00 wall clock
    # Construct 20 warmup bars on earlier days, then entry at day0+21:00, exit1 at day0+34:00 (next day 10:00 -> same settlement day!),
    # and another signal exiting at day0+45:00 (next day 21:00 -> next settlement day!).
    ts_b = [day0 - (25 - i) * 3600 for i in range(20)] + [
        day0 + 14 * 3600,  # 20: day0 14:00 (signal bar)
        day0 + 21 * 3600,  # 21: day0 21:00 night session (entry bar -> sday S)
        day0 + 34 * 3600,  # 22: day1 10:00 day session (SAME sday S -> CLOSE_TODAY!)
        day0 + 38 * 3600,  # 23: day1 14:00 day session (SAME sday S)
        day0 + 45 * 3600,  # 24: day1 21:00 next night session (NEW sday S+1 -> CLOSE_OVERNIGHT!)
        day0 + 46 * 3600,  # 25: trailing
    ]
    bars_b_ct = _warmup_bars(20, 500.0, 2.0) + [
        (500.0, 501.0, 499.0, 500.0),  # 20: sig
        (500.0, 501.0, 499.5, 500.5),  # 21: entry at 500 (ATR14=2 -> stop=3, tp=6 -> 506)
        (500.5, 507.0, 500.0, 506.0),  # 22: hits TP 506 in SAME settlement day!
        (506.0, 506.5, 505.5, 506.0),
        (506.0, 506.5, 505.5, 506.0),
        (506.0, 506.5, 505.5, 506.0),
    ]
    bars_b_ov = _warmup_bars(20, 500.0, 2.0) + [
        (500.0, 501.0, 499.0, 500.0),  # 20: sig
        (500.0, 501.0, 499.5, 500.5),  # 21: entry at 500
        (500.5, 501.5, 499.5, 501.0),  # 22: holds
        (501.0, 501.5, 499.5, 501.0),  # 23: holds through 15:00 settlement
        (501.0, 507.0, 500.5, 506.5),  # 24: hits TP 506 in NEXT settlement day!
        (506.5, 507.0, 506.0, 506.5),
    ]
    spec_sc = specs["INE.sc"]  # close-today free: 20*1.2=24 vs overnight 40*1.2=48
    ser_b_ct = _make_synth_series(bars_b_ct, tick=0.1, custom_open_ts=ts_b)
    ser_b_ov = _make_synth_series(bars_b_ov, tick=0.1, custom_open_ts=ts_b)
    sig_sc_ct = simulate_signal_path_on_segment(
        event_uid="SYN_B_SC_CT", symbol="INE.sc", contract_id="INE.sc2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ts_b[20], signal_close_ts=ts_b[20] + 3600, natural_wave_id="W",
        series=ser_b_ct, sub_5m=None, cost_spec=spec_sc, dom_end_excl_ts=ts_b[-1] + 7200,
    )
    sig_sc_ov = simulate_signal_path_on_segment(
        event_uid="SYN_B_SC_OV", symbol="INE.sc", contract_id="INE.sc2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ts_b[20], signal_close_ts=ts_b[20] + 3600, natural_wave_id="W",
        series=ser_b_ov, sub_5m=None, cost_spec=spec_sc, dom_end_excl_ts=ts_b[-1] + 7200,
    )
    sc_ct_fee = spec_sc.roundtrip_fee_cny(1, is_close_today=sig_sc_ct["is_close_today"], buffer_mult=FEE_BUFFER_MULT)
    sc_ov_fee = spec_sc.roundtrip_fee_cny(1, is_close_today=sig_sc_ov["is_close_today"], buffer_mult=FEE_BUFFER_MULT)
    lh_cons_fee = spec_lh.conservative_max_rt_fee_per_lot(FEE_BUFFER_MULT)
    lh_ct_fee = spec_lh.roundtrip_fee_cny(1, True, FEE_BUFFER_MULT)
    lh_ov_fee = spec_lh.roundtrip_fee_cny(1, False, FEE_BUFFER_MULT)
    results["invariant_b_close_today_vs_overnight_fees"] = {
        "ine_sc_night_to_morning_classified_close_today": bool(sig_sc_ct["is_close_today"]),
        "ine_sc_after_day_close_classified_overnight": bool(not sig_sc_ov["is_close_today"]),
        "ine_sc_close_today_1p2x_fee_cny": str(sc_ct_fee),
        "ine_sc_overnight_1p2x_fee_cny": str(sc_ov_fee),
        "dce_lh_intraday_1p2x_fee_cny": str(lh_ct_fee),
        "dce_lh_overnight_1p2x_fee_cny": str(lh_ov_fee),
        "dce_lh_adv02b_rt02_sizing_fee_cny": str(lh_cons_fee),
        "dce_lh_provisional_3rd_fee_tagged": bool(spec_lh.provisional_3rd_fee),
        "passed": bool(
            sig_sc_ct["is_close_today"]
            and (not sig_sc_ov["is_close_today"])
            and sc_ct_fee == Decimal("24.0")
            and sc_ov_fee == Decimal("48.0")
            and lh_cons_fee == lh_ct_fee
            and lh_ct_fee > lh_ov_fee
            and spec_lh.provisional_3rd_fee
        ),
    }

    # ------------------------------------------------------------------
    # Twin (c): Stop Gap Overshoot (actual gap open fill, NEVER idealized stop)
    # ------------------------------------------------------------------
    spec_oi = specs["CZCE.OI"]
    bars_c = _warmup_bars(20, 8000.0, 20.0) + [
        (8000.0, 8010.0, 7990.0, 8000.0),  # 20: signal (ATR14=20 -> stop=30, init_sl=7970)
        (8000.0, 8015.0, 7985.0, 7995.0),  # 21: entry at 8000, survives
        (7820.0, 7860.0, 7800.0, 7850.0),  # 22: GAP DOWN open 7820 << 7970 (150 ticks overshoot!)
        (7850.0, 7860.0, 7840.0, 7855.0),
    ]
    ser_c = _make_synth_series(bars_c, tick=1.0)
    sig_c = simulate_signal_path_on_segment(
        event_uid="SYN_C_GAP", symbol="CZCE.OI", contract_id="CZCE.OI2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ser_c["open_ts"][20], signal_close_ts=ser_c["close_ts"][20], natural_wave_id="W",
        series=ser_c, sub_5m=None, cost_spec=spec_oi, dom_end_excl_ts=ser_c["close_ts"][-1] + 3600,
    )
    results["invariant_c_stop_gap_overshoot"] = {
        "init_sl_px": sig_c["init_sl_px"],
        "actual_gap_fill_px": sig_c["exit_px_raw"],
        "exit_reason": sig_c["exit_reason"],
        "overshoot_ticks": sig_c["gap_overshoot_ticks"],
        "overshoot_extra_loss_1lot_cny": sig_c["gap_overshoot_cny_1lot"],
        "idealized_stop_rejected": Decimal(sig_c["exit_px_raw"]) < Decimal(sig_c["init_sl_px"]),
        "passed": bool(
            sig_c["exit_reason"] == "sl_gap_overshoot"
            and Decimal(sig_c["exit_px_raw"]) == Decimal("7820.0")
            and Decimal(sig_c["gap_overshoot_ticks"]) == Decimal("150")
            and Decimal(sig_c["gap_overshoot_cny_1lot"]) == Decimal("1500.0")
        ),
    }

    # ------------------------------------------------------------------
    # Twin (d): Same-bar dual-touch (1) resolved via 5m sub-bar, (2) ambiguous single 5m bar, (3) missing 5m (CZCE.OI701 twin)
    # ------------------------------------------------------------------
    bars_d = _warmup_bars(20, 8000.0, 20.0) + [
        (8000.0, 8010.0, 7990.0, 8000.0),  # 20: signal (stop=30, sl=7970, tp=8060)
        (8000.0, 8080.0, 7950.0, 8010.0),  # 21: entry bar touches BOTH 7970 and 8060!
        (8010.0, 8020.0, 8000.0, 8015.0),
    ]
    ser_d = _make_synth_series(bars_d, tick=1.0)
    b21_o = ser_d["open_ts"][21]
    sub5_tp_first = {
        "open_ts": [b21_o, b21_o + 300],
        "close_ts": [b21_o + 300, b21_o + 600],
        "open": [8000.0, 8055.0],
        "high": [8065.0, 8060.0],
        "low": [7995.0, 7950.0],
        "close": [8055.0, 7960.0],
    }
    sub5_ambig = {
        "open_ts": [b21_o],
        "close_ts": [b21_o + 300],
        "open": [8000.0],
        "high": [8080.0],
        "low": [7950.0],
        "close": [8010.0],
    }
    sig_d_res = simulate_signal_path_on_segment(
        event_uid="SYN_D_5M_TP", symbol="CZCE.OI", contract_id="CZCE.OI2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ser_d["open_ts"][20], signal_close_ts=ser_d["close_ts"][20], natural_wave_id="W",
        series=ser_d, sub_5m=sub5_tp_first, cost_spec=spec_oi, dom_end_excl_ts=ser_d["close_ts"][-1] + 3600,
    )
    sig_d_amb = simulate_signal_path_on_segment(
        event_uid="SYN_D_5M_AMBIG", symbol="CZCE.OI", contract_id="CZCE.OI2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ser_d["open_ts"][20], signal_close_ts=ser_d["close_ts"][20], natural_wave_id="W",
        series=ser_d, sub_5m=sub5_ambig, cost_spec=spec_oi, dom_end_excl_ts=ser_d["close_ts"][-1] + 3600,
    )
    sig_d_mis = simulate_signal_path_on_segment(
        event_uid="SYN_D_MISSING_5M", symbol="CZCE.OI", contract_id="CZCE.OI701", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ser_d["open_ts"][20], signal_close_ts=ser_d["close_ts"][20], natural_wave_id="W",
        series=ser_d, sub_5m=None, cost_spec=spec_oi, dom_end_excl_ts=ser_d["close_ts"][-1] + 3600,
    )
    results["invariant_d_same_bar_dual_touch_5m"] = {
        "resolved_5m_tp_first_px": sig_d_res["exit_px_raw"],
        "ambig_5m_conservative_px": sig_d_amb["exit_px_raw"],
        "ambig_5m_optimistic_px": sig_d_amb["opt_exit_px_raw"],
        "missing_5m_conservative_px": sig_d_mis["exit_px_raw"],
        "missing_5m_optimistic_px": sig_d_mis["opt_exit_px_raw"],
        "passed": bool(
            sig_d_res["dual_touch_resolution"] == "RESOLVED_5M_TP_FIRST"
            and Decimal(sig_d_res["exit_px_raw"]) == Decimal("8060.0")
            and sig_d_amb["dual_touch_resolution"] == "AMBIGUOUS_SINGLE_5M_BAR"
            and Decimal(sig_d_amb["exit_px_raw"]) == Decimal("7970.0")
            and Decimal(sig_d_amb["opt_exit_px_raw"]) == Decimal("8060.0")
            and sig_d_mis["dual_touch_resolution"] == "MISSING_5M_SUBBARS"
            and Decimal(sig_d_mis["exit_px_raw"]) == Decimal("7970.0")
            and Decimal(sig_d_mis["opt_exit_px_raw"]) == Decimal("8060.0")
        ),
    }

    # ------------------------------------------------------------------
    # Twin (e): Intraday protective stop / breakeven update bar k -> strictly k+1 onward (+ negative test)
    # ------------------------------------------------------------------
    # Case E1: Bar 21 touches +1R (8030) AND closes safely above init_sl (7970) -> BE (8001) arms for bar 22 onward; bar 22 hits 8001!
    # Case E2 (Negative retroactive-immunity test): Bar 21 touches +1R (8035) AND ALSO breaks init_sl (7965) -> MUST stop at 7970 on bar 21 (NEVER shielded at 8001!).
    bars_e1 = _warmup_bars(20, 8000.0, 20.0) + [
        (8000.0, 8010.0, 7990.0, 8000.0),  # 20: sig (stop=30, init_sl=7970, be_trig=8030, be_sl=8001)
        (8000.0, 8035.0, 7990.0, 8020.0),  # 21: hits +1R (8035), dips to 7990 (< 8001 BE, > 7970 init_sl!) -> MUST survive bar 21 & arm BE for bar 22!
        (8020.0, 8025.0, 7998.0, 8000.0),  # 22: now BE=8001 is active -> stops at 8001!
        (8000.0, 8010.0, 7990.0, 8005.0),
    ]
    bars_e2 = _warmup_bars(20, 8000.0, 20.0) + [
        (8000.0, 8010.0, 7990.0, 8000.0),  # 20: sig
        (8000.0, 8035.0, 7965.0, 8010.0),  # 21: hits BOTH +1R (8035) AND init_sl (7965) -> MUST stop at init_sl=7970 on bar 21!
        (8010.0, 8090.0, 8005.0, 8085.0),  # 22: would hit TP if bar 21 had fake retroactive immunity
    ]
    ser_e1 = _make_synth_series(bars_e1, tick=1.0)
    ser_e2 = _make_synth_series(bars_e2, tick=1.0)
    sig_e1 = simulate_signal_path_on_segment(
        event_uid="SYN_E1_NEXTBAR", symbol="CZCE.OI", contract_id="CZCE.OI2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ser_e1["open_ts"][20], signal_close_ts=ser_e1["close_ts"][20], natural_wave_id="W",
        series=ser_e1, sub_5m=None, cost_spec=spec_oi, dom_end_excl_ts=ser_e1["close_ts"][-1] + 3600,
    )
    sig_e2 = simulate_signal_path_on_segment(
        event_uid="SYN_E2_NO_RETRO", symbol="CZCE.OI", contract_id="CZCE.OI2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ser_e2["open_ts"][20], signal_close_ts=ser_e2["close_ts"][20], natural_wave_id="W",
        series=ser_e2, sub_5m=None, cost_spec=spec_oi, dom_end_excl_ts=ser_e2["close_ts"][-1] + 3600,
    )
    results["invariant_e_protective_stop_ordering"] = {
        "e1_be_armed_bar_k": sig_e1["be_armed_bar_idx"],
        "e1_be_effective_bar_k_plus_1": sig_e1["be_effective_bar_idx"],
        "e1_exit_bar": sig_e1["exit_idx"],
        "e1_exit_px": sig_e1["exit_px_raw"],
        "e1_exit_reason": sig_e1["exit_reason"],
        "e2_same_bar_stop_tested": sig_e2["be_same_bar_stop_tested"],
        "e2_exit_bar": sig_e2["exit_idx"],
        "e2_exit_px": sig_e2["exit_px_raw"],
        "e2_exit_reason": sig_e2["exit_reason"],
        "passed": bool(
            sig_e1["be_armed_bar_idx"] == 21
            and sig_e1["be_effective_bar_idx"] == 22
            and sig_e1["exit_idx"] == 22
            and Decimal(sig_e1["exit_px_raw"]) == Decimal("8001.0")
            and sig_e1["exit_reason"] == "sl_breakeven_protective"
            and sig_e2["be_same_bar_stop_tested"] is True
            and sig_e2["exit_idx"] == 21
            and Decimal(sig_e2["exit_px_raw"]) == Decimal("7970.0")
            and sig_e2["exit_reason"] == "sl_initial"
        ),
    }

    # ------------------------------------------------------------------
    # Twin (f): 1-lot integer boundary (reject < 1 lot, never round up, exact floor for indivisible lots)
    # ------------------------------------------------------------------
    # INE.sc mult=1000, tick=0.1. ATR14=6.0 -> stop=9.0 -> stop_loss_1lot = 9000 CNY >> 5000 CNY budget -> 0.54 lots -> REJ_SIZE_LT_1_LOT!
    bars_f_lt1 = _warmup_bars(20, 500.0, 6.0) + [
        (500.0, 503.0, 497.0, 500.0),  # 20: sig
        (500.0, 515.0, 499.0, 510.0),  # 21
        (510.0, 512.0, 508.0, 511.0),
    ]
    # INE.sc ATR14=2.0 -> stop=3.0 -> risk_per_lot(1t) = 3000 + 100 + 48 = 3148 -> floor(5000/3148) = 1 lot (exact indivisible 1 lot!)
    bars_f_eq1 = _warmup_bars(20, 500.0, 2.0) + [
        (500.0, 501.0, 499.0, 500.0),  # 20: sig
        (500.0, 507.0, 499.5, 506.0),  # 21
        (506.0, 507.0, 505.0, 506.5),
    ]
    ser_f0 = _make_synth_series(bars_f_lt1, tick=0.1)
    ser_f1 = _make_synth_series(bars_f_eq1, tick=0.1)
    sig_f0 = simulate_signal_path_on_segment(
        event_uid="SYN_F_LT1", symbol="INE.sc", contract_id="INE.sc2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ser_f0["open_ts"][20], signal_close_ts=ser_f0["close_ts"][20], natural_wave_id="W",
        series=ser_f0, sub_5m=None, cost_spec=spec_sc, dom_end_excl_ts=ser_f0["close_ts"][-1] + 3600,
    )
    sig_f1 = simulate_signal_path_on_segment(
        event_uid="SYN_F_EQ1", symbol="INE.sc", contract_id="INE.sc2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ser_f1["open_ts"][20], signal_close_ts=ser_f1["close_ts"][20], natural_wave_id="W",
        series=ser_f1, sub_5m=None, cost_spec=spec_sc, dom_end_excl_ts=ser_f1["close_ts"][-1] + 3600,
    )
    rep_f0 = run_account_layer_replay([sig_f0], specs, slippage_ticks=1)
    rep_f1 = run_account_layer_replay([sig_f1], specs, slippage_ticks=1)
    results["invariant_f_one_lot_integer_boundary"] = {
        "lt1_rejected_count": rep_f0["reason_counts"]["REJ_SIZE_LT_1_LOT"],
        "lt1_accepted_count": rep_f0["account_accepted"],
        "eq1_accepted_lots": rep_f1["ledger_rows"][0]["lots"] if rep_f1["ledger_rows"] else 0,
        "passed": bool(
            rep_f0["reason_counts"]["REJ_SIZE_LT_1_LOT"] == 1
            and rep_f0["account_accepted"] == 0
            and rep_f1["account_accepted"] == 1
            and rep_f1["ledger_rows"][0]["lots"] == 1
        ),
    }

    # ------------------------------------------------------------------
    # Twin (g): Late fill / Limit-lock / Tail-bar boundary & Forced Rollover Settlement on OLD contract
    # ------------------------------------------------------------------
    bars_g = _warmup_bars(20, 8000.0, 20.0) + [
        (8000.0, 8010.0, 7990.0, 8000.0),  # 20: sig_roll -> enters bar 21, forced settle on bar 22 (OLD contract close 8012, NOT new contract 8300!)
        (8000.0, 8015.0, 7995.0, 8008.0),  # 21: entry for sig_roll; also sig_tail (next bar 22 is last_dom_idx -> tail boundary reject!)
        (8008.0, 8015.0, 8002.0, 8012.0),  # 22: last_dom_idx (OLD contract close 8012)
        (8300.0, 8320.0, 8290.0, 8310.0),  # 23: post-rollover bar (outside dom_end_excl -> MUST NOT be used!)
    ]
    ser_g = _make_synth_series(bars_g, tick=1.0)
    dom_end_g = ser_g["open_ts"][23]  # strictly excludes bar 23!
    sig_g_roll = simulate_signal_path_on_segment(
        event_uid="SYN_G_ROLL", symbol="CZCE.OI", contract_id="CZCE.OI2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ser_g["open_ts"][20], signal_close_ts=ser_g["close_ts"][20], natural_wave_id="W",
        series=ser_g, sub_5m=None, cost_spec=spec_oi, dom_end_excl_ts=dom_end_g,
    )
    sig_g_tail = simulate_signal_path_on_segment(
        event_uid="SYN_G_TAIL", symbol="CZCE.OI", contract_id="CZCE.OI2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=21, signal_open_ts=ser_g["open_ts"][21], signal_close_ts=ser_g["close_ts"][21], natural_wave_id="W",
        series=ser_g, sub_5m=None, cost_spec=spec_oi, dom_end_excl_ts=dom_end_g,
    )
    ll_vec = [0] * len(bars_g)
    ll_vec[21] = 1  # limit-up lock on bar 21 blocks long entry!
    ser_g_ll = _make_synth_series(bars_g, tick=1.0, custom_limit_lock=ll_vec)
    sig_g_ll = simulate_signal_path_on_segment(
        event_uid="SYN_G_LL", symbol="CZCE.OI", contract_id="CZCE.OI2305", segment_key="S", timeframe="60m",
        side=1, bar_idx=20, signal_open_ts=ser_g_ll["open_ts"][20], signal_close_ts=ser_g_ll["close_ts"][20], natural_wave_id="W",
        series=ser_g_ll, sub_5m=None, cost_spec=spec_oi, dom_end_excl_ts=dom_end_g,
    )
    results["invariant_g_rollover_tail_and_limit_lock"] = {
        "forced_rollover_exit_reason": sig_g_roll["exit_reason"],
        "forced_rollover_old_contract_px": sig_g_roll["exit_px_raw"],
        "rollover_basis_gap_stripped_zero_stitching": Decimal(sig_g_roll["exit_px_raw"]) == Decimal("8012.0"),
        "tail_bar_reject_reason": sig_g_tail["signal_reject_reason"],
        "limit_lock_reject_reason": sig_g_ll["signal_reject_reason"],
        "passed": bool(
            sig_g_roll["exit_reason"] == "forced_rollover_old_contract"
            and Decimal(sig_g_roll["exit_px_raw"]) == Decimal("8012.0")
            and sig_g_tail["signal_reject_reason"] == "REJ_SESSION_TAIL_ROLLOVER_BOUNDARY"
            and sig_g_ll["signal_reject_reason"] == "REJ_ENTRY_LIMIT_LOCK"
        ),
    }

    # ------------------------------------------------------------------
    # Additional Governance Twins: Open-Pos Non-Zero Unrealized PnL, ADV-01C-RT-01, ADV-RT-EV02-04, ADV-EV30-01, Dual-Lock
    # ------------------------------------------------------------------
    open_pos_fix = run_synthetic_open_position_fixture()
    results["open_position_nonzero_unrealized_pnl_conservation"] = {
        "end_unrealized_pnl_cny": open_pos_fix["end_unrealized_pnl_cny"],
        "cumulative_residual_decimal_cny": open_pos_fix["cumulative_conservation_residual_decimal_cny"],
        "non_zero_verified": open_pos_fix["non_zero_end_unrealized_pnl_verified"],
        "passed": open_pos_fix["passed"],
    }

    # ADV-01C-RT-01: late-published parent 240m bar intercepted
    p_idx_late, late_hit = resolve_causal_parent_240m_strict(
        micro_close_ts=10000,
        macro_close_ts_list=[9000, 10000],
        macro_available_ts_list=[9000, 10060],
    )
    p_idx_ok, late_hit_after = resolve_causal_parent_240m_strict(
        micro_close_ts=10060,
        macro_close_ts_list=[9000, 10000],
        macro_available_ts_list=[9000, 10060],
    )
    results["adv_01c_rt_01_late_parent_240m"] = {
        "before_available_parent_idx": p_idx_late,
        "late_intercepted": late_hit,
        "at_available_parent_idx": p_idx_ok,
        "passed": bool(p_idx_late == 0 and late_hit is True and p_idx_ok == 1 and late_hit_after is False),
    }

    # ADV-RT-EV02-04: intermediate parent-directory symlink rejected
    sym_interm_blocked = False
    td_path = Path(tempfile.mkdtemp(prefix="ev03_sym_test_"))
    root_t = td_path / "repo"
    real_d = root_t / "real_dir"
    real_f = real_d / "ok.parquet"
    link_d = root_t / "link_dir"
    try:
        real_d.mkdir(parents=True)
        with real_f.open("w", encoding="utf-8") as fh_tmp:
            fh_tmp.write("x")
        os.symlink(str(real_d), str(link_d))
        try:
            validate_input_path_all_components("link_dir/ok.parquet", ["real_dir/ok.parquet", "link_dir/ok.parquet"], root_t)
        except SymlinkPathError:
            sym_interm_blocked = True
    finally:
        for fp_c in (link_d, real_f):
            if fp_c.is_symlink() or fp_c.exists():
                fp_c.unlink()
        for dp_c in (real_d, root_t, td_path):
            if dp_c.is_dir():
                dp_c.rmdir()
    results["adv_rt_ev02_04_intermediate_dir_symlink_blocked"] = {
        "intermediate_symlink_rejected": sym_interm_blocked,
        "passed": sym_interm_blocked,
    }

    # ADV-EV30-01: per-symbol independent held_symbols release (Symbol A exits early while Symbol B stays open -> A accepts 2nd trade!)
    bars_a_short = _warmup_bars(20, 8000.0, 20.0) + [
        (8000.0, 8010.0, 7990.0, 8000.0),  # 20: A sig 1
        (8000.0, 8070.0, 7995.0, 8065.0),  # 21: A hits TP immediately
        (8065.0, 8075.0, 8055.0, 8065.0),  # 22: A sig 2 (while B is still open!)
        (8065.0, 8135.0, 8060.0, 8130.0),  # 23: A hits TP again
        (8130.0, 8140.0, 8120.0, 8130.0),
    ]
    bars_b_long = _warmup_bars(20, 7000.0, 20.0) + [
        (7000.0, 7010.0, 6990.0, 7000.0),  # 20: B sig 1
        (7000.0, 7010.0, 6990.0, 7002.0),  # 21: B holds
        (7002.0, 7010.0, 6992.0, 7004.0),  # 22: B STILL holds when A sig 2 arrives!
        (7004.0, 7010.0, 6994.0, 7006.0),  # 23: B holds
        (7006.0, 7080.0, 7000.0, 7075.0),  # 24: B exits at bar 24
        (7075.0, 7080.0, 7070.0, 7075.0),
    ]
    sa = _make_synth_series(bars_a_short, tick=1.0)
    sb = _make_synth_series(bars_b_long, tick=2.0)
    ev30_sigs = [
        simulate_signal_path_on_segment(
            event_uid="EV30_A1", symbol="CZCE.OI", contract_id="CZCE.OI2305", segment_key="S", timeframe="60m",
            side=1, bar_idx=20, signal_open_ts=sa["open_ts"][20], signal_close_ts=sa["close_ts"][20], natural_wave_id="W1",
            series=sa, sub_5m=None, cost_spec=specs["CZCE.OI"], dom_end_excl_ts=sa["close_ts"][-1] + 3600,
        ),
        simulate_signal_path_on_segment(
            event_uid="EV30_B1", symbol="DCE.p", contract_id="DCE.p2305", segment_key="S", timeframe="60m",
            side=1, bar_idx=20, signal_open_ts=sb["open_ts"][20], signal_close_ts=sb["close_ts"][20], natural_wave_id="W2",
            series=sb, sub_5m=None, cost_spec=specs["DCE.p"], dom_end_excl_ts=sb["close_ts"][-1] + 3600,
        ),
        simulate_signal_path_on_segment(
            event_uid="EV30_A2", symbol="CZCE.OI", contract_id="CZCE.OI2305", segment_key="S", timeframe="60m",
            side=1, bar_idx=22, signal_open_ts=sa["open_ts"][22], signal_close_ts=sa["close_ts"][22], natural_wave_id="W3",
            series=sa, sub_5m=None, cost_spec=specs["CZCE.OI"], dom_end_excl_ts=sa["close_ts"][-1] + 3600,
        ),
    ]
    ev30_rep = run_account_layer_replay(ev30_sigs, specs, slippage_ticks=1)
    results["adv_ev30_01_independent_held_symbols_release"] = {
        "accepted_count": ev30_rep["account_accepted"],
        "release_events": ev30_rep["held_symbols_release_events"],
        "passed": bool(
            ev30_rep["account_accepted"] == 3
            and ev30_rep["held_symbols_release_events"].get("CZCE.OI") == 2
            and ev30_rep["held_symbols_release_events"].get("DCE.p") == 1
        ),
    }

    # Dual-lock column smuggling rejection (ADV-CP1-GEM-01 + ADV-02A-RT-02)
    smuggle_blocked = 0
    for bad_c in ("label", "target", "outcome", "fp_strict_world_close", "ret_r", "volume", "open_oi"):
        try:
            validate_market_columns_dual_lock(["datetime", "open", "high", "low", "close"], schema_columns=["datetime", "open", "high", "low", "close", bad_c] if bad_c not in ("volume", "open_oi") else None)
            if bad_c in ("volume", "open_oi"):
                validate_market_columns_dual_lock(["datetime", "open", "high", "low", "close", bad_c])
        except SignalColumnGuardError:
            smuggle_blocked += 1
    sig_smuggle_blocked = 0
    for bad_sc in ("fp_strict_world_close", "e1_exit_ts", "fill_status", "label", "outcome"):
        try:
            validate_signal_identity_projection(["event_uid", bad_sc])
        except SignalColumnGuardError:
            sig_smuggle_blocked += 1
    results["adv_cp1_gem_01_dual_lock_column_smuggling"] = {
        "market_smuggle_blocked": smuggle_blocked,
        "signal_smuggle_blocked": sig_smuggle_blocked,
        "passed": bool(smuggle_blocked == 7 and sig_smuggle_blocked == 5),
    }

    all_passed = all(bool(v["passed"]) for v in results.values())
    return {
        "schema_version": "EV03_SYNTHETIC_TWINS_V1",
        "total_twins": len(results),
        "passed_twins": sum(1 for v in results.values() if v["passed"]),
        "all_passed": all_passed,
        "twins": results,
    }
