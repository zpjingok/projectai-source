# LC5-EVO-D1.2.1 · `W23-P0` Rev1.1 Five-Axis Blind Confrontation & P0 Pre-Registration Report

All numbers below are rendered deterministically by `src/render_report.py` from `SCOPE.json` and `evidence/{summary,audit,checks}.json`.

## 1. Split Verdicts, Governance Boundaries & Zero-Unblinding Seal

- **Engineering verdict**: `PASS_ENGINEERING_PENDING_INDEPENDENT_REVIEW` (`offline_checks_passed=True`, `synthetic_checks=10/10`, `tamper_tests=34/34`).
- **Pre-gate / Scientific verdict**: `P0_BLIND_CONFRONTATION_READY_FOR_REDTEAM_AND_P1_APPLICATION` (`real_labels=NOT_MEASURED`, `real_base_rate=NOT_MEASURED`, `real_auc=NOT_MEASURED`, `real_p_value=NOT_MEASURED`, `real_pnl=NOT_MEASURED`).
- **Next authority**: `NEXT_NONE`.
- **Git anchor**: branch `codex/stop-r2p1-closure-archive`, CP-5 baseline `8d65cf6abfd56ed9935862685aeca8825870b1b9`, `CAL-REV1-R2` `af9fe598dd0a12981cbe676f371bca7131bb6cab`, `W23-G0` `ae22e69de4208976d7741ff89f55b5552fbf5658`, actual parent `cfc4f61c99e8e57b9e726a6a314cac7deab93819`.
- **Frozen ledger & core_v1**: `runs/evolution_ledger.jsonl` unchanged (`345` lines, SHA-256 `00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91`, `0` science tickets); `e08_backtest/core_v1/FROZEN.sha256` static check `11/11` OK.
- **Zero-click & zero-handdrawn seal**: `strategy-research-v2/` reads = `0`, `allow_handdrawn_strategy_v2 = False`, `blind_tunable_geometry_slots = 0`.
- **Historical footnote**: `DCE.p` retains `INC-E01-S2-01` (`CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`, new post-2023 exposure = `0`).

## 2. Three-Pool Capacity Freeze Declaration & Two Surviving Pools (Zero OR Merge)

| Pool / Subtask | Family | W23-G0 Min `N_fold` | Status | `promotable` | `merge_or_allowed` |
|---|---|---:|---|---|---|
| `s_bend_observe` | `s_bend` | 468 | `HOLD_CAPACITY_FROZEN` | `False` | `False` |
| `s_bend_confirm` | `s_bend` | 251 | `HOLD_CAPACITY_FROZEN` | `False` | `False` |
| `rail_switch_observe` | `rail_switch` | 472 | `HOLD_CAPACITY_FROZEN` | `False` | `False` |
| `d12_sec10_4_local_expansion_subtask` | `s_bend` | 468 | `HOLD_CAPACITY_FROZEN` | `False` | `False` |

| Surviving Pool | Family | `N_opp` | `N_A` | `N_H32` | Binding Fold (`N_fold` / `nonoverlap_t32`) | Protocol Invariant @ `t0` | Zero Drops |
|---|---|---:|---:|---:|---|---:|---|
| `arc_observe` | `arc` | 4939 | 4919 | 4903 | `outer_2020_val` (606 / 273) | 4939/4939 | `True` |
| `sprint_observe` | `sprint_breath` | 5391 | 5391 | 5371 | `outer_2020_val` (689 / 261) | 5391/5391 | `True` |

## 3. Five-Axis Strict Causal (`<= t0`) Confrontation by Pool & Expanding Outer Fold

### 3.1 `arc_observe` (`family=arc`)

| Fold | `N_tr / N_va` | `nonov_tr / nonov_va` | Val Full-Align % | Val `g_norm` Med (IQR) | Val `v10` Med (IQR) | Val Align Streak Med (Left-Cens %) | `tau_95` (`k_95`) | Val Rej % | Proto LOO Acc % | Decoy Rej % |
|---|---|---|---|---|---|---|---|---|---|---|
| `outer_2020` | 2064 / 606 | 902 / 273 | 0.33% | -0.884 (1.159) | -0.051 (0.145) | 0.0 (0.00%) | 1.2232 (1961) | 7.76% | 100.00% | 100.00% |
| `outer_2021` | 2685 / 753 | 1180 / 312 | 0.66% | -0.967 (1.174) | -0.035 (0.153) | 0.0 (0.00%) | 1.2428 (2551) | 6.24% | 100.00% | 100.00% |
| `outer_2022` | 3449 / 713 | 1496 / 304 | 1.12% | -0.886 (1.215) | -0.032 (0.170) | 0.0 (0.00%) | 1.2271 (3277) | 4.49% | 100.00% | 100.00% |
| `outer_2023` | 4176 / 715 | 1803 / 308 | 0.70% | -0.922 (1.244) | -0.049 (0.161) | 0.0 (0.00%) | 1.2132 (3968) | 6.43% | 100.00% | 100.00% |

- **Axis 3 `arc_neg_v20_span_bars`** (`outer_2020_val` / `outer_2023_val`): median = `19.0` / `19.0` bars, left-censored = `0.00%` / `0.00%`.
- **Axis 5 zero-IQR excluded fields**: `outer_2020`=['aligned_streak_norm'], `outer_2021`=['aligned_streak_norm'], `outer_2022`=['aligned_streak_norm'], `outer_2023`=['aligned_streak_norm'].
- **M0 `ATR240` train/val coverage (`outer_2020..2023`)**: 2020: 96.90%/99.17%, 2021: 97.28%/99.20%, 2022: 97.71%/99.72%, 2023: 98.06%/99.86% (all folds `nan=0`, `inf=0`, `finite_rate=1.0`).

### 3.2 `sprint_observe` (`family=sprint_breath`)

| Fold | `N_tr / N_va` | `nonov_tr / nonov_va` | Val Full-Align % | Val `g_norm` Med (IQR) | Val `v10` Med (IQR) | Val Align Streak Med (Left-Cens %) | `tau_95` (`k_95`) | Val Rej % | Proto LOO Acc % | Decoy Rej % |
|---|---|---|---|---|---|---|---|---|---|---|
| `outer_2020` | 1916 / 689 | 734 / 261 | 52.10% | 0.670 (1.097) | 0.214 (0.050) | 1.0 (0.00%) | 2.0980 (1821) | 8.85% | 100.00% | 100.00% |
| `outer_2021` | 2617 / 920 | 999 / 330 | 47.83% | 0.693 (1.154) | 0.215 (0.045) | 0.0 (0.00%) | 2.0754 (2487) | 5.65% | 100.00% | 100.00% |
| `outer_2022` | 3549 / 883 | 1333 / 327 | 49.60% | 0.650 (1.169) | 0.220 (0.052) | 0.0 (0.00%) | 2.0723 (3372) | 5.66% | 100.00% | 100.00% |
| `outer_2023` | 4444 / 910 | 1665 / 328 | 54.40% | 0.720 (1.096) | 0.222 (0.043) | 1.0 (0.00%) | 2.0559 (4222) | 4.07% | 100.00% | 100.00% |

- **Axis 3 `sprint_pre_buildup_span_bars`** (`outer_2020_val` / `outer_2023_val`): median = `21.0` / `17.0` bars, left-censored = `0.15%` / `0.00%`.
- **Axis 5 zero-IQR excluded fields**: `outer_2020`=[], `outer_2021`=[], `outer_2022`=[], `outer_2023`=[].
- **M0 `ATR240` train/val coverage (`outer_2020..2023`)**: 2020: 98.96%/99.27%, 2021: 99.01%/99.13%, 2022: 99.04%/99.77%, 2023: 99.19%/99.67% (all folds `nan=0`, `inf=0`, `finite_rate=1.0`).

## 4. Frozen `M0` / `M1_unordered` / `M1` Feature Matrices & Hard Causal Proofs

- **Frozen dimensions**: `M0 = 13` (`10` raw causal + `3` train-fold standardized V1 quadratic terms), `M1_unordered = 44` (`+31` cross-section & permutation-invariant 32-bar window summaries), `M1 = 71` (`+27` order-sensitive causal features).
- **Opening scale disclosure (`ADVISORY-W23P0-01`)**: `g_norm` (`sqrt(10/20)`) and `h_norm` (`sqrt(20/35)`) follow the W23-P0 brief constant scale (`1.414214x` / `1.750000x` relative to RC2.1 §3.3 `sqrt(max(p,q)/20)`); zero effect on additive mirror, fold IQR distance, or single-pool models; rescale to `sqrt(max(p,q)/20)` if comparing raw cross-pair openings in downstream `W24`.
- **Future-path tamper probe** (limit-up rally / limit-down crash / halving whipsaw on `t0+1..t0+36`): `0`-bit diff across 5-axis descriptors, `M0/M1_unordered/M1`, and train standardization (`passed=True`, `max_abs_diff=0.000000000000`).
- **Validation-fold outlier injection probe**: `0.0` change in train median/IQR, `tau_95`, and `M0` `mu_tr/sd_tr` (`passed=True`, `max_abs_diff=0.000000000000`).
- **Order-reversal & permutation invariance probe**: identical `M0` (`max_diff=0.000000000000`) and identical `M1_unordered` (`max_diff=0.000000000000`), while `M1` / Axis 4 strictly separates (`m1_ordered_l1_diff=10.807444`, `passed=True`).
- **Positive-domain additive mirror probe**: `passed=True`, `max_abs_diff=0.000000000000`.

## 5. Locked W-Family Multiple Testing Slots (`m_preregistered = 15`) & G1 `SE_max` Curve

- **Formal binding**: `status = LOCKED_PREREGISTERED`, `m_preregistered = 15` (`10` original parent W slots + `5` D1.2 incremental slots; `W22-M` carries `0` voting slots).
- **Active W23-P0 slots**: `W_SLOT_06, W_SLOT_07` (`W23-arc_observe`, `W23-sprint_observe`).
- **Frozen capacity-hold slots (`p=1.0` retained)**: `W_SLOT_01, W_SLOT_05, W_SLOT_08, W_SLOT_11`.

| `m` Slots | Bound `m=15` | `alpha / m` | `z(1 - 0.05/m)` | `z(0.80)` | `SE_max = 0.010 / (z_a + z_p)` |
|---:|---|---:|---:|---:|---:|
| 15 | `True` | 0.003333 | 2.713052 | 0.841621 | 0.002813 |
| 16 | `False` | 0.003125 | 2.734369 | 0.841621 | 0.002796 |
| 20 | `False` | 0.002500 | 2.807034 | 0.841621 | 0.002741 |
| 24 | `False` | 0.002083 | 2.865260 | 0.841621 | 0.002698 |
| 30 | `False` | 0.001667 | 2.935199 | 0.841621 | 0.002648 |

## 6. `CAL-REV1` Wiring Contract Draft (0 Real Data, 0 Science Tickets)

- **Status**: `DRAFT_ALIGNED_NO_REAL_P1_P2_RUN`, aligned with `work/evo_cal_rev1_v3/src/calibration_v2.py` (SHA-256 `2a89d24e158608da...`, `static_constants_alignment_verified=True`).
- **11 Environments**: `N0, N1, N2, N2_step, N3, N4, v3A, v3B, P1_delta, P1_2delta, P2_neg_ctrl` (`N=2000`, Wilson 95% `z=1.95996398454`, null `<=126 PASS / >=174 FAIL`, power `>=1636 PASS / <=1564 FAIL`).
- **Synthetic seed-domain disjointness**: `within_card_cross_stage_collisions = 0`, `arc_vs_sprint_collisions = 0`, `arc_vs_historical_collisions = 0`, `sprint_vs_historical_collisions = 0` (`all_passed=True`).

## 7. Upstream & Private Semantic Commitments, Audit Guard & Resource Budget

- **Verified upstream W23-G0 `.jsonl.gz` commitments**: `events` (`30794` rows, `27d7e68c3971a9a0...`), `clock_index` (`268460` rows, `e0bb0608ae3536f8...`), `fold_mapping` (`297941` rows, `07fa36aa7d466caf...`).
- **Sealed W23-P0 private `<= t0` feature tables**: `arc_observe_features_p0.jsonl.gz` (`4939` rows, `45217529aea97c04...`), `sprint_observe_features_p0.jsonl.gz` (`5391` rows, `8dd7385a789b2e96...`).
- **SandboxAuditGuard**: sentinel denials passed = `11/11`, unexpected denials = `0`.
- **Resource budget**: builder wall = `1.0202 / 48.0 min`, CPU = `0.015168 / 1.6 core-h`, peak RSS = `213.62 MiB`, GPU = `0`, `within_builder_budget = True`.
