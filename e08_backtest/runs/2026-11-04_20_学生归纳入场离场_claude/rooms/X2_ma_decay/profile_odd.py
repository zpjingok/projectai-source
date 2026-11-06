"""X2 — 描述性画像：判断时刻的几个"原料量"，样本 vs 趋势背景的 AUC（不是候选分数，只是看原料；不算后续走势）。
只看奇数半做设计判断；偶数半一并打印但不用于选择。输出 profile_odd.json。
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
from recognition import samples, run20, RUN_MIN, AWAY  # noqa: E402

NB = 800


def feats(d, s):
    u, ma, C = d["u"], d["ma"], d["C"]
    v = {p: SC.velocity(d, p, s) for p in (3, 5, 10, 20, 35, 50)}
    f = {}
    with np.errstate(invalid="ignore", divide="ignore"):
        for p in (3, 10, 20, 35, 50):
            f[f"v{p}"] = v[p]
        f["v20_minus_v35"] = v[20] - v[35]
        f["sp10_20"] = s * (ma[10] - ma[20]) / u
        f["sp20_35"] = s * (ma[20] - ma[35]) / u
        f["sp20_50"] = s * (ma[20] - ma[50]) / u
        f["sp35_60"] = s * (ma[35] - ma[60]) / u
        f["ext_C_MA20"] = s * (C - ma[20]) / u
        f["r20"] = SC.decay_ratio(v[20]); f["r35"] = SC.decay_ratio(v[35])
        f["run20"] = run20(d, s)
        pk20 = SC._roll(v[20], SC.W + 1, "max")
        f["peak_v20"] = pk20
    return f


def main():
    S = samples()
    by = {}
    for x in S:
        by.setdefault((x["contract_id"], x["tf"]), []).append(x)
    bg = {}
    for cid, tf in kit.datasets(tfs=sorted({x["tf"] for x in S})):
        d = kit.load(cid, tf)
        here = by.get((cid, tf), [])
        idx = [kit.bar_index(d, x["t"]) for x in here]
        near = np.zeros(d["n"], bool)
        for i in idx:
            near[max(0, i - AWAY):i + AWAY + 1] = True
        for s in (1, -1):
            F = feats(d, s)
            for x, i in zip(here, idx):
                if x["s"] == s:
                    x["f"] = {k: float(a[i]) for k, a in F.items()}
            m = kit.in_trend(d, s) & (F["run20"] >= RUN_MIN) & ~near
            m[:200] = False
            m &= np.isfinite(F["v50"]) & np.isfinite(F["sp35_60"])
            cand = np.flatnonzero(m)
            if len(cand) > NB:
                cand = np.sort(np.random.default_rng(zlib.crc32(f"{cid}|{tf}|{s}".encode())).choice(cand, NB, replace=False))
            for k, a in F.items():
                bg.setdefault(k, []).extend(a[cand].tolist())
    adverse = [x for x in S if x["study"] == "0014" and x.get("state") == "adverse"]
    d13 = [x for x in S if x["study"] == "0013"]
    h = [x for x in S if x.get("state") == "healthy"][0]
    res = {}
    print(f"{'feat':16s} {'14odd':>6s} {'14ev':>6s} {'13odd':>6s} {'13ev':>6s}   bg_med   14adv_med  13_med  S-0006")
    for k in bg:
        b = np.array(bg[k])
        row = {f"{sn}_{hh}": round(kit.auc([x["f"][k] for x in rows if x["half"] == hh], b), 3)
               for sn, rows in (("0014", adverse), ("0013", d13)) for hh in ("odd", "even")}
        row.update(bg_med=round(float(np.nanmedian(b)), 3), adv_med=round(float(np.nanmedian([x["f"][k] for x in adverse])), 3),
                   d13_med=round(float(np.nanmedian([x["f"][k] for x in d13])), 3), healthy=round(h["f"][k], 3))
        res[k] = row
        print(f"{k:16s} {row['0014_odd']:6.3f} {row['0014_even']:6.3f} {row['0013_odd']:6.3f} {row['0013_even']:6.3f}   "
              f"{row['bg_med']:6.3f}   {row['adv_med']:6.3f}   {row['d13_med']:6.3f}  {row['healthy']:6.3f}")
    (HERE / "profile_odd.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
