# 行情标注研究界面实施方案

日期：2026-09-16。方案：Astra high；实现：Luna medium；独立验收：Sol low。

## 目标与边界

> 2026-09-16施工中用户修订：下文原固定收盘决策已被覆盖。每样本新增entry_price_mode=open|close，可选开盘价/收盘价入场（默认close）；entry_price由真实所选柱的open/close获取。open特征截止上一完成柱及当前已知open，close可用所选完成柱。前端标记价格、保存恢复和Markdown交接均须体现，实际回测成交另定。

使用本项目已采集的真实历史行情，建立三栏标注工作台：左侧数据合约、中间K线与均线、右侧策略及样本。用户标注前后行情框、入场区域框和可选决策K线，并保存做多/做空、正例/失败例/排除例/待判断及备注。默认决策语义为本周期收盘后；可以看完整后续走势，但研究入场特征不可使用决策之后的数据。

独立实现于 research-ui，不修改已有 quote-monitor 演示、数据采集程序和原始发布数据。不实现实盘、实时订阅、自动发送其他任务、逐根回放、多周期绑定或策略拟合引擎。算法探索留给读取交接材料的后续任务。

## 页面与周期

白底，默认无网格，红色空心上涨K线与黑色实心下跌K线。MA仅3/5/10/20/35/50/60，沿用用户白底颜色。三栏以中央图表为主。

按钮顺序固定：日线、2日、4日、5日、8日、20日、周线、2周、月线、3分、5分、10分、15分、30分、60分、120分、240分。

API周期ID为：1d,2d,4d,5d,8d,20d,1w,2w,1mo,3m,5m,10m,15m,30m,60m,120m,240m。原生数据优先；缺少周/月/2周不合成。其他缺失周期可以保留空白；如提供聚合必须显式记录可复现口径。无数据时清空K线、MA、当前标注与读数，显示空状态，不能残留前一合约或周期的数据。

## 文件职责

- server.py：127.0.0.1本地HTTP，静态文件与JSON API；有限路径、合法输入、错误提示。
- data_adapter.py：枚举登记数据、解析CSV/Parquet/SQLite、转换图表所需结构，保留来源与质量信息。
- store.py：strategy-research内STR编号、样本版本、软删除、全量批次及Markdown交接文件。
- static/index.html、styles.css、app.js：布局、查询、图表、SVG标注、样本编辑和研究文件操作。
- 测试：数据准确性、保存恢复、批次可追溯、路径与输入边界及浏览器端操作。

图表库与版权、来源材料复制到research-ui/static/vendor；服务仅映射该目录的固定vendor路由，不从其他项目目录读取或重新下载依赖。

## 数据入口

只读调用data-collection/inventory.py.collect枚举最新登记版本。Wind原生manifest位于market-data/catalog/datasets，文件路径按market-data根解析；聚合manifest来自catalog/backtest/registry.json。MT4历史使用mt4-history/latest_snapshot.txt和manifest指定的csv_file；MT4 EA仅在数据库实际有已收线记录时列出。

Wind聚合原字段包括timestamp、bar_start、bar_end、complete、trading_date及expected/observed_source_slot_count。不得把不完整窗口当作完整；保留信息并禁止作为决策柱，MA遇不完整或明确缺口应重新预热。Wind原生时间语义仍有待核标签，须在来源说明与导出中保留。无效OHLC不填零，不静默插值。

MT4服务器时间原样保留，不猜UTC偏移，排除is_last_cached_bar。图表time可用墙钟时间编码的epoch作显示坐标，但source_time与time_basis必须保留，前端以UTC字段格式化该坐标以免再次+8小时；该显示坐标不得冒充真实UTC交易时刻。

## API契约

- GET /api/catalog → contracts、timeframes、ma。contract含id/symbol/name/source/time_basis/timeframes/first/last。
- GET /api/bars?contract_id=…&timeframe=… → dataset_id、contract_id、symbol、timeframe、source、time_basis、source_manifest、source_paths、aggregation_policy、status、warning、excluded_count、bars。
- bar含time/source_time/open/high/low/close/volume/is_complete，按需要增加source_row、gap_before或预热信息。
- GET /api/strategies → strategies数组；条目含id/name/sample_count/path/markdown_path。
- POST /api/strategies，输入name → strategy。
- GET /api/strategies/{id} → strategy、samples。
- PATCH /api/strategies/{id}，输入name → strategy；编号和目录保持稳定。
- POST /api/strategies/{id}/samples → sample、strategy。
- PATCH /api/strategies/{id}/samples/{sample_id} → sample、strategy。
- DELETE /api/strategies/{id}/samples/{sample_id} → deleted、strategy；软删除留历史版本。
- POST /api/strategies/{id}/batches → batch_id、sample_count、markdown_path、batch_path；只提供全量模式。

样本输入包含contract_id/timeframe/dataset_id、context与entry_region（各含start_time/end_time/low/high）、decision_time（可空）、direction（long/short）、category（positive/failed/excluded/pending）、note、ma_config。服务器复核时间存在、端点排序与价格合法，保存source_time和数据版本；不能信任客户端任意路径。返回样本增加id/revision/created_at等。

## 标注与存储

鼠标框选吸附到真实K线，保存时间与价格范围；平移、缩放、调整窗口后从数据坐标重画。非绘制模式保留图表平移缩放；绘制模式暂时关闭冲突手势。点击右侧样本恢复合约周期、可见区间及两框一点。可以编辑或软删除。

每个策略自动建STR-xxxx_名称目录，主Markdown含背景、目的、完整项目约定、数据入口/字段/时间语义、样本含义、最新全量批次、既有研究结果位置和本轮交付要求。每次生成批次保存全部活动样本版本及可重建行情的数据快照或固定版本；MA前置历史不能缺失。主文件更新不覆盖research研究结论。全量研究可继承上轮结论，但须重新检查全部当前样本。

## 独立验收标准

1. каталог覆盖实际登记来源、合约，页面无合成数据冒充真实来源；抽核Wind日线、Wind聚合、MT4至少各一组源OHLC与图表值。
2. 17周期顺序正确，缺失周期可点击且清空；MT4原生周/月有数据时可显示。7条MA颜色、SMA数值及预热行为独立计算核对。
3. 创建策略后正式目录及可读Markdown确实存在；不得仅依赖localStorage。
4. 绘制两框一点、保存、刷新、打开原样本、平移缩放均对应原K线；编辑产生新revision，删除不擦除旧批次。
5. 第一轮2样本生成批次，新增第3样本再生成，旧批次仍2个、新批次3个且都是全量。
6. Markdown足够让新任务定位原始数据、理解背景/标注/收线决策/研究范围与交付要求，路径有效，快照可独立重建样本及MA。
7. 浏览器无异常；1366px及用户宽屏三栏可用、图表占主要区域。API拒绝越界路径、非法编号/价格/时间，原始行情无写入。
8. 记录未完成与源质量限制，不把UI验收通过表述为策略或实盘有效。
