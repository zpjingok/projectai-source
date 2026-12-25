# D13-L-LIFECYCLE-PRE20-01 (V1.0) 工程交付与验收报告

## 1. 身份、上游绑定与治理锁
- 工单：`D13-L-LIFECYCLE-PRE20-01` | 版本：`V1.0` | 算力层级：`L / CPU_ONLY` | `GPU_HOURS = 0` | `IMAGE_OR_CHART_OUTPUT_FILES = 0`
- 父提交：`8832f56d8e8d04b091e568875c3ef9396a7ed4b3` | `EXT_PROTOCOL_HASH`: `829b2b7df54608ac7b6863c826964b4da92671638e1db41e25b0f95cd48b9c47`
- 上游 R21 跨段基线核验：`total=6568`, `rollover=95`, `day_night=58`, `night_split=37`
- `NB-L3-EXT01-01..03` 全量校验：`True` | `daily_ma60` 分类：`STRUCTURAL_WARMUP_LIMIT`
- `L09` 跨周期锁：`MT0_STATUS = DEFERRED_NO_WORK_ORDER` | `SHARED_DISCOVERY_BUDGET_CAP = 2000`

## 2. 五张私域研究表清单（`private_local/l_tables/`）
| 表名 | 行数 | 列数 | 物理文件 SHA-256（前 16 位） |
|---|---:|---:|---|
| `causal_state_snapshot.parquet` | 91024 | 130 | `d3c4dc5fd322fad3` |
| `discovery_trial_results.parquet` | 240 | 24 | `b61a2a2ef042fbda` |
| `lifecycle_annotation.parquet` | 91024 | 19 | `a4cfd6b1e3982ff2` |
| `matched_counterexamples.parquet` | 88584 | 16 | `ed40e6034142e8bc` |
| `natural_wave_index.parquet` | 10584 | 23 | `cd71ae7d53985a1e` |

## 3. 核心结论摘要（Stage B / Stage C / Ablation / F07 / L11）
- Stage B 硬闸门：`STAGE_B_PASS_RELEASE_STAGE_C`（完整独立波次 `= 10478`，成熟品种 `8/8`，年份 `4/4`，过 `N_eff >= 100` 窗口 `3/3`）
- Stage C 预算消耗：`240 / 240`（预留 `1760`），全失败保留 `240` 条，主门过线 `0` 条
- Prefix Invariance 零漂移：`exact_zero_drift=True`（`cases=12`, `max_float_diff=0.000000000000`, `discrete_diffs=0`）
- `P2a` 置换不变性最大误差：`0.000000000000` | 任一组合过双真序时门槛 `>= 0.010`：`False`
- `F07` 因果入场时机试验：`30` 条（纯因果母池 `causal_trigger_only=True`，同棒双触 `LOSS_SL_FIRST`）
- `L11` 零重拟合稳定平台：`refit_performed=False`，正式入围 `0` 条，稳定平台候选 `0` 条，单点峰拒绝 `0` 条

## 4. 代码量预算与 Y01–Y20 验收
- Python 物理总行：`7917 / 12000` | 契约/路由生产 SLOC 占比：`0.073706 <= 0.25`
- `Y01–Y20` 通过：`20 / 20` | `max_float_diff_overall = 0.000000000000` | `total_discrete_diffs = 0`

| 门禁 | 状态 | 离散差异 |
|---|---|---:|
| `Y01_UPSTREAM_ZERO_DRIFT` | `PASS` | 0 |
| `Y02_FIVE_TABLES_PRE20_ZERO_SPLICE` | `PASS` | 0 |
| `Y03_NB_L3_EXT01_01_V0_V5_PRIMITIVES` | `PASS` | 0 |
| `Y04_NB_L3_EXT01_02_03_ENUMS_AND_R21` | `PASS` | 0 |
| `Y05_L_PRICE_A_MIRROR_AND_CONSERVATION` | `PASS` | 0 |
| `Y06_L_PRICE_B_BRUTE_FORCE_ORACLE` | `PASS` | 0 |
| `Y07_PREFIX_INVARIANCE_ZERO_DRIFT` | `PASS` | 0 |
| `Y08_STAGE_B_CENSUS_AND_POWER_GATE` | `PASS` | 0 |
| `Y09_STAGE_C_BUDGET_240_AND_FULL_RETENTION` | `PASS` | 0 |
| `Y10_P0_P5_ABLATION_AND_P2A_PERM_INVARIANCE` | `PASS` | 0 |
| `Y11_TIME_SPLIT_ZERO_CROSS_YEAR_OVERLAP` | `PASS` | 0 |
| `Y12_F02_L03_STREAK_GE_N_PLUS_2` | `PASS` | 0 |
| `Y13_F03_SAME_BAR_ORDER_UNRESOLVED` | `PASS` | 0 |
| `Y14_F04_REDUNDANCY_AND_F05_P4_BASELINE` | `PASS` | 0 |
| `Y15_F07_CAUSAL_POOL_CONSERVATIVE_DUAL_TOUCH` | `PASS` | 0 |
| `Y16_L11_ZERO_REFIT_PLATEAU` | `PASS` | 0 |
| `Y17_BH_FDR_AND_STABILITY_MATRIX` | `PASS` | 0 |
| `Y18_ZERO_IMAGES_AND_8_CHAPTER_FINDINGS_REPORT` | `PASS` | 0 |
| `Y19_CODE_BUDGET_AND_AST_FIREWALL` | `PASS` | 0 |
| `Y20_PUBLIC_PACKAGE_AND_GOVERNANCE_LOCK` | `PASS` | 0 |

## 5. 业务规律完整报告
- 详见同目录 8 章业务报告：`DISCOVERY_FINDINGS_REPORT.md`（0 图表输出）。
