# Session Record · `#25 ZC510_All_NonCR_Wait3R` + `#26 ZC510_All_NonCR_BigA2_Wait3R` 双挂 A/B 影子账本（Option A）

- **日期 / 执行者**：`2026-11-20`（本地对话起始 `2026-11-19`） · antigravity
- **ZPJ 拍板决定**：在 A / B / C 三个方案中选择 **Option A** —— 同时将 `#25`（裸基线）与 `#26`（`BigA2` 大周期顺大河关 `W2+` 补丁）接入独立影子账本做同底座 A/B 赛马。

## 1. 锁定的配方与工作规则
- **`#25 ZC510_All_NonCR_Wait3R`（A/B 基线）**：
  - 标的与周期：全部 `15` 个国内期货连续合约（`KQ.i@*`）× 全部 `9` 个周期（`2d, 1d, 240m, 120m, 60m, 30m, 15m, 10m, 5m`，大周期优先 `QUALITY_PRIO`）。
  - 入场与门控：零常数 `(5,10)` 曲率状态机 [`scan_zc510_variants["ZC510_Curv_All"]`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore/run154_sb1_repro_c1_drawers_tfpair_and_exit_explore.py) + `NonCR`（[`compute_river_state_ch != "counter_river_headwind"`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_strategy_ledger.py)）+ 门控 `G_14t_W25`（全周期 `stop_atr <= 2.5`，`5m..30m` 要求 `stop_ticks >= 14.0`）+ 单品种 `K=1`（`A0_K1_1R`）。
  - 离场（新增严格因果分支 **`X-CH3_Wait3R`**）：保留显式回调低点止损 `sl_p` 与 `ch["atr_eff"]`，**不做 `+1.4R / +2.0R` StepBE 提保本**，到达 `>= 3.0R` 起按收盘计算 `best_p - 3*ATR` 吊灯、次根生效（零同根前视），`48` 根未达 `2.0R` 超时平仓；`2d` 使用 `_strict_bar_close_ts` 对齐 `bar_end` 与 `trading_date + 86400`。
- **`#26 ZC510_All_NonCR_BigA2_Wait3R`（A/B 对照）**：
  - 与 `#25` 完全同底座、同门控、同 `Wait3R` 离场，唯一区别：仅在 **`60m..2d`** 大周期遇到 `river_state == "all_aligned_with_river"` 时关闭 `wave_ord >= 2`（保留全部 `W1`，保留大周期 `inside_river_tangle` 的 `W2+`，`5m..30m` 完全不拦）。
- **冻结与事前裁判规则**：
  - `strategy_freeze_date = "2026-11-20"`（上线截点 `2026-11-20T15:30+08:00`，对应 [`STRATEGY_ROSTER.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_ROSTER.md)）。
  - 两席自 `2026-11-20` 起各自攒满 **`>= 50` 笔** 冻结后新平仓交易再做配对裁判（比扣 2t 净 R、最大回撤、`BigA2` 差异交易边际损益与 `K=1` 槽位释放效应），期间严禁改动公式与阈值。
- **如实边界（4 条）**：
  1. `5m..15m` 来自 `2025-2026` 设计段（[Run 156](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_156_ZC510_All_NonCR冻结闭卷Val_Pre2025跨期验证与止损波次时钟对照_antigravity/report.md) `Val_Pre2025` 主窗覆盖 `30m..2d`）。
  2. `#26 BigA2` 未在 `Val_Pre2025` 闭卷检验过（`Val_Look_Count` 维持 `1` 未加），影子账本为其首次前向样本外验证。
  3. `BigA2` 仅拦截全 9 周期 `2.9%`（`271 / 9,319`）信号，`Wait3R` 下被砍单自身 `+3.26R (2t) / +8.40R (D-57)`，[Run 158](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/report.md) `+53.30R` 收益主要靠大周期末期不占坑释放 `SharedK1` 槽位。
  4. [MT4-005](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/mt4_runs/2026-11-19_MT4-005_zc510_curv_all_noncr_validation_xau_oil_antigravity/report.md) 已证伪外盘（`-168.27R`），`ZC510` 仅限国内 `15` 品种 `KQ.i@*`。

## 2. 改动文件清单
- [`live_monitor/shadow_exit_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_exit_ledger.py)：`_finalize_shadow_trade` 增加可选 `strict_close_ts`，`simulate_shadow_exit` 新增严格因果 `X-CH3_Wait3R` 分支（`X-0 / X-CH3 / X-CH3_StepBE / X-CH3_StepBE_Char1X1d / X-M20 / X-ContFail_D6` 零改动）。
- [`live_monitor/shadow_strategy_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_strategy_ledger.py)：注册 `#25/#26`（`STRATEGY_FREEZE_DATES`、`STRATEGY_PRIORITY_ORDER`、`STANDALONE_STRATEGIES_ORDER`、`SHADOW_PLUGIN_SPECS`、`QUALITY_PRIO`），接入 `r154`、`_strict_bar_close_ts`、`strict_2d_close_by_sym`、`_get_zc510_curv_ctx`、`_scan_zc510_curv_live`、`_clean_for_k1_filter` 清理及 [Run 158](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/results_run158.json) 历史总榜映射；同步刷新 [`shadow_strategy_ledgers.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/shadow_strategy_ledgers.json)、[`影子策略与组合账本看板.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/影子策略与组合账本看板.md)、[`独立策略年化与回撤总榜.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/独立策略年化与回撤总榜.md)。
- [`live_monitor/test_live_monitor.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/test_live_monitor.py)：更新 `test_shadow_strategy_ledgers_d20` 并新增 `test_zc510_wait3r_and_biga2_parity_and_causality`。
- [`research-ui/live_monitor_bridge.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/live_monitor_bridge.py)、[`research-ui/model_review.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review.py)、[`research-ui/static/model-review.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/model-review.js)：同步总榜历史映射、高收益队列策略池与 `🌀ZC510` 徽标。
- [`knowledge/STRATEGY_ROSTER.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_ROSTER.md)、[`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)：同轮登记与边界同步。
- **红线未触碰**：未改 `live_monitor/config.json`、`positions.json`、旧 run、`Val_Pre2025`/MT4、运行中的守护进程，未执行 `git commit`。

## 3. 验证结果（全项实跑通过）
- **Check A（冻结缓存前后全量回归）**：原有 `24` 席 × `2` 窗口（含 `open/closed` 及 `xch3_*` 全字段/ID集）+ `6` 组 `PORT_*` 组合 **`CHECK_A_DIFFS: 0`**；
  - `#25 ZC510_All_NonCR_Wait3R` 首刷快照：`>=11-09` 主轨平 `66` 笔 / 在途 `14`（未保本 `9`）、`Wait3R 2t +24.76R` / MtM **`+38.07R`**；滚动 900 根平 `788` 笔 `+252.72R` / MtM **`+273.07R`**（`11-20` 冻结后新平 `6` 笔 `-6.34R`）。
  - `#26 ZC510_All_NonCR_BigA2_Wait3R` 首刷快照：`>=11-09` 主轨平 `71` 笔 / 在途 `14`（未保本 `9`）、`Wait3R 2t +35.03R` / MtM **`+48.34R`**；滚动 900 根平 `778` 笔 `+273.40R` / MtM **`+293.75R`**（`11-20` 冻结后新平 `6` 笔 `-6.34R`）。
- **Check B（零前视与同构复现）**：
  - `Run 158` 复现（`SHFE.br 10m` + `DCE.jm 2d` × 双变体）：`n=139`, **`diffs=0`**, `max_net2t_diff=0.000049`；
  - `30` 点因果截断（`15×10m + 15×2d` × 双席）：**`0` 差**；
  - 价格取反镜像：双席信号 **`0` 差**，`X-CH3_Wait3R` 模拟器最大误差 **`0.00000000`**；
  - 全 `15` 品种 `2d` 收盘对齐：拦截朴素前视 `2901` 根，`275` 笔 `2d` 信号严格泄漏 **`0`**。
- **Check C（全套单测）**：
  - `.venv`: `live_monitor/test_live_monitor.py` **`13/13 OK`**；
  - `collectors` venv（守护进程实际运行环境）: `live_monitor/test_live_monitor.py` **`13/13 OK`**；
  - `e08_backtest/core_v1/tests`: **`17/17 OK`**；
  - `research-ui` Python（`test_live_monitor_bridge`, `test_shadow_ledger_detail`, `test_model_review`, `test_model_review_nicetrend`）: **`25/25 OK`**；
  - `research-ui` JS（`test_model_review_frontend.cjs`, `test_paper_ledger.cjs`, `test_strategy_ledger.cjs`, `test_model_review_nicetrend.cjs`）: **`4/4 ok`**。

## 4. 待 ZPJ 操作的下一步
- 当前后台运行中的 `monitor_daemon.py`（PID `42458`）与 `research-ui/server.py`（PID `99261`，端口 `8780`）均载着修改前旧代码：请按你的习惯重启天勤监控守护进程与研究台服务（并在浏览器 `Cmd+R` 刷新），以免旧守护进程每 5 分钟轮询把 `shadow_strategy_ledgers.json` 刷回 24 席。
