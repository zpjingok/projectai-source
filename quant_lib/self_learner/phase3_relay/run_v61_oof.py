"""Stage B Single-Shot Purged Walk-Forward OOF Audit CLI (`run_v61_oof.py`, v6.1 Stage-1).

Strictly locked to `<= 2024-12-31` (`0` consumption of `OOT_2025` / `Vault_2026` cartridges):
- Reuses `v5.9.3` real main-contract synthesis + `D-75` 5m sub-bar lock + `C-05` limit-lock deferral,
  `scale_isomorphic_dedup.py`, and `v6.0.3` 18D pure-OHLC core + Active-3-Seat FSM masks.
- Evaluates BOTH:
  1. Primary Track: Active 3 Seats (`F01_YOUTH_VIGOR | F09_BOX_BREAKOUT | PRE_C_RIVER_SQUAT`)
  2. Control Track: Full Wide-Aperture Candidate Pool
  across Domestic Real Main Contracts (`30m, 60m, 120m`, `CONSTITUTIONAL_ALL_15`, `2016–2024`,
  plus matching Domestic Index retention benchmark) and MT4 (`30m, 60m, 240m`, `XAUUSD/OILUSD`, `2021–2024`).
- Compares 4 arms on identical causal wave-deduped & non-overlapping event pools:
  1. `arm_trail3p`: 100% hold `v5.9.3` 3p wide chandelier
  2. `arm_fixed2r`: 100% fixed `-1R / +2R` box
  3. `arm_regime_only`: 3-tier dynamic regime router (no scratch)
  4. `arm_v61_full`: 3-tier dynamic regime router + per-regime `k*` active scratch (2-lot & 1-lot compat)
- Delivers 4 white-box audit artifacts under `runs/v61_phase3_relay_oof/`:
  1. `scratch_laws_report.md`
  2. `regime_relay_comparison.json`
  3. `monthly_compound_ledger.json`
  4. `audit_manifest.json`
"""
from __future__ import annotations

import argparse
import datetime as dt
import gc
import json
import resource
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..archive_audit import (
    _load_contract_bar_arrays,
    _parse_date_wall_end_excl,
    _parse_date_wall_start,
    _prepend_ratio_anchored_index_warmup,
    load_cont_quote_segments,
    resolve_contract_dir,
)
from ..data_guard import (
    DESIGN_2025_START_TS,
    DataBoundaryViolation,
    OHLCVSeries,
    SHANGHAI_UTC_OFFSET_SEC,
    aggregate_1m_df_to_session_bars,
    archive_symbol_dir_name,
    build_ohlc_series_from_arrays,
    get_or_build_cost_spec,
    load_cost_specs,
    load_mt4_sqlite_series,
    load_tq_archive_series,
    slice_ohlc_series_to_close_cutoff,
)
from ..exit_learner import is_next_open_blocked_by_limit_lock, normalize_underlying_symbol
from ..phase3_atlas import LeakageGuardError
from ..phase3_atlas.atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    MT4_2021_START_UTC,
    MT4_2025_START_UTC,
    SESSION_BAR_TFS,
    _calibrate_subbar_break_profile,
    _detect_wide_aperture_candidates,
    _tf_to_minutes,
    simulate_candidate_event_outcomes,
)
from ..phase3_atlas.fsm_runner_stop_dissector import extract_11fsm_substate_masks
from ..phase3_atlas.wide_context_features import (
    CORE_18_FEATURE_NAMES,
    SeriesFeatureCache,
    compute_wide_context_18d,
)
from .scale_isomorphic_dedup import aggregate_wave_cluster_means, assign_causal_wave_clusters
from .compound_objective import (
    CompoundMetrics,
    assert_pre2025_boundary,
    compute_constitutional_breakdown,
    day_cluster_paired_bootstrap_p,
    evaluate_compound_metrics,
    score_compound_candidates,
)
from .entry_meta_learner import (
    DEFAULT_V60_ATLAS_DIR,
    EntryMetaLearner,
    V60AtlasBaseline,
    load_v60_atlas_baseline,
)
from .portfolio_sim_v61 import (
    PortfolioTradeCandidate,
    simulate_v61_portfolio,
)
from .regime_exit_router import (
    F18,
    FoldRegimeQuantiles,
    REGIME_I_ID,
    REGIME_II_ID,
    REGIME_III_ID,
    RegimeRegistry,
    WaveRelayEngine,
    _compute_sma_causal,
    _resolve_tp_for_policy,
    compute_launch_score,
    fit_fold_regime_quantiles,
    simulate_regime_exit_trade,
)
from .scratch_timing_learner import (
    PostEntryTrajectory,
    RegimeScratchRule,
    ScratchTimingLearner,
    ScratchTrainingSample,
    extract_post_entry_trajectory,
    render_scratch_laws_report_md,
)

# Active 3 seats bitmask in `extract_11fsm_substate_masks`:
#   bit 0 = F01_YOUTH_VIGOR, bit 26 = F09_BOX_BREAKOUT, bit 32 = PRE_C_RIVER_SQUAT
BIT_ACTIVE3 = (np.uint64(1) << np.uint64(0)) | (np.uint64(1) << np.uint64(26)) | (np.uint64(1) << np.uint64(32))

DEFAULT_ARCHIVE_ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research/market-data/tq-pro-archive")
DEFAULT_MT4_SQLITE = Path("/Users/zpjing/Downloads/ProjectAI/S_Research/market-data/curated/mt4/live-bars/closed_bars.sqlite3")
DEFAULT_OUTPUT_DIR = Path("/Users/zpjing/Downloads/ProjectAI/S_Research/runs/v61_phase3_relay_oof")


@dataclass
class RelayChildLeg:
    """Strictly causal Wave-Relay follow-up leg (`leg_index` in {2, 3}) triggered by `WaveRelayEngine`."""

    leg_index: int
    next_ladder: tuple[int, int, int]
    decision_close_ts: int
    entry_ts: int
    exit_ts: int
    hold_bars: int
    initial_stop_ticks: float
    relay_risk_u: float
    base_risk_u_at_entry: float
    net_1t: float
    net_2t: float
    exit_reason: str
    tp_r: float
    x18: np.ndarray  # shape (18,) float32
    trajectory: PostEntryTrajectory
    subbar_incomplete: bool


@dataclass
class RelayEvent:
    symbol: str
    contract: str
    timeframe: str
    ma_fms: tuple[int, int, int]
    decision_close_ts: int
    entry_ts: int
    direction: int
    initial_stop_ticks: float
    is_active3: bool
    x18: np.ndarray  # shape (18,)
    # Baseline arms (1t & 2t)
    trail3p_1t: float
    trail3p_2t: float
    trail3p_hold_bars: int
    trail3p_exit_ts: int
    fixed2r_1t: float
    fixed2r_2t: float
    fixed2r_hold_bars: int
    fixed2r_exit_ts: int
    # Pre-simulated regime holds (no scratch): regime_id -> dict(net_1t_2l, ..., tp_r, breakeven_ts, ...)
    regime_holds: dict[str, dict[str, Any]]
    trajectory: PostEntryTrajectory
    subbar_incomplete: bool
    # Pre-scanned causal Wave-Relay follow-up legs per parent regime (`REGIME_II_ID`, `REGIME_III_ID`)
    relay_legs: dict[str, list[RelayChildLeg]]

    @property
    def contract_code(self) -> str:
        return self.symbol

    @property
    def initial_risk_sigma(self) -> float:
        return self.initial_stop_ticks

    @property
    def entry_edge_score(self) -> float:
        return 1.0 if self.is_active3 else 0.0


def _scan_series_to_relay_events(
    series: OHLCVSeries,
    *,
    contract_label: str,
    cutoff_close_ts: int,
    sub_series: OHLCVSeries | None = None,
    min_warmup: int = 260,
    min_stop_ticks: float = 10.0,
) -> tuple[list[RelayEvent], dict[str, int]]:
    counts = {
        "scanned": 0,
        "filtered_stop_lt_10": 0,
        "blocked_limit_lock": 0,
        "subbar_incomplete": 0,
    }
    if series.n <= min_warmup + 2:
        return [], counts
    if int(series.close_ts[-1]) > int(cutoff_close_ts):
        raise LeakageGuardError(
            f"Series {series.symbol} {series.timeframe} close_ts={int(series.close_ts[-1])} > cutoff={cutoff_close_ts}"
        )

    cache = SeriesFeatureCache.from_series(series)
    ew = np.asarray(series.eval_window_mask, dtype=bool)
    cands = _detect_wide_aperture_candidates(cache, ew, min_warmup=min_warmup, dedup_bars=4)
    if not cands:
        return [], counts

    fsm_masks = extract_11fsm_substate_masks(series.open, series.high, series.low, series.close)
    sub_profile = (
        _calibrate_subbar_break_profile(sub_series, parent_series=series)
        if (sub_series is not None and sub_series.n > 0)
        else None
    )

    # Precompute SMAs once per series for fast regime & Wave-Relay scanning
    ma_cache: dict[int, np.ndarray] = {}
    for p_ma in (5, 10, 20, 35, 50):
        ma_cache[p_ma] = _compute_sma_causal(series.close, p_ma)

    reg = RegimeRegistry()
    seed_specs = {rid: reg.get(rid) for rid in (REGIME_I_ID, REGIME_II_ID, REGIME_III_ID)}
    relay_spec_ii = seed_specs[REGIME_II_ID]

    tick = max(float(series.cost_spec.tick), 1e-12)
    c2_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))
    events: list[RelayEvent] = []

    def _scan_relay_chain_for_parent(
        *,
        parent_rid: str,
        parent_ex: Any,
        sgn_i: int,
        init_ladder: tuple[int, int, int],
        r_struct_parent: float,
    ) -> list[RelayChildLeg]:
        """Causally scan up to `max_relay_legs=3` (legs 2 & 3) via `WaveRelayEngine`."""
        rp = seed_specs[parent_rid].relay_policy
        if not rp.allow_relay:
            return []
        eng = WaveRelayEngine(registry=reg)
        is_r3 = parent_rid == REGIME_III_ID
        if is_r3:
            if not parent_ex.runner_first_half_exited or parent_ex.breakeven_bar_idx is None or parent_ex.breakeven_ts is None:
                return []
            start_bar = int(parent_ex.breakeven_bar_idx)
            start_ts = int(parent_ex.breakeven_ts)
            realized_for_watch = float(seed_specs[REGIME_III_ID].exit_policy.split_tp1_r)
            has_runner = True
            r_half_exited = True
            r_stop_r = float(parent_ex.runner_stop_r)
        else:
            start_bar = int(parent_ex.exit_bar_idx)
            start_ts = int(parent_ex.exit_ts)
            realized_for_watch = float(parent_ex.net_2t_2lot)
            has_runner = False
            r_half_exited = False
            r_stop_r = -1.0

        ws = eng.activate_watch(
            symbol=series.code,
            direction=sgn_i,
            regime_id=parent_rid,
            prev_ladder=init_ladder,
            exit_bar_idx=start_bar,
            exit_ts=start_ts,
            realized_r=realized_for_watch,
            wave_extreme_px=float(parent_ex.wave_extreme_px),
            leg_index=1,
            has_active_runner=has_runner,
            runner_first_half_exited=r_half_exited,
            runner_stop_r=r_stop_r,
            cost_2t_r=float(c2_px / max(r_struct_parent, 1e-12)),
        )
        if ws is None:
            return []

        legs: list[RelayChildLeg] = []
        cur_ws = ws
        while cur_ws is not None:
            trig = None
            scan_lo = max(cur_ws.watch_start_idx + 2, 0)
            scan_hi = min(series.n - 2, cur_ws.watch_expire_idx)
            req_u = 0.5 if cur_ws.has_active_runner else 1.0
            for b_i in range(scan_lo, scan_hi + 1):
                if int(series.close_ts[b_i]) > int(cutoff_close_ts):
                    break
                trig = eng.check_reentry_at_bar(
                    series,
                    b_i,
                    series.code,
                    sgn_i,
                    atr14_arr=cache.atr14,
                    ma_cache=ma_cache,
                    requested_relay_u=req_u,
                )
                if trig is not None:
                    break
            if trig is None:
                break

            t_rel = int(trig.bar_idx)
            if t_rel + 1 >= series.n:
                break
            if bool(series.limit_lock_dir is not None and np.any(series.limit_lock_dir != 0)):
                if is_next_open_blocked_by_limit_lock(series, t_rel, sgn_i):
                    break

            x18_rel = compute_wide_context_18d(cache, t_rel, sgn_i, fms=trig.next_ladder)
            if not bool(np.all(np.isfinite(x18_rel))):
                break
            atr_rel = max(float(cache.atr14[t_rel]), 1e-12)
            r_rel = float(trig.r_struct_relay)
            f_rel = int(trig.next_ladder[0])
            m_wall_rel = float(x18_rel[F18["dist_to_macro_ma_wall_atr"]])

            # Relay leg executes under standard swing-harvest (`REGIME_II`) with its own tight R_0_relay & trajectory
            traj_rel = extract_post_entry_trajectory(
                series,
                t_rel,
                sgn_i,
                r_rel,
                f_rel,
                atr_rel,
                sub_series=sub_series,
                sub_profile=sub_profile,
                ma_fast_arr=ma_cache.get(f_rel),
                tp_guard_r=None,
            )
            ex_rel = simulate_regime_exit_trade(
                series,
                t_rel,
                sgn_i,
                r_rel,
                f_rel,
                atr_rel,
                m_wall_rel,
                regime_spec=relay_spec_ii,
                scratch_decision_k=None,
                sub_series=sub_series,
                sub_profile=sub_profile,
                ma_fast_arr=ma_cache.get(f_rel),
            )
            legs.append(
                RelayChildLeg(
                    leg_index=int(trig.leg_index),
                    next_ladder=trig.next_ladder,
                    decision_close_ts=int(series.close_ts[t_rel]),
                    entry_ts=int(series.open_ts[t_rel + 1]),
                    exit_ts=int(ex_rel.exit_ts),
                    hold_bars=int(ex_rel.hold_bars),
                    initial_stop_ticks=float(r_rel / tick),
                    relay_risk_u=float(trig.relay_risk_u),
                    base_risk_u_at_entry=0.0,  # Guaranteed 0.0u by WaveRelayEngine lock!
                    net_1t=float(ex_rel.net_1t_2lot),
                    net_2t=float(ex_rel.net_2t_2lot),
                    exit_reason=str(ex_rel.exit_reason),
                    tp_r=float(relay_spec_ii.exit_policy.tp_r),
                    x18=np.asarray(x18_rel, dtype=np.float32),
                    trajectory=traj_rel,
                    subbar_incomplete=bool(traj_rel.subbar_incomplete or ex_rel.subbar_incomplete),
                )
            )
            if int(trig.leg_index) >= int(rp.max_relay_legs):
                break
            # Chain leg 3 only if leg 2 also exited flat with >= min_realized_r
            cur_ws = eng.activate_watch(
                symbol=series.code,
                direction=sgn_i,
                regime_id=REGIME_II_ID,
                prev_ladder=trig.next_ladder,
                exit_bar_idx=int(ex_rel.exit_bar_idx),
                exit_ts=int(ex_rel.exit_ts),
                realized_r=float(ex_rel.net_2t_2lot),
                wave_extreme_px=float(ex_rel.wave_extreme_px),
                leg_index=int(trig.leg_index),
                has_active_runner=False,
                runner_first_half_exited=False,
                runner_stop_r=-1.0,
                cost_2t_r=float(c2_px / max(r_rel, 1e-12)),
            )
        return legs

    for t_idx, sgn, lad in cands:
        if int(series.close_ts[t_idx]) > int(cutoff_close_ts):
            raise LeakageGuardError(f"Candidate close_ts={int(series.close_ts[t_idx])} exceeded cutoff!")
        if t_idx + 1 >= series.n:
            continue
        counts["scanned"] += 1
        f_p = int(lad[0])
        lo_st = max(0, t_idx - f_p - 2)
        c_t = float(series.close[t_idx])
        if sgn == 1:
            struct_dist = c_t - float(np.min(series.low[lo_st : t_idx + 1])) + tick
        else:
            struct_dist = float(np.max(series.high[lo_st : t_idx + 1])) - c_t + tick
        atr_t = float(cache.atr14[t_idx])
        r_struct = max(struct_dist, 0.5 * atr_t)
        stop_ticks = r_struct / tick
        if stop_ticks < float(min_stop_ticks):
            counts["filtered_stop_lt_10"] += 1
            continue

        blocked = bool(
            is_next_open_blocked_by_limit_lock(series, t_idx, sgn)
            if bool(series.limit_lock_dir is not None and np.any(series.limit_lock_dir != 0))
            else False
        )
        if blocked:
            counts["blocked_limit_lock"] += 1
            continue  # C-05: rejected limit-lock order never fills

        x18 = compute_wide_context_18d(cache, t_idx, sgn, fms=lad)
        if not bool(np.all(np.isfinite(x18))):
            continue

        is_a3 = bool((fsm_masks[int(sgn)][t_idx] & BIT_ACTIVE3) != np.uint64(0))
        macro_wall_atr = float(x18[F18["dist_to_macro_ma_wall_atr"]])

        # Baseline arms (exact v6.0.3 next_open + D-75 + C-05) with exact trading-bar counts (zero weekend inflation)
        sim = simulate_candidate_event_outcomes(
            series, t_idx, sgn, r_struct, sub_series=sub_series, sub_profile=sub_profile
        )
        t3_exit_idx = min(series.n - 1, int(np.searchsorted(series.close_ts, int(sim["trail3p_exit_ts"]), side="left")))
        f2_exit_idx = min(series.n - 1, int(np.searchsorted(series.close_ts, int(sim["fixed2r_exit_ts"]), side="left")))
        t3_hb = max(1, int(t3_exit_idx - t_idx))
        f2_hb = max(1, int(f2_exit_idx - t_idx))

        # Post-entry k=1..8 causal trajectory (tp_guard_r=None -> NO cross-regime TP distortion!)
        traj = extract_post_entry_trajectory(
            series,
            t_idx,
            sgn,
            r_struct,
            f_p,
            atr_t,
            sub_series=sub_series,
            sub_profile=sub_profile,
            ma_fast_arr=ma_cache.get(f_p),
            tp_guard_r=None,
        )

        # Pre-simulate no-scratch exit outcomes & causal Wave-Relay chains for each seed regime
        reg_holds: dict[str, dict[str, Any]] = {}
        relay_legs_map: dict[str, list[RelayChildLeg]] = {}
        any_sb = bool(sim["subbar_incomplete"] or traj.subbar_incomplete)
        for rid, sp in seed_specs.items():
            ex = simulate_regime_exit_trade(
                series,
                t_idx,
                sgn,
                r_struct,
                f_p,
                atr_t,
                macro_wall_atr,
                regime_spec=sp,
                scratch_decision_k=None,
                sub_series=sub_series,
                sub_profile=sub_profile,
                ma_fast_arr=ma_cache.get(f_p),
            )
            if ex.subbar_incomplete:
                any_sb = True
            eff_tp_r = (
                float(sp.exit_policy.split_tp1_r)
                if sp.exit_policy.policy_mode == "apex_split"
                else _resolve_tp_for_policy(
                    sp.exit_policy, min_wall_atr=macro_wall_atr, atr14_t=atr_t, r_struct=r_struct
                )
            )
            reg_holds[rid] = {
                "net_1t_2l": ex.net_1t_2lot,
                "net_2t_2l": ex.net_2t_2lot,
                "net_1t_1l": ex.net_1t_1lot,
                "net_2t_1l": ex.net_2t_1lot,
                "hb": ex.hold_bars,
                "exit_ts": ex.exit_ts,
                "hb_1l": ex.hold_bars_1lot if ex.hold_bars_1lot > 0 else ex.hold_bars,
                "exit_ts_1l": ex.exit_ts_1lot if ex.exit_ts_1lot > 0 else ex.exit_ts,
                "breakeven_ts": ex.breakeven_ts,
                "tp_r": float(eff_tp_r),
                "reason": ex.exit_reason,
            }
            if sp.relay_policy.allow_relay:
                c_legs = _scan_relay_chain_for_parent(
                    parent_rid=rid,
                    parent_ex=ex,
                    sgn_i=int(sgn),
                    init_ladder=(int(lad[0]), int(lad[1]), int(lad[2])),
                    r_struct_parent=r_struct,
                )
                if c_legs:
                    if any(cl.subbar_incomplete for cl in c_legs):
                        any_sb = True
                    relay_legs_map[rid] = c_legs

        if any_sb:
            counts["subbar_incomplete"] += 1

        events.append(
            RelayEvent(
                symbol=series.code,
                contract=contract_label,
                timeframe=series.timeframe,
                ma_fms=tuple(int(x) for x in lad),
                decision_close_ts=int(series.close_ts[t_idx]),
                entry_ts=int(series.open_ts[t_idx + 1]),
                direction=int(sgn),
                initial_stop_ticks=float(stop_ticks),
                is_active3=is_a3,
                x18=np.asarray(x18, dtype=np.float32),
                trail3p_1t=float(sim["trail3p_net_1t"]),
                trail3p_2t=float(sim["trail3p_net_2t"]),
                trail3p_hold_bars=t3_hb,
                trail3p_exit_ts=int(sim["trail3p_exit_ts"]),
                fixed2r_1t=float(sim["fixed2r_net_1t"]),
                fixed2r_2t=float(sim["fixed2r_net_2t"]),
                fixed2r_hold_bars=f2_hb,
                fixed2r_exit_ts=int(sim["fixed2r_exit_ts"]),
                regime_holds=reg_holds,
                trajectory=traj,
                subbar_incomplete=any_sb,
                relay_legs=relay_legs_map,
            )
        )

    return events, counts


def _worker_scan_domestic_symbol(args: tuple[Any, ...]) -> dict[str, Any]:
    sym, archive_root_str, timeframes, start_date, end_date = args
    root = Path(archive_root_str)
    cutoff_ts = _parse_date_wall_end_excl(end_date)
    if cutoff_ts > DESIGN_2025_START_TS:
        raise LeakageGuardError(f"Domestic cutoff {cutoff_ts} > DESIGN_2025_START_TS")

    specs = load_cost_specs()
    spec = get_or_build_cost_spec(sym, cost_specs=specs)
    data_cutoff = f"{end_date} 23:59:59"
    start_year = max(2015, int(str(start_date)[:4]) - 1)

    contract_events: list[RelayEvent] = []
    index_events: list[RelayEvent] = []
    agg_counts = {"scanned": 0, "filtered_stop_lt_10": 0, "blocked_limit_lock": 0, "subbar_incomplete": 0, "segments": 0}

    # 1. Load continuous index series per TF (both for warmup AND for Gate 5 index retention benchmark)
    idx_by_tf: dict[str, OHLCVSeries] = {}
    for tf in timeframes:
        try:
            ser_idx = load_tq_archive_series(
                root, sym, tf, source="auto", allow_2026=False, data_cutoff=data_cutoff,
                cost_specs=specs, train_start_year=start_year, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=700,
            )
            idx_by_tf[tf] = ser_idx
            # Also scan continuous index track in [start_date, end_date]
            seg_s = _parse_date_wall_start(start_date)
            ew_idx = (ser_idx.open_ts >= seg_s) & (ser_idx.close_ts <= cutoff_ts)
            ser_eval = OHLCVSeries(
                symbol=ser_idx.symbol, code=sym, timeframe=tf, tf_seconds=ser_idx.tf_seconds,
                open_ts=ser_idx.open_ts, close_ts=ser_idx.close_ts, open=ser_idx.open,
                high=ser_idx.high, low=ser_idx.low, close=ser_idx.close,
                is_limit_lock=ser_idx.is_limit_lock, cost_spec=ser_idx.cost_spec,
                limit_lock_dir=ser_idx.limit_lock_dir, eval_window_mask=ew_idx,
            )
            ievs, _ = _scan_series_to_relay_events(ser_eval, contract_label=f"{sym}:INDEX", cutoff_close_ts=cutoff_ts)
            index_events.extend(ievs)
        except (FileNotFoundError, DataBoundaryViolation):
            continue

    # 2. Scan real main-contract segments with 5m sub-bar lock
    try:
        segs = load_cont_quote_segments(root, sym, start_date=start_date, end_date=end_date)
    except FileNotFoundError:
        segs = []

    c_sym_root = root / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
    if c_sym_root.is_dir():
        for contract_code, d0, d1 in segs:
            cdir = resolve_contract_dir(c_sym_root, contract_code, d0, d1)
            if cdir is None:
                continue
            seg_start_ts = _parse_date_wall_start(d0)
            seg_end_ts = min(_parse_date_wall_end_excl(d1), cutoff_ts)
            if seg_end_ts <= seg_start_ts:
                continue
            agg_counts["segments"] += 1

            df_1m: pd.DataFrame | None = None
            sub_1m_ser: OHLCVSeries | None = None
            f_1m = cdir / "1m.parquet"
            if f_1m.is_file():
                try:
                    tmp = pd.read_parquet(f_1m, columns=["datetime", "open", "high", "low", "close"])
                    if not tmp.empty:
                        df_1m = tmp
                        if "15m" in timeframes:
                            # Section 2.2: 15m MUST use 1m sub-bars for D-75 intra-bar verification
                            s1o, s1c, s1op, s1hp, s1lp, s1cp, _ = _load_contract_bar_arrays(cdir, "1m", sym)
                            sub_1m_ser = build_ohlc_series_from_arrays(
                                symbol=contract_code, timeframe="1m", open_ts=s1o, open_p=s1op,
                                high_p=s1hp, low_p=s1lp, close_p=s1cp, cost_spec=spec, close_ts=s1c,
                                is_24x7=False, has_price_limits=True,
                            )
                            sub_1m_ser = slice_ohlc_series_to_close_cutoff(sub_1m_ser, cutoff_ts)
                except Exception:
                    df_1m = None
                    sub_1m_ser = None

            sub_5m_ser: OHLCVSeries | None = None
            f_5m = cdir / "5m.parquet"
            if f_5m.is_file():
                try:
                    so_ts, sc_ts, so_p, sh_p, sl_p, sc_p, _ = _load_contract_bar_arrays(cdir, "5m", sym)
                    sub_5m_ser = build_ohlc_series_from_arrays(
                        symbol=contract_code, timeframe="5m", open_ts=so_ts, open_p=so_p,
                        high_p=sh_p, low_p=sl_p, close_p=sc_p, cost_spec=spec, close_ts=sc_ts,
                        is_24x7=False, has_price_limits=True,
                    )
                    sub_5m_ser = slice_ohlc_series_to_close_cutoff(sub_5m_ser, cutoff_ts)
                except (FileNotFoundError, ValueError, DataBoundaryViolation):
                    sub_5m_ser = None

            for tf in timeframes:
                tf_min = _tf_to_minutes(tf)
                o_ts = c_ts = o = h = l = c = None
                if tf in SESSION_BAR_TFS and df_1m is not None:
                    agg = aggregate_1m_df_to_session_bars(df_1m, tf_min)
                    if not agg.empty:
                        o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        o = agg["open"].to_numpy(dtype=np.float64)
                        h = agg["high"].to_numpy(dtype=np.float64)
                        l = agg["low"].to_numpy(dtype=np.float64)
                        c = agg["close"].to_numpy(dtype=np.float64)
                if o_ts is None:
                    try:
                        o_ts, c_ts, o, h, l, c, _ = _load_contract_bar_arrays(cdir, tf, sym)
                    except (FileNotFoundError, ValueError):
                        continue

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
                    symbol=ser_c.symbol, code=sym, timeframe=tf, tf_seconds=ser_c.tf_seconds,
                    open_ts=ser_c.open_ts, close_ts=ser_c.close_ts, open=ser_c.open, high=ser_c.high,
                    low=ser_c.low, close=ser_c.close, is_limit_lock=ser_c.is_limit_lock,
                    cost_spec=ser_c.cost_spec, limit_lock_dir=ser_c.limit_lock_dir, eval_window_mask=ew_seg,
                )
                ser_c, _ = _prepend_ratio_anchored_index_warmup(ser_c, idx_by_tf.get(tf), target_pre_bars=600)
                sub_for_tf = sub_1m_ser if (tf == "15m" and sub_1m_ser is not None) else sub_5m_ser
                cevs, cnts = _scan_series_to_relay_events(
                    ser_c, contract_label=contract_code, cutoff_close_ts=cutoff_ts, sub_series=sub_for_tf,
                )
                contract_events.extend(cevs)
                for k in ("scanned", "filtered_stop_lt_10", "blocked_limit_lock", "subbar_incomplete"):
                    agg_counts[k] += cnts[k]
                del ser_c

            del df_1m, sub_1m_ser, sub_5m_ser

    del idx_by_tf
    gc.collect()
    return {
        "symbol": sym,
        "contract_events": contract_events,
        "index_events": index_events,
        "counts": agg_counts,
    }


def _scan_mt4_relay_events(
    mt4_sqlite: Path,
    *,
    symbols: Sequence[str] = ("XAUUSD", "OILUSD"),
    timeframes: Sequence[str] = ("30m", "60m", "240m"),
    end_date: str = "2024-12-31",
) -> tuple[list[RelayEvent], dict[str, int]]:
    if str(end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"MT4 end_date={end_date} > 2024-12-31")
    end_d = dt.date.fromisoformat(str(end_date)[:10]) + dt.timedelta(days=1)
    end_utc = int(dt.datetime(end_d.year, end_d.month, end_d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
    if end_utc > MT4_2025_START_UTC:
        raise LeakageGuardError(f"MT4 end_utc={end_utc} > MT4_2025_START_UTC")

    events: list[RelayEvent] = []
    agg_counts = {"scanned": 0, "filtered_stop_lt_10": 0, "blocked_limit_lock": 0, "subbar_incomplete": 0}
    for sym in symbols:
        sub_5m: OHLCVSeries | None = None
        try:
            sub_5m = load_mt4_sqlite_series(
                mt4_sqlite, sym, "5m", eval_start_ts=MT4_2021_START_UTC, eval_end_ts=end_utc, warmup_bars=0,
            )
        except DataBoundaryViolation:
            sub_5m = None
        for tf in timeframes:
            try:
                ser = load_mt4_sqlite_series(
                    mt4_sqlite, sym, tf, eval_start_ts=MT4_2021_START_UTC, eval_end_ts=end_utc, warmup_bars=600,
                )
            except DataBoundaryViolation:
                continue
            evs, cnts = _scan_series_to_relay_events(ser, contract_label=sym, cutoff_close_ts=end_utc, sub_series=sub_5m)
            events.extend(evs)
            for k in agg_counts:
                agg_counts[k] += cnts[k]
            del ser
        del sub_5m
        gc.collect()
    return events, agg_counts


def _filter_wave_dedup_and_non_overlap(
    events: Sequence[RelayEvent],
    exit_ts_fn,
) -> tuple[list[RelayEvent], int, float]:
    """Apply `scale_isomorphic_dedup` + single-underlying C-01 non-overlapping lock (`net_risk_u <= 1.0`)."""
    if not events:
        return [], 0, 0.0
    assigns = assign_causal_wave_clusters(events, min_stop_ticks=10.0)
    prim = [ev for ev, a in zip(events, assigns) if a.is_cluster_primary]
    n_clusters_total = len({a.wave_cluster_id for a in assigns})
    dedup_rate = 1.0 - (len(prim) / max(len(events), 1))

    # C-01 single-underlying non-overlapping position lock
    prim_sorted = sorted(prim, key=lambda e: (e.entry_ts, e.symbol, e.timeframe))
    last_exit_by_sym: dict[str, int] = {}
    kept: list[RelayEvent] = []
    for ev in prim_sorted:
        u_sym = normalize_underlying_symbol(ev.symbol)
        if ev.entry_ts <= last_exit_by_sym.get(u_sym, -1):
            continue
        kept.append(ev)
        last_exit_by_sym[u_sym] = int(exit_ts_fn(ev))
    return kept, n_clusters_total, round(dedup_rate, 4)


def _event_max_exit_ts(e: RelayEvent) -> int:
    """Latest settlement timestamp across all simulated arms, regimes, scratch horizons, and relay legs."""
    mx = max(int(e.trail3p_exit_ts), int(e.fixed2r_exit_ts))
    for rh in e.regime_holds.values():
        mx = max(mx, int(rh["exit_ts"]), int(rh.get("exit_ts_1l", rh["exit_ts"])))
    for ts_k in e.trajectory.scratch_exit_ts.values():
        mx = max(mx, int(ts_k))
    for legs in e.relay_legs.values():
        for leg in legs:
            mx = max(mx, int(leg.exit_ts))
            for ts_k in leg.trajectory.scratch_exit_ts.values():
                mx = max(mx, int(ts_k))
    return mx


def _run_purged_oof_evaluation(
    events: Sequence[RelayEvent],
    *,
    fold_cut_years: Sequence[int],
    is_mt4: bool,
    track_label: str,
    v60_baseline: V60AtlasBaseline | None = None,
    contract_to_index_retention: float = 1.0,
    min_wave_clusters: int = 250,
    purge_days: int = 7,
    external_by_year: Mapping[int, Mapping[str, Any]] | None = None,
    position_granularity: str = "standard_2lot_and_1lot_compat",
) -> dict[str, Any]:
    """Run expanding Purged Walk-Forward OOF across `fold_cut_years`, strictly <= 2024-12-31.

    Zero-leakage guarantees:
    - Every training event must finish ALL horizons (trail3p, regime_holds, scratch, relay legs) strictly `< v_start`.
    - Cross-market transfer (`external_by_year`) strictly matches year `yr -> external_by_year[yr]` (trained `<= yr-1`).
    - Integrates `EntryMetaLearner` (v6.0.2 Q2 noise cluster audit), `WaveRelayEngine` follow-up legs,
      `simulate_v61_portfolio` (`v5.9.3 G1+`), `aggregate_wave_cluster_means`, and constitutional 7-item breakdown.
    """
    if events:
        assert_pre2025_boundary([e.decision_close_ts for e in events], is_mt4=is_mt4, context=f"oof:{track_label}")

    reg = RegimeRegistry()
    # First deduplicate physical waves once at entry level so all arms share identical wave clusters
    assigns = assign_causal_wave_clusters(events, min_stop_ticks=10.0)
    prim_pairs = sorted(
        [(ev, a) for ev, a in zip(events, assigns) if a.is_cluster_primary],
        key=lambda p: (p[0].entry_ts, p[0].symbol, p[0].timeframe),
    )
    prim_events = [p[0] for p in prim_pairs]
    prim_assigns = [p[1] for p in prim_pairs]
    ev_to_assign = {id(ev): a for ev, a in prim_pairs}
    wave_dedup_rate = round(1.0 - len(prim_events) / max(len(events), 1), 4)
    purge_sec = int(purge_days * 86400)

    def _year_start_ts(yr: int) -> int:
        if is_mt4:
            return int(dt.datetime(yr, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
        return _parse_date_wall_start(f"{yr}-01-01")

    # Arm record tuple: (net_1t, net_2t, hold_bars, entry_ts, exit_ts, symbol, tf, regime_id, exit_reason, triggered_scratch)
    oof_records: dict[str, list[tuple[float, float, int, int, int, str, str, str, str, bool]]] = {
        "arm_trail3p": [],
        "arm_fixed2r": [],
        "arm_flat_relay": [],         # Section 8 Arm 3: 0% runner full-flat harvest + Wave-Relay
        "arm_regime_only_2lot": [],   # Ablation: 3-tier regime without scratch & without relay
        "arm_regime_only_1lot": [],
        "arm_v61_full_2lot": [],      # Section 8 Arm 4: 3-tier regime + k* scratch + apex runner + Wave-Relay
        "arm_v61_full_1lot": [],
    }
    portfolio_candidates_v61: list[PortfolioTradeCandidate] = []
    paired_eval_rows: list[dict[str, Any]] = []
    paired_assigns: list[Any] = []
    fold_artifacts_by_year: dict[int, dict[str, Any]] = {}
    last_fold_rules: dict[str, RegimeScratchRule] = {}
    last_fold_q: FoldRegimeQuantiles | None = None
    regime_counts_oof: dict[str, int] = {}
    scratch_trigger_counts_oof: dict[str, int] = {}
    relay_legs_accepted_oof: dict[str, int] = {"arm_flat_relay": 0, "arm_v61_full_2lot": 0}
    downgrade_count_oof = 0
    subbar_inc_oof = 0
    q2_noise_flagged_oof = 0
    entry_meta_p_values: list[float] = []

    for yr in fold_cut_years:
        v_start = _year_start_ts(yr)
        v_end = _year_start_ts(yr + 1)
        train_cut = v_start - purge_sec

        val_evs = [e for e in prim_events if v_start <= e.decision_close_ts < v_end]
        if not val_evs:
            continue

        eml_fold: EntryMetaLearner | None = None
        if external_by_year is not None:
            if int(yr) not in external_by_year:
                # Strict causal transfer: NEVER borrow a future year's fold!
                continue
            ext_f = external_by_year[int(yr)]
            q_fold = ext_f["quantiles"]
            rules_fold = dict(ext_f["rules"])
            eml_fold = ext_f.get("entry_meta_learner")
        else:
            # Strict Purged Walk-Forward: ALL exit horizons must finish strictly before v_start
            tr_evs = [
                e for e in prim_events
                if e.decision_close_ts < train_cut and _event_max_exit_ts(e) < v_start
            ]
            if len(tr_evs) < 30:
                continue

            x18_tr = np.vstack([e.x18.astype(np.float64) for e in tr_evs])
            tr_ts = [e.decision_close_ts for e in tr_evs]

            # Fit EntryMetaLearner on training fold (with v6.0.2 Q2 noise cluster exclusion)
            eml_fold = EntryMetaLearner(baseline=v60_baseline, prob_threshold=0.45, random_state=42 + int(yr))
            eml_fold.fit(
                x18_tr,
                np.array([e.regime_holds[REGIME_II_ID]["net_2t_2l"] for e in tr_evs], dtype=np.float64),
                tr_ts,
                is_mt4=is_mt4,
                exclude_q2_noise=True,
            )

            # Calibrate launch scores strictly at unified `k_launch = 2` (using launch_psi_dict so winners never NaN out)
            ls_tr = []
            for e in tr_evs:
                pd2 = e.trajectory.launch_psi_dict(2)
                ls_tr.append(
                    compute_launch_score(pd2["launch_velocity_r"], pd2["fast_ma_support_atr"])
                    if pd2 is not None
                    else np.nan
                )
            q_fold = fit_fold_regime_quantiles(x18_tr, ls_tr, tr_ts, is_mt4=is_mt4)

            # Build per-regime ScratchTrainingSamples strictly on training fold with regime-specific tp_r & relay opp
            sc_samples: list[ScratchTrainingSample] = []
            for e in tr_evs:
                pre_sp = reg.route_pre_entry(e.x18.astype(np.float64), q_fold)
                fin_sp, _ = reg.confirm_or_fallback_at_launch(pre_sp, e.trajectory.launch_psi_dict(2), q_fold)
                rh = e.regime_holds[fin_sp.regime_id]
                rel_legs = e.relay_legs.get(fin_sp.regime_id, [])
                re_opp = float(rel_legs[0].net_2t) if rel_legs else 0.0
                sc_samples.append(
                    ScratchTrainingSample(
                        regime_slot=fin_sp.scratch_slot,
                        close_ts=e.decision_close_ts,
                        hold_net_2t=float(rh["net_2t_2l"]),
                        hold_bars=int(rh["hb"]),
                        trajectory=e.trajectory,
                        regime_tp_r=float(rh["tp_r"]),
                        reentry_opp_r=re_opp,
                    )
                )
            learner = ScratchTimingLearner(
                registry=reg,
                min_regime_samples=35 if not is_mt4 else 20,
                min_trigger_count=8 if not is_mt4 else 5,
                alpha_p=0.05,
                n_boot=800,
                random_state=42 + int(yr),
            )
            rules_fold = learner.fit(sc_samples, is_mt4=is_mt4)

        fold_artifacts_by_year[int(yr)] = {
            "rules": rules_fold,
            "quantiles": q_fold,
            "entry_meta_learner": eml_fold,
        }
        last_fold_rules = rules_fold
        last_fold_q = q_fold

        # C-01 non-overlapping execution per arm inside validation year (single-underlying net risk <= 1.0u)
        last_exit_per_arm: dict[str, dict[str, int]] = {k: {} for k in oof_records}
        last_exit_paired: dict[str, int] = {}

        for e in val_evs:
            u_sym = normalize_underlying_symbol(e.symbol)
            if e.subbar_incomplete:
                subbar_inc_oof += 1

            x_row = e.x18.astype(np.float64)
            edge_prob = 0.50
            if eml_fold is not None:
                pred = eml_fold.score_event(x_row)
                edge_prob = float(pred.p_entry)
                entry_meta_p_values.append(edge_prob)
                if pred.is_noise_cluster:
                    q2_noise_flagged_oof += 1

            # Causal regime routing with unified `k_launch = 2` (matches training quantile calibration!)
            pre_sp = reg.route_pre_entry(x_row, q_fold)
            fin_sp, was_down = reg.confirm_or_fallback_at_launch(pre_sp, e.trajectory.launch_psi_dict(2), q_fold)
            rh = e.regime_holds[fin_sp.regime_id]
            rh_ii = e.regime_holds[REGIME_II_ID]

            # Per-regime TP-aware scratch decision (NEVER overwrites already-hit Regime I TP!)
            rule_fin = rules_fold.get(fin_sp.scratch_slot)
            trig_k = (
                rule_fin.find_trigger_k(e.trajectory, regime_tp_r=float(rh["tp_r"]))
                if rule_fin is not None
                else None
            )

            if trig_k is not None:
                v61_1t_2l = float(e.trajectory.scratch_net_1t[trig_k])
                v61_2t_2l = float(e.trajectory.scratch_net_2t[trig_k])
                v61_1t_1l = v61_1t_2l
                v61_2t_1l = v61_2t_2l
                v61_hb_2l = int(e.trajectory.scratch_hold_bars[trig_k])
                v61_ex_2l = int(e.trajectory.scratch_exit_ts[trig_k])
                v61_hb_1l = v61_hb_2l
                v61_ex_1l = v61_ex_2l
                v61_reason = f"scratch_k{trig_k}"
                v61_be_ts: int | None = None
                did_scratch = True
            else:
                v61_1t_2l = float(rh["net_1t_2l"])
                v61_2t_2l = float(rh["net_2t_2l"])
                v61_1t_1l = float(rh["net_1t_1l"])
                v61_2t_1l = float(rh["net_2t_1l"])
                v61_hb_2l = int(rh["hb"])
                v61_ex_2l = int(rh["exit_ts"])
                v61_hb_1l = int(rh.get("hb_1l", rh["hb"]))
                v61_ex_1l = int(rh.get("exit_ts_1l", rh["exit_ts"]))
                v61_reason = str(rh.get("reason", ""))
                v61_be_ts = rh.get("breakeven_ts")
                did_scratch = False

            # Arm 1: trail3p
            if e.entry_ts > last_exit_per_arm["arm_trail3p"].get(u_sym, -1):
                oof_records["arm_trail3p"].append(
                    (
                        e.trail3p_1t, e.trail3p_2t, e.trail3p_hold_bars, e.entry_ts, e.trail3p_exit_ts,
                        u_sym, e.timeframe, fin_sp.regime_id, "sl" if e.trail3p_2t <= -0.95 else "trail3p", False,
                    )
                )
                last_exit_per_arm["arm_trail3p"][u_sym] = e.trail3p_exit_ts

            # Arm 2: fixed2r
            if e.entry_ts > last_exit_per_arm["arm_fixed2r"].get(u_sym, -1):
                oof_records["arm_fixed2r"].append(
                    (
                        e.fixed2r_1t, e.fixed2r_2t, e.fixed2r_hold_bars, e.entry_ts, e.fixed2r_exit_ts,
                        u_sym, e.timeframe, fin_sp.regime_id, "sl" if e.fixed2r_2t <= -0.95 else "fixed2r", False,
                    )
                )
                last_exit_per_arm["arm_fixed2r"][u_sym] = e.fixed2r_exit_ts

            # Arm 3 (Section 8): arm_flat_relay — 0% runner (Regime III routed as flat Regime II) + Wave-Relay
            flat_rid = REGIME_I_ID if fin_sp.regime_id == REGIME_I_ID else REGIME_II_ID
            rh_flat = e.regime_holds[flat_rid]
            if e.entry_ts > last_exit_per_arm["arm_flat_relay"].get(u_sym, -1):
                oof_records["arm_flat_relay"].append(
                    (
                        float(rh_flat["net_1t_2l"]), float(rh_flat["net_2t_2l"]), int(rh_flat["hb"]),
                        e.entry_ts, int(rh_flat["exit_ts"]), u_sym, e.timeframe, flat_rid, str(rh_flat["reason"]), False,
                    )
                )
                cur_flat_ex = int(rh_flat["exit_ts"])
                for leg in e.relay_legs.get(flat_rid, []):
                    if leg.entry_ts > cur_flat_ex and leg.decision_close_ts < v_end:
                        oof_records["arm_flat_relay"].append(
                            (
                                leg.net_1t * leg.relay_risk_u, leg.net_2t * leg.relay_risk_u, leg.hold_bars,
                                leg.entry_ts, leg.exit_ts, u_sym, e.timeframe, f"{flat_rid}_RELAY_L{leg.leg_index}",
                                leg.exit_reason, False,
                            )
                        )
                        cur_flat_ex = max(cur_flat_ex, leg.exit_ts)
                        relay_legs_accepted_oof["arm_flat_relay"] += 1
                last_exit_per_arm["arm_flat_relay"][u_sym] = cur_flat_ex

            # Ablation: regime_only (2lot & 1lot with OWN 1-lot exit_ts & hold_bars!)
            if e.entry_ts > last_exit_per_arm["arm_regime_only_2lot"].get(u_sym, -1):
                oof_records["arm_regime_only_2lot"].append(
                    (
                        float(rh["net_1t_2l"]), float(rh["net_2t_2l"]), int(rh["hb"]),
                        e.entry_ts, int(rh["exit_ts"]), u_sym, e.timeframe, fin_sp.regime_id, str(rh["reason"]), False,
                    )
                )
                last_exit_per_arm["arm_regime_only_2lot"][u_sym] = int(rh["exit_ts"])
            if e.entry_ts > last_exit_per_arm["arm_regime_only_1lot"].get(u_sym, -1):
                hb1 = int(rh.get("hb_1l", rh["hb"]))
                ex1 = int(rh.get("exit_ts_1l", rh["exit_ts"]))
                oof_records["arm_regime_only_1lot"].append(
                    (
                        float(rh["net_1t_1l"]), float(rh["net_2t_1l"]), hb1,
                        e.entry_ts, ex1, u_sym, e.timeframe, fin_sp.regime_id, str(rh["reason"]), False,
                    )
                )
                last_exit_per_arm["arm_regime_only_1lot"][u_sym] = ex1

            # Arm 4 (Section 8): v61_full (2lot + 1lot + k* Scratch + Wave-Relay + portfolio_sim_v61 feed)
            if e.entry_ts > last_exit_per_arm["arm_v61_full_2lot"].get(u_sym, -1):
                oof_records["arm_v61_full_2lot"].append(
                    (
                        v61_1t_2l, v61_2t_2l, v61_hb_2l, e.entry_ts, v61_ex_2l,
                        u_sym, e.timeframe, fin_sp.regime_id, v61_reason, did_scratch,
                    )
                )
                portfolio_candidates_v61.append(
                    PortfolioTradeCandidate(
                        symbol=e.symbol,
                        contract=e.contract,
                        timeframe=e.timeframe,
                        ma_fms=e.ma_fms,
                        decision_close_ts=e.decision_close_ts,
                        entry_ts=e.entry_ts,
                        exit_ts=v61_ex_2l,
                        direction=e.direction,
                        initial_stop_ticks=e.initial_stop_ticks,
                        regime_id=fin_sp.regime_id,
                        hold_bars=v61_hb_2l,
                        net_1t_2lot=v61_1t_2l,
                        net_2t_2lot=v61_2t_2l,
                        net_1t_1lot=v61_1t_1l,
                        net_2t_1lot=v61_2t_1l,
                        risk_u=1.0,
                        is_relay_leg=False,
                        base_risk_u_at_entry=0.0,
                        edge_score=edge_prob,
                        subbar_incomplete=e.subbar_incomplete,
                        breakeven_ts=v61_be_ts,
                        hold_bars_1lot=v61_hb_1l,
                        exit_ts_1lot=v61_ex_1l,
                        exit_reason=v61_reason,
                    )
                )
                regime_counts_oof[fin_sp.regime_id] = regime_counts_oof.get(fin_sp.regime_id, 0) + 1
                if was_down:
                    downgrade_count_oof += 1
                if did_scratch:
                    scratch_trigger_counts_oof[fin_sp.regime_id] = scratch_trigger_counts_oof.get(fin_sp.regime_id, 0) + 1

                cur_v61_ex = v61_ex_2l
                if not did_scratch:
                    rule_ii = rules_fold.get(REGIME_II_ID)
                    prev_leg_ex = v61_be_ts if (fin_sp.regime_id == REGIME_III_ID and v61_be_ts is not None) else v61_ex_2l
                    for leg in e.relay_legs.get(fin_sp.regime_id, []):
                        if leg.decision_close_ts >= v_end:
                            continue
                        # Enforce zero-risk stacking: Regime II requires flat exit; Regime III requires breakeven_ts reached
                        if prev_leg_ex is None or leg.entry_ts <= prev_leg_ex:
                            continue
                        leg_trig_k = (
                            rule_ii.find_trigger_k(leg.trajectory, regime_tp_r=leg.tp_r)
                            if rule_ii is not None
                            else None
                        )
                        if leg_trig_k is not None:
                            l1 = float(leg.trajectory.scratch_net_1t[leg_trig_k])
                            l2 = float(leg.trajectory.scratch_net_2t[leg_trig_k])
                            l_hb = int(leg.trajectory.scratch_hold_bars[leg_trig_k])
                            l_ex = int(leg.trajectory.scratch_exit_ts[leg_trig_k])
                            l_rsn = f"relay_scratch_k{leg_trig_k}"
                            l_sc = True
                        else:
                            l1, l2, l_hb, l_ex, l_rsn, l_sc = (
                                leg.net_1t, leg.net_2t, leg.hold_bars, leg.exit_ts, leg.exit_reason, False
                            )
                        oof_records["arm_v61_full_2lot"].append(
                            (
                                l1 * leg.relay_risk_u, l2 * leg.relay_risk_u, l_hb, leg.entry_ts, l_ex,
                                u_sym, e.timeframe, f"{fin_sp.regime_id}_RELAY_L{leg.leg_index}", l_rsn, l_sc,
                            )
                        )
                        portfolio_candidates_v61.append(
                            PortfolioTradeCandidate(
                                symbol=e.symbol,
                                contract=e.contract,
                                timeframe=e.timeframe,
                                ma_fms=leg.next_ladder,
                                decision_close_ts=leg.decision_close_ts,
                                entry_ts=leg.entry_ts,
                                exit_ts=l_ex,
                                direction=e.direction,
                                initial_stop_ticks=leg.initial_stop_ticks,
                                regime_id=f"{fin_sp.regime_id}_RELAY_L{leg.leg_index}",
                                hold_bars=l_hb,
                                net_1t_2lot=l1,
                                net_2t_2lot=l2,
                                net_1t_1lot=l1,
                                net_2t_1lot=l2,
                                risk_u=float(leg.relay_risk_u),
                                is_relay_leg=True,
                                base_risk_u_at_entry=0.0,
                                edge_score=edge_prob,
                                subbar_incomplete=leg.subbar_incomplete,
                                breakeven_ts=None,
                                hold_bars_1lot=l_hb,
                                exit_ts_1lot=l_ex,
                                exit_reason=l_rsn,
                            )
                        )
                        relay_legs_accepted_oof["arm_v61_full_2lot"] += 1
                        prev_leg_ex = l_ex
                        cur_v61_ex = max(cur_v61_ex, l_ex)
                        if l_sc:
                            break
                last_exit_per_arm["arm_v61_full_2lot"][u_sym] = cur_v61_ex

            if e.entry_ts > last_exit_per_arm["arm_v61_full_1lot"].get(u_sym, -1):
                oof_records["arm_v61_full_1lot"].append(
                    (
                        v61_1t_1l, v61_2t_1l, v61_hb_1l, e.entry_ts, v61_ex_1l,
                        u_sym, e.timeframe, fin_sp.regime_id, v61_reason, did_scratch,
                    )
                )
                cur_1l_ex = v61_ex_1l
                if not did_scratch and fin_sp.regime_id in (REGIME_II_ID, REGIME_III_ID):
                    for leg in e.relay_legs.get(REGIME_II_ID, []):
                        if leg.entry_ts > cur_1l_ex and leg.decision_close_ts < v_end:
                            oof_records["arm_v61_full_1lot"].append(
                                (
                                    leg.net_1t, leg.net_2t, leg.hold_bars, leg.entry_ts, leg.exit_ts,
                                    u_sym, e.timeframe, f"1LOT_RELAY_L{leg.leg_index}", leg.exit_reason, False,
                                )
                            )
                            cur_1l_ex = max(cur_1l_ex, leg.exit_ts)
                last_exit_per_arm["arm_v61_full_1lot"][u_sym] = cur_1l_ex

            # Paired event comparison on identical non-overlapping primary wave-cluster stream (Gate 3)
            if e.entry_ts > last_exit_paired.get(u_sym, -1):
                paired_eval_rows.append(
                    {
                        "close_ts": e.decision_close_ts,
                        "trail3p_2t": e.trail3p_2t,
                        "fixed2r_2t": e.fixed2r_2t,
                        "regime_only_2t": float(rh["net_2t_2l"]),
                        "v61_full_2t": v61_2t_2l,
                    }
                )
                paired_assigns.append(ev_to_assign[id(e)])
                last_exit_paired[u_sym] = max(v61_ex_2l, int(rh["exit_ts"]))

    # Replay accepted v6.1 trades through v5.9.3 G1+ portfolio risk simulator
    port_res = simulate_v61_portfolio(
        portfolio_candidates_v61,
        position_granularity=position_granularity,
        contract_to_index_retention=contract_to_index_retention,
        min_wave_clusters=min_wave_clusters,
        enforce_min_clusters=True,
    )

    # Evaluate CompoundMetrics (both 1t primary and 2t stress) & constitutional breakdown for every arm
    arm_metrics_2t: dict[str, CompoundMetrics] = {}
    arm_metrics_1t: dict[str, CompoundMetrics] = {}
    arm_breakdowns_2t: dict[str, dict[str, Any]] = {}
    for arm_name, rows in oof_records.items():
        r1 = [x[0] for x in rows]
        r2 = [x[1] for x in rows]
        hb = [x[2] for x in rows]
        ets = [x[3] for x in rows]
        ts = [x[4] for x in rows]
        syms = [x[5] for x in rows]
        tfs = [x[6] for x in rows]
        rsns = [x[8] for x in rows]
        arm_metrics_1t[arm_name] = evaluate_compound_metrics(
            r1, hb, ts,
            contract_to_index_retention=contract_to_index_retention,
            subbar_incomplete_count=subbar_inc_oof,
            max_net_risk_u=port_res.max_observed_symbol_net_risk_u if arm_name.startswith("arm_v61") else 1.0,
            n_wave_clusters=len(rows),
            min_wave_clusters=min_wave_clusters,
            entry_ts=ets,
        )
        arm_metrics_2t[arm_name] = evaluate_compound_metrics(
            r2, hb, ts,
            contract_to_index_retention=contract_to_index_retention,
            subbar_incomplete_count=subbar_inc_oof,
            max_net_risk_u=port_res.max_observed_symbol_net_risk_u if arm_name.startswith("arm_v61") else 1.0,
            n_wave_clusters=len(rows),
            min_wave_clusters=min_wave_clusters,
            entry_ts=ets,
        )
        arm_breakdowns_2t[arm_name] = compute_constitutional_breakdown(r2, syms, tfs, rsns)

    u_scores_2t = score_compound_candidates(arm_metrics_2t)
    u_scores_1t = score_compound_candidates(arm_metrics_1t)

    # Gate 3 paired bootstrap tests aggregated strictly at independent WaveCluster_id granularity
    if paired_eval_rows:
        p_ts_raw = np.array([x["close_ts"] for x in paired_eval_rows], dtype=np.int64)
        _, p_v61, p_ts = aggregate_wave_cluster_means(
            paired_assigns, [x["v61_full_2t"] for x in paired_eval_rows], p_ts_raw
        )
        _, p_reg, _ = aggregate_wave_cluster_means(
            paired_assigns, [x["regime_only_2t"] for x in paired_eval_rows], p_ts_raw
        )
        _, p_t3p, _ = aggregate_wave_cluster_means(
            paired_assigns, [x["trail3p_2t"] for x in paired_eval_rows], p_ts_raw
        )
        b_vs_reg = day_cluster_paired_bootstrap_p(p_v61, p_reg, p_ts, n_boot=2000, seed=42, winsorize_pct=95.0)
        b_vs_t3p = day_cluster_paired_bootstrap_p(p_v61, p_t3p, p_ts, n_boot=2000, seed=43, winsorize_pct=95.0)
        b_reg_vs_t3p = day_cluster_paired_bootstrap_p(p_reg, p_t3p, p_ts, n_boot=2000, seed=44, winsorize_pct=95.0)
        paired_summary = {
            "n_paired_events": int(p_v61.size),
            "delta_w95_vs_regime_only": b_vs_reg["delta_mean"],
            "p_one_sided_vs_regime_only": b_vs_reg["p_one_sided"],
            "delta_w95_vs_trail3p": b_vs_t3p["delta_mean"],
            "p_one_sided_vs_trail3p": b_vs_t3p["p_one_sided"],
            "delta_regime_only_vs_trail3p": b_reg_vs_t3p["delta_mean"],
            "p_regime_only_vs_trail3p": b_reg_vs_t3p["p_one_sided"],
            "n_days": b_vs_reg["n_days"],
        }
    else:
        paired_summary = {
            "n_paired_events": 0,
            "delta_w95_vs_regime_only": 0.0,
            "p_one_sided_vs_regime_only": 1.0,
            "delta_w95_vs_trail3p": 0.0,
            "p_one_sided_vs_trail3p": 1.0,
            "delta_regime_only_vs_trail3p": 0.0,
            "p_regime_only_vs_trail3p": 1.0,
            "n_days": 0,
        }

    return {
        "track_label": track_label,
        "n_raw_events": len(events),
        "n_primary_wave_events": len(prim_events),
        "wave_dedup_rate": wave_dedup_rate,
        "regime_counts_oof": regime_counts_oof,
        "scratch_trigger_counts_oof": scratch_trigger_counts_oof,
        "relay_legs_accepted_oof": relay_legs_accepted_oof,
        "regime_iii_downgrades_oof": downgrade_count_oof,
        "subbar_incomplete_oof": subbar_inc_oof,
        "entry_meta_audit": {
            "q2_noise_flagged_oof": q2_noise_flagged_oof,
            "mean_p_entry_oof": round(float(np.mean(entry_meta_p_values)), 4) if entry_meta_p_values else 0.5,
        },
        "portfolio_g1plus": port_res.to_dict(),
        "arms_1t": {k: v.to_dict() for k, v in arm_metrics_1t.items()},
        "arms_2t": {k: v.to_dict() for k, v in arm_metrics_2t.items()},
        "constitutional_breakdown_2t": arm_breakdowns_2t,
        "u_compound_1t": u_scores_1t,
        "u_compound_2t": u_scores_2t,
        "paired_bootstrap": paired_summary,
        "fold_artifacts_by_year": fold_artifacts_by_year,
        "last_fold_rules": last_fold_rules,
        "last_fold_quantiles": last_fold_q,
    }


def _evaluate_six_promotion_gates(
    dom_oof: Mapping[str, Any],
    mt4_oof: Mapping[str, Any],
    retention_ratio: float,
) -> dict[str, Any]:
    """Evaluate the 6 Prior Promotion Gates for OOT_2025 Cartridge #2 (Section 8)."""
    d_v61 = dom_oof["arms_2t"]["arm_v61_full_2lot"]
    d_t3p = dom_oof["arms_2t"]["arm_trail3p"]
    m_v61 = mt4_oof["arms_2t"]["arm_v61_full_2lot"]
    pb = dom_oof["paired_bootstrap"]

    vel_t3p = float(d_t3p["net_r_per_100_hold_bars"])
    vel_v61 = float(d_v61["net_r_per_100_hold_bars"])
    vel_gain_pct = (
        100.0 * (vel_v61 - vel_t3p) / abs(vel_t3p)
        if abs(vel_t3p) > 1e-9
        else (100.0 if vel_v61 > 0 else 0.0)
    )

    gates = {
        "Gate_1_Winsorized95_Both_Positive": {
            "pass": bool(d_v61["winsorized_95_net_r"] > 0.0 and m_v61["winsorized_95_net_r"] > 0.0),
            "domestic_w95_2t": d_v61["winsorized_95_net_r"],
            "mt4_w95_2t": m_v61["winsorized_95_net_r"],
        },
        "Gate_2_Monthly_Pos_65pct_And_All_Years_Pos": {
            "pass": bool(d_v61["monthly_positive_ratio"] >= 0.65 and d_v61["all_years_positive"]),
            "monthly_positive_ratio": d_v61["monthly_positive_ratio"],
            "positive_years": f"{d_v61['positive_years']}/{d_v61['active_years']}",
        },
        "Gate_3_Scratch_Paired_Gain_p_lt_005": {
            "pass": bool(pb["delta_w95_vs_regime_only"] > 0.0 and pb["p_one_sided_vs_regime_only"] < 0.05),
            "delta_w95_vs_regime_only": pb["delta_w95_vs_regime_only"],
            "p_one_sided_vs_regime_only": pb["p_one_sided_vs_regime_only"],
            "delta_w95_vs_trail3p": pb["delta_w95_vs_trail3p"],
            "p_one_sided_vs_trail3p": pb["p_one_sided_vs_trail3p"],
        },
        "Gate_4_Efficiency_And_Risk": {
            "pass": bool(
                d_v61["max_dd_hwm_pct"] <= 15.0
                and d_v61["exposure_adjusted_calmar"] >= 1.35
                and (vel_v61 > vel_t3p and (vel_t3p <= 0 or vel_gain_pct >= 35.0))
            ),
            "max_dd_hwm_pct": d_v61["max_dd_hwm_pct"],
            "exposure_adjusted_calmar": d_v61["exposure_adjusted_calmar"],
            "net_r_per_100_bars_v61": vel_v61,
            "net_r_per_100_bars_trail3p": vel_t3p,
            "velocity_gain_pct": round(vel_gain_pct, 2),
        },
        "Gate_5_Contract_To_Index_Retention_75pct": {
            "pass": bool(
                retention_ratio >= 0.75
                and dom_oof["subbar_incomplete_oof"] == 0
                and mt4_oof["subbar_incomplete_oof"] == 0
            ),
            "contract_to_index_retention": round(retention_ratio, 4),
            "subbar_incomplete_domestic_oof": dom_oof["subbar_incomplete_oof"],
            "subbar_incomplete_mt4_oof": mt4_oof["subbar_incomplete_oof"],
        },
        "Gate_6_Cross_Market_Both_Positive": {
            "pass": bool(d_v61["mean_net_r"] > 0.0 and m_v61["mean_net_r"] > 0.0),
            "domestic_mean_2t": d_v61["mean_net_r"],
            "mt4_mean_2t": m_v61["mean_net_r"],
        },
    }
    n_pass = sum(1 for g in gates.values() if g["pass"])
    return {
        "n_gates_passed": n_pass,
        "n_gates_total": len(gates),
        "all_six_gates_passed": (n_pass == len(gates)),
        "gates": gates,
    }


def _peak_rss_gb() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return float(ru) / (1024.0 ** 3) if sys.platform == "darwin" else float(ru) / (1024.0 ** 2)


def run_v61_stage1_oof(
    *,
    v60_atlas_dir: Path = DEFAULT_V60_ATLAS_DIR,
    archive_root: Path = DEFAULT_ARCHIVE_ROOT,
    mt4_sqlite: Path = DEFAULT_MT4_SQLITE,
    train_end_date: str = "2024-12-31",
    timeframes_domestic: Sequence[str] = ("15m", "30m", "60m", "120m"),
    timeframes_mt4: Sequence[str] = ("30m", "60m", "240m"),
    position_granularity: str = "standard_2lot_and_1lot_compat",
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    workers: int = 4,
) -> dict[str, Any]:
    if str(train_end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"train_end_date={train_end_date} violates <= 2024-12-31 hard lock!")

    v60_baseline = load_v60_atlas_baseline(v60_atlas_dir)
    t0 = time.time()
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    # 1. Parallel symbol-streaming scan of Domestic Real Main Contracts + Index (2016..2024)
    dom_contract_all: list[RelayEvent] = []
    dom_index_all: list[RelayEvent] = []
    dom_counts = {"scanned": 0, "filtered_stop_lt_10": 0, "blocked_limit_lock": 0, "subbar_incomplete": 0, "segments": 0}

    tasks = [
        (sym, str(archive_root), tuple(timeframes_domestic), "2016-01-01", str(train_end_date)[:10])
        for sym in CONSTITUTIONAL_ALL_15
    ]
    if workers <= 1:
        for task in tasks:
            r = _worker_scan_domestic_symbol(task)
            dom_contract_all.extend(r["contract_events"])
            dom_index_all.extend(r["index_events"])
            for k in dom_counts:
                dom_counts[k] += r["counts"][k]
    else:
        with ProcessPoolExecutor(max_workers=int(workers)) as ex:
            futs = [ex.submit(_worker_scan_domestic_symbol, t) for t in tasks]
            for f in as_completed(futs):
                r = f.result()
                dom_contract_all.extend(r["contract_events"])
                dom_index_all.extend(r["index_events"])
                for k in dom_counts:
                    dom_counts[k] += r["counts"][k]

    # 2. Scan MT4 (2021..2024)
    mt4_all, mt4_counts = _scan_mt4_relay_events(
        Path(mt4_sqlite), timeframes=tuple(timeframes_mt4), end_date=str(train_end_date)[:10]
    )

    # Split into Primary Track (Active 3 Seats) and Control Track (Full Pool)
    dom_c_a3 = [e for e in dom_contract_all if e.is_active3]
    dom_i_a3 = [e for e in dom_index_all if e.is_active3]
    mt4_a3 = [e for e in mt4_all if e.is_active3]

    # Compute Gate 5 contract-to-index retention on 2020..2024 OOF window (using regime_only / trail3p mean)
    def _retention_for(c_evs: Sequence[RelayEvent], i_evs: Sequence[RelayEvent]) -> float:
        c_oof = [e.trail3p_2t for e in c_evs if e.decision_close_ts >= _parse_date_wall_start("2020-01-01")]
        i_oof = [e.trail3p_2t for e in i_evs if e.decision_close_ts >= _parse_date_wall_start("2020-01-01")]
        if not c_oof or not i_oof:
            return 0.0
        mc = float(np.mean(c_oof))
        mi = float(np.mean(i_oof))
        if mi <= 1e-6:
            return 1.0 if mc >= mi else 0.0
        return float(mc / mi)

    ret_a3 = _retention_for(dom_c_a3, dom_i_a3)
    ret_full = _retention_for(dom_contract_all, dom_index_all)

    # 3. 5-Fold Expanding Purged Walk-Forward OOF (Domestic 2020..2024; MT4 2022..2024 + strictly year-aligned transfer)
    dom_folds = (2020, 2021, 2022, 2023, 2024)
    mt4_folds = (2022, 2023, 2024)

    dom_a3_oof = _run_purged_oof_evaluation(
        dom_c_a3, fold_cut_years=dom_folds, is_mt4=False, track_label="domestic_active3_real_contract",
        v60_baseline=v60_baseline, contract_to_index_retention=ret_a3, min_wave_clusters=250,
        position_granularity=position_granularity,
    )
    dom_full_oof = _run_purged_oof_evaluation(
        dom_contract_all, fold_cut_years=dom_folds, is_mt4=False, track_label="domestic_fullpool_real_contract",
        v60_baseline=v60_baseline, contract_to_index_retention=ret_full, min_wave_clusters=250,
        position_granularity=position_granularity,
    )
    mt4_a3_oof = _run_purged_oof_evaluation(
        mt4_a3, fold_cut_years=mt4_folds, is_mt4=True, track_label="mt4_active3_self_fit",
        v60_baseline=v60_baseline, contract_to_index_retention=1.0, min_wave_clusters=120,
        position_granularity=position_granularity,
    )
    # ZERO-LEAKAGE year-by-year transfer: MT4 year `yr` uses ONLY Domestic fold trained strictly <= `yr - 1`!
    mt4_a3_transfer = _run_purged_oof_evaluation(
        mt4_a3, fold_cut_years=(2021, 2022, 2023, 2024), is_mt4=True,
        track_label="mt4_active3_domestic_transfer",
        v60_baseline=v60_baseline, contract_to_index_retention=1.0, min_wave_clusters=120,
        external_by_year=dom_a3_oof["fold_artifacts_by_year"],
        position_granularity=position_granularity,
    )
    mt4_full_oof = _run_purged_oof_evaluation(
        mt4_all, fold_cut_years=mt4_folds, is_mt4=True, track_label="mt4_fullpool_self_fit",
        v60_baseline=v60_baseline, contract_to_index_retention=1.0, min_wave_clusters=120,
        position_granularity=position_granularity,
    )

    # Also fit final full <= 2024-12-31 summary laws (for white-box reporting ONLY, never used to score OOF!)
    reg = RegimeRegistry()

    def _fit_final_laws(evs: Sequence[RelayEvent], *, is_mt4: bool) -> dict[str, RegimeScratchRule]:
        assigns = assign_causal_wave_clusters(evs, min_stop_ticks=10.0)
        prim = [e for e, a in zip(evs, assigns) if a.is_cluster_primary]
        if len(prim) < 30:
            return ScratchTimingLearner(registry=reg).fit([], is_mt4=is_mt4)
        x18_a = np.vstack([e.x18.astype(np.float64) for e in prim])
        ls_a = [
            compute_launch_score(pd2["launch_velocity_r"], pd2["fast_ma_support_atr"])
            if (pd2 := e.trajectory.launch_psi_dict(2)) is not None else np.nan
            for e in prim
        ]
        qf = fit_fold_regime_quantiles(x18_a, ls_a, [e.decision_close_ts for e in prim], is_mt4=is_mt4)
        samps = []
        for e in prim:
            pre_sp = reg.route_pre_entry(e.x18.astype(np.float64), qf)
            fin_sp, _ = reg.confirm_or_fallback_at_launch(pre_sp, e.trajectory.launch_psi_dict(2), qf)
            rh = e.regime_holds[fin_sp.regime_id]
            rel_legs = e.relay_legs.get(fin_sp.regime_id, [])
            re_opp = float(rel_legs[0].net_2t) if rel_legs else 0.0
            samps.append(
                ScratchTrainingSample(
                    regime_slot=fin_sp.scratch_slot,
                    close_ts=e.decision_close_ts,
                    hold_net_2t=float(rh["net_2t_2l"]),
                    hold_bars=int(rh["hb"]),
                    trajectory=e.trajectory,
                    regime_tp_r=float(rh["tp_r"]),
                    reentry_opp_r=re_opp,
                )
            )
        return ScratchTimingLearner(
            registry=reg, min_regime_samples=35 if not is_mt4 else 20, min_trigger_count=8 if not is_mt4 else 5
        ).fit(samps, is_mt4=is_mt4)

    final_dom_a3_rules = _fit_final_laws(dom_c_a3, is_mt4=False)
    final_mt4_a3_rules = _fit_final_laws(mt4_a3, is_mt4=True)

    gates_a3 = _evaluate_six_promotion_gates(dom_a3_oof, mt4_a3_transfer, ret_a3)
    gates_full = _evaluate_six_promotion_gates(dom_full_oof, mt4_full_oof, ret_full)

    # Strip non-serializable objects before dumping JSON
    def _clean_oof(d: Mapping[str, Any]) -> dict[str, Any]:
        out = {
            k: v for k, v in d.items()
            if k not in ("last_fold_rules", "last_fold_quantiles", "fold_artifacts_by_year")
        }
        out["last_fold_rules"] = {rk: rv.to_dict() for rk, rv in d["last_fold_rules"].items()}
        out["last_fold_quantiles"] = d["last_fold_quantiles"].to_dict() if d["last_fold_quantiles"] is not None else None
        out["fold_years_evaluated"] = sorted(int(y) for y in d.get("fold_artifacts_by_year", {}).keys())
        return out

    # Deliverable 1: scratch_laws_report.md
    laws_md = render_scratch_laws_report_md(
        domestic_rules=final_dom_a3_rules,
        mt4_rules=final_mt4_a3_rules,
        oof_paired_tests={
            "国内现役3席位 (2020–2024 OOF)": dom_a3_oof["paired_bootstrap"],
            "国内全事件池对照 (2020–2024 OOF)": dom_full_oof["paired_bootstrap"],
            "MT4现役3席位·国内规则迁移 (2021–2024)": mt4_a3_transfer["paired_bootstrap"],
            "MT4现役3席位·独立OOF (2022–2024)": mt4_a3_oof["paired_bootstrap"],
        },
        data_cutoff=str(train_end_date)[:10],
        registry=reg,
    )
    (out_path / "scratch_laws_report.md").write_text(laws_md, encoding="utf-8")

    # Deliverable 2: regime_relay_comparison.json
    comparison_obj = {
        "schema": "self_learner_v61_stage1_regime_relay_comparison_v1",
        "train_end_date": str(train_end_date)[:10],
        "vault_consumed": {"domestic_oot_2025": 0, "domestic_vault_2026": 0, "mt4_oot_2025": 0, "mt4_vault_2026": 0},
        "timeframes_domestic": list(timeframes_domestic),
        "timeframes_mt4": list(timeframes_mt4),
        "primary_active3_six_gates": gates_a3,
        "control_fullpool_six_gates": gates_full,
        "tracks": {
            "domestic_active3": _clean_oof(dom_a3_oof),
            "domestic_fullpool": _clean_oof(dom_full_oof),
            "mt4_active3_domestic_transfer": _clean_oof(mt4_a3_transfer),
            "mt4_active3_self_fit": _clean_oof(mt4_a3_oof),
            "mt4_fullpool_self_fit": _clean_oof(mt4_full_oof),
        },
    }
    (out_path / "regime_relay_comparison.json").write_text(
        json.dumps(comparison_obj, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Deliverable 3: monthly_compound_ledger.json
    monthly_ledger = {
        "schema": "self_learner_v61_stage1_monthly_compound_ledger_v2",
        "domestic_active3_2lot_2t": {
            "v61_full": dom_a3_oof["arms_2t"]["arm_v61_full_2lot"],
            "flat_relay": dom_a3_oof["arms_2t"]["arm_flat_relay"],
            "regime_only": dom_a3_oof["arms_2t"]["arm_regime_only_2lot"],
            "trail3p": dom_a3_oof["arms_2t"]["arm_trail3p"],
            "fixed2r": dom_a3_oof["arms_2t"]["arm_fixed2r"],
            "portfolio_g1plus_2lot": dom_a3_oof["portfolio_g1plus"]["metrics_2t_2lot"],
        },
        "domestic_active3_1lot_2t": {
            "v61_full_1lot": dom_a3_oof["arms_2t"]["arm_v61_full_1lot"],
            "regime_only_1lot": dom_a3_oof["arms_2t"]["arm_regime_only_1lot"],
            "portfolio_g1plus_1lot": dom_a3_oof["portfolio_g1plus"]["metrics_2t_1lot"],
        },
        "mt4_active3_transfer_2t": {
            "v61_full": mt4_a3_transfer["arms_2t"]["arm_v61_full_2lot"],
            "flat_relay": mt4_a3_transfer["arms_2t"]["arm_flat_relay"],
            "regime_only": mt4_a3_transfer["arms_2t"]["arm_regime_only_2lot"],
            "trail3p": mt4_a3_transfer["arms_2t"]["arm_trail3p"],
            "fixed2r": mt4_a3_transfer["arms_2t"]["arm_fixed2r"],
            "portfolio_g1plus_2lot": mt4_a3_transfer["portfolio_g1plus"]["metrics_2t_2lot"],
        },
    }
    (out_path / "monthly_compound_ledger.json").write_text(
        json.dumps(monthly_ledger, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Deliverable 4: audit_manifest.json
    elapsed_sec = round(time.time() - t0, 2)
    peak_rss = round(_peak_rss_gb(), 3)
    max_obs_risk_u = max(
        float(dom_a3_oof["portfolio_g1plus"]["max_observed_symbol_net_risk_u"]),
        float(dom_full_oof["portfolio_g1plus"]["max_observed_symbol_net_risk_u"]),
        float(mt4_a3_transfer["portfolio_g1plus"]["max_observed_symbol_net_risk_u"]),
    )
    manifest = {
        "schema": "self_learner_v61_stage1_audit_manifest_v2",
        "train_end_date": str(train_end_date)[:10],
        "timeframes_domestic": list(timeframes_domestic),
        "timeframes_mt4": list(timeframes_mt4),
        "position_granularity": position_granularity,
        "v60_atlas_baseline": v60_baseline.to_manifest_dict(),
        "elapsed_seconds": elapsed_sec,
        "peak_rss_gb": peak_rss,
        "memory_budget_ok": bool(peak_rss < 2.1),
        "domestic_scan_counts": dom_counts,
        "mt4_scan_counts": mt4_counts,
        "subbar_incomplete_domestic_active3_oof": dom_a3_oof["subbar_incomplete_oof"],
        "subbar_incomplete_mt4_active3_oof": mt4_a3_transfer["subbar_incomplete_oof"],
        "same_symbol_net_risk_u_max": round(max_obs_risk_u, 6),
        "wave_dedup_rate_domestic_active3": dom_a3_oof["wave_dedup_rate"],
        "wave_dedup_rate_domestic_fullpool": dom_full_oof["wave_dedup_rate"],
        "relay_legs_accepted_domestic_active3": dom_a3_oof["relay_legs_accepted_oof"],
        "relay_legs_accepted_mt4_active3_transfer": mt4_a3_transfer["relay_legs_accepted_oof"],
        "contract_to_index_retention_active3": round(ret_a3, 4),
        "contract_to_index_retention_fullpool": round(ret_full, 4),
        "cartridge_consumption": {
            "domestic_oot_2025_used_this_run": 0,
            "domestic_oot_2025_total": "1/3",
            "domestic_vault_2026_total": "0/1",
            "mt4_oot_2025_total": "0/2",
            "mt4_vault_2026_total": "0/1",
        },
        "deliverables": [
            str(out_path / "scratch_laws_report.md"),
            str(out_path / "regime_relay_comparison.json"),
            str(out_path / "monthly_compound_ledger.json"),
            str(out_path / "audit_manifest.json"),
        ],
    }
    (out_path / "audit_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"manifest": manifest, "comparison": comparison_obj}


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="self_learner v6.1 Purged OOF Audit (<= 2024-12-31, 0 vault)")
    p.add_argument("--v60-atlas-dir", type=Path, default=DEFAULT_V60_ATLAS_DIR)
    p.add_argument("--domestic-archive", type=Path, default=DEFAULT_ARCHIVE_ROOT)
    p.add_argument("--mt4-sqlite", type=Path, default=DEFAULT_MT4_SQLITE)
    p.add_argument("--train-end-date", type=str, default="2024-12-31")
    p.add_argument("--timeframes-domestic", type=str, default="15m,30m,60m,120m")
    p.add_argument("--timeframes-mt4", type=str, default="30m,60m,240m")
    p.add_argument("--position-granularity", type=str, default="standard_2lot_and_1lot_compat")
    p.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    p.add_argument("--workers", type=int, default=4)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    tfs_dom = tuple(x.strip() for x in args.timeframes_domestic.split(",") if x.strip())
    tfs_mt4 = tuple(x.strip() for x in args.timeframes_mt4.split(",") if x.strip())
    res = run_v61_stage1_oof(
        v60_atlas_dir=args.v60_atlas_dir,
        archive_root=args.domestic_archive,
        mt4_sqlite=args.mt4_sqlite,
        train_end_date=args.train_end_date,
        timeframes_domestic=tfs_dom,
        timeframes_mt4=tfs_mt4,
        position_granularity=args.position_granularity,
        output_dir=args.output_dir,
        workers=int(args.workers),
    )
    m = res["manifest"]
    c = res["comparison"]
    print(f"[v6.1 Stage-1 OOF] Done in {m['elapsed_seconds']}s | peak_rss={m['peak_rss_gb']} GB | subbar_inc={m['subbar_incomplete_domestic_active3_oof']}")
    for tkey in ("domestic_active3", "domestic_fullpool", "mt4_active3_domestic_transfer"):
        tr = c["tracks"][tkey]
        print(f"\n=== {tkey} (raw={tr['n_raw_events']} prim={tr['n_primary_wave_events']} dedup={tr['wave_dedup_rate']*100:.1f}%) ===")
        for ak in ("arm_trail3p", "arm_fixed2r", "arm_flat_relay", "arm_regime_only_2lot", "arm_v61_full_2lot", "arm_v61_full_1lot"):
            a1 = tr["arms_1t"][ak]
            a2 = tr["arms_2t"][ak]
            print(
                f"  {ak:22s} | n={a2['n_trades']:4d} | 1t={a1['total_net_r']:+7.1f}R 2t={a2['total_net_r']:+7.1f}R({a2['mean_net_r']:+.4f}) "
                f"| w95={a2['winsorized_95_net_r']:+6.1f}R | mpr={a2['monthly_positive_ratio']*100:4.1f}% "
                f"| vel100={a2['net_r_per_100_hold_bars']:+5.2f}R | dd={a2['max_dd_hwm_pct']:4.1f}% calmar={a2['exposure_adjusted_calmar']:+5.2f} "
                f"| yrs={a2['positive_years']}/{a2['active_years']}"
            )
        pg = tr["portfolio_g1plus"]["metrics_2t_2lot"]
        print(
            f"  {'portfolio_g1plus_2lot':22s} | n={pg['n_trades']:4d} | 2t={pg['total_net_r']:+7.1f}R({pg['mean_net_r']:+.4f}) "
            f"| w95={pg['winsorized_95_net_r']:+6.1f}R | mpr={pg['monthly_positive_ratio']*100:4.1f}% "
            f"| dd={pg['max_dd_hwm_pct']:4.1f}% calmar={pg['exposure_adjusted_calmar']:+5.2f} | max_u={pg['max_net_risk_u']:.3f}"
        )
        print("  paired_bootstrap:", tr["paired_bootstrap"])
        print("  regimes:", tr["regime_counts_oof"], "scratches:", tr["scratch_trigger_counts_oof"], "relays:", tr["relay_legs_accepted_oof"], "downgrades:", tr["regime_iii_downgrades_oof"])
    print("\n=== PRIMARY ACTIVE-3 SIX GATES ===")
    print(json.dumps(c["primary_active3_six_gates"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
