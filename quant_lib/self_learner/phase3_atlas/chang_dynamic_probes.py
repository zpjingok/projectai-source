"""Two Continuous Pure-OHLC Multi-MA Dynamic Coupling Candidate Features (`v6.0.3+` SOP Step 4).

Designed to address the `厂形` (Chang-shape roll-off catch-up vs smooth S-curve relay) geometric
blind spot identified in `2026-12-08_chang_shape_wide_anatomy`:

1. `ma_scurve_vs_rolloff_score` (本线与邻线圆弧推进 vs 厂形空转扣抵度):
   Combines adjacent medium-MA (`MA_m`) half-period chord convexity (`kappa_m`) with active recent
   price progress minus passive fast-MA roll-off (`delta_drive`).
   - Positive when `MA_m` is smoothly curving/accelerating into an S-curve while price actively advances.
   - Strongly negative when an old cliff jump is merely rolling through the SMA window while price sits flat (`厂形`).

2. `sub_mid_ma_phase_coupling` (小线—本线—邻线动态相位与悬空消化度):
   Introduces the canonical half-period sub-MA (`M_sub`: `MA3/5/10/20` for `f=5/10/20/35`, previously
   unused in 18D) coupled with `M_f` and `M_m` convergence weight `w_compact = exp(-|M_f - M_m| / (1.5 * ATR14))`.
   - High positive when `(M_f, M_m)` have digested cliff overhang (`w_compact` high) AND `M_sub` leads
     `M_f` forward in phase with `M_m`.
   - Strongly negative when `(M_f, M_m)` have an undigested wide cliff gap while `M_sub` has already
     flattened or curled back against `M_f` (classic `厂形` exhaustion / V-reversal precursor).

Constitutional Invariants (verified by `test_chang_dynamic_probes.py`):
- 100% Pure OHLC (`volume_oi_hook` forbidden; zero time-of-day / calendar dependencies).
- Strict causality: reads ONLY indices `<= t_star` (`causal_max_abs_diff == 0.0`).
- Exact affine reflection symmetry (`P' = K - P, sgn' = -sgn`): `< 1e-12`.
- Exact positive scale invariance (`P' = alpha * P, alpha > 0`): `< 1e-12`.
"""
from __future__ import annotations

import math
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
from . import LeakageGuardError
from .atlas_history_audit import CONSTITUTIONAL_ALL_15, _tf_to_minutes
from .sample_atlas import assert_no_post_2024_timestamps
from .seed_fast_query import CachedPoolView
from .wide_context_features import SeriesFeatureCache, _clip_f, compute_wide_context_18d

CHANG_DYNAMIC_2_NAMES: tuple[str, str] = (
    "ma_scurve_vs_rolloff_score",
    "sub_mid_ma_phase_coupling",
)

CHANG_DYNAMIC_2_CN_LABELS: dict[str, str] = {
    "ma_scurve_vs_rolloff_score": "邻线圆弧加速vs厂形空转扣抵度",
    "sub_mid_ma_phase_coupling": "小线本线邻线动态相位与消化度",
}

_CANONICAL_SUB_MA: dict[int, int] = {
    5: 3,
    10: 5,
    20: 10,
    35: 20,
}


def resolve_sub_ma_period(fast_period: int) -> int:
    fp = int(fast_period)
    if fp in _CANONICAL_SUB_MA:
        return _CANONICAL_SUB_MA[fp]
    return max(3, fp // 2)


def compute_chang_dynamic_2d(
    cache: SeriesFeatureCache,
    t_star: int,
    sgn: int,
    fms: tuple[int, int, int] = (10, 20, 35),
    *,
    volume_oi_hook: bool = False,
) -> np.ndarray:
    """Compute `[ma_scurve_vs_rolloff_score, sub_mid_ma_phase_coupling]` strictly at `<= t_star`."""
    if volume_oi_hook:
        raise ValueError("volume_oi_hook=True is forbidden in pure-OHLC core.")
    s_i = int(sgn)
    if s_i not in (-1, 1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    t = int(t_star)
    if t < 0 or t >= cache.n:
        raise IndexError(f"t_star={t} out of bounds for series length {cache.n}")

    f_p, m_p = int(fms[0]), int(fms[1])
    sub_p = resolve_sub_ma_period(f_p)
    d = float(s_i)

    a_t = float(cache.atr14[t])
    if not np.isfinite(a_t) or a_t <= 0.0:
        a_t = max(float(np.nanmedian(cache.atr14[: t + 1])), 1e-12)

    msub_raw = cache.get_sma(sub_p)
    mf_raw = cache.get_sma(f_p)
    mm_raw = cache.get_sma(m_p)

    # ---------------- Candidate 1: ma_scurve_vs_rolloff_score ----------------
    # Half-fast stride `h_f` (>= 3 bars) to measure macro chord convexity of MA_m and
    # active price progress minus passive MA_f roll-off.
    h_f = max(3, f_p // 2)
    t_h1 = max(0, t - h_f)
    t_h2 = max(0, t - 2 * h_f)
    eff_h1 = max(1, t - t_h1)
    eff_h2 = max(1, t_h1 - t_h2)

    mm_t = d * float(mm_raw[t])
    mm_h1 = d * float(mm_raw[t_h1])
    mm_h2 = d * float(mm_raw[t_h2])
    v_m_recent = (mm_t - mm_h1) / (float(eff_h1) * a_t)
    v_m_older = (mm_h1 - mm_h2) / (float(eff_h2) * a_t)
    kappa_m = v_m_recent - v_m_older

    c_s_t = d * float(cache.c_rel[t])
    c_s_h1 = d * float(cache.c_rel[t_h1])
    mf_t = d * float(mf_raw[t])
    mf_h1 = d * float(mf_raw[t_h1])
    delta_drive = ((c_s_t - c_s_h1) - (mf_t - mf_h1)) / (math.sqrt(float(eff_h1)) * a_t)

    f_cand1 = _clip_f(2.0 * kappa_m + 0.5 * delta_drive, -6.0, 6.0)

    # ---------------- Candidate 2: sub_mid_ma_phase_coupling ----------------
    # Coupled dynamical phase of (M_sub, M_f, M_m) weighted by digested-overhang compactness.
    t_sub2 = max(0, t - 2)
    t_m3 = max(0, t - 3)
    eff_s2 = max(1, t - t_sub2)
    eff_m3 = max(1, t - t_m3)

    msub_t = d * float(msub_raw[t])
    msub_prev = d * float(msub_raw[t_sub2])
    mm_prev3 = d * float(mm_raw[t_m3])

    sub_gap = (msub_t - mf_t) / a_t
    sub_vel = (msub_t - msub_prev) / (float(eff_s2) * a_t)
    s_sub_lead = sub_gap + 2.0 * sub_vel

    fm_abs_gap = abs(mf_t - mm_t) / a_t
    w_compact = math.exp(-fm_abs_gap / 1.5)
    s_m_dir = math.tanh(3.0 * (mm_t - mm_prev3) / (float(eff_m3) * a_t))

    sub_reversal_drag = max(0.0, -s_sub_lead)
    raw_c2 = w_compact * (s_sub_lead + s_m_dir) - (1.0 - w_compact) * sub_reversal_drag
    f_cand2 = _clip_f(raw_c2, -6.0, 6.0)

    return np.array([f_cand1, f_cand2], dtype=np.float64)


def verify_chang_probes_f1_invariance() -> dict[str, dict[str, Any]]:
    """Adversarial Gate F1 check across all 4 canonical ladders:
    - Zero-bit future mutation (`causal_max_abs_diff == 0.0`)
    - Exact affine mirror symmetry (`P' = K - P, sgn' = -sgn`, `< 1e-10`)
    - Exact positive scale invariance (`P' = alpha * P`, `< 1e-10`)
    """
    rng = np.random.default_rng(20261208)
    n = 600
    step_sec = 900
    open_ts = 1_650_000_000 + np.arange(n, dtype=np.int64) * step_sec
    close_ts = open_ts + step_sec

    rets = rng.normal(-0.0003, 0.009, size=n)
    c = 4800.0 * np.exp(np.cumsum(rets))
    o = np.concatenate([[c[0]], c[:-1]]) * (1.0 + rng.normal(0.0, 0.0015, size=n))
    h = np.maximum(o, c) * (1.0 + np.abs(rng.normal(0.0, 0.003, size=n)))
    l = np.minimum(o, c) * (1.0 - np.abs(rng.normal(0.0, 0.003, size=n)))

    ladders = ((5, 10, 20), (10, 20, 35), (20, 35, 50), (35, 50, 60))
    t_points = (260, 380, 515)

    max_causal = np.zeros(2, dtype=np.float64)
    max_mirror = np.zeros(2, dtype=np.float64)
    max_scale = np.zeros(2, dtype=np.float64)

    c_base = SeriesFeatureCache.from_arrays(
        open_ts=open_ts, close_ts=close_ts, open_p=o, high_p=h, low_p=l, close_p=c
    )
    K = 90000.0
    c_mir = SeriesFeatureCache.from_arrays(
        open_ts=open_ts, close_ts=close_ts, open_p=K - o, high_p=K - l, low_p=K - h, close_p=K - c
    )

    for t_star in t_points:
        o_f, h_f, l_f, c_f = o.copy(), h.copy(), l.copy(), c.copy()
        o_f[t_star + 1 :] *= 19.0
        h_f[t_star + 1 :] *= 19.0
        l_f[t_star + 1 :] *= 19.0
        c_f[t_star + 1 :] *= 19.0
        c_fut = SeriesFeatureCache.from_arrays(
            open_ts=open_ts, close_ts=close_ts, open_p=o_f, high_p=h_f, low_p=l_f, close_p=c_f
        )
        for sgn in (1, -1):
            for fms in ladders:
                v0 = compute_chang_dynamic_2d(c_base, t_star, sgn, fms)
                vf = compute_chang_dynamic_2d(c_fut, t_star, sgn, fms)
                vm = compute_chang_dynamic_2d(c_mir, t_star, -sgn, fms)
                max_causal = np.maximum(max_causal, np.abs(vf - v0))
                max_mirror = np.maximum(max_mirror, np.abs(vm - v0))
                for alpha in (17.3, 0.0025):
                    c_sc = SeriesFeatureCache.from_arrays(
                        open_ts=open_ts,
                        close_ts=close_ts,
                        open_p=alpha * o,
                        high_p=alpha * h,
                        low_p=alpha * l,
                        close_p=alpha * c,
                    )
                    vs = compute_chang_dynamic_2d(c_sc, t_star, sgn, fms)
                    max_scale = np.maximum(max_scale, np.abs(vs - v0))

    out: dict[str, dict[str, Any]] = {}
    for idx, fname in enumerate(CHANG_DYNAMIC_2_NAMES):
        passed = bool(max_causal[idx] == 0.0 and max_mirror[idx] < 1e-10 and max_scale[idx] < 1e-10)
        out[fname] = {
            "pure_ohlc": True,
            "causal_max_abs_diff": float(max_causal[idx]),
            "mirror_max_abs_diff": float(max_mirror[idx]),
            "scale_max_abs_diff": float(max_scale[idx]),
            "pass": passed,
        }
    return out


def compute_probes_for_cached_domestic_pool(
    pool: CachedPoolView,
    archive_root: Path | str,
    *,
    target_mask: np.ndarray | None = None,
    start_date: str = "2016-01-01",
    history_end_date: str = "2024-12-31",
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Compute `[F1, F2]` on exact `<= 2024-12-31` cached domestic real-contract events
    without re-running sub-bar exit simulations, verifying 18D feature bit-alignment.
    """
    if str(history_end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"history_end_date={history_end_date} > 2024-12-31")
    assert_no_post_2024_timestamps(pool.close_ts, context="chang_probes_dom")
    cutoff_ts = _parse_date_wall_end_excl(history_end_date)
    if cutoff_ts > DESIGN_2025_START_TS:
        raise LeakageGuardError("cutoff_ts exceeds DESIGN_2025_START_TS")

    n = pool.z_18.shape[0]
    mask = np.ones(n, dtype=bool) if target_mask is None else np.asarray(target_mask, dtype=bool)
    probes_out = np.full((n, 2), np.nan, dtype=np.float64)
    matched = np.zeros(n, dtype=bool)

    # Group target event row indices by `(contract_name, timeframe)`
    by_ct_tf: dict[tuple[str, str], list[int]] = {}
    for row_i in np.flatnonzero(mask).tolist():
        cname = pool.contracts[int(pool.contract_idx[row_i])]
        tf = pool.timeframes[int(pool.tf_idx[row_i])]
        by_ct_tf.setdefault((cname, tf), []).append(row_i)

    root = Path(archive_root)
    specs = load_cost_specs()
    data_cutoff = f"{history_end_date} 23:59:59"
    timeframes = tuple(pool.timeframes)

    max_18d_align_err = 0.0
    n_checked_18d = 0

    start_year = max(2015, int(str(start_date)[:4]) - 1)
    for sym in CONSTITUTIONAL_ALL_15:
        spec = get_or_build_cost_spec(sym, cost_specs=specs)
        try:
            segs = load_cont_quote_segments(root, sym, start_date=start_date, end_date=history_end_date)
        except FileNotFoundError:
            continue
        c_sym_root = root / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
        if not c_sym_root.is_dir():
            continue

        # Check if any segment for this symbol is needed
        needed_contracts = {c for c, _, _ in segs if any((c, tf) in by_ct_tf for tf in timeframes)}
        if not needed_contracts:
            continue

        idx_by_tf: dict[str, OHLCVSeries] = {}
        for tf in timeframes:
            try:
                idx_by_tf[tf] = load_tq_archive_series(
                    root,
                    sym,
                    tf,
                    source="auto",
                    allow_2026=False,
                    data_cutoff=data_cutoff,
                    cost_specs=specs,
                    train_start_year=start_year,
                    eval_end_year=2024,
                    allow_pre2025_train=True,
                    warmup_bars=700,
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
            need_session_agg = any(
                (contract_code, tf) in by_ct_tf and tf in SESSION_BAR_TFS for tf in timeframes
            )
            if need_session_agg:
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
                f_cache = SeriesFeatureCache.from_series(ser_c)

                for r_i in rows:
                    if matched[r_i]:
                        continue
                    target_open = int(pool.open_ts[r_i])
                    pos = int(np.searchsorted(f_cache.open_ts, target_open, side="left"))
                    if pos < f_cache.n and int(f_cache.open_ts[pos]) == target_open:
                        # Also confirm within this rollover segment's active window
                        if seg_start_ts <= target_open and int(f_cache.close_ts[pos]) <= seg_end_ts:
                            sgn_i = int(pool.sgn[r_i])
                            fms_i = tuple(pool.ladders[int(pool.ladder_idx[r_i])])
                            probes_out[r_i] = compute_chang_dynamic_2d(f_cache, pos, sgn_i, fms_i)
                            matched[r_i] = True
                            if n_checked_18d < 200:
                                f18_chk = compute_wide_context_18d(f_cache, pos, sgn_i, fms_i)
                                err = float(np.max(np.abs(f18_chk - pool.features_18[r_i].astype(np.float64))))
                                if err > max_18d_align_err:
                                    max_18d_align_err = err
                                n_checked_18d += 1

    audit = {
        "n_requested": int(np.sum(mask)),
        "n_matched": int(np.sum(matched & mask)),
        "match_rate": round(float(np.sum(matched & mask)) / max(1.0, float(np.sum(mask))), 6),
        "n_checked_18d_alignment": n_checked_18d,
        "max_18d_float32_align_diff": round(max_18d_align_err, 8),
    }
    return probes_out, matched, audit


def compute_probes_for_cached_mt4_pool(
    pool: CachedPoolView,
    mt4_sqlite: Path | str,
    *,
    target_mask: np.ndarray | None = None,
    history_end_date: str = "2024-12-31",
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Compute `[F1, F2]` on exact `<= 2024-12-31` cached MT4 events (`0` OOT_2025/Vault_2026)."""
    if str(history_end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"MT4 history_end_date={history_end_date} > 2024-12-31")
    assert_no_post_2024_timestamps(
        pool.close_ts, markets=["mt4"] * pool.z_18.shape[0], context="chang_probes_mt4"
    )
    end_d = pd.Timestamp(str(history_end_date)[:10]).date() + pd.Timedelta(days=1)
    end_utc = int(pd.Timestamp(end_d, tz="UTC").timestamp())
    if end_utc > MT4_2025_START_UTC:
        raise LeakageGuardError("MT4 end_utc exceeds MT4_2025_START_UTC")

    n = pool.z_18.shape[0]
    mask = np.ones(n, dtype=bool) if target_mask is None else np.asarray(target_mask, dtype=bool)
    probes_out = np.full((n, 2), np.nan, dtype=np.float64)
    matched = np.zeros(n, dtype=bool)

    db_path = Path(mt4_sqlite)
    max_18d_err = 0.0
    n_chk = 0

    for s_idx, sym in enumerate(pool.symbols):
        for t_idx, tf in enumerate(pool.timeframes):
            rows = np.flatnonzero(mask & (pool.sym_idx == s_idx) & (pool.tf_idx == t_idx)).tolist()
            if not rows:
                continue
            try:
                ser = load_mt4_sqlite_series(
                    db_path,
                    sym,
                    tf,
                    eval_start_ts=MT4_2021_START_UTC,
                    eval_end_ts=end_utc,
                    warmup_bars=600,
                )
            except DataBoundaryViolation:
                continue
            f_cache = SeriesFeatureCache.from_series(ser)
            for r_i in rows:
                target_open = int(pool.open_ts[r_i])
                pos = int(np.searchsorted(f_cache.open_ts, target_open, side="left"))
                if pos < f_cache.n and int(f_cache.open_ts[pos]) == target_open:
                    sgn_i = int(pool.sgn[r_i])
                    fms_i = tuple(pool.ladders[int(pool.ladder_idx[r_i])])
                    probes_out[r_i] = compute_chang_dynamic_2d(f_cache, pos, sgn_i, fms_i)
                    matched[r_i] = True
                    if n_chk < 100:
                        f18_chk = compute_wide_context_18d(f_cache, pos, sgn_i, fms_i)
                        err = float(np.max(np.abs(f18_chk - pool.features_18[r_i].astype(np.float64))))
                        if err > max_18d_err:
                            max_18d_err = err
                        n_chk += 1

    audit = {
        "n_requested": int(np.sum(mask)),
        "n_matched": int(np.sum(matched & mask)),
        "match_rate": round(float(np.sum(matched & mask)) / max(1.0, float(np.sum(mask))), 6),
        "n_checked_18d_alignment": n_chk,
        "max_18d_float32_align_diff": round(max_18d_err, 8),
    }
    return probes_out, matched, audit
