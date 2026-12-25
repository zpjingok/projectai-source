# LC5-EVO-D1.2.1 / CAL-REV1 — Synthetic Statistical Calibrator Remediation Report

## 1. Scope, Anchors & Governance

| Field | Value |
|---|---|
| Work Order | `LC5-EVO-D1.2.1 / CAL-REV1` |
| Card ID / Type | `CAL-REV1` (`S_SYNTHETIC_TOOL_REMEDIATION`) |
| Branch | `codex/stop-r2p1-closure-archive` |
| Historical Baseline Commit | `8d65cf6abfd56ed9935862685aeca8825870b1b9` |
| Actual Parent Commit | `59d6080ad8502ceb11b5fd4275b9fb189b57a737` |
| Parent Delta Disclosure | 32 governance/contract files; 0 scientific packages; 0 ledger writes; 0 core_v1 touches |
| D1_2_1_CLOSE.md SHA-256 | `1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775` |
| D1_2_1_ANTIGRAVITY.md SHA-256 | `7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7` |
| CP-5 Signoff Reference | `handoff/lifecycle_to_batch5_20261216/CP5_GEMINI_REVISION_REVIEW.md §D (NO_CANDIDATE / RESEARCH_ONLY, CP-5 @ 8d65cf6abfd56ed9935862685aeca8825870b1b9)` |
| Scientific Votes / Stop Point | `0` / `NEXT_NONE` |
| Runtime | Python `3.9.6` stdlib-only (`-I -B`), GPU `0` |

## 2. Main Synthetic Calibration Workflows (`calibration_v2.py`)

| Workflow | Search Draws | Selected Iter | Confirm N | Confirm Ratio | Formal N | Formal Ratio / Max Err | Formal Verdict | Replay OK |
|---|---:|---:|---:|---:|---:|---:|---|---|
| `MAIN_SCALAR_G1` (P1_delta) | 1024 | 2 | 256 | 1.001062 | 2000 | 1.002701 | `PASS` | `True` |
| `MAIN_NULL_N0` (Control-N3_v3 Null) | 0 | N/A | 0 | N/A | 2000 | k=103 (FP=0.0515) | `PASS` | `True` |
| `MAIN_SCALAR_ESCALATE` (Ladder) | 11264 | 9 | 4352 | 1.018303 | N/A | max_rung=1024 | `READY_FOR_FORMAL` | N/A |
| `MAIN_JOINT_G2` (2-Param Coherent) | 9472 | cyc=2 | 256 | max_err=0.006716 | 2000 | max_err=0.006686 | `PASS` | `True` |

## 3. Mandatory Counterexample Suite (`CE-01` .. `CE-09`, §7.5)

Total Counterexample Groups: **9** | Passed: **9** | Failed: **0**

| ID | Scenario | Key Observed Output | Pass |
|---|---|---|---|
| `CE-01` | Exact N=2,000 Wilson 95% 8 boundary counts + missing/extra rounds INVALID | 10/10 cases (8 Wilson boundaries + 2 INVALID) | `True` |
| `CE-02` | Cross-stage seed collision and historical formal seed reuse blocked | cross_blocked=True, hist_blocked=True, disjoint=True | `True` |
| `CE-03` | Persistent formal lock blocks same-process and post-restart reruns; read-only replay passes | same_proc=True, restart=True, replay_ok=True (0 draws) | `True` |
| `CE-04` | Retains best earlier iteration when final iteration is worse + earliest tie-break | selected_iter=1 (err=0.0180) vs final_iter=6 (err=0.0450); tie_earliest=True | `True` |
| `CE-05` | Upper-bound 0.92 unreachable HOLD + 4096 precision exhaustion HOLD + budget exhaustion HOLD | unreach=HOLD (0.9202), hi_var=HOLD, budget=HOLD | `True` |
| `CE-06` | Formal drift HOLD for low (0.013664/0.015) and high (1.035); drift NEVER masks null 174/2000 FAIL | low(0.9109)=INJECTION_DRIFT_HOLD, high(1.0350)=INJECTION_DRIFT_HOLD, null174+drift=FAIL (flagged=True) | `True` |
| `CE-07` | Fixed 2.5:1 ratio bivariate and separate marginal-only pair -> HOLD_JOINT_UNVERIFIED | fixed_2.5:1=HOLD_JOINT_UNVERIFIED, marginal_pair=HOLD_JOINT_UNVERIFIED | `True` |
| `CE-08` | Invertible coherent 2-parameter bivariate fixture attains simultaneous joint PASS | cal=READY_FOR_FORMAL, formal=PASS (max_err=0.00574) | `True` |
| `CE-09` | Exact injection r=1.000 with low power 1,552/2,000 -> strict FAIL | k=1552/2000, r=1.0000, drift_ok=True -> FAIL | `True` |

## 4. Exact `N = 2,000` Wilson 95% Boundary Verification (`z = 1.95996398454`)

| Case | k / N | Wilson Lower | Wilson Upper | Expected | Actual |
|---|---:|---:|---:|---|---|
| `null_126` | 126 / 2000 | 0.053167 | 0.074509 | `PASS` | `PASS` |
| `null_127` | 127 / 2000 | 0.053627 | 0.075047 | `HOLD` | `HOLD` |
| `null_173` | 173 / 2000 | 0.074959 | 0.099626 | `HOLD` | `HOLD` |
| `null_174` | 174 / 2000 | 0.075426 | 0.100157 | `FAIL` | `FAIL` |
| `power_1564` | 1564 / 2000 | 0.763373 | 0.799545 | `FAIL` | `FAIL` |
| `power_1565` | 1565 / 2000 | 0.763887 | 0.800029 | `HOLD` | `HOLD` |
| `power_1635` | 1635 / 2000 | 0.799969 | 0.833814 | `HOLD` | `HOLD` |
| `power_1636` | 1636 / 2000 | 0.800486 | 0.834295 | `PASS` | `PASS` |
| `missing_rounds_1999` | 1700 / 1999 | N/A | N/A | `INVALID` | `INVALID` |
| `extra_rounds_2001` | 100 / 2001 | N/A | N/A | `INVALID` | `INVALID` |

## 5. Static Text-Only Historical Engine Audit (Zero Imports / Zero Execution)

| Historical File | SHA-256 (12) | Defect Findings Confirmed (Static Text Only) |
|---|---|---|
| `work/evo_pkg03_ev10_11_12_v1/src/pkg03_p1_engine.py` | `916730cbf4f8` | low_fixed_rounds_16_no_precision_ladder; same_design_seed_reused_across_bisection_iters; missing_independent_confirm_gate; last_iteration_overwrites_best_point; single_scalar_min_ratio_proxy_for_bivariate_targets; no_persistent_prior_formal_anti_rerun_lock |
| `work/evo_pkg04_ev16_shock_v1/src/ev16_p1_engine.py` | `285f5e31c76d` | biased_target_center_1.03; fixed_rounds_64_no_precision_ladder; naive_additive_seed_offset_no_domain_hash; fixed_128_confirm_logged_only_no_hard_hold_gate; last_iteration_overwrites_best_point; single_scalar_min_ratio_proxy_for_bivariate_targets; no_persistent_prior_formal_anti_rerun_lock |
| `work/evo_pkg05_ev14_ev13_v1/src/ev14_p1_engine.py` | `033d13450307` | biased_target_center_1.03; fixed_rounds_64_no_precision_ladder; naive_additive_seed_offset_no_domain_hash; fixed_128_confirm_logged_only_no_hard_hold_gate; last_iteration_overwrites_best_point; single_scalar_min_ratio_proxy_for_bivariate_targets; no_persistent_prior_formal_anti_rerun_lock |

## 6. Isolation, Access Audit, Protected Reconcile & Budget

- **Access Totals (Mutually Exclusive Conservation)**: `total = 124`, `allowed = 116`, `denied_expected_sentinel = 8`, `denied_unexpected = 0`.
- **Sentinel Probes**: `8 / 8` blocked with exact expected policy code.
- **Protected Locks Reconcile**: `core_v1/FROZEN.sha256 = 11/11 OK` (static hash only); `runs/evolution_ledger.jsonl` = `345` lines / `245951` bytes (`unchanged=True`).
- **1% Timing & Budget**: minimal smoke `0.0260` s; 1% sample `0.0042` s -> `x1.25` projected full `0.5288` s; actual full suite wall `1.2302` s / CPU `1.2272` s (cap `2,700` s wall / `5,400` s CPU; RedTeam reserve `>= 20%` preserved).
- **Not Applicable / Unverified Scope**: CAL-REV1 verifies the synthetic statistical calibrator, seed isolation, precision escalation, confirm gate, formal anti-rerun lock, injection drift audit, bivariate coherent joint calibration, and Control-N3_v3 Wilson 95% gates only. It does NOT calibrate or evaluate any downstream real scientific card (e.g., EV10R, W20, H20, W23, V43).
- **Terminal State**: `NEXT_NONE` (`0` scientific votes; tool verification does not claim downstream scientific cards will pass).
