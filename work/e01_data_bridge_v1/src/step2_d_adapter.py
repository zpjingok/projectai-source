"""E01 Step 2 Plan B: Isolated D-Domain PyArrow Pushdown Adapter & Dual-Prewarm Loader.

Fixes ALL source hazards identified in Step 1 (HAZ_01, HAZ_02, HAZ_05):
- NEVER calls parity_replicator.load_pre2025_main_contract_segments, isolated_data.*,
  data_guard.load_tq_archive_series, or archive_audit._load_contract_bar_arrays.
- Enforces D-domain 10-symbol whitelist BEFORE path resolution (rejects T5 & SHFE.au/ag).
- Enforces strict D right-open ceiling < 1704067200 Shanghai (< 1704038400 UTC sec / ns).
- Infers raw_tq datetime unit purely from Parquet footer statistics.min (ZERO read_row_group(0)!).
- Pushes predicate directly into PyArrow pd.read_parquet(..., filters=...) BEFORE materializing rows.
- Asserts post-aggregation / clamped close_ts < 1704067200 (handles 2023-12-29 Friday night bar).
- Physically separates STRICT_SINGLE_CONTRACT_OWN_BARS vs LEGACY_RATIO_ANCHORED_PREWARM (360 bars)
  and runs validate_prewarm_eval_mask on both.
- Logs every read to data_access_log_step2.jsonl.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from e08_backtest.core_v1.timeline import TF_SECONDS
from quant_lib.self_learner.archive_audit import (
    _parse_date_wall_end_excl,
    _parse_date_wall_start,
    _prepend_ratio_anchored_index_warmup,
    load_cont_quote_segments,
    resolve_contract_dir,
)
from quant_lib.self_learner.data_guard import (
    OHLCVSeries,
    SESSION_BAR_TFS,
    SHANGHAI_UTC_OFFSET_SEC,
    aggregate_1m_df_to_session_bars,
    aggregate_intraday_df_to_session_bars,
    archive_symbol_dir_name,
    build_ohlc_series_from_arrays,
    clamp_session_close_ts,
    get_or_build_cost_spec,
    load_cost_specs,
)

from e01_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_NS,
    D_CUTOFF_UTC_SEC,
    E01BoundaryError,
    ForbiddenCutoffError,
    assert_d_allowed_symbol,
    assert_d_cutoff_shanghai,
    validate_prewarm_eval_mask,
)


@dataclass
class DualPrewarmSegmentPair:
    """Physically separated STRICT own-bar vs LEGACY ratio-anchored prewarm segment pair."""

    symbol: str
    contract_id: str
    timeframe: str
    dom_start_date: str
    dom_end_date: str
    segment_key: str
    contract_dir_name: str
    synth_source: str
    strict_series: OHLCVSeries
    legacy_series: OHLCVSeries
    n_index_warmup_prepended: int
    n_own_pre_main_bars: int
    n_eval_bars: int
    n_post_main_bars: int
    n_year_end_cross24_bars_dropped: int
    sub_series: Optional[OHLCVSeries]
    strict_eval_mask_audit: Dict[str, Any]
    legacy_eval_mask_audit: Dict[str, Any]


def _append_access_log(access_log_path: Optional[Path], row: Dict[str, Any]) -> None:
    if access_log_path is None:
        return
    access_log_path.parent.mkdir(parents=True, exist_ok=True)
    with access_log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")


def _rel_or_name(p: Path, repo_root: Optional[Path]) -> str:
    if repo_root is not None:
        try:
            return str(p.resolve().relative_to(repo_root.resolve())).replace("\\", "/")
        except ValueError:
            pass
    return p.name


def enforce_d_ceiling_shanghai(cutoff_shanghai: int, context: str = "d_adapter") -> int:
    c = int(cutoff_shanghai)
    if c > D_CUTOFF_SHANGHAI_SEC:
        raise ForbiddenCutoffError(
            "CUTOFF_EXCEEDS_D_2024_CEILING",
            f"[{context}] Requested cutoff_shanghai={c} exceeds D ceiling {D_CUTOFF_SHANGHAI_SEC} (2024-01-01 00:00:00).",
            {"requested": c, "d_ceiling": D_CUTOFF_SHANGHAI_SEC},
        )
    return c


def infer_datetime_unit_from_footer_only(pq_path: Path, col_name: str = "datetime") -> Tuple[str, int, int]:
    """Infer timestamp scale strictly from Parquet footer statistics (ZERO read_row_group(0)!).

    Returns `(unit_name, divisor_to_utc_sec, num_rows_footer)`.
    """
    pf = pq.ParquetFile(pq_path)
    md = pf.metadata
    num_rows = int(md.num_rows)
    if num_rows == 0 or md.num_row_groups == 0:
        return "EMPTY", 1, 0
    names = list(pf.schema_arrow.names)
    if col_name not in names:
        raise E01BoundaryError("MISSING_DATETIME_COL", f"{pq_path.name} missing column {col_name}")
    col_idx = names.index(col_name)
    st = md.row_group(0).column(col_idx).statistics
    if st is None or not st.has_min_max or st.min is None:
        raise E01BoundaryError("MISSING_FOOTER_STATS", f"{pq_path.name} lacks footer statistics on {col_name}")
    min_val = int(st.min)
    if abs(min_val) >= 10**15:
        return "TRUE_UTC_NANOSECONDS_INT64", 1_000_000_000, num_rows
    if abs(min_val) >= 10**12:
        return "TRUE_UTC_MICROSECONDS_INT64", 1_000_000, num_rows
    if abs(min_val) >= 10**10:
        return "TRUE_UTC_MILLISECONDS_INT64", 1_000, num_rows
    return "UTC_SECONDS_INT64", 1, num_rows


def read_raw_tq_parquet_d_pushdown(
    pq_path: Path,
    symbol: str,
    *,
    cutoff_shanghai: int = D_CUTOFF_SHANGHAI_SEC,
    columns: Sequence[str] = ("datetime", "open", "high", "low", "close"),
    access_log_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
    module: str = "step2_d_adapter:raw_tq",
) -> pd.DataFrame:
    """Read raw_tq contract parquet with pre-load symbol lock, footer-only unit inference,
    and PyArrow predicate pushdown strictly `< 1704038400` UTC!
    """
    code = assert_d_allowed_symbol(symbol, context=module)
    cut_sh = enforce_d_ceiling_shanghai(cutoff_shanghai, context=module)
    cut_utc = cut_sh - SHANGHAI_UTC_OFFSET_SEC

    unit_name, div, footer_rows = infer_datetime_unit_from_footer_only(pq_path, col_name="datetime")
    if footer_rows == 0:
        return pd.DataFrame(columns=list(columns))

    cut_raw = int(cut_utc) * int(div)
    flt = [("datetime", "<", cut_raw)]
    df = pd.read_parquet(pq_path, columns=list(columns), filters=flt)

    if not df.empty:
        max_raw = int(df["datetime"].max())
        if max_raw >= cut_raw:
            raise ForbiddenCutoffError(
                "PUSHDOWN_RAW_TQ_CUTOFF_BREACH",
                f"[{module}] max datetime={max_raw} >= cut_raw={cut_raw} in {pq_path.name}",
            )
        max_open_sh = int(max_raw // div) + SHANGHAI_UTC_OFFSET_SEC
        assert_d_cutoff_shanghai(max_open_sh, field_name="max_open_ts_shanghai", context=module)
    else:
        max_open_sh = -1

    _append_access_log(
        access_log_path,
        {
            "step": "STEP_2",
            "module": module,
            "symbol": code,
            "source_path": _rel_or_name(pq_path, repo_root),
            "operation_mode": "PYARROW_FOOTER_UNIT_AND_PUSHDOWN_RAW_TQ_D_ONLY",
            "inferred_ts_encoding": unit_name,
            "used_read_row_group_0": False,
            "pushdown_predicate": str(flt),
            "footer_total_rows": int(footer_rows),
            "rows_materialized": int(len(df)),
            "post_2023_rows_materialized": 0,
            "max_open_ts_shanghai": int(max_open_sh),
            "cutoff_enforced_shanghai": int(cut_sh),
        },
    )
    return df


def read_session_bars_index_d_pushdown(
    archive_root: Path,
    symbol: str,
    timeframe: str,
    *,
    cutoff_shanghai: int = D_CUTOFF_SHANGHAI_SEC,
    cost_specs: Optional[Dict[str, Any]] = None,
    access_log_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
    module: str = "step2_d_adapter:session_bars_index",
) -> OHLCVSeries:
    """Read D-only `session_bars/futures_index/<SYM>/<TF>.parquet` strictly with PyArrow pushdown
    `close_ts < 1704038400` (UTC sec) -> Shanghai wall sec `< 1704067200`.
    """
    code = assert_d_allowed_symbol(symbol, context=module)
    cut_sh = enforce_d_ceiling_shanghai(cutoff_shanghai, context=module)
    cut_utc = cut_sh - SHANGHAI_UTC_OFFSET_SEC
    if timeframe not in SESSION_BAR_TFS:
        raise E01BoundaryError("UNSUPPORTED_SESSION_BAR_TF", f"Expected one of {sorted(SESSION_BAR_TFS)}, got {timeframe}")

    dir_name = archive_symbol_dir_name(code)
    pq_path = Path(archive_root) / "session_bars" / "futures_index" / dir_name / f"{timeframe}.parquet"
    if not pq_path.is_file():
        raise FileNotFoundError(f"session_bars parquet not found: {pq_path}")

    pf = pq.ParquetFile(pq_path)
    footer_rows = int(pf.metadata.num_rows)
    flt = [("close_ts", "<", int(cut_utc))]
    df = pd.read_parquet(
        pq_path,
        columns=["open_ts", "close_ts", "open", "high", "low", "close"],
        filters=flt,
    )
    if df.empty:
        raise E01BoundaryError("EMPTY_INDEX_AFTER_D_PUSHDOWN", f"No pre-2024 index bars in {pq_path.name}")

    o_ts = df["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    c_ts = df["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)

    order = np.argsort(o_ts, kind="mergesort")
    o_ts, c_ts, o, h, l, c = o_ts[order], c_ts[order], o[order], h[order], l[order], c[order]
    valid = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h > 0) & (l > 0) & (c > 0)
    o_ts, c_ts, o, h, l, c = o_ts[valid], c_ts[valid], o[valid], h[valid], l[valid], c[valid]
    if o_ts.size > 1:
        keep_u = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
        o_ts, c_ts, o, h, l, c = o_ts[keep_u], c_ts[keep_u], o[keep_u], h[keep_u], l[keep_u], c[keep_u]

    max_close_sh = int(c_ts.max())
    assert_d_cutoff_shanghai(max_close_sh, field_name="index_max_close_ts_shanghai", context=module)

    specs = cost_specs if cost_specs is not None else load_cost_specs()
    spec = get_or_build_cost_spec(code, cost_specs=specs)

    _append_access_log(
        access_log_path,
        {
            "step": "STEP_2",
            "module": module,
            "symbol": code,
            "source_path": _rel_or_name(pq_path, repo_root),
            "operation_mode": "PYARROW_PUSHDOWN_SESSION_BARS_INDEX_D_ONLY",
            "used_read_row_group_0": False,
            "pushdown_predicate": str(flt),
            "footer_total_rows": int(footer_rows),
            "rows_materialized": int(o_ts.size),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(max_close_sh),
            "cutoff_enforced_shanghai": int(cut_sh),
        },
    )

    return build_ohlc_series_from_arrays(
        symbol=f"KQ.i@{code}",
        timeframe=timeframe,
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


def _load_d_contract_bars_pushdown(
    contract_dir: Path,
    symbol: str,
    timeframe: str,
    *,
    cutoff_shanghai: int = D_CUTOFF_SHANGHAI_SEC,
    access_log_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
    module: str = "step2_d_adapter:contract",
) -> Tuple[np.ndarray, Optional[np.ndarray], np.ndarray, np.ndarray, np.ndarray, np.ndarray, str]:
    """Load contract bar arrays with strict D-domain pushdown (replaces _load_contract_bar_arrays)."""
    code = assert_d_allowed_symbol(symbol, context=module)
    cut_sh = enforce_d_ceiling_shanghai(cutoff_shanghai, context=module)

    use_session = timeframe in SESSION_BAR_TFS
    if use_session:
        tf_min = int(timeframe[:-1])
        f_1m = contract_dir / "1m.parquet"
        if f_1m.is_file():
            df_1m = read_raw_tq_parquet_d_pushdown(
                f_1m, code, cutoff_shanghai=cut_sh, access_log_path=access_log_path, repo_root=repo_root, module=f"{module}:1m_to_{timeframe}"
            )
            if not df_1m.empty:
                agg = aggregate_1m_df_to_session_bars(df_1m, tf_min)
                if not agg.empty:
                    o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    return (
                        o_ts,
                        c_ts,
                        agg["open"].to_numpy(dtype=np.float64),
                        agg["high"].to_numpy(dtype=np.float64),
                        agg["low"].to_numpy(dtype=np.float64),
                        agg["close"].to_numpy(dtype=np.float64),
                        "1m",
                    )
        f_5m = contract_dir / "5m.parquet"
        if tf_min > 5 and (tf_min % 5 == 0) and f_5m.is_file():
            df_5m = read_raw_tq_parquet_d_pushdown(
                f_5m, code, cutoff_shanghai=cut_sh, access_log_path=access_log_path, repo_root=repo_root, module=f"{module}:5m_to_{timeframe}"
            )
            if not df_5m.empty:
                agg5 = aggregate_intraday_df_to_session_bars(df_5m, tf_min, sub_minutes=5)
                if not agg5.empty:
                    o_ts = agg5["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    c_ts = agg5["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    return (
                        o_ts,
                        c_ts,
                        agg5["open"].to_numpy(dtype=np.float64),
                        agg5["high"].to_numpy(dtype=np.float64),
                        agg5["low"].to_numpy(dtype=np.float64),
                        agg5["close"].to_numpy(dtype=np.float64),
                        "5m",
                    )

    f_tf = contract_dir / f"{timeframe}.parquet"
    if not f_tf.is_file():
        raise FileNotFoundError(f"Contract parquet missing: {f_tf}")
    df = read_raw_tq_parquet_d_pushdown(
        f_tf, code, cutoff_shanghai=cut_sh, access_log_path=access_log_path, repo_root=repo_root, module=f"{module}:{timeframe}"
    )
    if df.empty:
        raise E01BoundaryError("EMPTY_CONTRACT_AFTER_D_PUSHDOWN", f"Empty pre-2024 contract parquet: {f_tf.name}")
    dt_v = df["datetime"].to_numpy(dtype=np.int64)
    o_ts = (dt_v // 1_000_000_000 if abs(int(dt_v[0])) >= 10**15 else dt_v) + SHANGHAI_UTC_OFFSET_SEC
    order = np.argsort(o_ts, kind="mergesort")
    o_ts = o_ts[order]
    o = df["open"].to_numpy(dtype=np.float64)[order]
    h = df["high"].to_numpy(dtype=np.float64)[order]
    l = df["low"].to_numpy(dtype=np.float64)[order]
    c = df["close"].to_numpy(dtype=np.float64)[order]
    if o_ts.size > 1:
        keep_u = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
        o_ts, o, h, l, c = o_ts[keep_u], o[keep_u], h[keep_u], l[keep_u], c[keep_u]
    return o_ts, None, o, h, l, c, ""


def load_dual_prewarm_single_segment(
    archive_root: Path,
    symbol: str,
    timeframe: str,
    contract_id: str,
    dom_start_date: str,
    dom_end_date: str,
    *,
    cutoff_shanghai: int = D_CUTOFF_SHANGHAI_SEC,
    warmup_target_bars: int = 360,
    load_subbar: bool = True,
    cost_specs: Optional[Dict[str, Any]] = None,
    access_log_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
) -> DualPrewarmSegmentPair:
    """Load ONE pre-2024 real main-contract segment into TWO physically separated tables:
      1) STRICT_SINGLE_CONTRACT_OWN_BARS (zero index prewarm)
      2) LEGACY_RATIO_ANCHORED_PREWARM (360-bar index prewarm strictly < contract bar 0, eval_window_mask=False)
    Plus the same contract's 5m subbars strictly < 1704067200.
    """
    code = assert_d_allowed_symbol(symbol, context="dual_prewarm_segment")
    cut_sh = enforce_d_ceiling_shanghai(cutoff_shanghai, context="dual_prewarm_segment")
    if str(dom_end_date)[:10] > "2023-12-31":
        raise ForbiddenCutoffError(
            "POST_2023_DOM_END_DATE",
            f"dom_end_date={dom_end_date} exceeds 2023-12-31 D ceiling.",
        )

    specs = cost_specs if cost_specs is not None else load_cost_specs()
    spec = get_or_build_cost_spec(code, cost_specs=specs)

    contracts_sym_root = Path(archive_root) / "raw_tq" / "futures_contracts" / code.replace(".", "_")
    cdir = resolve_contract_dir(contracts_sym_root, contract_id, dom_start_date, dom_end_date)
    if cdir is None:
        raise FileNotFoundError(f"Could not resolve contract dir for {contract_id} [{dom_start_date}..{dom_end_date}]")

    tf_sec = int(TF_SECONDS[timeframe])
    o_ts, c_ts, o, h, l, c, synth_src = _load_d_contract_bars_pushdown(
        cdir, code, timeframe, cutoff_shanghai=cut_sh, access_log_path=access_log_path, repo_root=repo_root
    )
    if c_ts is None:
        c_ts = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=False)

    # HAZ_05 secondary close_ts guard (catches 2023-12-29 Friday night bars closing >= 2024-01-01)
    keep_d = c_ts < cut_sh
    n_dropped_cross24 = int((~keep_d).sum())
    o_ts, c_ts = o_ts[keep_d], c_ts[keep_d]
    o, h, l, c = o[keep_d], h[keep_d], l[keep_d], c[keep_d]
    assert_d_cutoff_shanghai(int(c_ts.max()), field_name="contract_close_ts", context="dual_prewarm_segment")

    dom_start_ts = _parse_date_wall_start(dom_start_date)
    dom_end_excl = min(_parse_date_wall_end_excl(dom_end_date), cut_sh)
    ew_mask = (o_ts >= dom_start_ts) & (o_ts < dom_end_excl)
    ev_pos_strict = np.where(ew_mask)[0]
    if ev_pos_strict.size == 0:
        raise E01BoundaryError("EMPTY_EVAL_WINDOW", f"No eval bars in [{dom_start_date}, {dom_end_date}] for {contract_id}")

    # Table 1: STRICT_SINGLE_CONTRACT_OWN_BARS
    strict_ser = build_ohlc_series_from_arrays(
        symbol=contract_id,
        timeframe=timeframe,
        open_ts=o_ts,
        open_p=o,
        high_p=h,
        low_p=l,
        close_p=c,
        cost_spec=spec,
        close_ts=c_ts,
        is_24x7=False,
        has_price_limits=True,
        eval_window_mask=ew_mask,
    )
    strict_mask_audit = validate_prewarm_eval_mask(
        strict_ser.eval_window_mask.tolist(),
        contract_first_real_bar_idx=0,
        prewarm_mode="STRICT_SINGLE_CONTRACT_OWN_BARS",
    )

    # Table 2: LEGACY_RATIO_ANCHORED_PREWARM (strictly < 1704038400 index pushdown)
    idx_ser = read_session_bars_index_d_pushdown(
        archive_root,
        code,
        timeframe,
        cutoff_shanghai=cut_sh,
        cost_specs=specs,
        access_log_path=access_log_path,
        repo_root=repo_root,
        module="step2_d_adapter:legacy_prewarm_index",
    )
    legacy_ser, n_prep = _prepend_ratio_anchored_index_warmup(
        strict_ser, idx_ser, target_pre_bars=int(warmup_target_bars)
    )
    assert_d_cutoff_shanghai(int(legacy_ser.close_ts.max()), field_name="legacy_close_ts", context="dual_prewarm_segment")
    legacy_mask_audit = validate_prewarm_eval_mask(
        legacy_ser.eval_window_mask.tolist(),
        contract_first_real_bar_idx=int(n_prep),
        prewarm_mode="LEGACY_RATIO_ANCHORED_PREWARM",
    )

    # Subbars (5m for 60m)
    sub_ser: Optional[OHLCVSeries] = None
    if load_subbar:
        sub_tf = "1m" if timeframe == "5m" else "5m"
        sub_tf_sec = int(TF_SECONDS[sub_tf])
        if (cdir / f"{sub_tf}.parquet").is_file():
            so_ts, sc_ts, so, sh, sl_a, sc, _ = _load_d_contract_bars_pushdown(
                cdir,
                code,
                sub_tf,
                cutoff_shanghai=cut_sh,
                access_log_path=access_log_path,
                repo_root=repo_root,
                module="step2_d_adapter:subbar",
            )
            if sc_ts is None:
                sc_ts = clamp_session_close_ts(so_ts, sub_tf_sec, code, is_24x7=False)
            k_sub = sc_ts < cut_sh
            so_ts, sc_ts = so_ts[k_sub], sc_ts[k_sub]
            so, sh, sl_a, sc = so[k_sub], sh[k_sub], sl_a[k_sub], sc[k_sub]
            if so_ts.size > 0:
                assert_d_cutoff_shanghai(int(sc_ts.max()), field_name="subbar_close_ts", context="dual_prewarm_segment")
                sub_ser = build_ohlc_series_from_arrays(
                    symbol=contract_id,
                    timeframe=sub_tf,
                    open_ts=so_ts,
                    open_p=so,
                    high_p=sh,
                    low_p=sl_a,
                    close_p=sc,
                    cost_spec=spec,
                    close_ts=sc_ts,
                    is_24x7=False,
                    has_price_limits=True,
                )

    return DualPrewarmSegmentPair(
        symbol=code,
        contract_id=str(contract_id),
        timeframe=str(timeframe),
        dom_start_date=str(dom_start_date),
        dom_end_date=str(dom_end_date),
        segment_key=f"{contract_id}|{dom_start_date}|{dom_end_date}",
        contract_dir_name=cdir.name,
        synth_source=str(synth_src),
        strict_series=strict_ser,
        legacy_series=legacy_ser,
        n_index_warmup_prepended=int(n_prep),
        n_own_pre_main_bars=int(ev_pos_strict[0]),
        n_eval_bars=int(ev_pos_strict.size),
        n_post_main_bars=int(strict_ser.n - 1 - int(ev_pos_strict[-1])),
        n_year_end_cross24_bars_dropped=n_dropped_cross24,
        sub_series=sub_ser,
        strict_eval_mask_audit=strict_mask_audit,
        legacy_eval_mask_audit=legacy_mask_audit,
    )
