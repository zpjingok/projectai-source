# `box_ma_compression_fsm` (`box_ma_comp_v1.py`) — 箱体多均线簇压缩与破箱沿原子状态机说明书

- **在看什么（大白话）**：专门识别“价格横盘蓄势、把 `MA5..MA60`（及 `MA120`）压扁拧成一根绳”的箱体状态（`BC1_ACTIVE_COIL`），以及“收盘真正脱离箱体实体上/下沿并站上 `MA60`”的确认破箱态（`BC2_BOX_BREAKOUT`）。用 K 线实体极值 $\max(O,C)/\min(O,C)$ 替代脆弱的最高最低影线框，不再因单根扫损长下影（如 `sn2612P350000 3m` `10000` 下影）漏检箱体；同时在未破箱沿的 `BC1` 期内抑制箱内来回反弹造成的假 `T1` 信号。
- **完整数学公式**（原点平移 $o_0, h_0, l_0, c_0$，真实波幅 $\text{ATR}_{14}$）：
  1. 均线簇无量纲带宽：
     $$B_{60}(t) = \frac{\max_{p\in\{5,10,20,35,50,60\}} M_p(t) - \min_{p\in\{5..60\}} M_p(t)}{\text{ATR}_{14}(t)}, \quad B_{\text{slow}}(t) = \frac{\max_{p\in\{20,35,50,60\}} M_p(t) - \min_{p\in\{20..60\}} M_p(t)}{\text{ATR}_{14}(t)}$$
     $$B_{120}(t) = \frac{\max_{p\in\{5..120\}} M_p(t) - \min_{p\in\{5..120\}} M_p(t)}{\text{ATR}_{14}(t)}$$
  2. 抗影线毛刺实体箱沿（`W = 40`，镜像严格不变）：
     $$Q_{\text{hi}}(t) = \max_{k\in[t-W..t]} \max(o_0[k], c_0[k]), \quad Q_{\text{lo}}(t) = \min_{k\in[t-W..t]} \min(o_0[k], c_0[k]), \quad \text{ER}_W(t) = \frac{|c_0[t] - c_0[t-W]|}{\sum_{k=t-W+1}^t |c_0[k] - c_0[k-1]|}$$
  3. 三种刻画对决：
     - `F1_RibbonTight_BodyBox`：$(B_{60} \le 1.80 \lor (B_{\text{slow}} \le 1.15 \land \Delta_{10} B_{60} \le 0)) \land \text{ER}_{40} \le 0.24 \land |u_{35}| \le 0.45 \land (Q_{\text{hi}}-Q_{\text{lo}})/\text{ATR} \le 6.50$；
     - **`F2_ConvergingRope_ClearBreak`（默认）**：兼容紧窄绳与收敛绳 $(B_{60} \le 1.65 \lor (B_{\text{slow}} \le 1.05 \land B_{60} \le 2.30) \lor (B_{\text{slow}} \le 1.30 \land \Delta_{10}B_{60} \le -0.25 \land \text{ER}_{40} \le 0.18))$，破箱要求 $\sigma(c_0[t] - Q_{\text{edge}}) > 0.15\,\text{ATR}_t \land \sigma(c_0[t] - M_{60}[t]) > 0.45\,\text{ATR}_t$；
     - `F3_Deep7MA_RopeOnly`：七线深压缩 $B_{120} \le 2.20 \land B_{60} \le 1.35$ 且收盘突破影线极值。
- **什么时候会判错**：仅持续 `8~12` 根的超短窄旗形未满 `40` 根滑窗时不标 `BC1`（由上层阶梯母体或快线中继承接）。
