"""Self-Learning Quant Research Engine (v5.8.5 Architecture — Read-Only `tq-pro-archive` Bridge & Split v2 Balance).

Strict design invariants:
- Pure OHLC causal inputs, log-price geometry scaled by slow robust log volatility.
- Authorized Read-Only Warmup Prefix (`warmup_bars <= 700`): restores full `MA(3..600)` and
  macro windows (`W=160/240/480`) across ALL timeframes (`5m..240m/1d`) while physically locking ALL labels,
  uniqueness weights, walk-forward folds, preprocessor quantiles, and evaluation metrics
  strictly inside `series.eval_window_mask` (zero pre-eval leakage).
- Read-only `tq-pro-archive` Parquet bridge (`load_tq_archive_series`): UTC s/ns -> Shanghai wall-clock
  `+28800s`, exact `session_bars` close timestamps preserved, 37-instrument specs, fold-causal two-level
  panel balance weights (`w_corr * w_len(c, year)`), zero-stitching specific-contract replay audit, and
  A-share ETF `T+1` long-only cross-asset probe.
- Default Step A training window stays locked at `2025` (Constitution Iron Rule 8) unless
  explicitly overridden via `train_start_year < 2025` + `allow_pre2025_train=True`; Step A
  ALWAYS hard-blocks `>= 2026-01-01`.
- Clock-free research core: circular-shift permutation runs purely on bar-sequence fractional
  rolling (zero exchange-calendar slicing), `has_price_limits=False` cleanly skips limit-board
  logic on global markets, and D-75 major-break risk control degrades safely to `(inf, 0)` on
  unregistered domestic/global symbols.
- Exact algebraic long/short mirror symmetry (< 1e-11) for ALL feature families `A..E`
  (including `ma_ribbon_order`, Soft-Mode TPO/POC, and HTF swing stepping), dual backends
  (`logistic` linear vs `hgb` nonlinear tree), and deterministic paired subsampling.
- Three-stage verification workflow: Step A (Walk-Forward + SHA256 Freeze) -> Zero-Shot OOB
  (unseen domestic & global markets + quintile monotonicity) -> One-Shot Step B (2025/2026 exam).
"""
from __future__ import annotations

__version__ = "5.8.5"
