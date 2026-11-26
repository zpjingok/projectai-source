"""Atomic Pure-OHLC Consolidation & Post-Consolidation Departure State Machine (`quant_lib.regimes.consolidation_breakout_fsm`)."""
from quant_lib.regimes.consolidation_breakout_fsm.v1 import (
    CONS_FSM_STATES,
    REGIME_FN,
    STATE_C0_TREND_OR_OPEN,
    STATE_C1_CONSOLIDATION,
    STATE_C2_POST_CONS_DEPARTURE,
    STATE_C3_TREND_MATURED,
    STATE_CODE_TO_NAME,
    VERSION,
    evaluate_bar_consolidation,
    make_regime_gate,
    precompute_consolidation_context,
    scan_consolidation_fsm,
)

__all__ = [
    "VERSION",
    "STATE_C0_TREND_OR_OPEN",
    "STATE_C1_CONSOLIDATION",
    "STATE_C2_POST_CONS_DEPARTURE",
    "STATE_C3_TREND_MATURED",
    "CONS_FSM_STATES",
    "STATE_CODE_TO_NAME",
    "precompute_consolidation_context",
    "scan_consolidation_fsm",
    "evaluate_bar_consolidation",
    "REGIME_FN",
    "make_regime_gate",
]
