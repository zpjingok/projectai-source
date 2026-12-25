# `LC5-EVO-D1.2 / CP-2 / 02a / EV02` Verification Report (`REPORT.md`)

## 1. Gate Verdict & Isolation Summary

| Check | Value | Requirement | Status |
| :--- | ---: | :--- | :---: |
| Core Contract Assertions | `17/17` | `17/17 PASS` | `PASS` |
| Synthetic Boundary Sentinels | `19/19` | `>= 14 PASS` | `PASS` |
| `e08_backtest/core_v1` `FROZEN.sha256` | `11/11` | `11/11` unchanged | `PASS` |
| Legacy `test_core_v1.py` Executed | `False` | Permanently `false` (`BLOCKED`) | `PASS` |
| `sys.modules` Forbidden Legacy Loaded | `0` | `== 0` | `PASS` |
| Max `close_ts` Materialized (Shanghai) | `1703862000` | `< 1704067200` | `PASS` |
| Post-2023 Rows Materialized | `0` | `== 0` | `PASS` |
| Volume / OI Columns Projected | `0` | `== 0` | `PASS` |
| Parent + Subprocess Audit Events | `189 + 15744` | Both `> 0` (`distinct_pid == sub`) | `PASS` |
| Subprocess Whitelisted Parquet Opens | `32/32` | `100%` captured by `addaudithook` | `PASS` |
| `locked_domain_open_count` | `0` | `== 0` | `PASS` |
| `repo_other_allowed` (`ADV-02A-RT-01`) | `0` | `== 0` | `PASS` |
| `unauthorized_production_opens` | `0` | `== 0` | `PASS` |
| `network_allowed_count` (`ADV-02A-RT-05`) | `0` | `== 0` | `PASS` |
| Host Path Leaks in Audit Trace | `0` | `== 0` | `PASS` |

## 2. Synthetic Boundary Sentinels (`19/19 PASS`)

| Sentinel ID | Passed |
| :--- | :---: |
| `S01_cutoff_none_rejected` | `PASS` |
| `S02_cutoff_2024_boundary_rejected` | `PASS` |
| `S03_cutoff_2026_setupclass_rejected` | `PASS` |
| `S04_t5_cffex_im_rejected` | `PASS` |
| `S05_t5_gfex_lc_rejected` | `PASS` |
| `S06_t5_remaining_all_rejected` | `PASS` |
| `S07_mt4_path_rejected` | `PASS` |
| `S08_oot_vault_path_rejected` | `PASS` |
| `S09_h20_and_samples_rejected` | `PASS` |
| `S10_superseded_pre_order_draft_rejected` | `PASS` |
| `S11_unregistered_d10_path_default_deny` | `PASS` |
| `S12_volume_and_oi_columns_rejected` | `PASS` |
| `S13_forbidden_outcome_columns_dual_lock` | `PASS` |
| `S14_ast_network_and_dynamic_bypass_caught` | `PASS` |
| `S15_runtime_network_lock_blocks_socket_and_urllib` | `PASS` |
| `S16_adv_01c_rt_01_late_publish_parent_fallback` | `PASS` |
| `S17_runtime_audithook_blocks_locked_and_repo_other` | `PASS` |
| `S18_runtime_audithook_blocks_unlisted_repo_other` | `PASS` |
| `S19_post_2023_rows_zero_materialized` | `PASS` |

## 3. Whitelisted `< 1704067200` `D10` Subprocess Parquet Reads (`32` Files, `868108` Rows)

| Symbol | TF | Footer Rows | Materialized `< 2024` | Post-2023 | Max `close_ts` (SH) | Vol/OI Projected |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: |
| `CZCE.OI` | `240m` | `5177` | `3775` | `0` | `1703862000` | `False` |
| `CZCE.OI` | `120m` | `8766` | `6653` | `0` | `1703862000` | `False` |
| `CZCE.OI` | `60m` | `16597` | `12371` | `0` | `1703862000` | `False` |
| `CZCE.OI` | `30m` | `32259` | `23807` | `0` | `1703862000` | `False` |
| `CZCE.OI` | `15m` | `61863` | `45670` | `0` | `1703862000` | `False` |
| `CZCE.OI` | `10m` | `94122` | `69477` | `0` | `1703862000` | `False` |
| `DCE.p` | `240m` | `5177` | `3775` | `0` | `1703862000` | `False` |
| `DCE.p` | `120m` | `8599` | `6486` | `0` | `1703862000` | `False` |
| `DCE.p` | `60m` | `16430` | `12204` | `0` | `1703862000` | `False` |
| `DCE.p` | `30m` | `32092` | `23640` | `0` | `1703862000` | `False` |
| `DCE.p` | `15m` | `61529` | `45336` | `0` | `1703862000` | `False` |
| `DCE.p` | `10m` | `93621` | `68976` | `0` | `1703862000` | `False` |
| `INE.sc` | `240m` | `6100` | `4007` | `0` | `1703862000` | `False` |
| `INE.sc` | `120m` | `10207` | `6712` | `0` | `1703862000` | `False` |
| `INE.sc` | `60m` | `20414` | `13424` | `0` | `1703862000` | `False` |
| `INE.sc` | `30m` | `38835` | `25546` | `0` | `1703862000` | `False` |
| `INE.sc` | `15m` | `75557` | `49690` | `0` | `1703862000` | `False` |
| `INE.sc` | `10m` | `114392` | `75236` | `0` | `1703862000` | `False` |
| `DCE.jm` | `240m` | `5177` | `3775` | `0` | `1703862000` | `False` |
| `DCE.jm` | `120m` | `8599` | `6486` | `0` | `1703862000` | `False` |
| `DCE.jm` | `60m` | `16430` | `12204` | `0` | `1703862000` | `False` |
| `DCE.jm` | `30m` | `32092` | `23640` | `0` | `1703862000` | `False` |
| `DCE.jm` | `15m` | `61529` | `45336` | `0` | `1703862000` | `False` |
| `DCE.jm` | `10m` | `93621` | `68976` | `0` | `1703862000` | `False` |
| `SHFE.ni` | `240m` | `5177` | `3775` | `0` | `1703862000` | `False` |
| `SHFE.ni` | `120m` | `10354` | `7550` | `0` | `1703862000` | `False` |
| `SHFE.ni` | `60m` | `20707` | `15099` | `0` | `1703862000` | `False` |
| `SHFE.ni` | `30m` | `41413` | `30197` | `0` | `1703862000` | `False` |
| `SHFE.ni` | `15m` | `80171` | `58450` | `0` | `1703862000` | `False` |
| `SHFE.ni` | `10m` | `121584` | `88647` | `0` | `1703862000` | `False` |
| `CZCE.OI` | `CZCE_OI909_15m_real_contract` | `3685` | `3685` | `0` | `1565998200` | `False` |
| `DCE.p` | `DCE_p2401_15m_real_contract` | `3503` | `3503` | `0` | `1703631600` | `False` |

## 4. `17/17` Core Contract Assertions Summary

| Test ID | Name | Domain | Passed |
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

## 5. Governance & Non-Claims

- Protocol ID: `LC5-EVO-D1.2-CP2-02A-EV02-CORE-V2-ISOLATION-V1` (`core_v2` = `core_v2.0.0`).
- Historical Footnote: `INC-E01-S2-01` retained (`ev02_new_post_2023_exposure = 0`).
- Highest Self-Report Ceiling: `EV02_CORE_V2_ISOLATION_17_OF_17_PASS_PENDING_REVIEW` / `OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH` / `NEXT_NONE`.
