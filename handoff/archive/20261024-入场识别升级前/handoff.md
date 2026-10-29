## 2026-10-23 退役盲评页面冗余清理

- 用户明确授权删除冻结盲评实验相关冗余文件和记录，以减少磁盘占用。已清理，未撤销后台冻结与比较方向，未新增自动编排。
- 删除源文件：`research-ui/static/lab.js`、`lab.css`、`tests/test_research_upgrade_lab_behavior.cjs`；同步更新发布脚本、发布测试清单和 `SOURCE-FILE-MANIFEST.txt`。三文件删除前与HEAD一致，可从Git提交 `cd7e51705931e3a0bf44b7b1356102ef693eff7c` 恢复。493字节的旧地址跳转壳、server的302/404保护、后台Lab/evaluation/K模板及后端测试保留。
- 删除主要载荷：`runtime/tests/research-upgrade-20261023/project/` 隔离项目副本（20,815个文件，约13.53GB逻辑容量）。删除前全树核对无符号链接、无多硬链接、无跨设备目录、无打开文件或运行服务；正式8780指向本项目根与正式研究存储。
- 另删除10个明确退役页面专属临时文件：Lab API响应、三个模式截图、两张交集检查截图、Lab UI文本、上轮before副本中的旧lab.html/js/css。外围精修证据、最终回执、正式数据保护记录与独立复核摘要保留，未整包删除验收目录。
- 空间结果：合计移除20,828个文件，逻辑容量约13.5301GB；可用磁盘空间实测净增471.9MB。逻辑容量不等于实际释放空间，APFS共享块、快照及并发磁盘活动可能影响差额。原验收目录现约5.4MB。清单和空间读数见 [清理回执](../runtime/tests/lab-cleanup-20261023/cleanup-manifest.json)。删除动作一次完成；回执收尾的Path索引笔误已修正，没有重复删除。
- 正式保护：21,537个正式行情/研究文件的路径、inode、大小和mtime逐项一致；研究文件另核对内容摘要。无新增、改写、丢失。正式AES没有独立lab目录，未删其中任何资料；GitHub备份、正式行情和原始标注均保留。[保护结果](../runtime/tests/lab-cleanup-20261023/data-preservation.json)。
- 验证：后端64项中54通过、10项Windows/PowerShell发布同步明确跳过；精修前端行为、app.js/aesthetic.js语法检查通过。正式服务8项HTTP检查通过，研究台与每日复核可访问，旧地址跳转正常，退役脚本及别名404，行情目录21合约/18周期。服务仍为PID17050，无需重启。[后端日志](../runtime/tests/lab-cleanup-20261023/backend-regressions.log)、[前端日志](../runtime/tests/lab-cleanup-20261023/frontend-checks.log)、[正式HTTP](../runtime/tests/lab-cleanup-20261023/production-http.json)。
- 分工：调度参数指定Astra High作只读依赖和磁盘审计、Luna High作源码及发布清单清理；主代理执行固定路径删除、正式数据核对与文档更新。运行通道未另行回传实际模型标识。GitHub状态：本轮和上一轮界面收敛均尚未提交或推送。
- 下方“暂留源码”和隔离副本相关描述为清理前历史；删除清单以本节为准，保留历史验证结论。

## 2026-10-23 界面收敛为研究台与每日审美复核

- 用户最新决定：仅保留研究台与每日审美复核，不保留独立冻结盲评实验页面或高级实验入口。本节取代下方升级记录中的Lab页面使用方式；旧记录保留为变更历史。
- 已实现：主导航移除实验和天勤采集清单链接；研究台精修不再生成实验链接；每日复核按钮改为“在研究台中精修”。旧 `/lab.html`（含旧查询参数及解析路径别名）302跳转 `/aesthetic.html`，不携带实验参数；兼容HTML也只做跳转，无实验表单。旧lab.js/css的公开路径和解析别名返回404，文件暂留源码用于历史追溯。
- 保留范围：后台冻结/比较模块与API、全部原有评价和实验数据、天勤采集及清单维护服务。本次没有实现自动实验编排或新训练流程，不能将取消页面写成这些功能已经上线。
- 实际模型调度：Astra High只读核对方案、路径别名与范围；Luna High实施5个源文件并运行指定回归；主代理完成文档、HTTP检查与正式浏览器验收。没有改变全局模型配置。
- 验证：Node语法检查、精修捕获行为回归、审美features/loop/captures共34项测试全部通过；使用既有CRLF口径的diff检查通过。临时HTTP服务15项入口/资源/别名检查通过。见 [HTTP](../runtime/tests/two-entry-ui-20261023/http-routes.json)、[Python回归](../runtime/tests/two-entry-ui-20261023/aesthetic-unittest.log)、[精修行为](../runtime/tests/two-entry-ui-20261023/capture-frontend.log)。未新增测试标签，不重复开展策略或收益实验。
- 正式部署：原Python PID8898停止，新PID17050使用本项目 `.venv/bin/python`、本项目cwd和 `strategy-research-v2` 存储根监听8780。正式HTTP核对21合约/18周期，旧实验地址重定向与资源退役通过；[部署回执](../runtime/tests/two-entry-ui-20261023/deployment.json)、[正式HTTP](../runtime/tests/two-entry-ui-20261023/production-http.json)。
- 实际浏览器：研究台显示CZCE.OI701日线425根行情，顶栏仅有每日复核页面链接；每日复核显示KQ.i@SHFE.ni 1m空头MA10图，按钮文案正确；旧实验地址跳转后可返回研究台。精修保存/回读以本轮既有行为回归验证，没有在正式资料写入人工测试评价。[界面回执](../runtime/tests/two-entry-ui-20261023/browser-acceptance.json)。用户已有窗口未被强制刷新。
- 资料核对：改动前1191个原有研究文件全部原字节保留，无丢失；正式每日复核打开时，现有兼容机制为旧队列追加89份来源冻结和1份队列侧车，未提交人工形态判断、实验或capture精修记录。新增追溯资料保留，不手动删除。[资料核对](../runtime/tests/two-entry-ui-20261023/data-preservation.json)。源文件及文档变更前副本位于 `../runtime/tests/two-entry-ui-20261023/before/`。
- GitHub状态：本轮页面收敛尚未提交或推送；此前GitHub备份及升级提交仍保留。当前标准见根需求顶节，日常使用见根 `WORKFLOW.md`。

## 2026-10-23 入场识别研究闭环升级与施工前备份

- 当前状态：本轮功能已实现，正式8780已载入新版；后端、前端独立复核和真实浏览器关键流程验收通过。用户授权为先备份，再完成施工与各项功能验收；范围是 S-Trend-Pullback-Resume 入场识别研究，批量复核不要求文字。
- 备份：[pre-research-upgrade-20261023](https://github.com/zpjingok/projectai-source/releases/tag/pre-research-upgrade-20261023)，私有仓库中的21个附件。源码257项、研究/截图1195项、行情19181项，共20,633项，展开13.21 GB；全部附件从远端下载到空目录逐文件校验，冻结对象引用也验证通过。恢复入口见 [备份回执](../checkpoints/pre-research-upgrade-20261023/README.md)。Git tag锚定dc60bd0；当时未提交状态和STR-V2-0011删除状态由ZIP恢复，不能只检出tag或覆盖旧目录。
- 新增精修闭环：AES当前候选以同一冻结来源打开研究台；趋势/S线、判断点及K框与机器解释分层。形态、解释、时点独立，可留空；失败保留草稿，追加保存有请求幂等和修订冲突保护。保存返回精确日期/批次/候选/解释；旧队列侧车标明重新冻结，不改原队列。
- 均线组合：S10/背景20、S10/背景25、S10/背景60、S10/辅助20/背景35分别计算和绘制。各组合有独立capture身份/草稿/评价，切换不复制标签。MA25显示能力与旧31维打分器分开版本管理。
- 冻结研究实验：`/lab.html` 支持候选盲评与完整区间漏识别，冻结行情完整前缀、模型、训练来源、规则、预算和候选并集。现行候选生成器、四种组合、简单基准、手工K模板可在同一实验比较。跨周期/同产品重叠事件分组，事件级一对一匹配最大化配对数，再最小化时间误差。
- K模板：读取现有K-好K人工单根/组合框，53条有效来源；提供MA、K、两者交集对照。模板相似度不作收益概率，重叠来源事件排除。旧每日100个配额和like/dislike流程保留。
- 指标口径：旧“真实准确率”明确为历史行级交叉验证；界面分别显示批次冻结模型和最新模型。未评价/未完成/分母为零保持未知。完成抽样预算不代表完整覆盖。完整区间的人工标记匹配可报告漏识别；未评价额外机器命中时精确率保持未知。历史10月21日“真实泛化”、10月22日“高胜率”的说法保留为历史记录，以本节口径为准；形态高分尚未证明胜率或仓位意义。
- 训练边界：精修反馈与实验结果已能追加、回读、对照，但本版不自动混入旧31维打分器训练。原每日标签仍按原训练流程工作。新版规则和K模板需要真实人工评价后才能判断识别效果；本次不宣称排序器提升、独立样本外优势或盈利能力。
- 计算边界：完整历史前缀100,000根、K模板目标区间2,500根、完整区间图25,000根，超限明确拒绝，不静默截断或用600根替代长历史。完整前缀负载不因仅缩短起点消失。
- 自动回归：Python运行322项，311通过、11跳过。跳过包含需要Windows/PowerShell的发布同步测试，未声称Windows端实测。2个旧断言在施工前备份中同样失败，按当前字段契约更新后通过。12套CJS前端行为回归和3个JS语法检查通过。日志：[Python](../runtime/tests/research-upgrade-20261023/final-python-regression.log)、[前端](../runtime/tests/research-upgrade-20261023/final-frontend-regression.log)。
- 独立复核：冻结后源数据/模型改变、未来柱不变性、长前缀反例、多空/事件分组、非空K模板两种实验、同产品重叠排除均通过；时点匹配1000组随机小集合与穷举最优结果一致。见 [独立复核](../runtime/tests/research-upgrade-20261023/review/final-review.md)，候选/区间实际响应的前端六组关闭结果见 `../runtime/tests/research-upgrade-20261023/review/frontend-final-results.json`。模拟价格只用于软件检验，未作为研究收益证据。
- 真实浏览器：8794完整隔离副本实测MA25趋势/S片段、5根K框、无文字保存/回读/精确返回；MA60未知轴保存、三线切换、组合标签隔离、原研究台未存草稿保留；候选单条与连续两条盲评、完整区间确认门槛/多空标点/保存/揭示/重开；MA-only/K-only/交集显示与已保存评价只读；候选MA20无交集不显示K证据，切MA25显示该角色实际交集；人工目标与每组漏识别的文案分开。证据：[持久化](../runtime/tests/research-upgrade-20261023/browser-final-persistence.json)、[精修回读图](../runtime/tests/research-upgrade-20261023/capture-saved-reloaded.jpg)、交集图（退役页面截图已按用户授权清理，历史验证结论保留）。测试标签不代表ZPJ真实形态判断。
- 正式部署：仅停止原Python服务PID15608，未停止其IDE父进程；新版PID8898，cwd与storage root均核对为本项目，端口8780绑定127.0.0.1。catalog读取21合约/18周期；正式主研究页出图且S-Trend列表154样本；正式Lab实验列表为空，无测试记录混入。日志 `runtime/logs/research-ui-20261023-upgrade.log`；[部署回执](../runtime/tests/research-upgrade-20261023/production-deployment.json)、[正式图](../runtime/tests/research-upgrade-20261023/production-workbench.jpg)。用户已有页面没有被强制刷新；新Lab默认日期按浏览器本地年月日显示，LA跨UTC日实测为2026-10-23。
- 数据保护：正式研究数据1190项与施工前备份逐文件相同，无新增、丢失或改写；handoff文档是单独记录的预期变更。见 [保护核对](../runtime/tests/research-upgrade-20261023/formal-data-final-preservation.json)。没有运行正式扫描、训练、采集或收益回测来制造验收结果。
- 发布清单：补全aesthetic包、AES/Lab静态文件及新测试；Windows发布脚本的实际执行因当前设备是Mac而未验证。
- 实际分工：研究方案与独立研究复核为gpt-6-astra/ultra，工程方案为gpt-6-astra/high，三路施工为gpt-6-luna/high。按真实调用参数记录，未修改全局设置。
- 使用步骤见 [WORKFLOW](../WORKFLOW.md)“入场识别研究”；标准见根需求。施工前文档快照见 [归档](../handoff/archive/20261023-识别研究升级前/README.md)。GitHub源码已同步至 `zpjingok/projectai-source/main`，功能提交 `9193aad`，43个明确选定的源码/测试/文档/备份回执文件。正式研究资料的既有本地改动与STR-V2-0011删除未混入源码提交，已由施工前Release保全；备份Release保持不变。

## 2026-10-22 每日审美复核配额扩容至100个与高分好形态优先供给

- **背景与痛点根因**：
  - 用户反馈近期复核体验较差，每日推送图形大量不符合审美预期，频繁点击 dislike 且看不到正向进展；同时要求将每日复核批次容量由 50 个提升至 100 个，期望看到越来越接近手绘种子（seed）的高胜率入场形态。
  - 核心排查：原抽样机制采用主动学习不确定性边界采样（Uncertainty Sampling），`boundary` 规则专门挑选模型打分接近 0.5 的模糊样本（`abs(score - 0.5)` 最小），在真实金融 K 线中打分 0.5 的往往是均线混乱、形态破损的瑕疵样本，导致高达 67.3% 的 dislike 率；而模型实际上对候选池中 2.3 万+ 样本给出了 >= 0.7 的高分（>= 0.9 高达 7,473 个），却因“确定性太高”而被过滤。
- **机制重构与配额翻倍（50 -> 100）**：
  - 在 `research-ui/aesthetic/workspace.py` 中重构抽样配比：
    - `QUOTA = {"top_score": 60, "similar": 25, "drawing": 10, "random": 5}`（总计恰好 100 个）。
    - 废弃原 `boundary`（挑 0.5 模糊图）逻辑，替换为 `top_score`：按各个周期级别（round-robin）降序选取模型预测分最高的优质候选（`-c["score"]`），保证各周期顶尖形态均衡呈现。
    - 扩大 `similar` 配额至 25 个（基于特征空间与用户历史点赞 seed 欧氏距离最近的样本，历史满意度高达 66.4%）。
    - `drawing`（10 个）：匹配三种典型手绘特征的样本，并按模型打分降序优选，自动消除缠绕杂乱图。
    - `random`（5 个）：保留少量探索采样，供周报无偏估算基础审美符合率。
  - 向后兼容机制：`_build_queue()` 兼容 `top_score` 与旧 `boundary` 键；`target_size` 沉淀到队列 JSON 中；`view()` 与 `extend()` 的满额检查使用 `target = latest.get("target_size", min(50, sum(QUOTA.values())))`，确保从历史 50 个批次无缝平滑过渡至 100 个批次。
- **前端与交互更新**：
  - `research-ui/static/aesthetic.html`：扩展按钮更新为 `<button id="extendBtn" type="button" hidden>再复核 100 个</button>`。
  - `research-ui/static/aesthetic.js`：`extend_size` 降级默认值更新为 100，提示文案自动匹配实际批次容量。
- **实盘批次与生产验证**：
  - 重新生成今日第 8 批次队列（`2026-10-22.b08.json`），实测结构：
    - 总计 100 个样本（`top_score`: 60, `similar`: 25, `drawing`: 10, `random`: 5）。
    - 质量分布：平均打分 **0.8605**，打分 >= 0.7 达 **79 个**，打分 >= 0.9 达 **71 个**（超 70% 极高置信度好形态）。
  - 重启 8780 端口研究台服务守护进程，curl 实测 `/api/aesthetic/queue` 状态：
    - `date: 2026-10-22`, `batch: 8`, `total: 100`, `done: 0`, `extend_size: 100`。
    - 首个 item 请求 `/api/aesthetic/item/...` 正常返回 250 根历史 K 线与 9 组 MA 指标数据。
- **回归测试**：
  - 更新 `research-ui/tests/test_aesthetic_loop.py` 中 `test_quota_totals_one_hundred`。
  - 运行 `cd research-ui && ../.venv/bin/python -m unittest tests.test_aesthetic_features tests.test_aesthetic_loop`：27 项单测全部通过（耗时 2.18s）。
  - 本批改动尚未同步至 GitHub。

## 2026-10-22 GitHub 同步回执（代码与文档）

- 已将研究台、天勤清单工作流和项目文档的 46 个明确选定文件提交到 `zpjingok/projectai-source/main`，提交 `c95c8e7`；推送成功。下方各功能的“尚未同步”是当时实施状态。
- 本批不包含正式行情、审美标注/队列/模型、策略样本、冻结数据对象及 `STR-V2-0011` 的本地删除。它们仍是本机未提交改动。
- 验证：研究台 AES 与天勤清单 33 项 Python 测试通过；天勤清单前端和研究台前端测试通过。采集路线 61 项测试中 57 项通过、3 项旧 19 项清单断言失败、1 项因旧探测目录缺失报错；没有据此声明采集回归全通过。

## 2026-10-22 入场K线框隐藏主入场圆点

- 只修改app.js显示条件：有效且可绘制entry_candles时，当前drawAnnotations、历史savedGeometryBody及frozenSampleOverlayMarkup隐藏主entry_time/历史decision_time圆点；保留框。历史几何可回退样本entry_candles，不依赖当前策略。无框手动点、离场、补充、回调结束点原显示保持。不修改时点、价格、初选方向或保存结构。
- Astra High只读规划、Luna High施工实际调度。10套CJS、27项AES测试、语法通过。测试覆盖当前与历史框/点、geometry回退、decision_time别名、同时间离场点保留及无框旧样本。[日志](../runtime/tests/hide-entry-candle-dot-20261022/regression.log)。
- 实际8780独立页纸浆SP2701日线182柱，点击入场K线并单点：当前entry-candles-box=1、decision-dot.entry-point=0，保存按钮可用；未保存测试样本。历史两路由渲染回归验证，不声称对正式样本进行保存测试。[截图](../runtime/tests/hide-entry-candle-dot-20261022/verified.jpg)。本批尚未同步GitHub，静态页面刷新后生效。审美兼容页实际出图7个canvas，未评价/撤销/补抽；独立测试页已关闭。

## 2026-10-22 研究台行情读取与每日审美复核首启性能优化

- 研究台行情读取加速：
  - 在 `research-ui/data_adapter.py` 中将 `_stat_token` 中多余的系统级 `Path.resolve()` 去除，避免遍历 599 个依赖文件时每秒发生数万次软链接检查与内核 lstat 调用，依赖签名计算从 26.2ms 降至 1.8ms（加速 14.5 倍）。
  - `_inventory_dependency_paths` 增加轻量级 catalog 文件状态缓存，未发生目录变更时直接复用依赖路径集合，免除每次请求反复解析 JSON。
  - `inventory_rows` 缓存读取与输出消除昂贵的 `copy.deepcopy()`，改用浅拷贝，避免每次查询对 378 个复杂字典大列表深拷贝。
  - `_BARS_CACHE_LIMIT` 从 32 扩容至 128，`server.py` 中 `_BARS_JSON_CACHE_LIMIT` 从 24 扩容至 128；频繁切换合约与周期时 warm hit 直接以 JSON 字节送出，耗时从数十毫秒骤降至 7~11ms，吞吐提升 5~10 倍。
- 每日审美复核队列首启优化（从 17 分钟降至 9.4 秒）：
  - 根源排查：天勤合约扩容至 21 个后，378 个合约周期每个上限 800 导致候选池无节制膨胀至 194,757 个（`pool.json` 达 224.5MB），且换天时 `seeds()` 每次全量读 57s、`train()` 重复计算 `training_labels` 耗时 233s × 2、`compute()` 特征 14 遍扫描耗时数分钟，单线程阻塞主进程达 17 分钟、内存峰值 6.4GB，导致前端超时假死、研究台并发请求严重卡顿。
  - `Workspace.seeds()` 磁盘复用：检查 `seeds.json`，在策略目录 `index.json` 未变动时直接秒级读取已有 seeds，耗时从 56.86s 降至 0.002s。
  - `Workspace._refresh()` 与特征缓存：对已包含 31 项完整特征的 810 个样本直接跳过重算，早期 216 个样本计算后沉淀至 `refreshed_features_cache.json`，下一次启动直接秒级命中；`train()` 模型训练时一并计算并附带 `eval`，消除 `view()` 中的二次重训。
  - `candidates.py` 候选池规模精简与单数据集缓存：`POOL_CAP_PER_DATASET` 调整为 60（总池规模控制在合理范围 ~1.8 万个，文件大小降至 ~15MB，打分仅需 0.1s），同时引入 `_DATASET_CANDIDATES_CACHE` 数据集级候选缓存。
  - 全流程基准测试：`_build_queue()` 从 17 分钟压缩至 **9.4 秒**（提速超 100 倍），彻底杜绝主进程阻塞。
- 前端交互与容错（`aesthetic.js`）：
  - 初始化队列加载增加最多 10 次自动重试机制与优雅重试按钮，若后台正在极短时间内准备队列，页面自动轮询等待并呈现行情，失败时提供点击重试入口，彻底解决“一直卡在正在准备今日队列…”的问题。
- 回归测试与验证：
  - `tests.test_aesthetic_features` 与 `tests.test_aesthetic_loop` 27 项单测全部通过。
  - `tests.test_data_adapter`、`tests.test_adapter_cache`、`tests.test_tianqin_adapter`、`tests.test_server_bars_cache` 27 项适配器单测全部通过。
  - 生产服务 8780 实际请求验证：`/api/bars` warm 响应时间达到 7~11ms，`/api/aesthetic/queue` 与 `/api/aesthetic/item/...`（250 根 K 线 + 9 根 MA 完整数据）响应时间均低于 0.05s。

## 2026-10-22 量化系统顶层演化蓝图与双层评分卡设计归档

- 顶层蓝图归档：将用户提出的“均线动态关系（大结构） + K线/组合（微观触发）”双层积分制、仓位映射规则、实时预警推送（阶段三）及全自动交易闭环（阶段四）整理为系统级纲领文档。详见 [`strategy-research-v2/系统顶层设计_高胜率多因子打分与实盘路线.md`](系统顶层设计_高胜率多因子打分与实盘路线.md)。
- 对话全量归档：严格按照 `AGENTS.md` 归档规范，完整沉淀用户对系统定位、审美纠错、出场参数寻优及特征清单的深度思考至 [`shotcut/conversations/2026-10-22_量化演化路线_均线K线双层评分卡与实时预警.md`](../shotcut/conversations/2026-10-22_量化演化路线_均线K线双层评分卡与实时预警.md)。
- 出场参数定位修正：明确用户原提出的默认出场规则（-5%止损、+2%保本、50%回撤）为初始基准种子（Baseline Seed），后续由机器自动展开多维参数寻优与动态出场探索。
- 机器特征库全量盘点：系统当前运行的 31 项均线形态特征与 6 项 S 线周期标识全部完成分类梳理并入库归档。

## 2026-10-21 审美复核主动学习选样与真实泛化评估仪表盘

- 主动学习选样配比调整：在 `research-ui/aesthetic/workspace.py` 中将批次抽样配比 `QUOTA` 从原 `{"random": 20, "drawing": 9, "boundary": 13, "similar": 8}` 优化调整为 `{"boundary": 25, "similar": 11, "drawing": 9, "random": 5}`（总计 50 个不变）。将 50% 权重倾斜至模型打分最不确定的 0.5 决策边界样本（主动学习 Uncertainty Sampling），22% 倾斜至好样本附近探索，压缩低效纯随机样本至 10%，显著提升每日人工复核的信息增益。
- 真实泛化评估（5折交叉验证）：在 `research-ui/aesthetic/scorer.py` 增加 `evaluate()` 函数，对当前全量标注数据进行 5 折交叉验证（耗时约 0.2 秒），在不引入额外外部进程守护的情况下，随模型训练与状态请求自动计算未见样本的真实泛化指标（`accuracy` 总准确率、`like_recall` 好形态认出率、`dislike_recall` 劣质形态排除率），并持久化沉淀至模型 JSON 中的 `eval` 字段。
- 前端即时仪表盘与周报集成：
  - 在 `research-ui/static/aesthetic.html` 与 `aesthetic.js` 顶栏增加 `#modelStat` 状态仪表盘标签，每次载入或标注刷新时实时展示当前模型水平（例如：`模型水平：已学 817 条｜真实准确率 74.3%（好形态认出率 58.5%，劣质排除率 83.5%）`），为用户打分提供即时量化反馈。
  - 在 `research-ui/aesthetic/report.py` 第 3 节“打分器学到了什么”中自动输出真实泛化评估指标。
  - 在 `research-ui/aesthetic/api.py` 的 `_view_payload` 及 `workspace.py` 的 `view()` / `status()` 透传 `model_eval`。
- 测试验证与回归：
  - 更新 `research-ui/tests/test_aesthetic_loop.py` 中对 `QUOTA` 的断言，并新增 `test_evaluation_metrics_computed_and_generalization` 测试用例。
  - 运行 `cd research-ui && ../.venv/bin/python -m unittest tests.test_aesthetic_features tests.test_aesthetic_loop`，27 项测试全部通过（耗时 2.1 秒）。
  - 验证生产环境真实数据调用，`Workspace.status()` 返回 `model_eval: {'status': 'ready', 'n_eval': 817, 'accuracy': 0.743, 'like_recall': 0.585, 'dislike_recall': 0.835}` 正常出数。未破坏 `/aesthetic.html` 路由与静态服务。

## 2026-10-20 天勤采集清单保存/删除

- 新增区clearAdd改为saveAdd「保存」，实际提交新增；具体合约行独立删除按钮立即提交remove_contracts。后端沿用版本、锁、备份、采集器校验、原子替换，删除仅限已登记具体合约。旧三字段请求兼容。新增/删除用持久化勾选集合，返回后恢复未保存勾选；删除保留新增表单，失败保留输入。全局按钮保存勾选状态。
- Astra High规划/只读复核、Luna High施工实际调度；6项Python专用测试重复通过，实际内联脚本前端测试通过。Astra复核无阻断缺陷；前端模拟器未覆盖忙碌时行控件禁用，源码使用有效选择器，保留此验证边界。
- 独立项目副本与8794隔离清单实测SHFE.br2803新增保存→刷新存在→删除→刷新消失；未对正式合约点删除。正式8780后端已重启到当前代码，GET清单5项；新remove_contracts非法合约请求返回400「删除清单包含未知合约」，正式清单字节前后相同。[正式截图](../runtime/tests/scope-buttons-20261020/production-ui.jpg)。测试夹具在research-ui/runtime/tests/scope-buttons-20261020，浏览器隔离副本在runtime/tests/scope-buttons-20261020/browser。
- 正式历史行情与样本未写入。未发起采集或GitHub同步。页面刷新可用；6项专用和26项AES兼容测试通过，审美兼容页实际出图（7个canvas），未评价/撤销/补抽。主要文件：research-ui/tianqin_scope.py、static/tianqin-scope.html、tests/test_tianqin_scope.py和test_tianqin_scope_frontend.cjs。

## 2026-10-20 K线1键开关与Esc清空草稿

- K线入场/离场1键在对应工具与浏览间切换，保留已画标注；保持已存浏览原新建确认流程。Esc与清空按钮共用重置函数，取消普通框/止损/均线私有手势后重置草稿与编辑身份，迟到松开不复活标注；不删除已存样本。输入、弹窗、菜单、忙碌、只读及复核快捷键保护保留。明确按钮在可编辑复核采集中仍可清空，Esc不误触。
- Astra High已有规划及本轮只读复核、Luna High施工实际调度。复核发现并修复已存新建入口回归、旧Esc说明、复核清空按钮回归。9套CJS与26项AES测试、语法及CRLF-aware空白检查通过；覆盖三类手势迟到事件、输入/忙碌保护、编辑身份、确认/取消新建分支。[回归日志](../runtime/tests/candle-toggle-clear-20261019/validation.log)。
- 实际8780独立页：入场按1启用，点单K可保存；再次1为浏览，SVG长度766不变且仍可保存；再1启用。备注输入「快捷键验证」后Esc保留文字及工具，点击标题移出输入框再Esc，文字清空、浏览模式、保存禁用。离场1启用exit-candles，再1返回浏览。[页面记录](../runtime/tests/candle-toggle-clear-20261019/browser-checks.json)、[截图](../runtime/tests/candle-toggle-clear-20261019/verified.jpg)。活动手势迟到事件由事件回归验证，未声称真实鼠标并发操作验证。
- 审美页已独立打开，跨日队列仍显示「正在准备今日队列」，本轮未取得出图证据，视觉兼容待确认；26项组件测试通过。没有评价/撤销/补抽操作。本次未改审美代码、未保存测试样本或改正式数据；测试选择恢复K-好K。代码需重新载入页面生效；本批尚未同步GitHub。

## 2026-10-19 均线语义工具1/2/3快捷键

- 新增独立语义快捷键处理：1趋势线笔、2 S线笔、3回调结束点，限定现有三个工具可用的入场均线研究，通过原按钮click复用语义角色与setMode/已存浏览保护。按钮带（1）（2）（3）提示，index.html的CRLF行尾保留。原K线1键处理器不变。
- 裸键、输入焦点、弹窗菜单、IME/229、修饰键、重复键、defaultPrevented、样本/策略/复核忙状态和活动拖动均受保护。Astra复核发现止损线拖动原为闭包状态，已把其活动drag同步到state.stopLossDrag并在统一release按身份清理；数字键不再切断这类拖动。未更改止损提交/取价规则。
- Astra High规划/只读复核、Luna High施工实际调度。9套CJS及语法通过；最新补充止损手势保护后，frontend事件回归驱动真实止损pointerdown→数字键忽略→move/up提交并清理共享drag；止损9项与AES26项共35项Python再次通过。CRLF-aware差异空白检查通过，原默认检查将CRLF识别成行尾空白，不因此改写文件。[施工检查](../runtime/tests/ma-shortcuts-20261019/validation.log)、[最终Python检查](../runtime/tests/ma-shortcuts-20261019/final-python-check.log)。
- 独立8780页面实际按1→趋势笔active，2→S笔active，3→回调结束点active；没有生成标注，保存仍禁用。备注输入123后原工具仍保持选中，数字写入备注。K线研究载入完成后1激活entry-candles，2/3保持原工具；载入中首次按1被正常阻止。[页面记录](../runtime/tests/ma-shortcuts-20261019/browser-checks.json)、[截图](../runtime/tests/ma-shortcuts-20261019/verified.jpg)。
- 审美兼容页实际出图、7个canvas；未评价/撤销/补抽。未刷新或修改原用户页，未保存测试备注/标注，未改正式样本。策略选择恢复为S-Trend-Pullback-Resume，独立测试页已关闭。静态代码在刷新后生效，服务未重启；本次新增尚未同步GitHub。

## 2026-10-19 K线标注按末根阴阳初选方向

- `app.js` 的入场/离场K线提交共用末根判断：规范化lastIndex、已完成状态及box.end_time匹配后，只比较该根open/close，阳long、阴short，十字和无效数值保留原值。只接受number/string且排除空串、非有限值、布尔/数组/对象；不要求价格大于零。不比较整段首尾涨跌，也不读末根之后资料。
- 新手工candles研究可随每次重选更新，手选标记、editingId、复核采集会阻止覆盖。直接设置字段并同步原自动补充止损，不触发人工change，不增加保存字段；均线首次初选逻辑不变。沿用提交路径的dirty/绘制，不额外重复重绘。
- Astra High规划与只读复核、Luna High施工实际调度。9套前端CJS、JS语法/目标差异检查及26项AES测试通过，测试覆盖末根与整体方向相反、反选、doji/无效值、后续柱隔离、保护条件、入场/离场字段及止损参考。连续同草稿重选由浏览器验证；一处测试准备函数重建草稿，不能把该用例单独当作同草稿连续选择证据。[日志](../runtime/tests/candle-direction-20261019/validation.log)。
- 实际8780独立页CZCE.SA701日线179柱：入场单K 2026-08-07开1012收1011→空头，重选08-28开1011收1047→多头；从右向左框选08-07至08-28仍取末根阳线为多头。按E手选空头后再点08-28阳线仍空头。离场单K09-02开1073收1056→空头，反向框选至08-07仍按09-02为空头。[页面结果](../runtime/tests/candle-direction-20261019/browser-checks.json)、[入场组合截图](../runtime/tests/candle-direction-20261019/entry-group.jpg)、[离场组合截图](../runtime/tests/candle-direction-20261019/exit-group.jpg)。
- 审美兼容页实际出图，7个canvas；未修改该页或点击评价/撤销/补抽。原用户页未刷新，未保存测试标注或改正式样本。测试策略选择恢复为K-好K，独立页已关闭；服务未重启，新载入页面使用当前静态脚本。本次K线初选尚未同步GitHub，下方回执只对应此前已发布批次。

## 2026-10-19 GitHub同步回执（研究台UI）

- 已将本批12文件同步至 `zpjingok/projectai-source/main`，功能提交 `107e640`；推送后已核对远端main与本机提交一致。本节下方“未同步”是各功能实施时的历史状态，本批发布以本节为准。
- 范围：首段趋势线初选多空、MA笔迹保留、方向/保存/历史显示快捷键、样本目录与方向配色、底部标签和取消编辑、随机未标注行情及价格轴恢复，以及对应测试/文档。server仅纳入样本轻量投影的direction字段，不纳入其他接口。
- 独立导出HEAD代码并叠加精确暂存内容验证，9套CJS及投影/AES兼容共15项Python测试通过；此处15项对应GitHub所含审美基线，不是本机独立审美模块的26项。证据位于 `runtime/tests/github-ui-sync-20261019/validation.log` 和 `manifest.json`。
- 采集设置、审美批次/识别/提示词及正式行情/样本数据保留本机。依赖审美补抽批次的按钮样式随独立模块单独发布，本批不发布不完整依赖。部分文件按改动范围暂存，保留其余本机内容；未清空或覆盖用户改动。

## 2026-10-19 首段趋势线初选方向

- 仅在新手工草稿首段有效 `trend_context` 片段加入后，比较时间先后两端的原有均线缓存值初选 long/short；不读结束时点之后的值。平坦或单点不改方向，但消耗首次机会；S线、未分类、失败/取消笔画及改用途不触发。提示中注明粗略初选、可手动修改。
- 草稿增加两个UI内部标记：手选优先、首段趋势线已提交。下拉change及W/E（含当前同值）保留手选；已有样本editingId和复核采集阻止推断。标记随完整draft快照挂起/恢复，清除框线保留，真正新草稿重置；撤销/删除高亮不重新初选。自动方向变更同步原自动补充止损参考、dirty和重绘。保存载荷仍显式组装，未增加后端或落盘字段；未修改审美模块。
- Astra High规划及只读复核、Luna High施工均实际调度。9套现有CJS、JS语法及AES features/loop 26项通过，新增行为回归覆盖指针提交/失捕/取消、端点方向、一次性、手选、已有样本/复核保护和保存元数据边界。完整挂起恢复及重置链由现有流程静态核对，未逐条做浏览器验收。[测试与修改前副本](../runtime/tests/trend-direction-20261019/)。
- 独立8780页面CZCE.SA701日线178柱实测：MA35下降段正向/反向划线均从默认多头改为空头；先按同值W再画同段仍保持多头；MA3上升段提示初选多头，随后增加下降MA60仍保持多头。测试中一次起笔未命中均线，未提交或改变方向；待悬停提示布局稳定后按实际位置重画成功，不能记作自动方向错误。[页面结果](../runtime/tests/trend-direction-20261019/browser-checks.json)、[下降初选截图](../runtime/tests/trend-direction-20261019/down.jpg)、[上升初选截图](../runtime/tests/trend-direction-20261019/up.jpg)。
- 项目要求的审美兼容页实际出图，7个canvas，无warning/error；未点击评价/撤销/补抽。[兼容截图](../runtime/tests/trend-direction-20261019/aesthetic-compat.jpg)。未刷新或修改原用户页，未保存测试标注或删除正式样本；独立测试页已关闭，服务未重启。刷新后加载静态修复前应先保存原页草稿。本轮未同步GitHub。

## 2026-10-17 每日审美复核可以再抽一批

- 后续UI微调：仅删除 `static/aesthetic.html` 中 `#extendBtn` 专属蓝色背景/边框声明，使「再复核 50 个」与「撤销上一条」共用原生按钮外观。字节对照确认仅删除这一行，隐藏规则/属性及 `aesthetic.js` 均保持不变。Astra High只读规划、Luna High施工实际调度，现有26项审美测试通过。正式8780页面计算样式中两按钮背景、边框、字体及内边距一致；当时页面仍在准备当日队列，补抽按钮按原逻辑隐藏，另用不运行脚本的样式预览核对两按钮可见外观。未点击补抽、撤销或评价；测试页及临时静态服务已关闭。证据：[`verification.json`](../runtime/tests/aesthetic-extend-button-20261017/verification.json)、[`styles.json`](../runtime/tests/aesthetic-extend-button-20261017/styles.json)、[外观预览](../runtime/tests/aesthetic-extend-button-20261017/preview.jpg)。本次未同步GitHub。
- 一批仍是 50 条（随机 20、对照图 9、分数边界 13、相似 8）。当天没标完时，打开页面继续最早那一批。该批全部标完后出现「再复核 50 个」，确认后才生成下一批。第 1 批文件仍是 `queues/日期.json`，之后为 `queues/日期.b02.json`。已有队列文件不改写。过去日期不能补抽。
- 下一批沿用当天候选池，按当时标注重新训练，并排除已入队条目及其前后各 10 根。不足 50 或抽不到时不再提供下一批。撤销若落在更早一批，回到那一条，并在它再次标完前不能抽更新的一批。标注增加 `queue_batch`。周报符合率仍只统计随机来源，后续批次的随机条目一并计入。
- 回归：`tests.test_aesthetic_features` 与 `tests.test_aesthetic_loop` 共 26 项通过。覆盖未完成拒绝、邻近排除、旧文件不改写、种子可复现、并发只生成一批、撤销回到较早批次、抽空后不再提供。
- 隔离端口 8797，研究记录写在 `runtime/tests/aesthetic-batches-20261017`，未写入正式 `AES-审美复核`。用当天已有 50 条队列预置 49 条标注：页面为第 1 批 49/50，没有再抽按钮，图为生猪 1 周空头且未标。标完最后一条后显示 50/50 与「再复核 50 个」。确认后生成第 2 批 50 条（随机 20、对照 9、边界 13、相似 8），与第 1 批无相同条目、无 10 根内邻近。顶栏为「第 2 批　已标 0 / 50　今天累计 50」，图为橡胶 120 分钟且未标。撤销后回到第 1 批 49/50，按钮消失。隔离环境没有当天候选池缓存，准备下一批用了约十分钟；正式环境已有今天的候选池。[标完第 1 批](../runtime/tests/aesthetic-batches-20261017/batch1-complete.png)、[第 2 批](../runtime/tests/aesthetic-batches-20261017/batch2-started.png)。
- 2026-10-17 23:29 用户刷新后仍看不到按钮：当天 50 条已全部标注，但 8780 仍是 01:00 启动的 PID 39805，接口没有 `can_extend`。已停止该进程，用同一解释器、端口和 `strategy-research-v2` 启动 PID 53432。新接口返回第 1 批 50/50 且 `can_extend` 为真。测试页已关闭。本轮未同步 GitHub。

## 2026-10-17 随机跳转价格轴恢复

- 实际复现：手动缩放/纵向移动价格轴后，旧随机跳转只更改横向范围，自动价格缩放仍关闭，导致新行情留在画面外。旧页面CZCE.SA701日线跳到52根后完全空白，全部可见MA坐标落在绘图区下方（绘图区高314，MA的Y为379.4–460.3）。[修复前截图](../runtime/tests/random-price-fit-20261017/before-blank.jpg)。
- `app.js` 仅在随机窗口成功提交、`setVisibleLogicalRange` 后恢复右侧价格轴 `autoScale:true`，由图表按新可见K线适配。无延时二次重置；失败、无候选、过期响应和普通手动操作不触发。未改变候选规则、数据接口、草稿或样本身份。
- Astra High只读规划、Luna High施工已真实调度。新增回归在本轮改前源码上按预期失败；修复后随机窗口、前端基础、MA下层3套CJS及AES features/loop 18项通过。覆盖150/149/1根成功恢复及失败/过期不改价格轴；语法及目标差异空白检查通过。[改前失败日志](../runtime/tests/random-price-fit-20261017/baseline-test.log)、[回归日志](../runtime/tests/random-price-fit-20261017/regression.log)。
- 实际8780独立页：SA701日线先将行情拖到下方画面外，随机52根后恢复；IM日线先将行情拖到上方画面外，随机150根后恢复，MA坐标回到48.7–251的可见区间。截图确认K线与均线可见，浏览器无warning/error。[页面检查](../runtime/tests/random-price-fit-20261017/browser-checks.json)、[短片段截图](../runtime/tests/random-price-fit-20261017/after-short.jpg)、[150根截图](../runtime/tests/random-price-fit-20261017/after-full.jpg)。
- 按项目兼容要求，只读打开独立审美复核页确认出图，未修改该页代码或点击评价操作，7个canvas且无warning/error。[兼容截图](../runtime/tests/random-price-fit-20261017/aesthetic-compat.jpg)。原用户页未刷新；测试展开的指数组已恢复折叠，测试页已关闭。未保存/删除正式样本，未重启服务；新载入页面使用本次静态修复。本轮未同步GitHub。

## 2026-10-17 随机150根未标注行情

- 原“最近150根”按钮替换为“随机150根”，保持单行。每次点击读取当前合约/周期的全策略轻量标注投影，按实际标注时间区间并集排除；包括草稿及同合约/周期悬置草稿，不依赖显示开关，不自动更换当前冻结数据。未触及后端、数据格式或审美算法。
- 优先随机选择连续150根合格柱；无完整窗口时选最长片段并报告实际根数；全部已标注时提示并保留视窗。候选优先避开当前/上次窗口，无其他候选时明确重复。标注端点缺失于当前柱列表时仍按时间覆盖范围排除，相邻柱之间的标注也拆段。
- 只调整视窗；保留草稿、编辑样本及修订身份，编辑时提示样本编号。预检加载、保存、删除、绘图/复核期间阻止导航；请求期间工作区、手势或视窗发生变化时取消旧跳转。投影读取失败、部分错误、范围无效或已知时间基准冲突均保留视窗。新增绘图序号和拖动状态只用于这些保护。
- Astra High 规划/只读复核、Luna High 施工真实调度。复核修正了“标注落在两柱间仍被跨过”和“样本预检未设 loadingSampleId 时可跳转”；候选索引直接访问，避免长行情反复线性查找。9套 CJS（含新 `test_random_unannotated.cjs`）及 AES features/loop 18项通过；50,000柱、全已标注、失效响应、请求期间平移、150/149/1根等有回归覆盖。语法及目标差异空白检查通过。[测试日志](../runtime/tests/random-unannotated-20261017/frontend-tests.log)。
- 实际独立研究台页面：CZCE.SA701 日线178根中跳到最长52根并正确提示；IM日线1024根连续随机跳到不同150根窗口，关闭历史显示仍避开标注，底部没有已存标签，临时备注在跳转后完整保留。新按钮样式已重载核对；浏览器未记录 warning/error。未保存测试草稿或删除正式样本。[页面检查](../runtime/tests/random-unannotated-20261017/browser-checks.json)、[150根截图](../runtime/tests/random-unannotated-20261017/verified.jpg)、[52根截图](../runtime/tests/random-unannotated-20261017/short-52.jpg)。
- 用同一图表组件在独立模拟行情页验证150、3、1根实际可见柱数，前后邻柱均在视窗外，单柱放宽组件默认最大柱宽；这是组件边界证据，非正式行情数据验证。[验证页](../runtime/tests/random-unannotated-20261017/vendor-window.html)、[单柱截图](../runtime/tests/random-unannotated-20261017/vendor-one.jpg)。最初验证页语法错误已修正，正式研究台无此错误。
- 原用户页未刷新，8780服务PID39805未重启，原storage-root不变；新加载页面使用当前静态代码。未打开审美复核页。测试页和8791临时静态服务完成后关闭。本轮尚未同步GitHub。

## 2026-10-17 历史标注开关与底部标签分离

- 用户要求关闭“显示已标注”后仍保留底部样本入口，便于逐个查看重叠样本。本节替代下方底部标签初版“关闭开关 0 标签”的行为；历史验证记录保留。
- `drawSavedAnnotations` 的标签候选、布局与溢出入口独立于开关；普通历史 SVG 几何在缓存读取/请求前受开关控制，native MA 历史层沿用原条件。当前编辑草稿及显式冻结预览保留；点击标签沿用原直接编辑、冻结行情、密度保持及未保存保护。未增加额外选中状态或改变保存接口。
- 裸 Tab 调用原复选框 `.click()` / change，界面显示“显示已标注（Tab）”。输入/下拉/可编辑内容、弹窗/菜单、IME、长按重复、修饰键和已处理事件保留原行为。
- Astra High 只读规划/复核、Luna High 施工真实调度。新增回归覆盖关闭仍有标签及溢出入口、隐藏历史几何、关闭不发几何请求、编辑/冻结预览兼容、Tab 注册和保护。8 套 CJS、AES 18 项测试及语法检查通过，[前端测试日志](../runtime/tests/saved-label-toggle-20261017/frontend-tests.log)。未打开审美复核页。
- 独立 8780 页面实测 CZCE.SA701 日线 178 柱，Tab 关闭后 5 个标签保留、普通历史 SVG 几何为 0；点击 S-0040 进入当前样本并显示自身 2 段，Tab 开启恢复另 4 个历史组且当前样本不重复；再次关闭后点 S-0059 显示自身 4 段、历史几何仍 0。备注框内 Tab 将焦点移到保存按钮，开关保持关闭。截图确认当前高亮与标签均可见，浏览器无 warning/error。[页面检查](../runtime/tests/saved-label-toggle-20261017/browser-checks.json)，[截图](../runtime/tests/saved-label-toggle-20261017/verified.jpg)。
- 未保存或删除正式样本；原用户页保留，独立测试页已关闭。静态代码由新载入页面使用，服务 PID 39805、8780 及 storage-root 未变。本轮尚未同步 GitHub。

## 2026-10-17 高亮笔与 S 线笔画后消失复发修复

- 取得用户原页面实际事件记录：14 次 start 中 6 次以 lostpointercapture 取消、8 次提交；同周期重画可成功。直接原因已定位为 MA 处理器将失去捕获等同取消并清预览，尚不能确认浏览器为何失捕。日志读取时间不能作为原操作耗时证据。原始证据：[user-events-before.json](../runtime/tests/ma-brush-release-20261017/user-events-before.json)。
- chart 保留起笔与一次 best-effort 捕获请求，window 捕获阶段按 pointerId 接收 move/up/cancel；lost 只记日志、保留预览，不自动提交、不循环重捕获。松开才按原规则提交，固定起笔用途；Esc/blur/真正取消仍清理。起笔保存 chart/draft/strategy/editingId/dataset 身份，新指针不能覆盖活动笔迹，切换上下文后松开或取消均不写新草稿。捕获请求失败仍有 window 兜底。
- 新事件回归对 Git HEAD 旧交互实际失败于“失捕后应保留预览”；[baseline-regression.json](../runtime/tests/ma-brush-release-20261017/baseline-regression.json)。还复现并修复初版中 context 变化后 pointercancel 残留旧 drag。Astra High 规划/只读复核、Luna High 施工均实际调度；前端 8 套与 AES 18 项测试通过，JS 语法/目标差异空白检查通过。本轮未打开审美页面。
- 独立 8780 页面在 CZCE.SA701 日线 178 柱中连续添加趋势线 MA35/60/50 与 S 线 MA20/10/5，共 6 段；包括反向拖动、移出图表后松开，Esc 回浏览及平移重绘后仍 6 段，日志均 start/up/commit。未保存测试草稿或改正式样本。[页面检查与事件](../runtime/tests/ma-brush-release-20261017/browser-checks.json)，[截图](../runtime/tests/ma-brush-release-20261017/verified.jpg)。真实失捕不能按需稳定触发，失捕分支由事件级回归覆盖，不能据此声称所有偶发来源均已消除。
- 最终 8 套前端检查再次通过，输出见 [frontend-tests.log](../runtime/tests/ma-brush-release-20261017/frontend-tests.log)。独立验证页已关闭。
- 用户原页尚有 5 段未保存标注，且显示行情版本不可用的 409 保存提示；保留原页，不刷新、不清空，并只读保存 [可见字段记录](../runtime/tests/ma-brush-release-20261017/original-visible-fields.json)（不含冻结行情，不是完整可导入样本）。前端修复由新载入页面使用，未重启服务、未同步 GitHub。

## 2026-10-17 编辑进入当前样本及取消编辑

- 显式“编辑”按钮、底部标签及溢出选择共用editSavedSampleOnCurrent：先复用行内载入成功，再核对策略/样本身份并切current，避免savedBrowseOrigin恢复覆盖新编辑器。普通行点击保持原行内行为。
- 当前页仅editingId存在时显示cancelEditSampleBtn；取消无修改直接退出，有修改做样本级放弃确认（不丢弃独立研究进度），清空编辑身份/修订/草稿/演变/预览/绘图和撤销状态，递增预览序号，返回saved。保留现有行情与视窗；不恢复其他旧编辑器，不调用保存/删除接口。载入/保存/切换/提交等忙碌状态阻止取消。
- Astra High只读规划/复核、Luna High施工已实际调度。修复备注弹窗关闭后取消按钮可能持续禁用：运行时仍检查弹窗，但不将弹窗状态缓存进按钮disabled。事件级测试覆盖干净取消、脏取消拒绝/接受、同一行内编辑转当前保留内容、忙碌/异步身份保护及无写接口；8套CJS通过，末次弹窗修复后frontend与语法再次通过。AES18单元测试通过，本轮未打开审美页面或改动其文件。
- 独立8780页实际点S0005列表“编辑”进入current，取消按钮出现；干净取消回saved并隐藏按钮，行情仍GFEX.lc240m/1560柱，视窗保留；再次编辑及取消通过。未保存、未删除正式样本。截图`../runtime/tests/edit-cancel-20261017/verified.jpg`，测试页已关闭。GitHub未同步本轮改动。

## 2026-10-17 图表底部样本标签与直接编辑

- 在savedSampleLayer底部按样本时间添加两行10px标签，策略前5个Unicode字符+完整样本ID，title保留全名。long/short使用与列表一致的浅红/浅绿，未知方向中性。底部错行/邻近横移避让、48px署名预留，正常尺寸空间不足时“+N 样本”选择器列出剩余项。
- 只筛当前合约/周期及可见标注；编辑中/预览中的样本标签均保留。原MA/K线框等几何不变。新标签直接编辑与原几何预览分开，复用selectStrategy及editSavedSampleInPlace，含绘图/忙碌/未保存保护与原缩放密度；溢出选择器关闭不增加预览序号，避免误取消后续编辑。可见柱坐标每轮重绘缓存。
- API轻量投影补充已有direction字段，既有样本结构和读写规则不变，不增加冻结数据读取。正式服务原27622已替换为39805：绝对解释器`.venv/bin/python`、根目录及port8780、storage-root strategy-research-v2核对一致，日志`../runtime/logs/research-ui-bottom-labels-20261017.log`。原用户页未刷新，未做样本保存/删除。
- 验证：8套CJS通过，projection4+AES18共22测试通过；最终两处保护/署名修复后frontend再次通过。独立8780页显示S0040红、S0042/S0043绿，策略S-Tre两行标签；关闭开关0标签，开启恢复3。S0043同策略、从K-好K点S0040跨策略均进入已存编辑，无详情框，编辑标签仍在；实际使用冻结行情且沿用密度保持。截图`../runtime/tests/bottom-sample-labels-20261017/verified.jpg`。
- 审美复核验证边界：按现有AGENTS条款打开了独立aesthetic页，但当日队列仍在准备，未完成出图验证；用户指出与本次UI无直接关系，已关闭测试页，不再继续该项检查。未提交审美标注或改识别算法。本次功能验证以图表标签和编辑流程为准。
- Astra High规划及只读复核、Luna High施工真实调度。密集布局/Unicode截断/身份与取消保护有回归覆盖；极小到绘图区仅一行且宽度不足署名预留的情况不在正常研究台尺寸范围，尚无可用入口。GitHub尚未同步本轮。

## 2026-10-15 已存样本整行方向配色

- app.js普通样本按direction添加sample-long/sample-short，styles.css仅在#sampleList作用：浅红rgba(220,53,69,.065)、浅绿rgba(22,163,74,.07)，悬停透明度.12。未知/演变分支中性，无数据改动。
- Luna High实际施工；frontend与语法检查通过，AES18通过，aesthetic.html实际出图。独立8780页核对S0005/S0007浅红、S0008浅绿及computed背景；截图`../runtime/tests/sample-row-colors-20261015/verified.jpg`。未操作保存/编辑/删除，测试页已关闭。GitHub未同步。

## 2026-10-15 S保存快捷键

- S调用当前保存按钮click，复用原保存路径；当前采集草稿可保存，已存行内身份匹配时沿用当前保存按钮原有行为，普通已存浏览/匹配页不触发。不改变保存后编辑器行为。排除输入/弹窗/菜单/修饰键/长按/IME及五类忙碌状态，要求按钮存在且启用。
- 保存当前标注/案例动态标签含（S），另存新样本不继承S提示。事件级测试通过点击替身确认一次调用和保护分支，不写正式样本。实际独立8780页核对禁用S无动作，备注输入s正常，最终按钮提示正确；未执行正式样本保存。截图`../runtime/tests/save-shortcut-20261015/verified.jpg`。
- 全部8套CJS、AES18测试通过，aesthetic.html出图正常；最终提示小修后frontend及语法通过。Astra High只读规划、Luna High施工均实际调度。本轮GitHub未同步。

## 2026-10-15 方向快捷键与天勤目录分组

- 完成W多头/E空头，复用原生方向change处理自动止损、脏状态和标注重绘；输入/IME/修饰键/弹窗/忙碌保护，普通已存浏览不隐式建样本，行内已存编辑可用。界面有快捷键提示。
- 天勤合约在上、天勤指数在下；首次展开，新折叠键不继承旧总组折叠，手动状态仍保留。合约按已发布版本所属采集批次排序（北京时间转统一毫秒），版本缺失回退last；真实run哈希、resolution及agg后缀已覆盖。仅展示层变更，不改数据接口/数据。分类字段纳入目录刷新指纹。
- 实际8780独立页核对2合约/15指数、两组展开、收起/恢复、按组名搜索、E变short/W变long，备注输入w不改变方向；完成版再次验证W/E。未点击保存或写入正式样本，原用户页未刷新。截图：`../runtime/tests/direction-contract-groups-20261015/verified.jpg`。
- 全部8套CJS通过，AES features+loop 18测试通过，aesthetic.html实际出图；JS语法及CRLF适配的差异空白检查通过。测试页已关闭。Astra High规划/复核，Luna High施工，均实际调度；复核发现并修正版本后缀、时间尺度及元数据刷新遗漏。GitHub尚未同步本轮改动。

## 2026-10-15 本次GitHub同步范围

- 同步单行快捷入口、MA画笔取消事件归属修复、对应回归及需求/交接，共6个文件至私有仓zpjingok/projectai-source/main。下节“未同步”为修复完成时的历史状态；本次推送结果以对话中远程核对为准。其他算法、采集及正式样本改动保留本机。

## 2026-10-15 S0030 MA20画出后消失排查

- 用户澄清为画出后消失。STR0012/S0030 r2、SA120m8056柱；全部完整OHLC有限，MA20已存27点与冻结SMA一致、无gap。MA10/MA20有精确交叉会优先较小周期，但不能以此解释该次消失。
- 确定复现的错误：MA拖动pointer7可被无关pointer99 cancel/lost清除，generic pointercancel无自身drag也退出mode。修复按自身drag/pointerId及lost target归属过滤；匹配真正取消toast，Esc/blur语义不变。轻量console.debug记录start/commit/cancel，不记录bars/价格；尚无用户原失败事件实录，不能断言唯一根因或全部偶发已消除。
- 回归覆盖无关pointer、子canvas旧lost、匹配cancel、正常提交后迟到lost；Astra独立三组复核通过，全部8组CJS与18项AES测试通过。真实8780新tab只读加载S0030原8段，测试MA10后9、MA20后10，退出按钮+scroll重绘后仍10。截图`../runtime/tests/ma-cancel-s0030-20261015/after.jpg`。未点击保存，正式样本不改，原用户页未刷新。GitHub未同步。

## 2026-10-15 快捷入口单行自适应

- 仅调整CSS及对应布局断言：标题固定64px单行，nav按剩余宽度container query隐藏后排按钮，按钮96px，最多6项。无ResizeObserver/JS计量循环，原排序/切换不改。
- 实际1604宽显示4个入口同top69.25，1100宽只显示1个，同高无横向溢出；视口恢复默认，测试页关闭。截图`../runtime/tests/top-strategy-inline-20261015/inline.jpg`。frontend回归及diff检查通过。本轮简单UI改动未另调度模型，档位未核实；未改正式数据/未刷新原页面，GitHub未同步。

## 2026-10-15 本轮GitHub同步范围

- 目标为私有仓zpjingok/projectai-source/main。本批9文件包含均线空心阳线/画笔命中、样本跳转保留缩放、最多6策略入口、离场K线统一工具、缓存及合帧优化、相关测试和需求/交接。采集、审美识别算法、提示词、正式样本和行情数据不在本批范围。
- 最近验证：8组前端CJS及39项缓存/保存缓存/AES测试通过；实际UI及性能证据见下方各节。推送结果以本批提交与远程main核对为准；下方“GitHub未同步”为各节当时状态。

## 2026-10-15 行情/保存卡顿检查及局部优化

- 证据目录`../runtime/tests/performance-20261015/`。API-before：IM1d冷1.061s/暖.032s；lc15m冷.805s/暖.032s，7395452bytes。单独geometry当前IM仅1条.070s，不能将fanout断言为用户卡顿主因；快捷入口不在每帧加载路径。机器另有高CPU系统进程，但未建立因果且未停止应用。
- 改动：scheduleOverlayRedraw pending标志合并事件，geometry成功/失败/过期的必要重绘汇入调度器，原身份序号守卫保持；测试12次同批调度只重绘1次。data_adapter._cache_put默认仍deepcopy，仅全新bars结果转移所有权；默认取值仍deepcopy，readonly契约与LRU/数据集锁不变。
- 可比只读cold微基准（copy_result=False）：before [.3568,.3020,.3150]s，after [.2828,.1965,.1965]s；CPU/文件系统缓存会影响结果，不能外推端到端加速比例。agent另测默认复制返回约.304s，与readonly口径不同。
- 保存profile用全新隔离project/Store，断言cwd/storage及策略folder均在runtime/tests/performance-20261015/store-profile-024728，未复制正式index。8150柱无profile已有样本update普通JSON .436/.413/.419s、压缩 .411/.428/.427s；不能依据profile放大的编码时间宣称压缩显著加速。本轮未改保存逻辑/冻结校验，未保存正式样本。
- 全部8组前端CJS、缓存/server bars/save cache/AES共39项通过；Astra只读复核通过。正式服务PID79183→35247，保留解释器/8780/storage根。API-after IM1d冷.117/暖.029s；lc15m冷.248/暖.029s；只是本次观测非严格端到端对照。浏览器lc15m8150柱、7canvas且loading隐藏，截图`../runtime/tests/performance-20261015/chart-after.jpg`。原用户页未刷新，GitHub未同步。

## 2026-10-15 扩展策略快捷入口

- renderTopStrategies上限6并纳入零样本，CSS快捷行全宽wrap，避免按钮只挤标题右侧。实际显示当前4策略含危险K(0)。截图`../runtime/tests/top-strategy-more-20261015/more.jpg`。frontend回归及diff检查通过，aesthetic相关18项通过；本轮未另调度模型，实际模型档位未核实。未改正式样本/未刷新用户原页，GitHub未同步。

## 2026-10-15 离场K线工具同步

- 增加exit-candles统一模式及独立提交，复用真实柱选择/单柱组合包络、中点边界、持续模式和Esc。快捷键1按purpose选择entry/exit；current/preview/历史/冻结离场框同样浅蓝及midpoint几何。未改后端schema，旧exit字段兼容。
- 实际8780选择“离场研究·K线｜危险K”：仅离场K线工具；1启用，点击后exit框1/entry框0，保存可用；持续反拖生成宽41.714px框（fill .15/stroke .82），exitPriceMode close；Esc回浏览，备注输入1不触发。截图`../runtime/tests/exit-k-20261015/exit-combo.jpg`。未保存正式样本，用户原页未刷新；GitHub未同步。8组前端CJS、JS语法和diff检查通过，aesthetic相关18项通过。独立打开/aesthetic.html仍停留“正在准备今日队列”，未确认本轮实际出图；未改其识别/队列或记录，不把单元测试表述为出图验收。

## 2026-10-15 行情标题策略快捷入口

- market-head添加topStrategyShortcuts，renderStrategies统一刷新按sample_count排序的副本top3（仅正数）；点击selectTopStrategy复用selectStrategy，active no-op。浅蓝按钮、ellipsis/title/count/aria-pressed，窄屏换行。
- frontend定向测试、JS语法及diff检查通过；Astra独立复核通过；aesthetic相关18项通过。实际8780显示19/10/6样本策略；点击S-Trend入口后下拉/选中状态/均线工具同步，行情标题无横向溢出。截图`../runtime/tests/top-strategy-20261015/shortcuts.jpg`。未改正式样本，未刷新用户原页；GitHub未同步。

## 2026-10-15 已存样本跳转保留K线缩放

- 原因：loadSnapshot按sampleFocusRange重设visible time range，会反推新柱宽。现只在样本载入路径捕获barSpacing，创建图表与timeScale传递原spacing，scrollToPosition以rightOffset定位未经padding的样本锚点中心；首帧旧chart守卫后按真实plotWidth校准平移。该分支不fitContent、不setVisibleLogicalRange，其他初始化不改。
- 初版保留logical span及按新width反算span仍受价格轴异步布局影响，实际出现5.2→4.5px漂移，故弃用。最终实测SVG平均柱距：IM日线5.18534px→S-0015/60m5.18586→S-0021/15m5.18657→S-0023/15m5.18533；差异为SVG坐标取整误差。末个样本7段标注加载。截图`../runtime/tests/saved-zoom-20261015/after.jpg`。未保存正式样本，用户原页未刷新。
- 全部8组前端CJS回归通过，Astra独立复核通过，aesthetic相关18项通过；短数据及新绘图区宽变化有回归断言。GitHub未同步。

## 2026-10-15 空心阳线透出高亮与画笔偶发失败

- 显示根因：阳线原upColor白色不透明，挡住下方4px原生高亮，只剩上层普通细MA。按用户澄清改为透明内部，边框/影线及阴线实体保留；underlay层级/宽度不变。
- 起笔根因：旧候选仅比较最近柱节点y值，陡线中点在线上也可能超过8px。新closestMaStrokeAt计算相邻有效完整柱的屏幕线段距离；不跨gap/缺值/未完成柱，真实时间锚定和锁周期不变。
- 回归fixture：点(10,150)到(20,100)线段中点(15,125)旧法返回null，新法可命中，另有gap拒绝断言。Astra独立brush/underlay/frontend复核通过；全部8组前端CJS通过，aesthetic相关18项通过。实际8780独立页陡线中间起笔成功，正向MA10及反向MA20均生成高亮，空心阳线透出粗线、黑实体仍遮挡。截图`../runtime/tests/ma-hollow-hit-20261015/after.jpg`。未保存正式样本；原用户页未刷新；GitHub未同步。
- 边界：修复了可重复证明的节点命中失败，不宣称已排除所有偶发情况。

## 2026-10-14 本轮研究台源码上传范围

- 目标：私有仓zpjingok/projectai-source的main。本批纳入研究台静态界面、均线底层绘制、MA标注保存及冻结几何修复、相关测试、当前需求和本交接。采集改动、提示词/发布脚本、审美识别算法、正式样本与对象数据保持本机，未纳入本批。
- 发布前核对：8组前端CJS回归、MA标注/冻结几何/审美features-loop共37项Python测试；实际UI证据见下方各节。推送结果以本批Git提交与远程main核对为准，下方旧节“GitHub未同步”为当时状态。

## 2026-10-14 入场K线快捷键与持续绘制

- 裸1经输入/弹框/IME/修饰键/研究类型保护后复用setMode；提交K框保持entry-candles模式。Esc先清drag/preview再释放capture，正常pointerup同样先清drag，防lostpointercapture误退及取消后误提交。保存逻辑不改。
- frontend定向及JS语法通过，Astra独立复核通过；aesthetic相关18项通过。8780独立tab按1，点单K后工具active，直接拖选组合后仍active，框宽42.857px；Esc回浏览且框保留；备注输入1保持浏览。未保存正式样本，用户原页未刷新。截图`../runtime/tests/sticky-entry-k-20261014/sticky.jpg`。GitHub未同步。

## 2026-10-14 统一入场K线工具

- index.html两处工具入口合并，app.js统一pointerup提交按首末柱判定单K/组合；click不再二次提交。工具过滤、提示、preview、saved页新建入口同步，保存字段不变。
- frontend回归及语法通过；Astra独立复核通过；aesthetic相关18项通过。正式8780独立tab点击生成宽3.896px单K框，拖动550到590生成宽42.857px组合框，均保存可用；未保存正式样本，原用户页面未刷新。截图`../runtime/tests/unified-entry-k-20261014/combo.jpg`。GitHub未同步。

## 2026-10-14 审美复核信息颜色

- 仅改static/aesthetic.html样式、aesthetic.js renderMeta展示class/span；无后端、识别、队列、保存或用户记录改动。实际模型/档位未核实，本轮小型可逆UI改动未另调度。
- JS语法通过；aesthetic features/loop共18项通过。独立浏览器实际出图，多头背景rgb(253,232,232)、空头rgb(228,244,233)、S线文字rgb(124,58,237)；右箭头由第1条切到第2条，已标仍50/50。未提交评价、未修改备注。截图`../runtime/tests/aesthetic-colors-20261014/long.jpg`、`short.jpg`。用户原页未刷新；GitHub未同步。

## 2026-10-14 均线高亮笔右侧空白区松手修复

- 根因：拖动端点只搜索指针附近的真实柱；松手位置超过最后一根柱后返回空，沿用上一事件的端点。快速拖动时该端点可能仍是起点，形成难以察觉的单柱标记。
- 修改 `research-ui/static/app.js`：拖动与松手在右侧空白区时吸附到当前可见的最后一个已完成且该均线有值的柱；普通线内吸附、左侧空白区及范围完整性校验保持原规则。保存失败的提示补充“范围内”的限制。`tests/test_ma_brush.cjs` 增加右端、左端和末柱未完成的用例，并对齐已存页直接新建的现行工具状态。
- 验证：`node --check research-ui/static/app.js`、`tests/test_ma_brush.cjs`、`tests/test_frontend.cjs`、审美相关 18 项均通过。正式 8780 服务的独立浏览器页上，MA50 从 2026-09-22 拖至 10-14 最后行情右侧空白区，首次即生成 1 段，末端为 2026-10-14 00:00；未点击保存，验证页已关闭，用户原页未刷新。`/aesthetic.html` 实际出图确认。GitHub 未同步。
- 限制：本次只核对了一个真实画笔拖动样本，尚未覆盖用户所有偶发路径。若原页面有未保存草稿，先保存，再刷新以加载新代码。实际模型/思考档位未核实，本轮未另行调度。

## 2026-10-14 已存页直接绘图新建

- app.js区分普通saved工具入口与inline旧样本编辑。新建清editingId/revision/context、预览及旧异步令牌，保留chart/bars/dataset及视窗；旧编辑上下文不转新建。当前与savedBrowseOrigin隐藏草稿均有取消保护，reviewCaptureSession排除。
- frontend定向回归及JS语法通过，Astra独立复核通过；aesthetic相关11项通过。实际8780普通saved页可见且启用趋势线笔、S线笔、回调结束点等，点趋势线笔转current空草稿并进入ma-brush，合约保持IM，尚无标注时保存禁用。截图`../runtime/tests/saved-tools-new-20261014/saved-tools.jpg`。未保存或改写正式样本，未刷新用户原页；GitHub未同步。

## 2026-10-14 行情直接显示已存标注

- 有效renderer删除cluster/status输出；历史均线用冻结display_points，K框保留原价位，缺失时间断线。修复geometry导出过时的跨判断点拒绝，不改研究因果cutoff。
- frontend、underlay通过，geometry+MA标注19项、aesthetic相关11项通过；Astra独立复核通过。8780只读载入S-Trend-Pullback-Resume/S-0006，均线高亮与历史K框可见，cluster为0，无历史行情状态文字。截图`../runtime/tests/saved-overlay-clean-20261014/clean-overlay.jpg`。
- 正式服务按原命令重启PID79183，未保存正式样本、未刷新用户原页，GitHub未同步。任意live窗口视觉验收未完成，当前截图是载入样本后的视图。

## 2026-10-14 当前编辑层入场辅助线隐藏

- 根因：上一轮仅处理历史及冻结层，载入样本后的drawAnnotations仍输出主入场虚线和文字。现对主入场保留圆点，移除line/text；离场及入场数据不变。
- 实际浏览器只读加载STR-V2-0010/S-0013：已存样本直接编辑、切换当前样本均为0条主入场线、0个“入场点”文字、1个编辑圆点。蓝色K框保留。截图：`../runtime/tests/entry-editor-guide-fix-20261014/entry-fixed.jpg`。未保存正式数据，未刷新用户原页。
- frontend定向回归、JS语法通过；Astra独立复核通过；11项aesthetic相关单元测试通过。实际每日审美出图未在本次验证。GitHub未同步。

## 2026-10-14 K线入场框浅蓝色

- 修改styles.css的entry-candles当前/selected/preview/历史/frozen样式；app.js仅为预览补专属展示class，不改框坐标或保存数据。普通stroke为rgba(0,112,192,0.82)，fill为rgba(0,112,192,0.15)，保留5/3虚线；选中态更强。
- 正式页面只读载入STR-V2-0010/S-0013，当前框及两个历史框计算样式均与上述一致。未保存正式样本，未刷新原用户页面；只读验证页已关闭。截图 `../runtime/tests/candle-box-blue-20261014/blue-box.jpg`。
- Astra只读确认样式覆盖和范围通过；JS语法/CRLF diff通过，11项AES相关测试通过；未为纯视觉改动新增测试文件或运行完整前端回归。GitHub未同步。

## 2026-10-14 历史入场线/标签隐藏与默认成功

- **改动：**只改实际生效的历史geometry与冻结点renderer，entry_time/decision_time标记不再输出guide/text，圆点和框保留；同柱同价entry/exit仍正确显示exit。新草稿outcome默认为success，所有旧样本仍按存值/缺失pending载入，category不变。
- **验证：**frontend定向回归、语法/diff通过，Astra独立只读复核通过。8798隔离UI：空草稿success，载入fixture S-0001保持pending，清空后success，S-0002保持failure；历史层2个circle、0条line、可见文字仅两个入场K框与簇标签，无“入场点”。截图 `../runtime/tests/entry-overlay-default-20261014/overlay-default.jpg`，结果 `validation.json`。未保存/删除正式样本；测试服务已停止，副本保留。
- **fixture说明：**初次复用此前K线fixture发现样本已soft-delete，原因是前次删除验收的copytree保留project-relative folder引用，实际删除发生在更早的runtime/tests/candle-entry-20261014/store，而非新的auto-confirm-store子目录；两者均为隔离测试资料，正式树未触及。当前8798改为Store新建策略并断言所有folder都在新fixture root，再用只读取得的正式行情/标注创建pending/failure测试资料。前次删除验收的UI结论不变，其实际隔离样本路径在此纠正；不能将copytree视为Store完整隔离。
- **部署：**仅前端，原页保存工作后刷新生效；未自动刷新用户原页面。GitHub未同步。

## 2026-10-14 已存删除后保留标签页

- **根因与修改：**原删除成功后调用selectStrategy重新载入，默认切回current并重置编辑器。现改为局部移除列表、更新计数，不调用selectStrategy或setRightPane；删除其他样本保留草稿/行情，删除当前样本清理其编辑身份并继续留在saved。
- **保护与测试：**保存/载入期间拒删，成功响应核对策略及选择序号；取消和失败不改上下文，删除成功才使旧预检失效。frontend定向测试覆盖上述路径并通过，语法/diff通过；Astra独立只读复核无阻塞。11项AES相关测试通过。
- **实际浏览器限制：**8796使用先前K线隔离fixture的副本，未访问正式样本执行删除。第一次实际点击测试删除时，原生confirm使CDP控制阻塞，getJsDialog未识别对话框；请求用户手动取消。未将这次尝试标为实际UI通过，未绕过受限的Codex原生应用控制。
- **证据与状态：**`runtime/tests/saved-delete-20261014/fixture.json`记录隔离根与进程；自动确认测试fixture8797亦因同一原生对话框阻塞导致点击不生效，未标为通过；两个隔离根回读均保留2样本，没有实际删除。验证记录 `../runtime/tests/saved-delete-20261014/validation.json`。用户已手动取消8796确认框；随后重启8797测试fixture并实际验证：删除S-0002后仍saved、S-0001未保存备注保留且保存可用；删除正在编辑的S-0001后仍saved，计数0。后端回读为空列表，正式删除0。截图 `../runtime/tests/saved-delete-20261014/after-delete.jpg`，`validation.json`已更新passed。测试服务再次停止，副本保留。代码修复与隔离UI验证已完成，GitHub未同步。

## 2026-10-14 取消排序与K线入场专用工具（已实现、隔离UI通过）

- **用户范围：**取消自定义顺序及上下移，保留最近策略；入场K线研究仅单K点击与组合K拖选，自动入场K为本柱/组合最后柱。单K虚框上下为high/low，左右为邻柱中点。
- **设计：**沿用entry_candles与entry_time，schema和服务均允许start=end，无需后台格式变更；重新选柱时自动收盘口径，不将完整OHLC回填开盘。旧样本打开不改写，重选才更新。仅适用entry+candles，保留MA/evolution工具。
- **隔离环境：**`runtime/tests/candle-entry-20261014/store`复制正式STR-V2-0010中两个样本及其冻结行情，用新身份创建副本；8794进程仅使用该根。正式树只读。元数据见 `../runtime/tests/candle-entry-20261014/fixture.json`。
- **分工：**Astra High方案和只读复核，Luna High施工，主代理实际UI与保存回读验证。其他已有改动保留，未做GitHub同步。
- **实现：**app.js/index.html/styles.css取消排序控件、事件、读取旧顺序和对应样式；保留last strategy。新增入场单K/入场K线组合，current/preview/frozen/history/scan/命中检测共用半柱边界几何；只在新选择时更新entry_candles/entry_time/close，未放宽后台。
- **实际UI：**8794副本S-0001原revision1；点击单K保存revision2，start=end=entry_time=1783555200，low4672/high4869与冻结柱相等；虚框宽12px。反向拖选11柱保存revision3，high4926/low4623，入场为末柱；正向拖选10柱保存revision4，high4975/low4623，entry_time=end。刷新并重开后虚框宽120px、工具仍仅两项，排序控件数0。结果 `../runtime/tests/candle-entry-20261014/browser-evidence.json`，截图 `single-k.jpg`、`combo-k.jpg`。
- **自动与复核：**8套CJS前端测试、语法与diff检查通过；schema等时间框验证通过。11项AES相关测试通过。自动日志 `../runtime/tests/candle-entry-20261014/frontend-tests.json`。Astra独立只读复核无阻塞项。此前每日审美队列准备问题不在本轮修改范围，未提交AES评价。
- **状态：**功能与隔离UI通过，未执行正式样本测试保存；本轮仅前端刷新即可生效，不重启后台。未清除用户原浏览器偏好或旧样本，不自动刷新用户原页面。另开正式新版，选STR-V2-0010后刷新确认仍恢复K-好K、两项工具可见；截图 `../runtime/tests/candle-entry-20261014/production-tools.jpg`。8794隔离服务验收后停止，副本和证据保留。

## 2026-10-14 已存列表直接编辑与行内保存（已实现、隔离UI通过）

- **本轮范围：**当前样本保存区移至备注下；已存列表点击即进入可编辑状态，列表仍可见且工具与新建一致；每行编辑左侧增加保存，复用同一保存管线。取代此前“已存只读、切当前才可编辑”行为。
- **高亮位置：**用户已明确确认笔迹位于蜡烛背后。新增 `static/ma-underlay.js` 作为维护源，生成内联副本置于app.js；当前服务 `/static/ma-underlay.js` 404，因此页面不依赖此地址。前端测试强制源码与内联副本一致；原生LineSeries在candle以下，4px替代旧SVG6px，基础均线与其它注释保持原职责。只消费冻结兼容几何数据，gap/缺值断段、单点保留。
- **保护：**保留未保存确认、版本号及并发保护；列表非当前编辑行禁止保存。保存后继续编辑原样本并保留更新后revision，切页签仅切面板不重新载入。
- **隔离验收准备：**8793服务使用 `runtime/tests/saved-inline-edit-20261014/store`，由正式STR-V2-0012/S-0001与S-0003只读取得行情和标注创建副本。早期准备尝试因server-owned字段拒绝，未写入样本；移除这些服务端身份字段后创建两个副本。正式树未用于测试保存。服务与样本信息见 `../runtime/tests/saved-inline-edit-20261014/fixture.json`。
- **模型分工：**Astra High只读规划与复核，Luna High实施编辑流程及独立高亮模块，主代理进行真实UI与隔离保存验证。其他已有脏改动继续保留，不做GitHub同步。
- **实际UI验证：**8793副本已存页点击S-0001后仍留列表，完整画笔启用，备注面板隐藏。切当前填写备注再回列表，S-0001保存启用，S-0002禁用。连续两次真实行内保存使revision1→2→3；再在已存页用趋势线笔实际新增MA60段（7→8段），保存revision4，总样本数仍2，S-0002维持revision1。未执行正式样本测试保存。回读证据：`../runtime/tests/saved-inline-edit-20261014/browser-save-evidence.json`。
- **布局与截图：**按钮矩形实测noteBottom227.5、saveTop246.5、maTop332.5，顺序正确。截图 `../runtime/tests/saved-inline-edit-20261014/saved-inline.jpg`、`save-below-note.jpg`。实际页面无JS错误，原生高亮加载后蜡烛边界保持可见。
- **自动验证：**8套CJS前端回归、11项AES相关测试通过；发布同步测试10项因本机缺PowerShell全部跳过，不记为通过。日志 `../runtime/tests/saved-inline-edit-20261014/frontend-tests.txt`。Astra最终只读复核无阻塞问题；每日审美页面此前持续准备队列的独立问题本轮未解决，未提交AES评价。
- **状态：**功能与隔离UI通过；正式保存未以测试方式写入。无需重启后台，本轮前端刷新生效；用户原页面不自动刷新，以保护未保存工作。已另开8780正式新版并载入S-0001，仅进入编辑未写入；截图 `../runtime/tests/saved-inline-edit-20261014/production-ui.jpg`。8793隔离服务验收后已停止，副本及证据保留。

## 2026-10-14 12:56 长高亮保存400的正式部署修复

- **用户报错：**`ma_segments[0] classified segment must end at or before main_judgment_time`。截图为碳酸锂60m，回调结束点早于趋势线/S线高亮终点。
- **根因：**磁盘 `ma_annotations.py` 于12:06修改、前端12:07修改，正式Python PID38307却于01:34启动；静态前端已新、内存后端仍旧。此前8792隔离保存成功并未部署到8780。
- **实际操作：**核对旧进程绝对路径和正式storage root；未发现queued/running扫描manifest；仅停止PID38307并启动PID24631，仍使用本项目`.venv`、8780和`strategy-research-v2`，压缩环境值1。未修改业务代码/策略定义，未刷新浏览器。
- **验证：**`tests.test_ma_annotations` 12项通过；正式strategies接口HTTP200，新进程12:56:07启动。服务证据：`../runtime/logs/save-fix-20261014/restart.txt`、`service-check.json`、`server.log`。
- **草稿与限制：**检查时浏览器已转到SSE.000852/30m的S-0001，与用户截图lc/60m不同；返回保留的编辑上下文仍为该SSE样本，故未代存无关样本、未新增正式测试修订。截图中的失败草稿未执行最终重试，不声称已经保存该草稿。用户可回原碳酸锂草稿直接再点保存，无需先刷新。
- **因果边界：**长段以pre_judgment_end_time/post_judgment_bar_count标出前后范围，不物理删去后段research_points；入场研究仍需按main_judgment_time截断。本轮不声称完成所有消费方前视偏差验证。
- **隔离保存验证：**已通过：使用现有fixture在 `runtime/tests/save-fix-20261014/isolated-store` 新增、更新到revision2并重开Store回读；判断点3，高亮end5→6，前段截止3，后段根数2→3，备注保持。证据 `../runtime/tests/save-fix-20261014/evidence.json`。未访问正式研究树执行测试写入。Astra High只读定位，Luna High隔离验证，主代理执行正式重启与页面检查。未做GitHub同步。

## 2026-10-14 策略排序、最近选择与样本直接查看

- **用户范围：**策略支持自定义顺序，启动恢复上次选中策略；点击已存样本直接加载冻结行情和标注，不弹详情框。回调结束判断点时间约束本轮不变。
- **实现：**`research-ui/static/app.js`、`index.html`、`styles.css`。选择框旁的“上移/下移”移动当前策略；稳定 ID 顺序与最近成功选择保存在当前浏览器。失效 ID 回退排序首项。详情弹窗不再用于单样本查看，重叠样本只保留目标选择。
- **查看与保护：**保存原编辑器及行情上下文；读取失败、过期请求不能覆盖用户新状态；进入编辑前沿用未保存确认。所选样本冻结标注不受总历史标记开关影响；冻结均线采用保存点、缺口断开与单点圆标，避免重新计算改变原标注。历史与所选样本按身份去重。
- **实际浏览器：**独立验证页将 STR-V2-0012 连续上移三次，刷新后顺序与选中策略均保持，再恢复原列表顺序；最近选择仍为 STR-V2-0012。点击其 S-0001 直接显示 SSE.000852 / 30m / 8052 根冻结行情，无打开的 dialog；关闭历史标记后仍有7条正确彩色均线高亮 path。截图：`../runtime/tests/strategy-preferences-20261014/direct-sample.jpg`。同时打开 S-0002 验证碳酸锂60m冻结行情，未保存任何正式样本。
- **浏览器限制：**确认框的取消操作在控制通道中未稳定完成，因此实际浏览器“取消后保留草稿”不标为通过；以隔离前端测试覆盖逻辑。原用户页面含7段草稿，未刷新或修改；保留独立新版页供使用。需先保存原页工作，再刷新原页使用新代码。
- **审美依赖检查：**`tests.test_aesthetic_features` 与 `tests.test_aesthetic_loop` 共11项通过。实际打开 `/aesthetic.html` 时一直显示“正在准备今日队列”，未取得出图证据；未更改审美代码/定义，也未提交人工评价，此独立页面加载状态仍待排查。
- **执行分工：**Astra High 规划及只读复核，Luna High 实施；主代理完成浏览器核验与文档。GitHub 未同步，本轮不触碰其他既有暂存和未暂存修改。
- **自动回归：**7/7套前端 CJS 测试通过，含排序记忆、取消编辑、连续请求、读取失败、冻结均线断段和单点检查；语法检查与保留CRLF的diff检查通过。结果见 `../runtime/tests/strategy-preferences-20261014/frontend-tests.txt`。Astra最终只读复核无阻塞问题。

# 发布交接｜2026-10-14 完整冻结研究恢复点（已发布）

## 当前状态

完整恢复点已发布到私有 `zpjingok/projectai-source`：[Release](https://github.com/zpjingok/projectai-source/releases/tag/mac-shared-research-20261014-v1)，tag `mac-shared-research-20261014-v1` 指向 commit `5c401092419af687eb8a483d23a9b4f271ead08f`。本次包含经授权的当前研究台 AES 必要源码、测试和两张用户原始手绘图；`root AGENTS.md`、`data-collection/`、`market-data/`、凭据及全部 `runtime/` 本地备份均未上传。该tag固定2026-10-14冻结快照；后续 main 和本机工作树的变化不自动进入此恢复点。

## 稳定冻结快照

- 已在正式 Store 的 `strategy-research-v2/.store.lock` 下取得短锁。锁持有期间，复制前后源路径集与 SHA-256 均一致，且与本地副本逐文件一致；锁已释放，正式研究台仍运行。
- 冻结研究树为556个文件、166,817,534 bytes。短时 `.store.lock` 与唯一 macOS `.DS_Store` 明确排除；本次 Git/Release manifest 以该精确路径集为依据。
- 冻结引用图包含85个引用、69个对象、62种 dataset identity、264,018,526 bytes 解压数据，未发现孤儿对象。所有引用行记录引用文件摘要、对象相对路径、gzip 摘要和长度、原始摘要和长度及 dataset identity；校验器逐对象解压并检查 gzip CRC、原始字节摘要与数据字段。
- Git/Release 分区为329个 Git 文件和227个 Release ZIP 文件，并集556、交集0。唯一资产 `research-data-01.zip` 为29,780,339 bytes；本地和 GitHub SHA-256 一致。新建tag的隔离冷恢复及真实远端下载恢复均通过。

## 验证与接手入口

- AES 特征与循环的定向测试：11/11 通过。新引用图校验器的有效样本、缺失对象、坏 gzip、畸形 JSON 和内部软链接拒绝样本：5/5 通过。
- 快照与关系清单：根目录 `checkpoints/mac-shared-research-20261014-v1/README.md`、`research-manifest.json`、`frozen-graph-manifest.json`、`research-assets.json`。GitHub恢复回执为 `checkpoints/mac-shared-research-20261014-v1/PUBLICATION.json`；本机完整快照和ZIP staging仍在 `.gitignore` 精确排除的 `research/` 与 `release-assets/`。
- 引用/对象独立验证：`migration/verify_shared_checkpoint.py`；其损坏样例：`migration/tests/test_verify_shared_checkpoint.py`。
- 冷恢复报告：`runtime/migration/mac-shared-research-20261014-v1/verification/prepublish-cold-restore-final.md` 与 `remote-cold-restore-final.md`。最终源码检出恢复227/227，精确文件集合556=329+227；85个引用、69个对象、0孤儿对象逐项与图清单一致，84个current/revision样本路径均可解析。AES定向测试11/11通过。远端clone的冻结图表API返回HTTP 200及8052根bars。 Root随后在隔离冷clone UI中只读查看 STR-V2-0012/S-0001/r2：Tianqin SSE.000852/30m/8052根K线和7段彩色均线高亮可见，API/树复核未发现写入。结果和截图为 `runtime/migration/mac-shared-research-20261014-v1/verification/remote-cold-ui-result.json` 与 `remote-cold-sample-ui.png`；runtime证据未上传。
- GitHub当前 `main` 已包含此tag提交及后续发布记录文档；固定tag和Release资产未变。后续并行策略排序/样本直开改动和2026-10-14冻结之后的研究树变化未进入此checkpoint，继续留在本机。`runtime/migration/20261014-shared-frozen-production/` 下全部备份原样保留。

# 交接｜2026-10-14 冻结行情共享压缩存储（正式转换已完成）

最终验收时间：2026-10-14 01:40:47（Asia/Shanghai）。完成记录见 `runtime/migration/20261014-shared-frozen-production/COMPLETION.json`；正式研究台保持运行。

## 实施结果

冻结行情共享存储已在正式研究树应用。数据对象使用原 JSON 字节 SHA-256 定址，gzip `mtime=0`；研究文件中的 stub 固定记录 schema、digest 和原始长度。所有读取继续校验边界、长度、哈希和解析结果，旧 JSON 仍可读；引用损坏时失败关闭。样本、revision、备注、规则、索引、反馈、扫描命中和 AES 研究材料没有因数据转换而重写。

正式转换覆盖84个合格数据 JSON，共347,101,758个逻辑原字节，形成68个唯一gzip对象；转换清单逐文件保留原 hash/size、reference 和预期 stub hash。策略树转换后551个文件，165,982,531 logical bytes。对象在不同样本、修订和历史匹配扫描间复用。正式对象不执行垃圾回收。

Mac 启动器 `start-research-ui-mac.sh` 当前默认持久启用 `RESEARCH_FROZEN_DATASET_COMPRESSION=1`。在调用启动器前显式设置 `RESEARCH_FROZEN_DATASET_COMPRESSION=0` 可覆盖。初次 UI 进程 PID 36106 使用项目 `.venv` Python 3.12；run 数据目录修复后，最终进程 PID 38307 从持久 Mac 启动器启动，项目根及 storage root 均为本项目正式路径，压缩默认环境值为1。

## 备份、迁移和回滚

- 最终迁移前备份为 `runtime/migration/20261014-shared-frozen-production/BACKUP-v4/project`。`MANIFEST-v4.json`、718文件备份和 `RESTORE-CHECK-v4` 逐文件一致；正式 apply 前源树也与该版本清单一致。清单排除 `.git`、`.venv`、`runtime`、`market-data`、临时缓存和进程锁。先前 v1/v2/v3 及其他证据均保留。v4是apply前源快照；压缩 scan 新run暴露目录创建缺陷后，对`matching_store.py`作了后续最小代码修复并加入回归测试，因此v4不包含这两个post-apply代码文件改动。该修复未写正式研究资料；fixture source-proof确认隔离副本与当前源码hash相同。数据回滚命令只恢复被迁移的数据文件与启动器配置，不会覆盖该修复。
- `BACKUP-READY-v4.json` 记录冷恢复718文件、36个 current 样本文件与44个 revision 文件（共80个 current/revision 路径）、96个数据 JSON。隔离实读器已解析80/80 current/revision，数据 reader 解码96/96；冷恢复与备份逐文件一致。正式 apply 后验证再确认84引用、68对象、80个 current/revision 样本路径、96数据 JSON 及匹配证据读取与备份一致。
- 生产命令在 `research-ui/scripts/shared_frozen_storage.py` 中分为 `production-backup`、`production-apply --apply`、`production-enable-compression --apply` 和 `production-rollback --apply`；现有隔离命令仍受隔离根保护。apply/rollback要求项目根、精确 migration 目录和完整可核验备份；apply前须停止正式服务并确认8780无监听、无真实 server 进程、无 queued/running scans。具体命令见根 `WORKFLOW.md` 与 `runtime/migration/20261014-shared-frozen-production/RESTORE-v4.md`。
- 备份 READY 本地时间约01:09、转换 manifest 完成约01:13、压缩启动配置完成约01:24（2026-10-14）。之前检查到的空0字节 stale `.store.lock` 在确认无进程持有后原子保留到 migration evidence；正式操作期间使用 Store 同一路径排他锁。

正式数据及启动配置回滚命令（停止服务并确认8780无监听、无活动扫描后执行）：

```sh
runtime/python/cpython-3.12.10-macos-aarch64-none/bin/python3.12 research-ui/scripts/shared_frozen_storage.py production-rollback --project-root "$PWD" --migration-dir "$PWD/runtime/migration/20261014-shared-frozen-production" --apply
```

## 验证与差异说明

- 正式 apply 后 read-only 报告验证84/84 reference 与68个gzip对象、80/80 current/revision读取、96/96 dataset解码、21个历史run和38个run数据集，内容与转换前一致；同日根级独立核对也逐对象确认84/84原字节。见 `runtime/migration/20261014-shared-frozen-production/verification/postapply-readonly.json`、`postapply-conclusion.json` 和 `preapply-v4-conservation.json`。
- `postapply-readonly.json` 原样保留 `pass:false`：其中唯一差异是 apply 后并行 AES 任务追加的 `handoff.md` S形中段进展，不涉及正式研究数据。独立结论文件将数据验收标为通过，并记录该文档差异来自其他既有并行工作；本次 handoff 的正式迁移内容是此后追加。不要将报告的原始false改写为true。
- 正式UI由 root 实际打开验收：两个现存样本及 MA 片段、用户备注准确显示；历史run 127条命中，10条已评价（形态2、走势成功4/失败4），旧冻结hit 2016-04-14、2612根bar图表正常打开。没有保存正式样本或反馈。8795 AES 使用固定日期2026-10-13的已有只读队列，50条可见，图表MA3/5与120/168可见，没有创建新队列。详情见 `verification/ui-acceptance.json`。
- 新增压缩写入回归测试并通过：真实 `MatchingStore.start_scan` 在新 run 的 `datasets/` 目录不存在时执行压缩冻结，`MatchingStore` 重开后能够读 current run data；stub hash、reader解码对象及gzip展开字节均一致。此测试发现并修复了压缩分支未创建 run 数据目录的问题。隔离 validator 以保留原失败run并另建新run的方式复验通过：2个新样本的current/revision、1个completed压缩scan在fresh Python进程均解析成功；样本与scan复用一个SHA-256对象，mtime及样本stub在复用后不变。fixture源码与正式源码hash相同。正式树没有运行测试写入。证据为 `verification/writer-restart-validation.json` 与 `writer-restart-source-proof.json`。
- 项目相关回归：新增scan压缩回归包含在root最终记录的30项冻结数据、resolver、AES相关测试中，30/30通过。修复文件先在源码定向1/1通过，再同步到隔离fixture并通过source hash核对。既有 backend continuous semantic_role 旧断言基线差异仍不属于本次，不更改无关语义。结果见 `verification/regression-final.log`、`writer-restart-source-proof.json` 与 `service-final-health.json`。

## 本轮边界与交接

未启动扫描、collector、训练或新 AES 队列；未执行策略研究结论更新。保留源工作区既有未提交修改和17MB/273个历史删除等用户状态。无 GitHub push，无清理 runtime/旧备份。正式服务和浏览器由 root 管理；最终服务已重启为 PID 38307，catalog、strategies、S-0006冻结dataset及AES固定2026-10-13队列均返回200，默认压缩环境值1。真浏览器历史命中/冻结图与只读AES图表复核完成，细节见 `verification/ui-acceptance.json`。

模型路由：方案审查 Astra Extra High；施工 Luna High；独立存储验证 Luna High。路由按本轮任务约定执行；不把模型意见当作数据验收证据。

# 施工交接｜2026-10-13 审美打分与每日复核（第一阶段已完成，待正式使用）

需求标准见根目录 `行情标注研究界面_需求.md` 顶节“审美标注与结果统计分轴的研究循环”。方案讨论见对话 57b52aec-30ab-4a21-8b3e-c7a893ba7ed6。接手者从第一个未完成步骤继续，每完成一步更新本节状态和验证结果。

施工约束：新功能放在独立包 `research-ui/aesthetic/`，现有大文件（`store.py`、`app.js` 等）只做最小挂接；不改既有样本、反馈、扫描、规则、提示词。研究数据写在 `strategy-research-v2/AES-审美复核/`。研究环境无 sklearn/scipy，模型用 numpy 自写，不新增依赖。所有特征只用决策柱及之前的已完成柱，缺口/未完成柱使均线重新预热。

| 步骤 | 内容 | 文件 | 状态 |
|---|---|---|---|
| 1 | 特征计算 + 宽松候选生成；种子样本（0002、0003、0005–0009 的 30m/60m 有效样本）转为“像”标签，另把已评价形态的机器命中（pattern_fit）转为起步标签 | `aesthetic/features.py`、`aesthetic/candidates.py`、`aesthetic/seeds.py` | 已完成：IM 30m 8068 柱 → 1535 候选，60m 5102 柱 → 965 候选；起步标签 7 条（用户样本 2 像；0006 命中 像2/不像1/不确定2），4 个样本因无决策时间跳过 |
| 2 | 截断前缀一致性、多空镜像测试 | `tests/test_aesthetic_features.py` | 已完成：4 项通过（截断前缀、缺口重置预热、特征镜像、候选镜像） |
| 3 | 标签存储（追加式、可撤销）、打分器（numpy 逻辑回归）、每日队列（随机/边界/相似三类） | `aesthetic/labels.py`、`aesthetic/scorer.py`、`aesthetic/workspace.py`、`tests/test_aesthetic_loop.py` | 已完成：3 项测试通过；15 品种 × 30m/60m 候选池 75,912 个，队列 50 条（每级别随机10/边界10/相似5），每日首次生成约 30 秒 |
| 4 | API 挂接与每日复核页面（决策柱靠右、标注前不给后续行情、1/2/3 键与原因键、撤销） | `aesthetic/api.py`、`static/aesthetic.html`、`static/aesthetic.js`、`server.py` 最小挂接、`static/index.html` 顶栏入口 | 已完成，隔离端口 8791 真浏览器验证（见下） |
| 5 | 周报脚本 | `aesthetic/report.py` | 已完成：隔离数据上生成成功 |
| 6 | 正式 8780 重启后由用户实际使用 | — | 待用户重启研究台 |

### 运行方式

- 页面：研究台顶栏“每日审美复核”，或 `http://127.0.0.1:8780/aesthetic.html`。8780 需重启才加载新代码（`start-research-ui-mac.sh`）。
- 每天第一次打开时：重新读取种子（用户样本 + 已评价形态命中）与全部标注，**所有级别合并重训一个打分器**（级别不作为特征，模型存 `models/all-<版本>.json`；旧的 `30m-*/60m-*` 文件为合并前记录，保留不删），生成当天队列 `strategy-research-v2/AES-审美复核/queues/<日期>.json`；当天之内队列固定，次日才反映当天标注。
- 种子来源：`strategy-research-v2/index.json` 中所有 `purpose=entry` 且 `research_object=ma` 的策略（不再按编号写死），读其样本与已评价命中。2026-10-13 用户计划删除旧均线策略前，已把当时 7 条种子固定保存为 `AES-审美复核/imported_labels.json`；合并级别后又追加其余级别的 13 条，共 20 条（30m 6、1d 5、2d 2、8d 2、15m 2、60m 1、240m 1、5d 1）。该文件只追加、不删改，记录在 `additions`，训练时始终读入。
- 合并级别（2026-10-13 晚）：候选池纳入全部 18 个级别（1m 至 1mo），隔离实测 321,171 个候选、缓存约 240MB，每日首次生成约 150 秒；队列 50 条＝随机 20（先等概率选级别再抽，避免小级别被淹没）＋边界 20（各级别轮流）＋相似 10（全级别一起找）。隔离实测 18 个级别都有条目。8 项测试通过（含“同一形态换级别得分不变”）。
- S 线放宽（2026-10-14）：候选由“短均线配对”改为“一根 S 线”（MA3/5/10/20/35/50），任一更短均线顺势交叉都算可选触发，新增特征 `cross_gap`，S 线种类以独热特征进入打分器。为控制体量，候选池每个品种×级别随机保留至多 800 个（按日期换一批）：隔离实测共发现 637,153 个、保留 137,770 个，缓存约 108MB，每日首次生成约 4 分钟。随机抽样先等概率选级别、再等概率选 S 线。旧标注（按配对保存）仍可读：S 线取原配对的慢线，缺少的 `cross_gap` 按相邻处理。种子与冻结种子改按来源样本／扫描批次+命中编号对应（编号格式已变），隔离实测训练集 70 条＝每日 50＋现存种子 15＋已删策略的冻结种子 5。9 项测试通过（新增“任一更短均线都能被识别为交叉线”）；8791 隔离页面实测显示“S 线：MA5；近期 MA3 顺势交叉 MA5”。
- S 形中段放宽（2026-10-14）：走平/明显放缓也算回调（见需求文档同日条目），新增 `s_pullback_turned`、`s_slowdown`，走平时回调深度记 0。训练时按当前定义从行情重新计算每条标注的特征（数据中找不到该柱时保留保存时的副本），新旧标注口径一致。候选池格式升为 v3，旧缓存自动重建。隔离实测：发现 611,107、保留 137,935 个，S 形完整的候选中真拐头 51,052、只走平 6,634；每日首次生成约 4.5 分钟；打分器目前倾向“放缓程度较小”（权重 −0.61），与“调整太深”最常见一致。10 项测试通过（新增“只走平不拐头也识别为 S”）。
- 三种手绘关系与曲率拐头（2026-10-14）：见需求文档同日条目；原图保存在 `shotcut/均线S形态手绘/`。候选池格式升为 v5。隔离实测（标注副本）：发现 898,887、保留 149,546 个；每日首次生成约 6 分钟；队列＝随机 20＋对照 9（图1/2/3 各 3）＋边界 13＋相似 8。重算特征后，34 条“像”中 32 条被识别为 S 已形成（修改前 11 条）。临时核对（任一 S 线、决策柱及前 2 根，未写入周报）：图2 判像 7/10、图3 19/31、图1 2/8、都不是 6/18，整体 34/67。样本很少，且标注并非随机抽样、种子全为“像”，只能作为方向参考。周报的分类只按机器为该候选选的 S 线计算，会低估匹配程度。10 项测试通过。
- S 形识别核对（2026-10-14 新增 `aesthetic/recognition.py`）：对每个用户样本，在用户的回调结束判断点上检查机器是否认出 S，未认出时给出是哪一条不满足（无顺势较长均线／斜率没降到 1/3 以下／回调前顺势段太短／斜率尚未拐头／回调太短），并列出前后 3 根内的候选事件和对应的手绘类型；用户标了机器不支持的 S 线（如 MA60）也会列出。基线（标注副本，2026-10-14）：可核对 6 个样本全部认出，但 6 个的 S 线都是机器推断（旧样本没有用回调结束判断高亮笔），所以还不算真正的核对；另有 3 个缺回调结束判断点（0006 S-0007、S-0008，0012 S-0001）。运行方式与处理原则写入根 `AGENTS.md`。
- 多个 S（2026-10-14）：新增 `s_group_below`、`s_group_above`、`s_prior_waves`，候选池格式升为 v6；11 项测试通过（新增“同一根线第二个 S 被计数”）；单个数据集（IM 30m，8068 根）生成候选 1.85 秒，增量可忽略。核对用户新画的 STR-V2-0012 两个样本：S-0001（SSE.000852 30m 空，MA5/10/20 同时走 S）在 MA20 末段识别为 S 已形成、下方 3 根同时走 S；S-0002（GFEX.lc 60m 多，MA5/10）在 MA10 末段识别为 S 已形成、下方 2 根同时走 S；两个都是各线只走一个 S。两个样本都缺回调结束判断点，用户表示会在研究台补上，补上前不计入种子。识别核对报告已加“同时走 S 的相邻均线”“之前已走过的 S”两列。
- 共振（2026-10-14，用户就 S-0007 说明）：MA20 在 12-31 收盘那根斜率仍为正，但相对近端从约 1547 降到 605，判断点（01-05 16:00）回升到约 951，与 MA10 拐头相差 1 根。旧的“降到很久以前均速的 1/3”看不到这次轻微加速。新增 `local_bend`、`turn_sync_count`、`turn_sync_strength`（最近 8 根、彼此相差不超过 3 根）；候选池升为 v8。判断点上 MA10 的同步根数为 5，MA20 这次放缓 0.63（小于 1，即轻微）。识别核对在各 S 线后追加“近 N 根前斜率再放缓后回升”。18 项审美测试通过。
- 多根 S 线取拐头最近的一根（2026-10-14 用户接受）：不再取所标最慢均线。`_s_from_marked` 在回调结束点及之前为每根已标 S 线找斜率见底，取最靠近该点的一根作触发 S 线（并列取较短周期）；都还没拐头则仍用最慢的，以免改成机器推断。其余已标线仍计入 `s_group_*`。16 项审美测试通过。核对：S-0007 由 MA20（40 根前见底、点附近无事件）改为 MA10（1 根前见底、点上有事件、图2）；S-0015 改为 MA5。S-0011／S-0012 只标了一根，时机问题仍在。
- 1 根即可（2026-10-14，用户就 S-0014 说明）：去掉“回调前顺势 / 回调至少 2 根”的硬门槛（`MIN_RUN=1`），1 根趋势后走平也算进入回调。`s_present`、拐头事件、候选恢复事件、识别核对文案一并改。候选池升为 v7。新增测试 2 项，审美测试 13 项通过。重跑识别：S-0014 现为已识别、图1（回调 1 根、间距 0.87 ATR）；用户指定 S 线的样本 11/11 已识别。
- 研究台画笔调整（2026-10-14）：①`ma_annotations.py` 取消越过判断点即报错，改为记 `pre_judgment_end_time`／`post_judgment_bar_count`（仅越过时出现，旧样本无变化）；②`static/app.js` 去掉放置判断点与画笔时的两处拦截，`mainJudgmentAllowsSegment` 恒为真；③按钮与提示文字改名为趋势线笔／S 线笔／回调结束点；④默认研究提示词唯一源 `prompts/research_review.md` 第 66、68 行改为新规则（越过部分仅供后续持仓／离场研究，不得作为入场特征），已刷新 0006、0010、0011、0012 的生成副本（只变提示词与索引刷新时间），`test_evolution_review_prompt` 通过；⑤`aesthetic/recognition.py` 增加“各 S 线笔均线在判断点前的状态”列。验证：前端纯测试通过；后端 270 项中仅原有 2 项（索引字段 `main_judgment_time`、`purpose`）失败，与本次无关；`test_ma_annotations` 已改为断言越过时可保存并带两个新字段。隔离服务 8792（策略副本 `runtime/tests/ui-s-line/store`）实测：给 0012 S-0001 副本设回调结束点 10-08 19:00，MA5/10/20 与四根趋势线越过 1–10 根仍保存成功；页面截图 `runtime/tests/ui-s-line/01-S线笔越过回调结束点.png`。正式 8780 需用户重启后生效。
- 当前种子的 S 线全部为机器推断：旧样本没有用回调结束判断高亮笔标出 S 线。新策略 STR-V2-0012 的 S-0001 缺少回调结束判断点，暂未计入种子。
- 级别不作为特征（用户说明：规则在任何级别都适用）。曾短暂加入级别特征，模型因大级别只有种子“像”而学到“级别越大越像”，属样本来源偏差，已随该特征一并移除。
- 记录：`AES-审美复核/labels.jsonl`（追加式事件，含候选冻结特征）、`seeds.json`、`models/<级别>-<标签版本>.json`、`reports/`。候选池缓存 `runtime/state/aesthetic/pool.json`（约 57MB，已被 .gitignore 排除，可随时重建）。
- 周报：在 `research-ui/` 下运行 `../.venv/bin/python -m aesthetic.report`。
- 隔离测试：设置环境变量 `RESEARCH_UI_AESTHETIC_ROOT=<目录>` 后启动 server，所有审美记录写入该目录。

### 验证结果（2026-10-13）

- 单元测试：`tests/test_aesthetic_features.py`（4）与 `tests/test_aesthetic_loop.py`（3）通过。全量 255 项中 2 项失败（`test_continuous_backend` 与 `test_current_documents` 的索引字段断言，因索引新增 `main_judgment_time`/`purpose`），属于此前两类高亮笔改动，与本功能无关，未处理。
- 接口（8791 隔离）：标注前条目只返回到决策柱的 250 根，`reveal=1` 无效；标注后返回后续 120 根；“不像”无原因被拒绝；撤销恢复上一状态。
- 页面（8791 真浏览器）：决策柱位于最右侧并有箭头；短期判断组加粗、顺势较长均线中粗、其余淡显；按 2 展开原因、再按数字保存并自动跳到下一条；U 撤销；R 查看后续。修复两处问题：空状态遮罩不隐藏，以及快速翻页时显示条目与序号错位（现按屏幕上实际显示的条目保存，并丢弃过期的加载结果）。截图：`runtime/tests/aesthetic-smoke/01-before-label.png`、`02-after-label-revealed.png`。
- `static/index.html` 曾整份变成 LF 换行，已恢复为与 HEAD 一致的 CRLF，内容只改顶栏入口一行。

### 依赖边界（修改研究台时别动或需同步检查）

根 `AGENTS.md`“每日审美复核的依赖边界”一节为简要约束，本节为完整清单。

1. `research-ui/server.py`：`do_GET`、`do_POST` 中 `parts[:2]==["api","aesthetic"]` 的转发；静态文件元组中的 `"/aesthetic.html", "/aesthetic.js"`；`Handler.aesthetic()` 方法。改坏会导致页面打不开。
2. `data_adapter.bars()`、`contracts()` 与 `quality.valid_row(research_context=True)`、`gap_before_row()`：决定 K 线来源、有效柱与缺口重置，改动会改变特征值。
3. 种子读取依赖：样本 `main_judgment_time`/`entry_time`/`confirmation_time`、`direction`、`contract_id`、`timeframe`、`ma_segments[].semantic_role`；`系统记录/samples/current-index.json` 的 `samples[].sample_path`/`timeframe`；`当前研究/已评价命中.json` 的 `runs[].matches[]`（`match_id`、`signal_time`、`direction`）与 `runs[].latest_feedback[]`（`match_id`、`pattern_fit`）。
4. `static/vendor/lightweight-charts.js`（v5 写法：`addSeries`、`createSeriesMarkers`），升级大版本须改 `static/aesthetic.js`。
5. `static/index.html` 顶栏“每日审美复核”链接，仅为入口；该文件为 CRLF 换行，编辑后保持 CRLF。
6. `strategy-research-v2/AES-审美复核/` 不得手动删改。

### 已知限制与下一步

- 起步阶段 30m 只有 像3/不像1、60m 像1/不像0，均未达到每类 5 条，打分使用按用户描述设定的起步分（`scorer.prior_score`），随机抽样中会有较多明显不像的图，属预期。
- 候选规则较宽（任一较长均线顺势即可），若用户觉得明显不像的太多，可把 `candidates.is_event` 的 `trend_count >= 1` 提高到 2。
- 4 个已有样本因没有决策时间被跳过（0003 S-0002、0006 S-0007/S-0008、0009 S-0002），补上主要判断点后会自动成为种子。
- 后续阶段（自动走势统计、K 线叠加对比）尚未施工。
- GitHub同步回执（2026-10-13）：审美复核、归一化均线与天勤 Mac 记录提交 `029d70f` 已推送至 `zpjingok/projectai-source` 的 `main`。15 份新的冻结行情 JSON 留在本机，未进入 Git。凭证、运行日志和市场行情仓未纳入。

---

# 当前交接｜2026-10-13 归一化均线基准

## 2026-10-13 两类均线高亮与独立判断点（已验证）

- 用户确认：趋势背景高亮笔、回调结束判断高亮笔；一个样本对应一次主要判断，支持多根均线，判断点独立记录；旧高亮未分类；停止新静态图；已存样本点击保留已存页。
- 实际模型：规划 gpt-6-astra / high；后端与前端施工 gpt-6-luna / high。规划和施工实际调度，研究有效性不在本次范围。
- 数据：沿用 ma_segments 与 ma_attention，新增逐段 semantic_role（trend_context / pullback_end_evidence / unclassified）及样本 main_judgment_time。缺失用途只在读取时显示未分类，不批量重写旧样本。主要判断点为真实完成柱收盘的信息截点，与入场点和机器确认点独立；两类已分类片段不得结束于截点之后。用途、备注、位置、冻结数据、索引和提示词均贯通。
- 范围：两类笔及主要判断点用于入场均线研究；离场均线保留普通关注笔，不强套回调结束语义。
- 新保存、修改、另存、演变及匹配采集不生成样本静态图；render_chart=True 明确拒绝。历史图片保留原样且旧读取兼容。
- 真浏览器验收：隔离完整项目 runtime/tests/brush-semantics-20261013/project，8783。实际画 MA120/168 趋势背景、MA3/50 回调结束依据，各有备注；主要判断10:56、入场11:13。第一次保存暴露逐段用途串成最后用途的缺陷，已修复并加入混合用途回归。实际修订 S-0001 r2、另存 S-0002 r1 正确；服务停止再启动后重新打开还原四段用途/备注、独立点。点击已存样本自动加载冻结数据，仍留已存页；绘图禁用，手动当前页才编辑。旧 STR-V2-0002 / S-0002 显示五段未分类及判断点待完善，无写回。
- 验证：相关后端98项通过，MA专题12项通过（包含于相关范围，不叠加计算）；提示词2项通过；3个前端套件及语法检查通过。相关日志为 runtime/logs/brush-semantics-20261013/ui-role-backend-regression.log、prompt-related-tests.log、test_frontend.log、test_ma_brush.log、test_research_frontend.log。
- 保护：正式研究树测试前839文件与原始基线一致；提示词正式刷新9份全部与唯一源一致，247份样本/历史/图片及研究者材料保护核对未变化。隔离原有14静态图片不变，新样本静态图片0。结果见 formal-prompt-sync.json、final-verification.json；UI截图为验收证据，不是样本生成图片。
- 部署：正式服务PID32951，解释器 .venv/bin/python，端口8780，cwd与storage-root均为正式项目绝对路径。首页/static/API200，正式真浏览器重开旧样本、未分类高亮和停留已存页通过；未向正式库保存测试样本，未刷新用户原有浏览器草稿。
- 证据：[隔离重开编辑截图](../runtime/logs/brush-semantics-20261013/ui-final-restored-editor.jpg)、[已存页截图](../runtime/logs/brush-semantics-20261013/ui-final-saved-tab.jpg)、[正式旧样本详情](../runtime/logs/brush-semantics-20261013/ui-formal-legacy-detail.jpg)。详细记录统一位于 runtime/logs/brush-semantics-20261013/。
- GitHub同步回执（2026-10-13）：功能及文档提交 `dbe163f` 已推送至 `zpjingok/projectai-source` 的 `main`。推送范围31文件；凭证、本地测试数据、运行日志与其他未同步任务排除。远端限定副本相关后端76项及前端3套件通过。 使用前保存未存草稿再刷新原页面即可加载新版。

目标：将三类均线形态从模糊观察改为参数翻译、标定和逐点复核。主需求见根目录 `行情标注研究界面_需求.md` 当前首节；默认提示词唯一源为 `research-ui/prompts/research_review.md` v8，9份策略生成副本一致。旧文本与当前候选修改前快照见 `handoff/archive/20261013-均线基准模板/`，快照不参与当前生成。

- 实际模型调度：方案子代理 gpt-6-astra / ultra；引擎、候选/扫描、前端施工子代理 gpt-6-luna / high，均由当前可用接口实际调用。研究结论不以模型共识作为验证。
- 新引擎 `process-rule-engine/v1.3` / `rule-engine/v1.5` 支持6项因果相对特征，旧原价 slope/spread 不变。3柱斜率是总相对变化率，分母为历史MA，不除3；历史走平窗口排当前。
- 0006/0007各一份 `normalized-kink` v1：前7柱主排列保持+当前恢复，完整窗口8根；0006主35/60、辅助5/10，并沿用慢线方向过滤；0007主5/10/20、5/10恢复，0有效人工样本，首批只为机器探索。外部64%/10根和1800+到约100仅为用户陈述，未取得可复核统计资料。
- 每个选中冻结输入固定最近至多1000根合格完成柱，完整历史用于预热。8个当前有效0006样本映射到7个唯一合约/周期，不合并不同冻结快照；每主题7个正式扫描目标。新扫描、旧规则与原人工反馈分开保留，未评价命中不作为负例。
- 当前阶段：扫描执行中，实际run与状态唯一回执为 `runtime/logs/normalized-ma-20261013-receipt.json`。已完成0006首5个目标，共76条机器候选；这是阶段快照，不是最终数量。首IM run 为 `R-20261012T175638.799272Z-acf07576`，34条，completed，errors=[]。
- 既有质量、规则回归57项（rule相关49、scan admission8）、提示词2项与前端测试通过。高亮实现按当前命中冻结条件识别主/辅线，历史窗口按真实信号时间与offset取局部片段，不借用跨数据集index。
- **UI验收受阻**：真实页面曾显示0006新候选已载入；后续cua控制通道连续超时，Chrome控制入口不可用，未取得最终命中截图，未完成两策略多空/隐藏/历史规则的真实可视检查。主页、rules和scans接口已核实200；API与程序测试不能代替这项验收。
- 运行入口 `http://127.0.0.1:8780/`，服务已加载新代码；操作与恢复方法见根 `WORKFLOW.md`。未写人工反馈、未为新命中继承旧标签。最终保护核对等待脚本完成。
- GitHub：源码、候选、扫描命中与研究记录已纳入 `029d70f` 并推送 `main`；扫描冻结行情 JSON 仍只在本机，未另建 Release。

---

# 交接补记｜2026-10-13 默认 data-only 保存

冻结行情 JSON 与注释为常规完整证据；新建/修订默认跳过静态图，但独立校验冻结 bars。内部 opt-in 图像生成与 revision 保留。唯一默认提示词主源升至 v7，9 份确认未手改的生成副本已同步；旧副本备份及测试结果见 [runtime/logs/data-only-20261013-validation.md](../runtime/logs/data-only-20261013-validation.md)。正式 8780 已由 `start-research-ui-mac.sh` 重启，PID 48040（提示词 v7 就绪后）；catalog 与策略 GET 均返回 200。实施由 Luna High 完成；规划沿用 Astra Medium。未来存储去重架构待 Astra ExtraHigh 评估，本轮未实施；研究结论和历史数据未迁移。用户随后明确要求删除本地正式研究树的旧静态 SVG：按 97 路径 allowlist 删除，合计 92,033,470 bytes；JSON、revision、快照与旧图状态/path字段未重写，已发布 GitHub Release 和 checkpoint 未改。

缺图弹窗 DOM 回归通过 Node 模拟 `img.onerror`：旧图隐藏、显示中性提示、冻结行情编辑按钮仍可用。8783 fixture 中删除遗留SVG后，旧 chart API 为 404、冻结数据 API 为 200；父代理已实际查看删除前 data-only 与旧SVG样本界面。最终浏览器控制通道阻塞，缺图后的视觉弹窗未做人眼截图验收。

---

# 本轮最终需求、验收与交接（2026-10-12）

交接状态：v3 候选发布、开发扫描、工程回归与 UI 验收均已完成；下一步待用户复核新候选。独立留出=0，未正式交易采用；扫描计数不代表独立验证或交易表现。

细节和可追溯证据：
- [固定研究说明（完整分析与逐例对账）](<E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/STR-V2-0006_入场研究_S2-M35M60/当前研究/研究说明.md>)
- [固定验证记录（扫描与验收）](<E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/STR-V2-0006_入场研究_S2-M35M60/当前研究/验证记录.md>)
- [当前候选规则](<E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/STR-V2-0006_入场研究_S2-M35M60/当前研究/候选规则.json>)
- [最终分析JSON](<E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/STR-V2-0006_入场研究_S2-M35M60/当前研究/dynamic_entry_iteration.json>)
- [发布收据JSON](<E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/STR-V2-0006_入场研究_S2-M35M60/当前研究/平台验收/dynamic_entry_publish_receipt.json>)
- [引擎验证JSON](<E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/STR-V2-0006_入场研究_S2-M35M60/当前研究/平台验收/dynamic_entry_engine_validation.json>)
- [UI验收JSON](<E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/STR-V2-0006_入场研究_S2-M35M60/当前研究/平台验收/dynamic_entry_ui_validation.json>)

---

## 历史内容（旧顶节以下原文保留）

## 历史顶节｜当前 Handoff｜2026-10-12 STR-V2-0006 趋势稳定描述研究

**最新用户范围澄清（2026-10-12）：**现阶段只判断均线入场形态是否符合，不要求判断鱼尾。趋势时长、幅度和稳定性是保留的探索线索，未来逐步加入，不阻碍用户继续匹配；稳定不代表速度不变，单独加速或减速不能自动排除形态。本段优先于下方历史研究中“下一步先纠正鱼尾”的描述。当前可发现候选仍是 MA35/MA60 同向、MA10 逆向后恢复的 v2 规则，不含 MA5 共同等待；只核对规则列表可发现，未执行新扫描或 UI 验收，也未发布新规则。

### 历史次节｜本轮状态

本轮对当前7个有效样本修订与11条最新已评价 IM 30m 命中，测量MA35/MA60共同方向年龄、共同起点至锚点的净延伸、方向化均线速度/IQR及完成后5/10根路径。Wind-linked数据与未评价命中细节不在当前输入中；没有独立holdout，也没有人工“鱼尾”标签。逐项数据由[本轮结果 JSON](STR-V2-0006_入场研究_S2-M35M60/当前研究/trend_stability_analysis.json)生成，定义、分组样本表和11条命中表见[当前研究说明](STR-V2-0006_入场研究_S2-M35M60/当前研究/研究说明.md)。

主要观察：共同方向年龄是从最近转为两条慢线同时同向处开始的操作定义；连续段年龄不是整轮趋势年龄，共同段计算起点不是整轮起点。两个形态符合的IM锚点年龄22/25根、净延伸2.9943%/3.6186%；MA35近10差分IQR为0.7671/0.7014点，MA60近期5相较前5方向化速度变化+0.2850/+1.4917点，但后者的离散仍然存在。已评价走势失败的7/22 age=101、前段净延伸16.2482%、后5/10为−0.3796%/−0.6059%，但它的形态轴未评价。7/23 age=109、uncertain、走势未评，后5/10仍+2.2483%/+2.6572%；7/24 age=112、uncertain、走势未评，后5/10为+1.9606%/−0.3370%。它们不支持未经用户确认就以100根过滤，也不能标成鱼尾；观察期限本身会改变描述。两个更早的success标签7/15、7/16也分别在62、64根，不能作为长短门槛训练标签。

测量为描述性，未生成新候选、未改候选 JSON、未创建v2对照副本，未执行新行情扫描或写入人工反馈。当前候选文件只是现存可扫描规则；它不自动筛选鱼尾，MA5/MA10等待共同恢复也尚未完整施工，本轮不承诺必须保留或正式采用v2。下一步等待用户把逐例轨迹同图表匹配并纠正“稳定背景/可能尾部”理解，再决定是否形成规则条件及新的检验范围。

## 保存核验

- 固定资料刷新、输入保护及入口核对见[本轮保存核验](STR-V2-0006_入场研究_S2-M35M60/当前研究/平台验收/trend_stability_finalization.json)。
- 后续若用户认可某种区分思路，先把她的理解与AI假设分开记录；阈值仍未知，不能从本轮描述反推。

## 历史 Handoff 摘录（供追溯）

下方自原 2026-10-12 双线恢复递归状态起保留，作为此前阶段记录；若与上述专题输入、测量范围或现状冲突，以本节和固定研究文件当前顶节为准。

## 历史状态摘录｜双线恢复递归及更早记录（本轮专题之前）

2026-10-12 MA5先观察、MA10转下再确认：两例既有差分复核见 STR-V2-0006 当前研究；MA5方向须独立判断，持续时长、同根转向和近零阈值未定，候选尚未完整表达。

当前复核策略为 [STR-V2-0006 S2-M35M60](STR-V2-0006_入场研究_S2-M35M60/当前研究/开始研究.md)。用户语义随研究逐步明确：2026-10-11 MA10 仍记作 AI 辅助确认线；2026-10-12 用户补充为先观察 MA5 持续向下，等待 MA10 也转下再确认调整结束，MA5方向需独立判断。MA5“持续”长度、同根转向及近零处理未定，v1尚未完整表达。候选 `str-v2-0006-s2-m35m60-ma10-return` v1 已经真实校验并导入，具体条件与未解决项见[研究说明](STR-V2-0006_入场研究_S2-M35M60/当前研究/研究说明.md)和[验证记录](STR-V2-0006_入场研究_S2-M35M60/当前研究/验证记录.md)。

研究台正式Store现有3个开发范围run（共6条机器命中）和1个留出正式复核副本（9条，与隔离唯一holdout逐项一致），反馈前的历史快照为9条已评价、6条未评价；反馈后程序投影已有11条已评价（留出复核9条 + 本次目标run 2条），不能把跨run历史未评价总数当作当前复核队列，反馈均保留；本次对照不读取或改写评价细节。留出正式副本不构成第二批独立检验。回执：[开发运行](STR-V2-0006_入场研究_S2-M35M60/当前研究/平台验收/official-development-runs.json)、[holdout正式复核副本](STR-V2-0006_入场研究_S2-M35M60/当前研究/平台验收/official-holdout-review-copy.json)。真实浏览器截图：[IM 提前恢复](STR-V2-0006_入场研究_S2-M35M60/当前研究/平台验收/正式-IM-提前恢复.png)、[S3 2d确认](STR-V2-0006_入场研究_S2-M35M60/当前研究/平台验收/正式-S3-2日-确认.png)。研究台8780保留运行供用户复核。

2026-10-12：用户已将目标开发run两信号都评价为形态符合。MatchingStore 新增 M-000001/M-000002 各一条 revision 1（仅 pattern_fit 与来源备注），Store.refresh_research 已执行；reviewed-only 递归证据现有11条，含此前留出run9条及本次2条。未记录 outcome，未改候选规则、样本、行情或当前复核游标。详见 STR-V2-0006 固定验证记录。

MA35、MA60及MA10按每阶段真实条件局部高亮的DOM与颜色/线宽已经在正式run验收；另有隔离证据覆盖隐藏线与退出后的强调清理。历史命中跨规则版本切换仍未测。样本JSON、revision和冻结dataset字节未变；当前计数以最新投影9条已评价、6条未评价为准；本轮未写入或回退反馈。质量警示保留，命中不代表形态判断正确或交易效果。后续由用户分别评价形态与后续走势，再把已评价反馈纳入下一轮。

上次留出run界面验收快照停在第5/9条（2026-07-22 13:30），当时9条待复核、0条形态已评、9条走势未评；这是历史页面状态，不代表当前投影。见[正式队列截图](STR-V2-0006_入场研究_S2-M35M60/当前研究/平台验收/正式-IM-检验期7月22日.png)。第4个正式 run 保存后，Codex 刷新界面发现该记录时原IM用户锚点仍保留，见[正式用户锚点截图](STR-V2-0006_入场研究_S2-M35M60/当前研究/平台验收/正式-IM-用户锚点.png)。研究台留给用户继续复核。

2026-10-11 本轮增补：仅对比 IM 30m 两个正式开发确认点（2026-09-30 13:30 index 8037；2026-10-08 09:30 index 8040），相距3根有效柱。早候选前 MA10 连续上行10根，冻结窗口只搜索末8根；阶段为5+8+1，对照锚点为5+2+1。MA5−MA10 早候选 +4.47→−1.57、用户锚点 −11.11→−14.07 点。v1 未含 MA5；早候选是否表示调整结束留给用户。最新投影9已评价/6未评价，反馈状态保留。并排图已生成，并经 root 实际查看 PNG 核对：两列共同尺度、截止柱、中文标签、零线和末点数值均一致可读：[PNG](STR-V2-0006_入场研究_S2-M35M60/当前研究/IM_two_signal_comparison.png)、[SVG](STR-V2-0006_入场研究_S2-M35M60/当前研究/IM_two_signal_comparison.svg)、[JSON](STR-V2-0006_入场研究_S2-M35M60/当前研究/IM_two_signal_comparison.json)。

---

# 历史 Handoff｜2026-10-08 S2-M5M10

同日线宽微调已验收：高亮片段较上一版统一加粗 1px。当前 S2-M5M10 的 MA5/MA10 高亮实际为 6px（原 5px），普通曲线实际仍为 2px；保留原色与阶段范围。源码语法检查通过，已刷新研究台打开 M-000010 并核对 DOM 与截图。完整前端测试仍受既有按钮顺序断言阻断。证据：handoff/20261008-高亮线宽加一/修改后.jpg、线宽验收.json。

**同日用户纠正已落实：**高亮改为“命中区域内片段 + 每线自身颜色 + 明显实色加粗”，取代整条可见均线淡光晕。阶段范围外正常显示；单柱阶段同色点；未选命中不高亮全线。AGENTS.md 已同步。显示修改不改规则、行情、扫描或人工反馈；原 S2-M5M10 研究结论不变。归档位于 [20261008-均线局部高亮](E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/handoff/20261008-均线局部高亮/需求与流程.md)。本地服务先前未运行，本轮按既有 server.py 启动（8780，明确指向 strategy-research-v2），日志存该归档目录。

当前主线已按用户纠正收窄：每个用户主题先交付一份同名候选，让用户在研究台肉眼复核后迭代。不要继续扩充 R02 的跨主题 A–F 规则。

主题：STR-V2-0002 / S2-M5M10。冻结批次：B-20261007T191635.429157Z-6ac8ead12be2。目录：[本轮研究](E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/STR-V2-0002_入场研究_S2-M5M10/research/B-20261007T191635.429157Z-6ac8ead12be2)。仅本批次 reviewed-matches 的七条构成归纳资料；原旧 run 的十二条未评价事件不纳入。初始只读盘点见过全量清单，不能宣称本段行情盲测。

唯一规则：s2-m5m10-ma5-pullback-ma10 / v1，名称“S2-M5M10｜MA10保持方向、MA5调整后恢复”。旧 MA35 硬门替换为 MA10 是本轮候选解释，不能证明 MA10 更优或 MA35 无用；三段长度仍属暂定工程参数。M13 是形态 match/走势 failure，完整保留。其 MA5 没有上穿 MA10、间距仍缩小，不能改称金叉或再次发散。

正式新 run：R-20261007T192551.731666Z-e9babdae，同一 415 柱、十四条机器候选。原 M13 对应新 M-000010（2026-01-22），原用户反馈保留在旧 run，新 run 不复制成人工评价。主题 research_progress 已经正式更新为 reviewing 并挂上研究说明、规则、验证和版本差异。

本轮实际均线高亮验收和 AGENTS 补充均已完成，细节及截图见根验收文档。浏览器已停在新 run 的 M10（2026-01-22）；MA5、MA10 显示重点，用户可继续独立评价形态和走势。代码只改现有研究台显示层，原生 JSON 不新增伪字段，不改变匹配结果。根文件更新前在 handoff/R-20261008-S2-M5M10/更新前，界面文件另存 ui更新前。另有修改前即失败的 evolution 前端文案断言未扩范围处理。

下一轮：用户先逐条判“像/不像/不确定”，走势另评，并写明具体哪段不像。读取届时新冻结的 reviewed-matches，回查所有纳入案例；不要用失败标签当形态否定，不从十四条机器候选直接得出盈利或泛化结论。脚本 import_and_scan_frozen.py 有回执防重复；一般不需重扫。

---

# 历史 Handoff｜R-20261005-02（保留当时证据与限制）

2026-10-05已完成一轮实际研究及一次F候选迭代。优先读[研究说明](E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/research/R-20261005-02/研究说明.md)、[验证记录](E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/research/R-20261005-02/验证记录.md)、[版本差异](E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/research/R-20261005-02/版本差异.md)和[流程步骤](E:/BaiduSyncdisk/ProjectAI/123/strategy-research-v2/research/R-20261005-02/流程步骤.md)。

当前6主题、11保存记录（10有效/1软删除）、13修订、7唯一dataset/10精确引用路径、18,880柱；无新增样本反馈。全部多头outcome/category=pending；10个用户判断点、9个原始止损保留。旧strategy-research不纳入。原样本、R01、生产索引和批次不变。

A/B原版不变；C反复斜率调整、D最多额外3根等中线共向、E一次MA3/5相对位置恢复、F反复相对位置恢复。F从E漏掉LC2d290产生，不能称为事前独立假设。六规则合并9记录/7精确锚点在原判断柱确认，仅为发现材料贴合计数。LC2d278保留价格先恢复但交叉未发生的遗漏。

发现区间247信号柱、877视图柱、42规则/源组合，47规则事件/25源向信号去重；补充337信号柱、697视图柱、24组合，64规则事件/31去重。66组合独立核对、147前缀、66镜像、66未来扰动通过。六规则格式校验及隔离真实导入通过；42原始组合因缺warmup不可评价，6隔离正式run均failed/source_unavailable。生产UI未验收。

补充范围必须使用范围锁定_v2.json：旧按周期分别隔离方案会复用另一周期发现资料，尚未执行就被推翻；按同品种排除全部已读视图及后续10柱，再加7日和原80根下限。无效止损触及字段已修成null+原因；第一遍与修正前脚本保留，最终使用discovery_v2与supplement。

核心反例：F在LC1d689多头后5柱末−15,382/最大反向21,530；D同调整段2734–2738在2739/2742重复确认，709–714在715/718重复确认；C120m2781空头后5柱末顺向变化−3,952。原shape-fit/outcome没有被后续改写。

时间：time是图表键，比timestamp_ns秒值多28,800；原生bar_end/available_at缺失；2d/4davailable_at由后来采集known_time与bar_end取较晚者。不能把2025起始标签或2026采集时刻当2025实时可用证据。同12月12标签的2d/4d分别12月15/17才完成。source_audit含14字段/18,880行CSV和580聚合组件时间核验。

下一步先收集人工形态反馈和反例，尤其689、278与289/290，保留失败；不要继续增加阶段/容差以覆盖全部已知案例。价格结构若成立，应在新轮锁定新的可执行方法。生产扫描需源质量/时段/可用时间审查；不得仅填warmup=true。最小复核入口是platform_validation_F.py --rule-only与final_checks.py，不要重跑会新增run的脚本。
