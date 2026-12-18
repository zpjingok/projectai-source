# Container 4D / Package 06 (`EV21` Fixed-Entry Adaptive Exit vs Hold · `G4` · `m_action = 12`) — Final Report

- **Protocol ID:** `LC5-EVO-D1.2-CP4-4D-PKG06-EV21-EXIT-V1`
- **Work Order:** `LC5-EVO-D1.2 / D-88 CP-4 / Container 4D / Package 06 / EV21 (Fixed-Entry Adaptive Exit vs Hold · G4 · m_action = 12)`
- **Inherited Ceiling (`4C X20`):** `DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN` (`route_d_production_promotion_claimed = False`)
- **Action Family Size:** `m_action = 12` (`alpha / m_action = 0.004167`; NEVER shrunk below `12`)
- **Dual `P1` Calibration Verdict:** `CALIBRATION_FAIL` (Suite 1 Sequential False-Exit = `CALIBRATION_PASS`; Suite 2 `Control-N3_v3` `G4` = `CALIBRATION_FAIL`)
- **Outer `2020..2023` Unblinded:** `False` (`p2_unblinding_authorized = False`)
- **EV21 Final Status:** `EV21_P1_CALIBRATION_FAIL_NO_UNBLIND` (`ev21_slot_p_value = 1.0000`)
- **SEC10_6_3_4 Status:** `DEFERRED_PREREQ_AND_P1_STOP_D1_2_SEC8_3_L632` (preserved at `p = 1.0` inside `m_action = 12`)
- **Upstream Bindings:** `x20_frozen_episodes = 0c8cc0ca4b0e` | `fill_bridge_g0 = 46b51ca49d0d` | `ev30_capability = 31c7788cf6bf`
- **Next Authority:** `NEXT_NONE (pending local RedTeam & Cloud Gemini CP-4 review)`

---

## 1. Executive Verdict & Hard-Gate Diagnosis

Dual P1 hard gate stopped before outer 2020..2023 unblinding (outer_2020_2023_unblinded=False). Suite 1 (Sequential False-Exit Gate, N=2000) verdict=CALIBRATION_PASS (hits: N0=91, N1=66, N2_slow_start=0, P1_exhaustion=1776). Suite 2 (Full-Pipeline Control-N3_v3 G4 at delta=0.02 R_ref, m_action=12) verdict=CALIBRATION_FAIL: at train empirical paired dispersion sigma=0.6765 R_ref and DEFF_sync30d=1.0000 on N_outer=582 episodes, projected MDE(80%, alpha/12) is 0.0976 R_ref (4.9x target delta=0.02); observed Suite 2 power is P1_delta=33/2000 and P1_2delta=154/2000 (< 1,636 threshold), while informational MDE_sanity (target=0.1317 R_ref) cleared 1821/2000, proving the harness is valid and the stop is genuine finite-sample underpower at delta=0.02 R_ref.

- **Mother Pool & EV03 Parity:** `1088` frozen X20 episodes (`494` train all / `491` train purged; `594` outer all / `582` outer purged: `2020=130, 2021=156, 2022=132, 2023=164`); **`1088/1088` exact EV03 E1 exit-reason matches** (`max_exit_px_diff = 0.000000`, `max_net_pnl_cny_diff = 0.000000`), `26` immediate passive stop-out (`T09`) train episodes retained with `0` actionable bars, and `0.0` max mirror-symmetry discrepancy across `50` EV10 checks.
- **Isolation, Cutoff & Ledger Integrity:** `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, `max_close_ts_shanghai = 1703675700 < 1704067200`, `trace_total_events = 2465 == stage_audit_sum = 2465` (`delta = 0`), `builder_unauthorized_edits = 0` (`core_v1 = 11/11`, external concurrent `AGENTS.md` Rule 9 edit documented in `INCIDENT.md` with `0` builder opens), `DCE.p INC-E01-S2-01` retained (`ev21_new_post_2023_exposure = 0`).

---

## 2. Pre-Frozen Action Family Manifest (`m_action = 12`)

| Slot ID | Card | Gate | Status | p-value | Holm Threshold | Holm Reject |
| :--- | :--- | :---: | :--- | ---: | ---: | :---: |
| `ACT_01_EV20` | `EV20` | `G4` | `STOPPED_BY_EV16_RISK_GATE` | 1.000000 | 0.004167 | `False` |
| `ACT_02_EV21` | `EV21` | `G4` | `STOPPED_AT_P1_CALIBRATION_FAIL_NO_UNBLIND` | 1.000000 | 0.004545 | `False` |
| `ACT_03_EV32` | `EV32` | `G4` | `STOPPED_BY_EV16_RISK_GATE` | 1.000000 | 0.006250 | `False` |
| `ACT_04_EV22` | `EV22` | `G4` | `STOPPED_BY_EV16_RISK_GATE` | 1.000000 | 0.005000 | `False` |
| `ACT_05_EV31` | `EV31` | `G4` | `RESERVED_PHASE2` | 1.000000 | 0.005556 | `False` |
| `ACT_06_EV33` | `EV33` | `G4` | `RESERVED_PHASE2` | 1.000000 | 0.007143 | `False` |
| `ACT_07_EV35` | `EV35` | `G4` | `RESERVED_PHASE2` | 1.000000 | 0.008333 | `False` |
| `ACT_08_EV36` | `EV36` | `G4_G6` | `RESERVED_PHASE2` | 1.000000 | 0.010000 | `False` |
| `ACT_09_SEC10_6_1` | `SEC10_6_1` | `G4` | `BLOCKED_OR_DEFERRED_PREREQ` | 1.000000 | 0.012500 | `False` |
| `ACT_10_SEC10_6_2` | `SEC10_6_2` | `G4` | `BLOCKED_OR_DEFERRED_PREREQ` | 1.000000 | 0.016667 | `False` |
| `ACT_11_SEC10_6_3` | `SEC10_6_3` | `G4` | `BLOCKED_OR_DEFERRED_PREREQ` | 1.000000 | 0.025000 | `False` |
| `ACT_12_SEC10_6_4` | `SEC10_6_4` | `G4` | `BLOCKED_OR_DEFERRED_PREREQ` | 1.000000 | 0.050000 | `False` |

---

## 3. Dual `P1` Calibration (`N = 2,000`, `seed_root = 20261216`)

### 3.1 Suite 1 — Sequential False-Exit Gate (`D1.2 §6 L393`, `first_alarm_null` Table)

| Environment | Kind | Hit / 2,000 | Rate | Wilson 95% CI | Fallback-to-E1 | Mean Test Gain | Mean Top-5% Ret | Verdict |
| :--- | :---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |
| `EV21_SEQ_N0_zero_drift` | `SEQ_NULL` | 91 | 0.0455 | [0.0372, 0.0555] | 1581 | -0.0051 | 1.0000 | **PASS** |
| `EV21_SEQ_N1_clustered_vol` | `SEQ_NULL` | 66 | 0.0330 | [0.0260, 0.0418] | 1611 | -0.0052 | 1.0000 | **PASS** |
| `EV21_SEQ_N2_slow_start_pos` | `SEQ_NULL` | 0 | 0.0000 | [0.0000, 0.0019] | 1999 | +0.0000 | 1.0000 | **PASS** |
| `EV21_SEQ_P1_exhaustion_pos` | `SEQ_POWER` | 1776 | 0.8880 | [0.8734, 0.9011] | 202 | +0.3502 | 0.9691 | **PASS** |

### 3.2 Suite 2 — Full-Pipeline `Control-N3_v3` `G4` Calibration (`delta = 0.02 R_ref`, `m_action = 12`)

- **Blind Power Projection (Strictly Train `<= 2019` Residual Dispersion + Blind Outer `N = 582` Geometry):** `sigma_delta = 0.6765 R_ref`, Analytic Cluster SE (train `sync30d`) = `0.0416`, `DEFF_sync30d = 1.0000`, projected outer `se_sync30d = 0.0280`, **`MDE(80%, alpha/12) = 0.0976 R_ref`** (`4.9x` target `delta = 0.02`), single-slot `MDE(80%, alpha=0.05) = 0.0697 R_ref`.

| Environment | Kind | Binding | Target Delta | Gamma | Reject (m=12) | Wilson 95% CI | Reject (alpha=0.05) | Mean Delta | Analytic Cluster SE (cons) | Verdict |
| :--- | :---: | :---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |
| `EV21_G4_N0` | `NULL` | `True` | +0.0000 | +0.0000 | 7 / 2000 | [0.0017, 0.0072] | 94 / 2000 | -0.0008 | 0.0293 | **PASS** |
| `EV21_G4_N1` | `NULL` | `True` | +0.0000 | +0.0000 | 7 / 2000 | [0.0017, 0.0072] | 118 / 2000 | +0.0001 | 0.0293 | **PASS** |
| `EV21_G4_N2` | `NULL` | `True` | +0.0000 | +0.0000 | 4 / 2000 | [0.0008, 0.0051] | 98 / 2000 | -0.0003 | 0.0314 | **PASS** |
| `EV21_G4_N2_step` | `NULL` | `True` | +0.0000 | +0.0000 | 12 / 2000 | [0.0034, 0.0105] | 95 / 2000 | -0.0006 | 0.0339 | **PASS** |
| `EV21_G4_N3_v3A` | `NULL` | `True` | +0.0000 | +0.0000 | 9 / 2000 | [0.0024, 0.0085] | 114 / 2000 | +0.0003 | 0.0420 | **PASS** |
| `EV21_G4_N3_v3B` | `NULL` | `True` | +0.0000 | +0.0000 | 10 / 2000 | [0.0027, 0.0092] | 128 / 2000 | +0.0018 | 0.0422 | **PASS** |
| `EV21_G4_N4_drift` | `NULL` | `True` | +0.0000 | +0.0000 | 9 / 2000 | [0.0024, 0.0085] | 100 / 2000 | +0.0000 | 0.0314 | **PASS** |
| `EV21_G4_P2_neg` | `NEG_CTRL` | `True` | -0.0200 | -0.0200 | 2 / 2000 | [0.0003, 0.0036] | 25 / 2000 | -0.0203 | 0.0313 | **PASS** |
| `EV21_G4_P1_delta` | `POWER` | `True` | +0.0200 | +0.0150 | 33 / 2000 | [0.0118, 0.0231] | 252 / 2000 | +0.0156 | 0.0313 | **FAIL** |
| `EV21_G4_P1_2delta` | `POWER` | `True` | +0.0400 | +0.0381 | 154 / 2000 | [0.0661, 0.0895] | 653 / 2000 | +0.0380 | 0.0313 | **FAIL** |
| `EV21_G4_P1_mde_sanity` | `POWER_SANITY` | `False` | +0.1317 | +0.1317 | 1821 / 2000 | [0.8972, 0.9222] | 1977 / 2000 | +0.1321 | 0.0313 | **PASS** |

---

## 4. Mandatory 6 Dedicated `EV21` Tables + `§10.7` Efficiency Table (`Train <= 2019` Blind Diagnostics; Outer `2020..2023` = `LOCKED_BY_P1_STOP`)

### 4.1 `hold_pairs` Summary (Train `<= 2019`, `n_purged = 491`, `n_actionable_rows = 3419`)
- Overall mean `Y_hold(t)` (`1t` primary) = `-0.0142 R_ref` (`std = 0.7179`), (`2t` stress) = `-0.0142 R_ref`; episode weight sum check = `467.00` (actionable episodes).

### 4.2 `kappa_selection` (`C_ev21` `1t` Primary Inner-OOF `2018..2019`, `best_lambda = 1000.0`, `MSE = 0.3604`)

| Kappa (R_ref) | Triggered / 246 | Trigger Rate | Mean Cand R (1t) | Mean E1 R (1t) | Gain vs E1 | Top-5% Retention | Meets >= 90% |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 0.00 | 239 | 0.9715 | -0.0219 | +0.0257 | -0.0476 | 0.0890 | `False` |
| 0.05 | 238 | 0.9675 | -0.0197 | +0.0257 | -0.0454 | 0.0890 | `False` |
| 0.10 | 212 | 0.8618 | -0.0276 | +0.0257 | -0.0533 | 0.0910 | `False` |
| 0.20 | 12 | 0.0488 | +0.0288 | +0.0257 | +0.0031 | 1.0000 | `True` |
| 0.30 | 0 | 0.0000 | +0.0257 | +0.0257 | +0.0000 | 1.0000 | `True` |

### 4.3 `live_prefix_replay` — 7-Comparator Paired Comparison (`Train Inner-OOF 2018..2019`, `1t` Primary)

- **Uncertainty Column Convention (`ADV-RT-EV16-03`):** Table reports BOTH **Bootstrap SE** (`B = 2,000` 3-scheme conservative max across episode / `sym30d` / `sync30d`) AND **Analytic Cluster SE** (finite-cluster `G/(G-1)` conservative max) in separate explicit columns.
- **Natural `E1` > `H32` Diff Audit (Train Purged):** `5` episodes exited naturally after bar `32`; mean `(E1_natural - E1_H32)` = `+0.0009 R_ref` (`max_abs = 0.7280`).

| Comparator (`C_ev21 - B`) | Mean Delta (1t) | Bootstrap SE (cons) | Analytic Cluster SE (cons) | Sim LB (alpha/12) | 1-Sided p (cons) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `E1` | +0.0031 | 0.0062 | 0.0064 | -0.0164 | 0.2939 |
| `B_age_end` | +0.0027 | 0.0064 | 0.0064 | -0.0175 | 0.3263 |
| `B_no_ev10` | +0.0029 | 0.0064 | 0.0064 | -0.0183 | 0.3078 |
| `R_age_hash` | +0.0032 | 0.0087 | 0.0088 | -0.0203 | 0.3628 |
| `A32_be_prot` | +0.0025 | 0.0263 | 0.0263 | -0.0636 | 0.4748 |
| `A34_fixed8` | +0.0027 | 0.0238 | 0.0241 | -0.0625 | 0.4623 |
| `S_best_simple_inner` | +0.0025 | 0.0265 | 0.0263 | -0.0659 | 0.4728 |

### 4.4 `winner_retention`, `exit_reason`, and `§10.7` Efficiency Table (`Train Inner-OOF 2018..2019`)

- **E1 Top-5% Identity Pool:** `13` episodes (`combined E1 net R = 20.3445`); Retention: `E1 = 1.0000`, `C_ev21 = 1.0000`, `B_no_ev10 = 1.0000`, `B_age_end = 1.0000`, `R_age_hash = 0.9690`, `A32_be_prot = 0.7573`, `A34_fixed8 = 0.8674`.
- **`C_ev21` Exit Reasons (Train Inner-OOF):** `{"active_exit_next_open": 12, "h32_common_end_close": 4, "sl_breakeven_protective": 58, "sl_gap_overshoot": 15, "sl_initial": 96, "tp_2r_limit": 57, "tp_gap_open": 4}`.

| Arm | Win Rate (1t) | W/L Payoff | Sum Net R (1t) | Sum Net R (2t) | Ex-Top5% R | Top-5% Ret | Hold Eff (R/day) | Margin Eff (CNY/10k-day) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `E1` | 0.2683 | 3.0006 | +6.3216 | +2.5156 | -14.0229 | 1.0000 | 0.0148 | 15.79 |
| `C_ev21` | 0.2683 | 3.0427 | +7.0876 | +3.2816 | -13.2569 | 1.0000 | 0.0175 | 18.53 |
| `B_age_end` | 0.2683 | 3.0056 | +6.4276 | +2.6216 | -13.9169 | 1.0000 | 0.0151 | 16.06 |
| `B_no_ev10` | 0.2683 | 3.0026 | +6.3636 | +2.5576 | -13.9809 | 1.0000 | 0.0150 | 15.99 |
| `R_age_hash` | 0.2805 | 2.8270 | +6.3083 | +2.5023 | -13.4061 | 0.9690 | 0.0151 | 16.09 |
| `A32_be_prot` | 0.7033 | 0.4929 | +6.4761 | +2.6701 | -8.9304 | 0.7573 | 0.0283 | 28.65 |
| `A34_fixed8` | 0.3699 | 1.9056 | +6.4264 | +2.6204 | -11.2201 | 0.8674 | 0.0223 | 23.67 |

---

## 5. Append-Only Ledger (`429..432`) & Budget Summary (`L` Tier)

- **Global Ledger Appends:** `429:EV21_PRE_REGISTERED, 430:EV21_FINAL_RESULT, 431:SEC10_6_3_4_DEFERRED_PRE_REGISTERED, 432:SEC10_6_3_4_DEFERRED_FINAL_RESULT` (pre-4D `337` lines / `236,153` B byte-identical verified before & after).
- **Budget (`L` Tier):** Builder wall `17.7152 / 380.00 min` | Compute wall `0.6992 min` | CPU `0.011653 / 38.00 core-h` | Peak RSS `158.66 MiB < 4096 MiB` | `within_all_caps = True`.
