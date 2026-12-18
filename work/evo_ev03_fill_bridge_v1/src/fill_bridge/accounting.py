"""Exact `decimal.Decimal` cash & equity conservation ledger + float64 Kahan verification
+ synthetic non-zero unrealized PnL open-position conservation fixture.

Pure Python 3.9.6 standard library ONLY.
Enforces per-trade and cumulative conservation residual `< 1e-9` CNY (`0` in exact Decimal).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence


CONSERVATION_TOL_CNY = Decimal("1e-9")


def kahan_sum_float(values: Sequence[float]) -> float:
    total = 0.0
    comp = 0.0
    for x in values:
        y = float(x) - comp
        t = total + y
        comp = (t - total) - y
        total = t
    return total


def verify_ledger_conservation_exact(
    ledger_rows: Sequence[Dict[str, Any]],
    *,
    start_equity_cny: Decimal,
    end_equity_cny: Decimal,
    end_unrealized_pnl_cny: Decimal = Decimal("0"),
    open_positions: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Independently recompute every trade's exact Decimal gross/fee/slip/net PnL and cash progression,
    plus the full cumulative equity conservation identity:
        `end_equity - start_equity == sum(realized_net_pnl) + end_unrealized_pnl`
    in BOTH exact `Decimal` and float64 Kahan arithmetic.
    """
    max_trade_pnl_residual = Decimal("0")
    max_trade_cash_residual = Decimal("0")
    max_fee_buffer_residual = Decimal("0")
    realized_net_sum = Decimal("0")
    gross_pnl_sum = Decimal("0")
    open_fee_sum = Decimal("0")
    close_fee_sum = Decimal("0")
    slip_sum = Decimal("0")
    f64_net_list: List[float] = []

    running_cash = start_equity_cny
    trade_violations: List[str] = []

    for idx, row in enumerate(ledger_rows):
        side = Decimal(int(row["side"]))
        lots = Decimal(int(row["lots"]))
        mult = Decimal(str(row["mult"]))
        entry_px = Decimal(str(row["entry_px_raw"]))
        exit_px = Decimal(str(row["exit_px_raw"]))
        slip_px = Decimal(str(row["slip_px_total"]))

        gross_exp = side * (exit_px - entry_px) * mult * lots
        slip_exp = slip_px * mult * lots
        open_fee = Decimal(str(row["open_fee_cny"]))
        close_fee = Decimal(str(row["close_fee_cny"]))
        net_exp = gross_exp - open_fee - close_fee - slip_exp

        gross_rec = Decimal(str(row["gross_pnl_cny"]))
        slip_rec = Decimal(str(row["slip_cny"]))
        net_rec = Decimal(str(row["net_pnl_cny"]))
        cash_before = Decimal(str(row["cash_before_cny"]))
        cash_after = Decimal(str(row["cash_after_cny"]))

        pnl_res = max(abs(gross_exp - gross_rec), abs(slip_exp - slip_rec), abs(net_exp - net_rec))
        cash_res = max(abs(cash_before - running_cash), abs((cash_after - cash_before) - net_rec))
        if pnl_res > max_trade_pnl_residual:
            max_trade_pnl_residual = pnl_res
        if cash_res > max_trade_cash_residual:
            max_trade_cash_residual = cash_res
        if pnl_res >= CONSERVATION_TOL_CNY or cash_res >= CONSERVATION_TOL_CNY:
            trade_violations.append(
                "trade[%d]=%s pnl_res=%s cash_res=%s" % (idx, row.get("trade_id", idx), str(pnl_res), str(cash_res))
            )

        if "base_rt_fee_cny" in row and "fee_buffer_mult" in row:
            buf_exp = Decimal(str(row["base_rt_fee_cny"])) * Decimal(str(row["fee_buffer_mult"]))
            buf_res = abs((open_fee + close_fee) - buf_exp)
            if buf_res > max_fee_buffer_residual:
                max_fee_buffer_residual = buf_res

        running_cash = cash_after
        realized_net_sum += net_rec
        gross_pnl_sum += gross_rec
        open_fee_sum += open_fee
        close_fee_sum += close_fee
        slip_sum += slip_rec
        f64_net_list.append(float(net_rec))

    # Recompute open positions unrealized PnL if supplied
    open_unrealized_recomputed = end_unrealized_pnl_cny
    open_cash_deduction = Decimal("0")
    if open_positions is not None:
        open_unrealized_recomputed = Decimal("0")
        for pos in open_positions:
            side = Decimal(int(pos["side"]))
            lots = Decimal(int(pos["lots"]))
            mult = Decimal(str(pos["mult"]))
            entry_px = Decimal(str(pos["entry_px_raw"]))
            mark_px = Decimal(str(pos["mark_px_raw"]))
            entry_fee = Decimal(str(pos["entry_fee_cny"]))
            entry_slip = Decimal(str(pos["entry_slip_cny"]))
            open_cash_deduction += entry_fee + entry_slip
            mtm_gross = side * (mark_px - entry_px) * mult * lots
            # Mark-to-market net unrealized PnL = MTM gross - already-incurred open fee & entry slippage
            # (equivalently: cash_after_open_fees + mtm_gross == start_equity + realized + unrealized_net!)
            pos_unr = mtm_gross - entry_fee - entry_slip
            if abs(pos_unr - Decimal(str(pos["unrealized_net_pnl_cny"]))) >= CONSERVATION_TOL_CNY:
                trade_violations.append("open_pos=%s unrealized_mismatch" % pos.get("position_id", "?"))
            open_unrealized_recomputed += pos_unr

    lhs_delta_equity = end_equity_cny - start_equity_cny
    rhs_total_pnl = realized_net_sum + open_unrealized_recomputed
    cum_residual_decimal = abs(lhs_delta_equity - rhs_total_pnl)

    # Also verify exact cash balance: end_cash == start_equity + realized_net_sum - open_cash_deduction
    end_cash_expected = running_cash - open_cash_deduction
    end_equity_from_cash_plus_mtm = end_cash_expected + open_unrealized_recomputed + open_cash_deduction
    equity_cash_mtm_residual = abs(end_equity_cny - end_equity_from_cash_plus_mtm)

    # Float64 Kahan sum cross-check
    f64_realized = kahan_sum_float(f64_net_list)
    f64_residual = abs((float(end_equity_cny) - float(start_equity_cny)) - (f64_realized + float(open_unrealized_recomputed)))

    passed = (
        len(trade_violations) == 0
        and max_trade_pnl_residual < CONSERVATION_TOL_CNY
        and max_trade_cash_residual < CONSERVATION_TOL_CNY
        and max_fee_buffer_residual < CONSERVATION_TOL_CNY
        and cum_residual_decimal < CONSERVATION_TOL_CNY
        and equity_cash_mtm_residual < CONSERVATION_TOL_CNY
        and f64_residual < 1e-6  # float64 ULP around 1e6 CNY is ~1.16e-10, 1e-6 is generous float64 check while Decimal is 0
    )

    return {
        "n_closed_trades": len(ledger_rows),
        "n_open_positions": len(open_positions) if open_positions is not None else 0,
        "start_equity_cny": str(start_equity_cny),
        "end_cash_cny": str(end_cash_expected),
        "end_unrealized_pnl_cny": str(open_unrealized_recomputed),
        "end_equity_cny": str(end_equity_cny),
        "sum_gross_pnl_cny": str(gross_pnl_sum),
        "sum_open_fee_cny": str(open_fee_sum),
        "sum_close_fee_cny": str(close_fee_sum),
        "sum_slip_cny": str(slip_sum),
        "sum_realized_net_pnl_cny": str(realized_net_sum),
        "delta_equity_cny": str(lhs_delta_equity),
        "max_trade_pnl_residual_decimal_cny": str(max_trade_pnl_residual),
        "max_trade_cash_residual_decimal_cny": str(max_trade_cash_residual),
        "max_fee_buffer_residual_decimal_cny": str(max_fee_buffer_residual),
        "cumulative_conservation_residual_decimal_cny": str(cum_residual_decimal),
        "equity_cash_mtm_residual_decimal_cny": str(equity_cash_mtm_residual),
        "cumulative_conservation_residual_float64_kahan_cny": round(f64_residual, 12),
        "tolerance_cny": "1e-9",
        "decimal_exact_zero": cum_residual_decimal == Decimal("0") and max_trade_pnl_residual == Decimal("0") and max_trade_cash_residual == Decimal("0"),
        "trade_violations_count": len(trade_violations),
        "trade_violations_sample": trade_violations[:5],
        "passed": passed,
    }


def run_synthetic_open_position_fixture() -> Dict[str, Any]:
    """Deterministic multi-trade fixture ending with 2 active open positions (`end_unrealized_pnl != 0`)
    to prove full equity identity: `end_equity - start_equity == sum(realized_net_pnl) + end_unrealized_pnl`.
    """
    start_eq = Decimal("1000000.00")
    # Closed trade 1: CZCE.OI Long, 5 lots, +20 pts, mult=10 -> gross +1000.00, 1.2x fee (2.4+2.4)*5=24.00, 1t slip 50.00 -> net +926.00
    t1_gross = Decimal("1") * (Decimal("8020.0") - Decimal("8000.0")) * Decimal("10") * Decimal("5")
    t1_ofee = Decimal("2.4") * Decimal("5")
    t1_cfee = Decimal("2.4") * Decimal("5")
    t1_slip = Decimal("1.0") * Decimal("10") * Decimal("5")
    t1_net = t1_gross - t1_ofee - t1_cfee - t1_slip
    c1_after = start_eq + t1_net

    # Closed trade 2: INE.sc Short, 2 lots, -1.5 pts, mult=1000 -> gross -3000.00, intraday close-today free: open 24.0*2=48.0, close 0, 1t slip 0.1*1000*2=200.0 -> net -3248.00
    t2_gross = Decimal("-1") * (Decimal("501.5") - Decimal("500.0")) * Decimal("1000") * Decimal("2")
    t2_ofee = Decimal("24.0") * Decimal("2")
    t2_cfee = Decimal("0")
    t2_slip = Decimal("0.1") * Decimal("1000") * Decimal("2")
    t2_net = t2_gross - t2_ofee - t2_cfee - t2_slip
    c2_after = c1_after + t2_net

    closed_rows = [
        {
            "trade_id": "SYN_OPEN_FIX_T1",
            "symbol": "CZCE.OI",
            "side": 1,
            "lots": 5,
            "mult": "10",
            "entry_px_raw": "8000.0",
            "exit_px_raw": "8020.0",
            "slip_px_total": "1.0",
            "gross_pnl_cny": str(t1_gross),
            "open_fee_cny": str(t1_ofee),
            "close_fee_cny": str(t1_cfee),
            "base_rt_fee_cny": "20.0",
            "fee_buffer_mult": "1.2",
            "slip_cny": str(t1_slip),
            "net_pnl_cny": str(t1_net),
            "cash_before_cny": str(start_eq),
            "cash_after_cny": str(c1_after),
        },
        {
            "trade_id": "SYN_OPEN_FIX_T2",
            "symbol": "INE.sc",
            "side": -1,
            "lots": 2,
            "mult": "1000",
            "entry_px_raw": "500.0",
            "exit_px_raw": "501.5",
            "slip_px_total": "0.1",
            "gross_pnl_cny": str(t2_gross),
            "open_fee_cny": str(t2_ofee),
            "close_fee_cny": str(t2_cfee),
            "base_rt_fee_cny": "40.0",
            "fee_buffer_mult": "1.2",
            "slip_cny": str(t2_slip),
            "net_pnl_cny": str(t2_net),
            "cash_before_cny": str(c1_after),
            "cash_after_cny": str(c2_after),
        },
    ]

    # Open position 1: DCE.p Long 4 lots, entry 7000, mark 7356 -> mtm_gross = +14240.0, entry_fee = 3.0*4=12.0, entry_slip = 1.0*10*4=40.0 -> unr = +14188.0
    p1_mtm = Decimal("1") * (Decimal("7356.0") - Decimal("7000.0")) * Decimal("10") * Decimal("4")
    p1_fee = Decimal("3.0") * Decimal("4")
    p1_slip = Decimal("1.0") * Decimal("10") * Decimal("4")
    p1_unr = p1_mtm - p1_fee - p1_slip

    # Open position 2: SHFE.ni Short 2 lots, entry 130000, mark 131800 -> mtm_gross = -3600.0, entry_fee = 3.6*2=7.2, entry_slip = 5.0*1*2=10.0 -> unr = -3617.2
    p2_mtm = Decimal("-1") * (Decimal("131800.0") - Decimal("130000.0")) * Decimal("1") * Decimal("2")
    p2_fee = Decimal("3.6") * Decimal("2")
    p2_slip = Decimal("5.0") * Decimal("1") * Decimal("2")
    p2_unr = p2_mtm - p2_fee - p2_slip

    open_positions = [
        {
            "position_id": "SYN_OPEN_POS_1",
            "symbol": "DCE.p",
            "side": 1,
            "lots": 4,
            "mult": "10",
            "entry_px_raw": "7000.0",
            "mark_px_raw": "7356.0",
            "entry_fee_cny": str(p1_fee),
            "entry_slip_cny": str(p1_slip),
            "unrealized_net_pnl_cny": str(p1_unr),
        },
        {
            "position_id": "SYN_OPEN_POS_2",
            "symbol": "SHFE.ni",
            "side": -1,
            "lots": 2,
            "mult": "1",
            "entry_px_raw": "130000.0",
            "mark_px_raw": "131800.0",
            "entry_fee_cny": str(p2_fee),
            "entry_slip_cny": str(p2_slip),
            "unrealized_net_pnl_cny": str(p2_unr),
        },
    ]

    total_unr = p1_unr + p2_unr
    end_eq = c2_after + total_unr
    audit = verify_ledger_conservation_exact(
        closed_rows,
        start_equity_cny=start_eq,
        end_equity_cny=end_eq,
        end_unrealized_pnl_cny=total_unr,
        open_positions=open_positions,
    )
    audit["non_zero_end_unrealized_pnl_verified"] = (total_unr != Decimal("0"))
    audit["closed_trades_fixture"] = closed_rows
    audit["open_positions_fixture"] = open_positions
    audit["passed"] = bool(audit["passed"] and audit["non_zero_end_unrealized_pnl_verified"])
    return audit
