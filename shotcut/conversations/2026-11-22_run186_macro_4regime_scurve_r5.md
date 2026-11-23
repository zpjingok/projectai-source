# 2026-11-22 · Run 186 四类宏观大环境背景 + 非高潮慢线载体 + 盲审修复与 `S-0668` 救回

## 已锁定的决定与边界
1. **接续两步路线第 2 步（"救回,,,再考虑大环境"）**：继 `Run 185` 完成纯局部救回并取得 ZPJ 对 [`local_scurve_rescue_5_10_20_r4.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/local_scurve_rescue_5_10_20_r4.json)（`1 good / 4 not_good / 15 ok`）、[`smooth_scurve_steady_accel_ma1020_r3.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/smooth_scurve_steady_accel_ma1020_r3.json)（`3 good / 3 not_good / 14 ok`）及 [`stunning_fms_turn_confirm_showcase_r1.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/stunning_fms_turn_confirm_showcase_r1.json)（`10 good / 2 not_good`）的复核后，正式接入 **4 类大环境背景 + 非高潮慢线载体 `MA_s`**，修净全部 `9` 张新 `not_good` 并收复 `STR-V2-0012/S-0668`（`8d`）。
2. **明确工作规则**：
   - **`MA5/10` 纪律**：由于 `5` 根窗口噪声大，`MA5/10` 禁止 `HighSpeedCruise`；`StrongImpulseShallowDip` 仅放行近零真弯（`vr <= 0.10`，`STR-V2-0012/S-0607`）或新鲜反抽（`gms(t0) <= 0` 且 `vm_s2` 全正单调递增，`STR-V2-0012/S-0587`）。
   - **非高潮慢线载体**：`MA_s`（`20/35/60`）需 `vs_j >= 0.022`（`5/10` 需 `0.042`）且起涨点不过热 `gms(t0) <= 0.85 ATR`；拒斥晚高潮波（如 `R183_16 INE.sc 15m` `1.13->2.75 ATR`）。
   - **固定 `atr[j]` 归一**：全部四背景判定（紧盘整、大河/成弧、`MA35/60` 分形、超跌首浪）只用末端固定 `atr[j]`，保证仿射镜像严格零差异。
   - **严格 `D-59` 零盈亏**：`Val_Look=0, MT4_Look=0`，未改 Run 179~185 任何脚本，禁用 Run 178。

## 关键文件、数值与结论
- **运行目录**：[`2026-11-22_186_macro_4regime_scurve_r5_ag_explore`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore)
  - 核心模块：[`macro_4regime_scurve_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore/macro_4regime_scurve_lego.py)（`sha12=f017d27bea2f`）
  - 主脚本：[`run186_macro_4regime_scurve_r5_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore/run186_macro_4regime_scurve_r5_explore.py)（`sha12=9fa1ef1353c3`，耗时 `1411.05s`）
  - 结果与报告：[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore/results.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore/report.md)（`verify_report_numbers_in_json = True`）、[`samples_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore/samples_manifest.json)
- **`P0` 与单测**：`30` 处右截断 `0` 差；`5` 组镜像（去重 `32 B3 / 15 B4 / 11 B5` 与逐棒无去重 `52 B3 / 19 B4`）全 `0` 差；`core_v1` `17/17 OK`（`45.224s`）。
- **`P1` 样本表现**：`Gold6 @0 B3/B4/B5 = 6/6`、`All12 @0 B3 = 12/12`、`MA10/20 = 14/14 ±1`、**点名 `11` 救回集 `M1 B3=11/11, B4=11/11`**（含 **`STR-V2-0012/S-0668` `DCE.p 8d` `j=262` `Macro8dDimless` `B5`**；对照 `M3` 严河仅 `6/11` 漏杀 `S-0663, S-0668, S-0633, S-0587, S-0607`）；`R183 #11 IM 15m` 自 `1761313500` 精准顺延至 `1761316200`（`2025-10-24 14:30`）`B5`。
- **`P2` `13` 套队列回归**：全部 `41` 张 `not_good` 在 **`M1 B3=0/41, B4=0/41` 绝对零漏放**（`(20,35)` `0/3`；对照 `M2` 漏放 `1/41` `R183 #16`），保留 `good 29/58`（`M3` 仅 `15/58`）含 `R183 3/3 good`、`R185 #11 good`。
- **`P3` 全市场降噪与新盲审队列**：`40` 序列（`92,713` K）`M1 B4=257` vs `M2 B4=313 (-17.89%)` vs `M3 B4=127 (-50.58%)`；全库 `144` 序列（`1,418,416` K）`B3=8,166 -> B4=3,473 -> B5=2,875`（较 Run 185 `6,271` 降噪 `44.6%`）；导出 [`macro_4regime_scurve_5_10_20_r5.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/macro_4regime_scurve_5_10_20_r5.json)（`20/20` `ModelReview` 校验通过，`10/20/35: 13`, `5/10/20: 7`, `[f,m,s]` 三线高亮，全卡片 `R=None`）。

## 下一步
1. ZPJ 在研究台复核第 5 轮 20 卡队列 [`macro_4regime_scurve_5_10_20_r5.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/macro_4regime_scurve_5_10_20_r5.json)（关注叠加三线载体 `MA_s` 与四类大背景后的图面质量）。
2. 队列过关后，经 ZPJ 同意进入 **D-73 预备役挂载（`live_monitor/incubator/strategies/` 日常只看图观察）** 或开展独立未动验证段前向检验（`Val_Pre2025` 尚 `0` 查看）。
