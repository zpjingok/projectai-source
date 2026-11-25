# 【已撤下弃用 · 2026-11-25】会话记录：挂载日内 `F3 首浪 + E3` 预备役前向对照轨（`cand_scurve_v2_t1_5_10_20_f3_e3`）

> **作废说明（2026-11-25 ZPJ 指示撤下并删除脚本）**：经 `f3_blocked_20_intraday_review` 20 笔拦截单逐卡复盘，确认 `v1 F3` 因只认“反转圆弧”而不认“慢线同向 S 弯三阶段中继”，误杀全部 3 笔趋势大赢家（`+7.66R / +4.79R / +2.54R`）。ZPJ 已拍板撤下弃用：`scurve_v2_t1_5_10_20_f3_e3.py`、`cand_scurve_v2_t1_5_10_20_f3_e3.py` 与 `cand_scurve_v2_t1_5_10_20_f3_e3.json` 已物理删除，`test_incubator_modular.py` 已清理并重跑 `14/14 OK`，`runner.py --once` 已恢复 `active_strategies=17, total_signals=30097`；升级研究转入 `fresh_slow_arc_first_wave/v2.py`（`Run 212`）。以下仅为当时挂载快照存档：

- **日期**：2026-11-25
- **决定与边界**：
  - 依据 `Run 205` 与 `Run 210` 闭卷 `Val_Pre2025` 实证（`F3` 与 `E3` 均在 `30m~120m` 正向协同增厚，而在 `240m~2d` 负向排除），在 `D-73` 预备役看板新增独立日内对照轨 **`cand_scurve_v2_t1_5_10_20_f3_e3`**（Workbench 标签：**`S弯v2·轨1稳加速5-10-20+F3首浪+E3日内`**）。
  - 严格不动现役主干（Run 48）、26 席正式影子、既有 `cand_scurve_v2_t1_5_10_20` / `cand_scurve_v2_t1_5_10_20_e3` 插件与底层冻结引擎。
- **新增 / 修改文件与校验哈希**：
  - 模块化组装配方：[`quant_lib/strategies/scurve_v2_t1_5_10_20_f3_e3.py`](../../quant_lib/strategies/scurve_v2_t1_5_10_20_f3_e3.py)（`sha12=b4502a13de69`）
    - `REGIME_FN` / `REGIME_GATE_FN`：调用冻结 `fresh_slow_arc_first_wave/v1.py`（`sha12=7b086f052e88`, `F3_FreshArc_StrictFirst`, `S=(20,35,60)`）按通过 `min_stop_ticks=8.0` 过滤的候选信号序计算首浪集合 `allowed_keys`（保证跳空小止损假点不消费 `seen_arc`）。
    - `ENTRY_FN`：复用冻结 `Run 196 V2 Track1_B4`（`v2_dual_track_engine.py`, `sha12=ab137549843c`, `5-10-20`, `min_stop_ticks=8.0`）。
    - `EXIT_FN`：透传嵌套 `e3_ctx` 至 `scurve_v2_t1_5_10_20_e3.EXIT_FN`（冻结 `scurve_traj_river/v1.py`, `sha12=76aefdd6065b`, `StepBE_No48` + `E3_PeakRejectTight`）。
    - 硬约束：`TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m")`，`START_DATE = "2026-11-25"`，`EXIT_SCHEME = "StepBE_No48_F3_E3"`。
  - 预备役薄壳插件：[`live_monitor/incubator/strategies/cand_scurve_v2_t1_5_10_20_f3_e3.py`](../../live_monitor/incubator/strategies/cand_scurve_v2_t1_5_10_20_f3_e3.py)（`sha12=9cdc229625bb`）
  - 扩展单测：[`live_monitor/test_incubator_modular.py`](../../live_monitor/test_incubator_modular.py)
  - 同步账本与索引：[`quant_lib/INDEX.md`](../../quant_lib/INDEX.md)、[`knowledge/STRATEGY_ROSTER.md`](../../knowledge/STRATEGY_ROSTER.md)、[`NOW.md`](../../NOW.md)
- **验证结果（全部在最终代码编辑后执行通过）**：
  - `.venv/bin/python -m unittest live_monitor/test_incubator_modular.py live_monitor/test_incubator.py live_monitor/test_cand_scurve_v2.py`：`15/15 OK`（含真实 `DCE.p 60m` 与 `GFEX.lc 60m` 下 `F3` 严格子集、P0 右截断 `0` 差、`P'=K-P` 仿射镜像 `0` 差及 3 个底层冻结模块 SHA12 核对）。
  - `.venv/bin/python -m unittest discover -s e08_backtest/core_v1/tests`：`17/17 OK`。
  - `node research-ui/tests/test_incubator_signals.cjs`：`incubator signals frontend ok`。
  - `.venv/bin/python live_monitor/incubator/runner.py --once`：`active_strategies=18, total_signals=30221 -> live_monitor/state/incubator/signals_index.json`（`updated_at=2026-11-25T21:22:58+08:00`）。
  - `5m~120m` 近窗三轨同窗对照（`f3_e3` 严格为 `e3` 子集，`e3 == base`）：
    - `cand_scurve_v2_t1_5_10_20`（原 `StepBE`）：`147` 笔（`closed=145, open=2`），`sum_r=+25.2562R, net_2t_r=+13.6923R`
    - `cand_scurve_v2_t1_5_10_20_e3`（`+E3`）：`147` 笔（`closed=145, open=2`），`sum_r=+32.4185R, net_2t_r=+20.8539R`
    - `cand_scurve_v2_t1_5_10_20_f3_e3`（`+F3+E3`）：`127` 笔（`closed=125, open=2`，`F3` 拦截 `20` 笔 `net_2t_r=+2.2148R`），`sum_r=+28.3278R, net_2t_r=+18.6391R`；前向（`>= 2026-11-25`）三轨目前同为 `1` 笔已平 `-1.04R (2t)`。
- **下一步**：保持三条 `5/10/20 T1` 日内轨（`Base` / `+E3` / `+F3+E3`）在工作台同步积累前向日内（重点观察 `5m/10m/60m/120m` 与真实前向起算后增量），期间不改代码。
