# 2026-11-26 会话纪要：live_monitor 监控守护进程 CPU 满载过热根因与治理

## 1. 核心结论与状态
- **核心事实**：Mac 发热确因 `monitor_daemon.py`（原 PID 29243）长期高占用（CPU 55%~98%，累计跑满 389 分钟 CPU 时间）所致，`live_collector.py`（采样 87% 在 sleep）主要受其频繁文件锁竞争连带影响。
- **治理结果**：已实施并生效。新监控守护进程（PID `88624`）实测 CPU 已稳定降至 **`0.0%`**（`S` 睡眠态），5 分钟轮询中的单轮核心计算耗时从 ~800 秒骤降至 **~7.7 秒**，其余 292+ 秒均处于零 CPU 深睡。

## 2. 为什么之前改过依然过热（根因定位）
- **上次修改的逻辑**：11月20日引入了“K 线特征签名未变则跳过计算”机制。在**非交易时段**（K 线不更新）该机制生效，CPU 确实为 0%。
- **盘中失效机理**：
  - 盘中每 5 分钟必然会有新 K 线生成。
  - 守护进程原代码在检测到新 K 线后，会在主循环单线程串行执行：
    1. Run 48 核心分形提醒对账：~4.5 秒
    2. 影子出场追踪对账：~3.4 秒
    3. **26 席全市场影子策略账本重算**：~173.7 秒
    4. **17 个 D-73 孵化器预备役插件全量计算并写入 33MB JSON**：~500~600 秒
  - **总耗时达 700~800 秒（约 12~13.3 分钟）**，远超 300 秒（5 分钟）轮询周期。
  - 当一轮刚算完，行情数据早已推进了 2~3 根新 K 线，导致“K 线未变”跳过判断永远不成立，`sleep` 永远进不去，守护进程陷入 100% CPU 持续无休计算的死循环。

## 3. 落地修改
1. **配置层解耦** ([`live_monitor/config.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/config.json)):
   - `"shadow_sync_interval_seconds": 900`（26 席影子策略降频为 15 分钟节流重算一次，无需每 5 分钟全跑）
   - `"incubator_sync_interval_seconds": 0`（D-73 孵化器纯属研究看板展示、无 Telegram 提醒，默认从 5 分钟实时提醒循环彻底剥离，可按需由独立定时脚本或手动更新）
2. **调度逻辑重构** ([`live_monitor/monitor_daemon.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/monitor_daemon.py)):
   - `sync_all_pairs_with_run_engine` 新增 `sync_shadow_ledgers: bool = True` 与 `sync_incubator: bool = False` 参数门控。
   - `run_local_live_monitor` 与 `run_live_tq_monitor` 循环中：
     - 每轮（5m）：仅计算 Run 48 实时分形信号与影子出场提醒（7.7 秒完成）。
     - 节流轮（15m / cycle==1）：更新 26 席影子账本。
     - 孵化器计算彻底移出主循环。
   - `main` 新增 CLI 参数 `--shadow-sync-interval` 与 `--sync-incubator`。

## 4. 验证数据
- **单元测试**：`test_live_monitor.py` 13/13 全部通过（21.22s）。
- **运行状态核验**：
  - 执行 `./live-monitor-service.sh restart`
  - 新守护进程 PID：`88624`
  - 首轮全量账本同步耗时：201.34 秒
  - 随后立即进入 `time.sleep`，`ps` 实时监测 CPU 占用：**`0.0%`**。
  - 次轮（常规轮）耗时约 7.7 秒，深睡时间 >292 秒。
