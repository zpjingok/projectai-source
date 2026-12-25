# Independent Local Red-Team Audit — D13-FSM-EXT-BLIND-01 (V1.1)

## 1. Verdict & Audit Scope
- **Verdict**: `PASS` (independent local audit of card artifacts inside `work/evo_d13_fsm_ext_blind_v1/`).
- **Authorized Read Scope**: Strictly files inside `work/evo_d13_fsm_ext_blind_v1/` (`SCOPE.json`, `REPORT.md`, `commands.txt`, `verify.py`, `contract/*.json`, `evidence/*.json`, `src/**/*.py`, `tests/*.py`, `ARTIFACT_MANIFEST.json`, `DELIVERY.json`, `D13-FSM-EXT-BLIND-01_REVIEW.zip`, and `private_local/ext_tables/*.parquet`).
- **Explicit Non-Claimed Upstream Scope**: Upstream directories (`work/evo_d13_fsm_core_s_blind_v1/`, `market-data/`, `quant_lib/`, `handoff/`, `runs/`, `research_audit/`, `triage_*`) were **NOT** read. This audit does **NOT** claim upstream file verification or upstream full recomputation.
- **Methodology**: Standalone `.venv/bin/python3 -B` audit script without importing card calculation modules, plus 1 isolated full re-sign semantic tamper test.

## 2. Prior Seal & Post-Audit Zero-Drift Check
- **Prior Seal File**: `private_local/REDTEAM_PRIOR_SEAL.json` (generated before inspecting any card file).
- **Prior Seal SHA-256**: `fc4dcee09c24149a2d7675b4ccb85ba8f0c606912409581c7d65df832cda29db` (`55` sealed files).
- **Post-Audit Drift**: `0 / 55` sealed files changed (all `55` SHA-256 hashes identical before and after audit); `private_local/tmp/audit_redteam_tmp/` deleted; `0` `__pycache__` artifacts created.

## 3. Independent Audit of the 5 New Parquet Tables
- **Inventory & Reconciliation**: Strictly `5` `.parquet` files in `private_local/ext_tables/`; SHA-256, byte sizes, row/column counts, and schemas match `evidence/primary_key_reconciliation.json` and `contract/EXT_TABLE_SCHEMAS.json` (`5/5`).
- **Cutoff & Hygiene**: `0` timestamps `>= 1577836800` across all 8 timestamp columns (`max_ts = 1577804400`); `0` forbidden columns (`real_y`, `future_*`, `volume`, `open_interest`, `first_passage`); `0` non-finite non-null floats; identical `91,024` unique `(symbol, contract_id, bar_idx_in_segment)` keys across all 4 bar tables; `0` orphan foreign keys in Table 5.
- **Table 1 (`ma_deduction_projection_v1.parquet`, `91,024 x 148`, `sha12=0345243b47bc`)**:
  - `MA3 x k5`: `0` non-null values, `91,024 / 91,024` `UNKNOWN_K_GT_P`; `MA3 x k3`: `90,498` `VALID_FULL_REPLACEMENT_BOUNDARY` + `526` `UNKNOWN_INSUFFICIENT_WARMUP`.
  - `rollout_eligible_count_k5` max = `10` (`<= 10`); `rollout_directional_share_k{1,3,5}` max error vs `dir/elig` = `0.000e+00` (`<= 1e-12`); `0` status/null mismatches across 33 slots; `0` materialized Gaussian columns.
- **Table 2 (`fluid_micro_derived_v1.parquet`, `91,024 x 66`, `sha12=6601f65fa87b`)**:
  - `0` violations of `dist_extreme >= dist_close >= dist_adverse` (`min_margin = 0.000e+00`); cross-MA spread of `dist_extreme - dist_adverse` max = `7.105e-15` (`<= 1e-12`).
  - `|bar_body_to_range| + upper + lower - 1.0` max error = `2.220e-16` (`<= 1e-12`); `233` `UNKNOWN_ZERO_RANGE` bars with `0` non-null CLV/body/wick leaks (`CLV` in `[0.000, 1.000]`).
  - `0` violations of `valid_pair_count == valid_ma_count*(valid_ma_count-1)//2`, bitmask, or `tau in [-1, 1]`; `0` materialized rolling-dispersion columns; all 5 session clock fields confined to `V8_AUDIT_ONLY` (`CLOCK_METADATA_ONLY`).
- **Table 3 (`price_path_extended_v1.parquet`, `91,024 x 38`, `sha12=1ae6d884a185`)**:
  - `0` MA columns; across `W in {120, 168, 300, 600}`, `0` violations of `er_w* in [0, 1]`, `mae/dd/rec >= 0`, `ret_dur_w* in [0, W-1]`, and `er == |disp|/plen` (max error `1.110e-16`); `w600` non-empty (`85,669` non-null rows).
- **Table 4 (`htf_daily_alignment_v1.parquet`, `91,024 x 43`, `sha12=f1422378e571`)**:
  - `0` violations of `htf_confirmed_at <= decision_at` and `htf_available_at <= decision_at`.
  - `1,362` `UNKNOWN_ROLLOVER_DAY` rows all have `htf_daily_valid_count == 0`, null daily MAs/ATR/alignments, and False ready masks (`0` violations).
  - `daily_ma60_ready`: `19,267` ready rows, `0` false UNKNOWN when `htf_daily_valid_count >= 61`; `daily_ma{5,10,20,60}_slope_ready` and `daily_ma{p}_ready` masks have `0` mismatches vs non-null values; `0` daily acceleration columns.
- **Table 5 (`unified_event_stream_ext_v1.parquet`, `402,834 x 25`, `sha12=3c209bfa3aac`)**:
  - `402,834` unique `event_uid`; `239,498` unique non-null `source_event_uid` under `CORE_V1_COMPAT`.
  - `WEAKEN_START` origin breakdown: `73 INITIAL_OBSERVATION`, `41 OBSERVED_TRANSITION` (`114` total).
  - `0` violations of `event_time <= observed_at <= confirmed_at <= available_at`; `0` materialized `ACCELERATION_SIGN_CHANGE` (L03); all `70,136` multi-event bars (`400,969` rows) carry `"same_bar_order":"UNRESOLVED"` (`0` violations).

## 4. Contracts, Interface V2, Code Budget & Packaging
- **FOUNDATION_REGISTRY.json**: `17` modules, max `17 <= 20` fields/module, strict 4 `semantic_layer` enum; all 5 new module `table_sha256` and `implementation_sha256` match disk.
- **DISCOVERY_INTERFACE_V2.json**: `584` fields strictly within `V0..V8` (`V0=84, V1=104, V2=122, V3=110, V4=8, V5=12, V6=108, V7=2, V8=34`); `default_autonomous_views = V0..V5` with `0` non-primitive/non-ALLOWED fields; `unregistered_field_policy = REJECT`; `upstream_v1_unmodified = true`; `0` `ALLOWED` leaks in `V8_AUDIT_ONLY`.
- **Code Budget**: Independent count `21` `.py` files, `8,425 <= 11,842` physical lines (exact match to `evidence/code_budget.json`); registry/routing prod SLOC ratio `0.189357 <= 0.25` (independent non-comment ratio `0.189112 <= 0.25`).
- **Public Bundle**: `ARTIFACT_MANIFEST.json`, `D13-FSM-EXT-BLIND-01_REVIEW.zip`, and `DELIVERY.json` hashes verified; `0` private/Parquet files in manifest or ZIP; `0` host-path leaks.

## 5. Independent Full Re-Sign Semantic Tamper Check
- **Isolated Copy**: Public files copied to `private_local/tmp/audit_redteam_tmp/`; untampered baseline exited `0` under `/usr/bin/python3 -I -B verify.py --public --allow-pending-audit`.
- **Tamper Applied**: Reassigned `is_night_session` from `V8_AUDIT_ONLY` to `V5_MARKET_PRIMITIVES` (`ALLOWED`, updated view counts) in `contract/DISCOVERY_INTERFACE_V2.json` and validly re-signed `ARTIFACT_MANIFEST.json`, `D13-FSM-EXT-BLIND-01_REVIEW.zip`, and `DELIVERY.json`.
- **Observed Result**: Verifier exited non-zero (`rc=1`) with exact semantic rejection `AssertionError: CLOCK_METADATA_ESCAPED_V8:is_night_session`. Temporary directory removed and verified absent.
