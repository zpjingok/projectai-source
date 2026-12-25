# Batch 1.5 停靠点 1 预承诺决策树裁定记录

- **建议分流分支（仅建议，无自动放行权限）**：`BRANCH_0_TEST_REPAIR_NEEDED`
- **裁定依据**：Positive control S1=0.5835 < 0.60; investigate test construction before judging encoders.
- **Batch 1 法定终局（保持原样）**：`INSUFFICIENT_EVIDENCE_STOP`
- **工程硬门失败项**：`[]`
- **未决灰区标记**：`[]`

## 逐项门槛核对表
| 指标 | 实测值 | 决策树门槛 | 状态 |
|---|---:|---|---|
| 正对照 `S1`（近 32 棒有向斜率轨迹）宏平均胜率 | 58.35% | `>=68%`（`<60%` 修测试，`60-68%` 灰区 0） | FAIL/GREY |
| 方向统一末棒基线 `S0`（83D）宏平均胜率 | 54.21% | 预期接近 50% | OK |
| `S2`（M3 冻结 112D 偶，3 种子均）宏平均 / 相对 S0 | 52.49% / -1.72pp | 分支 3 弱门槛 `<58%` 或 `<+5pp` | — |
| `S3`（M3 冻结 128D 方向对齐，3 种子均）宏平均 / 相对 S0 | 53.51% / -0.69pp | 分支 1/2 `>=62%` 且 `>=+8pp`；分支 3 `<58%` 或 `<+5pp` | WEAK_B3 |
| `W1-full`（W128 完整白盒 194D）宏平均 / 相对 S0 | 59.35% / +5.15pp | 分支 3 `>=70%` 且 `>=+10pp` | FAIL |
| `W1-no-order`（W128 剔除全部拐点年龄/冲量/次序 143D）宏平均 / 相对 S0 | 56.06% / +1.85pp | 防自证对照披露 | RELIED_ON_ORDER_ENCODING |
| `W1-pair-masked`（仅剔被测线对次序）宏平均 | 56.27% | 防自证补充对照 | — |
| M3 128D SVD99 `Jaccard@20` / `CKA` | 0.1765 / 0.7084 | 分支 1 `Jaccard@20 >= 0.25` | FAIL |
| M3 128D SVD99 跨种子 `KMeans32 ARI` / `Ward32 ARI` | 0.1748 / 0.0526 | 分支 1 `>=0.50` | FAIL |
| M3 128D SVD99 单编码器 20-init 内在 `ARI` | 0.3530 | 分支 2 `<0.45` | UNSTABLE_LT_045 |
| M3 128D SVD99 `NMI(Cluster, Symbol×TF)` | 0.1855 | 分支 1 `<=0.25` | PASS |

## 防自证特别披露
- `W1_self_proof_caveat_active = False`：若仅 `W1-full` 达标而 `W1-no-order` 未达标，结论严格限定为「白盒显式编码可无损复现拐点次序定义」，不得宣称已独立证明人类形态识别能力。
