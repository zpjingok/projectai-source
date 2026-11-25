"""Wave-2 carrier collapse & held-MA rounded-top rollover exit Lego (`v1`, `D-59 / D-72`)."""
from .v1 import (
    VERSION,
    W2_EXIT_POLICIES,
    evaluate_exit_trigger,
    precompute_wave2_decay_context,
)

__all__ = [
    "VERSION",
    "W2_EXIT_POLICIES",
    "precompute_wave2_decay_context",
    "evaluate_exit_trigger",
]
