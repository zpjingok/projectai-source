"""SOP v3.1 Pre-Aggregated Pure-OHLC Compact Bar Base Table & Same-Scale Live Window Scanner.

Implements Contract C (`SL-SOP-EVOLUTION-V3.1-20261209`):
1. Builds and loads `<= 2024-12-31` pre-aggregated pure-OHLC compact bar base tables from:
   - `market-data/tq-pro-archive/` (`futures_index` & `futures_contracts` across Constitutional 15
     domestic symbols, physically excluding `SHFE.au / SHFE.ag`, supporting `3m/5m/10m/15m/30m/60m/120m`)
   - `market-data/curated/mt4/live-bars/closed_bars.sqlite3` (`XAUUSD / OILUSD`, `3m..240m`)
   Strictly rejects ANY bar with `open_ts >= 2025-01-01` or `close_ts >= 2025-01-01` via
   `LeakageGuardError` (0 consumption of `OOT_2025` / `Vault_2026` cartridges).
2. Stage-1 Zero-PnL Same-Scale Scan (`scan_stage1_twins`):
   - Hard-locks same 3-line scale `fms == seed_fms` across all 4 standard scales (including `35-50-60`);
     `cross_scale_mixed_in_main_pool == 0` always; optional `cross_scale_appendix` strictly separated.
   - Only 2 directional sign hard gates (`H-Sign1` fast-MA slope same sign, `H-Sign2` no sharp opposite
     curvature when `|curv_seed| >= 0.12`) + same-scale empirical quantile soft penalty `D_wide_quantile`
     + causal same-symbol non-overlap dedup -> Top-500.
   - Real-time 32D process trajectory reranking on Top-500 (`allow_elastic_band1=True` on Top-150)
     with `D_final = 0.55 * D_traj + 0.45 * D_wide_quantile`.
   - Scarcity hard rejection gate (`INSUFFICIENT_TRUE_TWINS`) when `< 15` candidates or rank-15
     `D_final > 0.38`; never pads `top_twins` with distant false neighbors.
   - Physically ZERO post-hoc PnL / outcome / exit fields anywhere in Stage-1 outputs.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from e08_backtest.core_v1.timeline import TF_SECONDS, epoch_shanghai_wall_clock
from ..archive_audit import (
    _load_contract_bar_arrays,
    _parse_date_wall_end_excl,
    _parse_date_wall_start,
    load_cont_quote_segments,
    resolve_contract_dir,
)
from ..data_guard import (
    DESIGN_2025_START_TS,
    MT4_2023_START_UTC,
    MT4_2025_START_BEIJING_SERVER_TS,
    MT4_2025_START_UTC,
    PROJECT_ROOT,
    SESSION_BAR_TFS,
    SHANGHAI_UTC_OFFSET_SEC,
    aggregate_1m_df_to_session_bars,
    archive_symbol_dir_name,
    clamp_session_close_ts,
    get_or_build_cost_spec,
    load_cost_specs,
    normalize_code,
    resolve_tq_archive_parquet_path,
)
from . import LeakageGuardError
from .atlas_history_audit import CONSTITUTIONAL_ALL_15
from .wide_context_features import (
    STANDARD_FMS_LADDERS,
    SeriesFeatureCache,
    compute_process_trajectory_32d,
    compute_wide_context_18d,
    process_trajectory_distance,
    resolve_trajectory_window_bars,
    summarize_trajectory_derivatives,
)

SCARCITY_D_FINAL_THRESHOLD: float = 0.38
MIN_TRUE_TWINS_REQUIRED: int = 15
INSUFFICIENT_TRUE_TWINS_CODE: str = "INSUFFICIENT_TRUE_TWINS"

COMPACT_BAR_CACHE_SCHEMA: str = "sop_v31_compact_bar_base_v1"
FORBIDDEN_GOLD_SILVER_SYMBOLS: frozenset[str] = frozenset({"SHFE.au", "SHFE.ag"})
MT4_DEFAULT_SYMBOLS: tuple[str, ...] = ("XAUUSD", "OILUSD")

DOMESTIC_SCAN_TIMEFRAMES: tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m")
MT4_SCAN_TIMEFRAMES: tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m")

DEV_2Y_START_DOM_TS: int = int(epoch_shanghai_wall_clock("2023-01-01 00:00:00"))
DEV_2Y_START_MT4_TS: int = int(MT4_2023_START_UTC)
FULL_9Y_START_DOM_TS: int = int(epoch_shanghai_wall_clock("2016-01-01 00:00:00"))
FULL_9Y_START_MT4_TS: int = int(dt.datetime(2016, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())

_MT4_SQLITE_TF_MAP: dict[str, str] = {
    "1m": "M1",
    "3m": "3m",
    "5m": "M5",
    "10m": "10m",
    "15m": "M15",
    "30m": "M30",
    "60m": "H1",
    "120m": "120m",
    "240m": "H4",
    "1d": "D1",
}

_TF_SEC_MAP: dict[str, int] = {
    **TF_SECONDS,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
}

# P-08 FIX: Strictly uniform frozen 18D weights (eliminates hardcoded [1.3, 1.0, 0.7] magic weights)
_WIDE_18_WEIGHTS: np.ndarray = np.full(18, 1.0 / 18.0, dtype=np.float64)


def _norm_tf(tf: str) -> str:
    s = str(tf or "").strip()
    if s.startswith("s") and s[1:] in ("30m", "60m", "120m", "240m"):
        return s[1:]
    rev = {"M1": "1m", "M5": "5m", "M15": "15m", "M30": "30m", "H1": "60m", "H4": "240m", "D1": "1d"}
    return rev.get(s, s)


def _is_forbidden_gold_silver(symbol: str, contract_id: str = "") -> bool:
    for raw in (symbol, contract_id):
        if not raw:
            continue
        code = normalize_code(str(raw))
        if code in FORBIDDEN_GOLD_SILVER_SYMBOLS:
            return True
    return False


def _validate_entry_pre2025(entry: "CompactBarEntry") -> None:
    """Hard pre-2025 boundary check: any >= 2025-01-01 Beijing bar raises `LeakageGuardError` (P-11 aligned)."""
    mkt = str(entry.market).strip().lower()
    cutoff = int(MT4_2025_START_BEIJING_SERVER_TS) if mkt == "mt4" else int(DESIGN_2025_START_TS)
    sc = entry.cache
    if sc.n > 0:
        max_close = int(np.max(sc.close_ts))
        max_open = int(np.max(sc.open_ts))
        if max_close >= cutoff or max_open >= cutoff:
            raise LeakageGuardError(
                f"Post-2024 bar forbidden in CompactBarBaseTable ({entry.market}:{entry.symbol}:"
                f"{entry.contract_id}:{entry.timeframe}): max_open_ts={max_open}, "
                f"max_close_ts={max_close} >= cutoff={cutoff} (<= 2024-12-31 locked)."
            )


@dataclass(frozen=True)
class CompactBarEntry:
    """One pure-OHLC pre-2025 series entry inside `CompactBarBaseTable`."""

    market: str          # "domestic" | "mt4"
    source_kind: str     # "futures_index" | "futures_contracts" | "mt4"
    symbol: str
    contract_id: str
    timeframe: str
    cache: SeriesFeatureCache


@dataclass(frozen=True)
class CompactBarBaseTable:
    """Read-only `<= 2024-12-31` compact OHLC base table (strictly zero post-2024 bars, zero au/ag)."""

    entries: tuple[CompactBarEntry, ...]
    history_end_date: str = "2024-12-31"
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if str(self.history_end_date)[:10] > "2024-12-31":
            raise LeakageGuardError(
                f"CompactBarBaseTable history_end_date={self.history_end_date} > 2024-12-31"
            )
        kept: list[CompactBarEntry] = []
        for entry in self.entries:
            # Always check pre-2025 boundary FIRST so leakage attempts are never silently hidden
            _validate_entry_pre2025(entry)
            if str(entry.market).strip().lower() != "mt4" and _is_forbidden_gold_silver(
                entry.symbol, entry.contract_id
            ):
                continue
            kept.append(entry)
        object.__setattr__(self, "entries", tuple(kept))

    @classmethod
    def from_entries(
        cls,
        entries: Sequence[CompactBarEntry],
        *,
        history_end_date: str = "2024-12-31",
        metadata: Mapping[str, Any] | None = None,
    ) -> "CompactBarBaseTable":
        """Direct in-memory constructor for fast unit tests and custom synthetic universes."""
        return cls(
            entries=tuple(entries),
            history_end_date=str(history_end_date),
            metadata=dict(metadata or {}),
        )

    @property
    def n_entries(self) -> int:
        return len(self.entries)

    @property
    def total_bars(self) -> int:
        return int(sum(e.cache.n for e in self.entries))


def _dedup_sort_filter_pre2025(
    o_ts: np.ndarray,
    c_ts: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    cutoff_ts: int,
    window_start_ts: int,
    warmup_bars: int = 320,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    if o_ts.size < 20:
        return None
    valid = (
        np.isfinite(o)
        & np.isfinite(h)
        & np.isfinite(l)
        & np.isfinite(c)
        & (c > 0.0)
        & (o > 0.0)
        & (h >= l)
        & (c_ts < int(cutoff_ts))
        & (o_ts < int(cutoff_ts))
    )
    if not bool(np.all(valid)):
        o_ts, c_ts, o, h, l, c = o_ts[valid], c_ts[valid], o[valid], h[valid], l[valid], c[valid]
    if o_ts.size < 20:
        return None
    if not bool(np.all(o_ts[:-1] < o_ts[1:])):
        order = np.argsort(o_ts, kind="mergesort")
        o_ts, c_ts, o, h, l, c = o_ts[order], c_ts[order], o[order], h[order], l[order], c[order]
        keep = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
        o_ts, c_ts, o, h, l, c = o_ts[keep], c_ts[keep], o[keep], h[keep], l[keep], c[keep]
    if o_ts.size < 20:
        return None
    if window_start_ts > 0:
        start_pos = int(np.searchsorted(o_ts, int(window_start_ts), side="left"))
        lo = max(0, start_pos - int(warmup_bars))
        o_ts, c_ts, o, h, l, c = o_ts[lo:], c_ts[lo:], o[lo:], h[lo:], l[lo:], c[lo:]
    if o_ts.size < 20:
        return None
    return o_ts, c_ts, o, h, l, c


def _load_domestic_index_entry(
    archive_root: Path,
    symbol: str,
    tf: str,
    *,
    window_start_ts: int,
    cost_specs: dict[str, Any],
) -> CompactBarEntry | None:
    code = normalize_code(symbol)
    if code in FORBIDDEN_GOLD_SILVER_SYMBOLS:
        return None
    tf_n = _norm_tf(tf)
    tf_sec = int(_TF_SEC_MAP.get(tf_n, 1800))
    dir_name = archive_symbol_dir_name(code)

    o_ts = c_ts = o = h = l = c = None
    try:
        pq_path, is_sb = resolve_tq_archive_parquet_path(
            archive_root,
            code,
            tf_n,
            source="session_bars" if tf_n in SESSION_BAR_TFS else "auto",
        )
        cols = ["open_ts", "close_ts", "open", "high", "low", "close"] if is_sb else ["datetime", "open", "high", "low", "close"]
        df = pd.read_parquet(pq_path, columns=cols)
        if not df.empty:
            if is_sb:
                o_ts = df["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                c_ts = df["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
            else:
                dv = df["datetime"].to_numpy(dtype=np.int64)
                o_ts = (dv // 1_000_000_000 if abs(int(dv[0])) >= 10**15 else dv) + SHANGHAI_UTC_OFFSET_SEC
                c_ts = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=False)
            o = df["open"].to_numpy(dtype=np.float64)
            h = df["high"].to_numpy(dtype=np.float64)
            l = df["low"].to_numpy(dtype=np.float64)
            c = df["close"].to_numpy(dtype=np.float64)
    except FileNotFoundError:
        # Synthesize e.g. 3m from 1m index parquet if direct file absent
        f_1m = archive_root / "raw_tq" / "futures_index" / dir_name / "1m.parquet"
        if f_1m.is_file() and tf_n.endswith("m") and tf_n[:-1].isdigit():
            df_1m = pd.read_parquet(f_1m, columns=["datetime", "open", "high", "low", "close"])
            if not df_1m.empty:
                agg = aggregate_1m_df_to_session_bars(df_1m, int(tf_n[:-1]))
                if not agg.empty:
                    o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    o = agg["open"].to_numpy(dtype=np.float64)
                    h = agg["high"].to_numpy(dtype=np.float64)
                    l = agg["low"].to_numpy(dtype=np.float64)
                    c = agg["close"].to_numpy(dtype=np.float64)

    if o_ts is None or c_ts is None or o is None:
        return None
    sliced = _dedup_sort_filter_pre2025(
        o_ts, c_ts, o, h, l, c,
        cutoff_ts=DESIGN_2025_START_TS,
        window_start_ts=window_start_ts,
    )
    if sliced is None:
        return None
    o_ts, c_ts, o, h, l, c = sliced
    spec = get_or_build_cost_spec(code, cost_specs=cost_specs)
    sc = SeriesFeatureCache.from_arrays(
        open_ts=o_ts,
        close_ts=c_ts,
        open_p=o,
        high_p=h,
        low_p=l,
        close_p=c,
        symbol=code,
        timeframe=tf_n,
        tf_seconds=tf_sec,
        tick=float(spec.tick),
    )
    return CompactBarEntry(
        market="domestic",
        source_kind="futures_index",
        symbol=code,
        contract_id=f"KQ.i@{code}",
        timeframe=tf_n,
        cache=sc,
    )


def _load_domestic_contract_entries(
    archive_root: Path,
    symbol: str,
    tf: str,
    *,
    start_date: str,
    cost_specs: dict[str, Any],
) -> list[CompactBarEntry]:
    code = normalize_code(symbol)
    if code in FORBIDDEN_GOLD_SILVER_SYMBOLS:
        return []
    tf_n = _norm_tf(tf)
    tf_sec = int(_TF_SEC_MAP.get(tf_n, 1800))
    dir_name = archive_symbol_dir_name(code)
    c_sym_root = archive_root / "raw_tq" / "futures_contracts" / dir_name
    if not c_sym_root.is_dir():
        return []

    try:
        segs = load_cont_quote_segments(archive_root, code, start_date=start_date, end_date="2024-12-31")
    except FileNotFoundError:
        return []

    spec = get_or_build_cost_spec(code, cost_specs=cost_specs)
    out: list[CompactBarEntry] = []
    seen_contracts: set[str] = set()
    for contract_code, dom_start, dom_end in segs:
        cdir = resolve_contract_dir(c_sym_root, contract_code, dom_start, dom_end)
        if cdir is None:
            continue
        ckey = f"{contract_code}|{cdir.name}"
        if ckey in seen_contracts:
            continue
        seen_contracts.add(ckey)

        o_ts = c_ts = o = h = l = c = None
        if tf_n == "3m":
            f_1m = cdir / "1m.parquet"
            if f_1m.is_file():
                df_1m = pd.read_parquet(f_1m, columns=["datetime", "open", "high", "low", "close"])
                if not df_1m.empty:
                    agg = aggregate_1m_df_to_session_bars(df_1m, 3)
                    if not agg.empty:
                        o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        o = agg["open"].to_numpy(dtype=np.float64)
                        h = agg["high"].to_numpy(dtype=np.float64)
                        l = agg["low"].to_numpy(dtype=np.float64)
                        c = agg["close"].to_numpy(dtype=np.float64)
        else:
            try:
                o_ts, c_ts, o, h, l, c, _ = _load_contract_bar_arrays(cdir, tf_n, code)
                if c_ts is None and o_ts is not None:
                    c_ts = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=False)
            except (FileNotFoundError, ValueError):
                continue

        if o_ts is None or c_ts is None or o is None:
            continue

        dom_start_ts = _parse_date_wall_start(dom_start)
        dom_end_excl = min(DESIGN_2025_START_TS, _parse_date_wall_end_excl(dom_end))
        keep_end = c_ts < dom_end_excl
        if not bool(np.any(keep_end)):
            continue
        sliced = _dedup_sort_filter_pre2025(
            o_ts[keep_end], c_ts[keep_end], o[keep_end], h[keep_end], l[keep_end], c[keep_end],
            cutoff_ts=DESIGN_2025_START_TS,
            window_start_ts=dom_start_ts,
            warmup_bars=320,
        )
        if sliced is None:
            continue
        o_ts, c_ts, o, h, l, c = sliced
        sc = SeriesFeatureCache.from_arrays(
            open_ts=o_ts,
            close_ts=c_ts,
            open_p=o,
            high_p=h,
            low_p=l,
            close_p=c,
            symbol=code,
            timeframe=tf_n,
            tf_seconds=tf_sec,
            tick=float(spec.tick),
        )
        out.append(
            CompactBarEntry(
                market="domestic",
                source_kind="futures_contracts",
                symbol=code,
                contract_id=contract_code,
                timeframe=tf_n,
                cache=sc,
            )
        )
    return out


def _load_mt4_entry(
    mt4_sqlite: Path,
    symbol: str,
    tf: str,
    *,
    window_start_ts: int,
) -> CompactBarEntry | None:
    if not mt4_sqlite.is_file():
        return None
    sym = str(symbol).replace("mt4:", "").strip().upper()
    if sym == "USDCNH":
        return None
    tf_n = _norm_tf(tf)
    tf_sec = int(_TF_SEC_MAP.get(tf_n, 3600))
    sqlite_tf = _MT4_SQLITE_TF_MAP.get(tf_n, tf_n)

    con = sqlite3.connect(f"file:{mt4_sqlite}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT bar_time_server_epoch, open, high, low, close FROM canonical_bars "
            "WHERE symbol = ? AND timeframe = ? AND is_closed = 1 AND bar_time_server_epoch < ? "
            "ORDER BY bar_time_server_epoch ASC",
            (sym, sqlite_tf, int(MT4_2025_START_BEIJING_SERVER_TS)),
        ).fetchall()
    finally:
        con.close()

    if len(rows) < 20:
        return None
    o_ts = np.fromiter((int(r[0]) for r in rows), dtype=np.int64, count=len(rows))
    o = np.fromiter((float(r[1]) for r in rows), dtype=np.float64, count=len(rows))
    h = np.fromiter((float(r[2]) for r in rows), dtype=np.float64, count=len(rows))
    l = np.fromiter((float(r[3]) for r in rows), dtype=np.float64, count=len(rows))
    c = np.fromiter((float(r[4]) for r in rows), dtype=np.float64, count=len(rows))
    c_ts = o_ts + tf_sec

    sliced = _dedup_sort_filter_pre2025(
        o_ts, c_ts, o, h, l, c,
        cutoff_ts=MT4_2025_START_BEIJING_SERVER_TS,
        window_start_ts=window_start_ts,
    )
    if sliced is None:
        return None
    o_ts, c_ts, o, h, l, c = sliced
    tick = 0.1 if sym == "XAUUSD" else (0.015 if sym == "OILUSD" else 0.001)
    sc = SeriesFeatureCache.from_arrays(
        open_ts=o_ts,
        close_ts=c_ts,
        open_p=o,
        high_p=h,
        low_p=l,
        close_p=c,
        symbol=sym,
        timeframe=tf_n,
        tf_seconds=tf_sec,
        tick=tick,
    )
    return CompactBarEntry(
        market="mt4",
        source_kind="mt4",
        symbol=sym,
        contract_id=f"mt4:{sym}",
        timeframe=tf_n,
        cache=sc,
    )


def _save_compact_table_cache(cache_npz: Path, cache_meta: Path, table: CompactBarBaseTable) -> None:
    cache_npz.parent.mkdir(parents=True, exist_ok=True)
    arrays: dict[str, np.ndarray] = {}
    entries_meta: list[dict[str, Any]] = []
    for i, e in enumerate(table.entries):
        _validate_entry_pre2025(e)
        sc = e.cache
        arrays[f"e{i}_open_ts"] = sc.open_ts.astype(np.int64)
        arrays[f"e{i}_close_ts"] = sc.close_ts.astype(np.int64)
        arrays[f"e{i}_open"] = (sc.o_rel + sc.c0).astype(np.float64)
        arrays[f"e{i}_high"] = (sc.h_rel + sc.c0).astype(np.float64)
        arrays[f"e{i}_low"] = (sc.l_rel + sc.c0).astype(np.float64)
        arrays[f"e{i}_close"] = (sc.c_rel + sc.c0).astype(np.float64)
        entries_meta.append(
            {
                "idx": i,
                "market": e.market,
                "source_kind": e.source_kind,
                "symbol": e.symbol,
                "contract_id": e.contract_id,
                "timeframe": e.timeframe,
                "tf_seconds": int(sc.tf_seconds),
                "tick": float(sc.tick),
                "n_bars": int(sc.n),
                "max_close_ts": int(np.max(sc.close_ts)) if sc.n > 0 else 0,
            }
        )
    np.savez_compressed(cache_npz, **arrays)
    meta_obj = {
        "schema": COMPACT_BAR_CACHE_SCHEMA,
        "history_end_date": table.history_end_date,
        "metadata": table.metadata,
        "entries": entries_meta,
    }
    cache_meta.write_text(json.dumps(meta_obj, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_compact_table_cache(cache_npz: Path, cache_meta: Path) -> CompactBarBaseTable:
    meta = json.loads(cache_meta.read_text(encoding="utf-8"))
    hist_end = str(meta.get("history_end_date") or "2024-12-31")
    if hist_end[:10] > "2024-12-31":
        raise LeakageGuardError(f"Cached compact bar table history_end_date={hist_end} > 2024-12-31")
    npz = np.load(cache_npz, allow_pickle=False)
    entries: list[CompactBarEntry] = []
    try:
        for em in meta.get("entries") or []:
            i = int(em["idx"])
            sc = SeriesFeatureCache.from_arrays(
                open_ts=npz[f"e{i}_open_ts"],
                close_ts=npz[f"e{i}_close_ts"],
                open_p=npz[f"e{i}_open"],
                high_p=npz[f"e{i}_high"],
                low_p=npz[f"e{i}_low"],
                close_p=npz[f"e{i}_close"],
                symbol=str(em["symbol"]),
                timeframe=str(em["timeframe"]),
                tf_seconds=int(em["tf_seconds"]),
                tick=float(em["tick"]),
            )
            entries.append(
                CompactBarEntry(
                    market=str(em["market"]),
                    source_kind=str(em["source_kind"]),
                    symbol=str(em["symbol"]),
                    contract_id=str(em["contract_id"]),
                    timeframe=str(em["timeframe"]),
                    cache=sc,
                )
            )
    finally:
        npz.close()
    return CompactBarBaseTable.from_entries(
        entries,
        history_end_date=hist_end,
        metadata=meta.get("metadata") or {},
    )


def build_or_load_compact_bar_base_table(
    *,
    domestic_archive: Path | str | None = None,
    mt4_sqlite: Path | str | None = None,
    cache_dir: Path | str | None = None,
    window_mode: str = "dev_2y",
    timeframes: Sequence[str] | None = None,
    symbols: Sequence[str] | None = None,
    mt4_symbols: Sequence[str] = MT4_DEFAULT_SYMBOLS,
    include_index: bool = True,
    include_contracts: bool = True,
    include_mt4: bool = True,
    force_rebuild: bool = False,
) -> CompactBarBaseTable:
    """Stream-aggregate or load `<= 2024-12-31` compact pure-OHLC bar base table.

    Domestic universe is strictly locked to Constitutional 15 symbols (zero `SHFE.au / SHFE.ag`).
    MT4 supports `XAUUSD / OILUSD` (`3m..240m`).
    """
    w_mode = str(window_mode or "dev_2y").strip().lower()
    if w_mode not in ("dev_2y", "full_9y"):
        raise ValueError(f"window_mode must be 'dev_2y' or 'full_9y', got {window_mode!r}")

    dom_root = (
        Path(domestic_archive)
        if domestic_archive is not None
        else (PROJECT_ROOT / "market-data" / "tq-pro-archive")
    )
    mt4_path = (
        Path(mt4_sqlite)
        if mt4_sqlite is not None
        else (PROJECT_ROOT / "market-data" / "curated" / "mt4" / "live-bars" / "closed_bars.sqlite3")
    )

    dom_syms = tuple(
        normalize_code(s)
        for s in (symbols if symbols is not None else CONSTITUTIONAL_ALL_15)
        if normalize_code(s) not in FORBIDDEN_GOLD_SILVER_SYMBOLS
    )
    mt4_syms = tuple(s.upper() for s in mt4_symbols if s.upper() != "USDCNH")

    req_tfs = tuple(_norm_tf(tf) for tf in timeframes) if timeframes is not None else None
    dom_tfs = tuple(tf for tf in (req_tfs or DOMESTIC_SCAN_TIMEFRAMES) if tf in DOMESTIC_SCAN_TIMEFRAMES)
    mt4_tfs = tuple(tf for tf in (req_tfs or MT4_SCAN_TIMEFRAMES) if tf in MT4_SCAN_TIMEFRAMES)

    cache_npz: Path | None = None
    cache_meta: Path | None = None
    if cache_dir is not None:
        cdir = Path(cache_dir)
        sig_payload = json.dumps(
            {
                "schema": COMPACT_BAR_CACHE_SCHEMA,
                "window_mode": w_mode,
                "dom_syms": list(dom_syms),
                "mt4_syms": list(mt4_syms),
                "dom_tfs": list(dom_tfs),
                "mt4_tfs": list(mt4_tfs),
                "include_index": bool(include_index),
                "include_contracts": bool(include_contracts),
                "include_mt4": bool(include_mt4),
            },
            sort_keys=True,
        )
        key_hash = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()[:12]
        cache_npz = cdir / f"compact_bars_{w_mode}_{key_hash}.npz"
        cache_meta = cdir / f"compact_bars_{w_mode}_{key_hash}.meta.json"
        if (not force_rebuild) and cache_npz.is_file() and cache_meta.is_file():
            return _load_compact_table_cache(cache_npz, cache_meta)

    start_date = "2023-01-01" if w_mode == "dev_2y" else "2016-01-01"
    dom_start_ts = DEV_2Y_START_DOM_TS if w_mode == "dev_2y" else FULL_9Y_START_DOM_TS
    mt4_start_ts = DEV_2Y_START_MT4_TS if w_mode == "dev_2y" else FULL_9Y_START_MT4_TS
    cost_specs = load_cost_specs()

    entries: list[CompactBarEntry] = []
    if dom_root.is_dir():
        if include_index:
            for sym in dom_syms:
                for tf in dom_tfs:
                    ent = _load_domestic_index_entry(
                        dom_root, sym, tf, window_start_ts=dom_start_ts, cost_specs=cost_specs
                    )
                    if ent is not None:
                        entries.append(ent)
        if include_contracts:
            for sym in dom_syms:
                for tf in dom_tfs:
                    entries.extend(
                        _load_domestic_contract_entries(
                            dom_root, sym, tf, start_date=start_date, cost_specs=cost_specs
                        )
                    )

    if include_mt4 and mt4_path.is_file():
        for sym in mt4_syms:
            for tf in mt4_tfs:
                ent = _load_mt4_entry(mt4_path, sym, tf, window_start_ts=mt4_start_ts)
                if ent is not None:
                    entries.append(ent)

    table = CompactBarBaseTable.from_entries(
        entries,
        history_end_date="2024-12-31",
        metadata={
            "window_mode": w_mode,
            "domestic_symbols": list(dom_syms),
            "mt4_symbols": list(mt4_syms),
            "domestic_timeframes": list(dom_tfs),
            "mt4_timeframes": list(mt4_tfs),
            "include_index": bool(include_index),
            "include_contracts": bool(include_contracts),
            "include_mt4": bool(include_mt4),
        },
    )
    if cache_npz is not None and cache_meta is not None:
        _save_compact_table_cache(cache_npz, cache_meta, table)
    return table


# ==============================================================================
# Stage-1 Zero-PnL Same-Scale Scanner Dataclasses & Core Algorithm
# ==============================================================================


@dataclass(frozen=True)
class TwinCandidateStage1:
    """Strictly zero-PnL Stage-1 historical twin record."""

    rank: int
    candidate_id: str
    market: str
    source_kind: str
    symbol: str
    contract_id: str
    timeframe: str
    fms: tuple[int, int, int]
    sgn: int
    bar_idx: int
    t_star: int
    t_star_close: int
    window_bars: int
    highlight_start_ts: int
    highlight_end_ts: int
    d_final: float
    d_traj: float
    d_shape: float
    d_rhythm: float
    d_wide_quantile: float
    features_18: np.ndarray
    trajectory_32: np.ndarray

    def to_stage1_dict(self) -> dict[str, Any]:
        """Serialize Stage-1 twin safely (physically ZERO PnL / outcome / exit fields)."""
        return {
            "rank": int(self.rank),
            "candidate_id": self.candidate_id,
            "market": self.market,
            "source_kind": self.source_kind,
            "symbol": self.symbol,
            "contract_id": self.contract_id,
            "timeframe": self.timeframe,
            "fms": [int(x) for x in self.fms],
            "sgn": int(self.sgn),
            "bar_idx": int(self.bar_idx),
            "t_star": int(self.t_star),
            "t_star_close": int(self.t_star_close),
            "window_bars": int(self.window_bars),
            "highlight_start_ts": int(self.highlight_start_ts),
            "highlight_end_ts": int(self.highlight_end_ts),
            "d_final": round(float(self.d_final), 6),
            "d_traj": round(float(self.d_traj), 6),
            "d_shape": round(float(self.d_shape), 6),
            "d_rhythm": round(float(self.d_rhythm), 6),
            "d_wide_quantile": round(float(self.d_wide_quantile), 6),
            "features_18": [round(float(v), 6) for v in self.features_18.tolist()],
            "trajectory_32": [round(float(v), 6) for v in self.trajectory_32.tolist()],
            "trajectory_derivatives": {
                k: round(float(v), 6)
                for k, v in summarize_trajectory_derivatives(self.trajectory_32).items()
            },
        }


@dataclass(frozen=True)
class ScanFunnelCounts:
    """Step-by-step Stage-1 recall funnel counts."""

    window_mode: str
    locked_fms: tuple[int, int, int]
    n_same_fms_scanned: int
    n_pass_h_sign1_slope: int
    n_pass_h_sign2_curv: int
    n_after_causal_non_overlap: int
    n_top500_for_traj: int
    n_top20_emitted: int
    cross_scale_mixed_in_main_pool: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_mode": self.window_mode,
            "locked_fms": [int(x) for x in self.locked_fms],
            "n_same_fms_scanned": int(self.n_same_fms_scanned),
            "n_pass_h_sign1_slope": int(self.n_pass_h_sign1_slope),
            "n_pass_h_sign2_curv": int(self.n_pass_h_sign2_curv),
            "n_after_causal_non_overlap": int(self.n_after_causal_non_overlap),
            "n_top500_for_traj": int(self.n_top500_for_traj),
            "n_top20_emitted": int(self.n_top20_emitted),
            "cross_scale_mixed_in_main_pool": int(self.cross_scale_mixed_in_main_pool),
        }


@dataclass(frozen=True)
class Stage1ScanResult:
    """Complete Stage-1 zero-PnL alignment scan result."""

    status: str  # "OK" | "INSUFFICIENT_TRUE_TWINS"
    locked_fms: tuple[int, int, int]
    trajectory_window_bars: int
    window_mode: str
    funnel: ScanFunnelCounts
    rank15_d_final: float | None
    scarcity_threshold: float
    scarcity_message: str
    top_twins: list[TwinCandidateStage1]
    cross_scale_appendix: list[TwinCandidateStage1]
    seed_vs_top10_geometry: dict[str, Any]

    def to_stage1_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "locked_fms": [int(x) for x in self.locked_fms],
            "trajectory_window_bars": int(self.trajectory_window_bars),
            "window_mode": self.window_mode,
            "funnel": self.funnel.to_dict(),
            "rank15_d_final": (None if self.rank15_d_final is None else round(float(self.rank15_d_final), 6)),
            "scarcity_threshold": float(self.scarcity_threshold),
            "scarcity_message": self.scarcity_message,
            "top_twins": [t.to_stage1_dict() for t in self.top_twins],
            "cross_scale_appendix": [t.to_stage1_dict() for t in self.cross_scale_appendix],
            "seed_vs_top10_geometry": dict(self.seed_vs_top10_geometry),
        }


def _compute_wide_quantile_distances(
    X_pool: np.ndarray,
    seed_x18: np.ndarray,
) -> np.ndarray:
    """Same-scale empirical quantile soft penalty `D_wide_quantile` in `[0, 1]`.

    Combines empirical percentile rank difference `|rank_pct(cand) - rank_pct(seed)|`
    with a bounded robust standardized magnitude safeguard so out-of-distribution seeds
    are cleanly penalized instead of collapsing to the boundary rank.
    """
    n = int(X_pool.shape[0])
    if n == 0:
        return np.empty(0, dtype=np.float64)

    d_mat = np.empty((n, 18), dtype=np.float64)
    inv_n = 1.0 / float(max(n, 1))
    for j in range(18):
        col = X_pool[:, j]
        sv = float(seed_x18[j])
        sorted_col = np.sort(col)
        lo_c = np.searchsorted(sorted_col, col, side="left")
        hi_c = np.searchsorted(sorted_col, col, side="right")
        p_cand = 0.5 * (lo_c + hi_c) * inv_n

        lo_s = int(np.searchsorted(sorted_col, sv, side="left"))
        hi_s = int(np.searchsorted(sorted_col, sv, side="right"))
        p_seed = 0.5 * float(lo_s + hi_s) * inv_n
        dq = np.abs(p_cand - p_seed)

        q25, q75 = np.percentile(sorted_col, [25.0, 75.0])
        scale = max(float(q75 - q25), float(np.std(col)), 0.25)
        z_gap = np.abs(col - sv) / scale
        d_mag = z_gap / (z_gap + 2.0)

        d_mat[:, j] = 0.60 * dq + 0.40 * d_mag

    return np.clip(d_mat @ _WIDE_18_WEIGHTS, 0.0, 1.0)


def _scan_single_fms(
    entries: Sequence[CompactBarEntry],
    *,
    seed_x18: np.ndarray,
    seed_t32: np.ndarray,
    target_fms: tuple[int, int, int],
    seed_sgn: int,
    window_mode: str,
    top_pre_k: int,
    top_out_k: int,
    elastic_top_k: int,
    non_overlap_bars: int,
    scan_both_directions: bool,
    min_warmup_bars: int,
) -> tuple[list[TwinCandidateStage1], int, int, int, int, int]:
    """Run same-scale 2-hard-gate + quantile soft penalty + non-overlap + Top-K 32D rerank."""
    f_p, m_p, s_p = int(target_fms[0]), int(target_fms[1]), int(target_fms[2])
    w_bars = resolve_trajectory_window_bars(target_fms)
    slope_seed = float(seed_x18[0])
    curv_seed = float(seed_x18[1])
    check_h2 = abs(curv_seed) >= 0.12
    dirs = (1, -1) if scan_both_directions else (int(seed_sgn),)
    w_mode_l = str(window_mode or "dev_2y").strip().lower()

    n_scanned = 0
    n_pass_h1 = 0
    n_pass_h2 = 0

    # Raw passing slots: (entry_idx, bar_idx, sgn)
    pass_entry_idx: list[int] = []
    pass_bar_idx: list[int] = []
    pass_sgn: list[int] = []

    for e_i, entry in enumerate(entries):
        sc = entry.cache
        n_bars = sc.n
        min_idx = max(int(min_warmup_bars), s_p + 3, w_bars, 6)
        if n_bars <= min_idx:
            continue

        # Window-mode calendar filter (for real epoch timestamps >= 1e9; synthetic 0-based epochs pass through)
        open_ts = sc.open_ts
        if int(open_ts[-1]) >= 1_000_000_000:
            is_mt4 = str(entry.market).strip().lower() == "mt4"
            if w_mode_l == "dev_2y":
                win_lo_ts = DEV_2Y_START_MT4_TS if is_mt4 else DEV_2Y_START_DOM_TS
                start_bar = max(min_idx, int(np.searchsorted(open_ts, win_lo_ts, side="left")))
            elif w_mode_l == "full_9y":
                win_lo_ts = FULL_9Y_START_MT4_TS if is_mt4 else FULL_9Y_START_DOM_TS
                start_bar = max(min_idx, int(np.searchsorted(open_ts, win_lo_ts, side="left")))
            else:
                start_bar = min_idx
        else:
            start_bar = min_idx

        if start_bar >= n_bars:
            continue

        mf = sc.get_sma(f_p)
        atr = sc.atr14
        idx_arr = np.arange(start_bar, n_bars, dtype=np.int64)
        a_vec = atr[idx_arr].astype(np.float64)
        bad_a = (~np.isfinite(a_vec)) | (a_vec <= 0.0)
        if bool(np.any(bad_a)):
            # P-09 FIX: Strictly causal forward-fill of prior positive ATR (ZERO future peeking beyond bar_idx!)
            valid_pos = np.isfinite(atr) & (atr > 0.0)
            idx_valid = np.where(valid_pos, np.arange(n_bars, dtype=np.int64), -1)
            last_valid_idx = np.maximum.accumulate(idx_valid)
            causal_atr = np.where(
                last_valid_idx >= 0,
                atr[np.maximum(last_valid_idx, 0)],
                1e-12,
            )
            a_vec = np.where(bad_a, np.maximum(causal_atr[idx_arr], 1e-12), a_vec)

        base_slope = (mf[idx_arr] - mf[idx_arr - 1]) / a_vec
        base_curv = ((mf[idx_arr] - mf[idx_arr - 1]) - (mf[idx_arr - 2] - mf[idx_arr - 3])) / a_vec

        for cand_sgn in dirs:
            d = float(cand_sgn)
            slope_cand = np.clip(d * base_slope, -6.0, 6.0)
            curv_cand = np.clip(d * base_curv, -6.0, 6.0)

            n_scanned += int(idx_arr.size)
            m_h1 = (slope_cand * slope_seed) >= -1e-6
            c_h1 = int(np.sum(m_h1))
            n_pass_h1 += c_h1
            if c_h1 == 0:
                continue

            if check_h2:
                m_h2 = m_h1 & ((curv_cand * curv_seed) >= -0.05)
            else:
                m_h2 = m_h1
            c_h2 = int(np.sum(m_h2))
            n_pass_h2 += c_h2
            if c_h2 == 0:
                continue

            kept_bars = idx_arr[m_h2]
            for b_i in kept_bars.tolist():
                pass_entry_idx.append(e_i)
                pass_bar_idx.append(int(b_i))
                pass_sgn.append(int(cand_sgn))

    n_total_pass = len(pass_bar_idx)
    if n_total_pass == 0:
        return [], n_scanned, n_pass_h1, n_pass_h2, 0, 0

    # If a massive multi-year low-TF scan produces > 30,000 passing bars, pre-thin evenly by local Block-I match
    max_exact_18d = 30_000
    if n_total_pass > max_exact_18d:
        quick_scores = np.empty(n_total_pass, dtype=np.float64)
        for k in range(n_total_pass):
            sc = entries[pass_entry_idx[k]].cache
            b = pass_bar_idx[k]
            d = float(pass_sgn[k])
            a_t = max(float(sc.atr14[b]), 1e-12)
            mf_v = sc.get_sma(f_p)
            mm_v = sc.get_sma(m_p)
            ms_v = sc.get_sma(s_p)
            s_v = np.clip(d * (mf_v[b] - mf_v[b - 1]) / a_t, -6.0, 6.0)
            c_v = np.clip(d * ((mf_v[b] - mf_v[b - 1]) - (mf_v[b - 2] - mf_v[b - 3])) / a_t, -6.0, 6.0)
            g_v = np.clip(d * (mf_v[b] - mm_v[b]) / a_t, -6.0, 6.0)
            fn_v = np.clip(d * (mm_v[b] - ms_v[b]) / a_t, -6.0, 6.0)
            quick_scores[k] = (
                abs(s_v - seed_x18[0])
                + abs(c_v - seed_x18[1])
                + abs(g_v - seed_x18[2])
                + 0.7 * abs(fn_v - seed_x18[4])
            )
        pick_k = np.argpartition(quick_scores, max_exact_18d)[:max_exact_18d]
        pass_entry_idx = [pass_entry_idx[i] for i in pick_k]
        pass_bar_idx = [pass_bar_idx[i] for i in pick_k]
        pass_sgn = [pass_sgn[i] for i in pick_k]
        n_total_pass = len(pass_bar_idx)

    # Compute exact 18D wide-context features for all passing slots (strictly <= bar_idx)
    X_pool = np.empty((n_total_pass, 18), dtype=np.float64)
    for k in range(n_total_pass):
        sc = entries[pass_entry_idx[k]].cache
        X_pool[k] = compute_wide_context_18d(sc, pass_bar_idx[k], pass_sgn[k], fms=target_fms)

    d_wide = _compute_wide_quantile_distances(X_pool, seed_x18)

    # Same-symbol causal non-overlap dedup (greedy by best D_wide_quantile so exact peak bars are preserved)
    order_wide = np.argsort(d_wide, kind="mergesort")
    chosen_by_entry: dict[int, list[int]] = {}
    chosen_by_sym_tf: dict[tuple[str, str, str], list[int]] = {}
    non_overlap_indices: list[int] = []
    min_gap_bars = max(1, int(non_overlap_bars))

    for idx_ord in order_wide.tolist():
        e_i = pass_entry_idx[idx_ord]
        b_i = pass_bar_idx[idx_ord]
        entry = entries[e_i]
        sc = entry.cache

        # 1. Enforce bar-index spacing on the same entry
        prev_bars = chosen_by_entry.get(e_i)
        if prev_bars and any(abs(b_i - pb) < min_gap_bars for pb in prev_bars):
            continue

        # 2. Enforce timestamp spacing across index + contract entries of the same (market, symbol, timeframe)
        sym_tf_key = (str(entry.market), str(entry.symbol), str(entry.timeframe))
        t_cur = int(sc.open_ts[b_i])
        eff_tf_sec = int(sc.tf_seconds) if int(sc.tf_seconds) > 0 else (
            int(sc.open_ts[b_i] - sc.open_ts[b_i - 1]) if b_i > 0 else 1
        )
        min_dt_sec = max(1, min_gap_bars * max(1, eff_tf_sec))
        prev_ts = chosen_by_sym_tf.get(sym_tf_key)
        if prev_ts and any(abs(t_cur - pt) < min_dt_sec for pt in prev_ts):
            continue

        chosen_by_entry.setdefault(e_i, []).append(b_i)
        chosen_by_sym_tf.setdefault(sym_tf_key, []).append(t_cur)
        non_overlap_indices.append(idx_ord)

    n_after_non_overlap = len(non_overlap_indices)
    top_pre_indices = non_overlap_indices[: max(1, int(top_pre_k))]
    n_top_pre = len(top_pre_indices)

    # Stage 3: Real-time 32D process trajectory rerank on Top-500 (elastic band=1 on Top-150)
    scored_twins: list[TwinCandidateStage1] = []
    for pre_rank, k_idx in enumerate(top_pre_indices):
        e_i = pass_entry_idx[k_idx]
        b_i = pass_bar_idx[k_idx]
        c_sgn = pass_sgn[k_idx]
        entry = entries[e_i]
        sc = entry.cache

        traj_32 = compute_process_trajectory_32d(sc, b_i, c_sgn, fms=target_fms)
        allow_el = pre_rank < int(elastic_top_k)
        comp = process_trajectory_distance(
            seed_t32,
            traj_32,
            allow_elastic_band1=allow_el,
            return_components=True,
        )
        assert isinstance(comp, dict)
        d_traj = float(comp["d_traj"])
        d_shape = float(comp["d_shape"])
        d_rhythm = float(comp["d_rhythm"])
        d_wq = float(d_wide[k_idx])
        d_fin = float(0.55 * d_traj + 0.45 * d_wq)

        t_star_open = int(sc.open_ts[b_i])
        t_star_close = int(sc.close_ts[b_i])
        hl_start_idx = max(0, b_i - w_bars)
        hl_start_ts = int(sc.open_ts[hl_start_idx])
        hl_end_ts = t_star_close
        dir_str = "long" if c_sgn > 0 else "short"
        cand_id = f"{entry.market}:{entry.contract_id}:{entry.timeframe}:{t_star_open}:{dir_str}:{f_p}-{m_p}-{s_p}"

        scored_twins.append(
            TwinCandidateStage1(
                rank=0,
                candidate_id=cand_id,
                market=entry.market,
                source_kind=entry.source_kind,
                symbol=entry.symbol,
                contract_id=entry.contract_id,
                timeframe=entry.timeframe,
                fms=target_fms,
                sgn=int(c_sgn),
                bar_idx=int(b_i),
                t_star=t_star_open,
                t_star_close=t_star_close,
                window_bars=int(w_bars),
                highlight_start_ts=hl_start_ts,
                highlight_end_ts=hl_end_ts,
                d_final=d_fin,
                d_traj=d_traj,
                d_shape=d_shape,
                d_rhythm=d_rhythm,
                d_wide_quantile=d_wq,
                features_18=X_pool[k_idx].copy(),
                trajectory_32=traj_32,
            )
        )

    scored_twins.sort(key=lambda c: (c.d_final, c.d_traj, c.t_star, c.candidate_id))
    return scored_twins, n_scanned, n_pass_h1, n_pass_h2, n_after_non_overlap, n_top_pre


def scan_stage1_twins(
    base_table: CompactBarBaseTable,
    *,
    seed_features_18: np.ndarray,
    seed_trajectory_32: np.ndarray,
    seed_fms: tuple[int, int, int],
    seed_sgn: int = 1,
    window_mode: str = "dev_2y",
    top_pre_k: int = 500,
    top_out_k: int = 20,
    elastic_top_k: int = 150,
    non_overlap_bars: int = 12,
    include_cross_scale_appendix: bool = False,
    scan_both_directions: bool = True,
    allowed_timeframes: Sequence[str] | None = None,
    allowed_markets: Sequence[str] | None = None,
    allowed_source_kinds: Sequence[str] | None = None,
    scarcity_threshold: float = SCARCITY_D_FINAL_THRESHOLD,
    min_true_twins: int = MIN_TRUE_TWINS_REQUIRED,
    min_warmup_bars: int = 65,
) -> Stage1ScanResult:
    """SOP v3.1 Stage-1 Zero-PnL Same-Scale Live Window Scan & 32D Trajectory Rerank.

    - Main pool hard-locks `fms == seed_fms` (`cross_scale_mixed_in_main_pool == 0`).
    - Triggers `status == "INSUFFICIENT_TRUE_TWINS"` when `< min_true_twins` or rank-`min_true_twins`
      `d_final > scarcity_threshold`, emitting ONLY true neighbors with `d_final <= scarcity_threshold`.
    """
    # Re-verify strict pre-2025 lock on every entry
    for entry in base_table.entries:
        _validate_entry_pre2025(entry)

    locked_fms = (int(seed_fms[0]), int(seed_fms[1]), int(seed_fms[2]))
    w_bars = resolve_trajectory_window_bars(locked_fms)
    seed_x18 = np.asarray(seed_features_18, dtype=np.float64).reshape(18)
    seed_t32 = np.asarray(seed_trajectory_32, dtype=np.float64).reshape(32)
    s_sgn = int(seed_sgn)
    if s_sgn not in (-1, 1):
        raise ValueError(f"seed_sgn must be +1 or -1, got {seed_sgn}")

    tf_filter = {_norm_tf(t) for t in allowed_timeframes} if allowed_timeframes is not None else None
    mkt_filter = {str(m).strip().lower() for m in allowed_markets} if allowed_markets is not None else None
    src_filter = {str(s).strip().lower() for s in allowed_source_kinds} if allowed_source_kinds is not None else None

    filtered_entries = [
        e
        for e in base_table.entries
        if (tf_filter is None or _norm_tf(e.timeframe) in tf_filter)
        and (mkt_filter is None or str(e.market).strip().lower() in mkt_filter)
        and (src_filter is None or str(e.source_kind).strip().lower() in src_filter)
    ]

    reranked, n_scanned, n_h1, n_h2, n_non_ov, n_top_pre = _scan_single_fms(
        filtered_entries,
        seed_x18=seed_x18,
        seed_t32=seed_t32,
        target_fms=locked_fms,
        seed_sgn=s_sgn,
        window_mode=window_mode,
        top_pre_k=top_pre_k,
        top_out_k=top_out_k,
        elastic_top_k=elastic_top_k,
        non_overlap_bars=non_overlap_bars,
        scan_both_directions=scan_both_directions,
        min_warmup_bars=min_warmup_bars,
    )

    min_req = max(1, int(min_true_twins))
    rank15_d = float(reranked[min_req - 1].d_final) if len(reranked) >= min_req else None
    is_scarce = (len(reranked) < min_req) or (rank15_d is not None and rank15_d > float(scarcity_threshold))

    if is_scarce:
        status = INSUFFICIENT_TRUE_TWINS_CODE
        true_only = [c for c in reranked if c.d_final <= float(scarcity_threshold)][: max(0, int(top_out_k))]
        emitted = [
            TwinCandidateStage1(
                rank=r_i + 1,
                candidate_id=c.candidate_id,
                market=c.market,
                source_kind=c.source_kind,
                symbol=c.symbol,
                contract_id=c.contract_id,
                timeframe=c.timeframe,
                fms=c.fms,
                sgn=c.sgn,
                bar_idx=c.bar_idx,
                t_star=c.t_star,
                t_star_close=c.t_star_close,
                window_bars=c.window_bars,
                highlight_start_ts=c.highlight_start_ts,
                highlight_end_ts=c.highlight_end_ts,
                d_final=c.d_final,
                d_traj=c.d_traj,
                d_shape=c.d_shape,
                d_rhythm=c.d_rhythm,
                d_wide_quantile=c.d_wide_quantile,
                features_18=c.features_18,
                trajectory_32=c.trajectory_32,
            )
            for r_i, c in enumerate(true_only)
        ]
        r15_str = "N/A" if rank15_d is None else f"{rank15_d:.4f}"
        scarcity_msg = (
            f"同尺标 {locked_fms} 在 {window_mode} 窗口内真同类不足"
            f"（仅 {len(true_only)} 条满足 D_final <= {scarcity_threshold:.2f}，"
            f"第 {min_req} 名 D_final={r15_str}），已拒绝远距拼凑，"
            f"建议扩扫 full_9y (2016-2024) 窗口。"
        )
    else:
        status = "OK"
        emitted = [
            TwinCandidateStage1(
                rank=r_i + 1,
                candidate_id=c.candidate_id,
                market=c.market,
                source_kind=c.source_kind,
                symbol=c.symbol,
                contract_id=c.contract_id,
                timeframe=c.timeframe,
                fms=c.fms,
                sgn=c.sgn,
                bar_idx=c.bar_idx,
                t_star=c.t_star,
                t_star_close=c.t_star_close,
                window_bars=c.window_bars,
                highlight_start_ts=c.highlight_start_ts,
                highlight_end_ts=c.highlight_end_ts,
                d_final=c.d_final,
                d_traj=c.d_traj,
                d_shape=c.d_shape,
                d_rhythm=c.d_rhythm,
                d_wide_quantile=c.d_wide_quantile,
                features_18=c.features_18,
                trajectory_32=c.trajectory_32,
            )
            for r_i, c in enumerate(reranked[: max(0, int(top_out_k))])
        ]
        scarcity_msg = ""

    # Optional cross-scale appendix (physically isolated from main pool)
    cross_appendix: list[TwinCandidateStage1] = []
    if include_cross_scale_appendix and filtered_entries:
        app_raw: list[TwinCandidateStage1] = []
        for other_fms in STANDARD_FMS_LADDERS:
            if other_fms == locked_fms:
                continue
            oth_res, *_ = _scan_single_fms(
                filtered_entries,
                seed_x18=seed_x18,
                seed_t32=seed_t32,
                target_fms=other_fms,
                seed_sgn=s_sgn,
                window_mode=window_mode,
                top_pre_k=min(120, top_pre_k),
                top_out_k=min(5, top_out_k),
                elastic_top_k=min(50, elastic_top_k),
                non_overlap_bars=non_overlap_bars,
                scan_both_directions=scan_both_directions,
                min_warmup_bars=min_warmup_bars,
            )
            app_raw.extend(oth_res[: min(5, top_out_k)])
        app_raw.sort(key=lambda c: (c.d_final, c.d_traj, c.t_star, c.candidate_id))
        cross_appendix = [
            TwinCandidateStage1(
                rank=r_i + 1,
                candidate_id=c.candidate_id,
                market=c.market,
                source_kind=c.source_kind,
                symbol=c.symbol,
                contract_id=c.contract_id,
                timeframe=c.timeframe,
                fms=c.fms,
                sgn=c.sgn,
                bar_idx=c.bar_idx,
                t_star=c.t_star,
                t_star_close=c.t_star_close,
                window_bars=c.window_bars,
                highlight_start_ts=c.highlight_start_ts,
                highlight_end_ts=c.highlight_end_ts,
                d_final=c.d_final,
                d_traj=c.d_traj,
                d_shape=c.d_shape,
                d_rhythm=c.d_rhythm,
                d_wide_quantile=c.d_wide_quantile,
                features_18=c.features_18,
                trajectory_32=c.trajectory_32,
            )
            for r_i, c in enumerate(app_raw[: min(10, max(1, int(top_out_k)))])
        ]

    # Seed vs Top-10 pure geometric parity summary (ZERO PnL fields)
    top10 = emitted[:10]
    if top10:
        t10_x = np.stack([c.features_18 for c in top10], axis=0)
        seed_vs_top10 = {
            "n_compared": len(top10),
            "seed_f_slope_norm": round(float(seed_x18[0]), 6),
            "top10_mean_f_slope_norm": round(float(np.mean(t10_x[:, 0])), 6),
            "seed_f_curv_norm": round(float(seed_x18[1]), 6),
            "top10_mean_f_curv_norm": round(float(np.mean(t10_x[:, 1])), 6),
            "seed_fm_gap_norm": round(float(seed_x18[2]), 6),
            "top10_mean_fm_gap_norm": round(float(np.mean(t10_x[:, 2])), 6),
            "seed_fan_order_score": round(float(seed_x18[4]), 6),
            "top10_mean_fan_order_score": round(float(np.mean(t10_x[:, 4])), 6),
            "top10_mean_d_traj": round(float(np.mean([c.d_traj for c in top10])), 6),
            "top10_mean_d_shape": round(float(np.mean([c.d_shape for c in top10])), 6),
            "top10_mean_d_rhythm": round(float(np.mean([c.d_rhythm for c in top10])), 6),
            "top10_mean_d_wide_quantile": round(float(np.mean([c.d_wide_quantile for c in top10])), 6),
            "top10_mean_d_final": round(float(np.mean([c.d_final for c in top10])), 6),
        }
    else:
        seed_vs_top10 = {
            "n_compared": 0,
            "seed_f_slope_norm": round(float(seed_x18[0]), 6),
            "top10_mean_f_slope_norm": None,
            "seed_f_curv_norm": round(float(seed_x18[1]), 6),
            "top10_mean_f_curv_norm": None,
            "seed_fm_gap_norm": round(float(seed_x18[2]), 6),
            "top10_mean_fm_gap_norm": None,
            "seed_fan_order_score": round(float(seed_x18[4]), 6),
            "top10_mean_fan_order_score": None,
            "top10_mean_d_traj": None,
            "top10_mean_d_shape": None,
            "top10_mean_d_rhythm": None,
            "top10_mean_d_wide_quantile": None,
            "top10_mean_d_final": None,
        }

    funnel = ScanFunnelCounts(
        window_mode=str(window_mode),
        locked_fms=locked_fms,
        n_same_fms_scanned=int(n_scanned),
        n_pass_h_sign1_slope=int(n_h1),
        n_pass_h_sign2_curv=int(n_h2),
        n_after_causal_non_overlap=int(n_non_ov),
        n_top500_for_traj=int(n_top_pre),
        n_top20_emitted=len(emitted),
        cross_scale_mixed_in_main_pool=0,
    )

    return Stage1ScanResult(
        status=status,
        locked_fms=locked_fms,
        trajectory_window_bars=int(w_bars),
        window_mode=str(window_mode),
        funnel=funnel,
        rank15_d_final=rank15_d,
        scarcity_threshold=float(scarcity_threshold),
        scarcity_message=scarcity_msg,
        top_twins=emitted,
        cross_scale_appendix=cross_appendix,
        seed_vs_top10_geometry=seed_vs_top10,
    )
