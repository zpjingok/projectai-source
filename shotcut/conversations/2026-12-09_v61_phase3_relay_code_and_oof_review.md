# `self_learner v6.1`（`phase3_relay`）工程代码与 OOF 产物深度复审报告

- **审查日期**：2026-12-09
- **审查对象**：`/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/` 全量 8 个模块 + `tests/test_v61_relay.py` + `runs/v61_phase3_relay_oof/` 4 份交付产物
- **对照规约**：`SL-V6.1-P3-RELAY-20261208` + 项目宪法 v2（`AGENTS.md`）
- **总裁决**：**`FAIL`（不通过，严禁推进 `OOT_2025` 2 号弹匣，严禁基于当前产物下策略结论）**

---

## 一、核心结论摘要

1. **Stage A 单测表面全绿，但存在明显盲区**：在 `.venv` 中实测 `python -m unittest quant_lib/self_learner/phase3_relay/tests/test_v61_relay.py` 结果为 **`13/13 PASS`（0.258 秒）**；但 `UT-61-12` 为空壳测试，`UT-61-08` 漏测合法接力放行路径。
2. **存在 4 项 P0 级红线违规（含真实跨年前视泄露与双向因果篡改）**：
   - MT4 迁移轨使用国内 `2023-12-24` 拟合的规则与分位数去回测 MT4 `2021–2023` 年（实锤前视泄露）；
   - `extract_post_entry_trajectory` 硬编码 `tp_guard_r=2.0`，实测复现双向因果 bug：既误杀工况 III 首棒暴涨 `+2.1R` 的顶级起爆单，又允许 Scratch 覆盖工况 I 盘中已 `+1.2R` 止盈落袋的成交单；
   - Purged Walk-Forward 未清洗 `regime_holds`（`96h` 持仓）与 `scratch_exit_ts` 跨年边界；
   - MT4 存在 `806` 笔（OOF `236` 笔）`subbar_incomplete`，直接违背 `== 0` 铁律；国内 `15m` 既未按规约加载 `1m` 子线，也未在 OOF 中执行。
3. **三大核心模块在 `run_v61_oof.py` 中“只导入不调用”，波段接力与组合风控实为挂空挡**：
   - `WaveRelayEngine`、`EntryMetaLearner`、`simulate_v61_portfolio`、`aggregate_wave_cluster_means`、`MonotonicScratchAdvantageModel` 在主链路均未接入执行。
4. **工况阈值与 18 维特征分布严重错配，导致 `86.6%` 交易被误塞入工况 I**：
   - `dist_to_swing_wall_atr` 全库中位数仅 `0.386` ATR，路由规则硬写 `< 2.5 ATR` 进工况 I、`>= 4.5 ATR` 进工况 III，导致国内现役 3 席 `86.6%` 被压成 `1.2R~1.8R` 快打，工况 III 坍缩至 `4` 笔（`0.1%`），造成 OOF 净收益由 `+151.8R`（`w95=+76.0R`）暴跌至 `-6.3R`（`w95=-100.5R`）。
5. **磁盘交付产物已过期且含口径污染**：`runs/v61_phase3_relay_oof/` 产出于 `05:45`，源码在 `05:49–05:51` 被修改但未重跑；旧产物中 `arm_fixed2r` 与 `arm_trail3p` 把周末休市算入持仓棒数（均值 `172.3` / `268.2` 棒，失真 7~10 倍）。
6. **现有六道晋级硬门结果：`0/6` 通过**（国内 `0` 弹匣消耗确认成立，但所有统计与工程门控均不达标）。

---

## 二、问题分级审计清单（含精确代码定位与复现证据）

### P0 级：红线违规 / 前视泄露 / 因果破坏（必须阻断修复）

| 编号 | 缺陷摘要 | 代码定位 | 实测反例与影响 |
| :--- | :--- | :--- | :--- |
| **P0-1** | **MT4 迁移轨跨年时间穿越（前视泄露）** | [run_v61_oof.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/run_v61_oof.py#L985-L991) & [#L1033](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/run_v61_oof.py#L1033) | 将国内 `2024` 折（训练至 `2023-12-24`）产出的 `last_fold_rules` 与 `last_fold_quantiles` 直接用于回测 MT4 `2021, 2022, 2023, 2024` 四年，并作为主轨六门裁决输入。违背严格因果与逐年 Walk-Forward 铁律。 |
| **P0-2** | **固定 `tp_guard_r=2.0` 造成双向盘中因果错杀** | [run_v61_oof.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/run_v61_oof.py#L262-L273), [scratch_timing_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/scratch_timing_learner.py#L103-L203) | **反例 1（误杀工况 III 顶级起爆单）**：实测第 `1` 棒暴涨至 `+2.15R` 收 `+2.10R`，`extract_post_entry_trajectory` 因触发 `tp_guard_r=2.0` 将第 `2` 棒 `alive_at_close[2]` 置 `False`、`psi_dict(2)=None`，`confirm_or_fallback_at_launch` 误判起跑失败并强行降级至工况 II（OOF 工况 III 命中 `31` 次被降级 `27` 次）。<br>**反例 2（覆盖工况 I 已止盈单）**：工况 I 动态 TP 为 `1.2R`，第 `1` 棒盘中涨至 `+1.4R` 已真实止盈 `+1.087R`；但轨迹器因未达 `2.0R` 仍判第 `2` 棒存活，后续若触发 Scratch 直接按 `-0.513R` 覆盖已结账盈利单。 |
| **P0-3** | **Purged 边界未清洗 `regime_holds` 与 `scratch_exit_ts`** | [run_v61_oof.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/run_v61_oof.py#L604-L607) | 训练折仅过滤 `e.trail3p_exit_ts < v_start`，未过滤工况 III（`96h` 持仓或 `C-05` 跌停顺延）及各 `k` 棒 `scratch_exit_ts < v_start`，存在跨年标签边界渗透。 |
| **P0-4** | **MT4 子线不完整违背 `== 0` 铁律；国内 `15m` 缺 `1m` 子线且漏跑** | [audit_manifest.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v61_phase3_relay_oof/audit_manifest.json#L14-L21), [run_v61_oof.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/run_v61_oof.py#L405-L459) | MT4 扫描出现 `806` 笔 `subbar_incomplete`（OOF `236` 笔），违反第 6.1 节硬门。国内未按第 2.2 节为 `15m` 构建 `1m` 子线（一律传 `5m` 子线），且已跑产物 `timeframes_domestic` 仅为 `30m, 60m, 120m`（漏 `15m`）。 |

---

### P1 级：架构断链 / 核心逻辑缺陷 / 规约要求未落地

| 编号 | 缺陷摘要 | 代码定位 | 事实与数据证据 |
| :--- | :--- | :--- | :--- |
| **P1-1** | **核心模块在 `run_v61_oof.py` 中“只导入不调用”** | [run_v61_oof.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/run_v61_oof.py#L89-L103) | 扫描源码确认：`WaveRelayEngine`（仅第 `103` 行导入）、`EntryMetaLearner`（仅第 `89` 行导入）、`simulate_v61_portfolio`（仅第 `94` 行导入）、`PortfolioTradeCandidate`（仅第 `93` 行导入）、`aggregate_wave_cluster_means`（未导入）在运行主流程中调用次数全部为 **`0`**。结果：OOF 实际未执行波段接力、未执行入场元学习过滤、未执行 `v5.9.3 G1+` 板块/相关性/总敞口风控。 |
| **P1-2** | **`v6.0.2` 象限②噪声簇 JSON 键名写错，物理剔除全空** | [entry_meta_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/entry_meta_learner.py#L110-L120) vs [three_quadrants_summary.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/three_quadrants_summary.json) | 真实 JSON 键名为 `Q1_CORE_GOLDMINE_ids: [0]`、`Q2_ILLUSION_OR_NOISE_BAN_ids: [1,2,3,4,5,6]`；代码查 `quadrant_2_noise_trap` / `Q2_noise`，实测 `load_v60_atlas_baseline()` 返回 `excluded_noise_clusters=[]`、`gold_clusters=[]`。此外若未来 `admitted_probes` 非空，`V60AtlasBaseline.transform` 会按 `d = len(medians)` 静默截断，或触发 `EntryMetaLearner._standardize` 弃用冻结缩放器。 |
| **P1-3** | **工况 I/III 墙距阈值与 `dist_to_swing_wall_atr` 分布严重错配** | [regime_exit_router.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/regime_exit_router.py#L202-L217), [wide_context_features.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/wide_context_features.py#L618-L636), [scaler_2016_2024.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/scaler_2016_2024.json#L39) | `dist_to_swing_wall_atr` 为过去 `180` 棒内任意 `5` 棒局部波峰距收盘距离，全库中位数仅 `0.386` ATR（任何顺势回调单前方都有刚走出的前波小高点）。硬写 `min_wall < 2.5` 进工况 I、`>= 4.5` 进工况 III，导致国内现役 3 席分布严重畸形：<br>- 工况 I：`3,189` 笔（**`86.6%`**）<br>- 工况 II：`489` 笔（**`13.3%`**，规约预期 `75%~80%`）<br>- 工况 III：`4` 笔（**`0.1%`**，规约预期 `15%~20%`）<br>顺势单被大规模砍成 `1.2R` 短打，直接打崩收益。 |
| **P1-4** | **`portfolio_sim_v61.py` 误杀全部合法的工况 III 保本后接力单** | [portfolio_sim_v61.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/portfolio_sim_v61.py#L155-L202, L239) | 母单在 `active` 中全程按固定 `req_u=1.0` 记账，不随保本时刻归零。实测构造合法工况 III 接力单（母单已推保本 `base_risk_u_at_entry=0.0`，接力单 `risk_u=0.8`），代码算 `eff_base_u = max(1.0, 0.0) = 1.0`，`1.0 + 0.8 > 1.0` 触发 `symbol_net_risk_cap` 拦死（`n_accepted=1`）。另：接力单被混入 `assign_causal_wave_clusters` 可能干扰非接力主簇选举；第 `254` 行把 `len(accepted)` 错当 `n_wave_clusters`。 |
| **P1-5** | **`scratch_timing_learner.py` 违背规约四项设计要点** | [scratch_timing_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/scratch_timing_learner.py#L499-L663), [run_v61_oof.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/run_v61_oof.py#L615, L665-L669) | ① `MonotonicScratchAdvantageModel` 拟合后完全未被规则搜索或推理使用（死代码）；<br>② 缺失规约 4.2 的 `γ=0.0` 与 `γ=0.5`（含接力恢复增量）双口径交叉验证，且第 `576` 行允许 `delta_pure > -0.02`（负纯收益放行）；<br>③ 在同一训练集上网格穷举 `396` 组参数后直接在同一训练集上算未校正 `p < 0.05`（MT4 训练集 `p=0.0010`，OOF 立即反转亏 `-0.00315R, p=0.7596`）；<br>④ 训练折 `q70_launch` 固定在 `k=2` 标定，验证折却切到 `k_launch = rule_pre.k_checks[0]`（可为 `4/5`），训练/验证尺度错配。 |
| **P1-6** | **1 手兼容轨错用 2 手离场时刻；`apex_split` 分仓当根漏判保本与无效止损位** | [regime_exit_router.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/regime_exit_router.py#L617-L722), [run_v61_oof.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/run_v61_oof.py#L711-L726) | ① `simulate_regime_exit_trade` 未单独返回 1 手路径的 `exit_ts_1` 与 `hold_bars_1`，导致 1 手轨周转效率、C-01 非重叠锁与月度归属全用 2 手底仓数据；<br>② `apex_split` 在 `tp1_r` 触发当根直接 `continue`，不检查该棒后续子柱是否打穿 `+0.15R`；若当根冲高回落收 `-0.2R`，`runner_sl = max(0.15, min(-0.2, ...)) = 0.15` 高于收盘价；<br>③ 全工况硬加 `48h/96h` 超时平仓，规约 5.1 并无此规定且与 `KF-17` 及工况 III 趋势底仓冲突。 |

---

### P2 级：产物过期 / 指标口径失真 / 宪法与单测缺失

| 编号 | 缺陷摘要 | 代码定位 | 事实与数据证据 |
| :--- | :--- | :--- | :--- |
| **P2-1** | **磁盘产物过期且含“周末持仓棒数”污染** | [runs/v61_phase3_relay_oof/](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v61_phase3_relay_oof/)（`05:45`）vs 源码（`05:49–05:51`） | `audit_manifest.json` 缺少现行代码字段 `position_granularity`、`v60_atlas_baseline`。`regime_relay_comparison.json` 中 `arm_fixed2r` 均持仓 `172.31` 棒、`arm_trail3p` 均持仓 `268.24` 棒（含周末休市），而 `arm_regime_only` 为 `24.69` 棒，百棒效率完全不可比。 |
| **P2-2** | **`exposure_adjusted_calmar` 未做暴露调整；时区切分需统一** | [compound_objective.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/compound_objective.py#L181-L189, L231-L234, L363) | `exposure_adjusted_calmar` 实际等于普通 `CAGR / MaxDD`，未使用时间暴露比例；月/年/日桶统一按 UTC 切分，未显式区分国内墙钟时间戳与 MT4 UTC 时间戳。 |
| **P2-3** | **单测盲区与宪法 7 项必报缺失** | [test_v61_relay.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/tests/test_v61_relay.py#L663-L669) | ① `UT-61-12` 未做真实流式压测，仅查测试进程 `ru_maxrss`；<br>② 交付 JSON 缺失 `AGENTS.md` 规定的每次回测必报项（真止损率与平均穿损、品种×周期拆分、剔除 Top 2 品种净 R 及 15 品种中位数）。 |

---

## 三、现有 OOF 快照（过期版本）指标与六道晋级硬门核对

> 注：以下数据来自当前磁盘 `runs/v61_phase3_relay_oof/regime_relay_comparison.json`（`05:45` 产出，存在上述 P0/P1/P2 问题，仅作基线取证，不可作决策依据）。

### 3.1 国内现役 3 席（真实主力合约，2020–2024 OOF，2 跳成本）

| 对照策略 | 笔数 | 总净 R（1 跳 / 2 跳） | 95% 缩尾净 R | 月正收益占比 | 均持仓棒数 | 最大回撤 | Calmar | 正收益年份 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 宽吊灯基准 (`arm_trail3p`) | 2,209 | `+183.4 / +151.8R` | `+76.0R` | `61.7%` | `268.2*` | `35.5%` | `+0.75` | `4/5` |
| 固定 2R 框 (`arm_fixed2r`) | 3,166 | `+115.5 / +71.0R` | `+70.2R` | `53.3%` | `172.3*` | `49.7%` | `+0.18` | `3/5` |
| 仅工况分流 (`arm_regime_only_2lot`) | 3,682 | `+45.5 / -6.3R` | `-100.5R` | `45.0%` | `24.7` | `47.3%` | `-0.12` | `3/5` |
| v6.1 全量 (`arm_v61_full_2lot`) | 3,682 | `+45.5 / -6.3R` | `-100.5R` | `45.0%` | `24.7` | `47.3%` | `-0.12` | `3/5` |

`*` 标星数字为旧版代码把周末休市计入持仓棒数所致污染值。

### 3.2 六道晋级硬门现状（主轨 `primary_active3`）

| 硬门 | 门槛 | 实测值 | 状态 |
| :--- | :--- | :--- | :--- |
| Gate 1：缩尾双正 | 国内与 MT4 `w95 > 0` | 国内 `-100.51R` / MT4 `-118.56R` | **FAIL** |
| Gate 2：月度稳健与逐年全正 | 月正 `>= 65%` 且全自然年正 | 月正 `45.0%`、正年 `3/5` | **FAIL** |
| Gate 3：起跑 Scratch 真增益 | 相对仅工况分流 `delta > 0, p < 0.05` | `delta = 0.00000R, p = 1.0`（国内全 `NO_OP`） | **FAIL** |
| Gate 4：资金效率与回撤 | `MaxDD <= 15%`、`Calmar >= 1.35`、效率 `+35%` | `MaxDD 47.3%`、`Calmar -0.12`、效率 `-963%` | **FAIL** |
| Gate 5：抗基差与零缺子线 | 合约/指数保持率 `>= 75%` 且 `subbar_inc == 0` | 保持率 `74.7%`（MT4 `subbar_inc = 236`） | **FAIL** |
| Gate 6：跨市场双正 | 国内与 MT4 笔均 `> 0` | 国内 `-0.00171R` / MT4 `-0.04401R` | **FAIL** |

---

## 四、最小可行修复路径（按顺序执行）

1. **先止血修 P0 因果与泄露**：
   - 修复 MT4 迁移轨改为逐年滚动对齐（用国内 `<= yr-1` 折规则评估 MT4 `yr` 年）；
   - 按各工况真实 `tp_r` 分别提取/校验盘中存活态（彻底废弃全局硬编码 `tp_guard_r=2.0`）；
   - 补全训练折 `regime_holds` 与 `scratch_exit_ts` 的 `< v_start` 清洗；
   - 定位并根治 MT4 `806` 笔 `subbar_incomplete`，并为 `15m` 接入 `1m` 子线。
2. **修通 P1 核心机制与路由分布**：
   - 修正 `entry_meta_learner.py` 读取 `Q1_CORE_GOLDMINE_ids` / `Q2_ILLUSION_OR_NOISE_BAN_ids`；
   - 修正工况 I/III 的空间墙判定（区分宏观均线墙 `dist_to_macro_ma_wall_atr` 与结构性前高墙，停止用中位数仅 `0.386 ATR` 的 5 棒局部小高点把 86.6% 顺势单扫入工况 I）；
   - 在 `portfolio_sim_v61.py` 为母单引入 `breakeven_ts` 动态风险递减，放行合法的工况 III 保本后接力单，并补齐正例单测；
   - 将 `WaveRelayEngine`、`EntryMetaLearner`、`simulate_v61_portfolio` 真正接入 `run_v61_oof.py`，并修齐 1 手轨独立 `exit_ts_1 / hold_bars_1` 与 `apex_split` 分仓当根盘中校验；
   - 修复 `scratch_timing_learner.py`：引入折内时间切分验证防 `396` 组穷举数据窥探、统一训练/验证 `k_launch`、接入单调模型蒸馏与 `γ=0/0.5` 双口径校验。
3. **补齐宪法 7 项必报与重跑 Stage A/B**：
   - 替换空壳单测 `UT-61-12` 为真实逐品种流式 RSS 压测，补齐回归单测（含本报告全部 P0/P1 反例）；
   - 在严格 `<= 2024-12-31`（`0` 弹匣消耗）下重跑单次全量 OOF，再按六道硬门做客观裁决。
