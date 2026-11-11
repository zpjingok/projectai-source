# `e08_backtest/core_v1` — 公共回测核心 v1

> **已冻结：`core_v1.0.0`，2026-11-10（ZPJ："claude 你这边直接冻结吧"）。** 本文件夹里的任何文件都不再修改；要改就新建 `e08_backtest/core_v2/`。
> 各文件 sha256 见 [`FROZEN.md`](FROZEN.md)；验收见 `e08_backtest/runs/2026-11-10_59_core_v1_acceptance_claude/report.md`（Run 58 施工对齐，Run 59 独立验收，三轮复核）。

> 依据 [`knowledge/CORE_V1_SPEC.md`](../../knowledge/CORE_V1_SPEC.md) 实现。
> 只收现役主干 `Run 48`（`S3_K1_Stop14t_NoCRAll`：`D3_Minimal_Combo + F2_anti_chop + X2_stag48_unlim_runner + Safe_Pyramiding K=1`，剔除 `counter_river_headwind`，小周期 `stop_ticks >= 14.0`，5 个实盘周期对 `240m->60m, 120m->60m, 120m->30m, 60m->15m, 120m->10m`）+ 同环境随机入场基准 + 同点反手基准 + 自检 A/B + 报告生成器。
> **零外部旧引擎依赖**：不 import `e08_backtest/engine.py` 或任何 `e08_backtest/runs/*` 代码；行情统一经 `research-ui/data_adapter.py` 读取。

---

## 1. 一条命令跑通全部 17 项测试

在项目根目录（`/Users/zpjing/Downloads/ProjectAI/S_Research`）执行：

```bash
./.venv/bin/python -m unittest discover -s e08_backtest/core_v1/tests -t . -v
```

---

## 2. 模块结构

| 文件 | 职责 |
| :--- | :--- |
| [`__init__.py`](./__init__.py) | 导出公共 API 与 `CORE_VERSION` |
| [`data.py`](./data.py) | 15 品种真实 `tick_size` 映射 (`get_symbol_tick`)、`data_cutoff` 截点过滤 (`load_bars`, `load_pair_data`)、独立无泄漏 `prepare_series`（SMA 3/5/10/20/35/60/120/168/300 + ATR14，缺口重置，与 `engine.prepare_series` 逐元素一致） |
| [`timeline.py`](./timeline.py) | 周期秒数表 `TF_SECONDS`、10% 正时间差分位数周期推断 `infer_tf_label`（防 240m 跨夜误判为 480m）、收盘时间戳转换 `bar_close_ts`、严格因果大小周期对齐 `build_macro_to_micro_map` |
| [`features.py`](./features.py) | 带符号均线距离 `signed_dist_ma`、有界回踩触线 `check_touch_ma_bounded`、四要素局部拐头与多线同步 `true_local_bend` / `check_true_turn_sync`、锁死 `1.2 < dist_m20 <= 1.75` 的 `check_minimal_3param_5ma`、大河状态 `compute_macro_river_state`、主干信号生成器 `generate_d3_minimal_combo_signals` |
| [`sim.py`](./sim.py) | `simulate_exit_x2`：开盘跳空穿止损按开盘价成交 (`sl_gap`)、盘中触及止损 (`sl_normal`)、当根触及 +2R/+4R 提档保本/锁利后当根回吐 (`sl_intrabar_retrace`)、48 根未达 +2R 滞涨离场 (`stagnant_no2r_48`)、已达 +2R 无上限跟随 MA20 (`leg2_ma20_cross`)、1/2 tick 成本扣除与日度盯市增量 (`daily_net2t_delta`) |
| [`portfolio.py`](./portfolio.py) | 信号层与账户层解耦：单槽位 `filter_portfolio_mode` (`Safe_Pyramiding` / `Single_Pos`)、按收盘时间戳 `entry_close_ts` + `QUALITY_PRIO` 排序的跨周期共享账户 `filter_risk_budget_portfolio` (`A0_K1_1R` / `A5_3Tier_RiskBudget`)、`(symbol, ISO-week)` 聚类标准误与日度盯市回撤 `compute_comprehensive_metrics` |
| [`baselines.py`](./baselines.py) | 同环境无偏多随机种子入场基准 `run_same_env_random_baseline`（先打乱 `env_pool` 再按冷却 `>=6` 贪心抽满 `target_n` 后排序）、同点显式反手 `run_true_flip_baseline` (`side = -side`)、自检 A (`run_self_check_a_no_stop_symmetry`)、自检 B (`run_self_check_b_shuffled_returns_zero_mean`) |
| [`report.py`](./report.py) | 复现清单 `build_core_manifest`（记录 `core_version`、`core_v1/*.py` sha256、`data_adapter.py` sha256、`data_cutoff`）、从结果 JSON 生成 Markdown 报告 `render_markdown_report`、报告数字一致性校验 `verify_report_numbers_in_json` |

---

## 3. 如何引用与钉死 `data_cutoff`

```python
from pathlib import Path
from e08_backtest.core_v1 import (
    LIVE_5_FRACTAL_PAIRS,
    UNIVERSE_INSTRUMENTS,
    build_core_manifest,
    compute_comprehensive_metrics,
    filter_risk_budget_portfolio,
    generate_d3_minimal_combo_signals,
    load_pair_data,
    simulate_exit_x2,
    write_json_and_report,
)

DATA_CUTOFF = "2026-11-09T15:00:00+08:00"
manifest = build_core_manifest(data_cutoff=DATA_CUTOFF)

cands = []
for code, _name, tick in UNIVERSE_INSTRUMENTS:
    sym = f"KQ.i@{code}"
    for mtf, utf in LIVE_5_FRACTAL_PAIRS:
        ds_M, ds_m, pM, pm, mp, _ = load_pair_data(
            sym, mtf, utf, data_cutoff=DATA_CUTOFF, enable_live_tail=False
        )
        sigs, env_pool = generate_d3_minimal_combo_signals(
            pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick
        )
        for tr in sigs:
            cands.append(simulate_exit_x2(tr, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner"))

accepted, heat = filter_risk_budget_portfolio(
    cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
)
metrics = compute_comprehensive_metrics(accepted, heat)
```

---

## 4. 结果 JSON 规范结构与 R 值精度约定

- **R 值精度约定**（2026-11-10 冻结时按代码实际行为更正）：`simulate_exit_x2` 每笔输出全精度的 `ret_r`，同时附带四舍五入到小数点后 4 位的 `ret_r_rounded4`（与历史 `Run 48` 逐笔 `round(..., 4)` 一致）。
  - `compute_r_metrics` 用全精度 `ret_r` 汇总。
  - `compute_comprehensive_metrics` **默认用 `ret_r_rounded4`**（参数 `use_rounded4_ret_r=True`），这样账户层数字和 Run 48 逐分一致；传 `use_rounded4_ret_r=False` 则用全精度。两者每笔最多差 0.00005R（Run 59 实测）。
  - 账户层结果（净 R、回撤、Sharpe）以 `compute_comprehensive_metrics` 的默认口径为准。

所有基于 `core_v1` 产出的结果 JSON 顶层必须包含 `"manifest"` 字段：

```json
{
  "title": "Run Title",
  "manifest": {
    "core_version": "core_v1.0.0",
    "core_files_sha256": {
      "__init__.py": "...",
      "baselines.py": "...",
      "data.py": "...",
      "features.py": "...",
      "portfolio.py": "...",
      "report.py": "...",
      "sim.py": "...",
      "timeline.py": "..."
    },
    "data_adapter_sha256": "...",
    "data_cutoff_ts": 1794236400,
    "data_cutoff_iso": "2026-11-09T15:00:00+08:00"
  },
  "account_summary": {},
  "by_pair": {}
}
```
