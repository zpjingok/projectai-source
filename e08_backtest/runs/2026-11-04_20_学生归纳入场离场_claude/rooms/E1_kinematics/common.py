"""E1_kinematics shared harness: sample alignment, trend background, +-3 window max, AUC by group / half.
No forward-looking helpers. Only reads bars <= t for each score value (score functions are responsible)."""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOM = Path(__file__).resolve().parent
KIT = ROOM.parents[1]
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(ROOM))
import kit  # noqa: E402

WIN = 3          # +-3 bar window (teacher rule 7)
AVOID = 10       # background avoids +-10 bars around any sample
BG_MAX = 3000    # per dataset per direction
SEED = 20261104


def half(sid: str) -> str:
    return "odd" if int(sid[-1]) % 2 == 1 else "even"


def build():
    """Return (samples, bg) where
    samples: list of dict(row..., i)  -- aligned entry samples (i = bar index of judgment time)
    bg: dict[(cid, tf, s)] -> np.ndarray of background bar indices."""
    S = kit.entry_samples()
    by_ds = defaultdict(list)
    out = []
    for r in S:
        try:
            d = kit.load(r["contract_id"], r["tf"])
        except Exception as e:  # noqa: BLE001
            print("load fail", r["contract_id"], r["tf"], e)
            continue
        i = kit.bar_index(d, r["t"])
        if i < 0 or i >= d["n"]:
            continue
        r = dict(r, i=i, half=half(r["id"]))
        out.append(r)
        by_ds[(r["contract_id"], r["tf"])].append(i)
    rng = np.random.default_rng(SEED)
    bg = {}
    for (cid, tf), idx in sorted(by_ds.items()):
        d = kit.load(cid, tf)
        n = d["n"]
        ban = np.zeros(n, bool)
        for i in idx:
            ban[max(0, i - AVOID):min(n, i + AVOID + 1)] = True
        ban[:200] = True  # warm-up (MA168 etc.)
        ban[n - WIN:] = True
        for s in (1, -1):
            ok = np.where(kit.in_trend(d, s) & ~ban)[0]
            if len(ok) > BG_MAX:
                ok = np.sort(rng.choice(ok, BG_MAX, replace=False))
            bg[(cid, tf, s)] = ok
    return out, bg


def winmax(x: np.ndarray, i: np.ndarray, w: int = WIN) -> np.ndarray:
    """max over [i-w, i+w] ignoring NaN (NaN if all NaN)."""
    n = len(x)
    cols = []
    for k in range(-w, w + 1):
        j = np.clip(i + k, 0, n - 1)
        cols.append(x[j])
    M = np.vstack(cols)
    with np.errstate(all="ignore"):
        allnan = np.all(np.isnan(M), axis=0)
        v = np.nanmax(np.where(np.isnan(M), -np.inf, M), axis=0)
    v[allnan] = np.nan
    return v


def collect(score_fn, samples, bg, w: int = WIN):
    """Evaluate score_fn(d, s)->{name: arr} once per (dataset, s); return
    pos[name] = list of (row, value), neg[name][group] = array."""
    keys = sorted({(r["contract_id"], r["tf"], r["s"]) for r in samples} | set(bg.keys()))
    pos = defaultdict(list)
    neg = defaultdict(lambda: defaultdict(list))
    negidx = defaultdict(lambda: defaultdict(list))
    srows = defaultdict(list)
    for r in samples:
        srows[(r["contract_id"], r["tf"], r["s"])].append(r)
    for (cid, tf, s) in keys:
        d = kit.load(cid, tf)
        sc = score_fn(d, s)
        g = kit.tf_group(tf)
        rows = srows.get((cid, tf, s), [])
        for name, arr in sc.items():
            if rows:
                vals = winmax(arr, np.array([r["i"] for r in rows]), w)
                for r, v in zip(rows, vals):
                    pos[name].append((r, float(v)))
            bi = bg.get((cid, tf, s))
            if bi is not None and len(bi):
                neg[name][g].append(winmax(arr, bi, w))
                negidx[name][g].append((cid, tf, s, bi))
    negc = {nm: {g: np.concatenate(v) for g, v in gg.items()} for nm, gg in neg.items()}
    return pos, negc, negidx


def auc_table(pos, neg):
    """{name: {group: {odd, even, all, n_odd, n_even}}} vs trend background of the same group."""
    out = {}
    for name in pos:
        t = {}
        for g in kit.GROUPS + ["ALL"]:
            nb = np.concatenate(list(neg[name].values())) if g == "ALL" else neg[name].get(g, np.array([]))
            row = {}
            for h in ("odd", "even", "all"):
                pv = [v for r, v in pos[name] if (g == "ALL" or r["group"] == g) and (h == "all" or r["half"] == h)]
                row[h] = round(kit.auc(pv, nb), 3) if len(pv) and len(nb) else None
                row["n_" + h] = len(pv)
            row["n_bg"] = int(len(nb))
            t[g] = row
        out[name] = t
    return out


def show(tab, halves=("odd",)):
    for name, t in tab.items():
        cells = []
        for g in kit.GROUPS + ["ALL"]:
            cells.append(f"{g}:" + "/".join(str(t[g][h]) for h in halves) + f"(n{t[g]['n_' + halves[0]]})")
        print(f"{name:28s} " + "  ".join(cells))
