"""E3_kbar shared helpers: samples + matched trend background. Uses bars <= t only (no forward helper)."""
from __future__ import annotations

import sys
from collections import defaultdict

import numpy as np

KIT = "/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude"
sys.path.insert(0, KIT)
import kit  # noqa: E402

WIN = 3          # teacher rule 7: +-3 bar window, same for samples and background
AVOID = 10       # background avoids +-10 bars of any sample
CAP = 3000       # background bars per dataset per direction
SEED = 20261104


def half(sample_id: str) -> str:
    return "odd" if int(sample_id[-1]) % 2 else "even"


def sample_table():
    """Entry samples that align to bars. Returns list of dicts with idx."""
    out = []
    for r in kit.entry_samples():
        try:
            d = kit.load(r["contract_id"], r["tf"])
        except Exception:
            continue
        i = kit.bar_index(d, r["t"])
        if i < 0 or i >= d["n"]:
            continue
        out.append(dict(r, idx=i, half=half(r["id"])))
    return out


def background(samples):
    """{(cid, tf, s): idx array}. Same dataset, same direction, in_trend, avoid +-AVOID of ANY sample on that dataset."""
    rng = np.random.default_rng(SEED)
    by_ds = defaultdict(list)
    for r in samples:
        by_ds[(r["contract_id"], r["tf"])].append(r)
    out = {}
    for (cid, tf), rs in sorted(by_ds.items()):
        d = kit.load(cid, tf)
        ban = np.zeros(d["n"], bool)
        for r in rs:
            ban[max(0, r["idx"] - AVOID): r["idx"] + AVOID + 1] = True
        for s in sorted(set(r["s"] for r in rs)):
            ok = kit.in_trend(d, s) & ~ban & ~np.isnan(d["u"])
            ok[:200] = False                      # warm-up (MA168 etc.)
            ok[d["n"] - WIN:] = False             # need the +-3 window inside the data
            idx = np.flatnonzero(ok)
            if len(idx) > CAP:
                idx = np.sort(rng.choice(idx, CAP, replace=False))
            out[(cid, tf, s)] = idx
    return out


def window_max(x: np.ndarray, idx: np.ndarray, lo=-WIN, hi=WIN) -> np.ndarray:
    """max over x[i+lo .. i+hi] (NaN-aware) for each i in idx."""
    n = len(x)
    cols = []
    for k in range(lo, hi + 1):
        j = np.clip(idx + k, 0, n - 1)
        cols.append(x[j])
    with np.errstate(all="ignore"):
        m = np.nanmax(np.vstack(cols), axis=0) if cols else np.full(len(idx), np.nan)
    return m
