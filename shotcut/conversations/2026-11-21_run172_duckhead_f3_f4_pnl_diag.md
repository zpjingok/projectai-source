# 会话记录：2026-11-21 · Run 172 `F3_DuckHead_v4` 与 `F4_DuckHead_Kinematics` 并行固定离场实证及跨年盈亏形态归因

## 1. 本轮核心定论（严格 `Design_2025_2026` 唯一迭代区，`Val_Look=0`, `MT4_Look=0`）
1. **3K 固定平仓（`H3_Fixed`）与趋势离场（`Wait3R / StepBE`）结论截然不同**：
   - 在 `Focus_5m_120m` `U_Gate2`（`stop_ticks >= 8`）下，所有因果模型在无止损 `H3_Fixed` 扣 2t 后均为微负（`A_F3_v4 -0.0057R`, `B_F4_Std_Dedup -0.0560R`, `C_F4_Shl_Dedup -0.0318R`, `E1_Consensus_Causal -0.0085R`），尽管 `A_F3_v4` 仍在 **`9/9` 周期跑赢同门控随机**（`Δ2t=+0.0673R, z=+1.55`）。
   - 老鸭头的真实正期望全部来自 `Wait3R / StepBE` 吃足 `BigTrend >= 3R` 肥尾（如 `A_F3_v4 Wait3R` 仅 `101` 笔大趋势单贡献 `+464.65R`），而且 **`close_ext_atr`、`stop_atr`、`trig_t2` 在 `H3_Fixed` 与 `Wait3R` 上最优方向正好相反**——严禁用 3K 短线收益去调趋势入场公式。
2. **五条并行纯 SMA 轨横评（`Focus_5m_120m` `U_Gate2`, `K=1`；`Macro 240m~2d` 另列）**：
   - **`A_F3_v4`（Run 171）**：`Wait3R` `N=1002`, `D57 +122.52R / 2t +99.33R`（`+0.0991R`, `DD 37.67R`, `ΔRS +0.1240R, z=+1.42, 20/20 种子`）；加 `NonCR` 升至 **`+108.27R (+0.1298R, DD 36.7R)`**；`Macro 240m~2d`: `N=48, 2t +32.19R (+0.6705R)`。
   - **`B_F4_Std_Dedup`（原版 `F4` 去重后，剔除 `49.2%` 同 `t_pk` 重复）**：`Wait3R` `N=3458`, `D57 +413.65R / 2t +328.00R`（`+0.0949R`, `DD 89.46R`, `20/20`）；`StepBE` `D57 +425.44R / 2t +337.65R`（`+0.0951R`, `DD 67.09R`, `14/15` 品种胜随机）；`X-0` `z=+2.28`（`8/9` 周期胜随机）；`Macro 240m~2d Wait3R`: `N=177, +64.01R (+0.3616R)`。
   - **`D_F4_Std_ATR1`（`B_F4` + `pk_g_atr >= 1.0`）**：`Wait3R` `+0.0930R` 与 `B_F4` 持平，且 `pk_g_atr >= 1.0` 在 `F4` 上**跨年翻号（`OVERFIT_FLIP`：`2025 -0.185R -> 2026 +0.200R`）**，不作为 `F4` 独立改进项。
   - **亮点 1 · `E1_Consensus_Causal`（`F3_v4` 触发根在 `[-2..0]` 获 `F4` 因果确认，零前视）**：仅占 `A_F3_v4` `33.5%` 笔数（`N=337`），拿下 **`Wait3R D57 +100.13R / 2t +92.39R (+0.2741R, DD 20.71R, ΔRS +0.3097R, z=+2.08, 20/20 种子)`**（剩余 `665` 笔非共识 `A_F3_v4` 合计仅 `+6.9R`）。注意含 `+1/+2` 的 `E2_Consensus_Diag`（`+0.3075R`）含前视确认，**明确标作 ABANDONED / 严禁实盘使用**。
   - **亮点 2 · `C_F4_Shl_Dedup`（高架浅回调去重版）**：`N=245~247`，`Wait3R +48.21R (+0.1968R, DD 15.99R)`，在真正去掉 48 根时钟的 **`StepBE_No48` 达 `D57 +75.75R / 2t +70.84R (+0.2880R, DD 14.93R, ΔRS +0.2588R, 20/20 种子)`**（加 `NonCR` 升至 `+0.3153R, DD 13.0R`），且在三大深老鸭头全亏的 `15m` 周期上独自赚 `+24.37R`。
   - **上游离场时钟审计**：实查 `r147.sim_worktype_b_causal` 源码仍带 `stagnant_no2r_48`；Run 172 并列报了 `r147` 原版与 `r156` 真无 48 根时钟版（`A_F3_v4` 有 48 根时钟更优 `+99.33R` vs `+52.88R`，`C_F4_Shl_Dedup` 无 48 根时钟更优 `+70.84R` vs `+53.53R`）。

## 2. `H1_2025` vs `H2_2026` 跨年形态归因：真线索 vs 过拟合黑名单（`Wait3R`, `U_Gate2`）
- **保留为真线索（`STABLE_CLUE`：双年同向 + `>= 4/6` 主周期同向 + 留存 `>= 40%`）**：
  1. **反走老律 `g_ms / pk_g < 1.0`**（跨三大模型全过）：`A_F3_v4` `6/6 TF` `-0.7813R`（`2025 -0.988R / 2026 -0.670R`，留存 `97.3%`）；`B_F4` `5/6 TF` `-0.1570R`；`D_F4` `6/6 TF` `-0.1595R`。说明当慢线间距已比阶段 1 冲幅还宽时趋势走老，胜率/期望显著坍塌。
  2. **快线真弯谷 `min_vf <= 0`**（在缺少该条件的 `F4` 上独立证真）：`B_F4 +0.1992R`（`2025 +0.153R / 2026 +0.221R, 5/6 TF`）、`D_F4 +0.2291R`（`5/6 TF`）。
  3. **老鸭头鼻孔深 `MA5 <= MA10`**（在缺少该条件的 `F4` 上独立证真）：`B_F4 +0.1502R`（`5/6 TF`）、`D_F4 +0.1763R`（`5/6 TF`）；且 `F4` 充分回踩 `retrace >= 1/2` 在 `B_F4 / D_F4` 均 `6/6 TF` 同向。
  4. **`A_F3_v4` 明确出血点**：`T3_PinBar` 拖累 **`-0.3881R`（`5/6 TF`，`2025 -0.672R / 2026 -0.250R`，留存 `93.1%`）**、`CounterRiver` 逆大河拖累 `-0.1928R`（`4/6 TF`）、`stop_ticks < 14` 拖累 `-0.1853R`（`4/5 TF`）、小实体 `body_atr < 0.5` 拖累 `-0.1290R`（`4/6 TF`）；Top 10 亏单清一色为 `5m/10m/15m` 临近休盘隔夜跳空 `sl_gap`（`-2.49R ~ -4.42R`）。
- **[ABANDONED / 伪线索黑名单 `OVERFIT_FLIP`（2025 vs 2026 翻号，严禁用来调参）]**：
  - `pk_g_atr >= 1.0`（对 `B_F4`）、`triple_accel`（三线同加速）、`dm_s1_atr`、`s2_len`、`s2 / s1`、`crossed_ma20`、`side_long_vs_short`、`E2_Consensus_Diag`（含未来 `+1/+2` 确认）。

## 3. 关键文件路径与下一步选项
- **Run 172 完整报告**：[`e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore/report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore/report.md)
- **脚本与数据**：[`run172_duckhead_f3_f4_pnl_diag_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore/run172_duckhead_f3_f4_pnl_diag_explore.py)（`sha12=11c921567c79`）· [`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore/results.json) · [`experiment_plan.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore/experiment_plan.md)
- **被审计原文件（只读未改）**：[`f4_duckhead_pure_sma.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/6768bb7c-30b1-4bb5-b79e-407e41b6ca36/f4_duckhead_pure_sma_bundle/f4_duckhead_pure_sma.py)
- **下一步待 ZPJ 拍板**：
  1. **选项 1（最防过拟合 · 直接上 `D-73` 预备役让实盘未来 K 线做裁判）**：不急着再加条件，把 **`A_F3_v4`**（首波老鸭头）、**`E1_Consensus_Causal`**（`F3+F4` 因果共振精选）与 **`C_F4_Shl_Dedup`**（高架浅回调独立轨）各自以独立 `.py` 插件挂入 `live_monitor/incubator/strategies/`，直接在工作台看近期实盘真走势；
  2. **选项 2（先做 1 轮洁净消融 `Run 173` 再挂预备役）**：只用本轮跨年跨周期全过的硬物理真线索做单次消融检验——(a) 给 `F4_Std_Dedup` 补齐 `g_ms/pk_g < 1.0` + `min_vf <= 0` + `MA5 <= MA10`；(b) 给 `A_F3_v4` 堵住 `g_ms/pk_g >= 1.0` 与逆色 `T3_PinBar` 两大出血点；全程仍锁死 `Val_Pre2025` 与 `MT4`。
