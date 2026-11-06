"""Step-1 exploration round 3 (descriptive, bars <= t only, odd ids).
- pullback quantities in u[t-1] (so the decision bar's own range does not leak into the unit)
- drift t-stat of the pullback (random-walk normalised depth), counter-momentum decay
- structural-stop distance at offsets -3..0 (teacher hint: is the stop close?)
- per study (0010 / 0012)
"""
from __future__ import annotations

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
    names = ["z_pb", "sig_prev", "depth_prev", "drift_t", "drift_t_abs", "mom_decay", "stop_prev", "thrust_prev"]
    out = {k: np.full(len(ts), np.nan) for k in names}
    for j, t in enumerate(ts):
        if t < 2 * W + 2 or t >= d["n"] or np.isnan(u[t - 1]):
            continue
        U = u[t - 1]
        p = t - W + int(np.argmax(hi[t - W:t]))
        q = p + int(np.argmin(lo[p:t + 1]))
        out["depth_prev"][j] = (hi[p] - lo[q]) / U
        out["stop_prev"][j] = (c[t] - lo[q]) / U
        out["thrust_prev"][j] = (c[t] - c[t - 1]) / U
        k0 = max(p + 1, t - 3) if t - p < 4 else p + 1  # at least 3 bars of noise estimate
        seg = slice(min(k0, t - 3), t)
        m = np.nanmean(tr[seg])
        out["z_pb"][j] = (c[t] - c[t - 1]) / m if m > 0 else np.nan
        out["sig_prev"][j] = m / U
        if t - 1 - p >= 3:
            dc = np.diff(c[p:t])
            sd = np.std(dc)
            if sd > 0:
                out["drift_t"][j] = dc.sum() / (sd * np.sqrt(len(dc)))
                out["drift_t_abs"][j] = -abs(out["drift_t"][j])
            half = len(dc) // 2
            a, b = -dc[:half].mean(), -dc[half:].mean()   # counter-trend speed first vs second half
            out["mom_decay"][j] = (a - b) / U
    return out


def main(half="odd", W=20):
    rng = np.random.default_rng(common.SEED)
    pos, neg, pos_off = {}, {}, {}
    for (cid, tf), sms in sorted(common.sample_groups().items()):
        d = kit.load(cid, tf)
        idx = [kit.bar_index(d, sm["t"]) for sm in sms]
        g = kit.tf_group(tf)
        for s in sorted({sm["s"] for sm in sms}):
            bg = common.background_idx(d, s, idx, rng)
            f = feats_at(d, s, bg, W)
            for k, v in f.items():
                neg.setdefault((g, k), []).extend(v)
            for sm, i in zip(sms, idx):
                if sm["s"] != s or common.parity(sm["id"]) != half or i < 2 * W + 5:
                    continue
                f = feats_at(d, s, np.arange(i - 3, i + 1), W)
                for k, v in f.items():
                    pos.setdefault((g, k), []).append(v[-1])
                    pos.setdefault((sm["study"], k), []).append(v[-1])
                    for off in range(4):
                        pos_off.setdefault((k, off - 3), []).append(v[off])
    keys = sorted({k for (_, k) in neg})
    allneg = {k: np.concatenate([neg[(g, k)] for g in kit.GROUPS]) for k in keys}
    print(f"half={half} W={W}")
    print("feature".ljust(13) + "".join(f"{g:>10}" for g in kit.GROUPS) + "   0010  0012   med pos/bg")
    for k in keys:
        row = k.ljust(13) + "".join(f"{kit.auc(pos.get((g, k), []), neg[(g, k)]):10.2f}" for g in kit.GROUPS)
        row += "".join(f"{kit.auc(pos.get((st, k), []), allneg[k]):6.2f}" for st in ("0010", "0012"))
        P = np.concatenate([pos.get((g, k), []) for g in kit.GROUPS])
        row += f"   {np.nanmedian(P):.2f}/{np.nanmedian(allneg[k]):.2f}"
        print(row)
    q = [0.1, 0.25, 0.5, 0.75, 0.9]
    print("bg stop_prev quantiles", np.round(np.nanquantile(allneg["stop_prev"], q), 2))
    for off in range(-3, 1):
        v = np.array(pos_off[("stop_prev", off)])
        print(f"sample stop_prev at offset {off}: q", np.round(np.nanquantile(v, q), 2),
              " AUC vs bg", round(kit.auc(v, allneg["stop_prev"]), 2),
              " share<=0.5u", round(float(np.nanmean(v <= 0.5)), 2), "(bg", round(float(np.nanmean(allneg['stop_prev'] <= 0.5)), 2), ")")
    for off in range(-3, 1):
        v = np.array(pos_off[("z_pb", off)])
        print(f"sample z_pb offset {off}: AUC", round(kit.auc(v, allneg["z_pb"]), 2))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "odd", int(sys.argv[2]) if len(sys.argv) > 2 else 20)
