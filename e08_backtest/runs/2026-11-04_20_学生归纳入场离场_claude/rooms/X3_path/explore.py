"""X3_path step-1 exploration: path descriptors at ZPJ's exit bars vs trend background.
Bars <= t only. No forward data. Odd-id samples = design half; even = check half.
Run: cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B <this file>
"""
import sys, json
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1])); sys.path.insert(0, str(HERE))
import numpy as np
import kit

W = 3  # +-3 bar window max (rule 7)


def roll_max(x, w):
    n = len(x); out = np.full(n, np.nan)
    for k in range(w - 1, n):
        out[k] = np.nanmax(x[k - w + 1:k + 1])
    return out


def lag(x, k):
    return np.r_[np.full(k, np.nan), x[:-k]] if k > 0 else x


def pivots(d, s, k=2):
    """Most recent confirmed pullback extreme (s=+1: swing low; s=-1: swing high), causal.
    Pivot at j confirmed at j+k. Returns P[t] = price level of the latest confirmed pivot <= t-k."""
    L = d["L"] if s > 0 else -d["H"]
    n = d["n"]; P = np.full(n, np.nan); last = np.nan
    for t in range(n):
        j = t - k
        if j - k >= 0:
            seg = L[j - k:j + k + 1]
            if L[j] == np.min(seg):
                last = L[j]
        P[t] = last
    return P  # in s-signed space (s * price)


def descr(d, s):
    C, H, L, O, u = d["C"], d["H"], d["L"], d["O"], d["u"]
    sC, sO = s * C, s * O
    sH = s * H if s > 0 else -L   # favorable extreme in signed space
    sL = s * L if s > 0 else -H   # adverse extreme in signed space
    m20, m10, m5 = d["ma"][20], d["ma"][10], d["ma"][5]
    out = {}
    with np.errstate(invalid="ignore", divide="ignore"):
        out["ext20"] = s * (C - m20) / u
        out["ext10"] = s * (C - m10) / u
        ext_hi = s * (np.where(s > 0, H, L) - m20) / u
        out["ext20_peak5"] = roll_max(ext_hi, 5)        # how stretched the last 5 bars got
        for N in (10, 20):
            peak = roll_max(sH, N)
            out[f"gb{N}"] = (peak - sC) / u               # giveback from N-bar favourable extreme
        out["body"] = (sC - sO) / u                      # signed body of this bar
        out["body3"] = (sC - lag(sC, 3)) / u
        tr = np.fmax(H - L, np.fmax(np.abs(H - lag(C, 1)), np.abs(L - lag(C, 1))))
        out["trx"] = tr / lag(u, 1)                       # vol expansion
        for k in (5, 10, 20):
            num = sC - lag(sC, k)
            den = np.convolve(np.abs(np.diff(np.r_[C[0], C])), np.ones(k), "full")[:len(C)]
            out[f"er{k}"] = num / den
        out["run20"] = (roll_max(sH, 20) - lag(sC, 20)) / u
        P = pivots(d, s, 2)
        out["dstruct"] = (sC - P) / u                    # distance above last pullback extreme
        out["dstruct_low"] = (sL - P) / u
        peak = roll_max(sH, 20)
        leg = peak - P
        out["leg_u"] = leg / u
        out["retr"] = (peak - sC) / leg                   # retracement fraction of the last leg (R-like)
        out["slope20"] = s * (m20 - lag(m20, 3)) / u
        out["gb1"] = (sH - sC) / lag(u, 1)                 # in-bar giveback from this bar's favourable extreme
        out["rej"] = (sH - sC) / np.where(tr > 0, tr, np.nan)
        out["shock"] = out["trx"] * out["rej"]
        e = out["ext20"]; pct = np.full(len(C), np.nan)
        from numpy.lib.stride_tricks import sliding_window_view
        if len(C) > 250:
            win = sliding_window_view(e, 250)              # win[k] = e[k:k+250], ends at t=k+249
            cnt = np.sum(np.isfinite(win), axis=1)
            le = np.sum(win <= e[249:, None], axis=1)
            p = np.where((cnt > 100) & np.isfinite(e[249:]), le / np.maximum(cnt, 1), np.nan)
            pct[249:] = p
        out["ext_pct"] = pct
        out["slope5"] = s * (m5 - lag(m5, 2)) / u
    return out


def winmax(x, i):
    seg = x[max(0, i - W):i + W + 1]
    return np.nanmax(seg) if np.isfinite(seg).any() else np.nan


def main():
    ex = kit.exit_samples()
    rows = []
    cache = {}
    for sm in ex:
        key = (sm["contract_id"], sm["tf"], sm["s"])
        d = kit.load(sm["contract_id"], sm["tf"])
        if key not in cache:
            cache[key] = descr(d, sm["s"])
        D = cache[key]
        i = kit.bar_index(d, sm["t"])
        r = {"id": f'{sm["study"]}/{sm["id"]}', "tf": sm["tf"], "s": sm["s"], "state": sm.get("state"),
             "trend": bool(kit.in_trend(d, sm["s"])[i])}
        for k, v in D.items():
            r[k] = float(v[i])
        rows.append(r)
    keys = [k for k in rows[0] if k not in ("id", "tf", "s", "state", "trend")]
    print("id tf s trend " + " ".join(keys))
    for r in rows:
        print(r["id"], r["tf"], r["s"], int(r["trend"]), " ".join(f"{r[k]:.2f}" for k in keys))
    print("in_trend frac", np.mean([r["trend"] for r in rows]))
    for k in keys:
        v = np.array([r[k] for r in rows])
        print(f"{k:12s} med {np.nanmedian(v):6.2f}  q25 {np.nanpercentile(v,25):6.2f} q75 {np.nanpercentile(v,75):6.2f}")


if __name__ == "__main__":
    main()
