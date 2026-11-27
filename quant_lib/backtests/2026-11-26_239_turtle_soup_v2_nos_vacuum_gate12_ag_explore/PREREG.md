# Run 239 Pre-registration (`D-78` Gate 1 + Gate 2 · `turtle_soup_state/v2`: No-S Long Vacuum + Multi-Bar Sweep)

- **Scope & Constraints**:
  - `Design_2025_2026` ONLY (`1735689600 .. 1795140000`, `WARMUP_BARS = 200`), `15` domestic `KQ.i` futures contracts × `8` timeframes (`5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d`), `min_atr = 1.0 * get_symbol_tick(sym)`.
  - `SSE.000852` (`15m, 60m, 120m`) used strictly for Gate-1 recognition audit.
  - **`Val_Look = 0`, `MT4_Look = 0`, ZERO trading backtests, ZERO exit simulations**, zero edits to `turtle_soup_state/v1.py`, `scurve_evolved_v2.py`, or `live_monitor/`.

- **Tracks Evaluated**:
  1. `V1_SingleBar20`: [`turtle_soup_state/v1.py`](../../regimes/turtle_soup_state/v1.py) (`lookback=20, min_age=3, hold_bars=12`)
  2. `F3_MultiBarSweep_Ctrl`: [`turtle_soup_state/v2.py`](../../regimes/turtle_soup_state/v2.py) multi-bar sweep-reclaim (`1..8` bars, `leg1_atr >= 2.50`, unrestricted S-history)
  3. `F1_NoS_Kin`: `v2.py` (`leg1_atr >= 4.00`, `k_persist[t-1] >= 20`, zero kinematic `d_prior` S-relays in `[t-k_persist, probe_start-1]`)
  4. `F1_NoS_SCExact`: `v2.py` ablation replacing kinematic S-mask with exact `scurve_evolved_v2(mode="full_ab_it")` events in `[t-k_persist, probe_start-1]`
  5. `F2_TwoLeg_NonSTrap`: `v2.py` (`F1_NoS_Kin` + intermediate bounce anchor `b_mid >= 1.80*ATR & b_mid >= 0.20*leg1_amp` + `(A - e_probe) <= 0.70*b_mid`)
  6. Complements: `F3_NonF1` (`F3` not within `±2` bars of `F1_NoS_Kin`), `F1_NonF2` (`F1_NoS_Kin` not within `±2` bars of `F2_TwoLeg_NonSTrap`)

- **Gate-1 Criteria (`SSE.000852`)**:
  - `test_v2.py` passes `5/5 OK` (AST purity, `P'=1e9-P` mirror & `3.7x` scale invariance, 8-cutoff prefix causality, synthetic 2-leg sweep, and `SSE.000852` `15m / 60m / 120m` `11-26~27` positive hits vs `11-18..20` & `11-17..19` `F2` zero false hits).

- **Pre-registered Gate-2 Hypotheses (`ret20 = side * (C[t+20] - C[t]) / ATR14[t]`, `retrace20` on prior 45-bar span)**:
  1. **`H_TS1` (`v2` vs `V1_SingleBar20`)**: On `All_8TF`, `F1_NoS_Kin` or `F2_TwoLeg_NonSTrap` achieves `dedup20_n >= 150`, `half1_ret20 > 0` & `half2_ret20 > 0`, `Δrand >= +0.10` (`beat_seeds >= 16/20`), AND `ret20_mean - ret20_mean(V1_SingleBar20) >= +0.10`.
  2. **`H_TS2` (ZPJ "No-S Long Vacuum" Hypothesis: `F1_NoS_Kin` vs `F3_NonF1`)**: `F1_NoS_Kin` beats `F3_NonF1` by `>= +0.08R` on `ret20_mean` with `F1_NoS_Kin > F3_NonF1` in both `half1` and `half2`, AND `pct_retrace_gt50(F1_NoS_Kin) > pct_retrace_gt50(F3_NonF1)`.
  3. **`H_TS3` (2-Leg Anchor Value: `F2_TwoLeg_NonSTrap` vs `F1_NonF2`)**: `F2_TwoLeg_NonSTrap` beats `F1_NonF2` on `ret20_mean` in both `half1` and `half2` AND improves `mae20` (`mae20(F2) > mae20(F1_NonF2)`).
  4. **`H_TS4` (Anti-Chase Diagnostic on `SC_evo2`)**: On `SC_evo2` (`Gold_Core`, `Tier_B`, and `All_SC`), report `TS2_Against` (`F1` / `F2`, `hold_bars=12`) vs `TS2_Neutral`; PASS iff `N_against >= 30` and `ret20_mean(TS2_Against) < 0` in both `half1` and `half2`.
