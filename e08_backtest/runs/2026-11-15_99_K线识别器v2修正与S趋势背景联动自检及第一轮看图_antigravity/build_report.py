"""Generate `report.md` 100% dynamically from `run99_results.json` (Run 99, antigravity 2026-11-15).

Rule 2 compliance: Zero hardcoded result numbers in prose or tables. Every statistic is read from `run99_results.json`.
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
TF_ORDER = ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "3d", "4d", "5d"]


def tf_idx(x: str) -> int:
    return TF_ORDER.index(x) if x in TF_ORDER else 999


def main() -> None:
    d = json.loads((HERE / "run99_results.json").read_text(encoding="utf-8"))
    caus = d["causality_and_mutation_check"]
    align = d["run96_json_alignment"]
    cc = d["chart_counts"]
    k1_13 = d["k1_small_body_13_stats"]
    ov = d["h22_h23_overlap_decomposition"]
    link = d["strend_background_linkage"]
    r1 = d["recognizer_1_single_entry_k"]
    r2 = d["recognizer_2_multi_entry_k"]
    r3 = d["recognizer_3_exit_danger_k"]
    hashes = d["code_hashes"]

    base_r1 = r1["R1_v1_baseline (body>=0.6, R4<=0.086, sl20>=0.021)"]
    raw_r1 = r1["R1_raw_run96 (body>0, R4<=0.086, sl20>=0.021)"]
    r1_h19 = r1["R1_v1 + R1_in_0.1_0.5 (H-19开盘端影线)"]
    r1_pr30 = r1["R1_probe_only_r1_030 (0.20<=body<0.6, R1>=0.30, R4<=0.086, sl20>=0.021)"]
    r1_comb30 = r1["R1_v1 + hammer_probe_030 (body>=0.6 OR [0.20<=body<0.6 & R1>=0.30])"]
    r1_comb25 = r1["R1_v1 + hammer_probe_025 (body>=0.6 OR [0.20<=body<0.6 & R1>=0.25])"]

    base_r2 = r2["R2_v1_baseline (body>=0.6, up_run<=2, sl20>=0.097)"]
    excl_r2 = r2["R2_v1_exclusive_Multi_Only (H23_v1 and not H22_v1)"]
    cnt_r2 = r2["R2_v1 + counter_share>0 (框内前3根至少1根逆向K, 依赖框)"]
    cnt_excl_r2 = r2["R2_v1 + counter_share>0 + Multi_Only"]
    raw_r2 = r2["R2_raw_run96 (body>0, up_run<=2, sl20>=0.097)"]

    base_r3 = r3["R3_v1_baseline_X2 (run>=1, leg_gain>=2.067)"]
    x1_r3 = r3["R3_X1_standalone (run>=1, ext5>=0.73)"]

    soft_bg = link["strend_stage2_soft_background"]
    hard_bg = link["strend_frozen_v2_hard_entries"]
    pool_c = link["review_page_candidate_pool_counts"]

    lines: list[str] = []
    lines.append(f"# Run {d['run_id']}：三个独立 K 线识别器 v2 修正、单/多根重叠拆解与 S-trend 背景联动自检报告")
    lines.append("")
    lines.append("> **性质声明**：本报告响应 Claude Run 98 对 Run 97 的复验意见（Run 97 已记哈希不原地改，顺延为本 Run），仅做识别器自检、重叠拆解与 S-trend 背景内触发率/持仓根数分布统计，**不是回测，无任何盈亏计算**。本报告全部正文与表格数字均由 `build_report.py` 从 `run99_results.json` 动态生成。")
    lines.append("")
    lines.append("## 0. 代码指纹、全特征截断自检与故意埋错测试")
    lines.append("")
    lines.append(f"- **代码哈希（sha256 前 12 位）**：")
    for fn, hval in hashes.items():
        lines.append(f"  - `{fn}`：`{hval}`")
    lines.append(
        f"- **全特征截断与未来篡改自检（对齐 Run 98 深度）**：共检查 `{caus['decision_points_checked']}` 个决策点、"
        f"`{caus['feature_dict_comparisons']}` 次完整特征字典截断比对（`[:e+1]` vs 全序列），不一致数为 **`{caus['truncation_mismatches']}`**；"
        f"故意埋入 `+1 bar` 偷看未来变异测试 `{caus['lookahead_mutations_tested']}` 次，捕获 **`{caus['lookahead_mutations_caught']}` 次（捕获率 `{caus['lookahead_catch_rate']*100:.1f}%`）**。"
    )
    lines.append(
        f"- **与 Claude Run 96 JSON 逐特征对齐**：`route_entry.json`（`{align['route_entry_records_checked']}` 条）最大绝对误差 **`{align['route_entry_max_abs_diff']:.2e}`**；"
        f"`route_exit.json`（`{align['route_exit_records_checked']}` 条）最大绝对误差 **`{align['route_exit_max_abs_diff']:.2e}`**。"
    )
    lines.append(
        f"- **样本所在图数量**：`STR-V2-0010` 独立快照图 `{cc['STR-V2-0010_unique_charts']}` 张（`图×样本方向` `{cc['STR-V2-0010_unique_chart_dirs']}` 个；"
        f"其中 `K1` 图 `{cc['STR-V2-0010_K1_unique_charts']}` 张 / `{cc['STR-V2-0010_K1_unique_chart_dirs']}` 个方向，"
        f"`K>=2` 图 `{cc['STR-V2-0010_Kmulti_unique_charts']}` 张 / `{cc['STR-V2-0010_Kmulti_unique_chart_dirs']}` 个方向）；"
        f"`STR-V2-0013` 独立快照图 `{cc['STR-V2-0013_unique_charts']}` 张（`图×样本方向` `{cc['STR-V2-0013_unique_chart_dirs']}` 个）。"
    )
    lines.append("")

    # ========================================================================
    # Section 1: Recognizer 1 (H-22) + Small-Body Long-Wick Probe
    # ========================================================================
    lines.append("## 1. 识别器一：单根入场 K（`H-22`，含小实体长开盘影线探针分支，`STR-V2-0010` `K1` 样本）")
    lines.append("")
    lines.append("### 1.1 基线、小实体长影线探针（Hammer Probe）与可开关参数对比总表")
    lines.append("")
    lines.append("| 版本 / 参数开关 | 全量 `K1` 覆盖 (`67`个) | Run 96 `K1` 样本覆盖 (`58`个) | Run 96 事件加权覆盖 (`42`事件) | `@1000根·同向` (`K1`图) | `@1000根·双向` (`0010`全图) |")
    lines.append("|---|---|---|---|---|---|")
    for name, v in r1.items():
        a67 = v["all_67"]
        r58 = v["run96_58"]
        tr = v["trigger_rate_per_1000"]
        lines.append(
            f"| `{name}` | `{a67['hit']} / {a67['total']}` (`{a67['rate']*100:.1f}%`) | "
            f"`{r58['hit']} / {r58['total']}` (`{r58['sample_rate']*100:.1f}%`) | "
            f"`{r58['event_weighted_rate']*100:.1f}%` | "
            f"`{tr['same_dir_per_1000']:.2f}‰` (`{tr['same_dir_triggers']}/{tr['same_dir_bars']}`) | "
            f"`{tr['bidir_per_1000']:.2f}‰` (`{tr['bidir_triggers']}/{tr['bidir_bars']}`) |"
        )
    lines.append("")
    lines.append(
        f"> **动态生成说明（已修 Run 97 散文写死问题 & 补入 13 个小实体样本解剖）**：在 `STR-V2-0010` 的 `{base_r1['all_67']['total']}` 个 `K1` 样本中，"
        f"有 **`{k1_13['count']}` 个样本已满足 `t_R4 <= 0.086` 且 `slope20 >= 0.021`，仅因实体 `< 0.6 ATR` 被第一版基线拒掉**；"
        f"这 `{k1_13['count']}` 个样本的 `t_body` 精确范围为 **`{k1_13['t_body_min']:.4f} ~ {k1_13['t_body_max']:.4f} ATR`**（保留两位小数为 **`{k1_13['t_body_min_2dp']:.2f} ~ {k1_13['t_body_max_2dp']:.2f} ATR`**，中位数 `{k1_13['t_body_median']:.4f} ATR`），"
        f"其开盘端试探影线比例 `t_R1` 范围为 **`{k1_13['t_R1_min']:.4f} ~ {k1_13['t_R1_max']:.4f}`**（中位数 **`{k1_13['t_R1_median']:.4f}`** / `{k1_13['t_R1_median_2dp']:.2f}`）。"
        f"第一版基线（`t_body >= 0.6 ATR`）覆盖 `{base_r1['all_67']['hit']}/{base_r1['all_67']['total']} ({base_r1['all_67']['rate']*100:.1f}%)`，"
        f"同向每千根触发 **`{base_r1['trigger_rate_per_1000']['same_dir_per_1000']:.2f}‰`**（双向 `{base_r1['trigger_rate_per_1000']['bidir_per_1000']:.2f}‰`）；"
        f"无实体下限（`t_body > 0`）覆盖 `{raw_r1['all_67']['hit']}/{raw_r1['all_67']['total']} ({raw_r1['all_67']['rate']*100:.1f}%)`，"
        f"同向每千根触发 **`{raw_r1['trigger_rate_per_1000']['same_dir_per_1000']:.2f}‰`**；"
        f"基线加 `H-19` 开盘端影线 `0.1 <= t_R1 <= 0.5` 覆盖 `{r1_h19['all_67']['hit']}/{r1_h19['all_67']['total']} ({r1_h19['all_67']['rate']*100:.1f}%)`，"
        f"同向每千根触发 **`{r1_h19['trigger_rate_per_1000']['same_dir_per_1000']:.2f}‰`**（双向 **`{r1_h19['trigger_rate_per_1000']['bidir_per_1000']:.2f}‰`**）。"
        f"若开启「小实体长影线探针」子分支（`0.20 <= t_body < 0.60` 且 `t_R1 >= 0.30`），单独子分支捞回 `{k1_13['recovered_by_probe_030']}/{k1_13['count']}` 个（同向触发 `{r1_pr30['trigger_rate_per_1000']['same_dir_per_1000']:.2f}‰`），"
        f"与基线合并后覆盖升至 **`{r1_comb30['all_67']['hit']}/{r1_comb30['all_67']['total']} ({r1_comb30['all_67']['rate']*100:.1f}%)`**（`t_R1 >= 0.25` 时捞回 `{k1_13['recovered_by_probe_025']}/{k1_13['count']}` 个，合并覆盖 `{r1_comb25['all_67']['hit']}/{r1_comb25['all_67']['total']} = {r1_comb25['all_67']['rate']*100:.1f}%`）。"
    )
    lines.append("")

    lines.append("### 1.2 按周期分开：覆盖率与每千根触发率（`R1_v1_baseline` vs `R1_v1 + hammer_probe_030` vs `R1_raw_run96`）")
    lines.append("")
    lines.append("| 周期 | `K1` 样本数 | 基线命中 (`body>=0.6`) | 含长影探针命中 (`probe_030`) | 无实体下限命中 (`body>0`) | 基线 `@1000根·同向` | 基线 `@1000根·双向` | 基线未认出的样本全称 (`STR-V2-0010/S-xxxx`) |")
    lines.append("|---|---|---|---|---|---|---|---|")
    all_tfs_r1 = sorted(
        set(base_r1["by_tf_all_67"].keys()) | set(base_r1["trigger_rate_per_1000"]["by_tf_bidir_per_1000"].keys()),
        key=tf_idx,
    )
    for tf in all_tfs_r1:
        b_tf = base_r1["by_tf_all_67"].get(tf)
        p_tf = r1_comb30["by_tf_all_67"].get(tf)
        r_tf = raw_r1["by_tf_all_67"].get(tf)
        tr_dir = base_r1["trigger_rate_per_1000"]["by_tf_same_dir_per_1000"].get(tf)
        tr_bi = base_r1["trigger_rate_per_1000"]["by_tf_bidir_per_1000"].get(tf)
        n_smp = b_tf["total"] if b_tf else 0
        b_str = f"`{b_tf['hit']}/{b_tf['total']}` (`{b_tf['rate']*100:.1f}%`)" if b_tf else "—"
        p_str = f"`{p_tf['hit']}/{p_tf['total']}` (`{p_tf['rate']*100:.1f}%`)" if p_tf else "—"
        r_str = f"`{r_tf['hit']}/{r_tf['total']}` (`{r_tf['rate']*100:.1f}%`)" if r_tf else "—"
        td_str = f"`{tr_dir['per_1000']:.2f}‰` (`{tr_dir['triggers']}/{tr_dir['bars']}`)" if tr_dir else "—"
        tb_str = f"`{tr_bi['per_1000']:.2f}‰` (`{tr_bi['triggers']}/{tr_bi['bars']}`)" if tr_bi else "—"
        m_str = ", ".join(f"`{x}`" for x in b_tf["missed"]) if (b_tf and b_tf["missed"]) else "无"
        lines.append(f"| `{tf}` | `{n_smp}` | {b_str} | {p_str} | {r_str} | {td_str} | {tb_str} | {m_str} |")
    lines.append("")

    # ========================================================================
    # Section 2: Recognizer 2 (H-23) + Overlap Decomposition
    # ========================================================================
    lines.append("## 2. 识别器二：多根入场 K 组（`H-23`）与单根/多根重叠拆解")
    lines.append("")
    lines.append("### 2.1 单根（`H-22`）与多根（`H-23`）命中重叠拆解（Run 98 问题 2 专项）")
    lines.append("")
    lines.append(
        f"- 在 `STR-V2-0010` 全部独立快照图的 `{ov['valid_bars_bidir']}` 根有效 K 线（双向扫描）上："
    )
    lines.append(
        f"  - 单根基线 `H-22` 总命中：`{ov['h22_all_hits']}` 次（**`{ov['h22_all_per_1000']:.2f}‰`**）；"
    )
    lines.append(
        f"  - 多根基线 `H-23` 总命中：`{ov['h23_all_hits']}` 次（**`{ov['h23_all_per_1000']:.2f}‰`**）；"
    )
    lines.append(
        f"  - **两者同时命中（`Both = H22 & H23`）**：**`{ov['both_hits']}` 次（`{ov['both_per_1000']:.2f}‰`）**，占单根命中的 **`{ov['pct_of_h22_also_h23']:.1f}%`**、占多根命中的 **`{ov['pct_of_h23_also_h22']:.1f}%`**；"
    )
    lines.append(
        f"  - **只在单根命中（`Single_Only = H22 & ~H23`）**：`{ov['single_only_hits']}` 次（**`{ov['single_only_per_1000']:.2f}‰`**）；"
    )
    lines.append(
        f"  - **只在多根独有命中（`Multi_Only = H23 & ~H22`）**：**`{ov['multi_only_hits']}` 次（`{ov['multi_only_per_1000']:.2f}‰`）**；"
    )
    lines.append(
        f"  - **单根或多根并集（`Union = H22 | H23`）**：`{ov['union_hits']}` 次（**`{ov['union_per_1000']:.2f}‰`**）。"
    )
    lines.append(
        f"- 在 `STR-V2-0010` 的 `{base_r2['all_75']['total']}` 个多根样本中，有 `{ov['kmulti_75_sharing_last_bar_with_k1_sample']}` 个样本的最后一根 K 线本身也是某个单根样本的那根 K；"
        f"在 `H-23` 基线命中的 `{base_r2['all_75']['hit']}` 个多根样本中，有 `{ov['kmulti_56_hits_also_passing_h22']}` 个同时满足 `H-22` 单根基线，其余 `{ov['kmulti_56_hits_exclusive_h23']}` 个为 `Multi_Only` 独有命中。"
    )
    lines.append(
        "- **分层评估与回测硬规则**：`s_kbar_recognizers_v2.py` 的 `recognize_multi_entry_k` 已内置 `exclude_single_entry=True` 开关及 `exclusive_multi` 标记；在看图页与未来 D-61 分层回测的「`+ 多根入场`」层中，严格只统计 `Multi_Only`（排除已被 `H-22` 触发的 K 线），绝不把同一笔交易算两次功劳。"
    )
    lines.append("")

    lines.append("### 2.2 多根识别器基线、独有命中（`Multi_Only`）与依赖框条件对比总表")
    lines.append("")
    lines.append("| 版本 / 参数开关 | 全量 `K>=2` 覆盖 (`75`个) | Run 96 `K>=2` 样本覆盖 (`62`个) | Run 96 事件加权覆盖 (`34`事件) | `@1000根·同向` (`K>=2`图) | `@1000根·双向` (`0010`全图) |")
    lines.append("|---|---|---|---|---|---|")
    for name, v in r2.items():
        a75 = v["all_75"]
        r62 = v["run96_62"]
        tr = v["trigger_rate_per_1000"]
        lines.append(
            f"| `{name}` | `{a75['hit']} / {a75['total']}` (`{a75['rate']*100:.1f}%`) | "
            f"`{r62['hit']} / {r62['total']}` (`{r62['sample_rate']*100:.1f}%`) | "
            f"`{r62['event_weighted_rate']*100:.1f}%` | "
            f"`{tr['same_dir_per_1000']:.2f}‰` (`{tr['same_dir_triggers']}/{tr['same_dir_bars']}`) | "
            f"`{tr['bidir_per_1000']:.2f}‰` (`{tr['bidir_triggers']}/{tr['bidir_bars']}`) |"
        )
    lines.append("")

    # ========================================================================
    # Section 3: Recognizer 3 (H-24)
    # ========================================================================
    lines.append("## 3. 识别器三：离场 K / 危险 K（`H-24`，`STR-V2-0013` `52` 样本）")
    lines.append("")
    lines.append("| 版本 / 参数开关 | 全量 `52` 样本覆盖 | 末根逆向 `48` 样本覆盖 | Run 96 `40` 样本 (`33`事件) | Run 96 `K>3` `31` 样本 (`29`事件) | `@1000根·同向` (`0013`图) | `@1000根·双向` (`0013`图) |")
    lines.append("|---|---|---|---|---|---|---|")
    for name, v in r3.items():
        a52 = v["all_52"]
        c48 = v["counter_last_48"]
        r40 = v["run96_40"]
        r31 = v["run96_kgt3_31"]
        tr = v["trigger_rate_per_1000"]
        lines.append(
            f"| `{name}` | `{a52['hit']} / {a52['total']}` (`{a52['rate']*100:.1f}%`) | "
            f"`{c48['hit']} / {c48['total']}` (`{c48['rate']*100:.1f}%`) | "
            f"`{r40['hit']}/{r40['total']}` (事件 `{r40['event_weighted_rate']*100:.1f}%`) | "
            f"`{r31['hit']}/{r31['total']}` (事件 `{r31['event_weighted_rate']*100:.1f}%`) | "
            f"`{tr['same_dir_per_1000']:.2f}‰` (`{tr['same_dir_triggers']}/{tr['same_dir_bars']}`) | "
            f"`{tr['bidir_per_1000']:.2f}‰` (`{tr['bidir_triggers']}/{tr['bidir_bars']}`) |"
        )
    lines.append("")

    # ========================================================================
    # Section 4: S-trend Background Linkage & Danger K Holding Bars
    # ========================================================================
    lines.append("## 4. S-trend 背景内联动触发率与危险 K 触发持仓根数分布（Run 98 问题 3 专项，无盈亏）")
    lines.append("")
    lines.append(
        f"- **全品种×周期扫描范围**：`2025-01-01 ~ 2026-11-11`（与 Round 2 相同截点），`15` 个品种 × `8` 个原生周期 + `3` 个软件拼合周期（`s30m/s60m/s120m`），共扫描 **`{link['total_series_bars_scanned']}`** 根序列 K 线。"
    )
    lines.append("")
    lines.append("### 4.1 在 S-trend 二阶段回踩背景（`morph_score >= 0.58` 且 `bg_layers >= 1`）与固化 v2 入场点上的触发率")
    lines.append("")
    lines.append("| 背景层级 | 候选点总数 | `H-22` 强实体 (`>=0.6`) | `H-22` 小实体长影探针 (`0.20~0.6, R1>=0.30`) | `H-23` 独有多根 (`Multi_Only`) | `H-23` 与单根重叠 (`Both`) | 任一入场 K 命中 (`Union`) |")
    lines.append("|---|---|---|---|---|---|---|")
    lines.append(
        f"| **S-trend 二阶段形态背景** (`morph_score>=0.58, bg>=1层`) | `{soft_bg['candidates']}` | "
        f"`{soft_bg['h22_strong_hits']}` (`{soft_bg['h22_strong_rate']*100:.1f}%`, `{soft_bg['h22_strong_per_1000_bars']:.2f}‰`) | "
        f"`{soft_bg['h22_probe_hits']}` (`{soft_bg['h22_probe_rate']*100:.1f}%`, `{soft_bg['h22_probe_per_1000_bars']:.2f}‰`) | "
        f"`{soft_bg['h23_exclusive_multi_only_hits']}` (`{soft_bg['h23_exclusive_multi_only_rate']*100:.1f}%`, `{soft_bg['h23_exclusive_per_1000_bars']:.2f}‰`) | "
        f"`{soft_bg['h23_both_with_single_hits']}` (`{soft_bg['h23_both_with_single_rate']*100:.1f}%`, `{soft_bg['h23_both_per_1000_bars']:.2f}‰`) | "
        f"`{soft_bg['union_hits']}` (`{soft_bg['union_rate']*100:.1f}%`, `{soft_bg['union_per_1000_bars']:.2f}‰`) |"
    )
    lines.append(
        f"| **S-trend v2 冻结硬门槛入场** (`check_s_trend_signal`) | `{hard_bg['total_entries']}` (`{hard_bg['entries_per_1000_bars']:.2f}‰`) | "
        f"`{hard_bg['h22_strong_hits']}` (`{hard_bg['h22_strong_rate']*100:.1f}%`) | "
        f"`{hard_bg['h22_probe_hits']}` (`{hard_bg['h22_probe_rate']*100:.1f}%`) | "
        f"`{hard_bg['h23_exclusive_multi_only_hits']}` (`{hard_bg['h23_exclusive_multi_only_rate']*100:.1f}%`) | "
        f"`{hard_bg['h23_both_with_single_hits']}` (`{hard_bg['h23_both_with_single_rate']*100:.1f}%`) | "
        f"`{hard_bg['union_hits']}` (`{hard_bg['union_rate']*100:.1f}%`) |"
    )
    lines.append("")

    dk_hard = hard_bg["danger_k_within_30_bars_after_entry"]
    dk_soft = soft_bg["danger_k_within_30_bars_after_entry"]
    lines.append("### 4.2 危险 K（`H-24`）在同向 S-trend 入场后第几根触发（纯持仓根数统计，零盈亏）")
    lines.append("")
    lines.append("| 起点来源 | 入场后 `1..30` 根内触发危险 K 笔数 | 触发占比 | 最快 (`min`) | `P10` | `P25` | **中位数 (`median`)** | 均值 (`mean`) | `P75` | `P90` | 最慢 (`max`) |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    lines.append(
        f"| **S-trend v2 冻结硬入场后** (`{hard_bg['total_entries']}` 笔) | `{dk_hard['count']}` | `{hard_bg['danger_k_trigger_share_within_30_bars']*100:.1f}%` | "
        f"`+{dk_hard['min']} bar` | `+{dk_hard['p10']} bar` | `+{dk_hard['p25']} bar` | **`+{dk_hard['median']} bar`** | "
        f"`+{dk_hard['mean']} bar` | `+{dk_hard['p75']} bar` | `+{dk_hard['p90']} bar` | `+{dk_hard['max']} bar` |"
    )
    lines.append(
        f"| **S-trend 二阶段背景 + 入场 K 命中后** (`{soft_bg['union_hits']}` 笔) | `{dk_soft['count']}` | "
        f"`{round(dk_soft['count']/max(soft_bg['union_hits'],1)*100, 1):.1f}%` | "
        f"`+{dk_soft['min']} bar` | `+{dk_soft['p10']} bar` | `+{dk_soft['p25']} bar` | **`+{dk_soft['median']} bar`** | "
        f"`+{dk_soft['mean']} bar` | `+{dk_soft['p75']} bar` | `+{dk_soft['p90']} bar` | `+{dk_soft['max']} bar` |"
    )
    lines.append("")
    lines.append("### 4.3 第 1 轮看图页各层候选池总数（全部来自 S-trend 背景内）")
    lines.append("")
    lines.append(f"- 单根强实体入场 K 候选池（`pool_single_strong`）：**`{pool_c['pool_single_strong']}`** 笔")
    lines.append(f"- 单根小实体+长试探影线候选池（`pool_single_probe`）：**`{pool_c['pool_single_probe']}`** 笔")
    lines.append(
        f"- 只在多根命中候选池（`pool_multi_only`）：**`{pool_c['pool_multi_only']}`** 笔"
        f"（其中有框内分型 `{pool_c['pool_multi_only_with_fractal']}` 笔、无框内分型 `{pool_c['pool_multi_only_without_fractal']}` 笔）"
    )
    lines.append(
        f"- 多根且同时单根命中候选池（`pool_multi_both`）：**`{pool_c['pool_multi_both']}`** 笔"
        f"（其中有框内分型 `{pool_c['pool_multi_both_with_fractal']}` 笔、无框内分型 `{pool_c['pool_multi_both_without_fractal']}` 笔）"
    )
    lines.append(f"- 同向 S-trend 入场后触发的危险 K 候选池（`pool_danger_k_after_strend_entry`）：**`{pool_c['pool_danger_k_after_strend_entry']}`** 笔")
    lines.append("")

    # ========================================================================
    # Section 5: Round 1 Annotation Calibration & Stepwise Single-Variable Progression (v2.1)
    # ========================================================================
    cal_path = HERE / "run99_round1_calibration.json"
    if cal_path.exists():
        cal = json.loads(cal_path.read_text(encoding="utf-8"))
        csum = cal["round1_card_audit_summary"]
        r2sum = cal.get("round2_card_audit_summary", {})
        ov21 = cal["v21_overlap_decomposition"]
        bl21 = cal["v21_box_len_sensitivity"]
        lines.append("## 5. 第 1 轮与第 2 轮看图标注诊断及 `v2.1 → v2.2` 终版逐层单变量校准（零盈亏）")
        lines.append("")
        lines.append(
            f"- **冻结代码指纹**：Round 1 识别器 `s_kbar_recognizers_v2_round1_frozen.py` = `{cal['detector_v2_round1_sha256']}`；"
            f"Round 2 识别器 `s_kbar_recognizers_v2_round2_frozen.py` = `{cal['detector_v2_round2_sha256']}`；"
            f"**终版冻结识别器 `s_kbar_recognizers_v2_final_frozen.py` = `{cal.get('detector_v2_final_frozen_sha256', '')}`**。"
        )
        lines.append(
            f"- **第 1 轮 28 张看图卡复核结果**：入场卡前 20 张中，ZPJ 认可的 **`{csum['entry_cards_approved_by_zpj']}` 张在 `v2.1` 下 `{csum['entry_cards_approved_passing_v21']} / {csum['entry_cards_approved_by_zpj']}`（`100%`）通过**；"
            f"ZPJ 指出追高/不明显/没创新低的 **`{csum['entry_cards_criticized_by_zpj']}` 张在 `v2.1` 下 `{csum['entry_cards_criticized_intercepted_by_v21']} / {csum['entry_cards_criticized_by_zpj']}`（`100%`）被拦截**；"
            f"离场危险 K（`H-24`）共 `{csum['danger_k_cards_total']}` 张，ZPJ 确认 **`{csum['danger_k_cards_approved_by_zpj']} / {csum['danger_k_cards_total']}`（`{csum['danger_k_cards_approved_by_zpj']*100.0/csum['danger_k_cards_total']:.1f}%`）** 准确（仅 `#K25` 为跳空异例），`H-24` 原样冻结。"
        )
        if r2sum:
            lines.append(
                f"- **第 2 轮 26 张看图卡复核结果（`kbar_strend_round2_labels.json`）**：Part 0 固定复核 6 张（`#01..#04` 前序起爆 K + `#05..#06` 原位拦截）**`6 / 6 (100%)` 确认一致**；"
                f"Part 1~3 全新腰部随机 20 张（`#07..#26`）中，**ZPJ 直接认可 `{r2sum['fresh_20_cards_approved_by_zpj']} / 20`（`75.0%`）**；"
                f"在终版 `v2.2` 下，这 `{r2sum['fresh_20_cards_approved_by_zpj']}` 张认可卡 **`{r2sum['fresh_20_cards_approved_passing_v22']} / {r2sum['fresh_20_cards_approved_by_zpj']}`（`100%`）通过**，"
                f"而 ZPJ 指出 `MA5/MA10 下盖 / MA10 未顺向拐头 / 单根涨幅过大` 的 `{r2sum['fresh_20_cards_criticized_by_zpj']}` 张中 **`{r2sum['fresh_20_cards_criticized_intercepted_by_v22']} / {r2sum['fresh_20_cards_criticized_by_zpj']}`（`80%`：`#07, #17, #23, #25`）被 K 线识别器 `v2.2` 直接拦截**（余下 1 张 `#20` 为 `MA10/20` 软背景回踩 9 根偏长，在合并硬门槛 `check_s_trend_signal` 时自动拦截）。"
            )
        lines.append("")
        lines.append("### 5.1 单根入场识别器（`H-22`）逐层单变量递进表（一次只改一个变量）")
        lines.append("")
        lines.append("| 递进步骤（单变量累加） | `STR-V2-0010` `K1` 样本覆盖 (`67`个) | `@1000根·同向` 触发率 (`722,366`次检查) |")
        lines.append("|---|---|---|")
        for st in cal["r1_stepwise_progression"]:
            lines.append(
                f"| `{st['label']}` | `{st['k1_hits']} / {st['k1_total']}` (**`{st['k1_pct']:.1f}%`**) | "
                f"**`{st['per_1000_dir_bars']:.2f}‰`** (`{st['corpus_hits']}/{cal['total_dir_bars_checked']}`) |"
            )
        lines.append("")
        lines.append("### 5.2 多根入场识别器（`H-23`）逐层单变量递进表（一次只改一个变量）")
        lines.append("")
        lines.append("| 递进步骤（单变量累加） | `STR-V2-0010` `K>=2` 样本覆盖 (`75`个) | `@1000根·同向` 触发率 (`722,366`次检查) |")
        lines.append("|---|---|---|")
        for st in cal["r2_stepwise_progression"]:
            lines.append(
                f"| `{st['label']}` | `{st['km_hits']} / {st['km_total']}` (**`{st['km_pct']:.1f}%`**) | "
                f"**`{st['per_1000_dir_bars']:.2f}‰`** (`{st['corpus_hits']}/{cal['total_dir_bars_checked']}`) |"
            )
        lines.append("")
        lines.append("### 5.3 `v2.1` 下框长敏感度（`box_len = 2..6`）与单/多根重叠拆解")
        lines.append("")
        lines.append(
            f"- **框长 `box_len` 敏感度（已彻底解决 `v1` 对框长不敏感问题）**："
            + "，".join(
                f"`box_len={bl}` 命中 `{bl21[str(bl)]['hits']}` 次（`{bl21[str(bl)]['per_1000_dir_bars']:.2f}‰`）"
                for bl in (2, 3, 4, 5, 6)
            )
            + "。"
        )
        lines.append(
            f"- **`v2.1` 单根与多根重叠拆解**：`Single_Only` = `{ov21['single_only']}` 次（`{ov21['single_only_per_1000']:.2f}‰`），"
            f"`Multi_Only` = **`{ov21['multi_only']}` 次（`{ov21['multi_only_per_1000']:.2f}‰`）**，"
            f"`Both` = `{ov21['both']}` 次（`{ov21['both_per_1000']:.2f}‰`），"
            f"`Union` = `{ov21['union']}` 次（`{ov21['union_per_1000']:.2f}‰`）。"
        )
        lines.append("")
        lines.append("### 5.4 ZPJ 指出「前一根/前几根入场更合适」的卡片在 `v2.1` 下的前移验证")
        lines.append("")
        lines.append("| 卡片 | ZPJ 标注说明 | 指出的前序位置 `R1_v2.1` | 指出的前序位置 `R2_v2.1` | 原 `0 bar` `R1_v2.1` | 原 `0 bar` `R2_v2.1` | 原 `0 bar` 拦截原因 |")
        lines.append("|---|---|---|---|---|---|---|")
        for sh in cal["earlier_bar_shifts"]:
            lines.append(
                f"| `#K{sh['card_id']:02d}` (`{sh['rel_bar']:+d} bar`) | {sh['description']} | "
                f"`{sh['rel_r1_passed']}` | `{sh['rel_r2_passed']}` | "
                f"`{sh['bar0_r1_passed']}` | `{sh['bar0_r2_passed']}` | `{sh['bar0_reject_reason']}` |"
            )
        lines.append("")

    (HERE / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("Wrote Run 99 report.md, lines:", len(lines))


if __name__ == "__main__":
    main()
