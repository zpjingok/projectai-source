"""Self-Learning Quant Research Engine (v5.8.6 Architecture — Trading-Day WRC/Hansen SPA, Matched-Coverage MA60 & OOF Contract Audit).

Strict design invariants:
- Pure OHLC causal inputs, log-price geometry scaled by slow robust log volatility.
- Authorized Read-Only Warmup Prefix (`warmup_bars <= 700`): restores full `MA(3..600)` and
  macro windows (`W=160/240/480`) across ALL timeframes (`5m..240m/1d`) while physically locking ALL labels,
  uniqueness weights, walk-forward folds, preprocessor quantiles, and evaluation metrics
  strictly inside `series.eval_window_mask` (zero pre-eval leakage).
- Read-only `tq-pro-archive` Parquet bridge (`load_tq_archive_series`): UTC s/ns -> Shanghai wall-clock
  `+28800s`, exact `session_bars` close timestamps preserved, 37-instrument specs, fold-causal two-level
  panel balance weights (`w_corr * w_len(c, year)`), zero-stitching specific-contract replay audit
  (with strict per-fold OOF bundle replay `oof_fold_windows` / `oof_fold_bundles`), and A-share ETF `T+1` probe.
- v5.8.6 Statistical Calibration: trading-day dead-zone bucketing + zero-drop micro-day merge (eliminates
  domestic Saturday 00:00-02:30 and MT4 rollover micro-days with 0 dropped trades), Studentized WRC +
  Hansen (2005) consistent SPA (`n_boot=2000`), and fold-causal matched-coverage `vs_ma60_matched` benchmark.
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

__version__ = "5.9.3"
