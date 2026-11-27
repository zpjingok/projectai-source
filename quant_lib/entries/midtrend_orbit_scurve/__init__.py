"""Decoupled Mid-Trend Fast S-Curve (`MA5` & `MA10` Sync) + Good-K Entry Module (`D-72 / D-75 / D-80`)."""

from quant_lib.entries.midtrend_orbit_scurve.midtrend_fast_s_v1 import (
    ENTRY_VARIANTS,
    TRIG_SMA10_SYNC_GK,
    TRIG_SMA5_GK,
    VERSION,
    precompute_midtrend_fast_s_context,
    resolve_midtrend_stop,
    scan_midtrend_fast_s_entries,
)

__all__ = [
    "ENTRY_VARIANTS",
    "TRIG_SMA10_SYNC_GK",
    "TRIG_SMA5_GK",
    "VERSION",
    "precompute_midtrend_fast_s_context",
    "resolve_midtrend_stop",
    "scan_midtrend_fast_s_entries",
]
