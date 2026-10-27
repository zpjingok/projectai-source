# 本项目运行流程入口

顶部策略从左到右使用Command+1至4切换，仅可见入口有效；缺项不切换。Command+Z等同撤销高亮；输入时保留文字行为。离场单阴K选多头、单阳K选空头，组合按阴阳多数，平票保持；离场时点取时间上最后一根。

Mac 正式研究台启动及隔离运行规则统一见 [README-MAC.md](README-MAC.md)。需求与交接文档索引见 [handoff/README.md](handoff/README.md)。

## 入场识别研究：精修与冻结实验（2026-10-23）

1. 打开每日审美复核 `/aesthetic.html`，正常进行原来的符合/不符合评价。需要纠正解释时，选一个均线搭配，再从当前候选打开研究台精修；页面使用同一冻结行情，保留原队列日期、批次和位置。
2. 精修页可用趋势线笔、S线笔、回调结束点和K线单根/组合框。形态符合、解释符合、时点分别选择，不要求填写文字；未判断的轴保持空白。切换MA组合会切换独立解释及其草稿，不会复制其他组合的标签。
3. 点击精修保存并返回，回到原候选。精修反馈追加到独立记录，不自动变为正式样本，也不替代每日复核的原like/dislike按钮。失败时保留草稿；版本冲突先读取已存版本再判断，不重复覆盖。
4. 打开 `/lab.html`，选择「候选解释盲评」或「完整区间漏识别」，选择冻结区间或从精修页带入的候选来源。选择现行候选生成器、四种均线组合、简单基准和K模板比较组，设置本次复核预算后冻结。
5. 候选盲评隐藏来源及预测，逐条评价图形和时点。盲评时解释标签留空；机器解释的评价在精修页进行。预算只覆盖候选并集的一部分时，完成本批不代表已检查全部候选，完整覆盖/召回指标保持未知。
6. 完整区间检查先由人工在图中按多/空方向标出目标，检查完全部区间后勾选确认，再保存和揭示。未检查完整区间不能提交完整覆盖。结果显示各组命中、未匹配人工点和时点差；未对全部机器额外命中作人工判断时，不计算误报精确率。
7. 揭示后查看均线、K模板、两者交集的冻结对照及报告。K模板来自已有手工K框，只比较图形相似性。对照实验是探索比较；本版没有自动把精修纠正加入旧31维打分器训练，也不把形态分解释为胜率或仓位。
8. 当前计算上限：全历史前缀最多100,000根；K模板目标区间最多2,500根；完整区间图最多25,000根。超过上限明确报错，不静默截断。完整前缀过长时，仅缩短区间起点不能消除前缀负载，需另选数据覆盖范围更短的来源。
9. 正式服务仍使用8780；所有软件验收写入在完整隔离的8794副本。软件行为、真实识别效果、未来交易验证分开记账。当前证据和已知限制见 `strategy-research-v2/handoff.md` 顶节。

## 天勤清单编辑（2026-10-20）

1. 新增具体合约选择品种和年月，点旁边「保存」立即登记并启用。每行「删除」立即移出后续采集清单，历史行情保留。
2. 勾选变化使用底部「保存采集清单」；新增/删除保留其他尚未保存的勾选。仅更新清单，不立即采集。冲突或失败时保留输入，刷新核对后重试。
3. 当前标准见根需求，结果见当前交接顶节。

## 均线语义工具快捷键（2026-10-19）

1. 在入场均线研究按1选择趋势线笔、2选择S线笔、3选择回调结束点。按钮文字显示对应键位，主编辑区Esc清空草稿；退出工具使用鼠标按钮。
2. 输入备注或搜索、打开弹窗、加载保存或拖动绘图时，数字键不切换工具。K线研究按1开关入场/离场K线工具，不清除已画内容。
3. 标准见根需求顶节，实际验证与发布状态见 `strategy-research-v2/handoff.md` 顶节。

## K线标注初选方向（2026-10-19）

1. 入场或离场K线研究中点击单K，或拖选组合；标注完成后按时间上最后一根K线的开收盘初选多空，十字线保留原方向。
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
