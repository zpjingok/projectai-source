# LC5-EVO-D1.2 / CP-3 / Container 3A (`U20` Mother Baseline) Technical Report

## 1. Executive Scope, Governance & Pre-Frozen Family Contract

- **Protocol ID**: `LC5-EVO-D1.2-CP3-3A-U20-MOTHER-BASELINE-V1`
- **Role / Voting Slots**: `MOTHER_BASELINE_ANCHOR` (`voting_slots_consumed = 0`)
- **Pre-Frozen Family Manifest**: `m_U = 6` voting slots (`EV10, EV11, EV14, EV16, EV13, SEC10_3`), `alpha_bonf = 0.008333`, explicit non-voting entries `U20` & `EV12` (`family_manifest_content_sha256 = ad45cb1dc93409eb5026a667281bb02cc86efc4d90bb30cb39cf27ec04467960`).
- **Data Lock**: `D10` (`10` symbols) `60m` + causal closed `5m` sub-bars (`< 1704067200`), `post_2023_rows_materialized = 0`, `non_d10_rows_materialized = 0`, `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`.
- **Historical Footnote**: `DCE.p` `INC-E01-S2-01` (`CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`, new exposure `= 0`).
- **P0 / P1 / P2 Verdicts**: `P0 = P0_BLIND_PRECHECK_PASS` | `P1 = CALIBRATION_PASS` (`20/20` PASS, `N = 2000`) | `P2 = SCORED_ONCE_20K_BOOTSTRAP`.

## 2. Exact `01c` Count Reconciliation (Actuals vs Illustrative Pre-Census Estimates)

| Metric | Verified `01c` Actual | `U20` Rebuilt Actual | Exact Match |
| :--- | ---: | ---: | :---: |
| Active main-contract 60m bars | 107685 | 107685 | YES |
| Eligible `U_60m` bars (`ATR60 > 0`) | 107092 | 107092 | YES |
| Eligible bidirectional endpoints (`s = ±1`) | 214184 | 214184 | YES |
| Anchored non-overlapping `32`-bar blocks | 3350 | 3350 | YES |
| Strictly fold-interior `32`-bar blocks | 3314 | 3314 | YES |
| Fold-straddling `32`-bar blocks dropped (`ADV-01C-RT-03`) | 36 | 36 | YES |
| `H32+4`-purged fold-interior `32`-bar blocks | 3244 | 3244 | YES |
| `symbol x 30d` calendar blocks | 809 | 809 | YES |
| Cross-symbol `sync 30d` calendar blocks | 98 | 98 | YES |
| `ATR240` valid / missing eligible bars | 105110 / 1982 | 105110 / 1982 | YES |

- **Reconciliation Note**: Reconciles verified 01c D10 60m actuals (107,685 active bars, 107,092 eligible U_60m bars / 214,184 bidirectional endpoints, 3,350 anchored 32-bar blocks, 3,314 strictly in-fold, 36 fold-straddling blocks, 3,244 H32+4-purged blocks, 809 symbol x 30d, 98 sync 30d) against illustrative pre-census estimates in D1.2/RC2.1 text (e.g. nominal 500 waves/yr synthetic default vs actual 414..495 anchored 32-bar blocks/outer-year and 12..13 sync 30d blocks/outer-year).
- **Causal `5m` Sub-Bar Tie-Breaks**: total same-60m ties `= 745` (`CLEAN_ADVANCE = 347`, `EARLY_BREAKDOWN = 371`, `AMBIGUOUS_SAME_BAR = 27`, `15m` fallback on `CZCE.OI701 = 8`).

## 3. Stage `P0` Blind Precheck (`<= 2019` Only, Zero Outer `Y` Access)

- **Causality & Mirror Checks**: prefix-truncation tamper max err `= 0.0`, mirror symmetry max err `= 1.110e-16`, pure-Python 10-symbol feature parity max err `= 3.553e-15`.
- **`SUBBRANCH_05` Train (`2016..2019`) 4-State Counts**: `CLEAN_ADVANCE = 36994`, `EARLY_BREAKDOWN = 55552`, `UNRESOLVED_DRIFT = 54`, `AMBIGUOUS_SAME_BAR = 8` -> single-class OVR tag `= HOLD_RARE_SINGLE_CLASS` (active OVR classes `[0, 1]`; all 4 columns retained in Brier/log-loss).
- **Real `<= 2019` Residual `ICC` (`ADV-01C-RT-04`, `n = 51374` OOF endpoints)**:
  - Paired Brier diff (`U1 - V1`): `block_32 = 0.007005`, `symbol x 30d = 0.000815`, `sync 30d = 0.000526.`
  - `V1` binary residual (`v3B` calibration): `block_32 = 0.138503`, `symbol x 30d = 0.039136`, `sync 30d = 0.011942.`
- **`1%` (`N = 20`) Pilot Extrapolation**: raw `105.752 min`, `x1.25` conservative `132.189 min / 8.8126 core-h` (within `380.0 min / 38.0 core-h` cap: `True`).

## 4. Stage `P1` Control-N3_v3 Formal Calibration (`N = 2,000` Rounds, `seed_root = 20261216`)

- **Overall `P1` Verdict**: `CALIBRATION_PASS` (`20` PASS / `0` HOLD / `0` FAIL across `20` environments; wall `4796.7124 s`, total CPU `5.371106 core-h`).

| Environment | Task | `N` | Nominal Reject | Full Promo | Primary Rate | Wilson 95% CI | Mean Metric | Verdict |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | ---: | :---: |
| `G1_N0` | G1 | 2000 | 71 | 12 | 0.0355 | [0.0282, 0.0445] | -0.00020 | `PASS` |
| `G1_N1` | G1 | 2000 | 5 | 1 | 0.0025 | [0.0011, 0.0058] | -0.00327 | `PASS` |
| `G1_N2` | G1 | 2000 | 6 | 0 | 0.0030 | [0.0014, 0.0065] | -0.00223 | `PASS` |
| `G1_N2_step` | G1 | 2000 | 87 | 10 | 0.0435 | [0.0354, 0.0533] | -0.00025 | `PASS` |
| `G1_N3` | G1 | 2000 | 5 | 0 | 0.0025 | [0.0011, 0.0058] | -0.00264 | `PASS` |
| `G1_N4` | G1 | 2000 | 5 | 0 | 0.0025 | [0.0011, 0.0058] | -0.00273 | `PASS` |
| `G1_P1_2delta` | G1 | 2000 | 1993 | 1944 | 0.9720 | [0.9638, 0.9784] | 0.03068 | `PASS` |
| `G1_P1_delta` | G1 | 2000 | 1744 | 1063 | 0.8720 | [0.8566, 0.8859] | 0.01603 | `PASS` |
| `G1_P2_neg_ctrl` | G1 | 2000 | 4 | 0 | 0.0020 | [0.0008, 0.0051] | -0.00268 | `PASS` |
| `G1_v3A` | G1 | 2000 | 69 | 0 | 0.0345 | [0.0274, 0.0434] | 0.00014 | `PASS` |
| `G1_v3B` | G1 | 2000 | 65 | 0 | 0.0325 | [0.0256, 0.0412] | -0.00046 | `PASS` |
| `G2_N0` | G2 | 2000 | 3 | 0 | 0.0015 | [0.0005, 0.0044] | -0.00017 | `PASS` |
| `G2_N1` | G2 | 2000 | 1 | 0 | 0.0005 | [0.0001, 0.0028] | -0.00267 | `PASS` |
| `G2_N2` | G2 | 2000 | 0 | 0 | 0.0000 | [0.0000, 0.0019] | -0.00253 | `PASS` |
| `G2_N2_step` | G2 | 2000 | 4 | 0 | 0.0020 | [0.0008, 0.0051] | -0.00242 | `PASS` |
| `G2_N3` | G2 | 2000 | 0 | 0 | 0.0000 | [0.0000, 0.0019] | -0.00273 | `PASS` |
| `G2_N4` | G2 | 2000 | 1 | 0 | 0.0005 | [0.0001, 0.0028] | -0.00351 | `PASS` |
| `G2_P1_2delta` | G2 | 2000 | 2000 | 2000 | 1.0000 | [0.9981, 1.0000] | 0.07303 | `PASS` |
| `G2_P1_delta` | G2 | 2000 | 1963 | 1240 | 0.9815 | [0.9746, 0.9865] | 0.04015 | `PASS` |
| `G2_P2_neg_ctrl` | G2 | 2000 | 1 | 0 | 0.0005 | [0.0001, 0.0028] | -0.00357 | `PASS` |

- **`v3A` Exchangeable Audit**: `valid_weight = 1.0000` (`>= 0.80`), `mean ΔAUC = 0.000139` (`|.| <= 0.003`), `median ΔAUC = 0.000000` (`|.| <= 0.003`), passed `= True`.

## 5. Stage `P2` Outer Walk-Forward Anchor Scores (`2020..2023`, `B = 20,000` Paired Block Bootstrap)

- **Outer Scorable Pool**: `118542` endpoints across `1857` `block_32`, `486` `symbol x 30d`, and `50` `sync 30d` blocks.
- **Outer 4-State Counts (`2020..2023`)**: `CLEAN_ADVANCE = 47952`, `EARLY_BREAKDOWN = 70511`, `UNRESOLVED_DRIFT = 60`, `AMBIGUOUS_SAME_BAR = 19`.

### 5.1 `G1` Binary `CLEAN_ADVANCE` Paired Comparisons (Conservative 3-Scheme `m_U = 6`)

| Comparison | Cand AUC | Base AUC | Point `ΔAUC` | Cons. Bonf 95% LB | Max 1s `p` | Point `Brier_skill` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `U1 vs V1` | 0.506350 | 0.506610 | -0.000260 | -0.002099 | 0.64627 | -0.000030 |
| `U1 vs V0` | 0.506350 | 0.501588 | 0.004762 | -0.007618 | 0.17199 | 0.000031 |
| `V1 vs V0` | 0.506610 | 0.501588 | 0.005022 | -0.006073 | 0.13504 | 0.000061 |

### 5.2 `G2` 4-State Multinomial Softmax Paired Comparisons (Conservative 3-Scheme `m_U = 6`)

| Comparison | Cand Macro AUC | Base Macro AUC | Point `ΔMacro AUC` | Bonf LB (Macro) | Point `Brier_skill` | Bonf LB (BS) | Min Active Class `ΔAUC` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `U1 vs V1` | 0.506172 | 0.506575 | -0.000402 | -0.001885 | -0.000072 | -0.000225 | -0.000412 |
| `U1 vs V0` | 0.506172 | 0.503859 | 0.002313 | -0.008597 | 0.000001 | -0.000728 | 0.002281 |
| `V1 vs V0` | 0.506575 | 0.503859 | 0.002716 | -0.007285 | 0.000073 | -0.000541 | 0.002673 |

### 5.3 Per-Fold (`2020..2023`) Breakdown (`U1 vs V1`)

| Year | `G1` `V0` AUC | `G1` `V1` AUC | `G1` `U1` AUC | `G1` `ΔAUC(U1-V1)` | `G2` `ΔMacro(U1-V1)` | `G2` `BS_skill(U1-V1)` |
| :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2020 | 0.500000 | 0.511649 | 0.513336 | 0.001687 | 0.000883 | -0.000023 |
| 2021 | 0.499885 | 0.510577 | 0.510818 | 0.000242 | 0.000116 | -0.000033 |
| 2022 | 0.500000 | 0.504484 | 0.504899 | 0.000414 | 0.000546 | 0.000056 |
| 2023 | 0.506466 | 0.499730 | 0.496346 | -0.003384 | -0.003155 | -0.000290 |

### 5.4 Leave-Top-Symbol-Out & Ambiguous-Same-Bar Sensitivity

- **Leave-Top-Symbol-Out (`G1 U1-V1`)**: top symbol `= DCE.p`, excluding top `ΔAUC = -0.000534`, retention `= 2.0515`.
- **Leave-Top-Symbol-Out (`G2 U1-V1`)**: top symbol `= DCE.p`, excluding top `ΔMacro = -0.000615`, retention `= 1.5286`.
- **Ambiguous-Same-Bar Sensitivity (`n = 19` outer rows)**: primary (`ambig=0`) `ΔAUC(U1-V1) = -0.000260`, all-up (`ambig=1`) `= -0.000237`, drop-ambig `= -0.000251`, sign flipped `= False`.

## 6. Protection, Ledger Prefix & Budget Accounting

- **Protected Read-Only Files**: `31/31` byte-identical (`core_v1 FROZEN.sha256` `11/11`).
- **Append-Only Ledger (`runs/evolution_ledger.jsonl`)**: pre-CP-3 prefix (`319` lines, `212541` B, SHA-256 `3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a`) verified unchanged; final line count `= 321`.
- **Budget Usage**: Builder assignment-to-seal wall `132.2833 / 380.0 min`, measured CPU `5.803082 / 38.0 core-h`, peak RSS `840.23 MiB`, `within_all_caps = True`.
