# ProjectAI：源码与天勤策略研究

**现行GitHub同步边界（2026-10-29）见[根需求“GitHub同步范围（现行约定）”](行情标注研究界面_需求.md)。** 代码与小型研究记录进Git，策略冻结行情及依赖对象进Release；market-data、审美冻结来源、运行缓存及备份不上传。本机保留未上传资料。

2026-10-28 同步范围：源码及研究文字/样本记录已按当前本机状态整理；策略冻结行情及必要共享对象另以Release附件提供，审美复核冻结来源与`market-data`明确排除。当前范围与状态见[研究交接](strategy-research-v2/handoff.md)顶节，文件清单见[本批清单](checkpoints/research-materials-20261028/publication-manifest.json)。策略样本图表需要下载配套附件，见[恢复步骤](checkpoints/research-materials-20261028/README.md)；下方迁移与完整检查点说明各自仅对应历史批次。

这是个人私有维护仓。Mac 负责研究台开发和策略研究；Windows 负责数据采集与行情发布。首次迁移批次为 `migration-tianqin-20261012-v1`。

**Mac 接手从 [MAC_HANDOFF.md](MAC_HANDOFF.md) 开始。** 仅克隆 Git 不会得到行情和大型研究证据，必须下载两仓同批 Release，并用清单验证、恢复附件。

- `research-ui/`：研究台源码、测试、默认提示词唯一源。
- `strategy-research-v2/`：当前4个策略及审美复核研究资料，是本仓普通目录；历史完整检查点的大型冻结文件在对应Release，本批冻结文件状态见上述清单。
- `market-data/`：单独克隆私有 `zpjingok/market-data` 后下载行情附件。此目录不由本仓跟踪。
- `data-collection/`、`data-collection-route/`：采集工程源码。Mac 不运行在线采集，也不安装 MT4；采集凭据、运行数据库与日志不在仓内。
- `migration/`：本批研究范围、附件清单、恢复工具与核验记录。
- `runtime/requirements-*.txt`：Windows 原环境参考。Mac 启动使用根目录独立依赖清单，不能直接照搬 Windows 环境。

已有 `zpjingok/strategy-research-workbench` 保持便携生成分发用途。本次没有把其中未提交内容强行提交或覆盖其工作区；本仓源码来自权威源目录，并核对了相关引擎文件。

## 保存与更新边界

本批不含 MT4 行情或 MT4 研究证据。两项 MT4 样本与一批扫描留在 Windows，天勤研究副本的索引和入口已按范围更新，见 [研究范围](migration/research-scope.md)。已有研究结论没有因迁移而重新得到验证。

代码、人工备注、样本 JSON、索引和小型研究文件正常提交 Git；附件清单列出的冻结文件仅通过 Release 保存。不要整目录忽略研究资料，不要把 `market-data` 或本机缓存纳入主仓提交。后续新增大文件需先登记明确归属，再生成新 Release 和配套清单。

Windows 新行情批次只更新行情仓。Mac 不用旧 Windows 主仓覆盖新研究。所有后续更新都应保留旧冻结样本身份，源端与 Mac 的职责交接以 Mac 实机验收为准。

## 运行和验证

首次恢复后，在 Mac 执行 `bash start-research-ui.sh`，然后打开 `http://127.0.0.1:8780/`。详细环境说明见 [README-MAC.md](README-MAC.md)。

研究台测试入口：

```bash
python3.12 -m unittest discover -s research-ui/tests -p 'test_*.py'
```

前端测试使用 Node 运行 `research-ui/tests/` 下实际的 `.cjs` 测试。Windows 专属发布与路径测试在 Mac 的跳过情况应单独记录。发布前已在 Windows 的短隔离工程路径跑通 234 项 Python 测试及 7 组前端测试；不等于 Mac 真机已通过，见 [验证范围](migration/VALIDATION.md)。
