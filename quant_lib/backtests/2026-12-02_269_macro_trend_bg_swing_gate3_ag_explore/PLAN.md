# Run 269 实验方案：`macro_trend_bg_v1` 薄码聚合层波段（`60m..240m`）Gate 3 单变量消融（`explore`）

- **Run ID**：`269`
- **目录**：`quant_lib/backtests/2026-12-02_269_macro_trend_bg_swing_gate3_ag_explore`
- **阶段与边界**：`D-78` Gate 3 波段回测沙盒；严格 `Design_2025_2026 ONLY`（`2025-01-01 ~ 2026-12-01`，15 标准品种无金银 × 波段 `60m / 120m / 240m`，`Val_Look=0, MT4_Look=0`）；零改冻结模块与 `live_monitor/`；全口径报告 `Per-TF K=1`、`Global K=1`、`100W FreeBE Cap=8`（含 `1t / D57 / 2t`、最大回撤、`MAR_R`、`ExTop2`、品种中位数、拒单影子 R）。

## 1. 被测薄码聚合层
- `quant_lib/regimes/macro_trend_bg_fsm/macro_trend_bg_v1.py`：零魔数挂载 `macro_slow_arc_v1 (MSA_F3)`、`ma60120_bridge_v1`、`twin_ma_floor_fsm(50,60 / 120,168)`，输出 `tier ∈ {0, 1, 2}` 与分项 `flags`。

## 2. 双轴正交单变量消融
- **轴 A（入场 `WQP_v2` 豁免，离场固定 `X0_StepBE` 与 `X1_ORX6`）**：
  - `B0_Base`：冻结 `EVO3_v2_F3`（默认开启 `WQP_v2`）
  - `E1_Exempt_MSA_F3`：仅 `flag_msa_f3 == True` 时豁免 `WQP_v2`
  - `E2_Exempt_MacroTier12`：`macro_tier >= 1` 时豁免 `WQP_v2`
  - `E3_NoWQP_Ctrl`：无条件关闭 `WQP_v2` 对照
- **轴 B（离场动态路由，入场锁定 `B0_Base`，`Step 3A` 同单配对 + `Step 3B` 流式与 `Cap8`）**：
  - `X0_StepBE` / `X1_ORX6` / `X2_DS1`（三大单一离场基准）
  - `X3_MacroRoute_ORX6`：`macro_tier >= 1 -> X1_ORX6`，`macro_tier == 0 -> X0_StepBE`
  - `X4_MacroRoute_DS1`：`macro_tier >= 1 -> DS1`，`macro_tier == 0 -> X0_StepBE`

## 3. 预登记裁决标准
1. `H_G3_EXEMPT_MSA`：`E1_Exempt_MSA_F3` 相对 `B0_Base` 在 `Cap8` 与 `Per-TF K=1` 净 `2t R` 同升、新增单 `H1/H2` 双半段正且 `ExTop2` / `MAR_R` 不恶化。
2. `H_G3_EXEMPT_VS_NOWQP`：`E1` 或 `E2` 在 `Cap8` 净 `2t R` 或 `MAR_R` 优于无条件 `E3_NoWQP_Ctrl`。
3. `H_G3_EXIT_ROUTE`：在锁定 `B0_Base` 上，`X3` 或 `X4` 在 `Step 3A` 与 `Cap8` 同时跑赢单一 `X0_StepBE` 与 `X1_ORX6` 且肥尾留存 `Top5% >= 95%`。
