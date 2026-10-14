# 交接｜2026-10-14 冻结行情共享压缩存储（隔离验收完成）

目标是减少冻结行情重复占用，同时保留原始 JSON 字节与现有研究页面读取结果。实施方案选择原路径 stub + 固定 SHA-256 对象；旧 JSON 继续兼容，新写压缩开关默认关闭。首轮隔离转换范围限定为策略 `系统记录/datasets/*.json` 和 `系统记录/scans/*/datasets/*.json`。基线有两个清点口径：主线程索引视角 current 27、revisions 38、scan manifests 21（19 completed、2 failed）；独立完整读取器加载 80 个 current/revision 样本路径，并纳入 96 个数据候选路径。候选里本次符合“JSON对象且含 bars 列表”的目标为 84 个，剩余路径不改写。带 `deleted_at` 的软删除样本包括在样本读取校验中。

隔离里程碑只复制当前源码和研究树，不从 Git 恢复用户删除内容。非目标备注、样本、反馈、规则、索引及 AES 标注必须字节不变；正式研究目录、8780 服务、行情采集、扫描、GitHub 同步均不属于本轮实施。解引用始终校验长度、SHA-256、路径边界及原始快照身份/canonical digest，失败不允许取实时行情。计划提供 expanded 导出用于逐字节旧格式恢复，以及自包含 compact checkpoint 并验证空目录冷恢复。

实现：`research-ui/frozen_datasets.py` 提供固定对象路径、原始字节摘要/长度验证、限定长度解压、反 symlink 路径检查、原子对象发布和 reference stub；snapshot resolver、Store、MatchingStore 与 server 的冻结行情读取已接入，压缩新写仍 opt-in、默认关闭。`research-ui/scripts/shared_frozen_storage.py` 提供 dry-run、隔离转换、expanded 导出、compact 备份及冷恢复。portable release allowlist 已加入新模块。

隔离交付：唯一认可的未转换基线为 `runtime/tests/shared-storage-20261013/source-before-v2/project`，清单 `source-before-v2/snapshot-manifest.json`。隔离 after 为 `converted-v3/project`（84 个目标、68 个唯一对象）；expanded 为 `expanded-v3/project`；最终 compact 为 `compact-v3/tree`，checkpoint 为 `compact-v3/CHECKPOINT.json`；对应冷恢复为 `cold-restore-v3/project`。`compact-v2` / `cold-restore-v2` 是 CLI 安全补丁前的中间产物，保留但不是最终 checkpoint。market-data 是指向正式行情目录的外部 symlink，不在 compact 中打包。旧 `source-before`、`converted-v2`、`expanded-v2`、`compact-v1` 和其他中间试验产物均保留。

验证：冻结模块与 resolver 19 项、AES 特征与循环 8 项通过。7 个相关后端/规则测试模块共 58 项，57 项通过、1 项基线不一致：`test_index_and_version_archive_preserve_attention_and_input_revisions` 对 `ma_attention` 缺少 `semantic_role` 的旧断言，与当前规范化读取添加 `unclassified` 不一致；父级已在 before-v2 源副本复跑同一失败，确认不是本次改动引入。隔离 v2 报告 `runtime/tests/shared-storage-20261013/validation-report.json` 显示 80/80 样本加载。验证代理报告 `validation-v3/storage-scope-report.json`：96个JSON路径均纳入检查，84个带bars的合格数据文件转换成引用，其余文件保持原样；全量样本current/revision语义、研究数据解码均无差异。策略树before有483文件、494,520,800 logical bytes/495,472,640 allocated bytes；converted/compact/cold各551文件、165,976,688 logical bytes/167,247,872 allocated bytes，84 stubs与68对象。gzip对象18,547,083 bytes，stub 10,563 bytes。逻辑量下降328,544,112 bytes（66.44%），allocated量下降328,224,768 bytes（66.24%）；该值是隔离fixture文件分配量，不等于APFS生产空间回收承诺。非目标路径缺失/新增/字节变化均为0。expanded-v3精确恢复483个策略文件和494,520,800 logical bytes，84个被转换数据JSON均原始字节相等且不含`_objects`。

MatchingStore只读比较见 `validation-v3/matching-report.json`：0006的21个run、38个数据集、2,355条matches，`immutable_evidence` 与 `reviewed_evidence` 两类证据摘要在before/after完全一致（0差异）；其余3个策略的无run状态一致。compact冷对象审计见 `validation-v3/compact-cold-object-audit.json`：checkpoint清单、对象SHA-256和仅从cold tree自身读取对象均核对成功。隔离读性能抽样见 `validation-v3/read-benchmark.json`：同一个2.58MB/2,038-bars数据，完整解码均值plain 15.451ms、reference 15.542ms（+0.59%）；样本量小且未清缓存，只说明本次本机读取表现，不是性能保证。conversion中断续跑的小双文件独立fixture也通过：首个已冻结后，CLI转余下1个；再次运行0转换/2个已引用；expanded两个原文件字节完全相同，只有1个共享对象。最后幂等运行全converted-v3得到0转换/84已引用。

真实隔离 UI：父级在8794打开S4r2/SH5冻结147 bars+6段MA、S6r1/DCE.p 60m冻结8,059 bars+5段MA，实际备注textbox显示“奠定趋势基础/开始回调了/又重新向上了”；历史run `R-20261012T135905.941336Z-82734a36` 的127条命中读取旧冻结hit（DCE.p 1d、signal 2018-11-27），规则、质量与队列可见。8795 AES只读页使用fixture日期10/13读取已有50条队列；父级确认首条 JM 30m 空头图表显示MA3/MA5判断组与MA120/MA168趋势组。没有扫描、训练、标签保存或新队列生成。页面验收记录在本handoff；未生成截图。

边界与结论：隔离脚本使用 macOS/Linux `fcntl` 文件锁，本轮未实测 Windows PowerShell 发布。compact 自包含研究源码及可达冻结行情对象，但 market-data 是外部依赖。正式研究树未迁移；本轮没有启动或停止正式服务、生产扫描、策略运行、行情采集或 GitHub 推送。10/14最终检查时本机8780无LISTEN且HTTP连接被拒绝；不据此推定用户需要重启。正式数据仍保持原样；此报告不等同于已批准或已执行正式迁移。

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
