"""Frozen configuration, constants, and hashing helpers for D13-NATURAL-WAVE-ATLAS-1617-01."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Tuple

WORK_ORDER = "D13-NATURAL-WAVE-ATLAS-1617-01"
VERSION = "V1.0"
MODE = "DESCRIPTIVE_DISCOVERY"
BRANCH = "codex/stop-r2p1-closure-archive"
PARENT_COMMIT = "faf5b52e405d1a445818ac98331ab7592252435b"
BASELINE_ANCESTOR = "1e6bb6c5"
WORK_REL_DIR = "work/evo_d13_natural_wave_atlas_1617_v1/"

START_TS = 1451606400   # 2016-01-01 00:00:00 UTC (inclusive)
CUTOFF_TS = 1514764800  # 2018-01-01 00:00:00 UTC (exclusive hard lock)
CST_OFFSET_S = 28800

TIMEFRAMES: Tuple[str, ...] = ("5m", "15m", "30m", "60m")
TF_SECONDS: Dict[str, int] = {"5m": 300, "15m": 900, "30m": 1800, "60m": 3600}

# Frozen 4 observation scales (§3.2): label -> (theta_float, theta_2x_int)
SCALES: Tuple[Tuple[str, float, int], ...] = (
    ("W1-S", 0.5, 1),
    ("W1-M", 1.0, 2),
    ("W1-L", 2.0, 4),
    ("W1-XL", 4.0, 8),
)
SCALE_NAMES: Tuple[str, ...] = tuple(s[0] for s in SCALES)
SCALE_THETA_MAP: Dict[str, float] = {name: th for name, th, _ in SCALES}
SCALE_THETA2X_MAP: Dict[str, int] = {name: th2 for name, _, th2 in SCALES}
PARENT_SCALE_MAP: Dict[str, str | None] = {
    "W1-S": "W1-M",
    "W1-M": "W1-L",
    "W1-L": "W1-XL",
    "W1-XL": None,
}
CHILD_SCALE_MAP: Dict[str, str | None] = {
    "W1-S": None,
    "W1-M": "W1-S",
    "W1-L": "W1-M",
    "W1-XL": "W1-L",
}

# Frozen benchmark windows & amplitude tiers (§6.1, §8.3)
BENCH_WINDOWS: Tuple[int, ...] = (8, 16, 32, 64, 128, 256)
BENCH_AMP_TIERS: Tuple[float, ...] = (4.0, 8.0, 16.0)
AMP_BUCKETS: Tuple[Tuple[str, float, float], ...] = (
    ("<2_ATR", 0.0, 2.0),
    ("2_4_ATR", 2.0, 4.0),
    ("4_8_ATR", 4.0, 8.0),
    ("8_16_ATR", 8.0, 16.0),
    (">=16_ATR", 16.0, float("inf")),
)
DUR_BUCKETS: Tuple[Tuple[str, int, int], ...] = (
    ("1_4_BARS", 1, 4),
    ("5_15_BARS", 5, 15),
    ("16_48_BARS", 16, 48),
    ("49_128_BARS", 49, 128),
    (">=129_BARS", 129, 10**9),
)

# Frozen engineering coverage goal (§8.3) - never altered post-hoc
RECALL_COV_MIN = 0.80
RECALL_IOU_MIN = 0.50
RECALL_ADV_RET_MIN = 0.70
RECALL_TARGET_RATE = 0.80

# Frozen clustering grid & descriptive stability reference (§7.2, §8.5)
CLUSTER_K_GRID: Tuple[int, ...] = (3, 4, 5, 6, 8, 10, 12)
STABILITY_ARI_MIN = 0.70
STABILITY_SUPPORT_MIN = 100
STABILITY_SYM_MIN = 4
STABILITY_YEAR_MIN = 20
STABILITY_SILHOUETTE_MIN = 0.25
STABILITY_CROSS_YEAR_ARI_MIN = 0.50
STABILITY_LOSO_ARI_MIN = 0.60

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

# Protected upstream baselines (read-only verification)
PROTECTED_BASELINES: Dict[str, str] = {
    "runs/evolution_ledger.jsonl": "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429",
    "NOW.md": "6316a95e067dab3c03e025b42a4411d529b071aca5c1d12fc0664a57763e08ce",
    "quant_lib/diagnostics/triage_samples_pool.json": "2fea232ea5f939d119e8d65b9570f30e80fb2d9e62dbb99860b723c7203ba85f",
}

# Approved read-only upstream 2016-2017 source directories (§1.1)
COMBO_PRIV_REL = Path("work/evo_d13_l_combo_movie_scan_1617_v1/private_local")
CORE_PRIV_REL = Path("work/evo_d13_fsm_core_s_blind_v1/private_local")

# Random seeds (strictly fixed & deterministic)
RANDOM_CONTROL_SEEDS: Tuple[int, ...] = (20261201, 20261202, 20261203, 20261204, 20261205)
CLUSTER_BASE_SEED = 20261222
REPLAY_SAMPLE_SEED = 20261222

# Legacy R2_H64_WIDE constants (§9)
R2_H_MAX = 64
R2_MFE_MIN = 3.5
R2_NET_MIN = 2.5
R2_MAE_MAX = 2.2
R2_REFRACTORY_GAP = 12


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
