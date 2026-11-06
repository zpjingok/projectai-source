"""Run 25 — run 23's integration + three entry gates from ZPJ's verdicts + MA20-slowing exits. Palm oil index only.

ZPJ 2026-11-05: "go" (B+C of the menu). Reads run 20 (kit + rooms) and run 23 (series / simulate / stats) read-only.
Zero cost. In-sample. Every table is per timeframe.

Entry gates, all at the decision bar t, bars <= t only (thresholds fixed from the 10 labeled examples, not tuned here):
  G1 MA20 moves with the trend at t            (05-06 10m "各条 MA 不支持": MA20 -0.17u/bar; OK ones >= +0.15)
  G2 fewer than 3 flat bars (H=L) in t-19..t   (02-06 15m "附近很多平的 K，不活跃": 12 flat; all others 0)
  G3 over t-10..t-1 the pullback side came within 0.4u of MA20
                                               (04-23 / 07-08 "高处缠绕": +0.94 / +0.80u; OK ones <= +0.40u)
Exits added (struct stop as run 23; MA20 speed = 3-bar average, s-signed):
  D1 = A + close-out when MA20 speed falls to half of its peak since entry (from bar t+3)
  D2 = A + close-out when MA20 speed <= 0 (flat or turned)
  E  = initial struct stop only, no swing trail, close-out when MA20 speed <= 0 (tests "hold longer in a running trend")
Writes results.json + REPORT.md next to this file.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RUNS = PROJECT_ROOT / "e08_backtest" / "runs"
sys.path.insert(0, str(RUNS / "2026-11-04_20_学生归纳入场离场_claude"))
sys.dont_write_bytecode = True
import kit  # noqa: E402

_spec = importlib.util.spec_from_file_location("run23", RUNS / "2026-11-05_23_整合裁判_棕榈油试跑_claude" / "run.py")
R23 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R23)

HERE = Path(__file__).resolve().parent
CID, TFS, WARMUP = R23.CID, R23.TFS, R23.WARMUP
TOP_Q, EXIT_Q, MA_Q, MAX_HOLD, N_RANDOM = R23.TOP_Q, R23.EXIT_Q, R23.MA_Q, R23.MAX_HOLD, R23.N_RANDOM
ENTRY_PARTS = R23.ENTRY_PARTS
G3_MAX = 0.4
FLAT_MAX = 3
G3_SENS = (0.2, 0.4, 0.6, 0.8, None)
STALL_MIN = 0.8
EXITS = ("A_struct_trail", "B_layered", "C_fixed20", "D1_ma20_half", "D2_ma20_flat", "E_hold_ma20_flat")


def gate_series(d, S, s):
    """Gate inputs and forward diagnostics for direction s, index-aligned."""
    n, m, u, H, L, C, O = d["n"], d["ma"], d["u"], d["H"], d["L"], d["C"], d["O"]
    sC, fav, adv = s * C, S["fav"], S["adv"]
    out = {}
    v1 = np.r_[np.nan, s * np.diff(m[20])]
    out["v20"] = v1 / u
    raw = adv - s * m[20]                                   # pullback side minus MA20, s-signed
    near = np.full(n, np.nan)
    near[10:] = sliding_window_view(raw, 10).min(axis=1)[:n - 10] / u[10:]
    out["near20"] = near
    fl = np.r_[0, np.cumsum((H == L).astype(int))]
    flat20 = np.full(n, 99)
    flat20[19:] = fl[20:] - fl[:n - 19]
    out["flat20"] = flat20
    g35 = np.sign(s * (m[3] - m[5]))
    chg = np.r_[0, (g35[1:] != g35[:-1]).astype(int)]
    cc = np.r_[0, np.cumsum(chg)]
    cross = np.zeros(n, int)
    cross[11:] = cc[11:n] - cc[1:n - 10]                    # changes at bars t-10..t-1
    out["cross35"] = cross
    wtop = np.full(n, np.nan)
    wtop[10:] = sliding_window_view(fav, 10).max(axis=1)[:n - 10]
    out["breakout"] = (sC > wtop) & (s * (C - O) > 0)
    out["G1"] = v1 > 0
    out["G2"] = flat20 < FLAT_MAX
    out["G3"] = near <= G3_MAX
    out["gate"] = out["G1"] & out["G2"] & out["G3"]
    out["stall"] = (near >= STALL_MIN) & (cross >= 2) & out["breakout"]
    # forward: worst adverse move in 10 bars, and which of -1u / +1u is touched first within 20 bars
    mae = np.full(n, np.nan)
    lo = np.full(n, np.inf)
    first = np.full(n, np.nan)
    for h in range(1, 21):
        a = np.full(n, np.nan); f = np.full(n, np.nan)
        a[:n - h] = adv[h:]; f[:n - h] = fav[h:]
        if h <= 10:
            lo = np.fmin(lo, a)
            if h == 10:
                mae[:n - 10] = ((sC - lo) / u)[:n - 10]
        undecided = np.isnan(first)
        dn = a <= sC - u
        up = f >= sC + u
        first[undecided & dn] = 1.0                         # same bar both -> counted adverse (conservative)
        first[undecided & ~dn & up] = 0.0
    out["mae10"] = mae
    out["adv_first"] = first
    out["v20_3"] = np.r_[np.full(3, np.nan), s * (m[20][3:] - m[20][:-3]) / 3]
    return out


def simulate_ma(d, S, G, s, entries, variant):
    """D1 / D2 / E. Same stop handling as run 23 simulate (stop hit intrabar first, then close-based exit)."""
    sC, sO, u, n = s * d["C"], s * d["O"], d["u"], d["n"]
    fav, adv, v3 = S["fav"], S["adv"], G["v20_3"]
    trades = []
    for t in entries:
        entry = sC[t]; stop = S["stop0"][t]
        R = entry - stop
        if not np.isfinite(R) or R <= 0.05 * u[t]:
            continue
        best = entry; exit_px = None; k = t; peak = v3[t] if np.isfinite(v3[t]) else 0.0
        last = min(n - 1, t + MAX_HOLD)
        for k in range(t + 1, last + 1):
            if adv[k] <= stop:
                exit_px = min(sO[k], stop) if sO[k] < stop else stop
                break
            best = max(best, fav[k])
            if variant != "E_hold_ma20_flat":
                p = S["pivot"][k]
                if np.isfinite(p) and stop < p < sC[k]:
                    stop = p
            peak = max(peak, v3[k]) if np.isfinite(v3[k]) else peak
            if variant == "D1_ma20_half" and k - t >= 3 and peak > 0 and v3[k] <= 0.5 * peak:
                exit_px = sC[k]; break
            if variant in ("D2_ma20_flat", "E_hold_ma20_flat") and v3[k] <= 0:
                exit_px = sC[k]; break
        if exit_px is None:
            exit_px = sC[k]
        trades.append({"t": int(t), "R": float((exit_px - entry) / R), "mfeR": float((best - entry) / R),
                       "hold": int(k - t), "risk_u": float(R / u[t])})
    return trades


def run_exit(d, S, G, s, ent, variant, thr):
    if variant in ("A_struct_trail", "B_layered", "C_fixed20"):
        return R23.simulate(d, S, s, ent, variant, thr)
    return simulate_ma(d, S, G, s, ent, variant)


def triggers(mask):
    prev = np.r_[False, mask[:-1]]
    return np.where(mask & ~prev)[0]


def per_tf(tf):
    d = kit.load(CID, tf)
    n = d["n"]
    day = d["T"] // 86400
    keys = ENTRY_PARTS + ["fwd10", "fwd20", "mae10", "adv_first", "near20", "G1", "G2", "G3", "gate", "stall", "breakout", "running"]
    rows = {k: [] for k in keys + ["s", "t", "day"]}
    SS, GG = {}, {}
    for s in (1, -1):
        S = R23.series(d, s); G = gate_series(d, S, s)
        SS[s], GG[s] = S, G
        ok = S["trend"] & ~S["bad"] & np.isfinite(S["fwd20"]) & np.isfinite(S["mfe20"])
        for k in ENTRY_PARTS:
            ok &= np.isfinite(S[k])
        ok[:WARMUP] = False
        idx = np.where(ok)[0]
        for k in keys:
            rows[k].append((S if k in S and k not in G else G)[k][idx])
        rows["s"].append(np.full(len(idx), s)); rows["t"].append(idx); rows["day"].append(day[idx])
    R = {k: np.concatenate(v) for k, v in rows.items()}
    m = len(R["t"])
    if m < 300:
        return {"tf": tf, "n_bars": int(n), "n_trend": int(m), "skipped": "too few in-trend bars"}
    for k in ("G1", "G2", "G3", "gate", "stall", "breakout", "running"):
        R[k] = R[k].astype(bool)
    P = {k: R23.rank01(R[k]) for k in ENTRY_PARTS}
    comp = np.mean([P[k] for k in ENTRY_PARTS], axis=0)
    thr_comp = float(np.quantile(comp, TOP_Q))
    hi = comp >= thr_comp
    f10, g = R["fwd10"], R["day"]
    base = float(f10.mean())
    res = {"tf": tf, "n_bars": int(n), "n_trend": m, "days": int(len(np.unique(g))), "base_fwd10": base}

    def grp(sel):
        x = f10[sel]
        if sel.sum() < 30:
            return {"n": int(sel.sum())}
        af = R["adv_first"][sel]; af = af[np.isfinite(af)]
        return {"n": int(sel.sum()), "minus_base": float(x.mean() - base), "se": R23.cluster_se(x, g[sel]),
                "mae10": float(np.nanmean(R["mae10"][sel])), "adv_first": float(af.mean()) if len(af) else None}

    # referee 1a: gates on all in-trend bars
    res["pass_rate"] = {k: float(R[k].mean()) for k in ("G1", "G2", "G3", "gate")}
    res["all_gate_pass"] = grp(R["gate"]); res["all_gate_fail"] = grp(~R["gate"])
    # referee 1b: top 10% composite, ungated vs each gate vs all gates
    res["top10"] = {"ungated": grp(hi), "G1": grp(hi & R["G1"]), "G2": grp(hi & R["G2"]), "G3": grp(hi & R["G3"]),
                    "all_gates": grp(hi & R["gate"]), "gate_fail": grp(hi & ~R["gate"])}
    # referee 1c: G3 threshold sensitivity (report only; the locked value is 0.4u)
    res["g3_sensitivity"] = {str(x): grp(hi & R["G1"] & R["G2"] & ((R["near20"] <= x) if x is not None else True)) for x in G3_SENS}
    # referee 1d: ZPJ's claim "高处缠绕 -> 一入场就面临回调"
    res["stall_check"] = {"stall": grp(R["stall"]), "breakout_near_ma20": grp(R["breakout"] & R["G3"]),
                          "breakout_other": grp(R["breakout"] & ~R["G3"] & ~R["stall"])}

    # referee 2: trades
    run = R["running"]
    thr = {}
    for k, qq in (("X1_danger", EXIT_Q), ("X3_exhaust", EXIT_Q), ("X2_S1_slow", MA_Q)):
        x = np.concatenate([SS[s][k][R["t"][(R["s"] == s) & run]] for s in (1, -1)])
        x = x[np.isfinite(x)]
        thr[k] = float(np.quantile(x, qq)) if len(x) else np.inf
    rng = np.random.default_rng(20261105)
    ent = {"ungated": {}, "gated": {}}
    pool = {"ungated": {}, "gated": {}}
    for s in (1, -1):
        sel = R["s"] == s
        tt = R["t"][sel]
        full = np.zeros(n, bool); full[tt[hi[sel]]] = True
        gfull = np.zeros(n, bool); gfull[tt[(hi & R["gate"])[sel]]] = True
        ent["ungated"][s] = R23.non_overlap(triggers(full))
        ent["gated"][s] = R23.non_overlap(triggers(gfull))
        pool["ungated"][s] = tt
        pool["gated"][s] = tt[R["gate"][sel]]
    trades = {}
    for variant in EXITS:
        trades[variant] = {}
        for kind in ("ungated", "gated"):
            sig, rnd = [], []
            for s in (1, -1):
                sig += run_exit(d, SS[s], GG[s], s, ent[kind][s], variant, thr)
                pl = pool[kind][s]
                for _ in range(N_RANDOM):
                    if len(pl) == 0 or len(ent[kind][s]) == 0:
                        break
                    pick = rng.choice(pl, size=min(len(ent[kind][s]), len(pl)), replace=False)
                    rnd += run_exit(d, SS[s], GG[s], s, R23.non_overlap(pick), variant, thr)
            st = R23.trade_stats(rnd)
            if st.get("n"):
                st["n_per_run"] = st["n"] / N_RANDOM
            trades[variant][kind] = R23.trade_stats(sig)
            trades[variant]["random_" + kind] = st
    res["trades"] = trades
    res["thresholds"] = {"composite_top10": thr_comp, **thr}
    return res


def f(x, nd=2):
    return "—" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:+.{nd}f}"


def cell(gr):
    if not gr or gr.get("n", 0) < 30:
        return f"n={gr.get('n', 0)}" if gr else "—"
    return f"{f(gr['minus_base'])} ±{gr['se']:.2f} (n={gr['n']:,})"


def report(out):
    T = [r for r in out["tfs"] if not r.get("skipped")]
    L = ["# Run 25 — 整合分 + 三道入场门 + MA20 减缓离场（棕榈油指数 KQ.i@DCE.p）", "",
         f"生成：{out['generated_at']}。零成本、样本内、每个周期单独报。只读 run 20 / run 23 的代码。", "",
         "三道门（都在入场那根、只用它及之前的数据；门槛来自 ZPJ 判过的 10 个例子，这里没调）：",
         "- G1 MA20 顺势（05-06 \"各条 MA 不支持\"）",
         f"- G2 最近 20 根平 K（H=L）< {FLAT_MAX} 根（02-06 \"附近很多平 K，不活跃\"）",
         f"- G3 前 10 根回调那侧离 MA20 最近 ≤ {G3_MAX}u（04-23 / 07-08 \"高处缠绕\"）", "",
         "## 1a. 三道门在全部趋势 K 上：通过率，以及之后 10 根比随便一根多走多少 u", "",
         "| 周期 | 趋势K数 | G1 通过 | G2 通过 | G3 通过 | 三门全过 | 全过：后10根−随便一根 | 没全过 |", "|---|---|---|---|---|---|---|---|"]
    for r in T:
        p = r["pass_rate"]
        L.append(f"| {r['tf']} | {r['n_trend']:,} | {p['G1']:.0%} | {p['G2']:.0%} | {p['G3']:.0%} | {p['gate']:.0%} | {cell(r['all_gate_pass'])} | {cell(r['all_gate_fail'])} |")
    L += ["", "## 1b. 整合分前 10%：加门前 vs 加门后（后 10 根 − 随便一根，u，±SE 按交易日聚类）", "",
          "| 周期 | 不加门（= run 23） | 只加 G1 | 只加 G2 | 只加 G3 | 三门全加 | 前10%但没过门 |", "|---|---|---|---|---|---|---|"]
    for r in T:
        t = r["top10"]
        L.append(f"| {r['tf']} | {cell(t['ungated'])} | {cell(t['G1'])} | {cell(t['G2'])} | {cell(t['G3'])} | {cell(t['all_gates'])} | {cell(t['gate_fail'])} |")
    L += ["", "## 1c. G3 门槛敏感性（整合分前 10% + G1 + G2，只看不选；锁定值 0.4u）", "",
          "| 周期 | ≤0.2u | ≤0.4u | ≤0.6u | ≤0.8u | 不限 |", "|---|---|---|---|---|---|"]
    for r in T:
        s = r["g3_sensitivity"]
        L.append(f"| {r['tf']} | " + " | ".join(cell(s[str(x)]) for x in G3_SENS) + " |")
    L += ["", "## 1d. ZPJ 的说法：高处缠绕后突破 → 一入场就面临回调", "",
          f"高处缠绕 = 前 10 根离 MA20 最近 ≥ {STALL_MIN}u + MA3×MA5 交叉 ≥ 2 + 这根顺势突破前 10 根。"
          "对照 = 同样是顺势突破，但前 10 根回调贴近过 MA20（G3 过）。",
          "最大逆向 = 之后 10 根最深逆向走了多少 u；先逆向 = 之后 20 根里先碰到 −1u 而不是 +1u 的比例。", "",
          "| 周期 | 高处缠绕 n | 最大逆向 | 先逆向 | 后10根−随便一根 | 贴近MA20突破 n | 最大逆向 | 先逆向 | 后10根−随便一根 |", "|---|---|---|---|---|---|---|---|---|"]
    for r in T:
        a, b = r["stall_check"]["stall"], r["stall_check"]["breakout_near_ma20"]

        def part(x):
            if x.get("n", 0) < 30:
                return f"{x.get('n', 0)} | — | — | —"
            return f"{x['n']:,} | {x['mae10']:.2f}u | {x['adv_first']:.0%} | {f(x['minus_base'])} ±{x['se']:.2f}"
        L.append(f"| {r['tf']} | {part(a)} | {part(b)} |")
    L += ["", "## 2a. 交易：加门前 vs 加门后（离场都用 A = 结构止损 + 跟摆动点）", "",
          "进场 = 整合分刚进入前 10%（加门版本：前 10% 且三门全过的第一根）。随机对照 = 同一批 K 里随机进场（加门的随机也只从过门的 K 里挑），同样止损离场，重复 20 次。", "",
          "| 周期 | 进场 | 笔数 | 平均R | ±SE | 胜率 | PF(R) | 到2R | 随机：平均R | 随机：PF |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in T:
        for kind, nm in (("ungated", "不加门"), ("gated", "三门")):
            a = r["trades"]["A_struct_trail"][kind]; b = r["trades"]["A_struct_trail"]["random_" + kind]
            if not a.get("n"):
                L.append(f"| {r['tf']} | {nm} | 0 | | | | | | | |"); continue
            L.append(f"| {r['tf']} | {nm} | {a['n']} | {f(a['meanR'])} | {a['seR'] or float('nan'):.2f} | {a['win']:.0%} | {(a['pfR'] or float('nan')):.2f} | {a['hit2R']:.0%} | "
                     f"{f(b.get('meanR'))} | {(b.get('pfR') or float('nan')):.2f} |")
    L += ["", "## 2b. 离场比较（进场 = 三门版本；括号里是同样离场的过门随机进场）", "",
          "A = 结构止损 + 跟摆动点；B = A + 危险K层 + 均线层（run 23）；C = 拿 20 根；"
          "D1 = A + MA20 速度（3 根平均）掉到入场后峰值一半就走（第 3 根起）；D2 = A + MA20 走平/下拐就走；"
          "E = 只放初始结构止损、不跟摆动点，MA20 走平/下拐才走（\"多拿一段\"）。", "",
          "| 周期 | 离场 | 笔数 | 平均R | ±SE | 胜率 | PF(R) | 到3R | 平均持有 | 随机：平均R | 随机：持有 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in T:
        for v in EXITS:
            a = r["trades"][v]["gated"]; b = r["trades"][v]["random_gated"]
            if not a.get("n"):
                continue
            L.append(f"| {r['tf']} | {v.split('_')[0]} | {a['n']} | {f(a['meanR'])} | {a['seR'] or float('nan'):.2f} | {a['win']:.0%} | {(a['pfR'] or float('nan')):.2f} | "
                     f"{a['hit3R']:.0%} | {a['hold']:.0f} | {f(b.get('meanR'))} | {b.get('hold', float('nan')):.0f} |")
    L += ["", "## 口径",
          "- 趋势、剔除平 K / 开盘跳 >10u、整合分、止损、随机对照都和 run 23 一样（直接调用 run 23 的函数）。",
          "- 三道门的门槛（MA20 > 0、平 K < 3、≤ 0.4u）是从 ZPJ 判过的 10 个例子读出来的，不是在这里挑最好的；1c 只是看敏感性。",
          "- 只跑了棕榈油指数一个品种；样本内；相邻 K 的前向走势重叠，±SE 按交易日聚类。"]
    return "\n".join(L) + "\n"


def main():
    out = {"generated_at": datetime.now(timezone.utc).isoformat(), "contract": CID,
           "params": {"G3_MAX_u": G3_MAX, "FLAT_MAX": FLAT_MAX, "STALL_MIN_u": STALL_MIN, "TOP_Q": TOP_Q,
                      "EXIT_Q": EXIT_Q, "MA_Q": MA_Q, "MAX_HOLD": MAX_HOLD, "N_RANDOM": N_RANDOM}, "tfs": []}
    for tf in TFS:
        r = per_tf(tf)
        out["tfs"].append(r)
        print(tf, "done", r.get("n_trend"), flush=True)
    (HERE / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    (HERE / "REPORT.md").write_text(report(out), encoding="utf-8")


if __name__ == "__main__":
    main()
