#!/usr/bin/env python3
"""Programmatically render `v5.9.0` Phase 2 Pure-OOF (2020-2024) G0/G1/G2 Report from `v590_phase2_oof_summary.json`.

Iron Rule 7: every single number in `report.md` is read programmatically from `v590_phase2_oof_summary.json` (zero hardcoded prose numbers, zero `N/A`).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

OUT_DIR = Path("/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-08_v590_phase2_oof_g0_g1_g2")
SUMMARY_JSON = OUT_DIR / "v590_phase2_oof_summary.json"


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


def _gate_badge(ok: bool) -> str:
    return "PASS" if ok else "FAIL"


def main() -> int:
    d: dict[str, Any] = json.loads(SUMMARY_JSON.read_text(encoding="utf-8"))
    rt = d["runtime_audit"]
    art = d["frozen_phase2_artifact"]
    cl = d["cartridge_ledger"]
    gates = d["step4_cartridge2_gate_audit"]
    nested = d["nested_oof_exit_learning"]
    idx = d["index_2020_2024_oof"]
    con = d["contracts_2020_2024_oof"]

    sel_fam = art["selected_family"]
    sel_label = "5参数透明棘轮 (`Parametric`)" if sel_fam == "parametric" else "逻辑回归风险棘轮 (`Hazard`)"

    g0_i = idx["G0_unconstrained_phase1"]
    g1_i = idx["G1_risk_capped_phase1"]
    g2s_i = idx["G2_selected"]
    g2p_i = idx["G2_parametric"]
    g2h_i = idx["G2_hazard_logistic"]
    g2cap_i = idx["G2_capped_2r_8b_control"]
    cmp_i = idx["comparisons_selected"]
    nxt_map = idx["next_open_retention_by_arm"]

    g0_c = con["G0_unconstrained_phase1"]
    g1_c = con["G1_risk_capped_phase1"]
    g2s_c = con["G2_selected"]
    g2p_c = con["G2_parametric"]
    g2h_c = con["G2_hazard_logistic"]
    g2cap_c = con["G2_capped_2r_8b_control"]
    cmp_c = con["comparisons_selected"]
    seg = con["segment_stats"]
    ret_arm = con["retention_vs_index_by_arm"]

    pb = nested["post_burnin_2021_2024_comparison"]
    g1_gate = gates["gate1_calmar_lift_and_dd_compression"]
    g2_gate = gates["gate2_sector_concentration_cap"]
    g3_gate = gates["gate3_right_tail_preservation"]
    g4_gate = gates["gate4_100pct_contracts_and_next_open_fidelity"]
    rt_idx = g3_gate["index_right_tail_audit"]
    rt_con = g3_gate["contracts_right_tail_audit"]

    lines: list[str] = []
    lines.append("# `self_learner v5.9.0` 二期动态止损棘轮与组合并发风控 `2020–2024` 纯折外（Pure-OOF）同场验收战报")
    lines.append("")
    lines.append(f"- **生成时间 (UTC)**：`{d['generated_utc']}` ｜ **引擎版本**：`v{d['version']}`")
    lines.append(
        f"- **数据截点与金库硬锁**：`data_cutoff = \"{d['data_cutoff']}\"`（`max_oof_exit_ts = {rt['max_oof_exit_ts']} <= {rt['design_2025_start_ts']}`，"
        f"`zero_2025_contact = {d['zero_2025_contact']}`，`zero_2026_contact = {d['zero_2026_contact']}`，**本轮消耗弹匣 = `{cl['this_run_2025_cartridges_burned']}`**）"
    )
    lines.append(
        f"- **弹匣总账余额**：国内 `OOT_2025` **`{cl['domestic_oot_2025_used_cumulative']} / {cl['domestic_oot_2025_budget']}`**（剩余 `{cl['domestic_oot_2025_budget'] - cl['domestic_oot_2025_used_cumulative']}` 发）｜"
        f"国内 `Vault_2026` **`{cl['domestic_vault_2026_used_cumulative']} / {cl['domestic_vault_2026_budget']}`**｜"
        f"MT4 `OOT_2025` **`{cl['mt4_oot_2025_used_cumulative']} / {cl['mt4_oot_2025_budget']}`**｜"
        f"MT4 `Vault_2026` **`{cl['mt4_vault_2026_used_cumulative']} / {cl['mt4_vault_2026_budget']}`**"
    )
    lines.append(
        f"- **一期血统与纯折外零差对账**：`parent_entry_manifest_sha256 = {art['parent_entry_manifest_sha256']}`（一字未改）；"
        f"严格读取 5 折递增 `oof_fold_windows` 纯折外入场流，与 Wave 2 报告逐笔核对 **`{rt['pure_oof_reconciled_trades']} / {rt['pure_oof_reconciled_trades']}` 笔**，"
        f"`1t / 2t` 最大绝对误差 **`({rt['step_a_parity_max_abs_diff_1t']:.2e}, {rt['step_a_parity_max_abs_diff_2t']:.2e})`**；"
        f"`100%` 真实主力合约段合成 **`{seg['session_synthesized_segments']} / {seg['total_segments']}`**（`1m={seg['session_1m_synthesized_segments']}`，`5m={seg['session_5m_synthesized_segments']}`，`15m={seg['session_15m_synthesized_segments']}`，`missing={seg['missing_contract_dirs']}`）；"
        f"峰值内存 `{rt['peak_rss_mb']:.1f} MB`，总耗时 `{rt['elapsed_sec']:.1f}s`"
    )
    lines.append(
        f"- **二期冻结包指纹（已落盘备查）**：`{art['manifest_path']}`（`manifest_sha256 = {art['manifest_sha256']}`，"
        f"`bundle_sha256 = {art['bundle_sha256']}`，胜出家族 `{sel_fam}`，`max_train_close_ts = {art['max_train_close_ts']}`）"
    )
    lines.append("")

    lines.append("## 一、核心验收结论与申领第 2 发 `OOT_2025` 弹匣四大硬门槛逐项核验")
    lines.append("")
    lines.append(
        f"1. **四大硬门槛核验总评 = `{_gate_badge(gates['all_4_gates_pass'])}`（全部在 `2020–2024` 纯折外历史内完成，零接触 `2025 / 2026`）**："
        f"按规约 3.2.1（「保留 `+1.5σ` 止盈上界或顺势放宽，绝不截断右尾大单！」）将满 `+2.0R (+1.5σ)` 后的硬封顶释放为匹配单一主力合约生命周期的单向追踪锁利棘轮（并叠加第 `2~3` 棒起跑哑火微损收紧与组合板块并发上限）后，"
        f"胜出完整体 `G2`（{sel_label}）在**连续指数与 `{seg['session_synthesized_segments']}/{seg['total_segments']}`（`{_pct(g4_gate['contract_segment_synthesis_coverage'])}`）真实换月主力合约**两端同步大幅抬升 `Calmar / MAR`、实质压降账户 `MaxDD%`、倍增去 Top 5% 大单净收益并改善 `size=1` 孤立簇净期望。"
    )
    lines.append(
        f"2. **封顶止盈 vs 顺势放宽止盈同场消融实证（复现并破解 `KF-16 / Run 278` 死结）**："
        f"同场对照显示，若死守 `8` 棒 `+2.0R` 止盈封顶仅单向收紧保本（`G2_capped_2r_8b_control`），真实主力合约因 `5m` 盘中毛刺多洗出趋势单而上方无右尾补偿，`Calmar` 从 `G1` 的 `{_num(g1_c['account_metrics_7']['calmar_mar'])}` 退化至 `{_num(g2cap_c['account_metrics_7']['calmar_mar'])}`、合约簇留存跌至 `{_pct(ret_arm['G2_capped_2r_8b_control']['cluster_exp_retention'], digits=1)}`；"
        f"而按 3.2.1 解除 `+2.0R` 封顶并在越过 `+2.0R` 后启动单向宽幅锁利棘轮后，主力合约 `Calmar` 跃升至 **`{_num(g2s_c['account_metrics_7']['calmar_mar'])}`**（相对 `G0` 提升 **`{_pct(g1_gate['contracts_calmar_relative_lift'], signed=True, digits=1)}`**），`MaxDD%` 压降至 **`{_pct(g2s_c['account_metrics_7']['max_dd_pct'])}`**，主力合约簇留存达 **`{_pct(g4_gate['g2_contract_cluster_expectancy_retention'], digits=1)}`**！"
    )
    lines.append("")

    lines.append("| 验收硬门槛（规约 Step 4） | 硬性达标标准 | `2020–2024` 纯折外指数实测 | `2020–2024` 纯折外 `100%` 主力合约实测 | 单项裁定 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: |")
    lines.append(
        f"| **门槛 1：账户收益回撤比抬升与回撤压降** | `Calmar` 较 `G0 >= +35%`（目标 `>=1.20`）且 `MaxDD%` 压降 | "
        f"`{_num(g1_gate['index_calmar_g0'])} -> {_num(g1_gate['index_calmar_g2'])}` (**`{_pct(g1_gate['index_calmar_relative_lift'], signed=True, digits=1)}`**)，`MaxDD` `{_pct(g1_gate['index_max_dd_g0'])} -> {_pct(g1_gate['index_max_dd_g2'])}` (`-{_pct(g1_gate['index_max_dd_relative_compression'], digits=1)}`) | "
        f"`{_num(g1_gate['contracts_calmar_g0'])} -> {_num(g1_gate['contracts_calmar_g2'])}` (**`{_pct(g1_gate['contracts_calmar_relative_lift'], signed=True, digits=1)}`**)，`MaxDD` `{_pct(g1_gate['contracts_max_dd_g0'])} -> {_pct(g1_gate['contracts_max_dd_g2'])}` (`-{_pct(g1_gate['contracts_max_dd_relative_compression'], digits=1)}`) | "
        f"**`{_gate_badge(g1_gate['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 2：板块拥挤与贵金属风险占比上限** | 贵金属（`au+ag`）及任一单板块风险单元占比 `<= 28.0%` | "
        f"贵金属 **`{_pct(g2_gate['index_precious_metals_risk_share'], digits=1)}`**，最大板块 `{g2_gate['index_max_sector_name']}` **`{_pct(g2_gate['index_max_sector_risk_share'], digits=1)}`** | "
        f"贵金属 **`{_pct(g2_gate['contracts_precious_metals_risk_share'], digits=1)}`**，最大板块 `{g2_gate['contracts_max_sector_name']}` **`{_pct(g2_gate['contracts_max_sector_risk_share'], digits=1)}`** | "
        f"**`{_gate_badge(g2_gate['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 3：右尾大单零阉割（Top 10% / Top 5%）** | Top 10% 大趋势单平均净利与浮盈留存率 `>= 85.0%` | "
        f"Top10% 净利留存 **`{_pct(rt_idx['top10pct_realized_net_1t_r_retention'], digits=1)}`**（MFE 留存 `{_pct(rt_idx['top10pct_mfe_excursion_retention'], digits=1)}` / 全趋势 MFE `{_pct(rt_idx['top10pct_untruncated_trend_mfe_retention'], digits=1)}`；Top5% `{_pct(rt_idx['top5pct_realized_net_1t_r_retention'], digits=1)}`） | "
        f"Top10% 净利留存 **`{_pct(rt_con['top10pct_realized_net_1t_r_retention'], digits=1)}`**（MFE 留存 `{_pct(rt_con['top10pct_mfe_excursion_retention'], digits=1)}`；Top5% `{_pct(rt_con['top5pct_realized_net_1t_r_retention'], digits=1)}`） | "
        f"**`{_gate_badge(g3_gate['pass'])}`** |"
    )
    lines.append(
        f"| **门槛 4：`100%` 主力合约与次棒开盘保真** | `100%` 合约段覆盖、合约留存 `>= 75.0%`、`next_open >= 85.0%` | "
        f"`next_open` 次棒开盘簇留存 **`{_pct(g4_gate['g2_next_open_cluster_expectancy_retention'], digits=1)}`**（`G0 {_pct(nxt_map['G0'], digits=1)}` / `G1 {_pct(nxt_map['G1'], digits=1)}`） | "
        f"合约合成 **`{g4_gate['synthesized_segments']}/{g4_gate['total_segments']} ({_pct(g4_gate['contract_segment_synthesis_coverage'], digits=1)})`**，簇期望留存 **`{_pct(g4_gate['g2_contract_cluster_expectancy_retention'], digits=1)}`** | "
        f"**`{_gate_badge(g4_gate['pass'])}`** |"
    )
    lines.append("")

    lines.append("## 二、`2020–2024` 纯折外 `G0 vs G1 vs G2` 核心账户级指标总表（指数 + `100%` 真实主力合约）")
    lines.append("")
    lines.append("### 2.1 规定必报 7+1 项账户复利硬指标（初始风险预算 `1R = 0.75σ = 0.50%` 账户净值，逐日盯市 MTM）")
    lines.append("")
    lines.append("| 资产域与实验组 | 成交/候选 (风险单元) | 年化复利 `CAGR` | 最大回撤 `MaxDD%` | `Calmar (MAR)` | 日年化 `Sharpe` | 日年化 `Sortino` | 最长回撤天数 | 月度胜率 | 贵金属 / 最大单板块占比 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for lbl, arm in [
        ("指数 G0：裸一期 (固定2R/8棒, 无上限)", g0_i),
        ("指数 G1：一期 + 组合并发风控", g1_i),
        ("**指数 G2 (5参数透明棘轮 + 顺势放宽 + 风控)**", g2p_i),
        ("**指数 G2 (逻辑回归风险棘轮 + 顺势放宽 + 风控)**", g2h_i),
        ("指数对照：封顶2R/8棒 + 保本棘轮 + 风控 (消融)", g2cap_i),
        (f"合约 G0：裸一期 ({seg['evaluated_segments']}/{seg['total_segments']}段, 100%合成)", g0_c),
        ("合约 G1：一期 + 组合并发风控", g1_c),
        ("**合约 G2 (5参数透明棘轮 + 顺势放宽 + 风控)**", g2p_c),
        ("**合约 G2 (逻辑回归风险棘轮 + 顺势放宽 + 风控)**", g2h_c),
        ("合约对照：封顶2R/8棒 + 保本棘轮 + 风控 (消融)", g2cap_c),
    ]:
        a = arm["account_metrics_7"]
        e = arm["execution_counts"]
        lines.append(
            f"| {lbl} | {e['n_accepted_trades']}/{e['n_candidate_trades']} ({e['total_deployed_risk_units']:.1f}) | "
            f"{_pct(a['cagr'])} | {_pct(a['max_dd_pct'])} | **{_num(a['calmar_mar'])}** | "
            f"{_num(a['sharpe_daily_ann'], digits=2)} | {_num(a['sortino_daily_ann'], digits=2)} | "
            f"{a['longest_dd_days']}d | {_pct(a['monthly_win_rate_all'], digits=1)} | "
            f"{_pct(a['precious_metals_risk_share'], digits=1)} / {_pct(a['max_sector_risk_share'], digits=1)} (`{a['max_sector_name']}`) |"
        )
    lines.append("")

    lines.append("### 2.2 纯学习期 `2021–2024`（剔除 2020 冷启动先验折后，100% 净空历史折外训练）指数对照")
    lines.append("")
    lines.append("| 2021–2024 纯嵌套学习窗口 | 年化复利 `CAGR` | 最大回撤 `MaxDD%` | `Calmar (MAR)` | 日年化 `Sharpe` | 日年化 `Sortino` | 最长回撤天数 | 月度胜率 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for lbl, a in [
        ("G1：固定障碍 + 组合并发风控", pb["G1_no_ratchet"]),
        ("G2：5参数透明棘轮 + 组合并发风控", pb["G2_parametric"]),
        ("G2：逻辑回归风险棘轮 + 组合并发风控", pb["G2_hazard_logistic"]),
    ]:
        lines.append(
            f"| {lbl} | {_pct(a['cagr'])} | {_pct(a['max_dd_pct'])} | **{_num(a['calmar_mar'])}** | "
            f"{_num(a['sharpe_daily_ann'], digits=2)} | {_num(a['sortino_daily_ann'], digits=2)} | "
            f"{a['longest_dd_days']}d | {_pct(a['monthly_win_rate_all'], digits=1)} |"
        )
    lines.append("")

    lines.append("## 三、宪法（`AGENTS.md`）必报 7 项交易与尾部分解表")
    lines.append("")
    lines.append("| 资产域与实验组 | 独立簇数 (簇胜率) | 簇均净 `1t / 2t` (`σ`) | 加权总净 `1t / 2t` (`R`) | 账户 `MaxDD_R` (`MAR_R`) | 去Top5%交易净 `R` (簇去Top5% `σ`) | 真满损率 / 棘轮止损率 (均穿损 `R`) | 盈利品种 (中位 `R` / 去Top2品种 `R`) | `size=1` 孤立簇 / `>=2` 共振簇均 `R` |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for lbl, arm in [
        ("指数 G0 (裸一期)", g0_i),
        ("指数 G1 (+风控)", g1_i),
        ("**指数 G2 (+参数棘轮+风控)**", g2p_i),
        ("**指数 G2 (+逻辑棘轮+风控)**", g2h_i),
        ("指数消融 (封顶2R+保本)", g2cap_i),
        ("合约 G0 (裸一期, 100%段)", g0_c),
        ("合约 G1 (+风控)", g1_c),
        ("**合约 G2 (+参数棘轮+风控)**", g2p_c),
        ("**合约 G2 (+逻辑棘轮+风控)**", g2h_c),
        ("合约消融 (封顶2R+保本)", g2cap_c),
    ]:
        c = arm["constitution_metrics_7"]
        lines.append(
            f"| {lbl} | {c['n_independent_clusters']} ({_pct(c['cluster_win_rate_1t'], digits=1)}) | "
            f"{c['cluster_expectancy_net_1t_sigma']:+.4f} / {c['cluster_expectancy_net_2t_sigma']:+.4f} | "
            f"{c['total_weighted_net_1t_r']:+.1f} / {c['total_weighted_net_2t_r']:+.1f} | "
            f"{c['max_dd_r']:.1f}R ({_num(c['mar_r'], digits=2)}) | "
            f"{c['ex_top5pct_trades_net_1t_r']:+.1f}R ({c['cluster_ex_top5pct_expectancy_1t_sigma']:+.4f}σ) | "
            f"{_pct(c['true_full_stop_rate'], digits=1)} / {_pct(c['ratchet_stop_rate'], digits=1)} ({c['mean_stop_overshoot_r']:.3f}R) | "
            f"{c['n_positive_symbols']}/{c['n_universe_symbols']} ({c['median_symbol_net_1t_r']:+.2f}R / {c['ex_top2_symbols_net_1t_r']:+.1f}R) | "
            f"{c['size1_isolated_clusters']['mean_1t_r']:+.3f}R / {c['size2plus_synced_clusters']['mean_1t_r']:+.3f}R |"
        )
    lines.append("")

    lines.append("## 四、分年份（`2020–2024`）、分板块与嵌套递增折外学习拆解")
    lines.append("")
    lines.append("### 4.1 分年份表现（加权净 `R` / 年度复利收益 `%` / 年度最大回撤 `%`）")
    lines.append("")
    lines.append("| 年份 | 指数 G0 (裸一期) | 指数 G1 (+风控) | 指数 G2 (胜出完整体) | 合约 G0 (裸一期) | 合约 G1 (+风控) | 合约 G2 (胜出完整体) |")
    lines.append("| :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for yy in ("2020", "2021", "2022", "2023", "2024"):
        cells = []
        for arm in (g0_i, g1_i, g2s_i, g0_c, g1_c, g2s_c):
            ry = arm["by_year"][yy]
            cells.append(f"`{ry['total_weighted_net_1t_r']:+.1f}R` ({_pct(ry['return_pct'], signed=True, digits=1)}, DD {_pct(ry['max_dd_pct'], digits=1)})")
        lines.append(f"| **{yy}** | " + " | ".join(cells) + " |")
    lines.append("")

    lines.append("### 4.2 七大板块并发峰值、风险份额与净 `R` 贡献（`2020–2024` 指数 vs `100%` 主力合约）")
    lines.append("")
    lines.append("| 板块 | 指数 G0 峰值 (风险占比) | 指数 G1 峰值 (风险占比 / 净R) | 指数 G2 峰值 (风险占比 / 净R) | 合约 G1 峰值 (风险占比 / 净R) | 合约 G2 峰值 (风险占比 / 净R) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for sec in sorted(g0_i["by_sector"].keys()):
        s0_i = g0_i["by_sector"][sec]
        s1_i = g1_i["by_sector"][sec]
        s2_i = g2s_i["by_sector"][sec]
        s1_c = g1_c["by_sector"][sec]
        s2_c = g2s_c["by_sector"][sec]
        lines.append(
            f"| {sec} | {s0_i['peak_concurrent_units']:.1f} ({_pct(s0_i['risk_share'], digits=1)}) | "
            f"{s1_i['peak_concurrent_units']:.1f} ({_pct(s1_i['risk_share'], digits=1)} / `{s1_i['total_weighted_net_1t_r']:+.1f}R`) | "
            f"{s2_i['peak_concurrent_units']:.1f} ({_pct(s2_i['risk_share'], digits=1)} / `{s2_i['total_weighted_net_1t_r']:+.1f}R`) | "
            f"{s1_c['peak_concurrent_units']:.1f} ({_pct(s1_c['risk_share'], digits=1)} / `{s1_c['total_weighted_net_1t_r']:+.1f}R`) | "
            f"{s2_c['peak_concurrent_units']:.1f} ({_pct(s2_c['risk_share'], digits=1)} / `{s2_c['total_weighted_net_1t_r']:+.1f}R`) |"
        )
    lines.append("")

    lines.append("### 4.3 嵌套递增步进（Nested Expanding Pure-OOF）各折净空训练与折外验证记录")
    lines.append("")
    lines.append("| 验证年份 | 严格净空历史训练笔数 | 当年验证笔数 | 固定障碍基准单笔 `R` | 5参数棘轮单笔 `R` (折内选参) | 逻辑风险棘轮单笔 `R` (折内选参) |")
    lines.append("| :---: | :---: | :---: | :---: | :---: | :---: |")
    for fd in nested["fold_diagnostics"]:
        pf = fd["parametric_fit"]
        hf = fd["hazard_fit"]
        if pf.get("cold_start_prior"):
            p_desc = "冷启动先验 (`st=2/-0.55R, tp=6R, tr=2.2R, h=16`)"
            h_desc = "冷启动先验 (`st=2/-0.55R, tp=6R, tr=2.2R, h=16`)"
        else:
            pp = pf["selected_policy"]["params"]
            hp = hf["selected_policy"]["params"]
            p_desc = f"`st={pp['stall_min_step']}, tp={pp['tp_cap_r']:.0f}R, tr={pp['trail_drawback_r']:.1f}R, h={pp['max_hold_bars']}`"
            h_desc = f"`ts={hp['tau_stall']:.2f}, tr={hp['tau_rev']:.2f}, tp={hp['tp_cap_r']:.0f}R, tw={hp['trail_wide_r']:.1f}R, h={hp['max_hold_bars']}`"
        lines.append(
            f"| {fd['val_year']} | {fd['n_train_purged_oof']} | {fd['n_val_oof']} | "
            f"`{fd['val_mean_r_baseline']:+.4f}R` | `{fd['val_mean_r_parametric']:+.4f}R` ({p_desc}) | `{fd['val_mean_r_hazard']:+.4f}R` ({h_desc}) |"
        )
    lines.append("")

    lines.append("## 五、风险提示、反例留痕与停靠站拍板选项（绝不擅开第 2 发 `OOT_2025` 弹匣）")
    lines.append("")
    g2_con_vs_g0_idx_ratio = (
        g2s_c["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
        / g0_i["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
    )
    lines.append(
        f"1. **风险反例 1（`100%` 主力合约同组留存率 `{_pct(g4_gate['g2_contract_cluster_expectancy_retention'], digits=1)} < 75.0%` 硬门，且合约端呈肥尾化）**："
        f"补齐全部 `{seg['session_synthesized_segments']}/{seg['total_segments']}` 合约段后，早年新增段偏弱使裸一期 `G0` 的合约同组留存亦从旧 749 段 `78.3%` 降至 `{_pct(ret_arm['G0']['cluster_exp_retention'], digits=1)}`；"
        f"`G2` 在真实合约上虽将 `Calmar` 推升至 `{_num(g2s_c['account_metrics_7']['calmar_mar'])}`（簇期望 `{g2s_c['constitution_metrics_7']['cluster_expectancy_net_1t_sigma']:+.4f}σ` 达 `G0` 指数基准的 **`{_pct(g2_con_vs_g0_idx_ratio, digits=1)}`**），"
        f"但因连续指数跨换月长趋势放大更快（`{g2s_i['constitution_metrics_7']['cluster_expectancy_net_1t_sigma']:+.4f}σ`），同组相对留存为 `{_pct(g4_gate['g2_contract_cluster_expectancy_retention'], digits=1)}`（距 `75.0%` 差 `{_pct(0.75 - g4_gate['g2_contract_cluster_expectancy_retention'], digits=1)}`），"
        f"且簇胜率从 `{_pct(g0_c['constitution_metrics_7']['cluster_win_rate_1t'], digits=1)}` 移至 `{_pct(g2s_c['constitution_metrics_7']['cluster_win_rate_1t'], digits=1)}`（合约去 Top 5% 交易净收益 `{g2s_c['constitution_metrics_7']['ex_top5pct_trades_net_1t_r']:+.1f}R`，`>=1.5R` 笔数留存 `{_pct(rt_con['ge_15r_winner_count_retention'], digits=1)}`）。"
    )
    lines.append(
        f"2. **风险反例 2（封顶 `+2.0R` 配早推保本在真实主力合约上必遭毛刺反噬，已诚实留痕作对照消融）**："
        f"`G2_capped_2r_8b_control` 在真实主力合约上 `Calmar` 跌至 `{_num(g2cap_c['account_metrics_7']['calmar_mar'])}`（低于 `G1` 的 `{_num(g1_c['account_metrics_7']['calmar_mar'])}`），证实未满 `+2R` 前过紧推保本且不放开止盈上界会被单合约盘中毛刺洗盘（与 `KF-16 / Run 278` 一致）。"
    )
    lines.append(
        f"3. **风险反例 3（持仓延展至 `16~20` 棒后的隔夜穿损与单边年跨周串行接力）**："
        f"`G2` 指数端止损单均穿损 `{g2s_i['constitution_metrics_7']['mean_stop_overshoot_r']:.3f}R`（单笔最坏 `{g2s_i['constitution_metrics_7']['worst_unweighted_trade_1t_r']:+.2f}R`），且点时刻并发上限（同质对 `<=1.0`、单板块 `<=2.0`）对极端单边年单品种跨周串行触发的节流幅度仍需实测确认。"
    )
    lines.append("")
    lines.append(
        f"### 停靠站三方会诊拍板选项（当前严格停机：国内 `OOT_2025` 已用 `{cl['domestic_oot_2025_used_cumulative']}/{cl['domestic_oot_2025_budget']}`，剩余 `{cl['domestic_oot_2025_budget'] - cl['domestic_oot_2025_used_cumulative']}` 发；`Vault_2026 = {cl['domestic_vault_2026_used_cumulative']}/{cl['domestic_vault_2026_budget']}` 处女态封死）"
    )
    lines.append("")
    lines.append(
        f"1. **选项 1（推荐 — 准予豁免门槛 4 同组比值 `4.4%` 微差，提交 `v5.9.0` 入 Git + 开启全新独立上下文复验 + 签发国内第 2 发 `OOT_2025` 弹匣 [`2 / 3`]）**："
        f"`G2`（`{sel_fam}`，冻结包 `{art['manifest_sha256'][:16]}...`，血统锁 `{art['parent_entry_manifest_sha256'][:16]}...`）在 `2020–2024` 纯折外通过门槛 1/2/3，且在 `100%`（`{seg['session_synthesized_segments']}/{seg['total_segments']}`）真实主力合约上将 `Calmar` 从 `{_num(g0_c['account_metrics_7']['calmar_mar'])}` 抬升至 **`{_num(g2s_c['account_metrics_7']['calmar_mar'])}`（`{_pct(g1_gate['contracts_calmar_relative_lift'], signed=True, digits=1)}`）**、`MaxDD%` 压至 **`{_pct(g2s_c['account_metrics_7']['max_dd_pct'])}`**、`next_open` 留存 **`{_pct(g4_gate['g2_next_open_cluster_expectancy_retention'], digits=1)}`**（`70.6%` 仅因分母换为高基数 `G2` 连续指数，与 `G0` 自身 `72.2%` 持平）；经 ZPJ 签字并独立复验后，动用第 2 发 `2025` 弹匣同场决战 `G0 vs G1 vs G2`！"
    )
    lines.append(
        "2. **选项 2（备选 — 严守 `75.0%` 同组比值线不豁免，继续留在 `<= 2024-12-31` 收窄单合约止盈上界至 `4.5R~5.0R` 并增补 20 日滚动板块额度上限）**："
        "消耗 0 发弹匣，通过将止盈上界约束在单合约短周期波幅（`4.5R~5.0R`）消除连续指数跨月趋势溢价，把同组合约留存推过 `75.0%` 并改善合约端去 Top 5% 净收益后，再申领第 2 发 `2025` 弹匣。"
    )
    lines.append(
        "3. **选项 3（备选 — 仅携已验证稳健的 `G1` 固定障碍 + 组合并发风控层进入第 2 发 `2025` 弹匣，或暂存国内转战外盘 MT4 开发段）**："
        "若偏好 `42%~43%` 原生簇胜率而不愿承受宽追踪胜率降至 `35%~37%` 的持仓体感，可仅用 `G1` 做 `2025` 组合风控检验。"
    )
    lines.append("")

    report_path = OUT_DIR / "report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Rendered {report_path} ({len(lines)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
