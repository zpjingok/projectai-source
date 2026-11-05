"""Step 1 for STR-V2-0012: what do ZPJ's drawn entry bars look like, versus the bars ZPJ did not draw?

Descriptive only: no signals, no trades, no PnL. Every feature at bar t uses bars <= t (decision at the
close of t). Features are signed by trade direction (long +1 / short -1) and scaled by ATR14, so long
and short samples pool together and timeframes are comparable.

Comparison per feature: AUC = P(feature of a drawn bar > feature of a random background bar).
0.5 = no difference. Backgrounds come from the same datasets, both directions, excluding +-10 bars
around any drawn bar:
  bg_all   : every bar
  bg_trend : bars already in a trend in that direction (MA20 beyond MA60 and MA60 sloping that way)
Writes profile.json + profile.md next to this script.
"""
from __future__ import annotations

import json
import math
import sys
import zlib
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.dont_write_bytecode = True
import data_adapter  # noqa: E402

HERE = Path(__file__).resolve().parent
INVENTORY = HERE / "inventory.json"
EXCLUDE = 10
BG_PER_DATASET = 3000
OFFSETS = [-6, -4, -2, -1, 0, 1, 2, 4, 6]
TF_GROUP = {"1m": "1m-3m", "3m": "1m-3m", "5m": "5m-15m", "10m": "5m-15m", "15m": "5m-15m",
            "30m": "30m-240m", "60m": "30m-240m", "120m": "30m-240m", "240m": "30m-240m"}
GROUPS = ["1m-3m", "5m-15m", "30m-240m", "1d+"]

# name -> (Chinese label, what it measures)
FEATURES = {
    "order": ("均线排列度", "3>5>10>20>35>60 相邻 5 对里顺势的比例（1=完全顺排）"),
    "fanL": ("长扇宽", "(MA20-MA60)/ATR，顺势为正"),
    "fanS": ("短扇宽", "(MA5-MA20)/ATR，顺势为正；回调时收窄甚至变负"),
    "fanS_d2": ("短扇宽变化", "短扇宽 t 减 t-2：正=重新张开"),
    "fanS_vs_peak": ("短扇收拢比", "当前短扇宽 / 近 30 根最大短扇宽：小=收得多"),
    "slope3": ("MA3 斜率", "(MA_t-MA_t-3)/(3*ATR)，顺势为正"),
    "slope5": ("MA5 斜率", ""), "slope10": ("MA10 斜率", ""), "slope20": ("MA20 斜率", ""),
    "slope35": ("MA35 斜率", ""), "slope60": ("MA60 斜率", ""), "slope120": ("MA120 斜率", ""),
    "curv5": ("MA5 弯曲", "(MA_t-2MA_t-3+MA_t-6)/ATR：正=朝顺势方向加速"),
    "curv10": ("MA10 弯曲", ""), "curv20": ("MA20 弯曲", ""),
    "sync_turn": ("同步拐头数", "MA3/5/10/20 里最近 3 根内刚由逆势转为顺势的条数"),
    "close_ma20": ("收盘离 MA20", "(C-MA20)/ATR，顺势侧为正"),
    "close_ma60": ("收盘离 MA60", ""),
    "pull_depth": ("回踩深度", "近 10 根逆向极值（多看低点）相对 MA20 的最深处 /ATR：负=刺穿 MA20"),
    "touch_rank": ("回踩到第几条", "近 10 根逆向极值碰到的最慢均线：0 没碰 1=MA5 2=MA10 3=MA20 4=MA35 5=MA60"),
    "run30": ("前 30 根走势", "(C_t-C_t-30)/ATR，顺势为正"),
    "body": ("当根实体", "(C-O)/ATR，顺势为正"),
    "body_ratio": ("实体占比", "|C-O|/(H-L)"),
    "close_loc": ("收盘位置", "顺势端=1：多头看 (C-L)/(H-L)"),
    "same_color": ("连续同色", "截至当根，连续顺势颜色 K 线根数"),
    "atr_pct": ("波动率", "ATR14/收盘价（不分方向）"),
}


def ma_arr(bars, p):
    return np.array([b.get(f"ma{p}") if b.get(f"ma{p}") is not None else np.nan for b in bars], float)


def compute(bars):
    """All features for both directions. Returns {sign: {feature: array}} and the trend mask per sign."""
    O = np.array([b["open"] for b in bars], float); H = np.array([b["high"] for b in bars], float)
    L = np.array([b["low"] for b in bars], float); C = np.array([b["close"] for b in bars], float)
    n = len(C)
    prevC = np.r_[np.nan, C[:-1]]
    tr = np.fmax(H - L, np.fmax(np.abs(H - prevC), np.abs(L - prevC)))
    atr = np.convolve(np.nan_to_num(tr), np.ones(14) / 14, "full")[:n]
    atr[:14] = np.nan
    atr[atr <= 0] = np.nan
    M = {p: ma_arr(bars, p) for p in (3, 5, 10, 20, 35, 50, 60, 120)}

    def lag(x, k):
        return np.r_[np.full(k, np.nan), x[:-k]] if k else x

    def rolling(x, w, fn):
        out = np.full(n, np.nan)
        for i in range(w - 1, n):
            seg = x[i - w + 1:i + 1]
            if not np.isnan(seg).all():
                out[i] = fn(seg)
        return out

    res = {}
    for s in (1, -1):
        f = {}
        chain = [3, 5, 10, 20, 35, 60]
        f["order"] = np.mean([np.sign(s * (M[a] - M[b])) > 0 for a, b in zip(chain, chain[1:])], axis=0).astype(float)
        f["order"][np.isnan(M[60])] = np.nan
        f["fanL"] = s * (M[20] - M[60]) / atr
        fanS = s * (M[5] - M[20]) / atr
        f["fanS"] = fanS
        f["fanS_d2"] = fanS - lag(fanS, 2)
        peak = rolling(fanS, 30, np.nanmax)
        f["fanS_vs_peak"] = np.where(peak > 0, fanS / peak, np.nan)
        for p in (3, 5, 10, 20, 35, 60, 120):
            f[f"slope{p}"] = s * (M[p] - lag(M[p], 3)) / (3 * atr)
        for p in (5, 10, 20):
            f[f"curv{p}"] = s * (M[p] - 2 * lag(M[p], 3) + lag(M[p], 6)) / atr
        turn = np.zeros(n)
        for p in (3, 5, 10, 20):
            d = np.sign(s * (M[p] - lag(M[p], 1)))
            now = d > 0
            before = np.zeros(n, bool)
            for k in (1, 2, 3):
                before |= lag(d, k) <= 0
            turn += now & before
        f["sync_turn"] = turn
        f["close_ma20"] = s * (C - M[20]) / atr
        f["close_ma60"] = s * (C - M[60]) / atr
        adv = L if s > 0 else H
        f["pull_depth"] = rolling(s * (adv - M[20]) / atr, 10, np.nanmin)
        rank = np.zeros(n)
        for r, p in enumerate((5, 10, 20, 35, 60), start=1):
            crossed = rolling((s * (adv - M[p]) <= 0).astype(float), 10, np.nanmax) > 0
            rank = np.where(crossed, r, rank)
        rank[np.isnan(M[60])] = np.nan
        f["touch_rank"] = rank
        f["run30"] = s * (C - lag(C, 30)) / atr
        rng = np.where(H - L > 0, H - L, np.nan)
        f["body"] = s * (C - O) / atr
        f["body_ratio"] = np.abs(C - O) / rng
        f["close_loc"] = ((C - L) / rng) if s > 0 else ((H - C) / rng)
        col = np.sign(s * (C - O)) > 0
        run = np.zeros(n)
        for i in range(n):
            run[i] = (run[i - 1] + 1) if (col[i] and i) else (1.0 if col[i] else 0.0)
        f["same_color"] = run
        f["atr_pct"] = atr / C
        trend = (f["fanL"] > 0) & (f["slope60"] > 0)
        res[s] = (f, trend)
    return res


def work(job):
    cid, symbol, tf, samples = job
    ds = data_adapter.bars(PROJECT_ROOT, symbol, tf, contract_id=cid, copy_result=False)
    bars = ds["bars"]
    feats = compute(bars)
    n = len(bars)
    excl = np.zeros(n, bool)
    for sm in samples:
        i = sm["bar_index"]
        excl[max(0, i - EXCLUDE):i + EXCLUDE + 1] = True
    out_samples = []
    for sm in samples:
        s = 1 if sm["direction"] == "long" else -1
        f, trend = feats[s]
        row = {"id": sm["id"], "tf": tf, "dir": s, "in_trend": bool(trend[sm["bar_index"]])}
        for off in OFFSETS:
            j = sm["bar_index"] + off
            if 0 <= j < n:
                row[off] = {k: (None if np.isnan(v[j]) else float(v[j])) for k, v in f.items()}
        out_samples.append(row)
    # Lookalike count: how often does the plain "strong resume bar" profile fire on undrawn bars?
    combo = {}
    for s in (1, -1):
        f, trend = feats[s]
        with np.errstate(invalid="ignore"):
            hit = (f["body"] >= 0.5) & (f["close_loc"] >= 0.7) & (f["sync_turn"] >= 2) & trend
        combo[s] = {"bars": int((~excl).sum()), "hits": int((hit & ~excl).sum()),
                    "sample_hits": [sm["id"] for sm in samples
                                    if (1 if sm["direction"] == "long" else -1) == s and hit[sm["bar_index"]]]}
    for row in out_samples:
        row["combo"] = combo
    # At most BG_PER_DATASET background bars per dataset/direction/kind, so every dataset weighs about
    # the same and worker results stay small.
    rng = np.random.default_rng(zlib.crc32(f"{cid}|{tf}".encode()))
    bg = {}
    for s in (1, -1):
        f, trend = feats[s]
        bg[s] = {}
        for kind, mask in (("all", ~excl), ("trend", ~excl & trend)):
            idx = np.flatnonzero(mask)
            if len(idx) > BG_PER_DATASET:
                idx = np.sort(rng.choice(idx, BG_PER_DATASET, replace=False))
            bg[s][kind] = {k: v[idx] for k, v in f.items()}
    return tf, out_samples, bg


def auc(pos, neg):
    pos = pos[~np.isnan(pos)]; neg = neg[~np.isnan(neg)]
    if len(pos) < 5 or len(neg) < 50:
        return None, None
    allv = np.concatenate([pos, neg])
    order = allv.argsort(kind="mergesort")
    ranks = np.empty(len(allv)); ranks[order] = np.arange(1, len(allv) + 1)
    # average ties
    sv = allv[order]
    i = 0
    while i < len(sv):
        j = i
        while j + 1 < len(sv) and sv[j + 1] == sv[i]:
            j += 1
        if j > i:
            ranks[order[i:j + 1]] = (i + j + 2) / 2
        i = j + 1
    a = (ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))
    q1, q2 = a / (2 - a), 2 * a * a / (1 + a)
    se = math.sqrt((a * (1 - a) + (len(pos) - 1) * (q1 - a * a) + (len(neg) - 1) * (q2 - a * a)) / (len(pos) * len(neg)))
    return a, se


def subsample(x, k=200_000, seed=0):
    x = x[~np.isnan(x)]
    if len(x) <= k:
        return x
    return np.random.default_rng(seed).choice(x, k, replace=False)


def main():
    inv = json.loads(INVENTORY.read_text(encoding="utf-8"))
    by_ds = defaultdict(list)
    for s in inv["samples"]:
        if s["match"] == "ok":
            by_ds[(s["contract_id"], s["timeframe"])].append(s)
    jobs = [(cid, cid.split(":", 1)[1], tf, ss) for (cid, tf), ss in by_ds.items()]
    with ProcessPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(work, jobs))

    samples = []
    bg = {g: {"all": defaultdict(list), "trend": defaultdict(list)} for g in GROUPS + ["ALL"]}
    look = {g: {"bars": 0, "hits": 0, "sample_hits": 0, "samples": 0} for g in GROUPS + ["ALL"]}
    for tf, ss, b in results:
        g = TF_GROUP.get(tf, "1d+")
        cb = ss[0]["combo"]
        for gg in (g, "ALL"):
            look[gg]["bars"] += cb[1]["bars"] + cb[-1]["bars"]
            look[gg]["hits"] += cb[1]["hits"] + cb[-1]["hits"]
            look[gg]["sample_hits"] += len(cb[1]["sample_hits"]) + len(cb[-1]["sample_hits"])
            look[gg]["samples"] += len(ss)
        for r in ss:
            r.pop("combo")
        samples += [dict(r, group=g) for r in ss]
        for s in (1, -1):
            for kind in ("all", "trend"):
                for k, v in b[s][kind].items():
                    bg[g][kind][k].append(v)
                    bg["ALL"][kind][k].append(v)
    bgc = {g: {kind: {k: subsample(np.concatenate(v)) for k, v in d.items()} for kind, d in kk.items()}
           for g, kk in bg.items()}

    def pos_vals(group, feat, off=0):
        return np.array([r[off][feat] if (off in r and r[off][feat] is not None) else np.nan
                         for r in samples if group == "ALL" or r["group"] == group], float)

    table = {}
    for g in GROUPS + ["ALL"]:
        table[g] = {}
        for k in FEATURES:
            p = pos_vals(g, k)
            a1, se1 = auc(p, bgc[g]["all"][k])
            a2, se2 = auc(p, bgc[g]["trend"][k])
            table[g][k] = {"n": int((~np.isnan(p)).sum()), "pos_median": float(np.nanmedian(p)) if (~np.isnan(p)).any() else None,
                           "bg_all_median": float(np.median(bgc[g]["all"][k])) if len(bgc[g]["all"][k]) else None,
                           "bg_trend_median": float(np.median(bgc[g]["trend"][k])) if len(bgc[g]["trend"][k]) else None,
                           "auc_all": a1, "se_all": se1, "auc_trend": a2, "se_trend": se2}
    shift = {k: {off: auc(pos_vals("ALL", k, off), bgc["ALL"]["trend"][k])[0] for off in OFFSETS} for k in FEATURES}
    in_trend = sum(r["in_trend"] for r in samples)

    out = {"generated_at": datetime.now(timezone.utc).isoformat(), "n_samples": len(samples),
           "in_trend": in_trend, "groups": {g: sum(r["group"] == g for r in samples) for g in GROUPS},
           "bg_sizes": {g: {kind: int(len(bgc[g][kind]["order"])) for kind in ("all", "trend")} for g in bgc},
           "table": table, "shift_auc_trend": shift, "lookalike": look, "samples": samples}
    (HERE / "profile.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    def fmt(x, d=2):
        return "" if x is None else f"{x:.{d}f}"

    L = ["# 第 1 步：样本画像（STR-V2-0012）", "",
         f"生成：{out['generated_at']}。只描述，不是回测：没有信号、没有盈亏。所有量只用判断那根 K 及左边的数据。", "",
         f"- 样本：{len(samples)} 个（第 0 步里对齐 ok 的）。各周期组：{out['groups']}",
         f"- 样本当时已经在顺势趋势里（MA20 在 MA60 顺势一侧且 MA60 顺势倾斜）：{in_trend}/{len(samples)}",
         f"- 背景（每组最多抽 20 万）：{out['bg_sizes']['ALL']}",
         "- AUC：0.5=画过的和没画的一样；>0.5=画过的更大；<0.5=画过的更小。粗略说 |AUC-0.5| 超过 2×SE 才算有差别。", "",
         "## 全部样本（按「对趋势背景」的 AUC 偏离 0.5 的程度排序）", "",
         "| 量 | 含义 | 样本中位 | 趋势背景中位 | AUC 对全部 | AUC 对趋势 | SE |", "|---|---|---:|---:|---:|---:|---:|"]
    rows = sorted(FEATURES, key=lambda k: -abs((table["ALL"][k]["auc_trend"] or 0.5) - 0.5))
    for k in rows:
        t = table["ALL"][k]
        L.append(f"| {FEATURES[k][0]} `{k}` | {FEATURES[k][1]} | {fmt(t['pos_median'])} | {fmt(t['bg_trend_median'])} | "
                 f"{fmt(t['auc_all'])} | {fmt(t['auc_trend'])} | {fmt(t['se_trend'], 3)} |")
    L += ["", "## 按周期组：AUC 对趋势背景", "", "| 量 | " + " | ".join(f"{g} (n={out['groups'][g]})" for g in GROUPS) + " |",
          "|---|" + "---:|" * len(GROUPS)]
    for k in rows:
        L.append(f"| {FEATURES[k][0]} | " + " | ".join(fmt(table[g][k]["auc_trend"]) for g in GROUPS) + " |")
    L += ["", "## 判断时刻前后挪几根：AUC 对趋势背景（看你的眼睛是画早了还是画晚了）", "",
          "| 量 | " + " | ".join(f"{o:+d}" for o in OFFSETS) + " |", "|---|" + "---:|" * len(OFFSETS)]
    for k in rows[:12]:
        L.append(f"| {FEATURES[k][0]} | " + " | ".join(fmt(shift[k][o]) for o in OFFSETS) + " |")
    L += ["", "## 长得像的有多少（识别诊断，不是成绩）", "",
          "条件：当根顺势实体 ≥0.5 ATR、收盘在顺势端 ≥0.7、同步拐头 ≥2、且已在趋势里。背景按两个方向各算一次（K 线数 ×2）。", "",
          "| 周期组 | 样本命中 | 没画过的命中 | 没画过的总数 | 每 1000 根命中 | 每个样本对应几个长得像的 |", "|---|---:|---:|---:|---:|---:|"]
    for g in GROUPS + ["ALL"]:
        lk = look[g]
        per_sample = lk["hits"] / lk["samples"] if lk["samples"] else 0
        L.append(f"| {g} | {lk['sample_hits']}/{lk['samples']} | {lk['hits']:,} | {lk['bars']:,} | "
                 f"{1000 * lk['hits'] / max(1, lk['bars']):.1f} | {per_sample:.0f} |")
    (HERE / "profile.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:40]))


if __name__ == "__main__":
    main()
