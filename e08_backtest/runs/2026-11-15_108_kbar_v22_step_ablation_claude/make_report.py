"""Run 108 report: numbers read from step_ablation.json, analysis.json and (for the cross-check) Run 106's
passC_calib/run99_round1_calibration.json."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
J = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))  # noqa: E731
d = J(HERE / "step_ablation.json")
an = J(HERE / "analysis.json")
cal = J(HERE.parent / "2026-11-15_106_run99_kbar_v22_reverify_claude" / "passC_calib" / "run99_round1_calibration.json")
A, B = d["partA_STR-V2-0010"], d["partB_STR-V2-0012"]
PA, PB, LF = A["per_variant"], B["per_variant"], an["lift"]
STEPS = ["S0_v1", "S1_probe", "S2_breakout_ma5", "S3_v2.1_no_chase", "S4_no_ma5_cap", "S5_no_climax", "S6_v2.2_fast_ma_up"]
NAME = {"S0_v1": "Step 0 · v1 基线", "S1_probe": "Step 1 · + 小实体探针分支", "S2_breakout_ma5": "Step 2 · + 破近 3 根收盘 & 收在 MA5 上",
        "S3_v2.1_no_chase": "Step 3 · + 不追连阳（= v2.1）", "S4_no_ma5_cap": "Step 4 · + 收在 MA10 上 & MA5 不急跌",
        "S5_no_climax": "Step 5 · + 不要暴拉远离 MA10 的大 K", "S6_v2.2_fast_ma_up": "Step 6（隐藏）· + 快线当根向上（= v2.2 冻结版）",
        "v2.2_minus_S4": "v2.2 去掉 Step 4", "v2.2_minus_S5": "**v2.2 去掉 Step 5**", "v2.2_minus_S4_S5": "v2.2 去掉 Step 4 和 5"}
short = lambda ids: "、".join(i.split("/")[-1] for i in ids) if ids else "—"  # noqa: E731
s5 = LF["v2.2_minus_S5"]
s4 = LF["v2.2_minus_S4"]
s0 = LF["S0_v1"]
ref = LF["S6_v2.2_fast_ma_up"]
lost5 = an["lost_v2.2_minus_S5_to_S6_v2.2_fast_ma_up"]
kl5 = an["lost_Konly_S4_no_ma5_cap_to_Konly_S5_no_climax"]
a10 = {s["to"]: s for s in A["step_changes"]}
b12 = {s["to"]: s for s in B["m6_step_changes"]}
pa4, pa5 = PA["S4_no_ma5_cap"], PA["S5_no_climax"]

L = []
a = L.append
a("# Run 108 · 好 K 识别器 v1 → v2.2 逐步消融：每一步误杀了谁、换来多少触发下降\n")
a("> Claude 2026-11-15，只读诊断，不是回测，没有盈亏。识别器 = 冻结版 `s_kbar_recognizers_v2_final_frozen.py`（`d35d7df6fd17`）逐字节拷贝，每一步是一组参数（照抄 Run 99 校准脚本，并断言与冻结预设一致）。数字由 `make_report.py` 从本文件夹 JSON 读出。\n")
a("## 建议（先说结论）")
a(f"- **D-61 里的 M6 用\"v2.2 去掉 Step 5\"**（冻结参数里只把 `reject_climax_stretch` 改成 False，其余不动），记成新版本号、在碰检验段之前定死。理由：")
a(f"  - 在 STR-V2-0012 的 {B['n_points']} 个 S-trend 判断点上（M6 = Run 102 的骨架触发 + 好 K），Step 5 误杀 **{lost5['n']} 个判断点（{lost5['n_events']} 个事件）**，"
  f"识别倍数从 {s5['lift']} 降到 {ref['lift']}：成对差 {s5['d_lift']:+.2f}，事件自助 95% 区间 [{s5['d_lift_ci95'][0]:+.2f}, {s5['d_lift_ci95'][1]:+.2f}]（z {s5['d_lift_z']:+.1f}）——**少认样本、倍数还更低，两头都亏**。"
  f"其中 {lost5['kinds'].get('fires_at_J', 0)} 个是判断点那根本身被拦，{lost5['kinds'].get('only_after_J', 0)} 个是判断点后 1~2 根被拦（Run 102 的 ±2 根容差）。")
a(f"  - 在 STR-V2-0010 的 {A['n_0010']} 个好 K 样本上，Step 5 误杀 3 个（{short(a10['S5_no_climax']['k1']['lost'] + a10['S5_no_climax']['km']['lost'])}），"
  f"换来\"单根或多根\"千根触发 {pa4['either_per_1000']}‰ → {pa5['either_per_1000']}‰（−{(1 - pa5['either_per_1000'] / pa4['either_per_1000']) * 100:.1f}%）；这里它算小赚。"
  "但门槛只凭第 2 轮 #25 一张卡定的，到了 M6 真正要用的场景（S-trend 判断点）是亏的。")
a(f"- **Step 4 留着**：在 M6 上一个判断点都不误杀，倍数 {s4['lift']} → {ref['lift']}（去掉它倍数降 {-s4['d_lift']:.2f}，区间 [{-s4['d_lift_ci95'][1]:.2f}, {-s4['d_lift_ci95'][0]:.2f}]，很稳）；在 0010 上误杀 3 个（{short(a10['S4_no_ma5_cap']['k1']['lost'] + a10['S4_no_ma5_cap']['km']['lost'])}）。")
s6 = LF["S5_no_climax"]
a(f"- **一个 Run 99 校准表里没有的\"Step 6\"**：冻结预设 `FINAL_FROZEN_*_KWARGS` 还带 `require_fast_ma_slope1_pos`（快线当根向上），只有传入 `fast_ma_period` 才生效。Run 99 校准没传（所以表里看不到），Run 102 的 M6 传了（快线 = 该均线对的快线）。"
  f"在 M6 上它误杀 {len(b12['S6_v2.2_fast_ma_up']['lost'])} 个（{short(b12['S6_v2.2_fast_ma_up']['lost'])}），倍数 {s6['lift']} → {ref['lift']}，等于没作用；"
  f"在 0010 上若快线取 MA10 会误杀 {len(A['vs_v2.2']['S6@fast_ma10']['any']['lost'])} 个、取 MA5 误杀 {len(A['vs_v2.2']['S6@fast_ma5']['any']['lost'])} 个。按宪法\"复杂的要比简单的多出信息\"，它也该拿掉，但一次只改一个变量——这次只去 Step 5，Step 6 是否去掉另记一次，交 ZPJ 定。")
a(f"- **整体看，v2.1 / v2.2 的校准没让 M6 变好**：v1 基线 {s0['hit']}/{B['n_points']}、倍数 {s0['lift']}；v2.2 {ref['hit']}/{B['n_points']}、{ref['lift']}（差 {-s0['d_lift']:+.2f}，区间 [{-s0['d_lift_ci95'][1]:+.2f}, {-s0['d_lift_ci95'][0]:+.2f}]，在噪声内）。"
  "这些规则是按 ZPJ 看卡片\"这根 K 能不能进\"调的，和\"S-trend 判断点附近有没有好 K\"不是同一个问题；除了 Step 5（亏）和 Step 4（赚），其余每步的倍数变化都在噪声里，**别再按 M6 的数挨个挑步骤**（那就是在设计段里反复挑，D-61 要记次数）。")
a("")
a("## 表 1 · STR-V2-0010 好 K 样本（今天 147 个：K1 单根 67、多根 80）")
a(f"单根样本用单根识别器、多根样本用多根识别器 + ZPJ 画的框（和 Run 99 校准一样）；\"任一\"= 单根或多根（框长 4，和 M6 一样）。千根触发 = 0010 + 0013 样本所在 {A['corpus']['n_charts']} 张图、{A['corpus']['directional_bars']} 根方向 K 上的触发数（用真识别器数的）。\n")
a("| 步骤 | 单根认出 /67 | 多根认出 /80 | 任一 /147 | 单根 ‰ | 多根 ‰ | 任一 ‰ | 这一步误杀（单根 / 多根） | 新认出 |")
a("|---|---|---|---|---|---|---|---|---|")
for k in STEPS:
    v = PA[k]
    ch = a10.get(k)
    lost = (short(ch["k1"]["lost"]) + " / " + short(ch["km"]["lost"])) if ch else ""
    gain = short(ch["k1"]["gained"] + ch["km"]["gained"]) if ch else ""
    a(f"| {NAME[k]} | {v['k1_hits']} | {v['multi_hits']} | {v['either_box4_hits']} | {v['single_per_1000']} | {v['multi_per_1000']} | {v['either_per_1000']} | {lost} | {gain} |")
for k in ("v2.2_minus_S4", "v2.2_minus_S5", "v2.2_minus_S4_S5"):
    v = PA[k]
    back = A["vs_v2.2"][k]
    a(f"| {NAME[k]} | {v['k1_hits']} | {v['multi_hits']} | {v['either_box4_hits']} | {v['single_per_1000']} | {v['multi_per_1000']} | {v['either_per_1000']} | 比 v2.2 多认出：{short(back['any']['lost'])} | |")
r1, r2 = cal["r1_stepwise_progression"], cal["r2_stepwise_progression"]
a(f"\n对账：Run 99 校准脚本的千根触发是自己另写了一遍规则算的（不是调识别器）。同一批图上（当时 {cal['total_dir_bars_checked']} 根方向 K，今天多 {A['corpus']['directional_bars'] - cal['total_dir_bars_checked']} 根），"
  f"它的单根触发 Step 0~5 = {', '.join(str(r['corpus_hits']) for r in r1)}，真识别器 = {', '.join(str(PA[k]['single_fires']) for k in STEPS[:6])}；"
  f"多根 {', '.join(str(r['corpus_hits']) for r in r2)} 对 {', '.join(str(PA[k]['multi_fires']) for k in STEPS[:6])}——每步多出的几次就是多出来的那几根 K，另写的规则和识别器一致。")
a("")
a(f"## 表 2 · STR-V2-0012 S-trend 判断点上的 M6（{B['n_points']} 个点、{B['n_events']} 个事件）")
a("M6 = Run 102 的五对均线骨架在这根触发、且好 K 识别器通过（快线 = 该对的快线），前后 ±2 根容差；同图随机 = 同一张图上任取一根被容差窗口盖住的比例；倍数 = 认出率 ÷ 同图随机。区间是按事件重抽 2000 次。v2.2 那行应与 Run 102 一致（107/335、5.43），一致。\n")
a("| 步骤 | 认出 /335 | 事件 /174 | 同图随机 | 倍数 [95%] | 比 v2.2 的倍数差 [95%] | 千根原始触发 | 这一步误杀 | 新认出 |")
a("|---|---|---|---|---|---|---|---|---|")
for k in ["Base_Skeleton_5Pairs"] + STEPS + ["v2.2_minus_S4", "v2.2_minus_S5", "v2.2_minus_S4_S5"]:
    v, l = PB[k], LF[k]
    dl = f"{l['d_lift']:+.2f} [{l['d_lift_ci95'][0]:+.2f}, {l['d_lift_ci95'][1]:+.2f}]" if "d_lift" in l else ""
    ch = b12.get(k)
    nm = NAME.get(k, "只有骨架（不要好 K）")
    a(f"| {nm} | {v['hit']} | {v['events_hit']} | {v['same_chart_random']} | {l['lift']} [{l['lift_ci95'][0]}, {l['lift_ci95'][1]}] | {dl} | {v['raw_fires_per_1000_bars']} | "
      f"{short(ch['lost']) if ch else ''} | {short(ch['gained']) if ch else ''} |")
a("")
a("## 表 3 · 同一批判断点，只看好 K、不要骨架（±2 根、不传快线）")
a("| 步骤 | 认出 /335 | 倍数 [95%] | 比 v2.2 [95%] |")
a("|---|---|---|---|")
for k in STEPS + ["v2.2_minus_S5"]:
    l = LF["Konly_" + k]
    dl = f"{l['d_lift']:+.2f} [{l['d_lift_ci95'][0]:+.2f}, {l['d_lift_ci95'][1]:+.2f}]" if "d_lift" in l and l["d_lift_ci95"] != [0.0, 0.0] else "—"
    a(f"| {NAME[k]} | {l['hit']} | {l['lift']} [{l['lift_ci95'][0]}, {l['lift_ci95'][1]}] | {dl} |")
a(f"\n不要骨架时 Step 5 同样亏：误杀 {kl5['n']} 个（{kl5['n_events']} 个事件），倍数 {LF['Konly_S4_no_ma5_cap']['lift']} → {LF['Konly_S5_no_climax']['lift']}。")
a("")
a("## 要知道的限制")
a("- 倍数是\"认样本的本事 ÷ 乱开火的程度\"，不是盈亏；Step 5 拦掉的那种暴拉大 K 之后是赚是亏，要到 D-61 回测才知道。")
a(f"- Step 5 误杀的 {lost5['n']} 个里 {lost5['kinds'].get('only_after_J', 0)} 个是靠判断点后 1~2 根触发才算认出的（容差和 Run 102 一样）；只算判断点那根，Step 5 也误杀 {lost5['kinds'].get('fires_at_J', 0)} 个。")
a("- 0012 判断点里同一段行情画了好几个周期（故意的），所以区间按事件重抽，不按点。")
a("")
a("## 文件")
a("- `step_ablation.py` → `step_ablation.json`（每步参数、每个样本 / 判断点认没认出、误杀名单）；`analysis.py` → `analysis.json`（事件自助、误杀点的触发位置）。拷贝：`run102_copy.py`、`s_curve_detector_v2_1_h25.py`、`run99_self_check.py`、`s_kbar_recognizers_v2_final_frozen.py`（导入时用的是 Run 99 文件夹里同一份字节，sha 一样）。")
(HERE / "REPORT_run108.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
