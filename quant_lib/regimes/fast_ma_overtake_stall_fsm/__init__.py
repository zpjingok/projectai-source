"""Left-side fast/slow MA overtake & MA10 peak-stall kinematic regime FSM."""
from quant_lib.regimes.fast_ma_overtake_stall_fsm.fast_ma_overtake_stall_v1 import (
    ALL_FMS_FORMULATIONS,
    FMS0_IDLE,
    FMS1_MA5_OVERTAKE_MA3,
    FMS2_OVERTAKE_MA10_STALL,
    FMS3_STALL_REVERSAL_CLOSE,
    FMS_F1_OVERTAKE_ONLY,
    FMS_F2_OVERTAKE_MA10_STALL,
    FMS_F3_ACCELFLIP_MA10_STALL,
    FMS_STATE_NAMES,
    REGIME_FN,
    VERSION,
    evaluate_bar_fast_ma_overtake_stall,
    precompute_fast_ma_overtake_stall_context,
    scan_fast_ma_overtake_stall_for_side,
)

__all__ = [
    "ALL_FMS_FORMULATIONS",
    "FMS0_IDLE",
    "FMS1_MA5_OVERTAKE_MA3",
    "FMS2_OVERTAKE_MA10_STALL",
    "FMS3_STALL_REVERSAL_CLOSE",
    "FMS_F1_OVERTAKE_ONLY",
    "FMS_F2_OVERTAKE_MA10_STALL",
    "FMS_F3_ACCELFLIP_MA10_STALL",
    "FMS_STATE_NAMES",
    "REGIME_FN",
    "VERSION",
    "evaluate_bar_fast_ma_overtake_stall",
    "precompute_fast_ma_overtake_stall_context",
    "scan_fast_ma_overtake_stall_for_side",
]
