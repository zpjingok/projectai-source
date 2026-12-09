"""Incubator forward track: HighWR EVO3_Solo × DS4_ProfitLock_065 (`3m..1d` ex-`15m`, Run 270)."""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.strategies.highwr_evo3_ds4_3m_1d_v1 import (  # noqa: F401,E402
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
