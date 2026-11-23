# 【已否决封存 · 勿复用】Run 178（`MA10-20` 10 标杆曲线模板距离直比识别）结案判定

- **最终结论**：**视觉盲审否决（`NEGATIVE_VERDICT` · 封存勿复用）**。
- **否决依据**：ZPJ 快速翻阅 [`lego_ma1020_template_r2.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_template_r2.json)（20 张基于 `dist <= 0.450` 抽样的完全未见卡片，未逐张打标），反馈**「大部分还是很丑，避免被下次研究再次复用」**。

## 1. 明确禁止复用清单（后续 Run 不得继承）
- 禁止复用模块：[`ma1020_template_matcher.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_178_ma1020_template_match_ag_explore/ma1020_template_matcher.py)（`sha12=2c92618c9a1e`）
- 禁止复用模板文件：[`core10_templates.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_178_ma1020_template_match_ag_explore/core10_templates.json)（`sha12=afc3baebf5fa`）
- 禁止复用判据与阈值：以 `N=16` 相位点五通道全局 L2/RMSE 距离 `dist <= 0.450` 作为入场/形态筛选门槛（以及派生队列 [`lego_ma1020_template_r2.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_template_r2.json)）。

## 2. 技术根因复盘（为什么 `lego_ma1020_pure_r1` 上显示 90.9% 却在样本外翻车）
1. **全局 L2/RMSE 对局部畸形不敏感**：16 点均方根误差把局地 `2~4` 根 K 线的锐角折线、`MA20` 停顿/加速-失速波折、`MA10` 歪斜拉扯平均掉；不同幅度/时长曲线被线性插值与峰高 `H` 归一化压扁后，形神俱差的波形也能落在 `dist = 0.35 ~ 0.44` 区间。
2. **`lego_ma1020_pure_r1`（18 张卡）属于小样本错觉**：阈值 `dist <= 0.450` 在旧 `20` 卡队列上的 `90.9%` 分离率不能泛化到全市场未见候选，且多组模板自身 LOO 互距高达 `0.466 ~ 0.855`（只有 `S-0584 / S-0623 / S-0393` 互距 `< 0.45`），导致 `0.450` 圈进大量形状松散的边界段。

## 3. 下一轮研究衔接线索（来自 ZPJ 指示）
- 不再沿用全局曲线 RMSE 模板匹配；下轮优先参考 [`live_monitor/dynamic_blocks/v4_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v4_engine.py#L648-L693)（及 [`v3_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v3_engine.py#L588-L632)）中的 **成弧判断（`STATE_ARC_BUILD` / `STATE_ARC_FAILED_SHIFT`）**：
  - 核心关注：`side * g10_20 > 0`、`MA20` 尚未越过 `MA35`（`side*(MA20-MA35)<=0`）期间，`MA20` 自身 `SMA` 斜率（`d20`）与去退窗 `EMA` 瞬时斜率/二阶加速度（`de20`, `d2e20 >= 0`, `not ma20_decel_now`）同步推升成弧，配合 `MA35` 顺势支撑或加速拐头（`ma35_support_arc`）。
