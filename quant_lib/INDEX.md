# `quant_lib/` 模块化公式索引

> **必读研发与回测总纲（唯一真相源）**：[**`knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md`**](../knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md)（五阶串行解耦回测、预备役日常真走势孵化、`quant_lib/` 四层物理隔离、默认并行向量化与 P0 四件套硬规范；本目录下亦提供同名软链接 [`quant_lib/MODULAR_RESEARCH_AND_BACKTEST_SOP.md`](MODULAR_RESEARCH_AND_BACKTEST_SOP.md) 直达同一文件）。
> **约定**：新研究的**行情状态识别（`regimes/`）**、**入场子策略（`entries/`）**、**出场子策略（`exits/`）** 按分支目录 + 版本号存入本库；**每个编码与版本必须同步记录对应的完整数学公式、变量定义与白话含义**（写在模块顶部文档字符串或同目录 `FORMULA.md`），并在分支内维护只增不减的 `samples_pool.json`（D-77）。回测（`quant_lib/backtests/` / `e08_backtest/runs/`）与预备役（`live_monitor/incubator/strategies/`）统一从此导入。

## 1. 行情状态识别 (`quant_lib/regimes/`)

| 分支目录 | 模块 / 版本 | 一句话说明 | 来源 / 备注 | 样本池 |
|---|---|---|---|---|
| `macro_4regime` | 待迁移/新迭代 | 宏观 4 状态背景路由开关（BigTrend / Band / Chop 等） | Run 186 起步 | [`samples_pool.json`](regimes/macro_4regime/samples_pool.json) |
| `dynamic_ma_v4_ref` | `__init__.py`（转发 `live_monitor.dynamic_blocks.v4_engine`） | 冻结版动态均线耦合状态机、平行轨道、二段背离纯公式参考入口 | `live_monitor/dynamic_blocks/v4_engine.py` | [`samples_pool.json`](regimes/dynamic_ma_v4_ref/samples_pool.json) |
| `scurve_entry_gates` | `v1.py` (`precompute_entry_gate_masks`, `evaluate_entry_gate`, `GATE_POLICIES`) | Route B S 弯入场门控库（`G1` 中线失速、`G2` 平走保速 `F_hold1/M_ret1`、`G3` 同/跨尺度 `ma_spoon v1.1` 未破顶禁追） | Run 204（未挂预备役；1对1全证伪，仅 `R_T2Only_Decel2` 留作 `5/10/20` 槽位观察线索） | [`samples_pool.json`](regimes/scurve_entry_gates/samples_pool.json) |
| `meso_wave_evolution` | `v1.py` (**`【过渡原型·已拆解封存】`**) | 早先针对烧碱 `15m` 的打包过渡状态机；已由 `ma_primitives/` + `ma355060_orbit_fsm/` + `exits/wave2_decay_exit/` 拆解替代，停止扩展 | 原型保留不删（独有二波坍塌已迁入 `exits/wave2_decay_exit/v1.py`） | [`samples_pool.json`](regimes/meso_wave_evolution/samples_pool.json) |
| `ma_primitives` | `line.py` (`scan_ma_line`, `evaluate_bar_line`) · **`arc.py` (`sha12=1f2417721a06` 冻结 v1)** · `__init__.py` (`scan_ma_lego_combo`) | 单均线（默认 `3,5,10,20,35,50,60,120`，`35` 为主，支持任意 `p>=3`）解耦积木：直线巡航、正反圆弧与 `ARC_TO_LINE`（抗零轴毛刺）、跨尺度拼装调度；`arc.py` 因被 `Run 209/210` 闭卷调用锁死不动 | `test_ma_primitives_and_lego` `6/6 OK`（`16/16` S 样本 + `S-0732/0734`）+ `Run 211` `L1..L6` 盲测（未动 `live_monitor/`） | [`samples_pool.json`](regimes/ma_primitives/samples_pool.json) |
| `ma5060_dynamic_support` | `v1.py` (`precompute_ma5060_context`, `classify_ma5060_state`) | `MA50/60` 窗口动态拖底状态（`R1_TurnUp / R2_TrendSupport / R3_LateFade / R4_CounterCap` × `NearFloor / Suspended`） | Run 206 诊断（揭示 `5/10/20` `R4` 低效 vs `10/20/35 T2` `R4` 高产的尺度分化） | [`samples_pool.json`](regimes/ma5060_dynamic_support/samples_pool.json) |
| `turtle_soup_state` | `v1.py` (`precompute_turtle_soup_masks`, `classify_turtle_soup_for_side`) | 纯 OHLC `Turtle Soup` 20K 流动性假突破收回持续态（`12K` 窗，跌/破即废） | Run 206 诊断（未过入场拦截：`TS_Against` 在 `5/10/20 T1` 反赚 `+132.89R`） | [`samples_pool.json`](regimes/turtle_soup_state/samples_pool.json) |
| `ma355060_conduction` | `v1.py` (**`【Run 211 淘汰·仅作历史对照】`**) | `MA35/50/60` 10K 窗口速度序 + `ER` + 防脉冲状态；`Run 211` PK 劣于 `ma355060_orbit_fsm`（均不可硬拦 `V2`，裸单线保留收益低于 `Orbit_B` 且 `ER70` 融合无增量） | 保留归档不复用；`35-50-60` 主模块仅留 `ma355060_orbit_fsm` | [`samples_pool.json`](regimes/ma355060_conduction/samples_pool.json) |
| `fresh_slow_arc_first_wave` | `v1.py`（已弃用留档）· `v2.py` (`precompute_fresh_arc_v2_context`, `filter_signals_by_v2_policy`, `V2_POLICIES`) | `v1`（已从预备役撤下删除）扩充为 `v2`：慢线新鲜圆弧 $\cup$ 慢线同向 `S3` 中继（`single_ma_scurve`）+ 逆慢线/S2未完门控对照 | `Run 209/210`（`v1` 预备役 `f3_e3` 已撤下弃用）· `Run 212`（`V2A_ArcOrS3` 救回 2/3 大赢家、`IndepTF +32.2R`，`OppSlowBan` 证伪；未动底座） | [`samples_pool.json`](regimes/fresh_slow_arc_first_wave/samples_pool.json) |
| `ma355060_orbit_fsm` | `v1.py` (**`35-50-60 胜出主模块`**, `precompute_orbit_fsm_context`, `evaluate_bar_orbit_fsm`, `REGIME_FN`, `make_regime_gate`) | `MA35/50/60` 曲率比（$\rho_G^*=1.50$）+ 5 根平价扣抵双阶段迟滞状态机（`A_Ignition` / `B_Cruise` / `Idle`）；`Run 211` 实证不可硬拦 `V2`（-252R），仅用于非 `V2` 单均线背景降噪（`Raw_S20 +100R`） | `STR-V2-0015` 10 快照 + `Run 211` PK 胜出（未动 `live_monitor/`） | [`samples_pool.json`](regimes/ma355060_orbit_fsm/samples_pool.json) |
| `kline_primitives` | `primitives.py` · `single_k.py` · `fractal.py` · `fractal_seq.py` · `consec_k.py` · `trend_k.py`（见 [`FORMULA.md`](regimes/kline_primitives/FORMULA.md)） | 中性纯 OHLC K 线几何积木底座（单K / 分型 / **先顶再连底·先底再连顶** / 顶底连K v2 / 顺势K + `classify_kline_polarity` 极性判别） | 源自 `STR-V2-0010` + `IM 1d` 6 反例（已从 `entries/goodk` 解耦下沉；供入场好K与离场不好K共同复用） | [`samples_pool.json`](regimes/kline_primitives/samples_pool.json) |

## 2. 入场子策略 (`quant_lib/entries/`)

| 分支目录 | 模块 / 版本 | 一句话说明 | 来源 / 预备役对接 | 样本池 |
|---|---|---|---|---|
| `s_curve` | `v1_core.py`, `v2_dual_track_engine.py`, `v2_core.py`, `v1_relay_scorer.py`, `single_ma_scurve.py`, `v4_7_relay_v3.py` | S curve 入场家族（10-20-35 / 5-10-20 F3/F4 纯 SMA、Run 196 V2 双轨研究底座 `D-77`、及任意周期 `p>=3` 统一浅/深 S 弯积木 `single_ma_scurve.py`） | Run 171~173, Run 189, Run 196 · `cand_duckhead_*`, `cand_scurve_v2_*` | [`samples_pool.json`](entries/s_curve/samples_pool.json) |
| `goodk` | `v1_core.py`（薄壳兼容转发 `regimes/kline_primitives`） | 好K（单K / 分型 / 顶底连K v2 / 顺势K）顺势入场接口；底层中性 K 线几何积木已迁至 `regimes/kline_primitives/` | `STR-V2-0010` · `cand_goodk_*` | [`samples_pool.json`](entries/goodk/samples_pool.json) |
| `elastic_snapback` | `v1.py` (`scan_elastic_snapback`, `MR_VARIANTS`) | 独立均值回归反抽入场（`MR1_PDK_Snapback`、`MR2_ZScore_Rej`、`MR3_PDK_WithMacroRiver`，`3K` 极值止损） | Run 208 负向淘汰归档（`0/36` 正收益，未挂预备役） | [`samples_pool.json`](entries/elastic_snapback/samples_pool.json) |

## 3. 出场子策略 (`quant_lib/exits/`)

| 分支目录 | 模块 / 版本 | 一句话说明 | 来源 / 预备役对接 | 样本池 |
|---|---|---|---|---|
| `ma_spoon` | `v1_1.py` (`scan_ma_spoon_v1_1`, `detect_signals`) | 急跌/急涨快线勺子减速离场与 5K 防追单 | Run 168 · `cand_ma_spoon_v1_1` | [`samples_pool.json`](exits/ma_spoon/samples_pool.json) |
| `ma5_exhaust` | `v1.py` (`scan_ts_ma5_exhaust_causal`, `detect_signals`), `v2_unified_fsm.py` (`scan_unified_exhaust_fsm`, `extract_decay_zone_mask`) | `v1`：TS 极致斜率深回调 MA5 失速警示；`v2_unified_fsm`：双层 `S3` 禁顺追阶段 + `S4_TS_REJECT/S4_HARD` 离场切换传感器（Stage-1 24卡视觉通过） | Run 167 · `exit_ts_ma5_exhaust_v1`；Run 188（未挂预备役） | [`samples_pool.json`](exits/ma5_exhaust/samples_pool.json) |
| `parabolic_danger_k` | `v1.py` (`scan_parabolic_danger_k`, `simulate_pdk_exit_causal`, `detect_signals`) | 单波极拉后双尺度橡胶带超伸 + 层流破裂首 K 传感器（`45/47`）及 5 档解耦动态离场仿真 | Run 202 · `STR-V2-0013` 47 样 · 已挂预备役 `exit_parabolic_danger_k_v1`（`EXIT_ALERT`, `START_DATE=2026-11-25`）；`P3_Chandelier18_Disarm`/`P5` 条件挂起 | [`samples_pool.json`](exits/parabolic_danger_k/samples_pool.json) |
| `scurve_traj_river` | `v1.py` (`simulate_scurve_traj_exit_causal`, `precompute_exit_series`, `EXIT_POLICIES`) | S 弯入场后轨迹失效（`E1` 中线破/`E2` 停滞/脉冲折返收紧 `E3`）与 `5m~30m` 逆大河见好就收（`E4a/E4b`）解耦动态离场仿真 | Run 203 + Run 205 `Val_Pre2025` · 已挂预备役 `cand_scurve_v2_t1_5_10_20_e3`（限 `5m~120m`, `StepBE_No48_E3`, `START_DATE=2026-11-25`）；`E4b (T2)` `PARTIAL_NO_5M_10M`；`E2 (10/20/35 T1)` `Val` 淘汰 | [`samples_pool.json`](exits/scurve_traj_river/samples_pool.json) |
| `fast_scalp_exit` | `v1.py` (`simulate_fast_scalp_exit_causal`, `compute_pro_river_mask`, `FAST_EXIT_POLICIES`) | 固定止盈（`+1.5/+2.0R`）、半仓保本与盈利态 `MA3xMA5`/反向 `Turtle Soup` 快进快出出场库 | Run 207 归档淘汰（`5m/10m` 非顺大河与 `R4` 均大亏，未挂预备役） | [`samples_pool.json`](exits/fast_scalp_exit/samples_pool.json) |
| `meanrev_target` | `v1.py` (`simulate_meanrev_exit_causal`, `precompute_meanrev_exit_context`, `MEANREV_EXIT_POLICIES`) | 均值回归目标止盈（上根完成 `MA10` / `MA20`、`+1.0R`、`+1.5R` + `12K` 强平） | Run 208 归档淘汰（配合反抽入场全线负期望，未挂预备役） | [`samples_pool.json`](exits/meanrev_target/samples_pool.json) |
| `wave2_decay_exit` | `v1.py` (`precompute_wave2_decay_context`, `evaluate_exit_trigger`, `W2_EXIT_POLICIES`) | 从 `meso_wave_evolution` 独立抽出的二波慢线斜率坍塌（`w2_decay`）+ 持仓主控均线圆弧顶翻负（`ma_arctop`）在途收紧/止盈积木 | 源自烧碱 `15m 11-23` & 橡胶 `10m MA10 11-24`；`test_v1` `4/4 OK`（未跑全市场离场配对回测，未动 `live_monitor/`） | [`samples_pool.json`](exits/wave2_decay_exit/samples_pool.json) |

## 4. 策略组装配方 (`quant_lib/strategies/`)

- **定位**：仅存放 20~40 行薄组装配方（[`strategies/README.md`](strategies/README.md) 与 [`_template_recipe.py`](strategies/_template_recipe.py)），按 `REGIME_FN / REGIME_GATE_FN / ENTRY_FN / EXIT_FN` 独立挂载 `regimes/`、`entries/`、`exits/` 模块，供回测与 `live_monitor/incubator/runner.py` 前向观察共用。
- **已接入配方**：
  - [`scurve_v2_t1_5_10_20_e3.py`](strategies/scurve_v2_t1_5_10_20_e3.py)（`cand_scurve_v2_t1_5_10_20_e3` / Workbench 标签 `S弯v2·轨1稳加速5-10-20+E3日内`）：冻结 `v2_core (Track1_B4 5-10-20)` + 冻结 `scurve_traj_river/v1 (E3_PeakRejectTight on StepBE_No48)`，仅限 `5m~120m`（预备役薄壳 [`cand_scurve_v2_t1_5_10_20_e3.py`](../live_monitor/incubator/strategies/cand_scurve_v2_t1_5_10_20_e3.py)）。
  - [`ma_lego_arc60_line35_s20.py`](strategies/ma_lego_arc60_line35_s20.py)（`strat_ma_lego_arc60_line35_s20_v1` · 仅研究配方，未挂预备役）：解耦拼装 `MA60(arc_to_line)` + `MA35(line)` + `MA20(single_ma_scurve)`（纯认形待后续回测）。

## 5. 回测与实验记录 (`quant_lib/backtests/`)

- **新实验区**：[`quant_lib/backtests/`](backtests/README.md)（新回测/研究 Run 统一建在此处，继续按 `e08_backtest/runs/RUN_REGISTRY.md` 取最大号 + 1）。
- **归档区**：`quant_lib/backtests/archive/`（放已废弃/退役老 Run，已迁入原 `_claude_legacy/`）。
- **老影子树原位保留**：现役 26 席影子仍在引用的老 Run 暂留 `e08_backtest/runs/`，待裁判结束后再逐步迁入。

## 导入示例

```python
from quant_lib.entries.s_curve import v1_core as s_curve_v1
from quant_lib.exits.ma_spoon import v1_1 as spoon_exit
from quant_lib.exits.parabolic_danger_k import v1 as pdk_exit
from quant_lib.regimes import dynamic_ma_v4_ref as reg_v4
```
