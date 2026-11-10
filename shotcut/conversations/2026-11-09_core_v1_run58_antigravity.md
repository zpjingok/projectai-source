# 2026-11-09 · 公共核心 `core_v1` 施工与 `Run 58` 逐笔对齐验收（antigravity）

## 1. 决定与执行范围
- 按 ZPJ 批准的 [`knowledge/CORE_V1_SPEC.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/CORE_V1_SPEC.md) 与 D-53 完成公共回测核心 [`e08_backtest/core_v1/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/__init__.py) 施工，仅收录现役 `Run 48` 主干路径（`S3_K1_Stop14t_NoCRAll`：`D3_Minimal_Combo + F2_anti_chop + X2_stag48_unlim_runner + Safe_Pyramiding K=1`、剔逆大河、小周期止损 $\ge 14\text{ ticks}$、5 个实盘周期对）及同点反手、无偏随机基准与报告生成器。
- 严格遵守边界：`Run 48/run.py`（sha256 前 12 位 `79a4c708786d`）、`live_monitor/config.json`（sha256 前 12 位 `a3fb45951b97`）、`e08_backtest/` 顶层 `.py` 均未改动；`core_v1` 零依赖 `e08_backtest/engine.py` 与 `e08_backtest/runs/*`。
- 按 Claude 在 `Run 57` 第 2 节的审查意见，更正了 [`Run 56/report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-09_56_单图10均线三档齿轮全周期消融与下钻联动验证_antigravity/report.md) 的 5 处表述并补充指向 `Run 57` 对照组的链接（`Run 56/run.py` 维持 `416d9bde938f` 未动）。

## 2. 核心文件与路径
- 公共核心包：
  - [`e08_backtest/core_v1/__init__.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/__init__.py)
  - [`e08_backtest/core_v1/timeline.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/timeline.py)
  - [`e08_backtest/core_v1/data.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/data.py)
  - [`e08_backtest/core_v1/features.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/features.py)
  - [`e08_backtest/core_v1/sim.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/sim.py)
  - [`e08_backtest/core_v1/portfolio.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/portfolio.py)
  - [`e08_backtest/core_v1/baselines.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/baselines.py)
  - [`e08_backtest/core_v1/report.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/report.py)
  - [`e08_backtest/core_v1/README.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/README.md)
- 17 项规格测试：[`e08_backtest/core_v1/tests/test_core_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/tests/test_core_v1.py)
- 对齐与验收目录（已登记于 [`RUN_REGISTRY.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md) 编号 `58`）：
  - [`e08_backtest/runs/2026-11-09_58_core_v1与Run48逐笔对齐及17项测试验收_antigravity/run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-09_58_core_v1与Run48逐笔对齐及17项测试验收_antigravity/run.py)
  - [`e08_backtest/runs/2026-11-09_58_core_v1与Run48逐笔对齐及17项测试验收_antigravity/parity_results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-09_58_core_v1与Run48逐笔对齐及17项测试验收_antigravity/parity_results.json)
  - [`e08_backtest/runs/2026-11-09_58_core_v1与Run48逐笔对齐及17项测试验收_antigravity/report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-09_58_core_v1与Run48逐笔对齐及17项测试验收_antigravity/report.md)

## 3. 关键数字（钉死截点 `2026-11-09T23:59:59+08:00`）
- **17 项单元测试**：`Ran 17 tests in 11.03s — OK`（17/17 全部通过）。
- **信号层逐笔对齐（15 品种 × 5 实盘周期对）**：`core_v1` 4,569 笔 vs `Run 48` (`strict_min3_deep_fan=True`) 4,569 笔，逐笔差异 **0 笔**，环境池差异 **0 处**。
- **单周期对 `Safe_Pyramiding` 账户层对齐**：
  - `240m->60m`：761 笔 vs 761 笔（0 差异），扣 2t `+128.94R`
  - `120m->60m`：885 笔 vs 885 笔（0 差异），扣 2t `+94.16R`
  - `120m->30m`：934 笔 vs 934 笔（0 差异），扣 2t `-12.04R`
  - `60m->15m`：844 笔 vs 844 笔（0 差异），扣 2t `-14.26R`
  - `120m->10m`：663 笔 vs 663 笔（0 差异），扣 2t `-38.04R`
- **跨周期共享账户层对齐**：
  - `B0_Live_K1_NoStopGate`：2,679 笔 vs 2,679 笔（0 差异），扣 2t `+69.58R`（`+0.026R ± 0.037R`），盯市回撤 `74.72R`，Sharpe `0.28`
  - `S3_K1_Stop14t_NoCRAll`（现役主干）：1,788 笔 vs 1,788 笔（0 差异），Gross `+366.00R`，扣 1t `+296.89R`，扣 2t `+227.78R`（`+0.127R ± 0.047R`），盯市回撤 `45.13R`，Sharpe `1.14`，等回撤扣 2t `+377.11R`
  - `S5_3Tier_Stop14t_NoCRAll`：2,208 笔 vs 2,208 笔（0 差异），扣 2t `+161.74R`（`+0.147R ± 0.048R`），盯市回撤 `24.65R`，Sharpe `1.31`，等回撤扣 2t `+490.25R`
- **不照抄的旧默认问题说明**：`Run 48` 中 `check_minimal_3param_5ma` 函数签名默认参数曾写为 `strict_deep_fan=False`（若不传参会多出 `29 / 64 / 30 / 30 / 19` 笔 `<=1.2 ATR` 浅区重叠信号），`core_v1` 已将 `strict_deep_fan=True` 固化为默认并在报告中单独列出。

## 4. Run 59 验收后补齐的 4 处（2026-11-10，交易逻辑未动）
- 交易逻辑与核心模块哈希保持 100% 一致：`__init__.py` `6841054e96d5`、`data.py` `c94209a73d19`、`features.py` `cfed0c0662be`、`portfolio.py` `2a36cfa7fdba`、`sim.py` `3f14436bfb27`、`timeline.py` `10ebfef0647d`、`baselines.py` `f093621b6096`、`report.py` `73a71a2cdda8`。
- ① [`test_01_no_lookahead_truncation_invariance`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/tests/test_core_v1.py#L66-L151) Part 2：参照 `Run 59` `accept_core_v1.py` `part_c`，扩展至 5 品种 × 5 实盘周期对 × 3 历史截点 `t`（截断侧 `enable_live_tail=True`），验证收盘 `<= t` 的 2,287 个信号、`t` 前已平仓的 2,284 个离场、`S3` 账户 `t` 前入场的 1,118 笔交易全部 0 差异。
- ② [`test_12_unbiased_random_baseline_shuffle_before_cooldown`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/tests/test_core_v1.py#L538-L622)（[`baselines.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/baselines.py) `f093621b6096`）：逐 seed 校验抽取笔数 `picked_n == target_n`（及 `Independent` 模式下 `n == target_n`）、全部入场来自 `env_pool`、相邻入场间隔 `>= 6` 根、同 `seed` 结果 100% 可重复。
- ③ [`verify_report_numbers_in_json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/report.py#L82-L120)（[`report.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/report.py) `73a71a2cdda8`）：不再整段跳过反引号，仅豁免哈希、ISO 日期时间和明确的标识符，并在 `test_17` 中新增反引号内未入库数字拦截断言。
- ④ [`test_01_no_lookahead_truncation_invariance`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/tests/test_core_v1.py#L153-L240) Part 3 & Part 4（[`test_core_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/tests/test_core_v1.py) `0a80af54272f`）：参照 `Run 59` `anchored_check.py` 与 `mutation_check3.py`，新增信号/离场锚定截断校验（5 品种 × 5 周期对共 75 笔入场截在 `int(s["entry_ts"]) + TF_SECONDS[utf]`、75 笔离场截在 `int(sim_full["exit_ts"]) + TF_SECONDS[utf]`，`enable_live_tail=True` 重算 0 差异）及映射错一位反向报红测试（内存 monkeypatch `build_macro_to_micro_map` 为 `k -> mp.get(k - 1, [])` 时断言抛出 `AssertionError`，外部变异跑 `test_01` 同样 `failures=1`）。
- 重跑 17 项测试：`Ran 17 tests in 40.778s — OK`（17/17 全部通过）；已更新 [`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md) 交 Claude 复核。
