# 会话纪要：WO-INC-01 (`wo_inc01_20261215`) 零 GPU 增量交易信息验收实验（Stop-INC01）

- **日期**：2026-12-15
- **仓库与分支**：`zpjingok/projectai-source`，新分支 `codex/wo-inc01-zero-gpu`（从工单 A 只读冻结终点 `d624b6643d30f7b6a22ec5c567630c4bca60b003` 切出）
- **上游不可篡改边界**：Batch 1 `Holm90 = INSUFFICIENT_EVIDENCE_STOP`、Batch 1.5r2 `Stop-1R = STOP_TEST_INVALID`；`foundation_v2/r3/r4`、`batch1`、`batch15`、`batch15_r2`（167 个只读跟踪文件）与 `runs/evolution_ledger.jsonl` 前 305 行（`trial 1..396`，SHA256 `d645173ffbd192d76deaadee95c097a42dc7bfc4778d0cf584ac10c0ba16e3b6`）零改动。
- **GPU 实际消耗**：`0.0000h`（纯 CPU，`CUDA_VISIBLE_DEVICES=""`，`torch.set_num_threads(2)`，零权重重训/微调，零策略 PnL 回测）。
- **Stop-INC01 法定裁决**：**`PIPELINE_INVALID`**（严格忠实于开工前冻结 `PROTOCOL_INC01.json` 门禁，未事后放宽；唯一触发项为 `Control-N3` 字面 `median(|ΔAUC|) <= 0.003` 触及有限样本方差物理下界，而保守 95% CI 假阳性率全部通过且全部 3 大主队列 + A1 附录实质增量为零或负，指向停用当前 Batch 1 编码器配置、不否决路线 3）。

---

## 1. 锁定口径、对账与账本记录（`trial 397..403`）

1. **`W2-B v2` 逐行严格结果缓存（Section 0.2）**：工单 A 仅落盘汇总 JSON；本轮只读调用 `batch15_r2` 逻辑生成 `runs/wo_inc01_20261215/local_cache/w2b_v2_strict_outcomes.parquet`（122252 行，SHA256 `688a879e3eefcaa674373829a857acb359c2066fafb6fb4b5f2b8d184c70b763`），与 `W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json` 在 3 池严格计数与 H32 均值上误差 **`0.0`**（100.00% 一致）；200 条随机封存 `M3` CPU 重算抽检 3 种子最大误差 `5.72e-6 < 1e-5`。
2. **队列事实核对**：
   - `Cohort_D1_MA10_20`：仓库实存 3 品种（`CZCE.FG, CZCE.MA, CZCE.OI`，6 文件，10969 总事件，2023 折剔除 3 条跨 2024 尾部事件；4336 样本外事件 / 2342 跨周期自然波）。
   - `Cohort_W2_A2_SB1_MainTF`：10 品种，10656 样本外事件 / 1175 跨周期自然波（2020–2023 4 折 OOF）。
   - `Cohort_W2_B2_Evo2A_MainTF`：10 品种，因 `<=2019` 独立自然波为 `179 < 300`，自动启用 `<=2020` 首折训练与 `2021–2023` 3 折 OOF（202 样本外事件 / 195 跨周期自然波）。
   - `Cohort_W2_A1_SB1_ShortTF`（非投票附录）：10 品种，44458 样本外事件 / 2891 跨周期自然波（2020–2023 4 折 OOF）。
3. **双账本透明记账（`trial 397..403`）**：`397` 协议冻结；`398` 特征与 `W2-B v2` 缓存构建（1809.97 秒）；`399` 如实记录初版 `float64` 证明文件 `32.17 MB > 25 MB` 触发体积硬门（`FAILED_SIZE_CAP`）；`400` 切换 `float32 + category + zstd15` 压缩至 `21.10 MB <= 25 MB`（零科学协议改动）；`401` 全量结算与决策裁定；`402` 重算器反篡改负例快停排序与报告校准根因说明补充；`403` 冻结核验对篡改损坏 JSON 优雅返回 `FAIL`（零科学协议改动）。

---

## 2. 核心实测结论

### 2.1 4 大强制校准门（精确根因拆解）
- **`Control-N1`（规则非线性复述 `P_paraphrase`）**：3 大主队列在 `BlockRidgeLR` 与 `RegHistGBDT` 下均零虚假增量（D1 `+0.0039 [-0.0022, +0.0096]`、A2 `+0.0047 [-0.0037, +0.0126]`、B2 `-0.0014 [-0.0699, +0.0610]`，全部 `|Δ| < 0.010` 且 CI 含 0；D1/A2 `P_only` 为 `0.5309 / 0.5253 > 0.515`，B2 因 `T_only = 0.5052` 自身近随机故 `P_only = 0.4803`）。
- **`Control-N3`（200 次 30d 日历块标签置换）**：
  - 保守 95% CI 假阳性率全部通过（D1 `3.5%`、A2 `5.5%`、B2 `5.5%`，全部 `<= 7.5%`；单侧正假阳性率 `1.0% / 2.5% / 0.0%`）；
  - 零偏均值在 D1（`+0.000019`）与 A2（`-0.000039`）精确为零；
  - 唯一未通过项为字面冻结的 `median(|ΔAUC|) <= 0.003`（D1 `0.00461`、A2 `0.00464`、B2 `0.03601`），根因是零均值分布绝对值中位数受有限样本抽样标准误物理下界 `0.6745 * SE` 约束（如 B2 仅 202 样本不可能 `<= 0.003`），非流水线前视或偏差；按冻结纪律未事后改门，仍忠实输出 `PIPELINE_INVALID` 交独立审查员复核。
- **`Control-P1`（内存沙盒正对照）**：仅在 `test_wo_inc01.py` 内存执行，检出 `ΔAUC >= +0.025` 且保守 95% CI 下界 `> +0.015`。

### 2.2 6 级嵌套增量、稳健性与 1 换 1 置换对账（自然波等权主口径）
- **`BlockRidgeLR` 主读出器 `(T+M) - T` 与 `(T+M) - (T+I)`**：
  - `Cohort_D1_MA10_20`：`T 0.5202 -> T+M 0.5233`（`ΔAUC +0.0032`，Holm 下界 `-0.0083`，`p_holm = 0.805`；Top-30% `+0.26pp`；`T+M - (T+I) = +0.0048`；`T+M - (R+B0) = -0.0007`；1/4 年为正；Leave-Top1-Symbol-Out `-0.0005`；1 换 1 置换 246 对净差 `+0.91pp`）。
  - `Cohort_W2_A2_SB1_MainTF`：`T 0.5180 -> T+M 0.5172`（`ΔAUC -0.0008`，Holm 下界 `-0.0126`，`p_holm = 1.000`；Top-30% `-0.29pp`；`T+M - (T+I) = -0.0047`；2/4 年为正；1 换 1 置换 570 对净差 `-1.23pp`，`Q_AI_UPGRADE 57.22%` 劣于 `Q_AI_VETO 58.46%`）。
  - `Cohort_W2_B2_Evo2A_MainTF`：`T 0.4817 -> T+M 0.4715`（`ΔAUC -0.0102`，Holm 下界 `-0.1066`，`p_holm = 1.000`；Top-30% `-4.63pp`；1 换 1 置换 34 对净差 `-8.08pp`）。
  - `Cohort_W2_A1_SB1_ShortTF`（附录）：`T 0.5528 -> T+M 0.5503`（`ΔAUC -0.0025`；`T+M - (T+I) = -0.0045`；1 换 1 置换 1758 对净差 `-4.45pp`）。
- **`RegHistGBDT` 辅读出器**：D1 `+0.0004 [-0.0120, +0.0142]`、A2 `-0.0044 [-0.0129, +0.0042]`、B2 `+0.0152 [-0.0270, +0.0574]`、A1 `+0.0009 [-0.0017, +0.0034]`，全部跨零。
- **实质结论**：3 大主队列门 1 / 门 2 / 门 3 共 9 项门禁 **0/9 通过**，即使将 `Control-N3` 修正为零偏口径 `|median(ΔAUC)| <= 0.003`，结论仍严格落入 `STOP_CURRENT_ENCODER_PARAPHRASE_OR_NOISE`（停止当前 Batch 1 编码器配置后续投入，同时不否决路线 3 全 K 线开放发现）。

---

## 3. 核心产物路径与下一步

- **代码包**：`quant_lib/self_learner/kaggle_seq/wo_inc01/`（8 个 `.py` 模块）
- **交接目录**：`handoff/wo_inc01_20261215/{PROTOCOL_INC01.json, FREEZE_INC01.json, INC01_DECISION_MATRIX.md, WO_INC01_CLOSE_REPORT.md, README.md, REVIEW_PROMPT_INC01.md}`
- **结果与脱敏重算证据**：`runs/wo_inc01_20261215/` 与 `recompute_evidence_inc01/`（`21.10 MB <= 25 MB`）
- **下一步动作**：完成洁净 `git archive` 全量重算与 13 项正负例单测，推送 `origin/codex/wo-inc01-zero-gpu`，停靠 Stop-INC01 交由独立审查员复验裁决。
