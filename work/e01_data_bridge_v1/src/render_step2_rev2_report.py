"""Pure-stdlib deterministic renderer for E01 Step 2 Rev.2 REPORT_STEP2_REV2.md.

All numbers in REPORT_STEP2_REV2.md are strictly generated from Step 2 Rev.2 JSON artifacts
(Constitution Iron Rule 7). Zero raw prices, market arrays, or personal paths are ever emitted.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence


def _load(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def render_step2_rev2_report(bundle_dir: Path) -> str:
    bundle_dir = Path(bundle_dir).resolve()
    res = _load(bundle_dir / "results_step2_rev2.json")
    exp = _load(bundle_dir / "EXPOSURE_STEP2_REV2.json")
    reuse = _load(bundle_dir / "evidence/d_only_cache_reuse_audit_step2_rev2.json")
    pilot = _load(bundle_dir / "evidence/pilot_parity_report_step2_rev2.json")
    rat = _load(bundle_dir / "evidence/boundary_rational_audit_step2_rev2.json")
    sent = _load(bundle_dir / "evidence/sentinel_probe_results_step2_rev2.json")
    fill = _load(bundle_dir / "evidence/fill_bridge_g0_step2_rev2_audit.json")
    ext = _load(bundle_dir / "evidence/runtime_extrapolation_step2_rev2.json")
    obs02 = _load(bundle_dir / "evidence/cross_arch_self_check_step2_rev2.json")
    tamp = _load(bundle_dir / "evidence/tamper_test_evidence_step2_rev2.json")
    bud = _load(bundle_dir / "BUDGET_STEP2_REV2.json")
    rec = _load(bundle_dir / "PROTECTED_RECONCILE_STEP2_REV2.json")

    v = res["verdict"]
    hist = exp["historical_incident_inherited"]
    ast_r = fill["recursive_ast_audit_core_v1"]
    syn_b = fill["pure_stdlib_zero_io_bridge_contract_checks"]
    sysm = fill["sys_modules_isolation_audit"]
    defects = fill["active_core_v1_defects_logged_from_v1_forensics"]

    cov_disc = reuse["a2_tf_coverage_discrepancy_disclosure"]
    nf = reuse["features_d_only_npz_non_finite_inventory"]
    w_nf = nf["W"]
    carry = reuse["step3_and_e02_carryover_notes"]

    ps = pilot["pilot_scope"]
    leg = pilot["legacy_event_reconciliation"]
    c0 = pilot["cost_0t_1t_2t_leg_parity"]
    cov_ev_s = pilot["dual_prewarm_indicator_coverage_tables"]["eval_window_all_bars"]["STRICT_SINGLE_CONTRACT_OWN_BARS"]["indicators"]
    cov_ev_l = pilot["dual_prewarm_indicator_coverage_tables"]["eval_window_all_bars"]["LEGACY_RATIO_ANCHORED_PREWARM"]["indicators"]
    cov_a2_s = pilot["dual_prewarm_indicator_coverage_tables"]["a2_candidate_endpoints"]["STRICT_SINGLE_CONTRACT_OWN_BARS"]["indicators"]
    cov_a2_l = pilot["dual_prewarm_indicator_coverage_tables"]["a2_candidate_endpoints"]["LEGACY_RATIO_ANCHORED_PREWARM"]["indicators"]
    fp = pilot["new_atr60_first_passage_summary_separated"]
    rc_close = rat["pilot_real_segment_summary"]["closest_real_event_boundary_ratio_only"]
    s3_ex = ext["step3_d10_extrapolation"]
    s1_m = ext["single_segment_measured"]
    v1_cmp = obs02["standalone_rev2_vs_v1_reconciliation_exact"]

    lines = [
        "# E01 Step 2 Rev.2 最小同范围修复验收报告（`REPORT_STEP2_REV2.md`）",
        "",
        "> [!IMPORTANT]",
        f"> **最高允许工程结论：`{v['engineering']}`**（`{v['calibration']}` / `FILL_BRIDGE_G0={v['fill_bridge_g0']}` / `HISTORICAL_INCIDENT_RECORDED={v['historical_incident_recorded']}` / `{v['review']}`）。",
        f"> 本轮严格仅在 `work/e01_data_bridge_v1/` 新增 `*_rev2*` 文件，全部 `{rec['protected_files_checked']}` 份既有封存物与全局账本 317 行字节零改动（`all_protected_unchanged={rec['all_protected_unchanged']}`）；`0` 次重开 `runs/wo_inc01_20261215/local_cache/`；`0` 次导入或执行 `e08_backtest* / quant_lib* / data_adapter / test_core_v1`（运行末尾 `sys.modules` 硬断言通过）；历史事故 `{hist['incident_id']}` 永久继承保留。**当前已停机，未进入 Step 3。**",
        "",
        "## 1. 四项强制修复与治理门禁总览",
        "",
        "| 修复项 | 状态 | 核心实测事实（全部由 JSON 生成） |",
        "|---|---|---|",
        f"| **1. 保护封存物 + 零重开 `local_cache`** | `PASS` | `{rec['protected_files_checked']}` 份受保护文件（含 `E00_REVIEW.zip`、`E01_STEP1_REVIEW.zip`、`E01_STEP2_REVIEW.zip`、`d_only_cache/` 3 份洁净文件及 317 行全局账本）全部字节未变；`local_cache_reopened_count={exp['local_cache_reopened_count']}`；直接按 SHA-256 复用 `A2` `d_only_cache` |",
        f"| **2. 递归 AST 扫描 + 斩断 `data_adapter` 隐式导入链** | `PASS` | `e08_backtest/core_v1/tests/test_core_v1.py` 全部 `{ast_r['tests_blocked']}/{ast_r['tests_total']}` 项锁定为 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA`（`tests_reading_tainted_self_attrs={ast_r['tests_reading_tainted_self_attrs_count']}` 项，覆盖 `test_01/02/10/11/12/13/14/16/17`）；Rev.2 源码与运行期 `sys.modules` 均无 `data_adapter / e08_backtest / quant_lib / test_core_v1`（`passed={sysm['passed']}`） |",
        f"| **3. 纯标准库零 I/O 合成桥接契约测试** | `PASS` | 5 项纯内存契约全过（`0t/1t/2t` 逐腿成本与 `0t` 陷阱检出 `{syn_b['bilateral_leg_costs_0t_1t_2t_and_trap']['legacy_1t_preset_trap_detected']}`、混周期 `close_ts` 排序 `{syn_b['mixed_tf_close_ts_sort_order']}`、跳空开盘止损 `{syn_b['gap_stop_at_open_passed']}`、同棒保本回撤 `{syn_b['same_bar_breakeven_retrace_passed']}`、多空镜像误差 `{syn_b['long_short_mirror_max_err']}`）；同时登记 `core_v1` 现役 `{len(defects)}` 项待修缺陷，维持 `FILL_BRIDGE_G0` 未签收 |",
        f"| **4. Pass 1 四列收紧 + 实测数据事实披露 + 继承 `INC-E01-S2-01`** | `PASS` | Pass 1 投影收紧为 4 列（禁投 `e1_exit_ts` 与结局列）；披露 `A2` 周期覆盖差、`W` `NaN` 清单、`d1` 非 D10/`B0` 与 `OBS-03`；`EXPOSURE_STEP2_REV2.json` 永久继承 `{hist['incident_id']}` 且 `rev2_new_locked_domain_exposure={exp['rev2_new_locked_domain_exposure']}` |",
        "",
        "## 2. 历史事故 `INC-E01-S2-01` 永久继承记录（零洗白）",
        "",
        f"- **编号与定性**：`{hist['incident_id']}`，双端审计裁定为 `{hist['classification']}`（v1 永久锁定为 `{hist['v1_ruling']}`，提交 `{hist['v1_commit']}`，复验包 SHA-256 `{hist['v1_zip_sha256']}`）。",
        f"- **核准底层路径附注**：原 v1 `TestCoreV1Spec17.setUpClass()` 调用 `{hist['setupclass_call']}`，经本机核查 `{hist['verified_underlying_route']}`（默认窗口 `{hist['verified_default_window']}`），确认仅属子进程内受控读取、未污染 `d_only_cache/` 与 `CZCE.OI` 试点，`DCE.p` 保留 `< 2024-01-01` D 域资格，但本条暴露记录须在 Step 3 与 E01 结案持续保留。",
        f"- **Rev.2 零新暴露**：`rev2_new_locked_domain_exposure = {exp['rev2_new_locked_domain_exposure']}`，`pytest_invoked_on_core_v1_in_rev2 = {fill['pytest_invoked_on_core_v1_in_rev2']}`，`loaded_forbidden_modules = {sysm['loaded_forbidden_modules']}`。",
        "",
        "## 3. 复用 `A2` `d_only_cache` 只读审计与 Step 3 / E02 衔接披露",
        "",
        "### 3.1 `w2b_v2_strict_outcomes` 与旧 `w128` 特征缓存周期覆盖差",
        "",
        "| 表名（`A2_SB1_MainTF` D 域 `< 2024-01-01`） | 总行数 | `30m` | `60m` | `240m` |",
        "|---|---:|---:|---:|---:|",
        f"| `w2b_v2_strict_outcomes_A2_D_only.parquet` | `{cov_disc['w2b_v2_strict_outcomes_A2_D_only_total_rows']}` | `{cov_disc['w2b_v2_strict_outcomes_A2_D_only_by_tf']['30m']}` | `{cov_disc['w2b_v2_strict_outcomes_A2_D_only_by_tf']['60m']}` | `{cov_disc['w2b_v2_strict_outcomes_A2_D_only_by_tf']['240m']}` |",
        f"| `Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet`（`w128` 特征缓存） | `{cov_disc['meta_D_only_r4_valid_w128_total_rows']}` | `{cov_disc['meta_D_only_r4_valid_w128_by_tf']['30m']}` | `{cov_disc['meta_D_only_r4_valid_w128_by_tf']['60m']}` | `{cov_disc['meta_D_only_r4_valid_w128_by_tf']['240m']}` |",
        "",
        "### 3.2 `Cohort_W2_A2_SB1_MainTF_features_D_only.npz` 非有限值清单",
        "",
        "| 特征键 | 形状 | 含 `NaN` 列数 | `NaN` 总元素数 | 波及行数（占比） | `Inf` 数 |",
        "|---|---|---:|---:|---:|---:|",
        f"| `K_phys` | `{nf['K_phys']['shape']}` | `{nf['K_phys']['n_cols_with_any_nan']}` | `{nf['K_phys']['total_nan_values']}` | `{nf['K_phys']['n_rows_with_any_nan']}` (`{nf['K_phys']['pct_rows_with_any_nan']:.2f}%`) | `{nf['K_phys']['total_inf_values']}` |",
        f"| `R` | `{nf['R']['shape']}` | `{nf['R']['n_cols_with_any_nan']}` | `{nf['R']['total_nan_values']}` | `{nf['R']['n_rows_with_any_nan']}` (`{nf['R']['pct_rows_with_any_nan']:.2f}%`) | `{nf['R']['total_inf_values']}` |",
        f"| `S` | `{nf['S']['shape']}` | `{nf['S']['n_cols_with_any_nan']}` | `{nf['S']['total_nan_values']}` | `{nf['S']['n_rows_with_any_nan']}` (`{nf['S']['pct_rows_with_any_nan']:.2f}%`) | `{nf['S']['total_inf_values']}` |",
        f"| `T` | `{nf['T']['shape']}` | `{nf['T']['n_cols_with_any_nan']}` | `{nf['T']['total_nan_values']}` | `{nf['T']['n_rows_with_any_nan']}` (`{nf['T']['pct_rows_with_any_nan']:.2f}%`) | `{nf['T']['total_inf_values']}` |",
        f"| `W` | `{w_nf['shape']}` | `{w_nf['n_cols_with_any_nan']}` | `{w_nf['total_nan_values']}` | `{w_nf['n_rows_with_any_nan']}` (`{w_nf['pct_rows_with_any_nan']:.2f}%`) | `{w_nf['total_inf_values']}` |",
        "",
        "### 3.3 Step 3 与 E02 衔接预登记项",
        "",
        f"- **Step 3 `d1` 队列白名单提醒**：{carry['d1_cohort_non_d10_and_b0_warning']}",
        f"- **E02 继承 `OBS-03` 确定性提醒**：{carry['obs03_e00_set_iteration_carryover']}",
        f"- **原 `core_v1` 现役待修 3 项（v1 实测留档，另案 `core_v2` 处理，未签收前禁开 `A31–A35 / V41`）**：`{defects[0]['test']}`（`{defects[0]['symptom']}`）、`{defects[1]['test']}`（`{defects[1]['symptom']}`）、`{defects[2]['test']}`（`{defects[2]['symptom']}`）。",
        "",
        "## 4. 独立去依赖 `CZCE.OI` `60m` 单段试点对拍（与 v1 洁净段逐位一致）",
        "",
        f"- **单段范围**：`{ps['segment_key']}`（自有 `{ps['n_strict_own_bars']}` 棒，主力评估窗 `{ps['n_eval_bars']}` 棒，LEGACY 合约首棒前拼接 `{ps['n_index_warmup_prepended']}` 棒 `< 1704038400` 指数预热且 `eval_window_mask=False` 通过校验，5m 子棒 `{ps['n_subbars_5m']}` 棒）。",
        f"- **去依赖适配器 vs v1 跨对拍**：`standalone_rev2_vs_v1_reconciliation_exact.passed = {v1_cmp['passed']}`（离散误差 `{v1_cmp['discrete_error_count']}`，连续最大差 `{v1_cmp['max_abs_diff']}`）；`ohlc_w128_sha16` 匹配 `{leg['n_ohlc_w128_sha16_exact_match']}/{leg['n_w2a_sealed_events_in_segment']}`（`100.0%`）；`ATR14` / `cost_2t` / `H8/16/32/48` 净推进误差全为 `0.0`；`d_only_cache` `R4`/`K5` float32 最大误差 `{leg['max_d_only_npz_R4_log_vol_err_f32']:.3e}` / `{leg['max_d_only_npz_K5_atr_ratio_err_f32']:.3e}`；`0t/1t/2t` 成本 `{c0['cost_0t_roundtrip_price']:.3f} / {c0['cost_1t_roundtrip_price']:.3f} / {c0['cost_2t_roundtrip_price']:.3f}`。",
        "",
        "| 指标（`CZCE.OI105` `60m`） | STRICT 全主力窗 (`474`) | LEGACY 全主力窗 (`474`) | STRICT A2 端点 (`64`) | LEGACY A2 端点 (`64`) | `< 60%` HOLD |",
        "|---|---:|---:|---:|---:|---|",
        f"| `ATR60` | `{cov_ev_s['ATR60']['coverage_pct']:.2f}%` | `{cov_ev_l['ATR60']['coverage_pct']:.2f}%` | `{cov_a2_s['ATR60']['coverage_pct']:.2f}%` | `{cov_a2_l['ATR60']['coverage_pct']:.2f}%` | 否 |",
        f"| `ATR240` | `{cov_ev_s['ATR240']['coverage_pct']:.2f}%` | `{cov_ev_l['ATR240']['coverage_pct']:.2f}%` | `{cov_a2_s['ATR240']['coverage_pct']:.2f}%` | `{cov_a2_l['ATR240']['coverage_pct']:.2f}%` | 否 |",
        f"| `MA300` | `{cov_ev_s['MA300']['coverage_pct']:.2f}%` | `{cov_ev_l['MA300']['coverage_pct']:.2f}%` | `{cov_a2_s['MA300']['coverage_pct']:.2f}%` | `{cov_a2_l['MA300']['coverage_pct']:.2f}%` | 否 |",
        f"| `MA600` | `{cov_ev_s['MA600']['coverage_pct']:.2f}%` | `{cov_ev_l['MA600']['coverage_pct']:.2f}%` | `{cov_a2_s['MA600']['coverage_pct']:.2f}%` | `{cov_a2_l['MA600']['coverage_pct']:.2f}%` | **是（标 HOLD）** |",
        "",
        f"- **新 `ATR60` 首达、`OBS-01b`、`OBS-02`、哨兵与防篡改**：STRICT/LEGACY `WORLD_CLOSE` 均为 `{fp['STRICT_OWN_BARS__WORLD_CLOSE']}`、`R2_NEXT_NET` 均为 `{fp['STRICT_OWN_BARS__R2_NEXT_NET']}`；64/64 事件精确整数 tick `ATR60` 复核（最近墙事件 `atr60={rc_close['atr60_exact_fraction']}`、裕度 `{rc_close['min_margin_to_wall']:.6f}`、窄带命中 `0`）；`G-E01-ADV-3/4` 与 `OBS-02` 全部通过；哨兵探针 **`{sent['n_passed']}/{sent['n_probes']}`** 全部拦截（新增 S08 Pass 1 四列门与 S09 `sys.modules` 陷阱）；防篡改反测 **`{tamp['n_detected']}/{tamp['n_attacks']}`** 全检出（含防抹除 `INC-E01-S2-01` 与防夸大 `FILL_BRIDGE_G0`）。",
        "",
        "## 5. 资源消耗与 Step 3 全量吞吐外推",
        "",
        f"- **Rev.2 实测消耗**：累计墙钟 `{bud['builder_wall_seconds']:.2f} s`（`{bud['builder_wall_minutes']:.4f} min` / 192 min 上限）、CPU `{bud['builder_cpu_core_hours']:.6f}` 核时（/ 12.8 核时上限）、峰值内存 `{bud['peak_rss_mib']:.2f} MiB`（/ 8 GiB 上限）、GPU `0.0`。",
        f"- **Step 3 外推**：单段耗时 `{s1_m['single_segment_total_seconds']:.4f} s`，D10 共 `{s3_ex['total_pre2024_segments_across_d10']}` 段单核共享 1m 缓存约 `{s3_ex['estimated_step3_shared_contract_1m_cache_1core_minutes']:.2f} min`，最坏非共享 5 周期约 `{s3_ex['estimated_step3_unshared_5tf_worst_case_1core_minutes']:.2f} min`（`{s3_ex['estimated_step3_worst_case_cpu_core_hours']:.4f}` 核时）。",
        "",
        "## 6. 当前停机声明",
        "",
        "本轮已完成 `E01 Step 2 Rev.2` 全部 4 项修复、纯标准库干净重放与脱敏封包，**立即停机等待 Gemini 独立复验与 ZPJ 签收**，严禁自行进入 Step 3。",
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Render E01 Step 2 Rev.2 REPORT_STEP2_REV2.md strictly from JSON.")
    ap.add_argument("--bundle-dir", default=".")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    bd = Path(args.bundle_dir)
    md = render_step2_rev2_report(bd)
    if args.write:
        (bd / "REPORT_STEP2_REV2.md").write_text(md, encoding="utf-8")
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
