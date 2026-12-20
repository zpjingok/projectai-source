"""W-family multiple-testing slot manifest (W_SLOT_01..W_SLOT_15) and exact G1 SE_max planning curve.

Pure Python 3.9+ stdlib. Formally binds m_preregistered = 15 (10 parent W slots + 5 D1.2 incremental
W slots per D1_2_1_CLOSE.md §4 and EVOLUTION_ADDENDUM_D1_2.md §8.1 / §10.8) and computes exact
SE_max = 0.010 / (z(1 - 0.05/m) + z(0.80)) plus m = 15, 16, 20, 24, 30 sensitivity curve.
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
        # --- 10 Original Parent W Slots (D1.2 §8.1 L535) ---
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "Upstream W20-REV1 capacity hold; never dropped from W denominator.",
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "Parent W22-T slot; note W22-M mechanical derivation carries 0 voting slots per D1.2 §8.1.",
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "Parent W22-S linear continuation slot.",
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "Parent W22-S arc continuation slot.",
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "Frozen by W23-G0 capacity gate (s_bend_observe=468, s_bend_confirm=251 < 500); OR merge forbidden.",
        },
        {
            "slot_id": "W_SLOT_06",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W23",
            "claim_name": "W23-arc_observe",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "M1 vs M0 & M1_unordered (delta=0.010)",
            "status": "ACTIVE_PREREGISTERED_P0",
            "promotable": True,
            "active_in_w23_p0": True,
            "placeholder_p_rule": "evaluated_only_after_P1_and_P2_signoff",
            "real_p_value": "NOT_MEASURED",
            "notes": "Active surviving pool #1 (W23-G0 min outer N_fold=606, nonoverlap_t32=273); zero OR merge.",
        },
        {
            "slot_id": "W_SLOT_07",
            "origin_group": "PARENT_RC2_1",
            "parent_ticket": "W23",
            "claim_name": "W23-sprint_observe",
            "gate": "G1",
            "target": "H32_WORLD_CLOSE",
            "comparator": "M1 vs M0 & M1_unordered (delta=0.010)",
            "status": "ACTIVE_PREREGISTERED_P0",
            "promotable": True,
            "active_in_w23_p0": True,
            "placeholder_p_rule": "evaluated_only_after_P1_and_P2_signoff",
            "real_p_value": "NOT_MEASURED",
            "notes": "Active surviving pool #2 (W23-G0 min outer N_fold=689, nonoverlap_t32=261); zero OR merge.",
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "Frozen by W23-G0 capacity gate (rail_switch_observe=472 < 500); OR merge forbidden.",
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "Parent W25 step 1 (closed 4x macro background).",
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "Parent W25 step 2 (same-TF 300/600 slow background).",
        },
        # --- 5 D1.2 Incremental W Slots (D1.2 §8.1 L545 & §10.8 L834) ---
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "Depends on frozen s_bend_observe (468 < 500); remains frozen & retains p=1.0 slot.",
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "D1.2 §10.5 same-TF slow-MA dynamic increment.",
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "D1.2 §10.5 closed 4x parent 20/35 dynamic increment.",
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "D1.2 §10.5 cross-scale deceleration x reverse-push conflict I.",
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
            "active_in_w23_p0": False,
            "placeholder_p_rule": "p=1.0_retained_in_denominator",
            "real_p_value": "NOT_MEASURED",
            "notes": "D1.2 §2.2 / §8.1 EV18 attached to W25 Phase 2.",
        },
    ]


def compute_se_max_row(m: int, *, delta: float = G1_DELTA, alpha: float = G1_ALPHA, power: float = G1_POWER) -> Dict[str, Any]:
    """Compute exact SE_max = delta / (z(1 - alpha/m) + z(power)) for integer m >= 1."""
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
    """Build complete formally locked m_preregistered = 15 block with slot manifest and SE_max curve."""
    slots = build_w_family_slot_manifest()
    n_parent = sum(1 for s in slots if s["origin_group"] == "PARENT_RC2_1")
    n_inc = sum(1 for s in slots if s["origin_group"] == "D1_2_INCREMENTAL")
    active_ids = [s["slot_id"] for s in slots if s["active_in_w23_p0"]]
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
        "active_w23_p0_slot_ids": active_ids,
        "frozen_capacity_hold_slot_ids": frozen_ids,
        "reserved_unrun_slot_ids": reserved_ids,
        "non_voting_mechanical_note": "W22-M (required close path) is an algebraic identity audit with 0 voting slots per D1.2 §8.1.",
        "upward_expansion_rule": "Any future promotable W24 axis, W26 source, additional timeframe/layer, or retry expands m strictly upward (>= 15); frozen/unrun slots remain at p=1.0.",
        "g1_parameters": {
            "delta": float(G1_DELTA),
            "alpha": float(G1_ALPHA),
            "power": float(G1_POWER),
            "formula": "SE_max = delta / (z(1 - alpha / m) + z(power))",
        },
        "bound_se_max_at_m15": bound_row,
        "sensitivity_curve": curve,
        "slot_manifest": slots,
    }
