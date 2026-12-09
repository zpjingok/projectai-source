#!/usr/bin/env python3
"""Run 285: Dual-Champion (`FSM_09_BO` + `FSM_01`) Exact Daily-MTM Independent-Sleeve Portfolio
Evaluation (Domestic 2016-2024 Real Main Contracts) + Zero-Shot Cross-Market Validation
(MT4 XAUUSD + OILUSD, 2021-2024, Zero Parameter Changes, Zero Cartridge Consumption).

Pre-Run Registration (Constitution Research Loop Rule 1):
- Hypothesis: Combining the two zero-tuning Run 284 champions (`FSM_09_BO` Box Breakout + `FSM_01`
  Youth Vigor, each guarded by hardened `Guard G`, 10-tick ATR floor, `scale_isomorphic_dedup.py`,
  and `G1+` risk) as equal-weight independent capital sleeves (`50/50` wide_trail, `25x4` mix with
  fixed_2r) will cut drawdown via daily MTM diversification, lift Calmar above single seats (`>=1.0`),
  test whether Winsorized-95% turns strictly positive, and transfer zero-shot to MT4 `XAUUSD/OILUSD`
  (`2021-2024`, primary `60m+240m` & exact-TF `60m+120m`) with positive net expectancy on both costs.
- Falsification Criteria:
  1. Domestic dual-champion independent-sleeve Calmar fails to beat single seats or ex-Top2 symbols < 0.
  2. Zero-shot MT4 dual-champion fails to achieve positive primary-cost (`1t`) net expectancy or relies
     solely on one symbol with negative combined net R.
- Free Parameters Added: `0` (all modules, stops, exits, risk rules, and equal weights frozen).
- Vault Lock: Strictly `<= 2024-12-31` (`OOT_2025` & `Vault_2026` consumption = `0` on both markets).
"""
from __future__ import annotations

import datetime as dt
import gc
import hashlib
import json
import resource
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "quant_lib") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "quant_lib"))

from quant_lib.regimes.distilled_c0_microvalley_fsm.distilled_presets_v1 import (
    check_swing_c0_execution_gate,
    precompute_distilled_presets_v1_context,
    scan_box_pinch_guard_for_side,
    scan_swing_c0_for_side,
    scan_swing_river_squat_for_side,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import scan_trend_youth_vigor_for_side
from quant_lib.self_learner.archive_audit import (
    _load_contract_bar_arrays,
    _prepend_ratio_anchored_index_warmup,
    load_cont_quote_segments,
    resolve_contract_dir,
)
from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    MT4_2021_START_UTC,
    MT4_2025_START_UTC,
    SHANGHAI_UTC_OFFSET_SEC,
    DataBoundaryViolation,
    OHLCVSeries,
    aggregate_1m_df_to_session_bars,
    archive_symbol_dir_name,
    build_ohlc_series_from_arrays,
    get_or_build_cost_spec,
    load_cost_specs,
    load_mt4_sqlite_series,
    load_tq_archive_series,
    slice_ohlc_series_to_close_cutoff,
)
from quant_lib.self_learner.exit_learner import Phase2TradeSimulation
from quant_lib.self_learner.phase3_atlas.atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    SESSION_BAR_TFS,
    _parse_date_wall_end_excl,
    _parse_date_wall_start,
    _tf_to_minutes,
)
from quant_lib.self_learner.phase3_atlas.sample_atlas import (
    LeakageGuardError,
    assert_no_post_2024_timestamps,
)
from quant_lib.self_learner.portfolio_sim import (
    CONSTRAINED_PORTFOLIO_RISK_CONFIG,
    PortfolioRiskConfig,
    extract_trading_calendar_days,
    run_portfolio_simulation,
    synthesize_independent_sleeves,
)
from quant_lib.self_learner.stats_gate import infer_trading_day_shift_seconds

OUT_DIR = Path(__file__).resolve().parent
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"
MT4_SQLITE = REPO_ROOT / "market-data" / "curated" / "mt4" / "live-bars" / "closed_bars.sqlite3"

DOM_TIMEFRAMES: tuple[str, ...] = ("60m", "120m")
DOM_START_DATE = "2016-01-01"
DOM_END_DATE = "2024-12-31"

MT4_SYMBOLS: tuple[str, ...] = ("XAUUSD", "OILUSD")
MT4_PRIMARY_TFS: tuple[str, ...] = ("60m", "240m")
MT4_EXACT_TFS: tuple[str, ...] = ("60m", "120m")
MT4_START_DATE = "2021-01-01"
MT4_END_DATE = "2024-12-31"

MIN_ATR_TICKS = 10.0

SEAT_META: dict[str, dict[str, Any]] = {
    "FSM_09_BO": {"cn": "拧绳箱体破箱", "fms": (10, 20, 35), "priority_score": 0.90},
    "FSM_01": {"cn": "青春活力初生波", "fms": (20, 35, 50), "priority_score": 0.85},
    "PRESET_A": {"cn": "零号蓄势顺排(参考)", "fms": (10, 20, 35), "priority_score": 0.80},
    "PRESET_C": {"cn": "顺大河浅蹲(参考)", "fms": (20, 35, 50), "priority_score": 0.82},
}

MT4_PORTFOLIO_RISK_CONFIG = PortfolioRiskConfig(
    name="mt4_2sym_g1_wave_dedup_r50bps",
    enforce_concurrency_caps=True,
    max_positions_per_symbol=1,
    max_pair_risk_units=1.0,
    max_sector_risk_units=2.0,
    max_total_unprotected_units=5.0,
    max_total_gross_units=8.0,
    protected_tier1_stop_r=0.08,
    protected_tier2_stop_r=1.00,
    protected_tier1_residual_weight=0.50,
    protected_tier2_residual_weight=0.35,
    enable_rolling_sector_throttle=False,  # 2-symbol market cannot apply 15-symbol 22% sector share cap
    enable_scale_isomorphic_dedup=True,
    min_allocatable_unit=0.25,
    risk_per_unit_pct=0.0050,
    trading_days_per_year=252.0,
)


def simulate_trade_causal_subbar(
    series: OHLCVSeries,
    sub_chain: Sequence[tuple[str, OHLCVSeries]],
    j_dec: int,
    sgn: int,
    atr14_j: float,
    *,
    seat_id: str,
    exit_mode: str,  # "wide_trail_3p" or "fixed_2r"
    contract_code: str,
    day_shift_sec: int,
    subbar_stats: dict[str, int] | None = None,
) -> Phase2TradeSimulation | None:
    """Strictly causal `next_open` + ordered sub-bar arbitration (`5m -> 30m -> 60m -> conservative SL-first`)
    + `C-05` limit deferral."""
    n = series.n
    if j_dec + 1 >= n:
        return None
    o, h, l, c = series.open, series.high, series.low, series.close
    open_ts, close_ts = series.open_ts, series.close_ts
    ld = series.limit_lock_dir if series.limit_lock_dir is not None else np.zeros(n, dtype=np.int8)
    tick = float(series.cost_spec.tick)

    lo3 = max(0, j_dec - 2)
    ep = float(o[j_dec + 1])
    if sgn == 1:
        swing_dist = ep - (float(np.min(l[lo3 : j_dec + 1])) - tick)
    else:
        swing_dist = (float(np.max(h[lo3 : j_dec + 1])) + tick) - ep
    risk_px = max(1.2 * float(atr14_j), swing_dist, MIN_ATR_TICKS * tick)
    if not np.isfinite(risk_px) or risk_px < MIN_ATR_TICKS * tick - 1e-12:
        return None
    stop_ticks = float(risk_px / max(tick, 1e-12))

    # C-05 same-direction limit lock at next_open
    if int(ld[j_dec + 1]) == sgn:
        return Phase2TradeSimulation(
            symbol=series.code, sector=series.cost_spec.sector, fold_val_year=None,
            entry_idx=j_dec + 1, exit_idx=j_dec + 1, decision_close_ts=int(close_ts[j_dec]),
            entry_ts=int(open_ts[j_dec + 1]), actual_exit_ts=int(open_ts[j_dec + 1]),
            direction=sgn, entry_price=ep, exit_price=ep,
            sigma_log_entry=float(atr14_j / max(ep, 1e-12)), initial_risk_sigma=float(risk_px / max(atr14_j, tick)),
            bars_held=0, exit_code=0, exit_reason="blocked_limit_lock",
            ratchet_tightened=False, final_active_sl_r=-1.0, stop_path_r=(-1.0,),
            bar_close_mtm_r=(), gross_sigma=0.0, net_1t_sigma=0.0, net_2t_sigma=0.0,
            gross_r=0.0, net_1t_r=0.0, net_2t_r=0.0, mfe_r=0.0, mae_r=0.0, stop_overshoot_r=0.0,
            contract_code=contract_code, entry_edge_score=float(SEAT_META[seat_id]["priority_score"]),
            blocked_limit_lock=True, timeframe=series.timeframe, ma_fms=SEAT_META[seat_id]["fms"],
            initial_stop_ticks=stop_ticks,
        )

    cost_1t = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0))
    cost_2t = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))
    max_hold = 48 if exit_mode == "wide_trail_3p" else 24
    tp_r = 5.5 if exit_mode == "wide_trail_3p" else 2.0
    tp_px = ep + sgn * tp_r * risk_px

    active_sl_r = -1.0
    active_sl_px = ep - sgn * risk_px
    peak_fav_r = 0.0
    mae_r = 0.0
    ratchet_tightened = False
    stop_path_r: list[float] = []
    stop_updates_ts_r: list[tuple[int, float]] = []
    bar_close_mtm_r: list[tuple[int, float]] = []

    end_limit = min(n - 1, j_dec + max_hold)
    exit_idx = end_limit
    exit_ts = int(close_ts[end_limit])
    exit_px = float(c[end_limit])
    exit_code = 0
    exit_reason = "horizon_close"
    limit_deferred = False
    subbar_incomplete = False
    exited = False

    def _defer_parent_exit(start_k: int, base_reason: str) -> tuple[int, int, float, str, bool]:
        k_un = start_k + 1
        while k_un < n and int(ld[k_un]) == -sgn:
            k_un += 1
        if k_un >= n:
            return n - 1, int(close_ts[n - 1]), max(tick, float(c[n - 1]) - sgn * 2.0 * tick), f"{base_reason}_eof", True
        return k_un, int(open_ts[k_un]), max(tick, float(o[k_un]) - sgn * 2.0 * tick), f"{base_reason}_limit_def", True

    def _refine_single_hit_ts(j_bar: int, is_sl: bool, lvl_px: float) -> int:
        o_b, c_b = int(open_ts[j_bar]), int(close_ts[j_bar])
        for _, sub_s in sub_chain:
            if sub_s.tf_seconds >= series.tf_seconds:
                continue
            lo_s = int(np.searchsorted(sub_s.open_ts, o_b, side="left"))
            hi_s = int(np.searchsorted(sub_s.close_ts, c_b, side="right"))
            if hi_s > lo_s and int(sub_s.open_ts[lo_s]) <= o_b + 60:
                for ks in range(lo_s, hi_s):
                    if is_sl:
                        hit_k = (sgn == 1 and float(sub_s.low[ks]) <= lvl_px) or (sgn == -1 and float(sub_s.high[ks]) >= lvl_px)
                    else:
                        hit_k = (sgn == 1 and float(sub_s.high[ks]) >= lvl_px) or (sgn == -1 and float(sub_s.low[ks]) <= lvl_px)
                    if hit_k:
                        return int(sub_s.close_ts[ks])
                break
        return c_b

    for j in range(j_dec + 1, end_limit + 1):
        stop_path_r.append(float(active_sl_r))
        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        fav_j = sgn * ((hj if sgn == 1 else lj) - ep) / risk_px
        adv_j = sgn * (ep - (lj if sgn == 1 else hj)) / risk_px
        peak_fav_r = max(peak_fav_r, fav_j)
        mae_r = max(mae_r, adv_j)

        if (sgn == 1 and oj <= active_sl_px) or (sgn == -1 and oj >= active_sl_px):
            base_r = "ratchet_gap" if ratchet_tightened else "sl_gap"
            if int(ld[j]) == -sgn:
                exit_idx, exit_ts, exit_px, exit_reason, limit_deferred = _defer_parent_exit(j, base_r)
            else:
                exit_idx, exit_ts, exit_px, exit_reason = j, int(open_ts[j]), oj, base_r
            exit_code = -1
            exited = True
            break

        if (sgn == 1 and oj >= tp_px) or (sgn == -1 and oj <= tp_px):
            exit_idx, exit_ts, exit_px, exit_code, exit_reason = j, int(open_ts[j]), oj, 1, "tp_gap"
            exited = True
            break

        hit_sl = (sgn == 1 and lj <= active_sl_px) or (sgn == -1 and hj >= active_sl_px)
        hit_tp = (sgn == 1 and hj >= tp_px) or (sgn == -1 and lj <= tp_px)

        if hit_sl and hit_tp:
            resolved = False
            o_b, c_b = int(open_ts[j]), int(close_ts[j])
            for sub_lbl, sub_s in sub_chain:
                if sub_s.tf_seconds >= series.tf_seconds:
                    continue
                lo_s = int(np.searchsorted(sub_s.open_ts, o_b, side="left"))
                hi_s = int(np.searchsorted(sub_s.close_ts, c_b, side="right"))
                if hi_s > lo_s and int(sub_s.open_ts[lo_s]) <= o_b + 60:
                    sub_ld = sub_s.limit_lock_dir
                    for ks in range(lo_s, hi_s):
                        sh, sl = float(sub_s.high[ks]), float(sub_s.low[ks])
                        s_sl = (sgn == 1 and sl <= active_sl_px) or (sgn == -1 and sh >= active_sl_px)
                        s_tp = (sgn == 1 and sh >= tp_px) or (sgn == -1 and sl <= tp_px)
                        if s_sl and not s_tp:
                            base_r = "ratchet_stop" if ratchet_tightened else "sl_initial"
                            if sub_ld is not None and int(sub_ld[ks]) == -sgn:
                                exit_idx, exit_ts, exit_px, exit_reason, limit_deferred = _defer_parent_exit(j, base_r)
                            else:
                                exit_idx, exit_ts, exit_px, exit_reason = j, int(sub_s.close_ts[ks]), active_sl_px, base_r
                            exit_code = -1
                            resolved = True
                            if subbar_stats is not None:
                                subbar_stats[f"resolved_{sub_lbl}"] = subbar_stats.get(f"resolved_{sub_lbl}", 0) + 1
                            break
                        if s_tp and not s_sl:
                            exit_idx, exit_ts, exit_px, exit_code, exit_reason = j, int(sub_s.close_ts[ks]), tp_px, 1, "tp_hit"
                            resolved = True
                            if subbar_stats is not None:
                                subbar_stats[f"resolved_{sub_lbl}"] = subbar_stats.get(f"resolved_{sub_lbl}", 0) + 1
                            break
                        if s_sl and s_tp:
                            base_r = "ratchet_stop" if ratchet_tightened else "sl_initial"
                            exit_idx, exit_ts, exit_px, exit_code, exit_reason = j, int(sub_s.close_ts[ks]), active_sl_px, -1, base_r
                            resolved = True
                            if subbar_stats is not None:
                                subbar_stats["same_subbar_sl_first"] = subbar_stats.get("same_subbar_sl_first", 0) + 1
                            break
                    if resolved:
                        break
            if not resolved:
                subbar_incomplete = True
                if subbar_stats is not None:
                    subbar_stats["no_subbar_sl_first"] = subbar_stats.get("no_subbar_sl_first", 0) + 1
                base_r = "ratchet_stop" if ratchet_tightened else "sl_initial"
                exit_idx, exit_ts, exit_px, exit_code, exit_reason = j, c_b, active_sl_px, -1, base_r
            exited = True
            break

        if hit_sl:
            base_r = "ratchet_stop" if ratchet_tightened else "sl_initial"
            if int(ld[j]) == -sgn:
                exit_idx, exit_ts, exit_px, exit_reason, limit_deferred = _defer_parent_exit(j, base_r)
            else:
                exit_idx, exit_ts, exit_px, exit_reason = j, _refine_single_hit_ts(j, True, active_sl_px), active_sl_px, base_r
            exit_code = -1
            exited = True
            break

        if hit_tp:
            exit_idx, exit_ts, exit_px, exit_code, exit_reason = j, _refine_single_hit_ts(j, False, tp_px), tp_px, 1, "tp_hit"
            exited = True
            break

        close_r = (sgn * (cj - ep) - cost_1t) / risk_px
        bar_close_mtm_r.append((int(close_ts[j]), float(close_r)))
        if exit_mode == "wide_trail_3p" and peak_fav_r >= 2.0:
            cand_sl_r = peak_fav_r - 1.8
            close_clamp_r = (sgn * (cj - ep) - tick) / risk_px
            cand_sl_r = min(cand_sl_r, close_clamp_r)
            if cand_sl_r > active_sl_r + 1e-9:
                active_sl_r = float(cand_sl_r)
                active_sl_px = ep + sgn * active_sl_r * risk_px
                ratchet_tightened = True
                stop_updates_ts_r.append((int(close_ts[j]), float(active_sl_r)))

    if not exited:
        if int(ld[end_limit]) == -sgn:
            exit_idx, exit_ts, exit_px, exit_reason, limit_deferred = _defer_parent_exit(end_limit, "horizon_close")
        else:
            exit_idx, exit_ts, exit_px, exit_reason = end_limit, int(close_ts[end_limit]), float(c[end_limit]), "horizon_close"
        exit_code = 0

    gross_px = sgn * (exit_px - ep)
    gross_r = float(gross_px / risk_px)
    net_1t_r = float((gross_px - cost_1t) / risk_px)
    net_2t_r = float((gross_px - cost_2t) / risk_px)
    r_to_sig = float(risk_px / max(atr14_j, tick))
    overshoot_r = max(0.0, float(active_sl_r - gross_r)) if exit_code == -1 else 0.0
    bars_held = max(1, int(exit_idx - j_dec))

    day_id = (int(close_ts[j_dec]) + int(day_shift_sec)) // 86400
    yr_val = (dt.date(1970, 1, 1) + dt.timedelta(days=int(day_id))).year

    return Phase2TradeSimulation(
        symbol=series.code,
        sector=series.cost_spec.sector,
        fold_val_year=int(yr_val),
        entry_idx=j_dec + 1,
        exit_idx=exit_idx,
        decision_close_ts=int(close_ts[j_dec]),
        entry_ts=int(open_ts[j_dec + 1]),
        actual_exit_ts=int(exit_ts),
        direction=sgn,
        entry_price=ep,
        exit_price=float(exit_px),
        sigma_log_entry=float(atr14_j / max(ep, 1e-12)),
        initial_risk_sigma=r_to_sig,
        bars_held=bars_held,
        exit_code=exit_code,
        exit_reason=exit_reason,
        ratchet_tightened=ratchet_tightened,
        final_active_sl_r=float(active_sl_r),
        stop_path_r=tuple(stop_path_r) if stop_path_r else (-1.0,),
        bar_close_mtm_r=tuple(bar_close_mtm_r),
        gross_sigma=gross_r * r_to_sig,
        net_1t_sigma=net_1t_r * r_to_sig,
        net_2t_sigma=net_2t_r * r_to_sig,
        gross_r=gross_r,
        net_1t_r=net_1t_r,
        net_2t_r=net_2t_r,
        mfe_r=float(peak_fav_r),
        mae_r=float(mae_r),
        stop_overshoot_r=overshoot_r,
        unsettled_at_cutoff=False,
        limit_deferred=limit_deferred,
        contract_code=contract_code,
        entry_edge_score=float(SEAT_META[seat_id]["priority_score"]),
        parent_exit_close_ts=int(close_ts[min(exit_idx, n - 1)]),
        exante_cost_1t_r=float(cost_1t / risk_px),
        stop_updates_ts_r=tuple(stop_updates_ts_r),
        subbar_incomplete_penalized=subbar_incomplete,
        blocked_limit_lock=False,
        timeframe=series.timeframe,
        ma_fms=SEAT_META[seat_id]["fms"],
        initial_stop_ticks=stop_ticks,
    )


def scan_series_for_seats(
    ser: OHLCVSeries,
    sub_chain: Sequence[tuple[str, OHLCVSeries]],
    ew_mask: np.ndarray,
    *,
    contract_code: str,
    day_shift_sec: int,
    sims_trail: dict[str, list[Phase2TradeSimulation]],
    sims_fixed: dict[str, list[Phase2TradeSimulation]],
    audit_counts: dict[str, Any],
    subbar_stats: dict[str, int],
) -> None:
    """Identical zero-param seat extraction used across Domestic AND MT4."""
    dctx = precompute_distilled_presets_v1_context(ser.open, ser.high, ser.low, ser.close)
    atr14 = dctx["kin_cache"]["atr14_sma"]
    singular_flat = dctx["kin_cache"]["is_singular_flat_veto"]
    audit_counts["singular_flat_blocked_bars"] += int(np.sum(singular_flat & ew_mask))

    rng_bar = np.maximum(ser.high - ser.low, 1e-12)
    tick = float(ser.cost_spec.tick)

    for sgn in (1, -1):
        g = scan_box_pinch_guard_for_side(dctx, sgn, carrier_pair=(10, 20))
        allow_g = g["allow"]
        sc0 = scan_swing_c0_for_side(dctx, sgn, fms=(10, 20, 35))
        srs = scan_swing_river_squat_for_side(dctx, sgn, fms=(20, 35, 50))
        tyv = scan_trend_youth_vigor_for_side(dctx["tyv_ctx"], sgn, scale="POOL_20_35_50")

        if sgn == 1:
            p_dir = (ser.close - ser.low) / rng_bar
            s_body = (ser.close - ser.open) / rng_bar
            w_rev = (np.minimum(ser.open, ser.close) - ser.low) / rng_bar
        else:
            p_dir = (ser.high - ser.close) / rng_bar
            s_body = (ser.open - ser.close) / rng_bar
            w_rev = (ser.high - np.maximum(ser.open, ser.close)) / rng_bar
        good_k = ((ser.high - ser.low) > 1e-12) & (p_dir >= 0.62) & ((s_body >= 0.35) | (w_rev >= 0.35))

        # (seat_id, active_mask, require_good_k): Preset C natively enters on gentle rounded turns (k_trigger<=0.80)
        seat_specs: list[tuple[str, np.ndarray, bool]] = [
            ("FSM_09_BO", np.asarray(g["is_box_breakout"], dtype=bool) & allow_g, True),
            ("FSM_01", np.asarray(tyv["is_youth_vigor"], dtype=bool) & allow_g, True),
            ("PRESET_A", np.asarray(sc0["is_active"], dtype=bool), True),
            ("PRESET_C", np.asarray(srs["is_active"], dtype=bool) & (~singular_flat), False),
        ]

        for seat_id, st_arr, req_gk in seat_specs:
            prev_st = np.empty_like(st_arr)
            prev_st[0] = False
            prev_st[1:] = st_arr[:-1]
            trig = st_arr & (~prev_st) & ew_mask
            if req_gk:
                trig = trig & good_k
            for j_bar in np.flatnonzero(trig).tolist():
                a14_val = float(atr14[j_bar])
                if not check_swing_c0_execution_gate(a14_val, tick, min_atr_ticks=MIN_ATR_TICKS)["passed"]:
                    audit_counts["sub10tick_atr_blocked_signals"] += 1
                    continue
                sim_tr = simulate_trade_causal_subbar(
                    ser, sub_chain, j_bar, sgn, a14_val,
                    seat_id=seat_id, exit_mode="wide_trail_3p", contract_code=contract_code,
                    day_shift_sec=day_shift_sec, subbar_stats=subbar_stats,
                )
                if sim_tr is not None:
                    if sim_tr.subbar_incomplete_penalized:
                        audit_counts["subbar_incomplete_count"] += 1
                    sims_trail[seat_id].append(sim_tr)
                sim_fx = simulate_trade_causal_subbar(
                    ser, sub_chain, j_bar, sgn, a14_val,
                    seat_id=seat_id, exit_mode="fixed_2r", contract_code=contract_code,
                    day_shift_sec=day_shift_sec, subbar_stats=subbar_stats,
                )
                if sim_fx is not None:
                    sims_fixed[seat_id].append(sim_fx)
    del dctx


def strip_private_fields(rep: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in rep.items() if not k.startswith("_")}


def run_domestic_track() -> dict[str, Any]:
    if DOM_END_DATE > "2024-12-31":
        raise LeakageGuardError("DOM_END_DATE violates <= 2024-12-31 vault lock!")
    cutoff_ts = _parse_date_wall_end_excl(DOM_END_DATE)
    if cutoff_ts > DESIGN_2025_START_TS:
        raise LeakageGuardError("Domestic cutoff_ts exceeds DESIGN_2025_START_TS!")

    specs = load_cost_specs()
    data_cutoff = f"{DOM_END_DATE} 23:59:59"
    day_shift = infer_trading_day_shift_seconds(CONSTITUTIONAL_ALL_15)

    sims_trail: dict[str, list[Phase2TradeSimulation]] = {s: [] for s in SEAT_META}
    sims_fixed: dict[str, list[Phase2TradeSimulation]] = {s: [] for s in SEAT_META}
    all_cal_ts: list[np.ndarray] = []
    max_close_ts = 0
    subbar_stats: dict[str, int] = {}
    audit_counts: dict[str, Any] = {
        "segments_total": 0,
        "segments_synthesized": 0,
        "subbar_incomplete_count": 0,
        "singular_flat_blocked_bars": 0,
        "sub10tick_atr_blocked_signals": 0,
    }

    for sym in CONSTITUTIONAL_ALL_15:
        spec = get_or_build_cost_spec(sym, cost_specs=specs)
        try:
            segs = load_cont_quote_segments(ARCHIVE_ROOT, sym, start_date=DOM_START_DATE, end_date=DOM_END_DATE)
        except FileNotFoundError:
            continue
        c_sym_root = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
        if not c_sym_root.is_dir():
            continue

        idx_by_tf: dict[str, OHLCVSeries] = {}
        for tf in DOM_TIMEFRAMES:
            try:
                idx_by_tf[tf] = load_tq_archive_series(
                    ARCHIVE_ROOT, sym, tf, source="auto", allow_2026=False, data_cutoff=data_cutoff,
                    cost_specs=specs, train_start_year=2015, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=700,
                )
            except (FileNotFoundError, DataBoundaryViolation):
                continue

        for contract_code, d0, d1 in segs:
            audit_counts["segments_total"] += 1
            cdir = resolve_contract_dir(c_sym_root, contract_code, d0, d1)
            if cdir is None:
                continue
            seg_start_ts = _parse_date_wall_start(d0)
            seg_end_ts = min(_parse_date_wall_end_excl(d1), cutoff_ts)
            if seg_end_ts <= seg_start_ts:
                continue

            df_1m: pd.DataFrame | None = None
            f_1m = cdir / "1m.parquet"
            if f_1m.is_file():
                try:
                    tmp1 = pd.read_parquet(f_1m, columns=["datetime", "open", "high", "low", "close"])
                    if not tmp1.empty:
                        df_1m = tmp1
                except Exception:
                    df_1m = None

            sub_chain: list[tuple[str, OHLCVSeries]] = []
            if (cdir / "5m.parquet").is_file():
                try:
                    so_ts, sc_ts, so_p, sh_p, sl_p, sc_p, _ = _load_contract_bar_arrays(cdir, "5m", sym)
                    s5 = build_ohlc_series_from_arrays(
                        symbol=contract_code, timeframe="5m", open_ts=so_ts, open_p=so_p,
                        high_p=sh_p, low_p=sl_p, close_p=sc_p, cost_spec=spec, close_ts=sc_ts,
                        is_24x7=False, has_price_limits=True,
                    )
                    s5 = slice_ohlc_series_to_close_cutoff(s5, cutoff_ts)
                    sub_chain.append(("5m", s5))
                except (FileNotFoundError, ValueError, DataBoundaryViolation):
                    pass

            seg_had_synth = False
            for tf in DOM_TIMEFRAMES:
                tf_min = _tf_to_minutes(tf)
                o_ts = c_ts = o = h = l = c = None
                used_sb = ""
                if tf in SESSION_BAR_TFS and df_1m is not None:
                    agg = aggregate_1m_df_to_session_bars(df_1m, tf_min)
                    if not agg.empty:
                        o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        o = agg["open"].to_numpy(dtype=np.float64)
                        h = agg["high"].to_numpy(dtype=np.float64)
                        l = agg["low"].to_numpy(dtype=np.float64)
                        c = agg["close"].to_numpy(dtype=np.float64)
                        used_sb = "1m"
                if o_ts is None:
                    try:
                        o_ts, c_ts, o, h, l, c, used_sb = _load_contract_bar_arrays(cdir, tf, sym)
                    except (FileNotFoundError, ValueError):
                        continue
                if used_sb:
                    seg_had_synth = True

                ser_c = build_ohlc_series_from_arrays(
                    symbol=contract_code, timeframe=tf, open_ts=o_ts, open_p=o, high_p=h, low_p=l, close_p=c,
                    cost_spec=spec, close_ts=c_ts, is_24x7=False, has_price_limits=True,
                )
                try:
                    ser_c = slice_ohlc_series_to_close_cutoff(ser_c, cutoff_ts)
                except DataBoundaryViolation:
                    continue

                ew_seg = (ser_c.open_ts >= seg_start_ts) & (ser_c.close_ts <= seg_end_ts)
                if not bool(np.any(ew_seg)):
                    continue
                ser_c = OHLCVSeries(
                    symbol=ser_c.symbol, code=sym, timeframe=ser_c.timeframe, tf_seconds=ser_c.tf_seconds,
                    open_ts=ser_c.open_ts, close_ts=ser_c.close_ts, open=ser_c.open, high=ser_c.high,
                    low=ser_c.low, close=ser_c.close, is_limit_lock=ser_c.is_limit_lock,
                    cost_spec=ser_c.cost_spec, limit_lock_dir=ser_c.limit_lock_dir, eval_window_mask=ew_seg,
                )
                ser_c, _ = _prepend_ratio_anchored_index_warmup(ser_c, idx_by_tf.get(tf), target_pre_bars=600)
                if ser_c.n < 80:
                    continue
                ew_mask = ser_c.eval_window_mask.copy()
                ew_mask[:70] = False
                if not bool(np.any(ew_mask)):
                    continue
                max_close_ts = max(max_close_ts, int(np.max(ser_c.close_ts[ew_mask])))
                all_cal_ts.append(ser_c.close_ts[ew_mask])

                scan_series_for_seats(
                    ser_c, sub_chain, ew_mask,
                    contract_code=contract_code, day_shift_sec=day_shift,
                    sims_trail=sims_trail, sims_fixed=sims_fixed,
                    audit_counts=audit_counts, subbar_stats=subbar_stats,
                )
                del ser_c
            if seg_had_synth:
                audit_counts["segments_synthesized"] += 1
            del df_1m, sub_chain
        del idx_by_tf
        gc.collect()

    assert_no_post_2024_timestamps(np.array([max_close_ts], dtype=np.int64), context="run285_domestic")
    audit_counts["max_close_ts"] = int(max_close_ts)
    audit_counts["subbar_resolution_stats"] = subbar_stats

    cal_days = extract_trading_calendar_days(
        all_cal_ts, start_date=DOM_START_DATE, end_date=DOM_END_DATE, codes=CONSTITUTIONAL_ALL_15
    )

    def _run_sleeve(sims: Sequence[Phase2TradeSimulation]) -> dict[str, Any]:
        return run_portfolio_simulation(
            sims,
            config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
            trading_calendar_days=cal_days,
            eval_start_date=DOM_START_DATE,
            eval_end_date=DOM_END_DATE,
            universe_symbols=CONSTITUTIONAL_ALL_15,
            include_accepted_ledger=True,
            include_daily_series=True,
        )

    raw_sleeves: dict[str, dict[str, Any]] = {
        "FSM09_BO_TRAIL": _run_sleeve(sims_trail["FSM_09_BO"]),
        "FSM01_TRAIL": _run_sleeve(sims_trail["FSM_01"]),
        "FSM09_BO_FIX2R": _run_sleeve(sims_fixed["FSM_09_BO"]),
        "FSM01_FIX2R": _run_sleeve(sims_fixed["FSM_01"]),
        "PRESET_A_TRAIL": _run_sleeve(sims_trail["PRESET_A"]),
        "PRESET_C_TRAIL": _run_sleeve(sims_trail["PRESET_C"]),
        "PRESET_C_FIX2R": _run_sleeve(sims_fixed["PRESET_C"]),
        "CTRL_SINGLE_SLOT_MERGE_TRAIL": _run_sleeve(sims_trail["FSM_09_BO"] + sims_trail["FSM_01"]),
    }

    def _syn(spec_list: list[tuple[str, float]]) -> dict[str, Any]:
        return synthesize_independent_sleeves(
            [(nm, raw_sleeves[nm], w) for nm, w in spec_list],
            eval_start_date=DOM_START_DATE,
            eval_end_date=DOM_END_DATE,
            universe_symbols=CONSTITUTIONAL_ALL_15,
            trading_days_per_year=244.0,
        )

    syntheses = {
        "SYN_A_DUAL_TRAIL_50_50": _syn([("FSM09_BO_TRAIL", 0.50), ("FSM01_TRAIL", 0.50)]),
        "SYN_B_DUAL_MIX_25X4": _syn([
            ("FSM09_BO_TRAIL", 0.25), ("FSM01_TRAIL", 0.25),
            ("FSM09_BO_FIX2R", 0.25), ("FSM01_FIX2R", 0.25),
        ]),
        "SYN_C_DUAL_FIX2R_50_50": _syn([("FSM09_BO_FIX2R", 0.50), ("FSM01_FIX2R", 0.50)]),
        "SYN_D_ASYM_09T_01F": _syn([("FSM09_BO_TRAIL", 0.50), ("FSM01_FIX2R", 0.50)]),
        "SYN_E_ASYM_01T_09F": _syn([("FSM01_TRAIL", 0.50), ("FSM09_BO_FIX2R", 0.50)]),
        "SYN_F_TRI_PLUS_PRESETC_TRAIL": _syn([
            ("FSM09_BO_TRAIL", 1.0 / 3.0), ("FSM01_TRAIL", 1.0 / 3.0), ("PRESET_C_TRAIL", 1.0 / 3.0),
        ]),
    }

    # Include single-sleeve 1.0 synthesis so every single arm also has exact 2t CAGR/Calmar & TF breakdown
    single_exact = {k: _syn([(k, 1.0)]) for k in raw_sleeves}

    return {
        "audit": audit_counts,
        "single_sleeves_raw": {k: strip_private_fields(v) for k, v in raw_sleeves.items()},
        "single_sleeves_exact": single_exact,
        "independent_syntheses": syntheses,
    }


def run_mt4_track(timeframes: Sequence[str], label: str) -> dict[str, Any]:
    if MT4_END_DATE > "2024-12-31":
        raise LeakageGuardError("MT4_END_DATE violates <= 2024-12-31 vault lock!")
    # Strict < 2025-01-01 00:00:00 UTC close cutoff so even the final 2024-12-31 bar closing at 00:00:00 is excluded
    end_utc = MT4_2025_START_UTC - 1
    day_shift = infer_trading_day_shift_seconds(MT4_SYMBOLS)

    sims_trail: dict[str, list[Phase2TradeSimulation]] = {s: [] for s in SEAT_META}
    sims_fixed: dict[str, list[Phase2TradeSimulation]] = {s: [] for s in SEAT_META}
    all_cal_ts: list[np.ndarray] = []
    max_close_ts = 0
    subbar_stats: dict[str, int] = {}
    audit_counts: dict[str, Any] = {
        "label": label,
        "timeframes": list(timeframes),
        "symbols_loaded": [],
        "subbar_incomplete_count": 0,
        "singular_flat_blocked_bars": 0,
        "sub10tick_atr_blocked_signals": 0,
    }

    for sym in MT4_SYMBOLS:
        sub_chain: list[tuple[str, OHLCVSeries]] = []
        for stf in ("5m", "30m", "60m"):
            try:
                ss = load_mt4_sqlite_series(
                    MT4_SQLITE, sym, stf,
                    eval_start_ts=MT4_2021_START_UTC, eval_end_ts=end_utc,
                    warmup_bars=0, allow_h1_warmup=False,
                )
                sub_chain.append((stf, ss))
            except DataBoundaryViolation:
                continue

        sym_ok = False
        for tf in timeframes:
            try:
                ser = load_mt4_sqlite_series(
                    MT4_SQLITE, sym, tf,
                    eval_start_ts=MT4_2021_START_UTC, eval_end_ts=end_utc,
                    warmup_bars=600, allow_h1_warmup=False,
                )
            except DataBoundaryViolation:
                continue
            sym_ok = True
            ew_mask = ser.eval_window_mask.copy()
            ew_mask[:70] = False
            if not bool(np.any(ew_mask)):
                continue
            max_close_ts = max(max_close_ts, int(np.max(ser.close_ts[ew_mask])))
            all_cal_ts.append(ser.close_ts[ew_mask])

            scan_series_for_seats(
                ser, sub_chain, ew_mask,
                contract_code=sym, day_shift_sec=day_shift,
                sims_trail=sims_trail, sims_fixed=sims_fixed,
                audit_counts=audit_counts, subbar_stats=subbar_stats,
            )
            del ser
        if sym_ok:
            audit_counts["symbols_loaded"].append(sym)
        del sub_chain
        gc.collect()

    assert_no_post_2024_timestamps(np.array([max_close_ts], dtype=np.int64), context=f"run285_mt4_{label}")
    audit_counts["max_close_ts"] = int(max_close_ts)
    audit_counts["subbar_resolution_stats"] = subbar_stats

    cal_days = extract_trading_calendar_days(
        all_cal_ts, start_date=MT4_START_DATE, end_date=MT4_END_DATE, codes=MT4_SYMBOLS
    )

    def _run_sleeve(sims: Sequence[Phase2TradeSimulation]) -> dict[str, Any]:
        return run_portfolio_simulation(
            sims,
            config=MT4_PORTFOLIO_RISK_CONFIG,
            trading_calendar_days=cal_days,
            eval_start_date=MT4_START_DATE,
            eval_end_date=MT4_END_DATE,
            universe_symbols=MT4_SYMBOLS,
            include_accepted_ledger=True,
            include_daily_series=True,
        )

    raw_sleeves: dict[str, dict[str, Any]] = {
        "FSM09_BO_TRAIL": _run_sleeve(sims_trail["FSM_09_BO"]),
        "FSM01_TRAIL": _run_sleeve(sims_trail["FSM_01"]),
        "FSM09_BO_FIX2R": _run_sleeve(sims_fixed["FSM_09_BO"]),
        "FSM01_FIX2R": _run_sleeve(sims_fixed["FSM_01"]),
        "PRESET_A_TRAIL": _run_sleeve(sims_trail["PRESET_A"]),
        "PRESET_A_FIX2R": _run_sleeve(sims_fixed["PRESET_A"]),
        "PRESET_C_TRAIL": _run_sleeve(sims_trail["PRESET_C"]),
        "PRESET_C_FIX2R": _run_sleeve(sims_fixed["PRESET_C"]),
        "CTRL_SINGLE_SLOT_MERGE_TRAIL": _run_sleeve(sims_trail["FSM_09_BO"] + sims_trail["FSM_01"]),
    }

    def _syn(spec_list: list[tuple[str, float]]) -> dict[str, Any]:
        return synthesize_independent_sleeves(
            [(nm, raw_sleeves[nm], w) for nm, w in spec_list],
            eval_start_date=MT4_START_DATE,
            eval_end_date=MT4_END_DATE,
            universe_symbols=MT4_SYMBOLS,
            trading_days_per_year=252.0,
        )

    syntheses = {
        "MT4_SYN_A_DUAL_TRAIL_50_50": _syn([("FSM09_BO_TRAIL", 0.50), ("FSM01_TRAIL", 0.50)]),
        "MT4_SYN_B_DUAL_MIX_25X4": _syn([
            ("FSM09_BO_TRAIL", 0.25), ("FSM01_TRAIL", 0.25),
            ("FSM09_BO_FIX2R", 0.25), ("FSM01_FIX2R", 0.25),
        ]),
        "MT4_SYN_C_DUAL_FIX2R_50_50": _syn([("FSM09_BO_FIX2R", 0.50), ("FSM01_FIX2R", 0.50)]),
        "MT4_FSM09_BO_SPLIT_50_50": _syn([("FSM09_BO_TRAIL", 0.50), ("FSM09_BO_FIX2R", 0.50)]),
        "MT4_FSM01_SPLIT_50_50": _syn([("FSM01_TRAIL", 0.50), ("FSM01_FIX2R", 0.50)]),
        "MT4_PRESET_A_SPLIT_50_50": _syn([("PRESET_A_TRAIL", 0.50), ("PRESET_A_FIX2R", 0.50)]),
        "MT4_PRESET_C_SPLIT_50_50": _syn([("PRESET_C_TRAIL", 0.50), ("PRESET_C_FIX2R", 0.50)]),
    }
    single_exact = {k: _syn([(k, 1.0)]) for k in raw_sleeves}

    return {
        "audit": audit_counts,
        "single_sleeves_raw": {k: strip_private_fields(v) for k, v in raw_sleeves.items()},
        "single_sleeves_exact": single_exact,
        "independent_syntheses": syntheses,
    }


def _fmt_cal(v: float | None) -> str:
    return f"{v:.2f}" if v is not None else "—"


def render_report(res: Mapping[str, Any], out_path: Path) -> None:
    """Programmatically generate `report.md` solely from `run285_results.json` (Iron Rule 7)."""
    meta = res["meta"]
    dom = res["domestic_2016_2024"]
    mt4_p = res["mt4_primary_60m_240m_2021_2024"]
    mt4_e = res["mt4_exact_60m_120m_2021_2024"]

    lines: list[str] = [
        "# Run 285 报告：双强独立分仓逐日合成（国内九年真实主力合约）与外盘金油零改参数跨市场验真（2021–2024）",
        "",
        f"> **防窥探与弹匣声明**：国内严格截断 `{meta['domestic_span']}`（最大收盘戳 `{dom['audit']['max_close_ts']}`）、外盘严格截断 `{meta['mt4_span']}`（最大收盘戳 `{mt4_p['audit']['max_close_ts']}`），**双市场 `OOT_2025` 与 `Vault_2026` 弹匣消耗 = `0`**。",
        f"> **工程底座与零新增参数**：新增自由参数 = **`{meta['new_free_params']}`**；国内 15 标准品种去金银 1m 精确合成 `{dom['audit']['segments_synthesized']}/{dom['audit']['segments_total']}` 段合约（5m 子线残缺 `{dom['audit']['subbar_incomplete_count']}`，封板奇异拦截 `{dom['audit']['singular_flat_blocked_bars']}` 棒）；峰值内存 `{res['runtime']['peak_rss_mb']:.1f} MB`、总耗时 `{res['runtime']['elapsed_sec']:.1f}s`。",
        f"> **原始结果 JSON**：[`run285_results.json`](run285_results.json)",
        "",
        "## 一、国内九年（2016–2024）双强独立分仓逐日合成 vs 单席与硬并对照（宪法必报全指标）",
        "",
        "| 组合 / 对照（中文短名） | 笔数 (唯一入场键) | 净 1跳 / 2跳 (R) | 年化 / 最大回撤HWM% (`Calmar` · 2跳Calmar) | `MaxDD_R` / `MAR_R` (最长回撤天) | 九五缩尾 1跳 / 2跳 (R) | 去前5%大单净R / 真损率(穿损) | 正品种数 (去前2品 / 中位) | 活跃月胜率 / 正年份 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    dom_rows: list[tuple[str, Mapping[str, Any]]] = [
        ("双强独立分仓：50%破箱+50%青春（宽吊灯）", dom["independent_syntheses"]["SYN_A_DUAL_TRAIL_50_50"]),
        ("双强双工种分仓：25%×4（半宽吊灯+半两倍框）", dom["independent_syntheses"]["SYN_B_DUAL_MIX_25X4"]),
        ("双强独立分仓：50%破箱+50%青春（两倍固定框）", dom["independent_syntheses"]["SYN_C_DUAL_FIX2R_50_50"]),
        ("非对称参考：50%破箱宽吊灯+50%青春两倍框", dom["independent_syntheses"]["SYN_D_ASYM_09T_01F"]),
        ("非对称参考：50%青春宽吊灯+50%破箱两倍框", dom["independent_syntheses"]["SYN_E_ASYM_01T_09F"]),
        ("单席对照：拧绳箱体破箱（宽吊灯）", dom["single_sleeves_exact"]["FSM09_BO_TRAIL"]),
        ("单席对照：青春活力初生波（宽吊灯）", dom["single_sleeves_exact"]["FSM01_TRAIL"]),
        ("单席对照：拧绳箱体破箱（两倍固定框）", dom["single_sleeves_exact"]["FSM09_BO_FIX2R"]),
        ("单席对照：青春活力初生波（两倍固定框）", dom["single_sleeves_exact"]["FSM01_FIX2R"]),
        ("负面对照：两席硬并单槽抢位（宽吊灯）", dom["single_sleeves_exact"]["CTRL_SINGLE_SLOT_MERGE_TRAIL"]),
        ("三席参考：破箱+青春+顺大河浅蹲等权（宽吊灯）", dom["independent_syntheses"]["SYN_F_TRI_PLUS_PRESETC_TRAIL"]),
        ("参考基线：单席零号蓄势顺排（宽吊灯）", dom["single_sleeves_exact"]["PRESET_A_TRAIL"]),
        ("参考基线：单席顺大河浅蹲（宽吊灯）", dom["single_sleeves_exact"]["PRESET_C_TRAIL"]),
        ("参考基线：单席顺大河浅蹲（两倍固定框）", dom["single_sleeves_exact"]["PRESET_C_FIX2R"]),
    ]

    for cn, obj in dom_rows:
        ac, cm, rb = obj["account_metrics_7"], obj["constitution_metrics_7"], obj["risk_bounds"]
        lines.append(
            f"| **{cn}** | {rb['n_total_sleeve_trades']:,} ({rb['n_unique_entry_keys']:,}) | "
            f"**`{cm['total_weighted_net_1t_r']:+.1f}`** / `{cm['total_weighted_net_2t_r']:+.1f}` | "
            f"`{ac['cagr']*100:.1f}%` / `{ac['max_dd_hwm_pct']*100:.1f}%` (**`{_fmt_cal(ac['calmar_mar'])}`** · `{_fmt_cal(ac['calmar_mar_2t'])}`) | "
            f"`{cm['max_dd_r']:.1f}R` / `{_fmt_cal(cm['mar_r'])}` (`{cm['longest_dd_days']}天`) | "
            f"**`{cm['winsorized_top5pct_trades_net_1t_r']:+.1f}`** / `{cm['winsorized_top5pct_trades_net_2t_r']:+.1f}` | "
            f"`{cm['ex_top5pct_trades_net_1t_r']:+.1f}` / `{cm['true_full_stop_rate']*100:.1f}%` (`{cm['mean_stop_overshoot_r']:.3f}`) | "
            f"`{cm['n_positive_symbols']}/15` (`{cm['ex_top2_symbols_net_1t_r']:+.1f}` / `{cm['median_symbol_net_1t_r']:+.1f}`) | "
            f"`{ac['monthly_win_rate_active']*100:.1f}%` / `{cm['n_positive_years']}/{cm['n_total_years']}` |"
        )

    syn_a = dom["independent_syntheses"]["SYN_A_DUAL_TRAIL_50_50"]
    syn_b = dom["independent_syntheses"]["SYN_B_DUAL_MIX_25X4"]
    orth_a = next(iter(syn_a["pairwise_orthogonality"].values()))
    lines.extend([
        "",
        "### 1.1 国内双强正交性、分账户校验与同品种风控上界",
        f"- **破箱 vs 青春活力（宽吊灯）日收益相关系数**：**`{orth_a['daily_return_pearson_corr']:+.4f}`**｜精确同棒重叠入场仅 `{orth_a['shared_exact_entry_keys']}` / `{orth_a['union_entry_keys']}`（Jaccard **`{orth_a['entry_key_jaccard']*100:.2f}%`**）。",
        f"- **账户级同品种最大理论敞口**：`SYN_A = {syn_a['risk_bounds']['max_theoretical_same_symbol_units']:.2f}u <= 1.00u`，`SYN_B = {syn_b['risk_bounds']['max_theoretical_same_symbol_units']:.2f}u <= 1.00u`（零超额叠加）。",
        f"- **未再平衡子账户交叉验算**：`SYN_A` 日度共享账户 `Calmar={_fmt_cal(syn_a['account_metrics_7']['calmar_mar'])}` (`CAGR={syn_a['account_metrics_7']['cagr']*100:.2f}%`, `MaxDD={syn_a['account_metrics_7']['max_dd_hwm_pct']*100:.2f}%`) vs 物理分户 `Calmar={_fmt_cal(syn_a['account_metrics_7']['subaccount_unrebalanced_calmar_mar'])}` (`CAGR={syn_a['account_metrics_7']['subaccount_unrebalanced_cagr']*100:.2f}%`, `MaxDD={syn_a['account_metrics_7']['subaccount_unrebalanced_max_dd_hwm_pct']*100:.2f}%`)。",
        "",
        "### 1.2 国内分年份明细（2016–2024，1跳净R / 年度收益率%）",
        "",
        "| 年份 | 拧绳破箱单席 | 青春活力单席 | 双强宽吊灯 50/50 | 双强双工种 25%×4 | 双强两倍框 50/50 | 硬并单槽对照 |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for yy in [str(y) for y in range(2016, 2025)]:
        def _yf(obj: Mapping[str, Any]) -> str:
            x = obj["by_year"].get(yy)
            return f"`{x['total_weighted_net_1t_r']:+.1f}R` (`{x['return_pct']*100:+.1f}%`)" if x else "—"
        lines.append(
            f"| {yy} | {_yf(dom['single_sleeves_exact']['FSM09_BO_TRAIL'])} | {_yf(dom['single_sleeves_exact']['FSM01_TRAIL'])} | "
            f"{_yf(syn_a)} | {_yf(syn_b)} | {_yf(dom['independent_syntheses']['SYN_C_DUAL_FIX2R_50_50'])} | "
            f"{_yf(dom['single_sleeves_exact']['CTRL_SINGLE_SLOT_MERGE_TRAIL'])} |"
        )

    lines.extend([
        "",
        "### 1.3 国内品种与周期拆分（`SYN_A 双强宽吊灯` vs `SYN_B 双强25%×4`）",
        "",
        "| 品种 | `SYN_A` 笔数 / 1跳R / 2跳R | `SYN_B` 笔数 / 1跳R / 2跳R |",
        "| :--- | :---: | :---: |",
    ])
    for sym in meta["domestic_universe"]:
        sa = syn_a["by_symbol"].get(sym, {})
        sb = syn_b["by_symbol"].get(sym, {})
        lines.append(
            f"| `{sym}` | {sa.get('n_sleeve_trades', 0)} / `{sa.get('total_weighted_net_1t_r', 0.0):+.2f}` / `{sa.get('total_weighted_net_2t_r', 0.0):+.2f}` | "
            f"{sb.get('n_sleeve_trades', 0)} / `{sb.get('total_weighted_net_1t_r', 0.0):+.2f}` / `{sb.get('total_weighted_net_2t_r', 0.0):+.2f}` |"
        )
    lines.append("")
    for nm, obj in [("SYN_A 双强宽吊灯", syn_a), ("SYN_B 双强25%×4", syn_b)]:
        t60 = obj["by_timeframe"].get("60m", {"n_sleeve_trades": 0, "total_weighted_net_1t_r": 0.0, "total_weighted_net_2t_r": 0.0})
        t120 = obj["by_timeframe"].get("120m", {"n_sleeve_trades": 0, "total_weighted_net_1t_r": 0.0, "total_weighted_net_2t_r": 0.0})
        lines.append(
            f"- **{nm} 分周期**：`60m` {t60['n_sleeve_trades']} 笔（1跳 `{t60['total_weighted_net_1t_r']:+.1f}R` / 2跳 `{t60['total_weighted_net_2t_r']:+.1f}R`）｜"
            f"`120m` {t120['n_sleeve_trades']} 笔（1跳 `{t120['total_weighted_net_1t_r']:+.1f}R` / 2跳 `{t120['total_weighted_net_2t_r']:+.1f}R`）。"
        )

    # Part II: MT4 Zero-Shot Cross-Market
    def _append_mt4_section(title: str, mt4_blk: Mapping[str, Any]) -> None:
        lines.extend([
            "",
            f"## {title}",
            f"- 子线仲裁统计：`{mt4_blk['audit']['subbar_resolution_stats']}`｜封板/零波幅拦截：`{mt4_blk['audit']['singular_flat_blocked_bars']}` 棒｜不足10跳拦截：`{mt4_blk['audit']['sub10tick_atr_blocked_signals']}`。",
            "",
            "| 外盘策略 / 组合（零改参数直跑） | 笔数 (唯一键) | 主点差 / 压力点差净R | 年化 / 最大回撤HWM% (`Calmar` · 压力Calmar) | 九五缩尾 主 / 压 (R) | 真损率(穿损) | 黄金 `XAUUSD` 主/压 | 原油 `OILUSD` 主/压 | 正年份 |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        rows_m: list[tuple[str, Mapping[str, Any]]] = [
            ("双强独立分仓：50%破箱+50%青春（宽吊灯）", mt4_blk["independent_syntheses"]["MT4_SYN_A_DUAL_TRAIL_50_50"]),
            ("双强双工种分仓：25%×4（半宽吊灯+半两倍框）", mt4_blk["independent_syntheses"]["MT4_SYN_B_DUAL_MIX_25X4"]),
            ("双强独立分仓：50%破箱+50%青春（两倍框）", mt4_blk["independent_syntheses"]["MT4_SYN_C_DUAL_FIX2R_50_50"]),
            ("单席：拧绳箱体破箱（宽吊灯）", mt4_blk["single_sleeves_exact"]["FSM09_BO_TRAIL"]),
            ("单席：拧绳箱体破箱（半2R+半宽吊灯）", mt4_blk["independent_syntheses"]["MT4_FSM09_BO_SPLIT_50_50"]),
            ("单席：青春活力初生波（宽吊灯）", mt4_blk["single_sleeves_exact"]["FSM01_TRAIL"]),
            ("单席：青春活力初生波（半2R+半宽吊灯）", mt4_blk["independent_syntheses"]["MT4_FSM01_SPLIT_50_50"]),
            ("负面对照：两席硬并单槽（宽吊灯）", mt4_blk["single_sleeves_exact"]["CTRL_SINGLE_SLOT_MERGE_TRAIL"]),
            ("参考对照：零号蓄势顺排（宽吊灯）", mt4_blk["single_sleeves_exact"]["PRESET_A_TRAIL"]),
            ("参考对照：零号蓄势顺排（半2R+半宽吊灯）", mt4_blk["independent_syntheses"]["MT4_PRESET_A_SPLIT_50_50"]),
            ("参考对照：顺大河浅蹲（宽吊灯）", mt4_blk["single_sleeves_exact"]["PRESET_C_TRAIL"]),
            ("参考对照：顺大河浅蹲（半2R+半宽吊灯）", mt4_blk["independent_syntheses"]["MT4_PRESET_C_SPLIT_50_50"]),
        ]
        for cn, obj in rows_m:
            ac, cm, rb = obj["account_metrics_7"], obj["constitution_metrics_7"], obj["risk_bounds"]
            xau = obj["by_symbol"].get("XAUUSD", {})
            oil = obj["by_symbol"].get("OILUSD", {})
            lines.append(
                f"| **{cn}** | {rb['n_total_sleeve_trades']:,} ({rb['n_unique_entry_keys']:,}) | "
                f"**`{cm['total_weighted_net_1t_r']:+.1f}`** / `{cm['total_weighted_net_2t_r']:+.1f}` | "
                f"`{ac['cagr']*100:.1f}%` / `{ac['max_dd_hwm_pct']*100:.1f}%` (**`{_fmt_cal(ac['calmar_mar'])}`** · `{_fmt_cal(ac['calmar_mar_2t'])}`) | "
                f"`{cm['winsorized_top5pct_trades_net_1t_r']:+.1f}` / `{cm['winsorized_top5pct_trades_net_2t_r']:+.1f}` | "
                f"`{cm['true_full_stop_rate']*100:.1f}%` (`{cm['mean_stop_overshoot_r']:.3f}`) | "
                f"`{xau.get('total_weighted_net_1t_r', 0.0):+.1f}` / `{xau.get('total_weighted_net_2t_r', 0.0):+.1f}` | "
                f"`{oil.get('total_weighted_net_1t_r', 0.0):+.1f}` / `{oil.get('total_weighted_net_2t_r', 0.0):+.1f}` | "
                f"`{cm['n_positive_years']}/{cm['n_total_years']}` |"
            )

        lines.extend([
            "",
            "#### 外盘分年份拆分（2021–2024，主点差净R / 年化收益率%）",
            "",
            "| 年份 | 破箱宽吊灯 | 青春宽吊灯 | 双强宽吊灯 50/50 | 双强 25%×4 | 零号蓄势参考 |",
            "| :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        for yy in ("2021", "2022", "2023", "2024"):
            def _myf(obj: Mapping[str, Any]) -> str:
                x = obj["by_year"].get(yy)
                return f"`{x['total_weighted_net_1t_r']:+.1f}R` (`{x['return_pct']*100:+.1f}%`)" if x else "—"
            lines.append(
                f"| {yy} | {_myf(mt4_blk['single_sleeves_exact']['FSM09_BO_TRAIL'])} | "
                f"{_myf(mt4_blk['single_sleeves_exact']['FSM01_TRAIL'])} | "
                f"{_myf(mt4_blk['independent_syntheses']['MT4_SYN_A_DUAL_TRAIL_50_50'])} | "
                f"{_myf(mt4_blk['independent_syntheses']['MT4_SYN_B_DUAL_MIX_25X4'])} | "
                f"{_myf(mt4_blk['single_sleeves_exact']['PRESET_A_TRAIL'])} |"
            )

    _append_mt4_section("二、外盘 MT4 零改参数跨市场验真（主口径 `60m + 240m`，`XAUUSD + OILUSD`，2021–2024）", mt4_p)
    _append_mt4_section("三、外盘 MT4 同周期对照验真（精确同国内 `60m + 120m`，`XAUUSD + OILUSD`，2021–2024）", mt4_e)

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    t0 = time.perf_counter()
    dom_res = run_domestic_track()
    mt4_primary = run_mt4_track(MT4_PRIMARY_TFS, "primary_60m_240m")
    mt4_exact = run_mt4_track(MT4_EXACT_TFS, "exact_60m_120m")

    rss_raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_rss_mb = round((rss_raw / (1024.0 * 1024.0)) if sys.platform == "darwin" else (rss_raw / 1024.0), 2)
    elapsed_sec = round(float(time.perf_counter() - t0), 2)

    results = {
        "schema": "run285_dual_champion_sleeve_and_mt4_zeroshot_v1",
        "meta": {
            "run_id": "285",
            "date": "2026-12-08",
            "domestic_universe": list(CONSTITUTIONAL_ALL_15),
            "domestic_timeframes": list(DOM_TIMEFRAMES),
            "domestic_span": f"{DOM_START_DATE}..{DOM_END_DATE}",
            "mt4_symbols": list(MT4_SYMBOLS),
            "mt4_primary_timeframes": list(MT4_PRIMARY_TFS),
            "mt4_exact_timeframes": list(MT4_EXACT_TFS),
            "mt4_span": f"{MT4_START_DATE}..{MT4_END_DATE}",
            "cartridges_consumed": {"domestic_oot_2025": 0, "domestic_vault_2026": 0, "mt4_oot_2025": 0, "mt4_vault_2026": 0},
            "new_free_params": 0,
            "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        },
        "runtime": {"elapsed_sec": elapsed_sec, "peak_rss_mb": peak_rss_mb},
        "domestic_2016_2024": dom_res,
        "mt4_primary_60m_240m_2021_2024": mt4_primary,
        "mt4_exact_60m_120m_2021_2024": mt4_exact,
    }

    json_path = OUT_DIR / "run285_results.json"
    json_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    render_report(results, OUT_DIR / "report.md")
    print(
        f"[Run 285 OK] dom_segs={dom_res['audit']['segments_synthesized']}/{dom_res['audit']['segments_total']} "
        f"dom_subbar_inc={dom_res['audit']['subbar_incomplete_count']} "
        f"mt4_syms={mt4_primary['audit']['symbols_loaded']} "
        f"elapsed={elapsed_sec}s peak_rss={peak_rss_mb}MB -> {json_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
