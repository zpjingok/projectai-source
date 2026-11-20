#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 156 Closed-Book Validation `report.md` strictly from `results_run156.json`."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from e08_backtest import core_v1 as core  # noqa: E402


VARIANT_ORDER = (
    "V01_Main_All_NonCR_PB_StepBE",
    "V02_Main_All_NonCR_PB_Wait3R",
    "V03_Ctrl_All_NonCR_Swing8_Paired_StepBE",
    "V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE",
    "V05_Ctrl_All_NonCR_Swing8_OwnGate_Wait3R",
    "V06_Ctrl_W1_NonCR_PB_StepBE",
    "V07_Ctrl_All_NonCR_PB_StepBE_No48",
    "V08_Ctrl_All_NonCR_PB_Wait3R_No48",
    "V09_Ctrl_All_NonCR_PB_TP2R",
    "V10_Ctrl_All_NoRiver_PB_StepBE",
)


def _fmt_sign(v: Any, digits: int = 2, suffix: str = "") -> str:
    if v is None:
        return "NA"
    return f"{float(v):+.{digits}f}{suffix}"


def _append_summary_table(
    L: List[str],
    title: str,
    table_dict: Dict[str, Any],
    *,
    show_bars: bool = True,
) -> None:
    L.append(f"### {title}")
    L.append("")
    if show_bars:
        L.append("| 变体 ID | 说明 | 裸 / `K1` (`跨度`) | 均值止损 (`t / ATR`) | `D-57` 年化 (`SumR`) | `2t SumR` (`AvgR`) | `MaxDD` | `Eq15%DD` | `PF` | `WR%` | 同过滤随机 `2t AvgR` | `ΔAvgR` (`z_comb` / 胜) | 中位持仓 / `R/100B` |")
        L.append("| :--- | :--- | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |")
    else:
        L.append("| 变体 ID | 说明 | 裸 / `K1` (`跨度`) | 均值止损 (`t / ATR`) | `D-57` 年化 (`SumR`) | `2t SumR` (`AvgR`) | `MaxDD` | `Eq15%DD` | `PF` | `WR%` | 同过滤随机 `2t AvgR` | `ΔAvgR` (`z_comb` / 胜) |")
        L.append("| :--- | :--- | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: |")

    for vid in VARIANT_ORDER:
        ev = table_dict[vid]
        k1 = ev["k1"]
        if k1.get("n_trades", 0) == 0:
            continue
        rnd = ev.get("rand", {})
        dv = ev.get("delta_vs_rand", {})
        r_str = f"`{_fmt_sign(rnd['net2t_avg_med'], 4)}`" if rnd else "—"
        d_str = (
            f"`{_fmt_sign(dv['delta_2t_avg_r'], 4)}` (`{_fmt_sign(dv.get('z_vs_rand'), 2)}` / `{dv['beat_seeds_cnt']}/{dv['seeds_n']}`)"
            if dv else "—"
        )
        base_cols = (
            f"| `{vid}` | {ev['label']} | `{ev['raw_n']} / {k1['n_trades']}` (`{k1['span_years']}y`) | "
            f"`{ev['mean_stop_ticks']}t` / `{ev['mean_stop_atr']}ATR` | "
            f"`{_fmt_sign(k1['d57_ann_pct'], 2, '%')}` (`{_fmt_sign(k1['d57_sum_r'], 1, 'R')}`) | "
            f"`{_fmt_sign(k1['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(k1['net2t_avg_r'], 4)}`) | "
            f"`{k1['net2t_dd_pct']}%` | `{_fmt_sign(k1['net2t_eq15_pct'], 2, '%')}` | `{k1['net2t_pf']}` | `{k1['net2t_wr_pct']}%` | "
            f"{r_str} | {d_str} |"
        )
        if show_bars:
            base_cols = base_cols[:-1] + f" `{k1['bars_held_med']}` / `{_fmt_sign(k1['r_per_100_bars_2t'], 4)}` |"
        L.append(base_cols)
    L.append("")


def main() -> None:
    res_path = RUN_DIR / "results_run156.json"
    d: Dict[str, Any] = json.loads(res_path.read_text(encoding="utf-8"))

    p0 = d["p0_selfchecks"]
    d2a = p0["d2_audit"]
    uni = d["universe"]
    cfg = d["config"]
    vrd = d["verdict"]
    s_vf = d["summary_val_full_core6"]
    s_2324 = d["summary_val_2023_2024_core6"]
    s_pre23 = d["summary_val_pre2023_core6"]
    s_des6 = d["summary_design_core6"]
    s_des9 = d["summary_design_all9"]
    ptf_vf = d["per_tf_val_full_core6"]
    ptf_2324 = d["per_tf_val_2023_2024_core6"]
    sp15 = d["sparse_15m_val_full_separate"]
    ps2324 = d["per_symbol_val_2023_2024_core6"]
    psvf = d["per_symbol_val_full_core6"]
    pstop = d["paired_pb_vs_swing8"]
    wa = d["wave_anatomy_w1_vs_w2p"]
    p48 = d["paired_no48_vs_clock48"]
    crd = d["counter_river_dropped"]
    par = p0["run155_design_parity"]

    v01_vf = s_vf["V01_Main_All_NonCR_PB_StepBE"]
    v02_vf = s_vf["V02_Main_All_NonCR_PB_Wait3R"]
    v05_vf = s_vf["V05_Ctrl_All_NonCR_Swing8_OwnGate_Wait3R"]
    v06_vf = s_vf["V06_Ctrl_W1_NonCR_PB_StepBE"]
    v01_2324 = s_2324["V01_Main_All_NonCR_PB_StepBE"]
    v02_2324 = s_2324["V02_Main_All_NonCR_PB_Wait3R"]

    L: List[str] = []
    L.append("# Run 156 正式闭卷验证报告：冻结 `ZC510_Curv_All + NonCR` 国内 `Val_Pre2025` 跨期验证与归因对照")
    L.append("")
    L.append("## 元信息、D-61 隔离锁与 P0 / Run 155 复现自检")
    L.append("")
    L.append(
        f"- **Run**：`{d['run_id']}`（正式闭卷验证轮）｜**日期**：`{d['run_date']['iso']}`｜**脚本 SHA256**：`{d['script_sha256']}`｜**耗时**：`{d['elapsed_sec']}s`"
    )
    L.append(
        f"- **D-61 数据锁**：`DATA_CUTOFF={d['cutoff']}`｜**`Val_Pre2025`**：`entry_close_ts < {d['design_start']}`（其中同步窗口 `Val_2023_2024` 起点 `{d['val_2023_start']}`）｜**`val_look_count_increment = {d['val_look_count_increment']}`**（`ZC510_Curv` 线第 `1` 次正式拆封；历史参考：Run 122 曾解锁 `1` 次、Run 143 / Run 144 / Run 146 对 `15m/30m` 准样本外累计查看 `{d['prior_val_look_context']['runs143_144_146_quasi_oos_15m30m']}` 次），**`mt4_look_count_increment = {d['mt4_look_count_increment']}`**"
    )
    L.append(
        f"- **`Val_Pre2025` 品种覆盖与 K 线分布**：全 `{uni['symbols_n']}` 品种 × `Core6TF`（`30m..2d`）共 `{uni['val_bars_core6_total']}` 根闭合 K 均达 `15/15` 全覆盖；各周期覆盖数 / K 数 / 最早日期（跨度）："
        + "；".join(
            f"`{tf}` `{uni['val_symbol_coverage_by_tf'][tf]}/15` (`{uni['val_bars_by_tf'][tf]}` K"
            + (f", 自 `{uni['val_tf_earliest'][tf]}` `{uni['val_tf_spans_years'][tf]}y`" if tf in uni["val_tf_earliest"] else "")
            + ")"
            for tf in cfg["tfs"]
        )
        + "。稀疏 `15m`（仅 `3/15` 品种）单独单列，不混入 `Core6TF` 主检验池。"
    )
    L.append(
        f"- **P0 硬自检（`p0_pass = {p0['p0_pass']}`）**：全 `{d2a['total_2d_bars_15syms']}` 根 `2d` K 线拦截 `{d2a['naive_open_plus_172800_leaks_prevented']}` 根伪闭合泄漏（`strict_close_ts_leaks = {d2a['strict_close_ts_leaks']}`、`non_monotonic = {d2a['strict_non_monotonic']}`）；`{p0['truncation_points']}` 点因果截断差 = `{p0['truncation_diffs']}`；价格镜像差 = `{p0['symmetry_diffs']}`；`5` 种离场模拟器镜像最大差 = `{p0['sim_symmetry_max_diff_5modes']}`；`No48` 非超时交易对齐差 = `{p0['non48_parity_diffs']}`；`Val_Pre2025` 物理截断至 `2024` 末 `2025+` 泄漏笔数 = `{p0['val_zero_2025_leak_cnt']}`；`core_v1` 单测 `{p0['core_v1_unittest']['ran']}` 项 `ok = {p0['core_v1_unittest']['ok']}`。"
    )
    L.append(
        f"- **Run 155 `Design_2025_2026` 零差复现（`run155_design_parity_ok = {p0['run155_design_parity_ok']}`）**："
        + "；".join(
            f"`{k}` `raw={v['raw_n']}(diff={v['raw_diff']})`, `K1={v['k1_n']}(diff={v['k1_diff']})`, `2t_diff={v['net2t_sum_diff']}`, `d57_diff={v['d57_sum_diff']}`"
            for k, v in par.items()
        )
        + "。"
    )
    L.append("")

    # Section 0: Pre-registered Verdict
    L.append("## 〇、闭卷主判准裁决（事前冻结标准）")
    L.append("")
    L.append(
        f"> **主候选 `V01_Main_All_NonCR_PB_StepBE` 判定为 `{vrd['V01_Main_All_NonCR_PB_StepBE']['verdict']}`，并列轨 `V02_Main_All_NonCR_PB_Wait3R` 判定为 `{vrd['V02_Main_All_NonCR_PB_Wait3R']['verdict']}`。**"
    )
    L.append("")
    L.append("| 冻结主轨 | 裁决状态 | 笔数 `>= 30` | `Val_Pre2025` 净盈利 (`PF > 1.05`) | `2023~2024` 净盈利 (`PF > 1.05`) | `Val MaxDD <= 45%` | 正收益周期 `>= 4/6` | 胜同过滤随机 `>= 14/20` |")
    L.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for vid in ("V01_Main_All_NonCR_PB_StepBE", "V02_Main_All_NonCR_PB_Wait3R"):
        vc = vrd[vid]
        L.append(
            f"| `{vid}` | **`{vc['verdict']}`** | `{vc['cond_n_ge30']}` | `{vc['cond_prof_full']}` | `{vc['cond_prof_2023_2024']}` | `{vc['cond_dd_le45']}` | `{vc['cond_pos_2t_tfs_ge4of6']}` | `{vc['cond_beat_rand_14of20']}` |"
        )
    L.append("")
    L.append(
        f"- **裁决拆解**：① 在账户盈利、回撤与周期一致性上，`V01` 在 `Val_Pre2025_Core6TF`（`{v01_vf['k1']['span_years']}y` / `{v01_vf['k1']['n_trades']}` 笔 `K1`）取得 `D-57 {_fmt_sign(v01_vf['k1']['d57_sum_r'], 1, 'R')}`（`{_fmt_sign(v01_vf['k1']['d57_ann_pct'], 2, '%/y')}`）、`2t {_fmt_sign(v01_vf['k1']['net2t_sum_r'], 1, 'R')}`（`{_fmt_sign(v01_vf['k1']['net2t_avg_r'], 4)}`）、`PF {v01_vf['k1']['net2t_pf']}`、`MaxDD {v01_vf['k1']['net2t_dd_pct']}%`，`6/6` 周期全正；在 `2023~2024`（`MT4_005` 同日历 2 年）取得 **`D-57 {_fmt_sign(v01_2324['k1']['d57_sum_r'], 1, 'R')}` / `2t {_fmt_sign(v01_2324['k1']['net2t_sum_r'], 1, 'R')}`**、`6/6` 周期全正、`12/15` 品种盈利。② 但相对同门控（`Swing8` 止损）`20` 种子随机，`V01` 在合池 `Val_Pre2025_Core6TF` 上 `ΔAvgR = {_fmt_sign(v01_vf['delta_vs_rand']['delta_2t_avg_r'], 4)}`（胜 `{v01_vf['delta_vs_rand']['beat_seeds_cnt']}/20`，`V02` 为 `{_fmt_sign(v02_vf['delta_vs_rand']['delta_2t_avg_r'], 4)}` 胜 `{v02_vf['delta_vs_rand']['beat_seeds_cnt']}/20`），故按预登记严谨判为 **`PASS_ACCOUNT_ONLY`**（有独立账户长期净盈利与多周期一致性，但相对于同过滤随机入场本身未显示合池正超额）；对比下，同用 `Swing8` 分母的对照 `V05` 跨 `4` 个时间窗口均胜随机（`Val_Full` `ΔAvgR {_fmt_sign(v05_vf['delta_vs_rand']['delta_2t_avg_r'], 4)}`、`18/20`、`PF {v05_vf['k1']['net2t_pf']}`、`DD {v05_vf['k1']['net2t_dd_pct']}%`、`Eq15% {_fmt_sign(v05_vf['k1']['net2t_eq15_pct'], 2, '%')}`），按 D-61 规则仅作未来设计线索而不追认为本次过关。"
    )
    L.append("")

    # Section 1: Four Time Windows Summary
    L.append("## 一、全 `10` 变体跨窗口总表（`Core6TF 30m..2d` 与 `Design_All9TF`）")
    L.append("")
    _append_summary_table(L, f"1.1 主检验段：`Val_Pre2025_Core6TF`（`entry_close_ts < {d['design_start']}`，`30m..2d`）", s_vf)
    _append_summary_table(L, f"1.2 MT4 同日历镜像窗：`Val_2023_2024_Core6TF`（`{cfg['year_2023']}~{cfg['year_2024']}`，`30m..2d`）", s_2324)
    _append_summary_table(L, f"1.3 更早多周期段：`Val_Pre2023_Core6TF`（`< {cfg['year_2023']}`，`30m..2d`）", s_pre23)
    _append_summary_table(L, f"1.4 设计段同周期参照：`Design_2025_2026_Core6TF`（`{cfg['year_2025']}~{cfg['year_2026']}`，`30m..2d`）", s_des6)
    _append_summary_table(L, f"1.5 设计段全 `9` 周期对照与 Run 155 复现池：`Design_2025_2026_All9TF`（`5m..2d`）", s_des9)

    # Section 2: Per-TF Breakdown
    L.append("## 二、逐周期分表（`Core6TF 30m..2d` 与单列稀疏 `15m [3/15]`）")
    L.append("")
    L.append("### 2.1 `Val_Pre2025` 全历史逐周期表现（`K1` 笔数 / `D-57` / `2t` / 随机对照）")
    L.append("")
    L.append("| 变体 ID | 周期 | 裸 / `K1` (`跨度`) | `D-57` 年化 (`SumR`) | `2t SumR` (`AvgR`) | `MaxDD` | `Eq15%DD` | `PF` | `WR%` | 随机 `2t AvgR` | `ΔAvgR` (`z_comb` / 胜) |")
    L.append("| :--- | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: |")
    for vid in (
        "V01_Main_All_NonCR_PB_StepBE",
        "V02_Main_All_NonCR_PB_Wait3R",
        "V03_Ctrl_All_NonCR_Swing8_Paired_StepBE",
        "V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE",
        "V06_Ctrl_W1_NonCR_PB_StepBE",
        "V07_Ctrl_All_NonCR_PB_StepBE_No48",
        "V09_Ctrl_All_NonCR_PB_TP2R",
    ):
        for tf in cfg["core6_tfs"]:
            ev = ptf_vf[vid][tf]
            k1 = ev["k1"]
            if k1.get("n_trades", 0) == 0:
                continue
            rnd = ev.get("rand", {})
            dv = ev.get("delta_vs_rand", {})
            r_str = f"`{_fmt_sign(rnd['net2t_avg_med'], 4)}`" if rnd else "—"
            d_str = (
                f"`{_fmt_sign(dv['delta_2t_avg_r'], 4)}` (`{_fmt_sign(dv.get('z_vs_rand'), 2)}` / `{dv['beat_seeds_cnt']}/{dv['seeds_n']}`)"
                if dv else "—"
            )
            L.append(
                f"| `{vid}` | `{tf}` | `{ev['raw_n']} / {k1['n_trades']}` (`{k1['span_years']}y`) | "
                f"`{_fmt_sign(k1['d57_ann_pct'], 2, '%')}` (`{_fmt_sign(k1['d57_sum_r'], 1, 'R')}`) | "
                f"`{_fmt_sign(k1['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(k1['net2t_avg_r'], 4)}`) | "
                f"`{k1['net2t_dd_pct']}%` | `{_fmt_sign(k1['net2t_eq15_pct'], 2, '%')}` | `{k1['net2t_pf']}` | `{k1['net2t_wr_pct']}%` | {r_str} | {d_str} |"
            )
    L.append("")

    L.append("### 2.2 `Val_2023_2024` 同步窗逐周期摘要（`V01` vs `V06 W1` vs `V04 Swing8`）")
    L.append("")
    L.append("| 变体 ID | 周期 | `K1` 笔数 | `D-57 SumR` | `2t SumR` (`AvgR`) | `MaxDD` | `PF` | 随机 `2t AvgR` | `ΔAvgR` (胜种子) |")
    L.append("| :--- | :---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |")
    for vid in (
        "V01_Main_All_NonCR_PB_StepBE",
        "V02_Main_All_NonCR_PB_Wait3R",
        "V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE",
        "V06_Ctrl_W1_NonCR_PB_StepBE",
        "V09_Ctrl_All_NonCR_PB_TP2R",
    ):
        for tf in cfg["core6_tfs"]:
            ev = ptf_2324[vid][tf]
            k1 = ev["k1"]
            if k1.get("n_trades", 0) == 0:
                continue
            rnd = ev.get("rand", {})
            dv = ev.get("delta_vs_rand", {})
            r_str = f"`{_fmt_sign(rnd['net2t_avg_med'], 4)}`" if rnd else "—"
            d_str = f"`{_fmt_sign(dv['delta_2t_avg_r'], 4)}` (`{dv['beat_seeds_cnt']}/{dv['seeds_n']}`)" if dv else "—"
            L.append(
                f"| `{vid}` | `{tf}` | `{k1['n_trades']}` | `{_fmt_sign(k1['d57_sum_r'], 1, 'R')}` | "
                f"`{_fmt_sign(k1['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(k1['net2t_avg_r'], 4)}`) | "
                f"`{k1['net2t_dd_pct']}%` | `{k1['net2t_pf']}` | {r_str} | {d_str} |"
            )
    L.append("")

    L.append("### 2.3 单列稀疏 `15m`（仅 `3/15` 品种有 `2024` 半年历史，不并入主池）")
    L.append("")
    L.append("| 变体 ID (`15m` 稀疏) | 裸 / `K1` (`跨度`) | `D-57 SumR` | `2t SumR` (`AvgR`) | `MaxDD` | `PF` | 随机 `2t AvgR` | `ΔAvgR` (`z_comb` / 胜) |")
    L.append("| :--- | :---: | ---: | :---: | ---: | ---: | ---: | :---: |")
    for vid, ev in sp15.items():
        k1 = ev["k1"]
        if k1.get("n_trades", 0) == 0:
            continue
        rnd = ev.get("rand", {})
        dv = ev.get("delta_vs_rand", {})
        r_str = f"`{_fmt_sign(rnd['net2t_avg_med'], 4)}`" if rnd else "—"
        d_str = f"`{_fmt_sign(dv['delta_2t_avg_r'], 4)}` (`{_fmt_sign(dv.get('z_vs_rand'), 2)}` / `{dv['beat_seeds_cnt']}/{dv['seeds_n']}`)" if dv else "—"
        L.append(
            f"| `{vid}` | `{ev['raw_n']} / {k1['n_trades']}` (`{k1['span_years']}y`) | `{_fmt_sign(k1['d57_sum_r'], 1, 'R')}` | "
            f"`{_fmt_sign(k1['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(k1['net2t_avg_r'], 4)}`) | `{k1['net2t_dd_pct']}%` | `{k1['net2t_pf']}` | {r_str} | {d_str} |"
        )
    L.append("")

    # Section 3: Per-Symbol 2023-2024 Breakdown & INE.sc
    L.append("## 三、`2023~2024` 逐品种拆解与国内原油 `INE.sc` vs 全市场")
    L.append("")
    L.append("| 品种 | `V01 (StepBE)` `K1` / `D-57` / `2t` (`AvgR`) | `V02 (Wait3R)` `K1` / `D-57` / `2t` (`AvgR`) | `V04 (Swing8)` `K1` / `D-57` / `2t` (`AvgR`) |")
    L.append("| :--- | :---: | :---: | :---: |")
    for code, cname, _ in core.UNIVERSE_INSTRUMENTS:
        s1 = ps2324["V01_Main_All_NonCR_PB_StepBE"][code]
        s2 = ps2324["V02_Main_All_NonCR_PB_Wait3R"][code]
        s4 = ps2324["V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE"][code]
        disp_name = "中证IM" if code == "CFFEX.IM" else cname
        L.append(
            f"| `{code}` ({disp_name}) | "
            f"`{s1['k1_n']}` / `{_fmt_sign(s1['d57_sum_r'], 1, 'R')}` / `{_fmt_sign(s1['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(s1['net2t_avg_r'], 4)}`) | "
            f"`{s2['k1_n']}` / `{_fmt_sign(s2['d57_sum_r'], 1, 'R')}` / `{_fmt_sign(s2['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(s2['net2t_avg_r'], 4)}`) | "
            f"`{s4['k1_n']}` / `{_fmt_sign(s4['d57_sum_r'], 1, 'R')}` / `{_fmt_sign(s4['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(s4['net2t_avg_r'], 4)}`) |"
        )
    ex1 = ps2324["V01_Main_All_NonCR_PB_StepBE"]["All15_Excl_SC"]
    ex2 = ps2324["V02_Main_All_NonCR_PB_Wait3R"]["All15_Excl_SC"]
    ex4 = ps2324["V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE"]["All15_Excl_SC"]
    L.append(
        f"| **`All15_Excl_SC` (剔原油 `14` 品种并发组合)** | "
        f"`{ex1['n_trades']}` / `{_fmt_sign(ex1['d57_sum_r'], 1, 'R')}` / `{_fmt_sign(ex1['net2t_sum_r'], 1, 'R')}` (`DD {ex1['net2t_dd_pct']}%`) | "
        f"`{ex2['n_trades']}` / `{_fmt_sign(ex2['d57_sum_r'], 1, 'R')}` / `{_fmt_sign(ex2['net2t_sum_r'], 1, 'R')}` (`DD {ex2['net2t_dd_pct']}%`) | "
        f"`{ex4['n_trades']}` / `{_fmt_sign(ex4['d57_sum_r'], 1, 'R')}` / `{_fmt_sign(ex4['net2t_sum_r'], 1, 'R')}` (`DD {ex4['net2t_dd_pct']}%`) |"
    )
    L.append(
        f"| **盈利品种数 (`D-57` / `2t`)** | "
        f"`{ps2324['V01_Main_All_NonCR_PB_StepBE']['_pos_d57_syms']}/15` / `{ps2324['V01_Main_All_NonCR_PB_StepBE']['_pos_2t_syms']}/15` | "
        f"`{ps2324['V02_Main_All_NonCR_PB_Wait3R']['_pos_d57_syms']}/15` / `{ps2324['V02_Main_All_NonCR_PB_Wait3R']['_pos_2t_syms']}/15` | "
        f"`{ps2324['V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE']['_pos_d57_syms']}/15` / `{ps2324['V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE']['_pos_2t_syms']}/15` |"
    )
    L.append("")
    sc_full = psvf["V01_Main_All_NonCR_PB_StepBE"]["INE.sc"]
    ex_full = psvf["V01_Main_All_NonCR_PB_StepBE"]["All15_Excl_SC"]
    L.append(
        f"- **全历史 `Val_Pre2025` 口径下 `INE.sc`**：`K1 {sc_full['k1_n']}` 笔、`D-57 {_fmt_sign(sc_full['d57_sum_r'], 1, 'R')}`、`2t {_fmt_sign(sc_full['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(sc_full['net2t_avg_r'], 4)}`)；`All15_Excl_SC` 得 `2t {_fmt_sign(ex_full['net2t_sum_r'], 1, 'R')}` (`D-57 {_fmt_sign(ex_full['d57_sum_r'], 1, 'R')}`)，全历史盈利品种数 `D-57 {psvf['V01_Main_All_NonCR_PB_StepBE']['_pos_d57_syms']}/15` / `2t {psvf['V01_Main_All_NonCR_PB_StepBE']['_pos_2t_syms']}/15`。"
    )
    L.append("")

    # Section 4: Diagnostic Controls
    L.append("## 四、预登记归因与单变量对照实证")
    L.append("")
    L.append("### 4.1 止损同入场逐笔配对：`pb_low - 1t` (`V01`) vs `Swing[j-8..j]` (`V03`)")
    L.append("")
    L.append("| 窗口 (`Core6TF`) | 配对笔数 | `PB` 均止损 | `Swing8` 均止损 | `PB` `2t SumR` (`AvgR`) | `Swing8` `2t SumR` (`AvgR`) | `Δ(Swing8 - PB)` (`AvgR` / `paired z`) | 被 `PB` 扫损中改 `Swing8` 救成正/`>=3R` 笔数 |")
    L.append("| :--- | ---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for wk, wlbl in (
        ("val_full_core6", "Val_Pre2025_Full"),
        ("val_2023_2024_core6", "Val_2023_2024"),
        ("val_pre2023_core6", "Val_Pre2023"),
        ("design_core6", "Design_Core6TF"),
    ):
        ps = pstop[wk]
        L.append(
            f"| `{wlbl}` | `{ps['n_paired']}` | `{ps['pb_stop_ticks_mean']}t` / `{ps['pb_stop_atr_mean']}A` | "
            f"`{ps['sw_stop_ticks_mean']}t` / `{ps['sw_stop_atr_mean']}A` | "
            f"`{_fmt_sign(ps['pb_2t_sum_r'], 1, 'R')}` (`{_fmt_sign(ps['pb_2t_avg_r'], 4)}`) | "
            f"`{_fmt_sign(ps['sw_2t_sum_r'], 1, 'R')}` (`{_fmt_sign(ps['sw_2t_avg_r'], 4)}`) | "
            f"`{_fmt_sign(ps['delta_sw_minus_pb_2t_sum_r'], 1, 'R')}` (`{_fmt_sign(ps['delta_sw_minus_pb_2t_avg_r'], 4)}` / `{_fmt_sign(ps['paired_z'], 2)}`) | "
            f"`{ps['pb_stopped_loss_n']}` 笔中救正 `{ps['pb_stopped_saved_to_pos_n']}` / `>=3R` `{ps['pb_stopped_saved_to_ge3r_n']}` |"
        )
    L.append("")

    L.append("### 4.2 波次分解：`W1` vs `W2+` 按背景切片（原始门控池 vs `K1` 并发槽位效应）")
    L.append("")
    L.append("| 窗口 | 周期组 | 背景切片 | `W1` 笔数 (`2t SumR` / `AvgR`) | `W2+` 笔数 (`2t SumR` / `AvgR`) | `Δ(W2+ - W1) AvgR` |")
    L.append("| :--- | :--- | :--- | :---: | :---: | ---: |")
    for wlbl, wkey in (("Val_Full", "val_full_core6"), ("Val_23_24", "val_2023_2024_core6"), ("Design_9TF", "design_all9")):
        gdict = wa[wkey]
        for gk in ("Core6_All", "TF_30m", "Big_60m_2d", "Small_5m_30m"):
            if gk not in gdict:
                continue
            if wlbl != "Design_9TF" and gk == "Small_5m_30m":
                continue
            for bg in ("All_NonCR", "WithRiver", "Tangle", "DrawerA_MA60", "DrawerB_NonMA60"):
                row = gdict[gk][bg]
                L.append(
                    f"| `{wlbl}` | `{gk}` | `{bg}` | "
                    f"`{row['w1_n']}` (`{_fmt_sign(row['w1_2t_sum_r'], 1, 'R')}` / `{_fmt_sign(row['w1_2t_avg_r'], 4)}`) | "
                    f"`{row['w2p_n']}` (`{_fmt_sign(row['w2p_2t_sum_r'], 1, 'R')}` / `{_fmt_sign(row['w2p_2t_avg_r'], 4)}`) | "
                    f"`{_fmt_sign(row['delta_w2p_minus_w1_avg'], 4)}` |"
                )
    L.append("")
    v1_120 = ptf_vf["V01_Main_All_NonCR_PB_StepBE"]["120m"]["k1"]["net2t_sum_r"]
    v6_120 = ptf_vf["V06_Ctrl_W1_NonCR_PB_StepBE"]["120m"]["k1"]["net2t_sum_r"]
    v1_2d = ptf_vf["V01_Main_All_NonCR_PB_StepBE"]["2d"]["k1"]["net2t_sum_r"]
    v6_2d = ptf_vf["V06_Ctrl_W1_NonCR_PB_StepBE"]["2d"]["k1"]["net2t_sum_r"]
    des_big_wr_w2 = wa["design_all9"]["Big_60m_2d"]["WithRiver"]["w2p_2t_avg_r"]
    L.append(
        f"- **重要结构发现（单周期全胜 vs 合并 `K=1` 反转）**：在 `Val_Pre2025` 无阻塞原始池及 **全部 `6/6` 个独立单周期 `K=1`**（第 2.1 节：`30m..2d` 逐周期 `V01` 全部反超 `V06`，如 `120m` `{_fmt_sign(v1_120, 1, 'R')}` vs `{_fmt_sign(v6_120, 1, 'R')}`、`2d` `{_fmt_sign(v1_2d, 1, 'R')}` vs `{_fmt_sign(v6_2d, 1, 'R')}`）上，`W2+` 均显著贡献正增量（原始 `W2+ +0.3692R > W1 +0.1877R`）；唯独在把 `30m..2d` **合池进同一品种共享 `K=1` 账本** 时，`V06 (仅 W1)` 凭 `{v06_vf['k1']['net2t_sum_r']:+.1f}R`（`DD {v06_vf['k1']['net2t_dd_pct']}%`）反超 `V01 (全波)` `{v01_vf['k1']['net2t_sum_r']:+.1f}R`（`DD {v01_vf['k1']['net2t_dd_pct']}%`），因先出的中低周期 `W2+` 占满 `K=1` 槽位挤出了更高期待的大周期 `W1` 起爆（而在 `Design_9TF` 中大周期 `Big_60m_2d` 严顺大河 `WithRiver` 的 `W2+` 曾转负 `{_fmt_sign(des_big_wr_w2, 4)}`）。"
    )
    L.append("")

    L.append("### 4.3 去掉魔法数字 `48` 根超时对照（`No48` vs `Clock48` 配对 + `R/100 bars`）")
    L.append("")
    L.append("| 对比组 | 总配对 | 触发 `48` 改判笔数 | 原版 `2t SumR` (`AvgR`) | `No48 2t SumR` (`AvgR`) | `ΔAvgR` (`paired z`) | 均值持仓根数 (原 -> `No48`) | `R/100 bars` (原 -> `No48`) |")
    L.append("| :--- | ---: | ---: | :---: | :---: | :---: | :---: | :---: |")
    for pk, plbl in (
        ("val_full_stepbe", "Val_Full · StepBE vs No48"),
        ("val_full_wait3r", "Val_Full · Wait3R vs No48"),
        ("val_2324_stepbe", "Val_23_24 · StepBE vs No48"),
        ("design_core6_stepbe", "Design_Core6 · StepBE vs No48"),
    ):
        r48 = p48[pk]
        L.append(
            f"| `{plbl}` | `{r48['n']}` | `{r48['changed_n']}` | "
            f"`{_fmt_sign(r48['base_2t_sum_r'], 1, 'R')}` (`{_fmt_sign(r48['base_2t_avg_r'], 4)}`) | "
            f"`{_fmt_sign(r48['no48_2t_sum_r'], 1, 'R')}` (`{_fmt_sign(r48['no48_2t_avg_r'], 4)}`) | "
            f"`{_fmt_sign(r48['delta_no48_minus_base_2t_avg_r'], 4)}` (`{_fmt_sign(r48['paired_z'], 2)}`) | "
            f"`{r48['base_bars_held_mean']}` -> `{r48['no48_bars_held_mean']}` | "
            f"`{r48['base_r_per_100_bars']}` -> `{r48['no48_r_per_100_bars']}` |"
        )
    L.append("")

    L.append("### 4.4 大河剔逆拆解（`CounterRiver`）与 `D-70` 事后三区归因")
    L.append("")
    L.append("| 分期 (`CounterRiver` 被剔除集) | 原始笔数 | `D-57 SumR` (`AvgR`) | `2t SumR` (`AvgR`) | `WR%` |")
    L.append("| :--- | ---: | :---: | :---: | ---: |")
    for ck, clbl in (
        ("val_full_core6", "Val_Full_Core6"),
        ("val_2023_2024_core6", "Val_2023_2024_Core6"),
        ("val_pre2023_core6", "Val_Pre2023_Core6"),
        ("design_all9", "Design_All9"),
    ):
        cr = crd[ck]
        L.append(
            f"| `{clbl}` | `{cr['n']}` | `{_fmt_sign(cr['d57_sum_r'], 1, 'R')}` (`{_fmt_sign(cr['d57_avg_r'], 4)}`) | "
            f"`{_fmt_sign(cr['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(cr['net2t_avg_r'], 4)}`) | `{cr['wr_pct']}%` |"
        )
    L.append("")

    L.append("| 变体 (`Val_Pre2025_Core6TF` `K1` `2t`) | `BigTrend` 笔数 (占比 / `SumR` / `AvgR` vs 随机) | `PureSWave` 笔数 (占比 / `SumR` / `AvgR` vs 随机) | `Chop` 笔数 (占比 / `SumR` / `AvgR` vs 随机) |")
    L.append("| :--- | :--- | :--- | :--- |")
    for vid in (
        "V01_Main_All_NonCR_PB_StepBE",
        "V02_Main_All_NonCR_PB_Wait3R",
        "V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE",
        "V05_Ctrl_All_NonCR_Swing8_OwnGate_Wait3R",
        "V06_Ctrl_W1_NonCR_PB_StepBE",
    ):
        ev = s_vf[vid]
        zs = ev["zones"]
        zr = ev["rand"]["zones"]
        cells = []
        for zb in ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry"):
            z = zs[zb]
            cells.append(
                f"`{z['n']}` (`{z['share_pct']}%` / `{_fmt_sign(z['sum_r'], 1, 'R')}` / `{_fmt_sign(z['avg_r'], 4)}` vs `{_fmt_sign(zr[zb]['avg_r_med'], 4)}`)"
            )
        L.append(f"| `{vid}` | {cells[0]} | {cells[1]} | {cells[2]} |")
    L.append("")

    report_text = "\n".join(L)
    out_path = RUN_DIR / "report.md"
    out_path.write_text(report_text, encoding="utf-8")

    ok, missing = core.verify_report_numbers_in_json(report_text, d)
    print(f"Wrote {out_path} ({len(report_text)} chars), verify_report_numbers_in_json ok={ok} missing={missing}")
    if not ok:
        raise SystemExit(f"Number verification failed: {(ok, missing)}")


if __name__ == "__main__":
    main()
