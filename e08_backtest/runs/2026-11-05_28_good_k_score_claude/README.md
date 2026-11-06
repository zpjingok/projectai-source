# Run 28 — good K as a score (added, not AND), recognition first, then palm again

ZPJ 2026-11-05: "是不是总结的不对". Run 27's AND rule recognised only 39% of ZPJ's own 94 good-K picks
(`../2026-11-05_27_ma_story_plus_good_k_claude/recognition_check.py`). Here good K = mean percentile of
body · close location · short wick against the trend · take-back of the 2 bars before · close beyond the 5-bar extreme.

- `run.py`: part A = recognition on all 0010 samples; part B = palm index, all timeframes, same comparison as run 27.
  Re-run (about 18 s): `cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B -W ignore e08_backtest/runs/2026-11-05_28_good_k_score_claude/run.py`
- `REPORT.md` (Chinese, per timeframe), `results.json`.
