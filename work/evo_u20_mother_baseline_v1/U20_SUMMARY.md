# `LC5-EVO-D1.2 / CP-3 / Container 3A (U20)` Construction Summary (`U20_SUMMARY.md`)

```text
Work Order           = CP-3 / Container 3A / U20
Exclusive Directory  = work/evo_u20_mother_baseline_v1/
Role / Voting Slots  = MOTHER_BASELINE_ANCHOR (0 promotion slots; m_U = 6 pre-frozen)
P0 / P1 / P2         = P0_BLIND_PRECHECK_PASS / CALIBRATION_PASS (20/20 PASS, N=2000) / SCORED_ONCE_B20000
01c Reconciliation   = 100% exact (107685 active / 107092 eligible / 214184 endpoints / 3350 b32 / 3314 interior / 36 straddle / 3244 purged)
Mother Pool Parquet  = work/evo_u20_mother_baseline_v1/d_only_local/u20_mother_pool.parquet (SHA-256: 8ba0af05a5cbdba8ee61ec1a32ebfc634c5bf91e50efaac0e0a9c7b4f8ac4967)
Historical Footnote  = DCE.p INC-E01-S2-01 (new_post_2023_exposure = 0)
Highest Verdict      = U20_MOTHER_ANCHOR_COMPLETE_PENDING_REVIEW / NEXT_NONE
```

## Key Verified Metrics (100% Script-Generated from `evidence/*.json`)

- **Isolation & Causality**: `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, `post_2023_rows_materialized = 0`, prefix tamper err `= 0.0`, mirror err `= 1.110e-16`.
- **`P0` Precheck**: `SUBBRANCH_05` train `AMBIGUOUS_SAME_BAR = 8` -> `HOLD_RARE_SINGLE_CLASS`; `V1` residual ICC `block_32 = 0.1385`, `sync_30d = 0.0119`; `v3A` valid weight `= 1.0000`.
- **`P1` Control-N3_v3 (`N = 2000`)**: `CALIBRATION_PASS` (`20/20` PASS, `0` HOLD, `0` FAIL; `v3A` `|mean ΔAUC| = 0.000139 <= 0.003`, `|median ΔAUC| = 0.000000 <= 0.003`).
- **`P2` Outer Anchor (`2020..2023`, `B = 20000`, `G1`)**: `V0 AUC = 0.501588`, `V1 AUC = 0.506610`, `U1 AUC = 0.506350`, `ΔAUC(U1-V1) = -0.000260` (Bonf `m=6` LB `= -0.002099`, max 1s `p = 0.64627`).
- **`P2` Outer Anchor (`2020..2023`, `B = 20000`, `G2` 4-State)**: `V0 Macro = 0.503859`, `V1 Macro = 0.506575`, `U1 Macro = 0.506172`, `ΔMacro(U1-V1) = -0.000402` (Bonf LB `= -0.001885`), `Brier_skill(U1-V1) = -0.000072` (Bonf LB `= -0.000225`).
- **Protected Files, Ledger & Budget**: `31/31` protected files unchanged; ledger pre-CP-3 prefix `3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a` intact (`321` total lines); wall `132.2833 / 380.0 min`, CPU `5.803082 / 38.0 core-h`, peak RSS `840.23 MiB`.
