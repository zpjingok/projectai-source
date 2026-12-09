# 天勤专业版唯一数据源（`tq-pro-archive`）全链路切源与大周期统一工程纪要

> **完成时间**：`2026-12-09`｜**切源目标**：将日终采集、盘中实时采集、Workbench 行情看板（指数 + 具体单合约）与 `live_monitor` 统一收敛至唯一磁盘底层数据源 [`market-data/tq-pro-archive/`](../../market-data/tq-pro-archive/)，终结双套大周期分裂与两份历史存储冗余。
> **安全边界**：旧目录 `market-data/curated/tianqin/`（`9.0G`）**暂未删除**，保留为只读回滚备份；`live_monitor` 仍保持 `FROZEN_OFFLINE` 与 **0 席位挂载**，未擅自重启旧采集进程或新挂策略。

---

## 一、核心改造清单（4 大模块 + 1 个共享内核）

1. **统一等交易分钟聚合内核（Single Source of Truth）**：[`data-collection-route/tianqin/session_bars_core.py`](../../data-collection-route/tianqin/session_bars_core.py)
   - 沉淀全栈唯一的交易日切分与等交易分钟合成算法（`10m / 30m / 60m / 120m / 240m`）：日盘收盘后间隔 `>= 4` 小时且前棒处于北京时间 `08:00~16:00` 即切新交易日，日内从第 1 根 `1m`（或 `5m`）起每 `N` 分钟精准分桶。
   - 同时提供离线 DataFrame 聚合（`aggregate_df_to_session_bars`）与盘中实时聚合（`aggregate_live_1m_bars_to_session_bars`，内置丢弃滚动窗第 0 个可能被截断的头日防偏移保护）。
   - [`pro_build_session_bars.py`](../../data-collection-route/tianqin/pro_build_session_bars.py) 已同步重构为直接调用该共享内核。
2. **日终增量同步器 + 一键启动脚本**：[`data-collection-route/tianqin/pro_daily_sync.py`](../../data-collection-route/tianqin/pro_daily_sync.py) ｜ [`sync-tq-pro-daily.sh`](../../sync-tq-pro-daily.sh)
   - **在线专业版模式**（默认）：支持 `--scope core17 | all37`，自动联网拉取缺失区间（`1m / 3m / 5m / 15m / 1d`）增量追加进 Parquet zstd、自动解析并同步各品种当前主力具体单合约与主力连续、同步重建指数与单合约的 `session_bars/`，并写出目录索引 [`pro_daily_sync_manifest.json`](../../market-data/tq-pro-archive/manifests/pro_daily_sync_manifest.json)。
   - **离线实时态无损沉淀模式**（`--from-live-state`）：无需额外 TqApi 连接，直接把 `runtime/state/tianqin-live-market/bars/` 已完结 K 线增量落盘进 `tq-pro-archive` 并刷新 `session_bars`。
   - **本次实测追平结果**：已用 `--from-live-state --scope core17` 在 `21.22s` 内将全部 17 核心期货指数 + 6 个活跃具体单合约（`CZCE.OI701 / SA701 / SH701`、`DCE.p2701 / lh2703`、`SHFE.sp2701`）+ `SSE.000852` 现货指数全部追平至 **`2026-12-09 14:59:00`** 最新收盘并生成全套 `session_bars`。
3. **盘中实时采集器升级**：[`data-collection-route/tianqin/live_collector.py`](../../data-collection-route/tianqin/live_collector.py)
   - 当 `1m` 在采集周期中时，不再向天勤冗余订阅原生整点钟点 `10m / 30m / 60m / 120m / 240m`（订阅量直降 50%），改由每次 `1m` 落盘时调用 `session_bars_core.py` 实时合成标准交易时段棒并打上 `"aggregation_policy": "tq_pro_session_bars_from_1m"` 标记。
   - 既有 13 项 `live_collector` 单元测试 100% 通过。
4. **Workbench 后端与前台统一切源**：[`research-ui/tq_pro_archive_adapter.py`](../../research-ui/tq_pro_archive_adapter.py) ｜ [`research-ui/data_adapter.py`](../../research-ui/data_adapter.py) ｜ [`research-ui/static/app.js`](../../research-ui/static/app.js)
   - **唯一数据源**：所有天勤期货指数（全部 37 品种）、活跃具体单合约、任意历史过期单合约按需查询与现货宽基指数 100% 读取 `tq-pro-archive/` Parquet，**零依赖 `curated/tianqin`**；含 `1m/5m` 尾段快读优化（92 万行 1m 读尾 2,000 根 `< 0.5s`）。
   - **双套大周期合二为一**：前台周期栏移除重复的 `30分钟点 / 60分钟点 / 120分钟点 / 240分钟点` 按钮，只保留唯一标准一套 `1m..240m, 1d..1mo`；后端静默兼容旧别名 `s30m / s60m / s120m / s240m`，与标准 `30m / 60m / 120m / 240m` 返回逐棒一致的 `session_bars`。
   - **防污染实时拼接守卫**：在盘中老 `live_collector` 进程尚未重启前，自动拒绝合并无 `tq_pro_session_bars_from_1m` 标记的旧原生钟点 JSON，直接从实时 `1m.json` 内存合成标准交易时段棒无缝拼接。
   - **老样本画线保护**：`strategy-research-v2/_objects/` 独立冻结切片零变动，已通过 30 个真实历史落档样本回归测试（画线时间戳 100% 命中）。
5. **`live_monitor` 同步对齐**：经全量源码扫描，`live_monitor/` 对旧 `curated/tianqin` 零硬编码，100% 通过 `data_adapter.bars` 读盘，已实测全部 15 标准品种 × 8 周期（120 组）100% 走 `tq-pro-archive` 通过；[`live_monitor/config.json`](../../live_monitor/config.json) 已标记 `data_source_policy = "tq-pro-archive-unified/v1"` 并维持 **0 席位离线**。

---

## 二、验收测试记录与运行中服务生效操作

- **新建专业源端到端验收测试**：[`research-ui/tests/test_tq_pro_archive_cutover.py`](../../research-ui/tests/test_tq_pro_archive_cutover.py)（5/5 全绿，含离线 vs 实时 `session_bars` 逐棒零误差校验、具体单合约与指数全走新源校验、92 万行 1m 快读、30 份老样本冻结画线回归）。
- **核心回归测试套件**：后端 42/42 全绿 + `live_collector` 13/13 全绿 + 前端 `time_copy / favorites / research_frontend / dynamic_pools` 全绿 + `live_monitor` 15 品 × 8 周期（120/120）零旧源泄漏全绿。
- **需用户手动/下令执行的 2 个重启刷新动作**：
  1. **重启 Workbench 服务端**（当前 PID `92253` 加载的是改前代码），重启后浏览器强刷即可看到统一的一排周期按钮与 `tq-pro-archive` 全部指数/具体合约；
  2. **在已配置 `TQ_AUTH_*` 凭据的终端重启 `live_collector.py`**（务必加 `--no-monitor` 保持 `live_monitor` 离线 0 席位）：
     ```bash
     ./stop-tianqin-live-collector.sh && ./start-tianqin-live-collector.sh --no-monitor
     ```
  3. **日常收盘增量同步命令**（有凭据联网跑全 37 品种，或无凭据跑 `--from-live-state`）：
     ```bash
     ./sync-tq-pro-daily.sh --scope all37
     ```
