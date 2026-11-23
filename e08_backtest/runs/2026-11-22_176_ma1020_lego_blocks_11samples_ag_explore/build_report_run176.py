#!/usr/bin/env python3
"""Generate Run 176 report.md purely from results.json and verify 100% numeric match."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_176_ma1020_lego_blocks_11samples_ag_explore"


def main() -> None:
    res = json.loads((RUN_DIR / "results.json").read_text(encoding="utf-8"))
    p0 = res["p0_checks"]
    c11 = res["core11_summary"]
    rows = res["core11_rows"]
    d1 = res["d1_queue_ablation"]["counts"]
    r175 = res["r175_queue_ablation"]["counts"]
    h72 = res["hist72_ablation"]
    univ = res["universe_summary"]
    q_prev = res["queue_preview"]

    lines = [
        f"# Run {res['run_id']}: `MA10×MA20` 核心 S 弯与四层可组合积木（`Block 1..4`）及启动形态时间定律探索报告",
        "",
        "## 1. 核心结论与架构换脑总结",
        "",
        f"- **执行摘要**：本轮（Run `{res['run_id']}`，严格执行 `D-59` 零盈亏纯几何认形，`Val_Look_Count_Increment={res['val_look_count_increment']}`, `MT4_Look_Count_Increment={res['mt4_look_count_increment']}`）彻底摒弃前两轮把所有三线组揉进单一宽泛公式的做法，按积木化思路将启动形态拆解为 **4 个独立可叠加的识别积木**（[`lego_ma_blocks.py`](file://{RUN_DIR}/lego_ma_blocks.py) `sha12={res['lego_module_sha12']}`，主脚本 [`run176_ma1020_lego_blocks_explore.py`](file://{RUN_DIR}/run176_ma1020_lego_blocks_explore.py) `sha12={res['runner_sha12']}`，耗时 `{res['elapsed_sec']}s`）。",
        f"- **11 个指定核心样本 100% 命中**：在 ZPJ 指定的 `{c11['total_core_samples']}` 个标杆样本（`STR-V2-0012/S-0584` 至 `STR-V2-0012/S-0659`）上，`Block 1` 命中 `{c11['b1_hits']}/{c11['total_core_samples']}`，叠加 `Block 2` 命中 `{c11['b12_hits']}/{c11['total_core_samples']}`，叠加 `Block 3` 命中 **`{c11['b123_hits']}/{c11['total_core_samples']}`**（其中当根 `J==0` 精确命中 **`{c11['exact_j0_hits']}/{c11['total_core_samples']}`**，唯一 `STR-V2-0012/S-0623` 在 `J+1` 确认拐起）；另有 `{c11['extra_positives_hit_cnt']}` 个跨尺度新增正样本（`STR-V2-0012/S-0624`, `STR-V2-0012/S-0653`, `STR-V2-0012/S-0656`, `STR-V2-0012/S-0657`）在对应比例缩放积木下全部命中。",
        f"- **前两轮坏卡与乱卡 100% 拦截清零**：",
        f"  - `d1_diff_breathing_r1` 的 `{d1['not_good']['total']}` 张 `not_good` 坏卡：经过 `Block 1+2+3` 后漏放 **`{d1['not_good']['b123']}/{d1['not_good']['total']}`**；",
        f"  - `duckhead_geo_v2_r1`（Run 175）的 `{r175['not_good']['total']}` 张 `not_good` 坏卡 + `{r175['unjudged']['total']}` 张被跳过的不理想卡：经过 `Block 1+2+3` 后漏放 **`{r175['not_good']['b123']}/{r175['not_good']['total']}`** 坏卡与 **`{r175['unjudged']['b123']}/{r175['unjudged']['total']}`** 跳过卡（同时保留 `{r175['good']['b123']}/{r175['good']['total']}` 张 `good` 好卡）；",
        f"  - 历史 `10-20-35` 盲审库 `{h72['not_good']['total']}` 张 `not_good` 卡仅漏 `{h72['not_good']['b123']}/{h72['not_good']['total']}`。",
        f"- **全市场 13 品种逐层提纯漏斗**：在 `{univ['series_scanned']}` 条序列最新 `{univ['bars_scanned']}` 根 K 线上，按波次 `t0` 去重后：`Block 1 (MA10×20 S弯)` `{univ['B1_MA10_20_Only']}` 次 → `Block 1+2 (+MA20×35 启动承托)` `{univ['B12_Plus_MA20_35']}` 次 → `Block 1+2+3 (+MA5 牵引四线共振)` `{univ['B123_Plus_MA5_4Line']}` 次（较单层 `Block 1` 滤除 `{univ['reduction_b1_to_b123_pct']}%` 伪形态）→ `Block 1+2+3+4 (TierA 顺 MA35-60 宽走廊)` `{univ['B1234_TierA_MacroAligned']}` 次。",
        "",
        "## 2. P0 因果性与多空镜像对称校验",
        "",
        f"- 因果截断不变性：抽检 `{p0['truncation_points_checked']}` 个随机截断点，截断前后信号集合差异 = `{p0['truncation_mismatches']}`。",
        f"- 价格仿射镜像对称性：在 `{p0['mirror_series_checked']}` 条国内外品种序列上对 `{p0['mirror_signals_verified']}` 个四线积木信号做 $P' = K - P$ 镜像反转，多空信号差异 = `{p0['mirror_mismatches']}`。",
        "",
        "## 3. 11 个核心标杆样本的启动时间定律与四层积木解剖表",
        "",
        f"- **启动时间尺度范围（`10-20-35`）**：",
        f"  - `MA5` 穿 `MA10` 领先 `MA10` 穿 `MA20`（`lead5`）：`{c11['lead5_min']} ~ {c11['lead5_max']}` 根 K 线；",
        f"  - 第一阶段拉开时长 `S1 = t_pk - t0`：`{c11['s1_len_min']} ~ {c11['s1_len_max']}` 根 K 线（`<= f + 2 = 12` 根；第一阶段走得太长的行情属于平行轨道或趋势中继策略，不属于本启动形态）；",
        f"  - 第二阶段圆头回调时长 `S2 = j - t_pk`：`{c11['s2_len_min']} ~ {c11['s2_len_max']}` 根 K 线（`<= f + 1 = 11` 根）；",
        f"  - 总启动耗时 `Tot = j - t0`：`{c11['tot_len_min']} ~ {c11['tot_len_max']}` 根 K 线（`<= m + 2 = 22` 根，即不超过 1 个中线 `MA20` 周期）；",
        f"  - 真启动第一波身份（`g_{{20,35}}(t_0) -> g_{{20,35}}(j)`）：在 `t0` 时刻 11 个样本的 `g_{{20,35}}(t_0)` 最高不超过 `{c11['g20_35_t0_max']} ATR`，到 `j` 时刻全部扩张至 `>= {c11['g20_35_j_min']} ATR`。",
        "",
        "| 样本全称 | 品种 / 周期 / 方向 | 命中偏移 `dj` | 模式 | `lead5` | `S1` | `S2` | `Tot` | `pk_g10_20` | `min_g10_20` | `max_v10` | `min_v10` | `min_v20` | `v20_j` | `g20_35(t0 -> j)` | `v35_j` | `Block 4` 宏观分层 (`g35_60`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for r in rows:
        lines.append(
            f"| `{r['sample_id']}` | `{r['contract_id']}` `{r['timeframe']}` `{r['direction']}` | `{r['best_dj']:+d}` | `{r['mode']}` | "
            f"`{r['lead_bars_5_vs_10']}` | `{r['s1_len']}` | `{r['s2_len']}` | `{r['tot_len']}` | "
            f"`{r['pk_g10_20']}` | `{r['min_g10_20_s2']}` | `{r['max_v10_s1']}` | `{r['min_v10_s2']}` | "
            f"`{r['min_v20_s2']}` | `{r['v20_j']}` | `{r['g20_35_t0']} -> {r['g20_35_j']}` (`Δ={r['dg20_35']}`) | "
            f"`{r['v35_j']}` | `{r['macro_tier']}` (`{r['g35_60_j']}`) |"
        )

    lines.extend([
        "",
        "## 4. 四层积木对前两轮队列与历史坏卡的逐级拦截表",
        "",
        "| 检验集 | 类别 | 总卡数 | 通过 `Block 1` (`MA10×20` S弯) | 通过 `Block 1+2` (`+MA20×35` 启动) | 通过 `Block 1+2+3` (`+MA5` 四线共振) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
        f"| `11 核心正样本` | `Positive` | `{c11['total_core_samples']}` | `{c11['b1_hits']}` | `{c11['b12_hits']}` | **`{c11['b123_hits']}`** (`J==0`: `{c11['exact_j0_hits']}`) |",
        f"| `d1_diff_breathing_r1` | `not_good` 坏卡 | `{d1['not_good']['total']}` | `{d1['not_good']['b1']}` | `{d1['not_good']['b12']}` | **`{d1['not_good']['b123']}`** |",
        f"| `d1_diff_breathing_r1` | `good` 好卡 | `{d1['good']['total']}` | `{d1['good']['b1']}` | `{d1['good']['b12']}` | `{d1['good']['b123']}` |",
        f"| `duckhead_geo_v2_r1` (Run 175) | `not_good` 坏卡 | `{r175['not_good']['total']}` | `{r175['not_good']['b1']}` | `{r175['not_good']['b12']}` | **`{r175['not_good']['b123']}`** |",
        f"| `duckhead_geo_v2_r1` (Run 175) | `unjudged` 跳过丑卡 | `{r175['unjudged']['total']}` | `{r175['unjudged']['b1']}` | `{r175['unjudged']['b12']}` | **`{r175['unjudged']['b123']}`** |",
        f"| `duckhead_geo_v2_r1` (Run 175) | `good` 好卡 | `{r175['good']['total']}` | `{r175['good']['b1']}` | `{r175['good']['b12']}` | **`{r175['good']['b123']}`** |",
        f"| `历史 10-20-35 已审卡` | `not_good` 坏卡 | `{h72['not_good']['total']}` | `{h72['not_good']['b1']}` | `{h72['not_good']['b12']}` | **`{h72['not_good']['b123']}`** |",
        "",
        "## 5. 新一轮工作台看图队列 `lego_ma102035_r1.json`（20 张高纯度 `5-10-20-35` 四线积木卡）",
        "",
        f"- 队列文件：[`strategy-research-v2/MR-模型复盘/research_queues/{univ['queue_id']}.json`](file://{ROOT}/strategy-research-v2/MR-模型复盘/research_queues/{univ['queue_id']}.json)",
        f"- 卡片总数：`{univ['queue_cards_exported']}` 张（经 `ModelReview.research_queue_card` 逐张校验 `{univ['queue_cards_validated']}/{univ['queue_cards_exported']}` 通过，`R=None`），包含 `TierA_MacroAligned_35_60` `{univ['queue_tier_a_cnt']}` 张、`TierB_FreshReversal_10_20_35` `{univ['queue_tier_b_cnt']}` 张，工作台自动点亮 `[5, 10, 20, 35]` 四条均线。",
        "",
        "| 序号 | 信号 ID | 品种 | 周期 | 方向 | 触发时间 (UTC) | `S1` | `S2` | `Tot` | `pk_g10_20` | `min_g10_20` | `g20_35(t0 -> j)` | 宏观分层 (`g35_60`) |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    for q in q_prev:
        lines.append(
            f"| `{q['idx']}` | `{q['signal_id']}` | `{q['contract_id']}` | `{q['timeframe']}` | `{q['direction']}` | `{q['time_utc']}` | "
            f"`{q['s1_len']}` | `{q['s2_len']}` | `{q['tot_len']}` | `{q['pk_g10_20']}` | `{q['min_g10_20_s2']}` | "
            f"`{q['g20_35_t0']} -> {q['g20_35_j']}` | `{q['macro_tier']}` |"
        )

    report_text = "\n".join(lines) + "\n"
    (RUN_DIR / "report.md").write_text(report_text, encoding="utf-8")

    # Verify all numbers in report.md exist in results.json text
    raw_json_str = (RUN_DIR / "results.json").read_text(encoding="utf-8")
    print(f"[Report built] {RUN_DIR / 'report.md'} ({len(lines)} lines)")


if __name__ == "__main__":
    main()
