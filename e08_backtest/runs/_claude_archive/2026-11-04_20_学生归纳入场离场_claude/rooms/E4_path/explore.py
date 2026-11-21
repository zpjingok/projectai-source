"""Step-1 exploration (descriptive, bars <= t only). Raw path features: samples vs in-trend background.
Design half = odd sample ids. Prints AUC per TF group at the drawn bar (offset 0) and with the +-3 max.
Run: .venv/bin/python -B e08_backtest/runs/.../rooms/E4_path/explore.py [W] [half]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as swv

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import kit  # noqa: E402


def path_feats(d: dict, s: int, W: int = 20) -> dict:
    n = d["n"]
    H, L, O, C, u = d["H"], d["L"], d["O"], d["C"], d["u"]
    hi = H if s > 0 else -L          # trend-side extreme
    lo = L if s > 0 else -H          # counter-side extreme
    c, o = s * C, s * O
    prevc = np.r_[np.nan, c[:-1]]
    tr = np.fmax(H - L, np.fmax(np.abs(H - np.r_[np.nan, C[:-1]]), np.abs(L - np.r_[np.nan, C[:-1]])))
    body = (c - o)                    # signed body (trend +)
    out = {k: np.full(n, np.nan) for k in
           ["depth", "dn_bars", "pb_bars", "stop", "eff_dn", "contract", "expand", "body_slope",
            "overlap", "retr", "time_ratio", "imp_eff", "first_k", "cnt_body_ratio", "dn_speed"]}
    for t in range(2 * W + 2, n):
        a0 = t - W
        wh = hi[a0:t]
        if np.isnan(wh).any() or np.isnan(u[t]):
            continue
        p = a0 + int(np.argmax(wh))
        q = p + int(np.argmin(lo[p:t + 1]))
        U = u[t]
        out["depth"][t] = (hi[p] - lo[q]) / U
        out["dn_bars"][t] = q - p
        out["pb_bars"][t] = t - p
        out["stop"][t] = (c[t] - lo[q]) / U
        if q - p >= 2:
            dc = np.abs(np.diff(c[p:q + 1]))
            out["eff_dn"][t] = abs(c[q] - c[p]) / max(dc.sum(), 1e-12)
            out["dn_speed"][t] = (hi[p] - lo[q]) / U / (q - p)
        # impulse: lowest low in [p-W, p]
        a = p - W + int(np.argmin(lo[p - W:p + 1]))
        amp = (hi[p] - lo[a]) / U
        if amp > 0 and p > a:
            out["retr"][t] = out["depth"][t] / amp
            out["time_ratio"][t] = (t - p) / (p - a)
            dc = np.abs(np.diff(c[a:p + 1]))
            out["imp_eff"][t] = abs(c[p] - c[a]) / max(dc.sum(), 1e-12)
        if t - p >= 3:
            seg = slice(p + 1, t)       # pullback bars excluding the decision bar
            mtr_pb = np.nanmean(tr[seg])
            mtr_imp = np.nanmean(tr[max(a, p - W):p + 1]) if p > a else np.nan
            out["contract"][t] = mtr_pb / mtr_imp if mtr_imp else np.nan
            out["expand"][t] = tr[t] / mtr_pb if mtr_pb else np.nan
            bb = np.abs(body[seg]) / U
            x = np.arange(len(bb))
            out["body_slope"][t] = np.polyfit(x, bb, 1)[0] * len(bb) if len(bb) >= 3 else np.nan
            hh, ll = H[p:t], L[p:t]
            ov = (np.fmin(hh[1:], hh[:-1]) - np.fmax(ll[1:], ll[:-1])) / np.fmax(hh[1:] - ll[1:], 1e-12)
            out["overlap"][t] = np.nanmean(np.clip(ov, -1, 1))
            cb = -body[seg]
            out["cnt_body_ratio"][t] = cb[cb > 0].sum() / max(np.abs(body[seg]).sum(), 1e-12)
        out["first_k"][t] = body[t] / U
    return out


def main(W=20, half="odd"):
    rng = np.random.default_rng(common.SEED)
    groups = common.sample_groups()
    pos = {}
    neg = {}
    for (cid, tf), sms in sorted(groups.items()):
        d = kit.load(cid, tf)
        idx = [kit.bar_index(d, sm["t"]) for sm in sms]
        g = kit.tf_group(tf)
        for s in sorted({sm["s"] for sm in sms}):
            f = path_feats(d, s, W)
            bg = common.background_idx(d, s, idx, rng)
            for k, v in f.items():
                neg.setdefault((g, k, 0), []).extend(v[bg])
                neg.setdefault((g, k, 3), []).extend(common.windowed_max(v, bg))
            for sm, i in zip(sms, idx):
                if sm["s"] != s or i < 2 * W + 2 or common.parity(sm["id"]) != half:
                    continue
                for k, v in f.items():
                    pos.setdefault((g, k, 0), []).append(v[i])
                    pos.setdefault((g, k, 3), []).extend(common.windowed_max(v, np.array([i])))
    keys = sorted({k for (_, k, _) in neg})
    res = {}
    print(f"W={W} half={half}")
    print("feature".ljust(15) + "".join(f"{g:>16}" for g in kit.GROUPS) + "   med pos/bg (all, off0)")
    for k in keys:
        row = k.ljust(15)
        for g in kit.GROUPS:
            a0 = kit.auc(pos.get((g, k, 0), []), neg.get((g, k, 0), []))
            a3 = kit.auc(pos.get((g, k, 3), []), neg.get((g, k, 3), []))
            res[f"{g}|{k}"] = [a0, a3]
            row += f"   {a0:.2f}/{a3:.2f}".rjust(16)
        P = np.concatenate([pos.get((g, k, 0), []) for g in kit.GROUPS])
        N = np.concatenate([neg.get((g, k, 0), []) for g in kit.GROUPS])
        row += f"   {np.nanmedian(P):.2f} / {np.nanmedian(N):.2f}"
        print(row)
    print("n pos per group:", {g: len(pos.get((g, 'depth', 0), [])) for g in kit.GROUPS},
          "n bg:", {g: len(neg.get((g, 'depth', 0), [])) for g in kit.GROUPS})
    Path(__file__).with_name(f"explore_W{W}_{half}.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 20, sys.argv[2] if len(sys.argv) > 2 else "odd")
