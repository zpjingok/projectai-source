# `scurve_tier_routed_exit / v1` 公式与边界说明

## 1. 设计目标与连续棒序坐标规范（D-72 / D-75）
为进化版 S-Curve 双核结构（[`scurve_evolved_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/scurve_evolved_v2.py)）提供独立解耦的离场执行器：
- **平移镜像坐标系**：令 $p_0 = C_0$，多头方向取 $(O^{(0)}, H^{(0)}, L^{(0)}, C^{(0)}) = (O-p_0, H-p_0, L-p_0, C-p_0)$，空头方向取 $(p_0-O, p_0-L, p_0-H, p_0-C)$。全部信号/止损/均线比较在该平移坐标下执行，保证仿射镜像（$P \mapsto K - P$）零误差与同模拟路径下未触发离场变体的交易（`Unarmed`）严格 `0.000000R` 零改动。
- **零自然时间参数**：`D-75` 全连续棒序；仅 `D-57` 计费公式用开平仓 UTC 日期判别日内/隔夜费率。

## 2. 共享变量定义
- $\text{ATR}_{14, i} = \text{SMA}(\text{TR}, 14)_i$，$\text{ATR}_{\text{eff}, i} = \text{ATR}_{14, i-1}$（与 `Run 123/156/196/225` 离场口径严格对齐）。
- 均线：$\text{MA}_{p, i} = \text{SMA}(C^{(0)}, p)_i$，$p \in \{5, 10, 20, 35\}$（取决于对应尺度的 $(f, m)$）。
- 无量纲尺度归一化斜率：
  $$u_{\text{tilde}, p}(i) = \frac{\text{MA}_{p, i} - \text{MA}_{p, i-1}}{\text{ATR}_{\text{eff}, i}} \cdot \sqrt{p}$$
- 价格与 $\text{MA}_{10}$ 乖离距离：$d_{c,10}(i) = (C^{(0)}_i - \text{MA}_{10, i}) / \text{ATR}_{\text{eff}, i}$。
- 持仓中截至第 $i$ 根的顺向最大浮盈：$F_{\max, i} = \max_{j < u \le i} (H^{(0)}_u - C^{(0)}_j)$；持仓棒数 $b = i - j_{\text{entry}}$。

## 3. 离场策略公式汇总

### 3.1 `Base`
标准 `Wait3R_No48`（$F_{\max, i} \ge 3R$ 后挂 $\max(\text{SL}, C^{(0)}_j + F_{\max,i} - 3\cdot\text{ATR}_{\text{eff}, i})$ 吊灯）或 `StepBE_No48`（先 $1.4R \to -0.35R$、$2.0R \to \text{BE}_{\text{net}} = C^{(0)}_j + \max(0.15R, 2\,\text{tick})$ 再叠 $3R$ 吊灯）。

### 3.2 长趋势末端 `MA10` 失速背离离场（针对 `Gold_Core_A_IT`，源自 `S-0746 IM 3m`）
定义持仓期内峰值斜率 $\hat{u}_{10}(i) = \max_{j < u \le i} u_{\text{tilde}, 10}(u)$、$\hat{u}_{20}(i) = \max_{j < u \le i} u_{\text{tilde}, 20}(u)$：
1. **失速锁存 (`stalled_ma10`)**：仅在成熟盈利趋势中臂合：
   $$b \ge 20 \ \land\ F_{\max, i} \ge 3.0 R \ \land\ \hat{u}_{10}(i) \ge 1.25 \ \land\ u_{\text{tilde}, 10}(i) \le 0.35 \cdot \hat{u}_{10}(i)$$
   锁存该时刻参考高点 $F_{\text{stall}} = F_{\max, i}$（`had_policy_armed = True`）。若随后出现 $u_{\text{tilde}, 10}(i) \ge 0.75 \cdot \hat{u}_{10}(i)$，表明 `MA10` 重新加速跟上，自动解除锁存（`stalled_ma10 = False`）。
2. **背离触发 (`div_hit`)**：在 `stalled_ma10 == True` 时，价格再创失速后新高但均线跟不上且加速衰减：
   $$F_{\max, i} > F_{\text{stall}} \ \land\ d_{c,10}(i) \ge 0.80 \ \land\ (C^{(0)}_i - C^{(0)}_j > \text{cost}_{2t}) \ \land\ u_{\text{tilde}, 10}(i) < 0.60\,\hat{u}_{10}(i) \ \land\ u_{\text{tilde}, 10}(i) \le u_{\text{tilde}, 10}(i-1) \ \land\ u_{\text{tilde}, 20}(i) < \hat{u}_{20}(i)$$
   - **`SD1_StallDiv_Close`**：收盘市价平仓（`ma10_stall_div_tp`）。在 `S-0746 IM 3m` 中：`13:48` $\hat{u}_{10}=1.80$ → `14:24` ($b=29$) `ut10=0.55` 锁存 → `14:51` ($b=38$) 价格探低至 `5347.7`、`dc10=+1.45` 而 `ut10` 由 `0.86 -> 0.41` 触发精准平仓，完整避开次日 `09:30` 跳空。
   - **`SD2_StallDiv_Ratchet`**：不市价平仓，将止损棘轮上移至 $\max(\text{BE}_{\text{net}}, \min(L^{(0)}_{i-1}, L^{(0)}_i) - 2\,\text{tick})$（仅当 $< C^{(0)}_i$ 时）。

- **白话解释**：大波段走得太长（至少 20 根以上且曾赚到 `3R+`、`MA10` 一度急走 `>=1.25`），随后 `MA10` 明显失速扁平，若价格再猛拉一段却发现 `MA10` 斜率继续掉头且 `MA20` 也未回巅峰，说明动能和主载体彻底背离，锁利润或市价落袋。
- **什么时候会判错**：极端陡直逼空/急跌中出现短暂停顿后再加速，若 `MA10` 短暂跌到 `35%` 峰值后立刻拐头却未触发自解锁前的那一根 K 刚好出新低，可能提前在 `SD1` 平掉或被 `SD2` 扫出；因此必须经过 Gate 3 `Top 5%` 肥尾留存 (`>=95%`) 检验。

### 3.3 `Tier_B` 首浪反转 10 棒停滞/快收离场（针对 `Tier_B_EarlyWave1`, `n_ma_pos <= 6`）
Gate 2（`F-171`）发现 `Tier_B` 信号入场后 `10 -> 20` 棒净增量仅 `r20-10 = +0.0103 ATR`，即反抽首浪常在 10 根左右撞到外围均线阻力停滞。令 $(f, m)$ 为信号自身尺度（`5/10` 或 `10/20`）：
- **`TB1_Bar10_StallClose`**：当 $b \ge 10$ 且主控中线斜率 $u_{\text{tilde}, m}(i) < 0.35$（`had_policy_armed = True`）：
  - 若 $(C^{(0)}_i - C^{(0)}_j > \text{cost}_{2t}) \land C^{(0)}_i < \text{MA}_{f, i}$（收盘跌破快线且净利），收盘平仓；
  - 否则若 $F_{\max, i} \ge 1.0 R$，将止损提至 $\text{BE}_{\text{net}}$。
- **`TB1r_Bar10_StallRatchet`**：仅在 $b \ge 10 \land u_{\text{tilde}, m}(i) < 0.35 \land F_{\max, i} \ge 1.0R$ 时将止损棘轮提至 $\max(\text{BE}_{\text{net}}, \min(L^{(0)}_{i-1}, L^{(0)}_i) - 2\,\text{tick})$，保留偶发脱壳走成大趋势的单子（如 `S-0584 +10.80R`）。
- **`TB3_Fixed10_Ctrl`**：对照用的无条件第 10 根强平（预期误杀肥尾）。

## 4. 未入选数学刻画（按宪法记入档案）
- **`SD3_SpreadLeadLagDiv`（双线间距领滞背离）**：以 $g_{5,10} = (\text{MA}_{10} - \text{MA}_5)/\text{ATR}$ 在二段新高时扩大但 `ut_10` 下降为触发条件。**未选原因（反例实证）**：`S-0746` `14:51~14:57` 时 `g510` 因 `MA5` 跟随价格急跌而 `MA10` 滞后，反而单调放大（`+0.51 -> +0.82`），无法区分健康加速与 `MA10` 失速，必须直接测量 $\text{MA}_{10}$ 自身相对其持仓峰值的衰减率 $u_{\text{tilde},10}/\hat{u}_{10}$。
