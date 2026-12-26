# CORE.PRICE_PATH_MINIMAL — 零均线纯价格路径对照模块契约（V1.0）

- **模块编号**：`CORE.PRICE_PATH_MINIMAL`（P0 最小公共计算核心）
- **定位**：服务四级对照阶梯 `P1`（视野匹配纯价格基线），严格检验“均线/序时表达相对同等观察视野的纯 OHLC 价格路径是否存在净增量信息”。
- **核心自由参数（`2 <= 5`）**：`horizon_grid_matched_to_ma = [3, 5, 10, 20, 35, 60]`、`vol_denom_period = 60`（`ATR60_raw`）

## 1. 零均线依赖铁律
本模块输入严格限定为精确整数 OHLC（`open_int, high_int, low_int, close_int`）、`valid_ohlc`、`gap_break` 及公共波动分母 `atr60_raw`（仅由 TR 计算），**严禁读取任何 MA 数值、均线斜率、均线间距或均线事件状态**。

## 2. 十项纯价格路径连续与计数输出（Layer A）
设方向符号 $s \in \{+1, -1\}$，当前波动分母 $A_t = ATR60_{\mathrm{raw}}(t) > 0$，观察视野 $W \in \{3, 5, 10, 20, 35, 60\}$（或给定因果窗口 $[s_0, t]$）：
1. `signed_displacement_atr(W)`：有向净位移 $\frac{s(C_t - C_{t-W})}{A_t}$。
2. `path_length_atr(W)`：总路径长度 $\frac{1}{A_t}\sum_{j=t-W+1}^{t} |C_j - C_{j-1}|$。
3. `efficiency_ratio(W)`：路径效率比 $\frac{|C_t - C_{t-W}|}{\sum_{j=t-W+1}^{t} |C_j - C_{j-1}|} \in [0, 1]$（有效零波动分母为 0 时定义 `0.0`）。
4. `max_adverse_excursion_so_far`：因果窗口 $[s_0, t]$ 内截至当前的最大不利偏移（多头 $\frac{C_{s_0} - \min_{s_0 \le j \le t} L_j}{A_t}$，空头 $\frac{\max_{s_0 \le j \le t} H_j - C_{s_0}}{A_t}$，下限 `0.0`）。
5. `drawdown_from_running_extreme(W)`：自窗口运行有利极值到当前收盘的回撤幅度（多头 $\frac{\max H - C_t}{A_t}$，空头 $\frac{C_t - \min L}{A_t}$）。
6. `recovery_from_running_extreme(W)`：自窗口运行不利极值到当前收盘的反弹/恢复幅度（多头 $\frac{C_t - \min L}{A_t}$，空头 $\frac{\max H - C_t}{A_t}$）。
7. `signed_close_increment`：单棒有向收盘增量 $\frac{s(C_t - C_{t-1})}{A_t}$（同时是 `CORE.MA_CONTRIBUTION` 中 11 列单棒主动项 $I_{n,t}$ 的唯一秩 1 生成元）。
8. `range_atr`：当棒振幅 $\frac{H_t - L_t}{A_t}$。
9. `impulse_duration`：连续满足 $s(C_{\mathrm{int},j} - C_{\mathrm{int},j-1}) > 0$ 的当前顺向连阳/连阴棒数（非顺向置 `0`，`gap_break` 重置）。
10. `retracement_duration(W)`：当前窗口内距离最近运行有利极值已过去的棒数（创新极值时为 `0`）。

## 3. 对照公平性与预热边界
- 每项带视野 $W$ 的指标须满足同约连续有效棒数 $\ge \max(W + 1, 61)$ 且 $A_t > 0$，否则输出 `null` 并标明 `UNKNOWN_INSUFFICIENT_WARMUP` / `UNKNOWN_GAP_BREAK_RESET` / `UNKNOWN_ZERO_ATR_DENOMINATOR`。
- 多空加法镜像下（$H' = 2P_0 - L,\; L' = 2P_0 - H,\; C' = 2P_0 - C,\; s' = -s$），全部 10 项指标误差 $\le 10^{-12}$ 且计数项 0 差异。
