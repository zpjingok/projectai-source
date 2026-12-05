# Codex 时序设计与统计验证建议（v5.7.1）对标复核与 v5.8 实验规约

> **对标文档**：`self_learner_sequence_and_validation_2026-12-05.md`（针对 `quant_lib/self_learner` v5.7.1）  
> **复核基线**：`features.py`、`labels.py`、`models.py`、`stats_gate.py`、`pipeline.py`（v5.6 ~ v5.7.1）  
> **核心结论**：Codex 这份报告**质量非常高，且完全跳出了泛泛而谈**。首先它在纯内存反例上独立确认了我们 `v5.7` 的三项关键修复（双品种纯噪声置换检验回归 `p = 1.0`、常数同分拦截 `"不同分数不足"`、跨市场考试与训练品种重叠硬拦截）均已生效；随后提出的 **5 项建议中，现有引擎大约已覆盖 45% 的底层积木，另外 55% 精准击中了“固定滑窗特征无状态记忆”与“实时逐棒出分资格耦合未来窗口”两个真实盲区**。但落盘实现时，**必须额外加上一条 Codex 未显式提醒的硬护栏：状态机（回踩计数器）的对数多空镜像对称性（`< 1e-11`）**，否则会直接撞毁宪法铁律 1。

---

## 一、全景对标矩阵：现有引擎已考虑了什么 vs 真正缺什么？

| Codex 建议模块 | `v5.7.1` 现有代码**已具备**的部分 | `v5.7.1` **尚未覆盖的真实盲区** | 优先级与执行时机 |
| :--- | :--- | :--- | :--- |
| **1. 区分“一次深回踩持续三根”与“三次独立回踩”（离散状态机）** | 已有固定窗口内的连续顺序特征：<br>• `D1`：`extrema_order_10/20`（高低先后）、`signed_levy_area_10/20`（位移与扩幅先后）<br>• `B`：`consec_dir_count`、`inside_bar_count`<br>• `C`：`pierce_reclaim_10/20`、`pierce_reclaim_sum_20_10`、`ma20_whipsaw_10`<br>• `E1`：6 线全排列 `ribbon_perm_tau_full6` | **真盲区（高价值）**：现有 `A~E` 全部是**无记忆固定滑窗泛函**。`pierce_reclaim_sum_20_10` 对窗口求和，确实分不清“1 次连贴 3 根深回踩”与“3 次独立触线恢复再回踩”，也记不住当前均线多头排列已持续 5 根（趋势初段）还是 55 根（趋势末段）。 | **P1（高优研究项）**<br>做成镜像对称的 `F1` 家族，等 `2016–2024` 新库就绪后做首轮受控消融 |
| **2. 同批候选机会上的受控嵌套消融实验** | `run_step_a_ablation_suite`（`pipeline.py:1118`）支持同一时间折、同一障碍与费用下对比不同特征族（`ABC` vs `ABCD` vs `ABCDE`）。 | **真盲区（实验协议缺口）**：现有消融在**全量 K 线池**（90% 非回踩棒）上跑，条件结构信号容易被稀释；且缺少在同一组因果“当前收回”触发点上做 **`Base` vs `+年龄/深度` vs `+年龄/深度/回踩序号`** 的三阶剥离。 | **P1（与第 1 项绑定）**<br>无需动用 2025/2026 闭卷库，直接在开发段完赛 |
| **3. 拆解“会不会动 (`p_move`)”、“往哪边动 (`p_dir`)”与“扣费净收益”+ Brier 评分** | **已具备 75% 底座**：<br>• `DiscreteCompetingRisksModel.predict_cif`（`models.py:425`）**已经直接算出** `f_plus`、`f_minus`、`p_move = f_plus + f_minus` 与 `p_dir_given_move = f_plus / (f_plus + f_minus)`！<br>• `VolatilityOnlyBaseline` 已单独预测纯波动触障率；`stats_gate.py:27` 已统计成交信号的实际 `p_move` 与 `p_dir`。 | **差最后临门一脚（25% 缺口）**：`pipeline.py:402` 在调用 `ga_l, _ = model_a.predict_net_edge(...)` 时把第二个返回值 `cif` 丢掉了！因此报告里还没有输出折外全机会池的 **Brier 分数差（`ΔBS_move`、`ΔBS_dir`）**、概率校准分桶表，以及“每次机会净收益 vs 每笔成交净收益”并列对照。 | **P0（立刻补齐，仅需 ~40 行代码）**<br>一针见血区分特征到底预测“方向”还是只预测“波动” |
| **4. 控制跨品种共同宏观冲击与跨配置多次择优偏差** | **已具备 60% 防线**：<br>• `synchronized_circular_shift_test`（`stats_gate.py:258`）对所有品种施加**同一时间平移量 `u`**，保留共同宏观冲击零分布<br>• `deduplicate_event_clusters` 将同向并发信号折叠为 1 个事件簇<br>• `leave_one_sector_out`（事后剔除板块重算均值）与单次报告内 4 期限 BH-FDR。 | **两处真缺口**：<br>1. 现有 `leave_one_sector_out` 是**预测完事后删板块**（训练预处理器、模型和门槛时目标板块仍在池中），不是真正的**训前整板块留出（LOSO-WF）**。<br>2. 现有 BH-FDR 只管单次运行的 4 个 `horizon`，不管跨周期/跨障碍/跨特征族的多次挑冠军。 | **P1（十年大库开跑前必加）**<br>加 `LOSO-WF` 验证模式 + 追加式 `experiment_trial_ledger.jsonl` 全局台账与时间块重抽样检验 |
| **5. 将“最新一根可实时出分”与“未来标签已成熟”解耦** | 历史训练与折外评估在“已成熟样本”上无未来函数泄漏（特征本身严格因果）。 | **100% 实锤工程缺陷（接实盘/逐棒回放必踩坑）**：<br>`labels.py:394` 写了 `if i + max_horizon >= n: continue`，导致序列末尾最后 12 根 K 线的 `fillable[i] = False` 且 `cost_1t_sigma[i] = NaN`；而 `pipeline.py` 用 `fillable` 做打分掩码并读取 `lo.cost_1t_sigma`！结果最新刚收盘的第 `n-1` 根 K 线**拿不到实时预测分**，必须等未来 12 根走完才会突然变成“有资格出分”。 | **P0（最高优工程补丁，立刻修）**<br>在把冻结模型接入 `live_monitor` 或 `forward_xray` 前必须彻底拆开 |
| **6. 离岸人民币 `USDCNH 2023–2024` 死鱼盘抗乱开仓探针（阴性对照）** | `run_zero_shot_oob_on_series_dict` 已输出 `track_a_coverage` 与固定阈值 `ma60_baseline` 笔数；`features.py:305` 已有 `cost_floor_mask` 死水底线。 | **只读报表缺 4 个关键拆解量**：未单列**成本底线通过率**、**相对 `MA60` 出手收缩比**、**剥离点差大小后的同摩擦纯形态出手率**（因现版 `MA60` 不扣成本而主模型扣成本），以及**真正同笔数 Top-K 的 `MA60` 残余净损对照**。 | **P0（顺手补入，纯只读报表增强）**<br>零模型逻辑改动、严禁反向调参，专查趋势策略在窄幅护盘市的假阳性 |

---

## 二、逐项深度剖析与防踩坑实现规约（可直接交本地 Agent 落地 `v5.8`）

### 1. 针对第 5 项（P0 必做）：三态分离——拆开“当下可出分”、“开仓已成交”与“未来结果已成熟”

#### 源码病灶精确定位
1. `labels.py:394-417`：当 `i + max_horizon >= n` 时直接 `continue`，导致最后 `max_horizon`（12）根 K 线的 `fillable[i]` 恒为 `False`，且 `cost_1t_sigma[i]` 保持 `np.nan`。
2. `pipeline.py:394-407` 与 `pipeline.py:1040-1050`：`elig_by_code` 强依赖 `long_by_code[c].fillable & short_by_code[c].fillable`，且 `_score_symbols_with_fitted` 把 `lo.cost_1t_sigma[m]` 传给 `model_a.predict_net_edge(...)`。

#### 严格无泄漏的三态重构方案
将原本混在一起的 `fillable` 拆解为三个时间边界完全清晰的布尔状态，并单独计算决策时刻已知的参考摩擦成本：

1. **状态一：`can_score_now[i]`（实时出分资格，100% 仅依赖 `<= i` 时刻信息）**
   - 计算决策时刻摩擦比（对所有 `sigma_log[i] > 1e-10` 的 K 线均计算，绝不截断末尾 12 根）：
     ```python
     decision_cost_1t_sigma[i] = (cost_1t_price / series.close[i]) / sigma_log[i]
     ```
   - `signal_close` 模式下：`can_score_now = eval_window_mask & feats.valid_mask & feats.cost_floor_mask & (~series.is_limit_lock)`。
   - `next_open` 模式下：在 `i` 收盘发出挂单指令时，`i+1` 尚未开盘，因此 `can_score_now = eval_window_mask & feats.valid_mask & feats.cost_floor_mask`（使用 `decision_cost_1t_sigma[i]` 出分与产出拟下订单 `intended_signal[i]`）。
2. **状态二：`order_filled[i, dir]`（订单实际成交资格）**
   - `signal_close` 模式：等于 `can_score_now[i]`（收盘非一字锁板即可按收盘基准成交）。
   - `next_open` 模式：需 `i + 1 < n` 到达后，检查 `series.limit_lock_dir[i + 1] != dir` 才置为 `True`（若 `i+1` 同向一字涨跌停封死则挂单无法成交，记为未成交机会）。
3. **状态三：`outcome_matured[i]`（未来评估窗口已走完，仅供训练与历史打分统计使用）**
   - `can_score_now[i] & order_filled[i, +1] & order_filled[i, -1] & (i + max_horizon < n)`（且未因逆向跌停连续封板越过序列末端 `n - 1`）。
4. **强制验收单测（`test_20_streaming_bar_by_bar_vs_batch_parity`）**：
   - 给定任意冻结 `FrozenStepABundle` 和长度 `N = 150` 的行情序列，从 `t = 80` 循环到 `149`，每次只截取前缀 `series[:t+1]` 调用新增函数 `predict_frozen_bundle_live(bundle, series[:t+1])`，取最后一根 `[-1]` 的 `can_score_now`、`g_long`、`g_short`、`s_sym` 与 `intended_signal`，必须与一次性传入完整 `series[:150]` 批量算出的第 `t` 根结果**逐比特完全一致（误差 `< 1e-13`）**！

---

### 2. 针对第 1 项（P1 核心特征实验）：新增 `F1` 家族——严格对数镜像对称的因果回踩状态机（Mirror-Symmetric Pullback FSM）

> **关键架构护栏（Codex 未显式强调，但落代码时生死攸关）**：  
> 项目现有的 `trend_youth_vigor_v1.py` 是面向常规多头/趋势过滤设计的，若直接把算术均线差或无符号整数计数器（`1, 2, 3`）塞进 `self_learner/features.py`，在价格反射变换 $P'_t = A^2 / P_t$ 下，算术均线会发生詹森不等式偏移，无符号序号也无法满足 `parity = ±1`，会立刻导致 `test_01_strict_log_mirror_symmetry` 挂掉并污染 `DoubleGateDecision` 的多空公平性！

#### 严格满足 `< 1e-12` 代数镜像对称的 `F1` 状态机定义
全部运算必须在**纯对数价格空间** `lc = ln(close), lh = ln(high), ll = ln(low)` 与对数均线 `ma_k = sma_log(lc, k)` 上定义，并用**完全相同的参数阈值**分别对多头极性 `d = +1` 与空头极性 `d = -1` 运行同一个纯函数 `_run_one_sided_pullback_fsm(d * lc, d_high, d_low, sigma_60)`：
- 当 `d = +1` 时，`u_c = +lc`, `u_fav = +lh`, `u_adv = +ll`；
- 当 `d = -1` 时，`u_c = -lc`, `u_fav = -ll`, `u_adv = -lh`（注意反射变换 $P' = A^2/P$ 下 $\ln P' = 2\ln A - \ln P$，常数平移 $2\ln A$ 在所有均线差与价格减均线中**100% 精确抵消**，多头状态机在 $P'$ 上的输出与空头状态机在 $P$ 上的输出**代数恒等**！）。

单侧状态机 `_run_one_sided_pullback_fsm` 在每根已收盘 K 线 `t` 的因果转移规则（仅用 `<= t` 数据）：
1. **趋势阶段确认与年龄计数（`age_d[t]`）**：
   - 定义多尺度顺向开口条件 `aligned_raw[t]`：`ma_5[t] > ma_10[t] > ma_20[t] > ma_60[t]` 且 `(ma_10[t] - ma_60[t]) / sigma_60[t] >= 0.30`。
   - **保存确认时刻**：只有当 `aligned_raw` 连续满足 `K_confirm = 3` 根已收盘 K 线时，趋势状态 `active` 才在第 3 根收盘激活（`age_d = 1`，绝不回填前两根！），此后每维持一根 `age_d += 1`。
   - **结构失效归零**：一旦收盘跌破慢线保护垫 `u_c[t] < ma_60[t] - 0.25 * sigma_60[t]` 或快慢均线死叉 `ma_10[t] <= ma_20[t]`，立刻重置 `active = False, age_d = 0, ord_d = 0, in_pullback = False, cur_depth_d = 0.0`。
2. **独立回踩序号（`ord_d[t]`）与截至当下的回踩最深幅度（`cur_depth_d[t]`）**：
   - 在 `active == True` 期间：
     - **进入回踩区（计次锁死防连跳）**：若当前 `in_pullback == False`，且当根最不利端触及或刺穿 `MA20` 缓冲带（`u_adv[t] <= ma_20[t] + 0.15 * sigma_60[t]`），则开启一次新回踩：`in_pullback = True`，`ord_d = min(ord_d + 1, 5)`，并初始化本次回踩深度 `cur_depth_d = max(0.0, (ma_20[t] - u_adv[t]) / sigma_60[t])`。
     - **回踩持续期（连续贴线不加序号！）**：只要 `in_pullback == True` 且尚未满足恢复解锁条件，`ord_d` 保持不变，仅因果更新截至 `t` 的最大逆向穿透深度：`cur_depth_d = max(cur_depth_d, (ma_20[t] - u_adv[t]) / sigma_60[t])`。
     - **当前收回触发器（`reclaim_now_d[t]`）**：当 `in_pullback == True` 且当根收盘重新站回 `MA20` 之上（`u_c[t] > ma_20[t]` 且当根实体顺向 `u_c[t] > u_open[t]`）时，`reclaim_now_d[t] = 1`。
     - **恢复脱离解锁（允许计下一次独立回踩）**：只有当价格明确脱离 `MA20` 粘连区——即收盘站上 `MA10` 之上一定安全垫（`u_c[t] >= ma_10[t] + 0.25 * sigma_60[t]` 且离上次触线至少间隔 2 根），才将 `in_pullback` 重置为 `False`、`cur_depth_d = 0.0`，允许后续再次回落时计为第 `ord_d + 1` 次回踩！

由此组合出 4 个严格奇偶对称的无量纲特征（注册为特征族 `F1`）：
- `fsm_regime_age_norm = tanh((age_bull - age_bear) / 24.0)`（`ODD, parity = -1`）
- `fsm_pullback_ordinal = (ord_bull - ord_bear) / 5.0`（`ODD, parity = -1`，离散阶梯 `±0.2, ±0.4, ...`）
- `fsm_pullback_max_depth = clip(cur_depth_bull - cur_depth_bear, -6.0, 6.0)`（`ODD, parity = -1`）
- `fsm_reclaim_trigger = float(reclaim_now_bull - reclaim_now_bear)`（`ODD, parity = -1`，取值 `-1, 0, +1`）

> **数学性质验证**：因为 `ma_5 > ma_10 > ma_20 > ma_60` 与 `ma_5 < ma_10 < ma_20 < ma_60` 互斥，同一时刻多空至多一侧激活；在价格取镜像 $P' = A^2/P$ 时，`bull(P') == bear(P)` 且 `bear(P') == bull(P)`，上述 4 个特征全部精确满足 $f(P') = -f(P)$（浮点误差 `< 1e-12`）！

---

### 3. 针对第 2 & 第 3 项（P0/P1）：同批机会受控三阶消融 + 竞争风险 Brier 分数拆解

完全采纳 Codex 的“单一焦点实验”与概率拆解设计，避免在大样本池里盲目乱试：

#### A. 折外 Brier 评分与校准拆解（补入 `stats_gate.py` 与 `pipeline.py`）
在 `_score_symbols_with_fitted` 中保留 `DiscreteCompetingRisksModel.predict_net_edge` 返回的 `cif_long` 与 `cif_short`，对每个验证折同一批成熟候选机会计算：
1. **会不会动（波动/触障预测力）**：在全部成熟候选样本 $i \in \mathcal{M}$（样本量 $N_{\text{opp}}$）上，令 $y^{\text{move}}_i = \mathbb{I}(|\text{event\_code}_{i,H}| = 1)$，预测概率 $p^{\text{move}}_i = f_{+,i}(H) + f_{-,i}(H)$（由对数对称性，多空两侧 $p^{\text{move}}$ 恒等）：
   - $\mathrm{BS}_{\text{move}} = \frac{1}{N_{\text{opp}}} \sum_{i \in \mathcal{M}} (p^{\text{move}}_i - y^{\text{move}}_i)^2$
2. **往哪边先动（纯方向预测力）**：在实际发生触障的子集 $\mathcal{M}_{\text{hit}} = \{i \in \mathcal{M} : |\text{event\_code}_{i,H}| = 1\}$（同时报告触障率 $|\mathcal{M}_{\text{hit}}| / N_{\text{opp}}$）上，令多头方向真实标签 $y^{\text{dir}}_i = \mathbb{I}(\text{long\_event\_code}_{i,H} = +1)$，预测条件概率 $p^{\text{dir}}_i = \frac{f^{\text{long}}_{+,i}(H)}{\max(f^{\text{long}}_{+,i}(H) + f^{\text{long}}_{-,i}(H), 10^{-12})}$：
   - $\mathrm{BS}_{\text{dir}|\text{move}} = \frac{1}{|\mathcal{M}_{\text{hit}}|} \sum_{i \in \mathcal{M}_{\text{hit}}} (p^{\text{dir}}_i - y^{\text{dir}}_i)^2$
3. **是否值得下单（固定机会池双口径净收益）**：
   - 并列输出 **每次候选机会净收益（Net Return per Opportunity，未出手记 `0`）**、**每笔实际成交净收益（Net Return per Filled Trade）**、**实际触发成交率（Trigger / Fill Coverage）**，以及预测概率分桶校准表（如 `[0.50-0.55), [0.55-0.60), [0.60-0.65), [0.65+)` 的预测均值 vs 实际胜率，并按品种拆列）。

#### B. 同批“当前收回”机会的三阶嵌套比赛（严防两个选择偏差陷阱）
在 `2016–2024` 开发池上固定同一周期（如 `60m`）、同一障碍（`sym_1_1, H=8`）、同一因果候选掩码 `opp_mask = can_score_now & (fsm_reclaim_trigger != 0)`（**注意：绝不限制 `ordinal == 1`，也绝不事后筛选最终走出过二次回踩的行情！**），在同一批候选时点上跑三组模型：
- **`M0（基础几何组）`**：`ABCD + E1..E6`（只有当根距离、均线排列开口、窗口内形状与成本，无状态机记忆）
- **`M1（年龄+深度组）`**：`M0 + fsm_regime_age_norm + fsm_pullback_max_depth`（故意隐去回踩序号 `fsm_pullback_ordinal`）
- **`M2（完整顺序组）`**：`M1 + fsm_pullback_ordinal`

**判读准则（零主观争论）**：
- 先看 `ΔBS_dir(M0 -> M2) = BS_dir(M0) - BS_dir(M2)` 是否显著 `> 0` 且扣费每次机会净收益提升；
- 再看关键剥离项 **`ΔBS_dir(M1 -> M2)`**：只有当拿掉“回踩序号”后方向评分和扣费净收益明显回落，“第几次独立回踩”才真正拥有超越趋势年龄和回踩深浅的独立方向 Alpha；若只改善 `BS_move` 而不改善 `BS_dir`，则归入波动率/活跃度预警层，绝不强塞进方向入场门槛。

---

### 4. 针对第 4 项（P1 十年大库防过拟合护栏）：训前整板块留出（`LOSO-WF`）+ 全局实验台账（`Trial Ledger`）

1. **升级版 `LOSO-WF`（Pre-Fit Leave-One-Sector-Out Walk-Forward）**：
   - 保留现有 `stats_gate.py:401` 的事后集中度诊断，同时在 `pipeline.py` 新增 `--validation-scheme loso_wf`：
   - 对每个时间向前折 `fold` 和每个板块 $S \in \{\text{黑色}, \text{有色}, \text{能化}, \text{农产品}, \text{股指/国债}\}$：在拟合 `TrainFoldPreprocessor`、`DiscreteCompetingRisksModel` 与双门槛 `tau_abs / tau_diff` **之前**，先把板块 $S$ 的全部品种从训练池物理剔除，仅用其余板块的历史折训练，再对板块 $S$ 的未来验证折做零重拟打分！
   - 不确定性估计采用 **跨品种同步时间块自助法（Synchronized Calendar-Block Bootstrap）**：按固定日历块（如每块 10 个交易日）把同一时间段内所有品种的验证结果整块一起抽样，完整保留宏观共振相关性。
2. **追加式全局尝试台账（`experiment_trial_ledger.jsonl`）与 White Reality Check**：
   - 只要在开发池跑过一次配置（无论结果好坏、是否半途放弃），自动向 `out_dir/experiment_trial_ledger.jsonl` 追加一行不可篡改记录（包含参数签名哈希、特征族、周期、障碍、各折日度净收益序列摘要）。
   - 在挑选最终晋级 `2025 OOT-1` 的候选冻结包前，读取台账内**全部历史尝试配置**，对日度/时间块净收益增量矩阵执行 **White's Reality Check / Stationary Bootstrap Max-Statistic 检验**，确证冠军配置在扣除“挑冠军运气（Data Snooping）”后依然显著优于 `MA60` 与零基准。

---

### 5. 针对补充项（P0 纯只读报表增强）：离岸人民币 `USDCNH 2023–2024`“死鱼盘抗乱开仓探针”规约

#### 统计定位与铁律边界
- **正负双向互补体检**：黄金/原油（`XAUUSD` / `OILUSD`）检验的是**真趋势召回率（Sensitivity）**，而把已开封的离岸人民币 `2023–2024` 单独作为**“死鱼盘抗乱开仓探针（Negative Control / Specificity）”**，专门检验趋势策略最容易漏查的假阳性——在政策护盘与窄幅均值回归市里盲目高频出手（且局部极小波动率 `sigma` 会把常规 ATR/波动率配仓推高至 `25x ~ 40x` 名义杠杆导致反复失血）。
- **只读铁律**：该探针**仅做只读体检报表增强，不改任何特征、模型权重或双门槛逻辑，更严禁为了压低 `USDCNH` 出手率去反向调参**（否则独立照妖镜会退化为对单一汇率政策区间的过拟合）。

#### 补入 `run_zero_shot_oob_on_series_dict` 的 5 项只读诊断字段与执行核查
在 `pipeline.py` 的跨市场盲测报表中，按每个品种（`per_symbol_silence_diagnostics[code]`）及汇总层新增以下纯只读统计量：

1. **`cost_floor_pass_rate`（机械死水底线通过率——剥离“底线自动挡”）**：
   - 定义在评估窗口特征有效棒 `V = eval_window_mask & feats.valid_mask` 上：`sum(V & feats.cost_floor_mask) / max(1, sum(V))`，同时回显该品种中位摩擦比 `median_cost_1t_sigma`，先把底层物理过滤器挡掉的死水棒单独剥离出来。
2. **`actual_net_coverage`、`ma60_coverage` 与 `shrinkage_vs_ma60`（可交易棒内的实际闭嘴程度）**：
   - 严格限制在通过成本底线的可交易成熟棒 `E` 上计算：主模型实际出手率 `actual_net_coverage = N_sig(Track A) / |E|`、`MA60` 基准出手率 `ma60_coverage = N_sig(MA60) / |E|`，以及**主模型相对 `MA60` 出手收缩比** `shrinkage_vs_ma60 = actual_net_coverage / max(ma60_coverage, 1e-12)`。
3. **`ref_friction_coverage` 与 `mean_gross_edge_sigma`（关键增补：剥离“点差扣减”与“纯形态识破震荡”）**：
   - **源码级原因**：现版 `pipeline.py:434` 中 `MA60`（`|ma60_slope_8| > ma60_thr`）不仅除以极小的局部 `sigma`（导致死鱼盘几分钱微漂移也被放大触发），而且**完全不扣交易成本**；而 `Track A` 在 `predict_net_edge` 中自带 `- cost_1t_sigma`。
   - 为确证主模型闭嘴是**真看懂了死鱼盘均线缠绕/假突破形态**，而非仅仅因为 `USDCNH` 点差占波动比高于黄金而被动扣掉，顺手只读计算一次**对齐黄金同等待遇摩擦（固定 `ref_cost_sigma = 0.05`）下的主模型假想出手率 `ref_friction_coverage`** 以及税前总优势均值 `mean_gross_edge_sigma`——若在 `0.05 sigma` 低摩擦假想条件下出手率依然显著低于黄金/原油及 `MA60`，即为模型靠纯 OHLC 结构识破震荡市的铁证！
4. **`residual_net_1t_mean` vs `ma60_top_k_matched_net_1t_mean`（真正“同笔数等频”残余损耗对照）**：
   - 当主模型在可交易棒 `E` 上残余触发 `K = N_sig(Track A)` 笔（`K > 0`）时，除对比冻结阈值 `MA60`（通常出手笔数远多于 `K`，不等频）外，在 `E` 内取 `|ma60_slope_8|` 最强的 **Top-`K` 根 K 线**（按对应斜率正负定多空）计算单笔扣费净收益均值 `ma60_top_k_matched_net_1t_mean`，实现严格同频的残余失血对照。
5. **真实点差入参校验与配仓杠杆职责隔离**：
   - 运行 `USDCNH` 探针时，严禁落入默认 `1 tick = 0.00001`（近乎零摩擦，会导致 `cost_floor_mask` 与 `cost_1t_sigma` 双双失真），必须按 MT4 离岸人民币真实典型点差折算传入 `--external-tick` 与 `--external-fee-ticks`（如 `15~30` 微点）；
   - 针对低波动品种把波动率配仓推至 `25x ~ 40x` 的高杠杆失血问题，明确由**外部组合/执行风控壳施加单品种名义杠杆上限硬帽（`max_notional_leverage`）**解决，绝不让入场自学习引擎背负头寸杠杆职责。

---

## 三、建议施工顺序（与当前天勤数据下载节奏无缝衔接）

1. **当下立即可做（不等全量数据下完，纯内存单测即可闭环）**：
   - **Step 1（P0）**：修补 `labels.py` 与 `pipeline.py` 的三态资格解耦（`can_score_now` / `order_filled` / `outcome_matured`），新增 `predict_frozen_bundle_live` 与 `test_20` 逐棒流式等价单测。
   - **Step 2（P0）**：在 `_score_symbols_with_fitted`、`stats_gate.py` 与 `run_zero_shot_oob_on_series_dict` 中一次性补齐两块纯只读评估/报表增强：① 竞争风险 `CIFPrediction` 的折外 `BS_move`、`BS_dir_given_move`、校准分桶与“每次机会 vs 每笔成交”双口径净收益；② `USDCNH` 死鱼盘探针所需的 5 项只读沉默度与同频 Top-K 残余损耗诊断字段。
   - **Step 3（P1）**：在 `features.py` 实现对数空间镜像对称的 `F1` 回踩状态机（4 个特征），并通过 `test_01_strict_log_mirror_symmetry`（误差 `< 1e-12`）与因果截断测试（`test_02`）。
2. **等天勤专业版 `tq-pro-archive` 落盘合成完毕后第一轮实验**：
   - 严格不动 `2025 OOT-1` 和 `2026 Vault`，仅在 `2016–2024` 开发池上执行 Codex 建议的**第一道受控实验**（`M0` vs `M1` vs `M2` 同批收回机会对比 + `LOSO-WF` 整板块训前留出核查），并在外盘互考时同步跑通黄金/原油（查真趋势召回）+ `USDCNH 2023–2024`（只读查死鱼盘闭嘴能力）的正负双向体检。
