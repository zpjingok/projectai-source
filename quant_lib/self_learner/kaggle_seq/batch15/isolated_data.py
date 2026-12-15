"""Isolated zero-leakage Parquet-predicate-pushdown data adapters for Batch 1.5.

Enforces ALL Section 2.3 data locks BEFORE materializing any rows from disk:
1. Transfer symbols {'CFFEX.IM', 'CZCE.SH', 'GFEX.lc', 'SHFE.ao', 'SHFE.br'} rejected BEFORE path resolution.
2. 2025 OOT / 2026 Vault rows NEVER materialized: PyArrow row-group/predicate filters pushed into pd.read_parquet().
3. <=2019 pretraining/diagnostic reads push close_ts < 1577836800 directly into pd.read_parquet().
4. Never calls legacy full-table readers (load_tq_archive_series / _load_contract_bar_arrays) on unguarded parquets.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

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
    normalize_code,
    resolve_tq_archive_parquet_path,
)
from quant_lib.self_learner.legacy_distill.parity_replicator import (
    MainContractSegment,
    _series_to_bar_dicts,
)
from quant_lib.self_learner.phase3_atlas.atlas_history_audit import _calibrate_subbar_break_profile

from .common import BATCH1_OUT, ROOT, record_data_access

TRANSFER_SYMBOLS: frozenset[str] = frozenset({
    "CFFEX.IM",
    "CZCE.SH",
    "GFEX.lc",
    "SHFE.ao",
    "SHFE.br",
})

GOLD_SILVER_SYMBOLS: frozenset[str] = frozenset({
    "SHFE.au",
    "SHFE.ag",
})

# CONSTITUTIONAL_ALL_15 minus TRANSFER_SYMBOLS (exact 10 allowed domestic main-contract symbols for W2)
DOMESTIC_ALLOWED_10: tuple[str, ...] = (
    "CZCE.OI",
    "CZCE.SA",
    "DCE.jm",
    "DCE.lh",
    "DCE.p",
    "INE.sc",
    "SHFE.ni",
    "SHFE.ru",
    "SHFE.sn",
    "SHFE.sp",
)

CUTOFF_2020_SHANGHAI = 1577836800  # 2020-01-01 00:00:00 Shanghai wall clock
CUTOFF_2024_SHANGHAI = 1704067200  # 2024-01-01 00:00:00 Shanghai wall clock
CUTOFF_2025_SHANGHAI = 1735689600  # 2025-01-01 00:00:00 Shanghai wall clock
CUTOFF_2025_UTC = CUTOFF_2025_SHANGHAI - SHANGHAI_UTC_OFFSET_SEC  # 1735660800
CUTOFF_2025_UTC_NS = CUTOFF_2025_UTC * 1_000_000_000

DEFAULT_ARCHIVE_ROOT = ROOT / "market-data" / "tq-pro-archive"
EVENT_PKG_DIR = ROOT / "runs" / "kaggle_batch0_20261212" / "package"
EVENT_LIB_PATH = ROOT / "runs" / "kaggle_foundation_v1" / "event_library.parquet"


class Batch15DataBoundaryError(RuntimeError):
    """Raised on any attempted access to 2025/2026, transfer symbols, or unapproved domain."""


def extract_canonical_symbol(raw_symbol: str) -> str:
    """Normalize contract or symbol string (e.g. 'tianqin:KQ.i@CZCE.SH', 'CZCE.SH701', 'SHFE.ao') to EXCH.sym."""
    s = str(raw_symbol or "").strip()
    if s.startswith("tianqin:"):
        s = s[len("tianqin:"):]
    if s.startswith("KQ.i@") or s.startswith("KQ.m@"):
        s = s[5:]
    # Strip trailing contract month digits (e.g. CZCE.SH701 -> CZCE.SH, SHFE.rb2405 -> SHFE.rb)
    if "." in s:
        exch, prod = s.split(".", 1)
        prod_clean = prod.rstrip("0123456789")
        if prod_clean:
            return f"{exch}.{prod_clean}"
    return normalize_code(s)


def assert_allowed_symbol(symbol: str, *, forbid_gold_silver: bool = False, context: str = "") -> str:
    """Reject transfer symbols (and optionally au/ag) BEFORE any file path resolution or I/O."""
    canon = extract_canonical_symbol(symbol)
    if canon in TRANSFER_SYMBOLS:
        raise Batch15DataBoundaryError(
            f"[{context}] Transfer symbol access blocked: {symbol!r} -> {canon!r}"
        )
    if forbid_gold_silver and canon in GOLD_SILVER_SYMBOLS:
        raise Batch15DataBoundaryError(
            f"[{context}] Gold/silver excluded from domestic pool: {symbol!r} -> {canon!r}"
        )
    return canon


def assert_pre2025_date_str(end_date: str, *, context: str = "") -> None:
    if str(end_date).strip()[:10] > "2024-12-31":
        raise Batch15DataBoundaryError(
            f"[{context}] Post-2024 end_date blocked: {end_date!r} > '2024-12-31'"
        )


def assert_pre2020_cutoff(ts_cutoff: int, *, context: str = "") -> None:
    if int(ts_cutoff) > CUTOFF_2020_SHANGHAI:
        raise Batch15DataBoundaryError(
            f"[{context}] Cutoff {ts_cutoff} exceeds <=2019 pretrain/diagnostic boundary ({CUTOFF_2020_SHANGHAI})"
        )


def read_package_parquet_guarded(
    path: Path | str,
    *,
    cutoff_shanghai: int,
    module: str,
    expected_symbol: str | None = None,
    log_access: bool = True,
) -> pd.DataFrame:
    """Read package parquet (Shanghai wall-clock close_ts) with PyArrow predicate pushdown BEFORE materializing."""
    if int(cutoff_shanghai) > CUTOFF_2025_SHANGHAI:
        raise Batch15DataBoundaryError(f"[{module}] Cutoff {cutoff_shanghai} exceeds 2025-01-01 hard lock")
    p = Path(path)
    # Infer symbol from filename prefix before touching file
    stem_parts = p.stem.split("_")
    if len(stem_parts) >= 2:
        inferred = f"{stem_parts[0]}.{stem_parts[1]}"
        assert_allowed_symbol(inferred, context=f"{module}:filename:{p.name}")
    if expected_symbol is not None:
        assert_allowed_symbol(expected_symbol, context=f"{module}:expected")

    schema_names = pq.read_schema(p).names
    cols = ["open_ts", "close_ts", "open", "high", "low", "close", "symbol", "timeframe"]
    if "eval_mask" in schema_names:
        cols.append("eval_mask")
    if "available_at" in schema_names:
        cols.append("available_at")
    if "member_days" in schema_names:
        cols.append("member_days")

    filters = [("close_ts", "<", int(cutoff_shanghai))]
    if "available_at" in schema_names:
        filters.append(("available_at", "<", int(cutoff_shanghai)))

    df = pd.read_parquet(p, columns=cols, filters=filters).reset_index(drop=True)
    if df.empty:
        return df

    syms = sorted(set(df["symbol"].astype(str)))
    for s in syms:
        assert_allowed_symbol(s, context=f"{module}:rows:{p.name}")
    if "available_at" not in df.columns:
        df["available_at"] = df["close_ts"]
    max_close = int(df["close_ts"].max())
    max_avail = int(df["available_at"].max())
    if max_close >= int(cutoff_shanghai) or max_avail >= int(cutoff_shanghai):
        raise Batch15DataBoundaryError(
            f"[{module}] Row boundary leak in {p.name}: max_close={max_close}, max_avail={max_avail}, cutoff={cutoff_shanghai}"
        )
    if not (df["available_at"] >= df["close_ts"]).all():
        raise Batch15DataBoundaryError(f"[{module}] available_at < close_ts in {p.name}")

    if log_access:
        record_data_access(
            module=module,
            source=str(p.relative_to(ROOT)) if ROOT in p.resolve().parents else str(p),
            symbols=syms,
            max_ts=max(max_close, max_avail),
            cutoff_enforced=f"shanghai_ts<{cutoff_shanghai}",
            pushdown_filter=str(filters),
            rows_read=len(df),
        )
    return df


def read_event_library_guarded(*, module: str) -> pd.DataFrame:
    """Read frozen event library strictly enforcing < 2025 and zero transfer symbols via pushdown."""
    filters = [
        ("decision_ts", "<", CUTOFF_2025_SHANGHAI),
        ("available_at", "<", CUTOFF_2025_SHANGHAI),
    ]
    ev = pd.read_parquet(EVENT_LIB_PATH, filters=filters)
    syms = sorted(set(ev["symbol"].astype(str)))
    for s in syms:
        assert_allowed_symbol(s, context=f"{module}:event_library")
    if (ev["decision_ts"] >= CUTOFF_2025_SHANGHAI).any():
        raise Batch15DataBoundaryError(f"[{module}] Post-2024 decision_ts in event_library")
    if (ev["outcome_end_ts"].dropna() >= CUTOFF_2025_SHANGHAI).any():
        raise Batch15DataBoundaryError(f"[{module}] Post-2024 outcome_end_ts in event_library")
    record_data_access(
        module=module,
        source=str(EVENT_LIB_PATH.relative_to(ROOT)),
        symbols=syms,
        max_ts=int(ev["decision_ts"].max()),
        cutoff_enforced=f"shanghai_ts<{CUTOFF_2025_SHANGHAI}",
        pushdown_filter=str(filters),
        rows_read=len(ev),
    )
    return ev


def load_private_r4_mapping_guarded(*, module: str) -> dict[str, dict[str, str]]:
    """Read r4 private local mapping for <=2019/<=2021 local-only NPZ metadata, rejecting any transfer symbol."""
    p = BATCH1_OUT / "private_local_r4" / "sensitive_mapping.json"
    entries = json.loads(p.read_text(encoding="utf-8"))["entries"]
    meta: dict[str, dict[str, str]] = {}
    for npz_name, info in entries.items():
        sym = assert_allowed_symbol(info["symbol"], context=f"{module}:r4_mapping")
        tf = Path(info["source"]).stem.rsplit("_", 1)[-1]
        meta[npz_name] = {
            "symbol": sym,
            "timeframe": tf,
            "sym_tf": f"{sym}|{tf}",
            "source": str(info["source"]),
        }
    return meta


def _datetime_filter_ns(cutoff_shanghai: int) -> tuple[int, list[tuple[str, str, int]]]:
    cutoff_utc = int(cutoff_shanghai) - SHANGHAI_UTC_OFFSET_SEC
    return cutoff_utc, [("datetime", "<", cutoff_utc * 1_000_000_000)]


def _read_raw_tq_parquet_pushdown(
    pq_path: Path,
    *,
    cutoff_shanghai: int,
    columns: Sequence[str] = ("datetime", "open", "high", "low", "close"),
) -> pd.DataFrame:
    """Read raw_tq parquet with PyArrow pushdown filter on UTC-ns datetime BEFORE materializing rows."""
    if int(cutoff_shanghai) > CUTOFF_2025_SHANGHAI:
        raise Batch15DataBoundaryError(f"Post-2024 cutoff blocked: {cutoff_shanghai}")
    cutoff_utc, flt = _datetime_filter_ns(cutoff_shanghai)
    # Inspect datetime scale from schema/first row group safely; tq-pro-archive raw_tq is always int64 UTC ns
    pf = pq.ParquetFile(pq_path)
    if pf.metadata.num_rows == 0:
        return pd.DataFrame(columns=list(columns))
    rg0 = pf.read_row_group(0, columns=["datetime"])
    first_dt = int(rg0["datetime"][0].as_py())
    if abs(first_dt) >= 10**15:
        flt = [("datetime", "<", cutoff_utc * 1_000_000_000)]
    elif abs(first_dt) >= 10**12:
        flt = [("datetime", "<", cutoff_utc * 1_000_000)]
    elif abs(first_dt) >= 10**10:
        flt = [("datetime", "<", cutoff_utc * 1_000)]
    else:
        flt = [("datetime", "<", cutoff_utc)]
    return pd.read_parquet(pq_path, columns=list(columns), filters=flt)


def _load_isolated_contract_bar_arrays(
    contract_dir: Path,
    timeframe: str,
    code: str,
    *,
    cutoff_shanghai: int,
) -> tuple[np.ndarray, np.ndarray | None, np.ndarray, np.ndarray, np.ndarray, np.ndarray, str]:
    """Isolated pushdown contract bar loader: ZERO >=2025 rows ever materialized."""
    use_session = timeframe in SESSION_BAR_TFS
    if use_session:
        tf_min = int(timeframe[:-1])
        f_1m = contract_dir / "1m.parquet"
        if f_1m.is_file():
            df_1m = _read_raw_tq_parquet_pushdown(f_1m, cutoff_shanghai=cutoff_shanghai)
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
            df_5m = _read_raw_tq_parquet_pushdown(f_5m, cutoff_shanghai=cutoff_shanghai)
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
        f_15m = contract_dir / "15m.parquet"
        if tf_min >= 15 and (tf_min % 15 == 0) and f_15m.is_file():
            df_15m = _read_raw_tq_parquet_pushdown(f_15m, cutoff_shanghai=cutoff_shanghai)
            if not df_15m.empty:
                agg15 = aggregate_intraday_df_to_session_bars(df_15m, tf_min, sub_minutes=15)
                if not agg15.empty:
                    o_ts = agg15["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    c_ts = agg15["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    return (
                        o_ts,
                        c_ts,
                        agg15["open"].to_numpy(dtype=np.float64),
                        agg15["high"].to_numpy(dtype=np.float64),
                        agg15["low"].to_numpy(dtype=np.float64),
                        agg15["close"].to_numpy(dtype=np.float64),
                        "15m",
                    )

    f_tf = contract_dir / f"{timeframe}.parquet"
    if not f_tf.is_file():
        raise FileNotFoundError(f"Contract parquet missing for {contract_dir.name} {timeframe}")
    df = _read_raw_tq_parquet_pushdown(f_tf, cutoff_shanghai=cutoff_shanghai)
    if df.empty:
        raise ValueError(f"Empty pre-cutoff contract parquet: {f_tf}")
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


def load_isolated_pre2025_index_series(
    symbol: str,
    timeframe: str,
    *,
    start_date: str = "2015-01-01",
    end_date: str = "2024-12-31",
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    cost_specs: dict[str, Any] | None = None,
    module: str = "w2_isolated_index",
    log_access: bool = False,
) -> tuple[OHLCVSeries, list[dict[str, Any]]]:
    """Isolated pushdown loader for domestic index bars strictly <= 2024-12-31 (ZERO >=2025 rows read)."""
    assert_pre2025_date_str(end_date, context=module)
    code = assert_allowed_symbol(symbol, forbid_gold_silver=True, context=module)
    specs = cost_specs if cost_specs is not None else load_cost_specs()
    spec = get_or_build_cost_spec(code, cost_specs=specs)

    cutoff_shanghai = min(_parse_date_wall_end_excl(end_date), CUTOFF_2025_SHANGHAI)
    cutoff_utc = cutoff_shanghai - SHANGHAI_UTC_OFFSET_SEC
    pq_path, is_session_bar = resolve_tq_archive_parquet_path(archive_root, code, timeframe, source="auto")

    if is_session_bar:
        flt = [("close_ts", "<", cutoff_utc)]
        df = pd.read_parquet(pq_path, columns=["open_ts", "close_ts", "open", "high", "low", "close"], filters=flt)
        if df.empty:
            raise ValueError(f"Empty pre-2025 session_bar index: {pq_path}")
        o_ts = df["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
        c_ts = df["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    else:
        df = _read_raw_tq_parquet_pushdown(pq_path, cutoff_shanghai=cutoff_shanghai)
        if df.empty:
            raise ValueError(f"Empty pre-2025 raw_tq index: {pq_path}")
        dt_vals = df["datetime"].to_numpy(dtype=np.int64)
        o_ts = (dt_vals // 1_000_000_000 if abs(int(dt_vals[0])) >= 10**15 else dt_vals) + SHANGHAI_UTC_OFFSET_SEC
        c_ts = None

    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    order = np.argsort(o_ts, kind="mergesort")
    o_ts, o, h, l, c = o_ts[order], o[order], h[order], l[order], c[order]
    if c_ts is not None:
        c_ts = c_ts[order]

    valid = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h > 0) & (l > 0) & (c > 0)
    o_ts, o, h, l, c = o_ts[valid], o[valid], h[valid], l[valid], c[valid]
    if c_ts is not None:
        c_ts = c_ts[valid]
    if o_ts.size > 1:
        keep_u = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
        o_ts, o, h, l, c = o_ts[keep_u], o[keep_u], h[keep_u], l[keep_u], c[keep_u]
        if c_ts is not None:
            c_ts = c_ts[keep_u]

    tf_sec = int(TF_SECONDS[timeframe])
    if c_ts is None:
        c_ts = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=False)
    keep = c_ts < cutoff_shanghai
    o_ts, c_ts, o, h, l, c = o_ts[keep], c_ts[keep], o[keep], h[keep], l[keep], c[keep]

    start_ts = _parse_date_wall_start(start_date)
    lo = int(np.searchsorted(o_ts, start_ts, side="left"))
    if lo > 0 and lo < o_ts.size:
        o_ts, c_ts, o, h, l, c = o_ts[lo:], c_ts[lo:], o[lo:], h[lo:], l[lo:], c[lo:]

    if o_ts.size == 0 or int(c_ts.max()) >= CUTOFF_2025_SHANGHAI:
        raise Batch15DataBoundaryError(f"[{module}] Boundary violation in index {code} {timeframe}")

    ser = build_ohlc_series_from_arrays(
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
    if log_access:
        record_data_access(
            module=module,
            source=str(pq_path.relative_to(ROOT)),
            symbols=[code],
            max_ts=int(c_ts.max()),
            cutoff_enforced=f"shanghai_ts<{cutoff_shanghai}",
            pushdown_filter=f"utc_cutoff<{cutoff_utc}",
            rows_read=ser.n,
        )
    return ser, _series_to_bar_dicts(ser, include_trading_date=(timeframe == "1d"))


def load_isolated_pre2025_main_contract_segments(
    symbol: str,
    timeframe: str,
    *,
    start_date: str = "2016-01-01",
    end_date: str = "2024-12-31",
    archive_root: Path | str = DEFAULT_ARCHIVE_ROOT,
    cost_specs: dict[str, Any] | None = None,
    warmup_target_bars: int = 360,
    load_subbar: bool = False,
    index_cache: dict[tuple[str, str], OHLCVSeries] | None = None,
    module: str = "w2_isolated_contracts",
) -> list[MainContractSegment]:
    """Isolated pushdown loader for real domestic main-month contract segments strictly <= 2024-12-31.

    Differs from legacy parity_replicator.load_pre2025_main_contract_segments by:
    1. Rejecting all 5 transfer symbols and au/ag BEFORE any file access.
    2. Pushing datetime < CUTOFF_2025_UTC_NS directly into pd.read_parquet() on every contract & index parquet.
    """
    assert_pre2025_date_str(end_date, context=module)
    code = assert_allowed_symbol(symbol, forbid_gold_silver=True, context=module)
    root = Path(archive_root)
    specs = cost_specs if cost_specs is not None else load_cost_specs()
    spec = get_or_build_cost_spec(code, cost_specs=specs)
    cutoff_shanghai = min(_parse_date_wall_end_excl(end_date), CUTOFF_2025_SHANGHAI)

    segs = load_cont_quote_segments(root, code, start_date=start_date, end_date=end_date)
    if not segs:
        return []

    contracts_sym_root = root / "raw_tq" / "futures_contracts" / code.replace(".", "_")
    if not contracts_sym_root.is_dir():
        return []

    idx_ser: OHLCVSeries | None = None
    if index_cache is not None and (code, timeframe) in index_cache:
        idx_ser = index_cache[(code, timeframe)]
    else:
        try:
            idx_ser, _ = load_isolated_pre2025_index_series(
                code,
                timeframe,
                start_date="2015-01-01",
                end_date=end_date,
                archive_root=root,
                cost_specs=specs,
                module=f"{module}:warmup_idx",
                log_access=False,
            )
            if index_cache is not None:
                index_cache[(code, timeframe)] = idx_ser
        except Exception:
            idx_ser = None

    sub_tf = "1m" if timeframe == "5m" else "5m"
    tf_sec = int(TF_SECONDS[timeframe])
    sub_tf_sec = int(TF_SECONDS[sub_tf])
    out: list[MainContractSegment] = []
    max_obs_ts = 0
    total_bars_read = 0

    for contract_code, dom_start, dom_end in segs:
        cdir = resolve_contract_dir(contracts_sym_root, contract_code, dom_start, dom_end)
        if cdir is None:
            continue
        try:
            o_ts, c_ts, o, h, l, c, synth_src = _load_isolated_contract_bar_arrays(
                cdir, timeframe, code, cutoff_shanghai=cutoff_shanghai
            )
        except (FileNotFoundError, ValueError):
            continue
        if o_ts.size == 0:
            continue
        if c_ts is None:
            c_ts = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=False)
        keep_pre25 = c_ts < cutoff_shanghai
        if not bool(np.any(keep_pre25)):
            continue
        o_ts, c_ts = o_ts[keep_pre25], c_ts[keep_pre25]
        o, h, l, c = o[keep_pre25], h[keep_pre25], l[keep_pre25], c[keep_pre25]
        if int(c_ts.max()) >= CUTOFF_2025_SHANGHAI:
            raise Batch15DataBoundaryError(f"[{module}] Post-2024 contract bar leak in {contract_code}")

        dom_start_ts = _parse_date_wall_start(dom_start)
        dom_end_excl = min(_parse_date_wall_end_excl(dom_end), cutoff_shanghai)
        ew_mask = (o_ts >= dom_start_ts) & (o_ts < dom_end_excl)
        if not bool(np.any(ew_mask)):
            continue

        c_ser = build_ohlc_series_from_arrays(
            symbol=contract_code,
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
        merged_ser, n_prep = _prepend_ratio_anchored_index_warmup(
            c_ser, idx_ser, target_pre_bars=int(warmup_target_bars)
        )
        if int(merged_ser.close_ts.max()) >= CUTOFF_2025_SHANGHAI:
            raise Batch15DataBoundaryError(f"[{module}] Post-2024 merged bar leak in {contract_code}")

        ev_pos = np.where(np.asarray(merged_ser.eval_window_mask, dtype=bool))[0]
        if ev_pos.size == 0:
            continue
        first_ev_idx = int(ev_pos[0])
        last_ev_idx = int(ev_pos[-1])
        active_start = int(merged_ser.open_ts[first_ev_idx])

        sub_ser: OHLCVSeries | None = None
        sub_prof = None
        if load_subbar:
            f_sub = cdir / f"{sub_tf}.parquet"
            if f_sub.is_file():
                try:
                    so_ts, sc_ts, so, sh, sl_a, sc, _ = _load_isolated_contract_bar_arrays(
                        cdir, sub_tf, code, cutoff_shanghai=cutoff_shanghai
                    )
                    if so_ts.size > 0:
                        if sc_ts is None:
                            sc_ts = clamp_session_close_ts(so_ts, sub_tf_sec, code, is_24x7=False)
                        k_sub = sc_ts < cutoff_shanghai
                        if bool(np.any(k_sub)):
                            so_ts, sc_ts = so_ts[k_sub], sc_ts[k_sub]
                            so, sh, sl_a, sc = so[k_sub], sh[k_sub], sl_a[k_sub], sc[k_sub]
                            if int(sc_ts.max()) >= CUTOFF_2025_SHANGHAI:
                                raise Batch15DataBoundaryError(f"[{module}] Post-2024 subbar leak in {contract_code}")
                            sub_ser = build_ohlc_series_from_arrays(
                                symbol=contract_code,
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
                            sub_prof = _calibrate_subbar_break_profile(sub_ser, parent_series=merged_ser)
                except Exception:
                    sub_ser = None
                    sub_prof = None

        max_obs_ts = max(max_obs_ts, int(merged_ser.close_ts.max()))
        total_bars_read += int(merged_ser.n)
        out.append(
            MainContractSegment(
                symbol=code,
                contract_id=contract_code,
                timeframe=timeframe,
                dom_start_date=dom_start,
                dom_end_date=dom_end,
                series=merged_ser,
                sub_series=sub_ser,
                sub_profile=sub_prof,
                bars_dicts=_series_to_bar_dicts(merged_ser, include_trading_date=False),
                active_segment_start_ts=active_start,
                active_segment_end_excl=int(dom_end_excl),
                n_warmup_bars=first_ev_idx,
                n_eval_bars=int(ev_pos.size),
                n_post_main_bars=int(merged_ser.n - 1 - last_ev_idx),
                synth_source=synth_src,
                n_index_warmup_prepended=int(n_prep),
            )
        )

    if out:
        record_data_access(
            module=module,
            source=f"market-data/tq-pro-archive/raw_tq/futures_contracts/{code.replace('.', '_')}/{timeframe}",
            symbols=[code],
            max_ts=max_obs_ts,
            cutoff_enforced=f"shanghai_ts<{cutoff_shanghai}",
            pushdown_filter=f"datetime<{cutoff_shanghai - SHANGHAI_UTC_OFFSET_SEC}s_utc",
            rows_read=total_bars_read,
        )
    return out
