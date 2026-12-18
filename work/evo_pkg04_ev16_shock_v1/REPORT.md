# `LC5-EVO-D1.2 / CP-3 / Container 3C / Package 04` Report (`EV16` Big-Bar Shock)

All numbers below are rendered deterministically by `src/render_report.py` from `evidence/*.json`.

## 1. Headline Verdict & Isolation

| Card | Slot / Gate | P0 | P1 (N = 2,000) | P2 (B = 20,000) | Slot p | Family m_U |
|---|---|---|---|---|---:|---:|
| EV16 | `U_SLOT_04_EV16` / `G2` | P0_BLIND_PRECHECK_PASS | CALIBRATION_PASS | G2_SLOT_FAIL | 0.445878 | 6 |

- Trigger `D8_shock = |close_t - open_t| / ATR_24(t-1) >= 1.5`: total bars = 4424 (`long` = 2200, `short` = 2224); train `2016..2019` scorable = 1921 (`1098` `block_32`); outer `2020..2023` scorable = 2447 (`1401` `block_32`).
- U20 reconciliation: exact = `True`, rows checked = 214184, `bar_shock_d8` max rel err = 0.000, trigger mismatches = 0, dir mismatches = 0.
- Causality & symmetry: parity max err = 0.000, mirror max err = 0.000, prefix-tamper max err = 0.000, candidate clock/symbol one-hots = 0.
- Causal `5m` sub-bars inside shock bar `t`: `>=2` sub-bars = 4424 / 4424 (`15m` `CZCE.OI701` fallback = 25, missing = 0, causal violations = 0).
- Exposure: `locked_domain_open_count` = 0, `repo_other_allowed` = 0, `network_allowed_count` = 0, `trace_total_events` = 8679, `max_close_ts` = 1703862000 (`< 1704067200`).

## 2. Stage P0 Blind Precheck (`<= 2019` Y Only)

- `SUBBRANCH_05` train `2016..2019` 4-state counts: `{"0": 778, "1": 1142, "2": 0, "3": 1}`, tags: `{"0": "ACTIVE_CLASS", "1": "ACTIVE_CLASS", "2": "HOLD_RARE_SINGLE_CLASS", "3": "HOLD_RARE_SINGLE_CLASS"}`.
- Real `<= 2019` paired-difference residual ICC: `block_32` = 0.0000, `symbol_x_30d` = 0.0271, `sync_30d` = 0.0063.
- `ADV-RT-PKG03-03` `>=64`-round bisection + `128`-round confirm: `P1_delta` gamma = 0.01299 (confirm ratio = 1.0465, nom reject = 0.9766), `P1_2delta` gamma = 0.01758 (confirm ratio = 0.9984, full promo = 1.0000).
- `1%` timing x `1.25` budget extrapolation: 50.63 min.

## 3. Stage P1 Control-N3_v3 Calibration (`N = 2,000`, `seed_root = 20261216`)

| Environment | Nominal rejects | Full promotions | Mean dMacro | Mean Brier skill | Verdict |
|---|---:|---:|---:|---:|---|
| `EV16_G2_N0` | 0 | 0 | 0.00031 | -0.00229 | PASS |
| `EV16_G2_N1` | 0 | 0 | -0.00953 | -0.00482 | PASS |
| `EV16_G2_N2` | 0 | 0 | -0.00789 | -0.00590 | PASS |
| `EV16_G2_N2_step` | 0 | 0 | -0.00845 | -0.00292 | PASS |
| `EV16_G2_N3` | 0 | 0 | -0.00943 | -0.00469 | PASS |
| `EV16_G2_N4` | 0 | 0 | -0.01085 | -0.00203 | PASS |
| `EV16_G2_P1_2delta` | 2000 | 1999 | 0.08694 | 0.04151 | PASS |
| `EV16_G2_P1_delta` | 1967 | 1125 | 0.05205 | 0.02093 | PASS |
| `EV16_G2_P2_neg_ctrl` | 0 | 0 | -0.01100 | -0.00197 | PASS |

Overall P1 verdict: `CALIBRATION_PASS` (9 PASS / 0 HOLD / 0 FAIL, wall = 2342.8 s).

## 4. Stage P2 Isolated Scoring (`2020..2023`, `B = 20,000`)

- Primary `C_shock` vs `B_shock`: `Δmacro_OVR_AUC [0,1]` = 0.001514 (Bonf m=6 LB = -0.022878, max p = 0.44588); `Brier_skill` = 0.000297 (Bonf m=6 LB = -0.003594, max p = 0.42943); min active-class `ΔAUC` = 0.001099; slot p = 0.445878.
- Pure-`D-75` `C_shock_no_clock` vs `B_shock_no_clock`: `Δmacro_OVR_AUC` = 0.029775 (LB = -0.007107), `Brier_skill` = 0.001413 (LB = -0.003168).

| Gate | Result |
|---|---|
| `ambiguous_same_bar_non_flip` | PASS |
| `bonferroni_m6_lb_brier_gt_0` | FAIL |
| `bonferroni_m6_lb_macro_gt_0` | FAIL |
| `brier_skill_ge_0p020` | FAIL |
| `delta_macro_ovr_auc_ge_0p020` | FAIL |
| `loso_retention_ge_0p60` | FAIL |
| `no_active_class_drop_gt_0p010` | PASS |

| Comparison | Δmacro OVR AUC [0,1] | Brier skill | min active ΔAUC | Bonf LB macro | Bonf LB Brier |
|---|---:|---:|---:|---:|---:|
| `B_shock_vs_B_shock_no_clock` | 0.034160 | 0.003948 | 0.033247 | -0.003262 | -0.001953 |
| `B_shock_vs_U20_V1_sliced` | 0.024110 | 0.002315 | 0.023875 | -0.021875 | -0.007103 |
| `C_shock_5m_only_vs_B_shock` | 0.004764 | 0.000313 | 0.004372 | -0.016931 | -0.002635 |
| `C_shock_no_clock_vs_B_shock_no_clock` | 0.029775 | 0.001413 | 0.028498 | -0.007186 | -0.003285 |
| `C_shock_pre_only_vs_B_shock` | -0.002350 | 0.000231 | -0.002728 | -0.024496 | -0.002974 |
| `C_shock_vs_B_shock` | 0.001514 | 0.000297 | 0.001099 | -0.023568 | -0.003610 |
| `C_shock_vs_U20_V1_sliced` | 0.025624 | 0.002612 | 0.024973 | -0.020872 | -0.008088 |

- Ambiguous-same-bar sensitivity: `n_ambig_outer` = 1, `ambig_as_clean Δmacro` = 0.001442, `ambig_as_breakdown Δmacro` = 0.001586, non-flip = `True`.
- LOSO min retention = -1.8397 (`pass >= 0.60`: `False`); Calibration slopes class 0 / 1 = 0.4254 / 0.4883.
- Outer `2020..2023` 4-state counts: `{"0": 1076, "1": 1368, "2": 2, "3": 1}`.

## 5. Three Mandatory Decomposition Tables & `D1.2 §5` Adverse-Risk Diagnostic (Outer `2020..2023`)

- Outer shock denominator: total = 2499, scorable complete non-straddling = 2447, right-censored (`<32`) = 11 (0.44%), straddling = 41.

### 5.1 `first_vs_final` (4-State First-Passage & 1..8 Bar First-Wave x H32 Terminal 3-State)

| First-passage / First-wave bucket | n | UP | FLAT | DOWN | Mean r_h32 | Mean D8_entry | Mean D32 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `FP:AMBIGUOUS_SAME_BAR` | 1 | 0 | 0 | 1 | -4.3426 | 5.2497 | 6.9812 |
| `FP:CLEAN_ADVANCE` | 1076 | 576 | 221 | 279 | 1.7534 | 0.6951 | 2.0064 |
| `FP:EARLY_BREAKDOWN` | 1368 | 395 | 274 | 699 | -1.0575 | 2.3838 | 4.3340 |
| `FP:UNRESOLVED_DRIFT` | 2 | 1 | 1 | 0 | 0.5076 | 0.9085 | 0.9085 |
| `FW8:MILD_CONT_0_to_1p0A` | 486 | 194 | 112 | 180 | 0.1866 | 0.9629 | 2.7410 |
| `FW8:MILD_REV_m1p0_to_0` | 479 | 156 | 122 | 201 | -0.3400 | 1.4904 | 3.4138 |
| `FW8:STRONG_CONT_ge_1p0A` | 752 | 480 | 135 | 137 | 2.9066 | 0.5926 | 1.5075 |
| `FW8:STRONG_REV_le_m1p0A` | 730 | 142 | 127 | 461 | -2.2970 | 3.2721 | 5.4735 |

### 5.2 `shock_vs_final` (Shock Intensity Tier & `D8_entry >= 1.5` Adverse Reversal x H32 Terminal 3-State)

| Bucket | n | UP | FLAT | DOWN | Mean D32 | Worst-5% D32 | Med breach bar | Med recov bar | Unrec rate (breached) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `TIER:T1_1p5_to_2p0` | 1513 | 598 | 323 | 592 | 3.2202 | 8.4786 | 4.0 | 12.0 | 0.3594 |
| `TIER:T2_2p0_to_3p0` | 760 | 303 | 137 | 320 | 3.3947 | 8.6302 | 4.0 | 10.0 | 0.3693 |
| `TIER:T3_ge_3p0` | 174 | 71 | 36 | 67 | 3.7041 | 10.4984 | 3.0 | 9.5 | 0.3431 |
| `ADV:D8_entry_ge_1p5` | 1021 | 258 | 183 | 580 | 4.9532 | 10.6086 | 4.0 | 11.0 | 0.3957 |
| `ADV:D8_entry_lt_1p5` | 1426 | 714 | 313 | 399 | 2.1314 | 6.1080 | 10.0 | 12.0 | 0.3217 |
| `ADV:DD8_peak_ge_1p5_appendix_T08` | 1516 | 488 | 288 | 740 | 4.1866 | 9.5738 | 3.0 | 11.0 | 0.3676 |
| `ADV:D8_ge_1p5_AND_term_UP_swept_winner_T07` | 258 | 258 | 0 | 0 | 2.8987 | 5.0483 | 4.0 | 11.0 | 0.0000 |

### 5.3 `path_after_peak`, Signed-Gap Conservation & `D8_entry >= 1.5` Diagnostic

| Evolution Regime (exclusive partition) | n | UP | FLAT | DOWN | Mean D32 | Worst-5% D32 | Med peak bar | Med recov bar |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `down_then_recover` | 268 | 147 | 48 | 73 | 3.3828 | 6.5509 | 32.0 | 14.0 |
| `down_unrecovered` | 360 | 0 | 13 | 347 | 6.6198 | 11.9024 | 1.0 | n/a |
| `other_clean_or_mild` | 86 | 86 | 0 | 0 | 0.4856 | 0.9485 | 32.0 | n/a |
| `up_then_break_origin` | 1022 | 99 | 364 | 559 | 3.7387 | 8.3767 | 10.0 | 12.0 |
| `up_then_pullback_above_origin` | 711 | 640 | 71 | 0 | 1.3281 | 3.9499 | 26.0 | 10.0 |

- Signed-gap conservation (`D1.2 §5 L331`): `max|max(0, g_gap + h_post_open) - D8_entry|` = 0.000 (`n = 4419`), direct `max|(g_gap + h_post_open) - D8_entry|` (`D8_entry > 0`) = 0.000 (`n = 4339`), pass `< 1e-12` = `True`.
- `D8_entry >= 1.5` diagnostic (`DIAGNOSTIC_ONLY_NO_EXTRA_SLOT`, `m_U = 6` unchanged): base rate `pi` = 0.4086; `B_shock` `AP/pi` = 1.1196, `Q80 lift` = 1.1361; `C_shock` `AP/pi` = 1.1183 (worst yr 1.0753), `Q80 lift` = 1.1189 (worst yr 1.0079), `ΔAP` = -0.00038; action-handoff refs met = `False`.

## 6. Complete `CP-3` `m_U = 6` Master Holm / Bonferroni Table

| Slot | Card | Status | p-value | Holm rank | Holm threshold | Holm reject |
|---|---|---|---:|---:|---:|---|
| `U_SLOT_01_EV10` | `EV10` | `P1_NOT_PASS_P_EQUALS_1` | 1.000000 | 3 | 0.012500 | False |
| `U_SLOT_02_EV11` | `EV11` | `EV11_FAIL_PENDING_REVIEW` | 0.689016 | 2 | 0.010000 | False |
| `U_SLOT_03_EV14` | `EV14` | `RESERVED_CP4` | 1.000000 | 5 | 0.025000 | False |
| `U_SLOT_04_EV16` | `EV16` | `EV16_FAIL_PENDING_REVIEW` | 0.445878 | 1 | 0.008333 | False |
| `U_SLOT_05_EV13` | `EV13` | `RESERVED_CP4` | 1.000000 | 4 | 0.016667 | False |
| `U_SLOT_06_SEC10_3` | `SEC10_3` | `DEFERRED_BUDGET` | 1.000000 | 6 | 0.050000 | False |

- Non-voting / exploratory entries (`D = 3`): `U20 (MOTHER_BASELINE_ANCHOR, 0 slots), EV12 (KNOWLEDGE_ONLY, 0 slots), EV16_D8_DIAGNOSTIC (DIAGNOSTIC_ONLY_NO_EXTRA_SLOT, 0 slots)`.

## 7. Ledger, Protected Files & Budget

- `trial_id 421`: `EV16_PRE_REGISTERED` status `PRE_REGISTERED` (line 330, pre-CP-3 & 3A+3B prefixes verified).
- `trial_id 422`: `EV16_FINAL_RESULT` status `EV16_FAIL_PENDING_REVIEW` (line 331, pre-CP-3 & 3A+3B prefixes verified).
- Budget: wall 53.85 / 380.0 min, CPU 2.6582 / 38.0 core-h, peak RSS 476.7 MiB, within all caps = `True`.
- Historical footnote: `DCE.p INC-E01-S2-01` (`new_post_2023_exposure = 0`).

