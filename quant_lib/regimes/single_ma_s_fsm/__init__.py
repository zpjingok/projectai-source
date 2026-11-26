"""Dedicated Single-MA S-Curve State Machine branch (`quant_lib.regimes.single_ma_s_fsm`)."""
from __future__ import annotations

from .v1 import (
    S_FSM_STATES,
    STATE_CODE_TO_NAME,
    STATE_IDLE,
    STATE_S1_LINE_IMPULSE,
    STATE_S2_DECEL_ARC1,
    STATE_S3_PRE_TURN_ARC2,
    STATE_S4_TURN_CONFIRM,
    STATE_S5_POST_S_LINE,
    SUBTYPE_DEEP_S,
    SUBTYPE_NAMES,
    SUBTYPE_NONE,
    SUBTYPE_SHALLOW_S,
    VERSION,
    evaluate_bar_s_fsm,
    extract_s_turn_events,
    make_s_fsm_regime_gate,
    precompute_s_fsm_context,
    scan_single_ma_s_fsm,
)

__all__ = [
    "VERSION",
    "STATE_IDLE",
    "STATE_S1_LINE_IMPULSE",
    "STATE_S2_DECEL_ARC1",
    "STATE_S3_PRE_TURN_ARC2",
    "STATE_S4_TURN_CONFIRM",
    "STATE_S5_POST_S_LINE",
    "S_FSM_STATES",
    "STATE_CODE_TO_NAME",
    "SUBTYPE_NONE",
    "SUBTYPE_SHALLOW_S",
    "SUBTYPE_DEEP_S",
    "SUBTYPE_NAMES",
    "scan_single_ma_s_fsm",
    "precompute_s_fsm_context",
    "evaluate_bar_s_fsm",
    "extract_s_turn_events",
    "make_s_fsm_regime_gate",
]
