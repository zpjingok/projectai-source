# 2026-11-06 — Run 35: trend-quality score as the environment (ZPJ "go") — ❌ failed the pre-set kill rule

## What ZPJ confirmed first (from run 34 — locked)
- His drawn entries stand out from all bars mainly by **being in a trend** ✅
- Before the drawn bar, the MA picture is ordinary for a trend bar; what stands out is **the drawn bar itself (push K)** ✅ ("absolutely right")
- He likes the moment **the fan is not stretched yet** ✅

## Setup
- Folder: `e08_backtest/runs/2026-11-06_35_trend_quality_env_claude/` (`run.py`, `REPORT.md`, `results.json`, `sanity.py`, `sanity.json`, `README.md`).
- Only the environment layer changes:
  - **Entry:** random inside the environment, one position at a time, 10% per bar while flat, 10 seeds.
  - **Exit:** run 23 exit A for all (structure stop + swing trail, honest gap fill).
  - **Universe:** 15 weighted indices + SSE.000852, all 11 TFs.
- **Trend-quality score** = mean of 4 causal percentiles (each vs the previous 1000 in-trend bars):
  1. fan order
  2. MA20/35 slope
  3. MA20−MA60 not stretched
  4. pullback closeness to MA20/35

  Then it's ranked again, causally; tiers fixed at 20/40/60/80 (no tuning). Look-ahead check passed.
- Environments compared: none (random direction) / plain MA20-MA60 / run 33's MA20-MA35 / quality top 20% / top 40% / bottom 40%.

## Results (mean R per trade, zero cost, in-sample)
| TF | none | plain | MA20/35 | Q top20 | Q top40 | Q bot40 |
|---|---|---|---|---|---|---|
| 1m | +0.10 | +0.10 | +0.10 | +0.20 | +0.18 | +0.08 |
| 5m | +0.08 | +0.08 | +0.06 | +0.07 | +0.04 | +0.09 |
| 15m | +0.15 | +0.19 | +0.16 | +0.21 | +0.20 | +0.09 |
| 30m | +0.16 | +0.20 | +0.20 | +0.22 | +0.26 | +0.21 |
| 120m | +0.14 | +0.25 | +0.25 | +0.19 | +0.26 | +0.23 |
| 1d | +0.29 | +0.42 | **+0.51** | +0.41 | +0.45 | +0.06 |
| 2d | +0.26 | +0.26 | +0.32 | +0.24 | +0.26 | +0.05 |

SE ≈ ±0.03 (plain) to ±0.13 (top20 at 1d). Full table (3m/10m/60m/240m, PF, u per trade, drawdown, symbol counts) in REPORT.md.

1. **Kill rule ❌:**
   - top 20% beats plain in 5/11 TFs; it beats bottom 40% in 8/11 TFs.
   - The score sorts trend bars a bit (most clearly 1d/2d: bottom 40% ≈ +0.05R), but picking the top doesn't beat taking the whole plain trend. It just cuts trades to about a quarter.
2. **Plain trend > no trend on 15m and up.** Biggest gains: 120m +0.25 vs +0.14, 240m +0.25 vs +0.18, 1d +0.42 vs +0.29. On 1m–10m the trend filter adds ~nothing.
3. **MA20/MA35 ≈ MA20/MA60**; 1d MA20/35 best (+0.51R, PF 1.73, 16/16 symbols positive, +0.42u per trade).
4. **Drawdown:**
   - The quality tiers have smaller drawdown in R, but much smaller total R too.
   - 1d: plain DD 16.0 / total +31.8R; top20 DD 6.7 / total +3.7R.
   - So not better risk-adjusted either.
5. **Sanity: why is "no trend, random direction" positive?**
   - Not a sim bug: on shuffled series exit A averages ≈ 0R (25 cases, mean −0.01R). It comes from the real data: a trend-style exit makes money when prices trend (trending symbols such as lc/sc in this period; 1d time-series momentum).
   - ⚠️ **Weighted index flatters small TFs:** single contracts are more mean-reverting at 1m–60m. Example lag-1 autocorrelation: p 60m −0.10 vs index −0.02; SA 1m −0.19 vs −0.14.
   - Random direction on contracts at 1m/5m: p −0.11/−0.13R, OI −0.08/−0.08R, vs the index +0.05/−0.01, +0.03/+0.07.
   - SA/SH/sp 1m are strongly negative everywhere (−0.23 to −0.41R).

## Status of ideas
- ❌ **Trend-quality score (4 parts) as an environment filter** — killed by the pre-set rule. Don't revive as-is.
- ✅ Plain trend env has value on 15m+ (esp. 30m–1d); weak/none on 1m–10m.
- ⚠️ Intraday results on weighted indices may be optimistic vs tradable contracts.

## ZPJ pushback (same day) — accepted
- "≥8 个谁要求的?" → **Claude set it**: ≥2/3 of 11 TFs, written in the run before it ran, but ZPJ never agreed to the number. From now on, thresholds get ZPJ's ok first (memory `kill-rules-and-small-tf`).
  - Even read loosely, the picture is the same: top20 > plain in 5/11 TFs, and most gaps are within 1–2 SE.
- ~~Recommendation "focus on 30m–1d"~~ — **withdrawn.** ZPJ: from his experience 3m–15m has many good trades too, so the method isn't figured out yet.
  - What run 35 does show: the **same-TF** trend filter + **random entry** adds nothing on 1m–10m. It says nothing about his entry timing (random by design), nor about using a higher TF as context.
- Why our method may miss 3m–15m (hypotheses, untested):
  1. On a small TF, ZPJ's "trend" may come from a higher TF (he hops between TFs). Run 35 used the same-TF MA20/60, which is only a few hours on 5m.
  2. The small-TF edge may be in the **timing** (push K + MA20 touch, run 34), and run 35 excluded timing by design.
  3. The exit may not fit small TFs (structure stop vs 1m–5m noise; contracts are more mean-reverting there).
  4. Earlier hints that small TFs have something: run 23 5m–15m score top 10% monotonic (+0.16~+0.32u vs random, 1–1.8 SE); run 27 MA-story top 10% 5m +0.24u, 15m +0.35u.
- Asked ZPJ: when he trades 3m–15m, what does he check first on a bigger chart?

## ZPJ decision (same day) — locked
- **No more backtests for now.** Study the samples properly first: what the eye actually reads. PnL comes later.
- Fact found: 0012 = 288 samples = 204 events (same product + direction + 6-hour window).
  - **34 events are drawn on more than one TF**, mostly a small TF with a bigger one: 10m+15m 4, 30m+60m 3, 10m+15m+60m 2, 5m+10m+15m 2, 3m+5m+10m+15m 1.
- Proposed (waiting for ZPJ's ok), no PnL anywhere:
  1. **Multi-TF context:** for each 3m–15m sample, read 30m/60m/120m at the same moment (trend? fan stretched? price vs the big MA20?), plus what the 34 multi-TF events have in common.
  2. **Pre-entry process:** a ~40-bar timeline per sample (fan contraction, which MA held, when the fast MAs turned) → auto-group into a few setup types → offline bilingual gallery for ZPJ to confirm and name.
  3. (Optional) lookalikes he didn't draw → he labels good/bad in the run-24 anatomy page.
- Recommended order: 1 → 2; 3 later.

## Earlier next-step options (superseded by the decision above)
- Options:
  1. Focus on 30m–1d, where the trend env works.
  2. Re-test the main findings on tradable single contracts (main-month), not the weighted index.
  3. Work on the exit, "多拿一段" (ZPJ's stated evolution direction) — the exit is what makes even random entries profitable.
  4. Inside the trend, test the push-K + MA20-touch timing (run 34: that's what his eye picks) vs random entry in the same env — measured on per-trade u, drawdown, and trade count, not only PF.
