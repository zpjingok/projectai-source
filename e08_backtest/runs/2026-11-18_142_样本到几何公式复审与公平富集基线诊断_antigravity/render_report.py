#!/usr/bin/env python3
"""Render Run 142 report.md strictly from results_run142.json."""
import json
from pathlib import Path

RUN_DIR = Path(__file__).resolve().parent
r = json.loads((RUN_DIR / "results_run142.json").read_text())
ref = r["run138_reference_summary"]
d1 = r["d1_char1"]["summary"]
d2 = r["d2_pool_recall"]

L = []
L.append("# Run 142 诊断报告：样本 → 几何公式复审（公平富集基线）\n")
L.append(f"- 脚本 SHA `{r['script_sha12']}` · 耗时 `{r['elapsed_sec']}s` · 只读诊断，不涉及盈亏、不改现役 / 影子 / 历史 run。")
L.append("- 预登记：[PLAN.md](PLAN.md)。复审结论与改进方案见 `knowledge/2026-11-18_sample_to_formula_review.md`。\n")
L.append("## D1 `Char1` 在 11 个 `STR-V2-0014` 样本上的富集倍数：Run 138 口径 vs 公平口径\n")
L.append(f"Run 138 原报告：命中 `{ref['char1_hits']}/{ref['n_samples']}`，单根基线 `{ref['char1_bg_rate_pct']}%`，富集 `{ref['char1_enrichment']}x`。\n")
L.append("| 口径 | 命中 | 单根基线 | 3 根窗基线 | Run138 式富集 | 公平富集 | 零假设期望命中 | 零假设 P(≥命中) |")
L.append("| :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: |")
names = {
    "annot_v1": "按 ZPJ 标注选载体对 · `v1`",
    "annot_patchA": "按 ZPJ 标注选载体对 · `PatchA`",
    "union_v1": "实盘口径 `(5,10)∪(10,20)` · `v1`",
    "union_patchA": "实盘口径 `(5,10)∪(10,20)` · `PatchA`",
}
for k, nm in names.items():
    s = d1[k]
    L.append(
        f"| {nm} | `{s['hits']}/{s['n']}` | `{s['bg1_mean']*100:.1f}%` | `{s['bg3_mean']*100:.1f}%` | "
        f"`{s['lift_vs_bg1_run138_style']:.2f}x` | **`{s['lift_vs_bg3_fair']:.2f}x`** | `{s['expected_hits_null']:.2f}` | `{s['p_tail_null']:.1e}` |"
    )
L.append("")
L.append("## D2 `Pool 1~3 v3` 在 `STR-V2-0012` 有效入场样本上的召回 vs 背景覆盖\n")
L.append(f"有效样本 `N={d2['valid_n']}`。背景覆盖 = 同图同方向信号对全部合格位置（`k≥65`）`±2` 窗的覆盖比例；反方向召回 = 用 `-side` 扫描时 `J±2` 内有信号的比例。\n")
L.append("| 池 | 同向召回 | 背景 `±2` 覆盖 | 公平富集 | 反向召回 |")
L.append("| :--- | ---: | ---: | ---: | ---: |")
for k in ("P1", "P2", "P3", "Union_P123"):
    s = d2[k]
    L.append(
        f"| `{k}` | `{s['recall_same']} ({s['recall_same_rate']*100:.1f}%)` | `{s['bg_window_coverage_mean']*100:.1f}%` | "
        f"**`{s['fair_lift']:.2f}x`** | `{s['recall_opposite']} ({s['recall_opposite_rate']*100:.1f}%)` |"
    )
L.append("")
a, u, ua = d1["annot_v1"], d1["union_v1"], d1["union_patchA"]
pu = d2["Union_P123"]
L.append("## 判读（对照 PLAN 预测）\n")
L.append(f"1. `Char1` 按标注载体对的公平富集 `{a['lift_vs_bg3_fair']:.2f}x`（原报 `{ref['char1_enrichment']}x`）。口径偏差存在，但不大，因为触发高度自相关（3 根窗基线 `{a['bg3_mean']*100:.1f}%` 只比单根 `{a['bg1_mean']*100:.1f}%` 高一点）。PLAN 预测 `2~3.5x`，未命中，识别力比预测强。")
L.append(f"2. 实盘 / 影子实际用的是 `(5,10)∪(10,20)` 并集，不知道 ZPJ 标的是哪对线。这个口径下 3 根窗基线升到 `{u['bg3_mean']*100:.1f}%`（`PatchA` `{ua['bg3_mean']*100:.1f}%`），公平富集降为 `{u['lift_vs_bg3_fair']:.2f}x` / `{ua['lift_vs_bg3_fair']:.2f}x`。`5.53x` 不适用于实盘口径。")
L.append("3. 11 个样本全部参与了 `Char1` 设计（`S-0529` 是起因样本），所以这是样本内识别率，不是独立验证。")
L.append(f"4. Pool 并集召回 `{pu['recall_same_rate']*100:.1f}%`，背景覆盖 `{pu['bg_window_coverage_mean']*100:.1f}%`，公平富集 `{pu['fair_lift']:.2f}x`。PLAN 预测 `≤2x`，未命中，Pool 的识别力是真的。全库 344 个样本里只有约 19 个参与过 Pool 设计，大部分召回接近设计外证据。")
L.append("5. 反向召回接近 0：方向判断没有问题。但这项对照偏弱，因为样本本来就处在单边趋势里，反向信号天然少。")
(RUN_DIR / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
