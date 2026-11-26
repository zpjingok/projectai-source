"""Mature In-Trend Multi-MA S-Curve FSM (`quant_lib.regimes.in_trend_s_fsm`)."""
from __future__ import annotations

from .v1 import (
    STATE_CODE_TO_NAME,
    STATE_IT0_IDLE,
    STATE_IT3_CONFIRM,
    VERSION,
    evaluate_bar_in_trend_s,
    extract_in_trend_s_events,
    make_in_trend_s_regime_gate,
    precompute_in_trend_s_context,
    REGIME_FN,
    scan_in_trend_s_for_side,
    scan_in_trend_s_fsm,
)

__all__ = [
    "REGIME_FN",
    "STATE_CODE_TO_NAME",
    "STATE_IT0_IDLE",
    "STATE_IT3_CONFIRM",
    "VERSION",
    "evaluate_bar_in_trend_s",
    "extract_in_trend_s_events",
    "make_in_trend_s_regime_gate",
    "precompute_in_trend_s_context",
    "scan_in_trend_s_for_side",
    "scan_in_trend_s_fsm",
]
