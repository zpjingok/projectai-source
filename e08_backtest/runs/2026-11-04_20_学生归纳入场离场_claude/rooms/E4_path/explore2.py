"""Step-1 exploration round 2 (descriptive, bars <= t only, design half = odd ids).
New path quantities: reclaim fraction, down/up speed asymmetry, thrust in pullback-noise units,
stop distance variants. Also: AUC *conditional on* a decent trend body (body >= 0.5u) at the same bar,
to see if path adds anything beyond the K-only effect. Writes explore2_<half>.json + quantiles.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import kit  # noqa: E402


def feats_at(d, s, ts, W=20):
    H, L, O, C, u = d["H"], d["L"], d["O"], d["C"], d["u"]
    hi = H if s > 0 else -L
    lo = L if s > 0 else -H
    c, o = s * C, s * O
    pc = np.r_[np.nan, C[:-1]]
    tr = np.fmax(H - L, np.fmax(np.abs(H - pc), np.abs(L - pc)))
    names = ["body", "depth", "stop", "stop3", "reclaim", "asym", "z_pb", "z_pb_std", "up_bars",
             "dn_bars", "eff_dn", "overlap", "contract", "sigma_ratio", "pre_shrink", "cl_pos"]
    out = {k: np.full(len(ts), np.nan) for k in names}
    for j, t in enumerate(ts):
        if t < 2 * W + 2 or t >= d["n"] or np.isnan(u[t]):
            continue
        U = u[t]
        p = t - W + int(np.argmax(hi[t - W:t]))
        q = p + int(np.argmin(lo[p:t + 1]))
        D = hi[p] - lo[q]
        out["body"][j] = (c[t] - o[t]) / U
        out["depth"][j] = D / U
        out["stop"][j] = (c[t] - lo[q]) / U
        out["stop3"][j] = (c[t] - np.min(lo[t - 2:t + 1])) / U
        out["cl_pos"][j] = (c[t] - lo[q]) / D if D > 0 else np.nan
        out["dn_bars"][j] = q - p
        out["up_bars"][j] = t - q
        if D > 0:
            rec = (c[t] - lo[q]) / D
            out["reclaim"][j] = rec
            v_dn = D / max(q - p, 1)
            v_up = (c[t] - lo[q]) / max(t - q, 1)
            out["asym"][j] = np.log(max(v_up, 1e-9) / v_dn) if v_up > 0 else np.nan
        if t - p >= 3:
            seg = slice(p + 1, t)
            m = np.nanmean(tr[seg])
            out["z_pb"][j] = (c[t] - c[t - 1]) / m if m > 0 else np.nan
            sd = np.nanstd(np.diff(c[p:t]))
            out["z_pb_std"][j] = (c[t] - c[t - 1]) / sd if sd > 0 else np.nan
            out["sigma_ratio"][j] = m / U
            hh, ll = H[p:t], L[p:t]
            ov = (np.fmin(hh[1:], hh[:-1]) - np.fmax(ll[1:], ll[:-1])) / np.fmax(hh[1:] - ll[1:], 1e-12)
            out["overlap"][j] = np.nanmean(np.clip(ov, -1, 1))
            pre = np.nanmean(tr[max(0, p - W):p + 1])
            out["contract"][j] = m / pre if pre > 0 else np.nan
            # last 3 pullback bars range vs pullback mean (shrinking right before t)
            if t - p >= 5:
                out["pre_shrink"][j] = np.nanmean(tr[t - 3:t]) / m
        if q - p >= 2:
            dc = np.abs(np.diff(c[p:q + 1]))
            out["eff_dn"][j] = abs(c[q] - c[p]) / max(dc.sum(), 1e-12)
    return out


def main(half="odd", W=20):
    rng = np.random.default_rng(common.SEED)
    pos, neg, posb, negb = {}, {}, {}, {}
    for (cid, tf), sms in sorted(common.sample_groups().items()):
        d = kit.load(cid, tf)
        idx = [kit.bar_index(d, sm["t"]) for sm in sms]
        g = kit.tf_group(tf)
        for s in sorted({sm["s"] for sm in sms}):
            bg = common.background_idx(d, s, idx, rng)
            mine = [i for sm, i in zip(sms, idx) if sm["s"] == s and common.parity(sm["id"]) == half and i >= 2 * W + 2]
            for arr, tgt, tgtb in ((bg, neg, negb), (np.array(mine, int), pos, posb)):
                if len(arr) == 0:
                    continue
                f = feats_at(d, s, arr, W)
                big = f["body"] >= 0.5
                for k, v in f.items():
                    tgt.setdefault((g, k), []).extend(v)
                    tgtb.setdefault((g, k), []).extend(v[big])
    keys = sorted({k for (_, k) in neg})
    res = {}
    print(f"half={half} W={W}   AUC all bars | AUC given body>=0.5u        median pos / bg")
    for k in keys:
        row = k.ljust(12)
        for g in kit.GROUPS:
            a = kit.auc(pos.get((g, k), []), neg.get((g, k), []))
            b = kit.auc(posb.get((g, k), []), negb.get((g, k), []))
            res[f"{g}|{k}"] = [a, b]
            row += f" {a:.2f}|{b:.2f}"
        P = np.concatenate([pos.get((g, k), []) for g in kit.GROUPS])
        N = np.concatenate([neg.get((g, k), []) for g in kit.GROUPS])
        Pb = np.concatenate([posb.get((g, k), []) for g in kit.GROUPS])
        Nb = np.concatenate([negb.get((g, k), []) for g in kit.GROUPS])
        row += f"   {np.nanmedian(P):6.2f}/{np.nanmedian(N):6.2f}   big: {np.nanmedian(Pb):6.2f}/{np.nanmedian(Nb):6.2f}"
        print(row)
    print("n pos", {g: len(pos.get((g, "body"), [])) for g in kit.GROUPS},
          "n pos big", {g: len(posb.get((g, "body"), [])) for g in kit.GROUPS},
          "n bg big", {g: len(negb.get((g, "body"), [])) for g in kit.GROUPS})
    P = np.concatenate([pos.get((g, "stop"), []) for g in kit.GROUPS])
    P3 = np.concatenate([pos.get((g, "stop3"), []) for g in kit.GROUPS])
    N = np.concatenate([neg.get((g, "stop"), []) for g in kit.GROUPS])
    q = [0.1, 0.25, 0.5, 0.75, 0.9]
    print("stop quantiles pos", np.round(np.nanquantile(P, q), 2), "bg", np.round(np.nanquantile(N, q), 2))
    print("stop3 quantiles pos", np.round(np.nanquantile(P3, q), 2))
    Path(__file__).with_name(f"explore2_{half}_W{W}.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "odd", int(sys.argv[2]) if len(sys.argv) > 2 else 20)
