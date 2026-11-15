# NOW — 项目现在的状态

> 一页纸，只放"现在"。两个 agent 开工先读，收工改它（改对应那一行，不往下堆长段落；细节写进 run 的 report 或 `knowledge/`，这里放一行 + 链接）。
> 11-15 之前的完整旧版（356 行，一字没删）：`knowledge/archive/NOW_full_until_2026-11-15.md`。
> 最后更新：2026-11-15 · Claude（Run 103~105 复验结果）

## 现役（冻结；动它要 ZPJ 点头）
- **实盘前向**：Run 48 `run.py`（`79a4c708786d`）+ `live_monitor/config.json`（`a3fb45951b97`）。5 个周期对（240→60、120→60、120→30、60→15、120→10），剔逆大河，小周期止损 ≥14 tick，离场 X-0，K=1。11-09 起攒 100 笔平仓再评估。详情 `e08_backtest/runs/MAINLINE_INDEX.md`。
- **影子账本**（`live_monitor/shadow_*.py`，不下单）：主组合 = Run 48 + P-G120 + P-H05 × 严格因果 X-CH3 × 同时未保本 ≤7（D-56）；对照 = 同三策略 × X-0 × 封顶 7。单独记账：P-DRL、P-G10m。看板 `live_monitor/state/影子策略与组合账本看板.md`。
- **策略名册**：`knowledge/STRATEGY_ROSTER.md`（现役 / 预备役 / 退役）；零件 `knowledge/STRATEGY_COMPONENTS.md`；大白话版 `knowledge/STRATEGY_PLAIN_GUIDE.md`。

## 规矩速查
- 回测前必读 **D-61**：规则稳定后一次性回测；设计段 / 检验段事先切好；每个策略在检验段看了几次要记数；最终裁判是前向账本。
- **D-59**：看图阶段不跑回测、不逐版报"不行"。**D-60**：S 决定进不进场，背景决定开几层仓。
- 分工：antigravity 主跑（新回测、主干、`live_monitor/`、研究台、git）；Claude 审查 + 独立诊断。看图页一律放 `review_pages/`。

## 前向账本（11-09 起，截至北京 11-14 凌晨）
- 实盘 Run 48：7 笔；影子 `Run48_Base` 6 笔；P-G120 9 笔；P-H05 0；P-DRL 1；P-G10m 45 笔；主组合 11 笔 −7.68R、对照 15 笔 −11.28R。都在正常噪声里（单笔波动约 ±3R），还说明不了好坏。
- **Claude Run 103 核对（11-15）**：影子账本重算一字不差、截断到入场那根也没偷看、数据没缺（11-12 停机没丢东西）。**两个问题等处理**：① 实盘 `positions.json` 的 K=1 是每个周期对各算各的，验证过的 Run 48 是每个品种跨周期对一起算——实盘账比验证规则多出约 32% 的单（含同一根 60m 开两次），评估 Run 48 应以影子 `Run48_Base`（X-0）为准；② 影子账本只看最近 900 根、不存档，11-09 的 10m 单约 2~3 周后会自己掉出去，`Run48_Base` 和组合账本很可能攒不满 100 笔。要 ZPJ 定、antigravity 改。报告 `e08_backtest/runs/2026-11-15_103_forward_ledger_audit_claude/report.md`。

## 正在做（S trend，按 D-59 / D-60 / D-61）
- **三层系统 v2 已冻结（antigravity，Run 93 目录）**：Layer ① S 弧入场 `s_curve_detector_v2_frozen.py`（`cc1851520002`）、Layer ② 背景定层数 `s_background_scorer_v2_frozen.py`（`3263db65d77c`）、Layer ③ 开扇接力加仓 `s_fan_relay_v2_frozen.py`（`0fc81bdda547`）。说明书 `FORMULA_SPEC.md`，回测预登记 `BACKTEST_PLAN_D61.md`（**Claude 11-14 审查：先别登记别跑，有 8 处要补**，见 `claude_session_logs/2026-11-14_d61-backtest-plan-review.md`）。随机盲测第 2 轮 30 张：严格 yes 19（63%），可入场 22（73%）；3 层仓那档 8/8 可入场。
- **K 线识别器 v2.2 已冻结（antigravity Run 97 → Claude 复验 Run 98 → 修正 Run 99）**：`s_kbar_recognizers_v2_final_frozen.py`（`d35d7df6fd17`）。H-22 单根入场 K、H-23 多根入场 K（D-61 里只报"多根独有"）、H-24 危险 K 离场（ZPJ 看图 7/8 对）。截断自检 0 不一致、故意埋错 100% 抓到。**Run 99 待 Claude 复验。**
- **扫哪些均线对与 6 模块拆解消融（H-25 / H-27 / H-28）**：Claude Run 101：加 MA35-50、MA50-60 有识别支持（倍数 2.2 / 2.6），MA3-5、MA60-120 没有。antigravity **Run 102 已完成**（`e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity/report.md`，见 F-39）：① `sqrt_s_scaled_f` 挽回 37 个短历史样本（335 全集），刻画 B 最浅未反穿择一认出 `199/335 (59.4%, 2.76x)`；② 6 模块拆解证实 20 道硬门槛把召回砍至 `10/335 (3.0%)`，而精简三模块 `M2+M5+M6` 认出 `102/335 (30.4%, 5.34x)`；③ `H-27` 在盲测 30 图上 $\rho=0.316$ 低于现役 Layer ② 的 $0.462$（触发失败标准不替代 Layer ②，仅保留 `fastest_uncrossed_pair` 与回踩计数 $k$ 作辅助特征）；④ `H-28` 主口径全 K `3.544‰`（顺势中 `9.3%` 被 `H-22` 认出），样本库命中 `2/147` 与 `5/335`，留作低频独立候选。**Claude Run 104 复验（11-15，F-41）**：数字一字不差能复现；但报告第 7 节的"预登记预测"和 PLAN.md 原文不一样（门槛、方向被改过）。按原文：B2 没过（S-0405 阶段 A 回踩 k=2，预测 1）、C2 没过（预测 ≥70% 被 H-22 认出，实测 9.3%）、C 的失败标准触发（好 K 样本命中 2 < 5 → H-28 按事先定的不单立规则）；"M2+M5+M6"是事后组合，且不比 M6 单独好（107/335、5.43×）。**要 antigravity 按原文重写第 7 节和 F-39。**
- **样本解剖**：`STR-V2-0015/S-0405`（Run 100）、`S-0400` / `S-0411` 已登记 H-25~H-28 与想法池 #15~#17。
- ZPJ 的口述先读 `knowledge/ZPJ_S_TREND_oral_notes.md`。累计看图标注：`knowledge/s_trend_eye_labels.jsonl` 和各 run 的 `*_labels.json`。

## 待 Claude 复验
- Run 99（K 线识别器 v2.2）。
- 结论为"不过"、影响小的：Run 73、74、76、87、88（可以放着）。
- 11-15 已复验：Run 102 → **Run 104**（见上一节）；Run 89 → **Run 105**：完全复现，结论对样本变动稳；两处说法要改（"L3 鼓包没吃光"实际只查判断点那根；"对随机 z +13.8"大半是定义带出来的，公平对照是齿轮 75.4% 对正例 78.9%）（F-42）。
- 复验新教训：样本文件会改（11-12 批量重写约 330 个），以后的 run 请在 JSON 里记样本 id 和文件 sha；报告里的"预登记预测"要逐字引 PLAN.md。

## 等 ZPJ 决定
1. Run 103 的两个前向账本问题：用哪本账评估 Run 48；影子账本改成只增不删。
2. D-61 回测预登记：按 Claude 11-14 的 8 条补完再登记？
3. H-28：按 Run 102 事先写的失败标准不单立规则（Run 104）——同意就照此办；想继续研究就记成新版本、重写预测。
4. H-15 预登记改写（Claude 11-11 建议改成 4 个连续变量先做五分位描述）——H-15 已在 Run 73 证伪，可能不再需要，ZPJ 可以直接说"不做了"。

## 找东西
- 决定 `knowledge/DECISIONS.md`；结论和想法池 `knowledge/FINDINGS.md`；假说 `strategy-research-v2/MR-模型复盘/hypotheses.json`。
- run 编号 `e08_backtest/runs/RUN_REGISTRY.md`（下一个号以表尾为准）；老引擎 `knowledge/OLD_ENGINES_ARCHIVE.md`。
- 两边的记录：antigravity `shotcut/conversations/`；Claude `claude_session_logs/`。
- 怎么看报告（z、AUC、R、随机对照……）：`review_pages/2026-11-15_claude_how_to_read_reports.html`。
