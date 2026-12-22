# LC5-EVO-D1.3 ｜ D13-FSM-EXT-BLIND-01 V1.1 正式施工令

**方案 A+C · 五张只读挂接表、原子运动事件、已收盘日线对齐与发现接口 V2**

> **收件人 Antigravity　｜　签发人 ZPJ　｜　下发即生效**
>
> **V1.1 跨周期合稿。** Gemini 已批准原方案 A+C 的五表范围，CORE V1 已获云端与本地双审。ZPJ 本轮仅授权修订文档。下发仅执行既有 EXT 范围，§5.1 新槽位提案及 §12.4 的 Q1–Q6 待 Gemini 裁决。未裁决时保持原注册配置，禁止据提案改配置或开工 MT。裁决表见同目录 [L 预注册草案](D13-L-LIFECYCLE-PRE20-01_PREREG_CROSS_TF_DRAFT.md)，EXT 执行无需加载该草案。
>
> 请在指定父提交上执行本单，完成本地验收和一次受限独立审计。全部通过后仅提交本卡公开件，推送指定分支，提交回执供 Cloud L3 终审。遇到硬门失败按 §12 停止对应阶段，保留失败证据。
>
> 本文是 V1.0 与 V1.1 增量的合并执行版，已吸收 R20–R49、M01–M12 及省额度约束。只按本文执行，无需另拼旧稿。文件归档不代表已下发、开跑或通过。不得修改 CORE V1 或追溯改变旧研究裁决。

## 1　最高架构原则与完成标准

**去掉所有人工形态标签，机器仍须能从同一批 91,024 个决策时点读取当时可见的价格、11 线运动和原子事件。**

公共地基保留客观观测。通用算子负责窗口、线组、区间及事件关系。发现层负责提出形态、角色、顺序及交互假说。验证层负责检验预测和交易价值。本单只建设前两层及后续消费契约。

- 均线周期有长短，触发、承接、支撑、压力及背景角色全部留给发现层。任意均线在不同阶段可承担不同角色。任何实时角色必须由当时的可见前缀确定。
- 保留未触发、未恢复、失败、部分可见、未命名和低频路径。禁止用 S、AGE4、ME、已知拓扑、慢线就绪、样本支持度或未来结局过滤公共母池。
- 五层扇面、固定窗口、阈值和旧 S 分段均可绕开。允许发现层将来推翻已有形态。数学可计算、工程可复现、允许作为默认学习输入分别验收。
- 本单只做盲态工程。禁止形态寻优、预测打分、收益检验、未来首达、未来 MFE/MAE、持仓回放及科学晋级。历史窗内已发生的路径偏移按 §6.3 计算。
- **交付严格为四张棒表和一张事件表**，另交注册表、发现接口 V2、治理契约、源码、测试及验真材料。禁止新增第六张物理数据表、重建 CORE 或开 CORE-REV1。

```text
父提交与只读源封存 → 契约与输入白名单 → 四张棒表 + 一张原子事件表
    → V2 装配 → X01–X16 全量验收 → X17–X21 轻量验收
    → 脚本全绿 → 1 名独立审计 → 最终验包、提交、推送 → Cloud L3
```

## 2　身份、物理边界与启动检查

```text
WORK_ORDER                   D13-FSM-EXT-BLIND-01
VERSION                      V1.1
EXECUTOR                     ANTIGRAVITY
ARCHITECTURE                 A_PLUS_C
BRANCH                       codex/stop-r2p1-closure-archive
PARENT_COMMIT                fe436f6d64bb4cd817c84c5d089afaa5862a76fe
WORK_DIRECTORY               work/evo_d13_fsm_ext_blind_v1/
UPSTREAM_DIRECTORY           work/evo_d13_fsm_core_s_blind_v1/
CORE_PROTOCOL_SHA256         09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d
INVENTORY_PROTOCOL_SHA256    7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842
CORE_MANIFEST_SHA256         4d7b557408fb04ee17ff00d787ab64be50e99ef372d3671133ec7570ce78fffe
CORE_INTERFACE_V1_SHA256     c821a554dfbaa17b0790a871aefa14458a2ff3bf4b371f4a36229f3904c8ce04
STATIC_COST_D10_SHA256       8eaaef22cafc8dcb7e139ed67245c395a96698f4b679d94ed9896c18036576bc
CORE_PRIOR_SEAL_SHA256       f306c8a0c30c25e02b3c91efb131c2049a988f98be7e5cf07c95dd0a330dbcc1
LEDGER_SHA256                705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429
COMPUTE_TIER                 L / CPU_ONLY
CORE_V1                      FROZEN
NEW_REAL_Y                   0
NEW_SCIENTIFIC_TICKETS       0
GPU_HOURS                    0
MODEL_TRAINING               FORBIDDEN
OUTER_FOLD_ACCESS            FORBIDDEN
EXTERNAL_DATA_UPLOAD         FORBIDDEN
H20_PAYLOAD_ACCESS           FORBIDDEN
ZERO_HUMAN_CHART_REVIEW      LOCKED
STEP_3B                      DEFERRED
G2_FORMAL_PROMOTION          NOT_AUTHORIZED
W23_P2                       BLOCKED
```

1. 从项目根目录核对 `git rev-parse HEAD`、当前分支、远端分支头、索引、`git status --short`。父提交或远端不符，或有他人暂存内容，停止并报告。不得切分支、重置、清理或代为处理用户改动。
2. **本施工令位于 `handoff/`，可作为未跟踪文档存在。保留原样，严禁随施工提交。** 同样保护 `quant_lib/diagnostics/triage_samples_pool.json` 和 `quant_lib/diagnostics/triage_bars/TRG-0130.json`，只记路径和 Git 状态，不打开内容、恢复、暂存或删除。其他卡外预存改动同样隔离。
3. 仅允许本卡目录新增或修改。上游全部公开件和私有件保持只读。禁止改动 `quant_lib/`、`market-data/`、旧卡、`NOW.md`、`research_audit/`、`runs/evolution_ledger.jsonl`、`handoff/`、`shotcut/`。本卡治理同步留待另单。不得修改仓库公共白名单脚本。
4. 只读核对 CORE 的 `ARTIFACT_MANIFEST.json`、`evidence/summary.json`、`contract/DISCOVERY_INTERFACE.json`、`private_local/REDTEAM_PRIOR_SEAL.json` 及两轮16张 Parquet 封存清单。按物理字节与表集合验真，另绑成本表。启动和结束复核，上游不得漂移。
5. 全部临时文件、缓存、审计副本、访问与失败日志留在本卡 `private_local/`。禁向旧目录写字节码，设置 `PYTHONDONTWRITEBYTECODE=1`，临时目录指向本卡私有目录。行情计算进程禁止联网。唯一远端写操作为验收通过后向指定分支推送公开件。
6. 禁读其他行情库、完整 BASE30/POOL30、真实标签、H20 载荷、2020–2023 外折、A24、T5、OOT_2025、Vault_2026。旧科学票 437/438、旧校准失败账与原授权边界保持不变。

## 3　交付目录与资源预算

以下路径相对 `WORK_DIRECTORY`。在 `SCOPE.json` 冻结实际公开文件清单、参数、输入投影、字段版本、耗时和资源预算。允许合并小型源码文件，固定契约、数据文件与验收职责不变。

```text
SCOPE.json   REPORT.md   DELIVERY.json   ARTIFACT_MANIFEST.json
INDEPENDENT_REVIEW_LOCAL.md   commands.txt   verify.py
contract/
  FOUNDATION_REGISTRY.json          DISCOVERY_INTERFACE_V2.json
  UPSTREAM_BINDING.json             EXT_TABLE_SCHEMAS.json
  CLOCK_AND_ALIGNMENT.json          PARAMETER_REGISTRY.json
  DISCOVERY_BUDGET_AND_MDE_CONTRACT.json
src/
  input_firewall.py                 registry_loader.py
  ma_deduction_projection.py        fluid_micro_derived.py
  price_path_extended.py            htf_daily_alignment.py
  unified_event_stream_ext.py       reference/   render/
tests/   evidence/
private_local/
  ATTEMPT_LEDGER.jsonl   INPUT_MANIFEST.json   ACCESS_LOG.jsonl
  EXPOSURE.json   REDTEAM_PRIOR_SEAL.json
  ext_tables/
    ma_deduction_projection_v1.parquet
    fluid_micro_derived_v1.parquet
    price_path_extended_v1.parquet
    htf_daily_alignment_v1.parquet
    unified_event_stream_ext_v1.parquet
D13-FSM-EXT-BLIND-01_REVIEW.zip
```

- 使用 L 档 CPU，可向量化、分段、流式复核及确定性 CPU 并行。先报可用资源及小规模基准。禁止为节约资源删线、缩短历史、抽样替代全量门或降低精度。禁止新增付费资源、GPU、外部训练包和多路 Swarm。
- 本卡全部新增 Python 物理行数含测试和验证器 **≤11,842**，按逐文件实际行数求和。注册表读取、语义路由、权限分层代码占生产代码 **≤25%**。分母为 `src/` 中生产代码，排除测试、独立参考验收、空行、注释和独立文档字符串。混合文件按函数或行区间登记分子，禁止用无用代码稀释。按同一规则输出分子、分母、明细和比例。
- 每模块核心自由参数显式记账，原则上不超过5项。把确定性数学常量、工程参考配置与未来可搜索参数分开。先简化超额实现，仍超限则 `OVERENGINEERING_HOLD`。不得增设元数据服务、动态插件框架或单独枚举表。

## 4　只读输入、主键及通用计算

### 4.1 输入投影与基数

只准从 `UPSTREAM_DIRECTORY/private_local/` 读取以下计算输入。其他封存表仅作文件集合与物理哈希核验。严禁把 `opportunity_index` 的终态及任何完整路径总结投喂学习视图。

| 目录 | 文件 | 合法用途 |
|---|---|---|
| `pre20_snapshot/` | `observed_bars.parquet` | 同约连续 OHLC、有效性、缺口及合法自有预热 |
| 同上 | `decision_base.parquet`、`contract_segments.parquet` | 决策时点、段边界与索引管理 |
| 同上 | `me_raw_metrics.parquet`、`static_cost_table_d10.json` | TR、原始 ATR、价格粒度、成本对账 |
| 同上 | `expected_slots.parquet`、`time_block_skeleton.parquet` | 会话、缺失及 `trading_date` 归属 |
| `core_tables/` | `bar_index.parquet`、`continuous_features.parquet` | 唯一棒索引、原始量及兼容对账 |
| 同上 | `discrete_states.parquet`、`temporal_events.parquet` | 映射已冻结状态与事件，核对事件来源 |

按表逐列白名单读取。禁止读取其他真实周期数据、量仓列或完整标签。旧 S 专属字段仅做静态契约登记，专项授权前不装载。核对下列基线。

| 口径 | 精确值 |
|---|---:|
| 30m 活跃决策棒 `U_ALL_BARS_PRE20` | 91,024 |
| 含同约预热的观测棒 | 173,439 |
| 合约段 | 106 |
| `MATURE_8` / `SHORT_HISTORY`（CZCE.SA）/ `NOT_LISTED_PRE20`（DCE.lh） | 90,812 / 212 / 0 |
| `expected_slots` / 空时间戳槽 | 91,265 / 241 |
| 既有正向规范事件 / 涉及棒数 | 239,498 / 69,635 |
| 最大决策 `close_ts`，上海墙钟 | 1577804400 |

决策域严格 `1451606400 <= open_ts` 且 `close_ts < 1577836800`。仅同一获准合约的自有挂牌历史可作预热。预热不进决策分母。不得用旧主力、指数、跨缺口拼接或部分窗口均值补历史。

棒表主键 `K=(symbol, contract_id, bar_idx_in_segment)`。额外核验 `bar_id, segment_id, close_ts, available_at`。缺少 K 的旧表先通过 `bar_id` 映射到 `bar_index`，复核品种及收盘时刻。`expected_slots` 只有观测子集可进行 1:1 挂接。四张棒表各有且仅有 91,024 个 K，键集相等，缺值保留行。事件表以 `event_uid` 为主键、K 为外键。所有学习视图先按截止时刻和权限投影再装配。

### 4.2 参数化及新旧尺度

- 线集 `P=[3,5,10,20,35,50,60,120,168,300,600]`。单线输入 `n∈P`，方向 `s∈{+1,-1}`。禁止硬编码特定均线的策略角色。时间按同约连续棒序。每项独立预热，长线未知不阻断其他线。
- `A_t=me_raw_metrics.atr60_raw(t)` 是 30m 主分母，逐棒核对 `bar_index.atr60_raw`。仅有限正值有效。不得用 `ATR_safe` 或日线 ATR 替换。方向判据优先精确整数及有理数，连续量使用 float64。价格整数恢复实际单位时使用冻结 `price_scale`。
- 常规多空镜像以 `O'=2P0-O, H'=2P0-L, L'=2P0-H, C'=2P0-C, s'=-s` 验证。价格、tick、ATR 同比例缩放。只存规范方向时，须由合法历史无损重建另一方向。极值、持续、低谷、生命周期等禁止简单取负。镜像不增加独立样本。
- 缺失须保留空值、有效掩码和可区分的原因。至少涵盖预热不足、非法输入、缺口重置、零分母、未确认及数学不适用。不得以0、NaN或哨兵代替未知。
- 使用现有 `slope_raw_{n}`、`vel_p30_{n}`、`accel_raw_{n}`、`accel_scaled_{n}`。不新增加速度或曲率物理列。需要曲率时从同尺度速度与加速度按需推导。

通用线对算子接受任意合法 `a,b∈P, a<b`。旧 `CoreConfig` 仍只接受10组相邻对，另由 EXT 提供按需算子。令 `Δ` 表示同一连续段内的一阶棒差，使用相同的当棒分母。

```text
G(a,b,t)       = s × (MA_a(t) − MA_b(t)) / A_t
O_raw(a,b,t)   = s × Δ(MA_a − MA_b)(t) / A_t
CORE.openv_a_b = a × O_raw(a,b,t)
```

`O_raw` 不能用不同分母的 `G(t)-G(t-1)` 替代。非相邻间距可同分母望远镜求和，开口先消除各相邻对的短线周期缩放。接触、侧别及交叉用精确整数 `s × (b·sum_a − a·sum_b)` 判定。实际只物化 `3–5, 5–10, 10–20, 20–35, 35–50, 50–60, 60–120, 120–168, 168–300, 300–600`。不开放55对自由扫描。

### 4.3 运动来源与观察锚点

单棒 `act1_*, rol1_*, tot1_*` 为算术原语。对共同有效行，`n × act1_n = s(C_t−C_{t−1})/A_t`，11列单棒主动项仅一个线性自由度，不代表资金流向。

`actk_*, rolk_*, totk_*, wlen_*, rwin_state_*` 是锚点依赖量，登记或可重建 `anchor_mode, s0, t_star, k, direction, reset_reason`。支持 `FIXED_CAUSAL_K`、`RUNNING_TROUGH_ASOF`、`EXPLICIT_CAUSAL_WINDOW`。区分同约连续段起点、指定窗口起点与专项回调起点。

```text
D_n(j) = s × (C_int[j] − C_int[j−n])
t_star = [s0,t] 内使 D_n 最小的最后一棒
k = t − t_star
I = s × (C_t − C_{t−k}) / (n A_t)
R = −s × (C_{t−n} − C_{t−n−k}) / (n A_t)
I + R = s × [ΔMA_n(t) − ΔMA_n(t−k)] / A_t
```

历史完整且 `k=0` 时 `I=R=0`，记 `AT_RUNNING_TROUGH`。固定 k 要求正整数。不同线的默认就绪起点可能不同，比较同一过程须给出共同起点，或标识锚点不可比。改变方向必须重选低谷。跨缺口窗口拒绝或显式重新初始化，绝不静默缩窗。切段或断档时同时清空低谷、首次恢复、轮次与事件关联，旧事件日志原样保留。

## 5　注册表与 DISCOVERY_INTERFACE_V2

### 5.1 不可变版本

`FOUNDATION_REGISTRY.json` 统一登记下列12个模块，逐项绑定源码、定义、schema、存储及依赖版本。旧卡共享表采用同一物理摘要加独立列投影，多文件实现可用规范化清单摘要。

| 来源 | 模块（统一前缀 `CORE.`，版本 `@v1`） |
|---|---|
| 旧 CORE 冻结七项 | `MA_KINEMATICS`、`MA_CONTRIBUTION`、`MA_RELATION`、`TEMPORAL_EVENTS`、`PRICE_PATH_MINIMAL`、`FAN_STRUCTURE`、`MARKET_ACTIVITY` |
| EXT 五项 | `MA_DEDUCTION_PROJECTION`、`FLUID_MICRO_DERIVED`、`PRICE_PATH_EXTENDED`、`HTF_DAILY_ALIGNMENT`、`UNIFIED_EVENT_STREAM_EXT` |

每模块最多20个顶层字段。建议使用以下17项。字段例外用 schema 模板及 V2 引用，禁止另建重型注册系统。

```json
{
  "module_id": "", "version": "", "status": "", "semantic_layer": "",
  "source_commit": "", "definition_sha256": "", "implementation_sha256": "",
  "schema_sha256": "", "table_sha256": null, "dependencies": [],
  "primary_key": [], "foreign_key": [], "availability_rule": "",
  "parameter_ref": "", "flags": {}, "supersedes": null, "superseded_by": null
}
```

- `status` 限 `ACTIVE / DEPRECATED / SUPERSEDED_BY_V2 / OPTIONAL_CHANNEL_RESERVED`。旧版指纹锁定。对本卡自产模块用父提交、模块内容哈希及交付后 Git 回执绑定，避免要求文件内嵌自身提交哈希。
- `semantic_layer` 严格限 `FOUNDATION_PRIMITIVE / REFERENCE_AGGREGATION / ANCHOR_DEPENDENT_VIEW / COMPOSITE_PATTERN`。审计、假说依赖、物化、锚点、角色、学习权限、参数化能力写入 `flags`。算子、事件等级及视图 ID 不扩充该四值集合。
- 30m 为唯一物理基线。`HTF_DAILY_ALIGNMENT` 只提供同段 30m 聚合的已收盘日线原型，不能替代正式 1d 快照。保留原五档发现资格，建设顺序不指定周期角色。
- **Q1 待裁决的槽位映射，仅供审议。** 拟预留 `MULTITF_5M / MULTITF_15M / MULTITF_60M / MULTITF_240M / VOL_OI`。拟将 5m/15m/30m/60m/240m/1d 平等用于发现，10m/120m/2d/4d 后置至 MT2 证明增量并经 Gemini 另裁。未获裁决沿用原四槽（5M、10M、15M、60M）与 VOL_OI，全部关闭。
- 本卡不读其他周期源或逐笔 tick，不生成量仓代码，不增加物理表。原静态 tick_size 粒度核验保留。禁止上传数据、解锁 2024/2025/2026 或 5 个 transfer symbols。
- 新版只发新表和新注册表快照。旧表、旧注册表、旧研究锁全部保留。加载时强制显式版本，旧版可回放。未登记、版本不符、缺值自动回退或静默选最新版均拒绝。

### 5.2 九个逻辑视图

新增 `contract/DISCOVERY_INTERFACE_V2.json`。旧接口的195项逻辑特征与连续表195个物理字段不能按位置配对。逐字段或按模板展开，给出来源表列或复算公式、版本、类型精度、方向变换、单位尺度、预热、缺失、锚点、重置、可用时刻、代数依赖、权限与所属视图。逐列核对实际 schema，含旧逻辑清单未列出的物理列。无映射字段默认拒绝投喂，输出未映射清单。不得靠重命名绕过权限。

| 视图 | 可装配内容 | 权限 |
|---|---|---|
| `V0_RAW_OHLC` | 原始 OHLC、无损重建所需输入、纯价格路径算子 | 自主发现基础 |
| `V1_MA_KINEMATICS` | 11线位置、速度、加速度 | 自主发现基础 |
| `V2_MA_CONTRIBUTION` | 单棒主动、滚出及总变化 | 自主发现基础，披露秩约束 |
| `V3_ATOMIC_RELATIONS` | 间距、相对运动、接触、侧别与交叉 | 自主发现基础 |
| `V4_ATOMIC_EVENTS` | 当时已知的真实原子变化 | 自主发现基础 |
| `V5_MARKET_PRIMITIVES` | 振幅、TR、原始 ATR、tick 粒度、客观净位移 | 自主发现基础 |
| `V6_REFERENCE_VIEWS` | 固定线组、五态、运行低谷、ME 阈值、固定统计窗口及日线聚合参考 | 默认关闭，参考增强实验显式启用 |
| `V7_PATTERN_VIEWS` | 七类拓扑、S 专属锚点、锚定安静回调 | 默认关闭，另行授权后仅按前缀重建 |
| `V8_AUDIT_ONLY` | 合约身份、治理时钟、样本资格、事后分段和完整路径总结 | 仅路由、质检、分组或审计，永禁预测 |

V0–V5 可分别请求，不能默认全量堆叠。本卡只验证装配。V7、V8 的禁读内容仅静态登记，不为补映射去读取。任何只能事后获得的字段一律属于 V8。公共键和时钟可供装配器使用，必须与数值学习矩阵物理分离。

- 五层参考 `L0=[3,5,10], L1=[20,35], L2=[50,60], L3=[120,168], L4=[300,600]`，标 `REFERENCE_GROUP_VIEW`、`exclusive_grouping=false`。固定分组不得替代单线。
- 旧五态归 `ANCHOR_DEPENDENT_VIEW`，标 `REFERENCE_LIFECYCLE`。七类拓扑归 `COMPOSITE_PATTERN`，标 `PATTERN_REFERENCE_VIEW / OPEN_SET`。保留多标签、其他合法结构、部分可见与未知，不以首个恢复或主分类替代整条路径。
- `me_local`、`me_bg` 含窗口和阈值，连同 `ME_bg_dormant`、疑似锁板和 `me_local_quiet_in_active_bg` 归 V6。`me_pullback_quiet_l2_v1` 归 V7，标 `ANCHOR_DEPENDENT_VIEW`、`anchor_dependency=POOL30_L2_V1`、`universal_market_state=false`。新锚点须另发版本。缺失、成交约束及 ATR_safe 保护独立保留，不改变原始运动或成本分母。
- 必须支持 `VIEW_PRICE`、`VIEW_MA_CONTINUOUS`、`VIEW_ATOMIC_EVENT` 分别、两两和三者联合共7种装配。价格通道不读均线；均线通道不暗含 ME、S 或低谷；事件通道不暗含锚点及事后总结。依赖仅供重建时不得顺带输出为特征。每种装配使用相同 K 和截止时间，各自掩码独立。支持禁用拓扑的原始状态与事件查询，不能要求调用旧 G05 分类器才能访问底层数据。

## 6　五张外挂表的字段与算法

下列字段名为逻辑模板。每张棒表含 K、校验键、版本、适用掩码和原因码。无损冗余量可用公式映射，必须列出实际列名及重建测试。除明确的按需量外，指定物化字段必须存在。

### 6.1 `CORE.MA_DEDUCTION_PROJECTION@v1`

接口 `deduction_projection(period,horizon,direction)`、`projected_gap_contraction(a,b,horizon,direction)`。默认物化所有 `p∈P` 和 `k∈{1,3,5}`。其他步长仅提供合法参数能力。完全剥离旧 Block F 的 ATR14、裁剪和额外波动估计。

```text
C_out(p,k) = mean(C[t−p+1 : t−p+k]，两端都含)      1 ≤ k ≤ p
D(p,k)     = s × (C_out(p,k) − C_t) / A_t
h          = min(k,p)
MA_flat    = MA_p(t) + [h C_t − Σ(j=1..h) C_{t−p+j}] / p
```

- 物化 `deduct_threshold_atr60_ma{p}_k{k}` 33个槽，保留已知滚出均值或其无损直接重建式。`k<p` 正常，`k=p` 标 `VALID_FULL_REPLACEMENT_BOUNDARY`。`k>p` 的真实滚出阈值及其参考坐标置 `UNKNOWN_K_GT_P`，验 MA3×5。横盘假设在 `k≥p` 时仍精确为 `C_t`。不得读取未来收盘。
- 按合法集合 `V_k` 物化 `rollout_directional_share_k{k}`、`rollout_eligible_count_k{k}`、`rollout_directional_count_k{k}`、`rollout_equal_count_k{k}`。比例为 `count(D<0)/|V_k|`，空分母 UNKNOWN，零值单列。
- 每个默认步长只对10相邻对物化 `projected_absolute_gap_contraction_{a}_{b}_k{k}` 和 `projected_cross_state_{a}_{b}_k{k}`。收口量为当前绝对间距减横盘投影绝对间距，再除当棒 `A_t`。侧别按有向精确差判定，保留原侧、投影侧与接触零，禁止用浮点误差造交叉。
- `deduct_tailwind_share`、`deduct_pinch_risk` 仅为历史名称映射，不重复存列，不解释收口好坏。
- `vol_null_prob_up_ma{p}_k{k}=Φ(−D/√k)` 仅 `DERIVED_ON_DEMAND`。登记 `RAW_INFORMATION_INCREMENT=0`、`DETERMINISTIC_TRANSFORM=true`、`MODEL_COMPLEXITY_INCREMENT=MODEL_DEPENDENT`、`MARKET_PROBABILITY_CALIBRATED=false`。不物化33列，不用高斯假设做地基准入。

### 6.2 `CORE.FLUID_MICRO_DERIVED@v1`

令 `F` 为多头 H、空头 L，`B` 为多头 L、空头 H，`R=H−L`。所有均线使用当棒收盘后确定的值。

| 物化字段 | 定义 |
|---|---|
| `dist_close_ma{n}_atr60` | `s(C−MA_n)/A_t` |
| `dist_extreme_ma{n}_atr60` | `s(F−MA_n)/A_t` |
| `dist_adverse_ma{n}_atr60` | `s(B−MA_n)/A_t` |
| `nu_fric_atr60` | `tick_size/A_t`，只表示最小价格粒度 |
| `gap_open_atr` | `s(O_t−C_{t−1})/A_t`，无合法前收或缺口首棒未知 |
| `bar_body_atr` | `s(C−O)/A_t` |
| `bar_body_to_range` | `s(C−O)/R` |
| `bar_close_pos_clv` | 多头 `(C−L)/R`，空头 `1−(C−L)/R` |
| `bar_upper_wick_ratio`、`bar_lower_wick_ratio` | 多头分别为 `(H−max(O,C))/R`、`(min(O,C)−L)/R`，空头互换 |

价格距离为全11线共33项。验 `extreme ≥ close ≥ adverse`，两端距离差为 `R/A_t`。验 `gap_open_atr + bar_body_atr = signed_close_increment` 和 `abs(bar_body_to_range) + upper + lower = 1`。零振幅时所有以 R 为分母的字段置 `UNKNOWN_ZERO_RANGE`，不补 0.5。禁止加入流体临界阈值、主观风险或交易判断。

**成本独立对账。** 以冻结成本表的 `tick` 核对 `bar_index.tick_size`。设 `c1,c2` 为 `cost_1t_over_atr14_raw`、`cost_2t_over_atr14_raw`，`f=fee_max_ticks × fee_buffer_mult`。在90,908根合法棒上逐棒验 `(c2−c1) × ATR14_raw = tick` 和 `ci × ATR14_raw = (f+i) × tick`（i=1,2）。其他棒分账。禁止把一档含费总成本当 tick。

**扇面。** `kendall(ma_set,t,direction)` 允许任意显式合法子集。仅物化全11线参考及有效性。有效集合 V 上用 Kendall τ-a，按周期升序，对所有有效 `a<b` 的 `sign[s(MA_a−MA_b)]` 求和除以有效对数。平价贡献0，少于两线未知。发布 `fan_kendall_tau_11, valid_ma_count, valid_ma_mask, valid_pair_count, tied_pair_count, full_11_ready`。掩码位按 P 顺序，部分覆盖与全覆盖分账。内部求和不开放55对搜索。

**波动。** 支持 `rank(x,W)`、`median_ratio(x,W)`、`rolling_dispersion(x,W)`。后者为总体标准差，按需计算。物化 `vol_ratio_14_60=ATR14_raw/A_t`、`atr60_pct_rank_w240`、`atr60_pct_rank_w600`、`atr60_over_median_w600`。窗口含当棒最近 W 个同约连续有效值，中秩为 `(小于当前值个数 + 0.5 × 等于当前值个数)/W`，中位比为当前值除以窗口中位数。禁止静默缩窗或全样本标准化。240/600 为参考配置，不锁定唯一市场尺度。

**D-75 时钟。** `is_night_session` 继承 `expected_slots.session_kind`。`bars_since_session_open` 按同段同交易日期内连续相同 `session_kind` 区间从0计，`bars_since_trading_day_open` 按同段交易日期从0计。`is_session_open_bar` 只在可证首棒时为真。核对 `session_id/intra_bucket_30m`，不单用 session_id 划分日夜盘。段首不明标 `PARTIAL_SESSION_START`，不可证的实际开场位置未知。只用已知前缀及冻结日历。四项均为 `CLOCK_METADATA_ONLY`，不得进入预测或交易输入。

### 6.3 `CORE.PRICE_PATH_EXTENDED@v1`

实现 `price_path(start,end)`、合法历史窗口及已确认事件区间重建。仅用同约 OHLC、TR 和合法分母。自然行情时长无需等于均线周期。本卡只新增 `W∈{120,168,300,600}`，每窗7项，共28项。

1. 位移 `disp_w{W}=s(C_t−C_{t−W})/A_t`。`plen_w{W}` 为这 W 次收盘增量的绝对值之和除以 `A_t`。`er_w{W}` 为绝对净位移除以未归一化路径总长，合法零路径依旧版取0。
2. 极值窗口 `J=[t−W+1,t]`。令 `F*=max(sF_j)`、`B*=min(sB_j)`，均在 J 内取。`mae_w{W}=max(0,sC_{t−W+1}−B*)/A_t`，`dd_w{W}=(F*−sC_t)/A_t`，`rec_w{W}=(sC_t−B*)/A_t`。
3. `ret_dur_w{W}` 为当前棒距 J 内最近一次达到 `F*` 的棒数。并列取最新。要求 W+1 根有效棒，ATR 无效时只屏蔽依赖该分母的量，按旧实现分别对账。
4. 先以新增算子全量回算旧 `3/5/10/20/35/60` 六窗共42项，对齐 `src/core/price_path_minimal.py` 及旧连续表，再独立验四个长窗。段首从同约预热重建，不以 MA 就绪筛选价格路径。

### 6.4 `CORE.HTF_DAILY_ALIGNMENT@v1`

在 `src/htf_daily_alignment.py` 分开提供以下接口。周期、均线集合显式传入。本卡只从冻结 30m 快照形成日线，方向和斜率仅物化日线 `5/10/20/60`，加速度只留通用接口。

```text
align_asof(source_timeframe, target_timeframe, decision_at, confirmed_at, available_at)
htf_ma_direction(period)   htf_ma_slope(period)   htf_ma_acceleration(period)
alignment(source_ma_set, target_ma_set, source_timeframe, target_timeframe)
```

**聚合。** 使用 `time_block_skeleton.trading_date` 归日。先查 `symbol × trading_date` 的主力段数，再按 `symbol, contract_id, segment_id, trading_date` 排序聚合。合法完整日开盘取首 O、最高取 max H、最低取 min L、收盘取末 C。日线直接流式装配到30m棒表，禁止物化第六张表。

| 品种交易日分组 | 必须对账 |
|---|---:|
| 单段有日夜盘 | 6,290 |
| 单段只有日盘 | 183 |
| 两段分别承担日夜盘 | 58 |
| 两段且夜盘存在分段 | 37 |
| 合计 | 6,568 |

- 后两类合计95个品种交易日，整日 `UNKNOWN_ROLLOVER_DAY`。同日不同段严禁拼接。该日完整性只能在其结束且证据可见后裁决，不得回写当日早盘，也不得在当日特征提前泄漏稍后的换约。
- 核对 `expected_slots`。有明确正常无夜盘依据方可记 `VALID_WITH_SCHEDULED_CLOSURE`。`NO_NIGHT_BARS_RECORDED_SCHEDULE_OR_ILLIQUID`、`FIRST_LISTED_OR_YEAR_START_NO_NIGHT` 单独不足以证明完整。缺棒、不明、尚未完成分别标 `UNKNOWN_INCOMPLETE_DAY / UNKNOWN_SESSION_COMPLETENESS / NOT_YET_CONFIRMED`。正常可证闭市不造棒、不当缺口。
- 新段独立预热。非法完整日、缺失应有交易日或中断须断开连续日线窗口，不得跳过缺失拼接，也不得用旧段状态填充。预热不足标 `UNKNOWN_DAILY_WARMUP`。

**时钟。** 决策棒归属 D。必须同时满足 `closed_trading_date < D`、`htf_confirmed_at <= decision_at`、`htf_available_at <= decision_at`。采用保守规则，在下一交易日第一根合法已完成30m棒可见后，才确认和发布上日状态。可用时间取全部依据首次可见时间的最大值。当前日 OHLC 永远不进当前日的已完成日线特征，禁止按全样本已知的末棒提前发布。日内同段快照固定，换段即隔离，截点未获确认的末日不得强行发布。

**日线运动。** 最近合法已确认日为 d，`delta_p=(C_d−C_{d−p})/p`。无分母方向取精确 `sign(C_d−C_{d−p})`，至少 p+1 个完整连续日。斜率为 `s × delta_p / ATR14_daily_raw`。用14次同约日线真实范围算术均值及合法前收，独立于30m标尺。方向与斜率的就绪掩码分开。日线方向保留规范方向以供一致度使用。

**跨周期聚合。** 所有有效来源与目标线对的方向符号乘积取平均，零方向贡献0，空分母 UNKNOWN。两侧用相同规范方向，整体镜像结果不变。固定 `L0..L4` 对齐只属 `REFERENCE_AGGREGATION`，附组成掩码和真实分母。

```text
closed_trading_date   htf_confirmed_at    htf_available_at
htf_source_segment_id htf_daily_valid_count htf_daily_status htf_daily_atr14_raw
daily_ma{p}_direction daily_ma{p}_slope_atr14
daily_ma{p}_ready     daily_ma{p}_slope_ready
htf_alignment_L{j}    htf_alignment_valid_count_L{j}
```

日线 MA60 因主力段长度导致低覆盖属 `STRUCTURAL_WARMUP_LIMIT`。在 `anti_collapse.json` 列出各品种、各日线周期的有效数、合法分母、段首损失和重新就绪时延。天然低覆盖不判失败，已满足条件却丢失状态仍阻断。日线仅为因果对齐样板，不能声称已具备完整挂牌日线历史。

### 6.5 `CORE.UNIFIED_EVENT_STREAM_EXT@v1`

**范围。** 逐条无损映射上游239,498个规范正向事件。允许的新增内容仅限单线原子变化、线对侧别/接触/交叉、扇面客观组成或可用性变化、已完成日线发布、合法数据中断与恢复。固定层级和旧锚点事件仅以兼容来源保留，默认原子视图不引入它们。已存在的同一语义事件复用来源 ID，不得重复计数。

```text
event_uid  source_event_uid  source_module  source_version
symbol  contract_id  segment_id  bar_idx_in_segment
event_bar_idx  confirmation_bar_idx
timeframe  parent_timeframe  subject_type  subject_id
event_type  direction_s  event_seq_id  transition_origin
event_time  observed_at  confirmed_at  available_at
payload_schema_version  payload
```

- 主体为 `MA_LINE / MA_PAIR / FAN_LAYER / HTF_DAILY / DATA_VALIDITY`。保留旧事件的轮次、上一次非零侧、接触时长等原始负载。K 指向事件可用于决策的棒，原始发生与确认位置另存。没有可用决策棒的未确认事项不得强行发布。
- `event_time ≤ observed_at ≤ confirmed_at ≤ available_at`。复用 `query_events_asof` 语义，查询时同时要求 `confirmed_at ≤ τ` 和 `available_at ≤ τ`。事件只追加，禁止未来确认后回写。组合事件将来须等待全部依据可用。
- `event_seq_id` 仅用于确定性排序。缺可靠子线证据时同棒事件记 `SAME_BAR_ORDER=UNRESOLVED`，不能推断棒内先后。精确时间和棒序不可替换为离散时滞箱。
- 先按 as-of 截止过滤，再按棒聚合或装成列表，最后左挂到全棒。禁止原生事件直接展开为棒级样本。有效无事件为空列表，信息未知另有掩码。负向状态由历史重建，不直接复制正向恢复。

**首次就绪与真实变化。** V2 必须区分 `INITIAL_OBSERVATION`、`OBSERVED_TRANSITION`、`POST_GAP_INITIALIZATION`、`UNKNOWN_TRANSITION_ORIGIN`。旧 `WEAKEN_START` 可能由第一次就绪就处于弱态产生。保留该原始记录，只有前态可证的 `OBSERVED_TRANSITION` 默认参与事件接力。不得将首个可见值误作从相反方向转来。

**未穿零的变化。** 按 §4 的精确整数 `D_n(t)` 及 `B_n(t)=D_n(t)−D_n(t−1)` 计算。下列四类原子变化必须可查询，可按需从合法前缀重建，不要求为每次变化增加物理行。负载含 `ma_period, direction_s, previous_sign, current_sign, transition_origin` 及四时钟。

| 原子变化 | 连续有效前后棒条件 |
|---|---|
| `VELOCITY_SIGN_CHANGE` | D 的三值符号发生改变 |
| `ACCELERATION_SIGN_CHANGE` | B 的三值符号发生改变 |
| `FLAT_ENTER` | D 从非零进入零 |
| `FLAT_EXIT` | D 从零离开 |

零平台只记录真正边界。给同次变化保留共同来源，子类型和父类型不可累计成独立机会。D 连续同号且非零时，`D×B>0` 为速率增加，`D×B<0` 为速率下降，`B=0` 为速率不变。方向穿零、初始化、缺失另列。不能跨 UNKNOWN 推断变化。

旧五态 `NEVER_WEAK / WEAK_UNRECOVERED / RECOVERED / RECOVERED_THEN_FAILED / UNKNOWN` 只作参考。`NEVER_WEAK` 仅表示自指定起点有向 D 始终大于0，仍可能出现多次减速和再加速。G05 原始窗口查询必须允许跳过拓扑分类，换起点、换方向、断档后按新连续域重建。

**发现层边界。** 只登记 `DISCOVERY.PRICE_EXCURSION_PATTERN` 为未来候选名。极值、峰数、峰间配对、谷底、突破、峰间效率与推力比均不在本卡实现、统计或验收。禁止生成 S 成立、趋势启动/结束、健康、背离、预警、买卖点等复合标签。预留事件接口不等于授权生成复合事件。

## 7　未来发现预算与最低效应契约

在 `contract/DISCOVERY_BUDGET_AND_MDE_CONTRACT.json` 冻结以下值。**本卡不执行任何搜索、评分或校准。** 工程验收不得以这些数值删除稀有路径。

```text
APPLIES_TO                         FUTURE_DISCOVERY_AND_VALIDATION
APPLIES_TO_FOUNDATION_RETENTION    FALSE
MINIMUM_EFFECT_OF_INTEREST         LOCKED
ACTUAL_STATISTICAL_MDE             NOT_YET_ESTIMATED
POWER_CALIBRATION                  REQUIRED_AT_APPLICABLE_STAGE
CPU_LAG_BINS                       [0,0] [1,3] [4,8] [9,20] [21,60]
SUPPORT_MIN                        100
MATURE_SYMBOL_SUPPORT_MIN          5/8
YEAR_SUPPORT_MIN                   3/4
M_DISC_MAX                         2000
DISCOVERY_BH_FDR_Q_MAX             0.05
K_FORMAL_MAX_PER_BATCH             10
FORMAL_FWER_METHOD                 HOLM_OR_ROMANO_WOLF
```

- CPU 负责将来的离散事件接力和无序共现对照。时滞按同约连续棒序，支持度按冻结母波与子机会去重，同棒并发不推断顺序，多周期投影不重复记独立机会。
- 每个预登记发现族所有接触结果的组合、阈值、目标、时滞、停时、模型和修订累计计费，禁止拆卡规避。正式比较取本上限与父约更严格者。自适应搜索与内部评价分离，或采用有效的选择后校准。使用 BH 须验证适用依赖条件，不能仅凭名义 p 值宣称 FDR 受控。
- 相对 M0 的 ΔAUC ≥ +0.025。有序相对 P2 的 ΔAUC ≥ +0.010 且 ΔE[R] ≥ +0.03R。高分桶独立波 n ≥ 200，同盈亏比胜率提升 ≥ +4.0 pp，且扣2 tick 后净 E[R] ≥ +0.04R 或净 PF ≥ 1.15（后二者二选一，其他门保留）。跨年同号 ≥3/4、跨成熟品种同号 ≥6/8。
- AUC 用于未来预测发现。R、胜率、PF 须另获固定风险与成交行动评价授权。四年同号面板和 2017、2018、2019 三个扩展训练内部评价片分别列示。训练年不冒充留出年，效应门槛不冒充已证明的统计功效。
- 保留 P0 原 M0、P1 纯价格、P2 无序、P3 有序及纯背景对照。P2 终端棒固定，在同一观察域对前序历史整棒跨通道联合置换，掩码同步。禁止按单线各自打乱。P2 不携带首次位置、转移次数、持续时间、恢复年龄、低谷年龄或其他直接编码顺序的特征。其他派生量必须证明置换不变。用同终端、同前序行多重集合的两条路径验证 `P2(a)=P2(b)` 且 `P3(a)≠P3(b)`。
- H20 将来另签安全前缀适配器，只作自动启发种子，保留模糊分类及窗口暴露记录，不作监督真值或人工看图验收。GPU 继续锁定，未来先过零行情 Stage 0 且由 ZPJ 另批，才可用于连续轨迹几何学习。不得提前出训练包。

## 8　X01–X21 验收矩阵

### 8.1 全量与确定性验收 X01–X16

对适用真实行逐项复算，结合必要的确定性边界夹具。独立参考实现不能直接复用被测计算函数。先冻结适用域，再比较值与掩码。每门输出输入指纹、检查数量、可用分母、最大误差、离散差异、预期与实测、原因及逐项 `detail`。

| 门 | 必须通过的检查 |
|---|---|
| X01 | 父提交、协议、公开清单、16张私有表及成本表前后无漂移，访问记录只含白名单 |
| X02 | 四表各91,024个唯一 K，集合与 U 相等，事件外键全命中，装配零扩行，封存主键及基础字段摘要 |
| X03 | 批算、逐棒及前缀截断一致，扰动后缀不影响已发布值、事件、时钟和掩码 |
| X04 | 多空加法镜像、极值互换、方向低谷重选、状态事件重建 |
| X05 | 价格、价格尺度、tick、ATR 同口径正比例变换，3/7/100倍无量纲结果不变 |
| X06 | 逐棒平价替换与公式对账，验 k 小于、等于、大于 p，验合法分母、接触和穿越 |
| X07 | 距离顺序、极值差、实体加跳空、影线、零振幅、Kendall 平价及波动窗口 |
| X08 | 静态 tick 与棒表一致，90,908根双档差分及含费完整恒等式 |
| X09 | 42项旧窗兼容、28项长窗独立复算、段首同约预热、零均线依赖 |
| X10 | 6,568品种交易日守恒、95个跨段全隔离。跨夜、跨午夜、周末、节假日、短会话、缺失、末日截断和换月，禁止同日未完成数据泄漏 |
| X11 | 239,498条旧事件逐一追溯，来源、方向、初始化和真实转移分开。重复映射、无主键及不可重建项均为0 |
| X12 | 四时钟、延迟确认、只追加、同棒并发无伪排序、未确认不可见，发生棒禁止提前可用 |
| X13 | 五棒合成母池分别锁 v1 五行、v2 三行。两版均装配五行，v2 缺两行显式未知，回放 v1 字节相同。拒绝重复键、越时和自动回退 |
| X14 | 未来预算数值、适用阶段、门逻辑、权限与父约一致，不执行任何效果判断 |
| X15 | 原始量、方向、空值原因守恒。按品种和年度披露覆盖、退化、熵和有效秩，分开数学依赖、自然稀疏、预热限制及实现坍缩 |
| X16 | 单目录、五表、代码预算、零新增 Y/票/GPU、无人工看图、审计人数与保护文件合规；审计后复核最终状态 |

X10 必做后缀扰动。对同一合成交易日改变最后一棒 OHLC，所有当日日线输入及已完成日线状态必须不变。允许当时可见的30m目标方向自身改变，不能误把合法的30m变化记为日线泄漏。另用相同已知前缀、不同未来换约结局测试当时的可用性完全一致。

### 8.2 X17–X21 假说解耦轻量验收

**每条合成变化路径≤100棒，五门累计墙钟≤60秒。** 对长均线可用显式可解析的合成历史缓冲作为初态，由独立公式核验初始滚动和、历史队列及首步更新。不得把未验证的缓存当作自然预热。真实预热和完整长窗验收仍属 X01–X16。

X17–X21 不重算真实市场特征。X18、X21 允许只读使用 X02 已封存的全量索引、列投影引用和摘要验证装配守恒。报告计时起止、各门与总墙钟。超限打回简化，不得削减质量。

| 门 | 自动通过条件 |
|---|---|
| X17 | 11线同算法族，无隐藏指定角色。换周期、换线组、非相邻数学重建、10对缓存与两种开口尺度一致。未就绪线独立未知 |
| X18 | 禁用五层、旧 S 分段、AGE4、拓扑、锚定 ME、运行低谷视图后仍指向全部91,024个唯一决策键。比较原始连续字段、原子事件及缺失掩码摘要，验证小夹具实际读取无损 |
| X19 | 构造同为 NEVER_WEAK 的匀速与减速再加速路径，必须能以原子运动区分。覆盖首次弱态、触零后恢复、中线先恢复、逆序、非相邻先变、同棒并发、多次起伏及等高平台、未分类路径。换方向、换起点、插入缺口后不串历史 |
| X20 | AST 传递依赖与运行时列白名单双检，拒绝策略掩码、结果、最终持续期与回调结束原因。验证同棒无伪排序、延迟事件不可见、负向依赖重建及 §7 的 P2/P3 反例 |
| X21 | 检查 V0–V8 及三通道七组合。V6/V7 默认关，V8 禁预测。索引共享、掩码独立、无事件不丢棒。未登记列、重复键、静默回退与越权装配拒绝，明确旧版回放成功 |

继承 CR-13/14、DUP_09/10。禁止直接、间接或动态导入 `quant_lib.entries/exits/strategies`、`gate12_*`、`gate1_samples_check.py`、`gate2_bigstage_audit.py`、`run_agent_benchmark.py`、旧 V4.7 及离线样本审计脚本。不得以 EMA5、`echo_uf` 或旧扣除代理替代精确 SMA 分解。

拒绝 `future_*`、`real_y`、`pnl`、`entry_signal`、`exit_signal`、`winning_pattern`、`trend_success`、`optimal_entry`、`optimal_exit`、`final_end_reason`、未授权量仓列及其别名。首要防线是允许列表，未知字段默认拒绝。

## 9　证据、验证器与旧缺口闭环

### 9.1 公开证据

`evidence/` 至少交付以下机器可读 JSON。报告正文和数值表由脚本从证据确定性生成。不得发布逐棒价格、私有事件明细、主机绝对路径、密钥或可还原的私有样本。

```text
upstream_integrity.json            input_projection_audit.json
primary_key_reconciliation.json    deduction_projection_audit.json
fluid_micro_identity_checks.json   tick_cost_reconciliation.json
price_path_extended_audit.json     session_clock_audit.json
daily_alignment_audit.json         daily_rollover_isolation.json
event_stream_conservation.json     atomic_event_clock_audit.json
registry_replay.json               discovery_budget_audit.json
anti_collapse.json                 hypothesis_decoupling.json
code_budget.json                   x01_x21_acceptance.json
summary.json
```

- `primary_key_reconciliation` 保存有序 K 摘要、映射及重复/缺失计数。`hypothesis_decoupling` 保存视图消融摘要、P2/P3 反例、掩码及轻量门耗时。日线证据列全分组、可用率、未知原因、跨段及未来泄漏数。
- 各表提供 schema、行列数、最早/最晚可用时间、物理 SHA-256 与规范化内容 SHA-256。固定排序、单位、浮点序列化、空值表示、编码及换行。公开验证所需的确定性小夹具可一并交付。
- `REPORT.md` 明示工程结论、自然覆盖限制、未验证范围及未来保留问题。对实际数据无预测或交易结论。

### 9.2 三种验证模式

1. `verify.py --public` 使用纯标准库，可离开 Git 和私有目录运行，复算公开证据、全部合成参考明细、报告、清单、字段映射和裁决。支持纯解压包；如提供 `--allow-unpackaged`，仅豁免外层 ZIP/交付封套存在性并显式标注范围。
2. `verify.py --local` 先过公开检查，再通过独立实现对授权 PRE20 输入、五张私有表逐行复算，核验数值、主键、时钟、适用掩码、事件来源、覆盖守恒和版本绑定。完整私有证据留在卡内。禁止依赖被测函数自证。公开不能证实的私有事实必须明确分级。
3. `verify.py --tamper-test` 在本卡私有临时目录复制公开夹具，验每个攻击命中指定拒绝原因。不得改旧卡、真实表、原交付物。单项被攻击验证器应非零退出，套件仅在全部预期阻断时返回0。

### 9.3 强制闭环

- **NB-L3-CORE01-01**　独立锁定绝对误差上限 `1e-12`。对适用门及所有层级 `detail` 中每个误差字段逐项核对类型、有限性、非负性与上限。离散、掩码、计数和时钟差异严格为整数0。验证最大值与全部子项相符。不可采信自报 `passed` 或自设容差。
- **NB-L3-CORE01-02**　所有可加计数逐键复算 `ALL(k)=MATURE_8(k)+SHORT_HISTORY(k)+NOT_LISTED_PRE20(k)`。未上市组为0。仅允许登记稀疏键按0补齐。分母、占比、均值及统计量从合法充分统计或私有全量数据重推，禁止比例直接相加。
- **NB-L3-STEP3A-01 / NB-L3-INV01-01**　`summary.json` 顶层键集合严格相等。所有 JSON 拒绝重复键、未知或缺失必需键、布尔冒充整数、非有限值、非法枚举。适用明细与独立参考逐项深比较，不仅核总数或哈希。

## 10　确定性对抗用例

覆盖下列35项。对可重签语义攻击，重绘依赖汇总及报告，再重签清单、交付封套并重打包，仍应由对应语义门拒绝。脚本记录每项构造、预期和实际错误、退出码。轻量语义用例复用小夹具，禁止重复跑全量市场。

| ID | 攻击 | ID | 攻击 |
|---|---|---|---|
| T01 | 误差改0.05且仍报 PASS | T02 | ALL 两键等量互换，分组不动 |
| T03 | 改容差后重签 | T04 | 用含费 Cost1t 替代 tick |
| T05 | 30m 主分母换 ATR14 | T06 | k>p 读取未来或伪造已知阈值 |
| T07 | k=p 完全替换错误 | T08 | 方向比例分母篡改 |
| T09 | 零振幅 CLV 静默填0.5 | T10 | 多空价格极值或锚点镜像错误 |
| T11 | Kendall 平价或掩码错误 | T12 | 分位使用未来分布 |
| T13 | 读取当日未完成日线 | T14 | 夜盘误归自然日 |
| T15 | 跨段价格拼接 | T16 | 日线提前确认或提前透露换约 |
| T17 | 四时钟逆序及延迟确认夹具提前可见 | T18 | 同棒伪排序或未来确认回写历史 |
| T19 | 非法复合形态入原子表或未确认事件进入 as-of | T20 | 多事件导致棒级样本扩行 |
| T21 | v2 覆写 v1 | T22 | 版本未锁或缺值自动回退 |
| T23 | 改预算、效应或适用层 | T24 | 量仓或其他周期数据混入 |
| T25 | 夹带真实 Y 或放开 GPU | T26 | summary 新增或删除键 |
| T27 | JSON 重复键、布尔冒充整数 | T28 | 改正文且完整重签 |
| T29 | ZIP 偷塞私有文件 | T30 | 时钟元数据进入预测矩阵 |
| T31 | 硬编码特定均线角色 | T32 | 禁用固定层级后丢量或暗启 S 门 |
| T33 | 删除合法未知拓扑或将初始状态当真实变化 | T34 | 通过策略掩码或 P2 顺序字段泄漏 |
| T35 | 视图无法独立加载、暗启 V6/V7 或投喂未登记列 | — | 含多个变种的用例须逐变种报告 |

## 11　脚本先行与一次独立审计

1. 主施工方先以确定性脚本完成 X01–X21、私有独立复算、公开验证、35项对抗、代码预算和预交付白名单自检。实际审计回执在本阶段标 `PENDING`，不用占位 PASS。只在预审模式豁免尚未生成的独立审计封套，不豁免任何已实现的数学或安全门。
2. 预审全绿后冻结被审源码、契约、证据及五表。仅拉起 **1 名全新无历史上下文、限流、不得再委派的本地独立审计 Agent**。只读本卡目录，唯一可写项为 `private_local/REDTEAM_PRIOR_SEAL.json`、`INDEPENDENT_REVIEW_LOCAL.md` 和本卡私有隔离抽查副本。先封存指纹，再抽检。报告≤80行。
3. 独立 Agent 核验五表摘要、行数、主键、公式抽查、日线跨段、事件时钟及基数、注册版本及权限，再做 **1次** 完整重签语义攻击抽查。该 Agent 不读取上游目录，不冒认完成上游全量复算。重型外部攻击和双洁净室由 Cloud L3 执行。
4. 预审失败不启动 Agent。审计失败保留失败封条和回执，停止签收并上报，不擅自追加代理。缺少独立调度能力时如实标 `AUDIT_HOLD`。禁多路 Swarm。
5. 通过后只更新审计报告、交付回执和打包封套，核对被审内容与先验封条零漂移。最终模式要求真实审计 PASS，复验三种模式和 X16。避开清单自引用，ZIP 不包含自身，外部 `DELIVERY.json` 绑定最终 ZIP 摘要。不得对封存文件反向改写来凑通过。

## 12　最终提交、停止条件与回执

### 12.1 最终检查

仅在父提交、访问权限、数学门、全量复算、轻量门、对抗与独立审计全部合格时，显式暂存本卡白名单公开件。仓库脚本只检查暂存内容，故须在暂存后运行，并额外校验本卡精确清单。以下从项目根执行，`TMPDIR` 指向已建好的本卡私有临时目录。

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
python3 -B scripts/check_d121_public_whitelist.py
python3 -B research_audit/audit.py check
git diff --check
git diff --cached --check
git diff --cached --name-only --no-renames
git status --short
```

- 严格核对暂存区非空，集合等于本卡预期 Git 公开件，路径全部落在 `WORK_DIRECTORY`。ZIP 逐成员核对独立允许集合，拒绝路径穿越、重复、符号链接、私有格式、宿主路径、私有台账或任何行情。ZIP 仅含获准公开件，不得包含归档施工令或私有先验封条。
- 账本 `347` 行、`247,712` 字节及 §2 原 SHA-256，审计索引34条零漂移，保护路径与原工作区状态一致。禁止 `git add .`、`git add -A`、`git reset --hard`、`git clean`、强推和顺带提交其他文件。
- 全绿后只提交一次本单公开交付，提交标题建议 `D13-FSM-EXT-BLIND-01 V1.1: five PRE20 extensions and discovery interface V2`。检查父 SHA、实际净差异及旧件不变，再正常推送 `origin codex/stop-r2p1-closure-archive`，只读复核远端 HEAD。远端漂移或推送失败时保留本地结果，准确报告，不变基、不覆盖远端。
- 发现越权、上游漂移、主键变化、精度或因果失败、接口污染、资源或审计失败时，立即阻断受影响阶段，保留最小失败证据，禁止伪造通过、降级抽样、自动重签新研究或带病推送。记录 `SOURCE_HOLD / ENGINEERING_HOLD / OVERENGINEERING_HOLD / AUDIT_HOLD / DELIVERY_HOLD` 及具体门号、原因、已完成范围。

### 12.2 向 ZPJ 和 Cloud L3 回报

报告实际结果，不预填通过。至少含以下内容。

- `PARENT_COMMIT / NEW_HEAD / REMOTE_HEAD / COMMITTED_FILE_COUNT / OUTSIDE_CARD_CHANGES / PRIVATE_TRACKED_COUNT`，公开清单、交付及 ZIP 的 SHA-256。
- 16张上游表和成本表漂移数，五张新增表行列数及规范化摘要，四张 K 集合、事件映射和日线隔离结果。
- `X01..X21` 逐门状态、X17–X21 总秒数、35项对抗与变种、最大误差、离散差异、两项 NB 回归结果、代码量、独立审计次数与先验封存状态。
- 主账本和审计索引、白名单退出码、保护路径、实际访问及资源消耗。分开已验证、未验证、自然限制与失败事项。

### 12.3 封板线

本地通过最多记录 `EXT_ENGINEERING_VERDICT=LOCAL_VERIFIED_PASS`、`FOUNDATION_PHASE_1=PENDING_CLOUD_L3`。不得在施工提交中预写云端通过。

Cloud L3 与本地双审通过且无阻塞项后，方可将以下状态写入后续获准治理回执。旧表和原裁决永久保留。

```text
CORE_V1                       FROZEN
EXT_V1                        FROZEN
DISCOVERY_INTERFACE_V2        FROZEN
FOUNDATION_PHASE_1            COMPLETE
NEXT_RESEARCH_PRIORITY        D13-L-LIFECYCLE-PRE20-01
NEXT_EXECUTION_AUTHORIZATION  NOT_ISSUED
STEP_3B                       DEFERRED
G2_FORMAL_PROMOTION           NOT_AUTHORIZED
W23_P2                        BLOCKED
```

第一阶段封板后停止连续追加通用地基卡。只有具体研究所必需且无法由冻结信息因果重建的变量，或已定位的因果工程缺陷，才另议独立外挂。下一主线优先研究自然行情的启动前、推进、回调与恢复、衰竭、启动失败及相似反例。完整历史过程涉及开发域结果使用，必须另行授权。本单不签发 L、H20、GPU Stage 0 或新外折票。

### 12.4 跨周期扩展决策门（治理条款，不扩大本卡施工）

**状态与权限。** ZPJ 授权合稿及登记决策门。Q1–Q6 仍为 `PENDING_GEMINI`，具体提案单列于同目录 L 预注册草案的裁决表。下文引用问题编号，待 Gemini 逐项书面裁决后由 Codex 同步回填两份契约，核对本节全文一致。缺裁决不得启动依赖该参数的阶段，禁止默认接受。EXT 五表工程可由 ZPJ 单独下发。

1. **状态上限。** EXT 双审通过前仅允许 `CURRENT_30M_ONLY`。EXT 双审及日线原型验收均通过后最多为 `DAILY_PROTOTYPE_ONLY`。30m 内 MA3→MA600 与同段日线原型均不足以证明完整跨周期自学习。
2. **第一次决策。** EXT 双审封板后，Codex 须提交 `MT0_READINESS_AUDIT` 计划及经另行授权取得的只读盘点结果，或提交 `DEFER_WITH_NUMERIC_BLOCKER`。逐项写明阻断指标、当前值、解除阈值和负责人。缺授权可登记已获授权数与所需授权数，不得虚构数据覆盖率或仅写以后再做。
3. **第二次决策。** L 第一批预注册发现完成或累计消耗达到 Q2 裁决阈值，任一先发生即暂停新候选，由 Gemini 裁决 `BUILD_MT1 / DEFER_ONCE / REJECT_WITH_EVIDENCE`。Phase 1 仅可延期一次，须登记复审点和责任人。拒绝须提供可复算证据证明物理数据不可得，或增量低于预注册 MDE。仅未显著不足以证明后者。建设决定仍须另签。
4. **预算兜底。** 达到 Q3 裁决阈值且无同一候选同时通过盲态支持度与 P2 无序对照初步门时，先冻结剩余预算，诊断 30m 粒度是否构成瓶颈并完成跨周期裁决，再决定是否继续。既往延期不得绕过此门。逐候选检查，批次不得跨门超支。
5. **共享预算。** 全周期、周期组合与决策时钟合计 `M_disc ≤ 2,000`，每批合计 `K_formal ≤ 10`，沿用 BH-FDR `q ≤ 0.05` 及更严父约。每次测试周期集合、时滞桶集合或决策时钟均逐项记账，记录唯一试次、三个配置维度和消耗，失败保留。按周期集合分账加总须与总账一致，禁止分周期复制额度。
6. **第一波范围。** 只按 Q1 最终裁决的清单及建设顺序立项。30m 为现有基线，周期不预设角色。量、持仓量及逐笔 tick 均排除。后置周期须经 MT2 证明增量并由 Gemini 另裁。
7. **分期授权。** MT0 只读盘点 → MT1 物理快照 → MT2 CPU 事件接力与消融 → MT3 GPU 联合学习。逐级另签，MT1 须按 Q5 独立验收。MT1 未双审通过或 MT2 消融未完成时 `gpu_hours = 0`。过门后仍须 Q6 裁决和 ZPJ 明示授权，禁止自动续跑。
8. **因果对齐。** 每周期每棒必备 `bar_start_ts / close_ts / available_at / segment_id / gap_break / valid_mask`，满足 `available_at >= close_ts`。仅可使用 `available_at <= decision_ts` 的已收盘棒与已可用事件。禁止未收盘高周期棒进入特征或事件。日线和 240m 不跨合约拼接，缺口后重置锚点及轮次。
9. **增量认定。** 同一预注册决策域并报 30m-only、高周期-only、低周期-only、完整组合、P2 无序对照、高周期背景打乱对照、时间平移安慰剂。按独立波次或预注册事件簇推断，禁止按多周期棒数重复计样。最佳单周期选择须在评价前锁定。Q4 仅管跨周期发现，不能降低正式晋级门或替代功效校准。
10. **封板例外。** 决策门不计为连续追加通用地基卡。MT0、MT1 均需独立立项及 Gemini 裁决。MT1 另须满足触发条件和独立验收要求。本节不授权读取新数据或开始建设。

**L 预注册与回执。** 本节全文必须同步进入 `D13-L-LIFECYCLE-PRE20-01` 预注册契约。每批及每一决策点保留以下账本字段。缺任一字段视为未完成记账。未适用项显式标明原因，阻断时数值不得为空。

```text
cross_tf_state
m_disc_consumed_total
m_disc_consumed_by_timeframe_set
k_formal_consumed_total
mt_decision
mt_decision_evidence_numbers
blocker_metric
blocker_current_value
blocker_release_threshold
next_owner
```

**裁决链。** Antigravity 施工回执 → Muse 独立复核与补充建议 → Codex/Astra 审议 → Gemini 最终裁决 → Antigravity。ZPJ 保留否决权。支出、账户操作及数据解锁须 ZPJ 明示批准。

**本地代理收尾。** Antigravity 完工后提交回执并停在本卡边界，等待独立复核和最终裁决，未经另行签发不得启动下一卡。

**施工令结束。**
