# `trend_youth_vigor_fsm` (`trend_youth_vigor_v1.py`) — 趋势初生度（Youth）与回调波次活力状态机公式说明

## 1. 大白话含义（看什么 · 怎么算 · 什么时候会错）
- **在看什么**：提炼自 26 席正式影子前向总冠军 `NR-P1_B3B`（`Run 135`，15 品种前向 `+103.83R`），专门区分一条顺排轨道究竟处于**刚起势的第 0~1 次回踩旺盛期（`TYV2_YOUTH_VIGOR`）**，还是已经反复折腾多次、张口不再扩大的**老化鱼尾期（`TYV3_MATURE_HOLD`）**。
- **怎么算**：在脊梁组 `(p_sub, p_anc, p_sp, p_sl, p_out)`（标准池 `POOL_35_50_60 = (5,20,35,50,60)`、中快池 `POOL_20_35_50 = (5,10,20,35,50)`）满足 `MA_sp > MA_sl` 且快线 `MA3, MA_sub` 站稳 `MA_sp` 后：① 记录每次 `MA_sub` 跌破锚线 `MA_anc` 的独立回调波次 `dip_ord`；② 若快线曾经跌破脊梁 `MA_sp` 则置 `deep_broke_spine = True`（唯有收盘突破前高 `wave_peak_c` 且均线重排才解除）；③ 用自然步长 $k = p_{\text{sub}} = 5$ 检验脊梁张口扩大或斜率加速（零经验魔数）。
- **什么时候会判错**：超长单边牛熊市在第 2、3 次深回踩后若再度走出新一轮主升，`TYV_F2`（`dip_ord <= 1`）会将其标为 `TYV3_MATURE_HOLD` 放弃参与——这是为换取高胜率主动放弃鱼尾风险的边界取舍（中后段深蹲由独立 `rail_deep_squat_arc_v1` 承接）。

## 2. 严格数学定义（纯连续 K 线棒序 OHLC + `SMA`，零魔数常数，`D-75`）

对方向 $d \in \{+1, -1\}$ 及尺度五元组 $(p_{\text{sub}}, p_{\text{anc}}, p_{\text{sp}}, p_{\text{sl}}, p_{\text{out}})$，定义方向化均线差 $G_{a,b}(i) = d \cdot (\text{SMA}_a(i) - \text{SMA}_b(i))$ 与单棒差分 $\Delta_d M_p(i) = d \cdot (\text{SMA}_p(i) - \text{SMA}_p(i-1))$：

1. **脊梁建立与破脊锁**：
   - 当 $G_{\text{sp},\text{sl}}(i) \le 0$ 时重置 `established = False, dip_ord = 0, deep_broke = False`；
   - 一旦 $G_{3,\text{sp}}(i) > 0 \land G_{\text{sub},\text{sp}}(i) > 0$，置 `established = True`；
   - 回调期内若 $G_{3,\text{sp}}(i) \le 0 \lor G_{\text{sub},\text{sp}}(i) \le 0$，置 `deep_broke = True`（直至非回调期 $d \cdot C_i > C_{\text{peak}} \land G_{\text{sub},\text{anc}}(i) > 0 \land G_{\text{anc},\text{sp}}(i) > 0 \land \Delta_d M_{\text{anc}}(i) > 0$ 方解除）。
2. **锚线回踩波次 `dip_ord` 与零常数活力项 `vigor_now`**（步长 $k = p_{\text{sub}}$）：
   - 每当 $G_{\text{sub},\text{anc}}(i)$ 由 $\ge 0$ 首次跌入 $< 0$，`dip_ord += 1`；
   - 三线稳固：$\text{Firm}(i) \iff \Delta_d M_{\text{sp}}(i) > 0 \land \Delta_d M_{\text{sl}}(i) > 0 \land \Delta_d M_{\text{out}}(i) > 0 \land d(C_i - \text{SMA}_{\text{sp}}(i)) > 0 \land \neg\text{deep\_broke}$；
   - 脊梁活力：$\text{Vigor}(i) \iff \big(G_{\text{sp},\text{out}}(i) > G_{\text{sp},\text{out}}(i - k)\big) \lor \big(\Delta_d M_{\text{sp}}(i) > \Delta_d M_{\text{sp}}(i - k)\big)$。

### 三种竞争数学刻画（`D-68`）
- **`TYV_F1_HoldSpine_AnyAge`（无波次上限对照）**：$\text{Firm}(i)$（用于剥离验证 `F1 \ F2` 老化波次 `TYV3` 的真实衰减）。
- **`TYV_F2_YouthDip1_Vigor`（主刻画 · `Run 135` 初生律）**：$\text{Firm}(i) \land (\text{dip\_ord}(i) \le 1) \land \text{Vigor}(i)$。
- **`TYV_F3_VirginWave0_NoCoil`（零破锚首浪严选）**：$\text{Firm}(i) \land (\text{dip\_ord}(i) = 0) \land \text{Vigor}(i) \land \neg\text{Coil}(i)$。
