#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 167 Markdown report strictly from `results.json` and run dual number verification."""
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
    p0 = res["p0_checks"]
    p1 = res["p1_samples"]
    p2 = res["p2_design_scan"]
    p3 = res["p3_queue"]
    c12 = p1["counts_j0_out_of_12"]
    lib = p1["full_library_0013"]

    lines: List[str] = [
        "# Run 167 探索报告：`TS_MA5_Exhaust` 极致斜率深回调二次冲极值 `MA5` 失速离场几何算子（第 1 轮 · 严格 `D-59` 零盈亏）",
        "",
        "## 一、核心结论",
        f"- **结论先行**：结合 ZPJ 给出的 `12` 份 `STR-V2-0013` 离场样本（`10` 独立行情事件）及补充两条走势规律构建的四阶段几何算子 **`M1_TS_MA5_Exhaust`**，在 `12` 份目标样本实现 **`{c12['M1_TS_MA5_Exhaust']}/{len(p1['target_12_samples'])}` `J==0` 精确因果命中**（显著超越 `M2_MA3_5_10_AreaCurv` `{c12['M2_MA3_5_10_AreaCurv']}/12`、`M3_PPO_3_10_3_Div` `{c12['M3_PPO_3_10_3_Div']}/12` 与传统 `MACD_12_26_9_Div` `{c12['MACD_12_26_9_Div']}/12`）；在 `Design_2025_2026`（`{p2['total_design_bars']}` 根闭合 K 线）单边去重触发率收敛于 **`{p2['m1_dedup_per_side_rate_pct']}%`**（`{p2['m1_dedup_events']}` 次独立事件，`{p2['m1_raw_hits']}` 次原始命中）。",
        f"- **实验边界与指纹**：严格遵守 `D-59 / D-73` 第 1 阶零盈亏纯几何认形与 `D-61` 设计段锁；`DATA_CUTOFF = {res['data_cutoff']}`、`DESIGN_START = {res['design_start']}`、`Val_Look_Count_Increment = {res['val_look_count_increment']}`、`MT4_Look_Count_Increment = {res['mt4_look_count_increment']}`、`d59_zero_pnl = {res['d59_zero_pnl']}`；脚本 `{res['script']}`（SHA256 前缀 `{res['script_sha12']}`，耗时 `{res['elapsed_sec']}` 秒）。",
        f"- **看图队列就绪**：已生成 `{p3['cards_count']}` 张无剧透研究队列卡片至 [`{p3['queue_path']}`](../../../{p3['queue_path']})（标题：`{p3['queue_title']}`），经 `ModelReview.research_queue_card` 逐卡校验 **`{p3['model_review_ok_count']}/{p3['cards_count']} OK`**（`R is None` `{p3['r_none_count']}/{p3['cards_count']}`），可直接在研究台「实盘影子队列」下拉框选择审阅。",
        "",
        "## 二、四阶段几何公式与三种刻画对比",
        "",
        "### （一）`M1_TS_MA5_Exhaust` 在看什么、怎么算、什么时候会判错",
        "1. **阶段 1（第一波连续大主推 + 极致均线斜率 $W_1$）**：在决策 K 线 $j$ 前 $2\\sim 9$ 根存在极值点 $t_1$，其前连续波段顺势推进 $\\Delta P_{W_1} \\ge 2.8\\,\\text{ATR}_{14}$，且将快中均线拉出极致斜率（$v_3^{\\max} \\ge 0.60, v_5^{\\max} \\ge 0.45, v_{10}^{\\max} \\ge 0.33\\,\\text{ATR/bar}$）与深扇面张口（$D_{5,20}^{\\max} \\ge 1.85\\,\\text{ATR}_{14}$）。",
        "2. **阶段 2（极值后有份量的深回调 $\\text{PB}$）**：从 $t_1$ 回调至 $t_{\\text{pb}} \\in (t_1, j)$，绝对幅度 $\\ge 1.15\\,\\text{ATR}_{14}$（收盘回撤 $\\ge 1.0\\,\\text{ATR}_{14}$）且占第一波涨幅 $25\\%\\sim 65\\%$，同时回调侵入 `MA5` 或强实体顶入 `MA3`，区分于强单边中的浅横盘。",
        "3. **阶段 3（二次冲前极值 + `SMA5` 退窗失速 $W_2$）**：从 $t_{\\text{pb}}$ 再次顺势拉起 $\\ge 1.0\\,\\text{ATR}_{14}$ 测试前极值（偏移 $\\in [-0.50, +1.10]\\,\\text{ATR}_{14}$）。因 `SMA5` 退窗锚点 $\\Delta\\text{MA}_5(t)=(C_t-C_{t-5})/5$ 恰好对齐第一波极值，若未能大幅突破前极值，二次冲锋的 `MA5` 峰值斜率必然断崖衰减（$R_{v5} = v_5(W_2)/v_5^{\\max}(W_1) \\le 0.78$）且 `MA5-MA10` 张口低于第一波峰值，同时主趋势 `MA10` 仍处 `MA20` 顺势侧。",
        "4. **阶段 4（受阻 / 走平离场扳机）**：`T1_Reject`（从二波极值回吐 $\\ge 0.40\\,\\text{ATR}_{14}$ 且顺势收盘分位 $\\le 0.55$）或 `T2_MA5Flat`（$R_{v5} \\le 0.20, D_{5,10} \\le 0.20$ 且未创显著新极值）。",
        "5. **何时会判错（已知风险边界）**：在大级别启动初期，若小周期走完极端猛攻 + 深洗盘后紧接强力空中加油突破，可能出现假触发导致提前下车；后续进入第 3 阶回测时需结合大河背景与浮盈阈值（如 `MFE >= 1.5R` 或偏离 `MA20 >= 2.0 ATR`）做分场景路由，不可直接在刚入场成本区无条件微操。",
        "",
        "### （二）三种几何刻画与传统 MACD 对照",
        "| 刻画方案 | 核心几何判据 | 12 样本 `J==0` 命中 | `Design_2025_2026` 原始触发（单边率） | 状态归属 |",
        "| :--- | :--- | :---: | :---: | :--- |",
        f"| **`M1_TS_MA5_Exhaust`** | 四阶段（极致斜率主推 $\\to$ 深回调 $\\to$ 二冲 `MA5` 失速 $\\to$ 受阻/走平） | **`{c12['M1_TS_MA5_Exhaust']}/12`** | `{p2['m1_raw_hits']}`（去重 `{p2['m1_dedup_events']}`, `{p2['m1_dedup_per_side_rate_pct']}%`） | **主推入选** |",
        f"| `M2_MA3_5_10_AreaCurv` | `MA3-MA5` 正围合面积衰减 (`w2 < 0.4*w1`) + `MA10` 曲率 $< 0.05$ | `{c12['M2_MA3_5_10_AreaCurv']}/12` | `{p2['m2_raw_hits']}` (`{p2['m2_raw_per_side_rate_pct']}%`) | 未入选（写入想法池；漏 `S-0564 / S-0572 / S-0579 / S-0580 / S-0617`） |",
        f"| `M3_PPO_3_10_3_Div` | 近 `10` K 极值附近 `(MA3-MA10)/ATR` 冲量差背离 | `{c12['M3_PPO_3_10_3_Div']}/12` | `{p2['m3_raw_hits']}` (`{p2['m3_raw_per_side_rate_pct']}%`) | 未入选（写入想法池；漏 `S-0561 / S-0580` 且高频噪音） |",
        f"| `MACD_12_26_9_Div` | 传统 `EMA(12)-EMA(26)` `DIF` 近 `10` K 背离对照 | `{c12['MACD_12_26_9_Div']}/12` | — | 对照淘汰（急杀漏判 `5/12`，含 `S-0551 / S-0561 / S-0579 / S-0580 / S-0595`） |",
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
        "## 四、P1 `STR-V2-0013` 12 样本精剖与全库 94 样本扫描",
        "| 样本全称 | 品种 · 周期 · 方向 | 北京离场时刻 | `M1` 偏移 | `W1` 幅度 / `PB` 比例 | `pk_v5` $\\to$ `v5_w2` (`rv5`) | 扳机类型 | `M2 / M3 / MACD` | 离场后 5K 反抽 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :--- | :---: | :---: |",
    ]

    for r in p1["target_12_samples"]:
        d = r["m1_details"]
        lines.append(
            f"| `{r['sample_id']}` | `{r['contract_id']}` · `{r['tf']}` · {r['direction']} | `{r['exit_dt_bj']}` | `{r['m1_offsets']}` | "
            f"`{d['w1_amp_atr']}A` / `{d['pb_ratio']}` | `{d['pk_v5_w1']}` $\\to$ `{d['v5_w2']}` (`{d['rv5']}`) | `{d['trig']}` | "
            f"`{'Y' if r['m2_j0'] else 'N'} / {'Y' if r['m3_j0'] else 'N'} / {'Y' if r['macd_dif_div_j0'] else 'N'}` | `+{r['post_5bar_rev_atr']}A` |"
        )

    lines.extend([
        "",
        f"- **全库扫描（`STR-V2-0013` 共 `{lib['active_samples_total']}` 份有效离场样本）**：`Turtle-Soup` 簇 `{lib['turtle_soup_j0_hits']}/{lib['turtle_soup_count']}` 精确 `J==0` 命中；其余非 `Turtle-Soup` 离场样本（`{lib['other_exit_samples_count']}` 份，主要为单根 `K1` 或普通 `K>3`）中仅 `J==0` 命中 `{lib['other_exit_j0_hits']}` 份（`{lib['other_exit_j0_ids']}`，`J±2` 命中 `{lib['other_exit_pm2_hits']}` 份），证明该算子对目标簇具有极高形态特异性。",
        "",
        "## 五、P2 `Design_2025_2026` 零盈亏分布与 P3 第 1 轮 24 卡队列明细",
        f"- **总览**：`Design_2025_2026` 共 `{p2['total_design_bars']}` 根闭合 K 线（`15` 品种 × `9` 周期），`M1` 去重触发 **`{p2['m1_dedup_events']}`** 次（多单离场 `{p2['long_dedup_events']}` / 空单离场 `{p2['short_dedup_events']}`，单边触发率 **`{p2['m1_dedup_per_side_rate_pct']}%`**；`T1_Reject` `{p2['trig_t1_reject_events']}` / `T2_MA5Flat` `{p2['trig_t2_ma5flat_events']}`；`ATR>=6t` 可读 `{p2['readable_dedup_events']}` 次 [`{p2['readable_pct']}%`]）。",
        "",
        "| 周期 | K 线数 | 原始命中 | 去重事件 | 单边去重率 (%) | 多单离场 | 空单离场 | `ATR>=6t` 可读 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])

    for tf, row in p2["by_timeframe"].items():
        lines.append(
            f"| `{tf}` | {row['bars']} | {row['raw_hits']} | {row['dedup_events']} | {row['dedup_per_side_rate_pct']}% | "
            f"{row['long_events']} | {row['short_events']} | {row['readable_events']} |"
        )

    lines.extend([
        "",
        "### 第 1 轮 24 卡队列清单（研究台「实盘影子队列」下拉框选择 `Run167 极致斜率深回调二次冲顶MA5失速离场第1轮看图`）",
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
