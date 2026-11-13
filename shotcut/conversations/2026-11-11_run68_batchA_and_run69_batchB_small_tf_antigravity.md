# 2026-11-11 小周期测试 A 批（Run 68）与 B 批（Run 69）执行记录 · antigravity

## 1. 决定与登记
- 按 [`knowledge/TEST_PLAN_2026-11-11_small_tf.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/TEST_PLAN_2026-11-11_small_tf.md) 分两批登记与执行：
  - [`e08_backtest/runs/RUN_REGISTRY.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md)：登记 `Run 68`（A 批：跨 `k=1..6` 级下钻离场 18 格全矩阵与环境稳健性检验）与 `Run 69`（B 批：`3m~15m` 单图三档齿轮、新小周期对与止损 Tick 分档检验）。
  - [`strategy-research-v2/MR-模型复盘/hypotheses.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/hypotheses.json)：预先原样写入 `H-13`（A 批，测后更新为 `falsified`）与 `H-14`（B 批，测后更新为 `partially_supported`）。
  - 钉死数据截点 `2026-11-10T15:00:00+08:00`，底座固定 `core_v1.0.0`。

## 2. A 批结果（Run 68）
- 路径：[`e08_backtest/runs/2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity/)（`run.py` sha256 `35a3be06df93`）。
- 防偷看与数字核验：抽检 `44` 笔离场锚定截断（并将离场时刻未收盘父周期 K 的 H/L/C 篡改为极端值），不一致 `0` 处，变异捕获 `44/44`；`verify_report_numbers_in_json: ok=True, missing=[]`。
- 核心数字：
  - 54 个单格版本（3 候选 × 18 格）与 36 个按降 `k=1..6` 级合并版本全部未过 `z >= 3.0`（最高仅 `X-CH3__A3_H12_A__k5` 的 `z = +0.46`）。
  - `X-0` 下按 `k=1` 合并（`1,020` 笔可测）：`A1 (H-10 X3)` 改判 `204` 笔，扣 2t 净差 `-80.06R (z=-2.61)`，砍掉 `45/61` 笔 `>=3R` 大单（`-121.02R`）；`A2 (休市前落袋)` 改判 `459` 笔，净差 `-71.71R (z=-2.17)`，砍掉 `49/61` 笔大单（`-162.87R`）；`A3 (H-12 A)` 改判 `65` 笔，净差 `-0.46R (z=-0.02)`。
  - 严格因果 `X-CH3` 下按 `k=1` 合并（`1,020` 笔可测）：`A1` 改判 `320` 笔，扣 2t 净差 `-117.14R (z=-1.84)`，砍掉 `81/127` 笔 `>=3R` 大单（大单少赚 `-356.14R`，非大单救回 `+239.00R`）；`A2` 改判 `459` 笔，净差 `-218.65R (z=-2.45)`，砍掉 `109/127` 笔大单（`-548.87R`）；`A3` 改判 `87` 笔，净差 `-8.64R (z=-0.29)`。

## 3. B 批结果（Run 69）与影子账本 `P-G10m`
- 路径：[`e08_backtest/runs/2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity/)（`run.py` sha256 `49398f8816c1`）。
- 防偷看与数字核验：`SHFE.sn 15m` 截点 `cut_idx=4034` 前 `152` 笔信号截断重算不一致 `0` 处，变异捕获 `1/1`；`verify_report_numbers_in_json: ok=True, missing=[]`。
- 核心数字：
  - **B3 止损 Tick 分档**：`B1` 单图齿轮 `<8t` 占 `28.3%~28.6%`，在 `X-0` 下扣 2t 净亏 `-1,653.11R (-0.380R/笔)`、在 `X-CH3` 下净亏 `-1,253.46R (-0.331R/笔)`；`14~25t` 与 `>25t` 在 `X-CH3` 下净赚 `+384.41R (+0.144R/笔)` 与 `+390.70R (+0.102R/笔)`。`B2` 四个小周期分形对 `<8t` 占 `47.5%~47.7%`，加 `Stop>=14t` 后随机 `z <= +0.67`，全部未过。
  - **B1 全条件过关 1 组（`PASS_ALL`）**：`Single:10m (Stop>=14t) + 严格因果 X-CH3`（`1,829` 笔，`2025-05-27~2026-11-10`），扣 1t `+348.33R (+0.190R)`，扣 2t `+287.39R (+0.157R)`，标准同环境随机 `z = +2.16`（`-0.027R`），同加 `>=14t` 随机 `z = +2.20`（`+0.026R`），反手 `-12.39R`；三项换环境全正（`P1 +67.73R / P2 +86.00R / P3 +133.66R`，`240m_Trend +6.46R / 240m_Range +280.94R`，`9/15` 品种为正，未见 11 品种 `+115.03R`，纯盲测 7 品种 `+152.34R`）。
  - **独立影子账本 `P-G10m`**：已在 [`live_monitor/shadow_strategy_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_strategy_ledger.py) 与 [`live_monitor/state/shadow_strategy_ledgers.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/shadow_strategy_ledgers.json) 落地（2026-11-09 起前向已平 `16/100` 笔，Rolling900 `242` 笔 `+28.96R` / `+34.67R`），未改动 `live_monitor/config.json`。

## 4. 下一步
- 交 Claude 复验 Run 68 与 Run 69。
