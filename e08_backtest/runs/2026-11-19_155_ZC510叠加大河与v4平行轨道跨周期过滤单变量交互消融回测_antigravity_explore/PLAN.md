# Run 155 Explore 方案：`ZC510_Curv` 叠加大河（MA120/168/300）与 `dynamic_blocks v4` 轨道趋势单变量/交互消融回测

- **Run ID**：`155`（`_explore` 探索轮）
- **数据截点（`D-61` 钉死）**：`DATA_CUTOFF = "2026-11-20T02:00:00+08:00"`
- **数据分段锁定**：
  - **仅评估 `Design_2025_2026`（`entry_close_ts >= 2025-01-01T00:00:00+08:00` 至 `DATA_CUTOFF`，预热使用全历史数据）**；
  - 严禁触碰、评估或报告 `Val_Pre2025`（`< 2025-01-01`）与 `MT4`（**`Val_Look_Count_Increment = 0`、`MT4_Look_Count_Increment = 0`**）。
- **市场与周期范围**：
  - 全 `15` 个国内期货连续合约 `KQ.i@*`（`core_v1.UNIVERSE_INSTRUMENTS`）；
  - 全 `9` 个周期：`TFS = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")`，对应 `dynamic_blocks` 的 `TIMEFRAME_ORDER`（不含 `3m`）；默认多空镜像对称。
- **不改现役与旧轮红线**：不修改任何旧 run（`01..154`）、不修改 `live_monitor/` 实盘或影子配置/代码、不修改 `knowledge/STRATEGY_ROSTER.md`。

---

## 一、`2d` 及跨周期闭合时间戳严格对齐规则（零前视）

经盘前核查 `research-ui/data_adapter.py` 与全 15 品种 `2d` 序列：
- 日内周期与 `1d`（`5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d`）：`bar["time"]` 为开盘时刻，闭合时刻为 `int(bar["time"]) + core.TF_SECONDS[tf]`（已实测 `15m..240m` 相对 `5m` 零超前，`1d` 为次日 `00:00` 晚于当天 `15:00` 收盘）。
- **`2d` 周期防前视硬修正**：`data_adapter` 按连续 **2 个交易日** 拼合 `2d` K 线（`member_days = [d1, d2]`、`trading_date = d2`、`bar_end = f"{d2}T15:00:00+08:00"`）。若直接用 `open_time + 172800`（`48` 小时），遇到周末或长假时有约 `21%~22%` 的 `2d` K 线（如焦煤 `279 / 1320` 根，国庆跨越 `159` 小时）会在第 2 个交易日 `d2` 收盘前就伪闭合造成前视偷看。
- 本轮统一定义 **`bar_close_ts_strict(bar, tf)`**：
  - 当 `tf != "2d"`：`int(bar["time"]) + core.TF_SECONDS[tf]`；
  - 当 `tf == "2d"`：`max(int(bar["time"]) + core.TF_SECONDS["2d"], epoch_shanghai_wall_clock(f"{trading_date}T00:00:00+08:00") + 86400, epoch_shanghai_wall_clock(bar_end))`。
- 加载截点过滤、`Design` 起点判定（`>= 2025-01-01T00:00:00+08:00`）、`K=1` 跨周期时间排序、持仓退出与保本时刻，以及 `HTF_Orbit` 跨周期下钻对齐（严格 `htf_close_ts[k] <= entry_close_ts`）**全部统一使用 `bar_close_ts_strict`**。同一交易日 `d2` 的 `1d` 与 `2d` 均在同一时刻 `d2+1d 00:00`（即 `15:00` 收盘后）释放，既不提前偷看 `d1`，也不无故滞后。

---

## 二、待测策略与消融矩阵（全部复用现成代码，零口径魔改）

1. **入场基线**（直接调用 Run 154 `scan_zc510_variants`，零经验常数 `ZC510_Curv`，多空镜像）：
   - `01a_W1_NoRiver`：`ZC510_Curv_W1`（`wave_ord == 1`），无大河/无轨道过滤；
   - `01b_W1_NonCR`：`ZC510_Curv_W1`（`wave_ord == 1`），`river_state != "counter_river_headwind"`；
   - `02_All_NoRiver`：`ZC510_Curv_All`（`wave_ord >= 1`），不滤大河、不滤轨道，作为纯入场基线。
2. **大河逻辑单变量叠加**（直接调用 `run123.compute_river_state_ch`，MA120/168/300 三态）：
   - `03_All_NonCR`：剔除 `counter_river_headwind`，保留 `all_aligned_with_river + inside_river_tangle`；
   - `04_All_WithRiver`：仅保留严格顺大河 `all_aligned_with_river`。
3. **`dynamic_blocks v4` 轨道趋势逻辑单变量叠加**（直接调用 `live_monitor/dynamic_blocks/v4_engine.py:_update_orbit_trackers_v4` 配 `v3_engine._segment_lengths / compute_sma_v3 / compute_ema_v3 / compute_atr_v3`，`ORBIT_PAIRS = ((20,35), (35,50), (50,60))`，保持与 `v4` 引擎 `0` 差对齐）：
   - `05a_All_SameTF_Orbit`：本周期入场 K 处于同向平行轨道（`orbit_info["count"] >= 1 and orbit_info["side"] == sd`）；
   - `05b_All_SameTF_Orbit_2Plus`：本周期至少 `2` 重同向平行轨道（`count >= 2 and side == sd`），检验多重轨道单调性；
   - `06a_All_HTF_Orbit_Step1`：跨周期顺轨下钻（固定高一档周期最新已收盘 K 处于同向平行轨道：`5m->15m, 10m->30m, 15m->60m, 30m->120m, 60m->240m, 120m->1d, 240m->1d, 1d->2d`；`2d` 无更高周期单列标注 `N/A`）；
   - `06b_All_HTF_Orbit_Any`：跨周期顺轨下钻（严格更高周期集合中至少 `1` 个周期最新已收盘 K 处于同向平行轨道；`2d` 单列标注 `N/A`）。
4. **联合叠加（大河 + 轨道交互检验）**：
   - `07_All_NonCR_SameTF_Orbit`：`NonCR` 且 `SameTF_Orbit`；
   - `08_All_WithRiver_SameTF_Orbit`：`WithRiver` 且 `SameTF_Orbit`；
   - `09a_All_NonCR_HTF_Orbit_Step1`：`NonCR` 且 `HTF_Orbit_Step1`（`2d = N/A`）；
   - `09b_All_NonCR_HTF_Orbit_Any`：`NonCR` 且 `HTF_Orbit_Any`（`2d = N/A`）；
   - `10a_All_NonCR_Union_Step1`：`NonCR` 且 `(SameTF_Orbit OR HTF_Orbit_Step1)`（`2d` 自然退化为 `NonCR + SameTF_Orbit`）；
   - `10b_All_NonCR_Union_Any`：`NonCR` 且 `(SameTF_Orbit OR HTF_Orbit_Any)`（`2d` 自然退化为 `NonCR + SameTF_Orbit`）。

### 固定外壳与离场（严格单变量控制）
- **物理止损门控 `G_14t_W25`**：全 9 个周期均要求 `stop_atr <= 2.5`；小周期（`5m, 10m, 15m, 30m`）要求 `stop_ticks >= 14.0`；中大周期（`60m, 120m, 240m, 1d, 2d`）不卡 `14` tick 下限。
- **固定主离场 `StepBE`**：复用 `r147.sim_worktype_b_causal(..., exit_mode="StepBE")`（`+1.4R -> -0.35R`，`+2.0R -> +max(0.15R, 2t)`，`>=3R` 启用 `3 ATR` 吊灯，`48` 根未达 `2R` 超时平仓）。
- **固定入场离场敏感性 `Wait3R`**：同批入场改用 `exit_mode="Wait3R"`（无阶梯保本，`>=3R` 启用 `3 ATR` 吊灯，`48` 根未达 `2R` 超时平仓，且修复 `Run 154` `Wait3R` 未单独写入 `breakeven_close_ts` 的问题，确保 `K=1` 占用严格按 `Wait3R` 自身保本时刻释放）。

---

## 三、预注册预测、失败标准与验收口径（跑前冻结）

### 预注册预测与失败标准
- **P0（硬前置自检 · 任一不通过立即终止）**：
  1. 单周期（`SHFE.br 10m` 与 `DCE.jm 2d`）`30` 点随机截断 `0` 差，且 `_update_orbit_trackers_v4` 与 `v4_engine.analyze_timeline_v4` 全量逐 K 线 `0` 差；
  2. 全 15 品种 `2d` 严格收盘时刻无倒挂/零泄漏（`bar_close_ts_strict < bar_end` 计数为 `0`），`DCE.jm` `9` 周期混合时间轴 `20` 个截断墙钟点（含周末/国庆假期中点与 `1d->2d` 重聚合对照）跨周期 `HTF_Orbit` `0` 差；
  3. 价格取反镜像对称（`SHFE.br 10m` 与 `DCE.jm` 全 `9` 周期）在 `ZC510_Curv`、`compute_river_state_ch`、`_update_orbit_trackers_v4`、`HTF_Orbit` 与 `StepBE / Wait3R` 模拟器全 `0` 差（浮点误差 `<= 1e-9`）；
  4. `e08_backtest/core_v1/tests` 全部 `17/17` 单元测试通过。
- **P1（大河逻辑增量）**：预期剔除 `counter_river_headwind`（`03_All_NonCR`）相对 `02_All_NoRiver` 降低回撤并提升 `Eq15%DD` 与均 `R`（`CounterRiver` 分拆单独为负或明显劣势）；预期再收紧至 `04_All_WithRiver` 会提升单笔均 `R` 与风报比但削减较多笔数并可能损失绝对净收益/年化。
- **P2（`v4` 平行轨道过滤 & `2Plus` 单调性）**：客观检验两条竞争假设——① **真提纯假说**：叠加 `SameTF_Orbit` 或 `HTF_Orbit` 显著淘汰震荡 `Chop` 亏单、使策略对“同门控同轨道过滤随机”的 `ΔAvgR` 与 `Eq15%DD` 双升，且 `SameTF_Orbit_2Plus` 均 `R` 优于 `count == 1`；② **过度过滤/切肥尾证伪假说**：`v4` 平行轨道仅出现在趋势已延续较多根后，会大幅砍掉 `0->1` 起爆阶段（`ZC510_Curv` 主肥尾来源），导致被砍掉交易本身呈现正期望或大量 `>=3R` 大趋势单，最终过滤版在绝对净 `R`、`Eq15%DD` 或对同过滤随机增量上不如 `03_All_NonCR` / `02_All_NoRiver`。
- **P3（交互与并集）**：若 `SameTF_Orbit` 过于严格而 `HTF_Orbit` 更宽松，检验 `NonCR + (SameTF OR HTF)` 并集能否在守住足够信号数和 `BigTrend` 肥尾的同时进一步剔除无轨道支撑的震荡假突破。
- **P4（离场敏感性 `Wait3R`）**：客观检验在叠加轨道过滤后，`Wait3R` 相对 `StepBE` 的绝对净 `R` 优势是否继续成立、还是仅在无轨道过滤的早期波段单中更显著。
- **核心失败/淘汰标准**：若某叠加过滤满足以下任一条件，即判为**不建议用于替代基线冻结解锁 `Val_Pre2025`**：① 过滤掉的交易集合自身在 `D-57` / `2t` 显著正期望且含大量 `>=3R` / `BigTrend` 肥尾，导致过滤后 `Eq15%DD` 与 `D-57 SumR` 双低于 `03_All_NonCR`（或 `02_All_NoRiver`）；② 经**同门控同过滤 20 种子随机**对照后，策略减随机 `ΔAvgR <= 0` 或仅靠“轨道行情本身好”撑住而无入场增量；③ 在 `< 5/9`（或 `HTF` `< 4/8`）周期取得正 `D-57` 收益，或仅靠单一周期/极个别品种撑起全盘。

### 事前验收口径表
| 项目 | 约定口径 |
| :--- | :--- |
| 数据区间 | 仅 `Design_2025_2026`（`entry_close_ts >= 2025-01-01T00:00:00+08:00` 至 `DATA_CUTOFF`）；预热用全历史；`Val_Pre2025` 与 `MT4` 严格不看 |
| 资金 / 仓位 | 复用 `r123.evaluate_standalone_account`：初始净值 `1,000,000` RMB，单笔 `1R = 0.5% = 5,000` RMB，单策略内单品种未保本并发 `K=1`（按 `entry_close_ts` 严排序） |
| 成本口径 | 并列报 **`D-57` 实测费滑**（`r123.load_full_cost_table()` 区分日内与隔夜）及 **`2 tick` 压力测试**；默认至少 `30` 笔已平仓交易才作可靠评估 |
| 同过滤随机 | 全量随机载体池不预先剔除 `CounterRiver`；每个变体对随机池施加与策略完全一致的 `NonCR / WithRiver / SameTF_Orbit / HTF_Orbit` 过滤条件，按 `(sym, tf)` K1 实成交笔数匹配跑 `20` 个随机种子，报中位均 `R`、`ΔAvgR` 及 `z_vs_rand = (strat_avg - rand_mean) / sqrt(SE_cluster^2 + SD_rand20^2)`（并附 `z_vs_rand_seeds` 与胜种子数） |
| 归因与拆解 | `D-70` 事后三区（`BigTrend_Entry / PureSWave_Entry / Chop_Entry`）笔数占比、总 `R`、均 `R` vs 同过滤随机；被砍掉交易的净损益、`>=3R` 肥尾流失、`Top-5%` 肥尾留存率与 `D-70` 拆解 |
| 分周期强制 | 所有 `15` 个变体均报全周期合池（含 `HTF` 口径对齐的 `8` 周期 `5m..1d` 对照）+ 逐周期 `5m~2d` 完整分表 |
