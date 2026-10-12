# MT4 统一采集入口与行情清单

本目录维护 MT4 EA 已收盘 K 线的统一入口及项目行情清单生成器。Wind 采集已退役：`run.py` 不再提供 Wind 参数或调用 Wind 模块；旧 Wind 参数会被命令行拒绝。

## 当前入口

在项目根目录运行：

```powershell
.\runtime\venvs\collectors\Scripts\python.exe data-collection/run.py
```

入口扫描 MT4 EA 文件并刷新 `行情数据清单.md`，同时留下运行记录。`--no-mt4-ea` 可跳过 MT4 扫描；`--mt4-source`、`--mt4-watch` 和 `--mt4-poll-seconds` 可指定 EA 输出文件或持续扫描。入口不会启动 MT4 或下单。项目 HST 快照入口已退役，`--mt4-hst-refresh` 明确拒绝执行。

EA 文件尚未出现时，状态为 `waiting_for_ea_output`；这不构成实时采集或历史覆盖验收。持续扫描由用户显式启用。

## 行情清单

`inventory.py` 只读取：

- MT4 统一数据库 `market-data/curated/mt4/live-bars/closed_bars.sqlite3`；数据库不存在时兼容读取现役 MT4 路线目录中的数据库。
- Tianqin 当前目录 `market-data/catalog/tianqin-index.json` 及其指向的已发布文件。

Wind raw、curated、derived、研究台注册数据与 Wind 合约目录均不再属于本清单的数据入口。清单不扫描历史 raw 批次；Tianqin 只呈现目录当前版本，MT4 时间按经纪商服务器时间保留。记录存在不代表区间连续、数据完整或策略已通过回测。

直接生成清单可运行：

```powershell
.\runtime\venvs\collectors\Scripts\python.exe data-collection/inventory.py
```

该正式命令会写项目根 `行情数据清单.md`；测试应使用临时目录和只读函数，不要以测试名义刷新正式清单。
