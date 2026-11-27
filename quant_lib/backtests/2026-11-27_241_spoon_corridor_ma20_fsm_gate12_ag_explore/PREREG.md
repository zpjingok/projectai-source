# Run 241 Pre-Registration (`D-78` Gate 1 + Gate 2 Explore — Zero Trading Backtest)

- **Run Directory**: `quant_lib/backtests/2026-11-27_241_spoon_corridor_ma20_fsm_gate12_ag_explore`
- **State Machine Under Test**: `quant_lib/regimes/turtle_soup_state/v4.py` (`V4_FORMULATIONS`: `F1_SingleSpoon_Corridor`, `F2_MA20_NoSuppress_Hollow`, `F3_Combo_SpoonOrHollow`)
- **Data Partition & Hard Locks**:
  - `Design_2025_2026 ONLY` (`1735689600 <= bar_open_ts <= 1795140000`, `15` Tianqin index contracts × `8` evaluation timeframes `5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d`, plus `2d` loaded strictly as completed HTF parent for `120m/240m`).
  - **`Val_Pre2025_Look_Count = 0`**, **`MT4_Look_Count = 0`**.
  - **Zero exit simulations / zero portfolio backtests (`D-78` Gate 1+2 hard brake)**: evaluates bare forward `5/10/20`-bar horizons (`ATR_14` units, reporting **2-tick cost-deducted `ret20_net`** as primary metric alongside `1-tick` and `gross`, `half1 / half2`, `dedup20`, and `20`-seed matched-gate random baselines).

## Pre-Registered Hypotheses & Pass/Fail Criteria

1. **`Gate 1` (`SSE.000852` Multi-Scale Anatomy)**:
   - `s120m` (`120m` UI) `2026-11-16..25` single `MA5` spoon enters `L3_POST_SPOON_CORRIDOR` on `11-24..11-25 09:30` (`Same-TF Ban`, `Sub-TF Allow`) and `L4_ANCHOR_SWEEP_DANGER` on `11-25 13:00..11-26 13:00` (`All-TF Ban`);
   - `30m` early/mid orbit (`11-14..11-19`) has `0` `L3/L4` hits under `F2`, while `11-24 10:00..11-25 10:30` hits `F2 L3` (`MA20` non-suppression) and `11-25 14:00..11-26 14:00` hits `L4`;
   - `1d` post-sufficient-pullback orbit (`11-16..11-19`) remains `100%` in `L2_STEADY_ORBIT`;
   - `s60m` (`60m` UI) `11-25 14:00..11-26 13:00` 4-bar bearish K trap is `100%` caught in `L4_ANCHOR_SWEEP_DANGER`.

2. **`H_V4_1` (Same-TF `SC_evo2` Separation: `L2_SteadyOrbit` vs `L3∪L4 SameBan`)**:
   - **Prediction**: On `All_SC` (`5m..1d`), same-timeframe entries fired inside `L3_SpoonHollow_SameBan ∪ L4_SweepDanger_SameBan` underperform `L2_SteadyOrbit_Allow`.
   - **Pass Criterion**: At least one of `F1, F2, F3` achieves `SameBan` `n >= 30` and `L2_SteadyOrbit_Allow - SameBan >= +0.20R` (`ret20_net` 2t) with positive edge in BOTH `half1` and `half2` and on `dedup20`.

3. **`H_V4_2` (Good-K `trend_k` Orbit Purification: `L2_SteadyOrbit` vs `L3∪L4 SameBan`)**:
   - **Prediction**: `trend_k` continuation K-combos work in `L2_SteadyOrbit` (`慢趋势轨道`) and degrade sharply inside `L3∪L4` (`单勺/MA20失压二探区`).
   - **Pass Criterion**: On `trend_k` (`5m..1d`), at least one of `F1, F2, F3` achieves `SameBan` `n >= 50`, `L2_SteadyOrbit_Allow > SameBan` across BOTH `half1` and `half2` (`ret20_net` 2t), and `L2_SteadyOrbit_Allow` beats matched random in `>= 16/20` seeds.

4. **`H_V4_3` (Asymmetric Cross-TF Corridor Law on `5m..240m`, `K_bars in [3.5, 24.0]`)**:
   - **Prediction**: When causal completed HTF is in `L3_POST_SPOON_CORRIDOR` (`HTF_L3_ChildCorridor_Allow`), child entries remain profitable (`ret20_net > 0`), whereas once HTF enters `L4_ANCHOR_SWEEP_DANGER` (`HTF_L4_SweepAllBan`), child entries degrade significantly.
   - **Pass Criterion**: On `SC_evo2` (or `trend_k`), under `F1` or `F3`, `HTF_L3_ChildCorridor_Allow` has `ret20_net > 0` AND exceeds `HTF_L4_SweepAllBan` (`n >= 30`) by `>= +0.15R` with consistent direction (`L3 > L4`) in BOTH `half1` and `half2`.

5. **`H_V4_4` (Option A `HTF F1 L4` vs Option B `SameTF F2 L3∪L4` Head-to-Head Ablation on `5m..240m`)**:
   - **Prediction**: `HTF F1 L4` (parent single-spoon anchor sweep) and `SameTF F2` (local `MA20` non-suppression hollow plunge) have low overlap (`<= 35%`) and each isolates inferior continuation entries relative to `Kept_Clean` (`neither A nor B`).
   - **Pass Criterion**: Overlap `|A ∩ B| / |A ∪ B| <= 35%`, and `Kept_Clean` beats `A_Union_B` (`ret20_net` 2t) in BOTH `half1` and `half2` on `SC_evo2` and/or `trend_k`.
