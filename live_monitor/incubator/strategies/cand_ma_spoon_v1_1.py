"""预备役观察轨薄壳：转发 `quant_lib.exits.ma_spoon.v1_1`。"""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.exits.ma_spoon.v1_1 import (  # noqa: F401,E402
    EXIT_SCHEME,
    LABEL,
    START_DATE,
    STRATEGY_ID,
    TIMEFRAMES,
    detect_signals,
    scan_ma_spoon_v1_1,
)
