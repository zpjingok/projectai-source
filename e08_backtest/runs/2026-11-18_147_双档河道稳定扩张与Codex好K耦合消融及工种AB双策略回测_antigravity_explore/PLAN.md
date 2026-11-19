# Run 147 实验预登记方案（探索轮 · `PLAN.md`）

- **执行者 / 日期**：`antigravity` · `2026-11-18`
- **依据**：[`2026-11-18_sample_to_formula_review.md` §5](../../../knowledge/2026-11-18_sample_to_formula_review.md)、`D-61`、`D-65`、`D-68`、`D-70`
- **数据截点 (`CUTOFF`)**：`2026-11-17 08:00:00`（`CUTOFF_TS = 1794873600`），天勤全部 `15` 主连 × `8` 周期（`3m, 5m, 10m, 15m, 30m, 60m, 120m, 240m`），单策略内同品种 `K=1`，`100万` 账户 / `0.5% = 5,000` RMB / `1R`，双报 `D-57` 实测成本与 `2 tick` 口径，分段报告 `Full`、`Pre2025 (<2025-01-01)`、`Design_2025_2026` 与 `>=11-09` 观察前向。
- **用到的全部 `18` 份 `STR-V2-0012` 样本全称**：
  - `MA35-50/60` 簇（`15` 份）：`STR-V2-0012/S-0175, STR-V2-0012/S-0498, STR-V2-0012/S-0499, STR-V2-0012/S-0500, STR-V2-0012/S-0521, STR-V2-0012/S-0522, STR-V2-0012/S-0526, STR-V2-0012/S-0527, STR-V2-0012/S-0528, STR-V2-0012/S-0557, STR-V2-0012/S-0558, STR-V2-0012/S-0559, STR-V2-0012/S-0560, STR-V2-0012/S-0566, STR-V2-0012/S-0569`。
  - `MA20-35` 簇（`3` 份）：`STR-V2-0012/S-0532, STR-V2-0012/S-0571, STR-V2-0012/S-0573`。

---

## 一、实验结构与四模块单变量设计

1. **Module 0（自检与 18 样本公平富集识别）**：
   - `30` 点随机因果截断自检（`trunc_diffs == 0`）与正反镜像对称自检（`sym_diffs == 0`）。
   - 核对 18 份样本及全 `STR-V2-0012` 有效样本在原版 `ZP_SubV` / `Pool 1 v2`、升级版 `ZP_SubV_V4/V5` / 修复版 `Pool 1`、以及 `WorkType_A ∪ WorkType_B` 上的 `j±2` 命中率、同图 `±2` 窗背景覆盖率与公平富集倍数（`D1 / D2` 口径）。
2. **Module 1（底座一：`ZP_SubV` 单变量消融 + 受影响边际交易集拆解）**：
   - 底座：`ZP_V0_Base`（Run 133 `scan_zero_param_subvalley_resume`）。
   - 单变量消融项（固定 `StepBE` 离场）：
     - `ZP_V1_RiverExpand`：单变量加“双档载体河至少一档正在 5 根扩张”（`d5_g20_35 > 0 or (g35_60 > 0 and d5_g35_60 > 0)`）；
     - `ZP_V2_CodexF2`：单变量加 Codex 公式二（当根收盘越过当前回调谷内逆向 K 线开盘价 $c_j > o_{\text{counter}}$）；
     - `ZP_V3_AllowM10DipM20`：在慢河 `MA35-50-60` 顺排且 5 根扩张（$\Delta_5 g_{35,60} > 0$）且 `MA5 > MA35, C > MA35` 时，允许回调期间 `MA10 <= MA20`；
     - `ZP_V4_Expand_CodexF2`（`V1 + V2`）、`ZP_V5_All3`（`V1 + V2 + V3`）。
   - 单独拆出被 `V1` 删掉的 `Blocked_By_RiverExpand` 与被 `V2` 删掉的 `Blocked_By_CodexF2` 检验其净期望。
3. **Module 2（底座二：`NR-Pool 1` 死锁修复与 Codex F2 单变量消融）**：
   - 底座：`P1_V0_Base`（Run 135 `scan_pool_v2`）。
   - 单变量消融（按《补丁准入四条》单独拆出新增/删掉的边际交易集）：
     - `P1_Fix1_B1Reset`：`B1`（与 `B3A`）在创出更深回调极值 `lj < low` 且守住脊梁时重置 `fired = False`（对应 `S-0560 / S-0527`）；
     - `P1_Fix2_SpineRealign`：当 `not deep_active` 且均线重排 `aligned_ok` 且 `expand_5b` 时解除 `deep_broke_spine`（对应 `S-0557 / S-0566`）；
     - `P1_Fix3_StrictExpand5b`：将 `youth_spine = expand_5b or accel_dsp` 收紧为纯 `expand_5b`；
     - `P1_Fix4_CodexF2`：触发 K 叠加 Codex 公式二收复近 6 根逆向 K 开盘价；
     - `P1_Fix12`（`Fix1 + Fix2`）。
4. **Module 3（底座三 `U3_Wave_Tiered` / `P-G120_Tiered` 环境层消融 + 工种 A / 工种 B 双策略与写法 A/B 对决）**：
   - **底座三环境层消融**：给 `U3_Wave_Tiered`（`10m~60m`）和 `P-G120_Tiered`（`120m`）在 `Slot A` 仅加“双档河道 5 根扩张”，**同步加在 20 种子同离场随机对照上**，检验段外减亏与 Top 5% 肥尾保留率（要求 $\ge 85\%$）。
   - **工种 A（`WTA_BigTrend` · 大趋势捕手）**：
     - 环境门槛：$\text{MA}_{35} > \text{MA}_{60} > \text{MA}_{120}$ 且 $v_{35}, v_{60}, v_{120} > 0 \land \Delta_5 g_{35,60} > 0$（坐标均经 `side` 镜像）。
     - 触发：`ZP_V5` 或 `P1_Fix12` 触发；固定同一批入场对比 `Wait3R (X-CH3)` vs `StepBE` vs `FastClose_2R`。
   - **工种 B（`WTB_SWave_Sniper` · 非大趋势 S 波段狙击手）**：
     - 环境门槛：不满足工种 A 大趋势扩张，但局部 `MA20-35` 顺排且稳定扩张（$g_{20,35}>0, v_{20}>0, v_{35}>0, \Delta_5 g_{20,35}>0$）。
     - 严苛入场：`ZP_V4`（次谷 `sub_C` 紧止损 `<=2.5 ATR` + Codex 公式二 $c_j > o_{\text{counter}}$ + 穿 `MA5` 令 `MA5/10` 加速 + `body > adv_wick` 或 $W_{\text{收}}\le 0.25$）。
     - **固定同一批工种 B 入场，逐笔配对比较 5 种离场**：
       1. `Exit0_Wait3R`（宽吊灯对照）
       2. `Exit1_StepBE`（阶梯保本对照）
       3. `Exit2_FastClose2R`（`+1.4R/-0.35R`、`+2.0R` 净保本；曾达 `>=+2.0R` 后遇 `H-24` 危险 K 或 `MA3 < MA5` 次根开盘全平）
       4. **`Exit3_DynamicPromote`（写法 A · 持仓动态晋升工种 A）**：同上推保本；在曾达 `>=+2.0R` 后遇 `H-24` 危险 K 或 `MA3 < MA5` 准备离场的那一刻，检查当前已收盘 K 是否已演变成 `is_macro_big_trend == True`；若未晋升则全平，若已长成大趋势则**原地晋升为工种 A**，豁免本次早退、切换为 `3 ATR` 吊灯死拿！
       5. **`Exit4_ContFail`（写法 B · 二次延续失败全平 + 动态晋升）**：`+2.0R` 保本后首次 `MA3 < MA5` 不走（记 $H_1$），仅当二次冲高破不了 $H_1$ 且再破 `MA5`/危险 K（且未晋升大趋势）时平仓！
   - 合成测试 **工种 A + 工种 B 双策略组合**（`WTA_Wait3R + WTB_DynamicPromote`、`WTA_Wait3R + WTB_ContFail`），并按 `D-70` 在 `BigTrend_Entry / PureSWave_Entry / Chop_Entry` 三位置拆解每笔均 R 与相对同离场 20 种子随机增量。

---

## 二、跑前预测（P0 ~ P3）与失败标准

- **`P0`（代码与样本校验）**：截断 `30` 点差异 `= 0`、镜像对称差异 `= 0`；修复后 `Pool 1~2` 应能命中全部 `18/18`（或至少收复 `S-0560 / S-0557 / S-0566 / S-0573` 漏判）；`WorkType_A ∪ WorkType_B` 在保持紧止损与严格结构下于 `18` 样本上具有高于背景的公平富集倍数（`>= 2.5x`）。
- **`P1`（单变量边际交易校验）**：`ZP_SubV` 加 `+RiverExpand` 与 `+CodexF2` 所拦截的边际交易应显著劣于保留交易（若拦截边际净期望为正且大幅伤害账户 `等15%DD`，则诚实判该过滤器在全历史过紧，保留原底座或仅作工种 B 专用过滤）；`Pool 1` 两项死锁修复放进来的边际交易须不出现显著负期望（如 `Run 137 Fix A`）。
- **`P2`（工种 A vs 工种 B 离场分化与动态晋升）**：在工种 A（`MA35-60-120` 扩张）上，`Wait3R` 应明显胜过 `FastClose_2R`（不丢失大肥尾）；在工种 B（非大趋势起爆）上，若 `FastClose_2R` 虽降低回撤却因误杀起爆大单而低于 `StepBE`，则**写法 A（`DynamicPromote`）与写法 B（`ContFail`）应显著夺回肥尾保留率（`>= 85%`）并反超 `FastClose_2R`**。
- **失败标准**：任何截断或镜像差 `!= 0` 立即终止修错；任何单变量若造成跨期 `Pre2025` 与 `Design` 双降且肥尾保留 `< 80%`，如实淘汰该改动，不事后倒改标准。
