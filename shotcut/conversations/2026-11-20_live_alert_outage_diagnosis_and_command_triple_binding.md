# 2026-11-20 周五白盘信号提醒中断归因与《启动研究台.command》一键三绑定加固

## 1. 核心结论与问题定位

### 1.1 周五白盘没有交易信号提醒的原因
- **根本原因**：天勤实时行情采集器（`tianqin-live-collector`）于北京时间 2026-11-20 09:41:30 异常退出（`heartbeat.json: {"status": "stopped", "pid": 61155, "stopped_at": "2026-11-20T09:41:30+08:00"}`）。
- **监控表现**：下游实时信号监控（PID 17679）一直在正常运行，但由于上游采集器停止落盘，本地 `runtime/state/tianqin-live-market/bars/` 中的行情 Bar 停止推进。监控进程触发防发热机制：`current_signatures == last_signatures -> 行情 Bar 未推进，跳过重算`，从而跳过了后续白盘（09:41~15:00）的信号重算。
- **历史记录确认**：在 09:41 退出前，系统正常推送了 12 条 Telegram 提醒（周四夜盘 21:00~01:08，周五早盘 09:32）。
- **当前状态**：天勤采集器已拉起恢复（PID 40640，210/210 序列完全就绪，K 线已补齐至周五 15:00 收盘）；实时监控已重启运行（PID 42458）。

---

## 2. 《启动研究台.command》一键三绑定审计与修复

### 2.1 发现的潜在缺陷
1. **多重状态漏判与锁冲突**：`start-tianqin-live-collector.sh` 原先仅检查 `STATUS == "running"`。采集器刚启动时处于 1~2 分钟的 `"initializing"` 阶段，若此时双击启动脚本，会误判为未运行并拉起第二个实例，导致 `.collector.lock 已被占用`。
2. **终端关闭 SIGHUP 风险**：后台进程缺少 `< /dev/null` 标准输入脱钩，关闭 Terminal 窗口时有几率向子进程传递 SIGHUP / EOF。
3. **未自动唤起浏览器**：原本双击启动后，用户需手动打开浏览器输入端口。

### 2.2 具体修复与联动绑定
1. **`start-tianqin-live-collector.sh` 加固**：
   - 增加 PID 存活检查（只要 PID 活着且 `status != "stopped"` 即判定运行中，涵盖 initializing）。
   - 增加 `pgrep` 双保险兜底。
   - 启动时自动清理无主陈旧 `.collector.lock`。
   - `nohup ... < /dev/null > "$LOG_FILE" 2>&1 &` 彻底脱离控制终端。
2. **`live-monitor-service.sh` 加固**：
   - 同样添加 `< /dev/null` 脱钩。
3. **`启动研究台.command` 显式三级流水线**：
   - `[1/3]` 检查/启动 天勤实时行情采集器 (后台守护)。
   - `[2/3]` 检查/启动 实时信号与纸面账本监控 (后台守护)。
   - `[3/3]` 后台 `(sleep 1.5 && open "http://127.0.0.1:$PORT") &` 自动唤起默认浏览器打开页面，前台执行 `exec start-research-ui-mac.sh`。
4. **监控内置看门狗（Watchdog）**：
   - 在 `live_monitor/monitor_daemon.py` 内置国内期货交易时段判断（`is_futures_trading_time`）。
   - 每轮巡检时，若处于盘中且检测到天勤采集器停止或无心跳，自动后台调用 `start-tianqin-live-collector.sh --no-monitor` 拉起采集器，杜绝单点离线。

---

## 3. 验收与测试
- 单元测试：`live_monitor/test_live_monitor.py` 12 项全部通过（20.8s，OK）。
- 状态核验：`./status-tianqin-live-collector.sh` 显示天勤采集器（PID 40640，210/210）与实时监控（PID 42458，轮次 67）均稳定健康运行。
