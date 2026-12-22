# INDEPENDENT_REVIEW_LOCAL — D13-NATURAL-WAVE-ATLAS-1617-01

## 1. Audit Scope & Overall Audit Verdict

- **Work Order**: `D13-NATURAL-WAVE-ATLAS-1617-01` (`V1.0`, `DESCRIPTIVE_DISCOVERY`)
- **Work Directory Audited**: `work/evo_d13_natural_wave_atlas_1617_v1/`
- **Authoritative Spec**: `handoff/lifecycle_to_batch5_20261216/D13-NATURAL-WAVE-ATLAS-1617-01_V1.0_ANTIGRAVITY.md` (§0–§12)
- **Git Baseline Verified**: Branch `codex/stop-r2p1-closure-archive`, `HEAD = faf5b52e405d1a445818ac98331ab7592252435b`, `1e6bb6c5` verified as ancestor (`True`).
- **Audit Execution Mode**: Strictly read-only inspection of source code, tests, evidence JSONs, private parquets, reports, manifests, and `D13-NATURAL-WAVE-ATLAS-1617-01_REVIEW.zip`. Zero files created, modified, or deleted; zero reads of 2018+ data or the 5 transfer symbols.
- **Overall Audit Verdict**: **`PASS_WITH_DEFECTS_TO_FIX`**
  - All core mathematical, time-lock, data-isolation, brute-force parity, benchmark recall, false-ID, clustering stability, Legacy R2 parity, and verdict-honesty checks **PASS** independently.
  - **1 `[BLOCKING DEFECT]`** prevents immediate commit: `evidence/verify_report.json` on disk (`manifest_files_verified = 34`, SHA256 `145d3c10...`) mismatches `ARTIFACT_MANIFEST.json` and `D13-NATURAL-WAVE-ATLAS-1617-01_REVIEW.zip` (`manifest_files_verified = 33`, SHA256 `02139904...`), causing `verify.py` to fail with `AssertionError: Manifest SHA256 mismatch on evidence/verify_report.json`. Executing the 2-pass fixed-point reseal after adding `INDEPENDENT_REVIEW_LOCAL.md` resolves this defect.

---

## 2. Section-by-Section Independent Audit Findings

### 2.1 Time-Lock, Data Isolation & Exposure Accounting (§1) — **PASS**

- **Source AST Audit (`src/*.py`)**: Zero references to `market-data` or `tq-pro-archive` in any `src/*.py` file. Only `verify.py` contains those strings inside its static assertion checker. All OHLC inputs are read exclusively from approved upstream 2016–2017 tables (`work/evo_d13_l_combo_movie_scan_1617_v1/private_local/bars_{5m,15m,30m,60m}_1617.parquet`) and pushdown-filtered `< 1514764800` core 30m audit tables (`work/evo_d13_fsm_core_s_blind_v1/private_local/pre20_snapshot/{observed_bars,me_raw_metrics}.parquet`, `static_cost_table_d10.json`). All 7 input SHA256 hashes in `private_local/INPUT_MANIFEST.json` match disk exactly.
- **Core 30m Pushdown Audit**: Independent filtered read (`close_ts < 1514764800`) confirmed `observed_bars.parquet` (`68437` rows) and `me_raw_metrics.parquet` (`40047` rows) contain `max_ts = 1514559600` (CST, equal to `1514530800` UTC = `2017-12-29 07:00:00 UTC`), exclusively the 6 active D10 symbols, and `0` forbidden transfer symbols.
- **All 6 Private Parquets Audited**:
  - `private_local/natural_waves.parquet`: `156342` rows, `32` cols; exact 6 symbols (`CZCE.OI, DCE.jm, DCE.p, SHFE.ni, SHFE.ru, SHFE.sn`); `0` forbidden symbols; all timestamps strictly in `[1451917200, 1514530800]` (`>= 1451606400` and `< 1514764800`, sentinel `-1` only for right-censored `end_confirmed_ts`/`available_at`); `0` NaN, `0` inf.
  - `private_local/wave_relations.parquet`: `156342` rows, `14` cols; exact 6 symbols; `0` inf; `7049` null `parent_wave_id` entries match `NO_PARENT (6524) + UNRESOLVED (525) = 7049` exactly.
  - `private_local/wave_descriptors.parquet`: `156342` rows, `59` cols; exact 6 symbols; `0` inf; NaN counts strictly confined to defined structurally inapplicable fields (`42071` on 3-segment speed/volatility fields == exact count of `duration_bars < 3`; `130035` on pullback summary fields == exact count of `W1-S (87591)` plus waves with `0` internal pullbacks; `22265` on `half_efficiency_ratio` for `duration_bars < 2` or zero first-half efficiency). `W1-S` sets `pullback_scope_status = "NOT_APPLICABLE"` on all `87591` rows.
  - `private_local/wave_cluster_membership.parquet`: `156342` rows, `15` cols; exact 6 symbols; `0` NaN, `0` inf.
  - `private_local/independent_reference_moves.parquet`: `5099` rows, `39` cols; exact 6 symbols; `start_ts` in `[1451920500, 1514528400]`, `end_ts` in `[1451955900, 1514530800]`; `0` NaN, `0` inf.
  - `private_local/legacy_r2_comparison.parquet`: `9672` rows, `26` cols; exact 6 symbols; `0` inf; `158` NaNs in `{mfe64_at_a, mae64_at_a, net64_at_a}` match `142 (ge_4_atr) + 16 (ge_8_atr) = 158` R2 boundary-censored waves exactly.
- **5m Zero-ATR Split Conservation**: Verified `9` consecutive active 5m bars (`CZCE.OI701|2016-07-13|2016-11-25`) have `atr60 == 0.0`, cleanly splitting `42` active segments into `43` continuous observation runs without interpolation or cross-gap bridging.
- **Exposure Honesty**: Both `private_local/EXPOSURE.json` and `evidence/exposure_audit.json` explicitly set `real_y_zero_claim = false`, `posthoc_future_price_exposed_2016_2017 = true`, `val_2018_2019_rows_read = 0`, `outer_2020_2026_rows_read = 0`, `transfer_symbols_5_rows_read = 0`, `outer_tickets_new = 0`, `gpu_hours = 0`, `manual_chart_review_count = 0`, and `max_close_ts_utc_across_all_tfs = 1514530800 < 1514764800`.

### 2.2 W1 Math, Synthetic Ground Truth & Brute-Force Independence (§3, §8.1, §8.2) — **PASS**

- **Brute-Force Independence (`src/w1_bruteforce.py`)**: AST inspection confirms imports are strictly `annotations`, `typing`, and `numpy`; zero imports from `src/w1_dc.py` and zero shared state-machine code. `brute_force_scan_dc` recomputes extremes from scratch over explicit slices `c_int[:t]` and `c_int[anchor + 1 : t + 1]`, and `brute_force_max_dd_atr` scans pairwise `i <= j` independently.
- **Synthetic Suite Independence (`src/synthetic_suite.py`)**: Ground truth across all `16` classes × `20` instances (`320` total) is constructed analytically (`exp_t_init`, `_first_ge_idx`, exact pivot indices, analytical `MaxDD`, `ER`, `gap_contribution`, speed monotonicity, exact `theta * V - 1 tick` right-censoring boundary) prior to invoking `extract_dc_waves_exact` and `brute_force_scan_dc`. Zero circularity.
- **Independent Global & Ad-Hoc Real-Segment Checks**:
  - Across all `156342` extracted waves in `private_local/natural_waves.parquet`:
    - `start_extreme_at <= start_confirmed_at` and `start_extreme_ts <= start_confirmed_ts`: `0` violations.
    - `end_extreme_at <= end_confirmed_at` and `end_extreme_ts <= end_confirmed_ts` (on `155666` end-confirmed waves): `0` violations.
    - `available_at >= end_confirmed_ts`: `0` violations.
    - `start_confirmed_at <= end_extreme_at`: `0` violations.
    - `duration_bars > 0` and `amplitude_atr >= scale_theta - 1e-9`: `0` violations.
    - Exact alternation & extreme/confirmation chaining across all `676` `(run_id, scale_name)` pairs: `0` errors.
    - `max |gap_contribution + intrabar_contribution - 1.0|` across all `156342` waves: `4.44e-16`.
  - Independent ad-hoc check on `16` randomly drawn real `30m` and `5m` contract segments × `4` scales (`64` runs): `0` mirror-symmetry (`c -> -c`) mismatches and `0` brute-force parity mismatches.
  - `evidence/independent_algorithm_replay.json` replayed `100%` of all `676` run-scale pairs (`156342` total waves; `154996` complete; `1346` boundary waves) with `0` discrete mismatches and `0` float mismatches (`max_amplitude_abs_diff = 7.11e-15`, `max_drawdown_abs_diff = 1.78e-15`).

### 2.3 Benchmark Recall, False-ID, Random Control, Clustering & Legacy R2 (§4–§7, §8.3–§8.5, §9) — **PASS**

- **Scale Distributions, Hierarchy & Pareto (§4.1, §5, §6)**:
  - Independent recomputation from `natural_waves.parquet`, `wave_relations.parquet`, and `wave_descriptors.parquet` produced `0` mismatches against `evidence/wave_scale_distribution.json` and `evidence/wave_hierarchy_audit.json`.
  - `within_domain_relative_quantiles_s6_2` covers all `192` `(4 TFs × 6 symbols × 2 directions × 4 scales)` cells with explicit `small_sample_flag` (`7` cells `< 30`).
  - `_pareto_mask_3d` verified independently across all `(tf, scale_name, duration_bucket)` slices: `0` exact-tie non-dominated waves dropped.
- **Benchmark Recall, Fragmentation & Merge (§8.3)**:
  - Independent recomputation from `independent_reference_moves.parquet` matched `evidence/large_move_recall.json` and `evidence/fragmentation_and_merge.json` with `0` mismatches.
  - Primary `>= 8 ATR` confirmable non-censored events (`n = 2487`): pooled single-wave recall `38.68%` (`5m = 37.68%`, `15m = 41.16%`, `30m = 38.87%`, `60m = 40.77%`), four-scale union coverage `>= 80%` at `83.96%`, fragmentation `44.07%`, over-merge `0.24%`.
  - Sensitivity check confirms verdict robustness: restricting to `right_rev >= 4 ATR` yields `39.52%` (`n = 2391`), and including boundary-censored events yields `37.49%` (`n = 2574`). `LARGE_MOVE_COVERAGE_VERDICT = NOT_ESTABLISHED` (`LARGE_MOVE_COVERAGE_NOT_ESTABLISHED`) is honestly preserved with zero post-hoc threshold tuning.
- **False-ID & Random-Path Controls (§8.4)**:
  - All 6 reverse false-ID shares (`BOTTOM_ATR_DENOMINATOR_SHARE`, `SINGLE_BAR_DOMINATED_SHARE`, `GAP_DOMINATED_SHARE`, `HIGH_DRAWDOWN_SHARE`, `DUPLICATE_WAVE_SHARE`, `UNMATCHED_WAVE_SHARE`) independently recomputed from `wave_descriptors.parquet` for `>= 4 ATR` (`31314` waves) and `>= 8 ATR` (`7807` waves) across pooled, `by_tf`, and `by_scale`: `0` mismatches, `waves_deleted_by_audit = 0`.
  - Random-path controls (`Control A` exact-vol Rademacher sign-flip, `Control B` permuted-increment + sign-flip, 5 fixed seeds) confirm real-market `>= 4 ATR` / `>= 8 ATR` wave rates are `0.84x–0.93x` of matched-volatility random walks, honestly establishing non-predictive descriptive boundaries.
- **Autonomous Two-Channel Clustering & Stability (§7, §8.5)**:
  - Code audit of `src/clustering_stability.py` confirms Channel A uses strictly 9 OHLC geometry features (`log1p_amplitude_atr`, `log1p_duration_bars`, `dd_ratio`, `efficiency_ratio`, `log1p_speed`, `new_extreme_bar_fraction`, `largest_bar_contribution`, `gap_contribution`, `prog_late_minus_early`) and Channel B uses strictly 64-point normalized trajectories (`paths64 / sqrt(64)`). None of the forbidden fields (`MA`, `S_CURVE`, `FAN`, `ME`, `ME_CODE`, `ENTRY_SIGNAL`, `PROFIT`, `PNL`, `STRATEGY_ID`, `SYMBOL`, `SYMBOL_ID`, `CALENDAR_YEAR`, `START_YEAR_UTC`) enter clustering; `symbol`, `start_year_utc`, `segment_id`, and `scale_name` are used strictly for post-hoc stability checks.
  - Independent check of `wave_cluster_membership.parquet` (`fit_pool_n = 113114`) against `evidence/cluster_stability.json` confirmed `0` mismatches across cluster sizes, medians, symbol coverage, and 2016/2017 support.
  - `NATURAL_TAXONOMY_VERDICT = CONTINUOUS_SPECTRUM` (`NO_STABLE_DISCRETE_TAXONOMY`, `stable_discrete_type_count = 0`) matches bottom-up gating logic honestly.
- **Legacy `R2_H64_WIDE` Disagreement & Attribution (§9)**:
  - Independent from-scratch recomputation directly on `bars_{5m,15m,30m,60m}_1617.parquet` (without importing `src/legacy_r2_anatomy.py`) produced exact 12-bar-deduped `R2_H64_WIDE` episode counts: `5m = 11681`, `15m = 3878`, `30m = 1945`, `60m = 1102`, total = `18606` (`0` discrepancy).
  - Independent check against `private_local/legacy_r2_comparison.parquet` confirmed `0` mismatches on `A/C` counts, clause failures, marginal overlapping counts, and exact Type-C sequential waterfall conservation (`ge_4_atr`: `2091 + 52 + 79 + 11 = 2233 = C`; `ge_8_atr`: `188 + 23 + 43 + 4 = 258 = C`).

### 2.4 Hygiene, Reports, Verifier, Manifests & Protected Baselines (§10, §11, §12) — **FAIL (1 Blocking Manifest Sync Defect)**

- **Pytest Suite**: Read-only execution of `.venv/bin/pytest -q work/evo_d13_natural_wave_atlas_1617_v1/tests/test_natural_wave_atlas.py` passed `4/4` tests in `0.93s`.
- **Verifier Checks (Read-Only Invocation)**:
  - `check_json_schemas_and_keys`: **PASS** (`17` JSON schemas verified, `0` unknown/missing/duplicate keys).
  - `check_exposure_and_time_lock`: **PASS** (`6` private parquets verified).
  - `check_bottom_up_recomputation`: **PASS** (all bottom-up verdicts and metrics match).
  - `run_10_tamper_tests`: **PASS** (`10/10` synthetic tamper injections caught).
  - `check_ast_and_hygiene`: **FAIL** due to `ARTIFACT_MANIFEST.json` SHA256 mismatch on `evidence/verify_report.json` (see Blocking Defect #1 below).
- **Required Deliverables Inventory**:
  - All `14` required JSONs present in `evidence/` (plus `verify_report.json`).
  - All `6` required parquets and `3` metadata files (`INPUT_MANIFEST.json`, `EXPOSURE.json`, `ATTEMPT_LEDGER.jsonl`) present in `private_local/`.
  - `INDEPENDENT_REVIEW_LOCAL.md` pending inclusion via final reseal (`DELIVERY.json` currently `status = "PENDING_SUBAGENT_REVIEW"`, `independent_review_included = false`).
- **Hygiene & Isolation**:
  - Image files anywhere under `work/evo_d13_natural_wave_atlas_1617_v1/`: `0`.
  - Absolute host-path leaks in public files or inside `D13-NATURAL-WAVE-ATLAS-1617-01_REVIEW.zip`: `0`.
  - Private files (`.parquet`, `.npz`, `.pkl`, `private_local/`) inside `REVIEW.zip`: `0`.
  - `scripts/check_d121_public_whitelist.py` scanner on all public card files and `REVIEW.zip`: `0` errors.
  - Protected baselines (`NOW.md`, `runs/evolution_ledger.jsonl`, `quant_lib/diagnostics/triage_samples_pool.json`) match expected SHA256 hashes identically; `git diff` on protected paths (`NOW.md`, `runs/evolution_ledger.jsonl`, `quant_lib/diagnostics/triage_samples_pool.json`, `research_audit/`, `handoff/`) is empty (`handoff/.../D13-NATURAL-WAVE-ATLAS-1617-01_V1.0_ANTIGRAVITY.md` is the untracked input work order).
- **Report-to-JSON Parity**:
  - Bit-exact comparison confirms `REPORT.md`, `NATURAL_WAVE_ATLAS.md`, and `LEGACY_R2_FAILURE_ANALYSIS.md` on disk are `100%` identical to `src/report_builder.py` rendered directly from `evidence/*.json`. All 4 verdicts (`ENGINEERING_VERDICT = PASS`, `WAVE_EXTRACTION_VERDICT = PASS`, `LARGE_MOVE_COVERAGE_VERDICT = NOT_ESTABLISHED`, `NATURAL_TAXONOMY_VERDICT = CONTINUOUS_SPECTRUM`) and all 5 immutable locks (`PREDICTIVE_EDGE = NOT_TESTED`, `TRADING_PROFITABILITY = NOT_TESTED`, `OUTER_TICKETS_NEW = 0`, `GPU_HOURS = 0`, `NEXT_RESEARCH_AUTHORIZATION = NOT_ISSUED`) are preserved verbatim.

---

## 3. Defects Found

### `[BLOCKING DEFECT]`

1. **Unsealed Fixed-Point SHA256 Mismatch on `evidence/verify_report.json` (Live `verify.py` Failure)**
   - **Location**: `work/evo_d13_natural_wave_atlas_1617_v1/evidence/verify_report.json`, `work/evo_d13_natural_wave_atlas_1617_v1/ARTIFACT_MANIFEST.json`, `work/evo_d13_natural_wave_atlas_1617_v1/D13-NATURAL-WAVE-ATLAS-1617-01_REVIEW.zip`.
   - **Evidence**:
     - Disk `evidence/verify_report.json`: SHA256 `145d3c10b7d5657d70f6b46c5baa8cad1e1c6a80fce00fe9d5761adf587a49cd` (`"manifest_files_verified": 34`).
     - `ARTIFACT_MANIFEST.json` & `D13-NATURAL-WAVE-ATLAS-1617-01_REVIEW.zip`: SHA256 `021399049b59687c3b4bbf110d46a79f3b111cf330fcc180a65c52ce31bcbb77` (`"manifest_files_verified": 33`).
     - Running `verify.py` directly on the current directory fails at `check_ast_and_hygiene` (`verify.py:424`) with `AssertionError: Manifest SHA256 mismatch on evidence/verify_report.json`.
   - **Root Cause**: After `report_builder.py` added `evidence/verify_report.json` to the manifest (`33 -> 34` files), `verify.py` ran once and overwrote `evidence/verify_report.json` with `manifest_files_verified: 34`, breaking parity with the previously sealed manifest and ZIP.
   - **Required Fix**: After saving `INDEPENDENT_REVIEW_LOCAL.md` (and applying any minor report text fixes below), run the full 2-pass fixed-point reseal in `commands.txt` step 4 (`report_builder.py --include-review` -> `verify.py` -> `report_builder.py --include-review` -> `verify.py`) and verify that: (a) the final `verify.py` exits `0`, (b) `evidence/verify_report.json` has identical SHA256 on disk, in `ARTIFACT_MANIFEST.json`, and in `D13-NATURAL-WAVE-ATLAS-1617-01_REVIEW.zip` (`manifest_files_verified == 35`), and (c) `DELIVERY.json` matches both `ARTIFACT_MANIFEST.json` and `D13-NATURAL-WAVE-ATLAS-1617-01_REVIEW.zip` SHA256 hashes with `independent_review_included = true` and `status = "READY_FOR_COMMIT"`.

### `[Non-Blocking Note]`

1. **Report Prose & Internal Cross-Reference Mismatches (`src/report_builder.py`)**:
   - `NATURAL_WAVE_ATLAS.md` §5 item 4 (`src/report_builder.py:457`) cites "第 1.5 节（对比随机路径频次）", which does not exist in `NATURAL_WAVE_ATLAS.md` (section 1 ends at `1.4`; the random-path table resides in `REPORT.md` §1.5).
   - `REPORT.md` §1.2 (`src/report_builder.py:154-164`) titles the Type-C waterfall bullet as "前三主因" ("top 3 causes") while slicing `[:4]` and rendering 4 items.
   - Both can be corrected in `src/report_builder.py` prior to the final 2-pass reseal without altering any computed evidence JSONs.
2. **D06 `pullback_recovery_rate = 100.00%` Is a Mathematical Identity**:
   - Inside any complete extreme-to-extreme wave `[A, D]`, every strictly contained counter-direction child wave terminates strictly before `D` while `X[D] >= X[cw.start]`, guaranteeing `100.00%` recovery (`21492/21492`, `12752/12752`, `5409/5409`). The non-trivial D06 recovery diagnostics are `recovery_duration_p50` and `recovery_duration_max` in `private_local/wave_descriptors.parquet`.
3. **3 Benchmark Events (`0.12%`) Labeled `FRAGMENTED` Failed Only `advance_retention >= 0.70`**:
   - In `independent_reference_moves.parquet`, `3` of `2487` confirmable `>= 8 ATR` events (`BM|5m|0001417`, `BM|5m|0002907`, `BM|5m|0002921`) achieved single-wave `cov >= 0.80` and `iou >= 0.50` but `adv_ret < 0.70` (`0.505–0.667`), causing `evaluate_recall_fragmentation_and_merge` (`src/benchmark_and_audit.py:394`) to route them to `FRAGMENTED` instead of a separate retention-miss bucket. True fragmentation remains `1093/2487 = 43.95%` (vs reported `44.07%`); recall (`38.68%`) and verdict (`NOT_ESTABLISHED`) are unaffected.
4. **Legacy R2 Sequential Waterfall Reachability**:
   - In `src/legacy_r2_anatomy.py:348-365`, the first four waterfall branches (`ENDED_EARLY` when `in_wave_adv <= 2.2`, `EARLY_MAE_EXCEEDED`, `BAR64_GIVEBACK`, `DURATION_GT_64`) exhaustively partition all `>= 4 ATR` Type-C misses, making the remaining four waterfall buckets structurally `0`. Because the required §9 marginal overlapping attribution table is also reported in full (`MULTI_PULLBACK_CONTINUATION = 83.70% / 86.05%`, `START_OFFSET_BIAS = 14.51% / 28.29%`, `VOLATILITY_SCALE_SHIFT = 2.91% / 14.34%`), no diagnostic information is lost.
5. **Channel B 64-Point Subsampling & Single-Channel `K = 3` Gate**:
   - `2535/113114` (`2.24%`, max `379` bars) of fit-pool waves have `duration_bars > 63`, so 64-point linear resampling subsamples interior bars on those waves (exact raw `duration_bars`, `amplitude_atr`, and `max_dd_atr` are retained in `private_local/wave_cluster_membership.parquet`).
   - Channel B `K = 3` passed its single-channel stability gate (`silhouette = 0.2563`, `block_resample_ari = 0.7035`, `cross_year_ari = 0.7167`, `loso_ari = 0.6701`), but Channel A failed at all `K`, cross-channel agreement at `K = 3` was near zero (`ARI = 0.0136`, `NMI = 0.0105`), and the Channel B Gap statistic rose monotonically (`0.939 -> 1.087`). The final `CONTINUOUS_SPECTRUM` verdict (`stable_discrete_type_count = 0`) is properly justified.
6. **Random-Path Control Excludes 1 Short End-of-2017 Segment on 15m/30m/60m (`n < 62`)**:
   - Segment `SHFE.sn1805|2017-12-28|2018-04-20` has `50` valid active bars on 15m, `26` on 30m, and `15` on 60m, and is skipped by `if n < 62: continue` in `src/benchmark_and_audit.py:783` (`0.065%` of valid active bars on 15m/30m/60m). Rate impact is `< 0.1%` and does not affect any conclusion.
