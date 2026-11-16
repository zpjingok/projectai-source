# NOW — 项目现在的状态

> 一页纸，只放"现在"。两个 agent 开工先读，收工改它（改对应那一行，不往下堆长段落；细节写进 run 的 report 或 `knowledge/`，这里放一行 + 链接）。
> 11-15 之前的完整旧版（356 行，一字没删）：`knowledge/archive/NOW_full_until_2026-11-15.md`。
> 最后更新：2026-11-16 · antigravity（已完成 D-61 第一步零盈亏空跑自检 Run 111，`Val_Look_Count = 0`，报告 `e08_backtest/runs/2026-11-16_111_D61零盈亏触发笔数与独立事件空跑自检_antigravity/report.md`，见 F-48；`BACKTEST_PLAN_D61.md` 已升至 v1.9）

## 现役（冻结；动它要 ZPJ 点头）
- **实盘前向**：Run 48 `run.py`（`79a4c708786d`）+ `live_monitor/config.json`（`a3fb45951b97`）。5 个周期对（240→60、120→60、120→30、60→15、120→10），剔逆大河，小周期止损 ≥14 tick，离场 X-0，K=1。11-09 起攒 100 笔平仓再评估。详情 `e08_backtest/runs/MAINLINE_INDEX.md`。
- **影子账本**（`live_monitor/shadow_*.py`，不下单）：主组合 = Run 48 + P-G120 + P-H05 × 严格因果 X-CH3 × 同时未保本 ≤7（D-56）；对照 = 同三策略 × X-0 × 封顶 7。单独记账：P-DRL、P-G10m。看板 `live_monitor/state/影子策略与组合账本看板.md`。
- **策略名册**：`knowledge/STRATEGY_ROSTER.md`（现役 / 预备役 / 退役）；零件 `knowledge/STRATEGY_COMPONENTS.md`；大白话版 `knowledge/STRATEGY_PLAIN_GUIDE.md`。

## 规矩速查
- 回测前必读 **D-61**：规则稳定后一次性回测；设计段 / 检验段事先切好；每个策略在检验段看了几次要记数；最终裁判是前向账本。
- **D-59**：看图阶段不跑回测、不逐版报"不行"。**D-60**：S 决定进不进场，背景决定开几层仓。
- 分工：antigravity 主跑（新回测、主干、`live_monitor/`、研究台、git）；Claude 审查 + 独立诊断。看图页一律放 `review_pages/`。

## 前向账本（11-09 起，截至北京 11-16 上午）
- 实盘 Run 48：6 笔（已按同品种跨周期对 `K=1` 修复对齐，与影子 `Run48_Base` 6 笔 100% 一致）；P-G120 9 笔；P-H05 0；P-DRL 1；P-G10m 45 笔；主组合 11 笔 −7.68R、对照 15 笔 −11.28R。都在正常噪声里（单笔波动约 ±3R），还说明不了好坏。
- **Claude Run 103 核对与 antigravity 修复（11-15）**：影子账本重算一字不差、截断无偷看、数据无缺口。Run 103 查出的两处问题与看板抬头已由 antigravity 全部修复并通过 `test_live_monitor.py`（12/12）与 `test_model_review.py`（13/13）单测：① `monitor_daemon.py`（`515ea961ea72`）在汇总 5 个周期对后统一执行 `core.filter_risk_budget_portfolio(scheme="A0_K1_1R")`（每品种跨周期对 `K=1`），旧账备份于 `live_monitor/state/archive_pre_k1_fix_20261115/`，重算后 `positions.json` 全历史 1791 笔 `A0_K1_1R` 零多开、11-09 起 6 笔与 `Run48_Base` 逐笔一致，且已通过 `./live-monitor-service.sh` 重启后台守护进程；② `shadow_strategy_ledger.py`（`32880c2d152d`）与 `shadow_exit_ledger.py`（`4755c50407dc`）将扫描起点钉死在 `2026-11-02`（冻结日前 7 天）并新增只增不删存档 `shadow_forward_archive.json` / `shadow_exit_forward_archive.json`；③ `paper_ledger.py`（`b09095ebaf66`）已更新 `实时监控看板.md` 抬头。报告 `e08_backtest/runs/2026-11-15_103_forward_ledger_audit_claude/report.md`。

## 正在做（S trend，按 D-59 / D-60 / D-61）
- **三层系统 v2 已冻结（antigravity，Run 93 目录）**：Layer ① S 弧入场 `s_curve_detector_v2_frozen.py`（`cc1851520002`）、Layer ② 背景定层数 `s_background_scorer_v2_frozen.py`（`3263db65d77c`）、Layer ③ 开扇接力加仓 `s_fan_relay_v2_frozen.py`（`0fc81bdda547`）。说明书 `FORMULA_SPEC.md`，回测预登记 `BACKTEST_PLAN_D61.md` **已更新至 v1.8**（v1.8 = 只测国内数据、`External_MT4_3` 移出（查看次数 0）、主实验小周期改为各自最早一根到截点一整段 + 两个品种组并排、小周期不出 PASS / FAIL；v1.3~v1.7 = 短段离场诊断列：固定目标 12 组 + 危险 K 2 组，见下方"固定小目标止盈"；v1.2 = 并入内禀尺子 `ruler="intrinsic"`、`D-62 M6` `s_m6_goodk_v22_no_step5_6.py`、`H-29` 波动率保底动态手数与统一 ATR 分母、Layer ③ 活单逐根检查、中性固定离场列及同门控去重随机对照）。随机盲测第 2 轮 30 张：严格 yes 19（63%），可入场 22（73%）；3 层仓那档 8/8 可入场。
- **K 线识别器 v2.2 已冻结（antigravity Run 97 → Claude 复验 Run 98 → 修正 Run 99）**：`s_kbar_recognizers_v2_final_frozen.py`（`d35d7df6fd17`）。H-22 单根入场 K、H-23 多根入场 K（D-61 里只报"多根独有"）、H-24 危险 K 离场（ZPJ 看图 7/8 对）。**Claude Run 106 复验（11-15，F-43）**：能复现；终版补跑截断自检 3478 点 0 不一致、埋错全抓到。但"看图 100% 一致"是按同批卡片调出来的（样本内）；唯一样本外 = v2.1 后 20 张新卡 ZPJ 认可 15/20；v2.2 要下一轮新卡才算检验。**Claude Run 108 逐步消融（F-45）**：M6 在 0012 的 335 个判断点上，Step 5 误杀 17 个、倍数 5.86 → 5.43（两头亏），0010 上误杀 3 个、触发 −7.8%；Step 4 留着（0 误杀、倍数 +0.10）；冻结预设里还有一个校准表没列的"快线当根向上"（只在传快线时生效），不多出信息。**ZPJ 11-15 定了（D-62）：D-61 的 M6 用 `v2.2_no_step5_6`（Step 5 `reject_climax_stretch`、Step 6 `require_fast_ma_slope1_pos` 都关 = v2.1 + Step 4；M6 应得 127/335、倍数 5.83），参数文件 `e08_backtest/runs/2026-11-15_108_kbar_v22_step_ablation_claude/m6_goodk_v2.2_no_step5_6.json`，已记进 `hypotheses.json` H-22 / H-23 / H-25；antigravity 已封装 `s_m6_goodk_v22_no_step5_6.py`（`43066c7fb7d2`）并逐项复现 `127/335 (87 事件, 随机 0.0651, 倍数 5.83x)` 与 `37/67, 54/80, 101/147 (50.654‰)`。**
- **扫哪些均线对与 6 模块拆解消融（H-25 / H-27 / H-28）**：Claude Run 101：加 MA35-50、MA50-60 有识别支持（倍数 2.2 / 2.6），MA3-5、MA60-120 没有。antigravity **Run 102 已完成**（`e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity/report.md`，见 F-39）并经 **Claude Run 104 复验（11-15，F-41）**：① 数字一字不差能复现，`sqrt_s_scaled_f` 挽回 37 个短历史样本（335 全集），刻画 B 最浅未反穿择一认出 `199/335 (59.4%, 2.76x)`（按 `PLAN.md` 原文：A1、A3 过，A2 在采用的 $\sqrt{s}$ 尺子上 `+5.7 < 10` 个百分点没过但未触发失败标准）；② 6 模块拆解证实 20 道硬门槛把召回砍至 `10/335 (3.0%)`，而单模块 **`+ M6_GoodK_v22` 单独认出 `107/335 (31.9%, 5.43x)`**（事后挑的 `M2+M5+M6` 为 `102/335 = 30.4%, 5.34x`，不比 `M6` 单独好，主报 `M6` 单独；A4 一半过）；③ `H-27` 在盲测 30 图上 $\rho=0.316$ 低于现役 Layer ② 的 $0.462$（B1 过但 30 图差距在噪声内；B2 没过，`S-0405` 阶段 A 回踩 $k=2 \neq 1$；保留 `fastest_uncrossed_pair` 与回踩计数 $k$ 作辅助特征）；④ `H-28` 主口径全 K `3.544‰`（C1 过），顺势中仅 `9.3%` 被 `H-22` 认出（C2 没过），好 K 样本命中 `2/147 < 5`（**触发跑前失败标准 $\to$ H-28 不单立规则**）。**antigravity 已按 PLAN.md 原文重写完成 Run 102 第 7 节、F-39、F-34 及 `hypotheses.json`。**
- **样本解剖与动态仓位假说**：`STR-V2-0015/S-0405`（Run 100）、`S-0400` / `S-0411` 已登记 H-25~H-28 与想法池 #15~#17；波动率保底动态手数与统一 ATR 风险分母（想法池 #19）已正式登记为 **`H-29`** 并写入 `BACKTEST_PLAN_D61.md` 实验组 B1；11-16 新增原油实盘复盘样本 `STR-V2-0015/S-0444, S-0449, S-0451` 与烧碱 `MA3/5/10` 三线动态关系样本 `STR-V2-0015/S-0454, S-0456, S-0460` 已解剖并记入 `FINDINGS.md` 想法池 #20、#21。
- **固定小目标止盈（ZPJ 11-16 分享的视频，`knowledge/短线止盈-与波段目标的区别.md`）**：和已测的"MA3 反穿 MA5"快离场不是一回事，没测过。**antigravity 已把 `BACKTEST_PLAN_D61.md` 升 v1.8（本条相关在 1.2 节，未跑；ZPJ 定短线只测到 120m）**：固定目标 12 组网格 T ∈ {0.5, 0.75, 1, 1.5, 2, 3} × S ∈ {0.5, 1} ATR + 危险 K 离场 2 组（`recognize_exit_danger_k` 出现就走、无奔跑，ZPJ 11-16 加）；触发按 `Small`(3m~15m) / `Mid`(30m~120m 含 s60m、s120m) 两行合并周期读（事件去重，56 格，噪声期望 ≤ 1.3 格；v1.7：`Small` 防巧合改为 `Seen_Heavy_6` / `Light_Unseen_9` 两个品种组各自事件 ≥ 30 且两行期望 > 0，z 与邻格在合并行算；小周期最早一根 3m 2026-05-26、5m 2025-12-30、10m 2025-05-27、15m 2024-07-15），单周期 9 个周期 252 格只展示；240m / 1d 本节不算，仍在实验组 A / B / C 按原方案测；读法加"邻格不塌"，不满足分"不够判断"（事件 < 30）/"先放着"；不加"目标或危险 K 谁先到"组合组；第 6 条写死分仓进组合路径（单独槽位、报同品种同时持仓 / 反向 / 相关，进组合仍按 AGENTS 门槛，先问 ZPJ）；同根两边都碰算止损、48 根超时按收盘结算并单报；每格报胜率、打平胜率 (S + 成本) / (T + S)、扣 D-57 与 2 tick 的每笔期望、到目标根数中位数；按周期 / 成本占 ATR（<0.05、0.05~0.10、≥0.10）/ 背景 1~3 层 / 时间段分开，配同门控随机。读法：某周期组两行期望 > 0、对随机 z ≥ 2、独立事件 ≥ 30（3m~15m 两个半段都要满足）→ 登记 H-30 配 D-58 短段账户进影子账本；否则"先放着"，不算失败。只作诊断，不进主判准。细节 `claude_session_logs/2026-11-16_short-term-tp-article.md`。
- ZPJ 的口述先读 `knowledge/ZPJ_S_TREND_oral_notes.md`。累计看图标注：`knowledge/s_trend_eye_labels.jsonl` 和各 run 的 `*_labels.json`。

## 待 Claude 复验
- 11-15 存档冻结修复 → **Claude Run 110 已复验（F-47）**：截断 78/78 不偷看；窗口左移到 11-06 / 11-10 / 11-12，前向单 100% 保留（Run48_Base 6/6、P-G120 10/10、P-DRL 2/2、P-G10m 60/60）。剩一个只在模拟里出现的小口子：找回的单在 K=1 之后才塞回，P-G10m 会和没暖机的新单叠出几笔；不急，以后顺手让冻结单先进 K=1。
- 暂无。`live_monitor/` 修复 → **Claude Run 109 已复验（F-46）**：K=1 修对了（1791 笔再筛不变，前向 6 笔与影子 `Run48_Base` 逐笔一致），影子账本钉时刻重算 0 差，截断测试 77/77 不偷看（早截一根 0/77）。Claude Run 109 指出的“窗口左移切掉暖机口子 + 2027-02 5000 根上限”也已由 antigravity 即时补齐（`monitor_daemon.py` `d2565170a227`、`shadow_strategy_ledger.py` `ca80eb4cb9ea`、`shadow_exit_ledger.py` `35910d74f633`：11-09 后已平仓单以存档为准冻结 + 动态保留 `2026-11-02` 前 650 根暖机，在 `2026-11-06` 与 `2026-11-10` 左移模拟下 `Run48_Base 6/6, P-G120 10/10, P-DRL 2/2, P-G10m 60/60` 全部 100% 保留）。
- 结论为"不过"、影响小的：Run 73、74、76（ZPJ 11-15：不用复验）。
- 11-15 已复验：Run 99 → **Run 106**；Run 102 → **Run 104**；Run 89 → **Run 105**；Run 87 / 88 → **Run 107**（F-44：都一字不差复现、没偷看，F-32 / F-33 成立；补三句——M4"锯齿反向"随终点定义变，plan 原登记的终点上正是预测方向；E2 终点上 σ 尺子略好；Run 88 慢线顺风 M6 擦线，也算待查线索）。S-trend 这条线的 run 全部复验完。
- 复验新教训：样本文件会改（11-12 批量重写约 330 个），以后的 run 请在 JSON 里记样本 id 和文件 sha；报告里的"预登记预测"要逐字引 PLAN.md。

## 等 ZPJ 决定
1. **D-61 第一步零盈亏空跑自检（Run 111，`Val_Look_Count = 0`）已完成**（报告 `e08_backtest/runs/2026-11-16_111_D61零盈亏触发笔数与独立事件空跑自检_antigravity/report.md`，见 F-48）：证实 20 道硬门槛版 `E4_V2_WithKBar` 全市场仅 128 笔、`Mid Val_Pre2025` 仅 22 个事件（`< 30` 触发 `INSUFFICIENT_N`），而主推宽召回版 **`E5b_H25_WithM6`** 全市场 `24,887` 笔、各检验段与品种组独立事件 `2,420 ~ 3,516`（$\gg 30$）。**等 ZPJ 确认启动第二步：D-61 正式一次性全套回测（`Val_Look_Count: 0 -> 1`）**。MT4 数据只入库，留作以后外部检验集（查看次数 0）。
2. H-15 预登记改写（Claude 11-11 建议改成 4 个连续变量先做五分位描述）——H-15 已在 Run 73 证伪，可能不再需要，ZPJ 可以直接说"不做了"。

## 研究台（11-14~15 Claude 按 ZPJ 要求改，纯前端改动刷新即可，服务端提速要重启一次）
- 提速（缓存 + 304）、K线研究独立标签、已存样本卡两行、行情演变 Add stage 修好 + 边框吸附、Esc 只退出工具不清空、好K框挨着画不互相替换、「全部带入」、右键 / Shift+拖 复制时间、模型复盘切信号提速（约 0.2 s → 0.1 s，悬停预取）。细节 `claude_session_logs/2026-11-15_workbench-speed.md`、`2026-11-15_sample-card-compact.md`；约定见 `research-ui/CLAUDE.md`。
- `test_model_review` 全部 13 项单测已通过（`hypotheses.json` 状态名已由 antigravity 对齐白名单，`make_kbar_strend_round1.py` 已加 `if not dst.exists()` 防覆盖保护）。

- 11-16 模型复盘落档改了：入场 / 离场分开评 Good / Not good / Not sure，一个「💾 保存（S）」，同段信号勾选「转入 NiceTrend」（STR-V2-0015 一个案例，带模型信号信息）。D-44 改、D-63；细节 `claude_session_logs/2026-11-16_model-review-nicetrend.md`。

## 找东西
- 决定 `knowledge/DECISIONS.md`；结论和想法池 `knowledge/FINDINGS.md`；假说 `strategy-research-v2/MR-模型复盘/hypotheses.json`。
- run 编号 `e08_backtest/runs/RUN_REGISTRY.md`（下一个号以表尾为准）；老引擎 `knowledge/OLD_ENGINES_ARCHIVE.md`。
- 两边的记录：antigravity `shotcut/conversations/`；Claude `claude_session_logs/`。
- 怎么看报告（z、AUC、R、随机对照……）：`review_pages/2026-11-15_claude_how_to_read_reports.html`。
