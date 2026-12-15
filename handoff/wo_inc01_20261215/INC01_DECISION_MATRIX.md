# WO-INC-01 (`wo_inc01_20261215`) 事前冻结门禁决策矩阵

- **最终法定裁决（Stop-INC01，无自动执行权限）**：`PIPELINE_INVALID`
- **裁决依据**：Hard engineering or calibration control gate failed: ['calibration_controls:FAIL']
- **上游不可篡改终局**：Batch 1 `Holm90 = INSUFFICIENT_EVIDENCE_STOP`；Batch 1.5r2 `Stop-1R = STOP_TEST_INVALID`
- **工程与校准硬门失败项**：`['calibration_controls:FAIL']`
- **GPU 消耗**：`0.0000h`

## 3 大主队列双门联锁与稳健性核对表（主读出器 `BlockRidgeLR`，自然波等权，Holm-Bonferroni 跨 3 队列校正）
| 主队列 | 评测折 | `(T+M)-T` ΔAUC (Holm 保守下界 / p_holm) | Top-30% 增量 (保守下界) | L1+L2 停滞变化 | 预训练归因 `(T+M)-(T+I)` ΔAUC / Top30 (下界) | 门 1 / 门 2 / 门 3 |
|---|---|---|---:|---:|---|---|
| `Cohort_D1_MA10_20` | 2020-2023 | +0.0032 (lb `-0.0083` / p `0.8051`) | +0.26pp (`-2.03pp`) | — | +0.0048 (`-0.0078`) / +0.18pp (`-2.09pp`) | FAIL / FAIL / FAIL |
| `Cohort_W2_A2_SB1_MainTF` | 2020-2023 | -0.0008 (lb `-0.0126` / p `1.0000`) | -0.29pp (`-2.47pp`) | -0.40pp | -0.0047 (`-0.0168`) / -0.49pp (`-2.77pp`) | FAIL / FAIL / FAIL |
| `Cohort_W2_B2_Evo2A_MainTF` | 2021-2023 | -0.0102 (lb `-0.1066` / p `1.0000`) | -4.63pp (`-17.76pp`) | -4.47pp | +0.0045 (`-0.0758`) / -0.85pp (`-12.17pp`) | FAIL / FAIL / FAIL |
