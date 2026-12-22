# D13-FSM-EXT-BLIND-01 (V1.1) — 公共地基 Phase 1 扩展五表、解耦接口 V2 与工程验收报告

## 0. 裁决与治理锁定
- **工程裁决**：`LOCAL_VERIFIED_PASS` ｜ `FOUNDATION_PHASE_1 = PENDING_CLOUD_L3` ｜ `CORE_V1 = FROZEN` ｜ `L_DISCOVERY = NOT_ISSUED`
- **分支与父提交**：`codex/stop-r2p1-closure-archive` @ `fe436f6d64bb4cd817c84c5d089afaa5862a76fe`
- **协议指纹**：本卡 `829b2b7df54608ac7b6863c826964b4da92671638e1db41e25b0f95cd48b9c47` ｜ 上游 CORE `09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d` ｜ 上游 Inventory `7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842`
- **红线配额**：`new_physical_tables = 5` ｜ `new_real_y = 0` ｜ `new_scientific_tickets = 0` ｜ `gpu_hours = 0` ｜ `max_close_ts = 1577804400 < 1577836800` ｜ `step_3b = DEFERRED` ｜ `g2_formal_promotion = NOT_AUTHORIZED` ｜ `w23_p2 = BLOCKED` ｜ `next = NONE`

## 1. 上游指纹与 5 张新增外挂表守恒
- 上游 16 张 Parquet（含 `static_cost_table_d10.json` 指纹 `8eaaef22cafc8dcb7e139ed67245c395a96698f4b679d94ed9896c18036576bc`）100% 物理核验一致，严格列投影读取；`opportunity_index.parquet` 仅做指纹核验，严禁作为实时学习输入。
- 全棒母池 `U_ALL_BARS_PRE20` 守恒：`ALL = 91024`（`MATURE_8 = 90812`，`SHORT_HISTORY = 212`，`NOT_LISTED_PRE20 = 0`）。

| 外挂表 | 行数 | 列数 | 主键 | 重复主键 |
|---|---:|---:|---|---:|
| `fluid_micro_derived_v1` | 91024 | 66 | `symbol,contract_id,bar_idx_in_segment` | 0 |
| `htf_daily_alignment_v1` | 91024 | 43 | `symbol,contract_id,bar_idx_in_segment` | 0 |
| `ma_deduction_projection_v1` | 91024 | 148 | `symbol,contract_id,bar_idx_in_segment` | 0 |
| `price_path_extended_v1` | 91024 | 38 | `symbol,contract_id,bar_idx_in_segment` | 0 |
| `unified_event_stream_ext_v1` | 402834 | 25 | `event_uid` | 0 |

## 2. 五大模块核心对账与数学恒等式
- **表 1 扣抵投影**：`33` 槽位 + `30` 相邻对投影，`MA3×k5` 全部为 `UNKNOWN_K_GT_P`（`91024` 棒），高斯参考坐标物化列 `= 0`（按需算子）；对照参考预言机最大误差 `3.730e-14`，R28 尺度换算 `O_CORE = a * O_raw` 最大误差 `1.776e-15`。
- **表 2 微结构与 R20 成本**：价格距离顺序违例 `= 0`，极值差恒等式最大误差 `6.217e-15`，跳空+实体恒等式最大误差 `1.776e-15`，实体+影线和恒等式最大误差 `2.220e-16`，零振幅棒 `UNKNOWN_ZERO_RANGE = 233`；R20 合法对账 `90908` 棒（`tick` 差分最大误差 `3.553e-15`）；会话时钟 `PARTIAL_SESSION_START = 579`，永久限定 `V8_AUDIT_ONLY`。
- **表 3 长窗纯价格路径**：零 MA 依赖；先回算旧 6 档 `42` 项输出覆盖 `91024` 棒（最大误差 `0.000e+00`，离散差 `0`，空掩码差 `0`），再对新 4 档 `28` 项独立复算（最大误差 `0.000e+00`）。
- **表 4 已收盘日线对齐与 R21 守恒**：总交易日 `6568`（单段日夜 `6290`，单段仅日 `183`，两段日夜分 `58`，两段夜盘分 `37`），跨主力段 `95` 日全部隔离为 `UNKNOWN_ROLLOVER_DAY`、跨段拼接 `= 0`；同日泄漏 `= 0`，时钟违例 `= 0`，`daily_ma60` 归类 `STRUCTURAL_WARMUP_LIMIT`（就绪误报 UNKNOWN `= 0`）。
- **表 5 统一事件流与 L03 边界**：上游 `239498/239498` 条事件无损追溯（零丢失、零重复），`WEAKEN_START` 区分 `INITIAL_OBSERVATION = 73` 与 `OBSERVED_TRANSITION = 41`；新增 `EXT_V1` 事件 `163336` 条，总事件 `402834` 条；物化 `ACCELERATION_SIGN_CHANGE = 0`（L03 保持纯按需 `streak >= n+2`）；四时钟违例 `= 0`，同棒多事件 `70136` 棒统一标 `SAME_BAR_ORDER = UNRESOLVED`。

## 3. X01–X21 工程与解耦验收及代码预算
- **X01–X21 门通过率**：**`21/21`**（`EXT_ENGINEERING_PASS`）。
- **X17–X21 轻量解耦**：最大合成路径 `40 <= 100` 棒，五门总耗时 `0.0005s <= 60.0s`，零全量重算、零模型训练；三通道 7 组合全通，V0..V8 共登记 `584` 项字段。
- **代码预算**：全卡 Python 物理行 `8425 <= 11842`，注册表与路由生产代码占比 `0.1894 <= 0.25`，`overengineering_hold = False`。

## 4. 契约与证据索引
- 7 份契约：`contract/FOUNDATION_REGISTRY.json`、`contract/UPSTREAM_BINDING.json`、`contract/EXT_TABLE_SCHEMAS.json`、`contract/CLOCK_AND_ALIGNMENT.json`、`contract/PARAMETER_REGISTRY.json`、`contract/DISCOVERY_BUDGET_AND_MDE_CONTRACT.json`、`contract/DISCOVERY_INTERFACE_V2.json`
- 19 份公开证据：`evidence/*.json`（含 `summary.json`、`x01_x21_acceptance.json`、`hypothesis_decoupling.json`、`code_budget.json`、`anti_collapse.json` 等）
