# INDEPENDENT_REVIEW_LOCAL — D13-LOCAL-LEG-DISCOVERY-1617-01 (V1.1-RESUME) 独立量化与工程审计报告（两轮完整留痕）

- **最终审计裁决（第二轮复审）**：**`APPROVE_FOR_SEAL_AND_COMMIT`**
- **审计轨迹**：第一轮审查裁决 **`REJECT_FIX_BLOCKING_DEFECTS`**（捕获 1 项严重多空镜像对称极性泄漏缺陷及 4 项代码—文档/台账事实不符缺陷）→ 执行方完成源码修复、Stage E–G 重算、报告重渲染与固定点封板 → 第二轮独立只读复审逐项核验全部修复已落盘生效、全部阻断项归零，予以放行封板提交。
- **审计对象**：`work/evo_d13_local_leg_discovery_1617_v1/`（`D13-LOCAL-LEG-DISCOVERY-1617-01` `V1.1-RESUME` + 治理补遗 `GOV-D13-EXPLORATION-SANDBOX-01`）
- **基线核验哈希（审前封板状态）**：`ARTIFACT_MANIFEST.json` SHA-256 = `6e008e74cc02ea8235a95fb0a27da4e213f5f66b52b3e245469235842ecfb6d2`；`D13-LOCAL-LEG-DISCOVERY-1617-01_REVIEW.zip` SHA-256 = `62f97082ddd1e77c9fb13221d9868b97f48235ec6331b045906616a46658f2ee`（后续纳入本审计报告做最终 2-pass 固定点重封时将按 `commands.txt` 自动更新清单与压缩包哈希）。
- **审计方式**：单一只读独立审查（零文件写入，直接核验磁盘上的全部源码、契约、30 份 JSON、9 份私有 Parquet、12 份 Markdown 报告、`ARTIFACT_MANIFEST.json`、`DELIVERY.json`、`D13-LOCAL-LEG-DISCOVERY-1617-01_REVIEW.zip`、`tests/` 及 `verify.py`）。

---

## 一、第一轮阻断缺陷发现与第二轮独立闭环验证（全量留痕）

### [BLOCKING-1 | 已修复闭环] Stage F `X_p2_only` 22 列无序历史袋比例破坏多空镜像对称

- **第一轮发现（REJECT 核心依据）**：
  - 在第一轮审查中，发现 `work/evo_d13_local_leg_discovery_1617_v1/src/stage_f_discovery_and_ablation.py` 对空头（`s = -1`）将 22 列 `ma{p}_bag_sl_posf` / `ma{p}_bag_ac_posf` 错误写为 `1.0 - bs_pf` 与 `1.0 - ba_pf`。由于离散跳动期货中全 11 线 `ma{p}_accel == 0.0` 占 **`4.84%–5.25%`**、`ma{p}_slope == 0.0` 最高达 **`5.016%`**（`MA3`），`1.0 - mean(x > 0) = mean(x <= 0)` 在空头行引入平均 `+0.0534` 的正向系统偏差（`MA5 bag_ac_posf` 上 `54.74%` 空头行受损），导致 `X_p2_only` 全部 11 列 `bag_ac_posf` 单列区分空/多 AUC 达 `0.6097–0.6617`，整个 `X_p2_only` 在 2017 年直接预测多空极性 **HGB AUC = `0.9881`**。
  - 在 2016（多头 `26.811%` vs 空头 `23.142%`，`+3.669pp`）→ 2017（多头 `22.808%` vs 空头 `26.005%`，`-3.197pp`）的 `6.866pp` 跨年多空基率反转背景下，该漏洞直接污染全部 `P2/P3/P5/P6` 消融、`Logit/ExtraTrees/LOSO/Table 3/E08 T0`、7 条 Layer-3 决策树规则（如原 `L3_DT_5m_D3_022` 实际抓出 `80.3%` 多头 / `19.7%` 空头）及全量 607 条候选的 `lift_over_p2_pp_17`，直接违反 `AGENTS.md` 铁律 #4。
- **第二轮独立复审验证（VERIFIED FIXED）**：
  1. **源码核验**：`work/evo_d13_local_leg_discovery_1617_v1/src/stage_f_discovery_and_ablation.py` 第 402–404 行已为全 11 线独立计算 `bag_slope_neg_frac`（`sl_prev < 0.0` 19 棒均值）与 `bag_accel_neg_frac`（`ac_prev < 0.0` 19 棒均值）；第 730–733 行对 `s = -1` 改为严格取 `bag_slope_neg_frac` 与 `bag_accel_neg_frac`，彻底消除 `1.0 - pos_frac`。
  2. **独立实盘极性泄漏复测**：直接基于磁盘更新源码与冻结数据重算 `ds12["X_p2_only"]`，2017 年多空极性预测 HGB AUC 从 `0.9881` 降至 **`0.447423`**（与 `evidence/permutation_control.json` 第 357 行 `p2_polarity_leakage_check_2017_auc = 0.447423`、`p2_polarity_leakage_passed = true` 精确一致）；全量 `P1/P2/P3/P4` 所有单列中 `|AUC - 0.5| > 0.05` 的数量从 `12` 列归 **`0`**（全矩阵最大单列偏差 `0.0482`，`ma600_bag_sl_posf = 0.4518`）。
  3. **单测与篡改门禁核验**：`work/evo_d13_local_leg_discovery_1617_v1/tests/test_stages_e_to_g.py` 第 74–177 行新增 `test_stage_f_full_feature_exact_mirror_symmetry_with_zero_ties`，显式构造含离散平盘（精确零斜率与零加速度）的合成路径并逐矩阵断言 `X_p1`, `X_p2_only`, `X_p3_extra`, `X_p4`, `pair55_gap`, `pair55_open`, `ev_ages`, `seq32_price`, `seq32_ma` 全部镜像偏差 `< 1e-5`（独立内存执行通过）；`verify.py` 第 403–404 行与第 649–652 行新增 `T13_P2_POLARITY_LEAKAGE` 哨兵与篡改测试（独立内存执行拦截通过）。
  4. **重算结果核验**：修复后 4 周期合并 T1/T2 2017 HGB 消融更新为 `P1 = 0.543558`、`P2 = 0.534331`（`ΔMA = -0.009227`）、`P3 = 0.538385`（`ΔOrder = +0.004054 ± 0.0045`）、`P4 = 0.543295`、`P5 = 0.529571`（`ΔBg = -0.008814`）、`P6 = 0.528933`（`ΔInt = -0.000638`）、`P7 = 0.522062`（vs 帧打乱 `-0.001274`）；Logit `P1=0.5449 / P2=0.5202 / P3=0.5199`；ExtraTrees `P1=0.5494 / P2=0.5476 / P3=0.5416`（`ΔOrder = -0.0060`）；T0 E08 `P1=0.5536 / ΔMA=-0.0069 / ΔOrder=-0.0023`。全部 5 项增量 §16 裁决维持 `NOT_ESTABLISHED`；607 条候选分级更新为 `A=2 / B=80 / C=181 / D=344`。

### [BLOCKING-2 | 已全部修复闭环] 4 项代码实现与报告/台账口径不符缺陷

1. **BLOCKING-2.1（E07 随机方向对照名实不符）— VERIFIED FIXED**：
   - `src/stage_f_discovery_and_ablation.py` 第 2110–2132 行已拆分为两项清晰对照：
     - `e07_random_direction_control_5_seeds`（`control_type = "WAVE_BLOCK_REAL_OPPOSITE_DIRECTION_FLIP"`）：按 `w1l_wave_id` 随机以 50% 概率翻转方向 `s -> -s` 并读取 `outcomes_df` 中同一 `(run_id, bar_idx)` 的真实反向 `H=32` 结局，5 种子 `P3` 2017 均值 AUC = **`0.5312`**（相对真实 `P3 = 0.5384` 仅差 `+0.0072`，反证大部分可观测 AUC 源于无方向波动率环境而非方向预测能力）；
     - `e07_random_label_bernoulli_control_5_seeds`（`control_type = "IID_BERNOULLI_BASE_RATE_NULL"`）：5 种子均值 AUC = **`0.497459`**。
   - `evidence/permutation_control.json`、`FAILED_HYPOTHESES.md` 第 12 行与 `REPORT.md` 第 7 行均已同步如实披露。
2. **BLOCKING-2.2（价格原子事件词表三处错配）— VERIFIED FIXED**：
   - `src/stage_g_stability_and_candidates.py` 第 34–41 行 `_ev_token_to_cn` 已精确对齐 Stage F 实际 4 事件词表（`PX_IMPULSE`、`PX_QUIET_BAR`、`PX_BREAK20`、`PX_DEEP_PB` 及 `≥1 ATR` 收盘推进、`≤0.5 ATR` 振幅、`≥1.5 ATR` 回调）；`TEMPORAL_SEQUENCE_DISCOVERY.md` 第 5 行已逐字同步修正。
3. **BLOCKING-2.3（表六纯价格候选 `L1_F5_008` 错配均线步骤）— VERIFIED FIXED**：
   - `src/stage_g_stability_and_candidates.py` 第 151–163 行已拆分 `F5_AUTO` 与 `F5` 分支；磁盘核验 `DISCOVERY_CANDIDATES.md` 第 116–117 行与 `REPORT.md` 中 `L1_F5_008` 的第一步/第二步分别为“前置价格、波动或ME状态满足：近期振幅收缩(ATR5/ATR60<0.85)”与“同步满足第二条件：突破20棒顺向极值”，彻底消除误植均线描述。
4. **BLOCKING-2.4（消融模型训练数硬编码 `128` 低估）— VERIFIED FIXED**：
   - `src/stage_f_discovery_and_ablation.py` 引入实时 `_FIT_COUNTERS` 计数器（第 150、166、185 行等处逐次递增），输出 `model_train_counts_exact`（`logit: 124, hgb: 290, extra_trees: 4, decision_trees_layer3: 10, total_ablation_and_control_models: 418, total_all_supervised_models: 428`），与 `evidence/sandbox_search_budget.json` 第 33–42 行及 `SANDBOX_BUDGET_RECEIPT.md` 第 27 行（`418`）完全一致。
5. **[OBS-7]（`stage_resume_governance.py` 补全 `Tuple` 导入）— VERIFIED FIXED**：第 11 行已显式导入 `Tuple`。

---

## 二、八维度第二轮独立核验结果汇总

### 1. 治理补遗与 Stage A–D 零重跑 / 零漂移（PASS）

- `contract/EXPLORATION_SANDBOX_1617_ADDENDUM_V1_1.json` 完整载明 `GOV-D13-EXPLORATION-SANDBOX-01`、`AUTHORITY = "ZPJ"`、`EFFECTIVE_SCOPE = "STRICT_2016_2017_ONLY"`、`PREVIOUS_CAP = 2000`、`NEW_SANDBOX_CUMULATIVE_CAP = "UNBOUNDED"`、`HISTORICAL_CONTACTS_RETAINED = true`、`FORMAL_BUDGET_RESET = false`、`OUTER_UNLOCK = false`；上游 EXT 契约 `work/evo_d13_fsm_ext_blind_v1/contract/DISCOVERY_BUDGET_AND_MDE_CONTRACT.json` 实算 SHA-256 = `87f261d754f4d69a884ed27da255f1fc524796f80fe43f4082f0a56d516d17d6`，逐字节未改动。
- `evidence/historical_budget_reconciliation.json` 永久保留 `240` 正式入账试次 + `127,672` 未入账结果接触下界（含 COMBO `127,303` + early ignition `369` + FLARE/GPU `120` 轮），`retroactive_claim_upgrade_prohibited = true`。
- `evidence/stage_resume_receipt.json` 确认 `stage_ad_rerun_executed = false`；第二轮重跑后独立重算全部 **`27 / 27`** 份冻结 Stage A–D 资产 SHA-256，漂移数为 **`0`**；3 份受保护仓库基线（`NOW.md`、`runs/evolution_ledger.jsonl`、`quant_lib/diagnostics/triage_samples_pool.json`）实算 SHA-256 与 `SCOPE.json` 100% 匹配，`git diff --stat` 为空，`git status --short` 仅显示 `?? work/evo_d13_local_leg_discovery_1617_v1/`。
- `evidence/sandbox_search_budget.json`：`total_pattern_combinations_explored = 16,423`，`total_pruned_outcome_blind_by_support = 4,357`，`total_full_eval_records_retained_in_parquet = 607`（`all_failed_candidates_retained = true`），`p0_to_p7_ablation_models_trained = 418`（`total_all_supervised_models = 428`），实耗 `179.55s <= 43200s`，`gpu_hours = 0`，`external_upload = false`，`formal_scientific_claim = "PROHIBITED"`。

### 2. 数据边界、硬时间锁与盲态防火墙（PASS）

- 全部 9 份私有 Parquet 实测仅含 6 个批准活跃品种（`TRANSFER_SYMBOLS_5` 行数 = **`0`**），所有时间戳均落于 `[1451917200, 1514530800]`，严格满足 `>= 1451606400` 且 **`< 1514764800`**（`2018–2026` 行数 = **`0`**）。
- `src/*.py` 全量 AST 扫描：`market-data` 与 `tq-pro-archive` 引用数 = **`0`**。
- 盲态防火墙：`causal_opportunity_pool.parquet`（`740,884` 行、`27` 列）含 `0` 个结局列，与 `causal_opportunity_outcomes_v1_1.parquet`（`740,884` 行、`38` 列）1:1 主键对齐；跨年隔离精确（`TRAIN_2016 = 362,032` 且 `max_fwd32 = 1483081200 < 1483228800`；`TRANSFER_2017 = 366,592` 且 `min_close_ts = 1483405500 >= 1483228800`、`max_fwd32 = 1514530800 < 1514764800`；`EMBARGO_CROSS_YEAR = 1,490` 剔除）；`evidence/stage_e_f_g_exposure_audit.json` 如实标记 `real_y_zero_claim = false`、`outcome_labels_exposed_2016_2017_sandbox = true`。

### 3. Stage E 结局与配对完整性（PASS）

- `+4/-2 ATR`（`H = 32`，次棒开盘 `O[t+1]`，`ATR60_raw(t)` 精确整数 `sum_tr60_int[t]`）在 5 条真实 30m 连续段（多空 10 组）上独立复算比特一致，且真实行情极性翻转镜像误差严格为 `0`。
- `AMBIGUOUS_SAME_BAR` 完整保留（T0=`27`、T1=`12`、T2=`14`、T1|T2=`14`），未强计成功；表一 4 锚点 × 4 周期五态计数 100% 守恒。
- 5 项前置匹配协变量均为严格因果价格/波动率指标（排除全部 11 线均线、S 序列、主动/滚出、M1/M2/M3 宏观与未来字段），匹配 `8,003` 成功 vs `21,845` 相似失败（去重 `17,494` 行），全部 `|SMD| <= 0.10`（最大 `0.01378`），同 `w1l_wave_id` 与同 `run_id` `<=32` 棒重叠违例均为 `0`；配对机制解释与全母池预测评价严格区分。

### 4. Stage F 发现、消融与泄漏审计（PASS）

- **时间零泄漏**：全部 2016 拟合/填补/截断/标准化/KMeans(12)/质心/F3 五分位切点/Layer-2 盲态剪枝与排名/Layer-3 决策树分裂严格限定在 `TRAIN_2016`，零 2017 泄漏。
- **多空镜像与 P2 不变性**：`P2` 联合行置换最大绝对差 `5.551e-17 < 1e-12`（`P3` 敏感度 `0.814764`）；`X_p2_only` 2017 多空极性预测 AUC = **`0.447423`**（单列无一超出 `|AUC-0.5| > 0.05`）；合成含零平盘全特征镜像单测通过。
- **对照完整**：E02（P7/P3 帧与序时打乱）、E03（宏观背景错配）、E04（F3 主动 vs 滚出：`T1|T2` 全量 `131,247` 行 `act1 <= 0` 代数为 `0`，`T0` 完成五分位与四阶段拆解）、E05（宏观背景 18 态）、E07（20 种子波块全搜索无偏空模型重放覆盖 240 L1 与 10,694 全盲态池，`pre_selection_bias_zero = true`；外加真实波块反向翻转 `0.5312`、独立伯努利随机标签 `0.4975`、循环时间平移 `0.4969`、等报警 10% 随机基线 `24.37%`）、E08（T0 零假说入口）及 `FULL_1617_EXPLORATORY`（`IN_SAMPLE_EXPLORATORY_ONLY` 隔离）全部通过核验。

### 5. Stage G 分级、裁决与过拟合诚实性（PASS）

- 607 条完整评估候选分级为：`A=2`（`L2_SEQ2_002`、`L3_DT_30m_D4_062`）、`B=80`、`C=181`、`D=344`（Layer-1 240 经典规则 `A=0`）。
- 两条 A 级候选在 `DISCOVERY_CANDIDATES.md` 与 `REPORT.md` 中充分披露风险：2017 名义 Z 仅 `1.76 / 1.40`（未达未校正 `1.96`）、2017 提升（`+6.03pp / +6.34pp`）远低于全盲态池空模型单条极值 P95（`+12.59pp`）、`L3_DT_30m_D4_062` 2017 净推进为负（`-0.160 ATR`）、全部标注 `POST_SELECTION_INFERENCE_NOT_ESTABLISHED`。
- 全部 §16 裁决与 §23 不可变锁经由 `verify.py` 独立底层复算 100% 一致（`bottom_up_verdicts_exact_match = True`）。

### 6. 报告完整性、§20 表 1–6 与 JSON 数值一致性（PASS）

- 全部 9 份 §19 必交 V1.1 报告 + 3 份冻结 Stage A–D 报告完整生成，关键数字（含修复后更新的表三、表四、表六、`P2/P3/P5/P6`、E07 双对照、`418` 消融模型计数及 `A=2/B=80/C=181/D=344`）与对应 `evidence/*.json` 核对一致；表六 24 项字段使用中文行情白话，未伪造样例，未漏出原始英文事件代号。

### 7. 验收脚本、单测与交付卫生（PASS）

- 独立解析全部 30 份 JSON：`0` 重复键、`0` 非有限值。
- 独立内存运行 `tests/test_stages_a_to_d.py`（5 项）+ `tests/test_stages_e_to_g.py`（3 项）：**`8 / 8` 全部通过**。
- 独立内存运行 `verify.py` 全部 6 大门禁与 **13 项篡改测试（`T01–T13`）**：全部通过，`13 / 13` 拦截成功。
- `ARTIFACT_MANIFEST.json`（`59` 文件）与 `REVIEW.zip`（`60` 成员）逐文件重算 SHA-256 100% 匹配 `DELIVERY.json`；`0` 图片、`0` 宿主机路径泄漏、`0` 私有文件泄漏。

---

## 三、非阻断性残余观察与方法论注意事项（NON-BLOCKING OBSERVATIONS / RESIDUAL RISKS）

以下观察不构成工程缺陷或宪法违例，留作后续若推进 2018–2019 冻结验证时的显式风险边界：

1. **[OBS-1 | Stage E 配对 SE 偏乐观]**：`matched_counterexamples.parquet` 中 `8,003` 条成功含 `243` 条 T1/T2 重叠槽（唯一槽 `7,760`），失败对照有放回复用（`21,845` 槽来自 `17,494` 唯一行），`matched_difference.json` 未做波簇/复用权重聚类，因此 `41` 项 `BH-FDR <= 0.05` 属名义上界（最大 `|d| = 0.1110` 极微弱，不影响主结论）。
2. **[OBS-2 | Stage E 配对跨年混配]**：Stage E 精确分层未含 `year_utc`，`49.80%` 配对失败对照来自另一年份；仅用于 Stage E 描述机制对比，Stage F 未消费该配对表，零跨年预测泄漏。
3. **[OBS-3 | `L3_DT_30m_D4_062` 缺失值中位数填补语义]**：`ma168_log_age_vtp <= 4.324` 在 2016 决策树训练时将 `ag168 == -1`（缺失，30m 2016 占 `103/1,067`）以 2016 合并中位数 `4.2905 <= 4.324` 隐式归入左枝（2017 年为 `0`），且其兄弟叶 `L3_DT_30m_D4_063` 为全库第 1 号跨年反转陷阱（`-36.59pp`）。若未来冻结验证该候选，须显式写死缺失值分支规则。
4. **[OBS-4 | 单周期 E02a 原型拟合域轻微不对称]**：单周期 `P7` 使用 4 周期合并 2016 原型，单周期 `P7_sh` 使用对应单周期 2016 原型（均零 2017 泄漏，且 4 周期合并主口径完全一致）。
5. **[OBS-5 | A 级空模型参考线口径偏松]**：`_grade_candidate` 以 Layer-1 Top-10 均值 P95（`+1.566pp`）作为单条 A 级门限，低于全盲态池单条极值 P95（`+12.592pp`）；但报告已在显著位置全量披露后者并锁定 `POST_SELECTION_INFERENCE_NOT_ESTABLISHED`，避免过度解读。
6. **[OBS-6 | 表六 B 级序列去重粒度偏细]**：表六 4 条 B 级候选（`L2_SEQ3_001`、`L2_SEQ4_002`、`L2_SEQ3_012`、`L2_SEQ3_016`）共享末端核心 `->NDEC_168->VTP_60[L1_3]`，均属不建议进入下一阶段的 B 级对照，不影响 A 级清单。
7. **[OBS-8 | `MA_DYNAMIC_DISCOVERY.md` §1 文案细微遗漏]**：表三正确列出修复后 3 条正增量单线（`MA20 +0.0056`、`MA35 +0.0044`、`MA60 +0.0003`）及 `8` 条非正单线，正文字句正确更新为“8 条叠加在 P1 上非正”，但仅点名了前两条（`MA20`/`MA35`）而未点名近零的 `MA60 (+0.0003)`，不影响事实表格或任何裁决。

---

## 四、最终审计裁决

- **第二轮独立量化与工程审计最终裁决**：**`APPROVE_FOR_SEAL_AND_COMMIT`**
- **放行条件确认**：第一轮全部阻断性缺陷（`BLOCKING-1` 与 `BLOCKING-2.1–2.4`）均已在源码、数据产物、单测（`8/8`）、防篡改脚本（`13/13`）及全部 9 份 V1.1 报告中独立核验闭环；27 份冻结 Stage A–D 资产与 3 份受保护仓库基线保持零漂移；2018–2026 与 `TRANSFER_SYMBOLS_5` 严格锁定未触碰；执行方可纳入本 `INDEPENDENT_REVIEW_LOCAL.md` 按 `commands.txt` 第 4 步完成最终 2-pass 固定点封板并提交。
