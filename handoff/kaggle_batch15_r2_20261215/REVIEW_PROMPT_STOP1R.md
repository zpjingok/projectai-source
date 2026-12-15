# Batch 1.5r2 (Stop-1R) 独立交叉复验与分流裁决请求

你是独立定量审查员。请对 Antigravity 完成的 `kaggle_batch15_r2_20261215`（Branch 0 单因素修复、有效样本量审计、H1-H3 修订与补证、W2-B v2 跨年边界净化及洁净导出复验增强）执行代码级与算术级独立复验。严禁仅凭总结报告判定通过。

1. 核验入口：
- 仓库：`zpjingok/projectai-source`
- 分支：`codex/batch1-5-r2-branch0-repair`
- 基线 SHA：`d114684a5d9d1b37af34e7baf4e4da494995f02d`
- 本轮完整结果提交 SHA：`c174336be40c3b4fe2001ba34bcc22d51aa6c0a3`
- 协议与报告：`handoff/kaggle_batch15_r2_20261215/{PROTOCOL_R2.json, FREEZE_R2.json, BATCH15_R2_CLOSE_REPORT.md}`
- 结果目录：`runs/kaggle_batch15_r2_20261215/`

2. 必跑复验动作：
(a) 核验 `git diff d114684a5d9d1b37af34e7baf4e4da494995f02d..c174336be40c3b4fe2001ba34bcc22d51aa6c0a3` 对旧 `foundation_v2/r3/r4`、`batch1`、`batch15`、`runs/kaggle_batch15_20261214` 零改动，且 `runs/evolution_ledger.jsonl` 前 295 行（含 trial 1..386，SHA256 `73d53d8970562a03ce5d224c6cbe283f9de93960fe40c37fc0a614cc61ec66d9`）只读未变；
(b) 使用 `git archive c174336be40c3b4fe2001ba34bcc22d51aa6c0a3` 导出至全新空目录，在零本地未入库资产条件下运行 `cloud_recompute_verify_r2`、`test_batch15_r2.py`（含 5 类反篡改必败负例）与 Block F 14 项核心单测（实际路径：`quant_lib/self_learner/phase3_atlas/tests/test_context_extension_f.py` 与 `test_context_extensions.py`），逐项区分 `RECOMPUTED_PASS / ARTIFACT_ONLY / LOCAL_REQUIRED / FAIL`；
(c) 审查 `V0 -> V1a/V1b -> V2 -> V3 -> V4 -> V5` 单因素消融是否严格无跳步，`V4` 对称三元组是否存在任何后验凑 `S0≈50%` 调参，`BS_GLOBAL_CAL30D / BS_3WAY_SYM30D` 保守置信区间下结论是否稳健；
(d) 审查 `W2-B v2` 是否 100% 校验 `ohlc_w128_sha16` 且将 `H8/16/32/48` 与 `E1/L1-L4` 所有跨 `2024-01-01 00:00:00 (1704067200)` 的结果严格移出 `LE_2023_STRICT`；
(e) 基于 Stop-1R 定量门禁给出唯一正式下一阶段分流裁决，以及是否解冻路线 2 蒸馏数据准备、是否永久封存当前 Batch 1 编码器。
