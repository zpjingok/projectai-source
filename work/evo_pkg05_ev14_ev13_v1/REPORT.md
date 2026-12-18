# `LC5-EVO-D1.2 / D-88 CP-4 / Container 4A / Package 05` Report (`EV14` -> Conditional `EV13`)

All numbers below are rendered deterministically by `src/render_report.py` from `evidence/*.json`.

## 1. Headline Verdict & Isolation

| Card | Slot / Gate | P0 | P1 (N = 2,000) | P2 (B = 20,000) | Slot p | Family m_U |
|---|---|---|---|---|---:|---:|
| EV14 | `U_SLOT_03_EV14` / `G2` | `P0_BLIND_PRECHECK_PASS` | `CALIBRATION_PASS` | `G2_SLOT_FAIL` | 0.068097 | 6 |
| EV13 | `U_SLOT_05_EV13` / `G2` | `DEFERRED_NO_UPSTREAM_U_POSITIVE` | `NOT_RUN` | `NOT_RUN` | 1.000000 | 6 |

- `240m` parent / `60m` child pool (`< 1704067200`, `D10` `331` contracts, `STRICT_SINGLE_CONTRACT_OWN_BARS`): eligible parents = 31006 (`62012` bidirectional rows), complete-4-child parents = 20538 (`66.24%`), unique `block_8_240m` = 3880 (`35` fold-straddling dropped).
- Clock & OHLC parity: `01c` `clock_edges.parquet` rows compared = 268460 (`60m` ts mismatches = 0, `240m` as-of parent close mismatches = 0, unclosed parents intercepted = 219134); parent-child OHLC max abs err = 0.000, child-after-parent = 0, cross-contract = 0.
- Causality & symmetry: mirror max abs err = 0.000, mirror FP state mismatches = 0, prefix-tamper max abs err = 0.000, `T02 / X01` all passed = `True`, candidate delta clock/symbol one-hots = 0.
- Intrabar order diversity (eligible complete-4 parents): ordered != sorted multiset = 19693 / 20538 (`95.89%`), high-before-low = 8997, low-before-high = 8985, same-child = 2556.
- Exposure: `locked_domain_open_count` = 0, `repo_other_allowed` = 0, `network_allowed_count` = 0, `trace_total_events` = 5089 (`stage_sum` = 5089, `0` self-open delta per `ADV-RT-EV16-01`), `max_close_ts` = 1703862000 (`< 1704067200`).

## 2. Stage P0 Blind Precheck (`<= 2019` Y Only)

- `240m` `ATR60` capacity & `SUBBRANCH_05` (`2016..2019`): train scorable rows = 25584 (`17024` complete-4, `1599` `block_8_240m`), total scorable `block_8_240m` across `2016..2023` = 3835, capacity OK = `True`.
- Train `2016..2019` `H8` 4-state counts: `{"0": 8644, "1": 13717, "2": 3220, "3": 3}`; class tags: `{"0": "ACTIVE_CLASS", "1": "ACTIVE_CLASS", "2": "ACTIVE_CLASS_DISCLOSED_GE_100", "3": "HOLD_RARE_SINGLE_CLASS"}` (pre-registered primary active OVR classes `[0, 1]`; class `2` >= 100 disclosed as `[0, 1, 2]` sensitivity).
- Real `<= 2019` paired-difference residual ICC: `block_8_240m` = 0.0600, `symbol_x_30d` = 0.0106, `sync_30d` = 0.0029.
- `ADV-RT-PKG03-03` `>=64`-round bisection + `128`-round confirm: `P1_delta` gamma = 0.17813 (confirm ratio = 1.0554, nom reject = 1.0000), `P1_2delta` gamma = 0.52500 (confirm ratio = 1.0298, full promo = 1.0000).
- `1%` timing x `1.25` budget extrapolation: 97.10 min.

## 3. Stage P1 Control-N3_v3 Calibration (`N = 2,000`, `seed_root = 20261216`)

| Environment | Nominal rejects | Full promotions | Mean dMacro | Mean Brier skill | Verdict |
|---|---:|---:|---:|---:|---|
| `EV14_G2_N0` | 20 | 0 | -0.00008 | -0.00011 | PASS |
| `EV14_G2_N1` | 18 | 0 | -0.00041 | -0.00014 | PASS |
| `EV14_G2_N2` | 17 | 0 | -0.00048 | -0.00020 | PASS |
| `EV14_G2_N2_step` | 19 | 0 | -0.00044 | -0.00010 | PASS |
| `EV14_G2_N3` | 18 | 0 | -0.00059 | -0.00016 | PASS |
| `EV14_G2_N4` | 24 | 0 | -0.00048 | -0.00011 | PASS |
| `EV14_G2_P1_2delta` | 2000 | 2000 | 0.04127 | 0.07667 | PASS |
| `EV14_G2_P1_delta` | 2000 | 1052 | 0.02177 | 0.02062 | PASS |
| `EV14_G2_P2_neg_ctrl` | 21 | 0 | -0.00034 | -0.00008 | PASS |

Overall P1 verdict: `CALIBRATION_PASS` (9 PASS / 0 HOLD / 0 FAIL, wall = 4494.8 s).

## 4. Stage P2 Isolated Scoring (`2020..2023`, `H8` Unique Primary)

- Outer `H8` scorable endpoints = 35688 (`23544` complete-4-child, `12144` fallback-to-`B0_parent` with max abs diff `C_240 - B_240` = 0.000); unique `block_8_240m` = 2236; 4-state counts = `{"0": 12530, "1": 19384, "2": 3774, "3": 0}`.

### 4.1 Paired Block Bootstrap Comparisons (`B = 20,000`, conservative 3-scheme `block_8_240m / symbol_x_30d / sync_30d`, Bootstrap SE / bounds — `ADV-RT-EV16-03`)

| Comparison (Bootstrap B = 20,000) | Δmacro OVR AUC [0,1] | Bonf m=6 LB macro (Boot) | Max p macro (Boot) | Brier skill (4-state) | Bonf m=6 LB Brier (Boot) | Max p Brier (Boot) |
|---|---:|---:|---:|---:|---:|---:|
| `primary_full_C_240_vs_B_240` | 0.002280 | -0.001392 | 0.06810 | 0.000393 | -0.000261 | 0.05875 |
| `complete4_subset_C_240_vs_B_240` | 0.003377 | -0.002614 | 0.08895 | 0.000601 | -0.000499 | 0.08535 |
| `u20_aligned_full_C_240_vs_B_240` | 0.002305 | -0.001339 | 0.05480 | -0.000303 | -0.001817 | 0.85221 |
| `multiset_value_full_B_240_vs_B0_parent` | 0.000828 | -0.001583 | 0.20459 | -0.000112 | -0.000800 | 0.70236 |

| EV14 G2 Promotion Gate | Result |
|---|---|
| `ambiguous_same_bar_non_flip` | PASS |
| `bonferroni_m6_lb_brier_gt_0` | FAIL |
| `bonferroni_m6_lb_macro_gt_0` | FAIL |
| `brier_skill_ge_0p020` | FAIL |
| `delta_macro_ovr_auc_ge_0p020` | FAIL |
| `full_pool_and_complete4_subset_consistent` | PASS |
| `loso_retention_ge_0p60` | PASS |
| `no_active_class_drop_gt_0p010` | PASS |

### 4.2 Ablations & Parallel Horizon Diagnostics (`analytic cluster SE` bounds — `ADV-RT-EV16-03`, non-voting)

| Comparison (analytic cluster SE) | Active classes | Δmacro OVR AUC | Brier skill | min active ΔAUC | Bonf LB macro (analytic SE) | Bonf LB Brier (analytic SE) |
|---|---|---:|---:|---:|---:|---:|
| `complete4_C_240_vs_B_240` | `[0, 1]` | 0.003377 | 0.000601 | 0.003221 | -0.002946 | -0.000549 |
| `full_B_240_vs_B0_parent` | `[0, 1]` | 0.000828 | -0.000112 | 0.000534 | -0.001700 | -0.000852 |
| `full_C_240_vs_B0_parent` | `[0, 1]` | 0.003108 | 0.000282 | 0.002987 | -0.000743 | -0.000683 |
| `full_C_240_vs_B_240` | `[0, 1]` | 0.002280 | 0.000393 | 0.002107 | -0.001528 | -0.000264 |
| `full_C_240_vs_B_240_3class_012_sensitivity` | `[0, 1, 2]` | 0.001643 | 0.000393 | 0.000369 | -0.000953 | -0.000264 |
| `u20_aligned_B_240_vs_B0_parent` | `[0, 1]` | 0.000787 | -0.000049 | -0.000019 | -0.001324 | -0.000722 |
| `u20_aligned_C_240_vs_B_240` | `[0, 1]` | 0.002305 | -0.000303 | 0.002091 | -0.001380 | -0.001739 |
| `H4_parallel_diagnostic:C_240_vs_B_240` | `[0, 1]` | 0.000704 | 0.000197 | 0.000475 | -0.001338 | -0.000399 |
| `H32_parallel_diagnostic:C_240_vs_B_240` | `[0, 1]` | 0.005749 | 0.000581 | 0.005384 | -0.003957 | -0.000285 |

- Ambiguous-same-bar sensitivity: `n_ambig_outer_h8` = 0, `ambig_as_clean` = 0.002280, `ambig_as_breakdown` = 0.002280, non-flip = `True`.
- LOSO min retention = 0.8662 (`pass >= 0.60`: `True`); Calibration slopes class 0 / 1 / 2 = 1.0498 / 1.0974 / 1.3223.

## 5. Intra-Horizon `60m` Lead-Lag Diagnostic (`evidence/lead_lag.json`, non-voting)

- First-touch `60m` child timing within `H8`: hit rows = 31914 / 35688, median `60m` children in `H8` = 24.0, median first-touch child = 7.0 (`Q25` = 4.0, `Q75` = 13.0), touched by child `4 / 8 / 16` = `26.6% / 49.0% / 75.2%`.

| Landmark `k` (closed `60m` bars) | Still unresolved | Raw disp_k AUC (cls 0) | Raw disp_k AUC (cls 1) | Order+disp vs disp+age Δmacro (analytic SE) | Brier skill (analytic SE) |
|---|---:|---:|---:|---:|---:|
| `k_16_60m_bars` | 8836 | 0.7631 | 0.7642 | n/a | n/a |
| `k_1_60m_bars` | 33069 | 0.6671 | 0.6650 | 0.000388 | 0.000745 |
| `k_2_60m_bars` | 31381 | 0.6900 | 0.6854 | 0.000456 | 0.000822 |
| `k_4_60m_bars` | 26211 | 0.7244 | 0.7162 | 0.000146 | 0.000450 |
| `k_8_60m_bars` | 18194 | 0.7405 | 0.7379 | -0.000268 | -0.000081 |

## 6. Step `4A-2`: `EV13` Hard Conditional Gate & Complete `CP-4` `m_U = 6` Final Holm Table

- `EV13` (`U_SLOT_05_EV13`) conditional gate (`D1.2 §2.3 & §5`): verified upstream `U` positives among `{EV10, EV11, EV14}` = 0 -> `ev13_unlocked` = `False`, status = `DEFERRED_NO_UPSTREAM_U_POSITIVE`, `p = 1.000000` (`slot 5` preserved, `m_U = 6` never shrunk).

| Slot | Card | Status | p-value | Holm rank | Holm threshold | Holm reject |
|---|---|---|---:|---:|---:|---|
| `U_SLOT_01_EV10` | `EV10` | `P1_NOT_PASS_P_EQUALS_1` | 1.000000 | 4 | 0.016667 | False |
| `U_SLOT_02_EV11` | `EV11` | `EV11_FAIL_PENDING_REVIEW` | 0.689016 | 3 | 0.012500 | False |
| `U_SLOT_03_EV14` | `EV14` | `EV14_FAIL_PENDING_REVIEW` | 0.068097 | 1 | 0.008333 | False |
| `U_SLOT_04_EV16` | `EV16` | `EV16_FAIL_PENDING_REVIEW` | 0.445878 | 2 | 0.010000 | False |
| `U_SLOT_05_EV13` | `EV13` | `DEFERRED_NO_UPSTREAM_U_POSITIVE` | 1.000000 | 5 | 0.025000 | False |
| `U_SLOT_06_SEC10_3` | `SEC10_3` | `DEFERRED_BUDGET` | 1.000000 | 6 | 0.050000 | False |

- Non-voting / exploratory entries (`D = 4`): `U20 (MOTHER_BASELINE_ANCHOR, 0 slots), EV12 (KNOWLEDGE_ONLY, 0 slots), EV16_D8_DIAGNOSTIC (DIAGNOSTIC_ONLY_NO_EXTRA_SLOT, 0 slots), EV14_LEAD_LAG_H4_H32_DIAGNOSTIC (DIAGNOSTIC_ONLY_NO_EXTRA_SLOT, 0 slots)`.

## 7. Ledger, Protected Files & Budget

- `trial_id 423`: `EV14_PRE_REGISTERED` status `PRE_REGISTERED` (line 332, pre-CP-3 & pre-4A `331`-line prefixes verified).
- `trial_id 424`: `EV14_FINAL_RESULT` status `EV14_FAIL_PENDING_REVIEW` (line 333, pre-CP-3 & pre-4A `331`-line prefixes verified).
- `trial_id 425`: `EV13_CONDITIONAL_GATE_EVALUATED` status `DEFERRED_NO_UPSTREAM_U_POSITIVE` (line 334, pre-CP-3 & pre-4A `331`-line prefixes verified).
- `trial_id 426`: `EV13_FINAL_RESULT` status `DEFERRED_NO_UPSTREAM_U_POSITIVE` (line 335, pre-CP-3 & pre-4A `331`-line prefixes verified).
- Budget: wall 105.73 / 380.0 min, CPU 5.0808 / 38.0 core-h, peak RSS 491.6 MiB, within all caps = `True`.
- Historical footnote: `DCE.p INC-E01-S2-01` (`new_post_2023_exposure = 0`).

