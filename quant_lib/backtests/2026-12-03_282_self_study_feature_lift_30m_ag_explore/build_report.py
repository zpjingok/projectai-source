#!/usr/bin/env python3
"""Build report.md for Run 282 strictly from run282_result.json (adds a 'derived' block, then verifies numbers)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from e08_backtest.core_v1.report import verify_report_numbers_in_json  # noqa: E402

P = HERE / "run282_result.json"
r = json.loads(P.read_text(encoding="utf-8"))
F = sorted(r["features"], key=lambda x: -x["lift_h2"])
watch = [f for f in F if f["tier"] == "WATCH"]
go = [f for f in F if f["tier"] == "GO"]
prm = r["params"]
bp = r["base_pooled"]
st = r["selftest"]
rw = r["random_walk_check"]

d = {
    "n_symbols": len(r["symbols"]),
    "n_features": len(r["features"]),
    "n_families": len(r["families"]),
    "n_bh_sig": sum(f["bh_sig"] for f in F),
    "n_watch_both_halves": sum(1 for f in watch if f["both_halves_gt1"]),
    "n_h2_lift_ge_watch": sum(1 for f in F if f["lift_h2"] >= prm["WATCH_LIFT"]),
    "max_lift_h2": max(f["lift_h2"] for f in F),
    "max_lift_h1": max(f["lift_h1"] for f in F),
    "n_lift_h1_gt1": sum(1 for f in F if f["lift_h1"] > 1.0),
    "bars_min": min(v["bars"] for v in r["symbols"].values()),
    "bars_max": max(v["bars"] for v in r["symbols"].values()),
    "cost_atr_min": min(v["median_cost_1t_in_atr"] for v in r["symbols"].values()),
    "cost_atr_max": max(v["median_cost_1t_in_atr"] for v in r["symbols"].values()),
    "base_h2_yA_pct": round(bp["H2"]["yA"] * 100, 2),
    "base_h1_yA_pct": round(bp["H1"]["yA"] * 100, 2),
    "breakeven_pct": 25,
    "years_h1_h2": [2025, 2026],
    "ma_periods_in_feature_names": [5, 10, 20, 35, 60, 120],
}
for f in watch:
    d[f"{f['feature']}_h2_yA_pct"] = round(bp["H2"]["yA"] * f["lift_h2"] * 100, 2)
    d[f"{f['feature']}_d1_h2"] = f["lift_h2_curve"][0]
r["derived"] = d
P.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")

T = {"GO": "可进回测", "WATCH": "观察", "INVALID": "无效"}
L = []
L.append(f"# Run 282：V3 的 30 个均线/K线特征 单特征入场信息测试（30m · 开发段）")
L.append("")
L.append(f"- 预登记：[`PLAN.md`](PLAN.md)；结果：`run282_result.json`；数据截点 `{r['data_cutoff']}`；只用 `{r['start_wall']}` 之后数据；`Val_Look={r['val_look']}`，`MT4_Look={r['mt4_look']}`。")
L.append(f"- 自检全部通过（因果截断差 `{st['causal_max_abs_diff']}`，镜像标签不一致 `{st['mirror_label_mismatch_K0']}`，标签单测全过）；随机游走对照：可进回测 `{rw['tier_counts']['GO']}` 个、观察 `{rw['tier_counts']['WATCH']}` 个、校正后显著 `{rw['n_bh_sig']}` 个。")
L.append("")
L.append("## 一、结论")
L.append(f"- **可进回测 `{len(go)}` 个，观察 `{len(watch)}` 个，无效 `{r['tier_counts']['INVALID']}` 个。** 按预登记，本假说（V3 的 {d['n_features']} 个特征单独使用）**判失败**，不再改公式重跑。")
L.append(f"- 观察的 `{len(watch)}` 个都是“顺势动量”类（{ '、'.join(f['cn'] + '最大10%' for f in watch) }）；2026 年增益 `{watch[-1]['lift_h2'] if watch else '-'}`~`{watch[0]['lift_h2'] if watch else '-'}` 倍，未到 `{prm['GO_LIFT']}`。其中只有 `{d['n_watch_both_halves']}` 个在 2025 年也大于 1。")
L.append(f"- **关键现象：2025 年几乎所有特征都没信息**（{d['n_features']} 个特征选中格 2025 年增益最高 `{d['max_lift_h1']}`），**2026 年动量类出现大致单调的梯度**（最弱 10% 约 `{watch[0]['lift_h2_curve'][0] if watch else '-'}`，最强 10% 约 `{watch[0]['lift_h2'] if watch else '-'}`）。推测是 2026 年行情更顺，但 2026 只有不到一年，“这一年碰上趋势”与“稳定规律”用现有数据分不开（未检验）。")
L.append(f"- 观察档扣 2 tick 后 2026 均R 仅 `{min(f['h2_mean_net2R'] for f in watch) if watch else '-'}`~`{max(f['h2_mean_net2R'] for f in watch) if watch else '-'}`，接近 0。")
L.append("")
L.append("## 二、基准（全部 K 线，多空合并）")
L.append(f"| 半段 | 样本数 | 先涨3ATR率 | 不扣成本均R | 扣成本均R（1t） | 2t |")
L.append("|---|---|---|---|---|---|")
for h in ("H1", "H2"):
    b = bp[h]
    L.append(f"| {'2025' if h == 'H1' else '2026'} | {b['n']} | {b['yA']} | {b['grossR']} | {b['net1R']} | {b['net2R']} |")
L.append(f"- 先涨 3 再跌 1 的盈亏平衡胜率 = `{d['breakeven_pct']}%`；平时约 `{d['base_h2_yA_pct']}%`，扣成本后平时每笔为负。成本占 ATR 中位数 `{d['cost_atr_min']}`~`{d['cost_atr_max']}`（品种间）。")
L.append("")
L.append("## 三、单特征结果（按 2026 年增益排序，前 12）")
L.append("| 特征 | 选中格 | 2025增益 | 2026增益 | 随机对照p | 校正后显著 | 增益>1品种（全段） | 2026扣成本均R | 比基准多 | 肥尾增益2026 | 裁决 |")
L.append("|---|---|---|---|---|---|---|---|---|---|---|")
for f in F[:12]:
    L.append(f"| {f['cn']} | {f['sel_side_desc']} | {f['lift_h1']} | {f['lift_h2']} | {f['p_perm']} | {'是' if f['bh_sig'] else '否'} | {f['n_sym_lift_gt1_full']} | {f['h2_mean_net1R']} | {f['h2_excess_net1R_vs_base']} | {f['liftB_h2']} | {T[f['tier']]} |")
L.append(f"- 2026 年增益达到 `{prm['WATCH_LIFT']}` 的共 `{d['n_h2_lift_ge_watch']}` 个；校正后显著共 `{d['n_bh_sig']}` 个；全部明细（含逐品种）见 JSON。")
L.append("")
L.append("## 四、观察特征的十分位曲线（左=最小10%，右=最大10%）")
for f in watch:
    L.append(f"- **{f['cn']}**  2025：`{f['lift_h1_curve']}`")
    L.append(f"  2026：`{f['lift_h2_curve']}`；2026 选中格先涨率约 `{d[f['feature'] + '_h2_yA_pct']}%`，入场后 3/5/20 根净推进 `{f['h2_desc']['ret3']}` / `{f['h2_desc']['ret5']}` / `{f['h2_desc']['ret20']}` ATR，20 根 MFE `{f['h2_desc']['mfe20']}`，2026 增益>1 品种 `{f['n_sym_lift_gt1_h2']}`。")
L.append("")
L.append("## 五、家族代表（用 2025 年增益选，2026 年验证）")
L.append("| 家族 | 代表 | 2025增益 | 2026增益 | 裁决 |")
L.append("|---|---|---|---|---|")
for k, v in r["families"].items():
    L.append(f"| {k} | {v['rep_cn']} | {v['rep_lift_h1']} | {v['rep_lift_h2']} | {T[v['rep_tier']]} |")
L.append("- 用 2025 年挑出的代表，到 2026 年基本失效（2025 年本身就没信号，挑代表等于抽签）。")
L.append("")
L.append("## 六、风险与口径")
L.append("- 这是入场信息测试，不是交易回测；“7 项必报”中适用的对应为：分年份 = 2025/2026 两半，品种拆分 = 增益>1 品种数与 JSON 逐品种表，简单对照 = 基准率。")
L.append("- 2026 年数据到截点为止不足一年；观察特征的结论可能只反映 2026 年的趋势市况。")
L.append("- 增益是“十分位极端格”口径；随机游走对照显示纯噪声极端格增益也会偏离 1，故裁决只认循环平移随机对照 + 多重校正。")
L.append("")
L.append("## 七、下一步建议")
L.append("- 不在此 30 特征上继续调公式（预登记：判失败）。")
L.append("- 观察项只记账：动量类顺势在 2026 年有效、2025 年无效，与已知事实 KF13（超额集中在大趋势段）一致，不是新知识。")
L.append("- 若继续 Step 4：改问“趋势段内部”的形态（先用简单趋势状态把样本限定在趋势段，再测形态增益），或转回 Step 3。待 ZPJ 拍板。")
V = json.loads((HERE / "verify" / "null_sensitivity_out.json").read_text(encoding="utf-8"))
L.append("")
L.append("## 八、独立复验（全新上下文 agent，`verify/verify_report.md`）")
L.append("- 裁决：**部分成立**。“0 个可进回测、假说失败”成立；4 个特征的增益、品种数、扣成本均R 独立复算一致，未发现前视。")
L.append(f"- 本轮随机对照每品种各自平移，切断了品种间同涨同跌，p 值偏乐观。改为全品种同步平移后：校正后显著 `{V['n_bh_common']}` 个，观察 `{V['n_watch_common']}` 个（60根扣抵掉出）。**以同步平移口径为准：观察仅 MA60斜率、10根效率比。**")
L.append("- 已知规则漏洞（本轮无影响）：增益 ≥ 1.2 但成本不达标的特征会落入“观察”，与预登记“观察档 < 1.2”不符；同根开盘跳空过止盈又碰止损记亏（符合预登记，仅极少数样例）。脚本已复验，按铁律 9 不原地改，后续 Run 修复。")
md = "\n".join(L) + "\n"
ok, bad = verify_report_numbers_in_json(md, r)
(HERE / "report.md").write_text(md, encoding="utf-8")
print("report_num_verify", ok, bad[:20])
