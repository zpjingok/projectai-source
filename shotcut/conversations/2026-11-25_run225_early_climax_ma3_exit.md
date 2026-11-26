# 2026-11-25 `Run 225`（选项 1）早段暴冲门控 `MA3` 快收完整纪要

## 1. 一句话结论
- 状态 **`EARLY_CLIMAX_MA3_DIAGNOSTIC`**：将 `R3_CLIMAX_DETACH -> MA3` 快平严格锁在入场早段 `< 3R` 盲区（`EC4_Early6_Pre3R_MA3Cross`）成功挽回 Run 224 被误砍的主升肥尾（`Top5%` 升至 **`94.7%~98.9%`**），并在原生小周期 **`C8 3m`**（`S-0744` 同尺度）取得显著双正向提升（`Wait3R +16.36R/+21.20R`、`StepBE +8.46R`），但全市场 `All_10TF IndepTF` 下因 `10m/30m` 早平扫损与 `Base` 本身在早段 `Armed` 单仍有正期望（`+0.63~+1.46R/t`），`EC1..EC4` 总体仍小幅负向（`-9.09R ~ -31.54R`），**不作为全局 `100%` 全平规则上线，零改动 `Run 196`、`v3_unified`、`v1.py` 与 `live_monitor/`**。

## 2. 本轮新增资产与 Hash（`Design_2025_2026 ONLY` · `Val_Look=0, MT4_Look=0`）
| 模块 / 脚本 | 绝对路径 | `sha12` | 验证 |
|---|---|---|---|
| `climax_ma3_exit/v2` | `/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/climax_ma3_exit/v2.py` | `a7a2ffbc4430` | `4/4 OK`（AST 零日历/零 `entries`、`K=1e9` 镜像与 `3.7x` 缩放不变、合成阶段隔离 `0` 差、三样本精准确认） |
| `Run 225` 主脚本 | `/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_225_early_climax_ma3_exit_ag_explore/run225_early_climax_ma3_exit.py` | `9b79c0b5cec7` | `178.01s`, `core_v1 17/17 OK`, `Ref222 0差`, `CX1_Full vs R224 0.00R`, `Unarmed == +0.0000R`, `report_num_verify=True` |
| 结果与清单 | `/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_225_early_climax_ma3_exit_ag_explore/{report.md,results.json,samples_manifest.json}` | — | 全数校验通过 |

## 3. 三种早段数学刻画与样本锁定
1. **M1 (`EC1_Early6_MA3Cross` / `EC2_Early6_OppOrMA3`)**：`R3` 首棒落在 `1 <= k <= 6` 内才锁定当波段 `MA3`（或高乖离反向 K）快平，离开 `R3` 永久复位。
2. **M2 (`EC3_PreOrbit_MA3Cross`)**：零棒数常数（`D-68`），只要持仓任何一棒进入 `R2_STEADY_ORBIT` 则置 `ever_orbit=True`，后续任何 `R3` 彻底零干预。
3. **M3 (`EC4_Early6_Pre3R_MA3Cross`)**：在 M1 基础上增加 `best_fav < 3.0R` 盲区约束，一旦触发 `>= 3R` 吊灯即把仓位还给趋势跟踪。
4. **样本实测**：`S-0744` (`OI 3m j=9753`) `Wait3R Base -1.07R (19b)` → `EC1/EC3/EC4 +1.00R (9757, 4b)`、`EC2 +1.28R (9756, 3b)`；`S-0584 (+10.80R)`、`S-0746 (+5.80R)` 与 `SH 120m j=4373 (+8.25R)` 在 `EC1..EC4` 全部零干扰。

## 4. `Run 224 CX1_Full` vs `Run 225 EC1..EC4` 核心实证数字（全源自 `Run 225 report.md`）
- **Step 3A 1v1 同单配对（`All_10TF` · `Unarmed` 严格 `+0.0000R`）**：
  - `V2 StepBE`：`CX1_Full -116.24R (545t, Top5% 83.94%)` → `EC1 -60.01R (226t, 92.99%)` / `EC3 -88.18R (335t, 88.88%)` / **`EC4 -7.02R (143t, z=-0.43, 98.86%, ΔΔRS=+0.0015)`**（`Excl_15m +1.39R`）。
  - `V2 Wait3R`：`CX1_Full -117.42R (597t, 82.72%)` → `EC1 -78.04R (225t, 92.58%)` / `EC3 -93.33R (348t, 89.08%)` / **`EC4 -24.42R (143t, z=-1.10, 97.87%)`**。
  - `C8 StepBE`：`CX1_Full -115.04R (1835t, 76.29%)` → `EC1 -24.59R (760t, 92.31%)` / `EC3 -30.61R (760t, 91.66%)` / **`EC4 -0.56R (704t, z=-0.02, 94.67%, ΔΔRS=+0.0040)`**（`Excl_15m +4.35R`）。
  - `C8 Wait3R`：`CX1_Full -197.71R (1688t, 75.29%)` → `EC1 -35.91R (660t, 94.02%)` / `EC3 -55.60R (661t, 92.18%)` / **`EC4 -18.66R (609t, z=-0.48, 95.79%, ΔΔRS=+0.0015)`**。
- **Step 3B 流式 `K=1`（`All_10TF`）**：
  - `IndepTF`：`V2 StepBE EC4 -9.09R (DD 57.34->69.63R)` / `Wait3R EC4 -11.37R (DD 71.88->83.32R, re 21t/+11.92R)`；`C8 StepBE EC4 -31.54R (re 359t/-15.34R, drop 62t/+14.96R)` / `Wait3R EC4 -26.83R (DD 104.25->94.18R, Eq15 +59.50%->+63.59%, re 403t/+23.47R, drop 124t/+40.63R)`。
  - `SharedK1` (`All_10TF Wait3R`)：**`C8 Base +146.67R -> EC4 +172.37R (DD 52.65->46.22R, Eq15 +29.69%)` / `EC2 +178.14R` / `EC3 +173.80R (DD 36.08R, Eq15 +38.36%)`**；**`V2 Base +185.37R -> EC3 +212.11R (DD 53.78R, Eq15 +31.40%)` / `EC4 +199.48R`**。
- **分周期亮点与亏损集中**：
  - **`C8 3m`（`S-0744` 原生超短场景）显著双正向**：`Wait3R Base +83.85R (DD 55.57R, Eq15 +12.01%)` → **`EC2 +105.05R (+21.20R, DD 39.78R, Eq15 +21.02%)`**、`EC4 +100.21R (+16.36R, DD 41.08R, Eq15 +19.42%)`、`EC1 +99.37R (+15.52R)`；`StepBE Base +61.48R` → **`EC4 +69.94R (+8.46R, 配对 +14.81R, z=+1.49)`**。
  - **主要拖累**：`C8 10m EC4 -42.09R (StepBE) / -22.88R (Wait3R)`、`C8 30m W3 EC4 -29.39R`、`V2 15m StepBE -6.59R`。

## 5. 作废路线与下一步可行动作
- **再次证实边界**：即使加严到 `k<=6 & <3R`（`EC4`），在 `10m~30m` 上 `100%` 市价全平仍会伤及原本盈利的早段爆发突破单，不能作为跨周期通用平仓规则上线。
- **下一步可行收敛方向（待 ZPJ 决定）**：
  1. 仅在 **`3m` 超短周期**（对应 `S-0744` 与 `C8 3m EC2/EC4` 强正向表现）做独立分周期配置与前向/样本外可行性评估；
  2. 或改 `100%` 全平为 **选项 2：`CX4_RatchetBar`（不直接市价全平，改推保本/防撤棘轮或半仓落袋 + 半仓沿轨道吊灯）**。
