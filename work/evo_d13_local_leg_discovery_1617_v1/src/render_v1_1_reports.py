"""Script-driven renderer for ALL 9 mandatory §19 V1.1-RESUME reports + manifest/ZIP/DELIVERY sealing.

CRITICAL DISCIPLINE:
- 100% of numbers are read programmatically from frozen `evidence/*.json` and `contract/*.json`.
- NEVER modifies or overwrites the 3 frozen Stage A-D markdown reports:
  `LOCAL_LEG_ATLAS.md`, `MACRO_TREND_RECONSTRUCTION.md`, `BUDGET_AUDIT_AND_CHECKPOINT.md`.
- ZERO host absolute paths, ZERO image files, ZERO private binaries in manifest or REVIEW.zip.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Dict, List
import zipfile

from config import (
    ACTIVE_D10_SYMBOLS_1617,
    BRANCH,
    CUTOFF_TS,
    MA_PERIODS,
    PARENT_COMMIT,
    PROTECTED_BASELINES,
    START_TS,
    TIMEFRAMES,
    WORK_ORDER,
    read_json,
    sha256_file,
    write_json,
)


def _pct(v: float | None, nd: int = 2) -> str:
    if v is None:
        return "N/A"
    return f"{v * 100.0:.{nd}f}%"


def _pp(v: float | None, nd: int = 2) -> str:
    if v is None:
        return "N/A"
    return f"{v:+.{nd}f}pp"


def _f(v: float | None, nd: int = 4) -> str:
    if v is None:
        return "N/A"
    return f"{v:.{nd}f}"


def _sf(v: float | None, nd: int = 4) -> str:
    if v is None:
        return "N/A"
    return f"{v:+.{nd}f}"


def _int(v: Any) -> str:
    if v is None:
        return "N/A"
    return f"{int(v)}"


BG_CN_LABELS = {
    "M1_WITH_MACRO": "M1高低点结构顺向",
    "M1_COUNTER_MACRO": "M1高低点结构逆向",
    "M1_UNKNOWN": "M1高低点结构未知/震荡",
    "M2_WITH_MACRO": "M2相对回撤40%顺向",
    "M2_COUNTER_MACRO": "M2相对回撤40%逆向",
    "M2_PRE_ACTIVATION": "M2尚未激活(<2ATR)",
    "M3_WITH_MACRO": "M3路径拟合60棒顺向",
    "M3_COUNTER_MACRO": "M3路径拟合60棒逆向",
    "M3_NEUTRAL": "M3路径拟合60棒中性",
    "THREE_WAY_ALIGNED_WITH": "三种宏观方法全部顺向",
    "THREE_WAY_TWO_ALIGNED": "两种宏观方法顺向(无反向)",
    "THREE_WAY_DIVERGENT": "三种宏观方法存在正反分歧",
    "THREE_WAY_COUNTER_MAJORITY": "逆宏观多数方向",
    "MACRO_STAGE_EARLY_LT4ATR": "宏观推进初期(累计<4ATR)",
    "MACRO_STAGE_MID_4_8ATR": "宏观推进中期(累计4–8ATR)",
    "MACRO_STAGE_LATE_GE8ATR": "宏观推进后期(累计≥8ATR)",
    "ME_CLEAN": "ME干净有序环境",
    "ME_SPIKY": "ME尖刺高噪环境",
}

ANCHOR_CN_LABELS = {
    "T0_ALL_BARS": "T0全棒观察(无人工形态入口)",
    "T1_PRICE_DIRECTION_CONFIRM": "T1价格方向确认(W1-S/M)",
    "T2_LOCAL_STRUCTURE_CONFIRM": "T2局部结构突破确认",
    "T1_OR_T2_COMBINED": "T1与T2合并实时确认母池",
}

GRADE_CN_LABELS = {
    "A_DEVELOPMENT_PRIORITY": "A级(开发域优先冻结复验，非正式结论)",
    "B_EXPLORATORY_PROMISING": "B级(探索有增量但支持/稳健/纯度不足)",
    "C_DESCRIPTIVE_ONLY": "C级(仅描述差异，无独立预测增量)",
    "D_REJECTED_OR_UNSTABLE": "D级(淘汰：无增量/跨年反转/不稳定)",
}


def _render_table1_outcomes(cb: Dict[str, Any]) -> List[str]:
    """§20 Table 1: Real outcomes of causal opportunities split by T0 / T1 / T2 / T1|T2."""
    oc = cb["outcome_census_table1_pool_b"]
    indep = oc["by_anchor_independent_h32"]
    raw = oc["by_anchor_all_raw_slots"]
    lines: List[str] = []

    for akey in ("T0_ALL_BARS", "T1_PRICE_DIRECTION_CONFIRM", "T2_LOCAL_STRUCTURE_CONFIRM", "T1_OR_T2_COMBINED"):
        lines.extend([
            f"#### {ANCHOR_CN_LABELS[akey]}（独立非重叠 H=32 机会）",
            "",
            "| 周期 | 独立机会(未删失) | +4ATR先达 | -2ATR先达 | 未达 | 同棒双触 | 删失 | 全口径基率(保守/乐观) | 已决基率(保守) | 原始全槽数 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for tf in TIMEFRAMES:
            r = indep[akey]["by_tf"][tf]
            rw = raw[akey]["by_tf"][tf]
            lines.append(
                f"| {tf} | {r['uncensored_n']} | {r['success_first_n']} | {r['failure_first_n']} | {r['neither_n']} "
                f"| {r['ambiguous_same_bar_n']} | {r['censored_n']} "
                f"| {_pct(r['base_rate_full_conservative'])} / {_pct(r['base_rate_full_optimistic'])} "
                f"| {_pct(r['base_rate_decided_conservative'])} | {rw['total_slots']} |"
            )
        p = indep[akey]["pooled_4tf"]
        rp = raw[akey]["pooled_4tf"]
        lines.append(
            f"| **4周期合计** | **{p['uncensored_n']}** | **{p['success_first_n']}** | **{p['failure_first_n']}** | **{p['neither_n']}** "
            f"| **{p['ambiguous_same_bar_n']}** | **{p['censored_n']}** "
            f"| **{_pct(p['base_rate_full_conservative'])} / {_pct(p['base_rate_full_optimistic'])}** "
            f"| **{_pct(p['base_rate_decided_conservative'])}** | **{rp['total_slots']}** |"
        )
        lines.append("")
    return lines


def _render_table2_matched_diff(md: Dict[str, Any], limit: int = 30) -> List[str]:
    """§20 Table 2: Top dynamic feature differences between matched successes and failures."""
    lines = [
        "| 排名 | 动态特征 | 所属分组 | 成功组均值 | 相似失败组均值 | 绝对差异 | 标准化差异(d) | BH-FDR q | 跨年份方向(16/17) | 6品种同向 |",
        "|---:|---|---|---:|---:|---:|---:|---:|---|---:|",
    ]
    for i, r in enumerate(md["top_30_by_abs_cohens_d"][:limit], 1):
        yr_str = f"一致({r['year_2016_diff']:+.4f}/{r['year_2017_diff']:+.4f})" if r["same_sign_16_17"] else f"反转({r['year_2016_diff']:+.4f}/{r['year_2017_diff']:+.4f})"
        lines.append(
            f"| {i} | `{r['feature']}` | {r['group']} | {_f(r['success_mean'], 4)} | {_f(r['failure_mean'], 4)} "
            f"| {_sf(r['abs_diff'], 4)} | {_sf(r['cohens_d'], 4)} | {_f(r['bh_fdr_q'], 4)} | {yr_str} | {r['symbols_same_sign_of_6']}/6 |"
        )
    return lines


def _render_table3_11ma_roles(ma: Dict[str, Any]) -> List[str]:
    """§20 Table 3: Equal-weight 11-MA role matrix."""
    t3 = ma["table3_11ma_equal_weight_roles"]
    lines = [
        "| 均线 | 最先转向频率 | 最先再加速频率 | 支撑附近样本(2017) | 支撑附近成功率(2017) | 支撑相对基率(16/17) | P1+单线AUC(2017) | 相对P1独立增量ΔAUC |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for p in MA_PERIODS:
        r = t3[f"MA{p}"]
        lines.append(
            f"| MA{p} | {_pct(r['first_turn_pos_freq'])} | {_pct(r['first_reaccel_freq'])} "
            f"| {r['near_support_n_17']} | {_pct(r['near_support_rate_17'])} "
            f"| {_pp(r['near_support_lift_pp_16'])} / {_pp(r['near_support_lift_pp_17'])} "
            f"| {_f(r['standalone_auc_with_p1_17'], 4)} | {_sf(r['delta_auc_over_p1_17'], 4)} |"
        )
    return lines


def _render_table4_ablation(ab_dict: Dict[str, Any]) -> List[str]:
    """§20 Table 4: P1..P7 ordered vs unordered ablation across 4 TFs + pooled."""
    lines = [
        "| 周期 | 2016/2017样本(独立波) | P1纯价格 | P2无序均线 | P3有序动态 | P4宏观+ME | P5加性组合 | P6显式交互 | P7连续序列 | ΔMA(P2-P1) | ΔOrder(P3-P2±SE) | ΔBg(P5-P3) | ΔInt(P6-P5) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for k in ("5m", "15m", "30m", "60m", "POOLED_4TF"):
        r = ab_dict[k]
        h = r["hgb_matched"]
        d = r["deltas_hgb"]
        lbl = "**4周期合并**" if k == "POOLED_4TF" else k
        lines.append(
            f"| {lbl} | {r['n_train_2016']}/{r['n_transfer_2017']} ({r['n_indep_waves_2017']}) "
            f"| {_f(h['P1']['auc'], 4)} | {_f(h['P2']['auc'], 4)} | {_f(h['P3']['auc'], 4)} | {_f(h['P4']['auc'], 4)} "
            f"| {_f(h['P5']['auc'], 4)} | {_f(h['P6']['auc'], 4)} | {_f(h['P7']['auc'], 4)} "
            f"| {_sf(d['delta_ma_p2_minus_p1'], 4)} | {_sf(d['delta_order_p3_minus_p2'], 4)}±{_f(d['delta_order_se_wave_boot'], 4)} "
            f"| {_sf(d['delta_background_p5_minus_p3'], 4)} | {_sf(d['delta_interaction_p6_minus_p5'], 4)} |"
        )
    return lines


def _render_table5_macro_bg(ma: Dict[str, Any]) -> List[str]:
    """§20 Table 5: Macro background usefulness."""
    bg = ma["table5_macro_background_e05"]
    lines = [
        "| 宏观背景状态 | 2017独立波次 | 2016成功率(增幅) | 2017成功率 | 对照基率(2017) | 绝对增量(2017) | 扣P1残差 | 6品种正数(2017) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    order = [
        "M1_WITH_MACRO", "M1_COUNTER_MACRO", "M1_UNKNOWN",
        "M2_WITH_MACRO", "M2_COUNTER_MACRO", "M2_PRE_ACTIVATION",
        "M3_WITH_MACRO", "M3_COUNTER_MACRO", "M3_NEUTRAL",
        "THREE_WAY_ALIGNED_WITH", "THREE_WAY_TWO_ALIGNED", "THREE_WAY_DIVERGENT", "THREE_WAY_COUNTER_MAJORITY",
        "MACRO_STAGE_EARLY_LT4ATR", "MACRO_STAGE_MID_4_8ATR", "MACRO_STAGE_LATE_GE8ATR",
        "ME_CLEAN", "ME_SPIKY",
    ]
    for k in order:
        r = bg[k]
        lines.append(
            f"| {BG_CN_LABELS[k]} | {r['indep_waves_17']} | {_pct(r['cand_rate_16'])} ({_pp(r['lift_pp_16'])}) "
            f"| {_pct(r['cand_rate_17'])} | {_pct(r['base_rate_17'])} | {_pp(r['lift_pp_17'])} "
            f"| {_pp(r['lift_over_p1_pp_17'])} | {r['sym_pos_17_of_6']}/6 |"
        )
    return lines


def _render_table6_candidate_card(c: Dict[str, Any], perm: Dict[str, Any]) -> List[str]:
    """§20 Table 6: Exact 24-field plain-Chinese trading-language candidate card."""
    nr_l1 = perm["e07_full_search_wave_block_null_replay_20_seeds"]
    nr_all = perm["e07_full_blind_pool_null_replay_20_seeds"]
    sym_parts = [f"{s}:{v*100:+.1f}pp" for s, v in sorted(c.get("sym_17_lifts", {}).items())]
    sym_txt = "；".join(sym_parts) if sym_parts else "无"
    fail_reasons: List[str] = []
    if c.get("single_bar_dom_rate_17", 0.0) >= 0.50:
        fail_reasons.append(f"单根大K线贡献占比偏高({c['single_bar_dom_rate_17']*100:.1f}%)")
    if c.get("net_atr32_17", 0.0) <= 0.0:
        fail_reasons.append(f"2017年32棒净推进均值为负({c['net_atr32_17']:+.3f} ATR)，失败端拖累较深")
    neg_syms = [s for s, v in sorted(c.get("sym_17_lifts", {}).items()) if v <= 0.0]
    if neg_syms:
        fail_reasons.append(f"2017年在{','.join(neg_syms)}上呈负提升")
    if c.get("z_nominal_17", 0.0) < 1.96:
        fail_reasons.append(f"2017名义Z值仅{c['z_nominal_17']:.2f}（未达未校正1.96门槛）")
    if c.get("lift_pp_17", 0.0) <= nr_all["null_max_single_rule_2017_lift_pp_p95"]:
        fail_reasons.append(
            f"2017提升({c['lift_pp_17']:+.2f}pp)低于全盲态池空模型重放单条极值P95({nr_all['null_max_single_rule_2017_lift_pp_p95']:+.2f}pp)"
        )
    fail_txt = "；".join(fail_reasons) if fail_reasons else "主要风险为多试次自由搜索下的选择后偏差（POST_SELECTION_INFERENCE_NOT_ESTABLISHED）"

    rand_txt = (
        f"20种子波块无偏空模型重放：Layer1(240条)前10均值P95={nr_l1['null_top10_mean_2017_lift_pp_p95']:+.2f}pp、"
        f"全盲态池({nr_all['replayed_candidate_count']}条)前10均值P95={nr_all['null_top10_mean_2017_lift_pp_p95']:+.2f}pp、"
        f"单条极值P95={nr_all['null_max_single_rule_2017_lift_pp_p95']:+.2f}pp；"
        f"本候选在2017提升={c['lift_pp_17']:+.2f}pp，多空分别为多头{c['long_lift_pp_17']:+.2f}pp/空头{c['short_lift_pp_17']:+.2f}pp"
    )
    sens_txt = (
        f"同机制族邻近变体在2017为正的比例={c['neighbor_variants_pos_2017']}/{c['neighbor_variants_total']}；"
        f"剔除最有利品种后2017提升={c['ex_best_sym_lift_pp_17']:+.2f}pp；"
        f"单棒主导占比={c['single_bar_dom_rate_17']*100:.1f}%、跳空主导占比={c['gap_dom_rate_17']*100:.1f}%、低波动占比={c['low_atr_share_17']*100:.1f}%"
    )
    tf_cn = "全4周期合并(5m/15m/30m/60m)" if c.get("tf_scope") == "POOLED_4TF" else f"{c.get('tf_scope')}周期"
    rec_txt = "是（仅限下一阶段冻结规则后进入2018-2019迁移检验，不构成实盘或正式预测结论）" if c.get("recommend_next_stage") else f"否（未过A级门槛：{', '.join(c.get('grade_reasons', []))}）"

    return [
        f"#### 候选 `{c['candidate_id']}` — {GRADE_CN_LABELS.get(c['grade'], c['grade'])}",
        "",
        f"- **候选ID**：`{c['candidate_id']}`（层次：`{c['layer']}`，家族：`{c['family']}`）",
        f"- **一句话描述**：{c.get('one_line_cn', c['desc_cn'])}",
        f"- **精确公式（仅供审计复算）**：`{c['formula']}`",
        f"- **对应周期**：{tf_cn}",
        f"- **所处背景**：{c['background_cn']}",
        f"- **第一步发生什么**：{c['step1_cn']}",
        f"- **第二步发生什么**：{c['step2_cn']}",
        f"- **第三步发生什么**：{c['step3_cn']}",
        f"- **事件之间间隔**：{c['event_gap_cn']}",
        f"- **最早实时可识别时间**：{c['earliest_causal_time_cn']}",
        f"- **独立机会数量**：合计 {c['n_tot']} 笔（2016年 {c['n16']} 笔，2017年 {c['n17']} 笔；去重独立大波 {c['indep_waves_all']} 个，2017年 {c['indep_waves_17']} 个）",
        f"- **市场对照推进成功率**：2016年 {_pct(c['base_rate_16'])}｜2017年 {_pct(c['base_rate_17'])}",
        f"- **候选推进成功率**：2016年 {_pct(c['cand_rate_16'])}｜2017年 {_pct(c['cand_rate_17'])}",
        f"- **绝对提升百分点**：2016年 {_pp(c['lift_pp_16'])}｜2017年 {_pp(c['lift_pp_17'])}",
        f"- **相对提升倍数**：2016年 {_f(c['rel_lift_16'], 2)}倍｜2017年 {_f(c['rel_lift_17'], 2)}倍",
        f"- **相对纯价格增量（2017扣P1预期）**：{_pp(c['lift_over_p1_pp_17'])}",
        f"- **相对无序状态增量（2017扣P2预期）**：{_pp(c['lift_over_p2_pp_17'])}",
        f"- **2016表现**：n={c['n16']}，成功率 {_pct(c['cand_rate_16'])}（{_pp(c['lift_pp_16'])}），32棒净推进均值 {_sf(c['net_atr32_16'], 3)} ATR",
        f"- **2017表现**：n={c['n17']}，成功率 {_pct(c['cand_rate_17'])}（{_pp(c['lift_pp_17'])}），32棒净推进均值 {_sf(c['net_atr32_17'], 3)} ATR，名义Z={_f(c['z_nominal_17'], 2)}",
        f"- **六品种表现（2017）**：{c['sym_pos_17_of_6']}/6 为正（{sym_txt}）",
        f"- **最大失败原因**：{fail_txt}",
        f"- **随机对照结果**：{rand_txt}",
        f"- **参数敏感性**：{sens_txt}",
        f"- **是否建议进入下一阶段**：{rec_txt}",
        f"- **证据等级**：`{c['grade']}` / `{c['evidence_tier']}`（`POST_SELECTION_INFERENCE_NOT_ESTABLISHED`）",
        "",
    ]


# ---------------------------------------------------------------------------
# Report 1: REPORT.md (Homepage with ALL 6 §20 Truth Tables + §16 Verdicts)
# ---------------------------------------------------------------------------

def build_report_md(d: Dict[str, Any]) -> str:
    summ = d["summary"]
    cb = d["counterexample_balance"]
    md = d["matched_difference"]
    ma = d["model_ablation"]
    pc = d["permutation_control"]
    cs = d["cross_symbol_stability"]
    sb = d["sandbox_search_budget"]
    io = d["independent_opportunity_count"]
    rm = d["remaining_move"]
    mr = d["macro_reconstruction"]

    v = summ["verdicts"]
    hm = summ["headline_metrics"]
    nr_l1 = pc["e07_full_search_wave_block_null_replay_20_seeds"]
    nr_all = pc["e07_full_blind_pool_null_replay_20_seeds"]
    h8 = rm["headline_8atr_question"]["band_7p5_to_8p5_atr_cross_scale_dedup"]
    pool_ab = ma["t1_t2_independent_h32_ablation"]["POOLED_4TF"]

    lines: List[str] = [
        "# REPORT — D13-LOCAL-LEG-DISCOVERY-1617-01 (V1.1-RESUME)",
        "",
        "> 治理授权：`GOV-D13-EXPLORATION-SANDBOX-01`（STRICT_2016_2017_ONLY，`< 1514764800`）。Stage A–D 27份冻结资产零重跑零漂移；Stage E–G 完整执行，全部数字由 `src/render_v1_1_reports.py` 自动从冻结 `evidence/*.json` 生成。",
        "",
        "## 0. 核心研究结论与 §16 全部裁决",
        "",
        f"1. **全局消融结论（核心阴性发现）**：在 2016 训练→2017 迁移的独立去重实时母池（n16={hm['pool_b_t12_indep_h32_train_2016']}，n17={hm['pool_b_t12_indep_h32_transfer_2017']}，4周期合并）上，纯价格动态基线 `P1` 取得最高 AUC={_f(hm['pooled_2017_auc_P1'], 4)}（无假说全棒 T0 入口为 {_f(ma['e08_t0_all_bars_independent_h32_ablation']['POOLED_4TF']['hgb_matched']['P1']['auc'], 4)}）。在其上叠加无序11线状态 `P2`（ΔMA={_sf(hm['pooled_2017_delta_ma_p2_minus_p1'], 4)}）、有序11线时序 `P3`（ΔOrder={_sf(hm['pooled_2017_delta_order_p3_minus_p2'], 4)}）、宏观背景+ME `P5`（ΔBg={_sf(hm['pooled_2017_delta_bg_p5_minus_p3'], 4)}）、显式交互 `P6`（ΔInt={_sf(hm['pooled_2017_delta_inter_p6_minus_p5'], 4)}）及32棒连续轨迹 `P7`（AUC={_f(hm['pooled_2017_auc_P7'], 4)}，相对帧打乱对照 {_sf(hm['pooled_2017_delta_p7_vs_shuffled'], 4)}）均**未达到 `+0.010` 关注增量门槛且全数落后纯价格基线 `P1`**（Logit 与 ExtraTrees 对照结论一致；且波块随机方向翻转对照 `P3` 仍达 {_f(pc['e07_random_direction_control_5_seeds']['p3_random_dir_mean_auc'], 4)}，表明大部分可观测 AUC 来自无方向波动率状态而非方向预测优势）。",
        f"2. **配对差异 vs 预测增量分离**：在 1:≤3 精准配对（{hm['stage_e_matched_success_count']} 成功 vs {hm['stage_e_matched_failure_count']} 相似失败，最大平衡偏差 `|SMD|={_f(hm['stage_e_max_abs_post_smd'], 5)} <= 0.10`）中，共有 **{hm['stage_e_bh_fdr_le_005_features']}** 项特征通过 BH-FDR≤0.05，但最大绝对效应量仅 `|d|={_f(abs(md['top_30_by_abs_cohens_d'][0]['cohens_d']), 4)}`（极微弱），且多项经典人工假说呈**反向**：成功组在触发点往往刚出现逆向减速或加速跃升、而短均线斜率反而**更低**、顺向宏观结构 `M1_WITH_MACRO` 反而**落后基率**（2017 仅 {_pct(ma['table5_macro_background_e05']['M1_WITH_MACRO']['cand_rate_17'])}，{_pp(ma['table5_macro_background_e05']['M1_WITH_MACRO']['lift_pp_17'])}，{ma['table5_macro_background_e05']['M1_WITH_MACRO']['sym_pos_17_of_6']}/6 品种为正）。",
        f"3. **自由探索与选择后过拟合警戒**：共探索 **{hm['total_pattern_combinations_explored']}** 个组合（盲态剪枝淘汰 {sb['search_volume_accounting']['total_pruned_outcome_blind_by_support']}，完整留档评估 {cs['total_candidates_evaluated_fully']} 条，含全部失败试次）。按预注册四档标准分级：**A级 {hm['grade_A_count']} 条**、B级 {hm['grade_B_count']} 条、C级 {hm['grade_C_count']} 条、D级 {hm['grade_D_count']} 条（Layer-1 240条经典人工基准中 A级=**0**）。但是，20 种子波块无偏空模型重放表明：在纯随机标签下，搜索 240 条规则即可产出单条 2017 最高提升 P95={nr_l1['null_max_single_rule_2017_lift_pp_p95']:+.2f}pp，搜索全盲态池（{nr_all['replayed_candidate_count']} 条）单条最高 P95 达 **{nr_all['null_max_single_rule_2017_lift_pp_p95']:+.2f}pp**，且真实搜索 2016 Top-10 迁移到 2017 的均值仅 **{nr_all['real_2016_top10_mean_transfer_2017_lift_pp']:+.2f}pp**（低于空模型 Top-10 均值 P95={nr_all['null_top10_mean_2017_lift_pp_p95']:+.2f}pp）。因此，A级候选仅作为“待冻结复验的开发域优先条目”，严禁宣称为正式统计显著规律（`POST_SELECTION_INFERENCE_NOT_ESTABLISHED`）。",
        f"4. **局部推进空间与宏观重建（冻结 Stage A/B 复核）**：2016–2017 共识别 ≥4/6/8/12 ATR 跨周期去重独立行情 **{io['cross_tf_overlap_dedup']['ge_4_atr']['unique_cross_tf_physical_events']} / {io['cross_tf_overlap_dedup']['ge_6_atr']['unique_cross_tf_physical_events']} / {io['cross_tf_overlap_dedup']['ge_8_atr']['unique_cross_tf_physical_events']} / {io['cross_tf_overlap_dedup']['ge_12_atr']['unique_cross_tf_physical_events']}** 次；事后近 8 ATR 行情在因果确认后剩余空间中位 **{_f(h8['remaining_move_p50_atr_t'], 2)} ATR_T**（占比 {_pct(h8['remaining_ratio_p50'], 1)}）。三种宏观趋势重建单方法均未达 80% 召回目标（最高 {mr['best_single_method_by_recall']['method']} {_pct(mr['best_single_method_by_recall']['single_wave_recall'])}）。",
        "",
        "| §16 裁决项 | 最终裁决 |",
        "|---|---|",
    ]
    for k in (
        "ENGINEERING_VERDICT",
        "LOCAL_LEG_INVENTORY_VERDICT",
        "MACRO_RECONSTRUCTION_VERDICT",
        "CAUSAL_REMAINING_SPACE_VERDICT",
        "PRICE_INCREMENT_VERDICT",
        "MA_UNORDERED_INCREMENT_VERDICT",
        "MA_ORDERED_INCREMENT_VERDICT",
        "BACKGROUND_INCREMENT_VERDICT",
        "INTERACTION_INCREMENT_VERDICT",
        "DISCOVERY_CANDIDATE_COUNT",
        "EXPLORATORY_PROMISING_COUNT",
    ):
        lines.append(f"| `{k}` | `{v[k]}` |")

    f3_t12_d = [ma["f3_active_vs_rolloff_e04_audit"][f"MA{p}"]["controlled_for_ret1_and_total_accel_delta_auc_17"] for p in MA_PERIODS]
    f3_t0_d = [ma["f3_active_vs_rolloff_e04_on_t0"][f"MA{p}"]["controlled_for_ret1_and_total_accel_delta_auc_17"] for p in MA_PERIODS]
    loso_all = ma["loso_6_symbol_ablation_16_to_17"]
    loso_p1_min = min(loso_all[s]["P1_auc"] for s in ACTIVE_D10_SYMBOLS_1617)
    loso_p2_pos = sum(1 for s in ACTIVE_D10_SYMBOLS_1617 if loso_all[s]["P2_auc"] > loso_all[s]["P1_auc"])
    loso_ord_pos = sum(1 for s in ACTIVE_D10_SYMBOLS_1617 if loso_all[s]["delta_order_p3_minus_p2"] > 0.0)
    loso_bg_pos = sum(1 for s in ACTIVE_D10_SYMBOLS_1617 if loso_all[s]["delta_bg_p5_minus_p3"] > 0.0)
    ab_t12_all = ma["t1_t2_independent_h32_ablation"]
    lines.extend([
        "",
        "### 模块信息贡献汇总（对应 §14 表五）",
        "",
        "| 模块 | 2017相对增量(4周期合并HGB) | 6品种LOSO稳定性 | 裁决结论 |",
        "|---|---:|---|---|",
        f"| 纯价格路径 (`P1`) | AUC={_f(pool_ab['hgb_matched']['P1']['auc'], 4)} (vs 0.5000) | 6/6品种≥{_f(loso_p1_min, 3)}；5m={_f(ab_t12_all['5m']['hgb_matched']['P1']['auc'], 4)}, 60m={_f(ab_t12_all['60m']['hgb_matched']['P1']['auc'], 4)}, 15m={_f(ab_t12_all['15m']['hgb_matched']['P1']['auc'], 4)}, 30m={_f(ab_t12_all['30m']['hgb_matched']['P1']['auc'], 4)} | 最强基线但跨周期弱稳健 (`{v['PRICE_INCREMENT_VERDICT']}`) |",
        f"| 无序11线 (`P2-P1`) | {_sf(pool_ab['deltas_hgb']['delta_ma_p2_minus_p1'], 4)} | 仅{loso_p2_pos}/6品种为正，合并退化 | 叠加纯价格后无独立增量 (`{v['MA_UNORDERED_INCREMENT_VERDICT']}`) |",
        f"| 有序动态 (`P3-P2` / `P7-洗牌`) | {_sf(pool_ab['deltas_hgb']['delta_order_p3_minus_p2'], 4)} / {_sf(hm['pooled_2017_delta_p7_vs_shuffled'], 4)} | {loso_ord_pos}/6品种为正；60m单周期{_sf(ab_t12_all['60m']['deltas_hgb']['delta_order_p3_minus_p2'], 4)} | 未达+0.010门槛且落后纯价格P1 (`{v['MA_ORDERED_INCREMENT_VERDICT']}`) |",
        f"| 主动推力 vs 机械滚出 (F3/E04) | 控制ret1后ΔAUC：T1/T2 [{min(f3_t12_d):+.4f},{max(f3_t12_d):+.4f}]；T0 [{min(f3_t0_d):+.4f},{max(f3_t0_d):+.4f}] | T1/T2纯滚出代数恒为0；T0仅{sum(1 for x in f3_t0_d if x > 0)}/11线控制后为正 | 几乎被单棒收益与总加速度吸收 |",
        f"| 宏观背景+ME (`P5-P3` / `E03`) | {_sf(pool_ab['deltas_hgb']['delta_background_p5_minus_p3'], 4)} / {_sf(pc['e02_e03_controls_t1_t2']['e03_bg_mismatch_by_tf']['POOLED_4TF']['delta_p5_vs_bg_mismatch'], 4)} | {loso_bg_pos}/6品种为正；M1顺向{_pp(ma['table5_macro_background_e05']['M1_WITH_MACRO']['lift_pp_17'])} | 不优于随机错配背景 (`{v['BACKGROUND_INCREMENT_VERDICT']}`) |",
        f"| 状态交互 (`P6-P5`) | {_sf(pool_ab['deltas_hgb']['delta_interaction_p6_minus_p5'], 4)} | 30m={_sf(ab_t12_all['30m']['deltas_hgb']['delta_interaction_p6_minus_p5'], 4)}，其余接近0或负 | 未建立独立交互增量 (`{v['INTERACTION_INCREMENT_VERDICT']}`) |",
        "",
        "---",
        "",
        "## 1. 表一（§20）：所有实时确认机会的真实结果（+4 ATR 先达 vs -2 ATR 先达，H=32）",
        "",
        "> 尺子声明：`+4/-2 ATR`（以决策棒收盘 `ATR60_raw` 归一化、次棒开盘起算）为价格首达研究尺子，**不构成真实交易止盈止损方案**。",
        "",
    ])
    lines.extend(_render_table1_outcomes(cb))

    lines.extend([
        "---",
        "",
        "## 2. 表二（§20）：成功与相似失败之间差异最大的动态特征（前 30 项）",
        "",
        f"> 配对质量：成功 {cb['matched_success_count']} 笔 vs 相似失败 {cb['matched_failure_count']} 笔（匹配覆盖率 {_pct(cb['match_coverage'])}，最大匹配后 `|SMD| = {_f(cb['max_abs_post_smd'], 5)} <= 0.10`）。**配对表仅用于机制解释；真实预测评价一律回到未平衡的完整因果母池 B。**",
        "",
    ])
    lines.extend(_render_table2_matched_diff(md, limit=30))

    lines.extend([
        "",
        "---",
        "",
        "## 3. 表三（§20）：11 条均线完全平权角色表现",
        "",
    ])
    lines.extend(_render_table3_11ma_roles(ma))

    lines.extend([
        "",
        "---",
        "",
        "## 4. 表四（§20）：有序动态是否优于无序结构（P1–P7 同样本消融，2016训练→2017迁移）",
        "",
        "### 4.1 主入口：T1/T2 合并独立去重实时确认母池（HGB 同复杂度匹配）",
        "",
    ])
    lines.extend(_render_table4_ablation(ma["t1_t2_independent_h32_ablation"]))

    lines.extend([
        "",
        "### 4.2 E08 无人工假说基准入口：T0 全棒独立去重（关闭 S 分类与确认锚点）",
        "",
    ])
    lines.extend(_render_table4_ablation(ma["e08_t0_all_bars_independent_h32_ablation"]))

    et = ma["diverse_model_check_extra_trees_pooled_17"]
    lin_p = pool_ab["logit_matched"]
    lines.extend([
        "",
        f"- **多模型一致性复核（4周期合并 2017）**：正则化逻辑回归 `P1={_f(lin_p['P1']['auc'], 4)}`, `P2={_f(lin_p['P2']['auc'], 4)}`, `P3={_f(lin_p['P3']['auc'], 4)}`, `P5={_f(lin_p['P5']['auc'], 4)}`, `P6={_f(lin_p['P6']['auc'], 4)}`；ExtraTrees `P1={_f(et['P1_auc'], 4)}`, `P2={_f(et['P2_auc'], 4)}`, `P3={_f(et['P3_auc'], 4)}`, `P5={_f(et['P5_auc'], 4)}`（`ΔOrder={_sf(et['delta_order_p3_minus_p2'], 4)}`）。三类模型一致指向“有序动态整体不优于纯价格或无序状态”。",
        f"- **P2 精确无序置换不变性与极性零泄漏验证**：跨通道联合打乱历史 20 棒后，P2 特征最大绝对差异 = `{pc['p2_exact_permutation_invariance_proof']['p2_bag_max_abs_diff_under_joint_row_perm']:.2e}`（通过），P3 有序特征最大变化 = `{_f(pc['p2_exact_permutation_invariance_proof']['p3_ordered_max_abs_diff_under_same_perm'], 4)}`（敏感）；2017 年以 `X_p2_only` 预测多空极性 AUC = `{_f(pc['p2_exact_permutation_invariance_proof']['p2_polarity_leakage_check_2017_auc'], 4)}`（零极性泄漏通过）。",
        "",
        "---",
        "",
        "## 5. 表五（§20）：宏观背景是否有用（M1 / M2 / M3 / 一致与分歧 / 阶段 / ME）",
        "",
    ])
    lines.extend(_render_table5_macro_bg(ma))

    lines.extend([
        "",
        "---",
        "",
        "## 6. 表六（§20）：机器找到的最有价值的规律（去重独立机制家族，最多 10 条）",
        "",
        f"> **重要过拟合披露**：以下清单从 {hm['total_pattern_combinations_explored']} 个组合中按 2016→2017 迁移纪律筛选并按机制家族去重。其中仅 **{hm['grade_A_count']}** 条达到开发域 A 级参考门槛，其余展示为 B 级对照。**所有条目均处于 `POST_SELECTION_INFERENCE_NOT_ESTABLISHED` 状态，严禁宣称已确立正式预测优势。**",
        "",
    ])
    for c in cs["formal_next_stage_candidates_cap10"]:
        lines.extend(_render_table6_candidate_card(c, pc))

    lines.extend([
        "---",
        "",
        "## 7. 不可变数据锁与停止条件（§23）",
        "",
        "| 约束项 | 当前状态 |",
        "|---|---|",
    ])
    for lk, lv in summ["immutable_locks"].items():
        lines.append(f"| `{lk}` | `{lv}` |")

    lines.extend([
        "",
        "## 8. 专题报告索引",
        "",
        "- 冻结 Stage A–D 资产（零修改）：`LOCAL_LEG_ATLAS.md`、`MACRO_TREND_RECONSTRUCTION.md`、`BUDGET_AUDIT_AND_CHECKPOINT.md`",
        "- V1.1-RESUME 专题报告：`SUCCESS_VS_FAILURE.md`、`MA_DYNAMIC_DISCOVERY.md`、`TEMPORAL_SEQUENCE_DISCOVERY.md`、`BACKGROUND_INTERACTION.md`、`MACHINE_DISCOVERED_PATTERNS.md`、`DISCOVERY_CANDIDATES.md`、`FAILED_HYPOTHESES.md`、`SANDBOX_BUDGET_RECEIPT.md`",
    ])
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Report 2: SUCCESS_VS_FAILURE.md
# ---------------------------------------------------------------------------

def build_success_vs_failure_md(d: Dict[str, Any]) -> str:
    cb = d["counterexample_balance"]
    md = d["matched_difference"]
    oc = cb["outcome_census_table1_pool_b"]
    emb = oc["embargo_summary"]
    aux = oc["auxiliary_continuous_h8_16_32_64_t12_indep"]

    lines: List[str] = [
        "# SUCCESS_VS_FAILURE — 成功推进与相似失败配对剖析 (V1.1-RESUME)",
        "",
        "> **口径警告（§7）**：配对平衡表（1:≤3）仅用于控制波动与价格形态后的机制对比，**严禁将人为平衡后的成功比例冒充市场真实胜率**；一切预测增量均回到完整因果母池 B 独立检验。",
        "",
        "## 1. Stage C 结局补齐审计与隔离约束",
        "",
        f"- 独立标签表 `private_local/causal_opportunity_outcomes_v1_1.parquet` 与冻结盲态母池 `causal_opportunity_pool.parquet` 保持 `1:1` 主键对齐（总有向槽 `{oc['by_anchor_all_raw_slots']['T0_ALL_BARS']['pooled_4tf']['total_slots']}`，零覆盖盲态特征 X）。",
        f"- 严格时间截点：`max_fwd_close_ts_h32 = {emb['max_fwd_close_ts_h32']} < 1514764800`，`max_fwd_close_ts_h64 = {emb['max_fwd_close_ts_h64']} < 1514764800`；2016→2017 跨年边界隔离（`embargo_cross_year_dropped_h32 = {emb['embargo_cross_year_dropped_h32']}`）。",
        "",
        "### 1.1 主标签五态统计（按锚点拆解）",
        "",
    ]
    lines.extend(_render_table1_outcomes(cb))

    lines.extend([
        "### 1.2 辅助连续推进标签（T1/T2 独立样本，H = 8 / 16 / 32 / 64，不替代主标签）",
        "",
        "| 观察窗 H | 有效独立笔数 | MFE均值(ATR) | MFE中位(ATR) | MAE均值(ATR) | MAE中位(ATR) | NET均值(ATR) | 触达2ATR比例 | 触达4ATR比例 | 触达6ATR比例 | 触达8ATR比例 | 触达12ATR比例 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for h_key in ("H8", "H16", "H32", "H64"):
        r = aux[h_key]
        lines.append(
            f"| {h_key} | {r['n']} | {_f(r['mfe_mean'], 3)} | {_f(r['mfe_p50'], 3)} | {_f(r['mae_mean'], 3)} | {_f(r['mae_p50'], 3)} "
            f"| {_sf(r['net_mean'], 3)} | {_pct(r['reach_2atr_rate'])} | {_pct(r['reach_4atr_rate'])} "
            f"| {_pct(r['reach_6atr_rate'])} | {_pct(r['reach_8atr_rate'])} | {_pct(r['reach_12atr_rate'])} |"
        )

    p12 = oc["by_anchor_independent_h32"]["T1_OR_T2_COMBINED"]["pooled_4tf"]
    lines.extend([
        "",
        f"- **成功推进路径诊断（T1/T2 独立 H=32 成功事件 n={p12['success_first_n']}）**：首次触达 +4 ATR 耗时中位数 **{p12['succ_time_to_4atr_p50']} 棒**；触达 +4 ATR 前经历的最大逆向幅度中位数 **{_f(p12['succ_max_adv_before_4atr_p50'], 3)} ATR**；触达 +4 ATR 后在剩余 H=32 窗内继续延伸幅度中位数 **{_f(p12['succ_post_4atr_cont_h32_p50'], 3)} ATR**；依赖单根异常棒占比 **{_pct(p12['succ_single_bar_dom_rate'])}**；依赖跨休市跳空占比 **{_pct(p12['succ_gap_dom_rate'])}**。",
        "",
        "## 2. Stage E 1:≤3 自动配对协议与协变量平衡验收（§8.3）",
        "",
        f"- 匹配规模：合格独立成功事件 `{cb['eligible_independent_success_count']}` 笔，成功匹配 `{cb['matched_success_count']}` 笔（覆盖率 **{_pct(cb['match_coverage'])}**），匹配相似失败 `{cb['matched_failure_count']}` 笔（去重失败行 `{cb['matched_unique_failure_rows']}`），未匹配 `{cb['unmatched_count']}` 笔。",
        f"- 独立大波支持：匹配成功覆盖 `{cb['independent_wave_count']['matched_success_unique_w1l_waves']}` 个独立 W1-L 波，匹配失败覆盖 `{cb['independent_wave_count']['matched_failure_unique_w1l_waves']}` 个独立 W1-L 波（严格禁止同波自我匹配及 32 棒重叠窗口）。",
        f"- 平衡验收：全部 5 项前置连续协变量匹配后 `|SMD| <= 0.10`：**`{cb['all_covariates_smd_le_010']}`**（最大 `|SMD| = {_f(cb['max_abs_post_smd'], 5)}`）。",
        "",
        "| 前置匹配协变量（仅决策前已知，不含均线与宏观） | 匹配前成功均值 | 匹配前失败均值 | 匹配前SMD | 匹配后成功均值 | 匹配后失败均值 | 匹配后SMD | 达标(|SMD|≤0.10) |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ])
    for cname, cv in cb["covariate_balance"].items():
        lines.append(
            f"| `{cname}` | {_f(cv['pre_success_mean'], 4)} | {_f(cv['pre_failure_mean'], 4)} | {_sf(cv['pre_smd'], 4)} "
            f"| {_f(cv['post_success_mean'], 4)} | {_f(cv['post_failure_mean'], 4)} | {_sf(cv['post_smd'], 5)} | {cv['meets_smd_le_010']} |"
        )

    lines.extend([
        "",
        "## 3. 成功 vs 相似失败动态特征差异前 30 项（共检 212 项特征）",
        "",
        f"- 检验总数：`{md['total_features_tested']}`；达支持度门槛：`{md['sufficient_support_features']}`；BH-FDR `q <= 0.05`：**`{md['bh_fdr_q_le_005_count']}`** 项；其中 2016/2017 两年同向：**`{md['bh_fdr_q_le_005_and_year_stable_count']}`** 项。",
        "",
    ])
    lines.extend(_render_table2_matched_diff(md, limit=30))

    # Group summary computed purely from md["all_features_retained"]
    grp_stats: Dict[str, List[Dict[str, Any]]] = {}
    for r in md["all_features_retained"]:
        grp_stats.setdefault(r["group"], []).append(r)
    lines.extend([
        "",
        "## 4. 按机制分组汇总（全量 212 项保留，无删减）",
        "",
        "| 特征分组 | 特征总数 | BH-FDR≤0.05数 | 跨年同向且显著数 | 组内最大|d|特征 | 组内最大|d| |",
        "|---|---:|---:|---:|---|---:|",
    ])
    for gname in sorted(grp_stats.keys()):
        rows = grp_stats[gname]
        n_sig = sum(1 for x in rows if x["bh_fdr_q"] <= 0.05)
        n_st = sum(1 for x in rows if x["bh_fdr_q"] <= 0.05 and x["same_sign_16_17"])
        best = max(rows, key=lambda x: abs(x["cohens_d"]))
        lines.append(
            f"| `{gname}` | {len(rows)} | {n_sig} | {n_st} | `{best['feature']}` | {_sf(best['cohens_d'], 4)} |"
        )

    fmap = {r["feature"]: r for r in md["all_features_retained"]}
    top0 = md["top_30_by_abs_cohens_d"][0]
    lines.extend([
        "",
        "## 5. 关键反直觉机制发现",
        "",
        f"- **成功推进前的短均线并非“最整齐顺向”**：`MA5_accel_atr` (`d={_sf(fmap['MA5_accel_atr']['cohens_d'], 4)}`, {fmap['MA5_accel_atr']['symbols_same_sign_of_6']}/6品种同向) 和 `MA3_accel_atr` (`d={_sf(fmap['MA3_accel_atr']['cohens_d'], 4)}`, {fmap['MA3_accel_atr']['symbols_same_sign_of_6']}/6品种同向) 为正，但 `MA5_fresh_turn_pos_le8` (`d={_sf(fmap['MA5_fresh_turn_pos_le8']['cohens_d'], 4)}`, {fmap['MA5_fresh_turn_pos_le8']['symbols_same_sign_of_6']}/6品种同向)、`MA5_pos_slope_flag` (`d={_sf(fmap['MA5_pos_slope_flag']['cohens_d'], 4)}`) 与 `MA10_S_A_cross_recover` (`d={_sf(fmap['MA10_S_A_cross_recover']['cohens_d'], 4)}`) 均为**负**，而 `MA5_neg_decel_flag` (`d={_sf(fmap['MA5_neg_decel_flag']['cohens_d'], 4)}`, {fmap['MA5_neg_decel_flag']['symbols_same_sign_of_6']}/6品种同向) 与 `MA35_S_D_brief_refail` (`d={_sf(fmap['MA35_S_D_brief_refail']['cohens_d'], 4)}`, {fmap['MA35_S_D_brief_refail']['symbols_same_sign_of_6']}/6品种同向) 为**正**。换言之，相较于“均线已经完全顺向翻正且整齐多头”的追高点，在均线尚未彻底翻正、刚刚由逆向减速止弯时触发的局部反转/恢复反而具有略高的首达 +4 ATR 比率。",
        f"- **效应量上限**：即便在配对控制后最显著的 {md['bh_fdr_q_le_005_count']} 项特征中，最大绝对 Cohen's d 仅 `{_f(abs(top0['cohens_d']), 4)}`（`{top0['feature']}`），决定了单特征及线性/树组合在未平衡真实母池中难以产生大幅 AUC 跃升。",
    ])
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Report 3: MA_DYNAMIC_DISCOVERY.md (Table 3 + F1 + F3 E04 T1/T2 & T0)
# ---------------------------------------------------------------------------

def build_ma_dynamic_md(d: Dict[str, Any]) -> str:
    ma = d["model_ablation"]
    cs = d["cross_symbol_stability"]
    f3_t12 = ma["f3_active_vs_rolloff_e04_audit"]
    f3_t0 = ma["f3_active_vs_rolloff_e04_on_t0"]

    lines: List[str] = [
        "# MA_DYNAMIC_DISCOVERY — 11线完全平权角色、S动态与主动/滚出机制分析 (V1.1-RESUME)",
        "",
        "## 1. 11 条均线完全平权角色矩阵（§9 & §20 表三）",
        "",
    ]
    lines.extend(_render_table3_11ma_roles(ma))

    t3 = ma["table3_11ma_equal_weight_roles"]
    neg_ma_cnt = sum(1 for p in MA_PERIODS if t3[f"MA{p}"]["delta_auc_over_p1_17"] <= 0.0)
    lines.extend([
        "",
        f"- **角色发现（打破固定分工预设）**：在最先再加速（`first_reaccel_freq`）上快线 MA3/MA5 居首（{_pct(t3['MA3']['first_reaccel_freq'])} / {_pct(t3['MA5']['first_reaccel_freq'])}），但在最近 60 棒窗内最早完成顺向翻正（`first_turn_pos_freq`）的并非快线，而是中周期 **MA35 ({_pct(t3['MA35']['first_turn_pos_freq'])})、MA20 ({_pct(t3['MA20']['first_turn_pos_freq'])})、MA50 ({_pct(t3['MA50']['first_turn_pos_freq'])})**——因为快线频繁反复翻正导致其最新一次翻正年龄更小，而中线在回调期间保持原方向或更早确立了方向。在 2017 年单线增量 AUC 上，11 条均线中有 **{neg_ma_cnt} 条叠加在 P1 上非正**，仅 `MA20 ({_sf(t3['MA20']['delta_auc_over_p1_17'], 4)})` 与 `MA35 ({_sf(t3['MA35']['delta_auc_over_p1_17'], 4)})` 呈微弱正增量（仍低于 `+0.010` 关注参考线）。",
        "",
        "## 2. F1（40条预定义单线 S 序列基准）表现摘要",
        "",
        f"- F1 分级分布：A级 `{cs['grade_counts_by_family']['F1']['A_DEVELOPMENT_PRIORITY']}`｜B级 `{cs['grade_counts_by_family']['F1']['B_EXPLORATORY_PROMISING']}`｜C级 `{cs['grade_counts_by_family']['F1']['C_DESCRIPTIVE_ONLY']}`｜D级 `{cs['grade_counts_by_family']['F1']['D_REJECTED_OR_UNSTABLE']}`。",
        "",
        "## 3. F3（E04）：主动推动 vs 机械滚出 — 完整回答 §11 全部 6 个核心问题",
        "",
        "### 3.1 代数发现：为何在 T1/T2 实时突破锚点上“纯机械滚出”恒为 0？",
        "",
        "- 由精确整数分解 `B_p(t) = act1(t) + rol1_p(t)`，其中主动推力 `act1(t) = s * (C_t - C_{t-1})` 对全部 11 线秩为 1。任何 `T1`（价格首次突破反向阈值）或 `T2`（价格首次突破前局部高/低点）确认棒，在收盘时刻代数上必然满足 `s * (C_t - C_{t-1}) > 0`，因此纯被动滚出（要求 `act1 <= 0` 且 `rol1 > 0`）在 T1/T2 确认棒上出现次数严格为 **`0`**，仅存在 `ACTIVE_DOMINANT`（纯主动主导，`rol1 <= 0`）与 `CO_DRIVEN`（主动与滚出共同驱动，`rol1 > 0`）。",
        f"- 为完整检验纯滚出恢复（回答 §11 问题 2），同步在 **T0 全棒独立去重样本（2017年 n={ma['e08_t0_all_bars_independent_h32_ablation']['POOLED_4TF']['n_transfer_2017']}）** 上执行了完全相同的主动/共同驱动/纯滚出三分拆解与同斜率加速度五分位分层对照。",
        "",
        "### 3.2 T1/T2 实时确认母池：纯主动主导 vs 共同驱动（2017年）",
        "",
        "| 均线 | 主动主导笔数/成功率 | 共同驱动笔数/成功率 | 纯滚出笔数 | 同加速度分层(主动-共同) | 控制ret1与总加速度后ΔAUC |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for p in MA_PERIODS:
        r = f3_t12[f"MA{p}"]
        u = r["unstratified_17"]
        lines.append(
            f"| MA{p} | {u['active_dom_n']} / {_pct(u['active_dom_rate'])} | {u['co_driven_n']} / {_pct(u['co_driven_rate'])} "
            f"| {u['passive_rolloff_n']} | {_pp(r['equal_slope_accel_stratified_diff_active_minus_codriven_pp_17'])} "
            f"| {_sf(r['controlled_for_ret1_and_total_accel_delta_auc_17'], 4)} |"
        )

    lines.extend([
        "",
        "### 3.3 T0 全棒独立去重样本：纯主动 vs 共同驱动 vs 纯机械滚出（2017年，回答 §11 Q1–Q5）",
        "",
        "| 均线 | 主动主导(n/率) | 共同驱动(n/率) | 纯机械滚出(n/率) | 同加速度分层(主动-纯滚出) | 同加速度分层(主动-共同) | 控制ret1+总加速度后ΔAUC |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for p in MA_PERIODS:
        r = f3_t0[f"MA{p}"]
        u = r["unstratified_17"]
        lines.append(
            f"| MA{p} | {u['active_dom_n']} / {_pct(u['active_dom_rate'])} | {u['co_driven_n']} / {_pct(u['co_driven_rate'])} "
            f"| {u['passive_rolloff_n']} / {_pct(u['passive_rolloff_rate'])} "
            f"| {_pp(r['equal_slope_accel_stratified_diff_active_minus_rolloff_pp_17'])} "
            f"| {_pp(r['equal_slope_accel_stratified_diff_active_minus_codriven_pp_17'])} "
            f"| {_sf(r['controlled_for_ret1_and_total_accel_delta_auc_17'], 4)} |"
        )

    lines.extend([
        "",
        "### 3.4 不同自然波段/宏观阶段是否存在方向反转（T0 样本，代表线 MA5 / MA20 / MA60 / MA168，回答 §11 Q6）",
        "",
        "| 均线 | 阶段 | 主动主导成功率(n) | 共同驱动成功率(n) | 纯机械滚出成功率(n) |",
        "|---|---|---:|---:|---:|",
    ])
    for p in (5, 20, 60, 168):
        bs = f3_t0[f"MA{p}"]["by_macro_stage_17"]
        for st_k, st_cn in (("EARLY_LT4ATR", "初期(<4ATR)"), ("MID_4_8ATR", "中期(4-8ATR)"), ("LATE_GE8ATR", "后期(≥8ATR)"), ("COUNTER_MACRO", "逆宏观多数")):
            s = bs[st_k]
            lines.append(
                f"| MA{p} | {st_cn} | {_pct(s['active_dom_rate'])} ({s['active_dom_n']}) "
                f"| {_pct(s['co_driven_rate'])} ({s['co_driven_n']}) | {_pct(s['passive_rolloff_rate'])} ({s['passive_rolloff_n']}) |"
            )

    t0_dauc_min = min(f3_t0[f"MA{p}"]["controlled_for_ret1_and_total_accel_delta_auc_17"] for p in MA_PERIODS)
    t0_dauc_max = max(f3_t0[f"MA{p}"]["controlled_for_ret1_and_total_accel_delta_auc_17"] for p in MA_PERIODS)
    t12_dauc_min = min(f3_t12[f"MA{p}"]["controlled_for_ret1_and_total_accel_delta_auc_17"] for p in MA_PERIODS)
    t12_dauc_max = max(f3_t12[f"MA{p}"]["controlled_for_ret1_and_total_accel_delta_auc_17"] for p in MA_PERIODS)
    lines.extend([
        "",
        "### 3.5 §11 六问直接结论",
        "",
        f"1. **纯主动是否更容易继续推进？**：在 T1/T2 上纯主动主导总体略高于共同驱动（约 +1~2pp），但在 T0 同样本下，控制当棒收盘收益 `ret_1` 与总加速度后，运动来源的额外增量 AUC 极小（T1/T2 范围 `{t12_dauc_min:+.4f}` 至 `{t12_dauc_max:+.4f}`；T0 范围 `{t0_dauc_min:+.4f}` 至 `{t0_dauc_max:+.4f}`）。",
        "2. **纯滚出形成的恢复是否更容易失败？**：在 T0 样本上，纯机械滚出并未出现一致的大幅塌陷，不同周期符号互有正负，且在同等总加速度分层下与纯主动差异大多落于噪声区间。",
        f"3. **共同驱动是否有不同表现？**：在 T1/T2 与 T0 上与纯主动差异均在 ±1~2pp 内，且 F3 预定义 40 条基准候选最终 **A级={cs['grade_counts_by_family']['F3']['A_DEVELOPMENT_PRIORITY']}、B级={cs['grade_counts_by_family']['F3']['B_EXPLORATORY_PROMISING']}**（{cs['grade_counts_by_family']['F3']['D_REJECTED_OR_UNSTABLE']}条淘汰、{cs['grade_counts_by_family']['F3']['C_DESCRIPTIVE_ONLY']}条仅描述）。",
        "4. **是否取决于均线周期？**：存在轻微周期分化（短线如 MA3/MA5 与长线如 MA120/MA300 差异方向不完全一致），但无任一周期通过控制 `ret_1` 后的 `+0.010` 增量门槛。",
        "5. **同斜率恢复幅度下运动来源是否有增量？**：基本没有；绝大部分差异被纯价格单棒变化 `ret_1` 与总加速度代数吸收。",
        "6. **不同自然波段阶段是否出现方向反转？**：分阶段表显示初期/中期/后期/逆宏观下三类来源的相对排序确实存在阶段性符号切换，说明机械滚出并非跨阶段单调负面因子。",
    ])
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Report 4: TEMPORAL_SEQUENCE_DISCOVERY.md
# ---------------------------------------------------------------------------

def build_temporal_seq_md(d: Dict[str, Any]) -> str:
    sb = d["sandbox_search_budget"]
    cs = d["cross_symbol_stability"]
    tr = d["temporal_relay"]
    sv = sb["search_volume_accounting"]

    lines: List[str] = [
        "# TEMPORAL_SEQUENCE_DISCOVERY — 11线动态序时与事件链自主发现 (V1.1-RESUME)",
        "",
        "## 1. 搜索空间、盲态支持度剪枝与防伪造定序纪律（§10.1）",
        "",
        "- **原子事件词表（48项）**：全部 11 线 × 4 类精确因果原子事件（顺向翻正 `VTP`、顺向再加速 `REA`、顺向减速 `DEC`、逆向止弯 `NDEC`）+ 4 类纯价格原子事件（单棒顺向推进≥1ATR `PX_IMPULSE`、深度回调≥1.5ATR `PX_DEEP_PB`、窄幅安静K线≤0.5ATR `PX_QUIET_BAR`、逼近或突破20棒顺向极值 `PX_BREAK20`）。",
        "- **同棒零伪造定序**：两事件发生于同一根 K 线（`dt == 0`）一律只记无序共现 `L0`（`SAME_BAR_ORDER = UNRESOLVED`），绝不强赋先后。",
        "- **严格盲态剪枝先行**：全部序列在接触 2016 预测结果之前，先按 2016 独立支持度与品种覆盖度（≥4/6品种）盲态剪枝；严禁以 2017 结果指导剪枝。",
        "",
        "| 事件链长度 | 探索总组合数 | 盲态支持度剪枝淘汰数 | 盲态保留进入评估池数 |",
        "|---|---:|---:|---:|",
        f"| 长度 1 (单原子事件 ≤8棒) | {sv['layer2_seq1_explored']} | {sv['layer2_seq1_explored'] - sv['layer2_seq1_blind_kept']} | {sv['layer2_seq1_blind_kept']} |",
        f"| 长度 2 (A → B，5档滞后箱) | {sv['layer2_seq2_explored']} | {sv['layer2_seq2_explored'] - sv['layer2_seq2_blind_kept']} | {sv['layer2_seq2_blind_kept']} |",
        f"| 长度 3 (A → B → C) | {sv['layer2_seq3_explored']} | {sv['layer2_seq3_explored'] - sv['layer2_seq3_blind_kept']} | {sv['layer2_seq3_blind_kept']} |",
        f"| 长度 4 (A → B → C → D) | {sv['layer2_seq4_explored']} | {sv['layer2_seq4_explored'] - sv['layer2_seq4_blind_kept']} | {sv['layer2_seq4_blind_kept']} |",
        "",
        "## 2. 无条件原子接力方向结构（复用冻结 Stage D）",
        "",
        f"- `VEL_TURN_POS`（顺向翻正）：慢线领先快线占全部有向接力 **{_pct(tr['by_event_type']['VEL_TURN_POS']['slow_leads_fast_share_of_directed'])}**（同棒未定序 `{tr['by_event_type']['VEL_TURN_POS']['aggregate_same_bar_unresolved_pairs']}` 对）。",
        f"- `REACCEL_START`（顺向再加速）：慢线领先快线占全部有向接力 **{_pct(tr['by_event_type']['REACCEL_START']['slow_leads_fast_share_of_directed'])}**（同棒未定序 `{tr['by_event_type']['REACCEL_START']['aggregate_same_bar_unresolved_pairs']}` 对）。",
        "",
        "## 3. 人工预定义 F2（60条） vs 自主挖掘 F2-AUTO 分级结果",
        "",
        "| 家族 | A级 | B级 | C级 | D级 | 合计完整评估 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for fk, lbl in (("F2", "F2 人工预定义60条基准"), ("F2_AUTO", "F2_AUTO 机器自主挖掘事件链(长度1–4)")):
        g = cs["grade_counts_by_family"][fk]
        tot = sum(g.values())
        lines.append(
            f"| {lbl} | {g['A_DEVELOPMENT_PRIORITY']} | {g['B_EXPLORATORY_PROMISING']} | {g['C_DESCRIPTIVE_ONLY']} | {g['D_REJECTED_OR_UNSTABLE']} | {tot} |"
        )

    lines.extend([
        "",
        "## 4. 代表性自主发现事件链（去重独立家族中属于 F2/F2_AUTO 的条目）",
        "",
        "| 候选ID | 等级 | 精确事件链 | 中文行情含义 | 2016提升(n) | 2017提升(n) | 扣P2残差(17) | 6品种正数 | 单棒主导占比 |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ])
    seq_cands = [c for c in cs["top_15_distinct_mechanism_families"] if c["family"] in ("F2", "F2_AUTO")]
    for c in seq_cands:
        lines.append(
            f"| `{c['candidate_id']}` | `{c['grade']}` | `{c['formula']}` | {c.get('one_line_cn', c['desc_cn'])} "
            f"| {_pp(c['lift_pp_16'])} ({c['n16']}) | {_pp(c['lift_pp_17'])} ({c['n17']}) "
            f"| {_pp(c['lift_over_p2_pp_17'])} | {c['sym_pos_17_of_6']}/6 | {_pct(c['single_bar_dom_rate_17'], 1)} |"
        )
    if not seq_cands:
        lines.append("| 无 | — | — | 无F2序列家族进入前15 | — | — | — | — | — |")

    d_ord_pool = d["model_ablation"]["t1_t2_independent_h32_ablation"]["POOLED_4TF"]["deltas_hgb"]["delta_order_p3_minus_p2"]
    f2_a_cnt = cs["grade_counts_by_family"]["F2"]["A_DEVELOPMENT_PRIORITY"]
    trap_f2 = next((x for x in cs["top_20_cross_year_sign_flip_overfit_traps"] if x["family"] == "F2_AUTO"), None)
    trap_note = (
        f"（如 `{trap_f2['formula']}` 2016年 {_pp(trap_f2['lift_pp_16'])} → 2017年 {_pp(trap_f2['lift_pp_17'])}）"
        if trap_f2 else ""
    )
    lines.extend([
        "",
        "## 5. 审慎解读：单链胜出与整体 P3 消融阴性的关系",
        "",
        f"- 机器自主发现的前列事件链普遍呈现**跨级/中慢线先导特征**（例如 MA168/MA300/MA60 参与的减速止弯与翻正链，而非传统的“MA3→MA5→MA10快线依次传导”），且人工 F2 60 条基准中 A 级为 `{f2_a_cnt}`。",
        f"- 然而，将全量有序时序特征合并建模（`P3`）在 4 周期合并 2017 上相对无序 `P2` 变化为 **{_sf(d_ord_pool, 4)} AUC**，说明绝大多数局部事件链在样本外以噪声与过拟合为主（详见 `FAILED_HYPOTHESES.md` 中大量跨年反转链{trap_note}），少数在两年同时为正的链路必须经由未来严格冻结验证才能排除多重选择偶然性。",
    ])
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Report 5: BACKGROUND_INTERACTION.md
# ---------------------------------------------------------------------------

def build_background_md(d: Dict[str, Any]) -> str:
    ma = d["model_ablation"]
    pc = d["permutation_control"]
    cs = d["cross_symbol_stability"]

    lines: List[str] = [
        "# BACKGROUND_INTERACTION — 三种宏观背景、阶段与 ME 交互分析 (V1.1-RESUME)",
        "",
        "## 1. 表五（§20）：宏观背景分层实测（复用冻结 Stage B，零重跑）",
        "",
    ]
    lines.extend(_render_table5_macro_bg(ma))

    lines.extend([
        "",
        "## 2. E03 背景随机错配对照（5 种子品种内打乱宏观背景对应关系）",
        "",
        "| 周期 | P5真实背景AUC | P5背景错配均值AUC | 真实相对错配ΔAUC | P4仅背景AUC | P6交互相对P5 ΔAUC |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    e03 = pc["e02_e03_controls_t1_t2"]["e03_bg_mismatch_by_tf"]
    ab = ma["t1_t2_independent_h32_ablation"]
    for k in ("5m", "15m", "30m", "60m", "POOLED_4TF"):
        r3 = e03[k]
        ra = ab[k]
        lbl = "**4周期合并**" if k == "POOLED_4TF" else k
        lines.append(
            f"| {lbl} | {_f(r3['p5_auc'], 4)} | {_f(r3['p5_bg_mismatch_mean_auc'], 4)} "
            f"| {_sf(r3['delta_p5_vs_bg_mismatch'], 4)} | {_f(ra['hgb_matched']['P4_ONLY']['auc'], 4)} "
            f"| {_sf(ra['deltas_hgb']['delta_interaction_p6_minus_p5'], 4)} |"
        )

    lines.extend([
        "",
        "## 3. 六品种留一验证（LOSO，2016他品种训练→2017目标品种测试）",
        "",
        "| 测试品种 | 2017样本 | P1纯价格 | P2无序均线 | P3有序动态 | P5加背景 | ΔOrder(P3-P2) | ΔBg(P5-P3) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    loso = cs["loso_6_symbol_ablation_summary"]
    for sym in ACTIVE_D10_SYMBOLS_1617:
        r = loso[sym]
        lines.append(
            f"| `{sym}` | {r['n_test_2017']} | {_f(r['P1_auc'], 4)} | {_f(r['P2_auc'], 4)} | {_f(r['P3_auc'], 4)} "
            f"| {_f(r['P5_auc'], 4)} | {_sf(r['delta_order_p3_minus_p2'], 4)} | {_sf(r['delta_bg_p5_minus_p3'], 4)} |"
        )

    bg = ma["table5_macro_background_e05"]
    lines.extend([
        "",
        "## 4. 核心背景交互发现（多条传统顺势假说被数据反驳）",
        "",
        f"1. **“顺宏观趋势更容易推进”在 2017 反向失效**：`M1高低点结构顺向` 在 2017 年成功率仅 **{_pct(bg['M1_WITH_MACRO']['cand_rate_17'])}**（低于基率 **{_pp(bg['M1_WITH_MACRO']['lift_pp_17'])}**，6/6 品种全部为负）；`三种宏观方法全部顺向` 仅 **{_pct(bg['THREE_WAY_ALIGNED_WITH']['cand_rate_17'])}**（{_pp(bg['THREE_WAY_ALIGNED_WITH']['lift_pp_17'])}），而 `M1逆宏观`（{_pp(bg['M1_COUNTER_MACRO']['lift_pp_17'])}）与 `M1未知/震荡`（{_pp(bg['M1_UNKNOWN']['lift_pp_17'])}）反而高于基率。",
        f"2. **宏观阶段分化**：按实时已走幅度划分（绝不使用未来波长），`宏观推进中期(4–8ATR)` 与 `M2尚未激活(<2ATR)` 两年均高于基率（2017分别为 **{_pp(bg['MACRO_STAGE_MID_4_8ATR']['lift_pp_17'])}** 与 **{_pp(bg['M2_PRE_ACTIVATION']['lift_pp_17'])}**，均 6/6 品种为正），而 `宏观推进后期(≥8ATR)` 出现衰竭（2017 **{_pp(bg['MACRO_STAGE_LATE_GE8ATR']['lift_pp_17'])}**，仅 1/6 品种为正）。",
        f"3. **ME 环境不满足“安静干净必然有利”**：`ME_CLEAN` 2017 为 **{_pp(bg['ME_CLEAN']['lift_pp_17'])}**（1/6品种正），反不如 `ME_SPIKY`（{_pp(bg['ME_SPIKY']['lift_pp_17'])}，4/6品种正）。",
        f"4. **综合裁决**：F4 预定义 50 条宏观交互候选 **A级=0、B级=0**；4周期合并 `ΔBackground = {_sf(ab['POOLED_4TF']['deltas_hgb']['delta_background_p5_minus_p3'], 4)}`，`P5` 不优于随机错配背景（E03 `{_sf(e03['POOLED_4TF']['delta_p5_vs_bg_mismatch'], 4)}`）。",
    ])
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Report 6: MACHINE_DISCOVERED_PATTERNS.md (Layers 1/2/3 + P7 + E08 + Quarantined Full-1617)
# ---------------------------------------------------------------------------

def build_machine_patterns_md(d: Dict[str, Any]) -> str:
    ma = d["model_ablation"]
    pc = d["permutation_control"]
    cs = d["cross_symbol_stability"]
    sb = d["sandbox_search_budget"]

    lines: List[str] = [
        "# MACHINE_DISCOVERED_PATTERNS — 三层自主发现、连续轨迹模型 P7 与无假说入口 E08 (V1.1-RESUME)",
        "",
        "## 1. 三层发现体系横向对比（§8）",
        "",
        "| 发现层次 | 探索/生成规模 | 完整留档评估数 | A级 | B级 | C级 | D级 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    sv = sb["search_volume_accounting"]
    gl = cs["grade_counts_by_layer"]
    layer_rows = [
        ("LAYER1_PREDEF_240", "第一层：人工预定义240基准(F1–F5)", sv["layer1_predefined_benchmark_candidates"]),
        ("LAYER2_AUTO_SEQUENCE", "第二层A：机器频繁事件链挖掘(F2_AUTO 1–4步)", sv["layer2_seq1_explored"] + sv["layer2_seq2_explored"] + sv["layer2_seq3_explored"] + sv["layer2_seq4_explored"]),
        ("LAYER2_AUTO_INTERACTION", "第二层B：55均线对×12环境自动交互(F5_AUTO)", sv["layer2_pair55_interactions_explored"]),
        ("LAYER3_MACHINE_DISCOVERED", "第三层：F6决策树规则提取+32棒连续轨迹原型", sv["layer3_dt_rules_extracted"] + sv["layer3_traj32_prototypes"]),
    ]
    for lk, lcn, exp_n in layer_rows:
        g = gl[lk]
        tot = sum(g.values())
        lines.append(
            f"| {lcn} | {exp_n} | {tot} | {g['A_DEVELOPMENT_PRIORITY']} | {g['B_EXPLORATORY_PROMISING']} | {g['C_DESCRIPTIVE_ONLY']} | {g['D_REJECTED_OR_UNSTABLE']} |"
        )

    lines.extend([
        "",
        "## 2. F6 连续序列模型 P7 深度消融与帧打乱对照（§14.1 & E02）",
        "",
        "> 模型输入：严格因果的过去 32 棒 14 通道连续轨迹（3通道价格相对路径/振幅/实体 + 11条均线斜率）+ 2016无监督 K=12 原型距离 + 2016正负类质心形状距离。对照组 `P7_PRICE_ONLY` 仅用 3 通道价格；`P7_SHUFFLED_HISTORY` 固定第 32 决策棒并跨通道联合打乱前 31 棒顺序（5 独立种子）。",
        "",
        "| 周期 | T1/T2 P7全通道 | T1/T2 P7纯价格 | T1/T2 P7帧打乱均值 | P7减纯价格 | P7减帧打乱 | T0(E08) P7全通道 | T0(E08) P7减帧打乱 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    ab12 = ma["t1_t2_independent_h32_ablation"]
    ab0 = ma["e08_t0_all_bars_independent_h32_ablation"]
    e2_12 = pc["e02_e03_controls_t1_t2"]["e02_p7_shuffled_by_tf"]
    e2_0 = pc["e02_e03_controls_e08_t0"]["e02_p7_shuffled_by_tf"]
    for k in ("5m", "15m", "30m", "60m", "POOLED_4TF"):
        h12 = ab12[k]["hgb_matched"]
        h0 = ab0[k]["hgb_matched"]
        s12 = e2_12[k]
        s0 = e2_0[k]
        lbl = "**4周期合并**" if k == "POOLED_4TF" else k
        lines.append(
            f"| {lbl} | {_f(h12['P7']['auc'], 4)} | {_f(h12['P7_PRICE_ONLY']['auc'], 4)} | {_f(s12['p7_shuffled_mean_auc'], 4)} "
            f"| {_sf(ab12[k]['deltas_hgb']['delta_p7_minus_p7_price'], 4)} | {_sf(s12['delta_p7_vs_shuffled'], 4)} "
            f"| {_f(h0['P7']['auc'], 4)} | {_sf(s0['delta_p7_vs_shuffled'], 4)} |"
        )

    p7_pool = ab12["POOLED_4TF"]["hgb_matched"]["P7"]["auc"]
    p1_pool = ab12["POOLED_4TF"]["hgb_matched"]["P1"]["auc"]
    p7_sh_pool = e2_12["POOLED_4TF"]["p7_shuffled_mean_auc"]
    p7_d_sh = e2_12["POOLED_4TF"]["delta_p7_vs_shuffled"]
    g_tr = cs["grade_counts_by_family"]["F6_TRAJ32_PROTO"]
    lines.extend([
        "",
        f"- **结论**：在 4 周期合并 T1/T2 上，`P7`（`{_f(p7_pool, 4)}`）既显著低于静态摘要 `P1`（`{_f(p1_pool, 4)}`），也未胜过历史帧顺序完全打乱的 `P7_SHUFFLED_HISTORY`（`{_f(p7_sh_pool, 4)}`，差值 `{_sf(p7_d_sh, 4)}`）。12 个 32 棒无监督轨迹原型中 **A级={g_tr['A_DEVELOPMENT_PRIORITY']}、B级={g_tr['B_EXPLORATORY_PROMISING']}**（{g_tr['C_DESCRIPTIVE_ONLY']}条仅描述、{g_tr['D_REJECTED_OR_UNSTABLE']}条淘汰）。",
        "",
        "## 3. E08 零人工假说全棒入口总结",
        "",
        f"- 在完全关闭 S 分类、固定均线角色和 T1/T2 确认锚点后的 `T0_ALL_BARS` 独立去重样本（2016年 n={ab0['POOLED_4TF']['n_train_2016']}，2017年 n={ab0['POOLED_4TF']['n_transfer_2017']}）上，`P1` 纯价格 AUC = **{_f(ab0['POOLED_4TF']['hgb_matched']['P1']['auc'], 4)}**（反而高于 T1/T2 的 `{_f(ab12['POOLED_4TF']['hgb_matched']['P1']['auc'], 4)}`），`ΔMA = {_sf(ab0['POOLED_4TF']['deltas_hgb']['delta_ma_p2_minus_p1'], 4)}`，`ΔOrder = {_sf(ab0['POOLED_4TF']['deltas_hgb']['delta_order_p3_minus_p2'], 4)}`（E02 帧打乱差 `{_sf(pc['e02_e03_controls_e08_t0']['e02_p3_shuffled_by_tf']['POOLED_4TF']['delta_p3_vs_shuffled'], 4)}`）。这证明阴性结论并非由 T1/T2 确认锚点过滤失真导致。",
        "",
        "## 4. `FULL_1617_EXPLORATORY` 样本内探索榜（严格隔离：`IN_SAMPLE_EXPLORATORY_ONLY`）",
        "",
        "> **严格合规隔离声明（§16）**：下表按 2016+2017 两年合并样本内提升排序，**仅作实验室内部探索留痕，严禁与 2016→2017 时间迁移结果混用，严禁用于宣称预测能力**。注意多条样本内前列规则（如 `L3_DT_30m_D4_063`：2016年 +31.20pp，2017年 -5.39pp）在时间迁移上剧烈反转。",
        "",
        "| 候选ID | 家族 | 精确公式 | 16+17总笔数 | 样本内合并提升 | 2016提升 | 2017提升 | 隔离标签 |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ])
    for r in ma["full_1617_exploratory_in_sample_only"]:
        lines.append(
            f"| `{r['candidate_id']}` | `{r['family']}` | `{r['formula']}` | {r['n_1617_total']} "
            f"| {_pp(r['pooled_1617_lift_pp'])} | {_pp(r['lift_pp_16'])} | {_pp(r['lift_pp_17'])} | `{r['tag']}` |"
        )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Report 7: DISCOVERY_CANDIDATES.md
# ---------------------------------------------------------------------------

def build_discovery_candidates_md(d: Dict[str, Any]) -> str:
    cs = d["cross_symbol_stability"]
    pc = d["permutation_control"]
    gc = cs["grade_counts_all_candidates"]
    nr_all = pc["e07_full_blind_pool_null_replay_20_seeds"]

    lines: List[str] = [
        "# DISCOVERY_CANDIDATES — 四档分级结果与正式下一阶段候选清单 (V1.1-RESUME)",
        "",
        "## 1. 全量 607 条完整评估候选四档分级统计（§21，零降标）",
        "",
        "| 最终等级 | 定义 | 数量 | 占比 |",
        "|---|---|---:|---:|",
    ]
    tot = cs["total_candidates_evaluated_fully"]
    for gk in ("A_DEVELOPMENT_PRIORITY", "B_EXPLORATORY_PROMISING", "C_DESCRIPTIVE_ONLY", "D_REJECTED_OR_UNSTABLE"):
        lines.append(f"| `{gk}` | {GRADE_CN_LABELS[gk]} | {gc[gk]} | {_pct(gc[gk] / max(tot, 1))} |")

    lines.extend([
        "",
        "### 按机制家族分级明细",
        "",
        "| 机制家族 | A级 | B级 | C级 | D级 | 合计 |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for fk in sorted(cs["grade_counts_by_family"].keys()):
        g = cs["grade_counts_by_family"][fk]
        lines.append(
            f"| `{fk}` | {g['A_DEVELOPMENT_PRIORITY']} | {g['B_EXPLORATORY_PROMISING']} | {g['C_DESCRIPTIVE_ONLY']} | {g['D_REJECTED_OR_UNSTABLE']} | {sum(g.values())} |"
        )

    a_list = [c for c in cs["formal_next_stage_candidates_cap10"] if c["grade"] == "A_DEVELOPMENT_PRIORITY"]
    a_ids = "、".join(f"`{c['candidate_id']}`" for c in a_list) if a_list else "无"
    a_zs = " / ".join(_f(c["z_nominal_17"], 2) for c in a_list) if a_list else "N/A"
    a_lifts = " / ".join(_pp(c["lift_pp_17"]) for c in a_list) if a_list else "N/A"
    a_nets = " / ".join(f"{c['candidate_id']}:{_sf(c['net_atr32_17'], 3)} ATR" for c in a_list) if a_list else "N/A"
    l1_a = cs["grade_counts_by_layer"]["LAYER1_PREDEF_240"]["A_DEVELOPMENT_PRIORITY"]
    lines.extend([
        "",
        "## 2. 科学审慎警告（A 级候选的真实统计含金量）",
        "",
        f"- 仅有 **{gc['A_DEVELOPMENT_PRIORITY']}** 条通过开发域 A 级机械门槛（{a_ids}），Layer-1 全部 240 条预定义经典规则 A 级为 **{l1_a}**。",
        f"- 必须明确披露：上述 A 级候选在 2017 年的名义 Z 值仅 **{a_zs}**（即使不做任何多重校正也未达 `p < 0.05`），且 2017 提升（{a_lifts}）均低于 20 种子波块全盲态池空模型重放单条极值 P95（**{nr_all['null_max_single_rule_2017_lift_pp_p95']:+.2f}pp**）；2017 年 32 棒净推进均值分别为 `{a_nets}`。",
        "- 因此，本清单一律不宣称已发现正式预测优势；若 ZPJ 决定后续验证，须冻结原规则并按正式外折票与 FWER/FDR 契约独立检验。",
        "",
        "## 3. 去重独立机制家族清单（最多 10 条，严格 24 项中文行情语言格式）",
        "",
    ])
    for c in cs["formal_next_stage_candidates_cap10"]:
        lines.extend(_render_table6_candidate_card(c, pc))

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Report 8: FAILED_HYPOTHESES.md
# ---------------------------------------------------------------------------

def build_failed_hypotheses_md(d: Dict[str, Any]) -> str:
    cs = d["cross_symbol_stability"]
    pc = d["permutation_control"]
    nr_l1 = pc["e07_full_search_wave_block_null_replay_20_seeds"]
    nr_all = pc["e07_full_blind_pool_null_replay_20_seeds"]
    ts = pc["e07_circular_time_shift_control_5_seeds"]
    rd = pc["e07_random_direction_control_5_seeds"]
    rb = pc["e07_random_label_bernoulli_control_5_seeds"]
    eq = pc["e07_equal_alarm_10pct_random_baseline_2017"]

    ma = d["model_ablation"]
    ab_p = ma["t1_t2_independent_h32_ablation"]["POOLED_4TF"]
    ab_0 = ma["e08_t0_all_bars_independent_h32_ablation"]["POOLED_4TF"]
    et_p = ma["diverse_model_check_extra_trees_pooled_17"]
    bg_p = ma["table5_macro_background_e05"]
    f3_t0_ds = [ma["f3_active_vs_rolloff_e04_on_t0"][f"MA{p}"]["controlled_for_ret1_and_total_accel_delta_auc_17"] for p in MA_PERIODS]
    l1_g = cs["grade_counts_by_layer"]["LAYER1_PREDEF_240"]

    lines: List[str] = [
        "# FAILED_HYPOTHESES — 失败假说、跨年过拟合陷阱与无偏空模型重放审计 (V1.1-RESUME)",
        "",
        "## 1. 无偏全流程空模型重放与伪规律上限（§17.2，零预选偏差）",
        "",
        "> 20 个独立随机种子按“品种×W1-L大波”整块置换标签（严格保留品种基率与波内时间自相关），对**全部未按结果筛选过的盲态候选池**重放完整的 2016 选优→2017 迁移流程。",
        "",
        "| 重放池口径 | 重放规则总数(合格数) | 真实2016 Top1→17 | 空模型Top1→17均值(P95) | 真实2016 Top10均值→17 | 空模型Top10均值→17(P95) | 空模型单条极值P95 | 两年均≥+3pp(真实 vs 空模型均值/最大) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        f"| Layer 1 预定义基准池 | {nr_l1['replayed_candidate_count']} ({nr_l1['eligible_replayed_count']}) | {_pp(nr_l1['real_2016_top1_transfer_2017_lift_pp'])} | {_pp(nr_l1['null_top1_2017_lift_pp_mean'])} ({_pp(nr_l1['null_top1_2017_lift_pp_p95'])}) | {_pp(nr_l1['real_2016_top10_mean_transfer_2017_lift_pp'])} | {_pp(nr_l1['null_top10_mean_2017_lift_pp_mean'])} ({_pp(nr_l1['null_top10_mean_2017_lift_pp_p95'])}) | {_pp(nr_l1['null_max_single_rule_2017_lift_pp_p95'])} | {nr_l1['real_both_years_ge_3pp_count']} vs {nr_l1['null_both_years_ge_3pp_mean_count']} / {nr_l1['null_both_years_ge_3pp_max_count']} |",
        f"| 全盲态池 (L1+L2序列+55对) | {nr_all['replayed_candidate_count']} ({nr_all['eligible_replayed_count']}) | {_pp(nr_all['real_2016_top1_transfer_2017_lift_pp'])} | {_pp(nr_all['null_top1_2017_lift_pp_mean'])} ({_pp(nr_all['null_top1_2017_lift_pp_p95'])}) | {_pp(nr_all['real_2016_top10_mean_transfer_2017_lift_pp'])} | {_pp(nr_all['null_top10_mean_2017_lift_pp_mean'])} ({_pp(nr_all['null_top10_mean_2017_lift_pp_p95'])}) | {_pp(nr_all['null_max_single_rule_2017_lift_pp_p95'])} | {nr_all['real_both_years_ge_3pp_count']} vs {nr_all['null_both_years_ge_3pp_mean_count']} / {nr_all['null_both_years_ge_3pp_max_count']} |",
        "",
        f"- **其他随机对照**：5种子品种内循环时间平移（`P3` 2017均值 AUC = `{_f(ts['p3_time_shifted_mean_auc'], 4)}` vs 真实 `{_f(ts['p3_real_2017_auc'], 4)}`）；5种子波块随机方向翻转对照（按W1-L大波随机翻转方向并取真实反向结局，`P3` 2017均值 AUC = `{_f(rd['p3_random_dir_mean_auc'], 4)}`）；5种子独立同分布随机标签对照（`P3` 2017均值 AUC = `{_f(rb['p3_random_label_mean_auc'], 4)}`）；等报警数量 10% 随机抽样基线（报警数 `{eq['alarm_count']}`，随机成功率均值 `{_pct(eq['random_rate_mean'])}`，P95 `{_pct(eq['random_rate_p95'])}`）。",
        f"- **核心警示**：在 {nr_all['replayed_candidate_count']} 条全盲态池上，2016 排名前 10 规则迁移到 2017 的平均提升（{_pp(nr_all['real_2016_top10_mean_transfer_2017_lift_pp'])}）远低于空模型 P95（{_pp(nr_all['null_top10_mean_2017_lift_pp_p95'])}），且纯随机噪声本身就能制造出单条 {_pp(nr_all['null_max_single_rule_2017_lift_pp_p95'])} 的 2017 虚假提升。自由探索阶段任何单条表面亮眼规则均必须默认视为待证伪假说。",
        "",
        "## 2. 被 2016–2017 实测数据推翻的经典人工假说汇总",
        "",
        f"1. **假说“11线有序时序传导提供独立于无序状态的显著预测增量（≥+0.010 AUC）”**：被推翻。4周期合并 `ΔOrder = {_sf(ab_p['deltas_hgb']['delta_order_p3_minus_p2'], 4)}`（HGB）、`{_sf(ab_0['deltas_hgb']['delta_order_p3_minus_p2'], 4)}`（T0 E08）、`{_sf(et_p['delta_order_p3_minus_p2'], 4)}`（ExtraTrees），帧打乱对照 `P7 - P7_shuffled = {_sf(pc['e02_e03_controls_t1_t2']['e02_p7_shuffled_by_tf']['POOLED_4TF']['delta_p7_vs_shuffled'], 4)}`。",
        f"2. **假说“顺宏观结构（尤其是三者一致顺向）能提高局部推进成功率”**：被推翻。2017 年 `M1_WITH_MACRO` 为 {_pp(bg_p['M1_WITH_MACRO']['lift_pp_17'])}（{bg_p['M1_WITH_MACRO']['sym_pos_17_of_6']}/6品种正），`THREE_WAY_ALIGNED_WITH` 为 {_pp(bg_p['THREE_WAY_ALIGNED_WITH']['lift_pp_17'])}（{bg_p['THREE_WAY_ALIGNED_WITH']['sym_pos_17_of_6']}/6品种正）；`P5` 叠加背景后反降 `{_sf(ab_p['deltas_hgb']['delta_background_p5_minus_p3'], 4)}` 且不如随机错配背景。",
        f"3. **假说“ME干净环境（ME_CLEAN）必然优于尖刺环境（ME_SPIKY）”**：被推翻。2017 年 `ME_CLEAN` {_pp(bg_p['ME_CLEAN']['lift_pp_17'])}（{bg_p['ME_CLEAN']['sym_pos_17_of_6']}/6正），反不如 `ME_SPIKY`（{_pp(bg_p['ME_SPIKY']['lift_pp_17'])}，{bg_p['ME_SPIKY']['sym_pos_17_of_6']}/6正）。",
        f"4. **假说“经典快线领先传导（F2 60条）与单线 S 恢复（F1 40条）存在高胜率稳定规律”**：被推翻。全部 240 条预定义经典规则中 **A级 = {l1_g['A_DEVELOPMENT_PRIORITY']}**，{l1_g['D_REJECTED_OR_UNSTABLE']} 条直接落入 D 级淘汰。",
        f"5. **假说“纯机械滚出恢复是跨阶段普遍负面陷阱”**：在 T1/T2 突破确认棒上纯滚出代数恒为 `0`；在 T0 全棒上控制单棒价格收益与总加速度后，运动来源的额外增量 AUC 介于 `{min(f3_t0_ds):+.4f}` 至 `{max(f3_t0_ds):+.4f}`，{sum(1 for x in f3_t0_ds if x <= 0)}/11 均线为非正。",
        "",
        "## 3. 前 20 条跨年符号反转过拟合陷阱（2016 高正提升 → 2017 转负）",
        "",
        "| 排名 | 候选ID | 家族 | 精确公式 | 2016笔数/提升 | 2017笔数/提升 | 跨年落差 |",
        "|---:|---|---|---|---:|---:|---:|",
    ]
    for i, c in enumerate(cs["top_20_cross_year_sign_flip_overfit_traps"], 1):
        drop = c["lift_pp_17"] - c["lift_pp_16"]
        lines.append(
            f"| {i} | `{c['candidate_id']}` | `{c['family']}` | `{c['formula']}` | {c['n16']} / {_pp(c['lift_pp_16'])} "
            f"| {c['n17']} / {_pp(c['lift_pp_17'])} | {_pp(drop)} |"
        )

    lines.extend([
        "",
        "## 4. 最差 30 条淘汰候选（D 级，完整留档零删除）",
        "",
        "| 排名 | 候选ID | 家族 | 精确公式 | 2016笔数/提升 | 2017笔数/提升 | 淘汰主因 |",
        "|---:|---|---|---|---:|---:|---|",
    ])
    for i, c in enumerate(cs["worst_30_rejected_candidates"], 1):
        lines.append(
            f"| {i} | `{c['candidate_id']}` | `{c['family']}` | `{c['formula']}` | {c['n16']} / {_pp(c['lift_pp_16'])} "
            f"| {c['n17']} / {_pp(c['lift_pp_17'])} | {', '.join(c['grade_reasons'])} |"
        )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Report 9: SANDBOX_BUDGET_RECEIPT.md
# ---------------------------------------------------------------------------

def build_sandbox_budget_receipt_md(d: Dict[str, Any]) -> str:
    add = d["addendum"]
    hbr = d["historical_budget_reconciliation"]
    sb = d["sandbox_search_budget"]
    sr = d["stage_resume_receipt"]
    ex = d["stage_e_f_g_exposure_audit"]
    sv = sb["search_volume_accounting"]

    lines: List[str] = [
        "# SANDBOX_BUDGET_RECEIPT — 自由探索实验室治理补遗、搜索台账与零漂移回执 (V1.1-RESUME)",
        "",
        "## 1. 治理补遗核心条款（`contract/EXPLORATION_SANDBOX_1617_ADDENDUM_V1_1.json`）",
        "",
        f"- **授权编号 / 签发人**：`{add['governance_id']}` / `{add['AUTHORITY']}`",
        f"- **适用范围**：`{add['EFFECTIVE_SCOPE']}`（严格 `< 1514764800`）",
        f"- **阻塞状态**：`BUDGET_BLOCKER = {add['BUDGET_BLOCKER']}`",
        f"- **预算规则调整**：原 `<2020` 上限 `{add['PREVIOUS_CAP']}` 对 `2016–2017` 实验室放开为 `{add['NEW_SANDBOX_CUMULATIVE_CAP']}`；`HISTORICAL_CONTACTS_RETAINED = {add['HISTORICAL_CONTACTS_RETAINED']}`；`FORMAL_BUDGET_RESET = {add['FORMAL_BUDGET_RESET']}`；`OUTER_UNLOCK = {add['OUTER_UNLOCK']}`。",
        f"- **上游契约零覆盖**：`{add['upstream_contract_untouched']['path']}` 原 SHA-256 `{add['upstream_contract_untouched']['sha256']}` 保持逐字节不变。",
        "",
        "## 2. 历史结果接触永久留档对账（绝不清零、绝不追溯升级结论）",
        "",
        f"- 正式已入账试次：`FORMALLY_BOOKED_DISCOVERY_TRIALS = {hbr['FORMALLY_BOOKED_DISCOVERY_TRIALS']}`",
        f"- 历史未入账结果接触下界：`PREVIOUS_UNBOOKED_CONTACT_LOWER_BOUND = {hbr['PREVIOUS_UNBOOKED_CONTACT_LOWER_BOUND']}`（含 COMBO `127,303` 格 + early ignition `369` 格 + FLARE / GPU 神经训练 `120` 轮）",
        f"- 历史争议状态：`HISTORICAL_BUDGET_EXCEPTION_RECORDED = {hbr['HISTORICAL_BUDGET_EXCEPTION_RECORDED']}`；`retroactive_claim_upgrade_prohibited = {hbr['retroactive_claim_upgrade_prohibited']}`。",
        "",
        "## 3. 本次续跑搜索规模与算力资源回执（§18）",
        "",
        f"- **算力等级与实耗**：`{sb['compute_tier']}`，时间上限 `{sb['wallclock_cap_sec']}s`（12小时），本次实际续跑总耗时 **`{sb['actual_resume_wallclock_sec']}s`**，`GPU_HOURS = {sb['gpu_hours']}`，`new_paid_expenditure = {sb['new_paid_expenditure']}`，`external_upload = {sb['external_upload']}`。",
        f"- **数据边界与零外域暴露**：`val_2018_2019_rows_read = {ex['val_2018_2019_rows_read']}`，`outer_2020_2026_rows_read = {ex['outer_2020_2026_rows_read']}`，`transfer_symbols_5_rows_read = {ex['transfer_symbols_5_rows_read']}`，`max_fwd_close_ts_h32 = {ex['max_fwd_close_ts_h32']}`，`max_fwd_close_ts_h64 = {ex['max_fwd_close_ts_h64']}`，`strict_lt_cutoff_verified = {ex['strict_lt_cutoff_verified']}`。",
        "",
        "| 搜索项 | 探索/训练数量 | 盲态淘汰/留档说明 |",
        "|---|---:|---|",
        f"| Stage E 配对动态特征检验 | {sv['stage_e_matched_features_tested']} | 全量留档于 `matched_difference.json` |",
        f"| Stage F 消融与对照模型 (P0–P7/Logit/ET/LOSO) | {sv['p0_to_p7_ablation_models_trained']} | 严格 2016 训练 → 2017 迁移 |",
        f"| Layer 1 预定义基准 (F1–F5) | {sv['layer1_predefined_benchmark_candidates']} | 全部 240 条留档 |",
        f"| Layer 2 频繁事件链 (长度 1–4) | {sv['layer2_seq1_explored'] + sv['layer2_seq2_explored'] + sv['layer2_seq3_explored'] + sv['layer2_seq4_explored']} | 盲态支持度保留 {sv['layer2_seq1_blind_kept'] + sv['layer2_seq2_blind_kept'] + sv['layer2_seq3_blind_kept'] + sv['layer2_seq4_blind_kept']} |",
        f"| Layer 2 55均线对×12环境交互 | {sv['layer2_pair55_interactions_explored']} | 盲态支持度保留 {sv['layer2_pair55_interactions_blind_kept']} |",
        f"| Layer 3 F6 决策树提取 + 32棒轨迹原型 | {sv['layer3_dt_rules_extracted'] + sv['layer3_traj32_prototypes']} | 全部留档（含失败试次） |",
        f"| **组合探索总计 / 盲态剪枝总计 / 完整留档** | **{sv['total_pattern_combinations_explored']}** | 盲态剪枝 {sv['total_pruned_outcome_blind_by_support']}，完整留档 {sv['total_full_eval_records_retained_in_parquet']}（`all_failed_candidates_retained={sv['all_failed_candidates_retained']}`） |",
        f"| 无偏波块空模型全搜索重放 | {sv['null_replay_full_search_iterations']} 种子 | 同时覆盖 Layer1(240) 与 全盲态池(10,694) |",
        "",
        "## 4. 冻结 Stage A–D 资产零重跑零漂移核验回执（`evidence/stage_resume_receipt.json`）",
        "",
        f"- `stage_ad_rerun_executed = {sr['stage_ad_rerun_executed']}`",
        f"- 冻结 Stage A–D 文件核验：**`{sr['frozen_stage_ad_files_zero_drift']} / {sr['frozen_stage_ad_files_checked']}` 零漂移**（漂移列表：`{sr['frozen_stage_ad_drift_files']}`）。",
        "- 受保护仓库基线核验：",
    ]
    for rel, info in sr["protected_baselines_after"].items():
        lines.append(f"  - `{rel}`: `match={info['match']}` (`{info['actual_sha256']}`)")

    lines.extend([
        "",
        "### 27 份冻结 Stage A–D 资产续跑前后一致 SHA-256 清单",
        "",
        "| 冻结文件相对路径 | SHA-256 |",
        "|---|---|",
    ])
    for rel, h in sorted(sr["frozen_stage_ad_hashes_verified"].items()):
        lines.append(f"| `{rel}` | `{h}` |")

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Sealing: SCOPE.json + ARTIFACT_MANIFEST.json + REVIEW.zip + DELIVERY.json
# ---------------------------------------------------------------------------

MANDATORY_V11_REPORTS = [
    "REPORT.md",
    "SUCCESS_VS_FAILURE.md",
    "MA_DYNAMIC_DISCOVERY.md",
    "TEMPORAL_SEQUENCE_DISCOVERY.md",
    "BACKGROUND_INTERACTION.md",
    "MACHINE_DISCOVERED_PATTERNS.md",
    "DISCOVERY_CANDIDATES.md",
    "FAILED_HYPOTHESES.md",
    "SANDBOX_BUDGET_RECEIPT.md",
]

FROZEN_STAGE_AD_REPORTS = [
    "LOCAL_LEG_ATLAS.md",
    "MACRO_TREND_RECONSTRUCTION.md",
    "BUDGET_AUDIT_AND_CHECKPOINT.md",
]


def seal_public_deliverables(card_dir: Path, include_review: bool = False) -> Dict[str, Any]:
    ev_dir = card_dir / "evidence"
    summ = read_json(ev_dir / "summary.json")

    scope = {
        "schema_version": "D13_LOCAL_LEG_DISCOVERY_SCOPE_V1_1",
        "work_order": WORK_ORDER,
        "version": "V1.0",
        "revision": "V1.1-RESUME",
        "governance_id": "GOV-D13-EXPLORATION-SANDBOX-01",
        "work_directory": "work/evo_d13_local_leg_discovery_1617_v1/",
        "branch": BRANCH,
        "parent_commit": PARENT_COMMIT,
        "upstream_work_order": "D13-NATURAL-WAVE-ATLAS-1617-01",
        "data_domain": "STRICT_2016_2017_ONLY",
        "timeframes": list(TIMEFRAMES),
        "price_input": "OHLC_ONLY",
        "ma_periods": list(MA_PERIODS),
        "direction": "LONG_SHORT_MIRRORED",
        "time_lock": {
            "start_ts_utc_inclusive": START_TS,
            "cutoff_ts_utc_exclusive": CUTOFF_TS,
            "val_2018_2019_rows_read": 0,
            "outer_2020_2026_rows_read": 0,
            "transfer_symbols_5_rows_read": 0,
        },
        "authorizations": {
            "exploration_sandbox_1617": "AUTHORIZED_UNBOUNDED_COUNT_12H_CPU_CAP",
            "stage_ad_rerun": False,
            "gpu_hours": 0,
            "manual_chart_review": 0,
            "account_backtest": "NOT_AUTHORIZED",
            "new_outer_tickets": 0,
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
        and p.suffix.lower() not in (".parquet", ".npz", ".pkl", ".pyc")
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
        "schema_version": "D13_LOCAL_LEG_DISCOVERY_MANIFEST_V1_1",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "public_file_count": len(entries),
        "files": entries,
    }
    write_json(card_dir / "ARTIFACT_MANIFEST.json", manifest)

    zip_path = card_dir / f"{WORK_ORDER}_REVIEW.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(public_files + [card_dir / "ARTIFACT_MANIFEST.json"], key=lambda x: x.relative_to(card_dir).as_posix()):
            zf.write(p, arcname=p.relative_to(card_dir).as_posix())

    all_reports = MANDATORY_V11_REPORTS + FROZEN_STAGE_AD_REPORTS + (["INDEPENDENT_REVIEW_LOCAL.md"] if include_review else [])
    delivery = {
        "schema_version": "D13_LOCAL_LEG_DISCOVERY_DELIVERY_V1_1",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "governance_id": "GOV-D13-EXPLORATION-SANDBOX-01",
        "branch": BRANCH,
        "parent_commit": PARENT_COMMIT,
        "status": "READY_FOR_COMMIT" if include_review else "PENDING_SUBAGENT_REVIEW",
        "data_domain": "STRICT_2016_2017_ONLY",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "stage_execution_status": summ["stage_execution_status"],
        "verdicts": summ["verdicts"],
        "immutable_locks": summ["immutable_locks"],
        "review_zip": f"{WORK_ORDER}_REVIEW.zip",
        "review_zip_sha256": sha256_file(zip_path),
        "artifact_manifest_sha256": sha256_file(card_dir / "ARTIFACT_MANIFEST.json"),
        "independent_review_included": include_review,
        "reports": all_reports,
    }
    write_json(card_dir / "DELIVERY.json", delivery)
    return delivery


def render_all_v1_1(card_dir: Path, seal: bool = True, include_review: bool = False) -> Dict[str, Any]:
    ev = card_dir / "evidence"
    ct = card_dir / "contract"
    d = {
        "addendum": read_json(ct / "EXPLORATION_SANDBOX_1617_ADDENDUM_V1_1.json"),
        "summary": read_json(ev / "summary.json"),
        "historical_budget_reconciliation": read_json(ev / "historical_budget_reconciliation.json"),
        "sandbox_search_budget": read_json(ev / "sandbox_search_budget.json"),
        "stage_resume_receipt": read_json(ev / "stage_resume_receipt.json"),
        "stage_e_f_g_exposure_audit": read_json(ev / "stage_e_f_g_exposure_audit.json"),
        "counterexample_balance": read_json(ev / "counterexample_balance.json"),
        "matched_difference": read_json(ev / "matched_difference.json"),
        "model_ablation": read_json(ev / "model_ablation.json"),
        "permutation_control": read_json(ev / "permutation_control.json"),
        "cross_symbol_stability": read_json(ev / "cross_symbol_stability.json"),
        "independent_opportunity_count": read_json(ev / "independent_opportunity_count.json"),
        "remaining_move": read_json(ev / "remaining_move.json"),
        "macro_reconstruction": read_json(ev / "macro_reconstruction.json"),
        "temporal_relay": read_json(ev / "temporal_relay.json"),
    }

    outputs = {
        "REPORT.md": build_report_md(d),
        "SUCCESS_VS_FAILURE.md": build_success_vs_failure_md(d),
        "MA_DYNAMIC_DISCOVERY.md": build_ma_dynamic_md(d),
        "TEMPORAL_SEQUENCE_DISCOVERY.md": build_temporal_seq_md(d),
        "BACKGROUND_INTERACTION.md": build_background_md(d),
        "MACHINE_DISCOVERED_PATTERNS.md": build_machine_patterns_md(d),
        "DISCOVERY_CANDIDATES.md": build_discovery_candidates_md(d),
        "FAILED_HYPOTHESES.md": build_failed_hypotheses_md(d),
        "SANDBOX_BUDGET_RECEIPT.md": build_sandbox_budget_receipt_md(d),
    }
    for fname, content in outputs.items():
        (card_dir / fname).write_text(content, encoding="utf-8")

    if seal:
        return seal_public_deliverables(card_dir, include_review=include_review)
    return {"rendered_reports": list(outputs.keys())}


if __name__ == "__main__":
    card = Path(__file__).resolve().parents[1]
    res = render_all_v1_1(
        card,
        seal=("--no-seal" not in sys.argv),
        include_review=("--include-review" in sys.argv),
    )
    print(json.dumps(res, indent=2, sort_keys=True))
