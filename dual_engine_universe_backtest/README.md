# 独立双引擎全宇宙回测：职责分工v2

当前入口采用 `role_split_ma20_order_v1`：小周期B触发、中大周期A触发，映射周期只用已关闭HTF的MA20三柱斜率和MA20/35/60顺序。策略内核与生产V2共用，基础检测、冻结模型和行情仍与v1一致。

```bash
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -B dual_engine_universe_backtest/run_v2.py --workers 3
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B dual_engine_universe_backtest/render_v2_notes.py
```

当前输出目录 `runs/full-universe-v2/`，含中文报告 `REPORT_职责分工与MA顺序跑道.md`、results.json、逐笔trades.jsonl.gz、数据集分片、完整旧资源副本、输入及源码冻结、输出审计。重复同一入口可恢复同版本分片；源码或输入变化拒绝混用。单次运行自身会完成覆盖/旧基线复现/成本/时钟/保护核对，无须另跑旧审计器。

报告主要比较生产6TF和共同16TF，另保留旧8TF及覆盖18TF。职责策略在1m/3m不适用，不把null显示成零交易；原始A/B、旧V2仍作研究对照。新MA顺序跑道不先验视为旧跑道的放宽集合。

v1全部产物在 `runs/full-universe-v1/` 保留。旧v1代码会动态导入已变更的生产适配器，因此不再将旧run.py当作旧策略的稳定复现入口；旧规则请用新入口的old_v2_strict对照，新跑会逐份核对其信号数、笔数、收益与v1一致。v1旧源码和输出均未改写。

旧e08保护基线与本轮开始前已存在pycache差异：新增dual_engine.cpython-312.pyc及其目录mtime发生于两轮之间。本轮只读核对20261103T042819Z快照并新增独立基线，保留既存pyc，不重写旧基线、不伪造恢复时间。

第二步只完成中性措辞和限制说明，保留原始计算渲染与哈希记录，不修改结果JSON或冻结源码。当前完整结果已通过审计：378源覆盖、369份可运行、42,546条跨模式逐笔；v1全部产物与本轮e08保护快照均不变。

v1历史说明完整未修改版本另存 `archive/20261102-before-role-split-v2/README.md`；下面历史命令不作为当前默认入口。

所有本次新增文件都保存在本目录；既有e08、生产V2、研究台和数据源只读。运行前后会比较 `e08_backtest/` 全部文件与目录的mtime、大小和内容摘要，禁用Python bytecode写入。

全量命令：

```bash
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -B dual_engine_universe_backtest/run.py --workers 3
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -B dual_engine_universe_backtest/audit_results.py
```

默认运行目录是 `runs/full-universe-v1/`。中断后重复同一命令恢复，只有本次同版本的完整数据集分片可复用。每个品种只常驻两份HTF背景；其他周期检测完成立即独立模拟并原子保存，降低内存与重复工作。

正式入口会对数据源再次确认质量拒绝，并以 `not_admitted`/null信号占位正确汇总，不放宽准入，也不会因已知的9份质量拒绝而使正常复现总是失败。其他运行错误仍失败。首跑尚未加入此汇总分支，其非零退出原因保留在 `full_run.log` 与 `progress.json`；`finalize.py` 对已有完成分片安全收口，不重算或修改合格结果。

本次覆盖378份源，策略统计有效369份：指数270份/1,202,827根；具体合约99份/267,906根。OI701日线及派生9份/1,067根为质量拒绝，不是无信号，且不进入收益、胜率或PF分母。具体合约108份/268,973根只表示源覆盖清点。

- `REPORT_双引擎全宇宙回测.md`：中文报告与全部主表。
- `results.json`：两个宇宙独立汇总，含正式六周期、旧八周期、全18周期和未配置周期分组，及5/10bps成本。
- `trades.jsonl.gz`：逐笔记录，明确模式、宇宙和配置范围。
- `double_events.jsonl`：全部原始同柱A且B事件，包含时钟、方向和HTF背景。
- `datasets/`：每数据集机器结果、未决执行及原样e08对照，支持审计和恢复。
- `input_manifest.json` / `frozen_resources.json`：本次输入身份、配置、模型与K模板冻结快照。
- `coverage.json`：所有数据集版本、范围、准入及实际时钟来源。
- `protection_verification.json`：旧e08完整保护清单比对。
- `output_audit.json`：独立输出核对和源文件身份复核；审计命令也增补报告开头三组V2/AND结果与成本口径。

小样本命令须显式设置独立 `--run-name`，例如 `--run-name smoke-400 --symbols KQ.i@DCE.p CZCE.SH611 --max-bars 400`，不能混入全量结果。

本研究使用当前事后训练模型与模板；行情价格特征和跨周期对齐的因果性不能消除模型/模板事后拟合。本报告不证明实盘效果，指数也不可直接交易。
