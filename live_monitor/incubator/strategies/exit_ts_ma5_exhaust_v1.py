"""预备役离场警示薄壳：转发 `quant_lib.exits.ma5_exhaust.v1`。"""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.exits.ma5_exhaust.v1 import (  # noqa: F401,E402
    EXIT_SCHEME,
    LABEL,
    START_DATE,
    STRATEGY_ID,
    TIMEFRAMES,
    _safe_tick_size,
    detect_signals,
    scan_ts_ma5_exhaust_causal,
)
