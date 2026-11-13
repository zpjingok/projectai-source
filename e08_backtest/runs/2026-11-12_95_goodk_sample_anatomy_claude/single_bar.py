"""Run 95 part 2 (Claude): OHLC anatomy of single-bar good-K samples (STR-V2-0010).

Direction-normalised so long and short read the same:
  head wick = wick beyond the close in trade direction (short: lower wick; long: upper wick)
  tail wick = wick on the open side, against trade direction (short: upper wick; long: lower wick)
Controls (same chart, +-600 bars, sample direction, excluding any sample box +-3 bars):
  WITH  = every bar whose body goes the trade direction
  MATCH = WITH bars whose body/ATR is within +-25% of the sample's (same size, what shape differs?)
u = sample percentile among its own-chart controls; z over events (same move across TFs = one event).
Writes single_bar.json and single_bar_report.md (all numbers from the JSON).
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np

import extract as X
from analyze import events

HERE = Path(__file__).resolve().parent
SPAN = 600


def bar_feats(k, d, o, h, l, c, atr, ma):
    A = atr[k - 1]
    r = h[k] - l[k]
    if not (np.isfinite(A) and A > 0 and r > 0):
        return None
    top, bot = max(o[k], c[k]), min(o[k], c[k])
    upper, lower = h[k] - top, bot - l[k]
    head, tail = (upper, lower) if d > 0 else (lower, upper)
    body = d * (c[k] - o[k])
    pr = h[k - 1] - l[k - 1]
    f = {
        "range_atr": r / A,
        "body_atr": body / A,
        "body_ratio": body / r,
        "head_wick_ratio": head / r,
        "tail_wick_ratio": tail / r,
        "head_wick_atr": head / A,
        "tail_wick_atr": tail / A,
        "close_loc": (c[k] - l[k]) / r if d > 0 else (h[k] - c[k]) / r,  # 1 = closes at the trade-direction end
        "open_loc": (o[k] - l[k]) / r if d > 0 else (h[k] - o[k]) / r,   # 0 = opens at the far counter end
        "range_vs_prev": r / pr if pr > 0 else np.nan,
        "range_rank10": float(np.mean(h[k - 10:k] - l[k - 10:k] < r)),     # 1 = bigger than all of last 10
        "body_rank10": float(np.mean(np.abs(c[k - 10:k] - o[k - 10:k]) < abs(body))),
        "engulf_prev_body": float(top >= max(o[k - 1], c[k - 1]) and bot <= min(o[k - 1], c[k - 1])),
        "close_beyond_prev_ext": float(d * (c[k] - (h[k - 1] if d > 0 else l[k - 1])) > 0),
        "prev_bar_counter": float(d * (c[k - 1] - o[k - 1]) < 0),
        "gap_atr": d * (o[k] - c[k - 1]) / A,
    }
    for m in (5, 10, 20):
        f[f"open_vs_ma{m}_atr"] = d * (o[k] - ma[m][k]) / A
        f[f"close_vs_ma{m}_atr"] = d * (c[k] - ma[m][k]) / A
        f[f"tailtip_vs_ma{m}_atr"] = d * ((l[k] if d > 0 else h[k]) - ma[m][k]) / A  # <=0: tail wick touched MA
    return f


def shape(f):
    hw, tw = f["head_wick_ratio"] > 0.1, f["tail_wick_ratio"] > 0.1
    if not hw and not tw:
        return "both wicks <=10% (光头光脚)"
    if tw and not hw:
        return "tail wick only (只有开盘端影线)"
    if hw and not tw:
        return "head wick only (只有收盘端影线)"
    return "both wicks >10%"


def pct(x, arr):
    arr = np.asarray(arr, float)
    arr = arr[np.isfinite(arr)]
    if not np.isfinite(x) or len(arr) < 20:
        return np.nan
    return float((np.sum(arr < x) + 0.5 * np.sum(arr == x)) / len(arr))


def zsum(us, ev):
    us, ev = np.asarray(us, float), np.asarray(ev)
    ok = np.isfinite(us)
    us, ev = us[ok], ev[ok]
    em = np.array([us[ev == e].mean() for e in np.unique(ev)])
    se = em.std(ddof=1) / math.sqrt(len(em))
    return float(em.mean()), float((em.mean() - 0.5) / se) if se > 0 else None, int(len(em))


def tfb(tf):
    t = tf.lstrip("s")
    if t.endswith("d"):
        return "1d+"
    return "1-15m" if int(t[:-1]) <= 15 else "30-240m"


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
        s, e = smp["_se"]
        if s != e:
            continue
        key = smp["snapshot_path"]
        sha, t, o, h, l, c = cache[key]
        if key not in arrays:
            arrays[key] = X.series_arrays(o, h, l, c)
        atr, ma = arrays[key]
        d = 1 if smp["direction"] == "long" else -1
        if e < 64:
            continue
        f = bar_feats(e, d, o, h, l, c, atr, ma)
        if f is None:
            continue
        ctrl = []
        for k in range(max(64, e - SPAN), min(len(c), e + SPAN)):
            if any(a - 3 <= k <= b + 3 for a, b in boxes[key]):
                continue
            if d * (c[k] - o[k]) <= 0:
                continue
            cf = bar_feats(k, d, o, h, l, c, atr, ma)
            if cf is not None:
                ctrl.append(cf)
        cb = np.array([x["body_atr"] for x in ctrl])
        match = [x for x, b in zip(ctrl, cb) if abs(b - f["body_atr"]) <= 0.25 * f["body_atr"]]
        recs.append({"full_id": f"STR-V2-0010/{smp['id']}", "tf": smp["timeframe"], "tfb": tfb(smp["timeframe"]),
                     "contract": smp["contract_id"], "underlying": X.underlying(smp["contract_id"]),
                     "direction": smp["direction"], "outcome": smp["outcome"], "start": int(t[s]), "end": int(t[e]),
                     "f": f, "shape": shape(f), "n_with": len(ctrl), "n_match": len(match),
                     "u_with": {k: pct(f[k], [x[k] for x in ctrl]) for k in f},
                     "u_match": {k: pct(f[k], [x[k] for x in match]) for k in f},
                     "ctrl_shape_with": dict(Counter(shape(x) for x in ctrl)),
                     "ctrl_shape_match": dict(Counter(shape(x) for x in match)),
                     "ctrl_med_with": {k: float(np.nanmedian([x[k] for x in ctrl])) for k in f},
                     "ctrl_med_match": {k: float(np.nanmedian([x[k] for x in match])) if match else None for k in f}})
    ev = events(recs)
    for r, e_ in zip(recs, ev):
        r["event"] = int(e_)
    feats = list(recs[0]["f"])
    summary = {}
    for grp, fn in (("all", lambda r: True), ("1-15m", lambda r: r["tfb"] == "1-15m"),
                    ("30-240m", lambda r: r["tfb"] == "30-240m"), ("1d+", lambda r: r["tfb"] == "1d+"),
                    ("long", lambda r: r["direction"] == "long"), ("short", lambda r: r["direction"] == "short")):
        sub = [r for r in recs if fn(r)]
        evs = [r["event"] for r in sub]
        G = {"n": len(sub), "events": len(set(evs)), "feat": {}}
        for k in feats:
            v = np.array([r["f"][k] for r in sub], float)
            uw = zsum([r["u_with"][k] for r in sub], evs)
            um = zsum([r["u_match"][k] for r in sub], evs)
            G["feat"][k] = {"p10": float(np.nanpercentile(v, 10)), "p25": float(np.nanpercentile(v, 25)),
                            "median": float(np.nanmedian(v)), "p75": float(np.nanpercentile(v, 75)),
                            "p90": float(np.nanpercentile(v, 90)), "mean": float(np.nanmean(v)),
                            "ctrl_with_median": float(np.median([r["ctrl_med_with"][k] for r in sub])),
                            "ctrl_match_median": float(np.nanmedian([np.nan if r["ctrl_med_match"][k] is None else r["ctrl_med_match"][k] for r in sub])),
                            "u_with": uw[0], "z_with": uw[1], "u_match": um[0], "z_match": um[1]}
        sc = Counter(r["shape"] for r in sub)
        cw, cm = Counter(), Counter()
        for r in sub:  # control shape shares, averaged per sample
            tw, tm = sum(r["ctrl_shape_with"].values()), sum(r["ctrl_shape_match"].values())
            for k, v in r["ctrl_shape_with"].items():
                cw[k] += v / tw / len(sub)
            for k, v in r["ctrl_shape_match"].items():
                cm[k] += v / tm / len(sub) if tm else 0
        G["shape"] = {k: {"samples": sc.get(k, 0), "sample_share": sc.get(k, 0) / len(sub),
                          "ctrl_with_share": cw.get(k, 0.0), "ctrl_match_share": cm.get(k, 0.0)}
                      for k in sorted(set(sc) | set(cw))}
        summary[grp] = G
    out = {"n": len(recs), "events": len(set(ev)), "summary": summary,
           "samples": [{k: r[k] for k in ("full_id", "tf", "contract", "direction", "outcome", "event", "shape", "f", "n_with", "n_match")} for r in recs]}
    (HERE / "single_bar.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    report(out)


LABEL = [
    ("body_atr", "实体 / ATR"), ("range_atr", "整根高低 / ATR"), ("body_ratio", "实体占整根比例"),
    ("tail_wick_ratio", "开盘端影线占比（空=上影，多=下影）"), ("head_wick_ratio", "收盘端影线占比（空=下影，多=上影）"),
    ("tail_wick_atr", "开盘端影线 / ATR"), ("head_wick_atr", "收盘端影线 / ATR"),
    ("close_loc", "收盘位置（1=收在顺势最远端）"), ("open_loc", "开盘位置（0=开在逆势最远端）"),
    ("range_vs_prev", "高低幅度 ÷ 前一根"), ("range_rank10", "幅度大于前 10 根的比例"),
    ("body_rank10", "实体大于前 10 根的比例"), ("engulf_prev_body", "吞没前一根实体（0/1）"),
    ("close_beyond_prev_ext", "收盘越过前一根顺势端（0/1）"), ("prev_bar_counter", "前一根是逆势 K（0/1）"),
    ("gap_atr", "跳空 / ATR（+=顺势跳）"),
    ("open_vs_ma5_atr", "开盘 vs MA5（ATR，+=顺势侧）"), ("open_vs_ma10_atr", "开盘 vs MA10"), ("open_vs_ma20_atr", "开盘 vs MA20"),
    ("close_vs_ma5_atr", "收盘 vs MA5"), ("close_vs_ma10_atr", "收盘 vs MA10"), ("close_vs_ma20_atr", "收盘 vs MA20"),
    ("tailtip_vs_ma5_atr", "开盘端影线尖 vs MA5（≤0=碰到）"), ("tailtip_vs_ma10_atr", "影线尖 vs MA10"),
    ("tailtip_vs_ma20_atr", "影线尖 vs MA20"),
]


def f2(x):
    return "NA" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.2f}"


def report(R):
    S = R["summary"]
    A = S["all"]
    L = [f"# Run 95 · 单根好K 的 OHLC 解剖（Claude，2026-11-12）", "",
         "> 描述性，不是回测。数字全部由 `single_bar.py` 从 `single_bar.json` 生成。冻结行情按样本 sha256 读取。",
         "> 多空统一成交易方向：**开盘端影线** = 逆势那头（空单的上影、多单的下影）；**收盘端影线** = 顺势那头（空单的下影、多单的上影）。",
         f"> 样本 {R['n']} 个单根（{R['events']} 个独立事件）。对照 = 同一张图 ±600 根里的**顺势 K**；"
         "**同大小** = 实体/ATR 和样本相差 ≤25% 的顺势 K。u = 样本在本图对照里的分位（0.5 = 没区别），z 按事件。", "",
         "## 全部单根：分布 + 和对照比", "",
         "| 量 | p10 | p25 | 中位 | p75 | p90 | 顺势K中位 | 同大小中位 | vs 顺势K u (z) | vs 同大小 u (z) |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k, lab in LABEL:
        q = A["feat"][k]
        L.append(f"| {lab} | {f2(q['p10'])} | {f2(q['p25'])} | {f2(q['median'])} | {f2(q['p75'])} | {f2(q['p90'])} | "
                 f"{f2(q['ctrl_with_median'])} | {f2(q['ctrl_match_median'])} | {f2(q['u_with'])} ({f2(q['z_with'])}) | {f2(q['u_match'])} ({f2(q['z_match'])}) |")
    L += ["", "（0/1 类的“分布”列看平均更直观：" + "；".join(
        f"{lab} 样本 {A['feat'][k]['mean']:.0%}" for k, lab in LABEL if k in ("engulf_prev_body", "close_beyond_prev_ext", "prev_bar_counter")) + "）",
        "", "## 形状分类（影线 >10% 整根算“有”）", "",
        "| 形状 | 样本数 | 样本占比 | 顺势K占比 | 同大小占比 |", "|---|---:|---:|---:|---:|"]
    for k, v in sorted(A["shape"].items(), key=lambda kv: -kv[1]["samples"]):
        L.append(f"| {k} | {v['samples']} | {v['sample_share']:.0%} | {v['ctrl_with_share']:.0%} | {v['ctrl_match_share']:.0%} |")
    L += ["", "## 按周期 / 多空分开（中位数；括号 = vs 同大小 u）", "",
          "| 量 | " + " | ".join(f"{g} n={S[g]['n']}" for g in ("1-15m", "30-240m", "1d+", "long", "short")) + " |",
          "|---|" + "---:|" * 5]
    for k, lab in LABEL[:12]:
        L.append(f"| {lab} | " + " | ".join(f"{f2(S[g]['feat'][k]['median'])} ({f2(S[g]['feat'][k]['u_match'])})"
                                            for g in ("1-15m", "30-240m", "1d+", "long", "short")) + " |")
    L += ["", "## 逐个样本", "",
          "| 样本 | 周期 | 方向 | 实体/ATR | 实体占比 | 开盘端影线 | 收盘端影线 | 收盘位置 | 幅度÷前根 | 形状 |",
          "|---|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for r in sorted(R["samples"], key=lambda r: r["full_id"]):
        f = r["f"]
        L.append(f"| {r['full_id']} | {r['tf']} | {r['direction']} | {f2(f['body_atr'])} | {f2(f['body_ratio'])} | "
                 f"{f2(f['tail_wick_ratio'])} | {f2(f['head_wick_ratio'])} | {f2(f['close_loc'])} | {f2(f['range_vs_prev'])} | {r['shape']} |")
    sha = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:12] for p in sorted(HERE.glob("*.py"))}
    L += ["", f"脚本 sha256 前 12 位：{json.dumps(sha)}"]
    (HERE / "single_bar_report.md").write_text("\n".join(L) + "\n")
    print("written", R["n"])


if __name__ == "__main__":
    main()
