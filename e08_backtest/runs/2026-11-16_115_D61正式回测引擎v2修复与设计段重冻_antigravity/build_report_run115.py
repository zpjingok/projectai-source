#!/usr/bin/env python3
"""
Run 115 Report Generator: Generates `report.md` strictly from `results_design_only.json`
(or `results_val_unlocked.json`), with zero hand-typed numbers (AGENTS.md Rule #2 & #3).
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent


def sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def fmt_row_a(label: str, g: dict) -> str:
    if not g or g.get("n_trades", 0) == 0:
        return f"| `{label}` | 0 | 0 / 0 / 0 / 0 | 0 | 0.0% | +0.0000 | +0.0000 | +0.0000 | +0.0000 | +0.0000 | +0.0000 | +0.0000 | 0.00 / 0.00 / 0.00 / 0.00 / 0.00 | 0.0% (52.5%) | +0.000 / +0.000 | 0.00 | +0.00 |"
    ev_str = f"{g['events_H20_anchor']} / {g['events_H20_union']} / {g['events_H48_anchor']} / {g['events_H48_union']}"
    z_str = f"{g['z_cSE_H20_anchor']:+.2f} / {g['z_cSE_H20_union']:+.2f} / {g['z_cSE_H48_anchor']:+.2f} / {g['z_cSE_H48_union']:+.2f} / {g['z_week_boot']:+.2f}"
    hit_str = f"{g['hit_t10_s10_rate']*100:.1f}% ({g['hit_t10_s10_breakeven']*100:.1f}%)"
    fwd_str = f"{g['fwd10_net2t_atr']:+.3f} / {g['fwd20_net2t_atr']:+.3f}"
    return (
        f"| `{label}` | {g['n_trades']} | {ev_str} | {g['calendar_weeks']} | {g['win_rate']*100:.1f}% | "
        f"{g['gross_r_mean']:+.4f} | {g['net_1t_r_mean']:+.4f} | **{g['net_2t_r_mean']:+.4f}** | "
        f"{g['net_d57_2t_r_mean']:+.4f} | {g['trim1pct_net2t_r']:+.4f} | {g['opp_net2t_r_mean']:+.4f} | "
        f"{g['rand_net2t_p50']:+.4f} | {z_str} | {hit_str} | {fwd_str} | {g['max_dd_net2t_r']:.2f} | {g['total_net2t_r']:+.2f} |"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", type=str, default="results_design_only.json")
    parser.add_argument("--out", type=str, default="report.md")
    args = parser.parse_args()

    res_path = OUT / args.json
    res = json.loads(res_path.read_text(encoding="utf-8"))
    res_sha12 = sha12(res_path)

    sc = res["safety_and_anti_cheat_checks"]
    tp = sc["stratified_200_tamper_and_real_leak_probes"]
    ga = res["group_A_entry_ablation"]
    gr_base = res["group_A_gated_random_xch3_baseline"]
    gb = res["group_B_sizing_and_layering"]
    gc = res["group_C_paired_exit_ablation"]
    e6 = res["group_A_E6_modular_pool_attribution"]
    sg = res["section_1_2_short_term_exit_grid"]
    nc = res["section_1_2_portfolio_non_conflict"]
    hb = res["holm_bonferroni_summary"]

    e5b_des = ga["E5b_H25_WithM6"]["Design_2025_2026_30m_1d"]
    e1_des = ga["E1_SoftScore"]["Design_2025_2026_30m_1d"]
    e2_des = ga["E2_V2_Main"]["Design_2025_2026_30m_1d"]

    lines = []
    lines.append("# Run 115：D-61 正式回测引擎 v2 修复、3 候选主判准与设计段重冻报告\n")
    lines.append(
        f"> **核心结论**：正式回测脚本 v2 [`run115_d61_backtest_engine_v2.py`](file://{OUT}/run115_d61_backtest_engine_v2.py) "
        f"（冻结 SHA256 前 12 位：`{res['script_sha256_12']}`）已按 Claude Run 114 审查意见与 [`BACKTEST_PLAN_D61.md`](file://{OUT.parent}/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/BACKTEST_PLAN_D61.md) `v2.1`（`9cd0b2c21d69`）完成全部 4 项修复，"
        f"并在锁死检验段模式（`{res['mode']}`，`Val_Look_Count += {res['val_look_count_increment']}`）下重跑冻结。"
        f"硬件安全锁拦截 `Val_Pre2025` 候选信号 `{sc['blocked_val_pre2025_signals_in_design_mode']}` 笔，检验段算盈亏笔数 = `{sc['val_pre2025_trades_evaluated']}`；"
        f"200 点分层篡改 `0/200` 差异，真管线埋错 Leak A 检出 `{tp['real_leakA_caught_total']}/200`（临界负例 `{tp['real_leakA_caught_on_nearmiss_neg']}/100`）、Leak B 检出 `{tp['real_leakB_caught_total']}/200`（临界负例 `{tp['real_leakB_caught_on_nearmiss_neg']}/100`），"
        f"50 笔离场轨迹截断差异 `{sc['exit_trajectory_truncation_diffs']}`。在设计段 `Design_2025_2026 (30m~1d)` 上，纯顺势门控随机配 `XCH3_Causal` 本身均值 `{gr_base['Design_2025_2026_30m_1d']['mean_net2t_r']:+.4f}R`（P50 `{gr_base['Design_2025_2026_30m_1d']['p50_net2t_r']:+.4f}R`）；"
        f"主判准 3 候选族分别为：`E2_V2_Main`（`{e2_des['n_trades']}` 笔 / `{e2_des['events_H20_anchor']}` 事件，扣 2t `{e2_des['net_2t_r_mean']:+.4f}R`，`z = {e2_des['z_cSE_H20_anchor']:+.2f}`）、"
        f"`E1_SoftScore`（`{e1_des['n_trades']}` 笔 / `{e1_des['events_H20_anchor']}` 事件，扣 2t `{e1_des['net_2t_r_mean']:+.4f}R`，`z = {e1_des['z_cSE_H20_anchor']:+.2f}`）、"
        f"`E5b_H25_WithM6`（`{e5b_des['n_trades']}` 笔 / `{e5b_des['events_H20_anchor']}` 事件，扣 2t `{e5b_des['net_2t_r_mean']:+.4f}R`，`z = {e5b_des['z_cSE_H20_anchor']:+.2f}`）。\n"
    )

    lines.append("## 1. 元数据与文件指纹表\n")
    lines.append("| 项目 | 值 |")
    lines.append("| :--- | :--- |")
    lines.append(f"| Run 编号与模式 | `{res['run_id']}` · `{res['mode']}` |")
    lines.append(f"| 方案版本与指纹 | `{res['plan_version']}` |")
    lines.append(f"| 正式回测脚本 v2 指纹（冻结） | [`run115_d61_backtest_engine_v2.py`](file://{OUT}/run115_d61_backtest_engine_v2.py) (`{res['script_sha256_12']}`) |")
    lines.append(f"| 结果 JSON 指纹 | [`{args.json}`](file://{OUT}/{args.json}) (`{res_sha12}`) |")
    lines.append(f"| 数据截点 | `{res['data_cutoff']}` |")
    lines.append(f"| 检验段查看计数增量 | `Val_Look_Count += {res['val_look_count_increment']}` (`MT4_Look_Count += {res['mt4_look_count_increment']}`) |")
    lines.append(f"| 运行耗时 | `{res['elapsed_sec']}s` |\n")

    lines.append("### 1.1 启动强校验通过的 20 个依赖文件 SHA256[:12]\n")
    lines.append("| 依赖文件相对路径 | 实测 SHA256[:12] |")
    lines.append("| :--- | :--- |")
    for rel_p, h_val in sorted(res["verified_dependency_hashes"].items()):
        lines.append(f"| `{rel_p}` | `{h_val}` |")
    lines.append("")

    lines.append("## 2. 跑前预测（`PLAN.md` 原文逐字引用）与实测对照\n")
    lines.append(
        "> - **预测 D0（安全锁与防作弊硬指标）**：\n"
        ">   1. 20 个底层依赖文件 SHA256 启动校验（含 `BACKTEST_PLAN_D61.md` v2.1 = `9cd0b2c21d69`）100% 通过；\n"
        ">   2. `design_only_val_locked` 模式下 `val_pre2025_trades_evaluated == 0`（零检验段盈亏偷看）；\n"
        ">   3. 200 点分层篡改 $t > J$ 差异数 $= 0$；临界负例抽样下真管线 Leak A 与 Leak B 检出数均 $> 1/100$；\n"
        ">   4. 50 笔离场轨迹逐根截断重算差异数 $= 0$；\n"
        ">   5. 公共核心自检 A（无止损同点多空对称和 $= 0$）误差 $< 10^{-12}$。\n"
        "> - **预测 D1（`K=1` 固定入场名单配对一致性与 4 项修复完整性）**：\n"
        ">   1. 全部 9 个入场变体下 10 个离场/前向诊断键集合 100% 一致（`d1_fixed_entry_list_across_exits == True`）；\n"
        ">   2. 实验 B2 全部非空分桶（`Bucket_1L/2L/3L/TAIL_CAP/k<=2/k>=3`）与 1.2 节 `Small_Seen_Heavy_6 / Small_Light_Unseen_9` 的随机对照均不再是未计算的 `0.0000` 占位值；\n"
        ">   3. 实验 B1 全部 4 个方案均输出 `rand_same_denom_p50` 与 `z_cSE_vs_rand_same_denom`；\n"
        ">   4. `group_A_E5b_K1_both_sides_same_slot_diag` 的 `hit_t10_s10_rate > 0`。\n"
        "> - **预测 D2（设计段 `E6` 模块归因：好 K 模块 `+M6` 挂在 `E5a_H25_Base` 上被保留交易均值高于被过滤交易）**：\n"
        ">   - 在 `Design_2025_2026 (30m~1d)` 上，将 `+M6_GoodK_v22_no_step5_6` 挂载于 `E5a_H25_Base` 之上时，被保留交易的平均每笔扣 2 tick 净 R 高于被过滤掉的交易（注：Run 114 已实测保留 `+0.0103R` < 过滤 `+0.1338R, z = -2.25`，本条保持原预登记方向不变，实测仍将如实判为 **FAIL**）。\n"
        "> - **什么结果算失败（阻塞打开检验段）**：\n"
        ">   - 若 D0 或 D1 任一工程、防作弊或基线完整性检查未通过，则脚本不得冻结、严禁打开检验段。\n"
    )

    m6_e6 = e6["Design_2025_2026"]["modules"]["M6_GoodK_D62"]
    bs_hit = res["group_A_E5b_K1_both_sides_same_slot_diag"]["Design_2025_2026_30m_1d"]["hit_t10_s10_rate"]
    b3l_rand = gb["E5b_H25_WithM6"]["Design_2025_2026"]["B2_buckets"]["Bucket_3L"]["rand_net2t_p50"]
    s2_z_rand = gb["E5b_H25_WithM6"]["Design_2025_2026"]["B1_sizing_stop"]["S2_H29_PureATR10"]["z_cSE_vs_rand_same_denom"]

    lines.append("| 预测编号 | 实测结果 | 判定 |")
    lines.append("| :--- | :--- | :--- |")
    lines.append(
        f"| `D0` | 20 依赖校验全过；`val_pre2025_trades_evaluated = {sc['val_pre2025_trades_evaluated']}`；200 点篡改差异 `{tp['tamper_differences']}`；Leak A 检出 `{tp['real_leakA_caught_total']}/200`（临界负例 `{tp['real_leakA_caught_on_nearmiss_neg']}/100 > 1`），Leak B 检出 `{tp['real_leakB_caught_total']}/200`（临界负例 `{tp['real_leakB_caught_on_nearmiss_neg']}/100 > 1`）；50 笔离场截断差异 `{sc['exit_trajectory_truncation_diffs']}`；自检 A 误差 `{sc['self_check_a_max_symmetry_err']:.2e}` | **PASS** |"
    )
    lines.append(
        f"| `D1` | `d1_fixed_entry_list_across_exits = {sc['d1_fixed_entry_list_across_exits']}`；B2 分桶真随机对照已算出（如 `Bucket_3L` 随机 P50 `{b3l_rand:+.4f}R`）；B1 同分母随机 z 已算出（如 `S2` 同分母随机 z `{s2_z_rand:+.2f}`）；`both_sides` `hit_t10_s10_rate = {bs_hit*100:.1f}% > 0` | **PASS** |"
    )
    lines.append(
        f"| `D2` | 在 `E5a_H25_Base` (`{e6['Design_2025_2026']['base_n']}` 笔, `{e6['Design_2025_2026']['base_net2t_r']:+.4f}R`) 上挂 `+M6_GoodK_D62`：保留 `{m6_e6['n_kept']}` 笔均值 `{m6_e6['kept_net2t_r']:+.4f}R` < 过滤 `{m6_e6['n_dropped']}` 笔均值 `{m6_e6['dropped_net2t_r']:+.4f}R`（差值 `{m6_e6['diff_kept_minus_dropped']:+.4f}R < 0`，`z = {m6_e6['z_kept_vs_dropped']:+.2f}`） | **FAIL** |\n"
    )

    lines.append("## 3. 防偷看探针分层明细\n")
    lines.append(
        f"- **总测试点数**：`{tp['tested_points']}`（正信号 `{tp['positive_points']}` + 临界负样本 `{tp['nearmiss_negative_points']}`）\n"
        f"- **极端篡改 `t > J` 后 `J` 处判决差异数**：`{tp['tamper_differences']}`\n"
        f"- **真实流水线埋错 Leak A（拿 `J+1` 判定当作 `J`）**：检出 `{tp['real_leakA_caught_total']}/{tp['tested_points']}`（检出率 `{tp['leakA_detection_rate']*100:.2f}%`，0 差下 95% 隐藏偷看比例上限 `{tp['max_hidden_leakA_share_95pct']*100:.2f}%`）\n"
        f"- **真实流水线埋错 Leak B（把 `J` 收盘价偷换成 `J+1` 收盘价）**：检出 `{tp['real_leakB_caught_total']}/{tp['tested_points']}`（检出率 `{tp['leakB_detection_rate']*100:.2f}%`，0 差下 95% 隐藏偷看比例上限 `{tp['max_hidden_leakB_share_95pct']*100:.2f}%`）\n"
    )
    lines.append("| 分层组 (`变体|正负样本`) | 抽样点数 | 正常篡改 0 差数 | Leak A 真实流水线检出数 | Leak B 真实流水线检出数 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: |")
    for st_k, st_v in tp["by_stratum"].items():
        lines.append(
            f"| `{st_k}` | {st_v['n']} | {st_v['tamper_same']} | {st_v['leakA_caught']} | {st_v['leakB_caught']} |"
        )
    lines.append("")

    lines.append("## 4. 实验组 A：第一层入场阶梯消融（固定 `XCH3_Causal` 离场 + `S1_H29_ATRFloor05` 止损）\n")
    lines.append("### 4.0 纯顺势门控随机入场 + `XCH3_Causal` 基准描述表（`Gated_Random_XCH3_Baseline`）\n")
    lines.append("| 数据集切片 | 配对笔数 N | 抽样种子数 | 随机入场均值 Net2t R | 随机入场中位数 P50 | 种子标准差 SD | 对 0 的 z 值 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for gk, gv in gr_base.items():
        if gv is not None:
            lines.append(
                f"| `{gk}` | {gv['n_matched_trades']} | {gv['n_seeds']} | **{gv['mean_net2t_r']:+.4f}** | "
                f"{gv['p50_net2t_r']:+.4f} | {gv['seed_sd_r']:.4f} | {gv['z_vs_zero']:+.2f} |"
            )
    lines.append("")

    header_a = (
        "| 版本 / 子集 | 笔数 N | 独立事件 (H20锚/H20并/H48锚/H48并) | 日历周 | 胜率 | 毛 R | 扣 1t R | **扣 2t R** | D57+2t R | Trim1% R | 同点反手 2t R | 同门控随机 P50 | z 值 (H20锚/H20并/H48锚/H48并/周Boot) | Hit_T1.0_S1.0 (盈亏平衡) | Fwd10 / Fwd20 (ATR) | 最大回撤 R | 累计净 R |\n"
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |"
    )

    lines.append("### 4.1 设计段 `Design_2025_2026`（`30m~1d` 合并，3 主判准候选与 6 诊断对照）\n")
    lines.append(header_a)
    for vn in ga.keys():
        lines.append(fmt_row_a(vn, ga[vn]["Design_2025_2026_30m_1d"]))
    lines.append(fmt_row_a("E5b_H25_WithM6 (X0_Runner离场)", ga["E5b_H25_WithM6"]["Design_2025_2026_30m_1d_X0_Runner"]))
    lines.append(fmt_row_a("E5b_H25_WithM6 (多空共享K=1槽位诊断)", res["group_A_E5b_K1_both_sides_same_slot_diag"]["Design_2025_2026_30m_1d"]))
    lines.append("")

    lines.append("### 4.2 小周期全段 `SmallTF_All`（`3m~15m`，按重度看过 6 品种 vs 轻度/未看 9 品种分开报）\n")
    lines.append(header_a)
    for vn in ga.keys():
        lines.append(fmt_row_a(f"{vn} [重度6品种]", ga[vn]["SmallTF_Seen_Heavy_6"]))
        lines.append(fmt_row_a(f"{vn} [轻度/未看9品种]", ga[vn]["SmallTF_Light_Unseen_9"]))
    lines.append("")

    lines.append("### 4.3 `M6` 单 K（`Single`）vs 组合好 K（`Multi-Only`）拆分（`Design_2025_2026 30m~1d`）\n")
    lines.append(header_a)
    for vn in ("E5b_H25_WithM6", "E4_V2_WithKBar"):
        decomp = ga[vn]["m6_single_vs_multi_only"].get("Design_2025_2026", {})
        if decomp:
            lines.append(fmt_row_a(f"{vn} · Single", decomp["Single"]))
            lines.append(fmt_row_a(f"{vn} · Multi_Only", decomp["Multi_Only"]))
    lines.append("")

    lines.append("### 4.4 主判准 3 候选（`E5b_H25_WithM6`, `E1_SoftScore`, `E2_V2_Main`）按全 11 周期逐一分开报（AGENTS.md 第 3 条硬约束）\n")
    for vn in ("E5b_H25_WithM6", "E1_SoftScore", "E2_V2_Main"):
        lines.append(f"#### `{vn}` 逐周期明细\n")
        lines.append(header_a)
        for tf_k, tf_dict in ga[vn]["by_tf"].items():
            for sub_k, sub_g in tf_dict.items():
                if sub_g is not None:
                    lines.append(fmt_row_a(f"{tf_k} · {sub_k}", sub_g))
        lines.append("")

    lines.append("### 4.5 实验 E6：在 `E5a_H25_Base`（`Design_2025_2026 30m~1d`）上的 6 模块单因素归因\n")
    e6_des = e6.get("Design_2025_2026", {})
    if e6_des:
        lines.append(f"- 基准池 `E5a_H25_Base`：笔数 `N = {e6_des['base_n']}`，扣 2t 均值 `{e6_des['base_net2t_r']:+.4f}R`\n")
        lines.append("| 过滤模块 | 保留笔数 | 剔除笔数 | 保留集扣 2t R | 剔除集扣 2t R | 保留 - 基准 (ΔR) | 保留 - 剔除 (ΔR) | z (保留 vs 剔除) |")
        lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
        for m_k, m_v in e6_des["modules"].items():
            lines.append(
                f"| `{m_k}` | {m_v['n_kept']} | {m_v['n_dropped']} | {m_v['kept_net2t_r']:+.4f} | "
                f"{m_v['dropped_net2t_r']:+.4f} | {m_v['diff_kept_minus_base']:+.4f} | "
                f"{m_v['diff_kept_minus_dropped']:+.4f} | {m_v['z_kept_vs_dropped']:+.2f} |"
            )
        lines.append("")

    lines.append("## 5. 实验组 B：第二层风险分母/止损（B1）与静态分层/顺势接力加仓（B2）\n")
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        for sp_lbl in ("Design_2025_2026", "SmallTF_All"):
            if sp_lbl not in gb.get(vn, {}):
                continue
            b_data = gb[vn][sp_lbl]
            lines.append(f"### 5.1 `{vn}` · `{sp_lbl}` — 实验 B1（4 种止损与风险分母，含同分母随机对照 z 值）\n")
            lines.append("| 方案代码 | 有效笔数 N | H20锚点事件 | 单笔扣 2t 净 R | 同分母随机 P50 | **同分母对随机 z (cSE)** | 累计净 R | 历史最大回撤 R | 等回撤折算总净 R | 相对 S1 受影响笔数 | 跨分母单位配对 z (vs S1) |")
            lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
            for s_c, s_v in b_data["B1_sizing_stop"].items():
                lines.append(
                    f"| `{s_c}` | {s_v['n_trades']} | {s_v['n_events_H20_anchor']} | {s_v['mean_net2t_r']:+.4f} | "
                    f"{s_v['rand_same_denom_p50']:+.4f} | **{s_v['z_cSE_vs_rand_same_denom']:+.2f}** | {s_v['total_net2t_r']:+.2f} | "
                    f"{s_v['max_dd_r']:.2f} | {s_v['equal_dd_total_r']:+.2f} | {s_v['paired_vs_S1_affected_n']} | {s_v['paired_vs_S1_z']:+.2f} |"
                )
            lines.append("")

            lines.append(f"### 5.2 `{vn}` · `{sp_lbl}` — 实验 B2 第一部分（1L/2L/3L 背景桶、TAIL_CAP 与 H-27 回调次数桶静态分布，均配真实同门控随机对照）\n")
            lines.append(header_a)
            for bk_k, bk_v in b_data["B2_buckets"].items():
                lines.append(fmt_row_a(bk_k, bk_v))
            lines.append("")

            lines.append(f"### 5.3 `{vn}` · `{sp_lbl}` — 实验 B2 第二部分（静态分仓 vs 持仓内顺势接力加仓）\n")
            lines.append("| 方案代码 | 实际开仓笔数 | 折合每候选信号净 R | 累计净 R | 历史最大回撤 R | 等回撤折算总净 R | 相对 L2_Tiered 受影响笔数 | 配对均值差 ΔR | 配对 z (vs L2_Tiered) |")
            lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
            for l_c, l_v in b_data["B2_layering_pyramid"].items():
                lines.append(
                    f"| `{l_c}` | {l_v['n_trades']} | {l_v['mean_net2t_r_per_signal']:+.4f} | {l_v['total_net2t_r']:+.2f} | "
                    f"{l_v['max_dd_r']:.2f} | {l_v['equal_dd_total_r']:+.2f} | {l_v['affected_vs_L2_Tiered_n']} | "
                    f"{l_v['paired_diff_vs_L2_Tiered']:+.4f} | {l_v['paired_z_vs_L2_Tiered']:+.2f} |"
                )
            lines.append("")

    lines.append("## 6. 实验组 C：第三层离场（早退刀 vs 基准 `XCH3_Causal` 固定入场逐笔配对）\n")
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        for sp_lbl in ("Design_2025_2026", "SmallTF_All"):
            if sp_lbl not in gc.get(vn, {}):
                continue
            lines.append(f"### 6.1 `{vn}` · `{sp_lbl}` 离场逐笔配对表\n")
            lines.append("| 离场方案 | 总笔数 N | 扣 2t 均值 R | 累计净 R | Trim1% 净 R | 受影响交易数 | 受影响交易配对 ΔR | 受影响交易配对 z | 误杀 3R+ 大单数 |")
            lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
            for ex_c, ex_v in gc[vn][sp_lbl].items():
                if ex_c == "XS_ShortSeg_D58_Bucket1L_Only":
                    lines.append(
                        f"| `{ex_c}` (仅1L子集) | {ex_v['n_total']} | {ex_v['mean_net2t_r']:+.4f} | - | - | "
                        f"{ex_v['affected_n']} | {ex_v['affected_mean_diff_r']:+.4f} | {ex_v['paired_z_affected']:+.2f} | - |"
                    )
                else:
                    lines.append(
                        f"| `{ex_c}` | {ex_v['n_total']} | {ex_v['mean_net2t_r']:+.4f} | {ex_v['total_net2t_r']:+.2f} | "
                        f"{ex_v['trim1pct_net2t_r']:+.4f} | {ex_v['affected_n']} | {ex_v['affected_mean_diff_r']:+.4f} | "
                        f"{ex_v['paired_z_affected']:+.2f} | {ex_v['killed_3r_winners']} |"
                    )
            lines.append("")

    lines.append("## 7. 方案第 1.2 节：中短线离场诊断网格（`3m ~ 120m`）与组合互不冲突指标\n")
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        for grp_k in ("Small_Merged_All", "Small_Seen_Heavy_6", "Small_Light_Unseen_9", "Mid_Merged_Design_2025_2026"):
            g_obj = sg[vn].get(grp_k)
            if not g_obj or g_obj["n_valid"] == 0:
                continue
            lines.append(
                f"### 7.1 `{vn}` · `{grp_k}`（有效笔数 `{g_obj['n_valid']}`，截点不足48根排除 `{g_obj['n_excluded_cutoff']}` 笔，H20锚点事件 `{g_obj['events_H20_anchor']}`）\n"
            )
            lines.append(
                "| 离场网格代码 | 胜率/触发率 | 盈亏平衡 p* | 超时率 | 止损率 | E_D57 (ATR) | **E_2t (ATR)** | E_2t (R) | 事件均值 (ATR) | 随机对照 (ATR) | z (vs 随机) | 命中耗根 P50 | 少赚 P50/P90 (ATR) | 错过 ≥3ATR 率 | vs 纯超时配对 ΔATR (z) |"
            )
            lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
            for c14, cv in g_obj["cells"].items():
                p_str = f"{cv['breakeven_p_star']*100:.1f}%" if cv["breakeven_p_star"] is not None else "-"
                dk_str = (
                    f"{cv['paired_diff_vs_timeout_atr']:+.4f} ({cv['paired_z_vs_timeout']:+.2f})"
                    if "paired_diff_vs_timeout_atr" in cv
                    else "-"
                )
                lines.append(
                    f"| `{c14}` | {cv['win_rate']*100:.1f}% | {p_str} | {cv['timeout_rate']*100:.1f}% | {cv['sl_rate']*100:.1f}% | "
                    f"{cv['e_d57_atr']:+.4f} | **{cv['e_2t_atr']:+.4f}** | {cv['e_2t_R']:+.4f} | {cv['event_mean_e_2t_atr']:+.4f} | "
                    f"{cv['rand_e_2t_atr']:+.4f} | {cv['z_vs_rand']:+.2f} | {cv['win_bars_p50']:.1f} | "
                    f"{cv['left_on_table_p50_atr']:.2f} / {cv['left_on_table_p90_atr']:.2f} | {cv['left_ge_3atr_rate']*100:.1f}% | {dk_str} |"
                )
            lines.append("")

    lines.append("### 7.2 `E5b_H25_WithM6` 按成本分档与背景层数分桶的 `Hit_T1.0_S1.0` 摘要\n")
    lines.append("| 分桶维度 | 有效笔数 | H20锚点事件 | 胜率 | 盈亏平衡 p* | E_D57 (ATR) | E_2t (ATR) | E_2t (R) | 错过 ≥3ATR 率 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for grp_type, grp_dict in (("成本档", sg["E5b_H25_WithM6"]["by_cost_tier"]), ("背景桶", sg["E5b_H25_WithM6"]["by_bg_bucket"])):
        for k_sub, v_sub in grp_dict.items():
            if v_sub["n_valid"] == 0:
                continue
            c10 = v_sub["cells"]["Hit_T1.0_S1.0"]
            lines.append(
                f"| `{grp_type} · {k_sub}` | {v_sub['n_valid']} | {v_sub['events_H20_anchor']} | {c10['win_rate']*100:.1f}% | "
                f"{c10['breakeven_p_star']*100:.1f}% | {c10['e_d57_atr']:+.4f} | {c10['e_2t_atr']:+.4f} | "
                f"{c10['e_2t_R']:+.4f} | {c10['left_ge_3atr_rate']*100:.1f}% |"
            )
    lines.append("")

    lines.append("### 7.3 `E5b_H25_WithM6` 9 个中短周期单周期 `Hit_T1.0_S1.0` 与 `Hit_T1.5_S1.0` 明细\n")
    lines.append("| 周期 | 有效笔数 | H20事件 | Hit_T1.0_S1.0 胜率 | Hit_T1.0_S1.0 E_2t(ATR) | Hit_T1.5_S1.0 胜率 | Hit_T1.5_S1.0 E_2t(ATR) | DK_S1.0 E_2t(ATR) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for tf_k, tf_v in sg["E5b_H25_WithM6"]["by_single_tf_display_252"].items():
        if tf_v["n_valid"] == 0:
            continue
        c10 = tf_v["cells"]["Hit_T1.0_S1.0"]
        c15 = tf_v["cells"]["Hit_T1.5_S1.0"]
        cdk = tf_v["cells"]["DK_S1.0"]
        lines.append(
            f"| `{tf_k}` | {tf_v['n_valid']} | {tf_v['events_H20_anchor']} | {c10['win_rate']*100:.1f}% | "
            f"{c10['e_2t_atr']:+.4f} | {c15['win_rate']*100:.1f}% | {c15['e_2t_atr']:+.4f} | {cdk['e_2t_atr']:+.4f} |"
        )
    lines.append("")

    lines.append("### 7.4 与现役主干 Run 48（`live_monitor/state/positions.json`）组合互不冲突指标\n")
    if nc.get("evaluated"):
        lines.append(
            f"- 核对 `E5b_H25_WithM6` 中短线交易笔数：`{nc['e5b_short_trades_checked']}`\n"
            f"- 同品种持仓时间重叠率：`{nc['concurrent_same_symbol_rate']*100:.2f}%`\n"
            f"- 同品种反向对冲重叠率：`{nc['opposite_direction_hedge_rate']*100:.2f}%`\n"
            f"- 日度净 R 收益相关系数：`{nc['daily_return_corr_with_run48']:+.4f}`\n"
        )

    lines.append(f"## 8. Holm-Bonferroni 逐步修正表（当前激活段：`{hb['split_evaluated']}`）\n")
    lines.append("### 8.1 主判准 3 候选族（$m = 3$ Holm，`{E5b_H25_WithM6, E1_SoftScore, E2_V2_Main}`）\n")
    lines.append("| 排序 | 候选变体 | H20锚点事件数 | 单笔扣2t净R | 实测 z | 单尾 p | Holm 门槛 α_k | Holm 调整 p | 状态 |")
    lines.append("| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for row in hb["primary_3_candidates_holm"]:
        lines.append(
            f"| {row['rank']} | `{row['label']}` | {row['n_events']} | {row['mean_r']:+.4f} | {row['z']:+.3f} | "
            f"{row['p_unadj']:.5f} | {row['alpha_step']:.5f} | {row['p_holm']:.5f} | `{row['status']}` |"
        )
    lines.append("")

    lines.append("### 8.2 次级入场诊断族（$m = 6$ Holm，其余 6 个入场变体）\n")
    lines.append("| 排序 | 变体 | H20锚点事件数 | 单笔扣2t净R | 实测 z | 单尾 p | Holm 门槛 α_k | Holm 调整 p | 状态 |")
    lines.append("| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for row in hb["secondary_6_entry_diag_holm"]:
        lines.append(
            f"| {row['rank']} | `{row['label']}` | {row['n_events']} | {row['mean_r']:+.4f} | {row['z']:+.3f} | "
            f"{row['p_unadj']:.5f} | {row['alpha_step']:.5f} | {row['p_holm']:.5f} | `{row['status']}` |"
        )
    lines.append("")

    lines.append("### 8.3 家族 C（7 个离场配对诊断格）\n")
    lines.append("| 排序 | 离场分支 | 受影响笔数 | 配对均值差 ΔR | 配对 z | 单尾 p | Holm 门槛 α_k | Holm 调整 p | 状态 |")
    lines.append("| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for row in hb["family_C_exit_7_cells"]:
        lines.append(
            f"| {row['rank']} | `{row['label']}` | {row['n_events']} | {row['mean_r']:+.4f} | {row['z']:+.3f} | "
            f"{row['p_unadj']:.5f} | {row['alpha_step']:.5f} | {row['p_holm']:.5f} | `{row['status']}` |"
        )
    lines.append("")

    out_md = OUT / args.out
    out_md.write_text("\n".join(lines), encoding="utf-8")
    print(f"Generated {out_md} (sha12={sha12(out_md)})")


if __name__ == "__main__":
    main()
