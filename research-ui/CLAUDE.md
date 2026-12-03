# research-ui — 工作台开发指南（给 AI / 开发者）

本文件是研究台**唯一**的开发规则入口，antigravity 和 Claude 改研究台都按它（项目总规则见根目录 [`../AGENTS.md`](../AGENTS.md)）。其他文件分工：
- [`MA_COLORS.md`](MA_COLORS.md)：期货软件截图里的均线颜色 → MA 周期对照（识别截图用）。
- [`AGENTS.md`](AGENTS.md)：默认研究提示词的维护规则与发布同步规则（发布时生成发布包根目录的 `AGENTS.md`，不要在这里重复）。
- [`README.md`](README.md)：给人看的使用说明（启动、标注流程、行情与时间）。
- 规则格式说明（`matching_store.py` 与发布脚本按路径引用，**不要改名或移动**）：[`RULE_FORMAT.md`](RULE_FORMAT.md)、[`PROCESS_RULE_FORMAT.md`](PROCESS_RULE_FORMAT.md)、[`EVOLUTION_RULE_FORMAT.md`](EVOLUTION_RULE_FORMAT.md)、[`DYNAMIC_MA_FORMAT.md`](DYNAMIC_MA_FORMAT.md)；人工复核流程见 [`规则匹配使用说明.md`](规则匹配使用说明.md)。
- 提示词正文只在 [`prompts/research_review.md`](prompts/research_review.md)；`prompts/evolution_research_review.md` 是旧链接转向页，`prompts/continuous_research.md` 是空的兼容占位文件（按 AGENTS.md 不得删除）。
- 已过时的旧文档在 `../handoff/archive/20261107-research-ui-old-docs/`，只作历史，不作现行依据。

## 1. 运行环境与网络边界
- **NiceTrend 新案例标题**：保存时由后端用分配的样本编号（如 `S-0123`）作为标题，历史案例保留原名。
- **本地服务地址**：`http://127.0.0.1:8780/`。纯本地，不依赖外网；禁止请求公网或修改外部代理。
- **启动（Mac）**：双击项目根的 `启动研究台.command`，或在项目根运行 `./start-research-ui-mac.sh`。服务在终端前台运行，服务端非常规错误（非普通输入校验失败）的详细报错打印在这个终端窗口里，排查时先看它。
- **信号队列切换（2026-12-02）**：左栏「信号」先打开队列，点卡片才加载复盘行情。队列按每页 120 条展示，筛选和键盘切卡仍使用全部结果。列表与账本并行读取，ETag 命中时复用结果。
- **重启由用户做**：改了 `server.py` 等后端代码要用户重启才生效；只改 `static/` 下文件，用户刷新浏览器即可（静态文件不缓存）。不要自行重启 8780，用户可能有未保存草稿。
- **收藏样本查看与导出（2026-11-22）**：收藏夹查看先取已存样本的冻结预览，再只读展示同合约/周期当前落盘行情的后续 K 线；进入编辑仍取完整冻结数据。`POST /api/favorites/export` 对选中的已收藏样本生成单个 ZIP，含样本修订、冻结对象、关联证据、源行情文件和清单；后端重启后才可用。
- **天勤小周期首屏（2026-12-03）**：普通打开 1、3、5、10、15 分钟图先返回最近 2,000 根。历史日期定位与「加载完整历史」继续可用。冷读仍需合并天勤历史和实时数据。
- **MT4 快速首屏（2026-11-22）**：普通 MT4 切换先取最近 2000 根；状态栏按钮可读完整历史，旧时点跳转和收藏样本的后续行情通过 `/api/bars?around=<图表时间戳>` 读取目标前最多 800 根、后最多 1600 根。MT4 从 SQLite 按索引取窗口及均线预热数据，需要更宽范围时可点「加载完整历史」。尾窗 API 从 SQLite 定向读取并保留 MA600 预热区；新样本冻结仍由服务端校验并读取完整行情版本。
- **行情数据**：由外部本地采集脚本写入 `market-data/curated/tianqin/`；研究台只读读取或合并，不在此处发起实时行情爬虫。
- **多日线**（ZPJ 2026-11-10）：天勤 2d/4d/5d/8d/20d 在 `data_adapter.py` 里用（实时合并后的）日线按 **N 个交易日**现算（`_trading_day_group_bars`），不用天勤自带的日历多日线（已删）；1w/2w 也用日线按周一开始的自然周现算（和天勤周线逐根一致，天勤周线文件只是 11-09 一次性下载、不更新）；1mo 按自然月里的交易日现算，标在当月第一个交易日（和旧月线文件逐根一致）。凡是有日线的天勤品种，合约目录都自动列出这些周期，不看硬盘上有没有旧文件（沪锡等后加品种原来因此不显示）。分界点 = `DEFAULT_MULTI_DAY_ANCHOR`，可在 `multi_day_anchors.json` 按品种/周期覆盖（填 ZPJ 行情软件里任一根K线的起始交易日），刷新即生效。图上十字线标签：分钟线显示起点至收盘前最后一分钟，跨天时显示两侧日期。日线只显示日期。多日线、周线和月线显示起始日至最后交易日（`app.js` 的 `barTimeLabel`）。
- **按交易时间拼的分钟线**（ZPJ 2026-11-11）：`s30m` / `s60m` / `s120m`（界面上就叫「30分 / 60分 / 120分」；天勤原生的 `30m` / `60m` / `120m` 在界面上改叫「30分钟点 / 60分钟点 / 120分钟点」，排在最后。周期按钮列表写死在 `static/app.js` 的 `TIMEFRAMES`，后端 `PERIOD_LABELS` 要和它一致）在 `data_adapter.py` 里用（实时合并后的）15m 按 2 / 4 / 8 根现拼（`_session_group_bars`），跳过 10:15~10:30 和午休，和 ZPJ 行情软件的切法一致（60分拼日盘 = 09:00、10:00~11:15、11:15~14:15、14:15~15:00）。天勤原生的 30m / 60m / 120m 按钟点切，保留不动，回测和实盘监控用的仍是原生周期。凡是有 15m 的天勤品种都自动列出这三个周期；历史长度随 15m。采集脚本不用改。股指期货没有 10:15~10:30 休市，拼出来是 09:30、10:30、13:00、14:00（规则只是"连续的 15m 每 4 根一拼，隔 4 小时以上算新的一段"，不写死休市时间）。已用菜油 OI701 对过软件读数（`e08_backtest/runs/2026-11-11_78_bar_aggregation_check_claude`）；30分拼、120分拼按同一规则做，没单独对过软件。
- **240 分（2026-11-29）**：有 15m 数据的天勤合约用 `s240m`，每个交易时段最多拼 16 根 15m，尾组按现有交易时段规则保留。「240分钟点」仍打开原生 `240m`，既有样本继续按原 ID 定位。MT4 的「240分」继续打开原生 H4。
- **阶段备注 Stage notes**（ZPJ 2026-11-12）：图下方绘图工具栏的"＋ Add stage"（`#addStageBtn`）→ 在图上拖框 → 用框上方原有的"添加备注"写这一段。复用原来的"过程阶段"（样本字段 `process_stages`）。按框的起点时间自动排序并命名 Stage 1、Stage 2…（改过的名字保留，`app.js` `renumberProcessStages`）；框工具栏"删除此标注"会删掉整个阶段并重新编号；没画框的阶段不保存。S-Trend 和 NiceTrend 都能用，行情演变样本也带 process_stages。右栏那个阶段面板（`#processStageTools`）保留在页面里但隐藏，不要再显示（ZPJ：在右侧写备注不方便，也不要"关注均线"栏）。框内 K 线和均线不单独存，AI 用框的起止时间去冻结行情（`snapshot_path`）里截取。测试 `tests/test_stage_notes.cjs`。

- **MT4 15m 二次性能修复（2026-11-17）**：上一轮仅优化均线层，完整拖动仍卡顿。浏览器分段定位为 `drawSavedAnnotations` 的 MA 样本可见性逐个扫描全历史；现二分定位时间范围，可见标签按逻辑索引切片，空锚点不再全量 find，普通悬停不再额外排队完整 MA 层重绘。XAUUSD 65,602 根15m、双向拖动的完整覆盖层均值约31.5→2.6ms（非整页帧时间）；三品种15m复验。临时计时已移除。

- **长历史图表交互（2026-11-17）**：MT4 缩放/平移的均线覆盖层通过 `barsInTimeRange` 二分截取可见区间，手绘片段按时间截取；`liveBarIndex` 在行情数组/长度/首尾时间变化时重建，普通标注与均线下层共用。全历史行情和 MA 缓存计算不变。回归 `tests/test_ma_visible_range.cjs` 对照原 SVG，含边界视窗及换数据索引失效。

- **读取提速与缓存**（2026-11-15，Claude）：服务端几个读接口按文件的修改时间 + 大小缓存，文件一改就重读，所以从别处直接改样本 JSON 也会被看到（`tests/test_fast_paths.py`）：
  - 每个样本文件记住（品种、周期、是否已删）：`/api/strategies` 的样本数、`/api/saved-annotations`（只解析同品种同周期的文件）、`/research` 的样本数都不再逐个解析全部样本（`server.py` `_sample_meta` / `_sample_count`，`store.py` `sample_count`）。
  - 一个研究的样本列表（S-Trend 约 12 MB）整段 JSON 缓存到任何样本文件变化为止（`strategy_samples_json`），带 ETag，浏览器自动用 304 复用。
  - 模型复盘卡片列表（约 16 MB）和纸面账本（约 2.5 MB）带 ETag；`model-review.js` 的 `apiCached` 记住上次的内容，没变时服务器回 304、不下载不解析（返回的对象是共享的，不要改它）。账本只读 `live_monitor/config.json`、`state/positions.json`、`state/heartbeat.json`，三个文件不变就复用（`_cached_ledger`）。
  - 打开单个样本、它的冻结行情 / K线根数 / 快照只读那一个样本文件（`store.sample`），不再读整个研究。
  - 启动时后台预热：样本缓存 + 各研究样本列表，然后模型复盘列表（`RESEARCH_UI_NO_WARMUP=1` 关掉）。模型复盘列表改在工作台画出第一张图之后再下载。
  - 模型复盘切信号（ZPJ 2026-11-15 说卡）：点队列里的行只挪高亮（`markQueueRows`），不再每次点击重画整个队列两遍；鼠标在一行上停 80 ms 就后台预取那张卡（`prefetchOne`，最多留 6 份、20 s 有效），打开一张后预取下两张 + 上一张；服务端每张卡的历史统计 `_cohort_stats` 按卡缓存，已平仓表重建（文件变）才重算；`loadModelReviewCard` 在右栏已是「当前」时不再调 `setRightPane`（它只会重画随后 renderChart 又画一遍的东西）；载入中又点别的卡不丢，载完自动打开最后点的那张（`pendingOpen`，那一行虚线框）；主图周期标题旁显示每次切换耗时「⏱ 取卡 · 画」（`switchTimeHtml`，`ModelReviewUI.switchTimes()` 留最近 50 次），用来查 ZPJ 那边的卡顿。深链接 / 进入模式 / 改筛选仍整表重画。测试 `tests/test_model_review_switch.cjs`、`tests/test_cohort_cache.py`。
  - 新增读接口时：别在 GET 里用 `store.samples(sid)` 找单个样本（用 `store.sample`），也别为数个数解析全部样本（用 `store.sample_count`）。

- **画线工具的几条约定**（ZPJ 2026-11-15，Claude）：
  - Esc 只退出当前工具（取消拖到一半的线、丢掉没拖框的 Add stage、取消选中框），**不清空草稿**；清空只有「清空草稿」按钮（`exitCurrentTool` vs `clearCurrentDraft`）。行情演变的 4 / 5 键只打开K线框工具，不再是开关。
  - 行情演变的好K / 危险K框：新框和已有框「大半重叠」（共享时间 ≥ 较短框的一半）= 改那个框；挨着画、共用一根K、少量重叠 = 再加一个（`evolution-parts.js` `sameBox`）。
  - 「+ Add stage」在行情演变里也画、能选中。框（ZPJ 2026-11-16 改）：上下边**总是**贴框内K线的最高 / 最低价；左右边画在两根K线之间的缝上（和K线框一样用 `candleBoxCoordinates`），看得出包了哪几根；起点在别的阶段终点 10 px 内 = 从它后一根K开始（两个框共用一条分界线、不共用K），终点在别的阶段起点附近 = 到它前一根K为止（`snapProcessStageBox`）。
  - 行情演变里开着画线工具时，图顶部有「正在画：好K框 … ✓ 画完了 Esc」提示条（`renderActiveToolChip` / `activeToolChipText`，只在 purpose = evolution 时出现），点它 = `exitCurrentTool`（不清空）；右下「退出当前工具」同时变绿。每画完一个好K / 危险K框提示「共 N 个」。
  - 撤销（ZPJ 2026-11-16）：行情演变里「撤销标注（⌘Z）」除了均线笔，也一步步撤销好K / 危险K框、回调结束点、Stage 框、删除标注，以及「清空演变框线」本身（`pushDraftUndo` 在动作前存 `UNDO_DRAFT_KEYS` 这些部分，`restoreDraftUndo` 放回；和均线笔快照共用 `state.maSegmentUndo`，最多 50 步；K线研究及入场后 MA 演变也记录，入场后 MA 的 Stage 框与删除均可逐步撤销）。2026-11-17：行情演变、K线研究及入场后 MA 演变隐藏独立清除框线按钮，统一使用撤销标注。新加会改这些部分的动作时，先调 `pushDraftUndo('名字')`。
  - 复制时间：图上右键菜单第一项「复制时间」；不开工具时 **Shift + 拖动**框出一段，松手复制「起 ~ 止」时间（Shift + 单击复制一根）；普通拖动仍是平移图表。格式同图上十字线，日线及以上只到日期（`copyTimeLabel` / `installTimeCopyDrag`；注意 app.js 另有一个 `barTimeLabel`，别重名）。
  - 行情演变「其他研究里已有」有「全部带入（N）」：对列出的、还没关联的样本逐个带入，最后一次提示合计（`evolution-event.js` `bringAll`）。

- **模型复盘策略筛选与账本（2026-11-17）**：下拉框从独立账本读取正式策略名称，按卡片 ID 匹配交易归属。完整交易在虚拟持仓中按策略查看，点击汇总行也可切换。缺少复盘卡时，可从交易明细定位行情。默认仍打开 Run48 主模型账本，组合单独展示。独立策略历史取前向起点前的滚动记录。点击“合计净R（扣2跳）”循环升序、降序和默认顺序。
- **账本收益率对齐（2026-11-20）**：独立策略总览使用与详情相同的主离场已平仓（`xch3_closed_positions` 存在即采用，否则基础账本），逐笔 `net_2t_r × 初始风险 / 入场价` 相加；字段或笔数不完整显示未知。切换策略重置筛选，独立策略默认前向及扣2跳，原账本默认净收益；同策略保留手选筛选。相邻基础净R列口径未变。针对性测试 `tests.test_shadow_net_percent`、`test_strategy_ledger.cjs`、`test_paper_ledger.cjs` 通过；后端需重启及浏览器实测待验。
- **接口和启用**：`/api/live-monitor/shadow-ledgers` 返回策略汇总和复盘卡片归属，带 `?strategy=正式策略名` 时按需读取对应的前向和滚动历史明细。修改后端后需重启研究台才能启用。

- **模型复盘：评价 + 转入 NiceTrend**（ZPJ 2026-11-16，Claude；决定见 `knowledge/DECISIONS.md` D-44 改、D-63）：
  - 每张卡：入场 / 离场各 Good / Not good / Not sure（点了就存，再点取消；没平仓的离场灰着），判断记录 `judgments.jsonl` 多 `entry_rating` / `exit_rating`。存备注 / 评价 / 画笔用 label `note`，**不自动 📌**；📌（`question`）只由 Q、Bookmark、加疑问标签打上，「Unbookmark」只去 📌。队列状态：`todo` / `noted`（已评/备注）/ `judged`（📌）。
  - 一个「💾 保存（S）」（`saveCard`）；旧的「存入所选」面板去掉（`fileSelected` 和服务端旧 `file` 仍在，测试用）。
  - 「同一段行情的信号」：同品种同周期同方向、触发在这张卡触发前后 80 根内（「范围扩大」= 整张卡的K线），默认勾这张 + 已评过且还没转入的（或已在同一案例的）。「转入 NiceTrend」先存这张卡，再 POST `/api/model-review/cards/<id>/file` `{nicetrend:{card_ids}}`（走已有路由，`model_review.py` 热加载、不用重启）→ `_file_nicetrend`：读各卡已保存的 trigger TF 画笔（不要 `model-` 开头的机器笔），合并去重进一个 STR-V2-0015 案例（笔角色：趋势线笔→evolution_trend_ma、S 线笔→evolution_entry_ma、演变笔→evolution_exit_ma；回调结束点→pullback_end_points；第一个框作主框、其余 extra_*），带 `model_review.signals`，然后 `evolution_sync.sync_case` 同步子研究；每张卡的 `filings.jsonl` 记 `kind: nicetrend`。已在案例里的卡再转 = 更新那个案例（案例K线不变，范围外的笔跳过并提示）。目标研究 `NICETREND_SID`。测试 `tests/test_model_review_nicetrend.py`、`tests/test_model_review_nicetrend.cjs`。

## 2. 页面与代码目录
- 前端：`static/index.html`（主工作台）、`static/app.js`（核心逻辑）、`static/styles.css`、`static/live-monitor.js`（实时监控面板）、`static/paper-ledger.js`（虚拟持仓统计，读 `/api/live-monitor/ledger`）、`static/model-review.js`（模型复盘模式：队列 + 判断面板 + 条件色条 + 存入策略 + 模式内快捷键（捕获阶段注册，先于工作台按键）；卡片载入主图用 `ResearchUI.loadModelReviewCard`；`/#model-review` 直接进入；原 📡 实时信号复盘按钮已隐藏，其虚拟持仓统计在 🧭 里）、`static/macro-chart.js`（模型复盘的小副图：另一个周期、决策时间线、十字线双向联动；T 对调主副图）、`static/sample-batch.js`（右栏「已存样本」：始终按日期分组、每行常驻勾选框、工具栏提供全选/清空/复制路径/复制路径+编号（点勾选框选，点行其他位置照旧打开行情；换研究自动清空勾选，ZPJ 2026-11-12）；行情图下方点某个已存样本的标签后，切到「已存样本」只显示这个样本（行情演变带上同一事件的其他周期），上方「只看图上点的 …」+「看全部」（ZPJ 2026-11-12）、复制样本 JSON 路径 / 「路径+编号」（ZPJ 2026-11-11 起只复制「STR-V2-xxxx/S-xxxx」逗号分隔、不带指令句）；样本标签（ZPJ 2026-11-12）：存在 research_meta.groups，每行下面显示、点标签筛选，勾选后「打标签」：点一下标签 = 勾选的都加上、再点一下 = 都去掉（预置 2-MAs、3-MAs、MA5-10、MA10-20、MA5-20、MA20-35，可自加）；K线研究（research_object = candles：好K、危险K）用另一套标签，和均线研究互不出现（ZPJ 2026-11-14）：K1 / K2 / K3 / K>3 = K线框里几根K（好K 看入场框、危险K 看离场框，按冻结行情的实际K线数，跨午休不多算），加 顶分型 / 底分型 / 顺势K（手动），自定义标签按两类分开记；当前样本画好框就自动选上根数标签，已存样本点「按K线根数建议」才改（经 `/api/strategies/<id>/samples/<id>/candle-bars` 只取根数，新根数换掉旧根数标签）；标签按首字符分行（数字 = 均线条数、MA = 均线配对、其余自定义）；「标签筛选」放在搜索框下面、始终显示所有标签和个数（0 个的变灰），点一下只看这类、再点取消，可多选；当前样本的标签框在 `static/sample-tags.js`（所有标签一次全部列出，点了 = 加上、再点 = 取消，不用下拉；新画的样本按S线笔自动选上、手动点过后不再自动改；打开已存样本只用虚线框提示建议；改的是表单里的 #metaGroups 输入框）；「按S线笔建议」点了才按S线笔所在均线加标签（MA3 不算），每改一个样本追加一个新版本；搜索框按品种 / 代码 / 周期过滤；`app.js` 的 `renderSamples` 经 `window.SampleBatch` 调用，未加载时退回原列表）、`static/evolution-event.js`（行情演变「同一段行情」：同品种几个周期各存一个样本，用 `research_meta.event_id` 串起来，为空时 = 样本自身全称；左侧面板点已标周期打开、点未标周期切过去接着标（带标题和人工方向、定位同一段时间）；主图淡色底带标出其他周期已标范围；右栏 `sample-batch.js` 把同一事件合成一行并列出各周期；样本索引 `current-index.json` 的 `event_group` 给 AI 用；ZPJ 2026-11-10：每个周期的总阐述各写各的，不给周期套固定身份；续画时方向默认随原案例；面板「其他研究里已有」列出同品种同周期、时间重叠的其他研究样本，「带入」= 复制笔（角色对应见 `ROLE_MAP`，K线框按当前K线重算高低、全部带入（第一个作主框，其余加为 extra_*，完全相同的不重复加））+ 记 `research_meta.linked_samples`，并在未手选方向时随它设方向）、`static/evolution-parts.js`（行情演变「一处画、多处存」，ZPJ 2026-11-10：一个案例可放多个入场 / 离场K线框（第一个在 entry_candles / exit_candles，其余在 extra_entry_candles / extra_exit_candles；新框与已有框时间重叠 = 改那个框，不重叠 = 加一个）和回调结束点 pullback_end_points（快捷键 6，≈ 均线同步拐头，不是好K）；面板列出各框和点（可删）并预告保存时同步到哪些子研究；保存提示里显示同步结果）、`static/aesthetic.html` + `static/aesthetic.js`（每日审美复核）、`static/dynamic-ma.js`、`static/bars-dataset-cache.js`、`static/vendor/`（图表库）。
- 后端：`server.py`（服务与路由）、`data_adapter.py`（数据只读适配）、`store.py`（策略、样本修订、冻结行情、研究资料）、`schema.py`（样本校验）、`ma_annotations.py`（均线高亮笔的校验与重算）、`aesthetic/`（审美复核后端）、`evolution_sync.py`（保存 / 删除行情演变案例后，把各部分同步落档为子研究样本：入场K线框→好K、离场K线框→危险K、回调结束点→S-Trend（main_judgment_time）、离场均线笔→入场后演变（关联对应的 S-Trend 子样本）；目标研究编号在 `evolution_sync_targets.json`；子样本 research_meta.synced_from 记来源；位置信息以行情演变为准、每次保存覆盖，outcome / category / note 以子研究为准、不覆盖；去掉的部分软删除）、`model_review.py` + `model_review_engine.py`（模型复盘后端：卡片、冻结复盘行情、判断记录、存入样本；记录在 `strategy-research-v2/MR-模型复盘/<模型版本>/`，引擎经 `live_monitor/run_strategy_adapter.py` 只读加载）。
- 测试：`tests/`（Python `test_*.py` 与前端 `*.cjs`）。

## 3. 读取页面与调试
- **严禁使用任何 QEMU 虚拟机**。
- 读 HTML 或接口：`curl -s http://127.0.0.1:8780/`、`curl -s http://127.0.0.1:8780/api/catalog`、`curl -s "http://127.0.0.1:8780/api/bars?contract_id=tianqin:KQ.i@DCE.p&timeframe=10m"`。
- 快速看页面文字与截图：`/usr/bin/python3 /Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/scripts/controlled-workbench-browser.py capture [--url <url_or_file_uri>] [--out <png_path>] [--window-size 1440,900]`（默认抓 `http://127.0.0.1:8780/` 并截图至 `research-ui/runtime/artifacts/workbench.png`，也支持传 `--url file:///...` 截取本地 HTML mockup，自定义 `--out` 请存放在 `S_Research/research-ui/runtime/artifacts/` 下以免触发工作区外读取提示；页面底部若出现「持续研究状态读取失败：Failed to fetch」是该工具自身转发造成的，用户浏览器里不出现，忽略即可）。
- 页面效果：用户在本地浏览器打开 `http://127.0.0.1:8780/` 按 `Cmd+R` 刷新查看。界面操作流程（画笔、按钮）需用户实际点一遍确认。

## 4. 修改原则
1. **直接编辑源码**：功能或样式改动直接改 `static/` 下文件或后端 `.py`。
2. **审美复核保护**：保留 `/aesthetic.html`、`/aesthetic.js` 和后端 `api/aesthetic` 路由（`e08_backtest/dual_engine.py`、`scorer_v5.py` 仍 import `aesthetic/`）；涉及均线识别或特征改动时，确保 `aesthetic/features.py` 符合规范。
3. **新增图表均线要同时改三处**（2026-11-07 教训：只加显示会导致高亮笔用不了、策略设置保存失败）：
   - `static/app.js` 的 `MAS`（显示、颜色）；
   - `static/app.js` 的 `MA_SEGMENT_PERIODS`（高亮笔可用周期）；
   - `schema.py` 的 `FOCUS_MA_PERIODS`（服务端接受的高亮/重点均线周期，`exit_review.py`、`exit_measurements.py` 也用它）。
   - `data_adapter.py` 的 `MA_PERIODS` 是默认均线配置（颜色、审美复核也用），**不用**为新显示均线扩充：前端按收盘价自算，服务端保存高亮时用 `compute_research_sma` 按收盘价重算。
   - 每根K线（以及每个样本的冻结行情）存的均线字段是 `STORED_MA_PERIODS` = `MA_PERIODS` + 300、600（ZPJ 2026-11-10：K线样本要连同均线位置一起研究）；历史不够长时该字段为 null。11-10 之前冻结的样本没有 ma300/ma600 字段，研究时用冻结的收盘价重算。
4. **`static/app.js` 拆分约定**（用户决定 2026-11-06）：约 456 KB、单行很长，暂不整体拆分。等某块出现难以定位的 bug 或要加较大功能时，再把那一块拆成独立模块，按需逐块进行。拆出的模块参照 `live-monitor.js`、`dynamic-ma.js`、`bars-dataset-cache.js`：单独文件、在 `index.html` 按依赖顺序引入（可带 `?v=` 缓存版本号）、通过 `window.ResearchUI` 等既有接口互通，并加入 `server.py` 的静态文件白名单。
5. **git 由用户自己提交**：改完列出改动文件，不要 commit。
6. **文档**：需求文档写标准（现行需求、完成标准、状态：已实现 / 待验证 / 已验证 / 受阻），handoff 写结果（改了什么、怎么验证的、证据链接、遗留问题）；不再单独新建验收文档。

## 5. 回归验证（改动后必须跑）
本机 `/usr/bin/python3` 是系统 3.9、没有 pandas，**不能**用来跑测试；用项目环境 `.venv`。
```bash
# 在 research-ui 目录：全部 Python 测试（含本地端口 HTTP 测试）
../.venv/bin/python -B -m unittest discover tests
# 只跑本地端口 HTTP 测试组（在项目根目录）
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B research-ui/scripts/run_sandbox_http_tests.py
# 前端测试（必须在项目根目录运行，否则找不到 research-ui/static/...）
for f in research-ui/tests/*.cjs; do node "$f" >/dev/null || echo "FAIL $f"; done
# 审美复核相关的针对性测试（在 research-ui 目录）
../.venv/bin/python -B -m unittest tests.test_aesthetic_features tests.test_aesthetic_loop
```
- 改提示词或其生成路径时，按 AGENTS.md 要求运行 `tests.test_evolution_review_prompt`。
- `index.html` 里的脚本链接带 `?v=` 版本号；前端测试按「可带版本号」匹配，改版本号不用改测试。

- **标签目录删除（2026-11-17）**：当前样本每个标签旁的 × 从当前浏览器的候选目录隐藏标签，同时取消当前草稿的该标签；不改历史样本。均线与K线目录分别保存在 localStorage；预置标签和自动建议也遵守隐藏列表。重新输入同名标签并回车可恢复。测试 `tests/test_sample_tags.cjs`。
- **只读 AI 研究状态/类别标签（2026-11-17，D-55/D-65）**：`strategy-research-v2/MR-模型复盘/sample_intake.py --sync`（与小批量入库命令）在保持 `strategy-research-v2/STR-V2-*/系统记录/samples/S-*.json` 原文件只读与 `updated_at` 排序不动的前提下，把 `AI:已精剖` / `AI:已入库` / `AI:未研究` 与类别标签（`AI:S-Trend`、`AI:轨道-MA`、`AI:彩虹-Fans`、`AI:好K`、`AI:危险K`、`AI:均线离场`、`AI:反例`）同步写入 `static/sample-batch.js` 的 `AI_SAMPLE_TAGS`；工作台顶部筛选栏与列表芯片支持直接筛选，而 `userTagsOf` / `allTags`（`#metaGroups` 编辑面板）完全隔离、绝不把 `AI:*` 写回样本原文件。测试 `tests/test_sample_tags.cjs`。

- **已存样本右键标签（2026-11-18）**：右键样本行弹出当前研究标签目录，已有标签打勾，单击切换并自动追加保存当前样本的修订。使用独立目标列表，不影响批量勾选。AI标签继续只读；点击菜单外、Esc、滚动列表或调整窗口关闭菜单。实现位于 `static/sample-batch.js`，测试 `tests/test_sample_tag_context.cjs`。

- **标签排除筛选（2026-11-18）**：筛选区增加包含/排除模式，标签以“包含”或“不含”区分，多个条件同时满足。AI:* 匹配所有 AI: 标签，含自动 AI:未研究。零计数标签仍可排除。清除筛选和换研究清空两类条件。移除批量“打标签”按钮，右键样本单独打标。

- **新增标签提交（2026-11-18）**：sample-tags.js 同步写入草稿 research_meta.groups 和 metaGroups 表单，再派发 input。输入法组字中的 Enter 只确认文字，失焦时提交仍在输入框的标签，避免点击保存遗漏。记忆目录显式使用当前研究类型，Enter 后清空输入以防失焦重复。测试 test_sample_tag_input.cjs，隔离 Store 保存/重读/修订验证通过。

- **保存性能（2026-11-18）**：Store.refresh_research 复用保存流程已读样本，循环中复用研究配置；离场 MA 证据采用 Store 实例内最多512项缓存。缓存仅复用已通过冻结身份/摘要检查的结果，样本内容、数据引用及对象、证据文件、相关代码或路径组件变化时重新验证。首次保存仍需建立缓存，大型旧格式快照保守走完整读取。后端改动需重启服务，验证结果见 strategy-research-v2/handoff.md 顶节。

- **模型复盘整合与虚拟持仓三段重构（2026-11-19）**：
  - 模型复盘整合回主工作台：取消全屏接管右侧面板/周期栏的独立模式，左侧通过 `📦 合约` / `🧭 信号`（`#contractsPanel` ↔ `#modelReviewQueue`）切换，停用耗性能的底部 SVG 色块（`#modelReviewGates`）、宏观小副图（`#modelReviewMacro`）及重复右栏（`#modelReviewSide`），保留正常工作台周期切换与右侧画线标注，图表顶部显示 2 行轻量信号复盘栏（`#modelReviewBanner`：`📌 疑问`、入/离场评价、备注 `#mrNote`、`💾 保存`、`📋 复制此条` / 队列头部 `📋 复制给AI`）。
  - 精简信号展示与多策略聚合：`model_review.py`（`HIGH_RETURN_REVIEW_STRATEGIES` 同步扫描 `forward_since_2026_11_09` 与 `rolling_window`）及前端 `cardStrategies(c)` 在 `strategies` 字段完整记录同 K 线命中的所有策略并移除齿轮/噪声警报标签。
  - 图表下标在位点击与及时同步：在正常行情图直接点击底部 `⚡模型` 标签（`[data-mr-hist-card]` → `ModelReviewUI.previewOnChart` → `ResearchUI.showModelReviewOverlayInPlace`）即在当前实时行情上原位绘制入场、初始止损与离场线及顶部备注栏（无需切出合约目录或替换 K 线，再次点击同卡片或点 `✕ 关闭` 取消）；`model-review.js` 每 30 秒后台轮询 `/api/model-review/cards`（ETag/304），`app.js` 在 K 线新增或点击刷新按钮时同步刷新信号列表，并在 `list_cards` 中跳过无 `last_time` 影子开仓的冗余 K 线读取。
  - 虚拟持仓三段联动重构（`static/paper-ledger.js`）：上段合并 24 席前向影子汇总与独立策略年化/回撤总榜为单一可点击/可排序总表（含 `Run48 主模型（原账本）` 首行与可折叠 Cap-7 组合账本）；中段第二顺位固定展示当前选中策略的联动筛选、10 项指标卡片及累计收益率/R 曲线；下段展示当前选中策略持仓、可折叠六维归因表及交易明细。回归见 `tests/test_model_review_frontend.cjs`、`tests/test_model_review_nicetrend.cjs`、`tests/test_paper_ledger.cjs` 及 Python `tests.test_model_review` 等。

- **筛选结果全选（2026-11-19）**：已存样本工具栏在清空前增加全选，使用 `SampleBatch` 当前 `ctx.shown`，覆盖搜索、包含/排除标签及图上标签聚焦后的全部结果（含滚动区域外及行情演变合并行的匹配成员）。重复点击保持选中，保留原有勾选；清空取消全部勾选，换研究继续清空。空结果禁用。前端回归 `tests/test_sample_select_all.cjs`；用户刷新生效。

- **零遮挡动态均线状态看板 `v4`（2026-11-19，现行默认）**：`static/dynamic-matrix.js`（配合 `live_monitor/dynamic_blocks/v4_engine.py`、`live_monitor/ma_dynamic_state_scanner_v4.py` 及 `server.py` `GET /api/dynamic-state/matrix?version=v4` 默认；`v1`/`v2`/`v3` 均只读冻结并在 `?refresh=1` 返回 `409`）。核心升级：① 消除 `evalTriadAtV4` 全部硬编码魔法窗（按 `f/m/s` 缩放预热、稳态载体时长、`hadPb_f`/`hadCorr_m` 与同交叉区间峰比，含连续两根逆栈防单根甩尾）；② 平行轨道 `Stage4_ParallelOrbit` 严格限定 `ORBIT_PAIRS = 20-35 / 35-50 / 50-60`（`5-10-20`、`10-20`、`35-60-120` 不再发平行轨道；要求上游 `MA10..p2` 严格序与收盘守 `MA35` 及 `MA20-0.35ATR`，消除 `OI2701 1d` 误报），采用方案 A 轨道主显锁定并合并同向 `S3`（`🟦轨+🚀S3`），多轨重叠并集高亮 `[20,35,50]`/`[20,35,50,60]` 并提权 `🟦轨·2重`/`3重`（`ACTIVE_ORBIT_BOOST`），同时保留 `Stage4_CruiseOrbit`（`🔹过渡`）脱离 `NEUTRAL` 误报，抽屉新增 `🟦 平行轨道` 与 `🟠 二段背离` 筛选键；③ 仅对 `(10,20)` / `(20,35)` 开放独立宽距双线（不用 `MA50`/`5-10`/`35-60`）；④ 新增三层通用一段 vs 二段背离 $\mathcal{D}(f,m)$（`5×10` 移交、`10×20` 橙标否决下级 `S3/A`、`20×35` 红标主波衰退）；⑤ 高位紧旗“以横代调”解耦 `STATE_C_CASCADE_DECEL` 与防逆势 `35-60-120` 篡夺方向。回归见 `tests/test_dynamic_matrix.cjs` 与 `tests/test_dynamic_matrix_v4.py`。

- **零遮挡动态均线状态看板 `v3`（2026-11-19，已冻结）**：`static/dynamic-matrix.js`（配合 `live_monitor/dynamic_blocks/v3_engine.py`、`live_monitor/ma_dynamic_state_scanner_v3.py` 及 `server.py` `GET /api/dynamic-state/matrix?version=v3`；冻结保留 `v1`/`v2`/`v3` 快照并在 `?refresh=1` 返回 `409`、缺失版本返回 `404`）。包含双底轨+两泳道优先级胶囊（`Stage3` 优先、`S3+B` 并存如 `🚀S3②+🟠B`）、严格单棒宽度 `t+1` 临界刻度、`🙈 盲判隐后`（隐藏 `>t` 标注）、按 K 线键隔离暂存笔记与直接 `POST /api/strategies/STR-V2-0012/samples`（`outcome="pending"`，不碰右侧草稿/编辑状态）及含 `2d` 的 9 周期全市场抽屉。回归见 `tests/test_dynamic_matrix.cjs` 与 `tests/test_dynamic_matrix_v3.py`。

- **零遮挡动态均线状态微轨与全周期矩阵看板（2026-11-19，`static/dynamic-matrix.js`）**：
  - **主图零遮挡微轨（`#dynamicStateLayer` + `#showDynamicStateOnChart`）**：紧贴底轴上方画 `4px` 状态色带与去重底标胶囊（`🚀S3` / `🟢快缓` / `🟠慢缓快冲` / `🔴三级减速`）；悬停/点击锁定 K 线 $t$ 时仅在 $\le t$ 左侧描出活跃三线、仅在 $t+1$ 柱画 `1` 根 K 线宽的 `P_keep` / `P_expand` 短刻度线，$t+2$ 及右侧后续行情 100% 留白无遮挡。
  - **顶部 2 行走一步看一步 HUD 与共进采样栏（`#dynamicStateBanner`）**：实时展示阶段、渗透深度 $N^*$、斜率梯度（`d3/d5/d10/d20`）、下一根临界价与 `ATR` 安全垫，并提供 `[👍 良性顺势]` / `[⚠️ 慢缓快冲·最后一涨]` / `[🛑 高危应退/空仓]` + 一句话备注 + `[💾 存入样本]` 一键入库。
  - **左侧三切一抽屉（`#dynamicMatrixPanel`，`🌀 矩阵` 按钮）**：提供本图拐点巡检（纯前端即刷新即用）与全市场 `15×9` 矩阵（`GET /api/dynamic-state/matrix`，需重启研究台后端生效）。回归 `tests/test_dynamic_matrix.cjs`。

- **动态矩阵池全屏看盘看板（2026-11-19）**：
  - **后端纯只读路由模块**：`dynamic_pools.py`（消费 `live_monitor/dynamic_blocks/v4_engine.py:analyze_timeline_v4` 与 `data_adapter.bars` 全量读取 + `WARMUP_BARS=360` 二分预热切片；内置双层有界缓存 `_CLEANED_BARS_CACHE` / `_TIMELINE_CACHE` 规避 `data_adapter._CACHE_LIMIT=128` 抖动，并支持按需 `ProcessPoolExecutor` 并行），在 `server.py` 暴露 `GET /api/dynamic-state/pools`（支持 `start_date`/`end_date`、`mode=as_of|window`、`entered_only`、`include_mt4`、`timeframes`含可选 `3m` 及交易节 `s30m/s60m/s120m`，自动跳过 MT4 不支持周期记入 `skipped`；不修改冻结矩阵接口 `/api/dynamic-state/matrix`）。
  - **全屏纯数据驱动前端**：`static/dynamic-pools.js`（挂载于顶栏 `#modelReviewToggleBtn` 右侧 `#dynamicPoolsToggleBtn` 及 `#dynamicPoolsPage`，**100% 遍历后端 `pools[]` 自描述结构渲染**，零硬编码 `pool_id` 或状态公式；纯手动刷新、默认近 5 天、多头红 `#dc2626`/空头绿 `#16a34a`、每池按进入时间倒序置顶；「看图」严格按关看板→勾 `#showDynamicStateOnChart`→切合约/周期→跳 K 线并 `DynamicMatrixUI.setLockedTime` 四步执行）。回归 `tests/test_dynamic_pools.py` 与 `tests/test_dynamic_pools.cjs`。

- **动态状态横幅布局（2026-11-19）**：仅 `#dynamicStateBanner` 使用固定单行标题、固定两行描述（CSS两行截断，始终预留两行高度）、首排右对齐导航，避免十字线状态文字长度变化触发图表尺寸反馈。`.dyn-banner-copy` 点击或Enter/空格复制完整textContent；不从可见截断内容取值。测试 `tests/test_dynamic_banner_copy.cjs`。

- **统一左栏导航和调宽（2026-11-19）**：三面板使用 `.contracts-view-switch`，矩阵/信号次级动作单列。`#sidebarSplitter` 是工作区静态绝对定位手柄，`--sidebar-width` 共享三面板，180–600px、localStorage `research:sidebar-width`，双击恢复226；折叠及全页账本/审美截图隐藏。右栏 `splitterLimits` 取当前左轨宽，不读被隐藏的合约面板。调宽中暂停实时刷新。信号捕获快捷键忽略 separator，矩阵打开等待信号退出成功，拒绝退出则保持原模式；信号异步返回要检查仍在信号模式。回归 `test_frontend.cjs` / `test_dynamic_matrix.cjs` / `test_model_review_frontend.cjs`。

- **固定左栏导航与账本入口（2026-11-19）**：三个aside直接子级 `.sidebar-nav-head` 共用sticky/top:0和内外距；统一scrollbar-gutter预留空间，导航38px、按钮30px。信号次级动作移出sticky头。顶栏保留modelReviewToggleBtn ID，点击直接开/关账本，active依据ledgerPage。paper-ledger影子持仓使用默认关闭details，pl-detail-panel紧接总览、Cap7区放在其后。浏览器证据research-ui/runtime/ui-verification/sidebar-ledger/；回归限制见研究handoff顶节。

- **收藏夹（2026-11-20）**：static/favorites.js在最后加载，右侧favoritesTab复用saved浏览保护。GET/PUT /api/favorites通过favorites.py在Store.root/favorites.json独立存储，锁与原子写保护。样本按strategy_id/sample_id，信号按queue_id/card_id，取消不要求源仍存在。源样本只读，信号疑问标记独立。新脚本已列入同步清单；回看与验证见研究handoff顶节。

- **MT4加载响应（2026-11-21）**：dynamic-matrix.js的V4同步API与分段UI使用同一generator；2000根起分段，双rAF后启动，8ms软预算，代际+数组+尾部身份校验。覆盖层时间二分后坐标精检；不截历史。测试test_dynamic_matrix_chunked.cjs与等待异步完成的test_dynamic_matrix_v4.py。冷态API仍读取全量，证据和限制见研究handoff顶节。

- **动态状态图层默认关闭（2026-11-21）**：`static/index.html` 的 `#showDynamicStateOnChart` 不带 `checked`。刷新后默认不显示，用户手动勾选可显示、再次取消可隐藏；浏览器及动态矩阵前端测试通过。

- **收藏夹批量编号（2026-11-21）**：`favorites.js` 的收藏行可逐条勾选；全选仅加入当前搜索及“全部/样本/信号”筛选所显示的条目，清空取消全部勾选，复制编号输出样本 `STR-V2-xxxx/S-xxxx` 或信号 `queue_id/card_id`，逗号分隔。已存样本区不再显示“标签筛选”标题，筛选功能保留。`test_favorites.cjs`、`test_sample_batch.cjs` 与浏览器交互已验证。

- **收藏夹样本识别与冻结行情预览（2026-11-21）**：样本收藏首行显示“样本号 品种名称 周期”，目录中文名去掉“加权指数”，无中文名回退英文代码；整行按 long 浅红、short 浅绿复用样本区背景。新收藏持久化 `contract_name`，旧收藏按当前 catalog 动态补名。收藏查看请求 `dataset?preview=1`：首次从完整校验的冻结数据生成“最早标注前 800 根至最晚标注后 240 根”的持久化只读切片，存于 `research-ui/runtime/cache/favorite-sample-previews/`；后续服务重启仍直接读取。真正转入当前样本编辑时才重新加载完整冻结行情，不能把切片用于保存。S-0613 从 165081 根缩至 873 根、响应约 561 KiB；切片生成后重启服务的首次请求 0.02 秒。浏览器另缓存最近 2 条、2 分钟；完整数据服务端缓存最近 2 条。后端需重启。

- **信号收藏保持右栏（2026-11-21）**：从收藏夹点击信号时，`openFavoriteSignal` 通过 `keepRightPane` 把信号行情与横幅载入主图，不调用 `setRightPane('current')`，右栏继续显示收藏列表；普通信号队列打开卡片仍沿用原切换行为。`test_favorites.cjs`、`test_frontend.cjs`、`test_model_review_frontend.cjs` 通过，并在正式 8780 页面验证生猪 30m 信号载入后收藏夹仍为选中且可见。

- **收藏信号轻量图上预览（2026-11-21）**：收藏夹信号不再下载整套模型复盘列表、不进入 `state.on` 信号模式，也不调用完整 `openCard`；直接请求单卡端点，再使用 `previewOnChart` / `showModelReviewOverlayInPlace` 在当前行情图叠加信号。普通信号队列仍保持原流程。`test_favorites.cjs`、`test_frontend.cjs`、`test_model_review_frontend.cjs` 通过。

- **收藏信号跳转与左栏恢复（2026-11-21）**：仅画 overlay 不会把收藏信号对应的冻结行情载入主图，且从信号模式返回时可能留下左栏隐藏状态。现改为单卡端点 + `openCard` 载入卡片微周期冻结行情，但先强制 `state.on=false` 并调用 `applyMode()` 恢复普通行情布局；`keepRightPane` 保持收藏夹。不可只用 `previewOnChart` 代替行情载入。

- **收藏夹最近变化排序（2026-11-21）**：新收藏由服务端写入 `favorite_created_at` / `favorite_updated_at`；GET 时只读源样本的 `updated_at` 作为 `source_updated_at`，不改样本或收藏文件。前端取收藏更新时间与源样本更新时间的较新值倒序；无时间的旧收藏按文件追加顺序倒排。搜索及全部/样本/信号筛选后继续按同一规则。客户端提交的时间字段会被服务端剥离，不能伪造置顶时间；重复发送相同元数据不刷新时间。后端重启后生效。

- **收藏样本与已存样本行情一致（2026-11-21 修订）**：收藏夹打开样本现请求完整 `/dataset`，与已存样本入口使用同一份冻结 K 线及 `loadSnapshot` 聚焦逻辑。旧 `preview=1` 切片会截掉前后行情和对应信号位置，不满足两处显示一致的要求。大样本首次请求和绘制会较慢；不再以切片速度作为该入口的验收指标。

- **已存样本只读图信号卡（2026-11-21 修订）**：`drawAnnotationsBase` 的只读分支会提前返回；`drawSavedAnnotations` 现在在该分支重绘图底的机器信号卡。信号索引固定引用 live 列表，避免收藏信号切换研究队列后污染行情图。信号只在当前可见窗口且存在精确同时间 K 线时绘制。

- **只读行情信号线修复（2026-11-21）**：只读样本图每次重绘时，`drawSavedAnnotations` 同步重建历史信号虚线、当前卡入场/止损/出场叠加与底部信号卡。此前仅重建底部卡，平移或刷新标注后会出现卡在而虚线和出场点消失。正式页面 `STR-V2-0012/S-0005` 验证：6 个底部卡、8 条历史信号标记；点击 +3.83R 卡后入场线和出场线各 1 条。

- **信号横幅简化（2026-11-21）**：`#modelReviewBanner` 第一排右侧导航仅保留收藏星标。点击左侧信号信息或聚焦后按 Enter/空格复制 `信号卡片：queue_id/card_id`，供 AI 在项目中定位；前端测试和浏览器反馈已验证。

- **预备役前向信号图上标签（2026-11-21~22）**：`server.py` 白名单加入 `/incubator-signals.js` 并新增带 ETag/stat 缓存的只读接口 `GET /api/incubator/signals`（读 `live_monitor/state/incubator/signals_index.json`）；前端新增 `static/incubator-signals.js`、`.chart-overlay-toggles` 独立开关 `#showIncubatorSignalsOnChart`（`显示预备役 🧪`，记忆到 `localStorage`）与靛蓝底色 `.inc-hist-card`（堆叠避让正式影子 `.mr-hist-card`），点击卡片调 `showModelReviewOverlayInPlace` 在位画入场/止损/平仓线，30s 静默轮询与行情刷新同步更新；`static/paper-ledger.js` 最下方新增 `🧪 预备役前向观察区`（`.pl-incubator`），汇总各预备役前向笔数、扣 2 跳胜率/净 R 与明细跳转。测试 `tests/test_incubator_api.py`、`tests/test_incubator_signals.cjs`、`tests/test_paper_ledger.cjs` 通过；后端需重启 8780 生效。

- **预备役 `EXIT_ALERT` 离场警示渲染（2026-11-21）**：`static/incubator-signals.js`、`static/app.js`、`static/styles.css`、`static/index.html` 支持 `signal_kind === 'exit_alert'` 离场警示信号：图上垂直标记为玫红 `#db2777` `⚠️平多`/`⚠️平空`（带 `反+x.xA`），底缘卡片 `.inc-hist-card.exit-alert` 显示 `⚠️离场 平多/平空` 与 `反+x.xA` / `待观察`；点击卡片调 `showModelReviewOverlayInPlace` 在位画 `⚠️ 预备离场`、`二波极值参考` 及事后 5K 反抽/顺延。静态资源版本已升级（`Cmd+R` 刷新浏览器生效；若 `8780` 此前未重启以加载 `/api/incubator/signals`，仍需重启 `8780`）。`test_incubator_signals.cjs`、`test_incubator_api.py` 与 `live_monitor/test_incubator.py` 通过（注：`test_model_review_switch.cjs` 因既有的 `model-review.js` `queueCardUrl` 注入缺失失败，未改动该旧文件）。
