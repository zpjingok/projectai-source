# Batch 1 全量收官独立复验与 Batch 2 准入裁决提示词

请以独立复验审查员身份（严禁客套、零捧哏、直接列事实与反例），对仓库 `zpjingok/projectai-source` 分支 `codex/batch1-stage1-zeroatr-checkpoint`（以分支最新收官提交 SHA 为准）的 Batch 1 r4 全量收官产物执行独立闭环复验，并对 **Batch 1 终审等级** 与 **Batch 2 开放发现四道准入门** 给出正式裁决。

## 一、核心产物路径清单
- 总报告：`handoff/kaggle_batch1_20261213/BATCH1_CLOSE_REPORT.md`
- 运行编排追加说明：`handoff/kaggle_batch1_20261213/CLARIFICATIONS.md`
- 冻结 r4 协议：`handoff/kaggle_batch1_20261213/protocol_r4/PROTOCOL.json`（SHA256 `9d3ef0b3a375af4711b25cf89f200fb791ffe3f9937f7d4cf928cd46b0b59a12`）
- 新增双卡编排与审计代码：`quant_lib/self_learner/kaggle_seq/batch1/{arm_worker_r4.py,paired_session_kernel_r4.py,generate_paired_sessions_r4.py,audit_arm_r4.py,verify_paired_local_r4.py,run_cloud_session_r4.py,check_session1_quota_r4.py,diagnostics_temporal_r4.py,finetune_and_holm90_r4.py,report_batch1_close_r4.py}`
- 双账本：`runs/evolution_ledger.jsonl` 与 `runs/kaggle_batch1_20261213/ATTEMPT_LEDGER.jsonl`（Batch 1 试次 `trial 346..371`）
- 云端 9 臂权重与审计证据：`runs/kaggle_batch1_20261213/first_arm_download/`、`runs/kaggle_batch1_20261213/paired_sessions/session{1..4}_a*/`、`runs/kaggle_batch1_20261213/arm_audits/{M0,M1,M3}_seed{17,43,89}_audit_r4.json`、`runs/kaggle_batch1_20261213/session1_quota_projection_r4.json`
- 18 次本地微调与 Holm90 结算：`runs/kaggle_batch1_20261213/finetune_r4/{M0,M1,M3}_{B1,B2}_seed{17,43,89}/`、`runs/kaggle_batch1_20261213/HOLM90_FINAL_SETTLEMENT.json`
- 任务三时序与几何诊断：`runs/kaggle_batch1_20261213/temporal_diagnostics_r4.json`
- `threads=3` 插曲留存现场：`runs/kaggle_batch1_20261213/finetune_r4_threads3_incident/M3_B1_seed17/`（`trial 360`）

## 二、关键实测指标摘要（请从原始 JSON/权重独立复算核对）
- **云端预训练与配额**：9 臂全过审计 1–8，累计官方 GPU 配额 `22048.559s`（`6.1246h`，`< 20h` 上限，无层裁剪）。
- **Holm90 一次性结算**：家族 `90` 项（实测 `9` 项，未跑 `81` 项 `p=1`），`20,000` 次波段分层 bootstrap（seed `20261213`，有效双类 `20000/20000`），冻结 B0 `18D+84D` pooled AUC = `0.513990`（`n=5457`，`2024 already_viewed`）。
  - `M0`：`B1-B0 = -0.006311`（Holm p=`1.0000`），`B2-B0 = -0.002438`（Holm p=`1.0000`），**`B2-B1 = +0.003873`**（95% CI `[-0.014136, +0.022264]`，Holm p=`1.0000`）
  - `M1`：`B1-B0 = -0.003673`（Holm p=`1.0000`），`B2-B0 = -0.008867`（Holm p=`1.0000`），**`B2-B1 = -0.005194`**（95% CI `[-0.022960, +0.012600]`，Holm p=`1.0000`）
  - `M3`：`B1-B0 = -0.003130`（Holm p=`1.0000`），`B2-B0 = +0.002312`（Holm p=`1.0000`），**`B2-B1 = +0.005442`**（95% CI `[-0.011442, +0.022209]`，Holm p=`1.0000`）
  - **法定决策等级**：`证据不足停扩`（`INSUFFICIENT_EVIDENCE_STOP`）
- **跨种子几何预检（M3，4096 窗，SVD<=64D）**：Linear CKA 中位数 `0.7057`，Top-20 kNN Jaccard 中位数 `0.1765`，K=32 KMeans ARI 中位数 `0.1441`，NMI(品种×周期) 中位数 `0.1841`。

## 三、待独立复验核查清单
1. **红线与不可变证据链**：核对 `r3` 保护快照、`first_arm_kernel_v2.py` / `audit_first_arm_v2.py` / `PROTOCOL.json` / `B0_OOF` 是否 `0` 改动；核对 `2025/2026` 与 5 迁移品种（`IM, SH, lc, ao, br`）是否 `0` 读取；核对云端上传内容无事件标签与路径映射。
2. **双卡编排等价性与 9 臂逐张量核对**：核对 `arm_worker_r4.py` 与首臂冻结代码数学等价性、4 个远端拉回脚本与本地 staged SHA256 一致性、9 臂 `init.pt` / `pretrained.pt` 逐张量回执与审计 1–8 全通。
3. **18 次微调与 Holm90 独立复算**：抽检微调 `<=2019` 样本净化（`n=5,025`）、每折训练/测试 purge 与逐折端到端概率镜像误差 `<=1e-5`；从保存的 18 份 `oof.parquet` 独立重算 3 种子平均 OOF 与 `foundation_r3.gate.evaluate_family`（验证 matrix SHA256 与 Holm90 p 值、法定裁决等级）。核查 `trial 360`（`threads=3` fp32 漂移插曲）复现结论是否成立且无选择性掩盖。
4. **Batch 2 准入与分流裁决**：结合 Holm90 终审结果与任务三诊断（A' `z_even` 同末棒异过程胜率、B' 次序探针及奇/偶子空间分布、随机重排机械滞后基线、跨种子 CKA/Jaccard/ARI/NMI），裁决是否放行 Batch 2 开放发现聚类，或需先立项新假设/修订表征架构（严禁越级直接立项）。
