./live_monitor/start_live_monitor.sh

**在后台常驻采集行情**：
./start-tianqin-live-collector.sh



**检查采集状态**：

./status-tianqin-live-collector.sh





# 1. 启动独立行情采集器 (在后台默默采集清单中的 20 个品种全部 18 个周期)

./start-tianqin-live-collector.sh





\# 3. 随时按需启动 Monitor (纯本地极速计算信号与纸面记账)

\# 启动 V2 监控面板或守护进程：

./live_monitor_v2/start_live_monitor_v2.sh --live

\# 或者执行一次单轮扫描：

./live_monitor_v2/start_live_monitor_v2.sh --once