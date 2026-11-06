"""Design trials on ODD samples only (even half is not printed here). Every variant tried is listed in
TRIALS and logged to trials.json, so the total count of tried combos is auditable (cap 20)."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as cm  # noqa: E402
kit = cm.kit


def lag(x, k):
    return np.r_[np.full(k, np.nan), x[:-k]] if k > 0 else x


def rmin(x, w):
    out = np.full(len(x), np.nan)
    for j in range(w - 1, len(x)):
        seg = x[j - w + 1:j + 1]
        if not np.all(np.isnan(seg)):
            out[j] = np.nanmin(seg)
    return out


def rmax(x, w):
    return -rmin(-x, w)


def base(d, s):
    m = d["ma"]; u = d["u"]
    sh = np.vstack([m[p] for p in (5, 10, 20)]).mean(0)
    lg = np.vstack([m[p] for p in (35, 50, 60)]).mean(0)
    F = s * (sh - lg) / u
    Dsh = np.vstack([m[p] for p in (3, 5, 10, 20)]).std(0) / u
    P = (3, 5, 10, 20, 35, 60)
    V = np.vstack([s * m[p] for p in P])
    rk = V.argsort(0).argsort(0).astype(float)
    ideal = np.arange(len(P))[::-1].astype(float)
    rk_c = rk - rk.mean(0); id_c = ideal - ideal.mean()
    order = (rk_c * id_c[:, None]).sum(0) / np.sqrt((rk_c ** 2).sum(0) * (id_c ** 2).sum())
    order[np.isnan(V).any(0)] = np.nan
    S = s * (m[3] - m[20]) / u
    return dict(F=F, Dsh=Dsh, order=order, S=S)


def time_pullback(d, s, L=20, P=20, c=0.5):
    """tau = (A - R)/(|A| + R + c): A = MA_P advance in s-direction since the swing extreme,
    R = price retrace (s-signed, from extreme close to worst close since), both / u[t]."""
    n = d["n"]; C = s * d["C"]; M = s * d["ma"][P]; u = d["u"]
    out = np.full(n, np.nan)
    for t in range(L, n):
        seg = C[t - L:t]               # bars t-L .. t-1 (pre-decision pullback)
        if np.isnan(seg).any() or np.isnan(M[t]) or np.isnan(u[t]):
            continue
        k = t - L + int(np.argmax(seg))
        R = (C[k] - np.min(C[k:t + 1])) / u[t]
        A = (M[t] - M[k]) / u[t]
        out[t] = (A - R) / (abs(A) + R + c)
    return out


def cand(d, s):
    b = base(d, s)
    F, order, S, Dsh = b["F"], b["order"], b["S"], b["Dsh"]
    out = {}
    out["T01_F_now"] = F
    out["T02_fanbirth_F40"] = F - rmin(F, 40)
    out["T03_fanbirth_order40"] = order - rmin(order, 40)
    out["T04_tp_L20_MA20"] = time_pullback(d, s, 20, 20, 0.5)
    out["T05_tp_L10_MA10"] = time_pullback(d, s, 10, 10, 0.5)
    out["T06_Svel2"] = S - lag(S, 2)
    drop = rmax(lag(S, 1), 15) - rmin(S, 15)
    out["T07_Svee15"] = np.fmin(drop, S - rmin(S, 15))
    out["T08_long_minus_short_disp"] = F - 2 * Dsh   # long gap open while short fan glued
    return out


TRIALS = ["T01_F_now", "T02_fanbirth_F40", "T03_fanbirth_order40", "T04_tp_L20_MA20", "T05_tp_L10_MA10",
          "T06_Svel2", "T07_Svee15", "T08_long_minus_short_disp"]


def main(fn=cand, tag="round1", lo=-3, hi=3):
    rows = cm.collect(fn, lo, hi)
    names = list(rows[0]["vals"].keys())
    res = {}
    for nm in names:
        t = cm.auc_table(rows, nm)
        res[nm] = {g: {"odd": v["odd"], "n_odd": v["n_odd"], "n_bg": v["n_bg"]} for g, v in t.items()}
        print(f"{nm:28s}", "  ".join(f"{g}:{v['odd']:.3f}" for g, v in t.items()))
    p = Path(__file__).with_name("trials.json")
    log = json.loads(p.read_text()) if p.exists() else {}
    log[tag] = res
    p.write_text(json.dumps(log, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
