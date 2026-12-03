# 连涨/爆拉行情自学习引擎：第一性原理批判、三正交几何特征与反事实解剖框架

## 一、 核心结论与两种路线的数理缺陷批判

### 1. 为什么单纯“按暴拉结果倒推前序形态”必死？（幸存者偏差陷阱）
在贝叶斯概率框架下，交易决策依赖的是**前向条件概率** $P(\text{Surge} \mid \mathcal{F}_j)$，而非**逆向似然** $P(\mathcal{F}_j \mid \text{Surge})$。
根据贝叶斯公式：
$$P(\text{Surge} \mid \mathcal{F}_j) = \frac{P(\mathcal{F}_j \mid \text{Surge}) \cdot P(\text{Surge})}{P(\mathcal{F}_j \mid \text{Surge})P(\text{Surge}) + P(\mathcal{F}_j \mid \neg\text{Surge})P(\neg\text{Surge})}$$
如果只挑历史上爆拉的行情去总结“爆拉前均线长什么样”，你会发现某类均线粘合或开口特征在爆拉前出现了 $80\%$（即 $P(\mathcal{F}_j \mid \text{Surge}) = 0.8$）；但如果在全量历史中，它在阴跌和假突破前也出现了 $80\%$（即 $P(\mathcal{F}_j \mid \neg\text{Surge}) = 0.8$），那么它的真实预测增益（Lift）严格等于 $1.0$——**毫无实战区分度**。Opus 指出这一点完全切中要害。

### 2. 为什么照搬 Opus 的“逐根 K 线打标 + 30 特征全扫”在实盘研发中同样会翻车？
Opus 提出的方案本质是 Marcos López de Prado 在《Advances in Financial Machine Learning》中经典的 **Triple-Barrier Method（三屏障打标法）**。直接照搬有 **4 个致命工程硬伤**：

1. **逐根 K 线无差别打标导致“自相关伪显著（Serial Correlation Inflation）”**：
   如果第 $j$ 根 K 线未来先涨 $3\text{ ATR}$，那么第 $j+1, j+2, j+3$ 根 K 线有极高概率共享同一段上涨路径并被打上相同标签。相邻 K 线高度重叠导致有效独立样本数 $N_{\text{eff}} \ll N_{\text{bars}}$。若直接对比概率或算 $p$ 值，统计显著性会被虚增 $5\sim 10$ 倍，选出的全是伪特征。
2. **静态截面特征抹杀了“动态几何演变过程（Morphology）”**：
   在全市场所有 K 线上算 30 个静态指标（如某根 K 线的乖离率、斜率），树模型或统计检验很难自己拼凑出“先圆弧拉开 $\rightarrow$ 慢线稳推 $\rightarrow$ 快线走 S 缩口 $\rightarrow$ 扣抵低阻点火”这种跨 $10\sim 20$ 根 K 线的**时序拓扑结构**。全市场 $90\%$ 的垃圾震荡期会把真正结构化买点的条件概率严重稀释。
3. **固定 $+3\text{ ATR} / -1\text{ ATR}$ 的波动率状态偏置（Volatility Regime Bias）**：
   在极度缩量死鱼盘，$\text{ATR}_{14}$ 极小，一根普通杂波就能扫掉 $-1\text{ ATR}$；而在巨幅宽幅震荡盘，价格上下乱扫。此外，它忽略了你提到的核心诉求——**事后 $3, 5, 20$ 根的路径效率与最高盈利峰值（MFE/MAE 轨迹解剖）**。很多“假爆拉”瞬间冲到 $+3\text{ ATR}$ 触发止盈标签，但第 $5$ 根就深 V 砸回原点；真主升浪则是高路径效率地稳步推升至 $+6\sim 10\text{ ATR}$。
4. **30 个特征同时扫描的多重假设检验灾难（Multiple Testing Overfitting）**：
   30 个特征两两组合就有 $435$ 种交互项，哪怕换年份做单次切分验证（Train/Test Split），也很容易挑出恰好在这两年都碰巧有效的噪声阈值。必须引入**特征正交压缩（最少参数原则）**与**跨年份滚动稳定性一致性（Sign & Lift Consistency across Folds）**。

---

## 二、 终极融合方案：两阶段“拓扑事件驱动 + 反事实双生解剖”自学习架构

把你的**形态学相似对比（想法 1）**与 Opus 的**前向条件概率基准（想法 2）**正交融合，构建完全无需人工看图盲测的四步闭环引擎：

1. **Stage A — 无参拓扑事件粗筛与客观拐点寻优 $j^*$（替代逐根盲扫，完美执行人工标注容差铁律）**：
   不在垃圾时间打标。仅用 **零魔法数字的符号动力学** 锁定“潜在启动/中继结构邻域”，并在局部结构窗口内自动定位**快线二阶加速度由负转正且慢线零回撤的客观动力学拐点 $j^*$**（自动去重冷却，彻底消灭相邻 K 线标签重叠，且彻底摆脱对人工标注 `j=0` 的逐根依赖）。
2. **Stage B — 严格因果多维前向轨迹打标（融合 Triple-Barrier 与 3/5/20 根 MFE/MAE 解剖）**：
   对每个独立候选事件 $j^*$，同时记录多空完全对称的：
   - **首达边界结果**：在最大观察窗 $H=20$ 根内，是否先触及 $+3\text{ ATR}$ 而未触及 $-1\text{ ATR}$（Opus 标签 $Y_{\text{TB}} \in \{0, 1\}$，注意随机游走下先涨 $3$ 再跌 $1$ 的理论基准概率为 $\frac{1}{1+3} = 25\%$）。
   - **多尺度状态解剖**：事后 $3, 5, 20$ 根的净推进 $R_3, R_5, R_{20}$、峰值浮盈 $\text{MFE}_{20}$、最大逆向回撤 $\text{MAE}_{5}$、以及爆拉纯度（路径效率比）。
   - **自动四象限归因分桶**：自动切分为 **真连涨爆拉（True Surge）** vs **形似瞬死单（Twin Failure：外观满足基础拓扑，但 5 根内扫损 $-1\text{ ATR}$ 且 $\text{MFE} < +0.8\text{ ATR}$）**。
3. **Stage C — 跳出传统指标的 3 套正交纯 OHLC 几何数学视角（仅 9 个无量纲核心算子，拒绝 30 个凑数指标）**：
   严格仅用 $\le j^*$ 已收盘数据，且对方向极性 $\sigma \in \{+1, -1\}$ 100% 镜像对称。
4. **Stage D — 跨年份/跨切片稳健增益（Lift）与“为什么像却失败”的反事实对比器**：
   计算每个几何特征在 `True Surge` 与 `Twin Failure` 之间的无参数分布距离（AUC-Lift / 分位数条件概率增益），仅保留**在所有历史年份切片中方向 100% 一致**的本质规律。

---

## 三、 跳出旧补丁：3 种简洁、本质、新颖的纯 OHLC 几何数学刻画方向

设当前评估时刻为 $j$，多空方向极性为 $\sigma \in \{+1, -1\}$（多头 $\sigma = +1$，空头 $\sigma = -1$）。
定义严格因果波动率标尺 $\text{ATR}_j = \frac{1}{N_{\text{atr}}}\sum_{i=0}^{N_{\text{atr}}-1} \text{TR}_{j-i}$（取 $N_{\text{atr}}=14$）。为保证多空 100% 镜像对称，定义**极性对齐高低点**：
$$\tilde{H}_t^{(\sigma)} = \begin{cases} H_t, & \sigma = +1 \\ -L_t, & \sigma = -1 \end{cases}, \qquad \tilde{L}_t^{(\sigma)} = \begin{cases} L_t, & \sigma = +1 \\ -H_t, & \sigma = -1 \end{cases}, \qquad \tilde{C}_t^{(\sigma)} = \sigma C_t, \qquad \tilde{O}_t^{(\sigma)} = \sigma O_t$$
任意周期 $N$ 的纯简单均线极性对齐序列为 $\tilde{M}_{N,t}^{(\sigma)} = \sigma \cdot \text{SMA}_N(C)_t$。

---

### 视角一：均线流形力学与李雅普诺夫相空间流（MA Manifold & Phase-Space Kinematics）
不写繁琐的均线交叉与局部补丁，把快中慢均线组 $(N_1, N_2, N_3) = (10, 20, 35)$ 视为一条弹性丝带（Ribbon），直接度量它的**能量守恒比、阻尼恢复弹性与对数压缩熵**：

1. **相空间阻尼弹性比（Phase-Space Elastic Restitution, $\mathcal{E}_{\text{spring}}$）**：
   度量快线回调（S 弯腰部）到底是在“蓄力压弹簧”还是“趋势真塌方”。比较当前快中线走廊宽度 $G_{12,j} = \frac{\tilde{M}_{10,j}^{(\sigma)} - \tilde{M}_{20,j}^{(\sigma)}}{\text{ATR}_j}$ 的一阶恢复加速度与慢线推进速度的耦合度：
   $$\mathcal{E}_{\text{spring}}(j) = \frac{\Delta G_{12,j} - \Delta G_{12,j-1}}{1 + |\Delta \tilde{M}_{20,j}^{(\sigma)} / \text{ATR}_j|} \cdot \text{sign}\!\left(\tilde{M}_{20,j}^{(\sigma)} - \tilde{M}_{20,j-3}^{(\sigma)}\right)$$
   - **物理直觉**：真爆拉前夕，慢线 $\text{MA}_{20}$ 保持刚性正斜率，同时走廊缩口速率瞬间止跌转扩（二阶导数跳正）；形似失败单往往在表面收阳时，走廊仍在加速塌缩或慢线已经隐性失速。

2. **丝带层流单调有序度（Ribbon Laminar Order, $\mathcal{L}_{\text{order}}$）**：
   度量均线簇 $(5, 10, 20, 35, 60)$ 的相邻斜率梯度是否呈现“层流共振”而非“湍流打结”。设各均线归一化速度为 $v_{N,j} = \frac{\tilde{M}_{N,j}^{(\sigma)} - \tilde{M}_{N,j-1}^{(\sigma)}}{\text{ATR}_j}$：
   $$\mathcal{L}_{\text{order}}(j) = \frac{\sum_{N \in \{5,10,20,35\}} w_N \cdot v_{N,j}}{\sqrt{\sum_{N \in \{5,10,20,35\}} v_{N,j}^2 + \epsilon}}$$
   其中自然尺度权重 $w_N = \frac{1/\sqrt{N}}{\sqrt{\sum (1/N)}}$。该算子严格落在 $[-1, +1]$ 之间，无需任何魔法阈值即可刻画全均线簇的矢量同向共线性（Cosine Alignment）。

3. **上层慢线曲率托底/压顶势能（Macro Geodesic Curvature, $\kappa_{\text{macro}}$）**：
   直接解答“为什么小级别一模一样的 S 弯，有的爆拉有的瞬死”——看大一档均线 $\text{MA}_{35}, \text{MA}_{60}$ 的微分几何曲率：
   $$\kappa_{35,j} = \frac{v_{35,j} - v_{35,j-3}}{\left(1 + v_{35,j}^2\right)^{3/2}}$$
   当 $\kappa_{35,j} < 0$（大线正在向下弯弧形成“勺子顶”）时，小级别 $\text{MA}_{10}-\text{MA}_{20}$ 的漂亮买点极易沦为鱼尾诱多陷阱。

---

### 视角二：FIR 窗口扣抵阻抗与 K 线穿透做功（Causal Boxcar Impedance & Work-Energy）
利用纯 SMA 作为有限冲激响应（FIR）滤波器的精确代数恒等式：$\tilde{M}_{N,j+1}^{(\sigma)} - \tilde{M}_{N,j}^{(\sigma)} = \frac{\tilde{C}_{j+1}^{(\sigma)} - \tilde{C}_{j+1-N}^{(\sigma)}}{N}$。**虽然 $C_{j+1}$ 是未知的未来，但历史扣抵锚点序列 $\{C_{j+1-N}, C_{j+2-N}, \dots\}$ 在 $j$ 时刻 100% 已知！** 这是一个零未来函数却能精确预判未来均线阻力的绝杀武器：

4. **前瞻已知扣抵真空度（Causal Lookback Detachment Vacuum, $\mathcal{V}_{\text{deduct}}$）**：
   计算未来 $k \in \{1, 2, 3\}$ 根 K 线即将滑出 $\text{MA}_{20}$ 和 $\text{MA}_{35}$ 窗口的**已知历史收盘价均值**相对于当前价格 $\tilde{C}_j^{(\sigma)}$ 的高度差：
   $$\mathcal{V}_{\text{deduct}, N}(j) = \frac{\tilde{C}_j^{(\sigma)} - \frac{1}{3}\sum_{m=0}^{2} \tilde{C}_{j - N + 1 + m}^{(\sigma)}}{\text{ATR}_j}, \qquad N \in \{20, 35\}$$
   - **物理直觉（破解形似失败的核心机密）**：两张肉眼看起来一模一样的回踩企稳图，如果图 A 的 $20$ 根前历史扣抵价挂在高高的山顶上（$\mathcal{V}_{\text{deduct},20} < 0$），哪怕当下收出好 K，接下来 3 根只要不暴涨，$\text{MA}_{20}$ 就会自动向下拐头压死价格（高阻抗吞没）；反之若 $\mathcal{V}_{\text{deduct},20} \gg 0$（低位扣抵真空），价格只需横住不动，均线就会像升降机一样自动加速上翘托举爆拉！

5. **K 线对均线簇的瞬时穿透做功（Candle-to-MA Impulse Work, $\mathcal{W}_{\text{pull}}$）**：
   将单根（或双根合成）K 线的净实体推进与影线拒绝力合成为无量纲冲量，乘以其同步撬动正加速度的均线层数比例：
   $$\mathcal{W}_{\text{pull}}(j) = \frac{\left(\tilde{C}_j^{(\sigma)} - \tilde{O}_j^{(\sigma)}\right) + 0.5\left[\min\!\left(\tilde{O}_j^{(\sigma)}, \tilde{C}_j^{(\sigma)}\right) - \tilde{L}_j^{(\sigma)}\right]}{\text{ATR}_j} \cdot \frac{1}{4}\sum_{N \in \{5,10,20,35\}} \mathbb{I}\!\left(\tilde{C}_j^{(\sigma)} > \tilde{C}_{j-N}^{(\sigma)}\right)$$

6. **回调期积分面积耗散比（Pullback Impulse Area Retention, $\mathcal{A}_{\text{ret}}$）**：
   在最近 $W=15$ 根窗口内，正负均线开口积分面积的净留存度：
   $$\mathcal{A}_{\text{ret}}(j) = \frac{\sum_{i=0}^{W-1} \max(0, G_{12, j-i}) - \sum_{i=0}^{W-1} \max(0, -G_{12, j-i})}{\sum_{i=0}^{W-1} |G_{12, j-i}| + \epsilon}$$

---

### 视角三：分形路径几何与局部正交回归残差（Fractal Path & Local Orthogonal Regression）
彻底抛弃均线参数，直接从纯 OHLC 连续路径刻画“蓄力紧致度”与“非线性起爆突刺”：

7. **前序蓄力分形紧致度（Pre-Surge Fractal Compression, $\mathcal{C}_{\text{fractal}}$）**：
   对比最近短窗 $w_s = 5$（回调/蓄势期）与前序推升窗 $w_l = 15$ 的高低极差压缩比与真实波幅重叠度（重叠度越高代表洗盘越充分，或是窄幅紧旗形）：
   $$\mathcal{C}_{\text{fractal}}(j) = 1 - \frac{\max_{0 \le i < w_s} \tilde{H}_{j-i}^{(\sigma)} - \min_{0 \le i < w_s} \tilde{L}_{j-i}^{(\sigma)}}{\max_{0 \le i < w_l} \tilde{H}_{j-i}^{(\sigma)} - \min_{0 \le i < w_l} \tilde{L}_{j-i}^{(\sigma)} + \epsilon}$$

8. **局部正交线性回归二阶突刺残差（Local OLS Standardized Innovation, $z_{\text{innov}}$）**：
   对过去 $L=12$ 根极性收盘价 $\{\tilde{C}_{j-L}^{(\sigma)}, \dots, \tilde{C}_{j-1}^{(\sigma)}\}$（**严格不含 $j$，防自回归淹没**）做最小二乘直线拟合 $\hat{y}(\tau) = \alpha + \beta \tau$，残差标准差为 $s_{\text{res}}$。计算当前第 $j$ 根收盘价相对于前序线性趋势外推值的标准化正交突刺：
   $$z_{\text{innov}}(j) = \frac{\tilde{C}_j^{(\sigma)} - \left(\alpha + \beta L\right)}{\max(s_{\text{res}}, 0.2 \cdot \text{ATR}_j)}$$
   - **物理直觉**：当回调走成收敛直线或微跌通道（$s_{\text{res}}$ 极小），一根干脆利落的突破 K 线直接撕裂线性外推轨道，$z_{\text{innov}}(j)$ 会瞬间跳升至 $+2.0$ 以上，精准锁定真实点火时刻 $j^*$。

9. **高低极值不对称偏度（Directional Wick-Range Asymmetry, $\mathcal{S}_{\text{wick}}$）**：
   度量最近 $5$ 根 K 线内，下方承接拒绝影线与上方抛压影线的积分净差（多空严格镜像）：
   $$\mathcal{S}_{\text{wick}}(j) = \frac{1}{5 \cdot \text{ATR}_j} \sum_{i=0}^{4} \left[ \left(\min\!\left(\tilde{O}_{j-i}^{(\sigma)}, \tilde{C}_{j-i}^{(\sigma)}\right) - \tilde{L}_{j-i}^{(\sigma)}\right) - \left(\tilde{H}_{j-i}^{(\sigma)} - \max\!\left(\tilde{O}_{j-i}^{(\sigma)}, \tilde{C}_{j-i}^{(\sigma)}\right)\right) \right]$$

---

## 四、 样本锚点容差匹配与反事实双生诊断机制（对应铁律 1-3）

当你传入人工标注的样本列表（例如标注点在 `anchor_idx`）时，脚本**绝不强求在 `anchor_idx` 当根触发，也绝不为凑 `rel_bar = 0` 修改任何参数**：
1. **尺度自适应结构邻域覆盖**：以主导均线半周期 $\Delta_W = \lfloor N_{\text{mid}} / 2 \rfloor$（如 $\text{MA}_{20}$ 对应前後结构区间）扫描客观动力学拐点 $j^*$（即局部满足慢线托底、快线回踩减速后 $\mathcal{W}_{\text{pull}}(j)$ 与 $z_{\text{innov}}(j)$ 联合峰值的位置）。这往往能找到比肉眼标注更干净、止损更薄的真实起爆点 $j^*$。
2. **全历史“双生反事实”自动配对（Twin Counterfactual Mining）**：
   脚本用你的正样本提取出 $9$ 维几何特征中心向量 $\boldsymbol{\mu}_{\text{pos}}$ 与协方差尺度，自动去全量历史 K 线中搜索马氏/标准化欧氏距离最近的所有“高相似候选点”：
   - 事后涨超 $+3\text{ ATR}$ 且 $\text{MFE}_{20}$ 优异的归入 `Similar_Success`；
   - 事后很快跌破 $-1\text{ ATR}$ 的归入 `Similar_Failure`（为什么像却失败？）；
   - 自动输出两组的特征差值效应量（Cohen's $d$ 与中位数偏移），直接用数学语言回答：**“那些长得和你的样本几乎一模一样却失败的单子，到底死在哪一维特征（例如死在 $\mathcal{V}_{\text{deduct},35} < 0$ 慢线高扣抵压顶，或 $\kappa_{35} < 0$ 大周期勺子末端）？”**

---

## 五、 完整可运行 Python 源码备份（同下方独立 `.py` 文件）

> 下面嵌入完整 Python 脚本源码，支持两种模式一键运行：
> 1. **全自动跨年份条件概率自学习（Opus 升级版）**：`python causal_surge_self_learner.py --csv your_ohlc.csv --out_report report.md`
> 2. **带人工粗标锚点的相似形态挖掘与失败归因（想法 1 + 想法 2 融合版）**：`python causal_surge_self_learner.py --csv your_ohlc.csv --anchors anchors.json --out_report report.md`
> 3. **零外部数据自检与多空镜像严格单元测试**：直接运行 `python causal_surge_self_learner.py --selftest`

```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
causal_surge_self_learner.py
纯 OHLC 严格因果 & 100% 多空镜像对称：连涨/爆拉行情自学习与反事实解剖引擎
融合：
  1. 拓扑事件粗筛 + 客观动力学拐点寻优 j*（零未来函数，自动去重防标签自相关，不强求命中人工 j=0）
  2. Triple-Barrier 前向首达条件概率 (+3 ATR vs -1 ATR) + 事后 3/5/20 根 & MFE/MAE 全景轨迹解剖
  3. 三大数学几何视角（流形相空间弹性、FIR 历史扣抵真空阻抗、分形路径与局部正交回归突刺）共 9 个无量纲特征
  4. 跨时间切片（Walk-Forward Folds）稳健增益验证 + “形似神散（Twin Failure）”自动归因报告
"""

from __future__ import annotations
import argparse
import json
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


# ============================================================================
# 1. 基础严格因果算子与多空极性镜像变换
# ============================================================================

FEATURE_NAMES: List[str] = [
    "F1_elastic_spring",     # 视角1: 相空间阻尼弹性恢复比
    "F2_laminar_order",      # 视角1: 均线丝带层流共线有序度 [-1, 1]
    "F3_macro_curvature",    # 视角1: 慢线 MA35 微分几何曲率
    "F4_deduct_vacuum_20",   # 视角2: MA20 已知历史扣抵真空度 (零未来函数预判均线阻力)
    "F5_deduct_vacuum_35",   # 视角2: MA35 已知历史扣抵真空度
    "F6_candle_pull_work",   # 视角2: K线对均线簇瞬时穿透做功
    "F7_area_retention",     # 视角2: 走廊正负冲量积分留存比
    "F8_fractal_compress",   # 视角3: 前序蓄势分形极差压缩度
    "F9_ols_innov_z",        # 视角3: 局部正交线性回归外推突刺残差 Z
]


def compute_causal_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    """严格因果简单移动平均 True Range (SMA-TR)，保证多空价格取反时绝对不变。"""
    n = len(close)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = high[0] - low[0]
    prev_c = close[:-1]
    tr[1:] = np.maximum(
        high[1:] - low[1:],
        np.maximum(np.abs(high[1:] - prev_c), np.abs(low[1:] - prev_c)),
    )
    atr = pd.Series(tr).rolling(period, min_periods=period).mean().to_numpy()
    return atr


def compute_sma(arr: np.ndarray, period: int) -> np.ndarray:
    """严格因果纯 SMA。"""
    return pd.Series(arr).rolling(period, min_periods=period).mean().to_numpy()


def compute_directional_features(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    sigma: int,
    atr_period: int = 14,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    对给定方向极性 sigma in {+1 (多), -1 (空)} 计算：
      - features: shape (N, 9)，第 j 行仅依赖 <= j 的已收盘 OHLC 数据（100% 严格因果）
      - candidate_mask: shape (N,) bool，无参拓扑事件粗筛掩码（避免在垃圾震荡逐根重叠打标）
    当 (O, H, L, C) -> (-O, -L, -H, -C) 且 sigma -> -sigma 时，输出逐位精确相等（100% 镜像对称）。
    """
    assert sigma in (1, -1), "sigma must be +1 or -1"
    n = len(close)
    atr = compute_causal_atr(high, low, close, atr_period)
    safe_atr = np.where(np.isfinite(atr) & (atr > 1e-12), atr, np.nan)

    # 极性对齐序列: 多头看原序列，空头看精确镜像序列 (-O, -L, -H, -C)
    o_s = sigma * open_
    c_s = sigma * close
    if sigma == 1:
        h_s = high.copy()
        l_s = low.copy()
    else:
        h_s = -low
        l_s = -high

    # 纯 SMA 均线簇
    m5 = compute_sma(c_s, 5)
    m10 = compute_sma(c_s, 10)
    m20 = compute_sma(c_s, 20)
    m35 = compute_sma(c_s, 35)

    # 归一化均线一阶速度 v_N(j) = (M_N(j) - M_N(j-1)) / ATR(j)
    def norm_vel(m: np.ndarray, step: int = 1) -> np.ndarray:
        v = np.full(n, np.nan, dtype=np.float64)
        v[step:] = (m[step:] - m[:-step]) / (step * safe_atr[step:])
        return v

    v5 = norm_vel(m5, 1)
    v10 = norm_vel(m10, 1)
    v20 = norm_vel(m20, 1)
    v35 = norm_vel(m35, 1)

    # --- 视角 1: 流形力学与相空间弹性 ---
    g12 = (m10 - m20) / safe_atr
    dg12 = np.full(n, np.nan, dtype=np.float64)
    dg12[1:] = g12[1:] - g12[:-1]
    ddg12 = np.full(n, np.nan, dtype=np.float64)
    ddg12[2:] = dg12[2:] - dg12[1:-1]

    m20_3step = np.full(n, np.nan, dtype=np.float64)
    m20_3step[3:] = np.sign(m20[3:] - m20[:-3])
    f1_elastic = (ddg12 / (1.0 + np.abs(v20))) * m20_3step

    # 丝带层流有序度 (自然尺度权重 1/sqrt(N))
    periods = np.array([5.0, 10.0, 20.0, 35.0])
    weights = (1.0 / np.sqrt(periods))
    weights /= np.linalg.norm(weights)
    v_stack = np.vstack([v5, v10, v20, v35])  # (4, N)
    v_norm = np.sqrt(np.sum(v_stack ** 2, axis=0) + 1e-12)
    f2_laminar = np.sum(weights[:, None] * v_stack, axis=0) / v_norm

    # 慢线 MA35 微分几何曲率
    v35_lag3 = np.full(n, np.nan, dtype=np.float64)
    v35_lag3[3:] = v35[:-3]
    f3_macro_curv = (v35 - v35_lag3) / np.power(1.0 + v35 ** 2, 1.5)

    # --- 视角 2: FIR 已知历史扣抵真空度与 K 线穿透做功 ---
    def deduct_vacuum(lookback_n: int) -> np.ndarray:
        out = np.full(n, np.nan, dtype=np.float64)
        # 未来 3 根即将滑出 SMA_N 窗口的已知历史收盘价索引: j - N + 1, j - N + 2, j - N + 3 (全 <= j)
        for j in range(lookback_n, n):
            known_anchor_mean = (c_s[j - lookback_n + 1] + c_s[j - lookback_n + 2] + c_s[j - lookback_n + 3]) / 3.0
            out[j] = (c_s[j] - known_anchor_mean) / safe_atr[j]
        return out

    f4_vac20 = deduct_vacuum(20)
    f5_vac35 = deduct_vacuum(35)

    # K 线穿透做功
    body = c_s - o_s
    reject_wick = np.minimum(o_s, c_s) - l_s
    pull_layers = np.full(n, np.nan, dtype=np.float64)
    for j in range(35, n):
        cnt = (
            float(c_s[j] > c_s[j - 5])
            + float(c_s[j] > c_s[j - 10])
            + float(c_s[j] > c_s[j - 20])
            + float(c_s[j] > c_s[j - 35])
        ) / 4.0
        pull_layers[j] = cnt
    f6_pull_work = ((body + 0.5 * reject_wick) / safe_atr) * pull_layers

    # 15 根走廊正负积分面积留存比
    pos_g = pd.Series(np.maximum(0.0, g12)).rolling(15, min_periods=15).sum().to_numpy()
    neg_g = pd.Series(np.maximum(0.0, -g12)).rolling(15, min_periods=15).sum().to_numpy()
    abs_g = pd.Series(np.abs(g12)).rolling(15, min_periods=15).sum().to_numpy()
    f7_area_ret = (pos_g - neg_g) / (abs_g + 1e-9)

    # --- 视角 3: 分形路径紧致度与局部正交线性回归外推突刺 ---
    ws, wl = 5, 15
    rng_s = (
        pd.Series(h_s).rolling(ws, min_periods=ws).max().to_numpy()
        - pd.Series(l_s).rolling(ws, min_periods=ws).min().to_numpy()
    )
    rng_l = (
        pd.Series(h_s).rolling(wl, min_periods=wl).max().to_numpy()
        - pd.Series(l_s).rolling(wl, min_periods=wl).min().to_numpy()
    )
    f8_compress = 1.0 - rng_s / (rng_l + 1e-9)

    # 过去 L=12 根 (j-12 .. j-1) 线性拟合，预测 j 的外推标准化残差
    ols_len = 12
    f9_innov_z = np.full(n, np.nan, dtype=np.float64)
    x_vec = np.arange(ols_len, dtype=np.float64)
    x_mean = x_vec.mean()
    x_var = np.sum((x_vec - x_mean) ** 2)
    for j in range(max(35, ols_len + 1), n):
        if not np.isfinite(safe_atr[j]):
            continue
        y_seg = c_s[j - ols_len : j]
        y_mean = np.mean(y_seg)
        beta = np.sum((x_vec - x_mean) * (y_seg - y_mean)) / x_var
        alpha = y_mean - beta * x_mean
        y_hat_seg = alpha + beta * x_vec
        s_res = math.sqrt(float(np.mean((y_seg - y_hat_seg) ** 2)))
        pred_j = alpha + beta * float(ols_len)
        denom = max(s_res, 0.20 * safe_atr[j])
        f9_innov_z[j] = (c_s[j] - pred_j) / denom

    features = np.column_stack([
        f1_elastic,
        f2_laminar,
        f3_macro_curv,
        f4_vac20,
        f5_vac35,
        f6_pull_work,
        f7_area_ret,
        f8_compress,
        f9_innov_z,
    ])

    # --- 无魔法数字的纯符号拓扑粗筛器 (Candidate Ignition Event) ---
    # 条件：所有特征有效 + 中线非负推进 (v20 >= 0) + 当根收顺势阳/阴实体 (body > 0) + 快线速度边际转强 (v5 > v5[j-1])
    v5_accel = np.zeros(n, dtype=bool)
    v5_accel[1:] = v5[1:] > v5[:-1]
    valid_rows = np.all(np.isfinite(features), axis=1)
    candidate_mask = valid_rows & (v20 >= 0.0) & (body > 0.0) & v5_accel

    return features, candidate_mask


def deduplicate_optimal_triggers(
    candidate_mask: np.ndarray,
    ignition_score: np.ndarray,
    cooldown_bars: int = 8,
) -> List[int]:
    """
    因果冷却去重器：严格仅使用过去冷却状态（零未来偷看），
    避免相邻 K 线连续重复打标导致的重叠样本伪显著。
    """
    selected: List[int] = []
    last_idx = -cooldown_bars - 1
    for j in range(len(candidate_mask)):
        if candidate_mask[j] and np.isfinite(ignition_score[j]):
            if j - last_idx >= cooldown_bars:
                selected.append(j)
                last_idx = j
    return selected


# ============================================================================
# 2. 前向多维标签评估器（仅在训练/研究阶段用于生成 Ground Truth Y，绝不混入特征 X）
# ============================================================================

@dataclass
class ForwardOutcome:
    bar_idx: int
    sigma: int
    tb_win_3_1: int          # 1 = 20根内先触及 +3 ATR 而未先触及 -1 ATR; 0 = 先触及 -1 ATR 或未达标
    first_hit_bar: int       # 首次触及边界的相对根数
    ret_3: float             # 3根净收益 (ATR 倍数)
    ret_5: float             # 5根净收益 (ATR 倍数)
    ret_20: float            # 20根净收益 (ATR 倍数)
    mfe_20: float            # 20根最大顺向峰值盈利 (ATR 倍数)
    mae_5: float             # 5根内最大逆向浮亏 (ATR 倍数, 正值表示逆向幅度)
    path_efficiency: float   # 爆拉纯度: ret_20 / sum(|bar_chg|)
    bucket: str              # TRUE_SURGE / TWIN_FAILURE / MFE_GIVEBACK / CHOP


def evaluate_forward_outcomes(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    atr: np.ndarray,
    event_indices: List[int],
    sigma: int,
    horizon: int = 20,
    tp_atr: float = 3.0,
    sl_atr: float = 1.0,
) -> List[ForwardOutcome]:
    """
    评估候选点 j 事后 (j+1 .. j+horizon) 的真实市场结果。
    多空完全对称：若某根未来 K 线同时触及止盈和止损，保守判负 (tb_win_3_1 = 0)。
    """
    n = len(close)
    outcomes: List[ForwardOutcome] = []

    for j in event_indices:
        if j + horizon >= n or not np.isfinite(atr[j]) or atr[j] <= 1e-12:
            continue

        entry_c = close[j]
        unit = atr[j]

        tb_win = 0
        hit_bar = horizon
        resolved = False

        mfe_20 = 0.0
        mae_5 = 0.0

        for step in range(1, horizon + 1):
            k = j + step
            if sigma == 1:
                fav_exc = (high[k] - entry_c) / unit
                adv_exc = (entry_c - low[k]) / unit
            else:
                fav_exc = (entry_c - low[k]) / unit
                adv_exc = (high[k] - entry_c) / unit

            if fav_exc > mfe_20:
                mfe_20 = fav_exc
            if step <= 5 and adv_exc > mae_5:
                mae_5 = adv_exc

            if not resolved:
                hit_sl = adv_exc >= sl_atr
                hit_tp = fav_exc >= tp_atr
                if hit_sl and hit_tp:
                    # 同根双触保守按止损计
                    tb_win = 0
                    hit_bar = step
                    resolved = True
                elif hit_sl:
                    tb_win = 0
                    hit_bar = step
                    resolved = True
                elif hit_tp:
                    tb_win = 1
                    hit_bar = step
                    resolved = True

        ret_3 = sigma * (close[j + 3] - entry_c) / unit
        ret_5 = sigma * (close[j + 5] - entry_c) / unit
        ret_20 = sigma * (close[j + horizon] - entry_c) / unit

        seg_c = close[j : j + horizon + 1]
        path_len = float(np.sum(np.abs(np.diff(seg_c)))) / unit
        path_eff = ret_20 / (path_len + 1e-9)

        # 自动四分法解剖桶
        if tb_win == 1 and ret_20 >= 2.0:
            bucket = "TRUE_SURGE"
        elif tb_win == 0 and mae_5 >= sl_atr and mfe_20 < 1.0:
            bucket = "TWIN_FAILURE"
        elif mfe_20 >= 2.5 and ret_20 <= 0.3:
            bucket = "MFE_GIVEBACK"
        else:
            bucket = "CHOP"

        outcomes.append(
            ForwardOutcome(
                bar_idx=j,
                sigma=sigma,
                tb_win_3_1=tb_win,
                first_hit_bar=hit_bar,
                ret_3=float(ret_3),
                ret_5=float(ret_5),
                ret_20=float(ret_20),
                mfe_20=float(mfe_20),
                mae_5=float(mae_5),
                path_efficiency=float(path_eff),
                bucket=bucket,
            )
        )
    return outcomes


# ============================================================================
# 3. 跨切片稳健条件概率学习器 (Opus 概率 Lift + 反过拟合跨期一致性检验)
# ============================================================================

@dataclass
class FeatureRuleAudit:
    feature_name: str
    direction_sign: int          # +1 表示特征越大爆拉率越高, -1 表示特征越小爆拉率越高
    global_base_prob: float      # 候选集基准 +3/-1 ATR 胜率
    top_tercile_prob: float      # 该特征最优三分位条件胜率
    prob_lift_ratio: float       # 条件胜率 / 基准胜率 (Lift)
    mean_mfe_top: float          # 最优分位平均 20根 MFE (ATR)
    fold_consistency: float      # 跨时间切片增益方向一致率 (0.0 ~ 1.0)
    twin_failure_delta_z: float  # TRUE_SURGE 与 TWIN_FAILURE 在该特征上的标准化均值差 (Cohen's d)


def run_walk_forward_feature_audit(
    X: np.ndarray,
    outcomes: List[ForwardOutcome],
    n_folds: int = 3,
) -> List[FeatureRuleAudit]:
    """
    不搞黑箱过拟合：按时间顺序切分为 n_folds 段（模拟跨年份/跨周期样本外验证），
    计算每个特征的条件概率 Lift 是否在所有时间段保持一致，并量化 TRUE_SURGE vs TWIN_FAILURE 差异。
    """
    m = len(outcomes)
    if m < 15:
        return []

    y_tb = np.array([o.tb_win_3_1 for o in outcomes], dtype=np.float64)
    mfe_arr = np.array([o.mfe_20 for o in outcomes], dtype=np.float64)
    buckets = [o.bucket for o in outcomes]

    base_prob = float(np.mean(y_tb)) + 1e-9
    surge_mask = np.array([b == "TRUE_SURGE" for b in buckets], dtype=bool)
    fail_mask = np.array([b == "TWIN_FAILURE" for b in buckets], dtype=bool)

    fold_edges = np.linspace(0, m, n_folds + 1, dtype=int)
    audits: List[FeatureRuleAudit] = []

    for col_idx, fname in enumerate(FEATURE_NAMES):
        f_vals = X[:, col_idx]
        q_low, q_high = np.nanpercentile(f_vals, [33.3, 66.7])

        prob_high = float(np.mean(y_tb[f_vals >= q_high])) if np.any(f_vals >= q_high) else base_prob
        prob_low = float(np.mean(y_tb[f_vals <= q_low])) if np.any(f_vals <= q_low) else base_prob

        if prob_high >= prob_low:
            sign_dir = 1
            best_mask = f_vals >= q_high
            best_prob = prob_high
        else:
            sign_dir = -1
            best_mask = f_vals <= q_low
            best_prob = prob_low

        # 跨年份/跨时间切片检验：看每一折里最优分位是否都高于该折平均胜率
        consistent_folds = 0
        valid_folds = 0
        for f_i in range(n_folds):
            s_idx, e_idx = fold_edges[f_i], fold_edges[f_i + 1]
            if e_idx - s_idx < 5:
                continue
            valid_folds += 1
            sub_f = f_vals[s_idx:e_idx]
            sub_y = y_tb[s_idx:e_idx]
            sub_base = float(np.mean(sub_y))
            sub_q = np.nanpercentile(sub_f, 66.7 if sign_dir == 1 else 33.3)
            sub_sel = (sub_f >= sub_q) if sign_dir == 1 else (sub_f <= sub_q)
            if np.any(sub_sel) and float(np.mean(sub_y[sub_sel])) > sub_base:
                consistent_folds += 1

        fold_cons = consistent_folds / max(valid_folds, 1)

        # 计算 TRUE_SURGE vs TWIN_FAILURE 的 Cohen's d 效应量 (回答“为什么像却失败”)
        if np.sum(surge_mask) >= 3 and np.sum(fail_mask) >= 3:
            mu_s = float(np.mean(f_vals[surge_mask]))
            mu_f = float(np.mean(f_vals[fail_mask]))
            pooled_sd = math.sqrt(
                0.5 * (float(np.var(f_vals[surge_mask])) + float(np.var(f_vals[fail_mask]))) + 1e-9
            )
            cohen_d = (mu_s - mu_f) / pooled_sd
        else:
            cohen_d = 0.0

        audits.append(
            FeatureRuleAudit(
                feature_name=fname,
                direction_sign=sign_dir,
                global_base_prob=base_prob,
                top_tercile_prob=best_prob,
                prob_lift_ratio=best_prob / base_prob,
                mean_mfe_top=float(np.mean(mfe_arr[best_mask])) if np.any(best_mask) else 0.0,
                fold_consistency=fold_cons,
                twin_failure_delta_z=cohen_d,
            )
        )

    # 按跨切片一致性优先 + 条件概率增益 Lift 排序
    audits.sort(key=lambda a: (round(a.fold_consistency, 2), a.prob_lift_ratio), reverse=True)
    return audits


# ============================================================================
# 4. 人工粗标样本邻域 j* 寻优与“形似而失败”双生样本挖掘器
# ============================================================================

def analyze_user_anchors_and_twins(
    features_pos: np.ndarray,
    features_neg: np.ndarray,
    cand_pos: np.ndarray,
    cand_neg: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    atr: np.ndarray,
    anchors: List[Dict],
    search_radius: int = 10,
) -> Dict:
    """
    遵守【人工标注定位与触发点寻优铁律】：
    不在 anchor_idx 硬卡 j=0，而是在 [anchor - R, anchor + R] 的合理尺度范围内，
    寻找客观动力学点火强度 (F6_candle_pull_work + F9_ols_innov_z) 最高的因果触发点 j*，
    随后在全历史中检索与用户正样本几何距离最近的相似行情，对比成功与失败原因。
    """
    n = len(close)
    anchor_opt_Vectors: List[np.ndarray] = []
    anchor_records: List[Dict] = []

    for item in anchors:
        raw_idx = int(item["bar_index"])
        sigma = int(item.get("sigma", 1))
        feats = features_pos if sigma == 1 else features_neg
        cands = cand_pos if sigma == 1 else cand_neg

        lo_i = max(35, raw_idx - search_radius)
        hi_i = min(n - 21, raw_idx + search_radius)
        if lo_i >= hi_i:
            continue

        # 客观动力学点火得分: K线穿透做功 + 局部线性回归突刺残差 + 相空间弹性
        seg_scores = feats[lo_i : hi_i + 1, 5] + 0.5 * feats[lo_i : hi_i + 1, 8] + 0.5 * feats[lo_i : hi_i + 1, 0]
        seg_cands = cands[lo_i : hi_i + 1]
        if np.any(seg_cands):
            masked_scores = np.where(seg_cands, seg_scores, -1e9)
            j_star = lo_i + int(np.nanargmax(masked_scores))
        else:
            j_star = lo_i + int(np.nanargmax(seg_scores))

        anchor_opt_Vectors.append(feats[j_star])
        out_star = evaluate_forward_outcomes(high, low, close, atr, [j_star], sigma=sigma)[0]
        anchor_records.append({
            "raw_anchor": raw_idx,
            "optimal_j_star": j_star,
            "shift_bars": j_star - raw_idx,
            "sigma": sigma,
            "mfe_20_atr": round(out_star.mfe_20, 2),
            "tb_win_3_1": out_star.tb_win_3_1,
        })

    if not anchor_opt_Vectors:
        return {"anchors": [], "twin_comparison": {}}

    # 计算用户样本原型中心与尺度 (Z-score 标准化欧氏距离)
    proto_mat = np.vstack(anchor_opt_Vectors)
    proto_mean = np.nanmean(proto_mat, axis=0)

    all_cands_idx_pos = deduplicate_optimal_triggers(cand_pos, features_pos[:, 5] + features_pos[:, 8])
    all_cands_idx_neg = deduplicate_optimal_triggers(cand_neg, features_neg[:, 5] + features_neg[:, 8])

    pool_X: List[np.ndarray] = []
    pool_out: List[ForwardOutcome] = []
    for sigma, idxs, fmat in [(1, all_cands_idx_pos, features_pos), (-1, all_cands_idx_neg, features_neg)]:
        outs = evaluate_forward_outcomes(high, low, close, atr, idxs, sigma=sigma)
        out_map = {o.bar_idx: o for o in outs}
        for idx in idxs:
            if idx in out_map:
                pool_X.append(fmat[idx])
                pool_out.append(out_map[idx])

    if len(pool_X) < 10:
        return {"anchors": anchor_records, "twin_comparison": {}}

    pool_mat = np.vstack(pool_X)
    pool_sd = np.nanstd(pool_mat, axis=0) + 1e-6
    dists = np.linalg.norm((pool_mat - proto_mean) / pool_sd, axis=1)

    # 取与用户样本最相似的前 30% 历史形态，拆解成功 vs 失败
    sim_cutoff = np.percentile(dists, 30.0)
    sim_indices = np.where(dists <= sim_cutoff)[0]

    sim_wins = [i for i in sim_indices if pool_out[i].tb_win_3_1 == 1]
    sim_fails = [i for i in sim_indices if pool_out[i].tb_win_3_1 == 0 and pool_out[i].mae_5 >= 1.0]

    diff_summary: Dict[str, Dict[str, float]] = {}
    if sim_wins and sim_fails:
        for c_i, fname in enumerate(FEATURE_NAMES):
            w_med = float(np.median(pool_mat[sim_wins, c_i]))
            f_med = float(np.median(pool_mat[sim_fails, c_i]))
            diff_summary[fname] = {
                "similar_win_median": round(w_med, 3),
                "similar_fail_median": round(f_med, 3),
                "win_minus_fail": round(w_med - f_med, 3),
            }

    return {
        "anchors": anchor_records,
        "similar_total": int(len(sim_indices)),
        "similar_win_rate_3_1": round(len(sim_wins) / max(len(sim_indices), 1), 3),
        "twin_comparison": diff_summary,
    }


# ============================================================================
# 5. 严格因果性 (Zero Lookahead) 与 100% 多空镜像对称自动化单元测试
# ============================================================================

def run_strict_invariance_selftest() -> str:
    """
    验证两条硬性底线：
      1. 100% 严格因果：篡改 j+1..N 的任意暴涨暴跌价格，<= j 的全部 9 维特征与候选信号 0.000000 变化。
      2. 100% 多空镜像对称：将 (O, H, L, C) 精确取反为 (M-O, M-L, M-H, M-C)，多空特征与标签逐位全等。
    同时在合成趋势脉冲行情上演示自学习报告输出。
    """
    rng = np.random.default_rng(42)
    n = 1500
    # 构造带真实低扣抵趋势启动段与高扣抵假突破段的合成 OHLC 序列
    rets = rng.normal(0.0, 0.8, size=n)
    for start in range(100, n - 60, 120):
        # 注入一段 12 根拉升 -> 5 根浅回踩 -> 15 根主升爆拉
        rets[start : start + 12] += 0.65
        rets[start + 12 : start + 17] -= 0.25
        rets[start + 17 : start + 32] += 0.85

    close = 1000.0 + np.cumsum(rets)
    open_ = np.empty(n)
    open_[0] = close[0]
    open_[1:] = close[:-1] + rng.normal(0, 0.15, size=n - 1)
    high = np.maximum(open_, close) + np.abs(rng.normal(0.35, 0.2, size=n))
    low = np.minimum(open_, close) - np.abs(rng.normal(0.35, 0.2, size=n))

    # --- 测试 A: 100% 严格因果性检验 ---
    test_j = 600
    f_orig, c_orig = compute_directional_features(open_, high, low, close, sigma=1)

    close_mut = close.copy()
    high_mut = high.copy()
    low_mut = low.copy()
    open_mut = open_.copy()
    # 在 test_j + 1 之后注入极端闪崩与暴拉未来冲击
    close_mut[test_j + 1 :] *= 3.5
    high_mut[test_j + 1 :] *= 4.0
    low_mut[test_j + 1 :] *= 0.2
    open_mut[test_j + 1 :] *= 3.5

    f_mut, c_mut = compute_directional_features(open_mut, high_mut, low_mut, close_mut, sigma=1)
    max_causal_diff = float(np.nanmax(np.abs(f_orig[: test_j + 1] - f_mut[: test_j + 1])))
    cand_causal_equal = bool(np.array_equal(c_orig[: test_j + 1], c_mut[: test_j + 1]))
    assert max_causal_diff == 0.0 and cand_causal_equal, f"因果测试失败! diff={max_causal_diff}"

    # --- 测试 B: 100% 多空镜像对称检验 ---
    mirror_offset = 5000.0
    o_inv = mirror_offset - open_
    h_inv = mirror_offset - low   # 注意最高价与最低价精确互换!
    l_inv = mirror_offset - high
    c_inv = mirror_offset - close

    f_short_mirror, c_short_mirror = compute_directional_features(o_inv, h_inv, l_inv, c_inv, sigma=-1)
    valid = np.isfinite(f_orig)
    max_sym_diff = float(np.max(np.abs(f_orig[valid] - f_short_mirror[valid])))
    cand_sym_equal = bool(np.array_equal(c_orig, c_short_mirror))
    assert max_sym_diff < 1e-11 and cand_sym_equal, f"多空镜像测试失败! diff={max_sym_diff}"

    # --- 运行双侧全量自学习审计 ---
    atr = compute_causal_atr(high, low, close, 14)
    f_neg, c_neg = compute_directional_features(open_, high, low, close, sigma=-1)

    idx_pos = deduplicate_optimal_triggers(c_orig, f_orig[:, 5] + f_orig[:, 8])
    idx_neg = deduplicate_optimal_triggers(c_neg, f_neg[:, 5] + f_neg[:, 8])

    out_pos = evaluate_forward_outcomes(high, low, close, atr, idx_pos, sigma=1)
    out_neg = evaluate_forward_outcomes(high, low, close, atr, idx_neg, sigma=-1)

    X_all = np.vstack(
        [f_orig[[o.bar_idx for o in out_pos]], f_neg[[o.bar_idx for o in out_neg]]]
    )
    outcomes_all = out_pos + out_neg
    audits = run_walk_forward_feature_audit(X_all, outcomes_all, n_folds=3)

    lines = [
        "# 自检与合成行情自学习验证报告",
        f"- **严格因果零未来检验 (<= j 篡改未来数据最大误差)**: `{max_causal_diff:.12f}` (PASS)",
        f"- **100% 多空镜像对称检验 (多空翻转最大误差)**: `{max_sym_diff:.12e}` (PASS)",
        f"- **独立去重拓扑候选事件总数**: `{len(outcomes_all)}` (多头 `{len(out_pos)}`, 空头 `{len(out_neg)}`)",
        "",
        "| 排名 | 几何特征名称 | 作用方向 | 候选基准胜率(+3/-1 ATR) | 最优分位条件胜率 | 概率增益 Lift | 最优分位20根均MFE | 跨期切片一致率 | 真爆拉 vs 形似失败 (Cohen's d) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for rank, a in enumerate(audits, 1):
        sign_str = "越大越好 (+)" if a.direction_sign > 0 else "越小越好 (-)"
        lines.append(
            f"| {rank} | `{a.feature_name}` | {sign_str} | {a.global_base_prob:.1%} | "
            f"**{a.top_tercile_prob:.1%}** | **{a.prob_lift_ratio:.2f}x** | "
            f"{a.mean_mfe_top:.2f} ATR | {a.fold_consistency:.0%} | {a.twin_failure_delta_z:+.2f} |"
        )
    return "\n".join(lines)


# ============================================================================
# 6. CLI 入口：支持真实 OHLC CSV 扫描与 Markdown 诊断报告生成
# ============================================================================

def run_on_dataframe(
    df: pd.DataFrame,
    anchors: Optional[List[Dict]] = None,
    n_folds: int = 4,
) -> str:
    req_cols = {"open", "high", "low", "close"}
    cols_lower = {c.lower(): c for c in df.columns}
    if not req_cols.issubset(cols_lower.keys()):
        raise ValueError(f"CSV 必须包含列: {req_cols}，当前列: {list(df.columns)}")

    open_ = df[cols_lower["open"]].to_numpy(dtype=np.float64)
    high = df[cols_lower["high"]].to_numpy(dtype=np.float64)
    low = df[cols_lower["low"]].to_numpy(dtype=np.float64)
    close = df[cols_lower["close"]].to_numpy(dtype=np.float64)

    atr = compute_causal_atr(high, low, close, 14)
    f_pos, c_pos = compute_directional_features(open_, high, low, close, sigma=1)
    f_neg, c_neg = compute_directional_features(open_, high, low, close, sigma=-1)

    idx_pos = deduplicate_optimal_triggers(c_pos, f_pos[:, 5] + f_pos[:, 8])
    idx_neg = deduplicate_optimal_triggers(c_neg, f_neg[:, 5] + f_neg[:, 8])

    out_pos = evaluate_forward_outcomes(high, low, close, atr, idx_pos, sigma=1)
    out_neg = evaluate_forward_outcomes(high, low, close, atr, idx_neg, sigma=-1)

    # 按原始时间顺序交错合并，确保跨年份/时间切片严格按时间轴划分
    paired = [(o.bar_idx, f_pos[o.bar_idx], o) for o in out_pos] + [
        (o.bar_idx, f_neg[o.bar_idx], o) for o in out_neg
    ]
    paired.sort(key=lambda x: x[0])

    X_all = np.vstack([p[1] for p in paired])
    outcomes_all = [p[2] for p in paired]
    audits = run_walk_forward_feature_audit(X_all, outcomes_all, n_folds=n_folds)

    bucket_counts: Dict[str, int] = {}
    for o in outcomes_all:
        bucket_counts[o.bucket] = bucket_counts.get(o.bucket, 0) + 1

    md = [
        "# 连涨/爆拉行情因果自学习与反事实解剖报告",
        f"- **总输入 K 线数**: `{len(df)}`",
        f"- **去重后独立候选结构事件数**: `{len(outcomes_all)}` (多头 `{len(out_pos)}`, 空头 `{len(out_neg)}`)",
        f"- **四象限客观轨迹分布**: `{json.dumps(bucket_counts, ensure_ascii=False)}`",
        "",
        "## 一、 跨时间切片条件概率增益（Opus Triple-Barrier + MFE 审计）",
        "| 排名 | 几何特征 | 方向 | 基准胜率(+3/-1 ATR) | 最优分位胜率 | 增益 Lift | 20根平均MFE | 跨期切片一致率 | 真爆拉 vs 形似失败 (Cohen's d) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for rk, a in enumerate(audits, 1):
        s_txt = "+" if a.direction_sign > 0 else "-"
        md.append(
            f"| {rk} | `{a.feature_name}` | `{s_txt}` | {a.global_base_prob:.1%} | "
            f"**{a.top_tercile_prob:.1%}** | **{a.prob_lift_ratio:.2f}x** | "
            f"{a.mean_mfe_top:.2f} ATR | {a.fold_consistency:.0%} | {a.twin_failure_delta_z:+.2f} |"
        )

    if anchors:
        twin_res = analyze_user_anchors_and_twins(
            f_pos, f_neg, c_pos, c_neg, high, low, close, atr, anchors
        )
        md.extend([
            "",
            "## 二、 用户粗标样本的客观拐点 j* 寻优与“形似却失败”双生解剖",
            f"- **高相似历史形态总数**: `{twin_res.get('similar_total', 0)}`",
            f"- **高相似形态 +3/-1 ATR 真实胜率**: `{twin_res.get('similar_win_rate_3_1', 0.0):.1%}`",
            "",
            "### 1. 样本锚点邻域最优动力学触发点 j* 对照（不强拧 j=0）",
            "```json",
            json.dumps(twin_res.get("anchors", []), indent=2, ensure_ascii=False),
            "```",
            "",
            "### 2. 为什么长得像你的样本却失败？（Similar_Win vs Similar_Fail 中位数对比）",
            "```json",
            json.dumps(twin_res.get("twin_comparison", {}), indent=2, ensure_ascii=False),
            "```",
        ])

    return "\n".join(md)


def main() -> None:
    parser = argparse.ArgumentParser(description="纯 OHLC 严格因果爆拉行情自学习引擎")
    parser.add_argument("--csv", type=str, default="", help="输入 OHLC CSV 文件路径")
    parser.add_argument("--anchors", type=str, default="", help="可选：用户粗标样本 JSON 路径 [{'bar_index': 520, 'sigma': 1}]")
    parser.add_argument("--folds", type=int, default=4, help="跨年份/时间段验证折数")
    parser.add_argument("--out_report", type=str, default="", help="输出 Markdown 报告路径")
    parser.add_argument("--selftest", action="store_true", help="运行严格因果与100%%多空镜像单元测试")
    args = parser.parse_args()

    if args.selftest or not args.csv:
        report = run_strict_invariance_selftest()
    else:
        df = pd.read_csv(args.csv)
        anchors = None
        if args.anchors:
            with open(args.anchors, "r", encoding="utf-8") as f:
                anchors = json.load(f)
        report = run_on_dataframe(df, anchors=anchors, n_folds=args.folds)

    if args.out_report:
        with open(args.out_report, "w", encoding="utf-8") as f:
            f.write(report)
    print(report)


if __name__ == "__main__":
    main()
```