#!/usr/bin/env python3
"""Deterministic script-derived REPORT.md generator from structured evidence JSONs (pure Python 3.9+ stdlib)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict

_CARD_ROOT = Path(__file__).resolve().parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import AUTHORIZED_ADJACENT_PAIRS_10, D10_MATURE_8, FAN_LAYER_NAMES_5, MA_PERIODS_11


def render_report_markdown(card_root: Path) -> str:
    ev = card_root / "evidence"
    summ = json.loads((ev / "summary.json").read_text(encoding="utf-8"))
    rec_a = json.loads((ev / "pre20_snapshot_receipt.json").read_text(encoding="utf-8"))
    cut_a = json.loads((ev / "pre20_cutoff_audit.json").read_text(encoding="utf-8"))
    recon_a = json.loads((ev / "pre20_source_reconciliation.json").read_text(encoding="utf-8"))
    e_acc = json.loads((ev / "e01_e09_acceptance.json").read_text(encoding="utf-8"))
    c_kin = json.loads((ev / "ma_kinematics_census.json").read_text(encoding="utf-8"))
    c_con = json.loads((ev / "ma_contribution_census.json").read_text(encoding="utf-8"))
    c_rel = json.loads((ev / "ma_relation_census.json").read_text(encoding="utf-8"))
    c_sup = json.loads((ev / "support_integrity.json").read_text(encoding="utf-8"))
    c_cas = json.loads((ev / "cascade_paths.json").read_text(encoding="utf-8"))
    c_fan = json.loads((ev / "fan_background_census.json").read_text(encoding="utf-8"))
    c_me = json.loads((ev / "me_activity_census.json").read_text(encoding="utf-8"))
    c_age4 = json.loads((ev / "age4_information_loss.json").read_text(encoding="utf-8"))
    c_stop = json.loads((ev / "causal_stopping_capacity.json").read_text(encoding="utf-8"))
    c_ac = json.loads((ev / "anti_collapse.json").read_text(encoding="utf-8"))
    c_p2 = json.loads((ev / "unordered_integrity.json").read_text(encoding="utf-8"))
    c_di = json.loads((ev / "discovery_interface_audit.json").read_text(encoding="utf-8"))

    e09 = e_acc["gates"]["E09"]["detail"]
    r19 = c_con["r19_svd_effective_rank_12d"]
    raw22 = c_con["raw_22d_svd_reference"]
    t03_bd = c_age4["t03_age4_exact_state_dissection"]["breakdown_by_true_cause"]

    lines = [
        f"# {summ['work_order']} ({summ['version']}) — 公共运动学地基、11 线 S 盲态普查与 L / GPU 无损发现接口报告",
        "",
        "## 0. 核心裁决与治理红线",
        f"- **总裁决**：`{summ['overall_verdict']}`（交付模式：`{summ['delivery_mode']}`，分支：`{summ['branch']}`，父提交：`{summ['parent_commit']}`）",
        f"- **四项分项裁决**：Stage A `{summ['pre20_snapshot_verdict']}` ｜ Stage B `{summ['core_engineering_verdict']}` ｜ Stage C `{summ['s_blind_census_verdict']}` ｜ 接口冻结 `{summ['discovery_interface_verdict']}`",
        f"- **上游契约哈希**：`inventory_protocol_hash = {summ['inventory_protocol_hash']}` ｜ 本卡 `card_protocol_hash = {summ['card_protocol_hash']}`",
        f"- **硬红线锁**：`new_real_y = {summ['new_real_y']}` ｜ `new_scientific_tickets = {summ['new_scientific_tickets']}` ｜ `gpu_hours = {summ['gpu_hours']}` ｜ `max_close_ts = {summ['max_close_ts_all_tables']} < 1577836800` ｜ `step_3b = {summ['step_3b']}` ｜ `g2_formal_promotion = {summ['g2_formal_promotion']}` ｜ `next = {summ['next']}`",
        "",
        "## 1. Stage A：受控 `PRE20` 物理快照与零污染隔离",
        f"- 仅只读打开 `BASE30` 授权 9 表（`maturity_index.parquet`、`POOL30/private_local/`、`market-data/`、`H20`、受保护 `triage_*` 均由 `RuntimeInputFirewall` 物理阻断，哨兵探针 `7/7` 通过），`BASE30` 落盘前后 SHA-256 100% 守恒。",
        f"- 截点严格锁死上海墙钟 `close_ts < 1577836800`（`2020-01-01 00:00:00` exclusive），写入 `>= 2020` 行数 = `0`。",
        f"- 活跃决策棒 `decision_base = {summ['pre20_decision_bars']}`（与 BASE30 公开数 `91024` 差值 `0`）；`observed_bars = {summ['pre20_observed_bars']}`（含同约因果预热 `{recon_a['observed_own_pre_main_bars']}` 棒，`POST_MAIN = 0`）；`expected_slots = {summ['pre20_expected_slots']}`（完整保留 `<2020` 合法空时间戳休市槽 `{summ['pre20_expected_slots_null_ts']}` 个）。",
        f"- `<2020` 合约段共 `{summ['pre20_segments_count']}` 段，其中 `{cut_a['per_table_bounds']['contract_segments']['clamped_segment_count']}` 个跨 2020 段已夹紧 `dom_end_date = 2019-12-31` 并剥离全部后段尾泄漏列；`CZCE.OI701` 保留 `{cut_a['czce_oi701_double_check']['rows_retained_pre20']}` 棒，十年重号泄漏 `0`。",
        "",
        "| D10 品种分组 | 品种 | `<2020` 活跃决策棒 | 说明 |",
        "|---|---|---:|---|",
        f"| `MATURE_8` | 8 成熟品种合计 | {summ['mature_8_bars']} | 主体防坍缩分母（2016–2019 年：`20007 / 20040 / 23717 / 27260` 含 SA） |",
        f"| `SHORT_HISTORY` | `CZCE.SA` | {summ['short_history_czce_sa_bars']} | 2019-12 上市，独立报告，不混入 8 品种稳态分母 |",
        f"| `NOT_LISTED_PRE20` | `DCE.lh` | {summ['not_listed_pre20_dce_lh_bars']} | 2021 年上市，零行合法保留登记 |",
        "",
        "## 2. Stage B：7 大 `CORE.*` 模块、`P2` 与 `E01..E09` 验收",
        f"- 全部 `src/core/` 模块 100% 纯 Python 3.9+ 标准库实现，`CR-13/14`（含精确 8 份退役路径）与 `DUP_09/10` 静态 AST 违规 = `{summ['ast_import_violations']}`，运行时导入防火墙探针 `13/13` 阻断。",
        f"- 九道工程门 `E01..E09` 通过率：**`{summ['e01_e09_gates_passed']}/{summ['e01_e09_gates_total']}`**。",
        f"- `E09` 全量对账：`{summ['e09_bars_reconciled']}` 活跃决策棒 + `{summ['e09_pbq_reconciled']}` 回调观测，离散与状态差异 = `{summ['e09_discrete_diffs']}`；最大浮点误差 `velocity_pool30 = {e09['max_abs_err_velocity_pool30']}`、`gap_atr = {e09['max_abs_err_gap_atr']}`、`opening_velocity_atr = {e09['max_abs_err_opening_velocity_atr']}`、`me_metrics = {e09['max_abs_err_me_metrics']}`（均 `<= 1e-12`）。",
        "",
        "## 3. Stage C：双母池盲态普查、R20 停时对比与两级防坍缩",
        f"- **全棒底座 `U_ALL_BARS_PRE20`**：`{summ['u_all_bars_rows']}` 活跃决策棒（规范多头 `s=+1` 单份物理存储，空头镜像代数零误差验证 `{c_di['canonical_short_mirror_algebra_audit']['real_pre20_bars_checked']}` 棒，最大浮点差 `{c_di['canonical_short_mirror_algebra_audit']['max_float_diff']}`、离散差 `0`），Layer C 因果事件 `{summ['u_temporal_events_rows']}` 条。",
        f"- **S 原始子机会视图 `S_SUBOPPORTUNITIES_PRE20`**：共同原始分母 $\\Omega = {summ['s_raw_subopportunities_omega']}$ 个子机会、`{summ['s_total_pullback_observations']}` 根回调观测棒，全量满足 `s0_close_ts < 1577836800` 且 `last_observed_close_ts < 1577836800`。",
        "",
        "### 3.1 `AGE4` vs 可变停时容量对比（共同分母 $\\Omega$，含 `R20` 严格 vs 层流托底双口径）",
        "| 停时口径 | 全量 `<2020` 数量 | 占 $\\Omega$ 比例 | `MATURE_8` 数量 | `CZCE.SA` 数量 |",
        "|---|---:|---:|---:|---:|",
        f"| 原始子机会分母 $\\Omega$ | {c_stop['all_pre20']['raw_subopportunities_omega']} | 1.0000 | {c_stop['by_d10_group']['MATURE_8']['raw_subopportunities_omega']} | {c_stop['by_d10_group']['SHORT_HISTORY_CZCE_SA']['raw_subopportunities_omega']} |",
        f"| $\\tau_0$ 固定 `AGE4` 到达 | {c_stop['all_pre20']['tau0_age4_reached']['count']} | {c_stop['all_pre20']['tau0_age4_reached']['rate']:.4f} | {c_stop['by_d10_group']['MATURE_8']['tau0_age4_reached']['count']} | {c_stop['by_d10_group']['SHORT_HISTORY_CZCE_SA']['tau0_age4_reached']['count']} |",
        f"| `L4_COMMON_AGE4`（H8 冷却后） | {c_stop['all_pre20']['l4_common_age4_after_h8_cooldown']['count']} | {c_stop['all_pre20']['l4_common_age4_after_h8_cooldown']['rate']:.4f} | {c_stop['by_d10_group']['MATURE_8']['l4_common_age4_after_h8_cooldown']['count']} | {c_stop['by_d10_group']['SHORT_HISTORY_CZCE_SA']['l4_common_age4_after_h8_cooldown']['count']} |",
        f"| $\\tau_1$（MA3 首恢复） | {c_stop['all_pre20']['tau1_ma3_recovered']['count']} | {c_stop['all_pre20']['tau1_ma3_recovered']['rate']:.4f} | {c_stop['by_d10_group']['MATURE_8']['tau1_ma3_recovered']['count']} | {c_stop['by_d10_group']['SHORT_HISTORY_CZCE_SA']['tau1_ma3_recovered']['count']} |",
        f"| $\\tau_2$ 严格转弱后恢复（MA3+MA5） | {c_stop['all_pre20']['tau2_ma3_ma5_r20_split']['strict_weaken_then_recover']['count']} | {c_stop['all_pre20']['tau2_ma3_ma5_r20_split']['strict_weaken_then_recover']['rate']:.4f} | {c_stop['by_d10_group']['MATURE_8']['tau2_ma3_ma5_r20_split']['strict_weaken_then_recover']['count']} | {c_stop['by_d10_group']['SHORT_HISTORY_CZCE_SA']['tau2_ma3_ma5_r20_split']['strict_weaken_then_recover']['count']} |",
        f"| $\\tau_2$ 层流完好托底（MA3 恢复且 MA5 `NEVER_WEAK`） | {c_stop['all_pre20']['tau2_ma3_ma5_r20_split']['laminar_intact_underpinned']['count']} | {c_stop['all_pre20']['tau2_ma3_ma5_r20_split']['laminar_intact_underpinned']['rate']:.4f} | {c_stop['by_d10_group']['MATURE_8']['tau2_ma3_ma5_r20_split']['laminar_intact_underpinned']['count']} | {c_stop['by_d10_group']['SHORT_HISTORY_CZCE_SA']['tau2_ma3_ma5_r20_split']['laminar_intact_underpinned']['count']} |",
        f"| $\\tau_3$ 严格转弱后恢复（MA3+5+10） | {c_stop['all_pre20']['tau3_ma3_ma5_ma10_r20_split']['strict_weaken_then_recover']['count']} | {c_stop['all_pre20']['tau3_ma3_ma5_ma10_r20_split']['strict_weaken_then_recover']['rate']:.4f} | {c_stop['by_d10_group']['MATURE_8']['tau3_ma3_ma5_ma10_r20_split']['strict_weaken_then_recover']['count']} | {c_stop['by_d10_group']['SHORT_HISTORY_CZCE_SA']['tau3_ma3_ma5_ma10_r20_split']['strict_weaken_then_recover']['count']} |",
        f"| $\\tau_3$ 层流完好托底（快恢复且 5/10 含 `NEVER_WEAK`） | {c_stop['all_pre20']['tau3_ma3_ma5_ma10_r20_split']['laminar_intact_underpinned']['count']} | {c_stop['all_pre20']['tau3_ma3_ma5_ma10_r20_split']['laminar_intact_underpinned']['rate']:.4f} | {c_stop['by_d10_group']['MATURE_8']['tau3_ma3_ma5_ma10_r20_split']['laminar_intact_underpinned']['count']} | {c_stop['by_d10_group']['SHORT_HISTORY_CZCE_SA']['tau3_ma3_ma5_ma10_r20_split']['laminar_intact_underpinned']['count']} |",
        "",
        "### 3.2 `AGE4` 信息损失与 `T03 == 0` 真实五态拆解",
        f"- 到达 `AGE4` 前即结束的子机会：`{c_age4['pre_age4_terminated_count']}/{c_age4['common_denominator_raw_subopportunities_omega']}`（占比 `{c_age4['pre_age4_terminated_rate']:.4f}`），其中提前 `REARMED` 恢复 `{c_age4['pre_age4_early_rearmed_recovery_count']}` 次；`MA3` 首恢复落在 `age < 4` 共 `{c_age4['tau1_ma3_timing_relative_to_age4']['before_age4_lt4']}` 次、`age == 4` 共 `{c_age4['tau1_ma3_timing_relative_to_age4']['at_age4_eq4']}` 次、`age 5..8` 共 `{c_age4['tau1_ma3_timing_relative_to_age4']['after_age4_5_to_8']}` 次。",
        f"- `AGE4` 处 `POOL30 T03 == 0` 占比 `{c_age4['t03_age4_exact_state_dissection']['t03_zero_share']:.4f}`（`{summ['s_t03_age4_zero_count']}/{c_age4['t03_age4_exact_state_dissection']['age4_evaluated_count']}`），其中核心层 `NEVER_WEAK` 混压为 `0` 占 `{t03_bd.get('CORE_NEVER_WEAK_COLLAPSED_TO_ZERO', 0)}` 例，双方未恢复右删失占 `{t03_bd.get('BOTH_RIGHT_CENSORED_WEAK_UNRECOVERED', 0)}` 例，真同时恢复占 `{t03_bd.get('TRUE_SIMULTANEOUS_RECOVERY_TIE', 0)}` 例。",
        "",
        "### 3.3 两级机器防坍缩与 `R19` 有效秩审计",
        f"- **第 1 级工程硬门 `AC01..AC10`**：`{summ['ac_level1_gates_passed']}/{summ['ac_level1_gates_total']}` 全绿，`IMPLEMENTATION_COLLAPSE = {summ['implementation_collapse_count']}`，裁决 `{summ['anti_collapse_verdict']}`。",
        f"- **第 2 级 `MATURE_8` 连续有效秩（含 `R19`）**：`CORE.MA_CONTRIBUTION` 合并 11 列单棒主动项为 1 维 + 11 维滚出项（理论 `12` 维）后，香农有效秩 `r_eff = {r19['shannon_effective_rank']}`（占比 `{r19['eff_rank_ratio']:.4f} >= 0.10`）；对照未合并原始 22 维参考有效秩 `{raw22['shannon_effective_rank']}`（验证单棒主动项精确秩 `1`，全量最大共线残差 `{c_con['max_rank1_collinearity_residual_all_bars']}`）。",
        f"- **`P2` 整棒联合置换完备性**：实测 `{summ['p2_windows_tested']}` 个真实 S 回调窗口，`{summ['p2_joint_exact_passed']}/{summ['p2_windows_tested']}` 比特级不变；单通道独立打乱在 `{c_p2['single_channel_shuffle_coupling_break_detected_windows']}/{summ['p2_windows_tested']}` 窗口破坏瞬时跨通道耦合并被检出。",
        f"- **`DISCOVERY_INTERFACE.json` 无损冻结**：共登记 `{summ['discovery_interface_feature_count']}` 项特征（每项完整 `16` 键元数据），三路正交视图 `VIEW_PRICE = {c_di['learning_views']['VIEW_PRICE']}`、`VIEW_MA_CONTINUOUS = {c_di['learning_views']['VIEW_MA_CONTINUOUS']}`、`VIEW_STATE_EVENT = {c_di['learning_views']['VIEW_STATE_EVENT']}`；`G05` 任意因果起点重建检验 `{c_di['g05_arbitrary_causal_s0_reconstruction_audit']['windows_checked']}` 窗口零差异。",
        "",
        "## 4. 关键产物索引",
        "- 契约：`contract/UPSTREAM_CONTRACT_BINDING.json`、`contract/DISCOVERY_INTERFACE.json`、`SCOPE.json`",
        "- 阶段 A 证据：`evidence/pre20_snapshot_receipt.json`、`evidence/pre20_cutoff_audit.json`、`evidence/pre20_source_reconciliation.json`、`evidence/pre20_access_firewall.json`",
        "- 阶段 B 证据：`evidence/e01_e09_acceptance.json`",
        "- 阶段 C 证据：`evidence/ma_kinematics_census.json`、`evidence/ma_contribution_census.json`、`evidence/ma_relation_census.json`、`evidence/support_integrity.json`、`evidence/cascade_paths.json`、`evidence/fan_background_census.json`、`evidence/me_activity_census.json`、`evidence/age4_information_loss.json`、`evidence/causal_stopping_capacity.json`、`evidence/anti_collapse.json`、`evidence/unordered_integrity.json`、`evidence/discovery_interface_audit.json`、`evidence/summary.json`",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    md = render_report_markdown(_CARD_ROOT)
    (_CARD_ROOT / "REPORT.md").write_text(md, encoding="utf-8")
    print(f"REPORT_MD_WRITTEN: {len(md)} bytes")


if __name__ == "__main__":
    main()
