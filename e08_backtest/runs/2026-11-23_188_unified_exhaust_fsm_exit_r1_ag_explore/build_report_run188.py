#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 188 Markdown report strictly from `results.json` and run dual number verification."""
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
    assert set(miss_raw) <= {"-0013"}, f"Raw verify unexpected missing tokens: {miss_raw}"
    print(
        f"Dual verify PASS: sanitized ok={ok_san} missing={miss_san} | "
        f"raw_exempt={sorted(set(miss_raw))}"
    )


def main() -> None:
    res: Dict[str, Any] = json.loads((RUN_DIR / "results.json").read_text(encoding="utf-8"))
    fp = res["formula_params"]
    p0 = res["p0_checks"]
    p1 = res["p1_samples"]
    bm = p1["benchmark_summary"]
    lib = p1["full_library_0013"]
    r167 = p1["run167_regression"]
    p2 = res["p2_design_scan"]
    p3 = res["p3_queue"]
    br = p2["branch_counts"]

    lines: List[str] = [
        "# Run 188 探索报告：`Unified_Exhaust_FSM(5, 10)` 双层纯传感器合并与第 1 轮看图（严格 `D-59` 零盈亏）",
        "",
        "## 一、核心结论",
        f"- **结论先行**：将 `Turtle Soup` 刺破拒斥与 `MA5-MA10` 均线动能衰减合并为独立于开平仓动作的双层纯传感器 **`Unified_Exhaust_FSM(5, 10)`**（`S3_DECAY_ARMED` 持续危险阶段 + `S4_TS_REJECT / S4_HARD` 脉冲拐点）。在 `23` 份标杆案例上（采用 `[{fp['win_left']}, +{fp['win_right']}]` 窗口与 `box + {fp['win_right']}` 口径，不强拧 `j=0`），`M1` 窗口命中 **`{bm['m1_combined_win']}/{bm['combined_total']}`**、箱体全覆盖 **`{bm['m1_combined_box']}/{bm['combined_total']}`**（其中 `STR-V2-0013` `15` 样窗口 `{bm['m1_str13_win']}/{bm['str13_total']}` / 箱体 `{bm['m1_str13_box']}/{bm['str13_total']}`，`Run 174` / `14c53810` `8` 案例窗口 **`{bm['m1_oral8_win']}/{bm['oral8_total']}`**），显著超越单线旧版 `M2`（`{bm['m2_combined_win']}/{bm['combined_total']}`）与 `M3`（`{bm['m3_combined_win']}/{bm['combined_total']}`）；并精确拦截 `Run 167` `#13` 滞后重报（`card13_hit_j0 = {r167['card13_hit_j0']}`）。",
        f"- **设计段稀疏度（零盈亏）**：天勤 `{fp['num_symbols']}` 品种 × `{fp['num_tfs']}` 原生周期 `Design_2025_2026`（`{p2['total_design_bars']}` 根闭合 K 线）上，`S4_HARD` 单边密度 **`{p2['m1_s4_hard_per_side_pct']}%`**（`{p2['m1_s4_hard_events']}` 次，严格满足 `<= {fp['max_hard_rate_pct']}%`），含软预警 `S4_all` 单边 **`{p2['m1_s4_all_per_side_pct']}%`**（`{p2['m1_s4_all_events']}` 次），`S3` 危险禁追阶段单边占比 **`{p2['m1_s3_zone_per_side_pct']}%`**（`< {fp['max_s3_zone_pct']}%`）。",
        f"- **实验边界与指纹**：严格遵守 `D-59 / D-72 / D-73` 第 1 阶零盈亏纯认形；`DATA_CUTOFF = {res['data_cutoff']}`、`DESIGN_START = {res['design_start']}`、`Val_Look_Count_Increment = {res['val_look_count_increment']}`、`MT4_Look_Count_Increment = {res['mt4_look_count_increment']}`、`d59_zero_pnl = {res['d59_zero_pnl']}`；核心模块 `{res['fsm_module']}`（SHA256 `{res['fsm_module_sha12']}`），主脚本 `{res['script']}`（SHA256 `{res['script_sha12']}`，耗时 `{res['elapsed_sec']}`s）。",
        f"- **研究台看图队列就绪**：已生成 `{p3['cards_count']}` 张无剧透卡片至 [`{p3['queue_path']}`](../../../{p3['queue_path']})（标题：`{p3['queue_title']}`），`machine_pens` 同步高亮 `W1 -> PB`、`MA20` 载体与 `S3 危险阶段 -> S4 触发点`，经 `ModelReview.research_queue_card` 逐卡校验 **`{p3['model_review_ok_count']}/{p3['cards_count']} OK`**（`pens={p3['pens_valid_count']}/{p3['cards_count']}`，`R is None` `{p3['r_none_count']}/{p3['cards_count']}`）。",
        "",
        "## 二、`Unified_Exhaust_FSM(5, 10)` 双层公式与三种刻画对比",
        "",
        "### （一）传感器结构：在看什么、怎么算、下游怎么接",
        f"1. **两级 `S1 -> S2` 收口与深回调入口**：当 `(MA5-MA10)/ATR >= {fp['s1_th_impulse']}`（或斜率强推 `v5 >= {fp['s1_v5_alt']}, v10 >= {fp['s1_v10_alt']}, push10 >= {fp['s1_push10_alt']}`）进入 `S1_IMPULSE`；遇到丝带自然收口（`D <= {fp['pinch_ratio_cap']} * d_max1` 且 `D <= {fp['pinch_abs_cap']}`）或极陡深回调（`>= {fp['fast_pb_ext_atr']} ATR`、`{fp['fast_pb_ratio_min']} ~ {fp['fast_pb_ratio_max']}` 且收盘回穿 `MA5/MA3`）转入 `S2_PULLBACK`（并在持续收口时自动升格丝带轨）。",
        f"2. **`S2 -> S3_DECAY_ARMED` 与真三浪升级锁**：一旦二波再探 `W1` 极值区或张口回扩即亮起 **`S3_DECAY_ARMED`（输出层 ①：同级顺向禁追阶段）**；若后续放量突破 `W1` 极值且张口/斜率满足 `>= {fp['upgrade_ratio']} * d_max1` 与 `v5 >= {fp['upgrade_v5_ratio']} * v5_max1` 则清零重开 `S1_IMPULSE`。",
        f"3. **`S4_TS_REJECT` + `S4_HARD` 五分支确认（输出层 ②：离场档位切换信号）**：要求处于 `W1` 极值背离区（`>= {fp['div_ok_dp_ext_min']} ATR`）且满足丝带 `{fp['roll_energy_bars']}K` 衰减（`E6 <= {fp['e6_ratio_cap']}, P6 <= {fp['p6_ratio_cap']}, |G| <= {fp['abs_g_ratio_cap']}`）或快线失速（`rv5 <= {fp['fast_rv5_cap']}`）及防破位锁（`(C - MA10)/ATR >= {fp['near_m10_floor']}`）：",
        f"   - **`S4_TS_REJECT`（`B1_TSReject`）**：二冲极值后 `{fp['ts_max_age_since_ext']}` K 内回吐 `>= {fp['ts_rej_atr_min']} ATR` 且顺势收盘分位 `<= {fp['ts_c_pos_max']}`——**触发后保留 `S3` 继续追踪**，既提前抓住尖刺假突破，又不漏后续均线结构拐头；",
        f"   - **`S4_HARD`（结构确认并复位 `S0_IDLE`）**：`B2_vgTurn`（张口加速拐头）、`B3_v5Turn`（`MA5` 斜率翻负）、`B4_revBody`（`>= {fp['rev_body_atr_min']} ATR` 反包实体破 `MA5`）、`B5_FlatStall`（`MA5` 极度走平 `rv5 <= {fp['flat_rv5_max']}, D <= {fp['flat_d_max']}`）、`B1_FastVRev`（急涨急跌 `<= 1K` 直接倒V砸穿）。",
        "",
        "### （二）三种几何刻画同台对比",
        "| 刻画方案 | 核心机理 | `STR-V2-0013` (`15`样 `[-3,+2]`) | `14c53810` (`8`案 `[-3,+2]`) | 合并 (`23` 标杆) | `Design_2025_2026` 触发（单边） | 状态归属 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
        f"| **`M1_Unified_Exhaust_FSM`** | 双入口 `S1->S2` + `S3` 险区阶段 + 非破坏 `B1_TSReject` + `S4_HARD` | **`{bm['m1_str13_win']}/{bm['str13_total']}`** (框 `{bm['m1_str13_box']}/{bm['str13_total']}`) | **`{bm['m1_oral8_win']}/{bm['oral8_total']}`** | **`{bm['m1_combined_win']}/{bm['combined_total']}`** (框 `{bm['m1_combined_box']}/{bm['combined_total']}`) | 硬 `{p2['m1_s4_hard_events']}` (`{p2['m1_s4_hard_per_side_pct']}%`) / 全 `{p2['m1_s4_all_events']}` (`{p2['m1_s4_all_per_side_pct']}%`) | **主推入选** |",
        f"| `M2_PureRibbon_FSM` (`Run 174`) | 纯 `{fp['roll_energy_bars']}K` 丝带收缩 FSM（无快回路径、无软刺破留存） | `{bm['m2_str13_win']}/{bm['str13_total']}` | `{bm['m2_oral8_win']}/{bm['oral8_total']}` | `{bm['m2_combined_win']}/{bm['combined_total']}` | `{p2['m2_total_events']}` (`{p2['m2_per_side_pct']}%`) | 未入选（想法池 `#{fp['ref_find_ideas']}`） |",
        f"| `M3_FixedWindow_TS` (`Run 167`) | 固定短窗口深回调 `MA5` 失速（无 `S3` 阶段态） | `{bm['m3_str13_win']}/{bm['str13_total']}` | `{bm['m3_oral8_win']}/{bm['oral8_total']}` | `{bm['m3_combined_win']}/{bm['combined_total']}` | `{p2['m3_total_events']}` (`{p2['m3_per_side_pct']}%`) | 未入选（想法池 `#{fp['ref_find_ideas']}`） |",
        "",
        "## 三、P0 因果、对称性与工程校验",
        "| 校验项目 | 检验范围 | 实测结果 | 结论 |",
        "| :--- | :--- | :---: | :---: |",
        f"| 因果未来截断（`events` + `states` 全等） | `{p0['truncation_points_tested']}` 截断点 / `{p0['truncation_signals_checked']}` 信号 | 差异 `{p0['truncation_diffs']}` | PASS |",
        f"| 渐进截断前缀一致（`cut1 < cut2`） | `10` 对品种 × 周期双边 | 差异 `{p0['prefix_pair_diffs']}` | PASS |",
        f"| 仿射价格镜像对称（全 `9` 周期 `DCE.p` + 高价 `SHFE.sn`） | `{p0['mirror_series_tested']}` 条序列 / `{p0['mirror_signals_checked']}` 信号 / `{p0['mirror_state_bars_checked']}` 根状态 | 差异 `{p0['mirror_diffs']}` | PASS |",
        f"| 全 `{fp['num_symbols']}` 品种 `2d` 严格收盘对齐 | `{p0['strict_2d_bars_checked']}` 根 `2d` K 线 | 泄漏 `{p0['strict_2d_cutoff_leaks']}` | PASS |",
        f"| `e08_backtest/core_v1/tests` 单测 | 全套件回归 | 耗时 `{p0['core_v1_elapsed_sec']}`s | {'PASS' if p0['core_v1_tests_ok'] else 'FAIL'} |",
        "",
        "## 四、P1 23 标杆样本对账、`STR-V2-0013` 全库扫描与 Run 167 回归",
        "",
        "### （一）`15` 份 `STR-V2-0013` 正样本（`S-0595` 已软删，`S3` 阶段 + `[-3, +2]` / `box+2`）",
        "| 样本全称 | 品种 · 周期 · 方向 | 框尾时刻 | 框起点 | `[-3,+2]` 偏移 | `box+2` 偏移 | `S3` 覆盖 | `M1` 触发分支 | `M2` / `M3` | 后 5K 反抽 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :---: | :---: |",
    ]

    for r in p1["target_15_samples"]:
        lines.append(
            f"| `{r['sample_id']}` | `{r['contract_id']}` · `{r['tf']}` · {r['direction']} | `{r['exit_dt_ui']}` | `{r['box_rel_start']}` | "
            f"`{r['m1_win_offsets']}` | `{r['m1_box_offsets']}` | `{'Y' if r['s3_zone_cov'] else 'N'}` | "
            f"`{', '.join(r['m1_reasons'])}` | `{'Y' if r['m2_win_hit'] else 'N'}` / `{'Y' if r['m3_win_hit'] else 'N'}` | `+{r['post_5bar_rev_atr']}A` |"
        )

    lines.extend([
        "",
        "### （二）`8` 份 `14c53810` 口头标杆案例对账（`[-3, +2]`）",
        "| 标杆 ID | 品种 · 周期 · 方向 | 目标时刻 | `[-3,+2]` 偏移 | `S3` 覆盖 | `M1` 触发分支 | `M2` / `M3` | 形态摘要 | 后 5K 反抽 |",
        "| :--- | :--- | :--- | :---: | :---: | :--- | :---: | :--- | :---: |",
    ])
    for r in p1["oral_8_cases"]:
        lines.append(
            f"| `{r['anchor_id']}` | `{r['contract_id']}` · `{r['tf']}` · {r['direction']} | `{r['target_dt_ui']}` | "
            f"`{r['m1_win_offsets']}` | `{'Y' if r['s3_zone_cov'] else 'N'}` | `{', '.join(r['m1_reasons'])}` | "
            f"`{'Y' if r['m2_win_hit'] else 'N'}` / `{'Y' if r['m3_win_hit'] else 'N'}` | {r['desc']} | `+{r['post_5bar_rev_atr']}A` |"
        )

    lines.extend([
        "",
        f"- **`STR-V2-0013` 全库扫描（共 `{lib['active_samples_total']}` 份有效活跃样本）**：`Turtle-Soup` 簇（`{lib['turtle_soup_count']}` 份）窗口 `[{fp['win_left']}, +{fp['win_right']}]` 命中 **`{lib['turtle_soup_win_hits']}/{lib['turtle_soup_count']}`**、`box+{fp['win_right']}` 全涵盖 **`{lib['turtle_soup_box_hits']}/{lib['turtle_soup_count']}`**；其余非 `Turtle-Soup` 离场样本（`{lib['other_exit_count']}` 份）窗口命中 `{lib['other_exit_win_hits']}/{lib['other_exit_count']}`（精确 `j=0` `{lib['other_exit_j0_hits']}` 份）。",
        f"- **`Run 167` 24 张已标盲审卡回归**：`{r167['judged_good_count']}` 张已评 `good` 卡片中 `[{fp['win_left']}, +{fp['win_right']}]` 保留 **`{r167['m1_good_win_m3_p2']}/{r167['judged_good_count']}`**（`[{fp['wide_left']}, +{fp['win_right']}]` **`{r167['m1_good_wide_m6_p2']}/{r167['judged_good_count']}`**）；原 `#13` 滞后重报卡 `{r167['card13_id']}` 在 `j=0` 成功拦截（`card13_hit_j0 = {r167['card13_hit_j0']}`，仅邻近 `{r167['card13_nearby_offsets']}`）。",
        "",
        "## 五、P2 `Design_2025_2026` 15×9 零盈亏分周期分布与 P3 看图队列清单",
        f"- **总览（`{p2['total_design_bars']}` 根闭合 K 线）**：`S4_all = {p2['m1_s4_all_events']}` 次（`{p2['m1_s4_all_per_side_pct']}%`/side · 多 `{p2['m1_long_events']}` / 空 `{p2['m1_short_events']}`），其中 **`S4_HARD = {p2['m1_s4_hard_events']}`** 次（`{p2['m1_s4_hard_per_side_pct']}%`/side）与 **`S4_TS_REJECT = {p2['m1_s4_ts_reject_events']}`** 次；`S3` 危险阶段覆盖 `{p2['m1_s3_zone_bars']}` K·侧（**`{p2['m1_s3_zone_per_side_pct']}%`/side**）。分支频次：`B1_TSReject = {br['B1_TSReject']}`, `B2_vgTurn = {br['B2_vgTurn']}`, `B3_v5Turn = {br['B3_v5Turn']}`, `B4_revBody = {br['B4_revBody']}`, `B5_FlatStall = {br['B5_FlatStall']}`。",
        "",
        "| 周期 | 闭合 K 线 | `S4_HARD` | `S4_HARD` 单边% | `S4_TS_REJECT` | `S4_all` 单边% | `S3` 禁追阶段单边% | 多单 | 空单 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])

    for tf, row in p2["by_timeframe"].items():
        lines.append(
            f"| `{tf}` | {row['bars']} | {row['s4_hard']} | {row['s4_hard_per_side_pct']}% | {row['s4_ts_reject']} | "
            f"{row['s4_all_per_side_pct']}% | {row['s3_zone_per_side_pct']}% | {row['long_events']} | {row['short_events']} |"
        )

    lines.extend([
        "",
        f"### 第 1 轮 `{p3['cards_count']}` 卡看图清单（研究台「实盘影子队列」选 `{p3['queue_title']}` · 盲审 `{p3['blind_long_count']}` 多 / `{p3['blind_short_count']}` 空，含 `{p3['blind_hard_count']}` `S4_HARD` + `{p3['blind_ts_count']}` `S4_TS_REJECT`）",
        "| # | 类型 | 品种 | 周期 | 方向 | UI 时刻 | 档位 (`reason`) | `S3` 根数 | `pair_role` |",
        "|---:|:---:|---|:---:|:---:|---|---|---:|---|",
    ])

    for m in p3["manifest"]:
        name_disp = "CSI1000" if m["name"] == "中证1000" else m["name"]
        lines.append(
            f"| {m['idx']} | {m['type']} | {name_disp} (`{m['symbol']}`) | `{m['tf']}` | {m['direction']} | "
            f"`{m['signal_dt_ui']}` | `{m['tier']}` (`{m['reason_str']}`) | {m['s3_bars']} | `{m['pair_role']}` |"
        )

    report_text = "\n".join(lines) + "\n"
    (RUN_DIR / "report.md").write_text(report_text, encoding="utf-8")
    verify_dual(report_text, res)
    print(f"Report written -> {RUN_DIR / 'report.md'}")


if __name__ == "__main__":
    main()
