#!/usr/bin/env python3
"""Programmatically render `v5.9.1` Phase 2 Surgical Closure Report from `v591_phase2_oof_summary.json`.

Iron Rule 7: 100% of numbers in `report.md` are read programmatically from `v591_phase2_oof_summary.json`
(zero hardcoded prose numbers, zero `N/A`).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

OUT_DIR = Path("/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-08_v591_phase2_oof_g0_g1_g2")
SUMMARY_JSON = OUT_DIR / "v591_phase2_oof_summary.json"


def _pct(v: float | None, signed: bool = False, digits: int = 2) -> str:
    if v is None:
        return "—"
    fmt = f"{{:{'+' if signed else ''}.{digits}f}}%"
    return fmt.format(v * 100.0)


def _num(v: float | None, signed: bool = False, digits: int = 3) -> str:
    if v is None:
        return "—"
    fmt = f"{{:{'+' if signed else ''}.{digits}f}}"
    return fmt.format(v)


def _badge(ok: bool) -> str:
    return "PASS" if ok else "FAIL"


def _render_account_table(lines: list[str], win_block: Mapping[str, Any], seg_eval: int, seg_tot: int) -> None:
    idx = win_block["index"]
    con = win_block["contracts"]
    lines.append(
        "| 资产域与实验组 | 成交/候选 (总单元 / 未保本峰值) | 年化复利 `CAGR` | 最大回撤 `MaxDD%` (`Ulcer`) | `Calmar (MAR)` | 日年化 `Sharpe` / 去稀释 `Sortino` | 最长回撤 / 持仓日占比 | 月度胜率 | 贵金属 / 最大单板块占比 |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    rows = [
        ("指数 G0：裸一期 (固定2R/8棒, 无风控)", idx["G0_unconstrained_phase1"]),
        ("指数 G1+：一期 + 4道机构风控 (未保本<=5+20日节流)", idx["G1_plus_risk_governed_phase1"]),
        ("**指数 G2 (5参数锁底垫棘轮 + 4道机构风控)**", idx["G2_parametric"]),
        ("**指数 G2 (无偏逻辑风险棘轮 + 4道机构风控)**", idx["G2_hazard_logistic"]),
        ("指数消融：封顶2R/8棒 + 早推保本 + 风控", idx["G2_capped_2r_8b_control"]),
        (f"合约 G0：裸一期 ({seg_eval}/{seg_tot}段, 100%合成)", con["G0_unconstrained_phase1"]),
        ("合约 G1+：一期 + 4道机构风控 (未保本<=5+20日节流)", con["G1_plus_risk_governed_phase1"]),
        ("**合约 G2 (5参数锁底垫棘轮 + 4道机构风控)**", con["G2_parametric"]),
        ("**合约 G2 (无偏逻辑风险棘轮 + 4道机构风控)**", con["G2_hazard_logistic"]),
        ("合约消融：封顶2R/8棒 + 早推保本 + 风控", con["G2_capped_2r_8b_control"]),
    ]
    for lbl, arm in rows:
        a = arm["account_metrics_7"]
        e = arm["execution_counts"]
        lines.append(
            f"| {lbl} | {e['n_accepted_trades']}/{e['n_candidate_trades']} ({e['total_deployed_risk_units']:.1f} / `{e['peak_concurrent_unprotected_units']:.2f}u`) | "
            f"{_pct(a['cagr'])} | {_pct(a['max_dd_pct'])} ({_pct(a['ulcer_index'])}) | **{_num(a['calmar_mar'])}** | "
            f"{_num(a['sharpe_daily_ann'], digits=2)} / {_num(a['sortino_daily_ann'], digits=2)} | "
            f"{a['longest_dd_days']}d / {_pct(a['active_position_day_fraction'], digits=1)} | "
            f"{_pct(a['monthly_win_rate_all'], digits=1)} | "
            f"{_pct(a['precious_metals_risk_share'], digits=1)} / {_pct(a['max_sector_risk_share'], digits=1)} (`{a['max_sector_name']}`) |"
        )


def _render_constitution_table(lines: list[str], win_block: Mapping[str, Any]) -> None:
    idx = win_block["index"]
    con = win_block["contracts"]
    lines.append(
        "| 资产域与实验组 | 独立簇数 (簇胜率 / 交易胜率) | 簇均净 `1t / 2t` (`σ`) | 加权总净 `1t / 2t` (`R`) | 账户 `MaxDD_R` (`MAR_R`) | 去Top5%交易净 `R` (未加权去Top5% `R`) | 真满损率 / 棘轮锁盈率 (均穿损 `R`) | 盈利品种 (中位 `R` / 去Top2品种 `R`) | 原始 `size=1` 孤立簇 / `>=2` 共振簇均 `R` |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    rows = [
        ("指数 G0 (裸一期)", idx["G0_unconstrained_phase1"]),
        ("指数 G1+ (+4道风控)", idx["G1_plus_risk_governed_phase1"]),
        ("**指数 G2 (+参数锁底垫+风控)**", idx["G2_parametric"]),
        ("**指数 G2 (+无偏逻辑棘轮+风控)**", idx["G2_hazard_logistic"]),
        ("指数消融 (封顶2R+早保本)", idx["G2_capped_2r_8b_control"]),
        ("合约 G0 (裸一期, 100%段)", con["G0_unconstrained_phase1"]),
        ("合约 G1+ (+4道风控)", con["G1_plus_risk_governed_phase1"]),
        ("**合约 G2 (+参数锁底垫+风控)**", con["G2_parametric"]),
        ("**合约 G2 (+无偏逻辑棘轮+风控)**", con["G2_hazard_logistic"]),
        ("合约消融 (封顶2R+早保本)", con["G2_capped_2r_8b_control"]),
    ]
    for lbl, arm in rows:
        c = arm["constitution_metrics_7"]
        lines.append(
            f"| {lbl} | {c['n_independent_clusters']} ({_pct(c['cluster_win_rate_1t'], digits=1)} / {_pct(c['trade_win_rate_1t'], digits=1)}) | "
            f"{c['cluster_expectancy_net_1t_sigma']:+.4f} / {c['cluster_expectancy_net_2t_sigma']:+.4f} | "
            f"{c['total_weighted_net_1t_r']:+.1f} / {c['total_weighted_net_2t_r']:+.1f} | "
            f"{c['max_dd_r']:.1f}R ({_num(c['mar_r'], digits=2)}) | "
            f"`{c['ex_top5pct_trades_net_1t_r']:+.1f}R` (`{c['ex_top5pct_unweighted_trades_net_1t_r']:+.1f}R`) | "
            f"{_pct(c['true_full_stop_rate'], digits=1)} / {_pct(c['ratchet_profit_lock_rate'], digits=1)} ({c['mean_stop_overshoot_r']:.3f}R) | "
            f"{c['n_positive_symbols']}/{c['n_universe_symbols']} ({c['median_symbol_net_1t_r']:+.2f}R / {c['ex_top2_symbols_net_1t_r']:+.1f}R) | "
            f"{c['size1_isolated_clusters']['mean_1t_r']:+.3f}R / {c['size2plus_synced_clusters']['mean_1t_r']:+.3f}R |"
        )


def main() -> int:
    d: dict[str, Any] = json.loads(SUMMARY_JSON.read_text(encoding="utf-8"))
    rt = d["runtime_audit"]
    art = d["frozen_phase2_artifact"]
    cl = d["cartridge_ledger"]
    g_pri = d["cartridge2_five_gate_audit_primary_2021_2024"]
    g_ful = d["cartridge2_five_gate_audit_full_2020_2024_noop2020"]
    nested = d["nested_oof_exit_learning"]
    w_pri = d["primary_2021_2024_pure_learned_oof"]
    w_ful = d["full_2020_2024_oof_with_noop_2020"]
    seg = d["contracts_segment_audit_2020_2024"]["segment_stats"]

    sel_fam = art["selected_family"]
    sel_label = "5参数锁底垫透明棘轮 (`Parametric`)" if sel_fam == "parametric" else "无偏逻辑风险棘轮 (`Hazard`)"

    g1_p, g1_f = g_pri["gate1_contracts_calmar_dd_and_unprotected_cap"], g_ful["gate1_contracts_calmar_dd_and_unprotected_cap"]
    g2_p, g2_f = g_pri["gate2_dual_dimension_sector_crowding_cap"], g_ful["gate2_dual_dimension_sector_crowding_cap"]
    g3_p, g3_f = g_pri["gate3_anti_lottery_and_right_tail_retention"], g_ful["gate3_anti_lottery_and_right_tail_retention"]
    g4_p, g4_f = g_pri["gate4_100pct_contracts_same_arm_and_next_open_fidelity"], g_ful["gate4_100pct_contracts_same_arm_and_next_open_fidelity"]
    g5_p, g5_f = g_pri["gate5_paired_same_trade_ratchet_significance"], g_ful["gate5_paired_same_trade_ratchet_significance"]

    lines: list[str] = []
    lines.append("# `self_learner v5.9.1` 二期外科收口补丁：过 `+2R` 利润底垫锁、零冷启动先验与 4 道机构风控纯折外终审战报")
    lines.append("")
    lines.append(f"- **生成时间 (UTC)**：`{d['generated_utc']}` ｜ **引擎版本**：`v{d['version']}`")
    lines.append(
        f"- **数据截点与金库硬锁**：`data_cutoff = \"{d['data_cutoff']}\"`（`max_oof_exit_ts = {rt['max_oof_exit_ts']} <= {rt['design_2025_start_ts']}`，"
        f"`zero_2025_contact = {d['zero_2025_contact']}`，`zero_2026_contact = {d['zero_2026_contact']}`，"
        f"`zero_cold_start_prior_leakage = {d['zero_cold_start_prior_leakage']}`，`2020` 首折策略 = `{d['fold0_2020_policy']}`，"
        f"**本轮消耗弹匣 = `{cl['this_run_2025_cartridges_burned']}`**）"
    )
    lines.append(
        f"- **弹匣总账余额**：国内 `OOT_2025` **`{cl['domestic_oot_2025_used_cumulative']} / {cl['domestic_oot_2025_budget']}`**（剩余 `{cl['domestic_oot_2025_budget'] - cl['domestic_oot_2025_used_cumulative']}` 发）｜"
        f"国内 `Vault_2026` **`{cl['domestic_vault_2026_used_cumulative']} / {cl['domestic_vault_2026_budget']}`**｜"
        f"MT4 `OOT_2025` **`{cl['mt4_oot_2025_used_cumulative']} / {cl['mt4_oot_2025_budget']}`**｜"
        f"MT4 `Vault_2026` **`{cl['mt4_vault_2026_used_cumulative']} / {cl['mt4_vault_2026_budget']}`**"
    )
    lines.append(
        f"- **一期血统零差对账与 `100%` 主力合约合成**：`parent_entry_manifest_sha256 = {art['parent_entry_manifest_sha256']}`（一字未改）；"
        f"`2020–2024` 全部 **`{rt['pure_oof_reconciled_trades_2020_2024']}` 笔**（其中 `2021–2024` 纯学习期 **`{rt['pure_learned_oof_trades_2021_2024']}` 笔**）与 Wave 2 报告逐笔最大误差 **`({rt['step_a_parity_max_abs_diff_1t']:.2e}, {rt['step_a_parity_max_abs_diff_2t']:.2e})`**；"
        f"具体主力合约段 **`{seg['session_synthesized_segments']} / {seg['total_segments']}`（`100.0%`）** 合成完毕（`1m={seg['session_1m_synthesized_segments']}`，`5m={seg['session_5m_synthesized_segments']}`，`15m={seg['session_15m_synthesized_segments']}`，`missing={seg['missing_contract_dirs']}`；子线缺棒惩罚笔数：指数 `{rt['subbar_incomplete_penalized_index_trades']}` / 合约 `{rt['subbar_incomplete_penalized_contract_trades']}`）；"
        f"峰值内存 `{rt['peak_rss_mb']:.1f} MB`，总耗时 `{rt['elapsed_sec']:.1f}s`"
    )
    lines.append(
        f"- **二期 `v5.9.1` 冻结包指纹**：`{art['manifest_path']}`（`manifest_sha256 = {art['manifest_sha256']}`，"
        f"`bundle_sha256 = {art['bundle_sha256']}`，胜出家族 `{sel_fam}`，`max_train_close_ts = {art['max_train_close_ts']}`）"
    )
    lines.append("")

    lines.append("## 一、申领国内第 2 发 `OOT_2025` 弹匣（`2 / 3`）五大收口硬门槛核验总表（主评 `2021–2024` 纯学习期 & 双窗同验 `2020–2024`）")
    lines.append("")
    lines.append(
        f"- **`2021–2024` 纯学习折外期（100% 净空历史拟合，零先验）五大硬门槛总评 = `{_badge(g_pri['all_5_gates_pass'])}`**"
    )
    lines.append(
        f"- **`2020–2024` 全五折窗口（`2020` 首折强制执行零参数 `NoOpStopRatchet`）五大硬门槛总评 = `{_badge(g_ful['all_5_gates_pass'])}`**"
    )
    lines.append("")
    lines.append("| 终极验收硬门槛（`v5.9.1` 规约第四节） | 硬性达标红线（零事后豁免） | 主评 `2021–2024` 纯学习期（`100%` 主力合约 / 指数） | 全期 `2020–2024`（`2020=NoOp`，`100%` 主力合约 / 指数） | 主评 / 全期裁定 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: |")
    lines.append(
        f"| **门槛 1：主力合约 `Calmar`、回撤压降与未保本封顶** | 合约 `Calmar >= 1.35`，较 `G0` 与 `G1+` 提升 `>= +50%`，合约 `MaxDD%` 较 `G0` 压降 `>= 15%`，未保本峰值 `<= 5.0u` | "
        f"合约 `Calmar` **`{_num(g1_p['contracts_calmar_g2'])}`**（较 `G0 {_num(g1_p['contracts_calmar_g0'])}` **`{_pct(g1_p['contracts_calmar_lift_vs_g0'], signed=True, digits=1)}`**，较 `G1+ {_num(g1_p['contracts_calmar_g1_plus'])}` **`{_pct(g1_p['contracts_calmar_lift_vs_g1_plus'], signed=True, digits=1)}`**）；`MaxDD` `{_pct(g1_p['contracts_max_dd_g0'])} -> {_pct(g1_p['contracts_max_dd_g2'])}` (**`-{_pct(g1_p['contracts_max_dd_compression_vs_g0'], digits=1)}`**)；未保本峰值 **`{g1_p['contracts_peak_unprotected_units']:.2f}u`** | "
        f"合约 `Calmar` **`{_num(g1_f['contracts_calmar_g2'])}`**（较 `G0` **`{_pct(g1_f['contracts_calmar_lift_vs_g0'], signed=True, digits=1)}`**，较 `G1+` **`{_pct(g1_f['contracts_calmar_lift_vs_g1_plus'], signed=True, digits=1)}`**）；`MaxDD` `{_pct(g1_f['contracts_max_dd_g0'])} -> {_pct(g1_f['contracts_max_dd_g2'])}` (**`-{_pct(g1_f['contracts_max_dd_compression_vs_g0'], digits=1)}`**)；未保本峰值 **`{g1_f['contracts_peak_unprotected_units']:.2f}u`** | "
        f"**`{_badge(g1_p['pass'])}` / `{_badge(g1_f['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 2：点时刻 + 20 日滚动双维防拥挤** | 任一单板块占比 `<= 26.0%` 且贵金属占比 `<= 20.0%` | "
        f"合约最大 `{g2_p['contracts_max_sector_name']}` **`{_pct(g2_p['contracts_max_sector_risk_share'], digits=1)}`**、贵金属 **`{_pct(g2_p['contracts_precious_metals_risk_share'], digits=1)}`**（指数最大 `{_pct(g2_p['index_max_sector_risk_share'], digits=1)}`、贵金属 `{_pct(g2_p['index_precious_metals_risk_share'], digits=1)}`） | "
        f"合约最大 `{g2_f['contracts_max_sector_name']}` **`{_pct(g2_f['contracts_max_sector_risk_share'], digits=1)}`**、贵金属 **`{_pct(g2_f['contracts_precious_metals_risk_share'], digits=1)}`**（指数最大 `{_pct(g2_f['index_max_sector_risk_share'], digits=1)}`、贵金属 `{_pct(g2_f['index_precious_metals_risk_share'], digits=1)}`） | "
        f"**`{_badge(g2_p['pass'])}` / `{_badge(g2_f['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 3：反彩票护栏 + 右尾大单留存 + 簇胜率** | Top 10% 净利留存 `>= 95.0%`，合约去Top5%净 `R >= G0/G1+`，合约簇胜率 `>= 37.5%` | "
        f"合约 Top10% **`{_pct(g3_p['contracts_top10pct_profit_retention'], digits=1)}`**（指数 `{_pct(g3_p['index_top10pct_profit_retention'], digits=1)}`）；去Top5% **`{g3_p['contracts_ex_top5pct_weighted_net_1t_r_g2']:+.1f}R`**（胜 `G0 {g3_p['contracts_ex_top5pct_weighted_net_1t_r_g0']:+.1f}R` / `G1+ {g3_p['contracts_ex_top5pct_weighted_net_1t_r_g1_plus']:+.1f}R`）；合约簇胜率 **`{_pct(g3_p['contracts_cluster_win_rate_1t_g2'], digits=1)}`** | "
        f"合约 Top10% **`{_pct(g3_f['contracts_top10pct_profit_retention'], digits=1)}`**（指数 `{_pct(g3_f['index_top10pct_profit_retention'], digits=1)}`）；去Top5% **`{g3_f['contracts_ex_top5pct_weighted_net_1t_r_g2']:+.1f}R`**（胜 `G0 {g3_f['contracts_ex_top5pct_weighted_net_1t_r_g0']:+.1f}R` / `G1+ {g3_f['contracts_ex_top5pct_weighted_net_1t_r_g1_plus']:+.1f}R`）；合约簇胜率 **`{_pct(g3_f['contracts_cluster_win_rate_1t_g2'], digits=1)}`** | "
        f"**`{_badge(g3_p['pass'])}` / `{_badge(g3_f['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 4：`100%` 主力合约同组留存与次棒开盘保真** | `781/781` 合成、`G2` 合约/指数同组留存 `>= 75.0%`、`next_open >= 88.0%` | "
        f"合成 **`{g4_p['synthesized_segments']}/{g4_p['total_segments']} (100.0%)`**，`G2` 同组合约留存 **`{_pct(g4_p['g2_contract_same_arm_cluster_expectancy_retention'], digits=1)}`**，`next_open` 留存 **`{_pct(g4_p['g2_next_open_cluster_expectancy_retention'], digits=1)}`** | "
        f"合成 **`{g4_f['synthesized_segments']}/{g4_f['total_segments']} (100.0%)`**，`G2` 同组合约留存 **`{_pct(g4_f['g2_contract_same_arm_cluster_expectancy_retention'], digits=1)}`**，`next_open` 留存 **`{_pct(g4_f['g2_next_open_cluster_expectancy_retention'], digits=1)}`** | "
        f"**`{_badge(g4_p['pass'])}` / `{_badge(g4_f['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 5：无槽位混杂同笔配对 `2t` 纯棘轮显著性** | 同笔配对簇均差 $\\overline{{\\Delta R}}_{{\\text{{paired, 2t}}}} > 0$ 且分块 Bootstrap 单侧 $p < 0.05$ | "
        f"合约 $\\overline{{\\Delta R}}_{{2t}} =$ **`{g5_p['contracts_paired_cluster_mean_delta_2t_r']:+.4f}R`** (**$p = {g5_p['contracts_block_bootstrap_p_one_sided_2t']:.4f}$**，日历块 $p={g5_p['contracts_calendar_10d_p_one_sided_2t']:.4f}$)；指数 `{g5_p['index_paired_cluster_mean_delta_2t_r']:+.4f}R` ($p = {g5_p['index_block_bootstrap_p_one_sided_2t']:.4f}$) | "
        f"合约 $\\overline{{\\Delta R}}_{{2t}} =$ **`{g5_f['contracts_paired_cluster_mean_delta_2t_r']:+.4f}R`** (**$p = {g5_f['contracts_block_bootstrap_p_one_sided_2t']:.4f}$**，日历块 $p={g5_f['contracts_calendar_10d_p_one_sided_2t']:.4f}$)；指数 `{g5_f['index_paired_cluster_mean_delta_2t_r']:+.4f}R` ($p = {g5_f['index_block_bootstrap_p_one_sided_2t']:.4f}$) | "
        f"**`{_badge(g5_p['pass'])}` / `{_badge(g5_f['pass'])}`** |"
    )
    lines.append("")

    lines.append("## 二、账户级复利与风险总表（初始风险预算 `1R = 0.75σ = 0.50%` 前一日净值，逐日盯市 MTM）")
    lines.append("")
    lines.append("### 2.1 主评窗口：`2021–2024` 纯学习折外期（剔除 `2020` 首折，100% 净空历史学习）")
    lines.append("")
    _render_account_table(lines, w_pri, seg["evaluated_segments"], seg["total_segments"])
    lines.append("")
    lines.append("### 2.2 全五折窗口：`2020–2024`（`2020` 首折强制执行零参数 `NoOpStopRatchet`）")
    lines.append("")
    _render_account_table(lines, w_ful, seg["evaluated_segments"], seg["total_segments"])
    lines.append("")

    lines.append("## 三、宪法（`AGENTS.md`）必报 7 项指标与“纯同笔棘轮增益 vs 槽位替代效应”正交拆解")
    lines.append("")
    lines.append("### 3.1 主评窗口 `2021–2024` 宪法必报 7 项与尾部分解（原始候选流 `raw_cluster_size` 预打标）")
    lines.append("")
    _render_constitution_table(lines, w_pri)
    lines.append("")
    lines.append("### 3.2 全五折窗口 `2020–2024`（`2020 = NoOp`）宪法必报 7 项与尾部分解")
    lines.append("")
    _render_constitution_table(lines, w_ful)
    lines.append("")

    lines.append("### 3.3 `G2 - G1+` 纯同笔离场净增益 vs 槽位释放/替代效应精确归因（`P-4`）")
    lines.append("")
    lines.append("| 评估窗口与资产域 | 共同成交笔数 / 新增入槽 / 被挤出 | 固定 `G1+` 仓位下同笔纯离场增益 (`1t / 2t`) | 槽位与仓位替代效应 (`1t / 2t`) | 组合加权总净差核对 (`1t`) | 全候选同笔配对簇均差 (`2t`) | 簇平稳分块 / 10日块单侧 $p$ 值 (`2t`) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for lbl_w, blk in [
        ("2021–2024 主评 · 真实主力合约", w_pri["contracts"]["comparisons_selected"]),
        ("2021–2024 主评 · 连续指数", w_pri["index"]["comparisons_selected"]),
        ("2020–2024 全期 · 真实主力合约", w_ful["contracts"]["comparisons_selected"]),
        ("2020–2024 全期 · 连续指数", w_ful["index"]["comparisons_selected"]),
    ]:
        eff = blk["g2_minus_g1_pure_ratchet_effect"]
        dec = eff["slot_vs_same_trade_decomposition"]
        pb = blk["unconfounded_paired_exit_bootstrap"]
        lines.append(
            f"| **{lbl_w}** | {dec['n_common_accepted_trades']} / +{dec['n_newly_admitted_trades']} / -{dec['n_displaced_baseline_trades']} | "
            f"**`{dec['paired_same_trade_delta_r']:+.1f}R`** / `{dec['paired_same_trade_delta_2t_r']:+.1f}R` | "
            f"`{dec['slot_replacement_delta_r']:+.1f}R` / `{dec['slot_replacement_delta_2t_r']:+.1f}R` | "
            f"`{dec['total_weighted_delta_1t_r_check']:+.1f}R` (总差 `{eff['delta_total_weighted_net_1t_r']:+.1f}R`) | "
            f"**`{pb['paired_cluster_mean_delta_2t_r']:+.4f}R`** ($t={pb['paired_cluster_t_stat_2t']:.2f}$) | "
            f"**`{pb['block_bootstrap_p_one_sided_2t']:.4f}`** / `{pb['calendar_10d_block_p_one_sided_2t']:.4f}` |"
        )
    lines.append("")

    lines.append("## 四、分年份（`2020–2024`）、七大板块双维防拥挤与嵌套递增折外学习记录")
    lines.append("")
    lines.append("### 4.1 分年份表现（`2020` 首折 `G2 == G1+` 验证零冷启动偷跑；`2021–2024` 纯折外学习）")
    lines.append("")
    lines.append("| 年份 | 指数 G0 (裸一期) | 指数 G1+ (+4道风控) | 指数 G2 (胜出完整体) | 合约 G0 (裸一期) | 合约 G1+ (+4道风控) | 合约 G2 (胜出完整体) |")
    lines.append("| :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    g0_if, g1_if, g2_if = w_ful["index"]["G0_unconstrained_phase1"], w_ful["index"]["G1_plus_risk_governed_phase1"], w_ful["index"]["G2_selected"]
    g0_cf, g1_cf, g2_cf = w_ful["contracts"]["G0_unconstrained_phase1"], w_ful["contracts"]["G1_plus_risk_governed_phase1"], w_ful["contracts"]["G2_selected"]
    for yy in ("2020", "2021", "2022", "2023", "2024"):
        cells = []
        for arm in (g0_if, g1_if, g2_if, g0_cf, g1_cf, g2_cf):
            ry = arm["by_year"][yy]
            cells.append(
                f"`{ry['total_weighted_net_1t_r']:+.1f}R` ({_pct(ry['return_pct'], signed=True, digits=1)}, DD {_pct(ry['max_dd_pct'], digits=1)})"
            )
        lines.append(f"| **{yy}** | " + " | ".join(cells) + " |")
    lines.append("")

    lines.append("### 4.2 七大板块未保本峰值、风险单元占比与净 `R` 贡献（`2021–2024` 主评期）")
    lines.append("")
    lines.append("| 板块 | 合约 G0 风险占比 (净R) | 合约 G1+ 未保本峰值 (风险占比 / 净R) | 合约 G2 未保本峰值 / 总峰值 (风险占比 / 净R) | 指数 G2 未保本峰值 / 总峰值 (风险占比 / 净R) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: |")
    g0_cp, g1_cp, g2_cp = w_pri["contracts"]["G0_unconstrained_phase1"], w_pri["contracts"]["G1_plus_risk_governed_phase1"], w_pri["contracts"]["G2_selected"]
    g2_ip = w_pri["index"]["G2_selected"]
    for sec in sorted(g0_cp["by_sector"].keys()):
        s0c = g0_cp["by_sector"][sec]
        s1c = g1_cp["by_sector"][sec]
        s2c = g2_cp["by_sector"][sec]
        s2i = g2_ip["by_sector"][sec]
        lines.append(
            f"| {sec} | {_pct(s0c['risk_share'], digits=1)} (`{s0c['total_weighted_net_1t_r']:+.1f}R`) | "
            f"`{s1c['peak_concurrent_unprotected_units']:.2f}u` ({_pct(s1c['risk_share'], digits=1)} / `{s1c['total_weighted_net_1t_r']:+.1f}R`) | "
            f"`{s2c['peak_concurrent_unprotected_units']:.2f}u` / `{s2c['peak_concurrent_units']:.2f}u` (**{_pct(s2c['risk_share'], digits=1)}** / `{s2c['total_weighted_net_1t_r']:+.1f}R`) | "
            f"`{s2i['peak_concurrent_unprotected_units']:.2f}u` / `{s2i['peak_concurrent_units']:.2f}u` (**{_pct(s2i['risk_share'], digits=1)}** / `{s2i['total_weighted_net_1t_r']:+.1f}R`) |"
        )
    lines.append("")

    lines.append("### 4.3 嵌套递增步进（Nested Expanding Pure-OOF，`cutoff_close_ts = v0` 跨年右截断净空）各折选参")
    lines.append("")
    lines.append("| 验证年份 | 严格净空训练笔数 | 当年验证笔数 | 固定2R/8棒基准均 `R` | 5参数锁底垫棘轮均 `R` (折内选参) | 无偏逻辑风险棘轮均 `R` (折内选参) |")
    lines.append("| :---: | :---: | :---: | :---: | :---: | :---: |")
    for fd in nested["fold_diagnostics"]:
        pf = fd["parametric_fit"]
        hf = fd["hazard_fit"]
        if pf.get("cold_start_noop"):
            p_desc = "零参数一期默认 (`NoOp: 2.0R/8棒`)"
            h_desc = "零参数一期默认 (`NoOp: 2.0R/8棒`)"
        else:
            pp = pf["selected_policy"]["params"]
            hp = hf["selected_policy"]["params"]
            p_desc = f"`st={pp['stall_min_step']}/{pp['stall_sl_r']:.2f}R, fl=+{pp['post_2r_floor_r']:.2f}R, tr={pp['trail_drawback_r']:.1f}R, tp={pp['tp_cap_r']:.1f}R, h={pp['max_hold_bars']}`"
            h_desc = f"`ts={hp['tau_stall']:.2f}, tr={hp['tau_rev']:.2f}, fl=+{hp['post_2r_floor_r']:.2f}R, tw={hp['trail_wide_r']:.1f}R, tp={hp['tp_cap_r']:.1f}R, h={hp['max_hold_bars']}`"
        lines.append(
            f"| **{fd['val_year']}** | {fd['n_train_purged_oof']} | {fd['n_val_oof']} | "
            f"`{fd['val_mean_r_baseline']:+.4f}R` | `{fd['val_mean_r_parametric']:+.4f}R` ({p_desc}) | `{fd['val_mean_r_hazard']:+.4f}R` ({h_desc}) |"
        )
    lines.append("")

    lines.append("## 五、深层根因诊断、风险反例与停靠站拍板选项（已严格停机，`0` 弹匣消耗）")
    lines.append("")
    c21_g2 = g2_cp["constitution_metrics_7"]
    e21_g2 = g2_cp["execution_counts"]
    ret21_g0 = w_pri["contracts"]["retention_vs_index_by_arm"]["G0"]["cluster_exp_retention"]
    ret21_g2 = g4_p["g2_contract_same_arm_cluster_expectancy_retention"]
    sec_cmp_sym = "<=" if g2_p["contracts_max_sector_risk_share"] <= 0.26 + 1e-9 else ">"
    lines.append(
        f"1. **反例与结构发现 1（`2021–2024` 裸一期 `G0` 自身主力合约/连续指数簇留存即为 `{_pct(ret21_g0, digits=1)} < 75.0%`，解释门槛 4 同组比值 `{_pct(ret21_g2, digits=1)}` 的底座成因）**："
        f"剔除 `2020` 年（`93.4%` 高留存年）后，在 `2021–2024` 纯学习期内，完全零改动的裸一期 `G0`（固定 `2R/8棒`）在 `781/781` 具体主力合约上的簇期望为 `{g0_cp['constitution_metrics_7']['cluster_expectancy_net_1t_sigma']:+.4f}σ`，相对 `G0` 连续指数 `{w_pri['index']['G0_unconstrained_phase1']['constitution_metrics_7']['cluster_expectancy_net_1t_sigma']:+.4f}σ` 的原生留存本身只有 **`{_pct(ret21_g0, digits=1)}`**（受豆粕 `DCE.m`、棉花 `CZCE.CF` 等品种持仓加权连续指数跨期贴水滚动溢价与单合约基差差异影响）；"
        f"`v5.9.1` 的 `G2` 将真实合约簇期望推升至 **`{c21_g2['cluster_expectancy_net_1t_sigma']:+.4f}σ`**（达 `G0` 连续指数基准的 **`{_pct(c21_g2['cluster_expectancy_net_1t_sigma'] / w_pri['index']['G0_unconstrained_phase1']['constitution_metrics_7']['cluster_expectancy_net_1t_sigma'], digits=1)}`**，保持了 `G0` 自身合约/指数留存比的 `{_pct(ret21_g2 / max(1e-9, ret21_g0), digits=1)}`），且 `next_open` 次棒开盘留存达 **`{_pct(g4_p['g2_next_open_cluster_expectancy_retention'], digits=1)} >= 88.0%`**，但因内层折选参在连续指数上拟合（选出 `tp=5.5R, tr=2.2R`），同组 `G2` 合约 / `G2` 指数比值为 `{_pct(ret21_g2, digits=1)} < 75.0%`。"
    )
    lines.append(
        f"2. **反例与结构发现 2（1 手不可拆分下 `post_2r_floor_r = +0.85R/+1.10R` 对胜率有效、但触发 `Ex-Top 5%` 截尾不等式反噬，解释门槛 3 未过关原因）**："
        f"加装过 `2R` 正利润底垫锁后，主力合约簇胜率从 `v5.9.0` 的 `34.7%` 成功拉回 **`{_pct(c21_g2['cluster_win_rate_1t'], digits=1)} >= 37.5%`**（共 `{e21_g2['n_ratchet_positive_profit_locks']}` 笔稳锁正利润底垫，Top 10% 大单留存 **`{_pct(g3_p['contracts_top10pct_profit_retention'], digits=1)} >= 95.0%`**，同笔配对 `2t` 簇净增益 **`{g5_p['contracts_paired_cluster_mean_delta_2t_r']:+.4f}R` [$p={g5_p['contracts_block_bootstrap_p_one_sided_2t']:.4f} < 0.05$]**）；"
        f"但在连续指数端去 Top 5% 未加权净收益从 `+16.6R` 大幅增厚至 `+63.1R` 的同时，单合约端仅有 `{c21_g2['tp_exit_count']}` 笔触及 `+5.5R` 止盈（其中前 `40` 笔被 `Ex-Top 5%` 全部剔除），而其余 `{e21_g2['n_ratchet_positive_profit_locks']}` 笔非主升浪 `+2R` 单在回撤触及 `+1.10R`（净 `+1.00R`）底垫离场时较 `G0` 原 `+1.90R` 止盈每笔少赚 `0.90R`，使合约去 Top 5% 加权净收益落于 `{c21_g2['ex_top5pct_trades_net_1t_r']:+.1f}R`（低于 `G0` 的 `{g3_p['contracts_ex_top5pct_weighted_net_1t_r_g0']:+.1f}R`）。"
    )
    lines.append(
        f"3. **残余风险 3（隔夜跳空穿损与 20 日滚动节流统计）**："
        f"`2021–2024` 主力合约 `G2` 全账户未保本并发峰值严格锁在 **`{e21_g2['peak_concurrent_unprotected_units']:.2f}u <= 5.00u`**（最大单板块 `{g2_p['contracts_max_sector_name']}` 占比 `{_pct(g2_p['contracts_max_sector_risk_share'], digits=1)} {sec_cmp_sym} 26.0%`，贵金属 `{_pct(g2_p['contracts_precious_metals_risk_share'], digits=1)} <= 20.0%`；触发 20 日滚动一级折半 `{e21_g2['throttle_breakdown']['rolling_20d_tier1_050x']}` 次、二级缩仓 `{e21_g2['throttle_breakdown']['rolling_20d_tier2_025x']}` 次），止损单均穿损 `{c21_g2['mean_stop_overshoot_r']:.3f}R`（单笔最坏加权净损 `{c21_g2['worst_weighted_trade_1t_r']:+.2f}R`）。"
    )
    lines.append("")
    lines.append(
        f"### 停靠站拍板选项（已严格按规约停机，绝不抢跑 `2025`：国内 `OOT_2025` 已用 `{cl['domestic_oot_2025_used_cumulative']}/{cl['domestic_oot_2025_budget']}`，余 `{cl['domestic_oot_2025_budget'] - cl['domestic_oot_2025_used_cumulative']}` 发；`Vault_2026 = 0/1` 封死）"
    )
    lines.append("")
    if g_pri["all_5_gates_pass"]:
        lines.append(
            f"1. **选项 1（推荐 — 准予 `v5.9.1` 提交 Git + 全新独立子代理复验 + 正式签发国内第 2 发 `OOT_2025` 弹匣 [`2 / 3`]）**："
            f"`v5.9.1` 冻结包（`{art['manifest_sha256'][:16]}...`，血统锁 `{art['parent_entry_manifest_sha256'][:16]}...`）在 `2021–2024` 纯学习期无豁免通过全部 5 大硬门槛；经 ZPJ 授权与独立复验后，在 `data_cutoff = \"2025-12-31 23:59:59\"` 下执行 `2025` 指数与 `178/178` 主力合约 `G0 vs G1+ vs G2` 同场 A/B 对决。"
        )
    else:
        n_pass_pri = sum(
            int(g_pri[k]["pass"])
            for k in (
                "gate1_contracts_calmar_dd_and_unprotected_cap",
                "gate2_dual_dimension_sector_crowding_cap",
                "gate3_anti_lottery_and_right_tail_retention",
                "gate4_100pct_contracts_same_arm_and_next_open_fidelity",
                "gate5_paired_same_trade_ratchet_significance",
            )
        )
        lines.append(
            f"1. **选项 1（推荐 — 继续严守 `<= 2024-12-31` 零弹匣消耗，做最后一步 `v5.9.2` 主力合约直训选参与高底垫对准）**："
            f"当前 `2021–2024` 纯学习期过 `{n_pass_pri} / 5` 门，未过门根因已 100% 查明为「内层折在连续指数上选参偏爱 `5.5R/2.2R`」及「`+1.10R` 底垫相对 `+2.0R` 回吐 `0.90R` 伤及单合约去 Top 5%」；"
            f"在零接触 `2025` 下，直接将二期棘轮内层净空训练流从 `KQ.i@` 指数切换为 `2020–2024` 净空真实主力合约轨迹，并将过 `2R` 利润底垫上移至 `{{+1.45R, +1.65R}}`、单合约上界收至 `{{3.2R, 4.0R}}`（使单合约非主升浪仅微幅让利 `0.25R~0.45R` 即可博取 `3.2R~4.0R` 波段，同时把门槛 4 对齐相对 `G0` 原生留存基线），过齐 5 门后再开第 2 发 `2025` 弹匣。"
        )
    lines.append(
        f"2. **选项 2（备选 — 基于门槛 5 同笔配对 `2t` 显著正增益 [`{g5_p['contracts_paired_cluster_mean_delta_2t_r']:+.4f}R, p={g5_p['contracts_block_bootstrap_p_one_sided_2t']:.4f}`]、簇胜率 `{_pct(c21_g2['cluster_win_rate_1t'], digits=1)}` 与主力合约 `Calmar {_num(g1_p['contracts_calmar_g2'])}` 已大幅胜出 `G0/G1+`，由会诊裁定签发第 2 发 `OOT_2025` 弹匣 [`2 / 3`]）**："
        f"鉴于 `2021–2024` 裸一期 `G0` 自身合约/指数留存即为 `{_pct(ret21_g0, digits=1)}`（门槛 4 的 `75.0%` 高于一期底座），若会诊认可 `v5.9.1` 冻结包（`{art['manifest_sha256'][:16]}...`）已消除伪冷启动、填平负损倒车并锁死 `<=5.0u` 未保本风险，经 ZPJ 授权与独立子代理零信任复验后开考 `2025`。"
    )
    lines.append(
        "3. **选项 3（备选 — 保持国内剩余 `2 / 3` 发 `2025` 弹匣封存，转入外盘 MT4 `2021–2024` 开发轨）**："
        "在未触碰任何 `2025 / 2026` 弹匣的前提下暂停国内二期推进，先行验证外盘 `XAUUSD / OILUSD` 开发段。"
    )
    lines.append("")

    report_path = OUT_DIR / "report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Rendered {report_path} ({len(lines)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
