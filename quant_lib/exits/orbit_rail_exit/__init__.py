"""Decoupled `MA20-MA35` Orbit Rail-Break & Climax-Ratchet Exit Simulator (`D-72 / D-75 / D-80`)."""

from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v1 import (
    ORBIT_EXIT_POLICIES,
    VERSION,
    precompute_orbit_exit_context,
    simulate_orbit_rail_exit_causal,
)

__all__ = [
    "ORBIT_EXIT_POLICIES",
    "VERSION",
    "precompute_orbit_exit_context",
    "simulate_orbit_rail_exit_causal",
]
