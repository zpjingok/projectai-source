from quant_lib.regimes.wave1_deduction_arm_fsm.wave1_deduction_v1 import (
    REGIME_FN,
    VERSION,
    WAVE1_DED_FORMULATIONS,
    WAVE1_DED_STATE_NAMES,
    WD0_UNARMED,
    WD1_WEAK_CHOP_IMPULSE,
    WD2_WAVE1_ORBIT_ARMED,
    WD3_PULLBACK_HELD_ABOVE_CRIT,
    Wave1DeductionParams,
    make_wave1_deduction_regime_gate,
    precompute_wave1_deduction_context,
    scan_wave1_deduction_for_side,
)

__all__ = [
    "REGIME_FN",
    "VERSION",
    "WAVE1_DED_FORMULATIONS",
    "WAVE1_DED_STATE_NAMES",
    "WD0_UNARMED",
    "WD1_WEAK_CHOP_IMPULSE",
    "WD2_WAVE1_ORBIT_ARMED",
    "WD3_PULLBACK_HELD_ABOVE_CRIT",
    "Wave1DeductionParams",
    "make_wave1_deduction_regime_gate",
    "precompute_wave1_deduction_context",
    "scan_wave1_deduction_for_side",
]
