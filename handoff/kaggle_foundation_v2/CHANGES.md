# v2差异清单

新增源码：
- `quant_lib/self_learner/kaggle_seq/foundation_v2/RUN_REGISTRY.jsonl`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/__init__.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/adapter.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/adapter_smoke.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/amend_protocol.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/audit.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/common.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/event_b0.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/freeze.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/inner.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/ledger.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/report.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/statistics.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/test_repair.py`
- `quant_lib/self_learner/kaggle_seq/foundation_v2/verify.py`

新增产物：
- runs/kaggle_foundation_v2/ 下所有协议版本、freeze、模型参数、OOF、特征事件表、审计、测试、失败日志及报告。
- handoff/kaggle_foundation_v2/ README/ACCEPTANCE/PROTOCOL r1与protocol_r2/FREEZE/CHANGES。

项目文档与账本：
- NOW.md、handoff/README.md、shotcut/conversations/2026-12-13_kaggle_foundation_v2.md。
- runs/evolution_ledger.jsonl 只追加本轮新条目。

未改：v1任一产物/源码、WO04、现役model.py、core_v1、旧事件表与原始行情。
