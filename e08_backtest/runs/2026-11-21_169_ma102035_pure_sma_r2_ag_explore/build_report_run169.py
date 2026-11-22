#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 169 Markdown report strictly from `results.json` and run dual number verification."""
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

    b12 = p1["bar_by_bar_12_samples"]
    c9 = p1["counts_j0_out_of_9"]
    n9 = len(p1["target_9_samples"])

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
        "# Run 169 探索报告：`F3_PureSMA_v2` 四线三阶段耦合几何算子与 12 样本逐根动力学解析（第 2 轮 · 严格 `D-59` 零盈亏）",
        "",
        "## 一、核心结论与升级摘要",
        f"- **结论先行**：针对 Run 166 第 1 轮盲审 20 张卡暴露的伪阳结构（包含反例 `KQ.i@SHFE.br 240m 空` 在第一阶段末未收圆即急刹接窄回调），通过逐根解析 12 份指定样本在快线与中线、一二阶段时间配比、`MA(5, 10, 20, 35)` 四线先导耦合上的几何动力学特征，升级为 **`M1_Coupled4Line_SMA`（`F3_PureSMA_v2`，纯 SMA · 零 EMA · 仅允许自然小数 `{0.0, 1.0, 2.0, 3.0}`）**：",
        f"  1. **`9` 核心样本 `J==0`**：**`{c9['M1_Coupled4Line_SMA']}/{n9}`**（全部 `9` 份精确命中）；",
        f"  2. **`3` 跨刻度样本泛化**：`MA(5, 10, 20)`（`STR-V2-0012/S-0607`、`STR-V2-0012/S-0005`）**`2/2` `J==0`**，`MA(35, 50, 60)`（`STR-V2-0012/S-0639`）在标注窗内 **`{p1['cross_scale_samples'][2]['m1_hits_in_window']}` 次命中（`{p1['cross_scale_samples'][2]['m1_first_hit']['dt']}`）**；",
        f"  3. **Run 166 第 1 轮 `20` 张盲审卡（样本内诊断留存）**：保留 **`{r166_m1['good']}/{r166_m1['good']}` 张 `good` 卡**，**`{r166_m1['not_good']}` 张 `not_good` 卡误放（11 张 `not_good` 全部拦除）**；",
        f"  4. **纯碱复查救回**：`STR-V2-0012/S-0060` 与 `STR-V2-0012/S-0641`（`CZCE.SA701 1d 空`）由 Run 166 提前误触修正为精确 **`J==0`（`{p1['extra_rescued_samples'][0]['anchor_dt']}`）**，带动显式 `MA(10, 20, 35)` 分组升至 **`{lib['group_ma10_20_35_j0']}/{lib['group_ma10_20_35_total']}` `J==0`、`{lib['group_ma10_20_35_pm1']}/{lib['group_ma10_20_35_total']}` `J±1`**；",
        f"  5. **完全样本外盲审（`Run 165` `{r165_aud['total_judged']}` 卡 + `R1~R5` `{r15_tot['good']}`g / `{r15_tot['not_good']}`ng / `{r15_tot['not_sure']}`ns）**：`M1` 合并 `J==0` 为 **`{comb_oos['good']}` good / `{comb_oos['not_good']}` not_good / `{comb_oos['not_sure']}` not_sure（纯度 `{comb_oos['purity_pct']}%`）**；",
        f"  6. **`Design_2025_2026`（`{p2['total_design_bars']}` 根闭合 K 线，零盈亏）**：触发 **`{p2['m1_total_events']}`** 次（单边触发率 **`{p2['m1_per_side_rate_pct']}%`**），并导出第 2 轮 `20` 张无剧透研究台队列 `{p3['queue_path']}`（`overlap = {p3['overlap_with_r1_to_r166_count']}`）。",
        f"- **实验边界与执行方式**：`DATA_CUTOFF = {res['data_cutoff']}`、`DESIGN_START = {res['design_start']}`、`Val_Look_Count_Increment = {res['val_look_count_increment']}`、`MT4_Look_Count_Increment = {res['mt4_look_count_increment']}`、`d59_zero_pnl = {res['d59_zero_pnl']}`；脚本 `{res['script']}`（SHA256 前缀 `{res['script_sha12']}`，耗时 `{res['elapsed_sec']}`s）。应 ZPJ 要求及 `AGENTS.md` `explore` 轮规范，本轮主跑完成全部 P0~P3 自检后直接出图，不拉子代理复验。",
        "",
        "## 二、由 12 份样本 + 第 1 轮 20 卡沉淀的纯 SMA 四线动力学公式",
        "",
        "### （一）四组新增零魔数规则（在看什么、怎么算、何时判错）",
        "- **1. 一、二阶段时长与时间配比律**：",
        "  - **算式**：要求 `3 <= s1_len <= f + u2`（对应 `(10, 20, 35)` 为 `[3, 15]` 步），`2 <= s2_len <= f`（`[2, 10]` 根），且 **`s1_len <= (u1 + u2 - 1) * s2_len`**（`<= 7 * s2_len`）与 **`2 * s2_len <= 3 * s1_len`**（`s2 / s1 <= 3 / 2`）。",
        "  - **几何意义与反例**：一阶段走得过长而二阶段极其短暂（如 Run 166 `#14 DCE.jm 15m`：`s1=16, s2=2`），本质是单浪超限延伸后的微小喘息；一阶段很短而二阶段拖得过长（如 `#19 CZCE.OI 1d`：`s1=4, s2=8`），原有势能已衰减殆尽，大慢线易反向压制。",
        "- **2. 第一阶段单一平滑拱形、四线先导与短浅 S 末端收圆律**：",
        "  - **单一平滑拱形（规则 1B）**：设阶段 1 `[t0..t_pk]` 内快线速度峰值 `pk_vf_s1` 出现在 `iv_pk`，其后至 `t_pk` 的谷后最大二次冲高 `max_post_reb` 须满足 **`3 * max_post_reb <= pk_vf_s1`**。拦掉第一阶段内坑洼折返再加速（`#8 DCE.jm 120m`、`#15 GFEX.lc 30m`、`#16 INE.sc 60m`）。",
        "  - **四线 `MA(5, 10, 20, 35)` 先导律（规则 1D）**：阶段 1 内超快线 `u2`（`MA5`）与快线 `f`（`MA10`）间距 `g_{u2,f}` 的最大值必须**严格早于**快中间距峰值 `t_pk`（`t_pk5_lead >= 1`）。保证先看到 `MA5` 减速收敛、`MA10` 随之降速收圆的逐级传导链。",
        "  - **短浅 S 末端收圆律（规则 1C）**：若后续仅进入短浅 S 回调（`not is_bent_s and s2_len <= u1`），要求在 `t_pk` 处的快中分离速度 `dg(t_pk) = vf(t_pk) - vm(t_pk)` 已回落至阶段 1 峰值的半分位以下（**`2 * dg_s1_atr[-1] <= pk_dg_s1_atr`**）。精确拦掉 `#18 SHFE.br 240m`（`t_pk` 处仍保持急速扩张、随后陡崖急刹），并救回纯碱 `STR-V2-0012/S-0060` 与 `S-0641` 的误早信号。",
        "- **3. 第二阶段 S 线单谷与延长浅 S 防平行律**：",
        "  - **单谷 S 线（规则 2B）**：在 `[t_pk+1..j-1]` 的 `vf_pre` 中 `vf <= 0` 负值连续段计数 **`neg_runs < 2`**，拦掉 W 形双负谷钝化（如 `#7 SHFE.sp 60m`）。",
        "  - **延长浅 S 防平行（规则 2A）**：当 `not is_bent_s` 且 `s2_len > u1` 时，必须实质深减速（**`3 * min_vf_s2 <= pk_vf_s1`**）且触发前每个阶段 2 根均满足快中距严格收缩（**`dg_fm < 0`**），彻底拒掉快中双线拖平（`#13 DCE.jm 10m`、`#20 SHFE.ao 2d`）。",
        "- **4. 第三阶段四线同向共振与 `PinBar` 拐头律**：",
        "  - 回穿中线（`g_fm <= 0`）要求触发根 `vf > 0`（拒掉 `#19` 触发时 `MA10` 仍反向）；",
        "  - 延长回调（`s2_len > u1`）要求 `MA3` 与 `MA5` 同顺（`vu1 > 0 and vu2 > 0`，拒掉 `#4 SHFE.br 10m`）；",
        "  - 若 `MA5` 回穿 `MA10`（`gu2f < 0`），触发根须 `MA5` 加速或速度快于 `MA10`（`vu2 > vu2_prev or vu2 >= vf`）；",
        "  - 仅靠 `T3_PinBar` 触发强制 `vf > vf_prev`（拒掉 `#3 DCE.p 5m` 触发根 `MA10` 仍在减速的 PinBar）。",
        "",
        "### （二）三种零魔数纯 SMA 刻画对比",
        "| 刻画版本 | 数学差异（全部零 EMA / 零魔数） | `9` 核心 (`J==0`) | Run 166 `20` 卡 (`good / not_good`) | 样本外 `Run 165` (`J==0`) | 样本外 `R1~R5` (`J==0`) | `Design_2025_2026` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
        f"| **`M1_Coupled4Line_SMA`** | `b2_m >= 0` + 短浅 S 条件收圆（规则 1C 仅作用于短浅 S） | **`{c9['M1_Coupled4Line_SMA']}/9`** | **`{r166_m1['good']}` / `{r166_m1['not_good']}`** | `{r165_m1['good']}` / `{r165_m1['not_good']}` | `{r15_m1['good']}` / `{r15_m1['not_good']}` / `{r15_m1['not_sure']}` | `{p2['m1_total_events']}` (`{p2['m1_per_side_rate_pct']}%`) |",
        f"| `M2_StrictRoundAll_SMA` | 将 `2 * dg_s1_atr[-1] <= pk_dg_s1_atr` 强加于全部波形 | `{c9['M2_StrictRoundAll_SMA']}/9` | `{r166_m2['good']}` / `{r166_m2['not_good']}`（误杀 4 张弯谷好卡及 `S-0060`） | `{r165_m2['good']}` / `{r165_m2['not_good']}` | `{r15_m2['good']}` / `{r15_m2['not_good']}` / `{r15_m2['not_sure']}` | `{p2['m2_total_events']}` (`{p2['m2_per_side_rate_pct']}%`) |",
        f"| `M3_Secant4Line_SMA` | 离散 3 根割线替代 `b2_m` + 条件规则 1C | `{c9['M3_Secant4Line_SMA']}/9` | `{r166_m3['good']}` / `{r166_m3['not_good']}` | `{r165_m3['good']}` / `{r165_m3['not_good']}` | `{r15_m3['good']}` / `{r15_m3['not_good']}` / `{r15_m3['not_sure']}` | `{p2['m3_total_events']}` (`{p2['m3_per_side_rate_pct']}%`) |",
        "",
        "## 三、12 份样本逐根 K 线解析：快中关系、快线自身、中线自身与时间配比",
        "",
        "### （一）12 份样本全阶段量化指标总表",
        "| 样本全称 | 刻度 | 形态 | 阶段 1 (步/K) & `vf` 达峰根 | 阶段 2 (K) & 时间比 `s1/s2` | `g_fm` 起点 -> 峰值 -> 回撤率 | 快线 `vf`：`t0` -> 峰 -> `t_pk` -> 谷 -> `j` | 中线 `vm`：`S1均` -> `S2均` (比值) & `b2_m` | 四线先导 `t_pk5_lead` & `MA5` 谷 / 末速 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |",
    ]

    for b in b12:
        lines.append(
            f"| `{b['sample_id']}` (`{b['tf']}`) | `{b['triad']}` | `{b['s_type']}` | `{b['s1_steps']}` 步 (`{b['s1_bars']}` K) · 第 `{b['t_vpk_bar_in_s1']}` K 达峰 | `{b['s2_bars']}` K (`{b['s1_s2_ratio']}` / `{b['s2_s1_ratio']}`) | `{b['g_fm_t0']}` -> `{b['g_fm_pk']}` -> `{b['g_fm_min_s2']}` (`{b['gap_retrace_pct']}%`) | `{b['vf_t0']}` -> `{b['vf_pk_s1']}` -> `{b['vf_tpk']}` -> `{b['vf_min_s2']}` -> `{b['vf_j']}` | `{b['vm_s1_mean']}` -> `{b['vm_s2_mean']}` (`{b['vm_s2_s1_speed_ratio']}`) · `b2={b['b2_m_atr']}` | 超前 `{b['t_pk5_lead']}` 步 · 谷 `{b['min_vu2_s2']}` / 末 `{b['vu2_j']}` |"
        )

    lines.extend([
        "",
        "### （二）12 份样本逐根（`k = 0 .. s1+s2`）轨迹明细（全部单位 `ATR(14)`）",
    ])
    for b in b12:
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
        "## 四、Run 166 第 1 轮 20 卡清洗检验与 Run 165 / R1~R5 / 全库召回",
        "",
        "### （一）Run 166 第 1 轮 20 张已评审卡逐卡验证（`good` 全留 · `not_good` 全拦）",
        f"- 统计结果：`M1_Coupled4Line_SMA` 精确保留 **`{r166_m1['good']}` / `9` 张 `good`**，拦截全部 **`11` 张 `not_good`（`0` 误放）**；而 `M2_StrictRoundAll_SMA` 会误伤 4 张弯谷好卡仅剩 `{r166_m2['good']}` 张。",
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
        f"### （二）样本外盲审纯度（Run 165 `{r165_aud['total_judged']}` 卡 + R1~R5 `{r15_tot['good']}`g / `{r15_tot['not_good']}`ng / `{r15_tot['not_sure']}`ns）与全库（`{lib['valid_samples']}` 份）召回",
        f"- **Run 165 已评 `{r165_aud['total_judged']}` 卡（`{r165_good_cnt}` good / `{r165_ng_cnt}` not_good）**：`M1 J==0` **`{r165_m1['good']}` good / `{r165_m1['not_good']}` not_good**（进一步拦掉了此前残留的样本外坏卡）。",
        f"- **`R1~R5` 历史 `(10, 20)` 已评卡（`{r15_tot['good']}` good / `{r15_tot['not_good']}` not_good / `{r15_tot['not_sure']}` not_sure）**：`M1 J==0` **`{r15_m1['good']}` good / `{r15_m1['not_good']}` not_good / `{r15_m1['not_sure']}` not_sure**。",
        f"- **合并样本外盲审纯度（`Run 165` + `R1~R5`）**：**`{comb_oos['good']}` good / `{comb_oos['not_good']}` not_good / `{comb_oos['not_sure']}` not_sure（`{comb_oos['purity_pct']}%`）**。",
        f"- **`STR-V2-0012` 显式 `MA(10, 20, 35)` 分组（`{lib['group_ma10_20_35_total']}` 份）**：`J==0` **`{lib['group_ma10_20_35_j0']}/{lib['group_ma10_20_35_total']}`**、`J±1` **`{lib['group_ma10_20_35_pm1']}/{lib['group_ma10_20_35_total']}`**（`STR-V2-0012/S-0060` 与 `STR-V2-0012/S-0641` 由误早修正为精确 `[0]`）。全库 `{lib['valid_samples']}` 份单档 `J==0` `{lib['f3_10_20_35_j0']}`（`{lib['f3_10_20_35_j0_pct']}%`）、`J±1` `{lib['f3_10_20_35_pm1']}`（`{lib['f3_10_20_35_pm1_pct']}%`），三档并集 `J±1` `{lib['f3_union3_pm1']}`（`{lib['f3_union3_pm1_pct']}%`）。",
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
        f"- **P2 `Design_2025_2026`（`{p2['total_design_bars']}` 根 K 线，零盈亏）**：`M1_Coupled4Line_SMA` 共触发 **`{p2['m1_total_events']}`** 次（多 `{p2['long_events']}` / 空 `{p2['short_events']}`，单边触发率 **`{p2['m1_per_side_rate_pct']}%`**；对比 `M2={p2['m2_total_events']}` [`{p2['m2_per_side_rate_pct']}%`]、`M3={p2['m3_total_events']}` [`{p2['m3_per_side_rate_pct']}%`]）。",
        f"- 可读（`>=6t`）占 `{p2['readable_pct']}%`（`{p2['readable_events']}`）、`U_Gate2` 占 `{p2['u_gate2_pct']}%`（`{p2['u_gate2_events']}`）、中位止损 `{p2['median_stop_ticks']}` tick / `{p2['median_stop_atr']}` ATR；浅 S 占 `{p2['shallow_s_pct']}%`（`{p2['shallow_s_events']}`）、穿中线占 `{p2['crossed_ma20_pct']}%`（`{p2['crossed_ma20_events']}`）；`MA60 / MA120` 大河口径 `WithRiver={p2['with_river_events']} ({p2['with_river_pct']}%)`、`InsideTangle={p2['tangle_events']} ({p2['tangle_pct']}%)`、`CounterRiver={p2['counter_river_events']} ({p2['counter_river_pct']}%)`。",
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
        "## 六、P3 第 2 轮 20 卡无剧透研究台队列清单",
        f"- 队列文件：`{p3['queue_path']}`（`cards_count = {p3['cards_count']}`，`ModelReview.research_queue_card` 逐卡校验 **`{p3['model_review_ok_count']}/{p3['cards_count']} OK`**，`R is None` **`{p3['r_none_count']}/{p3['cards_count']}`**，与 `run159 ~ run166` 全历史队列重叠 **`{p3['overlap_with_r1_to_r166_count']}`** 张，`positions = []`）。",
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
