"""[DEPRECATED 2026-12-10 · ZPJ 授权 B] 本模块依赖已删除的 pre2025_fast_cache.npz（旧回踩死缓存），其历史结论一律标"待复核/不可复现"，严禁再用于新样本或老策略评估。
Wide-Angle Diagnostic Factors: MA20 Monotonic Stability + MA20-vs-MA60 Anti-Overheat Velocity.

Implements two continuous pure-OHLC, dimensionless, strictly causal wide-angle diagnostic factors
distilled from the `2026-12-09` dual CZCE.OI 60m anatomy & 6-TF pre-2025 sweep:

1. `ma20_stable_run_norm` (20均线连续稳态度):
   Consecutive bar count (ending at `t_star`, capped at 30 bars) where `MA20` moves monotonically
   in signal direction `sgn` (`sgn * (MA20[k] - MA20[k-1]) > 1e-12 * ATR14[t_star]`), normalized
   by `20.0` into `[0.0, 1.5]`.

2. `ma20_60_anti_overheat_vel` (相对60均线反过热位移速度):
   Negated 5-bar displacement velocity of `MA20` relative to macro `MA60`, normalized by
   `ATR14[t_star]`:
       `vel_20_60(t) = sgn * ((MA20[t] - MA60[t]) - (MA20[t-5] - MA60[t-5])) / ATR14[t]`
       `ma20_60_anti_overheat_vel(t) = clip(-vel_20_60(t), -4.0, 4.0)`
   Higher (positive) values indicate digested / gently converging spacing relative to `MA60`;
   strongly negative values indicate late-stage rapid acceleration away from `MA60` (overheated).

Constitutional Guarantees:
- 100% Pure OHLC (`volume_oi_hook=True` raises ValueError; zero calendar/clock dependencies).
- Strict causality (`causal_max_abs_diff == 0.0` under arbitrary future mutation).
- Exact affine mirror symmetry (`P' = K - P, sgn' = -sgn`: `< 1e-10`).
- Exact positive scale invariance (`P' = alpha * P, alpha > 0`: `< 1e-10`).
- Strict Split v2 time boundary (`<= 2024-12-31`, `0` OOT_2025 / Vault_2026 cartridge use).
"""
from __future__ import annotations

import argparse
import gc
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler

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
from .fsm_runner_stop_dissector import (
    DEFAULT_FAST_CACHE_NPZ,
    DEFAULT_FSM11_CACHE_NPZ,
    _batch_day_block_permutation_p,
    _batch_day_cluster_bootstrap_diff_p,
    _dedup_pool_indices_by_physical_wave,
    _resolve_repo_path,
    _trading_day_ids,
    _winsorized_mean_weighted,
    load_fsm11_dissector_cache,
)
from .sample_atlas import assert_no_post_2024_timestamps
from .seed_fast_query import (
    CachedPoolView,
    append_evolution_ledger,
    load_pre2025_fast_cache,
    read_evolution_ledger_stats,
)
from .wide_context_features import SeriesFeatureCache, _clip_f, compute_wide_context_18d

WIDE_MA20_FACTOR_NAMES: tuple[str, str] = (
    "ma20_stable_run_norm",
    "ma20_60_anti_overheat_vel",
)

WIDE_MA20_FACTOR_CN: dict[str, str] = {
    "ma20_stable_run_norm": "20均线连续稳态度",
    "ma20_60_anti_overheat_vel": "相对60均线反过热位移速度",
}

_ACTIVE_SEAT_BITS: dict[str, int] = {
    "FSM_09_BO": 26,
    "FSM_01": 0,
    "PRESET_C": 32,
    "PRESET_A": 31,
}


def compute_wide_ma20_anti_overheat_2d(
    cache: SeriesFeatureCache,
    t_star: int,
    sgn: int,
    fms: tuple[int, int, int] = (10, 20, 35),
    *,
    volume_oi_hook: bool = False,
) -> np.ndarray:
    """Compute `[ma20_stable_run_norm, ma20_60_anti_overheat_vel]` strictly at `<= t_star`."""
    if volume_oi_hook:
        raise ValueError("volume_oi_hook=True is forbidden in pure-OHLC core.")
    s_i = int(sgn)
    if s_i not in (-1, 1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    t = int(t_star)
    if t < 0 or t >= cache.n:
        raise IndexError(f"t_star={t} out of bounds for series length {cache.n}")
    _ = fms  # Anchor scales fixed to macro MA20 / MA60 per diagnostic specification

    d = float(s_i)
    a_t = float(cache.atr14[t])
    if not np.isfinite(a_t) or a_t <= 0.0:
        a_t = max(float(np.nanmedian(cache.atr14[: t + 1])), 1e-12)

    ma20 = cache.get_sma(20)
    ma60 = cache.get_sma(60)

    # 1. ma20_stable_run_norm: consecutive monotonic bars of MA20 in `sgn` direction (cap 30)
    eps_dir = 1e-12 * a_t
    run_len = 0
    k_min = max(1, t - 29)
    for k in range(t, k_min - 1, -1):
        v_cur = float(ma20[k])
        v_prv = float(ma20[k - 1])
        if not (np.isfinite(v_cur) and np.isfinite(v_prv)):
            break
        if d * (v_cur - v_prv) > eps_dir:
            run_len += 1
        else:
            break
    f1 = _clip_f(float(run_len) / 20.0, 0.0, 1.5)

    # 2. ma20_60_anti_overheat_vel: negated 5-bar displacement velocity (MA20 - MA60) / ATR14[t]
    t_prev = max(0, t - 5)
    eff_step = max(1, t - t_prev)
    m20_t, m60_t = float(ma20[t]), float(ma60[t])
    m20_p, m60_p = float(ma20[t_prev]), float(ma60[t_prev])
    if np.isfinite(m20_t) and np.isfinite(m60_t) and np.isfinite(m20_p) and np.isfinite(m60_p):
        # Scale by (5 / eff_step) so early bars match 5-bar velocity units
        vel_20_60 = d * ((m20_t - m60_t) - (m20_p - m60_p)) * (5.0 / float(eff_step)) / a_t
        f2 = _clip_f(-vel_20_60, -4.0, 4.0)
    else:
        f2 = 0.0

    return np.array([f1, f2], dtype=np.float64)


def compute_clean_ma60_disp_and_vel_2d(
    cache: SeriesFeatureCache,
    t_star: int,
    sgn: int,
    *,
    volume_oi_hook: bool = False,
) -> np.ndarray:
    """Compute decoupled `[disp_20_60_atr, vel_20_60_atr]` strictly at `<= t_star`.

    - `disp_20_60_atr = clip(sgn * (MA20[t] - MA60[t]) / ATR14[t], -8.0, 8.0)`:
      `> 0` means MA20 is aligned WITH MA60; `<= 0` means COUNTER MA60.
    - `vel_20_60_atr = clip(sgn * ((MA20[t]-MA60[t]) - (MA20[t-5]-MA60[t-5])) / ATR14[t], -4.0, 4.0)`:
      For `disp <= 0`, `vel > 0` means approaching MA60 wall (NOT trend overheat);
      For `disp > 0`, `vel > 0` means accelerating away from MA60 (TRUE trend overheat).
    """
    if volume_oi_hook:
        raise ValueError("volume_oi_hook=True is forbidden in pure-OHLC core.")
    s_i = int(sgn)
    if s_i not in (-1, 1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    t = int(t_star)
    if t < 0 or t >= cache.n:
        raise IndexError(f"t_star={t} out of bounds for series length {cache.n}")

    d = float(s_i)
    a_t = float(cache.atr14[t])
    if not np.isfinite(a_t) or a_t <= 0.0:
        a_t = max(float(np.nanmedian(cache.atr14[: t + 1])), 1e-12)

    ma20 = cache.get_sma(20)
    ma60 = cache.get_sma(60)
    t_prev = max(0, t - 5)
    eff_step = max(1, t - t_prev)

    m20_t, m60_t = float(ma20[t]), float(ma60[t])
    m20_p, m60_p = float(ma20[t_prev]), float(ma60[t_prev])
    if np.isfinite(m20_t) and np.isfinite(m60_t):
        disp = _clip_f(d * (m20_t - m60_t) / a_t, -8.0, 8.0)
    else:
        disp = 0.0
    if np.isfinite(m20_t) and np.isfinite(m60_t) and np.isfinite(m20_p) and np.isfinite(m60_p):
        vel = _clip_f(d * ((m20_t - m60_t) - (m20_p - m60_p)) * (5.0 / float(eff_step)) / a_t, -4.0, 4.0)
    else:
        vel = 0.0
    return np.array([disp, vel], dtype=np.float64)


# Frozen pre-2025 domestic 60m+120m with-MA60 top-tertile velocity cutoff (calibrated strictly <= 2024-12-31)
# Seats subject to domestic MA60 clean risk scaling; PRESET_C and all MT4 seats are strictly protected at 1.0x.
DOMESTIC_MA60_SCALED_SEATS: frozenset[str] = frozenset({"FSM_09_BO", "FSM_01", "PRESET_A"})
DOMESTIC_MA60_PROTECTED_SEATS: frozenset[str] = frozenset({"PRESET_C", "PRE_C_RIVER_SQUAT"})


def compute_domestic_ma60_clean_position_scale(
    disp_20_60: float,
    vel_20_60: float,
    *,
    seat_code: str,
    market: str = "domestic",
    with60_fast_vel_threshold: float,
    dim_a_scale: float = 0.0,
    dim_b_scale: float = 0.5,
) -> tuple[float, str]:
    """Pure whitebox position-risk multiplier for domestic active seats.

    Explicit free parameter ledger (3 explicit parameters <= 5 constitutional cap):
      1. `with60_fast_vel_threshold`: pre-2025 training-fold upper-tertile cutoff of `vel_20_60 | disp > 0`.
      2. `dim_a_scale`: risk scale for counter-MA60 approaching wall (`0.0` reject or `0.5` soft).
      3. `dim_b_scale`: risk scale for with-MA60 fast overheat (`0.5` soft; hard `0.0` forbidden).

    Constitutional guardrails:
      - `PRESET_C` and any non-domestic (`mt4`) market ALWAYS return `(1.0, "PROTECTED_1X")`.
      - Dimension A (`disp_20_60 <= 0.0 and vel_20_60 > 0.0`): 0-parameter counter-MA60 approaching wall.
      - Dimension B (`disp_20_60 > 0.0 and vel_20_60 >= with60_fast_vel_threshold`): with-MA60 fast overheat.
      - Dimension B NEVER returns `0.0` (enforced ValueError if `dim_b_scale <= 0.0` or NaN) to preserve
        compressed-breakout fat tails.
    """
    if not (0.0 < float(dim_b_scale) <= 1.0):
        raise ValueError(f"dim_b_scale must be finite in (0, 1] (hard 0x ban forbidden for Dim B), got {dim_b_scale}")
    if not (0.0 <= float(dim_a_scale) <= 1.0):
        raise ValueError(f"dim_a_scale must be finite in [0, 1], got {dim_a_scale}")

    mkt = str(market).strip().lower()
    sc = str(seat_code).strip().upper()
    if mkt != "domestic" or sc in DOMESTIC_MA60_PROTECTED_SEATS or sc not in DOMESTIC_MA60_SCALED_SEATS:
        return 1.0, "PROTECTED_1X"

    if not (np.isfinite(disp_20_60) and np.isfinite(vel_20_60)):
        return 1.0, "NON_FINITE_FALLBACK_1X"

    if disp_20_60 <= 0.0 and vel_20_60 > 0.0:
        return float(dim_a_scale), "DIM_A_COUNTER60_WALL"
    if disp_20_60 > 0.0 and vel_20_60 >= float(with60_fast_vel_threshold):
        return float(dim_b_scale), "DIM_B_WITH60_FAST_OVERHEAT"
    return 1.0, "CLEAN_PASS_1X"


def verify_wide_ma20_factor_f1_invariance() -> dict[str, dict[str, Any]]:
    """Adversarial Gate F1 check:
    - Zero-bit future mutation (`causal_max_abs_diff == 0.0`)
    - Exact affine mirror symmetry (`P' = K - P, sgn' = -sgn`, `< 1e-10`)
    - Exact positive scale invariance (`P' = alpha * P`, `< 1e-10`)
    """
    rng = np.random.default_rng(20261209)
    n = 600
    step_sec = 3600
    open_ts = 1_650_000_000 + np.arange(n, dtype=np.int64) * step_sec
    close_ts = open_ts + step_sec

    rets = rng.normal(-0.0004, 0.0085, size=n)
    c = 9800.0 * np.exp(np.cumsum(rets))
    o = np.concatenate([[c[0]], c[:-1]]) * (1.0 + rng.normal(0.0, 0.0015, size=n))
    h = np.maximum(o, c) * (1.0 + np.abs(rng.normal(0.0, 0.003, size=n)))
    l = np.minimum(o, c) * (1.0 - np.abs(rng.normal(0.0, 0.003, size=n)))

    t_points = (200, 350, 510)
    ladders = ((5, 10, 20), (10, 20, 35), (20, 35, 50))

    c_base = SeriesFeatureCache.from_arrays(
        open_ts=open_ts, close_ts=close_ts, open_p=o, high_p=h, low_p=l, close_p=c
    )
    K = 120000.0
    c_mir = SeriesFeatureCache.from_arrays(
        open_ts=open_ts, close_ts=close_ts, open_p=K - o, high_p=K - l, low_p=K - h, close_p=K - c
    )

    max_causal = np.zeros(2, dtype=np.float64)
    max_mirror = np.zeros(2, dtype=np.float64)
    max_scale = np.zeros(2, dtype=np.float64)

    for t_star in t_points:
        o_f, h_f, l_f, c_f = o.copy(), h.copy(), l.copy(), c.copy()
        o_f[t_star + 1 :] *= 13.7
        h_f[t_star + 1 :] *= 13.7
        l_f[t_star + 1 :] *= 13.7
        c_f[t_star + 1 :] *= 13.7
        c_fut = SeriesFeatureCache.from_arrays(
            open_ts=open_ts, close_ts=close_ts, open_p=o_f, high_p=h_f, low_p=l_f, close_p=c_f
        )
        for sgn in (1, -1):
            for fms in ladders:
                v0 = compute_wide_ma20_anti_overheat_2d(c_base, t_star, sgn, fms)
                vf = compute_wide_ma20_anti_overheat_2d(c_fut, t_star, sgn, fms)
                vm = compute_wide_ma20_anti_overheat_2d(c_mir, t_star, -sgn, fms)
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
                    vs = compute_wide_ma20_anti_overheat_2d(c_sc, t_star, sgn, fms)
                    max_scale = np.maximum(max_scale, np.abs(vs - v0))

    out: dict[str, dict[str, Any]] = {}
    for idx, fname in enumerate(WIDE_MA20_FACTOR_NAMES):
        passed = bool(max_causal[idx] == 0.0 and max_mirror[idx] < 1e-10 and max_scale[idx] < 1e-10)
        out[fname] = {
            "pure_ohlc": True,
            "causal_max_abs_diff": float(max_causal[idx]),
            "mirror_max_abs_diff": float(max_mirror[idx]),
            "scale_max_abs_diff": float(max_scale[idx]),
            "pass": passed,
        }
    return out


def compute_wide_ma20_for_cached_domestic_pool(
    pool: CachedPoolView,
    archive_root: Path | str,
    *,
    target_mask: np.ndarray | None = None,
    start_date: str = "2016-01-01",
    history_end_date: str = "2024-12-31",
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Compute `[ma20_stable_run_norm, ma20_60_anti_overheat_vel]` on exact `<= 2024-12-31`
    cached domestic real-contract events with 18D bit-alignment verification.
    """
    if str(history_end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"history_end_date={history_end_date} > 2024-12-31")
    assert_no_post_2024_timestamps(pool.close_ts, context="wide_ma20_dom")
    cutoff_ts = _parse_date_wall_end_excl(history_end_date)
    if cutoff_ts > DESIGN_2025_START_TS:
        raise LeakageGuardError("cutoff_ts exceeds DESIGN_2025_START_TS")

    n = pool.z_18.shape[0]
    mask = np.ones(n, dtype=bool) if target_mask is None else np.asarray(target_mask, dtype=bool)
    out = np.full((n, 2), np.nan, dtype=np.float64)
    matched = np.zeros(n, dtype=bool)

    by_ct_tf: dict[tuple[str, str], list[int]] = {}
    for row_i in np.flatnonzero(mask).tolist():
        cname = pool.contracts[int(pool.contract_idx[row_i])]
        tf = pool.timeframes[int(pool.tf_idx[row_i])]
        by_ct_tf.setdefault((cname, tf), []).append(row_i)

    root = _resolve_repo_path(archive_root)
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

        needed_contracts = {c for c, _, _ in segs if any((c, tf) in by_ct_tf for tf in timeframes)}
        if not needed_contracts:
            continue
        needed_tfs = [tf for tf in timeframes if any((c, tf) in by_ct_tf for c in needed_contracts)]

        idx_by_tf: dict[str, OHLCVSeries] = {}
        for tf in needed_tfs:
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
                (contract_code, tf) in by_ct_tf and tf in SESSION_BAR_TFS for tf in needed_tfs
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
                        if seg_start_ts <= target_open and int(f_cache.close_ts[pos]) <= seg_end_ts:
                            sgn_i = int(pool.sgn[r_i])
                            fms_i = tuple(pool.ladders[int(pool.ladder_idx[r_i])])
                            out[r_i] = compute_wide_ma20_anti_overheat_2d(f_cache, pos, sgn_i, fms_i)
                            matched[r_i] = True
                            if n_checked_18d < 200:
                                f18_chk = compute_wide_context_18d(f_cache, pos, sgn_i, fms_i)
                                err = float(np.max(np.abs(f18_chk - pool.features_18[r_i].astype(np.float64))))
                                if err > max_18d_align_err:
                                    max_18d_align_err = err
                                n_checked_18d += 1
        gc.collect()

    audit = {
        "n_requested": int(np.sum(mask)),
        "n_matched": int(np.sum(matched & mask)),
        "match_rate": round(float(np.sum(matched & mask)) / max(1.0, float(np.sum(mask))), 6),
        "n_checked_18d_alignment": n_checked_18d,
        "max_18d_float32_align_diff": round(max_18d_align_err, 8),
    }
    return out, matched, audit


def compute_wide_ma20_for_cached_mt4_pool(
    pool: CachedPoolView,
    mt4_sqlite: Path | str,
    *,
    target_mask: np.ndarray | None = None,
    history_end_date: str = "2024-12-31",
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Compute `[ma20_stable_run_norm, ma20_60_anti_overheat_vel]` on exact `<= 2024-12-31` MT4 bars."""
    if str(history_end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(f"MT4 history_end_date={history_end_date} > 2024-12-31")
    assert_no_post_2024_timestamps(
        pool.close_ts, markets=["mt4"] * pool.z_18.shape[0], context="wide_ma20_mt4"
    )
    end_d = pd.Timestamp(str(history_end_date)[:10]).date() + pd.Timedelta(days=1)
    end_utc = int(pd.Timestamp(end_d, tz="UTC").timestamp())
    if end_utc > MT4_2025_START_UTC:
        raise LeakageGuardError("MT4 end_utc exceeds MT4_2025_START_UTC")

    n = pool.z_18.shape[0]
    mask = np.ones(n, dtype=bool) if target_mask is None else np.asarray(target_mask, dtype=bool)
    out = np.full((n, 2), np.nan, dtype=np.float64)
    matched = np.zeros(n, dtype=bool)

    db_path = _resolve_repo_path(mt4_sqlite)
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
                    out[r_i] = compute_wide_ma20_anti_overheat_2d(f_cache, pos, sgn_i, fms_i)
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
    return out, matched, audit


def _compute_f2_redundancy(z18: np.ndarray, cand: np.ndarray, feature_names_18: Sequence[str]) -> dict[str, Any]:
    """Gate F2: max|Spearman| with 18D features + OLS VIF."""
    valid = np.isfinite(cand) & np.all(np.isfinite(z18), axis=1)
    X = z18[valid]
    y = cand[valid]
    rhos = []
    top_name = ""
    max_abs = 0.0
    for j in range(X.shape[1]):
        r_val = float(spearmanr(X[:, j], y).statistic)
        if not np.isfinite(r_val):
            r_val = 0.0
        rhos.append((feature_names_18[j], r_val))
        if abs(r_val) > max_abs:
            max_abs = abs(r_val)
            top_name = feature_names_18[j]
    rhos.sort(key=lambda kv: abs(kv[1]), reverse=True)

    # VIF via R^2 of regressing y on [1, X]
    X_design = np.column_stack([np.ones(len(y)), X])
    beta, *_ = np.linalg.lstsq(X_design, y, rcond=None)
    y_hat = X_design @ beta
    ss_res = float(np.sum((y - y_hat) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - ss_res / max(ss_tot, 1e-12)
    vif = 1.0 / max(1.0 - r2, 1e-6)
    return {
        "n_valid": int(len(y)),
        "max_abs_spearman": round(max_abs, 4),
        "top_correlated_18d": top_name,
        "top3_spearman": [(k, round(v, 4)) for k, v in rhos[:3]],
        "r2_on_18d": round(r2, 4),
        "vif": round(vif, 4),
        "pass": bool(max_abs < 0.70 and vif < 4.0),
    }


def _compute_5fold_purged_oof_delta_auc(
    close_ts: np.ndarray,
    z18: np.ndarray,
    cand: np.ndarray,
    y_bin: np.ndarray,
    purge_sec: int = 72 * 3600,
) -> dict[str, Any]:
    """5-fold expanding chronological Purged Walk-Forward OOF ΔAUC."""
    valid = np.isfinite(cand) & np.all(np.isfinite(z18), axis=1)
    order = np.argsort(close_ts[valid])
    ts = close_ts[valid][order]
    X18 = z18[valid][order]
    Xc = cand[valid][order].reshape(-1, 1)
    y = y_bin[valid][order].astype(np.int32)
    n = len(y)
    if n < 300 or len(np.unique(y)) < 2:
        return {"n": int(n), "auc_18": 0.5, "auc_19": 0.5, "delta_auc": 0.0, "fold_deltas": []}

    # 6 chronological blocks -> 5 expanding folds (block 0..k train -> block k+1 test)
    edges = np.linspace(0, n, 7, dtype=int)
    p18_all = np.full(n, np.nan)
    p19_all = np.full(n, np.nan)
    fold_deltas = []

    for f_i in range(5):
        tr_end = edges[f_i + 1]
        te_start = edges[f_i + 1]
        te_end = edges[f_i + 2]
        t_cut = int(ts[te_start]) - purge_sec
        tr_mask = ts[:tr_end] <= t_cut
        if tr_mask.sum() < 120 or len(np.unique(y[:tr_end][tr_mask])) < 2 or len(np.unique(y[te_start:te_end])) < 2:
            continue

        sc18 = StandardScaler()
        X18_tr = sc18.fit_transform(X18[:tr_end][tr_mask])
        X18_te = sc18.transform(X18[te_start:te_end])
        m18 = LogisticRegression(C=0.2, max_iter=300)
        m18.fit(X18_tr, y[:tr_end][tr_mask])
        pr18 = m18.predict_proba(X18_te)[:, 1]

        X19_raw_tr = np.hstack([X18[:tr_end][tr_mask], Xc[:tr_end][tr_mask]])
        X19_raw_te = np.hstack([X18[te_start:te_end], Xc[te_start:te_end]])
        sc19 = StandardScaler()
        X19_tr = sc19.fit_transform(X19_raw_tr)
        X19_te = sc19.transform(X19_raw_te)
        m19 = LogisticRegression(C=0.2, max_iter=300)
        m19.fit(X19_tr, y[:tr_end][tr_mask])
        pr19 = m19.predict_proba(X19_te)[:, 1]

        p18_all[te_start:te_end] = pr18
        p19_all[te_start:te_end] = pr19
        a18 = float(roc_auc_score(y[te_start:te_end], pr18))
        a19 = float(roc_auc_score(y[te_start:te_end], pr19))
        fold_deltas.append(round(a19 - a18, 5))

    eval_ok = np.isfinite(p18_all) & np.isfinite(p19_all)
    if eval_ok.sum() < 100 or len(np.unique(y[eval_ok])) < 2:
        return {"n": int(eval_ok.sum()), "auc_18": 0.5, "auc_19": 0.5, "delta_auc": 0.0, "fold_deltas": fold_deltas}
    auc18 = float(roc_auc_score(y[eval_ok], p18_all[eval_ok]))
    auc19 = float(roc_auc_score(y[eval_ok], p19_all[eval_ok]))
    return {
        "n_oof": int(eval_ok.sum()),
        "auc_18": round(auc18, 5),
        "auc_19": round(auc19, 5),
        "delta_auc": round(auc19 - auc18, 5),
        "fold_deltas": fold_deltas,
    }


def _evaluate_weighted_portfolio(
    r1: np.ndarray,
    r2: np.ndarray,
    box2: np.ndarray,
    weights: np.ndarray,
    close_ts: np.ndarray,
    sym_idx: np.ndarray,
    symbols: Sequence[str],
    top5_mask_base: np.ndarray,
    base_top5_sum: float,
) -> dict[str, Any]:
    """Compute constitutional metrics for a position-weighted sequence of deduped waves."""
    w = np.asarray(weights, dtype=np.float64)
    active = w > 0.0
    if not np.any(active):
        return {"n_active": 0, "sum_r_1t": 0.0, "sum_r_2t": 0.0}

    order = np.argsort(close_ts)
    w_o = w[order]
    r1_o = r1[order] * w_o
    r2_o = r2[order] * w_o
    box2_o = box2[order] * w_o
    ts_o = close_ts[order]
    sym_o = sym_idx[order]

    # Cumulative equity & MaxDD in R (2t)
    eq = np.cumsum(r2_o)
    peak = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
    dd = peak - eq
    max_dd = float(np.max(dd)) if len(dd) else 0.0
    # Longest drawdown duration in days
    dd_days = 0.0
    peak_ts = int(ts_o[0])
    cur_peak = 0.0
    for idx_i in range(len(eq)):
        if eq[idx_i] >= cur_peak:
            cur_peak = float(eq[idx_i])
            peak_ts = int(ts_o[idx_i])
        else:
            dd_days = max(dd_days, (int(ts_o[idx_i]) - peak_ts) / 86400.0)

    sum1 = float(np.sum(r1_o))
    sum2 = float(np.sum(r2_o))
    sum_box2 = float(np.sum(box2_o))
    eff_n = float(np.sum(w_o))
    mean1 = sum1 / max(eff_n, 1e-9)
    mean2 = sum2 / max(eff_n, 1e-9)
    mean_box2 = sum_box2 / max(eff_n, 1e-9)

    # Winsorized 95% per-unit-risk on active weighted trades
    r2_act = r2[active]
    w_act = w[active]
    w95_mean = float(_winsorized_mean_weighted(r2_act, w_act, top_pct=0.05))
    w95_sum = w95_mean * eff_n

    # Fat-tail retention (how much of base Top-5% profit is preserved after weighting/filtering)
    kept_top5_sum = float(np.sum((r2 * w)[top5_mask_base]))
    fat_tail_retention = kept_top5_sum / max(base_top5_sum, 1e-9) if base_top5_sum > 0 else 1.0

    # Stop loss rate (active)
    sl_rate = float(np.sum((r2 <= -0.90) * w) / max(eff_n, 1e-9))

    # By symbol (excl Top-2 symbols & median)
    by_sym: dict[str, float] = {}
    for s_i, s_name in enumerate(symbols):
        m_s = sym_o == s_i
        if np.any(m_s):
            by_sym[s_name] = round(float(np.sum(r2_o[m_s])), 2)
    sym_vals = sorted(by_sym.values())
    ex_top2 = float(sum(sym_vals[:-2])) if len(sym_vals) > 2 else float(sum(sym_vals))
    sym_med = float(np.median(sym_vals)) if sym_vals else 0.0
    pos_syms = int(sum(1 for v in sym_vals if v > 0.0))

    # By calendar year
    years = np.array([datetime.fromtimestamp(int(t), tz=timezone.utc).year for t in ts_o], dtype=np.int32)
    by_year: dict[str, float] = {}
    for yr in sorted(np.unique(years).tolist()):
        by_year[str(yr)] = round(float(np.sum(r2_o[years == yr])), 2)
    pos_years = int(sum(1 for v in by_year.values() if v > 0.0))

    return {
        "n_active": int(np.sum(active)),
        "eff_units": round(eff_n, 1),
        "sum_r_1t": round(sum1, 2),
        "sum_r_2t": round(sum2, 2),
        "mean_r_1t": round(mean1, 4),
        "mean_r_2t": round(mean2, 4),
        "w95_mean_2t": round(w95_mean, 4),
        "w95_sum_2t": round(w95_sum, 2),
        "box2r_sum_2t": round(sum_box2, 2),
        "box2r_mean_2t": round(mean_box2, 4),
        "max_dd_r_2t": round(max_dd, 2),
        "mar_r_2t": round(sum2 / max(max_dd, 1e-6), 2),
        "longest_dd_days": round(dd_days, 1),
        "sl_rate_pct": round(sl_rate * 100.0, 1),
        "fat_tail_retention_pct": round(fat_tail_retention * 100.0, 1),
        "ex_top2_sym_r_2t": round(ex_top2, 2),
        "sym_median_r_2t": round(sym_med, 2),
        "pos_syms": f"{pos_syms}/{len(sym_vals)}",
        "pos_years": f"{pos_years}/{len(by_year)}",
        "by_year_2t": by_year,
    }


def _evaluate_seat_increment(
    seat_name: str,
    pool: CachedPoolView,
    idx_raw: np.ndarray,
    f_vals: np.ndarray,
    *,
    is_mt4: bool,
    n_boot: int = 2000,
) -> dict[str, Any]:
    """Evaluate factor tertiles + strict chronological OOF gating/reweighting on ONE deduped seat."""
    idx_valid = idx_raw[np.all(np.isfinite(f_vals[idx_raw]), axis=1)]
    idx_dedup, _cluster_ids = _dedup_pool_indices_by_physical_wave(pool, idx_valid)
    n = len(idx_dedup)
    if n < 40:
        return {"seat": seat_name, "n_dedup": int(n), "skipped": "too_few_waves"}

    # Sort chronologically so OOF threshold calibration is strictly causal
    ord_t = np.argsort(pool.close_ts[idx_dedup])
    idx = idx_dedup[ord_t]

    r1 = pool.trail3p_net_1t[idx].astype(np.float64)
    r2 = pool.trail3p_net_2t[idx].astype(np.float64)
    box2 = pool.fixed2r_net_2t[idx].astype(np.float64)
    win3 = pool.hit_3r_before_sl[idx].astype(np.float64)
    fstop = pool.instant_stop[idx].astype(np.float64)
    cts = pool.close_ts[idx].astype(np.int64)
    sidx = pool.sym_idx[idx]
    fv = f_vals[idx]  # (n, 2): [ma20_stable, anti_overheat_vel]

    # Top-5% fat-tail base definition
    q95_base = float(np.percentile(r2, 95.0))
    top5_mask = r2 >= q95_base
    base_top5_sum = float(np.sum(r2[top5_mask]))

    base_metrics = _evaluate_weighted_portfolio(
        r1, r2, box2, np.ones(n), cts, sidx, pool.symbols, top5_mask, base_top5_sum
    )

    # Tertiles for each single factor + composite (using strict expanding OOF thresholds for actions)
    day_ids = _trading_day_ids(cts, is_mt4=is_mt4)

    factor_tertiles: dict[str, Any] = {}
    for fi, fname in enumerate(WIDE_MA20_FACTOR_NAMES):
        x = fv[:, fi]
        q33, q67 = np.percentile(x, [33.33, 66.67])
        # Handle discrete ties cleanly (e.g., ma20_stable_run_norm == 0.0 mass)
        if q33 == q67:
            low_m = x <= q33
            mid_m = np.zeros(n, dtype=bool)
            high_m = x > q67
        else:
            low_m = x <= q33
            mid_m = (x > q33) & (x <= q67)
            high_m = x > q67
        t_rows = {}
        for label, m in (("low_tertile", low_m), ("mid_tertile", mid_m), ("high_tertile", high_m)):
            if m.sum() == 0:
                continue
            w95_m = float(_winsorized_mean_weighted(r2[m], top_pct=0.05))
            t_rows[label] = {
                "n": int(m.sum()),
                "mean_r_1t": round(float(r1[m].mean()), 4),
                "mean_r_2t": round(float(r2[m].mean()), 4),
                "w95_mean_2t": round(w95_m, 4),
                "box2r_mean_2t": round(float(box2[m].mean()), 4),
                "win3_pct": round(float(win3[m].mean() * 100.0), 1),
                "fast_stop_pct": round(float(fstop[m].mean() * 100.0), 1),
                "top5_count": int(np.sum(top5_mask & m)),
            }
        # Conservative significance test: high_tertile vs low_tertile (or low_tertile as mine vs rest)
        if high_m.sum() >= 15 and low_m.sum() >= 15:
            # Test whether low_tertile is significantly worse than rest (one-sided hurt)
            p_boot = _batch_day_cluster_bootstrap_diff_p(
                day_ids, r2, low_m.reshape(-1, 1), n_boot=n_boot, seed=20261209 + fi * 17
            )
            p_perm = _batch_day_block_permutation_p(
                day_ids, r2, low_m.reshape(-1, 1), n_perm=n_boot, seed=20261299 + fi * 17
            )
            p_low_hurt = float(max(p_boot[1][0], p_perm[1][0]))
            p_boot_hi = _batch_day_cluster_bootstrap_diff_p(
                day_ids, r2, high_m.reshape(-1, 1), n_boot=n_boot, seed=20261309 + fi * 17
            )
            p_perm_hi = _batch_day_block_permutation_p(
                day_ids, r2, high_m.reshape(-1, 1), n_perm=n_boot, seed=20261399 + fi * 17
            )
            p_high_lift = float(max(p_boot_hi[0][0], p_perm_hi[0][0]))
        else:
            p_low_hurt = 1.0
            p_high_lift = 1.0
        # Spearman rank correlation with net 2t return
        rho_r2 = float(spearmanr(x, r2).statistic)
        if not np.isfinite(rho_r2):
            rho_r2 = 0.0
        factor_tertiles[fname] = {
            "q33": round(float(q33), 4),
            "q67": round(float(q67), 4),
            "spearman_with_r2": round(rho_r2, 4),
            "p_low_tertile_hurt_env": round(p_low_hurt, 5),
            "p_high_tertile_lift_env": round(p_high_lift, 5),
            "tertiles": t_rows,
        }

    # Strict 5-fold expanding chronological OOF policy evaluation (NO full-sample threshold peeking!)
    # Fold 0..4: fit median/IQR & bottom-tertile cutoff strictly on past block, apply on next block
    edges = np.linspace(0, n, 7, dtype=int)
    oof_mask = np.zeros(n, dtype=bool)
    is_overheat_oof = np.zeros(n, dtype=bool)   # bottom tertile of anti_overheat_vel (fast diverging)
    is_weak_combo_oof = np.zeros(n, dtype=bool) # bottom tertile of combined z(ma20_stable)+z(anti_overheat)
    is_good_combo_oof = np.zeros(n, dtype=bool) # top 2 tertiles of combined score

    for f_i in range(5):
        tr_end = edges[f_i + 1]
        te_start = edges[f_i + 1]
        te_end = edges[f_i + 2]
        if tr_end < 30 or te_end <= te_start:
            continue
        oof_mask[te_start:te_end] = True
        tr_fv = fv[:tr_end]
        te_fv = fv[te_start:te_end]

        # Anti-overheat bottom-33% threshold fit strictly on train fold
        q33_ao = float(np.percentile(tr_fv[:, 1], 33.33))
        is_overheat_oof[te_start:te_end] = te_fv[:, 1] <= q33_ao

        # Combined robust z-score fit strictly on train fold
        med = np.median(tr_fv, axis=0)
        iqr = np.percentile(tr_fv, 75, axis=0) - np.percentile(tr_fv, 25, axis=0)
        scale = np.where(iqr > 1e-6, iqr / 1.349, np.maximum(np.std(tr_fv, axis=0), 1e-6))
        z_tr = np.clip((tr_fv - med) / scale, -4.0, 4.0)
        z_te = np.clip((te_fv - med) / scale, -4.0, 4.0)
        comp_tr = 0.5 * z_tr[:, 0] + 0.5 * z_tr[:, 1]
        comp_te = 0.5 * z_te[:, 0] + 0.5 * z_te[:, 1]
        q33_c = float(np.percentile(comp_tr, 33.33))
        is_weak_combo_oof[te_start:te_end] = comp_te <= q33_c
        is_good_combo_oof[te_start:te_end] = comp_te > q33_c

    # Evaluate OOF policies strictly on `oof_mask` slice so baseline & policies share IDENTICAL OOF window
    r1_o, r2_o, b2_o = r1[oof_mask], r2[oof_mask], box2[oof_mask]
    cts_o, sidx_o = cts[oof_mask], sidx[oof_mask]
    q95_o = float(np.percentile(r2_o, 95.0)) if len(r2_o) else 0.0
    top5_o = r2_o >= q95_o
    top5_sum_o = float(np.sum(r2_o[top5_o]))

    ov_o = is_overheat_oof[oof_mask]
    wk_o = is_weak_combo_oof[oof_mask]
    d_o = day_ids[oof_mask]

    def mine_eff(ban_mask: np.ndarray) -> float:
        sl_cut = float(np.sum((r2_o <= -0.90) & ban_mask)) / max(float(np.sum(r2_o <= -0.90)), 1.0)
        ft_cut = float(np.sum(r2_o[top5_o & ban_mask])) / max(top5_sum_o, 1e-9) if top5_sum_o > 0 else 0.0
        return round(sl_cut / max(ft_cut, 0.01), 2)

    oof_policies = {
        "oof_baseline_1x": _evaluate_weighted_portfolio(
            r1_o, r2_o, b2_o, np.ones(len(r2_o)), cts_o, sidx_o, pool.symbols, top5_o, top5_sum_o
        ),
        "oof_anti_overheat_soft_0p5x": _evaluate_weighted_portfolio(
            r1_o, r2_o, b2_o, np.where(ov_o, 0.5, 1.0), cts_o, sidx_o, pool.symbols, top5_o, top5_sum_o
        ),
        "oof_anti_overheat_hard_0x": {
            **_evaluate_weighted_portfolio(
                r1_o, r2_o, b2_o, np.where(ov_o, 0.0, 1.0), cts_o, sidx_o, pool.symbols, top5_o, top5_sum_o
            ),
            "mine_efficiency": mine_eff(ov_o),
        },
        "oof_combo_soft_0p5x": _evaluate_weighted_portfolio(
            r1_o, r2_o, b2_o, np.where(wk_o, 0.5, 1.0), cts_o, sidx_o, pool.symbols, top5_o, top5_sum_o
        ),
        "oof_combo_hard_0x": {
            **_evaluate_weighted_portfolio(
                r1_o, r2_o, b2_o, np.where(wk_o, 0.0, 1.0), cts_o, sidx_o, pool.symbols, top5_o, top5_sum_o
            ),
            "mine_efficiency": mine_eff(wk_o),
        },
    }

    # Significance of OOF weak combo & overheat ban (conservative max(boot, perm))
    p_ov_b = _batch_day_cluster_bootstrap_diff_p(d_o, r2_o, ov_o.reshape(-1, 1), n_boot=n_boot, seed=20261401)
    p_ov_p = _batch_day_block_permutation_p(d_o, r2_o, ov_o.reshape(-1, 1), n_perm=n_boot, seed=20261402)
    p_wk_b = _batch_day_cluster_bootstrap_diff_p(d_o, r2_o, wk_o.reshape(-1, 1), n_boot=n_boot, seed=20261403)
    p_wk_p = _batch_day_block_permutation_p(d_o, r2_o, wk_o.reshape(-1, 1), n_perm=n_boot, seed=20261404)

    return {
        "seat": seat_name,
        "n_raw_valid": int(len(idx_valid)),
        "n_dedup": int(n),
        "full_baseline": base_metrics,
        "factor_tertiles": factor_tertiles,
        "oof_window_n": int(len(r2_o)),
        "oof_overheat_hurt_p_env": round(float(max(p_ov_b[1][0], p_ov_p[1][0])), 5),
        "oof_combo_weak_hurt_p_env": round(float(max(p_wk_b[1][0], p_wk_p[1][0])), 5),
        "oof_policies": oof_policies,
    }


def render_audit_report_md(report: dict[str, Any], json_path: Path) -> str:
    """Render 100% script-generated Markdown report from audit JSON."""
    lines = [
        "# 广角诊断因子（20 均线稳态 + 相对 60 均线反过热）三门盲审与现役组合增量报告",
        "",
        f"> **生成时间**：`{report['generated_at']}`｜**历史截断**：`<= 2024-12-31`（国内 `2016–2024` 真实主力单合约 + 外盘金油 `2021–2024`）｜**闭卷弹匣消耗**：`0`",
        f"> **源数据 JSON**：[`{json_path.name}`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/{json_path.as_posix()})",
        f"> **对齐核验**：国内 `60m+120m` 匹配 `{report['alignment']['domestic']['n_matched']}/{report['alignment']['domestic']['n_requested']}`（`18` 维误差 `{report['alignment']['domestic']['max_18d_float32_align_diff']}`）｜外盘匹配 `{report['alignment']['mt4']['n_matched']}/{report['alignment']['mt4']['n_requested']}`（`18` 维误差 `{report['alignment']['mt4']['max_18d_float32_align_diff']}`）",
        "",
        "---",
        "",
        "## 一、三门准入盲审总览（SOP 红线：F1 物理不变 + F2 冗余 + F3 5折 OOF 增量与跨市场一致）",
        "",
        "| 候选广角因子 | F1 因果/镜像/尺度 | F2 最大秩相关 / 方差膨胀 | F3 国内真实合约 5 折增量 AUC | 国内 / 外盘方向（秩相关） | 跨市场一致 | 三门总裁决 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for fname in WIDE_MA20_FACTOR_NAMES:
        g = report["three_gate"][fname]
        f1 = g["f1"]
        f2 = g["f2"]
        f3 = g["f3"]
        lines.append(
            f"| `{fname}` ({WIDE_MA20_FACTOR_CN[fname]}) | "
            f"`{'PASS' if f1['pass'] else 'FAIL'}` (`{f1['causal_max_abs_diff']}` / `{f1['mirror_max_abs_diff']:.1e}` / `{f1['scale_max_abs_diff']:.1e}`) | "
            f"`{'PASS' if f2['pass'] else 'FAIL'}` (`{f2['max_abs_spearman']}` vs `{f2['top_correlated_18d']}` / `{f2['vif']}`) | "
            f"`{f3['dom_oof']['delta_auc']:+.5f}` (`{f3['dom_oof']['auc_18']:.4f} -> {f3['dom_oof']['auc_19']:.4f}`) | "
            f"`{f3['dom_rho_r2']:+.4f}` / `{f3['mt4_rho_r2']:+.4f}` | "
            f"`{'是' if f3['cross_market_consistent'] else '否'}` | **`{g['verdict']}`** |"
        )

    lines += [
        "",
        "---",
        "",
        "## 二、现役席位与组合增量实测（严格折内定阈值 · 折外纯样本外 OOF 评估 · `2` 跳压力口径）",
        "",
        "### 1. 国内 `60` 分钟 + `120` 分钟真实主力单合约（跨周期去重独立波段）",
        "| 现役席位 / 组合 | 方案（纯折外 OOF） | 有效笔数(仓位当量) | 净收益(`1`跳/`2`跳) | 笔均(`2`跳) / `95%`缩尾(`2`跳) | 最大回撤 / 收益回撤比 | 前 `5%` 肥尾留存 / 砍雷效率 | 去前 `2` 品种(`2`跳) / 正年数 | 弱档失血显著性 `p` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    policy_cn = {
        "oof_baseline_1x": "现役基准（无过滤）",
        "oof_anti_overheat_soft_0p5x": "反过热半仓降权(`0.5x`)",
        "oof_anti_overheat_hard_0x": "反过热硬禁(`0x`)",
        "oof_combo_soft_0p5x": "联合因子半仓降权(`0.5x`)",
        "oof_combo_hard_0x": "联合因子硬禁(`0x`)",
    }

    for seat_key in ("Active3_Merged", "FSM_09_BO", "FSM_01", "PRESET_C", "PRESET_A", "ALL_60_120"):
        sr = report["domestic_seats"].get(seat_key)
        if not sr or "oof_policies" not in sr:
            continue
        p_ov = sr["oof_overheat_hurt_p_env"]
        p_wk = sr["oof_combo_weak_hurt_p_env"]
        for pk, pname in policy_cn.items():
            pm = sr["oof_policies"][pk]
            me = f" / `{pm['mine_efficiency']}x`" if "mine_efficiency" in pm else ""
            p_str = (
                f"`{p_ov:.4f}`" if "anti_overheat" in pk else (f"`{p_wk:.4f}`" if "combo" in pk else "—")
            )
            lines.append(
                f"| `{seat_key}` | {pname} | `{pm['n_active']}` (`{pm['eff_units']}`) | "
                f"`{pm['sum_r_1t']:+.1f}` / `{pm['sum_r_2t']:+.1f}` | "
                f"`{pm['mean_r_2t']:+.4f}` / `{pm['w95_mean_2t']:+.4f}` | "
                f"`{pm['max_dd_r_2t']:.1f}` / `{pm['mar_r_2t']:.2f}` | "
                f"`{pm['fat_tail_retention_pct']}%`{me} | "
                f"`{pm['ex_top2_sym_r_2t']:+.1f}` / `{pm['pos_years']}` | {p_str} |"
            )

    lines += [
        "",
        "### 2. 外盘金油（`60` 分钟 + `240` 分钟，跨市场对照）",
        "| 外盘席位 / 池 | 方案（纯折外 OOF） | 有效笔数(仓位当量) | 净收益(`1`跳/`2`跳) | 笔均(`2`跳) / `95%`缩尾(`2`跳) | 最大回撤 / 收益回撤比 | 前 `5%` 肥尾留存 / 砍雷效率 | 正年数 | 弱档失血显著性 `p` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for seat_key in ("MT4_PRESET_C_60_240", "MT4_ALL_60_240"):
        sr = report["mt4_seats"].get(seat_key)
        if not sr or "oof_policies" not in sr:
            continue
        p_ov = sr["oof_overheat_hurt_p_env"]
        p_wk = sr["oof_combo_weak_hurt_p_env"]
        for pk, pname in policy_cn.items():
            pm = sr["oof_policies"][pk]
            me = f" / `{pm['mine_efficiency']}x`" if "mine_efficiency" in pm else ""
            p_str = (
                f"`{p_ov:.4f}`" if "anti_overheat" in pk else (f"`{p_wk:.4f}`" if "combo" in pk else "—")
            )
            lines.append(
                f"| `{seat_key}` | {pname} | `{pm['n_active']}` (`{pm['eff_units']}`) | "
                f"`{pm['sum_r_1t']:+.1f}` / `{pm['sum_r_2t']:+.1f}` | "
                f"`{pm['mean_r_2t']:+.4f}` / `{pm['w95_mean_2t']:+.4f}` | "
                f"`{pm['max_dd_r_2t']:.1f}` / `{pm['mar_r_2t']:.2f}` | "
                f"`{pm['fat_tail_retention_pct']}%`{me} | `{pm['pos_years']}` | {p_str} |"
            )

    lines += [
        "",
        "---",
        "",
        "## 三、单因子三分位诊断明细（全 `<= 2024` 去重样本）",
        "",
        "| 池与因子 | 低三分位（笔数 / `2`跳均值 / 缩尾 / 大赢率 / 速死率） | 中三分位（笔数 / `2`跳均值 / 缩尾） | 高三分位（笔数 / `2`跳均值 / 缩尾 / 大赢率 / 速死率） | 秩相关 / 低档失血 `p` / 高档增厚 `p` |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for pool_label, sr in [
        ("国内 Active3", report["domestic_seats"].get("Active3_Merged")),
        ("国内 FSM_09_BO", report["domestic_seats"].get("FSM_09_BO")),
        ("国内 FSM_01", report["domestic_seats"].get("FSM_01")),
        ("国内 PRESET_C", report["domestic_seats"].get("PRESET_C")),
        ("国内全 60+120", report["domestic_seats"].get("ALL_60_120")),
        ("外盘 PRESET_C", report["mt4_seats"].get("MT4_PRESET_C_60_240")),
        ("外盘全 60+240", report["mt4_seats"].get("MT4_ALL_60_240")),
    ]:
        if not sr or "factor_tertiles" not in sr:
            continue
        for fname in WIDE_MA20_FACTOR_NAMES:
            ft = sr["factor_tertiles"][fname]
            ts_d = ft["tertiles"]
            lo = ts_d.get("low_tertile")
            md = ts_d.get("mid_tertile")
            hi = ts_d.get("high_tertile")
            lo_s = f"`{lo['n']}` / `{lo['mean_r_2t']:+.3f}` / `{lo['w95_mean_2t']:+.3f}` / `{lo['win3_pct']}%` / `{lo['fast_stop_pct']}%`" if lo else "—"
            md_s = f"`{md['n']}` / `{md['mean_r_2t']:+.3f}` / `{md['w95_mean_2t']:+.3f}`" if md else "—"
            hi_s = f"`{hi['n']}` / `{hi['mean_r_2t']:+.3f}` / `{hi['w95_mean_2t']:+.3f}` / `{hi['win3_pct']}%` / `{hi['fast_stop_pct']}%`" if hi else "—"
            lines.append(
                f"| {pool_label} · {WIDE_MA20_FACTOR_CN[fname]} | {lo_s} | {md_s} | {hi_s} | "
                f"`{ft['spearman_with_r2']:+.4f}` / `{ft['p_low_tertile_hurt_env']:.4f}` / `{ft['p_high_tertile_lift_env']:.4f}` |"
            )

    lines += [
        "",
        "## 四、账本与防窥探声明",
        f"- `evolution_ledger.jsonl` 累计试次 `N_trials = {report['ledger']['cumulative_trials']}`｜核心冻结特征维数 = `{report['ledger']['core_feature_dim']}`",
        "- 历史评价严格截断 `<= 2024-12-31`，`0` 消耗 `OOT_2025` / `Vault_2026` 闭卷弹匣。",
    ]
    return "\n".join(lines) + "\n"


def run_wide_ma20_3gate_and_active_audit(
    *,
    archive_root: Path | str = "market-data/tq-pro-archive",
    mt4_sqlite: Path | str = "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
    fast_cache_npz: Path | str = DEFAULT_FAST_CACHE_NPZ,
    fsm11_cache_npz: Path | str = DEFAULT_FSM11_CACHE_NPZ,
    out_dir: Path | str = "runs/v60_phase3_sample_atlas",
    record_ledger: bool = False,
    n_boot: int = 2000,
) -> tuple[dict[str, Any], Path, Path]:
    """Run full 3-gate blind audit + active-portfolio increment test (<= 2024-12-31, 0 vault use)."""
    f1_res = verify_wide_ma20_factor_f1_invariance()

    fsm_cache = load_fsm11_dissector_cache(fast_cache_npz=fast_cache_npz, fsm11_cache_npz=fsm11_cache_npz)
    fc = fsm_cache.fast_cache
    dom = fc.dom_all15
    mt4 = fc.mt4

    # Target domestic 60m + 120m (exact active swing universe) and MT4 60m + 240m
    dom_tf_map = {tf: i for i, tf in enumerate(dom.timeframes)}
    dom_target = (dom.tf_idx == dom_tf_map["60m"]) | (dom.tf_idx == dom_tf_map["120m"])

    mt4_tf_map = {tf: i for i, tf in enumerate(mt4.timeframes)}
    mt4_target = (mt4.tf_idx == mt4_tf_map["60m"]) | (mt4.tf_idx == mt4_tf_map["240m"])

    dom_vals, dom_matched, dom_align = compute_wide_ma20_for_cached_domestic_pool(
        dom, archive_root, target_mask=dom_target
    )
    mt4_vals, mt4_matched, mt4_align = compute_wide_ma20_for_cached_mt4_pool(
        mt4, mt4_sqlite, target_mask=mt4_target
    )

    dom_ok = dom_target & dom_matched & np.all(np.isfinite(dom_vals), axis=1)
    mt4_ok = mt4_target & mt4_matched & np.all(np.isfinite(mt4_vals), axis=1)

    # Gate F2 & Gate F3 across domestic 60+120 real contracts and MT4 60+240
    dom_y_bin = (dom.trail3p_net_2t > 0.0).astype(np.int32)
    mt4_y_bin = (mt4.trail3p_net_2t > 0.0).astype(np.int32)
    fnames_18 = list(fc.scaler.feature_names)

    three_gate: dict[str, Any] = {}
    for fi, fname in enumerate(WIDE_MA20_FACTOR_NAMES):
        f2 = _compute_f2_redundancy(dom.z_18[dom_ok], dom_vals[dom_ok, fi], fnames_18)
        dom_oof = _compute_5fold_purged_oof_delta_auc(
            dom.close_ts[dom_ok], dom.z_18[dom_ok], dom_vals[dom_ok, fi], dom_y_bin[dom_ok]
        )
        mt4_oof = _compute_5fold_purged_oof_delta_auc(
            mt4.close_ts[mt4_ok], mt4.z_18[mt4_ok], mt4_vals[mt4_ok, fi], mt4_y_bin[mt4_ok]
        )
        dom_rho = float(spearmanr(dom_vals[dom_ok, fi], dom.trail3p_net_2t[dom_ok]).statistic)
        mt4_rho = float(spearmanr(mt4_vals[mt4_ok, fi], mt4.trail3p_net_2t[mt4_ok]).statistic)
        if not np.isfinite(dom_rho):
            dom_rho = 0.0
        if not np.isfinite(mt4_rho):
            mt4_rho = 0.0
        cross_consistent = bool((dom_rho * mt4_rho) > 0.0)
        f3_pass = bool(dom_oof["delta_auc"] >= 0.02 and cross_consistent and dom_rho > 0.0)
        verdict = "ACCEPT" if (f1_res[fname]["pass"] and f2["pass"] and f3_pass) else "REJECT"
        three_gate[fname] = {
            "f1": f1_res[fname],
            "f2": f2,
            "f3": {
                "dom_oof": dom_oof,
                "mt4_oof": mt4_oof,
                "dom_rho_r2": round(dom_rho, 4),
                "mt4_rho_r2": round(mt4_rho, 4),
                "cross_market_consistent": cross_consistent,
                "pass": f3_pass,
            },
            "verdict": verdict,
        }

    # Active seat increment evaluation (domestic 60m+120m + MT4 60m+240m)
    dom_bits = fsm_cache.dom_all15_mask
    mt4_bits = fsm_cache.mt4_mask

    def bit_mask(bits_arr: np.ndarray, bit_i: int) -> np.ndarray:
        return (bits_arr & (np.uint64(1) << np.uint64(bit_i))) != np.uint64(0)

    dom_f09 = bit_mask(dom_bits, _ACTIVE_SEAT_BITS["FSM_09_BO"])
    dom_f01 = bit_mask(dom_bits, _ACTIVE_SEAT_BITS["FSM_01"])
    dom_prec = bit_mask(dom_bits, _ACTIVE_SEAT_BITS["PRESET_C"])
    dom_prea = bit_mask(dom_bits, _ACTIVE_SEAT_BITS["PRESET_A"])
    dom_act3 = dom_f09 | dom_f01 | dom_prec

    domestic_seats: dict[str, Any] = {}
    for skey, smask in [
        ("Active3_Merged", dom_ok & dom_act3),
        ("FSM_09_BO", dom_ok & dom_f09),
        ("FSM_01", dom_ok & dom_f01),
        ("PRESET_C", dom_ok & dom_prec),
        ("PRESET_A", dom_ok & dom_prea),
        ("ALL_60_120", dom_ok),
    ]:
        domestic_seats[skey] = _evaluate_seat_increment(
            skey, dom, np.flatnonzero(smask), dom_vals, is_mt4=False, n_boot=n_boot
        )

    mt4_prec = bit_mask(mt4_bits, _ACTIVE_SEAT_BITS["PRESET_C"])
    mt4_seats: dict[str, Any] = {
        "MT4_PRESET_C_60_240": _evaluate_seat_increment(
            "MT4_PRESET_C_60_240", mt4, np.flatnonzero(mt4_ok & mt4_prec), mt4_vals, is_mt4=True, n_boot=n_boot
        ),
        "MT4_ALL_60_240": _evaluate_seat_increment(
            "MT4_ALL_60_240", mt4, np.flatnonzero(mt4_ok), mt4_vals, is_mt4=True, n_boot=n_boot
        ),
    }

    ledger_path = _resolve_repo_path("runs/evolution_ledger.jsonl")
    if record_ledger:
        for fname in WIDE_MA20_FACTOR_NAMES:
            g = three_gate[fname]
            append_evolution_ledger(
                ledger_path,
                formula_name=fname,
                cn_name=WIDE_MA20_FACTOR_CN[fname],
                seed_ids=[
                    "CZCE.OI_60m_2026-12-03_to_12-07",
                    "CZCE.OI_60m_2026-10-30_to_11-05",
                ],
                f1_pass=bool(g["f1"]["pass"]),
                f2_pass=bool(g["f2"]["pass"]),
                f2_max_rho=float(g["f2"]["max_abs_spearman"]),
                f2_vif=float(g["f2"]["vif"]),
                f3_pass=bool(g["f3"]["pass"]),
                f3_dom_contract_delta_auc=float(g["f3"]["dom_oof"]["delta_auc"]),
                f3_dom_effect_dir=float(g["f3"]["dom_rho_r2"]),
                f3_mt4_effect_dir=float(g["f3"]["mt4_rho_r2"]),
                f3_cross_market_consistent=bool(g["f3"]["cross_market_consistent"]),
                source_run="2026-12-09_wide_ma20_anti_overheat_active_audit",
            )

    lstats = read_evolution_ledger_stats(ledger_path)
    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "history_cutoff": "2024-12-31",
        "vault_consumed": 0,
        "alignment": {"domestic": dom_align, "mt4": mt4_align},
        "three_gate": three_gate,
        "domestic_seats": domestic_seats,
        "mt4_seats": mt4_seats,
        "ledger": {
            "path": str(ledger_path),
            "cumulative_trials": int(lstats.get("cumulative_trials", 0)),
            "core_feature_dim": int(lstats.get("core_feature_dim", 18)),
        },
    }

    out_root = _resolve_repo_path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    json_path = out_root / "wide_ma20_anti_overheat_active_audit.json"
    md_path = out_root / "wide_ma20_anti_overheat_active_audit.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_audit_report_md(report, Path("runs/v60_phase3_sample_atlas") / json_path.name), encoding="utf-8")
    return report, json_path, md_path


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run wide MA20 stability + MA60 anti-overheat 3-gate & active-seat audit")
    ap.add_argument("--archive-root", default="market-data/tq-pro-archive")
    ap.add_argument("--mt4-sqlite", default="market-data/curated/mt4/live-bars/closed_bars.sqlite3")
    ap.add_argument("--out-dir", default="runs/v60_phase3_sample_atlas")
    ap.add_argument("--n-boot", type=int, default=2000)
    ap.add_argument("--record-ledger", action="store_true")
    args = ap.parse_args(argv)

    rep, jp, mp = run_wide_ma20_3gate_and_active_audit(
        archive_root=args.archive_root,
        mt4_sqlite=args.mt4_sqlite,
        out_dir=args.out_dir,
        record_ledger=bool(args.record_ledger),
        n_boot=int(args.n_boot),
    )
    print(f"[DONE] json={jp}\n       md={mp}")
    for fname in WIDE_MA20_FACTOR_NAMES:
        g = rep["three_gate"][fname]
        print(
            f"  [{fname}] F1={g['f1']['pass']} F2={g['f2']['pass']}(rho={g['f2']['max_abs_spearman']},vif={g['f2']['vif']}) "
            f"F3={g['f3']['pass']}(dAUC={g['f3']['dom_oof']['delta_auc']:+.5f},dom_rho={g['f3']['dom_rho_r2']:+.4f},mt4_rho={g['f3']['mt4_rho_r2']:+.4f}) -> {g['verdict']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
