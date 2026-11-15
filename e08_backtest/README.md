# e08_backtest — 回测总目录

> 规则见根目录 `AGENTS.md`；run 清单见 `runs/RUN_REGISTRY.md`；现役主干见 `runs/MAINLINE_INDEX.md`（2026-11-09 改）。
> 早期轮次（01~06）的成绩是样本内、毛收益，并绑同一套通用离场（-5% 硬止损 / 浮盈到 +2% 后保留 50% / MA3 反穿 MA5）；之后各轮的口径看各自报告。2026-11-04 整理前的原样存档：git commit `ad1411e`。

## 文件夹结构

| 位置 | 是什么 |
|---|---|
| `engine.py` | e08 引擎：指标准备、信号、逐笔模拟、汇总 |
| `dual_engine.py` / `dual_simulation.py` | 双引擎（A 打分器 + B e08）信号与模拟 |
| `scorer_v5.py` | 审美打分器 V5 修正得分 |
| `run_p_fixed_comparison.py` | 6 个固定变体（含 `6_adaptive_depth_sync`），**同时被当作库调用** |
| `DUAL_ENGINE_INTERFACE.md` | 双引擎接口说明 |
| `runs/` | 每轮回测一个文件夹：脚本 + 结果 + 报告 |
| `runs/RUN_REGISTRY.md` | run 编号登记表（建文件夹前先登记） |
| `runs/MAINLINE_INDEX.md` | 现役主干与前向检验冻结信息（antigravity 维护） |
| `notes/` | 研究思路、完整对话记录 |
| `archive/old_engines/` | Run 01~41 老引擎的脚本和报告（11-14 删 run 文件夹前存的，只读、不能跑）；想法和公式见 `../knowledge/OLD_ENGINES_ARCHIVE.md` |

⚠️ **顶层这 5 个 .py 是共享代码，不要挪、不要原地改。** 现役主干 Run 48 的 `run.py` `from e08_backtest.engine import prepare_series`，实时监控（`live_monitor/`）按 `config.json` 里的 `strategy_engine.run`（现在是 `"48"`）加载它；旧的各轮 run 也 import `engine.py`。
要改引擎就另起新文件（例如 `engine_v2.py`，或以后的 `core_v1/`）。（`live_monitor_v2/` 已于 2026-11-07 按 ZPJ 决定删除。）

## 历次回测在哪看

- **清单**：`runs/RUN_REGISTRY.md`（每轮一行：编号、日期、agent、名字、状态）。建新文件夹前先在那里登记。
- **现役主干**：`runs/MAINLINE_INDEX.md`。
- **数据结论汇总**：`../knowledge/FINDINGS.md`；Claude runs 07~39 的细节：`notes/claude_runs_summary_2026-11-04_to_06.md`；每轮的细节看该轮自己的报告（数字以结果 JSON 为准）。
- 2026-11-09 之前这里的大表（每轮一行"测了什么 / 关键数字"）原样存档在 `../handoff/archive/20261109-rules-before-cleanup/e08_backtest_README.md`。

## 每轮新回测的做法

规则见根目录 `AGENTS.md`（宪法）。落地细节：
1. 文件夹 `runs/YYYY-MM-DD_NN_名字_<agent>/`：NN 取 `runs/RUN_REGISTRY.md` 里最大号 + 1，先登记再建。不改别的 agent 的文件夹。
2. 文件夹里放这一轮自己的脚本、结果 JSON、日志、报告；输出写在脚本自己的文件夹里（`Path(__file__).resolve().parent`），不要写到顶层。
3. 脚本找项目根：`PROJECT_ROOT = Path(__file__).resolve().parents[3]`。
4. 报告里的数字由脚本从 JSON 生成；写清数据截点、用的哪个离场、按周期分开的成绩、扣成本后的一行、用到的共享代码哈希。
5. 公共核心 core_v1 的规格在 `../knowledge/CORE_V1_SPEC.md`。建好之前各轮照旧（内联 Run 48 代码，或只读 import 顶层共享代码）。

## 已知情况（整理时发现，不是整理造成的）

- `runs/2026-11-02_06_双引擎全宇宙/` 的老脚本有"冻结保护"：只要 `e08_backtest/` 里任何文件（连修改时间）变了，就拒绝重跑。
  这次整理之后它们会拒绝运行，这是故意的。结果都已存好；要原样复现请 checkout `ad1411e`。
- `runs/2026-11-02_06_双引擎全宇宙/test_universe.py` 有 1 个测试失败（`test_and_is_independently_simulated_not_union_subset`），**整理前就失败**，已用 `ad1411e` 存档核对过。
- `.venv` 里没装 pytest；测试直接用 `.venv/bin/python 文件.py` 或 `python -m unittest` 跑。
