# E02（LC5-RC2 · WO-R2-ATR60-02 A · 路径 1A 慢尺度分母归因）独立终验与封板归档

- **日期**：2026-12-16
- **工单 / 设计版本**：`E02`（`WO-R2-ATR60-02 A` · 只换目标分母，检验波动率之外是否存在慢尺度净推进形态增量 · 按 ZPJ 拍板的【路径 1A】执行：Step 1 v1 → Step 1 Rev.2 → Step 2 `N=2,000` 正式校准 → Step 3 外折一次性 `0` 调参揭盲收官）· 依据 [BLUEPRINT_RC2.md](../../handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2.md)（已核 [BLUEPRINT_RC2_1.md](../../handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md) `E02` 条款一致）、[E02_ANTIGRAVITY.md](../../handoff/lifecycle_to_batch5_20261216/E02_ANTIGRAVITY.md) 与 [E02_GEMINI.md](../../handoff/lifecycle_to_batch5_20261216/E02_GEMINI.md)
- **最终工程与流程裁决**：**`ACCEPT_E02_COMPLETE`**
  - **正式统计校准状态**：`CALIBRATION_PASS(E02_A2_30M_PIPELINE_WITH_S2_G1_294W_1DELTA_HOLD_RULE)`（继承自 Step 2 `62434ca5212607b941dd4940dbafd3926ace77fe`，`14 × N=2,000 = 28,000` 次完整重复 `0` 失败）
  - **唯一主检验（`m=1`：`A2 30m` `Train Y60 -> Eval Y60` `V1 + Sparse_Top5 vs V1`）科学裁决**：**`HOLD`（`HOLD_UNDERPOWERED_AT_1DELTA_294W`）**
  - **实质业务定性**：点估计为负（`ΔAUC = -0.00472`，`p_one = 0.6866`），8 组旧冻结分数切 `Y60` 全面坍塌 `-0.0083 ~ -0.0441`（证实旧表观高 AUC 源于 `ATR14` 短期波动压缩分母伪影），10 子块 `0/10` 通过 `m=10` Holm 校正，且前 `10%` 大趋势自然波右尾召回率显著恶化（`-9.76pp` / `-12.72pp`）；虽因 `A2 30m` 外折 `294.0 波/年` 有限样本下 95% 保守上界（双侧 `+0.01779` / 单侧 `+0.01423`）未压至 `< +0.010` 而按 `S2-G1` 预注册防误杀契约记为统计 `HOLD`，但**实质已明确排除将该旧触发点单边 `H32` 幅度模型直接送入入场过滤（`X20`）的价值**。
  - **复验分级声明**：`CODE_AND_SYNTHETIC_FULL_REPLAY + REAL_D10_ARTIFACT_ONLY`（云端 Linux `x86_64` 干净隔离重放 + 精确 Wilson / Holm 独立复算 + AST 零禁区/零插值扫描 + 内置 `12/12` 与云端重签清单 `7/7` 对抗反测全过；原始商业行情、特征矩阵与逐行标签零出域）
- **签收链路**：Antigravity 施工封包（Darwin-arm64）→ Gemini 云端独立终验（`ACCEPT_E02_COMPLETE`，2026-12-16）→ ZPJ 书面确认签收、授权单行只增入账 `runs/evolution_ledger.jsonl`（`trial_id = 409`）并起草 `E03` 草案（2026-12-16）

---

## 1. 提交链、只读封存包与全局账本只增对账

| 资产 | 核定值 | 状态说明 |
|---|---|---|
| 原封板代码基线 | `codex/stop-r2p1-closure-archive` @ `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93` | 零改动 |
| E00 / E01 上游已签收封存包 | `E00_REVIEW.zip` `e71ebb627637593a1d53890cc6412efba098e8030f497fe70553c1b839c6fa77`<br>`E01_REVIEW.zip` `30070669e0eadc3c0caf5fd97f67b68877ecbf869fb14dcfd411a808eeed0111` | 字节级零改动 |
| E01 封板与 E02 草案过审提交 | `ag/e01-closure-and-e02-draft-review` @ `45f4857473d69b65470034f6890a482853b89e1d` | `APPROVE_E02_DRAFT_PATH_1A` & `ACCEPT_ADDENDUM_REV1_1` |
| E02 Step 1 v1 预检封存提交 | `ag/e02-step1-preflight-review` @ `73ed538441f7af87f67ec909eb413233f3a12680` | 盲 `Y` 191 列父图通过，发现 `REV-S1-01..04` 统计线束偏差未耗正式种子；`E02_STEP1_REVIEW.zip` SHA-256 `9b69a8287a6c1b97afe16b5962fc2dcd2a4446a228834d226b7ed00ed0eb8ea7` |
| E02 Step 1 Rev.2 签收提交 | `ag/e02-step1-rev2-preflight-review` @ `3f40caf3c1aa063c6228bcddf9ede9d8c9433c11` | `ACCEPT_E02_STEP1_PREFLIGHT`；`E02_STEP1_REV2_REVIEW.zip` SHA-256 `1ecbc69551daec9cd80cf31bf4610755106463f09fac7e91a197f4616f80966c` |
| E02 Step 2 正式校准签收提交 | `ag/e02-step2-calibration-review` @ `62434ca5212607b941dd4940dbafd3926ace77fe` | `ACCEPT_E02_STEP2_CALIBRATION`（`14 × 2,000` 全过）；`E02_STEP2_REVIEW.zip` SHA-256 `8ee896d89d2156db879e151c114f5cc604f13717e34075228aa2f83c9087b601` |
| **E02 Step 3 整单终验提交** | **`ag/e02-step3-unblind-closure-review` @ `04f6061d809dc98fcfbecbc0ba63bb84b666e4b8`** | 相对 `62434ca5` 严格只增 `25` 个 Step 3 脱敏文件，`0` 修改、`0` 删除 |
| **脱敏终验包 `E02_STEP3_REVIEW.zip`** | **`32` 文件，`207,048 B`，SHA-256 `239e465392345be88e7bedacf8ffd331fa8155de9becf6b0163e7f4825206d23`** | `0` `.parquet/.npz/.npy/.pt/.pkl/.csv`、`0` 特征/逐行标签切片、`0` 符号链接、`0` 个人绝对路径 |
| 受保护资产对账 | `87 / 87` 上游受保护资产 `100%` 守恒（`work/e02_atr60_denom_v1/PROTECTED_RECONCILE_STEP3.json`） | `work/e02_atr60_denom_v1/` 全部已审文件现整体转为只读封存 |
| **全局试验账本 `runs/evolution_ledger.jsonl`** | **严格只增 `1` 行：`317 -> 318` 行（新增第 `318` 行 `trial_id = 409`）** | 前 `317` 行（`208,128 B`）SHA-256 `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563` `100%` 字节守恒 |

---

## 2. Gemini 独立终验核实的核心工程与科学结果

1. **盲 `Y` 路径 1A 父图、三重折清洗与严格去同源隔离（PASS）**：
   - 全程严格只读复用 `work/e01_data_bridge_v1/d_only_cache/`（`0` 次打开混合 `local_cache`，`0` 行 `>= 1704067200` / `T5` / `strategy-research-v2` 物化）；`18` 个 `< 60%` 有效率槽位（`5` 个旧 `w128` 周期槽 + `13` 个高缺失 `W` 列）物理标 `HOLD` 剔除，`0` 静默插值、`0` 填零。
   - `OBS-E02-01` 物理剔除 `R` 全列及 `4` 列无方向波动/振幅尺度比（`K_phys__atr_ratio_14_60`、`K_phys__range_compression_5_20`、`K_phys__gap_abs_mean5`、`S_compact_16D__range_atr`），锁定 `191` 列 `100%` 有限纯形态主池 + `37` 列结构缺省非插值子集诊断列；`OBS-E02-02` 在单周期表物理去重共线 `TF×*` 交互列并在双周期 `A1 10m/15m` 保留；全部外折预测概率在揭盲计分前固化哈希（`forecasts_frozen_before_outer_scoring = true`）。
2. **`Control-N3_v3` `14 × N=2,000` 正式统计校准与 `S2-G1` 有限样本防误杀契约（PASS）**：
   - 保持 `δ = +0.010` 与主检单侧 `0.05`（`m=1`）零放宽，每一次重复完整重跑标准化、Ridge 对 `V1` 残差化、Top-5 选列、内折 `C` 选择与校准：
     - `11` 组零假设与反例环境全部落入精确 Wilson `0..126` `PASS` 带：`REAL_A2_30M_V3B` 单侧拒绝 `10 / 2,000`（`0.50%`）、完整 `G1` `7 / 2,000`（`0.35%`）；`SYNTH_N2_V3B = 82 / 2,000`、`SYNTH_N2_STEP_V3B = 107 / 2,000`、`SYNTH_P2_COUNTEREXAMPLE = 43 / 2,000`；
     - 功效环境：`SYNTH_P1_2DELTA = 2,000 / 2,000` `PASS`；`500 波/年` `SYNTH_P1_DELTA = 1,482 / 2,000`（`74.10%`，贴近信息论 Oracle 理论上限 `75.31%`）；伴随渐近环境 `1,500 波/年` `SYNTH_P1_DELTA_1500W = 1,995 / 2,000`（`99.75% >= 1,636`）`PASS`。
   - 据此锁定 `S2-G1` 契约：真实 `A2 30m` 外折仅 `1,176 波 / 4 年 = 294.0 波/年`（`1δ` 理论功效天花板 `~57% < 80%`），当非显著且 95% 保守上界 `>= +0.010` 时必须记为统计 `HOLD` 而非虚报等价于零。
3. **旧评分桥（证伪 `ATR14` 分母压缩伪影，PASS）**：
   - 在 `A2 30m` 外折共同有效行集（`9,750` 行，`y14_obs01b_vs_legacy_y_primary_mismatches = 0`，波权基率 `Y14 = 0.59024` vs `Y60 = 0.58970`，双题同号率 `96.09%w`）上，`WO-R2-PARSIMONY-01` 的 `8` 组冻结折外分数切 `Y60` 后 `4` 年均波权 AUC 全部下跌 `-0.00828 ~ -0.04414`：其中原领先的 `prob_TrainOnly_Top5_Pure` 从 `0.57476` 暴跌 `-0.04414` 至 `0.53063`，反低于纯波动基线 `prob_R_vol_only`（`0.53296`）。
4. **唯一主检验（`m=1`）、新 `2×2` 交叉矩阵、`P1-05` 归因关、10 子块诊断与右尾保护（PASS -> `HOLD`）**：
   - **`A2 30m` 新 `2×2` 矩阵（`15,827` D 行 / `9,750` 外折行 / `1,176` 波）**：
     - `Train Y14 -> Eval Y14`：`V0 = 0.57499`、`V1 = 0.57432`、`V1 + Sparse_Top5 = 0.55219`（`ΔAUC = -0.02213`，`p_one = 0.9971`）；
     - **`Train Y60 -> Eval Y60`（唯一主检 `m=1`）**：`V0 = 0.52439`、`V1 = 0.52170`、`V1 + Sparse_Top5 = 0.51698`，**`ΔAUC = -0.00472`**（`20,000` 次双聚簇双侧 95% CI `[-0.02840, +0.01779]`，单侧 95% 下界 `-0.02460`，单侧 95% 上界 `+0.01423 >= +0.010`，`p_one = 0.68662`；分年 `2020: -0.04608`、`2021: -0.01979`、`2022: +0.02326`、`2023: +0.02372`［`2/4` 正］；`(symbol × year × tf)` 层内 `-0.00209`；留一品种最小 `-0.01234`）。
   - **`P1-05` 固定强波动归因关**：严格使用内折 `sel_in_idxs` 无泄漏折外重拟校准，判 `PRIMARY_V1_BELOW_G1_NO_PROMOTION`（`v1_underfit_flag = false`、`strong_control_proxy_hold = false`，纯 `raw q` 代理对 `V1 / V1_spline / V_vol_tree` 仅 `+0.00159 / +0.00171 / 0.00000 < 0.005`，五分位层内 `-0.00304`）。
   - **10 子块形态诊断（`m=10` Holm-Bonferroni）**：`0 / 10` 子块通过多重检验校正（最高 `T_compact_14D` 单块 `+0.01279`，`p_raw = 0.0822`，`p_Holm = 0.8225`）。
   - **右尾 Top 10% 大趋势自然波召回保护（`overall_right_tail_passed = false`）**：在 `120` 个大趋势外折波上，因果训练折 `70` 分位阈值预算下召回率从 `0.3081` 降至 `0.2105`（`-9.76pp`，漏报 `81 -> 96` 波），折内等比例 Top 30% 预算下从 `0.4433` 降至 `0.3162`（`-12.72pp`，漏报 `68 -> 84` 波）。
5. **隔离附表、`OBS-01b` 双向整数 Tick 有理数审计与 L 档资源预算（PASS）**：
   - `A2 60m` 独立 `HOLD` 诊断表（`HOLD_PARTIAL_CACHE_24P59PCT`，`2,229` D 行 / `906` 外折行，未混入主表投票）：`Train Y60 -> Eval Y60` `ΔAUC = -0.07409`（`p = 0.9754`）。
   - `A1 10m/15m` 独立短周期附表（`70,114` D 行 / `44,458` 外折行，保留 `TF×*`）：`Train Y60 -> Eval Y60` `V1 = 0.53227 -> Cand = 0.53797`，`ΔAUC = +0.00571`（双侧 95% `[-0.00305, +0.01444]`，单侧下界 `-0.00162 <= 0`，`p_one = 0.1010`，`full_g1 = false`，右尾保护 `false`；`10m +0.00957 / 15m +0.00444`）。
   - `OBS-01b` 在 `A2 30m`（`15,827`）、`A2 60m`（`2,229`）、`A1 10m/15m`（`70,114`）合计 `88,170` 行上对 `Y14(/14)` 与 `Y60(/60)` 双向整数 Tick 有理数审计 `0` 边界翻转；Step 2+3 累计耗时 `3.3865h / 9.6h` 墙钟、`14.7456 / 57.6` 核时、`0` GPU。

---

## 3. 永久继承边界与下游工单准入状态（`BLUEPRINT_RC2.md` §10）

1. **永久台账继承与成交桥硬阻塞**：
   - 继续携带 `INC-E01-S2-01` 历史事故脚注（`e02_new_locked_domain_exposure = false`）；
   - `FILL_BRIDGE_G0` 维持 **`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`**——未另立独立微工单完成零 `2026` 依赖的 `core_v2` 成交桥签收且未过 `X20` 前，**严禁开启 `A31–A35` 与 `V41`**。
2. **下游工单申请资格矩阵**：
   - **`X20`（候选冻结桥）**：**不通过 / 禁送（`BLOCKED`）**——`E02` 单边 `H32` 幅度模型无正增量且损伤大波右尾，不得送入 `X20`。
   - **`E03`（`WO-R2-ATR60-02 B` · `WORLD_CLOSE` 四态首达路径先后与失守非劣效验证）**：**具备申请资格（`ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER`）**——按 `BLUEPRINT_RC2.md` §05 E02 第 349 行与 §10，`E02` 单边远点结果绝不否决 `E03` 首达先后检验（检验同样形态输入能否预测“明确先上 `+1.5 ATR60` 且不先破 `-1.0 ATR60`”）。
   - 并行独立线 **`E04` / `W20` / `U20` / `R20` / `H20`（受 `ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1` 约束）**：均具备独立申请资格，须由 ZPJ 逐单书面签发。

- **下一单草案入口（纯文档草案，待云端 Gemini 会审，尚未签发施工）**：
  - [E03_ANTIGRAVITY.md](../../handoff/lifecycle_to_batch5_20261216/E03_ANTIGRAVITY.md)
  - [E03_GEMINI.md](../../handoff/lifecycle_to_batch5_20261216/E03_GEMINI.md)
