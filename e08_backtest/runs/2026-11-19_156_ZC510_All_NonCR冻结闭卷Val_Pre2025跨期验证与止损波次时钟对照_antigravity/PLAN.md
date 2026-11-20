# Run 156 方案（正式闭卷验证轮）：冻结 `ZC510_Curv_All + NonCR` 国内 `Val_Pre2025` 跨期验证（含 `2023~2024` 同步窗与止损 / 波次 / 48 根 / 固定止盈对照）

- **Run ID**：`156`（正式闭卷验证轮，非 `explore`）
- **目录**：`e08_backtest/runs/2026-11-19_156_ZC510_All_NonCR冻结闭卷Val_Pre2025跨期验证与止损波次时钟对照_antigravity/`
- **数据截点（`D-61` 钉死）**：`DATA_CUTOFF = "2026-11-20T02:00:00+08:00"`
- **切分边界**：
  - `DESIGN_START = "2025-01-01T00:00:00+08:00"`（`VAL_END_TS = DESIGN_START_TS - 1`，即 `2024-12-31T23:59:59+08:00`）
  - `VAL_2023_START = "2023-01-01T00:00:00+08:00"`
- **检验段查看次数与禁碰红线**：
  - **`Val_Look_Count_Increment = 1`**（ZPJ 2026-11-19 授权按 Run 155 预登记冻结，对 `ZC510_Curv_All + NonCR` 线首次正式拆封国内 `Val_Pre2025`；历史记录透明标明：Run 122 曾为 D-61 线拆封 1 次，Run 143/144/146 曾对 15m/30m Pre2025 准样本外累计查看 3 次）。
  - **`MT4_Look_Count_Increment = 0`**（严禁读取或改写任何 MT4 数据与 `MT4_RUN_REGISTRY.md`）。
  - **禁止事后改判**：严禁看过 `Val_Pre2025` 结果后调整任何参数或更改主判准；以下 `V03~V10` 对照组仅用于事前设计的单变量归因诊断——若主候选 `V01` 未过线而某对照更佳，必须如实记 `V01` 证伪并另立新设计轮研究，严禁把对照追认为通过本次闭卷验证。
  - **不动红线**：不修改任何历史 run 文件夹（含 Run 154、Run 155、`MT4-005`）、不修改 `live_monitor/` 实盘/影子配置、不修改 `knowledge/STRATEGY_ROSTER.md`、不执行 `git commit`。

---

## 一、全历史覆盖边界、严格时间截断锁与分段口径

1. **市场与周期**：全 `15` 个国内期货连续合约 `KQ.i@*`（`core_v1.UNIVERSE_INSTRUMENTS`）× 全 `9` 周期（`5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d, 2d`），默认多空镜像对称，沿用 Run 155 `bar_close_ts_strict`（拦截 `2d` 跨周末/长假伪闭合泄漏）。
2. **`Val_Pre2025` (`bar_close_ts_strict < 2025-01-01`) 已知覆盖分布（仅来自只读时间戳元数据，未读任何盈亏）**：
   - `5m / 10m`：`0/15` 品种（无 `2025-01-01` 前数据）；
   - `15m`：`3/15` 品种稀疏覆盖（最早 `2024-07-15`），**单列报告，不混入核心 `6` 周期主检验池**；
   - **`Core6TF` (`30m, 60m, 120m, 240m, 1d, 2d`)**：`15/15` 品种全覆盖（`30m` 自 `2022-08-10`、`60m/120m` 自 `2021-01-11`、`240m/1d/2d` 自 `2016-01-04`）。
3. **物理隔离跨段未来 K 线锁**：
   - 仿真所有 `Val_Pre2025`（`entry_close_ts < DESIGN_START_TS`）交易与随机样本时，传入的序列上界 `max_idx` 硬锁死在最后一根满足 `bar_close_ts_strict < DESIGN_START_TS` 的索引（`val_end_idx = first_des - 1`）。`Val_Pre2025` 持仓物理上零接触 `2025-01-01` 及之后任何 K 线；年末未平仓交易按 `val_end_idx` 收盘价 `end_horizon` 强制结清并单列报告笔数。
   - 仿真 `Design_2025_2026`（`entry_close_ts >= DESIGN_START_TS`）时，保持 `max_idx = n - 1` 与 Run 155 逐笔 0 差复现核验。
4. **4 个严格独立的时间分段**：
   - **`Val_Pre2025_Core6TF`**（`entry_close_ts < 2025-01-01`, `30m..2d`）：**主验收闭卷检验段**；
   - **`Val_2023_2024_Core6TF`**（`2023-01-01 <= entry_close_ts < 2025-01-01`, `30m..2d`）：**与 `MT4-005`（`H3+C1: 2023-01-01 ~ 2024-12-31`）完全同步的 2 年镜像窗**，并单列 `INE.sc`（国内原油）与 `All15_Excl_SC`，直接拆解「2023~2024 震荡环境」vs「MT4 微观结构与止损机制」；
   - **`Val_Pre2023_Core6TF`**（`entry_close_ts < 2023-01-01`, `30m..2d`）：更早多周期历史稳健性检验（`60m..2d` + `30m` 2022 尾段）；
   - **`Design_2025_2026`**（`entry_close_ts >= 2025-01-01`，分 `Core6TF` 与 `All9TF`）：仅用于验证 Run 155 0 差复现与同周期跨期对比。

---

## 二、预登记 `10` 个变体（`2` 主轨 + `8` 单变量诊断对照）

所有入场共用 `scan_zc510_variants`（`ZC510_Curv` 零魔数）与 `r123.compute_river_state_ch`（MA120/168/300），物理止损门控 `G_14t_W25`（全周期 `stop_atr <= 2.5`，`5m..30m` 另卡 `stop_ticks >= 14.0`，`60m..2d` 无下限）。

| 变体 ID | 角色 | 波次 | 大河过滤 | 止损位置 & 门控基准 | 离场机制 |
| :--- | :--- | :---: | :---: | :--- | :--- |
| `V01_Main_All_NonCR_PB_StepBE` | **唯一主验收冻结候选**（Run 155 `V03_All_NonCR` 原版） | `All (wave>=1)` | `NonCR` | `pb_low - 1t` (`G_14t_W25` 按 `pb`) | `StepBE`（`+1.4R/-0.35R`, `+2R/+max(0.15R,2t)`, `>=3R 3ATR`, `48` 根超时） |
| `V02_Main_All_NonCR_PB_Wait3R` | **并列冻结离场轨** | `All (wave>=1)` | `NonCR` | `pb_low - 1t` (`G_14t_W25` 按 `pb`) | `Wait3R`（`>=3R 3ATR` 吊灯 + `48` 根超时） |
| `V03_Ctrl_All_NonCR_Swing8_Paired_StepBE` | 止损对照（严格锁定 `V01` 同入场配对） | `All` | `NonCR` | `Swing[j-8..j]`（仍按 `pb` 过 `G_14t_W25` 保持同集） | `StepBE` |
| `V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE` | 止损对照（独立实盘口径） | `All` | `NonCR` | `Swing[j-8..j]`（按 `Swing8` 自身过 `G_14t_W25`） | `StepBE` |
| `V05_Ctrl_All_NonCR_Swing8_OwnGate_Wait3R` | 止损+离场对照 | `All` | `NonCR` | `Swing[j-8..j]`（按 `Swing8` 自身过 `G_14t_W25`） | `Wait3R` |
| `V06_Ctrl_W1_NonCR_PB_StepBE` | 波次对照（Run 155 `V01b_W1_NonCR`） | `W1 (wave==1)` | `NonCR` | `pb_low - 1t` (`G_14t_W25` 按 `pb`) | `StepBE` |
| `V07_Ctrl_All_NonCR_PB_StepBE_No48` | 去魔法数字 `48` 对照 | `All` | `NonCR` | `pb_low - 1t` (`G_14t_W25` 按 `pb`) | `StepBE_No48`（删 48 根超时，按 `D-64` §3 报 `R/100 bars`） |
| `V08_Ctrl_All_NonCR_PB_Wait3R_No48` | 去魔法数字 `48` 对照（`DX_XCH3`） | `All` | `NonCR` | `pb_low - 1t` (`G_14t_W25` 按 `pb`) | `Wait3R_No48` |
| `V09_Ctrl_All_NonCR_PB_TP2R` | 固定短线止盈对照 | `All` | `NonCR` | `pb_low - 1t` (`G_14t_W25` 按 `pb`) | `TP2R`（固定 `2.0R` 止盈，无 StepBE/吊灯，同 K 先止损，保留 `48` 根超时） |
| `V10_Ctrl_All_NoRiver_PB_StepBE` | 大河过滤消融对照 | `All` | `NoRiver` | `pb_low - 1t` (`G_14t_W25` 按 `pb`) | `StepBE` |

---

## 三、跑前预测、P0 硬核验与验收标准（`AGENTS.md` + `D-70`）

1. **P0 硬前置核验（全 `0` 差方有效）**：
   - `2d` 严格闭合时间戳稽核（`strict_close_ts_leaks == 0`, `strict_non_monotonic == 0`, `missing_metadata == 0`）；
   - `30` 点随机截断（`ZC510_Curv`、`river_state`、`_drawer_ma60_side`、`causal_swing_stop` 全 `0` 差）；
   - 价格取反镜像对称（入场、大河、抽屉、`Swing8` 全 `0` 差；`5` 种离场模拟器 `StepBE / Wait3R / StepBE_No48 / Wait3R_No48 / TP2R` 镜像误差 `<= 1e-9`）；
   - **`Val_Pre2025` 物理零泄漏硬断言**：全部 `Val` 交易必须满足 `entry_close_ts < DESIGN_START_TS` 且 `exit_close_ts < DESIGN_START_TS`；
   - **Run 155 `Design_2025_2026` 精确复现核验**：`V01 / V02 / V06 / V10` 对 `results_run155.json` 对应项 `raw_n`、`K1 n_trades` 差 `== 0`，`net2t_sum_r` 差 `<= 0.01`；
   - `core_v1` 单元测试 `17/17 OK`。
2. **账户主判准（对象：`V01_Main_All_NonCR_PB_StepBE` 及并列轨 `V02_Main_All_NonCR_PB_Wait3R`）**：
   - 账户 `1,000,000` RMB、`1R = 0.5% = 5,000` RMB、单品种 `K=1`，配同门控同过滤 `20` 种子随机对照与 `D-70` 三区归因。
   - **`PASS_STRONG`**：在 `Val_Pre2025_Core6TF` 与 `Val_2023_2024_Core6TF` 均满足 `K1 >= 30`、`D-57 SumR > 0` 且 `Net_2t SumR > 0`、`Net_2t PF > 1.05`、`Val_Pre2025_Core6TF MaxDD_2t <= 45%`、`>= 4/6` 周期 `2t > 0`，且在 `Val_Pre2025_Core6TF` 相对同过滤随机 `ΔAvgR > 0`（胜种子 `>= 14/20`）。
   - **`PASS_ACCOUNT_ONLY`**：满足上述全部账户盈利、回撤与周期一致性条件，但相对同过滤随机 `ΔAvgR <= 0` 或胜种子 `< 14/20`（说明盈利主要源自顺大河 + 周期漂移，而非 `ZC510` 独有入场超额）。
   - **`MIXED`**：`Val_Pre2025_Core6TF` `Net_2t > 0` 且 `D-57 > 0`，但 `Val_2023_2024` 转负、或 `< 4/6` 周期正、或 `MaxDD_2t > 45%`。
   - **`FAIL`**：`Val_Pre2025_Core6TF` 上 `Net_2t <= 0` 或 `D-57 <= 0`。
3. **归因与机制检验预测**：
   - **归因预测 1（市场 vs 时期）**：若国内 `Val_2023_2024_Core6TF`（包括观察 `INE.sc` 与 `All15_Excl_SC`）保持稳健正收益，则直接证实 `MT4-005` 失败并非「2023~2024 全局无趋势」，而是外盘 24 小时连续微结构/点差/原油箱体所致；反之若国内 `2023~2024` 同步亏损，则说明策略对 `2023~2024` 市场切换敏感。
   - **归因预测 2（`pb_low-1t` vs `Swing8`）**：对比 `V01` vs `V03/V04` 验证在国内样本外是否存在外盘那样的「`pb_low-1t` 被扫、换 `Swing8` 明显反超」现象，抑或国内节奏下紧止损本就能扛住。
   - **归因预测 3（`W1` vs `W2+`）**：在 `Val_Pre2025` 分周期 × 分背景（`WithRiver / Tangle / DrawerA_MA60 / DrawerB_NonMA60`）拆解 `W1` vs `W2+`，检验「哪类背景下可开 `>=2`」是否跨期稳健。
   - **归因预测 4（`48` 根超时 & `TP2R`）**：以 `V07/V08 (No48)` 检验去掉 `48` 根魔法数字后的 `AvgR / MaxDD / R/100 bars` 权衡，并以 `V09 (TP2R)` 检验小/中大周期固定 `2R` 止盈相对奔跑离场的胜负。
