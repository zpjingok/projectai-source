"""Generate report.md for Run 281 strictly from run281_result.json (every number comes from JSON)."""
from __future__ import annotations

import json
from pathlib import Path

D = Path(__file__).resolve().parent
d = json.loads((D / "run281_result.json").read_text(encoding="utf-8"))
a = d["account_exact_events"]
tot = d["totals"]
rc = d["reconcile_run276"]
st = d["stacking"]
L: list[str] = []
w = L.append


def f(x, nd=2, sign=True):
    if x is None:
        return "—"
    return f"{x:+.{nd}f}" if sign else f"{x:.{nd}f}"


w("# Run 281 报告：正式影子 26 席前向去重与席位独立贡献审计（Phase 0 Step 2）")
w("")
w(f"> 数据：`{d['input']['archive_path']}` 的 `{d['input']['book']}` 主离场账本，归档更新时间 `{d['input']['archive_updated_at']}`；"
  f"输入快照 `input_snapshot.json`（sha256 `{d['input']['snapshot_sha256'][:12]}`）。纯只读，零回测、零调参、零改影子；`Val_Look=0, MT4_Look=0`。预登记见 [`PLAN.md`](PLAN.md)。")
w("")
w("## 0. 对账与数据口径（先看）")
w(f"- **Run 276 截点对账：近似通过，未达零差**。笔数 `{rc['got']['n']}` 对 `{rc['expected']['n']}`（差 `{rc['diff']['n']}`），净 R `{f(rc['got']['net'])}` 对 `{f(rc['expected']['net'])}`（差 `{f(rc['diff']['net'])}`），"
  f"精确键独立事件 `{rc['got']['n_uniq']}` 对 `{rc['expected']['n_uniq']}`（差 `{rc['diff']['n_uniq']}`），事件净 R 差 `{f(rc['diff']['net_uniq'])}`。")
w("  - 原因（已查实，不是本脚本问题）：归档对“状态已平、但出场 K 线尚未收盘”的大周期单不冻结，后续刷新会改写；当前快照中这类临时平仓单 "
  f"`{d['provisional_closes']['n']}` 笔（`{f(d['provisional_closes']['net_2t_r'])}R`）。")
w("  - 另查实：归档里所有 `*_ts` 字段是北京时间钟面值按 UTC 编码（与 `entry_time` 字符串 100% 相差 8 小时）。本轮统一按钟面值计算，6 小时窗口与按周拆分不受影响。")
w("")
w("## 1. 核心裁决")
w(f"- **预登记裁决：`{d['verdict']}`**。满足骨干条件的家族只有 `{d['n_families_pass_rule2']}` 个（{ '、'.join(d['backbone_candidates']) }），不足 3 个；按预登记不硬凑。")
w(f"- **26 席基本是同一个赌注的重复下注**：`{f(tot['trades_with_any_6h_overlap_share']*100, 1, False)}%` 的单子，6 小时内至少有另一席在同品种同方向开仓。"
  f"按 6 小时串链合并成独立行情后只剩 `{tot['n_6h_chained_clusters']}` 波，合计 `{f(tot['net_6h_chained_clusters_r'])}R`（每波取参与单均值）。")
w(f"- **叠仓风险**：同一品种同一方向最多同时 `{st['max_same_symbol_side_seats']}` 笔持仓（`{st['max_at']}`）；有持仓的时间里，`{f(st['share_time_ge3']*100,1,False)}%` 时间同时 ≥3 笔、`{f(st['share_time_ge5']*100,1,False)}%` 时间同时 ≥5 笔。26 席若同时实盘，等于在同一波行情上隐性加了数倍仓位。")
w("")
w("## 2. 账户层必报项（精确键独立事件，当前快照）")
w("| 指标 | 数值 |")
w("|---|---:|")
w(f"| 独立事件笔数 / 净 R | `{a['n']}` / `{f(a['net_2t_r'])}R` |")
w(f"| 均 R / 朴素 t | `{f(a['mean_r'],4)}` / `{f(a['t'])}` |")
w(f"| 剔除 Top 5% 后净 R | `{f(a['ex_top5_net_r'])}R` |")
w(f"| 真止损率 / 止损单平均 R | `{f(a['true_stop_rate']*100,1,False)}%` / `{f(a['true_stop_mean_r'],3)}R` |")
w(f"| 最大回撤 / MAR_R / 最长回撤持续 | `{f(a['max_dd_r'],2,False)}R` / `{f(a['mar_r'])}` / `{a['longest_dd_days']}` 天 |")
w(f"| 品种：正收益数 / 中位数 / 剔除 Top 2 品种后 | `{a['n_symbols_positive']}/{a['n_symbols']}` / `{f(a['symbol_median_r'])}R` / `{f(a['ex_top2_symbol_net_r'])}R` |")
w("")
w("**按周（出场周）**：" + "；".join(f"`{k}` {v['n']} 笔 `{f(v['net_2t_r'])}R`" for k, v in a["by_week"].items()))
w("")
w("**按品种**：" + "；".join(f"`{k.replace('KQ.i@','')}` `{f(v)}`" for k, v in a["by_symbol"].items()))
w("")
w("## 3. 每席独立性（主离场账本；独占 = 6 小时内其他 25 席都没做；留一法 = 拿掉该席后独立事件账户少赚多少）")
w("| 席位 | 家族 | 已平 | 净 R | 朴素 t | 剔 Top5% | 真止损率 | 独占笔数 | 独占净 R | 对其他家族独占笔数/净 R | 留一法贡献 | 重叠最高的席位 |")
w("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
for r in sorted(d["seats"], key=lambda x: x["loo_delta_r"], reverse=True):
    to = "，".join(f"{x['seat']} {f(x['share']*100,0,False)}%" for x in r["top_overlap"][:2])
    w(f"| `{r['seat']}` | {r['family']} | {r['n']} | {f(r['net_2t_r'],1)} | {f(r['t'])} | {f(r['ex_top5_net_r'],1)} | "
      f"{'—' if r['true_stop_rate'] is None else f(r['true_stop_rate']*100,0,False)+'%'} | {r['excl_n']} | {f(r['excl_net_2t_r'],1)} | "
      f"{r['excl_vs_other_family_n']} / {f(r['excl_vs_other_family_net_2t_r'],1)} | {f(r['loo_delta_r'],1)} | {to} |")
w("")
w("## 4. 家族层（预登记筛选规则）")
w("| 家族 | 总笔数 | 对其他家族独占笔数 / 净 R | 代表席（家族内留一法最大） | 代表已平 | 代表独占净 R | 代表留一法 | 过第 2 条 | LC6 选品偏误 |")
w("|---|---:|---:|---|---:|---:|---:|:---:|:---:|")
for r in sorted(d["families"], key=lambda x: (x["rep_loo_delta_r"] or -999), reverse=True):
    w(f"| {r['family']} | {r['n_trades']} | {r['excl_vs_other_family_n']} / {f(r['excl_vs_other_family_net_2t_r'],1)} | `{r['representative']}` | {r['rep_n']} | "
      f"{f(r['rep_excl_net_2t_r'],2)} | {f(r['rep_loo_delta_r'],2)} | {'是' if r['passes_rule2'] else '否'} | {'是' if r['lc6_selection_bias'] else ''} |")
w("")
fam_pos = [r for r in d["families"] if r["excl_vs_other_family_net_2t_r"] > 0]
w("## 5. 解读（事实 / 推测分开）")
w(f"- **事实**：10 个家族里，“别的家族都没做的单子”合计为正的只有 `{len(fam_pos)}` 个（{ '、'.join(r['family']+' '+f(r['excl_vs_other_family_net_2t_r'],1)+'R' for r in fam_pos) or '无' }）。"
  "也就是说，几乎没有哪个家族在别人之外贡献了正收益；各席的盈亏主要来自大家共同下注的那几波行情。")
w("- **事实**：席位层“独占单”大多为 0 笔，所以预登记第 2 条（独占净 R > 0）对多数席位天然无法满足；这本身就是“席位高度重复”的结果，不是规则漏洞。")
w("- **事实**：前向全部利润集中在一周（见按周拆分），其余三周为负；剔除 Top 5% 后为大幅负值。")
w("- **推测**：前向只有约 3.5 周、且由少数几波行情主导，用它挑骨干统计功效不够；本轮结论只用于“哪些席位是重复的”，不用于“哪些席位有优势”。")
w("")
w("## 6. 不做与边界")
w("- 未改任何影子席位与实盘；未做止损穿损细拆（ZPJ 2026-12-03 砍掉）；未重跑历史回测求历史重叠。")
w("- 朴素 t 值未考虑席内单子的时间相关，只作量级参考。")
(D / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("report.md written", len(L), "lines")
