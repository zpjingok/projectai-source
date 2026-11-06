"""X2 — 变体试验记录（总共 <= 20 个组合；只按奇数半选，偶数半只看不选）+ 消融/简单对照。
不是回测，不看任何判断时刻之后的走势。输出 variants.json。
运行：cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B -W ignore <本文件>
"""
from __future__ import annotations

import json
import sys
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1])); sys.path.insert(0, str(HERE))
import kit  # noqa: E402
import score as SC  # noqa: E402
from recognition import samples, wmax, run20, RUN_MIN, AWAY, NBG  # noqa: E402

NB = 800  # 变体试验用较小背景（每数据集每方向 800 根），节省时间；主结果见 recognition.json


def variant_scores(d, s):
    u, ma = d["u"], d["ma"]
    v = {p: SC.velocity(d, p, s) for p in (3, 5, 10, 20, 35)}
    out = {}
    r20, r35 = SC.decay_ratio(v[20]), SC.decay_ratio(v[35])
    out["S1_base(min,W20,M5)"] = SC.scores(d, s)["S1_slow_sync_decel"]
    out["S1_v1_mean(r20,r35)"] = SC._roll((r20 + r35) / 2, SC.M, "mean")
    out["S1_v2_M1"] = np.where(np.isnan(r20) | np.isnan(r35), np.nan, np.fmin(r20, r35))
    out["S1_v3_W10"] = SC._roll(np.fmin(SC.decay_ratio(v[20], 10), SC.decay_ratio(v[35], 10)), SC.M, "mean")
    with np.errstate(invalid="ignore", divide="ignore"):
        g2 = s * (ma[20] - ma[35]) / u
    pk = SC._roll(g2, SC.W + 1, "max")
    with np.errstate(invalid="ignore", divide="ignore"):
        out["S1_v4_pair_converge"] = np.clip((pk - g2) / np.fmax(pk, SC.FLOOR), 0, 2)
    base = SC.scores(d, s)
    out["S2_base(KAP1,3/5/10/20)"] = base["S2_fast_fan_fold"]
    for nm, kap, grp in (("S2_v1_KAP0.5", 0.5, (3, 5, 10, 20)), ("S2_v2_5/10/20/35", 1.0, (5, 10, 20, 35))):
        prs = [(a, b) for i, a in enumerate(grp) for b in grp[i + 1:]]
        with np.errstate(invalid="ignore", divide="ignore"):
            E = np.mean([np.tanh(s * (ma[a] - ma[b]) / (kap * u)) for a, b in prs], axis=0)
        out[nm] = SC._roll(E, SC.W + 1, "max") - E
    out["S3_base"] = base["S3_fast_slow_decouple"]
    with np.errstate(invalid="ignore", divide="ignore"):
        g = s * (ma[10] - ma[20]) / u
    gpk = SC._roll(g, SC.W + 1, "max")
    with np.errstate(invalid="ignore", divide="ignore"):
        give = np.clip((gpk - g) / np.fmax(gpk, SC.FLOOR), 0, 2)
    push = np.fmax((v[3] + v[5]) / 2, 0)
    out["S3_v1_push=v3"] = np.sqrt(np.fmax(v[3], 0) * give)
    out["S3_v2_lag=r20"] = np.sqrt(push * r20)
    # ---- 消融 / 简单对照（不算进 20 个组合：它们不是候选，是用来量"增量"的尺子）
    out["ABL_push_only"] = push
    out["ABL_give_only"] = give
    out["BASE_ext_C-MA20"] = s * (d["C"] - ma[20]) / u
    out["BASE_ret5"] = s * (d["C"] - np.r_[np.full(5, np.nan), d["C"][:-5]]) / u
    out["BASE_MA5x10_cross_against"] = (s * (ma[5] - ma[10]) < 0).astype(float)
    return out


def main():
    S = samples()
    tfs = sorted({x["tf"] for x in S})
    by = {}
    for x in S:
        by.setdefault((x["contract_id"], x["tf"]), []).append(x)
    bgv = {}
    names = None
    for cid, tf in kit.datasets(tfs=tfs):
        d = kit.load(cid, tf)
        here = by.get((cid, tf), [])
        idx = [kit.bar_index(d, x["t"]) for x in here]
        near = np.zeros(d["n"], bool)
        for i in idx:
            near[max(0, i - AWAY):i + AWAY + 1] = True
        for s in (1, -1):
            V = {k: wmax(a) for k, a in variant_scores(d, s).items()}
            names = list(V)
            for x, i in zip(here, idx):
                if x["s"] == s:
                    x["v"] = {k: float(V[k][i]) for k in names}
            m = kit.in_trend(d, s) & (run20(d, s) >= RUN_MIN) & ~near
            m[:200] = False
            m &= np.isfinite(V["S1_base(min,W20,M5)"]) & np.isfinite(V["S3_base"])
            cand = np.flatnonzero(m)
            if len(cand) > NB:
                cand = np.sort(np.random.default_rng(zlib.crc32(f"{cid}|{tf}|{s}".encode())).choice(cand, NB, replace=False))
            g = kit.tf_group(tf)
            for k in names:
                bgv.setdefault(k, {}).setdefault(g, []).extend(V[k][cand].tolist())
    adverse = [x for x in S if x["study"] == "0014" and x.get("state") == "adverse"]
    d13 = [x for x in S if x["study"] == "0013"]
    seen, comb = set(), []
    for x in adverse + d13:
        key = (x["contract_id"], x["tf"], x["s"], kit.bar_index(kit.load(x["contract_id"], x["tf"]), x["t"]))
        if key not in seen:
            seen.add(key); comb.append(x)
    healthy = [x for x in S if x.get("state") == "healthy"][0]
    allbg = {k: np.concatenate([np.array(v) for v in bgv[k].values()]) for k in names}
    res = {}
    print(f"{'variant':28s} {'0014odd':>8s} {'0014ev':>8s} {'0013odd':>8s} {'0013ev':>8s} {'combOdd':>8s} {'combEv':>8s}  healthy<adv")
    for k in names:
        row = {}
        for sn, rows in (("0014", adverse), ("0013", d13), ("comb", comb)):
            for h in ("odd", "even"):
                rr = [x["v"][k] for x in rows if x["half"] == h]
                row[f"{sn}_{h}"] = round(kit.auc(rr, allbg[k]), 3)
        hv = healthy["v"][k]
        row["healthy_score"] = round(hv, 3)
        row["adverse_above_healthy"] = int(sum(x["v"][k] > hv for x in adverse))
        res[k] = row
        print(f"{k:28s} " + " ".join(f"{row[c]:8.3f}" for c in ("0014_odd", "0014_even", "0013_odd", "0013_even", "comb_odd", "comb_even"))
              + f"  {row['adverse_above_healthy']}/11")
    (HERE / "variants.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
