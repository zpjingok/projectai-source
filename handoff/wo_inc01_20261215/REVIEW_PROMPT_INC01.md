# WO-INC-01 (`wo_inc01_20261215`, Stop-INC01) 独立交叉复验与最终裁决请求

你是独立定量审查员。请对 Antigravity 完成的 `wo_inc01_20261215`（零 GPU 增量交易信息验收实验）执行代码级与算术级独立复验。严禁仅凭总结报告判定通过。

1. 核验入口：
- 仓库：`zpjingok/projectai-source`
- 分支：`codex/wo-inc01-zero-gpu`
- 基线 SHA（工单 A `batch15_r2` 只读冻结终点）：`d624b6643d30f7b6a22ec5c567630c4bca60b003`
- 本轮完整代码与结果提交 SHA：`3e9ab764a3aa4a5f4d75eb6894dc0b4e80a8c549`（分支顶端 `HEAD` 相对该提交仅同步刷新 `FREEZE_INC01.json` 中 `code_inc01_sha256` 8/8 哈希、补齐 Python 3.11 模块点号 `unittest` 写法并归档 Stop-1R 裁决书，对全部 `.py` 源码、结果 JSON、重算 Parquet 与双账本 0 改动）
- 协议与报告：`handoff/wo_inc01_20261215/{PROTOCOL_INC01.json, FREEZE_INC01.json, INC01_DECISION_MATRIX.md, WO_INC01_CLOSE_REPORT.md}`
- 结果与脱敏重算证据：`runs/wo_inc01_20261215/` 与 `runs/wo_inc01_20261215/recompute_evidence_inc01/`

2. 必跑复验动作：
(a) 核验 `git diff d624b6643d30f7b6a22ec5c567630c4bca60b003..HEAD`（及 `..3e9ab764a3aa4a5f4d75eb6894dc0b4e80a8c549`）对旧 `foundation_v2/r3/r4`、`batch1`、`batch15`、`batch15_r2`、`handoff/kaggle_*`、`runs/kaggle_*` 零改动，且 `runs/evolution_ledger.jsonl` 前 305 行（含 trial 1..396，SHA256 `d645173ffbd192d76deaadee95c097a42dc7bfc4778d0cf584ac10c0ba16e3b6`）逐字节未变；
(b) 使用 `git archive HEAD`（或 `3e9ab764a3aa4a5f4d75eb6894dc0b4e80a8c549`）导出至全新空目录，在零本地未入库资产条件下运行：
  - `PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" PYTHONPATH="$CLEAN_DIR" python -m quant_lib.self_learner.kaggle_seq.wo_inc01.cloud_recompute_verify_inc01 --repo-root "$CLEAN_DIR"`
  - `(cd "$CLEAN_DIR" && PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" PYTHONPATH="$CLEAN_DIR" python -m unittest -v quant_lib.self_learner.kaggle_seq.wo_inc01.test_wo_inc01)`（Python 3.11/3.12 通用模块点号路径；验证含 `Control-P1` 内存沙盒正对照与 5 类反篡改必败负例，要求 `FAIL=0, errors=0, skipped=0`）；
(c) 逐项核查 `inc01_fold_purge_and_wave_proof.parquet` 的三重 Purge（结果截止、自然波零交集、128 棒感受野隔离）与跨周期自然波连通分量等权口径，以及 `2024 already_viewed` 零渗入；
(d) 逐项审查 4 大校准门（`Control-N1` 规则非线性复述、`Control-N2` 随机初始化、`Control-N3` 200 次 30d 日历块置换、`Control-P1` 内存沙盒正对照）与 3 大主队列（`D1 / A2 / B2`，`A1` 仅作非投票附录）的 6 级嵌套结果、Holm-Bonferroni 校正、防品种捷径/跨年稳健性及固定 Top-30% 逐事件 1 换 1 置换与 `M_orth` 物理对账；
(e) 基于 Stop-INC01 预承诺决策矩阵给出唯一正式工程验收等级、统计证据定性与后续路径裁决（是否停止当前 Batch 1 编码器配置后续投入，并确认未越权否决路线 3 全 K 线开放发现）。
