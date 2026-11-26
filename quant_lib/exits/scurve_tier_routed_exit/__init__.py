"""Decoupled tier-routed exit module for Evolved S-Curve v2 (`Gold_Core_A_IT` & `Tier_B`)."""

from quant_lib.exits.scurve_tier_routed_exit.v1 import (
    TIER_EXIT_POLICIES,
    VERSION,
    precompute_tier_exit_context,
    simulate_tier_routed_exit_causal,
)

__all__ = [
    "VERSION",
    "TIER_EXIT_POLICIES",
    "precompute_tier_exit_context",
    "simulate_tier_routed_exit_causal",
]
