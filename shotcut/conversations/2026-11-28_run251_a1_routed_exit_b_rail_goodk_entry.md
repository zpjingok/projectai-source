# 会话纪要：`Run 251` `A1` 状态分阶段离场 × `B` 抗回声双 K 贴轨入场（`rail_touch_goodk_v1`）双因子交互实证（2026-11-28）

## 1. 本轮指令、问题根因与实验设计
- **用户指令**：`A1 + B GO`
  - `A1`：在非 `Evo2` 级联副仓内按状态分阶段路由离场（初成轨 `CS3_Early_T1` [及 `<60m T2.5`] 挂 `ORX1_Wait3R_SD2_Ref`，中后段成轨 `T2.5 / T3 / CS6` 挂 `ORX6_OrbitHold_PuffV1_Baton`），同时 `M0` 袖珍仓测试只挂波段中后段 `Swing M_Pure3`（`T2.5 + T3 + CS6`）。
  - `B`：锁死 `ma_cascade_v2` 四灯状态机与 `orbit_rail_exit_v2` 不动，构建轻量贴轨好 K / 双 K 停顿反包入场器替换过慢的 `midtrend_fast_s_v1`（同表对比全态替换与仅替 `CS3_T1`）。
- **逐棒解剖查明 `FastS` 漏单与 `F-14` 回声真因**：
  1. 在 `LC 15m 2025-10-16 14:45`、`SN_P 3m 22:51/23:00`、`MO 3m 10:30/10:48`、`SSE 1m 09:32/09:44` 中，强趋势微回调仅 `1~2` 根，期间 `MA5/MA10` 保持正斜率单调递增，**从未走出负斜率减速段 `S2->S4`**，导致 `midtrend_fast_s_v1` 全数漏掉或等到顶部 `00:03` 才追入止损。
  2. 回踩至 `MA10/MA20` 反弹当棒（如 `MO 3m 11:00`），`j-10` 恰逢前波高点，裸 `ΔSMA10 > 0` 会被 `10` 棒前峰值移出窗口机械误杀（`F-14` 回声效应）；统一改用抗回声载体条件 `ΔSMA20 > 0 ∧ ΔSMA35 > 0 ∧ (ΔSMA5 > 0 ∨ ΔSMA10 > 0)`，并将初始止损回看严格对齐算子自身跨度（双 K `F2` 取 `[j-1, j]` 极值、三棒口袋 `F1/F3` 取 `[j-2, j]` 极值）。
- **硬边界校验（全部通过）**：
  - `Design_2025_2026 ONLY`（`Val_Look=0, MT4_Look=0`, `404.57s`），`22/22` 个既有 `.py` 模块 SHA12 零变，`live_monitor/` 零改动，零 `MA100/175/300`，`core_v1 17/17` + 模块/配方 `12/12 OK`，`M0 = +361.34R` 及 `Run 250` 三项基准全 `0.00R` 复现，`report_num_verify = True`。

## 2. 新增文件与 SHA12 清单
- 轻量贴轨/双 K 入场模块：[`rail_touch_goodk_v1.py`](../../quant_lib/entries/midtrend_orbit_scurve/rail_touch_goodk_v1.py)（`SHA12 = 03631a3f05a3`，含 `F1_RailPocket_Reclaim_GoodK`、`F2_TwoBar_PauseReclaim_OnRail`、`F3_RibbonOnset_Or_RailPocket`）
- 公式文档与累计样本池更新：[`FORMULA.md`](../../quant_lib/entries/midtrend_orbit_scurve/FORMULA.md) · [`samples_pool.json`](../../quant_lib/entries/midtrend_orbit_scurve/samples_pool.json)
- 入场单测：[`test_rail_touch_goodk_v1.py`](../../quant_lib/entries/midtrend_orbit_scurve/test_rail_touch_goodk_v1.py)（`3/3 OK`：AST 纯净度 + `1e9` 镜像/`3.7x` 缩放/`3` 截断零差 + `5/5` 漏单锚点恢复）
- `A1+B` 策略薄组装配方：[`midtrend_cascade_v2_routed_exit_rtg_v1.py`](../../quant_lib/strategies/midtrend_cascade_v2_routed_exit_rtg_v1.py)（`SHA12 = 6e9de2f8af10`）+ 单测 [`test_midtrend_cascade_v2_routed_exit_rtg_v1.py`](../../quant_lib/strategies/test_midtrend_cascade_v2_routed_exit_rtg_v1.py)（`2/2 OK`）
- `Run 251` 脚本与报告：[`run251_a1_routed_exit_b_rail_goodk_entry.py`](../../quant_lib/backtests/2026-11-28_251_a1_routed_exit_b_rail_goodk_entry_ag_explore/run251_a1_routed_exit_b_rail_goodk_entry.py)（`SHA12 = 4f7af710be53`） · [`report.md`](../../quant_lib/backtests/2026-11-28_251_a1_routed_exit_b_rail_goodk_entry_ag_explore/report.md) · [`result.json`](../../quant_lib/backtests/2026-11-28_251_a1_routed_exit_b_rail_goodk_entry_ag_explore/result.json)

## 3. 核心实证结果与单变量/交互拆解

### 3.1 预登记裁决（如实结案，不倒改标准）
- **`H_A1_RoutedExit_Beats_Both_Simple_Exits = PASS`**（固定 `E0_FastS` 不动，`Core_15m_1d` 上 `X2_A1a` 与 `X3_A1b` 双双大胜单一 `ORX6` 和单一 `Wait3R_SD2`）
- **`H_B1_Anchor_Recovery_And_Standalone_Gain = PASS`**（`13/13` 样本全中、漏单标杆全恢复，`17` 个组合格双半段正盈利且超越 `E0_FastS`）
- **`H_B2_Positive_SameGate_Random = FAIL`**（`8` 个格大幅收窄同门随机差距，如 `Core E0×X3` 从 `-0.0649R` 收至 `-0.0202R`，但因紧止损扫损率高仍差 `-0.018R~-0.052R`）
- **`H_AB_Combo_Beats_Run247_MT3 = FAIL`（仅差回撤严线 `0.61%`）**：`Swing P3_E2_MidBridge + ORX6 (Cap3, 0.5R)` 将 `100万` 账户推至 **`+448.90R`（`+87.56R` vs `M0`, `+56.80R` vs `Run 247`, `Eq15 +93.50%`）**，仅因 `MaxDD = 19.11%` 略超跑前设定的 `18.50%` 门槛 `0.61%`，按宪法如实记 `FAIL`。

### 3.2 纯 `A1`（固定入场 `E0_FastS_Base` 不动，验证状态分阶段离场）
- `Core_15m_1d Cap8`：
  - 单一 `X0_Uniform_ORX6`：`853t +76.84R`（`PF 1.14, MaxDD 21.39%, Eq15 +14.30%`）
  - 单一 `X1_Uniform_Wait3R_SD2`：`654t +86.05R`（`PF 1.17, MaxDD 23.02%, Eq15 +14.88%`）
  - **`X2_A1a_StateOnly_Routed`（`CS3_T1 -> Wait3R_SD2, T2.5/T3/CS6 -> ORX6`）**：**`765t +154.28R`（`+77.44R` vs `ORX6`, `+68.23R` vs `Wait3R`, `PF 1.30, MaxDD 降至 19.35%, Eq15 翻倍至 +31.74%`）**
  - **`X3_A1b_StateSwing_Routed`**：**`755t +157.08R`（`Indep 1,376t +227.77R [H1 +122.84 / H2 +104.93]`，`Core ΔSameGate` 从 `-0.0649R` 收窄至 `-0.0202R`）**。
- `All_8TF_5m_1d Cap8`：`+140.74R (ORX6) / +118.39R (Wait3R) -> +166.91R (X2_A1a) / +160.62R (X3_A1b)`。

### 3.3 `B` 方案三刻画 PK 与 `A1 + B` 交互表现（非 `Evo2` 去重后！）
- **胜出刻画 `E2_RTG_F2_TwoBar`（双 K 停顿反包 / 刺破前低深收回）**：
  - **标杆恢复**：`STR-V2-0015` 命中 **`13/13`**（`E0` `11/13`）；`LC 15m` `NONE -> +1.44R`，`LC s60m` `-0.14R -> +1.23R`，`SN_P 3m` `00:03 (-1.00R) -> 23:00 (+8.78R)`，`SN_P 1m` `+7.83R -> +24.42R`，`MO 3m` `NONE -> +17.18R`。
  - **全市场独立盈利追平 `Evo2` 量级**：
    - `All_8TF_5m_1d`：`X0 Cap8` **`2,485t +357.45R`**（`+216.71R` vs `E0 +140.74R`, `PF 1.20, MaxDD 43.09%, Eq15 +33.03%`），`X2 Indep` **`5,326t +512.74R`（`H1 +289.76R / H2 +222.98R`，同点反手 `-353.80R`）**；全 `9` 周期中 **`8/9` 周期扣 `2t` 为正，连 `5m` 都从 `-31.55R` 翻正至 `+56.23R`**（`3m +93.35R, 5m +56.23R, 10m +100.01R, 15m +39.09R, 60m +65.26R, 120m +213.08R, 240m +49.47R, 1d +8.50R`，仅 `30m -19.86R`）。
    - `Core_15m_1d`：`E2 × X3` **`Cap8 +210.91R`**（`Indep +355.53R`）；回撤更稳的 `E3_RTG_F3 × X2` 达 **`Cap8 +198.41R (PF 1.20, DD 28.31%, Eq15 +27.91%)`**。
    - `Swing_60m_1d`：`E2 × X2/X3` **`Cap8 +200.51R`**（`+112.39R` vs `E0×X0`, `PF 1.32, DD 29.53%, Eq15 +27.03%`）；只做中后段桥接+双慢底+深蹲的 **`P3_E2_RTG_F2_MidBridge + ORX6` 高达 `Indep 1,411t +369.06R (H1 +212.15/H2 +156.90) / Cap8 766t +239.05R (PF 1.47)`**！
    - `D-79` 贵金属 `au+ag` 共享 `K=1`：`Core E2×X0` **`343t +213.64R (PF 1.87)`**，`Core E1×X3` **`210t +175.95R (PF 2.17, DD 12.61R)`**，`Swing E2×X0` **`175t +79.82R (H1 +43.23/H2 +36.59, PF 1.67)`**。

### 3.4 关键反直觉发现与淘汰项（标记作废）
- **【已证伪淘汰 · 标记作废】`E4_Hybrid_T1F2_MidFastS`（在 `CS3_Early_T1` 挂宽松 `RTG_F2`、在中后段挂 `FastS`）**：
  - Gate 2 揭开完全相反的物理真相：在慢底未成桥的初成轨 **`CS3_Early_T1`** 内，假启动仍多，严筛 `E0_FastS` (`699t`) 裸 20 棒均值高达 **`+0.2242R`**，而宽松双 K `RTG_F2` (`2,021t`) 过密触发录得 **`-0.0844R`**；反过来进入已成桥中后段 **`P3_MidBridge (T2.5 + T3 + CS6)`** 后，趋势稳固且 `MA5` 不再弯曲，此时 `RTG_F2 (+239.05R)` 完胜踏空的 `FastS (+97.28R)`！
  - 因此真正契合行情阶段的正向分工应倒过来：**`CS3_Early_T1` 挂严筛 `FastS + Wait3R_SD2`，中后段 `T2.5/T3/CS6` 挂双 K `RTG_F2 + ORX6`**。
- **`100万` 账户组合权衡（`M0 +361.34R, DD 18.02%` 底座）**：
  - 高增利档：`M0 + Swing P3_E2_RTG_F2_MidBridge (Cap3, 0.5R)` = **`+448.90R`（`+87.56R` vs `M0`, `D57 +482.19R`, `ΔH1 +73.84R / ΔH2 +13.72R`, `MaxDD 19.11%`, `Eq15 +93.50%`）**；若将袖珍仓单笔权重从 `0.5R` 微调至 `0.35R`，可将 `MaxDD` 压回 `~18.3%` 同时保留 `~+61R` 净增量。
  - 超低回撤档：`M0 + Swing Static_MT3_T3 (Cap4, 0.5R)` = **`+395.88R`（`MaxDD 17.69% < M0`, `Eq15 +89.10%`）**。

## 4. 下一步拍板选项
- **选项 A（推荐 · 接入预备役看板做真走势孵化观察 `D-73`）**：保持现有正式监控不动，将 `Swing P3_E2_RTG_F2_MidBridge + ORX6`（波段中后段高产补漏轨）与 `Core E0_FastS + X2_A1a`（分阶段离场轨）作为独立预备役插件挂入 `live_monitor/incubator/` 积累前向纸面表现。
- **选项 B（验证正向阶段分工 `T1=FastS+Wait3R` + `Mid=RTG_F2+ORX6` 及 `0.35R` 压回撤）**：做一轮轻量收官验证，测试把 `E4` 反过来配（初成轨严筛 `FastS+Wait3R`、成桥后切 `RTG_F2+ORX6`）及袖珍仓 `0.35R` 能否同时过 `MaxDD <= 18.50%` 与 `+420R+`。
- **选项 C（启动 `A2`：用四灯状态机直接赋能 `+361.34R` 主引擎 `Evo2`）**：本支线半山腰副仓已打通 `+87.56R` 增量，转向测试 `ma_cascade_v2` 对 `Evo2` 主账本的门控/仓位分级增益。
