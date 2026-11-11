# 2026-11-10 Run 66 / Run 67 复验更正与 D-56 影子账本核对落地（antigravity）

## 1. D-56 组合影子纸面账本核对与严格因果版 `X-CH3`（`live_monitor/`）
- **严格因果版 `X-CH3`**：在 [`live_monitor/shadow_exit_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_exit_ledger.py) 中，当浮盈 `>= 3.0R` 时，于当前 K 线 `cur_i` 收盘后用 `A_m[cur_i]` 计算 `new_sl = best_p ± 3*ATR` 并记录 `breakeven_idx`，**下一根 K 线（`cur_i + 1`）起才按新止损生效，同根不按新止损离场（移除 `sl_intrabar_retrace`）**。
- **组合账本对齐 `D-56`（[`live_monitor/shadow_strategy_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_strategy_ledger.py)、[`live_monitor/state/shadow_strategy_ledgers.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/shadow_strategy_ledgers.json)）**：
  - **主账本 `PORT_Core3_XCH3_Cap7`**：`Run48_Base + P-G120 + P-H05` 分仓 × 严格因果 `X-CH3` × 封顶 7 笔（2026-11-09 起前向：已平 `11` 笔，在途 `0` 笔，峰值 `5` 笔，`-7.68R`；Rolling900：已平 `437` 笔，峰值 `7` 笔，跳过 `157` 笔，扣 2t **`+212.73R`**，较 `PORT_Core3_X0_Cap7` 多 `+99.84R`）。
  - **对照账本 `PORT_Core3_X0_Cap7`**：`Run48_Base + P-G120 + P-H05` 分仓 × `X-0` × 封顶 7 笔（前向：已平 `14` 笔，在途 `1` 笔，峰值 `6` 笔，`-14.06R`；Rolling900：已平 `570` 笔，峰值 `7` 笔，跳过 `115` 笔，扣 2t **`+112.89R`**）。
  - **诊断参考账本（不含 `X-M20`）**：`PORT_Core3_XCH3_Uncapped`（Rolling900 `+330.95R`）、`PORT_Core3_X0_Uncapped`（`+138.05R`）、`PORT_R48_G120_XCH3_Cap7`（`+247.94R`）、`PORT_R48_G120_X0_Cap7`（`+107.90R`）。`X-M20` 已从组合影子账本中剔除。

## 2. 封顶 7 笔同时刻信号先后顺序写死
- 在 [`live_monitor/shadow_strategy_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_strategy_ledger.py) 中定义 `STRATEGY_PRIORITY_ORDER = {"Run48_Base": 0, "P-G120": 1, "P-H05": 2, "P-DRL": 3}`，排序键固定为 `(entry_close_ts, strategy_order, symbol, pair, side)`。

## 3. 监控守护进程恢复常驻与轮询间隔修复
- 修复 [`live_monitor/monitor_daemon.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/monitor_daemon.py) 第 584 行 `wait_sec = seconds_until_next_5m_boundary(align_sec)`，并启动常驻守护进程 `live_monitor/monitor_daemon.py --source local`（`mode: local_live_daemon`）；`heartbeat.json` 与 `positions.json` 已更新至 `2026-11-11T16:07+08:00`（当前在途 `3` 笔，已平 `2,625` 笔）。`live_monitor/config.json` 哈希保持 `a3fb45951b97` 未动。

## 4. 修复 `120m->10m` 随机对照跨进程漂移（Run 63 第 3 条）
- 根因：15 品种中唯独 `KQ.i@SHFE.sn` 无静态历史 CSV，且 [`data-collection-route/tianqin/live_collector.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/data-collection-route/tianqin/live_collector.py) 的 `persisted_prefix` 只在启动时初始化一次，每当 8,000 根窗口随新 K 线右移 1 根，交界处（`2026-02-26`）丢失 1 根 K 线。
- 修复：从 `strategy-research-v2/_objects/datasets/v1/sha256/87ca4167...json.gz` 恢复被挤出的 18 根 `10m` K 线，将 `KQ.i@SHFE.sn` 全部 10 个周期（`1m~1d`，`<= 2026-11-02T15:00:00+08:00`）固化为 `market-data/curated/tianqin/KQ.i@SHFE.sn/<tf>/20261101_213417_2275210f_resolution.csv` 并登记入 [`market-data/catalog/tianqin-index.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/market-data/catalog/tianqin-index.json)；同时修复 `live_collector.py` 在窗口滑动时自动将左端滑出 K 线并入 `persisted_prefix`（上限扩至 `50,000` 根）。
