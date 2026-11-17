# Run 124 跑前预登记方案（PLAN.md · 探索轮）

> 来源假说：`H-25` / 想法池 #23（ZPJ 2026-11-17 口述假说 + 样本 `STR-V2-0012/S-0468, S-0491, S-0492, S-0494`）
> 研究性质：`explore` 探索轮（遵守 `AGENTS.md` 与 `D-65`，不修改现役 Run 48 或 `live_monitor/config.json`）

## 1. 数据范围、截点与分段
- **数据截点**：`CUTOFF_TS = 2026-11-17T08:00:00+08:00`（`CUTOFF_STR = "2026-11-17 08:00:00"`）
- **品种**：`market-data/curated/tianqin/` 与 `cost_table.json` 对齐的全部 15 个主连品种（`KQ.i@CFFEX.IM, KQ.i@CZCE.OI, KQ.i@CZCE.SA, KQ.i@CZCE.SH, KQ.i@DCE.jm, KQ.i@DCE.lh, KQ.i@DCE.p, KQ.i@GFEX.lc, KQ.i@INE.sc, KQ.i@SHFE.ao, KQ.i@SHFE.br, KQ.i@SHFE.ni, KQ.i@SHFE.ru, KQ.i@SHFE.sn, KQ.i@SHFE.sp`）
- **周期**：**仅运行 ZPJ 指定的 6 个周期：`3m, 5m, 10m, 15m, 30m, 60m`**（不跑 `120m, 240m, 1d`）；报告按单周期分开列报，并附 `Intraday_3m_15m`、`Swing_30m_60m`、`All_3m_60m` 汇总。
- **时间分段**：`Full`（截至截点全部数据）、`Design_2025_2026`（`>= 2025-01-01` 至截点）、`Pre2025`（`< 2025-01-01`）。

## 2. D-65 独立模拟账户与成本验收口径
- 初始本金：`1,000,000` RMB；单笔固定风险：`1R = 0.5% = 5,000` RMB（固定金额分母以保证跨策略线性可比）。
- 同策略并发上限：同一 `(symbol, timeframe)` 流内 `K = 1`（持仓未平不开新仓）；跨品种、跨周期允许自然并发，并在账户表如实报告峰值并发持仓与峰值保证金占本金比、最小 1 手风险超 `5,000` RMB 占比。
- 成本口径：并列报告 `Gross`、`Net_1t`、`Net_2t`（双边共扣 2 tick 压力测试）与 `Net_D57`（按 `cost_table.json` 实测双边交易所手续费 + 双边各 1 tick 滑点）。
- 交易下限与说明：默认以 `>= 30` 笔已平仓交易为最低评估门槛，不足 30 笔标 `INSUFFICIENT_N`；同步报告绝对胜率、盈亏比、账户净收益、年化收益、最大回撤、Calmar、对 0 的 `z` 及对同背景门控随机 `RS_bg`（20 seeds 按 `(sym, tf, side)` 匹配笔数）的 `z_vs_rand`。

## 3. 三种数学刻画、触发分支与单变量消融设计
### 3.1 入场刻画比较（默认 `S2_No14t_ATR10` + `X-CH3`）
1. **`C1_Geom_R2_Arc`（几何直线 + 圆弧加速 + 双触发分支）**
   - `MA20` 顺势直线：`[j-15..j]` 线性拟合 $R^2_{20}(j) \ge 0.975$，$\min_{k \in [j-8..j]} v_{20}(k) \ge +0.05\text{ ATR/bar}$，$\bar{v}_{20}[j-10..j] \ge +0.09\text{ ATR/bar}$。
   - `MA35` 圆弧加速：$v_{35}(j) \ge +0.04\text{ ATR/bar}$，且满足（`4` 根窗口加速 $\bar{v}_{35}[j-3..j] \ge \bar{v}_{35}[j-10..j-4] + 0.01$）或（最近 5 根凹谷起弧 $v_{35}(j) \ge v_{35}(j-1) \ge v_{35}(j-2)$ 且 $v_{35}(j) - \min_{k \in [j-5..j-1]} v_{35}(k) \ge +0.015$）。
   - `MA50 / MA60` 配合：$\text{MA20}_j \prec \text{MA35}_j \prec \text{MA50}_j \prec \text{MA60}_j$，$s_{50,5}(j) \ge +0.18\text{ ATR}$，$s_{60,5}(j) \ge +0.08\text{ ATR}$。
   - `MA5/MA10` 回调：最近 `[j-8..j-1]` 曾回缩或逆穿（$\min g_{5,10} \le +0.05\text{ ATR}$ 或 $\min v_{10} \le +0.04\text{ ATR/bar}$），同时 `[j-4..j]` 收盘未有效破坏 `MA35`（$\min \text{side}\cdot(C_k - \text{MA35}_k)/\text{ATR}_k \ge -0.15$）且 `[j-6..j]` `MA10` 未深穿 `MA20`（$\min g_{10,20} \ge -0.35\text{ ATR}$）。
   - 触发 K 与双触发分支：`body}_j \ge 0.25\text{ ATR}$，$0 \le \text{side}\cdot(C_j - \text{MA20}_j)/\text{ATR}_j \le 2.30$，满足 `Trig_Cross`（`MA5` 顺向重穿或贴线再张开 `MA10`，且 $v_5 \ge +0.12, v_{10} \ge +0.02$）或 `Trig_M10Turn`（`MA10` 率先拐头顺向加速：$v_{10}(j) \ge +0.04$, $v_{10}(j) > v_{10}(j-1) + 0.02$, $\min_{[j-4..j-1]} v_{10} \le +0.02$, 且 $v_5 \ge +0.10$ 或 $\Delta v_5 > +0.15$）。
2. **`C1a_Trig_CrossOnly`** / **`C1b_Trig_M10TurnOnly`**：固定 `C1` 背景，单拆 `Trig_Cross` vs `Trig_M10Turn`。
3. **`C2_Kine_VelLadder`（纯运动学速度阶梯）**：将 $R^2_{20}$ 替换为 `[j-10..j]` 速度下限 $\min v_{20} \ge +0.07$ 与极差 $\text{range}(v_{20}) \le 0.22$，叠加 3 根加速 $\Delta_3 v_{35} \ge +0.015$ 与 `MA50/60` 配合及 `Trig_Dual`。
4. **`C3_Score60_RelaxCross`（60 分加权背景 + 宽松回踩）**：按 `MA20` 直线 (25分) + `MA35` 顺势斜率 (20分) + `MA35` 加速 (15分) + `MA50` 配合 (10分) + `MA60` 配合 (10分) $\ge 60$ 分达标 + `Trig_Dual`。

### 3.2 单变量消融（均固定其余条件）
- **`H-29` 小周期止损与分母消融**（固定 `C1` 入场 + `X-CH3` 离场）：
  - `C1_S0_Stop14t`：保留 `3m..30m stop_ticks >= 14` 硬删、`risk = max(stop_dist, 0.5*ATR)`。
  - `C1_S1_No14t_ATR08`：去掉 `14t` 门槛、`risk = max(stop_dist, 0.8*ATR)`。
  - `C1_Geom_R2_Arc`（`S2_No14t_ATR10`）：去掉 `14t` 门槛、`risk = max(stop_dist, 1.0*ATR)`。
- **大河道顺逆滤网消融**（固定 `C1` 入场）：
  - `C1_NoRiverFilter`（默认） vs `C1_StrictRiver`（拒 `counter_river_headwind` 除非 `MA20` 已过河）。
- **离场对照**（固定 `C1` 入场 + `S2_No14t_ATR10`）：
  - `C1_XCH3`（默认 `X-CH3`，+3R 启动 3ATR 吊灯 + 48 根无 2R 超时）
  - `C1_DX_NoClock`（删除 48 根超时强平）
  - `C1_X0`（+2R 锁半仓 + `MA20` runner）
- **基线对照（同 `3m..60m` 15 品种）**：
  - `Ctrl_GatedRand_BG`：仅满足 60 分背景门槛下按 `(sym, tf, side)` 等笔数随机入场 × 20 种子。
  - `Ctrl_M2_ChanPB`：Run 123 `M2_ChanPB`（同 `S2_No14t_ATR10` + `X-CH3`）。
  - `Ctrl_SB1_Intra`：Run 121 `B1` 动态波段（同 `S2_No14t_ATR10` + `X-CH3`）。

## 4. 跑前预测与失败标准
- **预测 P1（样本认出与 H-29 检错）**：`C1_Geom_R2_Arc` 在 `S-0468, S-0491, S-0492, S-0494` 四样本 `J ± 1` 窗内命中率 $\ge 3/4$（且 `S-0468` 因 `4.0t < 14t` 在 `C1_S0_Stop14t` 下被滤除、在 `S2` 下被保留）。**失败标准**：命中 $< 3/4$ 则先查编码与特征诊断，不强调参。
- **预测 P2（分周期独立账户盈亏）**：报告全 6 个周期（`3m/5m/10m/15m/30m/60m`）各自及汇总的 `Net_2t`、`Net_D57` 年化与回撤；检验是否存在特定周期明显亏损（例如 `3m/5m` 高成本磨损）而 `10m/15m/30m/60m` 正盈利的分层规律。
- **预测 P3（`H-29` 小周期 1.0 ATR 保护下限）**：在去掉 `14t` 门槛保留小级别机会的前提下，`S2_No14t_ATR10` 在 `3m..15m` 扣 `2t` 后期望和账户收益优于 `S1_No14t_ATR08`。
- **预测 P4（离场对照）**：`X-CH3` 或 `DX_NoClock` 在 `Net_2t` 年化与尾端 `p90 R` 上优于 `X-0`。
