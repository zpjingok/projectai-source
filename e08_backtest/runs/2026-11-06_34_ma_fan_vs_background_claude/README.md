# Run 34 — ZPJ's 0012 entries in MA terms vs ordinary in-trend bars (not a backtest)

ZPJ 2026-11-06: "fan opening or steep? which MAs? — summarise it from my samples."
Source: STR-V2-0012 entry samples (279 of 291 usable; 9 too early in the data). Uses the read-only kit from
`2026-11-04_20_学生归纳入场离场_claude/kit.py`. No forward returns.

- Readings at the drawn bar (and the bar before it, fully left):
  - each MA's slope and speed-up
  - close vs each MA
  - how close the last-10-bar pullback came to each MA
  - fan order, width, opening speed
  - short / long fan
  - fan age
  - multi-MA sync turn
  - the "key MA" (the MA the pullback came closest to)
- Each reading → percentile among ordinary bars of the same dataset and direction (>10 bars from any drawn bar). It is computed against all bars (`@all`) and against in-trend bars (`@trend`, `kit.in_trend`). 50 = ordinary.
- `describe.py` → `results.json` + `REPORT.md` (Chinese, pooled + per TF group). About 23 s.
  `cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B -W ignore e08_backtest/runs/2026-11-06_34_ma_fan_vs_background_claude/describe.py`
