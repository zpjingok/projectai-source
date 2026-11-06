"""E2_dispersion classroom helpers: samples + trend background, +-3 bar max, per-group AUC.
Only bars <= t are used by scores; this file never computes anything after an entry bar
except the teacher-allowed +-3 window max (applied identically to samples and background)."""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT))
import kit  # noqa: E402

SEED = 20
MAX_BG = 3000
EXCL = 10
WIN = 3


def parity(sid: str) -> str:
    return "odd" if int(sid[-1]) % 2 else "even"


def build_units():
    """Group samples by dataset; return list of (contract, tf, samples)."""
    by = defaultdict(list)
    for r in kit.entry_samples():
        by[(r["contract_id"], r["tf"])].append(r)
    return [(c, tf, rs) for (c, tf), rs in sorted(by.items())]


def win_max(x, i, lo=-WIN, hi=WIN):
    a, b = max(0, i + lo), min(len(x), i + hi + 1)
    seg = x[a:b]
    if seg.size == 0 or np.all(np.isnan(seg)):
        return np.nan
    return float(np.nanmax(seg))


def collect(score_fn, lo=-WIN, hi=WIN):
    """Returns rows for samples and background: dict(kind, group, tf, contract, s, i, T, id, parity, study, vals{})."""
    rows = []
    for c, tf, rs in build_units():
        d = kit.load(c, tf)
        n = d["n"]
        idx = {(r["study"], r["id"]): kit.bar_index(d, r["t"]) for r in rs}  # ids repeat across studies
        near = np.zeros(n, bool)
        for i in idx.values():
            if i >= 0:
                near[max(0, i - EXCL):min(n, i + EXCL + 1)] = True
        dirs = sorted(set(r["s"] for r in rs))
        cache = {s: score_fn(d, s) for s in dirs}
        for r in rs:
            i = idx[(r["study"], r["id"])]
            if i < 0:
                continue
            sc = cache[r["s"]]
            rows.append(dict(kind="pos", group=r["group"], tf=tf, contract=c, s=r["s"], i=i, T=int(d["T"][i]),
                             id=r["id"], study=r["study"], parity=parity(r["id"]),
                             vals={k: win_max(v, i, lo, hi) for k, v in sc.items()}))
        for s in dirs:
            tr = kit.in_trend(d, s) & ~near
            tr[:200] = False
            cand = np.flatnonzero(tr)
            rng = np.random.default_rng(hash_str(f"{c}|{tf}|{s}") % (2**32))
            if len(cand) > MAX_BG:
                cand = np.sort(rng.choice(cand, MAX_BG, replace=False))
            sc = cache[s]
            for i in cand:
                rows.append(dict(kind="bg", group=kit.tf_group(tf), tf=tf, contract=c, s=s, i=int(i),
                                 T=int(d["T"][i]), id="", study="", parity="",
                                 vals={k: win_max(v, int(i), lo, hi) for k, v in sc.items()}))
    return rows


def hash_str(x: str) -> int:
    h = SEED
    for ch in x.encode():
        h = (h * 131 + ch) % (2**61 - 1)
    return h


def auc_table(rows, name, groups=None):
    groups = groups or kit.GROUPS
    out = {}
    for g in groups + ["ALL"]:
        bg = [r["vals"][name] for r in rows if r["kind"] == "bg" and (g == "ALL" or r["group"] == g)]
        res = {}
        for p in ("odd", "even"):
            pos = [r["vals"][name] for r in rows if r["kind"] == "pos" and r["parity"] == p and (g == "ALL" or r["group"] == g)]
            res[p] = round(kit.auc(pos, bg), 3)
            res[f"n_{p}"] = int(np.sum(~np.isnan(np.asarray(pos, float))))
        res["n_bg"] = int(np.sum(~np.isnan(np.asarray(bg, float))))
        out[g] = res
    return out
