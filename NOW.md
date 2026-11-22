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
- **纯 `2MA` 独立迭代线已中止封存（`Run 159 ~ Run 164`）**：`Run 159 ~ 164` 脱离外围慢线背景靠孤立纯 `2MA` 修补在第 5/6 轮盲审泛化失效，ZPJ 已拍板暂停封存（详见 [`Run 164/CLOSURE_NEGATIVE_VERDICT.md`](e08_backtest/runs/2026-11-21_164_两档纯2MA耦合链F2v6精剖S0388_S0584与第5轮复盘及第6轮看图队列_antigravity_explore/CLOSURE_NEGATIVE_VERDICT.md)）。
- **`MA(5, 10, 20, 35)` 老鸭头洁净消融（`Run 173`）+ 5 条预备役上线 + 真正零魔数纯认形探索（`Run 174`，`D-59` 零盈亏）**：
  - **`Run 173`（[`report.md`](e08_backtest/runs/2026-11-22_173_duckhead_f3_f4_ablation_ag_explore/report.md)、`F-115`）& 预备役上线**：5 条独立老鸭头入场轨已挂入 `live_monitor/incubator/strategies/`（含已修复外盘 `safe_tick` Bug 的 [`_duckhead_core.py`](live_monitor/incubator/strategies/_duckhead_core.py)，共 7 轨、`4,260` 信号至 [`signals_index.json`](live_monitor/state/incubator/signals_index.json)）：`cand_duckhead_f3_v4_10_20_35`（`F3_Clean`）、`cand_duckhead_f4_trend_10_20_35`（`F4v2_Clean`）、`cand_duckhead_f4_shl_10_20_35`（`F4v2_Shl`）、`cand_duckhead_e1_consensus_10_20_35`（`E1` 强确认）、`cand_duckhead_f3_5_10_20_macro`（限 `240m/1d/2d`）。
  - **`Run 174`（真正零魔数中线存活态纯认形，[`report.md`](e08_backtest/runs/2026-11-22_174_duckhead_zero_magic_r1_ag_explore/report.md)、`F-116`）**：[`duckhead_zero_magic.py`](e08_backtest/runs/2026-11-22_174_duckhead_zero_magic_r1_ag_explore/duckhead_zero_magic.py) 彻底删去全部根数上限/时长比例/ATR 阈值（AST 仅含 `{0.0, 1.0}`，镜像 `4,282` 信号 `0` 差），仅靠中线存活律 `all(vM_s2>=0)` 判生死：`M1_ZeroMagic_MidlineLife` 在 `20` 正样中 `13/20 ±2`（收复外盘 `S-0652 [0]` & `S-0650 [-1]`、`S-0086 [0]`）、`72` 历史卡 `not_good` **`0/37 (J==0)`**；已导出 20 卡盲审队列 [`run174_zero_magic_duckhead_r1.json`](strategy-research-v2/MR-模型复盘/research_queues/run174_zero_magic_duckhead_r1.json) 及 Codex 协作打包 [`duckhead_zero_magic_codex_package.zip`](e08_backtest/runs/2026-11-22_174_duckhead_zero_magic_r1_ag_explore/duckhead_zero_magic_codex_package.zip)（`344.4 KB`）。
  - **MT4 `H3 + C1` 跨市场验证（[`MT4-006`](e08_backtest/runs/mt4_runs/2026-11-22_MT4-006_duckhead_f3_f4_e1_macro_ag/report.md)，`Look_Count=6`, `H1/H2/C2~C5=0`）**：5 轨不具备全品种无门槛上 MT4 资格，维持封存 `C2~C5`——`F3_Clean` 全线亏损（`XAU_OIL IndepTF -70.57R`）；`F4v2_Clean` 胜随机但原油与 Harsh 拖负（`XAU_OIL SharedK1 +22.80R / Harsh -11.89R`，`XAUUSD +34.76R` vs `OILUSD -11.95R`）；`F4v2_Shl` 在黄金稳正（`43t +15.60R, Harsh +14.52R`）而外汇/原油为负；`E1_Orig` 唯一三品种均正（`All3 SharedK1 139t +19.82R, Harsh +13.75R`）但偏薄靠多头；`F3_5_10_20` 与国内机制倒置（`Macro 240m/1d` 仅 `9t -0.18R`，`Focus` 全靠 `XAUUSD 15m` 单格 `+28.97R`、`OILUSD/USDCNH` 重亏）。
- **均线离场与防追单第 1 阶探索（`Run 167` / `Run 168`，严格 `D-59` 零盈亏）**：
  - **`Run 167` → 预备役离场警示轨 `exit_ts_ma5_exhaust_v1`（`TS_MA5_Exhaust` · `STR-V2-0013` `12` 样 `Turtle-Soup` 离场）**：`12/12 J==0`（`MACD_DIV 7/12`），`Design` 单边去重率 `0.5044%`（`6,198` 次），`24` 卡复审 **`23/24 good`**（`1 not_sure` `#13`）；已吸收同波首次触发锁（one-shot per `t1`）+ `(Close-MA10)/ATR >= -0.25` 防破位阈值（消除 `#13` 滞后重报）挂入 [`exit_ts_ma5_exhaust_v1.py`](live_monitor/incubator/strategies/exit_ts_ma5_exhaust_v1.py)（`EXIT_SCHEME="EXIT_ALERT"`，`code_sha12=1462eb57863b`，`--once` 产出 `1,148` 条信号：`2 active / 11 observing / 1,135 verified`，`signals_index.json` 总计 `3,344` 条），工作台行情图开启 `显示预备役 🧪` 以玫红 `⚠️离场 平多/平空` 标签展示并按事后 5K 反抽/顺延追踪（[`Run 167/report.md`](e08_backtest/runs/2026-11-21_167_ts_ma5_exhaust_exit_r1_ag_explore/report.md)、`F-109` & `#43`）。
  - **`Run 168` → 预备役观察轨 `cand_ma_spoon_v1_1`（`H-32` · 均线勺子离场 & 5K 防追单“一体两用”）**：第 1 轮 `24` 卡复审获 **`19/23 (82.6%) good`**（`3 not_good` `#10/#15/#20`，`1 not_sure` `#24`），吸收 `ΔM5>=3.0 ATR` + 连续 `2` 根张口收拢升级 **`M1_Spoon_v1.1`**（复审 `0/3 not_good`，保留 `15/19 good`），已挂入 [`cand_ma_spoon_v1_1.py`](live_monitor/incubator/strategies/cand_ma_spoon_v1_1.py)（`code_sha12=223444d7a888`，`10/10` 单测 OK，`--once` 产出 `2,196` 信号至 `signals_index.json`）；工作台行情图开启 `显示预备役 🧪` 即可按反向验真标签跟踪事后走势（[`Run 168/report.md`](e08_backtest/runs/2026-11-21_168_ma_spoon_exhaust_exit_r1_ag_explore/report.md)、`F-110` & `#44`）。
  - **`Run 174`（`MA5-MA10` 融合版 FSM 均线动能衰减离场 R1，严格 `D-59` 零盈亏）**：融合 Codex 5 态 FSM 分层外壳（`S3` 预警/`S4` 确认、`T3` 暴力反转、强三浪 `S3→S1` 升级）与连续 6K 带状厚度比 `E6` / 趋势功率比 `P6` / 绝对开口兜底，P0 截断与镜像全 `0` 差，`5/5` 标杆全中，`Design_2025_2026` 全 `15×9`（`614,406` K）触发 `5,520` 次（`0.62%~1.03%`）；24 卡盲审看图页 [`2026-11-22_antigravity_ma510_decay_fsm_exit_r1.html`](review_pages/2026-11-22_antigravity_ma510_decay_fsm_exit_r1.html) 已就绪，待 ZPJ 盲审打标（[`Run 174/report.md`](e08_backtest/runs/2026-11-22_174_ma510_decay_fsm_exit_r1_ag_explore/report.md)）。
- **日常工作模式（`D-72 / D-73`）**：暂停全量回测与新挂正式影子；预备役走插件式前向孵化器 [`live_monitor/incubator/`](live_monitor/incubator/runner.py)（丢 `.py` 进 `strategies/` 即可跑，不改 26 席正式影子），信号直接在 Workbench 行情图底缘展示（独立开关 `显示预备役 🧪`，不单出 Markdown 榜）：入场类以靛蓝 `🧪预备` 卡片点击看入场/止损/平仓线，离场警示类 `EXIT_ALERT` 以玫红 `⚠️离场` 卡片点击看 `⚠️ 预备离场` / `二波极值参考` 及事后 5K 反抽/顺延验真，结合“正式影子（`#1~#26`）+ 盘中漏单”做三桶定期递归进化（见 [`knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md`](knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md)）。
- **待 ZPJ 拍板历史项**（详见归档版）：`Run 146` 是否加“滚动成本最低 6 品种”并列影子；`Run 122 (D-61)` `E2_V2_Main` / `Run 121` 日内修反色 K 版是否进独立影子；`Run 158` 是否冻结 `ZC510_All + NonCR + BigA2`。

## 研究台 UI 近期状态（2026-11-20 ~ 11-21）
- **收藏夹与信号预览优化**：支持样本/信号持久收藏、按最近变化倒序、逐条勾选/全选/复制编号；点击信号类收藏仅在当前行情图轻量叠加冻结切片（`state.on=false`，不切换复盘模式/右栏，约 `0.02s`）。
- **动态状态与虚拟持仓口径**：“显示动态状态 🌀”默认关闭；虚拟持仓总览与详情按主离场账本扣 2 跳（主模型原账本净收益）。
- **待重启**：上述后端改动（含 `GET /api/incubator/signals` 与 `/incubator-signals.js` 白名单）已完成针对性回归，**正式 `8780` 后端需重启**加载生效（细节见 `strategy-research-v2/handoff.md` 与 `research-ui/CLAUDE.md`）。

## 规矩速查
- **2026-11-17 宪法修订**：以账户长期净盈利为目标，取消统一 `z>=2` 否决线；资金候选默认 ≥30 笔平仓并报扣 2 tick 结果，限额由 ZPJ 确认，不倒推改判旧实验（详见 [`AGENTS.md`](AGENTS.md)）。
- **验证铁律**：**D-59**（看图阶段不跑回测）、**D-60**（S 决定进不进场，背景决定开几层仓）、**D-61**（设计段可迭代，冻结后独立验证；严禁前视、篡改与重复看检验集调参）。
- **看图页面**：一律放 `review_pages/`，不为它单开 Run。
- **动态状态参考库**：`live_monitor/dynamic_blocks/` 与 `ma_dynamic_state_scanner_v4.py` 暂保持原位不动，后续策略与公式成熟后再提炼入公共库。
