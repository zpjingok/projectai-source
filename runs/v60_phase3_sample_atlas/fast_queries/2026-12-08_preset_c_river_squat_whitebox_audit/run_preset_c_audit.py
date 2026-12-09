"""Full Constitutional 7-Metric Backtest & Orthogonality Audit (`<= 2024-12-31`) for
`Preset C: SwingRiverSquatArcFSM` (`distilled_presets_v1.py`), Alone and Combined with `Preset A: SwingC0CompressedFanFSM`.

Strict Compliance (`AGENTS.md` + `docs/AGENT_SAMPLE_EVOLUTION_SOP.md`):
- Runs actual bar-level `scan_swing_river_squat_for_side` and `scan_swing_c0_for_side` (including full
  `BoxPinchGuard` `FSM_09` rope-box veto + `FSM_05` outer-carrier queue-pinch veto + `FSM_01` spine lock)
  on `<= 2024-12-31` real main-contract `CONSTITUTIONAL_ALL_15` (`60m/120m`, zero `au/ag`, `next_open`)
  and `MT4` (`XAUUSD / OILUSD`, `60m/240m`, `next_open`).
- `OOT_2025` and `Vault_2026` cartridge consumption = 0.
- Enforces independent-event deduplication (same symbol + same direction within 12h / active holding
  non-overlap `C-01`) and reports ALL 7 constitutional backtest items.
- Every number in `preset_c_whitebox_report.md` is generated directly from `preset_c_whitebox_result.json`.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from quant_lib.regimes.distilled_c0_microvalley_fsm import (
    SC0_F1_CROSSMARKET_COMPRESSEDFAN,
    SRS_F1_CROSSMARKET_RIVERSQUAT,
    SRS_F2_STRICT_YOUTH_MACRO_SQUAT,
    precompute_distilled_presets_v1_context,
    scan_swing_c0_for_side,
    scan_swing_river_squat_for_side,
)
from quant_lib.self_learner.archive_audit import (
    _load_contract_bar_arrays,
    _parse_date_wall_end_excl,
    _parse_date_wall_start,
    _prepend_ratio_anchored_index_warmup,
    load_cont_quote_segments,
    resolve_contract_dir,
)
from quant_lib.self_learner.data_guard import (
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
from quant_lib.self_learner.exit_learner import compute_winsorized_top_pct_net_r
from quant_lib.self_learner.phase3_atlas.atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    _tf_to_minutes,
)
from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    CachedPoolView,
    load_pre2025_fast_cache,
)


def _scan_fsm_flags_on_cached_swing_domestic(
    pool: CachedPoolView,
    archive_root: Path,
    *,
    timeframes: Sequence[str] = ("60m", "120m"),
    history_end_date: str = "2024-12-31",
) -> dict[str, np.ndarray]:
    """Evaluate exact bar-level `Preset A`, `Preset C (F1)`, and `Preset C (F2)` booleans on all
    `<= 2024-12-31` cached domestic real-contract events in `timeframes`."""
    cutoff_ts = _parse_date_wall_end_excl(history_end_date)
    if cutoff_ts > DESIGN_2025_START_TS:
        raise RuntimeError("cutoff_ts exceeds DESIGN_2025_START_TS")

    n = pool.z_18.shape[0]
    tf_m = pool.tf_mask(timeframes)
    sc0_f1 = np.zeros(n, dtype=bool)
    srs_f1 = np.zeros(n, dtype=bool)
    srs_f2 = np.zeros(n, dtype=bool)
    matched = np.zeros(n, dtype=bool)

    by_ct_tf: dict[tuple[str, str], list[int]] = {}
    for r_i in np.flatnonzero(tf_m & pool.c01_trail3p).tolist():
        cn = pool.contracts[int(pool.contract_idx[r_i])]
        tf = pool.timeframes[int(pool.tf_idx[r_i])]
        by_ct_tf.setdefault((cn, tf), []).append(r_i)

    specs = load_cost_specs()
    data_cutoff = f"{history_end_date} 23:59:59"

    for sym in CONSTITUTIONAL_ALL_15:
        spec = get_or_build_cost_spec(sym, cost_specs=specs)
        try:
            segs = load_cont_quote_segments(archive_root, sym, start_date="2016-01-01", end_date=history_end_date)
        except FileNotFoundError:
            continue
        c_sym_root = archive_root / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
        if not c_sym_root.is_dir():
            continue
        needed_ct = {c for c, _, _ in segs if any((c, tf) in by_ct_tf for tf in timeframes)}
        if not needed_ct:
            continue

        idx_by_tf: dict[str, OHLCVSeries] = {}
        for tf in timeframes:
            try:
                idx_by_tf[tf] = load_tq_archive_series(
                    archive_root,
                    sym,
                    tf,
                    source="auto",
                    allow_2026=False,
                    data_cutoff=data_cutoff,
                    cost_specs=specs,
                    train_start_year=2015,
                    eval_end_year=2024,
                    allow_pre2025_train=True,
                    warmup_bars=700,
                )
            except (FileNotFoundError, DataBoundaryViolation):
                continue

        for contract_code, d0, d1 in segs:
            if contract_code not in needed_ct:
                continue
            if not any((contract_code, tf) in by_ct_tf for tf in timeframes):
                continue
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

            for tf in timeframes:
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
                    symbol=contract_code,
                    timeframe=tf,
                    open_ts=o_ts,
                    open_p=o,
                    high_p=h,
                    low_p=l,
                    close_p=c,
                    cost_spec=spec,
                    close_ts=c_ts,
                    is_24x7=False,
                    has_price_limits=True,
                )
                try:
                    ser_c = slice_ohlc_series_to_close_cutoff(ser_c, cutoff_ts)
                except DataBoundaryViolation:
                    continue
                ew_seg = (ser_c.open_ts >= seg_start_ts) & (ser_c.close_ts <= seg_end_ts)
                if not bool(np.any(ew_seg)):
                    continue
                ser_c = OHLCVSeries(
                    symbol=ser_c.symbol,
                    code=sym,
                    timeframe=ser_c.timeframe,
                    tf_seconds=ser_c.tf_seconds,
                    open_ts=ser_c.open_ts,
                    close_ts=ser_c.close_ts,
                    open=ser_c.open,
                    high=ser_c.high,
                    low=ser_c.low,
                    close=ser_c.close,
                    is_limit_lock=ser_c.is_limit_lock,
                    cost_spec=ser_c.cost_spec,
                    limit_lock_dir=ser_c.limit_lock_dir,
                    eval_window_mask=ew_seg,
                )
                ser_c, _ = _prepend_ratio_anchored_index_warmup(
                    ser_c, idx_by_tf.get(tf), target_pre_bars=600
                )
                ctx = precompute_distilled_presets_v1_context(ser_c.open, ser_c.high, ser_c.low, ser_c.close)

                for r_i in rows:
                    if matched[r_i]:
                        continue
                    t_open = int(pool.open_ts[r_i])
                    pos = int(np.searchsorted(ser_c.open_ts, t_open, side="left"))
                    if pos < ser_c.open_ts.size and int(ser_c.open_ts[pos]) == t_open:
                        if seg_start_ts <= t_open and int(ser_c.close_ts[pos]) <= seg_end_ts:
                            sgn_i = int(pool.sgn[r_i])
                            fms_i = tuple(pool.ladders[int(pool.ladder_idx[r_i])])
                            d_a = scan_swing_c0_for_side(ctx, sgn_i, fms=fms_i, formulation=SC0_F1_CROSSMARKET_COMPRESSEDFAN)
                            d_c1 = scan_swing_river_squat_for_side(ctx, sgn_i, fms=fms_i, formulation=SRS_F1_CROSSMARKET_RIVERSQUAT)
                            d_c2 = scan_swing_river_squat_for_side(ctx, sgn_i, fms=fms_i, formulation=SRS_F2_STRICT_YOUTH_MACRO_SQUAT)
                            sc0_f1[r_i] = bool(d_a["is_active"][pos])
                            srs_f1[r_i] = bool(d_c1["is_active"][pos])
                            srs_f2[r_i] = bool(d_c2["is_active"][pos])
                            matched[r_i] = True

    return {"matched": matched, "sc0_f1": sc0_f1, "srs_f1": srs_f1, "srs_f2": srs_f2}


def _scan_fsm_flags_on_cached_mt4(
    pool: CachedPoolView,
    mt4_sqlite: Path,
    *,
    timeframes: Sequence[str] = ("60m", "240m"),
    history_end_date: str = "2024-12-31",
) -> dict[str, np.ndarray]:
    end_d = pd.Timestamp(str(history_end_date)[:10]).date() + pd.Timedelta(days=1)
    end_utc = int(pd.Timestamp(end_d, tz="UTC").timestamp())
    if end_utc > MT4_2025_START_UTC:
        raise RuntimeError("MT4 end_utc exceeds MT4_2025_START_UTC")

    n = pool.z_18.shape[0]
    tf_m = pool.tf_mask(timeframes)
    sc0_f1 = np.zeros(n, dtype=bool)
    srs_f1 = np.zeros(n, dtype=bool)
    srs_f2 = np.zeros(n, dtype=bool)
    matched = np.zeros(n, dtype=bool)

    for s_idx, sym in enumerate(pool.symbols):
        for tf in timeframes:
            t_idx = pool.timeframes.index(tf)
            rows = np.flatnonzero(tf_m & (pool.sym_idx == s_idx) & (pool.tf_idx == t_idx)).tolist()
            if not rows:
                continue
            try:
                ser = load_mt4_sqlite_series(
                    mt4_sqlite,
                    sym,
                    tf,
                    eval_start_ts=MT4_2021_START_UTC,
                    eval_end_ts=end_utc,
                    warmup_bars=600,
                )
            except DataBoundaryViolation:
                continue
            ctx = precompute_distilled_presets_v1_context(ser.open, ser.high, ser.low, ser.close)
            for r_i in rows:
                t_open = int(pool.open_ts[r_i])
                pos = int(np.searchsorted(ser.open_ts, t_open, side="left"))
                if pos < ser.open_ts.size and int(ser.open_ts[pos]) == t_open:
                    sgn_i = int(pool.sgn[r_i])
                    fms_i = tuple(pool.ladders[int(pool.ladder_idx[r_i])])
                    d_a = scan_swing_c0_for_side(ctx, sgn_i, fms=fms_i, formulation=SC0_F1_CROSSMARKET_COMPRESSEDFAN)
                    d_c1 = scan_swing_river_squat_for_side(ctx, sgn_i, fms=fms_i, formulation=SRS_F1_CROSSMARKET_RIVERSQUAT)
                    d_c2 = scan_swing_river_squat_for_side(ctx, sgn_i, fms=fms_i, formulation=SRS_F2_STRICT_YOUTH_MACRO_SQUAT)
                    sc0_f1[r_i] = bool(d_a["is_active"][pos])
                    srs_f1[r_i] = bool(d_c1["is_active"][pos])
                    srs_f2[r_i] = bool(d_c2["is_active"][pos])
                    matched[r_i] = True

    return {"matched": matched, "sc0_f1": sc0_f1, "srs_f1": srs_f1, "srs_f2": srs_f2}


def _dedup_independent_events(
    pool: CachedPoolView,
    cand_mask: np.ndarray,
    *,
    dedup_window_sec: int = 12 * 3600,
) -> np.ndarray:
    """Strict causal independent-event deduplication on top of `C-01` non-overlap:
    On top of `pool.c01_trail3p`, ensures no two triggers on the same underlying symbol + direction
    occur within `dedup_window_sec` (12h) across `(10,20,35)` / `(20,35,50)` or `60m / 120m`."""
    idx_cand = np.flatnonzero(cand_mask & pool.c01_trail3p)
    if idx_cand.size == 0:
        return np.zeros(pool.z_18.shape[0], dtype=bool)
    order = idx_cand[np.argsort(pool.entry_ts[idx_cand], kind="mergesort")]
    last_entry_by_sym_sgn: dict[tuple[int, int], int] = {}
    keep = np.zeros(pool.z_18.shape[0], dtype=bool)
    for idx in order.tolist():
        key = (int(pool.sym_idx[idx]), int(pool.sgn[idx]))
        ets = int(pool.entry_ts[idx])
        prev = last_entry_by_sym_sgn.get(key)
        if prev is not None and (ets - prev) < dedup_window_sec:
            continue
        keep[idx] = True
        last_entry_by_sym_sgn[key] = ets
    return keep


def _compute_7_mandatory_metrics(
    pool: CachedPoolView,
    sel_mask: np.ndarray,
    baseline_mask: np.ndarray,
    *,
    use_mt4_split_exit: bool = False,
    n_all_symbols: int = 15,
) -> dict[str, Any]:
    """Compute all 7 constitutional mandatory backtest items (`AGENTS.md`)."""
    idx = np.flatnonzero(sel_mask)
    if idx.size == 0:
        return {"n_trades": 0}
    order = idx[np.argsort(pool.entry_ts[idx], kind="mergesort")]

    if use_mt4_split_exit:
        r_1t = 0.5 * pool.fixed2r_net_1t[order].astype(np.float64) + 0.5 * pool.trail3p_net_1t[order].astype(np.float64)
        r_2t = 0.5 * pool.fixed2r_net_2t[order].astype(np.float64) + 0.5 * pool.trail3p_net_2t[order].astype(np.float64)
        base_r1 = 0.5 * pool.fixed2r_net_1t[baseline_mask].astype(np.float64) + 0.5 * pool.trail3p_net_1t[baseline_mask].astype(np.float64)
        base_r2 = 0.5 * pool.fixed2r_net_2t[baseline_mask].astype(np.float64) + 0.5 * pool.trail3p_net_2t[baseline_mask].astype(np.float64)
    else:
        r_1t = pool.trail3p_net_1t[order].astype(np.float64)
        r_2t = pool.trail3p_net_2t[order].astype(np.float64)
        base_r1 = pool.trail3p_net_1t[baseline_mask].astype(np.float64)
        base_r2 = pool.trail3p_net_2t[baseline_mask].astype(np.float64)

    ets = pool.entry_ts[order]
    n = int(order.size)

    # 1. Net R & trade count (1t primary + 2t stress)
    net_1t = float(np.sum(r_1t))
    net_2t = float(np.sum(r_2t))
    mean_1t = float(np.mean(r_1t))
    mean_2t = float(np.mean(r_2t))

    # 2. MaxDD_R, MAR_R, and Longest Drawdown Duration (days & trades)
    def _dd_stats(r_seq: np.ndarray, ts_seq: np.ndarray) -> dict[str, float]:
        eq = np.concatenate([[0.0], np.cumsum(r_seq)])
        peaks = np.maximum.accumulate(eq)
        dds = peaks - eq
        max_dd = float(np.max(dds))
        span_years = max(1.0, float(ts_seq[-1] - ts_seq[0]) / (365.25 * 86400.0)) if ts_seq.size > 1 else 1.0
        ann_r = float(np.sum(r_seq)) / span_years
        mar_r = ann_r / max(max_dd, 1e-6) if max_dd > 0 else ann_r

        longest_days = 0.0
        longest_trades = 0
        peak_val = 0.0
        peak_ts = int(ts_seq[0])
        peak_i = 0
        for i_k in range(1, eq.size):
            cur_ts = int(ts_seq[i_k - 1])
            if eq[i_k] >= peak_val - 1e-12:
                peak_val = float(eq[i_k])
                peak_ts = cur_ts
                peak_i = i_k
            else:
                d_days = float(cur_ts - peak_ts) / 86400.0
                d_tr = i_k - peak_i
                if d_days > longest_days:
                    longest_days = d_days
                if d_tr > longest_trades:
                    longest_trades = d_tr
        return {
            "max_dd_r": round(max_dd, 2),
            "annualized_net_r": round(ann_r, 2),
            "mar_r": round(mar_r, 3),
            "longest_dd_days": round(longest_days, 1),
            "longest_dd_trades": int(longest_trades),
        }

    dd_1t = _dd_stats(r_1t, ets)
    dd_2t = _dd_stats(r_2t, ets)

    # 3. Net R after removing Top 5% largest winners + Winsorized 95% Net R
    k_top5 = max(1, int(round(0.05 * n)))
    r1_sorted = np.sort(r_1t)
    r2_sorted = np.sort(r_2t)
    ex_top5_1t = float(np.sum(r1_sorted[:-k_top5])) if n > k_top5 else 0.0
    ex_top5_2t = float(np.sum(r2_sorted[:-k_top5])) if n > k_top5 else 0.0
    win95_1t = float(compute_winsorized_top_pct_net_r(r_1t, top_pct=0.05, cap_r=1.90))
    win95_2t = float(compute_winsorized_top_pct_net_r(r_2t, top_pct=0.05, cap_r=1.90))

    # 4. True Stop-Loss Rate & Average Stop Overshoot (trades ending <= -0.85R on full-stop trail3p)
    raw_trail_1t = pool.trail3p_net_1t[order].astype(np.float64)
    raw_trail_2t = pool.trail3p_net_2t[order].astype(np.float64)
    true_sl_mask = raw_trail_1t <= -0.85
    true_sl_rate = float(np.mean(true_sl_mask))
    avg_sl_r_1t = float(np.mean(raw_trail_1t[true_sl_mask])) if np.any(true_sl_mask) else -1.0
    avg_sl_r_2t = float(np.mean(raw_trail_2t[true_sl_mask])) if np.any(true_sl_mask) else -1.0
    avg_overshoot_1t = round(abs(min(0.0, avg_sl_r_1t + 1.0)), 4)
    avg_overshoot_2t = round(abs(min(0.0, avg_sl_r_2t + 1.0)), 4)

    # 5. Symbol x Timeframe breakdown + ex-Top2 symbols + All-15 symbol median
    by_sym_1t: dict[str, float] = {s: 0.0 for s in pool.symbols}
    by_sym_2t: dict[str, float] = {s: 0.0 for s in pool.symbols}
    by_sym_n: dict[str, int] = {s: 0 for s in pool.symbols}
    by_tf: dict[str, dict[str, Any]] = {}

    for k_i, orig_i in enumerate(order.tolist()):
        sym_s = pool.symbols[int(pool.sym_idx[orig_i])]
        tf_s = pool.timeframes[int(pool.tf_idx[orig_i])]
        by_sym_1t[sym_s] += float(r_1t[k_i])
        by_sym_2t[sym_s] += float(r_2t[k_i])
        by_sym_n[sym_s] += 1
        node = by_tf.setdefault(tf_s, {"n": 0, "net_1t_r": 0.0, "net_2t_r": 0.0})
        node["n"] += 1
        node["net_1t_r"] += float(r_1t[k_i])
        node["net_2t_r"] += float(r_2t[k_i])

    for tf_s, node in by_tf.items():
        node["mean_1t_r"] = round(node["net_1t_r"] / max(1, node["n"]), 4)
        node["mean_2t_r"] = round(node["net_2t_r"] / max(1, node["n"]), 4)
        node["net_1t_r"] = round(node["net_1t_r"], 2)
        node["net_2t_r"] = round(node["net_2t_r"], 2)

    s1_vals = sorted(by_sym_1t.values(), reverse=True)
    s2_vals = sorted(by_sym_2t.values(), reverse=True)
    ex_top2_sym_1t = float(sum(s1_vals[2:])) if len(s1_vals) > 2 else 0.0
    ex_top2_sym_2t = float(sum(s2_vals[2:])) if len(s2_vals) > 2 else 0.0
    med_sym_1t = float(np.median(list(by_sym_1t.values())))
    med_sym_2t = float(np.median(list(by_sym_2t.values())))
    n_pos_sym_1t = sum(1 for s, v in by_sym_1t.items() if by_sym_n[s] > 0 and v > 0.0)
    n_pos_sym_2t = sum(1 for s, v in by_sym_2t.items() if by_sym_n[s] > 0 and v > 0.0)
    n_active_sym = sum(1 for s, cnt in by_sym_n.items() if cnt > 0)

    # 6. Year-by-year breakdown
    by_year: dict[str, dict[str, Any]] = {}
    for k_i in range(n):
        yr = str(dt.datetime.fromtimestamp(int(ets[k_i]), dt.timezone.utc).year)
        yn = by_year.setdefault(yr, {"n": 0, "net_1t_r": 0.0, "net_2t_r": 0.0})
        yn["n"] += 1
        yn["net_1t_r"] += float(r_1t[k_i])
        yn["net_2t_r"] += float(r_2t[k_i])
    for yr, yn in by_year.items():
        yn["mean_1t_r"] = round(yn["net_1t_r"] / max(1, yn["n"]), 4)
        yn["mean_2t_r"] = round(yn["net_2t_r"] / max(1, yn["n"]), 4)
        yn["net_1t_r"] = round(yn["net_1t_r"], 2)
        yn["net_2t_r"] = round(yn["net_2t_r"], 2)

    # 7. Lift vs simple unfiltered trend-inflection baseline in same timeframe pool
    base_mean_1t = float(np.mean(base_r1)) if base_r1.size > 0 else 0.0
    base_mean_2t = float(np.mean(base_r2)) if base_r2.size > 0 else 0.0

    return {
        "n_trades": n,
        "net_1t_r": round(net_1t, 2),
        "net_2t_r": round(net_2t, 2),
        "mean_1t_r": round(mean_1t, 4),
        "mean_2t_r": round(mean_2t, 4),
        "drawdown_1t": dd_1t,
        "drawdown_2t": dd_2t,
        "ex_top5pct_trades_net_1t_r": round(ex_top5_1t, 2),
        "ex_top5pct_trades_net_2t_r": round(ex_top5_2t, 2),
        "winsorized_95_net_1t_r": round(win95_1t, 2),
        "winsorized_95_net_2t_r": round(win95_2t, 2),
        "true_stop_loss_rate": round(true_sl_rate, 4),
        "avg_stop_loss_r_1t": round(avg_sl_r_1t, 4),
        "avg_stop_loss_r_2t": round(avg_sl_r_2t, 4),
        "avg_stop_overshoot_1t_r": avg_overshoot_1t,
        "avg_stop_overshoot_2t_r": avg_overshoot_2t,
        "ex_top2_symbols_net_1t_r": round(ex_top2_sym_1t, 2),
        "ex_top2_symbols_net_2t_r": round(ex_top2_sym_2t, 2),
        "median_15symbols_net_1t_r": round(med_sym_1t, 2),
        "median_15symbols_net_2t_r": round(med_sym_2t, 2),
        "positive_symbols_1t": f"{n_pos_sym_1t}/{n_active_sym}",
        "positive_symbols_2t": f"{n_pos_sym_2t}/{n_active_sym}",
        "by_symbol": {
            s: {"n": by_sym_n[s], "net_1t_r": round(by_sym_1t[s], 2), "net_2t_r": round(by_sym_2t[s], 2)}
            for s in pool.symbols
        },
        "by_timeframe": dict(sorted(by_tf.items())),
        "by_year": dict(sorted(by_year.items())),
        "simple_baseline_mean_1t_r": round(base_mean_1t, 4),
        "simple_baseline_mean_2t_r": round(base_mean_2t, 4),
        "lift_vs_simple_baseline_1t_r_per_trade": round(mean_1t - base_mean_1t, 4),
        "lift_vs_simple_baseline_2t_r_per_trade": round(mean_2t - base_mean_2t, 4),
    }


def main() -> None:
    t0 = time.time()
    out_dir = Path(__file__).resolve().parent
    out_dir.mkdir(parents=True, exist_ok=True)

    cache = load_pre2025_fast_cache(
        REPO_ROOT / "runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz",
        scaler_path=REPO_ROOT / "runs/v60_phase3_sample_atlas/scaler_2016_2024.json",
        pure_bank_path=REPO_ROOT / "runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json",
    )
    dom = cache.dom_all15
    mt4 = cache.mt4
    assert mt4 is not None

    dom_flags = _scan_fsm_flags_on_cached_swing_domestic(
        dom, REPO_ROOT / "market-data/tq-pro-archive", timeframes=("60m", "120m"), history_end_date="2024-12-31"
    )
    mt4_flags = _scan_fsm_flags_on_cached_mt4(
        mt4,
        REPO_ROOT / "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
        timeframes=("60m", "240m"),
        history_end_date="2024-12-31",
    )

    dom_base = dom.c01_trail3p & dom.tf_mask(("60m", "120m")) & dom_flags["matched"]
    mt4_base = mt4.c01_trail3p & mt4.tf_mask(("60m", "240m")) & mt4_flags["matched"]

    # Verify exact 0-bar raw event overlap between Preset A and Preset C
    dom_raw_overlap = int(np.sum(dom_flags["sc0_f1"] & dom_flags["srs_f1"] & dom_base))
    mt4_raw_overlap = int(np.sum(mt4_flags["sc0_f1"] & mt4_flags["srs_f1"] & mt4_base))

    # Deduped independent events (`12h` same-symbol same-direction lock on top of C-01)
    dom_a = _dedup_independent_events(dom, dom_base & dom_flags["sc0_f1"])
    dom_c1 = _dedup_independent_events(dom, dom_base & dom_flags["srs_f1"])
    dom_c2 = _dedup_independent_events(dom, dom_base & dom_flags["srs_f2"])
    # Portfolio combination layer: merge independent candidate events from orthogonal seats A and C, then dedup
    dom_ac = _dedup_independent_events(dom, dom_base & (dom_flags["sc0_f1"] | dom_flags["srs_f1"]))

    mt4_a = _dedup_independent_events(mt4, mt4_base & mt4_flags["sc0_f1"])
    mt4_c1 = _dedup_independent_events(mt4, mt4_base & mt4_flags["srs_f1"])
    mt4_c2 = _dedup_independent_events(mt4, mt4_base & mt4_flags["srs_f2"])
    mt4_ac = _dedup_independent_events(mt4, mt4_base & (mt4_flags["sc0_f1"] | mt4_flags["srs_f1"]))

    res = {
        "schema": "preset_c_river_squat_whitebox_7metrics_v1",
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": round(time.time() - t0, 3),
        "hypothesis_card": {
            "hypothesis": (
                "Preset C (`SwingRiverSquatArcFSM`：大河顺向>=0.50 + 中慢轨未破>=0.10 + 快线水下浅蹲[-1.0,0.0] + "
                "低速圆弧初拐<=0.15 + 非追高K<=0.80 + BoxPinchGuard) 在 <=2024-12-31 国内十五品种 60/120m (3p宽吊灯) "
                "与外盘金油 60/240m (宽吊灯及半仓2R+半仓3p分批) 双轨均为正期望，与 Preset A (`SwingC0`) 同棒重叠为 0，且组合层提升净R与收益回撤比 MAR_R。"
            ),
            "failure_criterion": "若国内 60/120m 或外盘 60/240m 扣真实成本后为负期望，或并入 Preset A 后劣化 MAR_R，则不予收编。",
            "free_parameters": {
                "min_htf2_align": 0.50,
                "min_fan_order_score": 0.10,
                "min_fm_gap_norm": -1.00,
                "max_f_slope_norm": 0.15,
                "max_k_trigger_quality": 0.80,
            },
            "history_end_date": "2024-12-31",
            "vault_cartridge_consumption": 0,
        },
        "orthogonality_proof": {
            "domestic_raw_same_bar_overlap_A_vs_C": dom_raw_overlap,
            "mt4_raw_same_bar_overlap_A_vs_C": mt4_raw_overlap,
        },
        "domestic_all15_60m_120m_trail3p": {
            "preset_a_c0_alone": _compute_7_mandatory_metrics(dom, dom_a, dom_base),
            "preset_c_squat_f1_alone": _compute_7_mandatory_metrics(dom, dom_c1, dom_base),
            "preset_c_squat_f2_strict_alone": _compute_7_mandatory_metrics(dom, dom_c2, dom_base),
            "portfolio_a_plus_c_dedup": _compute_7_mandatory_metrics(dom, dom_ac, dom_base),
        },
        "mt4_xau_oil_60m_240m_trail3p": {
            "preset_a_c0_alone": _compute_7_mandatory_metrics(mt4, mt4_a, mt4_base, use_mt4_split_exit=False),
            "preset_c_squat_f1_alone": _compute_7_mandatory_metrics(mt4, mt4_c1, mt4_base, use_mt4_split_exit=False),
            "portfolio_a_plus_c_dedup": _compute_7_mandatory_metrics(mt4, mt4_ac, mt4_base, use_mt4_split_exit=False),
        },
        "mt4_xau_oil_60m_240m_split_50pct2r_50pct3p": {
            "preset_a_c0_alone": _compute_7_mandatory_metrics(mt4, mt4_a, mt4_base, use_mt4_split_exit=True),
            "preset_c_squat_f1_alone": _compute_7_mandatory_metrics(mt4, mt4_c1, mt4_base, use_mt4_split_exit=True),
            "portfolio_a_plus_c_dedup": _compute_7_mandatory_metrics(mt4, mt4_ac, mt4_base, use_mt4_split_exit=True),
        },
    }

    json_p = out_dir / "preset_c_whitebox_result.json"
    json_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    # Render Markdown report strictly from `res` (Iron Rule 7)
    da = res["domestic_all15_60m_120m_trail3p"]["preset_a_c0_alone"]
    dc1 = res["domestic_all15_60m_120m_trail3p"]["preset_c_squat_f1_alone"]
    dc2 = res["domestic_all15_60m_120m_trail3p"]["preset_c_squat_f2_strict_alone"]
    dac = res["domestic_all15_60m_120m_trail3p"]["portfolio_a_plus_c_dedup"]

    ma_sp = res["mt4_xau_oil_60m_240m_split_50pct2r_50pct3p"]["preset_a_c0_alone"]
    mc1_sp = res["mt4_xau_oil_60m_240m_split_50pct2r_50pct3p"]["preset_c_squat_f1_alone"]
    mac_sp = res["mt4_xau_oil_60m_240m_split_50pct2r_50pct3p"]["portfolio_a_plus_c_dedup"]
    mc1_tr = res["mt4_xau_oil_60m_240m_trail3p"]["preset_c_squat_f1_alone"]

    lines: list[str] = [
        "# 白盒预设 C（顺大河收口圆弧浅蹲潜伏席位 `SwingRiverSquatArcFSM`）2024 年前双轨七项必报与正交组合体检报告",
        "",
        f"> **生成时间**：`{res['generated_at']}`｜**耗时**：`{res['elapsed_seconds']}s`｜"
        f"**历史截点**：`<= {res['hypothesis_card']['history_end_date']}`｜"
        f"**自由参数数**：`5 <= 5`｜**与预设 A 同棒重叠数**：国内 `{dom_raw_overlap}` 笔 / 外盘 `{mt4_raw_overlap}` 笔｜"
        f"**2025/2026 弹匣消耗**：`0`",
        "",
        "## 1. 假说、失败标准与 5 个显式无量纲自由参数",
        f"- **一句话假说**：{res['hypothesis_card']['hypothesis']}",
        f"- **失败标准**：{res['hypothesis_card']['failure_criterion']}",
        f"- **显式自由参数表（`SwingRiverSquatParams`）**：`{json.dumps(res['hypothesis_card']['free_parameters'])}`（水下零界 `fm_gap_norm <= 0.0` 天然锁死零重叠）。",
        "",
        "## 2. 核心席位单跑与 `Preset A + Preset C` 正交组合对比总表（独立事件 12h + C-01 双重去重）",
        "| 评估轨道与席位配置 | 独立笔数 | 主口径1跳净R (单笔) | 压力2跳净R (单笔) | 最大回撤1跳R (`MAR_R` / 最长回撤天) | 剔除Top5%大单1跳R (95%缩尾1跳R) | 真止损率 (1跳/2跳均穿损) | 去Top2品种1跳R (15品种中位 / 正品种) | 相对简单基准1跳单笔增量 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for lbl, st in (
        ("国内60/120m · 预设A(蓄势张口)单跑", da),
        ("国内60/120m · **预设C(顺大河浅蹲F1)单跑**", dc1),
        ("国内60/120m · 预设C(严苛年轻波F2)单跑", dc2),
        ("国内60/120m · **预设A + 预设C 独立去重组合**", dac),
        ("外盘60/240m(分批止盈) · 预设A单跑", ma_sp),
        ("外盘60/240m(分批止盈) · **预设C(浅蹲F1)单跑**", mc1_sp),
        ("外盘60/240m(宽吊灯对照) · 预设C(浅蹲F1)单跑", mc1_tr),
        ("外盘60/240m(分批止盈) · **预设A + 预设C 组合**", mac_sp),
    ):
        d1 = st["drawdown_1t"]
        lines.append(
            f"| {lbl} | `{st['n_trades']}` | **`{st['net_1t_r']:+.2f}R`** (`{st['mean_1t_r']:+.4f}R`) "
            f"| `{st['net_2t_r']:+.2f}R` (`{st['mean_2t_r']:+.4f}R`) "
            f"| `{d1['max_dd_r']:.2f}R` (`{d1['mar_r']:.3f}` / `{d1['longest_dd_days']:.0f}天`) "
            f"| `{st['ex_top5pct_trades_net_1t_r']:+.2f}R` (`{st['winsorized_95_net_1t_r']:+.2f}R`) "
            f"| `{st['true_stop_loss_rate']*100:.1f}%` (`{st['avg_stop_overshoot_1t_r']:.3f}R`/`{st['avg_stop_overshoot_2t_r']:.3f}R`) "
            f"| `{st['ex_top2_symbols_net_1t_r']:+.2f}R` (`{st['median_15symbols_net_1t_r']:+.2f}R` / `{st['positive_symbols_1t']}`) "
            f"| `{st['lift_vs_simple_baseline_1t_r_per_trade']:+.4f}R` |"
        )

    lines.extend(
        [
            "",
            "## 3. 预设 C（`SRS_F1`）国内十五标准品种 × 周期拆分（`<= 2024-12-31`）",
            "### 3.1 按周期拆分",
            "| 周期 | 独立笔数 | 1跳总净R (单笔均值) | 2跳总净R (单笔均值) |",
            "| :---: | :---: | :---: | :---: |",
        ]
    )
    for tf_s, nd in dc1["by_timeframe"].items():
        lines.append(
            f"| `{tf_s}` | `{nd['n']}` | `{nd['net_1t_r']:+.2f}R` (`{nd['mean_1t_r']:+.4f}R`) | `{nd['net_2t_r']:+.2f}R` (`{nd['mean_2t_r']:+.4f}R`) |"
        )

    lines.extend(
        [
            "",
            "### 3.2 按十五标准品种拆分（不含沪金沪银）",
            "| 品种 | 独立笔数 | 1跳净R | 2跳净R |",
            "| :--- | :---: | :---: | :---: |",
        ]
    )
    for sym_s, nd in dc1["by_symbol"].items():
        lines.append(f"| `{sym_s}` | `{nd['n']}` | `{nd['net_1t_r']:+.2f}R` | `{nd['net_2t_r']:+.2f}R` |")

    lines.extend(
        [
            "",
            "## 4. 预设 C（`SRS_F1`）逐年收益分布（国内 `2016–2024` 与外盘 `2021–2024`）",
            "| 年份 | 国内60/120m笔数 | 国内1跳净R | 国内2跳净R | 外盘60/240m笔数 | 外盘分批1跳净R | 外盘分批2跳净R |",
            "| :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    all_yrs = sorted(set(dc1["by_year"].keys()) | set(mc1_sp["by_year"].keys()))
    for yr in all_yrs:
        yd = dc1["by_year"].get(yr, {"n": 0, "net_1t_r": 0.0, "net_2t_r": 0.0})
        ym = mc1_sp["by_year"].get(yr, {"n": 0, "net_1t_r": 0.0, "net_2t_r": 0.0})
        lines.append(
            f"| `{yr}` | `{yd['n']}` | `{yd['net_1t_r']:+.2f}R` | `{yd['net_2t_r']:+.2f}R` "
            f"| `{ym['n']}` | `{ym['net_1t_r']:+.2f}R` | `{ym['net_2t_r']:+.2f}R` |"
        )

    md_p = out_dir / "preset_c_whitebox_report.md"
    md_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[PRESET-C AUDIT DONE] elapsed={res['elapsed_seconds']}s -> {md_p}", flush=True)


if __name__ == "__main__":
    main()
