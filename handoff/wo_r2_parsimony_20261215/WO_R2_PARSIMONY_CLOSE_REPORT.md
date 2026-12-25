# WO-R2-PARSIMONY-01 (`wo_r2_parsimony_20261215`) 零 GPU 路线 2 极简因果特征与维度稀释治理全量报告

- **Stop-R2P1 裁决**：`PIPELINE_INVALID`（`auto_execution_authority = false`；不越权否决路线 3）
- **隔离与上游冻结**：GPU 消耗 `0.0000h`（`torch_imported = False`，Batch 1 `M3` 权重 0 读取）；含 `wo_inc01` 在内全部上游只读跟踪文件 `193/193` 0 改动；双账本 `PASS`（`trial 404..408`，前 312 行基线 SHA256 `751a769a…` 逐字节未变）。

## 1. 模块 1：`R` 规则基线拆解与宪法纯洁性审计（`R2P_R_DECOMPOSITION_AND_PURITY.json`）
排查 `A2` 上 `R` 取得 `0.5395`（及 `A1` `0.5359`）的真实来源，剥离非镜像方向列（`side`）与非 `D-75` 时钟时段列（`session_oh`）：

| 队列 | `R_full` (含方向+时段) | `R_pure+TF` (纯 D-75 镜像) | `R_pure_noTF` (无周期) | 单因子：`TF` / `波动率` / `原生止损几何` / `方向` / `时段` | `R_pure+TF` 层内 `(品种×年×周期)` AUC / Top-30% 提升 |
|---|---:|---:|---:|---|---|
| `Cohort_W2_A2_SB1_MainTF` | 0.5462 | **0.5442** | 0.5419 | 0.4796 / 0.5404 / 0.4804 / 0.4944 / 0.4907 | 0.5734 / +6.89pp |
| `Cohort_W2_B2_Evo2A_MainTF` | 0.4369 | **0.4670** | 0.4568 | 0.4195 / 0.4186 / 0.4135 / 0.4351 / 0.3969 | 0.5438 / +17.04pp |
| `Cohort_W2_A1_SB1_ShortTF` | 0.5425 | **0.5437** | 0.5306 | 0.5134 / 0.5303 / 0.4980 / 0.4975 / 0.4948 | 0.5598 / +6.12pp |

去因子消融（在 `R_full` 中分别剔除时段 / 方向 / 周期后的波权 AUC 变化）：
- `Cohort_W2_A2_SB1_MainTF`：去时段 `+0.0013`｜去方向 `-0.0015`｜去周期 `-0.0009`｜`R_pure+TF - R_full` = `-0.0019` `[-0.0137, +0.0103]`。
- `Cohort_W2_B2_Evo2A_MainTF`：去时段 `+0.0442`｜去方向 `-0.0327`｜去周期 `+0.0064`｜`R_pure+TF - R_full` = `+0.0301` `[-0.0374, +0.1054]`。
- `Cohort_W2_A1_SB1_ShortTF`：去时段 `+0.0003`｜去方向 `+0.0009`｜去周期 `-0.0122`｜`R_pure+TF - R_full` = `+0.0011` `[-0.0008, +0.0031]`。

## 2. 模块 2：高维稀释治理（`SingleC 624D` vs 两阶段偏置 vs 稀疏/简约因果选择）（`R2P_DILUTION_GOVERNANCE_RESULTS.json`）
| 队列 | `R_pure+TF` | 624D 单 `C` (`T624`) | 两阶段偏置 `R_full+613D` | 两阶段偏置 `R_pure+613D` | 11 块两阶段堆叠 | ElasticNet 稀疏 | 折内 Top-5 / Top-10 / Top-15 | GBDT 纯 46D / 全 624D | 2024 观测 `R_pure -> Top10` |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| `Cohort_W2_A2_SB1_MainTF` | 0.5442 | 0.5133 | 0.5124 | 0.5165 | 0.5385 | 0.5549 | 0.5719 / 0.5598 / 0.5587 | 0.5530 / 0.5261 | 0.5121 -> 0.5317 |
| `Cohort_W2_B2_Evo2A_MainTF` | 0.4670 | 0.4728 | 0.4881 | 0.4920 | 0.4864 | 0.5211 | 0.4739 / 0.4803 / 0.5003 | 0.5179 / 0.4792 | 0.5042 -> 0.5429 |
| `Cohort_W2_A1_SB1_ShortTF` | 0.5437 | 0.5636 | 0.5585 | 0.5573 | 0.5689 | 0.5729 | 0.5701 / 0.5676 / 0.5697 | 0.5698 / 0.5628 | 0.5522 -> 0.5847 |

## 3. 模块 3：10 个宪法纯洁因果形态块单块扫描与多地平线（`H8/16/32/48`）检验（`R2P_BLOCK_AND_MULTIHORIZON_AUDIT.json`）
| 形态块 | A2 单块 AUC | A2 `R_pure+块` 相对 `R_pure` 增量 [保守 CI] | A1 单块 AUC | A1 `R_pure+块` 增量 [保守 CI] |
|---|---:|---|---:|---|
| `K_phys` | 0.5388 | -0.0084 [-0.0290, +0.0116] | 0.5641 | +0.0171 [+0.0053, +0.0285] |
| `S_compact_16D` | 0.5126 | -0.0276 [-0.0446, -0.0112] | 0.5389 | -0.0007 [-0.0126, +0.0108] |
| `T_compact_14D` | 0.5151 | -0.0269 [-0.0437, -0.0116] | 0.5414 | +0.0007 [-0.0108, +0.0116] |
| `W1_block_a_kin` | 0.5176 | -0.0223 [-0.0384, -0.0068] | 0.5323 | -0.0051 [-0.0166, +0.0067] |
| `W1_block_a_subwave` | 0.4818 | -0.0241 [-0.0412, -0.0070] | 0.5181 | -0.0121 [-0.0251, +0.0010] |
| `W1_block_a_timing` | 0.5152 | -0.0280 [-0.0461, -0.0128] | 0.5369 | -0.0043 [-0.0150, +0.0062] |
| `W1_block_b_order` | 0.4952 | -0.0268 [-0.0428, -0.0118] | 0.5180 | -0.0128 [-0.0222, -0.0028] |
| `W1_block_c_rail` | 0.4973 | -0.0242 [-0.0421, -0.0085] | 0.5512 | +0.0101 [-0.0027, +0.0232] |
| `W1_block_d_fan` | 0.5379 | -0.0195 [-0.0368, -0.0028] | 0.5571 | +0.0125 [+0.0018, +0.0227] |
| `W1_block_f_exitwin` | 0.5134 | -0.0256 [-0.0421, -0.0100] | 0.5422 | +0.0016 [-0.0089, +0.0121] |

A2 主池关键模型在 `H8 / H16 / H32 / H48` 四地平线 Top-30% 平均净推进提升（相对全池均值，单位 ATR14）：
- `R_full`：H8 `+0.072`｜H16 `+0.143`｜H32 `+0.266`｜H48 `+0.435` ATR
- `R_pure_plus_tf`：H8 `+0.061`｜H16 `+0.104`｜H32 `+0.200`｜H48 `+0.322` ATR
- `SingleC_T624`：H8 `+0.016`｜H16 `+0.030`｜H32 `+0.102`｜H48 `+0.091` ATR
- `TwoStage_Offset_Rpure_T624`：H8 `+0.015`｜H16 `+0.054`｜H32 `+0.114`｜H48 `+0.210` ATR
- `TwoStage_BlockStack_Pure11`：H8 `+0.098`｜H16 `+0.133`｜H32 `+0.238`｜H48 `+0.374` ATR
- `TrainOnly_Top10_Pure`：H8 `+0.087`｜H16 `+0.137`｜H32 `+0.303`｜H48 `+0.456` ATR

## 4. 模块 4：修正版零假设校准门 `Control-N3_v2` 与 `ATR14` 分母均值回归风险审计（`R2P_CALIBRATION_AND_ROBUSTNESS.json`）
- **`Control-N3_v2` 总体状态**：**`FAIL`**（200 次 `(symbol, 30d)` 跨品种块置换，检验位置无偏 `|median(ΔAUC)| <= 0.003` 与保守 95% CI FPR `<= 7.5%`）
- `Compact46_minus_Rpure`：带符号中位偏差 `+0.003649`、均值偏差 `+0.004033`、保守 95% 双侧 FPR `5.0%`（单侧正 `4.0%`）、零假设品种基率相关 `-0.141` → **`FAIL`**
- `Top10_minus_Rpure`：带符号中位偏差 `+0.001582`、均值偏差 `+0.001663`、保守 95% 双侧 FPR `4.5%`（单侧正 `2.5%`）、零假设品种基率相关 `+0.204` → **`PASS`**

### 4.2 关键反例警示：`ATR14` 分母均值回归检验（`NetAdvance_ATR60 = NetAdvance_ATR14 * ATR14/ATR60` 与 `NoStall` 生存率）
> **核心工程警告（禁止越级晋升）**：虽然 `TrainOnly_Top5_Pure` 满足 `PROTOCOL_R2P.json` 事前针对 `ATR14` 目标设定的全部 5 项门禁（`AUC = 0.5719`），但其 5 个折内首选特征前 2 位每年均锁定为 `-K_phys__atr_ratio_14_60`（`-0.12..-0.15`）与 `-log_atr14_close`（`-0.08..-0.10`）。一旦将目标分母由快波动率 `ATR14` 替换为慢波动率 `ATR60`（同基率 `58.98%`、同均值 `2.799`）或检验 `L1+L2` 早衰规避（`NoStall`），`TrainOnly_Top5_Pure` 的超额优势几乎完全塌陷，证实其 `+2.77pp` 主要源于压缩 `ATR14` 回归 `ATR60` 的**分母波动率均值回归效应**，而非方向性形态 Alpha：

| A2 模型 | `AUC (ATR14 目标)` | `AUC (ATR60 慢分母)` | `AUC (NoStall 避早衰)` | Top-30% 净推进提升 (`ATR14` / `ATR60`) |
|---|---:|---:|---:|---|
| `R_full` | 0.5462 | 0.5262 | 0.5361 | `+0.266` / `+0.065` |
| `R_pure_plus_tf` | 0.5442 | 0.5259 | 0.5301 | `+0.200` / `-0.001` |
| `SingleC_T624` | 0.5133 | 0.5027 | 0.5023 | `+0.102` / `-0.068` |
| `TwoStage_BlockStack_Pure11` | 0.5385 | 0.5029 | 0.5226 | `+0.238` / `-0.088` |
| `ElasticNet_Sparse_PureAll` | 0.5549 | 0.5137 | 0.5199 | `+0.404` / `+0.002` |
| `TrainOnly_Top5_Pure` | 0.5719 | 0.5284 | 0.5139 | `+0.373` / `-0.025` |
| `TrainOnly_Top10_Pure` | 0.5598 | 0.5222 | 0.5151 | `+0.303` / `-0.061` |
| `GBDT_Compact_Pure46` | 0.5530 | 0.5231 | 0.5070 | `+0.262` / `+0.017` |

## 5. 洁净导出复验与无环 64 位 SHA256 对账表
- 全局账本前 312 行（`trial 1..403`）只读基线 SHA256：`751a769ad7e0f93e7285927cde72ca7695bcb5a5488a5f554c5843d8b85c439e`（`PASS`）。
- 自动化验证汇总：洁净 `git archive` 重算 `FAIL=0`；`test_wo_r2_parsimony` `CLI PASS (FAIL=0, 721s, all 4 recompute errors=0.0) + 12/12 unit & anti-tamper tests OK (110.93s, failures=0, errors=0, skipped=0; equivalent to 13/13 full unittest)`（含 `Control-P1` 内存正对照沙盒、0 `M3` 静态与运行时隔离、5 类反篡改必败负例）。

| 相对路径 | 字节数 | 完整 64 位 SHA256 |
|---|---:|---|
| `handoff/wo_r2_parsimony_20261215/PROTOCOL_R2P.json` | 6385 | `dd3a6e83bb6d0f05d74762dc50d1b39aa1c43df1bfb02dae19718c7b3f4f8255` |
| `handoff/wo_r2_parsimony_20261215/R2P_DECISION_MATRIX.md` | 1544 | `66b5dc9f5062759f72b1baef0875233b29a08d894fe131fc075a2c9ccdc07791` |
| `handoff/wo_r2_parsimony_20261215/ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md` | 9962 | `15ff84fe2a2582f21a998b20e9301000f20acd07f315f6fc2f20f03ec40e253c` |
| `handoff/wo_r2_parsimony_20261215/README.md` | 1210 | `8454f208e2b3d23786e39a7bf966942a24757561d9dd777ee237b929a90190e3` |
| `runs/wo_r2_parsimony_20261215/R2P_R_DECOMPOSITION_AND_PURITY.json` | 117012 | `6f79798de9ea2039e40319a0bdf5202e41a8e8b0b55fbd979646da4260f509d6` |
| `runs/wo_r2_parsimony_20261215/R2P_DILUTION_GOVERNANCE_RESULTS.json` | 388663 | `98757c35c429bb26889f04eaa33e019c907053e5d9c48fc5b9b8bc90555220dd` |
| `runs/wo_r2_parsimony_20261215/R2P_BLOCK_AND_MULTIHORIZON_AUDIT.json` | 220272 | `d238844e7117e0a9d82937e65f4aac734bd413ec092347c6eeedbacfcd7541d1` |
| `runs/wo_r2_parsimony_20261215/R2P_CALIBRATION_AND_ROBUSTNESS.json` | 4907 | `12d092e90fe14a83f0c177f8ae08576aa9530ca77cc4d26e9ad7a769d6ee5ca3` |
| `runs/wo_r2_parsimony_20261215/FREEZE_INTEGRITY_R2P.json` | 1751 | `edccf8d4e14f8e7d264871fd99faa66bd483d62c33d50caf14edc2d1850372b7` |
| `runs/wo_r2_parsimony_20261215/TEST_RESULTS_R2P.json` | 1938 | `7cf957e948b4d6130a0a6419ded4c7377e6f078c81b7cc6f021ec2a70482239a` |
| `runs/wo_r2_parsimony_20261215/DECISION_WO_R2_PARSIMONY.json` | 5220 | `3df7758cd2725314061fb1ea9bfcc7b6c08fd40aa7cb5ccdaa7b1eb361fc0732` |
| `runs/wo_r2_parsimony_20261215/ATTEMPT_LEDGER_R2P.jsonl` | 4358 | `5134495827a25ecb36e8efa9e1dd7829a79c6bc52bc482b021eb11c094f42468` |
| `runs/evolution_ledger.jsonl` | 208128 | `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563` |
| `runs/wo_r2_parsimony_20261215/recompute_evidence_r2p/r2p_oof_predictions.parquet` | 10179649 | `fd75bed6e46c01cfe1557e3ec134a77b9ba9e26bedd42fcedd8cb71f00916015` |
| `runs/wo_r2_parsimony_20261215/recompute_evidence_r2p/r2p_fold_purge_proof.parquet` | 5154820 | `fcedebd71f4a9d1c02315a9b10d5c504ceaa611219e7199f4495956a678e5d4b` |
