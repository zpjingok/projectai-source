# LC5-EVO-D1.2.1 / CAL-REV1-R2 — Receipt Hash Remediation Report

## 1. Scope, Commit Chain & Governance

| Field | Value |
|---|---|
| Work Order | `LC5-EVO-D1.2.1 / CAL-REV1-R2` |
| Card ID / Type | `CAL-REV1-R2` (`S_SYNTHETIC_TOOL_REMEDIATION`) |
| Supersedes | `work/evo_cal_rev1_v2` (preserved 100% read-only) |
| Branch | `codex/stop-r2p1-closure-archive` |
| Historical Baseline Commit | `8d65cf6abfd56ed9935862685aeca8825870b1b9` |
| v1 Delivery Commit | `3a0025291a7f648a7dd8849244c23d0a89369c3f` |
| Actual Parent Commit | `975a8e4cc8a382df83ee61e8c43d25fc6a30cac7` |
| Parent Delta (`v2 -> parent`) | 1 sync commit (175 additions only); 0 contract / 0 v1 public / 0 sci-pkg / 0 ledger / 0 core_v1 touches |
| D1_2_1_CLOSE.md SHA-256 | `1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775` |
| D1_2_1_ANTIGRAVITY.md SHA-256 | `7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7` |
| CP-5 Signoff Reference | `handoff/lifecycle_to_batch5_20261216/CP5_GEMINI_REVISION_REVIEW.md §D (NO_CANDIDATE / RESEARCH_ONLY, CP-5 @ 8d65cf6abfd56ed9935862685aeca8825870b1b9)` |
| Scientific Votes / Stop Point | `0` / `NEXT_NONE` |
| Runtime & AST Policy | Python `3.9.6` stdlib-only (`-I -B`), `STRICT_PYTHON_39_STDLIB_AND_LOCAL_SRC_WHITELIST`, GPU `0` |

## 2. Receipt Hash Repair and Four Regression Checks & `v1 vs v3` Diff

| Blocker ID | Component | Prior Defect | Remediation | Verification Group | Pass |
|---|---|---|---|---|---|
| `BLK-CAL-CLOUD-01` | `verify.py` | Raw `!=` on nested JSON floats; blacklist-only AST check | Unified recursive `semantic_equal(float_tol=1e-12)` (strict `bool`/`int`/`str`, rejects `NaN`/`Inf`) + full Python 3.9.6 stdlib+local AST whitelist | `CE-10` (6/6 cases) | `True` |
| `BLK-CAL-CLOUD-02` | `src/audit_hook.py` | `/tmp` check fired before `repo_root` check, misclassifying `SENTINEL_06` on Linux `/tmp` unpack | Paths in `repo_root` outside `writable_root` -> `WRITE_OUTSIDE_SANDBOX`; `/tmp` outside both -> `HOST_TMP_BLOCKED`; traversal/symlink/realpath intact | `CE-11` (9/9 cases; Linux `/tmp` unpack=`UNVERIFIED_LOCALLY`) | `True` |
| `BLK-CAL-CLOUD-03` | `src/calibration_v2.py` | Lock key included `seed_root`/`locked_param`/`target_vec`/`formal_n`; no frozen manifest | Frozen `AuthorizedFormalRunManifest` + atomic `(card_id, env_id)` Slot Lock (`O_CREAT|O_EXCL` + `fsync`) keyed strictly by normalized `(card_id, env_id)` | `CE-12` (8/8 scenarios + manifest guards) | `True` |
| `BLK-CAL-CODEX-04` | `src/calibration_v2.py`, `verify.py` | Replay verified lock/receipt hash without 4-way slot/manifest/identity cross-binding | Strictly read-only 4-way binding: Frozen Manifest <-> Slot Lock <-> Input Lock <-> Receipt (+ `summary.json` binding) | `CE-13` (7/7 negative attacks rejected) | `True` |

BLK-CAL-CLOUD-05 (CE-14) checks fixed 12-place receipt hashing, signed zero, finite values and type preservation. Passed 16/16.
### `v1` (`work/evo_cal_rev1_v1`) vs `v3` (`work/evo_cal_rev1_v3`) Comparison

| Dimension | `v1` (`CAL-REV1`) | `v3` (`CAL-REV1-R2`) | Status |
|---|---|---|---|
| Statistical Thresholds & Wilson 95% Gates | TARGET=1.0, ladder [256..4096], confirm 0.010/0.020, drift 0.025, 8 Wilson boundaries | Identical (100% preserved) | `PRESERVED` |
| Main Workflows Counts (S1 / N0 / J2) | 1751 / 103 / 1750 (all PASS) | 1751 / 103 / 1750 (all PASS) | `IDENTICAL` |
| Verifier Nested Comparator (`BLK-CAL-CLOUD-01`) | Raw `json.dumps !=` string equality | Recursive `semantic_equal(float_tol=1e-12)` + strict bool/int/str + NaN/Inf reject | `REMEDIATED` |
| Verifier AST Import Policy (`BLK-CAL-CLOUD-01`) | 12-name blacklist only | Full Python 3.9.6 stdlib + local `src` whitelist + blacklist | `REMEDIATED` |
| `/tmp` Sentinel Priority (`BLK-CAL-CLOUD-02`) | `/tmp` checked before `repo_root` (`SENTINEL_06` false `HOST_TMP_BLOCKED` on Linux `/tmp`) | `repo_root` inside `/tmp` -> `WRITE_OUTSIDE_SANDBOX`; outside both -> `HOST_TMP_BLOCKED` | `REMEDIATED` |
| Formal Anti-Rerun Lock (`BLK-CAL-CLOUD-03`) | Single `lock_key` hashing `seed_root`/`param`/`target`/`formal_n` | Frozen `AuthorizedFormalRunManifest` + atomic `(card_id, env_id)` Slot Lock + Input Lock | `REMEDIATED` |
| Read-Only Replay Verification (`BLK-CAL-CODEX-04`) | 2-party lock + receipt hash check | 4-way identity binding (Manifest <-> Slot Lock <-> Input Lock <-> Receipt + `summary.json`) | `REMEDIATED` |
| Counterexample Groups / Tamper Attacks | 9 groups (`CE-01`..`CE-09`) / 5 tamper attacks / 16 public files | 14 groups (`CE-01`..`CE-14`) / 9 tamper attacks / 18 public files | `EXPANDED` |

## 3. Main Synthetic Calibration Workflows (`calibration_v2.py`)

| Workflow | Search Draws | Selected Iter | Confirm N | Confirm Ratio | Formal N | Formal Ratio / Max Err | Formal Verdict | 4-Way Replay |
|---|---:|---:|---:|---:|---:|---:|---|---|
| `MAIN_SCALAR_G1` (P1_delta) | 1024 | 2 | 256 | 1.001062 | 2000 | 1.002701 | `PASS` | `True` (`slot_557d1549b`) |
| `MAIN_NULL_N0` (Control-N3_v3 Null) | 0 | N/A | 0 | N/A | 2000 | k=103 (FP=0.0515) | `PASS` | `True` (`slot_262ccbb4e`) |
| `MAIN_SCALAR_ESCALATE` (Ladder) | 11264 | 9 | 4352 | 1.018303 | N/A | max_rung=1024 | `READY_FOR_FORMAL` | N/A |
| `MAIN_JOINT_G2` (2-Param Coherent) | 9472 | cyc=2 | 256 | max_err=0.006716 | 2000 | max_err=0.006686 | `PASS` | `True` (`slot_107a77267`) |

## 4. Mandatory Counterexample Suite (`CE-01` .. `CE-14`)

Total Counterexample Groups: **14** | Passed: **14** | Failed: **0**

| ID | Scenario | Key Observed Output | Pass |
|---|---|---|---|
| `CE-01` | Exact N=2,000 Wilson 95% 8 boundary counts + missing/extra rounds INVALID | 10/10 cases (8 Wilson boundaries + 2 INVALID) | `True` |
| `CE-02` | Cross-stage seed collision and historical formal seed reuse blocked | cross_blocked=True, hist_blocked=True, disjoint=True | `True` |
| `CE-03` | Persistent formal lock blocks same-process and post-restart reruns; 4-way read-only replay passes | same_proc=True, restart=True, 4way_replay=True (0 draws) | `True` |
| `CE-04` | Retains best earlier iteration when final iteration is worse + earliest tie-break | selected_iter=1 (err=0.0180) vs final_iter=6 (err=0.0450); tie_earliest=True | `True` |
| `CE-05` | Upper-bound 0.92 unreachable HOLD + 4096 precision exhaustion HOLD + budget exhaustion HOLD | unreach=HOLD (0.9202), hi_var=HOLD, budget=HOLD | `True` |
| `CE-06` | Formal drift HOLD for low (0.013664/0.015) and high (1.035); drift NEVER masks null 174/2000 FAIL | low(0.9109)=INJECTION_DRIFT_HOLD, high(1.0350)=INJECTION_DRIFT_HOLD, null174+drift=FAIL (flagged=True) | `True` |
| `CE-07` | Fixed 2.5:1 ratio bivariate and separate marginal-only pair -> HOLD_JOINT_UNVERIFIED | fixed_2.5:1=HOLD_JOINT_UNVERIFIED, marginal_pair=HOLD_JOINT_UNVERIFIED | `True` |
| `CE-08` | Invertible coherent 2-parameter bivariate fixture attains simultaneous joint PASS | cal=READY_FOR_FORMAL, formal=PASS (max_err=0.00574) | `True` |
| `CE-09` | Exact injection r=1.000 with low power 1,552/2,000 -> strict FAIL | k=1552/2000, r=1.0000, drift_ok=True -> FAIL | `True` |
| `CE-10` | Cross-platform recursive semantic_equal comparator (6 mandatory cases) | 6/6 BLK-CAL-CLOUD-01 comparator cases (float tol 1e-12, strict bool/int, NaN/Inf reject) | `True` |
| `CE-11` | /tmp & /private/tmp sentinel priority non-disk fixtures + traversal/symlink guards | 9/9 BLK-CAL-CLOUD-02 non-disk /tmp & /private/tmp + symlink/traversal cases (0 host /tmp writes) | `True` |
| `CE-12` | AuthorizedFormalRunManifest + atomic (card_id, env_id) Slot Lock (8 mandatory blocked scenarios) | 8/8 BLK-CAL-CLOUD-03 blocked scenarios (incl. subprocess restart, 2-proc race, mid-run crash) + manifest guards | `True` |
| `CE-13` | 4-way identity binding in read-only verify_formal_replay (7 mandatory negative tests) | 7/7 BLK-CAL-CODEX-04 4-way negative tamper attacks rejected fail-closed | `True` |
| `CE-14` | Canonical receipt hash, exact types, finite floats and zero-draw rejection | Canonical receipt hash, exact types, finite floats and zero-draw rejection | `True` |

## 5. Exact `N = 2,000` Wilson 95% Boundary Verification (`z = 1.95996398454`)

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

## 6. Static Text-Only Historical Engine Audit (Zero Imports / Zero Execution)

| Historical File | SHA-256 (12) | Defect Findings Confirmed (Static Text Only) |
|---|---|---|
| `work/evo_pkg03_ev10_11_12_v1/src/pkg03_p1_engine.py` | `916730cbf4f8` | low_fixed_rounds_16_no_precision_ladder; same_design_seed_reused_across_bisection_iters; missing_independent_confirm_gate; last_iteration_overwrites_best_point; single_scalar_min_ratio_proxy_for_bivariate_targets; no_persistent_prior_formal_anti_rerun_lock |
| `work/evo_pkg04_ev16_shock_v1/src/ev16_p1_engine.py` | `285f5e31c76d` | biased_target_center_1.03; fixed_rounds_64_no_precision_ladder; naive_additive_seed_offset_no_domain_hash; fixed_128_confirm_logged_only_no_hard_hold_gate; last_iteration_overwrites_best_point; single_scalar_min_ratio_proxy_for_bivariate_targets; no_persistent_prior_formal_anti_rerun_lock |
| `work/evo_pkg05_ev14_ev13_v1/src/ev14_p1_engine.py` | `033d13450307` | biased_target_center_1.03; fixed_rounds_64_no_precision_ladder; naive_additive_seed_offset_no_domain_hash; fixed_128_confirm_logged_only_no_hard_hold_gate; last_iteration_overwrites_best_point; single_scalar_min_ratio_proxy_for_bivariate_targets; no_persistent_prior_formal_anti_rerun_lock |

## 7. Isolation, Access Audit, Protected Reconcile & Budget

- **Access Totals (Mutually Exclusive Conservation)**: `total = 658`, `allowed = 650`, `denied_expected_sentinel = 8`, `denied_unexpected = 0`.
- **Sentinel Probes**: `8 / 8` blocked with exact expected policy code.
- **Protected Locks Reconcile**: `core_v1/FROZEN.sha256 = 11/11 OK` (static hash only); `runs/evolution_ledger.jsonl` = `345` lines / `245951` bytes (`unchanged=True`); `v1` package `unchanged=True`; parallel doc `MARKET_ELIGIBILITY_DISCUSSION.md` `unchanged=True`.
- **1% Timing & Budget**: minimal smoke `0.0286` s; 1% sample `0.0046` s -> `x1.25` projected full `0.5786` s; actual full suite wall `2.7070` s / CPU `2.2160` s (cap `2,700` s wall / `5,400` s CPU; RedTeam reserve `>= 20%` preserved).
- **Real Linux `/tmp` Dual-Blank-Dir Unpack Replay**: `UNVERIFIED_LOCALLY` (local macOS boundary forbids writing to host `/tmp`; verified via non-disk `/tmp/sim_repo` and `/private/tmp/sim_repo` fixtures in `CE-11` and local dual clean-dir replay strictly inside `work/evo_cal_rev1_v3/tmp/rt_replay_{1,2}`).
- **Not Applicable / Unverified Scope**: CAL-REV1-R2 verifies the synthetic statistical calibrator and its 5 blocker remediations (BLK-CAL-CLOUD-01/02/03/05, BLK-CAL-CODEX-04) under pure Python 3.9.6 stdlib. Real Linux /tmp dual-blank-dir unpack replay is explicitly UNVERIFIED_LOCALLY because local boundary forbids writing to host /tmp. It does NOT calibrate or evaluate any downstream scientific card (e.g., EV10R, W20, H20-A/B, W23-G0, V43-REV1).
- **Terminal State**: `NEXT_NONE` (`0` scientific votes; tool verification does not claim downstream scientific cards will pass).
