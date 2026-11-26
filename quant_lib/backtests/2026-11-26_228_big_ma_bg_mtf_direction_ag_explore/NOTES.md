# Run 228 Execution Disclosure (`NOTES.md`)

- **Script executions**: `run228_big_ma_bg_explore.py` was executed **3 times** during this session due to an ATR-denominator bug fix in the random-control baseline:
  1. **Execution 1 (no ATR floor)**: `SC` (`880` events) and `ORB` (`4,607` events) fired cleanly, but the random-control eligible pool (`atr > 0.0`) included a limit-locked `KQ.i@GFEX.lc 15m` bar with `ATR14 = 0.142857` (`tick = 50.0`), producing `ret20 = 97,069 ATR` and distorting `J120 ORB AGAINST` random control mean to `-7.1706R`.
  2. **Execution 2 (`6.0 * tick` ATR floor, discarded)**: Tightening `elig_mask` to `atr >= 6.0 * get_symbol_tick(sym)` dropped `154` real `SC` signals on low-volatility futures (`KQ.i@CZCE.SA`, `SHFE.ao`, `SHFE.sp`, `DCE.lh`) and was discarded.
  3. **Execution 3 (final, `1.0 * tick` ATR floor + deterministic RNG `det_tag`)**: `atr >= 1.0 * get_symbol_tick(sym)` dropped **`0 / 880`** real `SC` signals while cleanly removing `< 1 tick` limit-locked flat bars from the random pool, and replaced Python's randomized `hash()` in the RNG seed with deterministic `det_tag`. `SC` and `ORB` per-state signal statistics are identical to Execution 1; only the random-control baselines changed.
- **Zero post-hoc tuning**: Pre-registered hypotheses (`PREREG.md`), Gate-1 criteria, and module thresholds (`theta = 0.20`, periods `(100,175,300)`, `(200,350,600)`, `(20,35,60)`) were NOT modified after seeing results.
- **Registry status**: No `STRATEGY_ROSTER.md` change (pure Gate 1+2 state distribution audit, not a strategy candidate).
