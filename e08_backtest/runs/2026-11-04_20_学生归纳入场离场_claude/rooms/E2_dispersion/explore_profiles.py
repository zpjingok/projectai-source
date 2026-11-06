"""Step-1 descriptive look (ODD samples only for design): how do dispersion quantities evolve over the
40 bars BEFORE the drawn bar, vs trend background? Only offsets <= 0 are looked at. No outcomes."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as cm  # noqa: E402
kit = cm.kit

OFFS = list(range(-40, 1))


def raw(d, s):
    m = d["ma"]; u = d["u"]
    sh = np.vstack([m[p] for p in (5, 10, 20)]).mean(0)
    lg = np.vstack([m[p] for p in (35, 50, 60)]).mean(0)
    F = s * (sh - lg) / u
    Dsh = np.vstack([m[p] for p in (3, 5, 10, 20)]).std(0) / u
    Dall = np.vstack([m[p] for p in (5, 10, 20, 35, 60)]).std(0) / u
    g20 = s * (d["C"] - m[20]) / u
    P = (3, 5, 10, 20, 35, 60)
    V = np.vstack([s * m[p] for p in P])          # higher = more trend-side
    rk = V.argsort(0).argsort(0).astype(float)    # 0 = lowest
    ideal = np.arange(len(P))[::-1].astype(float)  # short MA should rank highest
    order = np.array([np.corrcoef(rk[:, j], ideal)[0, 1] if not np.isnan(V[:, j]).any() else np.nan
                      for j in range(V.shape[1])])
    return dict(F=F, Dsh=Dsh, Dall=Dall, g20=g20, order=order)


def main():
    prof = {}
    for c, tf, rs in cm.build_units():
        d = kit.load(c, tf)
        n = d["n"]
        for s in sorted(set(r["s"] for r in rs)):
            q = raw(d, s)
            tr = kit.in_trend(d, s); tr[:200] = False
            cand = np.flatnonzero(tr)
            rng = np.random.default_rng(cm.hash_str(f"{c}|{tf}|{s}") % (2**32))
            if len(cand) > 500:
                cand = rng.choice(cand, 500, replace=False)
            for kind, idxs, grp in [("pos", [kit.bar_index(d, r["t"]) for r in rs if r["s"] == s and cm.parity(r["id"]) == "odd"], None),
                                    ("bg", list(cand), None)]:
                for i in idxs:
                    if i < 45:
                        continue
                    g = kit.tf_group(tf)
                    for k, v in q.items():
                        prof.setdefault((kind, g, k), []).append([v[i + o] for o in OFFS])
    out = {}
    for (kind, g, k), arr in sorted(prof.items()):
        a = np.array(arr, float)
        out[f"{kind}|{g}|{k}"] = [round(float(np.nanmedian(a[:, j])), 2) for j in range(len(OFFS))]
    keys = sorted(set(k.split("|", 1)[1] for k in out))
    for k in keys:
        print(k)
        for kind in ("pos", "bg"):
            v = out.get(f"{kind}|{k}")
            if v:
                print(f"  {kind:3s}", " ".join(f"{x:5.2f}" for x in v[::4]), "| last4", v[-4:])
    Path(__file__).with_name("explore_profiles.json").write_text(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
