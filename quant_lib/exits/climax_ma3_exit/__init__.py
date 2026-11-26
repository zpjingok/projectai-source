"""Decoupled Climax MA3 Fast-Exit & Orbit-Hold Module (`quant_lib.exits.climax_ma3_exit`)."""
from __future__ import annotations

from .v1 import (
    CLIMAX_EXIT_POLICIES,
    VERSION,
    precompute_climax_exit_context,
    simulate_climax_ma3_exit_causal,
)
from .v2 import (
    EARLY_CLIMAX_EXIT_POLICIES,
    VERSION as VERSION_V2,
    simulate_early_climax_ma3_exit_causal,
)

__all__ = [
    "CLIMAX_EXIT_POLICIES",
    "EARLY_CLIMAX_EXIT_POLICIES",
    "VERSION",
    "VERSION_V2",
    "precompute_climax_exit_context",
    "simulate_climax_ma3_exit_causal",
    "simulate_early_climax_ma3_exit_causal",
]
