# 天勤指数八周期交接

## 2026-10-13 Mac 全清单正式增量采集与发布完成

- 用户明确授权 Mac 采集全部 15 个现役品种，以最新合格天勤快照处理历史数值修订，保留旧版本、原始证据和修订账本，发布后检查研究台。规划实际 `gpt-6-astra / high`，采集/发布和验证执行实际 `gpt-6-luna / high`；主代理独立复核增量与 UI。采集运行环境保持 Mac arm64、Python 3.12.10、TqSdk 3.10.2；凭证由程序读取本机指定文件，输出丢弃，不记录秘密。
- 正式批次 `20261013_114841_4b8282cd` 于上海时间 11:48:41 开始，11:51:18 完成采集。120/120 原生任务 success，全部 old_count > 0，均接续 `20261010_104757_d0a39502_resolution` 基线；新增 9,629 行、供应商窗口重叠 766,054 行，按品种/周期分别计数。原始 serial、日历、元数据、合并行情和检查点保存在 `market-data/raw/tianqin/index/20261013_114841_4b8282cd/`。
- 本轮历史数值修订为 0；独立逐键比较确认全部旧时间键保留，旧 OHLC、量/持仓、serial 身份和 known_time 不变。因此本轮直接发布 source run，没有伪造空修订子批次或空账本。之前 11:38 隔离试验的 P 5m 差异仍保留在隔离证据，本轮供应商值与旧版一致，不能混用两批快照的数值。
- 对明确运行目录执行 offline postprocess；原生发布 120、派生聚合与发布 150、inventory 刷新全部成功，catalog 共 270 项、933,136 行，每个品种 18 周期。全部原生版本为本 run；派生父版本一致，stale=0、缺失路径=0。15 品种日线均至 2026-10-12；分钟尾点按该次快照和完成边界记录，不发布当日未完成日线。
- 发布前备份 catalog 和生成后的 inventory。根 inventory 在初始检查时不存在，本轮先生成再备份，不冒称已有旧 inventory。旧 catalog 引用版本、旧 raw JSON/CSV 等共 2,486 个文件/约 2.64 GB，发布后复核缺失=0、变更=0；10 份既有修订账本文件包括在保护基线。本轮开始后创建的 source 文件曾误纳入基线扩展，已按明确 run_id 排除并保留校正记录，仅对真实既有材料作保护结论。
- 2026-10-13 11:57:21 完成正式 8780 全量 HTTP 核对：15 合约×18 周期=270/270，933,136 条 bars 与发布 CSV 的时间、精确 timestamp_ns、OHLC、成交量、持仓量、known_time、完整标志逐行一致，唯一且递增，OHLC 有效，0 异常数据集；120 原生 manifest/job 与本 run 关联，150 派生父版本与 API stale 检查通过。没有重启正式服务；数据依赖签名正确使新目录生效。
- 独立隐藏检查页实测 IM 日线 1,020 根（截至 10 月 12 日）、P 1m 11,345 根（截至 10 月 13 日 11:29）、P 3m 3,781 根（截至 11:27），K 线及均线正常绘制。检查页已关闭，没有保存标注或启动策略扫描。截图：`runtime/logs/mac-tq-full-20261013/ui-im-daily.jpg`、`ui-p-1m.jpg`、`ui-p-3m.jpg`，派生页面文字状态另有 `ui-p-3m-state.txt`。
- 证据入口：`runtime/logs/mac-tq-full-20261013/final-safe-summary.json`、`independent-increment-verification.json`、`publication-verification-summary.json`、`publication-verification-datasets.json`、`postpublish-baseline-check.json` 与 `safe-baseline/`。完整 HTTP 验证器为同目录 `verify_publication.py`，使用明确 `--expected-run`，不把旧版本读取成功算作新批次成功。
- 本轮正式采集、最新值核对、旧版保护、发布和研究台读取要求全部完成。历史会话审核保持 review_required，仅供研究；未做全历史交易时段独立认证或策略/实盘验收。未修改研究样本、冻结快照或策略；未提交/推送 GitHub，未启用定时或实时提醒。下一轮新行情用新 collect；同轮异常使用明确 resume/postprocess-run，不重发旧 Windows 批次或用裸 publish 自动选目录。

## 2026-10-13 Mac 直接增量与断点试验结果

- 本次用户授权试验，规划实际调度 `gpt-6-astra / high`，执行实际调度 `gpt-6-luna / high`，主代理独立核验；没有切换全局模型配置。独立采集环境为 Mac arm64 / Python 3.12.10 / TqSdk 3.10.2。
- 首次连接在 WebSocket SOCKS 代理路径抛出 ImportError，未进入任务。安全堆栈定位后在采集环境补 `python-socks[asyncio]==3.1.1`，不修改系统代理；依赖登记 `runtime/requirements-collectors-mac.txt`。失败批次保留，仅记录异常类型，不保存认证响应。
- 隔离项目 `runtime/tests/mac-tq-20261013/` 使用独立复制的源码、正式 catalog、棕榈油 8 个原生 CSV 与父 checkpoint。批次 `20261013_113737_67a69342` 基于正式 `20261010_104757_d0a39502_resolution` 版本，8 周期实采，7 success / 1 conflict_pending / 0 failed。成功周期共追加 549 行；8 周期重叠共 57,673 行，不代表独立市场样本数。
- 1m 首任务保存后通过测试 wrapper 受控退出，随后独立进程恢复其余任务。1m 从 10,865 根追加 480 根至 11,345 根，末根 2026-10-13 11:29（上海）；恢复前后 CSV 字节及 attempts=1 不变。再次 resume 时任务账本不变，新的 K 线请求 guard 未触发。该测试是人为注入中断，未模拟断电或所有网络故障。
- 5m 一根历史柱（2026-08-12 09:45 上海）最低价由 9617 变成 9618，因此按现行规则隔离，不伪报成功。原批次整体 partial_failure / exit 1 是质量门结果；本轮未运行修订 resolver 或发布。7 个成功 CSV 经独立行数、时间键唯一性、OHLC/serial 校验，接缝风险标志均为 false；这不等于独立完成全部历史交易时段审计。
- 正式 catalog、P 的 8 个 curated CSV 和父 checkpoint 共 10 个输入逐文件比对保持一致。没有运行正式采集或发布、没有更新研究台行情或研究样本。用户指定凭证文件保留，权限 0600、Git 忽略命中，程序仅报告格式合法；任务异常文本改为只存异常类型。
- 证据：`runtime/logs/mac-tq-20261013/final-safe-summary.json`、`independent-verification.json`、`environment.json`、`constructor-trace.json`；断点与幂等详情在隔离根 `resume-summary.json`、`idempotency-summary.json`。17 项凭证、存储和离线断点测试通过。
- 范围限制及下一步：未执行第二个新 collect 批次、全 15 品种补采、派生/正式发布或新行情 UI 验收。正式部署须继续处理修订并核对发布与研究台读取；Windows 原始路径历史证据仍保留，现采集基线使用 curated fallback，未覆盖历史 checkpoint。GitHub 未提交、未推送。

## 2026-10-12 独立范围清单迁移

在 Wind 合约目录退役前，按当时 resolver 输出冻结并核对现役基线；此后天勤采集计划和参考快照统一读取本目录 `index_scope.json`，不再读取 Wind 合约目录或来源字段。基线为以下15个品种：`KQ.i@CFFEX.IM`、`KQ.i@CZCE.OI`、`KQ.i@CZCE.SA`、`KQ.i@CZCE.SH`、`KQ.i@DCE.jm`、`KQ.i@DCE.lh`、`KQ.i@DCE.p`、`KQ.i@GFEX.lc`、`KQ.i@INE.sc`、`KQ.i@SHFE.ao`、`KQ.i@SHFE.br`、`KQ.i@SHFE.ni`、`KQ.i@SHFE.ru`、`KQ.i@SHFE.sp`、`SSE.000852`。对应8个原生周期为1m、5m、15m、30m、60m、120m、240m、1d，共120个原生任务，每项请求长度8000。品种代码大小写按原 resolver 结果保留；`SSE.000852`继续标记为`market_index`，持仓量语义为`not_applicable`。该记录是范围配置迁移证据，不代表本次执行了行情采集或发布；以下日期条目保留为历史交接。

## 2026-09-29 新一轮补采：仅raw，尚未发布

run=`20260929_005442_cade430b`，112原生任务均取得供应商证据：97成功、15项新冲突隔离（同上次15项/20根位置，当前值全匹配最早父版）、0其他失败。暂时文件权限失败已在同一批次恢复。97项新增5705行，质量脚本`outputs/tianqin-backfill-20260929/prepublish_audit.py`无issues。未聚合、未发布、未刷新研究台；待本次修订决定后建立有ledger的新版本。不得把旧15项批准自动套用到本次回退。根目录`handoff/2026-09-29_天勤指数补采_*.md`为阶段交接。

## 2026-09-25 SSE.000852最终完成

已永久加入scope，默认14品种/112原生任务。局部8项run`20260925_182814_8bdc32a5`成功：45,020原生+5,079派生行，共18周期，当前总目录252项。主代理文件/HTTP逐行核对全通过，旧234目录entry+881文件未变，重复后处理不新增行情版本或重复键。独立测试天勤112/112、研究台63/63、inventory8/8；浏览器日线1085与3分钟2666绘制通过。证据位于项目`outputs/tianqin-sse-000852-20260925/`，以`delivery.md`、`verification.json`、`test-results.json`、`repeat-verification.json`为最终记录。本批无需重采；以后继续使用正常采集入口。SSE现货与Wind000852及IM期货指数隔离、OI不适用、历史session review保留，旧15项修订证据不动。未创建定时或实时任务。

## 2026-09-25 新增SSE.000852执行交接（施工阶段历史）

- 用户已明确要求永久加入`SSE.000852`中证1000现货指数，`series_kind=market_index`；原13个`KQ.i@`期货加权指数继续保留。该代码是唯一明确的股票指数范围，不据此扩大到其他股票指数。过去“只采加权指数”的文字作为当时有效的历史约束保留，当前需求已明确扩展。
- 真实天勤SDK探针成功读取`SSE.000852`，供应商类型`INDEX`，时段09:30–11:30、13:00–15:00且无夜盘。证据：`outputs/tianqin-sse-000852-20260925/probe.json`。这不是历史K线采集证据。
- `outputs/tianqin-sse-000852-20260925/calendar-verification.json`记录2026年365个日历日期逐一比较结果：与上交所2025-12-22全年休市通知的预期完全匹配，`all_match=true`、无mismatch。上交所2026-09-17中秋/国庆通知再次确认9月25–27休市、9月28开市，所以9月24日尾点在日历上正确。该检查限于2026日期标签，不代表历史时段模板完成独立认证；review flag保留。
- 本轮新批次只含该代码8个原生周期，每项请求最近8000个serial槽位；目标另生成10个派生周期。清单完整范围为14×8=112原生项、14×18=252数据集。当前已发布目录仍是13品种234项，本轮尚未采集并发布。
- SSE现货、Wind`000852.SH`、`KQ.i@CFFEX.IM`必须来源隔离。保留逐条重叠/边界/冲突审计；此前15项供应商修订授权只限对应批次。不开启定时任务、实时订阅、交易或通知。
- 待主代理回报真实采集行数、周期覆盖、历史边界/日历审计、派生发布和研究台读取结果后，更新验收状态。本段仅为施工交接。

日期：2026-09-19。该 bundle 保存两次成功的近期探测：`trial-runs/tq_index_20260919_150254_5ccf42` 与 `trial-runs/tq_index_20260919_152039_064432`，完整 CSV/JSON 已复制。目标序列为 `KQ.i@DCE.p`，口径是中文“昨持仓量加权指数”。八周期均为 `downloaded_review_required`，完成候选行数如下（末根按保守规则排除）：

| 周期 | 完成候选行数 | 首—末时间（+08:00） | 备注 |
|---|---:|---|---|
| 1m | 7,999 | 2026-08-18 21:55—2026-09-18 22:58 | 0重复/0无效OHLC |
| 5m | 7,999 | 2026-04-02 09:05—2026-09-18 22:50 | 0重复/0无效OHLC |
| 15m | 7,999 | 2025-04-15 13:30—2026-09-18 22:30 | 0占位 |
| 30m | 7,999 | 2023-12-12 11:00—2026-09-18 22:00 | 0占位 |
| 1h | 7,999 | 2021-12-21 11:00—2026-09-18 21:00 | 0重复 |
| 2h | 7,999 | 2021-03-08 20:00—2026-09-18 20:00 | 钟表分桶，日内起点 08/10/12/14/20/22 |
| 4h | 7,678 | 2016-01-04 20:00—2026-09-18 12:00 | 钟表分桶，日内起点 08/12/20，321占位行 |
| 1d | 2,603 | 2016-01-05—2026-09-18 | 8000返回中2604有效ID |

质量仍待交易日历核验，不能据此宣称完整历史覆盖或正式库接入。

密码只在本机交互输入，不保存到文件。环境为 `quote-monitor/.venv`；恢复依赖时执行 `pip install -r data-collection-route/tianqin/requirements.txt`。客户端接受长度 10000，本轮请求仅使用 8000；服务端权限上限未验证。

权威脚本位于本目录的 `tq_index_recent_probe.py` 与 `verify_tq_index_probe.py`；实时采集器和历史下载器入口也位于本目录。旧 `quote-monitor` 仅保留共享 `.venv`、UI/vendor、GM/iTick 业务和既有 UI 数据，不再维护 TQ 源码。历史下载入口保留，但账户权限和本轮在线可用性未经本轮迁移验收确认；正式库尚未接入。不要复制凭据、共享 venv 或正式大库，也不要把未审计结果直接接入正式回测。

复跑示例（先查看帮助，确认参数后再运行；凭据只在本机输入）：

```powershell
Push-Location data-collection-route\tianqin
& ..\..\quote-monitor\.venv\Scripts\python.exe .\tq_index_recent_probe.py --help
& ..\..\quote-monitor\.venv\Scripts\python.exe .\tq_index_recent_probe.py
& ..\..\quote-monitor\.venv\Scripts\python.exe .\tq_index_recent_probe.py --periods 15m,30m,2h,4h
Pop-Location
```

验收示例（从项目根运行；复制到项目内唯一子目录，不改试跑原件）：

```powershell
$taskTempRoot = Join-Path (Get-Location) "outputs/route-migration-20260922/验收临时"
New-Item -ItemType Directory -Force -Path $taskTempRoot | Out-Null
$taskTrial = Join-Path $taskTempRoot ("tq-" + [guid]::NewGuid())
Copy-Item -LiteralPath "data-collection-route/tianqin/trial-runs/tq_index_20260919_152039_064432" -Destination $taskTrial -Recurse
& ./quote-monitor/.venv/Scripts/python.exe ./data-collection-route/tianqin/verify_tq_index_probe.py $taskTrial
```

正式输出每次运行自动写入项目原路径 [`backTs/data/source-probes`](../../backTs/data/source-probes/)；本轮迁移已在项目内副本上完成离线复核，未重新在线抓取；正式库尚未接入。本轮客户端接受长度 10000，但服务端权限上限未验证；本轮只请求 8000。覆盖审计见 [八周期覆盖验证](docs/2026-09-19_天勤指数八周期覆盖验证.md)；完整对话归档见 [渠道调研归档](docs/2026-09-19_AKShare加权指数渠道调研_001.md)。本交接不启动新进程。

## 2026-09-25 加权指数自动发布与补采交接

### 已完成

- 天勤范围以Wind enabled期货品种为底，再由本路线的`index_scope.json`加`KQ.i@DCE.lh`生猪。Wind catalog/exclusions未改；当前13品种×8原生周期=104项，每项请求最新8000个serial位置。
- public reference快照：`market-data/raw/tianqin/references/20260924T235548_4c0505`，13/13指数信息已抓取，交易日历覆盖2003—2026。
- 旧12品种96项原生数据offline postprocess完成：catalog共216项（native 96、derived 120），inventory刷新成功且无issues。未把旧96任务计入新104批次。
- 新批次`20260925_001147_7da01d1f`已启动，命令含`--collect --login-dialog --publish`及上述绝对reference路径；用户已收到本机登录请求。进程启动时collector代码已编译加载，运行期间不依赖文件热更新。
- 离线验证：采集侧25项、聚合侧18项测试通过；`index_pipeline.py`、`index_store.py`、`metadata_normalizer.py`、`reference_snapshot.py`编译通过。测试使用项目内临时目录；未由本交接触发production postprocess或在线采集。

### 当前规则与恢复

- 尾根使用serial快照原始`captured_at`固定判断，留60秒容差。日内bar满足“供应商时间标签 + 原生周期 <= captured_at - tolerance”才纳入，不再要求bar完全落在单段session内。日线按calendar audit交易日D判断：D早于采集日可纳入；D为采集当日还需可信日盘结束时间及容差已过；D未来或calendar/session未知则排除。晚间日期标签无法确认交易日时保守排除。resume不能用当前时钟升级原snapshot。
- merge checkpoint写`appended_count`、`old_count`、父版本/raw路径、`old_last`、`new_last`和供应商窗口末端；冲突整段隔离，不静默覆盖。
- 复跑或断点续传不会覆盖已有`calendar.json`/`instrument-metadata.json`，改存attempt快照并由checkpoint引用。
- `--postprocess-run RUN_DIR`可离线重建；相对run/reference路径会先resolve为绝对路径。采集和离线发布用同一Windows single-writer锁。
- 原生重发布重算review flags，历史session未独立验证时必须留flag。聚合partial只替换成功的(symbol, frequency)，未成功条目保留旧版并标stale，overall状态非success。

### 待确认

- 新批次仍需等待天勤本机登录并完成实际104项采集。需按checkpoint逐项复核success/failed、appended/overlap/conflict、old/new边界和缺口；运行启动不等于采集完成。
- 新批次完成后，验证自动聚合、目录和inventory阶段状态；研究台最终可见性由主任务执行独立UI验收。
- 不启用实时订阅、常驻进程或计划任务；不改Wind范围。

## 2026-09-25 在线批次阶段续记（resolver完成前历史快照）

- run `20260925_001147_7da01d1f`已结束，104项中89项`success`、15项`conflict_pending`。自动postprocess成功，当前目录234项（13品种×18周期），本地234项、API目录13品种且all-bars核对通过。
- 15项供应商修订冲突涉及SA成交量/持仓量、P最低价、LC开盘价、SC成交量/持仓量及BR开盘价。用户授权“采用最新值建新版本并保留旧证据”；独立resolver由另一agent实施，最终计数、新版本ID和逐项证据待回传。冲突未完成前不要写成已解决，也不覆盖父版本/raw证据。
- LH原生K线：1m、5m、15m、30m各8000，60m 6925、120m 5540、240m 2770、1d 1385。日线范围2021-01-11至2026-09-24；1m范围2026-08-06 10:55至2026-09-24 14:59（Asia/Shanghai）。浏览器实测日线1385根且K线/均线正常；截图仅inline显示、未保存。
- 用户已授权使用天勤路线新建的本地凭据文本文档；另一Luna已完成凭据模块/启动入口。主代理probe仅记录解析及已认证行情就绪布尔值为true，未输出秘密；`test_credentials` 10项通过。禁止把凭据写入本交接、日志或收据。
- `verification-before-online.json`作为在线前快照保留。在线来源收据`outputs/tianqin-index-20260924/final-online-summary.md`、`sources-online.json`待主代理提供完整验收摘要并待resolver结束后生成；只用真实汇总与文件标签，注明历史sessions未独立全面认证。旧`sources.json`和`sources.html`保持不动，最终HTML由主代理渲染。
- 后续只补最终resolver状态、精确新旧版本关系、冲突项复核结果及在线来源收据；不改源码、行情或`verification.json`，不重复启动采集。

## 2026-09-25 resolver发布后最终交接

- 原run 89项成功与resolver child `20260925_001147_7da01d1f_resolution`接受的15项供应商修订构成104/104成功native；resolver各stage complete/success，无seam flags及未核实接缝/序号缺口/窗口外标记。
- 最终目录234项（104 native+130 derived）、778907行（native 695829、derived 83078），stale=0；104项native末点全部为上海时间2026-09-24。234项本地与HTTP验收通过。
- 15-job/20-bar/32-field修订ledger经旧版、新版、child逐行核对：新增1219时间戳、94201重叠记录未修改、known_time和计数边界一致、issues=[]。410份原run证据及234份旧发布CSV字节未变。
- 重复resolver发布exit 0，child 25个文件（含catalog）集合及字节保持一致，无重复版本。天勤全套复验102/102通过。
- 历史日历、夜盘变化及指数成分/权重仍未独立全面核验；本轮验收不代表全面历史认证。策略/样本未修改。

## 2026-09-29 永久最新值策略

用户现授权每次按需采集以最新合格供应商值形成新版本并自动发布。`revision_policy.json`记录策略，`index_pipeline.py`在完整质量门后自动调用通用修订解析，旧serial/隔离/账本不删。批次`20260929_005442_cade430b_resolution`112/112原生、140派生、目录252项已发布；32字段/20根修订可追溯。研究台API已实读，132项全套测试通过。已修复空serial槽位`datetime=0`误判。当前发布非全局原子事务；发生中断须检查checkpoint和目录一致性。没有定时或实时订阅。

## 2026-09-29 烧碱 SH 指数新增

已确认`KQ.i@CZCE.SH`为烧碱INDEX，与纯碱`KQ.i@CZCE.SA`分离。天勤专属范围和参考快照校验支持郑商所大写SH；批次`20260929_040613_7c42b64a`只采SH，各8原生周期请求8000槽位，8/8成功。聚合10周期，SH正式目录18项、48910行；全目录15品种270项，旧SA版本不变。研究台HTTP实读SH、SA；天勤134项测试通过。historical session/weight仍`review_required`，没有定时或实时采集。

## 2026-09-30 全清单补采

批次`20260930_150807_5711edb4`冻结15品种120任务，每项请求8000槽位，106直接成功/14历史值冲突隔离/0失败；子版本`20260930_150807_5711edb4_resolution`120/120成功，19根K线31字段修订留账本。正式目录270项、901868行，日线全部至2026-09-30，缺失路径和stale均为0。研究台临时HTTP读取4个代表合约到9月30日，随后关闭临时服务。120m和240m供应商尾槽尚未到16:00，不算完成；历史时段和权重仍需独立认证。完整验收见根`handoff/2026-09-30_天勤全清单补采_验收.md`。

## 2026-10-08 全清单断点补采

本轮原始批次`20261008_152430_6c1d011e`为15品种120任务，108成功/12修订隔离；质量门通过后发布`20261008_152430_6c1d011e_resolution`，120/120成功，修订账本18字段/12根K线。正式目录270项、907995行，15品种日线至10月8日、1分钟至14:59；8780研究台HTTP逐品种15/15实读。10月1—7日休市非缺口，2日线起始标签9月30日但交易日期到10月8日。旧原始证据保留，历史时段/权重仍review_required。详见根`handoff/2026-10-08_天勤全清单断点补采_验收.md`。

