# `staircase_ma_combing_fsm` (`staircase_comb_v1.py`) — 道氏阶梯 `HH-HL` 渐进理顺均线原子状态机说明书

- **在看什么（大白话）**：识别既没有横盘箱体、也不是一口气单边圆弧拉起，而是靠**“破前高 (`HH`) $\to$ 浅回调守前低 (`HL`) $\to$ 再破前高 (`HH`)”**一浪接一浪把原本倒挂或缠绕的多条均线逐对梳顺的行情（标杆：`CFFEX.MO2612-C-6000 3m 2026-11-27 09:33 ~ 11:03`）。同时在健康阶梯回调期输出 `SCB3_COMBING_HL_PULLBACK`，消除旧状态机在回调时熄火断档的毛病。
- **完整数学公式**（极性 $\sigma \in \{+1, -1\}$，方向高低点 $y_{\text{hi}} = h_0$ [多] / $-l_0$ [空]，$y_{\text{lo}} = l_0$ [多] / $-h_0$ [空]）：
  1. 六均线 `(5,10,20,35,50,60)` 与中慢五均线 `(10,20,35,50,60)` 顺向对数理顺率：
     $$\mathcal{C}_6^{(\sigma)}(t) = \frac{1}{15}\sum_{a < b \in \{5..60\}} \mathbb{I}\!\big[\sigma(M_a(t) - M_b(t)) > 10^{-7}\text{ATR}_t\big], \quad \mathcal{C}_{\text{mid}}^{(\sigma)}(t) = \frac{1}{10}\sum_{a < b \in \{10..60\}} \mathbb{I}\!\big[\sigma(M_a(t) - M_b(t)) > 10^{-7}\text{ATR}_t\big]$$
  2. 零前视因果 `ATR` 分形阶梯点追踪（反转确认幅度 $\theta_{\text{rev}} = 0.85\,\text{ATR}_{14}$）：确认摆动低点抬高 $L_{\text{sw}} > L_{\text{prev}} + 0.08\,\text{ATR}$ 累加 `hl_count`，突破前摆动高点 $P_{\text{cur}} > H_{\text{prev}} + 0.04\,\text{ATR}$ 累加 `hh_count`；跌破最近确认抬高低点 $L_{\text{last}} - 0.35\,\text{ATR}$ 立即归零。
  3. 三种刻画对决：`F1_DowPivots_CombGain`（基础阶梯 + $\Delta_{35}\mathcal{C}_6 \ge 0.25$）、**`F2_RatchetHL_MidCombNonDec`（默认：要求中慢线理顺度棘轮不倒退 $\mathcal{C}_{\text{mid}}(t) \ge \max_{[t-12..t]}\mathcal{C}_{\text{mid}} - 0.10$）**、`F3_StrictTwoHL_FullComb`（严卡两次以上抬高低点 `hl_count >= 2`）。
- **什么时候会判错**：宽幅扩张喇叭口（高点创新高但低点也跌破前低）因 `struct_ok = False` 主动拒绝；若最后一阶冲高后直接 V 字崩穿前低，当根触发归零保护。
