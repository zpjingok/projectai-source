# 2026-11-19 · 沪锡 120m 与焦煤 5m/15m 尺度同构对账及拆小项研究讨论（antigravity，只读对账，未跑回测）

## 一、两段行情实测对账结论（镜像同构 + 1 处大背景差异）

1. **局部结构（`MA20-35` 地基 + `MA10~20` 首次回调）高度同构**：
   - **沪锡 `120m`（`KQ.i@SHFE.sn`，`2026-11-16 08:00 ~ 2026-11-20 00:00`，空头镜像 `side=-1`，28 根闭合 K）**：
     - `MA20-35`：`11-16 14:00` 死叉翻空（`+0.02 ATR`），此后至 `11-20 00:00` 连续 **24 根** `MA20` 斜率向下（`+0.01 ~ +0.28 ATR/根`），`MA20-35` 开口无回缩单调扩至 **`+1.47 ATR`**。
     - `MA10~20` 首次回调：`11-16 20:00 ~ 11-17 14:00`（**7 根**）高点（`345,488 / 345,094`）刺入 `MA10~MA20` 走廊但收盘从未破 `MA20`；`MA5` 反穿 `MA10` **4 根**，最大反穿深度 **`-0.29 ATR`**；`11-17 20:00` 收 `333,536` 向下脱离走廊重拉扇形。
     - 升 2 倍周期至 `240m`：`120m` 的 `10-20` 走廊回调自动平滑为 `240m` 上 `MA5` 不反穿 `MA10` 的 `5-10-20` 浅回靠。
   - **焦煤 `5m`（`KQ.i@DCE.jm`，`2026-11-19 10:55 ~ 2026-11-19 22:50`，多头 `side=+1`，48 根闭合 K）**：
     - `MA20-35`：`13:55` 金叉翻多（`+0.06 ATR`），此后至 `22:50` 连续 **36 根** `MA20/MA35` 零负斜率（`dm20 = +0.07 ~ +0.35 ATR/根`），`MA20-35` 开口扩至峰值 **`+2.12 ATR`**（`22:50` 为 `+1.92 ATR`）。
     - `MA10~20` 首次回调：`14:20 ~ 21:00`（**9 根**）低点（`1330.7 / 1335.0`）探入 `MA10~MA20` 走廊但收盘从未破 `MA20`；`MA5` 反穿 `MA10` **4 根**（`14:30~14:45`），最大反穿深度同样为 **`-0.29 ATR`**；`21:05` 收 `1345.0` 向上脱离走廊。
     - 升 3 倍周期至 `15m`（`15m = 3 × 5m`）：按 $\text{MA}_N(5\text{m}) \approx \text{MA}_{N/3}(15\text{m})$，`5m` 的 `(15, 30, 60)` 精确对应 `15m` 的 `(5, 10, 20)`，故 `5m` 的 `10-20` 走廊回调在 `15m` 上直接呈现为 `5-10-20` 不死叉浅回踩，被影子账本 `S-B1_StepBE_W25` 于 **`2026-11-19 21:15`（`15m → 15m`，`B1_W25(5/10)`）** 捕获：入场 `1341.5`，止损 `1334.24`（`14.52 ticks`），截至 `22:45` 扣 2t 浮盈 **`+4.46R`**（最高 `+4.82R`）。

2. **唯一关键差异（不可混同的背景分界）**：
   - **沪锡 `120m` 属顺大河中继（`all_aligned_with_river`）**：`120m MA60`（`346,979 -> 339,285`）与日线五线全空顺排，故同时命中 `#23/#24 WTA 120m`（`11-18 10:00 @327,738`，`+1.33R`）、`M-Fan_Onset 120m`（`+1.09R`）、`M-Chan_Turn 60m`（`+1.96R`）。
   - **焦煤 `15m` 属河内反转首波起爆（`inside_river_tangle`）**：`21:15` 入场时 `15m` 仍为 `MA20 (1326.0) < MA35 (1327.6) < MA60 (1342.3)`（`MA35/60` 下行），要求 `MA35>60>120` 的 `#23/#24 WTA` 在此完全不触发，仅靠允许 `inside_river_tangle` 的 `S-B1_StepBE_W25` 独立捕获。

## 二、近两日回测绕晕的三处根因

1. **周期（TF）与均线档位（MA 参数）双重叠加冗余**：`5m` 的 `10-20-35` 与 `15m` 的 `5-10-20` 是同一物理走势在不同采样率下的投影。同时遍历 8 个周期 × 3 套快中慢均线（如 `MT4-004`），既重复计数又放进慢背景下的快档假回调（`MT4-004` 新增 `9,228` 笔净亏 `-854.9R`）。
2. **背景顺逆、入场形态、成本过滤、保本离场混在一锅测总账**：把“顺大河中继（沪锡型）”和“河内起爆（焦煤型）”强行塞进同一套过滤条件，加 `WT_A` 漏焦煤、去 `WT_A` 进震荡，来回打补丁。
3. **跨过了 D-59“先看图认准单一图形，再测盈亏”的节奏**：图形本身还没单独立项锁死，就直接看全品种全周期 6 年盈亏表。

## 三、建议拆分的 4 个独立小项（待 ZPJ 确认）

锁定**唯一标准件**（固定一组均线 `5-10-20-35`，不再叠多套 MA 档位，靠切换 TF 覆盖大小级别）：**`MA20-35` 刚交叉/走顺单调扩口 + 价格首次回调进 `MA10~MA20` 走廊（收盘不破 `MA20`）后顺向恢复**。

1. **小项 1（纯看图认形，不跑盈亏，遵 D-59）**：只写这 1 个图形的零魔数识别器，确认同时标出沪锡 `120m`（`11-17 20:00`）与焦煤 `5m`（`21:05`），抽 20~30 张卡片放 `review_pages/` 供 ZPJ 肉眼打勾，认准率满意前不谈钱。
2. **小项 2（按 `MA60` 背景拆成两个独立抽屉对比）**：图形锁死后，分成 **A 顺大河型（沪锡 `120m`）** 与 **B 河内首波起爆型（焦煤 `5m/15m`）** 两个子账分别看各周期净期望与成本占比，不硬揉成一个策略。
3. **小项 3（本级走廊入场 vs 3 倍大周期 `5-10-20` 入场 1 对 1 配对比较）**：固定同一批事件与同一离场，只比“在 `1x TF`（如 `5m/120m`）出 `10-20` 走廊切入”与“在 `2x~3x TF`（如 `15m/240m`）按 `5-10-20` 切入”谁的止损/净 R 更优。
4. **小项 4（最后固定入场比离场）**：前三项冻结后，仅对比 `StepBE` 与 `Wait3R`。

## 四、改动文件与小项 1 执行进展（2026-11-19 · Run 153）
- 讨论归档：`shotcut/conversations/2026-11-19_sn120m_jm5m_scale_equivalence_and_subitem_split.md`。未改现役配置、未改影子账本、零盈亏回测。
- **Run 153（`explore` · 小项 1 纯看图认形已落地）**：
  - 预登记与报告：[`PLAN.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_153_首回10_20走廊型零魔数识别器与第1轮看图认形_antigravity_explore/PLAN.md)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_153_首回10_20走廊型零魔数识别器与第1轮看图认形_antigravity_explore/report.md)、[`run153_first_pb_10_20_recognizer_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_153_首回10_20走廊型零魔数识别器与第1轮看图认形_antigravity_explore/run153_first_pb_10_20_recognizer_explore.py)（SHA `09e4db1e2f48`，耗时 `42.25s`，`DATA_CUTOFF=2026-11-20T02:00:00+08:00`，`Val_Look_Count=0`、`MT4_Look_Count=0`）。
  - 自检与双标尺：P0 三项全 `0` 差；P1 同时精准命中沪锡 `120m` 空头 `2026-11-17T20:00:00+08:00` 与焦煤 `5m` 多头 `2026-11-19T21:05:00+08:00`（注：在 `5m` 上 `MA35>MA60` 且 `dMA60>0` 归入 `DrawerA_MA60Aligned`，但 `5m MA60 < MA120` 且放大至 `15m` 仍逆 `MA60`）。
  - 候选池统计（设计段 `>=2025-01-01` 共 `754,618` 根 K）：`Pass_C1` `1,953` 次（`0.2588%`，`9/9` 周期全覆盖；可读图 `1,560` 次；抽屉 A `1,051` / 抽屉 B `902`）；近邻拒入桶 `NoMA5Cross 1,313 (1,075可读)`、`NoPeakBreak 344 (271可读)`、`FoundationDamaged 6,238 (4,766可读)`。
  - 第 1 轮看图页：[`review_pages/2026-11-19_antigravity_first_pb_10_20_round1.html`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/review_pages/2026-11-19_antigravity_first_pb_10_20_round1.html)（`26` 张 = `2` 标尺 + `24` 盲审打乱卡）与 [`first_pb_10_20_round1_key.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_153_首回10_20走廊型零魔数识别器与第1轮看图认形_antigravity_explore/first_pb_10_20_round1_key.json)。
  - **下一步**：等 ZPJ 打开看图页逐张点选 `✅ 像 / 🔧 差一点 / ❌ 不像` 并复制标注 JSON 粘贴回来，按结果决定微调图形或锁定进入【小项 2】。

## 五、Run 154 (`explore`) 执行成果与核心定案数字（2026-11-19 · ZPJ 豁免 D-59 直接执行）

> 严格 `D-61` 锁定 `Design_2025_2026`（`>=2025-01-01T00:00:00+08:00` 至 `DATA_CUTOFF=2026-11-20T02:00:00+08:00` 共 `754,618` 根闭合 K）；**`Val_Look_Count_Increment=0`、`MT4_Look_Count_Increment=0`**。未改 `live_monitor/`、`research-ui/`、`STRATEGY_ROSTER.md`。

- **脚本与产物**：[`run154_sb1_repro_c1_drawers_tfpair_and_exit_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore/run154_sb1_repro_c1_drawers_tfpair_and_exit_explore.py)（SHA `06cdef241fc4`，耗时 `178.43s`）、[`PLAN.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore/PLAN.md)、[`results_run154.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore/results_run154.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore/report.md)（`verify_report_numbers_in_json = True`）、[`workbench_signals_run154.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore/workbench_signals_run154.json)（`432` 条预览信号/持仓）。
- **P0 自检**：`30` 点因果截断 `= 0`，价格取反镜像 `= 0`，`min_j` 切片 `= 0`，`StepBE / Wait3R` 模拟器误差 `= 0.00e+00`。

### 锁定实证结果
1. **`焦煤 15m 21:15 S-B1(5/10)` 解剖 + `沪锡 240m` 双命中 + 零魔数 `ZC510_Curv` 超越（想法池 `#33`）**：
   - `焦煤 15m` (`j=8805`, 多) 上 `own_turn=False`、`m6=False`，实际由 **`fast35_ok` + `B1_FixOppK_MA35`** 抢先触发（`g_pk=1.123 -> 0.631 ATR`，`SL=1334.24 [14.5t/0.95ATR]`，`DrawerB_NonMA60 / inside_river_tangle`，`+4.4628R`）。同引擎 `(5,10)` 亦精准命中 `沪锡 240m 2026-11-17T20:00`（`SL=345573.31 [1185.5t/2.47ATR], +1.6170R`），此前未出现在影子列表仅因 `S-B1` 白名单锁在 `10m/15m/30m`。
   - 零经验常数 **`ZC510_Curv`**（`MA5>10>20, dMA10/20>0, dg10_20>0, saw_shrink, saw_touch_m5, dMA5>dMA5_prev, C>O, C>MA5, dMA3/5>0, SL pb_low-1t`）当根双中两锚点（`jm 15m +4.6286R / 14.0t`、`sn 240m +1.6836R / 1138.6t`）；Design 段 `ZC510_Curv_All`（`3,874 K1`）达 **`D-57 +200.56%/y (+754.1R), 2t +182.77%/y (+687.2R/+0.1774R), DD 41.1%, Eq15% +73.14%, PF 1.30, ΔvsRand +0.1202R (z=+2.89)`**，`ZC510_Curv_W1` 达 **`+144.91%/y (+544.8R), Eq15% +62.63%`**，全面胜过 `SB1_Exact_W25_510 (+101.99%)` 与 `SB1_Exact_W25_Full (+121.44%)`。消融对照 `CharB_ZC510_GapTurn`（改等 `dg5_10>0`）因晚发退化至 `+52.35%/y`（淘汰）。
2. **小项 2（分抽屉 × 全 9 周期 × `D-70`）**：
   - `CounterRiver_Only` 全系负期望或崩溃；`C1_BreakPeak` (`G_14t_W25`) 仅 `D-57 +10.90% (+40.7R)` 且输随机（`Δ-0.0043R`），`DrawerB` 零期望；去 `2.5 ATR` 上限后升至 `+19.58% (+73.6R)`。
   - `ZC510_Curv_W1` 在 **`9/9` 周期 `D-57` 全正**（`7/9` 胜同门控随机）；`ZC510_Curv_All` 在 `DrawerA_MA60 (+93.01%, Eq15% +36.08%)` 与 `DrawerB_NonMA60 (+94.21%, Eq15% +49.71%)` 双抽屉均衡；`D-70` 显示盈利全部来自 `BigTrend_Entry`（`42.8%, +0.9344R` vs 随机 `+0.7797R`），`PureSWave (-0.2143R)` 与 `Chop (-0.6312R)` 仍负；`3m` 不足 `1y` 仅靠 `SumR` 参考。
3. **小项 3（`1x TF C1` vs `2x~3x TF 5-10-20` 配对）**：
   - 重合度低（`NoCap` 对 `Curv_All` 仅配出 `229` 对），小周期虽领先 `20~30` 分钟（`64.6%`），但整体配对均 R 输大周期（`+0.2077R vs +0.3612R, Δ=-0.1535R`），仅 `5m->15m`（`Δ=+0.3244R`）与 `120m->240m`（`Δ=+0.2706R, z=+2.24`）小周期胜出。
4. **小项 4（固定入场 `StepBE` vs `Wait3R`）**：
   - **`C1` 上 `StepBE` 胜 `Wait3R`（`Eq15% +6.59% vs +3.23%`）；但在 `ZC510_Curv_W1` 与 `SB1` 上 `Wait3R` 整体均 R 胜出，且 `DrawerB_NonMA60` 中 `Wait3R`（`Eq15% +59.75%, DD 20.6%`）大幅胜过 `StepBE`（`+38.70%, DD 26.4%`）**（推翻原“非顺大河单更该早推保本”的预设）。
5. **工作台免 HTML 直推 JSON 可行性确认**：`research-ui/model_review.py:155-162` 与 `dynamic_pools.py` 已现成支持标准 JSON 卡片/信号池；建议增设 `strategy-research-v2/MR-模型复盘/research_queues/*.json` + 两条只读接口，避免污染 `16 MB` 实盘复盘缓存。

- **下一步 concreto 选项（待 ZPJ 拍板）**：
  1. 授权修改 `research-ui/` 接入 `research_queues/*.json`（用 `workbench_signals_run154.json` 实测工作台直接看图）；
  2. 或先冻结 **`ZC510_Curv_W1` / `ZC510_Curv_All`（含 `DrawerB + Wait3R` vs `StepBE`）** 准备 D-61 `Val_Pre2025`（`<2025-01-01`）一次性独立验证或仅在设计段进一步隔离 `PureSWave` 失血。

## 六、工作台免 HTML 研究 JSON 直推队列已施工完成（2026-11-20）
- **改动文件**：[`research-ui/model_review.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review.py)（新增 `list_research_queues / research_queue_cards / research_queue_card / judge_research_queue_card`）、[`research-ui/server.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/server.py)（新增 `/api/research-queues*` 路由）、[`research-ui/static/model-review.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/model-review.js)（左侧 `信号` 队列顶部加 `#mrQueueSelect` 切换 `实盘影子队列` 与 `🔬 研究队列`），并已投递首份队列 [`run154_sb1_zc510_c1_preview.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/run154_sb1_zc510_c1_preview.json)（`432` 条）。
- **验证**：Python 端到端取列表/取卡（`432` 卡 / 首卡 `1216` 根 K）通过，`node research-ui/tests/test_model_review_frontend.cjs` 通过（`model review frontend ok`）；因 `8780` 旧进程在跑，重启 `research-ui` 服务后刷新即可用。
