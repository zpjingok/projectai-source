# Independent Local Red-Team Review — `D13-L2-CAL30-01`

## 1. Prior Seal & Audit Metadata

- **Work Order**: `D13-L2-CAL30-01` (`work/evo_d13_l2_cal30_v1/`)
- **Auditor Role**: `LOCAL_INDEPENDENT_REDTEAM_1X1` (zero shared code; isolated `python3 -I -B`, zero imports from `src/`)
- **`sealed_at_utc`**: `2026-12-21T14:52:32Z`
- **`first_opened_utc`**: `2026-12-21T14:52:49Z` (`+17.97s`, strictly `> sealed_at_utc`)
- **`seal_body_sha256`**: `6479340567ef446616fc7570ca461c2873026027fc0530facf707daa34201185`
- **`protocol_hash` verified**: `43be045cff1efc751d5e1767eba02ed6bf62ccf803e48a1cf14cc63374ab338f`
- **`head_entry_sha256` verified**: `a8fedbc50ed4db8135e33df6077c01a2445f3918ff0466f55d4829cd20ac9553`

## 2. Falsifiable Hypotheses (`H1..H5`) Verification Summary

| ID | Verification Scope | Independently Measured Evidence | Verdict |
|---|---|---|---|
| **H1** | Formal lock hash-chain & confirmation binding | `72/72` locked slots (`25` FORMAL + `25` CONFIRM_PRIMARY + `11` BR020 + `11` BR050), `0` dup `slot_key`, `0` prev-link/seq errors, `72/72` recomputed `entry_sha256` & `lock_*.json` exact matches, `head_entry_sha256` matches `confirmation.json` & `audit.json` | **PASS** |
| **H2** | Private simulation JSONs vs public evidence | `72/72` files (`n_replicates == 2000`, `144,000` locked reps), `0` count/record diffs across `166` sync records (`141` `wilson_results.json` + `25` `confirmation.json`), `72/72` recomputed `result_sha256` exact matches vs chain, `25/25` waterfall & cluster-attribution parity | **PASS** |
| **H3** | Zero-shared-code Wilson 95% (`z=1.95996398454`) & verdicts | `996/996` Wilson CIs recomputed (`max_abs_diff = 0.00e+00` at 8dp), N=2000 cutoffs (`126/174`, `1874/1826`, `1636/1564`) exact, `0/166` verdict mismatches under `FAIL > HOLD > PASS` (`formal.5d`: `18P/1H/6F`, `confirm.5d`: `18P/1H/6F`, `br020/050.5d`: `7P/0H/4F`); global `CALIBRATION_FAIL` & `w23_p2=HARD_BLOCKED` exact | **PASS** |
| **H4** | Seed orthogonality, zero real-data & protected snapshots | `0` internal / `0` `W23-P1` collisions across `8`-domain `10,000`-seed grid and all `144,000` locked seeds (`72/72` `seed_first_hex`/`seed_last_hex` match `stream_tag=MAIN`); `real_y=0`, `scientific_tickets=0`, `runs/evolution_ledger.jsonl` = `345` lines (SHA exact), `0` forbidden reads, `0` unexpected denials; `PROTECTED_BEFORE` vs `PROTECTED_AFTER` vs live disk `0` drift (`11` files, `12` trees, `11/11` `core_v1_frozen`) | **PASS** |
| **H5** | Public surface, zip hygiene, budget caps & git boundary | Public tree (`41` files excl. zip) & `D13-L2-CAL30-01_REVIEW.zip` (`40/40` byte-identical to disk): `0` `.parquet/.npz/.pkl`, `0` `private_local/` members, `0` host user paths/usernames; `ARTIFACT_MANIFEST.json` (`39/39`) & `audit.json` `evidence_hashes` (`10/10`) match disk; `1x1` subagent caps & Tier-L caps satisfied (`40.1948` core-h, `401.9476` wall min, `0.549` GiB, `0` GPU); `0` git changes outside card | **PASS** |

## 3. Non-Blocking Technical Observations

1. **`N05B` coverage arm selection**: On `N05B` (`bias_mode = X_ZERO_ONLY`), `coverage_min_arm_count` takes `min(arm0, arm2)` (`X` boundary arms) rather than `min(4arm)`. In `confirm_primary_5d`, `coverage_counts_4arm = [1901, 1891, 1892, 1903]` yields `1892` vs 4-arm minimum `1891`; both exceed `coverage_pass_min = 1874` (`PASS`), so verdict impact is `0`.
2. **OS runtime constant in `src/guard.py`**: Lines 76–77 allow standard system timezone read paths (`/var/db/timezone`, `/private/var/db/timezone`); zero host user directories or usernames appear anywhere in public files or the review zip.

## 4. Final Local Audit Conclusion & Offline Unverified Scope

- **Local Independent Red-Team Verdict**: **`LOCAL_AUDIT_PASS`**
- **Engineering & Calibration Binding Confirmed**: The card validly proves `CALIBRATION_FAIL` (`6` FAIL + `1` HOLD on both `formal.calendar_5d` and `confirm_primary_5d`, plus `4` FAIL on both `BASE_RATE_020` and `BASE_RATE_050`), keeping `w23_p2 = HARD_BLOCKED`, `step_3 = NOT_ISSUED`, and `real_y = 0`.
- **Offline Unverified Scope**:
  1. Re-executing the `144,000` Monte Carlo replicates (`~40.2` CPU core-hours) from raw upstream `POOL30` parquets was not re-run; integrity is bound through `FormalLockStore` hash chaining (`entry_sha256` / `result_sha256`), `INPUT_MANIFEST.json`, and `seed_first_hex`/`seed_last_hex` verification.
  2. External cloud L3 verification on the final pushed GitHub commit remains outside local scope.
