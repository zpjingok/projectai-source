# CORE.MA_CONTRIBUTION — 均线主动/滚出贡献分解与 R14/R15-A 契约（V1.0）

- **模块编号**：`CORE.MA_CONTRIBUTION`（P0 最小公共计算核心）
- **核心自由参数（`3 <= 5`）**：`ma_periods`（11 线冻结）、`vol_denom_period = 60`（`ATR60_raw`）、`anchor_mode ∈ {FIXED_CAUSAL_K, RUNNING_TROUGH_ASOF}`

## 1. 单棒精确恒等式（共用当棒 $A_t$）
对任意均线周期 $n$，将单棒二阶变化精确拆解为“现价主动推进项”与“窗口最旧价格滚出项”：
$$I_{n,t} = \frac{s\,(C_t - C_{t-1})}{n A_t}, \qquad R_{n,t} = -\frac{s\,(C_{t-n} - C_{t-n-1})}{n A_t}$$
$$T_{n,t} = I_{n,t} + R_{n,t} = \frac{s\,\Delta^2 MA_n(t)}{A_t}$$
对应精确整数分子：$I_{\mathrm{num}} = s\,(C_{\mathrm{int},t} - C_{\mathrm{int},t-1})$，$R_{\mathrm{num}} = -s\,(C_{\mathrm{int},t-n} - C_{\mathrm{int},t-n-1})$，$T_{\mathrm{num}} = I_{\mathrm{num}} + R_{\mathrm{num}} = B_{n,t}$。

> **11 列单棒主动项单一线性自由度披露（Rank-1 Disclosure）**：跨全部 11 条均线，$I_{n,t} = \frac{1}{n}\cdot \frac{s\Delta C_t}{A_t}$，即 $n I_{n,t} \equiv m I_{m,t}$，11 列单棒主动项构成严格秩 1（`true_linear_degrees_of_freedom = 1`），严禁在下游统计模型中当作 11 个独立特征自由度。

## 2. $k$ 棒恢复望远镜恒等式（共用当棒 $A_t$）
对任意合法因果跨度 $k \ge 0$，所有分项**必须共用当棒分母 $A_t = ATR60_{\mathrm{raw}}(t)$**：
$$I_{n,t}^{(k)} = \frac{s\,(C_t - C_{t-k})}{n A_t}, \qquad R_{n,t}^{(k)} = -\frac{s\,(C_{t-n} - C_{t-n-k})}{n A_t}$$
$$T_{n,t}^{(k)} = I_{n,t}^{(k)} + R_{n,t}^{(k)} = \frac{s\,[\Delta MA_n(t) - \Delta MA_n(t-k)]}{A_t}$$
**硬禁令**：严禁将 $T_{n,t}^{(k)}$ 写作 $v_n(t) - v_n(t-k)$，该写法在 $A_t \ne A_{t-k}$ 时会混入波动率变化 $\Delta ATR60$ 破坏精确望远镜恒等式。

## 3. R14 有向运行低谷锚点策略（`RUNNING_TROUGH_ASOF`）
支持两种严格因果锚点模式：`FIXED_CAUSAL_K`（调用方指定固定因果 $k \ge 1$）与 `RUNNING_TROUGH_ASOF`：
$$t^* = \max \arg\min_{s_0 \le j \le t} s\,(C_{\mathrm{int},j} - C_{\mathrm{int},j-n}), \qquad k = t - t^*$$
硬性边界锁：
1. **必须保留方向符号 $s$**：做空（$s=-1$）镜像下忽略 $s$ 会错误锚定相反极值，破坏多空对称性。
2. **并列最值取最近棒（`max argmin`）**：若区间 $[s_0, t]$ 内多个棒并列最小有向斜率，严格取最大下标 $j$（最接近当前棒 $t$）。
3. **历史不完整强制 `UNKNOWN`**：$s_0$ 须为已合法确认的观察起点；若 $[s_0 - n, t]$ 存在任何无效棒、`gap_break` 或 $s_0 < n$，**必须输出 `recovery_window_state = UNKNOWN` 与连续量 `null`**，严禁悄悄缩短观察区间。
4. **$k = 0$ 显式边界**：当 $[s_0, t]$ 历史完整且 $t^* = t$（即 $k = 0$，当前棒本身创区间有向斜率新低）时，严格输出：
   - `active_k_contribution = 0.0`
   - `rolloff_k_contribution = 0.0`
   - `total_k_recovery = 0.0`
   - `window_length = 0`
   - `recovery_window_state = AT_RUNNING_TROUGH`

## 4. R15-A 七态精确整数贡献分类（`contribution_regime_state`）
由精确整数分子 $(I_{\mathrm{num}}, R_{\mathrm{num}}, T_{\mathrm{num}} = I_{\mathrm{num}} + R_{\mathrm{num}})$ 唯一判定（历史不完整或输入非法先判 `UNKNOWN`）：

| 状态 `contribution_regime_state` | 精确整数判据 | 客观几何含义 |
|---|---|---|
| `ACTIVE_DOMINANT` | $T_{\mathrm{num}} > 0,\; I_{\mathrm{num}} > 0,\; R_{\mathrm{num}} \le 0$ | 现价主动顺向推进主导恢复（克服或无视滚出） |
| `CO_DRIVEN` | $T_{\mathrm{num}} > 0,\; I_{\mathrm{num}} > 0,\; R_{\mathrm{num}} > 0$ | 现价顺向推进与旧低谷滚出同向共振 |
| `PASSIVE_ROLLOFF_ONLY` | $T_{\mathrm{num}} > 0,\; I_{\mathrm{num}} \le 0,\; R_{\mathrm{num}} > 0$ | 纯被动滚出回声（现价未涨甚至回落，全靠旧跌势滚出） |
| `COUNTERACTED_ACTIVE_POS` | $T_{\mathrm{num}} \le 0,\; I_{\mathrm{num}} > 0,\; R_{\mathrm{num}} < 0$ | 现价顺向推升但被旧主推峰值滚出压制（抵消态 A） |
| `COUNTERACTED_ACTIVE_NEG` | $T_{\mathrm{num}} \le 0,\; I_{\mathrm{num}} < 0,\; R_{\mathrm{num}} > 0$ | 旧跌势滚出利好但现价更猛烈逆向恶化（抵消态 B） |
| `NON_RECOVERING` | $T_{\mathrm{num}} \le 0,\; I_{\mathrm{num}} \le 0,\; R_{\mathrm{num}} \le 0$ | 主动与滚出均无正贡献 |
| `UNKNOWN` | 输入非法或窗口不完整 | 缺失 / 预热未满 / 断裂 |

**严禁将 `COUNTERACTED_ACTIVE_POS` 与 `COUNTERACTED_ACTIVE_NEG` 合并为单一 `COUNTERACTED` 状态**，二者在交易动力学上代表截然相反的受力方向。

## 5. 与历史 `window_queue_pinch_v2` 的隔离边界
仅提炼精确窗口滚出贡献几何原语入本模块；`window_queue_pinch_v2` 中的旧策略否决阈值（`theta_pk=0.85`、`ret_ratio<=0.55/0.65`、`Q_pre<=0.15`）、处女浪 0 豁免与 `q_pre=99.0` 哨兵值一律剔除在公共核心之外。
