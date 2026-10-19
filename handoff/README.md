# 当前交接入口

2026-10-19 研究台UI批次已同步至 `zpjingok/projectai-source/main`，功能提交 `107e640` 已与远端核对。包含首段趋势线方向初选及此前未上传的标注/快捷键/随机行情改动；独立采集、审美模块和正式数据留本机。完整范围与验证见[同步回执](../strategy-research-v2/handoff.md)顶节。下方未同步描述保留为功能实施时的历史状态。

2026-10-19 新手工样本首段趋势线自动初选多空已实现并验证，手选优先且每个草稿只初选一次。标准见[根需求](../行情标注研究界面_需求.md)顶节，结果与证据见[研究台交接](../strategy-research-v2/handoff.md)顶节，使用见[WORKFLOW](../WORKFLOW.md)“首段趋势线初选方向”。本次未同步GitHub。

2026-10-17 研究台“随机150根”及跳转后价格轴自动适配已实现并验证；手动调整价格轴造成的跳转空白已复现并修复。标准见[根需求](../行情标注研究界面_需求.md)顶节，实际结果与证据见[研究台交接](../strategy-research-v2/handoff.md)顶节，使用步骤见[WORKFLOW](../WORKFLOW.md)“随机查看未标注行情”。本轮代码尚未同步GitHub。

本批次 `migration-tianqin-20261012-v1` 的唯一 Mac 部署与接续入口是根目录 [MAC_HANDOFF.md](../MAC_HANDOFF.md)。仓库分工见 [README.md](../README.md)，验收证据见 [migration/VALIDATION.md](../migration/VALIDATION.md)，研究范围与逐文件来源见 `migration/`。

研究台需求沿用根目录《行情标注研究界面_需求.md》；采集规则沿用《天勤采集渠道_通用规则.md》。2026-10-13 用户另行授权的 Mac 单品种试验及全 15 品种正式采集发布均已完成，标准见根《天勤指数采集_需求与验收.md》，结果见路线 `tq-handoff.md`，证据见 `runtime/logs/mac-tq-full-20261013/`；原迁移阶段的 Mac 不采集分工不限制后续本机采集。Windows 路径与旧归档引用只作历史记录，不能用来恢复退役 Wind 或本批排除的 MT4 数据。

本次上传保留 Windows 原资料。Mac 完成真机验收后，记录实际目录、两个 commit、启动和资料检查结果以及研究写入接管时间。未完成前不宣称 Mac 部署成功。

## 当前研究台施工入口

Mac 天勤全清单发布里程碑快照：[2026-10-13 归档](archive/20261013-Mac天勤全清单发布/README.md)。该目录只保存阶段版本；当前采集需求、交接和运行方法仍以上述现行文件为准。

- 标准：[行情标注研究界面_需求.md](../行情标注研究界面_需求.md)。
- 结果与证据：[strategy-research-v2/handoff.md](../strategy-research-v2/handoff.md)、[本轮验证日志](../runtime/logs/data-only-20261013-validation.md)。
- 运行说明：[README-MAC.md](../README-MAC.md)；提示词唯一源与规则：[research-ui/AGENTS.md](../research-ui/AGENTS.md)。
- 流程索引：[WORKFLOW.md](../WORKFLOW.md)（正式运行细节仍以 README-MAC 为准）。

## 2026-10-13 归一化均线当前入口

标准：[根需求](../行情标注研究界面_需求.md)；结果：[当前交接](../strategy-research-v2/handoff.md)；复现：[流程](../WORKFLOW.md)；变更前追溯：[快照](archive/20261013-均线基准模板/README.md)。实际扫描回执在 `../runtime/logs/normalized-ma-20261013-receipt.json`。真实UI截图验收当前受控制通道限制，不能以引擎成功代替。

## 2026-10-13 两类高亮当前入口

标准仍为根《行情标注研究界面_需求.md》首节；结果仍为 strategy-research-v2/handoff.md 两类高亮节；操作为根 WORKFLOW.md 两类均线标注节。证据 runtime/logs/brush-semantics-20261013/。里程碑快照见 [两类均线高亮](archive/20261013-两类均线高亮/README.md)，不作为另一份当前依据。

## 2026-10-14 冻结行情共享压缩存储（正式转换已完成）

- 标准与验收口径：[根需求](../行情标注研究界面_需求.md)顶节。
- 实施结果、真实 UI、模型路由、未决项和数据差异说明：[当前交接](../strategy-research-v2/handoff.md)顶节。
- 运行、production-backup/apply/rollback 命令及启动环境：[WORKFLOW](../WORKFLOW.md)顶节。
- 最终可恢复点：`../runtime/migration/20261014-shared-frozen-production/BACKUP-v4/project`；清单 `MANIFEST-v4.json`；冷恢复树 `RESTORE-CHECK-v4`；转换与配置清单 `APPLY-MANIFEST-v4.json`、`CONFIG-MANIFEST-v4.json`。
- 验收入口：`../runtime/migration/20261014-shared-frozen-production/verification/preapply-v4-conservation.json`、`postapply-readonly.json`、`postapply-conclusion.json`、`ui-acceptance.json`、`regression-final.log`。`root-tests-current.json`是补丁前的29项记录，最终30项以`regression-final.log`为准。`postapply-readonly.json` 的原始 `pass:false` 保留；`postapply-conclusion.json` 单独记录数据验收通过及并行 handoff 文档差异。
- 压缩 scan 父目录修复、30项相关回归与隔离 scan+restart fixture 均通过；证据见 `../runtime/migration/20261014-shared-frozen-production/verification/writer-restart-validation.json`、`writer-restart-source-proof.json`、`regression-final.log`、`service-final-health.json`。
- 本阶段快照：[正式迁移归档](archive/20261014-正式冻结行情共享压缩/README.md)。该快照只含需求、strategy handoff、WORKFLOW 与本索引，不含研究树或运行备份。

## 2026-10-14 策略排序与样本直接查看

标准见[根需求](../行情标注研究界面_需求.md)顶节，实际结果见[当前交接](../strategy-research-v2/handoff.md)顶节，证据见 `../runtime/tests/strategy-preferences-20261014/`。浏览器偏好限本浏览器；原页面草稿保留，新版在独立页验证。
## 2026-10-14 完整冻结研究恢复点

- 固定 GitHub 恢复入口：[Release `mac-shared-research-20261014-v1`](https://github.com/zpjingok/projectai-source/releases/tag/mac-shared-research-20261014-v1)，源码tag指向 `5c401092419af687eb8a483d23a9b4f271ead08f`。
- 覆盖556项正式研究树资料：329项随Git检出，227项由单个Release ZIP恢复；恢复说明与精确清单见 [`checkpoints/mac-shared-research-20261014-v1/README.md`](../checkpoints/mac-shared-research-20261014-v1/README.md)，发布与远端冷验回执见 [`PUBLICATION.json`](../checkpoints/mac-shared-research-20261014-v1/PUBLICATION.json)。
- 后续研究数据、市场数据和本机运行备份不会自动进入固定tag；本机 `runtime/` 备份均保留。

## 2026-10-14 已存样本直接编辑与行内保存

本轮取代之前已存只读流程；标准见[根需求](../行情标注研究界面_需求.md)顶节，结果见[当前交接](../strategy-research-v2/handoff.md)顶节。截图和隔离保存回读证据位于 `../runtime/tests/saved-inline-edit-20261014/`。

## 2026-10-14 取消排序与K线入场选择

现行标准见[根需求](../行情标注研究界面_需求.md)顶节，结果见[当前交接](../strategy-research-v2/handoff.md)顶节。实际单K、正反组合及保存重开证据位于 `../runtime/tests/candle-entry-20261014/`。
