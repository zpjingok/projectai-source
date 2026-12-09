"""预备役离场警示薄壳：转发 `quant_lib.exits.parabolic_danger_k.v1`。"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.exits.parabolic_danger_k.v1 import (  # noqa: F401,E402
    EXIT_SCHEME,
    LABEL,
    STRATEGY_ID,
    TIMEFRAMES,
    _safe_tick_size,
    detect_signals as _base_detect_signals,
    scan_parabolic_danger_k,
)

START_DATE = "2026-11-25"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Forward `parabolic_danger_k.v1` alerts and populate `trig` from `reason`."""
    hits = _base_detect_signals(symbol, tf, bars, bars_by_tf)
    out: list[dict[str, Any]] = []
    for h in hits:
        item = dict(h)
        item["trig"] = str(item.get("trig") or item.get("reason") or "pdk_f1")
        out.append(item)
    return out
