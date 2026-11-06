"""Room X1 helpers for exploration / recognition (not imported by score.py).
Background = trend bars that have already run with s (definition below), never within 10 bars of any exit sample."""
import sys
from pathlib import Path
import numpy as np

ROOM = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOM.parents[1]))
import kit  # noqa: E402
from score import lag, rmax  # noqa: E402,F401

SEED = 20261104
MAX_PER = 3000
RUN_MIN = 2.0   # "已经顺着 s 走了一段": best favourable extreme of last 10 bars is >= 2u beyond close 20 bars ago


def ran_already(d, s):
    """Bars <= t only. s*(favourable extreme over t-9..t - C[t-20]) / u[t] >= RUN_MIN."""
    fav = d["H"] if s > 0 else d["L"]
    ext = s * rmax(s * fav, 10)
    with np.errstate(invalid="ignore"):
        return s * (ext - lag(d["C"], 20)) / d["u"] >= RUN_MIN


def background_mask(d, s, sample_idx):
    m = kit.in_trend(d, s) & ran_already(d, s)
    m[:200] = False
    for i in sample_idx:
        m[max(0, i - 10): i + 11] = False
    return m


def sample_index_map():
    """{(contract_id, tf): [bar idx of every exit sample (both studies, both directions)]}"""
    out = {}
    for r in kit.exit_samples():
        d = kit.load(r["contract_id"], r["tf"])
        out.setdefault((r["contract_id"], r["tf"]), []).append(kit.bar_index(d, r["t"]))
    return out


def background(feat_fn, tfs, max_per=MAX_PER):
    """{group: {feature: np.array}} plus '_meta' list of (cid, tf, s, idx) per group."""
    smap = sample_index_map()
    rng = np.random.default_rng(SEED)
    out = {}
    for cid, tf in kit.datasets(tfs=set(tfs)):
        d = kit.load(cid, tf)
        if d["n"] < 300:
            continue
        g = kit.tf_group(tf)
        for s in (1, -1):
            m = background_mask(d, s, smap.get((cid, tf), []))
            idx = np.flatnonzero(m)
            if len(idx) == 0:
                continue
            if len(idx) > max_per:
                idx = np.sort(rng.choice(idx, max_per, replace=False))
            f = feat_fn(d, s)
            bucket = out.setdefault(g, {"_meta": []})
            for k, v in f.items():
                bucket.setdefault(k, []).append(v[idx])
            bucket["_meta"] += [(cid, tf, s, int(i)) for i in idx]
    for g, b in out.items():
        for k in list(b):
            if k != "_meta":
                b[k] = np.concatenate(b[k])
    return out
