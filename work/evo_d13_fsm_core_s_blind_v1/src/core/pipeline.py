"""Unified causal streaming & batch CorePipeline orchestrating all 7 CORE.* modules.

100% pure Python 3.9+ standard library only.
Signature contract:
  update(previous_state, visible_bar, causal_context, versioned_config)
      -> (new_state, layer_a_continuous, layer_b_discrete, layer_c_newly_confirmed_events)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..binding import CORE_MODULES_7
from .contracts import (
    CausalContext,
    CoreConfig,
    VisibleBar,
    validate_bar_causal_clock,
    validate_namespace_disjoint,
)
from .fan_structure import FanStructureModule
from .ma_contribution import MAContributionModule, MAContributionState
from .ma_kinematics import MAKinematicsModule, MAKinematicsState
from .ma_relation import MARelationModule, MARelationState
from .market_activity import MarketActivityModule, MarketActivityState
from .price_path_minimal import PricePathMinimalModule, PricePathState
from .temporal_events import TemporalEventsModule, TemporalEventsState, assert_event_clock_inequality


@dataclass
class CorePipelineState:
    segment_id: Optional[str] = None
    global_event_seq_counter: int = 0
    price_path: PricePathState = field(default_factory=PricePathState)
    ma_kinematics: MAKinematicsState = field(default_factory=MAKinematicsState)
    ma_contribution: MAContributionState = field(default_factory=MAContributionState)
    ma_relation: MARelationState = field(default_factory=MARelationState)
    temporal_events: TemporalEventsState = field(default_factory=TemporalEventsState)
    fan_structure: Dict[str, Any] = field(default_factory=dict)
    market_activity: MarketActivityState = field(default_factory=MarketActivityState)


class CorePipeline:
    """Unified 7-module streaming & batch causal foundation."""

    def __init__(self) -> None:
        self.price_path_mod = PricePathMinimalModule()
        self.ma_kinematics_mod = MAKinematicsModule()
        self.ma_contribution_mod = MAContributionModule()
        self.ma_relation_mod = MARelationModule()
        self.temporal_events_mod = TemporalEventsModule()
        self.fan_structure_mod = FanStructureModule()
        self.market_activity_mod = MarketActivityModule()
        validate_namespace_disjoint(
            [
                self.ma_kinematics_mod.module_id,
                self.ma_contribution_mod.module_id,
                self.ma_relation_mod.module_id,
                self.temporal_events_mod.module_id,
                self.price_path_mod.module_id,
                self.fan_structure_mod.module_id,
                self.market_activity_mod.module_id,
            ]
        )

    @property
    def registered_modules(self) -> Tuple[str, ...]:
        return CORE_MODULES_7

    def init_state(self) -> CorePipelineState:
        return CorePipelineState()

    def update(
        self,
        previous_state: Optional[CorePipelineState],
        visible_bar: VisibleBar,
        causal_context: CausalContext,
        versioned_config: CoreConfig,
    ) -> Tuple[CorePipelineState, Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
        validate_bar_causal_clock(visible_bar)
        state = self.init_state() if previous_state is None else previous_state
        if state.segment_id is not None and state.segment_id != visible_bar.segment_id:
            state = self.init_state()
        state.segment_id = visible_bar.segment_id

        # 1. Pure price path (ZERO MA dependency)
        state.price_path, pp_a, pp_b, pp_c = self.price_path_mod.update(
            state.price_path, visible_bar, causal_context, versioned_config
        )
        # 2. MA kinematics (11 MAs)
        state.ma_kinematics, mk_a, mk_b, mk_c = self.ma_kinematics_mod.update(
            state.ma_kinematics, visible_bar, causal_context, versioned_config
        )
        # 3. MA contribution (1-bar & k-bar R14/R15-A)
        state.ma_contribution, mc_a, mc_b, mc_c = self.ma_contribution_mod.update(
            state.ma_contribution, visible_bar, causal_context, versioned_config
        )
        # 4. MA relation (10 authorized adjacent pairs R16)
        state.ma_relation, mr_a, mr_b, mr_c = self.ma_relation_mod.update(
            state.ma_relation, visible_bar, causal_context, versioned_config
        )
        # 5. Temporal events (5-state lifecycle + append-only events)
        state.temporal_events, te_a, te_b, te_c = self.temporal_events_mod.update(
            state.temporal_events,
            visible_bar,
            causal_context,
            versioned_config,
            d_int_by_ma=mk_b["d_int"],
        )
        # 6. Fan structure (read-only 5-layer non-gating aggregator)
        state.fan_structure, fs_a, fs_b, fs_c = self.fan_structure_mod.update(
            state.fan_structure,
            visible_bar,
            causal_context,
            versioned_config,
            kinematics_layer_b=mk_b,
            relation_layer_b=mr_b,
        )
        # 7. Market activity (ME + ATR14_safe isolated from ATR60_raw)
        state.market_activity, ma_a, ma_b, ma_c = self.market_activity_mod.update(
            state.market_activity, visible_bar, causal_context, versioned_config
        )

        # Assign globally monotonic per-segment event_seq_id across all newly confirmed Layer C events
        merged_events: List[Dict[str, Any]] = []
        for ev in (pp_c + mk_c + mc_c + mr_c + te_c + fs_c + ma_c):
            state.global_event_seq_counter += 1
            ev_copy = dict(ev)
            ev_copy["event_seq_id"] = state.global_event_seq_counter
            assert_event_clock_inequality(ev_copy)
            merged_events.append(ev_copy)

        layer_a: Dict[str, Any] = {
            "CORE.PRICE_PATH_MINIMAL": pp_a,
            "CORE.MA_KINEMATICS": mk_a,
            "CORE.MA_CONTRIBUTION": mc_a,
            "CORE.MA_RELATION": mr_a,
            "CORE.FAN_STRUCTURE": fs_a,
            "CORE.MARKET_ACTIVITY": ma_a,
        }
        layer_b: Dict[str, Any] = {
            "CORE.PRICE_PATH_MINIMAL": pp_b,
            "CORE.MA_KINEMATICS": mk_b,
            "CORE.MA_CONTRIBUTION": mc_b,
            "CORE.MA_RELATION": mr_b,
            "CORE.TEMPORAL_EVENTS": te_b,
            "CORE.FAN_STRUCTURE": fs_b,
            "CORE.MARKET_ACTIVITY": ma_b,
        }
        return state, layer_a, layer_b, merged_events

    def run_segment_batch(
        self,
        bars: Sequence[VisibleBar],
        causal_context: CausalContext,
        versioned_config: CoreConfig,
    ) -> List[Tuple[Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]]:
        st = self.init_state()
        out: List[Tuple[Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]] = []
        for b in bars:
            st, la, lb, lc = self.update(st, b, causal_context, versioned_config)
            out.append((la, lb, lc))
        return out
