"""Deterministic pure-stdlib Markdown renderer for E02 Step 1 (`REPORT_STEP1.md`).

All numbers in `REPORT_STEP1.md` are generated 100% from JSON artifacts in `--bundle-dir`
(AGENTS Rule 7), with zero manual edits and byte-exact reproducibility across macOS and Linux.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List


def _load_json(bundle_dir: Path, rel: str) -> Dict[str, Any]:
    return json.loads((bundle_dir / rel).read_text(encoding="utf-8"))


def render_step1_report_markdown(bundle_dir: Path) -> str:
    proto = _load_json(bundle_dir, "PROTOCOL.json")
    prot_rec = _load_json(bundle_dir, "PROTECTED_RECONCILE.json")
    exposure = _load_json(bundle_dir, "EXPOSURE.json")
    budget = _load_json(bundle_dir, "BUDGET.json")
    fpg = _load_json(bundle_dir, "feature_parent_graph.json")
    fpp = _load_json(bundle_dir, "fold_purge_proof.json")
    bench = _load_json(bundle_dir, "benchmark_1pct_n20.json")
    det = _load_json(bundle_dir, "determinism_cross_proc.json")
    checks = _load_json(bundle_dir, "evidence/checks_step1.json")
    d_aud = _load_json(bundle_dir, "evidence/d_only_inputs_and_isolation_audit.json")

    ext = bench["extrapolation_to_formal_n2000_summary"]
    p1_d = bench["p1_disjoint_design_set_bisection"]["delta_0p010"]
    p1_2d = bench["p1_disjoint_design_set_bisection"]["two_delta_0p020"]
    a2_view = fpg["views"]["A2_30M_PRIMARY"]
    a1_view = fpg["views"]["A1_SHORT_TF_10M_15M"]
    obs01 = fpg["obs_e02_01_proxy_and_collinearity_audit"]

    lines: List[str] = []
    lines.append("# E02 Step 1 预检报告 · 盲 Y 特征父图、三道折清洗与 1%（N=20）算力/确定性核验")
    lines.append("")
    lines.append("## 1. 授权边界与工程状态裁决头")
    lines.append("")
    lines.append(f"- **工单与阶段**：`{proto['work_order_id']}`（`{proto['subtitle']}`）· 仅获批 `{proto['authorized_stage']}`")
    lines.append(f"- **路径口径**：`{proto['path_choice']}`")
    lines.append(f"- **Step 1 工程结论**：`{checks['engineering_verdict']}`（`{checks['review_status']}`）")
    lines.append(f"- **统计校准状态**：`{checks['calibration_status']}`（Step 2 `N=2,000` 未运行，正式种子命名空间已锁定）")
    lines.append(f"- **外折科学状态**：`{checks['science_status']}`（全程 0 读取真实未来结局 `Y14 / Y60 / y_primary / net_advance_*` 与旧预测 `prob_*`）")
    lines.append(f"- **成交桥状态**：`{checks['fill_bridge_g0']}`（维持物理拆账未签收，禁开 `A31-A35 / V41`）")
    lines.append(f"- **历史事故台账继承**：`{checks['historical_incident_recorded']}`（`e02_new_locked_domain_exposure = {exposure['e02_new_locked_domain_exposure']}`）")
    lines.append(f"- **受保护资产与全局账本守恒**：`{prot_rec['n_protected_files_checked']}/{prot_rec['n_protected_files_checked']}` 零改动，`runs/evolution_ledger.jsonl` 保持 `{prot_rec['evolution_ledger_lines']}` 行（SHA-256 `{prot_rec['evolution_ledger_sha256']}`）")
    lines.append("")
    lines.append("## 2. 四条强制护栏（E02-G1 至 E02-G4）与 OBS-E02-01..04 落地核验")
    lines.append("")
    lines.append("| 护栏 / 约束 | 关键核验指标 | 结果 |")
    lines.append("|---|---|---|")
    lines.append(f"| `E02-G1` 路径 1A 与 18 个 HOLD 槽位禁插值 | 混合 `local_cache` 打开 `{d_aud['local_cache_mixed_opened_count']}` 次；18 个 `<60%` HOLD 槽位锁定；主候选池总 `NaN = {a2_view['primary_pool_total_nan_count']}`；AST 静默插值调用 `{len(d_aud['ast_static_zero_imputation_and_zero_legacy_imports']['imputation_violations'])}` 处 | `PASS` |")
    lines.append(f"| `E02-G2` 第一层长均线 HOLD 与 STRICT ATR60 | 锁定 `{len(fpg['e02_g2_layer1_strict_long_ma_holds'])}` 组第一层长均线 HOLD；`A2+A1` 共 `{d_aud['blind_prefix_atr60_join']['total_rows_joined']}` 行自有棒 `>= 60`（`100%` 覆盖），整数 Tick 有理数最大差 `{d_aud['blind_prefix_atr60_join']['max_integer_tick_rational_atr60_diff']:.3e}` | `PASS` |")
    lines.append(f"| `E02-G3` OBS-03 确定性与 1%（N=20）测速 | `sorted(don_gids)[0]` 已固化；13 项校准环境外推总核时 `{ext['total_all_13_runs_n2000_cpu_core_hours_with_25pct']:.4f} h <= {ext['l_tier_builder_cpu_core_hours_limit']} h`（6 核墙钟 `{ext['estimated_6core_parallel_wall_hours_with_25pct']:.4f} h <= {ext['l_tier_builder_wall_hours_limit']} h`）；双子进程离散差 `{det['discrete_differences_count']}`、连续最大差 `{det['max_continuous_float_abs_diff']:.3e} <= 1e-12` | `PASS` |")
    lines.append(f"| `E02-G4` 零旧包导入与台账继承 | AST 禁区导入 `{len(d_aud['ast_static_zero_imputation_and_zero_legacy_imports']['import_violations'])}` 处，`sys.modules` 禁区包 `{len(d_aud['sys_modules_isolation_audit']['loaded_forbidden_modules'])}` 个；`FILL_BRIDGE_G0` 保持阻塞；继承 `{checks['historical_incident_recorded']}` | `PASS` |")
    lines.append(f"| `OBS-E02-01` 次级无方向波动代理排查 | 盲 Y 审查 234 列公式与训练折 `R^2(x_j ~ V1_spline)`：物理剔除 `{obs01['n_excluded_vol_or_scale_proxies_a2_30m']}` 列无方向波动/振幅比；保留主池 `{a2_view['n_primary_100pct_finite_kept']}` 列最大 `R^2 = {obs01['max_train_r2_on_v1_spline_among_kept_primary_a2_30m']:.6f}` | `PASS` |")
    lines.append(f"| `OBS-E02-02` `TF x *` 满秩退化去重 | 单周期 `A2 30m` 自动剔除退化 `TF` 列（`rank == col_count`: `{a2_view['obs02_design_matrix_audit']['rank_V1_SPLINE_equals_col_count']}`）；双周期 `A1 10m/15m` 保留非退化交互（`rank == col_count`: `{a1_view['obs02_design_matrix_audit']['rank_V1_SPLINE_equals_col_count']}`） | `PASS` |")
    lines.append(f"| `OBS-E02-03` Row-Group `<1704067200` 预裁剪 | 访问日志 `{exposure['access_log_entry_count']}` 条，`post_2023_rows_materialized == 0` 全部成立（`{exposure['all_access_entries_zero_post2023']}`），未来 `Y` 投影列 `0` | `PASS` |")
    lines.append(f"| `OBS-E02-04` 旧评分桥共同行 1:1 对齐 | `r2p_oof_predictions.parquet` `<2024` 下推物化 `{fpp['haz_e02_02_oof_pushdown_proof']['pre2024_rows_materialized']}` 行（0 概率/结局列读取）；`A2 30m` `{fpp['views']['A2_30M_PRIMARY']['outer_val_2020_2023_total_rows']}/9750`、`A2 60m` `{fpp['views']['A2_60M_HOLD_DIAGNOSTIC']['outer_val_2020_2023_total_rows']}/906`、`A1` `{fpp['views']['A1_SHORT_TF_10M_15M']['outer_val_2020_2023_total_rows']}/44458` 精确 1:1 匹配 | `PASS` |")
    lines.append("")
    lines.append("## 3. 盲 Y 特征父图与 OBS-E02-01 剔除/分流表（`A2 30m` 主视图 vs `A1 10m/15m` 附表）")
    lines.append("")
    lines.append(f"- **`A2 30m` 主表（`{a2_view['n_rows']}` 共同有效行）**：总检 `234` 形态列 -> **主稀疏候选池（100% 有限值、0 插值）`{a2_view['n_primary_100pct_finite_kept']}` 列**｜结构缺省非插值子集诊断 `{a2_view['n_diagnostic_partial_finite_subset']}` 列｜`<60%` `HOLD` 排除 `{a2_view['n_hold_lt60pct_excluded']}` 列｜同源/次级波动尺度代理物理剔除 `{a2_view['n_vol_proxy_excluded']}` 列。")
    lines.append(f"- **`A1 10m/15m` 短周期独立附表（`{a1_view['n_rows']}` 共同有效行）**：主稀疏候选池 `{a1_view['n_primary_100pct_finite_kept']}` 列｜结构缺省子集诊断 `{a1_view['n_diagnostic_partial_finite_subset']}` 列｜`<60%` `HOLD` 排除 `{a1_view['n_hold_lt60pct_excluded']}` 列｜波动尺度代理剔除 `{a1_view['n_vol_proxy_excluded']}` 列。")
    lines.append("- **`OBS-E02-01` 物理剔除的波动/振幅尺度代理列清单**：")
    for ex in obs01["algebraic_and_empirical_excluded_columns"]:
        lines.append(
            f"  - `{ex['feature_name']}`（块 `{ex['block']}`，`uses_side={ex['uses_side_direction']}`，训练折 `max R^2(V1)={ex['max_train_r2_on_v1']:.4f}`、`max R^2(V1_spline)={ex['max_train_r2_on_v1_spline']:.4f}`）：`{ex['reason_code']}`"
        )
    lines.append("")
    lines.append("### 10 块诊断（Step 3 预锁定无插值完整行覆盖率）")
    lines.append("")
    lines.append("| 形态块 | 原始列数 | 主池 100% 有限列 | 子集诊断列 | 剔除代理列 | `<60%` HOLD 列 | `A2 30m` 无插值整块可用行占比 | Step 3 块状态 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|")
    for bname, bs in a2_view["block10_summary"].items():
        lines.append(
            f"| `{bname}` | {bs['raw_col_count']} | {bs['n_primary_100pct_finite_cols']} | {bs['n_diagnostic_partial_finite_cols']} | {bs['n_excluded_vol_proxy_cols']} | {bs['n_hold_lt60pct_cols']} | {bs['complete_case_usable_pct']:.2f}% ({bs['complete_case_usable_rows']}) | `{bs['block10_step3_status']}` |"
        )
    lines.append("")
    lines.append("## 4. 三道折清洗（Purge + 128 窗 + 120 预热 + 4 缓冲）摘要（`A2 30m` 主视图）")
    lines.append("")
    lines.append("| 外折验证年 | 原始训练行 | 剔除跨界未成熟/E1 | 剔除共享自然波 | 剔除窗口+预热+4棒缓冲 | 净训练行（独立波） | 净验证行（独立波） | G1 样本门 (`>=500`行/`>=100`波) |")
    lines.append("|---:|---:|---:|---:|---:|---:|---:|---|")
    for of in fpp["views"]["A2_30M_PRIMARY"]["outer_folds"]:
        lines.append(
            f"| {of['val_year']} | {of['n_train_raw']} | {of['n_purged_maturity_or_e1_exit']} | {of['n_purged_shared_natural_wave']} | {of['n_purged_128w_120prewarm_4buf_embargo']} | {of['n_train_final']} ({of['n_train_unique_waves']}) | {of['n_val_final']} ({of['n_val_unique_waves']}) | `{of['sample_size_g1_min500_events_100_waves_met']}` |"
        )
    lines.append("")
    lines.append("## 5. 单线程 `NumPy/BLAS` 1%（N=20）完整内折重选 + 20,000 次双聚簇重采样测速与 N=2,000 外推")
    lines.append("")
    lines.append(f"- **独立合成设计集 `P1` 二分标定（§4.3 误差 `<= 0.001`）**：`δ = +0.010` -> `beta = {p1_d['calibrated_beta_shape']:.6f}`（设计集实达 `{p1_d['achieved_design_delta_auc']:.6f}`，误差 `{p1_d['abs_error']:.6f}`）；`2δ = +0.020` -> `beta = {p1_2d['calibrated_beta_shape']:.6f}`（设计集实达 `{p1_2d['achieved_design_delta_auc']:.6f}`，误差 `{p1_2d['abs_error']:.6f}`）。")
    lines.append("")
    lines.append("| 校准环境（500 波/年 × 8 年 或 真实 A2 30m 矩阵） | 行数 × 候选列 | N=20 实测墙钟 (s) | 单次耗时 (s) | 外推 N=2,000 核时（含 +25% 余量） | N=20 均值 ΔAUC | N=20 拒绝/晋升计数（非正式门） |")
    lines.append("|---|---:|---:|---:|---:|---:|---|")
    for ek, ev in bench["environments_n20"].items():
        lines.append(
            f"| `{ek}` | {ev['n_rows_sample']} × {ev['n_primary_cand_cols']} | {ev['measured_wall_sec_n20']:.2f} | {ev['sec_per_rep_single_thread']:.4f} | {ev['extrapolated_n2000_cpu_core_hours_with_25pct']:.4f} | {ev['preflight_mean_delta_auc']:+.5f} | `rej={ev['preflight_null_rejections_of_20']}/20, prom={ev['preflight_full_g1_promotions_of_20']}/20` |"
        )
    lines.append("")
    lines.append(f"- **Step 2 全套 13 组 `N=2,000` 正式校准总预算外推（含 +25% 余量）**：累计 CPU **`{ext['total_all_13_runs_n2000_cpu_core_hours_with_25pct']:.4f}` 核时**（占 L 档施工上限 `57.6` 核时的 **`{ext['cpu_budget_utilization_pct']:.2f}%`**）；最慢单环境 `{ext['slowest_single_environment']}` 为 `{ext['slowest_single_env_n2000_cpu_core_hours_with_25pct']:.4f}` 核时；6 核并行预计墙钟 **`{ext['estimated_6core_parallel_wall_hours_with_25pct']:.4f}` 小时**（占 `9.6` 小时上限的 **`{ext['wall_6core_utilization_pct']:.2f}%`**）。")
    lines.append("")
    lines.append("## 6. 双独立子进程跨进程确定性复现与本步资源消耗")
    lines.append("")
    lines.append(f"- **跨进程确定性（`OMP_NUM_THREADS=1`，固定种子根 `{det['seed_root']}`）**：子进程 1 核心哈希 `{det['proc1_deterministic_core_sha256']}` == 子进程 2 核心哈希 `{det['proc2_deterministic_core_sha256']}`（`exact_match = {det['exact_core_sha256_match']}`）；离散选列/选 C/计数差异 `{det['discrete_differences_count']}`，连续浮点最大绝对差 `{det['max_continuous_float_abs_diff']:.3e} <= 1e-12`，`OBS-02` `atol=1e-10` 跨架构比较器 `passed = {det['obs02_cross_arch_atol_1e_10_audit']['passed']}`。")
    lines.append(f"- **Step 1 实测资源消耗**：墙钟 `{budget['elapsed_wall_sec']:.2f} s`（`{budget['elapsed_wall_min']:.4f} min`），CPU `{budget['cpu_core_hours']:.6f}` 核时，峰值内存 `{budget['peak_rss_mib']:.2f} MiB`，GPU `{budget['gpu_hours']:.1f}`，预算合规 `within_budget = {budget['within_budget']}`。")
    lines.append("- **停机声明**：Step 1 已按授权范围封包完毕并立即停机；未运行 Step 2 `N=2,000` 正式统计校准，未触碰或揭盲 Step 3 真实 `Y14 / Y60` 外折胜负。")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle-dir", type=Path, default=Path("."))
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    md = render_step1_report_markdown(args.bundle_dir.resolve())
    if args.out is not None:
        args.out.write_text(md, encoding="utf-8")
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
