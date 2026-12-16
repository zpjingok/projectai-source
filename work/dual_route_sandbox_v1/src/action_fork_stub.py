"""Component 7: Action fork deep-copy isolation, fixed positive R_ref=5,000 RMB denominator,
strict P1-06 risk budget accounting (no profit-based re-entry scaling), fill_bridge_g0_sha gate,
and world-vs-action layer contamination rejection.

Pure Python standard library implementation for LC5-RC2 E00 (WO-00 Rev.2).
Strictly an engineering stub; NOT expanded into a full backtest platform.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from contracts import (
    ContractViolationError,
    SchemaViolationError,
    WorldLayerContaminationError,
    canonical_hash,
    is_finite_number,
    validate_world_payload,
)

DEFAULT_R_REF_RMB: float = 5000.0


class MissingFillBridgeError(ContractViolationError):
    pass


class RiskDenominatorError(ContractViolationError):
    pass


class RiskBudgetViolationError(ContractViolationError):
    pass


@dataclass
class ActionSnapshot:
    """Frozen decision-point account snapshot for paired counterfactual action forking."""

    snapshot_id: str
    decision_id: str
    symbol: str
    contract: str
    fill_bridge_g0_sha: str
    cash_rmb: float
    equity_rmb: float
    r_ref_rmb: float = DEFAULT_R_REF_RMB
    segment_risk_budget_rmb: float = DEFAULT_R_REF_RMB
    cum_realized_loss_abs_rmb: float = 0.0
    cum_realized_profit_rmb: float = 0.0
    open_unprotected_risk_rmb: float = 0.0
    fee_version: str = "SYNTH_FEE_V1"
    rng_state: Dict[str, Any] = field(default_factory=lambda: {"seed": 20261216, "step": 0})
    open_positions: List[Dict[str, Any]] = field(default_factory=list)
    pending_orders: List[Dict[str, Any]] = field(default_factory=list)
    arm_name: str = "ROOT"
    event_log: List[Dict[str, Any]] = field(default_factory=list)

    def validate(self) -> None:
        if not self.fill_bridge_g0_sha or len(self.fill_bridge_g0_sha.strip()) < 16:
            raise MissingFillBridgeError(
                "MISSING_FILL_BRIDGE_G0_SHA",
                "Action fork requires a verified non-empty fill_bridge_g0_sha per P1-06.",
                {"snapshot_id": self.snapshot_id},
            )
        if not is_finite_number(self.r_ref_rmb) or self.r_ref_rmb <= 0.0:
            raise RiskDenominatorError(
                "INVALID_R_REF",
                f"R_ref must be strictly positive and finite, got {self.r_ref_rmb}.",
            )
        if not is_finite_number(self.segment_risk_budget_rmb) or self.segment_risk_budget_rmb < 0.0:
            raise RiskBudgetViolationError(
                "INVALID_SEGMENT_RISK_BUDGET",
                f"segment_risk_budget_rmb must be >= 0, got {self.segment_risk_budget_rmb}.",
            )
        if not is_finite_number(self.cum_realized_loss_abs_rmb) or self.cum_realized_loss_abs_rmb < 0.0:
            raise RiskBudgetViolationError(
                "NEGATIVE_CUM_LOSS",
                f"cum_realized_loss_abs_rmb must be >= 0, got {self.cum_realized_loss_abs_rmb}.",
            )
        if not is_finite_number(self.open_unprotected_risk_rmb) or self.open_unprotected_risk_rmb < 0.0:
            raise RiskBudgetViolationError(
                "NEGATIVE_OPEN_RISK",
                f"open_unprotected_risk_rmb must be >= 0, got {self.open_unprotected_risk_rmb}.",
            )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "decision_id": self.decision_id,
            "symbol": self.symbol,
            "contract": self.contract,
            "fill_bridge_g0_sha": self.fill_bridge_g0_sha,
            "cash_rmb": self.cash_rmb,
            "equity_rmb": self.equity_rmb,
            "r_ref_rmb": self.r_ref_rmb,
            "segment_risk_budget_rmb": self.segment_risk_budget_rmb,
            "cum_realized_loss_abs_rmb": self.cum_realized_loss_abs_rmb,
            "cum_realized_profit_rmb": self.cum_realized_profit_rmb,
            "open_unprotected_risk_rmb": self.open_unprotected_risk_rmb,
            "fee_version": self.fee_version,
            "rng_state": self.rng_state,
            "open_positions": self.open_positions,
            "pending_orders": self.pending_orders,
            "arm_name": self.arm_name,
            "event_log": self.event_log,
        }

    def fingerprint(self) -> str:
        return canonical_hash(self.to_dict())


def compute_max_new_risk_rmb(snap: ActionSnapshot) -> float:
    """Exact P1-06 remaining risk cap:
    max(0, min(R_ref, segment_risk_budget - cum_realized_loss_abs - open_unprotected_risk)).

    Prior-leg profit NEVER replenishes or expands the risk budget.
    """
    snap.validate()
    raw_rem = (
        float(snap.segment_risk_budget_rmb)
        - float(snap.cum_realized_loss_abs_rmb)
        - float(snap.open_unprotected_risk_rmb)
    )
    return max(0.0, min(float(snap.r_ref_rmb), raw_rem))


def fork_snapshot(
    root_snapshot: ActionSnapshot,
    arm_names: Sequence[str],
    simulate_broken_shallow_copy: bool = False,
) -> Tuple[Dict[str, ActionSnapshot], str]:
    """Deep-copy a root snapshot into isolated counterfactual arms.

    Returns (arms_dict, root_pre_fork_fingerprint).
    simulate_broken_shallow_copy=True is strictly for Fixture 12 negative isolation testing.
    """
    root_snapshot.validate()
    if len(set(arm_names)) != len(arm_names) or not arm_names:
        raise SchemaViolationError("INVALID_FORK_ARMS", "arm_names must be non-empty and unique.")
    root_fp = root_snapshot.fingerprint()
    arms: Dict[str, ActionSnapshot] = {}
    for name in arm_names:
        if simulate_broken_shallow_copy:
            cloned = copy.copy(root_snapshot)
            cloned.arm_name = name
        else:
            cloned = copy.deepcopy(root_snapshot)
            cloned.arm_name = name
        arms[name] = cloned
    return arms, root_fp


def assert_fork_isolation(
    root_snapshot: ActionSnapshot,
    root_pre_fork_fp: str,
    untouched_arm: ActionSnapshot,
    untouched_pre_fp: str,
) -> None:
    """Assert mutating a sibling arm did not contaminate either the root snapshot or untouched arms."""
    if root_snapshot.fingerprint() != root_pre_fork_fp:
        raise ContractViolationError(
            "FORK_CONTAMINATED_ROOT",
            "Mutating a forked arm contaminated the root ActionSnapshot.",
        )
    if untouched_arm.fingerprint() != untouched_pre_fp:
        raise ContractViolationError(
            "FORK_CONTAMINATED_SIBLING",
            f"Mutating one arm contaminated sibling arm '{untouched_arm.arm_name}'.",
        )


def request_new_entry_order(
    arm_snap: ActionSnapshot,
    requested_risk_rmb: float,
    order_id: str,
    side: int,
    lots: int = 1,
    strict_raise: bool = False,
) -> Dict[str, Any]:
    """Check and admit or refuse a new entry order under strict P1-06 risk budget rules."""
    arm_snap.validate()
    if not is_finite_number(requested_risk_rmb) or requested_risk_rmb <= 0.0:
        raise SchemaViolationError("INVALID_REQUESTED_RISK", f"requested_risk_rmb={requested_risk_rmb}")
    if side not in (-1, 1) or lots <= 0:
        raise SchemaViolationError("INVALID_ORDER_PARAMS", f"side={side}, lots={lots}")

    cap = compute_max_new_risk_rmb(arm_snap)
    if cap <= 0.0:
        reason = "ZERO_RISK_REMAINING_REFUSED"
        rec = {
            "order_id": order_id,
            "admitted": False,
            "reason": reason,
            "requested_risk_rmb": requested_risk_rmb,
            "max_new_risk_rmb": cap,
            "cum_realized_loss_abs_rmb": arm_snap.cum_realized_loss_abs_rmb,
            "cum_realized_profit_rmb": arm_snap.cum_realized_profit_rmb,
        }
        arm_snap.event_log.append(rec)
        if strict_raise:
            raise RiskBudgetViolationError(reason, f"Order {order_id} refused: remaining risk cap is 0.")
        return rec

    if float(requested_risk_rmb) > cap + 1e-12:
        reason = (
            "RISK_BUDGET_EXCEEDED_NO_PROFIT_SCALING"
            if arm_snap.cum_realized_profit_rmb > 0.0
            else "RISK_BUDGET_EXCEEDED"
        )
        rec = {
            "order_id": order_id,
            "admitted": False,
            "reason": reason,
            "requested_risk_rmb": requested_risk_rmb,
            "max_new_risk_rmb": cap,
            "cum_realized_loss_abs_rmb": arm_snap.cum_realized_loss_abs_rmb,
            "cum_realized_profit_rmb": arm_snap.cum_realized_profit_rmb,
        }
        arm_snap.event_log.append(rec)
        if strict_raise:
            raise RiskBudgetViolationError(
                reason,
                f"Order {order_id} requested risk {requested_risk_rmb} > remaining cap {cap} (prior profit={arm_snap.cum_realized_profit_rmb} does not expand risk).",
            )
        return rec

    arm_snap.open_unprotected_risk_rmb += float(requested_risk_rmb)
    arm_snap.open_positions.append(
        {"order_id": order_id, "side": side, "lots": lots, "unprotected_risk_rmb": float(requested_risk_rmb)}
    )
    rec = {
        "order_id": order_id,
        "admitted": True,
        "reason": "ADMITTED",
        "requested_risk_rmb": requested_risk_rmb,
        "max_new_risk_rmb_before": cap,
        "max_new_risk_rmb_after": compute_max_new_risk_rmb(arm_snap),
    }
    arm_snap.event_log.append(rec)
    return rec


def settle_leg_exit(
    arm_snap: ActionSnapshot,
    order_id: str,
    realized_net_pnl_rmb: float,
) -> Dict[str, Any]:
    """Settle an open leg. Realized losses permanently consume segment risk budget; profits NEVER replenish it."""
    arm_snap.validate()
    matched_idx = next(
        (i for i, p in enumerate(arm_snap.open_positions) if p.get("order_id") == order_id),
        None,
    )
    if matched_idx is None:
        raise SchemaViolationError("UNKNOWN_POSITION_ORDER_ID", f"Position '{order_id}' not open in arm {arm_snap.arm_name}.")
    pos = arm_snap.open_positions.pop(matched_idx)
    arm_snap.open_unprotected_risk_rmb = max(
        0.0, arm_snap.open_unprotected_risk_rmb - float(pos["unprotected_risk_rmb"])
    )
    arm_snap.cash_rmb += float(realized_net_pnl_rmb)
    arm_snap.equity_rmb += float(realized_net_pnl_rmb)
    if realized_net_pnl_rmb < 0.0:
        arm_snap.cum_realized_loss_abs_rmb += abs(float(realized_net_pnl_rmb))
    elif realized_net_pnl_rmb > 0.0:
        # Profit increases cash/equity ONLY; NEVER reduces cum_realized_loss_abs_rmb or raises segment_risk_budget_rmb!
        arm_snap.cum_realized_profit_rmb += float(realized_net_pnl_rmb)

    rec = {
        "order_id": order_id,
        "event": "SETTLE_EXIT",
        "realized_net_pnl_rmb": float(realized_net_pnl_rmb),
        "equity_rmb": arm_snap.equity_rmb,
        "cum_realized_loss_abs_rmb": arm_snap.cum_realized_loss_abs_rmb,
        "cum_realized_profit_rmb": arm_snap.cum_realized_profit_rmb,
        "remaining_risk_cap_rmb": compute_max_new_risk_rmb(arm_snap),
    }
    arm_snap.event_log.append(rec)
    return rec


def compute_paired_delta_r(
    candidate_arm: ActionSnapshot,
    control_arm: ActionSnapshot,
    expected_group_r_ref_rmb: float = DEFAULT_R_REF_RMB,
) -> Dict[str, Any]:
    """Compute paired Delta_R = (E_candidate(T) - E_control(T)) / R_ref(t0) under a single frozen R_ref."""
    candidate_arm.validate()
    control_arm.validate()
    if (
        abs(candidate_arm.r_ref_rmb - expected_group_r_ref_rmb) > 1e-12
        or abs(control_arm.r_ref_rmb - expected_group_r_ref_rmb) > 1e-12
    ):
        raise RiskDenominatorError(
            "R_REF_DENOMINATOR_DRIFT",
            f"All arms in fork group must share fixed R_ref={expected_group_r_ref_rmb}; got cand={candidate_arm.r_ref_rmb}, ctrl={control_arm.r_ref_rmb}.",
        )
    if candidate_arm.snapshot_id != control_arm.snapshot_id:
        raise SchemaViolationError(
            "MISMATCHED_SNAPSHOT_PAIR",
            f"Paired arms must share snapshot_id: {candidate_arm.snapshot_id} != {control_arm.snapshot_id}.",
        )
    diff_rmb = float(candidate_arm.equity_rmb) - float(control_arm.equity_rmb)
    delta_r = diff_rmb / float(expected_group_r_ref_rmb)
    return {
        "snapshot_id": candidate_arm.snapshot_id,
        "candidate_arm": candidate_arm.arm_name,
        "control_arm": control_arm.arm_name,
        "r_ref_rmb": float(expected_group_r_ref_rmb),
        "candidate_equity_rmb": float(candidate_arm.equity_rmb),
        "control_equity_rmb": float(control_arm.equity_rmb),
        "equity_diff_rmb": diff_rmb,
        "delta_r": delta_r,
    }


def score_world_layer_guarded(world_inputs: Any) -> float:
    """Stub world-layer scorer that physically refuses ActionSnapshot or any account/position field."""
    if isinstance(world_inputs, ActionSnapshot):
        raise WorldLayerContaminationError(
            "ACTION_SNAPSHOT_PASSED_TO_WORLD_SCORER",
            "ActionSnapshot is physically forbidden in world-layer scoring.",
        )
    if not isinstance(world_inputs, dict):
        raise SchemaViolationError("INVALID_WORLD_INPUT_TYPE", "World scorer expects a feature dictionary.")
    validate_world_payload(world_inputs)
    # Deterministic pure-world linear readout for isolation demonstration
    return sum(float(v) for v in world_inputs.values() if isinstance(v, (int, float)) and not isinstance(v, bool))
