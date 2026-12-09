"""预备役前向对照轨 2：S弯Evo2·纯趋势单核 `Gold_Core_A_IT` (`Tier_A + Tier_C_IT [W3+SD2]`, `5m..2d`)。"""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.strategies.scurve_evo2_gold_ait_5m_2d_v1 import (  # noqa: F401,E402
    ENTRY_FN,
    EXIT_FN,
    EXIT_SCHEME,
    LABEL,
    REGIME_FN,
    START_DATE,
    STRATEGY_ID,
    TIMEFRAMES,
    detect_signals,
)
