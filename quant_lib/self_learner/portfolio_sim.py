"""Deterministic Portfolio Concurrency Risk Engine, Residual Risk Weights & Paired Attribution (v5.9.3).

Converts frozen single-instrument trade simulations (`Phase2TradeSimulation`) across `Core_28`
into a zero-look-ahead calendar-timeline portfolio with daily mark-to-market compounding:

1. Six Deterministic Institutional Concurrency & Throttle Rules (`C-08`, zero grid-search tuning):
   - Single active position per underlying symbol (`max_positions_per_symbol = 1`; blocks new entries
     across rollover segments while open, even after locking a positive profit floor).
   - Tiered Protected Residual Risk Weights (`C-08` ①–③):
     - Unprotected (`r_stop < +0.08R`): `1.00` unprotected weight & `1.00` sector/pair residual weight.
     - Breakeven protected (`+0.08R <= r_stop < +1.00R`): `0.00` unprotected weight, **`0.50`** sector/pair residual weight.
     - Deep profit-locked (`r_stop >= +1.00R`): `0.00` unprotected weight, **`0.35`** sector/pair residual weight.
   - Expanded 9 Correlated Industry Clusters (`<= 1.0` residual-weighted risk unit open concurrently per cluster).
   - Online Intra-Batch Causal 20-Trading-Day Rolling Sector Throttle (`C-08` ⑤, `tier1_share = 0.25`):
     updates deployed 20d sector units immediately upon each accepted trade within the same bar batch.
   - Sector Residual Concurrency Cap (`<= 2.0` residual-weighted units).
   - Dual Account-Wide Caps (`C-08` ④): Total Unprotected Risk Cap (`<= 5.0` units = `2.5%` stop-loss exposure)
     AND Total Nominal Gross Open Cap (`max_total_gross_units = 8.0` units).

2. Clean Statistical Attribution, Orthogonal Sortino & Dual Drawdown (`C-01, C-05, C-09`):
   - Same-direction `next_open` one-word limit-lock rejections (`blocked_limit_lock`) tracked & excluded (`C-05`).
   - Causal non-overlapping paired right-tail & block bootstrap evaluation (`C-01`).
   - Exact active-day undiluted Sortino (`Sortino_active == Sortino_all_days / sqrt(f)`), dual HWM vs Closed
     drawdown (`MaxDD_HWM_%`, `MaxDD_Closed_%`, `Ulcer_Index`), and Winsorized-Top-5% (`+1.90R` cap) net R (`C-09`).
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Any, Mapping, Sequence

import numpy as np

from .data_guard import (
    ARCHIVE_CORE_28,
    ARCHIVE_STRESS_PROBES_3,
    MT4_FORBIDDEN_TRAIN_SYMBOLS,
    DataBoundaryViolation,
    normalize_code,
)
from .exit_learner import (
    WINSOR_PHASE1_TP_CAP_R,
    WINSOR_TOP_PCT,
    Phase2TradeSimulation,
    compute_winsorized_top_pct_net_r,
    filter_causal_non_overlapping_episodes,
    normalize_underlying_symbol,
)
from .labels import deduplicate_event_clusters
from .scale_isomorphic_dedup import WaveClusterAssignment, assign_causal_wave_clusters, parse_timeframe_minutes
from .stats_gate import DOMESTIC_TRADING_DAY_SHIFT_SEC, infer_trading_day_shift_seconds

DEFAULT_CORRELATED_PAIRS: tuple[tuple[str, ...], ...] = (
    ("SHFE.au", "SHFE.ag"),
    ("SHFE.rb", "SHFE.hc"),
    ("DCE.i", "DCE.jm"),
    ("CFFEX.IF", "CFFEX.IC"),
    ("DCE.p", "CZCE.OI"),
    ("CZCE.TA", "DCE.eg", "CZCE.MA"),
    ("CZCE.FG", "CZCE.SA"),
    ("SHFE.cu", "SHFE.al"),
    ("SHFE.ni", "SHFE.sn"),
)


@dataclass(frozen=True)
class PortfolioRiskConfig:
    """Deterministic portfolio risk governance rules (`C-08` + `F-03`, fixed institutional discipline, zero tuning)."""

    name: str = "phase2_v593_res35_50_gross8_unprot5_sec2_pair1_roll20d_s22_25_m4_r50bps"
    enforce_concurrency_caps: bool = True
    max_positions_per_symbol: int = 1
    max_pair_risk_units: float = 1.0
    max_sector_risk_units: float = 2.0
    max_total_unprotected_units: float = 5.0
    max_total_gross_units: float = 8.0
    protected_tier1_stop_r: float = 0.08
    protected_tier2_stop_r: float = 1.00
    protected_tier1_residual_weight: float = 0.50
    protected_tier2_residual_weight: float = 0.35
    enable_rolling_sector_throttle: bool = True
    rolling_sector_window_days: int = 20
    rolling_sector_tier1_units: float = 6.0
    rolling_sector_tier2_units: float = 9.0
    rolling_sector_min_total_units: float = 4.0
    rolling_sector_tier1_share: float = 0.22
    rolling_sector_tier2_share: float = 0.25
    min_allocatable_unit: float = 0.25
    risk_per_unit_pct: float = 0.0050
    correlated_pairs: tuple[tuple[str, ...], ...] = DEFAULT_CORRELATED_PAIRS
    day_shift_seconds: int | None = None
    trading_days_per_year: float = 244.0
    enable_scale_isomorphic_dedup: bool = True
    isomorphic_scale_ratio_range: tuple[float, float] = (0.5, 2.0)
    isomorphic_time_window_mult: float = 2.0
    isomorphic_min_stop_ticks: float = 10.0
    max_wave_cluster_risk_units: float = 1.0


UNCONSTRAINED_G0_RISK_CONFIG = PortfolioRiskConfig(
    name="g0_unconstrained_r50bps",
    enforce_concurrency_caps=False,
    max_positions_per_symbol=1,
    max_pair_risk_units=999.0,
    max_sector_risk_units=999.0,
    max_total_unprotected_units=999.0,
    max_total_gross_units=999.0,
    enable_rolling_sector_throttle=False,
    enable_scale_isomorphic_dedup=False,
    min_allocatable_unit=0.25,
    risk_per_unit_pct=0.0050,
)

CONSTRAINED_PORTFOLIO_RISK_CONFIG = PortfolioRiskConfig(
    name="phase2_v593_res35_50_gross8_unprot5_sec2_pair1_roll20d_s22_25_m4_r50bps",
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
    enable_rolling_sector_throttle=True,
    rolling_sector_min_total_units=4.0,
    rolling_sector_tier1_share=0.22,
    rolling_sector_tier2_share=0.25,
    min_allocatable_unit=0.25,
    risk_per_unit_pct=0.0050,
)


@dataclass
class AcceptedPortfolioTrade:
    sim: Phase2TradeSimulation
    risk_units: float
    weighted_net_1t_r: float
    weighted_net_2t_r: float
    entry_trading_day: str
    exit_trading_day: str
    raw_cluster_id: int = 0
    raw_cluster_size: int = 1
    wave_cluster_id: int = 0
    raw_wave_cluster_size: int = 1


def _ts_to_trading_day_str(ts_sec: int, shift_sec: int = DOMESTIC_TRADING_DAY_SHIFT_SEC) -> str:
    day_id = (int(ts_sec) + int(shift_sec)) // 86400
    return (dt.date(1970, 1, 1) + dt.timedelta(days=int(day_id))).isoformat()


def _active_stop_r_at(pos: AcceptedPortfolioTrade, t_now: int) -> float:
    """Causal active stop in Directed Log-R units locked at completed parent bar close `ts_upd <= t_now`."""
    cur_sl_r = -1.0
    for ts_upd, sl_r_upd in pos.sim.stop_updates_ts_r:
        if int(ts_upd) <= int(t_now):
            cur_sl_r = max(cur_sl_r, float(sl_r_upd))
        else:
            break
    return cur_sl_r


def _is_position_cost_protected_at(
    pos: AcceptedPortfolioTrade,
    t_now: int,
    config: PortfolioRiskConfig | None = None,
) -> bool:
    """True iff `pos` has locked `r_stop >= +0.08R` (`protected_tier1_stop_r`) at `ts_upd <= t_now` (`C-08` ①)."""
    cur_sl_r = _active_stop_r_at(pos, t_now)
    tier1_r = float(config.protected_tier1_stop_r) if config is not None else 0.08
    return bool(cur_sl_r >= tier1_r - 1e-12)


def _unprotected_units_at(
    pos: AcceptedPortfolioTrade,
    t_now: int,
    config: PortfolioRiskConfig | None = None,
) -> float:
    return 0.0 if _is_position_cost_protected_at(pos, t_now, config) else float(pos.risk_units)


def _residual_risk_weight_at(
    pos: AcceptedPortfolioTrade,
    t_now: int,
    config: PortfolioRiskConfig | None = None,
) -> float:
    """Tiered sector/pair residual risk weight (`C-08` ①–③: `<0.08R -> 1.00`, `[0.08R, 1.00R) -> 0.50`, `>=1.00R -> 0.35`)."""
    cur_sl_r = _active_stop_r_at(pos, t_now)
    tier1_r = float(config.protected_tier1_stop_r) if config is not None else 0.08
    tier2_r = float(config.protected_tier2_stop_r) if config is not None else 1.00
    w1 = float(config.protected_tier1_residual_weight) if config is not None else 0.50
    w2 = float(config.protected_tier2_residual_weight) if config is not None else 0.35
    if cur_sl_r >= tier2_r - 1e-12:
        return w2
    if cur_sl_r >= tier1_r - 1e-12:
        return w1
    return 1.00


def _residual_units_at(
    pos: AcceptedPortfolioTrade,
    t_now: int,
    config: PortfolioRiskConfig | None = None,
) -> float:
    return float(pos.risk_units) * _residual_risk_weight_at(pos, t_now, config)


def compute_active_and_diluted_sortino(
    daily_rets: Sequence[float] | np.ndarray,
    day_has_exposure: Sequence[bool] | np.ndarray | None = None,
    *,
    trading_days_per_year: float = 244.0,
) -> dict[str, float]:
    """Orthogonal active-position-day vs all-calendar-day annualized Sortino (`C-09`).

    Satisfies the exact algebraic identity `sortino_active_ann == sortino_all_days_diluted / sqrt(f)`
    whenever zero-exposure days (`~day_has_exposure`) carry `0.0` daily return (`f = N_active / N_all`).
    """
    rets = np.asarray(daily_rets, dtype=np.float64)
    n_days = int(rets.size)
    if n_days == 0:
        return {
            "sortino_active_ann": 0.0,
            "sortino_all_days_diluted": 0.0,
            "active_position_day_fraction": 0.0,
            "n_active_days": 0,
            "n_total_days": 0,
        }
    if day_has_exposure is None:
        exp_mask = np.abs(rets) > 0.0
    else:
        exp_mask = np.asarray(day_has_exposure, dtype=bool)
        if exp_mask.shape[0] != n_days:
            raise ValueError(f"day_has_exposure length {exp_mask.shape[0]} != daily_rets length {n_days}")

    n_act = int(np.sum(exp_mask))
    f_act = float(n_act / max(1, n_days))
    ann_mult = float(np.sqrt(float(trading_days_per_year)))

    dd_all = float(np.sqrt(np.mean(np.minimum(0.0, rets) ** 2)))
    sortino_all = float(np.mean(rets) / dd_all * ann_mult) if dd_all > 1e-12 else 0.0

    act_rets = rets[exp_mask] if n_act > 0 else rets
    dd_act = float(np.sqrt(np.mean(np.minimum(0.0, act_rets) ** 2))) if act_rets.size > 0 else 0.0
    sortino_act = float(np.mean(act_rets) / dd_act * ann_mult) if dd_act > 1e-12 else 0.0

    return {
        "sortino_active_ann": sortino_act,
        "sortino_all_days_diluted": sortino_all,
        "active_position_day_fraction": f_act,
        "n_active_days": n_act,
        "n_total_days": n_days,
    }


def extract_trading_calendar_days(
    close_timestamps_list: Sequence[np.ndarray],
    *,
    start_date: str,
    end_date: str,
    day_shift_seconds: int | None = None,
    codes: Sequence[str] | None = None,
) -> list[str]:
    """Extract sorted active market trading days in `[start_date, end_date]` from bar close timestamps."""
    shift_sec = (
        int(day_shift_seconds)
        if day_shift_seconds is not None
        else (infer_trading_day_shift_seconds(codes) if codes else DOMESTIC_TRADING_DAY_SHIFT_SEC)
    )
    day_ids: set[int] = set()
    for arr in close_timestamps_list:
        if arr.size > 0:
            shifted = (np.asarray(arr, dtype=np.int64) + shift_sec) // 86400
            day_ids.update(int(x) for x in np.unique(shifted).tolist())
    out: list[str] = []
    epoch_d = dt.date(1970, 1, 1)
    for did in sorted(day_ids):
        ds = (epoch_d + dt.timedelta(days=did)).isoformat()
        if start_date <= ds <= end_date:
            out.append(ds)
    return out


def run_portfolio_simulation(
    candidate_trades: Sequence[Phase2TradeSimulation],
    *,
    config: PortfolioRiskConfig = CONSTRAINED_PORTFOLIO_RISK_CONFIG,
    trading_calendar_days: Sequence[str] | None = None,
    eval_start_date: str = "2020-01-01",
    eval_end_date: str = "2024-12-31",
    cluster_window_sec: int = 28800,
    universe_symbols: Sequence[str] = ARCHIVE_CORE_28,
    allow_probe_symbols: bool = False,
    include_accepted_ledger: bool = False,
    include_daily_series: bool = False,
) -> dict[str, Any]:
    """Simulate deterministic calendar-timeline portfolio execution & compute 7+7 account/Constitution metrics."""
    def _u_sym(t_obj: Phase2TradeSimulation) -> str:
        return normalize_underlying_symbol(t_obj.contract_code or t_obj.symbol)

    forbidden_probes = {normalize_code(s) for s in ARCHIVE_STRESS_PROBES_3} | set(MT4_FORBIDDEN_TRAIN_SYMBOLS)
    if not allow_probe_symbols:
        leaked_probes = sorted({_u_sym(t) for t in candidate_trades} & forbidden_probes)
        if leaked_probes:
            raise DataBoundaryViolation(
                f"Forbidden probe/blacklisted symbols {leaked_probes} detected in Core_28 portfolio simulation!"
            )

    inferred_codes = [_u_sym(t) for t in candidate_trades] or list(universe_symbols)
    shift_sec = (
        int(config.day_shift_seconds)
        if config.day_shift_seconds is not None
        else infer_trading_day_shift_seconds(inferred_codes)
    )

    pair_lookup: dict[str, str] = {}
    for idx_p, pair_syms in enumerate(config.correlated_pairs):
        pkey = f"cluster_{idx_p}_{'_'.join(sorted(normalize_underlying_symbol(x) for x in pair_syms))}"
        for s in pair_syms:
            pair_lookup[normalize_underlying_symbol(s)] = pkey

    in_window_all = [
        t
        for t in candidate_trades
        if not t.unsettled_at_cutoff
        and eval_start_date <= _ts_to_trading_day_str(t.entry_ts, shift_sec) <= eval_end_date
    ]
    n_blocked_limit_lock = sum(
        1 for t in in_window_all if (t.blocked_limit_lock or t.exit_reason == "blocked_limit_lock")
    )

    # Filter settled fillable candidates inside `[eval_start_date, eval_end_date]` in deterministic chronological order
    valid_cands = sorted(
        [
            t
            for t in in_window_all
            if not (t.blocked_limit_lock or t.exit_reason == "blocked_limit_lock")
        ],
        key=lambda x: (int(x.decision_close_ts), int(x.entry_ts), _u_sym(x), int(x.direction)),
    )

    # P-3: Tag `raw_cluster_id` and `raw_cluster_size` on the RAW candidate stream BEFORE concurrency filtering!
    raw_cid_by_obj_id: dict[int, int] = {}
    raw_csize_by_cid: dict[int, int] = {}
    if valid_cands:
        raw_ts = np.array([int(t.decision_close_ts) for t in valid_cands], dtype=np.int64)
        raw_dir = np.array([int(t.direction) for t in valid_cands], dtype=np.int8)
        raw_cids = deduplicate_event_clusters(raw_ts, raw_dir, cluster_window_sec=int(cluster_window_sec))
        u_rc, cnt_rc = np.unique(raw_cids, return_counts=True)
        raw_csize_by_cid = {int(cid): int(cnt) for cid, cnt in zip(u_rc.tolist(), cnt_rc.tolist())}
        for t_obj, cid_val in zip(valid_cands, raw_cids.tolist()):
            raw_cid_by_obj_id[id(t_obj)] = int(cid_val)

    # Causal Cross-Timeframe Scale-Isomorphic Physical Wave Cluster assignment (zero look-ahead)
    wave_assign_by_obj_id: dict[int, WaveClusterAssignment] = {}
    raw_wave_csize_by_wcid: dict[int, int] = defaultdict(int)
    if valid_cands:
        wave_assigns = assign_causal_wave_clusters(
            valid_cands,
            scale_ratio_range=config.isomorphic_scale_ratio_range,
            time_window_mult=float(config.isomorphic_time_window_mult),
            min_stop_ticks=float(config.isomorphic_min_stop_ticks),
        )
        for t_obj, w_asg in zip(valid_cands, wave_assigns):
            wave_assign_by_obj_id[id(t_obj)] = w_asg
            raw_wave_csize_by_wcid[int(w_asg.wave_cluster_id)] += 1

    # Build trading-day index grid upfront for causal 20-trading-day rolling sector throttle (P-2)
    if trading_calendar_days is not None and len(trading_calendar_days) > 0:
        base_cal_days = sorted({d for d in trading_calendar_days if eval_start_date <= d <= eval_end_date})
    else:
        d0 = dt.date.fromisoformat(eval_start_date[:10])
        d1 = dt.date.fromisoformat(eval_end_date[:10])
        base_cal_days = [
            (d0 + dt.timedelta(days=k)).isoformat()
            for k in range((d1 - d0).days + 1)
            if (d0 + dt.timedelta(days=k)).weekday() < 5
        ]
    cand_entry_days = {_ts_to_trading_day_str(t.entry_ts, shift_sec) for t in valid_cands}
    throttle_cal_days = sorted(set(base_cal_days) | cand_entry_days)
    throttle_day_to_idx = {d: i for i, d in enumerate(throttle_cal_days)}

    by_entry_ts: dict[int, list[Phase2TradeSimulation]] = defaultdict(list)
    for t in valid_cands:
        by_entry_ts[int(t.entry_ts)].append(t)

    open_positions: list[AcceptedPortfolioTrade] = []
    accepted: list[AcceptedPortfolioTrade] = []
    accepted_day_units_log: list[tuple[int, str, float]] = []  # (throttle_day_idx, sector, risk_units) strictly < t_now

    block_counts = {
        "blocked_limit_lock": int(n_blocked_limit_lock),
        "scale_isomorphic_wave_dedup": 0,
        "same_symbol_open": 0,
        "correlated_pair_cap": 0,
        "sector_concurrency_cap": 0,
        "total_unprotected_cap": 0,
        "total_gross_cap": 0,
    }
    wave_cluster_deployed_units: dict[int, float] = defaultdict(float)
    peak_same_symbol_concurrent_units = 0.0
    throttle_counts = {
        "rolling_20d_tier1_050x": 0,
        "rolling_20d_tier2_025x": 0,
        "cost_protected_open_slot_recognitions": 0,
    }
    peak_open_total_units = 0.0
    peak_open_unprotected_units = 0.0
    peak_open_by_sector: dict[str, float] = defaultdict(float)
    peak_open_residual_by_sector: dict[str, float] = defaultdict(float)
    peak_open_unprotected_by_sector: dict[str, float] = defaultdict(float)
    peak_open_by_pair: dict[str, float] = defaultdict(float)

    for t_now in sorted(by_entry_ts.keys()):
        # 1) Release positions that have already exited on or before `t_now` (using exact 5m sub-bar / gap actual_exit_ts!)
        open_positions = [p for p in open_positions if int(p.sim.actual_exit_ts) > t_now]

        def _batch_sort_key(x: Phase2TradeSimulation) -> tuple[str, int, int, float, float]:
            tf_m = parse_timeframe_minutes(getattr(x, "timeframe", ""))
            st_t = getattr(x, "initial_stop_ticks", None)
            stop_ok = 0 if (st_t is None or float(st_t) >= float(config.isomorphic_min_stop_ticks) - 1e-12) else 1
            tight = float(st_t) if st_t is not None else float(x.initial_risk_sigma)
            return (_u_sym(x), stop_ok, tf_m if tf_m > 0 else 10**9, tight, -float(x.entry_edge_score))

        batch = sorted(by_entry_ts[t_now], key=_batch_sort_key)
        open_syms = {_u_sym(p.sim) for p in open_positions}

        # 2) Causal Cross-Timeframe Scale-Isomorphic Wave Dedup + Per-Symbol Single Active Position Lock (C-01)
        step1_cands: list[Phase2TradeSimulation] = []
        seen_batch_sym: set[str] = set()
        for cand in batch:
            w_asg = wave_assign_by_obj_id.get(id(cand))
            if config.enable_scale_isomorphic_dedup and w_asg is not None:
                rem_w = float(config.max_wave_cluster_risk_units) - wave_cluster_deployed_units[w_asg.wave_cluster_id]
                if (not w_asg.is_cluster_primary) or rem_w < float(config.min_allocatable_unit) - 1e-12:
                    block_counts["scale_isomorphic_wave_dedup"] += 1
                    continue
            ns = _u_sym(cand)
            if ns in open_syms or ns in seen_batch_sym:
                block_counts["same_symbol_open"] += 1
                continue
            seen_batch_sym.add(ns)
            step1_cands.append(cand)

        if not step1_cands:
            continue

        entry_day_now = _ts_to_trading_day_str(t_now, shift_sec)
        di_now = throttle_day_to_idx[entry_day_now]

        if not config.enforce_concurrency_caps:
            for cand in step1_cands:
                rcid = raw_cid_by_obj_id.get(id(cand), 0)
                w_asg = wave_assign_by_obj_id.get(id(cand))
                wcid = int(w_asg.wave_cluster_id) if w_asg is not None else 0
                u_g0 = (
                    min(1.0, max(0.0, float(config.max_wave_cluster_risk_units) - wave_cluster_deployed_units[wcid]))
                    if (config.enable_scale_isomorphic_dedup and wcid > 0)
                    else 1.0
                )
                if u_g0 < float(config.min_allocatable_unit) - 1e-12:
                    block_counts["scale_isomorphic_wave_dedup"] += 1
                    continue
                acc = AcceptedPortfolioTrade(
                    sim=cand,
                    risk_units=u_g0,
                    weighted_net_1t_r=u_g0 * float(cand.net_1t_r),
                    weighted_net_2t_r=u_g0 * float(cand.net_2t_r),
                    entry_trading_day=entry_day_now,
                    exit_trading_day=_ts_to_trading_day_str(cand.actual_exit_ts, shift_sec),
                    raw_cluster_id=rcid,
                    raw_cluster_size=raw_csize_by_cid.get(rcid, 1),
                    wave_cluster_id=wcid,
                    raw_wave_cluster_size=int(raw_wave_csize_by_wcid.get(wcid, 1)),
                )
                open_positions.append(acc)
                accepted.append(acc)
                if wcid > 0:
                    wave_cluster_deployed_units[wcid] += u_g0
                accepted_day_units_log.append((di_now, cand.sector, u_g0))
        else:
            for p_chk in open_positions:
                if _is_position_cost_protected_at(p_chk, t_now, config):
                    throttle_counts["cost_protected_open_slot_recognitions"] += 1

            # 3) Correlated-cluster residual-weighted cap (`<= max_pair_risk_units = 1.0`, C-08 ②–③)
            open_pair_res: dict[str, float] = defaultdict(float)
            for p in open_positions:
                pk = pair_lookup.get(_u_sym(p.sim))
                if pk is not None:
                    open_pair_res[pk] += _residual_units_at(p, t_now, config)

            by_pair_batch: dict[str, list[Phase2TradeSimulation]] = defaultdict(list)
            non_pair_batch: list[tuple[Phase2TradeSimulation, float]] = []
            for cand in step1_cands:
                pk = pair_lookup.get(_u_sym(cand))
                if pk is None:
                    non_pair_batch.append((cand, 1.0))
                else:
                    by_pair_batch[pk].append(cand)

            min_u = float(config.min_allocatable_unit)
            step2_sized: list[tuple[Phase2TradeSimulation, float]] = list(non_pair_batch)
            for pk, plist in sorted(by_pair_batch.items()):
                rem_p = max(0.0, float(config.max_pair_risk_units) - open_pair_res[pk])
                if rem_p < min_u - 1e-12:
                    block_counts["correlated_pair_cap"] += len(plist)
                    continue
                each_u = min(1.0, rem_p / float(len(plist)))
                if each_u < min_u - 1e-12:
                    ranked = sorted(plist, key=lambda x: (-float(x.entry_edge_score), _u_sym(x)))
                    step2_sized.append((ranked[0], min(1.0, rem_p)))
                    block_counts["correlated_pair_cap"] += len(ranked) - 1
                else:
                    for c_p in plist:
                        step2_sized.append((c_p, each_u))

            # 4) Live open residual / unprotected / gross exposures + Online Intra-Batch 20d Rolling Throttle (C-08 ①–⑤)
            open_sec_res: dict[str, float] = defaultdict(float)
            for p in open_positions:
                open_sec_res[p.sim.sector] += _residual_units_at(p, t_now, config)
            open_unprot_tot = sum(_unprotected_units_at(p, t_now, config) for p in open_positions)
            open_gross_tot = sum(float(p.risk_units) for p in open_positions)

            win_lo = di_now - max(1, int(config.rolling_sector_window_days)) + 1
            sec_20d_u: dict[str, float] = defaultdict(float)
            tot_20d_u = 0.0
            if config.enable_rolling_sector_throttle:
                for d_log, sec_log, u_log in accepted_day_units_log:
                    if win_lo <= d_log <= di_now:
                        sec_20d_u[sec_log] += u_log
                        tot_20d_u += u_log

            ordered_cands = sorted(
                step2_sized,
                key=lambda pair: (-float(pair[0].entry_edge_score), _u_sym(pair[0])),
            )
            batch_accepted: list[tuple[Phase2TradeSimulation, float]] = []
            for cand, u_pair_req in ordered_cands:
                # 4a) Online 20-day rolling sector throttle reading live `sec_20d_u` updated by prior intra-batch accepts (`F-03`)!
                tier_hit = 0
                if config.enable_rolling_sector_throttle:
                    u_s20 = sec_20d_u[cand.sector]
                    s_share20 = (u_s20 / tot_20d_u) if tot_20d_u > 1e-12 else 0.0
                    has_min_tot = tot_20d_u >= float(config.rolling_sector_min_total_units) - 1e-12
                    if (
                        u_s20 >= float(config.rolling_sector_tier2_units) - 1e-12
                        or (has_min_tot and s_share20 > float(config.rolling_sector_tier2_share) + 1e-12)
                    ):
                        cap_20d = max(min_u, 0.25)
                        tier_hit = 2
                    elif (
                        u_s20 >= float(config.rolling_sector_tier1_units) - 1e-12
                        or (has_min_tot and s_share20 > float(config.rolling_sector_tier1_share) + 1e-12)
                    ):
                        cap_20d = 0.50
                        tier_hit = 1
                    else:
                        cap_20d = 1.0
                else:
                    cap_20d = 1.0
                u_req = min(float(u_pair_req), cap_20d)
                w_asg_c = wave_assign_by_obj_id.get(id(cand))
                wcid_c = int(w_asg_c.wave_cluster_id) if w_asg_c is not None else 0
                if config.enable_scale_isomorphic_dedup and wcid_c > 0:
                    rem_wave = max(0.0, float(config.max_wave_cluster_risk_units) - wave_cluster_deployed_units[wcid_c])
                    if rem_wave < min_u - 1e-12:
                        block_counts["scale_isomorphic_wave_dedup"] += 1
                        continue
                    u_req = min(u_req, rem_wave)

                # 4b) Sector residual-weighted concurrency cap (`<= max_sector_risk_units = 2.0u`)
                rem_sec = max(0.0, float(config.max_sector_risk_units) - open_sec_res[cand.sector])
                if rem_sec < min_u - 1e-12:
                    block_counts["sector_concurrency_cap"] += 1
                    continue
                u_req = min(u_req, rem_sec)

                # 4c) Account-wide total unprotected cap (`<= max_total_unprotected_units = 5.0u`)
                rem_unp = max(0.0, float(config.max_total_unprotected_units) - open_unprot_tot)
                if rem_unp < min_u - 1e-12:
                    block_counts["total_unprotected_cap"] += 1
                    continue
                u_req = min(u_req, rem_unp)

                # 4d) Account-wide total nominal gross cap (`<= max_total_gross_units = 8.0u`, C-08 ④)
                rem_grs = max(0.0, float(config.max_total_gross_units) - open_gross_tot)
                if rem_grs < min_u - 1e-12:
                    block_counts["total_gross_cap"] += 1
                    continue
                u_fin = min(u_req, rem_grs)
                if u_fin < min_u - 1e-12:
                    block_counts["total_gross_cap"] += 1
                    continue

                if tier_hit == 2:
                    throttle_counts["rolling_20d_tier2_025x"] += 1
                elif tier_hit == 1:
                    throttle_counts["rolling_20d_tier1_050x"] += 1

                # Immediately update online intra-batch 20d sector & live concurrency state (C-08 ⑤)!
                open_sec_res[cand.sector] += u_fin
                open_unprot_tot += u_fin
                open_gross_tot += u_fin
                if config.enable_rolling_sector_throttle:
                    sec_20d_u[cand.sector] += u_fin
                    tot_20d_u += u_fin
                batch_accepted.append((cand, u_fin))

            for c_acc, u_fin in sorted(batch_accepted, key=lambda pair: _u_sym(pair[0])):
                rcid = raw_cid_by_obj_id.get(id(c_acc), 0)
                w_asg = wave_assign_by_obj_id.get(id(c_acc))
                wcid = int(w_asg.wave_cluster_id) if w_asg is not None else 0
                acc = AcceptedPortfolioTrade(
                    sim=c_acc,
                    risk_units=float(u_fin),
                    weighted_net_1t_r=float(u_fin) * float(c_acc.net_1t_r),
                    weighted_net_2t_r=float(u_fin) * float(c_acc.net_2t_r),
                    entry_trading_day=entry_day_now,
                    exit_trading_day=_ts_to_trading_day_str(c_acc.actual_exit_ts, shift_sec),
                    raw_cluster_id=rcid,
                    raw_cluster_size=raw_csize_by_cid.get(rcid, 1),
                    wave_cluster_id=wcid,
                    raw_wave_cluster_size=int(raw_wave_csize_by_wcid.get(wcid, 1)),
                )
                open_positions.append(acc)
                accepted.append(acc)
                if wcid > 0:
                    wave_cluster_deployed_units[wcid] += float(u_fin)
                accepted_day_units_log.append((di_now, c_acc.sector, float(u_fin)))

        # Invariant assertions & peak concurrency tracking (gross, residual-weighted, & unprotected!)
        tot_u_now = sum(p.risk_units for p in open_positions)
        unprot_u_now = sum(_unprotected_units_at(p, t_now, config) for p in open_positions)
        peak_open_total_units = max(peak_open_total_units, tot_u_now)
        peak_open_unprotected_units = max(peak_open_unprotected_units, unprot_u_now)
        if config.enforce_concurrency_caps:
            if unprot_u_now > float(config.max_total_unprotected_units) + 1e-9:
                raise AssertionError(
                    f"Account total unprotected cap violated at t={t_now}: {unprot_u_now} > {config.max_total_unprotected_units}"
                )
            if tot_u_now > float(config.max_total_gross_units) + 1e-9:
                raise AssertionError(
                    f"Account total gross cap violated at t={t_now}: {tot_u_now} > {config.max_total_gross_units}"
                )

        sec_now: dict[str, float] = defaultdict(float)
        sec_res_now: dict[str, float] = defaultdict(float)
        sec_unprot_now: dict[str, float] = defaultdict(float)
        pair_res_now: dict[str, float] = defaultdict(float)
        sym_open_now: dict[str, float] = defaultdict(float)
        for p in open_positions:
            u_unp = _unprotected_units_at(p, t_now, config)
            u_res = _residual_units_at(p, t_now, config)
            sym_open_now[_u_sym(p.sim)] += p.risk_units
            sec_now[p.sim.sector] += p.risk_units
            sec_res_now[p.sim.sector] += u_res
            sec_unprot_now[p.sim.sector] += u_unp
            pk = pair_lookup.get(_u_sym(p.sim))
            if pk is not None:
                pair_res_now[pk] += u_res
        for sym_k, sym_u in sym_open_now.items():
            peak_same_symbol_concurrent_units = max(peak_same_symbol_concurrent_units, sym_u)
            if sym_u > 1.0 + 1e-9:
                raise AssertionError(f"Same-symbol net risk cap violated on {sym_k} at t={t_now}: {sym_u} > 1.0")
        if config.enable_scale_isomorphic_dedup and wave_cluster_deployed_units:
            max_wc_now = max(wave_cluster_deployed_units.values())
            if max_wc_now > float(config.max_wave_cluster_risk_units) + 1e-9:
                raise AssertionError(
                    f"Physical wave cluster risk cap violated at t={t_now}: {max_wc_now} > {config.max_wave_cluster_risk_units}"
                )

        for sk, sv in sec_now.items():
            peak_open_by_sector[sk] = max(peak_open_by_sector[sk], sv)
        for sk, sv_r in sec_res_now.items():
            peak_open_residual_by_sector[sk] = max(peak_open_residual_by_sector[sk], sv_r)
            if config.enforce_concurrency_caps and sv_r > float(config.max_sector_risk_units) + 1e-9:
                raise AssertionError(f"Sector residual concurrency cap violated on {sk}: {sv_r} > {config.max_sector_risk_units}")
        for sk, sv_u in sec_unprot_now.items():
            peak_open_unprotected_by_sector[sk] = max(peak_open_unprotected_by_sector[sk], sv_u)
        for pk, pv_r in pair_res_now.items():
            peak_open_by_pair[pk] = max(peak_open_by_pair[pk], pv_r)
            if config.enforce_concurrency_caps and pv_r > float(config.max_pair_risk_units) + 1e-9:
                raise AssertionError(f"Correlated cluster residual cap violated on {pk}: {pv_r} > {config.max_pair_risk_units}")

    # 7) Daily Mark-to-Market Compounding Equity Curve + Realized Closed-Trade Equity Curve (C-09)
    cal_days = list(base_cal_days)
    extra_days: set[str] = set()
    for acc in accepted:
        if eval_start_date <= acc.entry_trading_day <= eval_end_date:
            extra_days.add(acc.entry_trading_day)
        if eval_start_date <= acc.exit_trading_day <= eval_end_date:
            extra_days.add(acc.exit_trading_day)
        for ts_b, _ in acc.sim.bar_close_mtm_r:
            bd = _ts_to_trading_day_str(ts_b, shift_sec)
            if eval_start_date <= bd <= eval_end_date:
                extra_days.add(bd)
    cal_days = sorted(set(cal_days) | extra_days)
    day_to_idx = {d: i for i, d in enumerate(cal_days)}
    n_days = len(cal_days)

    entries_on_day: dict[int, list[int]] = defaultdict(list)
    exits_on_day: dict[int, list[tuple[int, float]]] = defaultdict(list)
    trade_day_r_deltas: list[dict[int, float]] = []
    day_has_exposure = np.zeros(n_days, dtype=bool)

    for t_i, acc in enumerate(accepted):
        in_idx = day_to_idx[acc.entry_trading_day]
        is_settled_in_win = acc.exit_trading_day in day_to_idx
        out_idx = max(in_idx, day_to_idx[acc.exit_trading_day]) if is_settled_in_win else max(in_idx, n_days - 1)
        entries_on_day[in_idx].append(t_i)
        day_has_exposure[in_idx : out_idx + 1] = True

        day_cum_r: dict[int, float] = {}
        for ts_b, mtm_r in acc.sim.bar_close_mtm_r:
            bd = _ts_to_trading_day_str(ts_b, shift_sec)
            if bd in day_to_idx:
                di = day_to_idx[bd]
                if in_idx <= di <= out_idx:
                    day_cum_r[di] = float(mtm_r)
        if is_settled_in_win:
            day_cum_r[out_idx] = float(acc.sim.net_1t_r)
            exits_on_day[out_idx].append((t_i, float(acc.sim.net_1t_r)))

        deltas: dict[int, float] = {}
        prev_r = 0.0
        for di in range(in_idx, out_idx + 1):
            cur_r = day_cum_r.get(di, prev_r)
            dr = cur_r - prev_r
            if abs(dr) > 0.0:
                deltas[di] = dr
            prev_r = cur_r
        trade_day_r_deltas.append(deltas)

    trade_dollar_1r = np.zeros(len(accepted), dtype=np.float64)
    trade_dollar_1r_2t = np.zeros(len(accepted), dtype=np.float64)
    day_active_deltas: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for t_i, dmap in enumerate(trade_day_r_deltas):
        for di, dr in dmap.items():
            day_active_deltas[di].append((t_i, dr))

    equity_curve = np.ones(n_days, dtype=np.float64)
    equity_curve_2t = np.ones(n_days, dtype=np.float64)
    closed_equity_curve = np.ones(n_days, dtype=np.float64)
    daily_rets = np.zeros(n_days, dtype=np.float64)
    daily_rets_2t = np.zeros(n_days, dtype=np.float64)
    closed_daily_rets = np.zeros(n_days, dtype=np.float64)
    daily_r_additive = np.zeros(n_days, dtype=np.float64)
    daily_r_additive_2t = np.zeros(n_days, dtype=np.float64)
    eq_prev = 1.0
    eq_2t_prev = 1.0
    eq_closed_prev = 1.0
    for di in range(n_days):
        for t_i in entries_on_day.get(di, []):
            trade_dollar_1r[t_i] = accepted[t_i].risk_units * float(config.risk_per_unit_pct) * max(eq_prev, 1e-6)
            trade_dollar_1r_2t[t_i] = accepted[t_i].risk_units * float(config.risk_per_unit_pct) * max(eq_2t_prev, 1e-6)
        pnl_day = 0.0
        pnl_day_2t = 0.0
        r_add_day = 0.0
        r_add_day_2t = 0.0
        for t_i, dr in day_active_deltas.get(di, []):
            pnl_day += trade_dollar_1r[t_i] * dr
            pnl_day_2t += trade_dollar_1r_2t[t_i] * dr
            r_add_day += accepted[t_i].risk_units * dr
            r_add_day_2t += accepted[t_i].risk_units * dr
        pnl_closed_day = 0.0
        for t_i, settled_r in exits_on_day.get(di, []):
            pnl_closed_day += trade_dollar_1r[t_i] * settled_r
            extra_2t_r = float(accepted[t_i].sim.net_2t_r) - float(accepted[t_i].sim.net_1t_r)
            pnl_day_2t += trade_dollar_1r_2t[t_i] * extra_2t_r
            r_add_day_2t += accepted[t_i].risk_units * extra_2t_r

        eq_now = max(1e-8, eq_prev + pnl_day)
        eq_2t_now = max(1e-8, eq_2t_prev + pnl_day_2t)
        eq_closed_now = max(1e-8, eq_closed_prev + pnl_closed_day)
        equity_curve[di] = eq_now
        equity_curve_2t[di] = eq_2t_now
        closed_equity_curve[di] = eq_closed_now
        daily_rets[di] = (eq_now - eq_prev) / max(eq_prev, 1e-8)
        daily_rets_2t[di] = (eq_2t_now - eq_2t_prev) / max(eq_2t_prev, 1e-8)
        closed_daily_rets[di] = (eq_closed_now - eq_closed_prev) / max(eq_closed_prev, 1e-8)
        daily_r_additive[di] = r_add_day
        daily_r_additive_2t[di] = r_add_day_2t
        eq_prev = eq_now
        eq_2t_prev = eq_2t_now
        eq_closed_prev = eq_closed_now

    # 8) Compute v5.9.2 Account Metrics (Dual Drawdown HWM vs Closed, Ulcer Index, & Orthogonal Active-Day Sortino C-09)
    d_start_dt = dt.date.fromisoformat(eval_start_date[:10])
    d_end_dt = dt.date.fromisoformat(eval_end_date[:10])
    span_years = max((d_end_dt - d_start_dt).days + 1, 1) / 365.25
    final_eq = float(equity_curve[-1]) if n_days > 0 else 1.0
    cagr = float(final_eq ** (1.0 / span_years) - 1.0)

    peaks_eq = np.maximum.accumulate(np.concatenate([[1.0], equity_curve]))[1:]
    dd_pct_series = np.maximum(0.0, (peaks_eq - equity_curve) / np.maximum(peaks_eq, 1e-12))
    max_dd_pct = float(np.max(dd_pct_series)) if n_days > 0 else 0.0
    ulcer_index = float(np.sqrt(np.mean(dd_pct_series ** 2))) if n_days > 0 else 0.0
    calmar_mar = float(cagr / max_dd_pct) if max_dd_pct > 1e-12 else None

    peaks_closed_eq = np.maximum.accumulate(np.concatenate([[1.0], closed_equity_curve]))[1:]
    dd_closed_series = np.maximum(0.0, (peaks_closed_eq - closed_equity_curve) / np.maximum(peaks_closed_eq, 1e-12))
    max_dd_closed_pct = float(np.max(dd_closed_series)) if n_days > 0 else 0.0
    calmar_closed = float(cagr / max_dd_closed_pct) if max_dd_closed_pct > 1e-12 else None

    longest_dd_days = 0
    if n_days > 0:
        hwm = 1.0
        hwm_date = d_start_dt
        for di, ds in enumerate(cal_days):
            cur_d = dt.date.fromisoformat(ds)
            if equity_curve[di] >= hwm - 1e-12:
                hwm = float(equity_curve[di])
                hwm_date = cur_d
            else:
                longest_dd_days = max(longest_dd_days, (cur_d - hwm_date).days)

    if n_days >= 2 and float(np.std(daily_rets, ddof=1)) > 1e-12:
        sharpe_ann = float(np.mean(daily_rets) / np.std(daily_rets, ddof=1) * np.sqrt(config.trading_days_per_year))
    else:
        sharpe_ann = 0.0

    sortino_diag = compute_active_and_diluted_sortino(
        daily_rets,
        day_has_exposure,
        trading_days_per_year=float(config.trading_days_per_year),
    )
    n_active_days = int(sortino_diag["n_active_days"])
    active_day_fraction = float(sortino_diag["active_position_day_fraction"])
    sortino_ann = float(sortino_diag["sortino_active_ann"])
    sortino_all_days_diluted = float(sortino_diag["sortino_all_days_diluted"])

    month_eq_end: dict[str, float] = {}
    for di, ds in enumerate(cal_days):
        month_eq_end[ds[:7]] = float(equity_curve[di])
    all_months: list[str] = []
    ym_cur = dt.date(d_start_dt.year, d_start_dt.month, 1)
    ym_end = dt.date(d_end_dt.year, d_end_dt.month, 1)
    while ym_cur <= ym_end:
        all_months.append(f"{ym_cur.year:04d}-{ym_cur.month:02d}")
        if ym_cur.month == 12:
            ym_cur = dt.date(ym_cur.year + 1, 1, 1)
        else:
            ym_cur = dt.date(ym_cur.year, ym_cur.month + 1, 1)

    monthly_rets: dict[str, float] = {}
    prev_m_eq = 1.0
    for ym in all_months:
        cur_m_eq = month_eq_end.get(ym, prev_m_eq)
        monthly_rets[ym] = (cur_m_eq - prev_m_eq) / max(prev_m_eq, 1e-12)
        prev_m_eq = cur_m_eq
    m_vals = list(monthly_rets.values())
    active_m_vals = [v for v in m_vals if abs(v) > 1e-12]
    monthly_wr_all = float(sum(1 for v in m_vals if v > 0.0) / max(1, len(m_vals)))
    monthly_wr_active = float(sum(1 for v in active_m_vals if v > 0.0) / max(1, len(active_m_vals))) if active_m_vals else 0.0

    sec_units_sum: dict[str, float] = defaultdict(float)
    sec_net_1t_r: dict[str, float] = defaultdict(float)
    sec_trades_cnt: dict[str, int] = defaultdict(int)
    for acc in accepted:
        sec_units_sum[acc.sim.sector] += acc.risk_units
        sec_net_1t_r[acc.sim.sector] += acc.weighted_net_1t_r
        sec_trades_cnt[acc.sim.sector] += 1
    total_deployed_units = float(sum(sec_units_sum.values()))
    sector_risk_shares = {
        sec: float(u / total_deployed_units) if total_deployed_units > 1e-12 else 0.0
        for sec, u in sorted(sec_units_sum.items())
    }
    max_sector_risk_share = max(sector_risk_shares.values()) if sector_risk_shares else 0.0
    max_sector_name = max(sector_risk_shares, key=sector_risk_shares.get) if sector_risk_shares else None
    precious_metals_risk_share = float(sector_risk_shares.get("Precious_Metals", 0.0))

    # 9) Compute Constitution (`AGENTS.md`) Mandatory 7 Backtest Metrics (using pre-filter `raw_cluster_id / raw_cluster_size`!)
    if accepted:
        r1_unw = np.array([float(a.sim.net_1t_r) for a in accepted], dtype=np.float64)
        r2_unw = np.array([float(a.sim.net_2t_r) for a in accepted], dtype=np.float64)
        sig1_unw = np.array([float(a.sim.net_1t_sigma) for a in accepted], dtype=np.float64)
        sig2_unw = np.array([float(a.sim.net_2t_sigma) for a in accepted], dtype=np.float64)
        r1_w = np.array([float(a.weighted_net_1t_r) for a in accepted], dtype=np.float64)
        r2_w = np.array([float(a.weighted_net_2t_r) for a in accepted], dtype=np.float64)

        cids = np.array([int(a.raw_cluster_id) for a in accepted], dtype=np.int64)
        u_cids = np.unique(cids)
        n_clusters = int(u_cids.size)
        cl_r1 = np.array([float(np.mean(r1_unw[cids == cid])) for cid in u_cids], dtype=np.float64)
        cl_r2 = np.array([float(np.mean(r2_unw[cids == cid])) for cid in u_cids], dtype=np.float64)
        cl_sig1 = np.array([float(np.mean(sig1_unw[cids == cid])) for cid in u_cids], dtype=np.float64)
        cl_sig2 = np.array([float(np.mean(sig2_unw[cids == cid])) for cid in u_cids], dtype=np.float64)
        cl_net_w_r1 = np.array([float(np.sum(r1_w[cids == cid])) for cid in u_cids], dtype=np.float64)
        cl_raw_sizes = np.array([int(raw_csize_by_cid.get(int(cid), 1)) for cid in u_cids], dtype=np.int32)

        wcids = np.array([int(a.wave_cluster_id) for a in accepted], dtype=np.int64)
        u_wcids = np.unique(wcids[wcids > 0])
        n_wave_clusters = int(u_wcids.size)
        if n_wave_clusters > 0:
            wcl_r1 = np.array([float(np.mean(r1_unw[wcids == wid])) for wid in u_wcids], dtype=np.float64)
            wcl_r2 = np.array([float(np.mean(r2_unw[wcids == wid])) for wid in u_wcids], dtype=np.float64)
            wave_cl_exp_1t_r = float(np.mean(wcl_r1))
            wave_cl_exp_2t_r = float(np.mean(wcl_r2))
            total_dedup_wave_cluster_r1 = float(np.sum(wcl_r1))
        else:
            wave_cl_exp_1t_r = wave_cl_exp_2t_r = total_dedup_wave_cluster_r1 = 0.0

        cl_wr_1t = float(np.mean(cl_r1 > 0.0))
        cl_exp_1t_r = float(np.mean(cl_r1))
        cl_exp_2t_r = float(np.mean(cl_r2))
        cl_exp_1t_sig = float(np.mean(cl_sig1))
        cl_exp_2t_sig = float(np.mean(cl_sig2))
        total_dedup_cluster_r1 = float(np.sum(cl_r1))
        total_weighted_net_1t_r = float(np.sum(r1_w))
        total_weighted_net_2t_r = float(np.sum(r2_w))

        # Uncontaminated pre-filter raw_cluster_size == 1 vs >= 2 diagnostics (P-3)
        iso_mask = cl_raw_sizes == 1
        sync_mask = cl_raw_sizes >= 2
        size1_stats = {
            "n_clusters": int(np.sum(iso_mask)),
            "win_rate_1t": float(np.mean(cl_r1[iso_mask] > 0.0)) if np.any(iso_mask) else 0.0,
            "mean_1t_r": float(np.mean(cl_r1[iso_mask])) if np.any(iso_mask) else 0.0,
            "mean_1t_sigma": float(np.mean(cl_sig1[iso_mask])) if np.any(iso_mask) else 0.0,
            "total_1t_r": float(np.sum(cl_r1[iso_mask])) if np.any(iso_mask) else 0.0,
        }
        size2plus_stats = {
            "n_clusters": int(np.sum(sync_mask)),
            "win_rate_1t": float(np.mean(cl_r1[sync_mask] > 0.0)) if np.any(sync_mask) else 0.0,
            "mean_1t_r": float(np.mean(cl_r1[sync_mask])) if np.any(sync_mask) else 0.0,
            "mean_1t_sigma": float(np.mean(cl_sig1[sync_mask])) if np.any(sync_mask) else 0.0,
            "total_1t_r": float(np.sum(cl_r1[sync_mask])) if np.any(sync_mask) else 0.0,
        }

        u_weights = np.array([float(a.risk_units) for a in accepted], dtype=np.float64)
        winsor_top5_trades_net_r = compute_winsorized_top_pct_net_r(
            r1_unw, weights=u_weights, top_pct=WINSOR_TOP_PCT, cap_r=WINSOR_PHASE1_TP_CAP_R
        )
        winsor_top5_unweighted_trades_net_r = compute_winsorized_top_pct_net_r(
            r1_unw, weights=None, top_pct=WINSOR_TOP_PCT, cap_r=WINSOR_PHASE1_TP_CAP_R
        )

        k_drop_tr = max(1, int(np.ceil(0.05 * len(accepted)))) if len(accepted) >= 5 else 0
        s_tr_w = np.sort(r1_w)
        s_tr_unw = np.sort(r1_unw)
        ex_top5_trades_net_r = float(np.sum(s_tr_w[:-k_drop_tr])) if k_drop_tr > 0 else float(np.sum(s_tr_w))
        ex_top5_trades_mean_r = float(np.mean(s_tr_w[:-k_drop_tr])) if k_drop_tr > 0 else float(np.mean(s_tr_w))
        ex_top5_unweighted_trades_net_r = float(np.sum(s_tr_unw[:-k_drop_tr])) if k_drop_tr > 0 else float(np.sum(s_tr_unw))
        ex_top5_unweighted_trades_mean_r = float(np.mean(s_tr_unw[:-k_drop_tr])) if k_drop_tr > 0 else float(np.mean(s_tr_unw))

        k_drop_cl = max(1, int(np.ceil(0.05 * n_clusters))) if n_clusters >= 5 else 0
        s_cl_r = np.sort(cl_r1)
        s_cl_sig = np.sort(cl_sig1)
        cl_ex_top5_mean_r = float(np.mean(s_cl_r[:-k_drop_cl])) if k_drop_cl > 0 else float(np.mean(s_cl_r))
        cl_ex_top5_mean_sig = float(np.mean(s_cl_sig[:-k_drop_cl])) if k_drop_cl > 0 else float(np.mean(s_cl_sig))
        cl_ex_top5_net_w_r = float(np.sum(np.sort(cl_net_w_r1)[:-k_drop_cl])) if k_drop_cl > 0 else float(np.sum(cl_net_w_r1))
    else:
        n_clusters = 0
        n_wave_clusters = 0
        wave_cl_exp_1t_r = wave_cl_exp_2t_r = total_dedup_wave_cluster_r1 = 0.0
        cl_wr_1t = cl_exp_1t_r = cl_exp_2t_r = cl_exp_1t_sig = cl_exp_2t_sig = 0.0
        total_dedup_cluster_r1 = total_weighted_net_1t_r = total_weighted_net_2t_r = 0.0
        winsor_top5_trades_net_r = winsor_top5_unweighted_trades_net_r = 0.0
        ex_top5_trades_net_r = ex_top5_trades_mean_r = 0.0
        ex_top5_unweighted_trades_net_r = ex_top5_unweighted_trades_mean_r = 0.0
        cl_ex_top5_mean_r = cl_ex_top5_mean_sig = cl_ex_top5_net_w_r = 0.0
        size1_stats = {"n_clusters": 0, "win_rate_1t": 0.0, "mean_1t_r": 0.0, "mean_1t_sigma": 0.0, "total_1t_r": 0.0}
        size2plus_stats = {"n_clusters": 0, "win_rate_1t": 0.0, "mean_1t_r": 0.0, "mean_1t_sigma": 0.0, "total_1t_r": 0.0}

    cum_r_daily = np.cumsum(daily_r_additive)
    peaks_r = np.maximum.accumulate(np.concatenate([[0.0], cum_r_daily]))[1:]
    max_dd_r = float(np.max(np.maximum(0.0, peaks_r - cum_r_daily))) if n_days > 0 else 0.0
    ann_net_r = total_weighted_net_1t_r / span_years
    mar_r = float(ann_net_r / max_dd_r) if max_dd_r > 1e-12 else None

    n_acc = len(accepted)
    full_init_stops = [a for a in accepted if a.sim.exit_reason in ("sl_initial", "sl_gap")]
    ratchet_stops = [a for a in accepted if a.sim.exit_reason in ("ratchet_stop", "ratchet_gap")]
    ratchet_profit_stops = [a for a in ratchet_stops if a.sim.net_1t_r > 0.0]
    all_stops = [a for a in accepted if a.sim.exit_code == -1]
    tp_exits = [a for a in accepted if a.sim.exit_code == 1]
    to_exits = [a for a in accepted if a.sim.exit_code == 0]
    right_tail_winners = [a for a in accepted if a.sim.net_1t_r >= 1.50]

    true_full_stop_rate = float(len(full_init_stops) / max(1, n_acc))
    ratchet_stop_rate = float(len(ratchet_stops) / max(1, n_acc))
    ratchet_profit_lock_rate = float(len(ratchet_profit_stops) / max(1, n_acc))
    any_stop_rate = float(len(all_stops) / max(1, n_acc))
    mean_overshoot_on_stops_r = (
        float(np.mean([a.sim.stop_overshoot_r for a in all_stops])) if all_stops else 0.0
    )
    gap_overshoot_gt_020r_cnt = sum(1 for a in all_stops if a.sim.stop_overshoot_r > 0.20)
    worst_trade_r = min((a.weighted_net_1t_r for a in accepted), default=0.0)
    worst_unweighted_r = min((a.sim.net_1t_r for a in accepted), default=0.0)

    all_univ = sorted({normalize_underlying_symbol(s) for s in universe_symbols} | {_u_sym(a.sim) for a in accepted})
    sym_trades_map: dict[str, list[AcceptedPortfolioTrade]] = defaultdict(list)
    for a in accepted:
        sym_trades_map[_u_sym(a.sim)].append(a)

    by_symbol: dict[str, dict[str, Any]] = {}
    sym_net_r_list: list[float] = []
    for sym in all_univ:
        lst = sym_trades_map.get(sym, [])
        tot_r1 = float(sum(x.weighted_net_1t_r for x in lst))
        tot_r2 = float(sum(x.weighted_net_2t_r for x in lst))
        sym_net_r_list.append(tot_r1)
        by_symbol[sym] = {
            "n_trades": len(lst),
            "risk_units_sum": float(sum(x.risk_units for x in lst)),
            "win_rate_1t": float(sum(1 for x in lst if x.sim.net_1t_r > 0.0) / len(lst)) if lst else 0.0,
            "mean_unweighted_1t_r": float(np.mean([x.sim.net_1t_r for x in lst])) if lst else 0.0,
            "total_weighted_net_1t_r": tot_r1,
            "total_weighted_net_2t_r": tot_r2,
        }

    sym_r_sorted = np.sort(np.asarray(sym_net_r_list, dtype=np.float64))
    median_symbol_net_1t_r = float(np.median(sym_r_sorted)) if sym_r_sorted.size > 0 else 0.0
    ex_top2_symbols_net_1t_r = float(np.sum(sym_r_sorted[:-2])) if sym_r_sorted.size > 2 else 0.0
    n_positive_symbols = int(np.sum(sym_r_sorted > 0.0))
    n_active_symbols = sum(1 for v in by_symbol.values() if v["n_trades"] > 0)

    years_all = sorted({ds[:4] for ds in cal_days})
    by_year: dict[str, dict[str, Any]] = {}
    prev_yr_eq = 1.0
    for yy in years_all:
        yr_d_idx = [i for i, ds in enumerate(cal_days) if ds.startswith(yy)]
        yr_eq_curve = equity_curve[yr_d_idx]
        yr_end_eq = float(yr_eq_curve[-1]) if yr_eq_curve.size > 0 else prev_yr_eq
        yr_ret_pct = (yr_end_eq - prev_yr_eq) / max(prev_yr_eq, 1e-12)
        yr_peaks = np.maximum.accumulate(np.concatenate([[prev_yr_eq], yr_eq_curve]))[1:]
        yr_mdd_pct = float(np.max(np.maximum(0.0, (yr_peaks - yr_eq_curve) / np.maximum(yr_peaks, 1e-12)))) if yr_eq_curve.size > 0 else 0.0
        prev_yr_eq = yr_end_eq

        yr_tr = [a for a in accepted if a.entry_trading_day.startswith(yy)]
        by_year[yy] = {
            "n_trades": len(yr_tr),
            "risk_units_sum": float(sum(x.risk_units for x in yr_tr)),
            "win_rate_1t": float(sum(1 for x in yr_tr if x.sim.net_1t_r > 0.0) / len(yr_tr)) if yr_tr else 0.0,
            "total_weighted_net_1t_r": float(sum(x.weighted_net_1t_r for x in yr_tr)),
            "total_weighted_net_2t_r": float(sum(x.weighted_net_2t_r for x in yr_tr)),
            "mean_unweighted_1t_r": float(np.mean([x.sim.net_1t_r for x in yr_tr])) if yr_tr else 0.0,
            "return_pct": float(yr_ret_pct),
            "max_dd_pct": float(yr_mdd_pct),
        }

    by_sector_summary = {
        sec: {
            "n_trades": int(sec_trades_cnt[sec]),
            "risk_units_sum": float(sec_units_sum[sec]),
            "risk_share": float(sector_risk_shares.get(sec, 0.0)),
            "peak_concurrent_units": float(peak_open_by_sector.get(sec, 0.0)),
            "peak_concurrent_residual_units": float(peak_open_residual_by_sector.get(sec, 0.0)),
            "peak_concurrent_unprotected_units": float(peak_open_unprotected_by_sector.get(sec, 0.0)),
            "total_weighted_net_1t_r": float(sec_net_1t_r[sec]),
        }
        for sec in sorted(set(sec_units_sum.keys()) | set(peak_open_by_sector.keys()))
    }

    cfg_dict = asdict(config)
    cfg_dict["effective_day_shift_seconds"] = int(shift_sec)

    out_rep: dict[str, Any] = {
        "config": cfg_dict,
        "eval_span": {
            "start_date": eval_start_date,
            "end_date": eval_end_date,
            "years": round(span_years, 4),
            "n_trading_days": n_days,
            "n_active_position_days": n_active_days,
            "active_position_day_fraction": active_day_fraction,
        },
        "execution_counts": {
            "n_candidate_trades": len(valid_cands) + int(n_blocked_limit_lock),
            "n_fillable_candidate_trades": len(valid_cands),
            "n_accepted_trades": n_acc,
            "n_blocked_total": sum(block_counts.values()),
            "blocked_breakdown": block_counts,
            "throttle_breakdown": throttle_counts,
            "total_deployed_risk_units": total_deployed_units,
            "mean_risk_unit_per_accepted_trade": float(total_deployed_units / max(1, n_acc)),
            "peak_concurrent_total_units": float(peak_open_total_units),
            "peak_concurrent_unprotected_units": float(peak_open_unprotected_units),
            "peak_concurrent_by_sector": {k: float(v) for k, v in sorted(peak_open_by_sector.items())},
            "peak_concurrent_residual_by_sector": {
                k: float(v) for k, v in sorted(peak_open_residual_by_sector.items())
            },
            "peak_concurrent_unprotected_by_sector": {
                k: float(v) for k, v in sorted(peak_open_unprotected_by_sector.items())
            },
            "peak_concurrent_by_pair": {k: float(v) for k, v in sorted(peak_open_by_pair.items())},
            "peak_same_symbol_concurrent_units": float(peak_same_symbol_concurrent_units),
            "max_wave_cluster_deployed_units": float(max(wave_cluster_deployed_units.values(), default=0.0)),
            "n_raw_wave_clusters": len(raw_wave_csize_by_wcid),
            "n_accepted_wave_clusters": n_wave_clusters,
            "n_ratchet_tightened_trades": sum(1 for a in accepted if a.sim.ratchet_tightened),
            "n_ratchet_positive_profit_locks": len(ratchet_profit_stops),
            "n_right_tail_ge_15r_winners": len(right_tail_winners),
        },
        "account_metrics_7": {
            "final_equity_mult": final_eq,
            "total_return_pct": final_eq - 1.0,
            "cagr": cagr,
            "max_dd_pct": max_dd_pct,
            "max_dd_hwm_pct": max_dd_pct,
            "max_dd_closed_pct": max_dd_closed_pct,
            "ulcer_index": ulcer_index,
            "calmar_mar": calmar_mar,
            "calmar_closed": calmar_closed,
            "sharpe_daily_ann": sharpe_ann,
            "sortino_daily_ann": sortino_ann,
            "sortino_active_ann": sortino_ann,
            "sortino_all_days_diluted": sortino_all_days_diluted,
            "active_position_day_fraction": active_day_fraction,
            "longest_dd_days": int(longest_dd_days),
            "monthly_win_rate_all": monthly_wr_all,
            "monthly_win_rate_active": monthly_wr_active,
            "max_sector_risk_share": max_sector_risk_share,
            "max_sector_name": max_sector_name,
            "precious_metals_risk_share": precious_metals_risk_share,
        },
        "constitution_metrics_7": {
            "n_independent_clusters": n_clusters,
            "n_independent_wave_clusters": n_wave_clusters,
            "wave_cluster_expectancy_net_1t_r": wave_cl_exp_1t_r,
            "wave_cluster_expectancy_net_2t_r": wave_cl_exp_2t_r,
            "total_dedup_wave_cluster_net_1t_r": total_dedup_wave_cluster_r1,
            "cluster_win_rate_1t": cl_wr_1t,
            "cluster_expectancy_net_1t_r": cl_exp_1t_r,
            "cluster_expectancy_net_2t_r": cl_exp_2t_r,
            "cluster_expectancy_net_1t_sigma": cl_exp_1t_sig,
            "cluster_expectancy_net_2t_sigma": cl_exp_2t_sig,
            "total_dedup_cluster_net_1t_r": total_dedup_cluster_r1,
            "total_weighted_net_1t_r": total_weighted_net_1t_r,
            "total_weighted_net_2t_r": total_weighted_net_2t_r,
            "trade_win_rate_1t": float(sum(1 for a in accepted if a.sim.net_1t_r > 0.0) / max(1, n_acc)),
            "mean_unweighted_trade_1t_r": float(np.mean([a.sim.net_1t_r for a in accepted])) if accepted else 0.0,
            "mean_unweighted_trade_2t_r": float(np.mean([a.sim.net_2t_r for a in accepted])) if accepted else 0.0,
            "max_dd_r": max_dd_r,
            "mar_r": mar_r,
            "longest_dd_days": int(longest_dd_days),
            "winsorized_top5pct_trades_net_1t_r": winsor_top5_trades_net_r,
            "winsorized_top5pct_unweighted_trades_net_1t_r": winsor_top5_unweighted_trades_net_r,
            "ex_top5pct_trades_net_1t_r": ex_top5_trades_net_r,
            "ex_top5pct_trades_mean_1t_r": ex_top5_trades_mean_r,
            "ex_top5pct_unweighted_trades_net_1t_r": ex_top5_unweighted_trades_net_r,
            "ex_top5pct_unweighted_trades_mean_1t_r": ex_top5_unweighted_trades_mean_r,
            "cluster_ex_top5pct_expectancy_1t_r": cl_ex_top5_mean_r,
            "cluster_ex_top5pct_expectancy_1t_sigma": cl_ex_top5_mean_sig,
            "cluster_ex_top5pct_weighted_net_1t_r": cl_ex_top5_net_w_r,
            "true_full_stop_rate": true_full_stop_rate,
            "ratchet_stop_rate": ratchet_stop_rate,
            "ratchet_profit_lock_rate": ratchet_profit_lock_rate,
            "any_stop_rate": any_stop_rate,
            "tp_exit_count": len(tp_exits),
            "timeout_exit_count": len(to_exits),
            "mean_stop_overshoot_r": mean_overshoot_on_stops_r,
            "gap_overshoot_gt_020r_count": int(gap_overshoot_gt_020r_cnt),
            "worst_weighted_trade_1t_r": float(worst_trade_r),
            "worst_unweighted_trade_1t_r": float(worst_unweighted_r),
            "n_universe_symbols": len(all_univ),
            "n_active_symbols": n_active_symbols,
            "n_positive_symbols": n_positive_symbols,
            "median_symbol_net_1t_r": median_symbol_net_1t_r,
            "ex_top2_symbols_net_1t_r": ex_top2_symbols_net_1t_r,
            "size1_isolated_clusters": size1_stats,
            "size2plus_synced_clusters": size2plus_stats,
        },
        "by_sector": by_sector_summary,
        "by_year": by_year,
        "by_symbol": by_symbol,
    }
    if include_accepted_ledger:
        out_rep["_accepted_ledger"] = [
            {
                "key": f"{_u_sym(a.sim)}|{int(a.sim.decision_close_ts)}|{int(a.sim.direction)}",
                "symbol": _u_sym(a.sim),
                "sector": str(a.sim.sector),
                "wave_cluster_id": int(a.wave_cluster_id),
                "timeframe": str(getattr(a.sim, "timeframe", "")),
                "entry_trading_day": str(a.entry_trading_day),
                "exit_trading_day": str(a.exit_trading_day),
                "decision_close_ts": int(a.sim.decision_close_ts),
                "entry_ts": int(a.sim.entry_ts),
                "actual_exit_ts": int(a.sim.actual_exit_ts),
                "exit_code": int(a.sim.exit_code),
                "exit_reason": str(a.sim.exit_reason),
                "stop_overshoot_r": float(a.sim.stop_overshoot_r),
                "risk_units": float(a.risk_units),
                "net_1t_r": float(a.sim.net_1t_r),
                "net_2t_r": float(a.sim.net_2t_r),
                "weighted_net_1t_r": float(a.weighted_net_1t_r),
                "weighted_net_2t_r": float(a.weighted_net_2t_r),
            }
            for a in accepted
        ]
    if include_daily_series:
        out_rep["_daily_series"] = {
            "cal_days": list(cal_days),
            "daily_rets": [float(x) for x in daily_rets.tolist()],
            "daily_rets_2t": [float(x) for x in daily_rets_2t.tolist()],
            "closed_daily_rets": [float(x) for x in closed_daily_rets.tolist()],
            "daily_r_additive": [float(x) for x in daily_r_additive.tolist()],
            "daily_r_additive_2t": [float(x) for x in daily_r_additive_2t.tolist()],
            "day_has_exposure": [bool(x) for x in day_has_exposure.tolist()],
            "equity_curve": [float(x) for x in equity_curve.tolist()],
            "equity_curve_2t": [float(x) for x in equity_curve_2t.tolist()],
            "closed_equity_curve": [float(x) for x in closed_equity_curve.tolist()],
        }
    return out_rep


def compute_paired_exit_bootstrap_test(
    baseline_sims: Sequence[Phase2TradeSimulation],
    candidate_sims: Sequence[Phase2TradeSimulation],
    *,
    eval_start_date: str = "2021-01-01",
    eval_end_date: str = "2024-12-31",
    day_shift_seconds: int | None = None,
    cluster_window_sec: int = 28800,
    avg_block_clusters: float = 5.0,
    calendar_block_days: int = 10,
    n_boot: int = 4000,
    seed: int = 20261208,
) -> dict[str, Any]:
    """Compute unconfounded same-entry paired exit delta (`G2 - fixed 2R/8b`) & cluster block bootstrap p-value (Gate 5)."""
    codes_all = [normalize_underlying_symbol(s.contract_code or s.symbol) for s in baseline_sims] or [
        normalize_underlying_symbol(s.contract_code or s.symbol) for s in candidate_sims
    ]
    shift_sec = (
        int(day_shift_seconds)
        if day_shift_seconds is not None
        else infer_trading_day_shift_seconds(codes_all)
    )

    def _valid_in_win(s_obj: Phase2TradeSimulation) -> bool:
        return (
            not s_obj.unsettled_at_cutoff
            and not (s_obj.blocked_limit_lock or s_obj.exit_reason == "blocked_limit_lock")
            and eval_start_date <= _ts_to_trading_day_str(s_obj.entry_ts, shift_sec) <= eval_end_date
        )

    # C-01: Enforce causal non-overlap across full chronological trajectory BEFORE slicing to `[eval_start_date, eval_end_date]`
    base_clean_all = [s for s in baseline_sims if not s.unsettled_at_cutoff and not (s.blocked_limit_lock or s.exit_reason == "blocked_limit_lock")]
    cand_clean_all = [s for s in candidate_sims if not s.unsettled_at_cutoff and not (s.blocked_limit_lock or s.exit_reason == "blocked_limit_lock")]
    base_non_ov_all = filter_causal_non_overlapping_episodes(base_clean_all)
    cand_non_ov_all = filter_causal_non_overlapping_episodes(cand_clean_all)

    base_win_raw = [s for s in base_clean_all if _valid_in_win(s)]
    cand_win_raw = [s for s in cand_clean_all if _valid_in_win(s)]
    base_win = [s for s in base_non_ov_all if _valid_in_win(s)]
    cand_win = [s for s in cand_non_ov_all if _valid_in_win(s)]

    n_base_overlap_blocked = max(0, len(base_win_raw) - len(base_win))
    n_cand_overlap_blocked = max(0, len(cand_win_raw) - len(cand_win))

    base_map = {
        (normalize_underlying_symbol(s.contract_code or s.symbol), int(s.decision_close_ts), int(s.direction)): s
        for s in base_win
    }
    cand_map = {
        (normalize_underlying_symbol(s.contract_code or s.symbol), int(s.decision_close_ts), int(s.direction)): s
        for s in cand_win
    }
    common_keys = sorted(set(base_map.keys()) & set(cand_map.keys()), key=lambda k: (k[1], k[0], k[2]))
    if not common_keys:
        return {
            "valid": False,
            "eval_start_date": eval_start_date,
            "eval_end_date": eval_end_date,
            "n_paired_trades": 0,
            "n_paired_clusters": 0,
            "n_baseline_overlap_blocked": int(n_base_overlap_blocked),
            "n_candidate_overlap_blocked": int(n_cand_overlap_blocked),
            "paired_trade_total_delta_1t_r": 0.0,
            "paired_trade_total_delta_2t_r": 0.0,
            "paired_cluster_mean_delta_1t_r": 0.0,
            "paired_cluster_mean_delta_2t_r": 0.0,
            "paired_cluster_se_boot_2t_r": None,
            "paired_cluster_t_stat_2t": 0.0,
            "block_bootstrap_p_one_sided_1t": 1.0,
            "block_bootstrap_p_one_sided_2t": 1.0,
            "calendar_10d_block_p_one_sided_2t": 1.0,
        }

    ts_arr = np.array([int(k[1]) for k in common_keys], dtype=np.int64)
    dir_arr = np.array([int(k[2]) for k in common_keys], dtype=np.int8)
    d1_tr = np.array([float(cand_map[k].net_1t_r - base_map[k].net_1t_r) for k in common_keys], dtype=np.float64)
    d2_tr = np.array([float(cand_map[k].net_2t_r - base_map[k].net_2t_r) for k in common_keys], dtype=np.float64)

    cids = deduplicate_event_clusters(ts_arr, dir_arr, cluster_window_sec=int(cluster_window_sec))
    u_cids = np.unique(cids)
    # Sort clusters chronologically by earliest timestamp
    cl_order = sorted(u_cids.tolist(), key=lambda cid: int(np.min(ts_arr[cids == cid])))
    cl_d1 = np.array([float(np.mean(d1_tr[cids == cid])) for cid in cl_order], dtype=np.float64)
    cl_d2 = np.array([float(np.mean(d2_tr[cids == cid])) for cid in cl_order], dtype=np.float64)
    cl_ts = np.array([int(np.min(ts_arr[cids == cid])) for cid in cl_order], dtype=np.int64)

    n_cl = int(cl_d2.size)
    obs_1t = float(np.mean(cl_d1))
    obs_2t = float(np.mean(cl_d2))
    if n_cl < 3:
        return {
            "valid": False,
            "eval_start_date": eval_start_date,
            "eval_end_date": eval_end_date,
            "n_paired_trades": len(common_keys),
            "n_paired_clusters": n_cl,
            "n_baseline_overlap_blocked": int(n_base_overlap_blocked),
            "n_candidate_overlap_blocked": int(n_cand_overlap_blocked),
            "paired_trade_total_delta_1t_r": float(np.sum(d1_tr)),
            "paired_trade_total_delta_2t_r": float(np.sum(d2_tr)),
            "paired_cluster_mean_delta_1t_r": obs_1t,
            "paired_cluster_mean_delta_2t_r": obs_2t,
            "paired_cluster_se_boot_2t_r": None,
            "paired_cluster_t_stat_2t": 0.0,
            "block_bootstrap_p_one_sided_1t": 1.0,
            "block_bootstrap_p_one_sided_2t": 1.0,
            "calendar_10d_block_p_one_sided_2t": 1.0,
        }

    # 1) Politis-Romano Stationary Block Bootstrap over chronological independent clusters
    n_b = max(100, int(n_boot))
    p_restart = 1.0 / max(1.0, float(avg_block_clusters))
    rng = np.random.default_rng(seed)
    pos = np.arange(n_cl, dtype=np.int64)
    boot_1t = np.empty(n_b, dtype=np.float64)
    boot_2t = np.empty(n_b, dtype=np.float64)
    for b in range(n_b):
        starts = np.empty(n_cl, dtype=np.int64)
        starts[0] = 1
        starts[1:] = (rng.random(n_cl - 1) < p_restart).astype(np.int64)
        run_start = np.maximum.accumulate(np.where(starts == 1, pos, 0))
        r_init = rng.integers(0, n_cl, size=n_cl)
        idx_b = (r_init[run_start] + (pos - run_start)) % n_cl
        boot_1t[b] = float(np.mean(cl_d1[idx_b]))
        boot_2t[b] = float(np.mean(cl_d2[idx_b]))

    null_1t = boot_1t - obs_1t
    null_2t = boot_2t - obs_2t
    se_2t = float(np.std(null_2t, ddof=1))
    t_2t = float(obs_2t / max(se_2t, 1e-12))
    p_1t = float(1 + np.sum(null_1t >= obs_1t)) / float(1 + n_b)
    p_2t = float(1 + np.sum(null_2t >= obs_2t)) / float(1 + n_b)

    # 2) Synchronized 10-trading-day calendar-block bootstrap corroboration
    blk_ids = ((cl_ts + shift_sec) // 86400) // max(1, int(calendar_block_days))
    u_blks = np.unique(blk_ids)
    m_blks = int(u_blks.size)
    if m_blks >= 3:
        blk_sum = np.array([float(np.sum(cl_d2[blk_ids == bid])) for bid in u_blks], dtype=np.float64)
        blk_cnt = np.array([float(np.sum(blk_ids == bid)) for bid in u_blks], dtype=np.float64)
        b_draw = rng.integers(0, m_blks, size=(n_b, m_blks))
        cal_means = np.sum(blk_sum[b_draw], axis=1) / np.maximum(np.sum(blk_cnt[b_draw], axis=1), 1.0)
        cal_null = cal_means - obs_2t
        p_cal_2t = float(1 + np.sum(cal_null >= obs_2t)) / float(1 + n_b)
    else:
        p_cal_2t = p_2t

    return {
        "valid": True,
        "eval_start_date": eval_start_date,
        "eval_end_date": eval_end_date,
        "n_paired_trades": len(common_keys),
        "n_paired_clusters": n_cl,
        "n_baseline_overlap_blocked": int(n_base_overlap_blocked),
        "n_candidate_overlap_blocked": int(n_cand_overlap_blocked),
        "avg_block_clusters": float(avg_block_clusters),
        "calendar_block_days": int(calendar_block_days),
        "n_boot": n_b,
        "paired_trade_total_delta_1t_r": float(np.sum(d1_tr)),
        "paired_trade_total_delta_2t_r": float(np.sum(d2_tr)),
        "paired_trade_mean_delta_1t_r": float(np.mean(d1_tr)),
        "paired_trade_mean_delta_2t_r": float(np.mean(d2_tr)),
        "paired_cluster_mean_delta_1t_r": obs_1t,
        "paired_cluster_mean_delta_2t_r": obs_2t,
        "paired_cluster_ci95_2t_r": [
            float(np.quantile(boot_2t, 0.025)),
            float(np.quantile(boot_2t, 0.975)),
        ],
        "paired_cluster_se_boot_2t_r": se_2t,
        "paired_cluster_t_stat_2t": t_2t,
        "block_bootstrap_p_one_sided_1t": p_1t,
        "block_bootstrap_p_one_sided_2t": p_2t,
        "calendar_10d_block_p_one_sided_2t": p_cal_2t,
    }


def _decompose_slot_vs_same_trade_delta(
    arm_b: Mapping[str, Any],
    arm_a: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Decompose total weighted net R delta `arm_b - arm_a` into exact same-trade exit gain vs slot-replacement effect (P-4)."""
    led_b = arm_b.get("_accepted_ledger")
    led_a = arm_a.get("_accepted_ledger")
    if not isinstance(led_b, list) or not isinstance(led_a, list):
        return None
    map_b = {str(x["key"]): x for x in led_b}
    map_a = {str(x["key"]): x for x in led_a}
    common = sorted(set(map_a.keys()) & set(map_b.keys()))
    only_b = sorted(set(map_b.keys()) - set(map_a.keys()))
    only_a = sorted(set(map_a.keys()) - set(map_b.keys()))

    # Hold initial sizing fixed at arm_a's accepted risk_units to isolate pure exit ratchet gain
    paired_same_1t = sum(float(map_a[k]["risk_units"]) * (float(map_b[k]["net_1t_r"]) - float(map_a[k]["net_1t_r"])) for k in common)
    paired_same_2t = sum(float(map_a[k]["risk_units"]) * (float(map_b[k]["net_2t_r"]) - float(map_a[k]["net_2t_r"])) for k in common)

    sizing_shift_1t = sum((float(map_b[k]["risk_units"]) - float(map_a[k]["risk_units"])) * float(map_b[k]["net_1t_r"]) for k in common)
    sizing_shift_2t = sum((float(map_b[k]["risk_units"]) - float(map_a[k]["risk_units"])) * float(map_b[k]["net_2t_r"]) for k in common)

    admitted_b_1t = sum(float(map_b[k]["weighted_net_1t_r"]) for k in only_b)
    admitted_b_2t = sum(float(map_b[k]["weighted_net_2t_r"]) for k in only_b)
    displaced_a_1t = sum(float(map_a[k]["weighted_net_1t_r"]) for k in only_a)
    displaced_a_2t = sum(float(map_a[k]["weighted_net_2t_r"]) for k in only_a)

    slot_rep_1t = sizing_shift_1t + admitted_b_1t - displaced_a_1t
    slot_rep_2t = sizing_shift_2t + admitted_b_2t - displaced_a_2t

    return {
        "n_common_accepted_trades": len(common),
        "n_newly_admitted_trades": len(only_b),
        "n_displaced_baseline_trades": len(only_a),
        "paired_same_trade_delta_r": float(paired_same_1t),
        "paired_same_trade_delta_2t_r": float(paired_same_2t),
        "slot_replacement_delta_r": float(slot_rep_1t),
        "slot_replacement_delta_2t_r": float(slot_rep_2t),
        "sizing_shift_on_common_1t_r": float(sizing_shift_1t),
        "newly_admitted_trades_1t_r": float(admitted_b_1t),
        "displaced_baseline_trades_1t_r": float(displaced_a_1t),
        "total_weighted_delta_1t_r_check": float(paired_same_1t + slot_rep_1t),
    }


def compare_portfolio_arms(
    g0_report: Mapping[str, Any],
    g1_report: Mapping[str, Any],
    g2_report: Mapping[str, Any],
    *,
    raw_baseline_sims: Sequence[Phase2TradeSimulation] | None = None,
    raw_g2_sims: Sequence[Phase2TradeSimulation] | None = None,
    cluster_window_sec: int = 28800,
) -> dict[str, Any]:
    """Compute incremental deltas (`G1+ vs G0`, `G2 vs G1+`, `G2 vs G0`), slot decomposition & paired bootstrap p-value."""
    def _delta(arm_b: Mapping[str, Any], arm_a: Mapping[str, Any]) -> dict[str, Any]:
        ab, aa = arm_b["account_metrics_7"], arm_a["account_metrics_7"]
        cb, ca = arm_b["constitution_metrics_7"], arm_a["constitution_metrics_7"]
        eb, ea = arm_b["execution_counts"], arm_a["execution_counts"]

        mdd_comp = (
            float((aa["max_dd_pct"] - ab["max_dd_pct"]) / aa["max_dd_pct"])
            if aa["max_dd_pct"] > 1e-12
            else 0.0
        )
        ulcer_a = float(aa.get("ulcer_index", 0.0))
        ulcer_b = float(ab.get("ulcer_index", 0.0))
        ulcer_comp = float((ulcer_a - ulcer_b) / ulcer_a) if ulcer_a > 1e-12 else 0.0
        calmar_lift = (
            float((ab["calmar_mar"] - aa["calmar_mar"]) / abs(aa["calmar_mar"]))
            if (ab["calmar_mar"] is not None and aa["calmar_mar"] is not None and abs(aa["calmar_mar"]) > 1e-12)
            else None
        )
        rt_ret = (
            float(eb["n_right_tail_ge_15r_winners"]) / float(max(1, ea["n_right_tail_ge_15r_winners"]))
            if ea["n_right_tail_ge_15r_winners"] > 0
            else 1.0
        )
        res = {
            "delta_cagr": float(ab["cagr"] - aa["cagr"]),
            "delta_max_dd_pct": float(ab["max_dd_pct"] - aa["max_dd_pct"]),
            "delta_max_dd_closed_pct": float(ab.get("max_dd_closed_pct", 0.0) - aa.get("max_dd_closed_pct", 0.0)),
            "delta_ulcer_index": float(ulcer_b - ulcer_a),
            "max_dd_compression_ratio": mdd_comp,
            "ulcer_compression_ratio": ulcer_comp,
            "delta_calmar_mar": (
                float(ab["calmar_mar"] - aa["calmar_mar"])
                if (ab["calmar_mar"] is not None and aa["calmar_mar"] is not None)
                else None
            ),
            "calmar_relative_lift": calmar_lift,
            "delta_sharpe_ann": float(ab["sharpe_daily_ann"] - aa["sharpe_daily_ann"]),
            "delta_sortino_ann": float(ab["sortino_daily_ann"] - aa["sortino_daily_ann"]),
            "delta_longest_dd_days": int(ab["longest_dd_days"] - aa["longest_dd_days"]),
            "delta_max_sector_risk_share": float(ab["max_sector_risk_share"] - aa["max_sector_risk_share"]),
            "delta_total_weighted_net_1t_r": float(cb["total_weighted_net_1t_r"] - ca["total_weighted_net_1t_r"]),
            "delta_total_weighted_net_2t_r": float(cb["total_weighted_net_2t_r"] - ca["total_weighted_net_2t_r"]),
            "delta_winsorized_top5pct_trades_net_1t_r": float(
                cb.get("winsorized_top5pct_trades_net_1t_r", 0.0) - ca.get("winsorized_top5pct_trades_net_1t_r", 0.0)
            ),
            "delta_winsorized_top5pct_unweighted_trades_net_1t_r": float(
                cb.get("winsorized_top5pct_unweighted_trades_net_1t_r", 0.0)
                - ca.get("winsorized_top5pct_unweighted_trades_net_1t_r", 0.0)
            ),
            "winsorized_top5pct_vs_baseline_total_weighted_ratio": (
                float(cb.get("winsorized_top5pct_trades_net_1t_r", 0.0) / float(ca["total_weighted_net_1t_r"]))
                if float(ca["total_weighted_net_1t_r"]) > 1e-12
                else 0.0
            ),
            "delta_ex_top5pct_trades_net_1t_r": float(cb["ex_top5pct_trades_net_1t_r"] - ca["ex_top5pct_trades_net_1t_r"]),
            "delta_cluster_expectancy_1t_r": float(cb["cluster_expectancy_net_1t_r"] - ca["cluster_expectancy_net_1t_r"]),
            "delta_cluster_expectancy_2t_r": float(cb["cluster_expectancy_net_2t_r"] - ca["cluster_expectancy_net_2t_r"]),
            "delta_cluster_expectancy_1t_sigma": float(cb["cluster_expectancy_net_1t_sigma"] - ca["cluster_expectancy_net_1t_sigma"]),
            "delta_cluster_ex_top5pct_1t_r": float(cb["cluster_ex_top5pct_expectancy_1t_r"] - ca["cluster_ex_top5pct_expectancy_1t_r"]),
            "delta_size1_isolated_mean_1t_r": float(
                cb["size1_isolated_clusters"]["mean_1t_r"] - ca["size1_isolated_clusters"]["mean_1t_r"]
            ),
            "delta_true_full_stop_rate": float(cb["true_full_stop_rate"] - ca["true_full_stop_rate"]),
            "right_tail_ge_15r_retention": rt_ret,
        }
        decomp = _decompose_slot_vs_same_trade_delta(arm_b, arm_a)
        if decomp is not None:
            res["slot_vs_same_trade_decomposition"] = decomp
        return res

    out = {
        "g1_minus_g0_risk_overlay_effect": _delta(g1_report, g0_report),
        "g2_minus_g1_pure_ratchet_effect": _delta(g2_report, g1_report),
        "g2_minus_g0_combined_phase2_effect": _delta(g2_report, g0_report),
    }
    if raw_baseline_sims is not None and raw_g2_sims is not None:
        sp = g2_report["eval_span"]
        shift_s = g2_report["config"].get("effective_day_shift_seconds")
        out["unconfounded_paired_exit_bootstrap"] = compute_paired_exit_bootstrap_test(
            raw_baseline_sims,
            raw_g2_sims,
            eval_start_date=str(sp["start_date"]),
            eval_end_date=str(sp["end_date"]),
            day_shift_seconds=int(shift_s) if shift_s is not None else None,
            cluster_window_sec=cluster_window_sec,
        )
    return out


def strip_internal_portfolio_ledger(report: Mapping[str, Any]) -> dict[str, Any]:
    """Remove `_accepted_ledger` helper list prior to compact JSON serialization."""
    return {k: v for k, v in report.items() if k != "_accepted_ledger"}


def compute_paired_right_tail_retention(
    baseline_sims: Sequence[Phase2TradeSimulation],
    candidate_sims: Sequence[Phase2TradeSimulation],
    *,
    reference_wide_sims: Sequence[Phase2TradeSimulation] | None = None,
    eval_start_date: str | None = None,
    eval_end_date: str | None = None,
    day_shift_seconds: int | None = None,
) -> dict[str, Any]:
    """Compute paired Top 10% and Top 5% big-trend right-tail profit & MFE retention (v5.9.1 Gate 3 >= 95%)."""
    codes_all = [normalize_underlying_symbol(s.contract_code or s.symbol) for s in baseline_sims] or [
        normalize_underlying_symbol(s.contract_code or s.symbol) for s in candidate_sims
    ]
    shift_sec = (
        int(day_shift_seconds)
        if day_shift_seconds is not None
        else infer_trading_day_shift_seconds(codes_all)
    )

    def _in_win(s: Phase2TradeSimulation) -> bool:
        if s.unsettled_at_cutoff or (s.blocked_limit_lock or s.exit_reason == "blocked_limit_lock"):
            return False
        if eval_start_date is None and eval_end_date is None:
            return True
        ds = _ts_to_trading_day_str(s.entry_ts, shift_sec)
        if eval_start_date is not None and ds < eval_start_date:
            return False
        if eval_end_date is not None and ds > eval_end_date:
            return False
        return True

    base_clean = [s for s in baseline_sims if not s.unsettled_at_cutoff and not (s.blocked_limit_lock or s.exit_reason == "blocked_limit_lock")]
    cand_clean = [s for s in candidate_sims if not s.unsettled_at_cutoff and not (s.blocked_limit_lock or s.exit_reason == "blocked_limit_lock")]
    base_non_ov = filter_causal_non_overlapping_episodes(base_clean)
    cand_non_ov = filter_causal_non_overlapping_episodes(cand_clean)
    n_cand_ov_blk = max(0, sum(1 for s in cand_clean if _in_win(s)) - sum(1 for s in cand_non_ov if _in_win(s)))

    base_map = {
        (normalize_underlying_symbol(s.contract_code or s.symbol), int(s.decision_close_ts), int(s.direction)): s
        for s in base_non_ov
        if _in_win(s)
    }
    cand_map = {
        (normalize_underlying_symbol(s.contract_code or s.symbol), int(s.decision_close_ts), int(s.direction)): s
        for s in cand_non_ov
        if _in_win(s)
    }
    wide_map = (
        {
            (normalize_underlying_symbol(s.contract_code or s.symbol), int(s.decision_close_ts), int(s.direction)): s
            for s in reference_wide_sims
            if _in_win(s)
        }
        if reference_wide_sims is not None
        else {}
    )

    common_keys = sorted(set(base_map.keys()) & set(cand_map.keys()))
    if not common_keys:
        return {
            "n_paired_trades": 0,
            "n_candidate_overlap_blocked": int(n_cand_ov_blk),
            "top10pct_realized_net_1t_r_retention": 0.0,
            "top10pct_mfe_excursion_retention": 0.0,
            "top5pct_realized_net_1t_r_retention": 0.0,
            "top5pct_mfe_excursion_retention": 0.0,
            "top10pct_untruncated_trend_mfe_retention": 0.0,
            "ge_15r_winner_count_retention": 0.0,
            "base_winsorized_top5pct_unweighted_net_1t_r": 0.0,
            "cand_winsorized_top5pct_unweighted_net_1t_r": 0.0,
            "delta_winsorized_top5pct_unweighted_net_1t_r": 0.0,
        }

    b_r = np.array([float(base_map[k].net_1t_r) for k in common_keys], dtype=np.float64)
    c_r = np.array([float(cand_map[k].net_1t_r) for k in common_keys], dtype=np.float64)
    b_mfe = np.array([float(base_map[k].mfe_r) for k in common_keys], dtype=np.float64)
    c_mfe = np.array([float(cand_map[k].mfe_r) for k in common_keys], dtype=np.float64)
    w_mfe = np.array(
        [
            float(wide_map[k].mfe_r) if k in wide_map else max(float(base_map[k].mfe_r), float(cand_map[k].mfe_r))
            for k in common_keys
        ],
        dtype=np.float64,
    )

    n = len(common_keys)
    k10 = max(1, int(np.ceil(0.10 * n)))
    k5 = max(1, int(np.ceil(0.05 * n)))

    ord_base = np.lexsort((b_mfe, b_r))
    idx10 = ord_base[-k10:]
    idx5 = ord_base[-k5:]
    idx10_true = np.argsort(w_mfe, kind="mergesort")[-k10:]

    def _safe_ratio(num: float, den: float) -> float:
        return float(num / den) if abs(den) > 1e-9 else 1.0

    b_ge15 = int(np.sum(b_r >= 1.50))
    c_ge15 = int(np.sum(c_r >= 1.50))
    b_win95 = compute_winsorized_top_pct_net_r(b_r)
    c_win95 = compute_winsorized_top_pct_net_r(c_r)

    return {
        "n_paired_trades": n,
        "n_candidate_overlap_blocked": int(n_cand_ov_blk),
        "n_top10pct_trades": k10,
        "n_top5pct_trades": k5,
        "base_winsorized_top5pct_unweighted_net_1t_r": float(b_win95),
        "cand_winsorized_top5pct_unweighted_net_1t_r": float(c_win95),
        "delta_winsorized_top5pct_unweighted_net_1t_r": float(c_win95 - b_win95),
        "base_top10pct_mean_net_1t_r": float(np.mean(b_r[idx10])),
        "cand_top10pct_mean_net_1t_r": float(np.mean(c_r[idx10])),
        "top10pct_realized_net_1t_r_retention": _safe_ratio(float(np.mean(c_r[idx10])), float(np.mean(b_r[idx10]))),
        "base_top10pct_mean_mfe_r": float(np.mean(b_mfe[idx10])),
        "cand_top10pct_mean_mfe_r": float(np.mean(c_mfe[idx10])),
        "top10pct_mfe_excursion_retention": _safe_ratio(float(np.mean(c_mfe[idx10])), float(np.mean(b_mfe[idx10]))),
        "base_top5pct_mean_net_1t_r": float(np.mean(b_r[idx5])),
        "cand_top5pct_mean_net_1t_r": float(np.mean(c_r[idx5])),
        "top5pct_realized_net_1t_r_retention": _safe_ratio(float(np.mean(c_r[idx5])), float(np.mean(b_r[idx5]))),
        "base_top5pct_mean_mfe_r": float(np.mean(b_mfe[idx5])),
        "cand_top5pct_mean_mfe_r": float(np.mean(c_mfe[idx5])),
        "top5pct_mfe_excursion_retention": _safe_ratio(float(np.mean(c_mfe[idx5])), float(np.mean(b_mfe[idx5]))),
        "untruncated_top10pct_ref_mfe_r": float(np.mean(w_mfe[idx10_true])),
        "cand_on_untruncated_top10pct_mfe_r": float(np.mean(c_mfe[idx10_true])),
        "top10pct_untruncated_trend_mfe_retention": _safe_ratio(
            float(np.mean(c_mfe[idx10_true])), float(np.mean(w_mfe[idx10_true]))
        ),
        "cand_on_untruncated_top10pct_mean_net_1t_r": float(np.mean(c_r[idx10_true])),
        "base_on_untruncated_top10pct_mean_net_1t_r": float(np.mean(b_r[idx10_true])),
        "top10pct_untruncated_trend_realized_lift": _safe_ratio(
            float(np.mean(c_r[idx10_true])), float(np.mean(b_r[idx10_true]))
        ),
        "base_ge_15r_winner_count": b_ge15,
        "cand_ge_15r_winner_count": c_ge15,
        "ge_15r_winner_count_retention": float(c_ge15 / max(1, b_ge15)) if b_ge15 > 0 else 1.0,
    }


def evaluate_multi_level_occam_ladder(
    *,
    ladder_order: Sequence[str] = ("G1_wide_fixed", "G1_wide_trail", "G2_parametric", "G2_hazard_logistic"),
    gates_1_to_5_by_arm: Mapping[str, Mapping[str, Any]],
    calmar_by_arm: Mapping[str, float],
    paired_bootstrap_fn: Any,
    min_calmar_lift: float = 0.10,
    max_paired_2t_p: float = 0.10,
) -> dict[str, Any]:
    """Evaluate Gate 6 Multi-Level Occam's Razor Ladder from simplest (`2p`) to most complex (`4p/5p/Hazard`, `F-04` ③).

    - Complexity order: `G1_wide_fixed [2p] -> G1_wide_trail [3p] -> G2_parametric [4p/5p] -> G2_hazard_logistic`.
    - A higher-complexity model promotes over a simpler gate-passing (`5/5`) incumbent ONLY if:
      (1) the higher-complexity model itself passes all Gates 1..5 (`all_gates_1_to_5_pass == True`), AND
      (2) relative `Calmar` lift vs the simpler gate-passing incumbent is `>= +10%` OR
          non-overlapping paired `2t` one-sided block bootstrap `p < 0.10` (with positive `2t` delta `> 0`).
      Otherwise it automatically reduces dimensionality to retain the simpler gate-passing model.
    - When ZERO models pass Gates 1..5, `gate6_pass` is strictly `False` (`all_6_gates_pass = False`), and
      the diagnostic best-effort arm is chosen by highest `(gates_1_to_5_pass_count, Occam-filtered Calmar)`.
    """
    ordered = [str(a) for a in ladder_order if str(a) in gates_1_to_5_by_arm]
    if not ordered:
        raise ValueError("ladder_order produced zero matching arms in gates_1_to_5_by_arm")

    passing_arms = [a for a in ordered if bool(gates_1_to_5_by_arm[a].get("all_gates_1_to_5_pass", False))]
    ladder_steps: list[dict[str, Any]] = []
    occam_reduced = False

    if passing_arms:
        incumbent = passing_arms[0]
        for challenger in ordered[ordered.index(incumbent) + 1 :]:
            chal_pass_1_5 = bool(gates_1_to_5_by_arm[challenger].get("all_gates_1_to_5_pass", False))
            cal_inc = float(calmar_by_arm.get(incumbent, 0.0) or 0.0)
            cal_chal = float(calmar_by_arm.get(challenger, 0.0) or 0.0)
            cal_lift = (cal_chal - cal_inc) / max(1e-12, abs(cal_inc)) if abs(cal_inc) > 1e-12 else (1.0 if cal_chal > 0.0 else 0.0)
            pb = paired_bootstrap_fn(incumbent, challenger)
            d_2t = float(pb["paired_cluster_mean_delta_2t_r"])
            p_2t = float(pb["block_bootstrap_p_one_sided_2t"])
            p_cal_2t = float(pb.get("calendar_10d_block_p_one_sided_2t", 1.0))

            if not chal_pass_1_5:
                promoted = False
                reason = f"rejected_{challenger}: failed_gates_1_to_5 ({gates_1_to_5_by_arm[challenger]['gates_1_to_5_pass_count']}/5)"
            elif (cal_lift >= float(min_calmar_lift) - 1e-9) or ((d_2t > 0.0) and (p_2t < float(max_paired_2t_p))):
                promoted = True
                reason = f"promoted_{challenger}_over_{incumbent}: calmar_lift={cal_lift:+.2%}, paired_2t_delta={d_2t:+.4f}R, p={p_2t:.4f}"
            else:
                promoted = False
                occam_reduced = True
                reason = (
                    f"occam_reduced_to_{incumbent}_over_{challenger}: "
                    f"calmar_lift={cal_lift:+.2%} < +{min_calmar_lift:.0%} and paired_2t_p={p_2t:.4f} >= {max_paired_2t_p:.2f}"
                )

            ladder_steps.append(
                {
                    "incumbent_simpler_arm": incumbent,
                    "challenger_complex_arm": challenger,
                    "challenger_all_gates_1_to_5_pass": chal_pass_1_5,
                    "challenger_gates_1_to_5_pass_count": int(gates_1_to_5_by_arm[challenger]["gates_1_to_5_pass_count"]),
                    "incumbent_calmar": cal_inc,
                    "challenger_calmar": cal_chal,
                    "calmar_relative_lift": cal_lift,
                    "paired_2t_delta_r": d_2t,
                    "paired_2t_block_bootstrap_p_one_sided": p_2t,
                    "paired_2t_calendar_10d_p_one_sided": p_cal_2t,
                    "promoted": promoted,
                    "step_reason": reason,
                }
            )
            if promoted:
                incumbent = challenger

        winner_arm = incumbent
        gate6_pass = True
        verdict_reason = (
            f"occam_ladder_winner={winner_arm} (5/5 gates passed; "
            f"{'dimensionality_reduction_applied' if occam_reduced else 'highest_justified_complexity'})"
        )
    else:
        # Diagnostic Occam selection among non-passing arms (gate6_pass remains strictly False!)
        max_cnt = max(int(gates_1_to_5_by_arm[a]["gates_1_to_5_pass_count"]) for a in ordered)
        top_arms = [a for a in ordered if int(gates_1_to_5_by_arm[a]["gates_1_to_5_pass_count"]) == max_cnt]
        incumbent = top_arms[0]
        for challenger in top_arms[1:]:
            cal_inc = float(calmar_by_arm.get(incumbent, 0.0) or 0.0)
            cal_chal = float(calmar_by_arm.get(challenger, 0.0) or 0.0)
            cal_lift = (cal_chal - cal_inc) / max(1e-12, abs(cal_inc)) if abs(cal_inc) > 1e-12 else (1.0 if cal_chal > 0.0 else 0.0)
            pb = paired_bootstrap_fn(incumbent, challenger)
            d_2t = float(pb["paired_cluster_mean_delta_2t_r"])
            p_2t = float(pb["block_bootstrap_p_one_sided_2t"])
            p_cal_2t = float(pb.get("calendar_10d_block_p_one_sided_2t", 1.0))
            promoted = bool((cal_lift >= float(min_calmar_lift) - 1e-9) or ((d_2t > 0.0) and (p_2t < float(max_paired_2t_p))))
            if not promoted:
                occam_reduced = True
            ladder_steps.append(
                {
                    "incumbent_simpler_arm": incumbent,
                    "challenger_complex_arm": challenger,
                    "challenger_all_gates_1_to_5_pass": False,
                    "challenger_gates_1_to_5_pass_count": int(gates_1_to_5_by_arm[challenger]["gates_1_to_5_pass_count"]),
                    "incumbent_calmar": cal_inc,
                    "challenger_calmar": cal_chal,
                    "calmar_relative_lift": cal_lift,
                    "paired_2t_delta_r": d_2t,
                    "paired_2t_block_bootstrap_p_one_sided": p_2t,
                    "paired_2t_calendar_10d_p_one_sided": p_cal_2t,
                    "promoted": promoted,
                    "step_reason": f"no_arm_passed_all_5_gates_diagnostic_compare_{challenger}_vs_{incumbent}",
                }
            )
            if promoted:
                incumbent = challenger
        winner_arm = incumbent
        gate6_pass = False
        verdict_reason = (
            f"zero_arms_passed_gates_1_to_5 (best={winner_arm} at {max_cnt}/5 gates; Terminus Branch B falsification triggered)"
        )

    return {
        "pass": gate6_pass,
        "ladder_order": ordered,
        "passing_gates_1_to_5_arms": passing_arms,
        "occam_dimensionality_reduction_triggered": occam_reduced,
        "occam_selected_winner_arm": winner_arm,
        "verdict_reason": verdict_reason,
        "ladder_steps": ladder_steps,
    }


def synthesize_independent_sleeves(
    sleeves: Sequence[tuple[str, Mapping[str, Any], float]],
    *,
    eval_start_date: str,
    eval_end_date: str,
    universe_symbols: Sequence[str],
    trading_days_per_year: float = 244.0,
    allow_unnormalized_weights: bool = False,
) -> dict[str, Any]:
    """Exact daily mark-to-market synthesis of independent capital sleeves (zero slot-stealing, `KF-20`).

    Each sleeve report MUST be generated by `run_portfolio_simulation(..., include_accepted_ledger=True,
    include_daily_series=True)`. When `sum(weights) == 1.0`, every individual sleeve's `<= 1.0u` same-symbol
    cap and `<= 5.0u` unprotected cap mathematically guarantee whole-account caps `<= 1.0u` / `<= 5.0u`.
    """
    if not sleeves:
        raise ValueError("synthesize_independent_sleeves requires at least one sleeve")
    w_sum = float(sum(float(w) for _, _, w in sleeves))
    if any(float(w) <= 0.0 for _, _, w in sleeves):
        raise ValueError("All sleeve weights must be strictly positive")
    if not allow_unnormalized_weights and abs(w_sum - 1.0) > 1e-9:
        raise ValueError(f"Sleeve weights must sum to 1.0 (got {w_sum:.9f})")

    cal_set: set[str] = set()
    for s_name, s_rep, _ in sleeves:
        if "_daily_series" not in s_rep or "_accepted_ledger" not in s_rep:
            raise ValueError(
                f"Sleeve '{s_name}' missing '_daily_series' or '_accepted_ledger'; "
                "run_portfolio_simulation must be called with include_accepted_ledger=True, include_daily_series=True."
            )
        for ds in s_rep["_daily_series"]["cal_days"]:
            if eval_start_date <= ds <= eval_end_date:
                cal_set.add(ds)
    cal_days = sorted(cal_set)
    day_to_idx = {d: i for i, d in enumerate(cal_days)}
    n_days = len(cal_days)

    port_daily_rets = np.zeros(n_days, dtype=np.float64)
    port_daily_rets_2t = np.zeros(n_days, dtype=np.float64)
    port_closed_rets = np.zeros(n_days, dtype=np.float64)
    port_daily_r_add = np.zeros(n_days, dtype=np.float64)
    port_daily_r_add_2t = np.zeros(n_days, dtype=np.float64)
    port_has_exp = np.zeros(n_days, dtype=bool)
    subacct_eq = np.zeros(n_days, dtype=np.float64)

    aligned_rets_by_sleeve: dict[str, np.ndarray] = {}
    trade_keys_by_sleeve: dict[str, set[str]] = {}
    combined_trades: list[dict[str, Any]] = []
    max_theoretical_same_symbol_u = 0.0
    max_theoretical_unprot_u = 0.0

    for s_name, s_rep, w_raw in sleeves:
        w = float(w_raw)
        ds_obj = s_rep["_daily_series"]
        s_days = ds_obj["cal_days"]
        s_r1 = np.zeros(n_days, dtype=np.float64)
        s_r2 = np.zeros(n_days, dtype=np.float64)
        s_rc = np.zeros(n_days, dtype=np.float64)
        s_ra1 = np.zeros(n_days, dtype=np.float64)
        s_ra2 = np.zeros(n_days, dtype=np.float64)
        s_exp = np.zeros(n_days, dtype=bool)
        s_eq_aligned = np.ones(n_days, dtype=np.float64)

        day_map_eq: dict[int, float] = {}
        for j_s, d_str in enumerate(s_days):
            di = day_to_idx.get(d_str)
            if di is None:
                continue
            s_r1[di] = float(ds_obj["daily_rets"][j_s])
            s_r2[di] = float(ds_obj["daily_rets_2t"][j_s])
            s_rc[di] = float(ds_obj["closed_daily_rets"][j_s])
            s_ra1[di] = float(ds_obj["daily_r_additive"][j_s])
            s_ra2[di] = float(ds_obj["daily_r_additive_2t"][j_s])
            s_exp[di] = bool(ds_obj["day_has_exposure"][j_s])
            day_map_eq[di] = float(ds_obj["equity_curve"][j_s])

        last_eq = 1.0
        for di in range(n_days):
            if di in day_map_eq:
                last_eq = day_map_eq[di]
            s_eq_aligned[di] = last_eq

        port_daily_rets += w * s_r1
        port_daily_rets_2t += w * s_r2
        port_closed_rets += w * s_rc
        port_daily_r_add += w * s_ra1
        port_daily_r_add_2t += w * s_ra2
        port_has_exp |= s_exp
        subacct_eq += w * s_eq_aligned
        aligned_rets_by_sleeve[s_name] = s_r1

        ec = s_rep.get("execution_counts", {})
        max_theoretical_same_symbol_u += w * float(ec.get("peak_same_symbol_concurrent_units", 0.0))
        max_theoretical_unprot_u += w * float(ec.get("peak_concurrent_unprotected_units", 0.0))

        tkeys: set[str] = set()
        for row in s_rep["_accepted_ledger"]:
            tkeys.add(str(row["key"]))
            eff_u = w * float(row["risk_units"])
            combined_trades.append(
                {
                    "sleeve": s_name,
                    "weight": w,
                    "key": str(row["key"]),
                    "symbol": normalize_underlying_symbol(str(row.get("symbol") or row["key"].split("|")[0])),
                    "timeframe": str(row.get("timeframe", "")),
                    "entry_trading_day": str(row.get("entry_trading_day", "")),
                    "exit_trading_day": str(row.get("exit_trading_day", "")),
                    "exit_code": int(row.get("exit_code", 0)),
                    "exit_reason": str(row.get("exit_reason", "")),
                    "stop_overshoot_r": float(row.get("stop_overshoot_r", 0.0)),
                    "eff_risk_units": eff_u,
                    "net_1t_r": float(row["net_1t_r"]),
                    "net_2t_r": float(row["net_2t_r"]),
                    "eff_weighted_net_1t_r": eff_u * float(row["net_1t_r"]),
                    "eff_weighted_net_2t_r": eff_u * float(row["net_2t_r"]),
                }
            )
        trade_keys_by_sleeve[s_name] = tkeys

    equity_curve = np.cumprod(np.maximum(1e-8, 1.0 + port_daily_rets)) if n_days > 0 else np.ones(0, dtype=np.float64)
    equity_curve_2t = np.cumprod(np.maximum(1e-8, 1.0 + port_daily_rets_2t)) if n_days > 0 else np.ones(0, dtype=np.float64)
    closed_equity_curve = np.cumprod(np.maximum(1e-8, 1.0 + port_closed_rets)) if n_days > 0 else np.ones(0, dtype=np.float64)

    d_start_dt = dt.date.fromisoformat(eval_start_date[:10])
    d_end_dt = dt.date.fromisoformat(eval_end_date[:10])
    span_years = max((d_end_dt - d_start_dt).days + 1, 1) / 365.25

    def _curve_dd_metrics(eq_arr: np.ndarray) -> tuple[float, float, float, float | None, int]:
        if eq_arr.size == 0:
            return 1.0, 0.0, 0.0, None, 0
        fin = float(eq_arr[-1])
        cagr_v = float(fin ** (1.0 / span_years) - 1.0)
        pks = np.maximum.accumulate(np.concatenate([[1.0], eq_arr]))[1:]
        dds = np.maximum(0.0, (pks - eq_arr) / np.maximum(pks, 1e-12))
        mdd = float(np.max(dds))
        cal_v = float(cagr_v / mdd) if mdd > 1e-12 else None
        ldd = 0
        hwm_v = 1.0
        hwm_d = d_start_dt
        for di_c, ds_c in enumerate(cal_days):
            cd_c = dt.date.fromisoformat(ds_c)
            if eq_arr[di_c] >= hwm_v - 1e-12:
                hwm_v = float(eq_arr[di_c])
                hwm_d = cd_c
            else:
                ldd = max(ldd, (cd_c - hwm_d).days)
        return fin, cagr_v, mdd, cal_v, ldd

    final_eq, cagr, max_dd_pct, calmar_mar, longest_dd_days = _curve_dd_metrics(equity_curve)
    final_eq_2t, cagr_2t, max_dd_pct_2t, calmar_mar_2t, longest_dd_days_2t = _curve_dd_metrics(equity_curve_2t)
    _, _, max_dd_closed_pct, _, _ = _curve_dd_metrics(closed_equity_curve)
    calmar_closed = float(cagr / max_dd_closed_pct) if max_dd_closed_pct > 1e-12 else None
    sub_fin, sub_cagr, sub_mdd, sub_calmar, _ = _curve_dd_metrics(subacct_eq)

    peaks_eq = np.maximum.accumulate(np.concatenate([[1.0], equity_curve]))[1:] if n_days > 0 else np.ones(0)
    dd_pct_series = np.maximum(0.0, (peaks_eq - equity_curve) / np.maximum(peaks_eq, 1e-12)) if n_days > 0 else np.zeros(0)
    ulcer_index = float(np.sqrt(np.mean(dd_pct_series ** 2))) if n_days > 0 else 0.0

    if n_days >= 2 and float(np.std(port_daily_rets, ddof=1)) > 1e-12:
        sharpe_ann = float(np.mean(port_daily_rets) / np.std(port_daily_rets, ddof=1) * np.sqrt(trading_days_per_year))
    else:
        sharpe_ann = 0.0
    sortino_diag = compute_active_and_diluted_sortino(
        port_daily_rets, port_has_exp, trading_days_per_year=float(trading_days_per_year)
    )

    month_eq_end: dict[str, float] = {}
    for di_m, ds_m in enumerate(cal_days):
        month_eq_end[ds_m[:7]] = float(equity_curve[di_m])
    all_months: list[str] = []
    ym_cur = dt.date(d_start_dt.year, d_start_dt.month, 1)
    ym_end = dt.date(d_end_dt.year, d_end_dt.month, 1)
    while ym_cur <= ym_end:
        all_months.append(f"{ym_cur.year:04d}-{ym_cur.month:02d}")
        ym_cur = dt.date(ym_cur.year + 1, 1, 1) if ym_cur.month == 12 else dt.date(ym_cur.year, ym_cur.month + 1, 1)
    prev_m_eq = 1.0
    m_vals: list[float] = []
    for ym in all_months:
        cur_m_eq = month_eq_end.get(ym, prev_m_eq)
        m_vals.append((cur_m_eq - prev_m_eq) / max(prev_m_eq, 1e-12))
        prev_m_eq = cur_m_eq
    active_m_vals = [v for v in m_vals if abs(v) > 1e-12]
    monthly_wr_all = float(sum(1 for v in m_vals if v > 0.0) / max(1, len(m_vals)))
    monthly_wr_active = float(sum(1 for v in active_m_vals if v > 0.0) / max(1, len(active_m_vals))) if active_m_vals else 0.0

    # Combined weighted trade ledger metrics
    n_tr = len(combined_trades)
    if n_tr > 0:
        r1_unw = np.array([t["net_1t_r"] for t in combined_trades], dtype=np.float64)
        r2_unw = np.array([t["net_2t_r"] for t in combined_trades], dtype=np.float64)
        eff_u_arr = np.array([t["eff_risk_units"] for t in combined_trades], dtype=np.float64)
        r1_w = eff_u_arr * r1_unw
        r2_w = eff_u_arr * r2_unw
        tot_w_r1 = float(np.sum(r1_w))
        tot_w_r2 = float(np.sum(r2_w))
        winz_1t_r = compute_winsorized_top_pct_net_r(r1_unw, weights=eff_u_arr, top_pct=WINSOR_TOP_PCT, cap_r=WINSOR_PHASE1_TP_CAP_R)
        winz_2t_r = compute_winsorized_top_pct_net_r(r2_unw, weights=eff_u_arr, top_pct=WINSOR_TOP_PCT, cap_r=WINSOR_PHASE1_TP_CAP_R)
        k_drop = max(1, int(np.ceil(0.05 * n_tr))) if n_tr >= 5 else 0
        ex_top5_1t_r = float(np.sum(np.sort(r1_w)[:-k_drop])) if k_drop > 0 else tot_w_r1
        ex_top5_2t_r = float(np.sum(np.sort(r2_w)[:-k_drop])) if k_drop > 0 else tot_w_r2
        trade_wr_1t = float(np.sum(eff_u_arr[r1_unw > 0.0]) / max(1e-12, float(np.sum(eff_u_arr))))
        full_stops = [t for t in combined_trades if t["exit_reason"] in ("sl_initial", "sl_gap")]
        all_stops = [t for t in combined_trades if t["exit_code"] == -1]
        true_full_stop_rate = float(len(full_stops) / n_tr)
        mean_overshoot_r = float(np.mean([t["stop_overshoot_r"] for t in all_stops])) if all_stops else 0.0
    else:
        tot_w_r1 = tot_w_r2 = winz_1t_r = winz_2t_r = ex_top5_1t_r = ex_top5_2t_r = 0.0
        trade_wr_1t = true_full_stop_rate = mean_overshoot_r = 0.0

    cum_r_daily = np.cumsum(port_daily_r_add) if n_days > 0 else np.zeros(0)
    peaks_r = np.maximum.accumulate(np.concatenate([[0.0], cum_r_daily]))[1:] if n_days > 0 else np.zeros(0)
    max_dd_r = float(np.max(np.maximum(0.0, peaks_r - cum_r_daily))) if n_days > 0 else 0.0
    mar_r = float((tot_w_r1 / span_years) / max_dd_r) if max_dd_r > 1e-12 else None

    cum_r_daily_2t = np.cumsum(port_daily_r_add_2t) if n_days > 0 else np.zeros(0)
    peaks_r_2t = np.maximum.accumulate(np.concatenate([[0.0], cum_r_daily_2t]))[1:] if n_days > 0 else np.zeros(0)
    max_dd_r_2t = float(np.max(np.maximum(0.0, peaks_r_2t - cum_r_daily_2t))) if n_days > 0 else 0.0
    mar_r_2t = float((tot_w_r2 / span_years) / max_dd_r_2t) if max_dd_r_2t > 1e-12 else None

    all_univ = sorted({normalize_underlying_symbol(s) for s in universe_symbols} | {t["symbol"] for t in combined_trades})
    by_symbol: dict[str, dict[str, Any]] = {}
    sym_r1_list: list[float] = []
    for sym in all_univ:
        slst = [t for t in combined_trades if t["symbol"] == sym]
        sr1 = float(sum(t["eff_weighted_net_1t_r"] for t in slst))
        sr2 = float(sum(t["eff_weighted_net_2t_r"] for t in slst))
        sym_r1_list.append(sr1)
        by_symbol[sym] = {
            "n_sleeve_trades": len(slst),
            "eff_risk_units_sum": float(sum(t["eff_risk_units"] for t in slst)),
            "total_weighted_net_1t_r": round(sr1, 4),
            "total_weighted_net_2t_r": round(sr2, 4),
        }
    sym_arr = np.sort(np.asarray(sym_r1_list, dtype=np.float64))
    median_sym_r1 = float(np.median(sym_arr)) if sym_arr.size > 0 else 0.0
    ex_top2_sym_r1 = float(np.sum(sym_arr[:-2])) if sym_arr.size > 2 else 0.0
    n_pos_syms = int(np.sum(sym_arr > 0.0))

    by_tf: dict[str, dict[str, Any]] = {}
    for tf_k in sorted({t["timeframe"] for t in combined_trades}):
        tlst = [t for t in combined_trades if t["timeframe"] == tf_k]
        by_tf[tf_k] = {
            "n_sleeve_trades": len(tlst),
            "eff_risk_units_sum": round(float(sum(t["eff_risk_units"] for t in tlst)), 4),
            "total_weighted_net_1t_r": round(float(sum(t["eff_weighted_net_1t_r"] for t in tlst)), 4),
            "total_weighted_net_2t_r": round(float(sum(t["eff_weighted_net_2t_r"] for t in tlst)), 4),
        }

    years_all = sorted({ds[:4] for ds in cal_days})
    by_year: dict[str, dict[str, Any]] = {}
    prev_yr_eq = 1.0
    prev_yr_eq_2t = 1.0
    for yy in years_all:
        yr_idx = [i for i, ds in enumerate(cal_days) if ds.startswith(yy)]
        yr_eq = equity_curve[yr_idx]
        yr_eq_2t = equity_curve_2t[yr_idx]
        yr_end = float(yr_eq[-1]) if yr_eq.size > 0 else prev_yr_eq
        yr_end_2t = float(yr_eq_2t[-1]) if yr_eq_2t.size > 0 else prev_yr_eq_2t
        yr_ret = (yr_end - prev_yr_eq) / max(prev_yr_eq, 1e-12)
        yr_ret_2t = (yr_end_2t - prev_yr_eq_2t) / max(prev_yr_eq_2t, 1e-12)
        yr_pks = np.maximum.accumulate(np.concatenate([[prev_yr_eq], yr_eq]))[1:] if yr_eq.size > 0 else np.ones(0)
        yr_mdd = float(np.max(np.maximum(0.0, (yr_pks - yr_eq) / np.maximum(yr_pks, 1e-12)))) if yr_eq.size > 0 else 0.0
        prev_yr_eq = yr_end
        prev_yr_eq_2t = yr_end_2t
        ytr = [t for t in combined_trades if t["entry_trading_day"].startswith(yy)]
        by_year[yy] = {
            "n_sleeve_trades": len(ytr),
            "total_weighted_net_1t_r": round(float(sum(t["eff_weighted_net_1t_r"] for t in ytr)), 4),
            "total_weighted_net_2t_r": round(float(sum(t["eff_weighted_net_2t_r"] for t in ytr)), 4),
            "return_pct": round(float(yr_ret), 6),
            "return_pct_2t": round(float(yr_ret_2t), 6),
            "max_dd_pct": round(float(yr_mdd), 6),
        }

    # Cross-sleeve daily return correlation & exact entry-key overlap
    s_names = [s_name for s_name, _, _ in sleeves]
    pairwise_orthogonality: dict[str, dict[str, Any]] = {}
    for i_a in range(len(s_names)):
        for i_b in range(i_a + 1, len(s_names)):
            na, nb = s_names[i_a], s_names[i_b]
            ra, rb = aligned_rets_by_sleeve[na], aligned_rets_by_sleeve[nb]
            if ra.size >= 2 and float(np.std(ra)) > 1e-12 and float(np.std(rb)) > 1e-12:
                corr_ab = float(np.corrcoef(ra, rb)[0, 1])
            else:
                corr_ab = 0.0
            ka, kb = trade_keys_by_sleeve[na], trade_keys_by_sleeve[nb]
            inter = len(ka & kb)
            union = len(ka | kb)
            pairwise_orthogonality[f"{na}__vs__{nb}"] = {
                "daily_return_pearson_corr": round(corr_ab, 4),
                "shared_exact_entry_keys": int(inter),
                "union_entry_keys": int(union),
                "entry_key_jaccard": round(float(inter / max(1, union)), 4),
            }

    unique_entry_keys = set().union(*trade_keys_by_sleeve.values()) if trade_keys_by_sleeve else set()

    return {
        "weights": {s_name: float(w) for s_name, _, w in sleeves},
        "eval_span": {
            "start_date": eval_start_date,
            "end_date": eval_end_date,
            "years": round(span_years, 4),
            "n_trading_days": n_days,
            "n_active_position_days": int(sortino_diag["n_active_days"]),
            "active_position_day_fraction": float(sortino_diag["active_position_day_fraction"]),
        },
        "risk_bounds": {
            "weight_sum": round(w_sum, 6),
            "max_theoretical_same_symbol_units": round(max_theoretical_same_symbol_u, 6),
            "max_theoretical_unprotected_units": round(max_theoretical_unprot_u, 6),
            "n_total_sleeve_trades": n_tr,
            "n_unique_entry_keys": len(unique_entry_keys),
        },
        "account_metrics_7": {
            "final_equity_mult": final_eq,
            "total_return_pct": final_eq - 1.0,
            "cagr": cagr,
            "max_dd_hwm_pct": max_dd_pct,
            "max_dd_closed_pct": max_dd_closed_pct,
            "ulcer_index": ulcer_index,
            "calmar_mar": calmar_mar,
            "calmar_closed": calmar_closed,
            "longest_dd_days": int(longest_dd_days),
            "sharpe_daily_ann": sharpe_ann,
            "sortino_active_ann": float(sortino_diag["sortino_active_ann"]),
            "sortino_all_days_diluted": float(sortino_diag["sortino_all_days_diluted"]),
            "monthly_win_rate_all": monthly_wr_all,
            "monthly_win_rate_active": monthly_wr_active,
            "cagr_2t": cagr_2t,
            "max_dd_hwm_pct_2t": max_dd_pct_2t,
            "calmar_mar_2t": calmar_mar_2t,
            "longest_dd_days_2t": int(longest_dd_days_2t),
            "subaccount_unrebalanced_final_equity": sub_fin,
            "subaccount_unrebalanced_cagr": sub_cagr,
            "subaccount_unrebalanced_max_dd_hwm_pct": sub_mdd,
            "subaccount_unrebalanced_calmar_mar": sub_calmar,
        },
        "constitution_metrics_7": {
            "total_weighted_net_1t_r": tot_w_r1,
            "total_weighted_net_2t_r": tot_w_r2,
            "trade_weighted_win_rate_1t": trade_wr_1t,
            "max_dd_r": max_dd_r,
            "mar_r": mar_r,
            "max_dd_r_2t": max_dd_r_2t,
            "mar_r_2t": mar_r_2t,
            "longest_dd_days": int(longest_dd_days),
            "winsorized_top5pct_trades_net_1t_r": winz_1t_r,
            "winsorized_top5pct_trades_net_2t_r": winz_2t_r,
            "ex_top5pct_trades_net_1t_r": ex_top5_1t_r,
            "ex_top5pct_trades_net_2t_r": ex_top5_2t_r,
            "true_full_stop_rate": true_full_stop_rate,
            "mean_stop_overshoot_r": mean_overshoot_r,
            "n_universe_symbols": len(all_univ),
            "n_positive_symbols": n_pos_syms,
            "median_symbol_net_1t_r": median_sym_r1,
            "ex_top2_symbols_net_1t_r": ex_top2_sym_r1,
            "n_positive_years": sum(1 for v in by_year.values() if v["return_pct"] > 0.0),
            "n_total_years": len(by_year),
        },
        "pairwise_orthogonality": pairwise_orthogonality,
        "by_timeframe": by_tf,
        "by_year": by_year,
        "by_symbol": by_symbol,
    }
