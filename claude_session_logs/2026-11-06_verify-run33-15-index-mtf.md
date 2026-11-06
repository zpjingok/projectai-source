# 2026-11-06 — Re-check of run 33 (15 Tianqin weighted indices × 6 macro→micro pairs)

**What ZPJ asked:** re-verify `e08_backtest/runs/2026-11-05_33_多周期穿透_15品种指数跨周期全检验/` — do not change any shared code or anything in that folder; report logic holes / bugs and whether results are real.

## How it was run (folder left untouched)
- The scratchpad script imports the original `run.py` read-only (with `PYTHONDONTWRITEBYTECODE`, so no `__pycache__` lands in the run folder), calls its `run_pair_penetration` unchanged, and compares against `universe_indices_results.json`.
- Diagnostics use a line-by-line copy of the entry/exit logic with one switch changed at a time.
- After the runs the folder still holds only `README.md`, `run.py`, `universe_indices_results.json`.

## Verdict
1. **Reproduces exactly:** 90/90 combos give the same count and PF as the stored JSON (data through 2026-11-06 14:55 Shanghai).
2. **Fixed vs run 22, confirmed OK:** micro→macro mapping is causal. Bar time = bucket start, and 0 micro bars sit inside macro T while T's MA/ATR is used. Incomplete bars are filtered before `prepare_series`, so the "exit at price 0" bug from run 22 is gone. DCE.p 60m→15m = 894 trades / PF 1.52, same as run-22 check table C.
3. **MAIN BUG — stop fill at a price the market already passed (optimistic exit fill):**
   - The trail and breakeven stops (≥2R → entry; ≥3R → best ± 1.2R) are set from the bar's low/high. By that bar's close, price is often already beyond the new stop.
   - The next bar then "fills" at the stop price instead of at the worse open. Overnight/lunch gaps on the initial stop have the same problem.
   - 10,080 of 82,561 trades (12.2%) are affected, 6,805 of them from a moved stop.
   - Proof it's a sim artifact: **flipped-direction** (counter-trend) entries also showed PF ≈ 1.2 under the original fill. With an honest fill (gapped stop → fill at bar open) the flip drops to ≈ 1.00–1.08.
4. **Honest-fill result (in-sample):** 68/90 combos PF>1 (reported: 83/90). Pooled PF per pair:
   - 60m→15m 1.20 (reported 1.37)
   - 120m→15m 1.21 (1.36)
   - 120m→30m 1.17 (1.29)
   - 30m→5m 1.16 (1.29)
   - 60m→10m 1.10 (1.26)
   - 15m→5m 1.09 (1.23)
   - Per symbol (mean of the 6 combos), reported → honest: lc 1.65→1.47, lh 1.47→1.28, SH 1.31→1.22, sc 1.64→1.17 (sc hit hardest: gap cost −752 sum-%), p 1.36→1.14, OI 1.10→0.96, SA 1.00→0.95.
5. **The entry trigger (touch MA + rejection) adds ~nothing over random:**
   - Random micro bar inside the same trend-env macro bar, same stop/exit, honest fill: pair-mean PF 1.11–1.18.
   - Signal beats the random mean in only 35/90 combos. It beats the max of 5 random seeds in 17/90 (15m→5m 0/15).
   - So what's left of the edge comes from the **macro env (MA20 vs MA35 + MA35 slope) + trend-style exit**, not the K/MA touch trigger. The trigger is very loose: 3 OR'd touch conditions × 3 OR'd rejection conditions.
6. **Reporting problems:**
   - "无杠杆累计收益率" just sums per-trade % across overlapping positions (up to 8 open at once; the 6-bar cooldown counts from entry, not exit), and the per-symbol column also sums the 6 pair variants. It's not an account return. Example: lc +1,422% → +712% with no overlap, still before the fill fix.
   - "加权PF" = count-weighted mean of per-combo PFs, not pooled. Small difference.
   - Data window differs per micro TF: 5m pairs cover only ~5–7 months (sc/sn 5m from 2026-06), 15m ~1.5 y, 30m ~3 y. So pair rankings mix different periods.
   - The 6 pairs were picked as "best" on palm oil in run 32 → DCE.p isn't independent evidence.
7. **Minor:**
   - Stop buffer `+1.0` is in absolute price units; `tick_size` is defined but never used. The buffer is 0.001 ATR on lc/sn and 0.40 ATR on sc.
   - Risk floor (`risk<0.2ATR → risk=0.5ATR`) doesn't move `sl_p` (688 trades, 0.8%), so R-stats for those trades are off.

## Follow-up: why compare with random entry? (ZPJ pushback, same day)
- ZPJ's point, accepted: the goal is long-term profit. "Random entry inside the trend env" is not luck; it is a rule set (trend = macro MA20 vs MA35 + MA35 3-bar slope, plus a stop and a trailing exit). So the honest answer to "does the system make money" = honest-fill PF 1.09–1.21 per pair, in-sample.
- What the random baseline is actually for:
  1. **Attribution:** it shows which layer earns the money. Here it's env + exit, while the K trigger adds little.
  2. **Bug detector:** the flip baseline is what exposed the stop-fill bug.
- Why attribution still matters for money: a layer that adds nothing still costs trades and adds overfitting risk. It also tells us where to dig next: the MA-env (multi-MA dynamics, ZPJ's core prior) looks like the part with value.
- Not measured yet: whether the trigger improves **drawdown / per-trade return / trade count** vs random entry in the same env. Check that before calling the trigger useless.

## Discussion only (no code yet, ZPJ: "先不施工") — next research direction
ZPJ agreed on two points: (a) judge the trigger on more than PF; (b) improve the trend-env definition with MA slope / acceleration / divergence-convergence.

**(a) Trigger scorecard (proposed).** Same env, same exit. Signal vs random entry in the same env, ~50 seeds so random gives a range. All versions get honest fills and one position at a time, so drawdown is comparable. Measure per TF:
- PF
- average % per trade
- max drawdown
- trade count
- MAE (how far it goes against you first)
- initial stop size in ATR

The trigger counts as useful only if it beats random's upper range on per-trade return or drawdown in most TFs, not just one.

**(b) Trend env — 3 candidate characterizations:**
1. **Kinematics:** per-MA velocity v = ΔMA/ATR and acceleration a = Δ²MA/ATR → trend phase (speeding up / slowing down / turning).
2. **MA-fan dynamics (recommended):** three readings of the MA3…MA60 fan:
   - **order:** how perfectly the MAs are stacked in order (rank correlation, −1…+1)
   - **width:** fan width W = (max − min MA) / ATR
   - **opening speed:** ΔW, i.e. is the fan opening or closing?

   Plus "multi-MA sync turn" = several MA slopes flipping sign within k bars (first-class per CLAUDE.md).
3. **Path efficiency / adaptive gate:** efficiency ratio of price over N bars, or MA slope as a percentile of its own history (auto-adapts across symbols/TFs).

**Recommended order:**
- First a **describe-only** table: next-N-bar return per fan state (ordered + opening / ordered + closing / tangled), per TF, no tuning.
- Then swap only the env layer (current MA20/MA35 vs fan env), with entry and exit unchanged.
- Kill if the fan env doesn't beat the current env on honest PF / per-trade return in most TFs and symbols.
- Use percentiles, not hand-tuned thresholds; keep parameters few.

**Open question for ZPJ:** when your eye calls a trend "good", what do you look at — the fan opening, steepness, which MAs, and what happens before entry? (`trading-review/summaries` is not on this Mac, so I couldn't check the archives.)

## Follow-up: where the "summaries" came from + where ZPJ's samples actually are
- ~~Old `trading-review/records` + `summaries` archive~~ — **ABANDONED (ZPJ 2026-11-06).**
  - That machine was formatted. Results back then were very poor, and the human↔AI discussion was painful because neither side got the other's point.
  - All references to it were removed from `S_Research/CLAUDE.md`: the baseline line, Primary source, the North-star wording, Data path, and Review archives. They now point to `strategy-research-v2` and `market-data/curated/tianqin`.
  - A backup of the old CLAUDE.md is in the session scratchpad (temporary).
- Still open: `CLAUDE.md` "Research universe" cites `m14_common.SYMBOLS`, which also doesn't exist on this Mac. Asked ZPJ whether to replace it.
- **The real entry samples on this Mac:** `strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/` → 291 active samples. Each sample JSON has `main_judgment_time`, `direction`, `ma_segments` (the MAs highlighted), and `snapshot_path` (frozen bars).
- Other studies there:
  - `STR-V2-0010_入场研究_K-好K` (259 json files)
  - `0013_离场研究_危险K` (82)
  - `0014_离场研究_均线离场` (44)
  - `0015_行情演变研究_NiceTrend` (7)
  - These are file counts and may include revisions; only 0012 was de-duplicated to active samples.
- 0012 quick facts:
  - Timeframes: 1d 47, 30m 43, 10m 36, 60m 29, 15m 29, 5m 25, 120m 15, 2d 14, 3m 13, 1m 10, 4d 10, 5d 7.
  - Direction: short 186, long 105. Outcome: success 287, failure 4.
  - Notes almost empty (12, auto-generated by a monitor).
  - MAs highlighted, share of samples: MA20 91%, MA35 91%, MA10 87%, MA5 82%, MA60 72%, MA3 66%, MA50 60%, MA120 43%, MA168 34%. The sets vary per sample, so likely chosen by hand (not verified).
- ZPJ's answers:
  - "What happens before entry?" → "not fixed".
  - "Fan opening vs steep? which MAs?" → wants Claude to find the regularity **from the samples**.
- **Plan proposed (discussion only, not started):** at each sample's judgment bar (left-of-bar data only), compute the fan / kinematics features. Compare them with the same features on all other bars of the same symbol/TF (background). Features that stand out at ZPJ's points = what the eye uses. Also look for sample clusters, since "not fixed" suggests a few distinct setups. Then rule → full backtest → vs current env and random baseline.

## Files (scratchpad, session temp — not kept)
- `audit33.py` (re-run + variants), `audit33_b.py` (honest-fill baselines), `summarize.py`, `summarize_b.py`, `audit33_rows.json`, `audit33_b_rows.json`.

## Next step
- Whoever fixes run 33 (a new run folder, not editing 33): in the exit loop, if the bar's open is already past `sl_p`, fill at the open. Then report vs the **random-entry-in-same-env** and **flipped-side** baselines per pair and per TF.
- Research takeaway to test next: the macro env alone (random entry) ≈ PF 1.16 honest. The trigger needs to beat that baseline to count as incremental.
