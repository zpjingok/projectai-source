# 本地 Agent《`v5.8.3` 独立只读审查报告》裁定与 `v5.8.4` 外科补丁规约

- **审阅对象**：本地 Agent 提交的《`quant_lib/self_learner (v5.8.3)` 独立只读可复现技术审查报告》及 5 份内存合成验证脚本（`verify_q1_q2_q6.py`、`verify_q3_q4_q5.py`、`verify_streaming_and_f1.py`、`verify_temporal_seq.py`、`verify_fishtail_reset.py`）
- **总体裁定结论**：**这份自查质量极高，“抓具体 Bug 极准，但架构扩写提议过重”——建议采取【只修 7 项实锤 Bug（升级为 `v5.8.4` 轻量收口版），坚决驳回 4 项重型数学/架构扩写】的精准策略，修完后再启动实跑。**
- **硬约束红线**：
  1. `e08_backtest/core_v1/` 与 `live_monitor/` 继续保持 **100% 零改动**；
  2. 全程维持纯合成单测闭环（`Val_Look = 0`，严禁触碰 `MT4 2025–2026` 与国内闭卷区）；
  3. 严守 **8GB 内存 M1 本机运行红线**，不新增高维张量特征，反而顺手瘦身共线矩阵降低内存峰值。

---

## 一、核心裁定总表：哪些必改、哪些坚决不改？

| 类别 | 本地 Agent 报告条目 | 源码核实定性 | 裁定决策与工程理由 |
| :--- | :--- | :--- | :--- |
| **必改 1（P0）** | `next_open` 训练集用双边同时可成交过滤，100% 踢掉次棒一字跌停/涨停崩盘样本 | **100% 属实**（`pipeline.py:1193, 2414, 2593`） | **必须改**。一字跌停时多单买得进且会巨亏、只有空单进不去；双边交集过滤造成了严重幸存者偏差（改 8 行权重即可根治）。 |
| **必改 2（P1）** | `labels.py` 用 `any_unsettled_h` 一刀切把 `fillable` 与 `outcome_matured` 置 `False` | **100% 属实**（`labels.py:720-749`） | **必须改**。既导致 `h=12` 封板回溯抹掉 `h=3` 早已平仓的单子，又让期末封板巨亏从主期望和 WRC 中隐身。 |
| **必改 3（P1）** | `candidate_scorecard` 仅数簇个数，胜率/期望未按独立事件簇等权计算，且漏落盘 `ex_top5pct` 与按年/按品种拆表 | **100% 属实**（`stats_gate.py:1060-1089`，`pipeline.py:905-935`） | **必须改**。无论是外盘同向共振还是国内 37 品种齐涨齐跌，不按簇等权会把 `20%` 真实独立胜率吹成 `71%`。 |
| **必改 4（P1）** | 国内跨年夜盘/`240m` 按 `open_ts` 截断引发 `Step B` 死锁、早盘 `240m` 误截断 `11:30`、`+08:00` 偏移 8 小时、`DCE.p2505` 月份绕过 | **100% 属实**（`data_guard.py:140, 461, 617`；`pipeline.py:393, 1083`） | **必须改**。直接关系到后续天勤国内期货 `Split v2` 跨年切分与主力具体合约防重入。 |
| **必改 5（P1）** | 白盒规则树 `Track B` 离散叶子分位数并列 + 严格 `>` 导致发单数为 `0`，且跨市场漏扣目标品种成本 | **100% 属实**（`models.py:488, 506`；`pipeline.py:325, 775`） | **必须改**。修好后才能把机器找到的规律还原成人眼可读的无量纲物理规则树。 |
| **必改 6（P2）** | 跨品种 `overall` Brier 辛普森偏误、`1:1` 下 `hgb` 多空 `p_move` 差 `14.5%`、生存展开矩阵完全共线、`F1` 在 `MA10<=MA20` 清零波段序号 | **100% 属实**（`stats_gate.py:664`，`models.py:67-70`，`features.py:119`） | **顺手必改（高性价比）**。每处仅几行代码，既消除假阳性与训练警告，又让 `F1` 在中度回踩时不丢波段记忆，且矩阵瘦身更省内存。 |
| **必改 7（旁路）** | `forward_xray` 与真实孵化器 `runner.py` JSON 字段失配、`next_open` 漏扫成交当棒止损、毛净 R 混减 | **100% 属实**（`forward_xray.py:146-156, 290`，`exit_learner.py:115`） | **顺手必改**。虽不阻塞 `Step A/B` 主线，但仅 20 余行即可修齐契约，避免日后准实盘复盘踩坑。 |
| **坚决驳回 A** | 新增“3 阶截断路径签名（Truncated Path Signature `S^(i,j,k)`）”与“均线束流形香农熵/曲率张量” | 属理论扩写提议 | **现阶段严禁添加**。首份真实基线未出前盲目堆砌高阶积分张量，既增加过拟合自由度，又会直接撑爆 **8GB M1 内存**。 |
| **坚决驳回 B** | 废除 `F1` 重写“ATR 迟滞极值摆动图（Swing Graph）”或强接外部 11 个手工状态机 | 属架构重写提议 | **现阶段严禁重写**。`F1` 只需将结构失效锚点由 `MA10<=MA20` 改为 `MA20<=MA60`（1 行改动）即可保住第 1～4 波计数。 |
| **坚决驳回 C** | 在 `exit_learner.py` 实现“马尔可夫最优停时贝尔曼 Q-learning 动态离场（Layer 2）” | 属二期跨阶段提议 | **一期严禁实现**。严格执行《二期动态出场层设计蓝图》：一期必须用无自由度固定障碍先筛出真入场并冻结，二期才开启动态离场配对学习。 |
| **坚决驳回 D** | 推翻现有管线搞“四层大重构” | 属推倒重来提议 | **严禁重构**。现有管线流式因果性与单笔成本对账（精确到小数点后 12 位）底座扎实，只做局部外科手术。 |

---

## 二、`v5.8.4` 准改清单：7 项精确外科补丁规约

请本地 Agent 严格在以下 7 项范围内完成 `v5.8.4`（更新 `__version__ = "5.8.4"`），并把本次 5 个验证脚本中的关键反例浓缩固化为正式单测 `test_34` ~ `test_38`：

### Patch 1（P0，`pipeline.py`）：修复 `next_open` 训练集单边封板崩盘幸存者偏差
- **定位**：`pipeline.py:1192-1195`（`Step A`）、`pipeline.py:2414`（消融套件）、`pipeline.py:2593`（板块 `LOSO`）。
- **改法**：
  1. 将 `train_elig_by_code[c]` 改为纯事前资格 `decision_elig_by_code[c]`（但须保证标签本身非尾部未到期，即各侧独立通过样本权重控制可成交性，**绝不要求 `lo.fillable & so.fillable` 同时为真**）。
  2. 在收集训练池（`_collect_pool` 及消融/`LOSO` 对应位置）时，令多单样本权重 `lw = lo.uniqueness_weight[m] * lo.order_filled[m].astype(np.float64) * (~lo.unsettled_at_cutoff[m]).astype(np.float64)`，空单样本权重 `sw = so.uniqueness_weight[m] * so.order_filled[m].astype(np.float64) * (~so.unsettled_at_cutoff[m]).astype(np.float64)`（并在对应 `_fit_models_on_pool` 各子模型拟合时严格传入非零权重行或使用 `sample_weight`，确保 `t+1` 一字跌停时多单真实成交的大亏 100% 进入训练集，而无法成交的空单权重为 `0.0`）。
- **验收断言（`test_34`）**：复现 `verify_q1_q2_q6.py` 的一字跌停陷阱序列，验证 `25` 次跌停崩盘的多单样本 100% 进入多头训练权重，模型对陷阱形态预测 `g_long < 0.0`（不再被骗出 `+0.63σ` 做多信号）。

### Patch 2（P1，`labels.py` + `stats_gate.py` + `pipeline.py`）：解耦各期限未结状态并保留封板浮亏压力口径
- **定位**：`labels.py:720-749`、`pipeline.py:677-683`、`stats_gate.py:905-1145`。
- **改法**：
  1. 在 `labels.py` 中，**严禁在 `any_unsettled_h` 分支把 `fillable[i]` 覆写为 `False`**！`fillable[i]` 必须纯粹代表入场是否成交（与 `order_filled[i]` 一致，且排除距离序列末尾不足 `h` 根棒的纯尾部未到期棒时按具体 `horizon` 判定）。
  2. 新增按期限独立的 `outcome_matured_by_h: dict[int, np.ndarray]`：某笔交易在 `h=3` 是否成熟完结，仅取决于 `i` 在 `h=3` 时是否已触障或正常超时解锁（`~unsettled_by_h[3][i]` 且距离末尾够 `3` 棒），**绝不允许第 15 棒才发生的 `h=12` 封板回溯抹除 `h=3` 第 11 棒已平仓的结果**。
  3. 在 `build_candidate_scorecard` 中，除保留已结清 `matured_filled_events` 外，在 `intended_events`（或 `matured_filled_events` 旁）新增保守全成交压力字段 `filled_incl_unsettled_expectancy_1t_sigma`（将 `unsettled_at_cutoff` 的期末盯市净浮盈亏一并纳入分子分母），并在日频账本 `_compute_daily_opportunity_net_series` 中对 `unsettled_at_cutoff` 按其盯市净值 `unsettled_mtm_net_1t_by_h[h]` 计入（绝不静默归零抹掉封板大亏）。
- **验收断言（`test_35`）**：第 8 棒开仓在 `h=3`（第 11 棒）已正常平仓、第 15..24 棒跌停锁死至末尾时，`horizon=3` 记分卡必须正常将该笔计入 `matured_filled`（`n_matured == 1`），且第 12 棒开仓被锁死至末尾的单子其盯市亏损完整反映在 `filled_incl_unsettled_expectancy_1t_sigma` 中。

### Patch 3（P1，`stats_gate.py` + `pipeline.py`）：记分卡升级“独立事件簇等权主口径”并补齐 `ex_top5pct`、`by_year`、`by_symbol`
- **定位**：`stats_gate.py:1047-1151`、`pipeline.py:905-935`。
- **改法**：
  1. 在 `build_candidate_scorecard` 中，对 `matured_ev` 按 `cluster_id` 聚合计算每个独立事件簇的平均净收益 `mean_r_1t(c)`、`mean_r_2t(c)` 与簇乐观胜负：新增并置顶 **`cluster_equal_weighted`** 核心字典，包含：
     - `n_clusters`
     - `cluster_net_win_rate_1t`（各簇 `mean_r_1t(c) > 0` 的等权比例）
     - `cluster_win_rate_ci95`（双侧 `[lcb95, ucb95]`，对簇等权均值做自助法或 Wilson/Clopper-Pearson 区间）
     - `cluster_expectancy_net_1t_sigma`（各簇 `mean_r_1t(c)` 的等权均值）与 `cluster_expectancy_net_2t_sigma`
     - `cluster_ex_top5pct_expectancy_1t_sigma` 与 `cluster_ex_top5pct_total_1t_sigma`（剔除收益最高的前 `max(1, ceil(0.05 * C))` 个大赢家簇后的均值与总和，当 `C >= 5` 时计算，否则置 `None`）
     （原未去重单笔口径保留在 `matured_filled_events` 内供对照，避免破坏既有字段兼容性。）
  2. 在 `build_candidate_scorecard` 内同步输出 `by_year`（按 `decision_close_ts` 所属年份分组的笔数、净胜率、净期望）与 `by_symbol`（各品种笔数、净胜率、净期望）。
  3. 在 `pipeline.py:_aggregate_evaluation_block`（`:905-935`）把底层已算出的 `ex_top5pct_net_1t_sum` 正式写入汇总输出字典，不再丢弃。
- **验收断言（`test_36`）**：复现“1 次 10 品种同棒全赢 + 4 次独立品种全亏”合成反例，验证 `cluster_equal_weighted["cluster_net_win_rate_1t"] == 0.20` 且 `cluster_expectancy_net_1t_sigma < 0.0`。

### Patch 4（P1，`data_guard.py` + `pipeline.py`）：跨年夜盘/`240m` 收盘锁、`+08:00` 时区自适应与具体合约代码去月份归一化
- **定位**：`data_guard.py:140-153, 461, 617, 834, 956`；`pipeline.py:379-400, 1083, 1683-1715`。
- **改法**：
  1. `clamp_session_close_ts:461`：当 `tf_seconds >= 14400`（`240m`）且早盘 `9*60 <= open_min < 11*60 + 30` 开盘时，国内日盘跨越午休棒的收盘上限设为当日 `15:00`（`day_start + 15 * 3600`），不再误截断到 `11:30`。
  2. 国内 `load_guarded_series` 与 `run_step_a_2025_on_series_dict:1083` 统一按 **K 线收盘时刻 `close_ts <= req_max_ts`** 过滤与锁界，彻底拦截 `2024-12-31 23:00` 开盘、`2025-01-01 02:30` 收盘的跨年棒混入 `2024 Step A` 导致 `2025 Step B` 死锁。
  3. `_parse_cutoff_close_ts` 增加 `is_shanghai_wall_clock: bool = False` 参数：对国内天勤墙上时钟序列（`not is_24x7` 且属国内交易所代码），若字符串带 `+08:00` 时区，直接取其上海墙上时钟字面时间转换为 `epoch_shanghai_wall_clock`（不再错误减 8 小时）；外盘真实 UTC 序列保持原 UTC 转换。
  4. `normalize_code`：对带交易所前缀的国内期货代码（`SHFE.`, `DCE.`, `CZCE.`, `INE.`, `GFEX.`, `CFFEX.`），剥离品种字母后的尾部合约数字（例如 `KQ.m@DCE.p2505` 或 `DCE.p2505` 统一归一为 `DCE.p`，`CZCE.AP505` 归一为 `CZCE.AP`），封死具体合约绕过 `OOB` 重入禁令。
  5. `run_zero_shot_oob_on_series_dict` 增加默认年份闭卷锁（未显式授权时禁止评估 `< 2025` 闭卷区或 `> bundle/cutoff` 未授权未来区），`--allow-unbounded-mt4` 保持默认下界不穿透未授权 `H1 (<2021)`。
- **验收断言（`test_37`）**：覆盖跨年夜盘 `240m` 衔接 `Step B` 不死锁、`+08:00` 与无后缀截点时间戳精确相等、`DCE.p2505` 重入 `OOB` 立即抛出 `DataBoundaryViolation`。

### Patch 5（P1，`models.py` + `pipeline.py`）：修复白盒规则树 `Track B` 离散并列静默与跨市场成本扣减
- **定位**：`models.py:475-567`、`pipeline.py:325-331, 775-780`。
- **改法**：
  1. `DistilledRuleTreeScorer` 训练目标改为**毛收益** `lgr_h[eval_horizon]` 与 `sgr_h[eval_horizon]`；在训练折阈值标定、折外评估、`OOB` 及实盘推理时，统一用树预测的毛收益减去当前品种当棒事前成本 `c1_ex_l / c1_ex_s` 得到净期望 `gb_l, gb_s`。
  2. 修复离散分位数并列全灭：在 `apply_symmetric_double_gate`（或新增针对离散规则树的 `allow_tie_at_positive_threshold: bool = False` 选项，仅在 `tau_diff > 1e-9` 时启用 `diff >= tau_diff - 1e-12`），确保当最优正期望叶子样本占比 `>= target_coverage` 时正常发出该最优叶子的信号而非静默归零。
  3. 为 `DistilledRuleTreeScorer.export_rules_text` 增加可选 `preprocessor` 参数，将折内 Z-score 切分阈值通过 `median + scale * thr_z` 还原为原始无量纲特征值附注显示。
- **验收断言（`test_36` / `test_38`）**：在 `verify_q3_q4_q5.py` 的离散阶跃正优势合成数据上，`Track B` 正常发出高胜率正期望信号（不再发 `0` 单），且多空翻转严格反对称。

### Patch 6（P2，`stats_gate.py` + `models.py` + `features.py`）：消除跨品种 Brier 辛普森偏误、生存矩阵共线性与 `F1` 中度回踩清零
- **定位**：`stats_gate.py:664-673`、`models.py:67-70, 220-265`、`features.py:118-128`。
- **改法**：
  1. `stats_gate.py:664-673`：`overall` 的 `bs_move_base` 改为按各品种自身的平均触障率 `mean(y_move, symbol)` 构造基准预测向量后求均方误差，消除跨品种基础活跃度差异带来的虚假 Brier 正增益。
  2. `models.py`：当障碍对称（`|tp_mult - sl_mult| <= 1e-9`）时，在主模型成对推理中对 `cif_l` 与 `cif_s` 执行代数镜像对称化（`f_plus_l_sym = 0.5 * (f_plus_l + f_minus_s)`，`f_minus_l_sym = 0.5 * (f_minus_l + f_plus_s)`），保证无论 `logistic` 还是 `hgb` 后端均满足 `|p_move_l - p_move_s| < 1e-12`。
  3. `models.py:67-70`：`_expand_person_period` 改为 `max_horizon - 1` 列步长独热编码（去掉基准步 `step 0`）并移除独立的 `is_late` 主效应列（在 `_augment_linear_interactions` 中直接由 `step_idx >= early_cutoff` 构造 `X * is_late` 交互项），彻底消除完全共线性与 `LineSearchWarning`，同时减少内存占用。
  4. `features.py:119`：`_run_one_sided_pullback_fsm` 的激活态结构失效条件由 `(uc < v60 - 0.25 * sig_t - tol) or ((v10 - v20) <= tol)` 改为 `(uc < v60 - 0.25 * sig_t - tol) or ((v20 - v60) <= tol)`，允许中度回踩短暂令 `MA10 <= MA20` 而不丢失波段序数 `ordinal` 与趋势年龄 `age`（同时保持 `< 1e-12` 对数镜像对称）。
- **验收断言（`test_38`）**：跨品种零择时能力下 `overall.delta_bs_move_vs_base <= 1e-6`；`1:1` 障碍下 `hgb` 的 `|p_move_l - p_move_s| < 1e-12`；`logistic` 训练零 `LineSearchWarning`；`verify_fishtail_reset.py` 4 波中度回踩序数依次递增为 `1, 2, 3, 4`。

### Patch 7（旁路，`forward_xray.py` + `exit_learner.py`）：对齐真实孵化器 JSON 字段与 `next_open` 成交首棒止损扫描
- **定位**：`forward_xray.py:146-172, 275-306, 362-378`、`exit_learner.py:105-135`。
- **改法**：
  1. `parse_incubator_json_guarded`：合并读取 `res = sig.get("result") or {}` 与 `mod = sig.get("model") or {}`；`fill_ts` 依次兼容 `entry.get("fill_time") or entry.get("entry_time") or entry.get("time")`；`exit_ts` 依次兼容 `res.get("exit_time") or res.get("close_time") or mod.get("exit_time") or mod.get("close_time")`；若有同口径扣费字段（或根据 `entry_price / exit_price / cost_spec` 可重算 `realized_net_1t_r`）则统一按净 `1t R` 做配对相减，且仅在双边均已完结的交易子集上计算 `paired_same_path_exit_vs_realized_delta_1t_r`。
  2. 回放前若传入 `cutoff_ts`，先调用 `slice_ohlc_series_to_close_cutoff(series, cutoff_ts)` 物理截断行情。
  3. 路径扫描与 `exit_learner` 起点对齐：当交易在 `open_ts[idx]` 开盘入场（`fill_ts` 命中 `open_ts[idx]`，即 `next_open` 成交棒本身）时，盘中最高/最低止损与 MFE/MAE 扫描从 **`j = idx`（成交当棒）** 开始（`range(0, 12)` / `idx .. idx + max_bars - 1`）；仅当在 `close_ts[idx]` 收盘入场（`signal_close`）时才从 `idx + 1` 开始。
- **验收断言（`test_37` / `test_38`）**：真实 `runner.py` 结构的孵化器 JSON 可正确拦截 `exit_ts > cutoff_ts` 的交易计入 `open_at_cutoff`，且 `bar 61` 开盘成交当棒暴跌触损单被准确识别为 `-1R` 止损（不再跳过首棒虚报盈利）。

---

## 三、完成 `v5.8.4` 后的执行路线（无缝衔接实跑）

1. 本地 Agent 完成上述 **Patch 1 ~ Patch 7** 及新增单测 `test_34 ~ test_38`（共计约 38 组纯合成单测）并跑通 `core_v1` + `self_learner` 双绿灯后，无需再开启任何支线重构。
2. 直接按《`self_learner v5.8.3 终审复核通过签收单与实跑放行令`》第三、四节的命令序列，启动 **MT4 外盘阶段一（`XAUUSD + OILUSD` `2021–2024` 双后端、`LOSO-WF`、修复后的 `F1` 消融及 `USDCNH` 只读死鱼盘探针）**，并在首站停靠汇报含**独立事件簇等权主口径（`cluster_equal_weighted`）+ `signal_close / next_open` 双轨对照**的首份候选成绩单。
