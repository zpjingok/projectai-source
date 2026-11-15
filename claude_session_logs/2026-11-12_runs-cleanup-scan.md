# 2026-11-12 · `e08_backtest/runs/` 清理扫描（Claude 只扫描，没删任何东西）

> 76 个文件夹，共 183 MB。判断依据：① 实盘监控 / 研究台 / 公共核心的代码是否加载它；② 别的 run 的脚本是否导入它；③ 规则文件（CLAUDE.md、MAINLINE_INDEX）是否指向它。
> 实盘监控只加载 Run 48（`live_monitor/config.json` 里 `"run": "48"`，`run_strategy_adapter.py` 按编号找文件夹）；影子账本（P-G120 / P-H05 / P-G10m）的信号代码是 `live_monitor/shadow_strategy_ledger.py` 自带的，不导入任何 run。

## 一、在用（不能删）

| 文件夹 | 谁在用 |
|---|---|
| `2026-11-08_48_…_antigravity`（run.py） | 实盘监控的策略源；`MAINLINE_INDEX.md` 的主干；`--recheck` 一键复验命令 |
| `2026-11-09_54_run48_reverify_claude`（repro_with_cutoff.py） | `CLAUDE.md` 规定的复验方法 |
| `2026-11-09_57_run56_gears_reverify_claude`（run56_copy.py） | 单图齿轮代码，被 Run 65 / 67 / 71 / 72 / 79 / 80 / 81 / 86 导入 |
| `2026-11-11_77_cost_table_claude`（cost_table.json） | 成本表，被 Run 80 / 81 导入 |
| `2026-11-11_81_bulge_impulse_entry_claude`（run.py、trades.csv） | 被 Run 82~86 导入（S trend 看图轮次的数据源） |
| `2026-11-11_76_H17…_antigravity`、`2026-11-12_87_…_antigravity`（run.py） | 被现在的 S trend 识别器 Run 93 导入 |
| `2026-11-12_93_…_antigravity`（s_curve_detector.py） | 现在的 S trend 识别器 |
| `2026-11-11_78_bar_aggregation_check_claude` | `research-ui/CLAUDE.md` 和 `data_adapter.py` 注释指向它（60 分拼的依据） |
| `2026-11-10_59_core_v1_acceptance_claude` | `e08_backtest/core_v1/README.md` 指向它（核心验收证据） |

## 二、证据（不跑，但结论引用它；文件小，建议留）

Run 52~75、79、80、82~86、88~92（共约 43 个，约 20 MB）。`knowledge/FINDINGS.md`、`DECISIONS.md`、`hypotheses.json` 引用了它们的报告和数字。复验过的配对（原 run + `_claude` 复验）要一起留。

## 三、可以删的候选（等 ZPJ 点头；antigravity 的文件夹按宪法第 6 条由 antigravity 动手）

**A. 早期时代（10-30 ~ 11-08，Run 01~46，32 个文件夹，约 130 MB，占总量七成）**
- 都在公共核心 core_v1（11-10）之前，被 Run 48 和后来的结论取代；没有任何在用代码导入它们（互相之间的导入都在这一组里面：Run 20 被 23~39 导入，Run 03 / 05 被 06 导入）。
- 规则和知识库里没有一处按文件夹名引用它们；`e08_backtest/notes/claude_runs_summary_2026-11-04_to_06.md` 和两份 10-30 的笔记提到过（笔记本身已记下了结论）。
- 大头：`01_棕榈油P指数/p_index_backtest_results.json` 65 MB、`05_双引擎多周期/dual_engine_mtf_results.json` 24 MB、`06_双引擎全宇宙` 约 24 MB。
- 注意：`06_双引擎全宇宙` 被 `e08_backtest/README.md` 提到；`e08_backtest/dual_engine.py`、`scorer_v5.py` 会 import 研究台的 `aesthetic/`，但不 import 这些 run 文件夹。

**B. 不再用的 HTML（Run 81~93 的标注都已另存成 json / txt）**
- 早期演示：Run 24 的 6 个（含两个 1.5 MB 的入场解剖台）、Run 29 的 2 个、Run 37 的 1 个、Run 38 的 2 个——属于 A 组。
- 已标完的看图页：Run 81 `gallery.html`、Run 83~85 `round1~3.html`、Run 86 `folds.html`（标注在 `knowledge/s_trend_eye_labels.jsonl` 和各自的 labels / marks 文件里）；Run 90~92 `round4~6.html`、Run 91 `ref_s0388_s0391.html`（round6 有 labels；**round4、round5 文件夹里没有 labels 文件**，删 html 前要确认 ZPJ 的标注已经存到别处）。
- 建议留：Run 93 `round7.html`（最新一轮）。
- 生成它们的 `make_round*.py` 还在，删了 html 也能重新生成。

**C. 可再生的中间文件**
- `81/trades.csv` 26 MB：Run 82~86 要读；删了要重跑 Run 81（约 70 秒）才能再用。建议留，除非要省空间。
- 23 个 `__pycache__` 文件夹，约 1.5 MB：随时可删，运行时会自动重建。
- `48/run_v48_frozen.py.bak` 71 KB：`MAINLINE_INDEX.md` 写"磁盘已移除"，但还有一个 .bak 在。是否保留由 antigravity / ZPJ 定。

## 2026-11-14 修订（ZPJ："想看看哪些文件没用 就想清理一下"，"别把不该删的删了"）——**上面第三节 A 组作废，以本节为准**

重新扫了一遍：7919 个文本文件，按文件夹全名查引用，另外查按编号调用（`run_spec=`、`resolve_run_script`）和标注文件。上次漏了两处：
- **Run 43、46 不能删**：`live_monitor/test_live_monitor.py` 用 `run_spec="43"` / `"46"` 按编号调用它们（按编号找，所以按名字扫不出来）；`resolve_run_script` 的默认值也是 "43"。
- **Claude 早期 Run 20 / 23 / 24 / 25 / 28 / 29 / 34 / 37 / 38 / 39 先不删**：24、37、38 里有 ZPJ 的标注（`zpj_labels_*.json`、`zpj_review.json`、`zpj_feedback_20261106.json`，只读）；Run 20 的 `kit.py` 被这一组导入。
- HTML：B 组已处理完（11-12 ZPJ 删了 15 个），runs 里只剩 Run 24 / 29 的 4 个演示模板。

**第一批可删（19 个文件夹，120 MB，等 ZPJ 点头）**：18 个无后缀老引擎文件夹（Run 01~06、11-05 的 20/21/22/32/33、11-06 的 35/36/37/38/39/40/41），加 `2026-11-06_40_run38_reverify_claude`（复验的是这批里的 38，一起走）。
- 没有任何在用代码调用：这批内部的调用（06 调 03 / 05，Claude 40 调 38）都在这批里。
- `knowledge/`、`hypotheses.json`、`NOW.md`、`MAINLINE_INDEX.md` 都没引用 Run 48 以前的文件夹。提到它们的只有老笔记：`e08_backtest/notes/` 两份 10-30 笔记、`e08_backtest/README.md`、`handoff/dual-engine-live-monitor-v2.md`、`shotcut/strategy-library/STR-LIB-0001~0003`。
- 里面没有 ZPJ 的标注文件。
- 删完 runs 从 78 个文件夹降到 59 个，撞号只剩 56 一对（20 / 37 / 38 / 39 / 40 的撞号都是这批和 Claude 早期撞的）。
- 删后要做：`RUN_REGISTRY.md` 这 19 行改"已删（日期）"（同 07~19 的写法）。

**删前存档（ZPJ 11-14："删之前先读策略逻辑和公式，存个档"）**：19 个全部读完（README / 报告 + run.py 关键段 + `e08_backtest/engine.py`），写成 `knowledge/OLD_ENGINES_ARCHIVE.md`，内容包括：
- 先看三条：数字不可信（Run 32 修的 2 个 bug、Run 42 修的 6 个 bug、Claude 复验 38：随机和反手也赚）。
- 家谱：现役零件出自哪轮（Run 22 = Run 48 骨架；Run 37 M5 = L0_Base；Run 39 = 甜区 / turn_sync；Run 40 / 41 = 120→10；e08 E3→E4→E5 = S trend 三段；`6_adaptive` = 齿轮雏形）。
- 每轮的想法、公式、当时结果、后来的问题。
- 7 条没用上的想法：扇形三段量当 S 尺子、回调根数 1~3 / ≥ 4、连三同色不追、T1a / T1b / T2、1d→60m、按周期分工、按深度换拐头线。
- 这 19 个文件夹里的 .py + .md 共 59 个文件、868 KB；120 MB 几乎全是结果 JSON / 日志。

**✅ 已执行（11-14，ZPJ 选 B："ok go"）**：
- 59 个 .py / .md 复制到 `e08_backtest/archive/old_engines/<原文件夹名>/`，逐个核对 sha256 后，删掉 19 个原文件夹。复制时、删除前各核对一遍。Run 02 只有 JSON，archive 里没有它的文件夹。
- runs 从 78 个文件夹 / 173 MB 降到 59 个 / 53 MB；撞号只剩 56 一对。
- `RUN_REGISTRY.md` 19 行改为"已删（11-14 …）"；`e08_backtest/README.md` 结构表加了 archive 一行；archive 里写了 README。
- 删完复查：`live_monitor/test_live_monitor.py` 11 个测试通过（用到 43 / 46 / 48）；`core_v1` 17 个测试通过。

**可删但不急**：`__pycache__` 约 3.3 MB（自动重建）；Run 42（0.5 MB，被 48 取代，只有老文档提到）。
**留**：Run 43、46（测试用）；Claude 早期那组（标注）；Run 48 以后全部（现役、证据或被代码调用）。

## 四、顺带发现
- `RUN_REGISTRY.md` 表头写\"下一个可用编号：77\"，实际已到 93，表头没更新（编号以表尾为准）。
- 撞号：20、37、38、39、40、56 各有两个文件夹；实盘监控按编号找文件夹，只要 48 不撞就没事。
