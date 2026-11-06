"""E4_path recognition diagnostic (re-runnable). No forward data: only score values at/around drawn bars.

    .venv/bin/python -B -W ignore e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude/rooms/E4_path/recognition.py

Outputs recognition.json next to this file:
  - combos tried (W, K, beta) with odd-id AUC per TF group  (design half)
  - final params: AUC per score x TF group x half (odd / even), per study, + K-only baselines
  - stratified AUC within body/u quintiles (does the score add anything beyond the K-only effect?)
  - 5 true hits / 5 lookalike-false / 5 misses for each score
  - structural-stop distance description (teacher hint), at drawn bar and t-1
  - lookahead check result
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402
import score as SC  # noqa: E402
from common import kit  # noqa: E402

CST = timezone.utc  # kit T = exchange-local wall clock stored as if UTC (e.g. 21:00 night open, 1d bars at 00:00)
COMBOS = [  # (W, K, beta, F) — every combo tried, in order. Design half = odd ids only.
    (20, 3, 0.5, 0.0), (20, 3, 1.0, 0.0), (10, 3, 0.5, 0.0), (40, 3, 0.5, 0.0), (20, 5, 0.5, 0.0),
    (20, 5, 0.5, 0.25),   # -> final; 6th combo = same + noise floor F (hygiene, flat limit-locked bars)
]
FINAL = (SC.W, SC.K, SC.BETA, SC.F)


def ts(t):
    return datetime.fromtimestamp(int(t), CST).strftime("%Y-%m-%d %H:%M")


def baselines(d, s):
    c, o, u = s * d["C"], s * d["O"], d["u"]
    up = np.r_[np.nan, u[:-1]]
    return {"BASE_body_u": (c - o) / u, "BASE_thrust_u": (c - np.r_[np.nan, c[:-1]]) / up}


def stop_dist(d, s, W=20):
    """(c[t] - pullback extreme since the W-bar swing extreme) / u[t-1]; plus same at t-1. Description only."""
    H, L, C, u = d["H"], d["L"], d["C"], d["u"]
    hi = H if s > 0 else -L
    lo = L if s > 0 else -H
    c = s * C
    n = d["n"]
    out = np.full(n, np.nan)
    for t in range(W + 1, n):
        p = t - W + int(np.argmax(hi[t - W:t]))
        out[t] = (c[t] - lo[p:t + 1].min()) / u[t - 1]
    return out


def main():
    rng = np.random.default_rng(common.SEED)
    S, B = [], []                      # sample rows / background rows
    for (cid, tf), sms in sorted(common.sample_groups().items()):
        d = kit.load(cid, tf)
        idx = [kit.bar_index(d, sm["t"]) for sm in sms]
        g = kit.tf_group(tf)
        for s in sorted({sm["s"] for sm in sms}):
            bg = common.background_idx(d, s, idx, rng)
            arrs = {}
            for cb in COMBOS:
                for k, v in SC.scores_param(d, s, *cb).items():
                    arrs[(cb, k)] = v
            for k, v in baselines(d, s).items():
                arrs[(None, k)] = v
            body_u = arrs[(None, "BASE_body_u")]
            sd_ = stop_dist(d, s)

            def row(i):
                r = {}
                for key, v in arrs.items():
                    lo_, hi_ = max(0, i - common.WIN), min(d["n"], i + common.WIN + 1)
                    seg = v[lo_:hi_]
                    if np.all(np.isnan(seg)):
                        r[key] = (np.nan, None)
                    else:
                        j = lo_ + int(np.nanargmax(seg))
                        r[key] = (float(v[j]), int(d["T"][j]))
                return r
            for i in bg:
                B.append({"group": g, "cid": cid, "tf": tf, "s": s, "t": int(d["T"][i]),
                          "body0": float(body_u[i]), "stop0": float(sd_[i]), "v": row(i)})
            for sm, i in zip(sms, idx):
                if sm["s"] != s or i < 0:
                    continue
                S.append({"id": sm["id"], "study": sm["study"], "group": g, "cid": cid, "tf": tf, "s": s,
                          "half": common.parity(sm["id"]), "t": int(d["T"][i]), "body0": float(body_u[i]),
                          "stop0": float(sd_[i]), "stop_m1": float(sd_[i - 1]) if i > 0 else np.nan,
                          "v": row(i)})

    def vals(rows, key):
        return np.array([r["v"][key][0] for r in rows], float)

    def auc_tab(key, half=None):
        out = {}
        for g in kit.GROUPS + ["ALL"]:
            P = [r for r in S if (g == "ALL" or r["group"] == g) and (half is None or r["half"] == half)]
            N = [r for r in B if (g == "ALL" or r["group"] == g)]
            out[g] = round(kit.auc(vals(P, key), vals(N, key)), 3) if P else None
            out[g + "_n"] = len(P)
        return out

    def strat_auc(key, half=None):
        """AUC within quintiles of the windowed body/u baseline (bins from background), weighted by #pos x #neg."""
        out = {}
        for g in kit.GROUPS + ["ALL"]:
            P = [r for r in S if (g == "ALL" or r["group"] == g) and (half is None or r["half"] == half)]
            N = [r for r in B if (g == "ALL" or r["group"] == g)]
            bk = (None, "BASE_body_u")  # stratify on the windowed (+-3 max) K-only baseline, same as scores
            bp = vals(P, bk); bn = vals(N, bk)
            vp, vn = vals(P, key), vals(N, key)
            edges = np.nanquantile(bn, [0.2, 0.4, 0.6, 0.8])
            qp, qn = np.digitize(bp, edges), np.digitize(bn, edges)
            num = den = 0.0
            for q in range(5):
                a, b_ = vp[qp == q], vn[qn == q]
                a, b_ = a[~np.isnan(a)], b_[~np.isnan(b_)]
                if len(a) and len(b_):
                    w = len(a) * len(b_)
                    num += w * kit.auc(a, b_); den += w
            out[g] = round(num / den, 3) if den else None
        return out

    res = {"n_samples": len(S), "n_background": len(B),
           "background": "same datasets & directions as samples, kit.in_trend true, >=10 bars from any sample, "
                         "<=3000 per dataset-direction, seed %d; +-3 bar max for both sides" % common.SEED}
    # 1) combos tried, design half only
    res["combos_tried_odd"] = []
    for cb in COMBOS:
        res["combos_tried_odd"].append({"W": cb[0], "K": cb[1], "beta": cb[2], "F": cb[3],
                                        **{k: auc_tab((cb, k), "odd") for k in ("E4_release_z", "E4_drift_dead", "E4_grind_break")}})
    # 2) final
    keys = [(FINAL, k) for k in ("E4_release_z", "E4_drift_dead", "E4_grind_break")] + \
           [(None, "BASE_body_u"), (None, "BASE_thrust_u")]
    res["final_params"] = {"W": FINAL[0], "K": FINAL[1], "beta": FINAL[2], "F": FINAL[3]}
    res["auc"] = {}
    for key in keys:
        name = key[1]
        res["auc"][name] = {"odd": auc_tab(key, "odd"), "even": auc_tab(key, "even"),
                            "strat_body_odd": strat_auc(key, "odd"), "strat_body_even": strat_auc(key, "even"),
                            "by_study": {st: round(kit.auc(vals([r for r in S if r["study"] == st], key), vals(B, key)), 3)
                                         for st in ("0010", "0012")}}
    # 3) examples
    res["examples"] = {}
    for key in keys[:3]:
        name = key[1]
        sv = [(r["v"][key][0], r) for r in S if not np.isnan(r["v"][key][0])]
        bv = [(r["v"][key][0], r) for r in B if not np.isnan(r["v"][key][0])]
        sv.sort(key=lambda x: x[0]); bv.sort(key=lambda x: x[0])
        fmt = lambda v, r, extra=None: {"score": round(v, 3), "contract": r["cid"], "tf": r["tf"],
                                       "dir": "long" if r["s"] > 0 else "short",
                                       "drawn_time": ts(r["t"]), "argmax_time": ts(r["v"][key][1]),
                                       **({"id": r["id"], "study": r["study"]} if "id" in r else {})}
        # spread lookalikes over datasets: best bar per (cid, tf)
        seen, top_bg = set(), []
        for v, r in reversed(bv):
            if (r["cid"], r["tf"]) in seen:
                continue
            seen.add((r["cid"], r["tf"])); top_bg.append(fmt(v, r))
            if len(top_bg) == 5:
                break
        res["examples"][name] = {"true_hits": [fmt(v, r) for v, r in reversed(sv[-5:])],
                                 "lookalike_false": top_bg,
                                 "misses": [fmt(v, r) for v, r in sv[:5]],
                                 "missing_score_samples": [r["id"] for r in S if np.isnan(r["v"][key][0])]}
    # 4) stop distance description (teacher hint; <= t quantity, not PnL)
    qs = [0.1, 0.25, 0.5, 0.75, 0.9]
    desc = {}
    for g in kit.GROUPS + ["ALL"]:
        P = [r for r in S if g == "ALL" or r["group"] == g]
        N = [r for r in B if g == "ALL" or r["group"] == g]
        a0 = np.array([r["stop0"] for r in P]); am1 = np.array([r["stop_m1"] for r in P])
        bn = np.array([r["stop0"] for r in N])
        desc[g] = {"sample_at_t_q": np.round(np.nanquantile(a0, qs), 2).tolist(),
                   "sample_at_t-1_q": np.round(np.nanquantile(am1, qs), 2).tolist(),
                   "bg_q": np.round(np.nanquantile(bn, qs), 2).tolist(),
                   "share_le_0.5u": [round(float(np.nanmean(a0 <= 0.5)), 3), round(float(np.nanmean(am1 <= 0.5)), 3),
                                     round(float(np.nanmean(bn <= 0.5)), 3)],
                   "auc_t": round(kit.auc(a0, bn), 3), "auc_t-1": round(kit.auc(am1, bn), 3)}
    res["stop_distance_u"] = desc
    # 5) lookahead
    ok = True
    for cid, tf in [("tianqin:KQ.i@SHFE.rb", "15m"), ("tianqin:KQ.i@DCE.lh", "5m"), ("tianqin:SSE.000852", "30m")]:
        try:
            d = kit.load(cid, tf)
        except Exception:
            continue
        for s in (1, -1):
            ok &= kit.check_no_lookahead(SC.scores, d, s)
    res["check_no_lookahead"] = bool(ok)
    (HERE / "recognition.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    # console summary
    print("lookahead ok:", ok, " n samples", len(S), " n bg", len(B))
    for c in res["combos_tried_odd"]:
        print("combo", c["W"], c["K"], c["beta"], c["F"], {k: [c[k][g] for g in kit.GROUPS] for k in ("E4_release_z", "E4_drift_dead", "E4_grind_break")})
    for name, a in res["auc"].items():
        print(f"{name:16s} odd ", [a["odd"][g] for g in kit.GROUPS + ["ALL"]], " strat odd", [a["strat_body_odd"][g] for g in kit.GROUPS + ["ALL"]])
        if "--final" in sys.argv:
            print(f"{'':16s} even", [a["even"][g] for g in kit.GROUPS + ["ALL"]], " strat even", [a["strat_body_even"][g] for g in kit.GROUPS + ["ALL"]], " study", a["by_study"])
    print("n odd/even per group", {g: (res["auc"]["E4_release_z"]["odd"][g + "_n"], res["auc"]["E4_release_z"]["even"][g + "_n"]) for g in kit.GROUPS})


if __name__ == "__main__":
    main()
