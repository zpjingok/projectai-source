"""Fast-scalp / tight-TP decoupled exit module."""
from .v1 import (  # noqa: F401
    FAST_EXIT_POLICIES,
    VERSION,
    compute_pro_river_mask,
    precompute_fast_exit_context,
    simulate_fast_scalp_exit_causal,
)
