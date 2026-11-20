# MT4-005 执行计划：`ZC510_Curv_All + NonCR`（Run 155 唯一建议冻结候选）跨市场验证：`XAUUSD` & `OILUSD` × 全 6 原生周期 (`H3 + C1`)

> 依据 Run 155 (`F-96`)：`ZC510_Curv_All + NonCR`（零常数浅回调二波/多波状态机 + 剔除逆 MA120/168/300 大河逆风）为国内期货 15×9 全市场探索轮唯一建议冻结候选。本轮遵循 `D-69` 与 `D-70`，将其零修改端口移植至 MT4 黄金 (`XAUUSD`) 与原油 (`OILUSD`) 已开启的两个历史窗口 (`H3` + `C1`) 做严格验证，同时对照 MT4 成本敏感门槛（`U2` / `U2H`）、`Wait3R` 离场、关键消融及 `MT4-001/003` 基准。

---

## 一、弹匣硬件锁与评测范围

1. **硬件 Vault 锁（`D-69`）**：
   - 直接复用 `mt4_001_single_tf_2023_2024_validation.py:load_mt4_bars_locked(sym, tf)`（SQLite 只读连接 + `bar_time_server_text <= '2024-12-31 23:59:59'` 查询层硬锁 + `<= 600` 根 `< 2023-01-01` K 线仅用于 MA 暖机，严禁任何 `2023-01-01` 之前或 `2024-12-31 23:59:59` 之后发单）。
   - 仅开启已解锁的两个窗口：
     - **`H3`**：`2023-01-01 ~ 2024-06-30`（`Look_Count: 4 -> 5`）
     - **`C1`**：`2024-07-01 ~ 2024-12-31`（`Look_Count: 4 -> 5`）
   - **`H1 / H2 / C2 / C3 / C4 / C5`** 严格保持封存状态（`Look_Count = 0`，零接触）。
2. **品种与成本基准（`m1.MT4_SPECS`）**：
   - **`XAUUSD`（黄金）**：`tick = 0.10`，`Net_2t = 0.20`，`Net_Harsh = 0.35`
   - **`OILUSD`（原油）**：`tick = 0.015`，`Net_2t = 0.030`，`Net_Harsh = 0.050`
   - 账户口径：`1,000,000` 初始净值，`1R = 0.5% = 5,000`，同品种 K=1（按收盘时刻 + 大周期优先排序）。
3. **周期覆盖**：
   - **全部 6 个 MT4 原生研究周期 (`All6TF`)**：`5m, 15m, 30m, 60m, 240m, 1d`（排除 `1m / W1 / MN1`，与 `MT4-001~004` 口径完全一致；注：`5m` 仅覆盖 `C1` [`2024-07~12`]，`15m` 始于 `2024-02`，`MTF_4TF = (30m, 60m, 240m, 1d)` 覆盖完整两年，脚本同步记录各 `(sym, tf)` 窗口内 `MA300` 有效覆盖率）。

---

## 二、测试公式与 11 变体消融矩阵（零自由度移植，禁止魔改口径）

- **入场核心**：直接调用 `run154_sb1_repro_c1_drawers_tfpair_and_exit_explore.py:scan_zc510_variants(ch, tick, side, min_j=max(idx_2023, 65), resets=prep["resets"])["ZC510_Curv_All"]`（以及 `wave_ord == 1` 子集 `ZC510_Curv_W1`）。
- **大河滤网**：直接调用 `run123.compute_river_state_ch(ch, j, side)`（MA120/168/300 三态：`counter_river_headwind` / `tangle` / `all_aligned_with_river`）。

| 变体 ID | 入场 & 波次 | 大河过滤 | 物理止损 / 摩擦门槛 | 离场策略 | 对应随机控制池 | 定位说明 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`V01_ZC510_All_NonCR_G14tW25_StepBE`** | `ZC510_Curv_All` (`wave>=1`) | `NonCR` | `G_14t_W25` (`<=2.5 ATR`, 小周期 `>=14t`) | `StepBE` | `ZC_NonCR_G14t` | **主冻结候选（Run 155 100% 原版）** |
| **`V02_ZC510_All_NonCR_G14tW25_Wait3R`** | `ZC510_Curv_All` | `NonCR` | `G_14t_W25` | `Wait3R` (`XCH3`) | `ZC_NonCR_G14t` | 固定入场离场敏感性 |
| **`V03_ZC510_All_NonCR_U2_StepBE`** | `ZC510_Curv_All` | `NonCR` | `U_Gate2_2t` (`cost_2t/risk <= 12%`) | `StepBE` | `ZC_NonCR_U2` | MT4 2t 成本敏感门槛 |
| **`V04_ZC510_All_NonCR_U2_Wait3R`** | `ZC510_Curv_All` | `NonCR` | `U_Gate2_2t` | `Wait3R` (`XCH3`) | `ZC_NonCR_U2` | MT4 `U2` + `Wait3R` 组合 |
| **`V05_ZC510_All_NonCR_U2H_StepBE`** | `ZC510_Curv_All` | `NonCR` | `U_Gate2_Harsh` (`cost_harsh/risk <= 12%`) | `StepBE` | `ZC_NonCR_U2H` | MT4 Harsh 点差敏感门槛 |
| **`V06_ZC510_All_NonCR_U2H_Wait3R`** | `ZC510_Curv_All` | `NonCR` | `U_Gate2_Harsh` | `Wait3R` (`XCH3`) | `ZC_NonCR_U2H` | MT4 `U2H` + `Wait3R` 组合 |
| **`V07_ZC510_All_NoRiver_G14tW25_StepBE`** | `ZC510_Curv_All` | `NoRiver` (全放) | `G_14t_W25` | `StepBE` | `ZC_NoRiver_G14t` | 消融：检验 `NonCR` 在 MT4 的净贡献 |
| **`V08_ZC510_All_WithRiver_G14tW25_StepBE`** | `ZC510_Curv_All` | `WithRiver` | `G_14t_W25` | `StepBE` | `ZC_WithRiver_G14t` | 消融：严顺大河 vs 放行缠绕区 `NonCR` |
| **`V09_ZC510_W1_NonCR_G14tW25_StepBE`** | `ZC510_Curv_W1` (`wave==1`) | `NonCR` | `G_14t_W25` | `StepBE` | `ZC_NonCR_G14t` | 消融：仅首波 vs `All` 多波次 |
| **`B01_Old23_WTA_E0_U2`** | `#23 WTA-E0` | `WT_A + ~ZC3T` | `U_Gate2_2t` | `StepBE` | `Old23_U2` | 基准：`MT4-003` 黄金最强对照 (0差复现) |
| **`B02_ZP_SubV_StepBE`** | `ZP_SubV` | `NonCR` | `>=14t` (小周期) | `StepBE` | `Base_G0` | 基准：`MT4-001/003` 原版基准 (0差复现) |

> 随机对照说明：每个策略都对比**相同大河过滤 + 相同止损门槛 + 相同离场 + 同笔数 `20` 种子 `Rand_MatchN`**，把"行情环境/滤网红利"与"ZC510 入场择时增量"严格剥离。同时输出 `Shared-Sym K=1`（高周期优先）与 Run-155 可比口径 `IndepTF_Sum`（单周期独立 K=1 汇总）双账户视角，逐品种（`XAUUSD`, `OILUSD`, `XAU_OIL`）与逐周期（`5m~1d`）全部独立汇报，并附 `D-70` 入场位置三区归因（`BigTrend_Entry` / `PureSWave_Entry` / `Chop_Entry`）。

---

## 三、跑前预测与失败标准（Pre-Registered）

- **`P1`（原生端口泛化性）**：国内有效的 `V01_ZC510_All_NonCR_G14tW25_StepBE` 移至 `XAU_OIL` 时，由于 MT4 `14t` 门槛在小周期仅代表约 `14%`（`2t`）~`25%`（`Harsh`）点差占比，`5m/15m` 摩擦压力会比国内期货更重；需检验 `V01` 在 `All6TF` 与 `MTF_4TF` 上能否保持正 `Net_2t` 与正 `ΔAvgR (beat >= 14/20)`。
- **`P2`（低摩擦门槛与离场调节）**：`U_Gate2_2t (V03)` / `U_Gate2_Harsh (V05)` 滤掉高成本窄止损单后，以及改用 `Wait3R` (`V02/V04/V06`) 后，期望与 `Harsh` 留存率应显著高于 `V01`，需观察是否伤及 `ΔvsRand` 择时边际。
- **`P3`（国内机制一致性）**：Run 155 的三条核心经验（`NonCR > NoRiver`、`All > W1`、`NonCR > WithRiver`）是否在 `XAUUSD` 与 `OILUSD` 上同样成立。
- **`P4`（品种/窗口/方向对称性 & 基准对比）**：检验在 `OILUSD`（此前 `Old23` 与 `M3T` 在原油均深亏）及 `XAUUSD`、`H3` vs `C1`、`Long` vs `Short` 上的表现分布；并与 `B01_Old23_WTA_E0_U2`（`MT4-003` 中 `XAUUSD +67.2R`、`XAU_OIL -50.1R`）直接对比。
- **失败判定标准**：若 `V01` 与 `V03/V05` 在 `XAU_OIL`（无论是 `All6TF` 还是 `MTF_4TF`）上均呈 `Net_2t <= 0` 且相对同过滤同门控随机无稳定正增量（`ΔAvgR <= 0` 或胜场 `< 12/20`），或一旦进入 `OILUSD` / `Harsh` 成本即全面溃败，则如实记为跨市场负面/分化证据，**绝不看图倒推调参，绝不触碰 `C2~C5`**。

---

## 四、P0 必检门槛（全部 0 差方允许出报告）

1. SQLite 硬锁检查：全部 12 格 `max_ts <= 2024-12-31 23:59:59`，零 `2023-01-01` 前及 `2024-12-31` 后交易。
2. 30 点因果截断检查（`XAUUSD 15m` & `OILUSD 30m`）：`ZC510_Curv_All` + `compute_river_state_ch` + `active20` 截断差异 `= 0`。
3. 价格取反镜像对称检查（`XAUUSD 15m` & `OILUSD 30m`）：入场、大河、以及 `StepBE / Wait3R` 模拟器差异 `= 0`（`<= 1e-9`）。
4. 离场模拟器一致校验：`m1._sim_mt4_exit` (`StepBE` / `XCH3`) 与 `r147.sim_worktype_b_causal` (`StepBE` / `Wait3R`) 在 50 个抽样信号上误差 `<= 1e-12`。
5. `MT4-003` 基准复现校验：`B01_Old23_WTA_E0_U2` 与 `B02_ZP_SubV_StepBE` 在全部 12 个 `(sym, tf)` 格上 `max_trade_diff = 0`, `max_sum2t_diff <= 0.01`。
6. `core_v1` 单元测试全部通过（`>= 17` tests `OK`），报告数字通过 `core.verify_report_numbers_in_json` `100%` 反查。
