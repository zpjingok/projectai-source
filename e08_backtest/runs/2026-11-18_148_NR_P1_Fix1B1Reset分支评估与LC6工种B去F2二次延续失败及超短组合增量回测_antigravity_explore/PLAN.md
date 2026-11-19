# Run 148 实验预登记方案（探索轮 · `PLAN.md`）

- **执行者 / 日期**：`antigravity` · `2026-11-18`
- **依据**：Run 147 (`F-86`) 两项唯一保留跟进方向、`D-61`、`D-65`、`D-68`
- **数据截点 (`CUTOFF`)**：`2026-11-17 08:00:00`（`CUTOFF_TS = 1794873600`），国内天勤 `15` 主连 × `8` 周期（`3m, 5m, 10m, 15m, 30m, 60m, 120m, 240m`），单策略内同品种 `K=1`，`100万` 账户 / `0.5% = 5,000 RMB / 1R`，双报 `D-57` 实测成本与 `2 tick` 口径，分段报告 `Full`、`Pre2025`、`Design_2025_2026` 与 `>=11-09` 前向。

---

## 一、实验结构

### Part 1：`NR-Pool 1 Fix1_B1Reset` 升级评估与 `STR-V2-0012/S-0560` 漏判根因只读排查
1. **边际 `406` 笔新增单解剖**：按分支（`B1` vs `B3A`）与周期/域（`LC6 3m~10m`、`Mid 15m~60m`、`Big 120m~240m`）拆开 `Fix1_B1Reset` 新增非重合单子的笔数、`D-57 SumR`、`2t SumR`、`2t 均R`、胜率、跨期 `Pre2025/Design` 与 `>=11-09` 前向。
2. **受影响候选账户对照（`V0_Base` vs `Fix1_B1Reset`）**：
   - `NR_P1_B3B_LC6_3_10m`（现役 `#17` 对照，校验应为 `0` 差，因 `Fix1` 仅作用于 `B1/B3A`）；
   - `NR_P1_B3AB_LC6_3_10m`（`B3A+B3B`, `Youth`, `LC6 3/5/10m`, `<=2.5 ATR`）；
   - `NR_P1_B3AB_LC6_3_15m`（含 `15m` 兼报 `Pre2025` 与 `Design`）；
   - `NR_P1_B1_Mid15_60m_All15`（`B1` 单分支 `15m~60m`）；
   - `NR_P1_Youth_Mid15_60m_All15`（全 `Youth` 分支 `15m~60m`）；
   - `NR_P1_Youth_AllTFs_All15`（全 `Youth` 分支全周期）。
3. **`STR-V2-0012/S-0560` 只读状态转储**：打印 `S-0560`（`INE.sc 10m short`）`j-6..j+1` 上 `Pool 1` 状态变量（`deep_active`, `deep_broke_spine`, `deep_dsp_bent`, `deep_anc_bent`, `deep_fired_b1`, `deep_low`, `m3/m5/m10/m20/m35` 斜率），确认具体卡在哪一行代码（只定位不事后加单样本特例补丁）。

### Part 2：`LC6` 工种 B 去 `F2/WC25` 4×4 消融 + `ZP_V0` 上 `ContFail_Promo` 离场迁移 & 超短双主力组合增量
1. **2A：`WTB|LC6_3m_10m` 与 `WTB|LC6_5m_10m` 入场 × 离场 `4×4` 正交矩阵**（均在 `not macro_big` 且 `local_20_35` 扩张下 `ZP_SubV` 触发）：
   - 入场四档：`E0_NoF2_NoWC25`（全放开）、`E1_WithF2_NoWC25`（Run 147 基线）、`E2_NoF2_WithWC25`、`E3_WithF2_WithWC25`。
   - 同批入场配对四离场：`StepBE`、`FastClose2R`、`DynamicPromote`（写法 A）、`ContFail_Promo`（写法 B + 大趋势晋升）。
2. **2B：把 `ContFail_Promo` 直接迁到完整原版 `ZP-5m10m_LC6`（`#15`，`1,276` 笔）与 `ZP_Small3_10_LC6`（`1,692` 笔）上（`100%` 原入场不动）**：
   - 固定同一批 `ZP_V0_Base` 入场，逐笔配对比较 `StepBE`、`FastClose2R`、`DynamicPromote`、`ContFail_Pure`、`ContFail_Promo`，单报“离场发生改变的配对交易数及净 R 增量”和 `Top 5%` 肥尾保留率。
3. **2C：等风险（`1/N` 分摊 `1R = 0.5%`）超短组合增量与日收益相关性检验**：
   - 先算单个独立席位（`K=1`）日实现 PnL 相关系数 `corr` 与同品种×同周期×同方向时间重叠率；
   - 对比 7 个组合账户（均按席位内部 `K=1` 独立跑、日结算或平仓合并后等权 `1/N` 缩仓合成）：
     - `Port0_Active_2Seat_5m10m`：`0.5 * NR-P1_B3B_LC6 + 0.5 * ZP-5m10m_LC6(StepBE)`（现役双主力基准）
     - `Port1_ZP_CFPromo_5m10m`：`0.5 * NR-P1_B3B_LC6 + 0.5 * ZP-5m10m_LC6(ContFail_Promo)`
     - `Port2_Active_2Seat_3m10m`：`0.5 * NR-P1_B3B_LC6 + 0.5 * ZP-Small3_10_LC6(StepBE)`
     - `Port3_ZP_CFPromo_3m10m`：`0.5 * NR-P1_B3B_LC6 + 0.5 * ZP-Small3_10_LC6(ContFail_Promo)`
     - `Port4_NR_B3AB_Fix1_Plus_ZP_CFPromo`：`0.5 * NR-P1_B3AB_Fix1_LC6 + 0.5 * ZP-Small3_10_LC6(ContFail_Promo)`
     - `Port5_Active2_Plus_WTB_NoF2_3Seat`：`1/3 * NR-P1_B3B_LC6 + 1/3 * ZP-5m10m_LC6(StepBE) + 1/3 * WTB_E0_NoF2_LC6_3m_10m(ContFail_Promo)`
     - `Port6_Active2_Plus_ComboAB_NoF2`：`0.5 * NR-P1_B3B_LC6 + 0.5 * Combo_WTA_WTB_NoF2_LC6_3m_10m(ContFail_Promo)`

---

## 二、跑前预测（P1 ~ P3）与失败标准

- **`P1`（`Fix1_B1Reset` 升级筛选）**：`Fix1` 新增的 `406` 笔应在 `B1` 与 `B3A` 两分支均呈正期望（或明确暴露哪个分支受益）；在 `NR_P1_B3AB_LC6` / `NR_P1_B1_Mid` 上相比 `V0_Base` 应提升 `等15%DD` 与全期净 R 且肥尾保留 `>= 95%`；现役 `B3B_LC6` 差异严格为 `0`。
- **`P2`（工种 B 去 `F2/WC25` 实测）**：在 `WTB|LC6_3m_10m` 上去掉 `Codex F2` 与 `W收<=0.25`（`E0_NoF2_NoWC25`）应收回被 `F2` 拦掉的 `+21.7R` 好单，并让 `ContFail_Promo` 在保持 `FT >= 85%` 的前提下刷新 `WTB` 自身年化与 `等15%DD`。
- **`P3`（组合真实增量校验）**：若新席位/新离场（`ZP ContFail_Promo` 或 `WTB_E0_NoF2` 或 `NR_B3AB_Fix1`）能与 `#17 NR-P1_B3B_LC6` 形成真实组合增量，则对应等权组合的 **`等15%DD`、`D-57 年化` 与 `>=11-09` 前向均应优于现役基准 `Port0_Active_2Seat_5m10m`**；若加新席位反而摊薄 `等15%DD`（高相关导致 `1/N` 缩仓吃亏）或令肥尾保留 `< 85%`，如实判负，不强行添席位。
- **失败标准**：截断 / 对称自检误差 `!= 0` 立即停跑；任何改动若在等风险 `Port` 口径下同时降低 `等15%DD` 与前向 `>=11-09` 或致肥尾 `< 85%`，即刻在结论中淘汰该改动。
