# 双引擎与多周期联立回测：事后冻结模型探索实验

生成时间：2026-11-02T17:58:35.794681+00:00。覆盖 120/120 数据集，共 813,594 根 K 线。

## 可作出的结论与限制

**实际结果：A 3573笔/PF 1.155，B 620笔/PF 1.274，并集 4117笔/PF 1.178，MTF并集 2853笔/PF 1.161，MTF分工 2438笔/PF 1.165。** 并集扩大了交易数量；本轮MTF过滤没有在总表毛PF上超过B基线或简单并集。该比较没有统计显著性检验，不能将排序解释为未来优势。

往返5bps假设下，五模式PF依次为 1.025 / 1.131 / 1.045 / 1.052 / 1.062；10bps下依次为 0.913 / 1.006 / 0.930 / 0.955 / 0.970。结果对交易成本敏感。60m及以上三组合交易完全相同，不能用含大周期的整体PF证明小周期MTF有效。

本轮完成了五种固定模式的同口径比较。结果属于事后模型与参数的历史探索，不能证明策略有效、独立样本外盈利、真实账户收益或可执行成交。成本表是归一价格收益的假设敏感性。加权指数不可直接成交；中证1000现货指数也不可直接交易。
模型训练于 `2026-11-02T16:24:49.201037+00:00`。所有之前的历史行情均使用这份事后冻结模型，K 模板同样来自当前标注；生产匹配器仅排除同品种覆盖区间重叠，未排除未来创建的其他模板。没有将±5根标签排除等同于时间样本外检验。没有重训、改标签或搜索阈值。

## 固定口径

- A：V5 修正得分 ≥0.85，同时通过 S存在、距离[0,0.8]ATR、回调1~3、同色少于3根、顺势实体≥0.30ATR且实体占比≥0.45。替换V4已标准化的甜区坐标后再施加硬logit惩罚。
- B：只读调用 `run_p_fixed_comparison.compute_fixed_variants` 的真实 `6_adaptive_depth_sync`，保留episode latch。旧6号深分支是原五线转向数量增加≥2并守MA20，并未额外强制MA5与MA10同时转向；不会将文案近似当作新算法。
- 并集：A≥0.85或B，同柱同方向合并；同柱双向冲突整柱跳过。同周期持仓期间信号忽略，不同周期、品种独立模拟。没有共用组合资金约束。
- Combo2：并集加严格同方向跑道。5m/10m→60m，15m/30m→240m；60m及以上不加跑道。最近8根已完成HTF内同向V5最高观察分≥0.80（不附加行动级护栏）并MA20三柱斜率同向，或当前结构trend_count≥3、order≥0.80且收盘在MA20顺向侧。结构采用固定MA10作为S参考，按生产features定义统计更长均线。双向同时成立视为歧义并拦截。未准入或父数据过期的HTF不得作背景。
- Combo3：与Combo2相同，但小周期补充A须≥0.90，大周期A仍≥0.85。
- 时间：保留源绘图 `time`；所有join均使用UTC秒，显式bar_end优先。原生分钟周期以start+duration保守确认，240m可能跨休市延迟，绝不提前套入包含当前时点的HTF。日线以trading_date上海15:00确认。源历史交易时段未独立核验，仍review_required。日线供应商午夜标签不是实际夜盘开盘；本轮日线次柱open采用供应商价格及其名义标签，仅作日线研究，不宣称精确可执行夜盘成交。
- 执行：只在判断时钟之后、bar_open_time≥signal_close_time的后续有效open成交，跳过提前的名义相邻open。等待入场遇到缺口/非法柱则取消该入场，不跨越后补成交；未持仓时之后的新信号仍可在指标重新预热后使用。持仓遇到缺口/非法柱则该品种周期冻结至本段结束，记未决暴露，不假设恢复；其他品种周期独立继续。末端无后续open则pending；不按末bar close强平。开盘离场记录精确open时钟；盘内止损只记录所属bar区间，不虚构具体秒。
- 离场：继承default_plus_ma3x5的-5%硬止损、达到2%后保留50%最高浮盈、MA3反穿MA5下一可执行open。进入柱的止损只用之前完整柱的最高浮盈；当柱更新后收盘触发的回撤在下一open执行。恰好2%时与旧引擎一致，保留1%浮盈；不改成另一种保本解释。
- 主表零手续费/滑点，与前置报告的毛收益口径对应。额外报告往返2/5/10bps假设；没有合约乘数、保证金、资金曲线、汇总复利或组合最大回撤。PF=盈利归一收益之和/亏损归一收益绝对和；无亏损时JSON为null并明确状态，未使用99.9。盈亏比=平均正收益/平均负收益绝对值；零收益不算亏损。

## 15品种八周期总表（毛收益）

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 3573 | 42.1% | 0.061% | 216.59% | 1.15 | 1.54 |
| Baseline_B_e08_Adaptive | 620 | 44.7% | 0.103% | 63.68% | 1.27 | 1.55 |
| Combo_1_Union_Priority | 4117 | 42.4% | 0.069% | 283.47% | 1.18 | 1.55 |
| Combo_2_MTF_Highway_Filter | 2853 | 43.1% | 0.076% | 216.69% | 1.16 | 1.49 |
| Combo_3_MTF_Plus_DoubleEngine | 2438 | 43.4% | 0.083% | 202.30% | 1.16 | 1.49 |

## 棕榈油八周期总表（毛收益）

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 239 | 42.3% | 0.141% | 33.68% | 1.38 | 1.86 |
| Baseline_B_e08_Adaptive | 44 | 45.5% | 0.344% | 15.14% | 1.99 | 2.38 |
| Combo_1_Union_Priority | 278 | 43.2% | 0.182% | 50.57% | 1.50 | 1.95 |
| Combo_2_MTF_Highway_Filter | 206 | 44.2% | 0.192% | 39.45% | 1.43 | 1.79 |
| Combo_3_MTF_Plus_DoubleEngine | 187 | 44.9% | 0.218% | 40.71% | 1.47 | 1.79 |

## 往返成本敏感性（15品种）

### 小周期与大周期分开核对

#### small_5m_30m

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 2175 | 39.1% | -0.007% | -15.12% | 0.97 | 1.45 |
| Baseline_B_e08_Adaptive | 396 | 44.9% | 0.108% | 42.66% | 1.44 | 1.70 |
| Combo_1_Union_Priority | 2520 | 39.9% | 0.014% | 34.79% | 1.05 | 1.52 |
| Combo_2_MTF_Highway_Filter | 1256 | 39.0% | -0.025% | -31.99% | 0.92 | 1.37 |
| Combo_3_MTF_Plus_DoubleEngine | 841 | 37.7% | -0.055% | -46.37% | 0.83 | 1.32 |

#### large_60m_1d

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 1398 | 46.6% | 0.166% | 231.71% | 1.28 | 1.44 |
| Baseline_B_e08_Adaptive | 224 | 44.2% | 0.094% | 21.01% | 1.16 | 1.46 |
| Combo_1_Union_Priority | 1597 | 46.4% | 0.156% | 248.68% | 1.26 | 1.44 |
| Combo_2_MTF_Highway_Filter | 1597 | 46.4% | 0.156% | 248.68% | 1.26 | 1.44 |
| Combo_3_MTF_Plus_DoubleEngine | 1597 | 46.4% | 0.156% | 248.68% | 1.26 | 1.44 |

### 0 bps

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 3573 | 42.1% | 0.061% | 216.59% | 1.15 | 1.54 |
| Baseline_B_e08_Adaptive | 620 | 44.7% | 0.103% | 63.68% | 1.27 | 1.55 |
| Combo_1_Union_Priority | 4117 | 42.4% | 0.069% | 283.47% | 1.18 | 1.55 |
| Combo_2_MTF_Highway_Filter | 2853 | 43.1% | 0.076% | 216.69% | 1.16 | 1.49 |
| Combo_3_MTF_Plus_DoubleEngine | 2438 | 43.4% | 0.083% | 202.30% | 1.16 | 1.49 |

### 2 bps

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 3573 | 41.2% | 0.041% | 145.13% | 1.10 | 1.57 |
| Baseline_B_e08_Adaptive | 620 | 43.4% | 0.083% | 51.28% | 1.21 | 1.58 |
| Combo_1_Union_Priority | 4117 | 41.5% | 0.049% | 201.13% | 1.12 | 1.58 |
| Combo_2_MTF_Highway_Filter | 2853 | 42.3% | 0.056% | 159.63% | 1.12 | 1.52 |
| Combo_3_MTF_Plus_DoubleEngine | 2438 | 42.7% | 0.063% | 153.54% | 1.12 | 1.51 |

### 5 bps

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 3573 | 39.1% | 0.011% | 37.94% | 1.03 | 1.60 |
| Baseline_B_e08_Adaptive | 620 | 41.9% | 0.053% | 32.68% | 1.13 | 1.57 |
| Combo_1_Union_Priority | 4117 | 39.5% | 0.019% | 77.62% | 1.05 | 1.60 |
| Combo_2_MTF_Highway_Filter | 2853 | 40.9% | 0.026% | 74.04% | 1.05 | 1.52 |
| Combo_3_MTF_Plus_DoubleEngine | 2438 | 41.4% | 0.033% | 80.40% | 1.06 | 1.50 |

### 10 bps

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 3573 | 35.6% | -0.039% | -140.71% | 0.91 | 1.65 |
| Baseline_B_e08_Adaptive | 620 | 38.7% | 0.003% | 1.68% | 1.01 | 1.59 |
| Combo_1_Union_Priority | 4117 | 36.0% | -0.031% | -128.23% | 0.93 | 1.65 |
| Combo_2_MTF_Highway_Filter | 2853 | 38.1% | -0.024% | -68.61% | 0.95 | 1.55 |
| Combo_3_MTF_Plus_DoubleEngine | 2438 | 38.9% | -0.017% | -41.50% | 0.97 | 1.52 |

## 按周期（15品种，毛收益）

### 5m

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 594 | 37.5% | 0.005% | 2.78% | 1.03 | 1.62 |
| Baseline_B_e08_Adaptive | 104 | 39.4% | 0.041% | 4.22% | 1.25 | 1.82 |
| Combo_1_Union_Priority | 685 | 37.8% | 0.012% | 7.90% | 1.08 | 1.67 |
| Combo_2_MTF_Highway_Filter | 315 | 36.5% | -0.030% | -9.52% | 0.84 | 1.39 |
| Combo_3_MTF_Plus_DoubleEngine | 214 | 34.1% | -0.074% | -15.91% | 0.68 | 1.27 |

### 10m

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 506 | 39.3% | 0.008% | 4.18% | 1.04 | 1.52 |
| Baseline_B_e08_Adaptive | 105 | 44.8% | 0.027% | 2.86% | 1.08 | 1.29 |
| Combo_1_Union_Priority | 601 | 40.1% | 0.022% | 13.31% | 1.10 | 1.56 |
| Combo_2_MTF_Highway_Filter | 341 | 41.3% | 0.013% | 4.55% | 1.05 | 1.40 |
| Combo_3_MTF_Plus_DoubleEngine | 219 | 37.4% | -0.092% | -20.08% | 0.70 | 1.11 |

### 15m

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 532 | 38.7% | -0.020% | -10.62% | 0.92 | 1.39 |
| Baseline_B_e08_Adaptive | 106 | 44.3% | 0.070% | 7.44% | 1.32 | 1.60 |
| Combo_1_Union_Priority | 621 | 39.6% | -0.003% | -2.07% | 0.99 | 1.43 |
| Combo_2_MTF_Highway_Filter | 280 | 36.8% | -0.050% | -14.00% | 0.84 | 1.37 |
| Combo_3_MTF_Plus_DoubleEngine | 204 | 37.7% | -0.059% | -11.96% | 0.83 | 1.31 |

### 30m

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 543 | 41.1% | -0.021% | -11.46% | 0.95 | 1.35 |
| Baseline_B_e08_Adaptive | 81 | 53.1% | 0.347% | 28.14% | 2.34 | 2.06 |
| Combo_1_Union_Priority | 613 | 42.4% | 0.026% | 15.65% | 1.07 | 1.43 |
| Combo_2_MTF_Highway_Filter | 320 | 40.9% | -0.041% | -13.02% | 0.91 | 1.30 |
| Combo_3_MTF_Plus_DoubleEngine | 204 | 41.7% | 0.008% | 1.58% | 1.02 | 1.41 |

### 60m

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 454 | 45.4% | 0.124% | 56.12% | 1.26 | 1.50 |
| Baseline_B_e08_Adaptive | 82 | 42.7% | -0.050% | -4.11% | 0.90 | 1.21 |
| Combo_1_Union_Priority | 526 | 44.9% | 0.089% | 46.55% | 1.18 | 1.44 |
| Combo_2_MTF_Highway_Filter | 526 | 44.9% | 0.089% | 46.55% | 1.18 | 1.44 |
| Combo_3_MTF_Plus_DoubleEngine | 526 | 44.9% | 0.089% | 46.55% | 1.18 | 1.44 |

### 120m

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 413 | 43.6% | 0.159% | 65.49% | 1.32 | 1.67 |
| Baseline_B_e08_Adaptive | 73 | 45.2% | 0.173% | 12.62% | 1.30 | 1.58 |
| Combo_1_Union_Priority | 479 | 44.3% | 0.174% | 83.47% | 1.34 | 1.67 |
| Combo_2_MTF_Highway_Filter | 479 | 44.3% | 0.174% | 83.47% | 1.34 | 1.67 |
| Combo_3_MTF_Plus_DoubleEngine | 479 | 44.3% | 0.174% | 83.47% | 1.34 | 1.67 |

### 240m

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 366 | 48.1% | 0.154% | 56.32% | 1.22 | 1.31 |
| Baseline_B_e08_Adaptive | 55 | 41.8% | 0.237% | 13.02% | 1.33 | 1.84 |
| Combo_1_Union_Priority | 414 | 47.1% | 0.153% | 63.17% | 1.22 | 1.36 |
| Combo_2_MTF_Highway_Filter | 414 | 47.1% | 0.153% | 63.17% | 1.22 | 1.36 |
| Combo_3_MTF_Plus_DoubleEngine | 414 | 47.1% | 0.153% | 63.17% | 1.22 | 1.36 |

### 1d

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 165 | 54.5% | 0.326% | 53.78% | 1.33 | 1.11 |
| Baseline_B_e08_Adaptive | 14 | 57.1% | -0.037% | -0.51% | 0.95 | 0.72 |
| Combo_1_Union_Priority | 178 | 55.1% | 0.312% | 55.48% | 1.32 | 1.08 |
| Combo_2_MTF_Highway_Filter | 178 | 55.1% | 0.312% | 55.48% | 1.32 | 1.08 |
| Combo_3_MTF_Plus_DoubleEngine | 178 | 55.1% | 0.312% | 55.48% | 1.32 | 1.08 |

## 按品种（八周期，毛收益）

### KQ.i@CFFEX.IM

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 229 | 38.9% | -0.077% | -17.67% | 0.84 | 1.31 |
| Baseline_B_e08_Adaptive | 30 | 43.3% | -0.008% | -0.25% | 0.97 | 1.27 |
| Combo_1_Union_Priority | 255 | 38.8% | -0.087% | -22.06% | 0.82 | 1.28 |
| Combo_2_MTF_Highway_Filter | 177 | 33.9% | -0.191% | -33.88% | 0.66 | 1.28 |
| Combo_3_MTF_Plus_DoubleEngine | 144 | 34.0% | -0.178% | -25.64% | 0.69 | 1.34 |

### KQ.i@CZCE.OI

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 288 | 35.1% | -0.054% | -15.70% | 0.83 | 1.47 |
| Baseline_B_e08_Adaptive | 45 | 44.4% | 0.225% | 10.10% | 1.83 | 2.29 |
| Combo_1_Union_Priority | 326 | 36.2% | -0.016% | -5.24% | 0.95 | 1.62 |
| Combo_2_MTF_Highway_Filter | 212 | 36.3% | -0.025% | -5.40% | 0.94 | 1.59 |
| Combo_3_MTF_Plus_DoubleEngine | 192 | 35.9% | -0.016% | -3.06% | 0.96 | 1.67 |

### KQ.i@CZCE.SA

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 358 | 40.5% | 0.182% | 65.14% | 1.50 | 1.97 |
| Baseline_B_e08_Adaptive | 62 | 35.5% | 0.007% | 0.43% | 1.02 | 1.71 |
| Combo_1_Union_Priority | 415 | 40.0% | 0.163% | 67.67% | 1.44 | 1.95 |
| Combo_2_MTF_Highway_Filter | 293 | 42.7% | 0.258% | 75.55% | 1.62 | 1.95 |
| Combo_3_MTF_Plus_DoubleEngine | 249 | 43.8% | 0.282% | 70.16% | 1.61 | 1.91 |

### KQ.i@CZCE.SH

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 234 | 43.2% | 0.130% | 30.41% | 1.46 | 1.78 |
| Baseline_B_e08_Adaptive | 34 | 41.2% | -0.137% | -4.65% | 0.65 | 0.88 |
| Combo_1_Union_Priority | 263 | 43.3% | 0.101% | 26.53% | 1.35 | 1.63 |
| Combo_2_MTF_Highway_Filter | 173 | 45.1% | 0.122% | 21.16% | 1.36 | 1.52 |
| Combo_3_MTF_Plus_DoubleEngine | 137 | 46.0% | 0.142% | 19.45% | 1.37 | 1.48 |

### KQ.i@DCE.jm

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 254 | 43.3% | -0.067% | -16.99% | 0.91 | 1.19 |
| Baseline_B_e08_Adaptive | 59 | 40.7% | -0.034% | -1.98% | 0.95 | 1.39 |
| Combo_1_Union_Priority | 310 | 43.2% | -0.020% | -6.10% | 0.97 | 1.28 |
| Combo_2_MTF_Highway_Filter | 247 | 44.5% | -0.039% | -9.62% | 0.95 | 1.19 |
| Combo_3_MTF_Plus_DoubleEngine | 224 | 44.2% | -0.064% | -14.25% | 0.93 | 1.17 |

### KQ.i@DCE.lh

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 202 | 48.0% | 0.186% | 37.51% | 1.68 | 1.80 |
| Baseline_B_e08_Adaptive | 41 | 61.0% | 0.354% | 14.50% | 3.17 | 1.90 |
| Combo_1_Union_Priority | 234 | 51.3% | 0.238% | 55.61% | 1.98 | 1.84 |
| Combo_2_MTF_Highway_Filter | 171 | 53.8% | 0.267% | 45.63% | 1.95 | 1.63 |
| Combo_3_MTF_Plus_DoubleEngine | 140 | 52.9% | 0.245% | 34.34% | 1.76 | 1.55 |

### KQ.i@DCE.p

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 239 | 42.3% | 0.141% | 33.68% | 1.38 | 1.86 |
| Baseline_B_e08_Adaptive | 44 | 45.5% | 0.344% | 15.14% | 1.99 | 2.38 |
| Combo_1_Union_Priority | 278 | 43.2% | 0.182% | 50.57% | 1.50 | 1.95 |
| Combo_2_MTF_Highway_Filter | 206 | 44.2% | 0.192% | 39.45% | 1.43 | 1.79 |
| Combo_3_MTF_Plus_DoubleEngine | 187 | 44.9% | 0.218% | 40.71% | 1.47 | 1.79 |

### KQ.i@GFEX.lc

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 175 | 45.7% | 0.055% | 9.64% | 1.09 | 1.29 |
| Baseline_B_e08_Adaptive | 30 | 53.3% | 0.067% | 2.01% | 1.11 | 0.97 |
| Combo_1_Union_Priority | 202 | 47.0% | 0.064% | 12.92% | 1.10 | 1.24 |
| Combo_2_MTF_Highway_Filter | 146 | 47.3% | 0.064% | 9.37% | 1.09 | 1.21 |
| Combo_3_MTF_Plus_DoubleEngine | 127 | 44.1% | -0.019% | -2.37% | 0.98 | 1.24 |

### KQ.i@INE.sc

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 161 | 47.8% | 0.080% | 12.94% | 1.18 | 1.27 |
| Baseline_B_e08_Adaptive | 43 | 39.5% | 0.402% | 17.29% | 3.01 | 4.61 |
| Combo_1_Union_Priority | 203 | 45.8% | 0.149% | 30.17% | 1.37 | 1.60 |
| Combo_2_MTF_Highway_Filter | 144 | 46.5% | 0.173% | 24.94% | 1.37 | 1.56 |
| Combo_3_MTF_Plus_DoubleEngine | 127 | 48.8% | 0.219% | 27.84% | 1.47 | 1.52 |

### KQ.i@SHFE.ao

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 197 | 41.1% | 0.131% | 25.86% | 1.61 | 2.13 |
| Baseline_B_e08_Adaptive | 34 | 38.2% | 0.051% | 1.72% | 1.18 | 1.81 |
| Combo_1_Union_Priority | 227 | 40.1% | 0.110% | 25.01% | 1.48 | 2.05 |
| Combo_2_MTF_Highway_Filter | 143 | 43.4% | 0.142% | 20.36% | 1.51 | 1.94 |
| Combo_3_MTF_Plus_DoubleEngine | 115 | 47.8% | 0.210% | 24.10% | 1.72 | 1.88 |

### KQ.i@SHFE.br

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 178 | 42.1% | 0.095% | 16.98% | 1.24 | 1.71 |
| Baseline_B_e08_Adaptive | 34 | 50.0% | 0.338% | 11.50% | 2.04 | 2.04 |
| Combo_1_Union_Priority | 208 | 42.8% | 0.105% | 21.83% | 1.27 | 1.70 |
| Combo_2_MTF_Highway_Filter | 134 | 44.0% | 0.141% | 18.96% | 1.30 | 1.66 |
| Combo_3_MTF_Plus_DoubleEngine | 117 | 45.3% | 0.141% | 16.46% | 1.29 | 1.56 |

### KQ.i@SHFE.ni

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 226 | 42.5% | 0.046% | 10.45% | 1.12 | 1.51 |
| Baseline_B_e08_Adaptive | 46 | 41.3% | -0.070% | -3.24% | 0.83 | 1.18 |
| Combo_1_Union_Priority | 267 | 42.3% | 0.011% | 2.86% | 1.03 | 1.40 |
| Combo_2_MTF_Highway_Filter | 192 | 43.8% | 0.016% | 2.98% | 1.03 | 1.32 |
| Combo_3_MTF_Plus_DoubleEngine | 168 | 47.0% | 0.052% | 8.73% | 1.10 | 1.23 |

### KQ.i@SHFE.ru

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 247 | 39.7% | -0.025% | -6.23% | 0.93 | 1.39 |
| Baseline_B_e08_Adaptive | 51 | 52.9% | 0.072% | 3.68% | 1.17 | 1.04 |
| Combo_1_Union_Priority | 288 | 41.3% | -0.008% | -2.30% | 0.98 | 1.37 |
| Combo_2_MTF_Highway_Filter | 184 | 41.3% | -0.025% | -4.64% | 0.95 | 1.32 |
| Combo_3_MTF_Plus_DoubleEngine | 149 | 38.9% | -0.043% | -6.42% | 0.92 | 1.43 |

### KQ.i@SHFE.sp

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 299 | 41.1% | 0.095% | 28.33% | 1.39 | 1.89 |
| Baseline_B_e08_Adaptive | 47 | 44.7% | -0.023% | -1.08% | 0.91 | 1.08 |
| Combo_1_Union_Priority | 338 | 41.4% | 0.076% | 25.71% | 1.31 | 1.76 |
| Combo_2_MTF_Highway_Filter | 222 | 41.9% | 0.115% | 25.43% | 1.36 | 1.81 |
| Combo_3_MTF_Plus_DoubleEngine | 195 | 41.5% | 0.129% | 25.19% | 1.37 | 1.88 |

### SSE.000852

| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 286 | 45.1% | 0.008% | 2.23% | 1.02 | 1.24 |
| Baseline_B_e08_Adaptive | 20 | 45.0% | -0.075% | -1.50% | 0.77 | 0.95 |
| Combo_1_Union_Priority | 303 | 44.9% | 0.001% | 0.29% | 1.00 | 1.23 |
| Combo_2_MTF_Highway_Filter | 209 | 42.1% | -0.065% | -13.61% | 0.87 | 1.20 |
| Combo_3_MTF_Plus_DoubleEngine | 167 | 40.1% | -0.078% | -12.95% | 0.85 | 1.27 |

## 未决持仓、pending及数据覆盖

| 模式 | 未平仓/缺口未决 | 末端pending入场 | 缺口/无效取消入场 | 双向冲突柱 |
|---|---:|---:|---:|---:|
| Baseline_A_SweetScorer | 3 | 0 | 0 | 0 |
| Baseline_B_e08_Adaptive | 1 | 0 | 0 | 0 |
| Combo_1_Union_Priority | 3 | 0 | 0 | 0 |
| Combo_2_MTF_Highway_Filter | 2 | 0 | 0 | 0 |
| Combo_3_MTF_Plus_DoubleEngine | 2 | 0 | 0 | 0 |

| 品种 | 周期 | K线数 | 完成状态 |
|---|---|---:|---|
| KQ.i@CFFEX.IM | 5m | 9086 | completed |
| KQ.i@CFFEX.IM | 10m | 7999 | completed |
| KQ.i@CFFEX.IM | 15m | 8362 | completed |
| KQ.i@CFFEX.IM | 30m | 8181 | completed |
| KQ.i@CFFEX.IM | 60m | 5173 | completed |
| KQ.i@CFFEX.IM | 120m | 4138 | completed |
| KQ.i@CFFEX.IM | 240m | 2069 | completed |
| KQ.i@CFFEX.IM | 1d | 1034 | completed |
| KQ.i@CZCE.OI | 5m | 9497 | completed |
| KQ.i@CZCE.OI | 10m | 7999 | completed |
| KQ.i@CZCE.OI | 15m | 8499 | completed |
| KQ.i@CZCE.OI | 30m | 8261 | completed |
| KQ.i@CZCE.OI | 60m | 8153 | completed |
| KQ.i@CZCE.OI | 120m | 8130 | completed |
| KQ.i@CZCE.OI | 240m | 7750 | completed |
| KQ.i@CZCE.OI | 1d | 2627 | completed |
| KQ.i@CZCE.SA | 5m | 9497 | completed |
| KQ.i@CZCE.SA | 10m | 7999 | completed |
| KQ.i@CZCE.SA | 15m | 8499 | completed |
| KQ.i@CZCE.SA | 30m | 8261 | completed |
| KQ.i@CZCE.SA | 60m | 8153 | completed |
| KQ.i@CZCE.SA | 120m | 8130 | completed |
| KQ.i@CZCE.SA | 240m | 4905 | completed |
| KQ.i@CZCE.SA | 1d | 1670 | completed |
| KQ.i@CZCE.SH | 5m | 9314 | completed |
| KQ.i@CZCE.SH | 10m | 7999 | completed |
| KQ.i@CZCE.SH | 15m | 8438 | completed |
| KQ.i@CZCE.SH | 30m | 8229 | completed |
| KQ.i@CZCE.SH | 60m | 5227 | completed |
| KQ.i@CZCE.SH | 120m | 4474 | completed |
| KQ.i@CZCE.SH | 240m | 2237 | completed |
| KQ.i@CZCE.SH | 1d | 752 | completed |
| KQ.i@DCE.jm | 5m | 9497 | completed |
| KQ.i@DCE.jm | 10m | 7999 | completed |
| KQ.i@DCE.jm | 15m | 8499 | completed |
| KQ.i@DCE.jm | 30m | 8261 | completed |
| KQ.i@DCE.jm | 60m | 8153 | completed |
| KQ.i@DCE.jm | 120m | 8130 | completed |
| KQ.i@DCE.jm | 240m | 7750 | completed |
| KQ.i@DCE.jm | 1d | 2627 | completed |
| KQ.i@DCE.lh | 5m | 8927 | completed |
| KQ.i@DCE.lh | 10m | 7999 | completed |
| KQ.i@DCE.lh | 15m | 8309 | completed |
| KQ.i@DCE.lh | 30m | 8165 | completed |
| KQ.i@DCE.lh | 60m | 7028 | completed |
| KQ.i@DCE.lh | 120m | 5622 | completed |
| KQ.i@DCE.lh | 240m | 2811 | completed |
| KQ.i@DCE.lh | 1d | 1405 | completed |
| KQ.i@DCE.p | 5m | 9635 | completed |
| KQ.i@DCE.p | 10m | 7999 | completed |
| KQ.i@DCE.p | 15m | 8545 | completed |
| KQ.i@DCE.p | 30m | 8285 | completed |
| KQ.i@DCE.p | 60m | 8167 | completed |
| KQ.i@DCE.p | 120m | 8142 | completed |
| KQ.i@DCE.p | 240m | 7750 | completed |
| KQ.i@DCE.p | 1d | 2627 | completed |
| KQ.i@GFEX.lc | 5m | 9017 | completed |
| KQ.i@GFEX.lc | 10m | 7999 | completed |
| KQ.i@GFEX.lc | 15m | 8339 | completed |
| KQ.i@GFEX.lc | 30m | 6341 | completed |
| KQ.i@GFEX.lc | 60m | 3963 | completed |
| KQ.i@GFEX.lc | 120m | 3170 | completed |
| KQ.i@GFEX.lc | 240m | 1585 | completed |
| KQ.i@GFEX.lc | 1d | 792 | completed |
| KQ.i@INE.sc | 5m | 10337 | completed |
| KQ.i@INE.sc | 10m | 7998 | completed |
| KQ.i@INE.sc | 15m | 8779 | completed |
| KQ.i@INE.sc | 30m | 8401 | completed |
| KQ.i@INE.sc | 60m | 8233 | completed |
| KQ.i@INE.sc | 120m | 8170 | completed |
| KQ.i@INE.sc | 240m | 8085 | completed |
| KQ.i@INE.sc | 1d | 2085 | completed |
| KQ.i@SHFE.ao | 5m | 9977 | completed |
| KQ.i@SHFE.ao | 10m | 7998 | completed |
| KQ.i@SHFE.ao | 15m | 8659 | completed |
| KQ.i@SHFE.ao | 30m | 8341 | completed |
| KQ.i@SHFE.ao | 60m | 7245 | completed |
| KQ.i@SHFE.ao | 120m | 5637 | completed |
| KQ.i@SHFE.ao | 240m | 3215 | completed |
| KQ.i@SHFE.ao | 1d | 814 | completed |
| KQ.i@SHFE.br | 5m | 9497 | completed |
| KQ.i@SHFE.br | 10m | 7998 | completed |
| KQ.i@SHFE.br | 15m | 8499 | completed |
| KQ.i@SHFE.br | 30m | 8261 | completed |
| KQ.i@SHFE.br | 60m | 5472 | completed |
| KQ.i@SHFE.br | 120m | 4684 | completed |
| KQ.i@SHFE.br | 240m | 2342 | completed |
| KQ.i@SHFE.br | 1d | 787 | completed |
| KQ.i@SHFE.ni | 5m | 9977 | completed |
| KQ.i@SHFE.ni | 10m | 7998 | completed |
| KQ.i@SHFE.ni | 15m | 8659 | completed |
| KQ.i@SHFE.ni | 30m | 8341 | completed |
| KQ.i@SHFE.ni | 60m | 8193 | completed |
| KQ.i@SHFE.ni | 120m | 8150 | completed |
| KQ.i@SHFE.ni | 240m | 8085 | completed |
| KQ.i@SHFE.ni | 1d | 2627 | completed |
| KQ.i@SHFE.ru | 5m | 9497 | completed |
| KQ.i@SHFE.ru | 10m | 7998 | completed |
| KQ.i@SHFE.ru | 15m | 8499 | completed |
| KQ.i@SHFE.ru | 30m | 8261 | completed |
| KQ.i@SHFE.ru | 60m | 8153 | completed |
| KQ.i@SHFE.ru | 120m | 8130 | completed |
| KQ.i@SHFE.ru | 240m | 7750 | completed |
| KQ.i@SHFE.ru | 1d | 2627 | completed |
| KQ.i@SHFE.sp | 5m | 9497 | completed |
| KQ.i@SHFE.sp | 10m | 7998 | completed |
| KQ.i@SHFE.sp | 15m | 8499 | completed |
| KQ.i@SHFE.sp | 30m | 8261 | completed |
| KQ.i@SHFE.sp | 60m | 8153 | completed |
| KQ.i@SHFE.sp | 120m | 8130 | completed |
| KQ.i@SHFE.sp | 240m | 5648 | completed |
| KQ.i@SHFE.sp | 1d | 1920 | completed |
| SSE.000852 | 5m | 8990 | completed |
| SSE.000852 | 10m | 7998 | completed |
| SSE.000852 | 15m | 8330 | completed |
| SSE.000852 | 30m | 8165 | completed |
| SSE.000852 | 60m | 5528 | completed |
| SSE.000852 | 120m | 4422 | completed |
| SSE.000852 | 240m | 2211 | completed |
| SSE.000852 | 1d | 1105 | completed |

完整逐笔交易、HTF时间与来源、120数据集版本/路径、模型身份和错误明细见 `dual_engine_mtf_results.json`。

复现：`OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -B e08_backtest/run_dual_engine_mtf_backtest.py --workers 2`。

后续须冻结模型及模板，再从其可用时间之后收集前向样本；审核原始历史时段，并用可交易合约、真实费用及滑点重做验证。

## 真实同柱双引擎共振与输出核对

共检测到 **25** 个同柱同方向双引擎行动事件（未加MTF及持仓抑制）。该数不能与双引擎已成交笔数混同。

| 周期 | 双引擎行动事件 |
|---|---:|
| 5m | 6 |
| 10m | 3 |
| 15m | 3 |
| 30m | 3 |
| 60m | 3 |
| 120m | 1 |
| 240m | 5 |
| 1d | 1 |

| 品种 | 双引擎行动事件 |
|---|---:|
| KQ.i@CFFEX.IM | 0 |
| KQ.i@CZCE.OI | 2 |
| KQ.i@CZCE.SA | 1 |
| KQ.i@CZCE.SH | 0 |
| KQ.i@DCE.jm | 1 |
| KQ.i@DCE.lh | 2 |
| KQ.i@DCE.p | 2 |
| KQ.i@GFEX.lc | 0 |
| KQ.i@INE.sc | 0 |
| KQ.i@SHFE.ao | 2 |
| KQ.i@SHFE.br | 2 |
| KQ.i@SHFE.ni | 2 |
| KQ.i@SHFE.ru | 6 |
| KQ.i@SHFE.sp | 3 |
| SSE.000852 | 2 |

并集模式已成交记录中最近的真实共振示例：`KQ.i@SHFE.ni` `5m`，源柱 `2026-10-14T13:40:00+08:00`，方向 `long`。已用该数据集到当柱为止的完整前缀重新核对，A与B均真，V5分 `0.874932`。它是已成交记录中最近的一例；未声称为所有未成交信号中最近。

独立输出核对通过：120个唯一数据集、五模式共13601条平仓记录、其中2097条小周期MTF平仓记录；逐笔入场不早于判定时钟、HTF关闭不晚于小周期判定、方向、收益公式、汇总及成本敏感性一致。盘内止损没有虚构精确秒。
