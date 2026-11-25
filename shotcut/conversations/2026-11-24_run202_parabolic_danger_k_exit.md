# 会话记录 · 2026-11-24 `Run 202` 极拉危险 K（`Parabolic Danger-K`）几何公式与动态离场研究

## 1. 锁定结论与研究分支（已建档，不动现役实盘）
- **新开独立离场分支**：[`quant_lib/exits/parabolic_danger_k/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/parabolic_danger_k/v1.py)（`v1.py`, `version=1.0.0-pdk`, `sha12=4fa36b996e45`, `D-75` 连续 OHLC 棒序）。
- **为什么现有库没抓全（`D-77` 适配体检）**：`47` 份 `STR-V2-0013` 样本（对应 `41` 个独立物理事件）均为“**单波连续急拉后打破层流的第一根 K 线**”（`groups=['K>3']`）；既有 `TS_MA5_Exhaust` 需两波回撤（仅中 `10/47`）、`MA_Spoon_v1_1` 需连续 2 根双线收口（仅中 `7/47`）、`Unified_Exhaust_FSM`（仅中 `14/47`）。
- **核心几何公式 `F1_ElasticSnapback`（`45/47 = 95.7%`，独立事件 `40/41 = 97.6%`）**：
  1. **双尺度橡胶带超伸**：仍在 `MA10` 高位（$(P_C - M_{10})/\text{ATR} \ge -0.30$）且近 3 根满足 **绝对超伸**（$\max(P_{\text{ext}}-M_5)/\text{ATR} \ge 1.20 \land \max(P_{\text{ext}}-M_{10})/\text{ATR} \ge 1.80 \land I_5 \ge 2.80$）**或** **载体比超伸**（$\Lambda_{10/20}^* = \max\frac{P_{\text{ext}}-M_{10}}{\max(M_{10}-M_{20}, 0.35\,\text{ATR})} \ge 2.00 \land d_{\text{ext},5}^* \ge 1.00 \land d_{\text{ext},10}^* \ge 1.20 \land I_5 \ge 2.40$）；
  2. **层流破裂首 K（`k_break` + `snap_m5`）**：出现反向实体 / 长阻力影线 / 2 根折返且 $C - M_5$ 较近 2 根峰值收缩 $\ge 0.25\,\text{ATR}$。
  - **已淘汰备选刻画**：`F2_KinematicLead`（仅 `28/47`）、`F3_DetachedRunBreach`（`40/47`，漏急脉冲型）。
- **为什么出场后有时损失后续趋势利润**：
  - `47` 样本事后 20 根 K 线实际分为两类：**`25` 例（独立 `24`）真 V 型反转/深回吐**，vs **`18` 例（`38.3%`，独立 `13`）高空回踩 `MA5` 一下后爆拉 `+2.83 ~ +17.09 ATR`**（其中 **`16/18`** 位于 `WithRiver` `MA20>MA35>MA60` 顺大河多空排列）。
- **离场执行定性（`Design_2025_2026 ONLY`, `Val_Look=0, MT4_Look=0`, `live_monitor/` 零改动）**：
  1. **`P1_DumpAll`（见危险 K 当根平全仓）→ 已证伪淘汰**：胜率升至 `40%~45.8%`，但 `Top 5%` 肥尾留存率跌至 `45.0%~59.1%`，Step 3A 配对净亏 `-45.98R ~ -205.35R`。
  2. **`5/10/20 Track1_B4` → 维持 `Base`**：`5m` 单周期收紧导致大损（`Base +127.49R` vs `P1..P5 +33.67~+64.40R`）；仅 `P5_ContFailHalf_H3` 在 `5/10/20 Combo SharedK1` 靠腾槽降回撤升至 `+337.74R / DD 38.53R / Eq15 +69.79%`。
  3. **`10/20/35` → `P3_Chandelier18_Disarm` 归入 `D-77` 条件挂起池**：危险 K 出现（`MFE >= 1.5R`）后把吊灯从 `3.0 ATR` 收紧为 `1.8 ATR + 净保本`，若后续收盘创新极值则解除回 `3.0 ATR`。在 `10/20/35 Track2_b5` 1 对 1 净增 `+26.76R`（`Wait3R`, `ddRS +0.0709R`, `WithRiver +23.01R`）/ `+17.08R`（`StepBE`, `ddRS +0.0530R`），在 `10/20/35 Combo SharedK1` 把 `Wait3R` 从 `+203.04R / DD 31.53R / Eq15 +51.27%` 提至 **`+213.68R / DD 20.07R / Eq15 +84.76%`**（`StepBE +172.12R -> +189.23R / DD 21.42R / Eq15 +70.34%`），但因 `Combo` 1 对 1 `Top 5%` 留存 `79.9% / 83.7% < 95%`，暂不进实盘/正式影子。

## 2. 关键文件与产物路径
- 公式与接口：[`quant_lib/exits/parabolic_danger_k/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/parabolic_danger_k/v1.py)（`sha12=4fa36b996e45`）
- 累计样本池：[`quant_lib/exits/parabolic_danger_k/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/parabolic_danger_k/samples_pool.json)（`45` 正例 + `2` 边界漏例 `S-0439/S-0440`，`41` 独立事件）
- 分支说明：[`quant_lib/exits/parabolic_danger_k/README.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/parabolic_danger_k/README.md)
- `Run 202` 完整报告：[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-24_202_parabolic_danger_k_exit_ag_explore/report.md)
- `Run 202` 方案/脚本/结果：[`experiment_plan.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-24_202_parabolic_danger_k_exit_ag_explore/experiment_plan.md) · [`run202_parabolic_danger_k_exit_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-24_202_parabolic_danger_k_exit_ag_explore/run202_parabolic_danger_k_exit_explore.py)（`sha12=c373b48a22d2`）· [`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-24_202_parabolic_danger_k_exit_ag_explore/results.json) · [`samples_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-24_202_parabolic_danger_k_exit_ag_explore/samples_manifest.json)

## 3. 2026-11-25 双向时序串联核查与研究台预备役上线
- **与 `Turtle Soup` / `MA 动能衰减` 的双向时序实证**：
  - 反查 `Run 188` `15` 份 `Turtle Soup` 基准样本（`STR-V2-0013` `S-0551..S-0714`）：**`15/15 (100.0%)`** 于二波假突破前 `4~14` 根（第 1 波急拉顶 `j-14..j-4`）先触发了 `Parabolic Danger-K`。
  - 正拆 `47` 份 `Parabolic Danger-K` 样本：**`39/47 (83.0%)`** 属同一套两条腿衰竭链——① **同拍伴随 (`[j-3..j+3]` 已有 `S3_DECAY_ARMED` 或同出 `TS/S4/Spoon`) `28/47`（`15` 反转/`11` 续涨/`2` 均衡）**；② **先导预警 (`j` 先发 `PDK`，`+1..+15` 根内再出 `TS/MA 衰减`) `11/47`（`7` 续涨/`2` 均衡/`2` 反转）**；③ **单波直接 V 崩（15 根内无二波 `TS`/衰减）`8/47`（`8/8 = 100%` 反转）**。
- **架构重构影响核查**：`2026-11-25` 早上 `live_monitor/incubator/runner.py` 新增四部件挂载（`REGIME_FN / REGIME_GATE_FN / ENTRY_FN / EXIT_FN`）完全保留兼容 `EXIT_ALERT` 单部件薄壳，`exit_ts_ma5_exhaust_v1.py` 与底层 `quant_lib/exits/parabolic_danger_k/v1.py`（`sha12=4fa36b996e45`）均未改。
- **预备役插件上线（ZPJ 授权挂载 `D-73` 观察轨，不动实盘与正式影子）**：
  - 新建 [`live_monitor/incubator/strategies/exit_parabolic_danger_k_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/exit_parabolic_danger_k_v1.py)（`EXIT_SCHEME="EXIT_ALERT"`, `START_DATE="2026-11-25"`，薄封装转发 `parabolic_danger_k.v1` 并把 `reason` 填入 `trig`）；
  - 单测 [`live_monitor/test_incubator.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/test_incubator.py) + [`live_monitor/test_incubator_modular.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/test_incubator_modular.py) `9/9 OK`；
  - `runner.py --once` 更新 [`signals_index.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/incubator/signals_index.json)（`active_strategies=16`, `total_signals=29,856`），其中 `exit_parabolic_danger_k_v1` 产出 `8,727` 条信号（前向 `86` 条），检出 `723` 组同品种同周期 `PDK -> TS` 接力对（如 `KQ.i@INE.sc 5m long` `2026-11-25 09:00 -> 09:35`、`KQ.i@DCE.p 240m short` `2026-11-23 08:00 -> 2026-11-25 08:00`、`KQ.i@SHFE.ni 15m short` `2026-11-24 21:15 -> 23:15`）。

## 4. 下一步可选操作
1. ZPJ 在研究台页面刷新并勾选 `显示预备役 🧪`，同屏对照 `⚠️ 极拉危险K预警(v1)` 与 `⚠️ TS极陡MA5失速离场` 事后走势；
2. 观察一段前向后，如需定量回测两阶段串联离场（`PDK` 首波防 V 崩收紧 $\times$ `Unified_Exhaust_FSM / TS` 二波确认离场），另开 `Run 205` 在 `Design_2025_2026` 验证。
