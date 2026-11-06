"""Run 39 — ZPJ's daily aesthetic labels (每日审美复核): single numbers vs whole shape vs dynamic relationships (not a backtest).

ZPJ 2026-11-06: the aesthetic review is the same job as our sample studies; his eye reads "动态关系变化" — not one number,
but how numbers change over time and relative to each other. "你先研究一下吧."
Labels: strategy-research-v2/AES-审美复核/labels.jsonl (read-only), undo events removed, last label per candidate,
like vs dislike (unsure dropped), one per (contract, tf, bar, direction). The judged bar = candidate time.
Three descriptions of the same chart (direction-adjusted, u of the judged bar, bars <= t only):
  BASE   the 17 numbers the workbench stored with each candidate (single-number view)
  SHAPE  over the last 40 bars, at 12 lags: slopes of MA5/10/20/35/60, gaps MA5-10/10-20/20-35/35-60, close-MA20
  REL    relationships between those numbers: for each neighbour pair (fast, slow) the lead in bars at which the fast
         MA's slope best matches the slow one, that match strength, which one turned toward the trade first (bars),
         gap speed and gap acceleration, slope difference now and 5 bars ago; plus each MA's bars since it turned
Models: ridge logistic (numpy) on each view and on SHAPE+REL, and k-nearest-neighbours on SHAPE (similar charts vote).
Test: time-ordered — train on the earlier 70% of labels by label time, test on the later 30% (and a 50/50 check).
Per dislike reason: which relationships differ most from liked charts (descriptive).
Writes results.json + REPORT.md (Chinese)."""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "2026-11-04_20_学生归纳入场离场_claude"))
sys.dont_write_bytecode = True
import kit  # noqa: E402

LABELS = PROJECT / "strategy-research-v2" / "AES-审美复核" / "labels.jsonl"
MAS = (5, 10, 20, 35, 60)
PAIRS = [(5, 10), (10, 20), (20, 35), (35, 60)]
LAGS = [40, 32, 24, 16, 12, 8, 6, 4, 3, 2, 1, 0]
WARM = 110
REASON_MIN = 50


def load_labels():
    ev = [json.loads(l) for l in LABELS.read_text(encoding="utf-8").splitlines() if l.strip()]
    undone = {e["target_event_id"] for e in ev if e.get("action") == "undo"}
    last = {}
    for e in ev:
        if e.get("action") == "label" and e["event_id"] not in undone:
            last[e["candidate"]["id"]] = e
    out, seen = [], set()
    for e in sorted(last.values(), key=lambda e: e["created_at"]):
        if e["label"] not in ("like", "dislike"):
            continue
        c = e["candidate"]
        k = (c["contract_id"], c["timeframe"], c["time"], c["direction"])
        if k in seen:
            continue
        seen.add(k)
        out.append(e)
    return out


def turned_age(v, i, cap=40):
    """Bars since the slope series v last turned from <=0 to >0, looking back from i (cap if none / not positive now)."""
    if not v[i] > 0:
        return float(cap)
    for k in range(1, cap):
        if v[i - k] <= 0:
            return float(k - 1)
    return float(cap)


def views(d, s, i):
    u = d["u"][i]
    M = {p: s * d["ma"][p] for p in MAS}
    C = s * d["C"]
    sl = {p: np.r_[np.nan, np.diff(M[p])] / u for p in MAS}
    gap = {ab: (M[ab[0]] - M[ab[1]]) / u for ab in PAIRS}
    pos20 = (C - M[20]) / u
    shape = [sl[p][i - lg] for p in MAS for lg in LAGS] + [gap[ab][i - lg] for ab in PAIRS for lg in LAGS] + [pos20[i - lg] for lg in LAGS]
    rel = []
    for a, b in PAIRS:
        y = sl[b][i - 19:i + 1]
        best_k, best_r = 0, -2.0
        for k in range(0, 9):
            x = sl[a][i - 19 - k:i + 1 - k]
            if np.std(x) > 0 and np.std(y) > 0:
                r = float(np.corrcoef(x, y)[0, 1])
                if r > best_r:
                    best_k, best_r = k, r
        g = gap[(a, b)]
        gv_now, gv_prev = g[i] - g[i - 5], g[i - 5] - g[i - 10]
        rel += [float(best_k), best_r, turned_age(sl[b], i) - turned_age(sl[a], i), gv_now, gv_now - gv_prev,
                sl[a][i] - sl[b][i], sl[a][i - 5] - sl[b][i - 5]]
    rel += [turned_age(sl[p], i) for p in MAS]
    return np.array(shape, float), np.array(rel, float)


REL_NAMES = []
for a, b in PAIRS:
    REL_NAMES += [f"lead_{a}_{b}", f"match_{a}_{b}", f"turn_order_{a}_{b}", f"gapv_{a}_{b}", f"gapacc_{a}_{b}",
                  f"slopediff_{a}_{b}", f"slopediff5_{a}_{b}"]
REL_NAMES += [f"turn_age_{p}" for p in MAS]
REL_ZH = {"lead": "MA{a} 的斜率领先 MA{b} 几根", "match": "MA{a} 和 MA{b} 斜率走势的吻合度", "turn_order": "MA{a} 比 MA{b} 早几根拐向顺势",
          "gapv": "MA{a}−MA{b} 间距 5 根变化（+ 张开 / − 收拢）", "gapacc": "MA{a}−MA{b} 间距变化在加速吗",
          "slopediff": "MA{a} 比 MA{b} 陡多少（现在）", "slopediff5": "MA{a} 比 MA{b} 陡多少（5 根前）"}


def rel_zh(name):
    parts = name.split("_")
    if parts[0] == "turn" and parts[1] == "age":
        return f"MA{parts[2]} 拐向顺势后过了几根"
    key = "_".join(parts[:-2])
    return REL_ZH[key].format(a=parts[-2], b=parts[-1])


def build():
    labs = load_labels()
    base_names = sorted(set.intersection(*(set(e["candidate"]["features"]) for e in labs)))
    by_ds = defaultdict(list)
    for j, e in enumerate(labs):
        by_ds[(e["candidate"]["contract_id"], e["candidate"]["timeframe"])].append(j)
    rows, skipped = [], Counter()
    for (cid, tf), js in sorted(by_ds.items()):
        try:
            d = kit.load(cid, tf)
        except Exception as ex:  # noqa: BLE001
            skipped[f"load {type(ex).__name__}"] += len(js)
            continue
        for j in js:
            e = labs[j]
            c = e["candidate"]
            i = kit.bar_index(d, c["time"])
            if i < WARM or d["T"][i] != c["time"]:
                skipped["bar missing / too early"] += 1
                continue
            s = 1 if c["direction"] == "long" else -1
            shp, rel = views(d, s, i)
            base = np.array([float(c["features"][k]) if c["features"][k] is not None else np.nan for k in base_names], float)
            if not (np.isfinite(shp).all() and np.isfinite(rel).all() and np.isfinite(base).all()):
                skipped["NaN in window (gap / warm-up)"] += 1
                continue
            rows.append({"y": 1 if e["label"] == "like" else 0, "reason": e.get("reason"), "at": e["created_at"], "tf": tf,
                         "group": kit.tf_group(tf) if tf in kit.TF_GROUP or tf.endswith("d") else "1d+", "cid": cid,
                         "src": e.get("queue_source"), "base": base, "shape": shp, "rel": rel})
    return rows, skipped, base_names


def ridge_logit(Xtr, ytr, Xte, lam=1.0, iters=600, lr=0.1):
    mu, sd = Xtr.mean(0), Xtr.std(0)
    sd[sd < 1e-9] = 1
    A, B = (Xtr - mu) / sd, (Xte - mu) / sd
    A, B = np.clip(A, -6, 6), np.clip(B, -6, 6)
    w, b = np.zeros(A.shape[1]), 0.0
    n = len(A)
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(A @ w + b)))
        g = A.T @ (p - ytr) / n + lam * w / n
        w -= lr * g
        b -= lr * (p - ytr).mean()
    return B @ w + b


def knn(Xtr, ytr, Xte, k=25):
    mu, sd = Xtr.mean(0), Xtr.std(0)
    sd[sd < 1e-9] = 1
    A, B = np.clip((Xtr - mu) / sd, -6, 6), np.clip((Xte - mu) / sd, -6, 6)
    D = ((B[:, None, :] - A[None]) ** 2).sum(2)
    nn = np.argsort(D, 1)[:, :k]
    return ytr[nn].mean(1)


def auc(score, y):
    pos, neg = score[y == 1], score[y == 0]
    if not len(pos) or not len(neg):
        return float("nan")
    allv = np.r_[pos, neg]
    r = np.empty(len(allv))
    r[np.argsort(allv, kind="mergesort")] = np.arange(1, len(allv) + 1)
    # ties: average ranks
    _, inv, cnt = np.unique(allv, return_inverse=True, return_counts=True)
    sums = np.bincount(inv, r)
    r = (sums / cnt)[inv]
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def evaluate(rows, frac):
    n = len(rows)
    cut = int(n * frac)
    tr, te = rows[:cut], rows[cut:]
    y_tr, y_te = np.array([r["y"] for r in tr]), np.array([r["y"] for r in te])
    X = lambda rs, key: np.array([r[key] for r in rs])
    XS = lambda rs: np.hstack([X(rs, "shape"), X(rs, "rel")])
    scores = {"base_logit": ridge_logit(X(tr, "base"), y_tr, X(te, "base")),
              "shape_logit": ridge_logit(X(tr, "shape"), y_tr, X(te, "shape"), lam=5.0),
              "rel_logit": ridge_logit(X(tr, "rel"), y_tr, X(te, "rel")),
              "shape_rel_logit": ridge_logit(XS(tr), y_tr, XS(te), lam=5.0),
              "shape_knn": knn(X(tr, "shape"), y_tr, X(te, "shape")),
              "all_logit": ridge_logit(np.hstack([X(tr, "base"), XS(tr)]), y_tr, np.hstack([X(te, "base"), XS(te)]), lam=5.0)}
    res = {"n_train": len(tr), "n_test": len(te), "like_share_test": float(y_te.mean()),
           "train_until": tr[-1]["at"][:10], "test_from": te[0]["at"][:10], "auc": {k: auc(v, y_te) for k, v in scores.items()},
           "by_group": {}}
    for g in ["1m-3m", "5m-15m", "30m-240m", "1d+"]:
        m = np.array([r["group"] == g for r in te])
        if m.sum() >= 30 and 0 < y_te[m].mean() < 1:
            res["by_group"][g] = {"n": int(m.sum()), **{k: auc(v[m], y_te[m]) for k, v in scores.items()}}
    return res


def reasons(rows):
    like = np.array([r["rel"] for r in rows if r["y"] == 1])
    out = {}
    for reason, cnt in Counter(r["reason"] for r in rows if r["y"] == 0 and r["reason"]).most_common():
        if cnt < REASON_MIN:
            continue
        R = np.array([r["rel"] for r in rows if r["y"] == 0 and r["reason"] == reason])
        items = []
        for j, name in enumerate(REL_NAMES):
            a = auc(np.r_[R[:, j], like[:, j]], np.r_[np.ones(len(R)), np.zeros(len(like))].astype(int))
            items.append((name, a, float(np.median(R[:, j])), float(np.median(like[:, j]))))
        items.sort(key=lambda x: -abs(x[1] - 0.5))
        out[reason] = {"n": int(cnt), "top": items[:6]}
    return out


def report(rows, skipped, ev70, ev50, rs):
    lab = {"base_logit": "单个数字（工作台存的 17 个数）", "shape_logit": "整段形状（40 根里各均线斜率、间距、价格位置）",
           "rel_logit": "数字之间的动态关系（谁先拐、领先几根、间距收拢速度/加速）", "shape_rel_logit": "整段形状 + 动态关系",
           "shape_knn": "找最像的 25 张你判过的图投票", "all_logit": "全部加在一起"}
    L = ["# Run 39 — 你的每日审美判断：单个数字 vs 整段形状 vs 数字之间的动态关系（不是回测）", "",
         f"- 用你在每日审美复核里的判断（像/不像），撤销过的去掉、每个候选取最后一次，同一张图同一根只算一次：**{len(rows)} 条**"
         f"（像 {sum(r['y'] for r in rows)} / 不像 {sum(1 - r['y'] for r in rows)}）。跳过 {dict(skipped)}。",
         "- **按时间考试**：用你**先**判的那部分学，考你**后**判的那部分（没见过）。AUC：0.5 = 瞎猜，1 = 全对。", ""]
    for name, ev in (("前 70% 学 → 后 30% 考", ev70), ("前 50% 学 → 后 50% 考", ev50)):
        L += [f"## {name}（学到 {ev['train_until']}，考 {ev['test_from']} 之后；考题 {ev['n_test']} 条，其中像 {ev['like_share_test']:.0%}）", "",
              "| 描述方式 | AUC |", "|---|---|"] + [f"| {lab[k]} | **{v:.2f}** |" for k, v in ev["auc"].items()] + [""]
        if ev["by_group"]:
            L += ["分周期组（考题里）：", "", "| 周期组 | 条数 | " + " | ".join(lab[k].split("（")[0] for k in ev["auc"]) + " |",
                  "|---|---|" + "---|" * len(ev["auc"])]
            for g, x in ev["by_group"].items():
                L.append(f"| {g} | {x['n']} | " + " | ".join(f"{x[k]:.2f}" for k in ev["auc"]) + " |")
            L.append("")
    L += ["## 每种“不像”的原因，在动态关系上和“像”最不一样的地方（全部数据，描述性）", "",
          "AUC > 0.5 = 这个原因的图这个量更大；< 0.5 = 更小。括号：这个原因的中位数 / 像的中位数。", ""]
    for reason, x in rs.items():
        L.append(f"**{reason}**（{x['n']} 条）")
        for name, a, mr, ml in x["top"]:
            L.append(f"- {rel_zh(name)}：AUC {a:.2f}（{mr:+.2f} / {ml:+.2f}）")
        L.append("")
    return "\n".join(L) + "\n"


def main():
    rows, skipped, base_names = build()
    rows.sort(key=lambda r: r["at"])
    ev70, ev50 = evaluate(rows, 0.7), evaluate(rows, 0.5)
    rs = reasons(rows)
    out = {"n": len(rows), "skipped": dict(skipped), "base_names": base_names, "rel_names": REL_NAMES,
           "split70": ev70, "split50": ev50, "reasons": rs,
           "src_counts": Counter(r["src"] for r in rows), "tf_counts": Counter(r["tf"] for r in rows)}
    (HERE / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float))
    rep = report(rows, skipped, ev70, ev50, rs)
    (HERE / "REPORT.md").write_text(rep, encoding="utf-8")
    print(rep)


if __name__ == "__main__":
    main()
