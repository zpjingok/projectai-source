# Run 240 Pre-Registration (`D-78` Gate 1 + Gate 2 · ZERO Trading Backtests / ZERO Exits)

- **Topic**: `turtle_soup_state/v3` 5-State Breakout-Exhaustion FSM (`S0_NEUTRAL -> S1_EXTENDED -> S2_SHELF_COILING -> S3_BREAKOUT_THRUST -> S4_DANGER_CLIMAX_REV`) — quantifying ZPJ's two-way danger zone ("extended non-S wave -> shelf consolidation [`不算`] -> post-shelf breakout [`突破`] -> tip reversal K [`危险`]").
- **Data Slice & Cutoff**: `Design_2025_2026 ONLY` (`1735689600..1795140000`, `15` `KQ.i` contracts × `8` standard TFs `5m..1d`, plus `15m..2d` parent series for causal dynamic HTF alignment). `Val_Look=0, MT4_Look=0`.
- **Zero-Touch Constraints**: ZERO trading simulations, ZERO stop-loss/exit backtests; `v1.py`, `v2.py`, `scurve_evolved_v2.py`, and `live_monitor/` untouched.
- **Competing Formulations (`V3_FORMULATIONS`)**:
  1. `F1_RibbonNoS_BoxBreak_TipK`: `max(k_car_10_20, k_rib_20_35) >= 15`, `m20 >= m35 - 0.15*ATR`, `wave >= 6.0A`, `leg1 >= 4.0A`, and `t - last_s_or_reset[k_anc] >= 15`.
  2. `F2_FastCarrier_BoxBreak_TipK`: pure fast-medium carrier `k_car_10_20 >= 15`, `m20 >= m35 - 0.15*ATR`, `wave >= 6.0A`, `leg1 >= 4.0A` (zero S-relay detector).
  3. `F3_Uncond_BoxBreak_TipK_Ctrl`: `k >= 4`, `wave >= 3.0A` (unrestricted `leg1_amp` ablation control).
  - Plus ablation bucket `F3_NonF1` (generic box-breakout traps NOT inside `F1` within `±2` bars).

## Pre-Registered Falsifiable Hypotheses (Gate 1 + Gate 2)
1. **Gate 1 (`SSE.000852` 6 Structural Benchmarks)**:
   - Negative `2d` `2026-09-23~11-16`: `0` hits (`F1` & `F2`).
   - Positive `240m` `2026-11-26 12:00 ~ 11-27 08:00`: hit on `F2` (and verify `F1` behavior).
   - Negative `15m` Box 1 (`2026-11-20 09:30~14:15`) & Box 2 (`2026-11-25 10:30~11-26 13:30`): `0` hits (`F1` & `F2`).
   - Positive `15m` Breakout 1 (`11-23 10:45~11:00`) & Breakout 2 (`11-26 14:15`): hit on both `F1` & `F2`.
2. **`H_V3_1` (Phase Separation: `S2_SHELF_COILING` vs `S4_DANGER_CLIMAX_REV`)**:
   - On `F1` & `F2`, `S2_SHELF_COILING` onset events have strictly higher 20-bar trend-continuation return (`ret20_with_d`) and lower violent `>=50%` wave-snapback probability than `S4_DANGER` onset events, with `Δret20_with_d >= +0.10R` across both `H1` and `H2`.
3. **`H_V3_2` (Bidirectional Meat-Grinder Proof & Premise Ablation)**:
   - At `S4_DANGER` onset (`F1` / `F2`), test whether BOTH counter-trend bare `ret20` (`-d`) fails to beat matched random (`delta_rand < +0.15R` or `ret20 <= 0`) AND trend-continuation bare `ret20` (`+d`) is suppressed/whipsawed (`mfe20_snapback >= 2.5 ATR` & `mfe20_cont >= 2.5 ATR`), and compare `Snapback >= 50%` rate of `F1 / F2` vs `F3_NonF1`.
4. **`H_V3_3` (Same-TF `SC_evo2` Anti-Late-Chase Diagnostic — Exact `evo_tier_name` Split)**:
   - Split `SC_evo2` (`mode="full_ab_it"`) via `ev["evo_tier_name"]` into `Gold_Core` (`TIER_A_V2_ALIGNED` + `TIER_C_IT_REFINED`, `N > 0`), `Tier_B` (`TIER_B_V2_EARLY_REV`, `N > 0`), and `All_SC` (`N == 2,913` reconciling with `Run 239`).
   - Pass if `DZ_LateChase` (`F1` or `F2`) degrades `SC_evo2` `ret20` by `>= 0.25R` vs `Neutral` with `DZ_LateChase dedup20 <= +0.05R` across BOTH `H1` and `H2`, while `S2_BoxCoil_With` maintains `ret20 >= +0.25R`.
5. **`H_V3_4` (Dynamic Higher-TF `DZ_HTF_LateChase` Diagnostic — Zero Fixed Pairs)**:
   - For `5m..240m`, align strictly closed higher-TF bars (`times_c <= tc`) across `15m..2d` with empirical bar-count ratio `K_bars in [3.0, 16.0]`.
   - Report `Gold_Core`, `Tier_B`, `All_SC` under `HTF_DZ_LateChase` (`H1` / `H2`) and exact event-veto overlap `%` against `Run 236/237`'s `HTF_OppTB2MA` (`window=2`).
