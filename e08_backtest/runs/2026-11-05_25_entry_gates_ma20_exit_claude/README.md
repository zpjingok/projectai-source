# Run 25 — entry gates from ZPJ's verdicts + MA20-slowing exits (palm oil index)

ZPJ 2026-11-05 "go" (B + C). Palm oil index `KQ.i@DCE.p` only, all timeframes, zero cost, in-sample.
Reads run 20 (`kit.py`, `rooms/*/score.py`) and run 23 (`run.py`: series / simulate / stats) read-only.

- `run.py`: the script. Re-run (about 11 s):
  `cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B -W ignore e08_backtest/runs/2026-11-05_25_entry_gates_ma20_exit_claude/run.py`
- `REPORT.md`: tables (Chinese), per timeframe.
- `results.json`: every number.

Gates (thresholds read off ZPJ's 10 labeled examples in run 24, not tuned here):
G1 MA20 with trend · G2 < 3 flat bars in the last 20 · G3 pullback came within 0.4u of MA20 in the last 10 bars.
Exits: A/B/C as run 23; D1 = A + MA20 speed halves from its post-entry peak; D2 = A + MA20 flat/turned;
E = initial stop only + MA20 flat/turned (hold longer).
