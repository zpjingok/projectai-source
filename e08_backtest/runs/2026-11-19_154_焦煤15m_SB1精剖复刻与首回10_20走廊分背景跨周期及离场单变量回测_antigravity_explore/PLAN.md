# Run 154 Explore 方案：焦煤 15m S-B1(5/10) 精剖复刻 + 首回 10-20 走廊分背景跨周期及离场单变量回测

- **Run ID**：`154`（`_explore` 探索轮）
- **数据截点（`D-61` 钉死）**：`DATA_CUTOFF = "2026-11-20T02:00:00+08:00"`
- **数据分段锁定**：
  - **仅使用 `Design_2025_2026`（`entry_close_ts >= 2025-01-01T00:00:00+08:00`）**；
  - 严禁触碰、评估或报告 `Val_Pre2025`（`< 2025-01-01`）与 `MT4`（`Val_Look_Count_Increment = 0`、`MT4_Look_Count_Increment = 0`）。
- **市场范围**：`market-data/curated/tianqin/` 全部 `15` 个天勤加权期货品种 × 全部 `9` 个周期（`3m, 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d`），默认多空镜像对称。
- **D-59 豁免说明**：ZPJ 本轮明确指示“d59 不需要了，不用认图，你直接跑”，跳过人工看图确认直接执行小项 2 / 3 / 4 与 `S-B1(5/10)` 精剖复刻回测。

---

## 一、研究问题与双标尺解剖锚点

1. **实盘锚点精剖**：为什么影子策略 `S-B1_StepBE_W25` 在 `KQ.i@DCE.jm · 15m · 2026-11-19 21:15`（`j=8805`，多头）精确触发并抓取后续拉升，而 `S-B1` 的相同 `(5,10)` 引擎在 `KQ.i@SHFE.sn · 240m · 2026-11-17 20:00`（`j=8025`，空头）是否同样命中？
2. **零魔数复刻（消除 `S-B1` 中的 ~12 个经验浮点数，思考 3 种数学刻画并记录入想法池 `#33`）**：
   在镜像坐标系 `(o, h, l, c, ma)`（目标方向恒为正、`side=-1` 取负并交换 `h/l`）下，状态机追踪 `MA5 > MA10` 段内：进入段或 `g5_10` 创新高时刷新峰值 `pk_g` 并清零波段标记 `saw_shrink / saw_touch_m5 / pb_low`；当 `g5_10[j] < g5_10[j-1]` 时记 `saw_shrink=True`，当 `l[j] <= m5[j]` 时记 `saw_touch_m5=True`，持续记录 `pb_low = min(pb_low, l[j])`。若同段内上次触发后 `g5_10` 再次扩口创新波峰后再收缩，可记录波次 `wave_ord`（`W1` 为交叉后首次、`All` 含二次及以上浅回踩）。公共零常数载体与 K 线条件：
   - `carrier_ok = (m5 > m10 > m20) & (dm10 > 0) & (dm20 > 0) & (dg10_20 > 0)`
   - `candle_ok = (c > o) & (c > m5)`
   - `fast_ok = (dm3 > 0) & (dm5 > 0)`
   - 零常数止损：`sl_mir = pb_low - tick`，`stop_dist = max(c - sl_mir, tick)`，`risk = max(stop_dist, 0.5 * atr_eff, tick)`。
   **3 种数学刻画**：
   - **刻画 A（主选，`CharA_ZC510_Curv`）**：`carrier_ok & candle_ok & fast_ok & saw_shrink & saw_touch_m5 & (dm5[j] > dm5[j-1])`（`MA5` 二阶导/曲率转正，不等待慢一步的 `dg5_10 > 0`）；区分 `ZC510_Curv_W1`（交叉后首回）与 `ZC510_Curv_All`（含后续扩口后再回踩）。
   - **刻画 B（消融对照，`CharB_ZC510_GapTurn`）**：`carrier_ok & candle_ok & fast_ok & saw_shrink & (g5_10[j] > g5_10[j-1])`（纯等待双线间距重新扩口，`g5_10` 一阶差分为正）。
   - **刻画 C（消融备选，`CharC_ZC510_TouchHalf`）**：`carrier_ok & candle_ok & fast_ok & saw_shrink & saw_touch_m5 & (2.0 * g5_10[j] <= pk_g or l[j] <= m5[j] or l[j-1] <= m5[j-1])`（触碰 `MA5` 且间距回撤至少 `1:2` 或正穿回 `MA5` 上方）。
3. **小项 2（背景拆抽屉 × 全 9 周期 × 同门控随机与 D-70 归因）**：
   - 将 `C1_BreakPeak`（`Run 153` 零魔数 `10-20` 走廊型）、`ZC510_Curv_W1 / All`、`ZC510_GapTurn`、`ZC510_TouchHalf`、`SB1_Exact_W25_510`、`SB1_Exact_W25_Full` 统一按 `MA60` 对齐度拆成 `DrawerA_MA60`（`m35 > m60 & dm60 > 0`，非逆河）与 `DrawerB_NonMA60`（非逆河）及 `CounterRiver_Only`，并并列报 `WithRiver / Tangle / CounterRiver`、全 `9` 个周期拆表、以及 `20` 种子同门控随机基准差（`策略 - 同门控随机`）与 `D-70` 区间归因（`BigTrend_Entry / PureSWave_Entry / Chop_Entry`）。
4. **小项 3（`1x TF 10-20` vs `2x~3x TF 5-10-20` 同波段 1 对 1 入场对比）**：
   - 在 `7` 组大/小周期配对（`5m->15m`, `10m->30m`, `15m->60m`, `30m->120m`, `60m->120m`, `60m->240m`, `120m->240m`）上固定 `StepBE`，检验同波段 1 对 1 配对时 `1x TF C1_BreakPeak`（早入场/窄止损 vs 噪声被扫）与 `2x~3x TF ZC510_Curv / SB1(5/10)` 的触发时间差、入场价位差、止损大小、配对期望差及各自独立独占单质量。
5. **小项 4（固定入场：`StepBE` vs `Wait3R` 离场单变量对照）**：
   - 在完全相同的入场信号集合上比较 `X-CH3_StepBE` 与 `X-CH3_Wait3R`（区分 `All_NonCR`、`DrawerA_MA60`、`DrawerB_NonMA60`），检查配对 `ΔAvgR`、肥尾（`>=3R`）保留与回撤/等 `15%` 回撤年化 (`Eq15%DD`) 差异。

---

## 二、预注册预测、失败标准与验收表（跑前冻结）

### 预注册预测与失败标准
- **P0（硬前置自检 · 失败则立即终止）**：
  1. `30` 点随机因果截断差异 `= 0`（含 `min_j` 切片优化与全长扫描差异 `= 0`）；
  2. 全量价格取反镜像对称差异 `= 0`、`StepBE / Wait3R` 离场模拟器镜像误差 `<= 1e-9`；
  3. 锚点命中率：`ZC510_Curv` 与 `SB1_Exact_510` 均在 `KQ.i@DCE.jm 15m @ 2026-11-19T21:15`（多）与 `KQ.i@SHFE.sn 240m @ 2026-11-17T20:00`（空）精确当根触发。
- **P1（零魔数复刻 & 小项 2 分背景/跨周期）**：
  - 预期 `ZC510_Curv_All` 与 `SB1_Exact_W25_510` 高度重合且在消除 ~12 个经验常数后表现接近或更优；预期 `CharB_ZC510_GapTurn` 明显晚 1~2 根、止损扩大且表现弱于 `CharA_Curv`；预期 `CounterRiver_Only` 劣于 `NonCR`。
  - **失败标准**：若 `C1_BreakPeak` 或 `ZC510_Curv` 在 `All_NonCR` 全部两个主抽屉下 `D-57` 年化均 `<= 0`，或绝大多数周期（`<= 3/9`）均低于同门控随机基准，则认定该识别原型无独立入场增量。
- **P2（小项 3 跨尺度配对）**：
  - 客观检验假设：尺度 `1:2~1:3` 映射成立时，配对交易下 `1x TF C1_BreakPeak` 与 `2x~3x TF ZC510_Curv` 存在稳定领先/止损/盈亏差异；若二者独立触发重合率极低或某一侧因短止损成本摩擦显著负期望，如实记录负向结果。
- **P3（小项 4 离场对照）**：
  - 客观检验假说：`DrawerA_MA60` 顺大均线背景下的趋势单是否更受益于 `Wait3R` 吃肥尾，而 `DrawerB_NonMA60` 是否更受益于 `StepBE` 锁保本降回撤。

### 事前验收指标口径表（本轮仅研究，资金准入风险限额待 ZPJ 确认）
| 项目 | 约定口径 |
| :--- | :--- |
| 数据区间 | `Design_2025_2026`（`entry_close_ts >= 2025-01-01T00:00:00+08:00` 至 `DATA_CUTOFF`）；`Val_Pre2025` 与 `MT4` 严格不看 |
| 资金 / 仓位 | 复用 `r123.evaluate_standalone_account` 统一口径：初始净值 `1,000,000`，单笔固定 `0.5% = 5,000`（`1R`），`K=1` 非冲突过滤（同一持仓平仓或进入保本释放） |
| 成本口径 | 并列报告 **`D-57` 实测费滑**（`cn-futures-costs-2026-11-11.md` / `r123.load_full_cost_table()` 日内与隔夜口径）及 **`2 tick` 压力测试** |
| 物理门槛 | 主口径 `G_14t_W25`（`stop_dist <= 2.5*ATR` 且 `3m..30m` 满足 `stop_ticks >= 14.0`）；附敏感性无 `14t` 对照 `G_NoMinT_W25`（均不少于 `30` 笔已平仓交易才计可靠评估） |
| 核心指标 | 笔数、胜率、`D-57` 年化 (`ann_ret_pct`)、`2t` 总 R (`sum_r`) 与年化、最大回撤 (`MaxDD%`)、等 `15%` 回撤缩放年化 (`Eq15%DD`，仅作历史等风险比较)、盈利因子 (`PF`) |
| 归因对照 | 同门控（`RandPool_C1` / `RandPool_510` 匹配对应抽屉与门槛）`20` 种子计数匹配 `K=1` 随机中位数及 `策略 - 随机` 差值与诊断 `z` 值；`D-70` 入场区域（`BigTrend / PureSWave / Chop`）；Module 2/3 均作严格单变量 1 对 1 配对比较 |
| 评估节点 | 本轮探索完成后输出可复现 `results_run154.json`、`build_report_run154.py`、`report.md` 及预览用 `workbench_signals_run154.json`，不修改 `live_monitor/` 实盘/影子配置与 `STRATEGY_ROSTER.md` |
