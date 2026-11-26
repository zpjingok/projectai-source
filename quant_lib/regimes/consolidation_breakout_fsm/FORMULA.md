# `consolidation_breakout_fsm/v1.py` 数学定义与白话说明

> 遵循 `AGENTS.md` / `D-59` / `D-75` / `D-76` / `D-77`：纯连续 K 线（OHLC）构建，**零止损、零盈亏字段、零 `entries/` 导入、零日历时间参数**；通过 `p0 = C[0]` 原点平移与 `ATR_14` 归一化保证大数镜像与缩放精确零差。

## 1. 选型前备选数学刻画对比（3 选 1 + 融合）

针对 `STR-V2-0012/S-0744`（菜籽油 `3m` 58 棒盘整块）与 `STR-V2-0012/S-0584`（碳酸锂 `60m` 98 棒盘整块）对比趋势对照 `S-0746`（中证1000 `3m`）：

1. **Choppiness Index $CI_W$（锯齿路径熵）**：
   $$CI_W(t) = 100 \cdot \frac{\log_{10}\left(\sum_{k=t-W+1}^{t} TR_k \;/\; \text{Box}_W(t)\right)}{\log_{10} W}, \quad \text{Box}_W(t) = \max_{[t-W, t]} H - \min_{[t-W, t]} L$$
   - 刻画同一波动盒内 K 线累计真实波幅走了多少倍折返路径（盘整中位数 `62.4~65.4`，纯趋势 `40~51`）。
2. **扩散压缩度 $rn_W$（布朗随机游走尺度比）**：
   $$rn_W(t) = \frac{\text{Box}_W(t)}{\sqrt{W} \cdot ATR_{14}(t)}$$
   - 正常随机游走扩散尺度约 $\sqrt{W} \cdot ATR$；紧缩盘整被压在 `0.55~0.75`，单边扩展通常 `> 1.00~1.89`。
3. **有效效率比 $ER_W$ + 穿均线翻转次数 $\text{flips}_W$（均值回归频率）**：
   $$ER_W(t) = \frac{|C_t - C_{t-W}|}{\sum_{k=t-W+1}^{t} |C_k - C_{k-1}|}, \quad \text{flips}_W(t) = \#\{k \in [t-W+1, t] : \operatorname{sgn}(C_k - MA_{35,k}) \neq \operatorname{sgn}(C_{k-1} - MA_{35,k-1})\}$$
   - 把“单边慢爬”与“反复穿越 `MA35` 均值回归”区分开（`S-0744/S-0584` 盘整 `flips = 7~12`，`S-0746` `flips = 0~2`）。

**最终方案**：四重并发联合判定单根盘整棒 `is_cons_bar[t]`，杜绝单一指标在宽喇叭或窄阶梯中误判：
$$\text{is\_cons\_bar}(t) \iff CI_{40}(t) \ge 56.0 \;\land\; rn_{40}(t) \le 0.90 \;\land\; \text{flips}_{40}(t) \ge 4 \;\land\; ER_{40}(t) \le 0.20$$

## 2. 四态因果状态机（`CONS_FSM_STATES`）

| 状态码 | 状态名 | 含义与流转规则 |
|---:|---|---|
| `0` | `C0_TREND_OR_OPEN` | 非盘整默认态。累计连续 `is_cons_bar` 棒数 `cons_streak >= min_cons_streak (3)` 时进入 `C1`，初始化盘整盒 `(core_hi, core_lo, core_mid)` 与 `cons_len = cons_streak`。 |
| `1` | `C1_CONSOLIDATION` | **盘整进行中**。只要 `is_cons_bar=True` 就累加 `cons_len`、更新 `last_cons_bar` 与外扩盒子极值；若 `is_cons_bar=False`，只要收盘仍在中轴 `±1.20 ATR` 内且 `CI >= 52.0` 则继续滞留 `C1`。一旦脱离滞留区且满足单向离箱：<br>- `dep_dir = +1`: `(c_rel - core_mid > 1.20 * ATR and v_tilde_35 > 0.10)` 或 `c_rel > core_hi`<br>- `dep_dir = -1`: `(core_mid - c_rel > 1.20 * ATR and v_tilde_35 < -0.10)` 或 `c_rel < core_lo`<br>则转入 `C2`；否则（无方向大扩震荡）回退 `C0`。 |
| `2` | `C2_POST_CONS_DEPARTURE` | **刚出盘整的初破发力窗口**（`bars_since_cons = t - last_cons_bar <= max_dep_bars (35)`）。同步追踪是否已正式破箱沿 `box_broken`。若重新连续出现 `min_cons_streak` 根盘整棒则退回 `C1`（假突破回箱）；若反向击穿盘整中轴（`dep_dir * (c_rel - core_mid) < -0.50 * ATR`）则复位 `C0`；超过 `35` 根仍未回箱则演化为 `C3`。 |
| `3` | `C3_TREND_MATURED` | **远离盘整的成熟趋势**。重新连续盘整 `min_cons_streak` 根回 `C1`，或参考均线 `MA35` 速度翻反（`dep_dir * v_tilde_35 < -0.10`）复位 `C0`。 |

## 3. 在看什么 / 怎么算 / 什么时候会错

- **在看什么**：行情是不是刚经历了一段“低效率、高折返、反复穿均线、幅度压缩”的大块横盘，并且此刻正处于刚脱离盘整区的初破发力窗口（`C2`）。
- **怎么算**：全过程仅使用连续 OHLC 棒序、40 棒滑动盒与 `MA35` 速度 `v_tilde`，无任何自然时间参数，也不碰任何入场形态与止损盈亏。
- **什么时候会错**：① 短周期内仅 `10~15` 根紧凑旗形停顿（未满 `W=40` 与多波穿越 `flips >= 4`）不会触发 `C1`；② 极宽锯齿喇叭口（振幅超出 `0.90 * sqrt(40) * ATR ≈ 5.7 ATR`）会因 `rn > 0.90` 被判定为非压缩震荡；③ `C2` 允许“远离中轴 `>1.20 ATR` 且 `MA35` 同向”在正式破箱沿之前提前亮灯，严格要求破箱沿的场景需在门控显式打开 `require_box_broken=True`。
