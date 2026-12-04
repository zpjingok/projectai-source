"""Data loading guardrails, D-57 cost table, calendar-synchronized purged folds,
limit-lock detection, and D-75 order-time-known major session-break risk helpers.

Strictly obeys:
- Iron Rule 1 (no look-ahead): bar close = open_ts + tf_sec; session-close risk control
  uses order-time-known exchange schedules (never future timestamps t_{i+1}).
- Iron Rule 2 (real costs): D-57 intraday fee * 1.03 + slippage_ticks * tick (1t primary,
  2t/3t stress).
- Iron Rule 6 (D-75): feature/entry layers are pure bar-sequence; `bars_to_major_break`
  is strictly restricted to risk/exit evaluation layers and returns +inf for 7x24 assets.
- Iron Rule 8 (data separation): hard physical lock rejects any bar before 2025-01-01
  (even for indicator warmup) unless explicit closed-book authorization flag is set;
  2026 bars are blocked by default until frozen Step A manifest hash is provided.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from e08_backtest.core_v1.data import (
    NAME_MAP,
    SECTOR_MAP,
    TICK_MAP,
    UNIVERSE_INSTRUMENTS,
    get_symbol_sector,
    get_symbol_tick,
    load_bars,
)
from e08_backtest.core_v1.timeline import TF_SECONDS, epoch_shanghai_wall_clock

PROJECT_ROOT = Path(__file__).resolve().parents[2]
COST_TABLE_PATH = (
    PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-11_77_cost_table_claude" / "cost_table.json"
)

# Wall-clock boundary timestamps (encoded using core_v1 Shanghai wall-clock convention)
DESIGN_2025_START_TS = int(epoch_shanghai_wall_clock("2025-01-01 00:00:00"))
DESIGN_2026_START_TS = int(epoch_shanghai_wall_clock("2026-01-01 00:00:00"))

# Timeframe-capped MA pools (v5.2 Patch-2: prevents 600-bar warmup/mask from devouring 30m/60m)
MA_POOLS_BY_TF: dict[str, tuple[int, ...]] = {
    "5m": (3, 5, 10, 20, 35, 60, 120, 168, 300, 600),
    "10m": (3, 5, 10, 20, 35, 60, 120, 168, 300, 600),
    "15m": (3, 5, 10, 20, 35, 60, 120, 168, 300, 600),
    "30m": (3, 5, 10, 20, 35, 60, 120, 168),
    "60m": (3, 5, 10, 20, 35, 60, 120, 168),
}

# Order-time-known domestic futures major breaks (minutes since 00:00 Shanghai wall clock).
# Deliberately SKIPS 10:15 short morning break per ZPJ v4/v5.2 confirmation.
# Covers lunch break (11:30), day close (15:00), and instrument-specific night closes:
#   - 23:00: DCE.p, CZCE.OI, CZCE.SA, CZCE.SH, DCE.jm, SHFE.br, SHFE.ru, SHFE.sp
#   - 01:00: SHFE.ao, SHFE.ni, SHFE.sn
#   - 02:30: INE.sc
#   - None (day-only): CFFEX.IM, DCE.lh, GFEX.lc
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

# Day-session end minutes (all domestic commodities & equity index have 11:30 lunch & 15:00 close)
DAY_MAJOR_BREAK_MINUTES: tuple[int, ...] = (11 * 60 + 30, 15 * 60)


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

    def roundtrip_cost_price(
        self,
        slippage_ticks: float = 1.0,
        overnight: bool = False,
        fee_buffer_mult: float = 1.03,
    ) -> float:
        """Exact D-57 round-trip friction in price units: (fee_ticks * 1.03 + slippage_ticks) * tick."""
        fee_t = self.fee_overnight_ticks if overnight else self.fee_intraday_ticks
        return (fee_t * fee_buffer_mult + slippage_ticks) * self.tick

    def roundtrip_cost_ticks(
        self,
        slippage_ticks: float = 1.0,
        overnight: bool = False,
        fee_buffer_mult: float = 1.03,
    ) -> float:
        fee_t = self.fee_overnight_ticks if overnight else self.fee_intraday_ticks
        return fee_t * fee_buffer_mult + slippage_ticks


@dataclass(frozen=True)
class OHLCVSeries:
    """Clean numpy representation of a bar series (pure OHLC + timestamps + limit flags)."""

    symbol: str
    code: str
    timeframe: str
    tf_seconds: int
    open_ts: np.ndarray   # int64 epoch seconds (bar open)
    close_ts: np.ndarray  # int64 epoch seconds (bar close = open_ts + tf_seconds)
    open: np.ndarray      # float64
    high: np.ndarray      # float64
    low: np.ndarray       # float64
    close: np.ndarray     # float64
    is_limit_lock: np.ndarray  # bool: zero-range locked bar (high == low)
    cost_spec: InstrumentCostSpec

    @property
    def n(self) -> int:
        return int(self.close.shape[0])


def normalize_code(symbol: str) -> str:
    return symbol.replace("tianqin:", "").replace("KQ.i@", "").replace("KQ.m@", "").strip()


def load_cost_specs(cost_table_path: Path = COST_TABLE_PATH) -> dict[str, InstrumentCostSpec]:
    """Load D-57 per-symbol round-trip fee & tick specs."""
    raw = json.loads(cost_table_path.read_text(encoding="utf-8"))
    by_code = {row["code"]: row for row in raw}
    specs: dict[str, InstrumentCostSpec] = {}
    for code, cn_name, tick in UNIVERSE_INSTRUMENTS:
        row = by_code.get(code)
        if row is None:
            raise KeyError(f"Missing D-57 cost table entry for {code}")
        specs[code] = InstrumentCostSpec(
            code=code,
            name=cn_name,
            tick=float(get_symbol_tick(code)),
            sector=get_symbol_sector(code),
            fee_intraday_ticks=float(row["fee_intraday_ticks"]),
            fee_overnight_ticks=float(row.get("fee_overnight_ticks", row["fee_intraday_ticks"])),
        )
    return specs


def get_ma_pool_for_tf(tf: str) -> tuple[int, ...]:
    """Return timeframe-capped MA pool (v5.2 Patch-2)."""
    if tf not in MA_POOLS_BY_TF:
        raise ValueError(f"Unsupported timeframe '{tf}'. Expected one of {sorted(MA_POOLS_BY_TF)}")
    return MA_POOLS_BY_TF[tf]


def get_permutation_mask_len(tf: str) -> int:
    """Number of post-seam bars to mask after circular shift (= longest MA in tf pool)."""
    return max(get_ma_pool_for_tf(tf))


def detect_limit_lock_bars(
    open_p: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    tick: float,
) -> np.ndarray:
    """Detect zero-range locked bars (high == low within half-tick tolerance).

    On domestic futures, one-word limit-up/limit-down bars have `high == low` (cannot fill
    limit-up longs or limit-down shorts, and trapped stops must defer to first unlocked bar).
    """
    tol = max(1e-12, 0.25 * float(tick))
    return (high_p - low_p) <= tol


def build_ohlc_series_from_arrays(
    symbol: str,
    timeframe: str,
    open_ts: np.ndarray,
    open_p: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    cost_spec: InstrumentCostSpec,
) -> OHLCVSeries:
    """Construct an OHLCVSeries directly from numpy arrays (used in synthetic tests & loaders)."""
    tf_sec = TF_SECONDS[timeframe]
    o_ts = np.asarray(open_ts, dtype=np.int64)
    o = np.asarray(open_p, dtype=np.float64)
    h = np.asarray(high_p, dtype=np.float64)
    l = np.asarray(low_p, dtype=np.float64)
    c = np.asarray(close_p, dtype=np.float64)
    if not (o_ts.shape == o.shape == h.shape == l.shape == c.shape):
        raise ValueError("OHLC and timestamp arrays must have identical shape")
    if o.size > 0:
        if np.any(o <= 0) or np.any(h <= 0) or np.any(l <= 0) or np.any(c <= 0):
            raise ValueError("All OHLC prices must be strictly positive for log-space symmetry")
        if np.any(h < np.maximum(o, c) - 1e-9) or np.any(l > np.minimum(o, c) + 1e-9):
            raise ValueError("Invalid OHLC ordering: high < max(open, close) or low > min(open, close)")
        if np.any(np.diff(o_ts) <= 0):
            raise ValueError("Timestamps must be strictly monotonically increasing")
    locked = detect_limit_lock_bars(o, h, l, c, cost_spec.tick)
    return OHLCVSeries(
        symbol=symbol,
        code=normalize_code(symbol),
        timeframe=timeframe,
        tf_seconds=tf_sec,
        open_ts=o_ts,
        close_ts=o_ts + tf_sec,
        open=o,
        high=h,
        low=l,
        close=c,
        is_limit_lock=locked,
        cost_spec=cost_spec,
    )


def load_guarded_series(
    symbol: str,
    timeframe: str,
    *,
    allow_2026: bool = False,
    frozen_manifest_sha: str | None = None,
    data_cutoff: str | int | None = None,
    cost_specs: dict[str, InstrumentCostSpec] | None = None,
) -> OHLCVSeries:
    """Load real Tianqin OHLC bars with strict three-stage physical boundary locks.

    Locks enforced:
    1. HARD LOCK: bars with `open_ts < 2025-01-01 00:00:00` are ALWAYS excluded (zero
       Val_Pre2025 leakage, even for indicator warmup per v5.2 Patch-2).
    2. 2026 LOCK: bars with `open_ts >= 2026-01-01 00:00:00` are blocked unless
       `allow_2026=True` AND a non-empty `frozen_manifest_sha` is supplied.
    """
    if allow_2026 and not (frozen_manifest_sha and len(frozen_manifest_sha.strip()) >= 8):
        raise DataBoundaryViolation(
            "2026 exam access denied: `allow_2026=True` requires a valid frozen Step A manifest SHA."
        )
    code = normalize_code(symbol)
    specs = cost_specs if cost_specs is not None else load_cost_specs()
    if code not in specs:
        raise KeyError(f"Unknown universe symbol '{symbol}' (normalized '{code}')")

    full_symbol = f"KQ.i@{code}" if not symbol.startswith("KQ.") else symbol
    raw_bars = load_bars(full_symbol, timeframe, data_cutoff=data_cutoff)

    max_ts = None if allow_2026 else DESIGN_2026_START_TS
    filtered = [
        b
        for b in raw_bars
        if int(b["time"]) >= DESIGN_2025_START_TS
        and (max_ts is None or int(b["time"]) < max_ts)
    ]
    if not filtered:
        raise DataBoundaryViolation(f"No bars remaining after boundary lock for {full_symbol} {timeframe}")

    o_ts = np.fromiter((int(b["time"]) for b in filtered), dtype=np.int64, count=len(filtered))
    o = np.fromiter((float(b["open"]) for b in filtered), dtype=np.float64, count=len(filtered))
    h = np.fromiter((float(b["high"]) for b in filtered), dtype=np.float64, count=len(filtered))
    l = np.fromiter((float(b["low"]) for b in filtered), dtype=np.float64, count=len(filtered))
    c = np.fromiter((float(b["close"]) for b in filtered), dtype=np.float64, count=len(filtered))

    # Paranoia assert: zero pre-2025 leakage
    if int(o_ts[0]) < DESIGN_2025_START_TS:
        raise DataBoundaryViolation("Pre-2025 bar leaked past filter!")
    if (not allow_2026) and int(o_ts[-1]) >= DESIGN_2026_START_TS:
        raise DataBoundaryViolation("2026 bar leaked past Step A lock!")

    return build_ohlc_series_from_arrays(
        symbol=full_symbol,
        timeframe=timeframe,
        open_ts=o_ts,
        open_p=o,
        high_p=h,
        low_p=l,
        close_p=c,
        cost_spec=specs[code],
    )


# ---------------------------------------------------------------------------
# D-75 Risk/Exit Layer ONLY: Order-Time-Known Bars to Next Major Break
# ---------------------------------------------------------------------------

def compute_bars_to_major_break(
    close_ts: np.ndarray,
    tf_seconds: int,
    code: str,
    is_24x7: bool = False,
) -> np.ndarray:
    """Compute order-time-known remaining bars until next major break (lunch / day close / night close).

    STRICTLY FOR RISK / EXIT EVALUATION LAYERS ONLY (D-75). Never pass into features or entry models.
    Zero look-ahead: uses ONLY the current bar's close wall-clock timestamp `close_ts[i]` and the
    exchange's published schedule known at order time (never peeks `open_ts[i+1]`).
    Deliberately skips the 10:15 15-minute morning break.
    For 7x24 assets (`is_24x7=True`), returns `+inf` everywhere.
    """
    n = int(close_ts.shape[0])
    out = np.full(n, np.inf, dtype=np.float64)
    if is_24x7 or n == 0:
        return out

    norm_code = normalize_code(code)
    night_close = NIGHT_CLOSE_MINUTES.get(norm_code, None)
    tf_min = tf_seconds / 60.0

    for i in range(n):
        # core_v1 timestamps store Shanghai wall-clock as UTC epoch seconds
        t_utc = dt.datetime.fromtimestamp(int(close_ts[i]), tz=dt.timezone.utc)
        mins = t_utc.hour * 60.0 + t_utc.minute + t_utc.second / 60.0

        # Determine which session this bar close belongs to (known at decision time)
        if 9 * 60 <= mins <= 11 * 60 + 30:
            # Morning session -> next major break is 11:30 lunch (skipping 10:15 break)
            rem_min = (11 * 60 + 30) - mins
        elif 13 * 60 <= mins <= 15 * 60:
            # Afternoon session -> next major break is 15:00 day close
            rem_min = 15 * 60 - mins
        elif night_close is not None:
            if night_close >= 21 * 60:
                # Same-day night close (e.g., 23:00)
                if 21 * 60 <= mins <= night_close:
                    rem_min = night_close - mins
                else:
                    rem_min = 0.0
            else:
                # Post-midnight night close (01:00 or 02:30)
                if mins >= 21 * 60:
                    rem_min = (24 * 60 - mins) + night_close
                elif mins <= night_close:
                    rem_min = night_close - mins
                else:
                    rem_min = 0.0
        else:
            rem_min = 0.0

        out[i] = max(0.0, rem_min / tf_min)
    return out


def compute_expost_major_gap_flags(
    open_ts: np.ndarray,
    close_ts: np.ndarray,
    gap_minutes: float = 90.0,
) -> np.ndarray:
    """Ex-post attribution helper ONLY: True at bar `i` if `open_ts[i+1] - close_ts[i] >= gap_minutes`.

    WARNING: Uses `open_ts[i+1]`. Strictly forbidden in trading decisions or training labels.
    Use ONLY for ex-post gap slippage attribution in diagnostic reports.
    """
    n = int(open_ts.shape[0])
    flags = np.zeros(n, dtype=bool)
    if n <= 1:
        return flags
    gap_sec = gap_minutes * 60.0
    flags[:-1] = (open_ts[1:] - close_ts[:-1]) >= gap_sec
    return flags


# ---------------------------------------------------------------------------
# Calendar-Synchronized Purged & Embargoed Walk-Forward Folds (v5.2 Patch-2)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CalendarFold:
    fold_id: int
    train_start_ts: int
    train_end_ts: int     # exclusive (already purged by horizon_sec before val_start)
    val_start_ts: int
    val_end_ts: int       # exclusive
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
    """Build strictly synchronized calendar-timestamp expanding walk-forward folds across all symbols.

    v5.2 Patch-2: All 15 instruments MUST split on the EXACT same wall-clock calendar timestamps
    (never per-instrument bar quantiles!) so night-session commodities (2.34x bar count) and
    day-only equity indices never leak same-day macro shocks across train/val folds.

    Purging rule: any training sample whose label outcome window could extend into `val_start_ts`
    must be excluded (`sample_outcome_end_ts < val_start_ts`), enforced via `train_end_ts` plus
    explicit per-sample outcome purging in `purge_train_mask_by_outcome`.
    """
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
    """Return `(train_mask, val_mask)` strictly purging any train event whose outcome enters val."""
    train_mask = (
        (entry_close_ts >= fold.train_start_ts)
        & (entry_close_ts < fold.train_end_ts)
        & (outcome_end_ts < fold.val_start_ts)
    )
    val_mask = (entry_close_ts >= fold.val_start_ts) & (entry_close_ts < fold.val_end_ts)
    return train_mask, val_mask
