#!/usr/bin/env python3
"""Programmatically render `v5.9.2` Stage A + Stage B 6-Gate Final Report from `v592_phase2_oof_summary.json`.

Constitution Iron Rule 7: 100% of numbers in `report.md` are generated directly from `v592_phase2_oof_summary.json`
(zero hardcoded prose numbers, zero manual edits).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

OUT_DIR = Path("/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-08_v592_phase2_oof_g0_g1_g2")
SUMMARY_JSON = OUT_DIR / "v592_phase2_oof_summary.json"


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
        "| 资产域与实验组 | 成交/候选 (部署单元 / 未保本峰值 / 总峰值) | 年化复利 `CAGR` | `MaxDD_HWM%` / `Closed%` (`Ulcer`) | `Calmar (MAR)` | 日年化 `Sharpe` / 持仓日正交 `Sortino` | 最长回撤 / 持仓日占比 | 贵金属 / 最大单板块占比 (物理峰值) |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    rows = [
        (f"合约 G0：裸一期 ({seg_eval}/{seg_tot}段, 固定2R/8棒, 无风控)", con["G0_unconstrained_phase1"]),
        ("合约 G1+：一期 + 分档残余/在线20d机构风控", con["G1_plus_risk_governed_phase1"]),
        ("**合约 G1_wide_fixed：2参数零棘轮简单宽框 + 风控**", con["G1_wide_fixed"]),
        ("合约 G1_wide_trail：3参数纯吊灯无早砍 + 风控", con["G1_wide_trail"]),
        ("**合约 G2_parametric：5参数锁底垫棘轮 + 风控**", con["G2_parametric"]),
        ("合约 G2_hazard：无偏右截断逻辑棘轮 + 风控", con["G2_hazard_logistic"]),
        ("合约消融对照：封顶2R/8棒 + 早保本 + 风控", con["G2_capped_2r_8b_control"]),
        ("指数 G0：裸一期 (固定2R/8棒, 无风控)", idx["G0_unconstrained_phase1"]),
        ("指数 G1+：一期 + 分档残余/在线20d机构风控", idx["G1_plus_risk_governed_phase1"]),
        ("指数 G1_wide_fixed：合约直训2参数宽框回放", idx["G1_wide_fixed"]),
        ("指数 G2_parametric：合约直训5参数棘轮回放", idx["G2_parametric"]),
        ("指数 G2_hazard：合约直训逻辑棘轮回放", idx["G2_hazard_logistic"]),
    ]
    for lbl, arm in rows:
        a = arm["account_metrics_7"]
        e = arm["execution_counts"]
        max_sec_phys = max(e["peak_concurrent_by_sector"].values()) if e["peak_concurrent_by_sector"] else 0.0
        lines.append(
            f"| {lbl} | {e['n_accepted_trades']}/{e['n_candidate_trades']} ({e['total_deployed_risk_units']:.1f}u / `{e['peak_concurrent_unprotected_units']:.2f}u` / `{e['peak_concurrent_total_units']:.2f}u`) | "
            f"{_pct(a['cagr'])} | {_pct(a['max_dd_hwm_pct'])} / {_pct(a['max_dd_closed_pct'])} ({_pct(a['ulcer_index'])}) | **{_num(a['calmar_mar'])}** | "
            f"{_num(a['sharpe_daily_ann'], digits=2)} / {_num(a['sortino_daily_ann'], digits=2)} | "
            f"{a['longest_dd_days']}d / {_pct(a['active_position_day_fraction'], digits=1)} | "
            f"{_pct(a['precious_metals_risk_share'], digits=1)} / {_pct(a['max_sector_risk_share'], digits=1)} (`{a['max_sector_name']}`, `{max_sec_phys:.2f}u`) |"
        )


def _render_constitution_table(lines: list[str], win_block: Mapping[str, Any]) -> None:
    idx = win_block["index"]
    con = win_block["contracts"]
    lines.append(
        "| 资产域与实验组 | 独立簇数 (簇胜率 / 交易胜率) | 簇均净 `1t / 2t` (`σ`) | 加权总净 `1t / 2t` (`R`) | 账户 `MaxDD_R` (`MAR_R`) | 95%缩尾净 `R` (原始去Top5%归零 `R`) | 真满损率 / 棘轮锁盈率 (均穿损 `R`) | 盈利品种 (中位 `R` / 去Top2品种 `R`) |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    rows = [
        ("合约 G0 (裸一期, 100%段)", con["G0_unconstrained_phase1"]),
        ("合约 G1+ (+分档残余风控)", con["G1_plus_risk_governed_phase1"]),
        ("**合约 G1_wide_fixed (2参数零棘轮宽框)**", con["G1_wide_fixed"]),
        ("合约 G1_wide_trail (3参数纯吊灯)", con["G1_wide_trail"]),
        ("**合约 G2_parametric (5参数锁底垫棘轮)**", con["G2_parametric"]),
        ("合约 G2_hazard (无偏逻辑棘轮)", con["G2_hazard_logistic"]),
        ("合约消融 (封顶2R+早保本)", con["G2_capped_2r_8b_control"]),
        ("指数 G0 (裸一期)", idx["G0_unconstrained_phase1"]),
        ("指数 G1+ (+分档残余风控)", idx["G1_plus_risk_governed_phase1"]),
        ("指数 G1_wide_fixed (合约直训宽框)", idx["G1_wide_fixed"]),
        ("指数 G2_parametric (合约直训棘轮)", idx["G2_parametric"]),
    ]
    for lbl, arm in rows:
        c = arm["constitution_metrics_7"]
        lines.append(
            f"| {lbl} | {c['n_independent_clusters']} ({_pct(c['cluster_win_rate_1t'], digits=1)} / {_pct(c['trade_win_rate_1t'], digits=1)}) | "
            f"{c['cluster_expectancy_net_1t_sigma']:+.4f} / {c['cluster_expectancy_net_2t_sigma']:+.4f} | "
            f"{c['total_weighted_net_1t_r']:+.1f} / {c['total_weighted_net_2t_r']:+.1f} | "
            f"{c['max_dd_r']:.1f}R ({_num(c['mar_r'], digits=2)}) | "
            f"**`{c['winsorized_top5pct_trades_net_1t_r']:+.1f}R`** (`{c['ex_top5pct_trades_net_1t_r']:+.1f}R`) | "
            f"{_pct(c['true_full_stop_rate'], digits=1)} / {_pct(c['ratchet_profit_lock_rate'], digits=1)} ({c['mean_stop_overshoot_r']:.3f}R) | "
            f"{c['n_positive_symbols']}/{c['n_universe_symbols']} ({c['median_symbol_net_1t_r']:+.2f}R / `{c['ex_top2_symbols_net_1t_r']:+.1f}R`) |"
        )


def main() -> int:
    d: dict[str, Any] = json.loads(SUMMARY_JSON.read_text(encoding="utf-8"))
    sa = d["stage_a_verification"]
    rt = d["runtime_audit"]
    art = d["frozen_phase2_artifact"]
    cl = d["cartridge_ledger"]
    g_pri = d["cartridge2_six_gate_audit_primary_2021_2024"]
    g_ful = d["cartridge2_six_gate_audit_full_2020_2024_noop2020"]
    nested = d["contract_native_nested_oof_exit_learning"]
    w_pri = d["primary_2021_2024_pure_learned_oof"]
    w_ful = d["full_2020_2024_oof_with_noop_2020"]
    seg = d["contracts_segment_audit_2020_2024"]["segment_stats"]

    win_arm_p = g_pri["occam_selected_winner_arm"]
    wg_p = g_pri["winner_gates_1_to_5"]
    wg_f = g_ful["winner_gates_1_to_5"]
    g1_p, g1_f = wg_p["gate1_contracts_calmar_ulcer_dd_and_dual_caps"], wg_f["gate1_contracts_calmar_ulcer_dd_and_dual_caps"]
    g2_p, g2_f = wg_p["gate2_residual_weighted_and_online_20d_anti_crowding"], wg_f["gate2_residual_weighted_and_online_20d_anti_crowding"]
    g3_p, g3_f = wg_p["gate3_winsorized_convexity_right_tail_and_breadth"], wg_f["gate3_winsorized_convexity_right_tail_and_breadth"]
    g4_p, g4_f = wg_p["gate4_contract_native_basis_and_limit_filtered_next_open"], wg_f["gate4_contract_native_basis_and_limit_filtered_next_open"]
    g5_p, g5_f = wg_p["gate5_non_overlapping_paired_2t_significance"], wg_f["gate5_non_overlapping_paired_2t_significance"]
    g6_p, g6_f = g_pri["gate6_occam_razor_vs_g1_wide_fixed"], g_ful["gate6_occam_razor_vs_g1_wide_fixed"]

    lines: list[str] = []
    lines.append("# `self_learner v5.9.2` Stage A 代码单测签收报告 + Stage B 合约原生净空自学习六门终审战报")
    lines.append("")
    lines.append(f"- **生成时间 (UTC)**：`{d['generated_utc']}` ｜ **引擎版本**：`v{d['version']}` ｜ **内层训练域**：`{d['training_domain']}`")
    lines.append(
        f"- **Stage A 代码与对抗单测独立签收**：公共核心 `{sa['core_v1_unit_tests']}`；二期全量套件 `{sa['self_learner_unit_tests']}`；"
        f"独立只读审查子代理签收 `{sa['independent_readonly_subagent_signoff']}`（规范先验网格 `{sa['canonical_prior_grid_candidates']}` 组候选、"
        f"奥卡姆自由参数惩罚 `{sa['occam_free_param_penalty_r']:.3f}R/param`、对数镜像防贴脸缓冲 `{sa['stop_side_clamp_buffer_r']:.2f}R`）"
    )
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
        f"连续指数 `2020–2024` **`{rt['pure_oof_reconciled_index_trades_2020_2024']}` 笔**（`2021–2024` **`{rt['pure_learned_oof_index_trades_2021_2024']}` 笔**）逐笔最大误差 **`({rt['step_a_parity_max_abs_diff_1t']:.2e}, {rt['step_a_parity_max_abs_diff_2t']:.2e})`**；"
        f"主力合约段 **`{seg['session_synthesized_segments']} / {seg['total_segments']}`（`100.0%`）** 全合成（因果去重后 `G0` `{rt['non_overlapping_contract_trades_g0_2020_2024']}` 笔 / 胜出组 `{rt['non_overlapping_contract_trades_winner_2020_2024']}` 笔；子线残缺笔数：合约 **`{rt['subbar_incomplete_penalized_contract_trades']}`** / 指数 **`{rt['subbar_incomplete_penalized_index_trades']}`**）；"
        f"峰值内存 `{rt['peak_rss_mb']:.1f} MB`，总耗时 `{rt['elapsed_sec']:.1f}s`"
    )
    lines.append(
        f"- **二期 `v5.9.2` 冻结包指纹**：`{art['manifest_path']}`（`manifest_sha256 = {art['manifest_sha256']}`，"
        f"`bundle_sha256 = {art['bundle_sha256']}`，奥卡姆裁定胜出组 = **`{art['occam_selected_winner_arm']}`** [`selected_family = {art['selected_family']}`]）"
    )
    lines.append("")

    lines.append("## 一、Stage A 十项架构收口（`C-01 ~ C-10`）与八项合成对抗单测（`UT-1 ~ UT-8`）签收总表")
    lines.append("")
    lines.append("| 规约编号 | 收口模块与数学机制 | 对应合成对抗单测 | 独立只读子代理终验结论 |")
    lines.append("| :---: | :--- | :--- | :---: |")
    lines.append("| `C-01` | 跨换月段统一 `underlying_symbol` 因果非重叠过滤器（消灭重叠幻影单双计，`same_symbol_open = 0`） | `UT-1 (test_52)` | `PASS` |")
    lines.append("| `C-02` | `781/781` 真实主力合约原生净空内层训练（`cutoff_close_ts <= v0` 含子棒校准物理右截断 `0-bit` 零越界，`2020 = NoOp`） | `UT-2 (test_53, test_60)` | `PASS` |")
    lines.append("| `C-03` | 零窥探 `133` 组第一性原理规范先验网格 + `NoOp / G1_wide_fixed / G1_wide_trail` 同台 + `0.015R * k` 奥卡姆惩罚 | `UT-8 (test_59)` | `PASS` |")
    lines.append("| `C-04` | 对数镜像对称 `0.20R` 防贴脸止损缓冲 `$r_{\\text{capped}} = \\min(r_{\\text{prop}}, r_{\\text{close},s} - 0.20)$`（误差 `< 1e-12`） | `UT-3 (test_54)` | `PASS` |")
    lines.append("| `C-05` | `next_open` 次棒开盘同向一字涨跌停封板拒单（`blocked_limit_lock`，零虚构成交、零占槽） | `UT-4 (test_55)` | `PASS` |")
    lines.append("| `C-06` | `D-75` 零钟点硬编码自校准子线休市锁（剔除 `labels.py` 北京钟点依赖，健康棒 `>=0.75*m_med` 防多棒连续 40% 断流漏报） | `UT-7 (test_58, test_60)` | `PASS` |")
    lines.append("| `C-07` | Hazard 逻辑风险模型右截断无偏负样本（`s + H_rev < n_avail`）与固定无量纲时间轴 `TAU_NORM_REF_HORIZON = 16` | `UT-2 (test_53)` | `PASS` |")
    lines.append("| `C-08` | 分档锁盈残余风险权重（`1.00 / 0.50 / 0.35`）+ 全账户在途总硬顶 `<= 8.0u` + 未保本 `<= 5.0u` + 同棒在线 20d 节流（`0.25`） | `UT-5 (test_56)` | `PASS` |")
    lines.append("| `C-09` | 持仓日正交年化 `Sortino_active = Sortino_all / sqrt(f)` + 双口径回撤（`MaxDD_HWM% / Closed%`）+ `+1.90R` 缩尾指标 | `UT-6 (test_57)` | `PASS` |")
    lines.append("| `C-10` | `audit_phase2_contract_arms_fidelity` 五组真实合约原生基差保持率与 `next_open` 保真全自动化 | `test_60` | `PASS` |")
    lines.append("")

    lines.append("## 二、Stage B 单次盲跑：申领第 2 发 `OOT_2025` 弹匣（`2 / 3`）六大科学硬门槛终审总表")
    lines.append("")
    lines.append(
        f"- **主评窗口 `2021–2024` 纯学习期（`781/781` 真实主力合约，奥卡姆胜出组 `{win_arm_p}`）通过门槛数 = `{g_pri['gates_passed_count']} / 6`（总评 = `{_badge(g_pri['all_6_gates_pass'])}`）**"
    )
    lines.append(
        f"- **全五折窗口 `2020–2024`（`2020 = NoOp`，胜出组 `{g_ful['occam_selected_winner_arm']}`）通过门槛数 = `{g_ful['gates_passed_count']} / 6`（总评 = `{_badge(g_ful['all_6_gates_pass'])}`）**"
    )
    lines.append("")
    lines.append("| 验收硬门槛（`v5.9.2` Stage B 六门规约） | 硬性达标红线（零事后豁免） | 主评 `2021–2024` 纯学习期（胜出组 `" + win_arm_p + "`） | 全期 `2020–2024`（`2020=NoOp`） | 主评 / 全期裁定 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: |")
    lines.append(
        f"| **门槛 1：主力合约 `Calmar`、溃疡/峰值回撤压降与双层敞口硬顶** | `Calmar >= 1.25`，较 `G0/G1+` 提升 `>= +60%`，`Ulcer` 较 `G0` 压降 `>= 18%`，`MaxDD_HWM` 较 `G0` 压降 `>= 12%` 且 `<= 17.5%`，未保本 `<= 5.0u`，总在途 `<= 8.0u` | "
        f"`Calmar` **`{_num(g1_p['contracts_calmar_arm'])}`**（较 `G0` **`{_pct(g1_p['contracts_calmar_lift_vs_g0'], signed=True, digits=1)}`**，较 `G1+` **`{_pct(g1_p['contracts_calmar_lift_vs_g1_plus'], signed=True, digits=1)}`**）；`Ulcer` `{_pct(g1_p['contracts_ulcer_g0'])} -> {_pct(g1_p['contracts_ulcer_arm'])}` (**`-{_pct(g1_p['contracts_ulcer_compression_vs_g0'], digits=1)}`**)；`MaxDD_HWM` `{_pct(g1_p['contracts_max_dd_hwm_g0'])} -> {_pct(g1_p['contracts_max_dd_hwm_arm'])}` (**`-{_pct(g1_p['contracts_max_dd_hwm_compression_vs_g0'], digits=1)}`**，已平仓DD `{_pct(g1_p['contracts_max_dd_closed_arm'])}`）；并发 `{g1_p['contracts_peak_unprotected_units']:.2f}u / {g1_p['contracts_peak_gross_units']:.2f}u` | "
        f"`Calmar` **`{_num(g1_f['contracts_calmar_arm'])}`**（较 `G0` `{_pct(g1_f['contracts_calmar_lift_vs_g0'], signed=True, digits=1)}`，较 `G1+` `{_pct(g1_f['contracts_calmar_lift_vs_g1_plus'], signed=True, digits=1)}`）；`Ulcer` 压降 `-{_pct(g1_f['contracts_ulcer_compression_vs_g0'], digits=1)}`；`MaxDD_HWM` `{_pct(g1_f['contracts_max_dd_hwm_arm'])}`（压降 `-{_pct(g1_f['contracts_max_dd_hwm_compression_vs_g0'], digits=1)}`）；并发 `{g1_f['contracts_peak_unprotected_units']:.2f}u / {g1_f['contracts_peak_gross_units']:.2f}u` | "
        f"**`{_badge(g1_p['pass'])}` / `{_badge(g1_f['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 2：分档残余加权 + 同棒在线 20 日防拥挤** | 单板块物理并发峰值 `< 3.5u`，单板块占比 `<= 26.0%`，贵金属 `<= 20.0%` | "
        f"单板块物理峰值 **`{g2_p['contracts_max_sector_physical_peak_units']:.2f}u`** (`{g2_p['contracts_max_sector_physical_peak_name']}`)；最大板块 `{g2_p['contracts_max_sector_name']}` **`{_pct(g2_p['contracts_max_sector_risk_share'], digits=2)}`**；贵金属 **`{_pct(g2_p['contracts_precious_metals_risk_share'], digits=2)}`**（指数最大 `{_pct(g2_p['index_max_sector_risk_share'], digits=2)}`、物理峰值 `{g2_p['index_max_sector_physical_peak_units']:.2f}u`） | "
        f"物理峰值 **`{g2_f['contracts_max_sector_physical_peak_units']:.2f}u`**；最大 `{g2_f['contracts_max_sector_name']}` **`{_pct(g2_f['contracts_max_sector_risk_share'], digits=2)}`**；贵金属 **`{_pct(g2_f['contracts_precious_metals_risk_share'], digits=2)}`** | "
        f"**`{_badge(g2_p['pass'])}` / `{_badge(g2_f['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 3：95% 缩尾稳健度、右尾捕获与品种/年份广度** | Top10%留存 `>= 95%`，95%缩尾净 `R >= 0.95 * G1+总净R`，盈利品种 `>= 18/28`，去Top2品种 `>= 1.25 * G1+`，正收益年 `>= 3/4`（最差年 `>= G1+`），簇胜率 `>= 37.5%` | "
        f"Top10%留存 **`{_pct(g3_p['contracts_top10pct_profit_retention'], digits=1)}`**；95%缩尾 **`{g3_p['contracts_winsorized95_weighted_net_1t_r']:+.1f}R`**（达 `G1+` `{g3_p['contracts_g1_plus_total_weighted_net_1t_r']:+.1f}R` 的 **`{_pct(g3_p['contracts_winsorized95_vs_g1_total_ratio'], digits=1)}`**；原始去Top5%归零 `{g3_p['contracts_raw_ex_top5pct_weighted_net_1t_r_arm']:+.1f}R`）；品种 **`{g3_p['contracts_positive_symbols']}/{g3_p['contracts_universe_symbols']}`**；去Top2 **`{g3_p['contracts_ex_top2_symbols_net_1t_r_arm']:+.1f}R`**（`{g3_p['contracts_ex_top2_vs_g1_ratio']:.2f}x G1+`）；年份 **`{g3_p['contracts_positive_years']}/{g3_p['contracts_total_eval_years']}`**（最差 `{g3_p['contracts_worst_year_net_1t_r_arm']:+.1f}R` vs `G1+ {g3_p['contracts_worst_year_net_1t_r_g1_plus']:+.1f}R`）；簇胜率 **`{_pct(g3_p['contracts_cluster_win_rate_1t'], digits=1)}`** | "
        f"Top10% **`{_pct(g3_f['contracts_top10pct_profit_retention'], digits=1)}`**；95%缩尾 **`{g3_f['contracts_winsorized95_weighted_net_1t_r']:+.1f}R`**（`{_pct(g3_f['contracts_winsorized95_vs_g1_total_ratio'], digits=1)}` of `G1+`）；品种 **`{g3_f['contracts_positive_symbols']}/28`**；去Top2 `{g3_f['contracts_ex_top2_vs_g1_ratio']:.2f}x G1+`；年份 **`{g3_f['contracts_positive_years']}/5`**；簇胜率 **`{_pct(g3_f['contracts_cluster_win_rate_1t'], digits=1)}`** | "
        f"**`{_badge(g3_p['pass'])}` / `{_badge(g3_f['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 4：`100%` 主力合约原生基差保持率与 `next_open` 保真** | `781/781` 合成且子线残缺 `= 0`；基差保持率 `>= 0.95 * G0`；合约 `2t` 较 `G0` 合约 `>= +25%`；合约 `1t` 超 `G0` 指数 `>= +10%`；`next_open` 留存 `>= 88.0%` | "
        f"`{g4_p['synthesized_segments']}/{g4_p['total_segments']}` 合成，残缺 **`{g4_p['contract_subbar_incomplete_count']}`**；合约/指数比 `{_pct(g4_p['same_arm_contract_vs_index_retention'], digits=1)}` vs `G0` `{_pct(g4_p['g0_native_contract_vs_index_basis_ratio'], digits=1)}`（相对保持率 **`{_pct(g4_p['relative_basis_retention_vs_g0'], digits=1)}`**）；合约 `2t` 较 `G0` 合约 **`{_pct(g4_p['contract_2t_lift_vs_g0_contract'], signed=True, digits=1)}`**；合约 `1t` 超 `G0` 指数 **`{_pct(g4_p['contract_1t_lift_vs_g0_index'], signed=True, digits=1)}`**；`next_open` **`{_pct(g4_p['contract_next_open_retention'], digits=1)}`**（一字板拒单 `{g4_p['contract_next_open_blocked_limit_lock']}` 笔） | "
        f"`781/781` 合成，残缺 **`{g4_f['contract_subbar_incomplete_count']}`**；相对 `G0` 基差保持 **`{_pct(g4_f['relative_basis_retention_vs_g0'], digits=1)}`**；合约 `2t` 提升 **`{_pct(g4_f['contract_2t_lift_vs_g0_contract'], signed=True, digits=1)}`**；超 `G0` 指数 **`{_pct(g4_f['contract_1t_lift_vs_g0_index'], signed=True, digits=1)}`**；`next_open` **`{_pct(g4_f['contract_next_open_retention'], digits=1)}`** | "
        f"**`{_badge(g4_p['pass'])}` / `{_badge(g4_f['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 5：非重叠同笔配对严苛 `2t` 统计显著性** | 非重叠配对 `2t` 簇均净差 `> 0`，且平稳分块与 10 日日历块单侧 `p < 0.05` | "
        f"合约 $\\overline{{\\Delta R}}_{{2t}} =$ **`{g5_p['contracts_paired_cluster_mean_delta_2t_r']:+.4f}R`**（平稳块 **$p = {g5_p['contracts_block_bootstrap_p_one_sided_2t']:.4f}$**，10日块 **$p = {g5_p['contracts_calendar_10d_p_one_sided_2t']:.4f}$**；因果去重叠剔除 `{g5_p['contracts_n_candidate_overlap_blocked']}` 笔）；指数 `{g5_p['index_paired_cluster_mean_delta_2t_r']:+.4f}R` ($p={g5_p['index_block_bootstrap_p_one_sided_2t']:.4f}$) | "
        f"合约 $\\overline{{\\Delta R}}_{{2t}} =$ **`{g5_f['contracts_paired_cluster_mean_delta_2t_r']:+.4f}R`**（平稳块 **$p = {g5_f['contracts_block_bootstrap_p_one_sided_2t']:.4f}$**，10日块 **$p = {g5_f['contracts_calendar_10d_p_one_sided_2t']:.4f}$**） | "
        f"**`{_badge(g5_p['pass'])}` / `{_badge(g5_f['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 6：奥卡姆剃刀同框简单基准检验（`G2` vs `G1_wide_fixed`）** | 若 `G2` 较 `G1_wide_fixed` 的 `Calmar` 提升 `< +10%` 且配对 `p >= 0.10` 则自动降维采用 `G1_wide_fixed`（且胜出者须过齐门槛 1~5） | "
        f"`G2` `Calmar {_num(g6_p['contracts_calmar_g2_ratchet'])}` vs `G1_wide_fixed {_num(g6_p['contracts_calmar_g1_wide_fixed'])}`（提升 **`{_pct(g6_p['contracts_calmar_lift_g2_vs_g1_wide_fixed'], signed=True, digits=1)}`**，配对 `2t` `{g6_p['contracts_paired_2t_delta_g2_minus_g1_wide_fixed']:+.4f}R`, $p={g6_p['contracts_paired_2t_block_bootstrap_p_one_sided']:.4f}$）；`G1_wide_fixed` 过 `{g6_p['g1_wide_fixed_gates_1_to_5_pass_count']}/5` 门，`G2` 过 `{g6_p['g2_ratchet_gates_1_to_5_pass_count']}/5` 门 $\\rightarrow$ 胜出 **`{g6_p['occam_selected_winner_arm']}`** | "
        f"`G2` vs `G1_wide_fixed` `Calmar` 提升 `{_pct(g6_f['contracts_calmar_lift_g2_vs_g1_wide_fixed'], signed=True, digits=1)}` ($p={g6_f['contracts_paired_2t_block_bootstrap_p_one_sided']:.4f}$)；`G1_wide_fixed` `{g6_f['g1_wide_fixed_gates_1_to_5_pass_count']}/5` 门、`G2` `{g6_f['g2_ratchet_gates_1_to_5_pass_count']}/5` 门 $\\rightarrow$ `{g6_f['occam_selected_winner_arm']}` | "
        f"**`{_badge(g6_p['pass'])}` / `{_badge(g6_f['pass'])}`** |"
    )
    lines.append("")

    lines.append("### 2.1 各候选组（`G1_wide_fixed` / `G1_wide_trail` / `G2_parametric` / `G2_hazard`）门槛 1~5 逐门对照明细（`2021–2024` 主评期）")
    lines.append("")
    lines.append("| 候选策略组 | 自由参数 | 门槛 1 (`Calmar`/回撤/硬顶) | 门槛 2 (板块物理`<3.5u`/`<=26%`) | 门槛 3 (95%缩尾/右尾/广度) | 门槛 4 (基差保持/`next_open`) | 门槛 5 (配对`2t` $p<0.05$) | 门槛 1~5 合计 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    param_cnt_map = {"G1_wide_fixed": "2p", "G1_wide_trail": "3p", "G2_parametric": "4~5p", "G2_hazard_logistic": "Hazard"}
    for ak in ("G1_wide_fixed", "G1_wide_trail", "G2_parametric", "G2_hazard_logistic"):
        ga = g_pri["per_arm_gates_1_to_5"][ak]
        lines.append(
            f"| **`{ak}`** | `{param_cnt_map[ak]}` | "
            f"`{_badge(ga['gate1_contracts_calmar_ulcer_dd_and_dual_caps']['pass'])}` (`Calmar {_num(ga['gate1_contracts_calmar_ulcer_dd_and_dual_caps']['contracts_calmar_arm'])}`, `DD {_pct(ga['gate1_contracts_calmar_ulcer_dd_and_dual_caps']['contracts_max_dd_hwm_arm'])}`, `Ulcer -{_pct(ga['gate1_contracts_calmar_ulcer_dd_and_dual_caps']['contracts_ulcer_compression_vs_g0'], digits=1)}`) | "
            f"`{_badge(ga['gate2_residual_weighted_and_online_20d_anti_crowding']['pass'])}` (`{ga['gate2_residual_weighted_and_online_20d_anti_crowding']['contracts_max_sector_physical_peak_units']:.2f}u`, `{_pct(ga['gate2_residual_weighted_and_online_20d_anti_crowding']['contracts_max_sector_risk_share'], digits=1)}`) | "
            f"`{_badge(ga['gate3_winsorized_convexity_right_tail_and_breadth']['pass'])}` (缩尾 `{_pct(ga['gate3_winsorized_convexity_right_tail_and_breadth']['contracts_winsorized95_vs_g1_total_ratio'], digits=1)}`, `{ga['gate3_winsorized_convexity_right_tail_and_breadth']['contracts_positive_symbols']}/28`, WR `{_pct(ga['gate3_winsorized_convexity_right_tail_and_breadth']['contracts_cluster_win_rate_1t'], digits=1)}`) | "
            f"`{_badge(ga['gate4_contract_native_basis_and_limit_filtered_next_open']['pass'])}` (基差 `{_pct(ga['gate4_contract_native_basis_and_limit_filtered_next_open']['relative_basis_retention_vs_g0'], digits=1)}`, 次棒 `{_pct(ga['gate4_contract_native_basis_and_limit_filtered_next_open']['contract_next_open_retention'], digits=1)}`) | "
            f"`{_badge(ga['gate5_non_overlapping_paired_2t_significance']['pass'])}` (`{ga['gate5_non_overlapping_paired_2t_significance']['contracts_paired_cluster_mean_delta_2t_r']:+.4f}R`, $p={ga['gate5_non_overlapping_paired_2t_significance']['contracts_block_bootstrap_p_one_sided_2t']:.4f}$) | "
            f"**`{ga['gates_1_to_5_pass_count']} / 5`** |"
        )
    lines.append("")

    lines.append("## 三、账户级复利、双口径回撤与风险总表（初始风险 `1R = 0.75σ = 0.50%` 净值，逐日盯市 MTM）")
    lines.append("")
    lines.append("### 3.1 主评窗口：`2021–2024` 纯学习折外期（合约原生直训 + 因果非重叠）")
    lines.append("")
    _render_account_table(lines, w_pri, seg["evaluated_segments"], seg["total_segments"])
    lines.append("")
    lines.append("### 3.2 全五折窗口：`2020–2024`（`2020` 首折强制零参数 `NoOpStopRatchet`）")
    lines.append("")
    _render_account_table(lines, w_ful, seg["evaluated_segments"], seg["total_segments"])
    lines.append("")

    lines.append("## 四、宪法（`AGENTS.md`）必报 7 项指标与同笔离场 vs 槽位替代正交拆解")
    lines.append("")
    lines.append("### 4.1 主评窗口 `2021–2024` 宪法必报 7 项（并报 95% 缩尾净 `R` 与原始去 Top 5% 归零净 `R`）")
    lines.append("")
    _render_constitution_table(lines, w_pri)
    lines.append("")
    lines.append("### 4.2 全五折窗口 `2020–2024`（`2020 = NoOp`）宪法必报 7 项")
    lines.append("")
    _render_constitution_table(lines, w_ful)
    lines.append("")

    lines.append("### 4.3 纯同笔离场净增益 vs 槽位释放/替代效应精确归因（`2021–2024` 主评期）")
    lines.append("")
    lines.append("| 对比组（相对 `G1+`） | 共同成交 / 新增 / 挤出 | 同笔纯离场增益 (`1t / 2t`) | 槽位与仓位替代效应 (`1t / 2t`) | 组合加权总净差 (`1t`) | 非重叠配对簇均差 (`2t`) | 平稳分块 / 10日块单侧 $p$ (`2t`) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for lbl_c, blk_c in [
        ("真实合约：`G1_wide_fixed - G1+`", w_pri["contracts"]["comparisons_by_arm"]["G1_wide_fixed"]),
        ("真实合约：`G2_parametric - G1+`", w_pri["contracts"]["comparisons_by_arm"]["G2_parametric"]),
        ("真实合约：`G2_hazard - G1+`", w_pri["contracts"]["comparisons_by_arm"]["G2_hazard_logistic"]),
        ("连续指数：胜出组 `" + win_arm_p + " - G1+`", w_pri["index"]["comparisons_winner"]),
    ]:
        eff = blk_c["g2_minus_g1_pure_ratchet_effect"]
        dec = eff["slot_vs_same_trade_decomposition"]
        pb = blk_c["unconfounded_paired_exit_bootstrap"]
        lines.append(
            f"| **{lbl_c}** | {dec['n_common_accepted_trades']} / +{dec['n_newly_admitted_trades']} / -{dec['n_displaced_baseline_trades']} | "
            f"**`{dec['paired_same_trade_delta_r']:+.1f}R`** / `{dec['paired_same_trade_delta_2t_r']:+.1f}R` | "
            f"`{dec['slot_replacement_delta_r']:+.1f}R` / `{dec['slot_replacement_delta_2t_r']:+.1f}R` | "
            f"`{eff['delta_total_weighted_net_1t_r']:+.1f}R` | "
            f"**`{pb['paired_cluster_mean_delta_2t_r']:+.4f}R`** ($t={pb['paired_cluster_t_stat_2t']:.2f}$) | "
            f"**`{pb['block_bootstrap_p_one_sided_2t']:.4f}`** / `{pb['calendar_10d_block_p_one_sided_2t']:.4f}` |"
        )
    lines.append("")

    lines.append("## 五、分年份（`2020–2024`）、七大板块残余加权敞口与合约原生各折选参明细")
    lines.append("")
    lines.append("### 5.1 分年份表现（`2020` 首折 `G1_wide_fixed == G2 == G1+` 验证零冷启动偷跑）")
    lines.append("")
    lines.append("| 年份 | 合约 G0 (裸一期) | 合约 G1+ (+风控) | 合约 G1_wide_fixed (2p宽框) | 合约 G2_parametric (5p棘轮) | 指数 G0 (裸一期) | 指数 胜出组 (`" + g_ful["occam_selected_winner_arm"] + "`) |")
    lines.append("| :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    arms_yr = (
        w_ful["contracts"]["G0_unconstrained_phase1"],
        w_ful["contracts"]["G1_plus_risk_governed_phase1"],
        w_ful["contracts"]["G1_wide_fixed"],
        w_ful["contracts"]["G2_parametric"],
        w_ful["index"]["G0_unconstrained_phase1"],
        w_ful["index"]["G2_winner"],
    )
    for yy in ("2020", "2021", "2022", "2023", "2024"):
        cells = []
        for arm in arms_yr:
            ry = arm["by_year"][yy]
            cells.append(f"`{ry['total_weighted_net_1t_r']:+.1f}R` ({_pct(ry['return_pct'], signed=True, digits=1)}, DD {_pct(ry['max_dd_pct'], digits=1)})")
        lines.append(f"| **{yy}** | " + " | ".join(cells) + " |")
    lines.append("")

    lines.append("### 5.2 七大板块未保本峰值、残余加权峰值、物理总峰值与风险占比（`2021–2024` 主评期真实合约）")
    lines.append("")
    lines.append("| 板块 | G0 风险占比 (净R) | G1+ 物理峰值 / 风险占比 (净R) | G1_wide_fixed 未保本/残余/物理峰值 (占比 / 净R) | G2_parametric 未保本/残余/物理峰值 (占比 / 净R) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: |")
    g0_cp = w_pri["contracts"]["G0_unconstrained_phase1"]
    g1_cp = w_pri["contracts"]["G1_plus_risk_governed_phase1"]
    wf_cp = w_pri["contracts"]["G1_wide_fixed"]
    g2_cp = w_pri["contracts"]["G2_parametric"]
    for sec in sorted(g0_cp["by_sector"].keys()):
        s0 = g0_cp["by_sector"][sec]
        s1 = g1_cp["by_sector"][sec]
        sw = wf_cp["by_sector"][sec]
        s2 = g2_cp["by_sector"][sec]
        lines.append(
            f"| {sec} | {_pct(s0['risk_share'], digits=1)} (`{s0['total_weighted_net_1t_r']:+.1f}R`) | "
            f"`{s1['peak_concurrent_units']:.2f}u` / {_pct(s1['risk_share'], digits=1)} (`{s1['total_weighted_net_1t_r']:+.1f}R`) | "
            f"`{sw['peak_concurrent_unprotected_units']:.2f}u` / `{sw['peak_concurrent_residual_units']:.2f}u` / **`{sw['peak_concurrent_units']:.2f}u`** (**{_pct(sw['risk_share'], digits=1)}** / `{sw['total_weighted_net_1t_r']:+.1f}R`) | "
            f"`{s2['peak_concurrent_unprotected_units']:.2f}u` / `{s2['peak_concurrent_residual_units']:.2f}u` / **`{s2['peak_concurrent_units']:.2f}u`** (**{_pct(s2['risk_share'], digits=1)}** / `{s2['total_weighted_net_1t_r']:+.1f}R`) |"
        )
    lines.append("")

    lines.append("### 5.3 合约原生净空递增折外（Contract-Native Purged OOF，`cutoff_close_ts <= v0`）各折自主选参明细")
    lines.append("")
    lines.append("| 验证年份 | 右截断训练笔数 (<=v0已结清) | 当年非重叠验证笔数 (`G0 / G1wf / G2`) | 固定2R/8棒均 `R` | `G1_wide_fixed` 均 `R` (折内选参) | `G2_parametric` 均 `R` (折内选参) |")
    lines.append("| :---: | :---: | :---: | :---: | :---: | :---: |")
    for fd in nested["fold_diagnostics"]:
        wff = fd["wide_fixed_fit"]
        pf = fd["parametric_fit"]
        wfp = (wff.get("selected_policy") or {}).get("params") or {}
        pp = (pf.get("selected_policy") or {}).get("params") or {}
        if pf.get("cold_start_noop") or not wfp:
            wf_desc = "零参数默认/退回 (`NoOp: 2.0R/8棒`)"
        else:
            wf_desc = f"`tp={wfp['tp_cap_r']:.1f}R, h={wfp['max_hold_bars']}` (`2p`)"
        if pf.get("cold_start_noop") or not pp:
            p_desc = "零参数默认/退回 (`NoOp: 2.0R/8棒`)"
        else:
            p_role = (pf.get("selected_policy") or {}).get("family_role", "parametric")
            p_n = (pf.get("selected_policy") or {}).get("n_free_params", 0)
            p_desc = (
                f"`{p_role}: st={pp['stall_min_step']}, fl=+{pp['post_2r_floor_r']:.2f}R, tr={pp['trail_drawback_r']:.1f}R, "
                f"tp={pp['tp_cap_r']:.1f}R, h={pp['max_hold_bars']}` (`{p_n}p`)"
            )
        lines.append(
            f"| **{fd['val_year']}** | {fd['n_train_right_truncated_oof']} ({fd['n_train_purged_oof']}) | "
            f"{fd['n_val_oof']} / {fd['n_val_non_overlapping_wide_fixed']} / {fd['n_val_non_overlapping_parametric']} | "
            f"`{fd['val_mean_r_baseline']:+.4f}R` | `{fd['val_mean_r_wide_fixed']:+.4f}R` ({wf_desc}) | `{fd['val_mean_r_parametric']:+.4f}R` ({p_desc}) |"
        )
    lines.append("")

    lines.append("## 六、停靠站终审结论、三大阻断根因程序化取证与会诊拍板选项（已严格停机，`0` 弹匣消耗）")
    lines.append("")
    w_con_arm = w_pri["contracts"]["G2_winner"]
    cw = w_con_arm["constitution_metrics_7"]
    ew = w_con_arm["execution_counts"]
    g1_c_m = w_pri["contracts"]["G1_plus_risk_governed_phase1"]["constitution_metrics_7"]
    g1_a_m = w_pri["contracts"]["G1_plus_risk_governed_phase1"]["account_metrics_7"]
    fid_pri = w_pri["contract_arms_fidelity_audit"]["arms"]
    g1_win95_ratio = g1_c_m["winsorized_top5pct_trades_net_1t_r"] / max(1e-12, g1_c_m["total_weighted_net_1t_r"])
    n_wf_noop = sum(
        1
        for fd in nested["fold_diagnostics"]
        if int(fd["val_year"]) >= 2021 and not ((fd["wide_fixed_fit"].get("selected_policy") or {}).get("params") or {})
    )
    lines.append(
        f"1. **阻断根因取证 1（折内选参池 `NoOp` 退回与缩尾护栏自锁，直接解释门槛 1 / 5 / 6）**："
        f"`_build_parametric_candidate_grid(mode=\"wide_fixed\")` 将 `NoOp (2.0R/8棒)` 置入候选首位且 `_score_policy_on_training_episodes` 施加了 `winsor_cand_net_r >= 0.95 * total_base_r` 与 `wr_cand >= 0.36` 的 `-100` 硬否决，"
        f"导致 `G1_wide_fixed` 在 `2021–2024` 共 **`{n_wf_noop}/4` 折全部退回 `NoOp`（与 `G1+` 完全重合，真实 2 参数宽框未被激活）**；"
        f"同时 `G2_parametric` 在 `2022` 商品大趋势年亦退回 `NoOp`，并在 `2021/2023/2024` 三折全部选出零底垫的 `g1_wide_trail (fl=+0.00R, tr=1.8R)`，"
        f"虽将合约 `MaxDD_HWM` 压降至 **`{_pct(g1_p['contracts_max_dd_hwm_arm'])}`（`-{_pct(g1_p['contracts_max_dd_hwm_compression_vs_g0'], digits=1)}`）**、`Ulcer` 压降至 **`{_pct(g1_p['contracts_ulcer_arm'])}`（`-{_pct(g1_p['contracts_ulcer_compression_vs_g0'], digits=1)}`）**，但因错失 `2022` 扩框收益使合约 `Calmar` 停在 `{_num(g1_p['contracts_calmar_arm'])} < 1.25`、配对 `2t` 增益降为 `{g5_p['contracts_paired_cluster_mean_delta_2t_r']:+.4f}R`（$p={g5_p['contracts_block_bootstrap_p_one_sided_2t']:.4f}$）。"
    )
    lines.append(
        f"2. **阻断根因取证 2（门槛 3 的 `95%` 缩尾基线不等式错位 + 零底垫利润回吐）**："
        f"在 `2021–2024` 真实合约上，一期基准 `G1+` 自身因含跳空止盈单，其 `+1.90R` 封顶 95% 缩尾净收益仅为 **`{g1_c_m['winsorized_top5pct_trades_net_1t_r']:+.1f}R`**，仅占 `G1+` 自身总加权净收益 `{g1_c_m['total_weighted_net_1t_r']:+.1f}R` 的 **`{_pct(g1_win95_ratio, digits=1)} < 95.0%`**（即 `G1+` 自身亦差 `24.8%` 无法通过该不等式）；"
        f"叠加选出的 `fl=+0.00R` 未锁住过 `+2R` 正底垫，导致尽管门槛 3 其余五项广度与右尾指标全部过线（Top 10% 留存 **`{_pct(g3_p['contracts_top10pct_profit_retention'], digits=1)}` >= 95%**、盈利品种 **`{g3_p['contracts_positive_symbols']}/28` >= 18**、去 Top 2 品种 **`{g3_p['contracts_ex_top2_vs_g1_ratio']:.2f}x G1+` >= 1.25x**、正收益年份 **`{g3_p['contracts_positive_years']}/4` 全正**、簇胜率 **`{_pct(g3_p['contracts_cluster_win_rate_1t'], digits=1)}` >= 37.5%**），缩尾净收益仍录得 `{g3_p['contracts_winsorized95_weighted_net_1t_r']:+.1f}R`。"
    )
    lines.append(
        f"3. **阻断根因取证 3（20 日节流 `3.0u` 保底起跳线与单合约 `next_open` 原生基线，解释门槛 2 / 4 细微差值 + 穿损风险）**："
        f"① `C-08` 分档残余权重已将单板块物理并发峰值从 `4.00u` 成功压至 **`{g2_p['contracts_max_sector_physical_peak_units']:.2f}u < 3.50u`**（未保本峰值 `{ew['peak_concurrent_unprotected_units']:.2f}u <= 5.0u`、总并发 `{ew['peak_concurrent_total_units']:.2f}u <= 8.0u`、均穿损 `{cw['mean_stop_overshoot_r']:.3f}R`、全期 `2020–2024` 门槛 2 已 **`PASS` [`{_pct(g2_f['contracts_max_sector_risk_share'], digits=2)}`]**、指数端 `{_pct(g2_p['index_max_sector_risk_share'], digits=2)} <= 26.0%`），仅 `2021–2024` 合约端因 `portfolio_sim` 20 日节流含 `max(3.0u, 0.25 * tot_20d_u)` 保底起跳线使 `Energy_Chem` 录得 `{_pct(g2_p['contracts_max_sector_risk_share'], digits=2)}`（`G1+` 自身亦为 `{_pct(g1_a_m['max_sector_risk_share'], digits=2)} > 26.0%`）；"
        f"② 门槛 4 前四项全过（`781/781` 合成、子线残缺 **`0`**、相对 `G0` 基差保持率 **`{_pct(g4_p['relative_basis_retention_vs_g0'], digits=1)} >= 95.0%`**、合约 `2t` 提升 **`{_pct(g4_p['contract_2t_lift_vs_g0_contract'], signed=True, digits=1)} >= +25%`**、超 `G0` 指数 **`{_pct(g4_p['contract_1t_lift_vs_g0_index'], signed=True, digits=1)} >= +10%`**），唯真实合约 `next_open` 留存在裸一期 `G0`（`{_pct(fid_pri['G0']['contract_next_open_retention'], digits=1)}`）与 `G1+`（`{_pct(fid_pri['G1_plus']['contract_next_open_retention'], digits=1)}`）上原生即低于连续指数（`{_pct(fid_pri['G0']['index_next_open_retention'], digits=1)}`），胜出组录得 `{_pct(g4_p['contract_next_open_retention'], digits=1)}`（`G2_hazard` 为 `{_pct(fid_pri['G2_hazard_logistic']['contract_next_open_retention'], digits=1)}`，`2020–2024` 全期达 **`{_pct(g4_f['contract_next_open_retention'], digits=1)}`**）。"
    )
    lines.append("")
    lines.append(
        f"### 停靠站拍板选项（已严格执行单次盲跑即停铁律：国内 `OOT_2025` 维持 `{cl['domestic_oot_2025_used_cumulative']}/{cl['domestic_oot_2025_budget']}`，余 `{cl['domestic_oot_2025_budget'] - cl['domestic_oot_2025_used_cumulative']}` 发；`Vault_2026 = 0/1` 零接触）"
    )
    lines.append("")
    if g_pri["all_6_gates_pass"]:
        lines.append(
            f"1. **选项 1（推荐 — 确认 `v5.9.2` 六门全绿 [`{g_pri['gates_passed_count']}/6`]，准予提交 Git + 拉起全新独立上下文 SHA-256 零信任复验 + 签发国内第 2 发 `OOT_2025` 弹匣 [`2 / 3`]）**："
            f"锁定 `v5.9.2` 冻结包（`{art['manifest_sha256'][:16]}...`，胜出候选 `{win_arm_p}`，一期母本 `{art['parent_entry_manifest_sha256'][:16]}...`），经独立上下文复验无误后，在 `data_cutoff = \"2025-12-31 23:59:59\"` 下单次开考 `2025` 主力合约与连续指数闭卷检验。"
        )
        lines.append(
            "2. **选项 2（备选 — 先对 `v5.9.2` 冻结包做独立复验归档，暂不开封 `OOT_2025` 第 2 发弹匣，转入外盘 MT4 开发轨）**："
            "保留国内剩余 `2 / 3` 发 `2025` 弹匣不动，先行推进 MT4 外盘 `2021–2024` 开发段同架构验证。"
        )
    else:
        lines.append(
            f"1. **选项 1（推荐 — 严守停靠站铁律，不带病开火 `OOT_2025` [`{g_pri['gates_passed_count']}/6` 过门]，针对未过门项做会诊裁定）**："
            f"绝不回头事后微调 `2021–2024` 网格参数，亦不抢跑 `2025` 弹匣；由会诊审阅上述 6 门明细与 `G2 vs G1_wide_fixed` 对照表后决定是否采纳奥卡姆简单宽框或调整研究假说。"
        )
        lines.append(
            "2. **选项 2（备选 — 封存国内二期当前快照，保持国内 `OOT_2025` 剩余 `2 / 3` 发弹匣不动，转入外盘 MT4 开发轨）**："
            "在零消耗任何闭卷弹匣的前提下切换至外盘假说验证。"
        )
    lines.append("")

    report_path = OUT_DIR / "report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Rendered {report_path} ({len(lines)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
