"""Thin re-export wrapper for `quant_lib.entries.goodk.v1_core`."""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.entries.goodk.v1_core import *  # noqa: F401,F403,E402
from quant_lib.entries.goodk.v1_core import (  # noqa: F401,E402
    _apply_first_confirmation_dicts,
    _fmt_kma_tag,
    _merge_inclusion_causal,
    _parse_bool_flag,
)
