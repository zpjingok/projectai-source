"""Data loading guardrails, authorized read-only warmup prefix, D-57 cost table,
calendar-synchronized purged folds, signed trading-day limit-lock detection,
session-clamped close_ts, and D-75 major-break helpers (v5.5).

v5.5 Upgrades (ZPJ Authorized Option B):
- Authorized Read-Only Warmup Prefix (`warmup_bars <= MAX_WARMUP_BARS = 700`):
  * Restores full MA pool `(3, 5, 10, 20, 35, 60, 120, 168, 300, 600)` across ALL timeframes.
  * `OHLCVSeries.eval_window_mask` physically marks bars inside the official evaluation window
    (`2025` for Step A; `2026 < 2027` for Step B). Warmup bars (`eval_window_mask == False`)
    are strictly read-only indicator prefixes: NEVER labeled, NEVER weighted, NEVER fitted,
    NEVER scored.
- `get_permutation_mask_len` defaults to `2 * max_horizon` for frozen-signal shifts (no MA recompute).
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from e08_backtest.core_v1.data import (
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

DESIGN_2025_START_TS = int(epoch_shanghai_wall_clock("2025-01-01 00:00:00"))
DESIGN_2026_START_TS = int(epoch_shanghai_wall_clock("2026-01-01 00:00:00"))
DESIGN_2027_START_TS = int(epoch_shanghai_wall_clock("2027-01-01 00:00:00"))
MAX_WARMUP_BARS: int = 700

# Full MA pool restored across all timeframes under ZPJ-authorized Read-Only Warmup Prefix (v5.5)
FULL_MA_POOL: tuple[int, ...] = (3, 5, 10, 20, 35, 60, 120, 168, 300, 600)
MA_POOLS_BY_TF: dict[str, tuple[int, ...]] = {
    "5m": FULL_MA_POOL,
    "10m": FULL_MA_POOL,
    "15m": FULL_MA_POOL,
    "30m": FULL_MA_POOL,
    "60m": FULL_MA_POOL,
}

# Order-time-known domestic futures night closes (minutes since 00:00 Shanghai wall clock).
# None = day-only instrument. Unregistered non-24x7 symbols raise KeyError explicitly.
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

    def roundtrip_cost_price(
        self,
        slippage_ticks: float = 1.0,
        overnight: bool = False,
        fee_buffer_mult: float = 1.03,
    ) -> float:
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


def normalize_code(symbol: str) -> str:
    return symbol.replace("tianqin:", "").replace("KQ.i@", "").replace("KQ.m@", "").strip()


def load_cost_specs(cost_table_path: Path = COST_TABLE_PATH) -> dict[str, InstrumentCostSpec]:
    raw = json.loads(cost_table_path.read_text(encoding="utf-8"))
    by_code = {row["code"]: row for row in raw}
    specs: dict[str, InstrumentCostSpec] = {}
    for code, cn_name, _ in UNIVERSE_INSTRUMENTS:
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
) -> np.ndarray:
    """Detect signed one-word limit-up (`+1`) / limit-down (`-1`) locked bars (v5.4 [CE-2/CE-3]).

    Requires BOTH:
    1) Zero trading range: `high - low <= max(1e-12, 0.25 * tick)`
    2) Directional displacement consistent with a limit board:
       - `|ln(close[i] / session_ref)| >= session_move_threshold` (default 3.5%)
       - OR single-bar jump `|ln(close[i] / close[i-1])| >= single_bar_gap_threshold` (default 3.0%)
       - OR same-settlement-day continuation at the exact prior locked price (`|close[i] - close[i-1]| <= tol`).
    Strictly causal: `session_ref` resets ONLY on settlement-day transitions (never on lunch or
    night-to-morning breaks). Under log-price inversion `P' = anchor^2 / P` with exact zero-range
    locked bars, `limit_lock_dir(P') == -limit_lock_dir(P)`.
    """
    n = close_p.shape[0]
    lock_dir = np.zeros(n, dtype=np.int8)
    if n == 0:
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
    lock_dir = detect_limit_lock_dir(o_ts, o, h, l, c, cost_spec.tick, is_24x7=is_24x7)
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
) -> OHLCVSeries:
    """Load real Tianqin OHLC bars with strict three-stage boundary locks + authorized Read-Only Warmup Prefix.

    - Step A (`allow_2026=False`): official evaluation window is `[2025-01-01, 2026-01-01)`.
      Up to `warmup_bars` (<= 700) immediately preceding bars (`< 2025-01-01`) may be prepended
      STRICTLY as read-only indicator warmup (`eval_window_mask == False`): NEVER labeled,
      NEVER weighted, NEVER fitted, NEVER scored.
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

    code = normalize_code(symbol)
    specs = cost_specs if cost_specs is not None else load_cost_specs()
    if code not in specs:
        raise KeyError(f"Unknown universe symbol '{symbol}' (normalized '{code}')")

    full_symbol = f"KQ.i@{code}" if not symbol.startswith("KQ.") else symbol
    raw_bars = load_bars(full_symbol, timeframe, data_cutoff=data_cutoff)

    eval_start_ts = DESIGN_2026_START_TS if allow_2026 else DESIGN_2025_START_TS
    eval_end_ts = DESIGN_2027_START_TS if allow_2026 else DESIGN_2026_START_TS

    eval_bars = [
        b for b in raw_bars if eval_start_ts <= int(b["time"]) < eval_end_ts
    ]
    if not eval_bars:
        raise DataBoundaryViolation(f"No evaluation bars remaining after boundary lock for {full_symbol} {timeframe}")

    if wb > 0:
        if allow_2026:
            # Step B warms strictly from late 2025 (NEVER touches pre-2025!)
            pre_pool = [b for b in raw_bars if DESIGN_2025_START_TS <= int(b["time"]) < eval_start_ts]
        else:
            pre_pool = [b for b in raw_bars if int(b["time"]) < eval_start_ts]
        pre_bars = pre_pool[-wb:]
    else:
        pre_bars = []

    filtered = pre_bars + eval_bars
    o_ts = np.fromiter((int(b["time"]) for b in filtered), dtype=np.int64, count=len(filtered))
    o = np.fromiter((float(b["open"]) for b in filtered), dtype=np.float64, count=len(filtered))
    h = np.fromiter((float(b["high"]) for b in filtered), dtype=np.float64, count=len(filtered))
    l = np.fromiter((float(b["low"]) for b in filtered), dtype=np.float64, count=len(filtered))
    c = np.fromiter((float(b["close"]) for b in filtered), dtype=np.float64, count=len(filtered))
    ew_mask = (o_ts >= eval_start_ts) & (o_ts < eval_end_ts)

    if len(pre_bars) > wb:
        raise DataBoundaryViolation("Warmup prefix exceeded MAX_WARMUP_BARS!")
    if (not allow_2026) and int(o_ts[-1]) >= DESIGN_2026_START_TS:
        raise DataBoundaryViolation("2026 bar leaked past Step A lock!")
    if allow_2026 and int(o_ts[0]) < DESIGN_2025_START_TS:
        raise DataBoundaryViolation("Pre-2025 bar leaked into Step B warmup!")
    if allow_2026 and int(o_ts[-1]) >= DESIGN_2027_START_TS:
        raise DataBoundaryViolation("Post-2026 bar leaked past Step B 2027 upper lock!")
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
        cost_spec=specs[code],
        eval_window_mask=ew_mask,
    )


def load_forward_diagnostic_series(
    symbol: str,
    timeframe: str,
    *,
    data_cutoff: str | int,
    cost_specs: dict[str, InstrumentCostSpec] | None = None,
) -> OHLCVSeries:
    """Read-only series loader dedicated strictly to `forward_xray` ledger diagnostics.

    Enforces `DESIGN_2025_START_TS <= open_ts < DESIGN_2027_START_TS` and mandatory `data_cutoff`
    (Constitution Iron Rule 7), without touching `Val_Pre2025` or spoofing a Step B manifest SHA.
    """
    if data_cutoff is None or (isinstance(data_cutoff, str) and not data_cutoff.strip()):
        raise ValueError("data_cutoff is required for load_forward_diagnostic_series (Iron Rule 7)")
    code = normalize_code(symbol)
    specs = cost_specs if cost_specs is not None else load_cost_specs()
    if code not in specs:
        raise KeyError(f"Unknown universe symbol '{symbol}' (normalized '{code}')")

    full_symbol = f"KQ.i@{code}" if not symbol.startswith("KQ.") else symbol
    raw_bars = load_bars(full_symbol, timeframe, data_cutoff=data_cutoff)
    filtered = [
        b
        for b in raw_bars
        if DESIGN_2025_START_TS <= int(b["time"]) < DESIGN_2027_START_TS
    ]
    if not filtered:
        raise DataBoundaryViolation(f"No forward diagnostic bars for {full_symbol} {timeframe}")

    o_ts = np.fromiter((int(b["time"]) for b in filtered), dtype=np.int64, count=len(filtered))
    o = np.fromiter((float(b["open"]) for b in filtered), dtype=np.float64, count=len(filtered))
    h = np.fromiter((float(b["high"]) for b in filtered), dtype=np.float64, count=len(filtered))
    l = np.fromiter((float(b["low"]) for b in filtered), dtype=np.float64, count=len(filtered))
    c = np.fromiter((float(b["close"]) for b in filtered), dtype=np.float64, count=len(filtered))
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
    - Raises `KeyError` on unregistered non-24x7 symbols instead of silently returning 0.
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
        raise KeyError(
            f"Unregistered non-24x7 symbol '{code}' in NIGHT_CLOSE_MINUTES schedule "
            "(register its schedule or pass is_24x7=True)."
        )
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
