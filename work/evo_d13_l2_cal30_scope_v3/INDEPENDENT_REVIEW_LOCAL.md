# D13-L2-CAL30-03-SCOPE (V1.0) — Independent Local Quantitative Audit

LOCAL_AUDIT_VERDICT: PASS

- Audit Mode: Strictly read-only, zero-shared-code pure-stdlib recomputation (zero imports from `work/evo_d13_l2_cal30_scope_v3/src/`, zero disk writes, zero cross-card `private_local/` reads).
- Target Workspace: `work/evo_d13_l2_cal30_scope_v3/` (parent `cfaf055de876`, protocol `a32b9e7c2c14`, seed namespace `LC5-D13-L2-CAL30-V3-SCOPE`).
- Audit Window: Prior seal `2026-12-22T04:52:23Z` <= first slot `2026-12-22T05:03:43Z` <= first opened `2026-12-22T05:24:45Z`.

## 1. Hypothesis Matrix (RT-01..RT-05)

| ID | Scope | Measured Audit Evidence | Verdict |
|---|---|---|---|
| `RT-01` | Prior seal & 5-slot FormalLockStore | Seal body `de924f1e0b9c` exact; 5/5 slots (`14,000` reps), chain `717308b85b15`, head `df874c0a4b3f`, 9/9 sections exact | **PASS** |
| `RT-02` | 14,000 per-replicate JSONL conservation | 5/5 files streamed (`14,000` rows); raw SHA-256 = digest exact; all integer counts exact; float max diff `4.95e-09` | **PASS** |
| `RT-03` | Seed isolation & zero collision | `71,960` consumed = `71,960` unique `u64`, set SHA `aabca76b581b`; internal=0, inter(V1/V2/W23)=0/0/0 | **PASS** |
| `RT-04` | Blind `real_y=0`, protected files & Tier-L | Live `NOW.md` `c3c0d527c602`, ledger `00ce1ee77e23`, addendum `40f61cc11bc8`, HEAD exact; `real_y=0`, 4/4 sentinels, Tier-L OK | **PASS** |
| `RT-05` | Bottom-up Wilson, drift, long-block & locks | `4,861` PASS / `4,860` HOLD exact; all 5d/10d/30d safety & P01/P06/drift gates PASS; G2 & downstream locks intact | **PASS** |

## 2. RT-01 — Prior Seal & 5-Slot FormalLockStore Verification

- Canonical 12-decimal `ROUND_HALF_EVEN` JSON SHA-256 of `work/evo_d13_l2_cal30_scope_v3/REDTEAM_PRIOR_SEAL.json` body recomputed as `de924f1e0b9c48a4...` (exact match to `seal_body_sha256`, `evidence/formal_lock_summary.json`, `evidence/audit.json`, `DELIVERY.json`).
- `work/evo_d13_l2_cal30_scope_v3/private_local/formal_lock_store/formal_lock_chain.jsonl` (`717308b85b15...`) walked from 64-zero genesis through 5 contiguous slots (`seq=0..4`, total `14,000` reps) to head `df874c0a4b3f...`; every `lock_*.json` matches its chain entry in canonical bytes, `seed_first_hex`/`seed_last_hex` match independent derivation, and all 9 required sections in `private_local/tables/*.json` match `result_sha256` bit-for-bit:
  - `seq=0 SCOPE035:P01` (`6,000`, `05:03:43Z`): `entry=50709eb94b19`, `result=5b267f7f5840`.
  - `seq=1 SCOPE020:N10` (`2,000`, `05:08:00Z`): `entry=2905c2af461d`, `result=d6907e670b59`.
  - `seq=2 SCOPE020:N13` (`2,000`, `05:12:47Z`): `entry=1b641957130e`, `result=9143e45d8f23`.
  - `seq=3 SCOPE020:P05` (`2,000`, `05:18:07Z`): `entry=cfbc5eb96d4f`, `result=7f8a38707840`.
  - `seq=4 SCOPE020:P06` (`2,000`, `05:22:58Z`): `entry=df874c0a4b3f`, `result=47e7243b787b`.

## 3. RT-02 — 14,000 Per-Replicate JSONL Conservation

- Streamed all 5 files under `work/evo_d13_l2_cal30_scope_v3/private_local/replicate_tables/*.jsonl` (`14,000` rows); every row's `seed_binding_id`, `G0_SUPPORT` / `G0_FAIL_BY_FOLD` (recomputed directly from `TRAIN_POS_NEG_COUNTS` and `VAL_POS_NEG_COUNTS`), `slot1/slot2_g0_g7_bitmask` waterfall conservation, and private-table-to-public-evidence `calendar_5d/10d/30d` counts match exactly (0 integer discrepancies; float mean/median max abs diff `<= 4.95e-09` from 8-decimal JSON rounding).

| Cell | Rows | JSONL SHA12 | `G0=1` | Fold Fails (20..23) | Uncond Nom (S1/S2/F) | `G0=1` Joint (F/S1g1/S2g1) | `G0=1` 4-Arm Cov (5d) |
|---|---:|---|---:|---|---|---|---|
| `SCOPE035:P01` | 6000 | `717d7851aae5` | 6000 | `0/0/0/0` | `4936/5138/5654` | `5654/2691/2868` | `5807/5785/5799/5790` |
| `SCOPE020:N10` | 2000 | `5145c69fa630` | 907 | `446/340/378/313` | `1/1/2` | `1/0/0` | `889/880/885/885` |
| `SCOPE020:N13` | 2000 | `7e3b2cf97731` | 1487 | `294/83/126/83` | `8/7/14` | `11/0/0` | `1421/1432/1417/1435` |
| `SCOPE020:P05` | 2000 | `b87761171e5a` | 1565 | `298/41/76/52` | `1545/1539/1774` | `1410/712/692` | `1510/1499/1508/1506` |
| `SCOPE020:P06` | 2000 | `34cedc567cb6` | 1480 | `326/50/129/70` | `1960/1981/1998` | `1479/1408/1437` | `1429/1422/1424/1452` |

- `SCOPE035:P01` 120 micro-batches (`batch_size=50`) recounted from raw JSONL: `S1 mean/sd=0.82266667/0.05230379`, `S2 mean/sd=0.85633333/0.04766715` (exact match to `evidence/p01_independent_confirmation.json`).

## 4. RT-03 — Seed Namespace Isolation & Zero Collision

- `work/evo_d13_l2_cal30_scope_v3/private_local/seed_registry/private_seed_registry.json` raw SHA-256 `e1188aef86a5...` matches `evidence/audit.json`.
- Independently expanded all 60 registered ranges under `LC5-D13-L2-CAL30-V3-SCOPE`: `71,960` total streams (`DGP=14,000`, `ORACLE=56,000`, `BOOT=1,960`; `P01=30,840`, each `SCOPE020` cell `10,280`), `71,960` unique `u64` values, `internal_collision_count=0`, sorted `u64` SHA-256 `aabca76b581b...` (exact match to `evidence/seed_set_intersection.json`).
- Verified public `SCOPE.json` protocol hashes for V1 (`43be045cff1e`) and V2 (`0b651312f94c`) with zero cross-card `private_local/` reads; in-memory reconstructed sets yield `inter(V3, V1[144,000])=0`, `inter(V3, V2[152,000])=0`, `inter(V3, W23[320,000])=0`.

## 5. RT-04 — Blind `real_y=0`, Protected Files & Tier-L Budget

- Live Git & upstream immutability verified against disk: `HEAD=cfaf055de8765e09481fe5cf651ba0bee134f782` (branch `codex/stop-r2p1-closure-archive`); `NOW.md` `c3c0d527c602...` (`21` lines / `4,716` B); `runs/evolution_ledger.jsonl` `00ce1ee77e23...` (`345` lines); `handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md` `40f61cc11bc8...`.
- `private_local/PROTECTED_BEFORE.json == PROTECTED_AFTER.json`; all `10/10` protected files match live disk SHA-256 and byte length; working tree shows only untracked `work/evo_d13_l2_cal30_scope_v3/` plus the 2 pre-existing isolated `quant_lib/diagnostics/` triage files.
- `evidence/exposure_summary.json`: `real_y=0`, `scientific_tickets=0`, `zero_real_y_verified=True`, `4/4` guard sentinels blocked, `unexpected_denials_count=0`, all 4 forbidden read counters = `0`.
- `evidence/resource_usage.json`: all 5 BLAS thread locks = `"1"`, `gpu_devices=0`, `cpu_parallel_used=6 <= 6`, `wall=30.8573 min <= 60.0`, `cpu=2.4871 core-h <= 6.0`, `peak_rss=0.4579 GiB <= 16.0`.

## 6. RT-05 — Bottom-Up Wilson 95% CIs, Drift, Long-Block & Hard Locks

- Exact `N=6,000` Wilson 95% (`z=1.95996398454`) boundary verified: `4,861/6,000 -> LB=0.80004634 >= 0.8000 (PASS)` vs `4,860/6,000 -> LB=0.79987645 < 0.8000 (HOLD)`; coverage boundary `5,648/6,000 -> LB=0.93509995` vs `5,647/6,000 -> LB=0.93492549`.
- `SCOPE035:P01` primary `calendar_5d` power PASS: `S1=4,936/6,000` CI `[0.81279660, 0.83212383]`, `S2=5,138/6,000` CI `[0.84723018, 0.86498050]` (`calendar_10d`: `4,921/5,109` PASS/PASS; non-voting stress `calendar_30d`: `S1=4,858/6,000` LB `0.79953667` honestly disclosed as `HOLD`, `S2=5,068/6,000` PASS).
- `SCOPE020:N10` / `N13` conditional FWER in `G0=1` PASS across `5d/10d/30d` (all Wilson UB `<= 0.0650`): `N10` fam `1/907` UB `0.006219` (max arm `30/907` UB `0.046825`), `N13` fam `11/1487` (5d) / `12/1487` (10d) / `10/1487` (30d) max UB `0.014053` (max arm `21/1487` UB `0.021493`); conditional zero-arm mean/median bias `<= 0.0015`.
- All 60 cell x sync x arm `G0=1` coverage checks (`5 cells x {5d,10d,30d} x 4 arms`) PASS (`LB >= 0.9350`): global minimum `SCOPE020:N13 calendar_10d arm2 = 1,416/1,487` (`LB=0.94020113`); primary `5d` minimum `SCOPE020:N13 = 1,417/1,487` (`LB=0.94094398`).
- `SCOPE020:P06` `G0=1` conditional full `G1` power PASS: `5d` `S1=1,408/1,480` (`95.14%`, CI `[0.93917456, 0.96119118]`), `S2=1,437/1,480` (`97.09%`, CI `[0.96109435, 0.97835911]`); `10d` `1,405/1,434`; `30d` `1,399/1,425`.
- §6.4 drift envelopes PASS directly from raw JSONL `E[theta_cond|G0=1]`: `P01 Y=(0.009799, 0.010091) in [0.0085,0.0115]`, `N10 max|4-arm|=0.000100 <= 0.0015`, `N13 max|Y|=0.000685 <= 0.0015`, `P05 DESCRIPTIVE_ONLY`, `P06 Y=(0.020205, 0.020262) in [0.0170,0.0230]`.
- §7.5/§8 & hard locks verified across `SCOPE.json`, `evidence/*.json`, `DELIVERY.json`, and `D13-L2-CAL30-03-SCOPE_REVIEW.zip` (zero `private_local/` or host-path leaks): `G2_FORMAL_CALIBRATION=NOT_ESTABLISHED`, `G2_FORMAL_PROMOTION=NOT_AUTHORIZED`, `zero_extra_model_fits=True`, `BR020_P05_WEAK_POWER=DESCRIPTIVE_MDE_FLOOR`, `CAL30_V1=CALIBRATION_FAIL`, `CAL30_V2=CALIBRATION_FAIL`, `CLOSEOUT=VERIFIED_PASS`, `STEP_3A=NOT_ISSUED`, `STEP_3B=DEFERRED`, `NEXT=NONE`, `CALIBRATION_RESULT=CALIBRATION_PASS`.

## 7. Residual Adversarial Observations (Non-Blocking)

- `SCOPE035:P01` under `calendar_30d` stress yields `S1=4,858/6,000` (`LB=0.799537`, `HOLD`, 3 counts below `4,861`); this is contractually non-voting under §7.5 (long-block safety gate passed; V2 historical `30d:P01` HOLD preserved) and is disclosed without suppression.
- `DELIVERY.json` and `evidence/resource_usage.json` currently record `subagent_count=0` / `first_opened_utc=null` / `verdict=PENDING_1X1_AUDIT`, consistent with pre-recording state prior to ingesting this audit.
