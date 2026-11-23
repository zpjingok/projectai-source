# 2026-11-22 会话记录：老鸭头三刻度分桶、工作台均线高亮与 D1 差速呼吸第一轮复盘交接

## 1. 本轮已锁定决定与工程落地
1. **D-72 入场与离场解耦共识（ZPJ 拍板）**：
   - `StepBE / FreeBE` 属于死拿大趋势离场，不能用它们在 `5m / 10m` 上的亏损否定 `5-10-20` 形态识别器本身。
   - [cand_duckhead_f3_5_10_20_macro.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/cand_duckhead_f3_5_10_20_macro.py) 已按 ZPJ 指示扩为全周期 `("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")` 并重跑 [runner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/runner.py) `--once`（7 个活跃预备役、4,377 条信号）。
2. **工作台看图分桶与自动高亮对应均线（已上线 `research-ui/static/`）**：
   - [index.html](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/index.html#L23) + [incubator-signals.js](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/incubator-signals.js)：`显示预备役 🧪` 旁新增 `#incubatorStrategyFilter` 下拉框，可单选任一预备役策略并在点击预备役卡片时自动高亮对应均线组（`5-10-20` / `10-20-35` / `20-35-60`）。
   - [app.js](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/app.js#L162)：打通 `loadModelReviewCard` 与 `showModelReviewOverlayInPlace` 的 `highlight_mas`，在 `🧭 信号` 队列或图上点开带 `highlight_mas` 的卡片时，主图自动加粗该卡所属的 3 条均线并将其余均线淡化至 `0.18` 透明度。

## 2. 经典样本 + 新增样本池（下一轮几何公式研究的核心标尺）
- **ZPJ 点名的 10 个核心经典形态**：
  - `STR-V2-0012/S-0584` (`GFEX.lc s60m` 多 `10-20-35`)
  - `STR-V2-0012/S-0622` (`SHFE.sp2701 3m` 多 `10-20-35`)
  - `STR-V2-0012/S-0628` (`mt4:OILUSD 3m` 空 `10-20-35`)
  - `STR-V2-0012/S-0623` (`CFFEX.IM 120m` 空 `10-20-35`)
  - `STR-V2-0012/S-0624` (`CFFEX.IM 2d` 空 `10-20-35`)
  - `STR-V2-0012/S-0476` (`CZCE.SH701 2d` 空 `10-20-35`)
  - `STR-V2-0012/S-0388` (`CZCE.OI701 s60m` 空 `10-20-35`)
  - `STR-V2-0012/S-0060` (`CZCE.SA701 1d` 空 `10-20-35`)
  - `STR-V2-0012/S-0393` (`CFFEX.IM 60m` 空 `10-20-35`)
  - `STR-V2-0012/S-0654` (`mt4:XAUUSD 240m` 空，含两段：`r000001` `2026-11-11 12:00` `5-10-20` 与当前版本 `2026-10-22 04:00` `10-20-35`)
- **2026-11-22 新增测试样本**：
  - `STR-V2-0012/S-0653` (`CZCE.SH701 5m` 空 `10-20-35`)
  - `STR-V2-0012/S-0655` (`mt4:XAUUSD 10m` 空 `10-20-35`；ZPJ 注：快线没弯，算有点为难/更偏平行加速)
  - `STR-V2-0012/S-0656` (`mt4:USDCNH 10m` 多 `20-35-60`)
  - `STR-V2-0012/S-0657` (`mt4:USDCNH 15m` 多 `5-10` / `5-10-20`，与 `S-0656` 放大一级对应)

## 3. `D1_DiffBreathing` 原型复盘暴露出的 3 个致命缺陷（已标记废弃/待重构）
- 队列文件：[d1_diff_breathing_r1.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/d1_diff_breathing_r1.json)
- ZPJ 实盘复盘记录：[d1_diff_breathing_r1.judgments.jsonl](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/d1_diff_breathing_r1.judgments.jsonl)（已标 10 张：5 `good` / 5 `not_good`，纯度仅 50%，**结论：D1 过于宽松，很多识别出来的图形和经典样本差很多**）：
  1. **缺陷 ①（快线没弯出圆头+弯谷，把平行轨道混进来了）**：
     - 反例 `D1_DiffBreathing_18_KQ_i_CZCE_SA_30m_1794999600_short`（`20-35-60`）：ZPJ 批注 *"这里 ma20 没有弯曲 ,和 ma35 平行了 ,属于另外的策略"*。
     - 原因：为了迁就 `S-0655` 放开了“快线不弯曲只轻微减速 (`ReExpand`)”，导致大量快中线近乎平行的图形混入老鸭头。
  2. **缺陷 ②（完全丢了第一波起点 `t0 → t_pk` 的中线平滑度，中线 `M` 自身在波折或者角色错位）**：
     - 反例 `D1_DiffBreathing_14_KQ_i_CZCE_SA_10m_1794406200_long`（`5-10-20`）：ZPJ 批注 *"ma10 没有稳定向上 ,中间有波折"*。
     - 反例 `D1_DiffBreathing_26_KQ_i_CZCE_OI_15m_1794406500_long`（`5-10-20`）：ZPJ 批注 *"10 在这里 是快线 还是中线? 中线的话 就不符合. 这里最多只符合 10-20 10 是快线"*。
     - 原因：`D1` 扔掉了完整第一波起点，只看 `t_pk` 之后短短几根 `vM >= 0`，导致中线 `M` 在前面波折、或者 `M` 实际上是在做快线大弧度弯曲（角色错位：本该归 `10-20-35` 却被 `5-10-20` 误认）的坏卡大量漏入。
  3. **缺陷 ③（快线拱顶至弯谷的形态不够圆顺干净）**：
     - 反例 `D1_DiffBreathing_13_KQ_i_GFEX_lc_60m_1775224800_short`（`10-20-35`）：ZPJ 批注 *"ma10 不好"*。
     - 反例 `D1_DiffBreathing_08_XAUUSD_240m_1792969200_short`（`5-10-20`）：`not_good`。
     - 正例确认：`#02 (S-0654 10-22 XAUUSD 240m 空 10-20-35)`、`#06 (S-0653 SH701 5m 空 10-20-35)`、`#17 (IM 15m 多 10-20-35)`、`#22 (sn 240m 多 10-20-35)`、`#30 (lc 240m 多 20-35-60)` 判 `good`。
