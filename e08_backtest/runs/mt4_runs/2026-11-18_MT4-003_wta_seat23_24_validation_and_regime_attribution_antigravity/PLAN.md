# MT4-003 执行计划：`Run 152` 第 `#23 / #24` 席大趋势新策略（`WTA-E0_ZC3T_Slope` & `WTA-Onset_ZC3T_Slope`）在 MT4 昨天两窗口（`H3 + C1`, `2023~2024`）回测与归因验证

> 对应复核规范：[2026-11-18_mt4_001_review.md](../../../knowledge/2026-11-18_mt4_001_review.md) §3~§7 · [D-69 / D-70](../../../knowledge/DECISIONS.md) · [Run 152](../../2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/report.md)

## 一、弹匣硬件锁与评测范围
- **数据区间**：仅读取已开启的 **`H3 (2023-01-01 ~ 2024-06-30)`** 与 **`C1 (2024-07-01 ~ 2024-12-31)`**（SQLite 查询层硬阻断 `> 2024-12-31 23:59:59`，紧邻 `2023-01-01` 前保留最多 `600` 根作 `MA120/300/600` 暖机，禁止 `2023-01-01` 前发单）。
- **`Look_Count` 更新**：`H3 / C1` 由 `2 -> 3`；`H1 / H2 / C2 / C3 / C4 / C5` 保持 `0`（零接触）。
- **市场与周期**：`XAUUSD / OILUSD / USDCNH` × `5m, 15m, 30m, 60m, 240m, 1d`（其中 `USDCNH 1d` 历史不足 65 根跳空），含 `MTF_4TF (30m+60m+240m+1d)` 与 `All6TF (5m~1d)` 大周期优先 `K=1` 独立账户组合。
- **模拟与成本口径**：`1,000,000` 本金，`1R = 0.5% = 5,000`，同策略单品种 `K=1`（含已保本释放槽位），报 `Gross`、`Net_2t`（2 有效 tick）与 `Net_Harsh`（严苛点差 `0.35 / 0.050 / 0.00050`）。

## 二、物理门槛对齐（忠实复现 `#23/#24` + 与 `MT4-001/002` 同分母对比）
1. **`U_Gate2_2t`（主口径）**：忠实复用 `Run 152` `U_Gate2_LowFriction12` 全部数值参数（`ATR >= 8t, stop >= 12t, stop <= 2.5 ATR, act20 >= 85%`），成本占比 `cr_2t <= 12%` 按 MT4 主成本 `2 tick` 计算。
2. **`U_Gate2_Harsh`（严苛压力门槛）**：`cr_harsh <= 12%`（等价止损 `>= 28~29t`），检验在严苛点差下是否仍保正期望。
3. **`U_Gate0_14t`（同分母对照口径）**：沿用 `MT4-001/002` 统一底线（`<=30m stop >= 14t & stop <= 2.5 ATR`），直接与 `ZP_SubV_StepBE / NR_P1_B3B_StepBE / M_Fan_Onset / U3_Wave_Tiered` 同台对齐。

## 三、被测策略与单变量消融矩阵（+ 两层 20 种子同门控随机对照）
- **新策略双席主测**：
  1. `WTA_E0_ZC3T_Slope_U2`（`#23` 主推：`U_Gate2_2t` + `WT_A` + `E0_Base` + `~ZC_3Tier_Slope` + `StepBE`）
  2. `WTA_Onset_ZC3T_Slope_U2`（`#24` 起爆：`U_Gate2_2t` + `WT_A` + `Onset` + `~ZC_3Tier_Slope` + `StepBE`）
  3. `WTA_E0_ZC3T_Slope_U2H` / `WTA_Onset_ZC3T_Slope_U2H`（`U_Gate2_Harsh` 口径）
  4. `WTA_E0_ZC3T_Slope_G0` / `WTA_Onset_ZC3T_Slope_G0`（`U_Gate0_14t` 同分母口径）
- **核心单变量消融与离场对决**：
  5. `WTA_E0_NoZC_U2` / `WTA_Onset_NoZC_U2`（拿掉 `~ZC_3Tier_Slope`，专看 `ZC_3Tier_Slope` 拦掉的边际单盈亏）
  6. `WTA_E0_ZC3T_Slope_Wait3R` / `WTA_Onset_ZC3T_Slope_Wait3R`（`U_Gate2_2t` 下 `StepBE` vs `Wait3R [X-CH3]` 减各自同离场随机净协同）
  7. `Base_E0_NoWTA_G0` 与 `WTB_Only_E0_G0`（不加 `WT_A` 全量 vs 被 `WT_A` 拦掉的非大趋势边际池，量化 `WT_A` 的过滤贡献）
  8. **老策略参考基线（须与 `MT4-001/002 v2` 0 差对齐）**：`ZP_SubV_StepBE`、`ZP_SubV_Skip510`、`NR_P1_B3B_StepBE`、`M_Fan_Onset`、`U3_Wave_Tiered`。
- **两层同环境同离场 20 种子随机对照**：
  - `Rand_WTA_U2` / `Rand_WTA_U2_ZC3T` / `Rand_WTA_U2H` / `Rand_WTA_G0`（含与各策略逐格 `MatchN` 等笔数随机与 `8%` 标准池）：均与策略绑定一模一样的 `WT_A`、`ZC_3Tier_Slope` 和物理门槛；
  - `Rand_Base_G0`（`MT4-001/002` 原 `MA20>MA35` 门控）：拆出“环境层贡献（`Rand_WTA - Rand_Base`）”与“选点+三档骨架纯贡献（`Strat - Rand_WTA`）”。

## 四、跑前预测（`P1 ~ P4`）与检验指标
- `P1`（纯位置占比提升 & 砍段外失血）：加 `WT_A` 后 `BigTrend_Entry` 入场占比应明显高于 `ZP_SubV_StepBE`（`53.4%`）与 `NR_P1`（`50.7%`）；被 `WT_A` 拦掉的 `WTB_Only` 边际池在 `XAU_OIL` 上应远弱于 `WT_A`。
- `P2`（跑赢同 `WT_A` 同离场随机 & 双窗双正）：在 `XAU_OIL 30m~1d` 与 `MTF_4TF` 上，`#23` 和 `#24` 应对**同绑 `WT_A + U_Gate2` 的等笔数随机 `Rand_WTA_MatchN`** 取得正增量（`ΔAvgR > 0, ΔMatchSumR > 0`），且在 `H3` 与 `C1` 两段窗口及多/空两侧分别核验是否成立。
- `P3`（`#24 Onset` vs `#23 E0` & `ZC_3Tier_Slope` 边际净效果）：实测 `#24` 相对 `#23` 多入场的起爆边际单、以及 `ZC_3Tier_Slope` 在外盘拦掉的深/长坏回调边际单各自是正贡献还是负贡献。
- `P4`（`StepBE` vs `Wait3R` 减同离场随机净协同）：按 `Net_ΔΔAvg = (Strat_Wait3R - Rand_WTA_Wait3R) - (Strat_StepBE - Rand_WTA_StepBE)` 检验外盘更适合 `StepBE` 还是 `Wait3R`。
