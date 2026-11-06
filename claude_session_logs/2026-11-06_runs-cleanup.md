# 2026-11-06 — Cleanup of Claude's runs in `e08_backtest/runs/`

## What ZPJ asked
- Look at Claude's runs from the last few days and delete the ones that aren't useful anymore.
- Keep the student-learning run and the HTML pages, which will go into the workbench later.
- Merge the READMEs and other write-ups into one record.
- Delete **only Claude folders** (`_claude`). Other agents' folders are not touched.

## Done
- **One summary record:** `e08_backtest/notes/claude_runs_summary_2026-11-04_to_06.md`
  - the top lessons
  - what is kept and why
  - the sample-study results (34 / 36 / 37)
  - every archived run's conclusion and key numbers
- **20 Claude folders deleted from `runs/`, no backup (ZPJ's decision):**
  - 07–19, 26, 27, 30, 31, 32_induced, 35_trend_quality_env, 36_sample_higher_tf_context
  - At first they were packed into a tar.gz. ZPJ then said no backup was needed, so the archive was deleted too.
  - They were never in git. The summary record is the only copy of their results. Run 07 alone is still in git under its old name (commit `30aed7a`).
- **Kept, 10 Claude folders:**
  - 20 students: `kit.py` is used by every later run
  - 23 + 25 + 28: code libraries. Exit A is in 23, exits C/D1/E are in 25, and 24's `make_data.py` loads 28.
  - HTML runs: 24, 29, 37, 38
  - 34 (MA summary ZPJ confirmed) and 39 (aesthetic labels, latest)
  - Checked: none of the kept runs imports a removed run. Nothing outside `runs/` uses a Claude run; `live_monitor_v2` only reads run 06, which belongs to another agent.
- `e08_backtest/README.md` updated:
  - removed 18 rows
  - added rows 34 / 37 / 38 / 39 and one "archived" row
  - added a pointer to the summary at the top of 历次回测

## HTML to bring into the workbench later
- 24: `入场解剖台.html`, `entry_anatomy.html`, `ma20_slope.html`
- 29: `k_templates.html`
- 37: `process_types.html`
- 38: `label_b.html`, `label_batch2.html`

## Next step
- No research step decided today; ZPJ was tired. The direction locked earlier today still stands: no backtests, study samples with whole-shape + co-movement ("动态关系变化").
