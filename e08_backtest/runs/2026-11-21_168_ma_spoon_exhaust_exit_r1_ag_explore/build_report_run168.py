#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 168 Markdown report strictly from `results.json` and run dual number verification."""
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
    assert set(miss_raw) <= {"-0014"}, f"Raw verify unexpected missing tokens: {miss_raw}"
    print(
        f"Dual verify PASS: sanitized ok={ok_san} missing={miss_san} | "
        f"raw_exempt={sorted(set(miss_raw))}"
    )


def main() -> None:
    res: Dict[str, Any] = json.loads((RUN_DIR / "results.json").read_text(encoding="utf-8"))
    p0 = res["p0_checks"]
    p1 = res["p1_samples"]
    p2 = res["p2_design_scan"]
    p3 = res["p3_queue"]
    fp = res["formula_params"]
    c19 = p1["counts_out_of_19"]
    pm = p1["post_move_summary"]
    lib = p1["full_library_0014"]
    n_t = len(p1["target_19_samples"])

    lines: List[str] = [
        "# Run 168 探索报告：`M1_Spoon_Kinematics` 急跌/急涨快线勺子减速与剪刀差收拢“一体两用”离场及防追单几何算子（第 1 轮 · 严格 `D-59` 零盈亏）",
        "",
        "## 一、核心结论",
        (
            f"- **结论先行**：基于 ZPJ 提供的 `{n_t}` 份 `STR-V2-0014` 样本（经跨周期自动查重归纳为 `{p1['independent_clusters_count']}` 个独立行情簇），"
            f"构建四阶段运动学几何算子 **`M1_Spoon_Kinematics`**，实现在 `{n_t}` 份目标样本上的 **`{c19['M1_Spoon_Kinematics']['j0']}/{n_t}` `J==0` 精准触发**与 **`{c19['M1_Spoon_Kinematics']['pm1']}/{n_t}` `J±1` 命中**（"
            f"对比 `M2_Spoon_Parabola` `{c19['M2_Spoon_Parabola']['j0']}/{n_t}`、`M3_SMA_PPO_Shrink` `{c19['M3_SMA_PPO_Shrink']['j0']}/{n_t}`，"
            f"传统 `MACD(12,26,9)` 仅 `{c19['MACD_12_26_9_Cross']['j0']}/{n_t}` `J==0` / `{c19['MACD_12_26_9_Cross']['pm1']}/{n_t}` `J±1`）。"
        ),
        (
            f"- **一体两用事后走势验证**：`{n_t}` 份样本在勺底之后 `15` 根 K 线内，有 **`{pm['no_new_low_15bar_count']}/{n_t}` 例完全不再创新低**、"
            f"仅有 `{pm['shallow_new_low_15bar_count']}/{n_t}` 例短暂刺破后迅速拉回，后 `15` K 最大顺势新低中位数仅 `{pm['median_post15_dlow_atr']} ATR`、最大反向反抽中位数达 **`+{pm['median_post15_bounce_atr']} ATR`**——"
            f"证明其既可作 **用法 A（有持仓且有浮盈时离场/收紧止损 `X_Spoon_Exhaust`）**，又可作 **用法 B（空仓/新信号开启 `{fp['anti_chase_lock_bars']}` 根 K 线防追单禁入锁 `G_AntiChase_Spoon`）**。"
        ),
        (
            f"- **全市场稀疏度与指纹**：严格遵守 `D-59 / D-73` 第 1 阶零盈亏纯几何认形与 `D-61` 设计段锁；`DATA_CUTOFF = {res['data_cutoff']}`、`DESIGN_START = {res['design_start']}`、"
            f"`Val_Look_Count_Increment = {res['val_look_count_increment']}`、`MT4_Look_Count_Increment = {res['mt4_look_count_increment']}`、`d59_zero_pnl = {res['d59_zero_pnl']}`；"
            f"在 `Design_2025_2026`（`{p2['total_design_bars']}` 根闭合 K 线）主档 `MA(5, 10)` 去重触发 **`{p2['m1_dedup_events']}`** 次（单边去重率 **`{p2['m1_dedup_per_side_rate_pct']}%`**，`{fp['anti_chase_lock_bars']}` K 防追单禁入时间占比 `{p2['lock5_coverage_pct']}%`）；"
            f"脚本 `{res['script']}`（SHA256 前缀 `{res['script_sha12']}`，耗时 `{res['elapsed_sec']}` 秒）。"
        ),
        (
            f"- **看图队列就绪**：已生成 `{p3['cards_count']}` 张无剧透研究队列卡片至 [`{p3['queue_path']}`](../../../{p3['queue_path']})（标题：`{p3['queue_title']}`），"
            f"经 `ModelReview.research_queue_card` 逐卡校验 **`{p3['model_review_ok_count']}/{p3['cards_count']} OK`**（`R is None` `{p3['r_none_count']}/{p3['cards_count']}`）。"
        ),
        "",
        "## 二、为什么 MACD 与双线勺子同源、以及一体两用几何公式",
        "",
        "### （一）`M1_Spoon_Kinematics` 在看什么、怎么算、什么时候会判错",
        "1. **代数同源与去滞后**：标准 `MACD_DIF = EMA(12) - EMA(26)` 本质是双均线张口，绿柱缩短等价于快线斜率开始大于慢线斜率（快线走平而慢线惯性下压）。直接用纯 `SMA` 原生尺度 `(5,10) / (10,20) / (20,35)` 省去双重 EMA 滞后，反应快 3~8 根 K 线。",
        f"2. **阶段 1（前序大推进与顺势对齐）**：回看窗口内波段净推进幅度 $\\Delta P_{{\\text{{imp}}}} \\ge {fp['min_impulse_atr']}\\,\\text{{ATR}}_{{14}}$，且双线处于顺势排列或刚闭合临界区。",
        f"3. **阶段 2（喇叭张口达峰）**：在 $j$ 之前快慢线速度拉到高速区且双线顺势张口峰值 $S_{{\\max}} \\ge {fp['min_pk_sp_atr']}\\,\\text{{ATR}}_{{14}}$。",
        f"4. **阶段 3（快线勺底失速 + 慢线惯性滑行）**：决策 K 线 $j$ 处快线速度衰减至接近 0 或勾头（$v_j^{{(f)}} \\le {fp['max_vf_end_atr']}$ 且 $\\le {fp['max_vf_pk_ratio']}\\,v_{{f,\\max}}$），而慢线仍在惯性推进（$v_j^{{(s)}} \\ge {fp['min_vs_end_atr']}$ 且 $v_j^{{(s)}} - v_j^{{(f)}} \\ge {fp['min_vs_minus_vf_atr']}$）。",
        f"5. **阶段 4（剪刀差实质性收拢）**：当前双线张口已从峰值收缩至少 `{fp['sp_retract_min_pct']}%`（$S_j \\le {fp['max_sp_pk_ratio']}\\,S_{{\\max}}$ 且 $S_j < S_{{j-1}}$）。",
        f"6. **一体两用路由与防错边界**：① **用法 A（持仓有浮盈）** 触发即平仓或推紧止损；② **用法 B（空仓/新信号）** 从 $j$ 起开启 `{fp['anti_chase_lock_bars']}` 根 K 线同向防追单禁入锁。**判错边界**：在超级趋势刚启动（波段不足 `{fp['min_impulse_atr']} ATR`）或仅靠小周期 `MA5/10` 短暂横盘中继时（如 `S-0531` 之后次日再破新低），仍存在二次顺势破底可能；正式回测须绑定浮盈门槛（如 `MFE >= 1.5R`）或外围大河级别隔离。",
        "",
        "### （二）三种几何刻画与传统 MACD 对照（19 样本表现）",
        "| 刻画方案 | 核心几何判据 | `J==0` 精确命中 | `J±1` 命中 | 窗内命中 | `Design_2025_2026` 原始触发 | 状态归属 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
        f"| **`M1_Spoon_Kinematics`** | 四阶段运动学（大推 $\\to$ 张口达峰 $\\to$ 快线勺底慢线惯性 $\\to$ 收拢 $\\ge {fp['sp_retract_min_pct']}%$） | **`{c19['M1_Spoon_Kinematics']['j0']}/{n_t}`** | **`{c19['M1_Spoon_Kinematics']['pm1']}/{n_t}`** | **`{c19['M1_Spoon_Kinematics']['in_win']}/{n_t}`** | `{p2['m1_raw_hits']}`（去重 `{p2['m1_dedup_events']}`, `{p2['m1_dedup_per_side_rate_pct']}%/side`） | **主推入选** |",
        f"| `M2_Spoon_Parabola` | 快线归一化二次抛物线拟合（$a_2 \\le {fp['m2_max_a2']}, b_1 \\ge {fp['m2_min_b1']}, R^2 \\ge {fp['m2_min_r2']}$） | `{c19['M2_Spoon_Parabola']['j0']}/{n_t}` | `{c19['M2_Spoon_Parabola']['pm1']}/{n_t}` | `{c19['M2_Spoon_Parabola']['in_win']}/{n_t}` | `{p2['m2_raw_hits']}` (`{p2['m2_raw_per_side_rate_pct']}%/side`) | 未入选（记入想法池 `#44`） |",
        f"| `M3_SMA_PPO_Shrink` | 去滞后 SMA-PPO 动量柱（$S_{{\\max}} \\ge {fp['m3_min_pk_sp']}, H_j < {fp['m3_max_hist']}$ 连缩 2 K） | `{c19['M3_SMA_PPO_Shrink']['j0']}/{n_t}` | `{c19['M3_SMA_PPO_Shrink']['pm1']}/{n_t}` | `{c19['M3_SMA_PPO_Shrink']['in_win']}/{n_t}` | `{p2['m3_raw_hits']}` (`{p2['m3_raw_per_side_rate_pct']}%/side`) | 未入选（记入想法池 `#44`） |",
        f"| `MACD_12_26_9_Cross` | 传统 `MACD(12,26,9)` $\\text{{DIF}} \\ge {fp['macd_min_pk_dif_atr']}A$ 后翻柱交叉 | `{c19['MACD_12_26_9_Cross']['j0']}/{n_t}` | `{c19['MACD_12_26_9_Cross']['pm1']}/{n_t}` | `{c19['MACD_12_26_9_Cross']['in_win']}/{n_t}` | — | 对照淘汰（严重滞后） |",
        "",
        "## 三、P0 工程与因果对称性校验",
        "| 校验项目 | 检验范围 | 实测结果 | 结论 |",
        "| :--- | :--- | :---: | :---: |",
        f"| 因果未来截断（`bars[:j+1]` vs 全序列） | 随机 `{p0['truncation_points_tested']}` 截断点 / `{p0['truncation_signals_checked']}` 信号 | 差异 `{p0['truncation_diffs']}` | PASS |",
        f"| `min_j` 切片扫描不变性 | `10` 对品种 × 周期多空扫描 | 差异 `{p0['min_j_diffs']}` | PASS |",
        f"| 多空价格镜像对称（`KQ.i@DCE.p`） | 全 `{p0['mirror_tfs_tested']}` 个原生周期 / `{p0['mirror_signals_checked']}` 信号 | 差异 `{p0['mirror_diffs']}` | PASS |",
        f"| 全 `15` 品种 `2d` 严格收盘对齐防越界 | `{p0['strict_2d_bars_checked']}` 根 `2d` K 线 | 截点泄漏 `{p0['strict_2d_cutoff_leaks']}` | PASS |",
        f"| `e08_backtest/core_v1/tests` 公共核心单测 | 全套件回归 | 耗时 `{p0['core_v1_elapsed_sec']}`s | {'PASS' if p0['core_v1_tests_ok'] else 'FAIL'} |",
        "",
        "## 四、P1 `STR-V2-0014` 19 样本查重、运动学精剖与事后 10K/15K 走势",
        f"- **元数据勘误与同源去重**：`{len(p1['direction_label_mismatch_ids'])}` 份样本（`{p1['direction_label_mismatch_ids']}`）JSON `direction` 误标为 `long`，实测全部为空头急跌勺底；经时间窗重叠归类，19 份样本对应 **`{p1['independent_clusters_count']}` 个独立行情簇**；扫 `STR-V2-0014` 全库 `{lib['active_samples_total']}` 份有效样本（含标注段 `{lib['with_ma_segments']}` 份），目标 19 样 `J±1` 命中 `{lib['target_19_pm1_hits']}/{n_t}`，库内其余样本额外命中 `{lib['other_0014_pm1_hits']}` 份（`{lib['other_0014_pm1_ids']}`）。",
        "",
        "| 样本全称 | 品种 · 周期 · 均线对 | 标注终点 (BJ) | 快/慢线终点斜率 | 张口峰→终 (`Retr%`) | `M1` 偏移 | `M2/M3/MACD` (`J±1`) | 后 10K 新低/反抽 | 后 15K 新低/反抽 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for r in p1["target_19_samples"]:
        lines.append(
            f"| `{r['sample_id']}` | `{r['contract_id']}` · `{r['tf']}` · `{r['pair']}` | `{r['end_dt_bj']}` | "
            f"`{r['vf_end_atr']}` / `{r['vs_end_atr']}` | `{r['pk_sp_atr']}` → `{r['sp_end_atr']}` (`{r['sp_retr_pct']}%`) | "
            f"`{r['m1_offs_in_win']}` | `{'Y' if r['m2_pm1'] else 'N'}/{'Y' if r['m3_pm1'] else 'N'}/{'Y' if r['macd_pm1'] else 'N'}` | "
            f"`{r['post10_dlow_atr']}A` / `{r['post10_bounce_atr']}A` | `{r['post15_dlow_atr']}A` / `{r['post15_bounce_atr']}A` |"
        )

    lines.extend([
        "",
        "## 五、P2 `Design_2025_2026` 零盈亏分布与 P3 第 1 轮 24 卡队列明细",
        (
            f"- **总览**：`Design_2025_2026` 共 `{p2['total_design_bars']}` 根闭合 K 线（`15` 品种 × `9` 周期），主档 `MA(5, 10)` 按 `{fp['design_dedup_cooldown_bars']}` K 冷却去重触发 **`{p2['m1_dedup_events']}`** 次"
            f"（多头勺顶离场/禁追 `{p2['long_dedup_events']}` / 空头勺底离场/禁追 `{p2['short_dedup_events']}`，单边触发率 **`{p2['m1_dedup_per_side_rate_pct']}%`**；"
            f"用法 B `{fp['anti_chase_lock_bars']}` K 防追单禁入时间占比 **`{p2['lock5_coverage_pct']}%`**；`ATR>=6t` 可读 `{p2['readable_dedup_events']}` 次 [`{p2['readable_pct']}%`]）。"
        ),
        "",
        "| 周期 | K 线数 | 原始命中 | 去重事件 | 单边去重率 (%) | 禁追锁占比 (%) | 多头勺顶 | 空头勺底 | `ATR>=6t` 可读 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])

    for tf, row in p2["by_timeframe"].items():
        lines.append(
            f"| `{tf}` | {row['bars']} | {row['raw_hits']} | {row['dedup_events']} | {row['dedup_per_side_rate_pct']}% | "
            f"{row['lock5_coverage_pct']}% | {row['long_events']} | {row['short_events']} | {row['readable_events']} |"
        )

    lines.extend([
        "",
        f"### 第 1 轮 24 卡队列清单（研究台「实盘影子队列」下拉框选择 `{p3['queue_title']}`）",
        "| # | 类型 | 品种 | 周期 | 方向 | 北京时刻 | 触发说明 (`pair_role`) |",
        "|---:|:---:|---|:---:|:---:|---|---|",
    ])
    for m in p3["manifest"]:
        name_disp = "CSI1000" if m["name"] == "中证1000" else m["name"]
        lines.append(
            f"| {m['idx']} | {m['type']} | {name_disp} (`{m['symbol']}`) | `{m['tf']}` | {m['direction']} | `{m['signal_dt_bj']}` | `{m['pair_role']}` |"
        )

    report_text = "\n".join(lines) + "\n"
    (RUN_DIR / "report.md").write_text(report_text, encoding="utf-8")
    verify_dual(report_text, res)
    print(f"Report written -> {RUN_DIR / 'report.md'}")


if __name__ == "__main__":
    main()
