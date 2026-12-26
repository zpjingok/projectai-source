# D13-FSM-CORE-S-BLIND-01 (V1.0) — 公共运动学地基、11 线 S 盲态普查与 L / GPU 无损发现接口报告

## 0. 核心裁决与治理红线
- **总裁决**：`CORE_S_BLIND_VERIFIED_PASS`（交付模式：`CORE_SINGLE_CARD_CONDITIONAL`，分支：`codex/stop-r2p1-closure-archive`，父提交：`ed665c2bdbdbec55dc1145a2018eefcbf9a14971`）
- **四项分项裁决**：Stage A `PRE20_SNAPSHOT_VERIFIED_PASS` ｜ Stage B `CORE_ENGINEERING_PASS` ｜ Stage C `S_BLIND_CENSUS_VERIFIED_PASS` ｜ 接口冻结 `DISCOVERY_INTERFACE_FROZEN_PASS`
- **上游契约哈希**：`inventory_protocol_hash = 7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842` ｜ 本卡 `card_protocol_hash = 09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d`
- **硬红线锁**：`new_real_y = 0` ｜ `new_scientific_tickets = 0` ｜ `gpu_hours = 0` ｜ `max_close_ts = 1577804400 < 1577836800` ｜ `step_3b = DEFERRED` ｜ `g2_formal_promotion = NOT_AUTHORIZED` ｜ `next = NONE`

## 1. Stage A：受控 `PRE20` 物理快照与零污染隔离
- 仅只读打开 `BASE30` 授权 9 表（`maturity_index.parquet`、`POOL30/private_local/`、`market-data/`、`H20`、受保护 `triage_*` 均由 `RuntimeInputFirewall` 物理阻断，哨兵探针 `7/7` 通过），`BASE30` 落盘前后 SHA-256 100% 守恒。
- 截点严格锁死上海墙钟 `close_ts < 1577836800`（`2020-01-01 00:00:00` exclusive），写入 `>= 2020` 行数 = `0`。
- 活跃决策棒 `decision_base = 91024`（与 BASE30 公开数 `91024` 差值 `0`）；`observed_bars = 173439`（含同约因果预热 `82415` 棒，`POST_MAIN = 0`）；`expected_slots = 91265`（完整保留 `<2020` 合法空时间戳休市槽 `241` 个）。
- `<2020` 合约段共 `106` 段，其中 `9` 个跨 2020 段已夹紧 `dom_end_date = 2019-12-31` 并剥离全部后段尾泄漏列；`CZCE.OI701` 保留 `1416` 棒，十年重号泄漏 `0`。

| D10 品种分组 | 品种 | `<2020` 活跃决策棒 | 说明 |
|---|---|---:|---|
| `MATURE_8` | 8 成熟品种合计 | 90812 | 主体防坍缩分母（2016–2019 年：`20007 / 20040 / 23717 / 27260` 含 SA） |
| `SHORT_HISTORY` | `CZCE.SA` | 212 | 2019-12 上市，独立报告，不混入 8 品种稳态分母 |
| `NOT_LISTED_PRE20` | `DCE.lh` | 0 | 2021 年上市，零行合法保留登记 |

## 2. Stage B：7 大 `CORE.*` 模块、`P2` 与 `E01..E09` 验收
- 全部 `src/core/` 模块 100% 纯 Python 3.9+ 标准库实现，`CR-13/14`（含精确 8 份退役路径）与 `DUP_09/10` 静态 AST 违规 = `0`，运行时导入防火墙探针 `13/13` 阻断。
- 九道工程门 `E01..E09` 通过率：**`9/9`**。
- `E09` 全量对账：`91024` 活跃决策棒 + `27032` 回调观测，离散与状态差异 = `0`；最大浮点误差 `velocity_pool30 = 1.4210854715202004e-14`、`gap_atr = 1.7763568394002505e-15`、`opening_velocity_atr = 1.7763568394002505e-15`、`me_metrics = 0.0`（均 `<= 1e-12`）。

## 3. Stage C：双母池盲态普查、R20 停时对比与两级防坍缩
- **全棒底座 `U_ALL_BARS_PRE20`**：`91024` 活跃决策棒（规范多头 `s=+1` 单份物理存储，空头镜像代数零误差验证 `2817` 棒，最大浮点差 `0.0`、离散差 `0`），Layer C 因果事件 `239498` 条。
- **S 原始子机会视图 `S_SUBOPPORTUNITIES_PRE20`**：共同原始分母 $\Omega = 5450$ 个子机会、`27032` 根回调观测棒，全量满足 `s0_close_ts < 1577836800` 且 `last_observed_close_ts < 1577836800`。

### 3.1 `AGE4` vs 可变停时容量对比（共同分母 $\Omega$，含 `R20` 严格 vs 层流托底双口径）
| 停时口径 | 全量 `<2020` 数量 | 占 $\Omega$ 比例 | `MATURE_8` 数量 | `CZCE.SA` 数量 |
|---|---:|---:|---:|---:|
| 原始子机会分母 $\Omega$ | 5450 | 1.0000 | 5440 | 10 |
| $\tau_0$ 固定 `AGE4` 到达 | 3261 | 0.5983 | 3256 | 5 |
| `L4_COMMON_AGE4`（H8 冷却后） | 2756 | 0.5057 | 2751 | 5 |
| $\tau_1$（MA3 首恢复） | 3231 | 0.5928 | 3225 | 6 |
| $\tau_2$ 严格转弱后恢复（MA3+MA5） | 1741 | 0.3194 | 1739 | 2 |
| $\tau_2$ 层流完好托底（MA3 恢复且 MA5 `NEVER_WEAK`） | 857 | 0.1572 | 855 | 2 |
| $\tau_3$ 严格转弱后恢复（MA3+5+10） | 619 | 0.1136 | 618 | 1 |
| $\tau_3$ 层流完好托底（快恢复且 5/10 含 `NEVER_WEAK`） | 1688 | 0.3097 | 1686 | 2 |

### 3.2 `AGE4` 信息损失与 `T03 == 0` 真实五态拆解
- 到达 `AGE4` 前即结束的子机会：`2189/5450`（占比 `0.4017`），其中提前 `REARMED` 恢复 `1636` 次；`MA3` 首恢复落在 `age < 4` 共 `689` 次、`age == 4` 共 `1097` 次、`age 5..8` 共 `1445` 次。
- `AGE4` 处 `POOL30 T03 == 0` 占比 `0.8712`（`2841/3261`），其中核心层 `NEVER_WEAK` 混压为 `0` 占 `2545` 例，双方未恢复右删失占 `204` 例，真同时恢复占 `27` 例。

### 3.3 两级机器防坍缩与 `R19` 有效秩审计
- **第 1 级工程硬门 `AC01..AC10`**：`10/10` 全绿，`IMPLEMENTATION_COLLAPSE = 0`，裁决 `ANTI_COLLAPSE_PASS`。
- **第 2 级 `MATURE_8` 连续有效秩（含 `R19`）**：`CORE.MA_CONTRIBUTION` 合并 11 列单棒主动项为 1 维 + 11 维滚出项（理论 `12` 维）后，香农有效秩 `r_eff = 11.99863`（占比 `0.9999 >= 0.10`）；对照未合并原始 22 维参考有效秩 `6.632759`（验证单棒主动项精确秩 `1`，全量最大共线残差 `1.7763568394002505e-15`）。
- **`P2` 整棒联合置换完备性**：实测 `400` 个真实 S 回调窗口，`400/400` 比特级不变；单通道独立打乱在 `400/400` 窗口破坏瞬时跨通道耦合并被检出。
- **`DISCOVERY_INTERFACE.json` 无损冻结**：共登记 `195` 项特征（每项完整 `16` 键元数据），三路正交视图 `VIEW_PRICE = 45`、`VIEW_MA_CONTINUOUS = 99`、`VIEW_STATE_EVENT = 51`；`G05` 任意因果起点重建检验 `200` 窗口零差异。

## 4. 关键产物索引
- 契约：`contract/UPSTREAM_CONTRACT_BINDING.json`、`contract/DISCOVERY_INTERFACE.json`、`SCOPE.json`
- 阶段 A 证据：`evidence/pre20_snapshot_receipt.json`、`evidence/pre20_cutoff_audit.json`、`evidence/pre20_source_reconciliation.json`、`evidence/pre20_access_firewall.json`
- 阶段 B 证据：`evidence/e01_e09_acceptance.json`
- 阶段 C 证据：`evidence/ma_kinematics_census.json`、`evidence/ma_contribution_census.json`、`evidence/ma_relation_census.json`、`evidence/support_integrity.json`、`evidence/cascade_paths.json`、`evidence/fan_background_census.json`、`evidence/me_activity_census.json`、`evidence/age4_information_loss.json`、`evidence/causal_stopping_capacity.json`、`evidence/anti_collapse.json`、`evidence/unordered_integrity.json`、`evidence/discovery_interface_audit.json`、`evidence/summary.json`
