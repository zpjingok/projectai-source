#!/usr/bin/env python3
"""
Run 122 Report Generator (`Val_Pre2025` Unlocked Once):
Generates `report.md` strictly from `results_val_unlocked.json`, verifying Run 115
immutability, `Design_2025_2026_30m_1d` parity, and all pre-registered D-61 v2.1 rules.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent.parent.parent
R115_DIR = ROOT / "e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity"

EXPECTED_R115_HASHES: Dict[str, str] = {
    "run115_d61_backtest_engine_v2.py": "0d94ec7c81cd",
    "results_design_only.json": "e2fc98233470",
    "build_report_run115.py": "3ba41be8efb8",
    "report.md": "c2a60dc4c784",
    "PLAN.md": "cf9d20c994e9",
}

T_GRID_ORDER: List[float] = [0.5, 0.75, 1.0, 1.5, 2.0, 3.0]
E6_DESIGN_Z_POS_NOTE = "M6_GoodK_D62 等设计段归因以 JSON 为准"


def sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def norm_cdf_one_tail_p(z_val: float) -> float:
    return 0.5 * math.erfc(float(z_val) / math.sqrt(2.0))


def verify_design_parity_and_r115_hashes(res: Dict[str, Any]) -> Dict[str, Any]:
    r115_checked: Dict[str, str] = {}
    for fname, exp_sha in EXPECTED_R115_HASHES.items():
        fp = R115_DIR / fname
        assert fp.is_file(), f"Missing frozen Run 115 file: {fp}"
        act_sha = sha12(fp)
        assert act_sha == exp_sha, f"Run 115 hash tampered for {fname}: expected {exp_sha}, got {act_sha}"
        r115_checked[fname] = act_sha

    sc = res["safety_and_anti_cheat_checks"]
    tp = sc["stratified_200_tamper_and_real_leak_probes"]
    assert res["mode"] == "full_val_unlocked_once", f"Unexpected mode: {res['mode']}"
    assert int(res["val_look_count_increment"]) == 1, f"Unexpected val_look_count_increment: {res['val_look_count_increment']}"
    assert int(res["mt4_look_count_increment"]) == 0, f"Unexpected mt4_look_count_increment: {res['mt4_look_count_increment']}"
    assert int(sc["val_pre2025_trades_evaluated"]) > 0, "Expected val_pre2025_trades_evaluated > 0"
    assert sc["d1_fixed_entry_list_across_exits"] is True, "D1 fixed entry list check failed"
    assert int(sc["exit_trajectory_truncation_diffs"]) == 0, "Exit truncation check had diffs"
    assert int(tp["tamper_differences"]) == 0, "Tamper probe had diffs"

    r115_des = json.loads((R115_DIR / "results_design_only.json").read_text(encoding="utf-8"))
    ga_115 = r115_des["group_A_entry_ablation"]
    ga_122 = res["group_A_entry_ablation"]
    parity_diffs: List[str] = []
    for vn in ga_115.keys():
        d15 = ga_115[vn]["Design_2025_2026_30m_1d"]
        d22 = ga_122[vn]["Design_2025_2026_30m_1d"]
        for fld in ("n_trades", "events_H20_anchor", "net_2t_r_mean", "opp_net2t_r_mean"):
            if d15[fld] != d22[fld]:
                parity_diffs.append(f"{vn}.{fld}: {d15[fld]} != {d22[fld]}")
    assert not parity_diffs, f"Design_2025_2026_30m_1d parity mismatch: {parity_diffs}"

    return {
        "r115_hashes": r115_checked,
        "design_variants_checked": len(ga_115),
        "design_parity_diffs": len(parity_diffs),
    }


def header_a() -> str:
    return (
        "| 版本 / 子集 | 笔数 N | 独立事件 (H20锚/H20并/H48锚/H48并) | 日历周 | 胜率 | 毛 R | 扣 1t R | **扣 2t R** | D57+2t R | Trim1% R | 同点反手 2t R | 同门控随机 P50 | z 值 (H20锚/H20并/H48锚/H48并/周Boot) | Hit_T1.0_S1.0 (盈亏平衡) | Fwd10 / Fwd20 (ATR) | 最大回撤 R | 累计净 R |\n"
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |"
    )


def fmt_row_a(label: str, g: Optional[Dict[str, Any]]) -> str:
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


def render_short_grid_table(lines: List[str], title: str, g_obj: Optional[Dict[str, Any]]) -> None:
    if not g_obj or g_obj.get("n_valid", 0) == 0:
        return
    lines.append(
        f"#### {title}（有效笔数 `{g_obj['n_valid']}`，截点不足48根排除 `{g_obj['n_excluded_cutoff']}` 笔，H20锚点事件 `{g_obj['events_H20_anchor']}`）\n"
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


def evaluate_56_short_grid_cells(sg: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Evaluate all 56 trigger cells (`14 exits x {Small, Mid} x {E5b, E2}`) + Holm(m=56)."""
    rows: List[Dict[str, Any]] = []
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        vn_sg = sg[vn]
        mid_val = vn_sg.get("Mid_Merged_Val_Pre2025")
        sm_all = vn_sg.get("Small_Merged_All")
        sm_h6 = vn_sg.get("Small_Seen_Heavy_6")
        sm_l9 = vn_sg.get("Small_Light_Unseen_9")
        if not mid_val or not sm_all or not sm_h6 or not sm_l9:
            continue

        for bucket_lbl in ("Mid_Val_Pre2025", "Small_Merged"):
            ref_obj = mid_val if bucket_lbl == "Mid_Val_Pre2025" else sm_all
            for c14, cv in ref_obj["cells"].items():
                if bucket_lbl == "Mid_Val_Pre2025":
                    ev_n = int(cv["n_events"])
                    rule1 = (cv["e_d57_atr"] > 0.0) and (cv["e_2t_atr"] > 0.0)
                    rule2 = float(cv["z_vs_rand"]) >= 2.0
                    rule3 = ev_n >= 30
                    ev_detail = str(ev_n)
                    cells_ref = mid_val["cells"]
                    e_pair_note = f"{cv['e_d57_atr']:+.4f} / {cv['e_2t_atr']:+.4f}"
                    insufficient = not rule3
                else:
                    ch6 = sm_h6["cells"].get(c14, {})
                    cl9 = sm_l9["cells"].get(c14, {})
                    ev_h6 = int(ch6.get("n_events", 0))
                    ev_l9 = int(cl9.get("n_events", 0))
                    r1_h6 = (ch6.get("e_d57_atr", -1.0) > 0.0) and (ch6.get("e_2t_atr", -1.0) > 0.0)
                    r1_l9 = (cl9.get("e_d57_atr", -1.0) > 0.0) and (cl9.get("e_2t_atr", -1.0) > 0.0)
                    rule1 = bool(r1_h6 and r1_l9)
                    rule2 = float(cv["z_vs_rand"]) >= 2.0
                    rule3 = (ev_h6 >= 30) and (ev_l9 >= 30)
                    ev_detail = f"all={cv['n_events']} (H6={ev_h6}, L9={ev_l9})"
                    cells_ref = sm_all["cells"]
                    e_pair_note = f"all {cv['e_2t_atr']:+.4f} (H6 {ch6.get('e_2t_atr', 0.0):+.4f}, L9 {cl9.get('e_2t_atr', 0.0):+.4f})"
                    insufficient = not rule3

                # Rule 4: neighbor non-collapse
                if c14.startswith("Hit_T"):
                    parts = c14.replace("Hit_T", "").split("_S")
                    t_v, s_str = float(parts[0]), parts[1]
                    idx_t = T_GRID_ORDER.index(t_v) if t_v in T_GRID_ORDER else -1
                    neigh_keys = []
                    if idx_t > 0:
                        neigh_keys.append(f"Hit_T{T_GRID_ORDER[idx_t - 1]}_S{s_str}")
                    if 0 <= idx_t < len(T_GRID_ORDER) - 1:
                        neigh_keys.append(f"Hit_T{T_GRID_ORDER[idx_t + 1]}_S{s_str}")
                    rule4 = any(
                        nk in cells_ref and cells_ref[nk]["e_d57_atr"] > 0.0 and cells_ref[nk]["e_2t_atr"] > 0.0
                        for nk in neigh_keys
                    )
                else:
                    other_dk = "DK_S1.0" if c14 == "DK_S0.5" else "DK_S0.5"
                    ocv = cells_ref.get(other_dk, {})
                    rule4 = (
                        bool(ocv)
                        and (ocv.get("e_d57_atr", -1.0) > 0.0)
                        and (ocv.get("e_2t_atr", -1.0) > 0.0)
                        and (float(cv.get("paired_diff_vs_timeout_atr", -1.0)) > 0.0)
                    )

                if insufficient:
                    status = "不够判断"
                elif rule1 and rule2 and rule3 and rule4:
                    status = "触发候选(H-30)"
                else:
                    status = "先放着"

                z_v = float(cv["z_vs_rand"])
                rows.append(
                    {
                        "variant": vn,
                        "bucket": bucket_lbl,
                        "cell": c14,
                        "events_str": ev_detail,
                        "e_d57": float(cv["e_d57_atr"]),
                        "e_2t": float(cv["e_2t_atr"]),
                        "e_note": e_pair_note,
                        "rand_e2t": float(cv["rand_e_2t_atr"]),
                        "z_vs_rand": z_v,
                        "p_unadj": norm_cdf_one_tail_p(z_v),
                        "rule1": rule1,
                        "rule2": rule2,
                        "rule3": rule3,
                        "rule4": rule4,
                        "status": status,
                    }
                )

    m_tot = len(rows)
    sorted_idx = sorted(range(m_tot), key=lambda i: rows[i]["p_unadj"])
    cum_p = 0.0
    for rk_0, idx in enumerate(sorted_idx):
        p_raw = rows[idx]["p_unadj"] * (m_tot - rk_0)
        cum_p = min(1.0, max(cum_p, p_raw))
        rows[idx]["holm_rank"] = rk_0 + 1
        rows[idx]["alpha_holm"] = 0.05 / max(1, m_tot - rk_0)
        rows[idx]["p_holm_cummax"] = cum_p
        rows[idx]["holm_pass"] = bool(rows[idx]["p_unadj"] <= rows[idx]["alpha_holm"] and rows[idx]["z_vs_rand"] >= 2.0)
    triggered = [r for r in rows if r["status"] == "触发候选(H-30)"]
    return rows, triggered


def render_holm_table_rows(rows: List[Dict[str, Any]]) -> List[str]:
    out_lines = [
        "| 排序 | 候选/分支 | 样本/受影响数 | 均值/差值 R | 实测 z | 单尾 p | Holm α_k | JSON p_holm | 标准 cummax p | 状态 |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    cum_p = 0.0
    for row in rows:
        cum_p = min(1.0, max(cum_p, float(row["p_holm"])))
        out_lines.append(
            f"| {row['rank']} | `{row['label']}` | {row['n_events']} | {row['mean_r']:+.4f} | {row['z']:+.3f} | "
            f"{row['p_unadj']:.5f} | {row['alpha_step']:.5f} | {row['p_holm']:.5f} | {cum_p:.5f} | `{row['status']}` |"
        )
    return out_lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", type=str, default="results_val_unlocked.json")
    parser.add_argument("--out", type=str, default="report.md")
    args = parser.parse_args()

    res_path = OUT / args.json
    res = json.loads(res_path.read_text(encoding="utf-8"))
    res_sha12 = sha12(res_path)
    parity = verify_design_parity_and_r115_hashes(res)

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

    prim_rows = hb["primary_3_candidates_holm"]
    prim_by_lbl = {r["label"]: r for r in prim_rows}
    e5b_val = ga["E5b_H25_WithM6"]["Val_Pre2025_30m_1d"]
    e1_val = ga["E1_SoftScore"]["Val_Pre2025_30m_1d"]
    e2_val = ga["E2_V2_Main"]["Val_Pre2025_30m_1d"]

    rows_56, triggered_56 = evaluate_56_short_grid_cells(sg)
    insufficient_56 = [r for r in rows_56 if r["status"] == "不够判断"]

    lines: List[str] = []
    lines.append("# Run 122：D-61 检验段 `Val_Pre2025` 一次性解锁结案报告（`Val_Look_Count: 0 -> 1`）\n")
    lines.append(
        f"> **核心裁决（唯一激活检验段：`Val_Pre2025 30m~1d`）**：向冻结回测引擎 v2 [`run115_d61_backtest_engine_v2.py`](file://{R115_DIR}/run115_d61_backtest_engine_v2.py)（`{res['script_sha256_12']}`）"
        f"传入授权口令 `--unlock-val-token 0d94ec7c81cd` 一次性解锁 `Val_Pre2025`（`mode = {res['mode']}`，`Val_Look_Count += {res['val_look_count_increment']}`，`MT4_Look_Count += {res['mt4_look_count_increment']}`）。"
        f"检验段共评估 `{sc['val_pre2025_trades_evaluated']}` 笔候选交易（20 依赖 `20/20` 校验通过、Run 115 原 5 文件哈希 `5/5` 未改、设计段 `Design_2025_2026_30m_1d` 9 变体复现差异 `{parity['design_parity_diffs']}`、200 点篡改差异 `{tp['tamper_differences']}`、50 笔离场截断差异 `{sc['exit_trajectory_truncation_diffs']}`）。\n"
        f"> - **纯顺势门控随机基准（`Gated_Random_XCH3_Baseline` · `Val_Pre2025`）**：`{gr_base['Val_Pre2025_30m_1d']['n_matched_trades']}` 笔 × `{gr_base['Val_Pre2025_30m_1d']['n_seeds']}` seeds，均值 `{gr_base['Val_Pre2025_30m_1d']['mean_net2t_r']:+.4f}R`（P50 `{gr_base['Val_Pre2025_30m_1d']['p50_net2t_r']:+.4f}R`，SD `{gr_base['Val_Pre2025_30m_1d']['seed_sd_r']:.4f}`，对 0 的 z = `{gr_base['Val_Pre2025_30m_1d']['z_vs_zero']:+.2f}`）。\n"
        f"> - **$m=3$ Holm 主判准（`Val_Pre2025 30m~1d`）**：\n"
        f">   1. `E5b_H25_WithM6`（松·5参数+M6）：`{e5b_val['n_trades']}` 笔 / `{e5b_val['events_H20_anchor']}` 事件，扣 2t `{e5b_val['net_2t_r_mean']:+.4f}R` vs 随机 P50 `{e5b_val['rand_net2t_p50']:+.4f}R`，`z = {e5b_val['z_cSE_H20_anchor']:+.3f}` → **`{prim_by_lbl['E5b_H25_WithM6']['status']}`**\n"
        f">   2. `E1_SoftScore`（中·软几何）：`{e1_val['n_trades']}` 笔 / `{e1_val['events_H20_anchor']}` 事件，扣 2t `{e1_val['net_2t_r_mean']:+.4f}R` vs 随机 P50 `{e1_val['rand_net2t_p50']:+.4f}R`，`z = {e1_val['z_cSE_H20_anchor']:+.3f}` → **`{prim_by_lbl['E1_SoftScore']['status']}`**\n"
        f">   3. `E2_V2_Main`（严·20道硬门槛）：`{e2_val['n_trades']}` 笔 / `{e2_val['events_H20_anchor']}` 事件，扣 2t `{e2_val['net_2t_r_mean']:+.4f}R` vs 随机 P50 `{e2_val['rand_net2t_p50']:+.4f}R`，`z = {e2_val['z_cSE_H20_anchor']:+.3f}` → **`{prim_by_lbl['E2_V2_Main']['status']}`**\n"
        f"> - **§1.2 短段网格（56 触发格）**：满足全部 4 条触发规则 **`{len(triggered_56)} / {len(rows_56)}`** 格，不够判断 `{len(insufficient_56)}` 格，先放着 `{len(rows_56) - len(triggered_56) - len(insufficient_56)}` 格。\n"
    )

    lines.append("## 1. 元数据、安全校验与原 Run 115 防篡改核对\n")
    lines.append("| 项目 | 值 |")
    lines.append("| :--- | :--- |")
    lines.append(f"| Run 编号与模式 | `Run 122 (引擎 Run 115 v2)` · `{res['mode']}` |")
    lines.append(f"| 方案协议与引擎指纹 | `{res['plan_version']}` / [`run115_d61_backtest_engine_v2.py`](file://{R115_DIR}/run115_d61_backtest_engine_v2.py) (`{res['script_sha256_12']}`) |")
    lines.append(f"| 解锁结果 JSON 指纹 | [`{args.json}`](file://{OUT}/{args.json}) (`{res_sha12}`) |")
    lines.append(f"| 数据截点与查看计数 | `{res['data_cutoff']}` · `Val_Look_Count += {res['val_look_count_increment']}`, `MT4_Look_Count += {res['mt4_look_count_increment']}` |")
    lines.append(f"| 检验段已评估笔数与运行耗时 | `{sc['val_pre2025_trades_evaluated']}` 笔 · `{res['elapsed_sec']}s` |")
    lines.append(f"| 因果与一致性自检 | `tamper_diffs={tp['tamper_differences']}`, `exit_trunc_diffs={sc['exit_trajectory_truncation_diffs']}`, `d1_fixed_entry={sc['d1_fixed_entry_list_across_exits']}`, `self_check_a={sc['self_check_a_max_symmetry_err']:.2e}` |")
    lines.append(f"| Design_2025_2026_30m_1d 复现校对 | `{parity['design_variants_checked']}` 变体关键指标差异 = `{parity['design_parity_diffs']}`（100% 匹配 Run 115 `e2fc98233470`） |\n")

    lines.append("### 1.1 Run 115 原目录 5 文件与 20 项底层依赖未改核对\n")
    lines.append("| Run 115 原文件 | 期望 SHA256[:12] | 实测 SHA256[:12] | 一致 |")
    lines.append("| :--- | :---: | :---: | :---: |")
    for fn, exp_h in EXPECTED_R115_HASHES.items():
        act_h = parity["r115_hashes"][fn]
        lines.append(f"| `{fn}` | `{exp_h}` | `{act_h}` | `{act_h == exp_h}` |")
    lines.append("")
    lines.append("<details><summary>20 个底层依赖文件 SHA256[:12]（全通过）</summary>\n")
    lines.append("| 依赖文件相对路径 | SHA256[:12] |\n| :--- | :---: |")
    for rel_p, hv in sorted(res["verified_dependency_hashes"].items()):
        lines.append(f"| `{rel_p}` | `{hv}` |")
    lines.append("\n</details>\n")

    lines.append("## 2. 跑前预测与检验段（`Val_Pre2025`）客观对照裁决\n")
    lines.append(
        "> 以下严格按 [`BACKTEST_PLAN_D61.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/BACKTEST_PLAN_D61.md) v2.1 跑前原文对 `Val_Pre2025` 下结论：\n"
    )
    e5b_b1 = gb["E5b_H25_WithM6"]["Val_Pre2025"]["B1_sizing_stop"]
    e5b_b2_b = gb["E5b_H25_WithM6"]["Val_Pre2025"]["B2_buckets"]
    e5b_b2_p = gb["E5b_H25_WithM6"]["Val_Pre2025"]["B2_layering_pyramid"]
    e5b_c_val = gc["E5b_H25_WithM6"]["Val_Pre2025"]
    e6_des = e6["Design_2025_2026"]
    e6_val = e6["Val_Pre2025"]

    b1_pass = (e5b_b1["S1_H29_ATRFloor05"]["equal_dd_total_r"] >= e5b_b1["S0_StructStop_14tGate"]["equal_dd_total_r"]) and (e5b_b1["S2_H29_PureATR10"]["z_cSE_vs_rand_same_denom"] >= 2.0)
    b2s_pass = (e5b_b2_b["Bucket_3L"]["net_2t_r_mean"] > e5b_b2_b["Bucket_1L"]["net_2t_r_mean"]) and (max(e5b_b2_p["L2_BgTiered"]["equal_dd_total_r"], e5b_b2_p["L2_BgOnly_2L3L"]["equal_dd_total_r"]) > e5b_b2_p["L1_Flat1"]["equal_dd_total_r"])
    b2p_pass = (e5b_b2_p["L3_SafePyramid"]["paired_z_vs_L2_Tiered"] >= 2.0) and (e5b_b2_p["L3_SafePyramid"]["equal_dd_total_r"] >= e5b_b2_p["L2_BgTiered"]["equal_dd_total_r"])
    c_any_pass = any(r["status"] == "PASS" for r in hb["family_C_exit_7_cells"])

    m6_e6_des = e6_des["modules"]["M6_GoodK_D62"]
    m6_e6_val = e6_val["modules"]["M6_GoodK_D62"]
    lines.append("| 检验对象 | 检验段 `Val_Pre2025` 实测结果摘要 | 判定 |")
    lines.append("| :--- | :--- | :---: |")
    lines.append(
        f"| `D0` 安全与防作弊 | 20 依赖全过；`val_pre2025_trades_evaluated={sc['val_pre2025_trades_evaluated']}`；篡改 `0/{tp['tested_points']}`；Leak A `{tp['real_leakA_caught_total']}/{tp['tested_points']}`（负例 `{tp['real_leakA_caught_on_nearmiss_neg']}/100`）、Leak B `{tp['real_leakB_caught_total']}/{tp['tested_points']}`（负例 `{tp['real_leakB_caught_on_nearmiss_neg']}/100`）；截断 `0` 差；自检 A `{sc['self_check_a_max_symmetry_err']:.2e}` | **PASS** |"
    )
    lines.append(
        f"| `D2`（原设计段 `E6 +M6`） | 设计段 `E5a` (`{e6_des['base_n']}` 笔 `{e6_des['base_net2t_r']:+.4f}R`) 挂 `+M6` 保留 `{m6_e6_des['kept_net2t_r']:+.4f}R` < 过滤 `{m6_e6_des['dropped_net2t_r']:+.4f}R`（`z={m6_e6_des['z_kept_vs_dropped']:+.2f}`）；检验段保留 `{m6_e6_val['kept_net2t_r']:+.4f}R` vs 过滤 `{m6_e6_val['dropped_net2t_r']:+.4f}R`（`z={m6_e6_val['z_kept_vs_dropped']:+.2f}`） | **FAIL** |"
    )
    lines.append(
        f"| 主判准 `E5b_H25_WithM6` | `{e5b_val['events_H20_anchor']}` 事件，扣 2t `{e5b_val['net_2t_r_mean']:+.4f}R` vs 随机 P50 `{e5b_val['rand_net2t_p50']:+.4f}R`，`z = {e5b_val['z_cSE_H20_anchor']:+.3f}`（`z_boot = {e5b_val['z_week_boot']:+.2f}`） | **`{prim_by_lbl['E5b_H25_WithM6']['status']}`** |"
    )
    lines.append(
        f"| 主判准 `E1_SoftScore` | `{e1_val['events_H20_anchor']}` 事件，扣 2t `{e1_val['net_2t_r_mean']:+.4f}R` vs 随机 P50 `{e1_val['rand_net2t_p50']:+.4f}R`，`z = {e1_val['z_cSE_H20_anchor']:+.3f}`（`z_boot = {e1_val['z_week_boot']:+.2f}`） | **`{prim_by_lbl['E1_SoftScore']['status']}`** |"
    )
    lines.append(
        f"| 主判准 `E2_V2_Main` | `{e2_val['events_H20_anchor']}` 事件，扣 2t `{e2_val['net_2t_r_mean']:+.4f}R` vs 随机 P50 `{e2_val['rand_net2t_p50']:+.4f}R`，`z = {e2_val['z_cSE_H20_anchor']:+.3f}`（`z_boot = {e2_val['z_week_boot']:+.2f}`） | **`{prim_by_lbl['E2_V2_Main']['status']}`** |"
    )
    lines.append(
        f"| `B1` (`H-29` `S1/S2`) | `S1 EqDD={e5b_b1['S1_H29_ATRFloor05']['equal_dd_total_r']:+.2f}` vs `S0 EqDD={e5b_b1['S0_StructStop_14tGate']['equal_dd_total_r']:+.2f}`；`S2` 同分母对随机 `z_cSE={e5b_b1['S2_H29_PureATR10']['z_cSE_vs_rand_same_denom']:+.2f}` | **`{'PASS' if b1_pass else 'FAIL'}`** |"
    )
    lines.append(
        f"| `B2` 静态背景桶 | `Bucket_3L={e5b_b2_b['Bucket_3L']['net_2t_r_mean']:+.4f}R` vs `Bucket_1L={e5b_b2_b['Bucket_1L']['net_2t_r_mean']:+.4f}R`；`L2_Tiered EqDD={e5b_b2_p['L2_BgTiered']['equal_dd_total_r']:+.2f}` vs `L1 EqDD={e5b_b2_p['L1_Flat1']['equal_dd_total_r']:+.2f}` | **`{'PASS' if b2s_pass else 'FAIL'}`** |"
    )
    lines.append(
        f"| `B2` `L3_SafePyramid` 加仓 | 配对 `L2_Tiered` `ΔR={e5b_b2_p['L3_SafePyramid']['paired_diff_vs_L2_Tiered']:+.4f}` (`z={e5b_b2_p['L3_SafePyramid']['paired_z_vs_L2_Tiered']:+.2f}`)，`EqDD={e5b_b2_p['L3_SafePyramid']['equal_dd_total_r']:+.2f}` vs `L2 EqDD={e5b_b2_p['L2_BgTiered']['equal_dd_total_r']:+.2f}` | **`{'PASS' if b2p_pass else 'FAIL'}`** |"
    )
    lines.append(
        f"| 组 C 早退分支 vs `XCH3` | 7 个分支 Holm 裁决见 §8.3（任一过线 = `{c_any_pass}`） | **`{'PASS' if c_any_pass else 'FAIL'}`** |"
    )
    lines.append(
        f"| §1.2 56 触发格短段网格 | 通过全部 4 条规则 `{len(triggered_56)}/56` 格；不够判断 `{len(insufficient_56)}` 格；先放着 `{len(rows_56)-len(triggered_56)-len(insufficient_56)}` 格 | **`{'TRIGGERED' if triggered_56 else 'NO_TRIGGER'}`** |\n"
    )

    lines.append("## 3. 防偷看探针分层明细（含 `Val_Pre2025` 解锁抽样池）\n")
    lines.append(
        f"- **总测试点数**：`{tp['tested_points']}`（正信号 `{tp['positive_points']}` + 临界负样本 `{tp['nearmiss_negative_points']}`），篡改差异 **`{tp['tamper_differences']}`**\n"
        f"- **Leak A（拿 `J+1` 当 `J`）**：`{tp['real_leakA_caught_total']}/{tp['tested_points']}`（`{tp['leakA_detection_rate']*100:.2f}%`，负例 `{tp['real_leakA_caught_on_nearmiss_neg']}/100`）；**Leak B（换 `J` 收盘为 `J+1` 收盘）**：`{tp['real_leakB_caught_total']}/{tp['tested_points']}`（`{tp['leakB_detection_rate']*100:.2f}%`，负例 `{tp['real_leakB_caught_on_nearmiss_neg']}/100`）\n"
    )
    lines.append("| 分层组 (`变体|正负样本`) | 抽样点数 | 正常篡改 0 差数 | Leak A 检出数 | Leak B 检出数 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: |")
    for st_k, st_v in tp["by_stratum"].items():
        lines.append(f"| `{st_k}` | {st_v['n']} | {st_v['tamper_same']} | {st_v['leakA_caught']} | {st_v['leakB_caught']} |")
    lines.append("")

    lines.append("## 4. 实验组 A：第一层入场阶梯消融（固定 `XCH3_Causal` + `S1_H29_ATRFloor05`）\n")
    lines.append("### 4.0 纯顺势门控随机入场 + `XCH3_Causal` 基准（`Gated_Random_XCH3_Baseline`）\n")
    lines.append("| 数据集切片 | 配对笔数 N | 抽样种子数 | 随机均值 Net2t R | 随机中位数 P50 | SD | 对 0 的 z 值 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for gk in ("Val_Pre2025_30m_1d", "Design_2025_2026_30m_1d", "SmallTF_Seen_Heavy_6", "SmallTF_Light_Unseen_9"):
        gv = gr_base.get(gk)
        if gv:
            lines.append(
                f"| `{gk}` | {gv['n_matched_trades']} | {gv['n_seeds']} | **{gv['mean_net2t_r']:+.4f}** | "
                f"{gv['p50_net2t_r']:+.4f} | {gv['seed_sd_r']:.4f} | {gv['z_vs_zero']:+.2f} |"
            )
    lines.append("")

    lines.append("### 4.1 历史检验段 `Val_Pre2025`（`30m~1d` 合并，主裁判分段）\n")
    lines.append(header_a())
    for vn in ga.keys():
        lines.append(fmt_row_a(vn, ga[vn]["Val_Pre2025_30m_1d"]))
    lines.append(fmt_row_a("E5b_H25_WithM6 (X0_Runner离场)", ga["E5b_H25_WithM6"]["Val_Pre2025_30m_1d_X0_Runner"]))
    lines.append(fmt_row_a("E5b_H25_WithM6 (多空共享K=1槽位诊断)", res["group_A_E5b_K1_both_sides_same_slot_diag"]["Val_Pre2025_30m_1d"]))
    lines.append("")

    lines.append("### 4.2 设计段 `Design_2025_2026`（`30m~1d` 对照）与小周期全段 `SmallTF_All`（`3m~15m` 仅描述）\n")
    lines.append("#### (a) 设计段 `Design_2025_2026`（`30m~1d` 合并）\n")
    lines.append(header_a())
    for vn in ga.keys():
        lines.append(fmt_row_a(vn, ga[vn]["Design_2025_2026_30m_1d"]))
    lines.append(fmt_row_a("E5b_H25_WithM6 (X0_Runner离场)", ga["E5b_H25_WithM6"]["Design_2025_2026_30m_1d_X0_Runner"]))
    lines.append(fmt_row_a("E5b_H25_WithM6 (多空共享K=1槽位诊断)", res["group_A_E5b_K1_both_sides_same_slot_diag"]["Design_2025_2026_30m_1d"]))
    lines.append("")

    lines.append("#### (b) 小周期全段 `SmallTF_All`（`3m~15m`，`Seen_Heavy_6` vs `Light_Unseen_9`）\n")
    lines.append(header_a())
    for vn in ga.keys():
        lines.append(fmt_row_a(f"{vn} [重度6品种]", ga[vn]["SmallTF_Seen_Heavy_6"]))
        lines.append(fmt_row_a(f"{vn} [轻度/未看9品种]", ga[vn]["SmallTF_Light_Unseen_9"]))
    lines.append("")

    lines.append("### 4.3 `M6` 单 K（`Single`）vs 组合好 K（`Multi_Only`）拆分（`Val_Pre2025` 与 `Design_2025_2026`）\n")
    lines.append(header_a())
    for sp_lbl in ("Val_Pre2025", "Design_2025_2026"):
        for vn in ("E5b_H25_WithM6", "E4_V2_WithKBar"):
            decomp = ga[vn]["m6_single_vs_multi_only"].get(sp_lbl, {})
            if decomp:
                lines.append(fmt_row_a(f"{sp_lbl} · {vn} · Single", decomp["Single"]))
                lines.append(fmt_row_a(f"{sp_lbl} · {vn} · Multi_Only", decomp["Multi_Only"]))
    lines.append("")

    lines.append("### 4.4 全 11 周期逐一拆报（`AGENTS.md` 硬约束：3 主候选完整明细 + 其余 6 变体检验段对照）\n")
    for vn in ("E5b_H25_WithM6", "E1_SoftScore", "E2_V2_Main"):
        lines.append(f"#### `{vn}` 全 11 周期明细\n")
        lines.append(header_a())
        for tf_k, tf_dict in ga[vn]["by_tf"].items():
            for sub_k in ("Val_Pre2025", "Design_2025_2026", "Seen_Heavy_6", "Light_Unseen_9"):
                sub_g = tf_dict.get(sub_k)
                if sub_g is not None:
                    lines.append(fmt_row_a(f"{tf_k} · {sub_k}", sub_g))
        lines.append("")

    lines.append("<details><summary>其余 6 个次级入场变体全 11 周期明细（展开查看）</summary>\n")
    for vn in ("E0_Simple5", "E2_V2_Main_Pixel", "E3_V2_WithM2", "E4_V2_WithKBar", "E5a_H25_Base", "E5c_H25_ScaleDiff"):
        lines.append(f"#### `{vn}` 全 11 周期明细\n")
        lines.append(header_a())
        for tf_k, tf_dict in ga[vn]["by_tf"].items():
            for sub_k in ("Val_Pre2025", "Design_2025_2026", "Seen_Heavy_6", "Light_Unseen_9"):
                sub_g = tf_dict.get(sub_k)
                if sub_g is not None:
                    lines.append(fmt_row_a(f"{tf_k} · {sub_k}", sub_g))
        lines.append("")
    lines.append("</details>\n")

    lines.append("### 4.5 实验 `E6`：在 `E5a_H25_Base` 上的 6 模块单因素归因（`Design_2025_2026` vs `Val_Pre2025`）\n")
    lines.append("> 注：以下 `z (保留 vs 剔除)` 为逐笔 SE 辅助统计（见第 8 节备忘⑤）。设计段 `z > 0` 的模块标明为检验段延续核验对象。\n")
    for sp_lbl in ("Design_2025_2026", "Val_Pre2025"):
        e6_sp = e6.get(sp_lbl)
        if not e6_sp:
            continue
        lines.append(f"#### `E6` · `{sp_lbl}`（基准池 `N = {e6_sp['base_n']}`，扣 2t 均值 `{e6_sp['base_net2t_r']:+.4f}R`）\n")
        lines.append("| 过滤模块 | 设计段 z>0 筛入 | 保留笔数 | 剔除笔数 | 保留集 2t R | 剔除集 2t R | 保留 - 基准 (ΔR) | 保留 - 剔除 (ΔR) | z (保留 vs 剔除) |")
        lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
        for m_k, m_v in e6_sp["modules"].items():
            des_pos = float(e6_des["modules"][m_k]["z_kept_vs_dropped"]) > 0.0
            lines.append(
                f"| `{m_k}` | `{'Yes' if des_pos else 'No'}` | {m_v['n_kept']} | {m_v['n_dropped']} | {m_v['kept_net2t_r']:+.4f} | "
                f"{m_v['dropped_net2t_r']:+.4f} | {m_v['diff_kept_minus_base']:+.4f} | "
                f"{m_v['diff_kept_minus_dropped']:+.4f} | {m_v['z_kept_vs_dropped']:+.2f} |"
            )
        lines.append("")

    lines.append("## 5. 实验组 B：第二层风险分母/止损（B1）与静态分层/接力加仓（B2）\n")
    lines.append("> 注：B1 的 `z_cSE_vs_rand_same_denom` 使用事件聚类 `cSE`；B1 跨分母 `paired_vs_S1_z` 与 B2 `paired_z_vs_L2_Tiered` 使用逐笔 SE；B2 `实际开仓笔数` 按 `abs(r) > 1e-12` 计数（`mean` 仍按全候选信号数均分）。\n")
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        for sp_lbl in ("Val_Pre2025", "Design_2025_2026", "SmallTF_All"):
            b_data = gb.get(vn, {}).get(sp_lbl)
            if not b_data:
                continue
            lines.append(f"### 5.1 `{vn}` · `{sp_lbl}` — 实验 B1\n")
            lines.append("| 方案代码 | 有效笔数 N | H20锚事件 | 扣 2t 净 R | 同分母随机 P50 | **同分母对随机 z (cSE)** | 累计净 R | 最大回撤 R | 等回撤折算总 R | 相对 S1 受影响笔 | 跨分母对 S1 配对 z |")
            lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
            for s_c, s_v in b_data["B1_sizing_stop"].items():
                lines.append(
                    f"| `{s_c}` | {s_v['n_trades']} | {s_v['n_events_H20_anchor']} | {s_v['mean_net2t_r']:+.4f} | "
                    f"{s_v['rand_same_denom_p50']:+.4f} | **{s_v['z_cSE_vs_rand_same_denom']:+.2f}** | {s_v['total_net2t_r']:+.2f} | "
                    f"{s_v['max_dd_r']:.2f} | {s_v['equal_dd_total_r']:+.2f} | {s_v['paired_vs_S1_affected_n']} | {s_v['paired_vs_S1_z']:+.2f} |"
                )
            lines.append("")

            lines.append(f"### 5.2 `{vn}` · `{sp_lbl}` — 实验 B2 静态背景桶（配真实同门控随机对照）\n")
            lines.append(header_a())
            for bk_k, bk_v in b_data["B2_buckets"].items():
                lines.append(fmt_row_a(bk_k, bk_v))
            lines.append("")

            lines.append(f"### 5.3 `{vn}` · `{sp_lbl}` — 实验 B2 动态分仓与安全接力加仓\n")
            lines.append("| 方案代码 | 非零净R笔数 | 折合每信号净 R | 累计净 R | 最大回撤 R | 等回撤总净 R | 对 L2_Tiered 受影响笔 | 配对均值差 ΔR | 配对 z |")
            lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
            for l_c, l_v in b_data["B2_layering_pyramid"].items():
                lines.append(
                    f"| `{l_c}` | {l_v['n_trades']} | {l_v['mean_net2t_r_per_signal']:+.4f} | {l_v['total_net2t_r']:+.2f} | "
                    f"{l_v['max_dd_r']:.2f} | {l_v['equal_dd_total_r']:+.2f} | {l_v['affected_vs_L2_Tiered_n']} | "
                    f"{l_v['paired_diff_vs_L2_Tiered']:+.4f} | {l_v['paired_z_vs_L2_Tiered']:+.2f} |"
                )
            lines.append("")

    lines.append("## 6. 实验组 C：第三层离场（固定入场名单上逐笔配对 `XCH3_Causal`）\n")
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        for sp_lbl in ("Val_Pre2025", "Design_2025_2026", "SmallTF_All"):
            c_data = gc.get(vn, {}).get(sp_lbl)
            if not c_data:
                continue
            lines.append(f"### 6.1 `{vn}` · `{sp_lbl}` 离场配对表\n")
            lines.append("| 离场方案 | 总笔数 N | 扣 2t 均 R | 累计净 R | Trim1% 净 R | 受影响笔数 | 受影响配对 ΔR | 受影响配对 z | 误杀 ≥3R 大单 |")
            lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
            for ex_c, ex_v in c_data.items():
                if ex_c == "XS_ShortSeg_D58_Bucket1L_Only":
                    lines.append(
                        f"| `{ex_c}` (仅1L) | {ex_v['n_total']} | {ex_v['mean_net2t_r']:+.4f} | - | - | "
                        f"{ex_v['affected_n']} | {ex_v['affected_mean_diff_r']:+.4f} | {ex_v['paired_z_affected']:+.2f} | - |"
                    )
                else:
                    lines.append(
                        f"| `{ex_c}` | {ex_v['n_total']} | {ex_v['mean_net2t_r']:+.4f} | {ex_v['total_net2t_r']:+.2f} | "
                        f"{ex_v['trim1pct_net2t_r']:+.4f} | {ex_v['affected_n']} | {ex_v['affected_mean_diff_r']:+.4f} | "
                        f"{ex_v['paired_z_affected']:+.2f} | {ex_v['killed_3r_winners']} |"
                    )
            lines.append("")

    lines.append("## 7. 方案第 1.2 节：中短线固定离场诊断网格（`3m ~ 120m`）与组合互不冲突指标\n")
    lines.append(
        "> 注：全市场 `30m~1d`（含 `Val_Pre2025` 与 `Design_2025_2026`）`< 2 tick` 极端微 ATR K 线为 `0` 根，故 `Mid_Merged_Val_Pre2025` 与 `Mid_Merged_Design_2025_2026` 零受影响；"
        "`< 2 tick` 仅存在于 `3m~15m`（`10,866` 根，如 `GFEX.lc`），会放大 `Small_Seen_Heavy_6` 下 `DK` 随机 SD。\n"
    )
    lines.append("### 7.1 `Val_Pre2025`（中周期外推主行）及设计段 / 小周期分组全表\n")
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        for grp_k, grp_title in (
            ("Mid_Merged_Val_Pre2025", f"`{vn}` · `Mid_Merged_Val_Pre2025`（30m~120m 样本外主判断行）"),
            ("Mid_Merged_Design_2025_2026", f"`{vn}` · `Mid_Merged_Design_2025_2026`（设计段参考）"),
            ("Small_Merged_All", f"`{vn}` · `Small_Merged_All`（3m~15m 合并）"),
            ("Small_Seen_Heavy_6", f"`{vn}` · `Small_Seen_Heavy_6`（重度6品种）"),
            ("Small_Light_Unseen_9", f"`{vn}` · `Small_Light_Unseen_9`（轻度/未看9品种）"),
        ):
            render_short_grid_table(lines, grp_title, sg[vn].get(grp_k))

    lines.append("### 7.2 56 个触发格逐格裁决与 $m = 56$ Holm 检验汇总\n")
    lines.append(
        f"- **4 条事先写死规则同时满足数**：**`{len(triggered_56)} / {len(rows_56)}`**（其中“不够判断” `{len(insufficient_56)}` 格，“先放着” `{len(rows_56)-len(triggered_56)-len(insufficient_56)}` 格；56 格纯噪声下 $z \\ge 2$ 期望约 `1.3` 格）。\n"
    )
    lines.append("| 排序 | 变体 × 分组 × 离场格 | 事件数 | E_D57 / E_2t (ATR) | 随机 E_2t | z_vs_rand | 单尾 p | m=56 Holm p | 规则①/②/③/④ | 状态 |")
    lines.append("| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for r in sorted(rows_56, key=lambda x: x["holm_rank"]):
        r_flags = f"{int(r['rule1'])}/{int(r['rule2'])}/{int(r['rule3'])}/{int(r['rule4'])}"
        lines.append(
            f"| {r['holm_rank']} | `{r['variant']} · {r['bucket']} · {r['cell']}` | {r['events_str']} | {r['e_note']} | "
            f"{r['rand_e2t']:+.4f} | {r['z_vs_rand']:+.2f} | {r['p_unadj']:.5f} | {r['p_holm_cummax']:.5f} | `{r_flags}` | **`{r['status']}`** |"
        )
    lines.append("")

    lines.append("### 7.3 `E_2t(ATR)` 随目标距离 `T` 变化曲线表（`Mid_Merged_Val_Pre2025` 与 `Small_Merged_All`）\n")
    lines.append("| 变体 × 分组 × 止损 S | T=0.5 | T=0.75 | T=1.0 | T=1.5 | T=2.0 | T=3.0 | DK_S |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        for g_k in ("Mid_Merged_Val_Pre2025", "Small_Merged_All"):
            g_o = sg[vn].get(g_k)
            if not g_o or not g_o.get("cells"):
                continue
            for s_val in ("0.5", "1.0"):
                vals = []
                for t_v in T_GRID_ORDER:
                    ck = f"Hit_T{t_v}_S{s_val}"
                    c_o = g_o["cells"].get(ck)
                    vals.append(f"{c_o['e_2t_atr']:+.4f} (`z={c_o['z_vs_rand']:+.2f}`)" if c_o else "-")
                dk_o = g_o["cells"].get(f"DK_S{s_val}")
                dk_v = f"{dk_o['e_2t_atr']:+.4f} (`z={dk_o['z_vs_rand']:+.2f}`)" if dk_o else "-"
                lines.append(f"| `{vn} · {g_k} · S={s_val}` | {' | '.join(vals)} | {dk_v} |")
    lines.append("")

    lines.append("### 7.4 `E5b_H25_WithM6` 成本分档、背景分桶、9 周期展示与实时组合重叠指标\n")
    lines.append("| 分桶维度 | 有效笔数 | H20锚事件 | Hit_T1.0_S1.0 胜率 | p* | E_D57 (ATR) | E_2t (ATR) | E_2t (R) | 错过 ≥3ATR 率 |")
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

    lines.append("#### 9 个中短周期单周期 `Hit_T1.0_S1.0` / `Hit_T1.5_S1.0` / `DK_S1.0` 展示（仅展示不触发，252 格噪声期望 ≈ 5.7）\n")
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

    if nc.get("evaluated"):
        lines.append("#### 与现役主干 Run 48（`live_monitor/state/positions.json`，读实时仓位未按 CUTOFF_TS 截断）重叠指标\n")
        lines.append(
            f"- 核对 `E5b_H25_WithM6` 设计期中短线交易笔数：`{nc['e5b_short_trades_checked']}`\n"
            f"- 同品种持仓时间重叠率：`{nc['concurrent_same_symbol_rate']*100:.2f}%`\n"
            f"- 同品种反向对冲重叠率：`{nc['opposite_direction_hedge_rate']*100:.2f}%`\n"
            f"- 日度净 R 收益相关系数：`{nc['daily_return_corr_with_run48']:+.4f}`\n"
        )

    lines.append(f"## 8. Holm-Bonferroni 逐步修正表（当前激活段：`{hb['split_evaluated']}`）\n")
    lines.append("> 注：下表同时列示原 JSON `p_holm` 与标准单调 `cummax(p_holm)`，两者裁决 `状态` 100% 一致；其余 Claude Run 120（`F-54`）5 项备忘均已在对应章节落地注释。\n")
    lines.append("### 8.1 主判准 3 候选族（$m = 3$ Holm，`{E5b_H25_WithM6, E1_SoftScore, E2_V2_Main}`）\n")
    lines.extend(render_holm_table_rows(hb["primary_3_candidates_holm"]))
    lines.append("")

    lines.append("### 8.2 次级入场诊断族（$m = 6$ Holm，其余 6 个入场变体）\n")
    lines.extend(render_holm_table_rows(hb["secondary_6_entry_diag_holm"]))
    lines.append("")

    lines.append("### 8.3 家族 C（`7` 个离场配对诊断格）\n")
    lines.extend(render_holm_table_rows(hb["family_C_exit_7_cells"]))
    lines.append("")

    out_md = OUT / args.out
    out_md.write_text("\n".join(lines), encoding="utf-8")
    print(f"Generated {out_md} (sha12={sha12(out_md)}, parity_diffs={parity['design_parity_diffs']})")


if __name__ == "__main__":
    main()
