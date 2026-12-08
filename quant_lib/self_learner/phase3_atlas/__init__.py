"""self_learner v6.0.2 Phase 3 — Wide-Context Pure-OHLC Dual-Source Sample Atlas,
Nine-Year Dual-Track History Audit, and Formula Gap Referee Engine.

Strictly read-only reuse of v5.8.6 / v5.9.3 frozen infrastructure (`data_guard`,
`archive_audit`, `exit_learner`); zero mutations to any frozen package and zero
consumption of OOT_2025 / Vault_2026 cartridges.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Ensure repository root is importable regardless of whether invoked via
# `PYTHONPATH=quant_lib:. python -m self_learner.phase3_atlas...` or
# `python -m quant_lib.self_learner.phase3_atlas...`.
_PROJECT_ROOT = str(Path(__file__).resolve().parents[3])
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

__version__ = "6.0.2"


class LeakageGuardError(RuntimeError):
    """Raised whenever post-2024 (>= 2025-01-01) bars or future/outcome fields enter
    historical scaling, Track 2 audit statistics, or Track 3 formula gap scoring."""


from .wide_context_features import (  # noqa: E402
    CORE_18_CN_LABELS,
    CORE_18_FEATURE_NAMES,
    PROBE_4_CN_LABELS,
    PROBE_4_FEATURE_NAMES,
    SeriesFeatureCache,
    SubSeriesCache,
    UpperSeriesCache,
    compute_wide_context_18d,
    compute_cross_tf_probes_4d,
    compute_wide_and_probes_22d,
)

__all__ = [
    "__version__",
    "LeakageGuardError",
    "CORE_18_FEATURE_NAMES",
    "CORE_18_CN_LABELS",
    "PROBE_4_FEATURE_NAMES",
    "PROBE_4_CN_LABELS",
    "SeriesFeatureCache",
    "UpperSeriesCache",
    "SubSeriesCache",
    "compute_wide_context_18d",
    "compute_cross_tf_probes_4d",
    "compute_wide_and_probes_22d",
]
