"""CORE.FAN_STRUCTURE — Read-only non-gating 5-layer (L0..L4) aggregator.

100% pure Python 3.9+ standard library only.
Consumes already-published kinematics & pair relation states ONLY.
ZERO slow-MA global admission gates: unready L4 NEVER blocks L0..L3.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from ..binding import AUTHORIZED_ADJACENT_PAIRS_10, FAN_LAYERS_5
from .contracts import CausalContext, CoreConfig, VisibleBar


class FanStructureModule:
    module_id: str = "CORE.FAN_STRUCTURE"
    core_free_parameter_count: int = 1

    def update(
        self,
        state: Optional[Dict[str, Any]],
        bar: VisibleBar,
        ctx: CausalContext,
        cfg: CoreConfig,
        *,
        kinematics_layer_b: Dict[str, Any],
        relation_layer_b: Dict[str, Any],
    ) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
        sign_states: Dict[int, str] = kinematics_layer_b["kinematics_sign_state"]
        d_ints: Dict[int, Optional[int]] = kinematics_layer_b["d_int"]
        rel_states: Dict[Tuple[int, int], str] = relation_layer_b["pair_relation_state"]

        layer_cov: Dict[str, str] = {}
        layer_pos_slope_cnt: Dict[str, int] = {}
        ready_layers = 0

        for lname, members in FAN_LAYERS_5:
            # A member is ready when its integer first-difference D_{n,t} is non-None (independent of slower layers!)
            ready_flags = [d_ints.get(p) is not None for p in members]
            n_ready = sum(1 for ok in ready_flags if ok)
            if n_ready == len(members):
                layer_cov[lname] = "READY"
                ready_layers += 1
            elif n_ready > 0:
                layer_cov[lname] = "PARTIAL"
            else:
                layer_cov[lname] = "UNKNOWN"

            pos_cnt = sum(1 for p in members if d_ints.get(p) is not None and int(d_ints[p]) > 0)
            layer_pos_slope_cnt[lname] = pos_cnt

        ready_pairs = 0
        ordered_pairs = 0
        for pair in AUTHORIZED_ADJACENT_PAIRS_10:
            rst = rel_states.get(pair, "UNKNOWN")
            if rst != "UNKNOWN":
                ready_pairs += 1
                if rst.startswith("ORDERED_"):
                    ordered_pairs += 1

        # Also check strict 9-cell readiness count across L0..L4 for diagnostics
        sign_ready_layers = sum(
            1 for _, members in FAN_LAYERS_5 if all(sign_states.get(p, "UNKNOWN") != "UNKNOWN" for p in members)
        )

        layer_a: Dict[str, Any] = {
            "fan_layer_ready_count": ready_layers,
            "fan_sign_ready_layer_count": sign_ready_layers,
            "fan_ready_pair_count": ready_pairs,
            "fan_ordered_pair_count": ordered_pairs,
            "fan_ordered_pair_share": (float(ordered_pairs) / float(ready_pairs)) if ready_pairs > 0 else None,
        }
        layer_b: Dict[str, Any] = {
            "fan_layer_coverage_state": layer_cov,
            "fan_layer_positive_slope_count": layer_pos_slope_cnt,
        }
        return state or {}, layer_a, layer_b, []
