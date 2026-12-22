# D13-L2-CAL30-02 Local Independent Red-Team Audit (1x1 Read-Only)

## Audit Metadata
- **Audit UTC Timestamp**: `2026-12-22T02:40:23Z`
- **Work Order / Stage**: `D13-L2-CAL30-02` (`LC5-EVO-D1.3_STEP_2_REV1`, `V1.0`)
- **Workspace Audited**: `work/evo_d13_l2_cal30_v2/`
- **Protocol Hash**: `0b651312f94c6a2dba56da1618b43b7cc9a2787b347c30a3adfec2ecbc5b79a4`
- **Required Parent SHA / `.git/HEAD`**: `b680affc439be91589f14c59332125cd77e6ca86` (`MATCH`)
- **Prior Seal Verified**: `work/evo_d13_l2_cal30_v2/REDTEAM_PRIOR_SEAL.json` — `seal_body_sha256` independently recomputed (canonical JSON excluding `seal_body_sha256`, sorted keys, `(',', ':')`, trailing `\n`) = `ea933fd0983c31c66abaed24fa32a1330d30c1f560687b176dc74bad6f856b0f` (`MATCH`)
- **Execution Mode**: Strictly read-only, zero-write audit using Python stdlib (`-I -B`) only; zero imports from `work/evo_d13_l2_cal30_v2/src/`; zero files created, modified, touched, or deleted.

## Falsifiable Hypothesis Summary (`RT-01` .. `RT-05`)

| ID | Target Scope | Independently Verified Counts & Cryptographic Checks | Verdict |
| :--- | :--- | :--- | :--- |
| **RT-01** | `FormalLockStore` chain & lock files | 76 entries (`seq` 0..75; 76 unique `slot_key`s: 27 `FORMAL` + 27 `CONFIRM_5D` + 11 `BR020` + 11 `BR050`; 152,000 reps); unbroken `prev_entry_sha256` from `0`x64; 76/76 recomputed `entry_sha256` & `lock_*.json` match; `head_entry_sha256` = `a15e3a1cf9d53e80ca18ceb1c5998f6b29b3ff5d0b02c009449e9cb1fff8567e` matches `evidence/confirmation.json` & `evidence/audit.json` | **PASS** |
| **RT-02** | 76 private formal slots vs public evidence | 76 files in `private_local/tables/formal_slots/` (2,000 reps each, 152,000 total); 76/76 recomputed `result_sha256` match slot files & lock chain; 174/174 scheme-slot dicts exact-match `evidence/wilson_results.json` & `evidence/confirmation.json` (max Wilson 95% CI diff `5.0e-9`); 174/174 bottom-up recomputed `eval` verdicts match (`CALIBRATION_FAIL`) | **PASS** |
| **RT-03** | Seed registry & zero-collision proof | Exclusive namespace `LC5-D13-L2-CAL30-V2` bound to `protocol_hash`; 41,075 ranges -> 962,172 streams (960,172 unique u64s; 26,108 shared / 936,064 non-shared; 12 active domains); recomputed `v2_u64_set_sha256` = `9ac3d40c25e94ec7b5d23d710f9a172395f0e407cf80a8645c8acc2cd783bbd0` (`MATCH`); collisions: V1 (206,204 u64s) = 0, W23-P1 envelope (320,000 u64s) = 0, unregistered internal = 0 | **PASS** |
| **RT-04** | Exposure, BLAS/GPU locks & protected objects | `EXPOSURE.json` == `evidence/exposure_summary.json` (10/10 forbidden read counters = 0, `gpu_devices = 0`, `sentinel_denials_verified = 4`, `upstream_pool30_parquets_read_only = 10`); 5/5 BLAS locks = `"1"` (`max_workers = 6`); `PROTECTED_BEFORE` == `PROTECTED_AFTER`; live re-hash 0 drift on 16/16 protected files, 11/11 `e08_backtest/core_v1` files, 8/8 protected trees, and 10/10 POOL30 Parquets | **PASS** |
| **RT-05** | Honest attempt ledger & downstream locks | `ATTEMPT_LEDGER.jsonl` preserves all 18 sequential entries (`seq` 0..17, monotonic UTC) matching `evidence/audit.json`, including `seq=3` (`STAGE_B_PARITY_STRESS=FAIL`), `seq=9` (`STAGE_C=HOLD_STAGE_C`), and `seq=17` (`PIPELINE_COMPLETE=CALIBRATION_FAIL`); 27/27 `evidence_hashes` match disk; `evidence/summary.json` & `SCOPE.json` lock `real_y=0`, `scientific_tickets=0`, `step_3=NOT_ISSUED`, `w23_p2=HARD_BLOCKED`, `next=NONE` | **PASS** |

## Independent Verification Details

### RT-01: Formal Lock Chain (`work/evo_d13_l2_cal30_v2/private_local/formal_lock_store/`)
- Verified 76 append-only records with monotonic `sealed_at_utc` (`2026-12-21T22:09:53Z` through `2026-12-22T02:29:22Z`), 0 `protocol_hash` mismatches, and 76/76 exact JSON equality against individual `lock_<DOMAIN>__<ENV>.json` files (`CONFIRM_5D` entries map to `slot_key=CONFIRM:<ENV>` and `lock_CONFIRM__<ENV>.json`).

### RT-02: Formal Slot Integrity (`work/evo_d13_l2_cal30_v2/private_local/tables/formal_slots/`)
- Recomputed `result_sha256` over `{"by_sync", "cluster_attr", "var_decomp"}` for all 76 slot files (0 diffs vs stored field and lock chain).
- Independently re-evaluated all 174 scheme-slot records (81 `FORMAL` + 27 `CONFIRM_5D` + 33 `BR020` + 33 `BR050`) directly from raw counts (`FWER <= 126`, 4-arm conditional coverage `>= 1874`, power `>= 1636` PASS / `>= 1565` HOLD / `<= 1564` FAIL, and zero-bias bounds).
- Under selected `calendar_5d`: `FORMAL` = 27/27 `PASS` (min conditional coverage `1887/2000`; `calendar_10d` `FORMAL:P04` = `HOLD`), `CONFIRM_5D` = 26 `PASS` + 1 `HOLD` (`CONFIRM:P01`: `s1=1625, s2=1720`), `BR020` = 8 `PASS` + 1 `HOLD` (`BR020:P05`: `s1=1581, s2=1585`) + 2 `FAIL` (`BR020:P01`: `s1=1408, s2=1486`; `BR020:P06`: `s1=1376, s2=1417`), `BR050` = 11/11 `PASS` -> deterministic `CALIBRATION_FAIL` matching `evidence/summary.json`.

### RT-03: Seed Registry & Collision Audit (`private_local/seed_registry/consumed_seeds_v2.json`)
- Independently enumerated all 962,172 9-tuple SHA-256 preimages across 12 active domains (`BR020=25080`, `BR050=25080`, `CONDITIONAL_ORACLE=664880`, `CONDITIONAL_ORACLE_REF=1100`, `CONFIRM_5D=59600`, `DEV=16120`, `DEV_MDE=2280`, `DGP_FIT=23700`, `DGP_VALIDATE=73040`, `EQUAL_PARAMETER_DRIFT=11000`, `FORMAL=59600`, `PARITY=692`), matching `evidence/seed_set_intersection.json`.
- The exact 2,000-stream delta between `total_consumed_streams` (962,172) and `unique_u64_streams` (960,172) is exclusively preregistered Stage C `DGP_VALIDATE` reuse (`is_shared=true`) for `P01_MDE0150` (1,000) and `P05_MDE0150` (1,000); unregistered internal collisions = 0.

### RT-04: Exposure, Runtime Locks & Live Protected Hashing
- Live disk SHA-256 checks returned 0 drift across all 16 protected files (`NOW.md` 21 lines / 4,716 bytes, `runs/evolution_ledger.jsonl` 345 lines / `00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91`, `handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md`, `work/evo_d13_l2_pool30_v1/DELIVERY.json`, etc.) and 11/11 `e08_backtest/core_v1` frozen files.
- All 8 protected trees (`handoff`, `knowledge`, `research_audit`, `scripts`, `shotcut`, `work/evo_d13_g0_base30_v1`, `work/evo_d13_l2_cal30_v1`, `work/evo_d13_l2_pool30_v1`) matched exact file counts, total bytes, and UTF-8 canonical `tree_sha256` (excluding `__pycache__`).
- All 10 live Parquet files in `work/evo_d13_l2_pool30_v1/private_local/tables/` matched `physical_file_sha256` in both `evidence/upstream_pool30_hashes.json` and `work/evo_d13_l2_pool30_v1/evidence/audit.json` (0 diffs).

### RT-05: Attempt Ledger & Downstream Gate Locks
- All 28 JSON files in `work/evo_d13_l2_cal30_v2/evidence/` accounted for; 27/27 non-self files match `evidence/audit.json` `evidence_hashes` (0 diffs); all 10 `not_measured_fields` in `evidence/summary.json` remain `NOT_MEASURED`.

## Discrepancies, Non-Blocking Observations & Scope Limitations
- **Falsifying discrepancies**: None (`0/5` falsification conditions triggered).
- **Non-blocking observation 1 (status-line slicing defect in snapshot helper)**: `private_local/PROTECTED_BEFORE.json`, `PROTECTED_AFTER.json`, `evidence/protected_snapshot.json`, and `evidence/audit.json` record `"uant_lib/diagnostics/triage_samples_pool.json"` (missing leading `q`) in `pre_existing_unprotected_isolated_paths`, caused by `.strip()` on `git status --short` output prior to `ln[3:]` slicing in `work/evo_d13_l2_cal30_v2/src/protected_snapshot.py`. No protected file or tree was affected (verified independently via live SHA-256).
- **Non-blocking observation 2 (`N05B` lock-header seed metadata)**: For the 2 non-E2E engine-boundary slots (`FORMAL:N05B`, `CONFIRM:N05B`), `formal_lock_chain.jsonl` stamps `seed_first_hex`/`seed_last_hex` with `stream_type=DGP`, whereas `consumed_seeds_v2.json` logs the actually consumed `N05B_BATCH` (40 chunks) + `BOOT` streams. All 74 E2E slots' `seed_first_hex`/`seed_last_hex` u64s appear verbatim in `consumed_seeds_v2.json`, with 0 collisions.
- **Scope limitations**: Under isolation rules, W23-P1 private lock/internal substreams were not read (disjointness relies on the 320,000-seed public envelope plus exact SHA-256 namespace preimage separation); upstream POOL30 Parquet verification covered live `physical_file_sha256` (10/10 exact match), while logical Parquet re-hashing and cloud L3 review remain outside this stdlib-only local pass.

## Overall Verdict
`LOCAL_INDEPENDENT_AUDIT = PASS`
