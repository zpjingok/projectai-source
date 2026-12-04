"""Self-Learning Quant Research Engine (v5.2 Architecture).

Strict design invariants:
- Pure OHLC causal inputs, dimensionless scaling via slow robust volatility,
  100% algebraic long/short mirror symmetry (log-reflection + symmetric double gate).
- Zero look-ahead (including session-close risk controls using order-time-known
  schedules, never peeking t_{i+1} - t_i).
- Three-stage data isolation:
  * 2016-2024 closed-book (Val_Pre2025) strictly blocked at loader level (even for warmup).
  * 2025 design & rolling calendar folds (Step A).
  * 2026 single frozen exam (Step B, requires explicit frozen manifest SHA).
- Exit self-learning strictly decoupled from entry learning.
- Forward ledger diagnostics (`forward_xray.py`) strictly read-only on `is_forward=True`
  records after freeze timestamp, physically blocking pre-2025 backfilled signals.
"""
from __future__ import annotations

__version__ = "5.2.0"
