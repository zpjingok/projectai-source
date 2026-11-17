# Run 122 方案：D-61 检验段 `Val_Pre2025` 一次性解锁回测结案（`Val_Look_Count: 0 -> 1`）

> **前置授权与冻结声明**：
> - 经 Claude **Run 120**（[REPORT_run120.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/REPORT_run120.md)，`f58ac51e9dab`；`F-54`）独立复验放行，并获 ZPJ（2026-11-17）授权执行；
> - 严禁改动原 Run 115 任何已冻结文件：`run115_d61_backtest_engine_v2.py`（`0d94ec7c81cd`）、`results_design_only.json`（`e2fc98233470`）、`build_report_run115.py`（`3ba41be8efb8`）、`report.md`（`c2a60dc4c784`）、`PLAN.md`（`cf9d20c994e9`）；
> - 通过向冻结引擎传入硬件密钥 `--unlock-val-token 0d94ec7c81cd` 一次性解锁 `Val_Pre2025`（`Val_Look_Count: 0 -> 1`，`MT4_Look_Count = 0`），生成的 `results_val_unlocked.json` 逐字节拷贝至本目录，并由新建报告脚本 `build_report_run122_val_unlocked.py` 严格从 JSON 自动生成结案报告。

---

## 一、冻结版本指纹清单

| 对象 | 路径 | SHA256[:12] |
|---|---|---|
| 冻结回测引擎 v2 | `e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/run115_d61_backtest_engine_v2.py` | `0d94ec7c81cd` |
| D-61 方案协议 v2.1 | `e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/BACKTEST_PLAN_D61.md` | `9cd0b2c21d69` |
| Run 120 独立复验报告 | `e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/REPORT_run120.md` | `f58ac51e9dab` |
| Run 115 原设计段输出 | `e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/results_design_only.json` | `e2fc98233470` |

---

## 二、检验段（`Val_Pre2025`）既定主判准与失败标准（引自 `BACKTEST_PLAN_D61.md` v2.1 §1.2, §2.3, §4）

1. **主判准族（3 候选 + $m = 3$ Holm-Bonferroni 逐步校正）**：
   - 对象：`{E5b_H25_WithM6 (松·5参数+M6), E1_SoftScore (中·连续软几何), E2_V2_Main (严·20道内禀硬几何)}` × `XCH3_Causal` × `S1_H29_ATRFloor05` × `Val_Pre2025 (30m~1d)` × 扣 `2 tick` 每笔净 R × 对同门控（$g_{f,s}>0, v_s>0$）按（品种、周期、载体对、季度、方向）严格配比的随机入场。
   - 门槛（按 `z_cSE_H20_anchor` 降序、单尾正态 $p$ 升序）：
     - Rank 1：$\alpha_1 = 0.05/3 = 0.01667 \implies z \ge 2.128$；
     - Rank 2：$\alpha_2 = 0.05/2 = 0.02500$ 且受 $z \ge 2.000$ 硬下限约束；
     - Rank 3：$\alpha_3 = 0.05/1 = 0.05000$ 且受 $z \ge 2.000$ 硬下限约束。
   - **三档裁决口径**：
     - **`PASS`**：独立事件 $N \ge 30$、扣 2t 净 R $> 0$ 且通过上述 $m=3$ Holm 步进门槛与 $z \ge 2.000$；
     - **`不够判断` / `INSUFFICIENT_POWER`**：独立事件 $< 30$，或 **$30 \le N < 200$、扣 2t 净 R $> 0$ 且对随机差值 $> 0$ 但未达 $z \ge 2.000$ / Holm 门槛**（禁止判作“过拟合/淘汰”）；
     - **`FAIL`**：独立事件 $N \ge 30$ 且扣 2t 净 R $\le 0$，或 $N \ge 200$ 且未过 Holm 门槛，或劣于同门控随机对照。
2. **纯顺势门控随机基准与实验组 A / E6**：
   - 报告 `Gated_Random_XCH3_Baseline` 在 `Val_Pre2025_30m_1d` 的均值、P50 与对 0 的 $z$ 值；
   - 报告 `Val_Pre2025 (30m~1d)` 全部 9 变体、11 单周期、`M6 Single vs Multi_Only` 以及 `E6` 模块归因（重点核验设计段曾 $z > 0$ 的模块是否在 `Val_Pre2025` 延续）。
3. **实验组 B 诊断判准（`E5b_H25_WithM6` 与 `E2_V2_Main` × `Val_Pre2025`）**：
   - **B1 (`H-29`)**：`S1_H29_ATRFloor05` 的 `Equal-DD Net2t R` 不低于 `S0_StructStop_14tGate` 且 `S2_H29_PureATR10` 在同分母下仍保持对随机 $z \ge 2.0$；
   - **B2 静态背景分桶**：`Bucket_3L > Bucket_1L` 且 `L2_BgTiered` / `L2_BgOnly_2L3L` `Equal-DD Net2t R > L1_Flat1`；
   - **B2 动态加仓 (`Layer ③`)**：在活单逐根检查下，受影响交易相比 `L2_BgTiered` 与 `L3b_Simple05ATR_Add` 均显著改善（$z \ge 2.0$）且 `Equal-DD Net2t R` 不降。
4. **实验组 C 离场配对诊断（固定入场名单 × `Val_Pre2025`）**：
   - 各早退分支与 `X0_Runner` 相对 `XCH3_Causal` 须受影响交易配对 $z \ge 2.0$ 且不因误杀 $\ge 3\text{R}$ 大单导致总净 R 下降。
5. **§1.2 短段离场诊断网格（`3m~120m`，56 个触发格）**：
   - 每格须同时满足 4 条规则：① 扣成本期望 `e_d57_atr > 0` 与 `e_2t_atr > 0`（对 `Small` 要求 `Small_Seen_Heavy_6` 与 `Small_Light_Unseen_9` 两组各自 $> 0$；对 `Mid` 看 `Mid_Merged_Val_Pre2025`）；② 对同门控随机 `z_vs_rand >= 2.0`（`Small` 在 `Small_Merged_All` 上判，`Mid` 在 `Mid_Merged_Val_Pre2025` 上判）；③ 去重 `events >= 30`（`Small` 要求两组各自 $\ge 30$）；④ **邻格不塌**（`(a)` `Hit` 至少一个同 `S` 相邻 `T` 满足 ①；`(b)` `DK` 另一个 `S` 满足 ① 且相对纯超时 `paired_diff_vs_timeout_atr > 0`）。若任一格通过且达标，按 §1.2 第 5 条登记新假说 `H-30`；若不满足则记为“不够判断”或“先放着”。

---

## 三、对 Claude Run 120 五项非阻塞工程细节的处理

在不修改冻结脚本 `0d94ec7c81cd` 的前提下，本轮新建报告脚本 `build_report_run122_val_unlocked.py` 逐一落实如下：
1. **独立解锁报告脚本**：不复用含 21 处硬编码 `Design_2025_2026` 的 `build_report_run115.py`，本脚本直接从 `results_val_unlocked.json` 读取 `Val_Pre2025`（主裁决）与 `Design_2025_2026` / `SmallTF_All`（参照）全套表；
2. **Holm `p_holm` 单调列并排展示**：第 8 节同时输出原 JSON `p_holm` 与标准逐步 `cummax(p_holm)`（不影响 `status` 裁决）；
3. **`section_1_2_portfolio_non_conflict` 实盘漂移注明**：在 §7.4 明示该字段读实时 `live_monitor/state/positions.json`（未按 `CUTOFF_TS` 截断）；
4. **极端微 ATR 口径注明**：在 §7 明示全市场 `30m~1d`（含 `Val_Pre2025` 与 `Design_2025_2026`）`< 2 tick` 极端 ATR K 线数为 `0` 根，仅 `3m~15m` 有 `10,866` 根，故 `Val_Pre2025` 零受影响；
5. **次级诊断辅助 `z` 与计数口径注明**：在相关小节写明 E6 / B1·B2 内部配对 / 组 C 使用逐笔 SE（主判准 `m=3` 与 B1 同分母使用事件聚类 `cSE` + 周分块 Bootstrap）、B2 `n_trades` 按 `abs(r) > 1e-12` 计数、以及 `SmallTF_All` B1 `S0` 同分母随机池未剔 `< 14 tick` 柱。
