# 2026-11-06 — Run 34: what ZPJ's 0012 entries look like in MA terms (not a backtest)

**ZPJ asked:** "fan opening or steep? which MAs?" → summarise it from the samples. ZPJ said ok to steps 1–2 (measure at the drawn bar, compare with ordinary bars).

## Context ZPJ had forgotten (from `2026-11-04_students-induction-plan.md`)
- This was largely studied 2026-11-04/05: students E1 (kinematics), E2 (fan dispersion), E3 (pullback kisses MA20), E4 (path), then runs 23–32.
- Run 32 already found that **random entry inside the trend did as well as the drawn-style rules**, matching the run 33 check today.
- Run 34 is a focused re-measure that answers the two questions in plain terms. It uses the current 291 samples (263 on 11-04).

## Setup
- Folder: `e08_backtest/runs/2026-11-06_34_ma_fan_vs_background_claude/` (`describe.py`, `REPORT.md`, `results.json`, `README.md`). About 23 s.
- Re-run: `cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B -W ignore e08_backtest/runs/2026-11-06_34_ma_fan_vs_background_claude/describe.py`
- 279/291 usable (9 too early in the data).
- Each reading → percentile vs ordinary bars of the same dataset and direction. Two backgrounds: all bars, and in-trend bars (MA20 on the trend side of MA60 + MA60 sloping). 50 = ordinary. SE ≈ ±2 pooled, ±3–6 per TF group.
- Two columns: the drawn bar, and the bar **before** it (fully left, so the drawn K itself doesn't count).

## Results (in-sample, descriptive)
1. **Vs all bars, what stands out is "in a trend":**
   - fan order 77, MA20 slope 78, MA35 slope 80, long fan MA20−MA60 74
   - 84% of drawn bars are in the plain trend (1d+ 58/76; 18 of the 1d+ ones are not in trend)
2. **Vs ordinary in-trend bars, the bar BEFORE the drawn one is ordinary.** Every MA reading sits at 42–59:
   - slopes 42–53, speed-ups 44–50
   - fan order 50, width 45, opening speed 48
   - long fan 46, fan age 45
   - pullback distances 49–54
   - → **MA state before the entry doesn't separate the picks from ordinary trend bars.**
3. **What separates them is the drawn bar itself:**
   - close beyond MA3 88 / MA5 85 / MA10 77
   - MA3 slope 81, sync turn 74 (2 MAs turn together, median)
   - MA5 slope 72, MA20 slope 65
   - Same in all 4 TF groups. → The big push bar that turns the fast MAs, i.e. the good K (runs 26–30).
4. **"Fan opening or steep?"** Neither, compared with ordinary trend bars:
   - opening speed 48, width 45 (slightly narrower), long fan 46, fan age 45 (slightly younger)
   - matches E2's "young fan" and run 26's "MA20−MA60 not stretched"
   - Steepness only stands out vs all bars (MA20/35 slope ~78–80), i.e. "in a trend".
5. **"Which MAs?"** MA20 is the key MA (the one the pullback came closest to):

   | | MA5 | MA10 | MA20 | MA35 | MA60 |
   |---|---|---|---|---|---|
   | Samples | 6% | 14% | **36%** | 24% | 21% |
   | Ordinary trend bars | 9% | 16% | 23% | 22% | 31% |

   - 1m–3m: MA20 57%. 5m–15m: MA20 40% + MA35 32%.
   - The pullback goes to MA60 less often than usual.
   - Matches E3 (pullback bottom kisses MA20, or a slower MA when deeper) and the highlighted MAs (MA20/35 at 91%).

## Plain takeaway
- ZPJ's eye picks: in a trend (MA20/MA35 sloping, ordered), a fan that isn't stretched, a pullback that came to MA20 (or MA35), and then a big push bar that turns the fast MAs.
- Before that push bar, the MA picture looks like any other trend bar. The "selection" inside a trend is mostly the push bar plus the MA20 touch.

## Next step (needs ZPJ go)
- Build a continuous **trend-quality score**: fan order + MA20/MA35 slope + long fan not stretched + pullback reached MA20/35 (percentiles, added up, few parameters).
- Test it as the env layer vs the plain env (MA20/MA35 or MA20/MA60) using **random entry** inside each env. This isolates the env layer.
- Honest stop fills (the run 33 fix), report per TF, also drawdown / per-trade return / trade count.
- Kill if it doesn't beat the plain env in most TFs and symbols.
