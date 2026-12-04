"""Self-Learning Quant Research Engine (v5.5 Architecture — Read-Only Warmup + Family E Macro Vision).

Strict design invariants:
- Pure OHLC causal inputs, log-price geometry scaled by slow robust log volatility.
- Authorized Read-Only Warmup Prefix (`warmup_bars <= 700`): restores full `MA(3..600)` and
  macro windows (`W=160/240/480`) across ALL timeframes (`5m..60m`) while physically locking
  ALL labels, uniqueness weights, walk-forward folds, preprocessor quantiles, and evaluation
  metrics strictly inside `series.eval_window_mask` (zero pre-eval leakage).
- Exact algebraic long/short mirror symmetry (< 1e-11) for ALL feature families `A..E` (including
  log-domain softmax Soft-Mode TPO/POC and dimensionless-tolerance HTF swing stepping) and gross
  log-space barriers/returns under `P' = anchor^2 / P`, plus exact same-bar long/short cost symmetry.
- Exact discrete-time competing-risks likelihood with constant predictable per-episode weight
  and horizon-aligned intercept-enabled timeout residual regression (`newton-cg`, `tol=1e-12`).
- Zero look-ahead across session-clamped `close_ts`, trading-day-aware signed limit locks,
  intra-bar sub-bar limit deferral, per-horizon independent cooldown `hold_bars_by_h`,
  per-symbol causal volatility percentiles, and shared-trading-day circular-shift permutations.
- Three-stage data isolation (`2025` / `2026 < 2027-01-01` / pinned `data_cutoff`) with
  SHA256-verified frozen Step A serialization before one-shot Step B 2026 exam.
- Forward ledger diagnostics strictly read-only on `is_forward=True` records >= `min_freeze_ts`
  with explicit `open`/`close` timestamp anchor (zero ambiguous fallback).
"""
from __future__ import annotations

__version__ = "5.5.0"
