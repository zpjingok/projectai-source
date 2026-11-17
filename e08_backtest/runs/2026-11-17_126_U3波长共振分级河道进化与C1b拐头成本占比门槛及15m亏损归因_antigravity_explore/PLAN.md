# Run 126 跑前预登记方案（PLAN.md · 探索轮）

> 批准来源：ZPJ 2026-11-17 确认 Run 124 / Run 125 下一步进化双主线
> 研究性质：`explore` 探索轮（遵守 `AGENTS.md` 与 `D-65`，不动现役主干或影子账本配置）

## 1. 数据与口径
- **数据截点**：`CUTOFF_STR = "2026-11-17 08:00:00"`。
- **品种与周期**：天勤 `15` 主连品种 × `3m, 5m, 10m, 15m, 30m, 60m`，除单周期与 `All_3m_60m` 外，专列 `10m_30m_60m` 聚焦子集。
- **D-65 独立账户**：初始本金 `1,000,000` RMB · 单笔基准 `1R = 0.5% = 5,000` RMB · 同策略同流内 `K = 1` · 并列报 `Net_2t` 与 `Net_D57`。

## 2. 三条并进实验设计（Tracks A / B / C）

### Track A — `U3_WaveResonant` 叠加 `0.5/0.8/1.1/1.4x` 分级权重与 `MA168/300` 河道安全网
目标：保留 Run 125 `U3_WaveResonant`（`D-57 +28.05%/y, PF 1.18, 样本召回 63.8%`）的高收益，检验能否把最大回撤从 `57.1%` 压入 `25%~32%`：
1. `U3_Base_14t`：Run 125 原版（`3m..30m stop>=14t` + `X-CH3`）。
2. `U3_Only_Tier1` / `Tier2` / `Tier3` / `Tier4`：按 `MA30..120` 1~4 手分层单独拆看期望与回撤。
3. `U3_River`：`U3_Base_14t` + `not counter_river_headwind`（保留 `MA168/300` 一票否决安全网）。
4. `U3_Tiered_05_08_11_14`：`U3_Base_14t` + `1/2/3/4手 -> 0.5x/0.8x/1.1x/1.4x R`。
5. `U3_River_Tiered`：`U3_River` + `0.5x/0.8x/1.1x/1.4x R`。
6. `U3_River_Gate2to4`：`U3_River` + 至少 `2手`（需 `MA30/35` 配合）。
7. `U3_River_Gate3to4`：`U3_River` + 至少 `3手`（需 `+MA50/60` 配合）。
8. `U3_River_Gate3to4_Tiered`：`U3_River` + `tier=3 -> 1.0x`, `tier=4 -> 1.35x`。
9. `U3_River_Gate2to4_DX`：`U3_River_Gate2to4` 配 `DX_NoClock`（删除 48 根僵持超时）。
10. `Ctrl_SB1_River` & `Ctrl_GatedRand_U3_Med`（同 `U3` 背景门控随机 10 seeds）。

### Track B — `C1b`（只用 `MA10` 拐头 + 大河道 + `X-CH3/DX`）· `10m/30m/60m` 聚焦与“成本占比上限”替代固定 `14t`
1. `C1b_River_14t_XCH3` 与 `C1b_River_14t_DX`（全 6 周期 + `10m_30m_60m` 聚焦子集）。
2. **成本占比上限替代 `14t`（保留 `S-0468` `7.0t`）**：
   - 使用统一波动下限分母 $R_{S2} = \max(\text{stop\_dist}, 1.0\cdot\text{ATR}, \text{tick})$，实测成本占比 $c_{\text{ratio}} = \text{cost}_{D57} / R_{S2}$。
   - 在 `C1_StrictRiver`（含 `S-0468` `Trig_Cross` 触发）与 `C1b_River` 上单变量比较：
     - `Gate_Fixed14t`：`3m..30m` 硬要求 `stop_ticks >= 14.0`（杀掉 `S-0468` `7.0t`）；
     - `Gate_CostRatio20_Min6t`：`stop_ticks >= 6.0` 且 `c_ratio <= 0.20`（保留 `S-0468`）；
     - `Gate_CostRatio15_Min8t`：`stop_ticks >= 8.0` 且 `c_ratio <= 0.15`。

### Track C — `15m` 负期望根因排查（对比 `10m / 30m / 60m`）
按 4 维正交拆解 `15m` 交易（覆盖 `C1_Geom_R2_Arc`、`C1b_River`、`U3_Base_14t`、`SB1_Intra`）：
1. **分层与河道维**：`Tier 1~4` × `river_state (aligned / tangle / counter)`；
2. **触发分支维**：`Trig_Cross` vs `Trig_M10Turn`；
3. **开盘/换节邻近维**：前 2 根内跨停盘间隔 $> 30\text{ min}$（`session_edge`）vs 盘中连续 K（`mid_session`）；
4. **离场与品种维**：`stop_loss` vs `stagnant_no2r_48` vs `be_0.3r` vs `chandelier_3r` 构成比，及 `15` 品种逐一盈亏排行，检验“换用 `Gate_3to4 + River` 后 `15m` 是否转正”。

## 3. 跑前预测（`P1..P4`）
- **P1（`U3` 压回撤）**：`U3_River_Tiered` 或 `U3_River_Gate2to4` / `Gate3to4` 将 `All_3m_60m` 最大回撤从 `57.1%` 压降至 `<= 32%`，同时维持 `D-57 >= +20%/y` 且提高等 15% DD 年化。
- **P2（`C1b + River` 在 `10m_30m_60m`）**：聚焦 `10m/30m/60m` 后 `C1b_River_XCH3 / DX` 的均 R 高于全周期 `C1`，最大回撤低于 `18%`，且 `DX` 均 R 优于 `X-CH3`。
- **P3（成本占比门槛保留 `S-0468`）**：`Gate_CostRatio20_Min6t` 保留 `S-0468`（`+2.99R`），并在 `3m/5m` 上扣 `2t` 显著优于无门槛的 `S2_No14t`。
- **P4（`15m` 负期望定位）**：找出 `15m` 亏损主导因子并验证过滤后能否转正。
