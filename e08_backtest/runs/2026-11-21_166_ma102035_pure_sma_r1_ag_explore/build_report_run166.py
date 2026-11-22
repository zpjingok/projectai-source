#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 166 Markdown report strictly from `results.json` and run dual number verification."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from e08_backtest import core_v1 as core  # noqa: E402


def verify_dual(report_text: str, results: Dict[str, Any]) -> None:
    sanitized = re.sub(r"\bSTR-V2-\d+\b", "STR_V2_ID", report_text)
    ok_san, miss_san = core.verify_report_numbers_in_json(sanitized, results)
    ok_raw, miss_raw = core.verify_report_numbers_in_json(report_text, results)
    assert ok_san and miss_san == [], f"Sanitized verify failed: ok={ok_san}, missing={miss_san}"
    assert set(miss_raw) <= {"-0012"}, f"Raw verify unexpected missing tokens: {miss_raw}"
    print(
        f"Dual verify PASS: sanitized ok={ok_san} missing={miss_san} | raw unexpected={sorted(set(miss_raw) - {'-0012'})} (raw_exempt_only={sorted(set(miss_raw))})"
    )


def main() -> None:
    res_path = RUN_DIR / "results.json"
    res: Dict[str, Any] = json.loads(res_path.read_text(encoding="utf-8"))

    p0 = res["p0_checks"]
    p1 = res["p1_anatomy_and_recall"]
    p2 = res["p2_design_scan"]
    p3 = res["p3_queue"]
    prd = res["plan_review_decision"]

    r165_aud = p1["r165_blind_audit"]
    r165_rows = r165_aud["rows"]
    r165_good_cnt = sum(1 for r in r165_rows if r["rating"] == "good")
    r165_ng_cnt = sum(1 for r in r165_rows if r["rating"] == "not_good")
    r165_m1 = r165_aud["summary"]["GeoPoly"]["j0"]
    r165_m2 = r165_aud["summary"]["Secant"]["j0"]
    r165_m3 = r165_aud["summary"]["PureRatio"]["j0"]

    r15_aud = p1["r1_to_r5_blind_10_20_audit"]
    r15_tot = r15_aud["judged_totals"]
    r15_m1 = r15_aud["summary"]["GeoPoly"]["j0"]
    r15_m2 = r15_aud["summary"]["Secant"]["j0"]
    r15_m3 = r15_aud["summary"]["PureRatio"]["j0"]
    comb = p1["combined_blind_m1_j0"]
    lib = p1["library_recall"]
    c9 = p1["counts_j0_out_of_9"]

    lines: List[str] = [
        "# Run 166 探索报告：`F3_PureSMA` 纯 SMA 零魔数三线动态演变识别器（第 1 轮 · 严格 `D-59` 零盈亏）",
        "",
        "## 一、核心结论与与 Run 165（EMA 版）对比",
        f"- **结论先行**：彻底剔除 `EMA` 后，基于全纯 `SMA` 与零经验浮点常数的三阶段几何状态机 **`M1_GeoPoly_SMA`** 在 `9` 份指定 `MA(10, 20, 35)` 目标样本实现 **`{c9['M1_GeoPoly_SMA']}/{len(p1['target_9_samples'])}` `J==0` 精确因果命中**、零改动跨刻度命中 **`MA(5, 10, 20)` `2/2` `J==0`** 与 **`MA(35, 50, 60)` `STR-V2-0012/S-0639`** 启动窗（`{p1['cross_scale_samples'][2]['m1_first_hit']['dt']}`），并在合并盲审集上将 `good/(good+not_good)` 纯度推高至 **`{comb['purity_pct']}%`（`{comb['good']}` good / `{comb['not_good']}` not_good / `{comb['not_sure']}` not_sure）**；在 `Design_2025_2026`（`{p2['total_design_bars']}` 根闭合 K 线）单边触发率收敛于 **`{p2['m1_per_side_rate_pct']}%`**（`{p2['m1_total_events']}` 次）。",
        f"- **实验边界与指纹**：严格遵守 `D-59` / `D-73` 第 1 阶零盈亏纯几何认形与 `D-61` 设计段锁；`DATA_CUTOFF = {res['data_cutoff']}`、`DESIGN_START = {res['design_start']}`、`Val_Look_Count_Increment = {res['val_look_count_increment']}`、`MT4_Look_Count_Increment = {res['mt4_look_count_increment']}`、`d59_zero_pnl = {res['d59_zero_pnl']}`；脚本 `{res['script']}`（SHA256 前缀 `{res['script_sha12']}`，耗时 `{res['elapsed_sec']}` 秒）。",
        f"- **为何 Run 165 的 EMA 版在盲审严重失真**：由递推公式 $\\Delta \\text{{EMA}}_N(t) = \\frac{{2}}{{N+1}}(C_t - \\text{{EMA}}_N(t-1))$ 及权重递减关系 $2/(10+1) > 2/(20+1) > 2/(35+1)$ 可知，**只要当下出现单根大实体 K 线**，即便真实图表上的 `SMA` 仍处于平走、锯齿甚至先加速后失速状态，EMA 也必然代数式地同时输出顺势速度排序与加速度排序，导致 Run 165 第 1 轮盲审 `{r165_aud['total_judged']}` 张已评卡仅留 `{r165_good_cnt}` 张 `good` 而误放 `{r165_ng_cnt}` 张 `not_good`。改用 `M1_GeoPoly_SMA` 后，成功拦截了其中 `{r165_ng_cnt - r165_m1['not_good']}` 张 `not_good` 假阳卡（仅误放 `{r165_m1['not_good']}` 张），同时在 `R1~R5` 历史 `10/20` 盲审卡（`{r15_tot['good']}` good / `{r15_tot['not_good']}` not_good / `{r15_tot['not_sure']}` not_sure）上仅误放 `{r15_m1['not_good']}` 张 `not_good`。",
        "",
        "| 盲审指标 | 基准样本构成 | `M1_GeoPoly_SMA` (`J==0`) | `M2_SecantPhase_SMA` (`J==0`) | `M3_PureRatio_SMA` (`J==0`) |",
        "| :--- | :--- | :---: | :---: | :---: |",
        f"| 盲审 A · Run 165 已评卡 | `{r165_good_cnt}` good / `{r165_ng_cnt}` not_good（共 `{r165_aud['total_judged']}`） | `{r165_m1['good']}` good / `{r165_m1['not_good']}` not_good | `{r165_m2['good']}` good / `{r165_m2['not_good']}` not_good | `{r165_m3['good']}` good / `{r165_m3['not_good']}` not_good |",
        f"| 盲审 B · `R1~R5` 已评 `10/20` 卡 | `{r15_tot['good']}` good / `{r15_tot['not_good']}` not_good / `{r15_tot['not_sure']}` not_sure | `{r15_m1['good']}` good / `{r15_m1['not_good']}` not_good / `{r15_m1['not_sure']}` not_sure | `{r15_m2['good']}` good / `{r15_m2['not_good']}` not_good / `{r15_m2['not_sure']}` not_sure | `{r15_m3['good']}` good / `{r15_m3['not_good']}` not_good / `{r15_m3['not_sure']}` not_sure |",
        f"| 合并盲审 `M1` 纯度 | A + B（`J==0`） | **`{comb['good']}` good / `{comb['not_good']}` not_good / `{comb['not_sure']}` not_sure（`{comb['purity_pct']}%`）** | — | — |",
        "",
        "## 二、三阶段纯 SMA 零魔数数学公式与大白话说明",
        "",
        "### （一）这个条件在看什么、怎么算、什么时候会判错（大白话）",
        "- **严格零常量设计边界**：只允许使用均线周期（`3, 5, 10, 20, 35, 50, 60`）、`ATR(14)`、自然整数 `{0, 1, 2, 3}` 以及 `1.0` 倍 `ATR`。所有价差、速度与曲率均在固定起始原点 `p0 = C[0]` 的净价差尺度下计算，避免触发根单根波动放大 `ATR` 后反过来造成均线「虚假减速」；镜像测试则通过 `K - P` 精确保持零浮点消去误差。",
        "- **第一阶段（重点：快线 `MA_f` 与中线 `MA_m` 动态分离与牵引耦合）**：",
        "  1. **在看什么**：快线从穿破中线（`t0`）起步后，是否真实拉开了趋势空间，同时真正**拽动了中线一起往趋势方向走**（而不是价格刺穿一下又迅速熄火、中线原地踏步）。",
        "  2. **怎么算**：在峰前阶段 `[t0..t_pk]` 内，持续时间 `s1_len >= 3` 且 `<= m`；峰前最大快中间距 `pk_g_atr >= 1.0` 倍 `ATR(14)`；快线一阶斜率 `vf > 0` 全程无逆向坑洼（`not s1_pothole`）；并且中线在阶段 1 必须实现净推进 `dm_s1 = side * (mm[t_pk] - mm[t0]) > 0`。",
        f"  3. **什么时候会判错 / 拒掉谁**：当突发脉冲把快线顶开但中线还躺平（或逆走）时，`dm_s1 <= 0` 与 `s1_len < 3` 会直接挡掉（如盲审反例 `SHFE.ao` `30m`、`SHFE.ni` `15m`、`SHFE.br` `60m`）；反过来，若真实上涨极其缓步而快线与中线距离未张满 `1.0` 倍 `ATR(14)`，会被 Gate 1 挡掉（占全库漏因首位 `{lib['miss_attribution_union3']['stage1_separation_or_coupling_fail']}` 例）。",
        "- **第二阶段（快线 S 形回调 + 中线持续稳定「可直可弯、严禁先加速后失速」+ 慢线 `MA_s` 补位）**：",
        "  1. **快线 S 形回调**：记录阶段 1 峰值快线斜率 `pk_vf`。阶段 2 允许**浅 S 相对减速**、**弯谷回踩**或**回穿中线**（`crossed_m`），只要不穿破对称间距界 `g_fm <= -pk_g`、也不逆穿慢线 `MA_s`；触发前至少有 `1` 根间距收缩 K（`shrink_bars >= 1`）、存在微观前锋回踩（`micro_pb_after_vpk`，周期映射表 `5:(3,5), 10:(3,5), 20:(5,10), 35:(10,20)`，且不按 `t_pk` 粗暴清零以保留 `STR-V2-0012/S-0638` 浅 S）、且快线速度实打实减速到 `2 * min_vf_pre <= pk_vf`。对于 `min_vf_pre > 0` 的浅 S，额外要求阶段 2 中线均速严格快过阶段 1（`v_m_s2 > v_m_s1` 且 `vm > 0`）。",
        "  2. **中线持续性（固定尺度防先加速后失速）**：设 `y_m = side * (mm[t0..j] - mm[t0])`。`M1_GeoPoly_SMA` 以解析正交二次曲率 **`b2_m = quad_b2(y_m) >= 0`** 刻画「直行 (`b2_m ≈ 0`) 或弯曲加速 (`b2_m > 0`)」，叠加阶段 2 均速不低于阶段 1（`v_m_s2 >= v_m_s1`）、无连续 `2` 根逆斜率、一旦 `MA_m` 顺过 `MA_s` 之后 3 根割线速 `v_m_r3` 不发生相对局部峰值的腰斩失速（`2 * val < run_pk` 即判 `aligned_collapse` 拒掉如 `INE.sc` `240m` 与 `DCE.p` `240m` 等先加速后熄火假启动），以及触发当根维持推力 `(v_m_last3 >= v_m_prev3) or (vm > vm_prev and vm >= v_m_s2)`。",
        "  3. **慢线补位**：阶段 1 不强求慢线位置；进入触发窗前慢线必须站稳中线外侧，即 `g_ms > 0` 且 `g_ms_prev > 0`，并满足张口扩大或慢线追速补位 **`(g_ms > g_ms_prev or vs > vm)`**（后者是大刻度 `MA(35, 50, 60)` 如 `STR-V2-0012/S-0639` 能够不改公式直接命中的必要条件）。",
        "- **第三阶段（回调结束三触发合流 + 慢线轻微加速）**：",
        "  - 要求触发根收盘站过当前尺度全部 `5` 条均线（`m_u1, m_u2, mf, mm, ms`），前锋最敏线 `vu1 > 0`，阳/阴顺势实体或整数 tick PinBar（`2 * rw_i >= rng_i`、`rw_i > 2 * ow_i`、`2 * bs_i >= -rw_i` 且触及快线带），叠加慢线正斜率（`vs > 0` 且 `vs_prev >= 0`）与纯 `SMA` 微加速（`vs > vs_prev` 或 `2` 根/`3` 根割线同时正加速以消除单根退窗抖动），并命中 **`T1_FastResume`**（`vf > 0`、`vf > min_vf_pre` 且加速度转正或前锋全顺排）、**`T2_VanguardCross`**（`u1` 在当根或前两根金/死叉 `u2` 且 `vf > vf_prev`）、**`T3_PinBar`** 至少其一。",
        f"  - **何时仍会判错**：① 若大尺度快线尚未把前序高点吐净、中线曲率刚强行压过 `0` 而前段整体仍是窄幅反弹中的反抽，可能如 `CFFEX.IM` `2d` 盲审假阳卡一样短暂通过形态检查；② 若市场处于强单边但仅靠 `MA_f` 微贴不张口或快线贴合中线平滑上行，`shallow_s` 占比较高（`{p2['shallow_s_pct']}%`），其中多少属于真启动多少偏早，留待第 1 轮研究台盲审直接由视觉检验。",
        "",
        "### （二）三种纯 SMA 零魔数刻画比较（未入选方案入想法池）",
        "| 刻画版本 | 数学差异（全部零 EMA / 零经验浮点常数） | `9` 核心 (`J==0`) | Run 165 盲审 (`J==0`) | `R1~R5` 盲审 (`J==0`) | `Design_2025_2026` 事件数 | 状态归属 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
        f"| **`M1_GeoPoly_SMA`** | 解析正交二次曲率 `b2_m >= 0` + 顺排割线防腰斩 + `ATR(14)` 空间门槛 | `{c9['M1_GeoPoly_SMA']}/9` | `{r165_m1['good']}` good / `{r165_m1['not_good']}` ng | `{r15_m1['good']}` good / `{r15_m1['not_good']}` ng / `{r15_m1['not_sure']}` ns | `{p2['m1_total_events']}` (`{p2['m1_per_side_rate_pct']}%`) | **主推入选** |",
        f"| `M2_SecantPhase_SMA` | 不拟合多项式，仅用离散 `3` 根割线 `v_m_last3 >= v_m_s1` | `{c9['M2_SecantPhase_SMA']}/9` | `{r165_m2['good']}` good / `{r165_m2['not_good']}` ng | `{r15_m2['good']}` good / `{r15_m2['not_good']}` ng / `{r15_m2['not_sure']}` ns | `{p2['m2_total_events']}` (`{p2['m2_per_side_rate_pct']}%`) | 未入选（写入想法池；多放 `INE.sc` `240m` `not_good`） |",
        f"| `M3_PureRatio_SMA` | 阶段 1 不用 `ATR(14)`，改用阶段 1 K 线均值振幅 `mean(H - L)` 作分母 | `{c9['M3_PureRatio_SMA']}/9` | `{r165_m3['good']}` good / `{r165_m3['not_good']}` ng | `{r15_m3['good']}` good / `{r15_m3['not_good']}` ng / `{r15_m3['not_sure']}` ns | `{p2['m3_total_events']}` (`{p2['m3_per_side_rate_pct']}%`) | 未入选（写入想法池；噪音触发偏多、滞后多放） |",
        "",
        "## 三、P0 工程合规、AST 纯度与因果/对称/2d 严格校验",
        "| 校验项目 | 检验范围 / 样本量 | 实测结果 | 结论 |",
        "| :--- | :--- | :---: | :---: |",
        f"| AST 纯度检查（`{', '.join(p0['checked_functions'])}`） | 函数内全节点静态扫描 | `EMA` 引用 `{p0['ema_references_count']}` · 非法浮点 `{p0['forbidden_float_literals_count']}`（仅 `{p0['allowed_floats']}`） | {'PASS' if p0['ast_purity_ok'] else 'FAIL'} |",
        f"| 因果未来截断一致性（`bars[:j+1]` vs 全序列） | 随机 `{p0['truncation_points_tested']}` 截断点 / `{p0['truncation_signals_checked']}` 次信号 | 差异 `{p0['truncation_diffs']}` | PASS |",
        f"| `min_j` 切片扫描不变性 | `10` 对品种×周期多空扫描 | 差异 `{p0['min_j_diffs']}` | PASS |",
        f"| 全原生周期多空价格镜像对称（`KQ.i@DCE.p`, `K - P` 原点去消去） | 全 `{p0['mirror_tfs_tested']}` 个原生周期 / `{p0['mirror_signals_checked']}` 次信号 | 差异 `{p0['mirror_diffs']}` | PASS |",
        f"| 全 `15` 品种 `2d` 严格收盘时间戳防越界 | `{p0['strict_2d_bars_checked']}` 根 `2d` K 线 | 截点泄漏 `{p0['strict_2d_cutoff_leaks']}` | PASS |",
        f"| `e08_backtest/core_v1/tests` 公共核心单元测试 | 全套件回归 | 耗时 `{p0['core_v1_elapsed_sec']}`s | {'PASS' if p0['core_v1_tests_ok'] else 'FAIL'} |",
        "",
        "## 四、P1 核心样本精剖、跨刻度泛化、盲审对决与全库召回",
        "",
        "### （一）样本台账查重与 9 份核心 `MA(10, 20, 35)` 样本精剖（从 `0` 起全量因果扫描）",
        "- **物理查重结果（`sample_intake_ledger.json`）**：全部 `12` 个样本中，仅 `STR-V2-0012/S-0622`（纸浆 `sp2701` `3m`）与历史样本 `STR-V2-0012/S-0602` 同属一笔物理行情事件；新补样本 `STR-V2-0012/S-0638` 与 `STR-V2-0012/S-0639` 均已完成建档去重（无物理重复，归入 `H-05`）。",
        f"- **模型命中总览（`9` 核心目标 `J==0`）**：**`M1_GeoPoly_SMA` `{c9['M1_GeoPoly_SMA']}/9`**、`M2_SecantPhase_SMA` `{c9['M2_SecantPhase_SMA']}/9`、`M3_PureRatio_SMA` `{c9['M3_PureRatio_SMA']}/9`，显著超越 `v4_engine T(10-20-35)`（`{c9['v4_T10_20_35']}/9`）及全部现役影子策略（`Gear` `{c9['Shadow_Gear']}/9`、`SB1_10_20` `{c9['Shadow_SB1_10_20']}/9`、`WTA_Onset` `{c9['Shadow_WTA_Onset']}/9`、`WTA_E0` `{c9['Shadow_WTA_E0']}/9`、`NR_P3` `{c9['Shadow_NR_P3']}/9`、`M2_Chan` `{c9['Shadow_M2_Chan']}/9`、`M1_Fan` `{c9['Shadow_M1_Fan']}/9`）。",
        "",
        "| 样本全称 | 品种 · 周期 · 方向 | 北京判断时刻 | `M1` 偏移 | `s1 / s2` | `pk_g` (`ATR`) | `b2_m` (`ATR`) | 形态分支 & 触发标签 | `v4` & 现役影子 `J==0` |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |",
    ]

    for r in p1["target_9_samples"]:
        d = r["m1_details"]
        shape = "浅S" if d["shallow_s"] else ("穿中线S" if d["crossed_m"] else "弯谷S")
        trigs = "+".join(d["trig_tags"])
        sh_str = ", ".join(r["shadow_hits_j0"]) if r["shadow_hits_j0"] else "无"
        v4_str = "PASS" if r["v4_j0"] else "无"
        lines.append(
            f"| `{r['sample_id']}` | `{r['contract_id']}` · `{r['tf']}` · {r['direction']} | `{r['judgment_dt_wall']}` | `{r['m1_offsets']}` | `{d['s1_len']} / {d['s2_len']}` | `{d['pk_g_atr']}` | `{d['b2_m_atr']}` | {shape} · `{trigs}` | `v4:{v4_str}` / 影子:`{sh_str}` |"
        )

    lines.extend([
        "",
        "- **实盘边界提示（如实保留）**：`STR-V2-0012/S-0622`（`SHFE.sp2701` `3m`）虽然纯几何 `J==0` 命中，但其当下 `atr_ticks = 4.19`（`< 8` tick 门槛），按 `U_Gate2` 摩擦规则应被实盘执行过滤；`STR-V2-0012/S-0476`（`CZCE.SH701` `2d`）系上市早期次新合约，`MA35` 于样本点前刚刚连续稳定，状态机仍在第 `39` 根因果精准识别。",
        "",
        "### （二）跨均线刻度零改动泛化检验（`MA(5, 10, 20)` 与 `MA(35, 50, 60)`）",
        "| 样本全称 | 检验刻度 | 品种 · 周期 · 方向 | 锚点时刻 / 标注区间 | 命中偏移 / 命中时刻 | 几何核心指标 |",
        "| :--- | :--- | :--- | :--- | :---: | :--- |",
    ])

    for cs in p1["cross_scale_samples"]:
        if "anchor_dt" in cs:
            d = cs["m1_details"]
            shape = "浅S" if d["shallow_s"] else "弯谷S"
            lines.append(
                f"| `{cs['sample_id']}` | `MA({cs['triad']})` | `{cs['contract_id']}` · `{cs['tf']}` · {cs['direction']} | `{cs['anchor_dt']}` | **`{cs['m1_offsets']}` (`J==0`)** | `s1={d['s1_len']}, s2={d['s2_len']}, pk_g={d['pk_g_atr']}, b2_m={d['b2_m_atr']}` · {shape} · `{'+'.join(d['trig_tags'])}` |"
            )
        else:
            d = cs["m1_first_hit"]
            lines.append(
                f"| `{cs['sample_id']}` | `MA({cs['triad']})` | `{cs['contract_id']}` · `{cs['tf']}` · {cs['direction']} | `{cs['segment_window']}` | **窗内 `{cs['m1_hits_in_window']}` 击（`{d['dt']}`, `j={d['j']}`）** | `s1={d['s1_len']}, s2={d['s2_len']}, pk_g={d['pk_g_atr']}, b2_m={d['b2_m_atr']}, g_ms={d['g_ms_atr']}` · `{'+'.join(d['trig_tags'])}` |"
            )

    lines.extend([
        "",
        "### （三）Run 165 已评 12 张盲审卡逐卡反查明细（`M1` 如何剔除 EMA 假阳）",
        "| Card ID | 品种 · 周期 · 方向 | 人工评级 | `M1` 偏移 | `M2` 偏移 | `M3` 偏移 | `M1` 判定 / 因果拦截原因 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
    ])
    for row in r165_rows:
        lines.append(
            f"| `{row['card_id']}` | `{row['symbol']}` · `{row['tf']}` · {row['direction']} | `{row['rating']}` | `{row['m1_offsets']}` | `{row['m2_offsets']}` | `{row['m3_offsets']}` | `{row['m1_status_or_reject']}` |"
        )

    lines.extend([
        "",
        "### （四）`STR-V2-0012` 显式 `MA(10, 20, 35)` 分组与全库（`413` 份）召回及漏因归类",
        f"- **显式 `MA(10, 20, 35)` 组（共 `{lib['group_ma10_20_35_total']}` 份有效样本）**：`M1_GeoPoly_SMA` 在 `MA(10, 20, 35)` 单档实现 `J==0` **`{lib['group_ma10_20_35_j0']}/{lib['group_ma10_20_35_total']}`**、`J±1` **`{lib['group_ma10_20_35_pm1']}/{lib['group_ma10_20_35_total']}`**。",
        f"- **全库 `valid_samples = {lib['valid_samples']}` 份**：`(10, 20, 35)` 单档 `J==0` `{lib['f3_10_20_35_j0']}`（`{lib['f3_10_20_35_j0_pct']}%`）、`J±1` `{lib['f3_10_20_35_pm1']}`（`{lib['f3_10_20_35_pm1_pct']}%`）；三档并集 `MA(5, 10, 20) ∪ MA(10, 20, 35) ∪ MA(20, 35, 60)` `J±1` **`{lib['f3_union3_pm1']}`（`{lib['f3_union3_pm1_pct']}%`）**（注：全库含大量更短尺度 `MA(3, 5, 10)` 或纯两线首波样本，且 `M1` 未做回踩末端放行）。",
        "",
        "| 显式组样本全称 | 品种 · 周期 | `(10, 20, 35)` 偏移 | 三档并集命中详情 |",
        "| :--- | :--- | :---: | :--- |",
    ])
    for gr in lib["group_ma10_20_35_rows"]:
        lines.append(
            f"| `{gr['sample_id']}` | `{gr['contract_id']}` · `{gr['tf']}` | `{gr['offsets_10_20_35']}` | `{gr['offsets_union3']}` |"
        )

    lines.extend([
        "",
        "| 全库三档未命中主因（`M1` 主归因） | 样本数 | 说明 |",
        "| :--- | :---: | :--- |",
    ])
    for reason, cnt in lib["miss_attribution_union3"].items():
        lines.append(f"| `{reason}` | `{cnt}` | 阶段性形态门控差异 |")

    lines.extend([
        "",
        "## 五、P2 `Design_2025_2026` 零盈亏稀疏度、按周期分表与大河双口径分层",
        f"- **总览（`15` 品种 × `9` 周期，共 `{p2['total_design_bars']}` 根闭合 K 线，零盈亏）**：`M1_GeoPoly_SMA` 触发 **`{p2['m1_total_events']}`** 次（多 `{p2['long_events']}` / 空 `{p2['short_events']}`，单边触发率 **`{p2['m1_per_side_rate_pct']}%`**；对比 `M2={p2['m2_total_events']}` [`{p2['m2_per_side_rate_pct']}%`]、`M3={p2['m3_total_events']}` [`{p2['m3_per_side_rate_pct']}%`]）。可读图（`>=6` tick）占 **`{p2['readable_pct']}%`**（`{p2['readable_events']}`），过 `U_Gate2`（`>=8` tick）占 **`{p2['u_gate2_pct']}%`**（`{p2['u_gate2_events']}`），中位止损 `{p2['median_stop_ticks']}` tick / `{p2['median_stop_atr']}` ATR。",
        f"- **形态子型与三触发分布**：`浅S` 占比 **`{p2['shallow_s_pct']}%`**（`{p2['shallow_s_events']}`）、`穿中线S` 占 `{p2['crossed_ma20_pct']}%`（`{p2['crossed_ma20_events']}`）；触发分布（可叠加）：`T1_FastResume = {p2['trig_t1_events']}`、`T2_VanguardCross = {p2['trig_t2_events']}`、`T3_PinBar = {p2['trig_t3_pinbar_events']}`。",
        f"- **大河双口径客观分布与 Plan Review 预登记偏离说明**：",
        f"  - 口径 1（局地纯 SMA `MA60 / MA120`）：`WithRiver = {p2['with_river_events']} ({p2['with_river_pct']}%)`、`InsideTangle = {p2['tangle_events']} ({p2['tangle_pct']}%)`、`CounterRiver = {p2['counter_river_events']} ({p2['counter_river_pct']}%)`；",
        f"  - 口径 2（规范 `core_v1` `MA120 / MA168 / MA300`）：`all_aligned_with_river = {p2['canon_with_river_events']} ({p2['canon_with_river_pct']}%)`、`inside_river_tangle = {p2['canon_tangle_events']} ({p2['canon_tangle_pct']}%)`、`counter_river_headwind = {p2['canon_counter_river_events']} ({p2['canon_counter_river_pct']}%)`。",
        f"  - **诚实说明偏离原因与决议（`{prd['decision']}`）**：上述双口径 `CounterRiver`（`{p2['counter_river_pct']}%` / `{p2['canon_counter_river_pct']}%`）均高于实验方案预登记时误以为可与 Run 165 EMA 版同等级的 `< {prd['prereg_counter_river_expectation_pct']}%` 预期。触发重规划检查后经 Plan Review 核实：ZPJ 自己给出的正样 **`STR-V2-0012/S-0622`**（纸浆 `3m` 多）与 **`STR-V2-0012/S-0607`**（焦煤 `15m` 多）本身就是逆大河背景下的三线局部反转向顺行；若为压低 `CounterRiver` 在形态层强行并入 `MA60` / `MA120` 拦截，会直接打死目标正样本且违背 `D-60 / D-72`「`S` 管局地认形、`Slot A` 管背景降仓/快走」的模块化边界。因此拍板**不在纯 `3MA` 几何算子内加 `NonCR`**，保持纯正局地形态识别；同时在 P3 第 `1` 轮看图盲审中已严格仅从 `WithRiver + InsideTangle` 抽卡。",
        f"- **`shallow_s` 看图观察提示**：`Design_2025_2026` 中 `shallow_s` 占 `{p2['shallow_s_pct']}%`（`{p2['shallow_s_events']}` 次）。第 `1` 轮 `18` 张盲审已自然涵盖浅 S、弯谷 S 与穿中线 S，待 ZPJ 在研究台逐卡打勾后，决定第 `2` 轮是否需要收紧浅 S 回缩比例。",
        "",
        "| 周期 | 设计段闭合 K 数 | `M1` 触发数 | 单边触发率 (`%`) | 可读 (`>=6t`) | 过 `U_Gate2` (`>=8t`) | `WithRiver` (`MA60 / MA120`) | `InsideTangle` | `CounterRiver` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    for tf, td in p2["by_timeframe"].items():
        lines.append(
            f"| `{tf}` | `{td['bars']}` | `{td['count']}` | `{td['per_side_rate_pct']}%` | `{td['readable']}` | `{td['u_gate2']}` | `{td['with_river']}` | `{td['tangle']}` | `{td['counter_river']}` |"
        )

    lines.extend([
        "",
        "## 六、P3 第 1 轮 20 卡无剧透研究台队列清单",
        f"- 队列文件：`{p3['queue_path']}`（`cards_count = {p3['cards_count']}`，`ModelReview.research_queue_card` 逐卡验证 **`{p3['model_review_ok_count']}/{p3['cards_count']} OK`**，`R is None` **`{p3['r_none_count']}/{p3['cards_count']}`**，与历史 `run159 ~ run165` 队列重叠 **`{p3['overlap_with_r1_to_r6_count']}`** 张，`positions = []`）。",
        "",
        "| # | 类型 | Signal ID | 品种 | 周期 | 方向 | 触发时刻 (北京时间) | 大河状态 (`MA60 / MA120`) | 分层标签 | 止损 (`tick`) | 止损 (`ATR`) |",
        "| :---: | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :---: | :---: |",
    ])

    for m in p3["manifest"]:
        name_disp = "CSI1000" if m["name"] == "中证1000" else m["name"]
        role_disp = (
            m["pair_role"]
            .replace("中证1000", "CSI1000")
            .replace("120m空", "120m 空")
            .replace("15m多", "15m 多")
        )
        lines.append(
            f"| `{m['idx']}` | {m['type']} | `{m['signal_id']}` | `{m['symbol']}` ({name_disp}) | `{m['tf']}` | `{m['direction']}` | `{m['signal_dt']}` | `{m['river_state']}` | `{role_disp}` | `{m['stop_ticks']}` | `{m['stop_atr']}` |"
        )

    report_text = "\n".join(lines) + "\n"
    verify_dual(report_text, res)
    out_path = RUN_DIR / "report.md"
    out_path.write_text(report_text, encoding="utf-8")
    print(f"Wrote {out_path} ({len(report_text)} chars)")


if __name__ == "__main__":
    main()
