# `self_learner v6.1`（起跑验真 + 动态工况路由 + 波段接力）施工必要性与第一性原理反例审查纪要

> **审查日期**：2026-12-08｜**审查基准**：刚更新落盘的 [`v6.0.3 蒸馏纪要`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-08_v603_hardened_atlas_and_11fsm_distillation.md)、[`sample_atlas_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/sample_atlas_report.md)、[`distilled_presets_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/distilled_c0_microvalley_fsm/distilled_presets_v1.py)、[`v5.9.3 终局纪要`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-08_v593_phase2_last_call_verdict.md) 与项目宪法 [`AGENTS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/AGENTS.md) / [`KNOWN_FACTS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/KNOWN_FACTS.md)
> **审查裁决（防遗忘锚点）**：**【否决整包立项 / ABANDON FULL v6.1 BUILD】**。按该规约新建 `phase3_relay/` 8 模块 + 树模型 + 可扩展工况注册表**对当前项目研究没有必要，且有极高过拟合与自毁肥尾风险**。仅保留其中 **2 项极简确定性动作**（① 跨周期同源物理波段簇去重工具并入组合层；② 在现成 `C0` `60m/120m` 上做零树模型的「未脱离成本区死鱼单固定棒数生存表」与「现成 `E2` 轨道接力单变量对照」）。

---

## 一、核心裁决依据：刚更新的 `v6.0.3` 实测数据已推翻 `v6.1` 的第一立项前提

`v6.1` 规约立项的头号理由是：“宽吊灯死拿的 95% 缩尾净收益为负（引用 `v5.9.3` `-38.8R`），因此必须把 `75%~80%` 的常规顺势单（工况 II）改成 `2.0R ~ 2.4R` 全平见好就收、零留底仓，靠回调接力补主升浪。”

**核对刚跑完的 `v6.0.3`（十五标准品种去金银 + 次棒开盘真实主力合约 + 尾随止损收盘夹紧，[`three_quadrants_summary.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/three_quadrants_summary.json)）后，真实数据直接推翻该前提**：

| `v6.0.3` 真实合约切片（`<= 2024-12-31` 次棒开盘） | 离场方式 | 非重叠笔数 | 1跳 / 2跳单笔净R | 2跳总净R | **95% 缩尾 2跳净R** | 盈利品种数 | 去前二品种 2跳净R | 实证结论 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **国内十五品种 · `C0` 全周期混算（含 `15m/30m`）** | `3p` 宽吊灯 | 1,508 | `+0.1362` / `+0.1176` | `+177.37R` | **`-93.18R`** | `11 / 15` | `+91.41R` | 缩尾为负完全是 `15m/30m` 亏损单拖累所致 |
| **国内十五品种 · `C0` 仅 `60m + 120m` 中大周期** | **`3p` 宽吊灯** | **552** | **`+0.3252` / `+0.3134`** | **`+173.02R`** | **`+73.03R`（正！）** | **`10 / 14`** | **`+106.77R`** | **剔除 `15m/30m` 后贡献全周期 97.5% 利润，且 95% 缩尾天然为正** |
| **国内十五品种 · `C0` 仅 `60m + 120m` 中大周期** | `2R` 固定框 | 854 | `+0.1338` / `+0.1214` | `+103.70R` | `+99.80R` | `12 / 15` | `+54.85R` | 把宽吊灯全改成 `2R` 落袋，总利润直接缩水 **`-40.1%`（少赚 `69.3R`）**，去前二品种腰斩 |
| **外盘 MT4（黄金+原油） · `C0`** | `2R` / `3p` / 阶梯锁利 | 443 / 294 / 571 | 2跳 `+0.0257` / `+0.0759` / `+0.1748` | `+11.4R` / `+22.3R` / `+99.8R` | `+9.6R` / `-20.1R` / **`+39.6R`** | `1/2` / `2/2` / `2/2` | — | 外盘支持 `0.01` 手连续分拆，`50% 锁利 + 50% 宽吊灯` 原生兼得，无需复杂三档路由 |
| **国内低摩擦六品种 · `5m/10m` 微谷 `WB_SHORT_02`** | 阶梯锁利 vs `3p` 宽吊灯 | 105 | 2跳 **`+0.3079`** vs `-0.2284` | `+32.3R` | **`+17.14R`** | — | `+6.7R` | 短周期微谷本身已由 [`Preset B`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/distilled_c0_microvalley_fsm/distilled_presets_v1.py) 硬绑定阶梯锁利，严禁混入波段宽吊灯池 |

**关键事实**：
1. 在 `60m + 120m` 真正有跨市场优势的 `C0` 蓄势顺排区，`3p` 宽吊灯的总收益（`+173.02R`）与 95% 缩尾收益（`+73.03R`）**已经双双为正**！
2. `v6.1` 第八节盲跑命令仍把国内 `15m, 30m`（十五品种全池 `15m` 三种离场全负：`-0.0449R / -0.0311R / -0.0494R`）与 MT4 `30m`（三种离场全负：`-0.1079R / -0.0457R / -0.0443R`）混进同一训练池，再靠把 `80%` 顺势单砍成 `2.0R~2.4R` 固定止盈去凑缩尾正收益，属于**“保留亏损毒周期、反砍中大周期主力肥尾”的倒果为因**（直接撞上 `KF-14 / KF-15`）。

---

## 二、逐项代码级与方法论漏洞清单（6 大硬伤与反例）

### 漏洞 1：前置输入基线停留在旧 `v6.0.2`，存在已证伪探针引用与跨期质心污染漏孔
1. **探针已全军覆没**：`v6.1` 开头与第 3、5 节要求吸纳 `formula_gap_verdict.json` 中三门全过的跨周期/500棒特征（点名 `P1: lookback500_neckline_pos` 与 `P3: sub_tf_micro_stop_compression`，扩至 `<= 24` 维）。实查 [`formula_gap_verdict.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/formula_gap_verdict.json#L7)：**`admitted_probes_for_v61 = []`（`0` 个探针过门，18 维特征已彻底冻结）**。
2. **质心偷看漏孔**：`v6.1` 直接读取 `three_quadrants_summary.json` 筛真金簇，未强制绑定 `v6.0.3` 新建的纯 `<= 2024` 原型库 [`centroids_2016_2024_pure.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json)。旧图谱质心由 `98.1%` 的 `2025–2026` 人工样本聚类生成，若带入 `v6.1` 再去申领第 2 发 `OOT_2025` 弹匣，将构成隐性跨期样本选择泄漏。
3. **品种池违宪**：`v6.1` 默认扫 `tq-pro-archive` 全池（含沪金沪银），未按宪法 `D-81` 与 `v6.0.3` 锁定国内 **15 标准品种（去金银）**。

### 漏洞 2：`scratch_timing_learner.py` 的反事实标签存在「双重惩罚真肥尾」数学偏差，且撞上 `KF-16` 强反例
1. **数学诱导乱砍慢热大单**：规约 4.2 节定义主动离场净优势 `Adv_scratch = [R_scratch_now - R_hold_winz] + 0.05 * (B_hold / 100)`：
   - 一方面用 **95% 缩尾后的 `R_hold_winz`** 计算继续持有的收益（人为削平了大趋势单 `+6R ~ +15R` 的真实右尾赔率）；
   - 另一方面对继续持有的棒数 `B_hold` 额外扣减时间惩罚，甚至在 `γ = 0.5` 口径下虚增“平仓后未来还能重进赚回来”的乐观期权。
   - **必然后果**：许多真正的大级别破茧趋势在入场后前 `2~4` 根 K 线常有缩量横盘或微跌回踩确认。在“右尾利润被削平 + 持仓时间被扣分”的标签诱导下，梯度树必然学会把慢启动的长牛单在成本区提前平推洗掉！
2. **历史实测反例（`KF-16` / [`Run 278`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-12-02_278_x0_m1r_ma5_stall_exit_ablation_ag_explore/report.md)）**：早段（`< 2.0R`）一旦加收破 `MA5` 平仓或收紧止损，`6/6` 变体全败（直接平仓少赚 **`-319.03R`**，仅收紧至 `-0.25R` 也少赚 **`-135.29R`**），因为每救回 1 笔假启动只省 `~0.6R`（扣除次棒开盘双边 `2t` 摩擦后更薄），每误洗 1 笔真肥尾直接损失 `+6R ~ +15R`。

### 漏洞 3：工况 I（逆大河 / 墙前 `2.5 ATR` 快打）正面违背 `KF-10` 与 `v6.0.3` 黑洞簇实证，且违反宪法铁律 5
1. **实测必亏区**：工况 I 专门在 `htf2_trend_align <= 0`（逆大河）或前方空间墙 `< 2.5 ATR` 时入场打 `1.2R ~ 1.8R` 短平快。这恰好对应 `v6.0.3` 刚踢进禁区的 **`C3` 簇**（前方大均线墙距离 `-0.59`、逆大河 `-0.46`）：十五标准品种真实合约次棒开盘亏 **`-0.1028R/笔`（去前二品种净亏 `-240.0R`，仅 `2/15` 品种为正，外盘 MT4 `-0.1490R / -0.0145R` 双负）**，以及 `WB_BLACKHOLE_GUARD`（累计失血 `-75.6R`）。在负期望泥潭里改窄止盈并不能变出正期望（`KF-10` 逆势短打全负已反复验证）。
2. **违背宪法铁律 5（禁混账）与铁律 4（参数上限）**：把逆势墙前短打、顺势波段、顶级压缩起爆乃至未来超卖反抽（工况 VI）混入同一套入场打分与可扩展 6 档 `REGIME_REGISTRY`，叠加每档分位阈值、双观察点 `(k1*, k2*)`、止盈系数与接力参数，系统隐性自由参数膨胀至 **25 个以上**，完全背离宪法“单模块 `<= 5` 参数、抓两类行情拆独立子策略”的极简白盒铁律。

### 漏洞 4：「全平见好就收 + 等回踩升维接力」在单边逼空/急跌肥尾行情中存在踏空与宽止损反噬风险
1. **逼空不给标准回踩**：期货市场利润最丰厚的主升段往往沿快线单边连续推升（快中线乖离持续 `> 1.2 ATR`），在 `+2.0R` 全平落袋后，`RELAY_WATCH` 要求价格回撤使 `(收盘 - 升维中线)/ATR <= 1.2` 才准重进，结果就是**眼睁睁踏空整段最肥的 `+5R ~ +12R` 主升浪**。
2. **接力止损放大效应**：即便行情在中途给出 `(10,20,35)` 或 `(20,35,50)` 升维回踩，趋势中段的波动率 `ATR14` 往往已较启动前窄带压缩期放大 `1.5 ~ 2.5` 倍。第一段窄止损赚的 `+2.0R` 落袋后，第二、三段用放大后的波动率重新定 `1R` 开满仓，一旦接在趋势第 3 段末端假突破（鱼尾），一笔 `-1.0R` 止损加上双倍换手摩擦就会吞掉前段大半真金白银。

### 漏洞 5：国内期货 1 手整手约束在 `v6.1` 中并未真正解决
- 国内 `60m/120m` 诸多品种单手 `1R` 风险已达数千元，常规账户单笔只能开 `1` 手，物理上无法执行工况 III 的 `50% + 50%` 拆仓。
- `v6.1` 为此设计的 `1-Lot Conservative Mode` 把工况 III 也强行改成 `+2.8R` 全平止盈，等于让 1 手账户彻底丧失一切长趋势持仓；而 [`v5.9.3`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-08_v593_phase2_last_call_verdict.md) 已在 `781/781` 真实主力合约上证明：单手固定宽止盈框 `G1_wide_fixed` 不仅总收益输 `3p` 宽吊灯（`+64.6R vs +74.5R`），95% 缩尾更是跌至 **`-47.5R`**。
- 正确解法早已在 [`自学习架构审阅`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-08_self_learner_first_principles_architecture_review.md#L87-L91) 与 [`KF-20`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/KNOWN_FACTS.md#L29) 中锁定：**国内 1 手不可拆时，用「账户级双工种独立组合」（1 手中大周期 `Preset A` 宽吊灯肥尾席 + 1 手低摩擦短周期 `Preset B` 阶梯锁利高胜率席）在组合层自然合成稳健曲线**，而不是在同一笔单子上硬切 `2.4R` 止盈。

### 漏洞 6：与刚完成的 `quant_lib/regimes/` 标准十一大状态机收编路线严重重工分裂
- 项目刚在 `v6.0.3` 把 45 条老影子/预备役策略收敛对账进 [`CANONICAL_10_CATALOG.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/CANONICAL_10_CATALOG.md)，写好并通过 `41/41` 单测收编了纯白盒 [`distilled_presets_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/distilled_c0_microvalley_fsm/distilled_presets_v1.py)（`Preset A` 中大周期 `C0`、`Preset B` 短周期微谷、`Guard G` 箱体/外层退窗护栏），且标准库已有现成 `E2` 顺轨重进模块 [`orbit2035_lead_reentry_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/midtrend_orbit_scurve/orbit2035_lead_reentry_v1.py)。
- 此时再去 `self_learner/phase3_relay/` 另写一套 8 文件黑盒/灰盒元学习器 + 新状态机 + 新回测引擎，会直接制造**第二套平行策略栈**，大幅增加维护负担与防遗忘成本。

---

## 三、`v6.1` 各模块去留拆解裁定表（保留 15% 真金思想，砍掉 85% 冗余工程）

| `v6.1` 拟建模块 | 必要性裁定 | 处置决定与替代路径 |
| :--- | :---: | :--- |
| `scale_isomorphic_dedup.py`（跨周期同源物理波段簇归并去重） | **有必要（唯一核心工程刚需）** | **【提取收编】** `Run 281` 已查实老影子 `97.6%` 6 小时内同向叠仓。无需建 `v6.1` 大包，只需提取 `~80` 行纯确定性「同品种同向等效时间尺度 `WaveCluster` 去重与风险封顶 `<=1.0u` 函数」并入组合风控与独立事件统计层（对应 `NOW.md` Phase 0 Step 3/5）。 |
| `scratch_timing_learner.py`（入场后 `k=1..8` 起跑验真主动离场学习器） | **禁上树模型；仅值得做 1 次纯统计表** | **【降级为 100 行零参数诊断脚本】** 不建梯度树、不用缩尾扣时偏置标签。仅在 `<=2024` `Preset A (C0 60m/120m)` 真实合约上列一张二维表：核查「入场后连续 `k=2..5` 棒从未摸过 `+0.5R` 且收盘水下」的死鱼单，对比直接次棒平仓 vs 等 `-1R` 的**不缩尾真实净期望与大单误杀率**。有显著正增量才留 1 条白盒规则，否则直接证伪结案。 |
| `regime_exit_router.py`（三档工况路由 + `REGIME_REGISTRY` + 新写接力器） | **无必要（否决）** | **【直接砍掉】** 工况 I 逆大河必亏已由 `C3` 证伪；中大周期与短周期分工已由现成白盒 `Preset A` + `Preset B` + `Guard G` 清晰解耦。若想测“止盈后回踩接力能否胜过一直拿宽吊灯”，直接拿现成 `Preset A` 配现成 `E2 (orbit2035_lead_reentry_v1)` 跑 1 次单变量 A/B 对照即可。 |
| `entry_meta_learner.py` + `compound_objective.py` + `portfolio_sim_v61.py` | **无必要（否决）** | **【直接砍掉】** `v6.0.3` 已证明 18 维入场 `AUC` 天花板仅 `0.55` 且已蒸馏为白盒 `Preset A/B`；组合风控直接复用已通过 `79/79` 单测的 `v5.9.3` `G1+` 底座。 |

---

## 四、建议下一步行动顺序（不绕弯路、零弹匣消耗）

1. **首选主线（推进 `NOW.md` 既定收口，不节外生枝）**：
   - 先对 [`45轨逐席封存与收编签字方案`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-08_45tracks_archival_and_11fsm_absorption_plan.md) 与 [`白盒参数与五态解剖`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-08_whitebox_fsm_params_and_substates_deepdive.md) 拍板：切入天勤专业源 `protianqin`、把同质叠仓的 45 轨精简为 `<= 6` 个正交席位（挂载 `Preset A` 中大周期波段席 + `Preset B` 低摩擦短周期微谷席），并推进 MT4 外盘 `C0` `0.01` 手分批止盈（`50% 2R + 50% 3p 宽吊灯`）方案。
2. **若你仍想验证“入场后死鱼单早平”与“波段接力”这两个直觉假说（极简两步信息测试，`<= 2024` 零弹匣）**：
   - 只写 **1 个只读对照诊断脚本**，固定在 `2016–2024` 国内十五标准品种 `60m/120m` `C0`（及 MT4 `60m/240m` `C0`）次棒开盘真实合约上，做干净的单变量三选一对决：
     - 对照基线：`C0` + `3p` 宽吊灯（1 手） / `50% 2R + 50% 宽吊灯`（2 手或 MT4）；
     - 假说 A（死鱼早平）：仅当入场 `k` 棒（`k=2,3,4`）最高未触及 `+0.5R` 且收盘低于开仓价时次棒平推，看**不缩尾总净 R、95% 缩尾净 R、大单误杀率**是否同时改善；
     - 假说 B（落袋接力）：`+2.0R` 全平后调用现成 `E2` 顺轨回踩重进，看扣双倍真实摩擦后能否跑赢基线宽吊灯。
   - **先看单变量真凭实据：赢了基线再谈写模块，输了基线 10 分钟直接画叉淘汰，绝不先搭 8 文件庞大工程。**

---

## 五、已按 ZPJ 拍板落地施工记录（2026-12-08）

按 ZPJ 拍板指令（**“仅把‘跨周期同源物理波段去重锁’抽成约八十行纯确定性工具并入组合风控”**，否决 `v6.1` 其余 7 模块冗余工程），已完成施工并通过回归核验：

### 5.1 新增与接入文件清单（含 SHA256 指纹）
1. **核心去重锁工具（纯确定性、零钟点 `D-75`、零机器学习）**：[`quant_lib/self_learner/scale_isomorphic_dedup.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/scale_isomorphic_dedup.py)
   - `SHA256 = 69ee449113475d6b4530cbe1d4f48abcc1cece5b24365fd606d3d687e7ddc769`
   - 核心规则：
     - **同构条件**：同品种 `underlying_symbol`、同方向 `direction`，物理慢线时间跨度比 `0.5 <= (TF_1 * s_1) / (TF_2 * s_2) <= 2.0` 且收盘触发时间差 `|t_close_1 - t_close_2| <= 2 * max(TF_1, TF_2)`。
     - **严格单向因果与锚点防漂移（Zero Look-Ahead & Zero Chaining Drift）**：按 `decision_close_ts` 单向扫描，每个新波段簇将其诞生时的优选代表单锁定为几何/时间锚点 `(anchor_close_ts, anchor_tf_min, anchor_slow_p)`，彻底阻断 `15m -> 30m -> 60m -> 120m -> 240m` 跨级无限链式桥接与跨日漂移；对任意未来时刻信号增删篡改，历史判定逐比特零变动。
     - **同刻微观紧止损优选与置换不变性**：同收盘时刻多周期同构并发时，先过滤低于安全底线（默认 `initial_stop_ticks >= 10.0` 跳）的过窄噪音止损，再优先选更小周期 / 更紧止损切入，对输入列表任意打乱（Permutation）结果 100% 恒等。
2. **组合风控与交易模拟结构无缝接入（100% 向后兼容 `v5.9.3` 历史单周期回测）**：
   - [`quant_lib/self_learner/exit_learner.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/exit_learner.py)（`SHA256 = 5318489d64711ebccbc2d8f611fd0472a6b2c37ffcb4f9a61c4045aab5df3109`）：`Phase2TradeSimulation` 新增带默认值的可选元数据 `timeframe: str = ""`、`ma_fms: tuple[int, int, int] = (10, 20, 35)`、`initial_stop_ticks: float | None = None`。
   - [`quant_lib/self_learner/portfolio_sim.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/portfolio_sim.py)（`SHA256 = 57d206fd0fc1a7c18bcfa0e39685342b772d3c803f38ade5ba7d3f753f436007`）：
     - `PortfolioRiskConfig` 默认启用 `enable_scale_isomorphic_dedup = True` 与 `max_wave_cluster_risk_units = 1.0`（`UNCONSTRAINED_G0_RISK_CONFIG` 设 `False` 作无风控对照，但照常统计独立 `n_independent_wave_clusters` 防统计自由度虚增）；
     - 拦截同刻次优尺度单与**小周期先行止损离场后的大周期滞后同波段复读单**（记入 `blocked_breakdown["scale_isomorphic_wave_dedup"]`），并硬断言 `peak_same_symbol_concurrent_units <= 1.0u` 与 `max_wave_cluster_deployed_units <= 1.0u`。
3. **对抗单测与全套回归结果**：
   - [`quant_lib/self_learner/tests/test_self_learner.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/tests/test_self_learner.py) 新增 `test_63_scale_isomorphic_wave_dedup_causal_lock_and_portfolio_cap`：覆盖同刻 `15m(6跳窄损)/30m(14跳)/60m(26跳)` 归并优选、小周期先止损后大周期滞后防双倍亏损、零未来偷看、随机打乱置换不变性及多空镜像对称。
   - 回归验证：`test_50..test_63` 组合与二期回归 `14/14 OK`（`25.64s`）｜`phase3_atlas` `18/18 OK`（`20.47s`）｜`distilled_presets_v1` `6/6` 测试组（41 项子断言）`OK`（`2.16s`）｜`e08_backtest/core_v1` `17/17 OK`｜金库弹匣消耗 `0`。

