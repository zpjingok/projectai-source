"""MA Deduction Catch-up & Rollover Stall FSM (`ma_deduction_catchup_v1`)."""
from .ma_deduction_catchup_v1 import (
    ALL_FORMULATIONS,
    F1_DEDUCTION_DOM,
    F2_SHOCK_STALL_FSM,
    F3_HOLLOW_SLOPE,
    S0_IDLE,
    S1_SHOCK,
    S2_CATCHUP,
    S3_CLIFF,
    VERSION,
    precompute_ma_deduction_catchup_context,
    scan_ma_deduction_catchup_for_side,
)

__all__ = [
    "VERSION",
    "F1_DEDUCTION_DOM",
    "F2_SHOCK_STALL_FSM",
    "F3_HOLLOW_SLOPE",
    "ALL_FORMULATIONS",
    "S0_IDLE",
    "S1_SHOCK",
    "S2_CATCHUP",
    "S3_CLIFF",
    "precompute_ma_deduction_catchup_context",
    "scan_ma_deduction_catchup_for_side",
]
