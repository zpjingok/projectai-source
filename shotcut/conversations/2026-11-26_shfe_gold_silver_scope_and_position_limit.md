# 会话纪要：天勤新增沪金沪银指数入库、601798股票日线采集与 D-79 贵金属合并风控锁（2026-11-26）

## 1. 核心决策与风控规则锁定（D-79）
- **背景与 ZPJ 指示**：“增加 天勤 采集 范围 2 个品种 沪金 沪银 指数。且 纳入 以后 日常 采集 范围 , 和之前的 国内期货合约 一样 , 行情显示 回测 监控 等。但是 回测范围 国内 沪金 银 合起来 只能开一仓 ,帮我记录一下到某个 md 文件里”。
- **D-79 规则落盘（[`knowledge/DECISIONS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/DECISIONS.md#L21-L26) & [`knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md#L92-L120)）**：
  1. **强相关板块硬互斥（共享 `K=1`）**：在国内期货全品种回测与组合账本中，沪金（`KQ.i@SHFE.au`）与沪银（`KQ.i@SHFE.ag`）归属同一贵金属大类，账户层面合起来最多只允许持有 1 笔持仓（两品种共享 1 个仓位名额）。
  2. **并发冲突与排他占用**：
     - 若沪金已有持仓，沪银所有开仓信号强制拦截；反之沪银已有持仓，沪金所有开仓信号强制拦截。
     - 若同根 K 线/同一物理时刻两品种同时出信号，按策略确定性评分最高者开仓；若评分相同，按 `au` 优先于 `ag` 仲裁，严禁双开导致同向单边风险暴露翻倍。
  3. **适用范围**：所有全品种组合回测（`quant_lib/strategies/`、`e08_backtest/`）与前向监控（`live_monitor/`）严格执行。

---

## 2. 天勤数据采集与监控体系扩充（沪金 `au` + 沪银 `ag`）
- **采集配置**：[`data-collection-route/tianqin/index_scope.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/data-collection-route/tianqin/index_scope.json) 纳入 `KQ.i@SHFE.au` 与 `KQ.i@SHFE.ag`（`series_kind="weighted_index"`, `length=8000`）。
- **历史全量入库（批次 `20261126_230844_54e4e011`）**：
  - 覆盖原生 10 周期（`1m`、`3m`、`5m`、`10m`、`15m`、`30m`、`60m`、`120m`、`240m` 各 8,000 根；`1d` 日线各 2,647 根全历史）。
  - 数据集落地：[`market-data/curated/tianqin/KQ.i@SHFE.au/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/market-data/curated/tianqin/KQ.i@SHFE.au/) 与 [`market-data/curated/tianqin/KQ.i@SHFE.ag/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/market-data/curated/tianqin/KQ.i@SHFE.ag/)。
  - 总目录 [`market-data/catalog/tianqin-index.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/market-data/catalog/tianqin-index.json) 与 [`行情数据清单.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/行情数据清单.md) 已同步更新（466 数据集）。
- **实时监控与后台服务**：
  - [`live_monitor/config.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/config.json)：标的池扩增至 17 个（15 商品/股指 + 2 贵金属）。
  - 实时采集进程 `live_collector.py`（PID `83024`，23 合约/230 序列）与监控进程 `monitor_daemon.py`（PID `83037`，17 标的 × 8 周期）已重载运行。
  - 研究台（端口 8780）无需重启即可渲染两品种及其 21 个周期（含 `s30m..s120m` 会话周期及 `MA3..MA600` 完整均线）。

---

## 3. A 股 601798 蓝科高新日线采集
- **接口结论**：天勤免费/标准账户权限限制，不支持 A 股股票行情获取（`SSE.601798` 报付费权限异常）。
- **免费管道落地**：编写 [`data-collection-route/fetch_stock_daily.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/data-collection-route/fetch_stock_daily.py)，采用新浪/腾讯公开接口兜底拉取 600 根日 K 线（2024-05-31 至 2026-11-19）。
- **落地路径**：[`market-data/curated/tianqin/SSE.601798/1d/601798_1d_recent600.csv`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/market-data/curated/tianqin/SSE.601798/1d/601798_1d_recent600.csv)，注册进 [`research-ui/registered-datasets.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/registered-datasets.json)，研究台前端输入代码即可直接调阅。

---

## 4. 下一步行动
1. 在后续所有涉及全品种的组合回测中（`quant_lib/strategies/`），在账户级持仓分配器中默认植入 `D-79` 贵金属共享 `K=1` 互斥逻辑。
2. 保持日常采集守护进程与实时监控守护进程平稳运行。
