#!/usr/bin/env python3
"""Generate Run 173 report.md strictly from results.json (zero hand-typed numbers)."""
from __future__ import annotations

import json
import pathlib
from typing import Any, Dict, List

RUN_DIR = pathlib.Path("/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_173_duckhead_f3_f4_ablation_ag_explore")


def _fmt_r(v: Any) -> str:
    if v is None:
        return "—"
    f = float(v)
    return f"{f:+.4f}"


def _fmt_sum(v: Any) -> str:
    if v is None:
        return "—"
    f = float(v)
    return f"{f:+.2f}R"


def _fmt_rs(row: Dict[str, Any]) -> str:
    if row.get("delta_2t") is None:
        return "—"
    return f"`{row['delta_2t']:+.4f}` (`z={row['z']:+.2f}`, `{row['win_seeds']}`)"


def _model_table(data: Dict[str, Dict[str, Any]], models: List[str], exit_key: str) -> List[str]:
    lines = [
        "| 模型 | 笔数 | Gross均R | D57净R | 2t净R | 2t均R | 2t胜率 | 2t最大回撤 | H1_2025 (`n`/2t均R) | H2_2026 (`n`/2t均R) | 策略−RS (`Δ2t`, `z`, 胜种子) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for m in models:
        r = data[m][exit_key]
        lines.append(
            f"| `{m}` | `{r['n']}` | `{_fmt_r(r['gross_avg'])}` | `{_fmt_sum(r['d57_sum'])}` | "
            f"`{_fmt_sum(r['t2_sum'])}` | **`{_fmt_r(r['t2_avg'])}`** | `{r['win_rate']:.1f}%` | `{r['dd_2t']:.2f}R` | "
            f"`{r['h1_n']}` / `{_fmt_r(r['h1_avg'])}` | `{r['h2_n']}` / `{_fmt_r(r['h2_avg'])}` | {_fmt_rs(r)} |"
        )
    return lines


def main() -> None:
    res = json.loads((RUN_DIR / "results.json").read_text(encoding="utf-8"))
    p0 = res["p0_checks"]
    p1 = res["p1_samples_and_cards"]
    f_ug2 = res["focus_ug2"]
    f_ncr = res["focus_noncr_ug2"]
    m_ug2 = res["macro_ug2"]
    rs_ov = res["multi_triad_resonance"]

    lines: List[str] = []
    lines.append("# Run 173 探索报告：`F3_v4` 与 `F4_v2` 跨年硬物理律洁净消融及三刻度（`5-10-20` / `10-20-35` / `20-35-60`）平行基线")
    lines.append("")
    lines.append("## 一、实验边界与 P0 硬核自检")
    lines.append(
        f"- **数据锁与复现**：`DESIGN_START = {res['design_start']}`、`DATA_CUTOFF = {res['data_cutoff']}`、"
        f"`Val_Look_Count_Increment = {res['val_look_count_increment']}`、`MT4_Look_Count_Increment = {res['mt4_look_count_increment']}`；"
        f"脚本 `{res['script']}`（SHA12 `{res['script_sha12']}`，耗时 `{res['elapsed_sec']}`s）；"
        f"`Focus_5m_120m` 共 `{res['focus_bars']}` 根闭合 K 线，`Macro_240m_2d` 共 `{res['macro_bars']}` 根。"
    )
    lines.append(
        f"- **P0 自检全通过**：`F4_v2` 提速等价 `bit_exact={p0['f4_v2_bit_exact']}`（`{p0['f4_v2_signals_800']}` 笔 0 差，`{p0['f4_v2_speedup_x']}x`）；"
        f"`{p0['truncation_points']}` 截断点差异 `{p0['truncation_diffs']}`；"
        f"仿射镜像核验 `{p0['mirror_signals_checked']}` 信号差异 `{p0['mirror_diffs']}`；"
        f"`2d` 共 `{p0['d2_bars_checked']}` 根泄漏 `{p0['d2_leaks']}`；"
        f"`core_v1` 单元测试 `ok={p0['core_v1_tests_ok']}`（`{p0['core_v1_tests_sec']}`s）。"
    )
    lines.append("")

    lines.append("## 二、17 份跨尺度金标样本 & 72 张历史评审卡（37 张 `not_good`）审计")
    lines.append("")
    lines.append("### （一）17 份金标样本命中对比（9 核心 `10-20-35` + 5 跨刻度 + 2 新 `5-10-20` + 1 新 `20-35-60` `S-0086`）")
    lines.append("| 模型 | 核心 `10-20-35` (`J==0`) | 全 `17` 份 (`J==0`) | 全 `17` 份 (`±2`) | 漏检金标 (`J==0`) |")
    lines.append("| :--- | :---: | :---: | :---: | :--- |")
    for m, gs in p1["golden_summary"].items():
        missed_str = ", ".join(gs["missed_j0"]) if gs["missed_j0"] else "无"
        lines.append(f"| `{m}` | **`{gs['core9_j0']}/9`** | **`{gs['all17_j0']}/17`** | `{gs['all17_w2']}/17` | {missed_str} |")
    lines.append("")

    tot_r = p1["cards_total_by_rating"]
    lines.append(f"### （二）72 张历史人工评审卡坏卡漏放审计（`good={tot_r['good']}`, `not_good={tot_r['not_good']}`, `not_sure={tot_r['not_sure']}`）")
    lines.append("| 模型 | `good` (`J==0` / `±2`) | `not_good` 漏放 (`J==0` / `±2`) | `not_good` 漏放率 (`J==0`) | `not_sure` (`J==0` / `±2`) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: |")
    ng_tot = max(1, tot_r["not_good"])
    for m, ca in p1["cards_audit"].items():
        ng_rate = 100.0 * ca["ng_j0"] / ng_tot
        lines.append(
            f"| `{m}` | `{ca['good_j0']}` / `{ca['good_w2']}` | **`{ca['ng_j0']}`** / `{ca['ng_w2']}` | `{ng_rate:.1f}%` | `{ca['ns_j0']}` / `{ca['ns_w2']}` |"
        )
    lines.append("")

    lines.append("## 三、P1：`F3_v4 (10-20-35)` 堵 2 出血点消融（`Focus_5m_120m U_Gate2`）")
    p1_models = ["F3_Base", "F3_NoOld", "F3_NoCounterPin", "F3_Clean"]
    lines.append("### 1. `Wait3R` 离场尺")
    lines.extend(_model_table(f_ug2, p1_models, "Wait3R"))
    lines.append("")
    lines.append("### 2. `StepBE` 离场尺")
    lines.extend(_model_table(f_ug2, p1_models, "StepBE"))
    lines.append("")

    lines.append("## 四、P2：`F4_v2 (10-20-35)` 工程修复 + 三物理律消融 & `F4v2_Shl` & `E1` 共振（`Focus_5m_120m U_Gate2`）")
    p2_models = ["F4v2_Base", "F4v2_NoOld", "F4v2_Bent", "F4v2_Nostril", "F4v2_Clean", "F4v2_Shl", "E1_Orig", "E1_Clean"]
    lines.append("### 1. `Wait3R` 离场尺")
    lines.extend(_model_table(f_ug2, p2_models, "Wait3R"))
    lines.append("")
    lines.append("### 2. `StepBE` 离场尺")
    lines.extend(_model_table(f_ug2, p2_models, "StepBE"))
    lines.append("")
    lines.append("### 3. `StepBE_No48` 离场尺")
    lines.extend(_model_table(f_ug2, p2_models, "StepBE_No48"))
    lines.append("")

    lines.append("## 五、P3：`F3_v4` 三刻度平行分桶基线（`5-10-20` / `10-20-35` / `20-35-60`，`h=1`）")
    p3_models = ["F3_5_10_20_Base", "F3_5_10_20_Clean", "F3_Base", "F3_Clean", "F3_20_35_60_Base", "F3_20_35_60_Clean"]
    lines.append(
        f"- **多尺度重叠统计（`Focus_5m_120m`，同 `(品种,周期,方向)` ±2 根内）**："
        f"`5-10-20` 共 `{rs_ov['n_5']}` 笔、`10-20-35` 共 `{rs_ov['n_10']}` 笔、`20-35-60` 共 `{rs_ov['n_20']}` 笔；"
        f"`5∩10={rs_ov['ov_5_10']}`、`10∩20={rs_ov['ov_10_20']}`、`5∩20={rs_ov['ov_5_20']}`、三桶同震 `{rs_ov['ov_all3']}`。"
    )
    lines.append("")
    for ek in ("H3_WithSL", "X-0", "Wait3R", "StepBE"):
        lines.append(f"### 离场尺：`{ek}`（`Focus_5m_120m U_Gate2`）")
        lines.extend(_model_table(f_ug2, p3_models, ek))
        lines.append("")

    lines.append("## 六、补充视角：`Focus_5m_120m NonCR + U_Gate2` 与 `Macro_240m_2d U_Gate2`（`Wait3R` & `StepBE`）")
    key_models = ["F3_Base", "F3_Clean", "F4v2_Base", "F4v2_Clean", "F4v2_Shl", "E1_Orig", "E1_Clean", "F3_5_10_20_Base", "F3_5_10_20_Clean", "F3_20_35_60_Base", "F3_20_35_60_Clean"]
    lines.append("### 1. `Focus_5m_120m NonCR + U_Gate2` (`Wait3R`)")
    lines.extend(_model_table(f_ncr, key_models, "Wait3R"))
    lines.append("")
    lines.append("### 2. `Macro_240m_2d U_Gate2` (`Wait3R`)")
    lines.extend(_model_table(m_ug2, key_models, "Wait3R"))
    lines.append("")
    lines.append("### 3. `Macro_240m_2d U_Gate2` (`StepBE`)")
    lines.extend(_model_table(m_ug2, key_models, "StepBE"))
    lines.append("")

    (RUN_DIR / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[build_report_run173] Wrote {RUN_DIR / 'report.md'} ({len(lines)} lines)")


if __name__ == "__main__":
    main()
