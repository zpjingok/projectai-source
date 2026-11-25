# 2026-11-25 挂载 `cand_scurve_v2_t1_5_10_20_e3` 日内对照预备役轨

## 1. 锁定决策
- 依据 `Run 205 Val_Pre2025` 闭卷结论（`E3` 在 `5/10/20 T1 30m~120m` 样本外双尺过关、`Macro_240m_2d -4.20R` 负向），将 **`E3_PeakRejectTight`** 以独立对照轨挂载至 🧪 预备役看板，严格限定 **`5m~120m`**，基座出场 `StepBE_No48`（与 `cand_scurve_v2_t1_5_10_20` 同口径对比）。
- 不修改原 `cand_scurve_v2_t1_5_10_20.py`、不修改 `v2_dual_track_engine.py`（`sha12=ab137549843c`）与 `scurve_traj_river/v1.py`（`sha12=76aefdd6065b`）、不修改实盘及 26 席正式影子配置。

## 2. 产物路径与 Workbench 显示名
- Workbench 下拉框策略名称：**`S弯v2·轨1稳加速5-10-20+E3日内`**
- 策略 ID：`cand_scurve_v2_t1_5_10_20_e3`（对比老基线 ID：`cand_scurve_v2_t1_5_10_20` / `S弯v2·轨1稳加速5-10-20`）
- 模块化配方：[quant_lib/strategies/scurve_v2_t1_5_10_20_e3.py](../../quant_lib/strategies/scurve_v2_t1_5_10_20_e3.py)（`REGIME_FN` 因果提取 `s1_peak_map` + 懒加载 `ectx`；`ENTRY_FN` 复用 `v2_core.scan_scurve_v2`；`EXIT_FN` 复用 `simulate_traj_river_exit_causal` 并映射 `end_horizon -> open_live_tail / still_open=True`）
- 预备役薄壳：[live_monitor/incubator/strategies/cand_scurve_v2_t1_5_10_20_e3.py](../../live_monitor/incubator/strategies/cand_scurve_v2_t1_5_10_20_e3.py)（`START_DATE = "2026-11-25"`, `TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m")`, `EXIT_SCHEME = "StepBE_No48_E3"`）
- 单测扩充：[live_monitor/test_incubator_modular.py](../../live_monitor/test_incubator_modular.py)

## 3. 验证与实测数据
- `live_monitor/test_incubator_modular.py`、`test_incubator.py`、`test_cand_scurve_v2.py`（14 项）`OK`；`e08_backtest/core_v1/tests`（17 项）`OK`；`research-ui/tests/test_incubator_signals.cjs` `OK`。
- `live_monitor/incubator/runner.py --once` 产出：`active_strategies = 17, total_signals = 30,005`（写入 `live_monitor/state/incubator/signals_index.json`，时间戳 `2026-11-25T13:02:11+08:00`）。
- 与老基线 `cand_scurve_v2_t1_5_10_20` 在 `5m~120m` 同期同窗口对照：
  - 入场分布完全一致（`149` 笔：`5m=18, 10m=24, 15m=23, 30m=30, 60m=26, 120m=28`；无 `240m/1d/2d`）。
  - 老基线（`X-CH3_StepBE`）：`closed=146, open=3, sum_R=+23.7925R, sum_2tR=+12.1471R`（含 `stagnant_no2r_48: 1`）。
  - 新对照轨（`StepBE_No48_E3`）：`closed=146, open=3, sum_R=+30.9548R, sum_2tR=+19.3087R`（`+7.16R`；因 `START_DATE=2026-11-25` 起算，前向暂 `forward_open=1, forward_closed=0`）。

## 4. 下一步
- 保持前向积累闭环信号，待积累足够样本后在 Workbench 直接对照 `S弯v2·轨1稳加速5-10-20`（日内切片）与 `S弯v2·轨1稳加速5-10-20+E3日内`。
