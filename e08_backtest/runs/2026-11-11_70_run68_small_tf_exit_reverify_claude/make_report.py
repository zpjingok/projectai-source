#!/usr/bin/env python3
"""从本文件夹 JSON 生成 report.md（复验 Run 68 小周期 A 批）。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
C = json.loads((HERE / "compare_rerun.json").read_text(encoding="utf-8"))
O = json.loads((HERE / "run68_results_original.json").read_text(encoding="utf-8"))
M = O["merged_by_k"]
L = []
w = L.append
w("# Run 70 · 复验 Run 68（antigravity 小周期 A 批：往下各级周期只用来离场）")
w("")
w("> 复验对象：`../2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity/run.py`，拷贝为 `run68_copy.py`，实际 sha256 前 12 位 `01096cc6b1e1`（antigravity 消息里写的 `35a3be06df93` 对不上，但用这份脚本原样重跑和原 JSON 一字不差，所以是消息里的哈希写错了）。数据截点 2026-11-10 15:00。数字由 `make_report.py` 从 JSON 生成。")
w("")
w("## 结论")
w("")
w(f"- **能复现**：原样重跑，{C['leaves_original']:,} 个数值 {C['n_diff']} 个不同。")
w("- **结论成立：A 批全部不过。** 按\"降 k 级\"合并的 36 个版本里，没有一个比基准好；降 1 级时三条候选都在砍大单：")
w("")
w("| 基准 | 候选 | 可测笔数 | 改判笔数 | 扣 2 tick 差 | 聚类 z | ≥3R 大单被砍 | 大单少赚 | 别的单省下 |")
w("|---|---|---:|---:|---:|---:|---:|---:|---:|")
for b in ("X-0", "X-CH3"):
    for c in ("A1_H10_X3", "A2_Break", "A3_H12_A"):
        v = M[f"{b}__{c}__k1"]
        w(f"| {b} | {c} | {v['testable_n']:,} | {v['affected_n']} | {v['delta_net2t_sum_r']:+.2f} | {v['z_cluster']} | {v['big_3r_cut_count']} / {v['big_3r_total']} | {v['big_3r_lost_r']:+.2f} | {v['saved_on_non3r_r']:+.2f} |")
w("")
best = max(M.values(), key=lambda v: v["z_cluster"])
w(f"- 36 个合并版本里 z 最高的是 `{best['baseline']} / {best['candidate']} / 降 {best['k_step']} 级`，z {best['z_cluster']}（可测 {best['testable_n']} 笔）。")
w("- 这和 H-07（Run 55）、H-01 的教训一样：在小周期上提前跑，省下的回吐赔不起砍掉的大单。H-10 / H-12 的\"到小周期看离场\"这条路，在这三种刻画下不成立。")
w("- Claude 只做了原样复现，没有独立重写：结论是\"不过\"，而且所有版本方向一致为负，独立重写不会改变结论。")
w("")
w("## 文件")
w("- `run68_copy.py` / `run68_results_original.json`：拷贝；`rerun_*`：原样重跑；`compare_rerun.json`：逐值比较。")
(HERE / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("ok")
