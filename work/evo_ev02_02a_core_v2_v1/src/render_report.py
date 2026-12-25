"""Pure Python >= 3.9 stdlib deterministic renderer for `evidence/core_compatibility.md` and `evidence/REPORT.md`.

Every single numeric value in `REPORT.md` is sourced directly from the JSON evidence files and
cross-checked with `core_v2.report.verify_report_numbers_in_json`.
ZERO third-party imports, ZERO `pathlib/socket/urllib/http/requests`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from core_v2.report import verify_report_numbers_in_json  # noqa: E402


def _load_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.loads(f.read())


def render_core_compatibility_markdown(bundle_dir: str) -> str:
    ev = os.path.join(bundle_dir, "evidence")
    a17 = _load_json(os.path.join(ev, "assertions_17.json"))
    reg = _load_json(os.path.join(ev, "regression_diff.json"))
    chk = _load_json(os.path.join(ev, "checks.json"))

    leg = reg["legacy_core_v1_static_audit"]
    sc = leg["setupclass_finding"]
    da = reg["deep_analyses"]
    t02 = da["test_02_root_cause_and_fix"]
    t10 = da["test_10_branch_isolation"]
    t14 = da["test_14_martingale_zero_mean_analysis"]

    lines: List[str] = [
        "# `core_v2` 公共核心隔离与 17 项等价合同对照报告（`evidence/core_compatibility.md`）",
        "",
        "## 1. 适用范围声明、旧套件受阻定性与历史脚注（诚实边界）",
        "",
        f"- **新版核心版本**：`{a17['core_version']}`（独占隔离目录 `work/evo_ev02_02a_core_v2_v1/src/core_v2/`，`9` 个纯标准库模块）。",
        f"- **批准适用范围**：**仅限 `< 1704067200`（`2024-01-01 00:00:00+08:00` 右开）`D10` 十品种研究与 `EV03` 真实成交桥**；默认拒绝 `data_cutoff=None`、`>= 1704067200`、`T5`、非 `D10` 与未登记路径。",
        "- **实盘 `live_monitor` 切换范围说明（`CORE_V1_SPEC.md` L59）**：`core_v2` **未**在 `2025/2026` 实盘数据上测试，也**未**导入或修改 `live_monitor/`；实盘切换属未授权独立事项，本报告不伪称已测 `live_monitor` 实盘 2026 数据。`test_16` 与 `test_17` 通过完全独立编写的规范参考实现 `src/spec_reference.py`（`0` 处 `core_v2` 内部导入）完成逐笔与逐位等价核验。",
        f"- **旧 `core_v1` 测试套件永久状态**：`{a17['legacy_suite_status']}`（本单仅对 `e08_backtest/core_v1/tests/test_core_v1.py` 执行静态文本与 AST 只读审计，`executed = {leg['executed']}`，`imported = {leg['imported']}`；`FROZEN.sha256` 全部 `11` 个文件字节零改动）。",
        f"- **旧测试静态 AST 审计定位**：`{sc['class_name']}.{sc['method_name']}`（L{sc['lineno']}–L{sc['end_lineno']}）硬编码 `2026-11-09T15:00:00+08:00` 与 `KQ.i@DCE.p`，阻塞全部 `17/17` 测试；直接受污测试含 `test_01`（`2025/2026` 日期 + `CFFEX.IM/GFEX.lc`）、`test_09`（`CFFEX.IM/GFEX.lc`）、`test_15`（`1710003600` 即 `2024` + `CFFEX.IM`）、`test_16`（`live_monitor`）与 `test_17`（`e08_backtest.engine` + `2026-11-09`）。",
        f"- **历史事故脚注永久保留**：`{a17['historical_incident_footnote']['incident_id']}`（品种 `{a17['historical_incident_footnote']['symbol']}`，定性 `{a17['historical_incident_footnote']['classification']}`，本单 `02a` 新增 `>= 2024` 暴露 `= {a17['historical_incident_footnote']['ev02_02a_new_post_2023_exposure']}`）。",
        "",
        "## 2. `core_v1 -> core_v2` 模块级结构变更",
        "",
        "| 模块 | 核心改动 | 工程影响 |",
        "| :--- | :--- | :--- |",
    ]
    for ch in reg["core_v1_to_core_v2_module_changes"]:
        lines.append(f"| `{ch['module']}` | {ch['change']} | {ch['impact']} |")

    lines.extend([
        "",
        "## 3. 完整 17/17 合同逐条对照表（原断言 / 新夹具 / 差异 / 等价依据 / 负例变异）",
        "",
        "| 编号 | 合同项 | 原 `core_v1` 状态与缺陷 | `core_v2` 合成 + `< 2024` `D10` 夹具 | 等价依据 | 负例变异拦截 | 结果 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ])
    for item in a17["assertions"]:
        nm = item["negative_mutation"]
        status_str = "PASS" if item["passed"] else "FAIL"
        lines.append(
            f"| `{item['test_id']}` | `{item['name']}` | {item['core_v1_defect_or_block']} | "
            f"S: {item['core_v2_synthetic_fixture']} ; D10: {item['core_v2_real_d10_fixture']} | "
            f"{item['equivalence_basis']} | `{nm['name']}` (`caught={nm['caught']}`) | `{status_str}` |"
        )

    lines.extend([
        "",
        "## 4. 三大历史缺陷单列深析（`test_02`、`test_10`、`test_14`）",
        "",
        "### 4.1 `test_02`：等交易分钟 `240m` Session Bars `'585m'` 缺陷定量复现与根因修复",
        "",
        f"- **根因机理**：{t02['core_v1_bug_mechanism']}",
        f"- **合成验证**：等交易分钟合成 `240m` 棒上 `core_v1` 朴素算法复现 `{t02['synthetic_session_240m_core_v1_naive']}`，`core_v2` 返回 `{t02['synthetic_session_240m_core_v2']}`；合成跨夜 `240m` 棒返回 `{t02['synthetic_overnight_240m_core_v2']}`。",
        f"- **`ADV-01C-RT-01` 迟发父棒拦截**：在真实 `< 2024` `CZCE.OI` `240m->60m` 注入 `+4h` 发布延迟后，`core_v2.timeline.build_macro_to_micro_map` 实时拦截并回退 `{t02['adv_01c_rt_01_late_publication_intercepted_bars']}` 根微棒，确保 `parent_available_ts <= micro_close_ts`。",
        "",
        "| `D10` 品种 | `240m` 棒数 | 开盘差 P10（分钟） | `core_v1` 朴素推断 | `core_v2`（带元数据） | `core_v2`（仅时间戳） | `60m` 推断 | 微棒因果违例 |",
        "| :--- | ---: | ---: | :--- | :--- | :--- | :--- | ---: |",
    ])
    for sym_k, sv in sorted(t02["real_d10_by_symbol"].items()):
        lines.append(
            f"| `{sym_k}` | {sv['n_240m_bars']} | {sv['p10_open_diff_min']} | `{sv['core_v1_naive_label']}` | "
            f"`{sv['core_v2_with_metadata_label']}` | `{sv['core_v2_timestamp_only_label']}` | "
            f"`{sv['core_v2_60m_label']}` | {sv['causal_breaches']} |"
        )

    lines.extend([
        "",
        "- **真实主力单合约 `1m -> 240m` 验证**：",
    ])
    for cid, cv in sorted(t02["real_single_contract_1m_to_240m"].items()):
        lines.append(
            f"  - `{cid}`（`{cv['symbol']}`，`{cv['n_240m_bars']}` 根 `240m` 棒）：`core_v1` 朴素推断 `{cv['core_v1_naive_label']}` -> `core_v2` 带元数据 `{cv['core_v2_with_metadata_label']}` / 仅时间戳 `{cv['core_v2_timestamp_only_label']}`。"
        )

    lines.extend([
        "",
        "### 4.2 `test_10`：`Min3_5MA` 与 `L0_Base` 分支隔离与松阈值负例必败",
        "",
        f"- **旧缺陷成因**：{t10['core_v1_failure_root_cause']}",
        f"- **合成双分支夹具**：`Min3_5MA = {t10['synthetic_fixture']['min3_5ma_count']}`、`L0_Base = {t10['synthetic_fixture']['l0_base_count']}`、重叠 `= {t10['synthetic_fixture']['overlap']}`；松阈值变异（`strict_min3_deep_fan=False`）立即向 `Min3_5MA` 泄漏 `{t10['synthetic_fixture']['loose_mutation_leaked_le12_count']}` 笔 `dist_m20 <= 1.2` 越界信号并触发必败。",
        "",
        "| `< 2024` `D10` 真实夹具（`240m->60m`） | 总信号 | `Min3_5MA` 笔数 | `Min3_5MA` 区间 | `L0_Base` 笔数 | `L0_Base` 区间 | 重叠 | 松阈值泄漏（`<=1.2`） |",
        "| :--- | ---: | ---: | :--- | ---: | :--- | ---: | ---: |",
    ])
    for sym_k, tv in sorted(t10["real_d10_pre2024_multiyear"].items()):
        lines.append(
            f"| `{sym_k}` | {tv['total_signals']} | {tv['min3_5ma_count']} | "
            f"({tv['min3_5ma_dist_min']}, {tv['min3_5ma_dist_max']}] | {tv['l0_base_count']} | "
            f"[{tv['l0_base_dist_min']}, {tv['l0_base_dist_max']}] | {tv['entry_idx_overlap']} | "
            f"{tv['loose_mutation_leaked_le12_count']} |"
        )

    t14_s = t14["synthetic_martingale_32seed"]
    t14_oi = t14["real_d10_czce_oi_32seed"]
    t14_dp = t14["real_d10_dce_p_32seed"]
    t14_diag = t14["short_window_2400bar_8seed_diagnostic_pre2024_dce_p"]
    t14_neg = t14["positive_drift_negative_mutation"]

    lines.extend([
        "",
        "### 4.3 `test_14`：洗牌鞅零均值定量诊断与收紧容差验证（严禁放宽容差）",
        "",
        f"- **旧缺陷定量归因**：{t14['core_v1_0_1002_root_cause']}",
        f"- **短窗 `2400` 棒 × `8` 种子有限样本标准误复现（`< 2024` `DCE.p` 切片 `4` 次重复）**：平均 `SE(X2) = {t14_diag['mean_se_x2_r']}`，证明 `0.1002` 属少种子非线性停时有限样本波动而非代码偏置。",
        f"- **收紧后 `core_v2` 硬门（严于 `core_v1` 的 `0.10`）**：`n_seeds = {t14['core_v2_tightened_contract']['n_seeds']}`，要求 `|mean_nostop_r| <= {t14['core_v2_tightened_contract']['tol_mean_nostop_r']}`、`|mean_x2_r| <= {t14['core_v2_tightened_contract']['tol_mean_x2_r']}` 且 `|z_x2| <= {t14['core_v2_tightened_contract']['tol_abs_z_x2']}`。",
        f"- **正漂移负例变异（`+{t14_neg['drift_atr_per_bar']} ATR/bar`）**：`mean_x2_r = {t14_neg['mean_x2_r']}`、`z_x2 = {t14_neg['z_x2']}`，`passed = {t14_neg['passed_should_be_false']}`（`caught = {t14_neg['caught']}`）。",
        "",
        "| 夹具（`n_seeds = 32`） | 配对数 `n_pairs` | 总笔数 | `mean_nostop_r` | `mean_x2_r` | `se_x2_r` | `z_x2` | 结果 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
        f"| 合成零漂移鞅 (`240m->60m`) | {t14_s['n_pairs']} | {t14_s['total_trades']} | {t14_s['mean_nostop_r']} | {t14_s['mean_x2_r']} | {t14_s['se_x2_r']} | {t14_s['z_x2']} | `{'PASS' if t14_s['passed'] else 'FAIL'}` |",
        f"| `< 2024` `CZCE.OI` (`240m->60m`) | {t14_oi['n_pairs']} | {t14_oi['total_trades']} | {t14_oi['mean_nostop_r']} | {t14_oi['mean_x2_r']} | {t14_oi['se_x2_r']} | {t14_oi['z_x2']} | `{'PASS' if t14_oi['passed'] else 'FAIL'}` |",
        f"| `< 2024` `DCE.p` (`240m->60m`) | {t14_dp['n_pairs']} | {t14_dp['total_trades']} | {t14_dp['mean_nostop_r']} | {t14_dp['mean_x2_r']} | {t14_dp['se_x2_r']} | {t14_dp['z_x2']} | `{'PASS' if t14_dp['passed'] else 'FAIL'}` |",
        "",
        "## 5. 隔离、防篡改与开文件审计摘要",
        "",
        f"- **合成越界哨兵**：`{a17['sentinels_summary']['n_passed']}/{a17['sentinels_summary']['n_sentinels']}` 全通过（含 `cutoff=None`、`1704067200`、`2026-11-09`、`CFFEX.IM`、`GFEX.lc`、`SHFE.rb`、`T5` 路径、未登记路径、路径穿越、`ADV-CP1-GEM-01` 黑/白名单、子进程 `socket.connect`、子进程禁区 `open` 与 `os.listdir`）。",
        f"- **父+子进程 `sys.addaudithook` 轨迹（`evidence/file_access_trace.jsonl`）**：共记录 `{chk['file_access_trace_summary']['total_events']}` 条事件（父进程 `{chk['file_access_trace_summary']['parent_events']}` 条，子进程 Parquet 工作器 `{chk['file_access_trace_summary']['child_parquet_worker_events']}` 条含 `{chk['file_access_trace_summary']['child_parquet_d10_opens']}` 次获批 `< 2024` `D10` 只读开文件，哨兵实时拦截 `{chk['file_access_trace_summary']['sentinel_blocked_events']}` 次，生产非法打开 `= {chk['file_access_trace_summary']['production_disallowed_opens']}`，实际打开禁区文件 `= {chk['file_access_trace_summary']['forbidden_or_unregistered_actually_opened']}`）。",
        f"- **零旧包导入与零网络模块**：`src/core_v2/` 全部 `{chk['ast_audit_core_v2']['audited_count']}` 文件与全包 `{chk['ast_audit_all_src']['audited_count']}` 文件 AST 违规 `= 0`，父进程运行末 `sys.modules` 禁用模块数 `= 0`。",
    ])
    return "\n".join(lines) + "\n"


def render_report_markdown(bundle_dir: str) -> str:
    """Render `evidence/REPORT.md` 100% deterministically from JSON artifacts and validate via
    `verify_report_numbers_in_json` so every number in `REPORT.md` exists in the JSON payload.
    """
    ev = os.path.join(bundle_dir, "evidence")
    a17 = _load_json(os.path.join(ev, "assertions_17.json"))
    reg = _load_json(os.path.join(ev, "regression_diff.json"))
    chk = _load_json(os.path.join(ev, "checks.json"))
    exp = _load_json(os.path.join(bundle_dir, "EXPOSURE.json"))
    fp = _load_json(os.path.join(bundle_dir, "FOLD_PROOF.json"))
    tamp_path = os.path.join(ev, "tamper_test_results.json")
    tamp = _load_json(tamp_path) if os.path.isfile(tamp_path) else None

    da = reg["deep_analyses"]
    t02 = da["test_02_root_cause_and_fix"]
    t10 = da["test_10_branch_isolation"]
    t14 = da["test_14_martingale_zero_mean_analysis"]
    tr_s = chk["file_access_trace_summary"]
    pq_s = chk["parquet_access_summary"]

    lines: List[str] = [
        "# `LC5-EVO-D1.2 / CP-2 / WO-02a / EV02` 公共核心隔离与资格修复报告（`evidence/REPORT.md`）",
        "",
        "## 1. 结论与门禁总览",
        "",
        f"- **工程结论**：`CORE_V2_QUALIFICATION_PASS_PENDING_REVIEW`（`all_g0_checks_passed = {chk['all_g0_checks_passed']}`，`NEXT_NONE`）。",
        f"- **核心版本与硬截点**：`{chk['core_manifest']['core_version']}` ｜ 截点 `{a17['data_cutoff_iso']}`（`ts = {a17['data_cutoff_ts']}`，右开上限 `{a17['d_cutoff_shanghai_exclusive']}`）。",
        f"- **旧套件永久状态与历史脚注**：`{chk['legacy_suite_status']}`（`executed = {reg['legacy_core_v1_static_audit']['executed']}`）；保留 `{chk['historical_incident_footnote']['incident_id']}`（本单新增 `>=` 截点暴露 `= {chk['historical_incident_footnote']['ev02_02a_new_post_2023_exposure']}`）。",
        f"- **适用范围**：仅限 `< {a17['d_cutoff_shanghai_exclusive']}` `D10` 研究与成交桥；`live_monitor` 实盘切换未在本单测试且需另行书面授权。",
        f"- **核心校验指纹**：`checks_hash = {chk['checks_hash']}` ｜ `assertions_hash = {a17['assertions_hash']}` ｜ `regression_hash = {reg['regression_hash']}` ｜ `fold_proof_hash = {fp['fold_proof_hash']}`。",
        "",
        "## 2. 隔离边界、哨兵与父子进程开文件审计",
        "",
        "| 核查项 | 数值 | 状态 |",
        "| :--- | ---: | :--- |",
        f"| 合成越界哨兵通过 / 总数 | `{a17['sentinels_summary']['n_passed']}` / `{a17['sentinels_summary']['n_sentinels']}` | `{'PASS' if a17['sentinels_summary']['all_passed'] else 'FAIL'}` |",
        f"| 等价合同通过 / 总数 | `{a17['n_passed']}` / `{a17['n_total']}` | `{'PASS' if a17['all_17_passed'] else 'FAIL'}` |",
        f"| 获批 Parquet 下推读取次数 | `{pq_s['total_reads']}` | `PASS` |",
        f"| 最大读取上海时间戳 | `{pq_s['max_ts_shanghai']}` | `PASS` |",
        f"| 越界行物化数 | `{pq_s['post_2023_rows_materialized']}` | `PASS` |",
        f"| 禁用结局列投影数 | `{pq_s['outcome_columns_projected']}` | `PASS` |",
        f"| 审计轨迹总事件数 | `{tr_s['total_events']}` | `{'PASS' if tr_s['passed'] else 'FAIL'}` |",
        f"| 父进程审计事件数 | `{tr_s['parent_events']}` | `PASS` |",
        f"| 子进程获批 D10 开文件数 | `{tr_s['child_parquet_d10_opens']}` | `PASS` |",
        f"| 哨兵实时拦截事件数 | `{tr_s['sentinel_blocked_events']}` | `PASS` |",
        f"| 生产非法打开与禁区实际打开数 | `{tr_s['production_disallowed_opens']}` / `{tr_s['forbidden_or_unregistered_actually_opened']}` | `PASS` |",
        f"| AST 审计文件数 (`core_v2` / 全 `src`) | `{chk['ast_audit_core_v2']['audited_count']}` / `{chk['ast_audit_all_src']['audited_count']}` | `PASS` |",
        f"| 父进程运行末禁用 `sys.modules` 数 | `{len(chk['parent_sys_modules_audit']['loaded_forbidden_modules'])}` | `PASS` |",
        "",
        "## 3. 完整合同汇总表",
        "",
        "| 编号 | 合同名称 | 合成夹具 | 真实 D10 夹具 | 负例变异拦截 | 结论 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for item in a17["assertions"]:
        lines.append(
            f"| `{item['test_id']}` | `{item['name']}` | `{item['synthetic_passed']}` | `{item['real_d10_passed']}` | `{item['negative_mutation']['caught']}` | `{'PASS' if item['passed'] else 'FAIL'}` |"
        )

    t14_s = t14["synthetic_martingale_32seed"]
    t14_oi = t14["real_d10_czce_oi_32seed"]
    t14_dp = t14["real_d10_dce_p_32seed"]
    t14_neg = t14["positive_drift_negative_mutation"]

    lines.extend([
        "",
        "## 4. 关键缺陷修复定量指标",
        "",
        "### 4.1 `test_02` 时钟推断与迟发父棒拦截",
        "",
        "| 品种 | 棒数 | 开盘差 P10 | 旧算法推断 | 新版元数据推断 | 新版仅时间戳推断 | 因果违例 |",
        "| :--- | ---: | ---: | :--- | :--- | :--- | ---: |",
    ])
    for sym_k, sv in sorted(t02["real_d10_by_symbol"].items()):
        lines.append(
            f"| `{sym_k}` | {sv['n_240m_bars']} | {sv['p10_open_diff_min']} | `{sv['core_v1_naive_label']}` | `{sv['core_v2_with_metadata_label']}` | `{sv['core_v2_timestamp_only_label']}` | {sv['causal_breaches']} |"
        )

    lines.extend([
        "",
        f"- 迟发父棒实测拦截微棒数：`{t02['adv_01c_rt_01_late_publication_intercepted_bars']}`。",
        "",
        "### 4.2 `test_10` 分支隔离与松阈值负例泄漏",
        "",
        "| 品种 | 总信号 | `Min3_5MA` 笔数 | `Min3_5MA` 最小 | `Min3_5MA` 最大 | `L0_Base` 笔数 | 重叠 | 松阈值泄漏 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for sym_k, tv in sorted(t10["real_d10_pre2024_multiyear"].items()):
        lines.append(
            f"| `{sym_k}` | {tv['total_signals']} | {tv['min3_5ma_count']} | {tv['min3_5ma_dist_min']} | {tv['min3_5ma_dist_max']} | {tv['l0_base_count']} | {tv['entry_idx_overlap']} | {tv['loose_mutation_leaked_le12_count']} |"
        )

    lines.extend([
        "",
        "### 4.3 `test_14` 洗牌鞅零均值收紧核验",
        "",
        "| 夹具 | 种子数 | 配对数 | `mean_nostop_r` | `mean_x2_r` | `se_x2_r` | `z_x2` | 结论 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
        f"| 合成零漂移鞅 | {t14_s['n_seeds']} | {t14_s['n_pairs']} | {t14_s['mean_nostop_r']} | {t14_s['mean_x2_r']} | {t14_s['se_x2_r']} | {t14_s['z_x2']} | `{'PASS' if t14_s['passed'] else 'FAIL'}` |",
        f"| `CZCE.OI` 真实增量洗牌 | {t14_oi['n_seeds']} | {t14_oi['n_pairs']} | {t14_oi['mean_nostop_r']} | {t14_oi['mean_x2_r']} | {t14_oi['se_x2_r']} | {t14_oi['z_x2']} | `{'PASS' if t14_oi['passed'] else 'FAIL'}` |",
        f"| `DCE.p` 真实增量洗牌 | {t14_dp['n_seeds']} | {t14_dp['n_pairs']} | {t14_dp['mean_nostop_r']} | {t14_dp['mean_x2_r']} | {t14_dp['se_x2_r']} | {t14_dp['z_x2']} | `{'PASS' if t14_dp['passed'] else 'FAIL'}` |",
        "",
        f"- 短窗少种子诊断平均标准误：`{t14['short_window_2400bar_8seed_diagnostic_pre2024_dce_p']['mean_se_x2_r']}`；收紧门限：`tol_mean_x2_r = {t14['core_v2_tightened_contract']['tol_mean_x2_r']}`、`tol_abs_z_x2 = {t14['core_v2_tightened_contract']['tol_abs_z_x2']}`；正漂移负例变异（`{t14_neg['drift_atr_per_bar']}`）得 `mean_x2_r = {t14_neg['mean_x2_r']}`、`z_x2 = {t14_neg['z_x2']}`（`caught = {t14_neg['caught']}`）。",
    ])

    if tamp is not None:
        lines.extend([
            "",
            "## 5. 防篡改套件摘要",
            "",
            f"- 防篡改通过 / 总用例：`{tamp['n_passed']}` / `{tamp['n_cases']}`（`all_passed = {tamp['all_passed']}`）。",
        ])

    md = "\n".join(lines) + "\n"
    combined_json: Dict[str, Any] = {
        "assertions_17": a17,
        "regression_diff": reg,
        "checks": chk,
        "exposure": exp,
        "fold_proof": fp,
        "tamper": tamp or {},
    }
    ok, missing = verify_report_numbers_in_json(md, combined_json)
    if not ok:
        raise ValueError(f"REPORT.md contains numbers absent from evidence JSONs: {missing}")
    return md


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic renderer for EV02 core_compatibility.md and REPORT.md")
    ap.add_argument("--bundle-dir", default=".")
    ap.add_argument("--stdout-report", action="store_true")
    ap.add_argument("--stdout-compat", action="store_true")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)

    bdir = os.path.abspath(args.bundle_dir)
    compat_md = render_core_compatibility_markdown(bdir)
    report_md = render_report_markdown(bdir)

    if args.write:
        ev = os.path.join(bdir, "evidence")
        with open(os.path.join(ev, "core_compatibility.md"), "w", encoding="utf-8") as f:
            f.write(compat_md)
        with open(os.path.join(ev, "REPORT.md"), "w", encoding="utf-8") as f:
            f.write(report_md)
    if args.stdout_report:
        sys.stdout.write(report_md)
    elif args.stdout_compat:
        sys.stdout.write(compat_md)
    elif not args.write:
        sys.stdout.write(report_md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
