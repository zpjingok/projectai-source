# LC5-EVO-D1.3｜《D13-FSM-EXT-BLIND-01 V1.1》完整合并去重终版规范

> **版本性质**：将 Codex V1.0 全量施工令、Codex V1.1 增量补丁（`R38–R49`）、Muse 四项精简硬锁与云端 L3 终审四项去歧义锁（`L01–L04`）**无省略合并去重**后的完整权威存档版。
>
> **状态**：`FINAL_SPEC_FROZEN / ISSUED_TO_ANTIGRAVITY`（`parent_commit = fe436f6d64bb4cd817c84c5d089afaa5862a76fe`，分支 `codex/stop-r2p1-closure-archive`，方案 `A+C`）。
>
> **适用规则**：本文保留全部数学公式、精确表结构、注册表字段、验收门（`X01–X21`）、全部对抗向量（`T01–T35` 含子变种逐项展开）与执行命令，零压缩、零内部冲突；`CORE_V1` 永久冻结，不改旧卡、不另开 `CORE-REV1`。

---

## §0　首页最高架构原则与四层系统架构

### 0.1 最高架构原则（写入工单首页）
1. **公共地基负责客观、完整、因果地描述市场当时已经发生的运动。** 即使彻底去掉全部人工形态标签、S 候选资格、固定五层均线分组、既有拓扑和策略锚点，机器仍须能从同一批 **`91,024`** 个合法决策时点读取当时可见的价格、`11` 线运动和原子事件。
2. **所有均线基础算子采用周期参数化设计**，平等支持既定 `11` 条均线 $\mathcal{P}=\{3,5,10,20,35,50,60,120,168,300,600\}$，**禁止预设任何特定均线的触发、承接、支撑、压力或背景角色**。均线周期有长短（数学事实），角色归属留给发现层；任何实时角色必须由当时可见前缀确定，禁止事后回填。
3. **固定均线层级、观察窗口、状态阈值与形态分类**必须具备明确的版本、适用范围、锚点依赖和假说依赖登记，均可绕开，不得作为默认自主发现的强制入口。
4. **保留未触发、未恢复、失败、部分可见、未命名和低频路径**。严禁以 S、AGE4、ME、已知拓扑、慢线就绪、样本支持度（如 `support<100`）、MDE 门槛或未来结局筛选公共地基母池。
5. **数学可计算、工程可复现、适合作为默认公共地基**三者必须严格区分。机器必须始终保留发现超出当前人类认知范围的市场结构的能力，并能推翻包括 S、双峰、趋势与回调在内的现有研究假说。

### 0.2 四层系统架构（本单仅建第一层缺失部分 + 第二层必要参数化算子 + 消费契约）
```text
┌──────────────────────────────────────────────────────────┐
│ 第一层  FOUNDATION    客观公共地基（本单封板 Phase 1）      │
│                                                          │
│ 全量 OHLC                     全 11 线连续运动             │
│ 11 线价格–均线相对位置         单线速度、加速度             │
│ 单棒主动推动与历史滚出         均线相对运动（10 相邻缓存）   │
│ 已知滚出与机械扣抵阈值         棒内几何与隔夜跳空           │
│ 原始波动率与价格粒度           原子状态变化与四时钟         │
│ 因果时钟及有效性掩码           全量连续棒序（91,024 决策棒） │
└──────────────────────────┬───────────────────────────────┘
                           ↓
┌──────────────────────────────────────────────────────────┐
│ 第二层  OPERATORS     通用参数化数学算子（本单建接口）       │
│                                                          │
│ 任意合法均线及任意线对 (a<b)   任意合法观察窗口与因果起点 s0 │
│ 间距、开口、变化幅度、持续时间  事件间隔、先后、并发与重置    │
│ 区间推进、回撤、恢复与效率比   可配置 Kendall 与多尺度对齐   │
└──────────────────────────┬───────────────────────────────┘
                           ↓
┌──────────────────────────────────────────────────────────┐
│ 第三层  DISCOVERY     自主发现（下一主线：D13-L-LIFECYCLE） │
│                                                          │
│ L 自然行情生命周期             S 及多尺度非穿零再加速演变    │
│ 动态均线角色                   双峰、三峰、多峰与未知形态    │
│ H20 自动共性启发               CPU 离散原子事件接力发现      │
│ GPU 连续轨迹学习（先过 Stage0） 相似失败反例                 │
└──────────────────────────┬───────────────────────────────┘
                           ↓
┌──────────────────────────────────────────────────────────┐
│ 第四层  VALIDATION    独立验证（另签外折正式科学票）         │
│                                                          │
│ 纯价格 P1 / 无序 P2 / 纯背景对照 跨年份、跨品种稳定性        │
│ 统计显著性、功效校准与 FWER     真实摩擦与固定风险行动评价   │
│ 入场、持仓、出场               账户级终审                   │
└──────────────────────────────────────────────────────────┘
```

---

## §1　工单身份、上游指纹锚定与治理红线

```text
WORK_ORDER                               D13-FSM-EXT-BLIND-01
VERSION                                  V1.1 (FINAL_SPEC_FROZEN)
ARCHITECTURE                             A_PLUS_C
EXECUTOR                                 ANTIGRAVITY
COMPUTE_TIER                             L / CPU_ONLY

BRANCH                                   codex/stop-r2p1-closure-archive
PARENT_COMMIT                            fe436f6d64bb4cd817c84c5d089afaa5862a76fe
WORK_DIRECTORY                           work/evo_d13_fsm_ext_blind_v1/
UPSTREAM_DIRECTORY                       work/evo_d13_fsm_core_s_blind_v1/

CORE_PROTOCOL_SHA256                     09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d
INVENTORY_PROTOCOL_SHA256                7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842
CORE_MANIFEST_SHA256                     4d7b557408fb04ee17ff00d787ab64be50e99ef372d3671133ec7570ce78fffe
CORE_INTERFACE_V1_SHA256                 c821a554dfbaa17b0790a871aefa14458a2ff3bf4b371f4a36229f3904c8ce04
STATIC_COST_D10_SHA256                   8eaaef22cafc8dcb7e139ed67245c395a96698f4b679d94ed9896c18036576bc
CORE_PRIOR_SEAL_SHA256                   f306c8a0c30c25e02b3c91efb131c2049a988f98be7e5cf07c95dd0a330dbcc1
LEDGER_SHA256                            705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429

CORE_V1                                  FROZEN
CORE_REV1                                NOT_REQUIRED
NEW_PHYSICAL_TABLES                      5
NEW_REAL_Y                               0
NEW_SCIENTIFIC_TICKETS                   0
GPU_HOURS                                0
MODEL_TRAINING                           FORBIDDEN
OUTER_FOLD_ACCESS                        FORBIDDEN
EXTERNAL_DATA_UPLOAD                     FORBIDDEN
H20_PAYLOAD_ACCESS                       FORBIDDEN
ZERO_HUMAN_CHART_REVIEW                  LOCKED
STEP_3B                                  DEFERRED
G2_FORMAL_PROMOTION                      NOT_AUTHORIZED
W23_P2                                   BLOCKED
```

### 1.1 启动前物理隔离与保护清单
1. 核对 `git rev-parse HEAD`、分支名、远端 HEAD、暂存区为空；不符则立即停机上报，禁止切分支/重置/清理。
2. 禁止读取内容、修改、暂存或删除用户预存工作区文件：
   - `quant_lib/diagnostics/triage_samples_pool.json`
   - `quant_lib/diagnostics/triage_bars/TRG-0130.json`
   - `handoff/` 下的施工令文件（严禁随本卡提交）。
3. 严禁修改 `work/evo_d13_fsm_core_s_blind_v1/`、`work/evo_d13_fsm_inventory_v1/`、其他任何旧卡、`quant_lib/`、`market-data/`、`research_audit/`、`NOW.md`、`runs/evolution_ledger.jsonl`（保持 `347` 行 / `247,712` B）、`scripts/check_d121_public_whitelist.py`。
4. 全程设置 `PYTHONDONTWRITEBYTECODE=1` 且 `TMPDIR="$PWD/work/evo_d13_fsm_ext_blind_v1/private_local/tmp"`，禁止向旧目录写 `.pyc` 或临时文件；计算进程禁联网。
5. 启动与完工两端均复核上游 `16` 张 Parquet、`static_cost_table_d10.json` 及 `CORE` 公开件零漂移。

---

## §2　交付目录、五表范围与代码量硬预算

### 2.1 严格五张新增物理表（禁止新增第 6 张）
| 序号 | 模块 ID（`@v1`） | 物理文件（`private_local/ext_tables/`） | 基数 | 核心职责 |
|---:|---|---|---|---|
| 1 | `CORE.MA_DEDUCTION_PROJECTION@v1` | `ma_deduction_projection_v1.parquet` | `1:1`（`91,024` 行） | 11 线 `k∈{1,3,5}` 已知滚出、扣抵阈值与横盘机械间距变化（无 33 列冗余高斯物理列） |
| 2 | `CORE.FLUID_MICRO_DERIVED@v1` | `fluid_micro_derived_v1.parquet` | `1:1`（`91,024` 行） | 11 线价–均线距离、棒内几何与跳空、tick 粒度、Kendall $\tau_a$、波动分位、D-75 时钟元数据 |
| 3 | `CORE.PRICE_PATH_EXTENDED@v1` | `price_path_extended_v1.parquet` | `1:1`（`91,024` 行） | 面向未来 `L` 的 `W∈{120,168,300,600}` 纯价格无均线路径（28 项）+ 任意因果区间算子 |
| 4 | `CORE.HTF_DAILY_ALIGNMENT@v1` | `htf_daily_alignment_v1.parquet` | `1:1`（`91,024` 行） | 同段已收盘日线（隔离 `95` 跨段日）、日线 `MA5/10/20/60` 与参数化跨周期因果对齐原型 |
| 5 | `CORE.UNIFIED_EVENT_STREAM_EXT@v1` | `unified_event_stream_ext_v1.parquet` | `1:N`（`event_uid` 主键） | 上游 `239,498` 条无损映射（带 `transition_origin`）+ 速度级原子事件 + 线对/扇面/日线/有效性事件 + 四时钟 |

### 2.2 唯一目录结构（`contract/` 精确 7 份契约）
```text
work/evo_d13_fsm_ext_blind_v1/
├── SCOPE.json
├── REPORT.md
├── DELIVERY.json
├── ARTIFACT_MANIFEST.json
├── INDEPENDENT_REVIEW_LOCAL.md
├── commands.txt
├── verify.py
├── D13-FSM-EXT-BLIND-01_REVIEW.zip
├── contract/
│   ├── FOUNDATION_REGISTRY.json
│   ├── DISCOVERY_INTERFACE_V2.json          # 第 7 份契约（L02 正式登记）
│   ├── UPSTREAM_BINDING.json
│   ├── EXT_TABLE_SCHEMAS.json
│   ├── CLOCK_AND_ALIGNMENT.json
│   ├── PARAMETER_REGISTRY.json
│   └── DISCOVERY_BUDGET_AND_MDE_CONTRACT.json
├── src/
│   ├── input_firewall.py
│   ├── registry_loader.py
│   ├── ma_deduction_projection.py
│   ├── fluid_micro_derived.py
│   ├── price_path_extended.py
│   ├── htf_daily_alignment.py
│   ├── unified_event_stream_ext.py
│   ├── reference/
│   └── render/
├── tests/
├── evidence/
└── private_local/
    ├── ext_tables/                          # 仅允许上述 5 张新增 Parquet
    ├── ATTEMPT_LEDGER.jsonl
    ├── INPUT_MANIFEST.json
    ├── ACCESS_LOG.jsonl
    ├── EXPOSURE.json
    └── REDTEAM_PRIOR_SEAL.json
```

### 2.3 Muse 四项防臃肿硬预算（全部生效）
1. **全卡新增 Python 物理总行数 `<= 11,842` 行**（含 `src/`、`tests/`、`verify.py`，以 `fe436f6d` 实测 `11,842` 行为硬上限）。
2. **注册表读取、语义路由与权限分层生产代码 `<= 25%`**：分母为 `src/` 中有效生产代码行（排除 `tests/`、独立参考验收、空行、注释和独立文档字符串）；混合文件按函数/行区间精确记账分子，严禁通过复制/拆行稀释。
3. **注册表精简**：`FOUNDATION_REGISTRY.json` 每模块顶层字段 **`<= 20` 项**（固定 17 项），模块级 `semantic_layer` 严格限定 **4 类**，禁止另建动态插件框架或独立元数据服务。
4. **轻量假说解耦验收资源上限**：`X17–X21` 每条合成变化路径 **`<= 100` 棒**，五门累计墙钟 **`<= 60` 秒**，禁止重算全量真实市场。
5. 超限时先简化实现；无法在保证数学正确性与数据隔离下满足预算的，返回 `OVERENGINEERING_HOLD` 并上报云端。

---

## §3　只读输入白名单、主键守恒与通用计算规范

### 3.1 唯一合法输入源（仅限 `work/evo_d13_fsm_core_s_blind_v1/private_local/`）
| 子目录 | 授权文件 | 合法用途 |
|---|---|---|
| `pre20_snapshot/` | `observed_bars.parquet` | 同约连续 OHLC、有效性、缺口及自有合法预热（`173,439` 行） |
| `pre20_snapshot/` | `decision_base.parquet`、`contract_segments.parquet` | 决策棒、会话字段、106 个合约段边界 |
| `pre20_snapshot/` | `me_raw_metrics.parquet`、`static_cost_table_d10.json` | TR、原始 `ATR14/60`、客观市场活动、`tick_size` 与成本对账 |
| `pre20_snapshot/` | `expected_slots.parquet`、`time_block_skeleton.parquet` | `session_kind`、闭市缺失、`trading_date` 归属 |
| `core_tables/` | `bar_index.parquet`、`continuous_features.parquet` | 棒级主索引、已冻结连续特征兼容对账 |
| `core_tables/` | `discrete_states.parquet`、`temporal_events.parquet` | 已冻结离散状态与 `239,498` 条原事件映射 |

- **严禁读取**：完整 `BASE30` / `POOL30` 私有目录、`market-data/`、真实标签 `real_y`、Step 3A 结局、H20 载荷、`5m/10m/15m/60m` 独立原始行情、独立日线行情、成交量/持仓量、2020–2023 外折、A24、T5、OOT_2025、Vault_2026；禁止将 `opportunity_index` 终态与事后分段总结投喂学习视图。

### 3.2 必须守恒的冻结基数
| 指标 | 冻结精确值 |
|---|---:|
| 30m 活跃决策棒 `U_ALL_BARS_PRE20` | `91,024` |
| 含同约自有预热的观测棒 `observed_bars` | `173,439` |
| 合约段 `contract_segments` | `106` |
| `MATURE_8` / `SHORT_HISTORY` (`CZCE.SA`) / `NOT_LISTED_PRE20` (`DCE.lh`) | `90,812` / `212` / `0` |
| `expected_slots` / `close_ts IS NULL` 休市空槽 | `91,265` / `241` |
| 具备完整双档成本对账条件的棒（R20） | `90,908` |
| 上游正向规范事件 / 涉及决策棒 | `239,498` / `69,635` |
| 品种×交易日总数 / 跨主力段交易日（R21） | `6,568` / `95` |
| 决策域时间窗（上海墙钟） | `1451606400 <= open_ts` 且 `close_ts <= 1577804400 < 1577836800` |

### 3.3 主键与基数纪律（R24）
- **棒级物理主键**：$K = (\text{symbol}, \text{contract\_id}, \text{bar\_idx\_in\_segment})$，同时校验 `bar_id`、`segment_id`、`close_ts`、`available_at`。前 4 张棒表每张严格 `91,024` 行、`1:1` 挂接。
- **事件表主键**：物理主键为唯一 `event_uid`，以 $K$ 为外键，`1:N` 追加存储。消费端必须先经 `as-of` 过滤并按棒聚合/嵌套列表后才可 `1:1` 挂回棒表，**严禁裸 `LEFT JOIN` 造成样本膨胀**。

### 3.4 通用计算、多空镜像、新旧线对尺度与观察锚点（R26/R28/R38/R39/R40）
1. **30m 唯一主波动分母**：$A_t = \text{me\_raw\_metrics.atr60\_raw}(t)$，逐棒对账 `bar_index.atr60_raw`（`NULL_MASK_DIFF = 0`，`MAX_ABS_DIFF <= 4.55e-13`）。严禁用 `atr14_safe` 或日线 ATR 替代。连续量 `float64`，方向/侧别/交叉判据优先精确整数与有理数。
2. **多空加法镜像**：$O'=2P_0-O,\ H'=2P_0-L,\ L'=2P_0-H,\ C'=2P_0-C,\ s'=-s$；价格/tick/ATR 同比例正尺度变换（`3×, 7×, 100×`）。有向极值、回撤、持续时间、运行低谷、生命周期及方向事件**严禁简单乘 `-1`**，须独立按相应方向因果重建；镜像不增加独立样本数。
3. **11 线平权与既有加速度复用**：$\mathcal{P}=\{3,5,10,20,35,50,60,120,168,300,600\}$。复用 `CORE.MA_KINEMATICS` 已有 `slope_raw / vel_p30 / accel_raw / accel_scaled`（共 22 列加速度已存在），**不新增加速度或曲率物理列**（曲率 $\kappa_n = a_n / (1+v_n^2)^{3/2}$ 按需推导）。
4. **任意线对算子与 `CORE` 尺度换算（修正 R28 笔误并消除 `ma_relation.py:211` 冲突）**：
   对任意合法 $a,b \in \mathcal{P},\ a < b$：
   $$G_{a,b}(t) = \frac{s(\text{MA}_a(t) - \text{MA}_b(t))}{A_t}, \qquad O^{\text{raw}}_{a,b}(t) = \frac{s\,\Delta(\text{MA}_a(t) - \text{MA}_b(t))}{A_t}$$
   与已冻结 `CORE.MA_RELATION` 的精确换算关系（强制验收）：
   $$\boxed{O^{\text{CORE}}_{a,b}(t) = a \cdot O^{\text{raw}}_{a,b}(t)}$$
   公开算子明确区分 `gap_atr(a,b)`、`opening_raw_atr(a,b)`、`opening_period_scaled_atr(a,b)`。接触/侧别/交叉用精确整数 $s(b\cdot\text{sum}_a - a\cdot\text{sum}_b)$ 判定。物理表仅维持既定 10 组相邻对，不开放 55 组自由扫描。
5. **单棒贡献 vs 观察锚点依赖贡献（R39）**：
   - `act1_* / rol1_* / tot1_*` 保留为 `FOUNDATION_PRIMITIVE`（披露共同有效行上 $n \cdot \text{act1}_n = s(C_t - C_{t-1})/A_t$ 的秩-1 约束）；
   - `actk_* / rolk_* / totk_* / wlen_* / rwin_state_*` 统一登记为 `ANCHOR_DEPENDENT_VIEW`，支持 `FIXED_CAUSAL_K`、`RUNNING_TROUGH_ASOF`、`EXPLICIT_CAUSAL_WINDOW` 确定性重建，并携带 `anchor_mode, s0, t_star, k, direction, reset_reason`：
     $$D_n(j)=s(C_{\text{int}}[j]-C_{\text{int}}[j-n]), \quad t^* = \max\arg\min_{j\in[s_0,t]} D_n(j), \quad k = t - t^*$$
     $$I = \frac{s(C_t - C_{t-k})}{n A_t}, \quad R = -\frac{s(C_{t-n} - C_{t-n-k})}{n A_t}, \quad I + R = \frac{s[\Delta\text{MA}_n(t)-\Delta\text{MA}_n(t-k)]}{A_t}$$
   - 不同均线的默认就绪低谷起点可能不同，跨线比较必须使用共同起点 $s_0$ 或显式标明不可比；换方向必须重选低谷；遇 `gap_break` 或切段必须清空低谷、首次恢复、轮次与拓扑依据，禁止跨缺口串联。

---

## §4　不可变注册表（`FOUNDATION_REGISTRY.json`）与发现接口 V2（`DISCOVERY_INTERFACE_V2.json`）

### 4.1 `contract/FOUNDATION_REGISTRY.json`（模块级，L02 硬锁）
- 统一登记 **12 个已实现模块**（`CORE` 7 项只读绑定 SHA-256 + `EXT` 5 项）与 **5 个预留槽位**（`MULTITF_5M / 10M / 15M / 60M`、`VOL_OI`，仅留接口，零数据零代码）。
- **每模块顶层字段严格 `<= 20` 项（固定 17 项）**：
```json
{
  "module_id": "",
  "version": "",
  "status": "",
  "semantic_layer": "",
  "source_commit": "",
  "definition_sha256": "",
  "implementation_sha256": "",
  "schema_sha256": "",
  "table_sha256": null,
  "dependencies": [],
  "primary_key": [],
  "foreign_key": [],
  "availability_rule": "",
  "parameter_ref": "",
  "flags": {},
  "supersedes": null,
  "superseded_by": null
}
```
- **两个严格受控枚举**：
  - `status` $\in \{\text{ACTIVE},\ \text{DEPRECATED},\ \text{SUPERSEDED\_BY\_V2},\ \text{OPTIONAL\_CHANNEL\_RESERVED}\}$；
  - `semantic_layer` 严格限 4 类 $\in \{\text{FOUNDATION\_PRIMITIVE},\ \text{REFERENCE\_AGGREGATION},\ \text{ANCHOR\_DEPENDENT\_VIEW},\ \text{COMPOSITE\_PATTERN}\}$。
  - 其余属性（`semantic_role`, `exclusive_grouping`, `raw_11_ma_access`, `hypothesis_dependency`, `anchor_dependency`, `requires_specific_ma_role`, `materialization`, `learning_permission`, `ma_period_parameterized`, `timeframe_parameterized`）全部置于 `flags`。
- **不可变版本升级规则**：旧表 `v1` 与旧注册表快照永不覆写；勘误或升级时发布 `module@v2` 新表与新注册表快照并在新快照登记 `supersedes / superseded_by`；加载器强制显式版本锁，严禁自动回退或静默切换最新版。

### 4.2 `contract/DISCOVERY_INTERFACE_V2.json`（字段级，第 7 份契约，R48 + L02）
- 严禁将旧版 `195` 个逻辑特征与连续表 `195` 个物理列按位置视为等价；逐字段（或经确定性模板展开）绑定 `logical_feature_id / physical_table / physical_column / reconstruction_rule / direction_transform / unit_scale / warmup / unknown_reason / anchor_dependency / reset_rule / availability_rule / algebraic_dependency / learning_permission / view_id`。
- **未登记字段一律默认拒绝投喂**，并输出未映射字段审计清单；严禁将整张物理表未经白名单投影直接交付机器学习模型。

| 逻辑视图（`view_id`） | 可装配内容 | 默认学习权限 |
|---|---|---|
| `V0_RAW_OHLC` | 原始 OHLC、无损重建输入、纯价格路径（`W∈{3..600}`）及棒内几何/跳空 | 自主发现默认允许 |
| `V1_MA_KINEMATICS` | 11 线位置、速度、加速度与价–均线相对距离 | 自主发现默认允许 |
| `V2_MA_CONTRIBUTION` | 11 线单棒主动推动、历史滚出、总变化与机械扣抵阈值 | 自主发现默认允许（披露秩-1 约束） |
| `V3_ATOMIC_RELATIONS` | 均线间距、相对开口运动、接触、侧别、交叉与横盘机械间距变化 | 自主发现默认允许 |
| `V4_ATOMIC_EVENTS` | 当时已知且具有可靠前态（`OBSERVED_TRANSITION`）的原子变化事件 | 自主发现默认允许 |
| `V5_MARKET_PRIMITIVES` | `r_ticks`、`tr_raw`、`atr14/60_raw`、`nu_fric_atr60`、原始波动分位、客观净位移 | 自主发现默认允许 |
| `V6_REFERENCE_VIEWS` | 固定五层扇面 `L0..L4`、五态参考生命周期、运行低谷 `actk/rolk`、`me_local/me_bg` 阈值态、日线 `L0..L4` 参考聚合 | **默认关闭**，参考增强实验显式启用 |
| `V7_PATTERN_VIEWS` | 七类 S 传导拓扑、`S_SUBOPPORTUNITIES_PRE20` 锚点、`me_pullback_quiet_l2_v1`（`POOL30_L2_V1`） | **默认关闭**，专项授权且仅按前缀重建 |
| `V8_AUDIT_ONLY` | 合约身份、D-75 时段时钟（`CLOCK_METADATA_ONLY`）、样本资格、事后分段与 `opportunity_index` 完整路径总结 | **永久禁入预测输入**（仅路由/质检/分组/审计） |

- **三通道七组合独立加载（`X21`）**：支持 `VIEW_PRICE`、`VIEW_MA_CONTINUOUS`、`VIEW_ATOMIC_EVENT` 的全部 7 种非空组合（`PRICE_ONLY / MA_ONLY / EVENT_ONLY / PRICE+MA / PRICE+EVENT / MA+EVENT / ALL`），共享主键 $K$ 与截止时间，各自掩码独立；有效无事件保留空列表不丢棒；均线通道严禁暗含 `me_local/me_bg/S/运行低谷`。
- **模块角色重登记（R27/R30/R36/R41/R45/R46/R47）**：
  - `CORE.FAN_STRUCTURE@v1`（`L0..L4`）：`REFERENCE_AGGREGATION` / `REFERENCE_GROUP_VIEW` / `exclusive_grouping=false`；
  - 五态生命周期：`ANCHOR_DEPENDENT_VIEW` / `REFERENCE_LIFECYCLE`；`NEVER_WEAK` 精确定义为“自指定有效起点起有向 $D_n$ 始终严格大于 0”，绝不解释为“从未减速/健康”；
  - 七类 S 拓扑：`COMPOSITE_PATTERN` / `PATTERN_REFERENCE_VIEW` / `OPEN_SET`（`fe436f6d` 实证 `5,450` 机会中 `MULTI_TOPOLOGY=2,304` + `OTHER_VALID_TOPOLOGY=1,635` = `72.28%`，严禁仅消费 `primary_topology`）；
  - `S_SUBOPPORTUNITIES_PRE20`（`5,450`）：永久隔离为专项形态视图，所有独立发现默认回到 `91,024` 全棒母池。

---

## §5　五张外挂表精确数学定义与算法规格

### 5.1 表 1：`CORE.MA_DEDUCTION_PROJECTION@v1`（R22 / R23 / R32）
- 通用接口：`deduction_projection(period, horizon, direction)`、`projected_gap_contraction(a, b, horizon, direction)`。
- 默认物化：$p \in \mathcal{P}$、`k ∈ {1, 3, 5}`；彻底剥离旧 Block F 的 `ATR14`、裁剪 `[-6,6]` 与额外 sigma 估计，统一使用 $A_t = \text{ATR}_{60,\text{raw}}(t)$。
- **已知滚出均值与扣抵阈值（$1 \le k \le p$）**：
  $$\bar{C}_{\text{out}}(p,k) = \frac{1}{k}\sum_{j=1}^{k} C_{t-p+j}, \qquad D_{p,k} = \frac{s(\bar{C}_{\text{out}}(p,k) - C_t)}{A_t}$$
  物化 `deduct_threshold_atr60_ma{p}_k{k}`（`11×3 = 33` 槽位）：
  - `k < p`：`VALID_PARTIAL_ROLLOUT`；
  - `k = p`：`VALID_FULL_REPLACEMENT_BOUNDARY`（`MA3×k3`、`MA5×k5`）；
  - `k > p`：`UNKNOWN_K_GT_P`（`MA3×k5` 严禁读取未来价格构造真实滚出阈值）。
- **横盘情景机械投影（对所有 $k \ge 1$ 精确无未来函数）**：
  $$h = \min(k, p), \qquad \widehat{\text{MA}}_{p,t+k} = \text{MA}_p(t) + \frac{h C_t - \sum_{j=1}^{h} C_{t-p+j}}{p} \quad (k \ge p \text{ 时 } \widehat{\text{MA}}_{p,t+k} = C_t)$$
- **物化汇总与相邻对收口（中性主名，旧名 `deduct_tailwind_share`/`deduct_pinch_risk` 仅作别名映射）**：
  - `rollout_directional_share_k{k}` = $\frac{1}{|V_k|}\sum_{p \in V_k} \mathbb{1}[D_{p,k} < 0]$，同步物化 `rollout_eligible_count_k{k}`、`rollout_directional_count_k{k}`、`rollout_equal_count_k{k}`（空分母置 `UNKNOWN`）；
  - 10 组相邻对物化 `projected_absolute_gap_contraction_{a}_{b}_k{k}` = $|G_0| - |G_k|$（正为绝对间距缩窄、负为扩张）及 `projected_cross_state_{a}_{b}_k{k}`（精确整数/有理数侧别、投影侧别与零值接触，防浮点误差伪造交叉）。
- **高斯参考坐标（R32 + V1.1 修正措辞）**：
  $$P^{\text{ref}}_{p,k} = \Phi\!\left(-\frac{D_{p,k}}{\sqrt{k}}\right)$$
  **不物化 33 列物理存储**，登记为 `MATERIALIZATION = DERIVED_ON_DEMAND`、`RAW_INFORMATION_INCREMENT = 0`、`DETERMINISTIC_TRANSFORM = true`、`MODEL_COMPLEXITY_INCREMENT = MODEL_DEPENDENT`、`MARKET_PROBABILITY_CALIBRATED = false`。

### 5.2 表 2：`CORE.FLUID_MICRO_DERIVED@v1`（R20 / R29 / R33 / R34 / R36）
- 令 $F_t = H_t\,(s=+1),\ L_t\,(s=-1)$；$B_t = L_t\,(s=+1),\ H_t\,(s=-1)$；$R_t = H_t - L_t$。均线均取收盘时已确定的 SMA。
1. **11 线价–均线相对位置（33 项，保留全部连续值，已彻底移除双峰/m=2 识别器）**：
   - `dist_close_ma{n}_atr60` = $s(C_t - \text{MA}_n)/A_t$
   - `dist_extreme_ma{n}_atr60` = $s(F_t - \text{MA}_n)/A_t$
   - `dist_adverse_ma{n}_atr60` = $s(B_t - \text{MA}_n)/A_t$
   - 强断言：$d_{\text{extreme}} \ge d_{\text{close}} \ge d_{\text{adverse}}$ 且 $d_{\text{extreme}} - d_{\text{adverse}} \equiv R_t / A_t$。
2. **微结构价格粒度（R20 修正）**：
   - `nu_fric_atr60` = $\text{tick\_size} / A_t$（语义严格限定为最小价格跳动相对 `ATR60_raw` 粒度，绝非全额手续费摩擦）。
   - `tick_size` 权威来源：`pre20_snapshot/static_cost_table_d10.json`（SHA-256 `8eaaef22...`），与 `bar_index.tick_size` 逐棒核对，并在 `90,908` 根合法棒上逐棒验证：
     $$(c_2 - c_1)\cdot \text{ATR}_{14,\text{raw}} = \text{tick}, \qquad c_i \cdot \text{ATR}_{14,\text{raw}} = (f + i)\cdot \text{tick}\quad (i=1,2,\ f = \text{fee\_max\_ticks}\times \text{fee\_buffer\_mult})$$
3. **棒内几何与隔夜跳空**：
   - `gap_open_atr` = $s(O_t - C_{t-1})/A_t$（缺前收或 `gap_break` 首棒置 `UNKNOWN`）；
   - `bar_body_atr` = $s(C_t - O_t)/A_t$；强断言 `gap_open_atr + bar_body_atr ≡ signed_close_increment`；
   - `bar_body_to_range` = $s(C_t - O_t)/R_t$；`bar_close_pos_clv` = $(C_t - L_t)/R_t$（空头 $1 - (C_t-L_t)/R_t$）；
   - `bar_upper_wick_ratio` = $(H_t - \max(O_t,C_t))/R_t$、`bar_lower_wick_ratio` = $(\min(O_t,C_t) - L_t)/R_t$（空头互换）；
   - 强断言 $|\text{bar\_body\_to\_range}| + \text{upper} + \text{lower} \equiv 1$；$R_t = 0$ 时全部以 $R_t$ 为分母的字段返回 `UNKNOWN_ZERO_RANGE`（禁止填 `0.5`）。
4. **全局扇面有序度（R33）**：
   - 通用参数化算子 `kendall(ma_set, t, direction)` 支持任意子集 $\mathcal{S}\subseteq\mathcal{P}$；
   - 本卡仅物化全 11 线 Kendall $\tau_a$：`fan_kendall_tau_11` = $\frac{1}{\binom{|V|}{2}}\sum_{a<b;\ a,b\in V} \operatorname{sign}[s(\text{MA}_a - \text{MA}_b)]$（平价贡献 `0`，$|V|<2$ 置 `UNKNOWN`），同步发布 `valid_ma_count`、`valid_ma_mask`、`valid_pair_count`、`tied_pair_count`、`full_11_ready`；不同有效掩码严格分账，禁止转化为健康趋势筛选条件。
5. **波动率体制统计（R34）**：
   - 通用算子：`rank(x, W)`、`median_ratio(x, W)`、`rolling_dispersion(x, W)`（总体标准差，按需计算不物化）；
   - 物化：`vol_ratio_14_60 = atr14_raw / A_t`、`atr60_pct_rank_w240`、`atr60_pct_rank_w600`（中秩 $(\#(A_j < A_t) + 0.5\,\#(A_j = A_t))/W$）、`atr60_over_median_w600 = A_t / \text{Median}(A_{t-599:t})$；完整同约连续窗口（含当棒），禁止静默缩窗或全样本分位。
6. **D-75 时段元数据**：
   - 物化 `is_night_session`（继承 `expected_slots.session_kind`）、`bars_since_session_open`（同段同 `trading_date` 内连续相同 `session_kind` 区间从 `0` 计）、`bars_since_trading_day_open`（同段同 `trading_date` 从 `0` 计）、`is_session_open_bar`（仅可证首棒为真；段首不明标 `PARTIAL_SESSION_START`）；
   - 全部标记 `learning_permission = CLOCK_METADATA_ONLY`（归 `V8_AUDIT_ONLY`），严禁进入预测输入。
7. **严禁入表的流体比喻项**：市场雷诺数 $Re$、临界湍流硬阈值 $Re_c$、任何主观看法标签。

### 5.3 表 3：`CORE.PRICE_PATH_EXTENDED@v1`（R44）
- 纯价格模块，零均线依赖；实现通用因果区间算子 `price_path(start, end)` 与已确认事件区间重建，同时新增 **`W ∈ {120, 168, 300, 600}`** 四档长窗共 28 项（严格沿用 `src/core/price_path_minimal.py`）：
  1. `disp_w{W}` = $s(C_t - C_{t-W})/A_t$、`plen_w{W}` = $\frac{1}{A_t}\sum_{\ell=t-W+1}^{t}|C_\ell - C_{\ell-1}|$、`er_w{W}` = $|C_t - C_{t-W}| / \sum|C_\ell - C_{\ell-1}|$（合法零路径取 `0`）；
  2. 极值窗口 $J=[t-W+1, t]$，$F^*=\max_{j\in J}(sF_j)$、$B^*=\min_{j\in J}(sB_j)$：`mae_w{W} = \max(0, sC_{t-W+1} - B^*)/A_t`（锚定 $C_{t-W+1}$，不可误改为 $C_{t-W}$）、`dd_w{W} = (F^* - sC_t)/A_t`、`rec_w{W} = (sC_t - B^*)/A_t`、`ret_dur_w{W}`（距 $J$ 内最近一次达到 $F^*$ 的棒数，并列取最新）；
  3. 先用新算子全量回算旧 `W ∈ {3, 5, 10, 20, 35, 60}` 共 42 项并与旧连续表逐棒 0 差对账，再独立验收 4 档长窗。

### 5.4 表 4：`CORE.HTF_DAILY_ALIGNMENT@v1`（方案 C / R21 / R35）
- 独立提供三类参数化接口：`align_asof(...)`、`htf_ma_direction/slope/acceleration(period)`、`alignment(source_ma_set, target_ma_set, source_tf, target_tf)`（加速度仅保留接口不物化）。
- **已收盘日线聚合与 95 个跨段日隔离（R21）**：
  - 聚合键 `(symbol, contract_id, segment_id, trading_date)`（严禁按自然日分组或跨段拼接）；
  - 必须精确对账 `6,568` 个品种交易日：`6,290`（单段日夜盘齐全）+ `183`（单段仅日盘）+ `58`（两段分担日夜盘）+ `37`（两段且夜盘分段），后两类合计 **`95` 个跨段交易日整日置 `UNKNOWN_ROLLOVER_DAY`**；
  - 完整性状态严格区分：`VALID` / `VALID_WITH_SCHEDULED_CLOSURE` / `UNKNOWN_ROLLOVER_DAY` / `UNKNOWN_INCOMPLETE_DAY` / `UNKNOWN_SESSION_COMPLETENESS` / `UNKNOWN_DAILY_WARMUP` / `NOT_YET_CONFIRMED`；`NO_NIGHT_BARS_RECORDED_SCHEDULE_OR_ILLIQUID` 与 `FIRST_LISTED_OR_YEAR_START_NO_NIGHT` 缺乏正常闭市证明时保守隔离；换段或缺失日必须重置日线预热，严禁跨缺失拼接。
- **防未来函数硬时钟**：当前 30m 棒属交易日 $D$，仅可见 `closed_trading_date < D`、`htf_confirmed_at <= decision_at`、`htf_available_at <= decision_at`；采用保守发布规则——在下一交易日首根合法已完成 30m 棒可见后才确认发布上日状态，禁止用事后已知末棒提前发布，禁止当日 OHLC 或稍后换约事实泄漏至当日早盘。
- **日线运动与跨周期一致度**：
  - 物化日线 `p ∈ {5, 10, 20, 60}`：无分母方向 `daily_ma{p}_direction = sign(C_d - C_{d-p})`（至少 `p+1` 连续完整日）；归一化斜率 `daily_ma{p}_slope_atr14 = s * ((C_d - C_{d-p})/p) / ATR14_daily_raw`（独立日线 14 日 TR 均值，严禁污染 30m `ATR60_raw`）；
  - 跨周期一致度 = 有效来源/目标线对方向符号乘积均值 $\in [-1, 1]$；默认物化 `htf_alignment_L0..L4` 与 `htf_alignment_valid_count_L0..L4` 显式标为 `REFERENCE_AGGREGATION`，并暴露通用 `alignment(source_ma_set, target_ma_set)`；
  - **`daily_ma60` 单段低覆盖豁免**：单主力段均值约 `~62` 交易日，日线 `MA60` 天然低覆盖记为 `STRUCTURAL_WARMUP_LIMIT` 并在 `anti_collapse.json` 披露，不判实现坍缩（但已满足预热条件却错置 `UNKNOWN` 仍判失败）。

### 5.5 表 5：`CORE.UNIFIED_EVENT_STREAM_EXT@v1`（R37 / R41 / R42 / R43 / L03）
- **核心字段**：`event_uid, source_event_uid, source_module, source_version, symbol, contract_id, segment_id, bar_idx_in_segment, event_bar_idx, confirmation_bar_idx, timeframe, parent_timeframe, subject_type, subject_id, event_type, direction_s, event_seq_id, transition_origin, event_time, observed_at, confirmed_at, available_at, payload_schema_version, payload`。
- **主体集合**：`MA_LINE / MA_PAIR / FAN_LAYER / HTF_DAILY / DATA_VALIDITY`。
- **四时钟与同棒偏序**：严格满足 `event_time <= observed_at <= confirmed_at <= available_at`，`query_events_asof` 同时要求 `confirmed_at <= tau` 且 `available_at <= tau`；`event_seq_id` 仅作确定性序列化排序，同 30m 棒多事件记 `SAME_BAR_ORDER = UNRESOLVED`，严禁推断棒内先后。
- **初始化与真实转换隔离（R43）**：全面标注 `transition_origin ∈ {INITIAL_OBSERVATION, OBSERVED_TRANSITION, POST_GAP_INITIALIZATION, UNKNOWN_TRANSITION_ORIGIN}`；原样保留上游 `239,498` 条映射，但默认原子事件视图 `V4` 仅允许可靠前态的 `OBSERVED_TRANSITION` 参与真实变化顺序研究（杜绝 `temporal_events.py:383` 首棒弱态冒充真实转弱）。
- **未穿零的减速→再加速原子变化与 `L03` 物化边界硬锁（R42 + L03）**：
  - 纯整数一阶/二阶差分：$D_n(t) = s(C_t - C_{t-n})$（要求连续有效 **`streak >= n + 1`**），$B_n(t) = D_n(t) - D_n(t-1)$（严格要求连续有效 **`streak >= n + 2`**；`streak == n + 1` 时 $D_n$ 有效而 $B_n$ 必须置 `UNKNOWN_INSUFFICIENT_WARMUP`）。
  - 同向非零（$D_n$ 符号未变且非零）时：$D_n \cdot B_n > 0$ 为速率增加、$D_n \cdot B_n < 0$ 为速率下降、$B_n = 0$ 为速率不变。
  - **物理物化进表 5**：上游 `239,498` 条映射（附 `transition_origin`）+ 11 线**速度级**原子变化（`VELOCITY_SIGN_CHANGE`、`FLAT_ENTER`、`FLAT_EXIT`）+ 10 相邻 `MA_PAIR` 侧别/接触/交叉 + 扇面组成/可用性 + `HTF_DAILY` 发布/方向变化 + `DATA_VALIDITY` 缺口/恢复。
  - **保持 `DERIVED_ON_DEMAND`（严禁全量物化进表 5）**：**`ACCELERATION_SIGN_CHANGE`（$B_n$ 符号变化）及同向加减速相位算子**在 `src/unified_event_stream_ext.py` 作为确定性按需算子实现并在 `X12`/`X19` 全覆盖验收，防止 `MA3/MA5` 逐棒高频变号膨胀表 5 至 50 万+ 噪声行。
- **发现层边界**：仅在发现目录登记 `DISCOVERY.PRICE_EXCURSION_PATTERN` 名称；本卡**严禁实现双峰、三峰、谷底、峰间效率比、S 成立、趋势启动/结束、背离、警告、买卖点**等任何复合识别器。

---

## §6　未来发现层预算与最低效应治理契约（`contract/DISCOVERY_BUDGET_AND_MDE_CONTRACT.json`）

> 标记：`APPLIES_TO = FUTURE_DISCOVERY_AND_VALIDATION`，`APPLIES_TO_FOUNDATION_RETENTION = FALSE`，`MINIMUM_EFFECT_OF_INTEREST = LOCKED`，`ACTUAL_STATISTICAL_MDE = NOT_YET_ESTIMATED`，`POWER_CALIBRATION = REQUIRED_AT_APPLICABLE_STAGE`。**本卡严禁执行搜索、评分或按此删减公共地基。**

| 治理项 | 冻结值 / 规则 |
|---|---|
| CPU 离散事件接力时滞箱 | 5 个固定对数箱 $\Delta \in \{[0,0],\ [1,3],\ [4,8],\ [9,20],\ [21,60]\}$（公共事件流仍存精确棒序） |
| 盲态支持度门（去重母波/子机会） | 独立支持事件 `>= 100`、成熟品种 `>= 5/8`、年份 `>= 3/4` |
| `<2020` 发现层扫描预算 | 接触结果候选累计硬封顶 `M_DISC_MAX = 2,000`（禁拆卡重置），BH-FDR `q <= 0.05`（须证有效依赖或分离内部评价） |
| `2020–2023` 外折正式验证预算 | 每批硬封顶 `K_FORMAL_MAX_PER_BATCH = 10`（取本上限与适用父约更严者），Holm-Bonferroni / Romano-Wolf FWER |
| 最低实际效应门槛（预测发现 + 固定风险行动评价分层适用） | 相对 `M0` $\Delta\text{AUC} \ge +0.025$；有序相对 `P2` $\Delta\text{AUC} \ge +0.010$ 且 $\Delta\mathbb{E}[R] \ge +0.03 R$；高分桶独立波 $n \ge 200$ 同盈亏比胜率提升 $\ge +4.0\text{ pp}$ 且扣 `2 tick` 后（$\mathbb{E}[R]_{\text{net}} \ge +0.04 R$ **或** $\text{PF}_{\text{net}} \ge 1.15$）；跨 `2016–2019` $\ge 3/4$ 年（单列 4 年同号面板与 2017/2018/2019 三个扩展训练向前片）、跨 `MATURE_8` $\ge 6/8$ 品种同号 |
| `P2` 无序对照硬防线（R49） | 固定终端棒，历史整棒跨通道联合置换；**严禁携带** `first_event_position / recovery_age / running_trough_age / ordered_transition_count / time_since_last_recovery / directional_event_sequence`；必过确定性反例 `P2(path_a) == P2(path_b) && P3(path_a) != P3(path_b)` |
| H20 与 GPU 权限锁 | `ZERO_HUMAN_CHART_REVIEW = LOCKED`、`H20_SUPERVISED_GROUND_TRUTH = FALSE`；`GPU_EXECUTION = LOCKED`、`GPU_HOURS = 0`（未来须过零行情 Stage 0 + ZPJ 另批） |

---

## §7　`X01–X21` 验收矩阵与 `NB-L3` 强制闭环

- **全局精度红线**：连续数值 `max_abs_diff <= 1e-12`；离散状态、事件、掩码、原因码与计数 `diffs == 0`；不得擅自放宽容差。

### 7.1 全量与确定性工程门（`X01–X16`）
| 门 | 验收要求 |
|---|---|
| `X01` | 父提交、协议哈希、`16` 张上游私有表与 `static_cost_table_d10.json`（`8eaaef22...`）启动/完工零漂移，访问日志全白名单 |
| `X02` | 四棒表各严格 `91,024` 唯一 $K$ 且集合等于 `U_ALL_BARS_PRE20`；事件表外键全命中、装配零扩行；封存主键与原始字段摘要 |
| `X03` | 批算/逐棒流式/前缀截断完全一致；扰动后缀零回写已发布值、事件、时钟与掩码 |
| `X04` | 多空加法镜像、极值互换、有向低谷重选与方向事件独立因果重建 |
| `X05` | 价格、`price_scale`、tick、ATR 同口径正比例变换（`3× / 7× / 100×`）无量纲不变 |
| `X06` | 逐棒横盘平价替换复算，覆盖 `k<p / k=p / k>p` 三类边界、合法分母、零值与精确整数侧别交叉 |
| `X07` | 距离顺序与极值差恒等式、`gap+body ≡ signed_close_increment`、影线加总 `=1`、零振幅 `UNKNOWN_ZERO_RANGE`、Kendall $\tau_a$ 平价与滚动波动窗口 |
| `X08` | `static_cost_table_d10.json` tick 与 `bar_index.tick_size` 一致，`90,908` 棒双档差分与含费完整公式全过 |
| `X09` | 先回算 `W∈{3,5,10,20,35,60}` 42 项对齐旧连续表 0 差，再独立复算 `W∈{120,168,300,600}` 28 项，零均线依赖 |
| `X10` | `6,568` 交易日分组守恒、`95` 跨段日全隔离；扰动当日末棒 OHLC 时当日全部已完成日线特征零变化；同前缀不同未来换约结局下当下可用性零变化 |
| `X11` | `239,498` 条旧事件 1:1 可追溯，零丢零重；`transition_origin` 四类来源准确剥离 |
| `X12` | 四时钟不等式、延迟确认、只追加、同棒 `SAME_BAR_ORDER=UNRESOLVED`、速度级物化 + `B_n(t)`（`streak >= n+2`）按需算子全过 |
| `X13` | 5 棒合成母池锁 `v1`（5 行）与 `v2`（3 行）：均输出 5 行、`v2` 缺 2 行显式 `UNKNOWN`、回放 `v1` 字节不变；拒重复键、越时与自动回退 |
| `X14` | `DISCOVERY_BUDGET_AND_MDE_CONTRACT.json` 全部冻结数值、适用层与权限锁准确一致 |
| `X15` | 原始量/掩码/原因码守恒；按品种与年度披露覆盖、退化、熵、有效秩，区分数学依赖、`STRUCTURAL_WARMUP_LIMIT`（如单段 `daily_ma60`）与实现坍缩 |
| `X16` | 单目录、`5` 张新增 Parquet、代码量 `<=11,842` 行与注册表 `<=25%`、零新增 `Y`/票/GPU、保护文件与审计预算合规 |

### 7.2 假说解耦轻量门（`X17–X21`，每条合成路径 `<=100` 棒、五门总墙钟 `<=60s`、禁全量重算）
| 门 | 自动通过条件（允许为 `MA120..600` 提供可解析合成历史初态夹具，并用 `X02` 已封存摘要核验 `91,024` 守恒） |
|---|---|
| `X17` | 11 线同算法族无隐藏角色分支；换周期/换线组、任意非相邻线对重建、10 对缓存与 $O^{\text{CORE}}=a\cdot O^{\text{raw}}$ 换算一致；未就绪线独立未知 |
| `X18` | 禁用 `L0..L4`、S 分段、`AGE4`、七类拓扑、锚定 ME、运行低谷后仍完整指向全部 `91,024` 唯一决策键且原始连续量/原子事件/掩码摘要守恒 |
| `X19` | 构造同为 `NEVER_WEAK` 的匀速 vs 非穿零减速再加速路径，必须经 `B_n(t)`（`streak>=n+2`）与原子运动区分；覆盖首棒弱态、触零恢复、中线先恢复、逆序、非相邻先变、同棒并发、等高平台、未分类路径、换向/换起点/缺口重置 |
| `X20` | AST 传递依赖与运行时白名单双检（继承 `CR-13/14`、`DUP_09/10`），拒策略掩码/未来列/量仓列；验同棒无伪排序、延迟不可见、负向重建及 `P2(a)==P2(b) && P3(a)!=P3(b)` |
| `X21` | 验证 `V0..V8` 与三通道 7 组合装配：`V6/V7` 默认关闭、`V8` 禁入预测、共享 $K$ 掩码独立、无事件保留棒、拒未登记列/重复键/静默回退 |

### 7.3 四项历史 NB 强制闭环（写死在 `verify.py`）
- **`NB-L3-CORE01-01`**：`--public` 独立锁定 `1e-12` 与离散差 `0`，递归深检 `x01_x21_acceptance.json` 全层级 `detail` 数值字段，严禁信任 JSON 自报 `passed=true` 或自写容差。
- **`NB-L3-CORE01-02`**：所有计数汇总逐键复算 `ALL(k) == MATURE_8(k) + SHORT_HISTORY(k) + NOT_LISTED_PRE20(k)`（`DCE.lh = 0`），比例/均值/熵从合法充分统计重推。
- **`NB-L3-STEP3A-01` & `NB-L3-INV01-01`**：`summary.json` 顶层键集合严格闭合，所有 JSON 拒重复键、未知/缺失键、布尔冒充整数、非有限值与非法枚举。

---

## §8　公开证据清单、`verify.py` 三模式与全量 `T01–T35`（含子变种展开）对抗表

### 8.1 `evidence/` 19 份公开 JSON（零逐棒价格/私有事件明细/宿主机绝对路径）
`upstream_integrity.json`、`input_projection_audit.json`、`primary_key_reconciliation.json`、`deduction_projection_audit.json`、`fluid_micro_identity_checks.json`、`tick_cost_reconciliation.json`、`price_path_extended_audit.json`、`session_clock_audit.json`、`daily_alignment_audit.json`、`daily_rollover_isolation.json`、`event_stream_conservation.json`、`atomic_event_clock_audit.json`、`registry_replay.json`、`discovery_budget_audit.json`、`anti_collapse.json`、`hypothesis_decoupling.json`、`code_budget.json`、`x01_x21_acceptance.json`、`summary.json`。

### 8.2 三模式验证器
1. `verify.py --public`：纯标准库、无 `.git`/无私有表/ZIP 纯解压可独立运行；
2. `verify.py --local`：先过 `--public`，再用独立参考实现逐行复算授权 PRE20 输入与 5 张新增私有 Parquet；
3. `verify.py --tamper-test`：在私有临时副本逐项执行下表全部对抗向量（含全量重绘+重签穿透 `G01` 语义测试），逐变种报告退出码与截获报错。

### 8.3 全部 `T01–T35`（含 `L04` 子变种逐项拆分，共 `39` 个独立断言）
| ID | 攻击向量 | ID | 攻击向量 |
|---|---|---|---|
| `T01` | `max_float_diff` 改 `0.05` 且保留 `PASS`（`NB-L3-CORE01-01`） | `T02` | `ALL` 两键保和互换且分组不动（`NB-L3-CORE01-02`） |
| `T03` | 篡改容差阈值后完整重签 | `T04` | 用含费 `Cost1t` 偷换 `tick_size`（R20） |
| `T05` | 30m 主分母 `ATR60_raw` 偷换 `ATR14` | `T06` | `k>p`（`MA3×k5`）偷读未来或伪造已知阈值（R22） |
| `T07` | `k=p` 完全替换边界错误（R22） | `T08` | 篡改 `rollout_directional_share` 分母 |
| `T09` | 零振幅 CLV 静默填 `0.5` | `T10` | 多空价格极值或锚点低谷简单取负镜像错误 |
| `T11` | Kendall $\tau_a$ 平价或有效掩码错误 | `T12` | 波动分位使用未来全样本分布 |
| `T13` | 日线原型读取当日未收盘价格 | `T14` | 夜盘错误归属自然日 |
| `T15` | 95 跨主力段交易日跨约拼接（R21） | `T16` | 日线确认时间提前或提前透露稍后换约 |
| `T17` | 原子事件四时钟逆序或延迟确认夹具提前可见 | `T18` | `event_seq_id` 伪造同棒先后或未来确认回写历史 |
| `T19` | 非法复合形态入原子表或未确认事件进 `as-of` | `T20` | 同棒多事件裸 JOIN 导致棒级母池膨胀（R24） |
| `T21` | `v2` 覆写 `v1` 旧表 | `T22` | 版本未锁或缺值静默回退 `v1` |
| `T23` | 篡改扫描预算、MDE 或适用层标记 | `T24` | 量仓字段或未授权周期混入 |
| `T25` | 夹带真实 `Y` 或放开 GPU 授权 | `T26` | `summary.json` 新增未知键或删除必需键 |
| `T27` | JSON 重复键或布尔冒充整数 | `T28` | 篡改 `REPORT.md` 正文后完整重签 |
| `T29` | `REVIEW.zip` 偷塞私有 Parquet/文件 | `T30` | D-75 时钟元数据混入预测学习矩阵 |
| `T31` | 硬编码特定均线角色（如 `support_ma=20`） | `T32` | 禁用固定五层后丢失原始运动或暗启 S 门 |
| `T33a` | 删除未命中既有拓扑的合法未知序列 | `T33b` | 初始弱态 `INITIAL_OBSERVATION` 冒充 `OBSERVED_TRANSITION` |
| `T34a` | 通过策略掩码筛选公共输入 | `T34b` | `P2` 无序对照偷带顺序字段破坏 `P2(a)==P2(b)` |
| `T35a` | 三通道/九视图无法独立加载 | `T35b` | 默认自主发现 `V0..V5` 暗启 `V6/V7/V8` 字段 |
| `T35c` | 向学习通道投喂未登记物理列 | — | 全部子变种逐项报告退出码与精准报错码 |

---

## §9　省额度双保险审计、提交命令与封板线

### 9.1 省额度双保险审计（严禁多路 Swarm）
1. **阶段 1（0-Token 确定性脚本全绿）**：主施工 Agent 跑通全部单测、`X01–X21`、`verify.py --public / --local / --tamper-test`（`39/39` 变种全拦）、代码量预算与预交付检查；未全绿前严禁唤醒任何子智能体。
2. **阶段 2（唯一 `1x1` 限流零上下文子智能体）**：确定性全绿并冻结产物后，仅拉起 **`1` 个无历史上下文、限读当前工单目录** 的本地审计子智能体（不得再委派，报告 `INDEPENDENT_REVIEW_LOCAL.md <= 80` 行）：
   - 先落盘 `private_local/REDTEAM_PRIOR_SEAL.json`（封存 5 张新增 Parquet 与核心公开件指纹）；
   - 独立核验 5 张外挂 Parquet（行数、主键、R20 双档差分、R21 95 跨段日隔离、四时钟与 1:N 基数、注册表权限）并完成 **`1` 次全量重签语义篡改抽查**；
   - 重型双洁净室与远端全量黑盒攻击留给 Cloud L3。

### 9.2 最终提交与推送检查顺序（显式暂存后复跑仓库白名单）
```bash
set -eu
CARD=work/evo_d13_fsm_ext_blind_v1
export PYTHONDONTWRITEBYTECODE=1
export TMPDIR="$PWD/$CARD/private_local/tmp"
test -d "$TMPDIR"
test "$(git rev-parse HEAD)" = fe436f6d64bb4cd817c84c5d089afaa5862a76fe
test "$(git branch --show-current)" = codex/stop-r2p1-closure-archive
/usr/bin/python3 -I -B "$CARD/verify.py" --public
.venv/bin/python3 -B "$CARD/verify.py" --local
/usr/bin/python3 -I -B "$CARD/verify.py" --tamper-test
# 显式暂存本卡白名单公开件后，再跑暂存区白名单脚本（严禁 git add . / -A）
python3 -B scripts/check_d121_public_whitelist.py
python3 -B research_audit/audit.py check
git diff --check
git diff --cached --check
git diff --cached --name-only --no-renames
git status --short
```

### 9.3 封板线与下一阶段
- 本地交付最高记 `EXT_ENGINEERING_VERDICT = LOCAL_VERIFIED_PASS`、`FOUNDATION_PHASE_1 = PENDING_CLOUD_L3`，`NEXT = NONE`，停机等待 Cloud L3 终验与 Codex 复核。
- 双审通过后正式封板 **`FOUNDATION_PHASE_1 = COMPLETE`**（`CORE_V1 / EXT_V1 / DISCOVERY_INTERFACE_V2` 全部冻结），停止连续追加通用地基工单，下一主线直入 **`D13-L-LIFECYCLE-PRE20-01`**（自然行情生命周期自主发现）。
