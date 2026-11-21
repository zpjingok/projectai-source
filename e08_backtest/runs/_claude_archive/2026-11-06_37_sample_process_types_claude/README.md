# Run 37 — Study 2: the process before ZPJ's entries, and setup types (not a backtest)

ZPJ 2026-11-06: "no more backtests, study the samples."
- Each STR-V2-0012 entry (279 usable, 196 moves) becomes the 40-bar timeline before the drawn bar. It is direction-flipped, in u, with 6 series: close−MA20, dip−MA20, fan width, short fan, long fan, MA20 slope.
- The types come from the bars **before** the drawn bar only, via k-means.
- Background = 20k ordinary in-trend bars from the same charts and directions.

- `study.py` → `results.json`, `REPORT.md` (Chinese) and **`process_types.html`** (offline, bilingual, system fonts, no network). Candles are drawn only up to the drawn bar. About 20 s.
  `cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B -W ignore e08_backtest/runs/2026-11-06_37_sample_process_types_claude/study.py`
- Silhouette k=2..6: 0.21 / 0.19 / 0.16 / 0.17 / 0.16 → k = 3 (best of 3..6). The types are real tendencies, but they blend into each other.
