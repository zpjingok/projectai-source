"""Data loading guardrails, authorized read-only warmup prefix, cross-market loaders,
D-57 cost table, calendar-synchronized purged folds, signed limit-lock detection,
session-clamped close_ts, and optional D-75 major-break helpers (v5.6).

v5.6 Finalization:
- Cross-market decoupling:
  * `has_price_limits: bool = True` toggle lets global markets (`XAUUSD`, `OilUSD`, FX, crypto)
    skip domestic limit-board detection cleanly (`limit_lock_dir == 0`).
  * `compute_bars_and_ts_to_major_break` returns `(inf, 0)` on unregistered domestic/global
    symbols instead of raising `KeyError` (D-75 schedule never blocks unseen markets).
  * `load_cost_specs` loads all entries in `cost_table.json`; `get_or_build_cost_spec` builds
    conservative specs dynamically for unseen domestic futures (`CZCE.AP`, `DCE.m`, etc.).
  * Adds `load_external_ohlc_series` (CSV/Parquet) and `load_mt4_sqlite_series` (read-only SQLite).
- Configurable Step A start year (`train_start_year: int = 2025` default preserving Constitution
  Iron Rule 8; `< 2025` requires explicit `allow_pre2025_train=True` confirmation; Step A ALWAYS
  hard-blocks `>= 2026-01-01`).
- `load_forward_diagnostic_series` includes `warmup_bars=60` read-only prefix for causal sigma60.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from e08_backtest.core_v1.data import (
    SECTOR_MAP,
    UNIVERSE_INSTRUMENTS,
    get_symbol_tick,
    load_bars,
)
from e08_backtest.core_v1.timeline import TF_SECONDS, epoch_shanghai_wall_clock, format_wall_clock_iso

PROJECT_ROOT = Path(__file__).resolve().parents[2]
COST_TABLE_PATH = (
    PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-11_77_cost_table_claude" / "cost_table.json"
)

DESIGN_2025_START_TS = int(epoch_shanghai_wall_clock("2025-01-01 00:00:00"))
DESIGN_2026_START_TS = int(epoch_shanghai_wall_clock("2026-01-01 00:00:00"))
DESIGN_2027_START_TS = int(epoch_shanghai_wall_clock("2027-01-01 00:00:00"))
SHANGHAI_UTC_OFFSET_SEC: int = 8 * 3600
MAX_WARMUP_BARS: int = 700
MT4_H2_MAX_WARMUP_BARS: int = 600

# Exact UTC boundaries for MT4 D-69 8-cartridge vault (H1<=2020, H2=2021-2022, H3+C1=2023-2024, C2+C3=2025, C4+C5=2026+)
MT4_2021_START_UTC = int(dt.datetime(2021, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
MT4_2023_START_UTC = int(dt.datetime(2023, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
MT4_2025_START_UTC = int(dt.datetime(2025, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
MT4_2025H2_START_UTC = int(dt.datetime(2025, 7, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
MT4_2026_START_UTC = int(dt.datetime(2026, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
# Empirical local MT4 server clock is Europe/Berlin (CET UTC+1 in winter on Dec 31, CEST UTC+2 in summer; NY + 6h).
# Beijing 2025-01-01 00:00:00 (UTC+8) == 2024-12-31 16:00:00 UTC == 2024-12-31 17:00:00 CET (MT4 server epoch).
# Enforcing this boundary prevents 2025-01-01 00:00-05:30 Beijing MT4 bars (server 17:00-22:30 CET) from leaking (P-11).
MT4_SERVER_WINTER_UTC_OFFSET_SEC: int = 1 * 3600
MT4_2025_START_BEIJING_SERVER_TS: int = (
    DESIGN_2025_START_TS - SHANGHAI_UTC_OFFSET_SEC + MT4_SERVER_WINTER_UTC_OFFSET_SEC
)
MT4_FORBIDDEN_TRAIN_SYMBOLS: frozenset[str] = frozenset({"USDCNH"})

# Full MA pool restored across all timeframes under ZPJ-authorized Read-Only Warmup Prefix (v5.5 + v5.7.1 240m + v5.8.5 120m/1d)
FULL_MA_POOL: tuple[int, ...] = (3, 5, 10, 20, 35, 60, 120, 168, 300, 600)
MA_POOLS_BY_TF: dict[str, tuple[int, ...]] = {
    "5m": FULL_MA_POOL,
    "10m": FULL_MA_POOL,
    "15m": FULL_MA_POOL,
    "30m": FULL_MA_POOL,
    "60m": FULL_MA_POOL,
    "120m": FULL_MA_POOL,
    "240m": FULL_MA_POOL,
    "1d": FULL_MA_POOL,
}

# Timeframes stored as true equal-trading-minute bars in `tq-pro-archive/session_bars/futures_index/`.
SESSION_BAR_TFS: frozenset[str] = frozenset({"10m", "30m", "60m", "120m", "240m"})

# Order-time-known domestic futures night closes (minutes since 00:00 Shanghai wall clock).
# None = day-only instrument. Covers all 37 instruments in `tq-pro-archive` (v5.8.5).
NIGHT_CLOSE_MINUTES: dict[str, int | None] = {
    # Active 15 + au/ag
    "DCE.p": 23 * 60,
    "CZCE.OI": 23 * 60,
    "CZCE.SA": 23 * 60,
    "CZCE.SH": 23 * 60,
    "DCE.jm": 23 * 60,
    "SHFE.br": 23 * 60,
    "SHFE.ru": 23 * 60,
    "SHFE.sp": 23 * 60,
    "SHFE.ao": 1 * 60,
    "SHFE.ni": 1 * 60,
    "SHFE.sn": 1 * 60,
    "INE.sc": 2 * 60 + 30,
    "SHFE.au": 2 * 60 + 30,
    "SHFE.ag": 2 * 60 + 30,
    "CFFEX.IM": None,
    "DCE.lh": None,
    "GFEX.lc": None,
    # Expanded 20 instruments from `tq-pro-archive` (empirically verified against 2024-2026 bars)
    "SHFE.cu": 1 * 60,
    "SHFE.al": 1 * 60,
    "SHFE.rb": 23 * 60,
    "SHFE.hc": 23 * 60,
    "DCE.i": 23 * 60,
    "DCE.m": 23 * 60,
    "DCE.c": 23 * 60,
    "DCE.eg": 23 * 60,
    "DCE.jd": None,
    "CZCE.MA": 23 * 60,
    "CZCE.TA": 23 * 60,
    "CZCE.FG": 23 * 60,
    "CZCE.SR": 23 * 60,
    "CZCE.CF": 23 * 60,
    "CZCE.AP": None,
    "CZCE.CJ": None,
    "CFFEX.IF": None,
    "CFFEX.IC": None,
    "CFFEX.T": None,
    "CFFEX.TL": None,
}

# Equity index & treasury bond futures (CFFEX) trade continuously through morning with NO 10:15-10:30 halt.
NO_MORNING_1015_BREAK_CODES: set[str] = {
    "CFFEX.IM",
    "CFFEX.IF",
    "CFFEX.IH",
    "CFFEX.IC",
    "CFFEX.T",
    "CFFEX.TL",
}

# Treasury bond futures close afternoon at 15:15 Shanghai wall clock (not 15:00).
BOND_1515_CLOSE_CODES: frozenset[str] = frozenset({"CFFEX.T", "CFFEX.TL", "CFFEX.TF", "CFFEX.TS"})

# Sector map for the 22 expanded `tq-pro-archive` instruments beyond `core_v1.SECTOR_MAP` (v5.8.5).
ARCHIVE_SECTOR_MAP: dict[str, str] = {
    "SHFE.au": "Precious_Metals",
    "SHFE.ag": "Precious_Metals",
    "SHFE.cu": "Metals_NewEnergy",
    "SHFE.al": "Metals_NewEnergy",
    "SHFE.rb": "Ferrous",
    "SHFE.hc": "Ferrous",
    "DCE.i": "Ferrous",
    "DCE.eg": "Energy_Chem",
    "CZCE.MA": "Energy_Chem",
    "CZCE.TA": "Energy_Chem",
    "CZCE.FG": "Energy_Chem",
    "DCE.m": "Oils_Agri",
    "DCE.c": "Oils_Agri",
    "DCE.jd": "Oils_Agri",
    "CZCE.SR": "Oils_Agri",
    "CZCE.CF": "Oils_Agri",
    "CZCE.AP": "Oils_Agri",
    "CZCE.CJ": "Oils_Agri",
    "CFFEX.IF": "Equity_Index",
    "CFFEX.IC": "Equity_Index",
    "CFFEX.T": "Treasury_Bond",
    "CFFEX.TL": "Treasury_Bond",
}

# Expanded domestic contract specs for the 22 `tq-pro-archive` symbols absent from `cost_table.json`.
# Exchange statutory tick is empirically verified on 1m real contracts; fee_ticks are conservative
# estimates flagged `is_heuristic_cost=True` per Constitution Iron Rule 2 ("未量准标暂估").
# Tuple: (cn_name, tick, sector, fee_intraday_ticks, fee_overnight_ticks)
ARCHIVE_DOMESTIC_SPECS: dict[str, tuple[str, float, str, float, float]] = {
    "SHFE.au": ("沪金", 0.02, "Precious_Metals", 0.50, 1.00),
    "SHFE.ag": ("沪银", 1.0, "Precious_Metals", 1.20, 1.20),
    "SHFE.cu": ("沪铜", 10.0, "Metals_NewEnergy", 1.00, 1.00),
    "SHFE.al": ("沪铝", 5.0, "Metals_NewEnergy", 0.30, 0.30),
    "SHFE.rb": ("螺纹钢", 1.0, "Ferrous", 0.80, 0.80),
    "SHFE.hc": ("热轧卷板", 1.0, "Ferrous", 0.80, 0.80),
    "DCE.i": ("铁矿石", 0.5, "Ferrous", 0.40, 0.40),
    "DCE.eg": ("乙二醇", 1.0, "Energy_Chem", 0.60, 0.60),
    "CZCE.MA": ("甲醇", 1.0, "Energy_Chem", 0.60, 0.60),
    "CZCE.TA": ("PTA", 2.0, "Energy_Chem", 0.60, 0.60),
    "CZCE.FG": ("玻璃", 1.0, "Energy_Chem", 0.60, 0.60),
    "DCE.m": ("豆粕", 1.0, "Oils_Agri", 0.30, 0.30),
    "DCE.c": ("玉米", 1.0, "Oils_Agri", 0.30, 0.30),
    "DCE.jd": ("鸡蛋", 1.0, "Oils_Agri", 1.10, 1.10),
    "CZCE.SR": ("白糖", 1.0, "Oils_Agri", 0.60, 0.60),
    "CZCE.CF": ("棉花", 5.0, "Oils_Agri", 0.20, 0.36),
    "CZCE.AP": ("苹果", 1.0, "Oils_Agri", 2.50, 1.00),
    "CZCE.CJ": ("红枣", 5.0, "Oils_Agri", 0.30, 0.30),
    "CFFEX.IF": ("沪深300股指", 0.2, "Equity_Index", 5.60, 1.05),
    "CFFEX.IC": ("中证500股指", 0.2, "Equity_Index", 8.30, 1.50),
    "CFFEX.T": ("10年国债", 0.005, "Treasury_Bond", 0.15, 0.15),
    "CFFEX.TL": ("30年国债", 0.01, "Treasury_Bond", 0.10, 0.10),
}

# Split v2 three-tier universe partitioning for `tq-pro-archive` (28 core + 6 holdout + 3 probes = 37).
ARCHIVE_CORE_28: tuple[str, ...] = (
    # 23 full-span (2016-2026) mature instruments (excluding DCE.jd)
    "SHFE.au", "SHFE.ag", "SHFE.cu", "SHFE.al", "SHFE.ni", "SHFE.sn",
    "CZCE.OI", "CZCE.MA", "CZCE.TA", "CZCE.FG", "CZCE.SR", "CZCE.CF",
    "DCE.jm", "DCE.p", "DCE.i", "DCE.m", "SHFE.rb", "SHFE.hc", "SHFE.ru",
    "DCE.c", "CFFEX.T", "CFFEX.IF", "CFFEX.IC",
    # 5 mature 2018-2021 listings
    "INE.sc", "SHFE.sp", "DCE.eg", "CZCE.SA", "DCE.lh",
)
# Desensitized domestic training pool (25 symbols): excludes SHFE.au, SHFE.ag, INE.sc
# for zero-macro-leakage cross-market testing against MT4 XAUUSD / OILUSD (2021-2024).
ARCHIVE_CORE_EX_GOLD_OIL_25: tuple[str, ...] = tuple(
    c for c in ARCHIVE_CORE_28 if c not in ("SHFE.au", "SHFE.ag", "INE.sc")
)
ARCHIVE_GOLD_SILVER_2: tuple[str, ...] = ("SHFE.au", "SHFE.ag")
ARCHIVE_NEW_LISTINGS_HOLDOUT_6: tuple[str, ...] = (
    "CFFEX.IM", "CFFEX.TL", "SHFE.ao", "GFEX.lc", "SHFE.br", "CZCE.SH",
)
ARCHIVE_STRESS_PROBES_3: tuple[str, ...] = (
    "DCE.jd", "CZCE.AP", "CZCE.CJ",
)
ARCHIVE_BROAD_ETFS_6: tuple[str, ...] = (
    "SSE.510050", "SSE.510300", "SSE.510500", "SSE.512100", "SZSE.159915", "SSE.588000",
)

# Level-1 correlated-cluster discount weights (`w_corr`, D-79+). Unlisted symbols default to 1.00.
ARCHIVE_CORR_CLUSTER_WEIGHTS: dict[str, float] = {
    "SHFE.au": 0.50,
    "SHFE.ag": 0.50,
    "SHFE.rb": 0.50,
    "SHFE.hc": 0.50,
    "CFFEX.IF": 0.50,
    "CFFEX.IC": 0.50,
    "DCE.p": 0.65,
    "CZCE.OI": 0.65,
}


class DataBoundaryViolation(RuntimeError):
    """Raised when code attempts to access forbidden Val_Pre2025 or unapproved 2026 bars."""


@dataclass(frozen=True)
class InstrumentCostSpec:
    code: str
    name: str
    tick: float
    sector: str
    fee_intraday_ticks: float
    fee_overnight_ticks: float
    primary_roundtrip_price: float | None = None
    stress_roundtrip_price: float | None = None
    is_heuristic_cost: bool = False

    def roundtrip_cost_price(
        self,
        slippage_ticks: float = 1.0,
        overnight: bool = False,
        fee_buffer_mult: float = 1.03,
    ) -> float:
        if self.primary_roundtrip_price is not None:
            if abs(float(slippage_ticks) - 1.0) <= 1e-9:
                return float(self.primary_roundtrip_price)
            if abs(float(slippage_ticks) - 2.0) <= 1e-9 and self.stress_roundtrip_price is not None:
                return float(self.stress_roundtrip_price)
            if float(slippage_ticks) > 2.0 and self.stress_roundtrip_price is not None:
                return float(self.stress_roundtrip_price) + (float(slippage_ticks) - 2.0) * float(self.tick)
            return float(self.primary_roundtrip_price) + max(0.0, float(slippage_ticks) - 1.0) * float(self.tick)
        fee_t = self.fee_overnight_ticks if overnight else self.fee_intraday_ticks
        return (fee_t * fee_buffer_mult + slippage_ticks) * self.tick

    def conservative_roundtrip_cost_price(
        self,
        slippage_ticks: float = 1.0,
        fee_buffer_mult: float = 1.03,
    ) -> float:
        """Conservative roundtrip cost using max(intraday, overnight) fee (single source of truth v5.8)."""
        use_overnight = bool(self.fee_overnight_ticks > self.fee_intraday_ticks)
        return self.roundtrip_cost_price(
            slippage_ticks=slippage_ticks, overnight=use_overnight, fee_buffer_mult=fee_buffer_mult
        )

    def roundtrip_cost_ticks(
        self,
        slippage_ticks: float = 1.0,
        overnight: bool = False,
        fee_buffer_mult: float = 1.03,
    ) -> float:
        if self.primary_roundtrip_price is not None:
            return self.roundtrip_cost_price(
                slippage_ticks=slippage_ticks, overnight=overnight, fee_buffer_mult=fee_buffer_mult
            ) / max(float(self.tick), 1e-12)
        fee_t = self.fee_overnight_ticks if overnight else self.fee_intraday_ticks
        return fee_t * fee_buffer_mult + slippage_ticks


@dataclass(frozen=True)
class OHLCVSeries:
    """Clean numpy representation of a bar series (pure OHLC + clamped close_ts + true limit flags)."""

    symbol: str
    code: str
    timeframe: str
    tf_seconds: int
    open_ts: np.ndarray        # int64 epoch seconds (bar open)
    close_ts: np.ndarray       # int64 epoch seconds (clamped <= next bar open_ts)
    open: np.ndarray           # float64 (strictly finite & > 0)
    high: np.ndarray           # float64
    low: np.ndarray            # float64
    close: np.ndarray          # float64
    is_limit_lock: np.ndarray  # bool: true one-word limit-up/down lock (NOT quiet flat bar)
    cost_spec: InstrumentCostSpec
    limit_lock_dir: np.ndarray | None = None    # int8: +1 limit-up, -1 limit-down, 0 unlocked
    eval_window_mask: np.ndarray | None = None  # bool: True ONLY inside official eval window (False on read-only warmup)

    def __post_init__(self) -> None:
        n = self.close.shape[0]
        if self.limit_lock_dir is None:
            object.__setattr__(self, "limit_lock_dir", np.zeros(n, dtype=np.int8))
        if self.eval_window_mask is None:
            object.__setattr__(self, "eval_window_mask", np.ones(n, dtype=bool))
        elif self.eval_window_mask.shape[0] != n:
            raise ValueError("eval_window_mask shape must match close array length")

    @property
    def n(self) -> int:
        return int(self.close.shape[0])


def slice_ohlc_series_to_close_cutoff(series: OHLCVSeries, max_close_ts: int) -> OHLCVSeries:
    """Physically slice `OHLCVSeries` to bars with `close_ts <= max_close_ts` (zero future leakage, v5.8.3)."""
    keep = series.close_ts <= int(max_close_ts)
    if bool(np.all(keep)):
        return series
    if not bool(np.any(keep)):
        raise DataBoundaryViolation(
            f"No closed bars for {series.symbol} {series.timeframe} with close_ts <= {int(max_close_ts)}"
        )
    return OHLCVSeries(
        symbol=series.symbol,
        code=series.code,
        timeframe=series.timeframe,
        tf_seconds=series.tf_seconds,
        open_ts=series.open_ts[keep].copy(),
        close_ts=series.close_ts[keep].copy(),
        open=series.open[keep].copy(),
        high=series.high[keep].copy(),
        low=series.low[keep].copy(),
        close=series.close[keep].copy(),
        is_limit_lock=series.is_limit_lock[keep].copy(),
        cost_spec=series.cost_spec,
        limit_lock_dir=(series.limit_lock_dir[keep].copy() if series.limit_lock_dir is not None else None),
        eval_window_mask=(series.eval_window_mask[keep].copy() if series.eval_window_mask is not None else None),
    )


def compute_decision_cost_1t_sigma(
    series: OHLCVSeries,
    sigma_log: np.ndarray,
    *,
    slippage_ticks: float = 1.0,
) -> np.ndarray:
    """Strictly bar-t close-known decision friction `(cost_1t_price / close[t]) / sigma_log[t]`.

    Computed across ALL bars `0..n-1` (including the live tail `n - max_horizon .. n - 1`) with
    ZERO dependence on bar `t+1`, future maturity, or `eval_window_mask`, ensuring exact bit-for-bit
    parity between live bar-by-bar scoring and batch historical scoring (v5.8).
    """
    sig = np.asarray(sigma_log, dtype=np.float64)
    c = np.asarray(series.close, dtype=np.float64)
    cost_p = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=slippage_ticks)
    ok = np.isfinite(sig) & (sig > 1e-10) & np.isfinite(c) & (c > 0.0)
    out = np.full(c.shape[0], np.nan, dtype=np.float64)
    out[ok] = (cost_p / c[ok]) / sig[ok]
    return out


_DOMESTIC_FUTURES_EXCHANGES = frozenset({"SHFE", "DCE", "CZCE", "INE", "GFEX", "CFFEX"})
_DOMESTIC_CONTRACT_RE = re.compile(r"^([A-Za-z]+)\.([A-Za-z]+)\d+$")


def normalize_code(symbol: str) -> str:
    clean = symbol.replace("tianqin:", "").replace("KQ.i@", "").replace("KQ.m@", "").strip()
    m = _DOMESTIC_CONTRACT_RE.match(clean)
    if m and m.group(1).upper() in _DOMESTIC_FUTURES_EXCHANGES:
        exch = m.group(1).upper()
        prod = m.group(2)
        for cand in (f"{exch}.{prod}", f"{exch}.{prod.lower()}", f"{exch}.{prod.upper()}"):
            if cand in SECTOR_MAP or cand in ARCHIVE_SECTOR_MAP:
                return cand
        return f"{exch}.{prod}"
    return clean


def _safe_symbol_sector(
    code: str,
    explicit_sector: str | None = None,
    fallback: str = "Unknown_Domestic",
) -> str:
    """Resolve domestic symbol sector via exact match (avoids `core_v1` prefix collisions
    where e.g. `DCE.pp` / `DCE.pg` falsely match `DCE.p` -> `Oils_Agri`)."""
    if explicit_sector is not None and str(explicit_sector).strip():
        return str(explicit_sector).strip()
    clean = normalize_code(code)
    if clean in SECTOR_MAP:
        return SECTOR_MAP[clean]
    if clean in ARCHIVE_SECTOR_MAP:
        return ARCHIVE_SECTOR_MAP[clean]
    m = re.match(r"^([A-Za-z]+\.[A-Za-z]+)\d+$", clean)
    if m:
        base = m.group(1)
        if base in SECTOR_MAP:
            return SECTOR_MAP[base]
        if base in ARCHIVE_SECTOR_MAP:
            return ARCHIVE_SECTOR_MAP[base]
    return fallback


def load_cost_specs(cost_table_path: Path = COST_TABLE_PATH) -> dict[str, InstrumentCostSpec]:
    """Load all instrument cost specs from `cost_table.json` (no hardcoded 15-symbol cap)."""
    raw = json.loads(cost_table_path.read_text(encoding="utf-8"))
    cn_by_code = {code: cn_name for code, cn_name, _ in UNIVERSE_INSTRUMENTS}
    specs: dict[str, InstrumentCostSpec] = {}
    for row in raw:
        code = normalize_code(str(row["code"]))
        try:
            tick = float(get_symbol_tick(code))
        except KeyError:
            tick = float(row.get("tick_size", row.get("tick", 1.0)))
        specs[code] = InstrumentCostSpec(
            code=code,
            name=str(row.get("name", cn_by_code.get(code, code))),
            tick=tick,
            sector=_safe_symbol_sector(code, explicit_sector=row.get("sector")),
            fee_intraday_ticks=float(row["fee_intraday_ticks"]),
            fee_overnight_ticks=float(row.get("fee_overnight_ticks", row["fee_intraday_ticks"])),
        )
    return specs


def get_or_build_cost_spec(
    symbol: str,
    cost_specs: dict[str, InstrumentCostSpec] | None = None,
    *,
    default_tick: float | None = None,
    default_fee_ticks: float = 1.0,
    default_sector: str | None = None,
) -> InstrumentCostSpec:
    """Resolve cost spec from `cost_specs` (verified 15-symbol table) -> `ARCHIVE_DOMESTIC_SPECS`
    (verified exchange tick + conservative heuristic fee for expanded 22 symbols) -> fallback."""
    code = normalize_code(symbol)
    specs = cost_specs if cost_specs is not None else load_cost_specs()
    if code in specs:
        return specs[code]
    if code in ARCHIVE_DOMESTIC_SPECS and default_tick is None:
        cn_name, a_tick, a_sec, a_fee_in, a_fee_ov = ARCHIVE_DOMESTIC_SPECS[code]
        return InstrumentCostSpec(
            code=code,
            name=cn_name,
            tick=float(a_tick),
            sector=str(default_sector or a_sec),
            fee_intraday_ticks=float(a_fee_in),
            fee_overnight_ticks=float(a_fee_ov),
            is_heuristic_cost=True,
        )
    if default_tick is not None:
        tick = float(default_tick)
    else:
        try:
            tick = float(get_symbol_tick(code))
        except KeyError:
            tick = 1.0
    sec = _safe_symbol_sector(code, explicit_sector=default_sector)
    return InstrumentCostSpec(
        code=code,
        name=code,
        tick=tick,
        sector=sec,
        fee_intraday_ticks=float(default_fee_ticks),
        fee_overnight_ticks=float(default_fee_ticks),
        is_heuristic_cost=True,
    )


def get_ma_pool_for_tf(tf: str) -> tuple[int, ...]:
    if tf not in MA_POOLS_BY_TF:
        raise ValueError(f"Unsupported timeframe '{tf}'. Expected one of {sorted(MA_POOLS_BY_TF)}")
    return MA_POOLS_BY_TF[tf]


def get_permutation_mask_len(tf: str, *, full_price_shift: bool = False, max_horizon: int = 12) -> int:
    """Seam mask length for circular-shift permutation.

    - Frozen-signal shift on evaluation slice: only `2 * max_horizon` bars around the wrap seam
      can overlap holding spans (MAs are NOT recomputed across the seam).
    - Full-price circular shift with feature recomputation: `max(ma_pool)` bars post-seam are distorted.
    """
    return max(get_ma_pool_for_tf(tf)) if full_price_shift else int(2 * max_horizon)


def _day_start_wall_ts(ts: int) -> int:
    t_utc = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    return int(dt.datetime(t_utc.year, t_utc.month, t_utc.day, tzinfo=dt.timezone.utc).timestamp())


def _is_new_settlement_day(prev_open_ts: int, curr_open_ts: int, *, is_24x7: bool = False) -> bool:
    """True iff `prev_open_ts -> curr_open_ts` crosses a settlement-day reset boundary.

    For domestic futures (`is_24x7=False`), a single settlement day (sharing one limit-board
    reference price) spans:
      night session (21:00..23:00 / 01:00 / 02:30, incl. Fri night -> Mon morning)
      -> morning session (09:00..11:30)
      -> afternoon session (13:30..15:00).
    Therefore a new settlement day starts ONLY after a day-session bar (`09:00 <= min < 15:00`)
    when the next bar opens at or after that calendar day's `15:00` close (e.g., `21:00` night open
    or next trading day's `09:00` open). Lunch (`11:30->13:30`) and night-to-morning (`23:00/02:30->09:00`)
    NEVER reset `session_ref`.
    """
    if is_24x7:
        return (int(curr_open_ts) // 86400) != (int(prev_open_ts) // 86400)
    if int(curr_open_ts) - int(prev_open_ts) >= 12 * 86400:
        return True
    prev_day = _day_start_wall_ts(int(prev_open_ts))
    prev_min = (int(prev_open_ts) - prev_day) / 60.0
    # Covers both standard futures (day close 15:00) and CFFEX treasury bonds (day close 15:15):
    # no domestic instrument opens between 15:15 and 21:00.
    prev_in_day = (9 * 60.0 <= prev_min < 15 * 60.0 + 15.0)
    return bool(prev_in_day and int(curr_open_ts) >= prev_day + (15 * 60 + 15) * 60)


def detect_limit_lock_dir(
    open_ts: np.ndarray,
    open_p: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    tick: float,
    *,
    session_move_threshold: float = 0.035,
    single_bar_gap_threshold: float = 0.030,
    is_24x7: bool = False,
    has_price_limits: bool = True,
) -> np.ndarray:
    """Detect signed one-word limit-up (`+1`) / limit-down (`-1`) locked bars (v5.6).

    When `has_price_limits=False` (global FX/gold/oil/crypto without exchange limit boards),
    returns an all-zero array immediately.
    """
    n = close_p.shape[0]
    lock_dir = np.zeros(n, dtype=np.int8)
    if n == 0 or not has_price_limits:
        return lock_dir

    tol = max(1e-12, 0.25 * float(tick))
    zero_rng = (high_p - low_p) <= tol

    session_ref = float(close_p[0])
    for i in range(1, n):
        new_day = _is_new_settlement_day(int(open_ts[i - 1]), int(open_ts[i]), is_24x7=is_24x7)
        if new_day:
            session_ref = float(close_p[i - 1])
        if not zero_rng[i]:
            continue
        ci = float(close_p[i])
        prev_c = float(close_p[i - 1])
        signed_sess = float(np.log(ci / session_ref))
        signed_gap = float(np.log(ci / prev_c))
        if abs(signed_sess) >= session_move_threshold:
            lock_dir[i] = 1 if signed_sess > 0.0 else -1
        elif abs(signed_gap) >= single_bar_gap_threshold:
            lock_dir[i] = 1 if signed_gap > 0.0 else -1
        elif (not new_day) and lock_dir[i - 1] != 0 and abs(ci - prev_c) <= tol:
            lock_dir[i] = lock_dir[i - 1]
    return lock_dir


def detect_limit_lock_bars(
    open_ts: np.ndarray,
    open_p: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    tick: float,
    *,
    session_move_threshold: float = 0.035,
    single_bar_gap_threshold: float = 0.030,
    is_24x7: bool = False,
) -> np.ndarray:
    """Boolean wrapper over `detect_limit_lock_dir`."""
    return (
        detect_limit_lock_dir(
            open_ts,
            open_p,
            high_p,
            low_p,
            close_p,
            tick,
            session_move_threshold=session_move_threshold,
            single_bar_gap_threshold=single_bar_gap_threshold,
            is_24x7=is_24x7,
        )
        != 0
    )


def clamp_session_close_ts(
    open_ts: np.ndarray,
    tf_seconds: int,
    code: str,
    *,
    is_24x7: bool = False,
) -> np.ndarray:
    """Compute bar `close_ts` clamped to both `next open_ts` AND statutory domestic session closes.

    Fixes [CE-6]: e.g., domestic `60m` bar opening at `11:00` followed by `13:30` closes at `11:30`
    (NOT `12:00`); `INE.sc` `60m` bar opening at `02:00` closes at `02:30` (NOT `03:00`);
    commodity `30m` bar opening at `10:00` closes at `10:15` (before the `10:15-10:30` halt).
    Unregistered or `is_24x7=True` symbols keep generic `min(open_ts + tf_sec, next_open_ts)`.
    """
    n = int(open_ts.shape[0])
    close_ts = open_ts + int(tf_seconds)
    if n > 1:
        close_ts[:-1] = np.minimum(close_ts[:-1], open_ts[1:])
    if is_24x7 or n == 0:
        return close_ts

    norm_code = normalize_code(code)
    if norm_code not in NIGHT_CLOSE_MINUTES:
        return close_ts

    night_close = NIGHT_CLOSE_MINUTES[norm_code]
    has_1015_halt = norm_code not in NO_MORNING_1015_BREAK_CODES
    day_close_min = (15 * 60 + 15) if norm_code in BOND_1515_CLOSE_CODES else (15 * 60)

    for i in range(n):
        ot = int(open_ts[i])
        day_start = _day_start_wall_ts(ot)
        open_min = (ot - day_start) / 60.0
        cap: int | None = None

        if 9 * 60.0 <= open_min < 11 * 60.0 + 30.0:
            # v5.8.4 Patch 4.1: Domestic 240m bar opening in morning session spans across lunch up to day close.
            if tf_seconds >= 14400:
                next_lim = int(open_ts[i + 1]) if (i + 1 < n) else (day_start + day_close_min * 60)
                if next_lim >= day_start + day_close_min * 60:
                    close_ts[i] = day_start + day_close_min * 60
                cap = day_start + day_close_min * 60
            else:
                cap = day_start + (11 * 60 + 30) * 60
            # Commodity <=30m bar opening before 10:15 cannot run past the 10:15 morning halt.
            # Note: Tianqin 60m bar opening at 10:00 spans 10:00-10:15 + 10:30-11:00 -> closes at 11:00.
            if has_1015_halt and tf_seconds <= 1800 and open_min < 10 * 60.0 + 15.0:
                cap = min(cap, day_start + (10 * 60 + 15) * 60)
        elif 13 * 60.0 <= open_min < float(day_close_min):
            cap = day_start + day_close_min * 60
        elif night_close is not None:
            if night_close >= 21 * 60:
                if 21 * 60.0 <= open_min < float(night_close):
                    cap = day_start + int(night_close) * 60
            else:
                if open_min >= 21 * 60.0:
                    cap = day_start + (24 * 60 + int(night_close)) * 60
                elif open_min < float(night_close):
                    cap = day_start + int(night_close) * 60

        if cap is not None and cap > ot and int(close_ts[i]) > cap:
            close_ts[i] = cap
    return close_ts


def build_ohlc_series_from_arrays(
    symbol: str,
    timeframe: str,
    open_ts: np.ndarray,
    open_p: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    cost_spec: InstrumentCostSpec,
    *,
    close_ts: np.ndarray | None = None,
    is_24x7: bool = False,
    has_price_limits: bool = True,
    eval_window_mask: np.ndarray | None = None,
) -> OHLCVSeries:
    """Construct validated OHLCVSeries (rejects NaN/Inf, preserves exact `close_ts` if supplied or session-clamps)."""
    tf_sec = TF_SECONDS[timeframe]
    o_ts = np.asarray(open_ts, dtype=np.int64)
    o = np.asarray(open_p, dtype=np.float64)
    h = np.asarray(high_p, dtype=np.float64)
    l = np.asarray(low_p, dtype=np.float64)
    c = np.asarray(close_p, dtype=np.float64)
    if not (o_ts.shape == o.shape == h.shape == l.shape == c.shape):
        raise ValueError("OHLC and timestamp arrays must have identical shape")
    if o.size > 0:
        if not (
            np.all(np.isfinite(o))
            and np.all(np.isfinite(h))
            and np.all(np.isfinite(l))
            and np.all(np.isfinite(c))
        ):
            raise ValueError("OHLC prices contain NaN or Inf")
        if np.any(o <= 0) or np.any(h <= 0) or np.any(l <= 0) or np.any(c <= 0):
            raise ValueError("All OHLC prices must be strictly positive for log-space symmetry")
        if np.any(h < np.maximum(o, c) - 1e-9) or np.any(l > np.minimum(o, c) + 1e-9):
            raise ValueError("Invalid OHLC ordering: high < max(open, close) or low > min(open, close)")
        if np.any(np.diff(o_ts) <= 0):
            raise ValueError("Timestamps must be strictly monotonically increasing")

    if eval_window_mask is None:
        ew_mask = np.ones(o.shape[0], dtype=bool)
    else:
        ew_mask = np.asarray(eval_window_mask, dtype=bool)
        if ew_mask.shape != o.shape:
            raise ValueError("eval_window_mask must have identical shape to OHLC arrays")

    code = normalize_code(symbol)
    if close_ts is not None:
        c_ts = np.asarray(close_ts, dtype=np.int64)
        if c_ts.shape != o_ts.shape:
            raise ValueError("close_ts must have identical shape to open_ts")
        if o.size > 0:
            if np.any(c_ts <= o_ts):
                raise ValueError("Every bar must satisfy close_ts > open_ts")
            if o.size > 1 and np.any(c_ts[:-1] > o_ts[1:]):
                raise ValueError("Bars overlap: close_ts[:-1] > open_ts[1:]")
    else:
        c_ts = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=is_24x7)
    lock_dir = detect_limit_lock_dir(
        o_ts, o, h, l, c, cost_spec.tick, is_24x7=is_24x7, has_price_limits=has_price_limits
    )
    return OHLCVSeries(
        symbol=symbol,
        code=code,
        timeframe=timeframe,
        tf_seconds=tf_sec,
        open_ts=o_ts,
        close_ts=c_ts,
        open=o,
        high=h,
        low=l,
        close=c,
        is_limit_lock=(lock_dir != 0),
        cost_spec=cost_spec,
        limit_lock_dir=lock_dir,
        eval_window_mask=ew_mask,
    )


def load_guarded_series(
    symbol: str,
    timeframe: str,
    *,
    allow_2026: bool = False,
    frozen_manifest_sha: str | None = None,
    data_cutoff: str | int | None = None,
    cost_specs: dict[str, InstrumentCostSpec] | None = None,
    warmup_bars: int = MAX_WARMUP_BARS,
    train_start_year: int = 2025,
    eval_end_year: int | None = None,
    allow_pre2025_train: bool = False,
    has_price_limits: bool = True,
) -> OHLCVSeries:
    """Load real Tianqin OHLC bars with strict boundary locks + authorized Read-Only Warmup Prefix.

    - Step A (`allow_2026=False`): default `train_start_year=2025, eval_end_year=2025` preserves Constitution Iron Rule 8
      (`Val_Pre2025` closed-book lock). Passing `train_start_year < 2025` (e.g. `2016` or `2022`)
      requires explicit `allow_pre2025_train=True`. Passing `eval_end_year=2024` cleanly seals the
      upper bound at `2025-01-01` (Split v2 `2016-2024` dev -> `2025` OOT-1). Step A ALWAYS hard-blocks `>= 2026-01-01`.
    - Step B (`allow_2026=True`): requires valid `frozen_manifest_sha`; official evaluation window
      is `[2026-01-01, 2027-01-01)`, with up to `warmup_bars` from late 2025 as read-only prefix
      (ZERO pre-2025 bars ever loaded in Step B).
    """
    if allow_2026 and not (frozen_manifest_sha and len(frozen_manifest_sha.strip()) >= 8):
        raise DataBoundaryViolation(
            "2026 exam access denied: `allow_2026=True` requires a valid frozen Step A manifest SHA."
        )
    wb = int(warmup_bars)
    if wb < 0 or wb > MAX_WARMUP_BARS:
        raise DataBoundaryViolation(
            f"warmup_bars must be in [0, {MAX_WARMUP_BARS}], got {wb}"
        )
    tsy = int(train_start_year)
    if not (2015 <= tsy <= 2025):
        raise ValueError(f"train_start_year must be in [2015, 2025], got {tsy}")
    eff_eey = 2025 if eval_end_year is None else int(eval_end_year)
    if (not allow_2026) and not (tsy <= eff_eey <= 2025):
        raise DataBoundaryViolation(
            f"eval_end_year must satisfy train_start_year ({tsy}) <= eval_end_year <= 2025, got {eff_eey}"
        )
    if (not allow_2026) and tsy < 2025 and not allow_pre2025_train:
        raise DataBoundaryViolation(
            f"train_start_year={tsy} touches pre-2025 Val_Pre2025 data (Constitution Iron Rule 8). "
            "Pass allow_pre2025_train=True explicitly after ZPJ authorization."
        )

    code = normalize_code(symbol)
    spec = get_or_build_cost_spec(code, cost_specs=cost_specs)

    full_symbol = f"KQ.i@{code}" if not symbol.startswith("KQ.") else symbol
    raw_bars = load_bars(full_symbol, timeframe, data_cutoff=data_cutoff)

    if allow_2026:
        eval_start_ts = DESIGN_2026_START_TS
        eval_end_ts = DESIGN_2027_START_TS
    else:
        eval_start_ts = int(epoch_shanghai_wall_clock(f"{tsy}-01-01 00:00:00"))
        eval_end_ts = (
            DESIGN_2026_START_TS
            if eff_eey >= 2025
            else int(epoch_shanghai_wall_clock(f"{eff_eey + 1}-01-01 00:00:00"))
        )

    tf_sec = TF_SECONDS[timeframe]
    raw_o_ts = np.fromiter((int(b["time"]) for b in raw_bars), dtype=np.int64, count=len(raw_bars))
    raw_c_ts = clamp_session_close_ts(raw_o_ts, tf_sec, code, is_24x7=False)

    # v5.8.4 Patch 4.2: Filter strictly by bar CLOSE timestamp `close_ts <= eval_end_ts` (blocks NYE cross-year leak)
    eval_bars = [
        raw_bars[k]
        for k in range(len(raw_bars))
        if eval_start_ts <= int(raw_o_ts[k]) and int(raw_c_ts[k]) <= eval_end_ts
    ]
    if not eval_bars:
        raise DataBoundaryViolation(f"No evaluation bars remaining after boundary lock for {full_symbol} {timeframe}")

    if wb > 0:
        if allow_2026:
            # Step B warms strictly from late 2025 (NEVER touches pre-2025!)
            pre_pool = [raw_bars[k] for k in range(len(raw_bars)) if DESIGN_2025_START_TS <= int(raw_o_ts[k]) < eval_start_ts]
        else:
            pre_pool = [raw_bars[k] for k in range(len(raw_bars)) if int(raw_o_ts[k]) < eval_start_ts]
        pre_bars = pre_pool[-wb:]
    else:
        pre_bars = []

    if not allow_2026:
        first_eval_ts = int(eval_bars[0]["time"])
        if (wb > 0 and len(pre_bars) < wb) or (first_eval_ts > eval_start_ts + 14 * 86400):
            warnings.warn(
                f"load_guarded_series({code}, {timeframe}, train_start_year={tsy}, eval_end_year={eff_eey}): "
                f"warmup_bars={len(pre_bars)}/{wb}, first_eval_open={format_wall_clock_iso(first_eval_ts)} "
                "(un-warmed leading bars remain automatically excluded by FeatureFrame.valid_mask).",
                UserWarning,
                stacklevel=2,
            )

    filtered = pre_bars + eval_bars
    o_ts = np.fromiter((int(b["time"]) for b in filtered), dtype=np.int64, count=len(filtered))
    c_ts_chk = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=False)
    o = np.fromiter((float(b["open"]) for b in filtered), dtype=np.float64, count=len(filtered))
    h = np.fromiter((float(b["high"]) for b in filtered), dtype=np.float64, count=len(filtered))
    l = np.fromiter((float(b["low"]) for b in filtered), dtype=np.float64, count=len(filtered))
    c = np.fromiter((float(b["close"]) for b in filtered), dtype=np.float64, count=len(filtered))
    ew_mask = (o_ts >= eval_start_ts) & (c_ts_chk <= eval_end_ts)

    if len(pre_bars) > wb:
        raise DataBoundaryViolation("Warmup prefix exceeded MAX_WARMUP_BARS!")
    if (not allow_2026) and int(c_ts_chk[-1]) > eval_end_ts:
        raise DataBoundaryViolation(f"Bar close_ts={int(c_ts_chk[-1])} leaked past Step A upper lock ({eval_end_ts})!")
    if (not allow_2026) and int(c_ts_chk[-1]) > DESIGN_2026_START_TS:
        raise DataBoundaryViolation("2026 bar close leaked past Step A lock!")
    if allow_2026 and int(o_ts[0]) < DESIGN_2025_START_TS:
        raise DataBoundaryViolation("Pre-2025 bar leaked into Step B warmup!")
    if allow_2026 and int(c_ts_chk[-1]) > DESIGN_2027_START_TS:
        raise DataBoundaryViolation("Post-2026 bar close leaked past Step B 2027 upper lock!")
    if not np.any(ew_mask):
        raise DataBoundaryViolation("Empty eval_window_mask after boundary lock!")

    return build_ohlc_series_from_arrays(
        symbol=full_symbol,
        timeframe=timeframe,
        open_ts=o_ts,
        open_p=o,
        high_p=h,
        low_p=l,
        close_p=c,
        cost_spec=spec,
        has_price_limits=has_price_limits,
        eval_window_mask=ew_mask,
    )


def load_forward_diagnostic_series(
    symbol: str,
    timeframe: str,
    *,
    data_cutoff: str | int,
    cost_specs: dict[str, InstrumentCostSpec] | None = None,
    warmup_bars: int = 60,
) -> OHLCVSeries:
    """Read-only series loader dedicated strictly to `forward_xray` ledger diagnostics.

    Includes up to `warmup_bars` (default 60) read-only prefix bars for causal sigma60 initialization,
    while marking official forward diagnostic bars via `eval_window_mask` in `[2025, 2027)`.
    """
    if data_cutoff is None or (isinstance(data_cutoff, str) and not data_cutoff.strip()):
        raise ValueError("data_cutoff is required for load_forward_diagnostic_series (Iron Rule 7)")
    wb = int(warmup_bars)
    if wb < 0 or wb > MAX_WARMUP_BARS:
        raise DataBoundaryViolation(f"warmup_bars must be in [0, {MAX_WARMUP_BARS}], got {wb}")
    code = normalize_code(symbol)
    spec = get_or_build_cost_spec(code, cost_specs=cost_specs)

    full_symbol = f"KQ.i@{code}" if not symbol.startswith("KQ.") else symbol
    raw_bars = load_bars(full_symbol, timeframe, data_cutoff=data_cutoff)
    eval_bars = [
        b
        for b in raw_bars
        if DESIGN_2025_START_TS <= int(b["time"]) < DESIGN_2027_START_TS
    ]
    if not eval_bars:
        raise DataBoundaryViolation(f"No forward diagnostic bars for {full_symbol} {timeframe}")

    pre_bars = [b for b in raw_bars if int(b["time"]) < DESIGN_2025_START_TS][-wb:] if wb > 0 else []
    filtered = pre_bars + eval_bars
    o_ts = np.fromiter((int(b["time"]) for b in filtered), dtype=np.int64, count=len(filtered))
    o = np.fromiter((float(b["open"]) for b in filtered), dtype=np.float64, count=len(filtered))
    h = np.fromiter((float(b["high"]) for b in filtered), dtype=np.float64, count=len(filtered))
    l = np.fromiter((float(b["low"]) for b in filtered), dtype=np.float64, count=len(filtered))
    c = np.fromiter((float(b["close"]) for b in filtered), dtype=np.float64, count=len(filtered))
    ew_mask = (o_ts >= DESIGN_2025_START_TS) & (o_ts < DESIGN_2027_START_TS)
    return build_ohlc_series_from_arrays(
        symbol=full_symbol,
        timeframe=timeframe,
        open_ts=o_ts,
        open_p=o,
        high_p=h,
        low_p=l,
        close_p=c,
        cost_spec=spec,
        eval_window_mask=ew_mask,
    )


EXTERNAL_TF_SUFFIX_TO_CANON: dict[str, str] = {
    "1m": "1m",
    "m1": "1m",
    "5m": "5m",
    "m5": "5m",
    "10m": "10m",
    "15m": "15m",
    "m15": "15m",
    "30m": "30m",
    "m30": "30m",
    "60m": "60m",
    "h1": "60m",
    "240m": "240m",
    "h4": "240m",
    "1d": "1d",
    "d1": "1d",
}


def parse_external_file_symbol_and_tf(stem: str) -> tuple[str, str | None]:
    """Split an external OHLC filename stem into `(clean_symbol, canonical_tf_or_None)`.

    Examples: `XAUUSD_60m -> ('XAUUSD', '60m')`, `EURUSD_H1 -> ('EURUSD', '60m')`,
    `SYN_XAU -> ('SYN_XAU', None)`.
    """
    m = re.match(r"^(.+?)_([A-Za-z0-9]+)$", str(stem).strip())
    if m:
        suf = m.group(2).lower()
        if suf in EXTERNAL_TF_SUFFIX_TO_CANON:
            return m.group(1).strip(), EXTERNAL_TF_SUFFIX_TO_CANON[suf]
    return str(stem).strip(), None


def infer_external_cost_defaults(
    symbol: str, median_close: float
) -> tuple[float, float, str, float | None, float | None]:
    """Resolve external instrument `(tick, fee_ticks, sector, primary_rt_price, stress_rt_price)`
    from `MT4_DEFAULT_SPECS` first, then fall back to a conservative price-magnitude heuristic."""
    sym_u = normalize_code(symbol).upper()
    if sym_u in MT4_DEFAULT_SPECS:
        return MT4_DEFAULT_SPECS[sym_u]
    px = float(median_close) if np.isfinite(median_close) and median_close > 0 else 100.0
    if px < 20.0:
        tick = 0.0001
    elif px < 500.0:
        tick = 0.01
    else:
        tick = 0.10
    return (tick, 1.0, "External_Global", None, None)


def load_external_ohlc_series(
    file_path: Path,
    symbol: str,
    timeframe: str,
    *,
    tick: float | None = None,
    fee_ticks: float | None = None,
    sector: str | None = None,
    is_24x7: bool = True,
    has_price_limits: bool = False,
    eval_start_ts: int | None = None,
    eval_end_ts: int | None = None,
    warmup_bars: int = MAX_WARMUP_BARS,
) -> OHLCVSeries:
    """Load generic external market OHLC CSV/Parquet (`XAUUSD`, `OilUSD`, FX, crypto) for zero-shot OOB."""
    wb = int(warmup_bars)
    if wb < 0 or wb > MAX_WARMUP_BARS:
        raise DataBoundaryViolation(f"warmup_bars must be in [0, {MAX_WARMUP_BARS}], got {wb}")
    fp = Path(file_path)
    if fp.suffix.lower() == ".parquet":
        df = pd.read_parquet(fp)
    else:
        df = pd.read_csv(fp)
    col_map = {str(c).strip().lower(): c for c in df.columns}
    t_col = next((col_map[k] for k in ("time", "open_ts", "timestamp", "datetime", "date") if k in col_map), None)
    if t_col is None or not all(k in col_map for k in ("open", "high", "low", "close")):
        raise ValueError(f"External OHLC file {fp} missing required time/open/high/low/close columns")

    t_ser = df[t_col]
    if np.issubdtype(t_ser.dtype, np.number):
        raw_ts = t_ser.to_numpy(dtype=np.int64)
        if raw_ts.size > 0:
            v0 = abs(int(raw_ts[0]))
            if v0 >= 10**15:
                raw_ts = raw_ts // 1_000_000_000
            elif v0 >= 10**12:
                raw_ts = raw_ts // 1_000_000
            elif v0 >= 10**10:
                raw_ts = raw_ts // 1_000
    else:
        raw_ts = (pd.to_datetime(t_ser, utc=True).astype("int64") // 10**9).to_numpy(dtype=np.int64)

    order = np.argsort(raw_ts, kind="mergesort")
    raw_ts = raw_ts[order]
    o = df[col_map["open"]].to_numpy(dtype=np.float64)[order]
    h = df[col_map["high"]].to_numpy(dtype=np.float64)[order]
    l = df[col_map["low"]].to_numpy(dtype=np.float64)[order]
    c = df[col_map["close"]].to_numpy(dtype=np.float64)[order]

    # Drop duplicate timestamps keeping last
    if raw_ts.size > 1:
        keep_u = np.concatenate([raw_ts[:-1] < raw_ts[1:], [True]])
        raw_ts, o, h, l, c = raw_ts[keep_u], o[keep_u], h[keep_u], l[keep_u], c[keep_u]

    tf_sec = TF_SECONDS[timeframe]
    code_norm = normalize_code(symbol)
    bar_close_ts = clamp_session_close_ts(raw_ts, tf_sec, code_norm, is_24x7=is_24x7)

    lo_ts = int(raw_ts[0]) if eval_start_ts is None else int(eval_start_ts)
    if eval_end_ts is None:
        eval_idx = np.where(raw_ts >= lo_ts)[0]
    else:
        # Patch 3A (v5.8.3): Filter strictly by bar CLOSE timestamp `close_ts <= eval_end_ts`!
        eval_idx = np.where((raw_ts >= lo_ts) & (bar_close_ts <= int(eval_end_ts)))[0]
    if eval_idx.size == 0:
        raise DataBoundaryViolation(f"No evaluation bars in external file {fp} for [{lo_ts}, {eval_end_ts}]")
    start_i = max(0, int(eval_idx[0]) - wb)
    end_i = int(eval_idx[-1]) + 1

    o_ts_sl = raw_ts[start_i:end_i]
    c_ts_sl = bar_close_ts[start_i:end_i]
    ew_mask = (o_ts_sl >= lo_ts) if eval_end_ts is None else ((o_ts_sl >= lo_ts) & (c_ts_sl <= int(eval_end_ts)))
    # Patch 3A (v5.8.3): Infer fallback tick strictly from initial/warmup history (NEVER future tail bars!)
    is_heur = (tick is None) and (code_norm.upper() not in MT4_DEFAULT_SPECS)
    init_end = max(start_i + 1, int(eval_idx[0]))
    init_c = float(np.nanmedian(c[start_i:init_end]))
    def_tick, def_fee, def_sec, def_prim, def_stress = infer_external_cost_defaults(symbol, init_c)
    use_explicit_rt = (tick is None) and (fee_ticks is None) and (def_prim is not None)
    spec = InstrumentCostSpec(
        code=code_norm,
        name=symbol,
        tick=float(def_tick if tick is None else tick),
        sector=str(def_sec if sector is None else sector),
        fee_intraday_ticks=float(def_fee if fee_ticks is None else fee_ticks),
        fee_overnight_ticks=float(def_fee if fee_ticks is None else fee_ticks),
        primary_roundtrip_price=def_prim if use_explicit_rt else None,
        stress_roundtrip_price=def_stress if use_explicit_rt else None,
        is_heuristic_cost=is_heur,
    )
    return build_ohlc_series_from_arrays(
        symbol=symbol,
        timeframe=timeframe,
        open_ts=o_ts_sl,
        open_p=o[start_i:end_i],
        high_p=h[start_i:end_i],
        low_p=l[start_i:end_i],
        close_p=c[start_i:end_i],
        cost_spec=spec,
        is_24x7=is_24x7,
        has_price_limits=has_price_limits,
        eval_window_mask=ew_mask,
    )


MT4_TF_ALIAS: dict[str, str] = {
    "1m": "M1",
    "5m": "M5",
    "10m": "10m",
    "15m": "M15",
    "30m": "M30",
    "60m": "H1",
    "120m": "120m",
    "240m": "H4",
    "1d": "D1",
}

# Verified MT4 instrument defaults matching MT4-001 (`D-69`):
# (tick, fee_ticks, sector, primary_roundtrip_price, stress_roundtrip_price)
MT4_DEFAULT_SPECS: dict[str, tuple[float, float, str, float, float]] = {
    "XAUUSD": (0.10, 1.0, "MT4_Metal", 0.20, 0.35),
    "OILUSD": (0.015, 1.0, "MT4_Energy", 0.030, 0.050),
    "USDCNH": (0.00015, 1.0, "MT4_FX", 0.00030, 0.00050),
}


def load_mt4_sqlite_series(
    sqlite_path: Path,
    symbol: str,
    timeframe: str,
    *,
    tick: float | None = None,
    fee_ticks: float | None = None,
    sector: str | None = None,
    eval_start_ts: int | None = None,
    eval_end_ts: int | None = None,
    warmup_bars: int = MAX_WARMUP_BARS,
    allow_full_unbounded: bool = False,
    frozen_manifest_sha: str | None = None,
    allow_mt4_2026: bool = False,
    allow_h1_warmup: bool = False,
) -> OHLCVSeries:
    """Read-only loader for local MT4 `closed_bars.sqlite3` (`canonical_bars`, `is_closed=1`).

    Enforces ALL `D-69` & MT4 Protocol Hardware Vault Locks at the SQL layer:
    1) Mandatory explicit `eval_start_ts` AND `eval_end_ts` unless `allow_full_unbounded=True`.
    2) Iron Red Line 1 (`C4+C5` 2026+ final vault): hard-blocked (`bar_time_server_epoch < 2026-01-01 UTC`)
       unless BOTH `allow_mt4_2026=True` AND valid `frozen_manifest_sha` are supplied.
    3) Iron Red Line 4 (`C2/C3` 2025 closed-book exam): accessing `> 2025-01-01 UTC` requires a valid
       verified `frozen_manifest_sha` (zero un-frozen peeking into 2025).
    4) `H1` (`< 2021-01-01 UTC`) SQL floor: when `eval_start_ts >= 2021-01-01 UTC` and `allow_h1_warmup=False`,
       never reads locked `H1` bars; when `eval_start_ts >= 2023-01-01 UTC` (`H3+C1`), caps `H2` pre-2023
       read-only warmup strictly to `<= 600` bars per `D-69`.
    """
    wb = int(warmup_bars)
    if wb < 0 or wb > MAX_WARMUP_BARS:
        raise DataBoundaryViolation(f"warmup_bars must be in [0, {MAX_WARMUP_BARS}], got {wb}")
    if (eval_start_ts is None or eval_end_ts is None) and not allow_full_unbounded:
        raise DataBoundaryViolation(
            "MT4 D-69 vault guard: BOTH eval_start_ts and eval_end_ts are mandatory so locked "
            "MT4 cartridges (H1/H2/C2~C5) are never burned accidentally. Pass explicit date bounds "
            "(e.g. open H3+C1: 2023-01-01..2024-12-31) or set allow_full_unbounded=True explicitly."
        )
    if eval_start_ts is not None and eval_end_ts is not None and int(eval_end_ts) <= int(eval_start_ts):
        raise DataBoundaryViolation(
            f"Invalid MT4 date range: eval_end_ts ({eval_end_ts}) <= eval_start_ts ({eval_start_ts})"
        )
    has_valid_sha = bool(frozen_manifest_sha and len(str(frozen_manifest_sha).strip()) >= 8)
    # Iron Red Line 1: C4+C5 (2026+) hard-locked unless explicit allow_mt4_2026 + verified manifest SHA
    if eval_end_ts is None or int(eval_end_ts) > MT4_2026_START_UTC:
        if not (allow_mt4_2026 and has_valid_sha):
            raise DataBoundaryViolation(
                "MT4 C4+C5 (2026+) final vault is hard-locked (Iron Red Line 1): "
                "requires explicit allow_mt4_2026=True AND a verified frozen_manifest_sha."
            )
    # Iron Red Line 4: C2/C3 (2025) requires a verified frozen manifest SHA before opening
    if eval_end_ts is not None and int(eval_end_ts) > MT4_2025_START_UTC and not has_valid_sha:
        raise DataBoundaryViolation(
            "MT4 C2/C3 (2025) closed-book exam requires a verified frozen_manifest_sha (Iron Red Line 4)."
        )

    # SQL-layer H1 (<2021) floor so locked H1 cartridge is NEVER touched during Stage 1 (2021-2024) or unbounded mode
    sql_min_ts: int | None = None
    if not allow_h1_warmup and (eval_start_ts is None or int(eval_start_ts) >= MT4_2021_START_UTC):
        sql_min_ts = MT4_2021_START_UTC

    # D-69 read-only warmup cap (<= 600 bars immediately before 2021/2023 start when borrowing from H1/H2)
    eff_wb = wb
    if eval_start_ts is not None and MT4_2023_START_UTC <= int(eval_start_ts) < MT4_2025_START_UTC:
        eff_wb = min(wb, MT4_H2_MAX_WARMUP_BARS)
    elif allow_h1_warmup and eval_start_ts is not None and MT4_2021_START_UTC <= int(eval_start_ts) < MT4_2023_START_UTC:
        eff_wb = min(wb, MT4_H2_MAX_WARMUP_BARS)

    mt4_tf = MT4_TF_ALIAS.get(timeframe, timeframe)
    con = sqlite3.connect(f"file:{Path(sqlite_path)}?mode=ro", uri=True)
    try:
        where_parts = ["symbol = ?", "timeframe = ?", "is_closed = 1"]
        params: list[Any] = [symbol, mt4_tf]
        if sql_min_ts is not None:
            where_parts.append("bar_time_server_epoch >= ?")
            params.append(int(sql_min_ts))
        if eval_end_ts is not None:
            where_parts.append("bar_time_server_epoch < ?")
            params.append(int(eval_end_ts))
        rows = con.execute(
            f"""
            SELECT bar_time_server_epoch, open, high, low, close
            FROM canonical_bars
            WHERE {' AND '.join(where_parts)}
            ORDER BY bar_time_server_epoch ASC
            """,
            tuple(params),
        ).fetchall()
    finally:
        con.close()
    if not rows:
        raise DataBoundaryViolation(f"No closed MT4 bars for {symbol} {mt4_tf} in {sqlite_path}")

    raw_ts = np.fromiter((int(r[0]) for r in rows), dtype=np.int64, count=len(rows))
    o = np.fromiter((float(r[1]) for r in rows), dtype=np.float64, count=len(rows))
    h = np.fromiter((float(r[2]) for r in rows), dtype=np.float64, count=len(rows))
    l = np.fromiter((float(r[3]) for r in rows), dtype=np.float64, count=len(rows))
    c = np.fromiter((float(r[4]) for r in rows), dtype=np.float64, count=len(rows))

    tf_sec = TF_SECONDS[timeframe]
    bar_close_ts = raw_ts + tf_sec
    lo_ts = int(raw_ts[0]) if eval_start_ts is None else int(eval_start_ts)
    if eval_end_ts is None:
        eval_idx = np.where(raw_ts >= lo_ts)[0]
    else:
        # Patch 3A (v5.8.3): Filter strictly by bar CLOSE timestamp `close_ts <= eval_end_ts`!
        eval_idx = np.where((raw_ts >= lo_ts) & (bar_close_ts <= int(eval_end_ts)))[0]
    if eval_idx.size == 0:
        raise DataBoundaryViolation(f"No MT4 evaluation bars for {symbol} {mt4_tf} in [{lo_ts}, {eval_end_ts}]")
    start_i = max(0, int(eval_idx[0]) - eff_wb)
    end_i = int(eval_idx[-1]) + 1

    o_ts_sl = raw_ts[start_i:end_i]
    c_ts_sl = bar_close_ts[start_i:end_i]
    ew_mask = (o_ts_sl >= lo_ts) if eval_end_ts is None else ((o_ts_sl >= lo_ts) & (c_ts_sl <= int(eval_end_ts)))
    sym_u = normalize_code(symbol).upper()
    if sym_u in MT4_DEFAULT_SPECS:
        def_tick, def_fee, def_sec, def_prim, def_stress = MT4_DEFAULT_SPECS[sym_u]
    else:
        def_tick, def_fee, def_sec, def_prim, def_stress = (0.01, 1.0, "MT4_Global", None, None)
    use_explicit_rt = (tick is None) and (fee_ticks is None) and (def_prim is not None)
    spec = InstrumentCostSpec(
        code=normalize_code(symbol),
        name=symbol,
        tick=float(def_tick if tick is None else tick),
        sector=str(def_sec if sector is None else sector),
        fee_intraday_ticks=float(def_fee if fee_ticks is None else fee_ticks),
        fee_overnight_ticks=float(def_fee if fee_ticks is None else fee_ticks),
        primary_roundtrip_price=def_prim if use_explicit_rt else None,
        stress_roundtrip_price=def_stress if use_explicit_rt else None,
    )
    return build_ohlc_series_from_arrays(
        symbol=symbol,
        timeframe=timeframe,
        open_ts=o_ts_sl,
        open_p=o[start_i:end_i],
        high_p=h[start_i:end_i],
        low_p=l[start_i:end_i],
        close_p=c[start_i:end_i],
        cost_spec=spec,
        is_24x7=True,
        has_price_limits=False,
        eval_window_mask=ew_mask,
    )


# ---------------------------------------------------------------------------
# D-75 Risk/Exit Layer ONLY: Order-Time-Known Bars & Exact Timestamp to Major Break
# ---------------------------------------------------------------------------

def compute_bars_and_ts_to_major_break(
    close_ts: np.ndarray,
    tf_seconds: int,
    code: str,
    is_24x7: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """Return `(bars_remaining, next_break_ts)` strictly from order-time-known exchange schedules.

    v5.3 Audit Fix #8:
    - Subtracts the 15-minute `10:15-10:30` non-trading halt for domestic commodities
      (excluded for CFFEX equity indices) so `09:45` on `15m` gives exact `6.0` bars to `11:30`.
    - Unregistered domestic/global symbols degrade cleanly to `(inf, 0)` (v5.6 cross-market decoupling).
    - Also returns exact wall-clock `next_break_ts` (int64, 0 for 24x7) so risk-control flattening
      stops at the last bar `close_ts <= next_break_ts`, impossible to jump over lunch/holidays.
    """
    n = int(close_ts.shape[0])
    bars_rem = np.full(n, np.inf, dtype=np.float64)
    break_ts = np.zeros(n, dtype=np.int64)
    if is_24x7 or n == 0:
        return bars_rem, break_ts

    norm_code = normalize_code(code)
    if norm_code not in NIGHT_CLOSE_MINUTES:
        # Cross-market decoupling (v5.6): unregistered domestic/global symbols degrade cleanly to (inf, 0)
        return bars_rem, break_ts
    night_close = NIGHT_CLOSE_MINUTES[norm_code]
    has_1015_halt = norm_code not in NO_MORNING_1015_BREAK_CODES
    day_close_min = (15 * 60 + 15) if norm_code in BOND_1515_CLOSE_CODES else (15 * 60)
    tf_min = tf_seconds / 60.0

    for i in range(n):
        t_utc = dt.datetime.fromtimestamp(int(close_ts[i]), tz=dt.timezone.utc)
        day_start = int(dt.datetime(t_utc.year, t_utc.month, t_utc.day, tzinfo=dt.timezone.utc).timestamp())
        mins = t_utc.hour * 60.0 + t_utc.minute + t_utc.second / 60.0

        if 9 * 60 <= mins <= 11 * 60 + 30:
            # Next major break is 11:30 lunch
            b_ts = day_start + (11 * 60 + 30) * 60
            if has_1015_halt:
                if mins <= 10 * 60 + 15:
                    rem_min = (11 * 60 + 30 - mins) - 15.0
                elif mins < 10 * 60 + 30:
                    rem_min = 60.0
                else:
                    rem_min = (11 * 60 + 30) - mins
            else:
                rem_min = (11 * 60 + 30) - mins
        elif 13 * 60 <= mins <= float(day_close_min):
            b_ts = day_start + day_close_min * 60
            rem_min = float(day_close_min) - mins
        elif night_close is not None:
            if night_close >= 21 * 60:
                if 21 * 60 <= mins <= night_close:
                    b_ts = day_start + night_close * 60
                    rem_min = night_close - mins
                else:
                    b_ts = int(close_ts[i])
                    rem_min = 0.0
            else:
                if mins >= 21 * 60:
                    b_ts = day_start + (24 * 60 + night_close) * 60
                    rem_min = (24 * 60 - mins) + night_close
                elif mins <= night_close:
                    b_ts = day_start + night_close * 60
                    rem_min = night_close - mins
                else:
                    b_ts = int(close_ts[i])
                    rem_min = 0.0
        else:
            b_ts = int(close_ts[i])
            rem_min = 0.0

        bars_rem[i] = max(0.0, rem_min / tf_min)
        break_ts[i] = int(b_ts)

    return bars_rem, break_ts


def compute_bars_to_major_break(
    close_ts: np.ndarray,
    tf_seconds: int,
    code: str,
    is_24x7: bool = False,
) -> np.ndarray:
    """Convenience wrapper returning `bars_remaining` to next scheduled major break."""
    bars_rem, _ = compute_bars_and_ts_to_major_break(close_ts, tf_seconds, code, is_24x7=is_24x7)
    return bars_rem


def compute_expost_major_gap_flags(
    open_ts: np.ndarray,
    close_ts: np.ndarray,
    gap_minutes: float = 90.0,
) -> np.ndarray:
    """Ex-post attribution ONLY (uses open_ts[i+1]): forbidden in trading decisions or labels."""
    n = int(open_ts.shape[0])
    flags = np.zeros(n, dtype=bool)
    if n <= 1:
        return flags
    flags[:-1] = (open_ts[1:] - close_ts[:-1]) >= (gap_minutes * 60.0)
    return flags


# ---------------------------------------------------------------------------
# Calendar-Synchronized Purged & Embargoed Walk-Forward Folds
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CalendarFold:
    fold_id: int
    train_start_ts: int
    train_end_ts: int
    val_start_ts: int
    val_end_ts: int
    embargo_sec: int


def build_calendar_walk_forward_folds(
    start_ts: int,
    end_ts: int,
    *,
    n_folds: int = 4,
    min_train_fraction: float = 0.40,
    embargo_bars: int = 24,
    tf_seconds: int = 900,
) -> list[CalendarFold]:
    if end_ts <= start_ts or n_folds < 1:
        raise ValueError("Invalid fold boundaries or n_folds")
    total_span = end_ts - start_ts
    embargo_sec = int(embargo_bars * tf_seconds)
    first_val_start = start_ts + int(total_span * min_train_fraction)
    val_span = (end_ts - first_val_start) // n_folds
    if val_span <= embargo_sec:
        raise ValueError("Validation fold span must exceed embargo duration")

    folds: list[CalendarFold] = []
    for k in range(n_folds):
        v_start = first_val_start + k * val_span
        v_end = end_ts if k == n_folds - 1 else first_val_start + (k + 1) * val_span
        t_end = v_start - embargo_sec
        if t_end <= start_ts:
            raise ValueError(f"Fold {k} train window collapsed after embargo")
        folds.append(
            CalendarFold(
                fold_id=k,
                train_start_ts=start_ts,
                train_end_ts=t_end,
                val_start_ts=v_start,
                val_end_ts=v_end,
                embargo_sec=embargo_sec,
            )
        )
    return folds


def build_fold_masks(
    entry_close_ts: np.ndarray,
    outcome_end_ts: np.ndarray,
    fold: CalendarFold,
) -> tuple[np.ndarray, np.ndarray]:
    train_mask = (
        (entry_close_ts >= fold.train_start_ts)
        & (entry_close_ts < fold.train_end_ts)
        & (outcome_end_ts < fold.val_start_ts)
    )
    val_mask = (entry_close_ts >= fold.val_start_ts) & (entry_close_ts < fold.val_end_ts)
    return train_mask, val_mask


def build_annual_walk_forward_folds(
    train_start_year: int,
    train_end_year: int,
    *,
    first_val_year: int = 2020,
    is_shanghai_wall_clock: bool = True,
    embargo_bars: int = 24,
    tf_seconds: int = 900,
) -> list[CalendarFold]:
    """Build exact annual expanding Walk-Forward folds (Split v2 default for 2016-2024: 5 folds 2020..2024).

    Example (`2016..2024`, `first_val_year=2020`):
      fold 0: train 2016-2019 (purged/embargoed), val 2020
      fold 1: train 2016-2020, val 2021
      ...
      fold 4: train 2016-2023, val 2024
    """
    y0 = int(train_start_year)
    y1 = int(train_end_year)
    v0 = max(y0 + 1, int(first_val_year))
    if v0 > y1:
        raise ValueError(f"Invalid annual WF range: train_start={y0}, first_val={v0}, train_end={y1}")

    def _year_ts(year: int) -> int:
        if is_shanghai_wall_clock:
            return int(epoch_shanghai_wall_clock(f"{year}-01-01 00:00:00"))
        return int(dt.datetime(year, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())

    start_ts = _year_ts(y0)
    embargo_sec = int(embargo_bars * tf_seconds)
    folds: list[CalendarFold] = []
    for k, vy in enumerate(range(v0, y1 + 1)):
        v_start = _year_ts(vy)
        v_end = _year_ts(vy + 1)
        t_end = v_start - embargo_sec
        if t_end <= start_ts:
            raise ValueError(f"Annual fold {k} (val_year={vy}) train window collapsed after embargo")
        folds.append(
            CalendarFold(
                fold_id=k,
                train_start_ts=start_ts,
                train_end_ts=t_end,
                val_start_ts=v_start,
                val_end_ts=v_end,
                embargo_sec=embargo_sec,
            )
        )
    return folds


# ---------------------------------------------------------------------------
# v5.8.5 Read-Only `tq-pro-archive` Parquet Bridge & Two-Level Panel Balance
# ---------------------------------------------------------------------------

def archive_symbol_dir_name(symbol: str) -> str:
    """Convert normalized code (`SHFE.rb` / `KQ.i@SHFE.rb` / `SSE.510300`) to archive dir (`SHFE_rb`)."""
    return normalize_code(symbol).replace(".", "_")


def _parse_domestic_cutoff_close_ts(data_cutoff: str | int) -> int:
    """Parse domestic `data_cutoff` into Shanghai wall-clock epoch seconds (`close_ts <= bound`)."""
    if isinstance(data_cutoff, (int, np.integer)):
        return int(data_cutoff)
    txt = str(data_cutoff).strip()
    if len(txt) == 10 and txt[4] == "-" and txt[7] == "-":
        d = dt.date.fromisoformat(txt)
        return int(dt.datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=dt.timezone.utc).timestamp()) + 1
    parsed = dt.datetime.fromisoformat(txt)
    if parsed.tzinfo is not None:
        sh_tz = dt.timezone(dt.timedelta(hours=8))
        parsed_wall = parsed.astimezone(sh_tz).replace(tzinfo=dt.timezone.utc)
    else:
        parsed_wall = parsed.replace(tzinfo=dt.timezone.utc)
    ts_val = int(parsed_wall.timestamp())
    if parsed_wall.hour == 23 and parsed_wall.minute == 59 and parsed_wall.second == 59:
        return ts_val + 1
    return ts_val


def aggregate_intraday_df_to_session_bars(
    df_sub: pd.DataFrame,
    tf_minutes: int,
    *,
    sub_minutes: int = 1,
) -> pd.DataFrame:
    """Aggregate UTC-nanosecond/second intraday (`1m` or `5m`) OHLC DataFrame into equal-trading-minute session bars.

    Bit-for-bit identical bucketing rule to `data-collection-route/tianqin/pro_build_session_bars.py`:
    splits trading days when adjacent bar gap >= 4h (14400s) and previous bar is in Shanghai day
    session [08:00, 16:00], then groups every `tf_minutes // sub_minutes` consecutive bars within
    each trading day. Because all domestic trading sub-sessions (:00/:15/:30) are exact multiples
    of 5 minutes, `sub_minutes=5` produces exact equal-minute `10m/30m/60m/120m/240m` session bars
    when early or financial contracts lack `1m.parquet`.
    Returns columns: `datetime` (raw first), `open_ts` (UTC s), `close_ts` (UTC s), `bar_minutes`,
    `open`, `high`, `low`, `close`.
    """
    m = int(tf_minutes)
    sm = int(sub_minutes)
    if sm <= 0 or m <= sm or (m % sm) != 0:
        raise ValueError(f"tf_minutes={m} must be an exact multiple strictly greater than sub_minutes={sm}")
    bars_per_bucket = m // sm
    sub_sec = sm * 60
    if df_sub.empty:
        return pd.DataFrame(columns=["datetime", "open_ts", "close_ts", "bar_minutes", "open", "high", "low", "close"])

    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    dt_raw = work["datetime"].to_numpy(dtype=np.int64)
    if abs(int(dt_raw[0])) >= 10**15:
        sec = dt_raw // 1_000_000_000
    elif abs(int(dt_raw[0])) >= 10**12:
        sec = dt_raw // 1_000_000
    elif abs(int(dt_raw[0])) >= 10**10:
        sec = dt_raw // 1_000
    else:
        sec = dt_raw
    bj_sec = sec + SHANGHAI_UTC_OFFSET_SEC
    bj_mod_min = (bj_sec % 86400) // 60

    diff_sec = np.diff(sec, prepend=sec[0])
    prev_mod_min = np.roll(bj_mod_min, 1)
    prev_mod_min[0] = bj_mod_min[0]
    is_new_day = (diff_sec >= 14400) & (prev_mod_min >= 480) & (prev_mod_min <= 960)
    is_new_day[0] = False
    session_ids = np.cumsum(is_new_day.astype(np.int64))

    _, counts = np.unique(session_ids, return_counts=True)
    day_starts = np.zeros(len(session_ids), dtype=np.int64)
    if len(counts) > 1:
        cum = np.cumsum(counts[:-1])
        day_starts[cum] = cum
    day_offsets = np.maximum.accumulate(day_starts)
    intra_idx = np.arange(len(session_ids), dtype=np.int64) - day_offsets
    group_key = session_ids * 100000 + (intra_idx // bars_per_bucket)

    agg = (
        work.assign(_g=group_key, _sec=sec)
        .groupby("_g", sort=True)
        .agg(
            datetime=("datetime", "first"),
            first_sec=("_sec", "first"),
            last_sec=("_sec", "last"),
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            n_sub=("datetime", "count"),
        )
        .reset_index(drop=True)
    )
    agg["open_ts"] = agg["first_sec"].astype("int64")
    agg["close_ts"] = (agg["last_sec"] + sub_sec).astype("int64")
    agg["bar_minutes"] = (agg["n_sub"] * sm).astype("int32")
    return agg[["datetime", "open_ts", "close_ts", "bar_minutes", "open", "high", "low", "close"]]


def aggregate_1m_df_to_session_bars(df_1m: pd.DataFrame, tf_minutes: int) -> pd.DataFrame:
    """Aggregate UTC-nanosecond `1m` OHLC DataFrame into true equal-trading-minute session bars."""
    return aggregate_intraday_df_to_session_bars(df_1m, tf_minutes, sub_minutes=1)


def resolve_tq_archive_parquet_path(
    archive_root: Path | str,
    symbol: str,
    timeframe: str,
    *,
    source: str = "auto",
) -> tuple[Path, bool]:
    """Resolve `(parquet_path, is_session_bar)` under `tq-pro-archive` (strictly read-only)."""
    if source not in ("auto", "session_bars", "raw_tq"):
        raise ValueError(f"Unsupported archive source '{source}'; expected auto | session_bars | raw_tq")
    root = Path(archive_root)
    dir_name = archive_symbol_dir_name(symbol)
    sb_path = root / "session_bars" / "futures_index" / dir_name / f"{timeframe}.parquet"
    raw_path = root / "raw_tq" / "futures_index" / dir_name / f"{timeframe}.parquet"
    if source == "session_bars":
        if not sb_path.is_file():
            raise FileNotFoundError(f"session_bars parquet not found: {sb_path}")
        return sb_path, True
    if source == "raw_tq":
        if not raw_path.is_file():
            raise FileNotFoundError(f"raw_tq parquet not found: {raw_path}")
        return raw_path, False
    # source == "auto": prefer `session_bars` for 10m/30m/60m/120m/240m, `raw_tq` for 1m/3m/5m/15m/1d
    if timeframe in SESSION_BAR_TFS and sb_path.is_file():
        return sb_path, True
    if raw_path.is_file():
        return raw_path, False
    raise FileNotFoundError(f"Parquet not found for {symbol} {timeframe} under {root}")


def load_tq_archive_series(
    archive_root: Path | str,
    symbol: str,
    timeframe: str,
    *,
    source: str = "auto",
    allow_2026: bool = False,
    frozen_manifest_sha: str | None = None,
    data_cutoff: str | int | None = None,
    cost_specs: dict[str, InstrumentCostSpec] | None = None,
    warmup_bars: int = MAX_WARMUP_BARS,
    train_start_year: int = 2025,
    eval_end_year: int | None = None,
    allow_pre2025_train: bool = False,
    eval_start_ts: int | None = None,
    eval_end_ts: int | None = None,
    has_price_limits: bool = True,
) -> OHLCVSeries:
    """Read-only Parquet bridge for `market-data/tq-pro-archive/` (v5.8.5).

    Key invariants:
    - Converts archive UTC timestamps (`session_bars`: int64 UTC seconds; `raw_tq`: int64 UTC nanoseconds)
      into Shanghai literal wall-clock epoch seconds (`UTC + 28800`) to stay 100% compatible with
      `detect_limit_lock_dir`, `compute_bars_and_ts_to_major_break`, and `DESIGN_*_START_TS`.
    - For `session_bars`, preserves exact synthesized `close_ts + 28800` directly (NEVER clobbered by
      `clamp_session_close_ts`), keeping cross-lunch/cross-night equal-minute bars intact.
    - Enforces identical Split v2 / Iron Rule 8 vault boundary locks, `data_cutoff` physical slicing,
      and read-only warmup prefix isolation (`eval_window_mask=False`) as `load_guarded_series`.
    """
    if allow_2026 and not (frozen_manifest_sha and len(str(frozen_manifest_sha).strip()) >= 8):
        raise DataBoundaryViolation(
            "2026 exam access denied: `allow_2026=True` requires a valid frozen Step A manifest SHA."
        )
    wb = int(warmup_bars)
    if wb < 0 or wb > MAX_WARMUP_BARS:
        raise DataBoundaryViolation(f"warmup_bars must be in [0, {MAX_WARMUP_BARS}], got {wb}")
    tsy = int(train_start_year)
    if not (2015 <= tsy <= 2025):
        raise ValueError(f"train_start_year must be in [2015, 2025], got {tsy}")
    eff_eey = 2025 if eval_end_year is None else int(eval_end_year)
    if (not allow_2026) and not (tsy <= eff_eey <= 2025):
        raise DataBoundaryViolation(
            f"eval_end_year must satisfy train_start_year ({tsy}) <= eval_end_year <= 2025, got {eff_eey}"
        )
    if (not allow_2026) and tsy < 2025 and not allow_pre2025_train:
        raise DataBoundaryViolation(
            f"train_start_year={tsy} touches pre-2025 data. Pass allow_pre2025_train=True explicitly."
        )

    code = normalize_code(symbol)
    spec = get_or_build_cost_spec(code, cost_specs=cost_specs)
    full_symbol = f"KQ.i@{code}" if not str(symbol).startswith("KQ.") else str(symbol)
    pq_path, is_session_bar = resolve_tq_archive_parquet_path(archive_root, code, timeframe, source=source)

    req_cols = ["open_ts", "close_ts", "open", "high", "low", "close"] if is_session_bar else ["datetime", "open", "high", "low", "close"]
    df = pd.read_parquet(pq_path, columns=req_cols)
    if df.empty:
        raise DataBoundaryViolation(f"Empty parquet file: {pq_path}")

    if is_session_bar:
        raw_o_ts = df["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
        raw_c_ts = df["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    else:
        dt_vals = df["datetime"].to_numpy(dtype=np.int64)
        if dt_vals.size > 0 and abs(int(dt_vals[0])) >= 10**15:
            raw_o_ts = (dt_vals // 1_000_000_000) + SHANGHAI_UTC_OFFSET_SEC
        elif dt_vals.size > 0 and abs(int(dt_vals[0])) >= 10**12:
            raw_o_ts = (dt_vals // 1_000_000) + SHANGHAI_UTC_OFFSET_SEC
        elif dt_vals.size > 0 and abs(int(dt_vals[0])) >= 10**10:
            raw_o_ts = (dt_vals // 1_000) + SHANGHAI_UTC_OFFSET_SEC
        else:
            raw_o_ts = dt_vals + SHANGHAI_UTC_OFFSET_SEC
        raw_c_ts = None

    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)

    # Sort ascending & deduplicate timestamps (keep last) & filter non-finite/non-positive rows
    order = np.argsort(raw_o_ts, kind="mergesort")
    raw_o_ts = raw_o_ts[order]
    o, h, l, c = o[order], h[order], l[order], c[order]
    if raw_c_ts is not None:
        raw_c_ts = raw_c_ts[order]

    valid_px = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h > 0) & (l > 0) & (c > 0)
    if not bool(np.all(valid_px)):
        raw_o_ts, o, h, l, c = raw_o_ts[valid_px], o[valid_px], h[valid_px], l[valid_px], c[valid_px]
        if raw_c_ts is not None:
            raw_c_ts = raw_c_ts[valid_px]
    if raw_o_ts.size > 1:
        keep_u = np.concatenate([raw_o_ts[:-1] < raw_o_ts[1:], [True]])
        raw_o_ts, o, h, l, c = raw_o_ts[keep_u], o[keep_u], h[keep_u], l[keep_u], c[keep_u]
        if raw_c_ts is not None:
            raw_c_ts = raw_c_ts[keep_u]

    tf_sec = TF_SECONDS[timeframe]
    if raw_c_ts is None:
        raw_c_ts = clamp_session_close_ts(raw_o_ts, tf_sec, code, is_24x7=False)

    if allow_2026:
        win_start_ts = DESIGN_2026_START_TS
        win_end_ts = DESIGN_2027_START_TS
    else:
        win_start_ts = int(epoch_shanghai_wall_clock(f"{tsy}-01-01 00:00:00"))
        win_end_ts = (
            DESIGN_2026_START_TS
            if eff_eey >= 2025
            else int(epoch_shanghai_wall_clock(f"{eff_eey + 1}-01-01 00:00:00"))
        )

    if eval_start_ts is not None:
        win_start_ts = max(win_start_ts, int(eval_start_ts))
    if eval_end_ts is not None:
        win_end_ts = min(win_end_ts, int(eval_end_ts))
    if data_cutoff is not None and str(data_cutoff).strip():
        cut_ts = _parse_domestic_cutoff_close_ts(data_cutoff)
        win_end_ts = min(win_end_ts, cut_ts)
    if win_end_ts <= win_start_ts:
        raise DataBoundaryViolation(
            f"Empty archive date window [{win_start_ts}, {win_end_ts}] for {full_symbol} {timeframe}"
        )

    # Strict bar-CLOSE boundary lock: blocks cross-year / post-cutoff leakage
    eval_idx = np.where((raw_o_ts >= win_start_ts) & (raw_c_ts <= win_end_ts))[0]
    if eval_idx.size == 0:
        raise DataBoundaryViolation(
            f"No evaluation bars remaining after boundary lock for {full_symbol} {timeframe} in [{win_start_ts}, {win_end_ts}]"
        )

    first_ev = int(eval_idx[0])
    last_ev = int(eval_idx[-1])
    if wb > 0:
        # Read-only historical warmup prefix strictly preceding first eval bar (`ew_mask = False`, zero signals).
        # Under Split v2, Step B (`allow_2026=True`) borrows up to `wb` pre-2026 historical bars so slow TFs
        # (`240m/120m`) on day-only symbols (`IF/IC/T`, ~243 bars/yr) stay 100% warmed for `MA600` on 2026-01-04.
        pre_idx = np.where((raw_o_ts < win_start_ts) & (raw_c_ts <= int(raw_o_ts[first_ev])))[0]
        pre_idx = pre_idx[-wb:]
    else:
        pre_idx = np.empty(0, dtype=np.int64)

    if not allow_2026:
        first_eval_ts = int(raw_o_ts[first_ev])
        if (wb > 0 and pre_idx.size < wb) or (first_eval_ts > win_start_ts + 14 * 86400):
            warnings.warn(
                f"load_tq_archive_series({code}, {timeframe}, train_start_year={tsy}, eval_end_year={eff_eey}): "
                f"warmup_bars={int(pre_idx.size)}/{wb}, first_eval_open={format_wall_clock_iso(first_eval_ts)} "
                "(un-warmed leading bars remain automatically excluded by FeatureFrame.valid_mask).",
                UserWarning,
                stacklevel=2,
            )

    sel_idx = np.concatenate([pre_idx, eval_idx]) if pre_idx.size > 0 else eval_idx
    o_ts_sl = raw_o_ts[sel_idx].copy()
    c_ts_sl = raw_c_ts[sel_idx].copy()
    o_sl = o[sel_idx].copy()
    h_sl = h[sel_idx].copy()
    l_sl = l[sel_idx].copy()
    c_sl = c[sel_idx].copy()
    ew_mask = np.zeros(sel_idx.size, dtype=bool)
    ew_mask[pre_idx.size :] = True

    if pre_idx.size > wb:
        raise DataBoundaryViolation("Warmup prefix exceeded MAX_WARMUP_BARS!")
    if (not allow_2026) and int(c_ts_sl[-1]) > win_end_ts:
        raise DataBoundaryViolation(f"Bar close_ts={int(c_ts_sl[-1])} leaked past upper lock ({win_end_ts})!")
    if (not allow_2026) and int(c_ts_sl[-1]) > DESIGN_2026_START_TS:
        raise DataBoundaryViolation("2026 bar close leaked past Step A lock!")
    if allow_2026 and int(o_ts_sl[pre_idx.size]) < DESIGN_2026_START_TS:
        raise DataBoundaryViolation("Pre-2026 bar leaked into Step B eval_window_mask!")
    if allow_2026 and int(c_ts_sl[-1]) > DESIGN_2027_START_TS:
        raise DataBoundaryViolation("Post-2026 bar close leaked past Step B 2027 upper lock!")
    if not np.any(ew_mask):
        raise DataBoundaryViolation("Empty eval_window_mask after archive boundary lock!")

    return build_ohlc_series_from_arrays(
        symbol=full_symbol,
        timeframe=timeframe,
        open_ts=o_ts_sl,
        open_p=o_sl,
        high_p=h_sl,
        low_p=l_sl,
        close_p=c_sl,
        cost_spec=spec,
        close_ts=c_ts_sl if is_session_bar else None,
        is_24x7=False,
        has_price_limits=has_price_limits,
        eval_window_mask=ew_mask,
    )


def compute_archive_panel_weights(
    series_by_code: Mapping[str, OHLCVSeries],
    active_masks_by_code: Mapping[str, np.ndarray],
    *,
    corr_weights: Mapping[str, float] = ARCHIVE_CORR_CLUSTER_WEIGHTS,
    len_clip: tuple[float, float] = (0.4, 2.0),
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Compute Split v2 two-level panel balance weights strictly inside `active_masks_by_code` (zero fold leak!).

    Level 1 (`w_corr`): Correlated-cluster discount (`au/ag=0.50`, `rb/hc=0.50`, `IF/IC=0.50`, `p/OI=0.65`, others `1.00`).
    Level 2 (`w_len(c, year)`): For each calendar year `y`, scales each active symbol's bars by
      `clip(median_active_bars(y) / active_bars(c, y), len_clip[0], len_clip[1])`,
      giving day-only symbols (`IF/IC/T/c`) equal annual training voice as long-night symbols (`au/ag/sc`).
    """
    lo_clip, hi_clip = float(len_clip[0]), float(len_clip[1])
    codes = sorted(series_by_code.keys())

    years_by_code: dict[str, np.ndarray] = {}
    counts_by_year: dict[int, dict[str, int]] = {}
    for c in codes:
        ser = series_by_code[c]
        m = np.asarray(active_masks_by_code[c], dtype=bool)
        # Extract calendar year strictly from bar close_ts (wall-clock epoch -> UTC year == Shanghai year)
        yrs = np.empty(ser.n, dtype=np.int32)
        yrs.fill(-1)
        idx_act = np.where(m)[0]
        if idx_act.size > 0:
            # Fast vectorized Gregorian year extraction via numpy datetime64[s]
            act_yrs = (ser.close_ts[idx_act].astype("datetime64[s]").astype("datetime64[Y]").astype(np.int64) + 1970).astype(np.int32)
            yrs[idx_act] = act_yrs
            u_yrs, u_cnts = np.unique(act_yrs, return_counts=True)
            for yy, cnt in zip(u_yrs.tolist(), u_cnts.tolist()):
                counts_by_year.setdefault(int(yy), {})[c] = int(cnt)
        years_by_code[c] = yrs

    med_by_year: dict[int, float] = {
        yy: float(np.median(list(sym_cnts.values())))
        for yy, sym_cnts in counts_by_year.items()
        if sym_cnts
    }

    weights_by_code: dict[str, np.ndarray] = {}
    audit_by_code: dict[str, dict[str, Any]] = {}
    for c in codes:
        ser = series_by_code[c]
        nc = normalize_code(c)
        w_corr = float(corr_weights.get(nc, 1.0))
        w_arr = np.zeros(ser.n, dtype=np.float64)
        yrs = years_by_code[c]
        w_len_by_y: dict[str, float] = {}
        for yy, sym_cnts in sorted(counts_by_year.items()):
            cnt = sym_cnts.get(c, 0)
            if cnt <= 0:
                continue
            w_len = float(np.clip(med_by_year[yy] / float(cnt), lo_clip, hi_clip))
            w_arr[yrs == yy] = w_corr * w_len
            w_len_by_y[str(yy)] = round(w_len, 4)
        weights_by_code[c] = w_arr
        m = np.asarray(active_masks_by_code[c], dtype=bool)
        audit_by_code[c] = {
            "w_corr": w_corr,
            "active_bars": int(np.sum(m)),
            "effective_bar_mass": round(float(np.sum(w_arr[m])), 2) if np.any(m) else 0.0,
            "w_len_by_year": w_len_by_y,
        }

    audit = {
        "len_clip": [lo_clip, hi_clip],
        "median_active_bars_by_year": {str(y): round(v, 1) for y, v in sorted(med_by_year.items())},
        "by_symbol": audit_by_code,
    }
    return weights_by_code, audit
