# 本项目运行流程入口

Mac 正式研究台启动及隔离运行规则统一见 [README-MAC.md](README-MAC.md)。需求与交接文档索引见 [handoff/README.md](handoff/README.md)。

## 冻结行情共享压缩存储（2026-10-14，隔离验收完成、正式未应用）

1. 格式、业务边界、完成标准和状态见根 `行情标注研究界面_需求.md` 顶节；实现与证据见 `strategy-research-v2/handoff.md` 顶节。旧 JSON 继续兼容，新写压缩必须显式设置 `RESEARCH_FROZEN_DATASET_COMPRESSION=1`。
2. CLI 位于 `research-ui/scripts/shared_frozen_storage.py`，支持 `dry-run`、`convert --apply`、`export-expanded`、`compact-backup` 和 `restore`。当前路径守卫只允许写入项目 `runtime/tests/shared-storage-20261013/` 下的隔离副本；路径也必须在同一运行工作区中。CLI 不是正式迁移入口，本轮没有授权或执行正式转换。
3. 隔离验收证据树为 `runtime/tests/shared-storage-20261013/source-before-v2/project`、`converted-v3/project`、`expanded-v3/project`、`compact-v3/tree`、`cold-restore-v3/project`。较早试验产物保留，不能覆盖；当前CLI只允许在指定的runtime测试根下写隔离副本。完整结果和限制见 handoff。
4. 目前没有生产迁移命令入口。压缩写入需要显式开启环境变量，且本次Store自定义root保护会阻止只替换存储目录的混合配置；正式应用需要单独审阅完整项目隔离与恢复路径。验收节省数据仅适用于fixture，不表示生产空间已经减少。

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
