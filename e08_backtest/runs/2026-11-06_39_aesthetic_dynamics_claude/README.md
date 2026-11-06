# Run 39 — ZPJ's daily aesthetic labels: single numbers vs whole shape vs dynamic relationships (not a backtest)

ZPJ 2026-11-06: the workbench's daily aesthetic review (每日审美复核) is the same job as our sample studies; his eye reads "动态关系变化"; "你先研究一下吧".
- **Labels:** `strategy-research-v2/AES-审美复核/labels.jsonl`, read-only. Undone events removed, last label per candidate, one per chart/bar/direction.
  - 1536 usable (830 like / 706 dislike). 430 skipped: the judged bar is no longer in today's data window or is too early.
- **Three views of the same chart** (direction-adjusted, u, bars ≤ judged bar):
  - BASE: the 17 numbers the workbench stores per candidate.
  - SHAPE: slopes, gaps, close−MA20 over 40 bars.
  - REL: lead/lag, slope match, turn order, gap speed/acceleration, turn ages.
- **Models:** ridge logistic and kNN. **Time-ordered test:** train on earlier labels, test on later ones (70/30 and 50/50).
- `study.py` → `results.json` + `REPORT.md` (Chinese). About 50 s.
  `cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B -W ignore e08_backtest/runs/2026-11-06_39_aesthetic_dynamics_claude/study.py`

## Result (out-of-sample by time; AUC)
| View | 70/30 | 50/50 |
|---|---|---|
| BASE (workbench numbers) | 0.81 | 0.85 |
| SHAPE | 0.82 | 0.84 |
| REL (Claude's hand-built relationships) | 0.62 | 0.68 |
| kNN on SHAPE | 0.77 | 0.75 |
| combined | ~0.79–0.84 | ~0.79–0.84 |

- The workbench numbers are already **process descriptors**: S-line pullback / recovery length, bars since cross, trend age, straightness, acceleration. They recognise his like/dislike about as well as the whole 40-bar shape.
- The 70/30 test set is 90% likes, because later queues were ranked by the scorer.
- Liked charts show a **turn cascade**: MA20 turned with the trade ~23 bars ago, MA10 ~9, MA5 ~2, and the slow pair MA35/MA60 keeps fanning.
- Dislike reasons, mainly:
  - 恢复未确认: MA5/MA10 have not turned back yet.
  - 调整太短: MA5 never turned against, so there was no real pullback.
  - 调整太深: MA20 hasn't turned back, and MA35 has gone flatter than MA60.
  - 均线缠绕: MA20 and MA35 slopes out of sync, MA35−MA60 not widening.
