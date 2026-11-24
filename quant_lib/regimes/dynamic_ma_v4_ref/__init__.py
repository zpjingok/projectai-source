"""Read-only re-export of pure regime primitives from `live_monitor/dynamic_blocks/v4_engine.py`."""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_LM_DIR = _PROJECT_ROOT / "live_monitor"
for _p in (_PROJECT_ROOT, _LM_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from dynamic_blocks.v4_engine import (  # noqa: E402
    analyze_bar_series_v4,
    analyze_timeline_v4,
    evaluate_ma10_ma20_cascade_v4,
    evaluate_standalone_pair_at_v4,
    evaluate_triad_at_v4,
    project_next_bar_v4,
    route_symbol_strategy_pool_v4,
)

__all__ = [
    "analyze_bar_series_v4",
    "analyze_timeline_v4",
    "evaluate_ma10_ma20_cascade_v4",
    "evaluate_standalone_pair_at_v4",
    "evaluate_triad_at_v4",
    "project_next_bar_v4",
    "route_symbol_strategy_pool_v4",
]
