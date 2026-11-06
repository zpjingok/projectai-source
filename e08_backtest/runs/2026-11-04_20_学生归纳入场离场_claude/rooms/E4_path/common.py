"""E4_path shared helpers: sample/background selection (no forward data anywhere)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT))
import kit  # noqa: E402

SEED = 20261104
BG_MAX = 3000
WIN = 3  # +-3 bar max window (teacher rule 7), same for samples and background


def parity(sid: str) -> str:
    return "odd" if int(sid[-1]) % 2 else "even"


def windowed_max(x: np.ndarray, idx: np.ndarray, w: int = WIN) -> np.ndarray:
    """max over [i-w, i+w] of x (NaN-ignoring). Used identically for samples and background."""
    n = len(x)
    out = np.full(len(idx), np.nan)
    for k, i in enumerate(idx):
        seg = x[max(0, i - w): min(n, i + w + 1)]
        seg = seg[~np.isnan(seg)]
        if len(seg):
            out[k] = seg.max()
    return out


def sample_groups():
    """{(contract_id, tf): [sample rows with bar index i]}"""
    out = {}
    for sm in kit.entry_samples():
        out.setdefault((sm["contract_id"], sm["tf"]), []).append(sm)
    return out


def background_idx(d: dict, s: int, sample_idx: list[int], rng) -> np.ndarray:
    """In-trend bars of direction s, >=10 bars from any sample in this dataset, warm-up >= 170, max 3000."""
    ok = kit.in_trend(d, s).copy()
    ok[:170] = False
    ok[-WIN:] = False
    for i in sample_idx:
        ok[max(0, i - 10): i + 11] = False
    cand = np.flatnonzero(ok)
    if len(cand) > BG_MAX:
        cand = np.sort(rng.choice(cand, BG_MAX, replace=False))
    return cand
