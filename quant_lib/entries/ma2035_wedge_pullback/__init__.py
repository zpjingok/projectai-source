"""MA20×MA35 Wedge Pullback & MA3×MA5 Re-Launch Entry Module (`D-59` / `D-75` / `D-77`).

Exports decoupled pure-OHLC entry detectors for the pattern:
  MA35 prior arc -> MA20 crosses MA35 -> first pullback into (MA20, MA35) wedge
  without damaging MA20/MA35 ongoing expansion -> MA3 crosses MA5 trigger.
"""
from __future__ import annotations

from .v1 import (
    VARIANTS,
    VERSION,
    detect_signals,
    scan_wedge_pullback,
    scan_wedge_pullback_bars,
)
from .v2 import (
    V2_VARIANTS,
    VERSION as VERSION_V2,
    detect_signals_v2,
    scan_wedge_pullback_v2,
    scan_wedge_pullback_v2_bars,
)

__all__ = [
    "VERSION",
    "VERSION_V2",
    "VARIANTS",
    "V2_VARIANTS",
    "scan_wedge_pullback",
    "scan_wedge_pullback_bars",
    "detect_signals",
    "scan_wedge_pullback_v2",
    "scan_wedge_pullback_v2_bars",
    "detect_signals_v2",
]
