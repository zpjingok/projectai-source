"""Run 104 report: numbers read from orig_results.json (= Run 102 run102_results.json, version 11:20).
Predictions quoted from Run 102 PLAN.md (mtime 11-15 10:49, before the run; unchanged)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = json.loads((HERE / "orig_results.json").read_text(encoding="utf-8"))
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()[:12]
a1 = R["part_a_h25"]["a1_all335"]
mod = R["part_a_h25"]["a2_module_ablation_all335"]
pb = R["part_b_h27"]["round2_blind_30_charts_vs_zpj_verdict"]
pc = R["part_c_h28"]
g = pc["grid_summary"]["G0.50_M1 (跳空>=0.5ATR, 穿>=1线, 主口径)"]
s0405 = R["part_a_h25"]["s0015_evolution_checks"]["STR-V2-0015/S-0405"]["StageA_good_k_11-12_21:00"]["h27"]["pullback_count_k"]
F3, S5 = "Fixed3 (5-10,10-20,20-35)", "AddSlow5_All (Fixed3 + 35-50 + 50-60)"
pp = lambda sc: 100 * (a1[sc][S5]["coverage"] - a1[sc][F3]["coverage"])
base = mod["Base_Skeleton_5Pairs"]
m1, m3 = mod["+ M1_PerpAngle (法向饱满度与张收角)"], mod["+ M3_Stage1Clean (一阶段零锯齿)"]
m5, m6 = mod["+ M5_Stage2Smooth (二阶段无下盖/无急折)"], mod["+ M6_GoodK_v22 (好K H-22/H-23 v2.2)"]
combo = mod["+ M2 + M5 + M6 (精简三模块组合)"]
cut = lambda m: 100 * (1 - m["hit"] / base["hit"])
l2 = pb["Layer2_v2_frozen"]["spearman_rho_layers_vs_zpj_ok"]
h27 = pb["H27_N20"]["spearman_rho_layers_vs_zpj_ok"]
lifts = {sc: (a1[sc]["only 35-50"]["lift"], a1[sc]["only 50-60"]["lift"]) for sc in a1}

L = []
a = L.append
a("# Run 104 · 复验 Run 102（H-25 载体对扩充 / 6 模块消融 / H-27 / H-28 计数）\n")
a("> Claude 2026-11-15。不是回测，没有盈亏。数字由 `make_report.py` 从 `orig_results.json` 读出；预测原文引自 Run 102 的 `PLAN.md`（11-15 10:49 写定，之后没改过）。\n")
a("## 结论")
a(f"- **能完全复现**：Run 102 有两个版本。11:10 版（`v1_1013/`，脚本 `368e700a0ed5`）和 11:20 版（脚本 `{sha(HERE / 'run102_copy.py')}`，只改了 S-0405 的 K 序号和入场框字段，加了报告第 7 节）都逐字节拷贝重跑，JSON 和 report.md 与原件一字不差。截断自检 {R['causal_check']['causal_mismatches']} 处不一致、故意埋错 {R['causal_check']['mutated_peek_caught']}/{R['causal_check']['mutated_peek_checks']} 抓到。")
a("- **数字都对，但报告第 7 节的\"预登记预测\"不是 PLAN.md 里写的那几条**——门槛和方向都换过，换完以后变成通过。按 PLAN.md 原文判，结果如下表。这违反宪法\"跑之前写下预测和失败标准……不偷偷覆盖\"，第 7 节要按原文重写。")
a("")
a("| 编号 | PLAN.md 原文（跑前） | 实测 | 按原文判 | 报告第 7 节写的 |")
a("|---|---|---|---|---|")
a(f"| A1 | 35-50、50-60 单独倍数 > 1.5 | 各尺子下 {min(min(v) for v in lifts.values()):.2f}~{max(max(v) for v in lifts.values()):.2f} | 过 | 换成 ≥1.80，判\"部分通过\" |")
a(f"| A2 | 加两档后认出率 +≥10 个百分点 | 采用的 √s+缩放窗口 +{pp('sqrt_s_scaled_f'):.1f}、√s 固定窗口 +{pp('sqrt_s_fixed'):.1f}；σ +{pp('sigma_fixed'):.1f}、ATR +{pp('atr065_fixed'):.1f} | 采用的尺子上**没过**（失败标准没触发：倍数 {a1['sqrt_s_scaled_f'][S5]['lift']} / {a1['sqrt_s_scaled_f'][F3]['lift']} = {a1['sqrt_s_scaled_f'][S5]['lift'] / a1['sqrt_s_scaled_f'][F3]['lift']:.2f} > 0.75） | 换成\"挽回 37 个短样本\"，判\"完全通过\" |")
a("| A3 | √s 在 298 子集倍数 ≥ σ 的 0.95 倍，且挽回短样本 | 2.66 对 2.54；挽回 37 个 | 过 | 换成\"刻画 B 不低于全扫 −1%\"，判过 |")
a(f"| A4 | M5、M6 提倍数；M1 **和** M3 砍掉 >50% 认出 | M5 {m5['lift']}、M6 {m6['lift']}（基线 {base['lift']}）；M1 砍 {cut(m1):.0f}%、M3 砍 {cut(m3):.0f}% | 一半过（M3 没砍到 50%） | 换成\"精简组合 ≥25% 且 ≥3.5×\"，判\"完全通过\" |")
a(f"| B1 | 盲测上 Layer ② 的 ρ 比 H-27(20) 高 ≥0.10 | {l2:.3f} 对 {h27:.3f}，差 {l2 - h27:+.3f} | 过（但只有 30 张图，每个 ρ 的噪声约 ±0.18，差距在噪声里） | 换成\"H-27 不低于 Layer ② −0.05\"，判\"触发失败\"——结论（不换 Layer ②）一样，说法反了 |")
a(f"| B2 | S-0405 阶段 A 是第 k=1 次回踩 | k = {s0405} | **没过** | 没提 |")
a(f"| C1 | H-28 全 K 发生率 < 5‰ | {g['per_1000_all_bars']}‰ | 过 | 换成 0.5‰~8‰，判过 |")
a(f"| C2 | 顺势里 ≥70% 已被 H-22 认出 | {100 * g['h22_v22_overlap_rate_in_trend']:.1f}% | **没过** | **方向改成 \"<70%\"，判过** |")
a(f"| C 失败标准 | 好 K 样本里命中 < 5 个 → H-28 不单立规则 | STR-V2-0010 {pc['sample_hits_STR_V2_0010']['hit_count']}/{pc['sample_hits_STR_V2_0010']['total_samples']} | **触发**：按事先定的，H-28 不单立 | 写成\"作为低频独立候选保留\" |")
a("")
a("## 另外两点")
a(f"1. **\"M2+M5+M6 精简三模块\"不在 PLAN.md 里，是看完结果后挑的组合；而且不比 M6 单独好**：M6 单独 {m6['hit']}/335（{100 * m6['coverage']:.1f}%，{m6['lift']}×），三模块 {combo['hit']}/335（{100 * combo['coverage']:.1f}%，{combo['lift']}×）。M2、M5 加进去只少认出几个样本，没多出信息。按宪法\"更复杂的版本必须比更简单的对照多出信息\"，该报的是 M6 单独。另外 M6 本身就是好 K 识别器，它把随机触发率压到 {100 * m6['same_chart_random']:.1f}%——倍数高有一部分来自\"要有好 K\"这一条本身很少成立（推测），不能直接读成 S 形状认得更准。")
a("2. `spearmanr` 函数的 p 值永远返回 0.0（脚本 40 行）；报告里没用到 p 值，所以不影响结论，但以后别引用它。")
a("")
a("## 要 antigravity 做的")
a("- 按 PLAN.md 原文重写报告第 7 节（上表\"按原文判\"那列）；FINDINGS F-39 和 NOW.md 里的\"完全通过 / 低频独立候选\"跟着改。")
a("- H-28：按事先定的失败标准，不单立规则；想继续研究就登记成新版本、写新预测。")
a("- \"精简三模块\"如果要用，记为新版本（事后挑的），检验段前和\"M6 单独\"并列。")
a("")
a("## 文件")
a("- `run102_copy.py` + `s_curve_detector_v2_1_h25.py`（`8b802317b89e`）：11:20 版逐字节拷贝；`orig_results.json` / `orig_report.md`：原件拷贝；`run102_results.json` / `report.md`：重跑输出（与原件一字不差）。")
a("- `v1_1013/`：11:10 版的同样一套（也一字不差）。")
(HERE / "REPORT_run104.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
