# [ABANDONED / 已否决封存 · 勿复用] 2026-11-22 会话记录（Run 178）：`MA10-20` 10 大经典样本曲线模板直比识别

## 1. 最终结案结论（2026-11-22 ZPJ 否决）
- **[ABANDONED / 已否决封存 · 勿复用]**：ZPJ 快速翻阅 [`lego_ma1020_template_r2.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_template_r2.json)（20 张基于 `dist <= 0.450` 抽样的完全未见卡片，未打标），反馈**「大部分还是很丑」**，要求在 Run 目录明确记录负向结论并避免后续研究复用。
- **禁复用产出清单**（已写入 [`CLOSURE_NEGATIVE_VERDICT.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_178_ma1020_template_match_ag_explore/CLOSURE_NEGATIVE_VERDICT.md)）：
  - [`ma1020_template_matcher.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_178_ma1020_template_match_ag_explore/ma1020_template_matcher.py)（`sha12=2c92618c9a1e`）
  - [`core10_templates.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_178_ma1020_template_match_ag_explore/core10_templates.json)（`sha12=afc3baebf5fa`）
  - 判据 `dist <= 0.450` 与派生队列 [`lego_ma1020_template_r2.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_template_r2.json)
- **技术根因**：`N=16` 相位点五通道全局 L2/RMSE 会平均掉局地 2~4 根 K 线的锐角折线、`MA20` 顿挫波动与非成弧拉扯；`lego_ma1020_pure_r1`（18 张未见卡 `61.1% -> 90.9%`）属于窄集合内过拟合假象，样本外全市场直推失灵。

## 2. 本轮实测数字留档（来源：[results.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_178_ma1020_template_match_ag_explore/results.json)）
- **P0 全 0 差**：`30` 截断 `0` 差（`max_dist_diff=0.0`）；`5` 组序列（`196` 信号）仿射镜像 `0` 差（`p0`-shifted 局部窗口消除 `cumsum` 浮点飘移，`max_dist_diff=1e-12`）。
- **旧队列回顾（样本内失真教训）**：`lego_ma1020_pure_r1` 全 `20` 卡 `13/20 (65.0%) -> 12/13 (92.3%)`，未见 `18` 卡 `11/18 (61.1%) -> 10/11 (90.9%)`；`d1_diff_breathing_r1` 坏卡 `0/5`；`duckhead_geo_v2_r1` 坏卡 `0/3` 且跳过 `0/22`；全市场 `36,000` K `B1 ModeA(>=6t) 166 -> B1+Tpl 82 -> B123+Tpl 49`。

## 3. 下次开工的具体起步线索（ZPJ 2026-11-22 收尾指定）
1. **借鉴 `live_monitor/dynamic_blocks/` 里的「成弧判断」（已记入想法池 `#52`）**：
   - 具体代码位置：[`live_monitor/dynamic_blocks/v4_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v4_engine.py#L648-L693)（及 [`v3_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v3_engine.py#L588-L632)）里的 `STATE_ARC_BUILD`（`🟣成弧蓄势(10拉20成弧)`）与 `STATE_ARC_FAILED_SHIFT`（`⚠️35缓成弧失败`）：
     - `STATE_ARC_BUILD`：`side * g10_20 > 0`、`MA20` 未越过 `MA35`（`side*(MA20-MA35)<=0`）、`MA20` `SMA` 与去退窗 `EMA` 同步向前加速（`side*d20>0, side*de20>0, not ma20_decel_now, side*d2e20>=0`）且 `MA35` 顺势支撑/加速（`ma35_support_arc`）。
2. 并行分支参考：今日早些完成的 `Run 177`（[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_177_atomic_single_ma_and_pair_lego_ag_explore/report.md) / [`atomic_single_and_pair_r1.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/atomic_single_and_pair_r1.json)）尚未审阅，下次可先核查其思路或把 `STATE_ARC_BUILD` 纳入单线/成弧动力学研究中。
