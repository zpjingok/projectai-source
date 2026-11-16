# Run 111 跑前计划（PLAN.md）：D-61 零盈亏触发笔数与独立事件空跑自检（Dry-Run）

- **日期**：2026-11-16 · antigravity
- **性质**：零盈亏触发计数与样本量充足性（$N \ge 30$）自检，**不读取入场点 $J$ 之后的任何价格数据、不计算任何盈亏**，因此 `Val_Look_Count = 0`（不消耗历史检验段查看次数）。
- **依据方案**：[`BACKTEST_PLAN_D61.md`](../2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/BACKTEST_PLAN_D61.md)（`v1.9`）
- **数据范围与截点**：
  - 品种：`market-data/curated/tianqin/` 全部 15 个国内期货加权指数（`Seen_Heavy_6`: `DCE.p, CZCE.SA, CZCE.OI, GFEX.lc, SHFE.ru, CFFEX.IM`；`Light_Unseen_9`: `CZCE.SH, DCE.jm, DCE.lh, INE.sc, SHFE.ao, SHFE.br, SHFE.ni, SHFE.sn, SHFE.sp`）；不读取 MT4 数据（`MT4_Look_Count = 0`）。
  - 周期（11 个）：`3m, 5m, 10m, 15m, 30m, s60m, 60m, s120m, 120m, 240m, 1d`。
  - 数据截点钉死：`2026-11-10T15:00:00+08:00`（与 Run 60~69 同截点）。
  - 时间段与分组切分：
    - 大周期 `30m ~ 1d`：`Val_Pre2025`（`<= 2024-12-31T23:59:59+08:00`） vs `Design_2025_2026`（`2025-01-01 ~ 2026-11-10T15:00:00+08:00`）；
    - 小周期 `3m ~ 15m`：`SmallTF_All` 按 `Seen_Heavy_6` 与 `Light_Unseen_9` 并排统计；
    - 1.2 节合并周期行：`Small`（`3m/5m/10m/15m`，分 `Seen_Heavy_6` 与 `Light_Unseen_9`）与 `Mid`（`30m/s60m/60m/s120m/120m`，分 `Val_Pre2025` 与 `Design_2025_2026`）。
  - 物理波段事件去重规则（无未来信息版）：同一品种、同一方向，触发收盘时刻间隔 $\le 6$ 根当前周期 K 线（跨周期合并行按收盘时刻间隔 $\le 6$ 小时 / 同交易日同方向波段）归并为一个独立物理事件，同时设置单品种×周期 5 根 K 线冷却锁模拟 `K=1` 持仓去重。

## 1. 待统计的入场版本与特征计数

1. **`E0_Simple5`**：固定三对 `(5,10),(10,20),(20,35)` 的 5 参数内禀鼓包基线（`Scale_SqrtS`）。
2. **`E1_SoftScore`**：`score_s_trend_signal(ruler="intrinsic")` 四轴木桶软打分（`morph_score >= 0.55` & `entry_score >= 0.50`）。
3. **`E2_V2_Main`（内禀尺子主测）**：`s_curve_detector_v2_frozen.check_s_trend_signal(mode="either", ruler="intrinsic")`（`cc1851520002`）。
4. **`E2_V2_Main_Pixel`（像素尺子单变量对照）**：`s_curve_detector_v2_frozen.check_s_trend_signal(mode="either", ruler="pixel")`。
5. **`E3_V2_WithM2`**：`s_curve_detector_v2_frozen.check_s_trend_signal(mode="any_with_m2", ruler="intrinsic")`。
6. **`E4_V2_WithKBar`**：`E2_V2_Main` $\land$ D-62 定案好 K `s_m6_goodk_v22_no_step5_6`（`43066c7fb7d2`）。
7. **`E5a_H25_Base`**：`H-25` 五对 `[(5,10),(10,20),(20,35),(35,50),(50,60)]` 最浅未反穿唯一载体（`s_curve_detector_v2_1_h25.py` `6c1927d6dc2b`，`sqrt_s` + `scaled_f`）。
8. **`E5b_H25_WithM6`（主推宽召回版）**：`E5a_H25_Base` $\land$ D-62 定案好 K `s_m6_goodk_v22_no_step5_6`（同时单列 `Single` 与 `Multi_Only` 占比，以及 Layer ② `Bucket_1L / 2L / 3L` 静态分桶笔数）。
9. **`E5c_H25_ScaleDiff`**：`E5b` 中将间距缩放从 $\sqrt{s/10}$ 替换为 $\sqrt{(s-f)/10}$ 的单变量对照（检验 `(50, 60)` 慢档触发变化）。
10. **今日新增两项经验（想法池 #20 / #21）在入场与背景上的纯计数**：
    - `#20`：顺势 K 中出现“光头底 ($R_1 \le 0.10$) + 长逆势影线 ($R_4 \ge 0.35$)”的千根频率，以及其中伴随“`MA10` 向下圆弧（$v_{10} \le 0, \Delta v_{10} \le 0$）”或高乖离（$\text{ext}_{10} \ge 1.5\text{ ATR}$）的占比；
    - `#21`：顺势环境中出现“`MA3/5/10` 三线速度倒挂（$0 \le v_3 < v_5 < v_{10}$ 且 $\Delta v_3 < 0$）+ 快档粘合（$g_{3,5} \le 0.25\text{ ATR}$）+ 中档悬空（$g_{5,10} \ge 1.10\text{ ATR}$）”的千根频率。

## 2. 跑前预测与什么结果算失败（问题暴露标准）

- **预测 P1（内禀尺子 vs 像素尺子）**：`E2_V2_Main`（`ruler="intrinsic"`）的触发笔数与独立事件数高于 `E2_V2_Main_Pixel`（`ruler="pixel"`），不再因 72 根窗口前排极值压扁画面而漏单。
- **预测 P2（20 道硬门槛 vs 宽召回 `E5b_H25_WithM6` 的样本量充足性）**：
  - 20 道硬门槛的 `E2_V2_Main`（及叠加上 `M6` 的 `E4_V2_WithKBar`）由于召回极低（Run 102 中仅 `3.0%`），在诸多单周期的 `Val_Pre2025` 上独立事件数可能 $< 30$（触发 `INSUFFICIENT_N`）；
  - 而主推宽召回版 **`E5b_H25_WithM6`** 在 `Mid` 合并行的 `Val_Pre2025`、以及 `Small` 合并行的 `Seen_Heavy_6` 与 `Light_Unseen_9` 两个品种组上，去重后独立物理事件数均显著 **$\ge 30$**（满足 D-61 统计检验最低样本量要求）。
- **预测 P3（`E5c` $\sqrt{(s-f)/10}$ vs `E5b` $\sqrt{s/10}$）**：`E5c` 在 `(50, 60)` 慢档上的触发笔数高于 `E5b`（因为 $\sqrt{(60-50)/10} = 1.0 < \sqrt{60/10} = 2.45$）。
- **什么结果算失败 / 需在正式回测前预警**：
  - 若主推版 `E5b_H25_WithM6` 在 `Mid` 合并行的检验段 `Val_Pre2025`、或 `Small` 合并行的 `Seen_Heavy_6` / `Light_Unseen_9` 任一组的独立事件数 $< 30$，则说明即使 `E5b` 也存在样本量不足风险；
  - 若因果截断抽检发现任何 1 个信号点在截断 $t > J$ 数据后发生变化，则判定存在未来函数，必须修复后才能跑正式回测。
