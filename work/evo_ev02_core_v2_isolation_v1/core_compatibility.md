# `core_v2.0.0` Public Core Compatibility & Static Forensic Audit (`core_compatibility.md`)

## 1. Executive Qualification Status

- **New Isolated Public Core (`core_v2.0.0`)**: `17/17` contract assertions `PASS` (`all_17_passed = True`), `19/19` synthetic boundary sentinels `PASS`, `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `post_2023_rows_materialized = 0` (`max_close_ts_shanghai = 1703862000 < 1704067200`).
- **Legacy `e08_backtest/core_v1/tests/test_core_v1.py` Status**: Permanently **`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`** (`test_core_v1_executed = False`, `core_v1_imported_in_runtime = False`). Static text/AST inspection NEVER substitutes for executing the legacy suite and does NOT rehabilitate `core_v1`.
- **Frozen `e08_backtest/core_v1/` Integrity (`FROZEN.sha256`)**: `11/11` files verified byte-identical read-only (`all_match = True`).
- **Historical Footnote Retained (`DCE.p`)**: **`INC-E01-S2-01`** (`classification = CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`, `v1_ruling = INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK`, `ev02_new_post_2023_exposure = 0`).
- **Scope Boundaries**: `live_monitor` cutover = **`OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH`** (`live_monitor_imported = False`); `02b / EV03` (`FILL_BRIDGE_G0`) = `NOT_STARTED_SEPARATE_WORK_ORDER`.

## 2. Static Forensic Audit of Legacy `e08_backtest/core_v1/` (AST / Plain-Text Only)

- **Root Cause of Global `2026` Contamination**: `TestCoreV1Spec17.setUpClass` on lines `53-64` of `e08_backtest/core_v1/tests/test_core_v1.py` calls `load_pair_data('KQ.i@DCE.p', '240m', '60m', data_cutoff='2026-11-09T15:00:00+08:00')` via `research-ui/data_adapter.py` before any test method runs, permanently blocking all `17/17` legacy tests.

| Legacy Test | Lines | Legacy Status | Reads `setUpClass` `2026` | Direct Post-2023 Literal | `T5` Ref | `live_monitor`/Legacy Engine |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| `test_01_no_lookahead_truncation_invariance` | `L66-239` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `True` | `True` | `True` | `False` |
| `test_02_macro_to_micro_causal_alignment_and_240m_inference` | `L241-259` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `True` | `False` | `False` | `False` |
| `test_03_mixed_timeframe_sorting_by_bar_close_timestamp` | `L261-301` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `False` | `False` | `False` | `False` |
| `test_04_touch_ma_bounded_and_long_short_mirror` | `L303-350` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `False` | `False` | `False` | `False` |
| `test_05_signed_dist_ma_opposite_signs` | `L352-366` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `False` | `False` | `False` | `False` |
| `test_06_turn_sync_requires_all_four_elements` | `L368-418` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `False` | `False` | `False` | `False` |
| `test_07_same_bar_breakeven_arm_and_intrabar_retrace` | `L420-448` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `False` | `False` | `False` | `False` |
| `test_08_gap_stop_fills_at_open_price` | `L450-470` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `False` | `False` | `False` | `False` |
| `test_09_per_symbol_real_tick_size_no_hardcoded_2` | `L472-484` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `False` | `False` | `True` | `False` |
| `test_10_branch_isolation_strict_min3_5ma_bounds` | `L486-509` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `True` | `False` | `False` | `False` |
| `test_11_true_flip_same_bar_same_price_opposite_side` | `L511-536` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `True` | `False` | `False` | `False` |
| `test_12_unbiased_random_baseline_shuffle_before_cooldown` | `L538-626` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `True` | `False` | `False` | `False` |
| `test_13_self_check_a_no_stop_long_plus_short_zero` | `L628-632` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `True` | `False` | `False` | `False` |
| `test_14_self_check_b_shuffled_increments_zero_mean` | `L634-645` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `True` | `False` | `False` | `False` |
| `test_15_shared_account_cross_tf_dedup_and_max_total_r` | `L647-709` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `False` | `True` | `True` | `False` |
| `test_16_live_monitor_trade_for_trade_parity` | `L711-770` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `False` | `False` | `False` | `True` |
| `test_17_report_numbers_all_present_in_json_and_engine_parity` | `L772-839` | `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` | `True` | `True` | `False` | `True` |

## 3. All `17/17` Contract Migration & Parity Matrix (`core_v2.0.0`)

| ID | Contract Assertion | New Fixture Domain (`< 1704067200`) | Status |
| :--- | :--- | :--- | :---: |
| `test_01` | `no_lookahead_truncation_invariance` | `D10_LT_2024_5_SYMBOLS_5_PAIRS` | `PASS` |
| `test_02` | `macro_to_micro_causal_alignment_and_240m_inference` | `D10_LT_2024_DCE_P_AND_CZCE_OI_PLUS_LATE_PUBLISH` | `PASS` |
| `test_03` | `mixed_timeframe_sorting_by_bar_close_timestamp` | `SYNTHETIC_LT_2024` | `PASS` |
| `test_04` | `touch_ma_bounded_and_long_short_mirror` | `SYNTHETIC_MIRROR` | `PASS` |
| `test_05` | `signed_dist_ma_opposite_signs` | `SYNTHETIC_MIRROR` | `PASS` |
| `test_06` | `turn_sync_requires_all_four_elements` | `SYNTHETIC_4_ELEMENTS` | `PASS` |
| `test_07` | `same_bar_breakeven_arm_and_intrabar_retrace` | `SYNTHETIC_INTRABAR` | `PASS` |
| `test_08` | `gap_stop_fills_at_open_price` | `SYNTHETIC_GAP` | `PASS` |
| `test_09` | `per_symbol_real_tick_size_no_hardcoded_2` | `STATIC_METADATA_TABLE` | `PASS` |
| `test_10` | `branch_isolation_strict_min3_5ma_bounds` | `SYNTHETIC_AND_D10_LT_2024_CZCE_OI_DCE_P` | `PASS` |
| `test_11` | `true_flip_same_bar_same_price_opposite_side` | `D10_LT_2024_DCE_P` | `PASS` |
| `test_12` | `unbiased_random_baseline_shuffle_before_cooldown` | `D10_LT_2024_DCE_P` | `PASS` |
| `test_13` | `self_check_a_no_stop_long_plus_short_zero` | `D10_LT_2024_DCE_P_AND_CZCE_OI` | `PASS` |
| `test_14` | `self_check_b_shuffled_increments_zero_mean` | `SYNTHETIC_MARTINGALE_AND_D10_LT_2024_CZCE_OI_DCE_P` | `PASS` |
| `test_15` | `shared_account_cross_tf_dedup_max_total_r_and_adv_ev30_01` | `SYNTHETIC_D10_LT_2024` | `PASS` |
| `test_16` | `independent_spec_reference_trade_for_trade_parity` | `D10_LT_2024_CZCE_OI_DCE_P_240M60M_60M15M` | `PASS` |
| `test_17` | `report_numbers_in_json_ast_isolation_and_prepare_series_parity` | `D10_LT_2024_INDEX_AND_REAL_CONTRACTS` | `PASS` |

## 4. Dedicated Deep-Repair Evidence (`test_02`, `test_10`, `test_14`, `test_15`, `test_16`, `test_17`)

### 4.1 `test_02`: Equal-Trading-Minute `240m` Fix + `ADV-01C-RT-01` + `ADV-02A-RT-03`
- Static diagnosis on `< 2024` `DCE.p` `240m` bars (without importing `core_v1`): raw wall-clock 10th-percentile `open_ts` spacing = `35100 s` (`585m`), explaining `core_v1`'s `'585m' != '240m'` defect (`CZCE.OI` heuristic label = `585m`).
- `core_v2.0.0` inference: `DCE.p` `240m` = `240m`, `CZCE.OI` `240m` = `240m`, metadata-stripped `240m` = `240m`, `DCE.p` `60m` = `60m`; `adv_02a_rt_03_explicit_meta_ok = True`.
- Causal parent alignment (`ADV-01C-RT-01`): `24567` parent-child pairs checked with `0` violations (`parent_close_ts <= close_ts` AND `parent_available_ts <= close_ts`); late-publish parent fallback intercepted `4` micro bars (`adv_01c_rt_01_late_fallback_verified = True`).

### 4.2 `test_10`: Branch State Isolation (`Min3_5MA` vs `L0_Base`) + Negative Loose Mutation
- Synthetic fixture: `Min3_5MA = 1`, `L0_Base = 18`, `overlap_violations = 0` (`disjoint_non_empty = True`).
- `< 2024` `D10` `CZCE.OI` (`240m->60m`): `Min3_5MA = 5` (`dist_m20` in `[1.228, 1.502]`), `L0_Base = 87` (`dist_m20` in `[-0.255, 1.192]`), `overlap_violations = 0`.
- `< 2024` `D10` `DCE.p` (`240m->60m`): `Min3_5MA = 6` (`dist_m20` in `[1.248, 1.727]`), `L0_Base = 95` (`dist_m20` in `[-0.264, 1.166]`), `overlap_violations = 0`.
- Negative mutation (`strict_min3_deep_fan=False`): `DCE.p` overlap violations = `1`, synthetic overlap violations = `2` (`negative_loose_mutation_failed_as_expected = True`).

### 4.3 `test_14`: Strictly Tightened Shuffled Zero-Mean Check (`n_seeds=32`, NO Tolerance Weakening)
- Tightened gates: `|mean_nostop_r| <= 1e-12`, `|mean_x2_r| <= 0.05`, `|z_x2| <= 2.5` (tighter than legacy `0.10 / 0.05`).
- Small-seed diagnosis (`n_seeds=8` on short 2400-bar tail): `antithetic_pairs = 106`, `se_x2_r = 0.075818`, `mean_x2_r = 0.097430` (demonstrating high Monte Carlo variance behind legacy `0.1002` failure).
- Synthetic martingale (`32` seeds): `antithetic_pairs = 790`, `mean_nostop_r = 0.000e+00`, `mean_x2_r = 0.003749`, `se_x2_r = 0.029535`, `z_x2 = 0.1269`, `passed = True`.
- `< 2024` `CZCE.OI` (`32` seeds): `antithetic_pairs = 2201`, `mean_nostop_r = 0.000e+00`, `mean_x2_r = 0.013871`, `se_x2_r = 0.021207`, `z_x2 = 0.6541`, `passed = True`.
- `< 2024` `DCE.p` (`32` seeds): `antithetic_pairs = 1809`, `mean_nostop_r = 0.000e+00`, `mean_x2_r = 0.006753`, `se_x2_r = 0.022366`, `z_x2 = 0.3019`, `passed = True`.
- Negative positive-drift mutation (`drift_r_per_bar = 0.08`): `mean_x2_r = 1.504765`, `z_x2 = 17.5882`, `passed = False` (`failed_as_expected = True`).
- Fast antithetic evaluator vs full `invert_bars_from_anchor + prepare_series` max error: `0.000e+00`.

### 4.4 `test_15`, `test_16` & `test_17`: `ADV-EV30-01`, Clean-Room Parity & AST Zero-Network
- `test_15`: `CUT_2026_07` removed (`cut_2026_07_removed = True`); `peak_port_unbe_r = 3.00 <= 3.0`; `ADV-EV30-01` per-symbol independent release re-admitted `DCE.p` (`2` trades) while keeping `CZCE.OI` held (`czce_oi_still_held_blocked_dup = True`).
- `test_16`: Independent clean-room `src/spec_reference.py` matched `506` trades (`100%` trade-for-trade across `CZCE.OI` & `DCE.p`, `240m->60m` & `60m->15m`, `0` mismatches); `live_monitor` cutover = `OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH`.
- `test_17`: AST Zero-Network & Zero-Legacy audit checked `17` `src/` files (`0` violations) and `2` `tests/` files (`0` violations); `prepare_series` exact bar-for-bar parity across all `4` index & real-contract series; report number verification `passed = True` (`tampered_inline_backtick_caught = True`).

## 5. Regression & Behavioral Diff Summary (`evidence/regression_diff.json`)

- **`test_02`**: Legacy = Wall-clock p10 open_ts diff returned '585m' (35100s) on equal-trading-minute 240m bars -> AssertionError; ignored parent_available_ts and bar_minutes. | `core_v2.0.0` = Uses explicit ADV-02A-RT-03 bar_minutes metadata + session trading-minute fallback -> '240m' (both with and without metadata); enforces ADV-01C-RT-01 parent_close_ts <= close_ts AND parent_available_ts <= close_ts. (`root_cause_verified = True`).
- **`test_10`**: Legacy = Failed AssertionError: 0 not greater than 0 because short 16-month 2025-2026 DCE.p slice had 0 Min3_5MA triggers. | `core_v2.0.0` = Verified non-empty disjoint Min3_5MA vs L0_Base (0 overlap) on synthetic + multi-year < 2024 CZCE.OI & DCE.p fixtures, PLUS loose-threshold negative mutation failing as expected. (`root_cause_verified = True`).
- **`test_14`**: Legacy = Failed AssertionError: mean 0.1002 > 0.10 under n_seeds=8 on short 16-month single-symbol window due to small-sample right-skewed runner variance. | `core_v2.0.0` = Did NOT weaken tolerance; strictly tightened to n_seeds=32, |mean_nostop_r| <= 1e-12, |mean_x2_r| <= 0.05, |z_x2| <= 2.5 across synthetic martingale + multi-year < 2024 CZCE.OI & DCE.p, plus positive-drift negative mutation failing as expected. (`root_cause_verified = True`).
- **`test_15`**: Legacy = Hardcoded CUT_2026_07 = 1782864000, used T5 symbol CFFEX.IM & 2024 timestamp 1710003600 in test_core_v1.py, and lacked explicit per-symbol held_symbols independent release audit. | `core_v2.0.0` = Removed CUT_2026_07 completely; uses D10-only symbols and < 1704067200 timestamps; explicitly tracks per-symbol held_symbols independent release (ADV-EV30-01). (`root_cause_verified = True`).
- **`test_16`**: Legacy = Directly imported live_monitor/run_strategy_adapter.py on unpinned 2026 bars. | `core_v2.0.0` = Verified 100% exact trade-for-trade parity against independent clean-room src/spec_reference.py on < 2024 D10 (CZCE.OI & DCE.p, 240m->60m & 60m->15m); honestly scopes live_monitor cutover as OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH. (`root_cause_verified = True`).
