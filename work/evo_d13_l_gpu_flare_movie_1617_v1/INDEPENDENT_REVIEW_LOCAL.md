# Independent Audit Report: D13-L-GPU-FLARE-MOVIE-1617-01 (V1.0+V1.1)

**Verdict: PASS** (0 blocking defects; 4 non-blocking methodological/verification caveats.)

## Audit Checklist (Verified Directly from Disk)

1. **Time Lock & Leakage (`< 1514764800`): PASS**
   - Upstream NPZ SHA-256 exact match: `aa483f78ca8c797e0b6a0a6d00bb9c6f1ed1b40d433311476e4eec598fc43181`; 7/7 protected repo files SHA-256 match.
   - `prepared_dataset_local_1617.npz`: `n = 16761`, `close_ts` in `[1451975400, 1514392200] < 1514764800`, `max_fwd_close_ts = 1514530800 < 1514764800`.
   - Cross-year outcome-window embargo: `elig_2016 = 8106`, `embargo_2016_dropped = 108`, `elig_2017 = 8547`; `max_fwd_close_ts[elig_2016] = 1483081200 < 1483228800 <= 1483405800 = min_close_ts[elig_2017]`.
   - `inner_train -> inner_val` embargo verified across all 3 splits, all 4 per-TF subfolds, and all 6 LOSO folds: `iv16 = 6790/1217` (99 dropped, `1478587200 < 1478587500`), `iv17 = 7166/1282` (99 dropped, `1509585600 < 1509586800`), `ivl = 14132/2515` (114 dropped, `1504795500 < 1504796400`).
   - Zero test-set leakage: standardization fit strictly on `inner_train`; early stopping and per-TF `S_joint` z-scoring/quantile cutoffs derived strictly from `inner_val` (recomputed across all 40 fold checkpoints: `0` errors).

2. **Tick-Scale De-contamination & Whitelist: PASS**
   - `g6_amp_ticks` and `g6_risk_ticks` dropped; `ARM_0` uses 66 dimensionless features, `C_ctx` uses 14 dims, `movies_32` uses 32 causal channels (100% finite).
   - Zero columns matching `tick`, `symbol`, `asset`, `close_ts`, `open_ts`, `timestamp`, `rank`, `segment`, or `bar_pos` enter any arm (`ARM_0..ARM_E`).
   - `c_ctx_14[:, :13]` matches `x_tab_66` (`max_abs_err = 0.0`); `risk_atr_ratio == R_1 / ATR20` verified `PASS` (`max_abs_err = 8.88e-16`; actual min/median/max `0.5548 / 1.8596 / 4.5243` match JSON).

3. **ARM_D Per-Sample Shuffling: PASS**
   - `src/models.py::shuffle_frames_per_sample` permutes frames `0..62` independently per sample and leaves frame `63` untouched (verified directly).
   - Train/val/test shuffled separately with distinct seeds (`2016->2017`: `7001/7002/7003`; `2017->2016`: `8001/8002/8003`); `train_first_two_identical = false`, `test_first_two_identical = false`, `unique_perms_checked_in_first_100_test = 100` in both folds.
   - OOF `ARM_D` predictions diverge from `ARM_C` (`2016->2017` `p_2r` `max_abs_diff = 0.1311`, `corr = 0.7202`).

4. **Desensitized Bundle & Public Hygiene: PASS**
   - Bundle ZIP SHA-256 `cb797b57bb6761fd8f2e27555a9cd6911549c369b50fe8a314f1ad736b40456f` (`102994506` bytes) & desensitized NPZ SHA-256 `3848fd46b00fd9e1f863868bb95945b7faf84fff2488031a79fb3bbc3758ea04` (`103161947` bytes) match `bundle_meta.json`; `uploaded_to_cloud = false`.
   - Bundle contains only `desensitized_flare_movies_1617.npz` (exact row-shuffled permutation of prepared NPZ, `tf_transitions = 11233`, 0 forbidden keys / 0 `time_order_rank` / 0 plaintext symbols) + `run_cloud_gpu.py` (byte-identical to `src/cloud_runner_template.py`).
   - Zero host paths in all public files and `REVIEW.zip`; `environment_probe.json` redacts host prefix; `ARTIFACT_MANIFEST.json` 27/27 SHA-256 & byte match (0 `private_local/` paths); `DELIVERY.json` hashes match manifest & `REVIEW.zip` (0 `.npz/.parquet/.pt`).
   - Zero `ASSET_0x <-> real symbol` mapping leaked into public files (`ch6` JSON and truth table contain 0 `ASSET_0x` strings); `py_lines = 1800 <= 2200`; `0` image files.

5. **Report vs Evidence JSON Consistency & V1.1 Disclosures: PASS**
   - `GPU_FLARE_MOVIE_TRUTH_TABLE_2016_2017.md` (`66231` bytes) is byte-identical to `report_builder.build_truth_table_md()` output from `evidence/*.json`.
   - Independent recomputation from `private_local/oof_predictions.parquet` (`166746` rows, `16761` unique `sample_hash_id`, `ASSET_01..06` only, SHA-256 `15e117a32f4bbe7f498e85a84e4a451c927088ccfdad7ee52518ce69fe609e9a`) vs `ch2/ch3/ch4/ch6/summary` JSONs: `0` discrepancies across all `n`, selection %, `dev_pp`, `>3pp` flags, monthly opps, Wilson 95% CIs, gross `Mean_R`, `>=+4R`, max consecutive losses, positive-expectancy symbols, and AUCs.
   - `ch5` baseline metrics & attention shares match OOF parquet + `ckpt` `attn_te` (sums `100.00%`/`100.01%`); `timing_probe.json` (`58.509s` / `5733.88s` weighted / `7021.08s` upper) and `summary.json` (`elapsed_total_seconds = 5968.05s`) match `run_progress.log` and `REPORT.md`.
   - V1.1 disclosures verified: explicit gross-R non-tradable disclaimer, 133 `>3pp` flags (2 borderline `-3.01/-3.03pp` cells display as `17.0%(!-3.0pp)` under 1-decimal formatting), Wilson 95% CIs, monthly opps, explicit `2017->2016` diagnostic-only label, and 30/30 Ch 6 cells with `n < 50` flagged `[样本不足，仅供参考]`.

## Non-Blocking Methodological / Verification Caveats

1. **Ch 1 `SYN_03_CAUSAL_PREFIX` checks determinism, not future-bar perturbation**: `src/run_experiments.py` runs `eval_movie_batched` twice on identical unperturbed inputs; true future-bar OHLC perturbation (`diff = 0.0`) IS enforced in `verify.py::_check_real_prefix_invariance()` (on `SHFE.ru` 30m/240m/1d).
2. **`verify.py::run_tamper_tests()`**: `T02/T03/T04` call production helpers; `T01` and `T05-T10` test inline conditions (production checks in `run_local_checks()`/`run_public_checks()` all pass).
3. **Ch 5 masking ablation uses global in-sample test quantiles**: confined to Ch 5 diagnostics; Ch 2/3/4/6 strictly use `inner_val` per-TF cutoffs.
4. **`OOF_LOSO` is cross-sectional (contemporaneous 2016-2017 across held-out symbol)**: standard LOSO, not forward OOT.
