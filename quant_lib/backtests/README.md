# `quant_lib/backtests/` 回测与实验记录区

- **新实验落盘位置**：后续新开的回测与形态/离场实验目录统一建在本目录下（如 `quant_lib/backtests/2026-11-24_193_ma1020_r1_ag_explore/`，单独研究离场须标 `exit`）。
- **编号与登记**：编号继续沿用 [`e08_backtest/runs/RUN_REGISTRY.md`](../../e08_backtest/runs/RUN_REGISTRY.md) 取最大号 + 1 并同表登记；MT4 外盘仍记 [`e08_backtest/runs/mt4_runs/`](../../e08_backtest/runs/mt4_runs)。
- **归档区 (`archive/`)**：已退役、废弃或不再被现役/影子账本引用的老 Run（含原 `_claude_legacy/`）统一迁入 `archive/`；仍被现役 26 席影子引用的老 Run 暂留 `e08_backtest/runs/` 原位，待影子裁判结束后逐步迁入 `quant_lib/backtests/` 或 `archive/`。
