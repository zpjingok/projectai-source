"""Round 4 (ODD only, offset 0): scales of components on BACKGROUND (to set tanh scales, no outcomes),
incremental info vs the K-only baseline (body) via body-stratified AUC, and per-study split.
One new combo: T14 story = tanh(Y/1) + tanh(rho/1) + tanh(acc/0.25) (scales from bg IQR, rounded)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as cm  # noqa: E402
import trials as tr  # noqa: E402
import trials_r3 as r3  # noqa: E402
kit = cm.kit


def q(d, s):
    b = tr.base(d, s)
    c3 = r3.cand3(d, s)
    Y = b["order"] - tr.rmin(b["order"], 40)
    out = {"body": s * (d["C"] - d["O"]) / d["u"], "acc": c3["T09_S_acc"], "rho": c3["T11_long_gap_retention"], "Y": Y}
    out["T14_story"] = np.tanh(Y) + np.tanh(out["rho"]) + np.tanh(out["acc"] / 0.25)
    return out


def strat_auc(rows, nm, key="body", nb=5):
    """AUC of nm within quintiles of `key` (bins from bg), averaged weighted by pos count."""
    bgk = np.array([r["vals"][key] for r in rows if r["kind"] == "bg"])
    edges = np.nanquantile(bgk, np.linspace(0, 1, nb + 1)[1:-1])
    tot, w = 0.0, 0
    for b in range(nb):
        def inb(r):
            return np.searchsorted(edges, r["vals"][key]) == b
        pos = [r["vals"][nm] for r in rows if r["kind"] == "pos" and r["parity"] == "odd" and inb(r)]
        neg = [r["vals"][nm] for r in rows if r["kind"] == "bg" and inb(r)]
        a = kit.auc(pos, neg)
        if not np.isnan(a) and len(pos) >= 5:
            tot += a * len(pos); w += len(pos)
    return tot / w if w else np.nan


if __name__ == "__main__":
    rows = cm.collect(q, 0, 0)
    for nm in ("acc", "rho", "Y", "body", "T14_story"):
        bg = np.array([r["vals"][nm] for r in rows if r["kind"] == "bg"], float)
        print(nm, "bg q10/25/50/75/90:", np.round(np.nanquantile(bg, [.1, .25, .5, .75, .9]), 3))
    for nm in ("acc", "rho", "Y", "T14_story", "body"):
        t = cm.auc_table(rows, nm)
        print(f"{nm:10s} odd AUC", {g: t[g]["odd"] for g in t}, " body-stratified:", round(strat_auc(rows, nm), 3))
        for st in ("0012", "0010"):
            sub = [r for r in rows if r["kind"] == "bg" or r["study"] == st]
            print("    ", st, cm.auc_table(sub, nm)["ALL"]["odd"])
    pos = [r for r in rows if r["kind"] == "pos" and r["parity"] == "odd"]
    X = np.array([[r["vals"][k] for k in ("body", "acc", "rho", "Y")] for r in rows if r["kind"] == "bg"], float)
    X = X[~np.isnan(X).any(1)]
    print("bg corr body/acc/rho/Y:\n", np.round(np.corrcoef(X.T), 2))
