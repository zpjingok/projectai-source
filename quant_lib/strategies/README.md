# `quant_lib/strategies/` 策略组装配方库

> **核心原则**：`regimes/`（状态）、`entries/`（入场）、`exits/`（离场）只放各自独立的算法零件，且**每个模块编码须附带对应的完整数学公式、变量定义与白话说明**（模块 docstring 或同目录 `FORMULA.md`）；本目录**只放 20~40 行的薄组装配方**，不复制任何底层公式代码，也不省略组合后涉及的公式索引。

## 标准三插件接口契约（供回测与 `live_monitor/incubator/runner.py` 前向共用）

每个组装配方或预备役挂载文件可独立导出以下符号：

1. **`REGIME_FN(symbol, tf, bars, bars_by_tf) -> regime_ctx`**（可选）
   - 对当前 `(symbol, tf)` 已完成 K 线计算一次行情状态上下文 `regime_ctx`（如趋势/震荡标签数组、大周期大河状态等）。
2. **`REGIME_GATE_FN(raw_sig, regime_ctx) -> bool`**（可选）
   - 入场前置背景闸门：返回 `True` 放行，返回 `False` 拦截。
3. **`ENTRY_FN(symbol, tf, bars, bars_by_tf) -> list[dict]`**（或 **`detect_signals`**，必填）
   - 仅负责产出入场信号字典（`sig_idx`、`side`、`sl_price`，可选 `entry_idx`、`entry_p`、`note`）。
4. **`EXIT_FN(tr, bars, prep_micro, bars_by_tf, regime_ctx) -> dict`**（可选）
   - 自定义因果离场模拟函数；必须严格基于 `tr["sim_start_idx"]` 之后的已完成 K 线计算，并返回至少包含 `ret_r`、`net_2t_r`、`exit_idx`、`exit_time`、`exit_price`、`exit_reason`、`bars_held`、`still_open`（以及可选 `breakeven_idx`）的字典。
   - 省略 `EXIT_FN` 时，自动按 `EXIT_SCHEME`（`"X-CH3_StepBE"` / `"X-CH3_Wait3R"` / `"X-CH3"` / `"X-0"`）回退到系统公用离场尺 `simulate_shadow_exit`。
