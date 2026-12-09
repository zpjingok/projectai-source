"""预备役前向观察轨：四灯级联 v2·波段中后段 P3_FS3 袖珍轨 + ORX6 (`60m..1d`, Run 252)。"""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.strategies.cascade_v2_p3_fs3_swing_60m_1d_v1 import (  # noqa: F401,E402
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
