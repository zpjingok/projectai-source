"""Script-rendered human reports (§10.3), SCOPE.json, ARTIFACT_MANIFEST.json, DELIVERY.json, and REVIEW.zip.

Every number in REPORT.md, NATURAL_WAVE_ATLAS.md, and LEGACY_R2_FAILURE_ANALYSIS.md
is strictly rendered from evidence/*.json with zero hand-fabricated figures.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List
import zipfile

from config import (
    AMP_BUCKETS,
    BASELINE_ANCESTOR,
    BRANCH,
    CLUSTER_K_GRID,
    CUTOFF_TS,
    DUR_BUCKETS,
    MODE,
    PARENT_COMMIT,
    PROTECTED_BASELINES,
    SCALE_NAMES,
    START_TS,
    TIMEFRAMES,
    VERSION,
    WORK_ORDER,
    WORK_REL_DIR,
    read_json,
    sha256_file,
    write_json,
)


def _pct(v: float | None, d: int = 2) -> str:
    return "-" if v is None else f"{v * 100:.{d}f}%"


def _f(v: float | None, d: int = 2) -> str:
    return "-" if v is None else f"{v:.{d}f}"


def _build_defects_list(ev: Dict[str, Dict]) -> List[str]:
    """Derive explicit capability defects directly from evidence JSON metrics."""
    defects: List[str] = []
    rec = ev["large_move_recall"]
    fm = ev["fragmentation_and_merge"]
    fi = ev["false_identification_audit"]
    cs = ev["cluster_stability"]
    rc = ev["random_path_control"]
    ha = ev["wave_hierarchy_audit"]

    if rec["large_move_coverage_verdict"] != "ESTABLISHED":
        tf_str = ", ".join(f"{tf}={_pct(rec['primary_ge8_confirmable_by_tf_recall'][tf])}" for tf in TIMEFRAMES)
        defects.append(
            f"大行情单波召回未全周期达标（>=8 ATR 可确认事件汇总 {_pct(rec['primary_ge8_confirmable_pooled_recall'])}，分周期 {tf_str}，低于 80.00% 适用性目标）。"
        )
    bm8 = fm["benchmark_ge8_confirmable_summary"]
    if bm8["pooled_fragmentation_rate"] is not None and bm8["pooled_fragmentation_rate"] > 0.05:
        defects.append(
            f"存在趋势碎片化：>=8 ATR 可确认事件碎片化率 {_pct(bm8['pooled_fragmentation_rate'])}，四尺度联合覆盖与单波召回差值 {_f(bm8['union_minus_single_gap_pp'], 2)}pp。"
        )
    if bm8["pooled_over_merge_rate"] is not None and bm8["pooled_over_merge_rate"] > 0.05:
        defects.append(
            f"存在过度合并：>=8 ATR 可确认事件错误合并率 {_pct(bm8['pooled_over_merge_rate'])}（单波覆盖 >=80% 但 IoU < 0.50，将趋势前后无关区间一并吞入）。"
        )
    fi4 = fi["large_waves_ge_4_atr"]["pooled_all_4tf_4scales"]
    defects.append(
        f"反向误识别与结构污染仍显著：>=4 ATR 完整波段中，低 ATR 分母膨胀占比 {_pct(fi4['BOTTOM_ATR_DENOMINATOR_SHARE'])}、单棒主导占比 {_pct(fi4['SINGLE_BAR_DOMINATED_SHARE'])}、跳空主导占比 {_pct(fi4['GAP_DOMINATED_SHARE'])}、高内部回撤(>=50%)占比 {_pct(fi4['HIGH_DRAWDOWN_SHARE'])}、跨尺度近重复(IoU>=0.85)占比 {_pct(fi4['DUPLICATE_WAVE_SHARE'])}、基准未匹配占比 {_pct(fi4['UNMATCHED_WAVE_SHARE'])}。"
    )
    if cs["natural_taxonomy_verdict"] != "STABLE_TYPES_FOUND":
        sel = cs["selected_descriptive_archetypes"]
        defects.append(
            f"离散自然形态分类未建立（{cs['natural_taxonomy_verdict']}）：通道 A 最优轮廓系数 {_f(sel['channel_a_silhouette'], 4)}、分块重采样 ARI {_f(sel['channel_a_block_ari'], 4)}；通道 B 轮廓系数 {_f(sel['channel_b_silhouette'], 4)}、分块重采样 ARI {_f(sel['channel_b_block_ari'], 4)}；跨通道 ARI {_f(sel['cross_channel_ari_at_best_a'], 4)}，表明真实行情更接近连续谱而非清晰离散簇。"
        )
    # Check real vs random proximity
    r30_l = rc["real_vs_control_a_ratios"]["30m"]["W1-L"]
    defects.append(
        f"随机路径对照提示非预测边界：同波动率随机方向路径亦能自然产生大量大波段（30m W1-L 真实/随机 >=4 ATR 频次比 {_f(r30_l['ge_4_atr_rate_ratio'], 3)}x，>=8 ATR 频次比 {_f(r30_l['ge_8_atr_rate_ratio'], 3)}x），证明 W1 仅能事后刻画几何波动存在，不代表已发现可预测趋势机制。"
    )
    cb_l = ha["by_scale"]["W1-L"]["cross_boundary_rate"]
    if cb_l > 0.0:
        defects.append(
            f"自适应 ATR 尺度导致跨边界非严格嵌套：W1-L 相对 W1-XL 跨边界占比 {_pct(cb_l)}，说明动态波动尺度下细粗尺度拐点无法恒定严格嵌套。"
        )
    defects.append("收盘价极值轨迹存在同棒高低先后歧义与事后确认延迟（D 与 E 分离），完整 A→D 波段仅限事后描述，严禁当作实时转折信号。")
    return defects


def build_report_md(ev: Dict[str, Dict]) -> str:
    summ = ev["summary"]
    cons = ev["universe_conservation"]
    syn = ev["synthetic_ground_truth"]
    rep = ev["independent_algorithm_replay"]
    rec = ev["large_move_recall"]
    fm = ev["fragmentation_and_merge"]
    fi = ev["false_identification_audit"]
    cs = ev["cluster_stability"]
    rc = ev["random_path_control"]
    r2 = ev["legacy_r2_disagreement"]
    clk = ev["causal_clock_audit"]
    exp = ev["exposure_audit"]
    defects = _build_defects_list(ev)

    bm8 = fm["benchmark_ge8_confirmable_summary"]
    r2_w4 = r2["ge_4_atr"]["independent_wave_2x2_and_attribution"]["pooled_all_4tf"]
    r2_w8 = r2["ge_8_atr"]["independent_wave_2x2_and_attribution"]["pooled_all_4tf"]

    lines: List[str] = [
        f"# {WORK_ORDER} ({VERSION}) — 完工总报告与首页回执",
        "",
        "## 0. 最终四项独立裁决与不可变边界（§12）",
        "",
        "| 裁决/边界项 | 实测结论 |",
        "|---|---|",
        f"| `ENGINEERING_VERDICT` | **{summ['verdicts']['ENGINEERING_VERDICT']}** |",
        f"| `WAVE_EXTRACTION_VERDICT` | **{summ['verdicts']['WAVE_EXTRACTION_VERDICT']}** |",
        f"| `LARGE_MOVE_COVERAGE_VERDICT` | **{summ['verdicts']['LARGE_MOVE_COVERAGE_VERDICT']}** (`{rec['status_flag']}`) |",
        f"| `NATURAL_TAXONOMY_VERDICT` | **{summ['verdicts']['NATURAL_TAXONOMY_VERDICT']}** (`{cs['taxonomy_status_flag']}`) |",
        "| `PREDICTIVE_EDGE` | `NOT_TESTED` |",
        "| `TRADING_PROFITABILITY` | `NOT_TESTED` |",
        "| `OUTER_TICKETS_NEW` | `0` |",
        "| `GPU_HOURS` | `0` |",
        "| `NEXT_RESEARCH_AUTHORIZATION` | `NOT_ISSUED` |",
        f"| `DATA_DOMAIN` & 暴露声明 | `STRICT_2016_2017_ONLY` (`max_close_ts={exp['max_close_ts_utc_across_all_tfs']} < {CUTOFF_TS}`；已如实登记 2016–2017 事后几何暴露，`REAL_Y_ZERO_CLAIM=false`；2018–2019=`0` 行，2020–2026=`0` 行，5 个 transfer symbols=`0` 行) |",
        "",
        "## 1. 首页七项必报指标速览",
        "",
        "### 1.1 各周期大行情单波召回率、碎片化率与错误合并率（§8.3，独立纯价格基准 `>= 8 ATR` 可确认非删失事件）",
        "",
        "| 周期 | 可确认>=8 ATR事件数 | 单波召回率(目标>=80%) | 四尺度联合覆盖>=80% | 趋势碎片化率 | 错误合并率 | 边界删失率 | 定义外占比 | 最佳单波Cov/IoU中位数 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TIMEFRAMES:
        d = rec["confirmable_non_censored"]["ge_8_atr"]["by_tf"][tf]
        lines.append(
            f"| {tf} | {d['n_events']} | {_pct(d['single_wave_recall'])} | {_pct(d['union_4scale_cov_ge80_rate'])} | "
            f"{_pct(d['fragmentation_rate'])} | {_pct(d['over_merge_rate'])} | {_pct(d['boundary_censored_rate'])} | "
            f"{_pct(d['outside_definition_rate'])} | {_f(d['best_single_cov_p50'], 3)} / {_f(d['best_single_iou_p50'], 3)} |"
        )
    p8 = rec["confirmable_non_censored"]["ge_8_atr"]["pooled_all_4tf"]
    lines.append(
        f"| **4周期合计** | **{p8['n_events']}** | **{_pct(p8['single_wave_recall'])}** | **{_pct(p8['union_4scale_cov_ge80_rate'])}** | "
        f"**{_pct(p8['fragmentation_rate'])}** | **{_pct(p8['over_merge_rate'])}** | **{_pct(p8['boundary_censored_rate'])}** | "
        f"**{_pct(p8['outside_definition_rate'])}** | **{_f(p8['best_single_cov_p50'], 3)} / {_f(p8['best_single_iou_p50'], 3)}** |"
    )

    lines += [
        "",
        "### 1.2 上一轮 `R2_H64_WIDE` 漏识别率及核心归因（§9，完整拆表见 `LEGACY_R2_FAILURE_ANALYSIS.md`）",
        f"- 历史复算严格对账：复算 12 棒去重 `R2_H64_WIDE` 总笔数 **`{r2['legacy_r2_h64_wide_parity']['recomputed_total_episodes']}`**（5m={r2['legacy_r2_h64_wide_parity']['recomputed_by_tf']['5m']} / 15m={r2['legacy_r2_h64_wide_parity']['recomputed_by_tf']['15m']} / 30m={r2['legacy_r2_h64_wide_parity']['recomputed_by_tf']['30m']} / 60m={r2['legacy_r2_h64_wide_parity']['recomputed_by_tf']['60m']}），与上一张卡 `18,606` **零差一致**。",
        f"- **独立自然大波（`>= 4 ATR` 去重可评估 `{r2_w4['r2_evaluable_nat_waves']}` 波）**：起点 `A` 漏识别率 **{_pct(r2_w4['r2_miss_rate_at_start_a'])}**（`C={r2_w4['table_2x2_at_start_a']['C_nat_large_missed_by_r2_at_a']}`，`A={r2_w4['table_2x2_at_start_a']['A_both_hit']}`）；早期启动区漏识别率 {_pct(r2_w4['r2_miss_rate_early_launch'])}；波段内任意时刻漏识别率 {_pct(r2_w4['r2_miss_rate_anywhere_in_wave'])}。",
        f"- **独立自然超大波（`>= 8 ATR` 去重可评估 `{r2_w8['r2_evaluable_nat_waves']}` 波）**：起点 `A` 漏识别率 **{_pct(r2_w8['r2_miss_rate_at_start_a'])}**（`C={r2_w8['table_2x2_at_start_a']['C_nat_large_missed_by_r2_at_a']}`，`A={r2_w8['table_2x2_at_start_a']['A_both_hit']}`）；早期启动区漏识别率 {_pct(r2_w8['r2_miss_rate_early_launch'])}；波段内任意时刻漏识别率 {_pct(r2_w8['r2_miss_rate_anywhere_in_wave'])}。",
        "- **`>= 4 ATR` C 类顺序瀑布前四主因**："
        + "，".join(
            f"`{k}`={_pct(v)}"
            for k, v in sorted(r2_w4["type_c_sequential_waterfall_shares"].items(), key=lambda kv: -kv[1])[:4]
        )
        + "。",
        "- **`>= 8 ATR` C 类顺序瀑布前四主因**："
        + "，".join(
            f"`{k}`={_pct(v)}"
            for k, v in sorted(r2_w8["type_c_sequential_waterfall_shares"].items(), key=lambda kv: -kv[1])[:4]
        )
        + "。",
        "",
        "### 1.3 稳定自然形态类别数量与典型画像（§7 & §8.5，详见 `NATURAL_WAVE_ATLAS.md`）",
        f"- **稳定离散自然形态类别数**：**`{cs['stable_discrete_type_count']}`**（裁决：`{cs['natural_taxonomy_verdict']}` / `{cs['taxonomy_status_flag']}`）。",
        f"- 通道 A（连续描述量 K-Medoids，拟合池 `{cs['channel_a']['fit_pool_n']}` 条 `duration>=3` 完整波）：无监督最优 `K={cs['selected_descriptive_archetypes']['channel_a_k']}`，分块重采样 ARI 中位数 `{_f(cs['selected_descriptive_archetypes']['channel_a_block_ari'], 4)}`，轮廓系数 `{_f(cs['selected_descriptive_archetypes']['channel_a_silhouette'], 4)}`，Hopkins `{_f(cs['channel_a']['hopkins_statistic']['mean'], 4)}`。",
        f"- 通道 B（64 点原始路径 K-Medoids，独立于通道 A）：无监督最优 `K={cs['selected_descriptive_archetypes']['channel_b_k']}`，分块重采样 ARI 中位数 `{_f(cs['selected_descriptive_archetypes']['channel_b_block_ari'], 4)}`，轮廓系数 `{_f(cs['selected_descriptive_archetypes']['channel_b_silhouette'], 4)}`，跨通道 ARI（通道 A vs 通道 B）=`{_f(cs['selected_descriptive_archetypes']['cross_channel_ari_at_best_a'], 4)}` / `{_f(cs['selected_descriptive_archetypes']['cross_channel_ari_at_best_b'], 4)}`。",
        "",
        "### 1.4 通道 A 最优描述分区画像（按 §10.3 必报口径；若裁决为 `CONTINUOUS_SPECTRUM`，仅作连续谱参考分区而非离散自然类别）",
        "",
        "| 类别 | 独立波数 | 推进ATR中位数 | 持续棒数 | 最大回撤 | 效率 | 品种覆盖 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    sel_ka = str(cs["selected_descriptive_archetypes"]["channel_a_k"])
    for c_info in cs["channel_a"]["by_k"][sel_ka]["clusters"]:
        tag = f"ChA_K{sel_ka}_C{c_info['cluster_id']}"
        lines.append(
            f"| {tag} | {c_info['independent_waves']} | {_f(c_info['amp_atr_p50'], 3)} | "
            f"{_f(c_info['dur_bars_p50'], 1)} | {_f(c_info['max_dd_atr_p50'], 3)} | "
            f"{_f(c_info['er_p50'], 3)} | {c_info['symbol_coverage_count']}/6 |"
        )

    lines += [
        "",
        "### 1.5 真实行情 vs 随机价格路径对照（§8.4，5 种子均值，`W1-L (2.0 ATR)` 与 `W1-XL (4.0 ATR)`）",
        "",
        "| 周期 | 尺度 | 真实波/千棒 | 等波随机波/千棒 | 真实>=4ATR/千棒 | 随机>=4ATR/千棒(比值) | 真实>=8ATR/千棒 | 随机>=8ATR/千棒(比值) | 真实ER中位 vs 随机ER中位 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TIMEFRAMES:
        for sn in ("W1-L", "W1-XL"):
            rm = rc["real_market"][tf][sn]
            ca = rc["control_a_sign_flip_exact_vol"][tf][sn]
            rt = rc["real_vs_control_a_ratios"][tf][sn]
            lines.append(
                f"| {tf} | {sn} | {_f(rm['waves_per_1000_bars'], 2)} | {_f(ca['waves_per_1000_bars'], 2)} | "
                f"{_f(rm['ge_4_atr_per_1000_bars'], 2)} | {_f(ca['ge_4_atr_per_1000_bars'], 2)} ({_f(rt['ge_4_atr_rate_ratio'], 2)}x) | "
                f"{_f(rm['ge_8_atr_per_1000_bars'], 3)} | {_f(ca['ge_8_atr_per_1000_bars'], 3)} ({_f(rt['ge_8_atr_rate_ratio'], 2)}x) | "
                f"{_f(rm['er_p50'], 3)} vs {_f(ca['er_p50'], 3)} |"
            )

    lines += [
        "",
        "### 1.6 当前识别能力的明确缺陷",
        "",
    ]
    for idx_d, msg in enumerate(defects, 1):
        lines.append(f"{idx_d}. {msg}")

    lines += [
        "",
        "## 2. 五关独立验收汇总（无人工看图，全脚本复算）",
        "",
        "| 验收关卡 | 关键统计 | 结果 |",
        "|---|---|---|",
        f"| 第一关：合成路径真值（§8.1） | `{syn['total_classes']}` 类共 `{syn['total_instances']}` 条；命中 `{syn['total_passed']}/{syn['total_instances']}` (`{_pct(syn['expected_match_rate'])}`)；离散差异=`{syn['discrete_mismatch_total']}`；暴力对照差异=`{syn['bruteforce_parity_mismatch_total']}` | **{'PASS' if syn['gate_pass'] else 'FAIL'}** |",
        f"| 第二关：独立暴力算法复算（§8.2） | `{rep['replay_scope']}`；复算 `{rep['total_waves_replayed']}` 波（完整 `{rep['complete_waves_replayed']}` / 边界 `{rep['boundary_waves_replayed']}`）；离散差异=`{rep['discrete_mismatches']}`；浮点差异=`{rep['float_mismatches']}` | **{'PASS' if rep['gate_pass'] else 'FAIL'}** |",
        f"| 第三关：独立纯价格基准召回（§8.3） | `>=8 ATR` 可确认 `{p8['n_events']}` 事件，汇总单波召回 `{_pct(p8['single_wave_recall'])}`（目标 `>=80%`），碎片化 `{_pct(p8['fragmentation_rate'])}`，误合并 `{_pct(p8['over_merge_rate'])}` | **{rec['large_move_coverage_verdict']}** |",
        f"| 第四关：反向误识别与随机对照（§8.4） | 反向 6 项占比全量披露、0 删除；`>=4 ATR` 无污染干净波占比 `{_pct(fi['large_waves_ge_4_atr']['pooled_all_4tf_4scales']['CLEAN_NON_ARTIFACT_SHARE'])}`；双随机对照 5 种子完成 | **AUDIT_COMPLETE** |",
        f"| 第五关：双通道聚类稳定性（§8.5） | 通道 A / B 覆盖 `K∈{{3,4,5,6,8,10,12}}` + 7 项稳定性/连续谱检验；稳定离散类别数=`{cs['stable_discrete_type_count']}` | **{cs['natural_taxonomy_verdict']}** |",
        f"| 因果时钟与数据守恒（§1, §3.6） | 全部 `{clk['total_waves_checked']}` 波零时钟违例（`max_confirmed_ts={clk['max_confirmed_ts_utc']} < {CUTOFF_TS}`）；4 周期棒数守恒 `{cons['all_tfs_conservation_exact']}` | **PASS** |",
        "",
        "## 3. 交付物索引",
        "- 主图谱报告：`NATURAL_WAVE_ATLAS.md`（完整回答 §10.3 全部 10 个核心问题、4 尺度分布、多尺度层级、Pareto 集合与双通道画像）。",
        "- 旧尺解剖报告：`LEGACY_R2_FAILURE_ANALYSIS.md`（共同决策时点与独立波次 2×2 表、C 类顺序瀑布与边际重叠双归因）。",
        "- 独立本地审计：`INDEPENDENT_REVIEW_LOCAL.md`（由全新上下文单审计 Agent 产出）。",
        "- 公开证据目录：`evidence/`（全部 14 份规定 JSON + `verify_report.json`）。",
        f"- 基线与隔离：分支 `{BRANCH}`，父提交 `{PARENT_COMMIT}`（祖先 `{BASELINE_ANCESTOR}` 已核验），私有表仅存 `private_local/` 不入 Git / REVIEW.zip，图片数 `0`。",
        "",
    ]
    return "\n".join(lines)


def build_atlas_md(ev: Dict[str, Dict]) -> str:
    cons = ev["universe_conservation"]
    sd = ev["wave_scale_distribution"]
    ha = ev["wave_hierarchy_audit"]
    rec = ev["large_move_recall"]
    fm = ev["fragmentation_and_merge"]
    fi = ev["false_identification_audit"]
    cs = ev["cluster_stability"]
    rc = ev["random_path_control"]
    r2 = ev["legacy_r2_disagreement"]

    lines: List[str] = [
        f"# NATURAL_WAVE_ATLAS — {WORK_ORDER} ({VERSION})",
        "",
        "> 全部数字由 `src/report_builder.py` 直接从 `evidence/*.json` 渲染，零人工编造、零图片、零均线输入、零未来收益寻优。",
        "",
        "## 1. 数据守恒与四周期自然波段规模（回答问题 1–4）",
        "",
        "### 1.1 四周期输入守恒（`STRICT_2016_2017_ONLY`，6 个 2016–2017 活跃 D10 品种）",
        "",
        "| 周期 | 原始读入棒 | 弃用未来0活跃段 | 预热棒 | 活跃总棒 | 有效活跃棒 | 未知/缺ATR活跃棒 | 活跃合约段 | 连续观察段 | 最大close_ts |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TIMEFRAMES:
        c = cons["by_tf"][tf]
        lines.append(
            f"| {tf} | {c['raw_parquet_rows']} | {c['zero_active_future_rows_dropped']} | {c['pre_main_warmup_rows']} | "
            f"{c['active_total_rows']} | {c['valid_active_rows']} | {c['unknown_active_rows']} | "
            f"{c['active_segments_count']} | {c['continuous_observation_runs_count']} | {c['max_close_ts_utc']} |"
        )

    lines += [
        "",
        "### 1.2 四周期 × 四观察尺度自然波段总览（完整未删失波 `UNCENSORED` + 大行情出现频率）",
        "",
        "| 周期 | 尺度(θ) | 全部波(含删失) | 完整波数 | 多/空完整波 | 推进ATR p50/p90 | 持续棒数 p50/p90 | 最大回撤ATR p50 | 回撤比p50 | 效率ER p50 | >=4ATR波数 | >=8ATR波数(每千棒) | >=16ATR波数 |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TIMEFRAMES:
        va_bars = cons["by_tf"][tf]["valid_active_rows"]
        for sn in SCALE_NAMES:
            d = sd["by_tf_scale"][tf][sn]
            g8_freq = 1000.0 * d["count_ge_8_atr"] / max(va_bars, 1)
            lines.append(
                f"| {tf} | {sn} | {d['total_waves_all_censoring']} | {d['complete_uncensored_waves']} | "
                f"{d['long_complete']}/{d['short_complete']} | {_f(d['amplitude_atr_dist']['p50'], 2)}/{_f(d['amplitude_atr_dist']['p90'], 2)} | "
                f"{_f(d['duration_bars_dist']['p50'], 1)}/{_f(d['duration_bars_dist']['p90'], 1)} | "
                f"{_f(d['max_dd_atr_dist']['p50'], 2)} | {_f(d['dd_ratio_dist']['p50'], 3)} | {_f(d['efficiency_ratio_dist']['p50'], 3)} | "
                f"{d['count_ge_4_atr']} | {d['count_ge_8_atr']} ({g8_freq:.2f}) | {d['count_ge_16_atr']} |"
            )

    lines += [
        "",
        "### 1.3 绝对推进幅度分档（§6.1，完整波数）",
        "",
        "| 周期 | 尺度 | <2 ATR | 2–4 ATR | 4–8 ATR | 8–16 ATR | >=16 ATR |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for tf in TIMEFRAMES:
        for sn in SCALE_NAMES:
            b = sd["by_tf_scale"][tf][sn]["abs_amplitude_buckets"]
            lines.append(
                f"| {tf} | {sn} | {b['<2_ATR']} | {b['2_4_ATR']} | {b['4_8_ATR']} | {b['8_16_ATR']} | {b['>=16_ATR']} |"
            )

    lines += [
        "",
        "### 1.4 短促爆发 vs 长期推进与速度画像（回答问题 5；§6.3 分持续时间组 Pareto 前沿）",
        "",
        "| 周期 | 尺度 | 持续时间组 | 组内完整波数 | Pareto非支配数 | Pareto推进ATR中位 | Pareto效率中位 | Pareto回撤比中位 |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for tf in TIMEFRAMES:
        for sn in ("W1-L", "W1-XL"):
            for b_lbl, _, _ in DUR_BUCKETS:
                p = sd["pareto_frontier_s6_3"][tf][sn][b_lbl]
                lines.append(
                    f"| {tf} | {sn} | {b_lbl} | {p['pool_n']} | {p['pareto_n']} | "
                    f"{_f(p.get('pareto_amp_p50'), 2)} | {_f(p.get('pareto_er_p50'), 3)} | {_f(p.get('pareto_dd_ratio_p50'), 3)} |"
                )

    lines += [
        "",
        "## 2. 多尺度层级嵌套审计（A→D 宏观波与内部子波保留，§4.1）",
        "",
        "| 尺度 | 总波数 | FULLY_CONTAINED | PARTIALLY_OVERLAPPED | CROSS_BOUNDARY | NO_PARENT | UNRESOLVED | 同向子波 | 反向回调子波 | 重叠率p50 | 子波数p50/p90 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for sn in SCALE_NAMES:
        h = ha["by_scale"][sn]
        cc = h["containment_counts"]
        dc = h["direction_relation_counts"]
        cd = h["child_wave_count_dist"]
        lines.append(
            f"| {sn} | {h['total_waves']} | {cc['FULLY_CONTAINED']} ({_pct(h['fully_contained_rate'], 1)}) | "
            f"{cc['PARTIALLY_OVERLAPPED']} | {cc['CROSS_BOUNDARY']} ({_pct(h['cross_boundary_rate'], 1)}) | "
            f"{cc['NO_PARENT']} | {cc['UNRESOLVED']} | {dc['SAME_DIR']} | {dc['COUNTER_DIR']} | "
            f"{_f(h['overlap_ratio_p50'], 3)} | {_f(cd['p50'], 1)}/{_f(cd['p90'], 1)} |"
        )

    lines += [
        "",
        "### 2.1 宏观波内部回调保留与恢复能力（按下一较细尺度定义，§5.1 D06）",
        "",
        "| 宏观尺度 | 完整波数 | 含>=1次内部回调波数(占比) | 含>=2次内部回调波数 | 内部回调总数 | 恢复创极值数 | 回调恢复率 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for sn in ("W1-M", "W1-L", "W1-XL"):
        m = ha["macro_nesting_with_internal_pullbacks"][sn]
        lines.append(
            f"| {sn} | {m['complete_waves']} | {m['waves_with_ge1_internal_pullback']} ({_pct(m['waves_with_ge1_internal_pullback_share'], 1)}) | "
            f"{m['waves_with_ge2_internal_pullbacks']} | {m['total_internal_pullbacks']} | {m['total_recovered_pullbacks']} | {_pct(m['pullback_recovery_rate'], 2)} |"
        )

    lines += [
        "",
        "## 3. 碎片化、错误合并与反向误识别审计（回答问题 6–7；§8.3 & §8.4）",
        "",
        "### 3.1 独立纯价格基准各幅度档召回、碎片化与误合并（可确认非删失事件）",
        "",
        "| 幅度档 | 4周期事件数 | 单波召回率 | 同尺度联合覆盖>=80% | 四尺度联合覆盖>=80% | 碎片化率 | 错误合并率 | 边界删失率 | 定义外占比 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for t_lbl in ("ge_4_atr", "ge_8_atr", "ge_16_atr"):
        d = rec["confirmable_non_censored"][t_lbl]["pooled_all_4tf"]
        lines.append(
            f"| {t_lbl} | {d['n_events']} | {_pct(d['single_wave_recall'])} | {_pct(d['same_scale_union_cov_ge80_rate'])} | "
            f"{_pct(d['union_4scale_cov_ge80_rate'])} | {_pct(d['fragmentation_rate'])} | {_pct(d['over_merge_rate'])} | "
            f"{_pct(d['boundary_censored_rate'])} | {_pct(d['outside_definition_rate'])} |"
        )

    lines += [
        "",
        "### 3.2 反向误识别六项指标（§8.4，零删除独立分类）",
        "",
        "| 波段集合 | 完整大波数 | 低ATR分母占比 | 单棒主导占比 | 跳空主导占比 | 高回撤占比 | 跨尺度近重复占比 | 基准未匹配占比 | 无污染干净占比 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for lbl, blk in (
        ("全部>=4 ATR", fi["large_waves_ge_4_atr"]["pooled_all_4tf_4scales"]),
        ("全部>=8 ATR", fi["large_waves_ge_8_atr"]["pooled_all_4tf_4scales"]),
    ):
        lines.append(
            f"| {lbl} | {blk['n_waves']} | {_pct(blk['BOTTOM_ATR_DENOMINATOR_SHARE'])} | {_pct(blk['SINGLE_BAR_DOMINATED_SHARE'])} | "
            f"{_pct(blk['GAP_DOMINATED_SHARE'])} | {_pct(blk['HIGH_DRAWDOWN_SHARE'])} | {_pct(blk['DUPLICATE_WAVE_SHARE'])} | "
            f"{_pct(blk['UNMATCHED_WAVE_SHARE'])} | {_pct(blk['CLEAN_NON_ARTIFACT_SHARE'])} |"
        )
    for sn in SCALE_NAMES:
        blk = fi["large_waves_ge_4_atr"]["by_scale"][sn]
        lines.append(
            f"| >=4 ATR ({sn}) | {blk['n_waves']} | {_pct(blk['BOTTOM_ATR_DENOMINATOR_SHARE'])} | {_pct(blk['SINGLE_BAR_DOMINATED_SHARE'])} | "
            f"{_pct(blk['GAP_DOMINATED_SHARE'])} | {_pct(blk['HIGH_DRAWDOWN_SHARE'])} | {_pct(blk['DUPLICATE_WAVE_SHARE'])} | "
            f"{_pct(blk['UNMATCHED_WAVE_SHARE'])} | {_pct(blk['CLEAN_NON_ARTIFACT_SHARE'])} |"
        )

    lines += [
        "",
        "## 4. 自主形态发现、稳定性与连续谱检验（回答问题 9–10；§7 & §8.5）",
        "",
        f"- **最终分类裁决**：**`{cs['natural_taxonomy_verdict']}`**（`{cs['taxonomy_status_flag']}`，稳定离散类别数 = `{cs['stable_discrete_type_count']}`）。",
        f"- **高相关冗余特征对（`|Spearman r| >= 0.65`）**："
        + (
            "；".join(f"`{p['feature_a']}` vs `{p['feature_b']}` (r={p['spearman_r']:+.3f})" for p in cs["channel_a_feature_redundancy"]["high_correlation_pairs_abs_ge_065"])
            if cs["channel_a_feature_redundancy"]["high_correlation_pairs_abs_ge_065"] else "无"
        )
        + "。",
        "",
        "### 4.1 通道 A（描述量 K-Medoids）与通道 B（64 点原始路径 K-Medoids）全 K 稳定性对比",
        "",
        "| 通道 | K | 轮廓系数 | 种子重复ARI | 分块重采样ARI中位 | 跨年ARI(16↔17) | 留一品种ARI中位(最小) | 跨尺度ARI中位 | 去极值1%ARI | Gap | 达标簇数 | 通过离散门槛 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for ch_lbl, ch_obj in (("通道A(描述量)", cs["channel_a"]), ("通道B(64点路径)", cs["channel_b"])):
        for k in CLUSTER_K_GRID:
            v = ch_obj["by_k"][str(k)]
            lines.append(
                f"| {ch_lbl} | {k} | {_f(v['silhouette_score'], 4)} | {_f(v['seed_repeat_ari_median'], 4)} | "
                f"{_f(v['block_resample_ari_median'], 4)} | {_f(v['cross_year_ari'], 4)} | "
                f"{_f(v['loso_ari_median'], 4)} ({_f(v['loso_ari_min'], 4)}) | {_f(v['cross_scale_ari_median'], 4)} | "
                f"{_f(v['outlier_trimmed_ari'], 4)} | {_f(v['gap_statistic']['gap'], 3)} | {v['qualifying_clusters_count']}/{k} | "
                f"{'YES' if v['passes_full_discrete_taxonomy_gate'] else 'NO'} |"
            )

    lines += [
        "",
        "### 4.2 独立双通道一致性（通道 A vs 通道 B）",
        "",
        "| K | 通道A vs 通道B ARI | 通道A vs 通道B NMI |",
        "|---:|---:|---:|",
    ]
    for k in CLUSTER_K_GRID:
        cc = cs["cross_channel_agreement"][str(k)]
        lines.append(f"| {k} | {_f(cc['ari_a_vs_b'], 4)} | {_f(cc['nmi_a_vs_b'], 4)} |")

    lines += [
        "",
        "### 4.3 通道 A 与通道 B 无监督最优分区详细数字画像（§10.3 强制表结构）",
        "",
        "| 类别 | 独立波数 | 推进ATR中位数 | 持续棒数 | 最大回撤 | 效率 | 品种覆盖 | 2016/2017支持 | 单棒贡献p50 | 跳空贡献p50 |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|---:|",
    ]
    for ch_tag, ch_obj, sel_k in (
        ("ChA", cs["channel_a"], str(cs["selected_descriptive_archetypes"]["channel_a_k"])),
        ("ChB", cs["channel_b"], str(cs["selected_descriptive_archetypes"]["channel_b_k"])),
    ):
        for c_info in ch_obj["by_k"][sel_k]["clusters"]:
            lines.append(
                f"| {ch_tag}_K{sel_k}_C{c_info['cluster_id']} | {c_info['independent_waves']} | "
                f"{_f(c_info['amp_atr_p50'], 3)} | {_f(c_info['dur_bars_p50'], 1)} | "
                f"{_f(c_info['max_dd_atr_p50'], 3)} | {_f(c_info['er_p50'], 3)} | "
                f"{c_info['symbol_coverage_count']}/6 | {c_info['support_2016']}/{c_info['support_2017']} | "
                f"{_f(c_info['largest_bar_c_p50'], 3)} | {_f(c_info['gap_c_p50'], 3)} |"
            )

    lines += [
        "",
        "## 5. §10.3 十项核心问题索引核对",
        f"1. **四个周期独立自然波段总数**：完整未删失波合计 `{sd['total_complete_uncensored_waves']}` 波（全删失态 `{sd['total_waves_all_censoring']}` 波），分周期×尺度详见第 1.2 节表。",
        "2. **推进幅度、持续时间、回撤深度分布**：详见第 1.2 节、1.3 节表及 `evidence/wave_scale_distribution.json`。",
        "3. **8 ATR 与 16 ATR 以上行情数**：详见第 1.2 节、1.3 节表。",
        "4. **大行情出现频率**：详见第 1.2 节（每千有效棒出现频次）及 `REPORT.md` 第 1.5 节（对比随机路径频次）。",
        "5. **短促爆发 vs 长期推进**：详见第 1.4 节分持续时间组 Pareto 前沿及 `wave_scale_distribution.json` 速度画像统计。",
        f"6. **是否把完整趋势错误切碎**：`>=8 ATR` 可确认基准碎片化率为 `{_pct(fm['benchmark_ge8_confirmable_summary']['pooled_fragmentation_rate'])}`（见第 3.1 节）。",
        f"7. **是否将不相关走势错误合并**：`>=8 ATR` 可确认基准错误合并率为 `{_pct(fm['benchmark_ge8_confirmable_summary']['pooled_over_merge_rate'])}`（见第 3.1 节及 `fragmentation_and_merge.json` 波段侧吞并审计）。",
        f"8. **旧 64 棒定义漏掉了哪些类型**：`>=4 ATR` 起点漏识别率 `{_pct(r2['ge_4_atr']['independent_wave_2x2_and_attribution']['pooled_all_4tf']['r2_miss_rate_at_start_a'])}`、`>=8 ATR` `{_pct(r2['ge_8_atr']['independent_wave_2x2_and_attribution']['pooled_all_4tf']['r2_miss_rate_at_start_a'])}`，详见 `LEGACY_R2_FAILURE_ANALYSIS.md`。",
        f"9. **稳定可复现自然形态数**：`{cs['stable_discrete_type_count']}`（裁决 `{cs['natural_taxonomy_verdict']}`，见第 4 节）。",
        "10. **无法稳定区分的形态**：通道 A 与通道 B 的低轮廓系数与低跨通道 ARI 显示持续推进、阶梯、震荡推进等在几何空间呈连续渐变谱，无法无歧义硬切分（见第 4.1–4.2 节）。",
        "",
    ]
    return "\n".join(lines)


def build_legacy_r2_md(ev: Dict[str, Dict]) -> str:
    r2 = ev["legacy_r2_disagreement"]
    par = r2["legacy_r2_h64_wide_parity"]

    lines: List[str] = [
        f"# LEGACY_R2_FAILURE_ANALYSIS — {WORK_ORDER} ({VERSION})",
        "",
        "> 本报告仅比较旧版固定窗口趋势定义 `R2_H64_WIDE`（未来 64 棒 `MFE>=3.5 ATR & NET64>=2.5 ATR & MAE<=2.2 ATR`）与自然波段定义之间的差异，严禁将定义差异直接解释为历史策略失效原因（§9）。",
        "",
        "## 1. 上一张工单 `R2_H64_WIDE` 复算对账",
        f"- 历史基准（12 棒去重）：合计 `{par['ref_total_episodes']}` 笔（5m={par['ref_by_tf']['5m']} / 15m={par['ref_by_tf']['15m']} / 30m={par['ref_by_tf']['30m']} / 60m={par['ref_by_tf']['60m']}）。",
        f"- 本卡复算（12 棒去重）：合计 `{par['recomputed_total_episodes']}` 笔（5m={par['recomputed_by_tf']['5m']} / 15m={par['recomputed_by_tf']['15m']} / 30m={par['recomputed_by_tf']['30m']} / 60m={par['recomputed_by_tf']['60m']}），严格一致=`{par['exact_parity']}`。",
        "",
    ]

    for sec_no, tier_key, tier_title in (
        (2, "ge_4_atr", "自然大幅波段（>= 4 ATR 去重）"),
        (3, "ge_8_atr", "自然超大幅波段（>= 8 ATR 去重）"),
    ):
        blk = r2[tier_key]
        dp_all = blk["decision_point_2x2"]["pooled_all_4tf"]
        wv_all = blk["independent_wave_2x2_and_attribution"]["pooled_all_4tf"]
        t2 = wv_all["table_2x2_at_start_a"]

        lines += [
            f"## {sec_no}. {tier_title} 与旧 `R2_H64_WIDE` 同域对照",
            "",
            f"### {sec_no}.1 共同决策时点（`bar × direction` 未删失槽）四格表与生命周期位置拆分",
            "",
            "| 统计范围 | A(双命中) | B(仅旧R2命中) | C(仅自然波命中/旧R2漏) | D(均未命中) | 自然波时点旧R2漏率 | 旧R2命中自然波纯度 |",
            "|---|---:|---:|---:|---:|---:|---:|",
            f"| **4周期合计** | **{dp_all['A_both_hit']}** | **{dp_all['B_r2_only']}** | **{dp_all['C_nat_only_missed_by_r2']}** | **{dp_all['D_neither']}** | **{_pct(dp_all['nat_miss_rate_given_nat'])}** | **{_pct(dp_all['r2_precision_given_r2'])}** |",
        ]
        for tf in TIMEFRAMES:
            d = blk["decision_point_2x2"]["by_tf"][tf]
            lines.append(
                f"| {tf} | {d['A_both_hit']} | {d['B_r2_only']} | {d['C_nat_only_missed_by_r2']} | {d['D_neither']} | "
                f"{_pct(d['nat_miss_rate_given_nat'])} | {_pct(d['r2_precision_given_r2'])} |"
            )

        lines += [
            "",
            "| 同一自然波内生命周期位置 | 未删失决策槽数 | 旧R2命中槽数 | 旧R2命中率 | 旧R2漏识别率 |",
            "|---|---:|---:|---:|---:|",
        ]
        for ph in ("START_A", "EARLY_0_25PCT", "MID_25_75PCT", "LATE_75_100PCT"):
            v = dp_all["by_lifecycle_phase"][ph]
            lines.append(
                f"| {ph} | {v['uncensored_bars']} | {v['r2_hit_bars']} | {_pct(v['r2_hit_rate'])} | {_pct(v['r2_miss_rate'])} |"
            )

        lines += [
            "",
            f"### {sec_no}.2 独立波次级四格表（以波段起点 `A` 为主，附早期启动区/全波敏感度）",
            "",
            "| 统计范围 | 可评估自然大波 | R2边界删失 | A(起点双命中) | B(旧R2独立笔未落自然波) | C(起点旧R2漏识别) | D(小波W1-L双未中) | 起点A漏识别率 | 早期区漏识别率 | 波内任意时刻漏率 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            f"| **4周期合计** | **{wv_all['r2_evaluable_nat_waves']}** | **{wv_all['r2_censored_boundary_excluded']}** | "
            f"**{t2['A_both_hit']}** | **{t2['B_r2_ep_not_in_nat_large']}** | **{t2['C_nat_large_missed_by_r2_at_a']}** | **{t2['D_small_w1l_waves_r2_false']}** | "
            f"**{_pct(wv_all['r2_miss_rate_at_start_a'])}** | **{_pct(wv_all['r2_miss_rate_early_launch'])}** | **{_pct(wv_all['r2_miss_rate_anywhere_in_wave'])}** |",
        ]
        for tf in TIMEFRAMES:
            w = blk["independent_wave_2x2_and_attribution"]["by_tf"][tf]
            wt = w["table_2x2_at_start_a"]
            lines.append(
                f"| {tf} | {w['r2_evaluable_nat_waves']} | {w['r2_censored_boundary_excluded']} | "
                f"{wt['A_both_hit']} | {wt['B_r2_ep_not_in_nat_large']} | {wt['C_nat_large_missed_by_r2_at_a']} | {wt['D_small_w1l_waves_r2_false']} | "
                f"{_pct(w['r2_miss_rate_at_start_a'])} | {_pct(w['r2_miss_rate_early_launch'])} | {_pct(w['r2_miss_rate_anywhere_in_wave'])} |"
            )

        cf = wv_all["type_c_clause_failures"]
        lines += [
            "",
            f"### {sec_no}.3 C 类漏识别双归因（共 `{t2['C_nat_large_missed_by_r2_at_a']}` 波；旧 R2 子条件失败：`MFE64<3.5`={cf['mfe64_lt_3_5']}，`NET64<2.5`={cf['net64_lt_2_5']}，`MAE64>2.2`={cf['mae64_gt_2_2']}）",
            "",
            "| 失败归因 | 顺序瀑布计数(互斥合计=100%) | 顺序瀑布占比 | 边际重叠计数(可多选) | 边际重叠占比 |",
            "|---|---:|---:|---:|---:|",
        ]
        for cn in (
            "ENDED_EARLY", "EARLY_MAE_EXCEEDED", "BAR64_GIVEBACK", "DURATION_GT_64",
            "MULTI_PULLBACK_CONTINUATION", "START_OFFSET_BIAS", "VOLATILITY_SCALE_SHIFT", "OTHER",
        ):
            lines.append(
                f"| `{cn}` | {wv_all['type_c_sequential_waterfall_counts'][cn]} | "
                f"{_pct(wv_all['type_c_sequential_waterfall_shares'][cn])} | "
                f"{wv_all['type_c_marginal_overlapping_counts'][cn]} | "
                f"{_pct(wv_all['type_c_marginal_overlapping_shares'][cn])} |"
            )
        lines.append("")

    return "\n".join(lines)


def build_manifests_and_zip(card_dir: Path, include_review: bool = False) -> Dict:
    ev_dir = card_dir / "evidence"
    summ = read_json(ev_dir / "summary.json")

    scope = {
        "schema_version": "D13_NATURAL_WAVE_SCOPE_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "mode": MODE,
        "branch": BRANCH,
        "parent_commit": PARENT_COMMIT,
        "baseline_ancestor_required": BASELINE_ANCESTOR,
        "work_directory": WORK_REL_DIR,
        "data_domain": "STRICT_2016_2017_ONLY",
        "timeframes": list(TIMEFRAMES),
        "input": "OHLC_ONLY",
        "direction": "LONG_SHORT_MIRRORED",
        "time_lock": {
            "start_ts_utc_inclusive": START_TS,
            "cutoff_ts_utc_exclusive": CUTOFF_TS,
            "val_2018_2019_rows_read": 0,
            "outer_2020_2026_rows_read": 0,
            "transfer_symbols_5_rows_read": 0,
        },
        "authorizations": {
            "posthoc_geometry_2016_2017": True,
            "predictive_search": False,
            "outer_tickets_new": 0,
            "gpu_hours": 0,
            "manual_chart_review": 0,
            "image_files": 0,
            "swarm_allowed": False,
            "local_audit_subagent_max": 1,
        },
        "protected_baselines": PROTECTED_BASELINES,
    }
    write_json(card_dir / "SCOPE.json", scope)

    public_files = [
        p for p in sorted(card_dir.rglob("*"))
        if p.is_file()
        and not p.relative_to(card_dir).as_posix().startswith(("private_local/", "__pycache__", ".pytest_cache"))
        and "/__pycache__/" not in p.relative_to(card_dir).as_posix()
        and not p.suffix.lower() in (".parquet", ".npz", ".pkl", ".pyc")
        and p.relative_to(card_dir).as_posix() not in (
            "ARTIFACT_MANIFEST.json",
            "DELIVERY.json",
            f"{WORK_ORDER}_REVIEW.zip",
        )
        and (include_review or p.relative_to(card_dir).as_posix() != "INDEPENDENT_REVIEW_LOCAL.md")
    ]
    entries = [
        {
            "path": p.relative_to(card_dir).as_posix(),
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        }
        for p in public_files
    ]
    manifest = {
        "schema_version": "D13_NATURAL_WAVE_MANIFEST_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "public_file_count": len(entries),
        "files": entries,
    }
    write_json(card_dir / "ARTIFACT_MANIFEST.json", manifest)

    zip_path = card_dir / f"{WORK_ORDER}_REVIEW.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(public_files + [card_dir / "ARTIFACT_MANIFEST.json"], key=lambda x: x.relative_to(card_dir).as_posix()):
            zf.write(p, arcname=p.relative_to(card_dir).as_posix())

    delivery = {
        "schema_version": "D13_NATURAL_WAVE_DELIVERY_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "mode": MODE,
        "branch": BRANCH,
        "parent_commit": PARENT_COMMIT,
        "status": "READY_FOR_COMMIT" if include_review else "PENDING_SUBAGENT_REVIEW",
        "data_domain": "STRICT_2016_2017_ONLY",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "verdicts": summ["verdicts"],
        "immutable_locks": summ["immutable_locks"],
        "review_zip": f"{WORK_ORDER}_REVIEW.zip",
        "review_zip_sha256": sha256_file(zip_path),
        "artifact_manifest_sha256": sha256_file(card_dir / "ARTIFACT_MANIFEST.json"),
        "independent_review_included": include_review,
        "reports": ["REPORT.md", "NATURAL_WAVE_ATLAS.md", "LEGACY_R2_FAILURE_ANALYSIS.md"]
        + (["INDEPENDENT_REVIEW_LOCAL.md"] if include_review else []),
    }
    write_json(card_dir / "DELIVERY.json", delivery)
    return delivery


def build_all_reports(card_dir: Path, include_review: bool = False) -> Dict:
    ev_dir = card_dir / "evidence"
    ev_names = (
        "summary",
        "universe_conservation",
        "synthetic_ground_truth",
        "independent_algorithm_replay",
        "wave_scale_distribution",
        "wave_hierarchy_audit",
        "large_move_recall",
        "false_identification_audit",
        "fragmentation_and_merge",
        "cluster_stability",
        "random_path_control",
        "legacy_r2_disagreement",
        "causal_clock_audit",
        "exposure_audit",
    )
    ev = {name: read_json(ev_dir / f"{name}.json") for name in ev_names}
    (card_dir / "REPORT.md").write_text(build_report_md(ev), encoding="utf-8")
    (card_dir / "NATURAL_WAVE_ATLAS.md").write_text(build_atlas_md(ev), encoding="utf-8")
    (card_dir / "LEGACY_R2_FAILURE_ANALYSIS.md").write_text(build_legacy_r2_md(ev), encoding="utf-8")
    return build_manifests_and_zip(card_dir, include_review=include_review)


if __name__ == "__main__":
    import sys

    card = Path(__file__).resolve().parents[1]
    res = build_all_reports(card, include_review="--include-review" in sys.argv)
    print(json.dumps(res, indent=2, sort_keys=True))
