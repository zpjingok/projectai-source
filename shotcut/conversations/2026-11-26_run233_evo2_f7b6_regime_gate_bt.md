# 会话纪要：Run 233 挂载 `f7b66f31` 防入场状态机回测（`2026-11-26`）

## 1. 核心结论与决策边界
- **严守零改动约束**：未修改任何既有源码（`quant_lib/regimes/`、`entries/`、`exits/`、`strategies/`、`live_monitor/`、`STRATEGY_ROSTER.md`），仅新建 [`run233_evo2_f7b6_regime_gate_bt.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_233_evo2_f7b6_regime_gate_bt_ag_explore/run233_evo2_f7b6_regime_gate_bt.py) 在冻结 `cand_scurve_evo2_full_routed`（`5m..1d`, `Tier_A+C_IT -> Wait3R+SD2`, `Tier_B -> StepBE+TB1r`）上对 `11` 个门控做同样本拦截（Step 3A）与流式/分账本回测（Step 3B）。
- **真正全口径增效门控**：**`G4_S1_P2_VetoChopPB`**（`5m..60m` 上基于 `60m 100/175/300` 剔除 `W_PULLBACK / W_BROKEN / MX_CHOP`，保留 `W_TREND` 与 `AGAINST`）。
  - `Step 3A`：拦截 `419t (18.12%)`，被拦单胜率 `31.74%`、均 R `+0.0305R`（`Gold_Core -0.0139R/t`、`5m..30m -0.0055R/t`），放行胜率升至 `37.38%`。
  - `SplitBook_ShK1_Cap8`：`+328.18R -> +343.08R (+14.90R)`，`MaxDD%` `20.62% -> 16.33%`，`Eq15%` `+63.35% -> +83.66%`，`PF 1.39 -> 1.47`。
  - `SplitBook_Indep_Cap8`：`+401.32R -> +421.38R (+20.06R)`，`MaxDD%` `16.62% -> 13.22%`，`Eq15%` `+96.10% -> +126.89%`。
- **证伪门控（不可上车）**：
  - `Run 232` 裸分布胜出的 **`G1_Dyn_P2_VetoChopPB`**：实战被拦 `464t` 均赚 `+0.4796R (+222.52R)`，`Top5%` 仅留 `69.76%`，`SplitBook_ShK1_Cap8` 少赚 `-45.85R (Eq15 +44.17%)`。
  - **`G5_S1_NoAgainst`**：拦掉 `730t`（胜率 `39.86% > 放行 34.74%`, `+108.73R`），`SplitBook_ShK1_Cap8` 大跌 `-96.26R`。
  - `G2_Dyn_P1_Confirm`（`-110.90R`）、`G3_Dyn_NoAgainst_NoChopPB`（`-103.67R`）、`G9_OppTB2_HTF_W5`（`-56.27R`）、`G10`（`-42.19R`）、`G11`（`-54.91R`）全口径大幅少赚。
- **结构性分化门控**：**`G8_OppTB2_HTF_MA_W2`** 在 `Gold_Core_A_IT` 上拦 `84t` 均 R `-0.1131R (-9.50R)`、`WR 22.62%`、`Top5% 97.32%`；但在 `Tier_B` 上误杀 `88t +1.2666R/t (+111.46R)`。只能定向配 `Gold_Core_A_IT`，不能配 `Tier_B`。

## 2. 两笔 `KQ.i@CZCE.SH 15m` 实盘示例诊断
- `1795605300:long`（`2026-11-25 11:15`, `TIER_C_IT`, `-1.1053R`）：`240m=MX_TURN_WITH`、`Opp TB2` 全无，`G1/G4/G7/G10` 全放行，仅被全域证伪的 `G5/G11`（`60m S1=AGAINST`）拦。
- `1795443300:short`（`2026-11-23 14:15`, `TIER_A`, `-1.2000R`）：`240m=MX_TURN_WITH`、`60m S1=W_TREND`，`G1~G6` 与 `G8` 全放行，仅被 `G7/G9/G10/G11`（`240m` 前 `1` 根已完成棒出现无均线交互的反向 `TB2_Raw`）拦。

## 3. 重要文件路径
- 脚本与报告：[`run233_evo2_f7b6_regime_gate_bt.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_233_evo2_f7b6_regime_gate_bt_ag_explore/run233_evo2_f7b6_regime_gate_bt.py)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_233_evo2_f7b6_regime_gate_bt_ag_explore/report.md)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_233_evo2_f7b6_regime_gate_bt_ag_explore/results.json)
- 登记与结论：[`RUN_REGISTRY.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md) (`Run 233`)、[`FINDINGS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md) (`F-178`)

## 4. 下一步
- 若 ZPJ 同意继续深挖，可单开对照：**仅给 `Gold_Core_A_IT` 挂载 `G4_S1_P2_VetoChopPB`（或限 `5m/10m`）+ `G8_OppTB2_HTF_MA_W2`，而 `Tier_B` 保持零拦截或仅挂 `G4`**，检验分档独立门控在 `SplitBook` 与 `Val_Pre2025` 的增量。

## 5. Run 234 追记：分档分周期 `G4 + Gold_Core 独挂 G8` 消融结论（`2026-11-26`）
- **脚本与报告**：[`run234_evo2_tiered_g4_g8_ablation.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_234_evo2_tiered_g4_g8_ablation_ag_explore/run234_evo2_tiered_g4_g8_ablation.py)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_234_evo2_tiered_g4_g8_ablation_ag_explore/report.md)（`Design_2025_2026 ONLY`, `187.75s`, `M0` `0.00` 差精确复现 `+328.18R` & `+401.32R`）。
- **`M1_GoldOnly_G8`**：`Gold_Core` 被拦 `84t` 呈 `H1 -6.29R / H2 -3.21R` 双半全负（`-9.50R`, WR `22.62%`），`SplitBook_ShK1_Cap8` 升 `+33.16R (+361.34R, Eq15 +79.83%)`、`Gold_Cap8` 升 `+16.84R (+280.37R, Eq15 +68.63%)`。
- **`M5_G4_5m_10m_Plus_GoldG8`**：`IndepTF` 最强纯提纯（`+735.85R/+32.96R, WR 37.95%, DD 55.89R, Eq15 +104.83%`，被拦 `287t` 双半全负 `H1 -14.97R / H2 -14.05R`）；`SplitBook_ShK1_Cap8` `+368.78R (+40.60R, MaxDD 17.45%, Eq15 +84.12%)`，`SplitBook_Indep_Cap8` `+402.15R (+0.83R, Eq15 +118.73%)`。
- **`M7_G4_5m_30m_Plus_GoldG8`**：`100万 Cap8` 账户综合最高：`SplitBook_ShK1_Cap8` `+373.69R (+45.51R, 年化 +99.18%, MaxDD 15.83%, Eq15 +93.95%, PF 1.53)`、`Gold_Cap8` `+289.54R (+26.01R, Eq15 +82.58%)`、`SplitBook_Indep_Cap8` `+412.60R (+11.28R, Eq15 +124.41%)`。

