# 2026-11-18 · Run 142 样本→几何公式复审（antigravity）

## 做了什么
- 复审 Run 131~141 由样本归纳出的公式（`ZP` 回调谷、`Pool 1~3`、`H-31 Char1 v1/v2`），以及今天冻结的 3 个影子席位。
- 登记 Run 142，做了只读诊断（不涉及盈亏）：`e08_backtest/runs/2026-11-18_142_样本到几何公式复审与公平富集基线诊断_antigravity/`（`run142_fair_enrichment_diagnostic.py` SHA `0d3950836ea4`；`results_run142.json` `70224f18bd10`；`render_report.py` → `report.md`）。
- 复审全文：`knowledge/2026-11-18_sample_to_formula_review.md`；登记 `F-76`；NOW 增加一行。

## 关键数字
- `Char1` 富集：Run 138 原报 `5.53x` 的口径不一致（3 根窗命中 ÷ 单根基线）。公平口径 `4.43x`；实盘并集 `(5,10)∪(10,20)` 口径 `2.38x`，`PatchA` 为 `1.98x`（趋势段 3 根窗基线 38~46%）。11 个样本全部是设计样本。
- `Pool` 并集召回 `83.4%`，背景覆盖 `25.4%`，即 `3.28x`；`P1` `4.79x`；反向召回 `0.6%`。识别力成立。
- 我预测的是 `Char1` `2~3.5x`、`Pool ≤2x`，两项都没猜中，实际识别力比预测强。
- `PatchA+R2`（已冻结）对 `v1+R2`：等15%DD `143.33` 对 `151.05`，DD `12.9%` 对 `11.9%`，年化 `+123.35` 对 `+120.05`。PatchA 没有增效。
- `NR-P1v3_B3B_LC6_3_15m`：Pre25 `+6.1%/y`，Des `+115.9%/y`，跨期证据弱。
- UI / Telegram 在 `(5,10)` 上的 `peak_thr=0.85`，回测 `v1` 是 `1.20`，标签和回测公式不一致。

## 定下的工作规则（提议，待 ZPJ 认可）
- 补丁准入四条：和上一版比；在没参与定阈值的数据上，账户指标不变差；阈值 ±20% 结论不反转；报告新增常数个数。不满足就把样本记为已知漏判。
- 识别率一律同时报窗口基线和实盘口径基线；`11-09` 前向只观察，不用来挑变体。

## 下一步（等 ZPJ 定）
1. `P-G10m_Char1v2_R2`：建议并列增设 `v1+R2` 对照席。
2. Run 143：冻结逻辑原样跑 `15m/30m` 的 Pre2025（准样本外）。
3. Run 144：`Char1_v3` 零常数前瞻余量 \(S_f^{(1)}\le0<S_{slow}^{(1)}\)，先做十档单调性，再和 v1 同入场对照。
4. UI 阈值统一；补登记 `LowCost6` 的出处。

## 改动文件
- 新增：Run 142 目录（PLAN / 脚本 / JSON / report / render_report）、`knowledge/2026-11-18_sample_to_formula_review.md`、本文件。
- 修改：`e08_backtest/runs/RUN_REGISTRY.md`（第 142 行）、`knowledge/FINDINGS.md`（`F-76`）、`NOW.md`（一行）。
- 未改：现役、影子账本、历史 run 脚本、UI。未提交 git。

## 08:20 追加：复核另一对话的 Run 143/144 改动
- 落地并核对过：UI `(5,10)` 阈值改 `1.20`、只用 v1；第 22 席 `P-G10m_Char1v1_R2`（`wobble_key=char1_v1`，与第 19 席同构）；测试 12 + 13 项通过。
- 修正我自己的结论：PatchA 与 v1 互有胜负（10m 是 v1 好，30m Pre2025 是 v2 好）；NR 在 Pre2025 没崩（`15m+30m LC6` PF `1.46`），但量级只有 `~+18%/y`，不是 `+150%`。
- 新问题：
  - 143 与 144 跑同一个 Base，`15m+30m` 出来是 `2500 笔 / +138.1R` 对 `2509 笔 / +101.5R`。原因是 `core.QUALITY_PRIO` 撞车优先级相反（143 优先 30m，144 优先 15m）。
  - 15m/30m 的 Pre2025 被看了 2 次。
  - D2 的单调性是构造出来的；`S_f` 本质是短期动量。
  - `lc` 涨停时 `ATR_eff=0.1429` 出现极值。
  - `LowCost6` 的 Other9 是 `−120R`，资金评估应参考 All15。
- 下一步：先修撞车优先级（分周期记账或事先登记），补记查看次数，查 ATR 极值；P-G10m 三席定好前向节点再裁判。
- 本次改动：复审文档追加 §4、NOW 一行、本记录。没改代码，没提交 git。

## 17:30 追加：复核 MT4-001 外盘结果（另一对话跑的）
- 结论：外盘结果主要由"那个品种、那个周期当时有没有趋势"决定。随机均 R 和策略中位均 R 的相关系数 0.90，跑赢同环境随机仅 69/212。
- "XAU_OIL 30m/60m 赢家"基本是黄金赚的，原油 60m 上 M_Fan / U3 都是负。黄金 60m 的随机本身就是 +14.1R。
- "每个市场有专属周期"没有证据。小周期扛不住成本，国内外是同一个机制。
- 建议：报告一律用"策略减随机"增量；补多空拆分；下一步进化放在环境层过滤（同时加在随机对照上），不再加 Char1 那类补丁；周期适配规则要事先写死，只用一次 C2 验证。
- 文件：`knowledge/2026-11-18_mt4_001_review.md`、`knowledge/scripts/mt4_001_vs_random_review.py`、FINDINGS `F-82`。没改代码，没提交 git。

## 18:18 ZPJ 对 MT4 建议的决定
- 采纳：报告按格子写"策略减随机"增量；跨市场候选只带 ZP_SubV 和 M_Fan_Onset；下一个外盘实验做环境层过滤 × 随机（只用 H3+C1，规则冻结后再开 C2）。
- 不采纳：多空拆分（包括新实验里也不做）；不限制按市场挑周期（AI 保留意见：登记候选格子数和查看次数）。
- 趋势段捕获率拆解：采纳，但不在本对话跑。交接规格写在 `knowledge/2026-11-18_mt4_001_review.md` §6。

## 18:26 规则落档
- `knowledge/DECISIONS.md` 新增 D-70，内容四点：
  - 按 品种×周期 格子报"策略减同门控随机"增量；
  - 盈利按大趋势 / 波段 / 震荡失血三类归因；
  - 名册登记策略工种；
  - 外盘取舍规则。
- `AGENTS.md` 第 3 条末尾补了半句并指向 D-70，没有新增行，仍是 60 行。ZPJ 回复"ok"授权。
- 名册的"工种"栏等拆解结果出来后再填。

## 18:47 复核 MT4-002（另一对话跑的）
- 两层归因是循环论证：BigTrend 要求实际推进 ≥ 25% 段幅，结果 BigTrend 里 0 笔亏单。"盈利全来自大趋势"作废。源头是我在 §6 写的规格，已改为按入场位置归类（D-70 第 2 条同步修改）。
- 按每笔重算：策略入场落在趋势段的比例 48%~68%，随机 50%；段内每笔基本不比随机强（只有 U3 +0.16）；段外每笔都比随机多亏 0.2~0.3R。M_Fan 的"失血少"只是笔数少。
- 保留的结论：Wait3R 比 StepBE 好（总 R），但随机也有 −30R 的同向差异，要改报"策略减同离场随机"。
- 账务：两条 D-70 合并为一条；F-82 撞号，我的改为 F-83；新增 F-84。
- 新猜测：段外多亏来自在行情末端触发，下一步统计"入场距上一段趋势结束的根数"并与随机对比。

## 19:15 修正 D-70 第 2 条和交接规格 §6
- D-70 第 2 条改为五点：
  - 按入场位置归类，禁止用结果决定归类；
  - 按每笔比，随机对照至少 20 个种子；
  - 离场比较报"策略减同离场随机"；
  - 覆盖率、捕获率按每笔或按段归一；
  - 事后标注不得进入信号。
- 复审文档 §6 的旧归因句标为作废并划线，现行写法替换进去。

## 19:29 D-70 第 1 条改为"评价主次"
- ZPJ 定：长时间稳定盈利是首要条件（扣成本、各时间分段持续为正、回撤可接受、样本外和前向能延续）。
- "策略减随机"降为次要诊断维度：用来判断盈利有多少来自入场、多少来自当期行情；不是否决线，也不能单独证明策略有效或无效。
- 标题同步修改。`AGENTS.md` 第 3 条已经把随机定位为"归因和诊断"，与此一致，不用动。

## 20:15 18 样本两簇 + Codex 好 K 耦合解剖与工种 A/B 双策略交接规格落档
- 解剖 18 份 `STR-V2-0012` 样本（15 份 `MA35-50/60` 簇 + 3 份 `MA20-35` 簇 `S-0532, S-0571, S-0573`）：
  - `18/18 (100%)` 满足载体河道在回调期间单调扩张（15 份满足 $\Delta_5 g_{35,60} > 0$，3 份满足 $\Delta_5 g_{20,35} > 0$）；`S-0527`（5m）与 `S-0532`（10m）为同一时刻 `1795008600` 的跨周期同波换档（`D-08` 实证），`S-0573` 为反转首波 `MA50` 未金叉。
  - 查出 `Pool 1~3 v3` 在新增盲样上的 3 处状态机死锁：`S-0560` 的 `B1` 回调开头早发后未按更深谷底重置；`S-0557/S-0566` 的 `deep_broke_spine` 要求破前波极值才解锁；`S-0573` 的三慢线顺排硬门槛。
  - 实测 Codex `STR-V2-0010` 4 套 K+MA 公式：公式一 `W开>=0.25` 仅中 `6/18`（误杀 10 个光头大实体启动 K），而 `W收<=0.25` 中 `16/18`（`j+-1` `18/18`）；公式二（收复逆向 K 开盘价 $c_j > o_{\text{counter}}$）中 `17/18`（`j+-1` `18/18`）；公式四（触穿均线 + 令快均线拐头）中 `16/18` 与 `14/18`。
- 按 ZPJ 决定，将以下两套交接规格写入 `knowledge/2026-11-18_sample_to_formula_review.md` §5，并登记 `FINDINGS.md` `F-85` 与想法池 `#28`：
  1. 基于现有在役/预备役 3 类底座（`ZP_SubV`、`NR-Pool 1~3`、`U3-Wave / P-G120 / Run48`）的单变量消融（拆出受影响边际交易集 + 同步加在同离场随机对照上）；
  2. **工种 A（大趋势 `MA35-60-120` 扩张死拿 `Wait3R`）+ 工种 B（非大趋势 `MA20-35` 局部扩张 × Codex F2/F4 严入场 × `+2R` 保本快离场）双独立策略**，其中工种 B 同入场对比三档离场：① 直接遇危险 K/`MA3<MA5` 全平 vs **② 写法 A（持仓途中若 `MA35>MA60>MA120` 已拉开且扩张则原地晋升工种 A 切 `Wait3R` 死拿）** vs **③ 写法 B（二次延续失败 `ContFail` 离场）**。
- 本轮未改代码，未跑新回测，未提交 git。

## 20:45 Run 147 (`explore`) 全品种回测落地完成（`F-86`）
- **产物与自检**：[`run147_dual_river_expansion_codex_k_and_worktype_ab_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore/run147_dual_river_expansion_codex_k_and_worktype_ab_explore.py)（SHA `7279151a3815` · `197.6s`）、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore/report.md)、`results_run147.json`。`30` 点截断差=`0`、镜像对称差=`0`、模拟镜像差=`0.0`。
- **样本与三底座消融明确定论**：
  1. **准入**：仅 **`NR-Pool 1 Fix1_B1Reset`** 通过消融（全表新增 `406` 笔 `+53.7R / +0.1322R`, 胜率 `36.2%`, `Fwd +2.94R`；`P1_Youth_AllTFs` 等15%DD `+13.83%->+14.80%` 且 `Pre25/Des` 双升、肥尾 `99.4%`）；若做全市场 `14t` 口径可用 `Fix4_CodexF2`（拦截 `2081` 笔 `-15.6R / 2t -51.6R`），但**严禁加到现役 `NR-P1_B3B_LC6`**（跌 `107.01%->99.88%`）。
  2. **作废 / 淘汰（不要动现役）**：
     - 现役 `ZP_5m10m_LC6` / `ZP_Small3_10_LC6` **禁止硬加 `RiverExpand` 或 `CodexF2`**（拦截 `192` 笔赚 `+41.9R / +0.2181R`、`95` 笔赚 `+24.2R / +0.2546R`）；仅 `15m30m_All15` 上 `V1_RiverExpand` 拦 `-13.5R`（等15%DD `5.02%->7.91%`）。
     - `NR-P1 Fix2_SpineRealign`（增 `274` 笔 `+1.6R / 2t -3.7R`）与 `Fix3_StrictExpand5b`（拦 `2129` 笔 `+304.4R`）均淘汰。
     - 底座三（`U3 / P-G120 / Run48`）外挂 `RiverExpand` **全部淘汰**（三者肥尾保留仅 `80.3% / 83.8% / 71.2%`，均被 `U3/PG120` 被拦盈利单打脸，等15%DD 全部大跌）。
- **工种 A vs 工种 B 与写法 A/B 实测定论**：
  1. **保留**：工种 A（大趋势 `MA35>60>120` 扩张）必须死拿 `Wait3R` 或 `StepBE`（`10_60m +50.92%/+52.07%`、`120_240m +532.4R`，用 `FastClose2R` 丢 `62%~73%` 肥尾）；工种 B 在 **`LC6_3m_10m` 下用 `ContFail_Promo`（写法 B + 晋升）** 达 **`+56.31%/y (+149.4R), DD 15.6%, 等15%DD +54.01%/y, 肥尾 85.8%, Fwd 56b +14.99R`**（与工种 A 合成 `1890b +111.25% (+296.0R), Fwd +44.17R`），`DynamicPromote`（写法 A）压回撤至 `11.9%`（`等15%DD +51.45%`）但丢肥尾（`59.7%`）。
  2. **未通过 / 作废部分**：工种 B 的 `WTB_WC25`（收线毛刺）与单加 `Codex F2` 在 `LC6` 均误杀好单（`Blocked_F2` `52b +21.7R/+0.4178R`）；且在全 15 品种 `All15_10m_60m` 上，`WTB|DynamicPromote` 总额及 `D-70` 三位置均跑输 20 种子随机（`+111.6R` vs `Rand +146.0R`、`PureSWave Δ-0.105R`），远逊 `P-G120_Tiered|Base`（`+1038.7R, 等15%DD +51.74%`）。
- **未动目录与配置**：未改 `live_monitor/config.json`、`shadow_*.py`、历史 run 及 `AGENTS.md`；未提交 git。
- **下一步具体动作**：待 ZPJ 决定是否在下一轮仅把 **`Fix1_B1Reset`** 做成 `NR-P1` 候选版本测试、以及是否继续在 **`LC6_3m_10m` 去掉 `W收<=0.25`/重检 `Codex F2`** 下精细对比 `Combo_ContFailPromo|LC6` 与现役 `NR-P1_B3B_LC6` + `ZP-5m10m_LC6` 的相关性与组合增量（而非全市场硬跑工种 B）。

## 21:00 Run 148 (`explore`) 完成两项聚焦跟进验证（`F-87`）
- **产物与自检**：[`run148_nr_p1_fix1_and_lc6_wtb_contfail_portfolio_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-18_148_NR_P1_Fix1B1Reset分支评估与LC6工种B去F2二次延续失败及超短组合增量回测_antigravity_explore/run148_nr_p1_fix1_and_lc6_wtb_contfail_portfolio_explore.py)（SHA `577cb9b6a6df`, `33.4s`）、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-18_148_NR_P1_Fix1B1Reset分支评估与LC6工种B去F2二次延续失败及超短组合增量回测_antigravity_explore/report.md)、`results_run148.json`。截断 `30` 点=`0`、对称=`0`、`StepBE` 对齐 `r128`=`0`、模拟镜像=`0.0`。
- **Part 1 (`Fix1_B1Reset` 与 `S-0560`)**：
  1. `406` 笔新增里 **`B3A`（`277b +32.9R / +0.1186R, Fwd +6.15R`）贡献正期望**，**`B1`（`56b -10.0R / -0.1785R`）负期望（淘汰 `deep_fired_b1` 重置）**；现役 `#17 NR_P1_B3B_LC6` 严格零差；仅 `NR_P1_B3AB_LC6_3_10m_W25` 等15%DD 由 `+80.25%` 提至 `+88.18%`（仍远弱于纯 `B3B_LC6 +107.01%`）。
  2. `STR-V2-0012/S-0560` 漏判根因确认：`rel=-5` 先发 `B1`，后 `rel=-3..0` 未再破 `deep_low`（未重置 `fired_b1`）且 `MA20` 未弯头，在 `rel=0` 被 `fired_b1==1` 挡住。
- **Part 2 (`LC6` 去 `F2/WC25` + `ContFail_Promo` + 等风险 `1/N` 组合)**：
  1. **保留**：`WTB|LC6_3_10` 去掉 `F2/WC25`（`E0_NoF2_NoWC25`）显著领先 `E1/E2/E3`（`ContFail_Promo` 等15%DD `+64.36%, FT 90.8%`）；且把现役 `ZP-5m10m_LC6` 扩展至 `3m+5m+10m` 与 `#17 NR_B3B_LC6` 组成 **`Port2_Active_2Seat_3m10m`（50/50）**，创 **`D-57 +154.02% (+424.0R), DD 19.5%, 等15%DD +118.60%, PF 1.41, Fwd 163b/+37.15R, 峰值保证金 229.8%`**，全面优于现役 `Port0 (+93.02%)` 与单押 `Solo_NR (+107.01% / 保证金 316.7%)`。
  2. **作废 / 不采用**：① 另开第 3 席 `WTB_E0_CFPromo` 因与 `ZP_Small3_10` **`84.0%` 精确同 K 入场重合（在途 `99.8%`）**，`Port5` 被稀释至 `+105.77% / 等15% +94.61% / Fwd +28.47R`；② 在完整 `ZP` 上，`ContFail_Promo` 不如原 `StepBE`（`5m10m` `+56.65% vs +56.86%`；`3m10m` `+101.43% vs +107.02%`），继续保留原 `StepBE`。
- **未动配置**：未改 `live_monitor/config.json`、`shadow_*.py`、历史 run 及 `AGENTS.md`；未提交 git。
- **下一步**：若 ZPJ 确认将 `ZP-5m10m_LC6` 扩为 `ZP-Small3_10_LC6`（加 `3m LC6`）或把 `B3A Fix1`（不含 `B1` 重置）独立入列预备役对照，须先获授权后再改 `STRATEGY_ROSTER.md` / `shadow_*.py`。

## 21:14 Run 149 (`explore`) 去白名单全 `15` 品种 × `8` 周期统一物理门槛 + 长拿短拿分流完成（`F-88`）
- **产物与自检**：[`run149_universal_phys_gate_and_long_short_routing_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-18_149_全15品种全8周期统一物理活跃度门槛与长拿短拿分流普适性回测_antigravity_explore/run149_universal_phys_gate_and_long_short_routing_explore.py)（SHA `81fbb8d471ec`, `70.4s`）、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-18_149_全15品种全8周期统一物理活跃度门槛与长拿短拿分流普适性回测_antigravity_explore/report.md)、`results_run149.json`。截断 `30` 点=`0`、对称=`0`、模拟镜像=`0.0`。
- **关键决定与硬核数字**：
  1. **去掉 `LC6` 白名单和单周期锁死完全成立**：统一物理活跃度+成本门槛 `U_Gate1_PhysActive`（`ATR/tick>=6`, `stop>=10t`, `<=2.5 ATR`, `cr_d57<=16%`, `act20>=80%`）或 `U_Gate2`（`8t/12t/12%/85%`）自动按品种活跃度激活周期（`11` 品种 `8/8`、`SH/ao` `7/8`、`SA/sp` 自动略过 `3m/5m` 从 `10m~240m` 起跑 `6/8`）。`Uni_NR_P1_Youth|U_Gate2|Wait3R` 达 **`8/8` 全周期 + `15/15` 全品种 100% 正期望**（`+47.46%/+913.1R`）；`Uni_Combo|U_Gate1` 达 **`8/8` 全周期 + `14/15` 品种正期望**（仅 `SHFE.ru` 亏损）。
  2. **短拿 / 长短分流在单周期与 `ZP` 上确实压回撤，但绝不能与工种 A 混占同一个 `K=1` 槽位**：
     - 单打 `Uni_ZP_SubV` 时，`SplitEntry_Fast2R` 把回撤从 `32.8%->26.1%`（`U_Gate2 46.8%->29.8%`, `等15% +15.48% > StepBE +12.12%`）；`Uni_Combo` 在 `10m/15m/30m/120m/240m`（`5/8` 周期）上 `SplitEntry/DynamicPromote` 同时赢过纯 `StepBE` 的 `等15%DD` 与 `MaxDD`。
     - **核心分水岭**：跨全 `15×8` 比较，直接只取 **`WT_A_BigTrend · StepBE`（`U_Gate2`：`4,636b, +45.79%/+896.1R, DD 25.7%, 等15% +26.76%, Fwd 91b/+25.24R`）**，比全混合 `Combo`（`8,179b, +896.4R, DD 60.9%, 等15% +11.99%`）少打 43% 交易、拿一样多总盈利、回撤腰斩、等15% 翻倍；`WT_B_NonBig` 用 `DynamicPromote`（回撤 `90.5%->56.6%`, `等15% +6.37%, Fwd +11.40R`）只能分仓独立跑或仅作单周期内分流，不能和 `WT_A` 混抢 `K=1`。
- **未动配置**：未改 `live_monitor/config.json`、`shadow_*.py`、`STRATEGY_ROSTER.md` 及 `AGENTS.md`；未提交 git。
- **下一步**：待 ZPJ 确认是否基于 Run 149 的零白名单框架立一个 **`Uni_WT_A_BigTrend`（`U_Gate2 + StepBE/Wait3R` 全 `15×8` 无品种/周期限制通用候选）** 单独做影子前向对比。

## 21:38 Run 151 (`explore`) 完成 `10` 样本解剖、入场升级 / 去魔法数字推保本证伪与 `2~3` 独立账户 `K=1` 回测（`F-90`）
- **说明**：原规划编号 `150` 因同日 `/btw` 会话已完成 `Run 150 (D68, F-89)`，本轮顺延重编号为 **`Run 151`** 并重跑收口，未触动 `Run 150 (D68)` 目录与 `F-89`。
- **产物与自检**：[`run151_onset_momdecay_and_multi_account_k1_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore/run151_onset_momdecay_and_multi_account_k1_explore.py)（SHA `0ce1289ca287`, `64.5s`）、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore/report.md)、`results_run151.json`。截断 `30` 点=`0`、对称=`0`、模拟镜像=`0.0`。
- **关键决策与数字**：
  1. **样本解剖（`10` 样）**：`STR-V2-0012/S-0584 (s60m j=1226)`、`S-0585 (s120m j=613)`、`S-0599 (s30m j=2455)` 系 `GFEX.lc 2025-10-22` 起爆多周期同源样，`ZP_OnsetUp` 与 `NR_P1_Youth` 均命中 **`3/3`**（`ZP_V0` 为 `0/3`）；`7` 份 `STR-V2-0014` 离场样本上，零魔法数字快河 `MomDecay` 命中 **`6/7`**（`S-0512` 未中），高于 `H-24` `2/7`，但全样本背景率达 `15.4%~24.3%`。
  2. **已证伪 / 作废两条线**：
     - **`[证伪作废]` `E1/E3` 全局入场放宽**：`U1` 上 `E3` 删 `1,260b` 高效单（`+0.2356R`）换 `7,707b` 低效单（`+0.1377R`, `Fwd -22.92R`），拉低 `U1 等15%`（`11.60%->10.83%`）与 `U1/U2/LC6` 前向，**继续保留 `E0_Base`**。
     - **`[证伪作废]` 无门槛提前推保本（`X1/X2/X3`）**：不设 `+1.4R/+2.0R` 安全垫而见 `MomDecay` 就推保本，在 `U1` 虽救回 `1,319~1,483` 笔亏损单把胜率推高到 `41.5%`，却同步震飞 `384~998` 笔 `>=3R` 肥尾单，**净亏 `-522.6R (X1) / -878.5R (X2) / -1,206.1R (X3)`**（`等15%` 跌至 `10.15%/8.63%/7.47%`、`LC6` 由 `43.12%` 跌至 `25.48%/35.87%/23.68%`）。证明 `StepBE` 的 `+1.4R/+2.0R` 不是可随意取消的魔法数字，而是保护大行情过正常抖动的底线门槛。
  3. **多账户 `K=1` 结论**：`2` 账户（`WT_A + WT_B` 各 50%）与 `3` 账户（小/中/大周期各 1/3）明显优于 `1` 账户混跑（`U2 DD 61.1%->41.8%->28.1%`, 峰值占资 `314.4%->215.4%->161.2%`, `等15% +11.94%->+12.81%->+13.53%`），**但仍比不过只开 `1` 个纯 `WT_A_Only` 账户（`U2: +45.76%, DD 25.7%, 等15% +26.74%, Fwd +20.39R, 峰值占资 229.4%`）**；多账户分仓若想不稀释，主账户应给纯 `WT_A`，工种 B 只能作额外独立子账户或辅助实验。
- **未动配置**：未改 `live_monitor/`、`STRATEGY_ROSTER.md`、`AGENTS.md`、他人 `Run 150 (D68)` 及 `F-89`；未提交 git。
- **下一步**：待 ZPJ 决定：① 是否立一个全 `15×8` 零白名单 **`Uni_WT_A_BigTrend`（`U_Gate2 + E0_Base + StepBE`）** 作独立影子前向观察；② 若打算多账户运行，主账户优先锁定纯 `WT_A`，不再继续把“无门槛提前推保本”或全局放宽 `E1/E3` 放入回测。

## 22:34 Run 152 (`explore`) 完成单周期三档同构零常数骨架防深长回调与 `#23 / #24` 五层魔法数字清查（`F-91`）
- **产物与自检**：[`run152_wta_3tier_zc_nodeeplong_and_seat23_24_audit_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/run152_wta_3tier_zc_nodeeplong_and_seat23_24_audit_explore.py)（SHA `662f93e23190`, `59.4s`）、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/report.md)、`results_run152.json`。截断 `30` 点=`0`、对称=`0`、模拟镜像=`0.0`。
- **关键决定与数字**：
  1. **魔法数字清查与零常数替换成立**：彻底拆掉 `OldMagicDL` 的 `11` 个经验常数，改用单周期三档同构零常数 **`ZC_3Tier_Slope`**（`(3,5,10,20,35)/(5,10,20,35,60)/(10,20,35,60,120)` 仅均线周期 + `0`/`1:2` 对称性）后：
     - 碳酸锂 3 起爆样（`S-0584/585/599`）：`ZP_OnsetUp` 命中 `3/3` 且误杀率为 **`0/3`**；
     - 所拦 `671` 笔交易扣 2t 均R为 **`-0.0115R`**（`T3` 额外拦 `2` 笔 `-1.0518R`）；
     - **`WTA_E0_ZC_3Tier_Slope`**（候选 `#23_ZC`）：`4,468` 笔，**`+46.72% (+918.6R), DD 23.5%, 等15%DD +29.77%, PF 1.34, Pre25 +30.2%, Des +124.7%, Fwd 88/+21.84R`**（`DD` 与 `等15%` 双胜 `11` 常数 `OldMagicDL` 与原基准 `WTA_E0`）；
     - **`WTA_Onset_ZC_3Tier_Slope`**（候选 `#24_ZC`）：`4,789` 笔，**`+50.74% (+1,000.2R), DD 28.9%, 等15%DD +26.34%, PF 1.35, Pre25 +30.8%, Des +144.6%, Fwd 98/+11.84R`**。
  2. **三项 `[证伪/淘汰]` 边界**：① 改第 1 层 `WT_A` `j-5` 为 `CharA1b` 跌至 `+38.69%`（保留 `5 = MA5` 周期扩口）；② 误杀 `MA5-10-20` 健康时的 `MA3` 深蹲（`268` 笔均赚 **`+0.2078R`**, `25.7% >=3R`）会少赚 `58R` 且拉低 `Pre25`；③ 多档弹簧入场 `Spring3T` 使回撤升至 `40.1%`（`等15% +18.24%`）。
- **未动配置**：按 ZPJ 要求，**未动 `live_monitor/` 与 `STRATEGY_ROSTER.md`**；未提交 git。
- **下一步**：交付独立对话复审提示词；待新对话复审通过后，再将 `#23` 与 `#24` 双挂写入 `STRATEGY_ROSTER.md` 与 `live_monitor/shadow_*.py`。

## 23:37 独立复审通过：四阶段生命周期总表落档 + `#23 / #24` 正式双挂影子账本完成
- **四阶段完整生命周期落档**：已按 ZPJ 要求将“第一阶段拉开 $\rightarrow$ 第二阶段审回调（时间+深度）$\rightarrow$ 第三阶段重回趋势 $\rightarrow$ 第四阶段良性发展判定（先退再接 vs 死拿）”与已验证零/近零常数模块对号入座总表落档至 [`knowledge/STRATEGY_LEGO_MATRIX.md` §0.2](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_LEGO_MATRIX.md#L18-L27)。
- **双挂接入代码与修复**：已在 [`shadow_strategy_ledger.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/shadow_strategy_ledger.py)、[`live_monitor_bridge.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/live_monitor_bridge.py) 与 [`test_live_monitor.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/test_live_monitor.py) 中正式接入第 **`#23 WTA-E0_ZC3T_Slope`**（主推基线）与第 **`#24 WTA-Onset_ZC3T_Slope`**（起爆扩招 A/B 对照），周期优先序 `("240m", "120m", "60m", "30m", "15m", "10m", "5m", "3m")` 与 `QUALITY_PRIO` (`WTAE0:*` / `WTAOn:*`) 100% 对齐 `Run 152`，登记 `strategy_freeze_date = "2026-11-18"`；并修复 `_get_frozen_scan_deps()` 首次导入脚本覆盖 `core.QUALITY_PRIO` 的副作用及 `ctx["prep"]` 共享引用。
- **3 项硬核验结果（全通过）**：
  - ① **Check A（既有 `#1 ~ #22` 零变化 + 幂等性）**：同进程同缓存下 `24` 席两次调用差异 `0`，`22` 席 vs `24` 席对比 `#1 ~ #22` 全部独立账本与组合账本差异 `0 []`；
  - ② **Check B（30 点截断测试）**：`_scan_wta_zc3t_slope_live` 在 `KQ.i@GFEX.lc 60m` `30` 个截断截面差异 `0`（E0 `37` 笔 / Onset `46` 笔）；
  - ③ **Check C（全套单元测试）**：`live_monitor/test_live_monitor.py` + `research-ui/tests/` 共 `28` 项单元测试 `OK`（`18.055s`）。
- **最新影子账本输出（截至 `2026-11-19T15:21:32+08:00`）**：
  - `#23 WTA-E0_ZC3T_Slope`：回放+前向(`>=11-09`) `102/100` 平、`4` 在途、`XCH3_Net2t +32.94R`（`MtM +36.16R`）；冻结后真前向(`>=11-18`) `18` 笔、`MtM -0.85R`；`Rolling900` `566` 笔 `+164.60R`。
  - `#24 WTA-Onset_ZC3T_Slope`：回放+前向(`>=11-09`) `118/100` 平、`4` 在途、`XCH3_Net2t +35.94R`（`MtM +39.16R`）；冻结后真前向(`>=11-18`) `18` 笔、`MtM +2.32R`；`Rolling900` `609` 笔 `+198.62R`。
- **同轮名册与总表同步**：已更新 [`knowledge/STRATEGY_ROSTER.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_ROSTER.md)（共 `24` 席、写明 `>= 50` 笔 `11-18` 后新平仓配对裁判节点及三条如实披露）与 [`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)；`live_monitor/config.json` 与 `positions.json` 未改动，未提交 git。

## 01:35 均线先后动态传导关系与“势”的两种背景表达（成弧 vs 发散）落档 + 34 样本 1→4 阶段诊断
- **落档位置**：
  1. [`knowledge/STRATEGY_LEGO_MATRIX.md` §0.3](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_LEGO_MATRIX.md#L29-L45)：《均线先后动态传导关系、“势”的两种背景表达（成弧 vs 扇形发散）与 1→4 阶段持续生长/夭折监控总纲（ZPJ 2026-11-19 锁定）》；
  2. [`knowledge/FINDINGS.md` 想法池 #31](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md#L650)：完整登记全部 `34` 份 `STR-V2-0012` 样本（`G1_MA35_50_60` `20` 份、`G2_MA20_35` `6` 份含 [`S-0602`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0602.json) 与 [`S-0479`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0479.json)、`G3_MA10_20` `8` 份含 [`S-0600`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0600.json) 与 [`S-0601`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0601.json)）与 3 种数学刻画。
- **34 样本纯识别诊断脚本与实测结果**（脚本：[`diag_ma_dynamic_relations_34samples.py`](file:///Users/zpjing/.gemini/antigravity/brain/ad8eeb3e-3647-46f5-ad56-040a2e092331/scratch/diag_ma_dynamic_relations_34samples.py)）：
  - **本档载体零受损率**：**`33/34 (97.1%)`** 在前锋快线回调全过程中本档载体斜率未受损（仅 `S-0600` 在金叉次根微颤 `-0.041`）；
  - **“势”的背景与层数分布**：`Fan_3Layer`（3 层全发散共振）**`21/34 (61.8%)`**（后 20 根均 `MFE = 6.10 ATR`）；`Fan_2Layer`（2 层发散托底）**`9/34 (26.5%)`**（后 20 根均 `MFE = 6.21 ATR`）；`Arc_Carrier`（慢线 `MA35` 正曲率成弧 + `MA20` 持续向上，`S-0602`）`1/34`；`Local_10_20`（单层 `10-20` 拉开，`S-0600/0601`）`2/34`；`Early_Turn`（`S-0175`）`1/34`；
  - **前锋相位传导分级**：**`24/34 (70.6%)`** 为 `A_Smooth_Cascade / A-_Deep_Sync`（`3->5->10` 单波有序传导，含 `S-0602, S-0584, S-0599, S-0479`）；**`9/34 (26.5%)`** 精准检出 `B_Fast_Wobble`（载体稳但 `MA10` 下弯途中 `MA3/5` 二次折返 `dip3>=2`，含 `S-0601`）；
  - **第四阶段（`J -> J+20`）动态生长升级率**：`J_Layers=2` 有后续 K 线的 `8` 个样本中 **`7/8 (87.5%)`** 在 20 根内成功把第 3 层带活升级为 `3` 层全发散大趋势；`J_Layers=1` 的 `S-0602` 在 **`J+5` 根内即从 `1` 层成弧升级为 `3` 层全发散（`MFE = 5.70 ATR`）**。
- **01:43 吸纳 [4735153c](conversation://4735153c-4ede-449e-92ba-71d7aade444e) 数学审查并修正落档（作废裸 SMA 退窗伪影与 `-0.05/+0.08` 迟滞魔数）**：
  1. **已作废/替换项**：① 作废直接用裸 `SMA` 斜率判“载体零受损”（因 `S-0602` 的 `SMA20` 正斜率有 `60%` 源自 20 根前低点退窗 `tail_drop`，其无退窗 `EMA20` 实际有 `6/12` 根为负；而 `S-0601` 的 `SMA10` 微负纯属 10 根前高点退窗，其 `EMA10/20/35` 全程 `0/12` 负斜率）；② 作废靠低通滤波器固有群延迟 $\tau_g=(N-1)/2$ 判先后及 `-0.05/+0.08` 迟滞魔数数折返；③ 明确 `S-0602 (sp 3m, ATR=3.86t < 8t)` 与 `S-0600 (5m)` 同行情且不达 `U_Gate2`，仅作几何原型、该周期不可交易。
  2. **同步升级 [`STRATEGY_LEGO_MATRIX.md` §0.3](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_LEGO_MATRIX.md#L29-L48) 与 [`FINDINGS.md` 想法池 #31](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md#L650)**：改用三个零常数去退窗几何量——① **去退窗载体阻尼吸收率 $\eta_{\text{carrier}}$**（基于 `EMA` 或 `curr_push`）；② **零魔数回调路径流畅度 $\text{Smooth}_{\text{pb}} = |C_{t_{\text{trough}}}-C_{t_{\text{peak}}}|/\sum |C_t-C_{t-1}|$**；③ **跨尺度渗透深度 $N^*(t) \in \{3..120\}$**（统一“成弧/发散”与第 4 阶段“$N^*(t)$ 向右递增至 `60/120` 升级大趋势死拿 vs 停滞 + `D6_ContFail` 二次延续失败退出”）。
- **02:22 补充 [`STR-V2-0012/S-0603`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0603.json)（`CZCE.SH701 1d short`，`2026-04-09 ~ 2026-05-22`）与“不锁死 MA 参数 + 半途均线展开力度衰退”原则**：
  - **主次优先级锁定**：当前第一优先级是**把入场动态关系认准**（不锁死特定 MA 周期，统一 Fans 彩虹发散、轨道、成弧/收口承接为“底层背景 MA 去退窗不受回调影响 + 快线回调结束重新同向合流”），以此减少交易次数、手续费和止损；离场属于赚多赚少问题，留待后续再优化。
  - **去掉“空间触碰载体线”假定**：在 `S-0603` 的 `2026-04-21 ~ 05-08` 反弹期，小级别多单不能死拿的原因是 `1d MA35` 下降趋势毫发无损（$C_{\text{1d}} < \text{MA}_{35}^{\text{1d}}$ 且斜率从 `+0.01` 加速到 `+0.09 -> +0.21`）；且小级别衰退**不一定非要涨到大周期载体线附近才发生**，往往在半途（未触碰大载体线）出现“小级别回调后再上涨的**新一波均线展开力度弱于前波（$\max g_{\text{wave 2}} < \max g_{\text{wave 1}}$）**”时即已衰退。已同步记入 `STRATEGY_LEGO_MATRIX.md §0.3` 与 `FINDINGS.md #31`。
- **02:44 补充 [`STR-V2-0012/S-0604`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0604.json)（股票 `SSE.601798 1d short`）与“全周期同构后台状态矩阵 + 动态策略池路由架构”（落档至 [`STRATEGY_LEGO_MATRIX.md` §0.4](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_LEGO_MATRIX.md#L48-L68)）**：
  - **跨尺度零常数同构验证**：同一个零常数三线走廊算子 $\mathcal{T}(f,m,s)$ 在 `35` 个样本上，单 `(10,20,35)` 命中 `21/35 (60.0%)`（背景率仅 `1.82%`，每 `54.8` 根 1 次），四档并集命中 `31/35 (88.6%)`；在 `S-0604` 上，$\mathcal{T}(35,60,120)$ 精准于 `2026-10-15`（`MA35` 走廊掉头）与 `2026-10-27`（`MA60` 恢复发散）确认日线进入第三阶段，随后快档 $\mathcal{T}(10,20,35)$ 于 `2026-11-18 / 11-19` 在第三阶段内部抓出次级回调结束切入点。
  - **后台全周期状态矩阵与动态策略池路由**：后台用同一套算子实时扫描 `15 品种 × 全周期 (1d / 240m / 120m / 60m / 30m / 15m / 10m)` 的 `[形态(Fans/Orbit/S-Corridor), 阶段(Stage 1~4)]`：当大级别（如 `1d`）确认进入 `Stage 3` 后，下级周期是什么形态就调什么策略（如 `10m` 走出平行轨道 `Orbit` 就调轨道出入场策略；`15m` 走出 `S-Trend` 就在 `15m` 或下钻至 `10m` 进行出入场判断）。
- **02:48 补充“走一步看一步（零未来函数的下一根 K 线良性维持临界收盘价提前预判公式）”**（已落档至 [`STRATEGY_LEGO_MATRIX.md` §0.4.3](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_LEGO_MATRIX.md#L64-L75) 与 [`FINDINGS.md` 想法池 #31 刻画 3](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md#L663)）：
  - 在第 $t$ 根收盘时，基于已完成历史数据 $C_{t+1-f}, C_{t+1-s}$ 精确反解 $t+1$ 根维持良性发展的三条临界收盘价：① 保斜率线 $P_{\text{keep}}^{(f)} = C_{t+1-f}$（结合 $\text{MA}_f(t)$）；② 保正加速线 $P_{\text{accel}}^{(f)} = C_t + (C_{t+1-f} - C_{t-f})$；③ 保双线扩口线 $P_{\text{expand}}^{(f,s)} = (s\cdot C_{t+1-f} - f\cdot C_{t+1-s})/(s - f)$。在 `S-0603` 空头第三阶段（`2026-05-14 ~ 06-02`）实测 `14/14` 天 100% 落在前一日预判临界线之内。
- **03:04 `D-71` 总纲文档 + 全周期后台扫描器与策略池路由看板全部落地运行完成（只读扫描，未改实盘配置）**：
  - 已创建完整总纲 [`knowledge/MA_DYNAMIC_RELATIONS_AND_STRATEGY_POOL_GUIDE.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/MA_DYNAMIC_RELATIONS_AND_STRATEGY_POOL_GUIDE.md)，在 [`knowledge/DECISIONS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/DECISIONS.md#L73) 登记 **`D-71`**，并同步至 [`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)。
  - 已建成并运行 [`live_monitor/ma_dynamic_state_scanner.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/ma_dynamic_state_scanner.py)（基于 `data_adapter.bars` + `normalize_completed_bars`，覆盖 `(5,10,20), (10,20,35), (20,35,60), (35,60,120)` 与 `15` 品种 × `9` 周期 `2d~5m`），实跑退出码 `0`，生成 [`live_monitor/state/全周期动态均线状态与策略池路由看板.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/全周期动态均线状态与策略池路由看板.md) 与 [`live_monitor/state/ma_dynamic_state_matrix.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/ma_dynamic_state_matrix.json)：当前 `15×9` 网格共检出 **`22` 处 `Stage 3` 买点 ①/②**（如 `CFFEX.IM` 在 `2d/1d/240m/120m/60m` 五周期空头 `★★S3买②合流`，`SHFE.sn` 在 `1d/240m` 空头 `★★S3买②合流`，`DCE.p / CZCE.OI / SHFE.ni` 在 `1d` 空头 `★S3买①拐头`），并附各品种当前收盘及下一根维持临界价/ATR安全垫。未改动 `live_monitor/config.json` 与 `positions.json`，未提交 git。
- **03:28 补充 `KQ.i@SHFE.ni 3m (2026-11-17 14:54~23:39)` 五阶段演化 + 走一步看一步 `MA10×MA20` 三类减缓传导关系；ZPJ 定调回归看板/看图研究阶段**：
  - 按 ZPJ 指正修订 [`MA_DYNAMIC_RELATIONS_AND_STRATEGY_POOL_GUIDE.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/MA_DYNAMIC_RELATIONS_AND_STRATEGY_POOL_GUIDE.md) 第四节、[`STRATEGY_LEGO_MATRIX.md` §0.3](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_LEGO_MATRIX.md#L29-L48) 与 [`FINDINGS.md` 想法池 #31](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md#L650)（扩展至 `42` 份样本），删除未经验证的“四象限/铁律 1”与“慢缓快冲适合做中继”的错误归类，统一为走一步看一步的三类动态状态：**① 状态 A 快缓慢升**（`22:06~22:21`，一般良性）；**② 状态 B 慢缓快冲 / `MA20` 减缓后再恢复涨势**（老单或可边走边看，但追单一般预示不好、常撞“最后一涨”被套，如 `23:21 -1.04R`，列为待图表标记+采样研究的重点对象）；**③ 状态 C `MA5->10->20` 逐级连锁减缓**（`23:24~23:36` 高危空仓/快退区，等 `MA10` 再次向上找小级别或 `23:39` `MA10` 向下终结）。
  - **阶段切换（ZPJ 2026-11-19）**：暂不再跑新回测、暂不再挂新影子账本；优先回到战略看图复盘与无遮挡（不挡后续行情）研究台可视化看板设计，让人与 AI 能对着行情图上的动态信号标识肉眼共进迭代规则。
- **03:46 零遮挡动态均线状态微轨、顶部走一步看一步 HUD 与左侧 `🌀 动态矩阵` UI 落地完成**：
  - 新增 [`research-ui/static/dynamic-matrix.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/dynamic-matrix.js) 与 [`research-ui/tests/test_dynamic_matrix.cjs`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix.cjs)，并更新 [`index.html`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/index.html)、[`styles.css`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/styles.css)、[`app.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/app.js)、[`model-review.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/model-review.js)、[`server.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/server.py)（新增 `GET /api/dynamic-state/matrix`）及 [`research-ui/CLAUDE.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/CLAUDE.md)。
  - **严格遵循不重启原则**：前端纯刷新（`Cmd+R`）即可立即使用贴底状态微轨、底标胶囊、$t+1$ 短临界刻度、顶部 2 行共进采样栏与本图拐点巡检；`15×9` 后端矩阵接口待下次重启研究台生效。未提交 git。

## 2026-11-19 05:05 吸纳独立审查报告完成 `v3` 模块化修复与前后端 0 差验证闭环
- **针对 [`knowledge/2026-11-19_ma_dynamic_state_review.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/2026-11-19_ma_dynamic_state_review.md) 全部 P0/P1/P2 项新建 `v3`（冻结保留 `v1`/`v2`）**：
  - 核心引擎：[`live_monitor/dynamic_blocks/v3_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v3_engine.py) + 扫描入口 [`live_monitor/ma_dynamic_state_scanner_v3.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/ma_dynamic_state_scanner_v3.py)（原子写入 `ma_dynamic_state_matrix_v3.json`、`全周期动态均线状态与策略池路由看板_v3.md` 及 active 指针），记录于 [`VERSION_LOG.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/VERSION_LOG.md)。
  - 关键修复：`gap_before` 重置 & 前缀因果 ATR；统一 `idx >= s + 15`；拆出 `continuous_active_depth_N_star` 与 `max_broken_carrier_depth` 及 `(60,35,20)` 统一锚点；`curr_push` + `tail_drop_20` + 去退窗 `d2_ema20` + `STATE_C_MA10_REVERSED`；下一根 `P_keep_sma_f / P_keep_ema_f / P_above_sma_f / P_keep_f_strict` 彻底分离；严格下钻路由 + `STAGE3_WITH_STATE_B_WATCH` + `as_of`。
  - 前端与接口：[`research-ui/server.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/server.py) 默认 `version=v3`（缺失返 `404`、对 `v1`/`v2` 传 `refresh=1` 返 `409`）；[`dynamic-matrix.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/dynamic-matrix.js) 实现全量 `v3` 等价计算、双底轨 + 两泳道优先级避让胶囊（保留 `21:39` 与 `22:21` `🚀S3②+🟠B`）、严格单棒槽宽 `t+1` 刻度、`🙈 盲判隐后`、按 bar 暂存笔记 + `outcome="pending"` 独立 `POST STR-V2-0012`（不碰 `editingId`/`STR-V2-0015`），左侧抽屉含 `2d` 共 `9` 周期及 `v1/v2/v3` 切换。
- **专项非回测验证（`test_dynamic_matrix.cjs` + [`test_dynamic_matrix_v3.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix_v3.py)）**：`SHFE.ni 3m` `56` 根前后 `0` 差、`22:21` `close=121000` 验证 `SMA35↑/EMA35↓`、`spacing=6/10` 双保留 `S3`、`spacing=3/6/10` 线宽严小于槽宽、`IM 1d` 与 `DCE.p 1d` 误报清除、静态 `STR-V2-0012` 载荷通过 `schema.validate_structure()`、冻结版本 `404/409` HTTP 测试全过。未运行回测，未改配置或影子账本，未重启 8780，未提交 git。

## 2026-11-19 05:56 修正 `CZCE.OI701 s30m` `2026-11-04 21:00` 逆势 `STATE_ARC_BUILD` 误判与 `MA35` 减速 `STATE_ARC_FAILED_SHIFT` 上移 `20-35-60`（零回测）
- **定位的根因**：
  1. `CZCE.OI701 s30m` `2026-11-04 10:45~22:00` 原处于 `MA20 < MA35 < MA60 < MA120` 空头排列，期间 `MA35` 由 `-7.06` 减速至 `-2.94..-3.46`、导致 `d_ema35` 暂转正（`+1.58`），与 `d60/de60` 分歧后被 `(60,35,20)` 锚点回退到 `anchor=20`（或由 `5-10-20` 减速反弹）错误抢占为 `side=+1 (🟢多)`，叠加原版 `STATE_ARC_BUILD` 未校验 `MA20` 非减速与 `MA35` 顺势支撑，在 `21:00` 输出误导性的 `🟣成弧蓄势（关注10-20-35蓄势）`。
  2. 先前外部修改仅在 `dynamic-matrix.js` 引入 `5%` 容差 (`epsE20/epsS20`) 与未同步的 `STATE_ARC_BUILD`，不仅导致 Py/JS 在 `SHFE.ni 3m 14:54` 出现 `onset` 偏差（`2677 != 2675`），也使 `23:21`（`d2e20 = -2.3 / +113.8 = -2.02%`）被 `5%` 阈值误降级为 `STATE_A_FAST_SLOW_UP`。
- **实际改动**（[`v3_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v3_engine.py)、[`dynamic-matrix.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/dynamic-matrix.js)、[`ma_cascade_states.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/ma_cascade_states.py)、[`test_dynamic_matrix_v3.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix_v3.py)、[`VERSION_LOG.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/VERSION_LOG.md) 与刷新后的 `v3` 快照）：
  1. **高阶栈方向保护与 `5-10-20` 防抢占**：`compute_macro_and_depths_v3` / `computeMacroSideV3` 在 `MA20 < MA35 < MA60` 且 `d35 < 0`（`d60 <= 0` 或 `MA60 < MA120` 且 `d35 < -|d60|`）及其多头镜像下锁定原宏观方向；`evaluate_triad_at_v3` / `evalTriadAtV3` 在同结构逆势且 `MA20`（`SMA20` 与 `EMA20`）减速时判 `5-10-20` 为 `CARRIER_WAVERING`。
  2. **新增 `STATE_ARC_FAILED_SHIFT`（`⚠️35缓·转35-60`，`pillPriority=2`）并收紧 `STATE_ARC_BUILD`**：当 `MA20/35/60` 同侧站稳而逆势 `10×20` 上穿反弹（`side*g10_20<0` 且 `MA20` 逆势减速）遇 `MA35` 减速时，标为 `STATE_ARC_FAILED_SHIFT`，并将活跃三线与 `next_bar_projection` 上移至 `20-35-60`，摘要提示转观察 `35-60` 是否成弧或等 `MA35` 再向趋势加速后回看 `20-35`；同时 `STATE_ARC_BUILD` 收紧为需 `MA20` 非减速（`!ma20_decel_now` 且 `side*d2e20 >= 0`）及 `MA35` 顺势支撑/弯曲加速（`ma35_support_arc`）。
  3. **消除外部 `5%` 漂移恢复前后端 `0` 差**：双方统一回退至零阈值 `eps_e20 = eps_s20 = 0.0`。
- **验证结果（全部实测通过）**：
  - `node research-ui/tests/test_dynamic_matrix.cjs`：`ALL PASSED`。
  - `.venv/bin/python -m unittest -v research-ui/tests/test_dynamic_matrix_v3.py`：`8/8 OK`（保留 `SHFE.ni 3m` `56` 根 `0` 差与 `21:39/22:21/23:21/23:27~23:36/23:39` 检查点；新增 `test_czce_oi701_s30m_20261104_ma35_decel_arc_failed_shift` 验证 `10:45~21:00` 全程 `side=-1` 且无 `STATE_ARC_BUILD`、`21:00` 判 `STATE_ARC_FAILED_SHIFT` / `20-35-60` / `⚠️35缓·转35-60`、`2026-11-05 09:30~10:00` 恢复 `20-35-60 Stage3_Buy2_ReCrossResume` 且全线 Py/JS `0` 差）。
  - 全量 `research-ui/tests/*.cjs` 共 `34` 个脚本全部 `PASS`；`.venv/bin/python live_monitor/ma_dynamic_state_scanner_v3.py` 退出码 `0`（`Stage3=28 (S3+B=8) | StateB=13 | StateC_Decel=17 | StateC_MA10Rev=18`）；未运行回测，未改 `config.json`/`positions.json`/`AGENTS.md`，未重启 `8780`，未提交 git。

## 2026-11-19 06:40 修正 `KQ.i@GFEX.lc 240m` 初波 `S1 拉开` 识别滞后与退窗伪影掩盖 `S3 重启`（零回测）
- **定位的根因**：
  1. **`2025-10-16 08:00 ~ 2025-10-21 08:00`（`[1078]~[1084]`）未认出 `Stage1_ImpulseExpand`**：① 载体预热要求连续 5 根全同向（`carrier_unbroken_5`），导致刚拐头扩口的 `10-16 08:00 ~ 10-20 08:00` 全部退成 `Chop_NoCarrier`（且 `10-16 08:00` `EMA5 > EMA20` 已金叉但 `SMA5` 滞后 1 根）；② `10-20 12:00` 因 3 根前大阳线退窗使 `SMA3` 微跌 `-52.7`（`EMA3` 为 `+84.1`），错降为 `Stage4_CruiseOrbit`；③ `10-21 08:00` 与 `12:00` 在快线减速/回调时触发了缺少快线相对加速校验的 `STATE_B_SLOW_THEN_FAST` `b1` 分支，盖掉 `Stage1` / `Stage2`。
  2. **`2025-10-22 12:00`（`[1087]`）显示 `S1` 而非 `S3` (`Stage3_Buy2_ReCrossResume`)**：`10-21 12:00` 已完成 `(5,10,20)` 回调且 `EMA5-EMA10` 已在 `10-22 08:00/12:00` 重新扩口（`+2.5 / +69.5`），但 `SMA10` 退掉 10 根前启动前低点而 `SMA5` 退掉 5 根前高点导致虚高 `d10 (+407.7) > d5 (+220.2)`，`gap_fm_now > gap_fm_prev` 被退窗假象压成负值，落入 `S1`。
- **实际改动**（[`v3_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v3_engine.py)、[`dynamic-matrix.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/dynamic-matrix.js)、[`test_dynamic_matrix_v3.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix_v3.py)、[`VERSION_LOG.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/VERSION_LOG.md) 与刷新后快照）：
  1. 在 [`evaluate_triad_at_v3`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v3_engine.py#L166) / `evalTriadAtV3` 允许启动首根 `EMA` 先破+斜率有序展开，并在非 `counter_stack_intact` 前提下允许首波扩口直接认出 `Stage1_ImpulseExpand`；用 `dema_3 > 0` 吸收 `SMA3` 单根退窗；用实跌 3 根回踩后的 `dema_f - dema_m > 0 & d3 - d5 > 0 & df > df_prev` 作为 `fm_reexpanding` 豁免 `SMA10` 退窗掩盖的 `Stage3_Buy2_ReCrossResume`。
  2. 收紧 `evaluate_ma10_ma20_cascade_v3` / `evalCascadeV3` 中 `b1` 分支（要求 `d5 > 0` 及相对加速 `d3 > d5 or d5 > d10`），消除 `10-21 08:00/12:00` 误标 `STATE_B`；[`plainSummary`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/dynamic-matrix.js#L1050) 补充 `Stage1_ImpulseExpand + STATE_ARC_BUILD` 联合文案。
- **验证结果（全部实测通过）**：
  - `node research-ui/tests/test_dynamic_matrix.cjs`：`ALL PASSED`。
  - `.venv/bin/python -m unittest -v research-ui/tests/test_dynamic_matrix_v3.py`：**`9/9 OK`**（新增 [`test_gfex_lc_240m_20251016_s1_and_20251022_s3`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix_v3.py#L381) 核验 `2025-10-16 08:00 ~ 2025-10-21 08:00` 连续 `7` 根均判 `Stage1_ImpulseExpand`、`10-21 12:00` 判 `Stage2_CorridorPullback`、`10-22 12:00` 判 `5-10-20 Stage3_Buy2_ReCrossResume` (`🚀S3②`) 且全序列 Py/JS `0` 差；同步保留 `CZCE.OI701 s30m` 与 `SHFE.ni 3m` 检查点）。未运行回测，未改 `config.json`/`positions.json`/`AGENTS.md`，未重启 `8780`，未提交 git。

## 2026-11-19 07:28 落地多三线共振重叠并集高亮（含 `35-60-120`）+ 宽距走廊/空中接力与去退窗容差（零回测）
- **依据样本与讨论结论**：[`STR-V2-0012/S-0606`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0606.json)（`KQ.i@SHFE.sn s120m`, `2026-11-16 ~ 11-18`）、[`STR-V2-0012/S-0605`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0605.json)（`KQ.i@SHFE.ru s30m`）及 `KQ.i@CZCE.SA 1d`（`2026-09-18 ~ 10-15`）。
- **实际改动**（[`v3_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v3_engine.py)、[`dynamic-matrix.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/dynamic-matrix.js)、[`test_dynamic_matrix_v3.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix_v3.py)、[`VERSION_LOG.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/VERSION_LOG.md) 与刷新后 `v3` 快照）：
  1. **多三线共振重叠并集高亮与提权（含 `35-60-120`）**：在 `TRIADS = ((5,10,20),(10,20,35),(20,35,60),(35,60,120))` 中收集与活跃方向 `act_side` 同向且同属活跃阶段组（如 `S1+S1`、`S2+S2`、`S3+S3` 或跨档 `S3+S1`/`S1+S2` 接力；`STATE_ARC_FAILED_SHIFT`/`STATE_ARC_BUILD` 锁定单档例外）的所有三线组，输出 `overlap_triads`、`overlap_count`、`highlight_periods` 与 `highlight_triad`（保留 `active_triad`/`triad` 3 元素向后兼容）；前端 [`underlaySegments`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/dynamic-matrix.js#L1012) 同时点亮全部共振均线，[`renderBanner`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/dynamic-matrix.js#L1077)/[`plainSummary`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/dynamic-matrix.js#L1048) 展示完整共振并集（如 `6线共振 5-10-20-35-60-120`）与 `fullBadge`，底部胶囊维持紧凑宽度（含 `🟢S1·N重`）避免 `spacing=6` 避让冲突。
  2. **去退窗载体防误杀 (`_carrier_ok_at` / `carrierOkAt`)**：当 `EMA_s` 顺势（`side*dema_s>0`）且 `m-s` 走廊在趋势同侧扩张（`(gms_k>0 or gms_now>0) and gms_k>=gms_prev`）时，豁免 `cand_side*ds_k > -0.35*abs(des_k)` 的微幅裸 `SMA_s` 退窗甩尾（消除 `S-0606` `11-17 11:15` 与 `SA 1d` `09-24` `CARRIER_WAVERING` 误杀）。
  3. **宽距走廊 / 空中接力 `Stage3_Buy2_ReCrossResume`**：在 `had_ma5_pb_3` 后若 `m-s` 正在扩口（`ms_relay_expanding`）且 `MA3-5` 与 `MA_f` 同向重加速，直接识别空中接力 `Stage3_Buy2_ReCrossResume`（收紧 `Stage3_Buy1_CorridorTurn` 须向 `MA_m` 收敛）；对 `(10,20)/(20,35)/(35,60)` 量化 `wide_corridor`（`width_atr >= 0.5` 或 `width_atr >= 0.25 且 expanding 且 d_gap_atr >= 0.04`）并在顶部 HUD 标示。
- **验证结果（全部实测通过）**：
  - `.venv/bin/python -m unittest -v research-ui/tests/test_dynamic_matrix_v3.py`：**`10/10 OK`**（`6.440s`；新增 [`test_s0606_sn_s120m_and_sa_1d_multi_triad_overlap_and_wide_corridor`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix_v3.py#L425) 验证 `S-0606 sn s120m` 与 `KQ.i@CZCE.SA 1d` 全线 Py/JS `0` 差、`11-17 11:15` `5-10-20 Stage2_CorridorPullback`、`11-17 21:00`/`11-18 09:00` 判 `5-10-20-35-60-120` `Stage3_Buy2_ReCrossResume`、`SA 1d 2026-09-24~10-13` `8` 日 `10-20` 宽距走廊 `>=0.70ATR` 及 `10-12~10-15` `5-10-20-35-60-120` 多组共振）。
  - 全量 `research-ui/tests/*.cjs` 共 `34` 个脚本（含 `test_dynamic_matrix.cjs`）：全部退出码 `0`（`PASS`）。
  - `.venv/bin/python live_monitor/ma_dynamic_state_scanner_v3.py`：退出码 `0`（`Stage3=24 (S3+B=5) | StateB=9 | StateC_Decel=17 | StateC_MA10Rev=23`）。
  - `git diff --check` 退出码 `0`，`AGENTS.md` 行数为 `60`；未运行回测，未改 `config.json`/`positions.json`/`shadow_*`，未重启 `8780`，未提交 git。

## 2026-11-19 08:57 落盘动态状态引擎 `v4`：零魔法数字、平行轨道、`10-20`/`20-35` 独立双线与通用 $\mathcal{D}(f,m)$ 二段背离（零回测）
- **核心决定与改动文件**（保留 `v1`/`v2`/`v3` 快照及引擎代码只读冻结，`server.py` 对 `v1~v3` 的 `?refresh=1` 返回 `409`）：
  - [`live_monitor/dynamic_blocks/v4_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v4_engine.py)、[`live_monitor/ma_dynamic_state_scanner_v4.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/ma_dynamic_state_scanner_v4.py) 与 [`research-ui/static/dynamic-matrix.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/dynamic-matrix.js)（前端默认 `v4`，Py/JS 逐棒 `0` 差）；[`research-ui/server.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/server.py) 默认返回 `v4`；[`research-ui/static/styles.css`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/styles.css) 补 `.dyn-cell.orb` / `.dyn-cell.w2d`；测试集 [`research-ui/tests/test_dynamic_matrix.cjs`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix.cjs)、[`research-ui/tests/test_dynamic_matrix_v3.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix_v3.py)（L49 显式传 `{ version: 'v3' }`）、新建 [`research-ui/tests/test_dynamic_matrix_v4.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix_v4.py)。
  1. **消除硬编码魔法数字**：`evalTriadAtV4` / `evaluate_triad_at_v4` 用 `idx >= s + f` & `seg_lens >= s` 替换 `s + 15`；用连续载体长度 `carrier_run >= tau_f`（或 `fan_established`；`counter_stack_intact` 需连续 2 根同向逆向 `d35` + 收盘在 `MA60` 逆侧，门限升至 `tau_m`）替换 `idx-4..idx`；用 `pb_span = min(f, seg-1)`、`corr_span = min(m, seg-1)`、同交叉区 `wave_scan <= s` 内 `curr_df / prev_df_peak` 替换固定 `5 / 12 / (3, 18)`。
  2. **平行轨道与独立展示**：新增 `eval_orbit_rail_v4` / `evalOrbitRailV4`（`min(d1,d2)/max >= 0.45`、间距 `>= 0.30 ATR`、`range/mean <= 0.32`、全轨收盘站稳慢轨同侧），拆分 `Stage4_ParallelOrbit`（`🟦轨道`）与 `Stage4_CruiseOrbit`（`🔹过渡`）；`composeRowDisplayV4` 与 `plainSummary` 不再把 `Stage4` 落入 `NEUTRAL`（`"均线纠缠"`），矩阵抽屉新增 `🟦 平行轨道` 与 `🟠 二段背离` 筛选键。
  3. **独立宽距双线与反向约束**：仅在 `(10-20-35)` / `(20-35-60)` 失活时分别开放 `(10,20)` / `(20,35)`（禁用 `MA50`、`5-10`、`35-60`），`pk_gap >= 0.75 ATR & gap >= 0.25 ATR`，且当 `EMA_m` 已反向且收盘破慢轨 `> 1.5 ATR` 时失效退出；`search_pool` 方向锁仅阻止逆势 `35-60-120` 篡夺，不误杀新生反向 `5-10-20`（保留 `STATE_ARC_BUILD` 成弧）；顶栏标记 `opposing_macro_ma = 120`。
  4. **三层二段背离 $\mathcal{D}(f,m)$ 与紧旗“以横代调”解耦**：`5-10`（降级 `5-10-20` 假 `S3` 并发 `🔄5×10移交`）、`10-20`（`🟠10×20背离`，否决下级 `S3` 与 `STATE_A`）、`20-35`（`🛑20×35衰`）；`fast_weakening_for_c` 与紧旗 `had_tight_flag` 豁免高悬在 `MA5` 前方的横盘收敛，解除 `STATE_C_CASCADE_DECEL` 误报。
- **验证与实测对比结果**：
  - 全量 `research-ui/tests/*.cjs` 共 `34` 个文件全部退出码 `0`（含 `test_dynamic_matrix.cjs` `ALL PASSED`）；`.venv/bin/python -m unittest -v research-ui/tests/test_dynamic_matrix_v3.py research-ui/tests/test_dynamic_matrix_v4.py`：**`17/17 OK`**（`24.217s`，Py/JS 在 `8` 组实盘合约/周期逐 bar `0` 差、`v1~v3` `409` 只读、`v4` 缺快照 `404`、实盘因果截断与 `C' = K - C` 全字段镜像对称）。
  - 冻结快照 SHA256 扫描前后完全一致（`v1=37c3bc42...`、`v2=69ed1f04...`、`v3=18c44ac3...`）；全市场 `15×9`（`135` 格均 `OK`）对比：`v3` `Stage3=24, Stage1=30, CruiseOrbit=10, StateC_Decel=17` → `v4` `Stage3=37 (S3+B=7), ParallelOrbit=6, CruiseOrbit=4, StandalonePairs=12, Wave2Decay=30 (10×20=16, 20×35=14; Handover5×10=8), StateC_Decel=11`。
  - 个案实测：`KQ.i@GFEX.lc 60m` (`2025-10-16~10-22`, `25` 根) `v3` `2025-10-16 13:00` `Chop_NoCarrier` → `v4` `LONG 5-10-20 Stage1_ImpulseExpand`；`DCE.p2701 1d` (`11-02~11-18`) `2026-11-10~11-11` (`S-0577`) 认出 `SHORT Stage4_ParallelOrbit`；`CZCE.OI701 s60m` `11-04 09:00` `5-10-20` 压制假 `S3`，`11-04 11:15/14:15/21:00` 激活独立 `10-20`；`CZCE.OI701 s120m` `04-14 21:00~04-16 21:00` 全段 `SHORT + WAVE2_DECAY_10_20`、`04-24~04-28` 无 `STATE_C_CASCADE_DECEL` 且 `04-27 11:15` 独立 `20-35 Stage3`、`05-12~05-14 11:15` 全段 `WAVE2_DECAY_20_35`；`KQ.i@SHFE.ru s60m` `11-11 09:00` `LONG 10-20-35 Stage1` 且 `11-13 14:15~11-16 21:00` 全段 `WAVE2_DECAY_10_20`。
  - **下一步**：`8780` 研究台未重启（遵循不重启/不提交 git 约束），待 ZPJ 在空闲时重启 `8780` 或刷新浏览器页面并核看 `v4` 主图轨道底标、独立双线与二段背离警示效果。

## 2026-11-19 09:50 收紧 `v4` 平行轨道至 `20-35 / 35-50 / 50-60`（重叠提权 + 方案 A 轨道主显锁定，零回测）
- **定位 `CZCE.OI701 1d 2026-05-28` 误报根因**：该日短中均线呈箱体倒排 `MA5=9677.80 < MA10=9683.40 < MA20=9735.05`，且 `MA35=9639.43` 与 `MA60=9622.65` 间距仅 `16.78` 点（`0.131 ATR`）；旧版 `v4` 从 `35-60-120` 旁路落入 `(60,120)` 轨对，导致短中期明显无序震荡时被 `60-120` 单 pair 误报为 `Stage4_ParallelOrbit`。
- **ZPJ 锁定范围与实际改动**（[`v4_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/v4_engine.py)、[`ma_dynamic_state_scanner_v4.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/ma_dynamic_state_scanner_v4.py)、[`dynamic-matrix.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/dynamic-matrix.js)、[`test_dynamic_matrix.cjs`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix.cjs)、[`test_dynamic_matrix_v3.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix_v3.py)、[`test_dynamic_matrix_v4.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_dynamic_matrix_v4.py)、[`VERSION_LOG.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/dynamic_blocks/VERSION_LOG.md)、[`research-ui/CLAUDE.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/CLAUDE.md)）：
  1. **严限平行轨道组 `ORBIT_PAIRS = ((20, 35), (35, 50), (50, 60))`**：从 `evaluate_triad_at_v4` / `evaluate_standalone_pair_at_v4` / `evalTriadAtV4` / `evalStandalonePairV4` 中移除 `Stage4_ParallelOrbit`，`5-10-20`、`10-20`、`35-60-120` 不再发平行轨道；改为独立因果轨道跟踪器 `_update_orbit_trackers_v4` / `updateOrbitTrackersV4`（强迫上游 `MA10..p2` 严格顺排、`EMA_p2` 与 `20..p2` 同向推进、收盘守在 `MA35` 顺势侧且不破 `MA20 - 0.35 ATR`，最小轨距按 `(p2-p1)/p2` 比例缩放）。
  2. **多轨重叠并集高亮与提权**：当 `20-35`、`35-50`、`50-60` 同向叠加时输出 `orbit_pairs`、`overlap_count`（`1/2/3`）及并集 `highlight_periods`（`[20,35,50]` / `[20,35,50,60]`），胶囊展示 `🟦轨·2重` / `🟦轨·3重`（全周期矩阵路由 `ACTIVE_ORBIT_BOOST`）。
  3. **方案 A（轨道主显锁定 + 合并顺轨 `S3`）**：有效轨道激活时主键定格 `Stage4_ParallelOrbit`（不被上方小波 `5-10` 切碎），同向触发 `S3` 时合并为 `🟦轨+🚀S3` / `🟦轨2+🚀S3` / `🟦轨3+🚀S3`；`WAVE2_DECAY_20_35` / `10_20` / `STATE_C_*` 危险离场警告继续最高优置顶（保留 `KQ.i@SHFE.ni 3m` `2026-11-19 11:18~11:27` `WAVE2_DECAY_10_20`）。
- **1 反例 + 9 正例 + `15×9` 矩阵实测（总正例 `274/278 = 98.6%`）**：
  - **反例归零**：`CZCE.OI701 1d 2026-05-06 ~ 06-10`（含 `05-28`）：`0 / 25 (0.0%)` 命中平行轨道。
  - **9 段正例**：`STR-V2-0012/S-0577` (`DCE.p2701 1d`) `12/12 (100.0%, ov>=2:11)`、`CZCE.SH701 2d` `25/25 (100.0%, ov>=2:12)`、`DCE.p2701 15m` `53/55 (96.4%, ov>=2:43)`、`KQ.i@DCE.jm 15m` `34/34 (100.0%, ov>=2:25)`、`KQ.i@DCE.p 15m` `38/38 (100.0%, ov>=2:30)`、`KQ.i@GFEX.lc 1d (2026)` `26/28 (92.9%, ov>=2:16)`、`KQ.i@GFEX.lc 1d (2025)` `26/26 (100.0%, ov>=2:15)`、`KQ.i@GFEX.lc 2d` `13/13 (100.0%, ov>=2:13)`、`KQ.i@GFEX.lc 60m` `47/47 (100.0%, ov>=2:42)`，且 `9/9` 均达 `20-35-50-60` 三重叠加。
  - **`15×9` 全市场快照（`135` 有效格）**：`Orbit=44`（其中 `ov>=2: 26`, `ov3: 13`, `S3+Orbit: 19`）、`Stage3=39 (S3+B=6)`、`Wave2Decay=30`、`StateB=9`、`StateC_Decel=13`、`StateC_MA10Rev=23`；冻结快照 `v1/v2/v3` SHA256 与扫描前完全一致。
  - **测试与约束核验**：`test_dynamic_matrix_v3.py` 固定显式 `v3` 后，`.venv/bin/python -m unittest -v` 全过；全量 `research-ui/tests/*.cjs` 全过；未运行回测，未改 `config.json`/`positions.json`/影子账本/`app.js`，未重启 `8780`，未提交 git。
