# MT4-008 · 实验预登记方案（`D-75` 连续 K 线棒序 · 去除 `max_gap` 切段外盘 `H3 + C1` 单消融）

## 1. 弹匣锁与边界（严格遵循 `D-69`）
- **开启区间**：仅复用已开启窗口 **`H3 + C1`**（`2023-01-01 ~ 2024-12-31`，`H3` 与 `C1` `Look_Count` 同步由 `7 -> 8`；严格通过 `mt4_001.load_mt4_bars_locked(sym, tf)` 硬件只读截取 + 越界硬断言）。
- **硬锁封存区**：`H1`、`H2`、`C2`、`C3`、`C4`、`C5` 全程 `Look_Count = 0`，零接触。
- **代码边界**：严禁原地修改 Run 191 `scurve_dual_track_engine.py`、`MT4-001..007` 或 `live_monitor/`。

## 2. 单变量对照
- `Base`：Run 191 原版 `eng191.precompute_engine_context`（完全复现 `MT4-007` `results_mt4_007.json` 全 `21` 规格）。
- `Cont_NoMaxGap`：调用 Run 195 [`d75_continuous_bar_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore/d75_continuous_bar_engine.py)，仅把 `_compute_segment_lengths` 改为仅留 `dt <= 0` 保护、禁用自然时间 `max_gap` 切段。

## 3. 验收与输出要求
1. **P0 自检**：Vault 锁 `0` 越界；`30` 点右截断（覆盖 `XAUUSD 15m`、`OILUSD 30m` 及跨 `2024-06-28 -> 2024-07-11` `12.74` 天切点的 `USDCNH 15m`）`0` 差；`3` 序列 `-P` 价格镜像 `0` 差；`core_v1 17/17 OK`；`Base` 对账 `MT4-007/results_mt4_007.json` 全 `21` 规格 × `5` 池 × `4` 周期组 × `IndepTF / SharedK1` 零误差（`dN=0, max_r_diff=0.0000R`）。
2. **自然时间缺口清点与全表对比**：统计 `3×6` 全部 `18` 个单元 `dt > max_gap` 触发次数（预期仅 `USDCNH 15m` 1 处 `12.74` 天），对比 `Base` 与 `Cont_NoMaxGap` 在全部 `21` 规格上的 `n / Sum2t / Harsh / DD2t / Δ2t` 及逐笔 `Added / Dropped` 全明细。
