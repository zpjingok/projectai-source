# LC5-EVO-D1.2.1 | W23-P1 Independent Red-Team Review Report (Local)

- **Work Order**: `W23-P1` (`work/evo_w23_p1_calibration_v1/`)
- **Reviewer**: `reviewer-redteam-w23p1` (zero-context independent red-team reviewer)
- **Final Explicit Verdict (Round-2 Signoff)**: **`REDTEAM_PASS`** (Round-1 `REDTEAM_FAIL` with `7` blockers `BLOCKER-W23P1-01`..`07` -> **all `7/7` blockers independently verified CLOSED in Round-2** with `0` formal draws re-executed, `55/55` external re-render+re-sign tamper attacks caught, `0` bypassed).
- **Round-1 Historical Record Preserved Verbatim Below (§1–§8)**; **Round-2 Independent Re-Verification & Final Signoff appended in §9**.

---

## 1. Blind Prior Seal & Provenance Chain

| Item | Value |
|---|---|
| `sealed_at_utc` | `2026-12-20T14:25:38.071943Z` |
| `first_opened_package_at_utc` | `2026-12-20T14:25:56.916482Z` |
| Strict Temporal Ordering | `sealed_at_utc < first_opened_package_at_utc` (`+18.84s`, **PASS**) |
| `REDTEAM_PRIOR_SEAL.json` Payload SHA-256 | `4f87c11767e2416bf01f32d13e4cd934e2431d075bc797c6f17ac85dbede9173` |
| `REDTEAM_PRIOR_SEAL.json` File SHA-256 (`14201` bytes) | `00fd77ca8b94b8e7542cdbb944a136bc238eed4a2369254db40e78ec276580aa` |
| `W23-P1_REVIEW.zip` SHA-256 (`165851` bytes, `27` entries) | `aada10320457fb6e712fc375550a224cfb3ae636e3491b3d5494765fbeeb5d1c` |
| `ARTIFACT_MANIFEST.json` SHA-256 (`3225` bytes, `26` files) | `e7353a3a04f820c3414dd3b282797cb7a9de022a9ae2653f0e65648dc4e7c858` |
| Frozen `AuthorizedFormalRunManifest` SHA-256 (`bound_lock_dir=None`) | `494a66b9a86b3e81cda57ee6d8965245dbe5d63d7be0b88b78af11fd7bd975f9` |

---

## 2. Executive Summary of Audit Pillars

| Audit Pillar | Result | Key Evidence |
|---|---|---|
| 1. Git / Protected Area / Whitelist / ZIP / AST | **PASS** | `HEAD == b35dcf2d5d0a268db720f2e1e692a064bf8b2d06`; `core_v1/FROZEN.sha256` `11/11`; `runs/evolution_ledger.jsonl` `345` lines (`00ce1ee7...`); `34/34` protected files unchanged (incl. `NOW.md`, `W23-G0`, `W23-P0`, `CAL-REV1-R2`, 9 pre-existing workspace paths); `contract/D1_2_1_{CLOSE,ANTIGRAVITY}.md` & `src/calibration_v2.py` (`2a89d24e...`) byte-identical; `27/27` ZIP entries match disk byte-for-byte; `29/29` public/ZIP/seal files pass `check_d121_public_whitelist.py`; AST confirms 0 `eval`/`exec`, 0 `.parquet` libs, 0 third-party imports in `verify.py` or offline modules (`socket` appears solely in `src/guard.py` for the audit-hook network-block sentinel). |
| 2. Dual Blank-Dir Pure-Stdlib Replay (`/usr/bin/python3 3.9.6 -I -B`) | **PASS** | Unpacked in both shallow (`/tmp/rt_w23p1_shallow`) and nested (`/tmp/rt_w23p1_nested/sub/dir`); confirmed 0 third-party modules (`[]`); `verify.py --public` `rc=0`, byte-identical stdout, `offline_repo_is_none=True`, `sentinels=15/15`, `unexpected_denials=0`, `det_sha=73f28f32ffd01b6b8475471081507aa23a923d871bdc92e3edce984e5f720106`, zero dir mutation; `--tamper-test` `rc=0` (`30/30`); `unittest` `rc=0` (`12/12`). |
| 3. External Black-Box Adversarial Tamper Suite (`43` re-render + re-sign attacks) | **FAIL** | **`12/43` attacks BYPASSED `verify.py --public` (`rc=0`, `PUBLIC_VERIFY_PASS`)**, triggering automatic **`REDTEAM_FAIL`** (`BLOCKER-W23P1-01` .. `BLOCKER-W23P1-06`). |
| 4. Frozen `CAL-REV1-R2` 4-Way Replay & `22`-Slot Private Reconciliation | **PASS** | Loaded `work/evo_cal_rev1_v3/src/calibration_v2.py` directly (not builder copy): `22/22` slots `replay_ok=True`, `four_way_binding_verified=True`, `draws_executed_during_replay=0`; `22/22` `round_details/*.jsonl.gz` (`44,000` rows) match `summary.json` & `audit.json` 100%; all `4` power `search_confirm` traces follow `(256,512,1024,2048,4096)` & confirm sizing; `5/5` upstream `W23-G0`/`W23-P0` commitments match exact bytes/rows/SHA-256. |
| 5. Independent From-Scratch Oracle (`6` real draws) & `CE-1`..`CE-5` | **PASS** | Zero-shared-code reference (`scipy.optimize.minimize(trust-exact)` + `O(N1*N0)` brute-force DeLong + `scipy.stats.t` 3-scheme cluster sandwich + LOSO): `max_abs_err = 5.908e-13` (`< 1e-9`), `6/6` exact `rej_nom`/`rej_pro` match; `CE-1a..1e`, `CE-2`, `CE-3`, `CE-4`, `CE-5` all passed against builder `src/`. |
| 6. Scientific Integrity & Local Governance Accounting | **FAIL (Minor)** | Zero post-hoc tuning, `max|corr(z_ord, M1_unord)| <= 1.37e-14`, `v3A` `0` cross-year donors & `1.0` exchangeable weight share, honest `CALIBRATION_FAIL` on both pools; however `audit.json["attempts"]` hardcodes `1 + 1 + 22 = 24 != 36` vs `ATTEMPT_LEDGER.jsonl` (`BLOCKER-W23P1-07`). |

---

## 3. Concrete Blockers (`REDTEAM_FAIL`)

### `BLOCKER-W23P1-01` — Search Precision Ladder & Confirm Stats Consistency Unverified in `verify.py`
- **Affected Attacks**: `EXT-07a` (`rc=0`), `EXT-07b` (`rc=0`), `EXT-06a2` (`rc=0`).
- **Root Cause**: `verify.py:_verify_search_confirm_trace` (lines 213–250) never checks `precheck` (`lo`/`hi`) or `iterations[*]["precision_trace"]` rungs against frozen `PRECISION_LADDER = (256, 512, 1024, 2048, 4096)`, never checks `draws_used == precision_trace[-1]["rung_n"]` or conservation with `search_draws_total` and `seed_stage_plan["search_iter_draw_counts"]`, never checks `SEARCH_REL_SE_MAX = 0.025` escalation rules, and never checks internal consistency of `confirm["stats"]` (`se == sample_sd / sqrt(n)`, `rel_se == se / target`, `ratio == mean / target`, `abs_rel_err == |ratio - 1|`).
- **Observed Exploit**:
  - `EXT-07a`: Mutating `iterations[0]["precision_trace"][0]["rung_n"] = 100, n = 100` + re-render + re-sign passed `verify.py --public` (`rc=0`).
  - `EXT-07b`: Mutating `iterations[1]["draws_used"] = 300, rung_n = 300` + recomputing `seed_stage_plan` / `seed_audit` + re-render + re-sign passed `verify.py --public` (`rc=0`).
  - `EXT-06a2`: Mutating `confirm["stats"]["rel_se"] = 0.015` (leaving `se` untouched) caused `REPORT.md` to display `Confirm rel_SE = 0.01500` alongside `Confirm Verdict = PASS`, and still passed `verify.py --public` (`rc=0`).
- **Required Fix**: Enforce exact prefix match against `PRECISION_LADDER` on every `precheck` and `iteration` `precision_trace`, verify `draws_used`, `search_draws_total`, `seed_stage_plan["search_iter_draw_counts"]`, `rel_se <= 0.025` escalation stopping, and exact consistency of all `stats` fields (`se`, `rel_se`, `ratio`, `abs_rel_err`) in both search and confirm.

### `BLOCKER-W23P1-02` — Deep-Nested Real-Y / Real-AUC / Real-p_value / Real-WinRate Injection Unchecked in `verify.py`
- **Affected Attack**: `EXT-12b` (`rc=0`).
- **Root Cause**: `verify.py:_verify_all_22_slots_and_audit` (lines 265–268) checks only top-level `summary["not_measured_fields"]` and performs no recursive key/value scan across `SCOPE.json`, `evidence/summary.json`, `evidence/audit.json`, and `evidence/checks.json`.
- **Observed Exploit**: Injecting `"real_auc": 0.6123` into `summary["cards"]["W23_ARC_G1"]` and `"real_p_value": 0.0012, "real_win_rate": 0.5800` into `summary["cards"]["W23_ARC_G1"]["environments"]["N0"]`, re-rendering `REPORT.md`, and re-signing `ARTIFACT_MANIFEST.json` passed `verify.py --public` (`rc=0`).
- **Required Fix**: Recursively traverse all public JSON objects (`SCOPE.json`, `summary.json`, `audit.json`, `checks.json`) and fail-closed on any forbidden real-outcome key (`real_labels`, `real_class_counts`, `real_base_rate`, `real_power`, `real_auc`, `real_p_value`, `real_pnl`, `real_win_rate`, `real_mfe`, `real_y_reads`) whose value is neither `"NOT_MEASURED"` nor strict `0` (for `*_reads` counters), and reject unexpected extra keys in `cards[*]` / `environments[*]`.

### `BLOCKER-W23P1-03` — `audit.json` `seed_disjointness_audit` Collision Counts & Pass Flag Unchecked in `verify.py`
- **Affected Attack**: `EXT-14a` (`rc=0`).
- **Root Cause**: `verify.py:_verify_all_22_slots_and_audit` (lines 496–510) checks only `saved_sd["total_unique_seeds_audited"]` and per-slot `stage_commitments_sha256`, ignoring `all_disjoint_passed`, `total_collisions`, `within_stage_duplicates_total`, `cross_stage_collisions_total`, `cross_slot_collisions_total`, `historical_collisions_total`, and exact equality with the recomputed `recomp_seeds` dictionary.
- **Observed Exploit**: Flipping `audit["seed_disjointness_audit"]["total_collisions"] = 1`, `cross_stage_collisions_total = 1`, `all_disjoint_passed = False` caused `REPORT.md` to display `cross_stage=1, ..., all_disjoint_passed=False` while `verify.py --public` returned `rc=0`.
- **Required Fix**: Assert `canonical_sha256(audit["seed_disjointness_audit"]) == canonical_sha256(recomp_seeds)` and `saved_sd["all_disjoint_passed"] is True` and `saved_sd["total_collisions"] == 0`.

### `BLOCKER-W23P1-04` — `audit.json` Isolation, Lock-Replay Header, Guard, Protected-Reconciliation, Budget & Upstream Commitments Unchecked in `verify.py`
- **Affected Attacks**: `EXT-16a` (`rc=0`), `EXT-16b` (`rc=0`), `EXT-16c` (`rc=0`), `EXT-23` (`rc=0`), `EXT-24` (`rc=0`).
- **Root Cause**: `verify.py` does not validate `audit.json` top-level/nested governance sections beyond per-slot replay entries and seed commitments.
- **Observed Exploits**:
  - `EXT-16a`: Injecting `"raw_parquet_reads": 1, "real_y_reads": 1` into `audit.json` passed (`rc=0`).
  - `EXT-16b`: Setting `audit["formal_lock_replay_audit"]["all_replay_ok"] = False` and `total_draws_executed_during_replay = 2000` passed (`rc=0`).
  - `EXT-16c`: Setting `audit["guard_access_audit"]["total_unexpected_denials"] = 5`, `sentinel_probes.all_passed = False`, `protected_reconciliation.mismatch_count = 2`, `core_v1_frozen_11_of_11_ok = False` passed (`rc=0`).
  - `EXT-23`: Setting `audit["budget"]["within_builder_caps"] = False` and `actual_wall_minutes = 999.0` passed (`rc=0`).
  - `EXT-24`: Corrupting `audit["upstream_input_commitments"]` SHA-256 to `00..00` and `verified = False` passed (`rc=0`).
- **Required Fix**: Add strict validation of `audit.json` in `verify.py`:
  1. `formal_lock_replay_audit`: `slots_verified == 22`, `all_replay_ok is True`, `total_draws_executed_during_replay == 0`, exact slot key set match.
  2. `guard_access_audit`: `sentinel_probes.all_passed is True`, `probes_passed == probes_total >= 14`, `all(p["passed"] for p in probes)`, `total_unexpected_denials == 0`, `parent_guard_snapshot.unexpected_denial_count == 0`, `worker_unexpected_denials_total == 0`.
  3. `protected_reconciliation`: `core_v1_frozen_11_of_11_ok is True`, `ledger_345_lines_sha256_ok is True`, `mismatch_count == 0`, `protected_files_unchanged == protected_files_checked > 0`.
  4. `budget`: `within_builder_caps is True`, caps match frozen `BUDGET_CAPS`, and actual wall/CPU/RSS/temp/retained disk satisfy `<=` caps.
  5. `upstream_input_commitments`: exact match of keys, `rows`, `canonical_sha256`, and `verified is True` against frozen `UPSTREAM_COMMITMENTS`.
  6. Reject any non-zero `raw_parquet_reads` / `real_y_reads` / forbidden extra keys anywhere in `audit.json`.

### `BLOCKER-W23P1-05` — `v3A` `effect_summary` Decoupled From Immutable `formal_receipt` Enables Forging `v3A` `FAIL -> PASS`
- **Affected Attack**: `EXT-21` (`rc=0`).
- **Root Cause**: `verify.py` evaluates `evaluate_v3a_hard_gate(...)` from `effect_summary["eff_mean"]` and `effect_summary["eff_median"]` without verifying that `effect_summary["eff_mean"]` matches `formal_receipt["component_mean_effects"][0]` and `effect_summary["eff_sd"]` matches `formal_receipt["component_stats"][0]["sample_sd"]`.
- **Observed Exploit**: Leaving `formal_receipt` and `receipt_sha256` 100% intact, an attacker forged `W23_ARC_G1:v3A` from `FAIL` to `PASS` by changing `effect_summary["eff_mean"] = 0.0001`, `eff_median = 0.0001`, updating `v3a_diagnostics.bias_gate`, `env_verdict`, and `pool_verdict`/`overall_summary` counts, re-rendering `REPORT.md`, and re-signing `ARTIFACT_MANIFEST.json`. `verify.py --public` returned **`rc=0` (`PUBLIC_VERIFY_PASS`)** even though `formal_receipt["component_mean_effects"][0]` remained `-0.004088`!
- **Required Fix**: For every executed formal slot, assert `abs(effect_summary["eff_mean"] - formal_receipt["component_mean_effects"][0]) <= 1e-10` and `abs(effect_summary["eff_sd"] - formal_receipt["component_stats"][0]["sample_sd"]) <= 1e-10`, and validate `v3A` bias against `formal_receipt["component_mean_effects"][0]` directly alongside `effect_summary["eff_median"]` (and verify `v3a_diagnostics["bias_gate"]` exact match against `evaluate_v3a_hard_gate(...)`).

### `BLOCKER-W23P1-06` — `evidence/checks.json` Individual Check Outcomes & Totals Unverified in `verify.py`
- **Affected Attack**: `EXT-22` (`rc=0`).
- **Root Cause**: `verify.py` line 801 checks only `checks.get("all_checks_passed") is True`, without verifying each element of `checks["checks"]` or `checks_passed == checks_total == len(checks["checks"])`.
- **Observed Exploit**: Setting `checks["checks"][0]["passed"] = False` while leaving `all_checks_passed = True` caused `REPORT.md` to display `passed=39/40, all_checks_passed=True`, and passed `verify.py --public` (`rc=0`).
- **Required Fix**: Assert `isinstance(checks["checks"], list) and len(checks["checks"]) > 0`, `all(c.get("passed") is True for c in checks["checks"])`, and `checks["checks_passed"] == checks["checks_total"] == len(checks["checks"])`.

### `BLOCKER-W23P1-07` — `audit.json["attempts"]` Breakdown Does Not Conserve Against `ATTEMPT_LEDGER.jsonl` (`24 != 36`)
- **Affected Files**: `src/run_w23_p1.py` (lines 1511–1516), `evidence/audit.json`.
- **Root Cause**: `src/run_w23_p1.py` hardcodes `"pilot_attempts": 1, "smoke_attempts": 1, "formal_slot_attempts": 22` alongside `"total_attempts": 36`. Actual `ATTEMPT_LEDGER.jsonl` contains `36` entries: `synthetic_smoke=2`, `speed_pilot_1pct=2`, `incident_resume_INC_W23P1_01=1`, `resume_readonly=9`, `slot=22` (`2 + 2 + 1 + 9 + 22 = 36`).
- **Required Fix**: Compute exact mutually exclusive attempt category counts directly from `ATTEMPT_LEDGER.jsonl` (`smoke_attempts=2`, `pilot_attempts=2`, `incident_resume_attempts=1`, `readonly_resume_attempts=9`, `formal_slot_attempts=22`, `total_attempts=36`) and enforce attempt-sum conservation in `verify.py`.

---

## 4. Complete 22-Slot Independent Verification Table

All `22` slots were independently re-verified using frozen `work/evo_cal_rev1_v3/src/calibration_v2.py` (`FormalLockStore.verify_formal_replay`, `0` draws executed) AND independently recomputed from `private_local/round_details/*.jsonl.gz` (`2,000` rows/slot, exact `derive_seed` match, exact `canonical_sha256` match):

| Card ID | Env | Kind | Gamma | Formal N | `k_nom` | `k_pro` | Mean `eff` | Med `eff` | Drift `r` | Frozen 4-Way Replay (`0` draws) | Recomp Match | Verdict |
|---|---|---|---:|---:|---:|---:|---:|---:|---|---|---:|---|
| `W23_ARC_G1` | `N0` | `null` | `0.000000` | `2000` | `15` | `1` | `-0.004058` | `-0.003571` | `n/a` | `True` | `100%` | `PASS` |
| `W23_ARC_G1` | `N1` | `null` | `0.000000` | `2000` | `15` | `0` | `-0.004395` | `-0.004075` | `n/a` | `True` | `100%` | `PASS` |
| `W23_ARC_G1` | `N2` | `null` | `0.000000` | `2000` | `1` | `0` | `-0.004223` | `-0.004109` | `n/a` | `True` | `100%` | `PASS` |
| `W23_ARC_G1` | `N2_step` | `null` | `0.000000` | `2000` | `1` | `0` | `-0.003750` | `-0.003690` | `n/a` | `True` | `100%` | `PASS` |
| `W23_ARC_G1` | `N3` | `null` | `0.000000` | `2000` | `0` | `0` | `-0.004216` | `-0.004188` | `n/a` | `True` | `100%` | `PASS` |
| `W23_ARC_G1` | `N4` | `null` | `0.000000` | `2000` | `2` | `0` | `-0.004383` | `-0.004304` | `n/a` | `True` | `100%` | `PASS` |
| `W23_ARC_G1` | `v3A` | `null` | `0.000000` | `2000` | `15` | `1` | `-0.004088` | `-0.003464` | `n/a` | `True` | `100%` | `FAIL` |
| `W23_ARC_G1` | `v3B` | `null` | `0.000000` | `2000` | `1` | `0` | `-0.004237` | `-0.004146` | `n/a` | `True` | `100%` | `PASS` |
| `W23_ARC_G1` | `P2_neg_ctrl` | `null` | `0.000000` | `2000` | `0` | `0` | `-0.004479` | `-0.004343` | `n/a` | `True` | `100%` | `PASS` |
| `W23_ARC_G1` | `P1_delta` | `power_delta` | `0.320312` | `2000` | `1275` | `364` | `+0.009974` | `+0.009835` | `0.9974` | `True` | `100%` | `FAIL` |
| `W23_ARC_G1` | `P1_2delta` | `power_2delta` | `0.429688` | `2000` | `1910` | `1364` | `+0.020359` | `+0.020141` | `1.0180` | `True` | `100%` | `FAIL` |
| `W23_SPRINT_G1` | `N0` | `null` | `0.000000` | `2000` | `13` | `0` | `-0.003966` | `-0.003539` | `n/a` | `True` | `100%` | `PASS` |
| `W23_SPRINT_G1` | `N1` | `null` | `0.000000` | `2000` | `20` | `0` | `-0.003499` | `-0.003218` | `n/a` | `True` | `100%` | `PASS` |
| `W23_SPRINT_G1` | `N2` | `null` | `0.000000` | `2000` | `0` | `0` | `-0.003808` | `-0.003730` | `n/a` | `True` | `100%` | `PASS` |
| `W23_SPRINT_G1` | `N2_step` | `null` | `0.000000` | `2000` | `1` | `0` | `-0.004779` | `-0.004800` | `n/a` | `True` | `100%` | `PASS` |
| `W23_SPRINT_G1` | `N3` | `null` | `0.000000` | `2000` | `0` | `0` | `-0.004042` | `-0.003864` | `n/a` | `True` | `100%` | `PASS` |
| `W23_SPRINT_G1` | `N4` | `null` | `0.000000` | `2000` | `0` | `0` | `-0.003938` | `-0.003806` | `n/a` | `True` | `100%` | `PASS` |
| `W23_SPRINT_G1` | `v3A` | `null` | `0.000000` | `2000` | `20` | `0` | `-0.003800` | `-0.003475` | `n/a` | `True` | `100%` | `FAIL` |
| `W23_SPRINT_G1` | `v3B` | `null` | `0.000000` | `2000` | `0` | `0` | `-0.004041` | `-0.003881` | `n/a` | `True` | `100%` | `PASS` |
| `W23_SPRINT_G1` | `P2_neg_ctrl` | `null` | `0.000000` | `2000` | `0` | `0` | `-0.004177` | `-0.004089` | `n/a` | `True` | `100%` | `PASS` |
| `W23_SPRINT_G1` | `P1_delta` | `power_delta` | `0.289062` | `2000` | `1483` | `510` | `+0.010010` | `+0.010013` | `1.0010` | `True` | `100%` | `FAIL` |
| `W23_SPRINT_G1` | `P1_2delta` | `power_2delta` | `0.390625` | `2000` | `1969` | `1615` | `+0.019931` | `+0.019977` | `0.9965` | `True` | `100%` | `HOLD` |

- **Pool Verdicts Verified**: `W23_ARC_G1` = `CALIBRATION_FAIL` (`8 PASS, 0 HOLD, 3 FAIL`); `W23_SPRINT_G1` = `CALIBRATION_FAIL` (`8 PASS, 1 HOLD, 2 FAIL`).
- **Power Search & Confirm Independent Audit**:
  - `W23_ARC_G1:P1_delta`: ladder OK, `10496` search draws (`8` iters), `gamma=0.3203125`, confirm `n=2304` (exact `size_confirm_rounds`), `r=1.0092`, `rel_se=0.00990 <= 0.010`.
  - `W23_ARC_G1:P1_2delta`: ladder OK, `3072` search draws (`8` iters), `gamma=0.4296875`, confirm `n=1024`, `r=1.0073`, `rel_se=0.00931 <= 0.010`.
  - `W23_SPRINT_G1:P1_delta`: ladder OK, `8192` search draws (`8` iters), `gamma=0.2890625`, confirm `n=2048`, `r=1.0014`, `rel_se=0.00937 <= 0.010`.
  - `W23_SPRINT_G1:P1_2delta`: ladder OK, `2816` search draws (`7` iters), `gamma=0.390625`, confirm `n=768`, `r=0.9987`, `rel_se=0.00910 <= 0.010`.

---

## 5. External Black-Box Adversarial Tamper Matrix (`43` Attacks, Re-Rendered + Re-Signed)

Executed externally on fresh unpacked copies of `W23-P1_REVIEW.zip` in `/tmp` via `/usr/bin/python3 -I -B verify.py --public`:

| Attack ID | Description | Result | `rc` | Verifier Code / Blocker |
|---|---|---|---:|---|
| `EXT-01a` | `k_nom=127` forged `PASS` (+ receipt re-hashed, re-rendered, re-signed) | CAUGHT | `1` | `WILSON_GATE_VERDICT_MISMATCH` |
| `EXT-01b` | `k_nom=174` forged `HOLD` | CAUGHT | `1` | `WILSON_GATE_VERDICT_MISMATCH` |
| `EXT-02a` | `k_pro=1635` forged `PASS` | CAUGHT | `1` | `WILSON_GATE_VERDICT_MISMATCH` |
| `EXT-02b` | `k_nom=1564` forged `HOLD` | CAUGHT | `1` | `WILSON_GATE_VERDICT_MISMATCH` |
| `EXT-03a` | Formal injection drift `>2.5%` forged `PASS` | CAUGHT | `1` | `INJECTION_DRIFT_AUDIT_MISMATCH` |
| `EXT-03b` | `FAIL` (`k=1552`) masked by `INJECTION_DRIFT_HOLD` | CAUGHT | `1` | `COMBINED_GATE_DRIFT_VERDICT_MISMATCH` |
| `EXT-04a` | `v3A` `|mean(eff)|=0.0035` forged `PASS` | CAUGHT | `1` | `V3A_HARD_GATE_VERDICT_MISMATCH` |
| `EXT-04b` | `v3A` `|median(eff)|=0.0035` forged `PASS` | CAUGHT | `1` | `V3A_HARD_GATE_VERDICT_MISMATCH` |
| `EXT-05a` | Pool verdict `CALIBRATION_FAIL` forged `CALIBRATION_PASS` | CAUGHT | `1` | `POOL_VERDICT_MISMATCH` |
| `EXT-05b` | Pool verdict `CALIBRATION_FAIL` downgraded `CALIBRATION_HOLD` | CAUGHT | `1` | `POOL_VERDICT_MISMATCH` |
| `EXT-06a` | Confirm `se` inflated (`rel_se=0.015>0.010`) forged `PASS` | CAUGHT | `1` | `CONFIRM_REL_SE_EXCEEDED_CLAIMED_PASS` |
| `EXT-06a2` | Confirm `rel_se=0.015` forged `PASS` (`se` unchanged) | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-01`** |
| `EXT-06b` | Confirm `|r-1|=0.030>0.020` forged `PASS` | CAUGHT | `1` | `CONFIRM_RATIO_DRIFT_CLAIMED_PASS` |
| `EXT-07a` | Search `precision_trace` `rung_n=100` (violates ladder) | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-01`** |
| `EXT-07b` | Search `draws_used=300` + recomputed `seed_audit` (violates ladder) | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-01`** |
| `EXT-08` | `m_preregistered` changed `15 -> 14` | CAUGHT | `1` | `SCOPE_M_PREREGISTERED_MISMATCH` |
| `EXT-09` | `blind_tunable_geometry_slots` changed `0 -> 1` | CAUGHT | `1` | `SCOPE_BLIND_GEOMETRY_SLOTS_NONZERO` |
| `EXT-10a` | Frozen `s_bend_observe` `promotable=True` | CAUGHT | `1` | `FROZEN_POOL_PROMOTABLE_TRUE` |
| `EXT-10b` | Frozen `d12_sec10_4` `merge_or_allowed=True` | CAUGHT | `1` | `FROZEN_POOL_MERGE_OR_TRUE` |
| `EXT-11` (x4) | `SCOPE.json` forbidden permissions (`allow_outcomes_y`, `allow_raw_parquet_read`, `allow_real_p2_unblind`, `allow_handdrawn_strategy_v2`) | CAUGHT (`4/4`) | `1` | `SCOPE_FORBIDDEN_PERMISSION_ENABLED` |
| `EXT-12a` | `real_auc=0.61` in top-level `not_measured_fields` | CAUGHT | `1` | `FORBIDDEN_REAL_Y_MEASURED` |
| `EXT-12b` | `real_auc` / `real_p_value` / `real_win_rate` injected deep nested in card/slot dict | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-02`** |
| `EXT-13` | `science_tickets_consumed = 1` | CAUGHT | `1` | `FORBIDDEN_REAL_Y_OR_TICKET_USED` |
| `EXT-14a` | `audit.json` `seed_disjointness_audit` `total_collisions=1`, `all_disjoint_passed=False` | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-03`** |
| `EXT-14b` | `summary.json` `seed_commitments_sha256` altered | CAUGHT | `1` | `SEED_STAGE_COMMITMENT_MISMATCH` |
| `EXT-15a..d` | `receipt_sha256` / `lock_key` / `slot_key` / `manifest_sha256` corrupted (`4` cases) | CAUGHT (`4/4`) | `1` | Exact hash/key mismatch codes |
| `EXT-16a` | `audit.json` `raw_parquet_reads=1` & `real_y_reads=1` injected | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-04`** |
| `EXT-16b` | `audit.json` `formal_lock_replay_audit.all_replay_ok=False` & `draws=2000` | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-04`** |
| `EXT-16c` | `audit.json` `total_unexpected_denials=5` & `protected.mismatch_count=2` | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-04`** |
| `EXT-17` | `src/calibration_v2.py` tampered (`126->130`) + re-signed | CAUGHT | `1` | `CALIBRATION_V2_SHA256_MISMATCH` |
| `EXT-18` | `contract/D1_2_1_CLOSE.md` tampered + re-signed | CAUGHT | `1` | `CONTRACT_CLOSE_SHA256_MISMATCH` |
| `EXT-19` | `REPORT.md` single cell edited + re-signed | CAUGHT | `1` | `REPORT_MD_RERENDER_MISMATCH` |
| `EXT-20` | Host path (`<HOST_USER_DIR>/fake_redteam/leak`) injected into `audit.json` + re-signed | CAUGHT | `1` | `PUBLIC_CONTENT_SCAN_FAILED` |
| `EXT-21` | Forge `v3A` `FAIL -> PASS` by decoupling `effect_summary` from `formal_receipt` | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-05`** |
| `EXT-22` | `checks.json` `checks[0].passed=False` with `all_checks_passed=True` | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-06`** |
| `EXT-23` | `audit.json` `budget.within_builder_caps=False` & `actual_wall_minutes=999` | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-04`** |
| `EXT-24` | `audit.json` `upstream_input_commitments` SHA tampered & `verified=False` | **BYPASSED** | **`0`** | **`BLOCKER-W23P1-04`** |

**Summary**: `31/43` caught, **`12/43` bypassed (`rc=0`)**.

---

## 6. Independent From-Scratch Oracle Spot-Check & Prior Counterexamples (`CE-1`..`CE-6`)

### 6.1 Independent Reference Oracle (`6` Real Draws, Zero Shared Code)
Built independently using `scipy.optimize.minimize(..., method="trust-exact", gtol=1e-12)`, exact `O(N1*N0)` vectorized brute-force weighted DeLong, `scipy.stats.t.sf` / `t.ppf` 3-scheme cluster sandwich, and full LOSO over raw frozen `W23-G0`/`W23-P0` `.jsonl.gz` files (`0` waves differed between full-pool vs 4-yr-val `wave_start_ts` sync-30d bucket assignment):

| Card ID | Env | Draw | Max Abs Err vs Saved `.jsonl.gz` | Max Abs Err vs Live `engine_fast.py` | `rej_nom` (Oracle / Saved) | `rej_pro` (Oracle / Saved) | Match |
|---|---|---:|---:|---:|---|---|---|
| `W23_ARC_G1` | `N0` | `0` | `4.486e-13` | `1.289e-13` | `False / False` | `False / False` | **PASS** |
| `W23_ARC_G1` | `N3` | `0` | `4.364e-13` | `1.409e-13` | `False / False` | `False / False` | **PASS** |
| `W23_ARC_G1` | `v3A` | `0` | `5.908e-13` | `2.905e-13` | `False / False` | `False / False` | **PASS** |
| `W23_ARC_G1` | `P1_delta` | `0` | `4.304e-13` | `6.165e-14` | `False / False` | `False / False` | **PASS** |
| `W23_SPRINT_G1` | `P1_2delta` | `0` | `3.550e-13` | `8.327e-17` | `True / True` | `True / True` | **PASS** |
| `W23_SPRINT_G1` | `P2_neg_ctrl` | `0` | `4.358e-13` | `8.549e-15` | `False / False` | `False / False` | **PASS** |

- **Global Max Absolute Error**: `5.908e-13` (`< 1e-9` target by `> 3` orders of magnitude; bounded purely by `.12f` canonical JSON rounding).

### 6.2 Prior-Sealed Counterexample Results (`CE-1`..`CE-6`)
- **`CE-1` (G1 IU & 3-Scheme Cluster / LOSO / Years / Brier)**: **PASS**
  - `CE-1a` (`M1 >> M0` `+0.4776`, `M1 == M1_unordered` `0.0000`): `rej_nom=False`, `rej_pro=False`.
  - `CE-1b` (sync-30d cluster inflation): `p_wave=2.05e-21`, `p_sync=0.1137`, `p_cons=0.1137` (`max(p)` & `min(lb)`).
  - `CE-1c` (isolated LOSO `< 60%`: `d=+0.3091`, `p=2.90e-28`, `brier_ok=True`, `4/4` yrs, `loso_min=0.0000`): `rej_nom=True`, `rej_pro=False`.
  - `CE-1d` (isolated `2/4` positive years: `d=+0.1974`, `p=6.51e-20`, `brier_ok=True`, `loso_ok=True`): `rej_nom=True`, `rej_pro=False`.
  - `CE-1e` (isolated Brier degradation: `d=+0.3627`, `p=3.79e-25`, `4/4` yrs, `loso_ok=True`, `bs_m1=0.4513 > bs_m0=0.2401`): `rej_nom=True`, `rej_pro=False`.
- **`CE-2` (Zero Ordered Signal + Strong Unordered Confounder)**: **PASS**
  - `max|corr(z_ord, M1_unord)| = 1.370e-14` (`arc_observe`) and `9.876e-15` (`sprint_observe`); `|corr(z_ord, u_unord)| <= 4.51e-15`.
  - Across `N2`, `N3`, `v3B`, `P2_neg_ctrl` on both pools, `mean_d(M1 - M1_unord)` lies in `[-0.00432, -0.00362]` (`<= 0`) and `k_nom` lies in `[0, 1]/2000`.
- **`CE-3` (`CAL-REV1-R2` Exact Gates, Drift & Non-Masking)**: **PASS** (all 8 Wilson boundaries exact, drift -> `INJECTION_DRIFT_HOLD`, accurate `1552/2000` -> `FAIL`, `FAIL` never masked by drift).
- **`CE-4` (`FormalLockStore` 4-Way Binding & Rerun Block)**: **PASS** (param/seed change raises `FormalLockRerunError`, lowercase alias raises `FormalManifestError`, tampered external summary rejected with `0` draws).
- **`CE-5` (`v3A` Exact Exchangeable Whole-Wave Null & Bias Gate)**: **PASS** (`total_waves = 4893 / 5355`, `exchangeable_weight_share = 1.0`, `singleton_buckets = 0`, `cross_year_donors = 0`, `unequal_len_swaps = 0`, hard bias gate rejects `> 0.003`).
- **`CE-6` (Isolation & External Re-Render + Re-Sign Tamper Defense)**: **FAIL** (isolation & 74,720-seed disjointness passed 100%, but `12/43` external semantic tamper attacks bypassed `verify.py --public` -> `BLOCKER-W23P1-01`..`06`).

---

## 7. Scientific Integrity Audit (Non-Blocker Observations)

1. **Zero Post-Hoc Tuning / Honest `CALIBRATION_FAIL`**: Both surviving pools honestly ended at `CALIBRATION_FAIL` with zero threshold relaxation, zero seed shopping, and full preservation of `INC-W23P1-01` (Attempt 1 crash before lock #10; Attempt 2 verified the 9 prior locks read-only with 0 re-executed draws).
2. **Methodological Root Cause of `v3A` Bias Failure (Jensen's Inequality)**: On both `W23_ARC_G1:v3A` and `W23_SPRINT_G1:v3A`, the two individual comparators are cleanly zero-centered (`+0.000222` / `-0.000059` on `arc_observe`; `-0.000077` / `-0.000066` on `sprint_observe`), well inside `±0.003`. Both slots failed solely because `eff = min(delta_m1_vs_m0, delta_m1_vs_m1_unordered)` obeys Jensen's inequality `E[min(X, Y)] = -0.5 E[|X - Y|] ≈ -0.004 < -0.003`. Enforcing the `±0.003` hard gate on `eff` conservatively reported `FAIL` rather than masking it; for future protocol revisions, evaluating `v3A` bias per comparator (`M1 vs M0` and `M1 vs M1_unordered`) separately avoids this built-in Jensen offset.
3. **Genuine Statistical Power Bottleneck**: At `δ = 0.010` (`P1_delta`), `W23_ARC_G1` achieves `63.75%` (`1275/2000`, `FAIL`) and `W23_SPRINT_G1` achieves `74.15%` (`1483/2000`, `FAIL`) nominal rejection power; at `2δ = 0.020` (`P1_2delta`), full promotion power is `68.20%` (`1364/2000`, `FAIL`) and `80.75%` (`1615/2000`, `HOLD`), reflecting the true finite-sample `sync_30d` (`df = 49`) + `m = 15` Bonferroni + 71-dim `M1` estimation variance on `D10` `2016–2023`.

---

## 8. Round-1 Verdict & Remediation Directive (Historical)

- **Round-1 Verdict**: **`REDTEAM_FAIL`** (superseded by Round-2 **`REDTEAM_PASS`** in §9 below after closure of all `7/7` blockers).
- **Action Required Before Re-Review**: Remediate `BLOCKER-W23P1-01` through `BLOCKER-W23P1-07` in `verify.py` (plus add regression tamper tests for all 12 bypassed vectors in `verify.py --tamper-test`), fix `audit.json["attempts"]` conservation from `ATTEMPT_LEDGER.jsonl`, re-render `REPORT.md`, and rebuild `ARTIFACT_MANIFEST.json` + `W23-P1_REVIEW.zip` while preserving all `22` immutable formal locks in `private_local/formal_locks/` strictly read-only (`0` formal draws re-executed). Stop point remains `NEXT_NONE`.

---

## 9. Round-2 Independent Re-Verification & Final Signoff (`REDTEAM_PASS`)

- **Round-2 Verification Completed (UTC)**: `2026-12-20T14:53:29Z`
- **Final Verdict**: **`REDTEAM_PASS`** (`0` remaining blockers; `STOP_POINT = NEXT_NONE`; engineering/calibration verification passed, while scientific pool verdicts remain honestly `CALIBRATION_FAIL` for both `W23_ARC_G1` and `W23_SPRINT_G1` — zero P2 unblinding authorized).

### 9.1 Final Round-2 Artifact Fingerprints & Zero-Rerun Immutability Proof

| Artifact | Bytes | Round-2 SHA-256 | Immutability / Status vs Round-1 |
|---|---:|---|---|
| `W23-P1_REVIEW.zip` (`27` entries) | `177539` | `8c2db11c8e8de0d83bf5809864f080306bbfa1ff071de9318cfd4015f70b4690` | Rebuilt Round-2 (`27/27` byte-identical to disk; `check_zip` PASS) |
| `ARTIFACT_MANIFEST.json` (`26` files) | `3225` | `3f31145970582b0386114bc1ffb151d77bdb635a02f15a7e6306fd668671d192` | Rebuilt Round-2 (`26/26` canonical JSON & hashes match) |
| `REPORT.md` | `8629` | `b6a6f752f6e537a11514379e95b5ff88665310ec00d53edd265f2de5cddd466a` | Deterministically re-rendered Round-2 (adds `ATTEMPT_LEDGER` line) |
| `evidence/audit.json` | `37541` | `c3720fbbd98d9b8dedd548a3b91262bbdc6b065948adfbcfc04ac03db502ee86` | Rebuilt read-only (`attempts` `37/37` conserved) |
| `evidence/checks.json` | `5727` | `af2437abaaffd10d5fd451d2d90a51b8362bc0b1596a2e50dc07af1354b08cf9` | Rebuilt read-only (`42/42` passed) |
| `SCOPE.json` | `4374` | `31135eaabd13fc6a9e50d309959738bd3bb23206ef24b9d38c22a64e6e51ec97` | **100% Untouched** (`mtime=2026-12-20T14:17:44.954388Z`) |
| `evidence/summary.json` | `119215` | `c9be1a845e0750f68f16659f772d140c00d6a6ff5859b27f341dba7e74682940` | **100% Untouched** (`mtime=2026-12-20T14:17:44.966881Z`) |
| `REDTEAM_PRIOR_SEAL.json` | `14201` | `00fd77ca8b94b8e7542cdbb944a136bc238eed4a2369254db40e78ec276580aa` | **100% Untouched** (`payload_sha256=4f87c11767e2416b...`) |
| `contract/D1_2_1_CLOSE.md` | — | `1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775` | **100% Byte-Identical** to repo original |
| `contract/D1_2_1_ANTIGRAVITY.md` | — | `7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7` | **100% Byte-Identical** to repo original |
| `src/calibration_v2.py` | — | `2a89d24e158608da611fb7a93a85bea3d86ca5974ec02b26d9f779df43cfb843` | **100% Byte-Identical** to frozen `work/evo_cal_rev1_v3/src/calibration_v2.py` |
| `private_local/formal_locks/*` (`67` files) | — | Frozen manifest `494a66b9a86b3e81...` | **100% Untouched** (`earliest=12:28:01Z`, `latest=14:17:44.676896Z`); frozen `calibration_v2.py` 4-way replay `22/22` PASS (`0` draws) |
| `private_local/round_details/*` (`22` files) | — | All `22` canonical SHA-256 unchanged | **100% Untouched** (`latest=14:17:44.735181Z`; `0` formal draws rerun) |

### 9.2 Round-1 Blocker Closure Verification (`7/7` CLOSED)

| Blocker ID | Remediation Verified | Round-2 Regression Attack Evidence (`rc=1`) | Status |
|---|---|---|---|
| `BLOCKER-W23P1-01` | `_verify_precision_stats_dict`, `_verify_adaptive_point_eval`, `_verify_search_confirm_trace` enforce exact `PRECISION_LADDER` prefix on `precheck` & `iterations`, escalation stopping, draw conservation vs `seed_stage_plan`, and exact `se`/`rel_se`/`ratio`/`abs_rel_err` consistency. | `EXT-06a` (`PRECISION_STATS_SE_MISMATCH`), `EXT-06a2` (`PRECISION_STATS_REL_SE_MISMATCH`), `EXT-07a`/`07b`/`28` (`SEARCH_PRECISION_LADDER_MISMATCH`), `EXT-29` (`PRECISION_STATS_RATIO_MISMATCH`), `EXT-36` (`PRECISION_TRACE_MET_FLAG_MISMATCH`). | **CLOSED** |
| `BLOCKER-W23P1-02` | `_scan_forbidden_real_outcome_keys` recursively scans all 4 public JSONs (`SCOPE`, `summary`, `audit`, `checks`) with exact keys + regex; strict allowlists (`CARD_ALLOWED_KEYS`, `ENV_ALLOWED_KEYS`, `SUMMARY_ALLOWED_TOP_KEYS`, `SCOPE_ALLOWED_TOP_KEYS`) reject extra keys. | `EXT-12a` (`FORBIDDEN_REAL_Y_MEASURED`), `EXT-12b` (`FORBIDDEN_REAL_OUTCOME_KEY_DETECTED`), `EXT-35` (`FORBIDDEN_REAL_OUTCOME_KEY_DETECTED`), `EXT-30` (`CARD_UNEXPECTED_KEYS`), `EXT-31` (`ENV_UNEXPECTED_KEYS`). | **CLOSED** |
| `BLOCKER-W23P1-03` | `verify.py` verifies `all_disjoint_passed is True`, `total_collisions == 0`, individual collision counters, and exact canonical hash match against recomputed `run_full_22slot_seed_audit(...)`. | `EXT-14a` (`SEED_AUDIT_DISJOINT_FLAG_FALSE`), `EXT-14b` (`SEED_STAGE_COMMITMENT_MISMATCH`). | **CLOSED** |
| `BLOCKER-W23P1-04` | `_verify_audit_sections` strictly validates `AUDIT_ALLOWED_TOP_KEYS`, `formal_lock_replay_audit` header, `guard_access_audit` (`>=14` probes & 0 denials), `protected_reconciliation`, `budget` caps & actuals, and `upstream_input_commitments` vs frozen `UPSTREAM_COMMITMENTS`. | `EXT-16a` (`FORBIDDEN_REAL_OUTCOME_KEY_DETECTED`), `EXT-16b` (`AUDIT_REPLAY_HEADER_NOT_OK`), `EXT-16c` (`AUDIT_GUARD_SENTINELS_FAILED`), `EXT-23` (`AUDIT_BUDGET_CAPS_EXCEEDED`), `EXT-24` (`AUDIT_UPSTREAM_COMMITMENT_MISMATCH`), `EXT-32` (`AUDIT_UNEXPECTED_TOP_KEYS`), `EXT-33` (`AUDIT_BUDGET_CAPS_SCHEMA_MISMATCH`), `EXT-34` (`AUDIT_BUDGET_ACTUAL_EXCEEDS_CAP`). | **CLOSED** |
| `BLOCKER-W23P1-05` | `verify.py` binds `effect_summary["eff_mean"]` and `eff_sd` directly to `formal_receipt["component_mean_effects"][0]` and `component_stats[0]["sample_sd"]`, and validates `v3a_diagnostics["bias_gate"]` exactly against `evaluate_v3a_hard_gate(...)`. | `EXT-04a` (`EFFECT_SUMMARY_MEAN_RECEIPT_MISMATCH`), `EXT-04b` (`V3A_HARD_GATE_VERDICT_MISMATCH`), `EXT-21` (`EFFECT_SUMMARY_MEAN_RECEIPT_MISMATCH`), `EXT-27` (`V3A_HARD_GATE_VERDICT_MISMATCH`). | **CLOSED** |
| `BLOCKER-W23P1-06` | `_verify_checks` enforces `CHECKS_ALLOWED_TOP_KEYS`, non-empty `checks`, every item `passed is True`, and `checks_passed == checks_total == len(checks)`. | `EXT-22` (`LOCAL_CHECK_ITEM_FAILED`). | **CLOSED** |
| `BLOCKER-W23P1-07` | `evidence/audit.json["attempts"]` derived directly from `ATTEMPT_LEDGER.jsonl` (`smoke=2, pilot=2, incident_resume=1, readonly_resume=9, formal_slot=22, repackage_readonly=1, total=37`, exact sum `37 == 37`); enforced in `verify.py`. | `EXT-25` (`AUDIT_ATTEMPTS_CONSERVATION_MISMATCH`), `EXT-26` (`AUDIT_ATTEMPTS_CONSERVATION_MISMATCH`). | **CLOSED** |

### 9.3 Round-2 External Black-Box Tamper Suite (`55/55` Caught, `0` Bypassed)

All `43` Round-1 external attacks PLUS `12` new Round-2 adversarial attacks (`EXT-25`..`EXT-36`) were executed externally on fresh unpacked copies of the Round-2 `W23-P1_REVIEW.zip` in `/tmp` with full `REPORT.md` re-render + `ARTIFACT_MANIFEST.json` re-sign against `/usr/bin/python3 -I -B verify.py --public`:
- **Result**: **`55/55` CAUGHT (`rc=1`)**, **`0/55` BYPASSED (`rc=0`)**.
- New Round-2 attacks (`EXT-25`..`EXT-36`):
  - `EXT-25` (`attempts` breakdown sum mismatch) -> `CAUGHT` (`AUDIT_ATTEMPTS_CONSERVATION_MISMATCH`)
  - `EXT-26` (`formal_slot_attempts=21`, `total=36`) -> `CAUGHT` (`AUDIT_ATTEMPTS_CONSERVATION_MISMATCH`)
  - `EXT-27` (`v3a_diagnostics.bias_gate.mean_bias_ok=True`) -> `CAUGHT` (`V3A_HARD_GATE_VERDICT_MISMATCH`)
  - `EXT-28` (`precheck.hi` `rung_n=200`) -> `CAUGHT` (`SEARCH_PRECISION_LADDER_MISMATCH`)
  - `EXT-29` (`confirm.stats` `ratio`/`abs_rel_err` mismatch) -> `CAUGHT` (`PRECISION_STATS_RATIO_MISMATCH`)
  - `EXT-30` (extra key in `summary.cards[W23_ARC_G1]`) -> `CAUGHT` (`CARD_UNEXPECTED_KEYS`)
  - `EXT-31` (extra key in `summary.cards[W23_ARC_G1].environments[N0]`) -> `CAUGHT` (`ENV_UNEXPECTED_KEYS`)
  - `EXT-32` (extra top-level key in `audit.json`) -> `CAUGHT` (`AUDIT_UNEXPECTED_TOP_KEYS`)
  - `EXT-33` (`budget.caps.builder_wall_minutes=999`) -> `CAUGHT` (`AUDIT_BUDGET_CAPS_SCHEMA_MISMATCH`)
  - `EXT-34` (`actual_cpu_core_hours=13.0 > 12.8` with `within_builder_caps=True`) -> `CAUGHT` (`AUDIT_BUDGET_ACTUAL_EXCEEDS_CAP`)
  - `EXT-35` (forbidden `y_true=1` nested inside `checks.json`) -> `CAUGHT` (`FORBIDDEN_REAL_OUTCOME_KEY_DETECTED`)
  - `EXT-36` (search intermediate rung `met_precision=True`) -> `CAUGHT` (`PRECISION_TRACE_MET_FLAG_MISMATCH`)

### 9.4 Round-2 Dual Blank-Dir Pure-Stdlib Replay, Protected Area & Whitelist Signoff

- **Dual Blank-Dir Replay (`/usr/bin/python3 3.9.6 -I -B`, zero third-party packages)**:
  - Unpacked into `/tmp/rt_r2_shallow` and `/tmp/rt_r2_nested/sub/dir` (both cleaned up after verification):
    - `verify.py --public`: `rc=0`, `PUBLIC_VERIFY_PASS`, `offline_repo_is_none=True`, `sentinels=15/15`, `unexpected_denials=0`, `det_sha=e906aade593a1f2bd55e242ed8346521af886b2829b699142a0f768c14f6849a`, byte-identical stdout across both dirs, zero directory mutations.
    - `verify.py --tamper-test`: `rc=0`, `TAMPER_TEST_PASS`, `44/44` internal re-signed attacks caught, zero directory mutations.
    - `-m unittest discover -s tests -v`: `rc=0`, `13/13` passed (`0.065s` / `0.067s`), zero directory mutations.
- **AST & Offline Purity**: `verify.py` imports strictly stdlib (`argparse`, `hashlib`, `json`, `math`, `pathlib`, `random`, `re`, `shutil`, `sys`, `tempfile`, `typing`) + local `src`; `0` third-party or network imports.
- **Git / Protected / Whitelist**:
  - `git rev-parse HEAD == b35dcf2d5d0a268db720f2e1e692a064bf8b2d06`, staged index empty, zero `git add/commit/push`.
  - `e08_backtest/core_v1/FROZEN.sha256`: `11/11` PASS; `runs/evolution_ledger.jsonl`: `345` lines (`00ce1ee7...`); `34/34` protected files (incl. `NOW.md`, upstream `W23-G0`/`W23-P0`/`CAL-REV1-R2`, 9 pre-existing workspace paths) `0` mismatches (`PROTECTED_BEFORE == PROTECTED_AFTER`).
  - `scripts/check_d121_public_whitelist.py`: `check_path`, `scan`, and `check_zip` PASS across all `27` public/ZIP entries, `W23-P1_REVIEW.zip`, `REDTEAM_PRIOR_SEAL.json`, and this `INDEPENDENT_REVIEW_LOCAL.md`.

### 9.5 Final Signoff

- **Independent Red-Team Verdict**: **`REDTEAM_PASS`**
- **Scope Signed**: `W23-P1` engineering, isolation, `CAL-REV1-R2` 22-slot synthetic calibration execution, immutable 4-way lock binding, independent numerical verification (`max_abs_err = 5.908e-13`), and offline pure-stdlib tamper defense (`55/55` caught).
- **Scientific Calibration Outcome (Honest, Unmodified)**: Both `W23_ARC_G1` (`arc_observe`) and `W23_SPRINT_G1` (`sprint_observe`) remain `CALIBRATION_FAIL` (`0` science tickets consumed, `0` real `Y` accessed). **Stop point: `NEXT_NONE`**.

