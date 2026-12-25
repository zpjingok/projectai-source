# LC5-EVO-D1.2.1 | W23-P1 Dual Surviving-Pool Synthetic Calibration Report (`CAL-REV1-R2`)

All metrics below are deterministically rendered by `src/render_report.py` from canonical `SCOPE.json` and `evidence/*.json`. Zero real Y outcomes, zero raw parquet reads, zero hand-drawn reads, zero science tickets consumed.

## 1. Executive Verdicts & Scope Lock

- Card ID: `W23-P1` | Protocol: `LC5-EVO-D1.2.1-W23-P1-V1` | Stop Point: `NEXT_NONE`
- Parent Commit SHA: `b35dcf2d5d0a268db720f2e1e692a064bf8b2d06` | CP-5 Baseline SHA: `8d65cf6abfd56ed9935862685aeca8825870b1b9` | `CAL-REV1-R2` SHA: `af9fe598dd0a12981cbe676f371bca7131bb6cab`
- Frozen Formal Manifest: `W23_P1_FORMAL_MANIFEST_V1` (`bound_lock_dir=None`, `manifest_sha256=494a66b9a86b3e81cda57ee6d8965245dbe5d63d7be0b88b78af11fd7bd975f9`)
- Pre-registered Family Size: `m=15` | `blind_tunable_geometry_slots=0` | `science_tickets_consumed=0` | `real_y_used=False`
- Total Slots: `22` (`formal_executed=22`, `PASS=16`, `HOLD=1`, `INJECTION_DRIFT_HOLD=0`, `FAIL=5`, `INVALID=0`)

| Card ID | Surviving Pool | W Slot | Seed Root | PASS | HOLD | DRIFT_HOLD | FAIL | Pool Verdict |
|---|---|---|---|---:|---:|---:|---:|---|
| `W23_ARC_G1` | `arc_observe` | `W_SLOT_06` | `W23_ARC_G1_20261220` | 8 | 0 | 0 | 3 | `CALIBRATION_FAIL` |
| `W23_SPRINT_G1` | `sprint_observe` | `W_SLOT_07` | `W23_SPRINT_G1_20261220` | 8 | 1 | 0 | 2 | `CALIBRATION_FAIL` |

## 2. Frozen Capacity-Hold Pools (Non-Promotable, Zero OR Merge, Retained at p=1.0 in m=15)

| Pool / Subtask | W Slot | Binding Fold | W23-G0 Min N_fold | Status | Promotable | Merge OR | Placeholder p |
|---|---|---|---:|---|---|---|---:|
| `d12_sec10_4_local_expansion_subtask` | `W_SLOT_11` | `outer_2020_val` | 468 | `HOLD_CAPACITY_FROZEN` | `False` | `False` | 1.0 |
| `rail_switch_observe` | `W_SLOT_08` | `outer_2020_val` | 472 | `HOLD_CAPACITY_FROZEN` | `False` | `False` | 1.0 |
| `s_bend_confirm` | `W_SLOT_05` | `outer_2020_val` | 251 | `HOLD_CAPACITY_FROZEN` | `False` | `False` | 1.0 |
| `s_bend_observe` | `W_SLOT_05` | `outer_2020_val` | 468 | `HOLD_CAPACITY_FROZEN` | `False` | `False` | 1.0 |

## 3. `W23_ARC_G1` (`arc_observe`, `W_SLOT_06`) — `CALIBRATION_FAIL`

- W23-G0 Outer Eligible Counts: `2020=2064/606`, `2021=2685/753`, `2022=3449/713`, `2023=4176/715`
- DGP Orthogonalization Audit: `rank(M1_unord)=38`, `max|corr(z_ord, M1_unord)|=0.000e+00`, `R2(z_ord ~ M1)=1.000000`, `P2_scale_std_max_diff=5.000e-12`
- 4-Year Outer Val Cluster Counts: `causal_wave=2787`, `symbol_x_30d=476`, `sync_30d=50`

| Env | Kind | Gamma | Formal N | k_nom | k_pro | Mean eff | Med eff | Mean d(M1-M0) | Mean d(M1-Unord) | Drift | Verdict |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `N0` | `null` | 0.000000 | 2000 | 15 | 1 | -0.004058 | -0.003571 | -0.000063 | 0.000159 | n/a | `PASS` |
| `N1` | `null` | 0.000000 | 2000 | 15 | 0 | -0.004395 | -0.004075 | -0.000280 | -0.000007 | n/a | `PASS` |
| `N2` | `null` | 0.000000 | 2000 | 1 | 0 | -0.004223 | -0.004109 | 0.007933 | -0.004178 | n/a | `PASS` |
| `N2_step` | `null` | 0.000000 | 2000 | 1 | 0 | -0.003750 | -0.003690 | 0.008558 | -0.003691 | n/a | `PASS` |
| `N3` | `null` | 0.000000 | 2000 | 0 | 0 | -0.004216 | -0.004188 | 0.007873 | -0.004131 | n/a | `PASS` |
| `N4` | `null` | 0.000000 | 2000 | 2 | 0 | -0.004383 | -0.004304 | 0.008269 | -0.004299 | n/a | `PASS` |
| `v3A` | `null` | 0.000000 | 2000 | 15 | 1 | -0.004088 | -0.003464 | 0.000222 | -0.000059 | n/a | `FAIL` |
| `v3B` | `null` | 0.000000 | 2000 | 1 | 0 | -0.004237 | -0.004146 | 0.007585 | -0.004149 | n/a | `PASS` |
| `P2_neg_ctrl` | `null` | 0.000000 | 2000 | 0 | 0 | -0.004479 | -0.004343 | 0.006224 | -0.004323 | n/a | `PASS` |
| `P1_delta` | `power_delta` | 0.320312 | 2000 | 1275 | 364 | 0.009974 | 0.009835 | 0.020108 | 0.010135 | r=0.9974 (OK) | `FAIL` |
| `P1_2delta` | `power_2delta` | 0.429688 | 2000 | 1910 | 1364 | 0.020359 | 0.020141 | 0.029744 | 0.020639 | r=1.0180 (OK) | `FAIL` |

- `v3A` Exchangeability & Bias Gate: `exchangeable_weight_share=1.000000` (>=0.80), `singleton_buckets=0`, `mean_swap_rate=0.998358`, `cross_year_donors=0`, `mean_bias_ok=False`, `median_bias_ok=False`, `verdict=FAIL`

### 3.1 `W23_ARC_G1` Power Search & Independent Confirm (`CAL-REV1-R2`)

| Env | Target | Search Draws | Iters | Early Stop | Selected Gamma | Confirm N | Confirm Mean | Confirm Ratio | Confirm rel_SE | Confirm Verdict |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---|
| `P1_delta` | 0.010 | 10496 | 8 | `True` | 0.320312 | 2304 | 0.010092 | 1.0092 | 0.00990 | `PASS` |
| `P1_2delta` | 0.020 | 3072 | 8 | `True` | 0.429688 | 1024 | 0.020146 | 1.0073 | 0.00931 | `PASS` |

## 4. `W23_SPRINT_G1` (`sprint_observe`, `W_SLOT_07`) — `CALIBRATION_FAIL`

- W23-G0 Outer Eligible Counts: `2020=1916/689`, `2021=2617/920`, `2022=3549/883`, `2023=4444/910`
- DGP Orthogonalization Audit: `rank(M1_unord)=38`, `max|corr(z_ord, M1_unord)|=0.000e+00`, `R2(z_ord ~ M1)=1.000000`, `P2_scale_std_max_diff=0.000e+00`
- 4-Year Outer Val Cluster Counts: `causal_wave=3402`, `symbol_x_30d=481`, `sync_30d=50`

| Env | Kind | Gamma | Formal N | k_nom | k_pro | Mean eff | Med eff | Mean d(M1-M0) | Mean d(M1-Unord) | Drift | Verdict |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `N0` | `null` | 0.000000 | 2000 | 13 | 0 | -0.003966 | -0.003539 | -0.000040 | -0.000163 | n/a | `PASS` |
| `N1` | `null` | 0.000000 | 2000 | 20 | 0 | -0.003499 | -0.003218 | 0.000063 | 0.000222 | n/a | `PASS` |
| `N2` | `null` | 0.000000 | 2000 | 0 | 0 | -0.003808 | -0.003730 | 0.002115 | -0.003616 | n/a | `PASS` |
| `N2_step` | `null` | 0.000000 | 2000 | 1 | 0 | -0.004779 | -0.004800 | 0.004500 | -0.004679 | n/a | `PASS` |
| `N3` | `null` | 0.000000 | 2000 | 0 | 0 | -0.004042 | -0.003864 | 0.001722 | -0.003709 | n/a | `PASS` |
| `N4` | `null` | 0.000000 | 2000 | 0 | 0 | -0.003938 | -0.003806 | 0.001934 | -0.003643 | n/a | `PASS` |
| `v3A` | `null` | 0.000000 | 2000 | 20 | 0 | -0.003800 | -0.003475 | -0.000077 | -0.000066 | n/a | `FAIL` |
| `v3B` | `null` | 0.000000 | 2000 | 0 | 0 | -0.004041 | -0.003881 | 0.001661 | -0.003801 | n/a | `PASS` |
| `P2_neg_ctrl` | `null` | 0.000000 | 2000 | 0 | 0 | -0.004177 | -0.004089 | 0.000501 | -0.003724 | n/a | `PASS` |
| `P1_delta` | `power_delta` | 0.289062 | 2000 | 1483 | 510 | 0.010010 | 0.010013 | 0.015973 | 0.010261 | r=1.0010 (OK) | `FAIL` |
| `P1_2delta` | `power_2delta` | 0.390625 | 2000 | 1969 | 1615 | 0.019931 | 0.019977 | 0.025668 | 0.020197 | r=0.9965 (OK) | `HOLD` |

- `v3A` Exchangeability & Bias Gate: `exchangeable_weight_share=1.000000` (>=0.80), `singleton_buckets=0`, `mean_swap_rate=0.998700`, `cross_year_donors=0`, `mean_bias_ok=False`, `median_bias_ok=False`, `verdict=FAIL`

### 4.1 `W23_SPRINT_G1` Power Search & Independent Confirm (`CAL-REV1-R2`)

| Env | Target | Search Draws | Iters | Early Stop | Selected Gamma | Confirm N | Confirm Mean | Confirm Ratio | Confirm rel_SE | Confirm Verdict |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---|
| `P1_delta` | 0.010 | 8192 | 8 | `True` | 0.289062 | 2048 | 0.010014 | 1.0014 | 0.00937 | `PASS` |
| `P1_2delta` | 0.020 | 2816 | 7 | `True` | 0.390625 | 768 | 0.019974 | 0.9987 | 0.00910 | `PASS` |

## 5. Seed Isolation, 4-Way Lock Replay, Guard, Protection & Budget Audit

- 22-Slot x 3-Stage + Historical Seed Audit: `unique_seeds=74720`, `within_stage_dup=0`, `cross_stage=0`, `cross_slot=0`, `historical=0`, `all_disjoint_passed=True`
- `FormalLockStore` 4-Way Read-Only Replay: `slots_verified=22`, `all_replay_ok=True`, `draws_during_replay=0`
- `SandboxAuditGuard`: `sentinels=15/15` (`all_passed=True`), `total_unexpected_denials=0`
- Protected Reconciliation: `core_v1_frozen_11_of_11=True`, `ledger_345_sha256_ok=True`, `protected_unchanged=34/34`, `mismatches=0`
- Budget & Resources: `wall=105.32/192.0 min`, `cpu=6.013/12.8 core-h`, `peak_rss=0.286/8.0 GiB`, `within_builder_caps=True`
- Engineering Checks (`evidence/checks.json`): `passed=42/42`, `all_checks_passed=True`
- Attempts Ledger (`ATTEMPT_LEDGER.jsonl`): `total=37` (`smoke=2`, `pilot=2`, `incident_resume=1`, `readonly_resume=9`, `formal_slot=22`, `repackage_readonly=1`)
- Historical Footnote: `DCE.p` `INC-E01-S2-01` (`w23_p1_new_post_2023_exposure=0`)

## 6. Offline Verification Entrypoint & Stop Point

- Offline stdlib verification: `/usr/bin/python3 -I -B verify.py --public` and `/usr/bin/python3 -I -B verify.py --tamper-test`
- Pure stdlib unit tests: `/usr/bin/python3 -I -B -m unittest discover -s tests -v`
- Real-Y fields (`real_labels`, `real_auc`, `real_p_value`, `real_pnl`, `real_power`) remain strictly `NOT_MEASURED`. Stop point: `NEXT_NONE`.
