# NOW — 项目现在的状态

> 一页纸，只放"现在"。开工先读，收工精简更新对应条目；长篇细节写进各 Run 的 `report.md` 或 `knowledge/`。
> 历史完整归档：[2026-11-16~11-21 归档](knowledge/archive/NOW_full_until_2026-11-21.md) · [2026-11-15 及以前归档](knowledge/archive/NOW_full_until_2026-11-15.md)

## 现役与影子（冻结；动它要 ZPJ 点头）
- **实盘前向**：Run 48 `run.py`（`79a4c708786d`）+ `live_monitor/config.json`（`telegram_alert_strategies` 覆盖 `11` 个独立/组合策略，含盘中采集器看门狗与 `启动研究台.command` 一键启动）。5 个周期对（240→60、120→60、120→30、60→15、120→10），剔逆大河，小周期止损 ≥14 tick，离场 `X-0`，`K=1`（`11-09` 起攒 `100` 笔平仓评估）。详情见 [`e08_backtest/runs/MAINLINE_INDEX.md`](e08_backtest/runs/MAINLINE_INDEX.md)。
- **影子账本**（`live_monitor/shadow_*.py`，不下单）：主组合 = `Run 48 + P-G120 + P-H05 × 严格因果 X-CH3 × 同时未保本 <= 7`（D-56），对照 = 同三策略 `× X-0 × 封顶 7`；独立席位共 **26 席**（#1~#26，最近新增 `#23/#24 WTA_ZC3T` 自 `11-18` 起各满 50 笔裁判、`#25/#26 ZC510_Wait3R` 自 `11-20` 起各满 50 笔配对裁判，限国内禁 MT4）。看板：`live_monitor/state/影子策略与组合账本看板.md`、`live_monitor/state/独立策略年化与回撤总榜.md`。
- **真相源**：策略/版本/冻结日/役别总账 [`knowledge/STRATEGY_ROSTER.md`](knowledge/STRATEGY_ROSTER.md)；全量实验流水账 [`e08_backtest/runs/RUN_REGISTRY.md`](e08_backtest/runs/RUN_REGISTRY.md)；积木矩阵 [`knowledge/STRATEGY_LEGO_MATRIX.md`](knowledge/STRATEGY_LEGO_MATRIX.md)；大白话防忘速查 [`knowledge/STRATEGY_PLAIN_GUIDE.md`](knowledge/STRATEGY_PLAIN_GUIDE.md)。

## 当前研究主线（2026-11-21）
- **工程与治理清理已完成（2026-11-21）**：
  - 修订 [`AGENTS.md`](AGENTS.md)：取消 Claude 复验分工，改为 Antigravity 单一负责；独立复验不占 Run 号不建目录（`.tmp/` 跑完即删，原报告与登记表记一行结论）；新 Run 一律短命名。
  - `e08_backtest/runs/`：46 个零引用历史 `_claude` 目录已归入 `e08_backtest/runs/_claude_archive/`（保留 3 个被现役影子链式引用的参数/成本表目录原位不动），删除重复的 `STRATEGY_MAP.md`，正经主跑实验全部原位保留。
- **纯 `2MA` 独立迭代线已中止封存（`Run 159 ~ Run 164`）**：`Run 163 (F2_v5)` 第 5 轮盲审降至 `8/18 (44.4%)`、`Run 164 (F2_v6)` 召回压至 `17.68%` 且第 6 轮 `20` 卡仅 `#19` 为 `good`，ZPJ 明确否决并暂停该局部修补路线（详见 [`Run 164/CLOSURE_NEGATIVE_VERDICT.md`](e08_backtest/runs/2026-11-21_164_两档纯2MA耦合链F2v6精剖S0388_S0584与第5轮复盘及第6轮看图队列_antigravity_explore/CLOSURE_NEGATIVE_VERDICT.md) 与 [`knowledge/FINDINGS.md`](knowledge/FINDINGS.md) `F-105/F-106`）。
- **日常工作模式（`D-72 / D-73`）**：暂停全量回测与新挂正式影子，按“正式影子（`#1~#26`）+ 预备役日常监控观察轨 + 盘中漏单”三桶定期递归进化（见 [`knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md`](knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md)）。
- **待 ZPJ 拍板历史项**（详见归档版）：`Run 146` 是否加“滚动成本最低 6 品种”并列影子；`Run 122 (D-61)` `E2_V2_Main` / `Run 121` 日内修反色 K 版是否进独立影子；`Run 158` 是否冻结 `ZC510_All + NonCR + BigA2`。

## 研究台 UI 近期状态（2026-11-20 ~ 11-21）
- **收藏夹与信号预览优化**：支持样本/信号持久收藏、按最近变化倒序、逐条勾选/全选/复制编号；点击信号类收藏仅在当前行情图轻量叠加冻结切片（`state.on=false`，不切换复盘模式/右栏，约 `0.02s`）。
- **动态状态与虚拟持仓口径**：“显示动态状态 🌀”默认关闭；虚拟持仓总览与详情按主离场账本扣 2 跳（主模型原账本净收益）。
- **待重启**：上述后端改动已完成针对性回归，**正式 `8780` 后端需重启**加载生效（细节见 `strategy-research-v2/handoff.md` 与 `research-ui/CLAUDE.md`）。

## 规矩速查
- **2026-11-17 宪法修订**：以账户长期净盈利为目标，取消统一 `z>=2` 否决线；资金候选默认 ≥30 笔平仓并报扣 2 tick 结果，限额由 ZPJ 确认，不倒推改判旧实验（详见 [`AGENTS.md`](AGENTS.md)）。
- **验证铁律**：**D-59**（看图阶段不跑回测）、**D-60**（S 决定进不进场，背景决定开几层仓）、**D-61**（设计段可迭代，冻结后独立验证；严禁前视、篡改与重复看检验集调参）。
- **看图页面**：一律放 `review_pages/`，不为它单开 Run。
- **动态状态参考库**：`live_monitor/dynamic_blocks/` 与 `ma_dynamic_state_scanner_v4.py` 暂保持原位不动，后续策略与公式成熟后再提炼入公共库。
