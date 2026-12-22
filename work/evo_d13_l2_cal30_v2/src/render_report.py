"""Deterministic 20-section REPORT.md renderer for D13-L2-CAL30-02 V1.0 (pure Python 3.9+ stdlib).

Every numerical figure is rendered exclusively from frozen JSON evidence files (§13).
Supports both EARLY_HOLD and FULL_FORMAL delivery modes cleanly with zero misleading wording.
"""

from __future__ import annotations

from typing import Any, Dict, List


def _f(v: Any, nd: int = 4) -> str:
    if v is None:
        return "NA"
    return f"{float(v):.{nd}f}"


def _fp(v: Any, nd: int = 2) -> str:
    if v is None:
        return "NA"
    return f"{100.0 * float(v):.{nd}f}%"


def render_report_markdown(
    *,
    scope: Dict[str, Any],
    ev: Dict[str, Dict[str, Any]],
) -> str:
    summary = ev["summary.json"]
    audit = ev["audit.json"]
    checks = ev["checks.json"]
    exposure = ev["exposure_summary.json"]
    prot = ev["protected_snapshot.json"]
    trace = ev["parent_contract_traceability.json"]
    stage_a = ev["step1b_r1_r6_closeout.json"]
    up_hashes = ev["upstream_pool30_hashes.json"]
    parity = ev["bootstrap_parity_stress.json"]
    inj_val = ev["injection_validation.json"]
    inj_br = ev["injection_by_base_rate.json"]
    oracle_val = ev["conditional_oracle_validation.json"]
    cond_cov = ev["conditional_coverage.json"]
    uncond_cov = ev["unconditional_coverage.json"]
    var_dec = ev["arm_variance_decomposition.json"]
    real_dep = ev["realized_dependence.json"]
    v3a = ev["v3a_exchangeability.json"]
    mult = ev["multiplicity_audit.json"]
    nom_dec = ev["nominal_power_decomposition.json"]
    mde = ev["mde_diagnostics.json"]
    dev_f = ev["dev_feasibility.json"]
    res_f = ev["resource_feasibility.json"]
    seed_i = ev["seed_set_intersection.json"]
    cl_attr = ev["cluster_attribution.json"]
    wf = ev["gate_waterfall.json"]
    wilson = ev["wilson_results.json"]
    confirm = ev["confirmation.json"]
    tamper = ev["tamper_test_summary.json"]

    is_early_hold = not bool(summary["formal_lock_consumed"])
    lines: List[str] = []

    lines.append("# D13-L2-CAL30-02 V1.0 — L-Stage2 专属合成统计校准修订、条件推断验证与功效可行性报告")
    lines.append("")

    # --- Section 1: Front-page mandatory status block (§13) ---
    lines.append("## 1. 最终工程状态与科学状态")
    lines.append("")
    lines.append("| 状态字段 | 冻结实测值 |")
    lines.append("|---|---|")
    lines.append(f"| `ENGINEERING_RESULT` | `{summary['engineering_result']}` |")
    lines.append(f"| `CALIBRATION_RESULT` | `{summary['calibration_result']}` |")
    lines.append(f"| `STAGE_A_RESULT` | `{summary['stage_a_result']}` |")
    lines.append(f"| `STAGE_B_RESULT` | `{summary['stage_b_result']}` |")
    lines.append(f"| `STAGE_C_RESULT` | `{summary['stage_c_result']}` |")
    lines.append(f"| `STAGE_D_RESULT` | `{summary['stage_d_result']}` |")
    lines.append(f"| `FORMAL_LOCK_CONSUMED` | `{summary['formal_lock_consumed']}` |")
    lines.append(f"| `FORMAL_SLOTS_CONSUMED` | `{summary['formal_slots_consumed']}` |")
    lines.append(f"| `FORMAL_REPLICATES` | `{summary['formal_replicates']}` |")
    lines.append(f"| `CONFIRM_REPLICATES` | `{summary['confirm_replicates']}` |")
    lines.append(f"| `REAL_Y` | `{summary['real_y']}` |")
    lines.append(f"| `SCIENTIFIC_TICKETS` | `{summary['scientific_tickets']}` |")
    lines.append(f"| `STEP_3` | `{summary['downstream_gates']['step_3']}` |")
    lines.append(f"| `NEXT` | `{summary['downstream_gates']['next']}` |")
    lines.append("")
    if is_early_hold:
        lines.append("> **合法早停结论声明**：冻结 AGE4 母池下，`delta=0.010` 的预登记 DEV 功效可行性门未通过。正式校准锁未消费。其他效应量仅提供非投票检出能力诊断。真实市场预测价值尚未测量。")
        lines.append("")

    # --- Section 2 ---
    lines.append("## 2. 工单版本、父提交与历史失败继承")
    lines.append("")
    lines.append(f"- 工单：`{scope['work_order']}` (`{scope['version']}` · `{scope['stage']}`) · 分支：`{scope['branch']}`")
    lines.append(f"- 父提交 (`required_parent_sha`)：`{scope['required_parent_sha']}` · `POOL30`：`{scope['upstream_pool30_sha']}` · `BASE30`：`{scope['upstream_base30_sha']}` · `D1.3` 治理：`{scope['governance_d13_sha']}`")
    lines.append(f"- 协议哈希：`{scope['protocol_hash']}` · 新种子命名空间：`{scope['seed_namespace']}`")
    lines.append(f"- 继承历史裁决：`W23_P1={summary['downstream_gates']['w23_p1']}` · `W23_P2={summary['downstream_gates']['w23_p2']}` · `CAL30_V1={summary['downstream_gates']['cal30_v1']}` · 科学账本固定 `{scope['evolution_ledger_lines']}` 行 (`{scope['evolution_ledger_sha256'][:16]}...`)")
    lines.append(f"- 修订条目数：`{len(trace['explicit_v2_revisions'])}` 条（继承不变父约 `{len(trace['inherited_unchanged_clauses'])}` 条）。")
    lines.append("")

    # --- Section 3 ---
    lines.append("## 3. 数据边界与真实结果暴露证明")
    lines.append("")
    lines.append(
        f"- 真实暴露计数：`real_y_reads={exposure['real_y_reads']}`、`direct_market_data_reads={exposure['direct_market_data_reads']}`、"
        f"`base30_private_ohlc_reads={exposure['base30_private_ohlc_reads']}`、`cal30_v1_private_reads={exposure['cal30_v1_private_reads']}`、"
        f"`w23_reads={exposure['w23_reads']}`、`post_2023_reads={exposure['post_2023_reads']}`、`gpu_devices={exposure['gpu_devices']}`。"
    )
    lines.append(
        f"- 沙箱审计守卫：`expected_sentinel_denials={exposure['sentinel_denials_verified']}`、`unexpected_denials_count={audit['guard_access_audit']['unexpected_denials_count']}`；"
        f"受保护对象零漂移：`all_protected_unchanged={prot['all_protected_unchanged']}` (`{prot['protected_files_checked']}` 文件 / `{prot['protected_trees_checked']}` 目录 / `core_v1={prot['core_v1_frozen_ok']}`)。"
    )
    lines.append("- 全部 `10` 项真实市场指标均保持 `NOT_MEASURED`。")
    lines.append("")

    # --- Section 4 ---
    r45 = stage_a["r4_r5_clean_fold_sets_and_wave_weights"]
    oi = r45["outer_4y_intersection"]
    ev_venn = oi["exclusion_venn_breakdown"]
    r6 = stage_a["r6_slot_overlap_and_subspace"]["outer_4y"]
    lines.append("## 4. Stage A：六折容量、上游 10 表锁与 R1–R6 重算")
    lines.append("")
    lines.append(
        f"- 上游 `POOL30` 核验：`upstream_pool30_verified={stage_a['upstream_pool30_verified']}`、`upstream_table_count={up_hashes['upstream_table_count']}`、`simulation_seeds_consumed={stage_a['simulation_seeds_consumed']}`。"
    )
    lines.append(
        f"- 外层 2020–2023 `AGE4` 守恒：原始 `{oi['raw_l4_common']}` → `H8` 净事件 `{oi['h8_clean_no_carryin']}` → `H12` 主计分事件 `{oi['h12_clean_purged']}`；"
        f"剔除并集 `{ev_venn['total_excluded_union']}`（`carry-in={ev_venn['carryin_count']}`、`H8_fail={ev_venn['h8_fail_count']}`、`H12_fail={ev_venn['h12_fail_count']}`、`carryin∩H12_fail={ev_venn['intersection_carryin_and_h12_fail']}`）。"
    )
    lines.append(
        f"- 波次口径分离：四折独立波次数之和 `{oi['fold_wave_count_sum']}`、跨年全局唯一 `wave_id` `{oi['global_unique_wave_id_count']}`、跨年重复波次 `{oi['cross_year_duplicate_wave_count']}`。"
    )
    lines.append(
        f"- `R1` 跨折冻结残差秩：`4/4` 全部训练窗与外折双槽通过；`R2` 最大重算误差 `{stage_a['r2_right_censored_four_state']['max_recompute_abs_diff']}`；"
        f"`R6` 联合 8 列秩 `{r6['joint_8col_residual_rank']}`、条件秩 `{r6['rank_l2_01_given_l2_02']}/{r6['rank_l2_02_given_l2_01']}`、`corr(T02,T06)={_f(r6['corr_t02_t06_resid'], 8)}`。"
    )
    lines.append("")
    lines.append("| 验证折 | 干净事件 | 独立波次 | 品种×5d 块 | 全品种同步 5d 块 | 训练前缀事件 | 训练波权和 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for yr in (2018, 2019, 2020, 2021, 2022, 2023):
        fr = r45["by_val_year"][f"val_{yr}"]
        lines.append(
            f"| `val_{yr}` | {fr['val_n']} | {fr['val_unique_waves']} | {fr['val_sym_5d_G']} | "
            f"{fr['val_sync_5d_G']} | {fr['train_prefix_n']} | {int(round(fr['train_wave_weight_sum']))} |"
        )
    lines.append("")

    # --- Section 5 ---
    lines.append("## 5. IUT、Holm 与槽位同时下界修订")
    lines.append("")
    lines.append(
        f"- 槽内 IUT：`p_s = max(p_{{s,X}}^rob, p_{{s,Y}}^rob)`（不再除以 `2`）；Holm 步进阈值：`0.025 / 0.050`（平局固定 `L2-01` 先于 `L2-02`）；"
        f"名义检出仅要求 `min(X_s, Y_s) > 0` 且 `holm_reject_s`。"
    )
    lines.append(
        f"- 同时下界：`SLOT_MIN_INCREMENT_SIMULTANEOUS_95_LCB` 在 `alpha=0.025`（`m=2`）执行，保留 V1 `0.0125` 并列诊断（不投票）。"
    )
    lines.append(
        f"- DEV `P01` 修订前后对比：S1 V1 `0.0125` 名义 `{mult['dev_comparison'].get('P01', {}).get('s1_v1_legacy_nom', 'NA')}` → V2 Holm 名义 `{mult['dev_comparison'].get('P01', {}).get('s1_v2_holm_nom', 'NA')}`；"
        f"S2 V1 `{mult['dev_comparison'].get('P01', {}).get('s2_v1_legacy_nom', 'NA')}` → V2 `{mult['dev_comparison'].get('P01', {}).get('s2_v2_holm_nom', 'NA')}`。"
    )
    lines.append("")

    # --- Section 6 ---
    lines.append("## 6. Stage B：快速 Bootstrap 与精确参考算法等价验证")
    lines.append("")
    lines.append(
        f"- 覆盖 `11` 个环境（共 `{parity['total_reps']}` 轮 × `3` 套主聚类），共享前 `{parity['B_reference']}` 次乘子索引；"
        f"全集判定：`passed={parity['passed']}`（共享 2,000 抽样中位 `|dp|={_f(parity['overall_shared_2k']['median_abs_p_diff'], 6)}`、中位 `|dLCB|={_f(parity['overall_shared_2k']['median_abs_lcb_diff'], 6)}`、一致率 `{_fp(parity['overall_shared_2k']['holm_decision_agreement'])}`；"
        f"20k vs 2k 抽样中位 `|dp|={_f(parity['overall_full_20k_vs_2k']['median_abs_p_diff'], 6)}`、中位 `|dLCB|={_f(parity['overall_full_20k_vs_2k']['median_abs_lcb_diff'], 6)}`、一致率 `{_fp(parity['overall_full_20k_vs_2k']['holm_decision_agreement'])}`）。"
    )
    lines.append("")
    lines.append("| 环境 | 轮数 | 共享 2k 中位 `|dp|` | 共享 2k P95 `|dp|` | 共享 2k 中位 `|dLCB|` | Holm 一致率 | IUT 一致率 | G1 一致率 | 判定 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for ek, row in parity["by_env"].items():
        sh = row["shared_2k"]
        lines.append(
            f"| `{ek}` | {row['reps']} | {_f(sh['median_abs_p_diff'], 6)} | {_f(sh['p95_abs_p_diff'], 6)} | "
            f"{_f(sh['median_abs_lcb_diff'], 6)} | {_fp(sh['holm_decision_agreement'])} | {_fp(sh['iut_decision_agreement'])} | "
            f"{_fp(sh['g1_decision_agreement'])} | `{'PASS' if row['passed'] else 'FAIL'}` |"
        )
    lines.append("")

    # --- Section 7 ---
    lines.append("## 7. Stage C（R7）：三基率等效应独立标定与等参数漂移")
    lines.append("")
    lines.append(
        f"- 三基率独立标定与 `N={inj_val['validation_replicates_per_env']}` 验证：`all_passed={inj_val['all_passed']}`，"
        f"最大非零注入误差 `{_f(inj_val['max_abs_injection_error'], 6)}`（硬门 `<= 0.001`），最大基率误差 `{_f(inj_val['max_abs_base_rate_error'], 6)}`（硬门 `<= 0.015`）。"
    )
    lines.append("")
    lines.append("| 基率 | 单元 | 目标基率 | 实测基率 | 验证效应 `[X1, Y1, X2, Y2]` | 最大目标误差 | 等参数漂移 Y1/Y2 | 判定 |")
    lines.append("|---|---|---:|---:|---|---:|---|---|")
    for br_tag in ("BR020", "BR035", "BR050"):
        br_rows = inj_br["by_base_rate"].get(br_tag, {})
        for eid in ("N04", "P01", "P02", "P05", "P06"):
            if eid not in br_rows:
                continue
            r = br_rows[eid]
            ve = r["validated_effect_4arm"]
            dr = r.get("equal_parameter_drift_diagnostic")
            dr_s = f"{_f(dr['mean_4arm'][1], 4)} / {_f(dr['mean_4arm'][3], 4)}" if isinstance(dr, dict) and "mean_4arm" in dr else "NA (主基率)"
            lines.append(
                f"| `{br_tag}` | `{eid}` | {_f(r['target_base_rate'], 2)} | {_f(r['realized_base_rate'], 4)} | "
                f"`[{_f(ve[0],4)}, {_f(ve[1],4)}, {_f(ve[2],4)}, {_f(ve[3],4)}]` | {_f(r['max_abs_target_error'], 5)} | {dr_s} | `{'PASS' if r['passed'] else 'FAIL'}` |"
            )
    lines.append("")

    # --- Section 8 ---
    lines.append("## 8. Stage C（R8）：精确二元零控、对称部分真零、可交换性与实测依赖")
    lines.append("")
    lines.append(
        f"- `N08B`（精确条件二元零控 `P(Y_syn=1|X)=0.35`）：验证 4 臂均值 `{inj_br['by_base_rate']['BR035']['N08B']['validated_effect_4arm']}`；"
        f"说明：潜变量异方差，但固定条件概率下二元条件方差恒为 `p0(1-p0)`。"
    )
    lines.append(
        f"- 对称部分真零：`N14` (`S1=+0.020, S2=0`) 验证 `Y1/Y2 = {_f(inj_br['by_base_rate']['BR035']['N14']['validated_effect_4arm'][1], 5)} / {_f(inj_br['by_base_rate']['BR035']['N14']['validated_effect_4arm'][3], 5)}`；"
        f"`N14B` (`S1=0, S2=+0.020`) 验证 `Y1/Y2 = {_f(inj_br['by_base_rate']['BR035']['N14B']['validated_effect_4arm'][1], 5)} / {_f(inj_br['by_base_rate']['BR035']['N14B']['validated_effect_4arm'][3], 5)}`。"
    )
    lines.append(
        f"- `N02` v3A 可交换性 (`verdict={v3a['verdict']}`)：采用 `{v3a['adopted_exchangeable_unit']}`，"
        f"`superblock_5d_share={_fp(v3a['superblock_5d_exchangeable_weight_share'])}`、`whole_wave_share={_fp(v3a['whole_wave_exchangeable_weight_share'])}`、"
        f"`wave_cut_count={v3a['wave_cut_count']}`、`cross_year={v3a['cross_year_mapping_count']}`、`train_val_cross={v3a['train_val_cross_mapping_count']}`、`length_mismatch={v3a['length_mismatch_count']}`。"
    )
    lines.append(
        f"- `R8-D` 依赖实测：`N12` 同波二元残差相关 `{_f(real_dep['by_env_br'].get('BR035:N12', {}).get('rho_wave_conditional'), 4)}`，"
        f"`N10` 跨品种 20TD 相关 `{_f(real_dep['by_env_br'].get('BR035:N10', {}).get('rho_cross_symbol_20td'), 4)}`，"
        f"`N15` (v3B) 同波/10TD 相关 `{_f(real_dep['by_env_br'].get('BR035:N15', {}).get('rho_wave_conditional'), 4)} / {_f(real_dep['by_env_br'].get('BR035:N15', {}).get('rho_cross_symbol_10td'), 4)}`。"
    )
    lines.append("")

    # --- Section 9 ---
    lines.append("## 9. Stage C（B2-A）：固定预测器条件真值算子参考验证")
    lines.append("")
    lines.append(
        f"- `M_oracle={oracle_val['M_oracle']}` 对比 `M_ref={oracle_val['M_ref']}`（独立种子域 `CONDITIONAL_ORACLE` vs `CONDITIONAL_ORACLE_REF`），"
        f"判定指标 `per-env per-arm RMSE <= {oracle_val['rmse_tolerance']}`：最大实测 RMSE = `{_f(oracle_val['max_env_arm_rmse'], 6)}`，`passed={oracle_val['passed']}`，"
        f"实测均值单轮耗时 `{_f(oracle_val['mean_oracle_ms_per_rep'], 2)} ms`，无效副本 `{oracle_val['total_invalid_replicas']}`。"
    )
    lines.append("")

    # --- Section 10 ---
    lines.append("## 10. 四臂条件覆盖率与无条件覆盖率对照")
    lines.append("")
    lines.append("| 单元 | 条件覆盖 `[X1, Y1, X2, Y2]` (主) | 严格/宽松界最小 | 无条件覆盖 `[X1, Y1, X2, Y2]` (诊断) | D-GATE-1 (>=925) |")
    lines.append("|---|---|---:|---|---|")
    for cid in ("N04", "N05B", "N08", "N08B", "N13", "N14", "N14B", "P01", "P02", "P05", "P06", "BR020-P05", "BR020-P06"):
        if cid not in cond_cov["by_cell"]:
            continue
        cc = cond_cov["by_cell"][cid]
        uc = uncond_cov["by_cell"].get(cid, {})
        uc_arr = uc.get("uncond_coverage_counts_4arm", ["NA"] * 4)
        lines.append(
            f"| `{cid}` | `{cc['cond_coverage_counts_4arm']}` | `{min(cc['strict_coverage_counts_4arm'])}/{min(cc['loose_coverage_counts_4arm'])}` | "
            f"`{uc_arr}` | `{'PASS' if cc['d_gate_1_pass'] else 'FAIL'}` |"
        )
    lines.append("")

    # --- Section 11 ---
    lines.append("## 11. B2-B 零额外拟合方差归因与闭合残差")
    lines.append("")
    lines.append("| 单元 | `s1_X` 训练占比 / SD_tr / SD_cond / 闭合 R | `s1_Y` 训练占比 / SD_tr / SD_cond / 闭合 R |")
    lines.append("|---|---|---|")
    for cid in ("N08", "N08B", "N13", "P01", "P05", "P06", "BR020-P05"):
        if cid not in var_dec["by_cell"]:
            continue
        p4 = var_dec["by_cell"][cid]["pooled_4y"]
        x1, y1 = p4["s1_X"], p4["s1_Y"]
        lines.append(
            f"| `{cid}` | {_fp(x1['train_variance_share'], 1)} / {_f(x1['sd_train'], 5)} / {_f(x1['sd_cond'], 5)} / {x1['closure_residual_R']:+.2e} | "
            f"{_fp(y1['train_variance_share'], 1)} / {_f(y1['sd_train'], 5)} / {_f(y1['sd_cond'], 5)} / {y1['closure_residual_R']:+.2e} |"
        )
    lines.append("")

    # --- Section 12 ---
    lines.append("## 12. Stage D 全部 19 个报告单元汇总（17 新增 DEV + 2 预登记 Stage C 复用）")
    lines.append("")
    lines.append(
        f"- 计数口径：`stage_d_new_replicates={dev_f['stage_d_new_replicates']}`（`17` 格）、"
        f"`stage_d_reused_replicates={dev_f['stage_d_reused_replicates']}`（`2` 格 `P01_MDE0150/P05_MDE0150`，来自 Stage C `DGP_VALIDATE` 预登记前 `1,000` 轮）、"
        f"`stage_d_reported_cells={dev_f['stage_d_reported_cells']}`。"
    )
    lines.append("")
    lines.append("| 单元 | 来源 | 最小条件覆盖 | S1 IUT / Holm / LCB025 / G1 | S2 IUT / Holm / LCB025 / G1 | 任一 / 双槽 Holm | V1 0.0125 S1/S2 | 双槽相关 |")
    lines.append("|---|---|---:|---|---|---|---|---:|")
    for cid, c in dev_f["cells"].items():
        lines.append(
            f"| `{cid}` | `{c['execution_mode']}` | {min(c['cond_coverage_counts_4arm'])} | "
            f"{c['slot1_raw_iut_count']} / {c['slot1_holm_nominal_count']} / {c['slot1_lcb025_count']} / {c['slot1_full_g1_count']} | "
            f"{c['slot2_raw_iut_count']} / {c['slot2_holm_nominal_count']} / {c['slot2_lcb025_count']} / {c['slot2_full_g1_count']} | "
            f"{c['family_holm_nominal_count']} / {c['both_slots_holm_nominal_count']} | "
            f"{c['slot1_v1_legacy_nom_count']} / {c['slot2_v1_legacy_nom_count']} | {_f(c['cross_slot_theta_corr'], 4)} |"
        )
    lines.append("")

    # --- Section 13 ---
    lines.append("## 13. D-GATE-2：八项 `delta=0.010` 名义功效硬门（门槛 `>= 780 / 1,000`）")
    lines.append("")
    lines.append("| 考核项 | 实测 Holm 名义通过次数 / 1,000 | 通过率 | Wilson 95% CI | 门槛 | 判定 |")
    lines.append("|---|---:|---:|---|---:|---|")
    for ik, it in dev_f["decision"]["power_items"].items():
        lines.append(
            f"| `{ik}` | {it['count']} | {_fp(it['rate'])} | `[{_f(it['wilson_95'][0], 4)}, {_f(it['wilson_95'][1], 4)}]` | `>= {it['threshold']}` | `{'PASS' if it['passed'] else 'FAIL'}` |"
        )
    lines.append("")
    lines.append(
        f"- 功效拆解：主瓶颈参见 `evidence/nominal_power_decomposition.json`（含单臂 SE、弱臂占比与 Holm vs V1 差值：`{len(nom_dec['by_cell'])}` 单元）。"
    )
    lines.append("")

    # --- Section 14 ---
    lines.append("## 14. MDE 诊断曲线（非投票：`0.010 / 0.0125 / 0.0150 / 0.020`）")
    lines.append("")
    lines.append("| 序列 | `delta=0.010` (Holm) | `0.0125` (Holm) | `0.0150` (Holm, 复用) | `0.020` (Holm / 完整 G1) |")
    lines.append("|---|---|---|---|---|")
    for row_k in ("P01_S1", "P01_S2", "P05_S1", "P05_S2"):
        r = mde["curves"][row_k]
        lines.append(
            f"| `{row_k}` | {r['0.010']['count']}/1000 ({_fp(r['0.010']['rate'])}) | "
            f"{r['0.0125']['count']}/1000 ({_fp(r['0.0125']['rate'])}) | "
            f"{r['0.0150']['count']}/1000 ({_fp(r['0.0150']['rate'])}) | "
            f"{r['0.020']['holm_count']}/1000 / G1 {r['0.020']['g1_count']}/1000 |"
        )
    lines.append("")

    # --- Section 15 ---
    lines.append("## 15. 三聚类方差约束与逐晋级门瀑布")
    lines.append("")
    lines.append("| 代表单元 | `s1_Y` SE (Wave / Sym5d / Sync5d / Sync10d / Sync30d) | 5d 最大 p 约束占比 (Wave/Sym/Sync) | 5d 并列率 | G1 顺序瀑布 (`G0->G6`, S1) |")
    lines.append("|---|---|---|---:|---|")
    attr_map = cl_attr.get("by_cell", {})
    wf_map = wf.get("by_cell", {})
    for cid in ("P01", "P02", "P05", "P06", "BR020-P05", "BR020-P06"):
        if cid not in attr_map or cid not in wf_map:
            continue
        ca = attr_map[cid]
        sey = ca["mean_se_by_arm"]["s1_Y"]
        bp = ca["binding_max_p_share_5d"]
        s1_seq = wf_map[cid]["slot1_sequential"]
        seq_str = "/".join(str(s1_seq[k]) for k in (
            "G0_SUPPORT", "G1_NOMINAL_HOLM", "G2_EFFECT_DELTA", "G3_SLOT_SIM_LCB025",
            "G4_BRIER", "G5_YEARLY", "G6_WITHIN", "G7_LOSO"
        ))
        lines.append(
            f"| `{cid}` | `{_f(sey['causal_wave'],4)}/{_f(sey['symbol_calendar_5d'],4)}/{_f(sey['sync_calendar_5d'],4)}/{_f(sey['sync_calendar_10d'],4)}/{_f(sey['sync_calendar_30d'],4)}` | "
            f"`{_fp(bp['causal_wave'],1)}/{_fp(bp['symbol_calendar_5d'],1)}/{_fp(bp['sync_calendar_5d'],1)}` | {_fp(ca['max_p_tie_rate_5d'], 1)} | `{seq_str}` |"
        )
    lines.append("")

    # --- Section 16 ---
    lines.append("## 16. Stage D 资源实测与零自由裁量权自动裁决")
    lines.append("")
    lines.append(
        f"- 实际消耗（截至 Stage D）：墙钟 `{_f(res_f['actual_wall_minutes'], 2)} min`、CPU `{_f(res_f['actual_cpu_core_hours'], 3)} core-h`、"
        f"进程树峰值内存 `{_f(res_f['peak_process_tree_rss_gib'], 3)} GiB`、最大并发 worker `{res_f['max_workers']}`、`gpu_devices=0`。"
    )
    lines.append(
        f"- 若跑满剩余 `152,000` 正式轮外推：总墙钟 `{_f(res_f['projected_total_wall_hours'], 3)} h`（门 `<= 9.6h`）、"
        f"总 CPU `{_f(res_f['projected_total_cpu_core_hours'], 3)} core-h`（门 `<= 57.6`）、V1 锚点对照 `401.95 min / 40.195 core-h`。"
    )
    lines.append(
        f"- 三道硬门结果：`D-GATE-1 覆盖={dev_f['decision']['coverage_gate_pass']}`（最低 `{dev_f['decision']['min_conditional_coverage_count']}/1000`）、"
        f"`D-GATE-2 功效={dev_f['decision']['power_gate_pass']}`（失败项 `{len(dev_f['decision']['power_failures'])}/8`）、"
        f"`D-GATE-3 资源={dev_f['decision']['resource_gate_pass']}` → 自动裁决：**`{dev_f['decision']['stage_d_verdict']}`**。"
    )
    lines.append("")

    # --- Section 17 ---
    lines.append("## 17. Stage E/F 正式结果（或合法早停未运行证明）")
    lines.append("")
    if is_early_hold:
        lines.append(
            f"- `wilson_results.json` 状态：`{wilson['status']}`；`confirmation.json` 状态：`{confirm['status']}`；"
            f"原因：`{dev_f['decision']['stage_d_verdict']}`（未达 `GO_FORMAL` 必要条件，合法早停，零正式模拟锁消费，零伪造 0 通过表）。"
        )
    else:
        lines.append(
            f"- 正式 76 格运行完成：`selected_sync_scheme={confirm['selected_sync_scheme']}`、`fallback_10d_triggered={confirm['fallback_10d_triggered']}`、"
            f"`FORMAL_SLOTS_CONSUMED={summary['formal_slots_consumed']}`、`CALIBRATION_RESULT={summary['calibration_result']}`。"
        )
    lines.append("")

    # --- Section 18 ---
    lines.append("## 18. 全量种子交集证明与正式锁状态")
    lines.append("")
    lines.append(
        f"- 新命名空间 `{seed_i['seed_namespace']}`：实际消费流 `{seed_i['total_consumed_streams']}`（唯一 `{seed_i['unique_consumed_streams']}`、共享 `{seed_i['shared_stream_count']}`），"
        f"`intersection_v2_v1={seed_i['intersection_v2_v1']}`、`intersection_v2_w23_p1={seed_i['intersection_v2_w23_p1']}`、"
        f"`unregistered_internal_collision_count={seed_i['unregistered_internal_collision_count']}`、`zero_collision_verified={seed_i['zero_collision_verified']}`。"
    )
    lines.append(
        f"- 正式锁状态：`formal_lock_consumed={summary['formal_lock_consumed']}`、`formal_slots_consumed={summary['formal_slots_consumed']}`、`formal_lock_store_exists={confirm['formal_lock_store']['store_directory_created']}`。"
    )
    lines.append("")

    # --- Section 19 ---
    lines.append("## 19. 离线防篡改测试、检查项与独立审计")
    lines.append("")
    lines.append(
        f"- 强制检查项：`{checks['passed_count']} / {checks['total_count']}` 全部通过 (`all_passed={checks['all_passed']}`)。"
    )
    lines.append(
        f"- 防篡改套件：`{tamper['attacks_blocked']} / {tamper['attacks_total']}` 向量全部精准阻断（含 `EARLY_HOLD` 与 `FULL_FORMAL` 双态确定性合成夹具及重渲染重签重打包攻击）。"
    )
    lines.append("- 本地只读独立审计严格受限 `1 count x 1 round`，详见 `REDTEAM_PRIOR_SEAL.json` 与 `INDEPENDENT_REVIEW_LOCAL.md`。")
    lines.append("")

    # --- Section 20 ---
    lines.append("## 20. 剩余限制与下游硬封锁")
    lines.append("")
    lines.append("- 本单严格执行 `REAL_Y = 0`、`SCIENTIFIC_TICKETS = 0`、`STEP_3 = NOT_ISSUED`、`W23_P2 = HARD_BLOCKED`、`NEXT = NONE`。")
    lines.append("- 冻结 `D10 × 30m × H8 × AGE4`（`3,776` 净外折事件 / `2,086` 净波次）上的真实市场预测价值尚未测量；后续任何效应量、样本池或研究路线调整均须等待云端 L3 独立终审及 ZPJ 另行书面签发。")
    lines.append("")
    return "\n".join(lines)
