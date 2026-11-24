# Run 195 · 实验预登记方案（`D-75` 连续 K 线棒序 · 去除 `max_gap` 自然时间切段国内消融）

## 1. 研究问题与对照设计
依据 [`knowledge/DECISIONS.md` `D-75`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/DECISIONS.md#L21-L24)，入场形态、均线与 ATR 计算严格按连续 K 线棒序（纯 OHLC）执行，禁用周末/节假日/自然时间切段。
现行 Run 191 `scurve_dual_track_engine.py`（第 251-270 行）仍残留 `max_gap = max(10 * 86400, tf_sec * 60)` 切段，在 `5m~240m` 遇到国内超过 10 天春节/国庆连休时强行重置 `seg_lens = 1`，使节后前 `20~35` 根均线变 `NaN`、ATR 重置。

- **单变量对照组（严禁原地改 Run 191 原文件）**：
  1. `Base`：Run 191 原版 `eng191.precompute_engine_context`（保留 `dt <= 0 or dt > max_gap` 切段）。
  2. `Cont_NoMaxGap`：[`d75_continuous_bar_engine.py`](./d75_continuous_bar_engine.py) 只读包装 Run 191，仅把 `_compute_segment_lengths` 替换为 `_compute_segment_lengths_continuous`（仅保留 `dt <= 0` 倒序保护，移除 `dt > max_gap`），下游所有几何与入场条件一字不改。

## 2. 数据边界与禁区
- **数据范围**：国内 `Design_2025_2026 ONLY`（`2025-01-01T00:00:00+08:00` 至 `2026-11-20T02:00:00+08:00`，分段 `2026-01-01T00:00:00+08:00`），`15` 品种 × `9` 周期（`Focus_5m_120m` + `Macro_240m_2d`）。
- **硬禁区**：**`Val_Look = 0`、`MT4_Look = 0`**；不动 `Run 171..194`、`scurve_dual_track_engine.py` 及 `live_monitor/`。

## 3. 验收与输出清单
1. **P0 硬审计**：`Base` 与 Run 191 零误差一致；`Cont_NoMaxGap` 覆盖春节长假边界的 `30` 点右截断（`24` 切点）`0` 差、`4` 序列仿射镜像 `0` 差、`core_v1 17/17 OK`、`Base` 回测 `dN=0, dR=0.0000R` vs `Run 191/results.json`。
2. **自然时间缺口全量清点**：列出 `t >= 2024-11-01` 期间全部触发 `dt > max_gap` 的 `(sym, tf, bar_idx, gap_days)`。
3. **标尺 1（零盈亏）**：`Gold6`、`All12`、`Named11` 及 `14` 历史盲审队列（`65 good / 47 bad`, 忽略 `163` 未标）变动核查。
4. **标尺 2（`5/10/20` · `10/20/35`, `Wait3R_No48` 主 / `StepBE_No48` 辅 + `U_Gate2`）**：全市场 `IndepTF K=1` & `SharedK1` 净收益/回撤对比 + 逐笔 `Added / Dropped` 全清单（含距最近 `max_gap` 切点棒距）。
