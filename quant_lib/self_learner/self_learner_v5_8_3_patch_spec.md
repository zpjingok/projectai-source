# `self_learner` v5.8.3 终审收口补丁与三组分母主表规约

- **基线版本**：`quant_lib/self_learner/` `v5.8.2`（全量 10 个模块，27 组纯合成单测通过）
- **升级目标版本**：`__version__ = "5.8.3"`（保持 `e08_backtest/core_v1/` 与 `live_monitor/` **零改动**，继续严守真实市场闭卷红线）
- **定位说明**：对照 Codex 只读对抗审查报告逐行核实源码后，确认其中 **5 类逻辑/统计缺陷 100% 属实**（均可通过小步外科手术精确闭合），同时采纳 **“三组分母独立事件主表 + `signal_close` / `next_open` 双轨并列主评”** 升级评估报表。**明确不设“胜率 ≥ 80%”硬门槛**（防止逼迫模型靠极窄止盈或极低频极端点刷假高胜率），亦无需在实跑前额外捏造大型合成玩具世界。

---

## 一、5 项必改代码缺陷与精确外科修复规范

### 补丁 1：子 K 线残缺防翻转、真实平仓时刻解耦与末尾封板未结清隔离（`labels.py` / `exit_learner.py`）

1. **1A — `_resolve_dual_touch_subbar` 子棒包络完整性校验（修复 `labels.py:136-213, 567-598`）**
   - **缺陷复现**：当 30m/60m 父棒同时触及 `tp_price` 与 `sl_price` 时，若 `5m` 子序列恰好缺失最先触及止损的那根子棒，现代码遍历剩余子棒看到触及止盈便返回 `(+1, resolved_cleanly=True)`，将真实止损翻转为“干净止盈”。
   - **精确改法**：
     - 向 `_resolve_dual_touch_subbar` 传入父棒真实高低价 `parent_high: float, parent_low: float`。
     - 在采信任何 `resolved_cleanly=True` 结论前，强制校验子棒切片 `sub_series[lo_idx:hi_idx]` 的起点与价格包络一致性（设容差 `tol_p = max(1e-9 * max(parent_high, 1.0), 0.5 * sub_series.cost_spec.tick)`）：
       1. 首根子棒必须对齐父棒起点：`int(sub_series.open_ts[lo_idx]) == int(bar_open_ts)`；
       2. 子棒切片内部相邻时间间隔不得大于 `sub_series.tf_seconds`（除非跨法定盘中 `10:15–10:30` 休市）；
       3. 子棒极值必须真实覆盖父棒见证的双侧触障与高低极值：`np.max(sub_h) >= max(tp_price, sl_price) - tol_p` 且 `np.min(sub_l) <= min(tp_price, sl_price) + tol_p`（同时满足 `np.max(sub_h) >= parent_high - tol_p` 与 `np.min(sub_l) <= parent_low + tol_p`）。
     - 凡不满足上述完整性条件的双触父棒，**一律退回未消解歧义状态**：返回 `(-1, False, sl_price, False, False)`（主口径 `event_code = -1` 保守判负，`optimistic_code = +1`，`ambiguous_touch = True`），严禁因缺棒升级为干净止盈。

2. **1B — 拆分 `actual_exit_ts` 与 `outcome_end_ts`，修复 `D-75` 休市风控误改已止盈单（修复 `labels.py:80, 302, 652-668, 740-804`）**
   - **缺陷复现**：`v5.7` 为防止早平仓样本将节后 K 线泄漏进 `mfe_max_h / mae_max_h`，在 `labels.py:655` 将 `outcome_end_ts[i]` 拉长到了 `full_h_bar`（`max_horizon = 12`）。而 `evaluate_major_break_flat_control`（`labels.py:778`）仍用 `outcomes.outcome_end_ts[i] > break_ts[i]` 判断休市前是否持仓，导致 `10:45` 入场、`11:00` 已止盈离场的交易被误判为 `11:30` 仍在持仓并按 `11:30` 收盘价强平改写损益。
   - **精确改法**：
     - 在 `BarrierOutcomeTable` 新增字段 `actual_exit_ts: np.ndarray`（记录真实离场棒收盘时刻 `int(series.close_ts[end_bar])`）及 `actual_exit_ts_by_h: dict[int, np.ndarray]`。
     - `outcome_end_ts` 保持原定义（涵盖 `full_h_bar`），专供 `build_fold_masks` 做训练折 Purge 防泄漏。
     - `evaluate_major_break_flat_control` 第 778 行改为严格判断 **`if int(outcomes.actual_exit_ts[i]) > int(break_ts[i]):`**，已于休市前离场的交易保持原已实现损益不变。

3. **1C — 一直封死涨跌停至数据末尾（EOF）的未结清持仓隔离（修复 `labels.py:326-350` & `exit_learner.py:196-241`）**
   - **缺陷复现**：当 `_defer_limit_exit` 顺延至 `k_un == n`（直至数据最后一根仍逆向封死未开板）时，`labels.py:349` 退回 `min(n - 1, j_start)` 记为持有 1 根已结算，而 `exit_learner.py` 记在 `n - 1` 退出并将 `data_end_censored` 混入胜率与净 R 均值。
   - **精确改法**：
     - 在 `BarrierOutcomeTable` 新增 `unsettled_at_cutoff: np.ndarray`（`bool`）与 `unsettled_mtm_net_1t_sigma: np.ndarray`。当 `_defer_limit_exit` 扫描到 `k_un >= n` 仍未开板时：置 `unsettled_at_cutoff[i] = True`，记 `end_bar = n - 1`，将盯市估算损益存入 `unsettled_mtm_net_1t_sigma[i]`，同时置 **`outcome_matured[i] = False`、`fillable[i] = False`**（使其不混入已成熟结清胜率，同时在主表中单列 `n_unsettled_at_cutoff` 与 `unsettled_mtm_net_1t_sum` 暴露尾部锁仓风险，绝不静默丢弃）。
     - 在 `exit_learner.py` 中：若 `_apply_close_limit_deferral` 直至 `n - 1` 仍逆向封板，将 `exit_reason` 标为 `"unsettled_limit_lock_eof"`；`summarize_exit_records` 将已结清交易与截点未结清交易（`exit_reason in ("data_end_censored", "unsettled_limit_lock_eof")`）分列统计（主胜率与已实现净 R 基于已结清交易，另显式输出 `n_censored_or_unsettled` 与 `unsettled_mtm_total_net_1t_r`）。

---

### 补丁 2：非对称障碍波动率基准对齐、三分类尾部去窄夹断与两列聚类防崩（`pipeline.py` / `models.py` / `features.py`）

1. **2A — `VolatilityOnlyBaseline` 单侧触障目标对齐（修复 `pipeline.py:347-351`）**
   - **缺陷复现**：在非对称障碍（如 `clean_15_075`：`TP=1.5σ, SL=0.75σ`）下，`pipeline.py:348` 用双侧并集 `y_move = (lc_h != 0) | (sc_h != 0)` 训练 `vol_base`，而 `stats_gate.py:572` 按单侧拼接 `[ec_l != 0, ec_s != 0]` 考 Brier 分数，发生率口径不一致导致主模型凭空获得虚假 `delta_bs_move` 优势。
   - **精确改法**：将 `vol_base.fit(...)` 改为在镜像堆叠特征 `np.vstack([X_tr, X_tr_ref])`（偶特征 `R(X_even) == X_even`）上拟合单侧触障目标 `np.concatenate([(lc_h != 0).astype(np.int8), (sc_h != 0).astype(np.int8)])`，样本权重为 `np.concatenate([lw, sw])`。对称障碍下结果等价，非对称障碍下与 `stats_gate.py` 评分目标 100% 同分布。

2. **2B — `FixedHorizonThreeClassModel` 超时/顺延残差去人为窄夹断（修复 `models.py:622-665`）**
   - **精确改法**：拟合时记录 `gr_both[cens]` 绝对值的 99% 分位数对称包络 `self.timeout_clip_bound_ = max(float(np.percentile(np.abs(gr_both[cens]), 99)), 6.0)`；`predict_net_edge` 调用 `predict_timeout_residual(X, clip_lo=-self.timeout_clip_bound_, clip_hi=self.timeout_clip_bound_)`，不再夹死在 `[-eff_sl, +eff_tp]`，如实反映封板顺延导致的超额尾部亏损。

3. **2C — `_cluster_single_parity_pool` 两列特征 `spearmanr` 标量兼容（修复 `features.py:1039-1043`）**
   - **精确改法**：当 `k_nc = non_const_local.size == 2` 时，`scipy.stats.spearmanr` 返回 0 维标量相关系数 `r`；显式构造 `2×2` 对称矩阵 `np.array([[1.0, r_clean], [r_clean, 1.0]], dtype=np.float64)`，保证 `--families E3,E4` 等任意小特征集永不触发 `squareform` 维度异常。

---

### 补丁 3：入口按实际收盘时刻物理截断、品种代码归一化与前向诊断对齐（`data_guard.py` / `pipeline.py` / `forward_xray.py`）

1. **3A — 统一按收盘时刻 `close_ts <= cutoff` 截断 + 固定初始 `tick` 推断（修复 `data_guard.py:801-825, 927-960`）**
   - `load_external_ohlc_series` 与 `load_mt4_sqlite_series`：先计算每根 K 线的 `close_ts`（24x7/MT4 为 `open_ts + tf_sec`，国内为 `clamp_session_close_ts`），评估上界统一按 **`close_ts <= eval_end_ts`** 过滤（杜绝 `12:00` 开、`13:00` 收的 60m 棒在 `12:30` 截点提前混入）。
   - `load_external_ohlc_series` 中当未显式传入 `tick` 且品种不在 `MT4_DEFAULT_SPECS` 时，仅使用预热段或首根历史价格 `c[start_i : max(start_i + 1, int(eval_idx[0]))]` 推断暂估 `tick`（并在 `InstrumentCostSpec` 或序列元信息标记 `is_heuristic_cost=True`），彻底杜绝尾部未来价格上涨回头改变早期 `tick` 与成本底线资格。

2. **3B — 函数级入口截点锁与未见品种归一化排重（修复 `pipeline.py:950, 1553, 1788, 3340`）**
   - 在 `run_step_a_2025_on_series_dict`、`run_step_b_2026_on_series_dict`、`run_zero_shot_oob_on_series_dict` 入口处：
     1. 对所有输入字典键统一执行 `normalize_code(k)`（若归一化后存在重复键立即报错；`zero_shot_oob` 用 `{normalize_code(c) for c in codes} & {normalize_code(c) for c in bundle.codes}` 排重，彻底封死 `DCE.p` 与 `KQ.i@DCE.p` 别名绕过）；
     2. 若传入了 `data_cutoff` 或上界 `eval_max_ts`，在计算特征与 `BarrierOutcomeTable` **之前**，先将输入 `OHLCVSeries`（及对应 `sub_series`）物理切片至 `close_ts <= cutoff_bound_ts`！确保无论从 CLI 还是直接调用 Python 函数，窗外未来价格绝对无法改变窗内 `max_train_close_ts` 或考试收益（窗末尚未成熟的交易自然落入 `outcome_matured = False`）；
     3. 国内 CLI `zero_shot_oob --eval-symbols` 分支同步支持 `--eval-start-date` 与 `--eval-end-date` 过滤 `eval_window_mask`。

3. **3C — `forward_xray.py` 成交锚点与截点未平仓隔离（修复 `forward_xray.py:112-265`）**
   - 解析前向账本时同时读取实际成交时刻 `fill_ts`（优先 `entry.get("fill_time") or entry.get("entry_time")`，无则退回 `signal_time`）与实际平仓时刻 `exit_ts`（`res.get("exit_time") or res.get("close_time")`）。
   - 盘中 `MFE / MAE` 路径严格从 **`fill_idx` 后一根监控棒**起算（绝不把信号发出后、成交前的波动记入持仓逆行）。
   - 若 `status != "closed"` 或 `exit_ts > cutoff_ts`，将该笔归入 `open_at_cutoff` 单列统计，严禁将其截点后才揭晓的 `realized_r` 计入截点内“已实现”汇总；替代离场对比统一使用同一 `1t` 保守费用口径计算净差值。

---

### 补丁 4：品种内波动层配对、`ex_top2` 下限保护与“三组分母 + 双成交模式”候选主表（`stats_gate.py` / `pipeline.py`）

1. **4A — `品种 × 波动层` 内先配对再汇总 + 双品种 `ex_top2` 保护（修复 `stats_gate.py:300-417` & `pipeline.py:843`）**
   - 重构 `evaluate_matched_volatility_stratification` 支持传入 `symbol_codes_per_row`（或按品种字典输入）：先在每个 **`(symbol, tertile)`** 单元格内部计算模型均值 `m_cs`、基准均值 `b_cs`、反手均值 `f_cs` 与 Mantel-Haenszel 权重 `w_cs = (n_m * n_b) / (n_m + n_b)`（仅 `n_m > 0` 且 `n_b > 0` 的同品种同波动层单元格参与基准超额汇总！）。若主战场分位层总配对基准笔数 `sum(n_b) == 0` 或有效配对权重 `mh_den == 0`，显式置 `comparable = False`、`all_main_strata_pass = False`（严禁无基准对照时跟 `0.0` 比算自动通过）。
   - `summarize_cross_symbol_robustness`：当有效品种数 `< 3`（如 MT4 仅 `XAUUSD, OILUSD` 两品种）时，`"ex_top2_mean"` 显式返回 `None`（绝不原样返回未剔除均值）。

2. **4B — 新增三组分母独立事件主表（`candidate_scorecard`）与逐事件审计明细**
   - 对每个评估块（Step A OOF、`zero_shot_oob`、`step_b_oot_frozen`），基于品种内首次触发去重后的**独立事件（First-Trigger Non-Overlapping Events）**生成统一 `candidate_scorecard`，并排展示以下三组分母指标（附跨品种事件簇 Bootstrap 95% 置信下限 `net_win_rate_1t_lcb95`，不硬绑 80% 死阈值）：
     1. **分母一：成交且结果已成熟的独立事件（`n_matured_filled_events`）**
        - `net_win_rate_1t` / `net_win_rate_2t`（扣费后净盈利占比）及 `net_win_rate_1t_lcb95`
        - `avg_win_1t_sigma`、`avg_loss_1t_sigma`、`payoff_ratio_1t`（平均盈亏比）
        - `expectancy_net_1t_sigma`、`expectancy_net_2t_sigma`（单笔成熟交易净期望）
        - `ambiguous_touch_rate` 及 `net_win_rate_1t_bounds: [pessimistic, optimistic]`（双触歧义导致的胜率上下界）
     2. **分母二：拟下单的独立事件（`n_intended_events`）**
        - `fill_rate`（真实成交率 `= n_filled_events / n_intended_events`）
        - `n_limit_blocked_entries`（涨跌停封板未能成交笔数）、`n_unsettled_at_cutoff`（截至截点仍未平仓/封死笔数及盯市浮盈亏）
     3. **分母三：事先定义的全部合格机会（`n_eligible_opportunities`）**
        - `signal_coverage_rate`（独立事件覆盖率）
        - `per_opportunity_net_1t_sigma`（摊薄到每次合格机会的净收益，放弃与等待记 `0.0`，防止“一年只做 8 单微利刷高胜率”掩盖低总贡献）
   - 支持落盘轻量逐独立事件明细（如 `independent_events.jsonl` 或报告内 `event_audit_digest`：记录 `symbol, decision_close_ts, direction, intended, filled, entry_mode, entry_price, actual_exit_ts, settled, exit_code, gross_sigma, net_1t_sigma, net_2t_sigma, cluster_id`），确保报告里任一汇总数字均可逐笔复算。

3. **4C — `signal_close` 与 `next_open` 双成交模式同流并列主评（`execution_sensitivity`）**
   - 在 Step A（OOF 主评）、`zero_shot_oob` 与 `step_b_oot_frozen` 中，对**同一组冻结信号序列 `sig_by_code`**，同时计算 `signal_close` 与 `next_open` 两套 `BarrierOutcomeTable` 下的 `candidate_scorecard`，输出 `execution_sensitivity = {"signal_close": ..., "next_open": ..., "next_open_expectancy_retention": ...}`，直接量化形态优势延迟至下一根开盘成交后的真实留存比例（同时保留 CLI `--entry-mode {signal_close,next_open}` 切换主训练/主评口径的能力）。

---

## 二、必补的 6 组纯合成对抗单测（`tests/test_self_learner.py` 新增 `test_28` ~ `test_33`）

1. **`test_28_missing_subbar_never_flips_sl_to_clean_tp`**：构造 30m 双触父棒与完整 6 根 5m 子棒（首根先触止损、后根触止盈）；删去首根 5m 子棒后，断言 `_resolve_dual_touch_subbar` 返回 `resolved_cleanly=False`，`compute_barrier_outcomes` 输出 `ambiguous_touch=True` 且 `event_code == -1`（绝不翻转为 `+1`）。
2. **`test_29_d75_major_break_preserves_already_exited_trades`**：构造 `10:45` 入场、`11:00` 已止盈离场的 15m 交易（`actual_exit_ts = 11:00 <= 11:30`，而 `outcome_end_ts > 11:30`）；断言 `evaluate_major_break_flat_control` 的 `forced_flat_mask == False`，净收益保持原止盈值不被 `11:30` 收盘价覆盖，且 `build_fold_masks` 仍按 `outcome_end_ts` 完整隔离后续 K 线。
3. **`test_30_asymmetric_barrier_vol_baseline_brier_alignment`**：在 `BARRIER_CLEAN_15_075`（`1.5σ / 0.75σ`）无方向纯噪声合成序列上，验证修复后的 `VolatilityOnlyBaseline` 预测均值对齐单侧真实触障率，折外 `|delta_bs_move| < 0.02`（消除旧版 `+0.25` 错位虚增）。
4. **`test_31_direct_api_close_ts_cutoff_and_symbol_alias_lock`**：直接调用 `run_step_a_2025_on_series_dict`、`run_step_b_2026_on_series_dict`、`run_zero_shot_oob_on_series_dict`：验证窗外追加任意暴涨暴跌 K 线对截点内 `max_train_close_ts`、模型权重及成熟考试收益的影响严格 `< 1e-12`；且将训练品种 `"DCE.p"` 换键名为 `"KQ.i@DCE.p"` 送入 `zero_shot_oob` 必抛 `DataBoundaryViolation`。
5. **`test_32_within_symbol_vol_matching_ex_top2_and_two_col_spearman`**：构造 A 品种仅模型成交（`+1.0`）、B 品种仅基准成交（`+0.3`），断言 `mh_pooled_excess_net_1t == 0.0` 且 `all_main_strata_pass is False`；仅 2 个有效品种时断言 `ex_top2_mean is None`；`include_families=("E3", "E4")` 全流程运行零异常。
6. **`test_33_eof_limit_lock_unsettled_and_three_denominator_dual_exec_scorecard`**：构造跌停连续封板至数据末尾未开板的路径，断言 `unsettled_at_cutoff == True` 且不混入成熟胜率（单列于 `n_unsettled_at_cutoff`）；验证报告同时输出三组分母 `candidate_scorecard` 与 `signal_close` / `next_open` 并列对照表。

---

## 三、验收与实跑衔接纪律

1. 本地 Agent 完成 `v5.8.3` 补丁后，依次跑通全量 **33 组纯合成单测**（`test_01` ~ `test_33`）与 `e08_backtest/core_v1` 17 项回归门禁（确认 `Val_Look = 0`、`core_v1` 与 `live_monitor` 零改动）。
2. 单测通过后停机待命，严禁提前跑真实数据”
