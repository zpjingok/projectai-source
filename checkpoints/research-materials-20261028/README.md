# 2026-10-28 策略资料与冻结行情恢复

本文件记录固定的2026-10-28附件及恢复方法；后续同步范围以[根需求中的现行约定](../../行情标注研究界面_需求.md)为准。审美评价/模型/队列记录已入Git，不代表审美冻结来源也已上传。

已发布：[策略冻结行情Release](https://github.com/zpjingok/projectai-source/releases/tag/strategy-frozen-20261028)。

本检查点覆盖Git中的研究文字、人工样本、历史修订和代码，以及Release附件中的策略冻结行情。它不是完整的审美复核或行情库备份。

## 附件范围

- Release标签：`strategy-frozen-20261028`，仓库：`zpjingok/projectai-source`（私有）。
- 附件：`strategy-frozen-data-20261028.zip`，39,574,611 bytes，约39.6 MB。
- 147个策略冻结文件271,199,940 bytes，加71个被它们引用的共享压缩对象20,604,497 bytes，共218文件291,804,437 bytes。
- 原始标注、冻结数据和对象不改写。清单为同目录`strategy-frozen-assets.json`，兼容已有`migration/restore_assets.py`。
- `market-data`、523份审美复核冻结来源、其余62个未被本批策略文件引用的共享对象、运行锁、环境、缓存和备份不包含。共享对象可能同时服务其它研究材料，但本批只按策略冻结文件的直接依赖收录。
- 当前有效人工样本277条；审美评价文字、模型及队列虽在Git中，其完整历史来源不在本附件中。不得据此声称每日审美历史已全部恢复。

## 在新目录恢复

选择一个不存在的新项目目录，不覆盖正在使用的研究目录。先克隆本标签，再下载与标签配套的ZIP；不要与其它检查点附件混用。下列临时下载目录也在新项目内。

```sh
PROJECT_ROOT="/absolute/path/to/new/S_Research"
git clone --branch strategy-frozen-20261028 https://github.com/zpjingok/projectai-source.git "$PROJECT_ROOT"
mkdir -p "$PROJECT_ROOT/.migration-staging/strategy-frozen-20261028"
gh release download strategy-frozen-20261028 --repo zpjingok/projectai-source --pattern 'strategy-frozen-data-20261028.zip' --dir "$PROJECT_ROOT/.migration-staging/strategy-frozen-20261028"
python3.12 "$PROJECT_ROOT/migration/restore_assets.py" --root "$PROJECT_ROOT" --manifest "$PROJECT_ROOT/checkpoints/research-materials-20261028/strategy-frozen-assets.json" --assets "$PROJECT_ROOT/.migration-staging/strategy-frozen-20261028" --kind research
python3.12 "$PROJECT_ROOT/migration/verify_shared_checkpoint.py" --research-root "$PROJECT_ROOT/strategy-research-v2"
```

恢复工具先核验附件及每个成员，再安装缺失文件；遇到内容不同的现存文件即拒绝覆盖。预期恢复218文件，共享图检查88条引用、71个对象、0个孤立对象。正式应用环境另按`README-MAC.md`安装，不复制本机虚拟环境。

仅有本附件和Git资料可以还原本批策略样本冻结证据；浏览新行情和重新采集仍需单独配置`market-data`。恢复验证无需采集行情、运行扫描、训练模型或生成AES队列。

实际发布和验证回执见根项目`strategy-research-v2/handoff.md`相应日期条目；本机测试证据位于`runtime/tests/github-strategy-frozen-20261028/`。

本次验证结果：空白源码副本恢复218文件成功；当前277条有效样本及620份样本/历史修订文件均能读取原冻结数据；147个数据集解码通过；GitHub下载回来的压缩包及全部成员与清单一致。未重复真实界面或盈利验证。
