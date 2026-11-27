# 2026-11-26 会话纪要：Telegram 提醒策略切换（彻底停发旧影子，接入 Evo2 双预备役）

## 1. 核心改动事实
- **旧影子策略停发**：`live_monitor/config.json` 中的 `"telegram_alert_strategies"` 已清空为 `[]`。原先配置的 `P-G10m_StepBE_W25`、`PORT_Core3_XCH3_Cap7`、`WTA-Onset_ZC3T_Slope`、`S-B1_StepBE_W25` 等全部正式影子策略不再向 Telegram 推送任何开仓/平仓提醒。
- **Evo2 双预备役接入**：新增 `"telegram_incubator_strategies"`，精准订阅两套收敛后的预备役策略：
  1. `cand_scurve_evo2_full_routed`（`🌱 预备役·Evo2全核路由`）
  2. `cand_scurve_evo2_gold_ait_5m_2d`（`🌱 预备役·Evo2单核趋势`）

## 2. 关键代码调整
1. [`live_monitor/config.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/config.json)：
   ```json
   "telegram_alert_strategies": [],
   "telegram_incubator_strategies": [
     "cand_scurve_evo2_full_routed",
     "cand_scurve_evo2_gold_ait_5m_2d"
   ]
   ```
2. [`live_monitor/monitor_daemon.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/monitor_daemon.py)：
   - 在 `_dispatch_telegram_alerts` 中新增预备役专用信号适配逻辑：读取 `state/incubator/{strat_id}.json`，将前向信号（`is_forward=True`）转换为统一的 `pos` 结构，注入品种中文名映射、大周期背景推断及专属标签。
   - 保留了此前确立的平仓盈亏双图标规则（盈利 🎯 / 亏损 💥）。
3. [`live_monitor/incubator/runner.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/runner.py)：
   - `update_incubator_ledgers` 引入 `active_strategy_ids` 过滤参数，支持单插件或白名单子集增量执行。

## 3. 服务状态验证
- **测试**：`test_live_monitor.py` 13/13 OK。
- **服务重启**：PID `71844`
- **巡检验证**：首轮全量巡检耗时 258.40s（历史平仓 213 笔）。
- **实测 CPU**：巡检完毕后立即进入 `S`（深度睡眠态），实测 CPU 稳定维持在 **`0.0%`**，电脑无发热隐患。
