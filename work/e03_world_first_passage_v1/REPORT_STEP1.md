# E03 Step 1 Report — Blind Path-Scalar Extraction, 5-Rung Flow Bridge, E1 Lower-Bound Proof & 1% (N=20) Dual-Column Preflight

## 1. Authorization, Governance & Protected Conservation (`E03-G5`)

- **Work Order**: `E03` (`WO-R2-ATR60-02_B_WORLD_CLOSE_FIRST_PASSAGE_AND_NONINFERIORITY_PATH_1A`)
- **Authorized Stage**: `STEP_1_ONLY` (`[x] Step 1 / [ ] Step 2 / [ ] Step 3`)
- **Step 2 Calibration Status**: `CALIBRATION_NOT_RUN` (`E03_STEP2_FORMAL_N2000` consumed = `0`)
- **Step 3 Science Status**: `NOT_RUN_BLIND_LOCKED` (`REM-E03-S1-04` blind separation enforced = `True`)
- **`FILL_BRIDGE_G0` Status**: `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` (`A31-A35 / V41` remain hard-blocked)
- **Inherited Incident Footnote**: `INC-E01-S2-01` (`CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`)
- **Global Trial Ledger (`runs/evolution_ledger.jsonl`)**: `318` lines readonly (full SHA-256 `c979ba659cee3795cd1b02a9f4304cb0ec034677fdcde59ee26616431175e614`, `head -n 317` SHA-256 `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563`)
- **Protected Assets Verified Unchanged**: `120/120` (`all_protected_unchanged = True`)

## 2. `E01 / E02` 100% Parity & `OBS-01b` (`REM-E03-S1-05`) Rational Arbitration

- **D-Cutoff Enforced**: `< 1704067200` (`2024-01-01 00:00:00` Shanghai, `post_2023_rows_materialized = 0`)
- **`E01` `w2_endpoint_and_path_index_D_only` Exact Parity (`104873` rows)**: `WORLD_CLOSE` state/bar mismatches = `0 / 0`; `R2_1T` state/bar mismatches = `0 / 0`; `R2_2T` mismatches = `0` (`REM-E03-S1-05` `OBS-01b` rational upgrades beyond `E01` float64 subbar/`R2_2T`: `WC_subbar = 1`, `R2_1T_subbar = 1`, `R2_2T = 5`)
- **`E02` `d_only_a2_a1_atr60_blind_prefix_join` Scale Parity (`88170` rows)**: `max|close_t| = 0.0`, `max|ATR14| = 0.0`, `max|ATR60| = 0.0`, `sum_tr_60_ticks` mismatches = `0`

| Target / Horizon Rung | `<= 1e-11` Narrow-Band Hits | `float64` Boundary Flips Corrected | Minimum Distance to Wall |
| :--- | ---: | ---: | ---: |
| `LEGACY_Y14_H32` | 0 | 0 | `3.784e-05` |
| `R2_0T_H32` | 1157 | 77 | `0.000e+00` |
| `R2_1T_H32` | 598 | 43 | `0.000e+00` |
| `R2_2T_H32` | 598 | 43 | `0.000e+00` |
| `R2_FEE0SLIP_H32` | 598 | 43 | `0.000e+00` |
| `RUNG0_Y60_H32` | 0 | 0 | `4.232e-06` |
| `WC_0T_H16` | 723 | 55 | `0.000e+00` |
| `WC_0T_H32` | 1140 | 68 | `0.000e+00` |
| `WC_0T_H48` | 1476 | 91 | `0.000e+00` |

## 3. `REM-E03-S1-01` Causal `ATR240_t` Coverage & `REM-E03-S1-02` 5-Rung Flow Bridge

- **`A2_SB1_MainTF` Full Pool (`28963` D-signals)**: `MISSING_ATR60 = 1`, `WORLD_CLOSE RIGHT_CENSORED = 316`, `R2_NEXT RIGHT_CENSORED = 312`, `R2_NEXT UNFILLED_ENTRY = 45` (`4` censored in `WORLD_CLOSE` + `41` matured in `WORLD_CLOSE`; exact identity = `True`)
- **`A1_SB1_ShortTF` Full Pool (`75910` D-signals)**: `MISSING_ATR60 = 0`, `WORLD_CLOSE RIGHT_CENSORED = 68`, `R2_NEXT RIGHT_CENSORED = 61`, `R2_NEXT UNFILLED_ENTRY = 107` (`7` censored in `WORLD_CLOSE` + `100` matured in `WORLD_CLOSE`; exact identity = `True`)

| View | D Rows (`w128`) | `>= 2020` Raw | Year-End `H32` Excluded | Outer Valid (`Rung 0..4`) | `1`-Bar Maturity Offset | `ATR240` Same-TF Outer | `ATR60@240m` Closed HTF Outer |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `A2_30M_PRIMARY` | 15827 | 9853 | 103 | 9750 | 0 | 9750 (100.00%) | 9750 (100.00%) |
| `A2_60M_HOLD_DIAGNOSTIC` | 2229 | 906 | 0 | 906 | 0 | 906 (100.00%) | 906 (100.00%) |
| `A1_10M_15M_ATTACHMENT` | 70114 | 44586 | 128 | 44458 | 0 | 44458 (100.00%) | 44271 (99.58%) |

### `A2 30m` Primary Outer Evaluation (`9,750` Rows / `1168` Global Unique Waves) 5-Rung Base-Rate Bridge

| Rung | Positive Count | Raw Positive Rate | Wave-Weighted Rate | `CLEAN_ADVANCE` | `EARLY_BREAKDOWN` | `AMBIGUOUS_SAME_BAR` | `UNRESOLVED_DRIFT` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Rung0_E02_Y60_Unilateral_O_t1_2t` | 6863 | 0.7039 | 0.5897 | - | - | - | - |
| `Rung1_FP_R2_NEXT_2T` | 3918 | 0.4018 | 0.3094 | 3918 | 5823 | 5 | 4 |
| `Rung2_FP_R2_NEXT_1T` | 3973 | 0.4075 | 0.3157 | 3973 | 5768 | 7 | 2 |
| `Rung2b_Aux_FP_R2_NEXT_FEE_ONLY_0SLIP` | 4027 | 0.4130 | 0.3214 | 4027 | 5714 | 7 | 2 |
| `Rung3_FP_R2_NEXT_0T_ZeroCost` | 4037 | 0.4141 | 0.3223 | 4037 | 5704 | 7 | 2 |
| `Rung4_Primary_FP_WORLD_CLOSE_0T` | 4038 | 0.4142 | 0.3201 | 4038 | 5704 | 6 | 2 |

## 4. `E03-G3` `H8 / H16` Mathematical Lower Bound & Intra-Wave Partition

| Pool / Intersection | Total | `LB(H8)` | `LB_single(H16)` | `LB_cum(H8 U H16)` | `EXITED_BEFORE_UP_HIT` | `UP_HIT_BEFORE_EXIT` | `SAME_BAR_AMBIG` | `NEVER_HIT` | `RIGHT_CENSORED` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `A2_SB1_MainTF:high_advance_Y60_intersect_L1_L2_full_pool` | 7113 | 1441 | 1290 | 1899 | 2271 | 4812 | 30 | 0 | 0 |
| `A2_SB1_MainTF:high_advance_Y14_intersect_L1_L2_full_pool` | 6954 | 1419 | 1286 | 1877 | 2249 | 4666 | 39 | 0 | 0 |
| `A2_SB1_MainTF:full_pool_all_events_y60` | 28963 | 1765 | 1466 | 2228 | 2724 | 17180 | 53 | 8570 | 436 |
| `A1_SB1_ShortTF:high_advance_Y60_intersect_L1_L2_full_pool` | 17610 | 3174 | 3212 | 4388 | 5293 | 12204 | 113 | 0 | 0 |
| `A1_SB1_ShortTF:high_advance_Y14_intersect_L1_L2_full_pool` | 17246 | 3154 | 3147 | 4340 | 5241 | 11866 | 139 | 0 | 0 |
| `A1_SB1_ShortTF:full_pool_all_events_y60` | 75910 | 3794 | 3578 | 5019 | 6117 | 44074 | 188 | 25162 | 369 |

- **`A2 30m` Outer Wave Multi-Trigger Partition (`1168` waves, `939` multi-trigger)**: `ALL_BREAKDOWN = 399`, `ALL_SURVIVE = 69`, `MIXED_WITHIN_WAVE = 700` (`partition_sum_matches = True`)

## 5. `E03-G1` Blind `191`-Col Parent Graph (`0` Cherry-Picking from `E02`) & Triple Fold Purge

- **Parent Graph Parity with `E02` (`aa5b2d919a532658...`)**: `A2_30M_PRIMARY` kept = `191` cols (`partial_diag = 37`, `OBS-E02-01` proxies excluded = `4`, `< 60%` `HOLD` slots = `18`, `max R^2 on V1_spline = 0.484280 < 0.50`, `zero_cherry_picking_from_e02_scores = True`)
- **Triple Fold Purge (`A2 30m`)**: outer eval rows = `9750`, unique waves = `1176`, `zero_shared_waves_all_folds = True`, `zero_maturity_breach_all_folds = True`

## 6. `REM-E03-S1-03` 1% (`N=20`) Dual-Column Benchmark, `294w/yr` Oracle Ceiling & L-Tier Budget

- **Disjoint `P1` Calibration (`~40%` `CLEAN_ADVANCE` 32-bar paths)**: `1delta (+0.010)` `beta = 0.012656` (`achieved = 0.010045`, `294.0w/yr` Oracle power ceiling = `77.96% < 80%`, `S2-G1` `HOLD` rule required = `True`); `2delta (+0.020)` `beta = 0.018750` (`achieved = 0.020039`)
- **Extrapolated `Step 2` (`15 x N=2,000 = 30,000` reps, `1.25x` safety)**: `7.2481` core-hours / `57.6` limit; `6`-core wall = `1.2080` hours / `9.6` limit

| Environment | Role | Base Rate | Marginal `G1` Rej (`/20`) | Marginal Full `G1` (`/20`) | Joint NI Prom (`/20`) | `STOP_CONFIG` Intercept (`/20`) | Mean `dAUC` | Mean `dEB` | Mean `dR_clip` | Extrap `N=2000` Core-h |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `REAL_A2_30M_BLIND_WC_V3B` | `FPR` | 0.4265 | 0 | 0 | 0 | 12 | -0.00894 | +0.01141 | -0.02941 | 0.5456 |
| `SYNTH_N0_V3A` | `FPR` | 0.3613 | 0 | 0 | 0 | 10 | -0.00503 | +0.00475 | +0.00113 | 0.4391 |
| `SYNTH_N0_V3B` | `FPR` | 0.3962 | 1 | 1 | 1 | 8 | -0.00215 | -0.00278 | +0.00918 | 0.3994 |
| `SYNTH_N1_V3A` | `FPR` | 0.3572 | 1 | 1 | 0 | 9 | -0.00039 | +0.00170 | +0.00335 | 0.4276 |
| `SYNTH_N1_V3B` | `FPR` | 0.3963 | 1 | 1 | 0 | 9 | -0.00077 | +0.00015 | -0.00042 | 0.3868 |
| `SYNTH_N2_V3B` | `FPR` | 0.4504 | 0 | 0 | 0 | 5 | -0.00229 | +0.00275 | -0.00621 | 0.4811 |
| `SYNTH_N2_STEP_V3B` | `FPR` | 0.3372 | 1 | 0 | 0 | 5 | -0.00110 | +0.00181 | -0.00322 | 0.4061 |
| `SYNTH_N3_V3A` | `FPR` | 0.3562 | 1 | 1 | 0 | 9 | -0.00078 | -0.00122 | +0.01897 | 0.4279 |
| `SYNTH_N3_V3B` | `FPR` | 0.4005 | 0 | 0 | 0 | 7 | +0.00051 | -0.00104 | +0.00573 | 0.3806 |
| `SYNTH_N4_V3B` | `FPR` | 0.4749 | 0 | 0 | 0 | 5 | -0.00237 | +0.00414 | -0.01290 | 0.4455 |
| `SYNTH_P2_COUNTEREXAMPLE` | `FPR` | 0.5744 | 0 | 0 | 0 | 9 | -0.00338 | +0.00547 | -0.03721 | 0.4329 |
| `SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE` | `COUNTEREXAMPLE_NI` | 0.1703 | 20 | 20 | 0 | 20 | +0.14213 | +0.23419 | -0.25991 | 0.4344 |
| `SYNTH_P1_DELTA` | `POWER_FINITE_500W` | 0.4054 | 15 | 4 | 2 | 0 | +0.00817 | -0.00625 | +0.03850 | 0.4501 |
| `SYNTH_P1_2DELTA` | `POWER` | 0.4063 | 19 | 18 | 17 | 0 | +0.01761 | -0.01490 | +0.08695 | 0.4441 |
| `SYNTH_P1_DELTA_1500W` | `POWER` | 0.4054 | 20 | 6 | 6 | 0 | +0.00899 | -0.00721 | +0.03969 | 1.1469 |

## 7. `P1-05` Attribution, Blind `v3B` Mehler ICC & Cross-Process Determinism

- **`P1-05` Closed-Loop Proof**: `N2_STEP` false pass count = `0/4`; `P1 (2delta)` pass count = `4/4`
- **Blind `v3B` Mehler ICC Recovery (`real_e03_labels_touched = False`)**: calibrated `(v_wave, v_block) = (0.3644, 0.1478)`, `zero_shared_natural_wave_id = True`, `dependency_reproduced_ok = True`
- **Cross-Process Determinism (`OMP_NUM_THREADS=1`)**: `5` runs compared across fresh processes, `discrete_diff_count = 0`, `max_abs_float_diff = 0.0` (`bit_exact_zero_diff = True`)
- **Step 1 Measured Resource Usage**: wall = `6.77` min, CPU = `0.1091` core-hours, peak RSS = `929.20` MiB
