"""Per-leg China domestic futures settlement-day tracker, FIFO lot-batch accounting,
and exact RMB commission + `0t / 1t / 2t` slippage engine for `EV03 / FILL_BRIDGE_G0`.

Key guarantees (RC2.1 L600-L602 & EV03):
- Strictly lives in the clearing/cost layer (ZERO calendar hardcoding in feature/signal modules, D-75).
- Distinguishes true settlement days accurately across:
  * Night session (`21:00..02:30`) -> next daytime session (`09:00..15:00`) = SAME settlement day (`平今`);
  * Friday night (`21:00..Sat 02:30`) -> Monday afternoon (`13:30..15:00`) = SAME settlement day (`平今`);
  * Friday daytime (`09:00..15:00`) -> Monday morning (`09:00..11:30`) = CROSS settlement day (`平昨`);
  * Multi-day night-to-morning (e.g., Tue night -> Thu morning) = CROSS settlement day (`平昨`), avoiding
    the `RC2.1 L602` pitfall of calling adjacent-bar `_is_new_settlement_day(t1, t2)` on distant trades;
  * `>= 12`-day holiday reset = CROSS settlement day (`平昨`).
- Supports FIFO lot-batch splitting when closing mixed yesterday (`平昨`) + today (`平今`) holdings,
  and integer single-lot floor (`lots == 1` -> `SINGLE_LOT_LIMITED` on half-close attempt).
- Computes `0t` strictly from exact per-leg open + close fees (`0 < cost_0t < cost_1t < cost_2t`),
  never halving preset roundtrip tables, never double-charging, and explicitly exposing `fee_src`
  (`OFF` vs `3RD` provisional) and legacy-engine cost deltas (`core_v1` / `data_guard` preset).
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
import datetime as dt
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .guard import EV03GuardError, guard_d10_symbol


@dataclass(frozen=True)
class ContractFeeSpec:
    code: str
    name: str
    multiplier: int
    tick: float
    tick_yuan: float
    ref_price: float
    fee_open_kind: str  # "lot" (yuan/lot) or "bp" (parts per 10,000 of notional)
    fee_open_val: float
    fee_close_today_kind: str
    fee_close_today_val: float
    fee_close_yday_kind: str
    fee_close_yday_val: float
    fee_src: str  # "OFF" (official exchange text) or "3RD" (provisional third-party)
    spec_src: str  # "OFF" or "GEN"
    note: str = ""

    @property
    def is_provisional_fee(self) -> bool:
        return self.fee_src != "OFF"

    @property
    def has_distinct_intraday_rate(self) -> bool:
        return (self.fee_close_today_kind != self.fee_close_yday_kind) or (
            abs(self.fee_close_today_val - self.fee_close_yday_val) > 1e-12
        )

    def ref_intraday_roundtrip_yuan(self) -> float:
        t = self.ref_price * self.multiplier
        return compute_leg_fee_yuan(self.fee_open_kind, self.fee_open_val, t, 1) + compute_leg_fee_yuan(
            self.fee_close_today_kind, self.fee_close_today_val, t, 1
        )

    def ref_overnight_roundtrip_yuan(self) -> float:
        t = self.ref_price * self.multiplier
        return compute_leg_fee_yuan(self.fee_open_kind, self.fee_open_val, t, 1) + compute_leg_fee_yuan(
            self.fee_close_yday_kind, self.fee_close_yday_val, t, 1
        )

    def legacy_conservative_roundtrip_price(self, slippage_ticks: float = 1.0, fee_buffer_mult: float = 1.03) -> float:
        """Exact reproduction of E01 / data_guard legacy conservative roundtrip price formula."""
        f_intra_t = round(self.ref_intraday_roundtrip_yuan() / self.tick_yuan, 3)
        f_over_t = round(self.ref_overnight_roundtrip_yuan() / self.tick_yuan, 3)
        fee_t = max(f_intra_t, f_over_t)
        return (fee_t * float(fee_buffer_mult) + float(slippage_ticks)) * float(self.tick)


# Frozen D10 contract & exchange fee specs aligned 1-to-1 with
# `e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json` (verified at runtime).
D10_CONTRACT_SPECS: Dict[str, ContractFeeSpec] = {
    "CZCE.OI": ContractFeeSpec(
        code="CZCE.OI", name="菜油", multiplier=10, tick=1.0, tick_yuan=10.0, ref_price=9844.0,
        fee_open_kind="lot", fee_open_val=2.0,
        fee_close_today_kind="lot", fee_close_today_val=2.0,
        fee_close_yday_kind="lot", fee_close_yday_val=2.0,
        fee_src="OFF", spec_src="GEN", note="乘数 10 吨/手为通用规格",
    ),
    "CZCE.SA": ContractFeeSpec(
        code="CZCE.SA", name="纯碱", multiplier=20, tick=1.0, tick_yuan=20.0, ref_price=968.0,
        fee_open_kind="bp", fee_open_val=1.0,
        fee_close_today_kind="bp", fee_close_today_val=1.0,
        fee_close_yday_kind="bp", fee_close_yday_val=1.0,
        fee_src="3RD", spec_src="OFF", note="第三方万分之1暂估",
    ),
    "DCE.jm": ContractFeeSpec(
        code="DCE.jm", name="焦煤", multiplier=60, tick=0.5, tick_yuan=30.0, ref_price=1393.2,
        fee_open_kind="bp", fee_open_val=1.0,
        fee_close_today_kind="bp", fee_close_today_val=1.0,
        fee_close_yday_kind="bp", fee_close_yday_val=1.0,
        fee_src="3RD", spec_src="GEN", note="第三方暂估(大商所官网未直取)",
    ),
    "DCE.lh": ContractFeeSpec(
        code="DCE.lh", name="生猪", multiplier=16, tick=5.0, tick_yuan=80.0, ref_price=10320.0,
        fee_open_kind="bp", fee_open_val=1.0,
        fee_close_today_kind="bp", fee_close_today_val=2.0,
        fee_close_yday_kind="bp", fee_close_yday_val=1.0,
        fee_src="3RD", spec_src="GEN", note="平今万分之2高于平昨万分之1(第三方暂估)",
    ),
    "DCE.p": ContractFeeSpec(
        code="DCE.p", name="棕榈油", multiplier=10, tick=2.0, tick_yuan=20.0, ref_price=9065.0,
        fee_open_kind="lot", fee_open_val=2.5,
        fee_close_today_kind="lot", fee_close_today_val=2.5,
        fee_close_yday_kind="lot", fee_close_yday_val=2.5,
        fee_src="3RD", spec_src="GEN", note="第三方暂估; 保留历史脚注 INC-E01-S2-01",
    ),
    "INE.sc": ContractFeeSpec(
        code="INE.sc", name="原油", multiplier=1000, tick=0.1, tick_yuan=100.0, ref_price=584.1,
        fee_open_kind="lot", fee_open_val=20.0,
        fee_close_today_kind="lot", fee_close_today_val=0.0,
        fee_close_yday_kind="lot", fee_close_yday_val=20.0,
        fee_src="OFF", spec_src="OFF", note="平今免收(0元), 平昨20元/手",
    ),
    "SHFE.ni": ContractFeeSpec(
        code="SHFE.ni", name="镍", multiplier=1, tick=10.0, tick_yuan=10.0, ref_price=121970.0,
        fee_open_kind="lot", fee_open_val=3.0,
        fee_close_today_kind="lot", fee_close_today_val=3.0,
        fee_close_yday_kind="lot", fee_close_yday_val=3.0,
        fee_src="OFF", spec_src="OFF", note="固定3元/手",
    ),
    "SHFE.ru": ContractFeeSpec(
        code="SHFE.ru", name="橡胶", multiplier=10, tick=5.0, tick_yuan=50.0, ref_price=19195.0,
        fee_open_kind="lot", fee_open_val=3.0,
        fee_close_today_kind="lot", fee_close_today_val=0.0,
        fee_close_yday_kind="lot", fee_close_yday_val=3.0,
        fee_src="OFF", spec_src="OFF", note="平今免收(0元), 平昨3元/手",
    ),
    "SHFE.sn": ContractFeeSpec(
        code="SHFE.sn", name="锡", multiplier=1, tick=10.0, tick_yuan=10.0, ref_price=349060.0,
        fee_open_kind="lot", fee_open_val=3.0,
        fee_close_today_kind="lot", fee_close_today_val=3.0,
        fee_close_yday_kind="lot", fee_close_yday_val=3.0,
        fee_src="OFF", spec_src="OFF", note="固定3元/手",
    ),
    "SHFE.sp": ContractFeeSpec(
        code="SHFE.sp", name="纸浆", multiplier=10, tick=2.0, tick_yuan=20.0, ref_price=4692.0,
        fee_open_kind="bp", fee_open_val=0.2,
        fee_close_today_kind="bp", fee_close_today_val=0.0,
        fee_close_yday_kind="bp", fee_close_yday_val=0.2,
        fee_src="OFF", spec_src="OFF", note="平今免收(0bp), 平昨0.2bp",
    ),
}


def compute_leg_fee_yuan(kind: str, val: float, notional_per_lot: float, lots: int) -> float:
    if lots <= 0:
        return 0.0
    if kind == "lot":
        return float(val) * float(lots)
    if kind == "bp":
        return float(notional_per_lot) * float(lots) * float(val) / 10000.0
    raise EV03GuardError("UNKNOWN_FEE_KIND", f"Unsupported fee kind '{kind}'")


def validate_specs_against_cost_table_json(cost_table_path: str) -> Dict[str, Any]:
    """Verify D10_CONTRACT_SPECS matches `cost_table.json` on all 10 D10 symbols."""
    with open(cost_table_path, "r", encoding="utf-8") as f:
        rows = json.loads(f.read())
    by_code = {str(r["code"]).strip(): r for r in rows}
    checked: Dict[str, Any] = {}
    for code, spec in sorted(D10_CONTRACT_SPECS.items()):
        if code not in by_code:
            raise EV03GuardError("COST_TABLE_SYMBOL_MISSING", code)
        r = by_code[code]
        if int(r["multiplier"]) != spec.multiplier or abs(float(r["tick"]) - spec.tick) > 1e-12:
            raise EV03GuardError("COST_TABLE_SPEC_MISMATCH", f"{code}: json={r} vs spec={spec}")
        if abs(float(r["tick_yuan"]) - spec.tick_yuan) > 1e-9:
            raise EV03GuardError("COST_TABLE_TICK_YUAN_MISMATCH", code)
        intra_y = round(spec.ref_intraday_roundtrip_yuan(), 3)
        over_y = round(spec.ref_overnight_roundtrip_yuan(), 3)
        if abs(intra_y - float(r["fee_intraday_yuan"])) > 0.002 or abs(over_y - float(r["fee_overnight_yuan"])) > 0.002:
            raise EV03GuardError(
                "COST_TABLE_FEE_MISMATCH",
                f"{code}: intra={intra_y} vs {r['fee_intraday_yuan']}; over={over_y} vs {r['fee_overnight_yuan']}",
            )
        checked[code] = {
            "multiplier": spec.multiplier,
            "tick": spec.tick,
            "tick_yuan": spec.tick_yuan,
            "fee_open": f"{spec.fee_open_val:g} ({spec.fee_open_kind})",
            "fee_close_today": f"{spec.fee_close_today_val:g} ({spec.fee_close_today_kind})",
            "fee_close_yday": f"{spec.fee_close_yday_val:g} ({spec.fee_close_yday_kind})",
            "ref_intraday_yuan": intra_y,
            "ref_overnight_yuan": over_y,
            "fee_src": spec.fee_src,
            "spec_src": spec.spec_src,
            "is_provisional_fee": spec.is_provisional_fee,
            "has_distinct_intraday_rate": spec.has_distinct_intraday_rate,
        }
    return {
        "n_symbols_verified": len(checked),
        "all_10_match_cost_table_json": True,
        "provisional_3rd_fee_symbols": sorted(c for c, s in D10_CONTRACT_SPECS.items() if s.is_provisional_fee),
        "distinct_close_today_symbols": sorted(c for c, s in D10_CONTRACT_SPECS.items() if s.has_distinct_intraday_rate),
        "specs": checked,
    }


def _next_weekday_date(d: dt.date) -> dt.date:
    nxt = d + dt.timedelta(days=1)
    while nxt.weekday() >= 5:  # Sat=5, Sun=6
        nxt += dt.timedelta(days=1)
    return nxt


def resolve_settlement_day_standalone(
    ts_shanghai: int,
    trading_dates_sorted: Optional[Sequence[str]] = None,
) -> str:
    """Resolve China domestic futures settlement trading day (`YYYY-MM-DD`) for a Shanghai wall-clock timestamp.

    Rules:
    - Daytime session (`04:00 <= tod < 18:00`, covers `09:00..15:15`): settlement day is that calendar date `D`.
    - Evening night session (`18:00 <= tod < 24:00`, covers `21:00..23:59`): belongs to the NEXT trading day
      strictly `> D` (e.g., Mon-Thu night -> D+1; Fri night -> Monday or first post-holiday trading day!).
    - Post-midnight night session (`00:00 <= tod < 04:00`, covers `00:00..02:30` for INE.sc/SHFE.ni/SHFE.sn):
      * On Tue-Fri (`weekday in 1..4`): belongs to calendar date `D` (or first trading day `>= D`);
      * On Saturday (`weekday == 5`, continuation of Friday night): belongs to next trading day `> D` (Monday+).
    """
    t = dt.datetime.fromtimestamp(int(ts_shanghai), tz=dt.timezone.utc)
    cal_date = t.date()
    cal_str = cal_date.isoformat()
    tod_min = t.hour * 60 + t.minute

    if 4 * 60 <= tod_min < 18 * 60:
        # Daytime session belongs to its own calendar trading date
        return cal_str

    if tod_min >= 18 * 60:
        # Evening night session belongs to strictly next trading day (> cal_date)
        if trading_dates_sorted:
            pos = bisect.bisect_right(trading_dates_sorted, cal_str)
            if pos < len(trading_dates_sorted):
                return str(trading_dates_sorted[pos])
        return _next_weekday_date(cal_date).isoformat()

    # Post-midnight 00:00..03:59
    if cal_date.weekday() < 5:
        if trading_dates_sorted:
            pos = bisect.bisect_left(trading_dates_sorted, cal_str)
            if pos < len(trading_dates_sorted):
                return str(trading_dates_sorted[pos])
        return cal_str
    # Saturday/Sunday early morning (e.g., Sat 00:30 continuation of Fri night)
    if trading_dates_sorted:
        pos = bisect.bisect_right(trading_dates_sorted, cal_str)
        if pos < len(trading_dates_sorted):
            return str(trading_dates_sorted[pos])
    return _next_weekday_date(cal_date).isoformat()


class SettlementDayCalendar:
    """Contract-level settlement day resolver backed by real daytime session dates."""

    def __init__(self, trading_dates: Sequence[str], *, source: str = "EXCHANGE_SESSION_BAR_DATES") -> None:
        self.trading_dates: Tuple[str, ...] = tuple(sorted(set(str(d)[:10] for d in trading_dates if d)))
        self.source = str(source)

    @classmethod
    def from_bars(cls, bars: Sequence[Dict[str, Any]]) -> "SettlementDayCalendar":
        day_dates: List[str] = []
        for b in bars:
            ot = int(b.get("open_ts", b.get("time", 0)))
            t = dt.datetime.fromtimestamp(ot, tz=dt.timezone.utc)
            tod_min = t.hour * 60 + t.minute
            if 4 * 60 <= tod_min < 18 * 60:
                day_dates.append(t.date().isoformat())
        src = "EXCHANGE_SESSION_BAR_DATES" if day_dates else "CALENDAR_RULE_FALLBACK"
        return cls(day_dates, source=src)

    def settlement_day_of(self, ts_shanghai: int) -> str:
        return resolve_settlement_day_standalone(ts_shanghai, self.trading_dates if self.trading_dates else None)

    def is_same_settlement_day(self, open_ts: int, close_ts: int) -> bool:
        if abs(int(close_ts) - int(open_ts)) >= 12 * 86400:
            return False
        return self.settlement_day_of(open_ts) == self.settlement_day_of(close_ts)


def compute_roundtrip_0t_1t_2t_yuan(
    symbol: str,
    entry_px: float,
    exit_px: float,
    lots: int,
    *,
    is_intraday_close_today: bool,
    fee_multiplier: float = 1.0,
) -> Dict[str, Any]:
    """Compute exact per-leg open/close fees and `0t / 1t / 2t` total costs in RMB.

    - `0t` removes ONLY slippage (`slip_0t_yuan == 0.0`) while keeping full bilateral commission!
    - `1t` adds `1 * tick * multiplier * lots` slippage (0.5 tick per leg).
    - `2t` adds `2 * tick * multiplier * lots` slippage (1.0 tick per leg).
    - Asserts strict monotonicity `0 < cost_0t_yuan < cost_1t_yuan < cost_2t_yuan`.
    """
    code = guard_d10_symbol(symbol, context="compute_roundtrip_0t_1t_2t_yuan")
    spec = D10_CONTRACT_SPECS[code]
    if lots <= 0:
        raise EV03GuardError("INVALID_LOTS", f"lots must be >= 1, got {lots}")
    if not (math.isfinite(entry_px) and entry_px > 0.0 and math.isfinite(exit_px) and exit_px > 0.0):
        raise EV03GuardError("INVALID_PRICE", f"entry_px={entry_px}, exit_px={exit_px}")

    notional_open = float(entry_px) * float(spec.multiplier)
    notional_close = float(exit_px) * float(spec.multiplier)
    open_fee_y = compute_leg_fee_yuan(spec.fee_open_kind, spec.fee_open_val, notional_open, lots) * float(fee_multiplier)
    if is_intraday_close_today:
        close_fee_y = (
            compute_leg_fee_yuan(spec.fee_close_today_kind, spec.fee_close_today_val, notional_close, lots)
            * float(fee_multiplier)
        )
    else:
        close_fee_y = (
            compute_leg_fee_yuan(spec.fee_close_yday_kind, spec.fee_close_yday_val, notional_close, lots)
            * float(fee_multiplier)
        )
    fee_total_y = open_fee_y + close_fee_y
    slip_0t_y = 0.0
    slip_1t_y = 1.0 * float(spec.tick) * float(spec.multiplier) * float(lots)
    slip_2t_y = 2.0 * float(spec.tick) * float(spec.multiplier) * float(lots)

    cost_0t_y = fee_total_y + slip_0t_y
    cost_1t_y = fee_total_y + slip_1t_y
    cost_2t_y = fee_total_y + slip_2t_y

    if not (0.0 < cost_0t_y < cost_1t_y < cost_2t_y):
        raise EV03GuardError(
            "COST_MONOTONICITY_BREACH",
            f"{code}: 0t={cost_0t_y}, 1t={cost_1t_y}, 2t={cost_2t_y}",
        )

    denom_px = float(spec.multiplier) * float(lots)
    return {
        "symbol": code,
        "lots": int(lots),
        "multiplier": spec.multiplier,
        "tick": spec.tick,
        "is_intraday_close_today": bool(is_intraday_close_today),
        "close_fee_tier": "CLOSE_TODAY" if is_intraday_close_today else "CLOSE_YDAY",
        "open_fee_yuan": open_fee_y,
        "close_fee_yuan": close_fee_y,
        "fee_yuan": fee_total_y,
        "slip_0t_yuan": slip_0t_y,
        "slip_1t_yuan": slip_1t_y,
        "slip_2t_yuan": slip_2t_y,
        "cost_0t_yuan": cost_0t_y,
        "cost_1t_yuan": cost_1t_y,
        "cost_2t_yuan": cost_2t_y,
        "cost_0t_price": cost_0t_y / denom_px,
        "cost_1t_price": cost_1t_y / denom_px,
        "cost_2t_price": cost_2t_y / denom_px,
        "strict_monotonic_0t_lt_1t_lt_2t": True,
        "fee_src": spec.fee_src,
        "is_provisional_fee": spec.is_provisional_fee,
    }


def compute_legacy_cost_comparison(
    symbol: str,
    entry_px: float,
    exit_px: float,
    lots: int,
    *,
    is_intraday_close_today: bool,
) -> Dict[str, Any]:
    """Quantify exact differences vs legacy engines (never copying legacy errors!):
    1. `core_v1`: ignored contract multiplier & commission completely, deducting flat `1*tick` or `2*tick`.
    2. `E01 / data_guard` preset: used `max(intraday_ref, overnight_ref) * 1.03 + slip` at fixed 2026-11-11 ref price.
    """
    code = guard_d10_symbol(symbol, context="compute_legacy_cost_comparison")
    spec = D10_CONTRACT_SPECS[code]
    ev03 = compute_roundtrip_0t_1t_2t_yuan(
        code, entry_px, exit_px, lots, is_intraday_close_today=is_intraday_close_today
    )
    core_v1_1t_yuan = 1.0 * spec.tick * spec.multiplier * lots
    core_v1_2t_yuan = 2.0 * spec.tick * spec.multiplier * lots
    e01_preset_1t_px = spec.legacy_conservative_roundtrip_price(slippage_ticks=1.0)
    e01_preset_2t_px = spec.legacy_conservative_roundtrip_price(slippage_ticks=2.0)
    e01_preset_1t_yuan = e01_preset_1t_px * spec.multiplier * lots
    e01_preset_2t_yuan = e01_preset_2t_px * spec.multiplier * lots
    return {
        "symbol": code,
        "ev03_0t_yuan": ev03["cost_0t_yuan"],
        "ev03_1t_yuan": ev03["cost_1t_yuan"],
        "ev03_2t_yuan": ev03["cost_2t_yuan"],
        "core_v1_omitted_commission_yuan": ev03["fee_yuan"],
        "core_v1_1t_slip_only_yuan": core_v1_1t_yuan,
        "core_v1_2t_slip_only_yuan": core_v1_2t_yuan,
        "e01_preset_1t_price": e01_preset_1t_px,
        "e01_preset_2t_price": e01_preset_2t_px,
        "e01_preset_1t_yuan": e01_preset_1t_yuan,
        "e01_preset_2t_yuan": e01_preset_2t_yuan,
        "delta_ev03_minus_e01_1t_yuan": ev03["cost_1t_yuan"] - e01_preset_1t_yuan,
        "delta_ev03_minus_e01_2t_yuan": ev03["cost_2t_yuan"] - e01_preset_2t_yuan,
    }


@dataclass
class LotBatch:
    lots: int
    entry_px: float
    entry_ts: int
    entry_settle_day: str
    open_fee_yuan_per_lot: float


class PositionLotLedger:
    """FIFO multi-batch position lot ledger supporting mixed yesterday/today (`平昨/平今`) partial exits
    and single-lot (`lots == 1`) floor enforcement (`SINGLE_LOT_LIMITED`).
    """

    def __init__(self, symbol: str, side: int) -> None:
        self.symbol = guard_d10_symbol(symbol, context="PositionLotLedger")
        if side not in (-1, 1):
            raise EV03GuardError("INVALID_SIDE", f"side must be +1 or -1, got {side}")
        self.side = int(side)
        self.spec = D10_CONTRACT_SPECS[self.symbol]
        self.batches: List[LotBatch] = []

    @property
    def total_lots(self) -> int:
        return sum(b.lots for b in self.batches)

    def open_batch(self, lots: int, entry_px: float, entry_ts: int, settle_day: str) -> Dict[str, Any]:
        if lots <= 0:
            raise EV03GuardError("INVALID_LOTS", f"open lots={lots}")
        notional_per_lot = float(entry_px) * float(self.spec.multiplier)
        open_fee_per_lot = compute_leg_fee_yuan(self.spec.fee_open_kind, self.spec.fee_open_val, notional_per_lot, 1)
        batch = LotBatch(
            lots=int(lots),
            entry_px=float(entry_px),
            entry_ts=int(entry_ts),
            entry_settle_day=str(settle_day),
            open_fee_yuan_per_lot=open_fee_per_lot,
        )
        self.batches.append(batch)
        return {
            "symbol": self.symbol,
            "side": self.side,
            "lots_opened": int(lots),
            "entry_px": float(entry_px),
            "entry_settle_day": str(settle_day),
            "open_fee_yuan": open_fee_per_lot * float(lots),
            "total_lots_after": self.total_lots,
        }

    def request_half_partial_close_lots(self) -> Tuple[int, Optional[str]]:
        """Floor half of current integer lots; returns `(0, 'SINGLE_LOT_LIMITED')` when `total_lots == 1`."""
        cur = self.total_lots
        if cur <= 0:
            return 0, "NO_OPEN_POSITION"
        half = cur // 2
        if half < 1:
            return 0, "SINGLE_LOT_LIMITED"
        return half, None

    def close_fifo(
        self,
        close_lots: int,
        exit_px: float,
        exit_ts: int,
        exit_settle_day: str,
        *,
        slippage_ticks: float = 1.0,
    ) -> Dict[str, Any]:
        """FIFO close `close_lots`, splitting across yesterday (`平昨`) and today (`平今`) batches."""
        if close_lots <= 0 or close_lots > self.total_lots:
            raise EV03GuardError("INVALID_CLOSE_LOTS", f"close_lots={close_lots} vs open={self.total_lots}")

        rem = int(close_lots)
        gross_pnl_y = 0.0
        open_fee_alloc_y = 0.0
        close_today_fee_y = 0.0
        close_yday_fee_y = 0.0
        lots_close_today = 0
        lots_close_yday = 0
        legs: List[Dict[str, Any]] = []
        notional_close = float(exit_px) * float(self.spec.multiplier)

        while rem > 0 and self.batches:
            b = self.batches[0]
            take = min(rem, b.lots)
            is_today = (b.entry_settle_day == str(exit_settle_day)) and (abs(int(exit_ts) - int(b.entry_ts)) < 12 * 86400)
            if is_today:
                cf = compute_leg_fee_yuan(self.spec.fee_close_today_kind, self.spec.fee_close_today_val, notional_close, take)
                close_today_fee_y += cf
                lots_close_today += take
                tier = "CLOSE_TODAY"
            else:
                cf = compute_leg_fee_yuan(self.spec.fee_close_yday_kind, self.spec.fee_close_yday_val, notional_close, take)
                close_yday_fee_y += cf
                lots_close_yday += take
                tier = "CLOSE_YDAY"

            gp = float(self.side) * (float(exit_px) - b.entry_px) * float(self.spec.multiplier) * float(take)
            of = b.open_fee_yuan_per_lot * float(take)
            gross_pnl_y += gp
            open_fee_alloc_y += of
            legs.append({
                "lots": take,
                "entry_px": b.entry_px,
                "entry_settle_day": b.entry_settle_day,
                "exit_settle_day": str(exit_settle_day),
                "close_tier": tier,
                "gross_pnl_yuan": gp,
                "open_fee_yuan": of,
                "close_fee_yuan": cf,
            })
            b.lots -= take
            if b.lots == 0:
                self.batches.pop(0)
            rem -= take

        close_fee_y = close_today_fee_y + close_yday_fee_y
        fee_total_y = open_fee_alloc_y + close_fee_y
        slip_y = float(slippage_ticks) * float(self.spec.tick) * float(self.spec.multiplier) * float(close_lots)
        net_pnl_y = gross_pnl_y - fee_total_y - slip_y

        return {
            "symbol": self.symbol,
            "side": self.side,
            "lots_closed": int(close_lots),
            "lots_close_today": int(lots_close_today),
            "lots_close_yday": int(lots_close_yday),
            "remaining_lots": self.total_lots,
            "exit_px": float(exit_px),
            "exit_settle_day": str(exit_settle_day),
            "gross_pnl_yuan": gross_pnl_y,
            "open_fee_yuan": open_fee_alloc_y,
            "close_today_fee_yuan": close_today_fee_y,
            "close_yday_fee_yuan": close_yday_fee_y,
            "close_fee_yuan": close_fee_y,
            "fee_yuan": fee_total_y,
            "slippage_yuan": slip_y,
            "net_pnl_yuan": net_pnl_y,
            "fifo_legs": legs,
        }
