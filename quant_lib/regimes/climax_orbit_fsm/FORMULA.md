# `climax_orbit_fsm` 模块数学公式与物理边界说明 (`v1`, D-59 / D-75 / D-76 / D-77)

## 1. 候选数学刻画对比（3 选 1）

1. **方案 R1 · 仅看单根偏离 `|(C - MA10)/ATR| >= 2.8`（未选）**：
   - 缺陷：稳态主升/主跌轨道（如 `GFEX.lc 60m` `S-0584` 第 `2725` 根 `de10=+3.76`, `dc10=+2.96`）在慢速平推中也可能因 ATR 收敛而瞬间超过 `2.8 ATR`；若无 K 线推进速度 `vk_max` 与轨道丝滑度区分，会误把正常轨道波段当作爆拉/爆跌。
2. **方案 R2 · 仅复用 `flow_fluency` Layer A `K3_LAMINAR_STREAM`（未选）**：
   - 缺陷：[`kline_fluency.py`](../flow_fluency/kline_fluency.py) 仅约束单棒 `max_tr_share <= 0.38`，没有多棒推进斜率上限或 `MA10` 偏离度，因此把 `OI 3m bar 9756`（`-3.11 ATR`）与 `SH s120m bar 1079`（`-4.24 ATR`, `e_tr=0.77`）均归为同态 `K3`。
3. **方案 R3 · 速度 × 离轨双轴爆冲识别 + 丝滑轨道抬槛 + 4 态因果迟滞（已选定，[`v1.py`](v1.py)）**：
   - 将“多棒 K 线弦速度 `vk_max = max(vk2, vk3)`”与“相对 `MA10` 偏离度 `(dc_f, de_f)`”联合判定 `R3_CLIMAX_DETACH`；
   - 对已确认处于 `MA20/35` `M3_SILKY_TREND` 的稳态平行轨道提高入场阈值（`3.15 / 3.55` vs `2.80 / 3.20`），并在 `R3` 持续到收盘反穿 `MA3` 或偏离回落至 `< 1.15 ATR` 后干净解除，允许重新恢复至 `R2_STEADY_ORBIT`。

---

## 2. 精确公式与符号定义

坐标基准：零自然时间、零日历切段（`D-75`）、零盈亏/止损耦合；首棒平移 `p0 = closes[0]` + Wilder因果 `ATR(14)`，三元组尺度默认 `(p_f, p_m, p_s) = (10, 20, 35)`。

对方向 `side ∈ {+1, -1}`（`s = float(side)`）：
- **定向投影**：
  $$sc_t = s \cdot (C_t - p_0),\quad so_t = s \cdot (O_t - p_0),\quad ext_t = \begin{cases} H_t - p_0 & s=+1 \\ -(L_t - p_0) & s=-1 \end{cases}$$
  $$m^{(p)}_t = s \cdot (\text{SMA}_p(t) - p_0),\quad \tilde{v}^{(p)}_t = s \cdot \sqrt{p}\cdot\frac{\text{SMA}_p(t)-\text{SMA}_p(t-1)}{\max(\text{ATR}_t, 10^{-12})}$$
- **离轨与速度特征**：
  $$\text{dc\_f}_t = \frac{sc_t - m^{(p_f)}_t}{\text{ATR}_t},\quad \text{de\_f}_t = \frac{ext_t - m^{(p_f)}_t}{\text{ATR}_t},\quad \text{dc\_m}_t = \frac{sc_t - m^{(p_m)}_t}{\text{ATR}_t},\quad \text{gap\_ms}_t = \frac{m^{(p_m)}_t - m^{(p_s)}_t}{\text{ATR}_t}$$
  $$vk_2(t) = \frac{sc_t - sc_{t-2}}{2\,\text{ATR}_t},\quad vk_3(t) = \frac{sc_t - sc_{t-3}}{3\,\text{ATR}_t},\quad vk_{\max}(t) = \max\big(vk_2(t),\, vk_3(t)\big)$$
- **轨道丝滑度条件**（调用 [`ma_fluency.py`](../flow_fluency/ma_fluency.py)）：
  - `strict_silky_orbit`：$m^{(p_f)} > m^{(p_m)} > m^{(p_s)} \land \text{gap\_ms} \ge 0.15 \land M_{p_m}=\text{M3}(side) \land M_{p_s}=\text{M3}(side)$
  - `smooth_orbit_ready`：$m^{(p_f)} > m^{(p_m)} > m^{(p_s)} \land \text{gap\_ms} \ge 0.10 \land M_{p_m} \ge \text{M2}(side, \tilde{v}_{p_m}\ge 0.30) \land M_{p_s} \ge \text{M2}(side, \tilde{v}_{p_s}\ge 0.20)$

### 4 态因果迟滞状态机（`0..3`）
1. **`3: R3_CLIMAX_DETACH`（爆拉/爆跌离轨）**：
   - 进入条件：$vk_{\max}(t) \ge 1.05$ 且
     $$\begin{cases} \text{dc\_f}_t \ge 3.15 \lor \text{de\_f}_t \ge 3.55, & \text{if }\text{strict\_silky\_orbit}_t \\ \text{dc\_f}_t \ge 2.80 \lor \text{de\_f}_t \ge 3.20, & \text{otherwise} \end{cases}$$
   - 维持与退出：进入后保持 `R3`，当本根出现 `sc_t < so_t` 时输出 `climax_opp_bar_sig=True`，当 `sc_t < m^{(3)}_t` 时输出 `climax_ma3_exit_sig=True` 并标记从下一根 `t+1` 起解除 `R3`（或当 `dc_f < 1.15` 时直接解除）。
2. **`2: R2_STEADY_ORBIT`（慢推/阶梯轨道）**：
   - 非 `R3` 下：`smooth_orbit_ready & dc_f >= -0.80` 进入；上一根处于 `R2`（或刚从丝滑 `R3` 解除）且 `m^{(p_m)} > m^{(p_s)} & vtm >= 0.15 & vts >= 0.15 & dc_m >= -0.35` 维持。
3. **`1: R1_LAUNCH_OR_STEP`（起步/阶梯推动）**：
   - `(mf > mm & vtm > 0)` 或 `(vtf >= 0.25 & vtm >= 0.10)`。
4. **`0: R0_NEUTRAL_OR_CHOP`**：其余状态。

---

## 3. 白话说明与失效边界
- **在看什么**：区分“K 线突然高斜率暴冲并把 `MA10` 甩开很远（大概率要立刻反抽）”与“走势温和、`MA20/35` 已经平滑走成轨道（可以稳拿吃大波段）”这两类完全不同的在途结构。
- **怎么算**：用连续 2~3 根收盘涨跌幅（相对 ATR）测 K 线速度，同时看收盘/极值离 `MA10` 有多远；两条一起超标就标为 `R3` 并一路盯到收盘穿回 `MA3` 为止。
- **什么时候会判错**：单棒特大跳空直接拉远 `MA10` 但后续横盘不反抽时也会进入 `R3`；极缓阴跌中若 `MA20/35` 尚未加速到 `0.20`，会标为 `R1` 而非 `R2`。

---

## 4. `v2` 净化版（[`v2.py`](v2.py) · 针对 Gate 1+2 体检重构）

针对 `GATE12_AUDIT.md` 暴露的 3 项失真（`67.42%` 单根跳空脉冲、`65.58%` 趋势起步 `<10` 棒、`17.30%` 仅影线触线），`v2` 对比 `V2-A`（单纯抬高 `dc_f` 阈值）、`V2-B`（只加 `trend_age` 不分离跳空）后，选定 **`V2-C`（5 态分离净化）**：
1. **单根跳空/消息脉冲隔离（`4: R4_SHOCK_GAP`）**：
   - 定义 `gap_open_atr[t] = (so[t] - sc[t-1]) / ATR_t`、`bar1_move[t] = (sc[t] - sc[t-1]) / ATR_t`、`bar1_share[t] = bar1_move[t] / max(move3[t], 1e-12)`；
   - 凡 `|gap_open_atr[t]| >= 0.80` 或 `|gap_open_atr[t-1]| >= 0.80` 或 `bar1_share[t] >= 0.70` 者，一律禁止进入 `R3_CLIMAX_DETACH`，归入 `R4_SHOCK_GAP`（不触发 `climax_ma3_exit_sig`）。
2. **`3: R3_CLIMAX_DETACH` 仅认成熟多棒连续加速且收盘真离轨**：
   - 趋势成熟度（尺度线性无魔数）：连续 `mf > mm` 棒数 `trend_age[t] >= p_m`（默认 `>= 20` 棒）；
   - 多棒合力推进：`not is_gap_shock` 且 `bar1_move >= 0.30` 且 `bar2_move >= 0.30` 且 `vk3 >= 1.00`；
   - 收盘实锤离轨（不认纯影线）：`dc_f >= 3.15`（`strict_silky_orbit`）或 `dc_f >= 2.80`（其余）。
