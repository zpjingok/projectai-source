# `ma2035_wedge_pullback` v1 公式说明书（`D-59` / `D-75` / `D-77`）

## 1. 一句话大白话
先等 **`MA35` 经历一段翻转圆弧**、随后 **`MA20` 顺向穿过 `MA35`** 并拉出一段趋势空间；在走势脱离交叉缠绕区后，等待价格**首次回踩落进 `MA20` 与 `MA35` 之间的夹角**（允许单根影线触及或微刺 `MA35`，但快线 `MA3/MA5` 不能反穿破坏 `MA35` 底线），且回踩过程**没有损伤 `MA20` 与 `MA35` 继续向顺势方向张开的结构**，最后在 **`MA3` 顺向穿过 `MA5` 拐头确认**的那一根 K 线入场。

## 2. 符号定义（纯连续 K 线棒序 · 原点平移零误差）
基于 [`quant_lib/regimes/ma_primitives/__init__.py`](../../regimes/ma_primitives/__init__.py) 与 [`arc.py`](../../regimes/ma_primitives/arc.py)（冻结底座 `sha12=1f2417721a06`），设原点平移序列 $X_{\text{rel}}(t) = X(t) - C_0$，严格因果 Wilder 真实波幅 $\text{ATR}_{14}(t)$，均线组默认 $(p_f, p_u, p_m, p_s) = (3, 5, 20, 35)$，方向符号 $\sigma \in \{+1, -1\}$：

$$\text{MA}_p(t) = \frac{1}{p}\sum_{k=0}^{p-1} C_{\text{rel}}(t-k), \qquad u_p(t) = \sigma \frac{\text{MA}_p(t) - \text{MA}_p(t-1)}{\text{ATR}_{14}(t)}$$

$$g_{m,s}(t) = \sigma\big(\text{MA}_m(t) - \text{MA}_s(t)\big), \qquad g_{f,u}(t) = \sigma\big(\text{MA}_f(t) - \text{MA}_u(t)\big)$$

$$\text{probe}_t = \begin{cases} L_{\text{rel}}(t), & \sigma=+1 \\ H_{\text{rel}}(t), & \sigma=-1 \end{cases}, \qquad d_{\text{prb},m}(t) = \sigma\big(\text{probe}_t - \text{MA}_m(t)\big)$$

$$d_{C,s}(t) = \sigma(C_{\text{rel}}(t) - \text{MA}_s(t)), \qquad d_{f,s}(t) = \sigma(\text{MA}_f(t) - \text{MA}_s(t)), \qquad d_{u,s}(t) = \sigma(\text{MA}_u(t) - \text{MA}_s(t))$$

## 3. 因果四态机与 5 个研究变体

1. **状态 0 (`IDLE`) $\to$ 状态 1 (`IMPULSE_WAIT_SEP`)**：
   - 当 $g_{m,s}(i-1) \le 0 \land g_{m,s}(i) > 0$（`MA20` 顺向穿 `MA35`）时，要求在最近 $L_{\text{arc}} = \text{round}(1.5 p_s) = 52$ 根内，`MA35` 命中过 `arc_dir | rev_arc_dir | arc_to_line_dir`（`W2_NoArcGate` 消融组关闭此门控）。记 $c_0 = i$、峰值开口 $g_{\max} = g_{m,s}(i)$。
   - **仅 `W3_PinchOrCross`**：若处于 `CONSUMED` 且 $g_{m,s}(i) > 0$、`MA35` 处于 `arc_to_line_dir`，在局部缩口谷 $0 < g_{m,s}(t_{\text{pinch}}) \le 0.30\,\text{ATR}_{14}$ 后连续 3 根扩张且 $d_{\text{prb},m}(i) > 0$，允许重置为新一轮 `IMPULSE_WAIT_SEP`。
2. **脱离确认与底线守恒**：
   - 若 $g_{m,s}(i) \le 0 \implies$ `IDLE`；若 $i - c_0 > L_{\text{span}}$（$52$ 根，仅 `W3` 为 $63$ 根）$\implies$ `CONSUMED`。
   - 脱离标记 `sep_ok` 在满足 $d_{\text{prb},m} > 0 \land d_{f,s} > 0 \land d_{u,s} > 0 \land (g_{f,u} > 0 \lor d_{C,m} > 0.5\,\text{ATR}_{14})$ 时置 `True`。
   - 一旦 `sep_ok = True`，若 $d_{f,s} \le 0 \lor d_{u,s} \le 0$（`MA3` 或 `MA5` 穿破 `MA35` 底边）$\implies$ `CONSUMED`。
3. **状态 1 $\to$ 状态 2 (`IN_FIRST_WEDGE`)**：
   - `sep_ok = True` 后首次出现 $d_{\text{prb},m}(i) \le 0 \land (g_{f,u}(i) \le 0 \lor g_{f,u}(i-1) \le 0)$ 且具备实质回踩深度（$\min(d_{C,m}(i), \sigma(\text{MA}_f(i)-\text{MA}_m(i))) \le 0.25\,\text{ATR}_{14}(i) \lor d_{\text{prb},m}(i) \le -0.15\,\text{ATR}_{14}(i)$），记 `pb_start = i` 并锁定脉冲极值棒 `t_pk`。
4. **状态 2 (`IN_FIRST_WEDGE`) 反退窗 `MA3×MA5` 触发与张开判据**：
   - **触发拐头**：在 `IN_FIRST_WEDGE` 内首个满足 $g_{f,u}(i-1) \le 0 \land g_{f,u}(i) > 0 \land u_f(i) > 0 \land d_{C,s}(i) > 0 \land \sigma C_{\text{rel}}(i) > \min_{t \in [\text{pb\_start}..i]} \sigma C_{\text{rel}}(t)$ 的 K 线 $j=i$（跳过下跌中因 SMA 退窗导致的假交叉）。
   - **3 种“不破坏继续张开”数学刻画 + 2 组单变量消融**：
     - **`W1_StrictExpand`（严格单调扩张型）**：$\min_{[\text{pb\_start}..i]} u_m > 0 \land (g_{m,s}(i)-g_{m,s}(i-1) > 0) \land g_{m,s}(i) > g_{m,s}(\max(c_0,\text{pb\_start}-1))$。
     - **`W2_DualForwardJaw`（双线同向零折返 + 开口保宽型，主候选）**：$\min_{[\text{pb\_start}..i]} u_m > 0 \land u_s(i) > 0 \land g_{m,s}(i) \ge 0.85\,g_{\max}$。
     - **`W3_PinchOrCross`（含缩口二次张开 + 弦长保速型）**：启用缩口重置，且 $\min_{[\text{pb\_start}..i]} \bar{u}_m > -0.02 \land u_s(i) > 0 \land g_{m,s}(i) \ge 0.60\,g_{\max}$。
     - **`W2_NoArcGate`（消融去圆弧）**：同 `W2_DualForwardJaw`，仅关闭前置 `MA35` 圆弧检查。
     - **`W2_AllowRepeat`（消融去首次锁）**：同 `W2_DualForwardJaw`，仅在触发后不锁死 `CONSUMED`，允许同轮二次回踩再触发。

## 4. 失效边界与非覆盖归类
- 若 `MA20` 在回踩期出现速度翻负（$u_m \le 0$），或 `MA3/MA5` 穿出 `MA20` 上沿（$d_{\text{prb},m} > 0.5\,\text{ATR} \land g_{f,u} > 0.15\,\text{ATR}$）仍未触发，则首次进夹角配额作废并锁入 `CONSUMED`。
- `S-0686 (10m)` 属 `(MA10, MA20)` 快一档 S 弯（已被冻结 `Run 196 V2` 覆盖），`S-0731 (15m MA168/300)` 属 `8:1` 跨周期投影（在原生 `120m MA20/35` 自动命中），`S-0736 (1d)` 属交叉 `42` 根后缩口 `-40%` 二波样本（仅 `W3` 研究对照）。

## 5. 模块定位与后续双方向（ZPJ 2026-11-25 拍板）
- **定位**：本模块作为**入场子策略状态机积木**封存于 [`quant_lib/entries/ma2035_wedge_pullback/`](./)（`v1.py` `sha12=620b82b54510`），不单独作为全市场独立策略裸跑。
- **后续 2 个方向**：
  1. **边投喂样本边研究攒库**：持续接收 ZPJ 新增样本，按 `D-77` 边体检研究、边累计追记存入同目录 [`samples_pool.json`](./samples_pool.json)；
  2. **多模块挂载配对组装**：作为入场子策略挂载外部上层趋势/状态背景（如 `S-line`、`大河`）并更换适配出场模块（`quant_lib/exits/`）协同组装测试。
