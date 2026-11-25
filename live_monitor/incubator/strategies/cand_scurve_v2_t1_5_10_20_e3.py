"""预备役前向对照轨：S弯v2·轨1稳加速 5-10-20 + E3 日内峰阻收紧（转发模块化配方）。"""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.strategies.scurve_v2_t1_5_10_20_e3 import (  # noqa: F401,E402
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
