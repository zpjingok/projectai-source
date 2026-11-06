# 2026-11-06 — Run 39: ZPJ's daily aesthetic labels studied (not a backtest)

## Why
- ZPJ: the workbench's 每日审美复核 is the same job as our sample studies.
- His refinement: numbers are fine, but study their **dynamic change and how they relate over time** (动态关系变化), never one number / one indicator. "你先研究一下吧."
- See the ⭐ lesson in `2026-11-06_studies-1-2-samples.md`.

## Setup
- Folder `e08_backtest/runs/2026-11-06_39_aesthetic_dynamics_claude/` (`study.py`, `REPORT.md`, `results.json`, `README.md`). About 50 s.
- Labels: `strategy-research-v2/AES-审美复核/labels.jsonl`, **read-only**. 2318 events → 1967 current (1087 like / 879 dislike / 1 unsure; undo handled by target_event_id).
  - **1536 usable** (830 like / 706 dislike).
  - 430 skipped: the judged bar is no longer in today's data window, or too early.
  - Queue sources: similar 376, boundary 349, drawing 267, top_score 260, random 258, explore 26.
- Three views of each chart:
  - BASE = the 17 numbers the workbench stores with each candidate (S-line pre/pullback/recovery length, pullback depth, cross recent / bars ago, trend count / order / slope / straightness / accel / age, close−slow…)
  - SHAPE = 40-bar trajectories of MA5..60 slopes, neighbour gaps, close−MA20
  - REL = Claude's hand-built relationships (lead/lag of slopes, slope match, turn order, gap speed / acceleration, turn ages)
- Time-ordered test: train on earlier labels, test on later ones. Ridge logistic + kNN.

## Results (AUC on later, unseen labels)
| View | 70/30 (test after 10-25, 461 labels, 90% like) | 50/50 (test after 10-21, 768 labels, 73% like) |
|---|---|---|
| BASE workbench numbers | **0.81** | **0.85** |
| SHAPE 40-bar shape | **0.82** | **0.84** |
| REL Claude's relationships | 0.62 | 0.68 |
| kNN "most similar 25 charts vote" | 0.77 | 0.75 |
| all combined | 0.79 | 0.84 |

- Per TF group (70/30): BASE 1m–3m 0.95, 5m–15m 0.80, 30m–240m 0.81, 1d+ 0.60; SHAPE 0.92 / 0.87 / 0.76 / 0.81.
- **Reading:**
  1. His "均线像 / 不像" judgment **can be learned**: ~0.8+ on labels made later. The 2026-11-06 failure on 45 marks was mostly **too few labels** (plus a different question: the 45 marks were about entry timing).
  2. The workbench's "numbers" are already **process numbers** (how long the pullback lasted, how long the recovery, how many bars since the cross, trend age, straightness). They describe the dynamic, which is why they work. → Refines the ⭐ lesson: the trap was single snapshot numbers mined from a few charts, not numbers as such.
  3. Claude's hand-built relationship set (REL) was weak (0.62–0.68). It needs work before it adds anything.
  4. The scorer's in-sample 0.782 accuracy is roughly confirmed out-of-sample (AUC ~0.81–0.85).
- **Dislike reasons vs liked charts (descriptive, all data):**
  - Liked charts show a **turn cascade** (medians): MA20 turned with the trade ~23 bars ago, MA10 ~9 bars ago, MA5 ~2 bars ago, and MA35 steeper than MA60 with their gap widening (+0.13u / 5 bars). Plain words: the slow MAs keep fanning; a pullback happened; then the fast MAs re-turned in order 5 → 10.
  - 恢复未确认 (251): MA5 / MA10 have **not turned back yet** (turn age 40 = none; AUC 0.75 / 0.69); MA5 not steeper than MA10.
  - 调整太短 (50): MA5 never turned against (turned 31 bars ago vs 2; AUC 0.81) → no real pullback; slow MAs move in lockstep.
  - 调整太深 (60): MA20 hasn't turned back (AUC 0.70); MA35 flatter than MA60, and MA35−MA60 not widening (AUC 0.34).
  - 均线缠绕 (177): MA20 and MA35 slopes out of sync (match 0.54 vs 0.68); MA35−MA60 not widening.
  - 背景趋势不足 (148): MA10−MA20 and MA20−MA35 gaps are widening now from small (young / no established trend), whereas liked charts are contracting slightly (a pullback inside an established trend).
- Caveat: these are about the **look** (像/不像), not about profit. Runs 23–32 found that recognising his look did not by itself beat random entries in the trend.

## ZPJ (same day): replay labeling page — **not needed for now.** Not built; don't re-propose unless he asks.

## Next step (proposed; replay part declined by ZPJ for now)
- Two-stage model of his process:
  1. **Watch state** = the aesthetic "像". Already learnable at ~0.8+.
  2. **Entry timing** inside a watch state, his "边走边看": his 45 marks' reasons were mostly timing. Needs his corrected entry bars → replay labeling.
- Optional: a page of liked vs each dislike reason with real charts, so he can confirm the "turn cascade" reading. Charts only, no math plots.
