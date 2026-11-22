# MT4-006 执行计划：Run 173 老鸭头 5 策略（`F3_Clean`, `F4v2_Clean`, `F4v2_Shl`, `E1`, `F3_5_10_20`）MT4 `H3 + C1` 跨市场验证

> 依据 `AGENTS.md`、`D-69`、`D-70` 与 Run 173 / `live_monitor/incubator/strategies/_duckhead_core.py`：将国内 `Design_2025_2026` 阶段跑出的 5 条纯 SMA 老鸭头预备役独立轨，零调参移植至 MT4 已开启的两个历史窗口（`H3 + C1`, `2023-01-01 ~ 2024-12-31`）做跨市场验证。

---

## 一、弹匣硬件锁与评测范围

1. **硬件 Vault 锁（`D-69`）**：
   - 直接复用 `mt4_001_single_tf_2023_2024_validation.py:load_mt4_bars_locked(sym, tf)`（SQLite 只读连接 + `bar_time_server_text <= '2024-12-31 23:59:59'` 查询层硬锁 + 最多 `600` 根 `< 2023-01-01` K 线仅作暖机，严禁在 `2023-01-01` 前或 `2024-12-31 23:59:59` 后发单）。
   - 仅复用已开启的两个窗口：
     - **`H3`**：`2023-01-01 ~ 2024-06-30`（`Look_Count: 5 -> 6`）
     - **`C1`**：`2024-07-01 ~ 2024-12-31`（`Look_Count: 5 -> 6`）
   - **`H1 / H2 / C2 / C3 / C4 / C5`** 严格保持封存状态（`Look_Count = 0`，零接触）。
2. **品种与成本基准（`m1.MT4_SPECS`）**：
   - **`XAUUSD`（黄金）**：`tick = 0.10`，`Net_2t = 0.20`，`Net_Harsh = 0.35`
   - **`OILUSD`（原油）**：`tick = 0.015`，`Net_2t = 0.030`，`Net_Harsh = 0.050`
   - **`USDCNH`（离岸人民币，独立分栏）**：`tick = 0.00015`，`Net_2t = 0.00030`，`Net_Harsh = 0.00050`
   - 主报 **`XAU_OIL`** 商品组合及分品种 **`XAUUSD`** / **`OILUSD`**；`USDCNH` 与 `All3` 独立列出，不混入 `XAU_OIL` 主结论。
   - **重要工程纠偏**：预备役 `_duckhead_core.safe_tick(symbol)` 对未在 `core_v1` 登记的 MT4 品种会回退至 `1.0`，本实验必须显式注入 `MT4_SPECS[sym]["tick"]` 以确保 PinBar 量化、1-tick 止损外扩及 `stop_ticks` 计算在真实报价尺度下精确无误。
3. **周期覆盖**：
   - 全 6 个 MT4 原生研究周期：`5m, 15m, 30m, 60m, 240m, 1d`（排除 `1m`）。
   - 汇总视图：`All6TF (5m~1d)`、`MTF_4TF (30m~1d)`、`Focus_4TF (5m~60m)`、`Macro_2TF (240m/1d)`。
   - 账户口径：`1,000,000` 本金，`1R = 0.5% = 5,000`，同时输出 **单周期独立 `K=1` 汇总 (`IndepTF_Sum`)** 与 **同品种共享 `K=1` 高周期优先 (`SharedK1`)**。

---

## 二、被测 5 策略与双离场 / 双门槛矩阵

| 策略代号 | 均线刻度 | 来源算子（零修改逻辑） | 主离场 | 对照离场 | 预期定位 |
| :--- | :---: | :--- | :---: | :---: | :--- |
| **`F3_Clean`** | `10-20-35` | `scan_f3_clean(..., require_no_old=True)`（含 `g_ms < pk_g`） | `Wait3R` (`XCH3`) | `StepBE` | 首波老鸭头主力 |
| **`F4v2_Clean`** | `10-20-35` | `scan_f4_v2(..., branch="standard", drop_mean_vs_s2=True, require_no_old=True, require_bent=True, require_nostril=True)`（首根去重） | `StepBE` | `Wait3R` | 二波/趋势中继 |
| **`F4v2_Shl`** | `10-20-35` | `scan_f4_v2(..., branch="shallow")`（首根去重） | `StepBE` | `Wait3R` | 浅回调/空中加油 |
| **`E1`** | `10-20-35` | `F3_Clean` 在 `[j-2..j]` 内获原版 `F4_v2(drop_mean_vs_s2=False)` 严格确认 | `Wait3R` | `StepBE` | 因果强共振精选 |
| **`F3_5_10_20`** | `5-10-20` | `scan_f3_clean(..., triad=(5,10,20), require_no_old=True)` | `StepBE` | `Wait3R` | 微刻度（重点比 `Macro 240m/1d` vs `Focus 5m~60m`） |

- **双物理门槛对照**：
  1. **`Stop8t`（Run 173 预备役原版口径）**：`stop_ticks >= 8.0`（无上限 `ATR` 与点差占比过滤）。
  2. **`U_Gate2_2t`（MT4-003/005 同分母低摩擦口径）**：`ATR >= 8t, stop >= 12t, stop <= 2.5 ATR, cr_2t <= 12%, act20 >= 85%`。
  - 注：统一使用 `mt4_001._sim_mt4_exit` 计算 **Base (`Net_2t`)** 与 **Harsh (`Net_Harsh`)** 双成本曲线。
- **20 种子同门控同离场随机对照（`Rand_MatchN`）**：
  - 匹配同品种、同周期、同物理门槛（`Stop8t` 或 `U_Gate2_2t`）、同离场（`Wait3R` 或 `StepBE`）与等笔数 `N`，输出 `ΔSumR`、`ΔAvgR`、胜出种子数（`/20`）与 `z_seeds`。

---

## 三、跑前预测与失败标准（Pre-Registered）

1. **`P1`（`F3_Clean / F4v2_Clean / F4v2_Shl / E1` 跨市场泛化）**：在 `XAU_OIL` 上，不带大河过滤的纯 `Stop8t` 门槛在 `5m/15m` 可能受 MT4 点差与无大周期滤网噪声拖累，需检验 `Stop8t` 与 `U_Gate2_2t` 下各策略能否取得正 `Net_2t` / `Net_Harsh`、且在 `H3` 与 `C1` 双窗口保持正期望并跑赢 `Rand_MatchN`（`beat >= 14/20`）。
2. **`P2`（`5-10-20` 大小周期分化一致性）**：验证 Run 173 在国内期货发现的“中小周期（`5m~60m`）全负、大周期（`240m/1d`）强正”规律是否在 MT4 `XAU_OIL` 上重现；同时警惕 `240m/1d` 笔数是否达到 `>= 30` 笔验收下限。
3. **`P3`（离场匹配一致性）**：检验 `F3_Clean` / `E1` 是否仍以 `Wait3R` 优于 `StepBE`、`F4v2_Clean` / `F4v2_Shl` / `F3_5_10_20` 是否仍以 `StepBE` 优于 `Wait3R`。
4. **失败标准**：若某策略在 `XAU_OIL`（无论是 `All6TF` 还是 `MTF_4TF`、`IndepTF_Sum` 还是 `SharedK1`）呈 `Net_2t <= 0` 或 `Net_Harsh <= 0`，或相对同门控随机无正增量（`ΔAvgR <= 0` 或胜出种子 `< 12/20`），或 `H3`/`C1` 单窗严重亏损/样本数远不足 `30` 笔，则如实记为负面/分化证据，**绝不看图倒推调参，绝不触碰 `C2~C5`**。

---

## 四、P0 必检门槛（全部 0 差方允许出报告）

1. **弹匣硬件锁**：全部 `(sym, tf)` 末根与末笔交易开盘时间 `<= 2024-12-31 23:59:59`，无 `2023-01-01` 前发单。
2. **30 点因果截断**：抽样 `XAUUSD 15m` 与 `OILUSD 30m`，对全部 5 条策略扫描结果校验 `30` 个截断点差异 `= 0`。
3. **价格取反镜像对称**：抽样 `XAUUSD 15m` 与 `OILUSD 30m`，对全部 5 条策略入场（索引、方向、止损）及 `StepBE / Wait3R` 模拟器校验镜像差异 `= 0`（`<= 1e-9`）。
4. **`core_v1` 单元测试**：全部通过（`>= 17` tests `OK`），报告数字 100% 由 JSON 生成并经反查脚本核验。
