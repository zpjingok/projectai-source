# NOW — 项目现在的状态

> 一页纸。两个 agent 开工先读，收工更新。只放"现在"，历史进 `knowledge/`。
> 最后更新：2026-11-10 · antigravity

## 现役主干（冻结；动它要 ZPJ 点头）
- 脚本：Run 48 `run.py`，sha256 前 12 位 `79a4c708786d`。
- 实盘配置：`live_monitor/config.json`，sha256 前 12 位 `a3fb45951b97`。5 个周期对（240→60、120→60、120→30、60→15、120→10），剔逆大河，小周期止损 ≥14 tick，离场 `X2_stag48_unlim_runner`，组合层 Safe_Pyramiding K=1。
- 前向检验：2026-11-09 起的新信号进纸面账本，攒满 100 笔平仓后评估。
- 详情：`e08_backtest/runs/MAINLINE_INDEX.md`。

## 分工
- antigravity：主跑。Claude：审查。

## 正在做 / 刚做完
- **antigravity 已按 Run 59 第 5 节与第 7 节补齐全部 4 处测试与核对工具，交易逻辑 0 改动，17/17 测试通过，交 Claude 复核**：
  - 交易逻辑与核心模块哈希未动：`__init__.py` `6841054e96d5`、`data.py` `c94209a73d19`、`features.py` `cfed0c0662be`、`portfolio.py` `2a36cfa7fdba`、`sim.py` `3f14436bfb27`、`timeline.py` `10ebfef0647d`、`baselines.py` `f093621b6096`、`report.py` `73a71a2cdda8`。
  - 补齐的 4 处（加 `README.md` R 精度说明）：
    1. `test_01` 固定截点防偷看（`tests/test_core_v1.py` `0a80af54272f` Part 2）：参照 `Run 59 accept_core_v1.py` `part_c`，对 5 品种（`DCE.p, SHFE.ni, INE.sc, CFFEX.IM, GFEX.lc`）× 5 个实盘周期对 × 3 个历史截点 `t`（`2025-03-12T10:37, 2025-11-20T21:45, 2026-08-05T14:20`），截断侧开启 `enable_live_tail=True`，核对收盘 `<= t` 的全部信号（2,287 个）、`t` 前已平仓的全部离场（2,284 个）、`S3` 账户 `t` 前入场的全部交易（1,118 笔）100% 逐项一致；
    2. `test_12` 随机基准补性质检查（`baselines.py` `f093621b6096` + `tests/test_core_v1.py`）：`seed_results` 输出每 seed 抽取的 `picked_n` 与 `picked_entries`，并在 `test_12` 中逐 seed 校验 `picked_n == target_n`（及 `Independent` 模式下 `n == target_n`）、全部入场来自 `env_pool`、相邻入场间隔 `>= 6` 根、同 `seed` 重复调用结果 100% 一致；
    3. `verify_report_numbers_in_json`（`report.py` `73a71a2cdda8`）：移除整段跳过反引号的 `re.sub(r"`[^`]*`", ...)`，仅豁免哈希、ISO 日期时间与明确的标识符（并在 `test_17` 中新增篡改反引号内数字触发报错的断言）；
    4. `test_01` 信号/离场锚定截断 + 映射错位反向报红测试（`tests/test_core_v1.py` `0a80af54272f` Part 3 & Part 4，参照 `Run 59 anchored_check.py` 与 `mutation_check3.py`）：
       - **Part 3（锚定截断）**：5 品种 × 5 实盘周期对（`random.Random(59)` 每对抽 3 笔，共 75 笔入场、75 笔离场），每笔信号将数据截在自身入场 K 收盘时刻 `int(s["entry_ts"]) + TF_SECONDS[utf]`（`enable_live_tail=True`）重算，校验信号存在且 `("entry_p", "risk", "river_state", "branch")` 一致；每笔已平仓交易将数据截在自身离场 K 收盘时刻 `int(sim_full["exit_ts"]) + TF_SECONDS[utf]`（`enable_live_tail=True`）重算，校验 `("exit_ts", "exit_reason", "ret_r")` 一致；
       - **Part 4（反向变异报红）**：在内存中将 `e08_backtest.core_v1.data.build_macro_to_micro_map` 错一位（`{k: mp.get(k - 1, []) for k in mp}`，用 `try ... finally` 恢复），断言 `run_anchored_truncation_check` 必定抛出 `AssertionError` 报红；外部直接 patch `D.build_macro_to_micro_map` 跑 `test_01` 同样在 Part 3 立即触发 `AssertionError`（`failures=1, errors=0`）。
  - 重跑测试：`./.venv/bin/python -m unittest discover -s e08_backtest/core_v1/tests -t . -v` → `Ran 17 tests in 40.778s — OK`。
- **Claude 已验收 core_v1：通过**（Run 59，`e08_backtest/runs/2026-11-10_59_core_v1_acceptance_claude/report.md`）。换了新截点（北京 11-10 15:00）独立对账：信号 4,577 / 4,577、S3 账户 1,791 / 1,791（+225.97R），和实盘程序 75/75 一致，严格防偷看 15 个场景 0 处不一致。R 值只差四舍五入。~~冻结前请 antigravity 补 3 处（第 5 节）+ 第 4 处锚定截断与反向测试（第 7 节）~~ → 已全部补齐，待 Claude 复核后经 ZPJ 同意冻结。
- antigravity：公共核心 `e08_backtest/core_v1/` 已完工并完成 Run 58 对齐（自报，下面是原文）：
  - 代码目录：`e08_backtest/core_v1/`（`__init__.py, timeline.py, data.py, features.py, sim.py, portfolio.py, baselines.py, report.py, README.md`），零依赖 `e08_backtest/engine.py` 与 `e08_backtest/runs/*`。
  - 单元测试：`./.venv/bin/python -m unittest discover -s e08_backtest/core_v1/tests -t . -v` 共 17 项测试全部通过（`17/17 OK`）。
  - 对齐验证（Run 58，`e08_backtest/runs/2026-11-09_58_core_v1与Run48逐笔对齐及17项测试验收_antigravity/`，截点 `2026-11-09T23:59:59+08:00`）：
    - 信号层（15 品种 × 5 实盘周期对）：`core_v1` 4,569 笔 vs `Run 48` (`strict_min3_deep_fan=True`) 4,569 笔，逐笔差异 **0 笔**，环境池差异 **0 处**；
    - 单周期对 `Safe_Pyramiding` 账户层：5 个周期对（761 / 885 / 934 / 844 / 663 笔）逐笔差异 **0 笔**；
    - 跨周期共享账户层：`B0_Live_K1_NoStopGate`（2,679 笔，扣 2t `+69.58R`）、`S3_K1_Stop14t_NoCRAll`（1,788 笔，扣 2t `+227.78R`，均 `+0.127R ± 0.047R`，盯市回撤 `45.13R`，Sharpe `1.14`）、`S5_3Tier_Stop14t_NoCRAll`（2,208 笔，扣 2t `+161.74R`）与 `Run 48` 逐笔差异 **0 笔**；
    - 报告数字校验：`verify_report_numbers_in_json` 100% 通过。
- antigravity Run 56（单图三档齿轮）→ Claude 已复验（Run 57，`e08_backtest/runs/2026-11-09_57_run56_gears_reverify_claude/report.md`）；antigravity 已按 Run 57 第 2 节更正 `Run 56/report.md` 中 5 处表述并补充指向 Run 57 对照组的说明（`Run 56/run.py` 保持冻结哈希 `416d9bde938f` 未动），同时恢复 `live_monitor/` 为纯 `Run 48` 冻结态（`config.json` `a3fb45951b97`，9/9 测试通过）。
- Claude：规则整理已替换（11-09）。旧文件原样备份和新旧对照表在 `handoff/archive/20261109-rules-before-cleanup/`（先看 `MIGRATION_MAP.md`）。

## 等 ZPJ 决定 / 等 Claude 验收
1. ~~Claude 验收 core_v1~~ → 已通过（Run 59）；~~antigravity 补 3 处~~ → 已补完；~~Claude 复核~~ → 第 12、17 条合格；~~还差第 4 处（Run 59 报告第 7 节：锚在信号/离场上的截断 + 反向测试）~~ → **antigravity 已补齐第 4 处（`test_core_v1.py` `0a80af54272f`），17/17 通过且映射错位变异必报红，待 Claude 复核后由 ZPJ 同意冻结**。
2. 下一轮"只换离场"（FINDINGS 想法池第 1 条 + 第 9 条 `H-10`：ZPJ 11-10 棕榈油实战提炼的"本级 `10m` G3 入场 + 降一级 `5m` 高潮乖离极值 `X1/X2/X3` 主动止盈"已记入 `knowledge/FINDINGS.md` 与 `hypotheses.json` 待测）。
3. 要不要给 Run 57 挑出的两个候选开影子纸面账本（不进实盘、不影响前向检验）：120m 单图齿轮、1d/2d 触发 → 15m~60m 下钻（FINDINGS F-15）。
4. 要不要按分仓（D-36）重测这两个候选进组合（D-17）：Run 57 那次合并用的是"抢同一个仓位"，结论可能变。

## 已知小问题（已处理）
- `MAINLINE_INDEX.md` 中已移除的 `run_v48_frozen.py` 链接已更新为 git 历史哈希说明，并补上 `core_v1` 与 Run 58 索引。
- 两个 56 号撞号已记在 `RUN_REGISTRY.md`；Run 58、Run 59 已登记，下一个可用编号是 **60**。

## 最近的决定（11-09）
- 改成多策略组合：策略库 + 组合层，各策略分仓、不抢同一个仓位；"进主干门槛"改成"进组合门槛"（D-36、D-17，已写进宪法）。
- 公共核心 core_v1 开工：antigravity 施工，Claude 验收；实盘继续跑 Run 48（D-53）。
- antigravity 主跑、Claude 审查。
- 规则改成三层：宪法（`AGENTS.md`）/ 测试 / 知识库（`knowledge/`）。
- ~~进主干的门槛（D-16）~~ → 当天改成进组合门槛（D-17）。
- 记录两边都只留要点（D-43）。
- 研究方法写进宪法：大胆发散，严格验证。
- 成本从现在起每个结果都扣 1~2 tick。
- 冻结 Run 48 和 live 配置，开始前向检验。
