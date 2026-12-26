"""CORE.* minimal causal kinematics, contribution, relation, temporal events, price path, fan, ME, and P2 control.

100% pure Python 3.9+ standard library. Zero strategy thresholds, zero real Y, zero third-party deps.
"""

from .contracts import (
    CausalContext,
    CoreConfig,
    VisibleBar,
    additive_mirror_bars,
    scale_bars_exact,
    scale_price_exact,
    sgn_int,
    validate_bar_causal_clock,
    validate_input_projection,
)
from .fan_structure import FanStructureModule
from .ma_contribution import (
    SINGLE_BAR_ACTIVE_RANK_DISCLOSURE,
    MAContributionModule,
    classify_r15a,
    evaluate_r14_running_trough,
)
from .ma_kinematics import MAKinematicsModule, classify_r15b
from .ma_relation import MARelationModule, classify_r16_relation
from .market_activity import MarketActivityModule, compute_me_pullback_quiet_l2_v1
from .pipeline import CorePipeline, CorePipelineState
from .price_path_minimal import PricePathMinimalModule
from .temporal_events import (
    TemporalEventsModule,
    classify_window_propagation_topology,
    query_events_asof,
    reconstruct_window_from_causal_s0,
)
from .unordered_control import (
    UnorderedControlP2,
    compute_p2_unordered_summary,
    joint_permute_history_rows,
)

__all__ = [
    "CausalContext",
    "CoreConfig",
    "CorePipeline",
    "CorePipelineState",
    "FanStructureModule",
    "MAContributionModule",
    "MAKinematicsModule",
    "MARelationModule",
    "MarketActivityModule",
    "PricePathMinimalModule",
    "SINGLE_BAR_ACTIVE_RANK_DISCLOSURE",
    "TemporalEventsModule",
    "UnorderedControlP2",
    "VisibleBar",
    "additive_mirror_bars",
    "classify_r15a",
    "classify_r15b",
    "classify_r16_relation",
    "classify_window_propagation_topology",
    "compute_me_pullback_quiet_l2_v1",
    "compute_p2_unordered_summary",
    "evaluate_r14_running_trough",
    "joint_permute_history_rows",
    "query_events_asof",
    "reconstruct_window_from_causal_s0",
    "scale_bars_exact",
    "scale_price_exact",
    "sgn_int",
    "validate_bar_causal_clock",
    "validate_input_projection",
]
