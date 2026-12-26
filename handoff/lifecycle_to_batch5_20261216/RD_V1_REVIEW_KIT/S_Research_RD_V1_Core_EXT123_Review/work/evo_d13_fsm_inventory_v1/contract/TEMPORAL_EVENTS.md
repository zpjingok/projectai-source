# CORE.TEMPORAL_EVENTS — 五态生命周期、七种传导拓扑与双时间戳契约（V1.0）

- **模块编号**：`CORE.TEMPORAL_EVENTS`（P0 最小公共计算核心）
- **核心自由参数（`2 <= 5`）**：`weaken_threshold_int = 0`（零自由阈值：`D_{n,t} <= 0` 弱化，`D_{n,t} > 0` 恢复）、`ma_periods`（11 线冻结）

## 1. Per-MA 五态客观生命周期（Layer B）
为每条均线 $n \in \{3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600\}$ 独立维护因果五态 `temporal_lifecycle_state`：
1. `NEVER_WEAK`：自观察起点起从未出现 $D_{n,t} \le 0$（一直维持顺向推进）。
2. `WEAK_UNRECOVERED`：曾进入 $D_{n,t} \le 0$ 且尚未出现 $D_{n,t} > 0$ 恢复。
3. `RECOVERED`：经历弱化（或恢复后再次失效）后，已重新出现 $D_{n,t} > 0$ 并维持至今。
4. `RECOVERED_THEN_FAILED`：曾达到 `RECOVERED`，后续又出现 $D_{n,t} \le 0$ 再次失效。
5. `UNKNOWN`：历史不足、`gap_break` 重置或输入非法。

**状态转移规则与多次往返追加**：
- `NEVER_WEAK` 遇 $D_{n,t} \le 0$ → `WEAK_UNRECOVERED`（追加事件 `WEAKEN_START`）
- `WEAK_UNRECOVERED` 遇 $D_{n,t} > 0$ → `RECOVERED`（追加事件 `RECOVER_CONFIRMED`）
- `RECOVERED` 遇 $D_{n,t} \le 0$ → `RECOVERED_THEN_FAILED`（追加事件 `RECOVERY_FAILED`）
- `RECOVERED_THEN_FAILED` 遇 $D_{n,t} > 0$ → `RECOVERED`（追加新一条 `RECOVER_CONFIRMED`，递增 `roundtrip_cycle_index`，**严禁覆盖或删改前序事件**）

## 2. 彻底修复 `POOL30 T03` 退化缺陷
在既有 `work/evo_d13_l2_pool30_v1/src/l2_features.py#L198-L209` 中，当核心层（`MA20/MA35`）从未转弱时 `_obs_tau_for_pred(seq, 'core')` 返回 `None`，导致 `T03` 直接输出 `0.0`，将以下四种完全不同的事实混压为同义零值：
1. 核心层 `NEVER_WEAK`；
2. 尚未恢复（右删失 `WEAK_UNRECOVERED`）；
3. 快层与核心层同棒恢复（$\tau_{\mathrm{fast}} == \tau_{\mathrm{core}}$）；
4. 数据缺失（`UNKNOWN`）。

本模块保留既有 `POOL30 T01..T08` 作为历史冻结对照基准，在新公共层通过上述五态枚举 + 只追加事件流物理拆解四类情形，杜绝信息混压。

## 3. 多拓扑传导平权登记（严禁预设单一真值顺序）
对照历史 `seq_arc_cascade_v2`、`ma_cascade_v3` 与 `scurve_evolved_v2`，本模块无偏见客观记录全部 7 类传导模式，下游分析按事件时间戳自行归类：
1. `MODE_1_FAST_LEAD_OUTWARD`：快线领先恢复并逐层向外传导至中慢线；
2. `MODE_2_MID_OUTWARD_DOME_CAP`：中层（如 `MA35`）先走圆弧并由内向外传导；
3. `MODE_3_NESTED_SUB_ARC_IN_MACRO_ARC`：大圆弧内部嵌套局部小圆弧；
4. `MODE_4_SAME_BAR_MULTI_LAYER_RECOVERY`：多层均线在同一根 K 线同时恢复（并列时间戳）；
5. `MODE_5_FAST_S_UNDER_MID_NEVER_WEAK`：中层保持 `NEVER_WEAK` 下快线独立走完 S 曲线；
6. `MODE_6_INVERTED_ORDER_CONDUCTION`：慢层早于快层恢复（顺序颠倒）；
7. `MODE_7_RECOVER_THEN_FAIL_ROUNDTRIP`：恢复后再度失效并二次恢复的往返轨迹。

## 4. 四重因果时间戳不等式硬锁（Layer C）
每条 Layer C 事件必须携带四个整数时间戳，且强制满足：
$$\mathrm{event\_time} \le \mathrm{observed\_at} \le \mathrm{confirmed\_at} \le \mathrm{available\_at}$$
- 任意实时查询时刻 $\tau$ **严禁访问任何 `confirmed_at > τ` 或 `available_at > τ` 的事件**。
- 禁止在未来确认事件后回写修改过去某根 K 线的历史状态或重排旧事件 `event_seq_id`。
