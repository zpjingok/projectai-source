# MT4-002 预登记方案（严格按 `2026-11-18_mt4_001_review.md` §6 交接规格）：逐笔落盘、三定义趋势归因、两层盈利分层、离场匹配与多周期等风险组合

- **执行者**：`antigravity`
- **日期**：`2026-11-18`
- **依据**：[`knowledge/2026-11-18_mt4_001_review.md`](../../../../knowledge/2026-11-18_mt4_001_review.md) §5~§6、`D-61`、`D-65`、`D-69`
- **编号与数据**：`MT4-002`；仅使用已打开的 **`H3 + C1` (`2023-01-01 ~ 2024-12-31`)**（`MT4_H3_C1_Look_Count: 1 -> 2`）；**`H1 (<=2020)`、`H2 (2021~2022)`、`C2~C5 (2025~2026)` 继续 SQLite 查询层硬阻断，保持 `Look_Count = 0`**。
- **对象与范围**：
  1. 原样重跑 `MT4-001` 的 **15 套冻结策略** + **4 套 `X-0` 对照** + **20 seeds `Ctrl_Gated_Random_XCH3`**（附 20 seeds `Ctrl_Gated_Random_StepBE` 同离场标尺），公式、参数、有效 Tick 与成本口径一律不改，启动时强制校验与 `results_mt4_001.json` 逐格 `0` 误差；
  2. 输出逐笔交易文件 `trades_all.jsonl.gz`（含入场时刻、出场时刻、方向、净 R(`2t`)、止损距离及全部事后分层标签）；**按 §5 / §6 决议不做多空拆分**；
  3. 报告规范：全部表格按格子报 **`策略减随机`（`Δ vs Rand_XCH3`）** 增量及跑赢随机格子比例，不使用“N/15 全正”；跨市场主候选聚焦 **`ZP_SubV`（`ZP_SubV_StepBE`）** 与 **`M_Fan_Onset`**，`H-31` 补丁不再作跨市场主张；不改现役与影子账本。

---

## 一、三种事后趋势定义（跑前写死，严格仅作评估，不得进入信号）

1. **`T1_SwingATR`（摆动幅度法）**：以 `k = 6.0 × ATR_eff` 为反转门槛做经典事后 ZigZag 切分，保留持续 `>= 8` 根、总振幅 `>= 6.0 × ATR_med` 且推进速度 `move / duration >= 0.15 × ATR_med/bar` 的区间。
2. **`T2_EffRatio`（路径效率法）**：$E_t = |C_t - C_{t-20}| / \sum_{k=t-19}^{t} |C_k - C_{k-1}|$，提取 $E_t \ge 0.40$ 且净方向一致连续 `>= 5` 根的区间，将起点回锚至 `[max(idx_2023, r_start - 20), r_start]` 内价格极值、终点锚至 `[r_start, r_end]` 内价格极值，重叠同向合并。
3. **`T3_SlowMASlope`（慢均线斜率法）**：`MA60` 斜率连续同号 `>= 15` 根的区间，末端截齐至区间内价格极值点 `ei`，保留 `ei - i >= 8` 且振幅 `>= 3.0 × ATR_med` 的区间。

### 三块归因指标与判读（每格与汇总均报 `策略 - 随机`）
- **覆盖率 `Cov%`**：所有趋势段中，至少有 1 笔顺势单在前半程（`j_entry <= start + 0.5*(end - start)`）入场的比例（附报任意位置覆盖 `AnyCov%`）。
- **捕获率 `CondCap%` / `AllCap%`**：
  - `CondCap%`（已覆盖段）：`Σ(段内顺势净 2t R) ÷ Σ(段振幅 / 该段顺势单均止损)`；
  - `AllCap%`（全段统一止损分母 `u_cell` = 同格门控池中位止损）：`Σ(全部顺势净 2t R) ÷ Σ(全段振幅 / u_cell)`。
- **震荡失血 `Bleed R`**：入场落在趋势段外（`Outside_R`）+ 段内逆势（`Counter_R`）的净 2t R 合计（守恒：`TrendWith_R + Bleed_R == Total_2t_R`）。`ΔBleed > 0` 表示比随机少失血。
- **判读**：
  - `ΔCov < -5%` → **覆盖低（改入场识别）**；
  - `ΔCov >= -5%` 且 `ΔCondCap < -3%` → **覆盖够但捕获低（改离场）**；
  - `ΔCov >= -5%`、`ΔCondCap >= -3%` 但 `ΔBleed < -5R` → **震荡失血大（缺环境层过滤）**。

---

## 二、两类盈利分层（ZPJ 18:21 补充，嵌套不互斥，跑前写死）

1. **大趋势层 `L1_BigTrend`**：事后长腿摆动幅度 `>= 10.0 × ATR_eff`、`dur >= 15` 根、`move/dur >= 0.12 × ATR_med/bar`。
2. **S 波段层 `L2_SWave`**：事后中小尺度摆动幅度 `>= 4.0 × ATR_eff`、`dur >= 5` 根、`move/dur >= 0.20 × ATR_med/bar`（嵌套于大趋势内部或独立存在）。
3. **逐笔三分类归因**：
   - **`BigTrend`（大趋势单）**：持仓区间 `[j_entry, exit_idx]` 与同向 `L1_BigTrend` 腿有重叠，且该单顺势净推进 `side * (exit_p_eff - entry_p) >= 0.25 * move_big`；
   - **`SWave`（波段单）**：未达大趋势推进门槛，但入场点落在同向 `L2_SWave` 或 `L1_BigTrend` 段内；
   - **`Chop`（震荡失血）**：两者都不沾的单子（净 R 合计）。
4. **策略层输出**：
   - 各策略在大趋势层与波段层的**盈利占比**（正盈利池占比 `BigWin% / SWaveWin%` 及净 R 拆分 `Big_R / SWave_R / Chop_R`）；
   - `L1_BigTrend` 层与 `L2_SWave` 层各自的独立覆盖率 `Cov%`、捕获率 `CondCap% / AllCap%`（含层内全部顺势亏单，零幸存者偏差）及 **`策略 - 随机`** 差值。
5. **附带离场匹配核对（固定同一批入场单变量对比）**：
   - 在 `ZP_SubV`、`M_Fan_Onset`、`U3_Wave`、`PG_Orig`、`NR_P1_B3B` 5 组完全固定入场上，横向对比 `X-CH3 (Wait3R 宽松吊灯)` vs `StepBE (阶梯保本)` vs `X-0 (不保本)` 在 `BigTrend` 与 `SWave` 上的净 R 差，直接检验“吃大趋势配 `Wait3R`、吃波段配 `StepBE`”在外盘是否成立。

---

## 三、可选附加项：多周期等风险组合 vs 同门控随机（无事后挑周期）

事先写死 3 档组合，每档内各 `(品种, 周期)` 独立 `K=1` 记账，按 `1R_slot = 0.5% / N_TFs` 等风险缩放并按平仓时间合并净值，对比 20 seeds `Rand_XCH3`（报 `ΔSumR`、`ΔEq15%DD`、`ΔPF`、`BeatRand X/20`、104 周配对 `z`）：
1. **`MTF_Full2Y_4TF`**：`30m + 60m + 240m + 1d`（全 2 年齐备）；
2. **`MTF_AllNative_6TF`**：`5m + 15m + 30m + 60m + 240m + 1d`；
3. **`MTF_CoreMid_3TF`**：`15m + 30m + 60m`。

---

## 四、`v2` 修订追加（依据 `2026-11-18_mt4_001_review.md` §7 / `F-84` / 修订后 `D-70`）

> 严格遵守宪法第 6 条：已记哈希的 `mt4_002_trend_decomposition_and_multitf_portfolio.py`（`SHA 92eb08963b48`）、`results_mt4_002.json`、`report.md`、`trades_all.jsonl.gz` 原地保留只读；以下三项修正全部由新增脚本 `mt4_002_v2_entry_loc_and_matched_rand.py` 输出至 `results_mt4_002_v2.json`、`report_v2.md`、`trades_all_v2.jsonl.gz`（数据边界仍严守已开启 `H3+C1`，`Look_Count` 维持 `2`；`H1/H2/C2~C5` 硬锁 `0`）。

1. **修正 1（两层归因改按入场位置，废除 v1 事后盈利门槛）**：
   - 不看该单自身盈亏与推进幅度，严格按 `(j_entry, side)` 落点归为：`BigTrend_Entry`（在同向 `L1_BigTrend k=10` 内）、`PureSWave_Entry`（不在同向 `L1` 但落入同向 `L2_SWave k=4` 内）、`Chop_Entry`（两者都不在）；并附 `L1_MA60 (T3)` + `L2_SWave` 交叉核验及 `L1 × L2` 2×2 拆解。
   - 核验各层亏损单占比 `lose_pct%`（排查循环论证）、入场占比 `%`、每笔均 R（对比同离场随机 `ΔAvgR`）及净 R（对比**同笔数+同离场 20 种子随机** `ΔSumR`）。
2. **修正 2（三类瓶颈改用每笔均 R + 20 种子同笔数随机对照 `Rand_MatchN` + 追末端检验）**：
   - 在每个 `(sym, tf)` 格子用 12 步二分校准门控随机池逐笔 K=1 抽样概率 $p^*$，使 20 种子均值笔数精确匹配目标策略笔数 $N$（`Rand_MatchN`，区分同离场 `XCH3 / StepBE / X0`）；
   - 重算 `T1_SwingATR / T2_EffRatio / T3_SlowMASlope` 下 `InTrend_Share%`、`InTrend_AvgR (ΔSameExit)`、`Outside_AvgR (ΔSameExit)`、`Cov% (ΔCov vs MatchN)`、`CondCap% (ΔCondCap vs SameExit)`；
   - 检验 §7.2 待验证猜测（追末端效应）：统计趋势段内后半程占比 `LateHalf% (rel_pos > 0.50)`、段外入场在**同向趋势结束后 `1~5` 根内的比例 `After1to5%`** 及其每笔均 R，与随机对照比较。
3. **修正 3（离场对比改报“策略减同离场随机”）**：
   - 在 `ZP_SubV / M_Fan_Onset / U3_Wave / PG_Orig / NR_P1_B3B` 五组固定入场上，对比 `Wait3R (X-CH3)` vs `StepBE` vs `X-0` 时，分别扣减对应 `20` 种子 `Rand_XCH3 / Rand_StepBE / Rand_X0`（同时报告 8% 基准与同笔数随机两种口径），输出净离场交互差 `Net_ΔΔAvg = ΔAvgR_SameExit(Wait3R) - ΔAvgR_SameExit(StepBE)` 与 `Net_ΔΔSum`。
