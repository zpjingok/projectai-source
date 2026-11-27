"""预备役前向对照轨 4：S弯Evo2·v2纯趋势单核 `Gold_Core_A_IT` + V1 防大级双K假破门控 (`5m..2d`)。"""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.strategies.scurve_evo2_gold_ait_5m_2d_v2 import (  # noqa: F401,E402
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
