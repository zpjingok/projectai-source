# Batch 1.5 零 GPU 归因与白盒事件语法交接目录

- **分支**：`codex/batch1-5-zero-gpu`（基准提交 `7a5eaaf1911e78b08419e77d558a53c193cd28c3`）
- **停靠点 1 建议分支**：`BRANCH_0_TEST_REPAIR_NEEDED`（仅建议，停靠待 Muse 独立复验）
- **GPU 消耗**：`0.0000h`

## 文件索引
- `PROTOCOL.md` / `PROTOCOL.json`：开工前冻结的完整假设、公式、自由参数、种子与数据锁。
- `FREEZE.json`：冻结代码与受保护工件哈希快照。
- `BATCH15_CLOSE_REPORT.md`：五模块全量收官总报告（全数字由脚本从 JSON 生成）。
- `DECISION_TREE.md`：停靠点 1 预承诺决策树逐项核对。
- `MUSE_INDEPENDENT_REVIEW_PROMPT.md`：可直接复制给云端 Muse 的完整独立复验提示词。
- `runs/kaggle_batch15_20261214/`：全部正式结果 JSON、`ATTEMPT_LEDGER.jsonl` 与 `recompute_evidence/`（云端可独立重算脱敏 parquet）。
