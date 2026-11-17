# 2026-11-17 Run 123：研究逻辑固化（D-65）、S-Trend 三阶段多定义、确定性多均线入场与独立策略年化总榜

- **关联决定与发现**：[DECISIONS.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/DECISIONS.md)（`D-65`）、[FINDINGS.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md)（`F-57`）、[report.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity/report.md)、[results_run123.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity/results_run123.json)。
- **核心结论**：
  1. **`paper_ledger.py` 与影子账本分离**：`paper_ledger.py`（`live_monitor/state/positions.json` & `实时监控看板.md`）仅含实盘 `Run 48`（`X-0`）；影子策略在 `shadow_strategy_ledger.py`（`shadow_strategy_ledgers.json` & `影子策略与组合账本看板.md`）；现已不改实盘配置与 `Cap-7` 前提下，接入 `S-E2_2L3L`、`S-B1_Intra`、`M-Fan_Onset`、`M-Chan_Turn` 四条独立影子账并生成 [独立策略年化与回撤总榜.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/独立策略年化与回撤总榜.md)。
  2. **S-Trend 三阶段跨线对/跨周期规律**：在 `322/344` 有效 `STR-V2-0012` 样本 + `152,994` 条全市场触发中，`Def_B_PinchValley` 根数在 `5m..1d` 各周期近似尺度不变（`5/10: S1=5, S2=4~7`；`10/20: 10, 6~8`；`20/35: 15~16, 7~9`；`35/50: 18~19, 8~13`；`35/60: 21~22, 9~14`；`S2/S1` 中位 `0.51~0.80`）；纯老价格退窗虚拐在样本中仅 `0.4%~1.1%`；Stage 3 `J+2..5` `MA3>MA5` 完整率区分延续（`51~59%`）与失败（`13~15%`），但无条件 `J+5` 强平令期望由 `+0.0563R -> +0.0492R`。
  3. **独立模拟账户年化榜（`100万`本金 · `1R=0.5%=5,000` RMB · 本策略 `K=1` · 扣 `D-57` 实测费滑）**：
     - 长期稳健居首：`Shadow_PG120_XCH3` `+77.93%/y`（`DD 26.2%, 对0 z=+5.36`）；
     - 现役改因果吊灯对照：`Shadow_Run48_XCH3` `+40.11%/y`（`DD 31.5%`） vs `Active_Run48_X0` `+23.98%/y`（`DD 21.9%`）；
     - 确定性多均线落地：`M1_FanExpand_30m1d` `+15.54%/y`（`DD 24.5%`）、`M1_FanExpand_10m1d` `+20.98%/y`（`对0 z=+2.99`）、`M2_ChanPB_30m1d` `+38.44%/y`（`DD 52.7%`）；
     - S-Trend 严选与日内：`S_E2_2L3L` `PF 2.38, wr 41.3%, DD 4.4%, z_rand=+1.98`（等 15%DD `+10.04%/y`）；`S_Run121_B1_10m30m_XCH3` `+28.64%/y`（前向 >=11-09 `57` 笔 `+0.48R`，唯一已为正的日内影子线）。
- **下一步**：① 跟踪 `9` 条独立影子账本（含新接 `4` 条）在前向样本外攒满 `100` 笔的表现；② 针对峰值保证金超 `150%` 的高并发日内线（`M2_ChanPB_10m30m / S-B1 / P-G10m`），后续测 `0.25%` 风险档或总未保本封顶以控制保证金与回撤。
