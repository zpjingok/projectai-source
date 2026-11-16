"""Run 107 report: every number is read from JSON files in this folder.
v87/orig_* , v88/orig_*  = copies of Run 87 / 88 outputs and plan.md
snap87/, snap88/         = byte-identical copies rerun with ZPJ's samples rebuilt as of each run's time (repro.py)
now87/, now88/           = same, today's sample files
mutation_probe.json      = signal-anchored mutation test of the Run 87 stage-1 code (mutation_probe.py)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from compare import diffs  # noqa: E402

J = lambda p: json.loads((HERE / p).read_text(encoding="utf-8"))  # noqa: E731
o87, s87, n87 = J("v87/orig_results.json"), J("snap87/results.json"), J("now87/results.json")
o88, s88, n88 = J("v88/orig_results.json"), J("snap88/results.json"), J("now88/results.json")
mp = J("mutation_probe.json")
d87, d88 = diffs(o87, s87), diffs(o88, s88)
A, An = o87["A1"]["E1"], n87["A1"]["E1"]
au = lambda a, k: f"{a['auc'][k]['auc']:.3f}（z {a['auc'][k]['z']:+.1f}）"  # noqa: E731
pdz = lambda m, k: o87["A1"][m]["paired_diff_vs_C1"][f"{k}_minus_C1"]  # noqa: E731
L88 = o88["layers"]["M2xC1"]
L88n = n88["layers"]["M2xC1"]
top = max(o88["grid"], key=lambda x: x["n_pos"])
a3 = o87["A3b"]["summary"]
maxd = max(abs(A["auc"][k]["auc"] - An["auc"][k]["auc"]) for k in A["auc"] if A["auc"][k]["auc"] is not None)

L = []
a = L.append
a("# Run 107 · 复验 Run 87 / Run 88（S trend 第一阶段几何，F-32 / F-33 的来源）\n")
a("> Claude 2026-11-15。不是回测，没有盈亏。数字由 `make_report.py` 从本文件夹 JSON 读出。\n")
a("## 结论")
a(f"- **两个都能一字不差复现**：`run.py` 逐字节拷贝（Run 87 `c1a9ef2dd6ce`、Run 88 `e7f78f14b70e`），行情截点不变（{o87['config']['data_cutoff']}），"
  f"样本按 `samples/revisions/` 还原到各自跑的那一刻（STR-V2-0012 当时 {o87['positives']['n_files']} 个文件 / {o87['positives']['n_active']} 个未删；"
  f"之后 11-12 下午批量重写约 330 个）。`results.json` 除耗时外：Run 87 差 {len(d87)} 处、Run 88 差 {len(d88)} 处；两边 report 的数字校验都通过。")
a(f"- **用今天的样本重跑，所有判定都不变**：未删样本 {o87['positives']['n_active']} → {n87['positives']['n_active']}，正例 {A['n_pos']} → {An['n_pos']}；"
  f"Run 87 的 P1~P6 和总判定一字不差，主版本 E1 各量 AUC 最多变 {maxd:.4f}（例如 C1 {au(A, 'C1')} → {au(An, 'C1')}）；"
  f"Run 88 的 6 个判定一字不差（M3b {L88['M3b']['auc']:.3f} → {L88n['M3b']['auc']:.3f}，M5 {L88['M5']['auc']:.3f} → {L88n['M5']['auc']:.3f}）。")
pp, pc = mp["positives"], mp["controls"]
a(f"- **没有偷看**：读代码，第一阶段所有量只用到确认那根（t_e，E1 收盘即知）；M6 用的是将要掉出窗口的旧 K（下标 ≤ t_e）。"
  f"再做按信号截断的扰动检验：把正例判断点之后、对照确认那根之后的每根 K 随机放缩 ±15%，重算：正例 {pp['checked']} 个 / {pp['field_comparisons']} 个字段、"
  f"对照 {pc['checked']} 个 / {pc['field_comparisons']} 个字段，不一致 {pp['n_mismatches'] + pc['n_mismatches']} 处；"
  f"故意埋一个读 t_e 后一根的量，{pp['planted_differs']}/{pp['planted_checked']} + {pc['planted_differs']}/{pc['planted_checked']} 全部被抓到。"
  "（直接截断不行：代码只扫到倒数第 3 根，截在确认那根就永远找不到终点。）")
a("- **F-32 / F-33 的结论成立**：第一阶段几何能把 ZPJ 的样本和普通交叉分开，但几乎全靠\"拉得大、拉得久\"；分格后没有一个慢线 / 连贯类量被证明多出信息。下面三处要补一句。")
a("")
a("## 要补的三处")
e = {m: o87["A1"][m]["auc"]["M4"] for m in ("E1", "E2", "E3", "E4")}
a(f"1. **M4\"锯齿正例反而更多\"取决于终点定义，不是稳定的现象**。主版本 E1 {e['E1']['auc']:.3f}（z {e['E1']['z']:+.1f}，反向）；"
  f"E2 {e['E2']['auc']:.3f}（z {e['E2']['z']:+.1f}）、E3 {e['E3']['auc']:.3f}（z {e['E3']['z']:+.1f}）无差别；"
  f"**E4 = plan 原来登记的 E1（\"快线速度连续 2 根下降\"）是 {e['E4']['auc']:.3f}（z {e['E4']['z']:+.1f}），方向正是 P4 预测的\"正例更连贯\"**。"
  "E1 是 A0 编码核对后、看 A1 结果前改的（plan §9 写明，理由是 E4 在 S-0388 等样本上交叉后 2 根就结束），改得有道理；但 M4 的方向是被定义带出来的，四个终点里两正一反一无，应记为\"无稳定信息\"，不是\"与预测相反\"。")
e1, e2 = pdz("E1", "M1b"), pdz("E2", "M1b")
a(f"2. **\"换尺子没多出信息\"在主版本 E1 上成立，但不是所有终点都成立**。M1b（σ 尺子）减 C1（÷ATR）的成对差：E1 {e1['diff']:+.4f}（z {e1['z']:+.2f}）；"
  f"E2（间距峰值）{e2['diff']:+.4f}（z {e2['z']:+.2f}）；E3 {pdz('E3', 'M1b')['diff']:+.4f}、E4 {pdz('E4', 'M1b')['diff']:+.4f}（z < 1）。"
  f"差值都很小（AUC 差 ≤0.03），四个终点里只有一个过 z 2，按多重比较算不上证据——结论不用改，但写\"四种终点里 3 种没差别，E2 上 σ 尺子略好（+0.026）\"更准确。"
  f"P1 的代码判定是\"过\"：M1b AUC {A['auc']['M1b']['auc']:.3f} ≥ 0.60 且点估计高于 C1 {A['auc']['C1']['auc']:.3f}——按 plan 原文字面是过，但成对差 z {e1['z']:+.2f}，实际等于没差别（F-32 写的就是这个意思，没问题）。"
  f"P5（跨周期）按原文没过：中位 |log 比| M1a {a3['M1a']['median_abslog']}、M1b {a3['M1b']['median_abslog']}、C1 {a3['C1']['median_abslog']}，要求是 < C1 的一半。")
m6 = L88["M6"]
a(f"3. **Run 88 的 M6（慢线顺风）是擦线没进\"线索\"**：25 格同格 AUC {m6['auc']:.4f}（z {m6['z']:+.2f}），plan 的门槛是 |AUC−0.5| ≥ 0.05 且 |z| ≥ 2——"
  f"z 过了，AUC 差 {abs(m6['auc'] - 0.5):.4f} 差一点。按规则判\"混淆\"没错，但它和 M5（{L88['M5']['auc']:.3f}，z {L88['M5']['z']:+.2f}，判\"有信息\"）强度一样，"
  "F-33 列\"待查线索\"时应该把慢线顺风也列上（同样要先过更细配对那一关）。")
a("")
a("## 核对过、没问题的")
a(f"- Run 87 plan.md 的修改时间（01:20）早于 run.py（01:22）和 results.json（01:23）；§9 的四处修订（E1、M3b、M4、M5 的公式）写明\"A1 结果出来之前改\"。看不到 A0 的中间版本，这句话只能信。")
a(f"- plan 第 4 节写主假设 4 个（M1a、M3a、M4、M5），代码 `MAIN_HYP` 多了 M1b（5 个）；总判定\"至少 1 个过\"不受影响。")
a(f"- P2：正例落在对照最高 20% 的占 {A['tails_P2']['M1a']['pos_share_above_q80']:.1%}（M1a）/ {A['tails_P2']['M1b']['pos_share_above_q80']:.1%}（M1b），"
  f"最低 20% 只占 {A['tails_P2']['M1a']['pos_share_below_q20']:.1%}——\"越大越像\"，预测被推翻，报告如实写了。")
a(f"- A4\"只减缓不回头\"{o87['A4']['n_decel_only']}/{o87['A4']['n']} = {o87['A4']['share_decel_only']:.1%}，四个终点 "
  f"{min(o87['A4']['by_mode_share_decel_only'].values()):.1%}~{max(o87['A4']['by_mode_share_decel_only'].values()):.1%}；判断点时快线已在慢线另一侧 {o87['A4']['n_g_at_J_nonpos']} 个。今天样本：{n87['A4']['n_decel_only']}/{n87['A4']['n']}。")
a(f"- 底子三分类：正例 {A['by_base']['quiet']['pos_share']:.1%} 是\"安静\"，对照 {A['by_base']['quiet']['bg_wshare']:.1%}，分类没起作用。眼光标注 87 张（符合 {o87['A2']['n_fit']}）上所有量 |z| < 2。")
a(f"- Run 88：同格残余检查（plan 里标明\"跑后补充\"）如实写了分格没控干净——同格里正例的拉开时钟仍更长（AUC {o88['residual_check_M2xC1']['M2']['auc']:.3f}，z {o88['residual_check_M2xC1']['M2']['z']:+.1f}），"
  f"{top['n_pos']}/{o88['sanity']['n_pos']} 个正例挤在两个维度都是最高档的那一格。Run 88 plan.md 的修改时间晚于 results.json 28 秒，就是因为追加了这段；预测表和判定代码 `verdict()` 的门槛逐条对得上。")
a("- 3 个软件切法样本（S-0388 s60m、S-0391 s120m、S-0392 s30m）在原生切法上取\"包含判断时刻的那根\"，那根收盘可能晚于 ZPJ 的判断时刻；只有 3 个，且第一阶段要求在判断点之前结束，影响可以忽略。")
a("")
a("## 对 S-trend 这条线的意义")
a("- 第一阶段（交叉 → 快线减缓）能用的只有\"拉得大、拉得久\"（C1 峰值间距 ÷ ATR、M2 拉开时钟）这两个最简单的量；Run 89 的两阶段鼓包和 Run 101 / 102 的均线对梯子本来就是在这两个量上做的，不受影响。")
a("- 慢线跟随度（M3b）、大 K 集中度（M5）、慢线顺风（M6）只是线索，要用更细的配对（同周期、同均线对、长度精确相同、幅度近邻）才能回答，现在不该进任何规则。")
a("")
a("## 文件")
a("- `run87_copy.py`、`run88_copy.py`（逐字节拷贝）；`repro.py`（样本快照 + 重跑）；`compare.py`；`mutation_probe.py` → `mutation_probe.json`；`v87/`、`v88/` 原输出和 plan 拷贝。`snap88/` 的样本快照与 `snap87/` 逐文件相同（两次只差 7 分钟），已删，`repro.py` 可原样重建。")
(HERE / "REPORT_run107.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
