"""X2 均线劣化 — 识别诊断（不是回测：不算任何判断时刻之后的走势/盈亏）。

运行：cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B -W ignore <本文件>
输出：同目录 recognition.json（+ 终端摘要）

口径
- 正样本：0014 均线离场 adverse（11）+ 0013 危险K（33）。0014 的 healthy（S-0006）单独当"不该走"的对照。
- 0014 判断时刻 = post_entry_evolution.evidence_cutoff（= exit_review.judgment_time，研究台规定的 cutoff）；
  kit 默认 t（overall_range 末端，晚 0~13 根）只做敏感性对照（t_alt）。
- 背景：样本所在的那些周期 × 全部 22 个代码；同方向；kit.in_trend 为真；避开同一数据集任何样本前后 10 根；
  并且"之前已顺着 s 走了一段" := 过去 20 根里，曾经有一根收盘比 20 根前的收盘顺着 s 多走 >= 2u
  （run20 = max_{j in [t-20,t]} s*(C_j - C_{t-20}) / u_t >= 2）。每数据集每方向最多 3000 根，固定种子。
- 三种取值方式，样本和背景完全一样处理：
    pm3   = 判断时刻 ±3 根取最大（老师的口径；注意 +1~+3 根是判断之后的 K，样本是事后挑的，这一口径对样本偏乐观）
    left3 = 只取 [t-3, t] 的最大（不含判断之后的 K，我认为最干净的口径）
    raw   = 就取 t 那一根
- 奇偶：样本 id 末位数字（S-0001 奇，S-0002 偶）。
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import warnings
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
KIT = HERE.parents[1]
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(HERE))
import kit  # noqa: E402
import score as SC  # noqa: E402

RUN_MIN, RUN_LB, AWAY, NBG, HALF = 2.0, 20, 10, 3000, 3
MODES = ("pm3", "left3", "raw")


def bj(t: int) -> str:
    return dt.datetime.fromtimestamp(int(t), dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")


def wmax(x: np.ndarray, left: int = HALF, right: int = HALF) -> np.ndarray:
    pad = np.r_[np.full(left, np.nan), x, np.full(right, np.nan)]
    win = np.lib.stride_tricks.sliding_window_view(pad, left + right + 1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmax(win, axis=1)


def windowed(x: np.ndarray) -> dict:
    return {"pm3": wmax(x, HALF, HALF), "left3": wmax(x, HALF, 0), "raw": x}


def run20(d: dict, s: int) -> np.ndarray:
    C, u, n = d["C"], d["u"], d["n"]
    out = np.full(n, np.nan)
    if n > RUN_LB:
        win = np.lib.stride_tricks.sliding_window_view(s * C, RUN_LB + 1)   # win[k] = bars k..k+RUN_LB
        out[RUN_LB:] = (win.max(axis=1) - win[:, 0]) / u[RUN_LB:]
    return out


def samples() -> list[dict]:
    out = []
    for sm in kit.exit_samples():
        r = dict(sm)
        r["raw"] = None
        if sm["study"] == "0014":
            pe = sm["raw"]["post_entry_evolution"]
            r["t_alt"] = sm["t"]
            r["t"] = int(pe["evidence_cutoff"])
            r["hl"] = sorted({x["period"] for x in sm["raw"]["ma_segments"] if x.get("semantic_role") == "post_entry_evolution"})
            r["hl_group"] = "slow" if r["hl"] == [20, 35] else "fast"
        r["half"] = "odd" if int(sm["id"][-1]) % 2 == 1 else "even"
        out.append(r)
    return out


def main():
    S = samples()
    tfs = sorted({x["tf"] for x in S})
    ds = kit.datasets(tfs=tfs)
    names = None
    by_ds: dict[tuple, list] = {}
    for x in S:
        by_ds.setdefault((x["contract_id"], x["tf"]), []).append(x)
    meta = []                        # (group, cid, tf, s, i, T)
    bgv = {m: [] for m in MODES}     # rows of score values per mode
    for k, (cid, tf) in enumerate(ds):
        try:
            d = kit.load(cid, tf)
        except Exception as e:  # noqa: BLE001
            print("skip", cid, tf, e)
            continue
        here = by_ds.get((cid, tf), [])
        idx = [kit.bar_index(d, x["t"]) for x in here]
        near = np.zeros(d["n"], bool)
        for i in idx:
            if i >= 0:
                near[max(0, i - AWAY):i + AWAY + 1] = True
        for s in (1, -1):
            sc = SC.scores(d, s)
            names = list(sc)
            Wd = {nm: windowed(v) for nm, v in sc.items()}
            rr = run20(d, s)
            it = kit.in_trend(d, s)
            for x, i in zip(here, idx):
                if x["s"] != s:
                    continue
                x["i"] = i
                x["time_bar"] = bj(d["T"][i])
                x["in_trend"] = bool(it[i])
                x["run20"] = round(float(rr[i]), 2)
                x["sc"] = {m: {nm: float(Wd[nm][m][i]) for nm in names} for m in MODES}
                if "t_alt" in x:
                    ia = kit.bar_index(d, x["t_alt"])
                    x["i_alt_minus_i"] = int(ia - i)
                    x["sc_alt"] = {m: {nm: float(Wd[nm][m][ia]) for nm in names} for m in MODES}
            msk = it & (rr >= RUN_MIN) & ~near
            for nm in names:
                msk &= np.isfinite(Wd[nm]["pm3"]) & np.isfinite(sc[nm])
            msk[:200] = False
            cand = np.flatnonzero(msk)
            rng = np.random.default_rng(zlib.crc32(f"{cid}|{tf}|{s}".encode()))
            if len(cand) > NBG:
                cand = np.sort(rng.choice(cand, NBG, replace=False))
            g = kit.tf_group(tf)
            for i in cand:
                meta.append((g, cid, tf, s, int(i), int(d["T"][i])))
            for m in MODES:
                bgv[m].append(np.column_stack([Wd[nm][m][cand] for nm in names]))
        if k % 50 == 0:
            print(f"{k}/{len(ds)} datasets, bg rows {len(meta)}", flush=True)

    groups = kit.GROUPS
    G = np.array([r[0] for r in meta])
    B = {m: np.vstack(bgv[m]) for m in MODES}

    adverse = [x for x in S if x["study"] == "0014" and x.get("state") == "adverse"]
    healthy = [x for x in S if x["study"] == "0014" and x.get("state") == "healthy"]
    d13 = [x for x in S if x["study"] == "0013"]
    seen, comb = set(), []
    for x in adverse + d13:   # 去重：同一数据集同一根 K 同方向只算一次（0013 S-0020/21；0013 S-0030=0014 S-0011；0013 S-0034=0014 S-0012）
        key = (x["contract_id"], x["tf"], x["s"], x.get("i"))
        if key in seen:
            continue
        seen.add(key)
        comb.append(x)
    sets = {"0014_adverse": adverse, "0014_slowHL": [x for x in adverse if x["hl_group"] == "slow"],
            "0014_fastHL": [x for x in adverse if x["hl_group"] == "fast"], "0013": d13, "combined_dedup": comb}

    res = {"params": {"K": SC.K, "W": SC.W, "EPS": SC.EPS, "M": SC.M, "KAP": SC.KAP, "FLOOR": SC.FLOOR,
                      "RUN_MIN": RUN_MIN, "RUN_LB": RUN_LB, "AWAY": AWAY, "NBG": NBG, "HALF": HALF},
           "n_bg": {g: int((G == g).sum()) for g in groups}, "auc": {}, "auc_alt_t_0014": {}}
    for m in MODES:
        res["auc"][m] = {}
        for j, nm in enumerate(names):
            res["auc"][m][nm] = {}
            for sname, rows in sets.items():
                for half in ("all", "odd", "even"):
                    rr = [x for x in rows if half == "all" or x["half"] == half]
                    out = {"pooled": [round(kit.auc([x["sc"][m][nm] for x in rr], B[m][:, j]), 3), len(rr)]}
                    for g in groups:
                        pg = [x["sc"][m][nm] for x in rr if x["group"] == g]
                        out[g] = [round(kit.auc(pg, B[m][G == g, j]), 3) if len(pg) and (G == g).any() else None, len(pg)]
                    res["auc"][m][nm][f"{sname}|{half}"] = out
        res["auc_alt_t_0014"][m] = {nm: round(kit.auc([x["sc_alt"][m][nm] for x in adverse], B[m][:, j]), 3)
                                    for j, nm in enumerate(names)}

    res["healthy_control"] = []
    for x in healthy:
        row = {"id": x["id"], "contract": x["contract_id"], "tf": x["tf"], "time": x["time_bar"]}
        for m in MODES:
            row[m] = {}
            for j, nm in enumerate(names):
                v = x["sc"][m][nm]
                b = B[m][G == x["group"], j]
                adv = [a["sc"][m][nm] for a in adverse]
                row[m][nm] = {"score": round(v, 3), "bg_pct": round(float(np.mean(b < v)), 3),
                              "adverse_above": int(sum(a > v for a in adv)), "adverse_n": len(adv),
                              "adverse_median": round(float(np.median(adv)), 3)}
        res["healthy_control"].append(row)

    def lab(x):
        return f"{x['study']} {x['id']} {x['contract_id'].split(':')[1]} {x['tf']} {'多' if x['s'] > 0 else '空'} {x['time_bar']}"
    res["lists_pm3"] = {}
    for j, nm in enumerate(names):
        cs = sorted(comb, key=lambda x: -np.nan_to_num(x["sc"]["pm3"][nm], nan=-9))
        top_bg, used = [], []
        for r in np.argsort(-B["pm3"][:, j]):
            mr = meta[r]
            if any(mr[1] == u[1] and mr[2] == u[2] and mr[3] == u[3] and abs(mr[4] - u[4]) < 20 for u in used):
                continue
            used.append(mr)
            top_bg.append(f"{mr[1].split(':')[1]} {mr[2]} {'多' if mr[3] > 0 else '空'} {bj(mr[5])} score={B['pm3'][r, j]:.3f}")
            if len(top_bg) == 5:
                break
        res["lists_pm3"][nm] = {
            "true_hits": [f"{lab(x)} score={x['sc']['pm3'][nm]:.3f}" for x in cs[:5]],
            "lookalike_false": top_bg,
            "misses": [f"{lab(x)} score={x['sc']['pm3'][nm]:.3f}" for x in cs[::-1][:5]],
        }
    res["bg_quantiles_q50_q75_q90_q95"] = {m: {nm: {g: [round(float(q), 3) for q in np.nanquantile(B[m][G == g, j], [.5, .75, .9, .95])]
                                                    for g in groups if (G == g).any()} for j, nm in enumerate(names)} for m in MODES}
    res["samples"] = [{k2: x.get(k2) for k2 in ("study", "id", "contract_id", "tf", "group", "s", "half", "state", "hl", "hl_group",
                                                 "time_bar", "in_trend", "run20", "sc", "i_alt_minus_i")} for x in S]
    (HERE / "recognition.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

    print("bg rows per group", res["n_bg"])
    for m in MODES:
        print(f"\n######## mode {m}")
        for nm in names:
            print("##", nm)
            for key, out in res["auc"][m][nm].items():
                print(f"  {key:22s}", " ".join(f"{g}:{v[0]}({v[1]})" for g, v in out.items() if v[1]))
            print("  0014 adverse at kit t_alt:", res["auc_alt_t_0014"][m][nm])
    print("\nhealthy", json.dumps(res["healthy_control"], ensure_ascii=False))
    print("\nlists", json.dumps(res["lists_pm3"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
