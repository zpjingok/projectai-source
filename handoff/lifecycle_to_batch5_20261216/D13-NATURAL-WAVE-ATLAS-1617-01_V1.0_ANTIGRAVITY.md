# LC5-EVO-D1.3｜D13-NATURAL-WAVE-ATLAS-1617-01 V1.0

## 自然行情多尺度分解、连续形态画像与无人工看图验收

**收件人：Antigravity**

**签发人：ZPJ**

**下发即生效**

---

## §0 最高研究原则

本次研究只解决一个问题。

> 在不依赖人工形态、不依赖均线、不依赖交易规则的前提下，机器能否从真实历史价格中识别出各种不同尺度、不同推进方式、不同回撤结构、不同持续时间的自然行情？

本卡先建立自然行情图谱 `NATURAL_WAVE_ATLAS`。

后续将使用这套图谱研究：

- 大行情发生之前有什么共同特征。
- 大行情发展过程中有哪些动态规律。
- 哪些相似行情最终失败。
- 均线 S、轨道、扇面、主动推动、窗口滚出分别发挥什么作用。
- 哪些结构具有提前识别能力。

以上后续研究均不属于本次施工范围。

**本卡严禁直接寻找交易信号，严禁根据盈利能力调整波段定义。**

---

## §1 工单身份与授权边界

```text
WORK_ORDER          D13-NATURAL-WAVE-ATLAS-1617-01
VERSION             V1.0
MODE                DESCRIPTIVE_DISCOVERY
WORK_DIRECTORY      work/evo_d13_natural_wave_atlas_1617_v1/

PARENT_COMMIT       启动时核验并冻结当前 HEAD
BASELINE_REQUIRED   1e6bb6c5 必须为当前 HEAD 或其祖先

DATA_DOMAIN         STRICT_2016_2017_ONLY
TIMEFRAMES          5m / 15m / 30m / 60m
INPUT               OHLC_ONLY
DIRECTION           LONG_SHORT_MIRRORED

POSTHOC_GEOMETRY    AUTHORIZED_2016_2017_ONLY
PREDICTIVE_SEARCH   NOT_AUTHORIZED
NEW_OUTER_TICKETS   0
GPU_HOURS           0
MANUAL_CHART_REVIEW 0
```

### 1.1 允许读取

- 上一张 `D13-L-COMBO-MOVIE-SCAN-1617-01` 已获准的同一数据域。
- 2016–2017 年真实单合约 OHLC。
- 对应合约段、棒序、有效性掩码。
- 获准同合约因果预热信息。
- 冻结的价格波动尺度计算接口。
- 上一张卡的纯价格趋势尺子源码，作为历史对照。

允许在上述封闭域内使用完整的价格过程，构造事后自然波段、极值、回撤及完整路径描述标签。

所有事后确认依据必须满足：

```text
close_ts < 1514764800
confirmation_ts < 1514764800
```

### 1.2 明确禁止

- 读取 2018–2019。
- 读取 2020–2026。
- 读取五个 transfer symbols。
- 新增外折科学票。
- 使用均线、S、扇面或状态机定义趋势。
- 使用成交量、持仓量、订单流。
- GPU 训练。
- 策略组合搜索。
- 盈亏最大化。
- 入场、出场、持仓、账户回测。
- 根据结果调整识别参数。
- 要求 ZPJ 打开图表进行人工验收。
- 上传私有行情和波段明细。

本卡属于事后形态研究，必须如实登记开发域未来价格暴露，不得标记为 `REAL_Y=0`。

不得借描述性研究绕过正式发现预算。任何额外预测关系、候选筛选或未来收益评价均须另行授权并计入适用账本。

---

# §2 自然行情的数学定义

## 2.1 不再使用固定未来 H 棒作为唯一波段边界

撤销以下定义作为本卡的自然行情主定义：

```text
未来64棒
MFE >= 3.5 ATR
NET64 >= 2.5 ATR
MAE <= 2.2 ATR
```

旧定义保留为对照，禁止修改历史结果。

原因是固定窗口同时绑定了起点、终点和允许的逆向偏移，无法完整反映各种不同速度的自然走势。

## 2.2 自然波段示意

```text
价格
 │
 │                                  D
 │                                 / \
 │                    B           /   \
 │                   / \         /     E
 │                  /   \       /
 │                 /     \     /
 │                /       C───
 │               /
 │              A
 │
 └────────────────────────────────────── 时间
```

对上述行情必须允许机器同时识别：

```text
微观推进波      A → B
微观回调波      B → C
微观推进波      C → D
宏观趋势波      A → D
后续反向波      D → E（满足确认条件后）
```

其中：

- A 是宏观上涨波起点。
- B 是内部局部高点。
- C 是内部回调低点。
- D 是宏观上涨波终点。
- E 用于确认 D 是否已经形成足够的反向运动。

不得因为 B→C 存在回调，就自动丢失 A→D。

同样不得因为宏观 A→D 上涨，就丢失内部 B→C 的真实反向运动。

---

# §3 主算法 W1：多尺度方向变化法

采用 **Directional Change（方向变化法）** 构造自然价格波段。

## 3.1 波动尺度

使用同一周期、同一合约的因果 `ATR60_raw`。

定义：

\[
V_t=ATR60_{\mathrm{raw}}(t)
\]

当 ATR 不可用、非正、数据缺失或跨段时，显式记录 `UNKNOWN`。

禁止插值、跨约拼接或使用后续数据补齐。

## 3.2 四档观察尺度

预注册以下四档，全部保留，禁止事后挑选最优档。

| 级别 | 反向确认幅度 | 观察目的 |
|---|---:|---|
| W1-S | 0.5 ATR | 微小价格波动 |
| W1-M | 1.0 ATR | 一般推进及回调 |
| W1-L | 2.0 ATR | 较大自然走势 |
| W1-XL | 4.0 ATR | 大尺度趋势 |

以上名称只描述观察尺度，不代表交易价值。

每个周期单独计算自身 ATR，不跨周期混用。

## 3.3 上涨波终点确认

主算法使用收盘价作为极值轨迹，避免单根 OHLC 内部最高价和最低价先后不确定。

当处于上涨追踪状态时：

1. 如果当前收盘价高于此前候选最高收盘价，更新候选极值 D。
2. 同时冻结 D 时刻的 ATR。
3. 如果随后收盘价相对 D 的反向回撤达到设定阈值，确认 D 为上涨波终点。

数学表示：

\[
C_D-C_t\geq\theta V_D
\]

其中：

\[
\theta\in\{0.5,1,2,4\}
\]

首次满足该条件的棒为 `confirmed_at`。

并列极值统一取最近一次，重新记录对应极值时间和当时 ATR。

## 3.4 下跌波终点确认

完全镜像：

\[
C_t-C_D\geq\theta V_D
\]

多空必须执行同一数学逻辑。

## 3.5 初始化、重置和删失

- 每个连续合约段独立初始化。
- 初始化期间同时追踪运行高点与运行低点，首次满足方向变化时锁定初始方向。
- 初始方向无法确认时标记 `INIT_UNKNOWN`。
- 第一段缺少完整左侧依据时，标记左删失。
- 最后一段没有足够反向运动确认时，标记右删失。
- 数据缺口、无效棒、换约时结束当前连续观察段。
- 禁止使用下一段行情确认上一段波段。
- 不得将未完成波段计作失败。

确认上涨波终点后转入下跌追踪，并从已确认极值之后的可见区间初始化反向候选极值，禁止遗漏确认过程中已经发生的反向运动。

## 3.6 必须区分实际极值与确认时刻

```text
A ─────────────── D
                   \
                    \
                     E
```

```text
peak_at       D
confirmed_at  E
```

D 是事后确定的实际走势极值。

E 才是机器第一次具备充分证据确认 D 的时刻。

强制要求：

```text
start_extreme_at <= start_confirmed_at
end_extreme_at   <= end_confirmed_at
available_at     >= end_confirmed_at
```

完整 A→D 波段只能供事后研究使用。

禁止将 D 回填成当时已知的趋势终结信号。

---

# §4 A→D 宏观波与内部子波如何区分

这是本次工单的核心。

假设某段行情的价格如下，ATR 恒为 10，全部为合成示例。

| 拐点 | 价格 | 发生变化 |
|---|---:|---|
| A | 100 | 起点 |
| B | 160 | 上涨 6 ATR |
| C | 145 | 回调 1.5 ATR |
| D | 240 | 再次上涨 |
| E | 215 | 回撤 2.5 ATR |

则在具有充分左侧确认历史的条件下，预期：

### θ = 1 ATR

```text
A → B  确认上涨波
B → C  确认下跌波
C → D  确认上涨波
```

### θ = 2 ATR

B→C 回调只有 1.5 ATR，没有达到宏观反转阈值。

因此：

```text
A ─────────────────→ D
```

E 相对 D 回撤达到 2.5 ATR，确认 A→D。

### θ = 4 ATR

当前 D→E 尚未达到 4 ATR。

```text
A ─────────────────→ D（候选极值）
```

该尺度仍属于未完成上涨过程。

**同一段价格可以同时形成多个有效观察尺度。**

机器必须保存全部尺度及其关系，禁止将其提前压缩成唯一波段标签。

## 4.1 多尺度关系

自动生成：

```text
wave_id
parent_wave_id
child_wave_count
scale_theta
overlap_ratio
containment_status
direction_relation
boundary_offset_bars
```

关系至少包括：

```text
FULLY_CONTAINED
PARTIALLY_OVERLAPPED
CROSS_BOUNDARY
NO_PARENT
UNRESOLVED
```

波动尺度自适应可能导致不同尺度的边界无法严格嵌套，必须如实保留，禁止强行制造父子关系。

---

# §5 连续行情画像

本卡禁止一开始就将行情粗暴分成“大行情”和“小行情”。

每段完整波段必须保留以下连续量。

设：

- 起点为 A。
- 终点为 D。
- 趋势方向 \(s\in\{+1,-1\}\)。
- 起点波动尺度为 \(V_A\)。
- 区间增量数为 \(N=D-A\)。

## 5.1 七大核心维度

### D01 推进幅度

\[
Amplitude=\frac{s(C_D-C_A)}{V_A}
\]

回答行情实际走了多远。

### D02 持续时间

\[
Duration=N
\]

同时记录实际交易棒数和自然时间跨度。

自然时钟仅用于审计和描述，不进入后续默认预测特征。

### D03 最大内部回撤

令 \(X_i=sC_i\)。

\[
MaxDD=
\frac{\max_{A\leq i\leq j\leq D}(X_i-X_j)}{V_A}
\]

同时计算：

\[
DDRatio=\frac{MaxDD}{Amplitude}
\]

必须识别内部回调，不能仅计算相对起点的逆向偏移。

### D04 路径效率

\[
ER=\frac{|C_D-C_A|}
{\sum_{i=A+1}^{D}|C_i-C_{i-1}|}
\]

取值范围为 0 至 1。

零路径长度显式 `UNKNOWN`。

### D05 平均推进速度

\[
Speed=\frac{Amplitude}{N}
\]

同时保留前、中、后三段速度，识别：

- 加速。
- 匀速。
- 减速。
- 先减速再加速。
- 末端集中爆发。

### D06 延续能力

记录：

```text
new_extreme_count
new_extreme_bar_fraction
longest_no_new_extreme_bars
internal_pullback_count
recovered_pullback_count
recovery_duration_distribution
```

回调和恢复分别按下一档较细尺度定义。

最细档不存在下级波时相应字段记为 `NOT_APPLICABLE`。

### D07 波动与集中度

记录：

```text
early_volatility
middle_volatility
late_volatility

largest_bar_contribution
top_3_bars_contribution
top_10pct_bars_contribution

gap_contribution
intrabar_contribution
```

区分连续推进和少数异常棒主导的行情。

## 5.2 补充描述

必须额外保存：

- OHLC 有利极值幅度。
- OHLC 不利极值幅度。
- 最大单次跳空。
- 价格路径长度。
- 内部回调深度分布。
- 内部回调持续时间分布。
- 推进和回调的速度比。
- 前半段与后半段效率比。

同棒高低先后不明确时，使用上下界或显式歧义标记。

禁止自行推测同棒内部真实路径。

---

# §6 大行情候选的定义方式

本卡同时保留三种独立口径。

## 6.1 绝对推进幅度分档

```text
< 2 ATR
2–4 ATR
4–8 ATR
8–16 ATR
>= 16 ATR
```

## 6.2 同域相对位置

按品种、周期、方向和观察尺度统计幅度分位：

```text
P50
P75
P90
P95
P99
```

同时报告分组有效样本数，小样本不得冒充稳定分位。

## 6.3 多目标自然行情集合

依据以下目标提取 Pareto 非支配集合：

- 推进幅度越大。
- 路径效率越高。
- 内部回撤比例越小。

分别报告不同持续时间组，防止极短的单棒爆发垄断全部候选。

三种口径必须分别保留。

不得只保留某一个综合分数最高的行情。

不得删除其他波段。

**行情大、行情顺、行情快、行情持续时间长，是四个不同的属性。**

---

# §7 自主形态发现

## 7.1 机器可见输入

仅使用连续价格路径及 §5 的形态描述量。

严禁将下列字段投入聚类：

```text
MA
S_CURVE
FAN
ME
ENTRY_SIGNAL
PROFIT
PNL
STRATEGY_ID
SYMBOL_ID
CALENDAR_YEAR
```

品种和年份仅用于分组稳定性检查。

## 7.2 两条独立发现通道

### 通道 A：连续描述量聚类

使用预先冻结的低维几何特征。

采用稳健标准化，报告字段冗余度及高度相关项。

建议主算法：

```text
K-Medoids
```

候选聚类数：

```text
K = 3, 4, 5, 6, 8, 10, 12
```

允许仅在冻结候选集合内依据无监督稳定性选择描述方案。

禁止依据未来收益或后续预测效果选择 K。

### 通道 B：完整价格路径聚类

每个波段沿时间轴重采样为 64 个等比例位置。

统一多空方向。

保留：

- 归一化价格路径。
- 原波段持续时间。
- 原波段推进幅度。
- 原内部回撤。

不得平滑掉真实回撤。

使用路径距离及轨迹聚类独立发现形态。

禁止将通道 A 的分类结果直接作为通道 B 输入。

## 7.3 预期观察类型

以下仅作后续描述参考：

```text
瞬间爆发型
持续平推型
阶梯推进型
深回调再启动型
先慢后快型
先快后慢型
多次震荡推进型
跳空主导型
宽幅失序型
其他未知型
```

不得要求机器必须聚出上述十类。

不得为了获得这些类别调整聚类算法。

如果真实数据表现为连续谱，应允许正式输出：

```text
NO_STABLE_DISCRETE_TAXONOMY
```

此时保留连续画像，不得强行给市场划分固定类型。

---

# §8 不依赖人工看图的自动验收

**ZPJ 不参与人工看图验收。**

所有验收由确定性脚本、独立算法与统计报告完成。

## 8.1 第一关：已知答案合成路径

建立至少以下 16 类合成价格路径，每类至少 20 个不同参数实例。

共计不少于 320 条。

| 编号 | 合成行情 | 机器应具备的能力 |
|---|---|---|
| S01 | 直线上涨 | 识别单向推进 |
| S02 | 直线下跌 | 严格镜像 |
| S03 | 先涨后跌 | 正确确认反向极值 |
| S04 | 先跌后涨 | 镜像确认 |
| S05 | 阶梯上涨 | 保留宏观波和内部子波 |
| S06 | 阶梯下跌 | 镜像保留 |
| S07 | 浅回调再推进 | 宏观趋势不被误切 |
| S08 | 深回调再推进 | 在适用尺度正确拆分 |
| S09 | V 形反转 | 识别局部极值 |
| S10 | 加速上涨 | 速度画像正确 |
| S11 | 减速上涨 | 速度画像正确 |
| S12 | 长时间横盘 | 无虚假已确认趋势 |
| S13 | 单根跳空 | 保留跳空贡献 |
| S14 | 相同终点、不同路径 | 画像可区分 |
| S15 | 跨约、缺口与缺失 | 不错误拼接 |
| S16 | 尚未结束的上涨 | 正确右删失 |

合成路径必须先独立构造真值，再运行主程序。

不得调用待测算法生成标准答案。

确定性事件边界、镜像、删失与公式测试要求：

```text
EXPECTED_MATCH_RATE = 100%
DISCRETE_MISMATCH   = 0
```

浮点误差采用合理的绝对及相对双容差，离散价格极值优先使用整数 tick 表达。

## 8.2 第二关：独立暴力算法复算

禁止复用主程序的状态机实现。

另写独立的慢速参考程序，以区间显式扫描方式重新确定极值与确认点。

对预注册抽样及边界实例进行核对：

```text
start_extreme_at
end_extreme_at
confirmed_at
direction
amplitude
duration
max_drawdown
censoring_status
```

要求：

- 覆盖所有品种。
- 覆盖所有周期。
- 覆盖四档尺度。
- 覆盖多空方向。
- 覆盖所有合约段边界。
- 随机抽检不少于 2,000 个完整波段；不足则全检。

离散差异必须为零。

该关验证实现是否忠实执行数学定义。

## 8.3 第三关：独立真实行情基准

另设不依赖 Directional Change 的纯价格基准算法。

对以下不同长度的窗口：

```text
8 / 16 / 32 / 64 / 128 / 256 棒
```

直接寻找窗口内具有时间先后约束的最大上涨段、最大下跌段：

\[
M^+=\max_{i<j}(C_j-C_i)
\]

\[
M^-=\max_{i<j}(C_i-C_j)
\]

使用因果可见的起点 ATR 统一归一化，并冻结极值并列规则。

额外检查独立高推进事件：

```text
4 ATR
8 ATR
16 ATR
```

对高度重叠、同方向的事件确定性去重。

这些事件只作为独立对照，不用来修改主算法。

必须输出：

- 有多少独立推进事件被自然波段覆盖。
- 有多少被错误切成多段。
- 有多少被错误合并。
- 有多少因数据边界无法确认。
- 有多少属于算法定义本身不覆盖的形态。

### 覆盖判定

对于独立基准区间 \(I\) 与同方向机器波段 \(J\)，报告：

\[
Coverage=\frac{|I\cap J|}{|I|}
\]

\[
IoU=\frac{|I\cap J|}{|I\cup J|}
\]

以及实际推进保留比例、边界误差和碎片数。

分别报告：

- 最优单波覆盖。
- 同一尺度多子波联合覆盖。
- 四尺度联合覆盖。

只有联合覆盖率高而单波覆盖率低，必须明确披露存在波段碎片化。

禁止仅凭联合覆盖率宣布识别成功。

### 初始识别能力目标

对独立基准中已具备确认历史、非删失且幅度 ≥8 ATR 的去重事件，建议采用：

```text
同方向
Coverage >= 0.80
IoU >= 0.50
推进保留比例 >= 0.70
```

满足以上条件的单波召回率目标：

```text
>= 80%
```

该指标属于本次工程适用性目标，并非已经通过统计校准的自然规律。

若未达到，应判定：

```text
LARGE_MOVE_COVERAGE_NOT_ESTABLISHED
```

保留全部结果，禁止在同一卡内修改阈值重刷。

## 8.4 第四关：反向误识别检验

仅检查召回率不够。

如果机器把全市场都判成大行情，也可能获得极高召回率。

必须反向核查：

- 每一条机器识别的大幅自然波具有多少真实推进。
- 是否被单根异常棒主导。
- 是否主要依赖跳空。
- 是否存在极高内部回撤。
- 是否过度重叠。
- 是否仅因 ATR 极低而产生巨大标准化幅度。

分别输出：

```text
BOTTOM_ATR_DENOMINATOR_SHARE
SINGLE_BAR_DOMINATED_SHARE
GAP_DOMINATED_SHARE
HIGH_DRAWDOWN_SHARE
DUPLICATE_WAVE_SHARE
UNMATCHED_WAVE_SHARE
```

不得因检测到这些类型就直接删除，须独立分类。

同时生成保持原波动幅度分布的随机方向合成对照，检查算法在无特殊趋势机制的随机路径上自然产生多少大波段。

若真实数据和随机路径同样可以产生大量波段，就只能证明波段存在，不能宣称已经发现可预测的趋势形成机制。

## 8.5 第五关：聚类稳定性

对两条聚类通道分别执行：

- 固定随机种子重复运行。
- 独立波次分块重采样。
- 2016 与 2017 分年稳定性。
- 留一品种检验。
- 不同观察尺度稳定性。
- 去除最大极端值后的敏感度。
- 聚类间分离度与连续谱检验。

报告：

```text
Adjusted Rand Index
Silhouette Score
Cluster Support
Medoid Distance
Cross-Year Stability
Leave-One-Symbol-Out Stability
```

预登记描述性稳定参考：

```text
重复分块重采样 ARI 中位数 >= 0.70
独立波次支持度 >= 100
覆盖 >= 4/6 实际活跃品种
2016、2017 均有可用支持
```

上述为本次 2016–2017 描述性门槛，不替代未来正式研究的 5/8 或 6/8 品种要求。

未通过时禁止将类别命名为普遍市场规律。

---

# §9 必须解剖上一张工单为什么识别失败

完整保留旧版：

```text
R2_H64_WIDE
```

与本次自然波段进行同域对照。

必须输出以下四格表：

| | 自然大幅波段命中 | 自然大幅波段未命中 |
|---|---:|---:|
| 旧 R2 命中 | A | B |
| 旧 R2 未命中 | C | D |

比较时以共同决策时点和独立波次分别统计，明确一个时点可以处于同一波段的不同生命周期位置。

针对 C 类，逐项统计：

- 趋势持续时间超过 64 棒。
- 趋势提前结束。
- 第 64 棒回吐。
- 前期逆向偏移超过旧门槛。
- 多次回调后继续推进。
- 起点偏差。
- 波动尺度变化。
- 其他原因。

同时输出两种归因：

1. **顺序瀑布归因**，每个失败事件只计一次。
2. **边际重叠归因**，允许多个原因同时成立。

禁止把某一项失败直接解释为过去策略无效的原因。

本节仅检查趋势定义之间的差异。

---

# §10 交付物

## 10.1 私有数据

```text
private_local/
├── natural_waves.parquet
├── wave_relations.parquet
├── wave_descriptors.parquet
├── wave_cluster_membership.parquet
├── independent_reference_moves.parquet
├── legacy_r2_comparison.parquet
├── INPUT_MANIFEST.json
├── EXPOSURE.json
└── ATTEMPT_LEDGER.jsonl
```

私有数据不入 Git、不进入 REVIEW.zip、不上传。

## 10.2 公开证据

```text
evidence/
├── summary.json
├── universe_conservation.json
├── synthetic_ground_truth.json
├── independent_algorithm_replay.json
├── wave_scale_distribution.json
├── wave_hierarchy_audit.json
├── large_move_recall.json
├── false_identification_audit.json
├── fragmentation_and_merge.json
├── cluster_stability.json
├── random_path_control.json
├── legacy_r2_disagreement.json
├── causal_clock_audit.json
└── exposure_audit.json
```

## 10.3 人类可读报告

必须交付：

```text
REPORT.md
NATURAL_WAVE_ATLAS.md
LEGACY_R2_FAILURE_ANALYSIS.md
INDEPENDENT_REVIEW_LOCAL.md
```

**本次不需要输出图片。**

报告必须能够通过表格直接回答：

1. 2016–2017 四个周期各存在多少独立自然波段？
2. 各波段推进幅度、持续时间、回撤深度如何分布？
3. 8 ATR、16 ATR 以上行情分别有多少？
4. 大行情多久出现一次？
5. 哪些行情属于短促爆发，哪些属于长期推进？
6. 机器是否把完整趋势错误切碎？
7. 机器是否将不相关走势错误合并？
8. 旧 64 棒定义漏掉了哪些类型？
9. 有多少稳定、可复现的自然形态？
10. 哪些形态无法稳定区分？

每类行情必须提供至少以下数字画像。

| 类别 | 独立波数 | 推进ATR中位数 | 持续棒数 | 最大回撤 | 效率 | 品种覆盖 |
|---|---:|---:|---:|---:|---:|---:|
| 自动生成 | — | — | — | — | — | — |

禁止人工编造报告数字，全部由脚本从证据 JSON 渲染。

---

# §11 工程与审计约束

- 采用 CPU 向量化及合理缓存。
- GPU 使用量为 0。
- 不允许通过减少周期、删减品种、降低路径精度来加速。
- 全部改动限制在本卡独立工作目录。
- 保护原有 CORE、EXT、L、COMBO 工单及私有表。
- 不修改 NOW.md、research_audit、主账本、用户 triage 和 handoff 文件。
- 所有描述性尝试及参数变动如实登记本卡本地台账。
- 验证器拒绝未知键、重复键、非法计数与时间越界。
- 验证器对关键结论从基础统计自底向上重算。
- 合成测试和确定性脚本全绿后，仅允许一名独立审计 Agent。
- 禁止 Swarm。
- 必须保留失败结果。
- 禁止根据覆盖结果、聚类结果擅自修改识别方法或阈值。

工程实现若预计超出资源范围，先报告性能瓶颈，不得缩水质量。

---

# §12 最终裁决与停止条件

最终必须分开给出四个裁决。

```text
ENGINEERING_VERDICT
    PASS / FAIL

WAVE_EXTRACTION_VERDICT
    PASS / FAIL

LARGE_MOVE_COVERAGE_VERDICT
    ESTABLISHED / NOT_ESTABLISHED / INCONCLUSIVE

NATURAL_TAXONOMY_VERDICT
    STABLE_TYPES_FOUND / CONTINUOUS_SPECTRUM /
    INSUFFICIENT_SUPPORT / NOT_ESTABLISHED
```

无论上述结果如何，以下状态均不得自动改变：

```text
PREDICTIVE_EDGE             NOT_TESTED
TRADING_PROFITABILITY       NOT_TESTED
OUTER_TICKETS_NEW           0
GPU_HOURS                   0
NEXT_RESEARCH_AUTHORIZATION NOT_ISSUED
```

完成本卡后提交实际回执，按项目既有交付规则提交本卡公开件，等待 ZPJ、Muse、Codex/Astra 与 Gemini 联审。

未经另行授权，严禁开始均线规律搜索、预测训练、回测或下一阶段实验。

**施工令结束。**
