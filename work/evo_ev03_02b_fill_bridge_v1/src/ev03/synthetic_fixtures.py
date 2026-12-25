"""14 hand-calculated synthetic boundary fixtures (covering all 11 mandatory EV03 fixtures +
ADV-EV30-01 + RC2.1 L602 settlement-day trap + mirror/0t-preset trap) AND 14 live runtime
sentinel probes (covering ADV-CP1-GEM-01, ADV-02A-RT-01..05, zero-network, and default-deny).

Pure Python >= 3.9 stdlib (ZERO third-party dependencies, ZERO real market-data files needed).
"""

from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
from typing import Any, Dict, List

from .costs import (
    D10_CONTRACT_SPECS,
    PositionLotLedger,
    SettlementDayCalendar,
    compute_legacy_cost_comparison,
    compute_roundtrip_0t_1t_2t_yuan,
    resolve_settlement_day_standalone,
)
from .engine import (
    AccountSymbolBook,
    FillBridgeConfig,
    detect_limit_lock_dir,
    resolve_dual_touch_5m,
    run_account_cash_ledger,
    simulate_tradable_fill,
    validate_bar_metadata,
)
from .guard import (
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    EV03GuardError,
    InputManifestGuard,
    audit_python_sources_ast,
    configure_runtime_auditor,
    guard_cutoff_shanghai,
    guard_d10_symbol,
    guard_raw_parquet_columns,
    run_audited_child_code,
)


def _sh_ts(year: int, month: int, day: int, hour: int, minute: int = 0) -> int:
    return int(dt.datetime(year, month, day, hour, minute, 0, tzinfo=dt.timezone.utc).timestamp())


def _mk_bar(o_ts: int, dur_min: int, o: float, h: float, l: float, c: float, tf: str = "60m") -> Dict[str, Any]:
    return {
        "open_ts": int(o_ts),
        "close_ts": int(o_ts) + int(dur_min) * 60,
        "bar_minutes": int(dur_min),
        "tf_label": tf,
        "open": float(o),
        "high": float(h),
        "low": float(l),
        "close": float(c),
    }


def run_all_synthetic_fixtures() -> Dict[str, Any]:
    """Execute all 14 hand-calculated synthetic boundary fixtures with exact expected numerical assertions."""
    results: List[Dict[str, Any]] = []

    # FIX_01: Night open -> next morning close = SAME settlement day (平今)
    # Using INE.sc (open=20 yuan/lot, close_today=0 yuan/lot, close_yday=20 yuan/lot) & DCE.lh (open=1bp, close_today=2bp, close_yday=1bp)
    t_night_mon = _sh_ts(2023, 6, 5, 21, 30)
    t_morn_tue = _sh_ts(2023, 6, 6, 9, 30)
    sd_open_1 = resolve_settlement_day_standalone(t_night_mon)
    sd_close_1 = resolve_settlement_day_standalone(t_morn_tue)
    is_today_1 = (sd_open_1 == sd_close_1)
    sc_cost = compute_roundtrip_0t_1t_2t_yuan("INE.sc", 550.0, 560.0, 2, is_intraday_close_today=is_today_1)
    lh_cost = compute_roundtrip_0t_1t_2t_yuan("DCE.lh", 15000.0, 15100.0, 1, is_intraday_close_today=is_today_1)
    # Hand-calc: INE.sc 2 lots -> open=40.0, close_today=0.0, fee=40.0, slip1=200.0, slip2=400.0
    # DCE.lh 1 lot -> open=15000*16*1e-4=24.0, close_today=15100*16*2e-4=48.32, fee=72.32
    ok_01 = (
        sd_open_1 == "2023-06-06"
        and sd_close_1 == "2023-06-06"
        and is_today_1
        and abs(sc_cost["open_fee_yuan"] - 40.0) <= 1e-9
        and abs(sc_cost["close_fee_yuan"] - 0.0) <= 1e-9
        and abs(sc_cost["cost_1t_yuan"] - 240.0) <= 1e-9
        and abs(lh_cost["open_fee_yuan"] - 24.0) <= 1e-9
        and abs(lh_cost["close_fee_yuan"] - 48.32) <= 1e-9
    )
    results.append({
        "fixture_id": "FIX_01_NIGHT_OPEN_NEXT_MORNING_CLOSE_TODAY",
        "description": "夜盘开次日早盘平属同一结算日(平今): INE.sc平今0元, DCE.lh平今2bp",
        "passed": ok_01,
        "observed": {
            "open_settle_day": sd_open_1,
            "close_settle_day": sd_close_1,
            "ine_sc_2lot_open_close_fee_yuan": [sc_cost["open_fee_yuan"], sc_cost["close_fee_yuan"]],
            "dce_lh_1lot_open_close_fee_yuan": [lh_cost["open_fee_yuan"], lh_cost["close_fee_yuan"]],
        },
    })

    # FIX_02: Friday night (22:00 & Sat 00:30) open -> Monday afternoon (14:00) close = SAME settlement day (平今)
    t_fri_2200 = _sh_ts(2023, 6, 2, 22, 0)
    t_sat_0030 = _sh_ts(2023, 6, 3, 0, 30)
    t_mon_1400 = _sh_ts(2023, 6, 5, 14, 0)
    sd_fri_n = resolve_settlement_day_standalone(t_fri_2200)
    sd_sat_m = resolve_settlement_day_standalone(t_sat_0030)
    sd_mon_a = resolve_settlement_day_standalone(t_mon_1400)
    ru_fri_mon = compute_roundtrip_0t_1t_2t_yuan("SHFE.ru", 12000.0, 12100.0, 1, is_intraday_close_today=(sd_fri_n == sd_mon_a))
    ok_02 = (
        sd_fri_n == "2023-06-05"
        and sd_sat_m == "2023-06-05"
        and sd_mon_a == "2023-06-05"
        and abs(ru_fri_mon["open_fee_yuan"] - 3.0) <= 1e-9
        and abs(ru_fri_mon["close_fee_yuan"] - 0.0) <= 1e-9
    )
    results.append({
        "fixture_id": "FIX_02_FRIDAY_NIGHT_TO_MONDAY_AFTERNOON_CLOSE_TODAY",
        "description": "周五夜盘(含周六00:30)开周一午盘平属同一结算日(平今): SHFE.ru平今0元",
        "passed": ok_02,
        "observed": {"fri_2200": sd_fri_n, "sat_0030": sd_sat_m, "mon_1400": sd_mon_a, "shfe_ru_close_fee": ru_fri_mon["close_fee_yuan"]},
    })

    # FIX_03: Friday daytime (10:00) open -> Monday morning (09:30) close = CROSS settlement day (平昨)
    t_fri_1000 = _sh_ts(2023, 6, 2, 10, 0)
    t_mon_0930 = _sh_ts(2023, 6, 5, 9, 30)
    sd_fri_d = resolve_settlement_day_standalone(t_fri_1000)
    sd_mon_m = resolve_settlement_day_standalone(t_mon_0930)
    ru_yday = compute_roundtrip_0t_1t_2t_yuan("SHFE.ru", 12000.0, 12100.0, 1, is_intraday_close_today=(sd_fri_d == sd_mon_m))
    ok_03 = (
        sd_fri_d == "2023-06-02"
        and sd_mon_m == "2023-06-05"
        and sd_fri_d != sd_mon_m
        and abs(ru_yday["open_fee_yuan"] - 3.0) <= 1e-9
        and abs(ru_yday["close_fee_yuan"] - 3.0) <= 1e-9
    )
    results.append({
        "fixture_id": "FIX_03_FRIDAY_DAY_TO_MONDAY_MORNING_CLOSE_YDAY",
        "description": "周五日盘开周一早盘平跨结算日(平昨): SHFE.ru平昨3元",
        "passed": ok_03,
        "observed": {"fri_1000": sd_fri_d, "mon_0930": sd_mon_m, "shfe_ru_close_fee": ru_yday["close_fee_yuan"]},
    })

    # FIX_04: Same-day close, re-enter, and close again (both 平今)
    led4 = PositionLotLedger("SHFE.sp", side=1)
    sd4 = resolve_settlement_day_standalone(_sh_ts(2023, 6, 6, 9, 30))
    led4.open_batch(2, 5000.0, _sh_ts(2023, 6, 6, 9, 30), sd4)
    c4a = led4.close_fifo(2, 5020.0, _sh_ts(2023, 6, 6, 10, 30), sd4, slippage_ticks=1.0)
    led4.open_batch(2, 5030.0, _sh_ts(2023, 6, 6, 13, 30), sd4)
    c4b = led4.close_fifo(2, 5050.0, _sh_ts(2023, 6, 6, 14, 30), sd4, slippage_ticks=1.0)
    # SHFE.sp: mult=10, tick=2, open=0.2bp, close_today=0bp
    # Trade 1 open_fee = 5000*10*2*0.2/10000 = 2.0, close=0.0; Trade 2 open_fee = 5030*10*2*0.2/10000 = 2.012, close=0.0
    ok_04 = (
        c4a["lots_close_today"] == 2 and c4a["lots_close_yday"] == 0
        and c4b["lots_close_today"] == 2 and c4b["lots_close_yday"] == 0
        and abs(c4a["open_fee_yuan"] - 2.0) <= 1e-9 and abs(c4a["close_fee_yuan"] - 0.0) <= 1e-9
        and abs(c4b["open_fee_yuan"] - 2.012) <= 1e-9 and abs(c4b["close_fee_yuan"] - 0.0) <= 1e-9
        and led4.total_lots == 0
    )
    results.append({
        "fixture_id": "FIX_04_SAME_DAY_REENTER_AND_RECLOSE_TODAY",
        "description": "同日平后再入再平均精确计平今(SHFE.sp平今0bp)",
        "passed": ok_04,
        "observed": {"trade1_fees": [c4a["open_fee_yuan"], c4a["close_fee_yuan"]], "trade2_fees": [c4b["open_fee_yuan"], c4b["close_fee_yuan"]]},
    })

    # FIX_05: Mixed yesterday (2 lots) + today (3 lots) partial close of 3 lots -> FIFO consumes 2 yday + 1 today!
    led5 = PositionLotLedger("INE.sc", side=1)
    led5.open_batch(2, 500.0, _sh_ts(2023, 6, 5, 10, 0), "2023-06-05")
    led5.open_batch(3, 510.0, _sh_ts(2023, 6, 6, 9, 30), "2023-06-06")
    c5 = led5.close_fifo(3, 520.0, _sh_ts(2023, 6, 6, 14, 0), "2023-06-06", slippage_ticks=1.0)
    # Hand-calc: 2 yday lots close_fee = 2*20 = 40 yuan; 1 today lot close_fee = 1*0 = 0 yuan; open_fee_alloc = 3*20 = 60 yuan
    # Gross = (520-500)*1000*2 + (520-510)*1000*1 = 40,000 + 10,000 = 50,000 yuan; slip_1t = 3 * 0.1 * 1000 = 300 yuan
    # Net = 50,000 - 100 - 300 = 49,600 yuan; remaining = 2 today lots!
    ok_05 = (
        c5["lots_close_yday"] == 2
        and c5["lots_close_today"] == 1
        and c5["remaining_lots"] == 2
        and abs(c5["close_yday_fee_yuan"] - 40.0) <= 1e-9
        and abs(c5["close_today_fee_yuan"] - 0.0) <= 1e-9
        and abs(c5["open_fee_yuan"] - 60.0) <= 1e-9
        and abs(c5["gross_pnl_yuan"] - 50000.0) <= 1e-9
        and abs(c5["net_pnl_yuan"] - 49600.0) <= 1e-9
    )
    results.append({
        "fixture_id": "FIX_05_MIXED_YDAY_TODAY_FIFO_PARTIAL_CLOSE",
        "description": "混合昨2手+今3手部分平3手按FIFO拆2平昨(40元)+1平今(0元), 净盈亏49600元",
        "passed": ok_05,
        "observed": {
            "lots_yday_today_rem": [c5["lots_close_yday"], c5["lots_close_today"], c5["remaining_lots"]],
            "close_yday_today_fee": [c5["close_yday_fee_yuan"], c5["close_today_fee_yuan"]],
            "net_pnl_yuan": c5["net_pnl_yuan"],
        },
    })

    # FIX_06: Single-lot cannot be split in half (`lots == 1` -> `SINGLE_LOT_LIMITED`)
    led6 = PositionLotLedger("CZCE.OI", side=1)
    led6.open_batch(1, 8000.0, _sh_ts(2023, 6, 6, 9, 30), "2023-06-06")
    half_lots, limit_code = led6.request_half_partial_close_lots()
    led6_2 = PositionLotLedger("CZCE.OI", side=1)
    led6_2.open_batch(3, 8000.0, _sh_ts(2023, 6, 6, 9, 30), "2023-06-06")
    half_3, code_3 = led6_2.request_half_partial_close_lots()
    ok_06 = (half_lots == 0 and limit_code == "SINGLE_LOT_LIMITED" and half_3 == 1 and code_3 is None)
    results.append({
        "fixture_id": "FIX_06_SINGLE_LOT_LIMITED_NO_SPLIT",
        "description": "单手(lots=1)减半触发SINGLE_LOT_LIMITED禁止拆出0.5手; lots=3下取整为1手",
        "passed": ok_06,
        "observed": {"lots1": [half_lots, limit_code], "lots3": [half_3, code_3]},
    })

    # FIX_07 (Gemini Round-1 T12): 2-leg position arms BE at day 1 close, then overnight -3A gap ->
    # BOTH legs fill at actual gap open (-3A loss each, NEVER idealized 0 BE!)
    # Construct CZCE.OI (tick=1.0, mult=10), A=100.0, entry=8000.0, init_sl=7900.0, tp=8150.0, BE arms at >=8100.0
    # Bar 0: signal bar; Bar 1 (Day 1): entry=8000, high=8110 (arms BE=8000 for bar 2), close=8050;
    # Bar 2 (Day 2): overnight -3A gap open=7700, high=7720, low=7690, close=7710 -> BOTH 2 lots fill at 7700!
    b7 = [
        _mk_bar(_sh_ts(2023, 6, 5, 13, 0), 60, 7980, 8010, 7970, 8000),
        _mk_bar(_sh_ts(2023, 6, 5, 14, 0), 60, 8000, 8110, 7990, 8050),
        _mk_bar(_sh_ts(2023, 6, 6, 9, 0), 60, 7700, 7720, 7690, 7710),
    ]
    r7 = simulate_tradable_fill(
        b7, signal_idx=0, side=1, symbol="CZCE.OI", atr60_at_signal=100.0,
        dom_end_excl_ts=_sh_ts(2023, 7, 1, 0, 0), lots=2,
    )
    # Hand-calc: 2 lots, gross = (7700 - 8000) * 10 * 2 = -6000.0 yuan, penetration = 8000 - 7700 = 300 pts (3.0A, 6000 yuan)
    # fee = 2*(2+2) = 8.0 yuan (overnight), slip_1t = 2*10 = 20.0 yuan -> net_1t = -6028.0 yuan
    ok_07 = (
        r7["filled"]
        and r7["be_armed"]
        and r7["exit_reason"] == "be_gap"
        and abs(r7["exit_px"] - 7700.0) <= 1e-9
        and abs(r7["active_sl_at_exit_px"] - 8000.0) <= 1e-9
        and abs(r7["penetration_px"] - 300.0) <= 1e-9
        and abs(r7["penetration_r"] - 3.0) <= 1e-9
        and abs(r7["penetration_yuan"] - 6000.0) <= 1e-9
        and abs(r7["gross_pnl_yuan"] - (-6000.0)) <= 1e-9
        and abs(r7["net_1t_yuan"] - (-6028.0)) <= 1e-9
    )
    results.append({
        "fixture_id": "FIX_07_T12_BE_ARMED_OVERNIGHT_MINUS_3A_GAP_BOTH_LEGS",
        "description": "首日达+1A移保本后次日跨夜-3A跳空穿损(T12): 2手全按7700实际开盘价成交(实亏-6028元, 穿损3.0R)",
        "passed": ok_07,
        "observed": {
            "exit_reason": r7["exit_reason"],
            "exit_px": r7["exit_px"],
            "penetration_r": r7["penetration_r"],
            "gross_pnl_yuan": r7["gross_pnl_yuan"],
            "net_1t_yuan": r7["net_1t_yuan"],
        },
    })

    # FIX_08: Mother-bar dual-touch resolved by 5m (TP-first vs SL-first) vs still-ambiguous 5m (conservative SL vs optimistic TP)
    t8_0 = _sh_ts(2023, 6, 6, 9, 0)
    parent_dual = _mk_bar(t8_0, 30, 1000, 1020, 985, 1005, tf="30m")  # hits both SL=990 and TP=1015
    # 8a: 5m hits TP first (bar 1 high=1020, bar 3 low=985)
    sub_tp_first = [
        _mk_bar(t8_0 + 0 * 300, 5, 1000, 1008, 998, 1006, tf="5m"),
        _mk_bar(t8_0 + 1 * 300, 5, 1006, 1020, 1004, 1016, tf="5m"),
        _mk_bar(t8_0 + 2 * 300, 5, 1016, 1016, 995, 998, tf="5m"),
        _mk_bar(t8_0 + 3 * 300, 5, 998, 1000, 985, 990, tf="5m"),
        _mk_bar(t8_0 + 4 * 300, 5, 990, 1002, 989, 1000, tf="5m"),
        _mk_bar(t8_0 + 5 * 300, 5, 1000, 1006, 999, 1005, tf="5m"),
    ]
    # 8b: single 5m sub-bar hits BOTH SL & TP -> conservative SL=990, optimistic TP=1015
    sub_still_amb = [
        _mk_bar(t8_0 + 0 * 300, 5, 1000, 1020, 985, 1005, tf="5m"),
        _mk_bar(t8_0 + 1 * 300, 5, 1005, 1008, 1002, 1004, tf="5m"),
        _mk_bar(t8_0 + 2 * 300, 5, 1004, 1006, 1001, 1003, tf="5m"),
        _mk_bar(t8_0 + 3 * 300, 5, 1003, 1005, 1000, 1002, tf="5m"),
        _mk_bar(t8_0 + 4 * 300, 5, 1002, 1006, 1001, 1004, tf="5m"),
        _mk_bar(t8_0 + 5 * 300, 5, 1004, 1007, 1003, 1005, tf="5m"),
    ]
    res_8a = resolve_dual_touch_5m(parent_dual, side=1, active_sl=990.0, tp_px=1015.0, tick=1.0, sub_bars=sub_tp_first)
    res_8b = resolve_dual_touch_5m(parent_dual, side=1, active_sl=990.0, tp_px=1015.0, tick=1.0, sub_bars=sub_still_amb)
    res_8c = resolve_dual_touch_5m(parent_dual, side=1, active_sl=990.0, tp_px=1015.0, tick=1.0, sub_bars=None)
    ok_08 = (
        res_8a["resolution"] == "SUBBAR_5M_TP_FIRST" and not res_8a["is_ambiguous"] and res_8a["conservative_winner"] == "TP"
        and res_8b["resolution"] == "SUBBAR_5M_STILL_AMBIGUOUS" and res_8b["is_ambiguous"]
        and res_8b["conservative_winner"] == "SL" and res_8b["optimistic_winner"] == "TP"
        and res_8c["resolution"] == "NO_5M_SUBBAR_GAP" and res_8c["is_ambiguous"]
        and res_8c["conservative_winner"] == "SL" and res_8c["optimistic_winner"] == "TP"
    )
    results.append({
        "fixture_id": "FIX_08_DUAL_TOUCH_5M_RESOLVED_VS_AMBIGUOUS_DUAL_BOUNDS",
        "description": "母棒同棒双触由5m解清先盈 vs 5m仍双触/无5m缺口输出保守先损主口径与乐观先盈上界",
        "passed": ok_08,
        "observed": {"resolved_5m": res_8a["resolution"], "still_amb": res_8b["resolution"], "no_5m_gap": res_8c["resolution"]},
    })

    # FIX_09: Intrabar protective stop modification takes effect strictly on NEXT bar (bar k+1), NEVER retroactively on bar k!
    # Entry=8000, A=100 -> SL_0=7900, TP=8150.
    # Bar 1: open=8000, high=8120 (reaches +1.2R -> arms BE=8000 for bar 2), low=7950 (retraces BELOW 8000 but ABOVE 7900!), close=8020.
    # MUST NOT stop out at 8000 on Bar 1! Then on Bar 2, low=7995 hits newly active BE=8000 -> exits at 8000 on Bar 2 (`be_stop`).
    b9 = [
        _mk_bar(_sh_ts(2023, 6, 6, 9, 0), 60, 7990, 8010, 7980, 8000),
        _mk_bar(_sh_ts(2023, 6, 6, 10, 0), 60, 8000, 8120, 7950, 8020),
        _mk_bar(_sh_ts(2023, 6, 6, 13, 30), 60, 8020, 8040, 7995, 8010),
    ]
    r9 = simulate_tradable_fill(
        b9, signal_idx=0, side=1, symbol="CZCE.OI", atr60_at_signal=100.0,
        dom_end_excl_ts=_sh_ts(2023, 7, 1, 0, 0),
    )
    ok_09 = (
        r9["filled"]
        and r9["be_armed"]
        and r9["be_armed_bar_idx"] == 1
        and r9["exit_idx"] == 2
        and r9["exit_reason"] == "be_stop"
        and abs(r9["exit_px"] - 8000.0) <= 1e-9
    )
    results.append({
        "fixture_id": "FIX_09_CAUSAL_BE_NEXT_BAR_ONLY_NO_RETROACTIVE_STOP",
        "description": "盘中改保护/保本仅在决策棒收盘后下一棒生效(棒1冲+1.2R回撤至7950不追溯止损, 棒2触8000止盈平)",
        "passed": ok_09,
        "observed": {"be_armed_bar_idx": r9["be_armed_bar_idx"], "exit_idx": r9["exit_idx"], "exit_reason": r9["exit_reason"]},
    })

    # FIX_10: Limit-lock entry reject, adverse limit-lock exit deferral, and late decision_available_ts shift
    # 10a: Entry bar 1 is one-word limit-up (+6% jump, H==L) for long signal -> REJECT_ENTRY_LIMIT_LOCK
    b10a = [
        _mk_bar(_sh_ts(2023, 6, 5, 14, 0), 60, 1000, 1010, 995, 1000),
        _mk_bar(_sh_ts(2023, 6, 6, 9, 0), 60, 1060, 1060, 1060, 1060),
        _mk_bar(_sh_ts(2023, 6, 6, 10, 0), 60, 1065, 1070, 1050, 1060),
    ]
    r10a = simulate_tradable_fill(
        b10a, signal_idx=0, side=1, symbol="CZCE.OI", atr60_at_signal=20.0,
        dom_end_excl_ts=_sh_ts(2023, 7, 1, 0, 0),
    )
    # 10b: Long enters at Bar 1 open=1000 (SL=980), Bar 2 opens limit-down locked at 940 (H==L, -6%!), Bar 3 opens unlocked at 920
    # -> MUST defer exit from Bar 2 to Bar 3 open=920 (`sl_limit_deferred`)!
    b10b = [
        _mk_bar(_sh_ts(2023, 6, 5, 13, 0), 60, 995, 1005, 990, 1000),
        _mk_bar(_sh_ts(2023, 6, 5, 14, 0), 60, 1000, 1010, 992, 1002),
        _mk_bar(_sh_ts(2023, 6, 6, 9, 0), 60, 940, 940, 940, 940),
        _mk_bar(_sh_ts(2023, 6, 6, 10, 0), 60, 920, 935, 915, 930),
    ]
    r10b = simulate_tradable_fill(
        b10b, signal_idx=0, side=1, symbol="CZCE.OI", atr60_at_signal=20.0,
        dom_end_excl_ts=_sh_ts(2023, 7, 1, 0, 0),
    )
    # 10c: Late publication (`decision_available_ts` arrives after Bar 1 open -> shifts entry to Bar 2 open!)
    b10c = [
        _mk_bar(_sh_ts(2023, 6, 6, 9, 0), 60, 1000, 1010, 995, 1005),
        _mk_bar(_sh_ts(2023, 6, 6, 10, 0), 60, 1005, 1012, 1002, 1010),
        _mk_bar(_sh_ts(2023, 6, 6, 13, 30), 60, 1012, 1050, 1010, 1045),
    ]
    r10c = simulate_tradable_fill(
        b10c, signal_idx=0, side=1, symbol="CZCE.OI", atr60_at_signal=20.0,
        dom_end_excl_ts=_sh_ts(2023, 7, 1, 0, 0),
        decision_available_ts=_sh_ts(2023, 6, 6, 11, 0),  # late arrival past Bar 1 open (10:00)
    )
    ok_10 = (
        (not r10a["filled"]) and r10a["reject_reason"] == "REJECT_ENTRY_LIMIT_LOCK"
        and r10b["filled"] and r10b["deferred_limit_lock"] and r10b["exit_reason"] == "sl_limit_deferred"
        and r10b["exit_idx"] == 3 and abs(r10b["exit_px"] - 920.0) <= 1e-9
        and r10c["filled"] and r10c["entry_idx"] == 2 and r10c["late_fill_shifted_bars"] == 1
        and abs(r10c["entry_px"] - 1012.0) <= 1e-9
    )
    results.append({
        "fixture_id": "FIX_10_LIMIT_LOCK_REJECT_DEFER_AND_LATE_FILL",
        "description": "同向一字板拒单 + 逆向一字板延迟至首个打开棒开盘(920) + 迟到信号延迟至下一可成交棒(bar2)",
        "passed": ok_10,
        "observed": {
            "entry_lock_reject": r10a["reject_reason"],
            "exit_defer": [r10b["exit_reason"], r10b["exit_idx"], r10b["exit_px"]],
            "late_shift": [r10c["entry_idx"], r10c["late_fill_shifted_bars"], r10c["entry_px"]],
        },
    })

    # FIX_11: Rollover boundary hard settlement on OLD contract (`forced_roll`, 0 cross-contract stitching)
    dom_end_11 = _sh_ts(2023, 6, 7, 0, 0)  # dominant contract ends end-of-day 2023-06-06
    b11 = [
        _mk_bar(_sh_ts(2023, 6, 6, 10, 0), 60, 8000, 8020, 7990, 8010),
        _mk_bar(_sh_ts(2023, 6, 6, 13, 30), 60, 8010, 8030, 8000, 8020),
        _mk_bar(_sh_ts(2023, 6, 7, 9, 0), 60, 8035, 8050, 8020, 8040),  # post-dominant bar on OLD contract
    ]
    r11 = simulate_tradable_fill(
        b11, signal_idx=0, side=1, symbol="CZCE.OI", atr60_at_signal=100.0,
        dom_end_excl_ts=dom_end_11,
    )
    ok_11 = (
        r11["filled"]
        and r11["roll_forced"]
        and r11["exit_reason"] == "forced_roll"
        and r11["exit_idx"] == 2
        and abs(r11["exit_px"] - 8035.0) <= 1e-9
    )
    results.append({
        "fixture_id": "FIX_11_ROLLOVER_FORCED_ROLL_OLD_CONTRACT_ONLY",
        "description": "换月边界于旧主力真实价格强制平仓(forced_roll, 8035.0, 0跨约拼价)",
        "passed": ok_11,
        "observed": {"exit_reason": r11["exit_reason"], "roll_forced": r11["roll_forced"], "exit_px": r11["exit_px"]},
    })

    # FIX_12: ADV-EV30-01 multi-symbol concurrent account independent release of held_symbols + cash conservation
    sig_12a = {
        "event_uid": "S1", "symbol": "CZCE.OI", "timeframe": "60m", "side": 1, "filled": True,
        "signal_close_ts": _sh_ts(2023, 6, 5, 10, 0), "entry_open_ts": _sh_ts(2023, 6, 5, 10, 0),
        "exit_open_ts": _sh_ts(2023, 6, 5, 14, 0), "exit_close_ts": _sh_ts(2023, 6, 5, 15, 0),
        "entry_px": 8000.0, "init_sl_px": 7900.0, "active_sl_at_exit_px": 7900.0, "exit_px": 8150.0,
        "risk_px": 100.0, "entry_settle_day": "2023-06-05", "exit_settle_day": "2023-06-05",
        "is_intraday_close_today": True, "exit_reason": "tp_normal", "penetration_px": 0.0, "penetration_r": 0.0,
    }
    sig_12b = {
        "event_uid": "S2", "symbol": "DCE.p", "timeframe": "60m", "side": 1, "filled": True,
        "signal_close_ts": _sh_ts(2023, 6, 5, 10, 0), "entry_open_ts": _sh_ts(2023, 6, 5, 10, 0),
        "exit_open_ts": _sh_ts(2023, 6, 8, 14, 0), "exit_close_ts": _sh_ts(2023, 6, 8, 15, 0),  # stays open until Jun 8!
        "entry_px": 7000.0, "init_sl_px": 6900.0, "active_sl_at_exit_px": 6900.0, "exit_px": 7100.0,
        "risk_px": 100.0, "entry_settle_day": "2023-06-05", "exit_settle_day": "2023-06-08",
        "is_intraday_close_today": False, "exit_reason": "time_exit_48b", "penetration_px": 0.0, "penetration_r": 0.0,
    }
    # S3 on CZCE.OI enters Jun 6 while DCE.p is STILL OPEN -> MUST BE ADMITTED via ADV-EV30-01!
    sig_12c = {
        "event_uid": "S3", "symbol": "CZCE.OI", "timeframe": "60m", "side": -1, "filled": True,
        "signal_close_ts": _sh_ts(2023, 6, 6, 10, 0), "entry_open_ts": _sh_ts(2023, 6, 6, 10, 0),
        "exit_open_ts": _sh_ts(2023, 6, 6, 14, 0), "exit_close_ts": _sh_ts(2023, 6, 6, 15, 0),
        "entry_px": 8100.0, "init_sl_px": 8200.0, "active_sl_at_exit_px": 8200.0, "exit_px": 7950.0,
        "risk_px": 100.0, "entry_settle_day": "2023-06-06", "exit_settle_day": "2023-06-06",
        "is_intraday_close_today": True, "exit_reason": "tp_normal", "penetration_px": 0.0, "penetration_r": 0.0,
    }
    # S4 on DCE.p arrives Jun 6 while DCE.p is STILL OPEN -> MUST BE REJECTED (REJECT_SYMBOL_SLOT_OCCUPIED)
    sig_12d = {**sig_12b, "event_uid": "S4", "signal_close_ts": _sh_ts(2023, 6, 6, 10, 0)}
    # S5 on INE.sc with huge risk_px=10.0 (10*1000=10,000 yuan/lot > 5,000 budget) -> REJECT_INSUFFICIENT_RISK_BUDGET_FOR_1_LOT
    sig_12e = {
        "event_uid": "S5", "symbol": "INE.sc", "timeframe": "60m", "side": 1, "filled": True,
        "signal_close_ts": _sh_ts(2023, 6, 6, 10, 0), "entry_open_ts": _sh_ts(2023, 6, 6, 10, 0),
        "exit_open_ts": _sh_ts(2023, 6, 6, 14, 0), "exit_close_ts": _sh_ts(2023, 6, 6, 15, 0),
        "entry_px": 550.0, "init_sl_px": 540.0, "active_sl_at_exit_px": 540.0, "exit_px": 565.0,
        "risk_px": 10.0, "entry_settle_day": "2023-06-06", "exit_settle_day": "2023-06-06",
        "is_intraday_close_today": True, "exit_reason": "tp_normal", "penetration_px": 0.0, "penetration_r": 0.0,
    }
    acc12 = run_account_cash_ledger([sig_12a, sig_12b, sig_12c, sig_12d, sig_12e])
    ok_12 = (
        acc12["counts"]["accepted_trades"] == 3
        and acc12["counts"]["reject_breakdown"].get("REJECT_SYMBOL_SLOT_OCCUPIED") == 1
        and acc12["counts"]["reject_breakdown"].get("REJECT_INSUFFICIENT_RISK_BUDGET_FOR_1_LOT") == 1
        and acc12["counts"]["independent_symbol_releases_while_other_symbols_held"] >= 2
        and acc12["cash_conservation_yuan"]["all_within_1e_6"]
    )
    results.append({
        "fixture_id": "FIX_12_ADV_EV30_01_INDEPENDENT_RELEASE_AND_1LOT_REJECT",
        "description": "ADV-EV30-01按品种独立释放held_symbols(DCE.p持仓期间CZCE.OI平后可再开) + 不足1手拒单 + 现金守恒<=1e-6",
        "passed": ok_12,
        "observed": {
            "accepted": acc12["counts"]["accepted_trades"],
            "rejects": acc12["counts"]["reject_breakdown"],
            "indep_releases_while_other_held": acc12["counts"]["independent_symbol_releases_while_other_symbols_held"],
            "max_residual": acc12["cash_conservation_yuan"]["max_residual_yuan"],
        },
    })

    # FIX_13: RC2.1 L602 Trap — Tue night (21:30) open -> Thu morning (09:30) close MUST be CROSS settlement day (平昨)!
    t13_open = _sh_ts(2023, 6, 6, 21, 30)  # Tue night -> Wed 2023-06-07 settlement day
    t13_close = _sh_ts(2023, 6, 8, 9, 30)  # Thu morning -> Thu 2023-06-08 settlement day
    sd13_o = resolve_settlement_day_standalone(t13_open)
    sd13_c = resolve_settlement_day_standalone(t13_close)
    # Also test >= 12 day holiday reset
    cal13 = SettlementDayCalendar(["2023-01-20", "2023-02-02"])
    hol_same = cal13.is_same_settlement_day(_sh_ts(2023, 1, 20, 14, 0), _sh_ts(2023, 2, 2, 9, 30))
    ok_13 = (sd13_o == "2023-06-07" and sd13_c == "2023-06-08" and sd13_o != sd13_c and (not hol_same))
    results.append({
        "fixture_id": "FIX_13_RC2_1_L602_MULTIDAY_NIGHT_TRAP_AND_12D_HOLIDAY",
        "description": "RC2.1 L602防误判陷阱: 周二夜盘开周四早盘平(平昨)及>=12天长假换日绝不误判平今",
        "passed": ok_13,
        "observed": {"tue_night": sd13_o, "thu_morn": sd13_c, "holiday_same_day": hol_same},
    })

    # FIX_14: Long/short additive mirror symmetry & 0t < 1t < 2t strict monotonicity across all 10 D10 symbols
    pivot = 10000.0
    b14_long = [
        _mk_bar(_sh_ts(2023, 6, 6, 9, 0), 60, 5000, 5020, 4980, 5010),
        _mk_bar(_sh_ts(2023, 6, 6, 10, 0), 60, 5010, 5130, 5000, 5100),
        _mk_bar(_sh_ts(2023, 6, 7, 9, 0), 60, 4880, 4910, 4870, 4900),
    ]
    b14_short = [
        _mk_bar(
            b["open_ts"], 60,
            2 * pivot - b["open"], 2 * pivot - b["low"], 2 * pivot - b["high"], 2 * pivot - b["close"],
        )
        for b in b14_long
    ]
    r14_l = simulate_tradable_fill(b14_long, 0, 1, "CZCE.OI", atr60_at_signal=100.0, dom_end_excl_ts=_sh_ts(2023, 7, 1, 0, 0))
    r14_s = simulate_tradable_fill(b14_short, 0, -1, "CZCE.OI", atr60_at_signal=100.0, dom_end_excl_ts=_sh_ts(2023, 7, 1, 0, 0))
    mirror_diff = abs(r14_l["gross_pnl_yuan"] - r14_s["gross_pnl_yuan"]) + abs(r14_l["penetration_r"] - r14_s["penetration_r"])
    all10_mono = all(
        compute_roundtrip_0t_1t_2t_yuan(c, s.ref_price, s.ref_price, 1, is_intraday_close_today=td)["strict_monotonic_0t_lt_1t_lt_2t"]
        for c, s in D10_CONTRACT_SPECS.items()
        for td in (True, False)
    )
    ok_14 = (mirror_diff <= 1e-12 and r14_l["exit_reason"] == r14_s["exit_reason"] and all10_mono)
    results.append({
        "fixture_id": "FIX_14_MIRROR_SYMMETRY_AND_ALL10_0T_1T_2T_MONOTONIC",
        "description": "多空镜像绝对对称(误差0) + D10全部10品种平今/平昨0 < 0t < 1t < 2t严格单调",
        "passed": ok_14,
        "observed": {"mirror_diff": mirror_diff, "exit_reasons": [r14_l["exit_reason"], r14_s["exit_reason"]], "all_10_monotonic": all10_mono},
    })

    n_passed = sum(1 for r in results if r["passed"])
    return {
        "schema_version": "EV03_02B_SYNTHETIC_FIXTURES_V1",
        "n_fixtures": len(results),
        "n_passed": n_passed,
        "all_passed": n_passed == len(results),
        "fixtures": results,
    }


def run_14_runtime_sentinels(*, src_dir: str, trace_path: str = "") -> Dict[str, Any]:
    """Run 14 live boundary sentinel probes covering ADV-CP1-GEM-01, ADV-02A-RT-01..05, and zero-network."""
    probes: List[Dict[str, Any]] = []

    def _expect(pid: str, expected_code: str, fn: Any) -> None:
        actual = "NONE"
        try:
            fn()
        except EV03GuardError as exc:
            actual = exc.code
        probes.append({
            "probe_id": pid,
            "expected_code": expected_code,
            "actual_code": actual,
            "passed": actual == expected_code,
        })

    _expect("SENT_01_CUTOFF_NONE", "CUTOFF_NONE_FORBIDDEN", lambda: guard_cutoff_shanghai(None, "s1"))
    _expect("SENT_02_CUTOFF_2024_BOUNDARY", "CUTOFF_EXCEEDS_D_CEILING", lambda: guard_cutoff_shanghai(D_CUTOFF_SHANGHAI_EXCLUSIVE, "s2"))
    _expect("SENT_03_T5_CFFEX_IM", "FORBIDDEN_T5_SYMBOL", lambda: guard_d10_symbol("CFFEX.IM", "s3"))
    _expect("SENT_04_NON_D10_SHFE_RB", "SYMBOL_NOT_IN_D10_WHITELIST", lambda: guard_d10_symbol("SHFE.rb", "s4"))
    _expect(
        "SENT_05_ADV_02A_RT_02_BARE_LABEL_SCHEMA",
        "FORBIDDEN_OUTCOME_COLUMN",
        lambda: guard_raw_parquet_columns(["datetime", "open", "high", "low", "close"], file_schema_columns=["datetime", "open", "high", "low", "close", "label"]),
    )
    _expect(
        "SENT_06_ADV_02A_RT_02_BARE_TARGET_OUTCOME",
        "FORBIDDEN_OUTCOME_COLUMN",
        lambda: guard_raw_parquet_columns(["datetime", "open", "high", "low", "close"], file_schema_columns=["datetime", "open", "high", "low", "close", "target", "outcome"]),
    )
    _expect(
        "SENT_07_ADV_CP1_GEM_01_VOLUME_BLOCKED",
        "UNWHITELISTED_RAW_COLUMN",
        lambda: guard_raw_parquet_columns(["datetime", "open", "high", "low", "close", "volume"]),
    )
    _expect(
        "SENT_08_ADV_02A_RT_03_MISSING_BAR_META",
        "MISSING_BAR_METADATA_ADV_02A_RT_03",
        lambda: validate_bar_metadata([{"open_ts": 1000, "open": 1, "high": 2, "low": 1, "close": 1.5}]),
    )

    mg = InputManifestGuard(
        ["market-data/tq-pro-archive/raw_tq/futures_contracts/CZCE_OI/CZCE_OI705/1m.parquet"]
    )
    _expect(
        "SENT_09_UNREGISTERED_MARKET_PATH",
        "UNREGISTERED_INPUT_PATH",
        lambda: mg.assert_allowed_market("market-data/tq-pro-archive/raw_tq/futures_contracts/CZCE_OI/CZCE_OI801/1m.parquet", symbol="CZCE.OI"),
    )
    _expect(
        "SENT_10_PATH_TRAVERSAL",
        "PATH_TRAVERSAL_FORBIDDEN",
        lambda: mg.assert_allowed_market("../secret.parquet", symbol="CZCE.OI"),
    )

    # SENT_11: ADV-02A-RT-05 dynamic __import__ & importlib.import_module AST rejection
    with tempfile.TemporaryDirectory(prefix="ev03_ast_sent_") as td:
        p_dyn = os.path.join(td, "bad_dyn.py")
        with open(p_dyn, "w", encoding="utf-8") as f:
            f.write('import importlib\nm = importlib.import_module("quant_lib")\n')
        _expect("SENT_11_ADV_02A_RT_05_DYNAMIC_IMPORT_AST", "FORBIDDEN_DYNAMIC_IMPORT_AST", lambda: audit_python_sources_ast([p_dyn]))

    # Live child subprocess probes (SENT_12..14) with ADV-02A-RT-01 strict default-deny + zero-network
    py_exe = sys.executable
    from .guard import get_runtime_auditor
    aud = get_runtime_auditor()
    saved = (
        aud.enabled, aud.trace_path, aud.role, aud.repo_root, aud.sandbox_root,
        set(aud.allowed_market_rel_paths), set(aud.allowed_e01_benchmark_rel_paths),
        set(aud.allowed_static_rel_paths), set(aud.allowed_dir_list_prefixes), aud.block_network,
    )
    # Restore parent auditor AFTER TemporaryDirectory cleanup so shutil.rmtree(dir_fd) does not
    # emit relative directory-entry names against cwd!
    td_ctx = tempfile.TemporaryDirectory(prefix="ev03_child_sent_")
    try:
        td_repo = td_ctx.name
        sb_fake = os.path.join(td_repo, "work", "evo_ev03_02b_fill_bridge_v1")
        os.makedirs(sb_fake, exist_ok=True)
        unlisted_file = os.path.join(td_repo, "e08_backtest", "engine.py")
        os.makedirs(os.path.dirname(unlisted_file), exist_ok=True)
        with open(unlisted_file, "w", encoding="utf-8") as f:
            f.write("# dummy\n")
        mkt_dir = os.path.join(td_repo, "market-data", "tq-pro-archive")
        os.makedirs(mkt_dir, exist_ok=True)

        configure_runtime_auditor(
            trace_path=trace_path,
            role="sentinel_parent",
            repo_root=td_repo,
            sandbox_root=sb_fake,
            allowed_market_rel_paths=[],
            allowed_e01_benchmark_rel_paths=[],
            allowed_static_rel_paths=[],
            allowed_dir_list_prefixes=[],
            block_network=True,
            enabled=False,
        )
        # SENT_12: ADV-02A-RT-01 blocks unlisted repo file open (`e08_backtest/engine.py`) with ZERO `repo_other_allowed`!
        cp12 = run_audited_child_code(
            py_exe,
            f"from ev03.guard import EV03GuardError\n"
            f"try:\n"
            f"    open({unlisted_file!r}, 'r')\n"
            f"    print('NOT_BLOCKED')\n"
            f"except EV03GuardError as e:\n"
            f"    print(e.code)\n",
            role="sentinel_child_open_unlisted",
            src_dir=src_dir,
            trace_path=trace_path,
        )
        c12 = cp12.stdout.strip().splitlines()[-1] if cp12.stdout.strip() else "ERROR"
        probes.append({
            "probe_id": "SENT_12_ADV_02A_RT_01_CHILD_UNLISTED_REPO_OPEN_BLOCKED",
            "expected_code": "AUDIT_BLOCKED_FORBIDDEN_PATH",
            "actual_code": c12,
            "passed": c12 == "AUDIT_BLOCKED_FORBIDDEN_PATH",
        })

        # SENT_13: Child os.listdir("market-data") blocked
        cp13 = run_audited_child_code(
            py_exe,
            f"import os\nfrom ev03.guard import EV03GuardError\n"
            f"try:\n"
            f"    os.listdir({mkt_dir!r})\n"
            f"    print('NOT_BLOCKED')\n"
            f"except EV03GuardError as e:\n"
            f"    print(e.code)\n",
            role="sentinel_child_listdir",
            src_dir=src_dir,
            trace_path=trace_path,
        )
        c13 = cp13.stdout.strip().splitlines()[-1] if cp13.stdout.strip() else "ERROR"
        probes.append({
            "probe_id": "SENT_13_CHILD_MARKET_LISTDIR_BLOCKED",
            "expected_code": "AUDIT_BLOCKED_FORBIDDEN_LISTDIR",
            "actual_code": c13,
            "passed": c13 == "AUDIT_BLOCKED_FORBIDDEN_LISTDIR",
        })

        # SENT_14: Child live socket.connect blocked by sys.addaudithook
        cp14 = run_audited_child_code(
            py_exe,
            "import socket\nfrom ev03.guard import EV03GuardError\n"
            "s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
            "try:\n"
            "    s.connect(('1.1.1.1', 80))\n"
            "    print('NOT_BLOCKED')\n"
            "except EV03GuardError as e:\n"
            "    print(e.code)\n"
            "finally:\n"
            "    s.close()\n",
            role="sentinel_child_net",
            src_dir=src_dir,
            trace_path=trace_path,
        )
        c14 = cp14.stdout.strip().splitlines()[-1] if cp14.stdout.strip() else "ERROR"
        probes.append({
            "probe_id": "SENT_14_CHILD_SOCKET_CONNECT_BLOCKED",
            "expected_code": "NETWORK_SOCKET_FORBIDDEN",
            "actual_code": c14,
            "passed": c14 == "NETWORK_SOCKET_FORBIDDEN",
        })
    finally:
        td_ctx.cleanup()
        configure_runtime_auditor(
            trace_path=saved[1],
            role=saved[2],
            repo_root=saved[3],
            sandbox_root=saved[4],
            allowed_market_rel_paths=saved[5],
            allowed_e01_benchmark_rel_paths=saved[6],
            allowed_static_rel_paths=saved[7],
            allowed_dir_list_prefixes=saved[8],
            block_network=saved[9],
            enabled=saved[0],
        )

    n_passed = sum(1 for p in probes if p["passed"])
    return {
        "schema_version": "EV03_02B_RUNTIME_SENTINELS_V1",
        "n_sentinels": len(probes),
        "n_passed": n_passed,
        "all_passed": n_passed == len(probes),
        "probes": probes,
    }
