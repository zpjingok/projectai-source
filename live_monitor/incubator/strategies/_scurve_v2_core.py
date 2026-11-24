"""Thin re-export wrapper for `quant_lib.entries.s_curve.v2_core`."""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.entries.s_curve.v2_core import (  # noqa: F401,E402
    SUPPORTED_SCALES,
    SUPPORTED_TRACKS,
    scan_scurve_v2,
)
