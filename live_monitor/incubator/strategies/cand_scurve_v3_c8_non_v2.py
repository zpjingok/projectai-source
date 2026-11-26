"""预备役入场补漏轨：S弯v3·C8新增补漏（`C8_MacroOrC2` 5m..1d + `C8_3mC2Only` 3m，因果去重 `V2` 重合点）。"""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.strategies.scurve_v3_c8_non_v2_v1 import (  # noqa: F401,E402
    ENTRY_FN,
    EXIT_SCHEME,
    LABEL,
    START_DATE,
    STRATEGY_ID,
    TIMEFRAMES,
    detect_signals,
)
