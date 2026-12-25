# CORE.MA_KINEMATICS — 精确整数均线运动学契约（V1.0）

- **模块编号**：`CORE.MA_KINEMATICS`（P0 最小公共计算核心）
- **适用范围**：完整 11 条均线 `{3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600}` × 5 档周期平权 `{5m, 10m, 15m, 30m, 60m}`（首个工程验真场景锁定 `D10 × 30m`）
- **核心自由参数（`2 <= 5`）**：`ma_periods = [3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600]`，`vol_denom_period = 60`（`ATR60_raw`）

## 1. 精确整数底座与公共波动分母
设方向符号 $s \in \{+1, -1\}$，精确整数收盘价 $C_{\mathrm{int},t}$ 按 `BASE30` 冻结尺度 `price_scale = 10000` 表示，公共主波动分母为：
$$A_t = ATR60_{\mathrm{raw}}(t) = \frac{1}{60}\sum_{j=t-59}^{t} TR_j > 0$$
所有方向符号、加减速符号与过零判定一律采用任意精度整数算术，严禁使用浮点舍入判定过零或符号翻转。`ATR_safe` 严格隔离于涨跌停/止损边界场景，严禁替换主运动分母 $A_t$。

## 2. Layer A：双速度尺度与加速度连续量
对任意均线周期 $n \in \{3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600\}$，定义有向整数一阶与二阶分子：
$$D_{n,t} = s\,(C_{\mathrm{int},t} - C_{\mathrm{int},t-n}), \qquad B_{n,t} = D_{n,t} - D_{n,t-1}$$
四项连续输出共同采用当棒 $A_t$ 归一化：
1. 原始每棒斜率 `slope_atr_raw`：
   $$v_n(t) = \frac{s\,\Delta MA_n(t)}{A_t} = \frac{D_{n,t}}{n \cdot \mathrm{price\_scale} \cdot A_t}$$
2. 周期归一化速度 `velocity_pool30`（与 `POOL30` $V_n$ 严格对齐）：
   $$V_n(t) = n\,v_n(t) = \frac{D_{n,t}}{\mathrm{price\_scale} \cdot A_t}$$
3. 原始每棒加速度 `acceleration_atr_raw`：
   $$a_n(t) = \frac{s\,\Delta^2 MA_n(t)}{A_t} = \frac{B_{n,t}}{n \cdot \mathrm{price\_scale} \cdot A_t}$$
4. 周期归一化加速度 `acceleration_period_scaled`：
   $$A_n^{\mathrm{scaled}}(t) = n\,a_n(t) = \frac{B_{n,t}}{\mathrm{price\_scale} \cdot A_t}$$

> 严禁以 $v_n(t) - v_n(t-1)$ 替代 $a_n(t)$，以免混入相邻棒 $\Delta ATR60$ 漂移项。

## 3. Layer B：R15-B 九格精确整数符号状态机
在判定符号前先校验输入合法性（历史不足、`valid_ohlc == False`、`gap_break` 重置或非有效收盘价时一律直接输出 `UNKNOWN`）。对合法整数对 $(\sigma_v, \sigma_a) = (\operatorname{sgn}(D_{n,t}), \operatorname{sgn}(B_{n,t})) \in \{-1, 0, +1\}^2$，双射映射至九格离散状态 `kinematics_sign_state`：

| $\sigma_v = \operatorname{sgn}(D_{n,t})$ | $\sigma_a = \operatorname{sgn}(B_{n,t})$ | 离散状态 `kinematics_sign_state` | 客观运动语义 |
|---:|---:|---|---|
| `+1` | `+1` | `POS_ACCELERATING` | 顺向推进且加速增强 |
| `+1` | `-1` | `POS_DECELERATING` | 顺向推进但动能减速 |
| `+1` | `0` | `POS_STABLE` | 顺向匀速推进 |
| `-1` | `-1` | `NEG_ACCELERATING` | 逆向运动且加速恶化 |
| `-1` | `+1` | `NEG_DECELERATING` | 逆向运动但减速吸收 |
| `-1` | `0` | `NEG_STABLE` | 逆向匀速运动 |
| `0` | `+1` | `FLAT_TURNING_POS` | 走平且向上/顺向转折 |
| `0` | `-1` | `FLAT_TURNING_NEG` | 走平且向下/逆向转折 |
| `0` | `0` | `FLAT` | 严格走平且零二阶变化 |

## 4. Layer C：速度方向切换事件
- `VELOCITY_ZERO_CROSS_POS`：历史最近非零 $D_n < 0$ 且当棒 $D_{n,t} > 0$（同时兼容 `- -> +` 与 `- -> 0...0 -> +`）。
- `VELOCITY_ZERO_CROSS_NEG`：历史最近非零 $D_n > 0$ 且当棒 $D_{n,t} < 0$（同时兼容 `+ -> -` 与 `+ -> 0...0 -> -`）。
- 若前序一直为 `0`（尚无非零历史），首次进入非零仅初始化侧别，不伪造方向切换事件。

## 5. 流式接口与多空镜像约束
- 流式契约：`update(previous_state, visible_bar, causal_context, versioned_config) -> (Layer A, Layer B, Layer C)`，与全量批算满足连续量误差 $|x - y| \le 10^{-12} + 10^{-12}|y|$、离散状态与事件零差异。
- 多空加法镜像：在 $C'_{\mathrm{int},t} = 2P_0 - C_{\mathrm{int},t}$ 与 $s' = -s$ 下，$D_{n,t}$、$B_{n,t}$、四项连续量、九格状态与 Layer C 事件 100% 比特级一致。
- 预热门槛：速度与过零需同约连续有效棒数 $\ge \max(n+1, 61)$；加速度与九格状态需 $\ge \max(n+2, 61)$（纯整数符号需 $\ge n+2$）。
