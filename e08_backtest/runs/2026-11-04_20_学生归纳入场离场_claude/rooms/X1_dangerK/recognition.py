"""Recognition diagnostic for room X1 scores (step 1: no forward data anywhere).
    cd /Users/zpjing/Downloads/ProjectAI/S_Research
    .venv/bin/python -B -W ignore e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude/rooms/X1_dangerK/recognition.py
Writes recognition.json (+ recognition.txt, a readable copy).

Positives : 0013 危险K (33), score taken exactly at exit_time (= last highlighted bar; it is the decision bar).
            0014 均线离场 (12) reported separately (different phenomenon, t = end of overall_range).
Background: same group of datasets (all 22 codes, every timeframe on disk), same direction, kit.in_trend true,
            "already ran with s" (common.ran_already: best favourable extreme of last 10 bars >= 2u beyond C[t-20]),
            >10 bars away from any exit sample; <= 3000 bars per dataset per direction (seed 20261104).
Lookalike-breathing background: the subset of background bars whose own body is against s by >= 0.5u.
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from datetime import timezone

import numpy as np

ROOM = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOM.parents[1]))
sys.path.insert(0, str(ROOM))
import kit  # noqa: E402
import common  # noqa: E402
import score  # noqa: E402

TZ = timezone.utc  # bar epochs encode exchange wall-clock time as UTC (bar start)
NAMES = ["snap", "stretch_pct", "danger"]


def ts(t):
    return datetime.fromtimestamp(int(t), TZ).strftime("%Y-%m-%d %H:%M")


def feat(d, s):
    out = score.scores(d, s)
    out["_cb"] = -s * (d["C"] - d["O"]) / d["u"]
    out["_ext20"] = s * (d["C"] - d["ma"][20]) / d["u"]
    out["_X"] = score.components(d, s)["X"]
    return out


def lookalikes(bg, k, groups, domain=False, n=5):
    """Highest-scoring background bars (not drawn by ZPJ). One per symbol-root / tf / calendar day.
    domain=True keeps only bars whose close is still on the position side of MA20 (not already broken = the phenomenon domain)."""
    cand = []
    for g in groups:
        b = bg.get(g)
        if b is None:
            continue
        v = np.where(np.isnan(b[k]), -np.inf, b[k])
        if domain:
            v = np.where(b["_ext20"] > 0, v, -np.inf)
        top = np.argsort(v)[::-1][:60]
        cand += [(float(v[j]), b["_meta"][j]) for j in top]
    cand.sort(key=lambda z: -z[0])
    out, seen = [], set()
    for v, (cid, tf, s, j) in cand:
        d = kit.load(cid, tf)
        root = "".join(ch for ch in cid.split("@")[-1].split(".")[-1] if ch.isalpha()).upper()
        key = (root, tf, int(d["T"][j]) // 86400)
        if key in seen:
            continue
        seen.add(key)
        out.append({"contract_id": cid, "tf": tf, "s": s, "time": ts(d["T"][j]), "score": round(v, 3),
                    "body_against_u": round(float(-s * (d["C"][j] - d["O"][j]) / d["u"][j]), 2),
                    "ext20_u": round(float(s * (d["C"][j] - d["ma"][20][j]) / d["u"][j]), 2)})
        if len(out) == n:
            break
    return out


def hm_se(a, n1, n2):
    if not (n1 and n2) or np.isnan(a):
        return float("nan")
    q1, q2 = a / (2 - a), 2 * a * a / (1 + a)
    return float(np.sqrt((a * (1 - a) + (n1 - 1) * (q1 - a * a) + (n2 - 1) * (q2 - a * a)) / (n1 * n2)))


def main():
    rows = []
    for r in kit.exit_samples():
        d = kit.load(r["contract_id"], r["tf"])
        i = kit.bar_index(d, r["t"])
        f = feat(d, r["s"])
        rows.append(dict(study=r["study"], id=r["id"], contract_id=r["contract_id"], tf=r["tf"], group=r["group"],
                         s=r["s"], time=ts(d["T"][i]), odd=int(r["id"][-1]) % 2,
                         in_trend=bool(kit.in_trend(d, r["s"])[i]), ran=bool(common.ran_already(d, r["s"])[i]),
                         **{k: (None if np.isnan(v[i]) else round(float(v[i]), 4)) for k, v in f.items()}))
    all_tfs = sorted({tf for _, tf in kit.datasets()})
    bg = common.background(feat, tfs=all_tfs)

    def vals(rs, k):
        return [np.nan if x[k] is None else x[k] for x in rs]

    res = {"auc": {}, "auc_breathing": {}, "auc_0014": {}, "bg_n": {}, "bg_quantiles": {}}
    for g in kit.GROUPS:
        b = bg.get(g)
        if b is None:
            continue
        res["bg_n"][g] = int(len(b["snap"]))
        res["bg_quantiles"][g] = {k: [round(float(q), 3) for q in np.nanquantile(b[k], [0.5, 0.9, 0.99])] for k in NAMES}
        pos = [x for x in rows if x["study"] == "0013" and x["group"] == g]
        breath = b["_cb"] >= 0.5
        for k in NAMES:
            cell = {}
            for half, sel in (("odd", 1), ("even", 0), ("all", None)):
                p = [x for x in pos if sel is None or x["odd"] == sel]
                a = kit.auc(vals(p, k), b[k])
                cell[half] = {"n": len(p), "auc": None if np.isnan(a) else round(a, 3),
                              "se": None if np.isnan(a) else round(hm_se(a, len(p), len(b[k])), 3)}
            res["auc"].setdefault(k, {})[g] = cell
            pc = [x for x in pos if x["_cb"] is not None and x["_cb"] >= 0.5]
            a = kit.auc(vals(pc, k), b[k][breath])
            res["auc_breathing"].setdefault(k, {})[g] = {"n_pos": len(pc), "n_bg": int(breath.sum()),
                                                        "auc": None if np.isnan(a) else round(a, 3)}
            p14 = [x for x in rows if x["study"] == "0014" and x["group"] == g]
            a = kit.auc(vals(p14, k), b[k])
            res["auc_0014"].setdefault(k, {})[g] = {"n": len(p14), "auc": None if np.isnan(a) else round(a, 3)}

    # true hits / lookalikes / misses per score (0013 only)
    rec = {}
    p13 = [x for x in rows if x["study"] == "0013"]
    for k in NAMES:
        ok = [x for x in p13 if x[k] is not None]
        ok.sort(key=lambda x: -x[k])
        slim = lambda x: {kk: x[kk] for kk in ("id", "contract_id", "tf", "s", "time", k, "_cb", "_ext20")}  # noqa: E731
        rec[k] = {"true_hits": [slim(x) for x in ok[:5]],
                  "lookalike_not_drawn": lookalikes(bg, k, groups=("30m-240m", "1d+")),
                  "lookalike_close_still_trend_side": lookalikes(bg, k, groups=("30m-240m", "1d+"), domain=True),
                  "missed": [slim(x) for x in ok[::-1][:5]]}
    res["recognition"] = rec
    # composition of each group's top-1% danger bars: how many are "already broken" (close beyond MA20 against s)
    res["top1pct_danger_broken_share"] = {}
    for g, b in bg.items():
        v = b["danger"]
        thr = np.nanquantile(v, 0.99)
        sel = v >= thr
        res["top1pct_danger_broken_share"][g] = round(float(np.mean(b["_ext20"][sel] < 0)), 3)

    # positives' percentile inside the background of their own group (how high each drawn bar ranks)
    for x in rows:
        b = bg.get(x["group"])
        for k in NAMES:
            v = x[k]
            x[f"{k}_bgpct"] = None if (v is None or b is None) else round(float(np.nanmean(b[k] < v)), 3)
    res["samples"] = rows
    res["lookahead_ok"] = {}
    for cid, tf in [("tianqin:KQ.i@DCE.jm", "1d"), ("tianqin:SSE.000852", "120m"), ("tianqin:KQ.i@SHFE.br", "30m"),
                    ("tianqin:KQ.i@INE.sc", "1m")]:
        d = kit.load(cid, tf)
        res["lookahead_ok"][f"{cid}|{tf}"] = bool(kit.check_no_lookahead(score.scores, d, 1)
                                                 and kit.check_no_lookahead(score.scores, d, -1, seed=1))
    res["params"] = {"K_VEL": score.K_VEL, "P_PROBE": score.P_PROBE, "W_HIST": score.W_HIST,
                     "RUN_MIN": common.RUN_MIN, "seed": common.SEED, "max_per_dataset_dir": common.MAX_PER}
    (ROOM / "recognition.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

    L = [f"lookahead: {res['lookahead_ok']}", f"bg n: {res['bg_n']}", f"top1% danger broken share: {res['top1pct_danger_broken_share']}"]
    for k in NAMES:
        L.append(f"\n## {k}")
        for g, c in res["auc"][k].items():
            L.append(f"  {g:9s} odd {c['odd']['n']:2d} AUC={c['odd']['auc']}  even {c['even']['n']:2d} AUC={c['even']['auc']}"
                     f"  all {c['all']['n']:2d} AUC={c['all']['auc']} (se {c['all']['se']})"
                     f" | vs breathing bars: n={res['auc_breathing'][k][g]['n_pos']} AUC={res['auc_breathing'][k][g]['auc']}"
                     f" | 0014 n={res['auc_0014'][k][g]['n']} AUC={res['auc_0014'][k][g]['auc']}"
                     f" | bg q50/q90/q99={res['bg_quantiles'][g][k]}")
        for part in ("true_hits", "lookalike_not_drawn", "lookalike_close_still_trend_side", "missed"):
            L.append(f"  {part}:")
            for x in rec[k][part]:
                L.append("    " + json.dumps(x, ensure_ascii=False))
    L.append("\n## per-sample")
    for x in rows:
        L.append(f"  {x['study']} {x['id']} {x['tf']:5s} s={x['s']:+d} {x['time']} trend={int(x['in_trend'])} ran={int(x['ran'])} "
                 + " ".join(f"{k}={x[k]} ({x[k + '_bgpct']})" for k in NAMES) + f" cb={x['_cb']} ext20={x['_ext20']}")
    (ROOM / "recognition.txt").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
