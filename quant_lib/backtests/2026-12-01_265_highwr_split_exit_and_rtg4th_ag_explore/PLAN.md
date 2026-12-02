# Run 265 实验方案（`PLAN.md` · 跑前定案 · `explore` · `D-72 / D-75 / D-78 / D-80 / D-81`）

## 1. 研究目标与硬约束
- **研究问题（ZPJ `A GO` 指令）**：在不修改任何已冻结状态/入场/离场模块（`EVO3_v2 / ICR_v2 / SCS_v2 / RTG_v1 / SAC2_v2 / TYV_v1 / WQP2_v2 / FMS_v1 / DualSpeed_v1,v2 / Cascade_v3` 全部零改动）与 `live_monitor/` 的前提下，检验三条正交优化假设在 high-win 单槽体系上的真实账户表现：
  1. **Axis A（分速离场路由 + 严格因果入场孤立单门控）**：将 `3m/5m` 留在 `X0_StepBE_Base`、`10m..1d` 配 `DS1`（或 `EVO3` 用 `FMS_H3` 纯棘轮），并严格检验**入场当根 `is_grand[j]`**（零事后前视）切分孤立单的真实盈亏；
  2. **Axis B（第 4 正交非重叠子模块 `RTG_v1` 独立体检）**：按 `D-72` 原子独立出表，检验冻结 [`rail_touch_goodk_v1.py`](../../../entries/midtrend_orbit_scurve/rail_touch_goodk_v1.py) 在现有 `ROUTED_v2` 之外（`|j - j_hw| > 4`）的 5 档无参护盾配置（`S0_F1_Raw`、`S1_F12_Raw`、`S2_F1_NoCoil`、`S3_F1_HWShield`、`S4_F1_GrandOrCascV3`），并在 `CZCE.SH 60m 11-27 14:00 (TRG-0027)` 做 Gate 1 样本核验；
  3. **Axis C（4 子策略正交组合账户增量）**：将胜出非重叠 `RTG_v1` 分别按 3 档预登记周期范围（`C1: Swing 60m..1d`、`C2: MidSwing 30m..1d`、`C3: All 8TF 3m..1d`）接入分速路由后的 high-win 系统，对照 `Per-TF K=1`、`Global K=1` 与 `100W Cap_FreeBE=8`（含 `D-81` `MAR_R`、`ExTop2_R`、15 品种中位数、`Blocked-Signal Shadow R`、`H1/H2` 双半与 20 种子同离场随机）。
- **数据截点与隔离**：严格 **`Design_2025_2026 ONLY`**（`_strict_close_ts ∈ [1735689600, 1796169600]`，半段切分 `SPLIT_2026_TS = 1767225600`），15 个天勤标准指数合约（全局剔除 `SHFE.au / SHFE.ag`，`D-81`），活跃 `8` 周期（`3m, 5m, 10m, 30m, 60m, 120m, 240m, 1d`，剔除 `15m`；`15m` 仅保留只读诊断不入总账）。**`Val_Look = 0, MT4_Look = 0`**。
- **成本口径**：同步报告 `1t / D57 / 2t` 三档真实成本，主裁决采用严格扣 `2t` 压力口径。

## 2. 跑前预登记假设与成败标准
- **`H_P1_SplitExit`（分速离场路由胜过全周期一刀切）**：
  - `A0_Base_X0` 与 `A1_Base_DS1` 精确对账 `Run 263/264`（`Per-TF K=1` 差 `<= 0.02R`）；
  - `A2_Split_3m5mX0_MidDS1` 在 `Per-TF K=1`、`Global K=1` 与 `Cap8` 上均高于 `A1_Base_DS1`，且 `Cap8 MAR_R` 高于 `A1_Base_DS1`、`Top5%` 肥尾留存较 `A1` 提升并达到 `>= 95.0%`。
- **`H_P2_CausalEntryGrand`（入场当根 `is_grand[j]` 切孤立单检验）**：
  - 仅当 `ROUTED_v2` 中入场当根 `is_grand[j] == False`（严格因果）的被拒单在 `H1` 与 `H2` **双半段均为负**（`< 0R`），且 `A4_CausalEntryGrand` 推升 `Cap8 MAR_R` 时判 `PASS`；若 `is_grand[j] == False` 实为正期望（说明早发单盘中成长为大轨），则如实判 `FAIL` 并否决入场硬切。
- **`H_P3_RTG_Standalone`（第 4 正交非重叠子模块 `RTG_v1` 独立有效性）**：
  - 至少一档护盾化非重叠 `RTG_v1`（`S2 / S3 / S4`）满足：① 命中 `CZCE.SH 60m 11-27 14:00 (TRG-0027)`；② 在 `Swing 60m..1d` 或 `All 8TF` 上 `H1 (2025)` 与 `H2 (2026)` 双半段净 `2t R > 0`；③ 跑赢 20 种子同离场随机（`z > 0`）。
- **`H_P4_RTG_Portfolio_Accretive`（接入 4 子策略正交路由后的真实账户增量）**：
  - 至少一档接入方案（`C1_Swing60_1d / C2_MidSwing / C3_All8TF`）相对无 `RTG` 分速基线（`A2` 或 `A0`）同时满足：`Cap8 Net_2t > Base`、`Cap8 MAR_R >= Base`、`ExTop2_R >= Base`、`MaxDD <= 1.10 * Base_DD`，且 `H1/H2` 双半段均为正。
