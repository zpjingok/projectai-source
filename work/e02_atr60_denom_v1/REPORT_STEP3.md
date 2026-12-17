# E02 Step 3 · Single-Shot Outer-Fold Unblinding & Scientific Closure Report (`WO-R2-ATR60-02 A` · Path 1A)

## 1. Executive Decision Header
- **Work Order & Stage**: `E02` / `STEP_3_SINGLE_SHOT_OUTER_UNBLIND_CLOSURE` (`E02_STEP3_OUTER_UNBLIND_CLOSURE`)
- **Engineering Status**: `E02_STEP3_CLOSURE_READY` (`PENDING_INDEPENDENT_REVIEW`)
- **Inherited Step 2 Calibration Status**: `CALIBRATION_PASS(E02_A2_30M_PIPELINE_WITH_S2_G1_294W_1DELTA_HOLD_RULE)` (parent commit `62434ca5212607b941dd4940dbafd3926ace77fe`)
- **Primary `m=1` Scientific Verdict**: **`HOLD`** (`HOLD_UNDERPOWERED_AT_1DELTA_294W`)
- **Locked `δ` Target & Zero Tuning**: `δ = +0.010` | `zero_post_unblind_tuning = True` | `forecasts_frozen_before_outer_scoring = True`
- **Protected Assets & Readonly Ledger**: `87/87` unchanged (`True`) | `runs/evolution_ledger.jsonl` = `317` lines (`ce12cc2e1a53...`)
- **Governance Inheritance**: `FILL_BRIDGE_G0 = BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `HISTORICAL_INCIDENT = INC-E01-S2-01` | `e02_new_locked_domain_exposure = False`
- **Resource Budget (L-Tier)**: Step 3 `163.8s` (`0.0436` core-h, RSS `1103.84 MiB`); Step 2+3 cumulative `3.3865h / 9.6h` wall, `14.7456 / 57.6` core-h (`within_budget=True`).

## 2. `A2 30m` Primary (`15,827` D rows / `9,750` Outer Eval rows / `1,176` Waves = `294.0` waves/yr)
### 2.1 New `2×2` Cross-Evaluation Matrix (`20,000`-Draw Dual-Cluster Bootstrap)
| Train -> Eval Cell | `V0` AUC | `V1` AUC | `V0+Sparse` vs `V0` ΔAUC | `V1+Sparse` vs `V1` ΔAUC | 2-Sided 95% CI | 1-Sided 95% LB | 1-Sided 95% UB | `p` (1-sided) | Brier `V1->Cand` |
|---|---:|---:|---:|---:|---|---:|---:|---:|---|
| Train_Y14__Eval_Y14 | 0.57499 | 0.57432 | -0.02018 | -0.02213 | [-0.03842, -0.00636] | -0.03590 | -0.00880 | 0.9971 | 0.24172 -> 0.24215 |
| Train_Y14__Eval_Y60 | 0.52637 | 0.52658 | -0.00684 | -0.00873 | [-0.02497, +0.00713] | -0.02256 | +0.00473 | 0.8915 | 0.24494 -> 0.24342 |
| Train_Y60__Eval_Y14 | 0.53028 | 0.52600 | -0.01355 | -0.01209 | [-0.03567, +0.01043] | -0.03169 | +0.00683 | 0.8983 | 0.24247 -> 0.24209 |
| **Train_Y60__Eval_Y60 (PRIMARY m=1)** | 0.52439 | 0.52170 | -0.00716 | -0.00472 | [-0.02840, +0.01779] | -0.02460 | +0.01423 | 0.6866 | 0.24243 -> 0.24198 |

### 2.2 Sole Primary `m=1` (`Train Y60 -> Eval Y60`) Gate, Sensitivities, Yearly & Per-Symbol Robustness
- **Point ΔAUC**: `-0.00472` (`V1=0.52170` -> `V1+Sparse=0.51698`, Brier skill `+0.00185`)
- **Conservative Dual-Cluster Bounds**: 2-sided 95% `[-0.02840, +0.01779]` | 1-sided 95% LB `-0.02460` | 1-sided 95% UB `+0.01423` | `p_one = 0.68662`
- **S2-G1 `294w/yr` Upper-Bound Check (`δ = +0.010`)**: `two_sided_95_upper < 0.010 = False` | `one_sided_95_upper < 0.010 = False` | `upper_bounds_agree = True`
- **Yearly ΔAUC (`2020..2023`, pos=2/4)**: `2020: -0.04608`, `2021: -0.01979`, `2022: +0.02326`, `2023: +0.02372`
- **Within `(symbol × year × tf)` Pair-Weighted ΔAUC**: `-0.00209` (`20/39` positive strata)
- **Leave-One-Symbol-Out Min ΔAUC & Retention**: min `-0.00472` | retention `0.0000` | per-symbol L1O: `-CZCE.OI: -0.00164`, `-CZCE.SA: -0.00651`, `-DCE.jm: -0.00287`, `-DCE.lh: -0.00233`, `-DCE.p: -0.01038`, `-INE.sc: -0.00908`, `-SHFE.ni: +0.00078`, `-SHFE.ru: -0.00701`, `-SHFE.sn: -0.01234`, `-SHFE.sp: +0.00317`
- **4 Weighting Sensitivities (ΔAUC)**: `wave_1/n=-0.00472` | `event_eq=-0.00661` | `first_sig/wave=-0.02801` | `one_vote/wave=+0.03064`
- **G2 Reliability & Top 30%**: ECE `V1=0.04792` -> `Cand=0.03397` (slope `0.3113` -> `0.3755`) | Top 30% lift `V1=1.0531` -> `Cand=1.0189`
- **Selected Top-5 Frequency (`Train Y60`, 4 folds)**: `S_compact_16D__ma10_slope` (1/4), `W1_block_a_kin__a_accel2b_50` (3/4), `W1_block_a_kin__a_accel_state_120` (1/4), `W1_block_a_kin__a_accel_state_60` (3/4), `W1_block_b_order__b_dtau_5_10` (1/4), `W1_block_b_order__b_order_sign_5_10` (1/4), `W1_block_b_order__b_sig_slow_mid_fast` (1/4), `W1_block_b_order__b_sig_sync_ignition` (3/4), `W1_block_c_rail__rail_10_20_c2_damping` (1/4), `W1_block_d_fan__fan_long_expand_state` (1/4), `W1_block_d_fan__fan_long_width` (1/4), `W1_block_f_exitwin__f_prob_50_1` (1/4), `W1_block_f_exitwin__f_relief_120_3` (1/4), `W1_block_f_exitwin__f_relief_5_1` (1/4)

## 3. Legacy Score Bridge (`r2p_oof_predictions.parquet` `< 2024` Pushdown, `A2 30m` `9,750` Rows)
- **Label Parity & Base Rates**: `y14_obs01b_vs_legacy_y_primary_mismatches = 0` | Wave-weighted base rate `Y14 = 0.59024` vs `Y60 = 0.58970`
- **2×2 Label Migration (`Y14 -> Y60`)**: `0->0: 2717 (39.05%w)`, `0->1: 191 (1.93%w)`, `1->0: 170 (1.98%w)`, `1->1: 6672 (57.04%w)`
| Frozen Legacy Score | 4-yr AUC (`Y14`) | 4-yr AUC (`Y60`) | Shift (`Y60 - Y14`) | Brier (`Y14 -> Y60`) |
|---|---:|---:|---:|---|
| `prob_ElasticNet_Sparse_PureAll` | 0.56099 | 0.52079 | -0.04020 | 0.24051 -> 0.24259 |
| `prob_GBDT_Compact_Pure46` | 0.55696 | 0.52866 | -0.02830 | 0.24071 -> 0.24347 |
| `prob_GBDT_Full_T624` | 0.52695 | 0.51867 | -0.00828 | 0.24335 -> 0.24406 |
| `prob_R_full` | 0.55210 | 0.52906 | -0.02304 | 0.24187 -> 0.24316 |
| `prob_R_pure_plus_tf` | 0.55218 | 0.52970 | -0.02247 | 0.24170 -> 0.24238 |
| `prob_R_vol_only` | 0.55916 | 0.53296 | -0.02620 | 0.24175 -> 0.24224 |
| `prob_TrainOnly_Top5_Pure` | 0.57476 | 0.53063 | -0.04414 | 0.23999 -> 0.24349 |
| `prob_TwoStage_BlockStack_Pure11` | 0.56042 | 0.52597 | -0.03444 | 0.24420 -> 0.24721 |

## 4. `P1-05` Fixed Volatility Attribution Gate (`A2 30m` · `Train Y60 -> Eval Y60`)
- **`P1-05` Verdict**: **`PRIMARY_V1_BELOW_G1_NO_PROMOTION`** | `v1_underfit_flag (>=0.005) = False` | `strong_control_proxy_hold (>=0.005) = False`
- **Within `(year × TF × train q quintile)` Pair-Weighted ΔAUC**: `-0.00304` (`20/20` strata, positive=False)
| Paired Attribution Comparison | Base AUC | Cand AUC | 4-yr ΔAUC | 1-Sided 95% LB | 2-Sided 95% CI | `p` (1-sided) | Retention vs V1 |
|---|---:|---:|---:|---:|---|---:|---:|
| V1+Sparse vs V1 | 0.52170 | 0.51698 | -0.00472 | -0.02460 | [-0.02840, +0.01779] | 0.6866 | 1.0000 |
| V1_SPLINE+Sparse vs V1_SPLINE | 0.52004 | 0.51705 | -0.00299 | -0.02192 | [-0.02552, +0.01822] | 0.6201 | 0.0000 |
| V_vol_tree+Sparse vs V_vol_tree | 0.50485 | 0.52047 | +0.01561 | -0.00203 | [-0.00547, +0.03608] | 0.0685 | 0.0000 |
| Proxy(raw q) vs V1 [NegCtrl] | 0.52170 | 0.52329 | +0.00159 | -0.00313 | [-0.00402, +0.00697] | 0.2777 | — |
| Proxy(raw q) vs V1_SPLINE [NegCtrl] | 0.52004 | 0.52175 | +0.00171 | -0.00297 | [-0.00390, +0.00701] | 0.2579 | — |
| Proxy(raw q) vs V_vol_tree [NegCtrl] | 0.50485 | 0.50485 | +0.00000 | +0.00000 | [+0.00000, +0.00000] | 1.0000 | — |

## 5. Right-Tail Top 10% Natural-Wave Recall Protection (`A2 30m` · `Train Y60 -> Eval Y60`)
- **Overall Right-Tail Protection Passed**: `False`
| Alert Budget Mode | Tail Waves (4yr) | Recall `V1` | Recall `Cand` | Recall Diff | Retention | 1-Sided 95% LB | Missed `V1->Cand` | Passed |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| `CAUSAL_TRAIN_FOLD_70TH_PCT_THRESHOLD` | 120 | 0.3081 | 0.2105 | -0.0976 | 0.6833 | -0.1691 | 81 -> 96 | `False` |
| `FOLD_EQUAL_TOP30PCT_RANKING` | 120 | 0.4433 | 0.3162 | -0.1272 | 0.7132 | -0.2144 | 68 -> 84 | `False` |

## 6. 10-Block Morphology Diagnostics (`m=10` Holm-Bonferroni, Diagnostic Only — Zero Imputation)
| Block | Primary Finite Cols | Single-Block ΔAUC vs V1 | `p_raw` | `p_Holm (m=10)` | Holm Rej | LOO Full-Minus-NoBlock ΔAUC | Non-Imputed Finite Subset (cov% / ΔAUC) |
|---|---:|---:|---:|---:|---:|---:|---|
| `K_phys` | 7 | -0.00074 | 0.5351 | 1.0000 | `False` | +0.00000 | 100.00% (all finite) |
| `S_compact_16D` | 15 | +0.00569 | 0.2611 | 1.0000 | `False` | +0.00035 | 100.00% (all finite) |
| `T_compact_14D` | 14 | +0.01279 | 0.0822 | 0.8225 | `False` | +0.00000 | 100.00% (all finite) |
| `W1_block_a_kin` | 21 | +0.00417 | 0.3278 | 1.0000 | `False` | +0.00185 | 100.00% (all finite) |
| `W1_block_a_subwave` | 5 | +0.00382 | 0.3001 | 1.0000 | `False` | +0.00000 | 100.00% (all finite) |
| `W1_block_a_timing` | 15 | +0.00856 | 0.1316 | 1.0000 | `False` | +0.00000 | 70.25% / +0.01766 |
| `W1_block_b_order` | 6 | +0.00826 | 0.1940 | 1.0000 | `False` | +0.00245 | 70.84% / +0.01374 |
| `W1_block_c_rail` | 36 | -0.00108 | 0.5598 | 1.0000 | `False` | -0.00143 | 70.00% / +0.00251 |
| `W1_block_d_fan` | 12 | +0.00053 | 0.4665 | 1.0000 | `False` | -0.00332 | 99.56% / +0.00331 |
| `W1_block_f_exitwin` | 60 | +0.00291 | 0.3800 | 1.0000 | `False` | +0.00169 | 100.00% (all finite) |

## 7. Isolated Diagnostic & Independent Attachment Tables (Zero Mixing With `A2 30m` Primary)
### 7.1 `A2 60m` (`HOLD_PARTIAL_CACHE_24P59PCT`, `2,229` D rows / `906` Outer Eval rows)
- **Disposition**: `HOLD_PARTIAL_CACHE_24P59PCT` (`mixed_into_primary_vote = False`; `A2 240m = HOLD_ZERO_W128_CACHE_0P00PCT`)
- **Diagnostic `Train Y60 -> Eval Y60`**: `V1=0.62735` -> `V1+Sparse=0.55326`, `ΔAUC=-0.07409` (2-sided 95% `[-0.15050, +0.00500]`, `p=0.9754`)

### 7.2 `A1 10m/15m` Independent Short-TF Attachment (`70,114` D rows / `44,458` Outer Eval rows, `OBS-E02-02` `TF×*` Retained)
- **Disposition**: `INDEPENDENT_SHORT_TF_ATTACHMENT_NEVER_MIXED_WITH_A2` | `tf_interactions_retained_per_obs_e02_02 = True`
- **`Train Y60 -> Eval Y60`**: `V1=0.53227` -> `V1+Sparse=0.53797`, `ΔAUC=+0.00571` (2-sided 95% `[-0.00305, +0.01444]`, 1-sided LB `-0.00162`, `p=0.1010`, `full_g1=False`)
- **`Train Y14 -> Eval Y14` (ref)**: `ΔAUC=-0.00060` (`p=0.5806`) | **`A1` `P1-05` Verdict (`Y60`)**: `PRIMARY_V1_BELOW_G1_NO_PROMOTION` (spline ret `0.7133`, tree ret `2.0620`, proxy vs V1 `-0.00084`, proxy vs spline `-0.00276`, proxy vs tree `+0.00063`)
- **`A1` Per-TF Split (`Y60`)**: `10m ΔAUC=+0.00957` | `15m ΔAUC=+0.00444` | `Right-Tail Passed=False`

## 8. `OBS-01b` Bidirectional Integer-Tick Rational Audit (`Y14 /14` & `Y60 /60`)
| View | Rows | Max MFE Tick Err | Max ATR14 Tick Err | `Y14` Narrow Hits / Flips | `Y14` Min Margin | `Y60` Narrow Hits / Flips | `Y60` Min Margin |
|---|---:|---:|---:|---|---:|---|---:|
| `A2_30M_PRIMARY` | 15827 | 3.638e-12 | 2.207e-13 | 0 / 0 | 1.401e-04 | 0 / 0 | 1.006e-04 |
| `A2_60M_HOLD_DIAGNOSTIC` | 2229 | 5.002e-12 | 2.451e-13 | 0 / 0 | 6.618e-04 | 0 / 0 | 2.650e-03 |
| `A1_SHORT_TF_10M_15M` | 70114 | 3.638e-12 | 4.157e-13 | 0 / 0 | 1.168e-04 | 0 / 0 | 2.288e-05 |

## 9. `BLUEPRINT_RC2.md` §10 Downstream Work-Order Eligibility Matrix (`S3-G3`)
| Work Order | Line | Eligible After E02 Acceptance | Status | Blueprint §10 Basis |
|---|---|---|---|---|
| `E03` | `R2_DENOMINATOR_AND_PATH` | `True` | `ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER` | BLUEPRINT_RC2 §05 E02 L349 & §10: E02 outcome (whether REVIEW, HOLD, or STOP_CONFIG) NEVER vetoes E03 WORLD_CLOSE 4-state first-passage path verification; E02+E03 jointly diagnose whether path outperforms endpoint. |
| `E04` | `R2_POST_EXIT_DRIFT` | `True` | `ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER` | BLUEPRINT_RC2 §02 & §10: E04 depends only on E01 verified exit keys & paths; independent of E02 endpoint increment. |
| `W20` | `W_FIRST_CONTRACTION_CENSUS` | `True` | `ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER` | BLUEPRINT_RC2 §02 & §10: Independent all-bar contraction census (G0 + measurability only) using E01 Layer-1 adapter. |
| `U20` | `U_ALLBAR_BASELINE` | `True` | `ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER` | BLUEPRINT_RC2 §02 & §10: Independent all-bar world baseline using E01 Layer-1 clock/prefix interface. |
| `R20` | `R_REPRESENTATION_INTERFACE` | `True` | `ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER` | BLUEPRINT_RC2 §02 & §10: Independent representation pipeline using E01 clock/isolation interface (CPU only until R21). |
| `H20` | `H_HANDDRAWN_ANCHOR_AUDIT` | `True` | `ELIGIBLE_TO_APPLY_UNDER_ADDENDUM_REV1_1` | BLUEPRINT_RC2 §06 H20 & ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1: Independent hand-drawn anchor census & blind-Y bucketing (skipping A24 2024 before load, <=t dimensionless templates only). |
| `X20` | `CANDIDATE_FREEZE_BRIDGE` | `False` | `BLOCKED_PENDING_E03_OR_INDEPENDENT_PRICE_INCREMENT` | BLUEPRINT_RC2 §02 & §10: E02 tests unilateral H32 endpoint only; even if E02 were positive (e02_positive=False), direct entry promotion requires E03 path/breakdown clearance or independent W/U/R/H increment. |
| `A31-A35_AND_V41` | `EXECUTION_AND_PORTFOLIO_BACKTEST` | `False` | `BLOCKED_BY_UNSIGNED_FILL_BRIDGE_G0` | E01/E02 hard constraint: FILL_BRIDGE_G0=BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED; core_v2 fill-bridge remediation & X20 required first. |

