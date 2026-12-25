# `LC5-EVO-D1.2 / 01b / EV01` 单品种（`CZCE.OI` `60m` `< 1704067200`）前缀可用性盲检本地独立红队初审裁决书（`INDEPENDENT_REVIEW_LOCAL.md`）

```text
审查代理 = redteam-01b (Subagent-RedTeam, 零共享上下文空白实例, D-88 §II.3)
审查对象 = work/evo_ev01_01b_pilot_v1/EV01_01B_REVIEW.zip
基线合同锚点 = origin/codex/stop-r2p1-closure-archive @ ac93aefb6fe14dd1941b3144b2221b010fc1f209
开包前先验封条 = work/evo_ev01_01b_pilot_v1/REDTEAM_PRIOR_SEAL.json
先验封存时间 (UTC) = 2026-12-17T17:56:10Z (早于首次读取/解压 EV01_01B_REVIEW.zip)
先验封条 SHA-256 = e8ed45c39de76bd16d816c8ab2416566cd8d3d4f6e1afc3b896e0bafeb5e8e49 (9906 B)
目标审查包 SHA-256 = 04b1222a85c1cce7f0e53e6e1734baf07ff2a5dfbe9e3331b3f34d4b76c52f8c (91075 B, 31 个普通文件)
本地红队裁决 = PASS_LOCAL_REDTEAM
建议工程签收状态 = ACCEPT_EV01_01B_PILOT (G0)
科学状态维持 = CALIBRATION_NOT_RUN / NO_Y_READ / LABELS_UNTOUCHED
D-88 流转条件 = 满足 CP-1 内部 01b -> 01c 解锁条件（由 coordinator 按 D-88 §II.4 派发 01c）
```

---

## 1. 隔离纪律与先封存后开包核验

1. **物理隔离边界**：审查全程零读取任何会话转录、`.gemini/antigravity/brain/` 日志或施工者推理记录；零访问、零列举（`0` 次 `ls / du / find / glob / stat`）、零触碰 `market-data/`、`strategy-research-v2/`、`runs/`、`live_monitor/`、`quant_lib/`、`e08_backtest/`、`work/evo_ev00_sandbox_v1/`、`work/evo_ev00_sandbox_v2/` 与 `work/dual_route_sandbox_v1/`；`work/evo_ev01_01b_pilot_v1/` 内既有已提交的 `33` 个跟踪文件零修改、零删除。
2. **开包前先验锁定（Step 1）**：仅读取 `EVOLUTION_ADDENDUM_D1_2.md`（§3–§4 `EV01`）、`BLUEPRINT_RC2_1.md`（§1.3、§3、§12.3）、`EV01_01B_GEMINI.md` 与 `work/LC5_EVO_CHECKPOINT_GATE.md`（§I–§II），独立写出契约/数学期望与 `6` 组全新对抗反例（`RT01B-CE-01..06`），落盘 `REDTEAM_PRIOR_SEAL.json` 并锁定 SHA-256 `e8ed45c39de76bd16d816c8ab2416566cd8d3d4f6e1afc3b896e0bafeb5e8e49` 后，才首次检视并解压 `EV01_01B_REVIEW.zip`。
3. **临时重放目录清理**：全部解压、双次离线重放、防篡改与对抗反例均在 `/tmp/ev01_01b_rt_replay` 内完成；审查结束前已物理删除 `/tmp/ev01_01b_rt_replay` 并断言目录不存在。

---

## 2. 证据等级严格三分（`REPLAYED` / `ARTIFACT_ONLY` / `UNVERIFIED`）

### 2.1 `REPLAYED`（隔离空目录 `/tmp/ev01_01b_rt_replay` + 纯系统标准库 `/usr/bin/python3 -B` 3.9.6 实测重放）

| 核验项 | 执行方法与实测结果 | 判定 |
|---|---|---|
| 压缩包安全与洁净度 | 外层 SHA-256 `04b1222a85c1cce7f0e53e6e1734baf07ff2a5dfbe9e3331b3f34d4b76c52f8c`（`91075 B`，`31` 条目）；`0` 软链、`0` `..` 或绝对路径穿越、文件名与文件内容 `0` 处 `/Users/` 或 `/home/` 个人宿主路径、`0` 个 `.parquet / .npz / .npy / .pt / .pkl / .csv` 二进制载荷 | `PASS` |
| `ARTIFACT_MANIFEST.json` 完整性 | 包内除清单自身外 `30/30` 个文件逐一重算 SHA-256 与字节长度，`100%` 精确命中，无遗漏或未登记文件；同步与沙盒磁盘原件逐字节比对 `30/30` 一致 | `PASS` |
| AST 静态导入审计 | 扫描包内全部 `7` 个 `.py` 文件（`src/ev01/__init__.py`、`src/ev01/core_contracts.py`、`src/pack_01b.py`、`src/render_report.py`、`src/run_pilot_01b.py`、`src/verify_01b.py`、`tests/test_ev01_01b.py`）：`0` 处导入 `e08_backtest`、`quant_lib`、`data_adapter`、`test_core_v1`、`live_monitor` 或 `research_ui`；离线重放链路（`core_contracts / verify_01b / render_report / test_ev01_01b`）`100%` 纯 Python 标准库 | `PASS` |
| `commands.txt` 双次纯标准库重放 | 在独立解压目录 `replay_1` 与 `replay_2` 下以 `PATH=/usr/bin:/bin` 强制 `/usr/bin/python3 -B` 连续执行 `commands.txt` 全部 `4` 条命令各 `2` 次：① `12/12` 单测全绿（规范化 stderr SHA-256 `8766b716...`）；② `verify_01b.py verify` 返回 `rc=0`（stdout SHA-256 `5fcd866b...`）；③ `verify_01b.py tamper-test` `12/12` 篡改全数精确拦截（stdout SHA-256 `f97039d0...`）；④ `render_report.py` 重绘 `REPORT.md` 与 `evidence/REPORT.md` `diff -u` 零字节差异；两次重放前后目录树哈希 `100%` 恒等 | `PASS` |
| 预封存对抗反例 `RT01B-CE-01..06` | 直接调用解压后的 `src/ev01/core_contracts.py` 与 `src/verify_01b.py` 执行 `6` 组全新挑刺反例，`6/6` 全部命中预期护栏与拒绝码（详见第 3 节） | `PASS` |
| `detectable_effect.json` 独立公式重算 | 不调用施工者 `compute_parametric_mde_grid`，红队独立编写纯二分法标准正态分位求解器（`100` 步二分）与 `DEFF = 1 + (b_val - 1) * ICC` 公式，逐格独立复算 `27` 格连续 `G3` + `27` 格二元/`G1 ΔAUC` 共 `54` 格 `MDE`：最大绝对偏差 `4.974e-09`（完全落在 `8` 位小数舍入精度 `0.5e-8` 内），`real_y_used == False`，`formal_power_claimed == False` | `PASS` |
| `cost_envelope.json` 独立公式核验 | `future_prices_used == False`；`tick = 1.0`、`fee = 0.4 ticks`、`buffer = 1.03` 推得含缓冲往返摩擦 `0t = 0.412 < 1t = 1.412 < 2t = 2.412`（未缓冲 `0.4 < 1.4 < 2.4`），严格正且严格单调递增；全期与 `2016–2023` 各年分位数单调不减，且 `min(cost_1t/ATR60) == 1.412 / max(ATR60)`、`max(cost_1t/ATR60) == 1.412 / min(ATR60)`、`p50(2t) / p50(1t) == 2.412 / 1.412` 精确成立 | `PASS` |

### 2.2 `ARTIFACT_ONLY`（基于封存 JSON 证据、只读 `E01` 权威基准与本地未入包文件指纹交叉对账）

| 核验项 | 交叉对账结果 | 判定 |
|---|---|---|
| 逐年/逐折/逐段互斥首拒全量守恒 | 全期（`2016–2023`）、`8` 个自然年、`5` 个折（`train_2016_2019`、`val_2020..2023`）与 `25` 个真实主力合约段全部满足：① 分段级 `22717 === 12315 (合格) + 0 (REJ_01) + 8697 (REJ_02) + 1645 (REJ_03) + 0 (REJ_04) + 60 (REJ_05) + 0 (REJ_06)`；② 活跃主力时间线级 `12375 === 12315 (合格) + 0 (REJ_04) + 60 (REJ_05) + 0 (REJ_06)`；③ 双向候选端点 `24750 === 24630 (合格) + 120 (首拒)`；`8` 年加总 === `5` 折加总 === `25` 段加总 === 全期总计 | `PASS` |
| 固定 `32` 棒非重叠块可加性与零跨折共享 | `12315` 根合格棒切为 `385` 个 `32` 棒非重叠块（`384 * 32 + 27 = 12315`）；按 `D1.2` §3.5 首棒锚点唯一归属后，逐折块数 `209 + 41 + 45 + 45 + 45 === 385`、逐年块数 `51 + 53 + 53 + 52 + 41 + 45 + 45 + 45 === 385`，跨折共享块 ID 数 `cross_fold_shared_block_ids_after_anchor_assignment === 0`；同时如实披露 `4` 个跨折边界块与严格折内块数 `208 + 40 + 44 + 44 + 45 = 381` 及 `H32+4` 净空上界（每折末端精确净空 `36` 根棒） | `PASS` |
| 与只读 `E01` 权威 JSON `100%` 整数对拍 | 直接读取 `work/e01_data_bridge_v1/evidence/{capacity.json,coverage.json,cache_coverage_and_nan_inventory_step3.json}` 逐项比对：① `CZCE.OI` `2016..2023` 逐年活跃评估棒（`1687, 1690, 1680, 1672, 1324, 1444, 1438, 1440`）与总计 `12375` `100%` 相等；② `STRICT_SINGLE_CONTRACT_OWN_BARS`（`12315, 12314, 12027, 12025, 11860, 11857, 6586, 6563`）与 `LEGACY_RATIO_ANCHORED_PREWARM`（`12315, 12314, 12135, 12134, 12076, 12075, 7022, 6999`）共 `8 × 2 = 16` 项有效数及分母 `12375` `100%` 相等；③ `E01/E02` `18` 个 `HOLD` 缺口槽位及 `inventory_hash`（`08cfe833...`）原字保留零回填 | `PASS` |
| 零越界截点、零非 `CZCE.OI`、零 `Y` 访问证明 | `INPUT_MANIFEST.json` 锁定的 `27` 个 `CZCE.OI` Parquet + `cont_quotes/CZCE_OI.json` + `cost_table.json` 与 `data_access_log.jsonl` 的 `29` 条记录集合 `100%` 一一对应；全部 `29` 条记录 `symbol == "CZCE.OI"`、`post_2023_rows_materialized == 0`、`non_czce_oi_rows_materialized == 0`、`outcome_columns_projected == []`；实测最大收盘时刻 `1703862000 < 1704067200`；`clock_edges_summary.json` 共 `38` 列均为纯因果前缀/时钟/隔离索引列 | `PASS` |
| 换月 `±8` 棒盲审计与 `3` 条强制边界对拍 | `25` 段共 `24` 次主力切换，`±8` 棒窗口活跃棒 `384 / 12375`（`3.103%`），跨合约 `TR`/K 线拼接计数 `0`，`future_y_or_d8_prices_read == False`；`three_edge_reconciliations.json` 中主力切换（`OI605 -> OI609`）、未收 `240m` 父棒拦截回退（全池拦截 `8556` 根盘中父棒）、缺 `ATR240` 子域回退（保留 `288` 根缺 `ATR240` 与 `5729` 根缺 `MA600` 合格棒于 `U` 池，`0` 伪零）实物样本与合成孪生双线全过 | `PASS` |
| 预登记时序、受保护快照与预算核查 | `ATTEMPT_LEDGER.jsonl` `seq=0`（`17:37:19Z` 协议冻结，`0` 行读取）`< seq=1`（`17:45:50Z` 首段 `4.0%` 试点计时 `0.1485 s`，外推 `0.1547 min <= 48.00 min`）`< seq=2..8`（全量扫描与双次确定性重放）；`PROTECTED_BEFORE.json["files"] == PROTECTED_AFTER.json["files"]`（`27/27` 份受保护文件与 `319` 行 `runs/evolution_ledger.jsonl` SHA-256 `3f95d236657a...` 完全一致）；`BUDGET.json` 施工墙钟 `20.0349 min <= 48.00 min`、`2` 核保守上限 `0.6678 核时 <= 1.6000 核时`（实测 Python CPU `0.002978 核时`）、峰值内存 `231.73 MiB <= 4096 MiB` | `PASS` |
| 本地未出域 `clock_edges.parquet` 指纹对拍 | 对 `work/evo_ev01_01b_pilot_v1/d_only_local/clock_edges.parquet` 计算纯文件 SHA-256 与字节数：`c94901a3a9f7159082e839a2bcc0ce2477d361b87fed6774578c9a804c0632c8`（`1204411 B`），与 `clock_edges_summary.json["local_parquet_policy"]` 完全一致，且已被 `.gitignore` 排除在 Git 与 `.zip` 之外 | `PASS` |

### 2.3 `UNVERIFIED`（因硬隔离红线未直接读取原始字节的对象）

1. **`market-data/tq-pro-archive/` 原始商业行情磁盘文件**：依红队硬隔离禁令（禁止触碰/读取/列举 `market-data/`），未在 `market-data/` 上重跑 `run_pilot_01b.py`；其行数、分母与指标覆盖通过只读 `work/e01_data_bridge_v1/evidence/{capacity.json,coverage.json}` 权威封板基准及 `INPUT_MANIFEST.json` / `data_access_log.jsonl` 完成 `ARTIFACT_ONLY` 交叉锁定。
2. **`d_only_local/clock_edges.parquet` 内部列式载荷反序列化**：仅在纯标准库下核验了该本地文件的精确字节大小（`1204411 B`）、SHA-256 指纹与 Git/Zip 物理排除状态，未导入第三方 `pyarrow/pandas` 解码其内部单元格字节。
3. **宿主 `runs/evolution_ledger.jsonl` 实时工作树直读**：依红队禁令未直接 `stat/read` `runs/` 目录；其 `319` 行未改动事实由 `PROTECTED_BEFORE.json == PROTECTED_AFTER.json`（SHA-256 `3f95d236657a...`）在 `ARTIFACT_ONLY` 层核定。

---

## 3. 预封存对抗反例（`RT01B-CE-01..06`）实测结果明细

| 反例编号 | 针对的潜在作弊/漏洞路径 | 对抗输入构造 | 实测输出与拦截码 | 结果 |
|---|---|---|---|---|
| `RT01B-CE-01` | 缺 `ATR240/MA300/MA600` 硬筛踢出 `U` 母池，或把缺失 `log(ATR60/ATR240)` 伪填为 `0.0` | 单合约 `120` 根连续有效 `60m` 棒（`< 240` 根，全正有限 `TR`），另测缺 `ATR14` 回退及注入 `log_atr60_over_atr240=0.0` / `eligible_in_u_pool=False` | `0..59` 计入 `REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60`（`60` 根）；`60..119` 全部保持 `ELIGIBLE_U60_BASE`（其中 `60..87` 共 `28` 根同约 `H32` 成熟上界为真），`mask_atr240=False`、`log_atr60_over_atr240=None`、`fallback_mode="V0_SHORT_WINDOW_FALLBACK"`（缺 `ATR14` 退 `"FREQ_PRIOR_FALLBACK"`）；伪零与静默删池分别抛出 `FAKE_ZERO_ON_MISSING_ATR240` 与 `SUBDOMAIN_MISSING_DROPPED_FROM_U_POOL` | `PASS` |
| `RT01B-CE-02` | `240m` 父棒按开盘时间对齐泄漏盘中未收父棒、跨约父棒混用或坏时钟放行 | `t=1600002000` 注入已收父棒 `t-14400`、迟发 `t+60`、盘中未收 `t+10800`，另测 `allow_unclosed_lookahead=True`、异约父棒 `OI105` 及 `close_ts<=open_ts` / `open_ts<prev_close_ts` | 严格绑定已收父棒 `idx=0`（`close_ts=1599987600`），`unclosed_current_240m_intercepted=True`；开启前视抛 `UNCLOSED_PARENT_LOOKAHEAD`；异约父棒抛 `CROSS_CONTRACT_PARENT_FORBIDDEN`；两种坏时钟均归入 `REJ_01_POST_CUTOFF_OR_BAD_CLOCK` | `PASS` |
| `RT01B-CE-03` | 换月跨合约拼接 `OI309 -> OI401` 凑满 `ATR60` 预热或跨约跳空污染首根 `TR` | `100` 根 `OI309`（`8000`）接 `50` 根无自有预热的 `OI401`（`9500`，跳差 `+1500`） | 跨合约序列直接抛 `CROSS_CONTRACT_SPLICE`；`OI401` 独立计算首根 `TR[0]=None`（零引用 `8000`），`50` 根全部判 `REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60`，合格数 `= 0` | `PASS` |
| `RT01B-CE-04` | 右开截点 `off-by-one` 放行 `t == 1704067200`、混入非 `CZCE.OI` 品种或 `Y` 结局列 | 注入 `close_ts=1704067200`；注入 `CZCE.SA / DCE.p / CFFEX.IM / SHFE.au / SHFE.rb`；注入 `D8 / r_H32 / touch_order / position_pnl / y_primary / four_state_rates` | `1704067200` 被 `guard_cutoff_shanghai` 抛 `POST_2023_CUTOFF_BREACH`、分类器判 `REJ_01_POST_CUTOFF_OR_BAD_CLOCK`；`5` 类越权品种分别精确抛出 `OUT_OF_01B_SINGLE_SYMBOL_SCOPE`、`FORBIDDEN_TRANSFER_T5_SYMBOL`、`FORBIDDEN_GOLD_SILVER_SYMBOL`、`SYMBOL_NOT_IN_D_WHITELIST_10`；`6` 个结局列全部抛 `FORBIDDEN_Y_OR_OUTCOME_FIELD` | `PASS` |
| `RT01B-CE-05` | 多重缺陷棒在多个拒因桶重复记账破坏守恒，或漏检双桶重复记账篡改 | 构造紧邻 `1704067200` 的 `21` 根复合缺陷段（同时触发越界、主力前、换月后、坏 OHLC、缺 `ATR60`、缺 `H32` 成熟）；另对完整包注入双桶重复记账篡改并重算内部哈希 | 复合缺陷段严格按固定优先级唯一归入单一首拒桶（`2+3+2+1+13+0=21`），`verify_conservation_bucket` 零残差通过；篡改包被 `verify_bundle` 精确抛出 `CONSERVATION_IDENTITY_BROKEN` | `PASS` |
| `RT01B-CE-06` | 跨折共享 `32` 棒块 ID 泄漏，或一字涨跌停平盘 `61+` 根棒 `ATR60 == 0.0` 混入合格池导致除零 | 对 `FOLD_PROOF.json` 注入 `cross_fold_shared_block_ids=1`（重算哈希）；另构造 `80` 根恒定 `OHLC=8000.0`（`TR=0`）平盘序列及显式 `atr60_val=0.0` | 跨折块重叠篡改被 `verify_bundle` 抛出 `CROSS_FOLD_BLOCK_OVERLAP`；`80` 根平盘棒 `ATR60` 全为 `None`，`bar_idx >= 60` 及显式 `atr60_val=0.0` 全部判 `REJ_06_NONPOSITIVE_ATR60`（合格数 `= 0`） | `PASS` |

---

## 4. 非阻断下游实施备忘（供 `01c` 与 `U20` 衔接）

1. **`ADV-01B-RT-01`（`U20` 折切分对跨界 `32` 棒块的整簇净空处理）**：`01b` 按 `D1.2` §3.1（自品种首个合规收盘锚定固定 `32` 棒块）与 §3.5（按整波起点归属）实现了逐折块数严格可加（`209+41+45+45+45=385`）且折级块集合零交集（`cross_fold_shared_block_ids_after_anchor_assignment == 0`），同时显式披露了 `4` 个跨年度边界块与 `381` 个严格折内块。下游 `U20` 在用逐棒表构造训练/验证 `FoldMap` 时，须结合 `h32_fold_purged_plus4_ub` 与 `parent_block_32` 对跨界块整簇净空或隔离，确保没有任何同一个 `parent_block_32` 的行同时出现在训练折与验证折中。
2. **`ADV-01B-RT-02`（外部迟发源时间参数与显式列白名单双保险）**：`resolve_asof_parent_240m` 当前比较 `parent_close_ts <= child_close_ts`，对同源 `1m/15m` 聚合的 `60m/240m` 会话棒（`available_at === close_ts`）精确等价且无前视；若后续 `EV13/EV14` 接入存在发布延迟（`available_at > close_ts`）的异源序列，应显式传入 `parent_available_ts`。同时建议在 `01c` 将 `FORBIDDEN_Y_AND_OUTCOME_FIELDS` 黑名单与输出表显式列名白名单断言并列保留，形成双保险。

---

## 5. 最终裁决

- **本地红队初审结论**：**`PASS_LOCAL_REDTEAM`**（`0` 项契约违例、`0` 项越界或标签泄漏、`100%` 守恒与 `E01` 整数对拍、`100%` 纯标准库双次确定性重放通过）。
