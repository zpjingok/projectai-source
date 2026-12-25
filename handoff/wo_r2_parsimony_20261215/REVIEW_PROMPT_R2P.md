# WO-R2-PARSIMONY-01 (`wo_r2_parsimony_20261215`, Stop-R2P1) 独立交叉复验与路线 2/3 分流裁决请求

你是独立定量审查员。请对 Antigravity 完成的 `wo_r2_parsimony_20261215`（零 GPU 路线 2 极简因果特征与维度稀释治理实验 + 路线 3 零 GPU 方法论重设计草案）执行代码级与算术级独立复验。

1. 核验入口：
- 仓库：`zpjingok/projectai-source`
- 分支：`codex/wo-r2-parsimony-zero-gpu`
- 上游只读终点：`codex/wo-inc01-zero-gpu` @ `558d1b445abc94ebd60358c22526818a8f0d9732`；归档基线 `ffd39f9b78e140a879545435e1165a8270309ca9`
- 本轮完整代码与结果提交 SHA：`48ac54c243e4416d79bea121abf9c8d81f0f8db4`（分支顶端 `HEAD` 相对该提交仅回填本提示词 SHA 与同步刷新 `FREEZE_R2P.json`，对全部 `.py` 源码、结果 JSON、重算 Parquet 与双账本 0 改动）
- 协议与报告：`handoff/wo_r2_parsimony_20261215/{PROTOCOL_R2P.json, FREEZE_R2P.json, R2P_DECISION_MATRIX.md, WO_R2_PARSIMONY_CLOSE_REPORT.md, ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md}`
- 结果与脱敏重算证据：`runs/wo_r2_parsimony_20261215/` 与 `runs/wo_r2_parsimony_20261215/recompute_evidence_r2p/`

2. 必跑复验动作：
(a) 核验 `git diff ffd39f9b78e140a879545435e1165a8270309ca9..HEAD` 对 `foundation_v2/r3/r4`、`batch1`、`batch15`、`batch15_r2`、`wo_inc01`、`handoff/kaggle_*`、`handoff/wo_inc01_*`、`runs/kaggle_*`、`runs/wo_inc01_*` 严格 0 改动；核验 `codex/wo-inc01-zero-gpu` 停留在 `558d1b445abc94ebd60358c22526818a8f0d9732`；核验 `runs/evolution_ledger.jsonl` 前 312 行（`trial 1..403`，SHA256 `751a769ad7e0f93e7285927cde72ca7695bcb5a5488a5f554c5843d8b85c439e`）逐字节未变；
(b) 使用 `git archive HEAD`（或 `48ac54c243e4416d79bea121abf9c8d81f0f8db4`）导出至全新空目录，在零本地未入库资产条件下运行：
  - `PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" PYTHONPATH="$CLEAN_DIR" python -m quant_lib.self_learner.kaggle_seq.wo_r2_parsimony.cloud_recompute_verify_r2p --repo-root "$CLEAN_DIR"`
  - `(cd "$CLEAN_DIR" && PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" PYTHONPATH="$CLEAN_DIR" python -m unittest -v quant_lib.self_learner.kaggle_seq.wo_r2_parsimony.test_wo_r2_parsimony)`（Python 3.11/3.12 通用模块点号路径；验证 0 `M3` / 0 `torch` 静态与运行隔离、纯因果特征镜像不变性、`Control-P1` 内存沙盒正对照与 5 类反篡改必败负例，要求 `FAIL=0, errors=0, skipped=0`）；
(c) 审查模块 1 `R` 拆解与宪法纯洁性审计（区分 `R_full` 中非镜像 `side` / 非 `D-75` 时钟 `session_oh` 与纯因果 `R_pure_plus_tf / R_pure_no_tf` 的贡献，并核查 `(品种×年×周期)` 层内提升）；
(d) 审查模块 2 高维稀释治理（`SingleC 624D` vs 两阶段偏置 `TwoStage_Offset` vs 11 块堆叠 vs `ElasticNet` vs 折内 `Top-5/10/15` vs `GBDT`）、模块 3 十个纯因果形态块扫描与 `H8/16/32/48` 多地平线检验、修正版 `Control-N3_v2`（`|median(ΔAUC)| <= 0.003` + 保守 FPR `<= 7.5%`），并重点复核第 4.2 节发现的 **`ATR14` 分母均值回归反例**（`TrainOnly_Top5_Pure` 在 `ATR14` 目标达 `0.5719`，切至慢 `ATR60` 分母即塌陷至 `0.5284` 且 `NoStall` 仅 `0.5139 < R_pure 0.5301`），裁定是否必须先修正路线 2 蒸馏目标分母再进入蒸馏；
(e) 审查 `ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md`（零 GPU 预注册设计草案）是否完整解决 Batch 1 `M3` 的相位平移敏感性与线性自相关/末端 K 线捷径问题且与 `W1` 白盒保持架构解耦，并给出 Stop-R2P1 最终裁决与下一步授权建议。
