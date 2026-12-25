# E03 Step 3 Closure Report — `WORLD_CLOSE` 4-State First-Passage, 5-Rung Origin/Friction Bridge, Forensics & Joint Non-Inferiority Adjudication

## 1. Executive Adjudication, Non-Overwrite Conservation & Freeze Audit (`S3-G1 .. S3-G5`)

- **Work Order & Stage**: `E03` (`WO-R2-ATR60-02_B_WORLD_CLOSE_FIRST_PASSAGE_AND_NONINFERIORITY_PATH_1A`) · `STEP_3_SINGLE_SHOT_OUTER_UNBLIND_CLOSURE`
- **Parent Approved Step 2 Commit**: `c5cd953f14ed9b160f7334e2df5d1e62a08b705b` (`E03_STEP2_REVIEW.zip` SHA-256 `6053fc0678770a075eaaadaf62bf192fa165376715573fcc5f7d5b2c503dc29b`)
- **Inherited Step 2 Calibration**: `CALIBRATION_PASS(E03_A2_30M_WORLD_CLOSE_JOINT_NI_PIPELINE_WITH_S2_G1_294W_HOLD_RULE)`
- **Primary (`m=1`, `A2 30m WORLD_CLOSE 0t H32`) Scientific Verdict**: **`STOP_CONFIG`** (`STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED`; Step 2 locked core output = `STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED`)
- **Primary Point & Paired Bounds (`20,000` Dual-Cluster Draws)**: `AUC(V1) = 0.51638`, `AUC(V1+Top5) = 0.50215`, `mean 4yr ΔAUC = -0.01423`, `1-sided 95% LB = -0.03862`, `1-sided 95% UB = +0.00988`, `2-sided 95% CI = [-0.04313, +0.01491]`, `p_one = 0.8698`
- **Freeze-Before-Score Audit (`S3-G1`)**: `forecasts_frozen_before_outer_scoring = True`, `zero_post_unblind_tuning = True`, `n_frozen_arm_vectors = 70`, `manifest_hash = b13dd1231f3d18f2...`
- **Protected Assets & Global Ledger (`S3-G5`)**: `165/165` unchanged (`all_protected_unchanged = True`); `runs/evolution_ledger.jsonl` `318` lines readonly (`c979ba659cee3795cd1b02a9f4304cb0ec034677fdcde59ee26616431175e614`)
- **Governance & Exposure**: `FILL_BRIDGE_G0 = BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` (`a31_a35_v41_unblocked = False`); `INC-E01-S2-01` inherited verbatim; `tq_pro_archive_reopened_in_step3 = 0`, `post_2023_rows_materialized = 0`

## 2. Primary `A2 30m` `WORLD_CLOSE` Baseline Controls & `AMBIGUOUS_SAME_BAR` 5-Mode Sensitivity (`S3-G2`)

| Control Contract (`A2 30m WORLD_CLOSE`, `9,750` Outer Rows) | Base AUC | Cand AUC | `ΔAUC` | 1-Sided 95% LB | 1-Sided 95% UB | `p_one` | Brier (Cand / Base) | Pos Years |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: |
| Primary `R2_DECISION_V0_V1` (`V1+Top5 vs V1`, `m=1`) | 0.51638 | 0.50215 | -0.01423 | -0.03862 | +0.00988 | 0.8698 | 0.21955 / 0.21980 | 2/4 |
| Primary `R2_DECISION_V0_V1` (`V0+Top5 vs V0`) | 0.51437 | 0.49645 | -0.01792 | -0.04085 | +0.00534 | 0.9229 | 0.21960 / 0.22022 | 2/4 |
| Primary `R2_DECISION_V0_V1` (`V1 vs V0`) | 0.51437 | 0.51638 | +0.00201 | -0.00687 | +0.01130 | 0.3876 | 0.21980 / 0.22022 | 3/4 |
| Pure-World `V1_R2_STRIPPED_BQ` (`b=log(A/C), q`) | 0.48918 | 0.48906 | -0.00012 | -0.02393 | +0.02419 | 0.5115 | 0.21966 / 0.21951 | 2/4 |
| HTF-World `V1_WORLD_HTF_BQ` (`same_tf ATR240`) | 0.49438 | 0.48027 | -0.01411 | -0.03868 | +0.00958 | 0.8474 | 0.21966 / 0.21958 | 2/4 |
| HTF-World `V1_WORLD_HTF_BQ` (`closed 240m ATR60`) | 0.48574 | 0.48231 | -0.00343 | -0.02782 | +0.01982 | 0.5931 | 0.21969 / 0.21963 | 2/4 |

- **`AMBIGUOUS_SAME_BAR` Flip Audit (`6/9,750` outer rows)**: `direction_flipped = False`, `max_abs_delta_shift_vs_primary = 0.00047200`; drop = `-0.01407`, as_pos_1 = `-0.01375`, as_neg_0 (primary) = `-0.01423`, resolved-only (`CLEAN` vs `EB`, `n=9742`) = `-0.01405`.
- **Horizon Sensitivity (`H16 / H48 WORLD_CLOSE`)**: `H16` (`n=9750`, `UNRESOLVED=111`) `ΔAUC = -0.00028` (`p=0.5167`); `H48` (`n=9734`, `RIGHT_CENSORED_EXCLUDED=16`) `ΔAUC = -0.01542` (`p=0.8901`).

## 3. Five-Rung Origin & Friction Decomposition Bridge (`A2 30m` Common `9,750` Rows, `0` Right-Censored)

| Rung | Target Definition | Wave-Wt Base Rate | `AUC(V0)` | `AUC(V1)` | `AUC(V1+Top5)` | `ΔAUC (V1+Top5 vs V1)` | 1-Sided 95% LB | 1-Sided 95% UB | `p_one` |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Rung0_Legacy_Y14_Unilateral_O_t1_2t` | Legacy Y14 (O_{t+1}, 2t, unilateral MFE >= 1.5 ATR14) | 59.02% | 0.57499 | 0.57432 | 0.55219 | -0.02213 | -0.03591 | -0.00880 | 0.9971 |
| `Rung0_E02_Y60_Unilateral_O_t1_2t` | E02 Y60 (O_{t+1}, 2t, unilateral MFE >= 1.5 ATR60) | 58.97% | 0.50019 | 0.49513 | 0.50031 | +0.00517 | -0.01465 | +0.02419 | 0.3181 |
| `Rung1_FP_R2_NEXT_2T` | First-Passage R2_NEXT 2t (O_{t+1}, +1.5 A net / -1.0 A price) | 30.94% | 0.47986 | 0.48741 | 0.48232 | -0.00509 | -0.03213 | +0.02213 | 0.6252 |
| `Rung2_FP_R2_NEXT_1T` | First-Passage R2_NEXT 1t (O_{t+1}, +1.5 A net / -1.0 A price) | 31.57% | 0.49675 | 0.49240 | 0.48374 | -0.00866 | -0.03544 | +0.01831 | 0.7156 |
| `Rung2b_Aux_FP_R2_NEXT_FEE0SLIP` | Aux First-Passage R2_NEXT fee-only 0-slippage | 32.14% | 0.51382 | 0.51307 | 0.48630 | -0.02677 | -0.05755 | +0.00414 | 0.9257 |
| `Rung3_FP_R2_NEXT_0T` | First-Passage R2_NEXT 0t (O_{t+1}, zero cost) | 32.23% | 0.51501 | 0.51411 | 0.49691 | -0.01720 | -0.04218 | +0.00845 | 0.8730 |
| `Rung4_Primary_FP_WORLD_CLOSE_0T` | SOLE PRIMARY (m=1) First-Passage WORLD_CLOSE 0t (C_t, zero cost) | 32.01% | 0.51437 | 0.51638 | 0.50215 | -0.01423 | -0.03862 | +0.00988 | 0.8698 |

## 4. Five-Gate Joint Non-Inferiority & Right-Tail Protection Audit (`S3-G3`)

| Alert Budget Mode (`30%` Budget) | Top-10% Tail Recall Diff (LB / Ret) | Early-Break Rate Diff `ΔP(EB)` (`1s 95% UB <= +1.0pp`) | `r_clip [-3,+8]` Diff (`1s 95% LB >= -0.05 A`) | Unclipped `r_H32` Diff | Winsor `[1%,99%]` Diff |
| :--- | :--- | :--- | :--- | ---: | ---: |
| `causal_train_q70` | `+8.71pp` (`LB=+1.50pp`, `ret=135.3%`, `pass=True`) | `+6.04pp` (`UB=+11.83pp`, `pass=False`, `stop=True`) | `-0.2208 A` (`LB=-0.5175 A`, `pass=False`, `stop=True`) | -0.2627 A | -0.2862 A |
| `fold_equal_top30` | `+3.00pp` (`LB=-4.65pp`, `ret=111.5%`, `pass=True`) | `+0.58pp` (`UB=+3.21pp`, `pass=False`, `stop=False`) | `-0.1091 A` (`LB=-0.3005 A`, `pass=False`, `stop=True`) | -0.1096 A | -0.1252 A |

## 5. `P1-05` Strong Volatility Attribution & `10`-Block Holm Diagnostics (`m=10`)

- **`P1-05` Attribution (`A2 30m WORLD_CLOSE`, `20,000` draws)**: verdict = `HOLD_STRONG_CONTROL_PROXY_GE_0P005`; `V1_SPLINE` `ΔAUC = -0.01002` (retention `0.000`), `V_vol_tree` `ΔAUC = +0.00832` (retention `0.000`), raw-`q` proxy vs `V1 / V1_SPLINE / V_vol_tree` = `+0.00286 / +0.00519 / +0.00000`, within `(year x TF x q_quintile)` `ΔAUC = -0.01841`.

| Morphology Block (`m=10` Holm Diagnostic Only) | Cols | Single-Block `ΔAUC` | `p_raw` | `p_Holm (m=10)` | Holm Rej | L1BO `ΔAUC` |
| :--- | ---: | ---: | ---: | ---: | :--- | ---: |
| `K_phys` | 7 | -0.00578 | 0.7825 | 1.0000 | `False` | -0.01423 |
| `S_compact_16D` | 15 | +0.00836 | 0.1800 | 1.0000 | `False` | -0.01252 |
| `T_compact_14D` | 14 | +0.01481 | 0.0609 | 0.6090 | `False` | +0.00140 |
| `W1_block_a_kin` | 21 | -0.03266 | 0.9751 | 1.0000 | `False` | +0.00482 |
| `W1_block_a_subwave` | 5 | -0.02446 | 0.9070 | 1.0000 | `False` | -0.00075 |
| `W1_block_a_timing` | 15 | -0.02240 | 0.9613 | 1.0000 | `False` | -0.01423 |
| `W1_block_b_order` | 6 | +0.00082 | 0.4570 | 1.0000 | `False` | -0.01423 |
| `W1_block_c_rail` | 36 | +0.00615 | 0.2650 | 1.0000 | `False` | -0.01177 |
| `W1_block_d_fan` | 12 | -0.00345 | 0.6709 | 1.0000 | `False` | -0.00075 |
| `W1_block_f_exitwin` | 60 | +0.00517 | 0.2927 | 1.0000 | `False` | -0.00095 |

## 6. Three Mandatory Path Forensics (`HAZ-E03-01` Isolated), `A2 60m HOLD` & `A1 10m/15m` Attachments (`S3-G4`)

- **Forensic 1 (`4-State x Legacy L1..L4`, `HAZ-E03-01` Strict Isolation)**: `haz_e03_01_cross_fold_nostall_banned_from_training_and_filtering = True`; `CLEAN_ADVANCE` outer median hit bar = `3.0`, median `r_H32` = `+1.678 A`; `EARLY_BREAKDOWN` outer median hit bar = `3.0`, median `r_H32` = `-0.920 A`.
- **Forensic 2 (Intra-Wave Multi-Trigger Dissection, `1,168` outer waves)**: `ALL_BREAKDOWN = 399`, `ALL_SURVIVE = 69`, `MIXED_WITHIN_WAVE = 700`; First-Signal-Per-Wave `ΔAUC = +0.01207` vs Equal-Wave-Wt Primary `ΔAUC = -0.01423`; `MIXED_WITHIN_WAVE` early-vs-late first-signal `ΔAUC = +0.01367` vs last-signal `ΔAUC = +0.00210`, within-wave pairwise concordance diff = `+0.00513`; `first_signal_neg_late_warning = False`.
- **Forensic 3 (`H8 <= H16 <= EXITED_BEFORE_UP_HIT` Closure)**: `A2 Y60 ∩ (L1+L2)`: `H8=1441 <= H16_cum=1899 <= EXITED_BEFORE_UP_HIT=2271` (`partition_closed=True`); `A1 Y60 ∩ (L1+L2)`: `H8=3174 <= H16_cum=4388 <= EXITED_BEFORE_UP_HIT=5293` (`partition_closed=True`).
- **`A2 60m` Isolated `HOLD` Appendix (`HOLD_PARTIAL_CACHE_24P59PCT`, `n_outer=906`)**: `WORLD_CLOSE` `ΔAUC = -0.02478` (`p_one = 0.7328`, never pooled into primary vote).
- **`A1 10m/15m` Independent Short-TF Attachment (`n_outer=44458`, `79` high-friction `c/A>=0.5` stress rows retained)**: `WORLD_CLOSE` `ΔAUC = +0.01498` (`1s 95% LB = -0.00153`, `1s 95% UB = +0.02950`, `p_one = 0.0445`); `A1` `fold_equal_top30` `ΔP(EB) = -2.05pp`, `ΔE[r_clip] = +0.0508 A`.

## 7. `BLUEPRINT_RC2.md` §10 Downstream Transition Matrix & L-Tier Cumulative Budget

| Downstream Work Order | Line | Eligible After `E03` Acceptance | Status |
| :--- | :--- | :--- | :--- |
| `X20` | `R2_CANDIDATE_FREEZE_BRIDGE` | `False` | `BLOCKED_E03_NOT_REVIEW_NO_DIRECT_ENTRY_MORPHOLOGY_PROMOTION` |
| `E04` | `R2_POST_EXIT_DRIFT` | `True` | `ELIGIBLE_TO_APPLY_PENDING_D86_OR_ZPJ_ORDER` |
| `W20` | `W_FIRST_CONTRACTION_CENSUS` | `True` | `ELIGIBLE_TO_APPLY_PENDING_D86_OR_ZPJ_ORDER` |
| `U20` | `U_UNCONDITIONAL_60M_BIG_MOVE_CENSUS` | `True` | `ELIGIBLE_TO_APPLY_PENDING_D86_OR_ZPJ_ORDER` |
| `R20` | `R_REGIME_STRUCTURE_CENSUS` | `True` | `ELIGIBLE_TO_APPLY_PENDING_D86_OR_ZPJ_ORDER` |
| `H20` | `H_HAND_DRAWN_ANCHOR_CENSUS` | `True` | `ELIGIBLE_TO_APPLY_REQUIRES_ZPJ_ORDER_AND_ADDENDUM_REV1_1` |
| `A31_A35_AND_V41` | `ACCOUNT_BACKTEST_AND_REAL_EXECUTION` | `False` | `HARD_BLOCKED_BY_UNSIGNED_FILL_BRIDGE_G0` |

- **L-Tier Cumulative Budget (`Step 1 + Step 2 + Step 3`)**: Step 3 wall = `2.61 min` (`0.0435h`), CPU = `0.0419` core-h; cumulative `Step 1 + 2 + 3` wall = `3.2141h / 9.6h`, CPU = `18.2128 / 57.6` core-h, peak RSS = `1382.36` MiB (`1.3500 / 16.0 GiB`).
