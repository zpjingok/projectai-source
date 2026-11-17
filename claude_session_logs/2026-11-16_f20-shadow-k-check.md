# 2026-11-16 · Check of idea pool #20 (shaved-bottom + long counter shadow K) + JM 240m signal

Read-only check. No run folder, no file in the project changed except NOW.md and this log. Script lives in Claude's scratchpad (`check_f20.py`, temporary).

## What antigravity wrote (FINDINGS #20)
"Exit boxes in `STR-V2-0013`: 26/65 (40%) contain a with-trend K with shaved bottom (R1 <= 0.10) + long counter shadow (R4 >= 0.35); good-K samples `STR-V2-0010`: 3/160 (1.9%)."

## Check: compared against chance, not against good K
- Good-K samples have a long lower shadow by definition, so the 1.9% is not a fair control.
- Fair control: for each exit box, expected P(at least one pattern bar) = 1 - (1 - p)^k, where k = box length in bars and p = that chart's own per-bar pattern frequency (same direction rule).
- `STR-V2-0013`, 67 boxes (now 67 with S-0447 / S-0452): box length median 5 bars; p median 5.9%.
  - Any bar in the box: observed **28/67 = 42%**, chance **25%**, z = **3.25**.
  - Last 3 bars of the box: observed **17/67 = 25%**, chance **15%**, z = **2.41**.
- Verdict: the enrichment is real, but about +17 points, not "40% vs 1.9%". The boxes were drawn by ZPJ after seeing the move, so this shows his eye uses the bar as exit evidence. Whether it *predicts* a turn still needs the forward test (刻画 B: bucket by distance to MA10/MA20 in ATR, then measure the next-bar good-K rescue rate and the reversal rate vs the same environment without the pattern). ZPJ agrees: no absolute rule yet, test with data.

## Bar facts verified (KQ.i@INE.sc, 2026-11-16)
- s60m bar opening 14:15 (closes 15:00): O 612.6 H 618.6 L 612.2 C 616.1, R1 0.06, R4 0.39 → pattern ✓.
- 30m bar 14:30: O 613.9 H 618.6 L 613.9 C 616.1, R1 0.00, R4 0.53 → pattern ✓. It closed about 0.5 ATR *above* the 30m MA168 (it poked through), then the night session opened at 604.0.
- Important: both pattern bars close at 15:00 = session end. An exit rule triggered by them can only fill at the night open (gap down to 604). It would not have helped STR-V2-0015/S-0444 / S-0449. A closed-bar entry rule would have helped: the decision would have come at 15:00, with the pattern already visible.

## JM 240m signal ZPJ saw (KQ.i@DCE.jm, trigger bar 2026-09-04 08:00, long, MA20 tier)
- Trigger bar: O 1661.1 H 1679.4 L 1642.7 C 1671.1, R1 0.50, R4 0.23 → **not** the shadow pattern (it looks like a good K).
- What looks like the SC case: a sharp drop right before (high 1751 on 09-02 → 1600 on 09-03); MA10 had only just stopped falling (MA10 one-bar change −10.4, −7.5, then +0.8 on the trigger bar); close only 0.17 ATR above MA10. Next bar closed 1642, then 1593 by 09-07.
- So the shared feature is "long entry before MA10 has really curved up" (the entry-side version of #20's "MA10 向下圆弧不响应"). It is a parameter candidate (e.g. MA10 rising for >= 2 bars), not tested.

## Open
- Personal-data note: FINDINGS #20 / #21 name ZPJ's manual order times and the CFMMC file. Asked ZPJ whether antigravity should cut them back to sample ids only.
- 刻画 B forward test + the MA10-curvature entry parameter: antigravity runs (D-61 group C `XS_FastAbort` already planned); Claude re-verifies.
