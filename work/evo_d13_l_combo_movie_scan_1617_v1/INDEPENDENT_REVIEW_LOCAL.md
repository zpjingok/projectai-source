# INDEPENDENT_REVIEW_LOCAL — D13-L-COMBO-MOVIE-SCAN-1617-01

- **Audit Scope**: Read-only local audit strictly within `work/evo_d13_l_combo_movie_scan_1617_v1/`.
- **Verdict**: **PASS (Core Logic, Time Lock & Truth Table) — 1 Reseal Ordering Defect Required Before Commit**

## 1. `< 1514764800` Zero Boundary Violation — PASS
- **Read-Time & Clamping**: `src/intake_multitf_1617.py` enforces PyArrow pushdown `close_ts < 1514764800` (30m CST-naive -> UTC `-28800s`) and `datetime <= (1514764800 - period_s) * 1e9` (`5m/15m/60m`), filters `1451606400 <= open_ts` and `close_ts < 1514764800`, and clamps `close_ts <= min(seg_close, 1514764799)`.
- **Verified Parquets**: `5m` (`239523` rows), `15m` (`85531`), `30m` (`68437`, exact `40047` `bar_id` parity), and `60m` (`31810`) all have `max_close_ts = 1514530800 < 1514764800`, `0` rows `>= 1514764800`, and monotonic per-segment `close_ts`.
- **Right-Censoring**: `compute_segment_rulers()` enforces `idx + 64 < n` and `cts[idx + 64] < 1514764800` via `uncensored`, intersected into all masks/rulers (`traj64_meta_1617.parquet`: `10809` rows, `max_fwd_close_ts = 1514530800`).
- **Isolation & Universe**: AST audit confirms only `src/intake_multitf_1617.py` references `market-data/` among `src/*.py`. Only 6 active D10 symbols (`CZCE.OI, DCE.jm, DCE.p, SHFE.ni, SHFE.ru, SHFE.sn`) appear; 4 unlisted D10 symbols verified `0` rows `< 1514764800`; `0` `TRANSFER_SYMBOLS_5`.

## 2. 12-Bar Refractory Deduplication Exactness — PASS
- **Proof (`refractory_dedup`)**: On strictly ascending indices (`_pack_bits`/`_unpack_nonzero` verified exact under little-endian bit order), every break at `diff >= 12` guarantees `x_{s_r} - last >= x_{s_r} - x_{e_{r-1}} >= 12`, so sequential greedy always selects each cluster start `x_{s_r}` independently. Inside `span < 12` clusters, `x_j - x_{s_r} < 12` suppresses all remaining entries; inside `span >= 12`, exact greedy executes.
- **Cross-Block Isolation (`PAD_GAP = 16`)**: `_pad_cat()` appends `16` `False` slots per `(symbol, segment_id, direction)` block, giving minimum inter-block distance `17 > 12`. Verified 100% identical to naive per-block greedy across boundary cases and `500` random trials.

## 3. Causal Prefix Invariance & Long/Short Mirror Symmetry — PASS
- **Causality**: All `_shift()` calls in `src/features_and_rulers.py` use strictly positive lags (`k >= 1`); rolling means/extrema/240-bar quantiles (`min_periods=40`, `center=False`), `_consec_true`, `_cross_age`, and `_any_in_prev30` depend strictly on `<= t`.
- **Mirror Symmetry**: Under `(O, H, L, C) -> (-O, -L, -H, -C)` and `s -> -s`, `s*c`, `s*adv_bar`, `s*fav_bar`, `s*MA`, `d1/d2/d3_abs`, `atr60`, `me_code`, all Layer 1–4 masks, and R1/R2/R3 rulers are bit-exact invariant.
- **Independent Verification**: `pytest` passes `5/5`; independent real-segment checks on all 4 TFs (`5m/15m/30m/60m`) confirmed exact prefix invariance (truncation + `3.7x` future mutation, real `tick_size` `me_code`) and exact mirror symmetry across signals and rulers.

## 4. Budget, Hygiene & Truth-Table Integrity — PASS (With Defect #1 Below)
- **Quotas & Hygiene**: `2342 <= 2500` Python lines; validation share `409 / 2342 = 17.46% <= 25%`; `0` image files; `0` host-path leaks in manifest/zip; `0` private parquet/npz files in `D13-L-COMBO-MOVIE-SCAN-1617-01_REVIEW.zip`.
- **Truth-Table Parity**: `COMBO_TRUTH_TABLE_2016_2017.md` and `REPORT.md` match `src/report_builder.py` byte-for-byte, and match `evidence/summary.json`, `evidence/verify_report.json`, and `private_local/combo_grid_all_1617.parquet` (`127303` combos, `4` strict plateaus `0/2/0/2`, `18606` `R2_H64_WIDE` episodes, `480` trap families).

## 5. Defects Found
1. **[REAL DEFECT — Must Fix Before Commit] Manifest SHA256 Mismatch on `evidence/verify_report.json`**: `ARTIFACT_MANIFEST.json` and `D13-L-COMBO-MOVIE-SCAN-1617-01_REVIEW.zip` record `verify_report.json` SHA256 `880827ff...` (`manifest_files_verified: 20`), whereas disk has `ca97a334...` (`manifest_files_verified: 21`) because `verify.py` overwrote `verify_report.json` after `report_builder.py` sealed the manifest. Running `commands.txt` step 4 once after adding `INDEPENDENT_REVIEW_LOCAL.md` will repeat this (`21 -> 22`). **Fix**: run `report_builder.py --include-review` -> `verify.py` -> `report_builder.py --include-review` -> `verify.py` so `manifest_files_verified: 22` reaches fixed-point SHA256 parity.
2. **[Non-Blocking — `verify.py` Hardening]**: `check_prefix_and_mirror_real()` passes `tick_size=1.0` on `SHFE.sn` (tick `10.0`), omits `me_masks` and `compute_segment_rulers()`, and skips recomputing `compute_me_causal()` on the flipped real segment; tamper tests `T04/T05/T06` assert on hardcoded 3–4 element arrays rather than calling live signal/dedup gates.
3. **[Non-Blocking — Metadata Window Note]**: `_map_main_cont_contracts()` reads `cont_quotes` calendar metadata `< "2018-01-05"` for night-session rollover lookup; zero OHLC bars `>= 1514764800` are read and actual fallbacks only hit 2016 contracts (`OI605/OI609/OI701`).
