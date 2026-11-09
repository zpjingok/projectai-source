# 对话归档：LiveMonitor 1236 条信号泛滥解剖与 Run 43 (`S4B_pure_sync`) 对齐修复

- **日期**：2026-11-07
- **对话 ID**：`865cf545-8e01-4e50-9aa4-91e85d3be2f3`
- **涉及市场/品种**：天勤 15 主力加权指数（重点解剖焦煤加权指数 `KQ.i@DCE.jm` `30m -> 5m`）
- **涉及代码与文档**：
  - [`live_monitor/fractal_detector.py`](../../live_monitor/fractal_detector.py)
  - [`live_monitor/monitor_daemon.py`](../../live_monitor/monitor_daemon.py)
  - [`live_monitor/paper_ledger.py`](../../live_monitor/paper_ledger.py)
  - [`e08_backtest/runs/2026-11-06_43_横盘过滤与MFE离场解剖_antigravity/run.py`](../../e08_backtest/runs/2026-11-06_43_横盘过滤与MFE离场解剖_antigravity/run.py)

---

## 一、 用户问题与盘面异常案例

用户将 `Run 43` 接入研究台 `e08-live monitor` 后，发现生成了 **1,236 个信号**，且部分信号肉眼看并非合格入场点。用户举出具体反例要求解剖底层入场逻辑：
- **反例信号**：`⚡ 敏捷狙击 · 30m -> 5m | 做多 LONG | 焦煤加权指数 (KQ.i@DCE.jm) · 5m | 信号柱：2026-11-06 22:05 @ 1397.9 | 极窄结构止损：1394.45（风险仅 3.45 点）`
- **用户观察**：5m 正在下跌，还没有恢复涨势，为什么会触发做多？并进一步询问应修改 `Run 43` 还是修改 `live_monitor`。

---

## 二、 根本原因解剖（当时当下真实数据还原）

提取快照 [`FP_KQ_i_DCE_jm_30m_5m_1794002700_long.json`](../../live_monitor/state/snapshots/) 与 30m/5m 历史数据核对，发现 3 处工程落地偏差：

### 1. 盘面事实：5m 正处于连阴急跌中
- `21:45` 见高点 `1415.2` 后，5m 连续拉出阴线：
  - `21:55`：`1409.2 -> 1406.9`（跌破 5m `MA3/MA5`）
  - `22:00`：`1406.9 -> 1399.8`（单根大阴线跌 7.1 点，`MA3` 死叉 `MA5`，跌破 `MA10`）
  - `22:05`（信号柱）：`O: 1399.8, H: 1400.1, L: 1396.9, C: 1397.9`（继续下跌 1.9 点的阴线，`MA3=1401.53`、`MA5=1404.46` 加速向下，收盘压在 `MA3/5/10` 下方）。
- 该信号内部诊断记录为：`"pure_wick_trig": true, "pure_sync_trig": false`——**并未通过 5m 均线谷底共振拐头（`pure_sync_trig = False`），完全是由 `pure_wick_trig` 旁路放行的**。

### 2. 三大代码漏洞
1. **漏洞 1：`pure_wick_trig` 的 K 线收盘分位算式笔误（恒成立漏洞）**
   - 代码写为 `cm >= (hm + lm) * 0.45`（做多）与 `cm <= (hm + lm) * 0.55`（做空）。
   - 由于 `hm + lm ≈ 2 * mid_price`，`(hm + lm) * 0.45 ≈ 0.90 * mid_price`（在焦煤 1400 点时等于 `1258.65`），导致后半句 **100% 恒成立**。
   - `22:05` 实际上是一根收盘在全柱底部 `31.25%` 分位（`(1397.9 - 1396.9) / 3.2 = 31.25%`）的下跌阴线，仅因下影线 `1.0 / 3.2 = 31.25% >= 25%` 就被误判为“探刺拒止好 K”。
2. **漏洞 2：`live_monitor` 选用了宽泛的 `S5_dual_union` 而非 `Run 43` 真正高分的 `S4B_pure_sync`**
   - `Run 42 / 43` 单变量消融已证实：`S4B_pure_sync`（纯多 MA 谷底共振拐头 + 顺势阳线突破微观 `MA5`）是高胜率、高盈亏比的核心方案（棕榈油 `120m->10m` PF `3.40`，`DCE.p2701` PF `2.75`）；而混入 `or pure_wick_trig` 的 `S5_dual_union` 会掺入近 80% 均线未拐头的抢跑单。
   - 原 `live_monitor/fractal_detector.py` 使用了 `trigger = pure_wick_trig or pure_sync_trig`，导致 1,217 条跨周期信号中 **944 条（77.6%）** 为无均线拐头的纯影线单。
3. **漏洞 3：`monitor_daemon.py` 漏掉了 `Run 43` 的同宏观柱去重、微观 6 根冷却与逐柱持仓更新**
   - `Run 43` 的 `run.py` 具有：① 每根大周期 K 线触发 1 次即 `break`；② 微观冷却 `idx_m - last_micro_idx >= 6`；③ `Safe_Pyramiding` 保本前不叠单。
   - 原 `monitor_daemon.py` 在回放跨周期信号时既未做同宏观柱 `break` 和 6 根冷却，也未在循环内调用 `update_open_positions_for_slot`，导致焦煤 `22:05 ~ 22:25` 连续 5 根 5m 阴线连发 5 张做多信号卡，且跨周期虚拟持仓永远卡在 `0.00%` 未平仓状态。

---

## 三、 终极根治方案：插件化直通架构 (`run_strategy_adapter.py`) 与 100% 逐笔对账验证

用户进一步指出核心痛点：
1. 若从 `Run 43 -> Monitor` 存在手工抄写实现偏差，会导致图形复现失真，进而误导后续策略进化方向；
2. 未来策略还会持续进化为 `Run 44`、`Run 45` 等，如果每次进化都要去修改 `Monitor` 将陷入无休止的重复维护；
3. 同时需要确保改造后的 `live_monitor` 依然能用于**每天盘中 5 分钟实时行情监控**。

### 1. 逐行审计暴露的 5 处残留实现偏差（双份手抄代码的固有隐患）
1. **回看窗口不一致**：`Run 43` 使用 `RESONANCE_LOOKBACK = 6`，原 `fractal_detector.py` 写成了 `8`；
2. **品种 `tick_size` 不一致**：`Run 43` 按品种使用真实最小变动价位（如棕榈油 `2.0`、焦煤 `0.5`、碳酸锂 `50.0`），原 `fractal_detector.py` 全品种写死 `1.0`；
3. **最大持仓时间上限缺失**：`Run 43` 设有 `hold_bars_max = 48` 根小周期 K 线到期平仓，原 `paper_ledger.py` 无时间上限；
4. **旧版单周期信号混入抢槽**：原 `monitor_daemon.py` 同时跑旧版单周期 `evaluate_bar_index` 并共用持仓槽位；
5. **仓位去重作用域不同**：`Run 43` 按每个 `(symbol, macro_tf, micro_tf)` 配对独立计算 `Safe_Pyramiding` 与冷却，原 `paper_ledger.py` 跨周期混算。

### 2. 插件化直通架构改造（零手抄、零重复维护、实时与回放同源）
1. **新增 [`live_monitor/run_strategy_adapter.py`](../../live_monitor/run_strategy_adapter.py)**：
   - 动态加载 `live_monitor/config.json`（或命令行 `--run 43` / `--run 44` / `--run latest`）指定的 `e08_backtest/runs/.../run.py` 模块；
   - **100% 直接调用 `run.py` 原装函数**（`prepare_series`、`generate_clean_signals`、`simulate_single_exit_trajectory` 与 `Safe_Pyramiding` 组合门控），彻底废除在 `Monitor` 中手抄第二套入场/离场公式的做法；
   - 自动识别截至最新一根已完成 K 线的交易状态：若 `exit_idx == n_micro - 1` 且 `exit_reason == "time"` 且 `bars_held < 48`，则判定为**当前正在持仓中 (`OPEN`)** 并实时计算浮盈、MFE 与移动止损位；否则判定为**历史已平仓 (`CLOSED`)**。
2. **升级 [`live_monitor/monitor_daemon.py`](../../live_monitor/monitor_daemon.py) 与 [`live_monitor/config.json`](../../live_monitor/config.json)**：
   - 无论是盘后看图回放（`--replay-local`），还是每天盘中每 5 分钟实时巡检（`--source local` 本地实时库 / `--source tq` 天勤实时流），全部统一调用 `sync_all_pairs_with_run_engine`；
   - 支持命令行一键切换任意历史或未来版本：`python3 live_monitor/monitor_daemon.py --replay-local --run 44`，未来进化到 `Run 44`、`Run 45` 时 `live_monitor` 零代码修改；
   - 自动保留用户在研究台上已标记的 `reviewed`、`review_note`、`saved_sample_id` 复盘状态。
3. **新增 [`live_monitor/test_live_monitor.py`](../../live_monitor/test_live_monitor.py) 100% 逐笔对账单测 (`test_run43_bit_for_bit_parity`)**：
   - 将 `Run 43` 原生回测输出与 `run_strategy_adapter` 输出做逐笔比对，强制断言成交笔数、信号时间戳、入场价、初始 `1R` 风险点数、实现 `R` 倍数 100% 完全一致（测试全部通过）。
