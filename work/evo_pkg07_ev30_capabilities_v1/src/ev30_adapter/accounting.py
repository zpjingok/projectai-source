"""Exact `decimal.Decimal` Cash, Equity & Unified Risk-Book Accounting (`D1.2 §7.1` & `EV30`).

Pure Python 3.9.6 standard library ONLY.
Enforces:
  1. Per-trade & cumulative cash/equity conservation `< 1e-9` CNY (`0` in exact `Decimal`).
  2. Wave & segment dual-cap risk budget in fixed `R_ref` units:
       `cap_1 = max(0, 1 - L - U - Q)`
       `cap_2 = max(0, 1 - cumulative_filled_deployed - Q)`
       `remaining = min(seg_cap_1, seg_cap_2, wave_cap_1, wave_cap_2)`
     - `L`: cumulative absolute losses of closed negative legs (incl. fees & slippage; profits NEVER offset `L`!).
     - `U`: currently open unprotected + active-in-force protected residual risk units.
     - `Q`: uncancelled in-flight order commitment (cancel releases ONLY unfilled `Q`).
     - `cumulative_filled_deployed`: cumulative committed risk units of all filled entries (profits,
       breakeven, partial trims, and rounding slack NEVER refund `cumulative_filled_deployed`!).
  3. Exact `min(cash_cny, equity_mtm)` equity basis (`ADV-RT-EV03-04`) for EV30 unified modes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_FLOOR
from typing import Any, Dict, List, Optional, Sequence, Tuple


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


@dataclass
class RiskBucketState:
    """Exact Decimal risk state for a single segment or causal online wave (cap = 1.0R default)."""

    key: str
    cap_units: Decimal = Decimal("1.0")
    loss_spent_L: Decimal = Decimal("0")
    open_residual_U: Decimal = Decimal("0")
    inflight_Q: Decimal = Decimal("0")
    cumulative_filled_deployed: Decimal = Decimal("0")
    rounding_slack_discarded: Decimal = Decimal("0")
    realized_net_r: Decimal = Decimal("0")
    n_filled_legs: int = 0

    def remaining_by_loss_open_inflight(self) -> Decimal:
        val = self.cap_units - self.loss_spent_L - self.open_residual_U - self.inflight_Q
        return val if val > Decimal("0") else Decimal("0")

    def remaining_by_cum_deployed_inflight(self) -> Decimal:
        val = self.cap_units - self.cumulative_filled_deployed - self.inflight_Q
        return val if val > Decimal("0") else Decimal("0")

    def remaining_units(self) -> Decimal:
        a = self.remaining_by_loss_open_inflight()
        b = self.remaining_by_cum_deployed_inflight()
        return a if a <= b else b

    def reserve_inflight(self, units_q: Decimal) -> None:
        if units_q < Decimal("0"):
            raise ValueError("Negative inflight reservation forbidden")
        self.inflight_Q += units_q

    def cancel_unfilled(self, unfilled_q: Decimal) -> None:
        """Cancel releases ONLY unfilled `Q` — NEVER touches `cumulative_filled_deployed` or `L`."""
        if unfilled_q < Decimal("0") or unfilled_q > self.inflight_Q:
            raise ValueError("Invalid cancel_unfilled %s > inflight_Q %s" % (unfilled_q, self.inflight_Q))
        self.inflight_Q -= unfilled_q

    def settle_fill_from_inflight(
        self,
        *,
        committed_filled_u: Decimal,
        actual_integer_risk_u: Decimal,
        initial_residual_u: Optional[Decimal] = None,
    ) -> Decimal:
        """Convert filled portion of `Q` into permanent `cumulative_filled_deployed` + open `U`.

        Returns `rounding_slack = max(0, committed_filled_u - actual_integer_risk_u)`, which is
        recorded for transparency and NEVER refunded to the same wave/segment!
        """
        if committed_filled_u < Decimal("0") or committed_filled_u > self.inflight_Q:
            raise ValueError(
                "committed_filled_u %s exceeds inflight_Q %s on %s" % (committed_filled_u, self.inflight_Q, self.key)
            )
        slack = committed_filled_u - actual_integer_risk_u
        if slack < Decimal("0"):
            slack = Decimal("0")
        self.inflight_Q -= committed_filled_u
        self.cumulative_filled_deployed += committed_filled_u
        self.rounding_slack_discarded += slack
        self.open_residual_U += committed_filled_u if initial_residual_u is None else initial_residual_u
        self.n_filled_legs += 1
        return slack

    def update_open_residual(self, delta_u: Decimal) -> None:
        nxt = self.open_residual_U + delta_u
        self.open_residual_U = nxt if nxt > Decimal("0") else Decimal("0")

    def record_closed_leg_pnl(self, *, leg_net_pnl_cny: Decimal, r_ref_cny: Decimal, released_open_u: Decimal) -> None:
        """Book closed leg PnL.

        - Negative net PnL adds `|net_pnl| / r_ref` to `L` (`loss_spent_L`).
        - Positive or breakeven PnL NEVER subtracts from `L` and NEVER refunds `cumulative_filled_deployed`!
        - Releases ONLY the closed leg's open residual `U`.
        """
        self.update_open_residual(-released_open_u)
        r_val = leg_net_pnl_cny / r_ref_cny
        self.realized_net_r += r_val
        if leg_net_pnl_cny < Decimal("0"):
            self.loss_spent_L += (-leg_net_pnl_cny) / r_ref_cny

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "cap_units": str(self.cap_units),
            "loss_spent_L": str(self.loss_spent_L),
            "open_residual_U": str(self.open_residual_U),
            "inflight_Q": str(self.inflight_Q),
            "cumulative_filled_deployed": str(self.cumulative_filled_deployed),
            "rounding_slack_discarded": str(self.rounding_slack_discarded),
            "remaining_by_loss_open_inflight": str(self.remaining_by_loss_open_inflight()),
            "remaining_by_cum_deployed_inflight": str(self.remaining_by_cum_deployed_inflight()),
            "remaining_units": str(self.remaining_units()),
            "realized_net_r": str(self.realized_net_r),
            "n_filled_legs": self.n_filled_legs,
        }


def compute_dual_cap_remaining(seg: RiskBucketState, wave: RiskBucketState) -> Decimal:
    """Exact D1.2 §7.1 dual cap across BOTH segment AND causal online wave."""
    rs = seg.remaining_units()
    rw = wave.remaining_units()
    return rs if rs <= rw else rw


def floor_integer_lots(
    *,
    allocated_units: Decimal,
    r_ref_cny: Decimal,
    stress_loss_per_lot_cny: Decimal,
    free_cash_cny: Decimal,
    margin_per_lot_cny: Decimal,
) -> Dict[str, Any]:
    """Floor integer lots strictly against risk budget AND conservative free cash/margin (`D1.2 §7.1`)."""
    if allocated_units <= Decimal("0") or r_ref_cny <= Decimal("0") or stress_loss_per_lot_cny <= Decimal("0"):
        return {
            "lots_risk": 0,
            "lots_margin": 0,
            "lots_final": 0,
            "risk_budget_cny": str(allocated_units * r_ref_cny),
            "actual_integer_risk_cny": "0",
            "actual_integer_risk_u": "0",
            "rounding_slack_u": str(max(Decimal("0"), allocated_units)),
            "reject_reason": "REJ_NONPOSITIVE_RISK_OR_BUDGET",
        }
    budget_cny = allocated_units * r_ref_cny
    lots_risk = int((budget_cny / stress_loss_per_lot_cny).to_integral_value(rounding=ROUND_FLOOR))
    if lots_risk < 1:
        return {
            "lots_risk": 0,
            "lots_margin": 0,
            "lots_final": 0,
            "risk_budget_cny": str(budget_cny),
            "actual_integer_risk_cny": "0",
            "actual_integer_risk_u": "0",
            "rounding_slack_u": str(allocated_units),
            "reject_reason": "REJ_SIZE_LT_1_LOT",
        }
    if margin_per_lot_cny <= Decimal("0"):
        lots_margin = lots_risk
    elif free_cash_cny < margin_per_lot_cny:
        return {
            "lots_risk": lots_risk,
            "lots_margin": 0,
            "lots_final": 0,
            "risk_budget_cny": str(budget_cny),
            "actual_integer_risk_cny": "0",
            "actual_integer_risk_u": "0",
            "rounding_slack_u": str(allocated_units),
            "reject_reason": "REJ_INSUFFICIENT_CASH_MARGIN",
        }
    else:
        lots_margin = int((free_cash_cny / margin_per_lot_cny).to_integral_value(rounding=ROUND_FLOOR))

    lots_final = min(lots_risk, lots_margin)
    if lots_final < 1:
        return {
            "lots_risk": lots_risk,
            "lots_margin": lots_margin,
            "lots_final": 0,
            "risk_budget_cny": str(budget_cny),
            "actual_integer_risk_cny": "0",
            "actual_integer_risk_u": "0",
            "rounding_slack_u": str(allocated_units),
            "reject_reason": "REJ_INSUFFICIENT_CASH_MARGIN",
        }

    actual_risk_cny = Decimal(lots_final) * stress_loss_per_lot_cny
    actual_risk_u = actual_risk_cny / r_ref_cny
    slack_u = allocated_units - actual_risk_u
    if slack_u < Decimal("0"):
        slack_u = Decimal("0")
    return {
        "lots_risk": lots_risk,
        "lots_margin": lots_margin,
        "lots_final": lots_final,
        "risk_budget_cny": str(budget_cny),
        "actual_integer_risk_cny": str(actual_risk_cny),
        "actual_integer_risk_u": str(actual_risk_u),
        "rounding_slack_u": str(slack_u),
        "margin_capped": lots_final < lots_risk,
        "reject_reason": None,
    }


def verify_ledger_conservation_exact(
    ledger_rows: Sequence[Dict[str, Any]],
    *,
    start_equity_cny: Decimal,
    end_equity_cny: Decimal,
    end_unrealized_pnl_cny: Decimal = Decimal("0"),
    open_positions: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Independently recompute every trade's exact Decimal gross/fee/slip/net PnL and cash progression,
    plus full cumulative equity conservation `< 1e-9` CNY (`0` in exact Decimal).
    """
    max_trade_pnl_residual = Decimal("0")
    max_trade_cash_residual = Decimal("0")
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

        if lots <= Decimal("0"):
            trade_violations.append("trade[%d]=%s nonpositive lots=%s" % (idx, row.get("trade_id", idx), str(lots)))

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

        running_cash = cash_after
        realized_net_sum += net_rec
        gross_pnl_sum += gross_rec
        open_fee_sum += open_fee
        close_fee_sum += close_fee
        slip_sum += slip_rec
        f64_net_list.append(float(net_rec))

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
            pos_unr = mtm_gross - entry_fee - entry_slip
            if abs(pos_unr - Decimal(str(pos["unrealized_net_pnl_cny"]))) >= CONSERVATION_TOL_CNY:
                trade_violations.append("open_pos=%s unrealized_mismatch" % pos.get("position_id", "?"))
            open_unrealized_recomputed += pos_unr

    lhs_delta_equity = end_equity_cny - start_equity_cny
    rhs_total_pnl = realized_net_sum + open_unrealized_recomputed
    cum_residual_decimal = abs(lhs_delta_equity - rhs_total_pnl)

    end_cash_expected = running_cash - open_cash_deduction
    end_equity_from_cash_plus_mtm = end_cash_expected + open_unrealized_recomputed + open_cash_deduction
    equity_cash_mtm_residual = abs(end_equity_cny - end_equity_from_cash_plus_mtm)

    f64_realized = kahan_sum_float(f64_net_list)
    f64_residual = abs(
        (float(end_equity_cny) - float(start_equity_cny)) - (f64_realized + float(open_unrealized_recomputed))
    )

    passed = (
        len(trade_violations) == 0
        and max_trade_pnl_residual < CONSERVATION_TOL_CNY
        and max_trade_cash_residual < CONSERVATION_TOL_CNY
        and cum_residual_decimal < CONSERVATION_TOL_CNY
        and equity_cash_mtm_residual < CONSERVATION_TOL_CNY
        and f64_residual < 1e-6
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
        "cumulative_conservation_residual_decimal_cny": str(cum_residual_decimal),
        "equity_cash_mtm_residual_decimal_cny": str(equity_cash_mtm_residual),
        "cumulative_conservation_residual_float64_kahan_cny": round(f64_residual, 12),
        "tolerance_cny": "1e-9",
        "decimal_exact_zero": (
            cum_residual_decimal == Decimal("0")
            and max_trade_pnl_residual == Decimal("0")
            and max_trade_cash_residual == Decimal("0")
        ),
        "trade_violations_count": len(trade_violations),
        "trade_violations_sample": trade_violations[:5],
        "passed": passed,
    }
