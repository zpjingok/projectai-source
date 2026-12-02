# `window_queue_pinch_fsm` (`window_queue_pinch_v1.py`) — 待退窗队列耗尽与当根缩口摇摆守卫公式说明

## 1. 大白话含义（看什么 · 怎么算 · 什么时候会错）
- **在看什么**：提炼自老影子 `Char1_v1 / Char1_v2`（`Run 138 / Run 141`，在真前向中帮 `NR-P1_B3B_X1d` 多赚 `+43.47R`、帮 `P-G10m` 提胜率 `+10.5pp`），用历史 K 线直接计算**未来 `1~3` 根即将滑出 `SMA(p_f)` 窗口的旧收盘价是否已经涨到高位耗尽了缓冲垫**，从而在末端假拐头入场前拦单、或在持仓 `1.5R~3.0R` 段提前收紧保护。
- **怎么算**：在载体对 $(p_f, p_s) \in \{(5,10), (10,20), (20,35)\}$ 上，100% 因果读取已收盘的 $C_{i-1}$ 与即将依次退出窗口的 3 根旧收盘价 $\{C_{i-p_f}, C_{i-p_f+1}, C_{i-p_f+2}\}$（对 $p_f \ge 5$ 恒有 $i-p_f+2 \le i-3 < i-1$，零未来前视）：若最小缓冲垫 $Q_{\text{pre}}(i) \le 0.15\,\text{ATR}$ 且走廊张口较峰值缩窄至 $\le 55\%$、快线速度跌至慢线速度 $45\%$ 以下（或已连续失速翻转），即标定 `WQP3_PINCH_EXHAUSTED`。
- **什么时候会判错**：若市场在退窗耗尽点突然爆发新一轮跳空长阳突破前高强行续命，`Q_pre` 会随新长阳立即重充转回 `WQP1_HEALTHY_BUFFER`；故持仓离场端宜用 `WQP3` 做 `2-bar` 极值棘轮收紧（如 `X1d`），而非无脑市价清仓。

## 2. 严格数学定义（纯连续 K 线棒序 OHLC + `SMA`，`p0 = C_0` 原点平移，零日历参数 `D-75`）

对方向 $d \in \{+1, -1\}$ 与载体对 $(p_f, p_s)$（$5 \le p_f < p_s$），记 $g(i) = \frac{d(\text{SMA}_{p_f}(i)-\text{SMA}_{p_s}(i))}{\text{ATR}_{14}(i)}$、速度 $v_p(i) = \frac{d(\text{SMA}_p(i)-\text{SMA}_p(i-1))}{\text{ATR}_{14}(i)}$、当根置换缓冲 $b_f(i) = \frac{d(C_i - C_{i-p_f})}{\text{ATR}_{14}(i)} = p_f v_{p_f}(i)$，以及**因果待退窗 3 棒队列缓冲**：
$$Q_{\text{pre}}(i) = \min_{m \in \{0, 1, 2\}} \frac{d \cdot \big(C_{i-1} - C_{i - p_f + m}\big)}{\text{ATR}_{14}(i)}$$
跨刻度统一布朗力臂峰值门槛（零分档特判 `D-68`）：
$$\theta_{\text{pk}}(p_f, p_s) = 0.85 \cdot \frac{p_s - p_f}{5} \sqrt{\frac{10}{p_s}} \quad \big((5,10)\mapsto 0.850,\; (10,20)\mapsto 1.202,\; (20,35)\mapsto 1.363\big)$$
记当前波峰值 $g_{\text{peak}}(i)$ 与留存率 $r_g(i) = g(i) / g_{\text{peak}}(i)$。

### 三种竞争数学刻画（`D-68`）
1. **`WQP_F1_RealizedBufferWobble`（已发生退窗失稳 · `Run 138 Char1_v1`）**：
   $$(\text{age} \ge p_f \lor i - i_{\text{pk}} \ge 4) \;\land\; (g_{\text{peak}} \ge \theta_{\text{pk}}) \;\land\; (r_g \le 0.65) \;\land\; \big(\min_{k\in[i-3..i]} b_f(k) \le 0.05\big) \;\land\; (\text{neg\_b} \ge 2 \lor \text{flips} \ge 1)$$
2. **`WQP_F2_QueuePinch_Char1v2`（待退窗队列耗尽 + 缩口 · 主刻画 `Run 141 Char1_v2`）**：
   $$\text{WQP\_F1}(i) \;\lor\; \Big((\text{age} \ge p_f) \land (g_{\text{peak}} \ge \theta_{\text{pk}}) \land (r_g \le 0.55) \land (Q_{\text{pre}}(i) \le 0.15) \land (v_s(i) > 0) \land (v_f(i) \le 0.45 v_s(i))\Big)$$
3. **`WQP_F3_PurePredictiveQueue`（纯前瞻待退窗队列剥离对照）**：
   $$(\text{age} \ge p_f) \;\land\; (g_{\text{peak}} \ge \theta_{\text{pk}}) \;\land\; (r_g \le 0.60) \;\land\; (Q_{\text{pre}}(i) \le 0.10) \;\land\; (v_s(i) > 0) \;\land\; (v_f(i) < v_s(i))$$


---

## v2 演进说明（`window_queue_pinch_v2.py` · 解除同尺度 S-弯腰部自锁与 `TYV dip_ord=0` 首波误否决）

- **两处 I 类机制耦合 Bug（由 `STR-V2-0012/S-0790` 暴露）**：
  1. **同尺度腰部自锁**：`(f, m)` S-弯在第二阶段回踩腰部时必有 $r_{\text{ret}}(f,m) \le 0.55$ 且历史一阶段峰棒留在 $C_{i-f..i-f+2}$ 使 $Q_{\text{pre}}(f) \le 0$；若用同尺度 `WQP(f, m)` 否决 `(f, m)` S-弯，构成同尺度数学自锁。`v2` 对 S-弯 `carrier_pair=(f, m)` 严格只查**外一层载体队列**：`(5,10)` 查 `WQP(10,20)`，`(10,20)` 查 `WQP(20,35)`。
  2. **首波处女回踩误否决**：在非 S-弯快频微顿（`carrier_pair=None`，供 `ICR/SCS` 调用）中，当 `TYV` 处于 `TYV_F3_VirginWave0_NoCoil`（`dip_ord == 0` 零回踩初生段）且 `10-20-35` 顺排扇形张开（$g_{10,20}>0, g_{20,35}>0, \bar{u}_{10},\bar{u}_{20},\bar{u}_{35}>0$）且外载体 `WQP(10,20)` 健康时，豁免 `WQP(5,10)` 否决；而末浪假拐头（如 `SHFE.br 10m 1793703000`, `dip_ord == 1`）仍 `100%` 否决。
- **三组刻画（`D-68`）**：
  1. `WQP2_F1_FlatPairUnion_V1Ref`：`v1` 无差别 `WQP(5,10) | WQP(10,20)` 对照。
  2. `WQP2_F2_CarrierDecoupled_VirginWave0Exempt`（主力）：载体解耦 + `dip_ord == 0` 扇形豁免。
  3. `WQP2_F3_Carrier1020Only_No510`：完全移除 `WQP(5,10)` 入场否决、仅查 `WQP(10,20)`（消融检验 `dip_ord >= 1` 上 `WQP(5,10)` 的防假拐价值）。
