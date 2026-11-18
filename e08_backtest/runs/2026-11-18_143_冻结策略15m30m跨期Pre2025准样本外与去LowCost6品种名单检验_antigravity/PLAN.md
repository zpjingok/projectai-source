# Run 143 Plan（冻结策略 `15m / 30m` `Pre2025` 准样本外检验 & 去 `LowCost6` 硬编码品种名单检验）

## 1. 数据截点与事前约定
- **数据截点 (`CUTOFF_STR`)**：`2026-11-17 08:00:00`（与 Run 131 ~ Run 141 完全一致）。
- **准样本外分段（只看一次，记 `QuasiOOS_15m30m_Pre2025_Look_Count = 1`）**：
  - `Pre2025`：`< 2025-01-01 00:00:00`（原样冻结公式未曾参与优化过的历史区段）
  - `Design_2025_2026`：`>= 2025-01-01 00:00:00`（设计选型段对照）
  - `Full`：全可用历史；另单独报告 `11-09` 前向对照，仅作观察不作选型。
- **零改参数原则**：所有策略公式、门槛、止损倍比、离场参数均按冻结原版一字不改运行，不看结果回改参数。

## 2. Part 1：`15m / 30m` 跨期 `Pre2025` 准样本外检验
在 `15m`、`30m` 及 `15m+30m` 合并同分母（`K=1` per symbol，`1R = 0.5%`）上原样跑以下冻结策略（分别报 `All15` 与/或 `LowCost6`）：
1. **`PG_Gear_A2_Base`**（`inside_river_tangle + G1/G2 + W25 + >=14t + X-CH3_StepBE`）
2. **`PG_Gear_A2_Char1v1_R2`**（`A2 + Char1_v1 禁入 + R2_BufferReset + StepBE`）
3. **`PG_Gear_A2_Char1v2_R2`**（`A2 + PatchA 禁入 + R2_BufferReset + StepBE`）
4. **`NR_P1_B3B_Youth`**（`Base` 与 `X1d` 两版；`>=8t & cr_d57 <= 18%`；分别在 `LowCost6` 与 `All15_PhysGateOnly` 上测）
5. **`ZP_SubV_FirstResume`**（`Base` 与 `Skip510` 两版；`>=8t & cr_d57 <= 18%`；分别在 `LowCost6` 与 `All15_PhysGateOnly` 上测）

**判读与失败标准（事前定好）**：
- 若某策略在 `15m/30m` `Pre2025` 出现持续负收益（`D-57 < 0` 或 `2t < 0`）或显著塌陷（如 `NR-P1` 若在 `15m/30m Pre2025` 年化明显落后 `Des25-26` 且净期望 `< +0.05R/笔`），则在 [`STRATEGY_ROSTER.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_ROSTER.md) 中将其定性为 **「`2025-26` 行情依赖型」**，降低未来资金准入权重；反之若 `Pre2025` 同样稳健盈利（`PF >= 1.15` 且 `2t SumR > 0`），则支持跨期普适性。
- 同时严格检验 `Char1v2` vs `Char1v1` 在未参与定阈值的 `15m/30m Pre2025` 上是否满足 Run 142 准入第 2 条（等 15%DD 与扣 2t 净 R 不变差）。

## 3. Part 2：去 `LowCost6` 硬编码品种名单检验（`3m / 5m / 10m`）
对 `NR-P1_B3B`（`Base` 与 `X1d`）和 `ZP-5m10m`（`Base` 与 `Skip510`）对比三组品种过滤（因果 `>=8t & cr_d57 <= 18%` 物理成本门槛完全相同）：
- **`LowCost6`**：原 6 品种硬名单（`ni, sc, lc, sn, IM, br`）
- **`All15_PhysGateOnly`**：全 15 品种不设白名单，仅用实时物理门槛 `>=8t & cr_d57 <= 18%`
- **`Other9_PhysGateOnly`**：剔除 `LowCost6` 后的其余 9 品种独立子集（仅过 `>=8t & cr_d57 <= 18%` 者）

**失败标准**：若 `Other9_PhysGateOnly` 在达到物理成本门槛下仍大幅亏损或 `All15_PhysGateOnly` 显著退化，则说明超短盈利高度集中于 `LowCost6` 这 6 个历史强品种，不可宣称「仅靠 `cr_d57<=18%` 无品种挑拣即可外推」。

## 4. 因果与对称自检
- 15m/30m `ALL` 加载路径沿用 `core.load_bars + <= CUTOFF_TS` 与镜像 `r128/r135/r139/r141` 因果算子（另跑 30 点截断 + 多空镜像验证零差异）。
