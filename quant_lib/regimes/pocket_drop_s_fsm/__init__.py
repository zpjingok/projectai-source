"""Independent Pocket-Drop ("落入夹角") S-Curve FSM (`quant_lib.regimes.pocket_drop_s_fsm`)."""
from quant_lib.regimes.pocket_drop_s_fsm.v1 import (  # noqa: F401
    POCKET_DROP_RULES,
    REGIME_FN,
    STATE_CODE_TO_NAME,
    STATE_PD0_IDLE,
    STATE_PD3_CONFIRM,
    VERSION,
    evaluate_bar_pocket_drop_s,
    extract_pocket_drop_s_events,
    make_pocket_drop_s_regime_gate,
    precompute_pocket_drop_s_context,
    scan_pocket_drop_s_for_side,
    scan_pocket_drop_s_fsm,
)

__all__ = [
    "POCKET_DROP_RULES",
    "REGIME_FN",
    "STATE_CODE_TO_NAME",
    "STATE_PD0_IDLE",
    "STATE_PD3_CONFIRM",
    "VERSION",
    "evaluate_bar_pocket_drop_s",
    "extract_pocket_drop_s_events",
    "make_pocket_drop_s_regime_gate",
    "precompute_pocket_drop_s_context",
    "scan_pocket_drop_s_for_side",
    "scan_pocket_drop_s_fsm",
]
