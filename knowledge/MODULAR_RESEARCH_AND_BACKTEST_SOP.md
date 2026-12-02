# 预备役孵化与五阶解耦研究及回测总纲（`knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md` · `D-72 / D-73 / D-74 / D-75 / D-76 / D-77 / D-78 / D-81 / D-82`）

> **立档依据**：ZPJ 2026-11-21 逐项拍板确认（2026-11-25 结合 `Run 196~208` 实证与 `D-75~D-78` 同步校准），并在 [`AGENTS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/AGENTS.md) 强制路由。**`antigravity`（及正式闭卷/进影子时的独立复验 subagent）开展新子策略孵化、日常监控、离场优化或回测前，必须先读本文件与 [`D-61`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/DECISIONS.md)。**
> **当前工作模式（2026-11-25 校准）**：① **先过 `D-78` 四道闸门硬刹车**：`regimes/` 开发默认禁止自动跑全市场交易回测或消耗闭卷预算，必须依次过「闸门 1 纯认形验收 → 闸门 2 无离场裸价 Event Study →（ZPJ 放行）→ 闸门 3 离场沙盒 →（ZPJ 点名）→ 闸门 4 闭卷」；② **纯认形/单均线原语与预备役孵化期（`D-59 / D-73`）**不强制跑全量回测，优先用 Workbench `🧪预备` 事后真走势与样本池体检；③ **进入算子消融、背景过滤或离场配对时**，在 `Design_2025_2026` 按第 2~3 阶并行向量化快跑（`1~2` 分钟内完成），严守 `Val_Pre2025` 与 `MT4 C2~C5` 闭卷预算。

---

## 〇、日常孵化闭环：预备役监控观察轨 + 事后真走势 + 三桶定期递归进化（`D-73` · 当前主工作模式）

### 0.0 `regimes/` 研发四道闸门硬刹车协议（`D-78` · 根治“疯狂跑回测 → 不行”怪圈）

> **硬刹车铁律（`D-78 / D-82`）**：未通过前一道闸、未经 ZPJ 明确放行，严禁跨进下一道；开发 `regimes/` 状态机默认**禁止**自动触发全市场交易回测，探索对话内**严禁**自主消耗 `Val_Pre2025` / `MT4` 闭卷预算。**worktree 式分支进化**：每类动态背景状态机（盘整、圆弧翻转、大均线 S 弯、双轨扇形等）保留冻结基线 `v1` 不动，新理解开独立分支（如 `v2 / rev_v1`）并存；未过闸门 1+2 前严禁跑交易盈亏回测或给底层规律判死刑。

| 闸门 | 只回答这 1 个问题 | 做什么（怎么验） | 停手 / 返工规则 |
| :--- | :--- | :--- | :--- |
| **闸门 1 · 纯认形验收**<br>（仅动 `regimes/`） | **公式写明白了吗？标出来的东西像不像目标形态？** | 只写纯状态机（零离场、零盈亏），在 `samples_pool.json` + 随机抽样 `15~20` 段真实触发窗口（或挂 Workbench 仅画状态标签）核对**命中与假阳性** | 标出来不是目标现象 $\to$ **原地改公式**，严禁进回测 |
| **闸门 2 · 条件分布体检**<br>（Event Study，无任何离场） | **这个状态本身有没有统计信息量？想法缺不缺维度？** | **不写止损/止盈/账户**。只统计状态触发后未来 `3/5/10/20` 根的裸价格特征：最大顺行 `MFE`、最大回撤 `MAE`、回踩 `MA3/MA10` 概率、反转 vs 续势比例，直接对比基准态（如 `R2` 慢推轨道） | ① 与对照组无显著差异 $\to$ **公式缺关键变量**（如缺大周期位置、缺前段涨幅），退回补想法，**不试离场**；<br>② 差异显著 $\to$ **锁死 `regimes/` 版本**，经 ZPJ 放行进闸门 3 |
| **闸门 3 · 离场与再入沙盒**<br>（锁死识别器，只换动作） | **在已验真的状态下，哪种离场/再入动作最匹配？** | 锁死 `entries/`（S 弯）与 `regimes/`，只在该状态触发的子集上横向试不同离场/再入（全平、减仓、移损、专用续势再入），看配对分布与典型案例 | 某种离场亏只否定**该离场**，**不否定已过闸门 2 的识别器**；禁止为凑全局正数硬切周期 |
| **闸门 4 · 闭卷与上线**<br>（仅 ZPJ 点名触发） | **定型组合能否跨样本/跨市场活下来？** | 前 3 闸全部定型且获 ZPJ 显式授权，才跑 `Val_Pre2025` / `MT4` | 探索对话内**零闭卷消耗** |

### 0.1 严格区分两条监控轨（既满足日常观察，又不违反宪法影子准入门槛）

| 轨道 | 定位与准入门槛 | 能否随便改公式 | 主要看什么 |
| :--- | :--- | :---: | :--- |
| **正式影子账本**<br>（[`shadow_strategy_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_strategy_ledger.py) `#1~#26`） | **准实盘考场**：必须先通过研究与回测验收、写入 [`STRATEGY_ROSTER.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_ROSTER.md) 并钉死冻结日 | **严禁乱改**<br>（攒满 `30~50` 笔前向后统一裁判） | 检验冻结候选的真实前向净利、回撤与执行表现 |
| **预备役日常监控观察轨**<br>（`Incubator Monitor` · 插件目录 [`live_monitor/incubator/strategies/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/_template.py) + Workbench 原位 `🧪预备` 标签） | **日常孵化实验室**：专供还在打磨中的 `2MA`、`3MA`、`逆大线抢波段`、`危险阶段动态离场` 每日扫描近期行情；上线前仅做 `3~5` 张最小代码验真，取消强制多轮盲审，丢 `.py` 进 `strategies/` 即在工作台行情图直出靛蓝底色 `🧪预备` 标签（独立显示/隐藏开关，不占正式影子名额） | **随时自由迭代**<br>（不占正式影子名额、改完重跑即生效，移入 `_archive/` 即下线） | ① 盘中/盘后直接在 Workbench 行情图点 `🧪预备` 标签看入场/止损/平仓线；<br>② **过几天回头看事后走出来的真 K 线和模拟盈亏**（以真走势盈亏当裁判，弥补肉眼盲判偏差） |

### 0.2 两层只读 `ABCD+M` 自动体检与状态交叉进化协议（`D-81` · 零阈值穷举 · 零前向选参污染）

- **工具入口**：[`quant_lib/diagnostics/auto_xray_abcd_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/auto_xray_abcd_v1.py)（完整公式见 [`FORMULA.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/FORMULA.md)）。
- **Layer 1（通用成交账本互斥完备五桶，`0.00R` 闭合对账，全局仅算 15 标准品种无 `au/ag`）**：
  - `Bucket_D_FatTail`（`net_2t_r >= +4.00R` 或 `Top 5% & > +0.30R` 硬保护底座，新方案肥尾留存须 `>= 95%`）；
  - `Bucket_A_InstantStop`（`<= -0.80R & MFE < +0.50R` 入场撞墙/假形态）；
  - `Bucket_B_Giveback`（`MFE >= +2.50R & <= +0.30R` 大浮盈坐电梯回吐）；
  - `Bucket_C_SlotZombie`（非 A/B/D，`bars_held >= 20 & MFE < +1.00R & <= +0.20R`，并核算 `Cap_FreeBE=8` 满槽拒单影子净 R `Blocked-Signal Shadow R`）；
  - `Bucket_N_Normal`（其余已平仓单）；`Incubator` 严格按 `entry_ts >= START_DATE` 物理隔离真前向与 `900b` 滚窗；并报账户 `MAR_R`、去 Top 2 品种净 R（`ExTop2_R`）与 15 品种单品种中位数。
- **零前视在途截面 `t*` 与 Layer 2 冻结状态交叉 + 外挂 `Bucket_M`**：
  - 严禁在事后 `MFE` 最高点取数；仅在持仓存活收盘棒锁定首次触发，互斥拆为 **`T_CLOSE25`（收盘站稳 `>= +2.5R`）** 与 **`T_WICK25_REJ`（盘中 `>= +2.5R` 且收盘 `< +1.5R` 长影受阻）**（辅以 `+2.0R` 档与 `j+3/5/8` 早期点火）；
  - `L2` 只读挂载 `quant_lib/regimes/` 已冻结离散状态输出固定「状态 × 五桶」交叉表，外挂 `Bucket_M` 静态对账 `samples_pool.json` 漏单池。
- **前向防火墙、正式影子五桶蒸馏新状态机闭环与立项二元分流（`D-81 / D-82`）**：真前向结果只用于监控报警、淘汰差策略与作为**找新病灶的显微镜**，严禁拿前向选参调阈值；正式影子 `26` 席同步纳入 `ABCD` 五桶体检，`L2` 除交叉旧状态机外，允许对照 **桶 A（瞬死）vs 桶 D（真肥尾）** 提炼新结构假说，退回 15 品种 `Design_2025_2026` 验真双硬线——**专砍桶 A 垃圾单 且 桶 D 肥尾留存 `>= 95%`** 才封版升格入 `quant_lib/regimes/`（砍 A 伤 D 归为“必要试错成本”放过）。I 类编码/数学机制缺陷允许 `N=1` 即修，II 类经验过滤/离场收紧须 `N >= 10~15` 或 `L2` 显著集中失血且同表对照温和动作（降仓/棘轮）vs 激进动作（硬拦/市价平）；预备役仅区分完整交易策略轨与纯识别/单刻度探针轨，**不设硬数量上限**。
- **跨族统一日常暂存收件池（`triage_samples_pool.json` · 只收不改）**：日常看盘发现的好样本漏单、影子/预备役不合适信号统一暂存至 [`quant_lib/diagnostics/triage_samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/triage_samples_pool.json)（支持 Workbench 信号浮条/顶栏「📥 暂存池」一键录入，或单开“收件对话”由 agent 只读查覆盖、归 `family` 族、写入并报数——**严禁在收件阶段改公式或跑全市场回测**；仅查出 I 类代码硬 Bug 时提示另开修复对话；某族攒满 `>=10~15` 条再正式立项并同步沉淀进对应分支 `samples_pool.json`）。

---

## 一、核心研发范式大白话版：“底层共享几何原语与已锁底座，上层按（结构簇 × 刻度 × 周期）拆独立 route 分本子记账”

> 用一句话记住：**底层只造可复用的单均线几何原语（`直线 / 圆弧 / S弯`）与通用模具，但绝不强求同一套阈值跨刻度一刀切；出信号、看图和算账时，按 `(结构簇 × 刻度 × 周期)` 拆成独立 route 各自单独记账（`D-76 / D-77`）。**

1. **为什么既要共享几何原语，又严禁跨刻度一刀切混用**：
   - 不要为每个品种或单张样本堆砌死数字补丁；但**不同均线尺度存在客观动力学差异**（实证反例：[`Run 194`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_194_b1_geo_vol_decouple_ablation_ag_explore/report.md) `keep_geo` 在 `5/10/20` 与 `10/20/35` 分位数单调方向完全相反；[`Run 200`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_200_fast5_track1_b4_debloat_pruning_ag_explore/report.md) 快线圆顶锁在 `5/10/20` 赚 `+442.88R`，移到 `10/20/35` 却误伤 `-112.82R`；[`Run 206`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_206_scurve_v2_regimes_ma5060_tsoup_ag_explore/report.md) `R4_CounterCap` 在 `5/10/20 T1` 仅 `+13.51R`，在 `10/20/35 T2` 却贡献 `+139.79R` 主利润）。
2. **底层共享原语 + 上层独立模具/底座体系**：
   - **单均线三原语积木（[`quant_lib/regimes/ma_primitives/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/ma_primitives) & [`single_ma_scurve.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/single_ma_scurve.py)）**：`{直线 Line, 正反圆弧 Arc（含 ARC_TO_LINE）, 单线 S 弯（SHALLOW_S / DEEP_S）}`，以及中观演变状态机 [`meso_wave_evolution/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/meso_wave_evolution/v1.py)（`5_10_20 / 10_20_35 / 20_35_60` 分尺度独立出态）。
   - **模具 1 · `F2(快线, 慢线)`（两线起爆模具）**：专抓刚起势的转折——**慢线持续圆弧托底 + 快线走一个 S 形回踩再拐头**（填 `(5, 10)` 或 `(10, 20)` 分轨检验）。
   - **模具 2 · `F3 / S-Curve V2(快线, 中线, 慢线)`（三线稳态推进与四拍接力底座）**：已锁定 [`Run 196 V2`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/v2_dual_track_engine.py)（`sha12=ab137549843c`）为 S 弯 1 号只读底座（含 `Track1_B4` 稳加速与 `Track2_b5` 底部成弧接力，分 `5/10/20` 与 `10/20/35` 独立运行）。
   - **模具 3 · `Orbit`（平行轨道模具）与外挂上下文开关 route（`D-77`）**：专抓 `20-35 / 35-60` 慢线通道回踩，或锁死盈利底座后外挂“背景开关（如 `MA35` 成弧 + `5→10→20` 依次穿线）+ 均线/K 线子识别器 + 动态出场”独立 route。
3. **原语共享、账本分家的铁律**：
   - **改进认知或遇不兼容新样本簇时**：已锁底座不动，按 `D-76 / D-77` 升级原语或拆出独立 `route`（严禁在单条公式内堆砌 `>=2` 个魔数补丁）；
   - **日常监控与回测算账时**：按 **`(模具/route × 刻度 × 周期)` 拆成独立识别器、各自独立记一本账**（比如 `V2_T1 5-10-20 [15m]` 一本、`V2_T2 10-20-35 [120m]` 一本），谁赚钱、谁亏钱、谁被滑点吃光一目了然，**绝对不混在一个大 `OR` 函数里乱抢仓位**。

### 1.4 既有探索参考库定位：[`live_monitor/dynamic_blocks`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks)（仅借鉴零件思想，不锁死为底座）

1. **为什么统一动态量化模型可行（以及从 `dynamic_blocks` 中借鉴什么思想）**：
   - `Run 159~163` 的失败来自脱离上下游孤立看 `2` 条 `SMA`、对着随机错卡连打 `15+` 个局部阈值补丁，而非“通用刻度模型”本身有错；
   - 以 [`live_monitor/dynamic_blocks/v4_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v4_engine.py) 验证的**多均线链耦合 + 职责分离思想**，未改一字直接对照 `Run 163` 第 5 轮 blind 错卡实测结果：
     - `#16 KQ.i@SHFE.ru 60m`（ZPJ 批“轨道行情，10-20 没 3 阶段”）：先判为 `Stage4_ParallelOrbit (20-35-50-60)` + `STATE_B`，`0` 误发 `10-20` S3；
     - `#13 KQ.i@SHFE.sp 15m`（ZPJ 批“ma10 第一阶段不好看”）：先检出 `WAVE2_DECAY_10_20` + `STATE_B`，否决 `10-20` S3；
     - `#12 KQ.i@CZCE.OI 5m`（ZPJ 批“ma10 坑洼不流畅”）：未发 `10-20` S3（仅 `5-10-20`）；
     - `#20 KQ.i@DCE.p 10m`（ZPJ 批“不好看”）：判为 `Stage4_ParallelOrbit (20-35)` + `STATE_B`，未发 `10-20` S3；
     - `#11 KQ.i@SHFE.sp 1d`（`F2_v5` 误报 `5-10` 做多）：判处于 `SHORT Stage2` + `STATE_C_MA10_REVERSED` + `WAVE2_DECAY_20_35`，多头 `0` 触发；
     - 正例 `#15 KQ.i@DCE.p 30m`（`good`）命中 `10-20 Stage3_Buy2_ReCrossResume`，[`STR-V2-0012/S-0623`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0623.json)（`IM 120m`）当根命中 `5-10-20 Stage3_Buy1_CorridorTurn`。
2. **为什么绝对不能把 `v4_engine.py` 直接锁死成强制底座（已核实 `4` 项硬缺陷）**：
   - **缺陷 ①（名义零魔数、实则仍含十余处经验常数）**：轨道含 `min_gap_atr=max(0.22,...) / -0.35*atr / run>=5 / ratio>=0.25 / 1.6*min_gap_atr`，双线含 `pk_gap<0.75*atr / gap_fm<0.25*atr / -1.5*atr`，衰减含 `0.55 / 0.65 / 0.98 / 0.70*atr / retain<=0.55/0.45 / 0.50` 等硬阈值；
   - **缺陷 ②（`1,490` 行单文件强耦合 + 特例补丁）**：把看板 UI 主显优先级竞争（`STAGE_PRIORITY_V4`）与底层识别逻辑揉在一个文件里，且带 `OI701` 等特定日期局部特判，在其上直接叠 `v5/v6` 只会重演大文件打补丁走偏；
   - **缺陷 ③（入场覆盖缺口）**：缺 `(5,10)` 独立起爆槽且局部仍看裸 `SMA`（导致 [`S-0624`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0624.json) 滞后 1 根至 `11-16` 才出 `s3`，[`S-0625`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0625.json) 把 `10-20-35` 归为 `Stage1_ImpulseExpand`）；
   - **缺陷 ④（外围背景与持仓脱离）**：外围大线仅查 `MA120` 缺 `MA60/168/300` 斜率差权重分档，且未与持仓期动态离场绑定。
3. **正确用法（按需拆借思想，鼓励从零写干净独立算子）**：
   - **只借 `4` 个可借鉴零件思想**：① 多均线链上下游校验与平行轨道/二段背离互斥职责分离；② 无退窗 `EMA` 校准 `SMA` 伪影；③ `STATE_A/B/C + D(f,m)` 减速传导与二段背离用于演变/危险离场；④ `t+1` 临界收盘价 `P_keep / P_expand` 反解；
   - 新开子策略可自由设计短小、干净、真正零魔数的独立模块，不强迫挂在 `v4_engine.py` 上升级。

---

## 二、五阶串行解耦流水线（从预备役进到正式回测时严格执行）

```mermaid
flowchart TD
    D0["底盘硬隔离（全程锁死）<br/>1. 数据三切分：Design_2025_2026(唯一迭代返工区) ｜ Val_Pre2025(2016~2024闭卷锁死，每个冻结候选只准测1次并记Val_Look) ｜ Shadow Ledger(>=30~50笔真前向)<br/>2. 全范围不挑食：天勤15标准主连品种(D-81全局剔除沪金沪银) × 全标准周期逐周期分表（2d强制按第2交易日15:00闭合对齐，D-75连续K线棒序）<br/>3. 双成本并报：D-57真实手续费价差 + 严苛扣 2 tick"]

    S1["第 1 阶：样本适配体检、独立原子定形与预备役孵化（D-73 / D-74 / D-77）<br/>停用默认 20 卡 HTML 盲审挑刺；ZPJ 丢好样本→AI 全库适配体检→漏网同构簇新开独立子策略，记入分支 samples_pool.json 并用预备役事后真走势检验"]

    S2["第 2 阶：单颗入场原子独立基准回测（禁混池抢坑）<br/>100万 RMB 账户 / 1R=5,000 RMB(0.5%) / 本策略同品种未保本 K=1<br/>统一挂无48根死时钟的 Wait3R 与 StepBE 两把公用基准离场尺 + U_Gate2 摩擦保护<br/>必报：独立净利/等15%DD年化 + 20种子同门控随机增量 + D-70入场位置三段归因(定工种)"]

    S3["第 3 阶：按(尺度×轨道×周期段)分背景动态离场『两步法』回测（锁死第2阶入场单，告别一刀切）<br/>结合大线背景、浮盈MFE与中观衰竭分流（如5/10/20 T1日内配E3冲高受阻收紧、T2小周期逆河配E4b、PDK极拉警戒；严禁无条件MA3×5早跑砍肥尾）<br/>同级演变主攻 H1(全仓条件移交)，同台配对对照 H2(连续N*) 与 H3(仅限ContFail二次延续失败平半仓)<br/>Step 3A：纯1对1同单配对（目标子集ΔR>0 + 主升Top5%肥尾留存>=95% + 同离场随机ΔΔR）<br/>Step 3B：流式独立账户 K=1 重跑（防槽位释放放进震荡单炸回撤 + 报 R/100 bars）"]

    S4["第 4 阶：积木拼装与跨级别接力回测（一字不改子策略公式，只测组合层）<br/>单原子 → 同级多档并存(如5-10+10-20-35) → 跨级别接力(如120m+2d)<br/>写死4把锁：①同物理时刻跨周期去重锁 ②跨级别FreeBE叠仓+各自独立离场锁 ③全账户未保本总并发Cap+保证金核验 ④D-79沪金沪银强相关共享K=1合并风控锁"]

    S5["第 5 阶：冻结候选闭卷验证（Val_Pre2025 / MT4，每候选仅1次）→ D-77三态分流（锁底座或预备役对照 ｜ 条件挂起池 ｜ 逻辑证伪淘汰）→ 正式影子（>=30~50笔）→ ZPJ授权进实盘"]

    D0 --> S1 --> S2 --> S3 --> S4 --> S5
```

### 各阶段强制执行细则

1. **第 1 阶：样本适配体检、独立原子定形与预备役真走势孵化（`D-59 / D-73 / D-77`）**
   - 取消“每版必出 `20` 张盲审卡凑人工纯度”的默认循环（仅 ZPJ 主动要求看图时按需出图）。ZPJ 随手提交好样本后先全库自动体检：已有策略或已锁底座覆盖则不改旧代码；未覆盖且攒出同构簇后，新开干净独立编码子策略（允许外挂背景开关与 K 线结构），将样本分尺度记入分支累计 `samples_pool.json`，并挂入**预备役日常监控观察轨**以事后真走势盈亏与 `Design_2025_2026` 净 `R` 裁判后冻结进入第 2 阶。

2. **第 2 阶：单颗入场原子独立基准回测（防“小策略抢大策略槽位”）**
   - 每颗原子子策略 × 每个原生周期**独立运行、独立出表**，严禁混在同一个 `K=1` 账户里互相挤单；
   - **固定统一测试台与双口径分工（`D-82`）**：`1,000,000 RMB` 初始资金，`1R = 5,000 RMB (0.5%)`，本原子内单品种未保本并发 `K=1`；**以 `D-57` 真实成本（手续费 + `1t` 滑点）作为主盈利评估口径，`2t` 仅作抗滑点压力参考，不以 `2t` 一刀切否决 `3m/5m` 短周期候选**；统一挂**无 `48` 根死时钟**的 `Wait3R` 与 `StepBE` 两把公用基准离场尺 + `U_Gate2` 摩擦保护；必报 `15%` 等回撤缩仓年化、`R / 100 bars`、峰值保证金、减 `20` 种子同门控随机差值 $\Delta\text{AvgR}$ 以及 `D-70` 入场位置三段归因定工种；**高胜率杠杆狙击轨**额外核算真止损率、最大连续真止损、等回撤允许单笔仓位效率与 15 品种盈利广度（广度 `< 10/15` 且未控同向并发槽位前严禁重仓）。

3. **第 3 阶：按 `(尺度 × 轨道 × 周期段)` 分背景动态离场（反一刀切）与同级演变“两步法”回测**
   - **核心纠正（既告别“全市场慢离场一刀切”，也严禁“无条件快出砍肥尾”）**：[`Run 203`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_203_scurve_traj_river_exit_ag_explore/report.md)、[`Run 205`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_205_scurve_traj_river_exit_val_pre2025_ag/report.md) 与 [`Run 207`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_207_scurve_5_10_20_r4_fast_exit_ag_explore/report.md) 已实证：在 `5m/10m` 非顺大河上无条件用固定止盈或 `MA3<MA5` 快进快出会砍掉趋势肥尾导致巨亏（`-115R ~ -229R`）；真正有效的动态离场必须**按 `(尺度 × 轨道 × 周期段)` 结合浮盈 `MFE`、大线压制与中观衰竭状态（如 `S3_DECAY_OR_TS / PDK`）精准分流**：

| 识别到的行情背景 / 演变场景 | 代表标杆样本与实证结论 | 路由调用的离场策略工种 |
| :--- | :--- | :--- |
| **场景 A · 逆大均线压制小波 / 日内冲高受阻衰竭**<br>（头顶 `MA60/120/168/300` 逆向压制且未传导至下层慢线，或日内 `5m~120m` 脱离成本后出现冲高回落/二波坍塌/极拉危险 K） | [`STR-V2-0012/S-0607`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0607.json)（焦煤 `15m` 多，头顶 `MA60~300` 全空头压制，冲 `+4.82R` 撞大线回吐至 `+1.56R`）；[`Run 203/205`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_205_scurve_traj_river_exit_val_pre2025_ag/report.md) `5/10/20 T1` 日内 `E3_PeakRejectTight`（`Design +18.18R / Top5% 98.7%`，`Val_Pre2025` 日内双尺齐过 `+9.35R / +6.86R`）与 `T2` 小周期逆大河 `E4b_CR_SmallTF_CloseTP`（`Design +45.85R, z=+2.17`） | **调用【条件触发紧缩 / 逆河分流离场轨】**：起步期保原结构止损不无脑早跑（严禁未出衰竭信号就一刀切 `MA3×5` 砍仓）；仅在满足特定轨道×周期条件（如 `5/10/20 T1` 日内 `5m~120m` 冲高受阻收紧 `E3`、`5/10/20 T2` `5m~30m` 逆大河止盈 `E4b`、或触发 `PDK + TS/MA` 二波衰减链）时收紧止损锁盈。 |
| **场景 B · 顺大均线托底主推 / 慢线成弧反转演变成大趋势**<br>（入场时大线全顺排托底，或 `10/20/35 Track2` / `S4_ARC_REVERSAL` 慢线成弧反转后能量向下传导并触发更大级别顺势条件） | [`STR-V2-0012/S-0086`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0086.json)（纯碱 `120m` 多，`MA60>120>168` 全顺排托底）、`S-0339`、`S-0623`；以及 [`Run 205`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_205_scurve_traj_river_exit_val_pre2025_ag/report.md) 宏周期 `240m~2d` 与 `10/20/35 T2` 底部成弧主升段 | **调用【慢线走廊 / 宽跟踪肥尾轨（`StepBE / Wait3R / H1` 全仓移交）】**：原仓保持 `1R` 不重复加仓拉差均价，屏蔽短线微抖动与 `S5_OVERFAST_CLIMAX` 顺势急拉误杀，将离场管理权交给宽阶梯保本/吊灯或慢线走廊，完整吃足 `Top 5%` 大趋势肥尾。 |

   - **回测配对两步法**（锁死第 2 阶同一批入场单）：**主攻 `H1`（全仓分场景动态移交）**，同台对照 `H2`（连续渗透深度 $N^*$）与 **`H3`（仅限 `ContFail` 二次延续失败平半仓，严禁首减速平半仓）**——① **Step 3A（纯 1 对 1 同单配对）**：分场景检验“目标改进子集 $\Delta R > 0$”与“顺大线/升级主升子集 `Top 5%` 肥尾留存率 `>= 95%`”，并算同离场随机净协同 $\Delta\Delta R$；② **Step 3B（流式独立账户 `K=1` 重跑）**：防提前平仓腾出槽位放进震荡单拉爆回撤，并列汇报 `R / 100 bars`（并排查剔除最差/最优 1 单离群值后的稳健性）。

4. **第 4 阶：积木拼装与跨级别接力回测（一字不改子策略内部公式）**
   - 按 `单原子 → 同级别多档协同（5-10 + 10-20-35）→ 跨级别接力（120m + 2d）` 阶梯拼装，必锁死 4 把组合锁：① **同物理时刻跨周期去重只开 `1` 笔 `1R`**；② **跨级别 `FreeBE` 叠仓（前单已含费保本才放行下级新 `1R`）且各自按本级离场轨独立平仓、互不连坐带飞**；③ **全账户未保本总并发封顶（`Cap_FreeBE <= 7~8`）+ 保证金核验**（默认等风险 `1R` 分仓）；④ **强相关板块互斥锁（`D-79`）**：国内沪金（`au`）与沪银（`ag`）合起来共享同一个 `K=1` 槽位，合起来最多只能开一仓，避免贵金属同向单边风险暴露翻倍。

5. **第 5 阶：冻结候选一次性闭卷验证（`Val_Pre2025` / `MT4`）$\to$ `D-77` 三态台账分流 $\to$ 正式影子账本 `30~50` 笔真前向 $\to$ ZPJ 授权进实盘**
   - **闭卷预算纪律**：**每个冻结候选配方**在 `Val_Pre2025`（或已开启的 `MT4` 检验格）上只准闭卷检验 **1 次**（严禁看闭卷结果微调参数再重跑同一候选，如 `Run 201 / MT4-009` `V2.1 Slim` 闭卷不过即整包回退 `V2`），每次拆封必须累加登记 `Val_Look` / `MT4_Look` 并拉起独立 subagent 复验。
   - **三态台账裁决出口（`D-77 §4`）**：① **已锁底座 / 预备役上线**（闭卷或特定周期段双尺稳健过线，如 `Run 196 V2`、`Run 205 E3` 日内轨）；② **条件挂起池**（全局一刀切未过或 `Top5% < 95%`，但局部子集机理成立，如 `Run 202 P3_Chandelier18`，保留待后续配对背景开关）；③ **数学错误 / 负期望淘汰归档**（确认前视漏洞或如 `Run 208` 逆势摸顶全格负期望，写入报告封存淘汰）。

---

## 三、支持后期回头打磨的“版本号返工协议”

1. 在 `Design_2025_2026` 设计段与预备役孵化期内，即便走到第 4 阶，只要对 `2MA / 3MA` 入场或分场景离场有新理解，**随时允许退回第 1 阶或第 3 阶重写**。
2. **返工三铁律**：① 升新版本号（如 `F2_v5 → F2_v6`）绝不原地覆写旧版；② 新版按顺序重过 `1→2→3→4` 关与旧版同表对比；③ **返工打磨期间 `Val_Pre2025`（与 `MT4 C2~C5`）全程锁死不看**，定版后才拆封验证。

---

## 四、系统根治“大小周期来回切”两大亏损死法的硬铁律

| 过往实盘亏损死法 | 为什么传统看盘必亏 | 本总纲强制写死的系统根治铁律 |
| :--- | :--- | :--- |
| **死法 A：大空小多，赌“小转大反转”抄底被埋** | 大周期空头趋势主跌压制时，小周期弹一根浅多头就幻想“从小周期多头演变成大周期多头”，提前重仓抄底被大浪碾压。 | 1. **顺排加速逆大河禁做无弧小波（带慢线成弧反转豁免锁）**：当大均线顺排加速逆压（`CounterRiver`）且本级/中观慢线未出现成弧筑底时，快尺度稳推轨（如 `5/10/20 Track1`）默认休眠或禁追（`Run 155` 砍去 `2,890` 笔 `CounterRiver` 净亏 `-82.4R`；`Run 206` `5/10/20 T1` 在 `R4_CounterCap` 375 笔仅 `+13.51R`）；**唯一豁免**：命中慢线成弧筑底反转结构（如 `10/20/35 Track2_b5` 在 `R4_CounterCap` 赚 `+139.79R` 或中观 `S4_ARC_REVERSAL` `override_counter_river=True`）时允许独立 route 入场；<br>2. **逆大线小周期单分流收紧**：在 `5m~30m` 逆大河或大线未拐头前入场的短波（如 `5/10/20 T2` 配 `E4b_CR_SmallTF_CloseTP`），按分流规则及时锁盈，绝不盲目按顺大河死拿。 |
| **死法 B：大多小逆，凭大周期看涨早进死扛巨亏** | 看见大周期多头排列，小周期明明还在持续阴跌，怕踏空提前进去做多；跌下去后又拿“大周期还是多头”当借口死扛，最后小周期持续逆向把本金磨光。 | 1. **大顺小逆休眠锁**：大周期多头只是 **`Slot A` 背景许可**，绝不是扳机；只要下单级别本身还在逆向结构里，一律视为“大周期处于 Stage 2 回调未结束”，**强制 `0` 仓等待**——必须等下单级别自己走出顺向 Stage 3 拐头确认 K 才允许入场（如果小周期一路逆向跌到底，系统 `0` 次触发、`0` 亏损）；<br>2. **同级生杀铁律**：**哪一级开的仓，止损与离场就死锁在哪一级**（单笔最大止损硬锁 `1R = 0.5%`），严禁盘中切去大周期找借口撤止损扛单，也严禁大周期开的单子切去小周期被微反弹吓平仓。 |

---

## 五、新开子策略对话“防走偏”六条硬铁律（以 `Run 159~163` 为反面教材）

> 教训背景：[`fc724430`](conversation://fc724430-8154-462d-815d-e432641a8ea0) 在单个长对话运行 `1,172+` 步、围绕孤立双 `SMA` 对着盲审错卡连续叠加 `15+` 个局部补丁（`Fix1..4 / FixA..F / FixZ`），导致 `STR-V2-0012` 召回率从 `70.5%` 暴跌至 `20.56% (81/394)`，而第 5 轮盲审仍大面积误报。**今后所有新开子策略研发对话必须无条件遵守以下 6 条铁律：**

1. **铁律 1（必须在耦合均线链中认刻度，严禁孤立双线盲摸）**：用同一套通用动态量化模型调节刻度 `(f, m, s)` 完全可行，但任何刻度必须**同步校验上游前锋线流畅度（`MA3..f`）**，并通过职责边界先互斥剥离 **`ParallelOrbit`（平行轨道）** 与高阶 **`WAVE2_DECAY`（二段背离）**，绝不在脱离上下文的 `2` 条裸 `SMA` 上孤立造状态机。
2. **铁律 2（局部补丁熔断上限 `<= 2` 个，禁止“看卡打地鼠”）**：严禁在单轮研究里针对个别盲审错卡连打 `Fix1..Fix15` 数值补丁。若连加 `2` 个局部补丁后仍有漏/误报，**必须立即停手**，转而排查底层数学结构是否用错（如 `SMA` 退窗伪影 vs 无退窗 `EMA`、上游链条或背景层缺失），禁止再加第 `3` 个补丁。
3. **铁律 3（分尺度累计样本池覆盖 + 真走势盈亏双锚定 · `D-77`）**：不再用默认 `20` 卡 HTML 盲审纯度卡版本升级；每次升版或新开分支，必须同步更新分尺度累计 [`samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘)（全称样本号 `STR-V2-xxxx/S-xxxx`、已有策略适配覆盖率、漏网原因与硬反例）及当轮 `samples_manifest.json`，并用 `Design_2025_2026` 扣费净 `R` 与预备役真走势检验增量，严禁靠砍死召回率只留少数旧样本报高分。
4. **铁律 4（历史样本外围大均线解读准则）**：老样本（如 `STR-V2-0012`）上常同时画出 `MA60 / MA120 / MA168 / MA300`，其本意是**强化背景仓位权重（顺大线重仓/拿肥尾，逆大线轻仓/快收）**；核心买点仍在当下活跃的那 `2~3` 条均线动态演变上。对账时须区分“活跃触发均线”与“背景权重均线”，**严禁以老样本画了多条大均线为由否定 `2MA / 3MA` 动态演化模具**。
5. **铁律 5（短对话单目标切分，最多 `2~3` 轮即结案换新窗）**：每个新开子策略对话只领 **1 个单一可验证小目标**（例如：“只从零写干净 `5-10` 独立入场算子并在近期行情看 1 轮信号”，或“只核对 `STATE_C / D(10,20)` 危险离场在途信号”）；同一分支迭代满 `2~3` 轮立即总结要点归档到 [`shotcut/conversations/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations) 并换新对话，绝不跑数百步超长疲劳对话。
6. **铁律 6（废除死磕人工样本 `j=0` 当根命中，由量化寻优真实触发点 · `D-74`）**：人工画出的样本标记（`STR-V2-*`）仅代表肉眼看到的大致形态区间，存在若干根乃至更宽区间的主观位置偏差（不限于 `1~3` 根），**不把 `j=0` 精确命中当作必须条件，严禁为了把偏离标注点的信号（无论差几根还是更多根）拧到 `0` 去调任何参数或加局部补丁**。第 1 阶对账采用**阶段覆盖 + 与该形态尺度匹配的合理结构区间**验收（不写死固定根数），由客观几何动力学规律与后续真走势分布共同定位比人工肉眼更合适的实际触发位置 `j*`。

---

## 六、回测脚本与模块化工程规范（`quant_lib/` 四层解耦 + 默认并行向量化 + P0 四件套 · `2026-11-25`）

> 所有新模块与回测脚本（`quant_lib/{regimes,entries,exits,strategies,backtests}/`）默认按以下 `6` 条规范实现，确保全市场 `15×9` 回测稳定控制在 `1~2` 分钟内，同时严格满足宪法模块化与 `P0` 真实性审计：

1. **按 `(品种, 周期)` 默认多进程并行（macOS 强制 `spawn` · 严禁 `fork`）**：落地 `.py` 脚本统一使用 `min(8, os.cpu_count() or 4)` 并行池，macOS 下**必须使用 `mp.get_context("spawn").Pool(...)` 或 `concurrent.futures.ProcessPoolExecutor`**（worker 函数置模块顶层、入口包裹 `if __name__ == "__main__":`），**严禁使用 `mp.get_context("fork")` 或 `set_start_method("fork")`**（防 `import numpy` / `subprocess` 后继承未释放锁导致子进程 `0%` CPU 死锁）；P0 AST 审计应拦截 `"fork"` 多进程调用，并用 `pool.imap_unordered` + `python -u` 逐品种实时吐进度（临时并行探测写成 `.tmp/*.py` 用 `spawn` 跑完即删，严禁 `python - <<'PY'` 配 `fork`）。
2. **NumPy 向量化替代逐棒 Python 循环**：均线、真实波幅 `ATR`、滚动标准差、滚动极值与斜率统一基于 `numpy` 与 `sliding_window_view` 一次性矩阵计算，禁止对每根 K 线反复做 Python 列表切片或高频 `polyfit` 拟合。
3. **单次硬盘读取 + 内存数组复用**：每个 `(品种, 周期)` 只加载一次 K 线、只预计算一次基础均线与镜像投影数组，在内存里把该序列的多个策略变体和随机对照一次跑完，避免跨方案重复读盘。
4. **探索轮只扫设计段窗口**：`Design_2025_2026` 探索实验默认设置扫描起点 `min_j = max(0, d0 - 60)`（仅保留必要热身前缀，不扫描闭卷历史区间）；参考标准工程模板：[`Run 206`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_206_scurve_v2_regimes_ma5060_tsoup_ag_explore/run206_regimes_ma5060_tsoup_explore.py)、[`Run 207`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_207_scurve_5_10_20_r4_fast_exit_ag_explore/run207_r4_fast_exit_explore.py)、[`Run 208`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_208_elastic_snapback_meanrev_ag_explore/run208_elastic_snapback_explore.py)。
5. **`quant_lib/` 四层物理隔离与公式文档硬约束**：状态/背景放 `quant_lib/regimes/`、入场放 `quant_lib/entries/`、离场放 `quant_lib/exits/`、薄组装配方放 `quant_lib/strategies/`（严禁在入场模块内硬编码离场，或跨旧 `e08_backtest/runs/` 互相嵌套引用）；**每个编码/策略 ID 必须在模块顶部文档字符串（或同目录 `FORMULA.md`）及 `report.md` 写明完整数学公式、变量定义与大白话含义**。
6. **P0 必过四件套与报告数字脚本核验**：每次落地新模块或跑回测，必须脚本化通过：① **严格因果截断测试**（随机切点截断未来 K 线后历史信号与特征 `0` 差）；② **多空仿射镜像与价格缩放不变性**（`P' = K - P` 与常数倍缩放信号 `0` 差）；③ **`D-75` 连续 K 线棒序 AST 审计**（零日历/周末/节假日/`max_gap` 自然时间切段，仅留 `dt <= 0` 倒序保护）；④ **`core_v1` 单元测试（`17/17 OK`）与报告数字 JSON 自动核验（`report_num_verify=True`）**。
