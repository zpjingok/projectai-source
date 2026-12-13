"""Route-B legacy strategy parity replication, L1~L4 loss decomposition, and orthogonal ablation (WO-02)."""
from __future__ import annotations

from .parity_replicator import (
    MainContractSegment,
    ParityGateFailureError,
    PortfolioPolicyConfig,
    compute_constitutional_7_metrics,
    load_pre2025_domestic_index_bars,
    load_pre2025_main_contract_segments,
    replay_portfolio_from_raw_candidates,
    run_evo2_v2_three_tier_parity,
    run_sb1_three_tier_parity,
)

__all__ = [
    "MainContractSegment",
    "ParityGateFailureError",
    "PortfolioPolicyConfig",
    "compute_constitutional_7_metrics",
    "load_pre2025_domestic_index_bars",
    "load_pre2025_main_contract_segments",
    "replay_portfolio_from_raw_candidates",
    "run_evo2_v2_three_tier_parity",
    "run_sb1_three_tier_parity",
]
