# D13-L2-CAL30-02-CLOSEOUT V1.0 证据补充封存与收口报告

## 0. 冻结状态块（唯一合法完工终态）

```text
WORK_ORDER = D13-L2-CAL30-02-CLOSEOUT
ENGINEERING_RESULT = CLOSEOUT_EVIDENCE_COMPLETE
UPSTREAM_ENGINEERING_L3 = VERIFIED_PASS
ORIGINAL_CAL30_V2_RESULT = CALIBRATION_FAIL
ORIGINAL_CONFIRMATION_RESULT = HOLD
MAX_APPLICABLE_FWER_COUNT = 110/2000 (FORMAL:N05B)
BR020_P06_G0_SUPPORT = 1458/2000
BR020_P06_CONDITIONAL_POWER = S1:1376/1458(94.38%), S2:1417/1458(97.19%)
POOLED_P01_PRECISION_DIAGNOSTIC = S1:3269/4000(81.725%, non-voting)
LOW_BASE_RATE_NOMINAL_POWER = INSUFFICIENT_OR_BORDERLINE
SCIENTIFIC_APPLICABILITY_REVIEW = PENDING
NEW_SIMULATION_REPLICATES = 0
NEW_SEED_CONSUMPTION = 0
NEW_FORMAL_LOCK_CONSUMPTION = 0
SUBAGENT_COUNT = 0
SUBAGENT_ROUNDS = 0
REAL_Y = 0
SCIENTIFIC_TICKETS = 0
STEP_3 = NOT_ISSUED
NEXT = NONE
```

## 1. 上游基线绑定与零重跑/零子智能体证明

- 分支 / 父提交：`codex/stop-r2p1-closure-archive` / `dc19c278fe41f8d9b4de9c7c15e788ff904e8710`
- 上游 `CAL30-V2` 协议哈希：`0b651312f94c6a2dba56da1618b43b7cc9a2787b347c30a3adfec2ecbc5b79a4`；锁链头哈希：`a15e3a1cf9d53e80ca18ceb1c5998f6b29b3ff5d0b02c009449e9cb1fff8567e`（`76` 条顺序链零断裂）
- 受保护公开文件校验：`14/14` 全过；`NOW.md` = `21` 行 / `4716` B；`runs/evolution_ledger.jsonl` = `345` 行
- `174` 条方案槽位记录与 `1044` 个 Wilson 95% 置信区间独立复算最大绝对误差：`0.00000000`
- 主口径（`calendar_5d`）`76` 槽裁决：`72 PASS / 2 HOLD / 2 FAIL`；条件覆盖 `76/76`（最低 `1887/2000` `FORMAL:N05B`）；适用误报 `56/56`（最高 `110/2000` `FORMAL:N05B`，端到端最高 `28/2000` `FORMAL:N14`）；适用零偏 `52/52`
- 纯标准库与零重跑审计：扫描 `12` 个 Python 文件，`0` 处第三方库/随机库导入；运行期只读沙箱守卫拦截 `4/4` 项越权哨兵，意外拒绝 `0` 次；单进程墙钟 `0.468s`，峰值内存 `0.0347 GiB`

## 2. 原哈希覆盖边界与 76 槽 `waterfall` 补充封存对账

- V2 原始 `result_sha256`（`run_d13_l2_cal30_v2.py:1150`）绑定对象为 `by_sync / cluster_attr / var_decomp`（`76/76` 与锁链逐字节匹配，标记 `ORIGINAL_FORMAL_HASH_BOUND`），同文件内的 `waterfall` 字段本次以 `CLOSEOUT_NEWLY_SEALED` 补充封存物理 SHA-256、规范化全文件 SHA-256 与规范化瀑布 SHA-256，严禁倒签或冒充原锁哈希。
- **磁盘实测结构披露（两项实证事实）**：（1）76 个正式槽中实际磁盘 `is_e2e = true` 为 **`74` 槽**（`N05A` 在 V2 为完整端到端四折训练环境 `E2E_U_NUISANCE_DRAG`，含 4 槽），仅 **`2` 槽**（`FORMAL:N05B`、`CONFIRM:N05B`，`ENGINE_BOUNDARY_ONLY`）为非端到端解析边界槽并标 `NOT_APPLICABLE_NON_E2E`；（2）V2 源码 `run_d13_l2_cal30_v2.py:787-796` 的 `fail_bitmask_counts` 为覆盖 `G1..G7`（不含 `G0_SUPPORT`）的 **7 位掩码（`0..127`）**，因此全量 `76/76` 槽严格满足：`sum(bm) == 2000`、`G0 == 2000 - indep[G0]`、顺序单调递减、`G7_LOSO == by_sync.calendar_5d.full_g1_promote_count`（跨哈希边界锚定 `76/76` 零误差）、`bm["0"] == leave_one_gate_out_pass["G0_SUPPORT"]`（`76/76` 零误差）以及 7 位逐门边际和 `== indep[G1..G7]`（`1,064/1,064` 零误差）。

## 3. `G0` 样本支撑域三指标分解与 `BR020:P06` 逐位复现

- 在全部 `74` 个端到端正式槽中，`59` 槽 `G0 = 2000/2000`，`15` 槽存在 `G0 < 2000`（全部来自含 10TD/20TD 共同冲击的 `N09/N10/N13/P05/P06`）；乘法恒等式最大误差 `0.000000000000`。

| 锁槽 | 基率 | `G0` 支撑数 | `SUPPORT_PROB` (95% CI) | S1 端到端完整率 | S1 条件功效 (`G7/G0`) | S1 去 G0 对照 | S2 条件功效 (`G7/G0`) |
|---|---:|---:|---|---:|---|---:|---|
| `FORMAL:N09` | `0.35` | `1999/2000` | `0.9995` `[0.99717314, 0.99991173]` | `0/2000` (`0.0000`) | `0/1999` (`0.000000`) | `0/2000` | `0/1999` (`0.000000`) |
| `FORMAL:N10` | `0.35` | `1830/2000` | `0.9150` `[0.90196795, 0.92644090]` | `0/2000` (`0.0000`) | `0/1830` (`0.000000`) | `0/2000` | `0/1830` (`0.000000`) |
| `FORMAL:N13` | `0.35` | `1995/2000` | `0.9975` `[0.99416085, 0.99893169]` | `0/2000` (`0.0000`) | `0/1995` (`0.000000`) | `0/2000` | `0/1995` (`0.000000`) |
| `FORMAL:P05` | `0.35` | `1999/2000` | `0.9995` `[0.99717314, 0.99991173]` | `957/2000` (`0.4785`) | `957/1999` (`0.478739`) | `957/2000` | `934/1999` (`0.467234`) |
| `CONFIRM:N09` | `0.35` | `1994/2000` | `0.9970` `[0.99347008, 0.99862437]` | `1/2000` (`0.0005`) | `1/1994` (`0.000501`) | `1/2000` | `0/1994` (`0.000000`) |
| `CONFIRM:N10` | `0.35` | `1845/2000` | `0.9225` `[0.90995493, 0.93342516]` | `0/2000` (`0.0000`) | `0/1845` (`0.000000`) | `0/2000` | `0/1845` (`0.000000`) |
| `CONFIRM:N13` | `0.35` | `1998/2000` | `0.9990` `[0.99636107, 0.99972572]` | `0/2000` (`0.0000`) | `0/1998` (`0.000000`) | `0/2000` | `0/1998` (`0.000000`) |
| `CONFIRM:P05` | `0.35` | `1999/2000` | `0.9995` `[0.99717314, 0.99991173]` | `955/2000` (`0.4775`) | `955/1999` (`0.477739`) | `955/2000` | `971/1999` (`0.485743`) |
| `CONFIRM:P06` | `0.35` | `1999/2000` | `0.9995` `[0.99717314, 0.99991173]` | `1961/2000` (`0.9805`) | `1961/1999` (`0.980990`) | `1962/2000` | `1976/1999` (`0.988494`) |
| `BR020:N09` | `0.20` | `1531/2000` | `0.7655` `[0.74643334, 0.78354871]` | `1/2000` (`0.0005`) | `1/1531` (`0.000653`) | `1/2000` | `0/1531` (`0.000000`) |
| `BR020:N10` | `0.20` | `932/2000` | `0.4660` `[0.44422371, 0.48790665]` | `0/2000` (`0.0000`) | `0/932` (`0.000000`) | `0/2000` | `0/932` (`0.000000`) |
| `BR020:N13` | `0.20` | `1508/2000` | `0.7540` `[0.73464991, 0.77237623]` | `0/2000` (`0.0000`) | `0/1508` (`0.000000`) | `0/2000` | `1/1508` (`0.000663`) |
| `BR020:P05` | `0.20` | `1574/2000` | `0.7870` `[0.76851495, 0.80438467]` | `715/2000` (`0.3575`) | `715/1574` (`0.454257`) | `904/2000` | `759/1574` (`0.482211`) |
| `BR020:P06` | `0.20` | `1458/2000` | `0.7290` `[0.70909506, 0.74802693]` | `1376/2000` (`0.6880`) | `1376/1458` (`0.943759`) | `1861/2000` | `1417/1458` (`0.971879`) |
| `BR050:N10` | `0.50` | `1987/2000` | `0.9935` `[0.98891047, 0.99619740]` | `0/2000` (`0.0000`) | `0/1987` (`0.000000`) | `0/2000` | `0/1987` (`0.000000`) |

- **`BR020:P06` 逐位复现断言 (`PASS`)**：`G0_PASS = 1458/2000`（`0.7290`，CI `[0.70909506, 0.74802693]`），`G0_FAIL = 542`；`L2-01` 顺序链 `[2000, 1458, 1439, 1403, 1394, 1394, 1393, 1390, 1376]`，`L2-02` 顺序链 `[2000, 1458, 1449, 1433, 1426, 1426, 1426, 1425, 1417]`；`S1_CONDITIONAL_POWER = 1376/1458 = 0.94375857`（CI `[0.93072484, 0.95446007]`），`S2_CONDITIONAL_POWER = 1417/1458 = 0.97187929`（CI `[0.96207447, 0.97920407]`）；去 G0 对照 `S1 = 1861/2000`、`S2 = 1914/2000`。

## 4. 同域安全性核验（`G0=1` 条件误报与 Fréchet-Boole 最紧上下界）

- 适用端到端零控槽（`54` 槽）在 `G0=1` 支撑域内：家族名义误报 Fréchet-Boole 最紧上界 **`50/50` 全部可证通过**（最坏 Wilson 上界 `<= 0.0650`）；单槽条件名义/完整误报精确值全部满足 Wilson 上界 `<= 0.0650`。
- 全部 `74` 个端到端槽的四臂条件覆盖率 Fréchet 最紧下界：**`70` 槽可证通过**（最坏 Wilson 下界 `>= 0.9350`）；**`4` 槽标记 `BOUNDS_INCONCLUSIVE_NEEDS_PER_REP_IF_CONDITIONAL_CONTRACT_ADOPTED`**（`BR020:N10, BR020:N13, BR020:P05, BR020:P06`），均处于低基率 `BR020` 强共同冲击下（下界 Wilson 下限 `0.9216–0.9337`，上界 `>= 0.9959`），若未来拟采纳条件化合同须另以逐轮记录复核。
- `G0` 条件效应漂移：`59` 槽因 `G0=2000/2000` 精确等于全样本均值；`15` 个 `G0<2000` 槽诚实标记 `NOT_RECONSTRUCTIBLE_FROM_EXISTING_AGGREGATES`。

## 5. `P01` 独立确认与非投票合池精度诊断（`BR035`）

| 口径 | 角色 | 投票资格 | `L2-01` (`k/N`, 率, 95% CI) | `L2-02` (`k/N`, 率, 95% CI) |
|---|---|---|---:|---:|
| `FORMAL_ONLY` | `PRIMARY_FORMAL_LOCKED` | `True` | `1644/2000` (`0.82200`, `[0.80462336, 0.83814206]`) | `1722/2000` (`0.86100`, `[0.84514519, 0.87547070]`) |
| `CONFIRM_ONLY` | `INDEPENDENT_CONFIRMATION_LOCKED` | `True` | `1625/2000` (`0.81250`, `[0.79480095, 0.82900090]`) | `1720/2000` (`0.86000`, `[0.84410168, 0.87451804]`) |
| `FORMAL_PLUS_CONFIRM` | `POSTHOC_PRECISION_DIAGNOSTIC` | `False` | `3269/4000` (`0.81725`, `[0.80497115, 0.82892008]`) | `3442/4000` (`0.86050`, `[0.84941676, 0.87089148]`) |
| `FORMAL_PLUS_CONFIRM_PLUS_DEV` | `DEVELOPMENT_SENSITIVITY_ONLY` | `False` | `4096/5000` (`0.81920`, `[0.80828886, 0.82962104]`) | `4303/5000` (`0.86060`, `[0.85072233, 0.86992400]`) |

- 独立二项分布 $K \sim \text{Binomial}(2000, p)$ 下：在 `p = 0.81725` 处单批 `Pr(K >= 1636) = 0.4794`、两批同过 `0.2298`（`22.98%`）；在 `p = 0.81920` 处单批 `0.5693`、两批同过 `0.3241`（`32.41%`）。原确认裁决永久锁定 `CONFIRM:P01 = HOLD`，`formal_confirm_pool_voting = false`，`dev_pool_voting = false`，`new_tiebreak_simulation = FORBIDDEN`。

## 6. 三基率功效剖面、MDE 五级证据分级与长同步块敏感性

- `P01` 跨轮 `s_Y` 标准差：`BR020 = 0.00434778 / 0.00426656`、`BR035 = 0.00389737 / 0.00359708`、`BR050 = 0.00372356 / 0.00361396`；`BR020 / BR035` 实测放大倍数 `S1 = 1.1156x`、`S2 = 1.1861x`（简化二项规划参考比 `1.1924x`）。
- MDE 严格五级分类：实质改善门槛 `delta_min = 0.010` 不可下调；`BR035` `MDE0125/MDE0150` 仅标 `DIRECT_DEV_DIAGNOSTIC`；`BR020` 下 `MDE ≈ 0.0120–0.0125 ΔAUC` 仅标 `BASE_RATE_SCALING_ESTIMATE`（严禁冒充 `DIRECT_FORMAL_MEASUREMENT`）；未模拟基率区间统一标 `UNMEASURED`。
- 长同步块敏感性（`calendar_5d / 10d / 30d`）：`FORMAL` 在 `calendar_5d` 为 `27/27 PASS`，在 `calendar_10d` 出现 `1` 项 `HOLD`（`P04 S1 = 1635/2000`），在 `calendar_30d` 出现 `2` 项 `HOLD`（`P01 S1 = 1605/2000`、`P04 S1 = 1621/2000`）；`BR050` 三块全部 `11/11 PASS`；`BR020` 在 `30d` 下 `P05` 由 `HOLD` 转为 `FAIL`（`1527/1524`）。

## 7. 父约适用性差距矩阵与防篡改收口结论

| 议题项 | 父约条款 | 原判 | 补充封存核心事实 | 可自动改判 |
|---|---|---|---|---|
| `CONFIRM_P01_SLOT1_BORDERLINE` | `EVOLUTION_ADDENDUM_D1_3.md §3.1 (L65, L67) & §11 (L251)` | `HOLD` | CONFIRM:P01 L2-01 = 1625/2000 (81.25%, 11 draws below PASS>=1636); FORMAL:P01 = 1644/2000 (82.20% PASS). Non-voting pooled 4,000 = 3269/4000 (81.725%, CI [0.8050, 0.8289]). At p=0.81725, two independent 2,000-rep batches both clearing 1,636 has probability ~22.98%. | `False` |
| `BR020_P01_LOW_BASE_RATE_NOMINAL_POWER` | `EVOLUTION_ADDENDUM_D1_3.md §3.1 (L65, L67) & §3.2` | `FAIL` | BR020:P01 L2-01=1408/2000 (70.40%), L2-02=1486/2000 (74.30%), both < 1565 FAIL due to structural low-base-rate variance inflation (S1 SD 1.1156x, S2 SD 1.1861x vs BR035). Planning-only scaling estimate puts BR020 MDE80 at ~0.0120-0.0125 (BASE_RATE_SCALING_ESTIMATE, non-voting). | `False` |
| `BR020_P05_LOW_BASE_RATE_SHOCK_NOMINAL` | `EVOLUTION_ADDENDUM_D1_3.md §3.1 (L65, L67) & §3.3 (L96)` | `HOLD` | BR020:P05 L2-01=1581/2000, L2-02=1585/2000 (HOLD under calendar_5d & calendar_10d; degrades to FAIL 1527/1524 under calendar_30d). | `False` |
| `BR020_P06_G0_SUPPORT_VS_CONDITIONAL_POWER` | `EVOLUTION_ADDENDUM_D1_3.md §3.1 (L65) & §11 (L251)` | `FAIL` | BR020:P06 end-to-end full G1 is S1=1376/2000, S2=1417/2000 (FAIL), driven by G0_SUPPORT=1458/2000 (72.90%) under 20TD common shocks. Conditional on G0=1, inference power is S1=1376/1458 (94.38%) and S2=1417/1458 (97.19%), while 4-arm conditional coverage Fréchet lower bound is inconclusive (0.9300 < 0.9350). | `False` |
| `LONG_BLOCK_10D_30D_POWER_HOLDS` | `EVOLUTION_ADDENDUM_D1_3.md §3.3 (L96)` | `HOLD_IN_SENSITIVITY` | FORMAL calendar_5d is 27/27 PASS, but long-block stress yields 3 HOLDs: calendar_10d:P04 S1=1635, calendar_30d:P01 S1=1605, calendar_30d:P04 S1=1621. | `False` |

- 离线防篡改测试（`verify.py --tamper-test`）：**`14/14` 全阻断**（`status = PASS`）。
- **终态硬锁**：本单不更改 `CAL30-V2` 原始裁决（`CALIBRATION_FAIL`），不解锁 `Step 3`，不读取真实市场结果；完工后立即 `STOP / NEXT = NONE`。
