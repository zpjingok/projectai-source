#!/usr/bin/env python3
"""把 run47_results.json 汇总成 markdown 表（写到 tables.md），供 report.md 引用。"""

from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = json.loads((HERE / "run47_results.json").read_text(encoding="utf-8"))
R46 = json.loads((HERE / "run46_results.json").read_text(encoding="utf-8"))
MAIN = R["symbols_main"]
RUN46_SEEN = {"KQ.i@DCE.p", "KQ.i@CZCE.OI", "KQ.i@CZCE.SA", "KQ.i@DCE.jm", "KQ.i@SHFE.ni", "KQ.i@SHFE.ru", "KQ.i@SHFE.sp"}
NEW7 = [s for s in MAIN if s not in RUN46_SEEN]
PAIRS = ["240m->60m", "120m->60m", "120m->30m", "120m->10m", "60m->15m", "60m->10m"]
STAGES = ["L0_Run43_Base", "L0_Run43_X2Exit", "L4_Full_Run45", "LOO_Drop_E3", "D1_Minimal_3Param_5MA", "D2_Minimal_M35_ClearM20", "D3_Minimal_Combo_X2Exit"]
D3 = "D3_Minimal_Combo_X2Exit"
SH = dt.timezone(dt.timedelta(hours=8))
out: list[str] = []


def pf(rs: list[float]) -> float:
    gw = sum(r for r in rs if r > 0)
    gl = -sum(r for r in rs if r < 0)
    return round(gw / gl, 2) if gl > 0 else 99.9


def pool(syms: list[str], pk: str, stg: str, mode: str = "Safe_Pyramiding") -> tuple[int, float, int, int]:
    n, s, pos, have = 0, 0.0, 0, 0
    for sym in syms:
        cell = R["per_symbol_pair"][sym].get(pk, {})
        if stg not in cell:
            continue
        m = cell[stg][mode]
        have += 1
        n += m["n"]
        s += m["sumR"]
        pos += m["sumR"] > 0
    return n, s, pos, have


def fmt_pool(syms: list[str], pk: str, stg: str, mode: str = "Safe_Pyramiding") -> str:
    n, s, pos, have = pool(syms, pk, stg, mode)
    return f"{n} / {s:+.1f}R ({s / n:+.3f}) {pos}/{have}" if n else "0"


# 0. 自检：run47 的 KQ.i@DCE.p 是否与 Run 46 JSON 逐格一致
mism = 0
for pk in PAIRS:
    for stg, v in R46["per_pair_ablation"]["KQ.i@DCE.p"][pk]["stages"].items():
        a = R["per_symbol_pair"]["KQ.i@DCE.p"][pk][stg]
        if a["Safe_Pyramiding"] != v["Safe_Pyramiding"] or a["Single_Pos"] != v["Single_Pos"]:
            mism += 1
out.append(f"自检：run47 的 KQ.i@DCE.p 6 周期对 × 13 阶梯 与 Run 46 JSON 不一致格数 = {mism}\n")

# 1. 逐周期对 · 全宇宙 14 品种合计
for title, syms in (("全宇宙 14 个 KQ.i 指数", MAIN), ("其中 Run 46 已看过的 7 个", sorted(RUN46_SEEN)), ("其中 Run 46 没看过的 7 个", NEW7)):
    out.append(f"\n### 逐周期对 · {title}（Safe_Pyramiding；笔数 / sumR (avgR) 盈利品种数/有数据品种数）\n")
    out.append("| 阶梯 | " + " | ".join(PAIRS) + " |")
    out.append("|---|" + "---|" * len(PAIRS))
    for stg in STAGES:
        out.append(f"| `{stg}` | " + " | ".join(fmt_pool(syms, pk, stg) for pk in PAIRS) + " |")
    out.append(f"| `{D3}` Single_Pos | " + " | ".join(fmt_pool(syms, pk, D3, "Single_Pos") for pk in PAIRS) + " |")

# 2. D3 逐品种 × 周期对
out.append("\n### D3 逐品种 × 周期对（Safe_Pyramiding：笔数 / sumR）\n")
out.append("| 品种 | " + " | ".join(PAIRS) + " | 合计 |")
out.append("|---|" + "---|" * (len(PAIRS) + 1))
for sym in MAIN + R["symbols_appendix"]:
    cells, tn, ts = [], 0, 0.0
    for pk in PAIRS:
        c = R["per_symbol_pair"][sym].get(pk, {})
        if D3 not in c:
            cells.append("—")
            continue
        m = c[D3]["Safe_Pyramiding"]
        tn += m["n"]
        ts += m["sumR"]
        cells.append(f"{m['n']} / {m['sumR']:+.1f}")
    tag = "（附录，tianqin_live）" if sym not in MAIN else ("" if sym in RUN46_SEEN else " 🆕")
    out.append(f"| {sym}{tag} | " + " | ".join(cells) + f" | {tn} / {ts:+.1f} |")

# 3. 跨级别共享账户：原版开盘时间戳 vs 收盘时间戳
out.append("\n### 跨级别共享账户（4 波段对）· 原版（开盘时间戳排序）vs 修正（收盘时间戳）\n")
out.append("| 品种 | L0_X2 原版 Safe | L0_X2 修正 Safe | D3 原版 Safe | D3 修正 Safe | D3 原版 Single | D3 修正 Single | D3 maxUnprot 原/修 |")
out.append("|---|---|---|---|---|---|---|---|")
tot = defaultdict(lambda: [0, 0.0])
for sym in MAIN:
    u = R["unified"][sym]
    row = [sym]
    for stg, key in (("L0_Run43_X2Exit", "orig_open_ts_Safe"), ("L0_Run43_X2Exit", "close_ts_Safe"), (D3, "orig_open_ts_Safe"), (D3, "close_ts_Safe"), (D3, "orig_open_ts_Single"), (D3, "close_ts_Single")):
        m = u[stg][key]
        tot[(stg, key)][0] += m["n"]
        tot[(stg, key)][1] += m["sumR"]
        row.append(f"{m['n']} / {m['sumR']:+.1f}")
    row.append(f"{u[D3]['orig_open_ts_Safe']['max_unprotected_pos']} / {u[D3]['close_ts_Safe']['max_unprotected_pos']}")
    out.append("| " + " | ".join(row) + " |")
out.append("| **合计** | " + " | ".join(f"{v[0]} / {v[1]:+.1f}" for v in tot.values()) + " | |")

# 4. D3 探针：随机 / 反手 / 次根开盘 / 正确 tick
out.append("\n### D3 探针（全宇宙 14 品种合计，Safe_Pyramiding）\n")
out.append("| 周期对 | D3 原版 | 真反手 (flip) | 次根开盘入场 | 正确 tick | 随机200 p_avg<0.05 品种数 | D3 avgR − 随机中位 avgR（品种中位） | 止损中位 tick 数（品种中位） |")
out.append("|---|---|---|---|---|---|---|---|")
for pk in PAIRS:
    cols = {"base": [0, 0.0], "flip_safe": [0, 0.0], "next_open_safe": [0, 0.0], "true_tick_safe": [0, 0.0]}
    sig, have, edges, ticks = 0, 0, [], []
    for sym in MAIN:
        c = R["per_symbol_pair"][sym].get(pk, {})
        if D3 not in c:
            continue
        m = c[D3]["Safe_Pyramiding"]
        cols["base"][0] += m["n"]
        cols["base"][1] += m["sumR"]
        p = R["d3_probes"][sym][pk]
        for k in ("flip_safe", "next_open_safe", "true_tick_safe"):
            cols[k][0] += p[k]["n"]
            cols[k][1] += p[k]["sumR"]
        rnd = c[D3]["Random200"]
        if m["n"] >= 5:
            have += 1
            sig += rnd.get("pval_avgR", 1.0) < 0.05
            edges.append(m["avgR"] - rnd.get("p50_avgR", 0.0))
        if p["risk_ticks_median"] is not None:
            ticks.append(p["risk_ticks_median"])
    edges.sort()
    ticks.sort()
    med = edges[len(edges) // 2] if edges else 0.0
    tmed = ticks[len(ticks) // 2] if ticks else 0.0
    out.append(f"| {pk} | " + " | ".join(f"{v[0]} / {v[1]:+.1f}" for v in cols.values()) + f" | {sig}/{have} | {med:+.3f}R | {tmed:.0f} |")

# 5. D3 分支归因 + D1 增量的入场距离
tr = [t for t in R["d3_trades_safe"] if t["main"]]
out.append("\n### D3 分支归因（全宇宙 14 品种、6 周期对、Safe_Pyramiding 接受的单）\n")
out.append("| 分支 | 笔数 | sumR | avgR | PF_R | 多 sumR | 空 sumR |")
out.append("|---|---|---|---|---|---|---|")
by_b = defaultdict(list)
for t in tr:
    by_b[t["branch"]].append(t)
    if t["branch"] == "Min3_5MA":
        by_b["Min3_5MA · dist_m20 ≤ 1.2（事件研究 P2 没测到的部分）" if t["dist_m20"] <= 1.2 else "Min3_5MA · dist_m20 > 1.2（P2 测的部分）"].append(t)
for b, ts in by_b.items():
    rs = [t["ret_r"] for t in ts]
    lo = sum(t["ret_r"] for t in ts if t["side"] == 1)
    sh = sum(t["ret_r"] for t in ts if t["side"] == -1)
    out.append(f"| {b} | {len(rs)} | {sum(rs):+.1f} | {sum(rs) / len(rs):+.3f} | {pf(rs)} | {lo:+.1f} | {sh:+.1f} |")

out.append("\n#### 分支 × 周期对（笔数 / sumR）\n")
out.append("| 分支 | " + " | ".join(PAIRS) + " |")
out.append("|---|" + "---|" * len(PAIRS))
for b in ("L0_Base", "Min3_5MA", "M35_Unlock"):
    cells = []
    for pk in PAIRS:
        rs = [t["ret_r"] for t in tr if t["branch"] == b and t["pair"] == pk]
        cells.append(f"{len(rs)} / {sum(rs):+.1f}" if rs else "0")
    out.append(f"| {b} | " + " | ".join(cells) + " |")

# 6. 逐年
out.append("\n### D3 逐年（全宇宙 14 品种、6 周期对合计，Safe_Pyramiding）\n")
out.append("| 年 | 笔数 | sumR | avgR | 盈利周期对×品种格 |")
out.append("|---|---|---|---|---|")
by_y = defaultdict(list)
for t in tr:
    by_y[dt.datetime.fromtimestamp(t["entry_ts"], SH).year].append(t)
for y in sorted(by_y):
    ts = by_y[y]
    cells = defaultdict(float)
    for t in ts:
        cells[(t["symbol"], t["pair"])] += t["ret_r"]
    rs = [t["ret_r"] for t in ts]
    out.append(f"| {y} | {len(rs)} | {sum(rs):+.1f} | {sum(rs) / len(rs):+.3f} | {sum(v > 0 for v in cells.values())}/{len(cells)} |")

# 7. 同窗口（每个品种从它 10m 数据开始的那天起，6 个周期对一起比）
out.append("\n### 同窗口：只算每个品种 10m 数据起点之后的单（全宇宙 14 品种，D3，Safe_Pyramiding）\n")
out.append("| 周期对 | 笔数 | sumR | avgR |")
out.append("|---|---|---|---|")
start10 = {}
for sym in MAIN:
    span = R["data_span"][sym].get("120m->10m")
    if span:
        start10[sym] = int(dt.datetime.fromisoformat(span[0]).timestamp())
for pk in PAIRS:
    rs = [t["ret_r"] for t in tr if t["pair"] == pk and t["symbol"] in start10 and t["entry_ts"] >= start10[t["symbol"]]]
    out.append(f"| {pk} | {len(rs)} | {sum(rs):+.1f} | {(sum(rs) / len(rs)) if rs else 0:+.3f} |")

(HERE / "tables.md").write_text("\n".join(out) + "\n", encoding="utf-8")
print("\n".join(out))
