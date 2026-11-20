# Run 158 (`explore`) 预登记研究方案：分周期防走老组合（小 `B2` + 大 `A2`）、`Swing8 + Wait3R` 独立线索与等风险分账本（`Split5050` vs `SharedK1`）消融回测

## 一、红线与数据边界（严格遵守 D-61 与 AGENTS.md）
1. **数据段与截点**：
   - 仅使用 **`Design_2025_2026`**（`entry_close_ts >= 2025-01-01T00:00:00+08:00`，预热用全历史），`DATA_CUTOFF = "2026-11-20T02:00:00+08:00"`。
   - **严禁触碰 `Val_Pre2025` 与 MT4**：`Val_Look_Count_Increment = 0`，`MT4_Look_Count_Increment = 0`。
   - 范围：全 `15` 个国内期货连续合约（`KQ.i@*`）× `9` 个周期（`5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d, 2d`），共 `614,436` 根闭合 K 线。
   - 重点复用严格收盘时间戳规则（含 `2d` 实际收盘边界 `close_ts = next_bar_open - 1` / 会话真实收盘，拦截 `2,901` 处朴素闭合前视误差）。
2. **文件与权限边界**：
   - 不修改任何旧 run 文件夹、`MT4_RUN_REGISTRY.md`、`live_monitor/` 与 `knowledge/STRATEGY_ROSTER.md`，不执行 `git commit`。
3. **验证红线**：
   - 报告内所有数字必须由脚本从 `results_run158.json` 自动生成，并通过 `core_v1.verify_report_numbers_in_json(report_text, d) == (True, [])`。

---

## 二、固定基线与 8 变体消融矩阵（零新魔数，全复用现成组件）
- **基础入场与大河**：`r154.scan_zc510_variants(..., resets=...)["ZC510_Curv_All"]` + `NonCR`（`r123.compute_river_state_ch != "counter_river_headwind"`）。
- **固定门控**：`r155._pass_g_14t_w25`（全周期 `stop_atr <= 2.5`，`5m..30m` 附加 `stop_ticks >= 14`）。
- **两套分周期防走老组件（Run 157 验证来源）**：
  - `Small B2`（仅小周期 `5m, 10m, 15m, 30m`）：`r134._ensure_ma50(ch)` + `r134.compute_pool1_state_series(ch, side)` 得 `p1_aged = hold_mask & (~youth_mask)`，剔除 `tf in SMALL_TFS_SET and p1_aged and wave_ord >= 2`；
  - `Big A2`（仅大周期 `60m, 120m, 240m, 1d, 2d`）：剔除 `tf not in SMALL_TFS_SET and river_state == "all_aligned_with_river" and wave_ord >= 2`。
- **`Swing8` 止损**：`r124.causal_swing_stop(ch, je, side, tick, atr_floor=0.5)`（`[je-8..je]` 极值外 1 tick，风险分母下限 `0.5 ATR`）。
- **两套固定离场（全部 8 变体双跑，单变量控制）**：`StepBE`（+1.4R->-0.35R, +2.0R->+max(0.15R,2t), >=3R 3ATR 吊灯, 48K 未达 2R 超时）与 `Wait3R`（取消 1.4R/2.0R 中途移损，保留 >=3R 3ATR 吊灯与 48K 超时）。

| 变体 ID | 所属分组 | 止损与门控 | 小周期 (`5m..30m`) 过滤 | 大周期 (`60m..2d`) 过滤 | 对标 / 检验目的 |
| --- | --- | --- | --- | --- | --- |
| `M01_Base_pb` | 2×2 组合矩阵 | `pb` + `pb_ok` | `NonCR`（全波次） | `NonCR`（全波次） | 基线，`0` 差对标 Run 155/157 |
| `M02_SmallB2_only_pb` | 2×2 组合矩阵 | `pb` + `pb_ok` | `NonCR + B2_Aged_OnlyW1` | `NonCR` | 单独小 `B2`，`0` 差对标 Run 157 |
| `M03_BigA2_only_pb` | 2×2 组合矩阵 | `pb` + `pb_ok` | `NonCR` | `NonCR + A2_Drop_WithRiver_W2Plus` | 单独大 `A2`，`0` 差对标 Run 157 |
| `M04_Split_SmallB2_BigA2_pb` | 2×2 组合主候选 | `pb` + `pb_ok` | `NonCR + B2_Aged_OnlyW1` | `NonCR + A2_Drop_WithRiver_W2Plus` | 小 `B2` + 大 `A2` 组合主候选 |
| `M05_Split_SmallB2_BigW1_pb` | 2×2 结构对照 | `pb` + `pb_ok` | `NonCR + B2_Aged_OnlyW1` | `NonCR + 仅 W1` | 检验大周期 `A2` 保留 `Tangle W2+` 是否优于盲砍全 `W2+` |
| `M06_Base_Swing8_Paired` | 止损配对对照 | `Swing8` + **`pb_ok`** | `NonCR` | `NonCR` | 与 `M01` 100% 同单交集，剥离纯止损几何变化 |
| `M07_Base_Swing8_OwnGate` | 止损独立对照 | `Swing8` + **`sw_ok`** | `NonCR` | `NonCR` | 对应 Run 156 `V04/V05` 独立门控，`+ sw_only/pb_only` 拆解 |
| `M08_Split_SmallB2_BigA2_Swing8_OwnGate` | 跨架构稳健性 | `Swing8` + **`sw_ok`** | `NonCR + B2_Aged_OnlyW1` | `NonCR + A2_Drop_WithRiver_W2Plus` | 检验 `Small B2 + Big A2` 迁移至 `Swing8 + Wait3R` 稳健性 |

---

## 三、四套账户/组合视角（含 `Split5050` 等风险双子账本 + 20 种子同口径随机对照）
1. `All9TF_SharedK1`：全 9 周期共享每品种 `K=1`（`1.0R = 0.5% = 5,000 RMB`，初始资金 `1,000,000 RMB`）。
2. `All9TF_Split5050`：默认等风险双子账本——`Small_5m_30m` 独立 `K=1` 按 `0.5R (0.25%)` 计账、`Big_60m_2d` 独立 `K=1` 按 `0.5R (0.25%)` 计账并按出场收盘时刻合并同一权益曲线；每品种最大并发未保本风险仍封顶 `0.5R + 0.5R = 1.0R = 0.5%`，与 `SharedK1` 严格等风险上限；20 种子随机池亦同步分小大独立 `K=1` 乘 `0.5` 合并。
3. `Small_5m_30m`：独立 `K=1`（`1.0R = 0.5%`）。
4. `Big_60m_2d`：独立 `K=1`（`1.0R = 0.5%`）。

---

## 四、预登记预测、消融归因与失败标准
1. **预登记预测**：
   - 预测 ①：`M04` 修正 `M02` 在 `All9TF_SharedK1` 上 `-2.37pp D-57 Eq15` 下滑，且在 `SharedK1` 与 `Split5050` 均优于 `M01`；
   - 预测 ②：`Split5050` 解除小大周期单槽互斥（释放被高频小周期挤占的大周期 `BigTrend`），需客观实测等权 `50/50` 的 `Eq15%` 与回撤是提升还是被大周期低频稀释；
   - 预测 ③：在 `Design_2025_2026` 查明 `Swing8 + Wait3R`（`M07` vs `M01`）是来自纯止损几何（`M06` 配对差）还是门控准入差异（`sw_only` vs `pb_only`）；
   - 预测 ④：`M08` 相对 `M07` 应保持与 `M04` 相对 `M01` 一致的正向增量方向。
2. **失败标准与验收阈值**：
   - 防走老规则（`M02..M05` 对 `M01`、`M08` 对 `M07`）：任一作用域下被砍集合净赚（`dropped_d57_sum_r > 0` 或 `dropped_2t_sum_r > 0`）或 `K1 Top5% 留存 < 80%` 均严格判 `FAIL`（并单列 `borderline_2t_neg_only` 标注如 `A2` `2t <= 0` 且 `D-57 > 0` 的边界情况）；`PASS` 另须 `ΔD-57_Eq15 > 0` 且相对同过滤随机 `Δ2t_AvgR > 0`；
   - `Swing8` 止损线索：若 `M06` 配对 `Swing8 - pb` 均差 `< 0` 且 `M07`（`StepBE` 与 `Wait3R`）在 `Design_2025_2026` `All9TF_SharedK1` 与 `Split5050` 均弱于 `M01`，判定 Run 156 `V05` 属历史窗口结构特征，不往全周期/小周期外推；
   - `Split5050` 架构：若 `Split5050` 在 `M01` 与 `M04` 上 `D-57 Eq15%` 与 `2t Eq15%` 均低于 `SharedK1`，如实判定等权 `50/50` 在当前收益密度结构下被大周期低频稀释，不强行保留。
3. **必检 P0 与基线复现**：
   - `2d` 严格闭合（`13,611` K 拦 `2,901` 误差，`0` 泄漏）、`30` 点因果截断 `0` 差（含 `causal_swing_stop`）、价格取反镜像 `0` 差（含 `causal_swing_stop` 与 `4` 套模拟 `0.00`）、`core_v1` `17/17` 通过；
   - 5 组 Run 155 / Run 157 基线 `0` 差复现。
