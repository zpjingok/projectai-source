# 2026-10-13 当前均线基准施工

本轮研究台已加载归一化特征与v8默认提示词；0006/0007新候选和正式离线扫描正在执行。当前结果、回执、保护验证与UI阻塞唯一记录见 [strategy-research-v2/handoff.md](strategy-research-v2/handoff.md)。运行步骤见 [WORKFLOW.md](WORKFLOW.md)。此项不改变行情采集权限与既有迁移边界。源码与研究记录已由 `029d70f` 推送至 `zpjingok/projectai-source` 的 `main`；新的冻结行情 JSON 仍留在本机。

---

# Mac 接手：天勤研究与源码开发

## 当前采集分工更新（2026-10-13）

用户已明确授权并完成 Mac 全 15 品种天勤直接增量采集与正式发布，不再必须经 Windows/GitHub 转移。当前行情批次为 `20261013_114841_4b8282cd`，120 原生及 150 派生发布成功，研究台 270 项逐行实读及图表抽查通过；旧版本与修订账本保留。标准见根《天勤指数采集_需求与验收.md》，结果见 `data-collection-route/tianqin/tq-handoff.md`，运行入口见 `WORKFLOW.md`。下方 Windows 负责采集、行情仓只读的描述属于 10 月 12 日迁移批次的历史分工，不限制本次已授权的本机采集。此次未上传 GitHub 或设自动任务。

本批次：`migration-tianqin-20261012-v1`。这是用户明确授权的三仓迁移，Mac 只研究天勤；Windows 后续负责采集和行情发布。请先阅读本文件、根 `AGENTS.md` 和 `research-ui/AGENTS.md`，再执行部署。发布完整性以 GitHub 上本批次的两份 Release 和本仓 manifest 为准；不要把原 Windows 路径当作 Mac 路径。

## 仓库和资料范围

| 仓库 | 作用 |
|---|---|
| `zpjingok/projectai-source`（私有） | 完整维护源码、天勤研究小文件；大型研究证据放同仓 Release |
| `zpjingok/market-data`（私有） | 天勤 catalog、禁用品种规则、数据文件 manifest；行情和来源证据放 Release |
| `zpjingok/strategy-research-workbench`（已有私有仓） | 便携生成分发；本次部署直接使用主仓，无需克隆便携仓 |

`strategy-research-v2/` 是主仓普通目录。`market-data/` 是独立仓，位于主仓下并被主仓忽略。不要创建第四个研究仓，不要放到便携版的 `storage/strategy-research-v2`。

本次保留 9 个策略。MT4 的 `STR-V2-0002/S-0003`、`STR-V2-0010/S-0004` 及对应修订、冻结行情、图片不随迁移；`STR-V2-0002` 的旧 MT4 扫描 `R-20261005T044702.671776Z-c10efc13` 也不随迁移。源端原件保留 Windows。研究副本保持天勤原始样本、人工备注、revision、冻结快照身份及编号保留策略；生成索引按天勤范围更新。范围变化不表示原策略结论已在天勤上重新验证。详情见 `migration/research-scope.md` 和 `migration/research-assets.json`。

## 首次部署

1. 核实 Git、GitHub CLI 和 Python 3.12。用用户自己的 GitHub 账号登录，确认能读两个私有仓；不得把令牌写入文件或对话。缺软件时先检查已有安装方法，不复制 Windows 虚拟环境，不安装 MT4 或在线采集 SDK。
2. 与用户确定 Mac 项目绝对路径，例如用户自己选择的工作目录。设置 `PROJECT_ROOT`；它必须是不存在的新路径。已存在且有内容时停止新克隆，先识别现有资料。
3. 从本批次 tag 克隆两个仓。以下代码要求用户先设置路径；本批次不会更新同名 tag。

```bash
set -euo pipefail
: "${PROJECT_ROOT:?设置用户选定的 Mac 项目绝对路径}"
case "$PROJECT_ROOT" in /*) ;; *) echo '需要绝对路径'; exit 2;; esac
[ ! -e "$PROJECT_ROOT" ] || { echo '目标已存在，先检查，不能覆盖'; exit 2; }
TAG=migration-tianqin-20261012-v1
git clone --branch "$TAG" https://github.com/zpjingok/projectai-source.git "$PROJECT_ROOT"
git clone --branch "$TAG" https://github.com/zpjingok/market-data.git "$PROJECT_ROOT/market-data"
test "$(git -C "$PROJECT_ROOT" rev-parse HEAD)" = "$(git -C "$PROJECT_ROOT" rev-parse "refs/tags/$TAG^{commit}")"
test "$(git -C "$PROJECT_ROOT/market-data" rev-parse HEAD)" = "$(git -C "$PROJECT_ROOT/market-data" rev-parse "refs/tags/$TAG^{commit}")"
STAGING="$PROJECT_ROOT/.migration-staging/$TAG"
[ ! -e "$STAGING" ] || { echo '该批下载目录已存在，先检查'; exit 2; }
mkdir -p "$STAGING/research" "$STAGING/market"
gh release download "$TAG" --repo zpjingok/projectai-source --pattern '*.zip' --dir "$STAGING/research"
gh release download "$TAG" --repo zpjingok/market-data --pattern '*.zip' --dir "$STAGING/market"
python3.12 "$PROJECT_ROOT/migration/restore_assets.py" --root "$PROJECT_ROOT" --manifest "$PROJECT_ROOT/migration/research-assets.json" --assets "$STAGING/research" --kind research
python3.12 "$PROJECT_ROOT/migration/restore_assets.py" --root "$PROJECT_ROOT/market-data" --manifest "$PROJECT_ROOT/market-data/manifest.json" --assets "$STAGING/market" --kind market
```

恢复工具先核验全部压缩包及所有成员，再安装缺失文件。Git 文件与附件互斥；已存在但摘要不同的文件不会覆盖。重跑时仍需使用原下载目录，不混入其他版本。压缩包中的研究路径从主仓根起算，行情 ZIP 成员包含 `market-data/` 前缀，`--kind market` 会严格去掉一次此前缀后写入行情仓根，勿手工重复套目录。中断后保留错误记录和已下载包，核对后可重跑恢复工具；不得直接执行整体目录替换。

4. 阅读 `README-MAC.md`，从项目根运行 `./start-research-ui-mac.sh`，或双击 `启动研究台.command`。两者选择项目内 CPython 3.12.10，复用 `.venv` 和依赖安装标记，不会每次启动都重新安装依赖；存储根指向 `strategy-research-v2/`，端口为8780。需要运行策略研究脚本时，再在该环境中安装 `requirements-research-extra.txt`；先检查 Pillow 等依赖是否已经存在。

## Mac 验收与接续

- 记录 Mac CPU 架构、操作系统、Python 版本、两个实际 Git commit 和本批次 tag；不要把 Windows 检查说成 Mac 检查。
- 研究台应只显示 Tianqin 数据来源，270 个数据集对应 15 个品种、18 个周期。用至少一个日线和一个分钟周期验证真实 bars，不以首页能打开为成功。
- 核对 9 个策略及迁移记录中的样本数量，打开保留样本，检查备注、均线标注、revision、冻结图表；打开一项旧扫描和已评价命中，确认反馈可读。保持软删除状态及已用编号不复用。
- 原始研究目录先只读；使用项目内隔离副本检查保存、重启和再读取。未完成真实资料验收之前，不运行新扫描、规则归纳或 `migrate_continuous.py --apply`。
- 隔离验收必须复制完整研究台代码和研究树到一个独立项目根，并从该根启动；只传另一个 `--storage-root` 不构成隔离，因为研究索引中的相对路径按项目根解析。
- 验收后在主仓切换到 `main`（确认其指向本批次已验收 commit）或用户明确的维护分支，再开始源码和研究写入；行情仓保持本批次只读版本。记录 Mac 接管时间。Windows 不再写研究。
- 研究从具体策略的 `研究进度.md` → `当前研究/开始研究.md` 接续。样本 JSON 是原始备注和 revision 的权威来源；人工已评价投影才进入下一轮递归，不把机器命中或形态吻合当作盈利证据。
- 默认研究提示词唯一源仍是 `research-ui/prompts/research_review.md`；策略中的生成副本不能独立维护通用要求。
- 项目文件会同步，Codex 聊天、账号、插件、浏览器草稿和 Windows 本机设置不会自动恢复。不要把整个 Windows Codex 配置目录复制到 Mac。

## 后续行情更新

Windows 后续只发布 `market-data` 的新批次；不把 Windows 的旧主仓或研究推回 Mac。当前 `restore_assets.py` 是首次安装与缺失文件恢复工具，拒绝覆盖不同文件。后续更新先准备新 commit 与配套附件、manifest，停研究台后只切换行情仓元数据与受管负载，核验后重启；不要直接 `git pull` 后让新 catalog 读取旧文件。研究样本使用冻结证据，旧样本身份和摘要应保持不变。

便携仓更新仍需遵守既有发布脚本和私人资料排除约定。`sync_release.ps1` 的 Mac 发布适配尚未完成，本次不宣称已解决；Mac 源码开发和研究可直接在主仓进行。

## 已知历史资料边界

历史天勤 checkpoint 中仍有指向 `market-data/catalog/contracts.json` 的来源记录，该文件在本次 Windows 源目录也已不存在。本批保留原 checkpoint，不补造或恢复混合来源的 contracts。270 条现行 catalog 的数据与 manifest 引用已验证；这不代表所有历史来源引用或在线采集环境完整。Mac 首次使用不需要该旧文件；后续审计历史采集链时必须标记此缺项。

## 2026-10-12 Mac 部署与接管结果

- 项目路径：`/Users/zpjing/Downloads/ProjectAI/S_Research`。macOS 27.0.1 arm64。主仓 `main`、tag `migration-tianqin-20261012-v1` 与远端 `origin/main` 指向同一已验收提交；市场仓停留在本批标签提交，不更新。接管时间：2026-10-12 21:53:20 Asia/Shanghai（8780 首次通过实际 API 验收并可用）。
- 当前用户目标内的 Python.org framework 安装路径无法运行；未用管理员权限，未替换 `/usr/bin/python3`。运行时改用 uv 管理的 Astral python-build-standalone CPython 3.12.10，系统 Python 3.9.6 保留。此为独立 CPython 构建分发，不是 Python.org framework 安装。
- 研究和行情 Release 分别6个、11个 ZIP；仓内恢复器最终 verify-only 分别核过322和7275个文件，没有覆盖不同内容。市场 catalog 有270个启用的 Tianqin 数据集、15个品种、18个周期；每项登记路径均存在。8780 的只读 API 验收：Tianqin 数据源、15合约、18周期、9策略；CFFEX.IM 日线1019根、30分钟8056根。
- 独立完整项目副本 `runtime/tests/mac-isolated-project/` 完成保存、实际停止与重启、重新打开检查；46份样本冻结行情及46张冻结图均可经 API 读取，累计147399根冻结行情；9策略46样本（34有效、12软删除）及71份当前修订文件对数核验通过。界面保存了显式的 Mac 隔离验收备注，仅存在隔离副本。旧扫描 `STR-V2-0006 / R-20261010T172029.112734Z-f12f3fc2` 显示2/2已评价反馈，并读到 IM 30m 冻结行情。
- 验收过程中发现仅设置不同存储根并不能避免 UI 相对路径写回正式研究目录。立即停止了初始两个测试服务；按本仓恢复器和 pre-UI 副本恢复所有确认改动，保留事件报告/截图，再用独立项目根重做完整 UI 验收。恢复完成时正式树849个文件与当时快照逐项一致。此后用户在正式界面自行运行了 `R-20261012T135905.941336Z-82734a36`；这是后续合法研究变更，不属于迁移恢复快照的一部分，本次性能施工未覆盖或恢复该运行资料。具体差异列表、恢复路径与早期证据归档于 `runtime/logs/original-write-incident/`。正式树性能验收期间只使用 catalog、bars、scan-date-bounds 等只读 GET，没有调用写研究状态的 API。
- 启动、版本、Git 指向、ZIP清单、恢复器输出、API 结果及树比较记录于 `runtime/logs/mac-environment-final.json`、`runtime/logs/research-restore-verify-final.json`、`runtime/logs/market-restore-verify-final.json`、`runtime/logs/mac-api-acceptance-final.json`；隔离 UI 截图为 `runtime/logs/mac-ui-reopened.png`、`runtime/logs/mac-ui-feedback.png`。完整验收文档为 `验收-Mac天勤迁移.md`。
- 范围限制：性能施工未启动新扫描、未做新规则归纳、未改写策略结论、未在线采集或接入 Wind/MT4 数据。用户在正式页面自行启动的扫描已完成并保留；不是本次性能验收触发。270个 catalog 文件引用与实际 bars 已验其中所需路径，但没有逐一对全部270数据文件的每根 bars 做质量/连续性审计；历史缺失来源记录仍按上文说明保留。

## 2026-10-12 行情加载性能跟进

- 观察到加载延迟时，正式服务正在处理用户已完成的一次扫描；此时 CPU/GIL 竞争与已连到 exec 输出管道的标准错误回溯输出会加重其他 GET 延迟。扫描完成后目录 inventory 冷/暖读取分别约0.097/0.041秒、依赖签名约0.074秒，空闲 catalog 约0.09秒；证据分别见 `runtime/logs/perf-sample-8780.txt` 与 `runtime/logs/perf-baseline-8780.json`。现有测量不支持把文件枚举本身认定为此前十几秒延迟的主因。
- 同一个冷行情会被 `/api/scan-date-bounds` 与 `/api/bars` 并发读取，两条路径会重复解析、质量检查、去重并计算均线。`research-ui/data_adapter.py` 对同一项目/品种/周期/来源键增加按键加载锁，完整依赖签名仍由原缓存逻辑计算，数据更新与删除仍会失效；其他键不共用此锁。`research-ui/server.py` 对客户端断连只抑制二次 `BrokenPipeError`/`ConnectionResetError` 回溯，不将断连误报为业务 500。单测确认同一冷键并发只读一次，且可变响应仍是互相隔离的防御性副本。
- 隐藏隔离 UI 在 `runtime/tests/mac-isolated-project/` 完成周期切换/日期范围加载实测：collect 模式切换至 IM 60m 后图表约589毫秒加载；之后进入 match 模式恢复历史 IM 30m 冻结行情，完整日期也已加载但没有单独计时。图表已显示、空态已隐藏；存储项目根和研究树均为独立副本。API 冷并发请求 bars/date-bounds 均200，5095根完整 bars 的范围结果一致，最慢约0.54秒（隔离）及0.79秒（正式8780重启后）。暖请求 bars 约0.137秒、范围约0.092秒。连接中途关闭大响应后隔离服务日志无新增回溯。证据见 `runtime/logs/perf-ui-loaded.png`、`runtime/logs/perf-ui-loaded-state.txt`、`runtime/logs/perf-concurrent-cold-8782.json`、`runtime/logs/perf-client-disconnect-8782.json` 和 `runtime/logs/perf-formal-api.json`。
- 当前正式8780已在2026-10-12 22:13左右重启至修复代码，PID 16493；日志重定向到 `runtime/logs/research-ui-server.log`，catalog GET 200/约0.09秒，正式冷并发 bars/date-bounds GET 均200。重启前只读检查30份扫描 manifest，无 queued/running 项且服务无已建立连接；最新的 `R-20261012T135905.941336Z-82734a36` 已完成，是用户操作形成的有效研究记录。没有重新加载用户浏览器或调用会写研究状态的 API。
- 性能修复限于同键冷加载去重及断连日志处理。扫描本身仍消耗 CPU/GIL，高 CPU 的长扫描期间仍可能增加其他请求延迟；尚未改成独立进程，也未实现日期专用轻量计算路径。此记录不是对任意全市场/全周期范围请求的延迟保证。

## 2026-10-12 当前样本区紧凑布局

用户反馈右侧当前样本表单下方留白过多、图表顶部工具占高。仅调整 `research-ui/static/styles.css`，不改 HTML 字段、保存逻辑或研究行为：当前样本字段不再用 `flex:1` 撑满整栏；保存区回到正常文档流，主保存按钮独占一行、另两个操作并排；样本备注初始高度约两行且仍可纵向拖动扩展；表单标签/控件间距适度缩小。行情标题区高度改为64px，周期按钮及均线工具条压缩了垂直留白，未隐藏或移除工具。

隔离 UI 在实际1280x720视口验证：保存区紧跟表单，间隔约5px；两个副按钮同排；右栏宽度收至340px时无横向溢出；既有4段人工均线备注仍完整，样本备注可纵向调整。未在1382x865视口测试，也未测量图表最终增加的像素高度。视觉证据：`runtime/logs/layout-compact-before.png`、`runtime/logs/layout-compact-after.png`、`runtime/logs/layout-compact-narrow.png`。正式浏览器有未保存的两段MA高亮草稿，本次没有刷新或保存；用户先保存该草稿再刷新页面后可看到新版式，服务无需重启。


## 样本保存性能跟进（2026-10-12）

优化方案的基准测试与投影对照使用完整隔离项目副本：遍历全部14个历史run与2,221条match及反馈，只读取已评价命中所需的3个dataset metadata；结果与旧完整算法逐字段完全一致。旧证据加载约22.809秒、新路径约2.909秒，投影阶段约1.372秒降至约0.003秒。性能工作早期的两个 profile 入口存在项目根解析错误，曾把 S-0008 测试PATCH和S-0009测试POST写入正式研究树；这是真实事故，不能描述为所有写入都在隔离副本。正式 S-0008 已从核实过的用户 r2 精确恢复，测试生成的 r3/S-0009 文件移入 `runtime/logs/save-original-write-incident/formal-profile-test-artifacts/` 留证，编号9保留不复用（下一个编号10）。恢复核查确认用户 r1/r2 修订、SVG、冻结数据与三份手写研究文件保持原值；7项受管投影从独立恢复副本重建，未复制研究版本归档。详见 `runtime/logs/save-original-write-incident/formal-repair-result.json`。

完整隔离副本中PATCH约3.765秒、POST copy约2.264秒；保存结果经过服务重启后回读，包含8040根冻结 bars、2段MA、SVG与revision。父代理随后在隔离 UI 验证了保存按钮 pending/禁用、服务端成功响应后提示完成并清空草稿，以及本地 upsert 更新列表；截图为 `runtime/logs/save-ui-local-upsert.png`。该次浏览器操作的精确端到端耗时未测量，API耗时不代表浏览器等待。正式研究树仅在早期错误 profile 阶段被写入，之后按事故记录精确修复并通过正式只读验收；最终正式 S-0008 为用户 r2（空测试备注），8个有效样本，冻结行情8040 bars。正式服务由父代理启动，监听 `127.0.0.1:8780`，最终健康检查见 `runtime/logs/mac-save-repair-acceptance.json`。前端保存反馈优化只有收到真实服务端成功响应后才提示完成；成功后用返回的样本/策略数据本地更新列表。扫描CPU/GIL竞争仍可能增加等待。


## Current complete research checkpoint

The complete research checkpoint published on 2026-10-14 is [`mac-shared-research-20261014-v1`](https://github.com/zpjingok/projectai-source/releases/tag/mac-shared-research-20261014-v1) on private source `main`. Its restore guide and exact file coverage are in `checkpoints/mac-shared-research-20261014-v1/README.md`. The full frozen research tree has 556 files: 329 Git files plus 227 files in one Release asset, `research-data-01.zip`. The graph audit covers 85 references and 69 objects. The research snapshot includes the frozen bars used by its saved materials; this release does not publish the separate market-data repository or its live 2026-10-13 update. For cold recovery, clone the tag, download the Release ZIP, run `migration/restore_assets.py`, then run `migration/verify_research_checkpoint.py` and `migration/verify_shared_checkpoint.py`. Do not combine this snapshot with files from an older checkpoint or restore over an existing research tree.

## 2026-10-13 本地静态研究图清理与研究台更新

用户要求删除正式 `strategy-research-v2/` 下全部历史 SVG；本机按97项路径清单移除（92,033,470 bytes），保留样本 JSON、revision、冻结 JSON 和历史图像元数据。已发布 GitHub Release/checkpoint 未修改；从旧 Release 冷恢复会恢复原 SVG。研究台默认 data-only 保存与 v7提示词已就绪。正式 8780 在提示词 v7 就绪后以 PID 48040 重启；catalog 与策略 GET 均返回 200；结果和局限见 [研究台施工交接](strategy-research-v2/handoff.md) 与验收记录。
