# 2026-11-06 — Claude's read of the antigravity audit + run 42

**What ZPJ asked:** read `shotcut/conversations/2026-11-06_回测审计6大Bug修复与单变量消融基准_01.md` ("I think it's very right — what do you think?"). Read-only. Checked against `e08_backtest/runs/2026-11-06_42_六大Bug修复与单变量消融基准_antigravity/` (`run.py` + `ablation_results.json`). Nothing was run or changed.

## Verdict: method right, headline conclusion over-claimed
**Agree with:**
- Bug 1 (`or probe_wick` bundling). Run 40 also flagged M4/M6 changing two things at once.
- Bug 4 (unbounded `touch_ma`). Fits run 40's "trigger is very loose".
- The single-variable ablation ladder, the 4 mandatory baselines, the sideways-regime idea, and exit plans A/B/C.

**Disagree / caveats (numbers from `ablation_results.json`):**
1. **The 15-symbol table has no random baseline.** `universe_modes` = S0, S1, S3, S4A, S4B, S5 (no B0, no S2). So "S4B proven real alpha across 15 symbols" has no same-env random comparison.
2. **Only the winning pairs were highlighted.** S4B, 15-symbol mean PF / profitable symbols:
   - 1d->60m 1.48 / 13
   - 120m->30m 1.41 / 12
   - 120m->10m 1.24 / **9**
   - 60m->15m 1.19 / **8**

   Palm index S4B by pair:
   - Strong: 120m->10m 2.09, 15m->5m 1.79, 1d->60m 1.44, 120m->30m 1.29, 30m->5m 1.26
   - Weak or losing: 60m->10m 1.19, 120m->15m 1.04, **60m->15m 0.89, 30m->10m 0.91**

   Not timeframe-invariant yet.
3. **Fails ZPJ's job #1 (small structural stop): S4B has the BIGGEST stop in every pair.**
   - Palm index: 1d->60m 75.7 vs S0 60.4 pts; 120m->30m 50.2 vs 34.8; 15m->5m 18.3 vs 14.9.
   - 15-symbol average in ticks: S4B 67 / 48 / 33 / 42 vs S0 55 / 40 / 30 / 34.
   - The smallest stop is always S4A (pure wick).
   - Same pattern as run 40's M5: waiting for a breakout body puts the stop at that bar's far end.
4. **Tiny samples quoted as wins.** DCE.p2701 1d->60m S4B has **6 trades** (PF 4.52 / 13.89); most p2701 S4B cells have 20–38 trades. The palm index has 54–115.
5. **Mainly good news: the tradable contract confirms the run-40 suspicion (index smoothing).**
   - DCE.p2701: B0 random PF 0.88–1.07, and flips are mostly < 1 (S3/S4A/S5 flips 0.58–0.98).
   - KQ.i index: flips are often > 1 (S3 1d->60m flip 1.59, S5 1.55, S4B 15m->5m flip 0.97 vs B0 1.06).
   - So "random / flip also profits" is largely an artifact of the weighted index. **Tradable contracts are the more honest test bed.**
6. **Reporting / code nits:**
   - B0's `flip_pf` is just copied from its own PF (`ov_avg["flip_pf"] = ov_avg["pf"]`, line 409). Not a real flip.
   - `sl_intrabar_retrace` exits at the **next bar's open**, not at the new stop price. That is a relabel; the PnL is about the same as run 38.
   - Sweet-spot bound: the docstring says −0.2, the code uses −0.3.
   - Thresholds (sweet spot −0.3..1.2, accel 1.2, bounded 0.5 ATR, converge 0.8 ATR) are hand-set and in-sample.
7. **Bug 6 ("flip test was 100% long") concerns the other conversation (db5f5eb7), not run 40.** Run 40 flipped with explicit `side = -side0`, so its index flip PF ≈ 1.10 is real, and run 42's p2701 numbers agree with it.
8. **Exit plan B** ("circle the uncomfortable zones"): ZPJ already has exit samples, `STR-V2-0013 危险K` (82 files) and `0014 均线离场` (44 files). Use them before asking for new drawings.

## Suggested next steps (not started; ZPJ decides)
1. Add B0 (≥20 seeds) and a "random micro bar inside the S3 base" baseline to the universe table, and report all pairs.
2. Put main tests on tradable main contracts (p2701 first, then other curated contracts) rather than KQ.i.
3. S4B's stop: test the stop at the sync-turn trough / bar midpoint instead of the breakout bar's far end. Or combine: S4B as the "setup", S4A-style wick as the small-stop "trigger".
4. Exit research (plan A, MFE anatomy) should start from the 0013/0014 exit samples.
