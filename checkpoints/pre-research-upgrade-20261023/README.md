# 施工前恢复点 · 2026-10-23

[GitHub 完整备份](https://github.com/zpjingok/projectai-source/releases/tag/pre-research-upgrade-20261023)

21 个附件包含源码工作树、完整研究/截图材料、行情 catalog/raw/curated 和恢复清单。tag 仅锚定旧提交 `dc60bd0`；未提交改动和用户删除状态以 Release 的 `source.zip`、`research.zip` 为准。

下载 RESTORE.md、backup_snapshot.py、两个 manifest 和全部 ZIP。先校验，再将所有 ZIP 解到同一个新的空项目目录。不要覆盖已有检出目录，不要用旧 Git 文件覆盖恢复后的内容。凭据、虚拟环境和运行缓存不包含；凭据由持有人本机配置。

已从远端下载并逐文件恢复核验 20,633 项，约 13.21 GB 展开内容。服务器资产摘要、ZIP 摘要与每个文件内容一致，见 [PUBLICATION.json](PUBLICATION.json)。这是冻结的施工前恢复点，后续代码和研究不会自动更新该 Release。

本机完整证据位于 `runtime/backups/pre-research-upgrade-20261023/`；后续功能施工与验收见根需求和 `strategy-research-v2/handoff.md`。
