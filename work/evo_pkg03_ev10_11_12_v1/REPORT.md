# `LC5-EVO-D1.2 / CP-3 / Container 3B / Package 03` Report (`EV10 / EV11 / EV12 / SEC10_3`)

All numbers below are rendered by `src/render_report.py` from `evidence/*.json`; nothing is typed by hand.

## 1. Verdicts

| Card | Role | P0 | P1 | P2 / result | Slot p (IU) |
|---|---|---|---|---|---:|
| EV10 | G1 slot 1 | P0_BLIND_PRECHECK_PASS | CALIBRATION_FAIL | P1_STOP_NO_UNBLIND | 1.000000 |
| EV11 | G2 slot 2 | P0_BLIND_PRECHECK_PASS | CALIBRATION_PASS | G2_SLOT_FAIL | 0.689016 |
| EV12 | KNOWLEDGE_ONLY (0 slots) | P0_BLIND_PRECHECK_PASS | n/a | 2020:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None), 2021:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None), 2022:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None), 2023:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None) | n/a |
| SEC10_3 | G1 slot 6 | n/a | n/a | DEFERRED_BUDGET | 1.000000 |

## 2. Isolation, reconciliation and P0

- U20 reconciliation: exact = `True`, rows checked = 214184, close_ts mismatches = 0, close/ATR60/disp16/pos20/mr16 max errors = 0.000 / 0.000 / 0.000 / 0.000 / 0.000.
- Static candidate features: parity max err = 0.000, mirror max err = 0.000, prefix-tamper max err = 0.000; max close_ts = 1703862000 (< 1704067200: `True`).
- Causal 5m inside bar t: bars with >= 2 sub-bars = 107003, missing = 89, CZCE.OI701 15m fallback = 542, causal violations = 0; 128-bar history missing rows = 1360.
- T01: `PASS_WITH_DISCLOSURE` (B0 candidate block bit-identical = `True`, B1 changes = `True`, differing inherited U20 columns = `['bar_shock_d8', 'log_atr24_atr60']`).
- Grammar symbol parity / mirror: `PASS`; grammar + pace prefix tamper: `PASS`; candidate-block clock/symbol one-hots = 0.
- B0 directional residual ICC (<= 2019): block_32 = 0.1336, sync_30d = 0.0152; SUBBRANCH_05 train class counts = `{"0": 36994, "1": 55552, "2": 54, "3": 8}`.
- Exposure: locked_domain_open_count = 0, repo_other_allowed = 0, network_allowed_count = 0 (recomputed from the trace by `verify_pkg03.py`).

## 3a. EV10 P1 Control-N3_v3 (N = 2,000)

| Environment | Nominal rejects | Full promotions | Binding gate | Verdict |
|---|---:|---:|---|---|
| `EV10_G1_N0` | 67 | 7 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_N1` | 66 | 4 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_N2` | 38 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_N2_step` | 102 | 23 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_N3` | 38 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_N4` | 46 | 4 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_P1_2delta` | 1997 | 1972 | FULL_PROMOTION_AT_2DELTA (binding) | PASS |
| `EV10_G1_P1_delta` | 1552 | 732 | POWER_NOMINAL_REJECTION_AT_DELTA (binding) | FAIL |
| `EV10_G1_P2_neg_ctrl` | 45 | 1 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_v3A` | 71 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_v3B` | 91 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |

P1 verdict: `CALIBRATION_FAIL` (10 PASS / 0 HOLD / 1 FAIL).

## 3b. EV11 P1 Control-N3_v3 (N = 2,000)

| Environment | Nominal rejects | Full promotions | Binding gate | Verdict |
|---|---:|---:|---|---|
| `EV11_G2_N0` | 4 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_N1` | 2 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_N2` | 0 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_N2_step` | 3 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_N3` | 0 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_N4` | 0 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_P1_2delta` | 2000 | 1984 | FULL_PROMOTION_AT_2DELTA (binding) | PASS |
| `EV11_G2_P1_delta` | 1965 | 782 | POWER_NOMINAL_REJECTION_AT_DELTA (binding) | PASS |
| `EV11_G2_P2_neg_ctrl` | 0 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |

P1 verdict: `CALIBRATION_PASS` (9 PASS / 0 HOLD / 0 FAIL).

## 4. EV10 P2 (G1, B = 20,000)

STOPPED AT P1 (`CALIBRATION_FAIL`, hard gate enforced: ZERO outer-fold Y unblinding; `p = 1.0`, `m_U = 6` intact).

## 5. EV11 P2 (G2, B = 20,000)

- Primary challenger vs B_pace: Δmacro OVR AUC [0,1] = 0.002131 (LB -0.003476), Brier skill = -0.000026 (LB -0.000421), min active-class ΔAUC = 0.002093.
- IU vs frozen U20 V1: Δmacro = 0.001857 (LB -0.003635), Brier skill = -0.000089 (LB -0.000534). Slot p = 0.68902.

| Gate | Result |
|---|---|
| bonferroni_m6_lb_brier_gt_0 | FAIL |
| bonferroni_m6_lb_macro_gt_0 | FAIL |
| brier_skill_ge_0p020 | FAIL |
| delta_macro_ovr_auc_ge_0p020 | FAIL |
| iu_vs_U20_V1_macro_and_brier_lb_gt_0 | FAIL |
| loso_retention_ge_0p60 | FAIL |
| no_active_class_drop_gt_0p010 | PASS |

| Comparison | Δmacro OVR AUC [0,1] | Brier skill | min active ΔAUC | Bonf LB macro | Bonf LB Brier |
|---|---:|---:|---:|---:|---:|
| B_pace_vs_U20_V1 | -0.000275 | -0.000063 | -0.000307 | -0.003731 | -0.000342 |
| H2H EV10_B1_g2_vs_B_pace | 0.001296 | -0.000070 | 0.001276 | -0.004712 | -0.000474 |
| H2H EV10_B1_g2_vs_EV10_B0_g2 | 0.002814 | 0.000021 | 0.002812 | -0.002443 | -0.000376 |
| H2H EV11_challenger_vs_EV10_B0_g2 | 0.003649 | 0.000066 | 0.003588 | -0.002134 | -0.000379 |
| H2H EV11_challenger_vs_EV10_B1_g2 | 0.000835 | 0.000045 | 0.000776 | -0.005719 | -0.000512 |
| V1_no_clock_challenger_nc_vs_B_pace_nc | 0.000843 | -0.000015 | 0.000839 | -0.006455 | -0.000410 |
| challenger_vs_B_pace | 0.002131 | -0.000026 | 0.002093 | -0.003916 | -0.000422 |
| challenger_vs_U20_V1 | 0.001857 | -0.000089 | 0.001786 | -0.004139 | -0.000542 |
| grammar_only_vs_B_pace | 0.001959 | -0.000016 | 0.001925 | -0.003663 | -0.000395 |
| pace_only_vs_B_pace | 0.000486 | -0.000006 | 0.000475 | -0.001310 | -0.000118 |

- Rare classes disclosed (SUBBRANCH_05): `{"2": {"dAUC": -0.030728, "n": 60}, "3": {"dAUC": 0.037409, "n": 19}}`.
- Calibration slope (challenger) class 0 / 1 = 0.4972 / 0.4935; LOSO min retention = 0.147.

## 6. EV12 (KNOWLEDGE_ONLY, 0 voting slots)

| Outer fold | Status | Selected k | median ARI k=2 / 4 / 8 | Subsample points | Outer unknown rate |
|---|---|---|---|---:|---:|
| 2020 | NO_STABLE_FAMILY_FALLBACK_CONTINUOUS | None | 0.056 / 0.118 / 0.095 | 1486 | 0.1630 |
| 2021 | NO_STABLE_FAMILY_FALLBACK_CONTINUOUS | None | 0.022 / 0.099 / 0.145 | 1898 | 0.0593 |
| 2022 | NO_STABLE_FAMILY_FALLBACK_CONTINUOUS | None | 0.050 / 0.109 / 0.126 | 2404 | 0.0675 |
| 2023 | NO_STABLE_FAMILY_FALLBACK_CONTINUOUS | None | 0.085 / 0.126 / 0.086 | 2933 | 0.0510 |

- Cross-fold ARI / NMI on common 2023 points: `{"2020_vs_2021": [0.21, 0.2584], "2020_vs_2023": [0.1608, 0.1285], "2021_vs_2022": [0.1778, 0.2003], "2022_vs_2023": [0.1628, 0.1775]}`.
- Family cards = 24, reverse-census folds = 4, counterexample folds = 4. Promotion: `BLOCKED_KNOWLEDGE_ONLY (prototypes / explanations may never become filters)`.

## 7. SEC10_3 and family (m_U = 6)

- SEC10_3: `DEFERRED_BUDGET`, p = 1.000. Reason: D1.2 §8.3 pruning rule triggered after EV10+EV11+EV12: elapsed 216.88 / 380.0 min (57.1%), remaining 163.12 min < estimated 170.5 min for full SEC10_3 (P0+P1 N=2000 + P2 B=20000 + RedTeam reserve). Cleanly deferred with p = 1.0 and m_U = 6 intact.
- Family m_U = 6; Holm / Bonferroni (1 − 0.05/6) partial table: `{"alpha": 0.05, "m": 6, "slots": {"EV10": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.01, "p": 1.0, "rank": 2}, "EV11": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.008333333333333333, "p": 0.6890155492225388, "rank": 1}, "EV13": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.0125, "p": 1.0, "rank": 3}, "EV14": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.016666666666666666, "p": 1.0, "rank": 4}, "EV16": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.025, "p": 1.0, "rank": 5}, "SEC10_3": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.05, "p": 1.0, "rank": 6}}}`.

## 8. Ledger, protected files, budget

- trial_id 413: `EV10_PRE_REGISTERED` status `PRE_REGISTERED` (line 322).
- trial_id 414: `EV10_FINAL_RESULT` status `EV10_P1_CALIBRATION_FAIL_NO_UNBLIND` (line 323).
- trial_id 415: `EV11_PRE_REGISTERED` status `PRE_REGISTERED` (line 324).
- trial_id 416: `EV11_FINAL_RESULT` status `EV11_FAIL_PENDING_REVIEW` (line 325).
- trial_id 417: `EV12_PRE_REGISTERED` status `PRE_REGISTERED` (line 326).
- trial_id 418: `EV12_FINAL_RESULT` status `EV12_KNOWLEDGE_ONLY_COMPLETE_PENDING_REVIEW` (line 327).
- trial_id 419: `SEC10_3_PRE_REGISTERED` status `PRE_REGISTERED` (line 328).
- trial_id 420: `SEC10_3_FINAL_RESULT` status `DEFERRED_BUDGET` (line 329).
- Budget: wall 217.43 / 380.0 min, CPU 12.558 / 38.0 core-h, peak RSS 1002.7 MiB, within caps = `True`.
- Historical footnote: `DCE.p INC-E01-S2-01` (new post-2023 exposure = 0).

