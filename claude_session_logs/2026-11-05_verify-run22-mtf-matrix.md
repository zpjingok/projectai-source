# 2026-11-05 — Re-run check of run 22 (palm oil P, 20 macro→micro pairs)

**What ZPJ asked:** re-run `e08_backtest/runs/2026-11-05_22_多周期穿透对撞矩阵_棕榈油P/run.py` without changing the other agent's files, just verify.

## How it was run (folder left untouched)
- Same method as the run 20 check ([[2026-11-05_verify-run20-palm-oil]]): the wrapper loads `run.py` unchanged, and only the output JSON is redirected to the scratchpad. Project `.venv`, exit 0, ~4 s.
- All diagnostics ran on in-memory copies of the function in the scratchpad. The original `run.py`, README and JSON were not edited, and ZPJ said not to update READMEs.

## Verdict
1. **Old README numbers reproduce.** Cutting the data at 2026-11-05 11:00 Shanghai makes 14/20 pairs match the README exactly. The other 6 are the fastest pairs (1m/3m/5m micro), which just need an earlier cutoff. Code (`data_adapter.py` Nov 4 08:15, `engine.py` Oct 30) didn't change after the run.
2. **Today's full re-run is corrupted by a bug → don't trust today's raw output.** Example: `30m->3m` shows PF 3.29 / +10,368 pts (README: 1.27 / +1,196).
   - Cause: `engine.prepare_series` sets OHLC = 0 on the **still-forming last bar** (`is_complete=False`). run 22's own exit loop doesn't check for this, so a short still open at the data end "exits" at price 0, and its PnL ≈ the whole price (e.g. S 11-06 11:03 @8894 → exit @0 = **+8,894 pts**). Longs in the same spot hit their stop instead, so only shorts are inflated. It shows up now because palm oil is dropping (1d close 9409 → 8881 in 3 days). Affected today: 10m→3m, 15m→3m, 30m→3m/5m/10m, 120m→15m/30m.
   - The Nov 4 run happened to have no short open at the data end, so its numbers are clean.
3. **Second issue: look-ahead from the bar-time convention.** Bar `time` = bar **start** (Shanghai wall clock encoded as UTC; the 1m night session starts at 21:00). The script maps micro bars to "macro bar T+1" assuming time = bar end. So most micro bars it treats as "after T closed" actually lie **inside** T, while it already uses T's final close/MA/ATR. 33%–100% of entries per pair are affected (1d pairs ~100%, 15m→1m 99%).

## Impact (current data; A = as-is, B = forming bar removed, C = B + correct time alignment)
- B: 20/20 pairs PF>1, count-weighted PF 1.35, total +87,862 pts.
- **C (the honest version): still 20/20 pairs PF>1, but weaker: PF 1.09–1.52, count-weighted PF 1.28, total +65,059 pts.**
- C per pair (n, PF, pts): 60m→15m 894 / 1.52 / +6,620 (best); 120m→30m 906 / 1.40 / +7,336; 240m→60m 854 / 1.34 / +9,930; 1d→30m 470 / 1.38 / +4,383; 10m→1m 1,155 / 1.15 / +897; 15m→1m 800 / 1.14 / +600; 240m→15m 680 / 1.09 / +1,118 (worst).
- **Average profit per trade (C):** 1m-micro pairs only ~0.75–1.4 pts/trade (palm oil tick = 2 pts, so one tick of cost kills them). Bigger pairs: 60m→15m ≈7.4, 120m→30m ≈8.1, 1d→30m ≈9.3, 240m→60m ≈11.6 pts/trade.
- Data windows differ a lot per TF (1m from 2026-08-19, 3m 2026-07-17, 5m 2026-04-02, 10m 2025-11-17, 15m 2025-04-15, 30m 2023-12, 60m 2021-12, 240m/1d 2016). So "累计总点数" and the README's ratio-bucket "law" compare different time periods, and the same market moves get counted in many pairs. The ratio-law conclusion isn't supported as written.

## Files (scratchpad, session temp)
- `run22/stdout.txt`, `run22/matrix_results.json` (as-is re-run), `run22/diag.py` + `run22/diag_out.txt` (A/B/C table), `run22/cutoff.py`, `run22/newtrades.py`.

## Next step
- ZPJ chose: hand it to the other agent for review. Prompt is in `claude_session_logs/2026-11-05_handoff-prompt-run22-review.md` (also asks it to check run 21 for the same bugs, and notes on run 20).
- When that agent finishes: compare its fixed numbers with table C above.
