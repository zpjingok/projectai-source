#!/usr/bin/env python3
"""
Run 88: S-trend 第一阶段分层检验（长度 × 幅度）
依据：本文件夹 plan.md（跑前写定）。只读导入 Run 87 的 run.py（sha256 前 12 位核对），不改它。
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

sys.dont_write_bytecode = True
RUN_DIR = Path(__file__).resolve().parent
ROOT = RUN_DIR.parents[2]
R87_PATH = ROOT / "e08_backtest" / "runs" / "2026-11-12_87_S趋势第一阶段拉开几何_antigravity" / "run.py"
R87_SHA12 = "c1a9ef2dd6ce"
assert hashlib.sha256(R87_PATH.read_bytes()).hexdigest()[:12] == R87_SHA12, "Run 87 run.py changed"
spec = importlib.util.spec_from_file_location("r87", R87_PATH)
r87 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r87)
core = r87.core

RNG_SEED = 20261112 + 88
B = 1000
NQ = 5
MODE = "E1"
TARGETS = ["M3a", "M3b", "M3c", "M4", "M5", "M6"]
EXPECT = {"M3a": 1, "M3b": 1, "M3c": 1, "M4": -1, "M5": -1, "M6": 0}  # Run 87 / ZPJ 方向；0 = 无事先方向
LAYERS = ["none", "M2", "C1", "M2xC1"]


def load_pos_bg():
    pos_raw = []
    for fp in sorted(r87.SAMPLES_0012_DIR.glob("S-*.json")):
        d = json.loads(fp.read_text(encoding="utf-8"))
        if d.get("deleted") or d.get("main_judgment_time") is None or d.get("direction") not in ("long", "short"):
            continue
        segs = d.get("ma_segments") or []
        fp_ = [int(x["period"]) for x in segs if x.get("semantic_role") == "pullback_end_evidence"]
        sp_ = [int(x["period"]) for x in segs if x.get("semantic_role") == "trend_context"]
        if not fp_ or not sp_ or min(sp_) <= max(fp_):
            continue
        pos_raw.append({"sample_id": f"STR-V2-0012/{d['id']}", "cid": d["contract_id"], "tf_raw": d["timeframe"],
                        "tf": r87.native_tf(d["timeframe"]), "side": 1 if d["direction"] == "long" else -1,
                        "jt": int(d["main_judgment_time"]), "f": max(fp_), "s": min(sp_),
                        "event": (d.get("research_meta") or {}).get("event_id") or f"STR-V2-0012/{d['id']}",
                        "root": r87.normalize_symbol_root(d["contract_id"])})
    per = defaultdict(set)
    for p in pos_raw:
        per[(p["cid"], p["tf"])].update({p["f"], p["s"]})
    pos = []
    for p in pos_raw:
        ser = r87.load_series(p["cid"], p["tf"], per[(p["cid"], p["tf"])])
        if ser is None:
            continue
        J = r87.find_bar(ser, p["jt"], exact=(p["tf_raw"] == p["tf"]))
        if J is None:
            continue
        pv = r87.PairView(ser, p["f"], p["s"], p["side"])
        st, why = r87.sample_stage1(pv, J, MODE)
        if st is None:
            continue
        pos.append({**p, **st, "combo": (p["cid"], p["tf"], p["f"], p["s"], p["side"])})
    excl = defaultdict(set)
    for p in pos_raw:
        excl[p["root"]].update(r87.adjacent_weeks(p["jt"]))
    npc = Counter(p["combo"] for p in pos)
    bg = []
    for combo in sorted(npc, key=str):
        cid, tf, f, s, side = combo
        ser = r87.load_series(cid, tf, {f, s})
        if ser is None:
            continue
        pv = r87.PairView(ser, f, s, side)
        root = r87.normalize_symbol_root(cid)
        keep = [int(i) for i in pv.crosses() if r87.iso_week(int(ser["times"][i])) not in excl[root]]
        if len(keep) > r87.BG_CAP_PER_COMBO:
            hseed = int(hashlib.sha256(repr(combo).encode()).hexdigest()[:8], 16)
            sub = np.random.default_rng(r87.RNG_SEED + 0 + hseed).choice(len(keep), r87.BG_CAP_PER_COMBO, replace=False)
            keep = [keep[i] for i in sorted(sub)]
        rows = []
        for tc in keep:
            st, why = pv.stage1(tc, MODE)
            if st is None:
                continue
            st.update({"cluster": f"{root}__{r87.iso_week(int(ser['times'][tc]))}", "combo": combo, "tf": tf})
            rows.append(st)
        if not rows:
            continue
        w = npc[combo] / len(rows)
        for rw in rows:
            rw["w"] = w
        bg.extend(rows)
    cw = {r["combo"] for r in bg}
    pos = [p for p in pos if p["combo"] in cw]
    return pos, bg


def edges_weighted(x, w, nq):
    return [r87.wquantile(x, w, q / nq) for q in range(1, nq)]


def cell_of(x, edges):
    return np.searchsorted(np.asarray(edges), x, side="right")


class StratAuc:
    """同格加权 AUC：只比较同一格里的正例和对照；各格按 (正例权重和 × 对照权重和) 合并。"""

    def __init__(self, xp, cp, gp, xb, wb, cb, gb, dp, db):
        mp, mb = np.isfinite(xp), np.isfinite(xb)
        self.cells = []
        for g in np.unique(gp[mp]):
            ip = np.nonzero(mp & (gp == g))[0]
            ib = np.nonzero(mb & (gb == g))[0]
            if len(ip) == 0 or len(ib) == 0:
                continue
            o = np.argsort(xb[ib], kind="mergesort")
            ib = ib[o]
            xs = xb[ib]
            self.cells.append({"ip": ip, "cp": cp[ip], "ws": wb[ib], "cs": cb[ib],
                               "lo": np.searchsorted(xs, xp[ip], "left"), "hi": np.searchsorted(xs, xp[ip], "right")})
        self.dp, self.db = dp, db
        self.n_pos = int(sum(len(c["ip"]) for c in self.cells))
        self.n_pos_dropped = int(mp.sum()) - self.n_pos

    def _calc(self, wpf, wbf):
        num = den = 0.0
        for c in self.cells:
            wp = wpf(c)
            ws = wbf(c)
            cw = np.concatenate([[0.0], np.cumsum(ws)])
            if cw[-1] <= 0 or wp.sum() <= 0:
                continue
            num += float(np.sum(wp * (cw[c["lo"]] + 0.5 * (cw[c["hi"]] - cw[c["lo"]]))))
            den += float(wp.sum() * cw[-1])
        return num / den if den > 0 else float("nan")

    def point(self):
        return self._calc(lambda c: np.ones(len(c["ip"])), lambda c: c["ws"])

    def summary(self):
        a = self.point()
        bs = np.array([self._calc(lambda c, b=b: self.dp[b][c["cp"]].astype(float),
                                  lambda c, b=b: c["ws"] * self.db[b][c["cs"]]) for b in range(self.dp.shape[0])])
        bs = bs[np.isfinite(bs)]
        sd = float(np.std(bs, ddof=1)) if len(bs) > 2 else float("nan")
        return {"auc": r87.r4(a), "z": r87.r4((a - 0.5) / sd) if sd > 0 else None,
                "ci95": [r87.r4(np.percentile(bs, 2.5)), r87.r4(np.percentile(bs, 97.5))],
                "n_pos": self.n_pos, "n_pos_dropped_no_bg_in_cell": self.n_pos_dropped}


def verdict(k, s):
    a, z = s["auc"], s["z"]
    if a is None or z is None:
        return "na"
    e = EXPECT[k]
    if e == 1:
        return "independent_info" if (a >= 0.55 and z >= 2) else "confounded_or_weak"
    if e == -1:
        if a <= 0.45 and z <= -2:
            return "independent_info"
        if a >= 0.55 and z >= 2:
            return "still_reversed"
        return "confounded_or_weak"
    return "independent_info" if (abs(a - 0.5) >= 0.05 and abs(z) >= 2) else "confounded_or_weak"


def main():
    t0 = time.time()
    rng = np.random.default_rng(RNG_SEED)
    pos, bg = load_pos_bg()
    print(f"pos={len(pos)} bg={len(bg)} t={time.time() - t0:.0f}s", flush=True)
    col = lambda rows, k: np.asarray([np.nan if r.get(k) is None else float(r[k]) for r in rows], dtype=float)  # noqa: E731
    wb = np.asarray([r["w"] for r in bg])
    pev = sorted({p["event"] for p in pos})
    bcl = sorted({r["cluster"] for r in bg})
    cp = np.asarray([pev.index(p["event"]) for p in pos])
    bmap = {c: i for i, c in enumerate(bcl)}
    cb = np.asarray([bmap[r["cluster"]] for r in bg])
    dp = np.stack([np.bincount(rng.integers(0, len(pev), len(pev)), minlength=len(pev)) for _ in range(B)])
    db = np.stack([np.bincount(rng.integers(0, len(bcl), len(bcl)), minlength=len(bcl)) for _ in range(B)])

    e_m2 = edges_weighted(col(bg, "M2"), wb, NQ)
    e_c1 = edges_weighted(col(bg, "C1"), wb, NQ)
    cells = {}
    for lay in LAYERS:
        if lay == "none":
            gp, gb = np.zeros(len(pos), int), np.zeros(len(bg), int)
        elif lay == "M2":
            gp, gb = cell_of(col(pos, "M2"), e_m2), cell_of(col(bg, "M2"), e_m2)
        elif lay == "C1":
            gp, gb = cell_of(col(pos, "C1"), e_c1), cell_of(col(bg, "C1"), e_c1)
        else:
            gp = cell_of(col(pos, "M2"), e_m2) * NQ + cell_of(col(pos, "C1"), e_c1)
            gb = cell_of(col(bg, "M2"), e_m2) * NQ + cell_of(col(bg, "C1"), e_c1)
        cells[lay] = (gp, gb)

    layers = {}
    for lay in LAYERS:
        gp, gb = cells[lay]
        layers[lay] = {}
        for k in TARGETS:
            layers[lay][k] = StratAuc(col(pos, k), cp, gp, col(bg, k), wb, cb, gb, dp, db).summary()
        print(f"[{lay}] t={time.time() - t0:.0f}s", flush=True)
    # 分格残余检查（诊断，不是预测）：同格里正例的长度 / 幅度 / 速度是否仍高于对照
    resid = {}
    gp, gb = cells["M2xC1"]
    for k in ("M2", "C1", "C3", "C2", "M1b"):
        resid[k] = StratAuc(col(pos, k), cp, gp, col(bg, k), wb, cb, gb, dp, db).summary()

    gp, gb = cells["M2xC1"]
    grid = []
    for g in range(NQ * NQ):
        grid.append({"m2_bin": g // NQ, "c1_bin": g % NQ, "n_pos": int((gp == g).sum()), "n_bg": int((gb == g).sum()),
                     "bg_wshare": r87.r4(wb[gb == g].sum() / wb.sum())})
    by_tf = {}
    tfs = sorted({p["tf"] for p in pos}, key=lambda x: r87.TF_SECONDS.get(x, 10**9))
    for tf in tfs:
        ip = np.asarray([i for i, p in enumerate(pos) if p["tf"] == tf])
        ib = np.asarray([i for i, r in enumerate(bg) if r["tf"] == tf])
        row = {"tf": tf, "n_pos": int(len(ip))}
        for k in TARGETS:
            sa = StratAuc(col(pos, k)[ip], cp[ip], gp[ip], col(bg, k)[ib], wb[ib], cb[ib], gb[ib], dp[:1], db[:1])
            row[k] = r87.r4(sa.point())
        by_tf[tf] = row
    tf_dir = {}
    for k in TARGETS:
        v = [r[k] for r in by_tf.values() if r[k] is not None]
        tf_dir[k] = {"n_tf": len(v), "n_above_half": int(sum(1 for x in v if x > 0.5))}

    verdicts = {k: verdict(k, layers["M2xC1"][k]) for k in TARGETS}
    res = {
        "run": "Run 88", "title": "S趋势第一阶段分层检验（长度×幅度）",
        "manifest": core.build_core_manifest(data_cutoff=r87.DATA_CUTOFF),
        "config": {"run87_sha12": R87_SHA12, "mode": MODE, "nq": NQ, "B": B, "rng_seed": RNG_SEED,
                   "consts": [0, 1, 2, 3, 4, 5, 6, 25, 95, 0.05, 0.45, 0.55, 279, 22201, 87, 88],
                   "measure_cn": {k: r87.MEASURE_CN[k] for k in TARGETS + ["M2", "C1", "C2", "C3", "M1b"]},
                   "expect_direction": EXPECT},
        "sanity": {"n_pos": len(pos), "n_bg": len(bg), "matches_run87": (len(pos) == 279 and len(bg) == 22201)},
        "edges": {"M2": [r87.r4(x) for x in e_m2], "C1": [r87.r4(x) for x in e_c1]},
        "layers": layers, "grid": grid, "by_tf_M2xC1": by_tf, "tf_direction_M2xC1": tf_dir,
        "verdicts": verdicts, "residual_check_M2xC1": resid, "elapsed_sec": r87.r4(time.time() - t0),
    }
    md = build_report(res)
    ok, missing = core.verify_report_numbers_in_json(re.sub(r"STR-V2-\d{4}", " ", md), json.loads(json.dumps(res, default=str)))
    res["report_number_check"] = {"ok": bool(ok), "n_missing": len(missing), "missing_head": missing[:30]}
    (RUN_DIR / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(md, encoding="utf-8")
    print(f"report numbers verified: {ok}; missing={missing[:20]}; done {time.time() - t0:.0f}s")


def build_report(R):
    L = []
    a = L.append
    f4 = lambda x: "—" if x is None else f"{x:.4f}"  # noqa: E731
    fz = lambda x: "—" if x is None else f"{x:+.4f}"  # noqa: E731
    cn = {"independent_info": "有独立信息（预测失败）", "confounded_or_weak": "混淆 / 太弱（符合预测）",
          "still_reversed": "仍反向", "na": "—"}
    a("# Run 88 · S趋势第一阶段分层检验（长度 × 幅度）")
    a("")
    a(f"> 沿用 Run 87（sha256 前 12 位 `{R['config']['run87_sha12']}`）的正例、对照、E1 终点、环境加权与聚类；只改一件事：在“拉开时钟 M2 × 峰值间距÷ATR（C1）”同格里比。不产生交易。数字全部由 `results.json` 生成。未经第二人复验。")
    a("")
    s = R["sanity"]
    a(f"- 核对：正例 `{s['n_pos']}`、对照 `{s['n_bg']}`，与 Run 87 一致 = `{s['matches_run87']}`。")
    a(f"- 分档边界（对照加权五分位）：M2 = {', '.join(f4(x) for x in R['edges']['M2'])}；C1 = {', '.join(f4(x) for x in R['edges']['C1'])}。")
    a("")
    a("## 结论（主结果 = 25 格同格 AUC）")
    a("")
    for k, v in R["verdicts"].items():
        x = R["layers"]["M2xC1"][k]
        a(f"- **{k}**（{R['config']['measure_cn'][k]}）：AUC {f4(x['auc'])}（z {fz(x['z'])}）→ {cn[v]}")
    a("")
    a("## 分格残余检查（诊断：同格里正例的长度 / 幅度 / 速度是否仍高于对照；≈0.5 说明分格控制住了）")
    a("")
    for k, x in R["residual_check_M2xC1"].items():
        a(f"- {k}：同格 AUC {f4(x['auc'])}（z {fz(x['z'])}）")
    a("")
    a("## 逐层（不分格 → 只按长度 → 只按幅度 → 长度×幅度）")
    a("")
    a("| 量 | 不分格 | 只按 M2 | 只按 C1 | M2×C1 |")
    a("|---|---|---|---|---|")
    for k in TARGETS:
        a(f"| {k} | " + " | ".join(f"{f4(R['layers'][l][k]['auc'])} ({fz(R['layers'][l][k]['z'])})" for l in LAYERS) + " |")
    a("")
    a("主结果 95% 区间与正例数：")
    for k in TARGETS:
        x = R["layers"]["M2xC1"][k]
        a(f"- {k}：{f4(x['ci95'][0])}~{f4(x['ci95'][1])}，正例 {x['n_pos']}（因同格无对照剔除 {x['n_pos_dropped_no_bg_in_cell']}）")
    a("")
    a("## 按周期（M2×C1 同格 AUC 点估计）")
    a("")
    a("| 周期 | n正例 | " + " | ".join(TARGETS) + " |")
    a("|---|---|" + "---|" * len(TARGETS))
    for tf, r in R["by_tf_M2xC1"].items():
        a(f"| {tf} | {r['n_pos']} | " + " | ".join(f4(r[k]) for k in TARGETS) + " |")
    a("")
    a("周期同向（AUC > 0.5 的周期数 / 有值周期数）：" + "，".join(f"{k} {v['n_above_half']}/{v['n_tf']}" for k, v in R["tf_direction_M2xC1"].items()))
    a("")
    a("## 25 格分布（行 = M2 档，列 = C1 档；格内：正例 / 对照）")
    a("")
    a("| M2 档 \\ C1 档 | " + " | ".join(str(j) for j in range(R["config"]["nq"])) + " |")
    a("|---|" + "---|" * R["config"]["nq"])
    for i in range(R["config"]["nq"]):
        a(f"| {i} | " + " | ".join(f"{g['n_pos']} / {g['n_bg']}" for g in R["grid"] if g["m2_bin"] == i) + " |")
    a("")
    a("## 局限")
    a("")
    a("- 6 个量同时检验，|z| ≥ 2 只当线索。正例是事后画的成功段。分格只控制了长度和幅度两个维度，别的混淆（如速度）没控制。")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
