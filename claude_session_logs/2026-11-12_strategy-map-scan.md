# 2026-11-12 · runs 文件夹里的策略地图（Claude 只读扫描，没改代码、没删东西）

> 问题（ZPJ）：现役有哪些策略、哪些推到 live monitor、哪些退役；新人接手看 runs 是什么样。
> 删除候选清单见同日 `2026-11-12_runs-cleanup-scan.md`，这里不重复。

## 进实盘 / 影子账本的东西（全部由 `live_monitor/` 跑）
- **实盘前向（唯一真在跑的）**：Run 48 `run.py`（sha256 `79a4c708786d`，已核对）+ `config.json`（`a3fb45951b97`，已核对）。5 对（240→60、120→60、120→30、60→15、120→10），剔逆大河，小周期止损 ≥14t，离场 X-0（= `X2_stag48_unlim_runner`），K=1。11-09 起攒 100 笔。`monitor_daemon` 按 `"run": "48"` 动态 import 这个文件夹。
- **影子策略**（代码在 `live_monitor/shadow_strategy_ledger.py`，基于 `core_v1`，**不 import 任何 run 文件夹**）：
  - P-G120：120m 单图三档齿轮。来源 Run 56 → 复验 57 → 组合 64/65 → 66/67。进主组合。
  - P-H05：深扇区子策略（1.75<d≤2.50）。来源 Run 62 → 64/65。进主组合。
  - P-DRL：1d/2d 触发 → 15m~60m 下钻。来源 Run 56 → 64。只单独记账，不进组合。
  - P-G10m：10m 单图齿轮 Stop≥14t。来源 Run 69 → 复验 71（只算候选：sc/lc/IM 占利润 106%）。只单独记账。
- **影子组合**：主 = Run48 + P-G120 + P-H05 × 严格因果 X-CH3 × 封顶 7；对照 = 同三策略 × X-0 × 封顶 7；另 4 本诊断参考（D-56）。
- **影子离场**（`shadow_exit_ledger.py`，Run 60 参数）：X-0 / X-CH3 / X-M20 挂在 Run 48 单独信号上。X-M20 已被 D-56 踢出组合，但这本单独账照旧（符合 D-56 原文）。

## 退役 / 已被取代
- Run 01~41（10-30~11-06，无后缀 + 早期 `_claude`）：P 指数、双引擎、审美打分器、多周期穿透、好 K、审美进化等，core_v1 之前的老引擎，被 48 取代；只有内部互相 import。
- Run 42、43、46：已被 48 取代。Run 49~51：已并入 48（文件夹已删）。
- 测过不过的：Run 55 缩口离场（未复验）、Run 62 六条入场拦截/扩招全不过、Run 68 小周期 A 批全不过、Run 73/74/76 H-15/16/17 识别不过、Run 80~82 短段账户零件（快离场不成立）、X-M20（不进组合）。

## 正在做（不是回测，D-59）
- S trend 看图对眼光：Claude Run 83~86 → antigravity Run 87~93。最新 Run 93 `round7.html`：32 张里 18 张直接 OK（56.3%），形态符合 21/32（65.6%），MA10/20 5/6。识别器 = Run 93 `s_curve_detector.py`（import Run 76、87、92）。
- 待 Claude 复验：Run 73、74、76、87~93（NOW.md 列为"请 Claude 复验"）。

## 顺带发现（要 ZPJ / antigravity 处理）
1. **live monitor 心跳停了**：`heartbeat.json`、`monitor_daemon.log`、`shadow_strategy_ledgers.json` 最后更新北京 11-12 01:00（第 58 轮），扫描时已过约 23 小时；最后完成的 K 是 11-11 22:55。沙箱里查不了进程（`ps` 被拦），可能守护进程又停了，或者采集器也停了。前向账本这段时间没在记。
2. `RUN_REGISTRY.md` 表头"下一个可用编号：77"过时（表已到 93）。
3. `NOW.md` 里"待 Claude 复验 Run 68 与 Run 69"过时：已复验（Run 70 / 71）。
4. `FINDINGS.md` 编号撞号：F-23~F-27 各有两条（antigravity 的版本和 Claude 的版本）。

## 下一步
- ZPJ 先确认 live monitor 是否在跑（重启由 antigravity 处理，Claude 不碰 `live_monitor/`）。
