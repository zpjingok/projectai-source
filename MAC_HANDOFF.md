# Mac 接手：天勤研究与源码开发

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

4. 阅读 `README-MAC.md`，从项目根运行 `bash start-research-ui.sh`。脚本创建项目内 `.venv`，使用独立的 Mac 依赖清单，存储根指向 `strategy-research-v2/`。浏览器打开 `http://127.0.0.1:8780/`。需要运行策略研究脚本时，再在该环境中安装 `requirements-research-extra.txt`；先检查 Pillow 等依赖是否已经存在。

## Mac 验收与接续

- 记录 Mac CPU 架构、操作系统、Python 版本、两个实际 Git commit 和本批次 tag；不要把 Windows 检查说成 Mac 检查。
- 研究台应只显示 Tianqin 数据来源，270 个数据集对应 15 个品种、18 个周期。用至少一个日线和一个分钟周期验证真实 bars，不以首页能打开为成功。
- 核对 9 个策略及迁移记录中的样本数量，打开保留样本，检查备注、均线标注、revision、冻结图表；打开一项旧扫描和已评价命中，确认反馈可读。保持软删除状态及已用编号不复用。
- 原始研究目录先只读；使用项目内隔离副本检查保存、重启和再读取。未完成真实资料验收之前，不运行新扫描、规则归纳或 `migrate_continuous.py --apply`。
- 验收后在主仓切换到 `main`（确认其指向本批次已验收 commit）或用户明确的维护分支，再开始源码和研究写入；行情仓保持本批次只读版本。记录 Mac 接管时间。Windows 不再写研究。
- 研究从具体策略的 `研究进度.md` → `当前研究/开始研究.md` 接续。样本 JSON 是原始备注和 revision 的权威来源；人工已评价投影才进入下一轮递归，不把机器命中或形态吻合当作盈利证据。
- 默认研究提示词唯一源仍是 `research-ui/prompts/research_review.md`；策略中的生成副本不能独立维护通用要求。
- 项目文件会同步，Codex 聊天、账号、插件、浏览器草稿和 Windows 本机设置不会自动恢复。不要把整个 Windows Codex 配置目录复制到 Mac。

## 后续行情更新

Windows 后续只发布 `market-data` 的新批次；不把 Windows 的旧主仓或研究推回 Mac。当前 `restore_assets.py` 是首次安装与缺失文件恢复工具，拒绝覆盖不同文件。后续更新先准备新 commit 与配套附件、manifest，停研究台后只切换行情仓元数据与受管负载，核验后重启；不要直接 `git pull` 后让新 catalog 读取旧文件。研究样本使用冻结证据，旧样本身份和摘要应保持不变。

便携仓更新仍需遵守既有发布脚本和私人资料排除约定。`sync_release.ps1` 的 Mac 发布适配尚未完成，本次不宣称已解决；Mac 源码开发和研究可直接在主仓进行。

## 已知历史资料边界

历史天勤 checkpoint 中仍有指向 `market-data/catalog/contracts.json` 的来源记录，该文件在本次 Windows 源目录也已不存在。本批保留原 checkpoint，不补造或恢复混合来源的 contracts。270 条现行 catalog 的数据与 manifest 引用已验证；这不代表所有历史来源引用或在线采集环境完整。Mac 首次使用不需要该旧文件；后续审计历史采集链时必须标记此缺项。
