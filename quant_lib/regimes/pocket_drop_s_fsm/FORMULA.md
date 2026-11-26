# `pocket_drop_s_fsm` (`v1`, 槽 C · 落入夹角 S 弯状态机) 公式说明书

> 遵守 `AGENTS.md`、`D-59 / D-68 / D-75 / D-77 / D-78`：纯连续 K 线棒序计算，原点平移 $X_{\text{rel}}(t) = X(t) - C_0$ 保证严格仿射/多空镜像零差，零日历时间参数，零止损与回测逻辑，与 `multi_ma_s_fsm/v4` 及 `in_trend_s_fsm/v1` 同三线同棒严格 `0` 重叠。

---

## 1. 一句话大白话
先看中慢均线 $(\text{MA}_m, \text{MA}_s)$ 刚从缠绕中顺向张口走成通道（$g_{ms}$ 持续拉大、中线正走直线或刚成直），前期快线 $\text{MA}_f$ 曾拉出过足够空间；随后价格回落并横向驻留在 $(\text{MA}_f, \text{MA}_m)$ 夹角内 $\ge 2$ 根，致使快线速度短暂微翻负（$-0.45 \le u_f < 0$），但**未出现逆向直线**、**未死叉中线**、**未跌破中线托底走廊**；当第一根强顺向 K 线打破驻留区间收盘、重新把快线拉回 $+0.20$ 以上时，确认触发 `PD3_POCKET_DROP_CONFIRM`。

---

## 2. 数学定义与变量

设三线组 $(f, m, s) \in \{(5,10,20), (10,20,35), (20,35,60)\}$，方向 $\sigma \in \{+1, -1\}$，因果真实波幅 $\text{ATR}_{14}(t)$，尺度归一化速度与间距：
$$u_p(t) = \sigma \frac{\sqrt{p}\,\big(\text{MA}_p(t) - \text{MA}_p(t-1)\big)}{\text{ATR}_{14}(t)}, \quad g_{fm}(t) = \sigma \frac{\text{MA}_f(t) - \text{MA}_m(t)}{\text{ATR}_{14}(t)}, \quad g_{ms}(t) = \sigma \frac{\text{MA}_m(t) - \text{MA}_s(t)}{\text{ATR}_{14}(t)}$$
定义同三线前置互斥掩码（保障零重叠与剔除紧邻回响）：
$$\text{prior}(t) = \mathbb{I}\big[\text{v4\_state}(t)=3 \land w_{\text{v4}}(t)=1\big] \lor \mathbb{I}\big[\text{IT\_state}(t)=3\big]$$

在当前棒 $t \ge s + 2m$，$t$ 触发 `STATE_PD3_CONFIRM (3)` 当且仅当同时满足：
1. **跨通道重加速触发**：$\neg \text{prior}(t) \land u_f(t) \ge 0.20 \land u_f(t-1) < 0.20$；
2. **中慢通道托底**：$(\text{is\_line}_m(t) \lor \text{is\_a2l}_m(t)) \land u_m(t) \ge 0.50 \land u_s(t) \ge 0.20 \land g_{ms}(t) \ge 0.40 \land g_{fm}(t) \ge 0.05$；
3. **破袋确认 K 线**：$\text{body\_atr}(t) \ge 0.25 \land \text{cpos}(t) \ge 0.55 \land \sigma C_{\text{rel}}(t) > \sigma\,\text{MA}_f(t)$；
4. **前置夹角峰 $i_{\text{pk}}$**（在 $[\max(s, t - 2m),\, t - 2]$ 上取 $\arg\max g_{fm}$）：
   - $i_{\text{pk}} \neq \text{last\_ipk}$，$t - i_{\text{pk}} \ge 3$，且 $\sum_{k=i_{\text{pk}}}^{t}\text{prior}(k) = 0$（确保同谷不重复、不抢 `v4/IT` 信号）；
   - $g_{fm}(i_{\text{pk}}) \ge 0.95$，$g_{fm}(t) \le 0.45\,g_{fm}(i_{\text{pk}})$（充分回踩压缩）；
   - $g_{ms}(i_{\text{pk}}) \le 1.20$ 且 $g_{ms}(t) - g_{ms}(i_{\text{pk}}) \ge 0.25$（驻留期间中慢线仍在张口加速成扇形）；
5. **夹角驻留纯度（区间 $D = [i_{\text{pk}}+1,\, t-1]$）**：
   - $-0.45 \le \min_{k \in D} u_f(k) < 0.0$（快线因横向停留微翻负、所以被 `single_ma_s_fsm/v1` 归零，但未大反抽）；
   - $\sum_{k=i_{\text{pk}}+1}^{t} \text{opp\_line}_f(k) = 0$（绝不允许快线走出逆向直线）；
   - $\min_{k \in [i_{\text{pk}}+1,\, t]} g_{fm}(k) \ge 0.05$（快中未死叉）；
   - $\sum_{k \in D} \mathbb{I}\big[\sigma C_{\text{rel}}(k) < \sigma\,\text{MA}_f(k)\big] \ge 2$，且 $\min_{k \in D}\frac{\sigma(C_{\text{rel}}(k) - \text{MA}_m(k))}{\text{ATR}_{14}(k)} \ge -0.15$（价格贴于夹角内且守住中线）；
   - $\sigma C_{\text{rel}}(t) > \max_{k \in D}\sigma C_{\text{rel}}(k)$（收盘正式破出整个夹角驻留区）。

触发棒复用 `score_event_stack_v4` 输出全栈排列 `n_ma_pos`、缺陷掩码 `D1..D9`、分级 `tier`（`T1_CORE..T4_REJECT`）与时长变量。

---

## 3. 未入选替代刻画与否决原因（`D-68`）
- **M1（纯价格箱体/布林窄幅驻留型）**：只数价格在 `MA_f..MA_m` 之间窄幅盘整，丢掉了“中慢线同步持续张口 $g_{ms}(t) - g_{ms}(i_{\text{pk}}) \ge 0.25$”，容易把成熟末端的横盘震荡（如 `LC 10m 13:30` 与 `IM 3m 14:21`）误放进来。
- **M2（直接把 `single_ma_s_fsm/v1` 的 `u_bar` 下限放宽至 `-0.30`）**：直接篡改已冻结的 `single_ma_s_fsm`（`sha12=eb60a34b80cd`），会污染所有上游模块、并大量放进 `SH 15m` 逆直线深回踩与 `JM 3m 09:30 / 14:21` 假 `5-10-20` 抢跑单。故锁定未选并采取独立槽 `v1` 路线。

---

## 4. 失效边界（什么时候会错）
- **末端超长巡航后触发**：当快线已连跑多波、全栈极端张开后，偶发假停顿后再破容易沦为末端最后一把；须由外围 `ma_run_p` 及大周期状态机（如大级别圆弧扫盘带）做离场开关约束，不在本入场纯识别器内硬堆补丁。
