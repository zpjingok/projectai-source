# Run 137 探索计划：`Pool 1 v3` 跳空穿透与 `B3A` 次高谷解锁修复及 `S-0526~S-0528` 消融回测

- **日期 / 执行者**：`2026-11-18` · `antigravity`（探索轮 `explore` · `D-68` 零新增硬编码常数 · 钉死截点 `2026-11-17 08:00:00`, `CUTOFF_TS = 1794873600`）
- **问题来源**：`STR-V2-0012/S-0526`（`br 15m` 空，早盘跳空低开穿过 `MA5` 致 `pierced_anc=3 < 4`，滞后至 `J+2` 才发 `B2A`）、`STR-V2-0012/S-0527`（`br 5m` 空，`J-3` 提前发 `B3A` 并被 `sh_fired=True` 锁死，漏掉 `J=0` 刺穿 `MA20` 假突破后倒锤收低）与 `STR-V2-0012/S-0528`（`sn 10m` 空，`J=0` `Pool 1 v2` 精确命中 `B2A`，但现役 `#17 NR-P1_B3B_LC6` 仅收 `B3B`）。
- **单变量消融设计（固定离场 `X-CH3_StepBE` 与 `D-65` 独立账户口径：`100万` 资金 / `0.5% = 5,000` RMB / 策略内单品种 `K=1`）**：
  1. `V0_Pool_v2`：Run 135 基线（`fix_gap_pierce=False, fix_b3a_subvalley=False`）。
  2. `V1_FixA_GapPierce`：仅开启跳空穿透（将 `pierced_anc / pierced_in` 下沿从 `lj` 扩至包含跳空缺口 `min(lj, float(c[j-1]))`）。
  3. `V2_FixB_B3ASubValley`：仅开启 `B3A` 次高谷解锁（在 `sh_active` 内当 `sh_fired` 后价格创出更深回调极值 `lj < sh_low` 时重置 `sh_fired = False`）。
  4. `V3_Pool_v3_AB`：两项零常数修复联合开启（`fix_gap_pierce=True, fix_b3a_subvalley=True`）。
- **分支与周期扩展对决（`LowCost6` 候选对比）**：
  - `NR-P1_B3B_LC6`（`3m/5m/10m` 仅 `B3B Youth`） vs `NR-P1v3_B3B_LC6` vs `NR-P1v3_B3AB_LC6`（`B3A+B3B Youth`） vs `NR-P1v3_AllYouth_LC6`（`B1+B2A+B2B+B3A+B3B Youth`，对比无/有 `W25 <= 2.5 ATR`）在 `3m/5m/10m` 与 `3m/5m/10m/15m` 上的 `D-57` 与 `2t` 表现。
- **范围**：全天勤 `15` 主连 × `10` 周期（`3m..2d`）。

## 跑前预登记预测（P0 ~ P2）与失败标准
1. **`P0`（因果、对称与样本校验）**：`V3_Pool_v3_AB` 在三池 `150` 点随机截断差 `= 0`、镜像对称差 `= 0`；原 `14` 个非期权正样本 `14/14` + 新 `3` 个正样本 `S-0526 / S-0527 / S-0528` `3/3`（合 `17/17` 全命中，且 `S-0526~S-0528` 在 **`J=0`** 零偏移命中），破 `MA35` 反例 `S-0520` 拒绝 `= True`；统计 `STR-V2-0012` 全库有效入场样本（含新增 3 样本）召回变化。
2. **`P1`（修复无退化检验）**：`V3_Pool_v3_AB` 在 `P1|All_TFs`、`P1|Mid_15m_60m`、`P1|LowCost6_Small` 上的 `D-57` 年化与 `等15%DD` 年化不低于 `V0_Pool_v2` 的 `-1.0%` 噪声带；若任一组显著退化超过 `-1.0%`，说明跳空穿透或次谷解锁放进了过量噪声，则保留 `Pool 1 v2` 不升级现役。
3. **`P2`（分支/周期扩展对决）**：量化评估 `NR-P1v3_B3AB_LC6` 与 `NR-P1v3_AllYouth_LC6`（及 `3m~15m`）相对现役 `#17 NR-P1_B3B_LC6` 的净增效或回撤代价，输出客观结论供 ZPJ 决定是否增设新影子槽位。
4. **失败标准**：若任何因果截断差 `!= 0`、镜像对称差 `!= 0`、`pos_hits != 17` 或 `s0520_rejected != True` 则判定 `P0 FAIL` 并立即终止。
