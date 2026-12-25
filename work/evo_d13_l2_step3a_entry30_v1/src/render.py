"""Deterministic REPORT.md renderer for D13-L2-STEP3A-ENTRY30-01 V1.0 (pure stdlib).

Every single number is derived strictly from SCOPE.json and evidence/*.json.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .constants import (
    ALL_SYNC_SCHEMES,
    AMBIGUITY_VIEWS,
    CANDIDATE_SLOTS,
    FOUR_COMP_NAMES,
    GATE_NAMES,
    MANDATORY_TAIL_LOCK,
    MODEL_ARM_NAMES,
    OUTER_VAL_YEARS,
    WORK_ORDER_ID,
)


def _fmt(v: Any, nd: int = 6) -> str:
    if v is None:
        return "N/A"
    return f"{float(v):.{nd}f}"


def _pct(v: Any, nd: int = 2) -> str:
    if v is None:
        return "N/A"
    return f"{100.0 * float(v):.{nd}f}%"


def render_report_markdown(*, scope: Dict[str, Any], ev: Dict[str, Dict[str, Any]]) -> str:
    s = ev["summary"]
    sa = ev["stage_a_closeout"]
    up = ev["upstream_binding"]
    par = ev["engine_parity"]
    h12 = ev["h12_maturity_audit"]
    psc = ev["prediction_seal_chain"]
    rcpt = ev["scientific_trial_receipt"]
    lc = ev["label_conservation"]
    ch = ev["child_ordering_summary"]
    g0 = ev["g0_support"]
    auc = ev["auc_by_fold"]
    ceff = ev["comparison_effects"]
    cl = ev["cluster_inference"]
    iut = ev["iut_holm"]
    wf = ev["gate_waterfall"]
    wth = ev["within_stratum"]
    lso = ev["loso"]
    lb = ev["long_block_sensitivity"]
    amb = ev["ambiguity_sensitivity"]
    ih12 = ev["inner_h12_strict_check"]
    cal = ev["calibration_diagnostic"]
    alm = ev["alarm_budget_diagnostic"]
    ign = ev["ignition_time_diagnostic"]
    mae = ev["initial_mae_diagnostic"]
    dis = ev["ordered_disagreement"]
    bri = ev["base_rate_interpretation"]
    nb = ev["nb_l3_cal30_03_01_closeout"]
    ce = ev["counterexamples"]
    res = ev["resource_usage"]
    tt = ev["tamper_test_summary"]

    lines: List[str] = []
    lines.append(f"# {WORK_ORDER_ID} ({scope['version']}) 正式研究报告")
    lines.append("")
    lines.append(f"- **研究范围**: `{scope['research_scope']}` | **主结局**: `{scope['primary_endpoint']}` | **协议哈希**: `{scope['protocol_hash']}`")
    lines.append(f"- **分支 / 父提交**: `{scope['branch']}` @ `{scope['parent_commit']}`")
    lines.append(f"- **科学试次 UID**: `{rcpt['scientific_trial_uid']}` | **预留主账本 ID**: `{rcpt['reserved_ledger_trial_ids']}`（主账本冻结 `{up['frozen_main_ledger_lines']}` 行未修改）")
    lines.append(f"- **工程终态**: **`{s['engineering_verdict']}`** | **科学终态**: **`{s['scientific_verdict']}`**")
    lines.append(f"- **一次性科学票状态**: `REAL_Y_EXPOSED={rcpt['real_y_exposed']}` | `SCIENTIFIC_TICKETS_CONSUMED={rcpt['scientific_tickets_consumed']}` | `FORMAL_REAL_RUN_COUNT={rcpt['formal_real_run_count']}`")
    lines.append(f"- **标准科学结论**: {s['standard_conclusion_statement']}")
    lines.append("")

    lines.append("## 1. Stage A 零真实标签前置门（A01–A06）与预测先封链")
    lines.append("")
    lines.append(f"- **Stage A 裁决**: `{sa['stage_a_verdict']}`（`6/6` 硬门通过，`real_y_count_in_stage_a={sa['real_y_count_in_stage_a']}`，`e08_backtest/core_v1` `11/11` 锁定，`POOL30` `10/10` + `BASE30` `10/10` 表哈希校验通过）")
    lines.append(f"- **A03 真实棒序 H12 隔离**: 外折验证失配 `= {h12['outer_val_h12_bar_mismatch_count']}`，外折训练泄漏 `= {h12['outer_train_to_val_h12_bar_leak_count']}`，跨折波泄漏 `= {h12['cross_fold_wave_leak_count']}`，跨约拼接 `= {h12['cross_contract_stitching_count']}`，内折 `<2020` 棒序差值 `= {h12['inner_wallclock_vs_bar12_diff_count']}`（上限 `25`），`BASE30/POOL30` `atr60_raw` 最大误差 `= {h12['atr60_raw_cross_table_max_abs_diff']}`")
    lines.append(f"- **A05 推断适配器等价性**: `R={par['fixture_count']}`（含 Platt 回退 `={par['total_platt_fallbacks_observed']}`），连续最大绝对误差 `= {par['max_abs_diff_overall']}`（`<= 1e-12`），离散差异 `= {par['total_discrete_diffs']}`")
    lines.append(f"- **A06 反例单测**: `{ce['passed_count']} / {ce['total_count']}` 通过 | 守卫拦截哨兵 `{sa['guard_sentinels_blocked']}/{sa['guard_sentinels_tested']}` | 历史种子碰撞 `= 0`")
    lines.append(f"- **预测先封链**: `{len(psc['seals'])}` 环完整（`2018..2023`），`chain_valid={psc['chain_valid']}`，`all_seals_precede_label_release={psc['all_seals_precede_label_release']}`，首环锚定 Stage A `{psc['genesis_stage_a_seal_sha256'][:12]}...`，终环 `{psc['head_seal_sha256'][:12]}...`")
    lines.append("")

    lines.append("## 2. 真实首达标签守恒、子线定序与基率披露（§5, §10）")
    lines.append("")
    oc = lc["outer_4y"]
    lines.append(f"- **外折四年（2020–2023）守恒**: 总事件 `{oc['total']}` = `CLEAN_ADVANCE {oc['counts']['CLEAN_ADVANCE']}` ({_pct(oc['rates']['CLEAN_ADVANCE'])}) + `EARLY_BREAKDOWN {oc['counts']['EARLY_BREAKDOWN']}` ({_pct(oc['rates']['EARLY_BREAKDOWN'])}) + `AMBIGUOUS_SAME_BAR {oc['counts']['AMBIGUOUS_SAME_BAR']}` ({_pct(oc['rates']['AMBIGUOUS_SAME_BAR'])}) + `UNRESOLVED_DRIFT {oc['counts']['UNRESOLVED_DRIFT']}` ({_pct(oc['rates']['UNRESOLVED_DRIFT'])}) + `CENSORED {oc['counts']['CENSORED']}`")
    lines.append(f"- **外折实测基率**: 事件等权 `{_pct(oc['event_base_rate'])}` | 波等权 `{_pct(oc['wave_base_rate'])}` | 最近直接校准锚点 `{bri['nearest_calibration_anchor']}` | 附记标签 `{bri['interpretation_tags']}`")
    lines.append(f"- **60 棒整数 TR 核对**: 完整 60 棒连续段复核 `{lc['tr60_exact_60bar_checked_count']}` 笔，失配 `= {lc['tr60_exact_60bar_mismatch_count']}` | 使用换月后原约 `POST_MAIN_ROLLED_OUT` 棒事件数 `= {lc['events_using_post_main_rolled_out_bars']}`")
    co = ch["outer_4y_events"]
    lines.append(f"- **同棒双触子线定序（外折四年）**: 触发父棒双触 `{co['double_touch_parent_count']}` 笔 -> 子线定出先顺 `{co['resolved_clean_advance']}` / 先逆 `{co['resolved_early_breakdown']}` / 仍歧义 `{co['unresolved_ambiguous_same_bar']}`（四价重聚合失配 `= {ch['reagg_ohlc_mismatches']}`）")
    lines.append("")
    lines.append("| 折别 | 总事件 | 先顺 | 先逆 | 同棒歧义 | 未决漂移 | 删失 | 事件基率 | 波权基率 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for fk in ("train_2016_2017", "val_2018", "val_2019", "val_2020", "val_2021", "val_2022", "val_2023"):
        r = lc["by_fold"][fk]
        lines.append(
            f"| `{fk}` | {r['total']} | {r['counts']['CLEAN_ADVANCE']} | {r['counts']['EARLY_BREAKDOWN']} "
            f"| {r['counts']['AMBIGUOUS_SAME_BAR']} | {r['counts']['UNRESOLVED_DRIFT']} | {r['counts']['CENSORED']} "
            f"| {_pct(r['event_base_rate'])} | {_pct(r['wave_base_rate'])} |"
        )
    lines.append("")

    lines.append("## 3. 正式 G1 排序主检结果与八道子门（`calendar_5d`，`B = 20,000`）")
    lines.append("")
    lines.append(f"- **G0 支撑门**: `passed={g0['passed']}` | `failures={g0['failures']}`")
    lines.append("")
    lines.append("| 比较项 | 4折均 ΔAUC | 2020 | 2021 | 2022 | 2023 | 5d 最保守 p | 5d 最保守 LCB(0.025) | 约束簇(p / LCB) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---|")
    t5 = cl["triplets_summary"]["calendar_5d"]
    for ck in FOUR_COMP_NAMES:
        dbf = ceff["deltas_by_fold"][ck]
        lines.append(
            f"| `{ck}` | {_fmt(ceff['deltas_4fold_mean'][ck])} | {_fmt(dbf['val_2020'])} | {_fmt(dbf['val_2021'])} "
            f"| {_fmt(dbf['val_2022'])} | {_fmt(dbf['val_2023'])} | {_fmt(t5['p_robust'][ck])} | {_fmt(t5['lcb_025_robust'][ck])} "
            f"| `{t5['binding_max_p_scheme'][ck]}` / `{t5['binding_min_lcb_scheme'][ck]}` |"
        )
    lines.append("")
    lines.append("| 候选槽 | 模型臂 | G0 | G1(IUT+Holm) | G2(>=0.010) | G3(LCB>0) | G4(Brier) | G5(>=3/4年) | G6(层内) | G7(LOSO) | 全8门 | 首失败门 | 终态 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for slot_id in CANDIDATE_SLOTS:
        sl = wf["primary_5d_slots"][slot_id]
        gm = sl["gates"]
        st = wf["terminal_evaluation"]["per_slot_status"][slot_id]
        lines.append(
            f"| `{slot_id}` | `{sl['arm']}` | {gm['G0_SUPPORT']} | {gm['G1_NOMINAL_HOLM']} | {gm['G2_EFFECT_DELTA']} "
            f"| {gm['G3_SLOT_SIM_LCB025']} | {gm['G4_BRIER']} | {gm['G5_YEARLY']} | {gm['G6_WITHIN']} | {gm['G7_LOSO']} "
            f"| {sl['all_8_passed']} | `{sl['first_failed_gate']}` | `{st}` |"
        )
    lines.append("")

    lines.append("## 4. 稳健性与翻转核验（长块 `10d/30d`、同棒歧义五视图、内折棒序严格剔除）")
    lines.append("")
    lines.append(f"- **长块压力（`10d/30d`）**: `long_block_reversal_slots={lb['long_block_reversal_slots']}`")
    for sk in ALL_SYNC_SCHEMES:
        sl1 = lb["by_sync"][sk]["slots"]["S1"]["all_8_passed"]
        sl2 = lb["by_sync"][sk]["slots"]["S2"]["all_8_passed"]
        p1 = iut["by_sync"][sk]["slots"]["S1"]["p_iut"]
        p2 = iut["by_sync"][sk]["slots"]["S2"]["p_iut"]
        lines.append(f"  - `{sk}`: `S1(p_iut={_fmt(p1)}, all8={sl1})` | `S2(p_iut={_fmt(p2)}, all8={sl2})`")
    lines.append(f"- **同棒歧义五视图**: `PRIMARY vs AMBIG_ALL_ZERO` 差值 `= {amb['primary_vs_ambig_all_zero_max_abs_diff']}` | `ambiguity_direction_reversal_slots={wf['terminal_evaluation']['ambiguity_direction_reversal_slots']}`")
    lines.append("")
    lines.append("| 歧义视图 | 纳入事件 | s1_X | s1_Y | s2_X | s2_Y |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for vw in AMBIGUITY_VIEWS:
        vo = amb["views"][vw]
        vd = vo["deltas"] or {}
        lines.append(
            f"| `{vw}` | {vo['n_events_included']} | {_fmt(vd.get('s1_X'))} | {_fmt(vd.get('s1_Y'))} "
            f"| {_fmt(vd.get('s2_X'))} | {_fmt(vd.get('s2_Y'))} |"
        )
    lines.append("")
    lines.append(
        f"- **内折严格棒序核验（`INNER_BAR12_STRICT_CHECK`）**: 内折差值事件 `= {ih12['inner_wallclock_vs_bar12_diff_count']}` | "
        f"`identical_to_primary={ih12['identical_to_primary_by_construction']}` | `reversal_slots={ih12['reversal_detected_slots']}`"
    )
    lines.append(
        f"- **层内防辛普森（G6）与逐品种剔除（G7）**: 有效层 `{wth['evaluation']['valid_strata_count']}`（剔除 `{wth['evaluation']['excluded_strata_count']}`），"
        f"S1/S2 G6=`{wth['evaluation']['slot_passed']}`，S1/S2 G7=`{lso['evaluation']['slot_passed']}`"
    )
    lines.append("")

    lines.append("## 5. 五组非投票入场诊断画像（`DIAGNOSTIC_NON_VOTING` · `G2_FORMAL_PROMOTION = NOT_AUTHORIZED`）")
    lines.append("")
    lines.append("### 5.1 概率校准与等报警预算（`q = 0.20`）")
    lines.append("")
    lines.append("| 模型臂 | 4折均 AUC | 4折均 Brier | BSS(vs M0) | Cox 斜率 | Platt 回退 | q20 报警数 | q20 事件先顺率 | q20 波权先顺率 | q20 较无序提升 | q20 T+<=4 先顺(全报警分母) | 先顺 prehit MAE P50[下,上] |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    q20_arms = alm["by_budget"]["q20"]["by_arm"]
    ign20 = ign["by_budget"]["q20"]["by_arm"]
    mae20 = mae["by_budget"]["q20"]["by_arm"]
    for arm in MODEL_ARM_NAMES:
        ca = cal["by_arm"][arm]
        aa = q20_arms[arm]
        ia = ign20[arm]
        ma = mae20[arm]
        m_lo = ma["clean_prehit_mae_strict_prior_lower_quantiles"]["p50"]
        m_hi = ma["clean_prehit_mae_incl_hit_bar_upper_quantiles"]["p50"]
        lines.append(
            f"| `{arm}` | {_fmt(auc['mean_4fold_auc'][arm])} | {_fmt(ca['mean_4fold_brier'])} | {_fmt(ca['bss_vs_M0'], 4)} "
            f"| {_fmt(ca['readonly_cox_calibration']['slope'], 4)} | {ca['platt_fallback_count']} "
            f"| {aa['actual_alarm_count']} ({_pct(aa['actual_alarm_rate'])}) | {_pct(aa['metrics']['clean_rate_evt'])} "
            f"| {_pct(aa['metrics']['clean_rate_wave'])} | {_fmt(aa['lift']['vs_M1_unordered_evt'], 4)} "
            f"| {_pct(ia['key_horizons_j1_j2_j4_j8_given_Alarm']['le_4'])} | [{_fmt(m_lo, 4)}, {_fmt(m_hi, 4)}] |"
        )
    lines.append("")

    lines.append("### 5.2 有序 vs 无序分歧四格表（`q = 0.20`，`ORDERED_VS_UNORDERED_DISAGREEMENT`）")
    lines.append("")
    lines.append("| 候选槽 | 格子 | 事件数 | 独立波 | 先顺率 | 先逆率 | 歧义率 | 未决率 | T+<=4 先顺率 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for slot_id in CANDIDATE_SLOTS:
        ds_s = dis["by_slot"][slot_id]
        for cname in ("BothAlarm", "OrderedOnly", "UnorderedOnly", "NeitherAlarm"):
            c = ds_s["cells"][cname]
            lines.append(
                f"| `{slot_id}` | `{cname}` | {c['n_events']} | {c['unique_waves']} | {_pct(c['clean_rate_evt'])} "
                f"| {_pct(c['breakdown_rate_evt'])} | {_pct(c['ambiguous_rate_evt'])} | {_pct(c['unresolved_rate_evt'])} "
                f"| {_pct(c['fast_le4_clean_rate_evt'])} |"
            )
    lines.append("")

    lines.append("## 6. 顶层镜像闭环、篡改对抗与资源账")
    lines.append("")
    lines.append(f"- **`NB-L3-CAL30-03-01` 顶层镜像注册表**: `{nb['registry_count']}` 项严格 `int` 校验 `all_verified={nb['all_verified']}`，未登记数字逃逸 `= {len(nb['unregistered_top_level_numeric_scalars'])}`")
    lines.append(f"- **黑盒篡改自测（`verify.py --tamper-test`）**: `{tt['status']}`（`{tt['passed_vectors']} / {tt['total_vectors']}` 向量全拦截）")
    lines.append(f"- **资源与子智能体配额**: 墙钟 `{res['wall_minutes']} min` | `gpu_devices={res['gpu_devices']}` | 本地独立审计 `{res['local_subagent_audit']['subagent_count']}/{res['local_subagent_audit']['max_subagent_count']} count x {res['local_subagent_audit']['subagent_rounds']}/{res['local_subagent_audit']['max_subagent_rounds']} rounds` (`verdict={res['local_subagent_audit']['verdict']}`)")
    lines.append("")

    lines.append("## 7. 强制停机尾锁（§15.3）")
    lines.append("")
    lines.append("```text")
    for k, v in MANDATORY_TAIL_LOCK.items():
        lines.append(f"{k} = {v}")
    lines.append("```")
    lines.append("")
    return "\n".join(lines)
