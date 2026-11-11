#!/usr/bin/env python3
"""从本文件夹 JSON 生成 report.md（复验 Run 66 最终组合检验）。"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
C = json.loads((HERE / "compare_rerun.json").read_text(encoding="utf-8"))
O = json.loads((HERE / "run66_results_original.json").read_text(encoding="utf-8"))
P = json.loads((HERE / "probe_combo_results.json").read_text(encoding="utf-8"))
Q = json.loads((HERE / "probe_ch3_causal_results.json").read_text(encoding="utf-8"))
E = O["six_group_evaluations"]
PE = P["paired_exit_change"]

L = []
w = L.append
w("# Run 67 · 复验 Run 66（antigravity 最终组合检验：Run 48 + P-G120 + P-H05 × X-0 / X-CH3 / X-M20 × 不封顶 / 封顶 7 笔）")
w("")
w("> 复验对象：`../2026-11-10_66_最终组合检验_三策略分仓配三离场及7笔总风险封顶_antigravity/`（`run66_copy.py` 逐字节拷贝，sha256 前 12 位 `4d248efb5ec8`）。数据截点 2026-11-10 15:00，core_v1.0.0。")
w("> 数字由 `make_report.py` 从本文件夹 JSON 生成。")
w("")
w("## 结论")
w("")
w(f"- **能复现**：原样重跑，{C['leaves_original']:,} 个数值里 {C['n_diff']} 个不同，全在 120m→10m 那一格随机对照（Run 63 指出的跨进程不可复现，还没修），R 合计 0 差。")
w("- **独立重算一致**：Claude 不用 Run 66 的离场和组合代码（离场用 Run 61 自己照方案写的 `my_exit`，120m 齿轮用 Run 57 的拷贝）。不封顶的结果一笔不差；封顶 7 笔差几笔，是同一时刻多个信号的先后顺序定得不同（见\"要更正\"第 2 条）：")
w("")
w("| 组 | Run 66：笔数 / 净 R / 已平仓回撤 | Claude：笔数 / 净 R / 已平仓回撤 |")
w("|---|---|---|")
for ex, gu, gc in (("X-0", "G1_X0_Uncapped", "G2_X0_Cap7"), ("X-CH3", "G3_XCH3_Uncapped", "G4_XCH3_Cap7"), ("X-M20", "G5_XM20_Uncapped", "G6_XM20_Cap7")):
    for g, k in ((gu, "regated_uncapped"), (gc, "regated_cap7")):
        a, b = E[g], P[ex][k]
        w(f"| {g} | {a['n']:,} / {a['net2t_sum_r']:+.2f} / {a['closed_dd_r']} | {b['n']:,} / {b['net2t']:+.2f} / {b['closed_dd']} |")
w("")
c = Q["all"]
w(f"- **没发现偷看**：X-CH3 用本根 K 的 ATR（含本根收盘）定新止损、又允许同一根 K 里按新止损离场。Claude 改成严格因果版（收盘后才定新止损、下一根才生效）重算：5153 笔里只有 {c['n_changed']} 笔变了，合计反而 {c['ch3c_minus_ch3'][0]:+.2f}R。所以 X-CH3 的好处不是偷看来的。")
w("")
w("## Run 66 没报的关键一格：换离场要和\"同样封顶的 X-0\"比")
w("")
w("Run 66 表里的 \"ΔNet2t vs R48 (z)\" 是拿组合和\"现役单独\"比，这混了两件事（加策略 + 换离场）。按宪法\"一次只改一个变量\"，换离场要单独看：")
w("")
w("**① 逐笔配对**（同一批入场，只换离场，簇 = 品种 × 周）：")
w("")
w("| 策略 | 笔数 | X-CH3 比 X-0 多 | z | X-M20 比 X-0 多 | z |")
w("|---|---:|---:|---:|---:|---:|")
for s, lab in (("R48", "现役 Run 48"), ("G120", "P-G120"), ("H05", "P-H05"), ("all3", "三个合计")):
    a, b = PE["X-CH3"][s], PE["X-M20"][s]
    w(f"| {lab} | {a['n']:,} | {a['delta']:+.1f} | {a['z']} | {b['delta']:+.1f} | {b['z']} |")
w("")
w("**② 组合层，封顶 7 笔**（Run 66 自己的数字；新离场对比同样封顶的 X-0，即 G4 / G6 对 G2）：")
w("")
g2 = E["G2_X0_Cap7"]
w("| 组 | 净 R | 比 G2 多 | 盯市回撤 | 同等盯市回撤下净 R | 已平仓回撤 | 同等已平仓回撤下净 R | 三个未见品种 | P1 / P2 / P3 比 G2 多 |")
w("|---|---:|---:|---:|---:|---:|---:|---:|---|")
for g in ("G2_X0_Cap7", "G4_XCH3_Cap7", "G6_XM20_Cap7"):
    v = E[g]
    dp = " / ".join(f"{v['by_period'][p]['sum_r'] - g2['by_period'][p]['sum_r']:+.0f}" for p in ("P1", "P2", "P3"))
    w(f"| {g} | {v['net2t_sum_r']:+.1f} | {v['net2t_sum_r'] - g2['net2t_sum_r']:+.1f} | {v['mtm_dd_r']} | {v['mtm_equal_dd_net2t_r']:+.1f} | {v['closed_dd_r']} | {v['closed_equal_dd_net2t_r']:+.1f} | {v['unseen_sums']['global_unseen3']:+.1f} | {dp} |")
w("")
yrs = sorted(g2["by_year"])
w("- G4 比 G2 逐年多出：" + "，".join(f"{y} {E['G4_XCH3_Cap7']['by_year'][y] - g2['by_year'][y]:+.0f}" for y in yrs) + "。")
w("- G6 比 G2 逐年多出：" + "，".join(f"{y} {E['G6_XM20_Cap7']['by_year'][y] - g2['by_year'][y]:+.0f}" for y in yrs) + "。")
w(f"- Claude 独立算的组合层差（按 品种 × 周 簇）：封顶 7 笔时 X-CH3 比 X-0 {PE['X-CH3']['portfolio_regated_cap7_vs_X0']['delta']:+.1f}R（z {PE['X-CH3']['portfolio_regated_cap7_vs_X0']['z']}），X-M20 {PE['X-M20']['portfolio_regated_cap7_vs_X0']['delta']:+.1f}R（z {PE['X-M20']['portfolio_regated_cap7_vs_X0']['z']}）。")
w("")
w("**判读**：")
w("- **X-CH3 过关**：现役和 P-G120 逐笔配对都 z ≥ 3；封顶 7 笔的组合层比同样封顶的 X-0 多赚、z 2.7，同等回撤下也多赚（两种回撤口径都是），三段时期、六个年份都变好，三个没参与设计的品种合计也多赚（+263 对 +185）。P-H05 只有 199 笔，z 1.6，方向一致。")
w("- **X-M20 在组合里不过**：封顶 7 笔时比 X-0 只多一点（z 0.4），同等回撤下反而更差；不封顶时多出来的收益主要靠更多同时未保本的仓位（峰值 23 笔）。原因：X-M20 一直不移止损，一笔单占着\"未保本\"名额的时间很长，封顶后挤掉很多单。")
w("")
w("## 要更正 / 注意的地方（不影响结论）")
w("")
w("1. 主表 \"ΔNet2t vs R48 (z)\" 不能当换离场的证据（见上）；以后换离场一律对比同样封顶的 X-0。")
w("2. **封顶对\"同一时刻谁先\"敏感**：同一根 K 收盘出现多个信号时，Run 66 按 策略顺序 → 品种 → 周期对 排，Claude 按 策略顺序 → 原列表顺序 排，封顶 7 笔的结果因此差 1~4 笔、最多约 30R（X-M20）。影子账本里要把这条顺序写死（建议：现役 → P-G120 → P-H05，同策略内按品种代码字母序），以后不调。")
w("3. Run 66 的故意放错检验只抓到 13/48，力度弱（只把 ATR / 大周期错位一根）；锚定截断只查了 P-G120。本轮的因果版重算补上了这一块。")
w("4. 120m→10m 随机对照的跨进程不可复现（Run 63 第 3 条）还在，代码没改。")
w("5. \"没参与设计的品种\"：P-G120 和 X-CH3 没有自己的设计样本清单，组合层只有\"三个从未用过的品种\"（lh / ao / br）是干净的。")
w("6. X-M20 用在 P-G120（单图 120m）上时\"大周期\"定义是 120m 自己；Run 66 另报了 240m 版本做诊断。那是事后多看的一格，不能拿来挑。")
w("")
w("## Claude 的决定（ZPJ 交给 Claude 定，D-56）")
w("")
w("1. **最终组合 = 现役 Run 48 + P-G120 + P-H05，各自分仓，全账户同时未保本 ≤ 7 笔。** 离场候选 = X-CH3（主），X-0 作对照；**X-M20 不进组合**（Run 48 单独的 X-M20 影子离场账本照旧）。")
w("2. **影子账本**：主账本 = 三策略 × X-CH3 × 封顶 7（X-CH3 用严格因果版：收盘后定新止损、下一根生效），对照 = 三策略 × X-0 × 封顶 7。NOW.md 说已建 `PORT_Core3_XCH3_Cap7`，但磁盘上的 `shadow_strategy_ledger.py` 和 JSON 里只有 X-0 组合，要 antigravity 核对。两本并排跑，都不进实盘、不动 `live_monitor/config.json`。")
w("3. **封顶的先后顺序写死**（见第 2 条）。")
w("4. **什么时候换实盘**：两本组合影子账本各攒满 100 笔已平仓单后再比；在那之前实盘照旧只跑 Run 48 + X-0。")
w("")
w("## 文件")
w("")
w("- `run66_copy.py` / `run66_results_original.json`：逐字节拷贝；`rerun_*`：原样重跑输出；`compare_rerun.json`：逐值比较（`compare_json.py`）。")
w("- `probe_combo.py` → `probe_combo_results.json`：独立重算 6 组和逐笔配对。`debug_regate.py`：排查过程中发现的 Claude 自己探针的错（core 的 K=1 过滤在新保本时刻为空时会回退读旧的 `breakeven_ts`，已在探针里清掉）。")
w("- `probe_ch3_causal.py` → `probe_ch3_causal_results.json`：X-CH3 严格因果版。")
w("")
(HERE / "report.md").write_text("\n".join(L), encoding="utf-8")
print("ok")
