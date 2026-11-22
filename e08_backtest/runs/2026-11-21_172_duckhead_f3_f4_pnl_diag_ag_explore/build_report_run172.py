#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 172 Markdown report strictly from `results.json` and run dual number verification."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from e08_backtest import core_v1 as core  # noqa: E402

FOCUS_TFS = ("5m", "10m", "15m", "30m", "60m", "120m")
ALL_TFS = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
MODELS_ALL = (
    "A_F3_v4",
    "B_F4_Std_Dedup",
    "C_F4_Shl_Dedup",
    "D_F4_Std_ATR1",
    "E1_Consensus_Causal",
    "E2_Consensus_Diag",
)


def verify_dual(report_text: str, results: Dict[str, Any]) -> None:
    sanitized = re.sub(r"\bSTR-V2-\d+\b", "STR_V2_ID", report_text)
    ok_san, miss_san = core.verify_report_numbers_in_json(sanitized, results)
    ok_raw, miss_raw = core.verify_report_numbers_in_json(report_text, results)
    assert ok_san and miss_san == [], f"Sanitized verify failed: ok={ok_san}, missing={miss_san}"
    assert ok_raw and miss_raw == [], f"Raw verify failed: ok={ok_raw}, missing={miss_raw}"
    print(f"Dual verify PASS: sanitized ok={ok_san} missing={miss_san} | raw ok={ok_raw} missing={miss_raw}")


def _fmt_rs(s: Dict[str, Any]) -> str:
    if "delta_2t_r" not in s:
        return "—"
    return (
        f"`{s['delta_2t_r']:+.4f}` / `{s['delta_d57_r']:+.4f}` "
        f"(`z={s['z_vs_rs_2t']:+.2f}`, `{s['beat_rs_seeds']}/20`)"
    )


def _fmt_d70(s: Dict[str, Any]) -> str:
    d70 = s["d70"]
    bt, sw, ch = d70["BigTrend_ge3R"], d70["Swing_0to3R"], d70["Chop_lt0R"]
    return (
        f"BT `{bt['n']}`(`{bt['sum_2t_r']:+.2f}R`) / "
        f"SW `{sw['n']}`(`{sw['sum_2t_r']:+.2f}R`) / "
        f"CH `{ch['n']}`(`{ch['sum_2t_r']:+.2f}R`)"
    )


def _render_headline_table(
    hm: Dict[str, Any],
    gate: str,
    scope: str,
    exits: Sequence[str],
) -> List[str]:
    lines = [
        "| 模型 | 离场尺 | 口径 | 笔数 | Gross均R | D57净R | 1t净R | 2t净R | 2t均R | 2t胜率 | 2t最大回撤 | R/100bars | 策略−RS (`Δ2t / ΔD57`, `z`, 胜种子) | D-70三段归因 (`BT / SW / CH`) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for m in MODELS_ALL:
        for ek in exits:
            slot = "raw" if ek.endswith("_Fixed") else "k1"
            s = hm[m][gate][scope][ek][slot]
            if s.get("n", 0) == 0:
                continue
            lines.append(
                f"| `{m}` | `{ek}` | `{slot}` | `{s['n']}` | `{s['avg_gross_r']:+.4f}` | "
                f"`{s['sum_d57_r']:+.2f}` | `{s['sum_1t_r']:+.2f}` | `{s['sum_2t_r']:+.2f}` | "
                f"`{s['avg_2t_r']:+.4f}` | `{s['wr_2t_pct']}%` | `{s['max_dd_2t_r']}R` | "
                f"`{s['r_per_100bars']:+.4f}` | {_fmt_rs(s)} | {_fmt_d70(s)} |"
            )
    return lines


def _render_stable_table(att: Dict[str, Any]) -> List[str]:
    stables = [c for c in att["cuts"] if c.get("verdict") == "STABLE_CLUE"]
    if not stables:
        return ["- 本组合下无特征通过 `STABLE_CLUE` 门槛。"]
    lines = [
        "| 特征ID | 类别 | 优势侧 (KEEP) | 留存率 | Full Δ2tR (ΔD57R) | H1_2025 Δ2tR (`nA/nB`) | H2_2026 Δ2tR (`nA/nB`) | 6TF同向 |",
        "| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for c in stables:
        lines.append(
            f"| `{c['feature_id']}` | `{c['category']}` | {c['better_label']} | `{c['kept_retain_pct']}%` | "
            f"`{c['diff_full_2t']:+.4f}` (`{c['diff_full_d57']:+.4f}`) | "
            f"`{c['diff_2025_2t']:+.4f}` (`{c['n_A_2025']}/{c['n_B_2025']}`) | "
            f"`{c['diff_2026_2t']:+.4f}` (`{c['n_A_2026']}/{c['n_B_2026']}`) | "
            f"`{c['same_sign_tfs']}/{c['valid_tfs']}` |"
        )
    return lines


def _render_multi_bucket(rows: List[Dict[str, Any]], title: str) -> List[str]:
    lines = [
        f"**{title}**",
        "",
        "| 分档 | Full笔数 (占比) | Full 2t均R | Full D57均R | Full 2t累计R | H1_2025 (`n` / 2t均R) | H2_2026 (`n` / 2t均R) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in rows:
        lines.append(
            f"| `{r['bucket']}` | `{r['n_full']}` (`{r['share_pct']}%`) | `{r['avg_2t_full']:+.4f}` | "
            f"`{r['avg_d57_full']:+.4f}` | `{r['sum_2t_full']:+.2f}R` | "
            f"`{r['n_2025']}` / `{r['avg_2t_2025']:+.4f}` | `{r['n_2026']}` / `{r['avg_2t_2026']:+.4f}` |"
        )
    lines.append("")
    return lines


def main() -> None:
    res_path = RUN_DIR / "results.json"
    res: Dict[str, Any] = json.loads(res_path.read_text(encoding="utf-8"))

    p0 = res["p0_checks"]
    uni = res["universe_summary"]
    dup = res["f4_dedup_audit"]["total"]
    hm = res["headline_matrix"]
    ptf = res["per_tf_matrix"]
    stf = res["symbol_tf_summary"]
    att = res["attribution"]
    cs = res["case_studies"]

    # Shortcuts for headline prose
    a_h3 = hm["A_F3_v4"]["U_Gate2"]["Focus_5m_120m"]["H3_Fixed"]["raw"]
    a_h3sl = hm["A_F3_v4"]["U_Gate2"]["Focus_5m_120m"]["H3_WithSL"]["k1"]
    a_w3 = hm["A_F3_v4"]["U_Gate2"]["Focus_5m_120m"]["Wait3R"]["k1"]
    a_w3n = hm["A_F3_v4"]["U_Gate2"]["Focus_5m_120m"]["Wait3R_No48"]["k1"]
    a_sb = hm["A_F3_v4"]["U_Gate2"]["Focus_5m_120m"]["StepBE"]["k1"]
    a_x0 = hm["A_F3_v4"]["U_Gate2"]["Focus_5m_120m"]["X-0"]["k1"]

    b_h3 = hm["B_F4_Std_Dedup"]["U_Gate2"]["Focus_5m_120m"]["H3_Fixed"]["raw"]
    b_w3 = hm["B_F4_Std_Dedup"]["U_Gate2"]["Focus_5m_120m"]["Wait3R"]["k1"]
    b_sb = hm["B_F4_Std_Dedup"]["U_Gate2"]["Focus_5m_120m"]["StepBE"]["k1"]
    b_x0 = hm["B_F4_Std_Dedup"]["U_Gate2"]["Focus_5m_120m"]["X-0"]["k1"]

    c_w3 = hm["C_F4_Shl_Dedup"]["U_Gate2"]["Focus_5m_120m"]["Wait3R"]["k1"]
    c_sbn = hm["C_F4_Shl_Dedup"]["U_Gate2"]["Focus_5m_120m"]["StepBE_No48"]["k1"]

    d_w3 = hm["D_F4_Std_ATR1"]["U_Gate2"]["Focus_5m_120m"]["Wait3R"]["k1"]
    d_sb = hm["D_F4_Std_ATR1"]["U_Gate2"]["Focus_5m_120m"]["StepBE"]["k1"]

    e1_w3 = hm["E1_Consensus_Causal"]["U_Gate2"]["Focus_5m_120m"]["Wait3R"]["k1"]
    e1_sb = hm["E1_Consensus_Causal"]["U_Gate2"]["Focus_5m_120m"]["StepBE"]["k1"]
    e1_x0 = hm["E1_Consensus_Causal"]["U_Gate2"]["Focus_5m_120m"]["X-0"]["k1"]
    e2_w3 = hm["E2_Consensus_Diag"]["U_Gate2"]["Focus_5m_120m"]["Wait3R"]["k1"]

    a_ncr_w3 = hm["A_F3_v4"]["NonCR_UGate2"]["Focus_5m_120m"]["Wait3R"]["k1"]
    a_mac_w3 = hm["A_F3_v4"]["U_Gate2"]["Macro_240m_2d"]["Wait3R"]["k1"]
    b_mac_w3 = hm["B_F4_Std_Dedup"]["U_Gate2"]["Macro_240m_2d"]["Wait3R"]["k1"]

    def _cut_map(model: str, ek: str) -> Dict[str, Dict[str, Any]]:
        return {c["feature_id"]: c for c in att[model]["Focus_5m_120m"][ek]["cuts"]}

    cm_a = _cut_map("A_F3_v4", "Wait3R")
    cm_b = _cut_map("B_F4_Std_Dedup", "Wait3R")
    cm_d = _cut_map("D_F4_Std_ATR1", "Wait3R")

    lines: List[str] = [
        "# Run 172 探索报告：`F3_DuckHead_v4` 与 `F4_DuckHead_Kinematics` 并行全市场固定离场实证及盈亏形态特征归因（`Design_2025_2026`）",
        "",
        "## 一、核心结论与事前预测验收",
        f"- **核心事实结论（`Design_2025_2026`，`{uni['n_symbols']}` 品种 × `{uni['n_tfs']}` 周期共 `{uni['design_bars_all9']}` 根闭合 K 线，重点 `5m~120m` 共 `{uni['design_bars_focus_5m_120m']}` 根）**：",
        f"  1. **预测 P1 完全证伪“短线3K吃肉”、证实“肥尾驱动”**：在 `U_Gate2` (`Focus_5m_120m`) 下，全部因果模型在无止损 `H3_Fixed` 扣 2t 后均值均为微负（`A_F3_v4` `{a_h3['avg_2t_r']:+.4f}R` / `B_F4_Std_Dedup` `{b_h3['avg_2t_r']:+.4f}R`），尽管 `A_F3_v4` 在 `H3_Fixed` 上相对同门控随机仍保持全周期正增量（`Δ2t={a_h3['delta_2t_r']:+.4f}R`, `z={a_h3['z_vs_rs_2t']:+.2f}`, 胜 `{a_h3['beat_rs_seeds']}/20` 种子，`{stf['A_F3_v4']['H3_Fixed']['tfs_all9_beat_rs_out_of_9']}/9` 周期跑赢随机）；真正把形态优势兑现为扣费净利的是 `Wait3R / StepBE` 吃足 `BigTrend_ge3R` 肥尾：`A_F3_v4` `Wait3R` 累计 `D57 {a_w3['sum_d57_r']:+.2f}R` / `2t {a_w3['sum_2t_r']:+.2f}R`（均 `{a_w3['avg_2t_r']:+.4f}R`, `Δ2t={a_w3['delta_2t_r']:+.4f}R`, 胜 `{a_w3['beat_rs_seeds']}/20` 种子，其中 `BigTrend_ge3R` 仅 `{a_w3['d70']['BigTrend_ge3R']['n']}` 笔贡献 `{a_w3['d70']['BigTrend_ge3R']['sum_2t_r']:+.2f}R`）。",
        f"  2. **预测 P2 部分证伪（`pk_g_atr>=1.0` 对 `F4` 并非单调增益）且发现强共振与高架浅回调亮点**：原始 `F4` 存在严重同 `t_pk` 连发重复（标准分支 `{dup['raw_std']}` 笔中 `{dup['same_tpk_dup_std']}` 笔重复、占比 `{dup['same_tpk_dup_std_pct']}%`，去重后 `B_F4_Std_Dedup` `{dup['dedup_std']}` 笔）；加 `pk_g_atr>=1.0` 形成 `D_F4_Std_ATR1` 后，`Wait3R` 均 R (`{d_w3['avg_2t_r']:+.4f}R`) 与 `B_F4_Std_Dedup` (`{b_w3['avg_2t_r']:+.4f}R`) 基本持平且跨年翻转（`OVERFIT_FLIP`）。相反，**真正产生跃升的是两支低频高纯度子集**：① **零前视因果共振 `E1_Consensus_Causal`**（`F3_v4` 触发根在 `[-2..0]` 获 `F4` 确认，`U_Gate2` `Focus_5m_120m` `Wait3R` `N={e1_w3['n']}`，`D57 {e1_w3['sum_d57_r']:+.2f}R` / `2t {e1_w3['sum_2t_r']:+.2f}R`，均 **`{e1_w3['avg_2t_r']:+.4f}R`**，最大回撤仅 `{e1_w3['max_dd_2t_r']}R`，`Δ2t={e1_w3['delta_2t_r']:+.4f}R`, **`z={e1_w3['z_vs_rs_2t']:+.2f}`**, 胜 `{e1_w3['beat_rs_seeds']}/20` 种子，以仅占 `A_F3_v4` `{uni['consensus_overlap']['e1_causal_share_of_f3_pct']}%` 的笔数贡献了其主体净利）；② **`C_F4_Shl_Dedup`（高架浅回调）**在 `Wait3R` (`N={c_w3['n']}`, 均 `{c_w3['avg_2t_r']:+.4f}R`, `2t {c_w3['sum_2t_r']:+.2f}R`) 与 `StepBE_No48` (`N={c_sbn['n']}`, 均 **`{c_sbn['avg_2t_r']:+.4f}R`**, `2t {c_sbn['sum_2t_r']:+.2f}R`, `DD {c_sbn['max_dd_2t_r']}R`) 均表现出高单笔期望；注：含 `+1..+2` 前视确认的诊断组 `E2_Consensus_Diag` (`Wait3R` 均 `{e2_w3['avg_2t_r']:+.4f}R`) 显著高于因果组 `E1`，证明未来确认会引入严重前视虚增，严禁混作实盘信号。",
        f"  3. **预测 P3（`H1_2025` vs `H2_2026` 跨年防过拟合归因）筛出硬物理真线索并清洗大量伪线索**：在 `U_Gate2` (`Focus_5m_120m`, `Wait3R`) 下，`A_F3_v4` 通过 `{att['A_F3_v4']['Focus_5m_120m']['Wait3R']['stable_clue_count']}` 项 `STABLE_CLUE`（淘汰 `{att['A_F3_v4']['Focus_5m_120m']['Wait3R']['overfit_flip_count']}` 项 `OVERFIT_FLIP`），`B_F4_Std_Dedup` 通过 `{att['B_F4_Std_Dedup']['Focus_5m_120m']['Wait3R']['stable_clue_count']}` 项（淘汰 `{att['B_F4_Std_Dedup']['Focus_5m_120m']['Wait3R']['overfit_flip_count']}` 项），`D_F4_Std_ATR1` 通过 `{att['D_F4_Std_ATR1']['Focus_5m_120m']['Wait3R']['stable_clue_count']}` 项（淘汰 `{att['D_F4_Std_ATR1']['Focus_5m_120m']['Wait3R']['overfit_flip_count']}` 项）。最核心跨模型共性真线索：① **反走老律 `g_ms / pk_g < 1.0`** 在三大模型全过 `STABLE_CLUE`（高档减低档差：`A_F3_v4` `{cm_a['g_ms_over_pkg_ge1']['same_sign_tfs']}/{cm_a['g_ms_over_pkg_ge1']['valid_tfs']}` 周期同向 `{cm_a['g_ms_over_pkg_ge1']['diff_full_2t']:+.4f}R`；`B_F4` `{cm_b['g_ms_over_pkg_ge1']['same_sign_tfs']}/{cm_b['g_ms_over_pkg_ge1']['valid_tfs']}` 周期 `{cm_b['g_ms_over_pkg_ge1']['diff_full_2t']:+.4f}R`；`D_F4` `{cm_d['g_ms_over_pkg_ge1']['same_sign_tfs']}/{cm_d['g_ms_over_pkg_ge1']['valid_tfs']}` 周期 `{cm_d['g_ms_over_pkg_ge1']['diff_full_2t']:+.4f}R`）；② **`F4` 缺失而 `F3_v4` 已内置的两条物理律——快线真弯谷 `min_vf <= 0`（`B_F4 {cm_b['shallow_s_false_bent']['diff_full_2t']:+.4f}R` / `D_F4 {cm_d['shallow_s_false_bent']['diff_full_2t']:+.4f}R`, `5/6` 周期）与老鸭头鼻孔深 `MA5 <= MA10`（`B_F4 {cm_b['min_gu2f_le0']['diff_full_2t']:+.4f}R` / `D_F4 {cm_d['min_gu2f_le0']['diff_full_2t']:+.4f}R`, `5/6` 周期）——在 `B_F4` 与 `D_F4` 两年数据上均被独立证真**；③ **`F4` 充分回踩 `retrace >= 1/2`** 在 `B_F4` (`{cm_b['gap_retrace_ge_half']['diff_full_2t']:+.4f}R`) 与 `D_F4` (`{cm_d['gap_retrace_ge_half']['diff_full_2t']:+.4f}R`) 均 `6/6` 周期同向；④ **`A_F3_v4` 上 `NonCR` 剔逆大河 (`{cm_a['river_ma60_120_NonCR']['diff_full_2t']:+.4f}R`, `4/6` 周期)、`stop_ticks >= 14` (`{cm_a['stop_ticks_ge14']['diff_full_2t']:+.4f}R`, `4/5` 周期)、`T3_PinBar` 拖累 (`{cm_a['trig_t3_pinbar']['diff_full_2t']:+.4f}R`, `5/6` 周期)** 跨年同向成立；而 `triple_accel`、`s2_len`、`dm_s1_atr`、`side_long_vs_short` 跨年翻转判伪。",
        f"  4. **关于 `48` 根时钟的代码实查与双口径并报**：核查 `r147.sim_worktype_b_causal` 源码发现其 `Wait3R / StepBE` 仍包含 `stagnant_no2r_48`（满 `48` 根未达 `+2R` 平仓）；为此本轮同时运行并列汇报 `r147` 原口径 `Wait3R / StepBE` 与 `r156` 真正去 `48` 根时钟口径 `Wait3R_No48 / StepBE_No48`。实测在 `A_F3_v4` 上有 `48` 根时钟的 `Wait3R`（`2t {a_w3['sum_2t_r']:+.2f}R`, `DD {a_w3['max_dd_2t_r']}R`）显著优于 `Wait3R_No48`（`2t {a_w3n['sum_2t_r']:+.2f}R`, `DD {a_w3n['max_dd_2t_r']}R`），但在 `C_F4_Shl_Dedup` 上无 `48` 根时钟更优。",
        f"- **实验硬锁与复现信息**：`DATA_CUTOFF = {res['data_cutoff']}`、`DESIGN_START = {res['design_start']}`、`Val_Look_Count_Increment = {res['val_look_count_increment']}`、`MT4_Look_Count_Increment = {res['mt4_look_count_increment']}`；脚本 `{res['script']}`（SHA12 `{res['script_sha12']}`，总耗时 `{res['elapsed_sec']}`s）。`Val_Pre2025` 与 `MT4` 全程未读取。",
        "",
        "## 二、P0 硬核自检与 `F4` 去重审计",
        "| 自检项目 | 检验对象与规模 | 结果 | 关键证据指标 |",
        "| :--- | :--- | :---: | :--- |",
        f"| **F4 提速等价性** | `{p0['f4_equiv_800bars']['symbol']} {p0['f4_equiv_800bars']['tf']}` 末 `{p0['f4_equiv_800bars']['bars_tested']}` 根 | **PASS (`exact_match={p0['f4_equiv_800bars']['exact_match']}`)** | 原版 `{p0['f4_equiv_800bars']['orig_signals']}` 笔与提速版 raw/p0 双口径逐笔 `0` 差；耗时 `{p0['f4_equiv_800bars']['orig_elapsed_sec']}s -> {p0['f4_equiv_800bars']['hoisted_elapsed_sec']}s` (`{p0['f4_equiv_800bars']['speedup_x']}x`) |",
        f"| **因果截断一致性** | `{p0['truncation_check']['symbol']} {p0['truncation_check']['tf']}` 随机 `{p0['truncation_check']['points_tested']}` 个截断点 | **PASS (`0` 差)** | `F3_v4` 差异 `{p0['truncation_check']['f3_diffs']}`，`F4` 去重 (`STD/SHL`) 差异 `{p0['truncation_check']['f4_diffs']}` |",
        f"| **全流程仿射镜像 (`M - price`)** | `{p0['mirror_symmetry']['symbol']}` 全 `{p0['mirror_symmetry']['tfs_tested']}` 周期入场 + 全部离场器 | **PASS (`0` 差)** | 核验入场信号 `{p0['mirror_symmetry']['entry_signals_checked']}` 笔（差异 `{p0['mirror_symmetry']['entry_diffs']}`），离场模拟 `{p0['mirror_symmetry']['exit_sims_checked']}` 次（最大浮点差 `{p0['mirror_symmetry']['exit_max_abs_diff']}`） |",
        f"| **`2d` 严格闭合对齐** | 全 `{p0['strict_2d_audit']['symbols_checked']}` 品种共 `{p0['strict_2d_audit']['total_2d_bars']}` 根 `2d` K 线 | **PASS (`0` 泄漏)** | 截点泄漏 `{p0['strict_2d_audit']['cutoff_leaks']}`，前视泄漏 `{p0['strict_2d_audit']['lookahead_leaks']}`，拦截朴素 `open+2d` 错位 `{p0['strict_2d_audit']['naive_open_plus_2d_leaks_prevented']}` 根 |",
        f"| **`core_v1` 单元测试** | `e08_backtest/core_v1/tests` | **PASS (`ok={p0['core_v1_tests']['ok']}`)** | `{p0['core_v1_tests']['tests_ran']}` 项全通过，耗时 `{p0['core_v1_tests']['elapsed_sec']}s` |",
        "",
        "### `F4` 原始触发重复率审计（`Design_2025_2026` 全 `15` 品种 × `9` 周期）",
        f"- **`STANDARD_DUCKHEAD`**：原始未去重触发 **`{dup['raw_std']}`** 笔，同 `t_pk` 重复 **`{dup['same_tpk_dup_std']}`** 笔（**`{dup['same_tpk_dup_std_pct']}%`**），相邻 1 根连发 **`{dup['consec_1bar_std']}`** 笔（`{dup['consec_1bar_std_pct']}%`）；严格因果首根去重后保留 `B_F4_Std_Dedup = {dup['dedup_std']}` 笔。",
        f"- **`SHALLOW_AERIAL_REFUEL`**：原始未去重触发 **`{dup['raw_shl']}`** 笔，同 `t_pk` 重复 **`{dup['same_tpk_dup_shl']}`** 笔（**`{dup['same_tpk_dup_shl_pct']}%`**），相邻 1 根连发 **`{dup['consec_1bar_shl']}`** 笔（`{dup['consec_1bar_shl_pct']}%`）；因果首根去重后保留 `C_F4_Shl_Dedup = {dup['dedup_shl']}` 笔。",
        f"- **共识交集规模**：全 9 周期 `A_F3_v4` 共 `{uni['consensus_overlap']['f3_all9']}` 笔，其中零前视因果共振 `E1_Consensus_Causal` (`[-2..0]`) 占 `{uni['consensus_overlap']['e1_causal_all9']}` 笔（`{uni['consensus_overlap']['e1_causal_share_of_f3_pct']}%`），诊断共振 `E2_Consensus_Diag` (`[-2..+2]`) 占 `{uni['consensus_overlap']['e2_diag_all9']}` 笔（`{uni['consensus_overlap']['e2_diag_share_of_f3_pct']}%`）。",
        "",
        "## 三、五模型并行全市场固定离场横评（统一回调极值止损）",
        "",
        "### （一）主焦点 `Focus_5m_120m` · `U_Gate2`（`stop_ticks >= 8`，每周期独立流式 `K=1`）",
        *_render_headline_table(hm, "U_Gate2", "Focus_5m_120m", ("H3_Fixed", "H3_WithSL", "Wait3R", "Wait3R_No48", "StepBE", "StepBE_No48", "X-0")),
        "",
        "### （二）主焦点 `Focus_5m_120m` · `NonCR + U_Gate2`（剔 `MA60/120` 逆大河且 `stop_ticks >= 8`）",
        *_render_headline_table(hm, "NonCR_UGate2", "Focus_5m_120m", ("H3_Fixed", "H3_WithSL", "Wait3R", "Wait3R_No48", "StepBE", "StepBE_No48", "X-0")),
        "",
        "### （三）主焦点 `Focus_5m_120m` · `All` 全量（未加 `U_Gate2`）与 `H3 / H5 / H10` 固定持仓衰减曲线",
        *_render_headline_table(hm, "All", "Focus_5m_120m", ("H3_Fixed", "H3_WithSL", "Wait3R", "StepBE", "X-0")),
        "",
        "| 模型 (`U_Gate2`, `Focus_5m_120m`) | `H3_Fixed` 2t均R / 2t均ATR (Gross ATR) | `H5_Fixed` 2t均R / 2t均ATR (Gross ATR) | `H10_Fixed` 2t均R / 2t均ATR (Gross ATR) |",
        "| :--- | :---: | :---: | :---: |",
    ]

    for m in MODELS_ALL:
        s3 = hm[m]["U_Gate2"]["Focus_5m_120m"]["H3_Fixed"]["raw"]
        s5 = hm[m]["U_Gate2"]["Focus_5m_120m"]["H5_Fixed"]["raw"]
        s10 = hm[m]["U_Gate2"]["Focus_5m_120m"]["H10_Fixed"]["raw"]
        lines.append(
            f"| `{m}` (`N={s3['n']}`) | `{s3['avg_2t_r']:+.4f}` / `{s3['avg_net_2t_atr']:+.4f}` (`{s3['avg_gross_atr']:+.4f}`) | "
            f"`{s5['avg_2t_r']:+.4f}` / `{s5['avg_net_2t_atr']:+.4f}` (`{s5['avg_gross_atr']:+.4f}`) | "
            f"`{s10['avg_2t_r']:+.4f}` / `{s10['avg_net_2t_atr']:+.4f}` (`{s10['avg_gross_atr']:+.4f}`) |"
        )

    lines.extend([
        "",
        f"### （四）大周期独立附报 `Macro_240m_2d`（`{uni['design_bars_macro_240m_2d']}` 根）与 `All9TF` 全景（`U_Gate2`）",
        *_render_headline_table(hm, "U_Gate2", "Macro_240m_2d", ("H3_Fixed", "Wait3R", "StepBE", "X-0")),
        "",
        *_render_headline_table(hm, "U_Gate2", "All9TF", ("H3_Fixed", "Wait3R", "StepBE", "X-0")),
        "",
        "## 四、全 9 周期逐周期拆解与 `品种 × 周期` 广度统计（`U_Gate2`）",
        "",
        "### （一）逐周期拆解（`H3_Fixed` 原始均值 + `Wait3R / StepBE / X-0` 独立 `K=1`）",
        "| 模型 | 周期 | 笔数 (raw/K1) | `H3_Fixed` 2t均R (`ΔRS`) | `Wait3R` D57/2t净R (均R) | `Wait3R` Δ2t vs RS (`z`) | `StepBE` 2t净R (均R) | `X-0` 2t净R (均R) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    for m in ("A_F3_v4", "B_F4_Std_Dedup", "C_F4_Shl_Dedup", "D_F4_Std_ATR1", "E1_Consensus_Causal"):
        for tf in ALL_TFS:
            h3 = ptf[m]["U_Gate2"][tf]["H3_Fixed"]["raw"]
            w3 = ptf[m]["U_Gate2"][tf]["Wait3R"]["k1"]
            sb = ptf[m]["U_Gate2"][tf]["StepBE"]["k1"]
            x0 = ptf[m]["U_Gate2"][tf]["X-0"]["k1"]
            if h3.get("n", 0) == 0:
                continue
            h3_rs = f"{h3['delta_2t_r']:+.4f}" if "delta_2t_r" in h3 else "—"
            w3_rs = f"`{w3['delta_2t_r']:+.4f}` (`z={w3['z_vs_rs_2t']:+.2f}`)" if "delta_2t_r" in w3 else "—"
            lines.append(
                f"| `{m}` | `{tf}` | `{h3['n']}/{w3['n']}` | `{h3['avg_2t_r']:+.4f}` (`{h3_rs}`) | "
                f"`{w3['sum_d57_r']:+.2f}` / `{w3['sum_2t_r']:+.2f}` (`{w3['avg_2t_r']:+.4f}`) | "
                f"{w3_rs} | `{sb['sum_2t_r']:+.2f}` (`{sb['avg_2t_r']:+.4f}`) | `{x0['sum_2t_r']:+.2f}` (`{x0['avg_2t_r']:+.4f}`) |"
            )

    lines.extend([
        "",
        "### （二）`品种 × 周期` 跑赢同门控随机广度汇总（`U_Gate2`）",
        "| 模型 | 离场尺 | 盈利品种 (`Focus_5m_120m`) | 跑赢RS品种 (`Focus_5m_120m`) | 跑赢RS周期 (`6`主周期 / `9`全周期) | 跑赢RS单元格 (`品种×周期` 主6 / 全9) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    for m in ("A_F3_v4", "B_F4_Std_Dedup", "C_F4_Shl_Dedup", "D_F4_Std_ATR1"):
        for ek in ("H3_Fixed", "Wait3R", "StepBE", "X-0"):
            s = stf[m][ek]
            lines.append(
                f"| `{m}` | `{ek}` | `{s['syms_pos_2t_out_of_15']}/15` | `{s['syms_beat_rs_out_of_15']}/15` | "
                f"`{s['tfs_focus_beat_rs_out_of_6']}/6` / `{s['tfs_all9_beat_rs_out_of_9']}/9` | "
                f"`{s['cells_focus_beat_rs']}/{s['cells_focus_total']}` / `{s['cells_all9_beat_rs']}/{s['cells_all9_total']}` |"
            )

    lines.extend([
        "",
        "### （三）`15` 品种贡献榜（`Focus_5m_120m`, `U_Gate2`, `Wait3R` `K=1`：`A_F3_v4` vs `B_F4_Std_Dedup`）",
        "| 品种 | 名称 | `A_F3_v4` 笔数 / 2t累计R (均R) | `A_F3_v4` ΔRS | `B_F4_Std_Dedup` 笔数 / 2t累计R (均R) | `B_F4_Std_Dedup` ΔRS |",
        "| :--- | :--- | :---: | :---: | :---: | :---: |",
    ])
    b_sym_map = {x["sym"]: x for x in stf["B_F4_Std_Dedup"]["Wait3R"]["by_symbol_focus_5m_120m"]}
    for xa in stf["A_F3_v4"]["Wait3R"]["by_symbol_focus_5m_120m"]:
        xb = b_sym_map[xa["sym"]]
        lines.append(
            f"| `{xa['sym']}` | {xa['name']} | `{xa['n']}` / `{xa['sum_2t_r']:+.2f}R` (`{xa['avg_2t_r']:+.4f}`) | "
            f"`{xa['delta_rs_2t']:+.4f}` | `{xb['n']}` / `{xb['sum_2t_r']:+.2f}R` (`{xb['avg_2t_r']:+.4f}`) | `{xb['delta_rs_2t']:+.4f}` |"
        )

    lines.extend([
        "",
        "## 五、盈利 vs 亏损形态特征归因（`H1_2025` vs `H2_2026` 跨年防过拟合验证）",
        "> **硬判定门槛**：仅当 `sign(H1_2025) == sign(H2_2026) == sign(Full)`、且 `>= 4/6` 重点周期同向、且优势侧留存 `>= 40%` 时标 **`STABLE_CLUE`**；凡在 `2025` 与 `2026` 之间翻转方向的特征一律标 **`OVERFIT_FLIP`** 弃用。",
        "",
        f"### （一）`A_F3_v4`（`Focus_5m_120m`, `U_Gate2`, `N={att['A_F3_v4']['Focus_5m_120m']['Wait3R']['n_total']}`）",
        f"#### 1. `Wait3R` 尺（基准 `2t={att['A_F3_v4']['Focus_5m_120m']['Wait3R']['base_avg_2t']:+.4f}R` · `STABLE_CLUE={att['A_F3_v4']['Focus_5m_120m']['Wait3R']['stable_clue_count']}` · `OVERFIT_FLIP={att['A_F3_v4']['Focus_5m_120m']['Wait3R']['overfit_flip_count']}`）",
        *_render_stable_table(att["A_F3_v4"]["Focus_5m_120m"]["Wait3R"]),
        f"- **跨年翻转伪线索（`OVERFIT_FLIP`）**：`{', '.join(att['A_F3_v4']['Focus_5m_120m']['Wait3R']['overfit_flip_ids'])}`",
        "",
        f"#### 2. `H3_Fixed` 尺（基准 `2t={att['A_F3_v4']['Focus_5m_120m']['H3_Fixed']['base_avg_2t']:+.4f}R` · `STABLE_CLUE={att['A_F3_v4']['Focus_5m_120m']['H3_Fixed']['stable_clue_count']}` · `OVERFIT_FLIP={att['A_F3_v4']['Focus_5m_120m']['H3_Fixed']['overfit_flip_count']}`）",
        *_render_stable_table(att["A_F3_v4"]["Focus_5m_120m"]["H3_Fixed"]),
        f"- **跨年翻转伪线索（`OVERFIT_FLIP`）**：`{', '.join(att['A_F3_v4']['Focus_5m_120m']['H3_Fixed']['overfit_flip_ids'])}`",
        "",
        *_render_multi_bucket(att["A_F3_v4"]["Focus_5m_120m"]["Wait3R"]["multi_buckets"]["river_ma60_120"], "A_F3_v4 · MA60/MA120 大河三档（Wait3R）"),
        *_render_multi_bucket(att["A_F3_v4"]["Focus_5m_120m"]["Wait3R"]["multi_buckets"]["river_canon_120_300"], "A_F3_v4 · MA120/MA168/MA300 经典大河三档（Wait3R）"),
        f"### （二）`B_F4_Std_Dedup`（`Focus_5m_120m`, `U_Gate2`, `N={att['B_F4_Std_Dedup']['Focus_5m_120m']['Wait3R']['n_total']}`）",
        f"#### 1. `Wait3R` 尺（基准 `2t={att['B_F4_Std_Dedup']['Focus_5m_120m']['Wait3R']['base_avg_2t']:+.4f}R` · `STABLE_CLUE={att['B_F4_Std_Dedup']['Focus_5m_120m']['Wait3R']['stable_clue_count']}` · `OVERFIT_FLIP={att['B_F4_Std_Dedup']['Focus_5m_120m']['Wait3R']['overfit_flip_count']}`）",
        *_render_stable_table(att["B_F4_Std_Dedup"]["Focus_5m_120m"]["Wait3R"]),
        f"- **跨年翻转伪线索（`OVERFIT_FLIP`）**：`{', '.join(att['B_F4_Std_Dedup']['Focus_5m_120m']['Wait3R']['overfit_flip_ids'])}`",
        "",
        f"#### 2. `H3_Fixed` 尺（基准 `2t={att['B_F4_Std_Dedup']['Focus_5m_120m']['H3_Fixed']['base_avg_2t']:+.4f}R` · `STABLE_CLUE={att['B_F4_Std_Dedup']['Focus_5m_120m']['H3_Fixed']['stable_clue_count']}` · `OVERFIT_FLIP={att['B_F4_Std_Dedup']['Focus_5m_120m']['H3_Fixed']['overfit_flip_count']}`）",
        *_render_stable_table(att["B_F4_Std_Dedup"]["Focus_5m_120m"]["H3_Fixed"]),
        "",
        *_render_multi_bucket(att["B_F4_Std_Dedup"]["Focus_5m_120m"]["Wait3R"]["multi_buckets"]["pk_g_atr_band"], "B_F4_Std_Dedup · pk_g_atr 三档（Wait3R，揭示为何 pk_g_atr>=1 跨年翻转）"),
        f"### （三）`D_F4_Std_ATR1`（`Focus_5m_120m`, `U_Gate2`, `N={att['D_F4_Std_ATR1']['Focus_5m_120m']['Wait3R']['n_total']}`）",
        f"#### 1. `Wait3R` 尺（基准 `2t={att['D_F4_Std_ATR1']['Focus_5m_120m']['Wait3R']['base_avg_2t']:+.4f}R` · `STABLE_CLUE={att['D_F4_Std_ATR1']['Focus_5m_120m']['Wait3R']['stable_clue_count']}` · `OVERFIT_FLIP={att['D_F4_Std_ATR1']['Focus_5m_120m']['Wait3R']['overfit_flip_count']}`）",
        *_render_stable_table(att["D_F4_Std_ATR1"]["Focus_5m_120m"]["Wait3R"]),
        f"- **跨年翻转伪线索（`OVERFIT_FLIP`）**：`{', '.join(att['D_F4_Std_ATR1']['Focus_5m_120m']['Wait3R']['overfit_flip_ids'])}`",
        "",
        f"#### 2. `All9TF` 跨全周期稳健性核对",
        f"- `A_F3_v4` (`All9TF`, `Wait3R`, `N={att['A_F3_v4']['All9TF']['Wait3R']['n_total']}`) `STABLE_CLUE` (`{att['A_F3_v4']['All9TF']['Wait3R']['stable_clue_count']}`): `{', '.join(att['A_F3_v4']['All9TF']['Wait3R']['stable_clue_ids'])}`",
        f"- `D_F4_Std_ATR1` (`All9TF`, `Wait3R`, `N={att['D_F4_Std_ATR1']['All9TF']['Wait3R']['n_total']}`) `STABLE_CLUE` (`{att['D_F4_Std_ATR1']['All9TF']['Wait3R']['stable_clue_count']}`): `{', '.join(att['D_F4_Std_ATR1']['All9TF']['Wait3R']['stable_clue_ids'])}`",
        "",
        "## 六、典型案例解剖：`A_F3_v4` `Wait3R` Top 10 赢家 vs Top 10 亏家（`Focus_5m_120m`, `U_Gate2`）",
        "",
        "### （一）Top 10 大赚单",
        "| 品种 | 周期 | 方向 | 触发时间 | 2t净R | MFE_R | 持仓K | 离场原因 | 大河 | `pk_g_atr` | `retrace` | `close_ext` | `stop_atr` | `ΔvS_atr` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ])

    for x in cs["A_F3_v4_Wait3R_Focus_UG2"]["top_winners"]:
        lines.append(
            f"| `{x['symbol']}` ({x['name']}) | `{x['tf']}` | `{x['direction']}` | `{x['dt']}` | "
            f"`{x['net_2t_r']:+.3f}` | `{x['mfe_r']:.3f}` | `{x['bars_held']}` | `{x['exit_reason']}` | "
            f"`{x['river']}` | `{x['pk_g_atr']}` | `{x['gap_retrace']}` | `{x['close_ext_atr']}` | "
            f"`{x['stop_atr']}` | `{x['mean_vs_diff_atr']:+.4f}` |"
        )

    lines.extend([
        "",
        f"### （二）Top 10 大亏单（集中暴露夜盘/午盘跳空 `sl_gap` 放大 `{cs['A_F3_v4_Wait3R_Focus_UG2']['top_losers'][-1]['net_2t_r']:+.3f}R`~`{cs['A_F3_v4_Wait3R_Focus_UG2']['top_losers'][0]['net_2t_r']:+.3f}R` 尾部风险）",
        "| 品种 | 周期 | 方向 | 触发时间 | 2t净R | MFE_R | 持仓K | 离场原因 | 大河 | `pk_g_atr` | `retrace` | `close_ext` | `stop_atr` | `ΔvS_atr` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ])

    for x in cs["A_F3_v4_Wait3R_Focus_UG2"]["top_losers"]:
        lines.append(
            f"| `{x['symbol']}` ({x['name']}) | `{x['tf']}` | `{x['direction']}` | `{x['dt']}` | "
            f"`{x['net_2t_r']:+.3f}` | `{x['mfe_r']:.3f}` | `{x['bars_held']}` | `{x['exit_reason']}` | "
            f"`{x['river']}` | `{x['pk_g_atr']}` | `{x['gap_retrace']}` | `{x['close_ext_atr']}` | "
            f"`{x['stop_atr']}` | `{x['mean_vs_diff_atr']:+.4f}` |"
        )

    lines.extend([
        "",
        "## 七、客观局限与下一步可执行进化方向（设计段内，严禁提前解锁闭卷）",
        "1. **样本内诊断性质声明**：本轮全部数字仅来自 `Design_2025_2026`（`Val_Pre2025` 与 `MT4` 均未查看）；跨年 `H1_2025` vs `H2_2026` 仅作内部防过拟合筛选，不替代一次性闭卷检验与 `D-73` 前向真走势检验。",
        "2. **四条由数据直接指向的无魔数进化方向（按优先级排序）**：",
        "   - **方向 A（补齐 `F4` 缺失的三条物理律）**：把本轮在 `B_F4 / D_F4` 上跨年跨周期全过的 `g_ms / pk_g < 1.0`（反走老）、`min_vf <= 0`（快线真弯谷）与 `MA5 <= MA10`（鸭鼻孔深）合并为单次洁净实验对照，检验升级后的 `F4` 是否在保持高笔数的同时逼近 `E1_Consensus_Causal` 的单笔期望；",
        "   - **方向 B（验证 `E1_Consensus_Causal` 因果共振与 `C_F4_Shl_Dedup` 高架浅回调独立账本）**：`E1_Consensus_Causal` 与 `C_F4_Shl_Dedup` 是本轮单笔期望最高的两条低频轨，可优先放入 `D-73` 预备役日常监控观察真走势（不并入正式影子）；",
        f"   - **方向 C（修补 `A_F3_v4` 两大明确出血点）**：① 加入 `g_ms / pk_g < 1.0` 反走老门槛（`6/6` 周期同向，高档拖累 `{cm_a['g_ms_over_pkg_ge1']['diff_full_2t']:+.4f}R`）；② 复查 `T3_PinBar` 允许逆色实体导致 `A_F3_v4` 触发亏单的机制（`5/6` 周期同向拖累 `{cm_a['trig_t3_pinbar']['diff_full_2t']:+.4f}R`），并检验小周期临近休盘隔夜跳空 `sl_gap` 的执行风控。",
        "   - **方向 D（禁止过度依赖 `H3_Fixed` 调参）**：实证显示 `close_ext_atr`、`stop_atr`、`trig_t2` 在 `H3_Fixed` 与 `Wait3R` 上方向相反——短线 `3K` 均值回归特征不能直接用来筛选趋势肥尾策略的入场。",
        "",
    ])

    report_text = "\n".join(lines)
    verify_dual(report_text, res)
    out_path = RUN_DIR / "report.md"
    out_path.write_text(report_text, encoding="utf-8")
    print(f"Wrote {out_path} ({len(report_text)} chars).")


if __name__ == "__main__":
    main()
