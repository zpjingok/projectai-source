# D13-L2-CAL30-01 (LC5-EVO-D1.3_STEP_2) Synthetic Calibration Report

## 1. Verdicts & Scientific Isolation

| Field | Value |
|---|---|
| Work Order | `D13-L2-CAL30-01` (`V1`) |
| Branch / Required Parent | `codex/stop-r2p1-closure-archive` / `62f38b71a84b` |
| Engineering Verdict | `ENGINEERING_PASS_PENDING_L3` |
| Stage A (`R1-R6`) Closeout Verdict | `STAGE_A_PASS` |
| Calibration Verdict | `CALIBRATION_FAIL` (selected sync: `calendar_5d`) |
| Real Y / Scientific Tickets | `0` / `0` (`REAL_AUC=NOT_MEASURED`, `REAL_POWER=NOT_MEASURED`, `REAL_PNL=NOT_MEASURED`) |
| Evolution Ledger Lines | `345` |
| Downstream Gates | `STEP_3=NOT_ISSUED`, `W23_P1=CALIBRATION_FAIL`, `W23_P2=HARD_BLOCKED`, `NEXT=NONE` |

## 2. Stage A: Upstream `Step 1B` (`R1–R6`) Closeout Gate

### R1 Frozen Train-to-Val Cross-Fold Residual Identifiability

| Fold | n_val | L2-01 Rank (NonConst) | L2-01 Active (%) | L2-02 Rank (NonConst) | L2-02 Active (%) |
|---|---:|---:|---:|---:|---:|
| `val_2020` | 840 | 4 (4) | 834 (99.29%) | 4 (4) | 840 (100.00%) |
| `val_2021` | 995 | 4 (4) | 991 (99.60%) | 4 (4) | 995 (100.00%) |
| `val_2022` | 961 | 4 (4) | 959 (99.79%) | 4 (4) | 961 (100.00%) |
| `val_2023` | 980 | 4 (4) | 980 (100.00%) | 4 (4) | 980 (100.00%) |

### R4 & R5 Clean Per-Fold Scoring Sets & Independent Wave Weights

- Outer 2020–2023 `L4_COMMON_AGE4` raw = `3807`, `H8` clean (no carry-in) = `3781`, `H12` clean primary (`CLEAN_H12_PURGED`) = `3776`

| Fold | Clean n | Unique Waves | Sym x 5d G | Sync 5d G | Train Prefix n | Train Waves |
|---|---:|---:|---:|---:|---:|---:|
| `val_2018` | 719 | 412 | 333 | 70 | 1191 | 679 |
| `val_2019` | 830 | 470 | 393 | 71 | 1915 | 1092 |
| `val_2020` | 840 | 465 | 384 | 71 | 2745 | 1562 |
| `val_2021` | 995 | 537 | 440 | 70 | 3589 | 2029 |
| `val_2022` | 961 | 548 | 443 | 70 | 4587 | 2566 |
| `val_2023` | 980 | 536 | 438 | 70 | 5557 | 3117 |

- `R2` spec frozen: `RIGHT_CENSORED_CAUSAL_RECOVERY_LEAD_V1` (T01/T03/T07 max recompute diff = `0.000e+00`). `R6` outer joint 8-col residual rank = `8`, `corr(T02_resid, T06_resid) = 0.9988`, bilateral conditional ranks `L2-01|L2-02 = 4`, `L2-02|L2-01 = 4`.

## 3. Stage B (Bootstrap Parity), Stage C (DGP Injection) & Stage D (Timing Preflight)

- Stage B (`200` reps, `B_bf=2000` vs `B_fast=20000`): median `|dp| = 0.000450` (`<= 0.005`), median `|dLCB| = 0.000304` (`<= 0.0005`), decision agreement = `100.00%` (`>= 98.5%`), passed = `True`.
- Stage C DGP validation (`N_val = 1500`/env): max `|delta_hat - target| = 0.000606` (`<= 0.001`), all_passed = `True`.
- Stage D (`50` full reps): mean wall/rep = `0.2972s`, extrapolated `144000` reps wall = `2.477h` (`<= 9.6h`), CPU core-hours = `10.645` (`<= 57.6`), peak RSS = `1.262 GiB`.

## 4. Formal 25-Environment Matrix (`FORMAL`, `N = 2,000`/env, `calendar_5d` Primary)

| Env | Category | FWER / FP | Coverage | S1 Nom / G1 | S2 Nom / G1 | Mean Eff S1 / S2 | 5d Verdict | 10d Verdict |
|---|---|---:|---:|---:|---:|---:|---|---|
| `N01` | `NULL` | 2 | 1917 | 1 / 1 | 1 / 1 | -0.0031 / -0.0031 | `PASS` | `PASS` |
| `N02` | `NULL` | 1 | NA | 1 / 0 | 0 / 0 | -0.0029 / -0.0031 | `PASS` | `PASS` |
| `N03` | `NULL` | 6 | NA | 3 / 0 | 3 / 0 | -0.0005 / -0.0005 | `PASS` | `PASS` |
| `N04` | `BOUNDARY_NULL` | 10 | NA | 3 / 0 | 7 / 0 | -0.0005 / -0.0004 | `PASS` | `PASS` |
| `N05A` | `BOUNDARY_NULL` | 0 | NA | 0 / 0 | 0 / 0 | -0.0159 / -0.0157 | `PASS` | `PASS` |
| `N05B` | `ENGINE_BOUNDARY_ONLY` | 49 | 1894 | 27 / 27 | 24 / 24 | -0.0000 / +0.0002 | `PASS` | `PASS` |
| `N06` | `BOUNDARY_NULL` | 0 | NA | 0 / 0 | 0 / 0 | -0.0639 / -0.0655 | `PASS` | `PASS` |
| `N07` | `BOUNDARY_NULL` | 0 | NA | 0 / 0 | 0 / 0 | -0.0072 / -0.0069 | `PASS` | `PASS` |
| `N08` | `NULL` | 1 | 1716 | 1 / 1 | 0 / 0 | -0.0061 / -0.0063 | `FAIL` | `FAIL` |
| `N09` | `DEPENDENCE_NULL` | 0 | 1942 | 0 / 0 | 0 / 0 | -0.0022 / -0.0023 | `PASS` | `PASS` |
| `N10` | `DEPENDENCE_NULL` | 3 | 1941 | 3 / 2 | 1 / 1 | -0.0022 / -0.0022 | `PASS` | `PASS` |
| `N11` | `DEPENDENCE_NULL` | 1 | 1930 | 0 / 0 | 1 / 0 | -0.0030 / -0.0031 | `PASS` | `PASS` |
| `N12` | `DEPENDENCE_NULL` | 5 | 1916 | 5 / 2 | 1 / 0 | -0.0032 / -0.0030 | `PASS` | `PASS` |
| `N13` | `DEPENDENCE_NULL` | 8 | 1732 | 5 / 0 | 3 / 0 | -0.0006 / -0.0006 | `FAIL` | `FAIL` |
| `N14` | `PARTIAL_NULL` | 4 | NA | 1903 / 1887 | 4 / 0 | +0.0202 / -0.0005 | `PASS` | `PASS` |
| `N15` | `NULL` | 1 | NA | 0 / 0 | 1 / 0 | -0.0009 / -0.0007 | `PASS` | `PASS` |
| `N16` | `NULL` | 6 | NA | 1 / 0 | 6 / 0 | -0.0005 / -0.0004 | `PASS` | `PASS` |
| `N17` | `NULL` | 2 | 1936 | 2 / 0 | 0 / 0 | -0.0022 / -0.0023 | `PASS` | `PASS` |
| `N18` | `NULL` | 2 | NA | 2 / 2 | 1 / 1 | -0.0041 / -0.0042 | `PASS` | `PASS` |
| `P01` | `POSITIVE` | 1715 | 1891 | 1241 / 928 | 1374 / 965 | +0.0101 / +0.0100 | `FAIL` | `FAIL` |
| `P02` | `POSITIVE` | 1997 | 1906 | 1896 / 1881 | 1947 / 1940 | +0.0200 / +0.0200 | `PASS` | `PASS` |
| `P03` | `POSITIVE` | 1961 | 1888 | 1913 / 1900 | 1327 / 902 | +0.0202 / +0.0098 | `FAIL` | `FAIL` |
| `P04` | `POSITIVE` | 1982 | 1906 | 1256 / 946 | 1954 / 1949 | +0.0102 / +0.0202 | `FAIL` | `FAIL` |
| `P05` | `POSITIVE_STRESS` | 1799 | 1820 | 1390 / 992 | 1419 / 998 | +0.0103 / +0.0104 | `FAIL` | `FAIL` |
| `P06` | `POSITIVE_STRESS` | 1981 | 1828 | 1925 / 1913 | 1929 / 1919 | +0.0203 / +0.0201 | `HOLD` | `HOLD` |

## 5. Independent Confirmation, Base-Rate Stress & Cluster Variance Attribution

- `CONFIRM_PRIMARY` (`calendar_5d`, `25 x 2,000 = 50,000` reps): `18` / `25` PASS.
- `CONFIRM_FALLBACK_10D` triggered: `False`.
- `BASE_RATE_STRESS_020` (`calendar_5d`, `11 x 2,000 = 22,000` reps): `7` / `11` PASS.
- `BASE_RATE_STRESS_050` (`calendar_5d`, `11 x 2,000 = 22,000` reps): `7` / `11` PASS.
- `FormalLockStore` chain valid: `True`, total locked slots = `72`, head = `a8fedbc50ed4db81`.

### Cluster Variance Attribution (`FORMAL` `P02` & `N13` Representative)

| Env | Wave SE | Sym-5d SE | Sync-5d SE | Sync-10d SE | Sync-30d SE | Binding Max-p Share (5d: Wave/Sym/Sync) |
|---|---:|---:|---:|---:|---:|---|
| `N01` | 0.00545 | 0.00545 | 0.00541 | 0.00538 | 0.00523 | 49.0% / 20.9% / 30.1% |
| `N09` | 0.00340 | 0.00340 | 0.00339 | 0.00336 | 0.00323 | 62.5% / 14.2% / 23.2% |
| `N10` | 0.00360 | 0.00359 | 0.00357 | 0.00353 | 0.00338 | 59.1% / 15.7% / 25.3% |
| `N13` | 0.00692 | 0.00692 | 0.00693 | 0.00691 | 0.00671 | 59.5% / 16.2% / 24.3% |
| `P01` | 0.00751 | 0.00751 | 0.00746 | 0.00742 | 0.00727 | 68.6% / 14.8% / 16.6% |
| `P02` | 0.00814 | 0.00816 | 0.00811 | 0.00805 | 0.00792 | 79.8% / 10.0% / 10.1% |
| `P06` | 0.00889 | 0.00890 | 0.00884 | 0.00880 | 0.00849 | 80.4% / 10.7% / 8.9% |

## 6. G1 Gate Waterfall, L1 Equal-Weight & L4 Alarm Replay Diagnostics

- `FORMAL P02` Slot `L2-01` sequential waterfall (`N=2000`): Support=2000, Nominal=1896, Delta=1891, Brier=1891, Yearly=1890, Within=1889, LOSO=1881.
- `FORMAL P02` mechanism diagnostics: `L1_SUBOPP_EQUAL_WEIGHT` mean `dAUC(S1, M1_unord) = +0.01424`; `L4_ARM` (`q=0.20`, `H8` cooldown) mean paired lead (both-triggered subopps) = `-0.1884` bars, Platt fallback rate = `0.000%`.

## 7. Mandatory Checks, Exposure & Resource Consumption

- Mandatory checks passed: `12` / `12` (`all_passed=True`)
- Exposure audit: `real_y = 0`, `market_data_reads = 0`, `base30_private_ohlc_reads = 0`, `post_2023_reads = 0`, `guard_unexpected_denials = 0`.
- Resource consumption (Tier L): wall = `401.95` min, CPU core-hours = `40.195`, peak RSS = `0.549` GiB, `gpu_devices = 0`, `within_tier_l_caps = True`.
