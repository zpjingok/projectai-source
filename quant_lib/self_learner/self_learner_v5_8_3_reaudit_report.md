# `quant_lib/self_learner` (v5.8.3) 独立只读可复现技术审查报告

**一句总判断**：当前实际源码版本为 **`v5.8.3`**（非上次观察到的 `v5.7.1`，见 [__init__.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/__init__.py#L24)），适合作为**固定简单障碍离场下的单棒/短窗（`<=6` 棒）局部特征筛选器与流式打分原型**；但凡涉及**次棒开盘成交（`next_open`）实盘期望、跨品种并发信号的真实独立胜率、规则树蒸馏（`Track B`）候选发现、中深回踩波段序数演化、动态持仓离场学习、以及前向孵化账本归因（`forward_xray`）**的研究结论，当前均存在已复现的代码偏差或口径失真，不能直接采信。

> [!IMPORTANT]
> **只读与闭卷合规声明**
> - 本次审查对工作区 `/Users/zpjing/Downloads/ProjectAI/S_Research` 执行 **100% 严格只读**：零修改源码、零读取真实行情（`market-data/`、`mt4/`、`strategy-research-v2/`）与前向实盘状态（`live_monitor/state/`）、零开启 `Val_Pre2025` 或 `MT4` 弹匣；全部 Python 验证均通过 `PYTHONDONTWRITEBYTECODE=1` 配合 `.venv/bin/python -B` 在纯内存合成 OHLC 上执行。
> - 复验脚本与完整合成输出保存在会话暂存目录：[verify_q1_q2_q6.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_q1_q2_q6.py)、[verify_q3_q4_q5.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_q3_q4_q5.py)、[verify_temporal_seq.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_temporal_seq.py)、[verify_streaming_and_f1.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_streaming_and_f1.py)。

---

## 〇、四层能力边界独立判定（证据支持到哪一步）

| 能力层级 | 独立判定 | 证据支持到的边界 | 证据断裂点（尚未支持的部分） |
| :--- | :--- | :--- | :--- |
| **1. 识别历史形态** | **局部成立，跨波段序数不成立** | 默认 `A..E` 共 `140` 列特征可无前视表达 `<=6` 棒局部 K 线演化（`D1` 极值先后与有向 Lévy 面积）及瞬时均线几何（`B/C`）；合成 6 棒排列正对照中 `hgb` 样本外扣费胜率达 `98.6%`（[verify_temporal_seq.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_temporal_seq.py)）。 | 主库 [quant_lib/regimes/](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/CANONICAL_10_CATALOG.md) 的 11 个状态机**零接入**；内置可选 `F1` 默认关闭，且只要中度回踩令 `MA10 <= MA20`（即使价格高居 `MA60` 上方 `+7.2σ`），波段计数与趋势年龄即归零，第 1 至第 4 波全部误标为“第 1 次回踩”（[features.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/features.py#L119-L120)）。 |
| **2. 预测未来波动** | **单品种内有效，跨品种汇总失真** | 单品种内提供了 `p_move` 对齐单侧 `VolatilityOnlyBaseline` 的 Brier 对比（[models.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/models.py#L698-L779)）；零漂移随机游走单测中两者差异 `< 0.02`。 | 汇总层 `overall` 的 `bs_move_base` 用跨品种混合均值做基准（[stats_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py#L664-L673)），品种间基础活跃度不同但毫无择时能力时，仍虚报 `+0.135` 的 Brier 提升；且 `1:1` 对称障碍下 `hgb` 多空镜像的 `p_move` 最大偏差达 `0.145`。 |
| **3. 预测方向** | **合成非线性规律可检出，但受幸存者偏差与簇膨胀污染** | 合成跨族非线性方向规律下，冻结 `hgb` 在新样本 `Step B` 检出 `95.7%` 扣费胜率（线性 `logistic` 仅 `62.7%`）；纯噪声 12 组搜索经 `WRC vs_zero` 检验 `p = 0.804` 未虚报显著。 | ① `next_open` 训练池用双边同时可成交过滤样本（[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L1193)），100% 删掉次棒一字跌停崩盘样本，把真实期望 `-1.939σ` 的陷阱学成预测 `+0.630σ`；② `candidate_scorecard` 的胜率与期望未按独立事件簇去重加权（[stats_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py#L1075-L1089)），真实簇胜率 `20.0%` 被报成 `71.4%`。 |
| **4. 形成账户收益** | **未闭环（仅到固定障碍单事件研究层）** | 单笔标签层已实现 `1t/2t` 双边手续费、跳空穿损、同棒双触悲观优先与封板顺延结算（[labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py#L540-L749)）。 | 引擎无动态离场学习，不输出账户最大回撤 R、回撤持续期、按年份拆表、按品种记分卡；计算出的剔除前 5% 大单指标在汇总时被丢弃（[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L905-L935)）；前向诊断 [forward_xray.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/forward_xray.py#L146-L155) 与孵化器 JSON 字段失配且漏扫入场首棒止损。账户级评估须由下游 [e08_backtest/core_v1](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/timeline.py) 承接。 |

---

## 三（前置导航）、真实调用链追踪、流转图与单测核查

### 1. 信号从已收盘行情到报告输出的完整路径流程图

```mermaid
flowchart TD
    subgraph S0["1. 已收盘行情与边界门卫 (data_guard.py)"]
        A1["国内 load_guarded_series / 外盘 load_external_ohlc_series / MT4 SQLite"] --> A2["OHLCVSeries (bar t 已收盘: open_ts[t], close_ts[t], limit_lock_dir[t], cost_spec)"]
    end

    subgraph S1["2. 纯因果特征与成本底线 (features.py — 仅读 <= t)"]
        A2 --> B1["compute_feature_frame: 默认 A..E 140列 (可选 +F1 共144列, 首有效棒 idx=615)"]
        B1 --> B2["can_score_now[t]: eval_window & valid_mask & cost_floor_mask (& signal_close下 ~is_limit_lock[t])"]
        B1 --> B3["decision_cost_1t_sigma[t]: 按 bar t 收盘波动率折算事前 1t 成本"]
    end

    subgraph S2["3. 决策分流：实时打分 vs 历史训练/评估 (pipeline.py + models.py)"]
        B2 & B3 --> C_LIVE["实时推理 predict_frozen_bundle_live(bundle, series[:t+1])<br/>零读取 t+1，保留最新 12 棒尾部，输出 g_long, g_short, intended_signal"]
        B2 & B3 --> C_HIST["历史评估资格 _build_decision_elig_mask: 额外截断 idx < n - 12"]
    end

    subgraph S3["4. 次棒成交与未来结果成熟 (labels.py — 最早读 t+1，最晚读 t+24 或封板开板棒)"]
        A2 --> D1["成交判定 (signal_close 读 bar t; next_open 最早读 bar t+1 open 与 limit_lock_dir[t+1])"]
        D1 --> D2["障碍扫描: horizons=(3,5,8,12) 读至 t+12 (next_open 读至 t+12); MFE/MAE post-escape 读至 t+24; 连续逆向封板读至开板棒 k_un"]
        D2 --> D3["真实成本扣减: 成交价实现波动率折算双边手续费 + 1t / 2t / 3t / 跨夜费用"]
    end

    subgraph S4["5. 训练池门控 vs 统计报告 (pipeline.py + stats_gate.py)"]
        C_HIST & D3 --> E_TR["训练折门控 train_elig: build_fold_masks(close_ts, outcome_end_ts)<br/>⚠️ 缺陷: 要求 long.fillable & short.fillable 同时成立，误删 t+1 单边封板崩盘"]
        E_TR --> E_FIT["折内去冗余 + Z-score -> Track A (离散竞争风险) / Track B (镜像浅树) / 3-Class / 分位数层 / Vol基准"]
        E_FIT & C_HIST & D3 --> E_EVAL["评估与报告: _filter_exec_signals 单边过滤 -> candidate_scorecard (三母数) / Brier校准 / 波动分层 / WRC日账本"]
    end

    subgraph S5["6. 前向账本回放 (forward_xray.py + exit_learner.py — 独立旁路，未接入 Step A/B)"]
        F1["live_monitor/incubator JSON"] -. "⚠️ 字段失配 (time / model.exit_time)" .-> F2["forward_xray 路径回放 + exit_learner 4套固定离场菜单 (⚠️ 漏扫 idx 首棒且毛R减净R)"]
    end
```

**关键分界核实结论**：
1. **训练与实时预测在哪里分开**：在 [pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L539-L674) 的 `predict_frozen_bundle_live` 分开。实时路径只调用 `compute_feature_frame`、`_build_can_score_now_mask` 与 `compute_decision_cost_1t_sigma`，完全不调用 `compute_barrier_outcomes`，不读 `t+1`，也不裁掉最后 `12` 根棒；历史训练与批量评估走 `_prepare_symbol_features_and_outcomes` + `_build_decision_elig_mask`，强制截掉末尾 `max_horizon=12` 根棒。
2. **标签、费用和可成交性在哪里进入**：事前发单门槛扣减的是 `t` 收盘估算的 `decision_cost_1t_sigma`（[labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py#L365-L398)）；真实成交状态 `order_filled`、跳空穿损、封板顺延与事后 `net_ret_1t_sigma / net_ret_2t_sigma`（含跨夜费率切换）均在 `compute_barrier_outcomes`（[labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py#L540-L749)）进入。
3. **哪些信息最早在 `t+1` 才可获得**：`next_open` 模式的实际成交价 `open[t+1]`、次棒一字封板方向 `limit_lock_dir[t+1]`（决定多单或空单能否在 `t+1` 成交）、以及所有期限（`h >= 1`）的实际触障路径与跨夜标志。
4. **回踩序号状态机是否接入**：主库 [quant_lib/regimes/](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/CANONICAL_10_CATALOG.md) 下的 11 个标准状态机（如 `trend_youth_vigor_v1`、`ma2035_orbit_v2`、`seq_arc_cascade_v2`）**完全未接入** `self_learner`。`self_learner` 在 [features.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/features.py#L56-L181) 自建了一个 4 列 `F1` 状态机，但 `ALL_FAMILIES` 与 CLI 默认 `--families all_abcde` **均未包含 `F1`**（[features.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/features.py#L943-L955)、[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L3512)），且 `F1` 存在中度回踩清零缺陷。

### 2. 九大模块核查表（注释声明 vs 单测覆盖 vs 实际复现行为）

| 模块 | 注释声明职责 | 单测实际覆盖内容 | 独立复现核实的真实行为与缺口 |
| :--- | :--- | :--- | :--- |
| [data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py) | 三源加载、15 品种白名单、预热封顶 `<=800`、年份与 `close_ts` 截点锁死、时区对齐。 | 覆盖了 2026 禁入 Step A、MT4 弹匣 SHA 锁、外盘首段 tick 推断与外盘 `close_ts <= eval_end_ts`。 | 国内 `load_guarded_series` 仍按 `open_ts < eval_end_ts` 过滤（[L617](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L617)），跨午夜棒泄漏次年收盘价；`clamp_session_close_ts`（[L461](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L461)）把早盘开出的 `240m` 棒错误截断到 `11:30`；`normalize_code` 保留合约月份后缀（`DCE.p2505`）；`load_external_ohlc_series` 默认 `eval_end_ts=None` 不截断未来年份。 |
| [features.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/features.py) | 纯 OHLC 因果特征、无量纲归一化、100% 奇偶极性对称、折内 Spearman 去冗余与缩放。 | 覆盖了截断因果性、极性翻转精确相等、折内缩放无验证集泄漏、2 列特征不崩溃。 | 因果性与极性对称实测通过（篡改 `t+1` 时 `t` 特征最大误差 `0.0`）。无预热前缀时首有效棒为 `idx=615`（由 `240` 棒多尺度均线波动链决定）。`F1` 默认关闭且在 `MA10 <= MA20` 时清零波段序数。 |
| [labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py) | 决策与成交分离、双边障碍、子棒判序、跳空穿损、连续封板顺延、真实成本与唯一性降权。 | 覆盖了同棒双触悲观优先、5m 子棒缺口拒判、封板顺延、D-75 实退时间与 EOF 封板隔离。 | 单笔赔付与成本扣减精确无误；但全局 `outcome_matured` 与 `fillable` 只要 `(3,5,8,12)` 中任一长周期在末尾未结案就一刀切置 `False`（[L720-L749](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py#L720-L749)），导致 `h=3` 已平仓交易被未来封板回溯抹除，且所有末尾封板被套亏损从 `Track A` 期望、Brier 与 WRC 中彻底消失。 |
| [models.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/models.py) | 离散竞争风险主模型（`Track A`）、镜像规则树（`Track B`）、固定期限三分类、分位数层与波动基准。 | 覆盖了镜像预测反对称、不对称障碍单侧波动基准、三分类大额超时亏损保留。 | 仅 `Track A` 进入主记分卡；分位数层只做监控诊断不拦截发单。`hgb` 在 `1:1` 障碍下 `p_move` 多空不对称达 `0.145`；`_expand_person_period`（[L67-L70](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/models.py#L67-L70)）存在精确完全共线性触发 `LineSearchWarning`；`Track B` 因离散叶子分位数并列配合严格大于号（[L488](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/models.py#L488)）在显著正信号上输出 `0` 笔交易。 |
| [stats_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py) | 信号指标、分块置换、同品种波动分层、事件簇去重、BH-FDR、WRC 与三母数记分卡。 | 覆盖了同品种波动配对、`<3` 品种 `ex_top2_mean=None`、三母数整数守恒。 | `build_candidate_scorecard` 的胜率、盈亏比和每笔期望未按事件簇等权计算（[L1075-L1089](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py#L1075-L1089)）；跨品种 `overall` Brier 存在辛普森偏误；`BH-FDR` 仅校正单模型内 `4` 个期限。 |
| [pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py) | Step A 训练冻结、未见品种 OOB、Step B 冻结评估、板块留一（LOSO）、消融与 CLI。 | 覆盖了 Step A/OOB/Step B 流程运行、朴素 UTC 字符串截点不变性与同名品种拦截。 | ① `next_open` 训练池双边可成交门控造成致命崩盘幸存者偏差（[L1193](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L1193)）；② 带 `+08:00` 的截点字符串产生 `28,800` 秒偏移（[L393](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L393)）；③ Python 直接调用 `run_zero_shot_oob_on_series_dict` 缺省无年份锁；④ `ex_top5pct` 被丢弃，无按年/按品种记分卡。 |
| [forward_xray.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/forward_xray.py) / [exit_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/exit_learner.py) | 前向孵化成交对齐、四象限归因、4 套预设离场同路径配对比较、截点未平仓单列。 | `test_31` 仅用手工构造的 `ForwardTradeInput` 内存对象测试，**未测真实孵化器 JSON 格式**。 | 与真实孵化器 [runner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/runner.py#L611-L630) 字段完全失配（`fill_ts` 与 `exit_ts` 恒解析为 `None`），导致截点后平仓收益泄漏且 `open_at_cutoff=0`；路径扫描与离场回放从 `idx+1` 起算（漏掉 `next_open` 成交首棒日内止损）；且用净 1t R 减孵化器毛 R。 |
| [test_self_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/tests/test_self_learner.py) | 共 `33` 个单测守护不变量。 | 本次审查执行了全部 `25` 个纯内存零文件 I/O 测试（`25/25 PASS`，耗时 `48.25s`）；跳过 `8` 个涉及临时目录落盘或读配置表的测试并逐一人工审阅源码。 | 已跳过的 `8` 个测试：`test_13, 18, 22, 26, 27, 31`（使用 `tempfile.TemporaryDirectory()` 写临时 CSV/SQLite/JSON），`test_19, 21`（读取 `cost_table.json` 或本地目录）。现有单测对“非对称一字封板进入训练池”“真实孵化器 JSON 契约”“离散规则树分位数并列”“跨品种簇膨胀对胜率的扭曲”均零覆盖。 |

---

## 一、已复现的问题（按风险从高到低排序）

### 1. 【P0｜严重训练幸存者偏差】`next_open` 模式将 `t+1` 一字跌停/涨停崩盘棒 100% 从训练集中剔除

- **触发条件**：`entry_mode="next_open"` 时，决策棒 `t` 收盘正常（未封板），但下一根棒 `t+1` 开盘一字跌停（`limit_lock_dir[t+1] == -1`）或一字涨停（`limit_lock_dir[t+1] == +1`）。
- **预期结果**：在 `t+1` 一字跌停开盘时，拟在 `t+1` 开盘买入的多单**完全可以成交**（买在跌停价并随后承受连板重亏，`long.fillable[t] == True`），只有空单无法成交（`short.fillable[t] == False`）。训练集必须保留多单这笔真实成交的巨额亏损，模型才能学会避开崩盘前兆。
- **实际结果（已复现）**：训练掩码强制要求多空双边在 `t+1` **同时**可成交（`decision_elig & long.fillable & short.fillable`）。合成反例植入 `25` 次形态触发，其中 `25/25` 次紧接 `t+1` 一字跌停崩盘（多单 `25` 次全部可成交，空单 `0` 次可成交），进入训练池的崩盘样本数为 **`0`**！该形态真实多头净期望为 **`-1.939σ`**，但 `hgb` 仅在幸存温和样本上训练后，对崩盘前兆给出 **`+0.630σ`** 的强烈做多预测，折外实盘一头撞上 `6` 次跌停崩盘，实现净期望 **`-1.393σ`**（见 [verify_q1_q2_q6.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_q1_q2_q6.py)）。
- **影响范围**：`Step A` 时间滚动训练与最终冻结模型、`Step A` 消融套件、以及板块留一（`LOSO`）全部 `next_open` 训练流程。
- **源码位置**：[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L1192-L1195)、[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L2414)、[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L2593)。
- **最小修复建议**：从 `train_elig_by_code` 移除 `long.fillable & short.fillable` 联合过滤；保留全部 `decision_elig` 样本进入 `_fit_models_on_pool`，把单侧成交状态并入样本权重（`w_long = uniq_w_l * lo.order_filled.astype(float)`，`w_short = uniq_w_s * so.order_filled.astype(float)`——`DiscreteCompetingRisksModel.fit_mirrored` 与 `DistilledRuleTreeScorer.fit_mirrored` 已原生支持独立的 `long_weights` 与 `short_weights` 参数）。

### 2. 【P0｜前向归因与离场回放三重失真】`forward_xray` 与真实孵化器 JSON 契约断裂、漏扫成交首棒止损、毛净 R 混减

- **触发条件**：对 [runner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/runner.py#L611-L630) 产出的前向孵化账本运行 `forward_xray.py` 或 `exit_learner.py`，或回放 `next_open` 在 `bar 61` 开盘成交且当棒立刻暴跌止损的交易。
- **预期结果**：① 正确读取孵化器成交时间与平仓时间，将 `exit_ts > cutoff_ts` 的交易隔离至 `open_at_cutoff`；② 从实际开始承担价格风险的 `bar 61` 起扫描 MFE/MAE 与止损；③ 同口径（净 `1t R` 对净 `1t R`）做配对离场增量比较。
- **实际结果（已复现）**：
  1. **JSON 字段失配导致截点锁完全失效**：真实孵化器写入的是 `entry["time"]`（无 `fill_time`/`entry_time`），且 `exit_time` 写在 `sig["model"]["exit_time"]` 而 `sig["result"]` 内无 `exit_time`。`load_forward_ledger_json` 用 `sig.get("result") or sig.get("model")` 短路命中 `result`，导致 `fill_ts` 与 `exit_ts` 恒解析为 **`None`**；截点后才平仓的 `+5.0R` 交易直接漏入 `realized_total_r = 6.0`，`open_at_cutoff` 误报为 **`0`**。
  2. **漏扫成交当棒（`bar 61`）止损**：`next_open` 交易在 `bar 61` 开盘 `5000` 成交、止损 `4900`，`bar 61` 盘中暴跌至 `4500`（当棒即 `-1.0R` 止损出局）后在 `bar 62..70` 反弹。因 `forward_xray` 从 `idx + 1 = 62` 起算、`exit_learner` 从 `entry.bar_idx + 1 = 62` 起算，两者完全跳过了 `bar 61` 的暴跌，报告 `mae_3_sig60 = 0.0`，将一笔当场止损单误判为 `"Q1_good_entry_bad_exit"`，离场回放更虚构出 `+0.48R ~ +2.23R` 的盈利！
  3. **毛 R 与净 1t R 混减及未配对汇总**：孵化器 `result["R"]` 存的是零摩擦**毛 R**（另存 `net_2t_r`，无 `net_1t_r`），而 `paired_same_path_exit_vs_realized_delta_1t_r` 直接拿回放的**净 1t R** 减去 `realized_total_r`（毛 R），且当 `wide_trail`（最长 120 棒）在序列末尾被截断未结案时未从 `realized_tot` 同步剔除该笔交易。
- **影响范围**：全部前向孵化诊断报告、四象限归因与固定离场菜单配对增量结论。
- **源码位置**：[forward_xray.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/forward_xray.py#L146-L156)、[forward_xray.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/forward_xray.py#L290-L291)、[forward_xray.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/forward_xray.py#L373-L377)；[exit_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/exit_learner.py#L115)。
- **最小修复建议**：① 同时读取 `sig.get("result")` 与 `sig.get("model")` 合并提取 `exit_time`，并显式区分 `entry["fill_mode"]`（`next_open` 成交在 `open_ts[idx]` 开盘，首根受险棒即为 `idx`；`signal_close` 成交在 `close_ts[idx]` 收盘，首根受险棒为 `idx + 1`）；② 将回放序列先物理截断至 `close_ts <= cutoff_ts`；③ 统一重算同口径净 `1t R` 并仅在双边均完结的配对交易子集上求差。

### 3. 【P1｜候选评估口径失真】记分卡未按独立事件簇加权胜率与期望、同波段重复触发、丢弃剔除头部大单指标且缺年份/品种拆表

- **触发条件**：同一宏观冲击在多品种同时触发信号，或单品种 40 棒趋势内每 8 棒重复开仓，查看 `candidate_scorecard`。
- **预期结果**：按首要研究口径，同一波行情的重复触发去重后，胜率、胜率双侧置信区间、平均盈亏和每笔净期望应代表**独立事件**水平，并输出按年、按品种拆分及剔除前 5% 大单净收益。
- **实际结果（已复现）**：
  1. `deduplicate_event_clusters` 算出的 `cluster_id` 在 `matured_filled_events` 中**只用于统计簇个数 `n_unique_clusters`**，`net_win_rate_1t`、`avg_win`、`avg_loss`、`expectancy_net_1t_sigma` 乃至自助法下界 `lcb95_win`（分子分母仍按簇内交易笔数 `cnt_by_c` 求和）全按未去重原始笔数等权计算！合成验证中：`1` 次宏观顺风让 `10` 个高相关品种同棒全赢，`4` 次独立品种信号全亏——真实独立事件胜率仅 **`20.0%`（1/5）**、独立事件期望为负，但记分卡报告 `net_win_rate_1t = 71.4%`、`expectancy_net_1t_sigma = +0.277σ`（[verify_q3_q4_q5.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_q3_q4_q5.py)）。此外单品种内 `busy_until` 仅锁定至前单退出棒，40 棒单边趋势中每满 `8` 棒（或提前止盈）即立刻重开新单，把同一波趋势切成 5~8 笔计入胜率。
  2. `compute_signal_metrics` 已算出 `ex_top5pct_net_1t_sum`（[stats_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py#L112)），但 `_aggregate_evaluation_block`（[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L905-L935)）未将其写入输出字典，全部报告 JSON 中均缺失该字段；同时缺失按年份拆表、按品种记分卡、双侧胜率置信区间 `[LCB95, UCB95]`，且 `Track B`、`3-Class`、`MA60` 未生成同口径记分卡。
- **影响范围**：`Step A`、`Zero-Shot OOB`、`Step B` 全部候选策略过关判定。
- **源码位置**：[stats_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py#L929-L949)、[stats_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py#L1064-L1089)；[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L884-L935)。
- **最小修复建议**：先按簇聚合计算每簇平均净收益 $\bar{r}_c$ 与簇胜负 $\mathbb{I}(\bar{r}_c > 0)$，主报簇等权胜率、双侧簇自助法区间 `[LCB95, UCB95]`、簇等权期望及 `ex_top5pct_clusters`；同时输出 `by_year` 与 `by_symbol` 记分卡，并对 `Track B` / `MA60` 生成同构记分卡。

### 4. 【P1｜数据边界与时区截点漏洞】跨午夜收盘越界引发 Step B 死锁、`+08:00` 截点偏移 8 小时、Python OOB 与外盘缺省无年份锁及合约月份绕过

- **触发条件**：① 国内夜盘 `240m` 棒跨越 `12-31 24:00`（如 `2024-12-31 23:00` 开盘、`2025-01-01 02:30` 收盘）；② 传入带时区后缀的截点字符串 `"2025-12-31T15:00:00+08:00"`；③ 直接调用 Python 函数 `run_zero_shot_oob_on_series_dict` 或 `load_external_ohlc_series` 未传结束日期，或传入具体合约代码 `"DCE.p2505"`。
- **预期结果**：所有入口在读取、训练、评分三层统一按物理收盘时刻 `close_ts <= cutoff` 锁死年份与截点；墙上时钟与真实 UTC 纪元严格一致；同名品种的不同合约形式一律拦截。
- **实际结果（已复现，见 [verify_q1_q2_q6.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_q1_q2_q6.py)）**：
  1. **跨午夜收盘泄漏 + Step B 报错死锁**：`load_guarded_series`（[data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L617)）与 `run_step_a_2025_on_series_dict`（[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L1083)）只检查 `open_ts < eval_end_ts`，放行了 `2025-01-01 02:30` 收盘的跨年棒进入 2024 Step A，且令 `max_train_close_ts = 1735698600 > DESIGN_2025_START_TS (1735689600)`，随后调用 2025 Step B 时直接触发 `DataBoundaryViolation` 崩溃死锁！此外 `clamp_session_close_ts`（[data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L461)）对 `09:00` 开盘的 `240m` 棒一律截断在 `11:30`。
  2. **`+08:00` 时区偏移 8 小时（`28,800` 秒）**：国内行情时间戳采用“上海墙上时钟伪装 UTC 纪元”，但 `_parse_cutoff_close_ts`（[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L393)）对带 `+08:00` 的字符串调用 `.astimezone(utc)` 减去了 8 小时，静默误删当天 `07:00..15:00` 全部日盘 K 线。
  3. **Python OOB / 外盘缺省越界与合约后缀绕过**：`run_zero_shot_oob_on_series_dict` 缺省 `data_cutoff=None` 且无年份上下界检查，实测静默评分了 `2020` 年（闭卷区）`273` 根棒与 `2026` 年（未来区）`273` 根棒；传入 `"DCE.p2505"` 时 `normalize_code` 保留数字后缀 `"DCE.p2505" != "DCE.p"`，成功绕过训练品种重入禁令并评分 `273` 根棒；`load_external_ohlc_series` 缺省 `eval_end_ts=None` 实测读入 `2018..2027` 全部年份，且 CLI `--external-ohlc-dir` 未强制要求 `--eval-end-date`；CLI `--allow-unbounded-mt4` 未传 `--eval-start-date` 时 `sql_min_ts=None`（[data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L956)），会越过 `H1 (<2021)` SQL 下界锁。
- **影响范围**：CLI 与 Python 直接调用入口的数据防污染边界。
- **源码位置**：[data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L140-L153)、[data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L461)、[data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L617)、[data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L834)、[data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L956)；[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L379-L400)、[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L1083)、[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L1683-L1715)、[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L3542-L3610)。
- **最小修复建议**：① 国内加载与 Step A 统一改为 `bar_close_ts <= eval_end_ts`；② `_parse_cutoff_close_ts` 按目标序列是“上海墙上时钟编码”还是“外盘真实 UTC”分别解析时区；③ `normalize_code` 剥离尾部合约年月数字（`DCE.p2505 -> DCE.p`）；④ `run_zero_shot_oob_on_series_dict` 与 `load_external_ohlc_series` 强制要求显式 `[eval_start_ts, eval_end_ts]`，且默认启用 `close_ts >= DESIGN_2025_START_TS` 闭卷保护。

### 5. 【P1｜跨期限前视污染与封板亏损抹除】`h=12` 末尾封板回溯抹除 `h=3` 已平仓亏损，且从主指标中彻底擦除封板被套交易

- **触发条件**：评估短期限 `eval_horizon=3` 时，第 `8` 棒开出的多单在第 `11` 棒已正常超时平仓（亏损 `-0.104σ`），而 `4` 根棒之后的第 `15..19` 棒发生连续一字跌停直至序列末尾（导致同一入场棒若持有 `h=12` 会未结案）。
- **预期结果**：`h=3` 在第 `11` 棒早已平仓落袋，绝不应受第 `15` 棒以后的未来封板影响；同时真正被末尾封板套住的持仓亏损不能从模型主评估指标中凭空消失。
- **实际结果（已复现，见 [verify_q1_q2_q6.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_q1_q2_q6.py)）**：`labels.py` 只要 `use_horizons=(3,5,8,12)` 中任一期限未结案，就把全局 `outcome_matured[i]` 和 `fillable[i]` 置为 `False`！结果在 `horizon=3` 的记分卡中，第 `8` 棒这笔已在第 `11` 棒亏钱平仓的交易被回溯篡改为 `"unmatured_tail"`（`n_matured = 0`），并把 `busy_until` 锁死到序列末尾屏蔽后续信号；更严重的是，因为 `fillable[i] = False`，`_filter_exec_signals` 直接令 `exec_sig = 0`，使所有末尾封板被套的大额亏损从 `track_a`、`probability_calibration`、`calendar_block_bootstrap` 和 `WRC` 日账本中 **100% 抹除**（仅留在记分卡的 `unsettled_at_cutoff` 旁注里）。
- **影响范围**：多期限（`3, 5, 8`）评估因果性与封板极端行情下的全部主门控指标。
- **源码位置**：[labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py#L720-L749)；[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L677-L683)；[stats_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py#L971-L995)。
- **最小修复建议**：① 严禁修改 `fillable[i]`（入场是否成交在入场棒早已确定，不可因事后平仓受阻回溯改为“未成交”）；② 按期限 `by_h[h]` 独立读取 `unsettled_by_h[h]` 与 `end_ts_by_h[h]`；③ 额外输出包含 `unsettled_mtm` 保守浮亏的压力期望与下界，防止封板大亏逃脱主统计门控。

### 6. 【P1｜规则蒸馏轨失效】`Track B` 离散叶子分位数并列导致高胜率信号 100% 静默，且跨市场漏扣目标品种成本

- **触发条件**：`DistilledRuleTreeScorer`（深度 `<=3`，最多 `8` 个叶子）将 `>= 10%`（`target_coverage`）的正期望样本分入最优叶子对时。
- **预期结果**：`Track B` 应正常发出该最优叶子的候选交易信号，并在跨市场迁移时按目标品种真实手续费与滑点重算净优势，输出原始物理量纲的可读规则。
- **实际结果（已复现，见 [verify_q3_q4_q5.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_q3_q4_q5.py)）**：最优叶子覆盖 `>= 10%` 合格样本时，`90%` 分位数 `tau_diff_b` 精确等于全树最大预测差 `max(|gb_l - gb_s|)`，随后 `apply_symmetric_double_gate` 执行严格大于判断 `diff > tau_diff`，导致**全树没有任何样本能通过门控，发出信号数为 `0`**！在非线性正对照（`Track A hgb` 成交 `162` 笔、扣费胜率 `95.7%`）与双特征阶跃测试（`288` 根 `+0.80σ` 正优势棒）中，`Track B` 发单数均为 **`0`**。此外，`Track B` 直接拟合已扣除训练品种成本的净收益，在 `OOB` 外盘推理时未扣除目标品种的 `c1_ex_l`（[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L775-L780)），且导出的规则阈值处于折内 Z-score 空间而非原始 ATR 倍数空间。
- **影响范围**：所有期望将黑盒模型还原为人类可读逐棒规则（`Track B`）的研究任务。
- **源码位置**：[models.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/models.py#L488-L507)、[models.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/models.py#L530-L566)；[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L325-L331)、[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L775-L780)。
- **最小修复建议**：① `Track B` 改拟合**毛收益** $g_{\text{gross}}$，推理时再减目标品种实时 `decision_cost_1t_sigma`；② 对离散树输出采用 `diff >= tau_diff`（当 `tau_diff > 0` 时）或按叶子期望直接门控；③ 导出规则时通过 `median + 1.4826 * MAD * thr_z` 反变换还原为无量纲物理阈值。

### 7. 【P2｜统计门控与数值缺陷】跨品种 Brier 辛普森偏误、`hgb` 对称障碍概率偏差、展开设计矩阵共线性与多重检验覆盖不足

- **触发条件与复现结果（见 [verify_q3_q4_q5.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_q3_q4_q5.py)）**：
  1. **跨品种混合 Brier 辛普森偏误**：`SYM_A` 恒为 `90%` 触障率、`SYM_B` 恒为 `15%` 触障率，模型在两个品种内毫无择时能力（单品种 `delta_bs_move` 分别为 `-0.0001` 与 `-0.000025`），但 `overall` 用混合常数基准比较，虚报 `delta_bs_move_vs_base = +0.1350`（[stats_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py#L664-L673)）。
  2. **`hgb` 在 `1:1` 对称障碍下 `p_move` 多空不自洽**：三分类概率和误差仅 `4.4e-16`，但在 `1:1` 对称障碍下，多单与空单面临完全相同的物理触障事件，因 `HistGradientBoostingClassifier` 不支持类别置换参数绑定，实测 `|p_move_long(X) - p_move_short(R(X))|` 高达 **`0.1448`**（`14.5` 个百分点；线性 `logistic` 仅 `0.0217`）。
  3. **离散生存展开矩阵精确共线性**：`_expand_person_period`（[models.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/models.py#L67-L70)）同时放入全套 `step_oh`（和恒为 `1`，与截距完全共线）及 `is_late`（精确等于后半段 `step_oh` 之和），导致 `newton-cg` 每次训练均抛出 `LineSearchWarning: The line search algorithm did not converge`。
  4. **多重检验覆盖缺口**：单次报告内的 `BH-FDR` 只校正同一模型下的 `4` 个期限（`m=4`），不覆盖多特征族、多周期、多障碍与多后端尝试；跨试验 `evaluate_trial_ledger_wrc` 未接入自动流程，未做方差学生化（高波动品种主导极值），且 `MA60` 基准无成本门控强制交易 `10%` 付手续费，在中等摩擦无趋势市场会让零交易空模型在 `vs_ma60` 上显得“正超额”。
- **最小修复建议**：`overall` Brier 基准改为各品种自身基准率向量拼接；`1:1` 障碍下对多空镜像预测做显式对称化 $\tilde{p}_+(X) = \frac{1}{2}[p_+(X) + p_-(R(X))]$；删去 `step_oh[:, 0]` 与冗余 `is_late` 列；WRC 升级为 Hansen `SPA` 学生化统计量并强制绑定 `RUN_REGISTRY` 全量试验账本。

---

## 四（核心决策问答）、六个关键问题的逐项核实与合成对账

### 问题 1：数据边界是否真正锁住？
- **结论：未完全锁住。** 外盘 CSV 显式传参路径与朴素 UTC 字符串截点已锁住，但国内跨午夜 `close_ts`、`+08:00` 时区字符串、Python 直接调用 `OOB` / 外盘缺省参数、以及带月份后缀的合约代码仍存在越界漏洞（复现数字见上文问题 4）。
- **预热窗 vs 可训练窗 vs 各训练目标读取的最后一根棒**：
  - `MAX_WARMUP_BARS = 800`；无预热前缀时，因 `E` 族多尺度 `MA60(4x) = 240` 棒均线叠加斜率与 `60` 棒滚动波动率，**首个 `FeatureFrame.valid_mask == True` 的棒序号为 `615`**（消耗前 `615` 根棒做纯因果预热）。预热棒 `eval_window_mask == False`，严禁进入训练或评分。
  - 各目标对决策棒 `t` 实际读取的**最远未来棒**精确盘点（见 [labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py#L574-L760)）：
    1. **主障碍标签（`Track A / Track B / 3-Class`，`max_horizon=12`）**：`signal_close` 正常读至 `t + 12`；`next_open` 读 `t + 1` 至 `t + 12`（共 11 根持仓棒，注：`first_mon + max_horizon - 1 = t + 12`）；**但若到期棒或止损棒恰逢逆向一字封板（`limit_lock_dir == -d`），`while` 循环会继续向后读取至首个开板棒 `k_un`（无上限，直至 `n-1`）**。折切分 `outcome_end_ts` 已包含 `k_un` 的 `close_ts`，因此在时间折间不会泄漏。
    2. **提前触障后仍继续累计的 `mfe_max_h / mae_max_h`（供 `QuantileHonestyLayer` 训练）**：即使第 `t+1` 棒已触及止盈或止损退场，循环仍读满 `t + 12`（[labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py#L611-L619)）；`outcome_end_ts` 已用 `full_h_bar = t + 12` 兜底，折间 Purge 安全。
    3. **触障后扩展诊断 `post_escape_mfe_13_24 / mae_13_24`**：实际读取 **`t + 13` 至 `t + 24`**（`POST_ESCAPE_END = 24`，[labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py#L755-L760)）！注意 `outcome_end_ts` **只覆盖到 `t + 12`**，未覆盖 `t + 24`；当前代码未将该数组喂给任何模型训练（仅做只读统计），故暂未造成模型泄漏，但绝不可将其接入折内训练而不把 `outcome_end_ts` 扩至 `t + 24`。

### 问题 2：当时真的能发出这笔订单吗？（`t+1` 篡改与流式复验）
- **合成复验结果（[verify_streaming_and_f1.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_streaming_and_f1.py)）**：

| 检验维度 | 固定 `[0..t]` 正常 `t+1` vs 篡改 `t+1` 一字涨停+暴跌 | 流式仅给 `series[:t+1]`（最新收盘 `t=900`） | 追加 12 棒后 `series[:t+13]` 重算 `t=900` |
| :--- | :--- | :--- | :--- |
| `t` 时刻全部特征最大绝对差 | **`0.0`** | 基准 | **`0.0`** |
| 主模型 `g_long_a[t] / g_short_a[t]` 差值 | **`0.0 / 0.0`** | `+0.222979316920 / -0.296663256013` | `+0.222979316920 / -0.296663256013`（漂移 **`0.0`**） |
| 拟下订单 `intended_signal_a[t]` | **完全一致（`True`）** | 可立即生成 | 完全一致 |
| 实时接口 `can_score_now[t]` | `True` | **`True`（可预测）** | **`True`** |
| 历史评估掩码 `batch_eval_decision_elig[t]` | `True` | **`False`（末尾 12 棒被历史评估静默裁掉）** | **`True`** |
| 多单 `order_filled[t]`（`next_open`） | 正常 `True` → 篡改一字涨停后变 **`False`**（买不进） | **`False`（尚无 `t+1` 开盘棒）** | **`True`（已经成交）** |
| 标签成熟 `outcome_matured[t]` | 随 `t+1..` 改变 | **`False`（标签未成熟）** | **`True`（标签已成熟）** |

- **影响定性**：**实时前向打分信号（`predict_frozen_bundle_live`）在推断阶段完全无前视、可当时发单**；观察到的差异影响两处：① **历史评估尾部**（批量评估把最后 `12` 根棒直接排除在 `elig` 外，即使 `h=3` 在 `t = n - 10` 已完结也不计入）；② **`next_open` 历史训练阶段**（因问题 1 的训练掩码偷看了 `t+1` 双边可成交性，污染了模型权重本身）。

### 问题 3：引擎能否发现研究者没有预先命名的高胜率出入场策略？
1. **机器自主决定 vs 人类预设边界**：
   - **人类写死**：`140`（或 `144`）列手工特征公式、波动率标尺（`60` 棒 MAD）、障碍止盈止损倍数（如 `1:1` 或 `1.5:0.75`）、持有期限集合 `(3,5,8,12)`、双门槛目标覆盖率上界（默认 `10%`）以及 `exit_learner` 的 4 套固定离场菜单。
   - **机器能学出**：在固定障碍菜单下，给定 `140` 列特征的线性组合（`logistic`）或深度受限树交互组合（`hgb`）、步长风险率曲线、以及满足正期望门槛的发单阈值 `tau_diff`。
   - **三层区分**：① **代码能表达**：`<=6` 棒局部顺序与跨族特征交互（不能表达跨 `>6` 棒的中深回踩波段计数，也不能表达动态离场动作）；② **训练能学到**：`hgb` 能学到跨族非线性交互与 6 棒排列规律，但 `logistic` 学不到异或/条件交互，`Track B` 学到树节点后因严格大于号门控发不出单；③ **样本外有交易价值**：本次仅在合成样本外证实了机制，真实市场优势尚未由无污染实验证实。
2. **入场发现资格与规则还原**：任何满足预热与成本底线的已收盘 K 线均可进入样本（无需先命中手写形态，除非人为开启 `opp_only` 预筛），但 `Track B` 规则还原目前因并列静默 Bug 不可用。
3. **离场发现能力核实**：**零动态离场学习能力。** [exit_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/exit_learner.py#L1-L20) 明确写明动态状态动作学习（Layer 2）未实现，仅有 4 套写死参数的离场回放，且完全未接入主训练/评估链。最小扩展设计见下文第二节与第三节。
4. **合成正对照与负对照实测结果**：
   - **正对照 A（跨族非线性未命名规律：`MA20` 低位挤压 + 连续同向推进 + 波动收敛）**：冻结模型在全新合成 `Step B` 上，`hgb` 成交 `162` 笔，**扣费胜率 `95.7%`**（`LCB95 = 92.8%`），每笔净期望 **`+0.895σ`**（`2t` 下 `+0.880σ`）；而线性 `logistic` 胜率仅 `62.7%`、期望 `+0.222σ`；同场 `Track B` 发单数为 **`0`**（复现并列静默缺陷）。
   - **正对照 B（6 棒内部先后顺序置换：总涨跌幅完全相同，“先蓄势后突破”赢、“先冲高后回落”输）**：`ALL_ABCDE__hgb` 在新样本 `Step B` 检出 **扣费胜率 `98.6%`**、每笔净期望 **`+0.940σ`**（证明 `D1` 的极值顺序与有向 Lévy 面积能区分短窗路径顺序）。
   - **反例对照 C（中度回踩波段衰竭：价格全程高居 `MA60` 上方 `+7.2σ..+8.8σ`，第 1~2 波赢、第 3~4 波鱼尾反转输）**：每次中度回踩令 `MA10 <= MA20` 后，`F1` 在第 1、2、3、4 波上输出的 `fsm_raw_ordinal_count` 恒为 **`1.0`**、`fsm_regime_age_norm` 恒为 **`0.165`**，跨波段序数记忆完全丧失。
   - **负对照 D（纯零预测力随机游走上穷举 `12` 组特征族×后端配置）**：`12` 组折外最高单次期望仅 `+0.031σ`（胜率 `53.5%`），经平稳自助法 `WRC vs_zero` 检验 `p = 0.804`，未在纯噪声上捏造高胜率策略。

### 问题 4：哪些统计结果能证明有方向信息？
- **概率自洽与分解**：`p_fav + p_adv + p_timeout = 1` 浮点误差 `4.4e-16`；将联合概率拆为 $p_{\text{move}} = p_{\text{fav}} + p_{\text{adv}}$ 与 $p_{\text{dir}|\text{move}} = p_{\text{fav}} / p_{\text{move}}$ 后，必须在**单品种内**分别与单侧 `VolatilityOnlyBaseline`（检验波动预测增量）及条件 `0.5` 基准（仅在已触障子集上算 `BS_dir|move` 与对数损失，检验纯方向增量）比较；严禁使用当前跨品种混合的 `overall.delta_bs_move_vs_base`（已复现 `+0.135` 假阳性）。
- **三母数分母定义核对**：
  1. `eligible_opportunities`：分母为全部可评分合格 K 线数 $N_{\text{elig}}$（衡量每次决策机会净收益，防稀疏挑单假象）；
  2. `intended_events`：分母为去重后模型拟发单总数 $N_{\text{intended}} = N_{\text{filled}} + N_{\text{limit\_blocked}}$（暴露真实成交率与涨跌停踏空率）；
  3. `matured_filled_events`：分母应为已成熟独立事件簇数 $N_{\text{clusters}}$（当前代码误用未去重成交笔数 $N_{\text{matured}}$）。

### 问题 5：所谓“跨市场有效”能支持到哪一步？
- **四种泛化的验证边界**：
  1. **同品种跨时间（`Step B`）**：支持，前提是修补跨午夜收盘时间死锁。
  2. **国内未见同板块品种（`Zero-Shot OOB`）**：支持模型零重训直接推理，但 Python 入口须补齐年份与合约月份锁。
  3. **未见整板块（`run_sector_loso_2025`）**：经核查 [pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L2586-L2635)，测试板块在 **`TrainFoldPreprocessor`（中位数/MAD/去冗余）、主模型拟合、以及 `calibrate_double_gate_thresholds` 阈值标定之前**即被完整拿掉，预处理与阈值层无板块偷看（但同样受问题 1 的 `next_open` 崩盘过滤影响）。
  4. **海外市场（外盘 CSV / MT4）**：仅支持 `Track A` 粗筛（若外盘未配置精确品种规格，`is_heuristic_cost=True` 仅按推断 `tick` 估费，属暂估口径；`Track B` 漏扣外盘成本不可信）。
- **事件簇真实接线核实**：事件簇在当前代码中**仅被计数（`n_clusters` / `n_unique_clusters`），完全未参与主收益均值、胜率、盈亏比、WRC 日账本或账户模拟加权**！

### 问题 6：从研究分数到真实账户，哪些环节已完成？
- **单笔合成交易预期赔付 vs 标签赔付逐笔核对（[verify_q1_q2_q6.py](file:///Users/zpjing/.gemini/antigravity/brain/12c58189-4eeb-47ae-90c5-ecfde3c6108c/scratch/verify_q1_q2_q6.py)，基准价 `8000`、`tick=1.0`、日内费 `0.7875 ticks`、隔夜费 `1.5 ticks`、`σ_price=80`）**：
  - **交易 A（隔夜跳空穿损）**：多单 `8000` 入场，次日开盘跳空低开于 `7850`（跌破止损 `7920.4`）并触发隔夜费率。手算毛收益 $\ln(7850/8000)/0.01 = -1.892801\sigma$，双边隔夜 `1t` 成本 $(2\times 1.5 + 2\times 1.0 - 0.425)/80$ 对账：代码精确切换隔夜费率，输出 `gross = -1.892801σ`、`cost_1t = 0.0571875σ`、`net_1t = -1.949988σ`、`net_2t = -1.974988σ`，**小数点后 12 位完全吻合**。
  - **交易 B（同棒双触无子棒）**：当棒最高 `8120`（过止盈）、最低 `7880`（破止损），代码严格按悲观止损优先判 `event_code = -1`、`optimistic_code = +1`、`ambiguous_touch = True`、`net_1t = -1.057188σ`（并据此给出胜率上下界 `net_win_rate_1t_bounds`）。
  - **交易 C（`next_open` 次棒一字涨停无法成交）**：`bar 6` 收盘 `can_score_now = True`、事前估算成本 `0.0571875σ`，`bar 7` 一字涨停导致 `order_filled = False`、`outcome_matured = False`，记分卡将其归入 `n_limit_blocked_entries`，不虚构盈利。
- **宪法“回测必报 7 项”职责承接盘点**：

| 宪法必报 7 项 | `self_learner` 当前状态 | 正确职责划分（避免误报未实现职责） |
| :--- | :--- | :--- |
| 1. 独立事件去重后的净收益与笔数 | 仅报簇数量，净期望与胜率**未去重加权**（属引擎自身缺陷） | **应由 `self_learner` 候选记分卡直接完成**（按独立簇聚合） |
| 2. 账户最大回撤 R（`MAR_R`）与最长回撤期 | 未输出 | **应由下游 [e08_backtest/core_v1](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/timeline.py) 组合账户回测承接** |
| 3. 剔除 Top 5% 大单后的净收益 | 底层已算但汇总层**丢弃未落盘**（属引擎自身缺陷） | **应由 `self_learner` 在独立事件层先报一次**，下游账户层再报一次 |
| 4. 真止损率与平均穿损 | 可从 `event_code==-1` 与 `gross_ret` 反推，但未显式汇总输出 | **建议 `self_learner` 记分卡补报单事件穿损系数**，供下游折算仓位手数 |
| 5. 品种×周期拆分（含剔除 Top 2 与中位数） | 已报全体均值、中位数与剔除 Top 2，但缺单品种完整记分卡 | `self_learner` 补齐 `by_symbol` 记分卡即可 |
| 6. 分年份拆分 | 未输出（属候选稳定性研究缺口） | **应由 `self_learner` 候选记分卡直接输出 `by_year`** |
| 7. 相对简单对照的增量 | 已报相对 `MA60`、`VolatilityOnlyBaseline` 与零基准增量 | 已在引擎层承接（需修补 `MA60` 无成本门控不对称） |

---

## 二、整体架构设计建议（跳出路径依赖，直指终极目标）

当前架构的最大路径依赖在于：**试图用一张 140 列扁平瞬时快照 + 4 套写死的对称/固定比例障碍，一次性解决“多均线演变背景 → K 线触发 → 持仓动态退出”三个时间尺度完全不同的问题。** 围绕“高胜率、扣费正期望、低回撤、适应不同市场节奏”的终极目标，建议重构为**三层解耦研究架构**：

1. **第一层：跨波段无标度结构记忆层（替代手工阈值版 `F1`）**
   - 废除依赖 `MA10 > MA20` 布尔串联的脆弱状态机。改用**基于 ATR 迟滞带（Hysteresis Pivot）的无参数极值摆动图（Swing Graph）**，直接从多尺度均线束（`MA10/20/35/60/120`）提取连续状态向量：当前处于同向第几波推进、前一波回撤吃掉了前推段的百分之多少、均线束开口速率是在扩张（趋势初段）还是在收敛背离（鱼尾末段）。这样即使中度回踩刺穿 `MA20` 落到 `MA35`，只要未跌破结构锚点，波段序数记忆永不丢失。
2. **第二层：候选入场独立发现与白盒蒸馏层（修补 `Track A → Track B` 断链）**
   - **固定极简无自由度基准离场**（如 `1.5σ` 止盈 / `1.0σ` 止损 / `8` 棒超时，作为统一的“入场信息标尺”），先只评价入场。
   - 用**毛条件期望分解 + 实时目标市场摩擦扣减**替代把训练品种成本揉进标签的做法：模型只学习无摩擦物理分布（触盈概率、触损概率、跳空穿损附加期望、超时条件均值），发单时再按当前品种、当前棒波动率、当前是否临近休市动态扣减真实成本。
   - 用**单调/浅层加性规则集（RuleFit / 物理量纲反变换浅树 + 叶子级 LCB 门控）**替代分位数截断版 `Track B`，确保机器筛出的高质量机会 100% 可还原成 `3~4` 条物理无量纲不等式，直接导出为独立策略模块接受反例证伪。
3. **第三层：同入场配对的马尔可夫最优停时离场学习层（补齐真正的 `exit_learner`）**
   - **严禁入场和离场同时自由搜索**（防止组合自由度爆炸）。只有通过第二层独立簇检验并**冻结**的入场信号，才进入第三层。
   - 在完全相同的冻结入场集合与真实成本下，把每笔持仓的逐棒演化建模为低维状态 $S_{t+k}$（当前浮盈 $\text{MFE}_k/\sigma_0$、回吐幅度 $\text{Drawback}_k/\sigma_0$、持仓棒数 $k/H$、短期动量衰减率、`bars_to_session_close`），用折外向后归纳（Backward Induction / Q-learning on OOF paths）学习每根已收盘棒上的三选一动作：**继续持有 / 将止损推至保本或关键位 / 立即平仓**，并强制与固定简单离场做**同入场、同成本配对差值检验**，只有配对净期望和回撤比显著占优才采纳动态离场。
4. **第四层：候选入库 → 下游 `core_v1` 账户组合层**
   - `self_learner` 到“独立事件簇正期望 + 分年分品种稳定 + 剔除大单仍正”即完成使命；并发持仓槽位、跨品种相关性限额、账户最大回撤 R 与资金曲线评估统一交由 `e08_backtest/core_v1` 承接。

---

## 三、建议引入的统计学、数学与量化几何公式

为更直接服务“高胜率、扣费正期望、识别多 K 线与多均线顺序演变、防过拟合”的目标，建议在架构中加入以下 5 组公式（多空天然奇偶对称、无量纲、低自由度）：

### 1. 多 K 线与多均线协同演变的 3 阶截断路径签名（Truncated Path Signature）
当前 `D1` 仅对单条收盘价算 2 阶 Lévy 面积，无法表达“均线先缠绕收敛 → 开口发散 → 价格回踩均线束 → 收回”的三阶段**先后顺序**（交换顺序后普通均值/方差特征不变，但路径签名严格反号）。令无量纲三维路径 $Z_u = (z_u^{(1)}, z_u^{(2)}, z_u^{(3)})$ 分别为归一化价格位置、短中均线差 `(MA10-MA20)/ATR`、中长均线发散度 `(MA20-MA60)/ATR`，在滚动窗口 $[t-L, t]$ 上计算迭代积分：

$$S^{(i,j)}_{t-L,t} = \int_{t-L}^{t} \int_{t-L}^{v} dz_u^{(i)} \, dz_v^{(j)}, \qquad S^{(i,j,k)}_{t-L,t} = \int_{t-L}^{t} \int_{t-L}^{w} \int_{t-L}^{v} dz_u^{(i)} \, dz_v^{(j)} \, dz_w^{(k)}$$

- **几何意义**：2 阶反对称部 $\frac{1}{2}(S^{(1,2)} - S^{(2,1)})$ 精确度量“价格回踩与均线收口谁先谁后”；3 阶项 $S^{(3,2,1)}$ 直接编码“长周期先走平开口 $\to$ 短均线跟进 $\to$ 价格回撤确认”的有序因果链，无需任何手工硬编码阈值（如 `0.06`、`0.35`）即可让树或线性模型自动发现未知多步形态。

### 2. 均线束流形香农熵与离散曲率张量（Manifold Compression Entropy & Curvature）
对均线周期组 $P = \{5, 10, 20, 35, 60, 120\}$，按周期平方根归一化相邻间距 $\Delta_m = |M_{p_{m}} - M_{p_{m+1}}| / (\text{ATR}_t \sqrt{p_{m+1} - p_m})$，定义归一化能量权重 $w_m = \Delta_m / \sum_j \Delta_j$ 与束压缩熵：

$$H_{\text{ribbon}}(t) = -\frac{1}{\ln(|P|-1)} \sum_{m=1}^{|P|-1} w_m \ln w_m, \qquad \kappa_m(t) = \frac{M_{t, p_m} - 2 M_{t-\delta, p_m} + M_{t-2\delta, p_m}}{\delta^2 \cdot \text{ATR}_t}$$

- **几何意义**：多条均线均匀发散时 $H_{\text{ribbon}} \to 1$，局部缠绕蓄势时特征值坍缩；配合带符号二阶加速度 $\kappa_m(t)$，能严格区分“均线刚从缠绕中加速拐头向上（$\kappa > 0$，高胜率起涨点）”与“均线间距虽宽但二阶导已转负（$\kappa < 0$，鱼尾减速段）”。

### 3. 含穿损风险的精确扣费期望与高胜率下界目标函数（Expected Overshoot & Cluster LCB）
高胜率策略最怕“赢十次每次 `+0.8σ`，一次跳空穿损亏 `-3.5σ`”。将单侧毛收益显式分解为触盈、触损（基础止损 + 条件穿损超额 $\xi_{\text{gap}} \ge 0$）与超时三项：

$$g_d(X_t) = p_{\text{fav},d}(X_t) \cdot B_{\text{tp}} - p_{\text{adv},d}(X_t) \cdot \Big(B_{\text{sl}} + \mathbb{E}[\xi_{\text{gap}} \mid \text{adv}, X_t]\Big) + p_{\text{to},d}(X_t) \cdot \mu_{\text{to},d}(X_t) - c_{1t}(t)$$

筛选候选时不按点估计排序，而按**独立事件簇有效样本量 $N_{\text{eff}}$ 校正后的保守下界（Cluster-LCB）**排序：

$$N_{\text{eff}} = \frac{\left(\sum_{c=1}^{C} n_c\right)^2}{\sum_{c=1}^{C} n_c^2}, \qquad \text{Score}_{\text{LCB95}} = \hat{\mu}_{\text{cluster}} - t_{0.95, \, C-1} \cdot \frac{\hat{s}_{\text{cluster}}}{\sqrt{C}}$$

- **统计意义**：高胜率、低方差、少穿损、独立簇数量充足的策略自然排到最前；靠少数单边大趋势（$\hat{s}_{\text{cluster}}$ 极大）或同波段密集重复触发（$C$ 极小）的策略自动被淘汰。

### 4. 最优停时贝尔曼残差（Optimal Stopping Bellman Advantage，用于动态离场）
在冻结入场后的第 $k$ 根持仓棒收盘时，令立即平仓净收益为 $U_{\text{exit}}(S_{t+k})$，继续持有一步（或收紧止损至 $L'$）的折外条件期望值函数为 $\hat{V}_{k+1}(S_{t+k+1})$：

$$Q_{\text{hold}}(S_{t+k}) = \widehat{\mathbb{E}}\big[\max\big(U_{\text{exit}}(S_{t+k+1}), \, Q_{\text{hold}}(S_{t+k+1})\big) \;\big|\; S_{t+k}\big], \qquad A_{\text{stop}}(S_{t+k}) = U_{\text{exit}}(S_{t+k}) - Q_{\text{hold}}(S_{t+k})$$

- **交易意义**：仅当 $A_{\text{stop}}(S_{t+k}) > \tau_{\text{exit}}$ 时提前止盈/截断风险，否则继续持有——用严格的贝尔曼最优停时替代“短线固定 8 棒还是长线宽轨跟踪”的人工拍脑袋二选一，实现真正适应市场节奏的动态持仓。

### 5. 方差学生化 Hansen 优越预测能力检验（Studentized SPA）与平缩夏普比（DSR）
将当前未学生化的 White Reality Check 升级为 Hansen (2005) 学生化统计量，消除多周期混跑时大方差试验霸占最大值的问题：

$$T_{\text{SPA}} = \max_{m=1,\dots,M} \frac{\sqrt{D}\,\bar{d}_m}{\hat{\omega}_m}, \qquad \hat{\omega}_m^2 = \hat{\gamma}_{0,m} + 2 \sum_{h=1}^{B} K\!\left(\frac{h}{B}\right)\hat{\gamma}_{h,m}$$

其中 $M$ 强制取 `RUN_REGISTRY` 累计尝试过的全部候选总数，彻底堵死“多轮手工筛特征族后再单独跑一次检验”的选择偏误。

---

## 四、旧问题复核（基于 `v5.8.3` 实际源码与本次合成实测逐项定性）

| 历史问题主题 | 本次复核分类 | `v5.8.3` 实际源码位置与复现核实依据 |
| :--- | :--- | :--- |
| 同棒双触缺省乐观判赢与 5m 子棒缺口漏检 | **本次复现已修复** | [labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py#L401-L483) 严格校验子棒首尾对齐、内部无缺口及高低点包络，不完整一律回退悲观止损优先（`-1`），并在 `net_win_rate_1t_bounds` 报上下界；单测 `test_28` 与本次交易 B 对账均通过。 |
| D-75 长休市平仓控制误覆写休市前已止盈离场交易 | **本次复现已修复** | [labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py#L735) 拆分了 `actual_exit_ts`（供休市控制判断）与 `outcome_end_ts`（供折间 Purge），`test_29` 实测通过。 |
| 不对称障碍（`1.5:0.75`）下波动率基准 Brier 错位与三分类超时截断 `[-1,+1]` | **本次复现已修复** | [models.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/models.py#L619-L779) 已对齐单侧波动基准并将超时包络放宽至 `>=6.0σ`，`test_30` 实测通过。 |
| 波动分层跨品种错配、`<3` 品种 `ex_top2_mean` 失真、2 列特征 Spearman 崩溃 | **本次复现已修复** | [stats_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py#L462-L545) 与 [features.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/features.py#L1083-L1104) 已改为品种内配对、`<3` 品种返回 `None`、2 列标量安全处理，`test_32` 实测通过。 |
| 实时流式打分偷看 `t+1` 或丢弃最新 `12` 根实盘尾部 | **本次复现已修复** | [pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L539-L674) 的 `predict_frozen_bundle_live` 零读取 `t+1`，本次复现 `series[:t+1]` 与 `+12` 棒重算漂移精确为 `0.0`。 |
| 外盘初期 tick 推断前视、朴素 UTC 截点切片、同品种 `KQ.i@` 别名重入 OOB | **本次复现已修复（局部遗留）** | 外盘首段 tick 与 `KQ.i@DCE.p` 别名在 `test_31` 已修复；但合约月份后缀（`DCE.p2505`）、`+08:00` 时区截点、国内跨午夜 `close_ts` 与 Python OOB 缺省无年份锁**问题仍存在**。 |
| `next_open` 模式对 `t+1` 一字板的可执行性与训练无偏性 | **问题仍存在（转化为严重训练幸存者偏差）** | 评分端 `_filter_exec_signals`（[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L677)）已改为单侧过滤，但训练端 `train_elig_by_code`（[pipeline.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/pipeline.py#L1193)）仍要求双侧同时可成交，把 `t+1` 单边跌停崩盘 100% 踢出训练集。 |
| 序列末尾（EOF）逆向连续封板未平仓交易隔离 | **问题仍存在（引入跨期限污染与主指标擦除）** | [labels.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/labels.py#L720-L749) 虽在记分卡单列了 `unsettled_at_cutoff`，但全局覆写 `outcome_matured=False` 与 `fillable=False`，导致 `h=12` 封板回溯抹除 `h=3` 已平仓亏损，且把所有封板被套大亏从 `Track A` 主期望、Brier 与 WRC 中抹掉。 |
| 前向诊断 `forward_xray` 按 `fill_ts` 对齐与截点后平仓隔离 | **问题仍存在** | [forward_xray.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/forward_xray.py#L146-L156) 在手工构造对象单测中通过，但与真实孵化器 `runner.py` 的 JSON 字段完全失配（`fill_ts/exit_ts` 恒为 `None`），且漏扫成交首棒止损、混减毛 R 与净 R。 |
| 规则蒸馏 `Track B` 还原可读候选策略 | **问题仍存在** | [models.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/models.py#L488-L507) 镜像对称已满足，但离散叶子分位数并列加严格大于号导致正信号发单数为 `0`，且 OOB 漏扣目标市场成本。 |
| 事件簇去重进入候选评估与置信区间 | **问题仍存在** | [stats_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py#L1064-L1089) 仅统计簇个数，胜率、期望与自助法权重仍按未去重原始笔数计算。 |
| 多棒时序演化与回踩波段状态表达（`D1..F1`） | **问题仍存在** | `D1..E6` 可表达 `<=6` 棒短窗顺序；但 `F1` 默认未启用且在 `MA10 <= MA20` 中度回踩时丢失全部波段计数。 |
| MT4 真实 SQLite 文件与国内真实 Parquet 磁盘加载性能及脏数据容错 | **本次证据不足** | 受严格只读与禁读真实行情边界约束，本次仅审查了 [data_guard.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/data_guard.py#L565-L995) 加载源码与内存合成序列，未实测真实磁盘行情文件。 |

---

## 五、研究方法缺口（如何误导结论 + 如何证伪本判断）

| 研究方法缺口 | 会怎样误导研究结论 | 可证伪本判断的最小实验 |
| :--- | :--- | :--- |
| **1. 用未去重原始笔数算胜率与期望，忽视跨品种共震与同趋势连发** | 一波全市场宏观共振行情让 10 个品种同时止盈，会被记作 10 次“高胜率成功”，掩盖其余 4 次独立行情全部止损的事实，把真实胜率 `20%` 的平庸趋势跟随包装成 `71%` 胜率“圣杯”。 | 在开发段同一批信号上同时输出“原始笔数胜率/期望”与“独立事件簇等权胜率/期望”及“单波趋势首触发胜率”；若三者差异 `< 3` 个百分点且净期望同号，则本顾虑在该候选上被证伪。 |
| **2. `next_open` 训练集剔除次棒单边封板样本** | 越喜欢在极端高波动突破前夜发单的模型，越容易因次棒一字板被踢出训练集而呈现虚高的折内/折外评估分，一旦实盘挂单就会在单边反向封板中满仓成交并承受穿损重亏。 | 对比同一冻结特征集在“原双边过滤训练掩码”与“保留全部 `decision_elig` 按单侧真实成交加权”下对高波动跳空样本的预测均值与折外净收益；若两者折外净期望差 `< 0.02σ`，则本判断被证伪。 |
| **3. 缺少 `ex_top5pct` 与按年/按品种稳定性硬门槛** | 策略可能 9 个品种亏钱、全靠 2 个单边大品种或某 3 笔极端暴涨补回全部磨损，账面均值正但实盘绝大多数时间处于连续阴跌回撤，违背“高胜率、低回撤”初衷。 | 对候选集强制计算剔除前 5% 大赢家簇后的净期望与分年中位数；若剔除后净期望仍显著 `> 0` 且 `>=70%` 品种为正，则证伪“靠少数肥尾补亏”的担忧。 |
| **4. 固定短期限障碍（`<=12` 棒）评估长线波段策略，且缺乏同入场离场配对实验** | 真正有长线优势的起涨点可能在 `8~12` 棒内只走出 `+0.6σ`（扣费微利甚至被超时平掉），被短视障碍误杀；反之若直接放开离场参数一起搜，又会把离场过拟合当成入场优势。 | 固定同一批冻结入场，分别回放 `8` 棒对称障碍、`40` 棒结构止损跟踪与折外最优停时离场，比较同入场配对净 R 差值分布。 |
| **5. 多重比较仅校正单次运行内 `4` 个期限，未绑定累计试验次数** | 研究者跨多轮反复增删特征族（`A..F1`）、切换周期（`5m..240m`）、挑障碍比例后，单次报告的 `FDR q < 0.05` 实际族错误率早已接近 `100%`。 | 将历史全部试验日账本合并跑一次学生化 `SPA` 检验；若最优候选在合并全量试验池后仍满足 `p_SPA < 0.05`，则证伪“多重搜索幸存假象”。 |

---

## 六、检验“未知策略发现能力”的自主实验设计（只设计不启动、不开启闭卷）

针对本次复验暴露的四大核心能力缺口（**跨波段序数失忆、白盒规则树静默、动态离场空白、簇膨胀假胜率**），在修复上述 P0/P1 代码缺陷后，建议按以下顺序在**纯合成对照 + `Design_2025_2026` 开发段**上执行 4 项验证实验（**严禁触碰 `Val_Pre2025` 与 `MT4` 闭卷弹匣**）：

### 实验 1：盲测植入未命名多步几何演化规律（验证“发现未知入场 + 白盒规则还原”）
- **选择理由**：直接针对“机器能否发现人未预先命名的高胜率多 K 线/多均线顺序机会，并还原为可读规则（修复 `Track B` 静默）”这一头号缺口。
- **实验设计**：在合成多品种行情中植入两条**不在现有手工状态机列表内**的规律：① 均线束压缩熵连续下降 $\to$ 二阶曲率刚转正 $\to$ 3 棒内首次缩量窄幅阴线未破中轨（正优势 `+0.9σ`）；② 外观相似但二阶曲率已转负的高位缩量阴线（负优势 `-0.8σ`）。连同纯噪声品种一起喂给引擎，要求冻结后的 `Track A` 与修复版 `Track B` 在全新合成样本上同时达到独立簇扣费胜率 `> 75%`，且 `Track B` 导出的物理量纲规则能被人眼逐棒核验。

### 实验 2：中深回踩波段生命周期盲分实验（验证“趋势初段 vs 鱼尾末段”识别能力）
- **选择理由**：直接针对 `F1` 在 `MA10 <= MA20` 时清零波段计数、无法区分第 1~2 波起涨与第 4~5 波鱼尾的结构性盲区。
- **实验设计**：构造包含浅回踩（贴 `MA20`）与中深回踩（刺穿 `MA20` 至 `MA35` 但不破 `MA60` 结构锚点）的 5 波趋势合成世界，令第 1~2 波回踩延续盈利、第 4~5 波鱼尾回踩反转止损。对比：① 当前 `ALL_ABCDE`、② 当前 `+F1`、③ 引入“ATR 迟滞摆动图 + 3 阶截断路径签名”后的特征集。达标线：新特征集必须在第 4~5 波鱼尾上主动将发单率压降至 `< 10%`，且整体独立簇胜率较旧 `+F1` 提升 `>= 15` 个百分点。

### 实验 3：冻结入场下的马尔可夫最优停时 vs 固定离场菜单同路径配对实验（验证“未知动态离场发现”）
- **选择理由**：直接针对 `exit_learner.py` 只有 4 套写死菜单、零学习能力的缺口，同时遵守“先固定入场、再比较离场”防自由度失控纪律。
- **实验设计**：在合成“混合节奏世界”（一半顺风行情 6 棒见顶急跌，另一半顺风行情缓慢推升 40 棒）中，**完全锁定同一批入场时点与成交价**，在早期折上训练三动作最优停时策略（持有 / 推保本 / 平仓），在晚期折（及修复契约后的 `Design_2025_2026` 滚动折）上与 4 套预设固定离场做逐笔同路径配对检验。达标线：配对净 `1t R` 差值的簇自助法 95% 下界 `> 0`，且剔除前 5% 大单后仍优于最优单一固定菜单。

### 实验 4：开发段“去簇膨胀 + 留一板块 + 剔除大单”三关压力漏斗（进入闭卷前的最终预审）
- **选择理由**：验证修补后的统计门控能否在 `Design_2025_2026` 内把靠单边肥尾或跨品种共振混过关的伪高胜率候选彻底筛除，保护珍贵的 `Val_Pre2025` 闭卷弹匣不被浪费。
- **实验设计**：仅在 `Design_2025_2026` 内运行时间滚动折与留一板块（`LOSO`）盲测，候选必须同时通过四道硬指标才准许申请人工复验与闭卷资格：① 独立事件簇 `LCB95` 扣费胜率达标且每簇 `1t` 净期望显著 `> 0`；② `ex_top5pct`（剔除头部 5% 盈利簇）后净收益仍 `> 0`；③ 分年（2025 vs 2026）与 `>= 60%` 品种净期望同为正；④ 纳入 `RUN_REGISTRY` 全量历史试验池后的学生化 `SPA p < 0.05`。

---

## 七、最终三问独立作答

1. **代码是否正确？**
   - **部分正确，存在 2 项高风险（P0）和 4 项中高风险（P1）实锤缺陷。** 实时打分因果性、特征多空极性镜像、单笔跳空/双触/隔夜费用对账是正确的；但 `next_open` 训练集剔除单边封板崩盘样本、`forward_xray` 与真实孵化器 JSON 字段失配且漏扫成交首棒止损、记分卡胜率未按独立事件簇加权、`Track B` 分位数并列零发单、国内跨午夜收盘越界与 `+08:00` 时区偏移均被最小合成反例确凿复现。
2. **实验能否支持结论？**
   - **当前不能完全支持。** 引擎输出的评估报告能支持“某组局部特征在温和可双边成交样本上相对随机置换有短窗相关性”，但由于训练幸存者偏差、末尾封板亏损从主指标抹除、跨品种未去重胜率膨胀、跨品种 Brier 辛普森偏误以及缺少分年/剔除头部大单硬核验，当前实验输出**不能支持**“已找到扣费后高胜率稳定正期望策略”或“前向离场归因有效”的结论。
3. **策略是否真的有优势？**
   - **在合成可控规律上证实了局部检出机制，但在真实市场上的优势目前属于“未证实（证据链未闭环）”。** 合成实验仅证明 `hgb` 配合局部特征能检出 `<=6` 棒非线性与先后顺序规律；真实市场是否存在扣除真实摩擦、抗跳空封板、跨年份跨未见板块仍稳健的高胜率正期望优势，必须先修补上述 P0/P1 口径漏洞、在 `Design_2025_2026` 通过独立簇与剔除大单检验后，经独立复验并在 `Val_Pre2025` 单次闭卷通过方可确认。
