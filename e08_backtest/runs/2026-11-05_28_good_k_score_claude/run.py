"""Run 28 — good K as a SCORE (added, not AND), recognition first, then the palm test again.

ZPJ 2026-11-05: "我觉得是不是总结的不对，不应该是这个结果". Check (run 27 recognition_check.py): run 27's good-K rule
(K1 AND K2 AND K3 AND K4) recognised only 39% of ZPJ's own 94 good-K picks — the AND threw most of them away,
against the project's own rule (scores are added as percentile means, run 23).

good-K score(t) = mean of within-dataset in-trend percentiles of 5 parts, bar t only, s-signed:
  body (u) · close location in the bar · shortness of the wick against the trend · take-back (close minus the higher
  body top of the 2 bars before, u) · breakout (close minus the trend-side extreme of the 5 bars before, u)
Part A (all 0010 datasets): does the score rank ZPJ's picks high? AUC vs all in-trend bars and vs 'solid' lookalikes,
  share of picks in the score's top 10% / 20%.
Part B (palm index, all timeframes): run 27's comparison with the score instead of the AND rule.
Reads run 20 / 23 / 25 / 27 code read-only. Zero cost, in-sample, per timeframe.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RUNS = PROJECT_ROOT / "e08_backtest" / "runs"
sys.path.insert(0, str(RUNS / "2026-11-04_20_学生归纳入场离场_claude"))
sys.dont_write_bytecode = True
import kit  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


R23 = _load("run23", RUNS / "2026-11-05_23_整合裁判_棕榈油试跑_claude" / "run.py")
R25 = _load("run25", RUNS / "2026-11-05_25_entry_gates_ma20_exit_claude" / "run.py")

HERE = Path(__file__).resolve().parent
CID, TFS, WARMUP, N_RANDOM = R23.CID, R23.TFS, R23.WARMUP, R23.N_RANDOM
STORY = ["E1_lid_lift", "E3_ma20_kiss", "E2_gap_retention", "E4_drift_dead"]
KPARTS = ["body", "clv", "clean", "takeback", "break5"]
KLAB = {"body": "实体", "clv": "收盘位置", "clean": "逆向影线短", "takeback": "收回前 2 根", "break5": "过前 5 根极值"}
BG_Q, GK_Q = 0.80, 0.90
EXITS = ("A_struct_trail", "C_fixed20", "D1_ma20_half")
SETS = [("story_top10", "只看均线（前10%）"), ("gk_top10", "只看好K分（前10%）"), ("bg_gk", "均线背景 + 好K分前10%"),
        ("bg_gk_young", "均线背景 + 好K分前10% + 均线没拉开"), ("sum_top10", "均线分 + 好K分 相加前10%")]


def kparts(d, s):
    O, H, L, C, u, m = d["O"], d["H"], d["L"], d["C"], d["u"], d["ma"]
    oS, cS = s * O, s * C
    hiS, loS = (H, L) if s > 0 else (-L, -H)
    rng = hiS - loS
    top = np.maximum(oS, cS)
    lag = lambda x, k=1: np.r_[np.full(k, np.nan), x[:-k]]
    with np.errstate(invalid="ignore", divide="ignore"):
        ext5 = np.fmax.reduce([lag(hiS, k) for k in range(1, 6)])
        return {"body": (cS - oS) / u, "clv": (cS - loS) / rng, "clean": -(hiS - top) / rng,
                "takeback": (cS - np.fmax(lag(top), lag(top, 2))) / u, "break5": (cS - ext5) / u,
                "young": s * (m[20] - m[60]) / u,
                "v20_3": np.r_[np.full(3, np.nan), s * (m[20][3:] - m[20][:-3]) / 3]}


def pct_in(pool_sorted, v):
    return np.searchsorted(pool_sorted, v, side="right") / max(1, len(pool_sorted))


def part_a():
    """Recognition on ZPJ's 0010 picks, every dataset they live on."""
    samples = [x for x in kit.entry_samples() if x["study"] == "0010"]
    by = defaultdict(list)
    for x in samples:
        by[(x["contract_id"], x["tf"])].append(x)
    picks, trend_scores, solid_scores = [], [], []
    for (cid, tf), xs in by.items():
        try:
            d = kit.load(cid, tf)
        except Exception:
            continue
        P, OK = {}, {}
        for s in (1, -1):
            K = kparts(d, s)
            ok = kit.in_trend(d, s) & np.all([np.isfinite(K[k]) for k in KPARTS], axis=0)
            ok[:WARMUP] = False
            P[s], OK[s] = K, ok
        pools = {k: np.sort(np.concatenate([P[s][k][OK[s]] for s in (1, -1)])) for k in KPARTS}
        if len(pools["body"]) < 200:
            continue
        near = defaultdict(set)
        for x in xs:
            t = kit.bar_index(d, x["t"])
            near[x["s"]].update(range(t - 10, t + 11))
        for s in (1, -1):
            sc = np.mean([pct_in(pools[k], P[s][k]) for k in KPARTS], axis=0)
            pb, pc = pct_in(pools["body"], P[s]["body"]), pct_in(pools["clv"], P[s]["clv"])
            idx = np.where(OK[s])[0]
            idx = idx[[i not in near[s] for i in idx]]
            trend_scores.append(sc[idx])
            solid_scores.append(sc[idx][(pb[idx] >= 0.8) & (pc[idx] >= 0.8)])
            for x in xs:
                if x["s"] != s:
                    continue
                t = kit.bar_index(d, x["t"])
                if t < WARMUP or t >= d["n"] or not np.isfinite(sc[t]):
                    continue
                picks.append({"id": x["id"], "tf": tf, "score": float(sc[t]),
                              **{k: float(pct_in(pools[k], P[s][k][t])) for k in KPARTS}})
    tr, so = np.concatenate(trend_scores), np.concatenate(solid_scores)
    ps = np.array([p["score"] for p in picks])
    q90, q80 = np.quantile(tr, 0.9), np.quantile(tr, 0.8)
    return {"n_picks": len(picks), "auc_vs_trend": float(kit.auc(ps, tr)), "auc_vs_solid": float(kit.auc(ps, so)),
            "share_top10": float(np.mean(ps >= q90)), "share_top20": float(np.mean(ps >= q80)),
            "part_median_pct": {k: float(np.median([p[k] for p in picks])) for k in KPARTS},
            "by_group": {g: float(np.mean([p["score"] >= q90 for p in picks if tfg(p["tf"]) == g]))
                         for g in ("1m-15m", "30m-240m", "1d+")}}


def tfg(tf):
    return "1m-15m" if tf in ("1m", "3m", "5m", "10m", "15m") else "30m-240m" if tf in ("30m", "60m", "120m", "240m") else "1d+"


def part_b(tf):
    d = kit.load(CID, tf)
    n, day = d["n"], d["T"] // 86400
    keep = STORY + ["fwd10", "fwd20"]
    rows = {k: [] for k in keep + KPARTS + ["young", "s", "t", "day"]}
    SS, GG = {}, {}
    for s in (1, -1):
        S = R23.series(d, s); K = kparts(d, s)
        SS[s], GG[s] = S, K
        ok = S["trend"] & ~S["bad"] & np.isfinite(S["fwd20"]) & np.isfinite(S["mfe20"])
        for k in STORY:
            ok &= np.isfinite(S[k])
        for k in KPARTS:
            ok &= np.isfinite(K[k])
        ok[:WARMUP] = False
        idx = np.where(ok)[0]
        for k in keep:
            rows[k].append(S[k][idx])
        for k in KPARTS + ["young"]:
            rows[k].append(K[k][idx])
        rows["s"].append(np.full(len(idx), s)); rows["t"].append(idx); rows["day"].append(day[idx])
    R = {k: np.concatenate(v) for k, v in rows.items()}
    m = len(R["t"])
    if m < 300:
        return {"tf": tf, "n_trend": int(m), "skipped": "too few in-trend bars"}
    rk = R23.rank01
    story = np.mean([rk(R[k]) for k in STORY], axis=0)
    gk = np.mean([rk(R[k]) for k in KPARTS], axis=0)
    bg = story >= np.quantile(story, BG_Q)
    gtop = gk >= np.quantile(gk, GK_Q)
    young = R["young"] <= np.median(R["young"])
    both = (rk(story) + rk(gk)) / 2
    masks = {"story_top10": story >= np.quantile(story, 0.9), "gk_top10": gtop, "bg_gk": bg & gtop,
             "bg_gk_young": bg & gtop & young, "sum_top10": both >= np.quantile(both, 0.9)}
    f10, g = R["fwd10"], R["day"]
    base = float(f10.mean())
    res = {"tf": tf, "n_trend": m, "base_fwd10": base, "corr_story_gk": float(np.corrcoef(story, gk)[0, 1])}

    def grp(sel):
        x = f10[sel]
        if sel.sum() < 20:
            return {"n": int(sel.sum())}
        return {"n": int(sel.sum()), "minus_base": float(x.mean() - base), "se": R23.cluster_se(x, g[sel])}

    res["bars"] = {k: grp(v) for k, v in masks.items()}
    rng = np.random.default_rng(20261105)
    trades = {}
    for name, mask in masks.items():
        ent, bgpool = {}, {}
        for s in (1, -1):
            sel = R["s"] == s
            tt = R["t"][sel]
            full = np.zeros(n, bool); full[tt[mask[sel]]] = True
            ent[s] = R23.non_overlap(R25.triggers(full))
            bgpool[s] = tt[bg[sel]]
        trades[name] = {}
        for variant in EXITS:
            sig, rnd = [], []
            for s in (1, -1):
                sig += R25.run_exit(d, SS[s], GG[s], s, ent[s], variant, {})
                for _ in range(N_RANDOM if ent[s] else 0):
                    pick = rng.choice(bgpool[s], size=min(len(ent[s]), len(bgpool[s])), replace=False)
                    rnd += R25.run_exit(d, SS[s], GG[s], s, R23.non_overlap(pick), variant, {})
            trades[name][variant] = {"signal": R23.trade_stats(sig), "random_background": R23.trade_stats(rnd)}
    res["trades"] = trades
    return res


def f(x, nd=2):
    return "—" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:+.{nd}f}"


def cell(gr):
    return f"n={gr.get('n', 0)}" if gr.get("n", 0) < 20 else f"{f(gr['minus_base'])} ±{gr['se']:.2f} (n={gr['n']:,})"


def report(out):
    a = out["recognition"]
    L = ["# Run 28 — 好 K 改成打分（相加，不叠条件），先认样本，再重测棕榈油", "",
         f"生成：{out['generated_at']}。零成本、样本内、每个周期单独报。", "",
         "起因：run 27 的好 K 规则（四个条件同时满足）只认出 ZPJ 自己 94 个好 K 里的 **39%**。", "",
         "好 K 分 = 5 样在本数据集趋势 K 里的百分位取平均：" + "、".join(KLAB[k] for k in KPARTS) + "。", "",
         "## A. 好 K 分认不认得出 ZPJ 的好 K（0010 全部样本）", "",
         f"- 样本 {a['n_picks']} 个。AUC：对全部趋势 K **{a['auc_vs_trend']:.2f}**；对'形状一样结实但没被选'的 K {a['auc_vs_solid']:.2f}（0.5 = 分不开）。",
         f"- ZPJ 的好 K 落在好 K 分前 10% 的比例：**{a['share_top10']:.0%}**；前 20%：{a['share_top20']:.0%}（规则版只有 39%）。",
         f"- 分周期组（前 10%）：{ {k: f'{v:.0%}' for k, v in a['by_group'].items()} }",
         "- 每样东西的中位百分位：" + "、".join(f"{KLAB[k]} {v * 100:.0f}" for k, v in a["part_median_pct"].items()), "",
         "## B. 棕榈油：后 10 根比随便一根多走多少 u（±SE 按交易日聚类）", "",
         "| 周期 | 均线分和好K分的相关 | " + " | ".join(l for _, l in SETS) + " |", "|---|---|" + "---|" * len(SETS)]
    T = [r for r in out["tfs"] if not r.get("skipped")]
    for r in T:
        L.append(f"| {r['tf']} | {r['corr_story_gk']:+.2f} | " + " | ".join(cell(r["bars"][k]) for k, _ in SETS) + " |")
    for v, nm in (("A_struct_trail", "A = 结构止损 + 跟摆动点"), ("C_fixed20", "C = 只放初始止损，拿 20 根"), ("D1_ma20_half", "D1 = A + MA20 速度掉一半就走")):
        L += ["", f"## B2. 交易（离场 {nm}）；随机 = 在均线背景的 K 里随机进场，重复 20 次", "",
              "| 周期 | 进场 | 笔数 | 平均R | ±SE | 胜率 | PF(R) | 随机（背景）平均R |", "|---|---|---|---|---|---|---|---|"]
        for r in T:
            for k, lab in SETS:
                x = r["trades"][k][v]["signal"]; y = r["trades"][k][v]["random_background"]
                if not x.get("n"):
                    continue
                L.append(f"| {r['tf']} | {lab} | {x['n']} | {f(x['meanR'])} | {(x['seR'] or float('nan')):.2f} | {x['win']:.0%} | {(x['pfR'] or float('nan')):.2f} | {f(y.get('meanR'))} |")
    L += ["", "## 口径", "- 均线背景 = 学生均线故事分前 20%；均线没拉开 = MA20−MA60 低于中位数；其余机器同 run 23 / 25 / 27。只跑了棕榈油指数。"]
    return "\n".join(L) + "\n"


def main():
    out = {"generated_at": datetime.now(timezone.utc).isoformat(), "contract": CID, "recognition": part_a(), "tfs": []}
    print("recognition", json.dumps(out["recognition"], ensure_ascii=False), flush=True)
    for tf in TFS:
        out["tfs"].append(part_b(tf))
        print(tf, "done", flush=True)
    (HERE / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    (HERE / "REPORT.md").write_text(report(out), encoding="utf-8")


if __name__ == "__main__":
    main()
