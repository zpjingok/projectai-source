# `self_learner` v5.8.1 代码逐行对抗审阅与 v5.8.2 收口补丁规约

- **审阅对象**：`quant_lib/self_learner/` 全量 10 个模块（`__version__ = "5.8.1"`，共 26 组单测）
- **对标基准**：`codex_v5_7_1_sequence_review_and_plan.md`（v5.8 / v5.8.1 全部 P0–P1 规约）、跨市场双盲切分协议（MT4 `D-69` 弹匣与国内期货 `Split v2` 十年切分）及代数多空镜像不变量（`< 1e-12`）
- **总体结论**：**架构主干与 4 大核心数学模块实现极佳（可评 92/100），但对抗推演揪出 3 个真实逻辑/统计缺陷 + 1 个跨阶段闭卷开考 CLI 死锁（共 4 项 `P1` 级必改点 + 1 项 `P3` 费率口径统一）**。本地 Agent 只需打一个约 90 行的轻量微补丁升级至 `v5.8.2` 并补齐 `test_27`，即可零隐患投入 MT4 `2021–2024` 与国内十年大样本实跑。

---

## 一、v5.8.1 已完美落地的 4 大亮点（保持不动，严禁回退）

本地 Agent 在 `v5.8.1` 中对前序规约的核心难点给出了非常扎实的工程与代数实现：

1. **三态资格物理拆解 + 实时逐根流式零未来函数推理（`labels.py:60-68, 409-435`、`data_guard.py:184-202`、`pipeline.py:384-554`、`test_23`）**
   - 彻底拆开 `can_score_now`（纯 `<= t` 收盘已知，包含最末端 `n-12..n-1` 实盘尾巴棒）、`order_filled`（入场成交可得性）与 `outcome_matured`（前瞻窗口成熟度）。
   - 新增 `predict_frozen_bundle_live` 完全不调用 `compute_barrier_outcomes`、绝不偷看 `t+1`，流式前缀 `series[:t+1]` 与离线批处理打分误差严格 `< 1e-13`。
2. **成对镜像竞争风险 Brier 拆解与双分母核算（`stats_gate.py:433-619`、`test_24`）**
   - `compute_prob_calibration_and_brier` 同时拼入多头与空头双视角障碍路径（`[pm_l, pm_s]`、`[pd_l, pd_s]`），使得即便在 `1.5 : 0.75` 非对称止盈止损下，`BS_move`、`BS_dir_given_move`、`delta_bs_move_vs_base` 与 `delta_bs_dir_vs_base` 依然保持 **`< 1e-12` 精确对数镜像不变**，且常数基准预测器的 `delta_bs` 恒等于 `0.0`。
   - 严格满足恒等式：`net_1t_per_opportunity == net_1t_per_filled_trade * fill_coverage`。
3. **离岸人民币（`USDCNH`）只读死鱼盘抗乱开仓探针（`pipeline.py:1408-1533`、`test_24`）**
   - 5 项只读诊断全部到位：特别是用固定低摩擦反事实 `ref_friction_coverage`（`0.05σ`）把“底层 `cost_floor_mask` / 点差自动挡拦截”与“模型真正识别出窄幅死鱼震荡而主动闭嘴”彻底剥离开，并实现了等频 Top-K（`K = residual_n_trades`）`MA60` 残余单笔损耗配对对照。
4. **训前整板块物理留出 `LOSO-WF` + 跨品种同步日历块自助法（`pipeline.py:2274-2499`、`stats_gate.py:625-726`、`test_26`）**
   - 在 `TrainFoldPreprocessor.fit`、主模型拟合与双门槛校准**之前**物理剔除整个 `held_sec`，并用同板块兄弟品种篡改不变量（剧烈篡改 `CFFEX.IF` 时，`CFFEX.IM` 的 `LOSO` 预测保持 `1e-12` 逐位不变）完成了严密自证。

---

## 二、逐行对抗审阅发现的缺陷清单（按严重度排序）

### 缺陷 1 `[P1 - 高危逻辑缺陷]`：`F1` 回踩状态机在脱离回踩区前连续多根 K 线重复触发 `fsm_reclaim_trigger`

- **定位**：`features.py` 第 `143–167` 行（`_run_one_sided_pullback_fsm`）
- **根因逐行剖析**：
  ```python
  # features.py:154-166
  else:  # 当前处于 in_pb == True（尚未满足脱离解锁条件）
      cur_depth = max(cur_depth, (v20 - ua) / sig_t)
      if touched_zone:
          bars_since_touch = 0
      else:
          bars_since_touch += 1
      if ((uc - v20) > tol) and ((uc - uo) > tol):
          reclaim_now = 1.0   # <--- 致命漏锁：没有任何单次触发锁（one-shot latch）！
      if (uc >= v10 + 0.25 * sig_t + tol) and (bars_since_touch >= 2):
          in_pb = False
          cur_depth = 0.0
          reclaim_now = 0.0
  ```
- **确定性反例复现（已逐根演算验证）**：
  设多头趋势激活中（`sigma=1.0, MA60=99, MA20=100, MA10=101, MA5=102`）：
  1. `t=3`：阴线跌破 `MA20`（`open=100.3, low=99.4, close=99.6`）$\rightarrow$ 进入 `in_pb=True, ordinal=1, reclaim=0.0`。
  2. `t=4`：**真正的首根回踩收复棒**（`open=99.6, low=99.5, close=100.3`）：下影触碰 `MA20` 区使 `bars_since_touch = 0`，阳线收上 `MA20` $\rightarrow$ `reclaim = 1.0`（正确）。
  3. `t=5`：**脱离拉升追高棒**（`open=100.3, low=100.3, close=101.6`）：此时价格已暴涨冲过 `MA10 + 0.5σ`，但因 `bars_since_touch` 刚从 `0` 变成 `1`（`< 2`，尚未满足脱离解锁），第 `161` 行竟**再次输出 `reclaim = 1.0`**！
  4. `t=6, 7`：若价格在 `[MA20, MA10 + 0.24σ]` 之间连续收小阳线慢牛推升（`bars_since_touch = 2, 3`，但 `uc < MA10 + 0.25σ`），**每一根小阳线都会连续输出 `reclaim = 1.0`**（一次回踩连续触发 4 次“首根收复”）！
  - 注：就连现有单测 `test_25` 第 `2554–2567` 行中，第 `123` 根触发收复后，第 `124` 根因 `bars_since_touch == 1 < 2` 其实也静默多触发了一次 `+1.0`，只是断言只检查了 `t=123` 未检查 `t=124`。
- **实质危害**：
  直接污染 `run_pullback_fsm_nested_ablation_on_series_dict`（`pipeline.py:2121`）的机会集 `opp_mask = decision_elig & (abs(fsm_reclaim_trigger) > 0.5)`，把大量滞后追高阳线混入“回踩收复事件”，放大样本序列重叠度并扭曲 `M0 / M1 / M2` 嵌套消融结论。
- **修复方案（3 行单次触发锁，100% 保持 `< 1e-12` 对数镜像对称）**：
  在 `_run_one_sided_pullback_fsm` 中增加布尔状态 `reclaim_fired_in_pb = False`（随 `active = False` 或脱离解锁 `in_pb = False` 同步复位为 `False`）：
  - 初次进入 `in_pb = True` 时置 `reclaim_fired_in_pb = False`；
  - 在 `in_pb == True` 期间，仅当 `(not reclaim_fired_in_pb) and ((uc - v20) > tol) and ((uc - uo) > tol)` 时置 `reclaim_now = 1.0` 并立即锁死 `reclaim_fired_in_pb = True`（直到满足 `uc >= v10 + 0.25*sig_t + tol and bars_since_touch >= 2` 脱离解锁进入下一轮独立回踩序号时才重新解锁）。

---

### 缺陷 2 `[P1 - 高危统计口径缺陷]`：实验台账 WRC 检验混排异构机会域与不同时间跨度并补 `0.0`

- **定位**：`pipeline.py` 第 `1890–1938` 行（`_compute_daily_opportunity_net_series`）与第 `2548–2604` 行（`evaluate_trial_ledger_wrc`）
- **根因剖析（两重统计失真叠加）**：
  1. **不同机会分母（Apples vs Oranges）混入同一矩阵取 `argmax`（在 `test_26:2852-2891` 中已实际发生）**：
     - `loso_wf` / `standard` 的 `daily_net_1t_by_day` 分母是**当日全部可交易棒数**（全样本约 208 天都有记录，量纲为“每根可交易棒净收益”）；
     - `pullback_fsm_ablation` 的 `daily_net_1t_by_day` 仅在触发 `fsm_reclaim_trigger != 0` 的约 30~40 个稀疏交易日有键值（量纲为“每次回踩收复事件净收益”，单日数值天然比全棒均值放大 $5\sim 10$ 倍），其余 170 天没有键，在 `evaluate_trial_ledger_wrc` 第 `2582` 行被 `dz.get(d_key, 0.0)` 补 `0.0`！
     - 把这两种完全不同机会域的序列塞进同一个 `mat_zero` 跑 `white_reality_check_stationary_bootstrap`，不仅 `best_trial_idx = argmax(obs_means)` 量纲不可比，高方差稀疏行还会严重扭曲平稳自助法的族内最大极值分布 `null_max_q95`。
  2. **不同评估年份跨度并集补 `0.0` 导致均值腰斩与非平稳伪块**：
     - 若共享台账中先跑了 `2023–2024`（500 天，日均 `+0.020`），后跑了 `2021–2024`（1,000 天，日均 `+0.015`），`all_days` 取并集为 1,000 天；前者的 `2021–2022` 被强行填满 500 个 `0.0`，其 `obs_mean` 被人为腰斩成 `+0.010`，且去均值后 `centered` 在前 500 天全部变成 `-0.010` 伪亏损块，破坏 Politis–Romano 平稳自助法的平稳性假设。
- **修复方案**：
  1. 在 `_compute_daily_opportunity_net_series` 中传入本次 OOF 验证折覆盖的**全部活跃日掩码** `val_window_mask_by_code`（即 `fold_vm`，哪怕某天 `pullback_fsm` 机会数为 0 也显式记 `0.0`），确保同一数据集跑出的日序列拥有完全一致的活跃日集合。
  2. 在 `append_experiment_trial_ledger` 中写入显式同组键 `wrc_cohort_key`（由 `market_pool / train_symbols_sha`、`train_start_year`、`train_end_year`、`data_cutoff`、`opportunity_domain in {"all_eligible_bars", "pullback_reclaim"}` 组成；允许同跨度、同机会域下的不同周期/特征族/后端同台竞争）。
  3. `evaluate_trial_ledger_wrc` 默认按 `wrc_cohort_key` 分组输出每个同质实验组的 WRC `p` 值（`by_cohort`），并对跨度不一致的跨组强行合并给出明确拒绝或独立分组报告。

---

### 缺陷 3 `[P1 - 训练/盲测口径不一致]`：`step_b_2026_frozen` 漏传 `"240m"` 的 5m 子 K 线，且国内未见品种 `zero_shot_oob` 漏接 5m 子 K 线

- **定位**：`pipeline.py` 第 `3228` 行与第 `3127–3140` 行
- **根因剖析**：
  1. 在 `step_a_2025`（第 `2903`、`2931` 行）和 MT4 `zero_shot_oob`（第 `3176` 行）中，均已升级为 `if tf in ("15m", "30m", "60m", "240m")` 加载 `5m` 子 K 线以消解同根双触碰（`hit_tp & hit_sl`）与盘中跌停锁死；唯独 `step_b_2026_frozen` 第 `3228` 行漏改，仍写着：
     ```python
     if bundle.timeframe in ("15m", "30m", "60m")  # <--- 漏了 "240m"！
     ```
     `240m`（4 小时线）单根高低振幅最大、同根双触碰概率最高；Step A 训练用 `5m` 精确解算，到了 Step B 盲测却退化为 `sub26 = None`（全部按最坏止损 `-1` 判罚），造成人为的训考标签不对称。
  2. 在 `zero_shot_oob`（第 `3127–3140` 行）中，当评估国内未见品种（`--eval-symbols CZCE.AP,SHFE.cu`）时，根本没有调用 `_load_optional_subbar_dict`，导致国内跨品种盲测始终在无 `5m` 子 K 线模式下运行（而 MT4 分支第 `3176` 行却有 `5m` 子 K 线）。
- **修复方案**：
  - 第 `3228` 行补齐 `"240m"`：`if bundle.timeframe in ("15m", "30m", "60m", "240m")`。
  - 第 `3127–3140` 行当 `args.eval_symbols` 非空且 `bundle.timeframe in ("15m", "30m", "60m", "240m")` 时，调用 `_load_optional_subbar_dict` 并并入 `sub_oob_dict`。

---

### 缺陷 4 `[P1 - 闭卷开考 CLI 死锁]`：MT4 `2025 C2` 样本外闭卷考与国内 `Split v2`（`2016–2024` 训 $\rightarrow$ `2025` OOT-1 考）在 CLI 层双双无门可入

- **定位**：`pipeline.py` 第 `1549–1553`、`2856`、`3203–3243` 行；`data_guard.py` 第 `570–576` 行
- **对抗推演死锁路径**：
  1. **MT4 独立自学习路径死锁**：
     按 `mt4_partition_and_cross_market_plan.md` 阶段一，我们在 `XAUUSD, OILUSD`（`2021–2024`）跑完 Step A 冻结出 `bnd_mt4`（此时 `bnd_mt4.codes = ('OILUSD', 'XAUUSD')`）。到了阶段三要开启 `C2（2025 H1）` 对 `XAUUSD, OILUSD` 做纯时间外闭卷考时：
     - 若调 `--mode zero_shot_oob`：第 `1550` 行检查 `overlap = set(codes) & set(bundle.codes)` 立即抛出 `DataBoundaryViolation: Zero-Shot OOB forbids in-universe training symbols`！
     - 若调 `--mode step_b_2026_frozen`：第 `3210` 行写死只调国内天勤 `load_guarded_series(..., allow_2026=True)`，完全不支持 `--mt4-sqlite`，且写死 `[2026, 2027)`！
  2. **国内期货 `Split v2` 十年切分路径死锁**：
     天勤专业版 10 年数据到位后，国内开发池切为 `2016–2024`（留出完整 `2025` 作第一次闭卷大考 `OOT-1`，`2026` 终极保险箱不动）：
     - 国内 `step_a_2025` CLI 没有 `--train-end-year` 参数（第 `2856` 行写死 `eff_train_end_year = 2025`）；
     - 训完 `2016–2024` 冻结包后，想在同批国内品种上考 `2025`（`OOT-1`）时，同样被 `zero_shot_oob`（禁同品种）和 `step_b_2026_frozen`（写死 `2026`）两头堵死！
- **修复方案（打通 `step_b` 时间外闭卷通道，同时寸步不让守死防偷看红线）**：
  1. 在 `FrozenStepABundle` 及其 SHA256 manifest 中持久记录 `train_end_year: int` 与 `max_train_close_ts: int`（训练池最后一根 K 线的 `close_ts`）。
  2. CLI 新增 `--train-end-year`（默认 `None`，国内默认 `2025`，`Split v2` 可传 `--train-end-year 2024`），`load_guarded_series` 支持 `eval_end_year: int = 2025`（当 `allow_2026=False` 时上界锁在 `eval_end_year + 1` 年元旦）。
  3. 扩展 `step_b_2026_frozen`（并增加语义别名 `--mode step_b_oot_frozen`，完全兼容原名）：
     - **国内模式**：新增 `--eval-year {2025,2026}`（默认 `2026`）。当 `--eval-year 2025` 时，强制校验验签后的 `bundle.train_end_year <= 2024` 且 `eval_min_ts = DESIGN_2025_START_TS > bundle.max_train_close_ts`，预热前缀只读 `2024` 末 `<= 700` 根，物理杜绝任何训考时间重叠与 `2026` 泄露。
     - **MT4 模式**：当传入 `--mt4-sqlite` + `--eval-start-date` + `--eval-end-date` 时，使用验签 `msha` 调用 `load_mt4_sqlite_series`（及 `5m` 子 K 线加载器），并**硬性断言 `ev_start_utc > bundle.max_train_close_ts`**，从而安全放行 `XAUUSD, OILUSD` 在 `C2 (2025 H1)`、`C3 (2025 H2)` 或授权后的 `C4+C5 (2026+)` 上的纯样本外闭卷大考。

---

### 附注 5 `[P3 - 极低风险口径微调]`：两处辅助摩擦函数统一改调 `conservative_roundtrip_cost_price`

- **定位**：`labels.py` 第 `133` 行（`_compute_kinetic_slippage_price`）、第 `760–761` 行（`evaluate_major_break_flat_control`）以及 `exit_learner.py` 第 `84–85` 行。
- **说明**：`v5.8` 已将主标签与实盘打分统一到 `conservative_roundtrip_cost_price`（取平今与隔夜手续费较大值），上述 3 处辅助诊断仍调旧版 `roundtrip_cost_price`（默认 `overnight=False`）。顺手一行切到 `conservative_roundtrip_cost_price` 即可实现全库 100% 零分叉统一。

---

## 三、v5.8.2 落地补丁蓝图与 `test_27` 验收标准

请将以下精简指令交由本地 Agent 一次性升级至 **`v5.8.2`**：

1. **`features.py`（修复缺陷 1）**：
   - 在 `_run_one_sided_pullback_fsm` 中加入 `reclaim_fired_in_pb: bool = False`，确保每个独立回踩序号（`in_pb` 周期）内最多只在**首根收复阳/阴线**触发一次 `fsm_reclaim_trigger = ±1.0`，杜绝后续脱离前追高阳线的连续重复触发。
2. **`pipeline.py`（修复缺陷 2、3、4）& `data_guard.py`（配合缺陷 4）**：
   - `evaluate_trial_ledger_wrc` 按同质实验组 `wrc_cohort_key`（相同品种池、起止年份、截止时间、机会域 `all_eligible_bars` vs `pullback_reclaim`）分组计算 WRC，且 `_compute_daily_opportunity_net_series` 显式覆盖全部活跃 OOF 验证日。
   - `step_b_2026_frozen` 第 `3228` 行补入 `"240m"`；`zero_shot_oob` 国内 `--eval-symbols` 分支补接 `_load_optional_subbar_dict`。
   - `FrozenStepABundle` 记录 `train_end_year` 与 `max_train_close_ts`；新增 `--train-end-year` 与 `step_b` 的 `--eval-year {2025,2026}` 及 `--mt4-sqlite` 时间外闭卷支持（硬锁 `eval_start_ts > bundle.max_train_close_ts`）。
3. **`labels.py` & `exit_learner.py`（修复附注 5）**：
   - 将 `_compute_kinetic_slippage_price`、`evaluate_major_break_flat_control` 与 `_simulate_single_trade_exit` 的手续费读取统一为 `conservative_roundtrip_cost_price`。
4. **新增 `test_27_v582_fsm_single_reclaim_latch_cohort_wrc_240m_subbar_and_oot_exam`（4 项硬断言）**：
   - **断言 A（单次收复锁 + `< 1e-12` 镜像）**：构造回踩收复后连续 4 根收在 `[MA20, MA10+0.20σ]` 的阳线序列，验证仅首根收复棒 `fsm_reclaim_trigger == +1.0`，紧随的 3 根追高阳线严格为 `0.0`，脱离后再回踩才在 `ordinal == 2` 触发下一次 `+1.0`，且 `P -> P'` 反射误差 `< 1e-12`。
   - **断言 B（同质分组 WRC 防混排）**：向同一 `.jsonl` 台账同时写入 `loso_wf`（全棒机会域）、`pullback_fsm_ablation`（稀疏收复机会域）以及不同年份跨度的实验记录，验证 `evaluate_trial_ledger_wrc` 严格按 `wrc_cohort_key` 独立核算，绝不跨年份补 `0.0` 腰斩均值、绝不混排异构机会分母。
   - **断言 C（`240m` 5m 子 K 线一致性）**：验证 CLI `step_b_2026_frozen` 在 `240m` 下与国内 `zero_shot_oob` 均正确挂载 `5m` 子 K 线。
   - **断言 D（双市场同品种纯时间外闭卷考 + 越界拦截）**：
     - MT4 `2021–2024` 训练冻结包 $\rightarrow$ 在 `2025 H1 (C2)` 对同品种 `XAUUSD, OILUSD` 闭卷考成功通过；若传入重叠日期 `2024-06-01` 立即抛 `DataBoundaryViolation`；
     - 国内 `2022–2024`（`--train-end-year 2024`）训练冻结包 $\rightarrow$ `--eval-year 2025`（`OOT-1`）闭卷考成功通过；若拿 `train_end_year=2025` 的冻结包跑 `--eval-year 2025` 立即抛 `DataBoundaryViolation`。

---

## 四、给您的执行建议（是否阻塞当前工作？）

- **数据下载完全不阻塞**：服务器 A（37 期货品种 + 具体主力合约）与服务器 B（A 股后复权分钟线 + 不复权日线）按原计划全速跑即可，与本次引擎微补丁完全独立。
- **自学习实跑顺序**：让本地 Agent 先花十几分钟完成上述 `v5.8.2` 收口补丁并通过全部 27 组单测（`--mode selftest`），随后即可直接启动 **MT4 阶段一（`XAUUSD + OILUSD` `2021–2024` 开发池）** 与 **国内期货十年 `Split v2`（`2016–2024` 开发池）** 的正式实验。
