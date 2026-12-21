# D13-L2-POOL30-01 Local Independent Red-Team Audit

- **Work Order**: `D13-L2-POOL30-01` (`LC5-EVO-D1.3_STEP_1B`, `V1`)
- **Upstream Foundation**: `D13-G0-BASE30-01` (`work/evo_d13_g0_base30_v1/`)
- **Verdict**: `REDTEAM_PASS` (`H1..H4` = `4/4 PASS`, zero shared `src/` imports)
- **Audit Scope**: `1 count x 1 round` independent read-only local audit of the `10` private `.parquet` tables and `BASE30` denominator bindings; full black-box tamper and cross-card L3 verification is delegated to Cloud Gemini L3.

## 1. Blind Prior Seal & Timestamp Integrity

- **Seal File**: `work/evo_d13_l2_pool30_v1/REDTEAM_PRIOR_SEAL.json`
- **Seal File SHA-256**: `2b4b7cb339bb4fae4cacaa05929ce155db550c5ffbe7a502d951832077654720`
- **Seal Body SHA-256**: `db0f9cf8ce69f667042c14d7246ffc97a5896675fee24863d1f36b655cbe28d8`
- **Chronology**: `sealed_at_utc = 2026-12-21T04:12:41Z` < `first_opened_utc = 2026-12-21T04:13:10Z` (`+29s`, `4` falsifiable hypotheses `H1..H4` sealed prior to opening any target file).

## 2. Private Parquet Integrity Table (`10/10` Tables, `D13_CANON_PARQUET_LOGICAL_V1`)

| Table (`private_local/tables/*.parquet`) | Rows | Cols | PK Dupes | Physical SHA-256 (16) | Canonical SHA-256 (16) | Match (`audit` & `summary`) |
|---|---:|---:|---:|---|---|---|
| `arm_replay_index.parquet` | `64442` | `24` | `0` | `7bd8f8160c97f70f` | `12897cebce878aff` | `PASS` |
| `blind_feature_matrix.parquet` | `64510` | `74` | `0` | `59d9d0f96a23c622` | `1ff3ef76321e4d56` | `PASS` |
| `cluster_index.parquet` | `64510` | `32` | `0` | `18c3f10d351a506f` | `854f3baf0a8ece32` | `PASS` |
| `fold_purge_index.parquet` | `64510` | `29` | `0` | `62dcda12c0861155` | `e6a5b9f9a65a9150` | `PASS` |
| `l1_equal_weight.parquet` | `64442` | `23` | `0` | `447c3e74f503f5c3` | `5047758641a6db1b` | `PASS` |
| `l4_common_age4.parquet` | `6558` | `35` | `0` | `88d5eba00010e2e4` | `b2bb305d75a171c9` | `PASS` |
| `me_l2_evidence.parquet` | `64510` | `40` | `0` | `c8011f150b1a92e5` | `494f407eba6381d5` | `PASS` |
| `observation_trace.parquet` | `64510` | `34` | `0` | `fcc7afdfdcae8d7e` | `c2a59429b2dd024a` | `PASS` |
| `subopportunity_index.parquet` | `13203` | `27` | `0` | `081a8de34859d204` | `15db2daaf9c0846a` | `PASS` |
| `wave_index.parquet` | `4780` | `37` | `0` | `a6669b12bed10978` | `48b12086cc52a48d` | `PASS` |

## 3. Independent Falsifiable Hypothesis Results (`H1..H4`)

- **`H1` (`PASS`) — Physical, Logical Canonical & Schema Commitments**:
  - `10/10` `.parquet` tables match `evidence/audit.json` and `evidence/summary.json` on physical file bytes/SHA-256, logical `D13_CANON_PARQUET_LOGICAL_V1` SHA-256 (sorted PK, `.12f` `ROUND_HALF_EVEN`, `-0.0 -> 0.000000000000`), row count, column order/dtypes, null counts, and `0` PK duplicates (`0` non-finite floats across all `10` tables; `9/9` `evidence_hashes` in `audit.json` match disk).
- **`H2` (`PASS`) — Exact `BASE30` Denominator, Pre-2024 Lock & Zero Leakage**:
  - Read-only `BASE30` verification: `decision_base.parquet` = `211602` rows (`0` PK dupes, SHA-256 match), `contract_segments.parquet` = `331` rows (SHA-256 match).
  - `64510/64510` (`100%`) `(symbol, close_ts)` in `observation_trace.parquet` exist in `BASE30` `decision_base` with `0` mismatches on `open_ts`/`available_at`/`contract_id`/`segment_id`/`d10_segment_seq`/`bar_idx_in_segment`/`year`/`fold`.
  - Pre-2024 lock: `obs_min_open_ts = 1452209400` (`all_tables_min_open_ts = 1452207600 >= 1451606400`), `max_close_ts = 1703862000 < 1704067200`, years = `2016..2023`, `0` rows `>= 2024`.
  - Zero `real_y` or future price outcome columns across all `355` columns of all `10` tables (`push_mae_atr` is strictly historical push-window `[p-8,p]` excursion; `0` ME/L3/L4/maturity/subopp-length columns in `blind_feature_matrix`).
- **`H3` (`PASS`) — Layer 1–4 Conservation, Age-4 Spacing, Feature Completeness & Weights**:
  - Exact `(sample_id, symbol, close_ts)` identity (`0` symmetric diffs) across `observation_trace`, `blind_feature_matrix`, `me_l2_evidence`, `fold_purge_index`, and `cluster_index` (`64510` rows each).
  - `l4_common_age4` (`6558` rows): `pullback_age == 4` on `6558/6558` (`min=4, max=4, non_age4=0`); per-symbol consecutive `symbol_decision_bar_idx` spacing `>= 8` on `100%` of pairs across all `10` symbols (`min_spacing = 8`, `lt8 = 0`, `ts_order_violations = 0`); `0` NaN/null across all `67` feature columns in `blind_feature_matrix` on all `6558` `l4_common_age4` rows and all `64442` `l1_equal_weight` rows (`68` missing-core rows strictly excluded from `l1_equal_weight`/`l4_common_age4`).
  - `l1_equal_weight` (`64442` rows = `arm_replay_index` = core-valid `observation_trace`): `13186` unique `subopportunity_id`, per-subopportunity weight sum `== 1.0` (`max_abs_err = 2.22e-16 <= 1e-9`, total sum = `13186.0`).
  - `subopportunity_index` (`13203` rows): `ACCEPTED_L4_COMMON_AGE4 = 6558`, `COMMON_COOLDOWN_REJECT = 1154`, `REJECT_AGE4_MISSING_CORE_FEATURE = 7` (age-4 sum `= 7719`), `REJECT_PRE_AGE4_REARMED = 4237`, `REJECT_PRE_AGE4_SEGMENT_END = 36`, `REJECT_PRE_AGE4_SEPARATED = 1211` (pre-age-4 sum `= 5484`); exact `sample_id` parity with `l4_common_age4`, `wave_index` (`4780` waves) sums (`13203` subopps, `64510` obs, `64442` valid, `6558` L4), and `0` discrepancies vs `evidence/conservation.json`.
- **`H4` (`PASS`) — Preserved `BASE30` Quiet Sentinel & Blind `fold_purge_index` Schema**:
  - `me_l2_evidence.parquet`: `base30_me_pullback_quiet_preserved == "UNKNOWN_DEFERRED_TO_STEP_1B"` on `64510/64510` (`100%`, matching `BASE30` `211602/211602`).
  - `fold_purge_index.parquet` (`29` columns): `0` OHLC/price/indicator/outcome/float columns (pure identifiers, timestamps, fold IDs, and horizon maturity flags).

## 4. Closure & Delegation

- **Final Verdict**: `REDTEAM_PASS` (local private parquet audit `1 count x 1 round` complete; no card artifacts modified outside `REDTEAM_PRIOR_SEAL.json` and `INDEPENDENT_REVIEW_LOCAL.md`; full black-box tamper & cross-card L3 adjudication delegated to Cloud Gemini L3).
