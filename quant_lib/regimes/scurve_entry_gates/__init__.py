"""S-Curve Entry-Side Decoupled Regime & Filter Gates (`D-72` / `D-75` / `D-77`)."""
from __future__ import annotations

from . import v1
from .v1 import (
    GATE_POLICIES,
    VERSION,
    evaluate_entry_gate,
    precompute_entry_gate_masks,
)

__all__ = [
    "VERSION",
    "GATE_POLICIES",
    "precompute_entry_gate_masks",
    "evaluate_entry_gate",
    "v1",
]
