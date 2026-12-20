# LC5-EVO-D1.2.1 · `W23-G0` Four-Family Natural Evolution Blind Census Report

All numbers below are rendered deterministically by `src/render_report.py` from `SCOPE.json` and `evidence/{summary,audit,checks}.json`.

## 1. Split Verdicts & Governance Boundaries

- **Engineering verdict**: `PASS_ENGINEERING_PENDING_INDEPENDENT_REVIEW` (`offline_checks_passed=True`, `tamper_tests_passed=19/19`).
- **Scientific verdict**: `NOT_MEASURED_BLIND_CENSUS_ONLY` (`real_labels=NOT_MEASURED`, `real_power=NOT_MEASURED`, `real_auc=NOT_MEASURED`, `real_pnl=NOT_MEASURED`).
- **Next authority**: `NEXT_NONE`.
- **Git anchor**: branch `codex/stop-r2p1-closure-archive`, historical CP-5 baseline `8d65cf6abfd56ed9935862685aeca8825870b1b9`, actual parent `8486a39f266e97a51c4f082a3b2fa168c64694a3`.
- **CP-5 sign-off split disclosure**: signed review reference `handoff/lifecycle_to_batch5_20261216/CP5_GEMINI_REVISION_REVIEW.md#§D` (SHA-256 `3b6f24dff6ffb275d5ec2222e94fd620f849977af2e4c97f6ebf52eeddd781ca`); parent commit `work/LC5_EVO_CHECKPOINT_GATE.md` still shows `PENDING_CLOUD_GEMINI_FINAL_SIGNOFF` (listed separately).
- **Frozen ledger & core_v1**: `runs/evolution_ledger.jsonl` unchanged (`345` lines, SHA-256 `00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91`, `0` science tickets); `e08_backtest/core_v1/FROZEN.sha256` static check `11/11` OK.
- **Historical footnote**: `DCE.p` retains `INC-E01-S2-01` (`CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`, new post-2023 exposure = `0`).

## 2. Independent Per-Pool Capacity Verdict (`N_fold >= 500` on Every Required Outer Fold)

| Pool | Family | `N_opp` (2016-2023) | `N_A` | `N_H32` | Min Required `N_fold` | Binding Fold | Min Non-Overlap `t..t+32` | Capacity Verdict |
|---|---|---:|---:|---:|---:|---|---:|---|
| `s_bend_observe` | `s_bend` | 3919 | 3904 | 3890 | 468 | `outer_2020_val` | 261 | `HOLD_CAPACITY` |
| `s_bend_confirm` | `s_bend` | 1948 | 1943 | 1938 | 251 | `outer_2020_val` | 187 | `HOLD_CAPACITY` |
| `arc_observe` | `arc` | 4939 | 4919 | 4903 | 606 | `outer_2020_val` | 273 | `P0_REVIEW_ONLY` |
| `sprint_observe` | `sprint_breath` | 5391 | 5391 | 5371 | 689 | `outer_2020_val` | 261 | `P0_REVIEW_ONLY` |
| `rail_switch_observe` | `rail_switch` | 4138 | 4128 | 4109 | 472 | `outer_2020_val` | 259 | `HOLD_CAPACITY` |

## 3. Expanding Outer Fold Coverage (`N_fold`, Non-Overlap `t..t+32`, and Sync 30d Blocks)

| Pool | `2020_tr` | `2021_tr` | `2022_tr` | `2023_tr` | `2020_val` | `2021_val` | `2022_val` | `2023_val` | Val `H36` (20..23) | Val Cross-Yr H32 Censored (20..23) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `s_bend_observe` | 1710 | 2185 | 2758 | 3325 | 468 | 563 | 558 | 549 | `465/560/556/547` | `10/9/14/0` |
| `s_bend_confirm` | 867 | 1124 | 1401 | 1664 | 251 | 273 | 256 | 270 | `251/271/254/268` | `6/7/2/0` |
| `arc_observe` | 2064 | 2685 | 3449 | 4176 | 606 | 753 | 713 | 715 | `604/752/711/715` | `11/15/10/0` |
| `sprint_observe` | 1916 | 2617 | 3549 | 4444 | 689 | 920 | 883 | 910 | `687/918/881/907` | `11/12/16/0` |
| `rail_switch_observe` | 1810 | 2289 | 2904 | 3504 | 472 | 603 | 590 | 592 | `470/602/590/589` | `12/9/13/0` |

- **2023 year-end cutoff censoring (`N_A -> N_H32` `REJ_H32_END_OF_2023_CUTOFF`)**: `s_bend_observe=12`, `s_bend_confirm=4`, `arc_observe=13`, `sprint_observe=16`, `rail_switch_observe=16`.

## 4. Pure-OHLC Data Continuity, Exact Integer Scaling & E01/01c Parity

- **D10 60m totals (`< 1704067200`)**: `331` contract segments, `268460` segment bars, `107685` active main bars (`215370` directional endpoints), `107092` ATR60-valid bars (`593` warmup-insufficient), max `close_ts = 1703862000`.
- **Exact integer price scaling**: `price_scale = 10000`, `nonzero_rounding_residuals = 0`, `volume_or_oi_columns_read = 0`.
- **Gap & closure accounting**: contract roll resets = `321`, active E01 data-gap breaks = `0` (clock/OHLC breaks = `0`, missing trading-day gaps = `0`), normal session/weekend/holiday closures preserved without reset = `26422`.
- **`CZCE.OI` E01/01c parity**: first segment `CZCE.OI605|2016-01-04|2016-03-10` bars = `375` (active = `305`, eligible ATR60 = `245`, exact match = `True`); all `25` `CZCE.OI` segments active bars = `12375` (exact match = `True`).

## 5. Four-Family Phase Conservation & Two-Row Append Diagnostics

- **`s_bend`**: observe `3919` == confirm `1948` + cancel_rail_break `1934` + unresolved_segment_end `37` + unresolved_gap_break `0`.
- **`arc`**: observe `4939` == confirm `1063` + cancel_accel_neg `3846` + unresolved_segment_end `30` + unresolved_gap_break `0`.
- **`sprint_breath`**: observe `5391` == rail_held `4995` (both_rails_held `3246`) + rail_broken `374` + unresolved_segment_end `22` + unresolved_gap_break `0`; 2016 no-prior-year endpoints = `19986`.
- **`rail_switch`**: observe `4138` == recover `1461` + outer_break `2478` + conflict `88` + unresolved_segment_end `111` + unresolved_gap_break `0`; separate non-entry diagnostic `same_bar_double_cross = 1717`.

## 6. Sprint `r10` 90th-Percentile Prior-Year Thresholds (`UNKNOWN_NO_PRIOR_YEAR` in 2016)

| Year | Status | Prior Years | `n_prior` | `k = ceil(0.9n)` | `theta_r10` (exact) | `theta_v10` |
|---|---|---|---:|---:|---|---:|
| 2016 | `UNKNOWN_NO_PRIOR_YEAR` | `[]` | 0 | `null` | `null` | `null` |
| 2017 | `ESTIMATED_FROM_PRIOR_YEARS` | `2016..2016` | 19998 | 17999 | `639/2467` | 0.183154 |
| 2018 | `ESTIMATED_FROM_PRIOR_YEARS` | `2016..2017` | 40752 | 36677 | `448/1723` | 0.183856 |
| 2019 | `ESTIMATED_FROM_PRIOR_YEARS` | `2016..2018` | 65134 | 58621 | `8/31` | 0.182479 |
| 2020 | `ESTIMATED_FROM_PRIOR_YEARS` | `2016..2019` | 92854 | 83569 | `399/1546` | 0.182494 |
| 2021 | `ESTIMATED_FROM_PRIOR_YEARS` | `2016..2020` | 119482 | 107534 | `6/23` | 0.184463 |
| 2022 | `ESTIMATED_FROM_PRIOR_YEARS` | `2016..2021` | 151016 | 135915 | `39/146` | 0.188885 |
| 2023 | `ESTIMATED_FROM_PRIOR_YEARS` | `2016..2022` | 182580 | 164322 | `1079/3981` | 0.191652 |

## 7. Synthetic Base-Rate Margins (`0.2 / 0.5 / 0.8`) & G1 `SE_max` Planning Curve

- `m_preregistered = PENDING`; W-family lower bound `m = 15` (`delta = 0.010`, `alpha = 0.05`, `power = 0.80`).

| Pool (Binding Fold) | `n = min N_fold` | Feasible Base-Rate Interval (`>=100/class`) | Min Margin @ `0.2/0.8` | Min Margin @ `0.5` | Non-Overlap `t..t+32` @ Binding |
|---|---:|---|---:|---:|---:|
| `s_bend_observe` (`outer_2020_val`) | 468 | `[0.2137, 0.7863]` | -6.4 | 134.0 | 261 |
| `s_bend_confirm` (`outer_2020_val`) | 251 | `[0.3984, 0.6016]` | -49.8 | 25.5 | 190 |
| `arc_observe` (`outer_2020_val`) | 606 | `[0.1650, 0.8350]` | 21.2 | 203.0 | 273 |
| `sprint_observe` (`outer_2020_val`) | 689 | `[0.1451, 0.8549]` | 37.8 | 244.5 | 261 |
| `rail_switch_observe` (`outer_2020_val`) | 472 | `[0.2119, 0.7881]` | -5.6 | 136.0 | 259 |

| `m` Slots | W Lower Bound | `z(1 - 0.05/m)` | `z(0.80)` | `SE_max` (`0.010 / (z_a + z_p)`) |
|---:|---|---:|---:|---:|
| 1 | `False` | 1.644854 | 0.841621 | 0.004022 |
| 4 | `False` | 2.241403 | 0.841621 | 0.003244 |
| 15 | `True` | 2.713052 | 0.841621 | 0.002813 |
| 16 | `False` | 2.734369 | 0.841621 | 0.002796 |
| 20 | `False` | 2.807034 | 0.841621 | 0.002741 |
| 24 | `False` | 2.865260 | 0.841621 | 0.002698 |
| 30 | `False` | 2.935199 | 0.841621 | 0.002648 |

## 8. Overlap, Audit Guard, Private Commitments & Resource Budget

- **16-bucket observe bitmask total**: `215370` active endpoints; same-bar both-sides triggers across all 5 pools = `0`.
- **SandboxAuditGuard**: expected sentinel denials passed = `10/10`, unexpected denials = `0`, isolated clock-only stage market-data opens = `0`.
- **Private semantic commitments** (`.jsonl.gz` canonical UTF-8 SHA-256): `events.jsonl.gz` (`30794` rows, `27d7e68c3971a9a0...`), `clock_index.jsonl.gz` (`268460` rows, `e0bb0608ae3536f8...`), `fold_mapping.jsonl.gz` (`297941` rows, `07fa36aa7d466caf...`).
- **Resource budget**: builder wall = `0.9548 / 48.0 min`, CPU = `0.015357 / 1.60 core-h`, peak RSS = `513.47 MiB`, GPU = `0`, `within_builder_budget = True`.
- **Protocol boundary notes**: Per contract, s_bend requires g(t)>0, h(t)>0, d10(t-1)>0, d10(t)<=0 and rail_switch requires g(t-1)>0, g(t)<=0, h(t)>0 evaluated at bar t (without an extra uncontracted h(t-1)>0 precondition; 232 s_bend and 102 rail_switch events occur on h(t-1)<=0 -> h(t)>0 transitions). SHFE.sn1701 contains 2 early non-active pre_main missing trading-day intervals (bar < min_dom_idx) with 0 active-window data gaps and 0 impact on active events or indicators.
