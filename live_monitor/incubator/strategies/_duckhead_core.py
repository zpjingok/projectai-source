"""Thin re-export wrapper for `quant_lib.entries.s_curve.v1_core`."""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.entries.s_curve.v1_core import *  # noqa: F401,F403,E402
from quant_lib.entries.s_curve.v1_core import _is_pin_bar  # noqa: F401,E402
