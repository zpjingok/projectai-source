# old_engines：Run 01~41 老引擎的脚本和报告（只读存档）

- 2026-11-14 ZPJ 同意删掉 runs 里 18 个无后缀老文件夹和 `2026-11-06_40_run38_reverify_claude`（共 120 MB，几乎全是结果 JSON）。删之前，把每个文件夹里的 `.py` 和 `.md` 原样复制到这里，一共 59 个文件，逐个核对过 sha256。子文件夹名就是原来的 run 文件夹名。
- **这里的脚本跑不起来，也不应该再跑。** 路径深度变了（它们靠 `parents[3]` 找项目根），结果文件也删了。这里只当"公式原文"查。
- `2026-10-30_02_棕榈油固定对比` 原来只有一个结果 JSON、没有脚本，所以这里没有它的文件夹。它的脚本是 `e08_backtest/run_p_fixed_comparison.py`，还在原处。
- 这些脚本 import 的共享代码都还在原处：`e08_backtest/engine.py`、`dual_engine.py`、`dual_simulation.py`、`scorer_v5.py`、`run_p_fixed_comparison.py`，以及 `research-ui/aesthetic/`。
- 每轮的想法、公式、当时的结果、后来查出的问题，以及还没用上的想法：`knowledge/OLD_ENGINES_ARCHIVE.md`。**里面的数字都在修 bug 之前，只当线索。**
