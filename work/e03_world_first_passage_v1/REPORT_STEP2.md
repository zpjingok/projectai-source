# E03 Step 2 Report — Target-Matched `Control-N3_v3` (`15 x N=2,000`) Formal Dual-Column Statistical Calibration

## 1. Authorization, Non-Overwrite Conservation & Governance (`S2-G1 / S2-G2 / S2-G3`)

- **Work Order & Stage**: `E03` (`WO-R2-ATR60-02_B_WORLD_CLOSE_FIRST_PASSAGE_AND_NONINFERIORITY_PATH_1A`) · `STEP_2_ONLY_CALIBRATION_N2000`
- **Parent Approved Step 1 Commit**: `9c5e7aa6740878f2e0d388902c707ac979c505f9` (`E03_STEP1_REVIEW.zip` SHA-256 `5e159efa0fcc7ea0dcbd19cf57c1da1ae48360dfb1944b145d2d8d84e0b93a0e`)
- **Formal Seed Namespace**: `E03_STEP2_FORMAL_N2000` (`15 x 2000 = 30000` replications, `120000` outer folds, `failed_reps = 0`)
- **Calibration Status**: `CALIBRATION_PASS(E03_A2_30M_WORLD_CLOSE_JOINT_NI_PIPELINE_WITH_S2_G1_294W_HOLD_RULE)`
- **Step 3 Science Lock**: `NOT_RUN_BLIND_LOCKED` (`step3_outer_fold_y_unblinded = False`)
- **`FILL_BRIDGE_G0` Status**: `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` (`a31_a35_v41_unblocked = False`)
- **Inherited Incident Footnote**: `INC-E01-S2-01` (`tq_pro_archive_reopened_in_step2 = 0`)
- **Global Trial Ledger (`runs/evolution_ledger.jsonl`)**: `318` lines readonly (`c979ba659cee3795cd1b02a9f4304cb0ec034677fdcde59ee26616431175e614`)
- **Protected Assets Verified Unchanged**: `144/144` (`all_protected_unchanged = True`)

## 2. `S2-G3` Dual-Column Formal Calibration Matrix (`15 x N=2,000`, Exact Wilson `z = 1.95996398454`)

| Environment | Role | Waves/Yr | Marginal `G1` Rej (`/2000`) | Marginal Wilson 95% CI | Marginal Full `G1` (`/2000`) | Joint 5-Gate NI (`/2000`) | Joint Wilson 95% CI | `EB` Gate-4 Block | `R_clip` Gate-5 Block | Mean `dAUC` | Verdict |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | :--- | ---: | ---: | ---: | :--- |
| `REAL_A2_30M_WC_V3B` | `NULL_FPR_GATE` | 294 | 48 (2.40%) | `[1.81%, 3.17%]` | 28 | 2 (0.10%) | `[0.03%, 0.36%]` | 1947 | 1920 | -0.00595 | `PASS` |
| `SYNTH_N0_V3A` | `NULL_FPR_GATE` | 500 | 91 (4.55%) | `[3.72%, 5.55%]` | 75 | 5 (0.25%) | `[0.11%, 0.58%]` | 1850 | 1779 | -0.00025 | `PASS` |
| `SYNTH_N0_V3B` | `NULL_FPR_GATE` | 500 | 99 (4.95%) | `[4.08%, 5.99%]` | 84 | 10 (0.50%) | `[0.27%, 0.92%]` | 1827 | 1695 | +0.00062 | `PASS` |
| `SYNTH_N1_V3A` | `NULL_FPR_GATE` | 500 | 98 (4.90%) | `[4.04%, 5.94%]` | 77 | 4 (0.20%) | `[0.08%, 0.51%]` | 1841 | 1785 | -0.00011 | `PASS` |
| `SYNTH_N1_V3B` | `NULL_FPR_GATE` | 500 | 92 (4.60%) | `[3.77%, 5.61%]` | 69 | 9 (0.45%) | `[0.24%, 0.85%]` | 1815 | 1701 | +0.00041 | `PASS` |
| `SYNTH_N2_V3B` | `NULL_FPR_GATE` | 500 | 0 (0.00%) | `[-0.00%, 0.19%]` | 0 | 0 (0.00%) | `[-0.00%, 0.19%]` | 1246 | 312 | -0.00202 | `PASS` |
| `SYNTH_N2_STEP_V3B` | `NULL_FPR_GATE` | 500 | 114 (5.70%) | `[4.77%, 6.80%]` | 104 | 26 (1.30%) | `[0.89%, 1.90%]` | 1744 | 1585 | +0.00084 | `PASS` |
| `SYNTH_N3_V3A` | `NULL_FPR_GATE` | 500 | 85 (4.25%) | `[3.45%, 5.23%]` | 68 | 3 (0.15%) | `[0.05%, 0.44%]` | 1895 | 1847 | -0.00007 | `PASS` |
| `SYNTH_N3_V3B` | `NULL_FPR_GATE` | 500 | 110 (5.50%) | `[4.58%, 6.59%]` | 82 | 4 (0.20%) | `[0.08%, 0.51%]` | 1902 | 1827 | -0.00019 | `PASS` |
| `SYNTH_N4_V3B` | `NULL_FPR_GATE` | 500 | 0 (0.00%) | `[-0.00%, 0.19%]` | 0 | 0 (0.00%) | `[-0.00%, 0.19%]` | 1448 | 512 | -0.00227 | `PASS` |
| `SYNTH_P2_COUNTEREXAMPLE` | `COUNTEREXAMPLE_NO_SIGNAL_FPR_GATE` | 500 | 2 (0.10%) | `[0.03%, 0.36%]` | 0 | 0 (0.00%) | `[-0.00%, 0.19%]` | 1723 | 1839 | -0.00341 | `PASS` |
| `SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE` | `COUNTEREXAMPLE_JOINT_NI_GATE` | 500 | 2000 (100.00%) | `[99.81%, 100.00%]` | 2000 | 0 (0.00%) | `[-0.00%, 0.19%]` | 2000 | 2000 | +0.14519 | `PASS_COUNTEREXAMPLE_INTERCEPTED_0_TO_126` |
| `SYNTH_P1_DELTA` | `POWER_FINITE_500W_DISCLOSURE` | 500 | 1419 (70.95%) | `[68.92%, 72.90%]` | 476 | 253 (12.65%) | `[11.26%, 14.18%]` | 957 | 600 | +0.00761 | `DISCLOSED_FINITE_500W_PAIRED_WITH_1500W_PASS` |
| `SYNTH_P1_2DELTA` | `POWER_2DELTA_500W_GATE` | 500 | 1979 (98.95%) | `[98.40%, 99.31%]` | 1929 | 1399 (69.95%) | `[67.90%, 71.92%]` | 434 | 144 | +0.01828 | `PASS` |
| `SYNTH_P1_DELTA_1500W` | `POWER_1DELTA_1500W_ASYMPTOTIC_GATE` | 1500 | 1996 (99.80%) | `[99.49%, 99.92%]` | 558 | 551 (27.55%) | `[25.64%, 29.55%]` | 40 | 0 | +0.00891 | `PASS` |

- **Counterexample Non-Inferiority Audit (`SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE`)**: Marginal `G1` rejected `2000/2000` (`mean dAUC = +0.14519`), while Joint 5-Gate NI promoted `0/2000` (`<= 126`), intercepted by Gate 4 (`EB <= +1.0pp`) = `2000/2000`, intercepted by Gate 5 (`R_clip >= -0.05 A`) = `2000/2000`, intercepted by both = `2000/2000`, `STOP_CONFIG` worsened = `2000/2000`.

## 3. `S2-G1` Empirical vs Oracle `1delta` Power Attenuation (`500w/yr` & `294.0w/yr`) & Step 3 `HOLD` Contract

- **Zero Threshold Relaxation**: `delta_target = +0.010`, `EB_UB_max = +0.010`, `R_clip_LB_min = -0.05 ATR60`
- **`500 waves/yr` `1delta` Attenuation (`N=2,000`)**: Oracle ceiling = `93.39%`, measured pipeline `G1` power = `70.95%` (`1419/2000`), power retention ratio = `0.7597`
- **`294.0 waves/yr` `1delta` Attenuation (`N=400` Direct Probe)**: Oracle ceiling = `77.96% < 80%`, measured pipeline `G1` power = `36.00%` (`144/400`), power retention ratio = `0.4618`
- **Locked Step 3 Decision Rule**: `IF_EB_OR_RCLIP_WORSENED_THEN_STOP_CONFIG_ELSE_IF_ALL_5_GATES_AND_NO_AMBIG_FLIP_THEN_REVIEW_ELSE_IF_NOT_REJECTED_AND_1S95_UB_LT_0P010_AND_NI_OK_THEN_STOP_CONFIG_ELSE_HOLD`

## 4. `S2-G2` Real `Y_wc_clean` Hard Isolation, `v3A` Exchangeability & Symmetry Reselection

- **`S2-G2` Isolation (`real_wc_v3b_isolation_audit_step2.json`)**: `x_cand_cols_visible_during_real_y_wc_stage = 0`, `y_wc_clean_deleted_before_worker_spawn = True`, `outer_morphology_fitted_on_real_y_wc_count = 0`, `null_params_npz_keys_passed_to_workers = ['p_hat_v1', 'v_block', 'v_wave']`; calibrated `(v_wave, v_block) = (0.1601, 0.0447)`, `50`-draw dependency reproduced = `True` (`wave_err = 0.0036`)
- **`v3A` Exchangeability (`SYNTH_N0_V3A`)**: `min_exchangeable_weight_share = 1.0000 >= 0.80`, `mean_delta_auc = -0.00025`, `median_delta_auc = -0.00044`, `obs03_all_2000_passed = True`
- **`v3A` Exchangeability (`SYNTH_N1_V3A`)**: `min_exchangeable_weight_share = 1.0000 >= 0.80`, `mean_delta_auc = -0.00011`, `median_delta_auc = +0.00007`, `obs03_all_2000_passed = True`
- **`v3A` Exchangeability (`SYNTH_N3_V3A`)**: `min_exchangeable_weight_share = 0.9998 >= 0.80`, `mean_delta_auc = -0.00007`, `median_delta_auc = -0.00027`, `obs03_all_2000_passed = True`
- **From-Scratch Reselection Diversity (`symmetry_reselection_audit_step2.json`)**: min distinct Top-5 tuples across `2,000` draws = `2000` (`zero_frozen_topk_cheat_all_envs = True`)
- **L-Tier Cumulative Budget (`Step 1 + Step 2`)**: Step 2 wall = `3.0577h` / CPU = `18.0618` core-h; cumulative `Step 1 + Step 2` wall = `3.1706h / 9.6h`, CPU = `18.1709 / 57.6` core-h, peak RSS = `929.20` MiB
