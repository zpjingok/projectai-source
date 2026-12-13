# Batch 1 续跑记录

[研究定义](RESEARCH_DRAFT.md)和 [草案冻结](DRAFT_FREEZE.json) 已核对，正式 r4 尚未冻结。证据目录为 runs/kaggle_batch1_20261213/。

## 段 0 通过

合成 M3，1200 步 CPU 用时 843.255 秒。stage0.json 和 stage0_counterfactuals.json 与镜像账本一致。只读验证，未重跑。无真实候选训练。

WO 主干快进至 d4080990，保留远端全部历史，再追加本地 [346, 347, 348]，合计 257 行。原文件备份在本地 resume_backup/。续跑时官方已用 246.57 秒，预留 0 秒，无新包。下一步为段 1 本地核验，通过后才能绑定正式协议。

## 段 1 硬停

按旧映射顺序，前 4 个源通过，第 5 个源未过 r3 numerical_domain。独立按 TR 连续十四棒求和复算，沪锡 10m 在上海墙钟 2016-07-11 23:20:00 至 2016-07-12 01:00:00 有 11 行 ATR14 为零，预训练期内 11 行。未确定上游成因。其余源未验，不推断全包范围。见本地 stage1_numeric_failure.json、stage1_check.json 和 stage1_numeric_preflight.log。试次 349 失败已双账核对。未打包、正式冻结、上传或训练，新增 GPU 消耗为零。等待 Muse 复验和 ZPJ 裁决，禁止自动跳过、填补或修改 r3。
