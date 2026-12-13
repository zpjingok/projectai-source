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
   - Applies the seed phase envelope when active, then deduplicates in close-time order.
   - Scores the retained 84D trajectories, causal 18D wide distances and consensus positive FSM locks.
     The rigid trajectory cap and causal tail gate run before micro-elastic refinement.
   - Emits only candidates inside the applicable combined distance cap. Reports `INSUFFICIENT_TRUE_TWINS`
     when fewer than the requested minimum meet the cap.
   - Physically ZERO post-hoc PnL / outcome / exit fields anywhere in Stage-1 outputs.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, NamedTuple, Sequence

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
    TRAJ_DOMINANT_W_TRAJ,
    TRAJ_DOMINANT_W_WIDE,
    TRAJ_NO_FSM_W_TRAJ,
    TRAJ_NO_FSM_W_WIDE,
    SeriesFeatureCache,
    build_seed_phase_envelope,
    compute_phase_invariants,
    compute_phase_invariants_batch,
    compute_positive_fsm_and_combined_distances,
    compute_process_trajectory_84d,
    compute_process_trajectory_84d_batch,
    compute_wide_context_18d,
    evaluate_phase_envelope_mask,
    process_trajectory_distance,
    process_trajectory_distance_batch,
    resolve_near_trajectory_window_bars,
    resolve_trajectory_window_bars,
    summarize_trajectory_derivatives,
)

TWIN_GATE_Q_FINAL: float = 0.02
TWIN_GATE_Q_TRAJ: float = 0.03
# d=r/(r+c) half-saturation midpoint (raw error == saturation scale <=> d == 0.5): OOD guard on trajectory
TRAJ_HALF_SATURATION_CAP: float = 0.50
SCARCITY_D_FINAL_THRESHOLD: float = 0.38  # legacy: only used when a caller passes it explicitly
# Zero-magic default D_final cap: trajectory at half-saturation midpoint (0.50) + wide term at the uniform-null
# expected |U1-U2| = 1/3, weighted by production weights 0.65/0.20 (FSM term 0). = 0.391667.
DERIVED_TRUE_TWIN_D_FINAL_CAP: float = (
    TRAJ_DOMINANT_W_TRAJ * TRAJ_HALF_SATURATION_CAP + TRAJ_DOMINANT_W_WIDE / 3.0
)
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
    dominant_start_ts: int | None = None
    dominant_end_excl: int | None = None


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
        # Preserve post-dominant real contract bars (< DESIGN_2025_START_TS) strictly for natural exit
        # settlement of positions opened during `[dom_start_ts, dom_end_excl)`; new signals remain
        # hard-locked to `[dominant_start_ts, dominant_end_excl)` on CompactBarEntry.
        if not bool(np.any((o_ts >= dom_start_ts) & (o_ts < dom_end_excl) & (c_ts < DESIGN_2025_START_TS))):
            continue
        keep_pre2025 = c_ts < DESIGN_2025_START_TS
        sliced = _dedup_sort_filter_pre2025(
            o_ts[keep_pre2025], c_ts[keep_pre2025], o[keep_pre2025], h[keep_pre2025], l[keep_pre2025], c[keep_pre2025],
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
                dominant_start_ts=dom_start_ts,
                dominant_end_excl=dom_end_excl,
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
                "dominant_start_ts": e.dominant_start_ts,
                "dominant_end_excl": e.dominant_end_excl,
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
                    dominant_start_ts=em.get("dominant_start_ts"),
                    dominant_end_excl=em.get("dominant_end_excl"),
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
                "dom_cutoff_ts": int(DESIGN_2025_START_TS),
                "mt4_cutoff_ts": int(MT4_2025_START_BEIJING_SERVER_TS),
                "dom_syms": list(dom_syms),
                "mt4_syms": list(mt4_syms),
                "dom_tfs": list(dom_tfs),
                "mt4_tfs": list(mt4_tfs),
                "include_index": bool(include_index),
                "include_contracts": bool(include_contracts),
                **({"contract_dominance_version": 1} if include_contracts else {}),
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
    trajectory_84: np.ndarray
    d_fsm: float = 0.0
    representative_confirmed_at: int = 0
    nearest_anchor_id: str = ""
    wave_first_eligible_ts: int = 0
    wave_span_bars: int = 1

    @property
    def trajectory_32(self) -> np.ndarray:
        """Backward-compatible property alias pointing to the 84D K-MA dual-scale trajectory."""
        return self.trajectory_84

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
            "representative_confirmed_at": self.representative_confirmed_at,
            "wave_first_eligible_ts": self.wave_first_eligible_ts,
            "wave_span_bars": self.wave_span_bars,
            "window_bars": int(self.window_bars),
            "highlight_start_ts": int(self.highlight_start_ts),
            "highlight_end_ts": int(self.highlight_end_ts),
            "d_final": round(float(self.d_final), 6),
            "d_traj": round(float(self.d_traj), 6),
            "d_shape": round(float(self.d_shape), 6),
            "d_rhythm": round(float(self.d_rhythm), 6),
            "d_wide_quantile": round(float(self.d_wide_quantile), 6),
            "d_fsm": round(float(self.d_fsm), 6),
            "nearest_anchor_id": str(self.nearest_anchor_id),
            "features_18": [round(float(v), 6) for v in self.features_18.tolist()],
            "trajectory_84": [round(float(v), 6) for v in self.trajectory_84.tolist()],
            "trajectory_derivatives": {
                k: round(float(v), 6)
                for k, v in summarize_trajectory_derivatives(self.trajectory_84).items()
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
    n_pass_phase_envelope: int = 0
    n_evaluated_for_traj: int = 0
    seed_phase_envelope: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_mode": self.window_mode,
            "locked_fms": [int(x) for x in self.locked_fms],
            "n_same_fms_scanned": int(self.n_same_fms_scanned),
            "n_pass_h_sign1_slope": int(self.n_pass_h_sign1_slope),
            "n_pass_h_sign2_curv": int(self.n_pass_h_sign2_curv),
            "n_pass_phase_envelope": int(self.n_pass_phase_envelope),
            "n_after_causal_non_overlap": int(self.n_after_causal_non_overlap),
            "n_evaluated_for_traj": int(self.n_evaluated_for_traj),
            "n_top500_for_traj": int(self.n_top500_for_traj),
            "n_top20_emitted": int(self.n_top20_emitted),
            "cross_scale_mixed_in_main_pool": int(self.cross_scale_mixed_in_main_pool),
            "seed_phase_envelope": dict(self.seed_phase_envelope),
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
    seed_phase_envelope: dict[str, Any] = field(default_factory=dict)

    def to_stage1_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "locked_fms": [int(x) for x in self.locked_fms],
            "trajectory_window_bars": int(self.trajectory_window_bars),
            "trajectory_near_window_bars": int(resolve_near_trajectory_window_bars(self.locked_fms)),
            "window_mode": self.window_mode,
            "funnel": self.funnel.to_dict(),
            "seed_phase_envelope": dict(self.seed_phase_envelope),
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


def _extract_anchor_traj84(anchor: Mapping[str, Any]) -> np.ndarray:
    raw = anchor.get("trajectory_84")
    if raw is None:
        raw = anchor.get("trajectory_32")
    if raw is None:
        raise KeyError("Anchor mapping missing 'trajectory_84' (or legacy 'trajectory_32').")
    return np.asarray(raw, dtype=np.float64).reshape(84)


def _resolve_envelope_from_anchors(
    anchor_list: Sequence[Mapping[str, Any]],
    fms: tuple[int, int, int],
    explicit_envelope: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if explicit_envelope is not None and len(explicit_envelope) > 0:
        return dict(explicit_envelope)
    if len(anchor_list) < 3:
        return build_seed_phase_envelope([])
    invs: list[dict[str, float]] = []
    for a in anchor_list:
        pi = a.get("phase_invariants")
        if isinstance(pi, Mapping) and all(k in pi for k in ("kf_t", "km_t", "pull_min_kf", "min_wick_s", "max_bar_tr")):
            invs.append({str(k): float(v) for k, v in pi.items()})
        elif a.get("cache") is not None and "anchor_idx" in a:
            invs.append(
                compute_phase_invariants(
                    a["cache"],
                    int(a["anchor_idx"]),
                    int(a.get("sgn", 1)),
                    fms=fms,
                )
            )
    if len(invs) == len(anchor_list) and len(invs) >= 3:
        return build_seed_phase_envelope(invs)
    return build_seed_phase_envelope([])


def _causal_tail_gate(
    cts: np.ndarray,
    bg_final: np.ndarray,
    bg_traj: np.ndarray,
    val_final: np.ndarray,
    val_traj: np.ndarray,
    q_final: float | np.ndarray,
    q_traj: float | np.ndarray,
    target_count: int,
) -> np.ndarray:
    """Expanding-prefix quantile gate (strictly causal): row i is judged against the ceil(q*j)-th smallest bg_* among
    the j rows with cts <= cts[i] (ties inserted together). In early prefixes the tail widens to
    accommodate up to target_count rows, capped at the median. Fenwick tree: O(n log n * k)."""
    n, k = bg_final.shape
    out = np.ones((n, k), dtype=bool)
    if n == 0:
        return out
    qf = np.broadcast_to(np.asarray(q_final, dtype=np.float64), (n,))
    qt = np.broadcast_to(np.asarray(q_traj, dtype=np.float64), (n,))
    order = np.argsort(cts, kind="stable")
    LOG = 1 << int(n).bit_length()

    def _ranks(col: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        srt = np.argsort(col, kind="stable")
        rk = np.empty(n, dtype=np.int64)
        rk[srt] = np.arange(1, n + 1)
        return rk, col[srt]

    for a in range(k):
        rf, vf = _ranks(np.asarray(bg_final[:, a], dtype=np.float64))
        rt, vt = _ranks(np.asarray(bg_traj[:, a], dtype=np.float64))
        tf_tree = [0] * (n + 1)
        tt_tree = [0] * (n + 1)

        def _add(tree: list[int], i: int) -> None:
            while i <= n:
                tree[i] += 1
                i += i & -i

        def _kth(tree: list[int], kk: int) -> int:
            pos, step = 0, LOG
            while step:
                nx = pos + step
                if nx <= n and tree[nx] < kk:
                    pos = nx
                    kk -= tree[nx]
                step >>= 1
            return pos  # 0-based index into sorted values

        i = 0
        while i < n:
            j = i
            while j < n and cts[order[j]] == cts[order[i]]:
                _add(tf_tree, int(rf[order[j]]))
                _add(tt_tree, int(rt[order[j]]))
                j += 1
            prefix_floor = min(target_count, (j + 1) // 2)
            for r in order[i:j]:
                thr_f = vf[_kth(tf_tree, max(int(np.ceil(qf[r] * j)), prefix_floor, 1))]
                thr_t = vt[_kth(tt_tree, max(int(np.ceil(qt[r] * j)), prefix_floor, 1))]
                out[r, a] = bool(val_final[r, a] <= thr_f and val_traj[r, a] <= thr_t)
            i = j
    return out


def _default_true_twin_cap(anchor_fsm: np.ndarray) -> float:
    if np.any(anchor_fsm > 1e-9):
        return DERIVED_TRUE_TWIN_D_FINAL_CAP
    return TRAJ_NO_FSM_W_TRAJ * TRAJ_HALF_SATURATION_CAP + TRAJ_NO_FSM_W_WIDE / 3.0


def _score_true_twin_pairs(
    cts: np.ndarray,
    scan_cts: np.ndarray,
    envelope_pass_cts: np.ndarray,
    trajectories: np.ndarray,
    anchors: np.ndarray,
    components: tuple[np.ndarray, np.ndarray, np.ndarray],
    d_wide: np.ndarray,
    candidate_fsm: np.ndarray,
    anchor_fsm: np.ndarray,
    target_count: int,
    *,
    envelope_active: bool,
    elastic: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Score candidate-anchor pairs in place and return final distance, FSM distance, and rigid eligibility."""
    d_traj, d_shape, d_rhythm = components
    d_final, d_fsm, _ = compute_positive_fsm_and_combined_distances(
        d_traj, d_wide, candidate_fsm, anchor_fsm,
    )
    env_rate = np.ones(len(cts), dtype=np.float64)
    if envelope_active:
        n_pass = np.searchsorted(np.sort(envelope_pass_cts), cts, side="right")
        n_scan = np.searchsorted(np.sort(scan_cts), cts, side="right")
        env_rate = np.clip(n_pass / np.maximum(n_scan, 1), 1e-6, 1.0)
    eligible = _causal_tail_gate(
        cts, d_final, d_traj, d_final, d_traj,
        np.minimum(0.50, TWIN_GATE_Q_FINAL / env_rate),
        np.minimum(0.50, TWIN_GATE_Q_TRAJ / env_rate),
        target_count,
    )
    eligible &= d_traj <= TRAJ_HALF_SATURATION_CAP
    if elastic:
        # Pairs compete only against their historical prefixes. Refine only eligible pairs.
        for row, anchor in np.argwhere(eligible):
            comp = process_trajectory_distance(
                anchors[anchor], trajectories[row], allow_elastic_band1=True, return_components=True,
            )
            assert isinstance(comp, dict)
            if comp["d_traj"] <= d_traj[row, anchor]:
                d_traj[row, anchor] = comp["d_traj"]
                d_shape[row, anchor] = comp["d_shape"]
                d_rhythm[row, anchor] = comp["d_rhythm"]
        d_final, d_fsm, _ = compute_positive_fsm_and_combined_distances(
            d_traj, d_wide, candidate_fsm, anchor_fsm,
        )
    return d_final, d_fsm, eligible


def _mounted_anchor_fsm(
    anchors: Sequence[Mapping[str, Any]], n_fsms: int,
) -> np.ndarray:
    if not n_fsms or not anchors:
        return np.zeros((len(anchors), 0), dtype=np.float64)
    return np.vstack([
        np.asarray(a.get("fsm_vec", np.zeros(n_fsms)), dtype=np.float64).reshape(n_fsms)
        for a in anchors
    ])


WAVE_HYSTERESIS_MARGIN = 0.03


class WaveConfirmation(NamedTuple):
    confirmed_at: int
    wave_first_eligible_ts: int
    wave_span_bars: int


def _confirmed_representatives(entries, eligible_rows, width, *, grace_rows=(),
                               max_wave_bars=36, wave_mode="natural"):
    """Resolve strict candidates on each observed bar clock. Grace rows never compete."""
    from ..exit_learner import normalize_underlying_symbol

    if wave_mode not in ("natural", "fixed_window") or width < 1 or max_wave_bars < 1:
        raise ValueError("Invalid wave mode or bar count")
    fixed = width == 1 or wave_mode == "fixed_window"
    streams = {}
    keys = []
    for entry in entries:
        market = entry.market.strip().lower()
        symbol = entry.symbol.strip()
        symbol = (normalize_underlying_symbol(symbol).upper() if market == "domestic"
                  else symbol.upper().removeprefix("MT4:"))
        key = (market, symbol, entry.timeframe)
        keys.append(key)
        streams.setdefault(key, []).append(entry.cache.close_ts)
    clocks = {key: np.unique(np.concatenate(parts)) for key, parts in streams.items()}
    grace = {}
    for entry_idx, close, direction in grace_rows:
        grace.setdefault((keys[entry_idx], direction), set()).add(int(close))
    groups = {}
    for idx, entry_idx, close, direction, distance, traj in eligible_rows:
        by_close = groups.setdefault((keys[entry_idx], direction), {})
        rank = (distance, traj, int(close), entries[entry_idx].contract_id, idx)
        if close not in by_close or rank < by_close[close]:
            by_close[close] = rank

    confirmed = {}
    for group, by_close in groups.items():
        clock = clocks[group[0]]
        closes = sorted(by_close)
        positions = clock.searchsorted(closes)
        grace_closes = grace.get(group, frozenset())
        i = 0
        while i < len(closes):
            start = last = int(positions[i])
            limit = start + (width if fixed else max_wave_bars) - 1
            winner = by_close[closes[i]]
            i += 1
            while i < len(closes) and positions[i] <= limit:
                pos = int(positions[i])
                if not fixed and pos != last + 1:
                    if pos != last + 2 or clock[last + 1] not in grace_closes:
                        break
                winner = min(winner, by_close[closes[i]])
                last = pos
                i += 1
            end = limit
            if not fixed and last < limit:
                end = last + 1
                if end < min(limit, len(clock)) and clock[end] in grace_closes:
                    end += 1
            if end >= len(clock):
                break
            confirmed[winner[-1]] = WaveConfirmation(int(clock[end]), int(clock[start]), last - start + 1)
    return confirmed


def _scan_single_fms(
    entries: Sequence[CompactBarEntry],
    *,
    scarcity_threshold: float | None = None,
    seed_x18: np.ndarray,
    seed_t84: np.ndarray | None = None,
    seed_t32: np.ndarray | None = None,
    target_fms: tuple[int, int, int],
    seed_sgn: int,
    window_mode: str,
    top_pre_k: int,
    top_out_k: int,
    elastic_top_k: int,
    non_overlap_bars: int,
    wave_mode: str = "natural",
    scan_both_directions: bool,
    min_warmup_bars: int,
    seed_anchors: Sequence[Mapping[str, Any]] | None = None,
    mounted_fsm_ids: Sequence[str] = (),
    seed_phase_envelope: Mapping[str, Any] | None = None,
) -> tuple[list[TwinCandidateStage1], int, int, int, int, int, int, dict[str, Any]]:
    """Run same-scale unified multi-anchor scan (NO Top-500 static truncation; NO H-Sign1/2 hard kill gates):
    - Applies zero-magic-number Seed Cluster Phase Envelope when `M >= 3`.
    - Evaluates 100% of causal non-overlapping candidates on the full `84D (7x12)` K-MA coupled trajectory
      with trajectory-dominant weights and optional band=1 refinement on eligible candidate-anchor pairs.
      `elastic_top_k` is a legacy switch. Positive values enable refinement.
    """
    from .strategy_native_distiller import (
        FSM_FEATURE_REGISTRY,
        _compute_causal_quantile_wide_distances,
    )

    _ = top_pre_k  # Abolished: Top-500 static truncation is no longer applied; retained in signature for compat.
    f_p, m_p, s_p = int(target_fms[0]), int(target_fms[1]), int(target_fms[2])
    w_bars = resolve_trajectory_window_bars(target_fms)
    dirs = (1, -1) if scan_both_directions else (int(seed_sgn),)
    w_mode_l = str(window_mode or "dev_2y").strip().lower()
    fsm_ids = tuple(dict.fromkeys(str(fid) for fid in mounted_fsm_ids if str(fid) in FSM_FEATURE_REGISTRY))

    seed_traj_vec = seed_t84 if seed_t84 is not None else seed_t32
    if seed_traj_vec is None:
        raise ValueError("_scan_single_fms requires seed_t84 (or legacy seed_t32).")

    if seed_anchors and len(seed_anchors) > 0:
        anchor_list = list(seed_anchors)
    else:
        anchor_list = [
            {
                "anchor_id": "seed_0",
                "features_18": np.asarray(seed_x18, dtype=np.float64).reshape(18),
                "trajectory_84": np.asarray(seed_traj_vec, dtype=np.float64).reshape(84),
                "fsm_vec": np.zeros(len(fsm_ids), dtype=np.float64),
                "sgn": int(seed_sgn),
            }
        ]
    k_anc = len(anchor_list)
    anchor_ids = [str(a.get("anchor_id") or f"seed_{idx_a}") for idx_a, a in enumerate(anchor_list)]
    A18 = np.vstack([np.asarray(a["features_18"], dtype=np.float64).reshape(18) for a in anchor_list])
    A84 = np.vstack([_extract_anchor_traj84(a) for a in anchor_list])  # (K, 84)
    F_A = _mounted_anchor_fsm(anchor_list, len(fsm_ids))

    envelope = _resolve_envelope_from_anchors(anchor_list, target_fms, explicit_envelope=seed_phase_envelope)
    env_active = bool(envelope.get("active", False))

    n_scanned = 0
    n_pass_env = 0
    e_chunks: list[np.ndarray] = []
    b_chunks: list[np.ndarray] = []
    sgn_chunks: list[np.ndarray] = []
    cts_chunks: list[np.ndarray] = []
    t84_chunks: list[np.ndarray] = []
    scan_cts_chunks: list[np.ndarray] = []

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

        # WO-02 Warmup Hard Lock: never emit candidates from contract warmup prefix or post-dominant tail
        end_bar = n_bars
        if entry.dominant_start_ts is not None:
            dom_start_idx = int(np.searchsorted(open_ts, int(entry.dominant_start_ts), side="left"))
            start_bar = max(start_bar, dom_start_idx)
        if entry.dominant_end_excl is not None:
            dom_end_idx = int(np.searchsorted(open_ts, int(entry.dominant_end_excl), side="left"))
            end_bar = min(end_bar, dom_end_idx)

        if start_bar >= end_bar:
            continue

        idx_arr = np.arange(start_bar, end_bar, dtype=np.int64)
        n_loc = int(idx_arr.size)

        for cand_sgn in dirs:
            n_scanned += n_loc
            if env_active:
                scan_cts_chunks.append(sc.close_ts[idx_arr])
            sgn_arr_loc = np.full(n_loc, int(cand_sgn), dtype=np.int64)
            if env_active:
                inv_loc = compute_phase_invariants_batch(sc, idx_arr, sgn_arr_loc, fms=target_fms)
                keep_env = evaluate_phase_envelope_mask(inv_loc, envelope)
                idx_kept = idx_arr[keep_env]
            else:
                idx_kept = idx_arr

            n_kept = int(idx_kept.size)
            if n_kept == 0:
                continue
            n_pass_env += n_kept
            sgn_kept = np.full(n_kept, int(cand_sgn), dtype=np.int8)
            t84_loc = compute_process_trajectory_84d_batch(sc, idx_kept, sgn_kept, fms=target_fms)
            e_chunks.append(np.full(n_kept, e_i, dtype=np.int32))
            b_chunks.append(idx_kept)
            sgn_chunks.append(sgn_kept)
            cts_chunks.append(sc.close_ts[idx_kept].astype(np.int64))
            t84_chunks.append(t84_loc)

    n_pass_h1 = n_scanned
    n_pass_h2 = n_scanned
    if n_scanned == 0 or not b_chunks:
        return [], n_scanned, n_pass_h1, n_pass_h2, n_pass_env, 0, 0, envelope

    pass_entry_arr = np.concatenate(e_chunks)
    pass_bar_arr = np.concatenate(b_chunks)
    pass_sgn_arr = np.concatenate(sgn_chunks)
    pass_cts_arr = np.concatenate(cts_chunks)
    T84_pool = np.vstack(t84_chunks)  # (n_total_pass, 84)

    # Vectorized 84D K-MA trajectory distance across ALL envelope-passing bars first (trajectory-dominant!)
    d_traj_eval, d_shape_eval, d_rhythm_eval = process_trajectory_distance_batch(T84_pool, A84)

    n_eval = len(pass_bar_arr)
    pass_entry_idx = pass_entry_arr.tolist()
    pass_bar_idx = pass_bar_arr.tolist()
    pass_sgn = pass_sgn_arr.tolist()
    X_eval = np.empty((n_eval, 18), dtype=np.float64)
    for idx in range(n_eval):
        sc = entries[pass_entry_idx[idx]].cache
        X_eval[idx] = compute_wide_context_18d(sc, pass_bar_idx[idx], pass_sgn[idx], fms=target_fms)
    cts_eval = pass_cts_arr
    d_wide_eval = _compute_causal_quantile_wide_distances(X_eval, A18, cts_eval)

    # Evaluate mounted FSMs on ALL `n_eval` candidates grouped by entry (each series context computed once)
    if fsm_ids:
        F_X = np.zeros((n_eval, len(fsm_ids)), dtype=np.float64)
        by_entry_eval: dict[int, list[tuple[int, int, int]]] = {}
        for k_idx in range(n_eval):
            by_entry_eval.setdefault(pass_entry_idx[k_idx], []).append(
                (k_idx, pass_bar_idx[k_idx], pass_sgn[k_idx])
            )
        for e_i, rows_e in by_entry_eval.items():
            sc = entries[e_i].cache
            queries_e = [(b_i, c_sgn) for _, b_i, c_sgn in rows_e]
            ev_positions_e = [ep for ep, _, _ in rows_e]
            for f_j, fid in enumerate(fsm_ids):
                vals = FSM_FEATURE_REGISTRY[fid].extract_fn(sc, queries_e, target_fms)
                for loc_m, ep in enumerate(ev_positions_e):
                    F_X[ep, f_j] = float(vals[loc_m])
    else:
        F_X = np.zeros((n_eval, 0), dtype=np.float64)

    d_final_eval, d_fsm_eval, gate_ok = _score_true_twin_pairs(
        cts_eval, np.concatenate(scan_cts_chunks) if env_active else cts_eval,
        pass_cts_arr, T84_pool, A84, (d_traj_eval, d_shape_eval, d_rhythm_eval),
        d_wide_eval, F_X, F_A, max(1, int(top_out_k)),
        envelope_active=env_active, elastic=elastic_top_k > 0,
    )
    d_gated = np.where(gate_ok, d_final_eval, np.inf)
    best_k_arr = np.argmin(d_gated, axis=1)
    keep_arr = np.isfinite(d_gated[np.arange(n_eval), best_k_arr])
    row_idx = np.arange(n_eval, dtype=np.int64)
    best_d_fin_arr = d_final_eval[row_idx, best_k_arr]
    best_d_tr_arr = d_traj_eval[row_idx, best_k_arr]
    best_d_sh_arr = d_shape_eval[row_idx, best_k_arr]
    best_d_rh_arr = d_rhythm_eval[row_idx, best_k_arr]
    best_d_wq_arr = d_wide_eval[row_idx, best_k_arr]
    best_d_fs_arr = d_fsm_eval[row_idx, best_k_arr]

    cap = _default_true_twin_cap(F_A) if scarcity_threshold is None else scarcity_threshold
    confirmed = _confirmed_representatives(entries, (
        (i, pass_entry_idx[i], cts_eval[i], pass_sgn[i], best_d_fin_arr[i], best_d_tr_arr[i])
        for i in np.flatnonzero(keep_arr & (best_d_fin_arr <= cap))
    ), non_overlap_bars, max_wave_bars=max(36, 3 * f_p), wave_mode=wave_mode, grace_rows=(
        (pass_entry_idx[i], cts_eval[i], pass_sgn[i])
        for i in np.flatnonzero(keep_arr & (best_d_fin_arr > cap)
                                & (best_d_fin_arr <= cap + WAVE_HYSTERESIS_MARGIN))
    ))
    n_after_non_overlap = len(confirmed)
    scored_twins: list[TwinCandidateStage1] = []
    for ev_pos, confirmation in confirmed.items():
        k_idx = ev_pos
        e_i = pass_entry_idx[k_idx]
        b_i = pass_bar_idx[k_idx]
        c_sgn = pass_sgn[k_idx]
        entry = entries[e_i]
        sc = entry.cache
        k_best = int(best_k_arr[ev_pos])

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
                representative_confirmed_at=confirmation.confirmed_at,
                wave_first_eligible_ts=confirmation.wave_first_eligible_ts,
                wave_span_bars=confirmation.wave_span_bars,
                window_bars=int(w_bars),
                highlight_start_ts=hl_start_ts,
                highlight_end_ts=hl_end_ts,
                d_final=float(best_d_fin_arr[ev_pos]),
                d_traj=float(best_d_tr_arr[ev_pos]),
                d_shape=float(best_d_sh_arr[ev_pos]),
                d_rhythm=float(best_d_rh_arr[ev_pos]),
                d_wide_quantile=float(best_d_wq_arr[ev_pos]),
                d_fsm=float(best_d_fs_arr[ev_pos]),
                nearest_anchor_id=anchor_ids[k_best],
                features_18=X_eval[ev_pos].copy(),
                trajectory_84=T84_pool[ev_pos].copy(),
            )
        )

    scored_twins.sort(key=lambda c: (c.d_final, c.d_traj, c.t_star, c.candidate_id))
    return scored_twins, n_scanned, n_pass_h1, n_pass_h2, n_pass_env, n_after_non_overlap, n_eval, envelope


def scan_stage1_twins(
    base_table: CompactBarBaseTable,
    *,
    seed_features_18: np.ndarray,
    seed_trajectory_84: np.ndarray | None = None,
    seed_trajectory_32: np.ndarray | None = None,
    seed_fms: tuple[int, int, int],
    seed_sgn: int = 1,
    window_mode: str = "dev_2y",
    top_pre_k: int = 500,
    top_out_k: int = 20,
    elastic_top_k: int = 150,
    non_overlap_bars: int = 12,
    wave_mode: str = "natural",
    include_cross_scale_appendix: bool = False,
    scan_both_directions: bool = True,
    allowed_timeframes: Sequence[str] | None = None,
    allowed_markets: Sequence[str] | None = None,
    allowed_source_kinds: Sequence[str] | None = None,
    scarcity_threshold: float | None = None,
    min_true_twins: int = MIN_TRUE_TWINS_REQUIRED,
    min_warmup_bars: int = 65,
    seed_anchors: Sequence[Mapping[str, Any]] | None = None,
    mounted_fsm_ids: Sequence[str] = (),
    seed_phase_envelope: Mapping[str, Any] | None = None,
) -> Stage1ScanResult:
    """SOP v3.4 Stage-1 Zero-PnL Same-Scale Live Window Scan & 84D K-MA Dual-Scale + Positive-FSM Rerank.

    - Main pool hard-locks `fms == seed_fms` (`cross_scale_mixed_in_main_pool == 0`).
    - Abolishes Top-500 static pre-screening: 100% of causal non-overlapping candidates are scored on the
      84D (`7 x 12`) K-MA coupled trajectory tensor with trajectory-dominant weights (`65/20/15`, or
      `65:20` when the entire anchor set has zero positive FSM activation).
    - Applies the Seed Cluster Phase Envelope when `M >= 3` anchors are supplied.
    - Positive `elastic_top_k` enables refinement of eligible pairs. Zero disables it.
    - Triggers `status == "INSUFFICIENT_TRUE_TWINS"` when `< min_true_twins` or rank-`min_true_twins`
      `d_final > scarcity_threshold`, emitting ONLY true neighbors with `d_final <= scarcity_threshold`.
    """
    from .strategy_native_distiller import FSM_FEATURE_REGISTRY, select_per_anchor_quota_round_robin

    # Re-verify strict pre-2025 lock on every entry
    for entry in base_table.entries:
        _validate_entry_pre2025(entry)

    locked_fms = (int(seed_fms[0]), int(seed_fms[1]), int(seed_fms[2]))
    w_bars = resolve_trajectory_window_bars(locked_fms)
    if scarcity_threshold is None:
        n_fsms = len({str(fid) for fid in mounted_fsm_ids if str(fid) in FSM_FEATURE_REGISTRY})
        scarcity_threshold = _default_true_twin_cap(_mounted_anchor_fsm(seed_anchors or (), n_fsms))
    seed_x18 = np.asarray(seed_features_18, dtype=np.float64).reshape(18)
    raw_traj = seed_trajectory_84 if seed_trajectory_84 is not None else seed_trajectory_32
    if raw_traj is None:
        raise ValueError("scan_stage1_twins requires seed_trajectory_84 (or legacy seed_trajectory_32).")
    seed_t84 = np.asarray(raw_traj, dtype=np.float64).reshape(84)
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

    anchor_ids_order = (
        [str(a.get("anchor_id") or f"seed_{i}") for i, a in enumerate(seed_anchors)]
        if (seed_anchors and len(seed_anchors) > 0)
        else ["seed_0"]
    )

    reranked, n_scanned, n_h1, n_h2, n_pass_env, n_non_ov, n_eval_traj, resolved_env = _scan_single_fms(
        filtered_entries,
        scarcity_threshold=scarcity_threshold,
        seed_x18=seed_x18,
        seed_t84=seed_t84,
        target_fms=locked_fms,
        seed_sgn=s_sgn,
        window_mode=window_mode,
        top_pre_k=top_pre_k,
        top_out_k=top_out_k,
        elastic_top_k=elastic_top_k,
        non_overlap_bars=non_overlap_bars,
        wave_mode=wave_mode,
        scan_both_directions=scan_both_directions,
        min_warmup_bars=min_warmup_bars,
        seed_anchors=seed_anchors,
        mounted_fsm_ids=mounted_fsm_ids,
        seed_phase_envelope=seed_phase_envelope,
    )

    def _rerank_with_quota(pool: Sequence[TwinCandidateStage1], k_lim: int) -> list[TwinCandidateStage1]:
        picked = select_per_anchor_quota_round_robin(
            pool,
            anchor_ids_order,
            k_lim,
            anchor_key_fn=lambda c: str(c.nearest_anchor_id),
            sort_key_fn=lambda c: (float(c.d_final), float(c.d_traj), int(c.t_star), str(c.candidate_id)),
        )
        return [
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
                representative_confirmed_at=c.representative_confirmed_at,
                wave_first_eligible_ts=c.wave_first_eligible_ts,
                wave_span_bars=c.wave_span_bars,
                window_bars=c.window_bars,
                highlight_start_ts=c.highlight_start_ts,
                highlight_end_ts=c.highlight_end_ts,
                d_final=c.d_final,
                d_traj=c.d_traj,
                d_shape=c.d_shape,
                d_rhythm=c.d_rhythm,
                d_wide_quantile=c.d_wide_quantile,
                d_fsm=c.d_fsm,
                nearest_anchor_id=c.nearest_anchor_id,
                features_18=c.features_18,
                trajectory_84=c.trajectory_84,
            )
            for r_i, c in enumerate(picked)
        ]

    min_req = max(1, int(min_true_twins))
    rank15_d = float(reranked[min_req - 1].d_final) if len(reranked) >= min_req else None
    is_scarce = (len(reranked) < min_req) or (rank15_d is not None and rank15_d > float(scarcity_threshold))

    if is_scarce:
        status = INSUFFICIENT_TRUE_TWINS_CODE
        true_only = [c for c in reranked if c.d_final <= float(scarcity_threshold)]
        emitted = _rerank_with_quota(true_only, max(0, int(top_out_k)))
        r15_str = "N/A" if rank15_d is None else f"{rank15_d:.4f}"
        scarcity_msg = (
            f"同尺标 {locked_fms} 在 {window_mode} 窗口内真同类不足"
            f"（仅 {len(emitted)} 条满足 D_final <= {scarcity_threshold:.2f}，"
            f"第 {min_req} 名 D_final={r15_str}），已拒绝远距拼凑，"
            f"建议扩扫 full_9y (2016-2024) 窗口。"
        )
    else:
        status = "OK"
        _thr = float(scarcity_threshold)
        emitted = _rerank_with_quota([c for c in reranked if c.d_final <= _thr], max(0, int(top_out_k)))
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
                scarcity_threshold=scarcity_threshold,
                seed_x18=seed_x18,
                seed_t84=seed_t84,
                target_fms=other_fms,
                seed_sgn=s_sgn,
                window_mode=window_mode,
                top_pre_k=min(120, top_pre_k),
                top_out_k=min(5, top_out_k),
                elastic_top_k=elastic_top_k,
                non_overlap_bars=non_overlap_bars,
                wave_mode=wave_mode,
                scan_both_directions=scan_both_directions,
                min_warmup_bars=min_warmup_bars,
                seed_anchors=seed_anchors,
                mounted_fsm_ids=mounted_fsm_ids,
                seed_phase_envelope=resolved_env,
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
                representative_confirmed_at=c.representative_confirmed_at,
                wave_first_eligible_ts=c.wave_first_eligible_ts,
                wave_span_bars=c.wave_span_bars,
                window_bars=c.window_bars,
                highlight_start_ts=c.highlight_start_ts,
                highlight_end_ts=c.highlight_end_ts,
                d_final=c.d_final,
                d_traj=c.d_traj,
                d_shape=c.d_shape,
                d_rhythm=c.d_rhythm,
                d_wide_quantile=c.d_wide_quantile,
                d_fsm=c.d_fsm,
                nearest_anchor_id=c.nearest_anchor_id,
                features_18=c.features_18,
                trajectory_84=c.trajectory_84,
            )
            for r_i, c in enumerate(app_raw[: min(10, max(1, int(top_out_k)))])
        ]

    nearest_anchor_dist: dict[str, int] = {aid: 0 for aid in dict.fromkeys(anchor_ids_order)}
    for tw in emitted:
        aid_t = str(tw.nearest_anchor_id or anchor_ids_order[0])
        nearest_anchor_dist[aid_t] = nearest_anchor_dist.get(aid_t, 0) + 1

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
            "top10_mean_d_fsm": round(float(np.mean([c.d_fsm for c in top10])), 6),
            "top10_mean_d_final": round(float(np.mean([c.d_final for c in top10])), 6),
            "nearest_anchor_distribution": nearest_anchor_dist,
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
            "top10_mean_d_fsm": None,
            "top10_mean_d_final": None,
            "nearest_anchor_distribution": nearest_anchor_dist,
        }

    funnel = ScanFunnelCounts(
        window_mode=str(window_mode),
        locked_fms=locked_fms,
        n_same_fms_scanned=int(n_scanned),
        n_pass_h_sign1_slope=int(n_h1),
        n_pass_h_sign2_curv=int(n_h2),
        n_pass_phase_envelope=int(n_pass_env),
        n_after_causal_non_overlap=int(n_non_ov),
        n_evaluated_for_traj=int(n_eval_traj),
        n_top500_for_traj=int(n_eval_traj),
        n_top20_emitted=len(emitted),
        cross_scale_mixed_in_main_pool=0,
        seed_phase_envelope=resolved_env,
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
        seed_phase_envelope=resolved_env,
    )
