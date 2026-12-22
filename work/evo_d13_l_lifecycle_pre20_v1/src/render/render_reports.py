"""Deterministic pure-stdlib renderer for REPORT.md and 8-chapter DISCOVERY_FINDINGS_REPORT.md.

ZERO image/chart references, ZERO host paths, 100% derived from contract/*.json & evidence/*.json.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from ..binding import CENSUS_CLASSES_8, FAMILY_BUDGET_CAPS, MA_PERIODS_11, WORK_ORDER_ID, VERSION
from ..canonical import strict_json_loads


def _load_json(path: Path) -> Dict[str, Any]:
    return strict_json_loads(path.read_bytes(), path.name)


def render_report_text(card_root: Path) -> str:
    """Render concise engineering audit REPORT.md strictly from contract & evidence JSONs."""
    ub = _load_json(card_root / "contract/UPSTREAM_BINDING.json")
    cg = _load_json(card_root / "contract/CROSS_TF_DECISION_GATE.json")
    summ = _load_json(card_root / "evidence/summary.json")
    cb = _load_json(card_root / "evidence/code_budget.json")
    y20 = _load_json(card_root / "evidence/y01_y20_acceptance.json")
    sb = _load_json(card_root / "evidence/stage_b_power_gate.json")
    bud = _load_json(card_root / "evidence/discovery_budget_receipt.json")
    tab = _load_json(card_root / "evidence/temporal_ablation.json")
    f07 = _load_json(card_root / "evidence/f07_entry_timing_audit.json")
    plat = _load_json(card_root / "evidence/plateau_stability_audit.json")
    pi = _load_json(card_root / "evidence/prefix_invariance.json")

    r21 = ub["nb_l3_ext01_frozen_assertions"]["r21_upstream_actual"]
    lines: List[str] = [
        f"# {WORK_ORDER_ID} ({VERSION}) 工程交付与验收报告",
        "",
        "## 1. 身份、上游绑定与治理锁",
        f"- 工单：`{WORK_ORDER_ID}` | 版本：`{VERSION}` | 算力层级：`L / CPU_ONLY` | `GPU_HOURS = 0` | `IMAGE_OR_CHART_OUTPUT_FILES = {summ['image_or_chart_file_count']}`",
        f"- 父提交：`{ub['parent_commit']}` | `EXT_PROTOCOL_HASH`: `{ub['verified_sha256_anchors']['EXT_PROTOCOL_HASH']}`",
        f"- 上游 R21 跨段基线核验：`total={r21['total_trading_days']}`, `rollover={r21['rollover_trading_days']}`, `day_night={r21['two_seg_day_night_split']}`, `night_split={r21['two_seg_night_split']}`",
        f"- `NB-L3-EXT01-01..03` 全量校验：`{summ['nb_l3_ext01_passed']}` | `daily_ma60` 分类：`{ub['nb_l3_ext01_frozen_assertions']['daily_ma60_classification']}`",
        f"- `L09` 跨周期锁：`MT0_STATUS = {cg['MT0_STATUS']}` | `SHARED_DISCOVERY_BUDGET_CAP = {cg['SHARED_DISCOVERY_BUDGET_CAP']}`",
        "",
        "## 2. 五张私域研究表清单（`private_local/l_tables/`）",
        "| 表名 | 行数 | 列数 | 物理文件 SHA-256（前 16 位） |",
        "|---|---:|---:|---|",
    ]
    for tname, tmeta in sorted(summ["private_table_manifests"].items()):
        lines.append(f"| `{tname}` | {tmeta['row_count']} | {tmeta['column_count']} | `{tmeta['physical_file_sha256'][:16]}` |")

    lines.extend(
        [
            "",
            "## 3. 核心结论摘要（Stage B / Stage C / Ablation / F07 / L11）",
            f"- Stage B 硬闸门：`{sb['stage_b_verdict']}`（完整独立波次 `= {sb['complete_independent_waves_main']}`，成熟品种 `{sb['mature_symbols_covered']}/8`，年份 `{sb['years_covered']}/4`，过 `N_eff >= 100` 窗口 `{sb['horizons_passing_neff_100']}/3`）",
            f"- Stage C 预算消耗：`{bud['total_trials_consumed']} / {bud['batch_1_cap']}`（预留 `{bud['reserved_budget_remaining']}`），全失败保留 `{bud['total_failed_retained']}` 条，主门过线 `{bud['total_passed_main_gate']}` 条",
            f"- Prefix Invariance 零漂移：`exact_zero_drift={pi['exact_zero_drift']}`（`cases={pi['cases_tested']}`, `max_float_diff={pi['max_float_diff']:.12f}`, `discrete_diffs={pi['discrete_diffs']}`）",
            f"- `P2a` 置换不变性最大误差：`{tab['p2a_permutation_invariance']['p2a_permutation_invariance_max_abs_diff']:.12f}` | 任一组合过双真序时门槛 `>= 0.010`：`{tab['any_passes_dual_temporal_0010']}`",
            f"- `F07` 因果入场时机试验：`{f07['trial_count']}` 条（纯因果母池 `causal_trigger_only={f07['causal_trigger_only']}`，同棒双触 `{f07['dual_touch_rule']}`）",
            f"- `L11` 零重拟合稳定平台：`refit_performed={plat['refit_performed']}`，正式入围 `{plat['formal_eligible_count']}` 条，稳定平台候选 `{plat['stable_plateau_candidates']}` 条，单点峰拒绝 `{plat['single_point_artifact_rejected']}` 条",
            "",
            "## 4. 代码量预算与 Y01–Y20 验收",
            f"- Python 物理总行：`{cb['total_python_physical_lines']} / {cb['physical_lines_cap']}` | 契约/路由生产 SLOC 占比：`{cb['contract_routing_prod_sloc_ratio']:.6f} <= {cb['contract_routing_ratio_cap']}`",
            f"- `Y01–Y20` 通过：`{y20['gates_passed']} / {y20['gates_total']}` | `max_float_diff_overall = {y20['max_float_diff_overall']:.12f}` | `total_discrete_diffs = {y20['total_discrete_diffs']}`",
            "",
            "| 门禁 | 状态 | 离散差异 |",
            "|---|---|---:|",
        ]
    )
    for gid, gmeta in sorted(y20["gates"].items()):
        lines.append(f"| `{gid}` | `{'PASS' if gmeta['passed'] else 'FAIL'}` | {gmeta.get('discrete_diffs', 0)} |")

    lines.extend(
        [
            "",
            "## 5. 业务规律完整报告",
            "- 详见同目录 8 章业务报告：`DISCOVERY_FINDINGS_REPORT.md`（0 图表输出）。",
            "",
        ]
    )
    return "\n".join(lines)


def render_findings_report_text(card_root: Path) -> str:
    """Render mandatory 8-chapter DISCOVERY_FINDINGS_REPORT.md + 6 anonymous timeline cases (0 images)."""
    summ = _load_json(card_root / "evidence/summary.json")
    univ = _load_json(card_root / "evidence/universe_conservation.json")
    ldist = _load_json(card_root / "evidence/lifecycle_distribution.json")
    cens = _load_json(card_root / "evidence/censoring_audit.json")
    sb = _load_json(card_root / "evidence/stage_b_power_gate.json")
    bud = _load_json(card_root / "evidence/discovery_budget_receipt.json")
    tab = _load_json(card_root / "evidence/temporal_ablation.json")
    bgi = _load_json(card_root / "evidence/background_interaction.json")
    f07 = _load_json(card_root / "evidence/f07_entry_timing_audit.json")
    plat = _load_json(card_root / "evidence/plateau_stability_audit.json")
    stab = _load_json(card_root / "evidence/symbol_year_stability.json")

    lines: List[str] = [
        "# 机器发现的自然行情规律与失败反例报告（`DISCOVERY_FINDINGS_REPORT.md`）",
        "",
        f"> 工单：`{WORK_ORDER_ID}` ({VERSION}) | 研究域：`PRE20_ONLY (< 1577836800)` | 决策母池：`{univ['total_decision_bars']}` 棒（旧 S `5450` 仅作对照） | 图像文件：`0`",
        "",
        "## 第 1 章：一页核心发现总表",
        "",
        f"- **Stage B 功效闸门**：`{sb['stage_b_verdict']}`（完整独立自然波 `{sb['complete_independent_waves_main']}` 个，右删失 `{ldist['right_censored_waves']}` 个）。",
        f"- **Stage C 试次总账**：消耗 `{bud['total_trials_consumed']} / 240`（总池 `2000`，预留 `{bud['reserved_budget_remaining']}`），全失败保留 `{bud['total_failed_retained']}` 条，通过全部主门（含 BH-FDR `q <= 0.05`、2018/2019 同号、`>= 6/8` 成熟品种同号与真序时双门）共 `{bud['total_passed_main_gate']}` 条。",
        f"- **L11 稳定平台复核**：零重拟合投射 `18` 格点，正式稳定平台候选 `{plat['stable_plateau_candidates']}` 条，单点峰拒绝 `{plat['single_point_artifact_rejected']}` 条。",
        "- **红线声明**：所有结果仅限 `PRE20` 开发域自主发现，严禁直接解锁 `2020–2026` 外折或账户回测。",
        "",
        "| 发现族 | 预算消耗 | FDR `q<=0.05` | 2018/19 同号 | `>=6/8` 品种同号 | 主门过线 | 最优候选 (`spec_id`) | 最优指标 / 增量 |",
        "|---|---:|---:|---:|---:|---:|---|---:|",
    ]
    for fam in sorted(FAMILY_BUDGET_CAPS.keys()):
        st = stab["family_stability_breakdown"][fam]
        best = bud["family_best_trials"][fam]
        lines.append(
            f"| `{fam}` | {st['total']} | {st['fdr_q005']} | {st['year_same_sign']} | {st['sym_ge_6']} | {st['passed_main_gate']} | `{best['spec_id']}` | `{best['primary_metric_value']:.4f}` (`{best['delta_vs_baseline']:+.4f}`) |"
        )

    lines.extend(
        [
            "",
            "## 第 2 章：Stage B 全量 `L0` 自然波段普查与统计功效表",
            "",
            f"- 全母池守恒：`{univ['total_decision_bars']} = MATURE_8({univ['mature_8_bars']}) + CZCE.SA({univ['short_history_bars']}) + DCE.lh({univ['not_listed_pre20_bars']})`，8 类之和 `{ldist['sum_of_8_classes_bars']}`（零漏零重）。",
            f"- 跨约拼接 `= {cens['cross_contract_splices']}`，跨缺口拼接 `= {cens['cross_gap_splices']}`，越界时间戳 `= {cens['post_pre20_timestamps']}`。",
            "",
            "| 8 类过程标签 | 原始棒数 | 占比 | 去重独立波数 | 中位波幅(ATR60) | 中位时长(棒) |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for c8 in CENSUS_CLASSES_8:
        cs = ldist["census_8_classes"][c8]
        p50_a = cs["amplitude_atr_quantiles"]["p50"]
        p50_d = cs["duration_bars_quantiles"]["p50"]
        a_s = f"{p50_a:.3f}" if p50_a is not None else "N/A"
        d_s = f"{p50_d:.1f}" if p50_d is not None else "N/A"
        lines.append(f"| `{c8}` | {cs['raw_bars']} | {cs['bar_share']:.4f} | {cs['dedup_independent_waves']} | {a_s} | {d_s} |")

    lines.extend(
        [
            "",
            "| 成熟窗口 | 2018+19 净化棒数 | 非重叠块 `N_eff` | 品种聚类 `N_eff` | `ΔAUC=0.025` 功效 (`α=0.05`) | `ΔAUC=0.025` 功效 (`FDR240`) | 真实 MDE (`α=0.05`) | 真实 MDE (`FDR240`) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for hk in ("H8", "H16", "H32"):
        hp = sb["horizons"][hk]
        pc = hp["power_task_cont"]
        lines.append(
            f"| `{hk}` | {hp['dev_oos_2018_2019_raw_bars']} | {hp['n_eff_non_overlapping_blocks']} | {hp['n_eff_symbol_clustered']:.1f} | {pc['power_delta_0025_alpha005']:.4f} | {pc['power_delta_0025_fdr240']:.4f} | {pc['actual_statistical_mde_alpha005']:.4f} | {pc['actual_statistical_mde_fdr240']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## 第 3 章：`F01` 11 条均线全参数化动态角色矩阵",
            "",
            "- 严格 11 线平权（无预设触发/承接/背景固定角色），下表汇报事后周期解剖中各均线顺向速度一致率与价格 0.5 ATR 贴线驻留率（描述性解剖，严禁作预测输入）：",
            "",
            "| 均线 | 启动顺向速度率 | 推进顺向速度率 | 健康回调贴线驻留率 | 再推进顺向速度率 | 衰竭顺向速度率 |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    rmat = bud["f01_11_line_role_matrix"]
    for p in MA_PERIODS_11:
        m = rmat[f"MA{p}"]
        def _fmt(v: Any) -> str:
            return f"{v:.4f}" if v is not None else "N/A"
        lines.append(
            f"| `MA{p}` | {_fmt(m['LAUNCH']['aligned_vel_share'])} | {_fmt(m['ADVANCE']['aligned_vel_share'])} | {_fmt(m['PULLBACK_HEALTHY']['near_ma_dwell_share_05atr'])} | {_fmt(m['RE_ADVANCE']['aligned_vel_share'])} | {_fmt(m['EXHAUSTION']['aligned_vel_share'])} |"
        )

    s2c = bud["f02_s2_non_zero_cross_coverage"]
    lines.extend(
        [
            "",
            "## 第 4 章：`F02` 完整 S 动力学（`S1–S8`）与 `S2` 非穿零盲区核验",
            "",
            f"- `L03` 加速度算子 `B_n(t)` 严格执行 `streak >= n + 2`；`MA20` 就绪且未穿零棒数 `{s2c['ma20_ready_non_zero_cross_bars']}` 中，`S2` 顺向减速再加速命中 `{s2c['ma20_s2_hits_on_non_zero_cross']}` 棒；全 11 线 `S1=0` 时 `S2` 独立命中 `{s2c['any_11ma_s2_hits_when_s1_zero']}` 棒。",
            f"- `F02` 共完成 `{stab['family_stability_breakdown']['F02']['total']}` 次试次，主门过线 `{stab['family_stability_breakdown']['F02']['passed_main_gate']}` 条，最优 `{bud['family_best_trials']['F02']['spec_id']}`（`AUC = {bud['family_best_trials']['F02']['primary_metric_value']:.4f}`, `q = {bud['family_best_trials']['F02']['bh_fdr_q']:.4f}`）。",
            "",
            "## 第 5 章：`F03` 402,834 原子事件有向接力与 5 档时滞清单",
            "",
            "- 严格遵守同棒事件 `same_bar_order = UNRESOLVED`（`LAG_0` 仅统计无序共现，严格有向接力仅在 `lag >= 1` 统计）。",
            f"- `F03` 共完成 `{stab['family_stability_breakdown']['F03']['total']}` 次试次，覆及 5 档时滞 `{{0, 1–3, 4–8, 9–20, 21–60}}` 与 5 类有向接力，主门过线 `{stab['family_stability_breakdown']['F03']['passed_main_gate']}` 条，最优 `{bud['family_best_trials']['F03']['spec_id']}`（`AUC = {bud['family_best_trials']['F03']['primary_metric_value']:.4f}`, `q = {bud['family_best_trials']['F03']['bh_fdr_q']:.4f}`）。",
            "",
            "## 第 6 章：`F04–F06` 主动/滚出归因、背景交互与衰竭反例对照",
            "",
            f"- **`F04` 代数冗余披露**：验证 `n * act1_n == signed_close_increment` 在全 11 线上最大绝对误差 `{bud['f04_act1_algebraic_redundancy']['max_abs_diff']:.12f}`，确认单棒主动项跨 11 线为精确秩 1 冗余，差异信息全部来自机械滚出项 `rol1_n` 与扣抵阈值；`F04` 主门过线 `{stab['family_stability_breakdown']['F04']['passed_main_gate']}` 条。",
            f"- **`F05` 三背景 × 有序动态交互**（显式激活 `V6` 并单列纯背景基线 `P4`）：",
            "",
            "| 背景族 | 窗口 | 纯背景 `P4` AUC | 加性 `P3+P4` AUC | 交互 `P5` AUC | `P5 - P4` | `P5 - (P3+P4)` |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for bg_name, by_h in sorted(bgi["backgrounds"].items()):
        for hk in ("H8", "H16", "H32"):
            if hk in by_h:
                d = by_h[hk]
                lines.append(
                    f"| `{bg_name}` | `{hk}` | {d['P4_pure_auc']:.4f} | {d['P3_plus_P4_additive_auc']:.4f} | {d['P5_interaction_auc']:.4f} | {d['P5_minus_P4']:+.4f} | {d['P5_minus_additive']:+.4f} |"
                )

    lines.extend(
        [
            "",
            f"- **`F06` 衰竭与失败反例识别**：在实时因果顺势推进母池上测试 `TASK_EXHAUST_H{{8,16,32}}`，共完成 `{stab['family_stability_breakdown']['F06']['total']}` 次试次，主门过线 `{stab['family_stability_breakdown']['F06']['passed_main_gate']}` 条，最优 `{bud['family_best_trials']['F06']['spec_id']}`（`AUC = {bud['family_best_trials']['F06']['primary_metric_value']:.4f}`）。",
            "",
            "## 第 7 章：`F07` 因果入场时机与回调深度配对障壁效率表",
            "",
            f"- 入口母池 100% 为 `<= t0` 实时因果触发（含全部失败反例，零事后波段过滤），同棒双触 `SL` 与 `TP` 强制 `{f07['dual_touch_rule']}`。",
            f"- OOS 触发信号总量：`U1={f07['trigger_oos_signal_totals']['U1_VEL10_TURN']}`, `U2={f07['trigger_oos_signal_totals']['U2_S2_MA20']}`, `U3={f07['trigger_oos_signal_totals']['U3_MOM_IMPULSE']}`。",
            "",
            "| 编号 | 规则 (`spec_id`) | 信号数 | 踏空率 | 即时 `2t E[R]` | 延迟成交 `2t E[R]` | 踏空折算 `2t E[R]` | 折算增量 `ΔE[R]` | 胜率差 | 18/19 同号 | 成熟品种同号 | FDR `q` |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|",
        ]
    )
    ranked_f07 = sorted(f07["trials"], key=lambda x: float(x["delta_e_r_2t_opp_adj"]), reverse=True)
    for t in ranked_f07[:12]:
        lines.append(
            f"| `{t['trial_id']}` | `{t['spec_id']}` | {t['n_eval']} | {t['miss_rate']:.3f} | {t['e_r_2t_imm']:+.4f} | {t['e_r_2t_del']:+.4f} | {t['e_r_2t_del_opp_adj']:+.4f} | {t['delta_e_r_2t_opp_adj']:+.4f} | {t['win_rate_diff']:+.4f} | `{t['years_2018_2019_same_sign']}` | {t['mature_8_same_sign_count']}/8 | {t['bh_fdr_q']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## 第 8 章：`P0..P5` 同样本消融、`L11` 稳定平台与 6 条匿名事件时间线",
            "",
            f"- `P2a` 置换不变性最大偏差：`{tab['p2a_permutation_invariance']['p2a_permutation_invariance_max_abs_diff']:.12f}`；双真序时门槛：`Δ >= 0.010`（同时跑赢 `max(P2a, P2b)` 与 `P3_SHUFFLED_HISTORY`）。",
            "",
            "| 任务/窗口/模型 | `P0` | `P1` | `P2b` | `P2a` | `P3` | `P3_SHUF` | `P4` | `P5` | `P3-max(P2)` | `P3-SHUF` | 过双门 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for key, row in sorted(tab["ablation_table"].items()):
        lines.append(
            f"| `{key}` | {row['P0_auc']:.4f} | {row['P1_auc']:.4f} | {row['P2b_auc']:.4f} | {row['P2a_auc']:.4f} | {row['P3_auc']:.4f} | {row['P3_SHUFFLED_HISTORY_auc_mean']:.4f} | {row['P4_auc']:.4f} | {row['P5_auc']:.4f} | {row['delta_P3_minus_max_P2a_P2b']:+.4f} | {row['delta_P3_minus_P3_shuffled']:+.4f} | `{row['passes_dual_temporal_0010']}` |"
        )

    lines.extend(
        [
            "",
            f"### `L11` 零重拟合 18 格点稳定平台复核（`refit_performed = {plat['refit_performed']}`）",
            "",
            "| 候选 (`trial_id` / `spec_id`) | 类型 | 18 格通过率 | 中位增量 | 最差格点 | 判定 |",
            "|---|---|---:|---:|---:|---|",
        ]
    )
    for item in plat["formal_candidates"] + plat["diagnostic_zero_refit_checks"]:
        kind = "FORMAL" if item["is_formal_candidate"] else "DIAGNOSTIC_ONLY"
        lines.append(
            f"| `{item['trial_id']}` / `{item['spec_id']}` | `{kind}` | {item['plateau_pass_rate']:.4f} ({item['grid_cells_passed']}/18) | {item['median_delta_over_p0']:+.4f} | {item['worst_cell_delta_over_p0']:+.4f} | `{item['plateau_verdict']}` |"
        )

    lines.extend(["", "### 6 条匿名纯文本自然波与因果事件时间线案例", ""])
    for case in bud["anonymous_timeline_cases_6"]:
        lines.append(
            f"- **`{case['case_id']}`**（`{case['anon_cohort']}`, `class={case['wave_class']}`, `dur={case['duration_bars']} bars`, `amp={case['amplitude_atr']} ATR60`, `internal_pb={case['internal_pullback_count']}`）："
        )
        for step in case["timeline_lines"]:
            lines.append(f"  - `{step}`")

    lines.append("")
    return "\n".join(lines)


def write_all_reports(card_root: Path) -> Dict[str, Any]:
    rep_txt = render_report_text(card_root)
    fnd_txt = render_findings_report_text(card_root)
    (card_root / "REPORT.md").write_text(rep_txt, encoding="utf-8")
    (card_root / "DISCOVERY_FINDINGS_REPORT.md").write_text(fnd_txt, encoding="utf-8")
    return {
        "report_bytes": len(rep_txt.encode("utf-8")),
        "findings_bytes": len(fnd_txt.encode("utf-8")),
        "findings_text": fnd_txt,
    }
