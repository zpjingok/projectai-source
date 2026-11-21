"""Run 95 part 3 (Claude): ZPJ's four OHLC ratios for good-K bars (STR-V2-0010).

For a short (down) bar, as ZPJ wrote them:
  R1 = (h-o)/(h-l)   upper part above the open (= upper wick for a down bar)
  R2 = (o-c)/(h-l)   body share
  R3 = (o-c)/(h-o)   body vs upper part
  R4 = (c-l)/(h-l)   lower wick share (ZPJ wrote l-c; magnitude)
Longs are mirrored: R1=(o-l)/(h-l), R2=(c-o)/(h-l), R3=(c-o)/(o-l), R4=(h-c)/(h-l).
Groups: single-bar samples (short / long), and the LAST bar of multi-bar boxes.
Controls: same chart +-600 bars, bars whose body goes the trade direction, body/ATR within +-25%
of the sample ("same size"). u = sample percentile among them; z over events.
Writes ratios.json and ratios_report.md (all numbers from the JSON).
"""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

import numpy as np

import extract as X
from analyze import events

HERE = Path(__file__).resolve().parent
SPAN = 600
R3_BINS = [0, 0.5, 1, 2, 3, 5, 1e9]
SHARE_BINS = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0001]


def ratios(k, d, o, h, l, c, atr, s=None):
    """Bar k, or the composite bar of window s..k (open of s, high/low of the window, close of k)."""
    s = k if s is None else s
    O, Hh, Ll, Cc = o[s], h[s:k + 1].max(), l[s:k + 1].min(), c[k]
    r = Hh - Ll
    A = atr[s - 1]
    if not (r > 0 and np.isfinite(A) and A > 0):
        return None
    if d < 0:
        up, body, low = Hh - O, O - Cc, Cc - Ll
    else:
        up, body, low = O - Ll, Cc - O, Hh - Cc
    return {"R1": up / r, "R2": body / r, "R3": (body / up) if up > 0 else np.inf, "R4": low / r,
            "body_atr": body / A}


def pct(x, arr):
    arr = np.asarray(arr, float)
    arr = arr[~np.isnan(arr)]
    if len(arr) < 20 or np.isnan(x):
        return np.nan
    return float((np.sum(arr < x) + 0.5 * np.sum(arr == x)) / len(arr))


def zsum(us, ev):
    us, ev = np.asarray(us, float), np.asarray(ev)
    ok = np.isfinite(us)
    us, ev = us[ok], ev[ok]
    if len(us) < 5:
        return None, None, 0
    em = np.array([us[ev == e].mean() for e in np.unique(ev)])
    se = em.std(ddof=1) / math.sqrt(len(em)) if len(em) > 1 else 0
    return float(em.mean()), (float((em.mean() - 0.5) / se) if se > 0 else None), int(len(em))


def bins(vals, edges):
    v = np.asarray(vals, float)
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        out.append(float(np.mean((v >= a) & (v < b))) if len(v) else 0.0)
    return out


def main():
    idx = json.loads((X.STRAT / "系统记录" / "samples" / "current-index.json").read_text())
    samples = [json.loads((X.STRAT / r["sample_path"]).read_text()) for r in idx["samples"]]
    cache, arrays, boxes = {}, {}, {}
    for smp in samples:
        key = smp["snapshot_path"]
        if key not in cache:
            cache[key] = X.load_bars(smp)
        t = cache[key][1]
        s = int(np.searchsorted(t, smp["entry_candles"]["start_time"]))
        e = int(np.searchsorted(t, smp["entry_candles"]["end_time"]))
        smp["_se"] = (s, e)
        boxes.setdefault(key, []).append((s, e))
    recs = []
    for smp in samples:
        key = smp["snapshot_path"]
        sha, t, o, h, l, c = cache[key]
        if key not in arrays:
            arrays[key] = X.series_arrays(o, h, l, c)
        atr, _ = arrays[key]
        s, e = smp["_se"]
        d = 1 if smp["direction"] == "long" else -1
        if e < 20:
            continue
        f = ratios(e, d, o, h, l, c, atr)
        if f is None:
            continue
        ctrl = []
        for k in range(max(20, e - SPAN), min(len(c), e + SPAN)):
            if any(a - 3 <= k <= b + 3 for a, b in boxes[key]) or d * (c[k] - o[k]) <= 0:
                continue
            cf = ratios(k, d, o, h, l, c, atr)
            if cf is not None and f["body_atr"] > 0 and abs(cf["body_atr"] - f["body_atr"]) <= 0.25 * f["body_atr"]:
                ctrl.append(cf)
        recs.append({"full_id": f"STR-V2-0010/{smp['id']}", "tf": smp["timeframe"], "direction": smp["direction"],
                     "kind": "single" if s == e else "multi_last", "n_box": e - s + 1,
                     "underlying": X.underlying(smp["contract_id"]), "start": int(t[s]), "end": int(t[e]),
                     "f": f, "n_ctrl": len(ctrl),
                     "u": {k: pct(f[k], [x[k] for x in ctrl]) for k in ("R1", "R2", "R3", "R4")},
                     "ctrl_vals": {k: [x[k] for x in ctrl] for k in ("R1", "R2", "R3", "R4")}})
        if s != e:  # the whole multi-bar box read as one bar
            fc = ratios(e, d, o, h, l, c, atr, s=s)
            n = e - s + 1
            ctrl2 = []
            if fc is not None and fc["body_atr"] > 0:
                for k in range(max(20 + n, e - SPAN), min(len(c), e + SPAN)):
                    ss = k - n + 1
                    if any(not (k < a - 3 or ss > b + 3) for a, b in boxes[key]):
                        continue
                    cf = ratios(k, d, o, h, l, c, atr, s=ss)
                    if cf is not None and abs(cf["body_atr"] - fc["body_atr"]) <= 0.25 * fc["body_atr"]:
                        ctrl2.append(cf)
            if fc is not None:
                recs.append({"full_id": f"STR-V2-0010/{smp['id']}", "tf": smp["timeframe"], "direction": smp["direction"],
                             "kind": "multi_composite", "n_box": n, "underlying": X.underlying(smp["contract_id"]),
                             "start": int(t[s]), "end": int(t[e]), "f": fc, "n_ctrl": len(ctrl2),
                             "u": {q: pct(fc[q], [x[q] for x in ctrl2]) for q in ("R1", "R2", "R3", "R4")},
                             "ctrl_vals": {q: [x[q] for x in ctrl2] for q in ("R1", "R2", "R3", "R4")}})
    ev = events(recs)
    for r, x in zip(recs, ev):
        r["event"] = int(x)
    groups = {
        "single short": lambda r: r["kind"] == "single" and r["direction"] == "short",
        "single long (mirrored)": lambda r: r["kind"] == "single" and r["direction"] == "long",
        "single all": lambda r: r["kind"] == "single",
        "multi-box last bar": lambda r: r["kind"] == "multi_last",
        "multi-box read as one bar": lambda r: r["kind"] == "multi_composite",
    }
    res = {"groups": {}}
    for g, fn in groups.items():
        sub = [r for r in recs if fn(r)]
        evs = [r["event"] for r in sub]
        G = {"n": len(sub), "events": len(set(evs)), "ratio": {}}
        for k in ("R1", "R2", "R3", "R4"):
            v = np.array([r["f"][k] for r in sub], float)
            v = np.where(np.isinf(v), 1e6, v)  # no upper wick -> body/upper is infinite
            cm = [np.median(np.asarray(r["ctrl_vals"][k], float)) for r in sub if r["ctrl_vals"][k]]
            u, z, ne = zsum([r["u"][k] for r in sub], evs)
            pooled = np.concatenate([np.asarray(r["ctrl_vals"][k], float) for r in sub if r["ctrl_vals"][k]])
            edges = R3_BINS if k == "R3" else SHARE_BINS
            # per-sample-weighted control bin shares
            cb = np.mean([bins(r["ctrl_vals"][k], edges) for r in sub if r["ctrl_vals"][k]], axis=0)
            G["ratio"][k] = {"p10": float(np.percentile(v, 10)), "p25": float(np.percentile(v, 25)),
                             "median": float(np.median(v)), "p75": float(np.percentile(v, 75)),
                             "p90": float(np.percentile(v, 90)), "n_inf": int(np.sum(v >= 1e5)),
                             "ctrl_median": float(np.median(cm)), "u": u, "z": z,
                             "bins_edges": edges[:-1] + [edges[-1] if edges[-1] < 1e8 else "inf"],
                             "bins_sample": bins(v, edges), "bins_ctrl": [float(x) for x in cb]}
        # R1 vs R2 coupling: since R1+R2+R4 = 1 and R4 is small, R2 ~ 1 - R1
        r1 = np.array([r["f"]["R1"] for r in sub])
        r2 = np.array([r["f"]["R2"] for r in sub])
        G["corr_R1_R2"] = float(np.corrcoef(r1, r2)[0, 1]) if len(sub) > 2 else None
        G["median_R1_plus_R2"] = float(np.median(r1 + r2))
        # close-end wick buckets (ZPJ 11-12: needs a little wick, not none)
        r4 = np.array([r["f"]["R4"] for r in sub])
        cb4 = [np.asarray(r["ctrl_vals"]["R4"], float) for r in sub if r["ctrl_vals"]["R4"]]
        G["R4_buckets"] = {}
        for lab, lo_, hi_ in (("=0 (光头/光脚)", -1, 1e-12), ("0~0.05", 1e-12, 0.05), ("0.05~0.10", 0.05, 0.10),
                              ("0.10~0.20", 0.10, 0.20), (">0.20", 0.20, 9)):
            G["R4_buckets"][lab] = {"sample": float(np.mean((r4 > lo_) & (r4 <= hi_))),
                                    "ctrl": float(np.mean([np.mean((x > lo_) & (x <= hi_)) for x in cb4]))}
        res["groups"][g] = G
    res["samples"] = [{k: r[k] for k in ("full_id", "tf", "direction", "kind", "n_box", "event", "f", "n_ctrl")} for r in recs]
    (HERE / "ratios.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=lambda x: None))
    report(res)


NAME_LONG = {"R1": "R1 (o−l)/(h−l) 下影占整根（阳线镜像）", "R2": "R2 (c−o)/(h−l) 实体占整根",
             "R3": "R3 (c−o)/(o−l) 实体 ÷ 下影", "R4": "R4 (h−c)/(h−l) 上影占整根"}
NAME = {"R1": "R1 (h−o)/(h−l) 开盘以上那段占整根", "R2": "R2 (o−c)/(h−l) 实体占整根",
        "R3": "R3 (o−c)/(h−o) 实体 ÷ 上影", "R4": "R4 (c−l)/(h−l) 下影占整根"}


def f2(x):
    if x is None:
        return "NA"
    if isinstance(x, float) and (math.isinf(x) or x >= 1e5):
        return "∞"
    return f"{x:.2f}"


def report(R):
    L = ["# Run 95 · 好K 四个比例（ZPJ 11-12 指定；Claude）", "",
         "> 描述性，不是回测。数字由 `ratios.py` 从 `ratios.json` 生成。按下跌（空）写；多头镜像：R1=(o−l)/(h−l)，R2=(c−o)/(h−l)，R3=(c−o)/(o−l)，R4=(h−c)/(h−l)。",
         "> 对照 = 同一张图 ±600 根里，方向相同、实体/ATR 和样本相差 ≤25% 的 K（“同大小”）。u = 样本在对照里的分位（0.5 = 没区别），z 按事件。", ""]
    global NAME
    base = dict(NAME)
    for g, G in R["groups"].items():
        NAME = NAME_LONG if "long" in g else base
        L += [f"## {g}：{G['n']} 个（{G['events']} 个独立事件）", "",
              "| 比例 | p10 | p25 | 中位 | p75 | p90 | 同大小中位 | u (z) |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for k in ("R1", "R2", "R3", "R4"):
            q = G["ratio"][k]
            extra = f"（{q['n_inf']} 个没有上影 → ∞）" if q["n_inf"] else ""
            L.append(f"| {NAME[k]}{extra} | {f2(q['p10'])} | {f2(q['p25'])} | {f2(q['median'])} | {f2(q['p75'])} | {f2(q['p90'])} | "
                     f"{f2(q['ctrl_median'])} | {f2(q['u'])} ({f2(q['z'])}) |")
        L += ["", f"R1 和 R2 的相关系数 {f2(G['corr_R1_R2'])}；R1+R2 中位 {f2(G['median_R1_plus_R2'])}（= 1 − 收盘端影线）。", "",
              "收盘端影线（R4）分档：", "", "| 档 | " + " | ".join(G["R4_buckets"]) + " |", "|---|" + "---:|" * len(G["R4_buckets"]),
              "| 样本 | " + " | ".join(f"{v['sample']:.0%}" for v in G["R4_buckets"].values()) + " |",
              "| 同大小 | " + " | ".join(f"{v['ctrl']:.0%}" for v in G["R4_buckets"].values()) + " |", ""]
        for k in ("R1", "R3"):
            q = G["ratio"][k]
            e = q["bins_edges"]
            labels = [f"{e[i]}–{e[i + 1]}" for i in range(len(e) - 1)]
            L += [f"{NAME[k]} 分布：", "", "| 区间 | " + " | ".join(labels) + " |", "|---|" + "---:|" * len(labels),
                  "| 样本 | " + " | ".join(f"{x:.0%}" for x in q["bins_sample"]) + " |",
                  "| 同大小 | " + " | ".join(f"{x:.0%}" for x in q["bins_ctrl"]) + " |", ""]
    NAME = base
    L += ["## 逐个样本（多单那几行按镜像算：R1=下影占比，R4=上影占比）", "", "| 样本 | 周期 | 方向 | 类型 | R1 | R2 | R3 | R4 |", "|---|---|---|---|---:|---:|---:|---:|"]
    for r in sorted(R["samples"], key=lambda r: (r["kind"], r["full_id"])):
        f = r["f"]
        L.append(f"| {r['full_id']} | {r['tf']} | {r['direction']} | {r['kind']} | {f2(f['R1'])} | {f2(f['R2'])} | {f2(f['R3'])} | {f2(f['R4'])} |")
    (HERE / "ratios_report.md").write_text("\n".join(L) + "\n")
    print("written", len(R["samples"]))


if __name__ == "__main__":
    main()
