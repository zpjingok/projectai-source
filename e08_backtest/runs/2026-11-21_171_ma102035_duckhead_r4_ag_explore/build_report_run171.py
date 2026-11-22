#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 171 Markdown report strictly from `results.json` and run dual number verification."""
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


def _fmt_shifts(shifts: List[Dict[str, Any]]) -> str:
    if not shifts:
        return "—"
    return ", ".join(
        f"{x['offset']:+d} ({x['dt']}, {x['s1_s2']}, shl={int(bool(x['shallow_s']))})"
        for x in shifts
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

    r170_aud = p1["r170_round3_20_audit"]
    r170_rows = r170_aud["rows"]
    r170_m1 = r170_aud["summary"]["DuckHeadSens"]["j0"]
    r170_m2 = r170_aud["summary"]["StrictBentOnly"]["j0"]
    r170_m3 = r170_aud["summary"]["AllowLongShallow"]["j0"]

    r169_aud = p1["r169_round2_20_audit"]
    r169_rows = r169_aud["rows"]
    r169_m1 = r169_aud["summary"]["DuckHeadSens"]["j0"]
    r169_m2 = r169_aud["summary"]["StrictBentOnly"]["j0"]
    r169_m3 = r169_aud["summary"]["AllowLongShallow"]["j0"]

    r166_aud = p1["r166_round1_20_audit"]
    r166_rows = r166_aud["rows"]
    r166_m1 = r166_aud["summary"]["DuckHeadSens"]["j0"]
    r166_m2 = r166_aud["summary"]["StrictBentOnly"]["j0"]
    r166_m3 = r166_aud["summary"]["AllowLongShallow"]["j0"]

    r165_aud = p1["r165_blind_audit"]
    r165_rows = r165_aud["rows"]
    r165_good_cnt = sum(1 for r in r165_rows if r["rating"] == "good")
    r165_ng_cnt = sum(1 for r in r165_rows if r["rating"] == "not_good")
    r165_m1 = r165_aud["summary"]["DuckHeadSens"]["j0"]
    r165_m2 = r165_aud["summary"]["StrictBentOnly"]["j0"]
    r165_m3 = r165_aud["summary"]["AllowLongShallow"]["j0"]

    r15_aud = p1["r1_to_r5_blind_10_20_audit"]
    r15_tot = r15_aud["judged_totals"]
    r15_m1 = r15_aud["summary"]["DuckHeadSens"]["j0"]
    r15_m2 = r15_aud["summary"]["StrictBentOnly"]["j0"]
    r15_m3 = r15_aud["summary"]["AllowLongShallow"]["j0"]
    comb_oos = p1["combined_oos_blind_m1_j0"]
    lib = p1["library_recall"]

    lines: List[str] = [
        f"# Run 171 探索报告：`F3_DuckHead_v4` 快线敏感必弯与慢线三阶段弧度纯 SMA 零魔数算子及 {n_anat} 样本精剖（第 4 轮 · 严格 `D-59` 零盈亏）",
        "",
        "## 一、核心结论与升级摘要",
        f"- **结论先行**：针对 Run 170 第 3 轮 20 卡人工盲审暴露的六类结构漏洞（`#7` `SHFE.sn 60m` 价格连跌但 `MA10` 受退窗托举不敏感导致第 4 阶段乏力、`#3 / #11 / #12 / #16` 鸭鼻孔仍在负向扩口、`#6` `MA35` 3 根仍为负、`#9` 中线连降过早触发、`#19` `MA35` 走平无弧度且鸭嘴晚追高过宽、以及 `#15` 浮点均值相减随切片起点漂移），升级为 **`M1_DuckHeadSens_SMA`（`F3_DuckHead_v4`，100% 纯 SMA · 零 EMA · 仅允许自然小数 `{0.0, 1.0, 2.0, 3.0}`）**：",
        f"  1. **`{n9}` 份 `MA(10, 20, 35)` 老鸭头核心样本 `J==0`**：**`{c9['M1_DuckHeadSens_SMA']}/{n9}`**（`STR-V2-0012/S-0584`, `STR-V2-0012/S-0622`, `STR-V2-0012/S-0628`, `STR-V2-0012/S-0623`, `STR-V2-0012/S-0624`, `STR-V2-0012/S-0476`, `STR-V2-0012/S-0388`, `STR-V2-0012/S-0060` [`STR-V2-0012/S-0641`], `STR-V2-0012/S-0393` 全部精确命中 `[0]`）；",
        f"  2. **`{n_cs}` 份跨刻度与跨周期同源老鸭头样本 `100%` 命中**：`MA(5, 10, 20)`（`STR-V2-0012/S-0607`, `STR-V2-0012/S-0005`）**`2/2` `J==0`**，`MA(35, 50, 60)`（`STR-V2-0012/S-0639`）在标注窗内 **`{p1['cross_scale_samples'][2]['m1_hits_in_window']}` 次命中（`{p1['cross_scale_samples'][2]['m1_first_hit']['dt']}`）**，蓝科高新跨周期同源对 `STR-V2-0012/S-0604`（`1d MA(60, 120, 168)`，`{p1['cross_scale_samples'][3]['anchor_dt']}` `[0]`）与 `STR-V2-0012/S-0648`（`8d MA(10, 20, 35)`，`{p1['cross_scale_samples'][4]['anchor_dt']}` `[0]`）全部精确命中；",
        f"  3. **三轮盲审（Run 170 R3 `20` 卡 + Run 169 R2 `20` 卡 + Run 166 R1 `20` 卡）坏卡与存疑卡全部清零**：Run 170 R3 保留 **`{r170_m1['good']}` 张 `good`**（`2/2` 锚点 + 全部真弯谷 `good`）、**`{r170_m1['not_good']}` 张 `not_good`、`{r170_m1['not_sure']}` 张 `not_sure`**（其中 `#16` 自动延后至 ZPJ 批注的精确真弯谷时点 `{_fmt_shifts(r170_rows[15]['m1_shifts_m3_p8'])}`，`#19` 在当根及后续均彻底清除）；Run 169 R2 保留 **`{r169_m1['good']}` 张 `good` / `{r169_m1['not_good']}` 张 `not_good`**；Run 166 R1 保留 **`{r166_m1['good']}` 张 `good` / `{r166_m1['not_good']}` 张 `not_good`**；",
        f"  4. **完全样本外盲审（`Run 165` `{r165_aud['total_judged']}` 卡 + `R1~R5` `{r15_tot['good']}`g / `{r15_tot['not_good']}`ng / `{r15_tot['not_sure']}`ns）纯度跃升至 `{comb_oos['purity_pct']}%`**：`M1` 合并 `J==0` 为 **`{comb_oos['good']}` good / `{comb_oos['not_good']}` not_good / `{comb_oos['not_sure']}` not_sure**（成功拦截样本外唯一坏卡 `R165 CZCE.SH 120m` 长浅停顿）；",
        f"  5. **`Design_2025_2026`（`{p2['total_design_bars']}` 根闭合 K 线，零盈亏）**：触发 **`{p2['m1_total_events']}`** 次（单边触发率 **`{p2['m1_per_side_rate_pct']}%`**，浅弯占比由高噪长浅停顿压降至 **`{p2['shallow_s_pct']}%`**），导出第 4 轮 `20` 张无剧透研究台队列 `{p3['queue_path']}`（`overlap = {p3['overlap_with_r1_to_r170_count']}`）。",
        f"- **实验边界与执行方式**：`DATA_CUTOFF = {res['data_cutoff']}`、`DESIGN_START = {res['design_start']}`、`Val_Look_Count_Increment = {res['val_look_count_increment']}`、`MT4_Look_Count_Increment = {res['mt4_look_count_increment']}`、`d59_zero_pnl = {res['d59_zero_pnl']}`；脚本 `{res['script']}`（SHA256 前缀 `{res['script_sha12']}`，耗时 `{res['elapsed_sec']}`s）。按 `explore` 轮规范完成 P0~P3 自检后直接出第 4 轮图。",
        "",
        "## 二、快线敏感与慢线弧度纯 SMA 零魔数几何算子（`F3_DuckHead_v4`）",
        "",
        "### （一）六项物理升级与工程修复（在看什么、怎么算、何时判错）",
        "- **0. 纯 `SMA` 代数精确速度（修复 `#15 SHFE.ao 30m` 浮点切片敏感漏洞）**：",
        "  - **算式**：由恒等式 $\\text{SMA}_p(k) - \\text{SMA}_p(k-1) \\equiv (C_k - C_{k-p})/p$，将算子内所有单步速度与 `k` 步位移改为精确收盘价差 `_v1(p, idx)` 与 `_vk(p, idx, st)`；同时在 `T2_VanguardCross`（`MA3` 刚上穿 `MA5`）上允许精确平局 `vf >= vf_prev and vf > min_vf_pre`，彻底消除 `p0 = C[0]` 偏移引入的浮点舍入误差（P0 左切片测试 `4/4` 零差异）。",
        "- **1. 快线长回调必弯律 + 短浅回调反退窗滞后律（回应 `#7 SHFE.sn 60m` 核心洞见并清零样本外坏卡）**：",
        "  - **算式**：(a) 若阶段 2 回调根数超过 `u1`（对 `MA10` 即 `s2_len > 3`），快线必须走出实质拐弯 **`min_vf_pre <= 0`**（`(not is_bent_s) and (s2_len > u1)` 一律拒入）；(b) 即使在紧凑短回调（`s2_len <= u1`）下，若 `min_vf_pre > 0`（浅弯），则在鸭头顶 `t_pk` 必须仍有 **`g_{u2,f}(t_pk) > 0`**（`MA5` 尚未提前跌穿 `MA10`）。",
        "  - **物理意义与反例**：当 K 线回调超过 `3` 根但 `MA10` 全程伪正不弯时，只说明 `10` 根前仍是低价基座在退窗撑住均线（`#7`、`#9`、`#12` 及样本外 `R165 CZCE.SH 120m` 均属此类），进入第 4 阶段一旦阶段 1 高价退窗，快线立刻失速；全部 `14/14` 正样本均满足“长回调必弯、短浅回调无提前退窗滞后”。",
        "- **2. 鸭鼻孔收口协同律 + 反追高张嘴过宽律（修复 Run 170 鼻孔扩口漏洞并封死 `#19` 漂移）**：",
        "  - **算式**：(a) 若触发根 `j` 仍有 `g_{u2,f}(j) < 0`（`MA5` 仍在 `MA10` 鼻孔内），除非当根系显式 `T3_PinBar`（保护 `STR-V2-0012/S-0628`），否则必须 **`vu2(j) >= vf(j)`**（鼻孔正在收口而非继续负向扩口），直接清除 `#3, #11, #12` 并将 `#16 SHFE.sp 60m` 自动延后至 `2025-08-21 21:00` 真弯谷启动根；(b) 若 `g_fm(j) > 0` 且 `g_{u2,f}(j) > g_fm(j)` 且 `g_{u2,f}(j-2) > 0`（鸭嘴早已提前张开且宽度已超快中间距），属严重晚追高拒入（彻底拦截 `#19` 当根及 `+1` 根漂移）。",
        "- **3. 中线防连降 + 慢线 3 根真转正与三阶段弧度律（回应 `#6` 与 `#3 / #19` 慢线弧度缺陷）**：",
        "  - **算式**：(a) 紧凑浅弯下禁止中线连续 `2` 根减速入场（`vm < vm_prev < vm_prev2`）；(b) 慢线 `MA_s` 3 根净位移必须严格为正 **`_vk(s, j, 3) > 0`**（直接清除 `#6 INE.sc 30m` 单根微跳假转正）；(c) 慢线须体现真实的阶段 3 弧度加速：**`(vs > vs_tpk) or (vs > vs_prev and vs > vs_prev2) or (vs3_j >= vs3_pk)`**，禁止慢线走平塌陷后以极微抖动混过。",
        "",
        "### （二）三种零魔数纯 SMA 刻画对比",
        f"| 刻画版本 | 数学差异（全部零 EMA / 零魔数） | `{n9}` 核心 (`J==0`) | Run 170 R3 `20` 卡 (`g / ng / ns`) | Run 169 R2 `20` 卡 (`g / ng`) | Run 166 R1 `20` 卡 (`g / ng`) | 样本外 `Run 165 + R1~R5` (`J==0`) | `Design_2025_2026` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        f"| **`M1_DuckHeadSens_SMA`** | 精确纯 SMA 速度 + 快线长回调必弯 (`s2>u1 => bent`) + 鼻孔收口协同 + 反晚追高 + 慢线 3 根转正与弧度律 | **`{c9['M1_DuckHeadSens_SMA']}/{n9}`** | **`{r170_m1['good']}` / `{r170_m1['not_good']}` / `{r170_m1['not_sure']}`** | **`{r169_m1['good']}` / `{r169_m1['not_good']}`** | **`{r166_m1['good']}` / `{r166_m1['not_good']}`** | **`{comb_oos['good']}` / `{comb_oos['not_good']}` / `{comb_oos['not_sure']}` (`{comb_oos['purity_pct']}%`)** | **`{p2['m1_total_events']}` (`{p2['m1_per_side_rate_pct']}%`)** |",
        f"| `M2_StrictBentOnly_SMA` | 在 `M1` 上无条件强制 `is_bent_s`（连 `s2<=u1` 紧凑浅弯亦禁） | `{c9['M2_StrictBentOnly_SMA']}/{n9}` | `{r170_m2['good']}` / `{r170_m2['not_good']}` / `{r170_m2['not_sure']}` | `{r169_m2['good']}` / `{r169_m2['not_good']}` | `{r166_m2['good']}` / `{r166_m2['not_good']}` | `{r165_m2['good']}` + `{r15_m2['good']}` / `{r165_m2['not_good']}` + `{r15_m2['not_good']}` | `{p2['m2_total_events']}` (`{p2['m2_per_side_rate_pct']}%`) |",
        f"| `M3_AllowLongShallow_SMA` | 在 `M1` 上放开 `s2>u1` 长浅弯（保留 Run 170 旧 Rule 2A 作消融对照） | `{c9['M3_AllowLongShallow_SMA']}/{n9}` | `{r170_m3['good']}` / `{r170_m3['not_good']}` / `{r170_m3['not_sure']}` | `{r169_m3['good']}` / `{r169_m3['not_good']}` | `{r166_m3['good']}` / `{r166_m3['not_good']}` | `{r165_m3['good']}` + `{r15_m3['good']}` / `{r165_m3['not_good']}` + `{r15_m3['not_good']}` | `{p2['m3_total_events']}` (`{p2['m3_per_side_rate_pct']}%`) |",
        "",
        f"## 三、{n_anat} 份老鸭头样本（`{n9}` 核心 + `{n_cs}` 跨刻度/跨周期同源）全阶段量化总表",
        "| 样本全称 | 刻度 | 形态 | 阶段 1 (步/K) & `1_1` `vf` 达峰根 | 阶段 2 (K) & 时间比 `s1/s2` | `g_fm` 起点 -> 峰值 -> 回撤率 | 快线 `vf`：`t0` -> `1_1`峰 -> `1_2`末 -> `2`谷 -> `3`触发 | 中线 `vm`：`S1均` -> `S2均` (比值) & `2`谷 -> `3`触发 | 先导 `t_pk5_lead` & 鸭鼻孔 `MA_u2` 谷 / 末速 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |",
    ]

    for b in b_all:
        lines.append(
            f"| `{b['sample_id']}` (`{b['tf']}`) | `{b['triad']}` | `{b['s_type']}` | `{b['s1_steps']}` 步 (`{b['s1_bars']}` K) · 第 `{b['t_vpk_bar_in_s1']}` K 达峰 | `{b['s2_bars']}` K (`{b['s1_s2_ratio']}` / `{b['s2_s1_ratio']}`) | `{b['g_fm_t0']}` -> `{b['g_fm_pk']}` -> `{b['g_fm_min_s2']}` (`{b['gap_retrace_pct']}%`) | `{b['vf_t0']}` -> `{b['vf_pk_s1']}` -> `{b['vf_tpk']}` -> `{b['vf_min_s2']}` -> `{b['vf_j']}` | `{b['vm_s1_mean']}` -> `{b['vm_s2_mean']}` (`{b['vm_s2_s1_speed_ratio']}`) · `{b['vm_s2_min']}` -> `{b['vm_j']}` | 超前 `{b['t_pk5_lead']}` 步 · 谷 `{b['min_vu2_s2']}` / 末 `{b['vu2_j']}` |"
        )

    lines.extend([
        "",
        "### 剥离浅回调样本与同事件复本台账",
        "| 样本全称 | 品种 · 周期 · 方向 | 标注时刻 | `M1_DuckHeadSens` 偏移 | `M2_StrictBentOnly` 偏移 | `M3_AllowLongShallow` 偏移 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: |",
    ])
    for er in p1["extra_rescued_samples"]:
        lines.append(
            f"| `{er['sample_id']}` | `{er['contract_id']}` · `{er['tf']}` · {er['direction']} | `{er['anchor_dt']}` | `{er['m1_offsets']}` | `{er['m2_offsets']}` | `{er['m3_offsets']}` |"
        )

    lines.extend([
        "",
        "## 四、三轮已评审 60 卡全量清洗检验与 59 卡样本外纯度",
        "",
        "### （一）Run 170 第 3 轮 20 张已评审卡逐卡验证与漂移追踪（前 `3` 至后 `8` K）",
        f"- 统计结果：`M1_DuckHeadSens_SMA` 保留 **`{r170_m1['good']}` 张 `good`**（`2/2` 锚点 + 全部真弯谷盲审 `good`），清零全部 **`{r170_m1['not_good']}` 张 `not_good`** 与 **`{r170_m1['not_sure']}` 张 `not_sure`**；`#16` 自动推迟至 `{_fmt_shifts(r170_rows[15]['m1_shifts_m3_p8'])}`，`#19` 在当根及后 `8` 根内均无残余漂移。",
        "",
        "| # | 品种 · 周期 · 方向 | 原触发时刻 | 人工评级 | `M1` 偏移 | `M2` 偏移 | `M3` 偏移 | `M1` 邻近窗口 (前 `3` 至后 `8` K) 触发 | `M1` 状态或因果拦截原因 | ZPJ 备注 |",
        "| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- | :--- |",
    ])
    for r in r170_rows:
        note_disp = r["zpj_note"] if r["zpj_note"] else "—"
        lines.append(
            f"| `{r['idx']}` | `{r['symbol']}` · `{r['tf']}` · {r['direction']} | `{r['signal_dt']}` | `{r['rating']}` | `{r['m1_offsets']}` | `{r['m2_offsets']}` | `{r['m3_offsets']}` | `{_fmt_shifts(r['m1_shifts_m3_p8'])}` | `{r['m1_status_or_reject']}` | {note_disp} |"
        )

    lines.extend([
        "",
        "### （二）Run 169 第 2 轮 20 卡 & Run 166 第 1 轮 20 卡回溯验证（`not_good` 全清零）",
        f"- **Run 169 第 2 轮（`{r169_aud['total_judged']}` 卡）**：`M1_DuckHeadSens_SMA` 保留 **`{r169_m1['good']}` 张 `good`**、拦除全部 `not_good`（**`{r169_m1['not_good']}` 误放**）。",
        f"- **Run 166 第 1 轮（`{r166_aud['total_judged']}` 卡）**：`M1_DuckHeadSens_SMA` 保留 **`{r166_m1['good']}` 张精确 `J==0` `good`**、拦除全部 `not_good`（**`{r166_m1['not_good']}` 误放**）。",
        "",
        "| 轮次 | # | 品种 · 周期 · 方向 | 触发时刻 | 人工评级 | `M1` 偏移 | `M2` 偏移 | `M3` 偏移 | `M1` 状态或因果拦截原因 |",
        "| :---: | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
    ])
    for r in r169_rows:
        lines.append(
            f"| `R2_169` | `{r['idx']}` | `{r['symbol']}` · `{r['tf']}` · {r['direction']} | `{r['signal_dt']}` | `{r['rating']}` | `{r['m1_offsets']}` | `{r['m2_offsets']}` | `{r['m3_offsets']}` | `{r['m1_status_or_reject']}` |"
        )
    for r in r166_rows:
        lines.append(
            f"| `R1_166` | `{r['idx']}` | `{r['symbol']}` · `{r['tf']}` · {r['direction']} | `{r['signal_dt']}` | `{r['rating']}` | `{r['m1_offsets']}` | `{r['m2_offsets']}` | `{r['m3_offsets']}` | `{r['m1_status_or_reject']}` |"
        )

    lines.extend([
        "",
        f"### （三）完全样本外盲审纯度（Run 165 `{r165_aud['total_judged']}` 卡 + R1~R5 `{r15_tot['good']}`g / `{r15_tot['not_good']}`ng / `{r15_tot['not_sure']}`ns）与全库（`{lib['valid_samples']}` 份）召回",
        f"- **Run 165 已评 `{r165_aud['total_judged']}` 卡（`{r165_good_cnt}` good / `{r165_ng_cnt}` not_good）**：`M1 J==0` **`{r165_m1['good']}` good / `{r165_m1['not_good']}` not_good**（`M3` 误放 `{r165_m3['not_good']}` 张 `not_good`）。",
        f"- **`R1~R5` 历史 `(10, 20)` 已评卡（`{r15_tot['good']}` good / `{r15_tot['not_good']}` not_good / `{r15_tot['not_sure']}` not_sure）**：`M1 J==0` **`{r15_m1['good']}` good / `{r15_m1['not_good']}` not_good / `{r15_m1['not_sure']}` not_sure**。",
        f"- **合并样本外盲审纯度（`Run 165` + `R1~R5`）**：**`{comb_oos['good']}` good / `{comb_oos['not_good']}` not_good / `{comb_oos['not_sure']}` not_sure（纯度 `{comb_oos['purity_pct']}%`）**。",
        f"- **`STR-V2-0012` 显式 `MA(10, 20, 35)` 分组（`{lib['group_ma10_20_35_total']}` 份）**：`J==0` **`{lib['group_ma10_20_35_j0']}/{lib['group_ma10_20_35_total']}`**、`J±1` **`{lib['group_ma10_20_35_pm1']}/{lib['group_ma10_20_35_total']}`**。全库 `{lib['valid_samples']}` 份单档 `J==0` `{lib['f3_10_20_35_j0']}`（`{lib['f3_10_20_35_j0_pct']}%`）、`J±1` `{lib['f3_10_20_35_pm1']}`（`{lib['f3_10_20_35_pm1_pct']}%`），三档并集 `J±1` `{lib['f3_union3_pm1']}`（`{lib['f3_union3_pm1_pct']}%`）。",
        "",
        "| 显式组样本全称 | 品种 · 周期 | `(10, 20, 35)` 偏移 | 三档并集详情 |",
        "| :--- | :--- | :---: | :--- |",
    ])
    for gr in lib["group_ma10_20_35_rows"]:
        lines.append(f"| `{gr['sample_id']}` | `{gr['contract_id']}` · `{gr['tf']}` | `{gr['offsets_10_20_35']}` | `{gr['offsets_union3']}` |")

    lines.extend([
        "",
        "## 五、P0 自检与 P2 `Design_2025_2026` 零盈亏分布",
        f"- **P0 自检全部通过**：`checked_functions = {p0['checked_functions']}`（`EMA` `{p0['ema_references_count']}`、非法浮点 `{p0['forbidden_float_literals_count']}`、允许 `{p0['allowed_floats']}`）；`30` 随机点截断（`{p0['truncation_signals_checked']}` 信号）差异 `{p0['truncation_diffs']}`；`min_j` 差异 `{p0['min_j_diffs']}`；左切片不变性（`{p0['left_slice_checks']}` 深度，含 `#15 SHFE.ao 30m`）差异 `{p0['left_slice_diffs']}`；全 `{p0['mirror_tfs_tested']}` 周期镜像（`{p0['mirror_signals_checked']}` 信号）差异 `{p0['mirror_diffs']}`；`2d` 严格收盘对齐（`{p0['strict_2d_bars_checked']}` 根 K 线）泄漏 `{p0['strict_2d_cutoff_leaks']}`；`core_v1` 单元测试耗时 `{p0['core_v1_elapsed_sec']}`s 通过（`{p0['core_v1_tests_ok']}`）。",
        f"- **P2 `Design_2025_2026`（`{p2['total_design_bars']}` 根 K 线，零盈亏）**：`M1_DuckHeadSens_SMA` 共触发 **`{p2['m1_total_events']}`** 次（多 `{p2['long_events']}` / 空 `{p2['short_events']}`，单边触发率 **`{p2['m1_per_side_rate_pct']}%`**；对比 `M2={p2['m2_total_events']}` [`{p2['m2_per_side_rate_pct']}%`]、`M3={p2['m3_total_events']}` [`{p2['m3_per_side_rate_pct']}%`]）。",
        f"- 可读（`>=6t`）占 `{p2['readable_pct']}%`（`{p2['readable_events']}`）、`U_Gate2` 占 `{p2['u_gate2_pct']}%`（`{p2['u_gate2_events']}`）、中位止损 `{p2['median_stop_ticks']}` tick / `{p2['median_stop_atr']}` ATR；紧凑浅弯占 **`{p2['shallow_s_pct']}%`（`{p2['shallow_s_events']}`）**、穿中线占 `{p2['crossed_ma20_pct']}%`（`{p2['crossed_ma20_events']}`）；`MA60 / MA120` 大河口径 `WithRiver={p2['with_river_events']} ({p2['with_river_pct']}%)`、`InsideTangle={p2['tangle_events']} ({p2['tangle_pct']}%)`、`CounterRiver={p2['counter_river_events']} ({p2['counter_river_pct']}%)`。",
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
        "## 六、P3 第 4 轮 20 卡无剧透研究台队列清单",
        f"- 队列文件：`{p3['queue_path']}`（`cards_count = {p3['cards_count']}`，`ModelReview.research_queue_card` 逐卡校验 **`{p3['model_review_ok_count']}/{p3['cards_count']} OK`**，`R is None` **`{p3['r_none_count']}/{p3['cards_count']}`**，与 `run159 ~ run170` 全历史队列重叠 **`{p3['overlap_with_r1_to_r170_count']}`** 张，`positions = []`）。",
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
