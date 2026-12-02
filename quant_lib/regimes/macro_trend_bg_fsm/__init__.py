"""Thin Macro-Trend Background Aggregator (`macro_trend_bg_fsm`)."""
from .macro_trend_bg_v1 import (
    MTB0_NONE,
    MTB1_EARLY_MACRO,
    MTB2_DUAL_FLOOR,
    MTB_STATE_NAMES,
    REGIME_FN,
    VERSION,
    evaluate_bar_macro_trend_bg_v1,
    make_macro_trend_bg_v1_gate,
    precompute_macro_trend_bg_v1_context,
    scan_macro_trend_bg_v1_for_side,
)

__all__ = [
    "MTB0_NONE",
    "MTB1_EARLY_MACRO",
    "MTB2_DUAL_FLOOR",
    "MTB_STATE_NAMES",
    "REGIME_FN",
    "VERSION",
    "evaluate_bar_macro_trend_bg_v1",
    "make_macro_trend_bg_v1_gate",
    "precompute_macro_trend_bg_v1_context",
    "scan_macro_trend_bg_v1_for_side",
]
