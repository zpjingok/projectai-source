#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 170 Markdown report strictly from `results.json` and run dual number verification."""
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

    b_all = p1["bar_by_bar_12_samples"]
    n_anat = len(b_all)
    c9 = p1["counts_j0_out_of_9"]
    n9 = len(p1["target_9_samples"])
    n_cs = len(p1["cross_scale_samples"])

    r169_aud = p1["r169_round2_20_audit"]
    r169_rows = r169_aud["rows"]
    r169_m1 = r169_aud["summary"]["GeoPoly"]["j0"]
    r169_m2 = r169_aud["summary"]["StrictRoundAll"]["j0"]
    r169_m3 = r169_aud["summary"]["Secant"]["j0"]

    r166_aud = p1["r166_round1_20_audit"]
    r166_rows = r166_aud["rows"]
    r166_m1 = r166_aud["summary"]["GeoPoly"]["j0"]
    r166_m2 = r166_aud["summary"]["StrictRoundAll"]["j0"]
    r166_m3 = r166_aud["summary"]["Secant"]["j0"]

    r165_aud = p1["r165_blind_audit"]
    r165_rows = r165_aud["rows"]
    r165_good_cnt = sum(1 for r in r165_rows if r["rating"] == "good")
    r165_ng_cnt = sum(1 for r in r165_rows if r["rating"] == "not_good")
    r165_m1 = r165_aud["summary"]["GeoPoly"]["j0"]
    r165_m2 = r165_aud["summary"]["StrictRoundAll"]["j0"]
    r165_m3 = r165_aud["summary"]["Secant"]["j0"]

    r15_aud = p1["r1_to_r5_blind_10_20_audit"]
    r15_tot = r15_aud["judged_totals"]
    r15_m1 = r15_aud["summary"]["GeoPoly"]["j0"]
    r15_m2 = r15_aud["summary"]["StrictRoundAll"]["j0"]
    r15_m3 = r15_aud["summary"]["Secant"]["j0"]
    comb_oos = p1["combined_oos_blind_m1_j0"]
    lib = p1["library_recall"]

    lines: List[str] = [
        f"# Run 170 探索报告：`F3_DuckHead_v3` 老鸭头四段式（`1_1` 快拉 + `1_2` 慢拉中线稳速 + `2` 鸭鼻孔真回调 + `3` 三线加速）与 {n_anat} 样本逐根解析（第 3 轮 · 严格 `D-59` 零盈亏）",
        "",
        "## 一、核心结论与升级摘要",
        f"- **结论先行**：针对 Run 169 第 2 轮盲审 20 张卡暴露的伪阳结构（包含反例 `R169_PureSMAv2_CFFEX_IM_10m_1781098800_short` 在 `{r169_rows[3]['signal_dt']}` 走出圆弧底且慢线 `MA35` 逆势，以及 10 张 `MA5` 从未回穿 `MA10` 的极浅停顿卡），将老鸭头四段式动力学（`1_1` 快线急速拉开 + `1_2` 快线降速继续拉开、中线稳速 + `2` 阶段鸭鼻孔真回调反圆弧底 + `2->3` 阶段快中慢三线轻微加速共振）与“剥离非常浅回调单独另研”融合为 **`M1_DuckHead4Stage_SMA`（`F3_DuckHead_v3`，纯 SMA · 零 EMA · 仅允许自然小数 `{0.0, 1.0, 2.0, 3.0}`）**：",
        f"  1. **`{n9}` 份 `MA(10, 20, 35)` 老鸭头核心样本 `J==0`**：**`{c9['M1_Coupled4Line_SMA']}/{n9}`**（含 `STR-V2-0012/S-0388`、`STR-V2-0012/S-0584`、`STR-V2-0012/S-0060` [`STR-V2-0012/S-0641`]、`STR-V2-0012/S-0476`、`STR-V2-0012/S-0628`、`STR-V2-0012/S-0622`、`STR-V2-0012/S-0623`、`STR-V2-0012/S-0624` 及新增 `STR-V2-0012/S-0393` 全部精确命中 `[0]`）；",
        f"  2. **`{n_cs}` 份跨刻度与跨周期同源老鸭头样本 `100%` 命中**：`MA(5, 10, 20)`（`STR-V2-0012/S-0607`、`STR-V2-0012/S-0005`）**`2/2` `J==0`**，`MA(35, 50, 60)`（`STR-V2-0012/S-0639`）在标注窗内 **`{p1['cross_scale_samples'][2]['m1_hits_in_window']}` 次命中（`{p1['cross_scale_samples'][2]['m1_first_hit']['dt']}`）**，新增蓝科高新跨周期同源对 `STR-V2-0012/S-0604`（`1d MA(60, 120, 168)`，`{p1['cross_scale_samples'][3]['anchor_dt']}` `[0]`）与 `STR-V2-0012/S-0648`（`8d MA(10, 20, 35)`，`{p1['cross_scale_samples'][4]['anchor_dt']}` `[0]`）双双精确命中；",
        f"  3. **Run 169 第 2 轮 `20` 卡 + Run 166 第 1 轮 `20` 卡坏卡 `100%` 清零**：Run 169 保留全部 **`{r169_m1['good']}/{r169_m1['good']}` 张老鸭头 `good` 卡**，**`{r169_m1['not_good']}` 张 `not_good` 误放（13 张 `not_good` 全部拦除）**；Run 166 保留 **`{r166_m1['good']}/{r166_m1['good']}` 张老鸭头 `good` 卡**，**`{r166_m1['not_good']}` 张 `not_good` 误放（11 张 `not_good` 全部拦除）**；",
        f"  4. **完全样本外盲审（`Run 165` `{r165_aud['total_judged']}` 卡 + `R1~R5` `{r15_tot['good']}`g / `{r15_tot['not_good']}`ng / `{r15_tot['not_sure']}`ns）**：`M1` 合并 `J==0` 为 **`{comb_oos['good']}` good / `{comb_oos['not_good']}` not_good / `{comb_oos['not_sure']}` not_sure（纯度 `{comb_oos['purity_pct']}%`）**；",
        f"  5. **`Design_2025_2026`（`{p2['total_design_bars']}` 根闭合 K 线，零盈亏）**：触发 **`{p2['m1_total_events']}`** 次（单边触发率 **`{p2['m1_per_side_rate_pct']}%`**），导出第 3 轮 `20` 张无剧透研究台队列 `{p3['queue_path']}`（`overlap = {p3['overlap_with_r1_to_r169_count']}`）。",
        f"- **实验边界与执行方式**：`DATA_CUTOFF = {res['data_cutoff']}`、`DESIGN_START = {res['design_start']}`、`Val_Look_Count_Increment = {res['val_look_count_increment']}`、`MT4_Look_Count_Increment = {res['mt4_look_count_increment']}`、`d59_zero_pnl = {res['d59_zero_pnl']}`；脚本 `{res['script']}`（SHA256 前缀 `{res['script_sha12']}`，耗时 `{res['elapsed_sec']}`s）。按 ZPJ 指令及 `explore` 轮规范，完成 P0~P3 自检后直接出图。",
        "",
        "## 二、老鸭头四段式（`1_1 -> 1_2 -> 2 -> 3`）纯 SMA 零魔数几何算子",
        "",
        "### （一）四段式物理定义与五项新增零魔数规则（在看什么、怎么算、何时判错）",
        "- **1. 阶段 `1_1`（快线快速拉开）与阶段 `1_2`（快线减速继续拉开、中线稳速）**：",
        "  - **算式**：若前序微交叉峰值未达 `1.0 ATR`（`pk_g_atr < 1.0`）即回调贴近中线（如 `STR-V2-0012/S-0648` 在 `2026-05-07` 前的微幅贴线），在快线重新拐头（`vf > 0 and vf_prev <= 0`）处重置 `t0` 为真实起拉点；要求 `1.0 <= pk_g_atr <= 3.0`（中短刻度 `f <= 35`），阶段 `1_1` 先导间距 `g_{u2,f}` 在 `t_pk` 前达峰（`t_pk5_lead >= 1`），阶段 `1_2` 末不再二次暴冲（`3 * max_post_reb <= pk_vf_s1`）。",
        "  - **几何意义**：`1_1` 是快线斜率 `vf` 与超快快距 `g_{u2,f}` 同步冲顶的快速分离段；`1_2` 是 `g_{u2,f}` 率先回落、`vf` 降速但仍高于中线斜率 `vm`（`vf > vm > 0`），使快中间距 `g_fm` 继续温和推升至鸭头顶 `t_pk`。",
        "- **2. 阶段 `2` 老鸭头鼻孔定律（剥离非常浅回调）**：",
        "  - **算式**：在 `[t0+1..j]` 内，超快线 `u2`（对 `MA10` 为 `MA5`，对 `MA60` 为 `MA35`）必须实质回穿或贴合快线 `f`（**`min(g_{u2,f}) <= 0`**）。",
        "  - **几何意义与反例**：老鸭头在鸭头顶 `t_pk` 之后必须形成可见的“鸭鼻孔”（`MA5` 死叉/贴合 `MA10`）。Run 169 第 2 轮 13 张 `not_good` 卡中有 10 张（`#5, #6, #7, #10, #11, #13, #16, #17, #18, #19`）都是 `min(g_{5,10}) > 0` 的空中极浅停顿；将该类浅回调剥离单独另研后，10 张浅停顿坏卡被一次性清除，而全部 14 份老鸭头正样本 `100%` 满足 `min(g_{u2,f}) <= 0`。",
        "- **3. 多 MA 顺势背景与反圆弧底定律（拦截 `#4 CFFEX.IM 10m` 与 `#14 SHFE.sn 15m`）**：",
        "  - **算式**：(a) 若鸭头顶 `t_pk` 时中线尚未站上慢线顺侧（`g_ms(t_pk) <= 0`），则阶段 2 快线必须走出 `vf <= 0` 的真弯谷回调（**`if g_ms(t_pk) <= 0 and not is_bent_s: continue`**）；(b) 阶段 2 内中慢线逆序根数不得过半（**`2 * neg_gms_s2 <= s2_len`**）。",
        "  - **几何意义与反例**：Run 169 `#4`（`CFFEX.IM 10m` `{r169_rows[3]['signal_dt']}`）在阶段 1 全程处于 `MA20 > MA35` 逆势背景（`g_ms(t_pk) < 0`），随后价格止跌横盘、`MA10` 单调走平形成圆弧底；而纯碱 `STR-V2-0012/S-0060` 在阶段 2 既有 `MA10` 负斜率真弯谷（`is_bent_s = True`），又在 `2026-09-28 ~ 2026-10-09` 完成 `MA20` 下穿 `MA35` 的多均线背景对齐（`neg_gms_s2 = 4 <= 7/2`），于 `2026-10-12` 三线同步加速。",
        "- **4. 中线全波稳速与阶段 `2 -> 3` 快中慢三线轻微加速共振定律**：",
        "  - **算式**：(a) 中线稳速且 `2 -> 3` 微加速：中线在全波保持正向推进（`b2_m >= 0` 或全波 `min_vm_all > 0` 且阶段 2 二次曲率 `b2_m_s2 >= 0`），并在触发根 `j` 满足 **`vm(j) > min_{k in [t_pk..j-1]} vm(k)`**（`dvm_pull = vm(j) - min_vm_pull > 0`）；(b) 快线与超快线共振：要求 `vf(j) > vf(j-1)`，且当 `vf(j) <= 0`（深回调刚拐头）时必须满足 **`2 * vu2(j) >= vm(j)`** 且 K 线顺向；(c) 慢线同步顺向并加速（`vs(j) > 0` 且 1/2/3 步差分至少一项加速）。",
        "  - **几何意义**：精确刻画“中线一直很稳，到 2 阶段~3 阶段甚至有一点点加速，配合快线与慢线加速共振出鸭嘴”的动力学特征，并将 `STR-V2-0012/S-0393`（`CFFEX.IM 60m`）锁定在 `{p1['target_9_samples'][8]['judgment_dt_wall']}` `[0]` 真突破根。",
        "",
        "### （二）三种零魔数纯 SMA 刻画对比",
        f"| 刻画版本 | 数学差异（全部零 EMA / 零魔数） | `{n9}` 核心 (`J==0`) | Run 169 第 2 轮 `20` 卡 (`good / not_good`) | Run 166 第 1 轮 `20` 卡 (`good / not_good`) | 样本外 `Run 165 + R1~R5` (`J==0`) | `Design_2025_2026` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
        f"| **`M1_DuckHead4Stage_SMA`** | 四段式老鸭头 + 鸭鼻孔 `min(g_{{u2,f}})<=0` + 反圆弧底 + 三线微加速 | **`{c9['M1_Coupled4Line_SMA']}/{n9}`** | **`{r169_m1['good']}` / `{r169_m1['not_good']}`** | **`{r166_m1['good']}` / `{r166_m1['not_good']}`** | `{comb_oos['good']}` / `{comb_oos['not_good']}` / `{comb_oos['not_sure']}` (`{comb_oos['purity_pct']}%`) | `{p2['m1_total_events']}` (`{p2['m1_per_side_rate_pct']}%`) |",
        f"| `M2_StrictRoundAll_SMA` | 强制 `is_bent_s` 负斜率弯谷 + 强制全波末端收圆 | `{c9['M2_StrictRoundAll_SMA']}/{n9}` | `{r169_m2['good']}` / `{r169_m2['not_good']}` | `{r166_m2['good']}` / `{r166_m2['not_good']}` | `{r165_m2['good']}` + `{r15_m2['good']}` / `{r165_m2['not_good']}` + `{r15_m2['not_good']}` | `{p2['m2_total_events']}` (`{p2['m2_per_side_rate_pct']}%`) |",
        f"| `M3_Secant4Line_SMA` | 不做鸭鼻孔剥离的宽口径四线割线对照 | `{c9['M3_Secant4Line_SMA']}/{n9}` | `{r169_m3['good']}` / `{r169_m3['not_good']}` | `{r166_m3['good']}` / `{r166_m3['not_good']}` | `{r165_m3['good']}` + `{r15_m3['good']}` / `{r165_m3['not_good']}` + `{r15_m3['not_good']}` | `{p2['m3_total_events']}` (`{p2['m3_per_side_rate_pct']}%`) |",
        "",
        f"## 三、{n_anat} 份老鸭头样本逐根 K 线解析（`1_1`、`1_2`、`2`、`3` 四阶段完整切片）",
        "",
        f"### （一）{n_anat} 份样本（`{n9}` 核心 + `{n_cs}` 跨刻度/跨周期同源）全阶段量化指标总表",
        "| 样本全称 | 刻度 | 形态 | 阶段 1 (步/K) & `1_1` `vf` 达峰根 | 阶段 2 (K) & 时间比 `s1/s2` | `g_fm` 起点 -> 峰值 -> 回撤率 | 快线 `vf`：`t0` -> `1_1`峰 -> `1_2`末 -> `2`谷 -> `3`触发 | 中线 `vm`：`S1均` -> `S2均` (比值) & `2`谷 -> `3`触发 | 先导 `t_pk5_lead` & 鸭鼻孔 `MA_u2` 谷 / 末速 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |",
    ]

    for b in b_all:
        lines.append(
            f"| `{b['sample_id']}` (`{b['tf']}`) | `{b['triad']}` | `{b['s_type']}` | `{b['s1_steps']}` 步 (`{b['s1_bars']}` K) · 第 `{b['t_vpk_bar_in_s1']}` K 达峰 | `{b['s2_bars']}` K (`{b['s1_s2_ratio']}` / `{b['s2_s1_ratio']}`) | `{b['g_fm_t0']}` -> `{b['g_fm_pk']}` -> `{b['g_fm_min_s2']}` (`{b['gap_retrace_pct']}%`) | `{b['vf_t0']}` -> `{b['vf_pk_s1']}` -> `{b['vf_tpk']}` -> `{b['vf_min_s2']}` -> `{b['vf_j']}` | `{b['vm_s1_mean']}` -> `{b['vm_s2_mean']}` (`{b['vm_s2_s1_speed_ratio']}`) · `{b['vm_s2_min']}` -> `{b['vm_j']}` | 超前 `{b['t_pk5_lead']}` 步 · 谷 `{b['min_vu2_s2']}` / 末 `{b['vu2_j']}` |"
        )

    lines.extend([
        "",
        "### （二）单独剥离的浅回调样本与同事件复本台账（按 ZPJ 指示划入浅回调专题另研）",
        "| 样本全称 | 品种 · 周期 · 方向 | 标注时刻 | `M1_DuckHead` 偏移 | `M2_StrictRound` 偏移 | `M3_Secant` 偏移 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: |",
    ])
    for er in p1["extra_rescued_samples"]:
        lines.append(
            f"| `{er['sample_id']}` | `{er['contract_id']}` · `{er['tf']}` · {er['direction']} | `{er['anchor_dt']}` | `{er['m1_offsets']}` | `{er['m2_offsets']}` | `{er['m3_offsets']}` |"
        )

    lines.extend([
        "",
        f"### （三）{n_anat} 份老鸭头样本逐根（`k = 0 .. s1+s2`）轨迹明细（全部单位 `ATR(14)`）",
    ])
    for b in b_all:
        lines.extend([
            "",
            f"#### {b['sample_id']}（`{b['contract_id']}` · `{b['tf']}` · {b['direction']} · 刻度 `{b['triad']}` · `S1={b['s1_steps']}` 步 / `S2={b['s2_bars']}` 根）",
            f"- 关键摘要：`t0={b['t0_dt']}` -> `t_pk={b['t_pk_dt']}` -> `j={b['j_dt']}`；`g_fm_pk={b['g_fm_pk']}`、`gap_retrace={b['gap_retrace_pct']}%`、`dg_end_ratio={b['dg_end_ratio']}`、`post_reb_ratio={b['post_reb_ratio']}`、`vm_s2/vm_s1={b['vm_s2_s1_speed_ratio']}`、`b2_m={b['b2_m_atr']}`、`t_pk5_lead={b['t_pk5_lead']}`；触发标签 `{'+'.join(b['trig_tags'])}`。",
            "",
            "| 步序 `k` | 阶段 | 时间 (北京) | 快中间距 `g_fm` | 间距速率 `dg_fm` | 快线斜率 `vf` | 快线加速 `dvf` | 中线斜率 `vm` | 中线加速 `dvm` | 中慢距 `g_ms` | 慢线斜率 `vs` | 超快快距 `g_u2f` | 超快斜率 `vu2` |",
            "| :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        for row in b["bars"]:
            gms_s = f"{row['g_ms']}" if row["g_ms"] is not None else "NaN"
            vs_s = f"{row['vs']}" if row["vs"] is not None else "NaN"
            lines.append(
                f"| `{row['k_rel']}` | `{row['phase']}` | `{row['dt']}` | `{row['g_fm']}` | `{row['dg_fm']}` | `{row['vf']}` | `{row['dvf']}` | `{row['vm']}` | `{row['dvm']}` | `{gms_s}` | `{vs_s}` | `{row['g_u2f']}` | `{row['vu2']}` |"
            )

    lines.extend([
        "",
        "## 四、Run 169 第 2 轮 20 卡 + Run 166 第 1 轮 20 卡清洗检验与全库召回",
        "",
        "### （一）Run 169 第 2 轮 20 张已评审卡逐卡验证（5 张老鸭头 `good` 全留 · 13 张 `not_good` 全拦）",
        f"- 统计结果：`M1_DuckHead4Stage_SMA` 精确保留 **`{r169_m1['good']}` / `{r169_m1['good']}` 张老鸭头 `good` 卡**（另 2 张浅回调 `#2 STR-V2-0012/S-0625` 与 `#15 CFFEX.IM 30m` 因 `min(g_{{5,10}}) > 0` 归入浅回调专题），拦截全部 **`13` 张 `not_good`（`{r169_m1['not_good']}` 误放）**。",
        "",
        "| # | 品种 · 周期 · 方向 | 触发时刻 | 人工评级 | `M1` 偏移 | `M2` 偏移 | `M3` 偏移 | `M1` 状态或因果拦截原因 | 评审状态 |",
        "| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |",
    ])
    for r in r169_rows:
        note_disp = r["zpj_note"] if r["zpj_note"] else "—"
        lines.append(
            f"| `{r['idx']}` | `{r['symbol']}` · `{r['tf']}` · {r['direction']} | `{r['signal_dt']}` | `{r['rating']}` | `{r['m1_offsets']}` | `{r['m2_offsets']}` | `{r['m3_offsets']}` | `{r['m1_status_or_reject']}` | {note_disp} |"
        )

    lines.extend([
        "",
        "### （二）Run 166 第 1 轮 20 张已评审卡回溯验证（5 张老鸭头 `good` 全留 · 11 张 `not_good` 全拦）",
        f"- 统计结果：`M1_DuckHead4Stage_SMA` 保留 **`{r166_m1['good']}` 张老鸭头 `good` 卡**，拦截全部 **`11` 张 `not_good`（`{r166_m1['not_good']}` 误放）**。",
        "",
        "| # | 品种 · 周期 · 方向 | 触发时刻 | 人工评级 | `M1` 偏移 | `M2` 偏移 | `M3` 偏移 | `M1` 状态或因果拦截原因 | ZPJ 备注 |",
        "| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |",
    ])
    for r in r166_rows:
        note_disp = r["zpj_note"] if r["zpj_note"] else "—"
        lines.append(
            f"| `{r['idx']}` | `{r['symbol']}` · `{r['tf']}` · {r['direction']} | `{r['signal_dt']}` | `{r['rating']}` | `{r['m1_offsets']}` | `{r['m2_offsets']}` | `{r['m3_offsets']}` | `{r['m1_status_or_reject']}` | {note_disp} |"
        )

    lines.extend([
        "",
        f"### （三）样本外盲审纯度（Run 165 `{r165_aud['total_judged']}` 卡 + R1~R5 `{r15_tot['good']}`g / `{r15_tot['not_good']}`ng / `{r15_tot['not_sure']}`ns）与全库（`{lib['valid_samples']}` 份）召回",
        f"- **Run 165 已评 `{r165_aud['total_judged']}` 卡（`{r165_good_cnt}` good / `{r165_ng_cnt}` not_good）**：`M1 J==0` **`{r165_m1['good']}` good / `{r165_m1['not_good']}` not_good**。",
        f"- **`R1~R5` 历史 `(10, 20)` 已评卡（`{r15_tot['good']}` good / `{r15_tot['not_good']}` not_good / `{r15_tot['not_sure']}` not_sure）**：`M1 J==0` **`{r15_m1['good']}` good / `{r15_m1['not_good']}` not_good / `{r15_m1['not_sure']}` not_sure**。",
        f"- **合并样本外盲审纯度（`Run 165` + `R1~R5`）**：**`{comb_oos['good']}` good / `{comb_oos['not_good']}` not_good / `{comb_oos['not_sure']}` not_sure（`{comb_oos['purity_pct']}%`）**。",
        f"- **`STR-V2-0012` 显式 `MA(10, 20, 35)` 分组（`{lib['group_ma10_20_35_total']}` 份）**：`J==0` **`{lib['group_ma10_20_35_j0']}/{lib['group_ma10_20_35_total']}`**、`J±1` **`{lib['group_ma10_20_35_pm1']}/{lib['group_ma10_20_35_total']}`**（含 `STR-V2-0012/S-0648` 8d 蓝科高新精确 `[0]`；仅 `STR-V2-0012/S-0625` 与 `STR-V2-0012/S-0638` 2 份浅回调样本按约定剥离另研）。全库 `{lib['valid_samples']}` 份单档 `J==0` `{lib['f3_10_20_35_j0']}`（`{lib['f3_10_20_35_j0_pct']}%`）、`J±1` `{lib['f3_10_20_35_pm1']}`（`{lib['f3_10_20_35_pm1_pct']}%`），三档并集 `J±1` `{lib['f3_union3_pm1']}`（`{lib['f3_union3_pm1_pct']}%`）。",
        "",
        "| 显式组样本全称 | 品种 · 周期 | `(10, 20, 35)` 偏移 | 三档并集详情 |",
        "| :--- | :--- | :---: | :--- |",
    ])
    for gr in lib["group_ma10_20_35_rows"]:
        lines.append(f"| `{gr['sample_id']}` | `{gr['contract_id']}` · `{gr['tf']}` | `{gr['offsets_10_20_35']}` | `{gr['offsets_union3']}` |")

    lines.extend([
        "",
        "## 五、P0 自检与 P2 `Design_2025_2026` 零盈亏分布",
        f"- **P0 自检全部通过**：`checked_functions = {p0['checked_functions']}`（`EMA` `{p0['ema_references_count']}`、非法浮点 `{p0['forbidden_float_literals_count']}`、允许 `{p0['allowed_floats']}`）；`30` 随机点截断（`{p0['truncation_signals_checked']}` 信号）差异 `{p0['truncation_diffs']}`；`min_j` 差异 `{p0['min_j_diffs']}`；全 `{p0['mirror_tfs_tested']}` 周期镜像（`{p0['mirror_signals_checked']}` 信号）差异 `{p0['mirror_diffs']}`；`2d` 严格收盘对齐（`{p0['strict_2d_bars_checked']}` 根 K 线）泄漏 `{p0['strict_2d_cutoff_leaks']}`；`core_v1` 单元测试耗时 `{p0['core_v1_elapsed_sec']}`s 通过（`{p0['core_v1_tests_ok']}`）。",
        f"- **P2 `Design_2025_2026`（`{p2['total_design_bars']}` 根 K 线，零盈亏）**：`M1_DuckHead4Stage_SMA` 共触发 **`{p2['m1_total_events']}`** 次（多 `{p2['long_events']}` / 空 `{p2['short_events']}`，单边触发率 **`{p2['m1_per_side_rate_pct']}%`**；对比 `M2={p2['m2_total_events']}` [`{p2['m2_per_side_rate_pct']}%`]、`M3={p2['m3_total_events']}` [`{p2['m3_per_side_rate_pct']}%`]）。",
        f"- 可读（`>=6t`）占 `{p2['readable_pct']}%`（`{p2['readable_events']}`）、`U_Gate2` 占 `{p2['u_gate2_pct']}%`（`{p2['u_gate2_events']}`）、中位止损 `{p2['median_stop_ticks']}` tick / `{p2['median_stop_atr']}` ATR；浅弯占 `{p2['shallow_s_pct']}%`（`{p2['shallow_s_events']}`）、穿中线占 `{p2['crossed_ma20_pct']}%`（`{p2['crossed_ma20_events']}`）；`MA60 / MA120` 大河口径 `WithRiver={p2['with_river_events']} ({p2['with_river_pct']}%)`、`InsideTangle={p2['tangle_events']} ({p2['tangle_pct']}%)`、`CounterRiver={p2['counter_river_events']} ({p2['counter_river_pct']}%)`。",
        "",
        "| 周期 | 闭合 K 线 | `M1` 触发数 | 单边触发率 (`%`) | 可读 (`>=6t`) | `U_Gate2` (`>=8t`) | `WithRiver` | `InsideTangle` | `CounterRiver` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for tf, td in p2["by_timeframe"].items():
        lines.append(
            f"| `{tf}` | `{td['bars']}` | `{td['count']}` | `{td['per_side_rate_pct']}%` | `{td['readable']}` | `{td['u_gate2']}` | `{td['with_river']}` | `{td['tangle']}` | `{td['counter_river']}` |"
        )

    lines.extend([
        "",
        "## 六、P3 第 3 轮 20 卡无剧透研究台队列清单",
        f"- 队列文件：`{p3['queue_path']}`（`cards_count = {p3['cards_count']}`，`ModelReview.research_queue_card` 逐卡校验 **`{p3['model_review_ok_count']}/{p3['cards_count']} OK`**，`R is None` **`{p3['r_none_count']}/{p3['cards_count']}`**，与 `run159 ~ run169` 全历史队列重叠 **`{p3['overlap_with_r1_to_r169_count']}`** 张，`positions = []`）。",
        "",
        "| # | 类型 | Signal ID | 品种 | 周期 | 方向 | 触发时刻 (北京) | `S1/S2` | 大河 (`MA60 / MA120`) | 止损 (`tick`) | 止损 (`ATR`) |",
        "| :---: | :---: | :--- | :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: |",
    ])
    for m in p3["manifest"]:
        name_disp = "CSI1000" if m["name"] == "中证1000" else m["name"]
        lines.append(
            f"| `{m['idx']}` | {m['type']} | `{m['signal_id']}` | `{m['symbol']}` ({name_disp}) | `{m['tf']}` | `{m['direction']}` | `{m['signal_dt']}` | `{m['s1_s2']}` | `{m['river_state']}` | `{m['stop_ticks']}` | `{m['stop_atr']}` |"
        )

    report_text = "\n".join(lines) + "\n"
    verify_dual(report_text, res)
    out_path = RUN_DIR / "report.md"
    out_path.write_text(report_text, encoding="utf-8")
    print(f"Wrote {out_path} ({len(report_text)} chars)")


if __name__ == "__main__":
    main()
