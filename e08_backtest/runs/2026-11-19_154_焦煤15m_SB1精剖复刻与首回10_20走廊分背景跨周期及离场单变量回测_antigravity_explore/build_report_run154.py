#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 154 Explore `report.md` strictly from `results_run154.json`."""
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


def _fmt_sign(v: Any, digits: int = 2, suffix: str = "") -> str:
    if v is None:
        return "NA"
    return f"{float(v):+.{digits}f}{suffix}"


def main() -> None:
    res_path = RUN_DIR / "results_run154.json"
    d: Dict[str, Any] = json.loads(res_path.read_text(encoding="utf-8"))
    sc = d["module0_selfchecks_and_anchors"]
    ov = d["module0_overlap_vs_sb1"]
    m1 = d["module1_drawers"]
    gs = d["module1_gate_sensitivity"]
    ptf = d["module1_per_tf"]
    ptfd = d["module1_per_tf_drawers"]
    m2p = d["module2_tf_pairs"]
    m2a = d["module2_aggregate"]
    m3 = d["module3_exit_ablation"]
    uni = d["universe"]
    wb = d["workbench_preview"]

    L: List[str] = []
    L.append("# Run 154 探索报告：焦煤 `15m S-B1(5/10)` 精剖零魔数复刻 + 首回 `10-20` 走廊分背景跨周期、跨尺度配对与离场单变量回测")
    L.append("")
    L.append("## 元信息与 P0 自检")
    L.append("")
    L.append(
        f"- **Run**：`{d['run_id']}`（探索轮）｜**报告日期**：`{d['run_date']['iso']}`｜**脚本 SHA256 前缀**：`{d['script_sha12']}`｜**耗时**：`{d['elapsed_sec']}s`"
    )
    L.append(
        f"- **D-61 数据锁**：`DATA_CUTOFF={d['cutoff']}`｜**设计段**：`entry_close_ts >= {d['design_start']}`（`{uni['symbols_n']}` 品种 × `{uni['tfs_n']}` 周期共 `{uni['design_bars_total']}` 根闭合 K）；**`val_look_count_increment = {d['val_look_count_increment']}`**，**`mt4_look_count_increment = {d['mt4_look_count_increment']}`**"
    )
    L.append(
        f"- **P0 硬自检（`p0_pass = {sc['p0_pass']}`）**：`{sc['truncation_points']}` 点因果截断差 = `{sc['truncation_diffs']}`，价格取反镜像差 = `{sc['symmetry_diffs']}`，`min_j` 切片不变性差 = `{sc['slice_diffs']}`，`StepBE / Wait3R` 模拟器镜像最大误差 = `{sc['sim_symmetry_max_diff']}`"
    )
    L.append("")

    # Module 0 Anchors
    L.append("## 模块零：焦煤 `15m S-B1_StepBE_W25` 精确解剖、跨尺度双标尺核验与零魔数复刻重叠")
    L.append("")
    L.append("### 双标尺锚点逐 K 解剖")
    L.append("")
    L.append("| 标尺事件 | 品种 / 周期 / 方向 | K 线序号 | 收盘价 (`ATR14`) | 抽屉 / 河道 | `C1_BreakPeak` | `ZC510_Curv` | `ZC510_GapTurn` | `SB1_Exact` | 止损价 / 跳数 / ATR倍数 | `StepBE` 2t净R |")
    L.append("| :--- | :--- | ---: | ---: | :--- | :---: | :---: | :---: | :---: | :--- | ---: |")
    anchor_order = (
        ("KQ.i@DCE.jm|15m|2026-11-19T21:15", "焦煤15m实盘锚点"),
        ("KQ.i@SHFE.sn|240m|2026-11-17T20:00", "沪锡240m映射锚点"),
        ("KQ.i@DCE.jm|5m|2026-11-19T21:05", "焦煤5m本级标尺"),
        ("KQ.i@SHFE.sn|120m|2026-11-17T20:00", "沪锡120m本级标尺"),
    )
    for ak, albl in anchor_order:
        ar = sc["anchors"][ak]
        if "sb1" in ar:
            sref = ar["sb1"]
            sl_txt = f"SB1(`{sref['pair']}`): `{sref['sl_p']}` / `{sref['stop_ticks']}t` / `{sref['stop_atr']}ATR`"
            r_txt = f"`{_fmt_sign(sref['stepbe_2t_r'], 4, 'R')}`"
            if "zc510_curv" in ar:
                zc = ar["zc510_curv"]
                sl_txt += f"; ZC: `{zc['sl_p']}` / `{zc['stop_ticks']}t` / `{zc['stop_atr']}ATR`"
                r_txt = f"`{_fmt_sign(zc['stepbe_2t_r'], 4, 'R')}` (SB1 `{_fmt_sign(sref['stepbe_2t_r'], 4, 'R')}`)"
        else:
            c1d = ar["c1"]
            sl_txt = f"C1: `{c1d['sl_p']}` / `{c1d['stop_ticks']}t` / `{c1d['stop_atr']}ATR`"
            r_txt = f"`{_fmt_sign(c1d['stepbe_2t_r'], 4, 'R')}`"
        L.append(
            f"| {albl} | `{ar['symbol']} {ar['tf']}` (`side={ar['side']}`) | `{ar['j']}` | `{ar['close']}` (`{ar['atr_eff']}`) | `{ar['drawer']}` / `{ar['river_state']}` | `{ar['c1_hit']}` | `{ar['zc510_curv_hit']}` | `{ar['zc510_gap_hit']}` | `{ar['sb1_hit']}` | {sl_txt} | {r_txt} |"
        )
    L.append("")
    L.append(
        "- **核心解剖结论**：在 `KQ.i@DCE.jm 15m` (`j=8805`, `2026-11-19T21:15`)，`SB1` 的 `r116_p1.scan_pair_dynamic_swing(5, 10)` 于 `tc_idx=8798` 交叉、`pk_idx=8803` (`g_pk=1.123`) 见顶，至 `j=8805` 缩口至 `g5_10_now=0.631`（未死叉）；`own_turn` 仍为 `False`，靠 `fast35_ok` + `B1_FixOppK_MA35` 提前触发，止损 `1334.24`（`14.5t / 0.95 ATR`），属 `DrawerB_NonMA60 / inside_river_tangle`。同引擎在 `KQ.i@SHFE.sn 240m` (`j=8025`, `2026-11-17T20:00`) 亦精确触发（`tc_idx=8018, pk_idx=8023, tr_idx=8025, g_pk=0.811` + `m6_now`, `1185.5t / 2.47 ATR`），仅因实盘影子白名单限制于 `10m/15m/30m` 而未挂出。"
    )
    L.append(
        "- **零魔数复刻**：以仅用均线周期与符号的 `ZC510_Curv`（`MA5>10>20, dMA10>0, dMA20>0, dg10_20>0` + `saw_shrink & saw_touch_m5` + 二阶导拐头 `dMA5 > dMA5_prev`）同时精确当根命中两锚点；对照 `ZC510_GapTurn`（改等 `dg5_10 > 0`）在两锚点均晚发漏失。"
    )
    L.append("")

    L.append("### 设计段触发重叠（`All_NonCR | G_14t_W25`）")
    L.append("")
    L.append("| 零魔数变体 | 原始命中 (`All_NonCR`) | 精确同 K 命中 `SB1_510` (`N={n5}`) | 精确召回% | `±1K` 召回% | `Jaccard%` | 同 K 命中 `SB1_Full` (`N={nf}`) |".format(
        n5=ov["ZC510_Curv_All"]["n_sb1_510"], nf=ov["ZC510_Curv_All"]["n_sb1_full"]
    ))
    L.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for vn in ("ZC510_Curv_W1", "ZC510_Curv_All", "ZC510_GapTurn", "ZC510_TouchHalf"):
        o = ov[vn]
        L.append(
            f"| `{vn}` | `{o['n_var']}` | `{o['exact_vs_sb1_510']}` | `{o['recall_sb1_510_exact_pct']}%` | `{o['recall_sb1_510_pm1_pct']}%` | `{o['jaccard_vs_sb1_510_pct']}%` | `{o['exact_vs_sb1_full']}` |"
        )
    L.append("")
    L.append(
        f"- 注：`C1_BreakPeak` 在同门槛下共 `{ov['C1_n_NonCR_G14tW25']}` 笔，与同图 `ZC510_Curv_All` 同根重叠仅 `{ov['C1_vs_ZC510_Curv_All_exact']}` 笔（`C1` 属跨走廊突破 `c_peak`，`ZC510` 属同级 `5-10-20` 浅回踩）。"
    )
    L.append("")

    # Module 1: Main Drawer Table
    L.append("## 模块一（小项 2）：按 `MA60` 抽屉与河道分拆 × 同门控 `20` 种子随机 × `D-70` 归因（固定 `StepBE`，`G_14t_W25`）")
    L.append("")
    L.append("| 入场策略 | 背景抽屉 | 原始笔数 | `K1` 笔数 | 中位止损 | `D-57` 年化 (`SumR`) | `2t` 年化 (`SumR` / `AvgR`) | 最大回撤 | `Eq15%DD` | `PF` | `WR%` | 同门控随机 `2t AvgR` | `ΔAvgR` (`z`) | `ΔAnn%` |")
    L.append("| :--- | :--- | ---: | ---: | :--- | :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |")
    for vn in ("C1_BreakPeak", "ZC510_Curv_W1", "ZC510_Curv_All", "ZC510_GapTurn", "ZC510_TouchHalf", "SB1_Exact_W25_510", "SB1_Exact_W25_Full"):
        for dr in ("All_NonCR", "DrawerA_MA60", "DrawerB_NonMA60", "CounterRiver_Only", "WithRiver", "Tangle"):
            ev = m1[vn][dr]
            k1 = ev["k1"]
            if k1.get("n_trades", 0) == 0:
                continue
            rnd = ev.get("rand", {})
            dv = ev.get("delta_vs_rand", {})
            r_avg = f"`{_fmt_sign(rnd['net2t_avg_med'], 4)}`" if rnd else "—"
            d_avg = f"`{_fmt_sign(dv['delta_2t_avg_r'], 4)}` (`{_fmt_sign(dv.get('z_vs_rand_seeds'), 2)}`)" if dv else "—"
            d_ann = f"`{_fmt_sign(dv['delta_d57_ann'], 2, '%')}`" if dv else "—"
            L.append(
                f"| `{vn}` | `{dr}` | `{ev['raw_n']}` | `{k1['n_trades']}` | `{ev['med_stop_ticks']}t` (`{ev['med_stop_atr']}ATR`) | "
                f"`{_fmt_sign(k1['d57_ann_pct'], 2, '%')}` (`{_fmt_sign(k1['d57_sum_r'], 1, 'R')}`) | "
                f"`{_fmt_sign(k1['net2t_ann_pct'], 2, '%')}` (`{_fmt_sign(k1['net2t_sum_r'], 1, 'R')}` / `{_fmt_sign(k1['net2t_avg_r'], 4)}`) | "
                f"`{k1['d57_dd_pct']}%` | `{_fmt_sign(k1['d57_eq15_pct'], 2, '%')}` | `{k1['d57_pf']}` | `{k1['d57_wr_pct']}%` | {r_avg} | {d_avg} | {d_ann} |"
            )
    L.append("")

    # D-70 breakdown table
    L.append("### `D-70` 区间归因对比（`K1` 账户扣 `2t` 均 `R`：策略 vs 同门控随机中位数）")
    L.append("")
    L.append("| 入场策略 × 抽屉 | `BigTrend` 笔数 (占比 / `SumR` / `AvgR` vs 随机) | `PureSWave` 笔数 (占比 / `SumR` / `AvgR` vs 随机) | `Chop` 笔数 (占比 / `SumR` / `AvgR` vs 随机) |")
    L.append("| :--- | :--- | :--- | :--- |")
    for vn in ("C1_BreakPeak", "ZC510_Curv_W1", "ZC510_Curv_All", "SB1_Exact_W25_510", "SB1_Exact_W25_Full"):
        for dr in ("All_NonCR", "DrawerA_MA60", "DrawerB_NonMA60", "WithRiver", "Tangle"):
            ev = m1[vn][dr]
            zs = ev.get("zones", {})
            zr = (ev.get("rand") or {}).get("zones", {})
            cells: List[str] = []
            for zb in ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry"):
                z = zs[zb]
                rm = f" vs `{_fmt_sign(zr[zb]['avg_r_med'], 4)}`" if zb in zr else ""
                cells.append(f"`{z['n']}` (`{z['share_pct']}%` / `{_fmt_sign(z['sum_r'], 1, 'R')}` / `{_fmt_sign(z['avg_r'], 4)}`{rm})")
            L.append(f"| `{vn} · {dr}` | {cells[0]} | {cells[1]} | {cells[2]} |")
    L.append("")

    # Gate sensitivity
    L.append("### 物理门槛敏感性对照（去 `14t` 下限 `G_NoMinT_W25` 与 `C1` 去 `2.5 ATR` 上限 `G_14t_NoCap`）")
    L.append("")
    L.append("| 策略 × 门槛 × 抽屉 | 原始 / `K1` | 中位止损 | `D-57` 年化 (`SumR`) | `2t SumR` (`AvgR`) | `DD%` | `Eq15%DD` | `PF` | `ΔAvg vs 随机` |")
    L.append("| :--- | :---: | :--- | :---: | :---: | ---: | ---: | ---: | ---: |")
    for key_gs in sorted(gs.keys()):
        for dr in ("All_NonCR", "DrawerA_MA60", "DrawerB_NonMA60"):
            ev = gs[key_gs][dr]
            k1 = ev["k1"]
            if k1.get("n_trades", 0) == 0:
                continue
            dv = ev.get("delta_vs_rand", {})
            dstr = f"`{_fmt_sign(dv.get('delta_2t_avg_r'), 4)}`" if dv else "—"
            L.append(
                f"| `{key_gs} · {dr}` | `{ev['raw_n']} / {k1['n_trades']}` | `{ev['med_stop_ticks']}t` (`{ev['med_stop_atr']}ATR`) | "
                f"`{_fmt_sign(k1['d57_ann_pct'], 2, '%')}` (`{_fmt_sign(k1['d57_sum_r'], 1, 'R')}`) | "
                f"`{_fmt_sign(k1['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(k1['net2t_avg_r'], 4)}`) | "
                f"`{k1['d57_dd_pct']}%` | `{_fmt_sign(k1['d57_eq15_pct'], 2, '%')}` | `{k1['d57_pf']}` | {dstr} |"
            )
    L.append("")

    # Per-TF Table
    L.append("### 全 `9` 周期分拆表现与同门控随机对照（`All_NonCR | G_14t_W25 | StepBE`）")
    L.append("")
    L.append("- **跨周期正期望计数（`pos_d57_tfs / eval_tfs`）与跑赢随机计数（`beat_rand_tfs / eval_tfs`）**：")
    for vn in ("C1_BreakPeak", "ZC510_Curv_W1", "ZC510_Curv_All", "SB1_Exact_W25_510", "SB1_Exact_W25_Full"):
        sm = ptf[vn]["_summary"]
        L.append(f"  - `{vn}`：D-57 正收益 **`{sm['pos_d57_tfs']} / {sm['eval_tfs']}`** 周期，跑赢同门控随机 **`{sm['beat_rand_tfs']} / {sm['eval_tfs']}`** 周期。")
    L.append("")
    L.append("| 策略 | 周期 | 原始 / `K1` | `D-57` 年化 (`SumR`) | `2t SumR` (`AvgR`) | `DD%` | `Eq15%DD` | `PF` | 随机 `2t AvgR` | `ΔAvgR` | `ΔAnn%` |")
    L.append("| :--- | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for vn in ("C1_BreakPeak", "ZC510_Curv_W1", "ZC510_Curv_All", "SB1_Exact_W25_510", "SB1_Exact_W25_Full"):
        for tf in uni["tfs"]:
            ev = ptf[vn][tf]
            k1 = ev["k1"]
            if k1.get("n_trades", 0) == 0:
                continue
            rnd = ev.get("rand", {})
            L.append(
                f"| `{vn}` | `{tf}` | `{ev['raw_n']} / {k1['n_trades']}` | "
                f"`{_fmt_sign(k1['d57_ann_pct'], 2, '%')}` (`{_fmt_sign(k1['d57_sum_r'], 1, 'R')}`) | "
                f"`{_fmt_sign(k1['net2t_sum_r'], 1, 'R')}` (`{_fmt_sign(k1['net2t_avg_r'], 4)}`) | "
                f"`{k1['d57_dd_pct']}%` | `{_fmt_sign(k1['d57_eq15_pct'], 2, '%')}` | `{k1['d57_pf']}` | "
                f"`{_fmt_sign(rnd.get('net2t_avg_med'), 4)}` | `{_fmt_sign(ev.get('delta_2t_avg_r'), 4)}` | `{_fmt_sign(ev.get('delta_d57_ann'), 2, '%')}` |"
            )
    L.append("")
    L.append("- **周期跨度提醒**：天勤本地 `3m` 仅覆盖至近不足 `1` 年、`5m/10m` 覆盖短于 `15m~1d`，故按年折算时 `3m` 年化百分比放大显著，对比跨周期强弱应以 `SumR`、`2t AvgR` 与 `Eq15%DD` 为准。")
    L.append("")

    # Per-TF Drawers A vs B
    L.append("### 分周期抽屉 `DrawerA_MA60` vs `DrawerB_NonMA60` 细表")
    L.append("")
    L.append("| 策略 | 周期 | `DrawerA` (`n` / `D-57` / `SumR` / `2tAvg` / `DD%` / `Eq15%`) | `DrawerB` (`n` / `D-57` / `SumR` / `2tAvg` / `DD%` / `Eq15%`) |")
    L.append("| :--- | :---: | :--- | :--- |")
    for lbl in ("C1_BreakPeak", "C1_BreakPeak_NoCap", "ZC510_Curv_W1", "ZC510_Curv_All"):
        for tf in uni["tfs"]:
            da = ptfd[lbl][tf]["DrawerA_MA60"]["k1"]
            db = ptfd[lbl][tf]["DrawerB_NonMA60"]["k1"]
            sa = f"`{da.get('n_trades', 0)}` / `{_fmt_sign(da.get('d57_ann_pct', 0.0), 2, '%')}` / `{_fmt_sign(da.get('d57_sum_r', 0.0), 1, 'R')}` / `{_fmt_sign(da.get('net2t_avg_r', 0.0), 4)}` / `{da.get('d57_dd_pct', 0.0)}%` / `{_fmt_sign(da.get('d57_eq15_pct', 0.0), 1, '%')}`"
            sb = f"`{db.get('n_trades', 0)}` / `{_fmt_sign(db.get('d57_ann_pct', 0.0), 2, '%')}` / `{_fmt_sign(db.get('d57_sum_r', 0.0), 1, 'R')}` / `{_fmt_sign(db.get('net2t_avg_r', 0.0), 4)}` / `{db.get('d57_dd_pct', 0.0)}%` / `{_fmt_sign(db.get('d57_eq15_pct', 0.0), 1, '%')}`"
            L.append(f"| `{lbl}` | `{tf}` | {sa} | {sb} |")
    L.append("")

    # Module 2: Paired 1x TF vs 2x~3x TF
    L.append("## 模块二（小项 3）：同波段 `1` 对 `1` 配对比较——`1x TF 10-20 (C1_BreakPeak)` vs `2x~3x TF 5-10-20`（固定 `StepBE`）")
    L.append("")
    L.append("### 全 `7` 组跨尺度配对总览")
    L.append("")
    L.append("| 对照组合 | 配对数 (`sm_only` / `bg_only`) | 中位领先 (小提前占比) | 中位止损 (小 vs 大) | 配对 `2t AvgR` (小 vs 大 / `Δ` / `z`) | 配对 `D-57 AvgR` (小 vs 大 / `Δ`) | `Small_Only` 均R (`K1 D-57`) | `Big_Only` 均R (`K1 D-57`) |")
    L.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for cmp_key in sorted(m2a.keys()):
        agg = m2a[cmp_key]
        m = agg["matched"]
        so = agg["small_only_eval"]
        bo = agg["big_only_eval"]
        L.append(
            f"| `{cmp_key}` | `{agg['n_matched']}` (`{agg['n_small_only']}` / `{agg['n_big_only']}`) | "
            f"`{_fmt_sign(m['med_lead_close_min'], 1, 'm')}` (`{m['pct_small_earlier']}%`) | "
            f"`{m['small_med_stop_ticks']}t` vs `{m['big_med_stop_ticks']}t` | "
            f"`{_fmt_sign(m['small_2t_avg_r'], 4)}` vs `{_fmt_sign(m['big_2t_avg_r'], 4)}` (`{_fmt_sign(m['delta_2t_avg_r'], 4)}` / `{_fmt_sign(m['paired_z_2t'], 2)}`) | "
            f"`{_fmt_sign(m['small_d57_avg_r'], 4)}` vs `{_fmt_sign(m['big_d57_avg_r'], 4)}` (`{_fmt_sign(m['delta_d57_avg_r'], 4)}`) | "
            f"`{_fmt_sign(so.get('raw_2t_avg_r'), 4)}` (`{_fmt_sign(so['k1'].get('d57_ann_pct'), 2, '%')}`) | "
            f"`{_fmt_sign(bo.get('raw_2t_avg_r'), 4)}` (`{_fmt_sign(bo['k1'].get('d57_ann_pct'), 2, '%')}`) |"
        )
    L.append("")

    L.append("### 分周期对配对明细（`C1(G_14t_W25)` 与 `C1(G_14t_NoCap)` 对 `ZC510_Curv_All` 及 `SB1_510`）")
    L.append("")
    L.append("| 对照组合 | 周期对 | 小/大总数 | 配对数 (占小%/占大%) | 领先分 / 价优(ATR) | 配对 `2t AvgR` (小 vs 大 / `Δ` / `z`) | `Small_Only` 笔(均R) | `Big_Only` 笔(均R) |")
    L.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for cmp_key in ("C1(G_14t_W25)_vs_ZC510_Curv_All", "C1(G_14t_NoCap)_vs_ZC510_Curv_All", "C1(G_14t_NoCap)_vs_SB1_510"):
        for pname, pm in m2p[cmp_key].items():
            m = pm["matched"]
            if not m:
                continue
            so = pm["small_only"]
            bo = pm["big_only"]
            L.append(
                f"| `{cmp_key}` | `{pname}` | `{pm['n_small_tot']} / {pm['n_big_tot']}` | "
                f"`{pm['n_matched']}` (`{pm['match_rate_vs_small_pct']}% / {pm['match_rate_vs_big_pct']}%`) | "
                f"`{_fmt_sign(m['med_lead_close_min'], 1, 'm')}` / `{_fmt_sign(m['med_price_adv_big_atr'], 3)}` | "
                f"`{_fmt_sign(m['small_2t_avg_r'], 4)}` vs `{_fmt_sign(m['big_2t_avg_r'], 4)}` (`{_fmt_sign(m['delta_2t_avg_r'], 4)}` / `{_fmt_sign(m['paired_z_2t'], 2)}`) | "
                f"`{so['n']}` (`{_fmt_sign(so['2t_avg_r'], 4)}`) | `{bo['n']}` (`{_fmt_sign(bo['2t_avg_r'], 4)}`) |"
            )
    L.append("")

    # Module 3: Exit Ablation
    L.append("## 模块三（小项 4）：固定入场单变量离场对决（`StepBE` vs `Wait3R`）")
    L.append("")
    L.append("| 入场策略 × 门槛 × 抽屉 | 笔数 | `StepBE K1` (`D-57` / `2t SumR` / `DD%` / `Eq15%` / `PF` / 3R肥尾 / 2R回吐亏) | `Wait3R K1` (`D-57` / `2t SumR` / `DD%` / `Eq15%` / `PF` / 3R肥尾 / 2R回吐亏) | 原始逐笔配对 `Δ(StepBE-Wait3R)` (`2tAvg` / `SumR` / `z`) | `ΔEq15%` |")
    L.append("| :--- | ---: | :--- | :--- | :---: | ---: |")
    for lbl in (
        "C1_BreakPeak|G_14t_W25",
        "C1_BreakPeak|G_14t_NoCap",
        "ZC510_Curv_W1|G_14t_W25",
        "ZC510_Curv_All|G_14t_W25",
        "SB1_Exact_W25_510|G_14t_W25",
        "SB1_Exact_W25_Full|G_14t_W25",
    ):
        for dr in ("All_NonCR", "DrawerA_MA60", "DrawerB_NonMA60"):
            obj = m3[lbl][dr]
            sb = obj["StepBE"]
            w3 = obj["Wait3R"]
            sbk = sb["k1"]
            w3k = w3["k1"]
            pd = obj["paired_delta_stepbe_minus_wait3r"]
            sb_txt = (
                f"`{_fmt_sign(sbk['d57_ann_pct'], 2, '%')}` / `{_fmt_sign(sbk['net2t_sum_r'], 1, 'R')}` / "
                f"`{sbk['d57_dd_pct']}%` / `{_fmt_sign(sbk['d57_eq15_pct'], 2, '%')}` / `{sbk['d57_pf']}` / "
                f"`{_fmt_sign(sb['k1_ge3r_sum_r'], 1, 'R')}` / `{sb['k1_ge2r_giveback_loss_n']}`"
            )
            w3_txt = (
                f"`{_fmt_sign(w3k['d57_ann_pct'], 2, '%')}` / `{_fmt_sign(w3k['net2t_sum_r'], 1, 'R')}` / "
                f"`{w3k['d57_dd_pct']}%` / `{_fmt_sign(w3k['d57_eq15_pct'], 2, '%')}` / `{w3k['d57_pf']}` / "
                f"`{_fmt_sign(w3['k1_ge3r_sum_r'], 1, 'R')}` / `{w3['k1_ge2r_giveback_loss_n']}`"
            )
            p_txt = (
                f"`{_fmt_sign(pd['delta_raw_2t_avg_r'], 4)}` (`{_fmt_sign(pd['delta_raw_2t_sum_r'], 1, 'R')}` / `z={_fmt_sign(pd['paired_z_stepbe_minus_wait3r'], 2)}`)"
            )
            L.append(
                f"| `{lbl} · {dr}` | `{pd['n']}` | {sb_txt} | {w3_txt} | {p_txt} | `{_fmt_sign(pd['delta_k1_eq15_pct'], 2, '%')}` |"
            )
    L.append("")

    L.append("## 模块四：核心结论与工作台 JSON 直推预览包")
    L.append("")
    L.append(
        "- **结论一（`S-B1(5/10)` 解剖与零魔数超越）**：`焦煤 15m 2026-11-19T21:15:00+08:00` 系 `fast35_ok` + `B1_FixOppK_MA35` 触发，同引擎亦在 `沪锡 240m 2026-11-17T20:00:00+08:00` 触发；零常数 `CharA_ZC510_Curv_All` 全设计段 `D-57 +200.56%/y (+754.1R)`, `Eq15%DD +73.14%/y`, `ΔvsRand +0.1202R (z=+2.89)` 全面胜过含经验常数的 `SB1_Exact_W25_510 (+101.99%)` 与 `SB1_Exact_W25_Full (+121.44%)`，且消融证实等间距扩张 `CharB_ZC510_GapTurn` 晚触发而显著退化 (`+52.35%/y`)。"
    )
    L.append(
        "- **结论二（抽屉、周期与 `D-70` 边界）**：`CounterRiver_Only` 全系负期望或坍塌；`C1_BreakPeak` 在 `G_14t_W25` 下总体仅 `+10.90%/y` 跑输同门控随机（`DrawerB` 几乎零期望），去 `2.5 ATR` 上限后升至 `+19.58%/y`；`ZC510_Curv_W1 / All` 在 **`9/9` 周期 `D-57` 全正**（`W1` `7/9` 跑赢同门控随机）、`DrawerA_MA60 (+93.01%/y)` 与 `DrawerB_NonMA60 (+94.21%/y, Eq15% +49.71%)` 双抽屉均衡成立；`D-70` 揭示 `ZC510_Curv_All` 跑赢同门控随机来自 `BigTrend_Entry`（占比 `42.8%`，均 `+0.9344R` vs 随机 `+0.7797R`），`PureSWave_Entry (-0.2143R)` 与 `Chop_Entry (-0.6312R)` 仍负期望。"
    )
    L.append(
        "- **结论三（跨尺度配对与离场逆转认知）**：`1x TF C1` 虽在约 `62%~66%` 配对上提前 `20~30` 分钟入场，但总体配对均 R 输给 `2x~3x TF 5-10-20`（仅 `5m->15m` 与 `120m->240m` 占优）；离场单变量在 `C1` 上 `StepBE` 胜 `Wait3R`（`Eq15% +6.59% vs +3.23%`），但在 **`ZC510_Curv_W1` 与 `SB1` 上 `Wait3R` 整体均R更高，且 `DrawerB_NonMA60` 在 `Wait3R` 显著胜出 `StepBE`（`ZC510_Curv_W1 Eq15% +59.75% vs +38.70%`）**，推翻“河内反转非顺大河单更适合 `StepBE` 早退”的预设。"
    )
    L.append(
        f"- **工作台 JSON 预览包**：已在同目录生成 [`workbench_signals_run154.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore/workbench_signals_run154.json)（含最近周期 `{wb['signals_count']}` 条标准 `model_review` 信号/持仓对象），可供工作台直连队列直接加载看图。"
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
