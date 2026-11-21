"""Run 29 — not a backtest. ZPJ 2026-11-05: not just "big body". For one bar, study the proportions among O H L C
(body, upper wick, lower wick, whole range); for several bars, study how the bars relate to each other.

All s-signed so "trend side" means up for longs and down for shorts; bar t = ZPJ's decision bar (0010 entry_time);
only bars <= t. Reference = in-trend bars of the same dataset and direction; 'solid lookalikes' = in-trend bars whose
body and close location are both in the top 20% but which ZPJ never drew (>= 10 bars from any pick).

Single bar: a bar is a point (body share, trend-side wick share, pullback-side wick share) that sums to 1, plus its
size (range / u). Map where ZPJ's picks sit on that triangle versus ordinary bars and versus lookalikes.
Several bars: put the last 3 bars (t-2, t-1, t) in one frame (0 = lowest point of the 3, 1 = highest, trend side up)
so every bar becomes 4 numbers (O, H, L, C positions); compare the 12 numbers and the pairwise relations
(higher high / higher low, overlap, size ratios, where each close lands inside the previous bar). Also the same for
ZPJ's own highlighted combos (entry_candles), grouped by how many bars he circled.
Writes results.json + REPORT.md (Chinese)."""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "e08_backtest" / "runs" / "2026-11-04_20_学生归纳入场离场_claude"))
import kit  # noqa: E402

WARM = 170
NB = 3


def signed(d, s):
    """Trend-side-up OHLC: for shorts mirror prices so 'high' is the trend-side extreme."""
    if s > 0:
        return d["O"], d["H"], d["L"], d["C"]
    return -d["O"], -d["L"], -d["H"], -d["C"]


def single(O, H, L, C, u):
    rng = H - L
    with np.errstate(invalid="ignore", divide="ignore"):
        top, bot = np.maximum(O, C), np.minimum(O, C)
        return {"body_share": (C - O) / rng,                 # signed: >0 with-trend bar
                "trend_wick_share": (H - top) / rng,         # wick on the trend side (upper wick for a long)
                "pull_wick_share": (bot - L) / rng,          # wick on the pullback side (lower wick for a long)
                "range_u": rng / u, "body_u": (C - O) / u}


def frame(O, H, L, C, t, k=NB):
    """Bars t-k+1..t in one frame: 0 = lowest low, 1 = highest high of the k bars. Returns k x 4 (O,H,L,C)."""
    sl = slice(t - k + 1, t + 1)
    lo, hi = L[sl].min(), H[sl].max()
    if not np.isfinite(hi - lo) or hi - lo <= 0:
        return None
    return (np.stack([O[sl], H[sl], L[sl], C[sl]], axis=1) - lo) / (hi - lo)


def relations(O, H, L, C, u, t):
    """Pairwise relations between bar t and t-1, and t-1 and t-2 (u units or ratios)."""
    out = {}
    for a, b, tag in ((t - 1, t, "1to0"), (t - 2, t - 1, "2to1")):
        ra, rb = H[a] - L[a], H[b] - L[b]
        ov = max(0.0, min(H[a], H[b]) - max(L[a], L[b]))
        with np.errstate(invalid="ignore", divide="ignore"):
            out[f"hh_{tag}"] = (H[b] - H[a]) / u[t]
            out[f"hl_{tag}"] = (L[b] - L[a]) / u[t]
            out[f"overlap_{tag}"] = ov / (max(H[a], H[b]) - min(L[a], L[b]))
            out[f"range_ratio_{tag}"] = rb / ra if ra > 0 else np.nan
            out[f"body_ratio_{tag}"] = abs(C[b] - O[b]) / abs(C[a] - O[a]) if C[a] != O[a] else np.nan
            out[f"close_in_prev_{tag}"] = (C[b] - L[a]) / ra if ra > 0 else np.nan     # >1 = closed above prev high
            out[f"open_vs_prev_close_{tag}"] = (O[b] - C[a]) / u[t]
            out[f"color_{tag}_prev"] = float(np.sign(C[a] - O[a]))
    return out


TRI = 5   # triangle grid: shares in steps of 0.2


def tri_cell(b, tw, pw):
    if not (np.isfinite(b) and b > 0):
        return "against/doji"
    return f"body {min(int(b * TRI), TRI - 1) * 20}-{min(int(b * TRI), TRI - 1) * 20 + 20}% / trend wick {min(int(tw * TRI), TRI - 1) * 20}-{min(int(tw * TRI), TRI - 1) * 20 + 20}%"


def main():
    samples = [x for x in kit.entry_samples() if x["study"] == "0010"]
    by = defaultdict(list)
    for x in samples:
        by[(x["contract_id"], x["tf"])].append(x)
    picks, ref_rows, look_rows = [], [], []
    hl_frames = defaultdict(list)
    rng_ = np.random.default_rng(29)
    for (cid, tf), xs in sorted(by.items()):
        try:
            d = kit.load(cid, tf)
        except Exception:
            continue
        for s in (1, -1):
            xs_s = [x for x in xs if x["s"] == s]
            if not xs_s:
                continue
            O, H, L, C = signed(d, s)
            u = d["u"]
            sg = single(O, H, L, C, u)
            trend = kit.in_trend(d, s) & np.isfinite(sg["range_u"]) & (sg["range_u"] > 0)
            trend[:WARM] = False
            ts = [kit.bar_index(d, x["t"]) for x in xs_s]
            far = np.ones(d["n"], bool)
            for t in ts:
                far[max(0, t - 10):t + 11] = False
            tr_idx = np.where(trend)[0]
            if len(tr_idx) < 200:
                continue
            ref = {k: v[tr_idx] for k, v in sg.items()}
            pr = lambda k, v: float(np.mean(ref[k] < v) * 100)
            b80 = np.percentile(ref["body_u"], 80)
            clv = (C - L) / (H - L)
            c80 = np.percentile(clv[tr_idx], 80)
            look_idx = tr_idx[far[tr_idx] & (sg["body_u"][tr_idx] >= b80) & (clv[tr_idx] >= c80)]
            ref_idx = tr_idx[far[tr_idx]]
            # keep the reference sets a manageable size per dataset
            for pool, acc, cap in ((ref_idx, ref_rows, 400), (look_idx, look_rows, 150)):
                for t in rng_.choice(pool, size=min(cap, len(pool)), replace=False) if len(pool) else []:
                    fr = frame(O, H, L, C, int(t))
                    if fr is None:
                        continue
                    acc.append({**{k: float(v[t]) for k, v in sg.items()}, **relations(O, H, L, C, u, int(t)),
                                "frame": fr.tolist(), "group": kit.tf_group(tf) if hasattr(kit, "tf_group") else tf})
            for x, t in zip(xs_s, ts):
                if t < WARM or t >= d["n"] or not np.isfinite(sg["range_u"][t]):
                    continue
                fr = frame(O, H, L, C, t)
                if fr is None:
                    continue
                r = {"id": x["id"], "tf": tf, "contract": cid.split(":")[1], "dir": "long" if s > 0 else "short",
                     **{k: float(v[t]) for k, v in sg.items()}, **relations(O, H, L, C, u, t), "frame": fr.tolist(),
                     "pct_range": pr("range_u", sg["range_u"][t]), "pct_body": pr("body_u", sg["body_u"][t]),
                     "group": kit.tf_group(tf) if hasattr(kit, "tf_group") else tf}
                r["cell"] = tri_cell(r["body_share"], r["trend_wick_share"], r["pull_wick_share"])
                picks.append(r)
                ec = x["raw"].get("entry_candles") or {}
                if ec.get("start_time"):
                    a = max(kit.bar_index(d, ec["start_time"]), t - 9)
                    b = min(kit.bar_index(d, ec["end_time"]), t)
                    k = b - a + 1
                    if k >= 2:
                        frk = frame(O, H, L, C, b, k)
                        if frk is not None:
                            hl_frames[k].append({"id": x["id"], "tf": tf, "frame": frk.tolist(),
                                                 "colors": "".join("+" if C[i] > O[i] else "-" if C[i] < O[i] else "0" for i in range(a, b + 1)),
                                                 "range_u": [float((H[i] - L[i]) / u[t]) for i in range(a, b + 1)],
                                                 "body_u": [float((C[i] - O[i]) / u[t]) for i in range(a, b + 1)]})
    out = {"generated_at": datetime.now(timezone.utc).isoformat(), "n_picks": len(picks), "n_ref": len(ref_rows), "n_look": len(look_rows)}
    keys = ["body_share", "trend_wick_share", "pull_wick_share", "range_u", "body_u"] + \
           [k for k in picks[0] if k.startswith(("hh_", "hl_", "overlap_", "range_ratio_", "body_ratio_", "close_in_prev_", "open_vs_prev_close_", "color_"))]

    def col(rows, k):
        a = np.array([r[k] for r in rows if r.get(k) is not None], float)
        return a[np.isfinite(a)]

    out["features"] = {}
    for k in keys:
        p, rr, lk = col(picks, k), col(ref_rows, k), col(look_rows, k)
        out["features"][k] = {"pick_median": float(np.median(p)), "pick_q25": float(np.percentile(p, 25)), "pick_q75": float(np.percentile(p, 75)),
                              "ref_median": float(np.median(rr)), "look_median": float(np.median(lk)),
                              "auc_vs_ref": float(kit.auc(p, rr)), "auc_vs_look": float(kit.auc(p, lk))}
    # triangle cells
    cells = Counter(r["cell"] for r in picks)
    ref_cells = Counter(tri_cell(r["body_share"], r["trend_wick_share"], r["pull_wick_share"]) for r in ref_rows)
    look_cells = Counter(tri_cell(r["body_share"], r["trend_wick_share"], r["pull_wick_share"]) for r in look_rows)
    out["triangle"] = [{"cell": c, "picks": n, "pick_share": n / len(picks), "ref_share": ref_cells[c] / len(ref_rows),
                        "look_share": look_cells[c] / max(1, len(look_rows))} for c, n in cells.most_common()]
    # 3-bar frame: median template and per-coordinate AUC
    names = [f"bar{j}_{p}" for j in ("t-2", "t-1", "t") for p in ("O", "H", "L", "C")]
    F = lambda rows: np.array([np.array(r["frame"]).ravel() for r in rows])
    fp, fr_, fl = F(picks), F(ref_rows), F(look_rows)
    out["frame3"] = {nm: {"pick": float(np.median(fp[:, i])), "ref": float(np.median(fr_[:, i])), "look": float(np.median(fl[:, i])),
                          "auc_vs_ref": float(kit.auc(fp[:, i], fr_[:, i])), "auc_vs_look": float(kit.auc(fp[:, i], fl[:, i]))}
                     for i, nm in enumerate(names)}
    # templates of ZPJ's own circled combos, by length
    out["highlight"] = {}
    for k, lst in sorted(hl_frames.items()):
        arr = np.array([np.array(x["frame"]) for x in lst])
        out["highlight"][str(k)] = {"n": len(lst), "colors": dict(Counter(x["colors"] for x in lst).most_common(6)),
                                    "median_frame": np.median(arr, axis=0).round(2).tolist(),
                                    "median_range_u": np.median([x["range_u"] for x in lst], axis=0).round(2).tolist(),
                                    "median_body_u": np.median([x["body_u"] for x in lst], axis=0).round(2).tolist()}
    out["picks"] = [{k: v for k, v in r.items() if k != "frame"} for r in picks]
    (HERE / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("n_picks", "n_ref", "n_look")}))
    for k, v in out["features"].items():
        print(f"{k:28s} pick {v['pick_median']:+.2f} ({v['pick_q25']:+.2f}..{v['pick_q75']:+.2f})  ref {v['ref_median']:+.2f}  look {v['look_median']:+.2f}  AUC ref {v['auc_vs_ref']:.2f} look {v['auc_vs_look']:.2f}")
    print("triangle")
    for c in out["triangle"][:10]:
        print(f"  {c['cell']:40s} picks {c['picks']:3d} ({c['pick_share']:.0%})  ordinary {c['ref_share']:.0%}  lookalike {c['look_share']:.0%}")
    print("frame3")
    for nm, v in out["frame3"].items():
        print(f"  {nm:10s} pick {v['pick']:.2f} ref {v['ref']:.2f} look {v['look']:.2f}  AUC ref {v['auc_vs_ref']:.2f} look {v['auc_vs_look']:.2f}")
    for k, v in out["highlight"].items():
        print("highlight", k, v["n"], v["colors"], "frame", v["median_frame"], "range_u", v["median_range_u"], "body_u", v["median_body_u"])


if __name__ == "__main__":
    main()
