# `quant_lib/regimes/turtle_soup_state` 数学公式与语义说明

> 本目录是**纯 OHLC 连续棒序海龟汤（流动性假突破收回）状态识别器**，严格遵守 `D-75`（零自然时间参数）、`p0 = c[0]` 原点平移（仿射镜像 `P' = K - P` 与缩放 `P' = alpha * P` 不变）及严格因果边界。

---

## 1. `v1.py`（单棒扫盘收回 · 历史对照基准）
- 回看窗 $L = 20$，前低/前高距今 `age >= 3`：单根刺破前低后当根收回到前低上方（$L_t < \min L_{[t-20, t)} < C_t$），持续 $12$ 棒（再破极值即废）。
- **已查明缺陷**：若价格在前低下方驻留超过 $1$ 根（如 `SSE.000852 60m 11-25 14:00 ~ 11-26 14:00` 连续 `6` 根），`prev_min` 立刻被重置导致 `age_low = 1 < 3`，**多棒扫底 100% 漏检**；且未检验前波持续度与中间是否有 S 弯中继。

---

## 2. `v2.py`（无 S 弯真空持久推演 + 多棒扫盘收回 · `V2_FORMULATIONS`）

针对反转目标方向 $d = \text{side} \in \{+1, -1\}$，记前序趋势方向 $d_{\text{prior}} = -d$：
- 令顺反转极值 $\text{fav\_ext}_j = H'_j$（$d=+1$）或 $-L'_j$（$d=-1$），顺前序极值 $\text{adv\_ext}_j = L'_j$（$d=+1$）或 $-H'_j$（$d=-1$），方向收盘 $sc_j = d \cdot C'_j$、方向开盘 $so_j = d \cdot O'_j$。

### 2.1 前序持久度 `k_persist[t]` 与运动学 S 弯中继屏蔽 `kin_s_relay`
1. `k_persist[t] = max(k20[t], k35[t])`，统计截至 $t$ 的连续满足 $d_{\text{prior}}(\text{MA}_{p}[j] - \text{MA}_{p}[j-3]) > 0$ 的棒数（$p \in \{20, 35\}$）。
2. 在棒 $m \ge 40$ 出现前序 $d_{\text{prior}}$ 方向运动学 S 弯中继当且仅当：
   - 中慢张开且向前：$d_{\text{prior}}(\text{MA}_{20} - \text{MA}_{35}) > 0.10\text{ATR}$ 连续 $6$ 棒，且 $d_{\text{prior}}\Delta_3\text{MA}_{20}(m) > 0.15\text{ATR}$；
   - 价格及快线未大破中慢：$[m-6, m]$ 始终 $d_{\text{prior}}(C' - \text{MA}_{35}) > 0$，且 $[m-8, m]$ 内 $d_{\text{prior}}(\text{MA}_{10} - \text{MA}_{20}) \ge -0.20\text{ATR}$；
   - 快线先走顺再减速回调最后重新拐回：$[m-10, m-5]$ 内曾有 $d_{\text{prior}}\Delta_3\text{MA}_{10} > 0.10\text{ATR}$，$[m-6, m-2]$ 内出现减速回落（$\min d_{\text{prior}}\Delta_3\text{MA}_{10}/\text{ATR} \le 0.10$），并在 $m$ 柱再度同向加速（$d_{\text{prior}}(\text{MA}_{10}[m] - \text{MA}_{10}[m-2]) \ge 0.30\text{ATR}$ 且 $d_{\text{prior}}(\text{MA}_{10}[m] - \text{MA}_{20}[m]) > 0$）。
   （亦可通过 `external_s_mask` 注入冻结 `scurve_evolved_v2` 做消融对照。）

### 2.2 因果 5 棒摆动锚点 $k$ 与多棒扫盘收回（跨度 $1..8$ 棒）
- 在 $k \in [\max(5, t - 45), t - 3]$ 上选取因果 5 棒局部逆势极值锚点（$k+2 \le t-1 < t$）：$A = \text{adv\_ext}_k$；
- 探测窗 `probe_start = max(k + 2, t - 8 + 1)` 之前箱沿完整：$\min sc_{[k+1, \text{probe\_start})} \ge A - 0.15\text{ATR}_{14}(t)$；
- 窗内发生浅中度刺破：$\Delta u = (A - \min \text{adv\_ext}_{[\text{probe\_start}, t]}) / \text{ATR}_{14}(t) \in (0, 2.50]$；
- 在 $t$ 柱顺势实体收回到 $A$ 上方：$sc_t > A \land sc_t > so_t \land (sc_{t-1} \le A \lor \text{adv\_ext}_t < A)$，同侧触发冷却 `6` 棒、持效窗 `12` 棒。

### 2.3 三种零补丁数学刻画（`V2_FORMULATIONS`）
| 编码名称 | 核心附加条件 | 白话含义 | 易错边界 |
| --- | --- | --- | --- |
| **`F3_MultiBarSweep_Ctrl`** | $\text{leg1\_atr} = (\max \text{fav\_ext}_{[k-35, k]} - A)/\text{ATR} \ge 2.50$（不限 S 弯与持久度） | 修复 `v1` 多棒漏检后的纯海龟汤基准 | 在强单边中频繁逆势接飞刀 |
| **`F1_NoS_VacuumSweep`** | `F3` + $\text{leg1\_atr} \ge 4.00$ + `k_persist[t-1] >= 20` + $[\max(0, t-k_{\text{persist}}), \text{probe\_start})$ 内 **`0` 次前序 S 弯中继** | ZPJ 核心假说：前波持续久且中途无 S 弯筑台，假破收回后上方真空加速 | 仅第 1 腿末尾无强锚点时可能遇二段加速续跌（如 `11-18~20`） |
| **`F2_TwoLeg_NonSTrap`** | `F1` + 锚点后冲出中间反弹锚 $B_{\text{mid}} = \max \text{fav\_ext}_{[k+1, t)} - A$ 满足 $B_{\text{mid}} \ge 1.80\text{ATR} \land B_{\text{mid}} \ge 0.20\cdot\text{leg1}$ 且刺破深 $\le 0.70 B_{\text{mid}}$ | 无 S 弯真空第 1 腿 + 急弹中间锚 + 二探多棒微破锚点收回 | 严格要求两腿形态，会放过纯单 V 尖底 |

---

## 3. `v3.py`（5 态“久走无 S → 平台蓄势(`不算`) → 突破(`突破`) → 末端反转 K(`危险`)”双向禁区状态机 · `V3_FORMULATIONS`）

在 `v2` 上根据 ZPJ 针对 `SSE.000852`（`2d 09-23~11-16` / `240m 11-13~11-26` / `15m` 两组箱内 vs 两组破位反转）的精确校准，将“无 S 久走末端”拆成严格因果 5 态，直接识别**突破后才收出的双向高危 K 线**：
对衰竭趋势方向 $d \in \{+1, -1\}$（如 $d=-1$ 表示久跌后底部危险区）：令 $xo = d C'_o, xc = d C'_c, \text{efwd} = H'$（$d=+1$）或 $-L'$（$d=-1$），$\text{eadv} = L'$（$d=+1$）或 $-H'$（$d=-1$），均线同向投影 $m_p = d \cdot \text{SMA}_p(C')$。

### 3.1 载体持久度、S 弯重置与 5 个因果状态
1. **`k_car_10_20[j]`**（快中载体持久棒数）：连续满足 $m_{10} > m_{20} \land m_{20}[j] - m_{20}[j-3] > 0$ 的棒数（只要中途走出深 S 弯就会归零，防止 `240m` 像 `v2 k35` 那样把上月旧趋势连进来）。
2. **`k_rib_20_35[j]`**（中慢大河持久棒数）与 **`s_relay[j]`**：中慢同向连续且中途出现 `>=3` 棒 `m5<=m10` 未破 `m35` 并再次同向实体重启时更新 `last_s_or_reset[j]`。
3. **5 态（`S0..S4`）**：
   - `S0_NEUTRAL_HEALTHY`：未形成久走大波（正常阶段或刚起步，如 `2d 09-23~11-16`）。
   - `S1_EXTENDED_WAVE`：已入连续久走段（`wave_amp >= 6.0 ATR`，`k >= 15`）。
   - `S2_SHELF_COILING`（**“不算”平台蓄势**）：自波段前极端锚 $k_{\text{anc}}$ 起至少 `3` 棒未破新极值且向内回抽 $\ge 1.00\text{ATR}$（如 `15m 11-20 11:00~13:45` 与 `15m 11-26 10:45~13:30`）。
   - `S3_BREAKOUT_THRUST`（**“突破”推进中**）：在 `S2` 平台（`>=3` 棒、反弹 $\ge 1.20\text{ATR}$）后用 `1..8` 棒突破 $k_{\text{anc}}$ `0.35~4.50 ATR` 且乖离达到 $\max(\text{efwd}-m_{10}) \ge 1.00\text{ATR} \land \max(\text{efwd}-m_{20}) \ge 1.85\text{ATR}$。
   - `S4_DANGER_CLIMAX_REV`（**“突破后反转 K 线 = 危险”**）：处于 `S3` 突破推进尖端（`pair_peak >= thrust_peak - 0.10 ATR`），收出以下任意反转 K 之一，触发后进入 `hold_bars = 10` 棒双向危险观察窗（一旦价格再顺原趋势创出 `> thrust_peak + 0.15 ATR` 新高/新低即作废）：
     * `(A) 2Bar_EngulfOrSweep`：双 K 盒 $\ge 0.80\text{ATR}$，前柱顺势实体 $\ge 0.30$、末柱反向实体 $\ge 0.35$ 且收盘锁定 $P_{\text{rev,box}} \ge 0.65$，满足严格吞没（`TB1`）或扫损收回 $\ge 0.75$（`TB2`）；
     * `(B) Tip_WickAbsorb`：在突破极值棒上顺向长影占比 $\ge 0.45$、总幅 $\ge 0.80\text{ATR}$、收盘回吐突破幅度 $\ge 80\%$（或反包+影线吸收率 $\ge 0.78$，如 `240m 11-26 12:00`）；
     * `(C) Confirm_FollowThrough`：若上一棒已触发，次棒顺反向继续推进（反向实体 $\ge 0.50$ 且继续突破前收盘，如 `15m 11-23 11:00` 与 `240m 11-27 08:00`）。

### 3.2 三种零补丁刻画（`V3_FORMULATIONS`）
| 编码名称 | 前置久走与无 S 要求 | 白话含义 | 用途定位 |
| --- | --- | --- | --- |
| **`F1_RibbonNoS_BoxBreak_TipK`** | `max(k10_20, k20_35) >= 15`、`wave >= 6A`、`leg1 >= 4A` 且 `t - last_s_or_reset[k_anc] >= 15` | 严控 S 弯重置后的长途单边末段 + 盘整突破 + 尖端反转 K | 严口径主形态（零 `11-19` 新起三浪误触） |
| **`F2_FastCarrier_BoxBreak_TipK`** | 纯 `k10_20 >= 15`、`wave >= 6A`、`leg1 >= 4A`（不需外挂 S 弯遮罩） | 最简自然载体持久 + 平台突破 + 尖端反转 K（天然兼容 `240m` 与 `15m`） | 极简对照组（零 S 弯参数） |
| **`F3_Uncond_BoxBreak_TipK_Ctrl`** | `k >= 4`、`wave >= 3A`（不要求“久走无 S”大前提） | 不管前面走得久不久，只要“小平台突破 + 反转 K”就触发 | 消融对照：检验“久走无 S”前提到底多出多少信息量 |


---

## 4. `v4.py`（单勺非对称跨级走廊 `A` + 本级 `MA20` 失压空心回杀 `B` 状态机 · `V4_FORMULATIONS`）

针对 ZPJ 2026-11-27 基于 `SSE.000852`（`1d 09-24~11-17` 充分回调真 S 转轨道 vs `120m/s120m 11-16~25` `MA5` 单勺同级禁开小级可做 vs `60m/30m 11-18~26` V 反后 `MA20` 失压伪 S + 4-bar 顺势好 K 陷阱）的跨尺度归纳，去掉过严的“双勺”假设（因 `120m MA5 ≡ 60m MA10 ≡ 30m MA20`），输出因果 5 态 `L0..L4` 与同级/跨级非对称门控权限。

### 4.1 5 个因果生命周期状态（`V4_STATES`，趋势极性 $d \in \{+1, -1\}$）
- `L0_NEUTRAL` (`0`)：未成趋势或均线反转无序。
- `L1_HEALTHY_S_PB` (`1`)：中慢走廊稳固（$g_{20,35} \ge 0.45 \land v_{20} \ge -0.04$）下的温和回踩蓄势（如 `1d 11-02~12`）。
- `L2_STEADY_ORBIT` (`2`)：`m_{10} > m_{20} > m_{35}$ 且 $v_{20} > 0.02$ 的健康平行扩张轨道（同级与小级顺势全放行）。
- `L3_POST_SPOON_CORRIDOR` (`3` · **单勺/失压后前极值上方走廊**)：经历成熟超拉后出现单勺失速或 V 反失压回落，当前距前极值锚 $P_{\text{anc}}$ 仍留有安全缓冲（$(P_{\text{anc}} - e_{\text{fwd}})/\text{ATR} > 0.35 \land (P_{\text{anc}} - x_C)/\text{ATR} > 0.50$）：
  - **同级别 `TF_p`**：`L3_SpoonHollow_SameBan`（剩余空间不足覆盖同级别止损/移动离场，**禁开同级别顺势单**）；
  - **下级小周期 `TF_c`（动态棒数比 $K_{\text{bars}} \in [3.5, 24]$）**：`HTF_L3_ChildCorridor_Allow`（**允许小级别顺势吃回探 $P_{\text{anc}}$ 的波段**）。
- `L4_ANCHOR_SWEEP_DANGER` (`4` · **抵近/刺破勺底锚点危险区**)：回探触及或刺破 $P_{\text{anc}}$ 缓冲带（$(P_{\text{anc}} - e_{\text{fwd}})/\text{ATR} \le 0.35 \lor (P_{\text{anc}} - x_C)/\text{ATR} \le 0.50$）：
  - **同级别 `TF_p` 与所有下级 `TF_c` 同步禁开**（`L4_SweepDanger_SameBan` / `HTF_L4_SweepAllBan`）。

### 4.2 三种零补丁数学刻画（`V4_FORMULATIONS`：A vs B vs A+B 消融对照）
| 编码名称 | 数学判据摘要 | 白话含义 | 对照角色 |
| --- | --- | --- | --- |
| **`F1_SingleSpoon_Corridor`** | 前 16 棒满足 $k_{\text{persist}}\ge 11 \land \max E_{35}\ge 4.0 \land \max g_{5,10}\ge 1.0 \land \max v_5\ge 0.45$；自极值锚 $P_{\text{anc}}$ 急弹 $\ge 2.2\text{ATR}$（均速 $\ge 0.50\text{ATR/棒}$）且 $v_5 \le 0.10$、`5-10` 缩口至峰值 $65\%$ 以下；若高位温和横盘消化 $\ge 6$ 棒未直砸且慢带稳固（$g_{20,35}\ge 1.0, g_{10,20}\ge 0.25, v_{20}\ge 0.02$）则解除恢复真 S 轨道 | **Option A（单勺走廊型）**：专抓成熟伸展后的 `MA5` 单勺直上直下回探（兼容 `120m` 单勺与 `60m` 双勺，放过 `1d 11-02~12` 充分回调） | 测单勺同级禁开 + 跨级非对称走廊 |
| **`F2_MA20_NoSuppress_Hollow`** | 前 26 棒满足 $k_{\text{persist}}\ge 11 \land \max E_{35}\ge 4.0$，急弹 $\ge 2.5\text{ATR}$（均速 $\ge 0.50$）反穿 `MA20`；价格顺原趋势回吐反弹 $\ge 35\%$ 时，**$v_{20}(t) \le 0.04 \lor g_{20,35}(t) \le 0.30$** | **Option B（本级 `MA20` 失压型）**：二段回杀途中 `MA20` 未拐头压制或 `20-35` 塌缩倒挂（精确对应 `30m 11-24~25` 空心下杀） | 测纯本级中线失压能否识别伪 S 陷阱 |
| **`F3_Combo_SpoonOrHollow`** | 逐棒因果并集 $\max(\text{state}_{F1}(t), \text{state}_{F2}(t))$ | **Option A + B 合流**：同时覆盖大级别 `MA5` 单勺与本级 `MA20` 空心失压 | 完整协同状态机 |
