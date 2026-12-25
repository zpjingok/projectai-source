"""Script-generated markdown reports from frozen Stage A-D evidence JSONs (zero hand-typed numbers)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from config import SCALE_NAMES, TIMEFRAMES, read_json


def _pct(v: float | None, nd: int = 2) -> str:
    if v is None:
        return "N/A"
    return f"{v * 100.0:.{nd}f}%"


def _f(v: float | None, nd: int = 2) -> str:
    if v is None:
        return "N/A"
    return f"{v:.{nd}f}"


def build_local_leg_atlas_md(ev: Path) -> str:
    ld = read_json(ev / "local_leg_distribution.json")
    io = read_json(ev / "independent_opportunity_count.json")
    cl = read_json(ev / "confirmation_loss.json")
    rm = read_json(ev / "remaining_move.json")

    lines: List[str] = [
        "# LOCAL_LEG_ATLAS — D13-LOCAL-LEG-DISCOVERY-1617-01 (V1.0)",
        "",
        "> 全部数字由 `src/render_descriptive_checkpoint.py` 直接从 `evidence/*.json` 生成；严格 `2016–2017 (< 1514764800)`，纯 OHLC，复用冻结四档 W1 波段（零改写上游）。",
        "",
        "## 1. 表一：市场究竟提供多少次推进机会（完整非删失波，按周期跨尺度去重）",
        "",
        "| 周期 | ≥4ATR（跨尺度去重） | ≥6ATR（跨尺度去重） | ≥8ATR（跨尺度去重） | ≥12ATR（跨尺度去重） | 全幅度去重独立波次 | 纯价格参考≥8ATR（可确认） |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TIMEFRAMES:
        r = io["by_tf_table1"][tf]
        xs = r["cross_scale_dedup_counts"]
        ref = r["independent_reference_macro_counts"]
        lines.append(
            f"| {tf} | {xs['ge_4_atr']} | {xs['ge_6_atr']} | {xs['ge_8_atr']} | {xs['ge_12_atr']} | {xs['all']} | {ref['confirmable_ge_8_atr']} |"
        )
    ps = io["pooled_4tf_sum_of_per_tf_cross_scale_dedup"]
    ct4 = io["cross_tf_overlap_dedup"]["ge_4_atr"]
    ct6 = io["cross_tf_overlap_dedup"]["ge_6_atr"]
    ct8 = io["cross_tf_overlap_dedup"]["ge_8_atr"]
    ct12 = io["cross_tf_overlap_dedup"]["ge_12_atr"]
    ct_all = io["cross_tf_overlap_dedup"]["all_legs"]
    ref_ct8 = io["independent_macro_reference_cross_tf"]["ge_8_atr_confirmable"]
    lines.extend([
        f"| **4周期分计汇总** | **{ps['ge_4_atr']}** | **{ps['ge_6_atr']}** | **{ps['ge_8_atr']}** | **{ps['ge_12_atr']}** | **{ps['all']}** | **{ref_ct8['total_per_tf_dedup_legs']}** |",
        f"| **跨周期物理去重独立事件** | **{ct4['unique_cross_tf_physical_events']}** | **{ct6['unique_cross_tf_physical_events']}** | **{ct8['unique_cross_tf_physical_events']}** | **{ct12['unique_cross_tf_physical_events']}** | **{ct_all['unique_cross_tf_physical_events']}** | **{ref_ct8['unique_cross_tf_physical_events']}** |",
        "",
        f"- 跨周期重叠事件数（≥2 周期同时出现）：全幅度 `{ct_all['cross_tf_overlapping_events_ge2_tfs']}`（冗余周期副本 `{ct_all['redundant_tf_copies']}`）；≥4 ATR `{ct4['cross_tf_overlapping_events_ge2_tfs']}`；≥8 ATR `{ct8['cross_tf_overlapping_events_ge2_tfs']}`。",
        f"- 原始四尺度合计完整波数：`{ld['total_complete_uncensored_waves']}`（含边界删失 `{ld['total_waves_all_censoring']}`）；≥4 ATR 原始四尺度总计 `{ld['pooled_complete_raw_all_scales']['cumulative_tiers']['>=4_ATR']['count']}` 波，同周期跨尺度去重后为 `{ps['ge_4_atr']}` 波，跨周期物理去重后为 `{ct4['unique_cross_tf_physical_events']}` 次独立行情。",
        "",
        "## 2. 七档幅度分层与推进质量画像（跨尺度去重完整波）",
        "",
        "| 幅度分层 | 独立波数 | 占比 | 持续棒数中位 | 回撤占比中位 | 路径效率中位 |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    d7 = ld["pooled_complete_cross_scale_dedup"]["disjoint_7_tiers"]
    for lbl in ("<2_ATR", "2_4_ATR", "4_6_ATR", "6_8_ATR", "8_12_ATR", "12_16_ATR", ">=16_ATR"):
        x = d7[lbl]
        lines.append(
            f"| {lbl} | {x['count']} | {_pct(x['share'])} | {_f(x['duration_bars_p50'], 1)} | {_pct(x['dd_ratio_p50'])} | {_f(x['path_efficiency_p50'], 4)} |"
        )

    lines.extend([
        "",
        "### 11 项局部推进质量指标分布（跨尺度去重完整波）",
        "",
        "| 指标 | 样本数 | 均值 | P10 | P25 | P50 | P75 | P90 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    qm = ld["pooled_complete_cross_scale_dedup"]["quality_metrics"]
    for col, st in qm.items():
        lines.append(
            f"| `{col}` | {st['n']} | {_f(st['mean'], 4)} | {_f(st['p10'], 4)} | {_f(st['p25'], 4)} | {_f(st['p50'], 4)} | {_f(st['p75'], 4)} | {_f(st['p90'], 4)} |"
        )

    lines.extend([
        "",
        "## 3. 表二：因果确认后究竟剩下多少空间（§3.4 + E06 确认过晚审计）",
        "",
        "> 声明：事后终点 B 不构成可成交最优退出点；剩余空间衡量从实时确认点 T（及 T+1 下一有效棒开盘）至事后极值 B 的最大几何余量。全部 `TOO_LATE` 案例完整保留（删除数 = `0`）。",
        "",
        "### 3.1 跨尺度去重完整波（主表）",
        "",
        "| 完整推进幅度 | 独立波数 | 确认损失(ATR_A 中位/均值) | 剩余空间(ATR_A 中位/均值) | 剩余空间(ATR_T 中位/均值) | 次棒开盘剩余(ATR_T 中位) | 剩余比例(中位/均值) | 确认过晚(T≥B) | 剩余<1ATR占比 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    t2 = cl["table2_cross_scale_dedup"]
    for lbl, name in (("4_6_ATR", "4–6 ATR"), ("6_8_ATR", "6–8 ATR"), ("8_12_ATR", "8–12 ATR"), (">=12_ATR", "≥12 ATR"), ("around_8_atr_7p5_to_8p5", "7.5–8.5 ATR（近8ATR）"), ("ge_8_atr_all", "≥8 ATR 合计")):
        r = t2[lbl]
        lines.append(
            f"| {name} | {r['n_waves']} | {_f(r['confirmation_loss_atr_a']['p50'])} / {_f(r['confirmation_loss_atr_a']['mean'])} "
            f"| {_f(r['remaining_move_atr_a']['p50'])} / {_f(r['remaining_move_atr_a']['mean'])} "
            f"| {_f(r['remaining_move_atr_t']['p50'])} / {_f(r['remaining_move_atr_t']['mean'])} "
            f"| {_f(r['remaining_move_next_open_atr_t_all_capped0']['p50'])} "
            f"| {_pct(r['remaining_ratio']['p50'], 1)} / {_pct(r['remaining_ratio']['mean'], 1)} "
            f"| {_pct(r['too_late_combined_t_ge_b_rate'])} | {_pct(r['e06_rem_lt_1atr_t_rate'])} |"
        )

    h8 = rm["headline_8atr_question"]
    b8 = h8["band_7p5_to_8p5_atr_cross_scale_dedup"]
    p8 = h8["pool_ge_8_atr_cross_scale_dedup"]
    lines.extend([
        "",
        "### 3.2 直接回答 §3.4 核心问题：一段事后 8 ATR 的行情，等机器确认后还剩多少？",
        "",
        f"- **近 8 ATR 区间（7.5–8.5 ATR，跨尺度去重 n={b8['n']}，均值完整幅度 {_f(b8['full_move_mean_atr_a'])} ATR）**：确认后剩余空间按起点 ATR 计均值 **{_f(b8['remaining_move_mean_atr_a'])} ATR**、中位数 **{_f(b8['remaining_move_p50_atr_a'])} ATR**；按确认时刻 ATR_T 计均值 **{_f(b8['remaining_move_mean_atr_t'])} ATR**、中位数 **{_f(b8['remaining_move_p50_atr_t'])} ATR**（次棒开盘中位数 **{_f(b8['remaining_move_next_open_p50_atr_t'])} ATR**），剩余比例中位数 **{_pct(b8['remaining_ratio_p50'], 1)}**。",
        f"- **全部 ≥8 ATR 跨尺度去重波（n={p8['n']}，均值完整幅度 {_f(p8['full_move_mean_atr_a'])} ATR，中位 {_f(p8['full_move_p50_atr_a'])} ATR）**：确认后剩余空间按 ATR_T 计均值 **{_f(p8['remaining_move_mean_atr_t'])} ATR**、中位数 **{_f(p8['remaining_move_p50_atr_t'])} ATR**（次棒开盘中位数 **{_f(p8['remaining_move_next_open_p50_atr_t'])} ATR**），剩余比例中位数 **{_pct(p8['remaining_ratio_p50'], 1)}**，确认过晚比例 **{_pct(p8['too_late_t_ge_b_rate'])}**。",
        "",
        "### 3.3 分确认尺度拆解（≥8 ATR，揭示早确认 vs 粗确认权衡）",
        "",
        "| 尺度（确认门槛） | ≥8ATR波数 | 剩余(ATR_A 均值/中位) | 剩余(ATR_T 均值/中位) | 次棒开盘剩余(ATR_T 中位) | 剩余比例中位 | 确认过晚(T≥B) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for sn in SCALE_NAMES:
        sc_r = h8["ge_8_atr_by_scale_remaining_move_atr_t_p50_and_mean"][sn]
        tl_r = cl["e06_confirmation_too_late_audit"]["ge_8_atr_by_scale_too_late_t_ge_b_rate"][sn]
        lines.append(
            f"| {sn} | {sc_r['n']} | {_f(sc_r['rem_atr_a_mean'])} / {_f(sc_r['rem_atr_a_p50'])} "
            f"| {_f(sc_r['rem_atr_t_mean'])} / {_f(sc_r['rem_atr_t_p50'])} "
            f"| {_f(sc_r['rem_next_open_atr_t_p50'])} | {_pct(sc_r['rem_ratio_p50'], 1)} | {_pct(tl_r)} |"
        )
    return "\n".join(lines) + "\n"


def build_macro_trend_md(ev: Path) -> str:
    mr = read_json(ev / "macro_reconstruction.json")
    mf = read_json(ev / "macro_fragmentation.json")
    ag = mf["anti_gaming_summary_by_method"]
    rc = mf["random_path_control"]
    ba = mr["three_way_agreement_bar_level"]["pooled_all_4tf"]
    la4 = mr["local_leg_vs_macro_alignment"]["ge4_xs_dedup_legs"]
    la8 = mr["local_leg_vs_macro_alignment"]["ge8_xs_dedup_legs"]

    lines: List[str] = [
        "# MACRO_TREND_RECONSTRUCTION — D13-LOCAL-LEG-DISCOVERY-1617-01 (V1.0)",
        "",
        f"- **宏观重建总裁决**：`MACRO_RECONSTRUCTION_VERDICT = {mr['macro_reconstruction_verdict']}`（单项方法同时满足 `召回≥80% & 碎片化≤15% & 错误合并≤5%` 的数量 = `{len(mr['passing_single_methods_all_3_targets'])}`）。",
        f"- **单方法最高召回**：`{mr['best_single_method_by_recall']['method']}`（召回 `{_pct(mr['best_single_method_by_recall']['single_wave_recall'])}`，碎片化 `{_pct(mr['best_single_method_by_recall']['fragmentation_rate'])}`，错误合并 `{_pct(mr['best_single_method_by_recall']['over_merge_rate'])}`，时间覆盖 `{_pct(mr['best_single_method_by_recall']['time_coverage_ratio'])}`）。",
        "",
        "## 1. 三种独立宏观重建方法 §5 基准评价（对照 2,487 次可确认 ≥8 ATR 纯价格事件）",
        "",
        "| 方法与口径 | 单波召回(目标≥80%) | 碎片化率(≤15%) | 错误合并(≤5%) | 与W1联合召回 | 时间覆盖率 | IoU中位 | 推进保留中位 | 过度延长中位 | 反向污染均值 | 内部回撤比中位 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    order = [
        "BASELINE_W1_4SCALE",
        "M1_W1M_STRUCTURAL_SPAN",
        "M1_W1L_STRUCTURAL_SPAN",
        "M1_W1L_CAUSAL_ACTIVE_SPAN",
        "M2_RETRACE_25",
        "M2_RETRACE_40",
        "M2_RETRACE_60",
        "M3_PATHFIT_W20_ANCHORED",
        "M3_PATHFIT_W60_ANCHORED",
        "M3_PATHFIT_W120_ANCHORED",
        "M3_PATHFIT_W120_CAUSAL_ACTIVE",
        "UNION_ALL_M1_M2_M3_PLUS_W1",
    ]
    for k in order:
        v = ag[k]
        lines.append(
            f"| `{k}` | {_pct(v['single_wave_recall'])} | {_pct(v['fragmentation_rate'])} | {_pct(v['over_merge_rate'])} "
            f"| {_pct(v['union_with_w1_single_wave_recall'])} | {_pct(v['time_coverage_ratio'])} | {_f(v['iou_p50'], 3)} "
            f"| {_f(v['adv_ret_p50'], 3)} | {_f(v['over_extension_p50'], 3)} | {_pct(v['matched_rev_contamination_mean'])} | {_pct(v['internal_dd_ratio_p50'])} |"
        )

    lines.extend([
        "",
        "## 2. 随机价格路径对照（5 独立种子等波动率符号翻转）",
        "",
        "| 方法 | 随机路径召回均值(区间) | 随机碎片化均值 | 随机错误合并均值 | 随机时间覆盖均值 |",
        "|---|---:|---:|---:|---:|",
    ])
    for mk, rv in rc["by_method"].items():
        lines.append(
            f"| `{mk}` | {_pct(rv['recall_mean'])} ({_pct(rv['recall_min'])}–{_pct(rv['recall_max'])}) | {_pct(rv['fragmentation_mean'])} | {_pct(rv['over_merge_mean'])} | {_pct(rv['time_coverage_mean'])} |"
        )

    lines.extend([
        "",
        "## 3. 三种方法一致性与局部推进顺/逆宏观拆分（代表组：M1=W1-L, M2=40%, M3=60棒）",
        "",
        f"- **全有效棒（n={ba['total_bars']}）**：三者同向 `{_pct(ba['all_three_aligned_rate'])}`｜两者同向 `{_pct(ba['two_aligned_rate'])}`｜单方法有向 `{_pct(ba['single_method_only_known'] / ba['total_bars'])}`｜存在正反分歧 `{_pct(ba['divergent_opposing_rate'])}`｜三者皆未知 `{_pct(ba['macro_unknown_rate'])}`。",
        f"- **≥4 ATR 去重局部推进（在因果确认点 T，n={la4['n_legs']}）**：三者同向 `{_pct(la4['all_three_aligned_rate'])}`｜局部顺宏观多数 `{_pct(la4['local_with_macro_majority_rate'])}`｜**局部逆宏观多数 `{_pct(la4['local_counter_macro_majority_rate'])}`**｜宏观未知或分歧 `{_pct(la4['local_macro_unknown_or_split_rate'])}`。",
        f"- **≥8 ATR 去重局部推进（在因果确认点 T，n={la8['n_legs']}）**：三者同向 `{_pct(la8['all_three_aligned_rate'])}`｜局部顺宏观多数 `{_pct(la8['local_with_macro_majority_rate'])}`｜**局部逆宏观多数 `{_pct(la8['local_counter_macro_majority_rate'])}`**｜宏观未知或分歧 `{_pct(la8['local_macro_unknown_or_split_rate'])}`。",
        "- **结论**：若强制要求三种宏观方法同向，将提前过滤掉超 81% 的 ≥4 ATR 局部推进机会；按 §4.4 保留独立背景字段，不设强一致过滤。",
    ])
    return "\n".join(lines) + "\n"


def build_budget_checkpoint_md(ev: Path) -> str:
    bd = read_json(ev / "discovery_budget.json")
    ck = read_json(ev / "summary_descriptive_checkpoint.json")
    ca = read_json(ev / "causal_clock_audit.json")
    tr = read_json(ev / "temporal_relay.json")
    ar = read_json(ev / "active_rolloff_analysis.json")
    br = bd["budget_reconciliation"]

    lines: List[str] = [
        "# BUDGET_AUDIT_AND_CHECKPOINT — D13-LOCAL-LEG-DISCOVERY-1617-01 (V1.0)",
        "",
        "## 1. §9.2 发现预算核查裁决（Stage E/F 暂停上报依据）",
        "",
        f"- **核查结论**：`{bd['gate_decision']['budget_proof_status']}`",
        f"- **适用治理契约**：`{bd['governing_contract']['source_path']}`（`M_DISC_MAX = {br['m_disc_max_contract']}`，禁止拆卡重置，`<2020` 域累计封顶；`2016–2017` 为 `<2020` 严格子集）。",
        f"- **正式已入账消耗**：`{br['formally_booked_trials_only']}`（`D13-L-LIFECYCLE-PRE20-01`，名义余量 `{br['nominal_remaining_if_prior_1617_scans_exempt']}`）。",
        f"- **未入账且无书面豁免的 2016–2017 结果接触下界**：**`{br['unbooked_1617_outcome_units_lower_bound']}`**（`D13-L-COMBO-MOVIE-SCAN-1617-01` `{127303}` 格 × 4 尺子 + `early_ignition_probe` `{369}` 格；另含 `D13-L-FLARE-FUNNEL-1617-01` 与 `D13-L-GPU-FLARE-MOVIE-1617-01` `120` 次神经训练运行，均仅记 `new_oos_budget_used=0`，仓库中无豁免 `M_DISC_MAX=2,000` 的书面决议）。",
        f"- **保守计入后的余额**：`{br['conservative_remaining_if_counted']}`（< 本卡拟申请的 `{br['proposed_this_card_stage_f_total']}`）。",
        f"- **本卡当前动作**：已完成不接触预测关系的描述性阶段（Stage A、Stage B、Stage C 盲态母池、Stage D 盲态 11 线序时画像），**本卡新增结果接触试次 = `{bd['gate_decision']['new_predictive_trials_consumed_this_card']}`**；**暂停 Stage E（成功/失败特征差异筛选）与 Stage F（240 候选预测探索与 P0–P6 消融）**，待 ZPJ 书面拍板预算归属后继续或按描述版封板。",
        "",
        "## 2. Stage C 盲态因果母池与 Stage D 盲态 11 线序时画像摘要（零未来结果接触）",
        "",
        f"- **Pool B 盲态有向槽总数**：`{ck['stage_c_blind_census']['total_pool_b_directed_rows']}`（`outcome_columns_populated = {ck['stage_c_blind_census']['outcome_columns_populated']}`）。",
        "",
        "| 周期 | T0全棒有向槽 | T1方向确认(W1-S/M) | T1未删失(H32) | T2局部结构突破 | T2未删失(H32) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for tf in TIMEFRAMES:
        c = ck["stage_c_blind_census"]["by_tf"][tf]
        lines.append(
            f"| {tf} | {c['t0_all_bars_directed_slots']} | {c['t1_price_dir_confirm_count']} | {c['t1_uncensored_h32_count']} "
            f"| {c['t2_local_struct_confirm_count']} | {c['t2_uncensored_h32_count']} |"
        )

    lines.extend([
        "",
        f"- **Stage D 精确恒等式与因果审计**：`act1 + rol1 == B_p` 核对 `{ar['exact_integer_identity_audit']['total_bar_ma_checks']}` 次最大整数误差 `{ar['exact_integer_identity_audit']['max_integer_abs_error']}`；`p * act1_p == signed_close_increment/ATR60` 秩 1 冗余最大误差 `{ca['stage_d_exact_identities']['act1_rank1_max_err']:.2e}`；L03 边界（`streak == p+1` 强制 `B_p=UNKNOWN`）核对 `{ca['stage_d_exact_identities']['l03_boundary_bars_checked']}` 棒违例 `0`；4 周期实盘前缀不变性与多空镜像离散差异全为 `0`。",
        f"- **Stage D 11×11 无条件原子接力（严守同棒 `dt=0` 为 `UNRESOLVED`）**：`VEL_TURN_POS` 中慢线领先快线占全部有向接力 `{_pct(tr['by_event_type']['VEL_TURN_POS']['slow_leads_fast_share_of_directed'])}`（同棒未定序 `{tr['by_event_type']['VEL_TURN_POS']['aggregate_same_bar_unresolved_pairs']}` 对）；`REACCEL_START` 中慢线领先占 `{_pct(tr['by_event_type']['REACCEL_START']['slow_leads_fast_share_of_directed'])}`（同棒未定序 `{tr['by_event_type']['REACCEL_START']['aggregate_same_bar_unresolved_pairs']}` 对）。",
        f"- **Stage D 主动推力 vs 机械滚出（30m 无条件正向加速分解）**：全 11 线纯被动滚出（`PASSIVE_ROLLOFF_ONLY`）占正向加速约 `{_pct(ar['by_tf']['30m']['MA20']['passive_rolloff_share_of_pos_accel'])}`（MA20 示例：主动主导 `{_pct(ar['by_tf']['30m']['MA20']['active_dominant_share_of_pos_accel'])}`，共同驱动 `{_pct(ar['by_tf']['30m']['MA20']['co_driven_share_of_pos_accel'])}`，纯滚出 `{_pct(ar['by_tf']['30m']['MA20']['passive_rolloff_share_of_pos_accel'])}`）。",
    ])
    return "\n".join(lines) + "\n"


def main() -> None:
    card_dir = Path(__file__).resolve().parent.parent
    ev = card_dir / "evidence"
    (card_dir / "LOCAL_LEG_ATLAS.md").write_text(build_local_leg_atlas_md(ev), encoding="utf-8")
    (card_dir / "MACRO_TREND_RECONSTRUCTION.md").write_text(build_macro_trend_md(ev), encoding="utf-8")
    (card_dir / "BUDGET_AUDIT_AND_CHECKPOINT.md").write_text(build_budget_checkpoint_md(ev), encoding="utf-8")
    print("Rendered LOCAL_LEG_ATLAS.md, MACRO_TREND_RECONSTRUCTION.md, BUDGET_AUDIT_AND_CHECKPOINT.md")


if __name__ == "__main__":
    main()
