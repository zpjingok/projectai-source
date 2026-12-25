# D13-FSM-INVENTORY-01（V1.1）— 全仓状态机资产盘点、公共地基契约冻结与 PRE20 物理隔离审计报告

## 1. 最终裁决与治理边界

- **盘点裁决**：`INVENTORY_VERIFIED_PASS`
- **公共核心契约裁决**：`CORE_SPEC_READY`（`protocol_hash = 7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842`）
- **PRE20 隔离裁决**：`PRE20_SNAPSHOT_REQUIRED`
- **H20 接口裁决**：`H20_ADAPTER_REQUIRED`（`CURRENT_DIRECT_ROUTE = NOT_APPROVED`，`SOURCE_PREFIX_ADAPTER = REQUIRED`）
- **下一单交付模式评估（`D13-FSM-CORE-S-BLIND-01`）**：`CORE_SINGLE_CARD_CONDITIONAL`
- **数据与试次锁**：`MARKET_DATA_ROWS_READ = 0`，`DATA_PAGE_BYTES_READ = 0`，`MANUAL_SAMPLE_PAYLOADS_OPENED = 0`，`TRIAGE_FILES_OPENED = 0`，`NEW_REAL_Y = 0`，`NEW_SCIENTIFIC_TICKETS = 0`，`SUBAGENT_COUNT = 0`。
- **前置基线守恒**：分支 `codex/stop-r2p1-closure-archive`，工单基准提交 `dcfb40c4ccc95c4e2566e515fc88ec56e7018ea0`，修订父提交 `3d8d9a112856a7b080bf90f54529247956174189`（V1.0），主账本 `347` 行（`705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429`），审计索引 `34` 条（负面 `22` 条），受保护 `triage_*` 文件零触碰。
- **V1.0 → V1.1 资产级全盘修补说明**：V1.0 仅将 `69` 项重点代表资产入表且硬编码 `unresolved_asset_count = 0`，遗漏了 `quant_lib/{regimes,entries,exits,strategies}/` 下 `107` 份非测试实现文件（其中 `regimes/` 遗漏 `49` 份、跨 `17` 个子目录）。V1.1 已补齐全部 **`107` 份**实现文件进入 32 字段单资产台账（总计 **`176` 项**，核心策略域非测试实现 **`151/151` = 100%** 全覆盖：`regimes` `75/75`、`entries` `32/32`、`exits` `18/18`、`strategies` `24/24`、`diagnostics` `2/2`），新增覆盖全部 `1099` 份纳审文件的 `evidence/file_to_asset_map.json` 并在 `verify.py` 增设强制资产级守恒硬门与 3 项新增防篡改向量（总计 `30/30`）；复核确认新增 107 项实现全部可分解落入已冻结 7 项 `CORE.*` 契约，16 份 `contract/` 零修改，`protocol_hash` 保持不变。

## 2. 全仓静态源码覆盖与文件/资产双层守恒（§4.2）

| 统计项 | 数值 | 说明 |
|---|---:|---|
| Git 跟踪总文件数 (`tracked_source_file_count`) | 14233 | 直接解析 `.git/index`（零 `subprocess`） |
| 纳审静态源码与契约文件数 (`eligible_source_file_count`) | 1099 | 覆盖全部 §4.1 资产域 |
| 排除文件数 (`excluded_file_count`) | 13134 | 100% 附明确排除理由（见 `evidence/source_inventory.json`） |
| 文件守恒校核 (`eligible + excluded == tracked`) | 14233 | 精确守恒：`True` |
| 成功解析文件数 (`parsed_file_count`) | 1094 | AST 解析 Python + JSON + Markdown |
| 解析错误文件数 (`parse_error_count`) | 5 | 均为历史遗留 Python 3.11/3.12 语法脚本（4 份 `quant_lib/backtests/` + 1 份 `phase3_atlas/feature_extension_f_audit.py`），0 份位于核心/状态机/上游 D1.3 资产 |
| 纳审文件到资产全映射 (`file_to_asset_map_count`) | 1099 | 100% 覆盖全部 `1099` 份纳审文件（`evidence/file_to_asset_map.json`） |
| 核心策略域非测试实现全覆盖 (`mandatory_impl_audited_count`) | 151/151 | `regimes` `75/75`、`entries` `32/32`、`exits` `18/18`、`strategies` `24/24`、`diagnostics` `2/2` |
| 深度单资产审计数 (`reviewed_asset_count`) | 176 | 全部 32 字段齐全，176/176 精确 AST 起止行号，动态实算未决数 `unresolved_asset_count = 0` |
| 历史注册状态机 (`legacy_registered_fsms`) | 12 | `LEGACY.FSM_01 .. LEGACY.FSM_12` 与新 `CORE.*` 物理隔离 |
| 重复语义组 (`duplicate_semantic_group_count`) | 10 | 详见 `evidence/duplicate_semantics.json` |

## 3. 既有资产复用分类与能力缺口（任务 1–5）

| 分类等级 (`reuse_class`) | 资产数 | 处置策略 |
|---|---:|---|
| `REUSE_AS_IS` | 12 | 精确整数基础、会话聚合、时间块、ME 引擎、Wilson 门禁与历史基准原样冻结复用 |
| `WRAP_INTERFACE` | 87 | 数学原语有效，统一至 `ATR60_raw` / 11 线 / 10 相邻对 / 剥离策略过滤门后接入 |
| `REFACTOR_CAUSAL` | 13 | 存在未来前视或深度策略分支耦合（如 `sample_loader.py`、`seed_fast_query.py`、`seq_arc_cascade_v2`、`ma_cascade_v3`、`window_queue_pinch_v2`），须另版因果重构 |
| `DEPRECATE` | 64 | 旧 UI 样本入口 `sample_intake.py`、冗余旧版与高耦合策略脚本明确停用 |

审查状态分布：`STATIC_REVIEWED = 175`，`DYNAMIC_VALIDATION_REQUIRED = 1`（仅 `LEGACY.BASE30.D10_LOADER` 需在下一单 Stage A 动态核验 `<2020` 行数对账）；依赖图 `176` 节点、`332` 有向边，`is_acyclic_dag = True`。

### 3.1 四项重点历史资产专项拆解（§5.3）
1. **`window_queue_pinch_v2` (`LEGACY.FSM_05`)**：保留纯几何窗口滚出分解与因果待退窗队列原语进入 `CORE.MA_CONTRIBUTION`；剔除旧策略否决阈值（`theta_pk=0.85`、`ret_ratio<=0.55/0.65`、`Q_pre<=0.15`）、处女浪 0 豁免及 `q_pre=99.0` 哨兵。
2. **`seq_arc_cascade_v2` / `ma_cascade_v3` / `scurve_evolved_v2`**：取消单一传导顺序假设，在 `CORE.TEMPORAL_EVENTS` 中平权登记全部 7 种传导拓扑（快线领先逐层传导、中层圆弧向外传导、大圆弧嵌套小圆弧、多层同棒恢复、中层 `NEVER_WEAK` 下快线独立走 S、顺序颠倒、恢复后失效多次往返）。
3. **`POOL30` L2 与 `ME`**：冻结保留 `T01..T08`、`L4_COMMON_AGE4` 与 `me_pullback_quiet_l2_v1` 作为历史基准；定位 `l2_features.py#L198-L209` 中 `T03` 在核心层从未转弱时返回 `0.0` 的退化缺陷，由 `CORE.TEMPORAL_EVENTS` 五态彻底修复。
4. **历史 84D 轨迹与 12 状态机**：核明 `wide_context_features.py` 沿用旧 `MA250`（缺 `MA300/600`）、部分窗口平均预热与 `ATR14` 口径；`LEGACY.FSM_01..12` 保持只读注册，严禁复用于新公共模块。

### 3.2 历史 12 状态机只读注册表 (`LEGACY.FSM_01 .. LEGACY.FSM_12`)

| 历史编号 | 注册键名 | `CORE4` | 复用分类 | 目标归属 |
|---|---|---:|---|---|
| `LEGACY.FSM_01` | `trend_youth_vigor` | `True` | `WRAP_INTERFACE` | `CORE.FAN_STRUCTURE` |
| `LEGACY.FSM_02` | `seq_arc_cascade_v2` | `True` | `REFACTOR_CAUSAL` | `CORE.TEMPORAL_EVENTS` |
| `LEGACY.FSM_03` | `ma2035_orbit_v2` | `False` | `WRAP_INTERFACE` | `CORE.FAN_STRUCTURE` |
| `LEGACY.FSM_04` | `macro_trend_bg` | `False` | `WRAP_INTERFACE` | `CORE.FAN_STRUCTURE` |
| `LEGACY.FSM_05` | `window_queue_pinch_v2` | `True` | `WRAP_INTERFACE` | `CORE.MA_CONTRIBUTION` |
| `LEGACY.FSM_06` | `ma_puff_shrink` | `False` | `WRAP_INTERFACE` | `CORE.MA_RELATION` |
| `LEGACY.FSM_07` | `single_ma_s` | `False` | `WRAP_INTERFACE` | `CORE.TEMPORAL_EVENTS` |
| `LEGACY.FSM_08` | `kline_good_k` | `False` | `WRAP_INTERFACE` | `CORE.PRICE_PATH_MINIMAL` |
| `LEGACY.FSM_09` | `box_ma_comp` | `True` | `WRAP_INTERFACE` | `CORE.FAN_STRUCTURE` |
| `LEGACY.FSM_10` | `climax_orbit_v2` | `False` | `WRAP_INTERFACE` | `OUT_OF_CORE_REGIME_CONSUMER` |
| `LEGACY.FSM_11` | `turtle_soup_v4` | `False` | `WRAP_INTERFACE` | `OUT_OF_CORE_REGIME_CONSUMER` |
| `LEGACY.FSM_12` | `slow_ma_spine` | `False` | `WRAP_INTERFACE` | `CORE.MA_KINEMATICS` |

## 4. P0 公共核心与薄封装契约冻结（任务 6）

| 模块编号 | 层级 | 核心自由参数数 | 契约文档 | 核心数学锁 |
|---|---|---:|---|---|
| `CORE.MA_KINEMATICS` | `P0_MINIMAL_CORE` | 2 | `contract/MA_KINEMATICS.md` | Exact-int 11-MA dual-scaled velocity/acceleration on ATR60_raw + R15-B 9-cell integer sign state + Layer-C velocity zero-cross events. |
| `CORE.MA_CONTRIBUTION` | `P0_MINIMAL_CORE` | 3 | `contract/MA_CONTRIBUTION.md` | Exact 1-bar & k-bar telescoping active vs window-rolloff contribution on shared A_t + R14 directed running-trough anchor + R15-A 7-state classification. |
| `CORE.MA_RELATION` | `P0_MINIMAL_CORE` | 2 | `contract/MA_RELATION.md` | 10 authorized adjacent MA pairs gap/opening velocity + R16 exact integer G_int cross/touch states distinguishing CROSS_TO_* vs TOUCH_RETURN_*. |
| `CORE.TEMPORAL_EVENTS` | `P0_MINIMAL_CORE` | 2 | `contract/TEMPORAL_EVENTS.md` | Per-MA 5-state objective lifecycle (NEVER_WEAK..UNKNOWN) + append-only round-trip causal event log enforcing event_time <= observed_at <= confirmed_at <= available_at. |
| `CORE.PRICE_PATH_MINIMAL` | `P0_MINIMAL_CORE` | 2 | `contract/PRICE_PATH_MINIMAL.md` | Zero-MA pure-OHLC/TR/ATR multi-horizon displacement, path efficiency, MAE, drawdown/recovery, and impulse/retracement durations for P1 control. |
| `CORE.FAN_STRUCTURE` | `THIN_WRAPPER` | 1 | `contract/FAN_ME_INTERFACE.md` | Read-only non-gating 5-layer (L0..L4) aggregator over already published member kinematics/relations with zero slow-MA admission gates. |
| `CORE.MARKET_ACTIVITY` | `THIN_WRAPPER` | 5 | `contract/FAN_ME_INTERFACE.md` | Thin wrapper over BASE30 ME state & POOL30 me_pullback_quiet_l2_v1 preserving full UNKNOWN_* semantics and isolating ATR_safe from ATR60_raw. |

- **三层解耦 Schema**：`CORE_INPUT_SCHEMA.json`（含 `release_seq = UNKNOWN` 与禁用列锁）、`CONTINUOUS_SCHEMA.json`（披露 11 列单棒主动项真实线性自由度 `true_linear_degrees_of_freedom = 1`）、`DISCRETE_STATE_SCHEMA.json`（R15-B 9 格、R15-A 7 态、R14 锚点态、R16 7 态、五态生命周期与 8 类 `UNKNOWN_*`）、`TEMPORAL_EVENT_SCHEMA.json`（`event_time <= observed_at <= confirmed_at <= available_at` 只追加事件流）。
- **R14–R16 确定性边界反例与 4 项代数恒等式**：`22/22` 全部通过（含 18 项 R14–R16 专项与 4 项代数恒等式，容差 `1e-12`，离散 0 差异）。
- **因果风险分类台账 (`causal_risk_register.json`)**：共 `14` 项，严格区分未来前视（`6` 项）、策略阈值耦合（`5` 项）与预热/边界近似（`3` 项）。

## 5. H20 源端前缀安全审计（任务 7）

- **裁决**：`CURRENT_DIRECT_ROUTE = NOT_APPROVED`，`SOURCE_PREFIX_ADAPTER = REQUIRED`，`H20_INTERFACE_VERDICT = H20_ADAPTER_REQUIRED`。
- **已确证代码风险**：共 `12` 项（`CRITICAL = 5`，`HIGH = 6`，`MEDIUM = 1`），包含 `idx_h + 200` 未来切片、`align_anchor_t_star / audit_sample_anchor` 的 `+2` 棒前视、先读后剥结果列、硬编码 `2020-2026` 与指数合约加载、`5%` 跳价拼接、近似 `close_ts`、`MA250` 错配与旧 UI `exit_candles` 直读。详见 `contract/H20_ADAPTER_REQUIREMENTS.md` 与 `evidence/h20_prefix_safety.json`。

## 6. R17 Parquet 页脚元数据审计与 PRE20 快照契约（任务 8）

- **物理字节围栏 (`FooterOnlySeekableReader`)**：6/6 数据页越界探针全部触发 `DATA_PAGE_ACCESS_FORBIDDEN` 阻断；累计核查 `341` 份 Parquet（`BASE30` `10/10` + 原始合约 `331/331`），`market_data_rows_read = 0`，`total_data_page_bytes_read = 0`，物理跳过 `334231537` 字节数据页。
- **`BASE30` 10 张私有表**：10/10 均仅含 `1` 个 Row-Group，全部横跨 `2016-01-04 .. 2023-12-29`（`row_groups_straddling_2020 = 10`，`tables_isolatable_by_row_group_pruning_alone = 0`）。发现 `expected_slots.parquet` 存在 `1,842` 个 `open_ts/close_ts` 空值而 `calendar_date` 无空值，故快照裁切必须按 `calendar_date < "2020-01-01"`；`contract_segments.parquet` 须夹紧 `dom_end_date <= "2019-12-31"`。
- **331 份原始合约 Parquet**：331/331 均仅含 `1` 个 Row-Group（全部 `TRUE_UTC_NANOSECONDS_INT64`），其中 `94` 份严格 `<2020`、**`19` 份跨 `2020-01-01`**、`218` 份严格 `>=2020`（`13` 份延伸至 `>=2024`）。发现郑商所 10 年重号隐患 `CZCE.OI701`（单 Row-Group 横跨 `2016..2026`），Stage A 必须执行硬 UTC 截断 `< 1577808000 * 10^9`。D10 覆盖提示：`DCE.lh` `<2020` 为 `0` 文件，`CZCE.SA` 仅 `1` 个 2019-12 跨界文件（`CZCE.SA005`），其余 8 品种具备多年期 `<2020` 覆盖。

## 7. 下一单 `D13-FSM-CORE-S-BLIND-01` 可行性评估（任务 9）

- **交付模式结论**：`CORE_SINGLE_CARD_CONDITIONAL`（一卡优先三段门禁：Stage A `PRE20_SNAPSHOT` 封条 → Stage B 7 模块 + `E01..E09` 工程验收 → Stage C `<2020` D10 × 30m 11 线 S 盲态动力学盘点）。
- **四项强制前置条件**：① Stage A 零改 `BASE30` 物理隔离快照与运行时防火墙；② 零 H20 样本载荷暴露；③ 零真实 Y、零科学票（`STEP_3B = DEFERRED`，`G2 = NOT_AUTHORIZED`）；④ 若 Stage A+B 任一工程门失败或超配额，Stage C 自动拆出另单，绝不放松验收门禁。

## 8. Key Metrics Verification Block (Deterministic Cross-Check Anchor)

```text
WORK_ORDER = D13-FSM-INVENTORY-01
VERSION = V1.1
PROTOCOL_HASH = 7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842
INVENTORY_VERDICT = INVENTORY_VERIFIED_PASS
CORE_SPEC_VERDICT = CORE_SPEC_READY
PRE20_ISOLATION_VERDICT = PRE20_SNAPSHOT_REQUIRED
H20_INTERFACE_VERDICT = H20_ADAPTER_REQUIRED
CORE_DELIVERY_MODE = CORE_SINGLE_CARD_CONDITIONAL
TRACKED_SOURCE_FILE_COUNT = 14233
ELIGIBLE_SOURCE_FILE_COUNT = 1099
PARSED_FILE_COUNT = 1094
EXCLUDED_FILE_COUNT = 13134
PARSE_ERROR_COUNT = 5
FILE_TO_ASSET_MAP_COUNT = 1099
MANDATORY_IMPL_AUDITED = 151/151
REVIEWED_ASSET_COUNT = 176
UNRESOLVED_ASSET_COUNT = 0
DUPLICATE_SEMANTIC_GROUP_COUNT = 10
LEGACY_REGISTERED_FSMS = 12
CORE_MODULE_COUNT = 7
CONTRACT_FILE_COUNT = 16
AUTHORIZED_ADJACENT_PAIR_COUNT = 10
SINGLE_BAR_ACTIVE_INCREMENT_TRUE_DOF = 1
CAUSAL_RISK_COUNT = 14
H20_RISK_COUNT = 12
R14_R17_CHECKS = 22/22
BASE30_TABLES_FOOTER_CHECKED = 10/10
BASE30_TABLES_STRADDLING_2020 = 10
RAW_INPUT_FILES_FOOTER_CHECKED = 331/331
RAW_INPUT_FILES_STRADDLING_2020 = 19
MARKET_DATA_ROWS_READ = 0
DATA_PAGE_BYTES_READ = 0
MANUAL_SAMPLE_PAYLOADS_OPENED = 0
TRIAGE_FILES_OPENED = 0
SUBAGENT_COUNT = 0
NEW_REAL_Y = 0
NEW_SCIENTIFIC_TICKETS = 0
MAIN_LEDGER_LINES = 347
MAIN_LEDGER_SHA256 = 705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429
RESEARCH_AUDIT_RECORDS = 34
RESEARCH_AUDIT_NEGATIVE_RECORDS = 22
```
