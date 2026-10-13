# Mac 天勤研究迁移验收

验收时间：2026-10-12 21:53（Asia/Shanghai）  
接管时间：2026-10-12 21:53:20（Asia/Shanghai；正式8780服务通过只读 API 检查）  
目标目录：`/Users/zpjing/Downloads/ProjectAI/S_Research`

## 版本与环境

- macOS 27.0.1，arm64。项目使用 CPython 3.12.10；`/usr/bin/python3` 仍为 3.9.6。项目运行时由 Astral uv 安装的 python-build-standalone 提供，属于独立 CPython 构建，不是 Python.org framework 安装。Python.org 当前用户安装尝试不可运行，未用管理员权限，安装包和本机安装状态未擅自删除。
- 主仓已切至 `main`；`main`、`origin/main`、tag `migration-tianqin-20261012-v1` 指向同一提交 `5457b6af1c9f3d4ef75b2966da3028caa2a9280e`。市场仓保持该 tag 对应的独立提交 `ec5cdb678a4d163cdb9a33a84b6ab5b77ecb2cc0`，不跟随主仓更新。
- 两个私有仓的 Release 附件已下载至项目 staging：研究6个ZIP，市场11个ZIP。仓内恢复器全量验证通过，研究322个受管文件、市场7275个受管文件均与 manifest 一致；最终 `verify-only` 未覆盖现有文件。附件名记录在 `runtime/logs/mac-environment-final.json`。

## 行情与研究资料

- `market-data/catalog/tianqin-index.json` 有270项启用的 Tianqin 数据集，涵盖15个品种和18个周期；270项的登记文件路径均存在。8780 的 `/api/catalog` 返回 HTTP 200，15个合约和18个周期，来源只列 Tianqin。
- 正式服务只读 API 实际读取 `tianqin:KQ.i@CFFEX.IM`：日线1019根、30分钟8056根。bars 保留数据源的 `time_basis` 与 `source_time`，本记录不重新解释行情时间口径。
- 逐盘点九个策略目录，共46个样本，其中34个有效、12个软删除；保留策略的样本修订文件共71份。旧备注、均线标注、扫描和冻结资料仍在。8780 的只读策略目录 API 返回9个策略。
- 完整隔离项目副本的 API 检查覆盖46个样本：46份冻结行情均成功读取且非空，共147399根 bars；46张冻结图均成功返回 SVG。证据在 `runtime/logs/mac-isolated-api-acceptance.json`。

## 界面保存与重启

- 在 `runtime/tests/mac-isolated-project/` 建立完整独立项目根，复制研究台源码与策略树，市场数据通过链接复用，测试流程仅读取行情。8781 从该项目根启动。样本 STR-V2-0003/S-0002 保存验收备注，实际停止服务，重新启动为新进程，再次打开界面确认备注持久化，既有 MA3/5/10/20 标注和历史内容仍可见。截图：`runtime/logs/mac-ui-reopened.png`。
- 旧扫描验收选择 STR-V2-0006 的 `R-20261010T172029.112734Z-f12f3fc2`。页面显示2条已评价反馈并能读取用户的形态说明；冻结 CFFEX.IM 30m 行情显示8056根。截图及页面状态：`runtime/logs/mac-ui-feedback.png`、`runtime/logs/mac-ui-feedback-state.txt`。
- 纠正隔离路径后的保存和重开操作仅写入独立项目副本。此隔离边界经实际文件核验：主项目内的真实研究树与恢复后的完整快照849/849文件一致，无缺失、额外或内容变化。

## 原件保护事件记录

第一轮 UI 测试只更换了 `--storage-root`，没有更换应用项目根。实际运行发现相对路径仍以主项目根解析，UI 测试对正式研究目录产生了14处差异（12处修改、2个新文件）。发现后立即停止两个测试服务；保留差异报告和可保留的事件材料；从恢复前副本及受管 Git/Release 文件恢复确认改动，移除并归档仅由测试新建的修订和快照。未使用 `git reset`。重新逐项比较849个研究树文件，结果全部吻合；并用恢复器 `verify-only` 重新确认322项研究资产。

该事件不影响最终验收的隔离副本；最终保存、重启、重开验证均在独立完整项目根完成。事件报告、恢复清单和首轮截图归档在 `runtime/logs/original-write-incident/`；旧环境快照移出正式验收记录，避免与最终849文件结果混淆。

## 服务与启动

- 正式服务已启动于 `http://127.0.0.1:8780/`，进程 PID 12125。可从项目根执行 `./start-research-ui-mac.sh`，或双击 `启动研究台.command` 重开。启动脚本使用项目内 Python 与已有 `.venv` 安装标记。
- 迁移UI验收完成后，正式树上起初只做 `/api/catalog`、`/api/strategies`、`/api/bars` 的只读 GET。之后用户在正式界面自行运行 `R-20261012T135905.941336Z-82734a36`，现已完成；本次性能修复未触发新扫描、没有恢复或覆盖该合法新运行资料。后续性能API只读请求包括 `/api/catalog`、`/api/bars`、`/api/scan-date-bounds`。没有在正式树调用研究合同 GET、保存样本或操作旧扫描。UI修改、保存、重启、重新打开和旧扫描反馈验收均在独立隔离项目根完成。
- 关键日志：`runtime/logs/mac-environment-final.json`、`runtime/logs/mac-api-acceptance-final.json`、`runtime/logs/research-restore-verify-final.json`、`runtime/logs/market-restore-verify-final.json`、`runtime/logs/research-original-restored-before.json`。

## 验收边界

- 本次部署与性能施工未启动新扫描、未归纳或改写研究结论、未在线采集，也未接入 Wind 或 MT4 行情。用户自行从正式界面启动的运行 `R-20261012T135905.941336Z-82734a36` 已完成并保留；该运行不是本次验收的测试扫描。Tianqin 采集器源码保留，但采集依赖和账号凭据未安装/补齐。
- 本次核验了270个 catalog 条目的路径存在性，并通过真实日线、分钟数据和46份冻结行情检查 bars。没有对全部270个数据集逐条扫描并审核每一根 bar 的质量、连续性或交易时段。
- 隔离界面操作在副本里保留验收备注，正式研究资料没有该 Mac 验收备注。正式研究目录原样启动可用，继续研究时应按既有策略入口和用户既有流程进行。

## 2026-10-12 行情加载性能复验

- 延迟期间正式进程正在处理用户自行启动且现已完成的扫描。扫描完成后空闲实测依赖路径枚举0.009秒、签名合计0.074秒、inventory冷0.097秒/暖0.041秒；这些读数不支持将文件系统枚举视为十几秒延迟的根因。先前连接到exec管道的服务错误输出在浏览器断连时产生重复 BrokenPipe traceback，可能造成输出背压；已把正式服务标准输出/错误重定向至项目日志。
- 冷缓存下，浏览器同时请求图表 bars 与完整日期边界时，会针对同一来源重复执行解析、校验、去重和均线计算。现在对相同项目、品种、周期、来源加按键 single-flight 锁；完整依赖签名继续参与缓存失效，不同键仍可并行。GET 客户端断连异常会直接结束请求处理，不再尝试发送第二个500响应。
- 回归测试：独立合成行情的双线程冷读只触发一次底层文件读取，两个返回对象及 bars 列表仍相互独立。相关数据适配器、日期边界与 bars 缓存测试已通过。
- 隔离浏览器 collect 模式切到 IM 60m 后图表约589毫秒加载；之后在 match 模式恢复历史 IM 30m 冻结行情并显示完整日期，日期读取没有单独计时。截图及页面状态见 `runtime/logs/perf-ui-loaded.png`、`runtime/logs/perf-ui-loaded-state.txt`。另在隔离服务同目标冷并发测试得到 bars/date-bounds HTTP200、5095根完整bars、约0.54秒；暖请求分别约0.137/0.092秒，边界与图表数据时间范围一致。正式8780修复后冷并发同样HTTP200，5095根完整bars，约0.74/0.79秒；catalog约0.09秒。隔离服务大响应客户端中途断连后日志仍0字节，没有二次回溯。证据见 `runtime/logs/perf-concurrent-cold-8782.json`、`runtime/logs/perf-client-disconnect-8782.json`、`runtime/logs/perf-formal-api.json`。
- 正式服务PID 16493使用最新代码运行于 `127.0.0.1:8780`，日志写入 `runtime/logs/research-ui-server.log`。重启前逐一扫描30个run manifest，均无 queued/running 状态；正式服务没有活动TCP连接。未重新加载或控制用户浏览器页面。
- 限制：单键并发重复计算已消除；策略匹配扫描仍在服务进程内使用CPU并受Python GIL影响，扫描高负载时其他请求仍可能延迟。本轮未改成多进程，也未实现独立的日期边界轻量算法；不能把此次测试延迟推广为所有数据规模、所有负载下的保证。

## 2026-10-12 当前样本区紧凑布局

用户反馈右侧当前样本表单下方留白过多、图表顶部工具占高。仅调整 `research-ui/static/styles.css`，不改 HTML 字段、保存逻辑或研究行为：当前样本字段不再用 `flex:1` 撑满整栏；保存区回到正常文档流，主保存按钮独占一行、另两个操作并排；样本备注初始高度约两行且仍可纵向拖动扩展；表单标签/控件间距适度缩小。行情标题区高度改为64px，周期按钮及均线工具条压缩了垂直留白，未隐藏或移除工具。

隔离 UI 在实际1280x720视口验证：保存区紧跟表单，间隔约5px；两个副按钮同排；右栏宽度收至340px时无横向溢出；既有4段人工均线备注仍完整，样本备注可纵向调整。未在1382x865视口测试，也未测量图表最终增加的像素高度。视觉证据：`runtime/logs/layout-compact-before.png`、`runtime/logs/layout-compact-after.png`、`runtime/logs/layout-compact-narrow.png`。正式浏览器有未保存的两段MA高亮草稿，本次没有刷新或保存；用户先保存该草稿再刷新页面后可看到新版式，服务无需重启。


## 2026-10-12 样本保存性能复验

- 在完整隔离项目副本 `runtime/tests/mac-save-perf-project/` 中复用 STR-V2-0006 全部14个历史 run（2,221 matches，14 reviewed、2,207未评价）进行投影对照。旧生成与优化后生成结果逐字段 exact deep equal；旧路径读取冻结证据约22.809秒、投影1.372秒，优化路径读取约2.909秒、投影约0.003秒，已读数据集metadata文件3个。证据：`runtime/logs/save-performance-final.json` 与 `runtime/tests/mac-save-perf-project/runtime/logs/save-profile-projection-equivalence.json`。
- 完整隔离项目中的真实PATCH、POST copy请求分别约3.765秒、2.264秒；重启服务再读回时，样本含完整8040根冻结bars、2段MA和SVG快照。早期错误 profile 入口曾将PATCH测试写入正式S-0008并新增测试S-0009；详情与修复留证见 `runtime/logs/save-original-write-incident/`。正式S-0008已恢复到用户r2，S-0009及测试修订移入事故证据目录，编号9不复用；最终正式只读验收记录在 `runtime/logs/mac-save-repair-acceptance.json`。API耗时不等于浏览器端到端等待。
- 保存请求现在先显示pending并禁用按钮；收到服务端成功响应后才提示完成、清空草稿并恢复按钮。前端按响应本地更新样本/策略列表，避免再等待整策略重载。父代理已在隔离UI验证该流程并保存截图 `runtime/logs/save-ui-local-upsert.png`；UI精确端到端耗时未测量。revision冲突校验、冻结快照、SVG及修订持久化语义未变。
- 定向 Python 测试19项和前端 Node 测试通过。性能任务早期错误profile造成的正式研究写入已按已核实的用户r2修复，并保留事故现场与修复记录；不应将其表述为正式树从未被写入。高CPU扫描期间服务请求仍可能受CPU/GIL影响，正式用户保存的端到端延迟尚未测量。


## 2026-10-12 完整研究检查点同步

- 当前源码主仓指向新私有检查点 `mac-research-sync-20261012-v1`；原 `migration-tianqin-20261012-v1` tag/Release 未修改。行情仓仍使用固定 `migration-tianqin-20261012-v1`。
- 检查点 manifest 分列 527 个 Git 文件和 333 个 Release 文件，合计覆盖研究树860个文件；六个ZIP逐成员与冻结副本匹配。恢复说明位于 `checkpoints/mac-research-sync-20261012-v1/README.md`，完整树比较工具为 `migration/verify_research_checkpoint.py`。冷恢复以新source tag checkout和整套Release为单位，不做跨版本增量叠加。
- 活跃S-0008保留核实过的用户r2；profile测试r3/S-0009仅在本机事故证据归档，编号9已预留；用户最新已完成运行在检查点中。恢复验证不启动扫描。

## 2026-10-13 data-only 与旧图清理

- 全套隔离 Python unittest：225 passed、11 skipped（236 total）；前端 Node 回归通过。显式缺图 `img.onerror` 用 Node DOM mock 验证：图像隐藏、中性提示显示、研究台查看/编辑入口保持可用。默认提示词单一来源生成测试2项通过；v7同步至9份此前逐行等同旧源的生成副本。
- 正式研究目录精确删除97个SVG，共92,033,470 bytes；复核本地正式树SVG为0。未更改样本/修订/冻结JSON和历史图像元数据；没有改写GitHub Release/checkpoint。
- 8783隔离 fixture 的旧图API在删除SVG后返回404，冻结数据接口返回200；父代理已只读查看默认 data-only 与原有SVG界面。缺图弹窗最终视觉状态受浏览器控制通道阻塞，未做截图验收。正式8780在提示词v7就绪后重启为PID 48040；catalog与策略GET均200（3.744s/0.885s）；正式页面未刷新、未写入样本。
- 证据：[本轮日志](runtime/logs/data-only-20261013-validation.md)、[SVG路径与字节清单](runtime/logs/formal-svg-removal-20261013.txt)、[v5生成副本备份](runtime/logs/data-only-prompt-v5-backup/)。未来重复数据存储架构另待评估，本轮未实施。
