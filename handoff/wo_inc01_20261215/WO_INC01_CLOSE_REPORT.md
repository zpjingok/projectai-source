# WO-INC-01 (`wo_inc01_20261215`) 零 GPU 增量交易信息验收全量报告

- **Stop-INC01 法定裁决**：`PIPELINE_INVALID`（`auto_execution_authority = false`；不越权否决路线 3 全 K 线开放发现）
- **上游只读冻结核验**：`r3` 跟踪 `84/84` + 本地 `86/86`；含 `batch15_r2` 全部只读跟踪文件 `167/167` 零改动；双账本 `PASS`（`trial 397..403`，前 `305` 行基线 SHA256 `d645173f…` 逐字节一致）。
- **GPU 消耗与运行环境**：`0.0000h`（纯 CPU，`torch.set_num_threads(2)`，Python `3.12.10`，PyTorch `2.15.0`）。

## 0. 工单衔接核对与资产对账（`INC01_ASSET_AND_COHORT_AUDIT.json`）
- **`W2-B v2` 逐行严格缓存**：工单 A 未落盘逐行表，本轮只读调用 `batch15_r2` 逻辑在 `runs/wo_inc01_20261215/local_cache/w2b_v2_strict_outcomes.parquet`（`122,252` 行，SHA256 `688a879e3eefcaa674373829a857acb359c2066fafb6fb4b5f2b8d184c70b763`）生成并验证与 `W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json` **100.00% 精确一致**（3 池 H32 均值最大误差 `0.00e+00`）。
- **W2 封存 `M3` 200 条 CPU 重算抽检**：共抽检 `200` 条，3 种子最大绝对误差 `5.72e-06 < 1e-5`。
- **队列事实对账**：`Cohort_D1_MA10_20` 仓库实存 `3` 品种（`CZCE.FG, CZCE.MA, CZCE.OI`，`6` 文件，`10,969` 总事件，2023 折剔除 `3` 条跨 2024 尾部事件）；`Cohort_W2_B2_Evo2A_MainTF` 因 `<=2019` 独立自然波为 `179 < 300`，按工单规则自动启用 `<=2020` 首折训练与 `2021–2023` 3 折 OOF。

## 1. 4 大强制流水线校准门（`INC01_CALIBRATION_CONTROLS.json`）
- **总体校准状态**：`FAIL`
| 队列 | `P_only` LR AUC | `Control-N1` LR `(T+P)-T` ΔAUC [保守 CI] | `Control-N1` GBDT `(T+P)-T` ΔAUC [保守 CI] | `Control-N3` (200次30d置换) 中位 `|ΔAUC|` / 保守95% FPR | 校准状态 |
|---|---:|---|---|---|---|
| `Cohort_D1_MA10_20` | 0.5309 | +0.0039 [-0.0022, +0.0096] | +0.0031 [-0.0090, +0.0152] | 0.00461 / 3.5% (FAIL) | `PASS` |
| `Cohort_W2_A2_SB1_MainTF` | 0.5253 | +0.0047 [-0.0037, +0.0126] | +0.0030 [-0.0071, +0.0130] | 0.00464 / 5.5% (FAIL) | `PASS` |
| `Cohort_W2_B2_Evo2A_MainTF` | 0.4803 | -0.0014 [-0.0699, +0.0610] | -0.0096 [-0.0595, +0.0432] | 0.03601 / 5.5% (FAIL) | `FAIL_OR_WARN` |
| `Cohort_W2_A1_SB1_ShortTF` | 0.5509 | -0.0046 [-0.0092, -0.0001] | +0.0005 [-0.0036, +0.0046] | —（附录非主门） | `FAIL_OR_WARN` |
- **`Control-P1` 正对照**：仅在 `test_wo_inc01.py` 独立内存沙盒执行 `z_leak = y + N(0, 2.5^2)`（零落盘），验收结果见第 5 节单测汇总。
- **校准门根因说明（不修改事前冻结门槛）**：`Control-N3` 200 次置换的保守 95% CI 双侧假阳性率在 3 大主队列分别为 `3.5%` / `5.5%` / `5.5%`（全部 `<= 7.5%` 通过），D1 / A2 置换均值偏差为 `+0.000019` / `-0.000039`；唯一未过子项为字面冻结的 `median(|ΔAUC|) <= 0.003`，其数学下界由有限样本标准误 `0.6745 * SE` 决定（尤其 B2 仅 202 条测试样本）。本报告严守纪律保持 `PIPELINE_INVALID` 原样不改门，同时完整列示 3 大主队列 + A1 附录在主/辅读出器上均未见正增量（门 1/2/3 为 `0/9` 通过），交独立审查员一并裁定。

## 2. 6 级嵌套对照与单臂副表（自然波等权主口径，括号附事件等权）
### 2.1 主读出器 `BlockRidgeLR`（2020–2023 / B2 为 2021–2023 样本外 OOF）
| 队列 (事件 / 自然波) | R | S | W | T | T+I (3种子均) | T+M (3种子均) | `(T+M)-T` ΔAUC [保守 CI / Holm下界] | `(T+M)-(T+I)` ΔAUC [保守 CI] |
|---|---:|---:|---:|---:|---:|---:|---|---|
| `Cohort_D1_MA10_20` (4336/2342) | 0.4936 | 0.5195 | 0.5176 | 0.5202 | 0.5185 | **0.5233** | +0.0032 [-0.0066, +0.0126 / H_lb -0.0083] | +0.0048 [-0.0078, +0.0171] |
| `Cohort_W2_A2_SB1_MainTF` (10656/1175) | 0.5395 | 0.5210 | 0.5172 | 0.5180 | 0.5219 | **0.5172** | -0.0008 [-0.0116, +0.0095 / H_lb -0.0126] | -0.0047 [-0.0168, +0.0067] |
| `Cohort_W2_B2_Evo2A_MainTF` (202/195) | 0.4663 | 0.4462 | 0.4657 | 0.4817 | 0.4670 | **0.4715** | -0.0102 [-0.1066, +0.0833 / H_lb -0.1066] | +0.0045 [-0.0758, +0.0881] |
| `Cohort_W2_A1_SB1_ShortTF` (44458/2891) | 0.5359 | 0.5563 | 0.5497 | 0.5528 | 0.5548 | **0.5503** | -0.0025 [-0.0067, +0.0019 / 附录] | -0.0045 [-0.0096, +0.0004] |

### 2.2 辅读出器 `RegHistGBDT` 与单臂副表（自然波等权 AUC）
| 队列 | GBDT T | GBDT T+I | GBDT T+M | GBDT `(T+M)-T` [保守 CI] | LR 单臂 `R / S / W / T / I / M` | 2024 已查看 LR `T -> T+M` (仅描述) |
|---|---:|---:|---:|---|---|---|
| `Cohort_D1_MA10_20` | 0.5236 | 0.5212 | 0.5240 | +0.0004 [-0.0120, +0.0142] | 0.494/0.524/0.525/0.531/0.515/0.516 | 0.5488 -> 0.5385 |
| `Cohort_W2_A2_SB1_MainTF` | 0.5057 | 0.5095 | 0.5012 | -0.0044 [-0.0129, +0.0042] | 0.539/0.510/0.509/0.522/0.524/0.503 | 0.5258 -> 0.5330 |
| `Cohort_W2_B2_Evo2A_MainTF` | 0.5055 | 0.4583 | 0.5206 | +0.0152 [-0.0270, +0.0574] | 0.466/0.451/0.494/0.505/0.415/0.588 | 0.5874 -> 0.5134 |
| `Cohort_W2_A1_SB1_ShortTF` | 0.5549 | 0.5565 | 0.5557 | +0.0009 [-0.0017, +0.0034] | 0.536/0.555/0.542/0.541/0.549/0.517 | 0.5655 -> 0.5668 |
- **`D1` 附加 `R+B0` 基准对照（`BlockRidgeLR` 自然波等权）**：`R+B0 = 0.5241`（`B0_only = 0.5288`），`T+M - (R+B0) = -0.0007`。

## 3. 防品种基率捷径与跨年稳健性（`INC01_ROBUSTNESS_WAVE_SYMBOL_YEAR.json`）
| 队列 | `(Symbol×Year)` 层内 Top-30% 增量 | `N_eff_sym(T+M) / N_eff_sym(T)` | 跨年为正年数 | Leave-Top1-Symbol-Out 留存 (剩余 ΔAUC) | 门 3 |
|---|---:|---:|---|---|---|
| `Cohort_D1_MA10_20` | +0.22pp | 3.00 / 2.99 (100.2%) | 1/4 | -15.2% (`-0.0005`) | FAIL |
| `Cohort_W2_A2_SB1_MainTF` | -1.20pp | 8.92 / 8.75 (101.9%) | 2/4 | N/A (`-0.0056`) | FAIL |
| `Cohort_W2_B2_Evo2A_MainTF` | +0.31pp | 7.93 / 6.71 (118.2%) | 2/3 | N/A (`-0.0119`) | FAIL |
| `Cohort_W2_A1_SB1_ShortTF` | -0.50pp | 8.71 / 8.58 (101.5%) | 1/4 | N/A (`-0.0029`) | FAIL |

## 4. 固定 Top-30% 逐事件 1 换 1 置换对账与 `M_orth` 非均线物理量（`INC01_EVENT_SELECTION_DIFF.json`）
| 队列 | Top-30% 配额 K | 1 换 1 置换对数 (换手率) | `Q_AI_UPGRADE` 命中/高推进率 (波权) | `Q_AI_VETO` 命中/高推进率 (波权) | 置换净差 | `M` 被 `T` 线性解释 `R²` | 最强非均线物理差 (`|Cohen d|`) |
|---|---:|---|---:|---:|---:|---:|---|
| `Cohort_D1_MA10_20` | 1300 | 246 (18.9%) | 38.77% | 37.87% | +0.91pp | 0.1280 | `atr_ratio_14_60` (`d=-0.147`) |
| `Cohort_W2_A2_SB1_MainTF` | 3196 | 570 (17.8%) | 57.22% | 58.46% | -1.23pp | 0.1787 | `atr_ratio_14_60` (`d=+0.167`) |
| `Cohort_W2_B2_Evo2A_MainTF` | 60 | 34 (56.7%) | 62.69% | 70.77% | -8.08pp | -0.6954 | `wick_asym_mean5` (`d=+0.569`) |
| `Cohort_W2_A1_SB1_ShortTF` | 13337 | 1758 (13.2%) | 56.42% | 60.88% | -4.45pp | 0.2227 | `atr_ratio_14_60` (`d=+0.132`) |

## 5. 洁净导出复验分级、单测与核心产物完整 64 位 SHA256 对账表
- 全局账本前 `305` 行（含 `trial 1..396`）只读基线 SHA256 证明：`d645173ffbd192d76deaadee95c097a42dc7bfc4778d0cf584ac10c0ba16e3b6`（状态 `PASS`）。
- 说明：为避免自指哈希环，下表列示全部协议、结果 JSON、双账本、脱敏重算证据及静态文档的精确 64 位 SHA256；`FREEZE_INC01.json` 作为外层总清单同时封存 `WO_INC01_CLOSE_REPORT.md` 与回填 Commit 1 SHA 后的 `REVIEW_PROMPT_INC01.md` 精确 SHA256。
- 自动化验证汇总：洁净 `git archive` 导出重算 `FAIL=0`；`test_wo_inc01.py` `13/13 OK (failures=0, errors=0, skipped=0, 643.68s)`（含 `Control-P1` 内存正对照沙盒 + 5 类反篡改必败负例）。

| 相对路径 | 字节数 | 完整 64 位 SHA256 |
|---|---:|---|
| `handoff/wo_inc01_20261215/PROTOCOL_INC01.json` | 11047 | `9cbb0f072d94e02f0549dfb7816f00dde9ea9ab29efe9ddbec2e83fbcb48ab89` |
| `handoff/wo_inc01_20261215/INC01_DECISION_MATRIX.md` | 1381 | `9c4083bbc73902e45efcb013c3c7e8c7f78635abd9edc354bda90970f11377b2` |
| `handoff/wo_inc01_20261215/README.md` | 945 | `edce8caada31b0dc9cee44d86ee95998ba52ddd6a3bb3cc2ff74ad13e69e650c` |
| `runs/wo_inc01_20261215/INC01_ASSET_AND_COHORT_AUDIT.json` | 6879 | `83eb94d6643c5bee0c97ce5a4a8dc34d4c5ff276c9b9b01f522928844e3c19aa` |
| `runs/wo_inc01_20261215/INC01_CALIBRATION_CONTROLS.json` | 10883 | `498d79adbec4f5366aeade139669a980fbc945036f7158197075bacc06bd6f8e` |
| `runs/wo_inc01_20261215/INC01_NESTED_AND_STANDALONE_RESULTS.json` | 571757 | `9a3f37db0173e490dd4dec4b3f1ac3b7b76ec045f2cce93a8494368996b3fb2d` |
| `runs/wo_inc01_20261215/INC01_ROBUSTNESS_WAVE_SYMBOL_YEAR.json` | 19076 | `cc3709d97bd9f21923185c288788a2d9d8488179a09d8a70d5f6ffb4b24c527a` |
| `runs/wo_inc01_20261215/INC01_EVENT_SELECTION_DIFF.json` | 24334 | `a560856394376b016afb615b3423670cbf9d90e86eefcaecbedeb8e293f49257` |
| `runs/wo_inc01_20261215/FREEZE_INTEGRITY_INC01.json` | 3864 | `2fce5f7a0fbf51b100e96d0119020939e71d2af809705a134736c68e011d8884` |
| `runs/wo_inc01_20261215/TEST_RESULTS_INC01.json` | 1854 | `b8f3f6d41901c93db4ac6b6765b4d992ad04d51afd8cae53681ebb7f892177c7` |
| `runs/wo_inc01_20261215/DECISION_WO_INC01.json` | 3654 | `854a18b1f3bdb93a7d41e9bfcdfb6ba8390a57a5e6fb8822e6a72c9fc9fd4a62` |
| `runs/wo_inc01_20261215/ATTEMPT_LEDGER_INC01.jsonl` | 6267 | `8f958ffbf8ebf7dd39817a03597d98ea251704281fd9131542f6278bbfa661f7` |
| `runs/evolution_ledger.jsonl` | 203770 | `751a769ad7e0f93e7285927cde72ca7695bcb5a5488a5f554c5843d8b85c439e` |
| `runs/wo_inc01_20261215/recompute_evidence_inc01/inc01_oof_event_decisions.parquet` | 17209782 | `069996fe04a074d035c70f5b7415612ba62646e6f8b2d6b678bae906660767c9` |
| `runs/wo_inc01_20261215/recompute_evidence_inc01/inc01_fold_purge_and_wave_proof.parquet` | 4918928 | `50e8e83a04bae9fe3fa1ba9fe48d25a934b5b6209419d1c0220a16a2af2d386a` |
