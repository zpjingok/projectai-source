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

## 四、顺带发现
- `RUN_REGISTRY.md` 表头写\"下一个可用编号：77\"，实际已到 93，表头没更新（编号以表尾为准）。
- 撞号：20、37、38、39、40、56 各有两个文件夹；实盘监控按编号找文件夹，只要 48 不撞就没事。
