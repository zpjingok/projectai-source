# NOW — 项目作战面板（2026-12-02 精简重构版 · 上限 60 行）

> **历史全文归档（零丢失）**：`2026-12-02` 之前的完整流水账（576 行 / 280 KB）已原样封存至 [`shotcut/archive/NOW_archive_20261202.md`](shotcut/archive/NOW_archive_20261202.md)。
> **维护铁律**：本文件保持 **≤ 60 行 / ≤ 6 KB**（防截断）；新进展只更新当前状态，详细报告一律落盘至 `shotcut/conversations/` 或对应 Run `report.md`。

---

## 1. 当前研发范式（2026-12-02 ZPJ 拍板切换 · 详细审计见 [`重构方案`](shotcut/conversations/2026-12-02_research_methodology_reset_and_backlog.md)）
- **半页白盒单文件**：停止状态机叠罗汉；任何新策略入场规则**≤ 5 条大白话连续几何条件**，严禁用 `OR` 把好策略与无 S 弯补频器混账。
- **固定 40 题考卷试纸**：先过 [`exam_20pos_20neg_v1.json`](quant_lib/diagnostics/exam_20pos_20neg_v1.json)（20 教科书正例 + 20 典型硬反例，15 标准品种无金银；工作台队列名 `exam_20pos_20neg_v1`）。
- **先推 15 图看盘，过关再回测**：写完白盒后先从近期行情推 **15 张真图到工作台队列**给 ZPJ 肉眼抽检（超 3 张不服原地重写，一秒回测不跑）；肉眼过关后再跑 1 轮回测，**硬查「真止损率 + 剔除 Top5% 超级大单后的净收益 + 单品种单周期 K=1」**，定型后用 `Val_Pre2025`（2016–2024）一次性闭卷裁决。
- **冻结新建状态机**：原有 72 个状态机 `.py` 已去重归入 ZPJ **11 大核心概念**（鱼尾 / 圆弧 / 双轨 / 细轨 / 衰竭 / 呼吸囊 / S弯 / 好坏K / 盘整压缩 / 偏离度 / **反转形态：Turtle Soup & 均线勺子**），只认唯一主推底座，见 [`CANONICAL_10_CATALOG.md`](quant_lib/regimes/CANONICAL_10_CATALOG.md)；`cand_ma_spoon_v1_1` 已从预备役移入 `_archive/` 下线，仅作状态机挂载调用。

---

## 2. 现役与预备役实况（`Val_Look=0, MT4_Look=0` 新轨 · 零改正式影子 `#1~#26`）
- **正式影子 `#1~#26`**（[`STRATEGY_ROSTER.md`](knowledge/STRATEGY_ROSTER.md)）：继续独立前向累计（前向总计 `2,841` 笔 `+355.75R`，`Run 276`）。
- **预备役重点观察轨**（`START_DATE=2026-12-02`，15 标准品种去金银）：
  - [`cand_highwr_evo3_ds4_3m_1d`](live_monitor/incubator/strategies/cand_highwr_evo3_ds4_3m_1d.py)（纯 S 弯主力 × `+0.65R` 净赚锁利）：近窗 `732t` 扣 2t 胜率 **`59.6%` (`+241.06R`)**，挡掉了抽检 9 笔坏单中的 8 笔；
  - [`cand_highwr_routed_v2_x0_3m_1d`](live_monitor/incubator/strategies/cand_highwr_routed_v2_x0_3m_1d.py)（三路混编 × 阶梯追踪）：近窗 `1,435t` 胜率 `33.2% (+290.15R)`，已查实补频器漏接箱体、止损回溯过远、`120/168` 守卫死绑 `300` 等漏洞（见 [`12+3 笔解剖`](shotcut/conversations/2026-12-02_highwr_routed_v2_12signals_autopsy_and_reflection.md)）；
  - [`cand_orbit2035_lead_reentry_x0_60m_1d`](live_monitor/incubator/strategies/cand_orbit2035_lead_reentry_x0_60m_1d.py)（零魔数波段 `60m..1d` 轨道领航，严格禁用 `<=30m`）。
- **已锁关键实证底线（禁重复踩坑）**：`X0` 早段 `<2.0R` 推保本/MA5 减损全线证伪（`Run 278`）；`15m` 休市跳空穿损为全市场负期望带；`CAS3_Excl_Swing_X0` 波段独立轨已归档留案等新数据（`Run 275`）；工作台已支持预备役多选记忆、临时画框/均线高亮与 2,000 棒快载。

---

## 3. 暂缓待办与日常收件池
- **`BACKLOG-20261202-01`（ZPJ 2026-12-02 指定“先记录，过几天再做”）**：两步对照实验——① 固定离场，验证「修好 `EVO3` S 弯真实回调谷底止损 + 砍掉无 S 弯乱入与 4 项代码漏孔」对试错单和胜率的提纯；② 固定提纯后的 S 弯入场，对照「后期成轨后提档 **`MA20 下穿 MA35`** 离场」相对现役阶梯离场的净收益与胜率提升（标杆：原油 `3m 12-01 11:18 -> 12-02 00:15`，1 单 `+15.14R` vs 6 单碎打 `+8.51R`）。
- **日常收件池**：[`triage_samples_pool.json`](quant_lib/diagnostics/triage_samples_pool.json)（共 `65` 条，含 `TRG-0050~0065`）；**待 ZPJ 拍板下一步**：选定首个专攻周期段（`30m~120m` 波段 或 `5m~10m` 日内），从零写第 1 条半页白盒策略，过 40 题考卷后推 15 图看盘。
