# `wave1_deduction_arm_fsm` (`wave1_deduction_v1.py`) — 第一波层流与零前视 `SMA` 抵扣安全垫预备灯说明书

- **在看什么（大白话）**：不问出身（箱体破出、扫底圆弧、阶梯冲高皆可），在第一波拉起当根利用**已经收盘锁死的历史价格退窗规律**，零前视直接解出未来 $k = 10$ 棒必成轨临界回踩底线 $C_{\text{crit}}(t)$——即“就算接下来 10 根不涨反跌，最多允许跌到哪，靠历史低价筹码自动退窗依然必然把 `MA20 > 35 > 50 > 60` 顶成同向上升”。直接把 `sn2612P 3m 09:00` 锯齿假拉起（安全垫仅 `+1.03 ATR / 27.7%`, `e_tr = 0.139` $\to$ `WD1`）挡在门外，同时对 `sn2612P 3m 22:27`（`+2.55 ATR / 50.3%`）与 `碳酸锂 60m 10-16`（`+3.43 ATR / 109%`）在 `50/60` 金叉前提前亮起 `WD2 / WD3` 首波回踩预备灯。
- **精确闭式解定理（`O(1)` 向量化，零二分搜索，零未来数据）**：
  设方向平移收盘价 $y_j = \sigma(C_j - C_0)$，未来 $k=10$ 根恒定横盘/回踩价为 $y_{\text{hold}}$，则 $\widehat{M}_p(t+k; y_{\text{hold}}) = \bar{S}_{p,k}(t) + \frac{k}{p}y_{\text{hold}}$，其中 $\bar{S}_{p,k}(t) = \frac{1}{p}\sum_{j=t-p+k+1}^t y_j$ 完全由当前及历史收盘价决定。未来 $k$ 棒满足 $\widehat{M}_{20} > \widehat{M}_{35} > \widehat{M}_{50} > \widehat{M}_{60}$ 且 $\widehat{M}_{35} > M_{35}(t), \widehat{M}_{60} > M_{60}(t)$ 当且仅当：
  $$y_{\text{hold}} > y_{\text{crit}}(t) = \max\!\Big(\, y_{20,35}^*(t),\; y_{35,50}^*(t),\; y_{50,60}^*(t),\; \bar{D}_{35,k}(t),\; \bar{D}_{60,k}(t) \,\Big)$$
  其中 $y_{a,b}^*(t) = \dfrac{ab}{k(b-a)}\big(\bar{S}_{b,k}(t) - \bar{S}_{a,k}(t)\big)$，$\bar{D}_{p,k}(t) = \dfrac{1}{k}\sum_{j=t-p+1}^{t-p+k} y_j$ 为即将退窗的 $k$ 根历史老筹码均价。
  成轨安全垫：$M_{\text{safe}}(t) = \dfrac{y_t - y_{\text{crit}}(t)}{\text{ATR}_{14}(t)}$，$R_{\text{safe}}(t) = \dfrac{y_t - y_{\text{crit}}(t)}{\max(y_t - \min_{[t-12..t]} y_{\text{lo}},\, 0.5\text{ATR}_t)}$。
- **三种刻画对决**：`F1_PureDeduction_Margin18`（纯抵扣安全垫）、**`F2_Laminar_Plus_DeductionSafety`（默认：$M_{\text{safe}} \ge 1.75 \land R_{\text{safe}} \ge 0.40 \land e_{\text{tr}} \ge 0.22$ + 锁存底线 `WD3`）**、`F3_Deep60_120_Deduction`（叠加 `60 > 120` 抵扣约束）。
- **什么时候会判错**：代数锁死的是“只要回踩守住 $C_{\text{crit}}$ 则均线必开花”，不能阻止突发黑天鹅直接砸穿 $C_{\text{crit}}$（一旦跌破锁存底线当根自动熄灭 `WD3`）。
