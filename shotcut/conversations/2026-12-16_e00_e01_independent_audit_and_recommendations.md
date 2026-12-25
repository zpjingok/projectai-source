# 对话 `ProjectAI E00 Work Order Execution` 全量成果独立复验与可落地建议报告

- **复验日期**：2026-12-16
- **被复验会话**：`ProjectAI E00 Work Order Execution`（`conversation://c8fd7610-913e-470d-b521-ccb580ddf477`）
- **独立复验会话**：`conversation://01d43d8b-599e-4d46-a018-943274e0d312`（全新独立上下文 · 本机只读真源级 + 隔离沙盒全量重放级）
- **验证层级**：**`LOCAL_CLEAN_FULL_REPLAY + D_DOMAIN_PRE2024_CROSS_SEGMENT_AUDIT`**（全程 0 修改业务源码、0 修改已封存沙盒、0 写入全局账本、0 执行锁域测试、0 读取 `>= 2024-01-01` / `T5` / `SHFE.au,ag` / `I_*,M_*` 载荷）

---

## 1. 一页总裁决与 4 项交付成果核验总表

被复验会话实际跨越了 **4 个阶段（5 次 Git 提交：`3d64a8ec -> fa375034 -> 4f8b598a -> 141efba1 -> f7c0b545 -> 8b52c06a`）**。全局试验账本 `runs/evolution_ledger.jsonl` 全程保持 `317` 行（最高 `trial_id = 408`，SHA-256 `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563`）与 `21/21` 项受保护文件零篡改。

| 阶段成果 | 分支 / 提交 / 复验包 SHA-256 | 本次独立复验裁决 | 已核实通过核心项 | 本次新抓出的漏检 Bug / 深层隐患 |
|---|---|---|---|---|
| **1. `E00` 纯合成底座与 `Control-N3_v3` 接线** | `ag/e00-dual-route-sandbox-review` @ `fa375034` · `E00_REVIEW.zip` (`e71ebb627637...`) | **主干通过，抓出 1 处重放非确定性 Bug**（`INTERFACE_PASS_WITH_HASHSEED_FIX_REQUIRED`） | 29 单测、14 夹具、40 演练、Wilson 判界 `[126,174,1564,1636]`、7 项篡改反测全过 | **`F-01`**：`calibration_n3_v3.py:424` 对未排序 `set` 调用 `next(iter(don_gids))`，`PYTHONHASHSEED=3/6` 时同机 `compare-replay` 失败（退出码 `2`） |
| **2. 形态锚自动对质前置补充约定** | `ag/e00-dual-route-sandbox-review` @ `141efba1` · `ADDENDUM_PATTERN_ANCHOR_PREGATE.md` (`8aef24437998...`) | **通过（附 2 项发单前补强）**（`ACCEPT_ADDENDUM_WITH_FLOOR`） | `<= t` 5 维自动对质前移、看 `Y` 后重调 `<= 2` 次封顶、`< 2024` 折内锚隔离无冲突 | 发 `H20–H21 / W21–W26` 前须补齐 **盲 `Y` 过滤后最小有效波数下限** 与 **纯代数无手绘锚子题豁免条款** |
| **3. `E01 Step 1` 零载荷盘点与隔离方案** | `ag/e01-step1-data-bridge-review` @ `f7c0b545` · `E01_STEP1_REVIEW.zip` (`5c1b7bb956d8...`) | **零载荷盘点通过，静态审计有 2 处盲区**（`STEP1_INVENTORY_VALID_AST_INCOMPLETE`） | 7 单测、6 篡改反测、报告逐字节重放全过；115 条日志 0 载荷、年末夜盘切分规则正确 | **`F-02`**：静态审计漏检 `setUpClass` 且误将 6 个读 `self.ds_*` 真实行情的测试标为纯合成；**`F-03`**：漏报 `d1` 含非 `D10` 品种 `FG/MA` 与 `B0` 键 |
| **4. `E01 Step 2` 预裁、单段试点与事故封存** | `ag/e01-step2-pilot-review` @ `8b52c06a` · `E01_STEP2_REVIEW.zip` (`53e04bf3e5dc...`) + 本机 `d_only_cache/` | **维持 `INVALID` 停机裁决；方案 A/B 实测洁净可复用；抓出 4 项前序未察觉深层隐患** | 14 单测、6 防洗白反测、方案 A 0 字节读 `I/M` 与 2024、方案 B `OI105` `64/64` + 跨段 `OI905` `73/73` 指纹 100% 命中、4 项独立对抗探针全过 | **`F-04`**：事故真实源系 `tq-pro-archive` 默认 `>= 2025-07-01` 窗口且暴露 `core_v1` `240m` 跨节棒推断 `585m` 与尾巴时间失配；**`F-05`**：`A2` 缓存 `240m` 样本为 `0`（丢 100%）、`60m` 丢 75.4%；**`F-06`**：`W.npy` 含 `66,658` 个 `NaN`（波及 82.3% 行）；**`F-07`**：Git 脏工作树与 Pass 1 多投 `e1_exit_ts` |

---

## 2. 本机独立实测证据明细（超越云端离线 JSON 审查）

1. **三包隔离重放对账（本机独立临时目录 `scratch/replay`，`python -B`）**：
   - `E00_REVIEW.zip`：`Ran 29 tests in 16.880s (OK)`、`verify.py` `bundle_passed=True`、`tamper-test` `7/7` 捕获；**但在执行 `cli.py run-all` + `cli.py compare-replay` 时实测触发 `exact_replay_match=False`（退出码 `2`）**，精确定位到 `Fixture 13` 的 `cheat_reslice_codes` 非确定性抖动（详见 `F-01`）。
   - `E01_STEP1_REVIEW.zip`：`Ran 7 tests in 0.003s (OK)`、`e01_verify.py verify` `bundle_passed=True`、`tamper-test` `6/6` 捕获、`REPORT.md` 逐字节 100% 一致。
   - `E01_STEP2_REVIEW.zip`：`Ran 14 tests in 0.003s (OK)`、`e01_step2_verify.py verify` `bundle_passed=True`、`tamper-test` `6/6`（含防 `INVALID -> E01_PILOT_PASS` 洗白攻击）全部捕获、`REPORT_STEP2.md` 逐字节 100% 一致。
2. **本机 `work/e01_data_bridge_v1/d_only_cache/` 实体数据直检（云端未触达部分）**：
   - `Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet`：共 `18,056` 行，SHA-256 `2f2c207b4f54ac3f660ee5e52cf9bb778b9e06c007df61af6eea4c4e2613ae22`，全部时间戳列（`signal_open_ts, signal_close_ts, win_start_ts, outcome_end_ts, e1_exit_ts`）最大值 `1,703,862,000 < 1,704,067,200`（严格 `< 2024-01-01`），品种 100% 属于 `D10`。
   - `w2b_v2_strict_outcomes_A2_D_only.parquet`：共 `28,963` 行，SHA-256 `602843b51409a3e419d2f0c61db946fce998673c4865e390cace13dbdb8973f7`，全部非空时间戳 `< 1,704,067,200`。
   - `Cohort_W2_A2_SB1_MainTF_features_D_only.npz`：SHA-256 `ff83d2e7edd304f1e0bbedefadab27e7d50f7bcd61a877af000debedb51db118`，ZIP 成员严格仅 `['K_phys.npy', 'R.npy', 'S.npy', 'T.npy', 'W.npy']`（物理不存在 `I_*/M_*`）；`K_phys (18056,10)`、`R (18056,11)`、`S (18056,83)`、`T (18056,336)` 均为 `0 NaN / 0 Inf`，**唯独 `W (18056,194)` 检出 `66,658` 个 `NaN`（`0 Inf`，涉及 `39` 列、`14,867` 行）**。
3. **跨合约段独立盲抽真源对拍（防止施工端仅对硬编码 `CZCE.OI105` 拟合）**：
   - 独立选取未在 `step2_pilot_czce_oi.py` 中硬编码的另一历史主力段 **`CZCE.OI905|2018-12-06|2019-04-04`**（`60m`），通过 `load_dual_prewarm_single_segment`（`< 1704067200` 下推）与 `w2a_sealed_triggers_and_w1.parquet` 对拍：**`73 / 73` 笔事件 `ohlc_w128_sha16` 100.0% 精确命中**（同时确认该段在 `d_only_cache` 中同样仅保留 `29 / 73` 笔）。
4. **4 项独立追加对抗探针（`ALL_4_INDEPENDENT_ADVERSARIAL_PROBES_PASSED = True`）**：
   - 注入 `T5` 锁域品种 `GFEX.lc` → I/O 前抛出 `ForbiddenSymbolError`；
   - 注入越界上界 `cutoff_shanghai = 1704067201` → I/O 前抛出 `ForbiddenCutoffError`；
   - 篡改预热首棒 `eval_window_mask[0] = True` → 抛出 `PrewarmMaskViolationError`；
   - 非二进 `tick = 0.2` × `/60` 素因子 3 分母 × `scale_factor = 0.7` 临界测试 + `OBS-02` `int(64)` 伪装 `float(64.0)` 注入 → `OBS-01b` 精确还原 `u = 3/2`（`CLEAN_ADVANCE`），`OBS-02` 精确拦截离散类型伪装。

---

## 3. 新抓出的 7 项缺陷与深层隐患完整剖析（`F-01 ~ F-07`）

### `F-01`（中危 · 确定性缺陷）：已封板 `E00` 存在 `PYTHONHASHSEED` 跨进程重放哈希失配
- **位置**：[calibration_n3_v3.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/work/dual_route_sandbox_v1/src/calibration_n3_v3.py#L415-L429)
- **机理**：`audit_v3a_donor_trace` 在检测到 `len(don_gids) != 1`（`RIBBON_RESLICE_DETECTED`）后，第 424 行执行 `don_gid = next(iter(don_gids))`。因 `don_gids` 是未排序的字符串 `set`，Python 随机哈希种子改变集合迭代首元素：
  - `PYTHONHASHSEED = 1, 2, 4, 5` 时首元素恰好长度相等，输出 `['RIBBON_RESLICE_DETECTED']`；
  - `PYTHONHASHSEED = 3, 6` 时首元素长度不等，额外输出 `['RIBBON_RESLICE_DETECTED', 'UNEQUAL_GROUP_LENGTH_DETECTED']`，导致 `fixtures_evidence.json` 与 `results.json` 的 `fixtures_hash` 改变，`cli.py compare-replay` 退出码为 `2`。云端 Linux 复验仅因随机种子碰巧落在前一组而未触发。
- **修复**：已封板 `work/dual_route_sandbox_v1/` 保持只读不回改；下游继承 `calibration_n3_v3.py` 时将第 424 行改为 `don_gid = sorted(don_gids)[0]`，并在单测中加入多 `PYTHONHASHSEED` 子进程一致性断言。

### `F-02`（高危 · 已触发 `Step 2 INVALID`）：`test_core_v1.py` 静态域依赖分类存在双重漏检
- **位置**：[step1_inventory.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/work/e01_data_bridge_v1/src/step1_inventory.py#L508-L535) 与 [test_core_v1.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/tests/test_core_v1.py#L53-L65)
- **机理**：
  1. Step 1 仅遍历 `name.startswith("test_")` 的函数节点，漏掉类级 `@classmethod def setUpClass(cls)`（无条件调用 `load_pair_data("KQ.i@DCE.p", "240m", "60m", data_cutoff="2026-11-09T15:00:00+08:00")`）。
  2. 即便不看 `setUpClass`，被 Step 1 标为 `PURE_SYNTHETIC_SAFE` 的 12 项测试中，**`test_02, test_10, test_11, test_12, test_13, test_14` 共 6 项在函数体内直接读取了 `self.ds_macro / self.ds_micro / self.prep_macro / self.prep_micro`（真实行情类属性）**，根本不是纯合成测试！真正仅使用局部合成数据的测试函数只有 `test_03, 04, 05, 06, 07, 08`（以及 `test_09` 查表与 `test_15` 字典列表，但均被同类的 `setUpClass` 连坐阻断）。

### `F-03`（中危 · Step 3 潜在静默删数）：`d1` 队列品种与特征键同 `D10` 预裁规则不一致
- **位置**：[INC01_ASSET_AND_COHORT_AUDIT.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/wo_inc01_20261215/INC01_ASSET_AND_COHORT_AUDIT.json#L50-L85) 与 [e01_contracts.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/work/e01_data_bridge_v1/src/e01_contracts.py#L22-L42)
- **机理**：`d1_meta.parquet`（10,490 行）包含 `CZCE.FG`、`CZCE.MA`、`CZCE.OI` 共 3 个品种，且 `d1_features_cache.npz` 含 `B0.npy`（102 列）；但 `DOMESTIC_ALLOWED_10` 仅含 10 个标准品种（不含 `CZCE.FG` 与 `CZCE.MA`），`ALLOWED_NPZ_KEYS` 不含 `B0`。若 Step 3 直接复用 `step2_precrop_a2.py` 批量预裁 `d1`，会静默剔除 `FG/MA` 约 2/3 样本并丢弃 `B0.npy`。

### `F-04`（高危 · 系统性接口失配）：事故暴露源路径纠偏 + 查明 `core_v1` 3 项单测失败与潜在跨夜前视根因
- **位置**：[EXPOSURE_STEP2.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/work/e01_data_bridge_v1/EXPOSURE_STEP2.json#L20)、[data_adapter.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/data_adapter.py#L938-L951)、[timeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/timeline.py#L75-L193)、[data.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/data.py#L290-L304)
- **事实纠偏（事故影响定性）**：`EXPOSURE_STEP2.json` 误写子进程读取了 `market-data/curated/tianqin/`。经查 `data_adapter.py:1014` 与 `:945`，自 `2026-12-09` 切至 `tq-pro-archive` 后，`core_v1.load_bars`（未传 `tail` 参数）实际读取的是 `market-data/tq-pro-archive/session_bars/futures_index/DCE_p/`，且命中了 UI 默认起点过滤 `time >= 2025-07-01`（即实际加载了 **`2025-07-01 .. 2026-11-09` 的 `OOT_2025 + Vault_2026` 指数棒**）。因仅在隔离 `pytest` 子进程内存运行 2 次、零价格/指标输出或落盘、零接触 `d_only_cache` 与 `CZCE.OI`，**无实质信息污染，不影响 `DCE.p` 后续 `< 2024` D 域资格**，但须在 `Rev.2` 暴露账中更正真实源路径。
- **`core_v1` 3 项单测（`test_02 / test_10 / test_14`）失败的真实根因**：
  1. `tq-pro-archive` 的 `240m` 是**跨节拼接的 240 交易分钟棒**（例如 `DCE.p` 每日交易 345 分钟 < 480 分钟，每根 `240m` 棒必跨日夜或隔夜休市，相邻开盘墙钟差第 10 分位为 `35,100 秒 = 585 分钟`），导致 `core_v1.infer_tf_label` 返回 `'585m'` 而非 `'240m'`（`test_02` 败）。
  2. `data_adapter.bars` 无 `tail` 时默认裁掉 `2025-07-01` 前全部历史，使 `core_v1.load_bars` 只拿到 16 个月数据，导致 `Min3_5MA` 分支触发数为 `0`（`test_10` 败）且短窗洗牌均值偏离 `0.1002`（`test_14` 败）。
  3. **关键安全预警**：`core_v1` 的 `load_bars`（`int(b["time"]) + tf_sec <= cutoff_ts`）与 `build_macro_to_micro_map`（`enable_live_tail=True` 时 `sentinel_bar["time"] = open_ts + 14400`）假定 `240m` 在开盘后 4 小时整收盘；但在跨节 `240m` `session_bars` 上，周五 `21:00` 开盘的 `240m` 棒实际要到周一上午才收盘（相差逾 60 小时）！若在 `enable_live_tail=True` 或按 `data_cutoff` 截断时使用 `open_ts + 14400`，会把尚未收盘的跨夜/跨周末 `240m` 棒提前暴露给小周期（前视风险）。此项必须在 `FILL_BRIDGE_G0` / `core_v2` 专项中用真实 `close_ts` 修复！

### `F-05`（高危 · 科学代表性失真）：`Cohort_W2_A2_SB1_MainTF` 旧特征缓存丢失 100% 的 `240m` 与 75.4% 的 `60m`
- **位置**：[extract_features_cpu.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/kaggle_seq/wo_inc01/extract_features_cpu.py#L412) 与 `d_only_cache/` 实测对比
- **实测数据对比**：
  - `w2b_v2_strict_outcomes_A2_D_only.parquet`（完整 D 域 `A2` 母池，`28,963` 行）：**`30m = 17,378`、`60m = 9,065`、`240m = 2,520`**。
  - `Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet`（旧 `w128` 特征缓存 D 域子集，`18,056` 行）：**`30m = 15,827`（保留 91.1%）、`60m = 2,229`（丢失 75.4%！）、`240m = 0`（丢失 100.0%！）**。
  - 试点段 `CZCE.OI105|2020-12-16|2021-04-15`（`60m`）共有 `64` 笔密封 `A2` 事件（实测 `STRICT` 自有棒下 `ATR60 / ATR240 / MA300` 覆盖率均为 `100.0%`），但在 `d_only_cache` 中仅剩 `20` 笔（跨段核验 `CZCE.OI905` 亦仅剩 `29 / 73` 笔）。
- **根因与影响**：`WO-INC-01` 为迁就现已永久退役的 `M3` 编码器，强制要求 `r4_valid_w128 == True`（连续 128 根 `features89` 全有效，叠加长均线预热需单合约段连续约 `488` 根 K 线），把主力驻留期内的 `240m` 100% 筛除、把 `60m` 砍掉四分之三，使所谓“主波段 `A2 (30m+60m+240m)`”退化为 `87.7%` 都是 `30m` 的偏态子集！`E01 Step 3` 与 `E02` 必须显式拆账汇报，严禁把 `18,056` 子集冒充为覆盖 `240m` 的完整 `A2` 结论。

### `F-06`（高危 · 下游 `E02` 运行阻断隐患）：`d_only_cache` 中 `W.npy` 含 `66,658` 个 `NaN`（波及 82.3% 样本）
- **实测数据**：`Cohort_W2_A2_SB1_MainTF_features_D_only.npz` 中 `K_phys / R / S / T` 全部 `0 NaN`，但 `W (18056, 194)` 有 **`39` 列存在 `NaN`（共 `66,658` 个 `NaN`，波及 `14,867 / 18,056 = 82.34%` 的行）**，系 `W1` 194 维中包含 `MA300 / MA600` 长周期均线特征在合约前段缺预热所致。
- **影响**：`LC5-RC2` `P1-07` 与 `E00` `contracts.py:669` / `vol_baselines_b0_b1.py` 均规定**非有限值硬拒（严禁静默填 0）**。若 `E01 Step 3` 不提前产出 `W` 各列的覆盖率表与 `< 60%` `HOLD` 列掩码，`E02` 直接读取 `W` 将立即崩溃或触发 `NaN` 传播。

### `F-07`（中低危 · 工程卫生与隔离细节）：本机 Git 脏工作树 + Pass 1 多投影 `e1_exit_ts`
- **Git 状态**：本机当前 `HEAD` 仍停在 `codex/stop-r2p1-closure-archive @ 3d64a8ec`，而 `E00 / E01` 全部交付物均通过临时索引直接写分支引用并推送，留在本地工作树为大量未跟踪文件（`?? work/...`, `?? handoff/lifecycle_to_batch5_20261216/`）及未提交修改（`M NOW.md`, `M handoff/README.md`），极易在后续切分支或清理时误伤。
- **Pass 1 投影收紧**：`step2_precrop_a2.py:283` 在全表（含 2024 行）Pass 1 中投影了 `13` 列（含 `e1_exit_ts`），虽无收益列，但 `e1_exit_ts - signal_close_ts` 在内存中暴露了 2024 信号的持仓时长；实际上构造 `idx_d` 仅需 `4` 列（`event_uid, symbol, signal_close_ts, outcome_end_ts`），`e1_exit_ts` 移至 Pass 2 `< 1704067200` PyArrow 下推之后再读取截尾即可彻底归零。

---

## 4. 分阶段可落地执行建议（按施工先后排序）

### 第一步：立即签发 `E01 Step 2 Rev.2` 最小同范围修复单（耗时 `< 5` 分钟，0 重跑重资产）
1. **事故裁决与暴露纠偏**：确认 `setUpClass` 意外子进程读取无信息外泄、未污染 `d_only_cache/` 与 `CZCE.OI` 试点，**保留 `DCE.p` 在 `< 2024` D 域的正常研究资格**；在 `EXPOSURE_STEP2_REV2.json` 如实更正底层源为 `tq-pro-archive/session_bars/futures_index/DCE_p/`（`2025-07-01..2026-11-09` 默认窗口）。
2. **仅在 `work/e01_data_bridge_v1/` 执行 3 项最小修改**：
   - **升级静态 AST 扫描器**：同时扫描 `ast.ClassDef` 内的 `setUpClass / setUp / tearDownClass`、模块级 fixture 装饰器，以及测试函数体内对 `self.ds_* / self.prep_*` 的属性引用；将原 `e08_backtest/core_v1/tests/test_core_v1.py` 全部 `17/17` 项正式登记为 `BLOCKED_ALL_17_BY_SETUPCLASS_2025_2026_DEFAULT_WINDOW`。
   - **移除原套件 `pytest` 子进程调用，改用零 I/O 纯函数合成诊断**：在 `work/e01_data_bridge_v1/tests/test_core_v1_pure_functions.py` 编写零文件读取的纯合成夹具，直接验证 `core_v1` 纯逻辑函数（因果对齐、收盘时间排序、`touch_ma` 镜像、带符号均线距离、`turn_sync` 四要素、同棒保本回撤、跳空开盘止损、共享账户风控）；维持 `FILL_BRIDGE_G0 = NOT_SIGNED_DEFERRED_TO_CORE_V2_BRIDGE`。
   - **收紧方案 A 预裁器 Pass 1 至 4 列**：`PASS1_MASK_COLS = ("event_uid", "symbol", "signal_close_ts", "outcome_end_ts")`，`e1_exit_ts` 仅在 Pass 2 下推 `< 1704067200` 后读取并截尾；复用（或重刷校验同一 SHA-256）已洁净的 `A2` `d_only_cache` 与 `CZCE.OI` 单段试点，重新封包 `E01_STEP2_REV2_REVIEW.zip`。

### 第二步：在 `E01 Step 3` 全量 D10 对账中嵌入 3 条前置护栏（直接决定 `E02` 生死）
1. **双母池显式并列对账（解决 `F-05` `240m=0` 盲区）**：
   - `Step 3` 必须对 **`w2b_v2_strict_outcomes` 完整 D10 `< 2024` 母池（如 `A2` 全部 `28,963` 行，含 `240m` `2,520` 行与 `60m` `9,065` 行）** 全量提取 `STRICT_SINGLE_CONTRACT_OWN_BARS` 与 `LEGACY_RATIO_ANCHORED_PREWARM` 下的 `ATR60`、双尺度基线输入 `[tf_oh, log(ATR60/close), log(ATR14/ATR60), native_sl_atr60]`、四态首达路径及退出后路径！
   - 同时输出 `18,056` 行旧特征缓存子集与 `28,963` 行完整母池的逐周期漏配归因表（`exclusions.json`）。这样在 `E02` 中：① 可在**完整 `28,963` 行（含 `240m`）**上无偏检验 `ATR14 -> ATR60` 分母切换与双尺度波动率基线 `R_pure_2scale`；② 在 `18,056` 行子集上检验既有 `S/W/T/K_phys` 特征增量，并诚实标注 `30m+60m (w128 subset, 240m=0)`，绝不混称！
2. **`W` 矩阵 194 列逐列非有限值审计与 `< 60%` `HOLD` 掩码（解决 `F-06` `NaN` 碰撞）**：
   - 在 `Step 3` `coverage.json` 中增加 `feature_matrix_nonfinite_audit`，逐列统计 `d_only_cache` 各特征块的有限值覆盖率与缺失原因（如 `MA600 / MA300` 预热不足），导出确定性的 `e02_eligible_feature_columns.json`（覆盖率 `< 60%` 列标 `HOLD` 隔离；覆盖率 `>= 60%` 但局部缺预热的行按固定规则显式分流或交集评估，严禁隐式填 `0`）。
3. **锁死 `d1` 处置策略与 `E00` 哈希种子补丁（解决 `F-01 / F-03`）**：
   - 明确 `Step 3` 仅预裁标准 `D10` 的 3 个 `W2` 队列（`A2 / A1 / B2`）及 `D10` `60m` 全棒无条件基准 `U`；历史 3 品种 `d1`（含非 `D10` 的 `CZCE.FG / CZCE.MA`）单独标 `LEGACY_BATCH0_OUT_OF_D10_SCOPE` 暂不混入 `D10` 预裁器（若需备查则另用显式 3 品种 + `B0` 键白名单独立归档）。
   - 在 `E02` 接入 `calibration_n3_v3.py` 前先行合入 `sorted(don_gids)[0]` 1 行补丁与向量化 `NumPy/BLAS` 1%（`N=20`）测速。

### 第三步：单列 `FILL_BRIDGE_G0`（`core_v2` `tq-pro-archive` 会话棒适配）独立工程单（解决 `F-04`）
- **时机**：与 `E02–E04 / W20 / U20`（纯行情/世界层，不依赖成交桥）解耦，在开启任何 `A31–A35` 或 `V41` 账户行动层工单之前单独签发。
- **施工要点**：严守 D-53 不改冻结 `e08_backtest/core_v1/`，新建 `core_v2` 成交桥适配层：① 直接消费 `tq-pro-archive` 的物理 `close_ts` 列（废除跨节 `240m` 上的 `open_ts + 14400` 假定，消除 `enable_live_tail` 跨夜未收盘前视隐患）；② `infer_tf_label` 优先读取数据集显式 `canonical_timeframe` 元数据而非墙钟开盘差；③ 显式传历史范围绕开 `data_adapter.py:945` 的 `2025-07-01` UI 截断，并强制锁死 `< 2024-01-01` D10 数据跑通全套 17 项契约单测与 `compute_leg_0t_cost_safe` 逐腿费用对拍。

### 第四步：形态单发单门禁与本地 Git 工作树收口（解决 `F-07` 与补充约定落地）
- 在未来签发 `H20–H21 / W21–W26` 时，将 **“盲 `Y` 过滤后训练折最小非重叠有效波数 `>= N_min`（不足标 `HOLD_SAMPLE_DEPLETION`）”** 与 **“无手绘锚纯代数子题显式豁免表”** 写入施工令模板。
- 经 ZPJ 同意后，在 `Step 2 Rev.2` 签发前执行一次零破坏 Git 收口：基于 `ag/e01-step2-pilot-review` 检出正式本地工作分支（核对工作树与 `8b52c06a` 除 `d_only_cache/` 外零差异），并将 `work/*/d_only_cache/` 与 `work/*/tmp/` 加入 `.git/info/exclude`，消除长期挂在 `3d64a8ec` 脏树上的误操作隐患。

---

## 5. 云端 Gemini 裁决合流与可直接复制的 `E01 Step 2 Rev.2` 正式施工令

### 5.1 云端 Gemini（`8b52c06a`）× 本机深度取证合流要点
1. **双端一致裁决**：锁定 Step 2 v1 为 `INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK`（永久保留 `INC-E01-S2-01`，严禁删改洗白）；保留 `DCE.p` `< 2024-01-01` D 域资格；方案 A（`A2` 三份 `d_only_cache` 文件）与方案 B（`CZCE.OI` `60m` 试点）均为 `CLEAN_VERIFIED_REUSABLE`，**在 Rev.2 中通过 SHA-256 指纹核验直接复用，零重跑原始混合 `local_cache` 预裁**；`FILL_BRIDGE_G0` 维持 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`。
2. **本机额外排雷（防 Rev.2 二次踩坑）**：
   - **导入链隐蔽地雷**：`e08_backtest/core_v1/__init__.py:15` 在包初始化时即导入 `.data`，而 `e08_backtest/core_v1/data.py:31` 顶层无条件执行 `import data_adapter`（注意 Step 2 v1 的 `step2_d_adapter.py:27` 写了 `from e08_backtest.core_v1.timeline import TF_SECONDS`，导入时已隐式加载 `data_adapter`！）。为严格落实云端 Gemini“永久禁止在任何子进程或导入链中触发 `test_core_v1.py` 或 `research-ui/data_adapter.py`”的红线，Rev.2 新模块必须改用本地常量 `TF_SECONDS` 并加装运行时硬断言 `assert "data_adapter" not in sys.modules and "test_core_v1" not in sys.modules`；同时 `work/e01_data_bridge_v1/tests/` 必须保持 100% 纯 Python 标准库（零 `e08_backtest / quant_lib` 导入），确保云端 Linux `x86_64` 解压 zip 后 `unittest discover` 直接通过。
   - **封存原件零覆盖**：Step 1 与 Step 2 v1 已封存源码/清单/压缩包严禁原地修改（一并纳入 `PROTECTED_BEFORE_STEP2_REV2.json`），Rev.2 一律使用新增 `*_rev2*` 文件。
   - **4 项本机实测事实同步入账**：① `INC-E01-S2-01` 真实底层源补注（`data_adapter.py:945,1014` 路由至 `tq-pro-archive` 默认 `>= 2025-07-01` 窗口）；② `A2` 完整母池 `28,963` 行（`30m:17378 / 60m:9065 / 240m:2520`）vs 旧 `w128` 缓存 `18,056` 行（`30m:15827 / 60m:2229 / 240m:0`）差异披露；③ `W.npy` `39` 列 `66,658` 个 `NaN`（波及 `14,867` 行）非有限值账单；④ 为后续 Step 3 其余队列收紧 Pass 1 至 4 列（`event_uid, symbol, signal_close_ts, outcome_end_ts`）并单列 `d1`（含 `CZCE.FG / CZCE.MA / B0`）范围规则。

### 5.2 可直接复制到原对话（`ProjectAI E00 Work Order Execution`）的施工指令

```markdown
# 一、双端独立审计合流裁决（云端 Gemini × 本机独立复验 · E01 Step 2 `8b52c06a`）

1. **正式裁决**：`CONFIRM_STEP2_V1_INVALID_AND_APPROVE_STEP2_REV2_MINIMAL_REMEDIATION`
   - Step 2 v1（`ag/e01-step2-pilot-review` @ `8b52c06aa57fc766f93ed4f6b888c4eb4f3c9db7`，`E01_STEP2_REVIEW.zip` SHA-256 `53e04bf3e5dca769dab2440979d87c0858e0d08489c40c7d0a9dd4fce7bb8e08`）永久锁定为 `INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK`，严禁删除、覆盖或洗白任何 Step 1 / Step 2 v1 已封存文件。
   - `TestCoreV1Spec17.setUpClass` 事故定性为 `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`（编号 `INC-E01-S2-01`）：保留 `DCE.p` 在 `< 2024-01-01` D 域使用资格，但须在 Rev.2、Step 3 及结案 `EXPOSURE` 中永久保留 `INC-E01-S2-01` 暴露记录（注：本机核查 `research-ui/data_adapter.py:945,1014` 确认该调用实际路由至 `market-data/tq-pro-archive/session_bars/futures_index/DCE_p/` 的 `>= 2025-07-01..2026-11-09` 默认窗口，请在 `INC-E01-S2-01` 附注中补充核准该底层路径）。
   - 方案 A（`Cohort_W2_A2_SB1_MainTF` `d_only_cache`）与方案 B（`CZCE.OI` `60m` 单段试点，另经本机跨段盲抽 `CZCE.OI905|2018-12-06|2019-04-04` `73/73` `sha16` 100% 核验通过）核定为 **`CLEAN_VERIFIED_REUSABLE`**。
   - `FILL_BRIDGE_G0` 核定为 **`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`**（独立未签收；未另案建 `core_v2` 适配修复前禁开 `A31–A35 / V41`）。

---

# 二、ZPJ 正式签发指令 · 仅授权执行 E01 Step 2 Rev.2（单次有效，封包即停）

我以 ZPJ 身份确认采纳上述双端审计裁决，现**仅授权你在唯一可写目录 `work/e01_data_bridge_v1/` 内执行 `E01 Step 2 Rev.2` 最小同范围修复**（`[x] Step 1（已签收） / [x] Step 2 Rev.2 / [ ] Step 3（未授权）`）：

## 1. 严格不覆盖与复用边界
1. **保护既有封存物**：将 `E00_REVIEW.zip`、`E01_STEP1_REVIEW.zip`、`E01_STEP2_REVIEW.zip`（`53e04bf3...`）、`ARTIFACT_MANIFEST.json`、`ARTIFACT_MANIFEST_STEP2.json` 及 Step 1 / Step 2 v1 既有源码全部纳入 `PROTECTED_BEFORE_STEP2_REV2.json` 只读锁定，**一律新增 `*_rev2*` 模块与证据文件，不原地改写 v1 文件**。
2. **零重触混合 `local_cache`**：直接按 SHA-256 指纹核验复用本机 `work/e01_data_bridge_v1/d_only_cache/` 已产出的 3 份洁净文件（`Cohort_W2_A2_SB1_MainTF_features_D_only.npz` `ff83d2e7...`、`Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet` `2f2c207b...`、`w2b_v2_strict_outcomes_A2_D_only.parquet` `602843b5...`），**本轮 `0` 次打开 `runs/wo_inc01_20261215/local_cache/`**，不扩任何新队列或新品种（仍仅 `CZCE.OI` `60m` `CZCE.OI105|2020-12-16|2021-04-15`）。

## 2. 必做 4 项工程修复与排雷
1. **升级 AST 域依赖扫描器 + 斩断 `data_adapter` 隐式导入链（关键排雷）**：
   - 升级静态 AST 扫描器递归遍历 `ast.ClassDef` 的 `setUpClass / setUp / tearDownClass`、模块夹具及测试函数体内对 `self.ds_* / self.prep_*` 类属性的污染传播（核实 `test_02, 10, 11, 12, 13, 14` 均读取 `self.ds_*/self.prep_*`），将 `e08_backtest/core_v1/tests/test_core_v1.py` 全部 `17/17` 项锁定为 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA`。
   - **排雷警告**：`e08_backtest/core_v1/__init__.py` 顶层导入 `.data`，而 `data.py:31` 顶层无条件执行 `import data_adapter`！（v1 的 `step2_d_adapter.py:27` `from e08_backtest.core_v1.timeline import TF_SECONDS` 实际触发了包顶层导入 `data_adapter`）。在 Rev.2 代码中**严禁出现任何 `import e08_backtest...`、`test_core_v1` 或 `data_adapter` 导入/子进程调用**（`TF_SECONDS` 改用 `work/e01_data_bridge_v1/src/` 内置纯标准库常量），并在 Rev.2 运行结束前硬断言 `"data_adapter" not in sys.modules and "e08_backtest.core_v1.data" not in sys.modules and "test_core_v1" not in sys.modules`，把结果写入审计 JSON。
2. **纯标准库零外部 I/O 合成桥接契约测试（确保云端 Linux 干净解压可跑）**：
   - 在 `work/e01_data_bridge_v1/src/` 与 `tests/test_e01_step2_rev2_contracts.py` 内仅用**纯 Python 标准库 + 内存合成数据（零磁盘 I/O、零 `e08_backtest`/`quant_lib` 依赖）**实现并测试 E01 所需的桥接纯函数契约：`0t/1t/2t` 逐腿成本与 `0t` 预设陷阱隔离、混周期按物理 `close_ts` 排序、跳空越过止损按开盘成交、同棒先达保本再回撤离场、多空镜像对称；
   - 在 `fill_bridge_g0_step2_rev2_audit.json` 如实登记原 `test_core_v1.py` `17/17` 类级锁阻断及 `test_02 ('585m'!='240m') / test_10 / test_14` 三项现役源待修项，维持 `FILL_BRIDGE_G0 = BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`。
3. **收紧 Step 3 预裁器 Pass 1 列投影契约 + 预登记 3 项本机实测数据事实（供 Step 3 衔接）**：
   - 在 Rev.2 合约中将面向后续 Step 3 队列的 Pass 1 掩码投影列收紧为仅 `("event_uid", "symbol", "signal_close_ts", "outcome_end_ts")` 4 列（禁止在 Pass 1 投影 `e1_exit_ts`，改在 Pass 2 `< 1704067200` 下推后再读取截尾），并用纯合成夹具单测覆盖；同时登记 `d1` 含非 `D10` 品种（`CZCE.FG / CZCE.MA`）与 `B0.npy` 键的 Step 3 范围提醒。
   - 对已复用的 `A2` `d_only_cache` 做只读统计并在 `REPORT_STEP2_REV2.md` 如实披露两项下游关键事实：① `w2b_v2_strict_outcomes_A2_D_only`（`28,963` 行：`30m=17,378 / 60m=9,065 / 240m=2,520`）vs 旧 `w128` 特征缓存 `meta_D_only`（`18,056` 行：`30m=15,827 / 60m=2,229 / 240m=0`）的周期覆盖差；② `features_D_only.npz` 中 `K_phys/R/S/T` `0 NaN`、`W (18056×194)` 含 `39` 列 `66,658` 个 `NaN`（波及 `14,867` 行）的非有限值清单，明确转入 Step 3 全量覆盖率与 `< 60%` `HOLD` 门处理；另登记 `OBS-03`（已封板 `E00` `calibration_n3_v3.py:424` `next(iter(don_gids))` 保持原包只读不动，转入 `E02` 继承时改为 `sorted(don_gids)[0]`）。
4. **继承 `INC-E01-S2-01` 暴露账与防篡改封包**：
   - `EXPOSURE_STEP2_REV2.json` 显式继承 `INC-E01-S2-01` 历史记录并标明 `rev2_new_locked_domain_exposure: false`、`local_cache_reopened_count: 0`；
   - 最高允许工程结论：`E01_PILOT_PASS`（附 `CALIBRATION_NOT_RUN`、`FILL_BRIDGE_G0 = BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`、`HISTORICAL_INCIDENT_RECORDED = INC-E01-S2-01`、`PENDING_INDEPENDENT_REVIEW`）；
   - 生成脱敏 `E01_STEP2_REV2_REVIEW.zip`（零 `.parquet/.npz/.npy/.pt`、零 `d_only_cache/`、零个人路径、零符号链接；独立校验器与防篡改/防抹除 `INC-E01-S2-01` 反测全过），提交推送至新分支 `ag/e01-step2-rev2-pilot-review`，附复跑命令与 `togemini` 复验提示词后**立即停机，严禁进入 Step 3**。
```

