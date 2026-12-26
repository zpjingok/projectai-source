# CAUSAL_CLOCK — 预热阶梯、同约连续性与 8 类 `UNKNOWN_*` 契约（V1.0）

## 1. 单调因果时钟与 `release_seq` 铁律
每根输入 K 线须显式携带四个时间戳：
$$\mathrm{open\_ts} < \mathrm{close\_ts} \le \mathrm{available\_at} \le \mathrm{decision\_at}$$
- **决策可见性**：任何公共核心模块在决策时刻 $\tau$ 仅允许消费 `available_at <= τ` 的已收盘同约 K 线；跨周期参考（如未来扩展多周期）一律按大周期 `close_ts <= τ` 对齐。
- **`release_seq` 诚实标记**：当接入实盘/带序号行情源时记录单调递增的交易所/馈送序列号；当底层历史档案（如天勤历史 Parquet）无可靠序列源时，**必须显式记为 `"UNKNOWN"`，严禁凭空伪造递增序号**。
- **D-75 棒序与日历隔离**：所有计算与状态转移严格按段内连续棒序 `bar_idx_in_segment` 运行，严禁在公共核心层硬编码自然钟点、星期或交易所节假日日历。

## 2. 精确预热阶梯（叠加 `ATR60_raw` 与同约连续性）
设 `streak_valid` 为当前合约段 `segment_id` 内自起点或最近一次 `gap_break` / 无效棒重置后的连续有效 K 线计数：

| 计算量 / 模块 | 纯整数/均线自身预热 | 叠加 `ATR60_raw` 预热 | 备注 |
|---|---:|---:|---|
| 均线水平 `MA_n(t)` | `N` | `max(N, 61)`（如需 ATR 归一化） | 严禁部分窗口平均 `mean(x[:i+1])` |
| 一阶斜率 `v_n(t)`, `V_n(t)` 与过零 | `N + 1` | `max(N + 1, 61)` | 需同时具备 $C_t$ 与 $C_{t-n}$ |
| 二阶加速度 `a_n(t)`, `A_n^scaled`, R15-B 九格, 1 棒贡献 | `N + 2` | `max(N + 2, 61)` | 需同时具备 $D_{n,t}$ 与 $D_{n,t-1}$ |
| 局部窗口统计 / 30 棒滚动背景参照 | `N + 31 .. N + 33` | `max(N + 31 .. N + 33, 61)` | 对应历史弧度/斜率滑动背景 |
| $k$ 棒恢复贡献 $I^{(k)}, R^{(k)}, T^{(k)}$ | `N + k + 1` | `max(N + k + 1, 61)` | 须 $[s_0 - N, t]$ 区间 100% 无断裂 |
| 相邻对 $(a, b)$ 间距 $G_{a,b}$ / 开口 $O_{a,b}$ / R16 | `b`（间距）；`b + 1`（开口与 $\Delta G_{\mathrm{int}}$） | `max(b + 1, 61)` | 仅限 10 组授权相邻对 |
| `BASE30` ME 与 `me_pullback_quiet_l2_v1` | `80`（背景窗 `B=80`） | 独立于 `ATR60_raw` | `ATR14_safe` 仅限 ME/限板保护 |

## 3. 四项严禁行为（物理禁止）
1. **严禁插值填补缺失 K 线**：缺棒或停盘槽位仅标记 `is_placeholder_or_halt = true` 与 `gap_break = true`，随后清零连续有效计数重新预热。
2. **严禁借用旧主力合约价格拼接预热**：每个 `segment_id` 必须使用同一 `contract_id` 的真实历史预热（`PRE_MAIN_WARMUP`），严禁跨合约贴补或按跳空百分比拼接。
3. **严禁借用品种指数合约（`KQ.i@` / `KQ.m@`）填补主力单合约预热**。
4. **严禁事后回填或覆写历史状态**：确认延迟 `confirmed_at > event_time` 时，事件只在 `confirmed_at` 当棒发布，绝不修改过去棒的记录。

## 4. 八类标准 `UNKNOWN_*` 原因枚举（禁止用 `0.0` 或哨兵数掩盖）
1. `UNKNOWN_INSUFFICIENT_WARMUP`：同约连续有效棒数尚未达到该指标所需预热门槛。
2. `UNKNOWN_GAP_BREAK_RESET`：遇到数据缺失或连续性断裂触发重置，需重新累积预热。
3. `UNKNOWN_INVALID_OHLC_OR_PLACEHOLDER`：输入 OHLC 非有限值、违反 `L <= O,C <= H` 或为停盘占位槽位。
4. `UNKNOWN_ZERO_ATR_DENOMINATOR`：`ATR60_raw <= 0`（或连续一字板导致分母为零），禁止 `max(atr, 1e-12)` 静默伪造极大值。
5. `UNKNOWN_INCOMPLETE_TROUGH_WINDOW`：R14 运行低谷区间 $[s_0, t]$ 内存在缺失或无效斜率棒，严禁悄悄缩短区间。
6. `UNKNOWN_CONTRACT_CONTINUITY_BOUNDARY`：跨主力换月或分段截点边界，不允许跨段延续状态。
7. `UNKNOWN_ME_PRECONDITION_UNMET`：ME 背景未激活、回调过短或局部零分母（继续保留细粒度 `UNKNOWN_BG_* / UNKNOWN_PB_*`）。
8. `UNKNOWN_UNAVAILABLE_EXTERNAL_CLOCK_SOURCE`：缺少权威外部序列号源（专用于 `release_seq = "UNKNOWN"`）。
