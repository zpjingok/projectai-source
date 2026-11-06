# 2026-11-06 策略冻结资料检查点

本清单定义独立的策略冻结资料附件。发布前请先确认 Git 标签 `strategy-frozen-20261106` 和同名 Release 附件已经实际创建；本文件本身不代表发布完成。源基线为 `30aed7a9ff875b00256360503706563c728ee072`。清单中的冻结文件按构建时实际内容收集，不代表它们都属于该 Git 提交。

## 范围

- 附件：`strategy-frozen-data-20261106.zip`，83,657,368 bytes；全部 399 个成员原始大小合计 643,937,002 bytes。
- 276 个策略目录下的冻结数据集，其中 128 个是引用；其直接依赖的 98 个共享压缩对象；以及 25 个 `post-entry-ma-evidence/v1` 入场后均线证据文件。
- 保留各文件原始字节；同目录 `strategy-frozen-assets.json` 记录每个成员及附件的大小和 SHA-256，兼容 `migration/restore_assets.py`。
- 不包含审美复核（AES）冻结来源、`market-data/` 行情库、环境、运行状态、缓存和日志。本附件不能单独完整恢复审美历史或行情库。

## 恢复到新目录

以下命令仅在对应标签与 Release 附件发布后使用。选择不存在的新项目目录，并停止研究服务；不要与旧检查点的清单或附件混用。

```sh
PROJECT_ROOT="/absolute/path/to/new/S_Research"
git clone --branch strategy-frozen-20261106 https://github.com/zpjingok/projectai-source.git "$PROJECT_ROOT"
mkdir -p "$PROJECT_ROOT/.migration-staging/strategy-frozen-20261106"
gh release download strategy-frozen-20261106 --repo zpjingok/projectai-source --pattern 'strategy-frozen-data-20261106.zip' --dir "$PROJECT_ROOT/.migration-staging/strategy-frozen-20261106"
python3 "$PROJECT_ROOT/migration/restore_assets.py" --root "$PROJECT_ROOT" --manifest "$PROJECT_ROOT/checkpoints/research-materials-20261106/strategy-frozen-assets.json" --assets "$PROJECT_ROOT/.migration-staging/strategy-frozen-20261106" --kind research
```

恢复工具先核验附件和每个成员，再安装缺失文件；发现 Git 跟踪文件重叠或已有不同内容时拒绝覆盖。预期验证并安装 399 个文件。正式使用另需配置应用环境与所需行情数据。

本机验证：基于源提交的干净本地检出，恢复工具检查并安装 399 个文件；恢复后独立复核全部 399 个文件的大小和哈希，以及 128 个引用所指对象的解压后大小和哈希。验证记录为 `runtime/tests/github-sync-20261106/verification.json`，该记录属于本地测试产物。尚未验证远端 Release 下载或真实界面使用。

## 发布回执

已发布 [strategy-frozen-20261106](https://github.com/zpjingok/projectai-source/releases/tag/strategy-frozen-20261106)，标签固定源码提交 `e14cd58`。远端源码2626个blob与本地提交树一致；从GitHub完整下载83,657,368 bytes，归档摘要及399个成员摘要全部一致。冷恢复399文件通过。详细回执见PUBLICATION.json。旧Release保持不变。同步期间后续新任务文件仍可能留在本机，不属于本次固定快照。
