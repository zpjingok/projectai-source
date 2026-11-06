# 2026-11-06 — What the bottom strip in run 24's entry_anatomy.html really is

ZPJ asked: is the thing at the bottom of `e08_backtest/runs/2026-11-05_24_入场解剖演示_claude/entry_anatomy.html` an "integrator" that adds up indicators and fires an entry once satisfied?

## Answer (checked against template_en.html + make_data.py + run 23 README)
- It is a **score strip (打分条)**, not a time integrator. 6 rows: Body 实体, E1 Lid 盖板, E3 MA20 kiss 吻MA20, E2 Long fan 长扇, E4 No drift 没方向, Combined 整合.
- Each cell = that bar's **percentile** (0–100) for that part, ranked against all in-trend bars of the same contract+timeframe. Darker = higher.
- **Combined = plain average of the 5 percentiles** (added, not AND-stacked). One weak part does not kill a bar.
- **Per bar, no accumulation over time.** Each bar is scored fresh from left-of-bar data.
- **Page has no threshold / no trigger.** It only displays. The "entry rule" lives in run 23: enter when Combined first enters the **top 10%**.
- Hard gate before any scoring: `kit.in_trend` = MA20 on trend side of MA60 AND MA60 sloping that way over 3 bars (`e08_backtest/runs/2026-11-04_20_学生归纳入场离场_claude/kit.py:94`).

## Numbers that mattered (run 23, palm oil only, in-sample, zero cost)
- 5m–15m: Combined top 10% beat a random in-trend bar by +0.16 to +0.32u over next 10 bars; decile monotonicity +0.71 to +0.89; only 1–1.8 SE → not past the line.
- Body alone ≈ useless as a predictor (top 10% −0.05 to +0.13u vs random) even though it is the strongest recognition feature (AUC .87).
- E3 MA20 kiss = most stable contributor (positive in 9/11 TFs). E4 helps on 5m–15m. E1 ≈ 0. E2 mixed.
- As trades (stop at pullback extreme): mostly ≈ random; only 30m exit B stood out (+0.23R ±0.08, PF 1.60 vs random +0.04).

## Next concrete step (proposal, needs ZPJ go)
- If ZPJ likes the "points add up" design: candidate follow-ups are (a) run the same Combined score on all symbols in `market-data/curated/tianqin/` (run 23 said palm oil alone is too thin), or (b) a true time-accumulating version (score builds over the pullback, fires on a threshold). Not started.
