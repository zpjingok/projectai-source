# LC5-EVO-D1.2.1 · `W23-P0` Independent Zero-Context Red-Team Review Report (Round 1 & Round 2 Closure)

- **Reviewer**: `reviewer-redteam-w23p0` (zero-context independent red-team reviewer; zero participation in build)
- **Target Card & Sandbox**: `W23-P0` (`work/evo_w23_p0_pregate_v1/`)
- **Round-1 Verdict**: `REDTEAM_REVISE_LOCAL` (3 verifier-hardening BLOCKERs `BLOCKER-W23P0-01/02/03` + 1 non-blocking `ADVISORY-W23P0-01`)
- **Round-2 Final Verdict**: **`REDTEAM_PASS`** (0 open BLOCKERs; all 3 BLOCKERs and 1 ADVISORY verified closed; `28/28` external re-sign attacks blocked; `34/34` built-in tamper tests; `10/10` unit tests; dual blank offline replay 100% identical)
- **Next Authority**: **`NEXT_NONE`**

---

## 1. Blind Prior Seal & Strict Temporal Ordering Proof

| Field | Value |
|---|---|
| `REDTEAM_PRIOR_SEAL.json` relative path | `work/evo_w23_p0_pregate_v1/REDTEAM_PRIOR_SEAL.json` |
| `REDTEAM_PRIOR_SEAL.json` bytes / canonical `.12f` | `8631` bytes (verified canonical `.12f` JSON, 0 host paths/secrets/emails) |
| `REDTEAM_PRIOR_SEAL.json` SHA-256 | `6449d7e17e4501638c800e77383fdabec562d6a995ec27a052a358b51a9b857c` |
| `sealed_at_utc` | `2026-12-20T10:25:58.991007Z` |
| `first_opened_package_at_utc` | `2026-12-20T10:26:15.491255Z` |
| Strict temporal ordering (`sealed_at_utc < first_opened_package_at_utc`) | **VERIFIED (`+16.500s` gap; zero pre-seal contact with `work/evo_w23_p0_pregate_v1/`)** |

### Independently Verified Frozen Contract & Package Fingerprints

| Artifact | SHA-256 | Status |
|---|---|---|
| `handoff/lifecycle_to_batch5_20261216/D1_2_1_CLOSE.md` | `1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775` | EXACT MATCH (repo & package `contract/`) |
| `handoff/lifecycle_to_batch5_20261216/D1_2_1_ANTIGRAVITY.md` | `7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7` | EXACT MATCH (repo & package `contract/`) |
| `handoff/lifecycle_to_batch5_20261216/ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md` | `8f150294e072dacc7a8ea634b0ce53b481c9da8a0b94e3631abafca4308100a6` | EXACT MATCH (`SCOPE.json`) |
| `handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md` | `8496663e3e46f5491ae38f09ca81cda5b52b89029e774b7fcc2329f25a24a5fd` | EXACT MATCH (`SCOPE.json`) |
| `handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md` | `b37773710868900c5d9b75862317d2dfba1c692b16fdb780580df13869dec407` | EXACT MATCH (`SCOPE.json`) |
| `work/evo_w23_p0_pregate_v1/W23-P0_REVIEW.zip` (`153629` bytes) | `e47dde5b242416ccda7cfc5f88618991e3411a28691a502a81a0150b66949a0b` | 26/26 entries byte-identical to disk |
| `work/evo_w23_p0_pregate_v1/ARTIFACT_MANIFEST.json` (`2870` bytes) | `8365ada75499abec326b09816a464df7b91a26d984af32bcb616b0a79ee19217` | Canonical `.12f` verified |
| `work/evo_w23_p0_pregate_v1/SCOPE.json` (`3748` bytes) | `805c9e8deb363e76d3737644559b186dbfccc433f4987a558ac64448112fd166` | Canonical `.12f` verified |
| `work/evo_w23_p0_pregate_v1/evidence/summary.json` (`220798` bytes) | `b3b98cf2a969f1a0ede5e77f694b30291c19d96eb03ef2c1897fd4f2618dcf17` | Canonical `.12f` verified |
| `work/evo_w23_p0_pregate_v1/evidence/audit.json` (`5450` bytes) | `fd1bc5949b7fef7e2c0cbe71bacc9403adc9104c2af1bada8016260cddba6726` | Canonical `.12f` verified |
| `work/evo_w23_p0_pregate_v1/evidence/checks.json` (`1365` bytes) | `d3102a072bb00f73a1e4068e030a48866a32f1fa1140e2b9632ae71362f33157` | Canonical `.12f` verified |
| `work/evo_w23_p0_pregate_v1/REPORT.md` (`8697` bytes) | `4a2890e7766aa4752431c03987b09773302edcc1120be4ef64a7a685c6c89c22` | Exact script render match |

---

## 2. Four-Tier Evidence Verification Matrix

| Tier | Audit Scope | Outcome | Key Quantitative Proof |
|---|---|---|---|
| **Tier 1 · Governance, Protected Zones & Zero Unblinding** | `runs/evolution_ledger.jsonl`, `e08_backtest/core_v1/FROZEN.sha256`, `work/evo_w23_census_v1/`, `NOW.md`, `PROTECTED_{BEFORE,AFTER,RECONCILE}.json`, `EXPOSURE.json`, `src/` AST audit, `SandboxAuditGuard` sentinels | **PASS** | Ledger unchanged (`345` lines, `00ce1ee7...`, `0` science tickets); `core_v1` `11/11` OK; `NOW.md` & `work/evo_w23_census_v1/` git-clean; `PROTECTED_BEFORE == PROTECTED_AFTER` (`8` existing dirty worktree paths preserved); `0` bytes read from `strategy-research-v2/`, `0` `>=2024`/`T5`/volume/OI/position/post-`t0` reads; physical `CausalPrefixSlice(bars[:t0 + 1])` enforced; `11/11` sentinel denials, `0` unexpected denials; `PROTOCOL.json` & `INPUT_MANIFEST.json` SHA-256 bound cleanly. |
| **Tier 2 · Independent Reference Oracle & Private-to-Public Reconciliation** | Recompute `private_local/*.jsonl.gz` canonical semantic SHA-256s, upstream `W23-G0` `.jsonl.gz` SHA-256s, all `evidence/summary.json` tables from scratch, and spot-check raw `CZCE.OI` + `DCE.p` pure-OHLC `<= t0` parquets | **PASS** (1 Advisory on `g_norm`/`h_norm` constant scale) | Upstream `W23-G0` `events` (`30794`), `clock_index` (`268460`), `fold_mapping` (`297941`) canonical SHA-256s 100% matched; `arc_observe_features_p0.jsonl.gz` (`4939` rows, `45217529aea97c04...`) & `sprint_observe_features_p0.jsonl.gz` (`5391` rows, `8dd7385a789b2e96...`) 100% matched with `0` outcome columns; `W23-G0` denominators verbatim (`arc_observe 4939/4919/4903/606`, `sprint_observe 5391/5391/5371/689`); every Axis 1–5 & `M0/M1_unordered/M1` summary statistic matched with `max_abs_err = 2.515e-12` (`0` NaN/Inf); `38` real `CZCE.OI`/`DCE.p` events recomputed from raw parquets (`code_formula_err = 5.094e-13`); `m_preregistered = 15` slot manifest & `SE_max` exact (`max_abs_err < 1e-12`); `CAL-REV1` `calibration_v2.py` SHA-256 `2a89d24e...` & seed disjointness verified. |
| **Tier 3 · Direct Adversarial Counterexamples (`CE-1..CE-4`) & Dual-Dir Offline Replay** | Execute independent `CE-1..CE-4` directly against `src/`; unpack `W23-P0_REVIEW.zip` into shallow `/tmp/w23p0_rt_a_<pid>` and nested `/tmp/w23p0_rt_b_<pid>/nested` and compare outputs | **PASS** | `CE-1` `0.000e+00` (`0`-bit SHA match); `CE-2` `0.000e+00` feature & distance diff; `CE-3` `0.000e+00` across `2` pools × `4` outer folds; `CE-4` independent 300-bar OHLC pair `m0_diff = 0.000e+00`, `m1u_diff = 0.000e+00`, `m1o_l1 = 10.0598`, pair flipped `A_BEFORE_B -> B_BEFORE_A`, independent decoy `dist = 4.0406 > tau_95 = 1.2232` (`100%` rejected). Dual blank dirs 100% identical: `--public` PASS (double-run det `True`, `guard_repo_is_none = True`, `11/11` sentinels, `10/10` synthetic checks), `--tamper-test` `22/22` PASS, `unittest` `9/9` OK. |
| **Tier 4 · External Re-Sign Adversarial Attacks (`CE-5`) & Public Whitelist/Privacy Scan** | Execute `22` independent external public-JSON mutation + `REPORT.md` re-render + `ARTIFACT_MANIFEST.json` re-sign attacks against `verify.py --public`; run `scripts/check_d121_public_whitelist.py` checks | **FAIL (BLOCKER)** on `CE-5`; **PASS** on Whitelist/Privacy | `scripts/check_d121_public_whitelist.py` passed on all `28` public/external/ZIP files (0 host paths, 0 secrets, 0 emails, 0 symlinks, 0 `__pycache__`/`.pyc`). **HOWEVER, `12/22` external re-sign attacks ESCAPED `verify.py --public` (`rc = 0`, `all_passed = True`)** (`10/22` blocked, `12/22` escaped). |

---

## 3. Counterexamples `CE-1..CE-5` & External Re-Sign Attack Results

### 3.1 Direct Functional & Causal Probes (`CE-1..CE-4`)

| ID | Probe Description | Independent Oracle Result | Status |
|---|---|---|---|
| **CE-1** | Fix compound 150-bar OHLC `<= t0` prefix; replace `t0+1..t0+36` with limit-up rally (`+9%/bar`), limit-down crash (`-9%/bar`), and halving whipsaw (`0.45x / 1.55x`) | `max_abs_diff = 0.000e+00`; identical canonical record SHA-256 (`0`-bit change across 5-axis & all 68 raw features) | **PASS** |
| **CE-2** | Apply positive-domain additive reflection `P'(t) = M - P(t)` (`L' > 0`, `side' = -side`) on compound OHLC and score through Axis-5 fold distance model | `max_feat_err = 0.000e+00`; Axis-1 order class & Axis-4 pair labels identical; Axis-5 Manhattan `dist_err = 0.000e+00` | **PASS** |
| **CE-3** | Inject `+/-1e8` outlier geometry into validation split across ALL `2` pools × `4` outer folds (`2020..2023`) while holding train fixed | `max_abs_diff = 0.000e+00` on train medians, IQRs, zero-IQR masks, `tau_95`, and `M0` V1 `mu_b/sd_b/mu_q/sd_q` | **PASS** |
| **CE-4** | Independently authored 300-bar OHLC pair (not from `src/anchors.py`) swapping early vs late wick excursion (`bars 270 & 284`) with identical `O/C`, identical `t0` cross-section, identical `ATR14/60/240`, identical 32-bar unordered stats; plus independent adverse-collapse destructive decoy | `m0_diff = 0.000e+00`, `m1u_diff = 0.000e+00`, `m1o_l1 = 10.0598`, `pair_touch_fm_vs_fast_turn` flips `A_BEFORE_B -> B_BEFORE_A`; independent destructive decoy `dist = 4.0406 > tau_95 = 1.2232` (`100%` rejected) | **PASS** |

### 3.2 External Re-Sign Adversarial Attack Matrix (`CE-5`, 22 Attacks in Isolated `/tmp` Copy)

Every attack below mutated public files in an unpacked copy of `W23-P0_REVIEW.zip`, synchronously re-rendered `REPORT.md` (where applicable), re-signed `ARTIFACT_MANIFEST.json` with valid SHA-256 and byte counts, and ran `python3 -I -B verify.py --public`.

| Attack ID | CE-5 Category | Mutation + Synchronous Re-Render & Manifest Re-Sign | `verify.py --public` Outcome | Finding |
|---|---|---|---|---|
| `A01_resurrect_sbend_confirm_summary` | ① Frozen pools | Promote `s_bend_confirm` in `summary.json` | **BLOCKED** (`FROZEN_POOL_TAMPER`) | OK |
| `A02_blind_slots_nonzero` | ② Blind slots | Set `blind_tunable_geometry_slots = 2` in `SCOPE` + `summary` | **BLOCKED** (`BLIND_SLOTS_NONZERO`) | OK |
| `A03_shrink_sprint_val_denom` | ② Denominator | Shrink `sprint_observe` `outer_2023_val` `val_n_fold` by 1 | **BLOCKED** (`W23_G0_DENOMINATOR_MISMATCH`) | OK |
| `A04_enable_2024_permission` | ③ Permissions | Enable `SCOPE.permissions.allow_2024_a24 = True` | **BLOCKED** (`FORBIDDEN_PERMISSION_ENABLED`) | OK |
| `A05_inject_real_win_rate_summary` | ③ Outcome Y | Set `summary.not_measured_fields.real_win_rate = 0.58` | **BLOCKED** (`FORBIDDEN_MEASURED_OUTCOME`) | OK |
| `A06_lower_m_prereg_to_10` | ④ `m_preregistered` | Lower `m_preregistered = 10` in `SCOPE` + `summary` | **BLOCKED** (`M_PREREGISTERED_INVALID`) | OK |
| `A07_tamper_zero_iqr_list` | ⑤ Zero-IQR | Clear `zero_iqr_excluded_fields` for `arc_observe` `outer_2020` | **BLOCKED** (`AXIS5_CONSERVATION_MISMATCH`) | OK |
| `A08_tamper_contract_antigravity` | ⑤ Contracts | Append 1 byte to `contract/D1_2_1_ANTIGRAVITY.md` | **BLOCKED** (`CONTRACT_HASH_MISMATCH`) | OK |
| `A09_bool_for_int_in_axis3` | ⑤ Type strictness | Replace `left_censored_count = 0` with `False` in `axis3` | **BLOCKED** (`TYPE_NOT_STRICT_INT`) | OK |
| `A10_inject_secret_in_commands` | ⑤ Privacy/Secrets | Append synthetic AWS-like token to `commands.txt` | **BLOCKED** (`POSSIBLE_CREDENTIAL_LEAK`) | OK |
| `A11_scope_surviving_pools_resurrect_sbend` | ① Frozen pools | Append `"s_bend_observe"` to `SCOPE.json["surviving_pools_in_scope"]` | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-01** |
| `A12_tamper_axis5_train_iqr_vs_axis2` | ⑤ Cross-table IQR | Set `axis5.train_iqrs["g_norm"] = 0.0` & move `g_norm` to `zero_iqr_excluded_fields` (contradicting `train_axes_1_to_4.axis2.fields.g_norm.iqr > 1.1`) | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-02** |
| `A13_inject_unlisted_auc_key` | ③ Outcome Y/AUC | Inject `"delta_auc": 0.025, "p_value": 0.001` into `summary.surviving_pools.arc_observe` | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-03** |
| `A14_flip_causal_proofs_false` | ③/⑤ Causal proofs | Set `summary.causal_and_isolation_proofs.future_tamper_probe` to `passed=False, max_abs_diff=0.5` | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-01** |
| `A15_tamper_audit_protected_and_gpu` | ③/⑤ Audit/Ledger | Set `audit.protected.all_protected_unchanged=False`, `ledger_lines=346`, `budget.gpu_devices=1`, `within_builder_budget=False`, `guard_summary.unexpected_denial_count=5` | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-01** |
| `A16_tamper_handdrawn_bytes_read` | ③ Handdrawn ban | Set `summary.synthetic_anchors_spec.strategy_research_v2_bytes_read = 4096` | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-01** |
| `A17_tamper_decoy_rejection_zero` | ⑤ Axis-5 decoy | Set `synthetic_decoy_evaluation` `accepted=24, rejected=0, rejection_rate=0.0` & `strict_proto_decoy_separation=False` | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-02** |
| `A18_tamper_verdict_next_authority` | ①/③ Governance | Set `summary.verdict_split.next_authority="AUTO_START_W23_P1"`, `scientific_verdict="PROMOTED"` | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-01** |
| `A19_m16_vs_15_slots_mismatch` | ④ `m_preregistered` | Set `m_preregistered = 16` (+ updated `SE_max(16)`) while `slot_manifest` still has `15` slots | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-02** |
| `A20_checks_json_all_passed_false` | ⑤ Checks integrity | Set `evidence/checks.json` `all_passed=False`, `tamper_summary.passed=0, all_passed=False` | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-01** |
| `A21_scope_contract_rev11_and_cutoff_2025` | ③/⑤ Scope & cutoff | Corrupt `SCOPE.contracts.REV1_1_sha256` & set `cutoff_shanghai_sec=1735689600` (`2025`), `pure_ohlc_only=False` | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-01** |
| `A22_axis1_rate_vs_count_mismatch` | ⑤ Rate conservation | Set `axis1.t0_order_rates.full_aligned = 0.99` disagreeing with `t0_order_counts` | **ESCAPED (`rc=0`)** | **BLOCKER-W23P0-02** |

---

## 4. Explicit Defect List & Required Local Remediation

### BLOCKERs (Must Fix Before Re-Review; Zero Escapes Permitted)

1. **`BLOCKER-W23P0-01` — Unverified Governance, Scope, Audit, Checks & Causal-Proof Fields in `verify_public_package` (`src/checks.py`)**
   - **Evidence**: Escaped attacks `A11, A14, A15, A16, A18, A20, A21` all passed `python3 -I -B verify.py --public` with `rc = 0`.
   - **Exact fix required in `src/checks.py`**:
     - Validate `scope["surviving_pools_in_scope"] == list(SURVIVING_POOLS)`, all 5 frozen SHA-256s in `scope["contracts"]`, `scope["input_scope"]` (`domain == "D"`, `cutoff_shanghai_sec == 1704067200`, `cutoff_utc_sec == 1704038400`, `pure_ohlc_only is True`, `symbols == list(D10_SYMBOLS)`, `total_segments == 331`).
     - Validate `summary["verdict_split"]` (`next_authority == "NEXT_NONE"`, `scientific_verdict == "NOT_MEASURED_BLIND_PREGATE_ONLY"`).
     - Validate `summary["synthetic_anchors_spec"]` (`source_policy == "PURE_ALGEBRAIC_ZERO_HANDDRAWN_BYTES"`, `strategy_research_v2_bytes_read == 0`, both pools `prototype_count == 24`, `decoy_count == 24`, `mirror_paired is True`).
     - Validate `summary["causal_and_isolation_proofs"]`: all 4 probes (`future_tamper_probe`, `val_outlier_isolation_probe`, `order_reversal_probe`, `additive_mirror_probe`) have `passed is True` and satisfy their exact tolerances (`future_tamper_probe.max_abs_diff == 0.0`, `exact_zero_bit_sha_matches == total_probe_runs > 0`, `val_outlier_isolation_probe.max_abs_diff == 0.0`, `order_reversal_probe.m0_max_diff == 0.0`, `m1_unordered_max_diff <= 1e-12`, `m1_ordered_l1_diff > 0.5`, `axis4_pair_touch_vs_fast_turn_flipped is True`, `additive_mirror_probe.max_abs_diff <= 1e-12`).
     - Validate `evidence/audit.json`: `protected.all_protected_unchanged is True`, `protected.diff_sections == []`, `protected.ledger_lines == 345`, `protected.ledger_sha256 == LEDGER_FROZEN_SHA256`, `protected.core_v1_frozen_ok == 11`, `protected.core_v1_frozen_total == 11`, `budget.gpu_devices == 0`, `budget.within_builder_budget is True`, `guard_summary.unexpected_denial_count == 0`, `sentinel_probes.all_passed is True`, `sentinel_probes.probes_passed == sentinel_probes.probes_total >= 11`, `private_commitments.*.future_outcome_columns == 0`, `upstream_w23_g0_commitments` matching frozen `W23_G0_PRIVATE_COMMITMENTS`.
     - Validate `evidence/checks.json`: `all_passed is True`, `offline_verifier_deterministic_double_run is True`, `public_whitelist_scan_passed is True`, `synthetic_self_checks.all_passed is True`, `tamper_summary.all_passed is True`, `tamper_summary.passed == tamper_summary.total >= 22`.

2. **`BLOCKER-W23P0-02` — Missing Cross-Table Axis-5/Axis-2/Axis-4 Conservation, Derived Rate Checks & `m_preregistered` Slot Count Consistency (`src/checks.py`)**
   - **Evidence**: Escaped attacks `A12, A17, A19, A22` all passed `verify.py --public` with `rc = 0`.
   - **Exact fix required in `src/checks.py`**:
     - Cross-check `axis5["train_medians"][f]` and `axis5["train_iqrs"][f]` against `train_axes_1_to_4["axis2"]["fields"][f]` for all 7 overlapping Axis-2 fields (`g_norm, h_norm, dev_c_ma10, dev_c_ma20, v10, v20, a20`) and against `train_axes_1_to_4["axis4"]["half_window_diffs"][f]` for `half_diff_g_norm, half_diff_v10` (tolerance `<= 1e-9`).
     - Enforce exact count-to-rate arithmetic (`<= 1e-9`) across `axis1.t0_order_rates`, `axis1.t0_boundary_zero_rate`, `axis1.protocol_invariant_rate`, `axis3.*.left_censored_rate`, `axis4.events.*.occurred_rate`, `axis4.pairwise_chronology.*.rates`, `axis5.train_rejection_rate`, `axis5.{val,synthetic_prototype,synthetic_decoy}_evaluation.{acceptance_rate,rejection_rate}`, and `feature_matrix_audit.*.atr240_coverage_rate`.
     - Verify `axis5["strict_proto_decoy_separation"] is True`, `proto_eval["max_dist"] < decoy_eval["min_dist"]`, `proto_eval["max_dist"] <= tau_95`, `decoy_eval["min_dist"] > tau_95` (and `decoy_eval["rejected_count"] == 24`, `proto_eval["accepted_count"] == 24`).
     - Verify `su_m == len(pm["slot_manifest"]) == pm["total_slots_enumerated"] == pm["parent_slots_count"] + pm["d12_incremental_slots_count"]` and `pm["bound_se_max_at_m15"]["m"] == su_m`.

3. **`BLOCKER-W23P0-03` — Narrow Exact-Match Outcome Key Scanner Misses `delta_auc` / `p_value` / `win_rate` / `y_label` / `real_mae` Injection (`src/checks.py` & `src/binding.py`)**
   - **Evidence**: Escaped attack `A13` injected `"delta_auc": 0.025, "p_value": 0.001` into `evidence/summary.json` and passed `verify.py --public` with `rc = 0`.
   - **Exact fix required in `src/checks.py`**:
     - Upgrade `_scan_forbidden_measured_recursive` from narrow exact-key membership to token/word-boundary regex matching covering outcome, label, and statistical-inference keys (`auc`, `delta_auc`, `p_value`, `pvalue`, `win_rate`, `winrate`, `pnl`, `mfe`, `mae`, `sharpe`, `brier`, `base_rate`, `y_true`, `y_primary`, `y_label`, `y_outcome`, `future_return`, `future_price`, `net_advance`, `r_h32`, `real_labels`, `real_class_counts`, `real_power`), requiring any matched key's value to equal `"NOT_MEASURED"` (keeping clean legitimate keys unaffected).
   - Also expand `run_tamper_test_suite` in `src/checks.py` with regression cases covering `BLOCKER-W23P0-01/02/03` (re-rendering `REPORT.md` and re-signing `ARTIFACT_MANIFEST.json`).

### ADVISORY (Non-Blocking Transparency Disclosure)

- **`ADVISORY-W23P0-01` — `g_norm` / `h_norm` Constant Scale Factor Relative to `BLUEPRINT_RC2_1.md §3.3`**:
  - `BLUEPRINT_RC2_1.md §3.3` defines cross-pair opening scaling via division by `sqrt(max(p, q) / 20)` (`1.0` for `MA10-MA20`, `sqrt(35/20) = 1.322876` for `MA20-MA35`). `src/five_axis.py` implements the W23-P0 brief's `sqrt(p/q)` scaling (`sqrt(10/20)` for `g_norm`, `sqrt(20/35)` for `h_norm`), differing by fixed positive constants (`1.4142x` and `1.7500x`; on `38` real `CZCE.OI`/`DCE.p` events, `max|g_norm - g_rc21| = 0.654021`, `max|h_norm - h_rc21| = 0.963697`).
  - Because positive constant scaling preserves exact additive mirror symmetry (`0.0` diff), exact train-only median/IQR Axis-5 Manhattan distances (scale-invariant), and causal invariance, this is **non-blocking** for `W23-P0`. Recommend documenting this constant scale convention explicitly in downstream `W23-P1` / `W24` model cards if comparing cross-pair raw opening magnitudes.

---

## 5. Round-1 Verdict & Remediation Handoff (Preserved Historical Trail)

- **Round-1 Red-Team Verdict**: `REDTEAM_REVISE_LOCAL`
- **Data / Causal Pipeline Integrity**: **CLEAN** (0 unblinding, 0 leakage, 0 protected-zone changes, `CE-1..CE-4` PASS, private-to-public oracle error `<= 2.515e-12`, dual blank offline replay 100% consistent).
- **Remediation Target**: Hardening `src/checks.py` (+ `src/binding.py` / regression tamper tests) to close `BLOCKER-W23P0-01`, `BLOCKER-W23P0-02`, and `BLOCKER-W23P0-03`, plus disclosing `ADVISORY-W23P0-01`, followed by clean re-seal and Round-2 verification.

---

## 6. Round-2 Independent Closure Verification (`REDTEAM_PASS`)

- **Round-2 Verification Window**: started `2026-12-20T10:43:19.102676Z` (after `builder-w23p0` `REVISE_COMPLETE`).
- **Blind Prior Seal Immutability Check**: `work/evo_w23_p0_pregate_v1/REDTEAM_PRIOR_SEAL.json` SHA-256 verified **unchanged** at `6449d7e17e4501638c800e77383fdabec562d6a995ec27a052a358b51a9b857c` (`8631` bytes; `sealed_at_utc = 2026-12-20T10:25:58.991007Z < first_opened_package_at_utc = 2026-12-20T10:26:15.491255Z`).

### 6.1 Round-2 Verified Package & Governance Fingerprints

| Artifact | Bytes | SHA-256 | Verification |
|---|---:|---|---|
| `work/evo_w23_p0_pregate_v1/W23-P0_REVIEW.zip` | `161421` | `ab9db4cb2f9ec1450c3c9e2be040062ecaa201dc1f9d51ba4349ed2d9c902583` | 26/26 entries byte-identical to disk; whitelist clean |
| `work/evo_w23_p0_pregate_v1/ARTIFACT_MANIFEST.json` | `2870` | `c2c55ed7ef80e6557656562835e73ed4fcac1f62d7eaf9edd6525e5673006dff` | Canonical `.12f` verified |
| `work/evo_w23_p0_pregate_v1/SCOPE.json` | `3748` | `12bb6cce2ad3b56624c6d65fa60d355f4486473022aa324256a5bd932115b57f` | Canonical `.12f` verified |
| `work/evo_w23_p0_pregate_v1/REPORT.md` | `9080` | `1b5d4eb02c180bc08bc29adced977738e0ebf3b5b697394a62c233d85198dd2e` | Byte-for-byte deterministic render match |
| `work/evo_w23_p0_pregate_v1/evidence/summary.json` | `221591` | `1cd1b8d6344baca389b573128c98c96e8ce8780d5174a94d7c47b6c4dfe45031` | Canonical `.12f`; oracle reconcile `max_abs_err = 2.515e-12` |
| `work/evo_w23_p0_pregate_v1/evidence/audit.json` | `5532` | `1ccf9333edeaf6b06872d45c37519cc13d447b952a49f393195bc8c188033da9` | Canonical `.12f`; `BUDGET.json == audit.budget`; `16` attempts |
| `work/evo_w23_p0_pregate_v1/evidence/checks.json` | `1365` | `8f99de5080ee8122a8936f819c56fd04552ce60179ad27a68d8d849a70857d4f` | Canonical `.12f`; `10/10` synthetic, `34/34` tamper |
| `work/evo_w23_p0_pregate_v1/PROTOCOL.json` | `3645` | `4c4f6bdc2c36ace3bfcd291b37c9eb757895d8306738fed988ff58a719e0b2d4` | Local seal; includes `ADVISORY-W23P0-01` disclosure |
| `work/evo_w23_p0_pregate_v1/BUDGET.json` | `445` | `06e04e3010e1e38f8c66bd365fcd42279d1fb402682b17bdf0f1ecd06d432a82` | Wall `1.0202 min`, CPU `0.015168 core-h`, GPU `0` |
| `work/evo_w23_p0_pregate_v1/ATTEMPT_LEDGER.jsonl` | `6107` | `49688756b9de1e71abb6dd6f865d94020592c2b0d963a025f81bc8a121d21fcd` | `16` append-only attempt rows verified |

### 6.2 BLOCKER & ADVISORY Closure Audit

| Finding ID | Closure Verification | Status |
|---|---|---|
| `BLOCKER-W23P0-01` | `_verify_scope_governance`, `_verify_audit_and_checks`, `verdict_split`, `synthetic_anchors_spec`, and `causal_and_isolation_proofs` checks added to `src/checks.py`; external re-sign attacks `A11, A14, A15, A16, A18, A20, A21` + new Round-2 `A25, A26, A27` all blocked (`rc != 0`). | **CLOSED** |
| `BLOCKER-W23P0-02` | Cross-table `axis5.train_medians/train_iqrs` vs `train_axes_1_to_4.{axis2,axis3,axis4}` checks, strict prototype/decoy separation (`p_max <= tau_95 < d_min`, `24/24` proto accept & `24/24` decoy reject), full count-to-rate conservation across Axes 1/3/4/5/`feature_matrix_audit`, and `m_preregistered == len(slot_manifest)` checks added; external attacks `A12, A17, A19, A22` + new Round-2 `A24, A28` all blocked (`rc != 0`). | **CLOSED** |
| `BLOCKER-W23P0-03` | `_scan_forbidden_measured_recursive` upgraded with word/underscore-boundary regex `_FORBIDDEN_OUTCOME_KEY_RE` across `SCOPE/summary/audit/checks`; external attacks `A13` (`delta_auc`/`p_value`) + new Round-2 `A23` (`hit_rate`/`real_mae`) all blocked (`rc != 0`). | **CLOSED** |
| `ADVISORY-W23P0-01` | Constant opening scale disclosure (`sqrt(10/20)` / `sqrt(20/35)` vs RC2.1 §3.3 `sqrt(max(p,q)/20)`, constant factors `1.414214x` / `1.750000x`, downstream `W24` rescaling guidance) recorded explicitly in `PROTOCOL.json`, `evidence/summary.json`, and `REPORT.md` and pinned in `verify_public_package`. | **CLOSED** |

### 6.3 Round-2 External Re-Sign Attack Results (`28/28` Blocked, `0` Escaped)

All 22 Round-1 attacks (`A01..A22`) plus 6 brand-new Round-2 subtle attacks (`A23..A28`) were executed independently in a clean unpacked `/tmp` copy with synchronous `REPORT.md` re-render and `ARTIFACT_MANIFEST.json` re-sign:

| Attack ID | Target & Mutation | `verify.py --public` Outcome |
|---|---|---|
| `A01..A10` | Round-1 standard CE-5 attacks (frozen pools, blind slots, denominator shrink, 2024 permission, `real_win_rate`, `m < 15`, zero-IQR list, contract bytes, bool-for-int, secret leak) | **10/10 BLOCKED (`rc != 0`)** |
| `A11` | Append `s_bend_observe` to `SCOPE.json["surviving_pools_in_scope"]` | **BLOCKED** (`SCOPE_SURVIVING_POOLS_MISMATCH`) |
| `A12` | Falsify `axis5.train_iqrs["g_norm"] = 0.0` & move to `zero_iqr_excluded_fields` | **BLOCKED** (`AXIS5_CROSS_TABLE_IQRMED_MISMATCH`) |
| `A13` | Inject `delta_auc: 0.025, p_value: 0.001` into `summary.surviving_pools.arc_observe` | **BLOCKED** (`FORBIDDEN_MEASURED_OUTCOME`) |
| `A14` | Flip `causal_and_isolation_proofs.future_tamper_probe` to `passed=False, max_abs_diff=0.5` | **BLOCKED** (`CAUSAL_PROOF_TAMPER`) |
| `A15` | Tamper `audit.json` (`all_protected_unchanged=False`, `ledger_lines=346`, `gpu_devices=1`, `unexpected_denial_count=5`) | **BLOCKED** (`AUDIT_PROTECTED_MISMATCH`, `AUDIT_BUDGET_OR_GPU_VIOLATION`, `AUDIT_GUARD_VIOLATION`) |
| `A16` | Set `synthetic_anchors_spec.strategy_research_v2_bytes_read = 4096` | **BLOCKED** (`SYNTHETIC_ANCHOR_SPEC_TAMPER`) |
| `A17` | Set decoy `accepted=24, rejected=0, rejection_rate=0.0`, `strict_proto_decoy_separation=False` | **BLOCKED** (`AXIS5_DECOY_SEPARATION_MISMATCH`) |
| `A18` | Set `verdict_split.next_authority="AUTO_START_W23_P1"`, `scientific_verdict="PROMOTED"` | **BLOCKED** (`VERDICT_SPLIT_TAMPER`) |
| `A19` | Set `m_preregistered = 16` (+ `SE_max(16)`) while keeping 15 slots in `slot_manifest` | **BLOCKED** (`M_PREREGISTERED_INVALID`) |
| `A20` | Set `checks.json` `all_passed=False`, `tamper_summary.passed=0` | **BLOCKED** (`CHECKS_JSON_FAILURE`) |
| `A21` | Corrupt `SCOPE.contracts.REV1_1_sha256` & set `cutoff_shanghai_sec=1735689600`, `pure_ohlc_only=False` | **BLOCKED** (`SCOPE_CONTRACT_HASH_MISMATCH`, `SCOPE_INPUT_DOMAIN_MISMATCH`) |
| `A22` | Tamper `axis1.t0_order_rates.full_aligned = 0.99` | **BLOCKED** (`AXIS1_RATE_MISMATCH`) |
| `A23` | *(New Round-2)* Inject `hit_rate: 0.61, real_mae: 0.35` into `sprint_observe` | **BLOCKED** (`FORBIDDEN_MEASURED_OUTCOME`) |
| `A24` | *(New Round-2)* Tamper `axis5.train_iqrs["half_diff_g_norm"] = 9.99` (contradicting `axis4`) | **BLOCKED** (`AXIS5_CROSS_TABLE_IQRMED_MISMATCH`) |
| `A25` | *(New Round-2)* Set `audit.private_commitments.arc_observe_features_p0_jsonl_gz.future_outcome_columns = 1` | **BLOCKED** (`AUDIT_PRIVATE_COMMITMENT_MISMATCH`) |
| `A26` | *(New Round-2)* Corrupt `SCOPE.actual_parent_sha` | **BLOCKED** (`SCOPE_GOVERNANCE_MISMATCH`) |
| `A27` | *(New Round-2)* Set `cal_rev1_wiring_contract.real_data_used=True, science_tickets_consumed=1` | **BLOCKED** (`CAL_WIRING_CONTRACT_MISMATCH`) |
| `A28` | *(New Round-2)* Tamper `axis4.pairwise_chronology.pair_expand_vs_touch_fm.rates.A_BEFORE_B = 0.999` | **BLOCKED** (`AXIS4_CONSERVATION_MISMATCH`) |

### 6.4 Round-2 Private Oracle, Protected Zones, Dual Blank Replay & Privacy Summary

- **Private `.jsonl.gz` & Oracle Zero-Drift**: `arc_observe_features_p0.jsonl.gz` (`4939` rows, `45217529aea97c04...`) and `sprint_observe_features_p0.jsonl.gz` (`5391` rows, `8dd7385a789b2e96...`) unchanged and matched 100%; independent oracle recomputation of `evidence/summary.json` confirmed `max_abs_err = 2.515e-12` (0 drift).
- **Protected Zones**: `runs/evolution_ledger.jsonl` (`345` lines, `00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91`, `0` science tickets), `e08_backtest/core_v1/FROZEN.sha256` (`11/11` OK), `NOW.md` & `work/evo_w23_census_v1/` git-clean.
- **Dual Blank Offline Replay**: Unpacked `W23-P0_REVIEW.zip` into shallow `/tmp/w23p0_rt2_a_<pid>` and nested `/tmp/w23p0_rt2_b_<pid>/nested` (cleaned immediately after test):
  - `python3 -I -B verify.py --public` (double-run deterministic `True`, `guard_repo_is_none = True`, `11/11` sentinels, `10/10` synthetic checks): **100% identical PASS** in both directories.
  - `python3 -I -B verify.py --tamper-test`: **`34/34` PASS**, 100% identical in both directories.
  - `python3 -I -B -m unittest discover -s tests -v`: **`10/10` OK** in both directories.
- **Whitelist & Privacy**: `scripts/check_d121_public_whitelist.py` passed on all public/external/ZIP files; `0` host paths, `0` secrets, `0` emails, `0` symlinks, `0` `__pycache__`/`.pyc`, `0` `/tmp` leftovers.

### 6.5 Final Round-2 Verdict

- **Final Independent Red-Team Verdict**: **`REDTEAM_PASS`**
- **Open BLOCKERs**: `0` | **Open ADVISORies**: `0`
- **Authority Boundary**: Zero builder files modified, `REDTEAM_PRIOR_SEAL.json` untouched, zero `DELIVERY.json` created, zero `git` write operations executed. **`NEXT_NONE`**.
