# 会话纪要：`Run 250` 四灯级联 `ma_cascade_v2` 未修剪全集 vs 消融提纯路由 × `ORX6` Gate 3 沙盒实证（2026-11-28）

## 1. 本轮拍板决定与锁死边界
- **用户指令**：`B GO` —— 在零改动 `Run 249` `4+1` 状态模块与 `Run 246/247` 入场/出场模块的前提下，直接执行 `D-78` Gate 3 沙盒回测（`Run 250`），**将未修剪全集 `V2_Full_Unpruned` 与按 `Run 249` 消融准则提纯的 `V2_Pure_GoldenRoute` 同表正面对照**，配对 `midtrend_fast_s_v1` × `orbit_rail_exit_v2`（`ORX6_OrbitHold_PuffV1_Baton` 及 `ORX0/ORX1/ORX4/ORX7` 对照）、`20` 种子 `K=1` 无条件与同门控随机、同点反手、`D-79` `au+ag` 共享 `K=1` 独立账本，以及 `100万` 账户 `M0_Evo2_V2_Base (+361.34R, Cap=8) + 独立袖珍仓 (Cap=3/4, 0.5R)`。
- **硬边界校验（全部通过）**：
  - 数据区间：`Design_2025_2026 ONLY`（`2025-01-01 .. 2026-11-20 02:00`，`15` 标准品种 × `9` 周期 `3m..1d` 共 `754,603` 根 + `2` 贵金属 `au/ag`，`Val_Look = 0`，`MT4_Look = 0`，耗时 `354.22s`）。
  - 冻结校验：`21/21` 个既有 `.py` 模块 SHA12 `100%` 零变（含 `box_ma_comp_v1=e384237d99e4`, `staircase_comb_v1=c96902e11b93`, `wave1_deduction_v1=7d514911f451`, `ma60120_bridge_v1=b574812eef07`, `ma_cascade_v2=399916ce4957`, `midtrend_fast_s_v1=4931fa2e463d`, `orbit_rail_exit_v2=f21eb492e5d7`），`live_monitor/` 零改动，零 `MA100/175/300`（`big_ma_modules_loaded = 0`），零自然日历参数（`D-75`），零硬编码跨周期对（`Option C` 已永久废弃）。
  - 单测与数字对账：`core_v1 17/17 OK`，7 个状态机/离场/新配方单测 `14/14 OK`，`report_num_verify = True`；`M0_Evo2_V2_Base = +361.34R`（`D57 +389.92R, H1 +126.27 / H2 +235.07, MaxDD 18.02%, Indep +708.97R`）与 `Run 247` 静态 `Swing MT3_T3 + ORX6`（`Indep +92.29R, Cap8 +80.80R, M0+Cap3 = +392.10R`）全 `0.00R` 差复现。

## 2. 新增文件与 SHA12 路径清单
- 薄策略组装配方：[`midtrend_cascade_v2_orx6_v1.py`](../../quant_lib/strategies/midtrend_cascade_v2_orx6_v1.py)（`SHA12 = 001ef52bffaf`，支持 `pure_golden_route` / `full_unpruned` / `routed_no_preorbit_keep_t2` / `midbridge_t25_t3_cs6` 与 `<=15m ATR>=15t`）
- 配方单测：[`test_midtrend_cascade_v2_orx6_v1.py`](../../quant_lib/strategies/test_midtrend_cascade_v2_orx6_v1.py)（`3/3 OK`：AST 纯净度 + `S-0754` 因果截断零差 + `1e9` 多空镜像零差）
- `Run 250` 主脚本：[`run250_cascade_v2_unpruned_vs_pure_orx6_gate3.py`](../../quant_lib/backtests/2026-11-28_250_cascade_v2_unpruned_vs_pure_orx6_gate3_ag_explore/run250_cascade_v2_unpruned_vs_pure_orx6_gate3.py)（`SHA12 = c023490feaa4`）
- 完整报告与数据：[`report.md`](../../quant_lib/backtests/2026-11-28_250_cascade_v2_unpruned_vs_pure_orx6_gate3_ag_explore/report.md) · [`result.json`](../../quant_lib/backtests/2026-11-28_250_cascade_v2_unpruned_vs_pure_orx6_gate3_ag_explore/result.json) · [`samples_manifest.json`](../../quant_lib/backtests/2026-11-28_250_cascade_v2_unpruned_vs_pure_orx6_gate3_ag_explore/samples_manifest.json)

## 3. 核心实证结果与逐级消融对照（已淘汰路线明确标废）

### 3.1 预登记四项裁决
- **`H_G3_1_Pure_Beats_Unpruned = PASS`（全 3 域 `All_8TF / Core_15m_1d / Swing_60m_1d` 通过）**
- **`H_G3_2_CascadeV2_Beats_Static_And_V1 = PASS`（`Core_15m_1d` 全指标通过；`Swing_60m_1d` 独立净 R 与 `Pure3` 超越，`Pure2` `PF` 略低于纯 `T3`）**
- **`H_G3_3_Positive_SameGate_And_Uncond_Random = FAIL`（无条件随机 `18~20/20` 强正，但长拿 `ORX6` 下 `FastS` 晚于同门首棒随机）**
- **`H_G3_4_Account_Portfolio_Increment = FAIL`（`Cap=3` 窄袖珍仓下 `Pure2 +387.38R` 略低于静态 `MT3 +392.10R`；剔除 `CS3_T1` 的 `Pure3` 达 `+391.60R / D57 +421.86R` 追平）**

### 3.2 未修剪全集 vs 逐步提纯（`ORX6_OrbitHold_PuffV1_Baton`）
- **【已证伪淘汰 · 标记作废】`M_B1_V2_Full_Unpruned`（未修剪直入全集，放行 `CSV2_2` 成轨前直开 `FastS` + 未成桥 `T2_Only` + `<60m CS6` + 低信噪比小周期）**：
  - `All_8TF_5m_1d`: `Indep 4,029t +158.44R (+0.0393R/t)`, **`Cap8 2,017t -11.81R (PF 0.99, MaxDD 48.22%, Eq15 -0.98%)`**；`100万` 账户混袖珍仓反拉低 `M0` 至 `+328.43R (-32.91R)`。**结论：正式废弃成轨前 `CSV2_2` 直接放行单均线 `FastS` 入场，确认灯 2（阶梯）与灯 3（第一波抵扣）只作上游母体锁。**
- **逐步消融净增益链（`All_8TF Cap8` `ORX6`）**：
  1. `M_B1`（未修剪）：**`-11.81R`** (`MaxDD 48.22%`)
  2. `M_B2`（关 `<60m CS6`）：**`+21.33R`** (`MaxDD 40.18%`)
  3. `M_Abl1`（再关 `CSV2_2` 成轨前直入）：**`+77.02R`** (`MaxDD 34.66%`)
  4. `M_Pure1_GoldenRoute`（再砍未成桥 `T2_5060_Only`）：**`+149.66R`** (`PF 1.14, MaxDD 30.63%, Eq15 +19.45%`)
  5. **`M_Pure2_GoldenRoute_HiSNR15`（再叠 `<=15m ATR>=15t`）**：**`1,181t +140.74R`（`PF 1.19, MaxDD 压半至 18.37%, Eq15 +30.50%`，对比静态 `MT3_T3 Cap8 +34.58R / DD 21.94% / Eq15 +6.28%` 净增 `+106.16R`！）**。
- **`Core_15m_1d` 与 `Swing_60m_1d` 关键模型对比（`ORX6`）**：
  - `Core_15m_1d`：静态 `MT3_T3`（`Indep 760t +86.65R`, `Cap8 +45.26R, DD 20.10%, Eq15 +8.97%`） vs `CascV1`（`Indep +126.71R, Cap8 +13.61R`） vs **`M_Pure2_HiSNR15`（`Indep 1,412t +142.83R [H1 +69.62/H2 +73.22], Cap8 853t +76.84R [PF 1.14, DD 21.39%, Eq15 +14.30%]`；若换挂 `ORX1_Wait3R_SD2_Ref`，`M_Pure1 Cap8` 高达 `+134.67R [PF 1.23]`、`M_Pure2 Indep +216.75R`）**。
  - `Swing_60m_1d`：静态 `MT3_T3`（`Indep 288t +92.29R`, `Cap8 199t +80.80R, PF 1.70, DD 7.92%, Eq15 +40.61%`） vs `M_Pure1/2`（`Indep 673t +117.59R [H1 +57.04/H2 +60.55], Cap8 446t +88.12R, PF 1.33, DD 13.16%`） vs **`M_Pure3_MidBridge_T25_T3_CS6`（`T2.5_60120 ∪ T3_120168 ∪ CS6_Squat`，不含 `CS3_Early_T1`：`Indep 495t +118.57R [+0.2395R/t, H1 +64.65/H2 +53.92], Cap8 331t +97.28R [+16.48R vs 静态 MT3], PF 1.50, DD 8.43%, Eq15 +45.94%`）**。
- **全 `9` 周期（`3m..1d`）独立表现（`M_Pure2_HiSNR15 + ORX6`）**：
  - **`8/9` 个周期扣 `2t` 为正**：`3m +4.78R (245t)`、`5m -11.17R (288t)`、`10m +33.02R (325t, PF 1.16)`、`15m +16.51R (329t)`、`30m +8.74R (410t)`、`60m +12.07R (263t)`、`120m +56.19R (238t, PF 1.38)`、`240m +29.57R (135t, PF 1.39)`、`1d +19.76R (37t, WR 51.35%, PF 2.10)`。
- **`D-79` 贵金属 `au+ag` 共享 `K=1` 独立账本（`Core_15m_1d + ORX6`）**：
  - 静态 `MT3_T3`: `73t +30.68R (PF 1.86)` -> **`M_Pure1/2`: `147t +112.77R (+0.7672R/t, WR 46.94%, H1 +73.97 / H2 +38.80, PF 2.43, MaxDD 13.0R)`**。

### 3.3 诊断出的三大硬伤与物理原因
1. **同门控随机滞后（`H_G3_3 FAIL`）**：`ORX6` 持仓覆盖整段轨道，同门控随机往往在状态亮灯第 1 根更低成本位置入场并吃满整段轨道，而 `midtrend_fast_s_v1` 需等 `SMA5/10` 微回调+好 K 确认（滞后 `5~12` 根且紧止损偶被洗出），导致 `Core ΔSameGate = -0.0354R`、`Swing -0.0811R`（无条件随机 `+0.0612R [20/20]` 与同点反手 `-318.80R` 证明方向与状态极强，但说明 `midtrend_fast_s_v1` 在初成轨首波并非最优入场器，例如样本表 `LC_15m 14:30` 即未触发 `FastS`）。
2. **早段 vs 成熟段离场错配**：`CS3_Early_T1` 与 `15m/30m T2.5` 阶段 `(10,20)` 呼吸囊尚未确认，用 `ORX6` 的 `(5,10)` 呼吸囊偏紧砍短首波（`Core Pure1` 用 `ORX1_Wait3R_SD2` 达 `+134.67R` vs `ORX6 +66.64R`），而 `60m..1d` 的 `T3 / CS6` 用 `ORX6` 最佳（`Swing Pure3 Cap8 +97.28R`）。
3. **窄袖珍仓 `Cap=3` 抢坑稀释（`H_G3_4 FAIL`）**：`M0 + Cap=3 (0.5R)` 只有 3 个并发坑位，把均 R 仅 `+0.0135R/t` 的 `Swing CS3_T1` 塞进去会挤掉均 R `+0.3773R/t` 的 `T3` 大单（`Pure2 +387.38R` vs `Pure3 +391.60R` vs 静态 `MT3 +392.10R [Cap4 +395.88R, Eq15 +89.10%]`）。

## 4. 下一步可选动作（供 ZPJ 拍板）
- **选项 A（推荐 · 分阶段状态路由离场 + 窄仓只挂高均 R 段）**：不改任何状态机，做一轮纯路由验证——`CS3_Early_T1`（首波初成轨）配 `ORX1_Wait3R_SD2`，一旦进入 `T2.5 / T3 / CS6` 中后段成轨配 `ORX6`；同时 `M0` 袖珍仓只挂 `Swing M_Pure3 (T2.5+T3+CS6)` 或静态 `MT3_T3`。
- **选项 B（针对首波 `CS3_Early_T1 / Wave1` 补强专用轻入场积木）**：既然 `90%` 阿尔法在 `ma_cascade_v2` 状态灯而 `midtrend_fast_s_v1` 在首波偏慢（漏 `LC_15m 14:30` 且跑输同门随机），专门为 `CS3_Early_T1` 设计回踩 `MA10/20` 双 K 止跌入场（`two_bar_k` / 贴轨好 K）按 `D-78` 检验能否打赢同门随机。
- **选项 C（收工封存本支线成果，进预备役纸面观察或转下一课题）**：保持 `M0_Evo2_V2_Base` 实盘监控不动，先将已验证最稳的 `Swing M_Pure3_MidBridge + ORX6`（或 `M_Pure2_HiSNR15`）挂入 `live_monitor/incubator/` 预备役看板做零风险日常真走势观察（`D-73`）。
