# LC5-EVO-D1.3｜`D13-L-LIFECYCLE-PRE20-01` V1.0 正式施工规范（终版冻结 · 无省略）

## 自然行情生命周期发现、均线动态序时机制与 F07 因果入场时机研究

> **工单编号**：`D13-L-LIFECYCLE-PRE20-01`  
> **版本号**：`V1.0 (FINAL_EXECUTING_SPEC)`  
> **签发方**：ZPJ（拍板方案 2）× 云端 L3 总审官（Gemini，合并 Codex V0.9 草案 + Muse 四项补强 + 云端硬锁 `L05–L13`）  
> **执行方**：本地 Antigravity（CPU Only，`GPU_HOURS = 0`）  
> **前置基准**：Phase 1 公共地基双审正式封板（`8832f56d`，`CORE_V1 = EXT_V1 = DISCOVERY_INTERFACE_V2 = FROZEN`，`FOUNDATION_PHASE_1 = COMPLETE`）  
> **研究域授权**：`PRE20_DISCOVERY_OUTCOME_USED = TRUE`（仅限 `< 2020-01-01 UTC`，即 `< 1577836800`）；`NEW_OUTER_TICKETS = 0`；`2020–2026` 外折与跨品种迁移库绝对锁定；`ZERO_HUMAN_CHART_REVIEW = LOCKED`（本单 `0` 图表输出）；`MT0` 暂缓不立工单。

---

## §1　工单身份、上游指纹锚定与治理红线

```text
WORK_ORDER                               D13-L-LIFECYCLE-PRE20-01
VERSION                                  V1.0 (FINAL_EXECUTING_SPEC)
PHASE                                    PHASE_2_DISCOVERY
EXECUTOR                                 ANTIGRAVITY
COMPUTE_TIER                             L / CPU_ONLY

REPOSITORY                               /Users/zpjing/Downloads/ProjectAI/S_Research
BRANCH                                   codex/stop-r2p1-closure-archive
PARENT_COMMIT                            8832f56d8e8d04b091e568875c3ef9396a7ed4b3
UPSTREAM_CORE_COMMIT                     fe436f6d64bb4cd817c84c5d089afaa5862a76fe
WORK_DIRECTORY                           work/evo_d13_l_lifecycle_pre20_v1/
UPSTREAM_EXT_DIRECTORY                   work/evo_d13_fsm_ext_blind_v1/
UPSTREAM_CORE_DIRECTORY                  work/evo_d13_fsm_core_s_blind_v1/

# 已验证精确 SHA-256 锚点（开工与完工双端必须零漂移核验）
EXT_PROTOCOL_HASH                        829b2b7df54608ac7b6863c826964b4da92671638e1db41e25b0f95cd48b9c47
EXT_ARTIFACT_MANIFEST_SHA256             1fd2ada74ef063465805f9f6e4b7f72c4339e3360f2155937669eee348f55f32
EXT_DELIVERY_SHA256                      b7036caf1f36e568925419a22eb9880537a9afcb95d60e71ba0b4e05e4e660cb
EXT_REVIEW_ZIP_SHA256                    4c270bb0da612032b9faa14d00bda73e9306540f4ae7f159788f907002d89a08
EXT_PRIOR_SEAL_SHA256                    fc4dcee09c24149a2d7675b4ccb85ba8f0c606912409581c7d65df832cda29db
CORE_PROTOCOL_HASH                       09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d
CORE_MANIFEST_SHA256                     4d7b557408fb04ee17ff00d787ab64be50e99ef372d3671133ec7570ce78fffe
CORE_INTERFACE_V1_SHA256                 c821a554dfbaa17b0790a871aefa14458a2ff3bf4b371f4a36229f3904c8ce04
INVENTORY_PROTOCOL_HASH                  7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842
STATIC_COST_D10_SHA256                   8eaaef22cafc8dcb7e139ed67245c395a96698f4b679d94ed9896c18036576bc
LEDGER_SHA256                            705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429

# 治理状态与研究边界红线
CORE_V1                                  FROZEN
EXT_V1                                   FROZEN
DISCOVERY_INTERFACE_V2                   FROZEN
FOUNDATION_PHASE_1                       COMPLETE
BASE_TIMEFRAME                           30m
DOMAIN                                   PRE20_ONLY (< 1577836800)
DECISION_BARS                            91024
EVENT_RECORDS                            402834

PRE20_DISCOVERY_OUTCOME_USED             TRUE
NEW_OUTER_TICKETS                        0
OUTER_2020_2023                          LOCKED
YEAR_2024                                LOCKED
OOT_2025                                 LOCKED
VAULT_2026                               LOCKED
TRANSFER_SYMBOLS_5                       LOCKED
GPU_HOURS                                0
ACCOUNT_BACKTEST                         NOT_AUTHORIZED
DYNAMIC_EXIT_OPTIMIZATION                NOT_AUTHORIZED
ZERO_HUMAN_CHART_REVIEW                  LOCKED
IMAGE_OR_CHART_OUTPUT_FILES              0
STEP_3B                                  DEFERRED
G2_FORMAL_PROMOTION                      NOT_AUTHORIZED
MT0_WORK_ORDER                           DEFERRED
```

### 1.1 物理隔离与保护文件铁律
1. 开工前核对 `git rev-parse HEAD == 8832f56d8e8d04b091e568875c3ef9396a7ed4b3`、分支 `codex/stop-r2p1-closure-archive`、暂存区为空；不符立即停机上报，严禁切分支、reset 或清理用户文件。
2. 严禁读取内容、修改、暂存或删除用户预存保护文件：
   - `quant_lib/diagnostics/triage_samples_pool.json`
   - `quant_lib/diagnostics/triage_bars/TRG-0130.json`
   - `handoff/` 目录内全部文档（严禁随本卡提交；本施工令写入 `handoff/` 后不得暂存）
3. 严禁修改 `work/evo_d13_fsm_ext_blind_v1/`、`work/evo_d13_fsm_core_s_blind_v1/`、`work/evo_d13_fsm_inventory_v1/`、其他任何旧卡目录、`quant_lib/`、`market-data/`、`research_audit/`（保持 `34` 条记录零漂移）、`NOW.md`、`runs/evolution_ledger.jsonl`（保持 `347` 行 / `247,712` B / `705bd062...`）、`scripts/check_d121_public_whitelist.py`。
4. 全程强制设置 `PYTHONDONTWRITEBYTECODE=1` 且 `TMPDIR="$PWD/work/evo_d13_l_lifecycle_pre20_v1/private_local/tmp"`，计算进程禁止联网，禁止向旧卡写 `.pyc` 或临时文件。
5. 本单**严禁直接读取 `market-data/` 原始外部行情**，所有 30m 输入必须且仅能通过运行时输入防火墙从已冻结的 `CORE V1`（16 表）与 `EXT V1`（5 表）及 `static_cost_table_d10.json` 读取。

---

## §2　输入消费纪律与 `DISCOVERY_INTERFACE_V2` 防火墙（含 `NB-L3-EXT01-01..04` 继承）

本单必须严格消费 `work/evo_d13_fsm_ext_blind_v1/contract/DISCOVERY_INTERFACE_V2.json`（`584` 字段）与 `FOUNDATION_REGISTRY.json`（`17` 模块）：

1. **默认自主发现通道（`V0..V5`，共 `440` 个 `FOUNDATION_PRIMITIVE` 字段）**：
   - `V0_RAW_OHLC`（84）、`V1_MA_KINEMATICS`（104）、`V2_MA_CONTRIBUTION`（122）、`V3_ATOMIC_RELATIONS`（110）、`V4_ATOMIC_EVENTS`（8）、`V5_MARKET_PRIMITIVES`（12）。
   - `F01 / F02 / F03 / F04 / F06 / F07` 的主自主发现通道**默认且仅限 `V0..V5` + 按需算子（如 `L03` `B_n(t)` 与 `R28` 任意均线对）**，禁止静默混入任何 `V6 / V7 / V8` 字段。
2. **显式参考通道（`V6_REFERENCE_VIEWS` 108 字段 / `V7_PATTERN_VIEWS` 2 字段）**：
   - 仅允许在 **`F05` 背景交互**与**旧 S 体系对照基线**中按名显式激活，且必须在 `discovery_trial_results.parquet` 的 `view_channel_used` 与 `reference_view_explicit=True` 中登记，严禁伪装为自主发现原语。
3. **永久预测禁区（`V8_AUDIT_ONLY`，34 字段，含全部 5 项时段时钟列）**：
   - 任何预测模型（`P0..P5` 及 `F01..F07`）均**绝对禁止**摄入任何 `V8_AUDIT_ONLY` 字段；仅可用于审计对齐与因果时钟校验。
4. **未注册字段策略**：`unregistered_field_policy = REJECT`；任何不在 `DISCOVERY_INTERFACE_V2` 或本单 `CAUSAL_FEATURE_ALLOWLIST.json` 明确登记的衍生列，均不得进入模型输入。
5. **四项云端遗留验证器加固（`NB-L3-EXT01-01..04`，本单 `verify.py` 原生必做）**：
   - `NB-L3-EXT01-01`：`verify.py --public` 必须对 `V0..V5` 中**每一个字段**全量断言 `semantic_layer == "FOUNDATION_PRIMITIVE"` 且 `learning_permission == "ALLOWED"`，禁止仅做部分字段名黑名单。
   - `NB-L3-EXT01-02`：必须显式断言 `p2_forbidden_sequential_fields` 必含完整 6 项核心集、`semantic_layers_enum_4` 严格为精确 4 元集合、且上游 `daily_ma60` 分类标签为 `STRUCTURAL_WARMUP_LIMIT`。
   - `NB-L3-EXT01-03`：必须将上游 `R21` 跨段交易日基线 `(total=6568, rollover=95, day_night=58, night_split=37)` 绑定到 `UPSTREAM_BINDING.json` 并交叉断言相等，拦截保和互换篡改。
   - `NB-L3-EXT01-04`：必须用 `verify.py` 现场扫描全部 `.py` 文件重算物理行与路由 SLOC 占比，并与 `evidence/code_budget.json` 双向断言逐项一致（误差 `<= 1e-6`）。

---

## §3　Stage A：纯价格自然波段、双视图物理隔离与因果契约（`L05 / L06 / L07`）

Stage A 不接触任何开发域预测结局评价（仅冻结契约、状态机、因果特征与合成测试），必须先于 Stage B/C 通过全套单元测试与 Prefix Invariance 对抗门。

### 3.1 纯价格自然波段与前向结局双定义族（硬锁 `L05`）

**绝对红线**：波段与结局标签构造严禁读取任何均线、斜率、S 恢复状态、七类拓扑、ME 门、`AGE4`、扣抵优势或人工样本标签。全部计算严格限制在同 `(symbol, contract_id)` 连续段内，**严禁跨约或跨缺口拼接**。

#### 定义族 A：`L-PRICE-A`（事后自然波段 — 仅用于事后普查、阶段解剖与匹配反例，**严禁直接作为实时预测目标**）
- **价格尺度**：主定义采用 `ATR60_raw`（取自已冻结 `CORE` 连续表）；敏感度平台复核支持 `ATR14_raw`（用于 `L11`）。
- **方向变化阈值**：主阈值 `theta = 1.0 * ATR60_raw`；平台邻域 `theta in {0.5, 1.0, 2.0} * ATR60_raw`。
- **防棒内前视确定性状态机（`L05` 铁律）**：
  - 主状态机**严格仅使用收盘价序列 `C_t`**（杜绝单棒 `H_t - L_t >= theta` 时猜棒内先高后低的二义性）。
  - 冻结极值基准 ATR 规则：当新候选极值 `C_{p*}` 形成并更新时，锁定该极值棒 `p*` 当时已知的因果尺度 `A_{p*} = ATR60_raw(p*)`（若 `A_{p*}` 缺失或 `<= 0`，置 `UNKNOWN_MISSING_ATR`，不触发波段）。
  - 状态转移（多空严格镜像）：
    - 初始态 `INIT`：记录首根有效棒的参考价 `C_0` 及 `A_0`；当 `|C_t - C_0| >= theta_0` 时进入首个确立方向 `UP`（若 `C_t > C_0`）或 `DOWN`（若 `C_t < C_0`），并记录 `pivot_bar_idx` 与 `confirmed_bar_idx = t`。
    - `UP` 态（追踪运行最高收盘 `C_peak` 及对应 `A_peak`）：若 `C_t > C_peak` 则更新峰值与 `A_peak`；若 `C_peak - C_t >= theta_peak`，则**于棒 `t` 确认上行波段结束**（`pivot_bar_idx = peak_idx`，`confirmed_bar_idx = t`，确认延迟 `confirm_lag_bars = t - peak_idx`），并切入 `DOWN` 态，以 `C_t` 作为新 `trough`。
    - `DOWN` 态：与 `UP` 严格对称（`C_t < C_trough` 更新谷值；`C_t - C_trough >= theta_trough` 确认下行波段结束）。
    - **段尾 / 缺口 / `2019-12-31` 边界右删失**：任何尚未触发反转确认即遇到合约切换、数据缺口或 `PRE20` 截止边界的末尾段，必须显式标注 `censoring_status = RIGHT_CENSORED`，**严禁截断强行当作完整波段或失败样本**。
  - **自然波段属性记录（写入 `natural_wave_index.parquet`）**：`wave_id`, `symbol`, `contract_id`, `direction in {+1, -1}`, `start_bar_idx`, `end_bar_idx`, `start_confirmed_bar_idx`, `end_confirmed_bar_idx`, `duration_bars`, `amplitude_atr`, `max_internal_pullback_atr`, `internal_pullback_count`, `wave_class`（按客观幅度和时长划分：`SUSTAINED_TREND` / `FAILED_LAUNCH` / `CHOP_RANGE` / `RIGHT_CENSORED`）, `theta_atr`, `atr_scale_name`, `definition_version`。

#### 定义族 B：`L-PRICE-B`（前向因果成熟窗 — **Stage C 实时预测与 P0..P5 消融的唯一合法主目标族**）
- 在任意决策棒 `t`（多空严格镜像 `s in {+1, -1}`）及成熟窗口 `H in {8, 16, 32}` 棒上，要求 `t` 至 `t+H` 全部处于同一 `(symbol, contract_id)` 无缺口连续段内，且严格满足 `close_ts(t) < 1577836800` 且 `close_ts(t+H) < 1577836800`。若区间跨越合约切换、数据缺口或超出 `PRE20` 边界，一律标 `maturity_status = RIGHT_CENSORED`，不得参与该 `H` 的评价分母。
- 对合法完备样本计算（以 `A_t = ATR60_raw(t) > 0` 为分母，缺失标 `UNKNOWN_MISSING_ATR`）：
  1. 净推进：`fwd_net_atr_h{H}(t, s) = s * (C_{t+H} - C_t) / A_t`
  2. 最大有利偏移：`fwd_mfe_atr_h{H}(t, s) = max(0, max_{1<=j<=H} s * (E^+_{t+j} - C_t) / A_t)`（多头 `E^+ = H_{t+j}`，空头 `E^+ = L_{t+j}`）
  3. 最大逆向偏移：`fwd_mae_atr_h{H}(t, s) = max(0, max_{1<=j<=H} s * (C_t - E^-_{t+j}) / A_t)`（多头 `E^- = L_{t+j}`，空头 `E^- = H_{t+j}`）
  4. 前向路径效率：`fwd_er_h{H}(t) = |C_{t+H} - C_t| / sum_{j=1..H} |C_{t+j} - C_{t+j-1}| in [0, 1]`（分母为 `0` 置 `None`）
  5. **三类标准无前视预测任务（均在匹配母池上多空镜像评价）**：
     - `TASK_CONT_H{H}`（顺向持续推进）：`fwd_net_atr_h{H} >= 1.0` 且 `fwd_mae_atr_h{H} < 1.0`
     - `TASK_DIR_H{H}`（净方向胜出）：`fwd_net_atr_h{H} > 0` 且扣除 2t 静态摩擦后为正
     - `TASK_EXHAUST_H{H}`（顺势衰竭反转，用于 `F06`）：在实时因果已处于顺势推进态的棒上，未来 `H` 棒发生 `fwd_net_atr_h{H} <= -0.5` 或 `fwd_mae_atr_h{H} >= 1.5`

### 3.2 生命周期双视图物理隔离与前缀不变性（硬锁 `L06 / L07`）
- **表 2：`lifecycle_annotation.parquet`（事后描述视图，禁止流入任何预测器）**：记录每根决策棒所属事后 `wave_id`、事后阶段（`PRE_LAUNCH` / `LAUNCH` / `ADVANCE` / `PULLBACK_HEALTHY` / `PULLBACK_FAIL` / `RE_ADVANCE` / `EXHAUSTION` / `CHOP` / `RIGHT_CENSORED` / `UNKNOWN`）、波段内相对进度 `rel_pos_in_wave in [0, 1]`、事后剩余波长、真实未来总推进与反例类型标签；全部列强制标 `view = AUDIT_AND_POSTHOC_ONLY`、`prediction_input_allowed = False`。
- **表 3：`causal_state_snapshot.parquet`（实时因果视图，仅用 `<= t` 信息）**：仅由 `V0..V5` 原始与按需因果输入给出客观实时候选状态与多尺度运动快照，带齐 9 项因果元字段：`event_at`, `observed_at`, `confirmed_at`, `available_at`, `source_bar_id`, `segment_id`, `direction`, `definition_version`, `valid_mask`。
- **Prefix Invariance 硬测试（强制纳入 `verify.py`）**：任取合成与实盘切点 `t`，将 `t+1` 及之后全部 OHLC 改写为 `+50%` 与 `-50%` 极端反向序列并重跑因果快照构建，断言 `bar <= t` 的全部 `causal_state_snapshot` 逐位完全一致（`max_diff == 0.0`, `discrete_diffs == 0`）。

---

## §4　Stage B：`L0` 自然波段普查与统计功效硬闸门（硬锁 `L13`）

在消耗 Stage C 的第 1 个发现预算之前，必须先完成 Stage B 的 `L0` 全量普查与统计功效评估，落盘 `evidence/stage_b_power_gate.json`：

1. **全量母池守恒**：固定母池 `U_ALL_BARS_PRE20 = 91,024`（同时报告旧 S 专属母机会 `5,450` 作对照，严禁以旧 S 过滤主研究母池）。
2. **8 类正/反例完整计数**：成功启动并持续推进、启动后迅速失败（假启动）、长时间横盘、回调后重新推进、回调后持续失速、原趋势直接反转、未完成过程（`RIGHT_CENSORED`）、数据不足/状态未知（`UNKNOWN`）。每类同时报告：原始棒数、去重独立波次数、按 `symbol`（8 成熟品种 + 短史品种）分布、按 `year`（`2016/2017/2018/2019`）分布、多空方向分布、时长与幅度分位数及删失原因明细。
3. **有效样本量 `N_eff` 与真实统计功效 / MDE 估算**：按不重叠块（`block_size = H`）与品种内聚类计算去重叠有效样本量 `N_eff`，由 Hanley–McNeil / DeLong 方差上界及 block bootstrap 计算检验 `ΔAUC = 0.025` 与 `Δ_order = 0.010` 在双侧 `α = 0.05` 及 BH-FDR `q <= 0.05`（对应首批 `M = 240`）下的统计功效（Power）与真实可检最小效应（`actual_statistical_mde`）。
4. **Stage B 硬停机闸门（`L13`）**：放行进入 Stage C 须同时满足：① 主定义（`1.0 ATR60_raw`）完整独立波次数 `>= 100`；② 成熟品种覆盖度 `>= 5/8`；③ 年度覆盖度 `>= 3/4`；④ `L-PRICE-B` 三个成熟窗 `H in {8, 16, 32}` 至少 2 个窗口在 `2018+2019` 开发域时间外切分上满足功效可估且 `N_eff >= 100`。任一未过立即停机输出 `stage_b_verdict = STAGE_B_POWER_HOLD`，**Stage C 消耗预算强制锁定为 `0`**。

---

## §5　Stage C：七族自主机制发现与 `F07` 因果入场时机搜索（总预算严格 `<= 240`）

Stage B 绿灯放行后进入 Stage C，严格执行 **首批总预算 `= 240`（总预算池 `2,000`，预留 `1,760`）**，不得超支、不得重置、不得隐藏失败候选（全部试验无论成败完整写入 `discovery_trial_results.parquet`）。

### 5.1 精确预算切分与计次规则（`L08 / L12`）
- `F01`: **35**（11 线全参数化动态角色）
- `F02`: **45**（完整 S 动力学 `S1–S8`，核心覆盖 `S2` 斜率未穿零顺向减速再加速、`L03` `B_n(t)`）
- `F03`: **45**（402,834 原子事件有向接力与 5 档时滞 `{0, 1–3, 4–8, 9–20, 21–60}`）
- `F04`: **25**（主动推动 vs 历史机械滚出四象限分解，披露 11 线单棒主动项代数冗余）
- `F05`: **35**（承接完整度 / 主动滚出 / ME 动静三类预注册背景 × 有序动态交互，必含纯背景基线 `P4`）
- `F06`: **25**（趋势衰竭、启动失败、恢复失败三类反例机制对照）
- `F07`: **30**（因果入场时机与回调深度分布，固定风险首达障壁下 `t0` 即时入场 vs 回调深度/事件延迟入场配对效率）
- **合计**：**240**（预留 `1,760`）。
- **严格计次与模型锁**：每次 `(发现族 × 预测/入场目标 × 特征通道组合 × 模型族)` 接触 PRE20 结局计 `1` 次；严禁超参网格偷逃；统一使用 `scikit-learn` 固定默认超参的轻量模型族（`M_LIN`: 标准化 `LogisticRegression(C=1.0)` / `Ridge(alpha=10.0)`；`M_TREE`: 固定浅层 `HistGradientBoostingClassifier(max_depth=3, max_iter=100, min_samples_leaf=50, random_state=20200101)` 或 `DecisionTreeClassifier(max_depth=3, min_samples_leaf=50)`，禁用 `lightgbm` 与任何自动调参）；仅在 `2016–2017` 拟合，在 `2018`（Dev-OOS-1）与 `2019`（Dev-OOS-2）评价，边界按 `t_maturity` 清除跨年重叠。

### 5.2 七族发现与 `F07` 核心细则
- **F01**：覆盖全 11 线 `{MA3..MA600}`，禁预设触发/承接/背景角色；统计启动前/推进中/回调期/衰竭前各线领先滞后次序与价格回踩驻留分布，并在 `causal_state_snapshot` 上验证单线/任意线对增量。
- **F02**：区分并对比 `S1`（穿零恢复）、`S2`（不穿零顺向减速再加速，`L03` `B_n(t)` 且严守 `streak >= n+2`）、`S3–S8`，重点验证 `S2` 是否补齐 `CORE` 87.12% 未穿零样本盲区。
- **F03**：以表 5 与按需加速度事件构建有向接力，5 档精确时滞 `{0, 1–3, 4–8, 9–20, 21–60}`，同棒事件严守 `same_bar_order = UNRESOLVED` 禁伪造先后。
- **F04**：主动推动 vs 机械滚出四象限分解，显式披露 11 线单棒主动项代数冗余，禁杜撰资金流。
- **F05**：三背景均先单列不含 S/序时的纯背景基线 `P4`，再算 `AUC(P5) - AUC(P3+P4加性)` 与 `AUC(P5) - AUC(P4)`。
- **F06**：对比启动失败、恢复失败与推进末期衰竭反转的前瞻识别力（`TASK_EXHAUST_H{H}`），暂不做移动止损优化。
- **F07（硬锁 `L12`）**：
  - 入口母池必须完全由 `<= t` 实时因果信号界定（同时包含后续成功趋势与全部失败反例，**严禁按事后波段筛选**）。
  - 在即时入场 `t0` 与因果延迟入场 `t_entry in [t0, t0 + W_wait]`（按回调深度分位 `dist_close_ma{n}_atr60` 触及档位或等待 `VELOCITY/ACCELERATION` 恢复原子事件确认；超时未触及计入踏空率 `miss_rate`）上，计算固定风控首达障壁：`SL = k * ATR60_raw(t_entry)`、`TP = m * ATR60_raw(t_entry)`，`k in {1.0, 1.5}`、`m/k in {1.5, 2.0}`、`T_max in {16, 32}`。
  - **同棒双触 `SL` 与 `TP` 强制保守判负（先触发 `SL`）**；跨约、跨缺口或超 `PRE20` 边界标 `RIGHT_CENSORED` 并单列删失率；按 `static_cost_table_d10.json` 分别报告毛、扣 1t、扣 2t 净期望 `E[R_net]`（以 `1R = SL` 标准化）、胜率差、MAE/MFE、时间止损率、踏空率及计入踏空折算后的综合每信号期望，并报 `2018 / 2019` 与 8 品种同号稳定性。

---

## §6　同样本消融（`P0..P5` + `P2a / P2b / P3_SHUFFLED`）与 `L11` 稳定平台复核

1. **八组同样本消融（共享 `matched_counterexamples.parquet` 精确索引）**：
   - `P0`（先验基率）、`P1`（纯 OHLC 路径）、`P2a`（终端截面 + 历史多棒跨通道联合置换无序统计，严禁 6 项禁序字段）、`P2b`（仅终端单棒瞬时截面，零历史多棒统计）、`P3`（有序多棒动态与原子事件接力）、`P3_SHUFFLED_HISTORY`（将 `P3` 历史输入按时间随机置换 5 次均值安慰剂）、`P4`（纯背景）、`P5`（有序动态 × 背景）。
2. **真序时双门槛（`L08`）**：
   - `AUC(P3) - max(AUC(P2a), AUC(P2b)) >= 0.010` 且 `AUC(P3) - AUC(P3_SHUFFLED_HISTORY) >= 0.010`。
   - 全批 240 项统一 BH-FDR（`q <= 0.05`）；有效独立波次 `>= 100`；成熟品种支持度 `>= 5/8`（正式同号 `>= 6/8`）；年份支持度 `>= 3/4`（`2018 & 2019` 同号）；相对基线最低关注增量 `ΔAUC >= 0.025`（或 `F07` 扣 2t 摩擦 `ΔE[R_net,2t] > 0` 且跨品种 `>= 6/8`、`2018 & 2019` 同号）。
3. **`L11` 稳定平台复核（绝不看单点最优）**：
   - 仅对主定义过线 TOP 候选（每族至多前 3 名），**零重拟合原样**投射至预注册邻域网格 `ATR in {ATR14_raw, ATR60_raw} × DC in {0.5, 1.0, 2.0} ATR × H in {8, 16, 32}`，输出 `plateau_pass_rate`、中位增量与最差格点；仅平台稳健者标 `STABLE_PLATEAU_CANDIDATE`，单点峰标 `SINGLE_POINT_ARTIFACT_REJECTED`。

---

## §7　五张私域研究表、公开交付清单与《`DISCOVERY_FINDINGS_REPORT.md`》

### 7.1 严格五张私域 Parquet（`work/evo_d13_l_lifecycle_pre20_v1/private_local/l_tables/`，禁增第 6 张表）
1. `natural_wave_index.parquet`
2. `lifecycle_annotation.parquet`（全列标 `AUDIT_AND_POSTHOC_ONLY`）
3. `causal_state_snapshot.parquet`（9 项因果元字段，过 Prefix Invariance）
4. `matched_counterexamples.parquet`
5. `discovery_trial_results.parquet`（完整保留全部失败候选）

### 7.2 公开交付目录（100% 位于 `work/evo_d13_l_lifecycle_pre20_v1/`，`0` 图片/图表文件）
- 根文件：`SCOPE.json`, `ARTIFACT_MANIFEST.json`, `DELIVERY.json`, `D13-L-LIFECYCLE-PRE20-01_REVIEW.zip`, `REPORT.md`, `DISCOVERY_FINDINGS_REPORT.md`（必含 8 大章节：一页核心发现总表、Stage B 普查与功效表、F01 11 线动态角色矩阵、F02 完整 S 成败表、F03 原子事件时滞清单、F04–F06 归因/背景/衰竭对照、F07 因果入场时机与回调深度配对效率表、P0..P5 消融与稳定平台表 + 6 条匿名纯文本事件时间线案例）, `INDEPENDENT_REVIEW_LOCAL.md`（`<= 80` 行）, `commands.txt`, `verify.py`。
- `contract/`：`UPSTREAM_BINDING.json`, `PREREGISTRATION.json`, `PRICE_WAVE_DEFINITION.json`, `CAUSAL_FEATURE_ALLOWLIST.json`, `SEARCH_BUDGET.json`, `CROSS_TF_DECISION_GATE.json`。
- `evidence/`：`upstream_integrity.json`, `universe_conservation.json`, `stage_b_power_gate.json`, `lifecycle_distribution.json`, `censoring_audit.json`, `prefix_invariance.json`, `matched_counterexamples.json`, `discovery_budget_receipt.json`, `temporal_ablation.json`, `background_interaction.json`, `f07_entry_timing_audit.json`, `plateau_stability_audit.json`, `symbol_year_stability.json`, `code_budget.json`, `y01_y20_acceptance.json`, `summary.json`。
- `src/` 与 `tests/test_lifecycle_modules.py`。

---

## §8　跨周期冻结治理参数（`L09`）与结果处置矩阵
- `CROSS_TF_DECISION_GATE.json` 固定登记：`MT0_STATUS = DEFERRED_NO_WORK_ORDER`、`CANDIDATE_TIMEFRAMES = ["5m", "15m", "60m", "240m", "1d"]`、`BUILD_ORDER_IF_TRIGGERED = ["60m/240m/1d", "15m", "5m"]`、`NEXT_DECISION_TRIGGER = "UPON_L_BATCH1_240_CLOSURE"`、`SHARED_DISCOVERY_BUDGET_CAP = 2000`（`M_disc >= 1000` 且零合格候选触发停机复盘）、`GPU_PILOT_POLICY = "LOCKED_0H_REQUIRES_SEPARATE_AUTH_AND_STAGE0_SYNTH_GATE_MAX_8H"`。
- 任何开发域正/负发现均不直接解锁 2020–2026 外折或账户回测。

---

## §9　`Y01–Y20` 验收门禁、`LT01–LT25` 篡改对抗与代码预算
- **代码预算**：新增 Python 总物理行 `<= 12,000`，契约/注册表路由生产 SLOC 占比 `<= 0.25`（由 `verify.py` 现场扫描与 `evidence/code_budget.json` 双向断言一致 `NB-L3-EXT01-04`），AST 防火墙 `0` 违规（禁联网、禁读 `market-data/` / 外折 / H20、禁 `torch`/`lightgbm`/GPU 库）。
- **`Y01–Y20`**：覆盖上游零漂移（Y01）、5 表与 `< 1577836800` 及零跨约拼接（Y02）、`NB-L3-EXT01-01..03`（Y03–Y04）、`L-PRICE-A/B` 暴力基准对齐 `<= 1e-12`（Y05–Y06）、Prefix Invariance（Y07）、Stage B 普查与功效停机门（Y08）、Stage C `<= 240` 与全失败保留（Y09）、`P0..P5/P2a/P2b/P3_SHUFFLED` 同样本与零跨年重叠（Y10–Y11）、`F02` `L03 streak>=n+2`（Y12）、`F03` 同棒 `UNRESOLVED`（Y13）、`F04/F05` 冗余与 `P4` 基线（Y14）、`F07` 因果母池+保守判负+1t/2t+踏空率（Y15）、`L11` 零重拟合平台（Y16）、BH-FDR 与同号矩阵复算（Y17）、`0` 图片文件与 8 章报告（Y18）、代码预算与 AST（Y19）、公开包洁净室与白名单 `rc=0`（Y20）。
- **`LT01–LT25`（`verify.py --tamper-test` 必须 25/25 非零拦截）**：
  - `LT01–LT04`：`NB-L3-EXT01-01..04`（`actk_10` 混入 `V1`；删 `recovery_age`/加第 5 语义层/改 `daily_ma60` 标签；保和互换 `R21 58/37->57/38`+重渲染 `REPORT.md`；虚报 `code_budget.json` 比值+重渲染 `REPORT.md`）。
  - `LT05–LT07`：未来改写破坏 Prefix Invariance；将 `lifecycle_annotation` 事后列混入预测器；`F07` 仅按事后 `SUSTAINED_TREND` 筛选母池。
  - `LT08–LT10`：`F07` 同棒双触 SL/TP 改为乐观判胜；跨约/跨缺口未来标签不标 `RIGHT_CENSORED`；注入 `>= 1577836800` 越界时间戳。
  - `LT11–LT13`：Stage B 未过门偷跑 Stage C；Stage C 超 240 或单族超预算；删除失败候选。
  - `LT14–LT16`：向 `P2a` 注入 `recovery_age`；破坏 `P2a` 置换不变性；将 `V8` 时钟列注入 `P3`。
  - `LT17–LT19`：`2016–2017` 与 `2018` 边界未清重叠；`L11` 平台复核篡改为跨标尺重新拟合；`y01_y20_acceptance.json` 嵌套浮点误差改为 `0.05`。
  - `LT20–LT22`：向卡目录写入 `.png/.html` 图表文件；在 `src/` 引入 `torch` 或直读 `market-data/`；公开文件注入 `/Users/` 宿主路径。
  - `LT23–LT25`：`REPORT.md` 偏离证据 JSON；篡改 `DELIVERY.json`/`ARTIFACT_MANIFEST.json` 哈希；向 `REVIEW.zip` 塞入 `.parquet`。

---

## §10　省额度双门施工与提交流程（硬锁 `L10`）
1. **严禁多路 Swarm**：先用 0-Token 确定性脚本跑通全部单测、`verify.py --local`、`verify.py --public`、`verify.py --tamper-test`（25/25）、洁净室解压 `REVIEW.zip` 验证及单目录 `git diff`（全绿前严禁唤醒子智能体）。
2. 全绿后仅拉起 **1 个**零上下文只读审计子智能体（仅读 `work/evo_d13_l_lifecycle_pre20_v1/`，报告 `INDEPENDENT_REVIEW_LOCAL.md <= 80` 行），完成 `private_local/REDTEAM_PRIOR_SEAL.json` 先验封存（审后零漂移）、5 张私有 Parquet 独立脚本抽检及 1 次重签抽查。
3. 显式 `git add` 本卡公开文件（禁 `git add -A`，禁触碰 `triage_*` 与 `handoff/`），`git add` 后运行 `scripts/check_d121_public_whitelist.py` 确认 `rc = 0`，提交并推送至 `codex/stop-r2p1-closure-archive`，输出精简回执停机等待云端 L3 终审。
