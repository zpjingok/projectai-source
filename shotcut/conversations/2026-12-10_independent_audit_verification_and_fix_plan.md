# 2026-12-10 量化底座与项目规约独立审计复核及分级修复方案

> **复核基准**：`main` 提交 `f6a4561c`（含本地工作区未提交改动审查）
> **复核结论**：外部审计总裁决**成立（阶段 2 蒸馏引擎当前产出不可信）**。`P-01` 至 `P-14` 共 14 项指控**全部属实**（其中 `P-03`、`P-11`、`P-12` 经本地实测补充了精确细节与修正方案）；另查出工作区未提交改动存在 1 处新断链，并就地核清了原审计第 4 节无法判断的全部 3 项本地事项。
> **当前动作**：仅做只读代码核验、动态复现与本地库取证，**未修改任何业务代码、规约文件或回测配置**，待 ZPJ 拍板后按波次实施修复。

---

## 一、14 项指控逐条实证复核表

| 编号 | 严重度 | 核验状态 | 源码核实与本地动态复现证据 | 备注 / 实测修正 |
| :--- | :---: | :---: | :--- | :--- |
| **P-01** | 高 | **完全属实** | [strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1689-L1736)：已计算 `wrc_verdict`，但 `L1732` 选模条件完全未检查 `wrc_verdict.gate_passed`。实测随机白噪声（`N=40`）：`gate_passed=False`（`hansen_spa_p=0.1791`），仍选出规则 `f10 <= 0.806`。 | 修复必须将 WRC/SPA 门接入最终放行硬锁，未过门强制退回 `noop`。 |
| **P-02** | 高 | **完全属实** | [strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1724-L1730)、[`L2154-L2188`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L2154-L2188)、[`L2246-L2248`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L2246-L2248)、[`L2292-L2293`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L2292-L2293)、[`L2385`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L2385)。实测固定 `2023–2024` 不动、仅改动 `2016–2022` 盲测收益，L2 选模结果从 `L2_NO_OP_KEEP_ALL` 直接翻转为 `L2_1D_f4_le_q80`。 | 3 处盲测窥探路径全部真实存在，L4 独立盲测声明失真。 |
| **P-03** | 高 | **完全属实（补充细节）** | [seed_fast_query.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py#L3326-L3335)、[strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1449-L1455)、[`L1729`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1729)。带黄金样本跑阶段 1 时开指数+MT4，阶段 2 切回国内单合约并关闭 MT4；`wt_tot==0` 时 `wt_rate=None`，`L1729` 直接放行 `passes_wt=True`。 | 补充：国内品种 `_make_native_signal_id` 会将指数与主力合约规范化为同一品种前缀，**仅当两者同根 K 线同时触发时才碰巧匹配**；凡 MT4 标注或指数/主力合约错棒未触发者全部失配。另查出工作区未提交改动引入新断链（见第二节）。 |
| **P-04** | 高 | **完全属实** | [strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1843-L1891)、[`L2045-L2053`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L2045-L2053)、[`L2334-L2338`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L2334-L2338)、[seed_fast_query.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py#L1508)。实测合成数据 `best_k_star=8`，`combined_scratch_split50_cusum` 仍直接返回写死 `k=3` 的预计算结果。 | L3 选出 `k*` 在组合模式与 L4 盲测中完全未生效。 |
| **P-05** | 高 | **完全属实** | [strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1199-L1207)。实测 `SHFE.sp2105` 与 `SHFE.sp2405`（相隔 3 年）均在各自 `bar_idx=100` 触发信号：`n_same_fms_scanned=2`，去重后 `n_after_causal_non_overlap=1`，跨年有效信号被误删。 | 去重键漏了合约标识或未使用真实时间差。 |
| **P-06** | 高 | **完全属实** | [strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1473-L1491)、[`L1589-L1600`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1589-L1600)、[`L1653-L1680`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1653-L1680)。Top-6 特征筛选在 CV 折外用全开发集完成；`purge=1` 仅按数组索引隔 1 笔，未按持仓平仓时间戳清重叠；深度 2 树保留多个非负叶节点等价于布尔 `OR`，违背宪法铁律 5。 | 需将特征筛选移入折内、按持仓时间区间做真实 Purge、删除深度 2 树候选。 |
| **P-07** | 高 | **完全属实** | [seed_fast_query.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py#L2404-L2406)、[`L2471-L2472`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py#L2471-L2472)（因未提交改动行号下移约 11 行）。`base_h_means` 写死 `{h: 0.0}`，所谓 `delta_edge_r` 实为原始均值；阶段 1 队列里的 `futures_index` 在阶段 2 被直接跳过。 | 样本通道超额收益报表失真且样本量塌缩。 |
| **P-08** | 中 | **完全属实** | [strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L125)、[`L1174-L1215`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1174-L1215)、[live_bar_window_scanner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/live_bar_window_scanner.py#L16-L19)、[`L113-L117`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/live_bar_window_scanner.py#L113-L117)、[`L865-L867`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/live_bar_window_scanner.py#L865-L867)。`MIN_SAMPLES_FOR_LEARNED_FEATURE_WEIGHTS=30` 定义后全文件 0 引用；样本通道硬编码 `[1.3, 1.0, 0.7]` 阶梯权重且无 Core-4；策略通道用多锚点均值做硬门与单质心。 | 多锚点取均值会导致异构样本互相湮灭（例如 `+1` 与 `-1` 平均为 `0`）。 |
| **P-09** | 中→高 | **完全属实** | [live_bar_window_scanner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/live_bar_window_scanner.py#L850-L861)、[`L931-L935`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/live_bar_window_scanner.py#L931-L935)；[strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L899-L999)、[`L1165-L1173`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1165-L1173)；[seed_fast_query.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py#L3154-L3208)。① `ATR<=0` 回退取了整条序列含未来棒中位数；② `U_X` 全期分布跨期排分位；③ 种子加载未拦 `>=2025` 样本。 | **高发风险**：当前 `2026-12-10` 纪要中正准备把 3 张 `2026-12-07` 实盘卡喂入蒸馏流程，若带入 `<=2024` 阶段 2 必过锁将直接破坏 Split v2 隔离。 |
| **P-10** | 中 | **完全属实** | [seed_fast_query.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py#L1572-L1601)、[strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L2135-L2142)。`cum_mfe` 在触及 `-1R` 止损后未截断继续累加，先止损后 V 反的死单会被误判为“好单”。 | 修复须在触及 `-1R` 止损棒后冻结 `cum_mfe`。 |
| **P-11** | 中 | **属实（本地实测修正偏差）** | [data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L46-L56)、[live_bar_window_scanner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/live_bar_window_scanner.py#L290)、[`L463-L465`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/live_bar_window_scanner.py#L463-L465)、[wrc_ledger_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/wrc_ledger_gate.py#L84)。 | **本地实测修正**：MT4 服务器时钟实为 `UTC+1`（冬）/ `UTC+2`（夏），并非 `UTC+0`（详见第三节）。国内外截点冬季实差 `7` 小时（而非 `8` 小时），若按原建议硬减 `28800` 秒会早切 `1` 小时。WRC `ts // 86400` 劈裂夜盘属实。 |
| **P-12** | 中 | **完全属实（补充实测）** | [strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L223)、[`L372`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L372)、[`L597-L606`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L597-L606)、[`L804-L808`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L804-L808)、[`L2102-L2104`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L2102-L2104)。① `L223` `fms[0]<=10` 导致 `20-35-50` 错读 `POOL_35_50_60`；② `S-B1_StepBE_W25` `exit_scheme="step_lock"` 被无视，强跑 `wide_trail_3p`；③ 纯文本 `tok in src_txt` 会匹配注释。 | 补充实测：当前 `shadow_strategy_ledger.py` 暂未包含其余 7 个 FSM token，目前 `S-B1_StepBE_W25` 实际挂载为 4 个 Core-4（未顶满 6 个），但源码子串误匹配仍是确定隐患。 |
| **P-13** | 中 | **完全属实** | [strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L1912-L1936)、[`L2108-L2122`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py#L2108-L2122)。未做同品种持仓期独立事件去重；报告缺失最长回撤持续期、真止损率与平均穿损、剔除 Top 2 品种后净 R 与 15 品种中位数。 | 违背 `AGENTS.md` 必报 7 项铁律。 |
| **P-14** | 低→中 | **完全属实** | [seed_fast_query.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py#L1093-L1126)、[`L1326`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py#L1326)、[`L3366-L3397`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py#L3366-L3397)；[test_sop_v31_evolution.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py#L1597-L1703)。实测向 `assert_stage1_zero_pnl_and_veto` 传入 `{"note": "历史净R=+2.50R, 胜率=65%"}` 零报错通过；`UT-V21-09` 确为假阳性测试。 | 需补齐 JSON 字符串盈亏词/正则扫描，并替换/追加 3 个硬对抗单测。 |

---

## 二、工作区额外发现（外部审计基于 GitHub `f6a4561` 未能看到）

1. **未提交改动在样本通道引入新断链**：本地工作区对 [seed_fast_query.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py#L2246-L2263) 的未提交修改为兼容工作台看图，将阶段 1 队列中真实合约的 `contract_id` 覆写为 `tianqin:KQ.i@<EXCH>.<SYM>`、把真实合约移入 `source_contract_id`，并清洗了 `signal_id`。但 `run_stage2_dissect`（[`L2393`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py#L2393)）仍只读 `contract_id`，未优先读 `source_contract_id`，导致进入阶段 2 时精确键查找失效并退化为不精确回退。
2. **`NOW.md` 另一处文档失真**：[NOW.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md#L14) 称当前仅挂载 4 席纯净白盒（`wb_swing_box_breakout_60_120` 等），但对应的 4 个 `.py` 策略文件已在本地迁入 `live_monitor/incubator/strategies/_archive/2026-12-09_wb_decommissioned/`，活跃目录中仅剩旧 `cand_*` 策略与状态 `.json`。

---

## 三、原报告第 4 节“无法判断的 3 项事项”本地就地核查结果

1. **MT4 本地数据库真实服务器时区（已核清）**
   - 取证对象：`market-data/curated/mt4/live-bars/closed_bars.sqlite3`（表 `canonical_bars`，来源 `mt4_ea / mt4_hst_import / mt4_hst_recovery`）。
   - 用美国非农数据公布时刻（08:30 纽约时间）精确定位：
     - 冬季 `2024-12-06`（真实 `13:30 UTC`）：`XAUUSD` M5/M15 最大波动脉冲出现在 **`14:30:00` 服务器时间**（振幅 `12.38`）→ 服务器冬季为 **`UTC+1`（CET）**。
     - 夏季 `2024-07-05`（真实 `12:30 UTC`）：`XAUUSD` M15 最大波动脉冲同样出现在 **`14:30:00` 服务器时间**（振幅 `32.06`）→ 服务器夏季为 **`UTC+2`（CEST）**。
     - 冬夏周五收盘均在 `22:00–23:00`（`23:00` 收市 = 纽约 `17:00`，恒定为纽约时间 `+6` 小时）。
   - 对 `2025` 截点的真实影响：`2024-12-31`（冬季 `UTC+1`）最后一根 `M5` 棒为 `2024-12-31 22:30:00`（对应 `21:30 UTC` = **北京时间 `2025-01-01 05:30:00`**），`2025-01-01` 全天休市（0 根棒），`2025-01-02 00:25:00` 重开。因此 `MT4_2025_START_UTC = 1735689600` 实际放行了北京时间 `2025-01-01 00:00–05:30` 共 `5.5` 小时行情（仍是 UTC/纽约口径的 `2024-12-31`），且跨市场时间轴与国内 `UTC+8` 墙钟存在冬季 `7` 小时 / 夏季 `6` 小时错位。修复应按真实时区映射统一换算，不能机械减 `28800` 秒。

2. **`runs/evolution_ledger.jsonl` 真实累计试次（已核清）**
   - 文件存在（[evolution_ledger.jsonl](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/evolution_ledger.jsonl)），当前共 **`10` 条记录**（`cumulative_trials=10`，`0` 条通过，`10` 条拒绝，时间跨度 `2026-12-08` 至 `2026-12-09`）。
   - **确有漏记账**：根据 [2026-12-10_sb1w25_stage1_labels_and_process_violation.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-10_sb1w25_stage1_labels_and_process_violation.md#L20-L21)，此前 4 个违规临时脚本内测试的 **15 个临场特征**均未写入 `runs/evolution_ledger.jsonl`，导致多重检验惩罚低估历史试次。同时 `wrc_ledger_gate.py:29` 硬编码本机绝对路径属实，应改为基于 `PROJECT_ROOT` 的相对路径。

3. **外部老策略入场信号前视检查（已抽测）**
   - 对 `S-B1_StepBE_W25` / `S-B1_Intra`（[shadow_strategy_ledger.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_strategy_ledger.py#L911-L1104)）及 `live_monitor/incubator/strategies/`（含 `_archive/2026-12-09_pre_protianqin_cutover/` 与 `_archive/2026-12-09_wb_decommissioned/`）全部 23 个策略脚本执行前缀不变性测试（大幅篡改截点 `t=220/240` 之后的未来 OHLC，检查截点及之前信号是否完全一致）：
     - 触发信号的策略（`S-B1` 原生 5 笔 / `W25` 1 笔、`cand_cascade_v2_fs3_core` 2 笔、`cand_cascade_v2_p3_fs3_swing` 2 笔、`cand_highwr_evo3_ds4` 1 笔、`cand_highwr_routed_v2` 4 笔、`cand_orbit2035_lead_reentry` 5 笔、`exit_parabolic_danger_k_v1` 10 笔、`regime_multi_ma_s_v3` 1 笔）**全部 100% 前缀不变（未发现前视）**。
     - 其余 16 个策略（含 4 个已下线 `wb_*.py` 及部分 `cand_scurve_*`）在随机合成序列上未触发信号（`n=0`），若后续对其启动蒸馏，需在真实 `<=2024` 行情切片上补跑一次前缀不变性单测。

---

## 四、分级修复方案（按波次隔离风险，先止血再补强）

### 波次 1（P0 止血：消除盲测泄露、死参数与静默失效，覆盖 `P-01 ~ P-07` + 工作区新断链）
1. **接通 WRC/SPA 门并彻底隔离 `2016–2022` 盲测集（`P-01, P-02, P-06`）**
   - `_fit_l2_whitebox_filter` 严禁接收 `X_all / r2_all`；肥尾留存、标签审计、特征相关性排序全部严格限制在 `2023–2024` 开发集内，且特征 Top-K 筛选移入 CV 折内；
   - `wrc_verdict.gate_passed == False` 时硬性退回 `noop_rule`；
   - `n_dev < 8`（L2）或 `< 4`（L3）时直接返回 `noop` / `original_exit` 并标 `parameters_frozen_from_dev_2023_2024: False`（禁止静默回退全集）；
   - `--diagnose-all-fsms` 晋级体检严格限制在 `dev_2023_2024` 上计算；
   - CV `purge` 改为按持仓平仓时间戳 `train.exit_ts >= val.open_ts` 剔除真实重叠单；删除 `tree_depth2` 候选，只保留单特征单调阈值（符合宪法铁律 5）。
2. **修复 L3 `best_k_star` 死参数（`P-04`）**
   - 在 `dev` 选出 `best_k` 后，对入围交易以 `scratch_k_star=best_k` 重算 `combined_scratch_split50_cusum`（或按 `SCRATCH_K_GRID` 分别缓存组合离场），确保 L3 与 L4 真正执行选出的 `k*`。
3. **修复跨合约 `bar_idx` 去重碰撞与 Stage 1→2 标签/合约断链（`P-03, P-05` + 未提交改动断链）**
   - `generate_native_stage1_alignment_queue` 去重键改为 `(contract_id, timeframe, direction)` 或按时间戳差 `abs(open_ts - ts0) < 12 * tf_sec` 去重；
   - Stage 2 若 `signal_labels` 非空但 `would_take` 匹配数为 `0` 或匹配率 `< 50%`，直接报错阻断，禁止 `wt_rate is None` 静默放行；并提供 `(symbol, timeframe, open_ts ± 1 bar, direction)` 指数→主力单合约标签桥接；
   - `run_stage2_dissect` 优先读取 `source_contract_id`，修复工作区未提交改动的合约查表断链。
4. **修复样本通道零基准与指数孪生丢弃（`P-07`）**
   - `_evaluate_dissection_panels` 接入同品种同周期非重叠随机时间锚基准收益（或无基准时显式标 `baseline_status="uncomputed"` 而非伪造 `0.0` 超额）；
   - `stage1-align` 输出供 `stage2-dissect` 评估的国内队列统一映射到真实主力单合约并保留 `source_contract_id`。

### 波次 2（P1 统计、时区与防前视净化，覆盖 `P-08 ~ P-13`）
1. **消除 3 处前视与好单假阳性（`P-09, P-10`）**
   - `live_bar_window_scanner.py:934` 改为前缀因果中位数 `atr[:bar_idx+1]`（或逐棒前向填充）；
   - 阶段 2（`stage2-dissect` / `distill-strategy --stage stage2`）硬拦 `>= 2025-01-01` 锚点样本进入 L2 必过锁（`>=2025` 实盘卡仅允许用于阶段 1 形态检索对齐）；
   - `U_X` 改为仅基于 `dev_2023_2024` 拟合分位映射或因果滚动历史分位；
   - `_simulate_single_event_all_exits` 计算好单/废单 `mfe_r` 时，触及 `-1R` 初始止损棒后立即停止累加 `cum_mfe`。
2. **统一等权检索、修正 FSM 挂载与尺标 Bug、尊重老策略离场（`P-08, P-12`）**
   - 删除 `[1.3, 1.0, 0.7]` 阶梯权重与多锚点均值硬门 `H-Sign1/2`，多锚点改用“到最近单个黄金样本的最小等权距离”；清理未引用的 `MIN_SAMPLES_FOR_LEARNED_FEATURE_WEIGHTS` 或真正接线；
   - `resolve_mounted_fsm_ids` 改用 `ast.parse` 仅扫描 `Import / ImportFrom` 并拦截同源 v1；修正 `_eval_fsm_trend_youth:223` 为 `fms[0] <= 20`；L0 按 `adapter.exit_scheme` 读取对应离场列。
3. **补齐宪法必报 7 项、独立事件去重、无量纲摩擦分层与时区对齐（`P-11, P-13, C.9`）**
   - L0 入口增加同品种同向持仓期去重；报告补齐最长回撤持续期、真止损率与平均穿损、剔除 Top 2 品种净 R、15 品种中位数及显式自由参数账本；
   - 摩擦分层由固定跳数 `16/10` 升级为基于 `cost / R_struct`（成本占比）的无量纲分层；
   - 按实测 MT4 `UTC+1/+2` 时区修正跨市场时间对齐；`wrc_ledger_gate.py` 改相对路径并用国内期货交易日归属（`+3h` 令 `21:00` 归次日）替代 `ts // 86400`。

### 波次 3（P2 安全门、对抗单测与规约瘦身，覆盖 `P-14, D.12` + 账本补记）
1. **加固零盈亏门与 3 个硬对抗单测（`P-14`）**
   - `assert_stage1_zero_pnl_and_veto` 同步扫描 JSON 内所有字符串值的盈亏词与 `\b[+-]?\d+\.\d+R\b`；`fast-triage` 增加显式防误触确认标志；
   - 落地审计建议的 3 个对抗单测（WRC 否决强制退 `noop` + 黄金锚点诱饵拦截；盲测集收益反转比特级不变性；跨合约同 `bar_idx` 保留 + 阶段 1→2 标签失配阻断）。
2. **三份规约瘦身与历史补记（`D.12`）**
   - 清理 `AGENTS.md` 旧 `curated/tianqin` 路径、删除 `NOW.md` 过时 Step 2 / DEPRECATED 正面结论及已下线白盒误述；
   - 收紧 `AGENTS.md` 与 `SOP` 中“CLI 缺能力直接改 CLI / 偏离写一句理由”两处开口条款，在 SOP 内用 1 行补齐 F1/F2/F3 硬阈值，并明确 `>=2025` 实盘卡仅限阶段 1；
   - 将 `2026-12-10` 违规测试的 15 个临场特征以 `status="abandoned_unlogged_backfill"` 补记入 `runs/evolution_ledger.jsonl`（保持多重检验累计试次诚实记账）。


---

## 六、Wave 1（高危止血：P-01 ~ P-07 + 未提交改动断链）落地与验证记录（2026-12-10）

### 1. 修改文件清单（仅 3 个文件，未触碰实盘配置/宪法/主干提交）
- `quant_lib/self_learner/phase3_atlas/seed_fast_query.py`（`+376/-...`，核心改动覆盖 P-04 后端、P-07 与未提交改动断链）
- `quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py`（核心改动覆盖 P-01、P-02、P-03、P-04、P-05、P-06）
- `quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py`（新增 3 项硬核对抗单测 `UT-V21-10`、`UT-V21-11`、`UT-V21-12`）

### 2. 逐项修复核对表

| 编号 | 修复内容与落盘位置 | 对抗验证覆盖 |
| :--- | :--- | :--- |
| **P-01** | `strategy_native_distiller.py::_fit_l2_whitebox_filter`：将 `wrc_verdict.gate_passed` 接入 L2 选模硬锁，未过门一律强制退回保留全部入场；若最高 OOF 候选被黄金锚点/人工标注/肥尾护栏拦截、改选次优规则，额外对次优规则单验 WRC/SPA，防噪声搭便车；台账 `f3_pass` 同步受 WRC 硬门约束。 | `UT-V21-10` Part A/B（白噪声必退回无过滤；锚点诱饵过 WRC 时拦截诱饵且保 2/2 黄金锚点；撤去锚点冲突时正面通过） |
| **P-02** | `strategy_native_distiller.py`：① L2 `_fit_l2_whitebox_filter` 彻底屏蔽 `r2_all`，前 5% 肥尾留存仅在 `2023-2024` 开发集计算；② L1 FSM 单兵体检与 `--diagnose-all-fsms` 替补晋级及 `>=10 tick` 开关严格限定 `2023-2024`；③ 开发集不足 8 笔（L2）或不足 4 笔（L3）时禁止退化到 `2016-2024` 全集拟合，直接冻结为空过滤/原离场并在 L4 如实标记 `parameters_frozen_from_dev_2023_2024=False`。 | `UT-V21-11` Part A/B（极端翻转 `2016-2022` 行情与肥尾收益，L1/L2/L3 冻结输出逐位完全一致；开发集不足 8 笔时诚实报 `False` 且不回退全集） |
| **P-03** | `strategy_native_distiller.py` + `seed_fast_query.py`：新增 `Stage2LabelBridgeError`（CLI 退出码 `5`）与 `_bridge_stage1_labels_to_native_trades`（精确匹配优先 + 国内品种 `(symbol, timeframe, open_ts ± 1*tf_sec, direction)` 一对一桥接，不重复计数）；提供非空“会做”标注时若匹配数为 `0` 或匹配率 `< 50%`，L2 硬拦截且阶段 2 直接报错阻断。 | `UT-V21-12` Part B（0 匹配 MT4 标注在 L2 与阶段 2 双重硬拦截；错 1 棒的国内指数标注成功桥接至主力单合约并执行 `>=80%` 留存护栏） |
| **P-04** | `seed_fast_query.py::_simulate_single_event_all_exits` 预计算全网格 `k in (1,2,3,4,5,6,8)` 的 `combined_k_table`；`strategy_native_distiller.py::_evaluate_l3_knife2` 在 `2023-2024` 开发集上同时对纯快割与组合离场寻优 `best_k_scratch` / `best_k_combined` 并将生效 `best_k_star` 写入 L3 与 L4 `_eval_l4_segment`。 | `UT-V21-11` Part C（构造第 3 棒回撤 `-0.5R` 后拉升再回落走势，验证 `k=3` 亏钱、`k!=3` 胜出，L3 选定组合离场与实际净 R 均严格按 `best_k_star` 执行） |
| **P-05** | `strategy_native_distiller.py::generate_native_stage1_alignment_queue`：信号附带 `source_contract_id` 与 `tf_seconds`；12 棒去重改为「同合约 `bar_idx` 去重 + 同品种跨合约真实时间戳 `12 * tf_seconds` 去重」双轨，根除跨年同号误删。 | `UT-V21-12` Part A（2021 与 2024 纸浆同在 `bar_idx=100` 触发时两笔均保留；同日双合约重叠加单仍正常去重 2->1） |
| **P-06** | `strategy_native_distiller.py::_purged_cv_eval_rule` & `_fit_l2_whitebox_filter`：① 删除折外全集相关性 Top-6 预筛，确定性遍历全部非零方差特征；② 按真实持仓区间 `[entry_ts, exit_ts]` 清洗与验证折时间重叠的训练单；③ 彻底移除违反铁律 5 的深度 2 树候选，仅保留单特征单调阈值。 | `UT-V21-10` Part C（XOR 两角数据绝不产出深度 2 树；连续重叠持仓验证折外时间清洗生效） |
| **P-07 + 未提交断链** | `seed_fast_query.py::_evaluate_dissection_panels`：① 优先读取 `source_contract_id` 修复工作台指数映射改写 `contract_id` 导致的断链；② 国内 `futures_index` 孪生单按 `±1 * tf_seconds` 桥接至真实主力单合约并记账 `index_bridged_to_contract_count`；③ 面板 1 基准由硬编码 `0.0` 升级为同品种同周期同方向非重叠分层基准，输出真实 `baseline_mean_r` 与 `delta_edge_r`。 | `UT-V21-12` Part C（强趋势牛市混合指数孪生单 + 工作台改写卡片，10/10 全部落到真实单合约，面板 1 基准 `> 0.2R` 且超额 R 与均值差完全对齐） |

### 3. 单测执行记录
1. **核心回归 + 新增对抗单测（16 项全过）**：
   - 命令：`.venv/bin/python -m unittest quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py quant_lib/self_learner/phase3_atlas/tests/test_seed_fast_query.py -v`
   - 结果：`Ran 16 tests in 9.779s — OK`（原有 13 项 0 回归 + 新增 `UT-V21-10 / UT-V21-11 / UT-V21-12` 全部通过）。
2. **整包 `quant_lib/self_learner` 扫测（62 项）**：
   - 结果：`58/62` 通过；其余 4 项均为本次改动前的历史遗留失败（`test_fsm_runner_stop_dissector.py` 的 `test_19` 调用已废止的 `pre2025_fast_cache.npz`、`test_16/17` 命中新归档合约 `DCE.p2705`；`test_v60_atlas.py` 的 `test_ut04` 预期旧手工样本数 `3` 与现有 `2` 不符），与 Wave 1 改动无关。

---

## 七、Wave 2（底座口径与前视修复：P-08 ~ P-13 + C.9）落地与验证记录（2026-12-10）

### 1. 修改文件清单（7 个生产文件 + 1 个单测文件，未改动实盘配置/宪法/主干提交）
- `quant_lib/self_learner/data_guard.py`（`P-11`：新增北京口径 MT4 服务器截点 `MT4_2025_START_BEIJING_SERVER_TS = 1735664400`，保留 `MT4_2025_START_UTC` 兼容旧弹匣单测）
- `quant_lib/self_learner/phase3_relay/compound_objective.py`（`P-11`：`assert_pre2025_boundary(is_mt4=True)` 切至 `MT4_2025_START_BEIJING_SERVER_TS`）
- `quant_lib/self_learner/phase3_relay/wrc_ledger_gate.py`（`P-11`：清除硬编码 macOS 绝对路径改为 `PROJECT_ROOT / "runs" / "evolution_ledger.jsonl"`；日度聚合适配国内夜盘 `+3h` 与 MT4 `+1h` 交易日切换）
- `quant_lib/self_learner/phase3_atlas/sample_atlas.py`（`P-11`：`assert_no_post_2024_timestamps` 默认 MT4 截点切至 `MT4_2025_START_BEIJING_SERVER_TS`）
- `quant_lib/self_learner/phase3_atlas/live_bar_window_scanner.py`（`P-08` 取消 `[1.3, 1.0, 0.7]` 阶梯魔数权重改为严格等权 `1/18`；`P-09 ①` 奇异 `ATR<=0` 棒改严格因果向前填充、消除未来中位数偷看；`P-11` SQL 与校验截点切至 `MT4_2025_START_BEIJING_SERVER_TS`）
- `quant_lib/self_learner/phase3_atlas/seed_fast_query.py`（`C.9` 无量纲摩擦分层 `cost_1t_r <= 0.08 / <= 0.15 / > 0.15`；`P-10` 触及 `-1R` 止损后冻结 `cum_mfe` 防 V 反死单误标好单；`P-09 ③` `run_stage2_dissect` 与 `run_fast_triage` 硬拦截 `>= 2025` 种子）
- `quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py`（`P-08` 等权最近单个黄金锚点 `min_k d(x, a_k)`、接线 `MIN_SAMPLES_FOR_LEARNED_FEATURE_WEIGHTS=30`、删均值质心与 `H-Sign1/2` 硬门槛；`P-09 ②③` Fenwick 树严格因果历史前缀分位数距离、`>=2025` 实盘卡仅限阶段 1 看图并在阶段 2 抛 `LeakageGuardError`；`P-12` 修正 `20-35-50` 尺标映射、`ast.parse` 仅认真实 import、L0/L3/L4 按策略原生 `exit_scheme` 执行；`P-13 + C.9` 同品种同方向持仓期独立事件去重、补齐宪法必报 7 项与自由参数账本、L1/L4 切至无量纲 `Tier-C` 过滤）
- `quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py`（调整 `UT-V21-07` 合成长度 `450 -> 650` 以在真实独立事件去重后仍满足 `> 40` 独立笔数并新增去重断言；新增 3 项 Wave 2 硬核对抗单测 `UT-V21-13`、`UT-V21-14`、`UT-V21-15`）

### 2. 逐项修复核对表

| 编号 | 修复内容与落盘位置 | 对抗验证覆盖 |
| :--- | :--- | :--- |
| **P-08** | `live_bar_window_scanner.py::_WIDE_18_WEIGHTS` 改为 `1/18` 严格等权；`strategy_native_distiller.py::generate_native_stage1_alignment_queue` 接线 `MIN_SAMPLES_FOR_LEARNED_FEATURE_WEIGHTS=30`、取消多锚点均值质心与均值 `H-Sign1/2` 硬门槛及 `0.70/0.30` / `0.50/0.35/0.15` 魔数权重，改为对各冻结模块等权计算到最近单个黄金样本的最小距离 `min_k d(x, a_k)`。 | `UT-V21-13` Part A/D（验证权重严格 `1/18`；投喂异构双锚点时两类形态均不被均值硬门误杀且分别匹配各自最近锚点） |
| **P-09** | ① `live_bar_window_scanner.py::_scan_single_fms` 对 `ATR<=0` 奇异棒改用 `np.maximum.accumulate` 因果前向填充；② `strategy_native_distiller.py::_compute_causal_quantile_wide_distances` 用 Fenwick 树按 `close_ts <= t_i` 因果扩展前缀排分位数；③ 策略通道阶段 1 放行 `>=2025` 实盘卡仅做视觉找图并计数，阶段 2、`run_stage2_dissect`（覆盖 4 种时间戳键）与 `run_fast_triage` 一律抛 `LeakageGuardError`。 | `UT-V21-13` Part B/C/D（暴改未来棒后奇异 `ATR=0` 棒与因果分位距离偏差严格为 `0.0`；`2026` 实盘卡在阶段 1 放行并标记、在阶段 2 / 解剖 / 快查 3 入口全部硬阻断） |
| **P-10** | `seed_fast_query.py::_simulate_single_event_all_exits` 逐棒校验 `-1R` 止损触及状态（含子线仲裁），触损后立刻冻结 `cum_mfe`（仅计入触损棒开盘前已发生的顺向波动，除非子线确证同棒先到 `+2R`），并同步保留 `mfe_r_untruncated`、`stopped_out_before_h`、`first_sl_step` 审计字段。 | `UT-V21-14` Part A（前 4 棒 `MAE<0.8R`、第 5 棒 `-1.4R` 止损、第 6~16 棒 V 反至 `+3.6R` 的死单：`mfe_r_untruncated>=3.0` 但止损截断 `mfe_r<0.5`，彻底杜绝被误判为好单） |
| **P-11** | `data_guard.py` 新增 `MT4_2025_START_BEIJING_SERVER_TS = 1735664400`（对齐北京时间 `2025-01-01 00:00` = MT4 冬季 `2024-12-31 17:00 CET`），并同步接入 `compound_objective.py`、`sample_atlas.py`、`live_bar_window_scanner.py`；`wrc_ledger_gate.py` 清除本机绝对路径，并将日切改为国内 `+3h`（夜盘 `21:00–02:30` 与次日日盘归同 1 交易日）、MT4 `+1h`。 | `UT-V21-14` Part B（验证账本相对路径；MT4 `2024-12-31 20:00 CET` 越界被拒、`16:00 CET` 放行；国内 `22:00 / 01:30 / 14:30` 聚合为同 `1` 交易日） |
| **P-12** | `strategy_native_distiller.py`：① `_eval_fsm_trend_youth` 修正为 `fms[0] <= 20` 映射 `POOL_20_35_50`（仅 `35-50-60` 走 `POOL_35_50_60`）；② `resolve_mounted_fsm_ids` 改用 `ast.parse` 仅提取真实 `import/from` 且跳过多策略汇总文件（`shadow_strategy_ledger.py`、`fsm_distiller.py`）；③ 新增 `_resolve_baseline_exit_key`，令 L0/L1/L2/L3/L4 严格执行策略自身 `adapter.exit_scheme`（如 `S-B1_StepBE_W25` 跑 `step_lock`）。 | `UT-V21-14` Part C（验证 `(20,35,50)` 精确对齐 `POOL_20_35_50`；仅写注释/字符串及 `S-B1_StepBE_W25` 汇总文件绝不误挂无关 FSM，真实 import 正常挂载；`step_lock` 策略在 L0/L4 真实跑保本锁利而非被偷换为宽追踪） |
| **P-13 + C.9** | `seed_fast_query.py` 新增无量纲摩擦分级 `classify_friction_tier(cost_1t_r)`（`<=8%R` 为 Tier-A、`8%~15%R` 为 Tier-B、`>15%R` 为 Tier-C）；`strategy_native_distiller.py` 新增 `_deduplicate_independent_trades`（L0 入口按 `(symbol, sgn)` 持仓区间因果去重，并保留原始触发集仅做阶段 1 标签桥接防丢失人工标注）与 `_compute_constitutional_7_metrics`（补齐 7 项宪法必报指标 + 自由参数账本并在 JSON 与 Markdown 瀑布报告全量输出）。 | `UT-V21-15`（验证 `CFFEX.IM` 类高跳费 `16跳/60.2%R` 正确判 Tier-C 及 10 倍尺度不变性；密集重叠触发去重生效且 0 重复计仓；L0/L4 JSON 与 Markdown 全量核验 7 项必报指标及 `<=5` 自由参数账本） |

### 3. 单测执行记录
1. **核心回归 + Wave 1 & Wave 2 对抗单测（19 项全过）**：
   - 命令：`.venv/bin/python -m unittest quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py quant_lib/self_learner/phase3_atlas/tests/test_seed_fast_query.py -v`
   - 结果：`Ran 19 tests in 11.526s — OK`（含原有 13 项 + Wave 1 3 项 `UT-V21-10~12` + Wave 2 3 项 `UT-V21-13~15`）。
   - 备注：`UT-V21-07` 初跑时因 `P-13` 真实持仓期独立去重将原 `n=450` 合成数据的 `66` 笔原始触发压至 `34` 笔独立交易（触及原 `n_trades > 40` 断言）；未放宽任何断言，改为将合成序列拉长至 `n=650` 并补强 `n_raw_signals > n_trades` 与 `n_overlap_dropped > 0` 断言后一次通过。
2. **整包 `quant_lib/self_learner` 扫测（65 项）**：
   - 命令：`.venv/bin/python -m unittest discover -s quant_lib/self_learner -t . -p "test_*.py" -v`
   - 结果：`61/65` 通过（0 新增回归）；失败的 4 项与 Wave 1 扫测完全相同，均为历史遗留项（`test_fsm_runner_stop_dissector.py` 的 `test_16/17/19` 与 `test_v60_atlas.py` 的 `test_ut04`）。
3. **主底座回归测试（`test_self_learner.py`，64 项全过）**：
   - 命令：`.venv/bin/python -m unittest quant_lib/self_learner/tests/test_self_learner.py -v`
   - 结果：`Ran 64 tests in 392.305s — OK`（`data_guard.py` 改动 0 回归）。
4. **待进入波次 3**：已完成（见下方第八节）。

---

## 八、Wave 3（P2 安全门加固、三份规约瘦身纠偏与 15 特征账本补记：P-14 + D.12）落地与验证记录（2026-12-10）

### 1. 修改文件清单（仅 6 个文件，未触碰实盘配置与 git 提交）
- `quant_lib/self_learner/phase3_atlas/seed_fast_query.py`（`P-14`：新增 `STAGE1_FORBIDDEN_PNL_TEXT_TOKENS`、`STAGE1_FORBIDDEN_PNL_ASCII_TOKENS` 与 `STAGE1_FORBIDDEN_R_MULTIPLE_RE`，将 `assert_stage1_zero_pnl_and_veto` 升级为统一递归扫描全部 JSON 键值、所有嵌套字符串值与 `text_report` 正文；新增 `FastTriageConfirmationRequiredError(exit_code=6)`，在 Python `run_fast_triage(..., confirm_mode_b_explicit=False)` 与 CLI `fast-triage --confirm-mode-b-explicit` 双层强制显式防误触确认）
- `quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py`（为 `UT-V21-08`/`UT-V21-13` 的 3 处合法模式 B 调测显式补传 `confirm_mode_b_explicit=True`；新增 Wave 3 硬核对抗单测 **`UT-V21-16`** 覆盖 JSON 字符串盈亏词与 `+x.xxR / -xR` 正则拦截、合法阶段 1“零盈亏禁区”零误报、Python + CLI `fast-triage` 缺确认标志退出码 `6` 阻断、`runs/evolution_ledger.jsonl` 15 条补记完整性与 `AGENTS.md / NOW.md` 行数字节红线校验）
- `AGENTS.md`（维持 41 行 `<= 55` 行红线：第 39 行旧 `curated/tianqin` 路径更新为 `market-data/tq-pro-archive/` 与 `market-data/curated/mt4/live-bars/`；第 24 行收紧“偏离须先获 ZPJ 确认且严禁绕过铁律”；第 30 行收紧“CLI 缺能力须先获 ZPJ 确认后改 CLI 并补对抗单测”并显式写死“`>=2025` 实盘卡仅限阶段 1 视觉对齐，严禁进入阶段 2 与快查”）
- `NOW.md`（精简至 22 行 / `5,870` 字节，严格守住 `<= 60` 行 / `<= 6 KB` 红线：移除已失效 Step 2 `Run 281` 旧 26 席与 DEPRECATED `Run 283` 正面陈述；按 `live_monitor/config.json` 实况纠正“仅挂 4 席白盒”失真，注明 `wb_*.py` 已下线迁入 `_archive/2026-12-09_wb_decommissioned/`，当前状态为 `ACTIVE_ALL_SHADOWS_AND_INCUBATORS_PROTIANQIN`；更新 Wave 1~3 全收口状态与下一步清晰路线）
- `docs/AGENT_SAMPLE_EVOLUTION_SOP.md`（保持单页 38 行执行卡：同步单测范围至 `UT-V21-01~16`；收紧 CLI 缺能力改法条款；用 1 行补齐 `F1 / F2 / F3` 硬阈值（F1 纯 OHLC/因果/误差 `<1e-10`，F2 `max|ρ|<0.70` 且 `VIF<4.0`，F3 清洗 5 折 OOF `ΔAUC>=+0.02` 或 2t `p<0.05` 且国内主力与 MT4 同向）；明确 `>=2025` 实盘卡阶段 2 硬拦截、`fast-triage --confirm-mode-b-explicit`（`exit_code=6`）、无量纲摩擦三档（`cost_1t_r` `<=8%R / 8%~15%R / >15%R`）、L2 `max_depth<=1` 与 L0 原生离场+去重+7 项必报）
- `runs/evolution_ledger.jsonl`（严格只追加不改历史 1~10 行：按 `_abandoned_20261210/run_stage1_self_learned_invariants.py` 的 `EXTRA_KINEMATIC_SPECS` 逐条补记 15 个违规测试临场特征，`cumulative_trials` 由 `10` 诚实累加至 `25`，全部标记 `"status": "abandoned_unlogged_backfill"`、`"verdict": "REJECT"`、`"core_feature_dim": 18`）

### 2. 逐项修复核对表

| 编号 | 修复内容与落盘位置 | 对抗验证覆盖 |
| :--- | :--- | :--- |
| **P-14（守门+CLI+对抗单测）** | `seed_fast_query.py::assert_stage1_zero_pnl_and_veto` 改为全 JSON 字符串与 `text_report` 统一扫描盈亏词（`净R / 胜率 / 缩尾 / 盈亏比 / 最大回撤 / win_rate / expectancy` 等）与 R 倍数正则 `(?<![A-Za-z0-9_])(?:[+-]?\d+\.\d+\|[+-]\d+)\s*R(?![A-Za-z0-9_])`；`run_fast_triage` 与 CLI `fast-triage` 双层硬检 `--confirm-mode-b-explicit`（缺则抛 `FastTriageConfirmationRequiredError` 退出码 `6`）。此前原审计建议的 3 组硬对抗单测已于 Wave 1 落为 `UT-V21-10~12`，Wave 3 补齐 `UT-V21-16`。 | `UT-V21-16` Part A/B（5 组嵌套 JSON 字符串盈亏/R 倍数注入全部阻断；合法阶段 1“零盈亏禁区”零误报；Python 与 CLI 缺确认标志均返回 `exit_code=6`，加标志后放行过门） |
| **D.12（3 份规约纠偏）** | 同步修订 `AGENTS.md`（41 行）、`NOW.md`（22 行 / `5,870 B`）、`docs/AGENT_SAMPLE_EVOLUTION_SOP.md`（38 行），清零陈旧路径、过时/已废弃正面结论、监控现役误述与规约开口条款，补齐 `F1/F2/F3` 数值硬阈值与 `>=2025` 实盘卡边界。 | `UT-V21-16` Part C + `wc -l / wc -c`（验证 `AGENTS.md <= 55` 行且无 `curated/tianqin`、`NOW.md <= 60` 行且 `<= 6144` 字节） |
| **15 特征账本补记** | 向 `runs/evolution_ledger.jsonl` 追加 `cumulative_trials = 11..25` 共 15 条 `abandoned_unlogged_backfill` 拒绝记录（完整保留 15 个 `formula_name` 与中文名），确保后续 `WRC/SPA` 多重检验按真实 `25` 次累计试次计罚。 | `UT-V21-16` Part C（`read_evolution_ledger_stats` 返回 `cumulative_trials=25, n_rejected=25, core_feature_dim=18`，15 条补记全量落盘且均为 `REJECT`） |

### 3. 单测执行与全审计收口汇总
1. **核心回归 + Wave 1~3 对抗单测（20 项全过）**：
   - 命令：`.venv/bin/python -m unittest quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py quant_lib/self_learner/phase3_atlas/tests/test_seed_fast_query.py -v`
   - 结果：`Ran 20 tests in 15.122s — OK`（覆盖 `UT-V21-01 ~ UT-V21-16` + `test_seed_fast_query` 4 项）。
2. **整包 `phase3_atlas/tests` 扫测（66 项）**：
   - 命令：`.venv/bin/python -m unittest discover -s quant_lib/self_learner/phase3_atlas/tests -t . -p "test_*.py" -v`
   - 结果：`62/66` 通过（0 新增回归）；失败的 4 项为审计前既有历史遗留（DEPRECATED `test_fsm_runner_stop_dissector.py` 的 `test_16/17/19` 与旧版 `test_v60_atlas.py` 的 `test_ut04`）。
3. **三波次全量收口裁决**：
   - 原独立审计报告 `P-01 ~ P-14` 共 14 项缺陷、本地工作区 `source_contract_id` 断链、MT4 真实服务器时区错位、3 份规约文档失真及 15 个违规漏记特征**已 100% 闭环修复并通过自动化对抗单测**（Wave 1~2 已合入 `c4b4f435`，Wave 3 改动留在本地工作区待 ZPJ 确认后提交 git）。
   - 阶段 2 蒸馏底座现已恢复可信，可按 SOP v3.2 开展干净的 `S-B1_StepBE_W25` 阶段 1 看图对齐与后续 `<=2024` 阶段 2 蒸馏验证。
