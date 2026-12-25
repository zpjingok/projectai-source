"""Exact `decimal.Decimal` cost, tick, multiplier, close-today (`平今`) vs close-overnight (`平昨`),
`1.2x` safety buffer, `3RD` provisional fee tagging, and `ADV-02B-RT-02` conservative pre-trade sizing.

Pure Python 3.9.6 standard library ONLY.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


FEE_BUFFER_MULT = Decimal("1.2")
PROVISIONAL_3RD_FEE_SYMBOLS = frozenset({"CZCE.SA", "DCE.jm", "DCE.lh", "DCE.p"})


@dataclass(frozen=True)
class D10CostContract:
    code: str
    name: str
    multiplier: Decimal
    tick: Decimal
    tick_yuan: Decimal
    fee_intraday_base_rt_yuan: Decimal
    fee_overnight_base_rt_yuan: Decimal
    fee_open_base_yuan: Decimal
    fee_close_today_base_yuan: Decimal
    fee_close_overnight_base_yuan: Decimal
    fee_src: str
    spec_src: str
    provisional_3rd_fee: bool
    note: str

    def open_fee_cny(self, lots: int, buffer_mult: Decimal = FEE_BUFFER_MULT) -> Decimal:
        return self.fee_open_base_yuan * buffer_mult * Decimal(lots)

    def close_fee_cny(self, lots: int, is_close_today: bool, buffer_mult: Decimal = FEE_BUFFER_MULT) -> Decimal:
        base = self.fee_close_today_base_yuan if is_close_today else self.fee_close_overnight_base_yuan
        return base * buffer_mult * Decimal(lots)

    def roundtrip_fee_cny(self, lots: int, is_close_today: bool, buffer_mult: Decimal = FEE_BUFFER_MULT) -> Decimal:
        return self.open_fee_cny(lots, buffer_mult) + self.close_fee_cny(lots, is_close_today, buffer_mult)

    def conservative_max_rt_fee_per_lot(self, buffer_mult: Decimal = FEE_BUFFER_MULT) -> Decimal:
        """`ADV-02B-RT-02`: Use conservative `max(fee_intraday, fee_overnight) * buffer_mult` in pre-trade sizing."""
        return max(self.fee_intraday_base_rt_yuan, self.fee_overnight_base_rt_yuan) * buffer_mult

    def slippage_cny(self, lots: int, slippage_ticks: int) -> Decimal:
        return Decimal(slippage_ticks) * self.tick * self.multiplier * Decimal(lots)

    def conservative_risk_per_lot_cny(
        self,
        stop_dist_price: Decimal,
        slippage_ticks: int,
        buffer_mult: Decimal = FEE_BUFFER_MULT,
    ) -> Decimal:
        """Exact Decimal conservative 1-lot risk denominator including stop distance, roundtrip slippage,
        and `ADV-02B-RT-02` `max(fee_intraday, fee_overnight) * 1.2`.
        """
        stop_loss_cny = stop_dist_price * self.multiplier
        slip_cny = Decimal(slippage_ticks) * self.tick * self.multiplier
        fee_cny = self.conservative_max_rt_fee_per_lot(buffer_mult)
        return stop_loss_cny + slip_cny + fee_cny

    def to_audit_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "multiplier": str(self.multiplier),
            "tick": str(self.tick),
            "tick_yuan": str(self.tick_yuan),
            "fee_intraday_base_rt_yuan": str(self.fee_intraday_base_rt_yuan),
            "fee_overnight_base_rt_yuan": str(self.fee_overnight_base_rt_yuan),
            "fee_open_base_yuan": str(self.fee_open_base_yuan),
            "fee_close_today_base_yuan": str(self.fee_close_today_base_yuan),
            "fee_close_overnight_base_yuan": str(self.fee_close_overnight_base_yuan),
            "fee_intraday_buffered_1p2x_yuan": str(self.fee_intraday_base_rt_yuan * FEE_BUFFER_MULT),
            "fee_overnight_buffered_1p2x_yuan": str(self.fee_overnight_base_rt_yuan * FEE_BUFFER_MULT),
            "conservative_sizing_fee_1p2x_yuan": str(self.conservative_max_rt_fee_per_lot(FEE_BUFFER_MULT)),
            "intraday_gt_overnight": self.fee_intraday_base_rt_yuan > self.fee_overnight_base_rt_yuan,
            "intraday_lt_overnight_close_today_free": self.fee_intraday_base_rt_yuan < self.fee_overnight_base_rt_yuan,
            "fee_src": self.fee_src,
            "spec_src": self.spec_src,
            "provisional_3rd_fee": self.provisional_3rd_fee,
            "note": self.note,
        }


# Frozen canonical D10 cost table matching `e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json`
# Verified against the JSON file at runtime inside the repo; enables 100% offline `/tmp` replay.
_CANONICAL_D10_RAW: Tuple[Dict[str, str], ...] = (
    {
        "code": "CZCE.OI",
        "name": "菜油",
        "multiplier": "10",
        "tick": "1.0",
        "fee_intraday_yuan": "4.0",
        "fee_overnight_yuan": "4.0",
        "fee_src": "OFF",
        "spec_src": "GEN",
        "note": "Official fee (2.0 open + 2.0 close); multiplier 10 t/lot.",
    },
    {
        "code": "CZCE.SA",
        "name": "纯碱",
        "multiplier": "20",
        "tick": "1.0",
        "fee_intraday_yuan": "3.872",
        "fee_overnight_yuan": "3.872",
        "fee_src": "3RD",
        "spec_src": "OFF",
        "note": "PROVISIONAL 3RD fee tag (1 bps reference notional -> 3.872 CNY/rt).",
    },
    {
        "code": "DCE.jm",
        "name": "焦煤",
        "multiplier": "60",
        "tick": "0.5",
        "fee_intraday_yuan": "16.718",
        "fee_overnight_yuan": "16.718",
        "fee_src": "3RD",
        "spec_src": "GEN",
        "note": "PROVISIONAL 3RD fee tag (DCE website unavailable).",
    },
    {
        "code": "DCE.lh",
        "name": "生猪",
        "multiplier": "16",
        "tick": "5.0",
        "fee_intraday_yuan": "49.536",
        "fee_overnight_yuan": "33.024",
        "fee_src": "3RD",
        "spec_src": "GEN",
        "note": "PROVISIONAL 3RD fee tag; ADV-02B-RT-02 intraday punitive close-today (49.536 > 33.024 CNY).",
    },
    {
        "code": "DCE.p",
        "name": "棕榈油",
        "multiplier": "10",
        "tick": "2.0",
        "fee_intraday_yuan": "5.0",
        "fee_overnight_yuan": "5.0",
        "fee_src": "3RD",
        "spec_src": "GEN",
        "note": "PROVISIONAL 3RD fee tag; retains historical INC-E01-S2-01 footnote (0 new exposure).",
    },
    {
        "code": "INE.sc",
        "name": "原油",
        "multiplier": "1000",
        "tick": "0.1",
        "fee_intraday_yuan": "20.0",
        "fee_overnight_yuan": "40.0",
        "fee_src": "OFF",
        "spec_src": "OFF",
        "note": "Official fee: close-today free (20.0 open + 0 close-today vs 20.0 + 20.0 overnight).",
    },
    {
        "code": "SHFE.ni",
        "name": "镍",
        "multiplier": "1",
        "tick": "10.0",
        "fee_intraday_yuan": "6.0",
        "fee_overnight_yuan": "6.0",
        "fee_src": "OFF",
        "spec_src": "OFF",
        "note": "Official fee (3.0 open + 3.0 close).",
    },
    {
        "code": "SHFE.ru",
        "name": "橡胶",
        "multiplier": "10",
        "tick": "5.0",
        "fee_intraday_yuan": "3.0",
        "fee_overnight_yuan": "6.0",
        "fee_src": "OFF",
        "spec_src": "OFF",
        "note": "Official fee: close-today free (3.0 open + 0 close-today vs 3.0 + 3.0 overnight).",
    },
    {
        "code": "SHFE.sn",
        "name": "锡",
        "multiplier": "1",
        "tick": "10.0",
        "fee_intraday_yuan": "6.0",
        "fee_overnight_yuan": "6.0",
        "fee_src": "OFF",
        "spec_src": "OFF",
        "note": "Official fee (3.0 open + 3.0 close).",
    },
    {
        "code": "SHFE.sp",
        "name": "纸浆",
        "multiplier": "10",
        "tick": "2.0",
        "fee_intraday_yuan": "0.938",
        "fee_overnight_yuan": "1.877",
        "fee_src": "OFF",
        "spec_src": "OFF",
        "note": "Official fee: close-today free (0.938 open + 0 close-today vs 0.938 + 0.939 overnight).",
    },
)


def _build_contract_from_raw(row: Dict[str, Any]) -> D10CostContract:
    code = str(row["code"]).strip()
    mult = Decimal(str(row["multiplier"]))
    tick = Decimal(str(row.get("core_v1_tick", row["tick"])))
    fi = Decimal(str(row["fee_intraday_yuan"]))
    fo = Decimal(str(row["fee_overnight_yuan"]))

    if fi == fo:
        f_open = fi / Decimal("2")
        f_ct = fi - f_open
        f_co = fo - f_open
    elif fi < fo:
        # Close-today exemption (INE.sc, SHFE.ru, SHFE.sp): open fee = fi, close-today = 0, close-overnight = fo - fi
        f_open = fi
        f_ct = Decimal("0")
        f_co = fo - fi
    else:
        # Punitive close-today surcharge (DCE.lh): open = fo / 2, close-overnight = fo - open, close-today = fi - open
        f_open = fo / Decimal("2")
        f_co = fo - f_open
        f_ct = fi - f_open

    assert f_open + f_ct == fi, "Intraday leg decomposition mismatch for %s" % code
    assert f_open + f_co == fo, "Overnight leg decomposition mismatch for %s" % code

    fee_src = str(row.get("fee_src", "OFF")).strip()
    return D10CostContract(
        code=code,
        name=str(row.get("name", code)),
        multiplier=mult,
        tick=tick,
        tick_yuan=mult * tick,
        fee_intraday_base_rt_yuan=fi,
        fee_overnight_base_rt_yuan=fo,
        fee_open_base_yuan=f_open,
        fee_close_today_base_yuan=f_ct,
        fee_close_overnight_base_yuan=f_co,
        fee_src=fee_src,
        spec_src=str(row.get("spec_src", "OFF")).strip(),
        provisional_3rd_fee=(fee_src == "3RD" or code in PROVISIONAL_3RD_FEE_SYMBOLS),
        note=str(row.get("note", "")),
    )


def get_canonical_d10_cost_contracts() -> Dict[str, D10CostContract]:
    return {row["code"]: _build_contract_from_raw(row) for row in _CANONICAL_D10_RAW}


def load_and_verify_cost_contracts(cost_table_json_path: Optional[Path] = None) -> Tuple[Dict[str, D10CostContract], Dict[str, Any]]:
    """Load D10 cost specs from `cost_table.json` if provided and verify exact parity with canonical table."""
    canon = get_canonical_d10_cost_contracts()
    if cost_table_json_path is None:
        return canon, {"source": "canonical_offline_table", "verified_against_cost_table_json": False, "mismatches": []}

    with cost_table_json_path.open("r", encoding="utf-8") as fh:
        raw_rows = json.load(fh)
    by_code = {str(r["code"]).strip(): r for r in raw_rows}
    mismatches: List[str] = []
    out: Dict[str, D10CostContract] = {}
    for code, c_spec in sorted(canon.items()):
        if code not in by_code:
            mismatches.append("MISSING:" + code)
            continue
        loaded = _build_contract_from_raw(by_code[code])
        for fld in (
            "multiplier",
            "tick",
            "fee_intraday_base_rt_yuan",
            "fee_overnight_base_rt_yuan",
            "fee_src",
            "provisional_3rd_fee",
        ):
            if getattr(loaded, fld) != getattr(c_spec, fld):
                mismatches.append("%s.%s:%r!=%r" % (code, fld, getattr(loaded, fld), getattr(c_spec, fld)))
        out[code] = loaded
    if mismatches:
        raise ValueError("cost_table.json parity mismatch: " + "; ".join(mismatches))
    return out, {
        "source": "cost_table.json",
        "verified_against_cost_table_json": True,
        "symbols_verified": len(out),
        "mismatches": mismatches,
        "fee_buffer_mult": str(FEE_BUFFER_MULT),
        "provisional_3rd_symbols": sorted(k for k, v in out.items() if v.provisional_3rd_fee),
    }


def quantize_price_to_tick(price_float: float, tick: Decimal) -> Decimal:
    """Convert raw bar float price to exact Decimal quantized to exchange tick grid."""
    d_raw = Decimal(str(round(float(price_float), 10)))
    ticks = (d_raw / tick).to_integral_value()
    return ticks * tick


def quantize_stop_dist_to_tick(raw_dist: float, tick: Decimal, min_ticks: int = 2) -> Decimal:
    """Quantize causal ATR stop distance to integer multiples of `tick`, floored at `min_ticks * tick`."""
    d_raw = Decimal(str(round(max(0.0, float(raw_dist)), 10)))
    n_ticks = int((d_raw / tick).to_integral_value())
    if n_ticks < min_ticks:
        n_ticks = min_ticks
    return Decimal(n_ticks) * tick


def assign_settlement_day_ids(open_ts_seq: List[int]) -> List[int]:
    """D-75 compliant causal settlement-day counter using bar session boundaries (handles weekends & holidays).

    A new China futures settlement day begins ONLY when a prior bar traded during day session
    (09:00 <= prev_open_min < 15:15 Shanghai) and the next bar opens at >= 15:15 of that same
    calendar day or any later day (or gap >= 12 days). Thus night session (21:00..02:30) and the
    following day session (09:00..15:00) share the EXACT SAME `settlement_day_id` -> `CLOSE_TODAY (平今)`.
    """
    n = len(open_ts_seq)
    if n == 0:
        return []
    ids = [0] * n
    cur_id = 0
    for i in range(1, n):
        prev_ts = int(open_ts_seq[i - 1])
        curr_ts = int(open_ts_seq[i])
        if curr_ts - prev_ts >= 12 * 86400:
            cur_id += 1
        else:
            prev_day_start = (prev_ts // 86400) * 86400
            prev_min = (prev_ts - prev_day_start) / 60.0
            prev_in_day = 9.0 * 60.0 <= prev_min < (15.0 * 60.0 + 15.0)
            if prev_in_day and curr_ts >= prev_day_start + (15 * 60 + 15) * 60:
                cur_id += 1
        ids[i] = cur_id
    return ids
