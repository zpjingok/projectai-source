"""Run 23 — teacher integrates the 7 students of run 20, then backtest referee. Pilot: palm oil index only.

ZPJ 2026-11-05: "go. 回测的数据可以先用棕榈油 p 指数合约先试跑".
Reads run 20 (kit.py + rooms/*/score.py) read-only. Zero cost. In-sample. Every table is per timeframe.

Entry composite = mean of within-timeframe percentile ranks of 5 parts, all taken at the decision bar (offset 0):
  body (当根顺势实体 / u, ZPJ's eye baseline) + E1 lid_lift + E3 ma20_kiss + E2 gap_retention + E4 drift_dead.
  "story" = the same without body (the 4 parts students found to be ~independent of body).
Referee 1 (exit-free): forward move of every in-trend bar, bucketed by score decile.
Referee 2 (trades): entries where composite crosses its top 10%, stop at the pullback extreme, three exits, vs random
  in-trend entries with the identical stop/exit machinery.
Referee 3 (exit scores): on bars already running in trend, forward move by danger-score quintile.
Writes results.json + REPORT.md next to this file.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RUN20 = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-04_20_学生归纳入场离场_claude"
sys.path.insert(0, str(RUN20))
sys.dont_write_bytecode = True
import kit  # noqa: E402

HERE = Path(__file__).resolve().parent
CID = "tianqin:KQ.i@DCE.p"
TFS = ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"]
WARMUP = 170
H_FWD = (10, 20)
GAP_MAX = 10.0      # an opening jump > 10u is treated as a data glitch, not a gap
TOP_Q = 0.90        # entry trigger: composite crosses its top 10% (per timeframe)
EXIT_Q = 0.95       # danger layer trigger (per timeframe, among running bars)
MA_Q = 0.90         # MA-decay layer trigger
MAX_HOLD = 200
N_RANDOM = 20


def room(name):
    spec = importlib.util.spec_from_file_location("score_" + name, RUN20 / "rooms" / name / "score.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


E1, E2, E3, E4 = (room(r) for r in ("E1_kinematics", "E2_dispersion", "E3_kbar", "E4_path"))
X1, X2, X3 = (room(r) for r in ("X1_dangerK", "X2_ma_decay", "X3_path"))
ENTRY_PARTS = ["body", "E1_lid_lift", "E3_ma20_kiss", "E2_gap_retention", "E4_drift_dead"]
EXIT_PARTS = ["X1_danger", "X3_exhaust", "X2_S1_slow", "X2_S2_fan"]


def rank01(x):
    r = np.empty(len(x))
    r[np.argsort(x, kind="mergesort")] = np.arange(len(x))
    return (r + 0.5) / len(x)


def cluster_se(x, g):
    """SE of mean(x), clustered by g (trading day)."""
    x = np.asarray(x, float)
    if len(x) < 2:
        return float("nan")
    dev = x - x.mean()
    _, inv = np.unique(g, return_inverse=True)
    s = np.bincount(inv, dev)
    return float(np.sqrt((s ** 2).sum()) / len(x))


def series(d, s):
    """All per-bar quantities for direction s. Index-aligned arrays."""
    n, C, O, H, L, u = d["n"], d["C"], d["O"], d["H"], d["L"], d["u"]
    fav = H if s > 0 else -L
    adv = L if s > 0 else -H
    prevC = np.r_[np.nan, C[:-1]]
    prevu = np.r_[np.nan, u[:-1]]
    with np.errstate(invalid="ignore"):
        bad = (H == L) | (np.abs(O - prevC) > GAP_MAX * prevu)
    dt = np.diff(d["T"])
    step = np.median(dt) if len(dt) else 0
    opening = np.r_[True, dt > 1.5 * step]
    out = {"fav": fav, "adv": adv, "bad": bad, "opening": opening, "trend": kit.in_trend(d, s)}
    out["body"] = s * (C - O) / u
    out["E1_lid_lift"] = E1.scores(d, s)["lid_lift"]
    out["E3_ma20_kiss"] = E3.scores(d, s)["ma20_kiss"]
    out["E2_gap_retention"] = E2.scores(d, s)["gap_retention"]
    out["E4_drift_dead"] = E4.scores(d, s)["E4_drift_dead"]
    out["X1_danger"] = X1.scores(d, s)["danger"]
    out["X3_exhaust"] = X3.scores(d, s)["exhaust"]
    x2 = X2.scores(d, s)
    out["X2_S1_slow"] = x2["S1_slow_sync_decel"]
    out["X2_S2_fan"] = x2["S2_fast_fan_fold"]
    out["pivot"] = X3.pullback_extreme(d, s)          # latest confirmed swing extreme, s-signed
    sC = s * C
    for h in H_FWD:
        f = np.full(n, np.nan)
        f[:n - h] = (sC[h:] - sC[:n - h]) / u[:n - h]
        out[f"fwd{h}"] = f
    mfe = np.full(n, np.nan); second = np.full(n, np.nan)
    for t in range(n - 20):
        mfe[t] = (fav[t + 1:t + 21].max() - sC[t]) / u[t]
        second[t] = float(fav[t + 1:t + 21].max() > fav[max(0, t - 2):t + 1].max())
    out["mfe20"] = mfe
    out["second_leg"] = second
    # stop = pullback extreme since the last swing high of the previous 15 bars (E3 geometry), s-signed
    stop = np.full(n, np.nan)
    for t in range(15, n):
        j = t - 15 + int(np.argmax(fav[t - 15:t]))
        stop[t] = adv[j:t + 1].min()
    out["stop0"] = stop
    run = np.full(n, np.nan)
    run[20:] = np.array([fav[t - 9:t + 1].max() for t in range(20, n)]) - sC[:n - 20]
    out["running"] = out["trend"] & (run / u >= 2.0)
    return out


def simulate(d, S, s, entries, variant, thr):
    """One trade per entry (entries already non-overlapping). Returns list of dicts (R units)."""
    C, O, u = d["C"], d["O"], d["u"]
    sC, sO = s * C, s * O
    fav, adv, n = S["fav"], S["adv"], d["n"]
    trades = []
    for t in entries:
        entry = sC[t]; stop = S["stop0"][t]
        R = entry - stop
        if not np.isfinite(R) or R <= 0.05 * u[t]:
            continue
        best = entry; exit_px = None; k = t
        last = min(n - 1, t + (20 if variant == "C_fixed20" else MAX_HOLD))
        for k in range(t + 1, last + 1):
            if adv[k] <= stop:                                    # stopped (gap through -> open)
                exit_px = min(sO[k], stop) if sO[k] < stop else stop
                break
            best = max(best, fav[k])
            if variant != "C_fixed20":
                p = S["pivot"][k]
                if np.isfinite(p) and stop < p < sC[k]:
                    stop = p                                      # trail to the latest confirmed swing
            if variant == "B_layered" and (S["X1_danger"][k] >= thr["X1_danger"] or S["X3_exhaust"][k] >= thr["X3_exhaust"]
                                           or S["X2_S1_slow"][k] >= thr["X2_S1_slow"]):
                exit_px = sC[k]
                break
        if exit_px is None:
            exit_px = sC[k]
        trades.append({"t": int(t), "R": float((exit_px - entry) / R), "mfeR": float((best - entry) / R),
                       "hold": int(k - t), "risk_u": float(R / u[t])})
    return trades


def trade_stats(tr):
    if not tr:
        return {"n": 0}
    R = np.array([x["R"] for x in tr]); M = np.array([x["mfeR"] for x in tr])
    g, l = R[R > 0].sum(), -R[R <= 0].sum()
    return {"n": len(R), "meanR": float(R.mean()), "seR": float(R.std(ddof=1) / np.sqrt(len(R))) if len(R) > 1 else None,
            "medR": float(np.median(R)), "win": float((R > 0).mean()),
            "pfR": float(g / l) if l > 0 else None, "hit1R": float((M >= 1).mean()), "hit2R": float((M >= 2).mean()),
            "hit3R": float((M >= 3).mean()), "hold": float(np.mean([x["hold"] for x in tr])),
            "risk_u": float(np.median([x["risk_u"] for x in tr]))}


def non_overlap(cands, n_hold=MAX_HOLD, gap=10):
    out, last = [], -10 ** 9
    for t in sorted(cands):
        if t - last >= gap:
            out.append(t); last = t
    return out


def per_tf(tf):
    d = kit.load(CID, tf)
    n = d["n"]
    day = d["T"] // 86400
    rows = {k: [] for k in ENTRY_PARTS + EXIT_PARTS + ["fwd10", "fwd20", "mfe20", "second_leg", "s", "t", "day", "opening", "running"]}
    SS = {}
    for s in (1, -1):
        S = series(d, s); SS[s] = S
        ok = S["trend"] & ~S["bad"] & np.isfinite(S["fwd20"]) & np.isfinite(S["mfe20"])
        for k in ENTRY_PARTS:
            ok &= np.isfinite(S[k])
        ok[:WARMUP] = False
        idx = np.where(ok)[0]
        for k in ENTRY_PARTS + EXIT_PARTS + ["fwd10", "fwd20", "mfe20", "second_leg", "opening", "running"]:
            rows[k].append(S[k][idx])
        rows["s"].append(np.full(len(idx), s)); rows["t"].append(idx); rows["day"].append(day[idx])
    R = {k: np.concatenate(v) for k, v in rows.items()}
    m = len(R["t"])
    if m < 300:
        return {"tf": tf, "n_bars": int(n), "n_trend": int(m), "skipped": "too few in-trend bars"}
    P = {k: rank01(R[k]) for k in ENTRY_PARTS}
    comp = np.mean([P[k] for k in ENTRY_PARTS], axis=0)
    story = np.mean([P[k] for k in ENTRY_PARTS[1:]], axis=0)
    f10, g = R["fwd10"], R["day"]
    base = float(f10.mean())
    res = {"tf": tf, "n_bars": int(n), "n_trend": m, "days": int(len(np.unique(g))), "base_fwd10": base,
           "base_fwd20": float(R["fwd20"].mean()), "base_mfe20": float(R["mfe20"].mean())}

    def top(score, q=TOP_Q, mask=None):
        sel = score >= np.quantile(score, q)
        if mask is not None:
            sel &= mask
        x = f10[sel]
        return {"n": int(sel.sum()), "fwd10": float(x.mean()), "minus_base": float(x.mean() - base),
                "se": cluster_se(x, g[sel]), "fwd20": float(R["fwd20"][sel].mean()), "mfe20": float(R["mfe20"][sel].mean())}

    res["top10"] = {"composite": top(comp), "story_only": top(story), "body_only": top(P["body"])}
    for k in ENTRY_PARTS[1:]:
        res["top10"][k] = top(P[k])
    dec = np.minimum((comp * 10).astype(int), 9)
    res["deciles_composite"] = [float(f10[dec == i].mean()) for i in range(10)]
    decb = np.minimum((P["body"] * 10).astype(int), 9)
    res["deciles_body"] = [float(f10[decb == i].mean()) for i in range(10)]
    res["spearman_deciles"] = float(np.corrcoef(np.arange(10), rank01(np.array(res["deciles_composite"])))[0, 1])
    # increment of story beyond body: within body quintile, story top half minus bottom half
    bq = np.minimum((P["body"] * 5).astype(int), 4)
    resid = f10.copy()
    hi = np.zeros(m, bool)
    for q in range(5):
        sel = bq == q
        resid[sel] -= f10[sel].mean()
        hi[sel] = story[sel] >= np.median(story[sel])
    diff = resid[hi].mean() - resid[~hi].mean()
    res["story_increment_within_body"] = {"diff_fwd10": float(diff),
                                          "se": float(np.hypot(cluster_se(resid[hi], g[hi]), cluster_se(resid[~hi], g[~hi])))}
    # leave-one-out on the composite
    full_top = res["top10"]["composite"]["minus_base"]
    loo = {}
    for k in ENTRY_PARTS:
        c2 = np.mean([P[j] for j in ENTRY_PARTS if j != k], axis=0)
        loo[k] = float(full_top - top(c2)["minus_base"])
    res["leave_one_out_contribution"] = loo
    if tf not in ("1d", "2d"):
        res["top10_composite_non_opening"] = top(comp, mask=~R["opening"].astype(bool))

    # ---- referee 3: exit scores on running bars
    run = R["running"].astype(bool)
    ex = {}
    for k in EXIT_PARTS:
        x = R[k][run]; y = f10[run]; sl = R["second_leg"][run]; gg = g[run]
        okk = np.isfinite(x)
        x, y, sl, gg = x[okk], y[okk], sl[okk], gg[okk]
        if len(x) < 200:
            continue
        q = np.minimum((rank01(x) * 5).astype(int), 4)
        ex[k] = {"n": int(len(x)), "quintile_fwd10": [float(y[q == i].mean()) for i in range(5)],
                 "quintile_second_leg": [float(sl[q == i].mean()) for i in range(5)],
                 "top_minus_bottom": float(y[q == 4].mean() - y[q == 0].mean()),
                 "se": float(np.hypot(cluster_se(y[q == 4], gg[q == 4]), cluster_se(y[q == 0], gg[q == 0])))}
    res["exit_scores"] = ex

    # ---- referee 2: trades
    thr_comp = float(np.quantile(comp, TOP_Q))
    thr = {}
    for k, qq in (("X1_danger", EXIT_Q), ("X3_exhaust", EXIT_Q), ("X2_S1_slow", MA_Q)):
        x = R[k][run]; x = x[np.isfinite(x)]
        thr[k] = float(np.quantile(x, qq)) if len(x) else np.inf
    trades = {"composite": {}, "random": {}}
    rng = np.random.default_rng(20261105)
    for variant in ("A_struct_trail", "B_layered", "C_fixed20"):
        sig_tr, rnd_tr = [], []
        for s in (1, -1):
            sel = R["s"] == s
            tt, cc = R["t"][sel], comp[sel]
            full = np.full(n, -1.0); full[tt] = cc
            prev = np.r_[-1.0, full[:-1]]
            cands = np.where((full >= thr_comp) & (prev < thr_comp))[0]
            ent = non_overlap(cands)
            sig_tr += simulate(d, SS[s], s, ent, variant, thr)
            for _ in range(N_RANDOM):
                pick = rng.choice(tt, size=min(len(ent), len(tt)), replace=False)
                rnd_tr += simulate(d, SS[s], s, non_overlap(pick), variant, thr)
        trades["composite"][variant] = trade_stats(sig_tr)
        st = trade_stats(rnd_tr)
        if st.get("n"):
            st["n_per_run"] = st["n"] / N_RANDOM
        trades["random"][variant] = st
    res["trades"] = trades
    res["thresholds"] = {"composite_top10": thr_comp, **thr}
    return res


def fmt(x, nd=2):
    return "—" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:+.{nd}f}" if isinstance(x, float) else str(x)


def report(out):
    L = ["# Run 23 — 7 个学生整合 + 回测裁判（试跑：棕榈油指数 KQ.i@DCE.p）", "",
         f"生成：{out['generated_at']}。零成本、样本内、每个周期单独报。读 run 20 的 kit + 学生 score.py，只读。", "",
         "## 1. 入场：分数最高的 10% vs 趋势里随便一根（后 10 根顺势走了多少 u）", "",
         "| 周期 | 趋势K数 | 天数 | 随便一根 | 整合分前10% | ±SE | 只用实体前10% | 只用故事前10% | 故事在实体之外的增量 | ±SE | 十档单调性 |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in out["tfs"]:
        if r.get("skipped"):
            L.append(f"| {r['tf']} | {r['n_trend']} | — | 跳过（太少） | | | | | | | |"); continue
        t = r["top10"]; inc = r["story_increment_within_body"]
        L.append(f"| {r['tf']} | {r['n_trend']:,} | {r['days']} | {fmt(r['base_fwd10'])} | {fmt(t['composite']['fwd10'])} | {r['top10']['composite']['se']:.2f} | "
                 f"{fmt(t['body_only']['fwd10'])} | {fmt(t['story_only']['fwd10'])} | {fmt(inc['diff_fwd10'])} | {inc['se']:.2f} | {r['spearman_deciles']:+.2f} |")
    L += ["", "整合分 = 实体 + E1 盖板掀开 + E3 回调底吻 MA20 + E2 长扇撑住 + E4 回调没方向（各自在本周期内排名后取平均）。"
          "故事 = 去掉实体的 4 个。增量 = 实体分 5 档、每档内故事高一半减低一半的后 10 根走势。十档单调性 = 十档均值和档位的秩相关（+1 = 完全越高越好）。", "",
          "### 每个学生对整合分的贡献（去掉他以后，前 10% 少了多少 u；正 = 他有用）", "",
          "| 周期 | " + " | ".join(ENTRY_PARTS) + " |", "|---|" + "---|" * len(ENTRY_PARTS)]
    for r in out["tfs"]:
        if r.get("skipped"):
            continue
        L.append(f"| {r['tf']} | " + " | ".join(fmt(r["leave_one_out_contribution"][k]) for k in ENTRY_PARTS) + " |")
    L += ["", "### 每个分数单独取前 10%（后 10 根，u）", "", "| 周期 | " + " | ".join(ENTRY_PARTS) + " |", "|---|" + "---|" * len(ENTRY_PARTS)]
    for r in out["tfs"]:
        if r.get("skipped"):
            continue
        t = r["top10"]
        L.append(f"| {r['tf']} | " + " | ".join(fmt(t["body_only" if k == "body" else k]["minus_base"]) for k in ENTRY_PARTS) + " |")
    L += ["", "（这张表是减去'随便一根'之后的。）", "",
          "### 附注：去掉开盘第一根以后，整合分前 10% 减随便一根（ZPJ 说主表不分开盘，这里只留一行核对）", "",
          "| 周期 | 全部 | 去掉开盘K |", "|---|---|---|"]
    for r in out["tfs"]:
        if r.get("skipped") or "top10_composite_non_opening" not in r:
            continue
        L.append(f"| {r['tf']} | {fmt(r['top10']['composite']['minus_base'])} | {fmt(r['top10_composite_non_opening']['minus_base'])} |")
    L += ["", "## 2. 交易：整合分刚进入前 10% 就进场，止损放回调极值，按 R 算", "",
          "A = 结构止损 + 跟到最近确认的摆动点；B = A + 危险K层（X1 danger 或 X3 exhaust ≥ 95% 分位）+ 均线层（X2 S1 ≥ 90% 分位），收盘走；C = 只放初始结构止损，拿 20 根。",
          "对照 = 趋势里随机进场，同样的止损和离场，重复 20 次取合计。", "",
          "| 周期 | 离场 | 笔数 | 平均R | ±SE | 中位R | 胜率 | PF(R) | 到1R | 到2R | 到3R | 平均持有 | 止损中位(u) | 随机：平均R | 随机：PF | 随机：到2R |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in out["tfs"]:
        if r.get("skipped"):
            continue
        for v in ("A_struct_trail", "B_layered", "C_fixed20"):
            a = r["trades"]["composite"][v]; b = r["trades"]["random"][v]
            if not a.get("n"):
                continue
            L.append(f"| {r['tf']} | {v[0]} | {a['n']} | {fmt(a['meanR'])} | {a['seR']:.2f} | {fmt(a['medR'])} | {a['win']:.0%} | {a['pfR']:.2f} | {a['hit1R']:.0%} | {a['hit2R']:.0%} | {a['hit3R']:.0%} | "
                     f"{a['hold']:.0f} | {a['risk_u']:.2f} | {fmt(b.get('meanR'))} | {fmt(b.get('pfR'))} | {b.get('hit2R', float('nan')):.0%} |")
    L += ["", "## 3. 离场分数：已经顺势走了一段的 K，按危险分分 5 档，之后 10 根顺着原方向走多少 u（负 = 该走）", "",
          "| 周期 | 分数 | K数 | 最低档 | 2 | 3 | 4 | 最高档 | 最高−最低 | ±SE | 最高档'第二段'概率 | 最低档'第二段'概率 |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in out["tfs"]:
        if r.get("skipped"):
            continue
        for k, e in r["exit_scores"].items():
            q = e["quintile_fwd10"]
            L.append(f"| {r['tf']} | {k} | {e['n']:,} | " + " | ".join(fmt(x) for x in q) + f" | {fmt(e['top_minus_bottom'])} | {e['se']:.2f} | "
                     f"{e['quintile_second_leg'][4]:.0%} | {e['quintile_second_leg'][0]:.0%} |")
    L += ["", "'第二段' = 之后 20 根里又创出新的顺势极值。", "",
          "## 口径", "- 趋势 = kit.in_trend（MA20 在 MA60 顺势一侧且 MA60 顺势倾斜）。剔除平 K（H=L）和开盘跳 >10u 的毛刺。",
          "- 分数排名在本周期全部样本内做（单调变换，样本内）；相邻 K 前向走势重叠，±SE 按交易日聚类。",
          "- 入场在信号 K 收盘；止损 = 前 15 根顺势极点之后到当根的逆向极值；止损被跳空穿过按开盘价算。最多拿 200 根。",
          "- 只试跑了棕榈油指数一个品种；结论不能外推到别的品种。"]
    return "\n".join(L) + "\n"


def main():
    out = {"generated_at": datetime.now(timezone.utc).isoformat(), "contract": CID, "params": {
        "TOP_Q": TOP_Q, "EXIT_Q": EXIT_Q, "MA_Q": MA_Q, "GAP_MAX_u": GAP_MAX, "MAX_HOLD": MAX_HOLD, "N_RANDOM": N_RANDOM},
        "tfs": []}
    for tf in TFS:
        r = per_tf(tf)
        out["tfs"].append(r)
        print(tf, "done", r.get("n_trend"))
    (HERE / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    (HERE / "REPORT.md").write_text(report(out), encoding="utf-8")


if __name__ == "__main__":
    main()
