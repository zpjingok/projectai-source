# Batch 1.5r2 (Stop-1R) 定量分流裁定记录

- **Stop-1R 建议分支（仅建议，无自动放行权限）**：`STOP_TEST_INVALID`
- **路线 2 净化后解冻资格（须下轮独立复验批准）**：`True`
- **H3 终审定性**：`INSUFFICIENT_TEST_INVALID`
- **Batch 1 法定终局（维持不变）**：`INSUFFICIENT_EVIDENCE_STOP`
- **GPU 消耗**：`0.0000h`
- **工程硬门失败项**：`[]`
- **裁定依据**：Pair-specific standardized 64D trajectory V5=58.38% < 65.0% on V4 symmetric triplets; A'' test is physically non-identifiable under vec5<=0.15 lock -> retire A'' and pivot to P2-B2.

## Stop-1R 门禁核对表（V4/V5 对称三元组 + 保守聚类稳健 Bootstrap）
| 判定指标 | 实测值 | 相对 S0 增量 (保守 95% CI 下界) | 门槛 | 状态 |
|---|---:|---:|---|---|
| V4 对称三元组末棒基线 `S0` | 51.69% | — | 如实报告，零调参 | RECORDED |
| `V4` (224D 中心化+标准化) | 54.37% | +2.69pp (lb `+0.03pp`) | `>=68%` 且下界 `>+10pp` | NO |
| `V5` (64D 配对专属中心化+标准化) | 58.38% | +6.69pp (lb `+3.62pp`) | `<65%` 考题失效；`>=68%` 且下界 `>+10pp` 考题有效 | INVALID |
| `S2` (M3 冻结 112D 偶，3 种子均) | 51.74% | +0.05pp (lb `-3.06pp`) | 弱门槛 `<60%` 或下界 `<=+3pp` | WEAK |
| `S3` (M3 冻结 128D 对齐，3 种子均) | 52.49% | +0.81pp (lb `-2.26pp`) | 救援 `>=68% & lb>+10pp`；弱 `<60% or lb<=+3pp` | WEAK |
| `W1-full W128` (194D) | 57.40% | +5.71pp (lb `+2.93pp`) | `>=70%` 且 `>=+10pp` | FAIL |
| `W1_pair_scoped W128` (配对局部白盒) | 66.21% | +14.52pp (lb `+11.28pp`) | `>=70%` 且 `>=+10pp` | FAIL |
| `W1-no-order W128` (全局无次序 143D) | 54.02% | +2.33pp (lb `-0.53pp`) | 保守 95% CI 下界 `>+3.0pp` | FAIL |
| `W1_no_order_pair_scoped W128` (配对无次序) | 56.06% | +4.38pp (lb `+1.12pp`) | 同步披露（防自证细粒度对照） | FAIL |
| `P2-B1` 非线性探针 `Pre - Init >= +5pp` | `False` | D1 max `+1.27pp` / V4 max `+1.01pp` | 须 `<+5pp` 确认编码器弱 | OK_WEAK |
