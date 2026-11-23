# 2026-11-22 · Run 185 纯局部 `MA5/10 ∪ MA10/20` 形态救回（先局部救回、再研大环境）

## 已锁定的决定与边界
1. **盲审确认**：ZPJ 确认 [`smooth_scurve_steady_accel_ma1020_r3.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/smooth_scurve_steady_accel_ma1020_r3.json)（Run 183）`20/20` 全 `ok`。
2. **执行顺序锁定**：按 ZPJ 明确指示，先纯粹在局部 `(5, 10) ∪ (10, 20)` 形态层救回 `STR-V2-0012/S-0663`、`S-0670`、`S-0671`、`GFEX.lc` 样本群及 `S-0607`，**不在 `Run 185` 混入宏观大环境硬门控**（单变量归因）；4 类大背景（`Regime_Squeeze / Regime_River_Arc / Regime_Fractal_S3 / Regime_StrongImpulse`）仅作为只读诊断标签写入元数据，留待下一轮研究。
3. **`D-59` 零盈亏铁律**：`Val_Look_Count_Increment=0, MT4_Look_Count_Increment=0`，导出队列限定 `Design_2025_2026`（`signal_time >= 1735689600`），全卡片 `R=None`。未改动 Run 180~184，禁用 Run 178。

## 核心改动与关键结果
- **运行目录**：[`2026-11-22_185_local_scurve_rescue_r4_ag_explore`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_local_scurve_rescue_r4_ag_explore)
  - 核心模块：[`local_scurve_rescue_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_local_scurve_rescue_r4_ag_explore/local_scurve_rescue_lego.py)（`sha12=9c68df68f2de`）
  - 主跑脚本：[`run185_local_scurve_rescue_r4_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_local_scurve_rescue_r4_ag_explore/run185_local_scurve_rescue_r4_explore.py)（`sha12=c9ee240f54c4`，`1584.19s`）
  - 报告与校验：[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_local_scurve_rescue_r4_ag_explore/report.md)（`verify_report_numbers_in_json = True`）
- **P0 与单测**：`30` 截断 `0` 差；`5` 组仿射镜像（`1,069` B3 / `353` B4 信号）`0` 差（含对 `mt4:USDCNH 60m` `(5,10)` 精确 `0.80` 小数平局的前置 `0.799999` 清界修复）；`core_v1` `17/17 OK`。
- **P1 救回与标杆**：
  - `Gold6 @0 B5 = 6/6`、`All12 @0 B3 = 12/12`、`MA10/20 = 14/14`
  - **点名 10 救回集 `B3=10/10, B4=10/10`**（`L3` 单 `MA10/20` 仅 `6/10`）：
    - `STR-V2-0012/S-0663`、`S-0670`、`S-0671`（`MA10/20`, `HighSpeedCruise`）
    - `STR-V2-0012/S-0584`、`S-0005`、`S-0585`（`R183_Clean`, 后两者 `MA5/10`）
    - `STR-V2-0012/S-0638`、`S-0633`、`S-0587`、`S-0607`（`StrongImpulseShallowDip`, 后两者 `MA5/10`）
  - 遗留记录：`STR-V2-0012/S-0668`（`DCE.p 8d`）因上游 `mean(vm) < 0.075 ATR/bar` 绝对地板未动，待下一轮与大背景同改。
- **P2 零坏卡与好卡保真**：
  - 前 `9` 队列 `31` 张 `not_good`：`L1 B3=0/31, B4=0/31`（对照 `L2` 朴素放宽漏放 `B3=20/31, B4=19/31`）；`R184 not_good = 0`；
  - `Run 183` 刚审完的 `20` 张 `ok` 卡 **`20/20` 全部保留**（`B3/B4/B5 = 20/20`）。
- **P3 扫库与只读大背景统计**：
  - 全库 `144` 序列（`1,417,715` K）：`B3=14,517 -> B4=6,271 -> B5=5,088`；其中 `5,550/6,271 (88.5%)` 自动落在 4 类大背景之一。
  - 导出盲审队列：[`local_scurve_rescue_5_10_20_r4.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/local_scurve_rescue_5_10_20_r4.json)（`20/20` 校验通过，只亮触发双线 `[f, m]`，`R=None`）。

## 下一步
1. ZPJ 在研究台复核 [`local_scurve_rescue_5_10_20_r4.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/local_scurve_rescue_5_10_20_r4.json)（观察无大背景 `4` 卡 vs 有大背景 `16` 卡，以及被救回的 `HighSpeedCruise / StrongImpulseShallowDip / MA5/10` 图面质量）。
2. 基于本轮盲审结论，进入下一轮 **4 类大环境背景分桶门控（兼治 `STR-V2-0012/S-0668` `8d` 慢周期 `ATR` 均速下限）** 研究。
