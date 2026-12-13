# v3 变更清单

## 源码

- `quant_lib/self_learner/kaggle_seq/finish_v3/__init__.py`：v3 新文件。
- `quant_lib/self_learner/kaggle_seq/finish_v3/build.py`：v3 新文件。
- `quant_lib/self_learner/kaggle_seq/finish_v3/candidate_dataset.py`：v3 新文件。
- `quant_lib/self_learner/kaggle_seq/finish_v3/common.py`：v3 新文件。
- `quant_lib/self_learner/kaggle_seq/finish_v3/phase.py`：v3 新文件。
- `quant_lib/self_learner/kaggle_seq/finish_v3/report.py`：v3 新文件。
- `quant_lib/self_learner/kaggle_seq/finish_v3/test_repair.py`：v3 新文件。
- `quant_lib/self_learner/kaggle_seq/finish_v3/verify.py`：v3 新文件。
- `quant_lib/self_learner/kaggle_seq/train.py`：仅弃用说明与警告。

- `quant_lib/self_learner/kaggle_seq/finish_v3/RUN_REGISTRY.jsonl`：本轮修复登记。

## 新产物

- `runs/kaggle_batch0_finish_v3/aligned/`：56 Parquet。
- `runs/kaggle_batch0_finish_v3/upload_candidate/`：279 NPZ + manifest。
- 新运行目录中的 reconciliation JSON、内容哈希多重集、保留性快照、测试日志/JSON、REPORT.md。
- 新运行目录 Mac 本地敏感映射子目录（不列示内容、不进候选）。

## 文档

- `handoff/kaggle_batch0_finish_v3/README.md`
- `handoff/kaggle_batch0_finish_v3/ACCEPTANCE.md`
- `handoff/kaggle_batch0_finish_v2/README.md`
- `handoff/kaggle_batch0_finish_v2/ACCEPTANCE.md`
- `handoff/README.md`
- `NOW.md`
- `shotcut/conversations/2026-12-12_kaggle_batch0_finish_v3.md`

三个受保护旧运行目录原样保留。v2 handoff 仅补明确勘误与证据限定，历史运行报告不改。源码没有越过 kaggle_seq/。
