"""Round 2 exploration, ODD half only. Adds: depth-adaptive lid (teacher clue) with flat-price projection,
and a conditional-AUC diagnostic (AUC inside body-quantile bins) to see if a kinematic score adds info beyond the K body."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import build, collect, auc_table, show, kit  # noqa: E402
from explore import lag, roll_min, roll_max, base, f_baselines, f_locked, P4  # noqa: E402

LADDER = (3, 5, 10, 20, 35, 60)


def f_lid_proj(d, s, L=20, h=2, eps=0.05):
    """Depth-adaptive lid. Pullback window = bars since the trend-side swing extreme within the last L bars.
    pierce_q = how far the counter-trend extreme pierced MA_q (u). The lid for a pierce of MA_q is the next faster MA p.
    Lid weight W_p = pierce of q(p) (+ base 0.1 for MA3 so shallow pullbacks still count).
    Lid recovery rho_p = tanh(projected v_p(t+h) / (|min v_p over pullback| + eps)).  Score = sum W rho / sum W."""
    u, C, v = base(d, s)
    n = d["n"]
    X = s * C
    ext = s * (d["H"] if s > 0 else d["L"])   # trend-side extreme
    anti = s * (d["L"] if s > 0 else d["H"])  # counter-trend extreme (signed: lower = deeper)
    # bars since the trend-side extreme in last L bars (argmax of ext over window)
    stack = np.vstack([lag(ext, k) for k in range(L)])
    stack = np.where(np.isnan(stack), -np.inf, stack)
    age = np.argmax(stack, axis=0)  # 0 = this bar is the extreme
    out = np.full(n, np.nan)
    pier = {}
    vmin = {}
    for q in LADDER:
        mq = s * d["ma"][q]
        diff = (mq - anti) / u  # >0: bar pierced through MA_q against trend
        st = np.vstack([lag(diff, k) for k in range(L)])
        mask = np.arange(L)[:, None] <= age[None, :]
        st = np.where(mask & ~np.isnan(st), st, -np.inf)
        pier[q] = np.clip(st.max(axis=0), 0, None)
        vq = np.vstack([lag(v[q], k) for k in range(L)])
        vq = np.where(mask & ~np.isnan(vq), vq, np.inf)
        vmin[q] = np.minimum(vq.min(axis=0), 0)
    num = np.zeros(n); den = np.zeros(n)
    for a, p in enumerate(LADDER[:-1]):
        q = LADDER[a + 1]
        W = pier[q] + (0.1 if p == 3 else 0.0)
        vh = s * (C - lag(C, p - h)) / (p * u)
        rho = np.tanh(vh / (np.abs(vmin[p]) + eps))
        ok = ~np.isnan(rho)
        num += np.where(ok, W * rho, 0); den += np.where(ok, W, 0)
    out = num / np.where(den > 0, den, np.nan)
    return {"K_lidproj": out}


def allf(d, s):
    o = {}
    o.update(f_baselines(d, s)); o.update(f_locked(d, s)); o.update(f_lid_proj(d, s))
    return o


def cond_auc(pos, neg, ref="B_body", nb=5):
    """AUC of each score inside quantile bins of `ref` (bins from background), averaged with sample weights."""
    ref_pos = np.array([v for _, v in pos[ref]])
    ref_neg = np.concatenate(list(neg[ref].values()))
    edges = np.nanquantile(ref_neg, np.linspace(0, 1, nb + 1)); edges[0] = -np.inf; edges[-1] = np.inf
    # align: neg arrays concatenated in the same group order for every name (dict insertion order is identical)
    bp = np.digitize(ref_pos, edges[1:-1]); bn = np.digitize(ref_neg, edges[1:-1])
    res = {}
    for nm in pos:
        xp = np.array([v for _, v in pos[nm]]); xn = np.concatenate(list(neg[nm].values()))
        acc = 0; wt = 0
        for b in range(nb):
            a = kit.auc(xp[bp == b], xn[bn == b])
            if not np.isnan(a):
                acc += a * (bp == b).sum(); wt += (bp == b).sum()
        res[nm] = round(acc / wt, 3) if wt else None
    return res


if __name__ == "__main__":
    samples, bg = build()
    odd = [r for r in samples if r["half"] == "odd"]
    for w in (0, 3):
        pos, neg, _ = collect(allf, odd, bg, w=w)
        print(f"--- window +-{w}, ODD half")
        show(auc_table(pos, neg))
        print("AUC within body quintiles:", cond_auc(pos, neg))
        for st in ("0012", "0010"):
            nbv = {nm: np.concatenate(list(neg[nm].values())) for nm in pos}
            print(st, {nm: round(kit.auc([v for r, v in pos[nm] if r["study"] == st], nbv[nm]), 3) for nm in pos})
