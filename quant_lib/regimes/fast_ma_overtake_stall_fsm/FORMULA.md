# 快慢均线追尾倒挂与 MA10 峰值失速状态机（`fast_ma_overtake_stall_v1`）

> 源码：[fast_ma_overtake_stall_v1.py](fast_ma_overtake_stall_v1.py) · 单测：[test_fast_ma_overtake_stall_v1.py](test_fast_ma_overtake_stall_v1.py) · 样本池：[samples_pool.json](samples_pool.json)

## 1. 一句话白话含义
价格顺势急冲一段后，还没跌穿 `MA5` 形成滞后死叉之前，短窗 `MA3` 会先踩刹车减速，而较慢的 `MA5` 因为还在踢出 5 根前的旧 K 线，顺势速度反而反超 `MA3`（“慢线追尾快线”）；若此时 `MA10` 的推进斜率也较近 5 根峰值明显衰减，说明这一小波短线动能已耗尽，供持仓端做**左侧主动锁利**或收紧保护止损。

## 2. 精确数学公式（多头 `sgn = +1`，空头 `sgn = -1` 严格镜像）

以首根收盘 $p_0 = C_0$ 作原点平移，所有变量仅用纯 `SMA` 与连续棒序 OHLC（`D-75` 零自然时间参数）：
- 有向坐标与均线：$c_s(t) = s(C_t - p_0)$，$m_p(t) = s(\text{SMA}_p(t) - p_0)$，$p \in \{3, 5, 10, 20\}$
- 一阶速度与二阶加速度：$v_p(t) = m_p(t) - m_p(t-1)$，$a_p(t) = v_p(t) - v_p(t-1)$
- 因果滚动峰值速度：$v_{3,\text{pk}}(t) = \max_{k \in [t-3, t]} v_3(k)$，$v_{10,\text{pk}}(t) = \max_{k \in [t-4, t]} v_{10}(k)$

### 四态转移（`0..3`）
1. **前置推进条件（`had_push`）**：
   $$v_{3,\text{pk}}(t) \ge 0.25\,\text{ATR}_{14}(t) \;\land\; v_5(t) > \epsilon \;\land\; m_3(t) \ge m_5(t) - 0.15\,\text{ATR}_{14}(t)$$
2. **`FMS1_MA5_OVERTAKE_MA3`（1 · 追尾预警态）**：
   $$\text{had\_push} \;\land\; (a_3(t) < -\epsilon \;\lor\; v_3(t) \le 0.05\,\text{ATR}_{14}(t)) \;\land\; v_5(t) > v_3(t) + \epsilon$$
   *仅提示短线有回调需求（如中继洗盘），不应单独无条件平掉大趋势跑手。*
3. **`FMS2_OVERTAKE_MA10_STALL`（2 · 追尾 + MA10 峰值失速态）**：
   $$\text{FMS1} \;\land\; v_{10,\text{pk}}(t) \ge 0.12\,\text{ATR}_{14}(t) \;\land\; v_{10}(t) \le 0.78\,v_{10,\text{pk}}(t) \;\land\; a_{10}(t) \le 0.05\,\text{ATR}_{14}(t)$$
   *区分“中继微调（`MA10` 仍保持峰值斜率）”与“短波衰竭（`MA10` 斜率较峰值掉速 $\ge 22\%$）”。*
4. **`FMS3_STALL_REVERSAL_CLOSE`（3 · 失速叠 K 线停滞/扣抵破位确认）**：
   $$\text{FMS2} \;\land\; \big((c_s(t)-o_s(t) \le 0.15\,\text{ATR}_{14}(t)) \;\lor\; (c_s(t) < c_s(t-4)-\epsilon) \;\lor\; (h_s(t) \le h_s(t-1)+\epsilon)\big)$$

## 3. 三种并行刻画（用于 Gate 1+2+3 单变量消融）
- **`FMS_F1_OvertakeOnly`**：`state >= 1`（对照：只看 `MA5` 追尾 `MA3`，不要求 `MA10` 失速）。
- **`FMS_F2_Overtake_MA10Stall`**：`state >= 2`（主候选：追尾 + `MA10` 峰值失速）。
- **`FMS_F3_AccelFlip_MA10Stall`**：`state >= 2` 且满足严格二阶导反号 $(a_3(t) < 0 < a_5(t)) \lor (v_3(t) \le 0.05\,\text{ATR}_{14}(t))$。
