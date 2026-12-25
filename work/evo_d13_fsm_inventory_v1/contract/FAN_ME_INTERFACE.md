# CORE.FAN_STRUCTURE & CORE.MARKET_ACTIVITY — 两项薄封装契约（V1.0）

本文档冻结两项不重复造轮子的薄封装模块接口：`CORE.FAN_STRUCTURE` 与 `CORE.MARKET_ACTIVITY`。

---

## 1. `CORE.FAN_STRUCTURE`（五层只读无门禁聚合器）
- **定位**：薄封装聚合层，核心自由参数 `1 <= 5`（冻结五层划分）。
- **冻结五层拓扑**：
  - `L0`（快线层）：`3, 5, 10`
  - `L1`（核心层）：`20, 35`
  - `L2`（中层）：`50, 60`
  - `L3`（大中层）：`120, 168`
  - `L4`（超慢层）：`300, 600`
- **只读与零准入过滤铁律**：
  1. 仅只读消费 `CORE.MA_KINEMATICS`、`CORE.MA_RELATION`（10 组相邻对）与 `CORE.TEMPORAL_EVENTS` 已发布输出，**严禁回写或重算底层均线**。
  2. **严禁设立慢线全局准入过滤门**：当新上市主力合约（如 2019 年底的 `CZCE.SA005`）尚不满足 `MA300/600` 预热时，`L4` 客观标为 `UNKNOWN`，`L0..L3` 照常发布完整客观状态，绝不因慢线未预热而屏蔽快中层行情。
  3. 仅输出各层客观覆盖状态（`READY | PARTIAL | UNKNOWN`）、就绪层数 `fan_layer_ready_count`（`0..5`）及有序相邻对统计；不输出“趋势可交易/不可交易”等策略裁决。

---

## 2. `CORE.MARKET_ACTIVITY`（`BASE30/POOL30` ME 与安静回调薄封装）
- **定位**：薄封装既有 `work/evo_d13_g0_base30_v1/src/me_engine.py` 与 `work/evo_d13_l2_pool30_v1/src/l2_features.py`（`me_pullback_quiet_l2_v1`），核心自由参数 `5 <= 5`（`k=5`, `B=80`, `bg_min=3/5`, `ratio_max=1/2`, `atr_safe_floor` 均继承 `BASE30` 冻结常量）。
- **硬性隔离与版本契约**：
  1. **完整保留细粒度枚举**：严禁将 `UNKNOWN_BG_INACTIVE`、`UNKNOWN_BG_MISSING`、`UNKNOWN_PB_TOO_SHORT`、`UNKNOWN_PB_ZERO_DENOM`、`UNKNOWN_INVALID_ANCHOR` 混压为 `FALSE` 或 `0.0`；必须原样保留 `TRUE`、`FALSE` 与全部 `UNKNOWN_*` 证据代码。
  2. **`ATR_safe` 严格隔离铁律**：`BASE30` 的 `atr14_safe = max(ATR14_raw, 2*tick, 1/4*ATR14_pre_lock)` 仅用于涨跌停锁板时的 ME/风险下界保护，**严禁替换 `CORE.MA_KINEMATICS / CONTRIBUTION / RELATION / PRICE_PATH_MINIMAL` 的主运动分解分母 `ATR60_raw`**。
  3. **锚点派生版本升级规则**：`me_pullback_quiet_l2_v1` 当前绑定于 `POOL30` 主推/回调区间 `[s0..t]`；一旦未来新研究改变主推或回调锚点定义，**必须升级派生版本号（如 `me_pullback_quiet_core_v2`）**，严禁覆写旧版 `me_pullback_quiet_l2_v1` 语义。
