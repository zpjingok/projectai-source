# 本项目运行流程入口

## 均线离场研究（2026-10-28）

已有页面先保存草稿，再刷新；顶部选择「离场研究·均线｜均线离场」。

1. 按1高亮关注的均线片段；按2后点一根已收盘K线，记录持仓判断点。
2. 选择继续持有、考虑减仓、考虑离场或不确定；W/E选持仓多空。备注可空，不能解释时可先只标点或只画线。
3. 按S保存；在「已存样本」中点编辑可继续补充。Command+Z撤销高亮。清除判断点会保留意图和备注，便于重新选择。
4. 同一段行情的多次判断可用折叠的「关联事件」编号关联，不强制填写。让AI研究时从该策略现有研究入口读取资料：先读对应revision的离场证据，再复述你的说明供纠正。市场证据截止判断柱，用户文字另列；完整图可能显示判断之后的行情，不应据此补写当时理由。

当前只提供标注和研究材料，不自动调用AI、训练打分或执行离场。需求及实际验证见根需求与研究交接的同日条目。

常用策略切换：Command+1至4选择顶部当前可见的前四个入口，从左到右映射；成功后自动选首个绘图工具（MA角色笔或对应K线）。按当前策略键也选首工具且保留草稿。取消或失败不激活，鼠标切换保持浏览，缺项不操作；输入时不触发。

均线高亮撤销：编辑区按Command+Z，等同「撤销高亮」按钮，每次撤销一项。备注/搜索输入时保留文字撤销；活动拖动或无可撤销记录时不执行。

Mac 正式研究台启动及隔离运行规则统一见 [README-MAC.md](README-MAC.md)。需求与交接文档索引见 [handoff/README.md](handoff/README.md)。

## 合约/周期重复切换（2026-10-25）

正式8780已部署条件请求及浏览器行情缓存。保存当前草稿后刷新已有页面；最近浏览的行情在版本检查通过后自动复用，无需手动清缓存或重新采集。缓存最多4份且原始载荷记账48MiB，刷新后首次或淘汰项仍读取全量；来源变化自动替换，网络失败显示原有错误，不静默使用旧行情。结果与边界见当前研究交接顶节。

## 行情读取优化（2026-10-25）

正式8780已载入CSV读取优化。已有浏览页先保存当前草稿，再刷新一次；无需重新采集、清缓存或重建研究资料。标准CSV自动使用快路径，非标准表头、异常行和来源/错误行号字段自动回原路径。实际范围、冷/热测量及证据见 `strategy-research-v2/handoff.md` 顶节；API、均线与研究语义保持。

## 入场识别研究：研究台与每日审美复核（2026-10-24）

本节为当前使用流程，取代2026-10-23的四种组合及“精修不进入训练”流程。升级状态及实际部署见 `strategy-research-v2/handoff.md` 顶节。

1. 日常只使用研究台 `/` 和每日审美复核 `/aesthetic.html`。系统依据候选的实际 S 线、近期交叉线和较长顺势均线显示机器解释；无需选择固定组合。精修默认完整显示 MA3/5/10/20/35/50/60/120/168。
2. 每日复核的“均线像／均线不像／均线不确定”只评价均线结构。右栏独立显示K线“同向配合／反向／不明确”，比较同一K窗口在两个方向的形状相似度。默认至少0.65且方向差至少0.05才明确方向；这不是成功概率。明确反向时按反向相似度显示辅助框，即使同向相似度低于0.65；原同向分数仍保留。缺少有效模板或行情时显示不可用。
3. 从当前候选进入研究台精修。沿用趋势线笔、S线笔、回调结束点和入场K线框；文字备注可留空。形态、解释和时点分别判断，选项先保存在草稿，点击“保存复核（S）”或按S才提交。
4. 明确选择形态符合/不符合/不确定并成功保存后，系统同步每日标签。返回原批次时跳到下一条未标候选，不再重复评价该条。只画线而未选择形态判断时，保留精修，但不自动制造训练标签。同步失败保留草稿及重试请求；不要因页面尚未跳转重复创建另一份反馈。
5. 下一轮训练使用精修指定的S线周期、判断点及K线匹配窗口，并严格限制在判断柱及之前。当前S线笔只反哺周期选择，不表示模型已经学会整段手绘几何关系。判断点超界、预热不足或S线周期不支持时，标签保留、该条训练明确不可用，不能悄悄退回原特征。
6. 已生成的每日批次保留原模型与排序；精修反馈不会即时重排已看队列。新批次才采用新版打分，目标100条：高分55、相似25、手绘模板10、随机5、次高分探索5。候选不足不重复凑数。
7. 系统自动维护完整候选索引、来源缓存与完整训练结果缓存。位置为 `runtime/state/aesthetic/{candidates-v1,sources-v1,training-v1}/`，共用512MiB预算，包含新增缓存临时写入；每个候选/来源逻辑数据集保留当前槽位。来源、模板、标签、撤销、精修或定义变化自动失效，损坏回退。用户无需手动选择实验参数或清缓存；原始行情、标注、历史队列/快照和验收证据不属于自动清理范围。
8. 验收分开报告首次迁移、输入更新、重启后生成新队列、换日生成新队列与读取已有队列。正式部署后发现183份既有source快照尚无source-ref索引；已一次性迁移并逐一验证183份索引与源内容。迁移只新增可再生索引，不创建新快照、队列、标签或模型；不得重复迁移，也不要求用户清缓存。迁移后正式代码在现有输入与缓存条件下，重启两轮为14.021/13.924秒，换日两轮为14.302/12.801秒，达到本项15秒标准；迁移循环16.122秒、含保护审计总计19.032秒，单独报告，不计入队列时间。空缓存、新采集、标签/模板/样本更新或行情修订可能重新计算，本轮未测其15秒表现；两份真实CSV隔离修订已验证只重建变化源，但不代表新采集全库冷重建。实际证据见 `strategy-research-v2/handoff.md` 顶节。
9. 正式服务使用8780；保存、重试、撤销与训练的验收在完整隔离项目进行。旧 `/lab.html` 仍只兼容跳转，不恢复第三页面。此流程仅研究入场识别，不新增持仓、离场或收益规则。

## 每日审美首开性能验收（v2已部署并完成正式页面验证；新发布首开仍慢）

1. v2组合回归186项、8.473秒通过，见 `runtime/tests/aesthetic-open-opt-20261026/v2-regression-tests.log`。旧183项/8.386秒回归属于v1，不作为v2回归结果。
2. candidate-v2隔离旧catalog warm耗时1051.47秒，只是缓存准备。post-publication CUA首开queue响应880.2026秒、item请求365毫秒、首图ready 880.9758秒；queue相对优化前冻结baseline HTTP响应1178.568876秒约缩短25.32%。这不是15秒目标或全链路验收。回执、截图及阶段计时见 `runtime/tests/aesthetic-open-opt-20261026/fixture/runs/candidate-v2-ui/records/`。
3. 当前已测阶段为training_labels 250.60681秒（baseline 467.70967秒）、pool 517.92910秒（baseline 601.70116秒）、`_queue_input_fingerprint` 65.02084秒。各stage可能嵌套，不能简单相加。warm时间单独归档，不计入post-publication计时。
4. Candidate-v2隔离等价对账已通过：1635条训练标签、19305候选/378来源、100条队列及模型业务字段相同，仅排除5个精确时间戳/cache统计路径；378个candidate index共1,255,734条记录（含count=0）完全相同，header/payload/chunk校验及完整解码通过。证据为 `runtime/tests/aesthetic-open-opt-20261026/semantic-comparison-v2.json` 与 `candidate-index-comparison-v2.json`。
5. 正式8780已通过受保护迁移部署：仅安装378个candidate index及1个feature-cache-v4文件，共379项；预算403,270,375/536,870,912 bytes，逐文件回退凭据见 `runtime/tests/aesthetic-open-opt-20261026/seed-verified-math-cache/20261027-011101-756978/receipt.json`。31条既有queue、labels/imported_labels及catalog未变；完整model与before备份字节一致，26/27 model/template标识一致。最终保护/生命周期复核all_passed=true，9份算法/协议源码与v2快照逐字节相同；共享缓存407,446,041/536,870,912 bytes、task tmp为空、benchmark Python进程已退出，快照和回退备份均保留。证据：`runtime/tests/aesthetic-open-opt-20261026/deployment/final-protection-and-lifecycle.json`。
6. 正式date27 API队列100项、351.449133秒，首条item 0.176318208秒；普通入口浏览器已验证首图，0/100、模型`13d287c50781e09a`、CZCE.OI月线，console errors为空且未写标签。证据见 `runtime/tests/aesthetic-open-opt-20261026/deployment/README.md`。迁移后队列复用了数学缓存并重建来源缓存，不能替代独立新发布benchmark；独立post-publication首开约880秒（14分41秒），前三项优化不是秒开。v1首开与最初跨fixture/正式根误报回执均保留，后者按精确正式对备份复核后确认未发生model变化。实际模型分工：Astra High规划/最终复核、Luna High施工、Astra Extra High迁移复核。已在本机部署并完成正式页面验证，未同步GitHub；baseline HTTP仍为优化前冻结对照。

## 天勤清单编辑（2026-10-20）

1. 新增具体合约选择品种和年月，点旁边「保存」立即登记并启用。每行「删除」立即移出后续采集清单，历史行情保留。
2. 勾选变化使用底部「保存采集清单」；新增/删除保留其他尚未保存的勾选。仅更新清单，不立即采集。冲突或失败时保留输入，刷新核对后重试。
3. 当前标准见根需求，结果见当前交接顶节。

## 均线语义工具快捷键（2026-10-19）

1. 在入场均线研究按1选择趋势线笔、2选择S线笔、3选择回调结束点。按钮文字显示对应键位，主编辑区Esc清空草稿；退出工具使用鼠标按钮。
2. 输入备注或搜索、打开弹窗、加载保存或拖动绘图时，数字键不切换工具。K线研究按1开关入场/离场K线工具，不清除已画内容。
3. 标准见根需求顶节，实际验证与发布状态见 `strategy-research-v2/handoff.md` 顶节。

## K线标注初选方向（2026-10-19）

1. 入场K线研究按末根开收盘初选多空。离场单K阴线选多头、阳线选空头；离场组合按阴阳数量多数初选（阴多空、阳多多），平票保留。离场时点均取时间上最后一根K线。
2. 未手选方向时，重新选择K线会更新初选。下拉框或W/E手选后保留手选；已有样本及匹配复核采集不自动改方向。
3. 根需求顶节为标准，实际验证和发布状态见 `strategy-research-v2/handoff.md` 顶节。

## 首段趋势线初选方向（2026-10-19）

1. 新样本用「趋势线笔」完成第一段高亮，按时间先后的均线端点变化初选多头/空头；平坦或单点保留原值。提示中的初选可用方向下拉框或W/E修改。
2. 每个新草稿仅初选一次。先手动选方向会保留手选；已有样本和匹配复核采集不自动改方向。清空并新建草稿重新开始，撤销/删除高亮和清除框线不重新判断。
3. 标准见根需求顶节，验证结果与证据见 `strategy-research-v2/handoff.md` 顶节。没有修改保存格式或研究识别算法。

## 随机查看未标注行情（2026-10-17）

1. 载入所需合约和周期，点击图表上方“随机150根”。在当前已载入行情内选取连续未标注窗口；不足150根时按提示查看最长可用片段。成功跳转后价格轴自动适配新可见K线，先前手动调整的价格范围不再造成空白；跳转后仍可手动缩放或平移。
2. “显示已标注”关闭时仍排除所有策略的已保存标注。当前草稿也被排除；跳转保留草稿与正在编辑的样本。需要创建新样本时，先使用现有“取消编辑”或“另存新样本”流程，不把跳转当成新建。
3. 全部已标注或标注读取失败时保留当前位置。读取期间若开始绘图、切换样本或移动视窗，旧跳转会取消；操作结束后可再次点击。
4. 回归入口：`node research-ui/tests/test_random_unannotated.cjs`。真实页面与组件边界证据见 `runtime/tests/random-unannotated-20261017/`，价格轴空白修复证据见 `runtime/tests/random-price-fit-20261017/`；当前标准见根需求，结果见 `strategy-research-v2/handoff.md` 顶节。

## 冻结行情共享压缩存储（2026-10-14，正式转换完成）

1. 当前标准、范围和状态见根 `行情标注研究界面_需求.md` 顶节；实际变更、验证和证据见 `strategy-research-v2/handoff.md` 顶节。对象位于 `strategy-research-v2/_objects/datasets/v1/sha256/`。旧 JSON 可读；Mac launcher 默认开启压缩新写，`RESEARCH_FROZEN_DATASET_COMPRESSION=0` 可显式覆盖。
2. 正式操作入口为 `research-ui/scripts/shared_frozen_storage.py` 的 `production-backup`、`production-apply --apply`、`production-enable-compression --apply`、`production-rollback --apply`。旧 `dry-run`、`convert --apply`、`export-expanded`、`compact-backup` 和 `restore` 保留在隔离路径保护下，不承担正式迁移。
3. 正式写入前，确认8780无监听、没有研究 server 进程、没有 queued/running scan；通过正式 Store 同一 `strategy-research-v2/.store.lock` 获取排他权。本CLI当前将生产迁移目录固定为 `runtime/migration/20261014-shared-frozen-production/`，不接受任意 migration ID。本次先用受支持命令在该路径生成备份，再核验完整 manifest 与独立 cold restore，然后执行正式 apply。`runtime`、`.git`、`.venv`、`market-data`、缓存及 `.store.lock` 不属于研究备份载荷。apply 还会在锁内核对源快照和备份，不一致即停。若未来要使用其他迁移目录，须先扩展并审查路径 guard、清单/恢复前置条件和对应数据清点验证，不可只改命令参数。
4. 仅转换策略目录下 `系统记录/datasets/*.json` 与 `系统记录/scans/*/datasets/*.json` 中符合条件的普通 JSON bars 数据。样本、修订、备注和其他非目标文件保持原内容。执行后逐条核验 stub、源字节、80个current/revision读取、96个正式dataset解码及匹配证据；不开始正式扫描或训练作为验收手段。
5. **本次正式迁移已完成，不要重复运行 backup/apply 到同一目录。**本轮证据与可恢复副本：`runtime/migration/20261014-shared-frozen-production/`，最终备份 `BACKUP-v4/project`、`MANIFEST-v4.json`、`RESTORE-CHECK-v4`、`APPLY-MANIFEST-v4.json`、`CONFIG-MANIFEST-v4.json`。本轮84/84转换成功、68个共享对象、80个样本及96个数据集读取通过；压缩配置默认已开启。run 新目录压缩冻结回归修复已加入（新目录先创建），最终30项相关测试通过；隔离 validator 对完整 scan+restart fixture 也通过。此前失败run、旧备份和日志均保留，不自动清理。
6. 以下为本次已经执行过的命令路径示例，CLI 只接受这一固定正式目录。备份、apply 和配置开启均已完成；不要重复运行这些写命令：

```sh
runtime/python/cpython-3.12.10-macos-aarch64-none/bin/python3.12 research-ui/scripts/shared_frozen_storage.py production-backup --project-root "$PWD" --migration-dir "$PWD/runtime/migration/20261014-shared-frozen-production"
runtime/python/cpython-3.12.10-macos-aarch64-none/bin/python3.12 research-ui/scripts/shared_frozen_storage.py production-apply --project-root "$PWD" --migration-dir "$PWD/runtime/migration/20261014-shared-frozen-production" --apply
runtime/python/cpython-3.12.10-macos-aarch64-none/bin/python3.12 research-ui/scripts/shared_frozen_storage.py production-enable-compression --project-root "$PWD" --migration-dir "$PWD/runtime/migration/20261014-shared-frozen-production" --apply
```

若后续需要新的正式迁移，先扩展和验证CLI固定路径 guard、备份及冷恢复契约、source/target清点口径；在这项工作完成前，不要传入其他目录或执行上述命令。

7. 如本轮转换需要回滚，先停止研究台并确认8780无监听、没有真实服务进程、没有 queued/running scans。只在验证当前正式 tree 与 backup 条件后，运行下面的确切命令；命令会拒绝与迁移记录不符的目标，恢复原 bytes 与启动器状态，并保留共享对象，不做 GC：

```sh
runtime/python/cpython-3.12.10-macos-aarch64-none/bin/python3.12 research-ui/scripts/shared_frozen_storage.py production-rollback --project-root "$PWD" --migration-dir "$PWD/runtime/migration/20261014-shared-frozen-production" --apply
```

8. 正式验收由 root 使用真实8780界面完成；迁移代理不启动或停止正式服务。证据索引在 `handoff/README.md`。此流程不启动行情采集、扫描、训练或 AES 队列，也不改写研究结论。

## Mac 天勤按需采集入口（2026-10-13）

1. 独立环境为 `runtime/venvs/collectors/`，Mac 依赖清单为 `runtime/requirements-collectors-mac.txt`。安装到采集环境，不升级研究环境；SOCKS 代理依赖随 Mac 清单安装。
2. 从项目根调用 `runtime/venvs/collectors/bin/python data-collection-route/tianqin/index_pipeline.py`。正常补采用 `--collect --symbols KQ.i@DCE.p --credentials-file <本机凭证路径>`；同一冻结批次中断后用 `--resume <批次绝对路径> --credentials-file <本机凭证路径>`。成功旧批次的 resume 不取得新的交易日行情，更新行情须新 collect。
3. 隔离试验保存在 `runtime/tests/mac-tq-20261013/`，不得直接覆盖正式目录。随后正式 15 品种批次 `20261013_114841_4b8282cd` 已完成 collect 与明确批次 postprocess，270 项发布及研究台读取通过。全清单正常入口使用 `--collect --publish --credentials-file <本机凭证路径>`，不传 symbols；采集已完成而后处理失败时，使用 `--postprocess-run <该批次绝对路径>` 离线恢复，不用裸 publish 自动选择运行目录。
4. 读取检查点核对 success、conflict_pending、failed 与新增/重叠计数；冲突通过现行修订流程留账本后才发布。不得为了让 resume 返回 0 将冲突状态改成成功，不启用退役实时提醒或自动交易。
5. 核对正式 120 原生、150 派生与旧版保护，再运行 `runtime/venvs/collectors/bin/python runtime/logs/mac-tq-full-20261013/verify_publication.py --expected-run <明确本轮run_id>`。脚本串行实读 8780 全部 270 项并输出同目录 publication-verification 汇总；后续复核应指定新的 `--output-dir` 保留本轮证据。UI 切换仅浏览日线、分钟及派生周期，不保存测试标注。

## 归一化均线首批离线复核（2026-10-13）

1. 核对主提示词 `research-ui/prompts/research_review.md` 与两策略的 `当前研究/候选规则.json`。三个独立模板见 `research-ui/examples/normalized-ma-baselines.json`；该聚合文件是模板资料，不直接整文件导入。
2. 执行项目解释器 `.venv/bin/python research-ui/scripts/normalized_ma_scan.py`。脚本读取当前有效样本并通过 snapshot_resolver 校验冻结输入；同合约/周期选择最完整快照，不合并 bars；每输入在查看命中数前固定末1000根合格完成柱区间，均线预热仍用完整历史。0007 只进行机器探索，不复制0006人工标签。
3. 首次回执为 `runtime/logs/normalized-ma-20261013-receipt.json`。已有回执时按真实run状态恢复；不得删回执重跑或覆盖相同rule_id/version的不同内容。输入或规则改变时需明确新版本及另行研究范围。
4. 打开研究台 `http://127.0.0.1:8780/`，选对应策略和“匹配复核”，刷新规则/扫描，选新 normalized-kink v1 扫描。分别评价形态与后续走势；未评价命中不作为负例，机器确认点不作为用户入场点。
5. 核对8柱整体范围、前7柱排列及MA5历史记忆、当前共同恢复。同色局部高亮和主辅图例须实际检查；检查隐藏线、历史规则切换与离开复核后的强调清理。程序测试不能替代可视验收。
6. 源与结果均在项目内保存，当前验证及阻塞看 `strategy-research-v2/handoff.md`。浏览器控制通道受阻时保留此项待验证，不以API成功宣称UI验收通过。

## 两类均线标注与已存查看（2026-10-13）

1. 在入场均线研究的当前样本页选择趋势背景高亮笔或回调结束判断高亮笔，沿需要关注的均线画片段。一个样本可含多根均线，片段用途可在右栏调整。
2. 用回调结束判断点标记一次主要判断，入场判断点另外标记。两类已分类片段只能使用主要判断柱及之前的资料；未确定判断点时可以保存待完善样本。
3. 保存后点击已存样本查看详情和冻结行情，标签页保持已存样本。需要修改时手动点当前样本，再保存修订或另存独立样本。
4. 旧片段显示未分类，只有明确判断后才手动分类。新保存不生成静态图，研究台以冻结数据和标注还原；历史图片不删除。
5. 实际结果与保护记录见 strategy-research-v2/handoff.md；运行及重启沿用 README-MAC.md。页面已有未存草稿时先保存，再刷新加载新代码。
