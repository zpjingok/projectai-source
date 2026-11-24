# MT4-007 执行计划：Run 191 独立双轨 S 弯引擎（`Track1_B4` / `Track2_b5` / `Combo_Base`）MT4 `H3 + C1` 跨市场验证

> 依据 `AGENTS.md`、`D-69`、`D-70`、`D-72` 与 Run 191（[`scurve_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/scurve_dual_track_engine.py), `sha12=79686f491857`）：将国内 `Design_2025_2026` 阶段收敛定稿的纯 OHLC+SMA 独立双轨 S 弯引擎，**零调参**移植至 MT4 已开启的两个历史窗口（`H3 + C1`, `2023-01-01 ~ 2024-12-31`）做与 `MT4-006` 严格 `1`-to-`1` 同构跨市场验证。

---

## 一、弹匣硬件锁与评测范围

1. **硬件 Vault 锁（`D-69`）**：
   - 严格复用 `mt4_001_single_tf_2023_2024_validation.py:load_mt4_bars_locked(sym, tf)`（SQLite 只读连接 + `bar_time_server_text <= '2024-12-31 23:59:59'` 查询层硬锁 + 最多 `600` 根 `< 2023-01-01` K 线仅作 MA/ATR 预热，严禁在 `2023-01-01` 前或 `2024-12-31 23:59:59` 后发单）。
   - 仅复用已开启的两个历史窗口（结案后仅增记此两格 `Look_Count`）：
     - **`H3`**：`2023-01-01 ~ 2024-06-30`（`Look_Count: 6 -> 7`）
     - **`C1`**：`2024-07-01 ~ 2024-12-31`（`Look_Count: 6 -> 7`）
   - **`H1 / H2 / C2 / C3 / C4 / C5`** 严格保持 SQLite 硬锁封存状态（`Look_Count = 0`，零接触）。
2. **品种与真实成本基准（`m1.MT4_SPECS`）**：
   - **`XAUUSD`（黄金）**：`tick = 0.10`，`Net_2t = 0.20`，`Net_Harsh = 0.35`
   - **`OILUSD`（原油）**：`tick = 0.015`，`Net_2t = 0.030`，`Net_Harsh = 0.050`
   - **`USDCNH`（离岸人民币，独立分栏）**：`tick = 0.00015`，`Net_2t = 0.00030`，`Net_Harsh = 0.00050`
   - 主报 **`XAU_OIL`** 商品组合及分品种 **`XAUUSD`** / **`OILUSD`**；`USDCNH` 与 `All3` 独立列出，不混入 `XAU_OIL` 主结论。
   - **止损与尺度精确对齐**：复用 Run 172/191 统一止损公式 `compute_unified_stop`（回撤极值 `min(low[t_pk:j+1]) - tick` / `max(high[t_pk:j+1]) + tick`，最小风控距离 `>= 2 * tick`），直接读取 `m1.MT4_SPECS[sym]["tick"]`。
3. **周期与账户口径**：
   - 全 6 个 MT4 原生研究周期：`5m, 15m, 30m, 60m, 240m, 1d`（排除 `1m`）。
   - 汇总视图：`All6TF (5m~1d)`、`MTF_4TF (30m~1d)`、`Focus_4TF (5m~60m)`、`Macro_2TF (240m/1d)`。
   - 账户口径：`1,000,000` 本金，`1R = 0.5% = 5,000`，同时输出 **单周期独立 `K=1` 汇总 (`IndepTF_Sum`)** 与 **同品种共享 `K=1` 高周期优先 (`SharedK1`)**。

---

## 二、被测 6 模型（双刻度严格分池）× 双门槛 × 双离场

> **已淘汰项严禁混入**：依据 Run 190 / Run 191 实证定稿结论，剔除 `AP1` 五律及全部 `V4.7` 新增原语（`P1..P4`）；**`10/20/35` 与 `5/10/20` 严格分账、永不混池**。

| 均线刻度 | 模型代号 | 来源算子（零参数调整） | 国内 Run 191 主推荐定位 |
| :---: | :--- | :--- | :--- |
| `10/20/35` | **`Track1_B4_10`** | `scan_series_dual_track(..., scale_key="10_20_35")["track1_b4"]` | `Focus` 低回撤稳态加速轨 |
| `10/20/35` | **`Track2_b5_10`** | `scan_series_dual_track(..., scale_key="10_20_35")["track2_b5"]` | `Focus` 广覆盖三线动态承托轨 |
| `10/20/35` | **`Combo_Base_10`** | 先过物理门槛（`Stop8t` 或 `U_Gate2_2t`），再因果 `[j-2, j]` 同向同事件去重（`Track1` 优先 `0` > `Track2` 优先 `1`） | **`10/20/35` 主推荐组合** |
| `5/10/20` | **`Track1_B4_5`** | `scan_series_dual_track(..., scale_key="5_10_20")["track1_b4"]` | **`5/10/20` `Focus` 主推荐单轨** |
| `5/10/20` | **`Track2_b5_5`** | `scan_series_dual_track(..., scale_key="5_10_20")["track2_b5"]` | **`5/10/20` `Macro` 主推荐单轨** |
| `5/10/20` | **`Combo_Base_5`** | 先过物理门槛，再因果 `[j-2, j]` 同向同事件去重（`Track1` 优先 `0` > `Track2` 优先 `1`） | `5/10/20` 双轨合流对照 |

- **双物理门槛对照**：
  1. **`Stop8t`**：`stop_ticks >= 8.0`（同 `MT4-006` 基础门槛）。
  2. **`U_Gate2_2t`**：`ATR >= 12.0t, stop >= 12.0t, stop_atr <= 2.5, cr_2t <= 12.0%, act20 >= 0.85`（与 Run 191 国内主门槛及 `MT4-003/005/006` 严格齐尺）。
- **双离场 & 双成本**：统一调用 `mt4_001._sim_mt4_exit`，评测 **`Wait3R` (`XCH3`)** 与 **`StepBE`** 在 **Base (`Net_2t`)** 及 **Harsh (`Net_Harsh`)** 下全套表现（共 `21` 条变体口径）。
- **20 种子同门控随机对照（`Rand_MatchN`）& `D-70` 归因**：匹配同品种、同周期、同物理门槛、同离场、同笔数 `N`，输出 `ΔSumR`、`ΔAvgR`、胜出种子数（`/20`）、`z_seeds` 以及 `BigTrend_Entry / PureSWave_Entry / Chop_Entry` 三区均 R 增量。
- **直接同台对账基准（`MT4-006`）**：直接读取 `MT4-006/results_mt4_006.json` 中的 `F3_Clean`、`F4v2_Clean`、`F4v2_Shl`、`E1_Orig`、`F3_5_10_20` 在 `H3 + C1` 的实测数字做 `1`-to-`1` 同尺横评。

---

## 三、跑前预测与失败标准（Pre-Registered）

1. **准入检验标尺（`XAU_OIL` 主基准）**：
   - `Net_2t SumR > 0`、`Net_Harsh SumR > 0`、`beat_match_20 >= 14/20`、`N >= 30`；
   - 分品种 **`XAUUSD`** 与 **`OILUSD`** 均单独检视（严防黄金单边盈利掩盖原油流血）；
   - **`H3` 与 `C1` 双窗口** 分别报告（检视时间稳健性）。
2. **明确预测**：
   - **`P1`（`10/20/35` `Combo_Base_10` 优于老鸭头基准 `F3_Clean` / 逼近或超越 `E1_Orig`）**：在国内完胜 `F3_Clean_10` 的 `Track1_B4_10` / `Track2_b5_10` / `Combo_Base_10` 在 MT4 `XAU_OIL` 是否真正脱胎换骨（相对 `MT4-006 F3_Clean -70.57R`），并检验 `U_Gate2_2t` 能否过滤掉 `5m/15m` 高点差噪声。
   - **`P2`（`5/10/20` `Track1_B4_5` 跨市场检验）**：检验 Run 191 最高的 `Track1_B4_5`（国内 Focus `+401.00R`）在 MT4 `Focus_4TF` 上是否全品种普适，还是像 `MT4-006 F3_5_10_20` 一样仅靠 `XAUUSD 15m` 单格且在 `OILUSD/USDCNH` 倒挂；另检验 `Track2_b5_5` 在 MT4 `Macro_2TF (240m/1d)` 的笔数是否达到 `>= 30` 笔。
3. **失败判定（绝不事后改尺/调参）**：
   - 若某策略在 `XAU_OIL` 上呈 `Net_2t <= 0` 或 `Net_Harsh < 0`，或虽总正但收益高度集中于单一 `(品种, 周期)` 格而 `OILUSD` / 其他周期普遍失血，或相对 `Rand_MatchN` `ΔMatchR <= 0`，则直接判为未通过全品种 MT4 验证，**绝不调参补丁，绝不解锁 `C2~C5`**。

---

## 四、P0 必检门槛（全部 0 差方允许输出最终报告）

1. **弹匣硬件锁**：全部 `18` 格 `(sym, tf)` 末根与末笔交易开盘时间 `<= 2024-12-31 23:59:59`，无 `2023-01-01` 前发单。
2. **30 点因果截断**：抽样 `XAUUSD 15m` 与 `OILUSD 30m`，对全部 `6` 模型（含先过 `Stop8t` / `U_Gate2_2t` 再因果 `[j-2, j]` 去重的 `Combo_Base_10` 与 `Combo_Base_5`）校验 `30` 个截断点差异 `= 0`。
3. **价格取反镜像对称（`-P`）**：抽样 `XAUUSD 15m` 与 `OILUSD 30m`，对全部 `6` 模型（信号索引、反向 `side`、镜像止损价）及 `m1._sim_mt4_exit`（`StepBE` 与 `XCH3`）校验镜像差异 `= 0`（`<= 0.000000001`）。
4. **`core_v1` 单元测试 & 报告反查**：`core_v1` 全通过（`>= 17` tests `OK`），先落盘 `results_mt4_007.json`，报告数字 `100%` 由 JSON 生成并严格通过 `verify_report_numbers_in_json == (True, [])`。
