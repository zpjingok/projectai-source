#!/usr/bin/env python3
"""Run 82 (Claude): ZPJ's stated reasons for not taking a trade, measured on every Run 81 "N" entry.
Pre-registration: prereg.md (written first). No new backtest: outcomes come from Run 81's trades.csv;
this script only adds seven numbers per trade, computed at the entry bar from data up to that bar.
Outputs: results.json, features.csv, report.md."""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
R81 = HERE.parent / "2026-11-11_81_bulge_impulse_entry_claude"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


r81 = _load("r81", R81 / "run.py")
r80, r56 = r81.r80, r81.r56
SHORTER = {20: 10, 10: 5, 5: 3}
LONGER = {10: 20, 20: 35, 35: 60}
TFS = r81.TFS

trades = []
for r in csv.DictReader((R81 / "trades.csv").open(encoding="utf-8")):
    if r["src"] not in ("N", "G"):
        continue
    for k in ("E2", "E3", "c1", "K", "body"):
        r[k] = float(r[k]) if r.get(k) not in ("", "None", None) else None
    r["idx"], r["side"], r["ts"] = int(float(r["idx"])), int(float(r["side"])), int(float(r["ts"]))
    trades.append(r)
N = [t for t in trades if t["src"] == "N"]
G = [t for t in trades if t["src"] == "G"]

cache = {}
for t in N:
    key = (t["symbol"], t["tf"])
    if key not in cache:
        bb = r81.load_series(f"KQ.i@{t['symbol']}", t["tf"])
        cache[key] = r56.prepare_series(bb)
    P = cache[key]
    M, A, C, O = P["M"], P["A"], P["C"], P["O"]
    i, side = t["idx"], t["side"]
    pf, ps = (int(x) for x in t["pair"].split("/"))
    a = A[i]

    def v(p, k):
        return side * (M[p][k] - M[p][k - 1]) / A[k] if (k >= 1 and A[k] and M[p][k] is not None and M[p][k - 1] is not None) else None

    k, age = i, 0
    while k >= 0 and M[pf][k] is not None and M[ps][k] is not None and side * (M[pf][k] - M[ps][k]) > 0:
        age += 1; k -= 1
    t["age"] = age / ps
    t["vf"] = v(pf, i)
    sh, lg = v(SHORTER[pf], i), v(LONGER[ps], i)
    t["shorter_with"] = None if sh is None else bool(sh > 0)
    t["longer_with"] = None if lg is None else bool(lg > 0)
    prev = C[max(0, i - 20):i]
    new_ext = bool(prev) and (C[i] > max(prev) if side == 1 else C[i] < min(prev))
    t["chase"] = bool(side * (C[i] - O[i]) / a >= 2.0 and new_ext)
    sp = [v(pf, j) for j in range(i - 19, i + 1)]
    sp = [x for x in sp if x is not None and x != 0]
    t["flips"] = sum(1 for x, y in zip(sp, sp[1:]) if (x > 0) != (y > 0))
    t["n1"] = None if t["E3"] is None else t["E3"] - t["c1"]
    t["n1_E2"] = None if t["E2"] is None else t["E2"] - t["c1"]

ok = [t for t in N if t["n1"] is not None and t["vf"] is not None]
med_age = float(np.median([t["age"] for t in ok])); med_vf = float(np.median([t["vf"] for t in ok])); med_fl = float(np.median([t["flips"] for t in ok]))
for t in ok:
    t["g_age"] = "年轻" if t["age"] <= med_age else "老"
    t["g_K"] = None if t["K"] is None else ("没减缓" if t["K"] >= 1 else "减缓了")
    t["g_vf"] = "有力" if t["vf"] > med_vf else "走平"
    t["g_shorter"] = None if t["shorter_with"] is None else ("顺" if t["shorter_with"] else "逆")
    t["g_longer"] = None if t["longer_with"] is None else ("顺" if t["longer_with"] else "逆")
    t["g_chase"] = "追" if t["chase"] else "不追"
    t["g_flips"] = "连贯" if t["flips"] <= med_fl else "不连贯"
    t["g_zpj"] = "会做" if (t["g_age"] == "年轻" and t["g_K"] == "没减缓" and t["g_shorter"] == "顺" and t["g_longer"] == "顺" and t["g_chase"] == "不追") else "其余"

rng = np.random.default_rng(r81.SEED + 82)
FACTORS = (("g_age", "走了多久", "年轻", "老"), ("g_K", "慢线保持率", "没减缓", "减缓了"), ("g_vf", "快线拐头力度", "有力", "走平"),
           ("g_shorter", "短一档均线", "顺", "逆"), ("g_longer", "长一档均线", "顺", "逆"), ("g_chase", "追", "不追", "追"), ("g_flips", "连贯", "连贯", "不连贯"),
           ("g_zpj", "合用：ZPJ 会做", "会做", "其余"))


def grp(rows, metric="n1"):
    v = [(t[metric], t["cluster"]) for t in rows if t[metric] is not None]
    if not v:
        return {"n": 0}
    x = np.array([a for a, _ in v]); b = r80.boot_mean(x, [c for _, c in v], rng)
    s = np.sort(x); k = max(1, len(s) // 100)
    return {"n": len(v), "mean": float(x.mean()), "z": b["z"], "win_pct": float(100 * (x > 0).mean()), "sum": float(x.sum()),
            "top1pct_sum": float(s[-k:].sum()), "mean_trim1pct": float(s[k:-k].mean()) if len(s) > 2 * k + 5 else None}


def dif(a, b, metric="n1"):
    va = [(t[metric], t["cluster"]) for t in a if t[metric] is not None]; vb = [(t[metric], t["cluster"]) for t in b if t[metric] is not None]
    return r80.boot_diff([x for x, _ in va], [c for _, c in va], [x for x, _ in vb], [c for _, c in vb], rng)


res = {"run": 82, "source": "Run 81 trades.csv (N)", "n_trades": len(ok), "medians": {"age": med_age, "vf": med_vf, "flips": med_fl}, "factors": {}}
for key, name, good, bad in FACTORS:
    fac = {"name": name, "good": good, "bad": bad, "na": sum(t[key] is None for t in ok), "by_tf": {}}
    for tf in list(TFS) + ["all"]:
        rows = [t for t in ok if tf == "all" or t["tf"] == tf]
        A_, B_ = [t for t in rows if t[key] == good], [t for t in rows if t[key] == bad]
        fac["by_tf"][tf] = {"good": grp(A_), "bad": grp(B_), "diff": dif(A_, B_), "good_E2": grp(A_, "n1_E2"), "bad_E2": grp(B_, "n1_E2"), "diff_E2": dif(A_, B_, "n1_E2")}
    pooled = fac["by_tf"]["all"]["diff"]["diff"]
    fac["tfs_same_sign"] = sum(1 for tf in TFS if fac["by_tf"][tf]["diff"]["diff"] is not None and pooled is not None and (fac["by_tf"][tf]["diff"]["diff"] > 0) == (pooled > 0))
    zz = fac["by_tf"]["all"]["diff"]["z"]
    fac["holds"] = bool(zz is not None and zz >= 2 and pooled > 0 and fac["tfs_same_sign"] >= 6)
    res["factors"][key] = fac
for t in G:
    t["n1"] = None if t["E3"] is None else t["E3"] - t["c1"]
res["gear_E3"] = {tf: grp([t for t in G if tf == "all" or t["tf"] == tf]) for tf in list(TFS) + ["all"]}
zp = [t for t in ok if t["g_zpj"] == "会做"]
res["zpj_vs_gear"] = {tf: dif([t for t in zp if tf == "all" or t["tf"] == tf], [t for t in G if tf == "all" or t["tf"] == tf]) for tf in list(TFS) + ["all"]}
res["zpj_by_symbol"] = {c: grp([t for t in zp if t["symbol"] == c]) for c in sorted({t["symbol"] for t in zp})}

# check the encoding on the 20 trades ZPJ annotated
picks = json.loads((R81 / "gallery_picks.json").read_text(encoding="utf-8"))
byk = {(t["symbol"], t["tf"], r81.dt.datetime.fromtimestamp(t["ts"], r81.dt.timezone.utc).strftime("%Y-%m-%d %H:%M")): t for t in ok}
res["annotated"] = []
for p in picks:
    t = byk.get((p["symbol"], p["tf"], p["entry_time"]))
    if t and p["tag"][0] in "AB":
        res["annotated"].append({"tag": p["tag"], "pair": t["pair"], "age": round(t["age"], 2), "g_age": t["g_age"], "K": None if t["K"] is None else round(t["K"], 2), "g_K": t["g_K"],
                                 "vf": round(t["vf"], 3), "g_vf": t["g_vf"], "shorter": t["g_shorter"], "longer": t["g_longer"], "chase": t["g_chase"], "flips": t["flips"], "g_flips": t["g_flips"], "zpj": t["g_zpj"]})
(HERE / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
cols = ["symbol", "tf", "ts", "idx", "side", "pair", "age", "K", "vf", "shorter_with", "longer_with", "chase", "flips", "g_zpj", "n1", "n1_E2", "cluster"]
with (HERE / "features.csv").open("w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(ok)

z = lambda x: "—" if x is None else f"{x:+.2f}"
m = lambda x: "—" if x is None else f"{x:+.3f}"
L = ["# Run 82：ZPJ 看图说的理由，在 Run 81 全部新入场上验证（Claude，2026-11-11）\n",
     f"> 预登记 `prereg.md`；ZPJ 备注原文 `zpj_notes.txt`。入场和结果来自 Run 81（N 组），可用 {len(ok)} 笔。结果 = 吊灯出场扣 1 tick 的每笔净 R。数字全部来自 `results.json`。未经第二人复验。",
     f"> 中位数分界：走了多久 {med_age:.2f} 个慢线周期；快线速度 {med_vf:.3f} ATR / 根；变号次数 {med_fl:.0f}。\n",
     "## 一、先查编码：ZPJ 备注过的 20 笔，这几个量是多少\n",
     "| 编号 | 均线对 | 走了多久 | 慢线保持率 | 快线速度 | 短一档 | 长一档 | 追 | 变号次数 | 合用判定 |", "|---|---|---|---|---|---|---|---|---|---|"]
for a in res["annotated"]:
    L.append(f"| {a['tag']} | {a['pair']} | {a['age']}（{a['g_age']}） | {a['K']}（{a['g_K']}） | {a['vf']}（{a['g_vf']}） | {a['shorter']} | {a['longer']} | {a['chase']} | {a['flips']}（{a['g_flips']}） | {a['zpj']} |")
L += ["\n## 二、每条理由：好的一组 对 差的一组（全部周期合并）\n",
      "| 理由 | 好组 | 笔数 | 每笔净R / z | 胜率 | 差组 | 笔数 | 每笔净R / z | 胜率 | 差 / z | 9 个周期里同方向 | 反向好K出场的差 / z | 站得住 |", "|---|---|---:|---|---:|---|---:|---|---:|---|---:|---|---|"]
for key, fac in res["factors"].items():
    b = fac["by_tf"]["all"]; g, w = b["good"], b["bad"]
    L.append(f"| {fac['name']} | {fac['good']} | {g['n']} | {m(g.get('mean'))} / {z(g.get('z'))} | {g.get('win_pct', 0):.1f}% | {fac['bad']} | {w['n']} | {m(w.get('mean'))} / {z(w.get('z'))} | {w.get('win_pct', 0):.1f}% | "
             f"{m(b['diff']['diff'])} / {z(b['diff']['z'])} | {fac['tfs_same_sign']} | {m(b['diff_E2']['diff'])} / {z(b['diff_E2']['z'])} | {'是' if fac['holds'] else '否'} |")
L += ["\n## 三、合用（ZPJ 会做）按周期，和齿轮比\n", "| 周期 | 会做 笔数 | 会做 每笔净R / z | 去掉两头各 1% | 其余 每笔净R | 会做 − 其余 / z | 齿轮 每笔净R | 会做 − 齿轮 / z |", "|---|---:|---|---:|---:|---|---:|---|"]
fz = res["factors"]["g_zpj"]
for tf in list(TFS) + ["all"]:
    b = fz["by_tf"][tf]; g = res["gear_E3"][tf]; d = res["zpj_vs_gear"][tf]
    L.append(f"| {tf} | {b['good']['n']} | {m(b['good'].get('mean'))} / {z(b['good'].get('z'))} | {m(b['good'].get('mean_trim1pct'))} | {m(b['bad'].get('mean'))} | {m(b['diff']['diff'])} / {z(b['diff']['z'])} | {m(g.get('mean'))} | {m(d['diff'])} / {z(d['z'])} |")
L += ["\n## 四、每条理由按周期的差（好组 − 差组，每笔净R / z）\n", "| 理由 | " + " | ".join(TFS) + " |", "|---|" + "---|" * len(TFS)]
for key, fac in res["factors"].items():
    L.append(f"| {fac['name']} | " + " | ".join(f"{m(fac['by_tf'][tf]['diff']['diff'])} / {z(fac['by_tf'][tf]['diff']['z'])}" for tf in TFS) + " |")
(HERE / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
