# WO-INC-01 (`wo_inc01_20261215`) 零 GPU 增量信息验收交接索引

- **分支**：`codex/wo-inc01-zero-gpu`（基线提交 `d624b6643d30f7b6a22ec5c567630c4bca60b003`，工单 A `batch15_r2` 严格只读冻结）
- **Stop-INC01 裁决**：`PIPELINE_INVALID`（仅裁决与停靠，零策略回测、零自动进实盘/影子）
- **GPU 消耗**：`0.0000h`

## 核心文档
- `PROTOCOL_INC01.json`：开工前冻结协议（队列口径、三重 Purge、6 级嵌套、4 校准门与门禁 `δ`）。
- `FREEZE_INC01.json`：含 `r3/r4/batch1/batch15/batch15_r2` 只读文件快照与本轮产物 64 位 SHA256 外层总清单。
- `INC01_DECISION_MATRIX.md`：3 大主队列门 1 / 门 2 / 门 3 实测核对表。
- `WO_INC01_CLOSE_REPORT.md`：全量结项报告（全部数字由脚本从 JSON 生成，含无环内联 64 位 SHA256 对账表）。
- `REVIEW_PROMPT_INC01.md`：可直接复制提交独立审查员的复验提示词。
