# Run 205 · `Val_Pre2025` 一次性闭卷验证方案（Route A 分流离场候选）

## 1. 治理口径、冻结版本与物理边界
- **正式闭卷验证**：**`Val_Look_Count_Increment = 1`（`0 -> 1`）**，**`MT4_Look = 0`**。
- **零改代码硬约束**：严禁修改任何策略/引擎/实盘代码，启动即强断言检验：
  - `quant_lib/entries/s_curve/v2_dual_track_engine.py` `sha12 == ab137549843c`
  - `quant_lib/exits/scurve_traj_river/v1.py` `sha12 == 76aefdd6065b`
  - `core_v1` 单元测试 `17/17 OK`
- **物理防泄漏时间屏障**：
  - `VAL_END_TS = 1735660799`（`2024-12-31 23:59:59+08:00`，即 `2025-01-01 00:00:00+08:00` 前 `1` 秒）。
  - 所有品种 × 周期在计算任何均线、ATR、入场、离场与随机采样前，均物理截断为 `_strict_close_ts(bar, tf) <= VAL_END_TS`，并逐笔断言 `max(exit_close_ts) <= VAL_END_TS`。
- **数据分段与透明覆盖说明**：
  - 硬盘 `2025-01-01` 前国内天勤主连覆盖：`5m = 0/15`、`10m = 0/15`、`15m = 3/15`（`>= 2024-07-15`，单列 `Sparse_15m`）、**`Core6TF = ("30m", "60m", "120m", "240m", "1d", "2d")` 为 `15/15` 全品种覆盖**（其中 `Intraday_30m_120m` 为 `30m~120m`，`Macro_240m_2d` 为 `240m~2d`）。
  - 时间子段拆分为 **`Val_Pre2023`**（`< 2023-01-01 00:00:00+08:00`）与 **`Val_2023_2024`**（`>= 2023-01-01 00:00:00+08:00`）。

## 2. 预注册检验对象（不挑参数、不临时改式）
入场统一锁定 `Run 196 V2`（`ab137549843c`）+ `U_Gate2 >= 14t`，公用基准尺为 `Wait3R_No48` & `StepBE_No48`：
1. **`Base`**：首次国内 `Val_Pre2025` 审计 `Run 196 V2` 原版底座本身。
2. **`E3_PeakRejectTight`**：预注册目标为 **`5/10/20 Track1_B4`**（Run 203 主候选）。
3. **`E4b_CR_SmallTF_CloseTP`**（附 `E4a_CR_SmallTF_Ratchet` 对照）：预注册目标为 **`5/10/20 Track2_b5` 小周期逆大河**；在 `Val_Pre2025` 因缺 `5m/10m`，仅检验 `30m`（`15/15`）+ `Sparse_15m`（`3/15`），且须严格证明 `60m~2d CR` **`0` 笔改动（`+0.00R`）**。
4. **`E2_StallKill`**：预注册目标为 **`10/20/35 Track1_B4`**（Run 203 主候选）。
5. **`Combo_Routed`**：在 `Combo_Base`（同事件 `2` 根窗口去重后）按各交易来源轨路由离场：
   - `5/10/20`：`Track1_B4 -> E3_PeakRejectTight`，`Track2_b5 -> E4b_CR_SmallTF_CloseTP`；
   - `10/20/35`：`Track1_B4 -> E2_StallKill`，`Track2_b5 -> Base`。

## 3. 预注册验收与裁定标准
- **对 `E3 (5/10/20 T1)` 与 `E2 (10/20/35 T1)`**：在 `Core6TF_All` 上 `N_affected >= 30`，`Wait3R` 与 `StepBE` 两基准尺 1 对 1 `ΔSum 2t > 0`、`drop1_delta_2t > 0`、`Top 5% >= 95%`，且流式 `IndepTF` / `SharedK1` 提升或维持 `Eq15%` / `MaxDD`。
- **对 `E4b (5/10/20 T2)`**：`60m~2d CR` 改动数严格 `= 0`；在 `30m`（`15/15`）上两基准尺 `ΔSum 2t > 0`、`drop1_delta_2t > 0`、`Top 5% >= 95%`（若 `30m N_affected < 30`，明确标 `PARTIAL_NO_5M_10M`，不硬吹完整通过）。
- **对 `Combo_Routed`**：在 `Core6TF_All` 的 `IndepTF` 与 `SharedK1` 上均跑赢 `Combo_Base`（净 R 或 `Eq15%` / `DD`），且不以单个子段（`Val_Pre2023` / `Val_2023_2024`）大幅失血为代价。
- **独立复验**：跑完由全新上下文独立 `self` 子代理完成 `Val_Pre2025` 代码/数据/数值/防泄漏复验后方可结案。
