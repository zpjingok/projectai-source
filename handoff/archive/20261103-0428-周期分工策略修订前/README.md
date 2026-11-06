2026-11-02 双引擎联立回测与 V2 已实现、测试并启用本机每五分钟轮询；沿用 8780 原监控面板切换 V1/V2，8781 为独立 API。当前结果、原规范例外、研究限制、停止/恢复及证据统一见[本任务交接](dual-engine-live-monitor-v2.md)。未提交或推送 GitHub。

2026-11-01：`e08/` 和 `e08_backtest/` 纳入本次及以后GitHub同步默认范围；规则见[根需求](../行情标注研究界面_需求.md)顶节，发布及核验见[e08同步交接](e08-github-sync.md)。

2026-11-02「入场后 MA 演变」已在正式本机启用。使用方式见[WORKFLOW](../WORKFLOW.md)，独立验收和证据见[研究交接](../strategy-research-v2/handoff.md)。

# 当前交接入口

2026-11-02 顶部策略鼠标点击自动选首工具已实现并验证，覆盖均线、入场K、离场K及同策略草稿保留。标准见根需求，结果见研究交接顶节；尚未同步GitHub。

2026-11-01 天勤当前清单已采集并首次发布 3m／10m 直采；固定截止点及 API 核验结果见 `../data-collection-route/tianqin/tq-handoff.md` 顶节。

2026-11-01 天勤 3m／10m 直采配置已实现并经真实样本隔离验证；正式目录仍为旧聚合版本，新批次和图表目视待验证。结果见 `../data-collection-route/tianqin/tq-handoff.md` 顶节及 `../runtime/tests/tianqin-direct-3m-10m-20261101-204322/对比报告.md`。

2026-11-01 天勤当前 20 项清单已采集并发布，目录及研究台 API 已核对；代表图表目视检查待验证。结果见 `../data-collection-route/tianqin/tq-handoff.md` 顶节，证据见 `../runtime/logs/tq-20261101-173559-on-demand/final-summary.json`。

2026-10-30 离场均线已改为快捷键画线输入，四种持仓选择保留，文字和分类均可省略；真实保存重开、取消选择、入场及AES兼容通过。操作见[WORKFLOW](../WORKFLOW.md)顶节，实际结果与证据见[研究交接](../strategy-research-v2/handoff.md)顶节；尚未同步GitHub。

2026-10-30 均线离场先做实际小样本研究：v0候选已计算、3个静态案例待用户反馈，尚不采用为交易规则；现有界面未改。研究与局限见[当前研究](../strategy-research-v2/STR-V2-0014_离场研究_均线离场/当前研究/研究说明.md)，检查结果和下一步见[研究交接](../strategy-research-v2/handoff.md)顶节。

2026-10-29 离场均线研究功能升级施工完成：已实现预警/触发角色笔、S锚点与入场带入、同段新增判断、因果测量模块（exit-measure/v1）与投影升级（exit-review-evidence/v2），474项Python测试与13套前端测试通过，8780服务部署正常。标准见[根需求](../行情标注研究界面_需求.md)，结果见[研究交接](../strategy-research-v2/handoff.md)顶节，操作见[WORKFLOW](../WORKFLOW.md)。

2026-10-29 17:38 北京时间天勤当前清单已采集并发布。结果见 `../data-collection-route/tianqin/tq-handoff.md` 顶节，证据见 `../runtime/logs/tq-20261029-173839-on-demand/final-summary.json`。


2026-10-29 已汇总[现行GitHub同步范围](../行情标注研究界面_需求.md)：此为后续同步的唯一范围依据；[研究交接](../strategy-research-v2/handoff.md)记录实际发布结果。以下历史条目的“待明确/未上传”只反映当时状态。

2026-10-28 策略冻结行情补充发布：147个策略文件及71个依赖对象已作为约39.6 MB的Release附件发布，并完成下载与恢复核验。范围、恢复入口和发布回执见[研究交接](../strategy-research-v2/handoff.md)顶节；market-data与AES冻结来源排除。

2026-10-28 研究资料补充同步：样本、评价和策略资料已推送并核对远端；`market-data`排除，研究冻结行情是否另行上传待明确。范围与发布回执见[研究交接](../strategy-research-v2/handoff.md)顶节。

2026-10-28 GitHub源码同步已完成：范围、验证、未上传数据和发布回执统一见[研究交接](../strategy-research-v2/handoff.md)顶节。本索引以下“未同步”保留为历史实施时状态，不代表本批完成后的状态。

2026-10-28 离场均线持仓判断已部署本机8780，正式空入口「均线离场」可用。标准见[根需求](../行情标注研究界面_需求.md)，70项Python/13套前端及真实保存重开结果见[研究交接](../strategy-research-v2/handoff.md)顶节，操作见[WORKFLOW](../WORKFLOW.md)。尚未同步GitHub。

2026-10-28 19:34 北京时间天勤当前清单 20 项采集、历史修订、发布和研究台核验已完成；结果见[天勤交接](../data-collection-route/tianqin/tq-handoff.md)顶节，标准见[天勤需求](../天勤指数采集_需求与验收.md)。

2026-10-27 Command+1至4切换成功后自动选首绘图工具已实现，实际MA/入场K/离场K验证通过。同策略保留草稿、鼠标行为不变；标准见根需求，结果见当前交接顶节。尚未同步GitHub。

2026-10-28 02:08 北京时间天勤当前清单 20 项采集、历史修订、发布和研究台核验已完成；结果见[天勤交接](../data-collection-route/tianqin/tq-handoff.md)顶节，标准见[天勤需求](../天勤指数采集_需求与验收.md)。

2026-10-27 17:48 北京时间天勤当前清单 20 项采集、发布和研究台核验已完成；结果见[天勤交接](../data-collection-route/tianqin/tq-handoff.md)顶节，标准见[天勤需求](../天勤指数采集_需求与验收.md)。

2026-10-26 顶部可见策略Command+1至4已实现并实际验证前三项与缺项/输入/草稿确认保护。标准见根需求，结果见当前交接顶节，尚未同步GitHub。

2026-10-26 撤销高亮Command+Z已实现并实际验证，标准见根需求、结果见当前交接顶节，尚未同步GitHub。

2026-10-27 每日审美首开v2已完成186项回归、隔离等价对账、受保护缓存迁移及正式8780页面验收。本机已部署、未同步GitHub；date27常规队列351秒，独立新发布首开仍约14分41秒。详细结果与限制见[研究交接](../strategy-research-v2/handoff.md)及[验收证据索引](../runtime/tests/aesthetic-open-opt-20261026/deployment/README.md)。

整理日期：2026-10-27（America/Los_Angeles）。此页只做导航，详细结果维护在对应交接中；日期、进程和数量以各次回执为准。

| 要查的内容 | 唯一当前入口 |
|---|---|
| 研究台、每日审美复核、标注、性能与存储的当前状态 | [研究交接](../strategy-research-v2/handoff.md#current) |
| 尚未解决的问题和未验证场景 | [未决事项U01—U18](../strategy-research-v2/handoff.md#open) |
| 已被后续版本替代的旧行为与结论 | [替代关系](../strategy-research-v2/handoff.md#superseded) |
| 需求、规则和完成标准 | [行情标注研究界面需求](../行情标注研究界面_需求.md) |
| 使用、运行及排障步骤 | [WORKFLOW](../WORKFLOW.md)、[README-MAC](../README-MAC.md) |
| 天勤当前清单、采集发布、修订及数据质量 | [天勤交接](../data-collection-route/tianqin/tq-handoff.md)、[天勤需求](../天勤指数采集_需求与验收.md) |
| Mac迁移背景与部署恢复入口 | [MAC_HANDOFF](../MAC_HANDOFF.md)、[迁移验证](../migration/VALIDATION.md) |
| 默认研究提示词维护规则 | [research-ui/AGENTS](../research-ui/AGENTS.md) |
| 单策略研究的既有需求与资料导航 | [研究需求](../strategy-research-v2/需求文档.md)、各策略的研究进度及当前研究入口 |

## 历史与恢复

- [本次完整归档及章节目录](archive/20261026-交接文档整理/README.md)：研究交接和本索引原文完整保留；原始字节、需求与流程快照同时保留。
- [整理前索引完整历史](archive/20261026-交接文档整理/交接索引完整历史.md)：包括历次天勤记录、发布回执和旧里程碑入口；历史中的“顶节”仅指当时状态。
- [链接核对与缺失资料](archive/20261026-交接文档整理/链接核对记录.md)：本机缺失不伪装成可用证据，外部链接本次未联网复核。
- [10月23日施工前完整备份](../checkpoints/pre-research-upgrade-20261023/README.md)、[10月14日固定恢复点](../checkpoints/mac-shared-research-20261014-v1/README.md)：只覆盖各自冻结时刻，不自动备份之后变化。

本次未提交或推送GitHub。后续更新直接维护对应主题的当前交接，不再在索引重复粘贴完整实施结果；历史档案保持原记录，未决项只能凭闭环证据更新状态。
