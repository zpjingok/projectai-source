"""Frozen configuration, constants, and I/O helpers for D13-LOCAL-LEG-DISCOVERY-1617-01 V1.0."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, Tuple

WORK_ORDER = "D13-LOCAL-LEG-DISCOVERY-1617-01"
VERSION = "V1.0"
BRANCH = "codex/stop-r2p1-closure-archive"
PARENT_COMMIT = "b146332868d492f271ca39134f8e15c8a37b44a7"
UPSTREAM_WORK_ORDER = "D13-NATURAL-WAVE-ATLAS-1617-01"
WORK_REL_DIR = "work/evo_d13_local_leg_discovery_1617_v1/"

START_TS = 1451606400   # 2016-01-01 00:00:00 UTC (inclusive)
CUTOFF_TS = 1514764800  # 2018-01-01 00:00:00 UTC (exclusive hard lock)
YEAR_2017_START_TS = 1483228800  # 2017-01-01 00:00:00 UTC
CST_OFFSET_S = 28800

TIMEFRAMES: Tuple[str, ...] = ("5m", "15m", "30m", "60m")
TF_SECONDS: Dict[str, int] = {"5m": 300, "15m": 900, "30m": 1800, "60m": 3600}

# Equal-weight 11 MA periods (§1, §7.1)
MA_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
HIST_WINDOWS: Tuple[int, ...] = (5, 10, 20, 40, 60, 120)

# Frozen 4 observation scales reused from D13-NATURAL-WAVE-ATLAS-1617-01 (§3.1)
SCALES: Tuple[Tuple[str, float, int], ...] = (
    ("W1-S", 0.5, 1),
    ("W1-M", 1.0, 2),
    ("W1-L", 2.0, 4),
    ("W1-XL", 4.0, 8),
)
SCALE_NAMES: Tuple[str, ...] = tuple(s[0] for s in SCALES)
SCALE_THETA_MAP: Dict[str, float] = {name: th for name, th, _ in SCALES}

# §3.2 Seven amplitude tiers (disjoint) + cumulative thresholds
AMP_TIERS_7: Tuple[Tuple[str, float, float], ...] = (
    ("<2_ATR", 0.0, 2.0),
    ("2_4_ATR", 2.0, 4.0),
    ("4_6_ATR", 4.0, 6.0),
    ("6_8_ATR", 6.0, 8.0),
    ("8_12_ATR", 8.0, 12.0),
    ("12_16_ATR", 12.0, 16.0),
    (">=16_ATR", 16.0, float("inf")),
)
CUM_AMP_THRESHOLDS: Tuple[float, ...] = (2.0, 4.0, 6.0, 8.0, 12.0, 16.0)
TABLE2_AMP_TIERS: Tuple[Tuple[str, float, float], ...] = (
    ("4_6_ATR", 4.0, 6.0),
    ("6_8_ATR", 6.0, 8.0),
    ("8_12_ATR", 8.0, 12.0),
    (">=12_ATR", 12.0, float("inf")),
)

# §4 Macro trend reconstruction frozen parameters
M1_SCALES: Tuple[str, ...] = ("W1-M", "W1-L")
M2_RETRACE_RATIOS: Tuple[float, ...] = (0.25, 0.40, 0.60)
M2_ACTIVATION_ATR: float = 2.0
M3_WINDOWS: Tuple[int, ...] = (20, 60, 120)
M3_MIN_SIDE_BARS: int = 4
M3_KNOT_MIN_FRAC: float = 0.20
M3_KNOT_MAX_FRAC: float = 0.80
M3_TREND_R2_MIN: float = 0.25
M3_TREND_SPAN_ATR_MIN: float = 1.5

# §5 Benchmark evaluation frozen thresholds (matching upstream §8.3)
RECALL_COV_MIN: float = 0.80
RECALL_IOU_MIN: float = 0.50
RECALL_ADV_RET_MIN: float = 0.70
TARGET_RECALL_RATE: float = 0.80
TARGET_FRAG_MAX: float = 0.15
TARGET_OVER_MERGE_MAX: float = 0.05

# §6.3 Outcome horizons (frozen; labels only populated when authorized)
OUTCOME_HORIZONS: Tuple[int, ...] = (8, 16, 32, 64)
MAIN_OUTCOME_H: int = 32
MAIN_FAV_ATR: float = 4.0
MAIN_ADV_ATR: float = 2.0

# §7.4 Lag buckets (frozen, exact bar order, 0 = SAME_BAR_ORDER_UNRESOLVED)
LAG_BUCKETS: Tuple[Tuple[str, int, int], ...] = (
    ("LAG_0_SAME_BAR_UNRESOLVED", 0, 0),
    ("LAG_1_3", 1, 3),
    ("LAG_4_8", 4, 8),
    ("LAG_9_20", 9, 20),
    ("LAG_21_60", 21, 60),
)

# §9.2 Proposed first-round discovery budget (gated by budget audit)
PROPOSED_STAGE_F_BUDGET: Dict[str, int] = {
    "F1": 40,
    "F2": 60,
    "F3": 40,
    "F4": 50,
    "F5": 50,
}
PROPOSED_STAGE_F_TOTAL: int = 240

# Frozen 6 active D10 symbols in 2016-2017 & 5 forbidden transfer symbols
ACTIVE_D10_SYMBOLS_1617: Tuple[str, ...] = (
    "CZCE.OI",
    "DCE.jm",
    "DCE.p",
    "SHFE.ni",
    "SHFE.ru",
    "SHFE.sn",
)
UNLISTED_D10_SYMBOLS_1617: Tuple[str, ...] = (
    "CZCE.SA",
    "DCE.lh",
    "INE.sc",
    "SHFE.sp",
)
FORBIDDEN_TRANSFER_SYMBOLS_5: Tuple[str, ...] = (
    "CZCE.MA",
    "DCE.m",
    "DCE.pp",
    "SHFE.cu",
    "SHFE.rb",
)

# Protected upstream baselines (read-only verification, §15.4)
PROTECTED_BASELINES: Dict[str, str] = {
    "runs/evolution_ledger.jsonl": "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429",
    "NOW.md": "6316a95e067dab3c03e025b42a4411d529b071aca5c1d12fc0664a57763e08ce",
    "quant_lib/diagnostics/triage_samples_pool.json": "2fea232ea5f939d119e8d65b9570f30e80fb2d9e62dbb99860b723c7203ba85f",
}

# Approved read-only upstream relative paths (§1.1)
ATLAS_PRIV_REL = Path("work/evo_d13_natural_wave_atlas_1617_v1/private_local")
ATLAS_EV_REL = Path("work/evo_d13_natural_wave_atlas_1617_v1/evidence")
COMBO_PRIV_REL = Path("work/evo_d13_l_combo_movie_scan_1617_v1/private_local")
COMBO_EV_REL = Path("work/evo_d13_l_combo_movie_scan_1617_v1/evidence")
CORE_PRIV_REL = Path("work/evo_d13_fsm_core_s_blind_v1/private_local")
EXT_CONTRACT_REL = Path("work/evo_d13_fsm_ext_blind_v1/contract")
LIFECYCLE_EV_REL = Path("work/evo_d13_l_lifecycle_pre20_v1/evidence")
EARLY_IGN_REL = Path("work/evo_d13_l_early_ignition_probe_1617_v1")
FLARE_EV_REL = Path("work/evo_d13_l_flare_funnel_1617_v1/evidence")
GPU_FLARE_EV_REL = Path("work/evo_d13_l_gpu_flare_movie_1617_v1/evidence")

# Fixed deterministic seeds for Stage B random-path control (independent of upstream atlas seeds)
STAGE_B_RANDOM_SEEDS: Tuple[int, ...] = (20261211, 20261212, 20261213, 20261214, 20261215)

# ME codes (frozen from COMBO / CORE)
ME_UNKNOWN = -1
ME_SPIKY_TINY = 0
ME_MODERATE = 1
ME_CLEAN = 2


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def append_jsonl(path: Path, obj: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, sort_keys=True, ensure_ascii=False) + "\n")


def safe_round(v: float | None, ndigits: int = 6) -> float | None:
    if v is None:
        return None
    fv = float(v)
    if math.isnan(fv) or math.isinf(fv):
        return None
    return round(fv, ndigits)
