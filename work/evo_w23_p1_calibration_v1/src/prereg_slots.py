"""W-family multiple-testing slot manifest (W_SLOT_01..W_SLOT_15) and exact G1 SE_max planning curve.

Pure Python 3.9+ stdlib. Retains frozen W23-P0 m_preregistered = 15 with frozen pools at p = 1.0.
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

from .binding import (
    G1_ALPHA,
    G1_DELTA,
    G1_POWER,
    M_PREREGISTERED,
    M_SENSITIVITY_SCENARIOS,
    M_W_FAMILY_LOWER_BOUND,
)
from .exact_math import std_normal_ppf


def build_w_family_slot_manifest() -> List[Dict[str, Any]]:
    """Enumerate all 15 frozen W-family multiple-testing slots (W_SLOT_01..W_SLOT_15)."""
    return [
        {
            "slot_id": "W_SLOT_01",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W21",
            "claim_name": "W21-first_pinch_outer_rail",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "M1_outer_rail vs M0_inner_rail_V1",
            "status": "HOLD_CAPACITY_FROZEN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_02",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W22-T",
            "claim_name": "W22-T-ma20_3bar_first_turn_pos",
            "gate": "G1_G2",
            "target": "MA20_3BAR_TURN",
            "comparator": "W22-T_model vs V1_baseline",
            "status": "RESERVED_UNRUN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_03",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W22-S",
            "claim_name": "W22-S-linear_shape_survival",
            "gate": "G2",
            "target": "SHAPE_SURVIVAL_LINEAR",
            "comparator": "W22-S_linear vs baseline",
            "status": "RESERVED_UNRUN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_04",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W22-S",
            "claim_name": "W22-S-arc_shape_survival",
            "gate": "G2",
            "target": "SHAPE_SURVIVAL_ARC",
            "comparator": "W22-S_arc vs baseline",
            "status": "RESERVED_UNRUN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_05",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W23",
            "claim_name": "W23-s_bend",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "M1 vs M0 & M1_unordered",
            "status": "HOLD_CAPACITY_FROZEN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_06",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W23",
            "claim_name": "W23-arc_observe",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "M1 vs M0 & M1_unordered (delta=0.010)",
            "status": "ACTIVE_P1_SYNTHETIC_CALIBRATION",
            "promotable": True,
            "active_in_w23_p1": True,
            "placeholder_p_rule": "real_Y_evaluated_only_after_separate_P2_signoff",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_07",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W23",
            "claim_name": "W23-sprint_observe",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "M1 vs M0 & M1_unordered (delta=0.010)",
            "status": "ACTIVE_P1_SYNTHETIC_CALIBRATION",
            "promotable": True,
            "active_in_w23_p1": True,
            "placeholder_p_rule": "real_Y_evaluated_only_after_separate_P2_signoff",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_08",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W23",
            "claim_name": "W23-rail_switch",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "M1 vs M0 & M1_unordered",
            "status": "HOLD_CAPACITY_FROZEN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_09",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W25",
            "claim_name": "W25-step1_macro_4x_background",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "single_tf+4x_macro vs single_tf",
            "status": "RESERVED_UNRUN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_10",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W25",
            "claim_name": "W25-step2_same_tf_slow_ma",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "+same_tf_MA300_600 vs step1",
            "status": "RESERVED_UNRUN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_11",
            "origin_group": "D1_2_INCREMENTAL",
            "parent_ticket": "W23_D12_10_4",
            "claim_name": "D1.2-sec10.4-W23_local_small_ma_L1",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "L1 vs L0 & L1_unordered (intersection-union)",
            "status": "HOLD_CAPACITY_FROZEN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_12",
            "origin_group": "D1_2_INCREMENTAL",
            "parent_ticket": "W25_D12_10_5",
            "claim_name": "D1.2-sec10.5-W25_same_tf_slow_M1",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "M1 vs L, M0 & equal_span_price_path",
            "status": "RESERVED_UNRUN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_13",
            "origin_group": "D1_2_INCREMENTAL",
            "parent_ticket": "W25_D12_10_5",
            "claim_name": "D1.2-sec10.5-W25_parent_4x_P1",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "P1 vs L, P0 & equal_span_price_path",
            "status": "RESERVED_UNRUN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_14",
            "origin_group": "D1_2_INCREMENTAL",
            "parent_ticket": "W25_D12_10_5",
            "claim_name": "D1.2-sec10.5-W25_cross_scale_conflict_I",
            "gate": "G2",
            "target": "H32_FOUR_STATE_ADVERSE_CALIBRATION",
            "comparator": "P1_additive+I vs P1_additive",
            "status": "RESERVED_UNRUN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
        {
            "slot_id": "W_SLOT_15",
            "origin_group": "D1_2_INCREMENTAL",
            "parent_ticket": "EV18_W25_P2",
            "claim_name": "D1.2-EV18-parent_child_leadlag",
            "gate": "G2",
            "target": "CROSS_SCALE_LEAD_LAG",
            "comparator": "EV18_model vs W25_baseline",
            "status": "RESERVED_UNRUN",
            "promotable": False,
            "active_in_w23_p1": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
        },
    ]


def compute_se_max_row(m: int, *, delta: float = G1_DELTA, alpha: float = G1_ALPHA, power: float = G1_POWER) -> Dict[str, Any]:
    z_a = std_normal_ppf(1.0 - float(alpha) / float(m))
    z_p = std_normal_ppf(float(power))
    se_max = float(delta) / (z_a + z_p)
    return {
        "m": int(m),
        "is_bound_preregistered": bool(m == M_PREREGISTERED),
        "is_w_lower_bound": bool(m == M_W_FAMILY_LOWER_BOUND),
        "alpha_per_slot": float(alpha) / float(m),
        "z_alpha_over_m": float(z_a),
        "z_power": float(z_p),
        "se_max": float(se_max),
    }


def build_preregistered_m_block(scenarios: Sequence[int] = M_SENSITIVITY_SCENARIOS) -> Dict[str, Any]:
    slots = build_w_family_slot_manifest()
    n_parent = sum(1 for s in slots if s["origin_group"] == "PARENT_RC2_1")
    n_inc = sum(1 for s in slots if s["origin_group"] == "D1_2_INCREMENTAL")
    active_ids = [s["slot_id"] for s in slots if s["active_in_w23_p1"]]
    frozen_ids = [s["slot_id"] for s in slots if s["status"] == "HOLD_CAPACITY_FROZEN"]
    reserved_ids = [s["slot_id"] for s in slots if s["status"] == "RESERVED_UNRUN"]

    bound_row = compute_se_max_row(M_PREREGISTERED)
    curve = [compute_se_max_row(int(m)) for m in scenarios]

    return {
        "status": "LOCKED_PREREGISTERED",
        "m_preregistered": int(M_PREREGISTERED),
        "m_w_family_lower_bound": int(M_W_FAMILY_LOWER_BOUND),
        "parent_slots_count": int(n_parent),
        "d12_incremental_slots_count": int(n_inc),
        "total_slots_enumerated": len(slots),
        "active_w23_p1_slot_ids": active_ids,
        "frozen_capacity_hold_slot_ids": frozen_ids,
        "reserved_unrun_slot_ids": reserved_ids,
        "bound_se_max_at_m15": bound_row,
        "sensitivity_curve": curve,
        "slot_manifest": slots,
    }
