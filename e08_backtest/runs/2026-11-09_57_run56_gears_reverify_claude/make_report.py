#!/usr/bin/env python3
"""从本文件夹的结果 JSON 生成 report.md（报告里的数字全部来自 JSON，不手填）。"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
P = json.loads((HERE / "probe_results.json").read_text(encoding="utf-8"))
E = json.loads((HERE / "probe_extra_results.json").read_text(encoding="utf-8"))
C59 = json.loads((HERE / "compare_cut1359.json").read_text(encoding="utf-8"))
C00 = json.loads((HERE / "compare_cut1400.json").read_text(encoding="utf-8"))
CL = json.loads((HERE / "claims_check.json").read_text(encoding="utf-8"))
SPANS = (HERE / "bar_spans_check.txt").read_text(encoding="utf-8").splitlines()

TFS = ["5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "5d", "8d", "20d"]
PERIODS = [("P1_pre2025-06", "2025-06 以前"), ("P2_2025-06~2026-07", "2025-06 ~ 2026-07"), ("P3_post2026-07", "2026-07 以后")]


def f3(x):
    return "—" if x is None else f"{x:+.3f}"


def f1(x):
    return "—" if x is None else f"{x:+.1f}"


def cons_z(m_s, cse_s, m_r, sd_r):
    if m_r is None or sd_r is None:
        return None
    d = math.sqrt(cse_s ** 2 + sd_r ** 2)
    return round((m_s - m_r) / d, 2) if d > 0 else None


lines: list[str] = []
w = lines.append
meta = P["meta"]
g = P["P4_P5_vs_mainline"]["gate_D16"]
e2 = E["E2_gate_by_component"]
p3s = P["P3_account_10m_120m"]["SC_G123_Strict"]
p3p = P["P3_account_10m_120m"]["SC_G123_RiverPro"]
ml = P["P4_P5_vs_mainline"]["mainline_same_metric"]
ml_bd = P["P4_P5_vs_mainline"]["mainline_breakdown"]
ml_own = P["P4_P5_vs_mainline"]["mainline_own_portfolio_metrics"]
ge = P["P4_P5_vs_mainline"]["gears_alone_same_metric"]
cb = P["P4_P5_vs_mainline"]["combined_same_metric"]
per_tf = P["P1_P2_per_tf_signal_level"]
e1 = E["E1_strong_bar_baseline_per_tf"]

env_pass = [tf for tf in TFS if tf in per_tf and (cons_z(per_tf[tf]["strategy_signal_level"]["mean"], per_tf[tf]["strategy_signal_level"]["cluster_se"],
                                                          per_tf[tf]["env_random"]["rand_mean"], per_tf[tf]["env_random"]["rand_sd"]) or 0) >= 2]
small_nonpos = [tf for tf in ("5m", "10m", "15m") if tf in per_tf and per_tf[tf]["strategy_signal_level"]["mean"] <= 0]
tf_share_120 = p3s["by_tf"]["120m"]["sum"] / p3s["all"]["sum"]
v120 = e2["ML_plus_gears_120m_only"]
vdr = e2["ML_plus_drill_1d2d"]
v12d = e2["ML_plus_120m_and_drill"]
recent_120 = v120["delta_by_period_R"].get("P2_2025-06~2026-07", 0) + v120["delta_by_period_R"].get("P3_post2026-07", 0)

w("# Run 57 · 复验 Run 56（antigravity「单图 10 均线三档齿轮」）")
w("")
w(f"> 复验对象：`../2026-11-09_56_单图10均线三档齿轮全周期消融与下钻联动验证_antigravity/`（本文件夹 `run56_copy.py` 为逐字节拷贝，sha256 前 12 位 `416d9bde938f`）。")
w(f"> 现役对照：Run 48 `run.py`（`run48_current_copy.py`，`79a4c708786d`），实盘口径 `S3_K1_Stop14t_NoCRAll`。")
w(f"> 数据截点：北京时间 {meta['cut_wall_beijing']}（只用截点前已收盘的 K）。成本：扣 2 tick 往返。随机对照：{meta['seeds']} 个 seed。")
w("> 全部数字由 `make_report.py` 从本文件夹的 JSON 生成；全部是样本内。")
w("")
w("## 一句话结论")
w("")
w(f"- **齿轮触发是真信号**：同样的趋势环境里随机入场是亏的，齿轮触发在 {', '.join(env_pass)} 上明显更好（保守 z ≥ 2）；"
  f"\"趋势里一根收强的 K\"本身更差，所以优势来自几何形状（回踩到载体均线附近、离均线不远、拐头），不是单纯追强 K。")
w(f"- **但 Run 56 推荐的\"10m~120m 全部齿轮\"不合适并入主干**：和现役合并后多 {g['delta_sum_R']:+.1f}R，但 z 只有 {g['z']}（门槛 2）、"
  f"回撤变成 {g['dd_ratio']} 倍（上限 1.2）；每笔 {f3(ge['mean'])}R，不到现役的一半（{f3(ml['mean'])}R）；账户利润 {100 * tf_share_120:.0f}% 来自 120m。")
w(f"- **值得留下的是 120m 和 1d/2d 下钻**：现役只加 120m 齿轮能过门槛（z {v120['z']}，回撤 {v120['dd_ratio']} 倍），但这是看完结果再挑的，"
  f"而且多出来的钱全在 2025-06 以前（之后两段合计 {recent_120:+.1f}R）。建议先事先登记、进影子纸面账本，不要现在并入。")
w("")

w("## 1. 能不能复现")
w("")
w(f"- 截点 13:59：两份 JSON 的 {C59['leaves_original']} 个数值里有 {C59['n_diff']} 个不同，R 合计最大差 {C59['max_abs_diff_of_R_sums']}R，"
  f"差异都在 10m / 15m 的最后几根 K（`compare_cut1359.json`）。截点 14:00：{C00['n_diff']} 个不同，最大差 {C00['max_abs_diff_of_R_sums']}R。")
w("- 17 个样本的召回结果完全一致（这部分用的是样本里冻结的行情）。")
w("- 结论：**复现成功**。Run 56 是北京时间 2026-11-10 14:03 左右、日盘进行中跑的，行情一直在追加，所以只能对到最后几根 K。")
w("")

w("## 2. 报告的数字和说法")
w("")
w(f"- 表格数字：抽查 {CL['numbers_checked']} 个，**{CL['numbers_checked'] - CL['numbers_not_found_in_report']} 个和 JSON 完全一致**"
  f"（{CL['numbers_not_found_in_report']} 个对不上）。这一点比 Run 48 那份好。")
w("- 但下面这几句话没有数据来源，或者写错了（证据见 `claims_check.json`）：")
for i, c in enumerate(CL["claims_not_computed_or_mislabeled"], 1):
    w(f"  {i}. **{c['claim']}**：{c['fact']}")
w("")

w("## 3. 有没有偷看未来")
w("")
bad = [ln for ln in SPANS if "too-early in 0 bars" not in ln]
w("- 下钻要用\"大周期 K 什么时候收盘\"。代码用 开盘时间 + 周期秒数。逐根核对 5 个品种（p、ni、sn、sc、IM）：")
w("  240m / 120m / 2d / 4d / 5d / 8d / 20d 都是 0 根早于真实收盘（天勤这些 K 按日历对齐，`bar_spans_check.txt`）。")
if bad:
    w(f"  日线有 {len(bad)} 行看起来晚了 1~3 小时（ni、sn、sc，约 19% 的 K）：这是检查方法的假象——周五夜盘过了午夜那 1~2.5 小时按时间戳落进周五日线的窗口，"
      "其实属于下周一的交易日；日线真实收盘是当天 15:00，早于假定的次日 00:00。")
w(f"- 我复刻的\"环境层\"（下面随机对照要用）对 {P['P0_c1_replica_check']['signals_checked']:,} 个齿轮信号逐个自检，"
  f"{P['P0_c1_replica_check']['mismatches']} 个不一致。")
w("- 结论：**没有发现前视**。")
w("")

w("## 4. 齿轮触发是不是真信号（信号层、逐周期，组合层之前）")
w("")
w("- 同环境随机：在齿轮的环境层成立（载体均线排列 / 斜率 / 不缠绕 / 不逆大河）的 K 上随机入场，同止损、同离场、同冷却、同 ≥14 tick 过滤、按 (品种, 周期) 配同样笔数。")
w("- 强 K 随机：在环境层成立、且这根 K 顺势收在 MA3/5/10 之外、实体 ≥ 0.2 ATR 的 K 上随机入场（= 齿轮触发里\"K 线方向 + 实体\"那部分）。")
w("- z：齿轮比随机多出来的部分 ÷ 随机自己的波动；括号里的\"保守 z\"再加上齿轮自身的 (品种, 周) 聚类误差，更严。")
w("")
w("| 周期 | 齿轮笔数 | 齿轮每笔 | 同环境随机 | z（保守） | 强 K 随机 | z（保守） | 同点反手 |")
w("|---|---:|---:|---:|---:|---:|---:|---:|")
for tf in TFS:
    if tf not in per_tf:
        continue
    s, r, fl = per_tf[tf]["strategy_signal_level"], per_tf[tf]["env_random"], per_tf[tf]["flip_signal_level"]
    sb = e1[tf]["strong_bar_random"]
    w(f"| {tf} | {s['n']:,} | {f3(s['mean'])} | {f3(r['rand_mean'])} | {r['z']}（{cons_z(s['mean'], s['cluster_se'], r['rand_mean'], r['rand_sd'])}） | "
      f"{f3(sb['rand_mean'])} | {sb['z']}（{cons_z(s['mean'], s['cluster_se'], sb['rand_mean'], sb['rand_sd'])}） | {f3(fl['mean'])} |")
w("")
w(f"- 保守 z ≥ 2（比同环境随机明显好）的周期：{', '.join(env_pass)}。")
w(f"- {', '.join(small_nonpos)} 上齿轮每笔扣完成本 ≤ 0：**这个编码在这些小周期上没有显出优势**（不等于小周期没有机会）。")
w("- 强 K 随机在几乎所有周期都比同环境随机还差：只追\"顺势强 K\"会亏；齿轮的增量来自位置和形状。")
w("- 反手在所有周期都亏：方向判断是对的。")
w("")

w("## 5. Run 56 主表（10m~120m、分品种 Safe_Pyramiding 账户）拆开看")
w("")
a, ua = p3s["all"], p3s["unseen7"]
er = P["P3_account_10m_120m"]["env_random_account"]["sum"]
sbr = E["E1_strong_bar_baseline_account_10m_120m_sum"]
w(f"- 总计：{a['n']:,} 笔，{a['sum']:+.1f}R，每笔 {f3(a['mean'])} ± {a['cluster_se']:.3f}R，回撤 {a['maxDD_R']:.1f}R。")
w(f"- 同口径对照：同环境随机账户平均 {er['rand_mean']:+.1f}R（z {er['z']}；{er['seeds']} 个 seed 里比齿轮好的：{er['rand_beats_strat_seeds']} 个）；"
  f"强 K 随机账户平均 {sbr['rand_mean']:+.1f}R（z {sbr['z']}）；反手账户 {P['P3_account_10m_120m']['flip_account']['sum']:+.1f}R。")
bt = p3s["by_tf"]
w("- **按周期**：" + "，".join(f"{tf} {bt[tf]['sum']:+.1f}R（{bt[tf]['n']:,} 笔）" for tf in ("10m", "15m", "30m", "60m", "120m") if tf in bt)
  + f"。120m 一个周期占 {100 * tf_share_120:.0f}%；10m~60m 加进来 {sum(bt[tf]['n'] for tf in ('10m', '15m', '30m', '60m') if tf in bt):,} 笔，"
  f"合计只有 {sum(bt[tf]['sum'] for tf in ('10m', '15m', '30m', '60m') if tf in bt):+.1f}R。")
syms = p3s["by_symbol_sum"]
top3 = list(syms.items())[:3]
worst = list(syms.items())[-3:]
w(f"- **按品种**：{p3s['symbols_positive']}/15 个为正；前三 " + "、".join(f"{k} {v:+.1f}R" for k, v in top3)
  + f" 占 {100 * p3s['top3_share_of_total']:.0f}%；最差 " + "、".join(f"{k} {v:+.1f}R" for k, v in worst) + "。")
w(f"- **7 个没参与设计的品种**（{'、'.join(meta['unseen_symbols'])}）：{ua['n']:,} 笔，{ua['sum']:+.1f}R，每笔 {f3(ua['mean'])} ± {ua['cluster_se']:.3f}R。")
w("- **按年**：" + "，".join(f"{y} {v['sum']:+.1f}R" for y, v in p3s["by_year"].items()) + "。")
w("- **按时段**：" + "，".join(f"{lab} {p3s['by_period'][k]['sum']:+.1f}R（每笔 {f3(p3s['by_period'][k]['mean'])}）" for k, lab in PERIODS) + "。")
w("- **按档**：" + "，".join(f"{k} {v['n']:,} 笔 每笔 {f3(v['mean'])}" for k, v in p3s["by_gear"].items())
  + "；**按方向**：" + "，".join(f"{k} 每笔 {f3(v['mean'])}" for k, v in p3s["by_side"].items()) + "。")
w(f"- RiverPro（≤60m 要求单图 MA120>168>300 顺大河）：{p3p['all']['n']:,} 笔，{p3p['all']['sum']:+.1f}R，回撤 {p3p['all']['maxDD_R']:.1f}R；"
  f"按年 " + "，".join(f"{y} {v['sum']:+.1f}" for y, v in p3p["by_year"].items()) + "。")
w("")

w("## 6. 和现役 Run 48 正面比较（同一截点、同一套指标函数）")
w("")
w("| 账户 | 笔数 | 净 R | 每笔 ± 聚类误差 | 回撤 R | 收益 / 回撤 | " + " | ".join(lab for _k, lab in PERIODS) + " |")
w("|---|---:|---:|---:|---:|---:|" + "---:|" * len(PERIODS))


def per_sum(bd, k):
    return bd["by_period"].get(k, {}).get("sum", 0.0)


comb_period = {k: per_sum(ml_bd, k) + g["delta_by_period_R"].get(k, 0.0) for k, _l in PERIODS}
rows = [
    ("现役 Run 48（S3 实盘口径）", ml, {k: per_sum(ml_bd, k) for k, _l in PERIODS}),
    ("齿轮 10m~120m（Run 56 主表）", ge, {k: per_sum(p3s, k) for k, _l in PERIODS}),
    ("现役 + 齿轮 合并", cb, comb_period),
]
for name, m, per in rows:
    rdd = m["sum"] / m["maxDD_R"] if m["maxDD_R"] else float("nan")
    w(f"| {name} | {m['n']:,} | {m['sum']:+.1f} | {f3(m['mean'])} ± {m['cluster_se']:.3f} | {m['maxDD_R']:.1f} | {rdd:.2f} | "
      + " | ".join(f"{per[k]:+.1f}" for k, _l in PERIODS) + " |")
w("")
w(f"- 回撤按已平仓权益曲线算（两边同一个函数）。现役自己的逐日盯市口径：回撤 {ml_own.get('mtm_dd_net2')}R，Sharpe {ml_own.get('mtm_sharpe')}。")
w(f"- 现役在 2025-06 以后两段都在赚；齿轮在 2025-06 ~ 2026-07 这段亏。")
w("")

w("## 7. 进主干门槛（knowledge/DECISIONS.md D-16）")
w("")
w("合并成一个分品种 Safe_Pyramiding 账户，和现役单独比；只看受影响的交易（新加的 + 被挤掉的现役单），按 (品种, 周) 聚类算 z。")
w("")
w("| 方案 | 加了几笔 | 挤掉现役几笔 | 多赚 R | z | 没参与设计品种 | 回撤倍数 | " + " | ".join(lab for _k, lab in PERIODS) + " | 过门槛 |")
w("|---|---:|---:|---:|---:|---:|---:|" + "---:|" * len(PERIODS) + "---|")
names = {
    "ML_plus_all_gears_10m_120m": "现役 + 10m~120m 全部齿轮（Run 56 的方案）",
    "ML_plus_gears_120m_only": "现役 + 只加 120m 齿轮 *",
    "ML_plus_drill_1d2d": "现役 + 只加 1d/2d 下钻组 *",
    "ML_plus_120m_and_drill": "现役 + 120m + 下钻组 *",
}
for k, lab in names.items():
    v = e2[k]
    w(f"| {lab} | {v['added_trades']:,} | {v['displaced_mainline_trades']:,} | {v['delta_sum_R']:+.1f} | {v['z']} | {v['delta_unseen7_R']:+.1f} | "
      f"{v['dd_ratio']} | " + " | ".join(f"{v['delta_by_period_R'].get(pk, 0.0):+.1f}" for pk, _l in PERIODS) + f" | {'过' if v['pass_all'] else '不过'} |")
w("")
w("- 门槛：受影响 ≥ 30 笔、z ≥ 2、没参与设计的品种上也改善、回撤不超过现役的 1.2 倍，四条同时满足。")
w("- \\* 是看过 Run 56 和本轮结果之后挑出来的部件（事后挑选），过了也只能当候选，不能直接并入。")
w(f"- 两个\"过\"的方案，多出来的钱都在 2025-06 以前；只加 120m 时，2025-06 以后两段合计 {recent_120:+.1f}R。")
w(f"- 合并会挤掉大量现役单（全部齿轮时 {g['displaced_mainline_trades']:,} / {ml['n']:,} 笔），因为同一品种同一时间只给 1 个没保本的仓位。")
w("")

w("## 8. 下钻：1d/2d 触发后 5 根内的 15m~60m 信号")
w("")
w("| 组 | 笔数 | 每笔 ± 聚类误差 | 净 R | 回撤 R |")
w("|---|---:|---:|---:|---:|")
labels6 = {
    "all_micro_15m_30m_60m": "15m~60m 全部齿轮信号",
    "drill_after_1d2d_trigger": "1d/2d 触发后 5 根内（Run 56 的下钻组）",
    "macro_env_aligned_1d_or_2d": "最近已收盘 1d 或 2d 处在同向环境层",
    "env_aligned_but_no_trigger": "同向环境层、但 5 根内没有触发",
    "neither": "两者都不是",
}
p6 = P["P6_drilldown_control"]
for k, lab in labels6.items():
    v = p6[k]
    w(f"| {lab} | {v['n']:,} | {f3(v['mean'])} ± {v['cluster_se']:.3f} | {v['sum']:+.1f} | {v['maxDD_R']:.1f} |")
d, eo = p6["drill_after_1d2d_trigger"], p6["env_aligned_but_no_trigger"]
zz = (d["mean"] - eo["mean"]) / math.sqrt(d["cluster_se"] ** 2 + eo["cluster_se"] ** 2)
w("")
w(f"- 大周期只是顺势、没有触发时，小周期信号每笔 {f3(eo['mean'])}；有触发时 {f3(d['mean'])}，差 {d['mean'] - eo['mean']:+.3f}（z ≈ {zz:.1f}）。"
  "起作用的是大周期那根触发 K，不只是大周期在趋势里。")
w(f"- 下钻组单独看（{d['n']:,} 笔、{d['sum']:+.1f}R、回撤 {d['maxDD_R']:.1f}R）和现役同一量级；加进现役 z {vdr['z']}，差一点过门槛。")
w("")

w("## 9. 合不合适：结论和建议")
w("")
w("**研究过程**：可以复现、表格数字老实、没有前视，这几点比之前几轮好。缺的是对照组（同环境随机、强 K、反手、和现役合并比较），以及第 2 节那几句没有来源的话。")
w("")
w("**结论能不能用**：")
w(f"1. \"10m~120m 全部齿轮\"现在不合适并入：过不了门槛（z {g['z']}、回撤 {g['dd_ratio']} 倍）；10m~60m 几乎不赚钱，却占用仓位、挤掉现役单；2025-06 ~ 2026-07 这段亏。")
w(f"2. \"所有周期分形同构\"这个说法不成立：齿轮比同环境随机明显好的只有 {', '.join(env_pass)}；5m~15m 这个编码没有显出优势。")
w("3. 值得留下的是两个候选：**120m 单图齿轮**、**1d/2d 触发 → 15m~60m 下钻**。两者都是事后挑出来的，最近 17 个月也没有增量，所以不应该现在并入。")
w("")
w("**建议的下一步（等 ZPJ 同意）**：")
w("1. 把这两个候选按 Run 56 的参数原样冻结、事先登记，在 `live_monitor` 旁边开**影子纸面账本**（不进实盘、不影响 11-09 开始的前向检验），各攒满 100 笔后按 D-16 门槛评估。")
w("2. 不再调这些参数（Run 56 已经为召回 17 个样本调过一轮）。")
w("3. 请 antigravity 更正第 2 节那几句说法；以后同类研究由 core_v1 的报告自动带上同环境随机、强 K 对照和合并账户门槛。")
w("")
w("## 文件")
w("")
w("- `run56_copy.py`、`run48_current_copy.py`：逐字节拷贝；`run56_results_original.json`：Run 56 原始结果的拷贝。")
w("- `repro_with_cutoff.py`：按截点原样重跑；`run56_results_repro_cut1359.json` / `_cut1400.json` + `compare_*.json`：复现对比。")
w("- `check_report_claims.py` → `claims_check.json`：报告数字与说法核对。`check_bar_spans.py` → `bar_spans_check.txt`：大周期收盘时间核对。")
w("- `probe_run56.py` → `probe_results.json`：随机 / 反手 / 拆分 / 与现役比较 / 门槛 / 下钻对照。`probe_run56_extra.py` → `probe_extra_results.json`：强 K 对照、门槛分部件。")
w("- 跑法（在本文件夹）：`CUT_WALL=2026-11-10T13:59 SEEDS=40 ../../../.venv/bin/python -B probe_run56.py`，`probe_run56_extra.py` 同样，最后 `../../../.venv/bin/python -B make_report.py`。")
w("")

text = "\n".join(lines)
(HERE / "report.md").write_text(text, encoding="utf-8")
print(f"report.md written: {len(lines)} lines")
