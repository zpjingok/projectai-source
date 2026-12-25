# D13-L2-POOL30-01 (LC5-EVO-D1.3_STEP_1B) Blind Pool Report

## 1. Verdicts & Scientific Isolation

| Field | Value |
|---|---|
| Work Order | `D13-L2-POOL30-01` (`V1`) |
| Branch / Required Parent | `codex/stop-r2p1-closure-archive` / `db26f24605f7` |
| Upstream Foundation | `D13-G0-BASE30-01` @ `793570cac9fa` (`VERIFIED_PASS`) |
| Engineering Verdict | `ENGINEERING_PASS_PENDING_L3` |
| Capacity Verdict | `PASS_CAPACITY_GREEN` |
| Identifiability Verdict | `PASS_IDENTIFIABILITY` |
| Real Y / Scientific Tickets | `0` / `0` |
| Evolution Ledger Lines | `345` |
| Candidate Family Size (`m`) | `2` (`L2-01`, `L2-02`) |
| Downstream Gates | `STEP_2=NOT_ISSUED`, `W23_P2=HARD_BLOCKED`, `NEXT=NONE` |

## 2. Layer 1–4 Conservation & Upstream BASE30 Parity

| Layer / Table | Rows | Notes |
|---|---:|---|
| Upstream BASE30 `decision_base` | 211602 | `331` segments, `107685` 60m bars, MA/ATR parity diffs = `0` |
| Layer 1 `observation_trace` | 64510 | core-valid = 64442, missing-core = 68 |
| Layer 2 `wave_index` (with >=1 pullback) | 4780 | total B-confirmed waves incl. no-pullback = 11614 |
| Layer 3 `subopportunity_index` | 13203 | `L4_COMMON_AGE4` accepted = 6558 |
| Layer 4A `l4_common_age4` (`age==4`, H8 cooldown) | 6558 | cooldown rejects = 1154, pre-age4 rejects = 5484 |
| Layer 4A `l1_equal_weight` | 64442 | weight sum = 13186.000000 vs valid subopps = 13186 |
| Layer 4B `arm_replay_index` | 64442 | physically separated from `L4_COMMON_AGE4` |

### Subopportunity `L4_COMMON_AGE4` Attrition Conservation

| Status | Count |
|---|---:|
| `ACCEPTED_L4_COMMON_AGE4` | 6558 |
| `COMMON_COOLDOWN_REJECT` | 1154 |
| `REJECT_AGE4_MISSING_CORE_FEATURE` | 7 |
| `REJECT_PRE_AGE4_REARMED` | 4237 |
| `REJECT_PRE_AGE4_SEGMENT_END` | 36 |
| `REJECT_PRE_AGE4_SEPARATED` | 1211 |

## 3. Fold Capacity & Maturity Upper Bounds (`L4_COMMON_AGE4`)

| Scope | L4 Events | Waves | H8 Same-Contract | H12 Same-Contract | H8 Dom-Window | H12 Dom-Window | Sync-5d G (df) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `overall` | 6558 | 3661 | 6543 | 6538 | 6472 | 6421 | 563 (562) |
| `outer_4y` | 3807 | 2099 | 3796 | 3791 | 3746 | 3706 | 283 (282) |
| `train_2016_2019` | 2751 | 1564 | 2747 | 2747 | 2726 | 2715 | 282 (281) |
| `val_2020` | 845 | 469 | 843 | 842 | 830 | 822 | 73 (72) |
| `val_2021` | 1006 | 540 | 1002 | 1000 | 988 | 977 | 71 (70) |
| `val_2022` | 971 | 553 | 969 | 968 | 956 | 945 | 73 (72) |
| `val_2023` | 985 | 540 | 982 | 981 | 972 | 962 | 70 (69) |

### Planning Capacity Diagnostics

- Outer 4y unique parent macro waves (all subopps): `2703` (status: `GREEN`)
- Outer 4y subopportunities: `7753` (`L4_COMMON_AGE4`: `3807`, status: `GREEN`)
- Contributing symbols (`L4_COMMON_AGE4`): `10` / 10; max single-symbol share: `14.15%` (`SHFE.ni`, status: `GREEN`)
- Core feature completeness on Layer 1: `99.89%`
- Market-wide longest no-opportunity gap (`L4_COMMON_AGE4`): `5` trading days (all Layer-1 obs: `4` trading days)

## 4. Temporal Ordering Identifiability (`L4_COMMON_AGE4`, `M1_unordered`-Orthogonal Residuals)

| Window / Fold | n | L2-01 Rank | L2-01 NonConst | L2-01 Active (%) | L2-02 Rank | L2-02 NonConst | L2-02 Active (%) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `train_2016_2019` | 2751 | 4 | 4 | 2747 (99.85%) | 4 | 4 | 2751 (100.00%) |
| `train_2016_2020` | 3596 | 4 | 4 | 3586 (99.72%) | 4 | 4 | 3596 (100.00%) |
| `train_2016_2021` | 4602 | 4 | 4 | 4588 (99.70%) | 4 | 4 | 4602 (100.00%) |
| `train_2016_2022` | 5573 | 4 | 4 | 5557 (99.71%) | 4 | 4 | 5573 (100.00%) |
| `val_2020` | 845 | 4 | 4 | 839 (99.29%) | 4 | 4 | 845 (100.00%) |
| `val_2021` | 1006 | 4 | 4 | 1002 (99.60%) | 4 | 4 | 1006 (100.00%) |
| `val_2022` | 971 | 4 | 4 | 969 (99.79%) | 4 | 4 | 971 (100.00%) |
| `val_2023` | 985 | 4 | 4 | 985 (100.00%) | 4 | 4 | 985 (100.00%) |
| `overall_2016_2023` | 6558 | 4 | 4 | 6542 (99.76%) | 4 | 4 | 6558 (100.00%) |

## 5. ME Pullback Quiet Activation (`me_pullback_quiet_l2_v1`) & A × B Cross-Tab

- `BASE30` `ME_pullback_quiet` preserved untouched: `211602` / `211602` (`UNKNOWN_DEFERRED_TO_STEP_1B`)
- Zero-candidate-pollution check (ME & L3/L4 excluded from candidate identity): `True`

| `me_pullback_quiet_l2_v1` State | Layer 1 Obs | `L4_COMMON_AGE4` |
|---|---:|---:|
| `FALSE` | 49507 | 6348 |
| `TRUE` | 1224 | 140 |
| `UNKNOWN_AGE_LT_2` | 13112 | 0 |
| `UNKNOWN_INSUFFICIENT_HISTORY` | 80 | 4 |
| `UNKNOWN_LIMIT_CONFLICT` | 490 | 51 |
| `UNKNOWN_ZERO_PUSH_MEDIAN_RANGE` | 97 | 15 |

### A (Pure-Price) × B (MA-Fan) 4-Cell Active Bar-Direction Cross-Tab (`211,602 × 2 = 423,204`)

| Cell | Count |
|---|---:|
| `A_FALSE_B_FALSE` | 274390 |
| `A_FALSE_B_TRUE` | 83086 |
| `A_OR_B_UNKNOWN` | 1498 |
| `A_TRUE_B_FALSE` | 40664 |
| `A_TRUE_B_TRUE` | 23566 |

## 6. Synchronous Time-Block Skeleton (`L4_COMMON_AGE4`, Wave-Anchor Primary)

| Scheme | Overall G (df) | Outer-4y G (df) | Outer-4y Max Share | Outer-4y `N_conc` (Descriptive Only) | Outer Cross-Block Waves |
|---|---:|---:|---:|---:|---:|
| `calendar_3d` | 871 (870) | 445 (444) | 0.97% | 318.79 | 628 |
| `calendar_5d` | 563 (562) | 283 (282) | 0.97% | 231.55 | 492 |
| `calendar_10d` | 292 (291) | 147 (146) | 1.29% | 131.56 | 281 |
| `calendar_20d` | 146 (145) | 74 (73) | 2.08% | 69.30 | 132 |
| `calendar_30d` | 98 (97) | 50 (49) | 3.07% | 47.17 | 84 |
| `trading_3d` | 647 (646) | 324 (323) | 0.97% | 267.11 | 534 |
| `trading_5d` | 389 (388) | 195 (194) | 1.21% | 176.43 | 330 |
| `trading_10d` | 195 (194) | 98 (97) | 1.73% | 92.92 | 180 |
| `trading_20d` | 98 (97) | 50 (49) | 2.89% | 47.54 | 88 |
| `trading_30d` | 65 (64) | 33 (32) | 3.78% | 32.15 | 65 |
| `sync_30d_compat` | 98 (97) | 50 (49) | 3.07% | 47.17 | 84 |

## 7. Step 2 Calibration Interface (`contract/CALIBRATION_INTERFACE.json`) & Checks

- Frozen parameters: `H=8`, `u=1`, `d=1`, `A=ATR60(t0)`, `delta=0.01`, `m=2`, `q=0.2`, `N_formal=2000`, `FWER<=126`, `Coverage>=1874`, `Power>=1636`
- Primary sync: `calendar_5d` with internal triplet `['causal_wave', 'symbol_calendar_5d', 'sync_calendar_5d']` (`forbid_sync_30d_inside_5d_max_k=True`); fallback `calendar_10d`; stress `calendar_30d`
- Formal environments: `21` (`formal_base_replicates=42000`), dual-track N05 `['N05A_E2E_U_NUISANCE_DRAG', 'N05B_EXACT_PAIRED_MARGIN_0_2DELTA']`, parent G1 ref `handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md:182`
- Mandatory checks passed: `14` / `14` (`all_passed=True`)
- Direct `market-data/` reads: `0`; Post-2023 rows: `0`; Real Y reads: `0`
- Private Parquet tables committed: `10` / 10 (local-only, logical `canonical_sha256` bound)
