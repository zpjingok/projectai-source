# 2026-11-06 — Re-check of run 38 (多MA动态联动, 15 Tianqin indices × 4 pairs × 4 modes)

**What ZPJ asked:** re-run `e08_backtest/runs/2026-11-06_38_多MA动态联动_15品种指数全检验/` and verify the results. Do not change shared code or anything in that folder. Report bugs and logic problems.

## Where things are
- New folder `e08_backtest/runs/2026-11-06_40_run38_reverify_claude/`: `reverify.py`, `summarize.py`, `summary.txt` (all tables), `check_labels.py`, `reverify_results.json`, `README.md` (full report in Chinese).
- Run 38 folder untouched: sha of its 3 files matches before and after; no `__pycache__` was written.
- Shared index `e08_backtest/README.md` and `notes/claude_runs_summary…` were **not** updated (ZPJ said don't touch). Add run 40 there if ZPJ wants.

## Verdict
1. **Reproduces.**
   - README table = sums of its own JSON (16/16 rows).
   - Re-run: 174/240 combos identical. 66 drift by ≤1 trade and ≤0.02 PF, because the live cache (`runtime/state/tianqin-live-market`, a rolling ~8000-bar window) updated after the run.
   - Line-by-line twin = original function 240/240.
2. **The run-33 bugs are fixed:** fill at the open on a gap, `tick_size` stop buffer, the risk floor moves the stop. Mapping is causal (bar time = bucket start, 0 straddles).
3. **Main logic problems:**
   - Random micro bar inside the same env macro bar (same stop/exit) makes as much as or more than every trigger. Random PF 1.14–1.17 / avg R +0.125–0.149. Best signal: M5 at PF 1.11–1.18 / avg R +0.08–0.12.
   - Flipping direction still pays: M5 flip mean PF ≈1.10 in 3 of 4 pairs, 12/15 symbols profitable. So the profit mostly comes from the **exit shape** on this data, not from direction. Suspect (untested): the KQ.i weighted index is smoother than tradable contracts.
   - M5's "convergence" gate passes 83–90% of candidates, so it barely filters. M5 ≈ MA3+MA5 sync turn + breakout candle.
   - "M5 cuts 50% of trades = noise filter" is not proven. Vs randomly thinning M0 to the same count, M5 sits at the 0.84 / 0.95 / 0.23 / 0.94 percentile. M4/M6 are *worse* than random thinning on 60m->15m and 60m->10m.
   - M4 changes two things at once. Ablation: M0 trigger + macro curvature filter scores ≤ M0 in all 4 pairs. The curvature layer adds nothing measurable.
   - Highlights are cherry-picked from 240 numbers.
     - 焦煤 60m->10m M5 1.21, CI [0.86, 1.59]: "扭亏为盈" not shown.
     - Holding up better: lc 30m->5m M6 1.93 [1.51, 2.47], lh 60m->15m M5 1.53 [1.15, 1.93], SH 60m->10m M5 1.45 [1.13, 1.87].
   - "Fewer gap stops" just means fewer trades. Gap rate per trade is the same (13.1% M0 vs 13.1% M4).
   - README says tick_size costs (slippage/fees) were applied. They weren't: zero cost. Median avg pnl per trade = 0.3–2.9 ticks.
   - ~~Overlap (up to 5–6 positions open at once) as a problem~~ — **withdrawn: ZPJ allows several positions at once on purpose (2026-11-06).** Only the stats note stays: correlated trades → use block / event bootstrap for CIs.
   - Data windows differ per TF: 5m ≈ 5–7 months, 30m ≈ 2–3 years.
   - SHFE.sn is not in curated (live cache only).
   - Folder number 38 collides with `38_b_type_dynamics_claude`.

## Proposed next steps (not started, need ZPJ's OK)
1. Make same-env random entry (≥20 seeds) + flip-side the standard baselines for any new trigger.
2. Re-run the same logic on a tradable main contract (e.g. `DCE.p2701` in curated) vs the KQ.i index. Checks whether "flip also profits" is an index-smoothing artifact.
3. A real convergence gate (percentile of its own history + how many bars it lasted); block / event bootstrap CIs (keep overlapping positions); the same date window across pairs.

## Decision locked (ZPJ 2026-11-06)
- Holding several positions at once is allowed. Don't propose one-position-at-a-time. Saved to memory `overlap-positions-allowed`.
- **Architecture (ZPJ restated):** the signal engine only finds high-payoff ignition points objectively. Money management = outer **Portfolio Layer**.
  - Why overlap matters: in a big trend, once the earlier trade is at breakeven and the small TF prints another solid good-K start, that is a valid add-on / re-entry.
  - A one-position lock would kill trend compounding and can miss the whole move if the first trade exits early.
- **How a trigger is judged (ZPJ, final word).** Not "beats random = alpha". An entry's job is:
  1. get on with a small, clear structural stop (e.g. 10–15 pts);
  2. cut trade frequency / filter chop.

  Plus the whole system stays profitable after slippage + fees. Random/flip baselines = attribution + bug check only. Memory `baseline-framing` updated.
- **Scored on ZPJ's two jobs** (from run 40 data):
  - Avg stop in ATR — M0 0.88–1.04, M4 0.75–0.90, M5 **1.29–1.41**, M6 0.82–0.97.
  - **M5's stop is bigger than M0's in 15/15 symbols, every pair** (it waits for a big breakout body; the stop sits at that bar's far end). Palm oil 60m->15m: M0 24.8 pts, M4 21.1, M5 35.3, M6 22.8.
  - So M5 passes job 2 (−50% trades) and fails job 1. M4 has the smallest stop.
  - Not yet measured: random's stop size, and net after costs (needs ZPJ's slippage + fee ticks per symbol).
- Open, Portfolio-Layer question (not started): the current code re-enters 6 bars after the last *entry*, whatever state the earlier trade is in. ZPJ's rule is "add once the earlier one is risk-free". The two could be compared later.
