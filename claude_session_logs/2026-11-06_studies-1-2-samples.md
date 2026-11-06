# 2026-11-06 — Sample studies 1 & 2 (no backtests — ZPJ's decision)

## ⭐ LESSON LOCKED (ZPJ asked to record it) — why we kept going round in circles (怪圈) for days
- **ZPJ's eye reads the whole MA shape and how it evolves over a stretch of bars.** It does not read one number at the entry bar.
- What Claude kept doing (runs 23–38): turning each idea into a single snapshot number (MA20 slope, gap, wick, distance…), or a yes/no rule built from such numbers. Then it picked the "best" ones from a few dozen charts, tested them, and they failed on fresh charts. Repeat.
- Proof on 2026-11-06:
  - every single-number predictor picked from 25 marks failed on 20 fresh marks (AUC 0.32–0.43);
  - the whole-shape **type** (run 37) separated his verdicts: A 6/7 good, C 1/6 good.
- ZPJ: "当然了… 难怪我们这两天一直感觉在一个怪圈里打转".
- **ZPJ's refinement (same day): "动态关系变化"** = the issue isn't using numbers; it's using ONE number, ONE indicator.
  - Study how the numbers **change over time and relative to each other** (数字与数字之间的变数关系). Examples:
    - MA10's slope turning before MA20's, and by how many bars (lead / lag);
    - the MA20−MA35 gap closing faster or slower;
    - how these co-move.
- **From now on:**
  - describe his eye with whole-window shapes and how they evolve: types, similarity to his labeled charts, trajectories, and the co-movement of quantities (lead/lag, relative speed, turn order);
  - no "best of N numbers" mined from a few dozen marks;
  - ask him only for verdicts and his own words on charts.

## Locked by ZPJ today
- **No more backtests for now.** Study the samples properly.
- **Drawing one move on several TFs is intentional:** capital split into ~100 parts, and any TF where the conditions hold can be traded. It also gives more samples.
  - → Every TF sample is its own setup. Stats are also event-weighted (event = product + direction + 6-hour window).
  - 0012: 288 samples = 204 events; 34 events drawn on >1 TF.
- Approved: Study 1 (higher-TF context), Study 2 (pre-entry process / types), Study 3 (lookalikes he didn't draw, he labels them).

## Study 1 — run 36 `e08_backtest/runs/2026-11-06_36_sample_higher_tf_context_claude/`
- Method: for each 0012 sample < 1d, read 30m/60m/120m/1d at the same moment (last fully closed higher bar only). Compare with ordinary bars of the same small chart + direction.
- **Result: the bigger chart is NOT an extra filter in ZPJ's small-TF picks.**
  - 5m–15m samples: the higher TF is in plain trend 55–57% (event-weighted 49–54%), vs 44% for ordinary bars and 55–64% for the small chart's own in-trend bars → no extra alignment.
  - ~45% of 5m–15m entries are drawn while 30m/60m/120m is not in a plain trend.
  - 1d trend share ≈ background (40–50%).
  - Higher-TF structure (order, MA20/35 slope, width, long fan) ≈ ordinary (42–51 percentile).
  - Price vs higher MA5/10 is high (72–74), mostly the small push bar itself.
  - 30m–240m samples look a bit more aligned with 120m (73% in trend vs 78% for in-trend bars → still ≈ background).
- → My hypothesis "small-TF trend comes from a bigger chart" (run 35 note) is **not supported by his samples**. He judges the small chart on its own. The small-TF signal must be in the small chart's own process → Study 2.

## Study 2 — run 37 `e08_backtest/runs/2026-11-06_37_sample_process_types_claude/`
- **Page for ZPJ:** `process_types.html` (offline, bilingual, double-click to open). It shows types, median timelines vs ordinary trend bars, and 6 typical charts per type, drawn only up to the entry bar.
- Method:
  - 40 bars before each entry, 6 series in u (close−MA20, dip−MA20, fan width, short fan, long fan, MA20 slope).
  - Clustered on bars before the drawn one only (k-means).
  - Silhouette k=2..6: 0.21/0.19/0.16/0.17/0.16 → k=3. **The types blend into each other** (tendencies, not sharp boxes).
- Three types (279 samples / 196 moves):
  - **A — young trend, first pullback** (139 / 96; all TFs, 1d+ 43):
    - 20 bars ago MA20 ≈ MA60 (long fan −0.1u), MA20 flat → now rising (+0.11u/bar).
    - Fan narrow (2.0u vs ordinary 2.7u) and opening.
    - The dip went through MA20 (−0.8u); the earlier push was smaller (+2.8u vs +3.5u).
  - **B — mature trend, deep pullback, MA20 flattened** (86 / 60):
    - Fan was wide (3.3u), now contracted to 2.1u.
    - MA20 slope +0.13 → **0.00**; the dip went deep through MA20 (−1.7u); MA5 sits on MA20 (short fan ≈ 0).
    - Long fan held (+1.8u ≈ ordinary).
  - **C — strong accelerating trend, shallow touch of MA20** (54 / 41; few 1d):
    - Fan opening fast (2.7 → 4.7u), long fan 1.3 → 3.4u, MA20 steep (+0.16~0.19u/bar).
    - The dip came just to MA20 (0.0u).
- Fits earlier work: A ≈ E2 "young fan" + ZPJ "扇子没拉开"; B ≈ E2 "short fan squeezes, long fan holds" (time pullback); C ≈ E3 "pullback kisses MA20".
- ⚠️ Question for ZPJ: B has MA20 gone flat. On 2026-11-05 he called "MA10 flat too long → MA20 flattens" a bad evolution (劣性演变), yet B is 86 of his picks. What makes these OK? Maybe the long fan holds, or the dip already went deep.

## ZPJ reply (same day)
- Study 1 confirmed: **each TF is judged on its own.** In a very good move, several TFs show good MA dynamic changes at the same time. That's why the same move appears on several TFs.
- On the Type-B question he asked "is this in the html? which ones do you mean?" → the page didn't show it.
  - Fixed: Type B now has a question box, and every chart caption shows "MA20 slope on the bar before + dip depth vs MA20".
- Type B facts (86 samples):
  - MA20 slope on the bar before: median 0.00u/bar; 66% ≤ +0.03, 49% slightly against the trade.
  - The dip went >1u through MA20 in 86% (median −1.69u).
- The 6 Type B example charts:

  | Sample | Chart | Time | MA20 slope (u/bar) | Dip vs MA20 |
  |---|---|---|---|---|
  | S-0116 | sp 4d | 2026-10-07 | −0.01 | −1.9u |
  | S-0105 | sc 3m | 2026-10-16 11:18 | +0.02 | −1.5u |
  | S-0152 | lc 30m | 2026-10-09 14:30 | +0.01 | −2.7u |
  | S-0182 | br 30m | 2026-09-29 21:00 | −0.08 | −1.8u |
  | S-0073 | p2701 60m | 2026-09-17 13:00 | −0.08 | −2.4u |
  | S-0243 | sp 5d | 2026-09-19 | −0.01 | −1.4u |

- Claude's guess (untested): his "劣性演变" = MA10 flat for a long time **while price stays high above MA20** (the 11-05 "stall above MA20" cases). In Type B the price already dipped deep, so MA20 flattening there is the pullback itself, not a stall.

## ZPJ on the 6 Type B charts (saved: `runs/2026-11-06_37_…/zpj_feedback_20261106.json`)
Note: 5 of 6 are shorts (B overall: 55 short / 31 long). ZPJ speaks in chart terms (down = with the short).

| Sample | Verdict | His words (short) |
|---|---|---|
| S-0182 br 30m long | ❌ not good | MA20↔MA35 relation trending badly |
| S-0116 sp 4d short | ✅ good | MA20 started turning (with the trade), **and MA35 too** |
| S-0105 sc 3m short | ⚠️ doubtful | picked because MA10 sloped down hard, but MA20 didn't follow → looks like chasing, easy to get stopped; bet that MA10 drags MA20 down |
| S-0152 lc 30m short | ⚠️ doubtful | same as S-0105 |
| S-0073 p2701 60m short | ⚠️ doubtful | same as S-0105 |
| S-0243 sp 5d short | ✅ good | long upper wick + price in the MA35–MA60 "vacuum" + MA60 slope accelerating down + MA20 turning down + MA20 barely pulled up during the bounce + last bar a bit far from MA20 (further drop would drag MA20 into a turn) |

- → Answer to the B question: B isn't "OK despite MA20 flat". ZPJ reads the flat MA20 as **the turning point** (MA20 curling back toward the trade), and the good ones have **MA35 (and MA60) turning too**. Doubtful when only MA10 is steep and MA20 hasn't followed.
- 4 of 6 B examples he calls not good / doubtful → B mixes good and weaker entries.
- New phenomena to formalize (Claude, phenomenon → math, not yet measured):
  1. **MA20 turn:** MA20 slope changing sign toward the trade (2nd derivative / curvature), and **MA20+MA35(+MA60) turning together** (multi-MA sync turn, first-class per CLAUDE.md).
  2. **"MA10 drags MA20" (lead–lag):**
     - MA10 slope strong with the trade while MA20 still flat.
     - Known at t by **zero-velocity extrapolation** (E1 tool): MA20's next change = (new close − close 20 bars ago)/20. So "if price just holds here, does MA20 turn within N bars?" is plain arithmetic, no look-ahead.
     - This is ZPJ's "继续跌会把 MA20 往下拽".
  3. **MA20 resilience during the counter-move:** how much MA20 got pulled against the trade ÷ how far price moved against ("MA20 被拉动的程度不高").
  4. **MA35–MA60 vacuum:** price between MA35 and MA60 with a wide gap between them.
  5. **MA60 slope accelerating with the trade.**
  6. Rejection wick on the push bar (long upper wick for a short).
  7. Distance from MA20 at entry ("有点远" = noted as a mild risk).
- Asked ZPJ: what does a "good" MA20↔MA35 relation look like (S-0182)?

## ZPJ (same day) — locked
- "What does a good MA20↔MA35 relation look like?" → **not fixed.** It's a dynamic relationship; Claude must induce it. He can only draw what feels right, sometimes in hindsight; Claude summarises, then backtests later. (memory `zpj-draws-claude-induces`)
- Types A/B/C all look like nice trends to him. He'd put such states **on the watch list** and decide the entry as the move develops (边走边看) → model his process as watch state → entry.
- "ok go" on: measure the phenomena on all 279 samples, check good vs doubtful, then about 20 more B charts to label.

## Run 38 `e08_backtest/runs/2026-11-06_38_b_type_dynamics_claude/` — measured (not a backtest)
- Type B vs ordinary trend bars (percentiles):
  - MA20−MA35 gap **narrow (33) and shrinking (33)**: MA20 sagging toward MA35.
  - MA10 runs ahead of MA20 (60).
  - Zero-velocity drag of MA20 = 50 (ordinary): if price just holds, MA20 is not yet assured to move with the trade.
  - By contrast A = 75 and C = 74 (MA20 keeps going with the trade if price just holds).
- Type A: MA20+MA35 turning together (68), MA20−MA35 widening (71), long fan narrow (MA35−MA60 18), close still above MA35 (vacuum position 12).
- Type C: MA20−MA35 wide (83), MA35−MA60 wide (73).
- **ZPJ's 6 judged B charts (n tiny — direction only):** three quantities line up with his words:

  | Quantity (percentile) | Doubtful / not good (4) | Good (2) | His words |
  |---|---|---|---|
  | MA10 ahead of MA20 | 66 / 88 / 82 / 84 | 56 / 35 | "MA10 steep, MA20 didn't follow" |
  | Counter wick on the push bar | 10–32 | 65 / 99 | "long upper wick" |
  | Close vs MA20 (+ = already pushed past) | 53–80 (+0.7~+2.0u) | 38 / 23 (+0.1 / −1.2u) | "chasing" |

  - Zero-velocity drag: doubtful higher (35–62) vs good (28 / 23). The good ones are entered **before** MA20 is dragged: early, with rejection. The doubtful ones come **after** MA10 has already run (late / chasing).
- Labeling page for ZPJ: `runs/2026-11-06_38_…/label_b.html`, 20 Type-B charts.
  - By TF: 5m–15m 7, 30m–240m 6, 1d+ 7.
  - Charts end at the drawn bar, no numbers; Copy button → paste into chat.

## ZPJ marked 19 of the 20 label_b charts (S-0024 skipped) — `runs/2026-11-06_38_…/zpj_labels_20261106.json`
- 12 good / 3 doubtful / 4 bad. With the first 6: **25 marks = 14 good / 11 doubtful-or-bad.**
- His reasons (new phenomena, in his words):
  - S-0034 bad: should wait for **MA5 to turn**.
  - S-0141 / S-0215 doubtful: **MA20 turning the right way but MA10 still the other way** (MA10/MA20 disagree on the small level).
  - S-0288 doubtful: needs a bigger TF, or MA120 on this TF.
  - S-0296 good but "胜率一般不高，边走边看": the last bar already pulls MA20; good if what follows drags MA20 and MA10 further.
  - S-0228 bad: **momentum already released too much**, although it did turn MA20.
  - S-0144 bad: trend OK but (1) push bar too big = energy used up, (2) upper wick (trade-side wick), (3) already ran many bars past the prior high. He'd wait for MA5/10/20(+35) to form a fresh fan.
  - S-0171 bad: **pullback too deep** before the rise → keep watching (but admits such moves sometimes run without giving a pullback).
- **Honest check (`labels_check.py`)**: the 3 hints I read off the first 6 (stated before these marks) were tested on the 19 new marks → **none held** (AUC 0.48 / 0.30 reversed / 0.51). ~~"good = MA10 not ahead / long counter wick / not far past MA20"~~ → **abandoned** (noise from 6 charts).
- Exploratory on all 25 (23 quantities tried; with n=25 the AUC SE is ≈0.11, and the best of 23 noise AUCs would be ≈0.70 → **candidates only**):
  - **MA20−MA35 gap at entry: AUC 0.77** (good median +0.80u vs not +0.23u). The doubtful/bad ones have MA20 sagging onto MA35. Fits his S-0182 "MA20/MA35 relation bad" and Type B's narrowing MA20−MA35.
  - Pullback low vs MA60: AUC 0.64 (good +0.65u vs not +0.19u). Fits S-0171 / S-0288 "too deep".
  - His other words didn't separate on these 25: MA10/MA20 agreement, MA5 turned, body size, trade-side wick, "released".
- Next: confirm or kill the two candidates on **fresh** marks (not these 25) → another labeling batch.

## Batch 2 (ZPJ "go 再试试看") — waiting for his marks
- Page: `e08_backtest/runs/2026-11-06_38_b_type_dynamics_claude/label_batch2.html`. Hidden values: `batch2_set.json`. Builder: `label_batch2.py`.
- 20 fresh entries: types A 7 / B 7 / C 6. None of the 25 already marked, and no move already marked.
  - Inside each type, half from the top third of the MA20−MA35 gap, half from the bottom third. Order shuffled, no numbers shown.
- **Prediction written before marking:** good entries have the larger MA20−MA35 gap.
  - **Claude's proposed reading: "holds" if AUC ≥ 0.65 on batch 2.** Told to ZPJ as a proposal he can change.
  - The pullback-vs-MA60 candidate is reported alongside.
- **ZPJ (while batch 2 was out): study the PROCESS of MA20 closing in on MA35.** Sometimes the closing-in is OK, sometimes it's the bad kind (劣性), like his S-0182.
  - → `runs/2026-11-06_38_…/convergence.py` → `convergence.json`. Gap g = MA20−MA35 (direction-adjusted, u):
    - gap_now, gap_speed (5 bars), gap_brake (is the closing-in slowing?)
    - ma35_push (MA35 slope over 10 bars), ma20_low (lowest MA20 slope over 10 bars)
    - gap_hold5 (if price just holds, does the gap re-open? arithmetic at t)
    - p35_min (did price break MA35?), gap_min (smallest gap over 20 bars)
  - ~~Claude's first guess: benign = closing-in slowing / re-opens if price holds~~ → **wrong on the 25 design marks** (gap_brake AUC 0.24, gap_hold5 0.28, gap_speed 0.32 = reversed).
  - Design set says (exploratory):
    - **Good** = the gap was wide (gap_now 0.77, gap_min 0.76; never got thin), MA35 still advancing (ma35_push 0.69), and MA20 closing in fast and not slowing. A sharp fresh pullback inside a strong structure.
    - **Doubtful/bad** = the gap was already thin (MA20 lying on MA35 for a while).
  - **Prediction for batch 2, fixed before ZPJ's batch-2 marks:** good has higher gap_now, gap_min, ma35_push and lower gap_speed, gap_brake. Benign score = mean signed rank of those 5 (design AUC 0.87, inflated because it was fit on those same marks).
  - "Holds" if AUC ≥ 0.65 in the predicted direction on batch 2 (Claude's proposal).
- **Batch 2 result (`eval_batch2.py` → `eval_batch2.json`; marks in `zpj_labels_batch2_20261106.json`)**:
  - Marks: 10 good / 10 doubtful-or-bad.
  - ❌ **Every prediction fixed beforehand failed:** static MA20−MA35 gap AUC 0.38 (wide half 6/11 good vs narrow half 4/9); pullback vs MA60 0.43; the convergence descriptors 0.32–0.42; benign score 0.37.
  - → ~~MA20−MA35 gap~~ / ~~pullback vs MA60~~ / ~~convergence "wide gap + fast closing" score~~ **abandoned**: the best-of-23 picks from 25 marks were noise, as warned.
  - Also no consistency across batches for dist20 (0.37 / 0.51), drag20 (0.36 / 0.61), lead10_20 (0.32 / 0.44).
  - **What did separate: the run-37 process type.** All 45 marks: A 6/7 good, B 17/32, C 1/6.
    - C = strong accelerating trend with a wide fan. His reasons on C: 追空 / 收盘跌太多 / 等 MA20 上来 / 应该在前一根入场.
    - Fits run 34's "扇子还没拉开" (confirmed by ZPJ).
  - His bad/doubtful reasons across both batches are mostly about **timing**:
    - wait for MA5 to turn / wait for MA20 to come up / wait for MA10 to come up
    - should have entered the bar before / bar closed too far (chasing) / momentum already released / pullback too deep
  - So ~half of his own drawn entries (21 of 45) he now calls doubtful or bad. The 0012 "success" tags are not clean positives.
- Proposed next (Claude, not started): **replay labeling ("边走边看")**. Start a few bars before the drawn bar; he steps forward one bar at a time and clicks the bar he'd actually enter, or "skip". The chart never shows bars beyond the current step, so there's no hindsight. That gives his **corrected entry bar**, and drawn vs corrected teaches the timing rule — richer than good/bad with 20 charts.
- ZPJ on "the type separates, not a single number": **"当然了"** → locked direction.
  - Characterize his eye by whole-window shape (types / similarity to his labeled charts), not by snapshot thresholds.
  - Stop mining best-of-N features from a few dozen marks.
- Proposed (not started, waiting for ZPJ):
  1. **Replay labeling** (step bar by bar, click the bar he'd enter, or skip) → his corrected entry bar.
  2. **Prototype check:** does a chart's 40-bar MA shape look more like his good charts or his bad ones (nearest neighbours, leave-one-out on the 45 marks)? Cheap, no backtest.
- **ZPJ: the workbench's "每日审美复核" (daily aesthetic review) is the same thing as what we are doing now.** Claude checked (read-only):
  - Page `/aesthetic.html`; code `research-ui/aesthetic/`; data `strategy-research-v2/AES-审美复核/`.
  - The machine finds "S-line" MA candidates; ZPJ marks 均线像 / 不像 / 不确定 plus a reason.
  - **1967 current labels** (1087 like / 879 dislike) from 2026-10-13 to 11-03, 18 TFs, 21 contracts. Most dislikes have a reason: 恢复未确认 310, 均线缠绕 211, 背景趋势不足 196, 调整太深 73, 调整太短 62, 位置太晚 24.
  - Existing scorer = logistic regression on ~39 **single-number** features (v4, 2026-11-04). Accuracy 0.782 is **in-sample only**.
  - Random-sample like rate ≈ 27% (weekly report 10-19).
  - → About 40× more labels than our 45 chart marks, and the same question. Its scorer is the single-number approach (the 怪圈 lesson).
- Proposed (waiting for ZPJ's go), read-only on the workbench, own `_claude` run folder:
  1. Honest **time-ordered** out-of-sample test of the existing single-number scorer (train on earlier labels, test on later ones).
  2. **Whole-shape** approach on the same labels: the 40-bar MA trajectory → similarity to his liked vs disliked charts, plus shape types. Same split, compare with (1).
  3. Shape per dislike reason (what 恢复未确认 / 均线缠绕 / 背景趋势不足 look like over the window).
- Note: in type C even the "narrow" half has a fairly wide gap (+1.1~+1.5u), because type C is wide in general. Also report the result within each type.

## Next step
- ZPJ opens `process_types.html`: names each type, or says which one mixes things that don't belong together.
- Then **Study 3**: per type, pick ordinary bars that look like it but weren't drawn → anatomy-style page → ZPJ labels good / bad + one sentence why.
