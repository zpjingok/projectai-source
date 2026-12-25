# LC5-EVO-D1.3｜Step 3A（`D13-L2-STEP3A-ENTRY30-01`）治理归档与主账本同步纪要

- 治理工单：`GOV-D13-STEP3A-LEDGER-ARCHIVE-01`（`V1.0`）
- 适用分支：`codex/stop-r2p1-closure-archive`
- 成果父提交：`bd0db1f7a822fe0896d03916e33a3678eefc91b9`
- 关联科学试次：`D13-L2-STEP3A-ENTRY30-01-TKT01`（预留并归档主账本编号 `trial_id = 437`、`438`）
- 最终状态：工程双审 `VERIFIED_PASS`｜科学终态 `G1_ENTRY_RANKING_NOT_ESTABLISHED`｜`Step 3B = DEFERRED`｜`G2_FORMAL_PROMOTION = NOT_AUTHORIZED`｜`NEXT_SCIENTIFIC_TICKET = NOT_ISSUED`｜`NEXT = NONE`

## 1. 预注册权威原件与 `research_audit` 公开间接证据锚点

- 预注册权威原件相对路径：`work/evo_d13_l2_step3a_entry30_v1/contract/PREREGISTRATION.json`
- 整文件 SHA-256：`02ba7ef879a18acf032f9b00b3e0b87fd0aa55816db4a11d95bcef4f1bb8cd07`
- 预注册账本记录锚点：`trial_id = 437`、原文字面 `status = PRE_REGISTERED_RESERVED_PENDING_GOVERNANCE_SYNC`、`scientific_trial_uid = D13-L2-STEP3A-ENTRY30-01-TKT01`、`git_base_sha = 47ca702526c544ab4f2bb36a32afcf687ad6def9`
- 终态回执权威原件相对路径：`work/evo_d13_l2_step3a_entry30_v1/evidence/scientific_trial_receipt.json`（整文件 SHA-256 `82a8a2b49b3633d4a6631aa1a5533b5777d6a929c41a3f70595faf9d157a93dd`），记录 `trial_id = 438`、原文字面 `status = G1_ENTRY_RANKING_NOT_ESTABLISHED`、`git_base_sha = 47ca702526c544ab4f2bb36a32afcf687ad6def9`、`scientific_trial_uid = D13-L2-STEP3A-ENTRY30-01-TKT01`
- 说明：因 `research_audit/audit.py` 白名单未直接收录 `work/*/contract/PREREGISTRATION.json` 与 `runs/evolution_ledger.jsonl`，本纪要作为经 `audit.py` 校验哈希锁定的公开间接证据锚点，精确转述上述两份原件相对路径、SHA-256、试次编号与字面状态字段。

## 2. 主账本 `runs/evolution_ledger.jsonl` 字节级同步守恒

本次同步采用双引号字符串感知的外部空白剥离法，直接从原件字节提取 `$.reserved_preregistration_ledger_record_437` 与 `$.reserved_terminal_ledger_record_438`，完整保留全部键序、字面值（含 `status = PRE_REGISTERED_RESERVED_PENDING_GOVERNANCE_SYNC` 与 `git_base_sha = 47ca702526c544ab4f2bb36a32afcf687ad6def9`）及 12 位小数尾零（如 `0.010000000000`、`0.481197030000`）：

| 项目 | 同步前 | 同步后 | 增量/摘要 |
|---|---:|---:|---|
| 行数 | `345` | `347` | `+2`（`trial_id = 437`、`438`） |
| 字节数 | `245,951` | `247,712` | `+1,761`（`437`: `866` B + `\n`；`438`: `893` B + `\n`） |
| 整文件 SHA-256 | `00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91` | `705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429` | 精确守恒 |
| 新增单行 SHA-256 | — | `437`: `076c735b58b321831d0f4c1a693b12a4c1f453e76658bb58cba1167f08b2645d`<br>`438`: `983746147a42e60a7b3995a50f19e971f12530c300a7309a7ca3208018e7d1fa` | 原样追加 |

旧卡公开件中登记的 `frozen_main_ledger_lines = 345` 属各历史工单执行时刻的冻结快照，本次治理单严禁回改任何旧卡文件。

## 3. LC5-EVO-D1.3 完整提交锚点链

1. `33cc5e0680829b9f6b587690ad78e023f7e94f4e`：D1.3 设计冻结（`handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md`，SHA-256 `40f61cc11bc8b7db45834b541eea2fb324bdde01b93566ae392cab1d34407447`，云端 L3 `VERIFIED_PASS`）。
2. `793570cac9fa92edc8080dc7888913a70034a4e0`：`D13-G0-BASE30-01`（`work/evo_d13_g0_base30_v1/DELIVERY.json`，`Step 1A` 盲态底座，`D10 × 30m` `331` 段 / `211,602` 活跃棒，云端 L3 `VERIFIED_PASS`）。
3. `db26f24605f7cb939ec2063bb3884e1c5697c144`：`GOV-D13-POST-BASE30-01`（`NOW.md` 瘦身归档，云端 L3 `VERIFIED_PASS`）。
4. `62f38b71a84b923383ae3490d700ceeaf7048885`：`D13-L2-POOL30-01`（`work/evo_d13_l2_pool30_v1/DELIVERY.json`，`Step 1B` 盲态候选池，`6,558` `AGE4` 事件 / 外折 `3,776` `H12` 干净事件 / `2,086` 独立波，云端 L3 `VERIFIED_PASS`）。
5. `b680affc439be91589f14c59332125cd77e6ca86`：`D13-L2-CAL30-01`（`work/evo_d13_l2_cal30_v1/DELIVERY.json`，`Step 2` V1 校准，工程 `VERIFIED_PASS` / 科学 `CALIBRATION_FAIL`）。
6. `dc19c278fe41f8d9b4de9c7c15e788ff904e8710`：`D13-L2-CAL30-02`（`work/evo_d13_l2_cal30_v2/DELIVERY.json`，`Step 2-REV1` V2 校准，工程 `VERIFIED_PASS` / 科学 `CALIBRATION_FAIL`）。
7. `cfaf055de8765e09481fe5cf651ba0bee134f782`：`D13-L2-CAL30-02-CLOSEOUT`（`work/evo_d13_l2_cal30_closeout_v1/DELIVERY.json`，既有合成证据补封收口，云端 L3 `VERIFIED_PASS`）。
8. `47ca702526c544ab4f2bb36a32afcf687ad6def9`：`D13-L2-CAL30-03-SCOPE`（`work/evo_d13_l2_cal30_scope_v3/DELIVERY.json`，`5` 格 `14,000` 轮作用域确认，云端 L3 `VERIFIED_PASS` + `CALIBRATION_PASS`，限定作用域 `STEP_3A_G1_ENTRY_RANKING`）。
9. `bd0db1f7a822fe0896d03916e33a3678eefc91b9`：`D13-L2-STEP3A-ENTRY30-01`（`work/evo_d13_l2_step3a_entry30_v1/DELIVERY.json`，`Step 3A` 一次性真实历史揭盲）：
   - `protocol_hash`: `343cefb2c266bdfc67285163e5d71b887a8d9a8e90616bee9d6801f695bc359b`
   - `stage_a_seal_sha256`（`work/evo_d13_l2_step3a_entry30_v1/evidence/stage_a_closeout.json`）: `744789b42c5eac09c75158e7369d9244984347e508c770131396aad35d06a710`
   - `final_prediction_seal_sha256`（`work/evo_d13_l2_step3a_entry30_v1/evidence/prediction_seal_chain.json` 链头）: `f57b600980687e06b578b488acd18f23ce6c1872db40667f4070db27909ccbcf`
   - `DELIVERY.json` SHA-256: `26b7b27d02fd0cbd23b6834afd45d9648626e7f1a77c964b3b7a367a20b72ad6`
   - `ARTIFACT_MANIFEST.json` SHA-256: `19061f6fe7a43bcfd17957fc4b8c56ee80d6c1beca84c19a6ba92fc429c5257d`
   - `REPORT.md` SHA-256: `7d164fe778950b67be961dcefd6ebbd19a60657d5151c5f4e4eb32c0451e4ffe`
   - `REDTEAM_PRIOR_SEAL.json` 正文 SHA-256: `5787a158a0cd2c5309591cc4d6bb8c90615f4ac069f7d3cb013efc0776ed2aa4`（文件 SHA-256 `23acb2e169dca38a5b2ca946b9ed7c613ccc6ad523155a1c50ce545cb7fe08c0`）

## 4. 双重独立验收结论（云端 L3 + 本地 Codex）与本地 `1×1` 审计

- **云端 L3 独立终审（`VERIFIED_PASS`）**：在双空白洁净室（文件树与 `REVIEW.zip` 独立解包）以纯标准库完成 `verify.py --public` 与 `--tamper-test` 重放；独立重算全部 `6/6` 折预测封条链；以零共享代码对 `31` 份公开 JSON 证据执行 `<= 1e-12` 数值复算；针对 `20` 项内置篡改向量与 `19` 项外部重渲染+重签黑盒攻击实现 `100%` 拦截。
- **本地 Codex 独立核验（`VERIFIED_PASS`）**：直接只读核对本地私有预测文件、`6,537` 条唯一真实首达记录、`63` 条双触子线定序记录（外折 `27` 条，`0` 条 OHLC 回聚合误差，`0` 条同棒模糊）与 `16` 态状态机边界一致。
- **本地 `1×1` 只读审计**：`work/evo_d13_l2_step3a_entry30_v1/INDEPENDENT_REVIEW_LOCAL.md`（SHA-256 `033e0b7bf784ebd38ba89760f1a4b115b88d4db80eed29c338f8b36d31beb20d`）完成 `RT-01..RT-05` `5/5 PASS`，严格遵守 `1×1` 子代理配额与先验封存时间戳顺序。

## 5. Scorer 断点续接合规披露

初次运行 Stage B 时，全部 `6` 折（`2018..2023`）的 `Predictor` 预测落盘、预测先封（`PREDICTION_SEAL`）与 `Labeler` 真实标签释放（`LABEL_RELEASE`）已全部不可逆完成；在进入 `Scorer` 前，链校验函数 `_verify_seal_chain` 因未剔除写入封条后的 `4` 个标签释放展示键触发校验报错中断。随后仅修复 `_verify_seal_chain` 的键过滤逻辑，并通过 `--resume-scorer-from-sealed` 在加密复验全部磁盘封条、预测文件、标签释放回执与首达记录后，严格从 `Scorer` 阶段只读续接评分：全程**零重训、零重预测、零重读标签、零种子与超参变动**（原始证据见 `work/evo_d13_l2_step3a_entry30_v1/evidence/scientific_trial_receipt.json`）。

## 6. 科学终态与失败机制边界

- **正式裁决**：`G1_ENTRY_RANKING_NOT_ESTABLISHED`（不可逆消费 `1` 张真实入场科学票 `D13-L2-STEP3A-ENTRY30-01-TKT01`）。
- **外折主样本与基率**：`2020–2023` 共 `3,776` 条 `H12` 干净事件 / `2,086` 个唯一因果波；标签严格守恒：`CLEAN_ADVANCE = 1,817`（事件先顺基率 `48.12%`，波权基率 `42.15%`）、`EARLY_BREAKDOWN = 1,802`（`47.72%`）、`AMBIGUOUS_SAME_BAR = 0`、`UNRESOLVED_DRIFT = 157`（`4.16%`）、`CENSORED = 0`。实测基率 `48.12%` 落在已直接校准高功效区间 `(0.20, 0.50]` 内（最近锚点 `0.50`），排除低基率功效不足假阴性。
- **四臂四折均波权 AUC**：`M0 = 0.498710`、`M1_unordered = 0.517413`、`M1_L2_01 (S1) = 0.517640`、`M1_L2_02 (S2) = 0.515406`（详见 `work/evo_d13_l2_step3a_entry30_v1/evidence/auc_by_fold.json`）。
- **双槽核心增量与 `calendar_5d` 三聚类 95% 保守包络（`B = 20,000`）**：
  - `S1`（`M1_L2_01`）：`S1 vs M0 = +0.018929`（`p = 0.049348`，三聚类 `LCB_0.025 = -0.003646`）；`S1 vs Unordered = +0.000227`（`p = 0.463227`，`calendar_5d` 三聚类 95% 保守包络 `[-0.004591, +0.005140]`）；子门 `3/8` 通过（`G0/G4/G5` 通过，首败 `G1_NOMINAL_HOLM`）。
  - `S2`（`M1_L2_02`）：`S2 vs M0 = +0.016696`（`p = 0.069097`，三聚类 `LCB_0.025 = -0.005423`）；`S2 vs Unordered = -0.002007`（`p = 0.824859`，`calendar_5d` 三聚类 95% 保守包络 `[-0.006293, +0.002345]`）；子门 `1/8` 通过（仅 `G0` 通过，首败 `G1_NOMINAL_HOLM`）。
  - 分歧报警对照（`q = 0.20`，非投票诊断）：`S1` `OrderedOnly`（`53` 条）先顺率 `43.40%` 低于 `UnorderedOnly`（`74` 条）`63.51%`；`S2` `OrderedOnly`（`38` 条）`47.37%` 低于 `UnorderedOnly`（`97` 条）`55.67%`。
- **失败机制边界与不抢救原则**：固定 `AGE4` 两个冻结槽位（`S1` 与 `S2`）正式停止晋级，严禁事后放宽阈值、改选年份/品种或二次重跑抢救。但导致本次固定两槽未建立增量的具体机制（含 `H-A..H-D` 分流假说、`T03 = 0` 中层 `NEVER_WEAK` 表达退化、主动推升与历史滚出混淆、以及背景状态机交互 `B×S`）尚未由本单区分，留待未来另立新题设计验证。

## 7. 内折边界核验（`inner_h12_strict_check.json`）

- 2017/2018 年末内折墙钟截断与严格 `H12` 棒序截断差异计数 `inner_wallclock_vs_bar12_diff_count = 2`（分布：`train_2018 = 0`、`train_2019 = 1`、`val_2018 = 2`、`val_2019 = 0`）。
- 严格口径重估产物 `work/evo_d13_l2_step3a_entry30_v1/evidence/inner_h12_strict_check.json`（SHA-256 `2432a298e39b6a3d1aa8f974548bcf72f01355aaabf1a1ce2a19e5d762a62774`）确认 `reversal_detected = false`（`S1` 增量不变，`S2 vs Unordered = -0.001047`，两槽 `8` 门状态零翻转）；连同 `long_block`（`10d/30d`）与 `ambiguity_direction` 检查，全部 `3` 项稳健性核验均为 `0` 项翻转挂起。

## 8. 真实历史数据暴露范围与物理禁区

- **已暴露真实历史范围**：`D10 × 30m` `l4_common_age4` `2016–2023` `H12` 首达标签（共 `6,537` 条唯一事件，其中 `2020–2023` 外折 `3,776` 事件的真实首达与模型评分结果已正式观察）。未来任何针对同一 `D10 × 30m` `2016–2023` 历史域的新设计或再评估，必须永久披露本次历史暴露与设计继承关系。
- **物理零触碰硬锁**：`2024 (A24)`、`T5` 转移品种、`OOT_2025`、`Vault_2026`、金银（`SHFE.au/ag`）、`MT4`、手绘样本库结局以及 `l1_equal_weight` 全表真实标签均保持 `0` 次打开、`0` 行读取（详见 `work/evo_d13_l2_step3a_entry30_v1/evidence/exposure_summary.json`）。

## 9. `M0` Platt 常数回退与报警预算解读边界

- 在 `2020 / 2021 / 2023` 三个外折中，`M0`（`8` 列基线）因内折 OOF Platt 校准斜率非正，按冻结协议触发 `PLATT_NON_POSITIVE_SLOPE_OR_NON_FINITE_FALLBACK_TO_TRAIN_BASE_RATE` 回退为训练集波权基率常数概率（`platt_fallback_count = 3`，仅 `2022` 年正常收敛；详见 `work/evo_d13_l2_step3a_entry30_v1/evidence/prediction_seal_chain.json` 与 `work/evo_d13_l2_step3a_entry30_v1/evidence/calibration_diagnostic.json`）。
- 由于常数概率在阈值处产生 `2,815` 条平票堆叠，按冻结 `>= threshold` 规则执行时，`M0` 在名义 `q = 0.20` 报警预算下的实际报警率升至 `85.12%`（`3,214 / 3,776`；详见 `work/evo_d13_l2_step3a_entry30_v1/evidence/alarm_budget_diagnostic.json`）。
- 边界结论：该现象属冻结引擎确定性规范下的工程合规行为，不影响主检 `AUC`（常数概率外折 `AUC = 0.500000`）与 `S1/S2 vs M1_unordered` 主对比（`M1_unordered / M1_L2_01 / M1_L2_02` 均 `0` 次回退、实际 `q = 0.20` 报警率 `22.35%~23.91%`）；但在报警预算命中率对比中，`M0` 的 `q = 0.10 / 0.20 / 0.30` 指标仅反映接近全池基率，不能解读为受控稀疏报警基线。

## 10. 下游门禁冻结状态

- `Step 3B = DEFERRED`（严禁混入或自动启动动态出场与交易回测）
- `G2_FORMAL_PROMOTION = NOT_AUTHORIZED`（`G2` 仅作零额外训练诊断，无正式晋级授权）
- `NEXT_SCIENTIFIC_TICKET = NOT_ISSUED`（及 `X20_SHORT_WINDOW / EV03 / EV21 / EV30 = NOT_ISSUED`、`W23_P2 = HARD_BLOCKED`、`NEXT = NONE`）

## 11. 验证器历史加固闭环（`NB-L3-CAL30-03-01`）

- 来自 `CAL30-03-SCOPE` 云端 L3 审计的加固项 `NB-L3-CAL30-03-01` 已在 `bd0db1f7` 完全闭环：覆盖 `work/evo_d13_l2_step3a_entry30_v1/evidence/summary.json` 全部 `21/21` 个严格整数镜像字段的类型与跨源值一致性断言及重复 JSON 键拒绝检查（详见 `work/evo_d13_l2_step3a_entry30_v1/evidence/nb_l3_cal30_03_01_closeout.json`）。

## 12. 后续新工单强制验证规范（`NB-L3-STEP3A-01`）

- 由本次 Step 3A 云端 L3 审计转入的强制规范 `NB-L3-STEP3A-01` 适用于后续一切新签发工单的 `verify.py`：
  1. `evidence/summary.json` 顶层字段集合必须与代码声明白名单**严格相等**（未知键拒绝、缺失键拒绝、重复 JSON 键拒绝）；
  2. 每个顶层字段的运行时类型必须严格一致（区分 `bool` 与 `int`）；
  3. 全部汇总镜像字段必须从各自权威子证据逐项重推校验，禁止仅做存在性或子集检查。
