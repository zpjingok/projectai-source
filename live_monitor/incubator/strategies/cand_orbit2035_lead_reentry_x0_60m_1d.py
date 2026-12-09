"""Incubator forward track: Zero-Magic Orbit 20-35 Lead Re-Entry × X0_StepBE (`60m..1d`, Run 271 H4B)."""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.strategies.orbit2035_lead_reentry_x0_60m_1d_v1 import (  # noqa: F401,E402
    ENTRY_FN,
    EXIT_FN,
    EXIT_SCHEME,
    LABEL,
    REGIME_FN,
    REGIME_GATE_FN,
    START_DATE,
    STRATEGY_ID,
    TIMEFRAMES,
    detect_signals,
)
