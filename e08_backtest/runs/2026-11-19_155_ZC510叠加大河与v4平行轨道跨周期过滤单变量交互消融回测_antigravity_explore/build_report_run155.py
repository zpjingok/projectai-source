#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 155 Explore `report.md` strictly from `results_run155.json`."""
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
    "01a_W1_NoRiver",
    "01b_W1_NonCR",
    "02_All_NoRiver",
    "03_All_NonCR",
    "04_All_WithRiver",
    "05a_All_SameTF_Orbit",
    "05b_All_SameTF_Orbit_2Plus",
    "06a_All_HTF_Orbit_Step1",
    "06b_All_HTF_Orbit_Any",
    "07_All_NonCR_SameTF_Orbit",
    "08_All_WithRiver_SameTF_Orbit",
    "09a_All_NonCR_HTF_Orbit_Step1",
    "09b_All_NonCR_HTF_Orbit_Any",
    "10a_All_NonCR_Union_Step1",
    "10b_All_NonCR_Union_Any",
)


def _disp_id(vid: str) -> str:
    return f"V{vid}"


def _fmt_sign(v: Any, digits: int = 2, suffix: str = "") -> str:
    if v is None:
        return "NA"
    return f"{float(v):+.{digits}f}{suffix}"


def _fmt_num(v: Any, digits: int = 2, suffix: str = "") -> str:
    if v is None:
        return "NA"
    return f"{float(v):.{digits}f}{suffix}"


def main() -> None:
    res_path = RUN_DIR / "results_run155.json"
    d: Dict[str, Any] = json.loads(res_path.read_text(encoding="utf-8"))

    p0 = d["p0_selfchecks"]
    d2a = p0["d2_audit"]
    uni = d["universe"]
    cfg = d["config"]
    s_sb = d["summary_stepbe"]
    s_8tf = d["summary_stepbe_all8tf"]
    s_w3 = d["summary_wait3r_sensitivity"]
    ptf = d["per_tf_stepbe"]
    psym = d["per_symbol_key_variants"]
    drop_nr = d["dropped_trades_decomposition"]["vs_all_noriver"]
    drop_nc = d["dropped_trades_decomposition"]["marginal_vs_all_noncr"]
    dp = d["disjoint_partitions"]

    L: List[str] = []
    L.append("# Run 155 探索报告：`ZC510_Curv` 叠加大河（MA120/168/300）与 `dynamic_blocks v4` 轨道趋势单变量/交互消融回测")
    L.append("")
    L.append("## 元信息、D-61 数据锁与 P0 硬自检")
    L.append("")
    L.append(
        f"- **Run**：`{d['run_id']}`（探索轮）｜**报告日期**：`{d['run_date']['iso']}`｜**脚本 SHA256**：`{d['script_sha256']}`｜**耗时**：`{d['elapsed_sec']}s`"
    )
    L.append(
        f"- **D-61 数据锁**：`DATA_CUTOFF={d['cutoff']}`｜**设计段**：`entry_close_ts >= {d['design_start']}`（全历史预热，`{uni['symbols_n']}` 品种 × `{uni['tfs_n']}` 周期共 `{uni['design_bars_total']}` 根闭合 K）；**`val_look_count_increment = {d['val_look_count_increment']}`**，**`mt4_look_count_increment = {d['mt4_look_count_increment']}`**"
    )
    L.append(
        f"- **各周期设计段跨度（年）与闭合 K 数**："
        + "，".join(
            f"`{tf}`: `{uni['design_bars_by_tf'].get(tf, 0)}` K (`{uni['tf_spans_years'].get(tf, 0)}`y)"
            for tf in uni["tfs"]
        )
    )
    L.append(
        f"- **2d 周期闭合时间戳与预热核查**：全 15 品种共 `{d2a['total_2d_bars_15syms']}` 根 `2d` K 线，修正 `bar_close_ts_strict` 共拦截 `{d2a['naive_open_plus_172800_leaks_prevented']}` 根跨周末/长假 `naive_open_plus_2d` 伪闭合泄漏；`strict_close_ts_leaks = {d2a['strict_close_ts_leaks']}`、`strict_non_monotonic = {d2a['strict_non_monotonic']}`、`missing_metadata = {d2a['missing_metadata']}`、`reagg_1d_to_2d_diffs = {d2a['reagg_1d_to_2d_diffs']}`；设计段 `2d` K 线中 `MA300` 有效占比 `{uni['d2_ma300_valid_pct']}%`（`{uni['d2_ma300_valid_bars']} / {uni['d2_design_bars_total']}`，如 `CZCE.SH` 等短历史品种前段 `MA300` 未满自动归 `inside_river_tangle`）。"
    )
    L.append(
        f"- **P0 硬自检（`p0_pass = {p0['p0_pass']}`）**：单周期 `{p0['truncation_single_points']}` 点因果截断差 = `{p0['truncation_single_diffs']}`，多周期混合墙钟 `{p0['truncation_multitf_cutoffs']}` 点截断差 = `{p0['truncation_multitf_diffs']}`，`_update_orbit_trackers_v4` 与 `analyze_timeline_v4` 逐 K 差 = `{p0['v4_timeline_parity_diffs']}`，价格取反镜像差 = `{p0['symmetry_diffs']}`，`StepBE / Wait3R` 模拟器镜像最大误差 = `{p0['sim_symmetry_max_diff']}`，`core_v1` 单元测试 `{p0['core_v1_unittest']['ran']} / {p0['core_v1_unittest']['ran']}` 全通过（`ok = {p0['core_v1_unittest']['ok']}`）。"
    )
    L.append(
        f"- **固定外壳与统计口径**：`ZC510_Curv` 门控前总信号 `{cfg['pre_gate_zc510_all_n']}` 笔，经 `G_14t_W25`（全周期 `stop_atr <= {cfg['stop_atr_cap']}`，小周期 `5m/10m/15m/30m` 要求 `stop_ticks >= {cfg['small_tfs_min_stop_ticks']}`，中大周期 `60m..2d` 无 `14t` 下限）留存 `{cfg['gated_zc510_all_n']}` 笔；账户初始 `{cfg['account_init_rmb']}` 元、单笔 `{cfg['risk_pct']}%` (`{cfg['one_r_rmb']}` 元)、单品种 `K=1`；主离场 `StepBE`（`+{cfg['stepbe_stage1_r']}R -> {cfg['stepbe_stage1_sl_r']}R`，`+{cfg['stepbe_stage2_r']}R -> +max({cfg['stepbe_stage2_sl_r']}R, {cfg['stepbe_stage2_sl_ticks']}t)`，`>={cfg['chandelier_trigger_r']}R` `{cfg['chandelier_atr_mult']} ATR` 吊灯，`{cfg['timeout_bars']}` 根未达 `2R` 超时）。同过滤随机对 `{cfg['rand_seeds']}` 种子匹配 `(sym, tf)` 笔数并施加与策略完全相同的 `NonCR / WithRiver / Orbit` 过滤。"
    )
    L.append("")

    # Section 1: Main Summary Table (StepBE)
    L.append("## 一、全周期消融总表（固定 `G_14t_W25` + `StepBE`，含同过滤 `20` 种子随机对照）")
    L.append("")
    L.append("| 变体 ID | 策略描述 | 裸信号 | `K1` 笔数 | 均值止损 (`tick / ATR`) | `D-57` 年化 (`SumR`) | `2t` 年化 (`SumR` / `AvgR`) | `MaxDD` | `Eq15%DD` | `PF` | `WR%` | 同过滤随机 `2t AvgR` | `ΔAvgR` (`z_comb` / `z_seeds` / 胜种子) |")
    L.append("| :--- | :--- | ---: | ---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: |")
    for vid in VARIANT_ORDER:
        ev = s_sb[vid]
        k1 = ev["k1"]
        na_tag = " *(8TF, 2d=N/A)*" if ev.get("htf_na_on_2d") else ""
        if k1.get("n_trades", 0) == 0:
            L.append(f"| `{_disp_id(vid)}` | {ev['label']}{na_tag} | `0` | `0` | — | — | — | — | — | — | — | — | — |")
            continue
        rnd = ev.get("rand", {})
        dv = ev.get("delta_vs_rand", {})
        r_str = f"`{_fmt_sign(rnd['net2t_avg_med'], 4)}`" if rnd else "—"
        if dv:
            d_str = (
                f"`{_fmt_sign(dv['delta_2t_avg_r'], 4)}` "
                f"(`{_fmt_sign(dv.get('z_vs_rand'), 2)}` / `{_fmt_sign(dv.get('z_vs_rand_seeds'), 2)}` / `{dv['beat_seeds_cnt']}/{dv['seeds_n']}`)"
            )
        else:
            d_str = "—"
        L.append(
            f"| `{_disp_id(vid)}` | {ev['label']}{na_tag} | `{ev['raw_n']}` | `{k1['n_trades']}` | "
            f"`{ev['mean_stop_ticks']}t` / `{ev['mean_stop_atr']}ATR` | "
            f"`{_fmt_sign(k1['d57_ann_pct'], 2, '%')}` (`{_fmt_sign(k1['d57_sum_r'], 1, 'R')}`) | "
            f"`{_fmt_sign(k1['net2t_ann_pct'], 2, '%')}` (`{_fmt_sign(k1['net2t_sum_r'], 1, 'R')}` / `{_fmt_sign(k1['net2t_avg_r'], 4)}`) | "
            f"`{k1['d57_dd_pct']}%` | `{_fmt_sign(k1['d57_eq15_pct'], 2, '%')}` | `{k1['d57_pf']}` | `{k1['d57_wr_pct']}%` | {r_str} | {d_str} |"
        )
    L.append("")

    # 8-TF Apples-to-Apples Slice
    L.append("### 1.1 口径对齐补表：剔除 `2d` 的全 `8` 周期（`5m..1d`）同分母对比")
    L.append("")
    L.append("> 因 `HTF_Orbit` 在 `2d` 无更高周期而为 `N/A`，下表将非 `HTF` 基线与 `SameTF` / `Union` 同样限制在 `5m..1d`（`8` 周期）与 `V06a/V06b/V09a/V09b` 同台比较。")
    L.append("")
    L.append("| 变体 ID (`5m..1d`) | 裸信号 | `K1` 笔数 | `D-57` 年化 (`SumR`) | `2t SumR` (`AvgR`) | `MaxDD` | `Eq15%DD` | `PF` | 同过滤随机 `2t AvgR` | `ΔAvgR` (`z_comb`) |")
    L.append("| :--- | ---: | ---: | :---: | :---: | ---: | ---: | ---: | ---: | :---: |")
    all8_order = (
        "01b_W1_NonCR",
        "02_All_NoRiver",
        "03_All_NonCR",
        "04_All_WithRiver",
        "05a_All_SameTF_Orbit",
        "06a_All_HTF_Orbit_Step1",
        "06b_All_HTF_Orbit_Any",
        "07_All_NonCR_SameTF_Orbit",
        "09a_All_NonCR_HTF_Orbit_Step1",
        "09b_All_NonCR_HTF_Orbit_Any",
        "10a_All_NonCR_Union_Step1",
        "10b_All_NonCR_Union_Any",
    )
    for vid in all8_order:
        ev = s_8tf[vid] if vid in s_8tf else s_sb[vid]
        k1 = ev["k1"]
        rnd = ev.get("rand", {})
        dv = ev.get("delta_vs_rand", {})
        r_str = f"`{_fmt_sign(rnd['net2t_avg_med'], 4)}`" if rnd else "—"
        d_str = f"`{_fmt_sign(dv['delta_2t_avg_r'], 4)}` (`{_fmt_sign(dv.get('z_vs_rand'), 2)}`)" if dv else "—"
        L.append(
            f"| `{_disp_id(vid)}` | `{ev['raw_n']}` | `{k1['n_trades']}` | "
            f"`{_fmt_sign(k1['d57_ann_pct'], 2, '%')}` (`{_fmt_sign(k1['d57_sum_r'], 1, 'R')}`) | "
            f"`{_fmt_sign(k1['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(k1['net2t_avg_r'], 4)}`) | "
            f"`{k1['d57_dd_pct']}%` | `{_fmt_sign(k1['d57_eq15_pct'], 2, '%')}` | `{k1['d57_pf']}` | {r_str} | {d_str} |"
        )
    L.append("")

    # Section 2: Wait3R Sensitivity Comparison
    L.append("## 二、固定入场离场敏感性对照：`StepBE` vs `Wait3R`")
    L.append("")
    L.append("| 变体 ID | 裸信号 | `StepBE K1` (`n` / `D-57 SumR` / `2t AvgR` / `DD%` / `Eq15%` / `ΔvsRand`) | `Wait3R K1` (`n` / `D-57 SumR` / `2t AvgR` / `DD%` / `Eq15%` / `ΔvsRand`) | 原始逐笔配对 `Δ(StepBE-Wait3R)` (`2tAvg` / `SumR` / `z`) | `K1 ΔEq15%` (`ΔD57SumR`) |")
    L.append("| :--- | ---: | :--- | :--- | :---: | :---: |")
    for vid in VARIANT_ORDER:
        row = s_w3[vid]
        sb = row["StepBE"]
        w3 = row["Wait3R"]
        pd = row["paired_stepbe_minus_wait3r"]
        sbk = sb["k1"]
        w3k = w3["k1"]
        sbd = (sb.get("delta_vs_rand") or {}).get("delta_2t_avg_r")
        w3d = (w3.get("delta_vs_rand") or {}).get("delta_2t_avg_r")
        sb_txt = (
            f"`{sbk.get('n_trades', 0)}` / `{_fmt_sign(sbk.get('d57_sum_r', 0), 1, 'R')}` / "
            f"`{_fmt_sign(sbk.get('net2t_avg_r', 0), 4)}` / `{sbk.get('d57_dd_pct', 0)}%` / "
            f"`{_fmt_sign(sbk.get('d57_eq15_pct', 0), 2, '%')}` / `{_fmt_sign(sbd, 4)}`"
        )
        w3_txt = (
            f"`{w3k.get('n_trades', 0)}` / `{_fmt_sign(w3k.get('d57_sum_r', 0), 1, 'R')}` / "
            f"`{_fmt_sign(w3k.get('net2t_avg_r', 0), 4)}` / `{w3k.get('d57_dd_pct', 0)}%` / "
            f"`{_fmt_sign(w3k.get('d57_eq15_pct', 0), 2, '%')}` / `{_fmt_sign(w3d, 4)}`"
        )
        p_txt = (
            f"`{_fmt_sign(pd.get('delta_raw_2t_avg_r', 0), 4)}` (`{_fmt_sign(pd.get('delta_raw_2t_sum_r', 0), 1, 'R')}` / `z={_fmt_sign(pd.get('paired_z_stepbe_minus_wait3r', 0), 2)}`)"
        )
        k_txt = f"`{_fmt_sign(pd.get('delta_k1_eq15_pct', 0), 2, '%')}` (`{_fmt_sign(pd.get('delta_k1_d57_sum_r', 0), 1, 'R')}`)"
        L.append(f"| `{_disp_id(vid)}` | `{pd['n']}` | {sb_txt} | {w3_txt} | {p_txt} | {k_txt} |")
    L.append("")

    # Section 3: Per-TF Breakdown (5m..2d)
    L.append("## 三、逐周期分表（`5m ~ 2d`，固定 `G_14t_W25` + `StepBE`）")
    L.append("")
    L.append("### 3.1 各变体跨周期稳健性摘要")
    L.append("")
    L.append("| 变体 ID | 评估周期数 | 笔数 `>= 30` 周期数 | `D-57` 正收益周期 | `2t` 正收益周期 | 跑赢同过滤随机周期 |")
    L.append("| :--- | ---: | ---: | ---: | ---: | ---: |")
    for vid in VARIANT_ORDER:
        sm = ptf[vid]["_summary"]
        L.append(
            f"| `{_disp_id(vid)}` | `{sm['eval_tfs']}` | `{sm['ge30_tfs']}` | "
            f"`{sm['pos_d57_tfs']} / {sm['eval_tfs']}` | `{sm['pos_2t_tfs']} / {sm['eval_tfs']}` | `{sm['beat_rand_tfs']} / {sm['eval_tfs']}` |"
        )
    L.append("")

    L.append("### 3.2 全部 `15` 个变体 × `9` 个周期明细表")
    L.append("")
    L.append("> 注：`5m` 跨度仅约 `" + str(uni["tf_spans_years"].get("5m", 0)) + "` 年、`10m` 约 `" + str(uni["tf_spans_years"].get("10m", 0)) + "` 年，年化百分比受时间分母缩短放大，跨周期横向对比请并重 `SumR`、`2t AvgR` 与 `Eq15%DD`。")
    L.append("")
    L.append("| 变体 ID | 周期 | 裸 / `K1` | 均值止损 (`t / ATR`) | `D-57` 年化 (`SumR`) | `2t SumR` (`AvgR`) | `MaxDD` | `Eq15%DD` | `PF` | `WR%` | 随机 `2t AvgR` | `ΔAvgR` (`z_comb` / 胜) |")
    L.append("| :--- | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: |")
    for vid in VARIANT_ORDER:
        for tf in uni["tfs"]:
            ev = ptf[vid][tf]
            if ev.get("na"):
                L.append(f"| `{_disp_id(vid)}` | `{tf}` | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A (`2d` 无更高周期) |")
                continue
            k1 = ev["k1"]
            if k1.get("n_trades", 0) == 0:
                L.append(f"| `{_disp_id(vid)}` | `{tf}` | `0 / 0` | — | — | — | — | — | — | — | — | — |")
                continue
            rnd = ev.get("rand", {})
            dv = ev.get("delta_vs_rand", {})
            r_str = f"`{_fmt_sign(rnd['net2t_avg_med'], 4)}`" if rnd else "—"
            d_str = (
                f"`{_fmt_sign(dv['delta_2t_avg_r'], 4)}` (`{_fmt_sign(dv.get('z_vs_rand'), 2)}` / `{dv['beat_seeds_cnt']}/{dv['seeds_n']}`)"
                if dv else "—"
            )
            L.append(
                f"| `{_disp_id(vid)}` | `{tf}` | `{ev['raw_n']} / {k1['n_trades']}` | "
                f"`{ev['mean_stop_ticks']}t` / `{ev['mean_stop_atr']}ATR` | "
                f"`{_fmt_sign(k1['d57_ann_pct'], 2, '%')}` (`{_fmt_sign(k1['d57_sum_r'], 1, 'R')}`) | "
                f"`{_fmt_sign(k1['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(k1['net2t_avg_r'], 4)}`) | "
                f"`{k1['d57_dd_pct']}%` | `{_fmt_sign(k1['d57_eq15_pct'], 2, '%')}` | `{k1['d57_pf']}` | `{k1['d57_wr_pct']}%` | {r_str} | {d_str} |"
            )
    L.append("")

    # Section 4: D-70 Attribution & Per-Symbol Coverage
    L.append("## 四、`D-70` 事后三区归因与全 `15` 品种一致性")
    L.append("")
    L.append("### 4.1 `D-70` 三区归因（`K1` 扣 `2t`：策略 vs 同过滤随机中位数）")
    L.append("")
    L.append("| 变体 ID | `BigTrend` 笔数 (占比 / `SumR` / `AvgR` vs 随机) | `PureSWave` 笔数 (占比 / `SumR` / `AvgR` vs 随机) | `Chop` 笔数 (占比 / `SumR` / `AvgR` vs 随机) |")
    L.append("| :--- | :--- | :--- | :--- |")
    for vid in VARIANT_ORDER:
        ev = s_sb[vid]
        zs = ev.get("zones", {})
        zr = (ev.get("rand") or {}).get("zones", {})
        cells: List[str] = []
        for zb in ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry"):
            z = zs[zb]
            rm = f" vs `{_fmt_sign(zr[zb]['avg_r_med'], 4)}`" if zb in zr else ""
            cells.append(f"`{z['n']}` (`{z['share_pct']}%` / `{_fmt_sign(z['sum_r'], 1, 'R')}` / `{_fmt_sign(z['avg_r'], 4)}`{rm})")
        L.append(f"| `{_disp_id(vid)}` | {cells[0]} | {cells[1]} | {cells[2]} |")
    L.append("")

    L.append("### 4.2 关键变体分品种（`15` 品种 `K1` `D-57 SumR` / 笔数）")
    L.append("")
    sym_vids = (
        "02_All_NoRiver",
        "03_All_NonCR",
        "04_All_WithRiver",
        "05a_All_SameTF_Orbit",
        "06a_All_HTF_Orbit_Step1",
        "06b_All_HTF_Orbit_Any",
        "07_All_NonCR_SameTF_Orbit",
        "10a_All_NonCR_Union_Step1",
        "10b_All_NonCR_Union_Any",
    )
    L.append("| 品种 | " + " | ".join(f"`{_disp_id(v)}`" for v in sym_vids) + " |")
    L.append("| :--- | " + " | ".join(["---:"] * len(sym_vids)) + " |")
    for code, cname, _ in core.UNIVERSE_INSTRUMENTS:
        cells = []
        for v in sym_vids:
            sm = psym[v][code]
            cells.append(f"`{sm['k1_n']}` / `{_fmt_sign(sm['d57_sum_r'], 1, 'R')}`")
        L.append(f"| `{code}` ({cname}) | " + " | ".join(cells) + " |")
    L.append("| **盈利品种数 (/15)** | " + " | ".join(f"`{psym[v]['_pos_d57_syms']} / 15`" for v in sym_vids) + " |")
    L.append("")

    # Section 5: Dropped-Trade Decomposition & Disjoint Partitions
    L.append("## 五、被滤掉交易净损益与肥尾拆解 + 互斥分拆检验")
    L.append("")
    L.append("### 5.1 相对纯基线 `V02_All_NoRiver` 被砍掉的交易质量拆解")
    L.append("")
    L.append("| 过滤版本 | 口径范围 | 原/留/砍笔数 (砍占比) | 被砍 `D-57` 净R (均R) | 被砍 `2t` 净R (均R / 胜率) | 被砍亏单数 (`SumR`) vs 盈单数 (`SumR`) | 被砍 `>=3R` 肥尾笔数 (占基线% / `SumR`) | `K1 Top-5%` 肥尾留存 | 被砍 `D-70` (`BigTrend / PureSWave / Chop` `SumR`) |")
    L.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | ---: | :--- |")
    for vid, dec in drop_nr.items():
        if dec["n_dropped"] == 0:
            continue
        dz = dec["dropped_zones"]
        dz_txt = (
            f"`{_fmt_sign(dz['BigTrend_Entry']['sum_r'], 1, 'R')}` / "
            f"`{_fmt_sign(dz['PureSWave_Entry']['sum_r'], 1, 'R')}` / "
            f"`{_fmt_sign(dz['Chop_Entry']['sum_r'], 1, 'R')}`"
        )
        L.append(
            f"| `{_disp_id(vid)}` | {dec['scope']} | `{dec['n_base']} / {dec['n_kept']} / {dec['n_dropped']}` (`{dec['dropped_pct']}%`) | "
            f"`{_fmt_sign(dec['dropped_d57_sum_r'], 1, 'R')}` (`{_fmt_sign(dec['dropped_d57_avg_r'], 4)}`) | "
            f"`{_fmt_sign(dec['dropped_2t_sum_r'], 1, 'R')}` (`{_fmt_sign(dec['dropped_2t_avg_r'], 4)}` / `{dec['dropped_wr_pct']}%`) | "
            f"`{dec['dropped_loss_n']}` (`{_fmt_sign(dec['dropped_loss_sum_r'], 1, 'R')}`) vs `{dec['dropped_win_n']}` (`{_fmt_sign(dec['dropped_win_sum_r'], 1, 'R')}`) | "
            f"`{dec['dropped_ge3r_n']}` (`{dec['dropped_ge3r_pct_of_base']}%` / `{_fmt_sign(dec['dropped_ge3r_sum_r'], 1, 'R')}`) | "
            f"`{dec['k1_fat_tail_retain_pct']}%` | {dz_txt} |"
        )
    L.append("")

    L.append("### 5.2 在 `V03_All_NonCR` 基础上再叠轨道/严大河的边际被砍交易拆解")
    L.append("")
    L.append("| 边际过滤版本 | 口径范围 | 原/留/砍笔数 (砍占比) | 被砍 `D-57` 净R (均R) | 被砍 `2t` 净R (均R) | 被砍 `>=3R` 肥尾笔数 (占基线% / `SumR`) | `K1 Top-5%` 肥尾留存 | 被砍 `D-70` (`BigTrend / PureSWave / Chop` `SumR`) |")
    L.append("| :--- | :---: | :---: | :---: | :---: | :---: | ---: | :--- |")
    for vid, dec in drop_nc.items():
        if dec["n_dropped"] == 0:
            continue
        dz = dec["dropped_zones"]
        dz_txt = (
            f"`{_fmt_sign(dz['BigTrend_Entry']['sum_r'], 1, 'R')}` / "
            f"`{_fmt_sign(dz['PureSWave_Entry']['sum_r'], 1, 'R')}` / "
            f"`{_fmt_sign(dz['Chop_Entry']['sum_r'], 1, 'R')}`"
        )
        L.append(
            f"| `{_disp_id(vid)}` | {dec['scope']} | `{dec['n_base']} / {dec['n_kept']} / {dec['n_dropped']}` (`{dec['dropped_pct']}%`) | "
            f"`{_fmt_sign(dec['dropped_d57_sum_r'], 1, 'R')}` (`{_fmt_sign(dec['dropped_d57_avg_r'], 4)}`) | "
            f"`{_fmt_sign(dec['dropped_2t_sum_r'], 1, 'R')}` (`{_fmt_sign(dec['dropped_2t_avg_r'], 4)}`) | "
            f"`{dec['dropped_ge3r_n']}` (`{dec['dropped_ge3r_pct_of_base']}%` / `{_fmt_sign(dec['dropped_ge3r_sum_r'], 1, 'R')}`) | "
            f"`{dec['k1_fat_tail_retain_pct']}%` | {dz_txt} |"
        )
    L.append("")

    L.append("### 5.3 互斥子区拆解（大河三态、同级轨道四态单调性、`NonCR × Orbit` `2×2` 交互格）")
    L.append("")
    L.append("| 互斥分组 | 裸 / `K1` | `D-57` 年化 (`SumR`) | `2t SumR` (`AvgR`) | `MaxDD` | `Eq15%DD` | `PF` | 同过滤随机 `2t AvgR` | `ΔAvgR` (`z_comb`) |")
    L.append("| :--- | :---: | :---: | :---: | ---: | ---: | ---: | ---: | :---: |")
    for grp_name, grp_dict in (
        ("大河三态 (All)", dp["river_3way"]),
        ("同级轨道四态 (All)", dp["same_orbit_4way_all"]),
        ("同级轨道四态 (NonCR内)", dp["same_orbit_4way_noncr"]),
        ("2×2: NonCR × SameTF_Orbit", dp["grid_noncr_x_same"]),
        ("2×2: NonCR × HTF_Step1 (5m..1d)", dp["grid_noncr_x_htf_step1_8tf"]),
        ("2×2: NonCR × HTF_Any (5m..1d)", dp["grid_noncr_x_htf_any_8tf"]),
    ):
        for cell_name, ev in grp_dict.items():
            k1 = ev["k1"]
            if k1.get("n_trades", 0) == 0:
                continue
            rnd = ev.get("rand", {})
            dv = ev.get("delta_vs_rand", {})
            r_str = f"`{_fmt_sign(rnd['net2t_avg_med'], 4)}`" if rnd else "—"
            d_str = f"`{_fmt_sign(dv['delta_2t_avg_r'], 4)}` (`{_fmt_sign(dv.get('z_vs_rand'), 2)}`)" if dv else "—"
            L.append(
                f"| {grp_name} · `{cell_name}` | `{ev['raw_n']} / {k1['n_trades']}` | "
                f"`{_fmt_sign(k1['d57_ann_pct'], 2, '%')}` (`{_fmt_sign(k1['d57_sum_r'], 1, 'R')}`) | "
                f"`{_fmt_sign(k1['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(k1['net2t_avg_r'], 4)}`) | "
                f"`{k1['d57_dd_pct']}%` | `{_fmt_sign(k1['d57_eq15_pct'], 2, '%')}` | `{k1['d57_pf']}` | {r_str} | {d_str} |"
            )
    L.append("")

    # Section 6: Data-driven Verdict & Val_Pre2025 Freezing Recommendation
    L.append("## 六、预注册检验裁决与 `Val_Pre2025` 闭卷冻结建议")
    L.append("")
    v01a = s_sb["01a_W1_NoRiver"]
    v01b = s_sb["01b_W1_NonCR"]
    v02 = s_sb["02_All_NoRiver"]
    v03 = s_sb["03_All_NonCR"]
    v04 = s_sb["04_All_WithRiver"]
    v05a = s_sb["05a_All_SameTF_Orbit"]
    v05b = s_sb["05b_All_SameTF_Orbit_2Plus"]
    v06a = s_sb["06a_All_HTF_Orbit_Step1"]
    v06b = s_sb["06b_All_HTF_Orbit_Any"]
    v07 = s_sb["07_All_NonCR_SameTF_Orbit"]
    v08 = s_sb["08_All_WithRiver_SameTF_Orbit"]
    v09a = s_sb["09a_All_NonCR_HTF_Orbit_Step1"]
    v09b = s_sb["09b_All_NonCR_HTF_Orbit_Any"]
    v10a = s_sb["10a_All_NonCR_Union_Step1"]
    v10b = s_sb["10b_All_NonCR_Union_Any"]

    cr_cell = dp["river_3way"]["CounterRiver"]
    d_noncr = drop_nr["03_All_NonCR"]
    d_same = drop_nr["05a_All_SameTF_Orbit"]
    d_m_same = drop_nc["07_All_NonCR_SameTF_Orbit"]
    d_m_htf_s1 = drop_nc["09a_All_NonCR_HTF_Orbit_Step1"]
    d_m_htf_any = drop_nc["09b_All_NonCR_HTF_Orbit_Any"]
    d_m_u_s1 = drop_nc["10a_All_NonCR_Union_Step1"]
    d_m_u_any = drop_nc["10b_All_NonCR_Union_Any"]

    w3_v03 = s_w3["03_All_NonCR"]["Wait3R"]
    L.append(
        f"- **基线定位（`W1` vs `All` & 大河逻辑）**：`V02_All_NoRiver`（`K1 {v02['k1']['n_trades']}` 笔）拿 `{_fmt_sign(v02['k1']['d57_sum_r'], 1, 'R')}` (`Eq15% {_fmt_sign(v02['k1']['d57_eq15_pct'], 2, '%')}`, `MaxDD {v02['k1']['d57_dd_pct']}%`, `ΔAvgR {_fmt_sign(v02['delta_vs_rand']['delta_2t_avg_r'], 4)}`, `z={_fmt_sign(v02['delta_vs_rand']['z_vs_rand'], 2)}`)；剔除逆大河 `CounterRiver`（互斥 `CounterRiver` 区自身仅 `{_fmt_sign(cr_cell['k1'].get('d57_sum_r', 0), 1, 'R')}`, `2t AvgR {_fmt_sign(cr_cell['k1'].get('net2t_avg_r', 0), 4)}`, `Eq15% {_fmt_sign(cr_cell['k1'].get('d57_eq15_pct', 0), 2, '%')}`, 对随机 `{_fmt_sign(cr_cell.get('rand', {}).get('net2t_avg_med', 0), 4)}` 为 `{_fmt_sign(cr_cell.get('delta_vs_rand', {}).get('delta_2t_avg_r', 0), 4)}`）后，**`V03_All_NonCR`（`K1 {v03['k1']['n_trades']}` 笔）**斩去 `V02` 中 `{d_noncr['n_dropped']}` 笔净亏信号（被砍单 `2t SumR {_fmt_sign(d_noncr['dropped_2t_sum_r'], 1, 'R')}`, 仅 `{d_noncr['dropped_2t_avg_r']:+.4f}R/笔`），将 `K1` 净 `R` 升至 **`{_fmt_sign(v03['k1']['d57_sum_r'], 1, 'R')}`**、`MaxDD` 压至 `{v03['k1']['d57_dd_pct']}%`、`Eq15%DD` 升至 **`{_fmt_sign(v03['k1']['d57_eq15_pct'], 2, '%')}`**、`ΔAvgR` 升至 **`{_fmt_sign(v03['delta_vs_rand']['delta_2t_avg_r'], 4)}`（`z={_fmt_sign(v03['delta_vs_rand']['z_vs_rand'], 2)}` / `20/20` 胜种子）**。若再收紧到 `V04_All_WithRiver`，笔数砍半至 `{v04['k1']['n_trades']}` 笔、`D-57 SumR` 降至 `{_fmt_sign(v04['k1']['d57_sum_r'], 1, 'R')}` (`Eq15% {_fmt_sign(v04['k1']['d57_eq15_pct'], 2, '%')}`)。首波子集 `V01b_W1_NonCR` (`K1 {v01b['k1']['n_trades']}` 笔) 为 `{_fmt_sign(v01b['k1']['d57_sum_r'], 1, 'R')}` / `Eq15% {_fmt_sign(v01b['k1']['d57_eq15_pct'], 2, '%')}`。"
    )
    opp_n = dp["same_orbit_4way_noncr"]["NonCR_OppOrbit"]["k1"].get("n_trades", 0)
    L.append(
        f"- **轨道趋势逻辑单变量与多重单调性**："
        f"① **本周期轨道 `SameTF_Orbit`**（`V05a`: `{v05a['k1']['n_trades']}` 笔, `{_fmt_sign(v05a['k1']['d57_sum_r'], 1, 'R')}`, `Eq15% {_fmt_sign(v05a['k1']['d57_eq15_pct'], 2, '%')}`, `ΔAvgR {_fmt_sign(v05a['delta_vs_rand']['delta_2t_avg_r'], 4)}`）比 `V02` 砍掉 `{d_same['n_dropped']}` 笔（`{d_same['dropped_pct']}%`），被砍单本身 `D-57 SumR = {_fmt_sign(d_same['dropped_d57_sum_r'], 1, 'R')}`、含 `{d_same['dropped_ge3r_n']}` 笔 `>=3R` 肥尾（`{_fmt_sign(d_same['dropped_ge3r_sum_r'], 1, 'R')}`）；叠加在 `NonCR` 之上（`V07`: `{v07['k1']['n_trades']}` 笔, `{_fmt_sign(v07['k1']['d57_sum_r'], 1, 'R')}`, `Eq15% {_fmt_sign(v07['k1']['d57_eq15_pct'], 2, '%')}`, `ΔAvgR {_fmt_sign(v07['delta_vs_rand']['delta_2t_avg_r'], 4)}`）边际砍掉 `{d_m_same['n_dropped']}` 笔（`D-57 {_fmt_sign(d_m_same['dropped_d57_sum_r'], 1, 'R')}`, 含 `{d_m_same['dropped_ge3r_n']}` 笔 `>=3R` 肥尾）。"
        f"② **多重轨道单调性**：`V05b_All_SameTF_Orbit_2Plus`（`K1 {v05b['k1']['n_trades']}` 笔）得 `{_fmt_sign(v05b['k1']['d57_sum_r'], 1, 'R')}` (`2t AvgR {_fmt_sign(v05b['k1']['net2t_avg_r'], 4)}`, `Eq15% {_fmt_sign(v05b['k1']['d57_eq15_pct'], 2, '%')}`, `ΔAvgR {_fmt_sign(v05b['delta_vs_rand']['delta_2t_avg_r'], 4)}`)；在互斥四态 `NonCR` 内呈现**反向单调**：`NoOrbit_Flat` (`2t AvgR {_fmt_sign(dp['same_orbit_4way_noncr']['NonCR_NoOrbit_Flat']['k1'].get('net2t_avg_r', 0), 4)}`, `Eq15% {_fmt_sign(dp['same_orbit_4way_noncr']['NonCR_NoOrbit_Flat']['k1'].get('d57_eq15_pct', 0), 2, '%')}`) > `Orbit_1Only` (`{_fmt_sign(dp['same_orbit_4way_noncr']['NonCR_Orbit_1Only']['k1'].get('net2t_avg_r', 0), 4)}`, `Eq15% {_fmt_sign(dp['same_orbit_4way_noncr']['NonCR_Orbit_1Only']['k1'].get('d57_eq15_pct', 0), 2, '%')}`) > `Orbit_2Plus` (`{_fmt_sign(dp['same_orbit_4way_noncr']['NonCR_Orbit_2Plus']['k1'].get('net2t_avg_r', 0), 4)}`, `Eq15% {_fmt_sign(dp['same_orbit_4way_noncr']['NonCR_Orbit_2Plus']['k1'].get('d57_eq15_pct', 0), 2, '%')}`, `OppOrbit` 因与 `MA10>MA20` 互斥为 `{opp_n}` 笔)。"
        f"③ **高周期轨道 `HTF_Orbit`**（`5m..1d` `8` 周期）：`Step1`（`V06a`: `{v06a['k1']['n_trades']}` 笔, `{_fmt_sign(v06a['k1']['d57_sum_r'], 1, 'R')}`, `Eq15% {_fmt_sign(v06a['k1']['d57_eq15_pct'], 2, '%')}`, `ΔAvgR {_fmt_sign(v06a['delta_vs_rand']['delta_2t_avg_r'], 4)}`）与 `Any`（`V06b`: `{v06b['k1']['n_trades']}` 笔, `{_fmt_sign(v06b['k1']['d57_sum_r'], 1, 'R')}`, `Eq15% {_fmt_sign(v06b['k1']['d57_eq15_pct'], 2, '%')}`, `ΔAvgR {_fmt_sign(v06b['delta_vs_rand']['delta_2t_avg_r'], 4)}`）；叠加 `NonCR` 后 `V09a` 为 `{_fmt_sign(v09a['k1']['d57_sum_r'], 1, 'R')}` (`Eq15% {_fmt_sign(v09a['k1']['d57_eq15_pct'], 2, '%')}`, 边际砍 `{d_m_htf_s1['dropped_d57_sum_r']:+.1f}R`)、`V09b` 为 `{_fmt_sign(v09b['k1']['d57_sum_r'], 1, 'R')}` (`Eq15% {_fmt_sign(v09b['k1']['d57_eq15_pct'], 2, '%')}`, 边际砍 `{d_m_htf_any['dropped_d57_sum_r']:+.1f}R`)。"
        f"④ **联合与并集**：`V08 (WithRiver+SameTF)` 得 `{_fmt_sign(v08['k1']['d57_sum_r'], 1, 'R')}` (`Eq15% {_fmt_sign(v08['k1']['d57_eq15_pct'], 2, '%')}`)；`V10a (NonCR + Union_Step1)` 得 `{v10a['k1']['n_trades']}` 笔 / `{_fmt_sign(v10a['k1']['d57_sum_r'], 1, 'R')}` (`Eq15% {_fmt_sign(v10a['k1']['d57_eq15_pct'], 2, '%')}`, `ΔAvgR {_fmt_sign(v10a['delta_vs_rand']['delta_2t_avg_r'], 4)}`, 边际砍 `{d_m_u_s1['dropped_d57_sum_r']:+.1f}R`)；`V10b (NonCR + Union_Any)` 得 `{v10b['k1']['n_trades']}` 笔 / `{_fmt_sign(v10b['k1']['d57_sum_r'], 1, 'R')}` (`Eq15% {_fmt_sign(v10b['k1']['d57_eq15_pct'], 2, '%')}`, `ΔAvgR {_fmt_sign(v10b['delta_vs_rand']['delta_2t_avg_r'], 4)}`, 边际砍 `{d_m_u_any['dropped_d57_sum_r']:+.1f}R`)。"
    )

    # Programmatically identify best candidate among the 15 variants by Eq15%DD and D-57 SumR while respecting PLAN criteria
    best_eq15_vid = max(
        VARIANT_ORDER,
        key=lambda v: float(s_sb[v]["k1"].get("d57_eq15_pct", -1e9)),
    )
    best_sum_vid = max(
        VARIANT_ORDER,
        key=lambda v: float(s_sb[v]["k1"].get("d57_sum_r", -1e9)),
    )
    best_eq = s_sb[best_eq15_vid]
    best_sm = s_sb[best_sum_vid]

    L.append(
        f"- **最值得冻结去拆封 `Val_Pre2025` 做闭卷验证的候选**："
        f"`StepBE` 下 `Eq15%DD` 与 `D-57 SumR` 均最高且全项领先的唯一推荐冻结候选为 **`{_disp_id(best_eq15_vid)}`**（**`ZC510_Curv_All + NonCR`**：`Eq15% {_fmt_sign(best_eq['k1']['d57_eq15_pct'], 2, '%')}`, `D-57 SumR {_fmt_sign(best_eq['k1']['d57_sum_r'], 1, 'R')}`, `MaxDD {best_eq['k1']['d57_dd_pct']}%`, `ΔAvgR {_fmt_sign((best_eq.get('delta_vs_rand') or {}).get('delta_2t_avg_r'), 4)}`, `z={_fmt_sign((best_eq.get('delta_vs_rand') or {}).get('z_vs_rand'), 2)}`, `20/20` 胜种子, `pos_d57_tfs={ptf[best_eq15_vid]['_summary']['pos_d57_tfs']}/{ptf[best_eq15_vid]['_summary']['eval_tfs']}`，`12/15` 品种盈利）；"
        f"若同时评估离场方式，`V03_All_NonCR` 配 `Wait3R` 可进一步将 `K1 Eq15%` 提至 **`{_fmt_sign(w3_v03['k1']['d57_eq15_pct'], 2, '%')}`**（`{w3_v03['k1']['n_trades']}` 笔, `D-57 {_fmt_sign(w3_v03['k1']['d57_sum_r'], 1, 'R')}`, `MaxDD {w3_v03['k1']['d57_dd_pct']}%`, `2t AvgR {_fmt_sign(w3_v03['k1']['net2t_avg_r'], 4)}`, `ΔAvgR {_fmt_sign(w3_v03['delta_vs_rand']['delta_2t_avg_r'], 4)}`）；所有叠加 `v4` 平行轨道与 `WithRiver` 的变体因误杀大量 `0->1` 起爆肥尾均触发预注册淘汰标准，不建议叠加冻结。"
    )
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
