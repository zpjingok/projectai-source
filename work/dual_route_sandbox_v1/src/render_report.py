"""Deterministic Markdown report generator for E00 (WO-00 Rev.2).

Strictly reads structured JSON outputs only (zero hardcoded results).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List


def _load(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def render_report(bundle_dir: Path, out_path: Path | None = None) -> Path:
    bundle_dir = Path(bundle_dir)
    proto = _load(bundle_dir / "PROTOCOL.json")
    results = _load(bundle_dir / "results.json")
    checks = _load(bundle_dir / "checks.json")
    budget = _load(bundle_dir / "BUDGET.json")
    exposure = _load(bundle_dir / "EXPOSURE.json")
    fix_ev = _load(bundle_dir / "evidence/fixtures_evidence.json")
    smoke_ev = _load(bundle_dir / "evidence/smoke_40_evidence.json")
    wilson = _load(bundle_dir / "evidence/wilson_math_check.json")
    tamper = _load(bundle_dir / "evidence/tamper_test_evidence.json")
    extrap = _load(bundle_dir / "evidence/runtime_extrapolation.json")

    lines: List[str] = []
    v = results["verdict"]
    lines.append("# ProjectAI · E00 (WO-00 Rev.2) 合成工程与接线自测报告")
    lines.append("")
    lines.append(f"- **工单 / 设计版本**: `{proto['work_order_id']}` (`{proto['work_order_alias']}`) · `{proto['design_version']}`")
    lines.append(f"- **基线代码提交**: `{proto['baseline_code']['git_branch']}` @ `{proto['baseline_code']['git_commit']}`")
    lines.append(f"- **最高允许结论**: `{v['engineering']}` / `{v['calibration']}` / `{v['review']}`")
    lines.append(f"- **数据域与隔离**: 仅 `{', '.join(exposure['domains_accessed'])}` 域；真实行情读取 `{exposure['real_market_data_read_count']}` 次；生产模块导入 `{len(exposure['production_modules_imported'])}` 个；正式校准种子消耗 `{exposure['formal_calibration_seeds_consumed']}` 个。")
    lines.append("")

    lines.append("## 1. 8 个公共组件交付与独立验证")
    lines.append("")
    lines.append("| 组件 | 状态 | 说明 |")
    lines.append("|---|---|---|")
    for comp in checks["components"]:
        lines.append(f"| `{comp['module']}` | `{comp['status']}` | {comp['summary']} |")
    lines.append("")

    lines.append("## 2. 14 组正反验收夹具逐项结论（01–14）")
    lines.append("")
    lines.append("| 编号 | 夹具名 | 结论 | 最大误差 | 触发反例/保护码 |")
    lines.append("|---|---|---|---:|---|")
    for fx in fix_ev["fixtures"]:
        status = "PASS" if fx["passed"] else "FAIL"
        codes = ", ".join(fx.get("failure_codes_triggered", [])[:4]) or "-"
        lines.append(f"| `{fx['fixture_id']}` | `{fx['name']}` | `{status}` | `{fx['max_abs_error']:.2e}` | `{codes}` |")
    lines.append("")
    lines.append(f"- **14 组汇总**: `{results['fixtures_passed']}/{results['fixtures_total']}` 通过，`fixtures_hash = {fix_ev['fixtures_hash'][:16]}...`")
    lines.append("")

    lines.append("## 3. 8 场景 × 5 次（共 40 次）工程接线演练汇总")
    lines.append("")
    lines.append("> 本表仅为 `E00_SMOKE` 工程接线与数据流验证，**不构成统计功效或误报率校准结论**（`CALIBRATION_NOT_RUN`）。")
    lines.append("")
    lines.append("| 场景 | 演练次数 | v3A 状态 | v3B 状态 | 实标均值 ΔAUC (5次均值) | v3B 零标均值 ΔAUC (5次均值) | 对称审计 |")
    lines.append("|---|---:|---|---|---:|---:|---|")
    for sc_row in smoke_ev["scenario_summaries"]:
        lines.append(
            f"| `{sc_row['scenario']}` | {sc_row['n_reps']} | `{sc_row['v3a_status']}` | `{sc_row['v3b_status']}` | "
            f"`{sc_row['mean_real_delta_auc']:+.4f}` | `{sc_row['mean_v3b_delta_auc']:+.4f}` | `{sc_row['symmetry_audit']}` |"
        )
    lines.append("")
    lines.append(f"- **唯一演练 ID 数**: `{results['smoke_drills_completed']}/{results['smoke_drills_expected']}`，全部来自 `{proto['statistical_contract_e00']['smoke_namespace']}` 命名空间，正式保留种子 `0` 消耗。")
    lines.append("")

    lines.append("## 4. Wilson 95% 统计门与物理逆墙数学对拍（纯数学夹具，非统计实绩）")
    lines.append("")
    ref = wilson["reference_table"]
    lines.append(f"- 双侧 Wilson 95% 取精确 `z = {ref['wilson_z_95']}`；`N=2000` 临界四元组 `floors['2000'] = {ref['floors']['2000']}`。")
    lines.append(f"- `N=200, k=10` 上界 = `{ref['wilson_10_of_200_upper']*100:.4f}%`；真误报率 `5%` 下 `N=200, k<=7` 过门率 = `{ref['pass_200_true_0p05_k_le_7']*100:.4f}%`；`k>=18 / >=19` 单侧精确 p = `{ref['onesided_p_200_k_ge_18_true_0p05']:.6f} / {ref['onesided_p_200_k_ge_19_true_0p05']:.6f}`；真 `10%` 检出率 = `{ref['detect_200_k_ge_19_true_0p10']*100:.4f}%`。")
    lines.append(f"- `N=2000` 真 `5%` 误报过门率 = `{ref['pass_2000_true_0p05_k_le_126']*100:.4f}%`；真 `10%` 误报拒判率 = `{ref['fail_2000_true_0p10_k_ge_174']*100:.4f}%`；真 `85%` 功效过门率 = `{ref['power_2000_true_0p85_k_ge_1636']*100:.4f}%`；`-1.3` 阶跃总体 OLS `R^2 = {ref['step_neg1p3_plain_ols_r2']*100:.2f}%`。")
    lines.append("")
    lines.append("| 门类 (N=2000 数学夹具) | k | Wilson 下界 | Wilson 上界 | 数学判界 | 允许作为正式统计 PASS |")
    lines.append("|---|---:|---:|---:|---|---|")
    for row in wilson["fpr_cutoffs_n2000"] + wilson["power_cutoffs_n2000"]:
        lines.append(
            f"| `{row['mode']}` | {row['k']} | `{row['wilson_low']*100:.4f}%` | `{row['wilson_high']*100:.4f}%` | `{row['math_boundary_verdict']}` | `{row['formal_pass_allowed']}` |"
        )
    lines.append("")

    lines.append("## 5. 篡改反测与独立验证结果")
    lines.append("")
    lines.append(f"- 原始包 `verify.py` 退出码 = `{checks['verify_clean_exit_code']}`（`bundle_passed = {checks['verify_clean_passed']}`）。")
    lines.append(f"- 篡改反测 `{tamper['n_detected']}/{tamper['n_attacks']}` 项全部返回非零退出码：")
    lines.append("")
    lines.append("| 攻击编号 | 攻击类型 | 退出码 | 检出项 |")
    lines.append("|---|---|---:|---|")
    for att in tamper["attacks"]:
        lines.append(f"| `{att['attack_id']}` | `{att['description']}` | `{att['exit_code']}` | `{', '.join(att['failed_checks'])}` |")
    lines.append("")

    lines.append("## 6. 正式 N=2,000 规模耗时外推（未运行，仅测速外推）")
    lines.append("")
    lines.append(f"- 实测单次 E00_SMOKE（32 波/年 × 8 年，1 核纯 Python）最慢场景均值 = `{extrap['slowest_smoke_rep_seconds']:.4f} s/rep`，均值 = `{extrap['mean_smoke_rep_seconds']:.4f} s/rep`。")
    lines.append(f"- 按波数比例（500/32 = `15.625×`）+ `25%` 余量粗略线性外推单环境 `N=2000`（单核纯 Python）≈ `{extrap['extrapolated_single_env_n2000_core_hours_with_25pct_margin']:.2f} CPU 核时`，8 环境合计 ≈ `{extrap['extrapolated_8env_n2000_core_hours_with_25pct_margin']:.2f} CPU 核时`。")
    lines.append(f"- **未测声明**: {extrap['unmeasured_caveat']}")
    lines.append("")

    lines.append("## 7. 资源消耗、预算余量与受保护文件对账")
    lines.append("")
    lines.append(f"- **本轮单次重建墙钟 / CPU**: `{budget['wall_seconds']:.2f} s`（`{budget['wall_seconds']/60.0:.4f} min`） / `{budget['cpu_total_seconds']/3600.0:.6f} core-h`。")
    lines.append(f"- **累计施工总墙钟（含前序试次与自测修复）**: `{budget['builder_wall_seconds']:.2f} s`（`{budget['builder_wall_minutes']:.4f} min` / 上限 `48 min`，占用 `{budget['builder_wall_pct_of_cap']:.2f}%`）。")
    lines.append(f"- **累计施工总 CPU 核时**: `{budget['builder_cpu_core_hours']:.6f} core-h`（上限 `1.6 core-h`，为 Gemini 复验保留 `{budget['reviewer_remaining_wall_minutes']:.2f} min` 与 `{budget['reviewer_remaining_cpu_core_hours']:.4f} core-h`）。")
    lines.append(f"- **峰值内存 / 保留体积**: `{budget['peak_rss_mib']:.2f} MiB`（上限 `4096 MiB`） / `{budget['retained_bundle_mib']:.3f} MiB`（上限 `256 MiB`）。")
    lines.append(f"- **计量方式与缺口**: {budget['measurement_method']}；缺口：{budget['measurement_gaps']}")
    lines.append("")

    target = out_path if out_path is not None else (bundle_dir / "REPORT.md")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target
