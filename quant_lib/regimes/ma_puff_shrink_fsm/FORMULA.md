# 均线呼吸囊连续缩口因果状态机 (`quant_lib/regimes/ma_puff_shrink_fsm/v1.py`)

> **定位（`D-59 / D-75 / D-76 / D-78`）**：纯连续 OHLC 因果状态机，零日历时间参数、零止损/盈亏、零 `entries/`/`exits/` 导入；与 `ma_primitives` + `flow_fluency` 共享同一 `p0 = closes[0]` 平移坐标与 Wilder `ATR(14)`，确保精确仿射镜像对称（$P' = K - P,\text{side} \to -\text{side}$）与价格正数缩放不变（$P'' = c\cdot P$）。

## 1. 数学定义（任意均线对 $0 < f < m$，默认 `(5, 10)` 与 `(10, 20)`）

1. **尺度归一化与方向间距**：
   $$s_{\text{pair}} = \sqrt{\frac{m - f}{5}}, \qquad g_i = \frac{\text{side}\cdot(\text{MA}_f(i) - \text{MA}_m(i))}{\text{ATR}_{14}(i)}$$
   方向极端价：$s_{\text{hi}, i} = H_{\text{rel}, i}$（多头）或 $-L_{\text{rel}, i}$（空头）。
2. **因果迟滞呼吸囊状态机（`phase` $\in \{0:\text{IDLE},\; 1:\text{EXPANDING},\; 2:\text{CONTRACTING}\}$）**：
   - 阈值随尺度同步缩放：
     $$\text{min\_peak}=0.35\,s_{\text{pair}},\quad \text{min\_drop\_abs}=0.25\,s_{\text{pair}},\quad \text{min\_drop\_frac}=0.35,$$
     $$\text{reexpand\_abs}=0.10\,s_{\text{pair}},\quad \text{reset\_neg}=0.45\,s_{\text{pair}},\quad \text{active\_w3\_min\_bars}=\max(3, f-1)$$
   - 若 $g_i$ 无效或 $g_i < -\text{reset\_neg}$：清空历史囊并重置 `phase=0`。
   - **进入/追踪扩张（`0 -> 1`）**：$g_i \ge \text{min\_peak}$ 时入 `phase=1`，累计当前囊峰值 `cur_pk`、正面积 `cur_area` $= \sum \max(g, 0)$、囊内最高推进价 `cur_hi` 与棒数 `cur_bars`。
   - **过峰确认收口（`1 -> 2`）**：仅当 $\text{cur\_pk} \ge \text{min\_peak}$ 且回撤 $\text{cur\_pk} - g_i \ge \max(\text{min\_drop\_abs},\; \text{min\_drop\_frac}\cdot\text{cur\_pk})$ 时进 `phase=2`。
   - **囊界切分重张（`2 -> 1`）**：从谷值 `cur_tr` 回升 $\ge \text{reexpand\_abs}$（或 $g_i \ge \text{min\_peak}$ 且回升 $\ge 0.5\,\text{reexpand\_abs}$）时，将上一段 $(\text{cur\_pk}, \text{cur\_area}, \text{cur\_hi})$ 写入 `completed`，重开新囊。
   - **防坑硬规则**：`confirmed = completed + ([cur] if phase == 2 else [])`；未过峰的 `phase == 1` 起步棒**绝不**作为已完成缩口囊参与比较（防止把 S 弯入场棒自己的收口误算作缩口衰弱）。

3. **刻画 A（`state_a`: 纯呼吸囊峰/面积递减）**：
   设最近两枚已确认呼吸囊峰比为 $r_{\text{pk}} = \text{pk}_{\text{last}}/\text{pk}_{\text{prev}}$、面积比为 $r_{\text{area}} = \text{area}_{\text{last}}/\text{area}_{\text{prev}}$，连续峰递减（$<0.85$）次数为 `shrink_streak`：
   - `PS0_FRESH (0)`：`n_confirmed <= 1`；
   - `PS1_EXPANDING (1)`：$r_{\text{pk}} \ge 0.85$；
   - `PS4_MULTI_SHRINK (4)`：`shrink_streak >= 2`，或（`shrink_streak == 1` 且当前新起波 `phase == 1` 持续 $\ge \text{active\_w3\_min\_bars}$ 且 $\text{cur\_pk} < 0.85\,\text{pk}_{\text{last}}$）；
   - `PS3_DEEP_SHRINK (3)`：$r_{\text{pk}} < 0.60$ 或 $r_{\text{area}} < 0.50$；
   - `PS2_SOFT_SHRINK (2)`：其余（$0.60 \le r_{\text{pk}} < 0.85$ 且 $r_{\text{area}} \ge 0.50$）。

4. **刻画 B（`state_b`: 呼吸囊缩口 × 价格推进效率 & `K0_CHOP_OVERLAP`）**：
   记 `new_high_on_last = 1[(hi_last - hi_prev) > 1e-9 * atr[i]]`，`k0_recent3 = 1[最近 3 根含 K0_CHOP_OVERLAP]`：
   - `PB0_FRESH (0)` / `PB1_HEALTHY_EXPAND (1)`：与 `PS0/PS1` 一致；
   - `PB4_STALL_NO_NEW_HIGH (4)`：`state_a >= 2` 且 `new_high_on_last == 0`（缩口且推不出新高，停滞盘整囊）；
   - `PB3_WEDGE_CHOP_EXHAUST (3)`：`state_a >= 2` 且 `new_high_on_last == 1` 且 `k0_recent3 == 1`（价创新高但囊峰萎缩 + 近期 K 线重叠楔形耗竭）；
   - `PB2_CLEAN_PULLBACK_SHRINK (2)`：`state_a >= 2` 且 `new_high_on_last == 1` 且 `k0_recent3 == 0`（价创新高、K 线仍干净、仅呼吸囊微收的健康中继）。

## 2. 白话与会错边界
- **白话**：看一条趋势里快慢均线“喘气张开”的幅度是不是一浪比一浪小，同时区分“价格推不动/靠反复重叠 K 线磨新高（楔形衰竭）”与“K 线干净推进中的正常次级回踩”。
- **什么时候会错**：强趋势在经历深回调后刚二次启动时，可能仅凭单级 `PS2` 看上去偏小；若不区分 `PB2`（干净回踩）与 `PB3/PB4`（楔形叠 K / 涨不动），容易误杀长趋势接力单。
