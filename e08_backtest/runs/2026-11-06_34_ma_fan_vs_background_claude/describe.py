"""Run 34 — not a backtest. What do ZPJ's drawn entries (STR-V2-0012, 291 samples) look like in MA terms?

ZPJ 2026-11-06: "均线在张开，还是很陡？主要看哪几条均线？——需要你根据样本去总结规律。"
At each drawn bar t (offset 0, plus offset -1 as a fully-left check) we measure, direction-adjusted, in u:
  steepness   v_p  = MA_p[t] - MA_p[t-1]                     p in 3/5/10/20/35/60
  speed-up    a_p  = 3-bar slope now - 3-bar slope 3 bars ago
  position    d_p  = close - MA_p
  pullback    pull_p = lowest (low - MA_p) over the last 10 bars incl. t (how close the dip came to MA_p)
  fan (5/10/20/35/60): order (Spearman of period rank vs value, +1 = perfect trend order), width, 3-bar opening speed,
       short fan MA5-MA20, long fan MA20-MA60 and their 3-bar change, order 40 bars ago (fan age)
  sync        how many of MA5..MA60 turned to the trade side within the last 5 bars
  key MA      the MA the pullback came closest to (|pull_p| smallest)
Each value becomes a percentile inside ordinary bars of the same dataset and direction (>10 bars from any drawn bar):
  'all'      = every bar,  'trend' = bars in the project's plain trend (kit.in_trend: MA20 vs MA60 + MA60 slope).
50 = ordinary. Reported pooled and per TF group. Bars <= t only. Writes results.json + REPORT.md (Chinese)."""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "2026-11-04_20_学生归纳入场离场_claude"))
import kit  # noqa: E402

MAS = (3, 5, 10, 20, 35, 60)
FAN = (5, 10, 20, 35, 60)
WARM = 110


def features(d, s):
    n, u = d["n"], d["u"]
    L = d["L"] if s > 0 else -d["H"]
    C = s * d["C"]
    M = {p: s * d["ma"][p] for p in MAS}
    lag = lambda x, k=1: x if k == 0 else np.r_[np.full(k, np.nan), x[:-k]]
    F = {}
    with np.errstate(invalid="ignore", divide="ignore"):
        for p in MAS:
            F[f"v{p}"] = (M[p] - lag(M[p])) / u
            s3 = (M[p] - lag(M[p], 3)) / 3
            F[f"a{p}"] = (s3 - lag(s3, 3)) / u
            F[f"d{p}"] = (C - M[p]) / u
            raw = L - M[p]
            pull = np.full(n, np.nan)
            for t in range(9, n):
                pull[t] = raw[t - 9:t + 1].min()
            F[f"pull{p}"] = pull / u
        stack = np.vstack([M[p] for p in FAN])                      # rows = MA5..MA60
        want = np.arange(len(FAN))[::-1].astype(float)               # MA5 highest ... MA60 lowest
        rk = stack.argsort(0).argsort(0).astype(float)
        wc = want - want.mean()
        rc = rk - rk.mean(0)
        F["order"] = (wc[:, None] * rc).sum(0) / np.sqrt((wc ** 2).sum() * (rc ** 2).sum(0))
        F["width"] = (stack.max(0) - stack.min(0)) / u
        F["open_speed"] = (F["width"] - lag(F["width"], 3)) / 3
        F["short_fan"] = (M[5] - M[20]) / u
        F["long_fan"] = (M[20] - M[60]) / u
        F["short_fan_chg"] = F["short_fan"] - lag(F["short_fan"], 3)
        F["long_fan_chg"] = F["long_fan"] - lag(F["long_fan"], 3)
        F["order_40ago"] = lag(F["order"], 40)
        sync = np.zeros(n)
        for p in FAN:
            v = M[p] - lag(M[p])
            turned = np.zeros(n, bool)
            for k in range(5):
                turned |= (lag(v, k) > 0) & (lag(v, k + 1) <= 0)
            sync += (turned & (v > 0)).astype(float)
        F["sync_turn"] = sync
        F["in_trend"] = kit.in_trend(d, s).astype(float)
        pulls = np.vstack([np.abs(F[f"pull{p}"]) for p in FAN])
        key = np.full(n, np.nan)
        ok = ~np.isnan(pulls).any(0)
        key[ok] = np.array(FAN, float)[pulls[:, ok].argmin(0)]
        F["key_ma"] = key
    return F


LABEL = {
    **{f"v{p}": f"MA{p} 陡不陡（斜率）" for p in MAS},
    **{f"a{p}": f"MA{p} 在加速吗" for p in MAS},
    **{f"d{p}": f"收盘离 MA{p}" for p in MAS},
    **{f"pull{p}": f"前 10 根回调离 MA{p} 最近" for p in MAS},
    "order": "均线排得多整齐（+1 = 5>10>20>35>60）", "width": "扇子多宽（MA5~60）", "open_speed": "扇子在张开吗（3 根）",
    "short_fan": "短扇 MA5−MA20", "long_fan": "长扇 MA20−MA60", "short_fan_chg": "短扇 3 根变化",
    "long_fan_chg": "长扇 3 根变化", "order_40ago": "40 根前排得多整齐（扇子年龄）", "sync_turn": "近 5 根几条均线一起拐向顺势",
}
KEYS = list(LABEL)


def pct(x, bg):
    bg = bg[~np.isnan(bg)]
    if np.isnan(x) or len(bg) < 50:
        return np.nan
    return 100.0 * ((bg < x).mean() + 0.5 * (bg == x).mean())


def main():
    sams = [r for r in kit.entry_samples() if r["study"] == "0012"]
    by_ds = defaultdict(list)
    for r in sams:
        by_ds[(r["contract_id"], r["tf"])].append(r)
    rows, skipped, keys_bg = [], Counter(), defaultdict(Counter)
    for (cid, tf), rs in sorted(by_ds.items()):
        try:
            d = kit.load(cid, tf)
        except Exception as e:  # noqa: BLE001
            skipped[f"load:{type(e).__name__}"] += len(rs)
            continue
        idx = {r["id"]: kit.bar_index(d, r["t"]) for r in rs}
        for s in (1, -1):
            mine = [r for r in rs if r["s"] == s]
            if not mine:
                continue
            F = features(d, s)
            near = np.zeros(d["n"], bool)
            for r in rs:
                i = idx[r["id"]]
                if i >= 0:
                    near[max(0, i - 10):i + 11] = True
            base = ~near
            base[:WARM] = False
            trend = base & (F["in_trend"] > 0)
            for kv in F["key_ma"][trend]:
                if not np.isnan(kv):
                    keys_bg[kit.tf_group(tf)][int(kv)] += 1
            for r in mine:
                i = idx[r["id"]]
                if i < WARM or i >= d["n"]:
                    skipped["too early / outside data"] += 1
                    continue
                row = {"id": r["id"], "cid": cid, "tf": tf, "group": r["group"], "s": s,
                       "in_trend": bool(F["in_trend"][i]), "key_ma": None if np.isnan(F["key_ma"][i]) else int(F["key_ma"][i]),
                       "hl": sorted({sg.get("period") for sg in (r["raw"].get("ma_segments") or [])})}
                for k in KEYS:
                    row[k] = float(F[k][i])
                    row[k + "@all"] = pct(F[k][i], F[k][base])
                    row[k + "@trend"] = pct(F[k][i], F[k][trend])
                    row[k + "@trend_m1"] = pct(F[k][i - 1], F[k][trend])
                rows.append(row)
    return rows, skipped, keys_bg


def summarize(rows, keys_bg):
    groups = ["all"] + kit.GROUPS
    out = {"n": {}, "feat": {}, "key_ma": {}, "in_trend_share": {}}
    for g in groups:
        rs = [r for r in rows if g == "all" or r["group"] == g]
        out["n"][g] = len(rs)
        out["in_trend_share"][g] = float(np.mean([r["in_trend"] for r in rs])) if rs else None
        km = Counter(r["key_ma"] for r in rs if r["key_ma"])
        bg = Counter()
        for gg, c in keys_bg.items():
            if g == "all" or gg == g:
                bg.update(c)
        tot, btot = sum(km.values()), sum(bg.values())
        out["key_ma"][g] = {p: {"samples": km[p] / tot if tot else None, "trend_bars": bg[p] / btot if btot else None} for p in FAN}
        for k in KEYS:
            for ref in ("all", "trend", "trend_m1"):
                v = np.array([r[f"{k}@{ref}"] for r in rs], float)
                v = v[~np.isnan(v)]
                if len(v) < 5:
                    continue
                out["feat"].setdefault(k, {}).setdefault(g, {})[ref] = {
                    "n": int(len(v)), "mean_pct": float(v.mean()), "se": float(28.87 / np.sqrt(len(v))),
                    "top20": float((v >= 80).mean()), "bottom20": float((v <= 20).mean()),
                    "median_raw": float(np.nanmedian([r[k] for r in rs]))}
    return out


def report(S, skipped):
    L = ["# Run 34 — 你画的 291 个入场（0012）在均线上长什么样（不是回测）", "",
         "- 每个读数 → 在**同一张图、同方向、普通的趋势 K**（MA20 在 MA60 顺势侧 + MA60 顺势倾斜）里排百分位。**50 = 普通**；"
         "70 以上 / 30 以下才算明显。± 是误差（约 1 个标准误）。只用画的那根及左边。",
         f"- 用上样本：{S['n']['all']}；跳过：{dict(skipped)}。画的那根本身在趋势里的比例：{S['in_trend_share']['all']:.0%}。",
         "- 第二列“前一根”= 同样的量在画的那根**前一根**上算（完全不含画的那根，防止“画的那根自己的大 K”撑分）。", ""]
    order = sorted(KEYS, key=lambda k: -abs(S["feat"][k]["all"]["trend"]["mean_pct"] - 50))
    L += ["## 1. 全部周期一起：和普通趋势 K 比，哪些最不一样（按偏离 50 排序）", "",
          "| 读数 | 百分位（画的那根） | 前一根 | 前 20% 的比例 | 后 20% 的比例 | 你的中位数（u） |", "|---|---|---|---|---|---|"]
    for k in order:
        a = S["feat"][k]["all"]
        t, m1 = a["trend"], a.get("trend_m1", {})
        L.append(f"| {LABEL[k]} | **{t['mean_pct']:.0f}** ±{t['se']:.0f} | {m1.get('mean_pct', float('nan')):.0f} | "
                 f"{t['top20']:.0%} | {t['bottom20']:.0%} | {t['median_raw']:+.2f} |")
    L += ["", "## 2. 分周期组（百分位，画的那根，对普通趋势 K）", "",
          "| 读数 | " + " | ".join(f"{g}（{S['n'][g]}）" for g in kit.GROUPS) + " |", "|---|" + "---|" * len(kit.GROUPS)]
    for k in order:
        cells = []
        for g in kit.GROUPS:
            x = S["feat"][k].get(g, {}).get("trend")
            cells.append(f"{x['mean_pct']:.0f} ±{x['se']:.0f}" if x else "—")
        L.append(f"| {LABEL[k]} | " + " | ".join(cells) + " |")
    L += ["", "## 3. 回调最靠近哪条均线（“关键均线”）", "",
          "| 周期组 | " + " | ".join(f"MA{p}" for p in FAN) + " |", "|---|" + "---|" * len(FAN)]
    for g in ["all"] + kit.GROUPS:
        km = S["key_ma"][g]
        L.append(f"| {g} 你画的 | " + " | ".join(f"{km[p]['samples']:.0%}" if km[p]['samples'] is not None else "—" for p in FAN) + " |")
        L.append(f"| {g} 普通趋势 K | " + " | ".join(f"{km[p]['trend_bars']:.0%}" if km[p]['trend_bars'] is not None else "—" for p in FAN) + " |")
    L += ["", "## 口径", "- 0012 的判断时间是肉眼画的（可能差几根）。", "- 对“所有 K”（不只趋势 K）的百分位在 results.json（`@all`）。"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    rows, skipped, keys_bg = main()
    S = summarize(rows, keys_bg)
    (HERE / "results.json").write_text(json.dumps({"summary": S, "skipped": dict(skipped), "rows": rows},
                                                  ensure_ascii=False, indent=1, default=float))
    (HERE / "REPORT.md").write_text(report(S, skipped), encoding="utf-8")
    print(report(S, skipped))
