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
MAX_WARMUP_BARS: int = 700
MT4_H2_MAX_WARMUP_BARS: int = 600

# Exact UTC boundaries for MT4 D-69 8-cartridge vault (H1<=2020, H2=2021-2022, H3+C1=2023-2024, C2+C3=2025, C4+C5=2026+)
MT4_2021_START_UTC = int(dt.datetime(2021, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
MT4_2023_START_UTC = int(dt.datetime(2023, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
MT4_2025_START_UTC = int(dt.datetime(2025, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
MT4_2025H2_START_UTC = int(dt.datetime(2025, 7, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
MT4_2026_START_UTC = int(dt.datetime(2026, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
MT4_FORBIDDEN_TRAIN_SYMBOLS: frozenset[str] = frozenset({"USDCNH"})

# Full MA pool restored across all timeframes under ZPJ-authorized Read-Only Warmup Prefix (v5.5 + v5.7.1 240m)
FULL_MA_POOL: tuple[int, ...] = (3, 5, 10, 20, 35, 60, 120, 168, 300, 600)
MA_POOLS_BY_TF: dict[str, tuple[int, ...]] = {
    "5m": FULL_MA_POOL,
    "10m": FULL_MA_POOL,
    "15m": FULL_MA_POOL,
    "30m": FULL_MA_POOL,
    "60m": FULL_MA_POOL,
    "240m": FULL_MA_POOL,
}

# Order-time-known domestic futures night closes (minutes since 00:00 Shanghai wall clock).
# None = day-only instrument. Unregistered symbols degrade cleanly to (inf, 0) in D-75 helper (v5.6).
NIGHT_CLOSE_MINUTES: dict[str, int | None] = {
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
    "CFFEX.IM": None,
    "DCE.lh": None,
    "GFEX.lc": None,
}

# Equity index futures (CFFEX) trade continuously 09:30-11:30 with NO 10:15-10:30 morning halt.
NO_MORNING_1015_BREAK_CODES: set[str] = {"CFFEX.IM", "CFFEX.IF", "CFFEX.IH", "CFFEX.IC"}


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
            if cand in SECTOR_MAP:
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
    m = re.match(r"^([A-Za-z]+\.[A-Za-z]+)\d+$", clean)
    if m and m.group(1) in SECTOR_MAP:
        return SECTOR_MAP[m.group(1)]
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
    """Resolve cost spec from `cost_specs` or construct a conservative fallback for unseen symbols."""
    code = normalize_code(symbol)
    specs = cost_specs if cost_specs is not None else load_cost_specs()
    if code in specs:
        return specs[code]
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
    prev_in_day = (9 * 60.0 <= prev_min < 15 * 60.0)
    return bool(prev_in_day and int(curr_open_ts) >= prev_day + 15 * 3600)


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

    for i in range(n):
        ot = int(open_ts[i])
        day_start = _day_start_wall_ts(ot)
        open_min = (ot - day_start) / 60.0
        cap: int | None = None

        if 9 * 60.0 <= open_min < 11 * 60.0 + 30.0:
            # v5.8.4 Patch 4.1: Domestic 240m bar opening in morning session spans across lunch up to 15:00 close.
            if tf_seconds >= 14400:
                next_lim = int(open_ts[i + 1]) if (i + 1 < n) else (day_start + (15 * 60) * 60)
                if next_lim >= day_start + (15 * 60) * 60:
                    close_ts[i] = day_start + (15 * 60) * 60
                cap = day_start + (15 * 60) * 60
            else:
                cap = day_start + (11 * 60 + 30) * 60
            # Commodity <=30m bar opening before 10:15 cannot run past the 10:15 morning halt.
            # Note: Tianqin 60m bar opening at 10:00 spans 10:00-10:15 + 10:30-11:00 -> closes at 11:00.
            if has_1015_halt and tf_seconds <= 1800 and open_min < 10 * 60.0 + 15.0:
                cap = min(cap, day_start + (10 * 60 + 15) * 60)
        elif 13 * 60.0 <= open_min < 15 * 60.0:
            cap = day_start + (15 * 60) * 60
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
    is_24x7: bool = False,
    has_price_limits: bool = True,
    eval_window_mask: np.ndarray | None = None,
) -> OHLCVSeries:
    """Construct validated OHLCVSeries (rejects NaN/Inf, session-clamps close_ts, signed limit locks)."""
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
    close_ts = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=is_24x7)
    lock_dir = detect_limit_lock_dir(
        o_ts, o, h, l, c, cost_spec.tick, is_24x7=is_24x7, has_price_limits=has_price_limits
    )
    return OHLCVSeries(
        symbol=symbol,
        code=code,
        timeframe=timeframe,
        tf_seconds=tf_sec,
        open_ts=o_ts,
        close_ts=close_ts,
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
        if raw_ts.size > 0 and int(raw_ts[0]) > 10_000_000_000:
            raw_ts = raw_ts // 1000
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

    # D-69 H2 read-only warmup cap (<= 600 bars immediately before 2023-01-01 when evaluating H3+C1)
    eff_wb = wb
    if eval_start_ts is not None and MT4_2023_START_UTC <= int(eval_start_ts) < MT4_2025_START_UTC:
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
        elif 13 * 60 <= mins <= 15 * 60:
            b_ts = day_start + (15 * 60) * 60
            rem_min = 15 * 60 - mins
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
