# MT4 live bars route

这里是 `ProjectAI_ClosedBars.mq4` 与闭合柱采集器的唯一维护路径。EA按时间顺序枚举并输出MT4当前可用的已收盘柱（shift≥1），批量追平持久化高水位；首次无游标时限于最近128根，较早历史由受限HST恢复负责。Python采集器校验OHLC、周期和收盘状态并写SQLite；canonical触发器仍以EA覆盖HST回退数据，同时新冲突账本在同一事务记录被覆盖值与新EA值。正式数据写入`market-data/curated/mt4/live-bars/`，运行底稿/审计写入`market-data/raw/mt4/live-bars/`。

共享 Python 环境仍由 `quote-monitor/.venv` 提供。默认入口只显示帮助；显式运行 `run-mt4.ps1 -Watch` 后，collector 持续读取 MT4 Common Files 中的 `closed_bars.csv`，并默认对受限的 OILUSD/XAUUSD 九周期 HST 缓存执行一次启动全量恢复，随后按配置间隔检查更新，恢复模块每日做全量核对。可用 `-ExtraArgs @('--no-history-recovery')` 禁用 HST 恢复，或用 `-ExtraArgs @('--history-root','<目录>')` 指定 HST 目录。正式恢复前须先备份数据库。初始回填快照及审计证据位于项目内 `outputs/mt4-recovery-20261005/`；watch持续运行报告位于`market-data/raw/mt4/live-bars/history-recovery/`；正式数据仍在 `market-data/`。已验证collector重启后游标无回放，并完成一次5分钟周期恢复（18文件未变化、插入0、错误0）。启动 EA 仍需用户在 MT4 内挂载；编译通过不代表运行中。

```powershell
& .\run-mt4.ps1
& .\run-mt4.ps1 -Watch
```

旧版通用 HST importer 仍退役，不能复活或迁回。本目录现有 `recovery.py` 是 2026-10-05 新授权的窄范围、审计优先恢复器，不属于旧路线；它只处理 OILUSD/XAUUSD 九周期，并只填补 canonical 缺键。旧根 `mt4-live-bars/` 已迁走，不作为维护路径或转发入口。

## 2026-10-05 持久化采集与受限历史恢复

`collector.py` 把 CSV 游标、去重后的柱写入、quarantine 和审计 outbox 纳入 SQLite 可靠恢复；完整前缀指纹用于检测同一文件原位重写，排除策略每轮读取且故障时拒绝采集。审计 JSONL 按需重建，不在无新数据轮询时反复覆盖。watch 默认由操作系统级文件锁阻止同一输出根目录多实例运行。

`recovery.py` 是独立受限的 Swissquote HST-401 缓存缺口恢复：品种 OILUSD/XAUUSD，周期 M1/M5/M15/M30/H1/H4/D1/W1/MN1。它保留源快照、逐源清单、完整审计报告和检查点；仅插入经验证、已收盘且 canonical 缺失的键，EA 同键优先。源缺失、未完成记录、格式异常、冲突与源内时间缺口均不得静默填补或宣布完整。详细需求和操作步骤见 [`../../handoff/2026-10-05_MT4缺口恢复_需求.md`](../../handoff/2026-10-05_MT4缺口恢复_需求.md) 及同目录的流程步骤文件。

EA源码版本2.00，项目源码与安装Experts副本编译均为0错误/0警告且文件字节一致。collector新实例`20261005T052057915220Z`已重启并运行；启动HST全量恢复18组complete、插入0、错误0。重启前后CSV持久游标只前进2行/2条新增行，未重读历史，stderr为空。MT4 EA运行仍为旧run_id `1791155017_4264500`，新版尚未活动；需要用户手动重新挂载并确认v2.00 `RUN_START/RUN_READY`。不得通过脚本绕开桌面产品策略启动`terminal.exe`。
