# 独立双引擎实验：共享接口与复现边界

本接口由 `e08_backtest/` 的回测与独立 `live_monitor_v2/` 共同只读调用，不修改现役 `live_monitor/` 或研究服务。实验报告和模型不构成策略有效性证据。

## 输入、输出与时钟

1. `load_resources(project)` 在一批运行开始时调用一次。返回冻结的 `model`、模型路径/摘要、`k_bundle`。一批中的全部品种/周期使用同一份返回值，不能逐品种重读“最新模型”。这是当前模型的历史重放，不能据此声称时间样本外验证。
2. `load_dataset(project, symbol, tf, contract_id=None)` 只读读取已登记本地数据。`normalize_dataset(dataset)` 可处理同格式的实时已收盘数据。原始绘图 `time` 为研究台的上海墙钟坐标，保留原值；跨周期比较只用真实 UTC 秒 `bar_open_time` / `bar_close_time`。
3. `bar_end` 优先作为明确结束时间。原生分钟周期按带时区 `source_time` 或 `timestamp_ns` 的开始加周期长度，标记 `native_start_plus_duration_conservative`。原生240m可能延迟到休市后；不能为补齐信号提前确认。已有合法时钟与方法标签在重复归一时保留。仅有数字 `time` 时按研究台上海墙钟坐标转换，不应向此接口传入未注明语义的第三方数字时间。
4. 日线按 `trading_date` 上海15:00确认。当前采集批次的15品种标准化元数据均以15:00结束日盘；历史时段尚未独立审计。供应商日线午夜标签不是实际夜盘开盘，日线次柱open的价格模拟只能作为名义日线研究。
5. 逐柱 OHLC 形状、完成状态及来源冲突校验在归一后的本地副本执行。非法柱使两引擎连续性重置。全表OHLC错误诊断不追溯取消正常前缀。源加载器已跳过的非法原始行若产生 `load_quality_errors`，仍拒绝整个来源，不擅自定位或跨洞；这是更严格的来源完整性边界。

## 检测

`detect_frame(dataset, resources, include_watch=True)` 返回：

- `dataset`：归一后的只读输入副本及数据准入诊断。
- `prep`：基础 SMA3/5/10/20/35/60、ATR14、连续计数，供统一模拟使用。
- `events[(index, side)]`：`side=1/-1`，含 `a_action`、`b_action`、`a_score`、`raw_score`、`max_observation_score`、`candidate`、`aesthetic_metrics`、`e08_metrics`、`engine_source`、`tier`、`veto_reasons`。
- `highway[index][side]`：大周期同向观察信号与结构上下文。最近8根同向最高V5观察分≥0.80不附加行动级护栏；结构定义用固定MA10作为S参考，统计生产features定义的更长均线。
- `close_times` / `stats`：真实 UTC 结束时钟及处理规模。

A 行动信号使用动态 S 候选中**通过护栏的最高V5分**。HTF观察分独立取所有 S 的最高V5分。B 行动真假只来自既有 `run_p_fixed_comparison.compute_fixed_variants` 的真实6号分支，保留episode latch；新增环境计算只用于解释，不代替触发器。旧6号深分支并不另行强制MA5和MA10同时转向，此差异在报告中披露。浅分支实际S6与旧信号S5分别保留为 `S_t` 与 `legacy_signal_S_t`。

`engine_source` 优先级为双引擎均真、B真、A真、最后才是观察诊断来源，不能让另一个引擎的观察状态改名真实行动信号。`tier2_watch` 不是可交易入场；原始分≥0.85但V5低于行动阈值时会明确列出原因。

## 多周期

`mtf_context(frame, htf_frame, index, side)` 只读取 `HTF bar_close_time <= small bar_close_time` 的最新HTF柱，等时已完成柱允许使用。5m/10m映射60m；15m/30m映射240m；60m及以上没有外加HTF要求。

小周期严格要求同方向背景。缺失、未预热、未准入、父版本过期或双向背景同时成立均拦截。MTF通过不能把小周期未通过的基础信号升级为行动。返回值含HTF/小周期时钟、索引、方向、得分与两方向诊断，可追溯对齐。

## 模拟与未决状态

`dual_simulation.simulate(frame, signals)` 依次评估给定信号。同品种同周期只有一个持仓；同柱双向冲突跳过。入场必须在判断之后的后续真实可用open，且 `bar_open_time >= signal_close_time`。等待入场遇缺口/非法柱立即取消该次入场，不能跨洞补成交。之后的新信号只在重新预热后产生。

持仓遇缺口/非法柱则冻结到该数据段结束，保留 `unresolved_positions`，不虚构平仓或自动恢复。末端无后续open时保留 `pending_entries` 或未决持仓，不用末bar close代替成交。不同品种/周期独立继续。

共享退出常量为 `HARD_STOP_PCT=0.05`、`PROFIT_ACTIVATION_PCT=0.02`、`PROFIT_RETAIN_FRACTION=0.5`。开盘生效的止损只使用之前完整柱的峰值；收盘回撤/MA3反穿MA5等待下一可执行open。开盘成交记录精确时钟；盘内止损仅记录所属bar的时间区间。

`summarize(trades, cost_bps=0)` 汇总归一价格收益，成本单位是往返bps。PF为正收益之和/负收益绝对和；无亏损时返回null及明确状态。跨品种/周期的收益相加不是组合净值、账户复利或真实资金收益。

## 运行与验证

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -B -m unittest discover -s e08_backtest -p test_dual_engine_mtf.py -v
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -B e08_backtest/run_dual_engine_mtf_backtest.py --workers 2
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -B e08_backtest/audit_dual_engine_mtf_results.py
```

正式运行固定15品种×8周期。`--symbols` / `--max-bars` 局部运行必须设置独立 `--output-stem`；失败运行加 `_failed`，不能覆盖成功报告。主报告 `README_回测报告_双引擎与多周期联立.md` 和 `dual_engine_mtf_results.json` 只由完整成功运行生成。全部解释器禁用bytecode，生产模块和标注文件只读。
