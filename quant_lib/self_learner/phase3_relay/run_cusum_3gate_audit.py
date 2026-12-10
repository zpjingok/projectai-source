"""[DEPRECATED 2026-12-10 · ZPJ 授权 B] 本模块依赖已删除的 pre2025_fast_cache.npz（旧回踩死缓存），其历史结论一律标"待复核/不可复现"，严禁再用于新样本或老策略评估。
Pre-2025 Dual-Track Blind 3-Gate + WRC/SPA Audit for Pure-OHLC CUSUM Changepoint (`run_cusum_3gate_audit.py`).

Executes the locked 2-step constitutional validation strictly on `<= 2024-12-31` (`0` OOT_2025 / Vault_2026 use):
1. **Use 1 — Pre-Entry Breakout CUSUM Probe (`cusum_breakout_surge`)**:
   - Gate F1: Exact causality (`0.0`), mirror symmetry (`< 1e-10`), positive scale invariance (`< 1e-10`).
   - Gate F2: Non-redundancy vs frozen 18D features (`max |Spearman| < 0.70` and `VIF < 4.0`).
   - Gate F3: 5-fold Purged OOF `Delta AUC >= +0.02` AND cross-market sign consistency (Domestic + MT4).
   - Mandatory Security Gate: Studentized WRC & Hansen (2005) SPA across position-sizing / regime-boost
     rules on Domestic Active-3 (`60m/120m` real main contracts) and MT4 (`PRESET_C 60m/240m`),
     appending the official trial to `runs/evolution_ledger.jsonl` (`N_trials: 9 -> 10`).
2. **Use 2 — High-Profit (`>= +1.50R` hard floor, early `<1.5R` scratch banned) CUSUM Decay Harvest + Wave-Relay**:
   - Evaluates high-profit CUSUM momentum-decay harvest (`>= +1.50R` / `+1.80R`) paired with
     `WaveRelayEngine` scale-up re-entry on Domestic `60m/120m` Active-3 real main contracts and
     MT4 `60m/240m` `PRESET_C` (`2016–2024` / `2021–2024` Purged OOF), verified by WRC/SPA.
"""
from __future__ import annotations

import argparse
import gc
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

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
    MT4_2021_START_UTC,
    MT4_2025_START_UTC,
    OHLCVSeries,
    SESSION_BAR_TFS,
    SHANGHAI_UTC_OFFSET_SEC,
    DataBoundaryViolation,
    aggregate_1m_df_to_session_bars,
    archive_symbol_dir_name,
    build_ohlc_series_from_arrays,
    get_or_build_cost_spec,
    load_cost_specs,
    load_mt4_sqlite_series,
    load_tq_archive_series,
    slice_ohlc_series_to_close_cutoff,
)
from ..phase3_atlas import LeakageGuardError
from ..phase3_atlas.atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    _calibrate_subbar_break_profile,
    _detect_wide_aperture_candidates,
    _tf_to_minutes,
    simulate_candidate_event_outcomes,
)
from ..phase3_atlas.fsm_runner_stop_dissector import (
    DEFAULT_FAST_CACHE_NPZ,
    DEFAULT_FSM11_CACHE_NPZ,
    _dedup_pool_indices_by_physical_wave,
    _resolve_repo_path,
    extract_11fsm_substate_masks,
    load_fsm11_dissector_cache,
)
from ..phase3_atlas.sample_atlas import assert_no_post_2024_timestamps
from ..phase3_atlas.seed_fast_query import (
    CachedPoolView,
    load_pre2025_fast_cache,
    read_evolution_ledger_stats,
)
from ..phase3_atlas.wide_context_features import (
    CORE_18_FEATURE_NAMES,
    SeriesFeatureCache,
    compute_wide_context_18d,
)
from ..phase3_atlas.wide_ma20_anti_overheat_factor import (
    _ACTIVE_SEAT_BITS,
    _compute_5fold_purged_oof_delta_auc,
    _compute_f2_redundancy,
)
from ..exit_learner import is_next_open_blocked_by_limit_lock, normalize_underlying_symbol
from .compound_objective import evaluate_compound_metrics
from .cusum_changepoint import (
    CUSUM_PROBE_CN_NAME,
    CUSUM_PROBE_NAME,
    CusumExitConfig,
    compute_cusum_breakout_surge,
)
from .regime_exit_router import (
    ExitPolicySpec,
    F18,
    REGIME_II_ID,
    RegimeRegistry,
    RegimeSpec,
    RelayPolicySpec,
    WaveRelayEngine,
    _compute_sma_causal,
    simulate_regime_exit_trade,
)
from .scale_isomorphic_dedup import assign_causal_wave_clusters
from .wrc_ledger_gate import (
    DEFAULT_EVOLUTION_LEDGER,
    evaluate_multiple_testing_gate,
    record_rule_or_probe_trial_to_ledger,
)

LADDER_TUPLE_BY_IDX: tuple[tuple[int, int, int], ...] = (
    (5, 10, 20),
    (10, 20, 35),
    (20, 35, 50),
)


def verify_cusum_f1_invariants(n_trials: int = 12, seed: int = 20261209) -> dict[str, Any]:
    """Gate F1: Exact causality, mirror symmetry, and positive scale invariance for `cusum_breakout_surge`."""
    rng = np.random.default_rng(seed)
    max_causal = 0.0
    max_mirror = 0.0
    max_scale = 0.0

    for _ in range(n_trials):
        n = 220
        c = 1500.0 + np.cumsum(rng.normal(0.08, 3.0, size=n))
        o = np.roll(c, 1)
        o[0] = c[0]
        h = np.maximum(o, c) + rng.uniform(0.3, 3.5, size=n)
        l = np.minimum(o, c) - rng.uniform(0.3, 3.5, size=n)
        o_ts = 1650000000 + np.arange(n, dtype=np.int64) * 3600
        c_ts = o_ts + 3600

        fc_orig = SeriesFeatureCache.from_arrays(open_ts=o_ts, close_ts=c_ts, open_p=o, high_p=h, low_p=l, close_p=c)
        t_star = 150
        sgn = 1 if rng.random() > 0.5 else -1
        fms = (10, 20, 35)
        v_orig = compute_cusum_breakout_surge(fc_orig, t_star, sgn, fms)

        # 1. Causality: violently mutate t_star + 1 .. end
        o2, h2, l2, c2 = o.copy(), h.copy(), l.copy(), c.copy()
        o2[t_star + 1 :] *= 9.0
        h2[t_star + 1 :] *= 11.0
        l2[t_star + 1 :] *= 0.1
        c2[t_star + 1 :] *= 7.0
        fc_mut = SeriesFeatureCache.from_arrays(open_ts=o_ts, close_ts=c_ts, open_p=o2, high_p=h2, low_p=l2, close_p=c2)
        v_mut = compute_cusum_breakout_surge(fc_mut, t_star, sgn, fms)
        max_causal = max(max_causal, abs(v_orig - v_mut))

        # 2. Mirror symmetry: P' = K - P, sgn' = -sgn
        K = 9000.0
        fc_mir = SeriesFeatureCache.from_arrays(
            open_ts=o_ts, close_ts=c_ts, open_p=K - o, high_p=K - l, low_p=K - h, close_p=K - c
        )
        v_mir = compute_cusum_breakout_surge(fc_mir, t_star, -sgn, fms)
        max_mirror = max(max_mirror, abs(v_orig - v_mir))

        # 3. Positive scale invariance: P'' = alpha * P
        alpha = float(rng.uniform(0.13, 37.9))
        fc_scl = SeriesFeatureCache.from_arrays(
            open_ts=o_ts, close_ts=c_ts, open_p=alpha * o, high_p=alpha * h, low_p=alpha * l, close_p=alpha * c
        )
        v_scl = compute_cusum_breakout_surge(fc_scl, t_star, sgn, fms)
        max_scale = max(max_scale, abs(v_orig - v_scl))

    passed = bool(max_causal == 0.0 and max_mirror < 1e-10 and max_scale < 1e-10)
    return {
        "n_trials": n_trials,
        "causal_max_abs_diff": float(max_causal),
        "mirror_max_abs_diff": float(max_mirror),
        "scale_max_abs_diff": float(max_scale),
        "pass": passed,
    }


def _compute_cusum_on_cached_domestic_60_120(
    pool: CachedPoolView,
    archive_root: Path,
    *,
    target_mask: np.ndarray,
    history_end_date: str = "2024-12-31",
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Compute `cusum_breakout_surge` aligned to cached `<= 2024-12-31` domestic real-contract events."""
    assert_no_post_2024_timestamps(pool.close_ts, context="cusum_dom_cache")
    cutoff_ts = _parse_date_wall_end_excl(history_end_date)
    if cutoff_ts > DESIGN_2025_START_TS:
        raise LeakageGuardError("cutoff_ts > DESIGN_2025_START_TS")

    n = pool.z_18.shape[0]
    out = np.full(n, np.nan, dtype=np.float64)
    matched = np.zeros(n, dtype=bool)

    by_ct_tf: dict[tuple[str, str], list[int]] = {}
    for row_i in np.flatnonzero(target_mask).tolist():
        cname = pool.contracts[int(pool.contract_idx[row_i])]
        tf = pool.timeframes[int(pool.tf_idx[row_i])]
        by_ct_tf.setdefault((cname, tf), []).append(row_i)

    specs = load_cost_specs()
    data_cutoff = f"{history_end_date} 23:59:59"
    timeframes = tuple(pool.timeframes)
    n_chk = 0
    max_18d_err = 0.0

    for sym in CONSTITUTIONAL_ALL_15:
        spec = get_or_build_cost_spec(sym, cost_specs=specs)
        try:
            segs = load_cont_quote_segments(archive_root, sym, start_date="2016-01-01", end_date=history_end_date)
        except FileNotFoundError:
            continue
        c_sym_root = archive_root / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
        if not c_sym_root.is_dir():
            continue
        needed_contracts = {c for c, _, _ in segs if any((c, tf) in by_ct_tf for tf in timeframes)}
        if not needed_contracts:
            continue
        needed_tfs = [tf for tf in timeframes if any((c, tf) in by_ct_tf for c in needed_contracts)]

        idx_by_tf: dict[str, OHLCVSeries] = {}
        for tf in needed_tfs:
            try:
                idx_by_tf[tf] = load_tq_archive_series(
                    archive_root, sym, tf, source="auto", allow_2026=False, data_cutoff=data_cutoff,
                    cost_specs=specs, train_start_year=2015, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=700,
                )
            except (FileNotFoundError, DataBoundaryViolation):
                continue

        for contract_code, d0, d1 in segs:
            if contract_code not in needed_contracts:
                continue
            cdir = resolve_contract_dir(c_sym_root, contract_code, d0, d1)
            if cdir is None:
                continue
            seg_start_ts = _parse_date_wall_start(d0)
            seg_end_ts = min(_parse_date_wall_end_excl(d1), cutoff_ts)
            if seg_end_ts <= seg_start_ts:
                continue

            df_1m: pd.DataFrame | None = None
            if any((contract_code, tf) in by_ct_tf and tf in SESSION_BAR_TFS for tf in needed_tfs):
                f_1m = cdir / "1m.parquet"
                if f_1m.is_file():
                    try:
                        tmp1 = pd.read_parquet(f_1m, columns=["datetime", "open", "high", "low", "close"])
                        if not tmp1.empty:
                            df_1m = tmp1
                    except Exception:
                        df_1m = None

            for tf in needed_tfs:
                rows = by_ct_tf.get((contract_code, tf))
                if not rows:
                    continue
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
                    symbol=ser_c.symbol, code=sym, timeframe=ser_c.timeframe, tf_seconds=ser_c.tf_seconds,
                    open_ts=ser_c.open_ts, close_ts=ser_c.close_ts, open=ser_c.open, high=ser_c.high,
                    low=ser_c.low, close=ser_c.close, is_limit_lock=ser_c.is_limit_lock,
                    cost_spec=ser_c.cost_spec, limit_lock_dir=ser_c.limit_lock_dir, eval_window_mask=ew_seg,
                )
                ser_c, _ = _prepend_ratio_anchored_index_warmup(ser_c, idx_by_tf.get(tf), target_pre_bars=600)
                fc = SeriesFeatureCache.from_series(ser_c)
                cts_arr = ser_c.close_ts
                for row_i in rows:
                    tc = int(pool.close_ts[row_i])
                    pos = int(np.searchsorted(cts_arr, tc, side="left"))
                    if pos < cts_arr.shape[0] and int(cts_arr[pos]) == tc:
                        sgn_i = int(pool.sgn[row_i])
                        lad_i = LADDER_TUPLE_BY_IDX[min(int(pool.ladder_idx[row_i]), len(LADDER_TUPLE_BY_IDX) - 1)]
                        out[row_i] = compute_cusum_breakout_surge(fc, pos, sgn_i, lad_i)
                        matched[row_i] = True
                        if n_chk < 64:
                            x18_chk = compute_wide_context_18d(fc, pos, sgn_i, lad_i)
                            err = float(np.max(np.abs(x18_chk.astype(np.float32) - pool.features_18[row_i])))
                            max_18d_err = max(max_18d_err, err)
                            n_chk += 1
                del ser_c, fc
            del df_1m
        del idx_by_tf
        gc.collect()

    return out, matched, {
        "n_requested": int(np.sum(target_mask)),
        "n_matched": int(np.sum(matched & target_mask)),
        "match_rate": round(float(np.sum(matched & target_mask)) / max(1.0, float(np.sum(target_mask))), 6),
        "max_18d_align_err": round(max_18d_err, 8),
    }


def _compute_cusum_on_cached_mt4(
    pool: CachedPoolView,
    mt4_sqlite: Path,
    *,
    target_mask: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    assert_no_post_2024_timestamps(pool.close_ts, context="cusum_mt4_cache")
    n = pool.z_18.shape[0]
    out = np.full(n, np.nan, dtype=np.float64)
    matched = np.zeros(n, dtype=bool)

    by_sym_tf: dict[tuple[str, str], list[int]] = {}
    for row_i in np.flatnonzero(target_mask).tolist():
        sname = pool.symbols[int(pool.sym_idx[row_i])]
        tf = pool.timeframes[int(pool.tf_idx[row_i])]
        by_sym_tf.setdefault((sname, tf), []).append(row_i)

    for (sname, tf), rows in by_sym_tf.items():
        try:
            ser = load_mt4_sqlite_series(
                mt4_sqlite, sname, tf, eval_start_ts=MT4_2021_START_UTC, eval_end_ts=MT4_2025_START_UTC, warmup_bars=600
            )
        except DataBoundaryViolation:
            continue
        fc = SeriesFeatureCache.from_series(ser)
        cts_arr = ser.close_ts
        for row_i in rows:
            tc = int(pool.close_ts[row_i])
            pos = int(np.searchsorted(cts_arr, tc, side="left"))
            if pos < cts_arr.shape[0] and int(cts_arr[pos]) == tc:
                sgn_i = int(pool.sgn[row_i])
                lad_i = LADDER_TUPLE_BY_IDX[min(int(pool.ladder_idx[row_i]), len(LADDER_TUPLE_BY_IDX) - 1)]
                out[row_i] = compute_cusum_breakout_surge(fc, pos, sgn_i, lad_i)
                matched[row_i] = True

    return out, matched, {
        "n_requested": int(np.sum(target_mask)),
        "n_matched": int(np.sum(matched & target_mask)),
        "match_rate": round(float(np.sum(matched & target_mask)) / max(1.0, float(np.sum(target_mask))), 6),
    }


def _evaluate_high_profit_cusum_exit_and_relay_60_120(
    archive_root: Path,
    mt4_sqlite: Path,
    ledger_path: Path,
) -> dict[str, Any]:
    """Evaluate Use 2: High-Profit (`>= +1.50R` / `+1.80R`, ZERO early scratch) CUSUM Decay Harvest + Wave-Relay
    on focused swing timeframes: Domestic Active-3 (`60m, 120m`) & MT4 `PRESET_C` (`60m, 240m`), `<= 2024-12-31`."""
    BIT_DOM_A3 = (np.uint64(1) << np.uint64(0)) | (np.uint64(1) << np.uint64(26)) | (np.uint64(1) << np.uint64(32))
    BIT_MT4_PC = np.uint64(1) << np.uint64(32)

    reg = RegimeRegistry()
    # Arm specifications for Use-2 comparison (all strictly ban < +1.50R early scratch!)
    spec_cusum_15 = RegimeSpec(
        regime_id="CUSUM_HARVEST_1P5R",
        cn_name="高浮盈1.5R累积和锁利",
        priority=10,
        fallback_regime_id="CUSUM_HARVEST_1P5R",
        pre_entry_rule=lambda x, q: True,
        launch_confirm_rule=None,
        exit_policy=ExitPolicySpec(
            policy_mode="swing_harvest",
            tp_r=3.2,
            enable_stall_exit=False,
            enable_cusum_decay_exit=True,
            cusum_min_profit_r=1.50,
            cusum_kappa_decay=0.25,
            cusum_h_decay=1.10,
            max_hold_hours=120,
        ),
        relay_policy=RelayPolicySpec(allow_relay=True, max_relay_legs=3, min_realized_r=1.2),
        scratch_slot="CUSUM_HARVEST_1P5R",
    )
    spec_cusum_18 = RegimeSpec(
        regime_id="CUSUM_HARVEST_1P8R",
        cn_name="高浮盈1.8R累积和锁利",
        priority=10,
        fallback_regime_id="CUSUM_HARVEST_1P8R",
        pre_entry_rule=lambda x, q: True,
        launch_confirm_rule=None,
        exit_policy=ExitPolicySpec(
            policy_mode="swing_harvest",
            tp_r=3.5,
            enable_stall_exit=False,
            enable_cusum_decay_exit=True,
            cusum_min_profit_r=1.80,
            cusum_kappa_decay=0.25,
            cusum_h_decay=1.10,
            max_hold_hours=120,
        ),
        relay_policy=RelayPolicySpec(allow_relay=True, max_relay_legs=3, min_realized_r=1.2),
        scratch_slot="CUSUM_HARVEST_1P8R",
    )
    reg.register(spec_cusum_15, replace=True)
    reg.register(spec_cusum_18, replace=True)

    def _scan_one_series(series: OHLCVSeries, bit_mask_req: np.uint64, cutoff_ts: int, sub_5m: OHLCVSeries | None) -> list[dict[str, Any]]:
        if series.n <= 265:
            return []
        fc = SeriesFeatureCache.from_series(series)
        ew = np.asarray(series.eval_window_mask, dtype=bool)
        cands = _detect_wide_aperture_candidates(fc, ew, min_warmup=260, dedup_bars=4)
        if not cands:
            return []
        fsm_masks = extract_11fsm_substate_masks(series.open, series.high, series.low, series.close)
        sub_prof = _calibrate_subbar_break_profile(sub_5m, parent_series=series) if (sub_5m is not None and sub_5m.n > 0) else None
        ma_cache = {p: _compute_sma_causal(series.close, p) for p in (5, 10, 20, 35, 50)}
        tick = max(float(series.cost_spec.tick), 1e-12)
        c2_px = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))
        rows = []

        for t_idx, sgn, lad in cands:
            if t_idx + 1 >= series.n or int(series.close_ts[t_idx]) > cutoff_ts:
                continue
            if (fsm_masks[int(sgn)][t_idx] & bit_mask_req) == np.uint64(0):
                continue
            f_p = int(lad[0])
            lo_st = max(0, t_idx - f_p - 2)
            c_t = float(series.close[t_idx])
            struct_dist = (c_t - float(np.min(series.low[lo_st : t_idx + 1])) + tick) if sgn == 1 else (float(np.max(series.high[lo_st : t_idx + 1])) - c_t + tick)
            atr_t = float(fc.atr14[t_idx])
            r_struct = max(struct_dist, 0.5 * atr_t)
            if (r_struct / tick) < 10.0:
                continue
            if bool(series.limit_lock_dir is not None and np.any(series.limit_lock_dir != 0)):
                if is_next_open_blocked_by_limit_lock(series, t_idx, sgn):
                    continue

            sim = simulate_candidate_event_outcomes(series, t_idx, sgn, r_struct, sub_series=sub_5m, sub_profile=sub_prof)
            t3_idx = min(series.n - 1, int(np.searchsorted(series.close_ts, int(sim["trail3p_exit_ts"]), side="left")))
            f2_idx = min(series.n - 1, int(np.searchsorted(series.close_ts, int(sim["fixed2r_exit_ts"]), side="left")))

            def _sim_with_relay(sp: RegimeSpec) -> tuple[float, int, int, int]:
                ex0 = simulate_regime_exit_trade(
                    series, t_idx, sgn, r_struct, f_p, atr_t, 6.0,
                    regime_spec=sp, sub_series=sub_5m, sub_profile=sub_prof, ma_fast_arr=ma_cache.get(f_p),
                )
                tot_2t = float(ex0.net_2t_2lot)
                tot_hb = int(ex0.hold_bars)
                last_ex_ts = int(ex0.exit_ts)
                n_rel = 0
                eng = WaveRelayEngine(registry=reg)
                ws = eng.activate_watch(
                    symbol=series.code, direction=int(sgn), regime_id=sp.regime_id,
                    prev_ladder=(int(lad[0]), int(lad[1]), int(lad[2])),
                    exit_bar_idx=int(ex0.exit_bar_idx), exit_ts=int(ex0.exit_ts),
                    realized_r=float(ex0.net_2t_2lot), wave_extreme_px=float(ex0.wave_extreme_px),
                    leg_index=1, has_active_runner=False, cost_2t_r=float(c2_px / max(r_struct, 1e-12)),
                )
                if ws is not None:
                    for b_i in range(max(0, ws.watch_start_idx + 2), min(series.n - 2, ws.watch_expire_idx) + 1):
                        if int(series.close_ts[b_i]) > cutoff_ts:
                            break
                        trig = eng.check_reentry_at_bar(series, b_i, series.code, int(sgn), atr14_arr=fc.atr14, ma_cache=ma_cache)
                        if trig is not None:
                            tr_i = int(trig.bar_idx)
                            if tr_i + 1 < series.n:
                                ex_r = simulate_regime_exit_trade(
                                    series, tr_i, sgn, float(trig.r_struct_relay), int(trig.next_ladder[0]),
                                    max(float(fc.atr14[tr_i]), 1e-12), 6.0, regime_spec=sp,
                                    sub_series=sub_5m, sub_profile=sub_prof, ma_fast_arr=ma_cache.get(int(trig.next_ladder[0])),
                                )
                                tot_2t += float(ex_r.net_2t_2lot)
                                tot_hb += int(ex_r.hold_bars)
                                last_ex_ts = max(last_ex_ts, int(ex_r.exit_ts))
                                n_rel += 1
                            break
                return tot_2t, tot_hb, last_ex_ts, n_rel

            c15_r, c15_hb, c15_ts, c15_rel = _sim_with_relay(spec_cusum_15)
            c18_r, c18_hb, c18_ts, c18_rel = _sim_with_relay(spec_cusum_18)
            rows.append({
                "symbol": series.code,
                "direction": int(sgn),
                "timeframe": series.timeframe,
                "ma_fms": (int(lad[0]), int(lad[1]), int(lad[2])),
                "initial_stop_ticks": float(r_struct / tick),
                "entry_edge_score": 1.0,
                "decision_close_ts": int(series.close_ts[t_idx]),
                "entry_ts": int(series.open_ts[t_idx + 1]),
                "cusum_surge": compute_cusum_breakout_surge(fc, t_idx, sgn, lad),
                "trail3p_2t": float(sim["trail3p_net_2t"]),
                "trail3p_hb": max(1, t3_idx - t_idx),
                "trail3p_ts": int(sim["trail3p_exit_ts"]),
                "fixed2r_2t": float(sim["fixed2r_net_2t"]),
                "fixed2r_hb": max(1, f2_idx - t_idx),
                "fixed2r_ts": int(sim["fixed2r_exit_ts"]),
                "cusum15_relay_2t": c15_r,
                "cusum15_hb": c15_hb,
                "cusum15_ts": c15_ts,
                "cusum15_relays": c15_rel,
                "cusum18_relay_2t": c18_r,
                "cusum18_hb": c18_hb,
                "cusum18_ts": c18_ts,
                "cusum18_relays": c18_rel,
            })
        return rows

    # 1. Scan Domestic 60m + 120m Active-3 real main contracts (2016..2024)
    cutoff_dom = _parse_date_wall_end_excl("2024-12-31")
    specs = load_cost_specs()
    dom_rows: list[dict[str, Any]] = []
    for sym in CONSTITUTIONAL_ALL_15:
        spec = get_or_build_cost_spec(sym, cost_specs=specs)
        idx_by_tf = {}
        for tf in ("60m", "120m"):
            try:
                idx_by_tf[tf] = load_tq_archive_series(
                    archive_root, sym, tf, source="auto", allow_2026=False, data_cutoff="2024-12-31 23:59:59",
                    cost_specs=specs, train_start_year=2015, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=700,
                )
            except (FileNotFoundError, DataBoundaryViolation):
                continue
        try:
            segs = load_cont_quote_segments(archive_root, sym, start_date="2016-01-01", end_date="2024-12-31")
        except FileNotFoundError:
            segs = []
        c_sym_root = archive_root / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
        if c_sym_root.is_dir():
            for contract_code, d0, d1 in segs:
                cdir = resolve_contract_dir(c_sym_root, contract_code, d0, d1)
                if cdir is None:
                    continue
                seg_s = _parse_date_wall_start(d0)
                seg_e = min(_parse_date_wall_end_excl(d1), cutoff_dom)
                if seg_e <= seg_s:
                    continue
                df_1m = None
                f_1m = cdir / "1m.parquet"
                if f_1m.is_file():
                    try:
                        tmp = pd.read_parquet(f_1m, columns=["datetime", "open", "high", "low", "close"])
                        if not tmp.empty:
                            df_1m = tmp
                    except Exception:
                        df_1m = None
                sub_5m = None
                f_5m = cdir / "5m.parquet"
                if f_5m.is_file():
                    try:
                        so_ts, sc_ts, so_p, sh_p, sl_p, sc_p, _ = _load_contract_bar_arrays(cdir, "5m", sym)
                        sub_5m = slice_ohlc_series_to_close_cutoff(
                            build_ohlc_series_from_arrays(
                                symbol=contract_code, timeframe="5m", open_ts=so_ts, open_p=so_p,
                                high_p=sh_p, low_p=sl_p, close_p=sc_p, cost_spec=spec, close_ts=sc_ts,
                                is_24x7=False, has_price_limits=True,
                            ),
                            cutoff_dom,
                        )
                    except Exception:
                        sub_5m = None
                for tf in ("60m", "120m"):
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
                        except Exception:
                            continue
                    try:
                        ser_c = slice_ohlc_series_to_close_cutoff(
                            build_ohlc_series_from_arrays(
                                symbol=contract_code, timeframe=tf, open_ts=o_ts, open_p=o, high_p=h, low_p=l, close_p=c,
                                cost_spec=spec, close_ts=c_ts, is_24x7=False, has_price_limits=True,
                            ),
                            cutoff_dom,
                        )
                    except DataBoundaryViolation:
                        continue
                    ew_seg = (ser_c.open_ts >= seg_s) & (ser_c.close_ts <= seg_e)
                    if not bool(np.any(ew_seg)):
                        continue
                    ser_c = OHLCVSeries(
                        symbol=ser_c.symbol, code=sym, timeframe=tf, tf_seconds=ser_c.tf_seconds,
                        open_ts=ser_c.open_ts, close_ts=ser_c.close_ts, open=ser_c.open, high=ser_c.high,
                        low=ser_c.low, close=ser_c.close, is_limit_lock=ser_c.is_limit_lock,
                        cost_spec=ser_c.cost_spec, limit_lock_dir=ser_c.limit_lock_dir, eval_window_mask=ew_seg,
                    )
                    ser_c, _ = _prepend_ratio_anchored_index_warmup(ser_c, idx_by_tf.get(tf), target_pre_bars=600)
                    dom_rows.extend(_scan_one_series(ser_c, BIT_DOM_A3, cutoff_dom, sub_5m))
                del df_1m, sub_5m
        del idx_by_tf
        gc.collect()

    # 2. Scan MT4 60m + 240m PRESET_C (2021..2024)
    mt4_rows: list[dict[str, Any]] = []
    for sym in ("XAUUSD", "OILUSD"):
        try:
            sub_5m = load_mt4_sqlite_series(mt4_sqlite, sym, "5m", eval_start_ts=MT4_2021_START_UTC, eval_end_ts=MT4_2025_START_UTC, warmup_bars=0)
        except DataBoundaryViolation:
            sub_5m = None
        for tf in ("60m", "240m"):
            try:
                ser_m = load_mt4_sqlite_series(mt4_sqlite, sym, tf, eval_start_ts=MT4_2021_START_UTC, eval_end_ts=MT4_2025_START_UTC, warmup_bars=600)
            except DataBoundaryViolation:
                continue
            mt4_rows.extend(_scan_one_series(ser_m, BIT_MT4_PC, MT4_2025_START_UTC, sub_5m))

    class _Wrap:
        def __init__(self, d: dict[str, Any]):
            self.__dict__.update(d)

    def _eval_track(rows: list[dict[str, Any]], *, is_mt4: bool, start_ts_oof: int, min_cl: int) -> dict[str, Any]:
        oof_rows = [r for r in rows if int(r["decision_close_ts"]) >= start_ts_oof]
        wraps = [_Wrap(r) for r in oof_rows]
        assigns = assign_causal_wave_clusters(wraps, min_stop_ticks=10.0)
        prim = sorted(
            [r for r, a in zip(oof_rows, assigns) if a.is_cluster_primary],
            key=lambda x: (x["entry_ts"], x["symbol"], x["timeframe"]),
        )
        # Shared C-01 non-overlapping mask (using trail3p exit for clean paired WRC/SPA)
        last_ex: dict[str, int] = {}
        paired: list[dict[str, Any]] = []
        for r in prim:
            u = normalize_underlying_symbol(r["symbol"])
            if int(r["entry_ts"]) <= last_ex.get(u, -1):
                continue
            paired.append(r)
            last_ex[u] = int(r["trail3p_ts"])

        ts = [r["decision_close_ts"] for r in paired]
        t3_r = [r["trail3p_2t"] for r in paired]
        f2_r = [r["fixed2r_2t"] for r in paired]
        c15_r = [r["cusum15_relay_2t"] for r in paired]
        c18_r = [r["cusum18_relay_2t"] for r in paired]

        wrc_vs_trail = evaluate_multiple_testing_gate(
            {"cusum_1p5r_relay": c15_r, "cusum_1p8r_relay": c18_r},
            t3_r,
            ts,
            is_mt4=is_mt4,
            ledger_path=ledger_path,
            winsorize_pct=95.0,
        )
        wrc_vs_raw = evaluate_multiple_testing_gate(
            {"cusum_1p5r_relay": c15_r, "cusum_1p8r_relay": c18_r},
            t3_r,
            ts,
            is_mt4=is_mt4,
            ledger_path=ledger_path,
            winsorize_pct=None,
        )
        return {
            "n_paired_waves": len(paired),
            "total_relays_1p5r": int(sum(r["cusum15_relays"] for r in paired)),
            "total_relays_1p8r": int(sum(r["cusum18_relays"] for r in paired)),
            "metrics_trail3p_2t": evaluate_compound_metrics(
                t3_r, [r["trail3p_hb"] for r in paired], [r["trail3p_ts"] for r in paired], min_wave_clusters=min_cl
            ).to_dict(),
            "metrics_fixed2r_2t": evaluate_compound_metrics(
                f2_r, [r["fixed2r_hb"] for r in paired], [r["fixed2r_ts"] for r in paired], min_wave_clusters=min_cl
            ).to_dict(),
            "metrics_cusum_1p5r_relay_2t": evaluate_compound_metrics(
                c15_r, [r["cusum15_hb"] for r in paired], [r["cusum15_ts"] for r in paired], min_wave_clusters=min_cl
            ).to_dict(),
            "metrics_cusum_1p8r_relay_2t": evaluate_compound_metrics(
                c18_r, [r["cusum18_hb"] for r in paired], [r["cusum18_ts"] for r in paired], min_wave_clusters=min_cl
            ).to_dict(),
            "wrc_spa_winsorized95_vs_trail3p": wrc_vs_trail.to_dict(),
            "wrc_spa_unclipped_vs_trail3p": wrc_vs_raw.to_dict(),
        }

    return {
        "domestic_60_120_active3_2020_2024": _eval_track(
            dom_rows, is_mt4=False, start_ts_oof=_parse_date_wall_start("2020-01-01"), min_cl=100
        ),
        "mt4_60_240_preset_c_2021_2024": _eval_track(
            mt4_rows, is_mt4=True, start_ts_oof=MT4_2021_START_UTC, min_cl=20
        ),
    }


def run_cusum_3gate_and_wrc_audit(
    *,
    archive_root: Path | str = "market-data/tq-pro-archive",
    mt4_sqlite: Path | str = "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
    out_dir: Path | str = "runs/v61_cusum_wrc_audit",
    record_ledger: bool = True,
) -> dict[str, Any]:
    t0 = time.time()
    arch_p = _resolve_repo_path(archive_root)
    mt4_p = _resolve_repo_path(mt4_sqlite)
    out_p = _resolve_repo_path(out_dir)
    ledger_p = _resolve_repo_path("runs/evolution_ledger.jsonl")
    out_p.mkdir(parents=True, exist_ok=True)

    # 1. Load pre-2025 frozen caches (`<= 2024-12-31`)
    fsm_cache = load_fsm11_dissector_cache()
    fast_cache = fsm_cache.fast_cache
    dom = fast_cache.dom_all15
    mt4 = fast_cache.mt4
    assert_no_post_2024_timestamps(dom.close_ts, context="cusum_audit_dom")
    assert_no_post_2024_timestamps(mt4.close_ts, context="cusum_audit_mt4")

    dom_tf_set = {i for i, tf in enumerate(dom.timeframes) if tf in ("60m", "120m")}
    mt4_tf_set = {i for i, tf in enumerate(mt4.timeframes) if tf in ("60m", "240m")}
    dom_tf_mask = np.isin(dom.tf_idx, sorted(dom_tf_set))
    mt4_tf_mask = np.isin(mt4.tf_idx, sorted(mt4_tf_set))

    # 2. Gate F1: Exact causality, mirror symmetry, scale invariance
    f1 = verify_cusum_f1_invariants(n_trials=16)

    # 3. Compute `cusum_breakout_surge` on Domestic 60m/120m real main contracts + MT4 60m/240m
    dom_cusum, dom_matched, dom_align = _compute_cusum_on_cached_domestic_60_120(dom, arch_p, target_mask=dom_tf_mask)
    mt4_cusum, mt4_matched, mt4_align = _compute_cusum_on_cached_mt4(mt4, mt4_p, target_mask=mt4_tf_mask)

    dom_ok = dom_tf_mask & dom_matched & np.isfinite(dom_cusum)
    mt4_ok = mt4_tf_mask & mt4_matched & np.isfinite(mt4_cusum)

    # 4. Gate F2: Non-redundancy vs frozen 18D features
    f2 = _compute_f2_redundancy(dom.z_18[dom_ok], dom_cusum[dom_ok], CORE_18_FEATURE_NAMES)

    # 5. Gate F3: 5-fold Purged OOF Delta AUC + cross-market sign consistency on deduped physical waves
    dom_dedup, _ = _dedup_pool_indices_by_physical_wave(dom, np.flatnonzero(dom_ok))
    mt4_dedup, _ = _dedup_pool_indices_by_physical_wave(mt4, np.flatnonzero(mt4_ok))

    dom_y_run = (dom.trail3p_net_2t[dom_dedup] > 0.0).astype(np.int32)
    mt4_y_run = (mt4.trail3p_net_2t[mt4_dedup] > 0.0).astype(np.int32)
    dom_oof_auc = _compute_5fold_purged_oof_delta_auc(
        dom.close_ts[dom_dedup], dom.z_18[dom_dedup], dom_cusum[dom_dedup], dom_y_run
    )
    mt4_oof_auc = _compute_5fold_purged_oof_delta_auc(
        mt4.close_ts[mt4_dedup], mt4.z_18[mt4_dedup], mt4_cusum[mt4_dedup], mt4_y_run
    )
    dom_rho = float(spearmanr(dom_cusum[dom_dedup], dom.trail3p_net_2t[dom_dedup]).statistic)
    mt4_rho = float(spearmanr(mt4_cusum[mt4_dedup], mt4.trail3p_net_2t[mt4_dedup]).statistic)
    if not np.isfinite(dom_rho):
        dom_rho = 0.0
    if not np.isfinite(mt4_rho):
        mt4_rho = 0.0
    cross_consistent = bool((dom_rho * mt4_rho) > 0.0)
    f3_raw_pass = bool(dom_oof_auc["delta_auc"] >= 0.02 and cross_consistent and abs(dom_rho) > 0.0)

    # 6. Pre-entry position-sizing / breakout-boost WRC/SPA test on Active-3 (`60m/120m`)
    dom_bits = fsm_cache.dom_all15_mask
    bit_a3 = (
        (np.uint64(1) << np.uint64(_ACTIVE_SEAT_BITS["FSM_09_BO"]))
        | (np.uint64(1) << np.uint64(_ACTIVE_SEAT_BITS["FSM_01"]))
        | (np.uint64(1) << np.uint64(_ACTIVE_SEAT_BITS["PRESET_C"]))
    )
    dom_a3_idx, _ = _dedup_pool_indices_by_physical_wave(
        dom, np.flatnonzero(dom_ok & ((dom_bits & bit_a3) != np.uint64(0)))
    )
    # Causal expanding-quantile sizing trials for `cusum_breakout_surge` (no future quantile leak!)
    ord_a3 = np.argsort(dom.close_ts[dom_a3_idx], kind="mergesort")
    a3_idx = dom_a3_idx[ord_a3]
    a3_ts = dom.close_ts[a3_idx]
    a3_r2 = dom.trail3p_net_2t[a3_idx]
    a3_c = dom_cusum[a3_idx]

    # Build 2 causal OOF sizing rules using pre-2020 calibration evaluated on 2020..2024
    cut_2020 = _parse_date_wall_start("2020-01-01")
    cal_m = a3_ts < (cut_2020 - 7 * 86400)
    oof_m = a3_ts >= cut_2020
    q25_cal = float(np.percentile(a3_c[cal_m], 25.0)) if np.any(cal_m) else 0.3
    q75_cal = float(np.percentile(a3_c[cal_m], 75.0)) if np.any(cal_m) else 1.5

    r_base_oof = a3_r2[oof_m]
    c_oof = a3_c[oof_m]
    ts_oof = a3_ts[oof_m]
    # Trial A: Downweight weak-CUSUM false spikes (`< q25` -> 0.5x)
    r_down_weak = np.where(c_oof < q25_cal, 0.5 * r_base_oof, 1.0 * r_base_oof)
    # Trial B: Downweight extreme over-extended CUSUM (`> q75` -> 0.5x, anti-climax)
    r_down_high = np.where(c_oof > q75_cal, 0.5 * r_base_oof, 1.0 * r_base_oof)

    wrc_entry_gate = evaluate_multiple_testing_gate(
        {
            "downweight_weak_cusum_q25_0p5x": r_down_weak,
            "downweight_climax_cusum_q75_0p5x": r_down_high,
        },
        r_base_oof,
        ts_oof,
        is_mt4=False,
        ledger_path=ledger_p,
        winsorize_pct=None,
    )

    # 7. Append mandatory trial record to `runs/evolution_ledger.jsonl`
    ledger_entry = None
    if record_ledger:
        ledger_entry = record_rule_or_probe_trial_to_ledger(
            formula_name=CUSUM_PROBE_NAME,
            cn_name=CUSUM_PROBE_CN_NAME,
            seed_ids=["stat_method:page_cusum_1954_breakout_surge"],
            f1_pass=bool(f1["pass"]),
            f2_pass=bool(f2["pass"]),
            f2_max_rho=float(f2["max_abs_spearman"]),
            f2_vif=float(f2["vif"]),
            f3_pass=bool(f3_raw_pass),
            f3_dom_contract_delta_auc=float(dom_oof_auc["delta_auc"]),
            f3_dom_effect_dir=round(dom_rho, 5),
            f3_mt4_effect_dir=round(mt4_rho, 5),
            f3_cross_market_consistent=cross_consistent,
            wrc_verdict=wrc_entry_gate,
            source_run="2026-12-09_v61_cusum_3gate_and_wrc_audit",
            ledger_path=ledger_p,
        )

    # 8. Evaluate Use 2: High-Profit (`>= +1.50R` / `+1.80R`, ZERO `<1.5R` scratch) CUSUM Harvest + Wave-Relay
    use2_exit_relay = _evaluate_high_profit_cusum_exit_and_relay_60_120(arch_p, mt4_p, ledger_p)

    lstats_after = read_evolution_ledger_stats(ledger_p)
    report = {
        "schema": "self_learner_v61_cusum_3gate_and_wrc_audit_v1",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "history_cutoff": "2024-12-31",
        "vault_consumed": {"domestic_oot_2025": 0, "domestic_vault_2026": 0, "mt4_oot_2025": 0, "mt4_vault_2026": 0},
        "elapsed_seconds": round(time.time() - t0, 2),
        "alignment": {"domestic_60_120": dom_align, "mt4_60_240": mt4_align},
        "use1_breakout_probe_3gate": {
            "probe_name": CUSUM_PROBE_NAME,
            "cn_name": CUSUM_PROBE_CN_NAME,
            "f1": f1,
            "f2": f2,
            "f3": {
                "dom_oof_auc": dom_oof_auc,
                "mt4_oof_auc": mt4_oof_auc,
                "dom_spearman_trail3p_2t": round(dom_rho, 5),
                "mt4_spearman_trail3p_2t": round(mt4_rho, 5),
                "cross_market_consistent": cross_consistent,
                "f3_raw_pass": f3_raw_pass,
            },
            "active3_sizing_trials_oof_2020_2024": {
                "n_oof_waves": int(r_base_oof.size),
                "q25_cal": round(q25_cal, 4),
                "q75_cal": round(q75_cal, 4),
                "base_sum_2t_r": round(float(np.sum(r_base_oof)), 2),
                "downweight_weak_q25_sum_2t_r": round(float(np.sum(r_down_weak)), 2),
                "downweight_climax_q75_sum_2t_r": round(float(np.sum(r_down_high)), 2),
                "wrc_spa_gate": wrc_entry_gate.to_dict(),
            },
            "final_verdict": "ACCEPT" if (f1["pass"] and f2["pass"] and f3_raw_pass and wrc_entry_gate.gate_passed) else "REJECT",
        },
        "use2_high_profit_cusum_harvest_and_relay": use2_exit_relay,
        "ledger": {
            "entry_appended": ledger_entry,
            "stats_after": lstats_after,
        },
    }

    (out_p / "cusum_3gate_wrc_audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Pre-2025 Dual-Track CUSUM 3-Gate + WRC/SPA Audit")
    p.add_argument("--no-record-ledger", action="store_true")
    p.add_argument("--output-dir", type=str, default="runs/v61_cusum_wrc_audit")
    args = p.parse_args(argv)
    rep = run_cusum_3gate_and_wrc_audit(out_dir=args.output_dir, record_ledger=(not args.no_record_ledger))
    print(json.dumps(rep["use1_breakout_probe_3gate"], ensure_ascii=False, indent=2))
    print("=== USE 2: HIGH-PROFIT (>=1.5R) CUSUM HARVEST + WAVE-RELAY ===")
    for k, v in rep["use2_high_profit_cusum_harvest_and_relay"].items():
        print(f"--- {k} (n={v['n_paired_waves']}, relays_1.5R={v['total_relays_1p5r']}, relays_1.8R={v['total_relays_1p8r']}) ---")
        for mname in ("metrics_trail3p_2t", "metrics_fixed2r_2t", "metrics_cusum_1p5r_relay_2t", "metrics_cusum_1p8r_relay_2t"):
            m = v[mname]
            print(
                f"  {mname:30s}: tot2t={m['total_net_r']:+7.2f}R | w95={m['winsorized_95_net_r']:+7.2f}R "
                f"| mpr={m['monthly_positive_ratio']*100:4.1f}% | hb={m['mean_hold_bars']:5.1f} "
                f"| ddR={m['max_dd_r']:5.1f}R ({m['max_dd_hwm_pct']:4.1f}%) | mar={m['mar_r']:+.2f}"
            )
        print("  WRC/SPA (w95 vs trail3p):", v["wrc_spa_winsorized95_vs_trail3p"])
        print("  WRC/SPA (raw vs trail3p):", v["wrc_spa_unclipped_vs_trail3p"])
    print("Ledger stats after:", rep["ledger"]["stats_after"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
