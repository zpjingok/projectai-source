# 2026-11-05 — Re-run check of run 20 (palm oil P, 6 vs 7 evolved)

**What ZPJ asked:** run `e08_backtest/runs/2026-11-05_20_棕榈油P_自适应进化与结构止损/run.py` without changing anything, and check the results match.

## How it was run (folder left untouched)
- `run.py` saves `comparison_results.json` next to itself, so running it directly would overwrite the saved file. A small wrapper loaded `run.py` as-is and only changed where the JSON gets saved (to the scratchpad). The script text was not edited.
- Python: project `.venv` (3.12.10). Exit 0. Data: `KQ.i@DCE.p`, all 18 TFs, `exit_mode="default_plus_ma3x5"`.
- Afterwards the run folder still had its Nov 4 timestamps (not modified).

## Verdict: reproduces
- **Every one of the old trades came out again exactly the same** (0 trades gone or changed).
- The only differences: **4 new trades, all on 2026-11-05** (the data got new bars after the Nov 4 20:38 run):
  - 10m 6+7: SHORT 21:50 @9003 → 22:30 @9032, −0.32%
  - 15m 7: SHORT 21:45 @8999 → 22:30 @9032, −0.37%
  - 1m 7: SHORT 13:44 @9020 → 13:47 @9042, −0.24%
- All 4 new trades lost money, so the headline numbers dropped a little:

| Bucket | README (Nov 4) | Re-run (Nov 5) |
|---|---|---|
| 6, 5m–30m | 26 trades, 46.2%, +5.75%, PF 2.89 | 27, 44.4%, +5.43%, PF 2.61 |
| 7, 5m–30m | 147, 34.7%, +3.64%, PF 1.14 | 149, 34.2%, +2.95%, PF 1.11 |
| 6, 1m–60m | 38, 42.1%, +3.50%, PF 1.54 | 39, 41.0%, +3.18%, PF 1.46 |
| 7, 1m–60m | 273, 38.5%, +11.65%, PF 1.27 | 276, 38.0%, +10.72%, PF 1.24 |
| 6, 10m | 4, 50%, +0.42%, PF 2.20 | 5, 40%, +0.10%, PF 1.14 |
| "two-layer" combo (6 on 5/10/15m + 7 on 30/60m) | 71 trades, +14.09% | 72, +13.77% |

## Things the README doesn't show (from the same output)
- **All 18 TFs:** 6 = 56 trades, +11.74%, PF 1.59; **7 = 348 trades, −0.84%, PF 0.99** → over the full TF range the evolved version is flat/slightly losing. It loses most on 120m (−9.14%), 1d (−4.02%) and 2d/1w.
- The "two-layer" rule was picked **after** seeing which TFs each variant did best on, so +14.09% is the best in-sample combination, not something tested independently. The 5m PF 10.86 comes from only 10 trades.
- The README's S-0272 5m-vs-30m case study (p2701 contract) is **not produced by run.py**, so this re-run cannot check it.

## Paths
- Fresh output: scratchpad `run20/comparison_results.json`, `run20/stdout.txt` (session temp; not kept in the project).

## Decision
- ZPJ: **do not update run 20's README** (2026-11-05). Leave it as-is.

## "Does it make money?" (ZPJ follow-up, Nov-5 re-run, zero cost, 1 unit, no leverage, % of price)
- **6 baseline: yes, but thin.** All 18 TFs = 56 trades spread over 2017-03 → 2026-11, sum +11.74%, avg +0.210%/trade, max DD 5.21%. Intraday 1m–60m = 39 trades, +3.18%, avg +0.081% (~7 pts at p≈9000). Very few trades per TF (0–10), so luck plays a big part.
- **7 evolved: no.** All 18 TFs = 348 trades, −0.84%, PF 0.99, **max DD 23.23%**. Intraday 1m–60m looks like +10.72%, but avg is only +0.039%/trade ≈ 3.5 pts — palm oil tick = 2 pts, so a 1–2 tick round-trip cost would roughly wipe it out. Big-TF losses: 120m DD 12.39%, 1d DD 14.12%.

## Next step
- None pending from this check.
