# Batch 1.5r2 (`kaggle_batch15_r2_20261215`) 交接索引

- **分支**：`codex/batch1-5-r2-branch0-repair`（基线提交 `d114684a5d9d1b37af34e7baf4e4da494995f02d`）
- **Stop-1R 建议分支**：`STOP_TEST_INVALID`（仅建议，停靠待独立复验）
- **路线 2 净化后解冻资格**：`True`（本轮零训练）
- **GPU 消耗**：`0.0000h`

## 核心文档
- `PROTOCOL_R2.json`：开工前冻结协议（含单因素消融矩阵、对称匹配常数、口径核对表、Stop-1R 门禁）。
- `FREEZE_R2.json`：只读保护文件 SHA256 快照（含 r3 84 跟踪 / 86 本地分区）与全部交付产物 64 位 SHA256 外层总清单。
- `DECISION_TREE_R2.md`：Stop-1R 门禁逐项实测核对。
- `NON_TAU_PROCESS_PROTOCOL_DRAFT.md`：`P2-B2` 独立于拐点 `τ` 的第二动态过程基准设计草案（零执行）。
- `BATCH15_R2_CLOSE_REPORT.md`：全量结项报告（全数字由脚本从 JSON 生成）。
- `REVIEW_PROMPT_STOP1R.md`：可直接复制提交独立审查员的固定复验提示词。
