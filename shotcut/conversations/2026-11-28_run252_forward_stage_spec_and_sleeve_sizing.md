# 会话纪要：`Run 252` 正向阶段分工四刻画（`FS1..FS4`）× `A1` 分阶段离场与 `100万` 袖珍仓风险预算网格实证

- **日期**：`2026-11-28`
- **关联对话**：[`68fef2f4-8158-4923-9032-43fb65b7c7f9`](conversation://68fef2f4-8158-4923-9032-43fb65b7c7f9)
- **ZPJ 指令**：`"A GO"`（验证正向阶段分工：初成轨严筛 `FastS + Wait3R_SD2`、成桥中后段切高产贴轨好 K + `ORX6`，并测 `0.30R~0.35R` 袖珍仓风险预算网格将 `100万` 合账回撤压回 `<=18.50%`）。
- **核心落盘文件与 SHA12 校验**：
  - 新增正向分工薄组装配方：[`midtrend_cascade_v2_stage_spec_v1.py`](/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/strategies/midtrend_cascade_v2_stage_spec_v1.py)（`SHA12 = 9f7804a1f3e6`）+ 单测 [`test_midtrend_cascade_v2_stage_spec_v1.py`](/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/strategies/test_midtrend_cascade_v2_stage_spec_v1.py)（`2/2 OK`，含 AST 零违禁导入、互斥划分表、`S-0754` 截断零前视与 `1e9` 镜像 `0` 差）。
  - 回测主脚本与报告：[`run252_forward_stage_spec_and_sleeve_sizing.py`](/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-28_252_forward_stage_spec_and_sleeve_sizing_ag_explore/run252_forward_stage_spec_and_sleeve_sizing.py)（`SHA12 = 4f5f99b72284`，`373.89s`）· [`report.md`](/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-28_252_forward_stage_spec_and_sleeve_sizing_ag_explore/report.md) · [`result.json`](/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-28_252_forward_stage_spec_and_sleeve_sizing_ag_explore/result.json) · [`samples_manifest.json`](/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-28_252_forward_stage_spec_and_sleeve_sizing_ag_explore/samples_manifest.json)。
  - 知识库与登记表：[`FINDINGS.md`](/Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md)（`F-197`）· [`RUN_REGISTRY.md`](/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md)（`Run 252`）· [`STRATEGY_ROSTER.md`](/Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_ROSTER.md) · [`INDEX.md`](/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/INDEX.md) · [`NOW.md`](/Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)。
  - **硬边界校验**：`Design_2025_2026 ONLY`（`Val_Look = 0`, `MT4_Look = 0`），`24/24` 个既有冻结 `.py` 模块 SHA12 零变动，`live_monitor/` 零改动，`core_v1 17/17` + 模块/配方 `14/14 OK`，`strategy_worker_parity_ok = True`，`M0 = +361.34R` 及 `Run 251` 基准全 `0.00R` 对账，`report_num_verify = True`。

---

## 一、拍板锁定与淘汰/替代清单（供后续快速查阅）

1. **【正式胜出主配方（`15m..1d` 核心与波段）】`FS3_ThreeGear_FS_F1_F2 × A1`（三档渐进阶段分工）**：
   - **数学规则（零新增魔数）**：
     - 初成轨 `CSV2_3_Early_T1`（仅 `20-35` 成轨）$\to$ 严筛快线 S 弯 `midtrend_fast_s_v1` + `ORX1_Wait3R_SD2_Ref`；
     - 过渡承接桥 `CSV2_5_T25`（`60-120` 扇形桥）$\to$ `rail_touch_goodk_v1` 刻画 1 `RTG_F1_Pocket`（3 棒回踩 `MA10-35` 口袋重夺好 K，3 棒止损）+ `ORX6`（或 `<60m Wait3R_SD2`）；
     - 双慢底大成轨 `CSV2_6_T3` / 波段深蹲重启 `CSV2_7_CS6` $\to$ `rail_touch_goodk_v1` 刻画 2 `RTG_F2_TwoBar`（2 棒浅停顿反包/刺破收回好 K，2 棒止损）+ `ORX6_OrbitHold_PuffV1_Baton`。
   - **关键实证数字**：
     - `Core_15m_1d`（去重全部 `Evo2` 后）：`FS3 × X2_A1a` 达 **`Indep 2,928t +591.53R (H1 +309.28R / H2 +282.25R)`**、**`Cap8 1,350t +288.53R (PF 1.30, MaxDD 30.48%, Eq15 +37.69%)`**（较反向 `E4_Inv +57.57R` 增 **`+230.96R`**，较纯 `A1 E0×X2 +154.28R` 增 **`+134.25R`**，较纯双 K `E2×X3 +210.91R / DD 42.94%` 增 **`+77.62R` 且回撤降 `-12.46%`**）；`15m..1d` **`6/6` 全周期扣 `2t` 为正**（`15m +125.43R, 30m +29.32R [由 -19.86R 救正], 60m +121.12R, 120m +187.05R, 240m +110.31R, 1d +7.66R`）。
     - **首次攻克 `20` 种子同门控随机（`H_FS_SameGate_Random_Audit = PASS`）**：`FS3 × X3_A1b` 在 `Core_15m_1d` 超越同门控随机 **`+0.0323R/t`（`+93.30R`, `16/20` 胜）**，在 `Swing_60m_1d` 超越同门控随机 **`+0.0406R/t`（`+58.56R`, `14/20` 胜）**（跑赢无条件随机 `20/20`）。
     - `D-79` 贵金属 `au+ag` 共享 `K=1`：`Core FS1/FS2/FS3 × X0` 达 **`+253.36R (PF 2.39) / +256.33R (PF 2.24) / +224.15R (PF 2.39)`**。

2. **【正式胜出袖珍仓配方（`100万` `M0` 组合）】`Swing_60m_1d P3_FS3_MidBridge_F1_F2 + ORX6`（`Cap_FreeBE = 3`）**：
   - 独立波段表现：`Indep 1,356t +409.49R (H1 +242.82 / H2 +166.67)`，`Cap8 761t +257.71R (PF 1.52, MaxDD 29.05%, Eq15 +35.32%)`（全面优于 `Run 251 P3_E2` 的 `+239.05R / DD 35.63% / Eq15 +26.71%`）。
   - **峰谷回撤解剖与 `M0 (+361.34R, MaxDD 18.02%, Eq15 +79.83%)` 合账结果**：
     - 在 `M0` 自身最大回撤窗 `2025-08-20 .. 2025-09-30`（`M0` 腿 `-18.02%`），`P3_FS3` 逆势盈利对冲 `-0.29% ~ -0.34%`（而纯双 K `P3_E2` 在该窗同向失血 `+0.66%~+1.09%` 致 `0.35R` 仍 `18.79%`）；
     - **`0.30R`（未保本总上限 `8.90R`）**：`2,017t (袖珍458t)` **`+408.15R`（`D57 +439.63R`, `ΔM0 +46.81R`, `ΔH1 +40.52R / ΔH2 +6.29R`, `MaxDD 17.73%`, `Eq15 +91.67%`）**；
     - **`0.35R`（未保本总上限 `9.05R`，预登记 `H_Sleeve_100W = PASS`）**：`2,017t` **`+417.45R`（`D57 +449.40R`, `ΔM0 +56.11R`, `ΔRun247 +25.35R`, `ΔH1 +46.42R / ΔH2 +9.70R`, `MaxDD 17.68% < M0 18.02%`, `Eq15 +94.02%`）**；
     - **`0.50R`（未保本总上限 `9.50R`）**：`2,017t` **`+445.37R`（`D57 +478.70R`, `ΔM0 +84.03R`, `ΔRun247 +53.27R`, `ΔH1 +64.13R / ΔH2 +19.91R`, `MaxDD 17.69%`, `Eq15 +100.21%`）**！
     - *宪法风险声明*：历史仓位权重（`0.25R..0.50R`）仅反映风险预算上限（`Cap_MT × w_mt`），不代表未来实盘最大回撤必然恒定在 `18.50%` 以内。

3. **【已淘汰 / 分轨边界标记（防混淆）】**：
   - ❌ **淘汰废弃 `E4_Inv_T1F2_MidFastS`（`Run 251` 反向阶段分工）**：已被正向分工 `FS1 / FS3` 在核心与波段完胜淘汰。
   - ⚠️ **小周期 `3m~10m` 与中大周期 `15m..1d` 硬分轨边界**：`5m` 脉冲极快，`CS3_Early_T1` 等 `FastS` 弯头滞后亏 `-31.55R`（致 `FS1` 在 `All8TF` 的 `Eq15%` 仅 `12.75%` 标 `H_FS1 FAIL`）；若单独研究 `3m~10m` 须采用灯 3 第一波锁赋能版 **`FS2_T1W1Lock_MidRTGF2 + ORX6`**（`3m +59.65R, 5m +46.86R, 10m +67.34R`, `All8TF X0 Cap8 +320.59R, Eq15 +31.03%`），且不与 `15m..1d` 混抢同一 `Cap=8` 池。

---

## 二、下一步可选行动（待 ZPJ 拍板）

- **选项 A（预备役 `D-73` 挂轨前向观察）**：零改动正式影子与现役主账本，将胜出的 **`Core_15m_1d FS3_ThreeGear × A1a`** 与 **`Swing_60m_1d P3_FS3_MidBridge + ORX6`** 包装为 `live_monitor/incubator/strategies/` 预备役观察轨，积累日常真走势前向表现。
- **选项 B（转向 `A2` 测 `Evo2` 主账本协同）**：保持非 `Evo2` 接力轨结论落袋，测试四灯级联状态机 `ma_cascade_v2` 对 `+361.34R` 主引擎 `scurve_evolved_v2` 自身的门控/分层离场增量。
- **选项 C（闭卷验证 `Val_Pre2025` 准备）**：若准备将 `Swing P3_FS3_MidBridge + ORX6`（`0.35R` 或 `0.50R` 袖珍仓）推进资金候选准入，按 `D-78` 第 4 闸冻结当前参数在 `Val_Pre2025`（`2016..2024`）做一次性闭卷检验并拉独立子代理复验。
