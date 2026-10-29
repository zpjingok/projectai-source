## 2026-10-28 策略冻结行情单独发布

- 用户授权上传约271 MB的策略冻结行情；同步包含其直接依赖的71个共享压缩对象约20.6 MB，避免只上传引用文件而无法恢复。范围为147个策略文件及71个对象，共218文件；market-data和约1.72 GB的审美复核冻结来源不上传。
- 已生成39,574,611 bytes ZIP并逐成员校验。在项目内空白源码副本运行已有恢复工具，218文件全部安装；共享图核验88条引用、71对象、0孤立对象通过。当前277条有效样本及共620份样本/历史修订文件全部通过冻结身份与摘要核验，147份数据集可解码；GitHub附件重新下载后压缩包与218个成员逐一核验通过；未将源码副本测试表述为真实界面验收。
- [附件清单](../checkpoints/research-materials-20261028/strategy-frozen-assets.json)、[恢复步骤](../checkpoints/research-materials-20261028/README.md)。`.gitignore`仅追加本附件的精确文件路径，不整目录忽略研究资料；正式数据未改动。
- 发布状态：已正式发布[策略冻结行情Release](https://github.com/zpjingok/projectai-source/releases/tag/strategy-frozen-20261028)，标签`strategy-frozen-20261028`固定到`5231d90`。私有源仓附件大小39,574,611 bytes，1个附件；下载复核、标签提交和非草稿状态均已确认。证据：`runtime/tests/github-strategy-frozen-20261028/`。此条覆盖前文“全部冻结行情尚未上传”的范围描述；完整审美复核恢复仍不在本批。隔离源码副本、下载重复ZIP和临时目录已清理；保留一份发布ZIP、核验脚本、清单与验证结果。

## 2026-10-28 研究样本与策略资料补充同步

- 用户补充要求同步研究样本和策略资料，明确排除`market-data`。本节补充上一批仅源码同步的范围；上一批源码提交仍有效。
- 小型资料已提交1003个路径变动：725个现存文件约34.33 MB、278项本机已存在的删除；包含当前策略索引、样本与历史修订、研究文本、AES评价/捕获记录/冻结队列/模型及3份对话与策略库笔记。两个旧策略目录的删除与当前索引一致，新增/保留4个策略；仅同步现状，不在本机删除或改写研究原始记录。
- 当前有效样本277条：K-好K 72、S-Trend-Pullback-Resume 188、危险K 17、均线离场0。所选JSON/JSONL解析通过，样本ID/revision/索引数量一致，137条唯一冻结文件引用在本机均存在；常见私钥/token格式检查无命中。该检查证明复制范围与本机引用存在性，不代表研究结论有效，也不代表Git克隆能恢复图表。
- 大文件并非仅`market-data`：研究目录含523份审美冻结来源1,715,637,862 bytes、147份策略冻结行情271,199,940 bytes、133份共享压缩对象37,388,603 bytes，共803文件2,024,226,405 bytes。这些用于冻结证据复现，当前尚未上传，已向用户说明并询问是否另行作为Release附件上传。运行锁、缓存和本地备份不提交。
- 机器可读范围与逐文件清单见[`publication-manifest.json`](../checkpoints/research-materials-20261028/publication-manifest.json)。本批只恢复文字与记录，尚不是完整研究检查点；不得用当前行情替换缺失的旧冻结证据。以前的完整检查点仍仅适用于各自冻结时刻。
- 验证证据：`runtime/tests/github-research-sync-20261028/small-material-manifest.json`。未修改功能代码，沿用上一批代码验证；本轮验证数据语法、引用存在性和提交字节一致性。发布状态：研究资料提交`18785bf`已推送私有源仓`zpjingok/projectai-source`的`main`，`git ls-remote`核对一致；725个现存资料文件逐一核对工作树字节和Git暂存对象一致，278项原有删除已同步。13处原始研究文字尾随空格保持不变，不为格式检查改写资料。冻结行情上传决定仍待用户明确，未创建Release或上传该载荷。

## 2026-10-28 GitHub源码同步检查

- 本批同步研究台现有源码、测试、默认提示词、来源清单、需求/流程/交接及关联文档归档，包含离场均线持仓判断、策略快捷键自动选首工具、审美复核升级与首开v2缓存优化、CSV读取及浏览器行情缓存。此前各条目的“未同步”是当时状态；本次发布结果由此节的后续回执覆盖。
- 同步边界为源码与文档；正式研究样本、样本修订/删除、AES评价及模型、冻结行情对象、本地备份、运行状态、日志及市场行情不进入本次提交。GitHub现有研究资料仍属旧快照，本批不是当前研究数据的完整恢复点，也不更新便携分发仓或行情仓。
- 从同步前HEAD导出隔离副本，叠加本批源码后运行269项Python：258通过，10项Windows专属测试跳过，1项需要本地冻结样本的测试在隔离副本跳过、在正式本地资料上只读验证通过；13套前端CJS全部通过。初次检查的测试导入路径问题已通过运行器PYTHONPATH修正；初次缺失冻结样本的失败记录保留。未改测试源码以消除失败。
- 本轮未重复性能测量或真实界面验收；现有真实保存/重开、正式AES出图及首开性能证据仍见相应部署条目。Windows运行未验证，独立新行情首开仍约14分41秒，不能表述为秒开。
- 源码/测试与隔离副本逐文件核对一致；默认提示词与本机离场MA生成副本一致；补齐SOURCE-FILE-MANIFEST的exit_review.py与对应测试。按CRLF现状检查，暂存检查仅报告5处新文件的末尾空行；保留原源码与历史归档，排除该格式提示后检查通过；常见凭据模式扫描无命中，不等于全面安全审计。
- 本轮证据：`runtime/tests/github-sync-20261028/selected-paths.json`、`test-results.json`、`python-isolated-final.log`、`python-local-readonly.log`、`frontend-regression.log`。这些是本机验证材料，不随本次源码提交上传。实际执行模型/档位：未核实；本轮仅同步与验证，未重新调度功能规划或施工。
- 发布结果：功能与文档提交`59003f2`已推送私有源仓`zpjingok/projectai-source`的`main`，`git ls-remote`独立核对远端提交一致，共93个文件。本条为本批发布回执；此前各功能的“未同步”状态由此覆盖。提交使用GitHub noreply身份，未修改全局Git配置。隔离测试副本与临时目录已清理，保留测试日志与清单。

## 2026-10-28 离场均线持仓判断已部署

- 在原离场MA界面加入独立持仓判断点、四种意图和可选备注；1高亮、2判断点、W/E方向、S保存，沿用高亮撤销及重新编辑。可仅标判断点或先存高亮，默认意图未选，不要求入场记录。新增正式空策略 `STR-V2-0014 均线离场`，测试样本未进入正式库。
- 已完成柱由服务端按源行情验证，close-only有效柱沿用既有MA口径；冻结完整样本保留，另生成截止柱及之前的离场证据。投影按revision保存，原始备注和事件编号标为用户陈述，研究提示词要求先复述待确认。此版本供人工与AI研究，不含自动AI调用、离场打分、回测或交易。
- 实际调度：`gpt-6-astra / xhigh`规划与只读复核，`gpt-6.1-terra / high`施工。复核修复历史判断点定位、投影旧版本覆盖、备注读取完整性和旧缺role笔段无操作保存；限定范围复核无剩余P1/P2。新默认提示词的正式生成副本与单一源文件字节一致。
- 验证：独立完整项目根运行70项Python、13套前端回归通过，含AES、冻结数据、保存几何及提示词测试。真实浏览器完成仅判断点保存、意图/备注重开、高亮绘制与Command+Z撤销、清除重选、判断点加高亮保存重开；无修改再次保存revision保持3。入场MA工具仍正常；隔离及正式AES历史队列实际出图，正式两页console无error。见[测试日志](../runtime/tests/exit-ma-review-20261028/python-regression.log)、[前端日志](../runtime/tests/exit-ma-review-20261028/frontend-regression.log)、[核验记录](../runtime/tests/exit-ma-review-20261028/verification.json)。
- 正式8780已由Mac启动器重启，PID由83828变为38018；新页已选「均线离场」。[正式界面](../runtime/tests/exit-ma-review-20261028/formal-exit-ready.png)、[隔离保存重开](../runtime/tests/exit-ma-review-20261028/exit-reopen-verified.png)、[正式AES](../runtime/tests/exit-ma-review-20261028/formal-aesthetic-verified.png)。294份既有样本及AES labels/seeds逐字节未变。正式空策略之外无测试写入。
- 施工前源码/文档保留在[before](../runtime/tests/exit-ma-review-20261028/before/)，本次相对施工前差异为[implementation.patch](../runtime/tests/exit-ma-review-20261028/implementation.patch)。工作树原有改动均保留。测试进程已停止，大型fixture和一次性缓存已清理；保留[验证样本及冻结数据](../runtime/tests/exit-ma-review-20261028/verified-sample/)，其中source_paths仍如实指向原隔离源，原行情副本已清理。
- 发布清单补入exit_review.py，70项静态清单匹配；Windows同步测试在macOS跳过10项，未执行Windows发布。尚未提交或推送GitHub。下一步由用户开始真实标注，按既有研究资料入口做AI复述和纠正；尚无离场策略有效性结论。

## 2026-10-27 策略快捷键自动选首绘图工具

- selectTopStrategy新增仅键盘传入activateFirstTool选项；不同策略等待selectStrategy成功，再校验选择序号、当前ID及忙碌/手势状态，点击首个可见可用data-mode/data-brush-role按钮。同策略不重载草稿，直接选首工具。鼠标入口无参数，保持原浏览行为；取消/失败/过期无工具激活。不改数据格式或绘图提交。
- Astra High只读规划、Luna High施工实际调度；13套CJS与29项AES测试通过。补充隔离VM执行实际函数体并控制异步选择Promise，验证MA/K/语义工具在resolve后激活、鼠标不激活、false/失败/序号过期/更新目标/等待中新手势保护；同策略保留草稿、隐藏/禁用/空工具覆盖。[日志](../runtime/tests/strategy-first-tool-20261027/regression.log)。
- 8780独立OI2701日线429柱：Command1→趋势线笔，Command2→入场K线，Command3→离场K线，保存按钮仍禁用（只选工具未生成标注）；鼠标回均线策略为浏览。同策略备注「保留本次草稿」移出焦点再按Command1，文字保留且趋势笔active。测试草稿清空，未保存正式样本。[均线截图](../runtime/tests/strategy-first-tool-20261027/verified.jpg)、[离场截图](../runtime/tests/strategy-first-tool-20261027/exit-verified.jpg)。
- 静态刷新生效，未重启服务，尚未同步GitHub；此前同步回执不含本次新增。审美兼容页完成准备后实际出图7个canvas，独立测试页已关闭；未修改审美模块或评价记录，未评价/撤销/补抽。策略选择保留S-Trend-Pullback-Resume。

## 2026-10-26 GitHub同步回执：研究台三项UI改动

- 已推送至zpjingok/projectai-source的main，功能提交`f03f81e`；远端main已核对一致。范围仅7文件：离场K线方向、Command+Z、Command+1至4及对应测试/文档。此前各功能记录的「未同步」为实施时状态，本批以本回执为准。
- 发布树从此前HEAD独立导出后叠加局部变更，12套CJS及27项AES测试通过；这27项是远端审美基线，与本机独立升级版本29项不同。代码语法及暂存空白检查通过。证据runtime/tests/github-ui-sync-20261026/manifest.json和validation.log。
- 保留本机其他审美/缓存性能/采集/正式数据与交接整理改动，未整文件吸收；没有改动正式行情或样本。本回执仅文档更新，不扩大功能范围。

## 2026-10-26 常用策略⌘1至⌘4

- 新handleTopStrategyShortcut按每次事件查询顶部可见按钮的DOM顺序，使用hidden祖先/计算样式/clientRects正面积筛选，最多四个；通过原button.click/selectTopStrategy复用切换保护。有效当前策略也消费按键而不重复加载；缺项不拦截默认事件。title及aria-keyshortcuts提示，不占额外按钮宽度；裸绘图数字不变。
- Astra High只读规划、Luna High施工实际调度；13套CJS、29项AES测试通过，语法/差异检查通过。回归覆盖四键、顺序重排、隐藏中间项/零面积/缺项、当前策略及输入/组合键/忙碌/拖动保护。容器查询实际窄宽度隐藏未单独操作验证，仅DOM样式模拟与现有CSS规则核对。[日志](../runtime/tests/top-strategy-keys-20261026/regression.log)。施工前快照在runtime/backups/pre-top-strategy-keys-20261026。
- 真实8780独立页三个入口：S-Trend-Pullback-Resume、K-好K、危险K。Command+2→STR-V2-0010，3→0013，载入结束后1→0012；初始及切换未结束时按键被忙碌保护。当前只有三项，4不改策略。备注焦点按2保持0012与文字；移出输入后2弹出原放弃草稿确认，取消保持原策略及备注。测试草稿清空，未保存正式样本。[截图](../runtime/tests/top-strategy-keys-20261026/verified.jpg)。
- 静态刷新后生效，未重启服务，尚未同步GitHub。审美页本轮仍在准备队列，未取得出图证据；未评价/撤销/补抽。策略保留用户截图的S-Trend-Pullback-Resume。

## 2026-10-26 每日审美复核当天首次打开偏慢

- 21:56 PDT 当天队列尚未生成；当天新行情已发布。进程PID 93448自10/25运行，21:52原生sample显示物理footprint 8.6G、Python计算线程活跃；378份source缓存有326份于21:46–21:50重写。当前1450条有效每日评价，其中普通实时来源评价涉及320个合约×周期组；上一日池有19304候选。
- 只读代码复核显示首开同步执行seeds→training_labels→训练→pool→K匹配排序→冻结写盘；整体训练缓存与来源token相关，source transform受相关适配器代码全文hash影响，共享catalog更新也会使来源token失效；追加bars可使旧标签特征键失效。`_refresh`持有无界数据/计算数组，`features.py:351`逐柱遍历历史waves（age≤500）。当时没有分阶段耗时，不能据此确认主要耗时步骤；后续缓存链路检查见下节。
- 不能精确归因到单一函数或耗时占比：没有Python源码堆栈和分阶段计时。13–14秒仅适用于输入未变且缓存已建立。
- 证据：[只读诊断摘要](../runtime/tests/aesthetic-first-open-20261026/diagnosis-evidence.json)、[原生进程采样](../runtime/tests/aesthetic-first-open-20261026/process-sample.txt)。
- 建议后续按授权增加阶段计时，评估有界分组刷新、保持等价的waves优化及前缀缓存；再验证新行情/标签变化后的真实首开体验。该诊断回执生成时修复未实施；当时未运行队列API、未同步GitHub。

## 2026-10-27 每日审美首开 v1复盘与v2验收状态
真实发布审计发现v1的逐行计算身份包含`source_run`，导致发布批次变化时原生/派生历史前缀缓存失效；因此v1不能宣称有效复用了发布前历史前缀。[publication-field-audit](../runtime/tests/aesthetic-open-opt-20261026/publication-field-audit.json)覆盖7个数据集、42对历史行（5组各取前三行，OI701月线19行及SA701月线8行全量）；排除`source_run`、`source_version`、`parent_versions`后，所有抽查原始字段相同，实际变化只有`source_run`或`source_version`。这不意味着v1原计算hash相同。
v2已在正式源码中从计算身份排除行级`source_run`、`source_version`、`parent_versions`，保留所有其它bars字段，并为source-cache header加入计算身份版本校验；缺失或旧版本安全miss。Astra只读review无阻断。[v2组合回归186项、8.473秒通过](../runtime/tests/aesthetic-open-opt-20261026/v2-regression-tests.log)。
Candidate-v2独立旧catalog warm耗时1051.47264秒，仅作为缓存准备记录，不计作发布后首开。[warm HTTP记录](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/candidate-v2/records/warm-old-catalog/http.json)。post-publication唯一CUA首开已完成：queue ResourceTiming 880.2026秒，item请求365毫秒，首图ready 880.9758秒。[浏览器回执](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/candidate-v2-ui/records/browser-receipt.json)；[首图](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/candidate-v2-ui/records/first-chart.png)。相对优化前冻结baseline HTTP queue 1178.568876秒，queue响应约缩短25.32%；该测量不是15秒性能承诺。[v2服务端阶段记录](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/candidate-v2-ui/records/server-result.json)。阶段计时包括training_labels 250.60681秒（baseline 467.70967秒）、pool 517.92910秒（baseline 601.70116秒）、`_queue_input_fingerprint` 65.02084秒。优化前冻结baseline仍作为后续candidate-v2比较基准；它不是只属于v1实现的成绩。[baseline HTTP记录](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/baseline/records/post-publication-first-open/http.json)。
Candidate-v2隔离等价对账已完成：[semantic-comparison-v2](../runtime/tests/aesthetic-open-opt-20261026/semantic-comparison-v2.json)为`semantic_equal=true`：1635条训练标签、19305候选/378来源、100条队列及模型业务字段相同，只排除5个精确时间戳/cache统计路径。[candidate-index-comparison-v2](../runtime/tests/aesthetic-open-opt-20261026/candidate-index-comparison-v2.json)覆盖378/378索引、共1,255,734条记录（含count=0），所有记录完全相同；header/payload/chunk校验及完整解码通过。此为隔离candidate-v2与冻结baseline的对照，不等同正式UI最终验收。

旧server PID 93448（idle、无TCP）已停止；正式8780已部署，静态资源HTTP 200。受保护迁移只安装378个candidate index及1个feature-cache-v4文件，共379项，预算403,270,375/536,870,912 bytes；dry-run-ready后apply全部成功，逐文件回退证据见[迁移回执](../runtime/tests/aesthetic-open-opt-20261026/seed-verified-math-cache/20261027-011101-756978/receipt.json)。未导入来源缓存、训练模型或AES数据。正式date27 API队列完成100项，响应351.449133秒；首条item为0.176318208秒。普通入口浏览器实测首图通过：0/100，模型`13d287c50781e09a`，首条CZCE.OI月线，console errors为空，未写标签。[正式API回执](../runtime/tests/aesthetic-open-opt-20261026/deployment/production-final-verification.json)、[浏览器回执](../runtime/tests/aesthetic-open-opt-20261026/deployment/browser-verification.json)、[首图](../runtime/tests/aesthetic-open-opt-20261026/deployment/production-first-chart.png)。这次部署验证使用迁入数学缓存并重建来源缓存，不替代独立新发布benchmark；独立post-publication首开queue 880.2026秒（约14分41秒），前三项优化未达到秒开。正式保护记录确认31条旧queue、labels/imported_labels及catalog未变；完整model与before备份逐字节相同，26/27 model/template标识相同，当前production pool缓存hit=378、miss=0、rebuild=0。最终保护与生命周期复核[all_passed=true](../runtime/tests/aesthetic-open-opt-20261026/deployment/final-protection-and-lifecycle.json)：catalog、labels、31条旧queue未变，9份算法/协议源码与验收v2快照逐字节相同，正式PID 83828运行中且浏览器截图已保存；共享缓存407,446,041/536,870,912 bytes，task tmp为空，benchmark Python进程已退出。保留版本快照、benchmark原始材料和回退备份供复核/回退。最初跨fixture/正式根版本假设造成的误报及failed/preflight receipt保留；Astra只读机制复核确认`k_evidence`基于绝对path、size、mtime派生template/label版本，后续采用正式对正式精确备份比较，并非忽略ID，结果没有模型变化。隔离A/B版本字段严格一致，仅5条精确时间/cache统计路径排除。实际模型分工：Astra High规划与最终复核、Luna High施工，缓存迁移另由Astra Extra High复核。已在本机部署并通过正式页面验证，未同步GitHub。

此次只涉及前三项性能优化，不改变识别、评价、UI或每日抽样规则；候选断点增量仍不做。未同步GitHub。

## 2026-10-26 每日审美首开优化施工进展
本节为10月26日施工阶段记录，保留当时基于v1与未部署状态的原文；后续v2最终对账、部署和验收见上方10月27日记录。
A/B实现及review修复已完成并冻结；Astra最终复核完成，主计算与来源缓存无阻断。v4临时文件硬链接保护问题已修复，[4项轻量测试通过](../runtime/tests/aesthetic-open-opt-20261026/final-cache-temp-safety.log)。
183项组合回归[在8.386秒通过](../runtime/tests/aesthetic-open-opt-20261026/final-regression-after-safety.log)；[范围保护记录](../runtime/tests/aesthetic-open-opt-20261026/semantic-scope-guard.json)确认10个评分/识别/K/标签/适配/质量/页面文件逐字未变、7个Workspace方法AST未变。这只证明实现范围边界，不是输出等价证明。
发布前后378来源副本的串行基准中，旧catalog预热首次运行在900秒工具限时结束，确认子进程退出后复用隔离缓存续暖282秒完成。两者只是暖缓存准备与超时恢复，不计作首开结果。
优化前冻结baseline在真实after-catalog下完成首个HTTP队列请求（作为后续candidate-v2对照）：100项、1635条训练标签，HTTP请求至响应体完成1178.568876秒（19分38.6秒）。阶段计时：training_labels 467.70967秒、pool 601.70116秒、train 0.39598秒、_build_queue 1112.83066秒、_freeze_queue_sources 3.88087秒、source_verify_unchanged 2.18198秒；`_build_queue`包含嵌套阶段，不能把这些阶段相加。postpub候选缓存为hit=0、miss=378、compute_calls=378。[HTTP记录](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/baseline/records/post-publication-first-open/http.json)；[服务端阶段/标签/缓存记录](../runtime/tests/aesthetic-open-opt-20261026/fixture/runs/baseline/records/post-publication-first-open/server-result.json)。
[Baseline replay fidelity](../runtime/tests/aesthetic-open-opt-20261026/baseline-replay-fidelity.json)显示隔离baseline与正式10/26既有队列均为100项，id与顺序相同，且id、合约、周期、时间、方向、S周期、cross周期、features、score、queue_source十字段一致；未比较路径相关`dataset_id`，这项对照不能替代baseline-candidate等价验证。[正式数据保护校验](../runtime/tests/aesthetic-open-opt-20261026/formal-protection-after.json)通过，catalog、正式AES记录及runtime状态与基线一致。
候选warm与唯一一次CUA post-publication首开尚未完成，尚无候选耗时、A/B等价或提速结论。后续页面打开记录队列/条目ResourceTiming及首图mark，计时仅写fixture静态JS。施工前快照：[备份handoff](../runtime/backups/aesthetic-open-opt-20261026/handoff.md)；[证据目录](../runtime/tests/aesthetic-open-opt-20261026/)；Astra High规划、Luna High施工为实际调度。
未部署、未同步GitHub。

## 2026-10-26 每日审美首开优化方案（方案提出时未实施；后续见施工进展）

- 后续观察修正了21:56时的“当天队列尚未生成”：队列于22:09:15生成100条；pool于22:09:02更新至19305候选，378来源均miss/rebuild、compute_calls=378。缓存写入与完成时间不能当作页面总耗时或分阶段计时。证据见[诊断摘要](../runtime/tests/aesthetic-first-open-20261026/diagnosis-evidence.json)。
- 缓存链路复核进一步明确：`data_adapter.py:542`依赖签名含共享catalog，随后version和`dataset_id`变化；`candidate_cache.py:139-141`及`workspace.py:641-644`又将`dataset_id`纳入键。因此catalog版本变化可使旧标签特征和候选缓存失效，即使bars内容相同；这不证明378组bars内容都变了，也修正了此前将慢速主要归因于`_refresh`本身的推测。
- 第一阶段先建立冷/暖及输入变化全链路分段时间和峰值内存；分层来源身份与规范化计算指纹，核验来源后复用相同数学结果并重绑当前来源身份。按数据集/方向/S组刷新并恢复原顺序，及时释放数组；waves仅裁掉超过500且不再使用的项，严格保留500边界。
- 旧标签按判断点完整因果前缀和代码版本缓存，每来源一次计算多截止点；K模板/人工窗口证据独立刷新，训练样本集合、顺序和拟合不变。候选断点增量仅为第二阶段可选：需完整恢复全部指标/去重状态、核验旧前缀字节一致，否则回退全量；最后仍按原顺序和原随机抽样生成完整100条并一次发布。
- 验收冻结对账特征、训练样本/顺序、分数与模型、候选/顺序、K证据、因果前缀及多空镜像；覆盖新行情、标签变化、历史修订、冷缓存、重启、缓存损坏和并发。原15秒只适用于未变输入且缓存建立后的既有条件；本方案的输入变化性能暂无承诺。模型分工：Astra High方案复核、Luna High文档整理。以上为方案提出时状态：未改程序或正式AES，未新建队列，未同步GitHub；当前状态见上方施工进展。

## 2026-10-26 撤销高亮⌘Z

- 新handleMaUndoShortcut仅处理裸Meta+Z（字母大小写兼容），通过原undoMaHighlightBtn.click恢复既有均线历史；仅按钮可用且MA可编辑时preventDefault。沿用输入/菜单/弹窗保护，排除IME/重复/修饰键、busy/capture及三类活动手势。index.html保留原行尾，增加⌘Z文字/title/aria-keyshortcuts。
- Astra High规划、Luna High施工实际调度。frontend行为测试覆盖实际历史恢复、dirty及输入/空历史/按钮禁用/修饰键/忙碌/手势，JS语法通过。[回归](../runtime/tests/ma-undo-key-20261026/regression.log)。
- 实际8780独立OI2701日线428柱，在MA168画一段高亮，段数1、撤销按钮可用；按super+z（Mac Command）后段数0、按钮禁用。[截图](../runtime/tests/ma-undo-key-20261026/verified.jpg)。首次点击提示使布局高度变化而未产生段，刷新坐标后拖动成功，不把首次点击当作成功；未保存正式样本。浏览器初次临时tab失效，重新建立指定IAB2测试页后完成。
- 静态刷新后生效，未重启服务，尚未同步GitHub。frontend与MA brush两套回归及29项AES测试通过。审美页本轮仍在准备跨日队列，未取得出图证据；没有评价/撤销/补抽。独立页已关闭，策略选择恢复危险K。

# 当前研究交接

整理日期：2026-10-26（America/Los_Angeles）。本次只整理文档；下述功能、性能和部署状态来自既有记录，不是本次重新运行的验收。历史记录中的日期、时区、进程号和数量保留原口径，不当作当前实时状态。

**当前主线：研究入场形态识别，日常使用研究台与每日审美复核。** 最新记录已部署动态均线角色、好K方向辅助、精修反馈训练、队列准备及行情切换优化；识别质量提升和交易有效性仍未证明。离场K线工具是标注功能，不代表已完成离场交易系统。

## 阅读入口

- [有效状态与证据](#current)：按主题查看已经做到哪里。
- [未解决事项与验证边界](#open)：继续施工或研究前先读；没有闭环证据的事项不因归档消失。
- [已被替代的旧结论](#superseded)：避免按旧入口、旧配额和旧方向规则操作。
- [完整历史与整理核验](#history)：全部旧正文、失败记录、原始字节副本和链接清单。
- 标准：[根需求](../行情标注研究界面_需求.md)；操作：[WORKFLOW](../WORKFLOW.md)；Mac启动：[README-MAC](../README-MAC.md)；跨主题索引：[handoff/README](../handoff/README.md)。

<a id="current"></a>

## 当前有效状态与证据

### 1. 日常入口、动态均线与精修反馈

- 日常入口只有研究台 `/` 与每日审美复核 `/aesthetic.html`；旧 `/lab.html` 跳转每日页。退役实验页脚本、样式及专属临时材料已于10月23日按授权清理；后台冻结/比较模块和原有研究记录保留。自动实验编排没有因取消页面而实现。[历史H008](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h008) [历史H009](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h009)
- 精修显示标准9线 MA3/5/10/20/35/50/60/120/168，按候选实际 S/cross/trend 角色高亮；固定四组合及MA25特殊注入已取消。机器S线识别范围仍为3/5/10/20/35/50，显示范围不能视为识别范围。[历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007)
- 每日候选沿用冻结来源进入精修；形态、解释、时点独立，文字可留空。选择判断只改草稿，保存复核才提交。明确形态判断同步追加每日标签；未判断只保存精修，不确定不进入二分类拟合。失败可重试，撤销、幂等、陈旧修订和迟到反馈均有保护。
- 训练使用人工S周期、判断点和人工K窗口；只消费判断柱及之前资料，尚未学习完整手绘几何关系。31维基础字段保留，新学习向量为39列；后续K方向修订使用模板v3/评分器v4。旧队列模型、排序和已冻结K信息保留，新批次使用新模型。隔离精修保存、回读、返回下一条及训练向量对账已验证；测试标签不是用户评价。[历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007) [历史H005](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h005)
- 新批次目标100条：55高分、25相似、10形态、5随机、5次高分探索；不足时按既定规则补齐或报告不足，不重复凑数。历史50条批次不重写；标完后可再抽，撤销回较早批次的规则保留。[历史H023](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h023) [历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007)

### 2. 均线判断与好K方向分开

“像／不像／不确定”只评价均线结构。K证据单独显示同向配合、反向或不明确：同一窗口、长度和有效模板集合，分别计算两个方向的相似度；默认相似度至少0.65且领先至少0.05才明确方向。阈值未经效果校准，相似度不是胜率。新评分只由明确同向K提供支持；反向候选仍可复核和显示辅助框，不按阴阳线硬过滤均线候选。[历史H005](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h005)

既有K-好K模板来自人工案例，排除同品种跨合约/周期重叠来源；历史记录中“53条模板”是当次读取数量，不是当前固定数量。当前参考库也不自动等于历史时点已知或独立样本外资料。[历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007) [历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010)

### 3. 每日新队列性能：限定条件下通过

10月24日最终版本在现有输入、已建立缓存且完成source-ref索引迁移的条件下，正式代码的新100条完整HTTP队列测量为：

| 场景 | 第1轮 | 第2轮 |
|---|---:|---:|
| 新进程启动到完整新队列 | 14.021秒 | 13.924秒 |
| 同进程换日生成完整新队列 | 14.302秒 | 12.801秒 |

计时包含必要来源冻结和写盘。183份source-ref索引已一次性迁移，含保护审计19.032秒，单独计时且不应重复执行。迁移前15.511秒失败及更早数分钟级结果全部保留。**空缓存、新采集、标签/模板/模型变化后的15秒表现仍未验证。** [历史H004](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h004)

最多4个只读工作进程，候选/来源/训练可再生缓存及临时写入共用512MiB预算；worker窗口另有32MiB估算及2048块上限。磁盘载荷预算不等于系统内存硬上限。17,784个并行/串行候选及最终队列逐项对照一致；427项Python中416通过、11跳过，12套CJS通过，Windows未实机验收。证据：[最终队列对照](../runtime/tests/perf15-final-20261024/records/http-queue/post-migration-final-summary.json)、[最终部署核对](../runtime/tests/perf15-final-20261024/production-final-check.json)。

### 4. 合约与周期切换性能

10月25日CSV标准化快路径保留字段、质量、时间和MA语义，非标准输入回原路径。代表分钟源完整冷读取中位耗时缩短约19%–21%；这里仅清空适配器缓存，不是断电冷启动。日线未见明确整体收益。67项Python及前端pure tests通过；紧凑JSON方案因解析更慢已撤回，失败基准保留。[历史H003](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h003)

后续强ETag条件请求和浏览器对象缓存已部署：每次仍检查来源，未变304，变化200；最多4项、原始载荷48MiB，刷新即清空，不用旧行情掩盖网络失败。三个代表源各10个重复切换样本，到第三动画帧的中位数分别由101.55→63.05ms、92.05→60.05ms、260.15→128.05ms，缩短约35%–51%；第三帧是页面完成代理指标，不能当精确首帧或长期延迟保证。71项Python通过、10个平台跳过，13套CJS通过；真实源修订、乱序、驱逐后保存及正式两页出图已有证据。[历史H002](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h002)

首次加载、旧冻结样本打开、全新研究初始化、跨设备及Windows仍有验证边界；来源依赖签名没有因ETag升级而获得同size/mtime原位修订的额外保障。该边界与审美候选缓存的内容校验是不同路径，不能混用结论。

### 5. 标注、方向初选及样本编辑

| 功能 | 当前行为 | 历史依据 |
|---|---|---|
| 入场K线方向 | 单根/组合均按末根开收盘初选；阳long、阴short，十字不改 | [历史H020](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h020) |
| 离场K线方向 | 单根阴long、阳short；多根阴多short、阳多long，十字不投票、平票不改，选区无效不初选；时点取末根 | [历史H001](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h001) |
| 方向保护 | W/E或下拉手选优先；已有样本及复核采集不自动覆盖。趋势线只在新草稿首段有效trend_context粗略初选一次 | [历史H022](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h022) |
| 画笔与快捷键 | 均线1趋势笔、2 S笔、3回调结束点；K线1开关；S保存；主编辑区Esc清空草稿，输入/忙碌/复核保护保留 | [历史H018](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h018) [历史H019](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h019) [历史H031](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h031) |
| 已存样本 | 行内编辑保存、显式编辑进入当前样本、取消编辑和未保存保护；点击样本保留K线密度 | [历史H055](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h055) [历史H028](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h028) [历史H041](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h041) |
| 历史显示 | Tab隐藏历史几何仍保留底部样本标签；所选编辑层保留；入场K框隐藏主入场圆点 | [历史H026](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h026) [历史H013](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h013) |
| 随机150根 | 排除已标注区间及草稿，优先150根；不足报告实际根数；跳转恢复价格轴，身份变化取消旧响应 | [历史H025](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h025) [历史H024](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h024) |

离场方向最终13套CJS、29项AES兼容回归及正式单K/组合交互已验证；组合逐根计票来自固定数据回归，不能从截图推算。标注与保存测试多在隔离项目完成，不能写成已替用户保存正式草稿。[历史H001](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h001)

### 6. 正式数据、存储与恢复

- 当前行情采集结果以[天勤交接](../data-collection-route/tianqin/tq-handoff.md)为准。其最新条目使用北京时间2026-10-27，属于洛杉矶10月26日：20项现役清单、160原生与200派生发布；正式目录378项、21可读品种、1,228,083行，旧SH2611历史保留。72项历史重叠差异经过供应商修订流程处理，账本保留；全部378项仍为 `review_required`，历史时段待独立核实。此处为整理时文档快照，后续数量不在两份交接重复维护。
- 冻结行情共享压缩于10月14日正式转换完成。按原JSON字节定址，共享gzip对象；读入检查边界、长度、哈希与解析结果，坏引用失败关闭，旧JSON兼容；对象不做垃圾回收。现役Mac启动器持久默认压缩1。具体启动与回滚遵循[流程](../WORKFLOW.md)，不照搬历史PID或重复执行旧迁移。[历史H062](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h062)
- 默认data-only保存，保留冻结JSON、标注、revision；不再生成样本静态图。旧SVG已有明确删除授权和记录；缺图不等于样本数据丢失。[历史H074](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h074)
- 10月23日施工前完整备份的恢复方式见[checkpoint说明](../checkpoints/pre-research-upgrade-20261023/README.md)。其tag与ZIP共同恢复当时未提交内容及删除状态，不能只检出tag或覆盖当前研究目录。10月14日固定恢复点见[checkpoint说明](../checkpoints/mac-shared-research-20261014-v1/README.md)。它们均不自动覆盖之后的新研究和代码。[历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) [历史H058](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h058)
- 源码最近明确记录的已推送功能提交为10月23日 `9193aad`；之后页面收敛、清理、10月24—25日升级/优化及最新采集记录仍写未同步。本次未查远端、不提交或推送，不能把旧发布回执当作全部当前文件已备份。当前工作树已有大量用户修改，继续工作时必须按明确路径处理。

### 7. 研究证据与依赖边界

当前软件验收不证明形态识别提升、胜率或盈利。“真实准确率”旧称已改为历史行级交叉验证；模型分数、交叉验证、独立事件检验和交易表现分别解释。独立检验需冻结规则、输入、训练来源和预算，排除同品种跨合约/周期重叠；未评价不是负例，走势失败不是形态不符。[历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) [历史H016](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h016)

修改研究台仍须保护 `server.py` 的 `/api/aesthetic` 转发、`aesthetic()` 及静态页面；改bars/contracts、质量与gap判断、判断时点/方向/semantic_role、样本索引和已评价命中结构时，同步检查features/seeds。图表库版本和均线语义也属依赖。禁止手工删改AES研究记录。完整清单见 [历史H070](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h070) 和[根AGENTS](../AGENTS.md)；默认研究提示词规则唯一源为[research-ui/AGENTS](../research-ui/AGENTS.md)。本次整理不修改这些规则。

<a id="open"></a>

## 未解决事项与验证边界

以下“待核对”表示历史记录未给出闭环，不等于本次复现了现行故障；继续该主题时先读最新数据或证据。文档整理不自动授权修复、重跑研究或改阈值。

| 编号 | 尚未闭环的事项 | 后续处理与依据 |
|---|---|---|
| U01 | 新队列空缓存、新采集及标签/模板/模型变化后的准备性能未测 | 分场景计时完整新队列；不得用旧队列读取或旧版1077.853秒代替新版本结果。[历史H004](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h004) [历史H005](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h005) |
| U02 | 首次行情加载、旧冻结样本打开、初始化与跨设备收益未单独验证；热请求有离群值 | 区分CSV、网络解析与页面完成；本机真实MT4源缺失，不能用SQLite/MT4回归代替真实源验收。[历史H002](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h002) [历史H003](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h003) |
| U03 | Windows实机与PowerShell发布同步未验收 | 平台跳过不记通过；跨平台部署前补测。[历史H004](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h004) [历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) |
| U04 | 新K方向阈值及排序效果未经人工独立检验 | 0.65/0.05是研究默认；同向软支持不作为候选硬门。识别提升、独立样本外和盈利未知。[历史H005](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h005) [历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) |
| U05 | 精修尚未学习完整手绘几何；不支持的S周期/缺判断点/预热不足条目可能不可训练 | 保留反馈与不可用原因；重新核对当前样本JSON，不沿用10月13日“全部机器推断”等旧总括。[历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007) [历史H068](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h068) |
| U06 | 自动走势统计、持仓/离场规则、成本、仓位、预警与自动交易仍属后续研究；自动实验编排未实现 | 系统蓝图不是上线证明；本轮不能把离场K标注工具当离场策略。[历史H015](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h015) [历史H071](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h071) [历史H009](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h009) |
| U07 | 天勤历史交易时段与供应商修订真值仍待独立核实 | 保留review_required及修订账本；逐任务采集不是统一秒级快照。见[天勤交接](../data-collection-route/tianqin/tq-handoff.md)。 |
| U08 | 10月17日用户原页5段未存标注及409提示没有最终保存回执 | [可见字段记录](../runtime/tests/ma-brush-release-20261017/original-visible-fields.json)不含冻结行情，不是可导入样本；先核对现存正式revision或用户结果，不恢复/覆盖草稿。[历史H027](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h027) |
| U09 | 10月14日碳酸锂60m长高亮失败草稿没有最终重试回执 | 后端已部署、隔离新增/修订通过，但不代表该原草稿已保存；需按具体样本确认。[历史H056](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h056) |
| U10 | 画笔偶发失捕的浏览器根因仍未确定，无法稳定触发全部真实失捕路径 | 已修window兜底及身份保护，保留事件回归；不宣称所有偶发情况根除。[历史H027](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h027) [历史H034](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h034) [历史H042](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h042) |
| U11 | 历史UI细分场景仍有缺口 | 首段方向完整挂起/恢复链未逐条浏览器验收；极小绘图区样本入口不可用；任意live窗口历史标注、原生确认取消保留草稿、活动手势迟到实鼠标并发及清单忙碌控件未全面实测。相关回归与限制见 [历史H022](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h022) [历史H029](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h029) [历史H049](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h049) [历史H057](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h057) [历史H018](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h018) [历史H017](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h017)。 |
| U12 | 归一化均线首批扫描最终可视验收与保护核对没有完整闭环 | 0006/0007多空、隐藏线、历史规则切换原受控制通道阻塞；先核对[原扫描回执](../runtime/logs/normalized-ma-20261013-receipt.json)及当前固定研究入口。后来普通页面出图不能替代这组检查。[历史H072](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h072) [历史H081](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h081) |
| U13 | 历史样本S-0011/S-0012时机、缺主要判断点样本及0007人工案例不足未在本交接统一结案 | 曾有S线指定11/11识别记录，但不是全部时点语义通过；接续时从当前JSON/revision及识别报告核实，不能改写原记录或单例调阈值。[历史H068](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h068) [历史H071](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h071) [历史H072](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h072) |
| U14 | 旧策略研究仍有解释与验证不足 | MA5持续长度、同根转向及近零处理、趋势稳定/鱼尾区分无定论；旧R02重复确认、LC2d278遗漏及689失败保留。旧v3无独立留出，旧R02源质量/warmup/可用时间与生产扫描受限；需重新冻结研究范围，不能直接沿用旧计数。[历史H075](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h075) [历史H078](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h078) [历史H081](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h081) [历史H083](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h083) |
| U15 | 高亮跨判断点的所有消费方前视偏差未全面验证；data-only缺图弹窗最终视觉验收历史未闭环 | 入场特征必须按判断时点截断，不因为后段research_points仍保存而纳入；缺图DOM/接口通过不等于最终视觉通过。[历史H056](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h056) [历史H074](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h074) |
| U16 | 历史回归失败不能一律被后续不同测试套件覆盖 | 10月22日采集61项中3个旧清单断言失败、1个探测目录错误；10月13日两项索引字段断言后来升级记录称已更新通过，但需对具体测试映射；10月8日evolution按钮/文案旧断言无逐项闭环。[历史H012](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h012) [历史H069](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h069) [历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) [历史H082](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h082) |
| U17 | 当前后续修改和最新研究资料未有完整远端同步回执 | 旧源码提交/固定Release不自动更新；本次文档整理也未推送。同步前检查远端、工作树及明确文件范围，保留本机用户变化。 |
| U18 | 7处历史链接目标在本机缺失；外部Release本次未联网复核 | 见[链接核对记录](../handoff/archive/20261026-交接文档整理/链接核对记录.md)。6处旧Windows资料和1处SVG不能虚构恢复；同名PNG/JSON可读但不能冒充缺失原件。 |

建议接续顺序：日常继续标注；如原保存问题仍影响使用，先核对U08/U09，再按新任务处理。性能工作先选定U01/U02中的实际场景；研究工作先确认U04/U05及独立输入范围。跨设备或同步前处理U03/U17；需要追溯旧研究时先处理U12—U16/U18。当前没有后台补测或自动修复任务。

<a id="superseded"></a>

## 已被替代的旧结论

| 旧记录 | 当前解释及替代依据 |
|---|---|
| 10月23日Lab上线、四固定组合、精修不训练 | 页面已取消，后台保留；10月24日动态9线及明确精修反馈训练取代。[历史H009](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h009) [历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007) |
| 50条或60/25/10/5配额、主动挑0.5边界 | 新批次采用100条55/25/10/5/5；旧批次仍冻结。[历史H007](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h007) |
| “真实泛化”“高胜率”、高模型分即好交易 | 只作历史行级交叉验证/形态分数；独立效果未知。[历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) |
| “彻底解决准备卡顿”、9.4秒、所有15秒目标未达或全部通过 | 旧测试口径不能外推；最新只有现有缓存/输入下重启和换日通过，其余见U01。[历史H004](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h004) |
| 离场沿用入场末根阴阳初选 | 10月25日改为单根反向、多根多数。[历史H001](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h001) |
| 关闭历史开关后无底部标签、自定义策略上下移、已存只读 | 分别被底部标签独立、取消排序、行内编辑及显式编辑流程替代。[历史H026](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h026) [历史H054](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h054) [历史H055](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h055) [历史H028](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h028) |
| 10月13日等待用户重启、两类高亮不能越过判断点 | 后续正式重启已完成；长段允许保存，但入场研究按判断点截断。[历史H056](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h056) |
| 旧段“未同步”与后面的已推送回执 | 仅在回执明确文件范围内被覆盖；10月23日后未同步项继续保留。[历史H012](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h012) [历史H010](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md#h010) |

<a id="history"></a>

## 完整历史与本次整理核验

- [归档目录与全部章节索引](../handoff/archive/20261026-交接文档整理/README.md)：包含原研究交接83个标题及原索引9个标题，按原顺序保留。
- [研究交接完整历史](../handoff/archive/20261026-交接文档整理/研究交接完整历史.md)与[交接索引完整历史](../handoff/archive/20261026-交接文档整理/交接索引完整历史.md)：便于阅读的链接修复版；只增加导航、调整链接和明确标注缺失，原正文、数值、失败与限制不删减。
- 原始字节、需求和流程快照存于同一归档目录，`.md.txt`扩展名表示原始证据，不作日常入口；可读历史可以由它们确定性重建并核对。代码文本中的历史路径仍按原项目根/章节解释。
- [链接核对记录](../handoff/archive/20261026-交接文档整理/链接核对记录.md)逐项说明7处整理前已缺失目标；[核验结果](../handoff/archive/20261026-交接文档整理/verification.json)记录完整历史重建一致及本次文档链接/锚点检查。
- 本次不设字数目标，优先保存关键状态、未决事项和证据。只维护当前交接、索引及根需求中的整理规则；未修改程序、行情、样本、AES标注、运行服务或既有证据，未重跑业务测试。未新增模型调用，实际模型与思考档位未核实。
- 后续更新当前主题及未决事项；详细过程放有日期的历史记录并链接。不能仅凭后续“回归通过”关闭旧的具体待验证项，须指向同一场景的闭环证据。当前交接不再逐轮堆叠完整施工日志。
