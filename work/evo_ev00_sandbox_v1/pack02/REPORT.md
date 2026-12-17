# EV00 / 01a 合成接口检查报告（脚本渲染）

- 自报状态：`INTERFACE_PASS_PENDING_REVIEW / CALIBRATION_NOT_RUN / NEXT_NONE`（最高自报；独立复验与 CLOSE 未签）
- 来源 ID：44/44；边界 ID：7/7；子条件：220/220
- 三视图检查：16/16；接线 ID：40 唯一 / 种子唯一 40；接线变异：9/9
- Wilson 人工计数（不计实测）：12/12；同种子重放一致：True；锁域守卫文件系统调用：0
- 失败 ID：[]；崩溃：[]

## 1 来源与边界 ID 逐项

| ID | 子条件数 | 通过 | 负向变更数 | 科学结论 |
|---|---|---|---|---|
| G-NEW-01 | 4 | True | 1 | NOT_RUN |
| G-NEW-02 | 6 | True | 1 | NOT_RUN |
| G-NEW-03 | 6 | True | 0 | NOT_RUN |
| G-NEW-04 | 3 | True | 1 | NOT_RUN |
| G-NEW-05 | 3 | True | 1 | NOT_RUN |
| GT01 | 4 | True | 1 | NOT_RUN |
| GT02 | 4 | True | 0 | NOT_RUN |
| GT03 | 3 | True | 2 | NOT_RUN |
| GT04 | 8 | True | 1 | NOT_RUN |
| GT05 | 3 | True | 1 | NOT_RUN |
| GT06 | 2 | True | 0 | NOT_RUN |
| GT07 | 3 | True | 1 | NOT_RUN |
| GT08 | 2 | True | 0 | NOT_RUN |
| GT09 | 3 | True | 0 | NOT_RUN |
| GT10 | 3 | True | 1 | NOT_RUN |
| GT11 | 2 | True | 1 | NOT_RUN |
| GT12 | 3 | True | 0 | NOT_RUN |
| GT13 | 2 | True | 1 | NOT_RUN |
| GT14 | 2 | True | 1 | NOT_RUN |
| GT15 | 3 | True | 0 | NOT_RUN |
| GT16 | 6 | True | 5 | NOT_RUN |
| SEG01 | 5 | True | 1 | NOT_RUN |
| T01 | 11 | True | 1 | NOT_RUN |
| T02 | 7 | True | 2 | NOT_RUN |
| T03 | 4 | True | 1 | NOT_RUN |
| T04 | 9 | True | 0 | NOT_RUN |
| T05 | 4 | True | 3 | NOT_RUN |
| T06 | 3 | True | 2 | NOT_RUN |
| T07 | 3 | True | 1 | NOT_RUN |
| T08 | 5 | True | 2 | NOT_RUN |
| T09 | 3 | True | 2 | NOT_RUN |
| T10 | 6 | True | 1 | NOT_RUN |
| T11 | 3 | True | 2 | NOT_RUN |
| T12 | 5 | True | 0 | NOT_RUN |
| T13 | 4 | True | 2 | NOT_RUN |
| T14 | 4 | True | 1 | NOT_RUN |
| T15 | 3 | True | 1 | NOT_RUN |
| T16 | 4 | True | 0 | NOT_RUN |
| X01 | 6 | True | 2 | NOT_RUN |
| X02 | 6 | True | 1 | NOT_RUN |
| X03 | 9 | True | 0 | NOT_RUN |
| X04 | 3 | True | 2 | NOT_RUN |
| X05 | 6 | True | 2 | NOT_RUN |
| X06 | 5 | True | 5 | NOT_RUN |
| B01 | 3 | True | 0 | NOT_RUN |
| B02 | 4 | True | 1 | NOT_RUN |
| B03 | 4 | True | 1 | NOT_RUN |
| B04 | 3 | True | 1 | NOT_RUN |
| B05 | 5 | True | 1 | NOT_RUN |
| B06 | 5 | True | 1 | NOT_RUN |
| B07 | 3 | True | 1 | NOT_RUN |

## 2 子条件明细（真值 / 实际 / 误差 / 应拒 / 实拒）

| ID | 子条件 | 真值 | 实际 | 误差 | 应拒因 | 实拒因 | 通过 |
|---|---|---|---|---|---|---|---|
| G-NEW-01 | challenger_fields | 3 | 3 | 0 | None | None | True |
| G-NEW-01 | no_clock_onehot | None | None | 0 | CLOCK_FEATURE_FORBIDDEN | CLOCK_FEATURE_FORBIDDEN | True |
| G-NEW-01 | phase_preserving_null_rates | {0: 7, 1: 0, 2: 1, 3: 6, 4: 1, 5: 1} | {0: 7, 1: 0, 2: 1, 3: 6, 4: 1, 5: 1} | 0 | None | None | True |
| G-NEW-01 | drift_zero_generator | True | True | 0 | None | None | True |
| G-NEW-02 | linear_mean_identity | 0.505 | 0.505 | 0 | None | None | True |
| G-NEW-02 | 3lot_vs_2lot_keep | (Fraction(2, 3), Fraction(1, 2)) | (Fraction(2, 3), Fraction(1, 2)) | 0 | None | None | True |
| G-NEW-02 | mean_keep_7_12 | Fraction(7, 12) | Fraction(7, 12) | 0 | None | None | True |
| G-NEW-02 | nominal_differs | True | True | 0 | None | None | True |
| G-NEW-02 | split_fee_counted | 0.5 | 0.5 | 0 | None | None | True |
| G-NEW-02 | single_lot_fallback | None | None | 0 | SINGLE_LOT_LIMITED | SINGLE_LOT_LIMITED | True |
| G-NEW-03 | 31_detections | 31 | 31 | 0 | None | None | True |
| G-NEW-03 | first_alert_indep_loop | 7 | 7 | 0 | None | None | True |
| G-NEW-03 | slow_segment_retained_under_kappa | True | True | 0 | None | None | True |
| G-NEW-03 | terminal_value_recorded | 1.330424523626 | 1.330424523626 | 0 | None | None | True |
| G-NEW-03 | exhaust_positive_control | 7 | 7 | 0 | None | None | True |
| G-NEW-03 | kappa_fewer_alerts | True | True | 0 | None | None | True |
| G-NEW-04 | one_sync_draw | 1 | 1 | 0 | None | None | True |
| G-NEW-04 | overlap_purged | None | None | 0 | CROSS_FOLD_OVERLAP_PURGE | CROSS_FOLD_OVERLAP_PURGE | True |
| G-NEW-04 | conservative_p | 0.07 | 0.07 | 0 | None | None | True |
| G-NEW-05 | break_at_mapping | None | None | 0 | CROSS_CONTRACT_SPLICE | CROSS_CONTRACT_SPLICE | True |
| G-NEW-05 | unfinished_label_censored | True | True | 0 | None | None | True |
| G-NEW-05 | held_roll_cost | -0.3 | -0.3 | 0 | None | None | True |
| GT01 | C_t_fixed | 102.0 | 102.0 | 0 | None | None | True |
| GT01 | ATR60_fixed_after_permute | 1.325 | 1.325 | 0 | None | None | True |
| GT01 | order_actually_differs | True | True | 0 | None | None | True |
| GT01 | mut_endpoint_change | None | None | 0 | ANCHOR_CHANGED | ANCHOR_CHANGED | True |
| GT02 | GT02/parent_A | (100, 103, 99, 102) | (100, 103, 99, 102) | 0 | None | None | True |
| GT02 | GT02/parent_B | (100, 103, 99, 102) | (100, 103, 99, 102) | 0 | None | None | True |
| GT02 | GT02/first_high_A | True | True | 0 | None | None | True |
| GT02 | GT02/first_high_B | False | False | 0 | None | None | True |
| GT03 | asof_published | 3600 | 3600 | 0 | None | None | True |
| GT03 | mut_index_forward | None | None | 0 | UNCLOSED_PARENT | UNCLOSED_PARENT | True |
| GT03 | mut_partial_parent_HL | None | None | 0 | PARENT_INCOMPLETE | PARENT_INCOMPLETE | True |
| GT04 | endpoint_fixed_29 | 0.0 | 0.0 | 0 | None | None | True |
| GT04 | duration_29 | 29 | 29 | 0 | None | None | True |
| GT04 | endpoint_fixed_35 | 0.0 | 0.0 | 0 | None | None | True |
| GT04 | duration_35 | 35 | 35 | 0 | None | None | True |
| GT04 | endpoint_fixed_64 | 0.0 | 0.0 | 0 | None | None | True |
| GT04 | duration_64 | 64 | 64 | 0 | None | None | True |
| GT04 | 2x_extremes_kept | (1.0, -5.0) | (1.0, -5.0) | 0 | None | None | True |
| GT04 | mut_interp_smoothing | None | None | 0 | EXTREME_SHRINK | EXTREME_SHRINK | True |
| GT05 | anchor_not_drift_with_right | 30 | 30 | 0 | None | None | True |
| GT05 | machine_alerts_unchanged | [10, 40, 77] | [10, 40, 77] | 0 | None | None | True |
| GT05 | mut_alert_inflation | None | None | 0 | ALERT_BUDGET_EXCEEDED | ALERT_BUDGET_EXCEEDED | True |
| GT06 | cluster_votes_eq_1 | 1 | 1 | 0 | None | None | True |
| GT06 | mother_pool_unchanged | ['e1', 'e2', 'e3'] | ['e1', 'e2', 'e3'] | 0 | None | None | True |
| GT07 | gap_g | 1.8 | 1.7999999999999972 | 2.89e-15 | None | None | True |
| GT07 | after_h | 0.0 | 0.0 | 0 | None | None | True |
| GT07 | no_backfill_alert | None | None | 0 | BACKFILL_ALERT_FORBIDDEN | BACKFILL_ALERT_FORBIDDEN | True |
| GT08 | D8_zero | 0.0 | 0.0 | 0 | None | None | True |
| GT08 | giveback_peak | 2.3999999999999986 | 2.3999999999999986 | 0 | None | None | True |
| GT09 | den_all_10 | 10 | 10 | 0 | None | None | True |
| GT09 | net_given | 1.8 | 1.7999999999999998 | 2.22e-16 | None | None | True |
| GT09 | not_necessarily_loss | True | True | 0 | None | None | True |
| GT10 | identity_top | ['w20'] | ['w20'] | 0 | None | None | True |
| GT10 | retention_0.85_pass | 'PASS' | 'PASS' | 0 | None | None | True |
| GT10 | retention_0.849_fail | None | None | 0 | TOP5_RETENTION_FAIL | TOP5_RETENTION_FAIL | True |
| GT11 | full_after_half_rejected | None | None | 0 | OVER_BUDGET | OVER_BUDGET | True |
| GT11 | fee_in_spent | 0.48 | 0.48 | 0 | None | None | True |
| GT12 | legs_at_gap_open | (-6.1, -8.1) | (-6.1, -8.1) | 0 | None | None | True |
| GT12 | fee_once_each | 0.2 | 0.2 | 0 | None | None | True |
| GT12 | overshoot_sum | 12.0 | 12.0 | 0 | None | None | True |
| GT13 | floor_half_zero | None | None | 0 | SINGLE_LOT_LIMITED | SINGLE_LOT_LIMITED | True |
| GT13 | two_lots_split | (1, 1) | (1, 1) | 0 | None | None | True |
| GT14 | profit_no_expand | 0.0 | 0.0 | 0 | None | None | True |
| GT14 | expand_rejected | None | None | 0 | OVER_BUDGET | OVER_BUDGET | True |
| GT15 | max_two_fills | 2 | 2 | 0 | None | None | True |
| GT15 | displaced_logged | ['C', 'D'] | ['C', 'D'] | 0 | None | None | True |
| GT15 | random_order_control_two | 2 | 2 | 0 | None | None | True |
| GT16 | reject:synthetic://SYN01/2024/bars | None | None | 0 | LOCKED_DOMAIN_PATTERN | LOCKED_DOMAIN_PATTERN | True |
| GT16 | reject:synthetic://SYN01/2025 | None | None | 0 | LOCKED_DOMAIN_PATTERN | LOCKED_DOMAIN_PATTERN | True |
| GT16 | reject:synthetic://SYN01/2026 | None | None | 0 | LOCKED_DOMAIN_PATTERN | LOCKED_DOMAIN_PATTERN | True |
| GT16 | reject:synthetic://RB/x | None | None | 0 | LOCKED_DOMAIN_SYMBOL | LOCKED_DOMAIN_SYMBOL | True |
| GT16 | reject:/fake/market-data/x | None | None | 0 | LOCKED_DOMAIN_NOT_SYNTHETIC | LOCKED_DOMAIN_NOT_SYNTHETIC | True |
| GT16 | fs_calls_zero | 0 | 0 | 0 | None | None | True |
| SEG01 | triple_a | (3, 5, 7) | (3.0, 5.0, 7.0) | 0 | None | None | True |
| SEG01 | triple_b | (3, 5, 7) | (3.0, 5.0, 7.0) | 0 | None | None | True |
| SEG01 | order_differs | True | True | 0 | None | None | True |
| SEG01 | highs_105_lows_100 | (105.0, 105.0, 100.0, 100.0) | (105.0, 105.0, 100.0, 100.0) | 0 | None | None | True |
| SEG01 | full_B0_claim_rejected | None | None | 0 | B0_NOT_IMPLIED_BY_TRIPLE | B0_NOT_IMPLIED_BY_TRIPLE | True |
| T01 | short_total_displacement | -9 | -9 | 0 | None | None | True |
| T01 | short_total_B | -9 | -9 | 0 | None | None | True |
| T01 | short_order_differs | True | True | 0 | None | None | True |
| T01 | B0_last20_equal | True | True | 0 | None | None | True |
| T01 | B0_TR14_equal | True | True | 0 | None | None | True |
| T01 | B0_ATR60_sum_equal | 67.5 | 67.5 | 0 | None | None | True |
| T01 | B0_ATR240_sum_equal | 325.0 | 325.0 | 0 | None | None | True |
| T01 | TR_independent_match | 67.5 | 67.5 | 0 | None | None | True |
| T01 | warmup_from_100 | 100.0 | 100.0 | 0 | None | None | True |
| T01 | B1_amplitude_order_differs | ([3.0, 1.0], [1.0, 3.0]) | ([3, 1], [1, 3]) | 0 | None | None | True |
| T01 | mut_warmup_altered | None | None | 0 | B0_MISMATCH | B0_MISMATCH | True |
| T02 | parent_A | (100, 103, 99, 102) | (100, 103, 99, 102) | 0 | None | None | True |
| T02 | parent_B | (100, 103, 99, 102) | (100, 103, 99, 102) | 0 | None | None | True |
| T02 | unordered_children_equal | True | True | 0 | None | None | True |
| T02 | first_high_A | True | True | 0 | None | None | True |
| T02 | first_high_B | False | False | 0 | None | None | True |
| T02 | parent_cannot_recover_order | None | None | 0 | ORDER_NOT_RECOVERABLE_FROM_PARENT | ORDER_NOT_RECOVERABLE_FROM_PARENT | True |
| T02 | mut_reverse_whole_ohlc | None | None | 0 | FAKE_ORDER_BY_REVERSAL | FAKE_ORDER_BY_REVERSAL | True |
| T03 | duration_5_vs_20 | (5, 20) | (5, 20) | 0 | None | None | True |
| T03 | endpoint_equal | 110.0 | 110.0 | 0 | None | None | True |
| T03 | post_t_parent_high_replaced_no_change | 'f29929c070ab' | 'f29929c070ab' | 0 | None | None | True |
| T03 | half_observed_no_final_duration | None | None | 0 | DURATION_NOT_KNOWN_AT_T | DURATION_NOT_KNOWN_AT_T | True |
| T04 | walls | (103.0, 98.0) | (103.0, 98.0) | 0 | None | None | True |
| T04 | D8_both | (2.0, 2.0) | (2.0, 2.0) | 0 | None | None | True |
| T04 | state_order | ('EARLY_BREAKDOWN', 'CLEAN_ADVANCE') | ('EARLY_BREAKDOWN', 'CLEAN_ADVANCE') | 0 | None | None | True |
| T04 | terminal_r | (3.0, 3.0) | (3.0, 3.0) | 0 | None | None | True |
| T04 | terminal_class | ('CONT', 'CONT') | ('CONT', 'CONT') | 0 | None | None | True |
| T04 | H32_complete_not_censored | (False, False) | (False, False) | 0 | None | None | True |
| T04 | same_bar_no_child_ambiguous | 'AMBIGUOUS_SAME_BAR' | 'AMBIGUOUS_SAME_BAR' | 0 | None | None | True |
| T04 | same_bar_child_resolves | 'EARLY_BREAKDOWN' | 'EARLY_BREAKDOWN' | 0 | None | None | True |
| T04 | short_path_censored | True | True | 0 | None | None | True |
| T05 | no_click_time_forged | None | None | 0 | NO_DECISION_POINT | NO_DECISION_POINT | True |
| T05 | card_window_2024_prefetch_reject | None | None | 0 | LOCKED_DOMAIN_PATTERN | LOCKED_DOMAIN_PATTERN | True |
| T05 | U_without_manual_unchanged | 'fa5bac0a9713' | 'fa5bac0a9713' | 0 | None | None | True |
| T05 | manual_field_into_U_rejected | None | None | 0 | FORBIDDEN_WORLD_INPUT | FORBIDDEN_WORLD_INPUT | True |
| T06 | oof_same_wave_other_tf | None | None | 0 | OOF_SAME_WAVE_LEAK | OOF_SAME_WAVE_LEAK | True |
| T06 | true_reversal_shifts_t | None | None | 0 | FUTURE_ANCHOR | FUTURE_ANCHOR | True |
| T06 | online_list_unchanged | ['e1', 'e2'] | ['e1', 'e2'] | 0 | None | None | True |
| T07 | selected_pool_illegal | None | None | 0 | SELECTED_POOL_ILLEGAL | SELECTED_POOL_ILLEGAL | True |
| T07 | all_exits_zero_direction | 0.0 | 0.0 | 0 | None | None | True |
| T07 | rebounds_exist_but_no_edge | True | True | 0 | None | None | True |
| T08 | both_in_denominator | 2 | 2 | 0 | None | None | True |
| T08 | per_segment_diff | (-1.0, 1.0) | (-1.0, 1.0) | 0 | None | None | True |
| T08 | opportunity_cost_once | 0.0 | 0.0 | 0 | None | None | True |
| T08 | mut_drop_unfilled | None | None | 0 | DENOMINATOR_DROP | DENOMINATOR_DROP | True |
| T08 | mut_reopen_H32 | None | None | 0 | H32_RESTART | H32_RESTART | True |
| T09 | pre_actionable_stop_kept | None | None | 0 | EV21_INELIGIBLE_KEEP_ORIGINAL | EV21_INELIGIBLE_KEEP_ORIGINAL | True |
| T09 | never_shrunk_alert_eligible | True | True | 0 | None | None | True |
| T09 | no_credit_after_exit | None | None | 0 | DOUBLE_COUNT_AFTER_EXIT | DOUBLE_COUNT_AFTER_EXIT | True |
| T10 | cap_after_loss_0.65 | 0.35 | 0.35 | 0 | None | None | True |
| T10 | cap_indep_formula | 0.35 | 0.35 | 0 | None | None | True |
| T10 | cap_after_loss_1.1 | 0.0 | 0.0 | 0 | None | None | True |
| T10 | cap_after_win | 0.5 | 0.5 | 0 | None | None | True |
| T10 | over_cap_rejected | None | None | 0 | OVER_BUDGET | OVER_BUDGET | True |
| T10 | lots_min_unit | 3 | 3 | 0 | None | None | True |
| T11 | breakeven_no_refund | 0.0 | 0.0 | 0 | None | None | True |
| T11 | same_symbol_second_tf | None | None | 0 | SAME_SYMBOL_HOLD | SAME_SYMBOL_HOLD | True |
| T11 | wave_key_spoof | None | None | 0 | WAVE_KEY_SPOOF_INVALID | WAVE_KEY_SPOOF_INVALID | True |
| T12 | R-H | 0.7 | 0.7 | 0 | None | None | True |
| T12 | H-F | 0.5 | 0.5 | 0 | None | None | True |
| T12 | R-F | 1.2 | 1.2 | 0 | None | None | True |
| T12 | decomp_0.7+0.5 | 1.2 | 1.2 | 0 | None | None | True |
| T12 | counter_full_wins_2R | -1.0 | -1.0 | 0 | None | None | True |
| T13 | single_lot_limited | None | None | 0 | SINGLE_LOT_LIMITED | SINGLE_LOT_LIMITED | True |
| T13 | not_recaptured_no_reentry | None | None | 0 | NO_REENTRY_COUNT_MISSED | NO_REENTRY_COUNT_MISSED | True |
| T13 | no_pullback_chase_allowed | 'APPLY_NEXT_LEGAL_COUNT_CHASE' | 'APPLY_NEXT_LEGAL_COUNT_CHASE' | 0 | None | None | True |
| T13 | budget_not_reset | 0.5 | 0.5 | 0 | None | None | True |
| T14 | cap_excludes_unfilled_exit | 0.4 | 0.4 | 0 | None | None | True |
| T14 | mut_prespend | None | None | 0 | PRESPEND_UNFILLED_EXIT | PRESPEND_UNFILLED_EXIT | True |
| T14 | priority_swap_fills | (['A'], ['B'], ['B'], ['A']) | (['A'], ['B'], ['B'], ['A']) | 0 | None | None | True |
| T14 | substitute_once | 0.5 | 0.5 | 0 | None | None | True |
| T15 | size_controlled_half | 0.75 | 0.75 | 0 | None | None | True |
| T15 | random_half_arm_logged | 4 | 4 | 0 | None | None | True |
| T15 | abandoned_strong_no_proxy | None | None | 0 | ABANDONED_ARM_CANNOT_PROXY | ABANDONED_ARM_CANNOT_PROXY | True |
| T16 | hold_vs_sell | 4.0 | 4.0 | 0 | None | None | True |
| T16 | buy_vs_cash | 4.0 | 4.0 | 0 | None | None | True |
| T16 | equal_zero_friction | 0.0 | 0.0 | 0 | None | None | True |
| T16 | cost_only_difference | -0.2 | -0.20000000000000018 | 1.67e-16 | None | None | True |
| X01 | publish_reject_unclosed | None | None | 0 | UNCLOSED_PARENT | UNCLOSED_PARENT | True |
| X01 | missing_child_reject | None | None | 0 | PARENT_INCOMPLETE | PARENT_INCOMPLETE | True |
| X01 | fallback_previous_parent | 3600 | 3600 | 0 | None | None | True |
| X01 | X01/duration_29 | 29 | 29 | 0 | None | None | True |
| X01 | X01/duration_35 | 35 | 35 | 0 | None | None | True |
| X01 | X01/duration_64 | 64 | 64 | 0 | None | None | True |
| X02 | alert_stream_unchanged | [5, 33, 71] | [5, 33, 71] | 0 | None | None | True |
| X02 | raw_hits_vary | (1, 3) | (1, 3) | 0 | None | None | True |
| X02 | random_raw_rate_grows | True | True | 0 | None | None | True |
| X02 | random_corrected_zero_w4 | 0.0 | 5.2180482157382354e-17 | 5.22e-17 | None | None | True |
| X02 | random_corrected_zero_w20 | 0.0 | 0.0 | 0 | None | None | True |
| X02 | locked_window | None | None | 0 | LOCKED_DOMAIN_PATTERN | LOCKED_DOMAIN_PATTERN | True |
| X03 | g_1.8 | 1.8 | 1.7999999999999972 | 2.89e-15 | None | None | True |
| X03 | h_0 | 0.0 | 0.0 | 0 | None | None | True |
| X03 | D8_0 | 0.0 | 0.0 | 0 | None | None | True |
| X03 | giveback_3.75 | 3.75 | 3.75 | 0 | None | None | True |
| X03 | bar9_outside_D8 | 0.0 | 0.0 | 0 | None | None | True |
| X03 | bar9_in_D32 | 1.5 | 1.5 | 0 | None | None | True |
| X03 | bar9_first_d | 9 | 9 | 0 | None | None | True |
| X03 | short_mirror_g | 1.8 | 1.7999999999999972 | 2.89e-15 | None | None | True |
| X03 | short_mirror_giveback | 3.75 | 3.75 | 0 | None | None | True |
| X04 | full_segments | 10 | 10 | 0 | None | None | True |
| X04 | stopped_before_first_alert | None | None | 0 | CANNOT_CLAIM_AVOIDED | CANNOT_CLAIM_AVOIDED | True |
| X04 | delayed_entry_no_reuse | None | None | 0 | DELAYED_ENTRY_NEW_TRAJECTORY | DELAYED_ENTRY_NEW_TRAJECTORY | True |
| X05 | half_then_full | None | None | 0 | OVER_BUDGET | OVER_BUDGET | True |
| X05 | leg_overshoot | (4.0, 2.0) | (4.0, 2.0) | 0 | None | None | True |
| X05 | reset_after_profit_rejected | None | None | 0 | OVER_BUDGET | OVER_BUDGET | True |
| X05 | sector_four | (2, 2) | (2, 2) | 0 | None | None | True |
| X05 | displaced_diff_once | 0.6 | 0.6000000000000001 | 1.11e-16 | None | None | True |
| X05 | exit_unfilled_no_release | 0.5 | 0.5 | 0 | None | None | True |
| X06 | fuse:synthetic://SYN01/hand_drawn/p1 | None | None | 0 | LOCKED_DOMAIN_PATTERN | LOCKED_DOMAIN_PATTERN | True |
| X06 | fuse:synthetic://SYN01/2024 | None | None | 0 | LOCKED_DOMAIN_PATTERN | LOCKED_DOMAIN_PATTERN | True |
| X06 | fuse:synthetic://CU/a | None | None | 0 | LOCKED_DOMAIN_SYMBOL | LOCKED_DOMAIN_SYMBOL | True |
| X06 | new_version_steals_old | None | None | 0 | STALE_FORECAST_VERSION | STALE_FORECAST_VERSION | True |
| X06 | H20_cut_not_whitelist | None | None | 0 | LOCKED_DOMAIN_SYMBOL | LOCKED_DOMAIN_SYMBOL | True |
| B01 | 3h_stop | 'STOP_INCREMENT' | 'STOP_INCREMENT' | 0 | None | None | True |
| B01 | 12ch_stop | 'STOP_INCREMENT' | 'STOP_INCREMENT' | 0 | None | None | True |
| B01 | 2h8ch_eligible | 'ELIGIBLE' | 'ELIGIBLE' | 0 | None | None | True |
| B02 | p02_rejects_none | [] | [] | 0 | None | None | True |
| B02 | p009_passes_first | [0] | [0] | 0 | None | None | True |
| B02 | delete_four_detected | None | None | 0 | SLOT_DELETED | SLOT_DELETED | True |
| B02 | fwer_5_indep | 0.2262 | 0.2262 | 0 | None | None | True |
| B03 | full_pool | 4 | 4 | 0 | None | None | True |
| B03 | paired | 1 | 1 | 0 | None | None | True |
| B03 | same_last_close_diff_mean | (104.0, 101.0, 103.0) | (104.0, 101.0, 103.0) | 0 | None | None | True |
| B03 | publish_time_checked | None | None | 0 | NOT_PUBLISHED | NOT_PUBLISHED | True |
| B04 | intersections | (2, 1, 1) | (2, 1, 1) | 0 | None | None | True |
| B04 | main_table_3 | 3 | 3 | 0 | None | None | True |
| B04 | c_stop_not_improvement | None | None | 0 | NOT_IN_FILL_INTERSECTION | NOT_IN_FILL_INTERSECTION | True |
| B05 | ++ | (1.0, 0.0) | (1, 0.0) | 0 | None | None | True |
| B05 | -- | (0.0, -1.0) | (-0.0, -1) | 0 | None | None | True |
| B05 | mirror_invariant | (0.48999999999999994, 0.12) | (0.48999999999999994, 0.12) | 0 | None | None | True |
| B05 | zero_boundary | (0.0, 0.0) | (0.0, 0.0) | 0 | None | None | True |
| B05 | mut_foldmean_as_zero | None | None | 0 | NONPHYSICAL_ZERO | NONPHYSICAL_ZERO | True |
| B06 | neg_ratios_value | 0.625 | 0.625 | 0 | None | None | True |
| B06 | neg_blocked | 'NO_EFFICIENCY_CLAIM_NONPOSITIVE_NET' | 'NO_EFFICIENCY_CLAIM_NONPOSITIVE_NET' | 0 | None | None | True |
| B06 | positive_ok | ('ELIGIBLE', 0.1) | ('ELIGIBLE', 0.1) | 0 | None | None | True |
| B06 | zero_occupancy | None | None | 0 | ZERO_OCCUPANCY | ZERO_OCCUPANCY | True |
| B06 | negative_resample_kept | (-0.2, 0.1) | (-0.2, 0.1) | 0 | None | None | True |
| B07 | raw_diff | 0.01 | 0.010000000000000009 | 8.67e-18 | None | None | True |
| B07 | dstar_zero | 0.0 | 0.0 | 0 | None | None | True |
| B07 | zero_den | None | None | 0 | ZERO_DENOMINATOR | ZERO_DENOMINATOR | True |

## 3 三视图与七表

| 检查 | 通过 |
|---|---|
| truncate_vs_full_future | True |
| replace_next_bar | True |
| replace_next_bar_truth_changes | True |
| fills_and_account_change | True |
| manual_fake_field | True |
| exit_flag_as_feature | True |
| unclosed_parent | True |
| known_field_change_anti_constant | True |
| future_field_into_trace | True |
| dup_key | True |
| multi_writer | True |
| clock_same_second_ordered | True |
| clock_same_second_unordered | True |
| clock_fill_before_order | True |
| mirror_label_equal | True |
| mirror_same_group_fold | True |

## 4 接线 40 ID（8 环境 × 5）

| ID | 路线 | 实际路线 | 行数 | 种子串 | 可交换权重 |
|---|---|---|---|---|---|
| N0-01 | v3A | v3A | 204 | `20261216|EV00_SMOKE_D12|N0|01` | 1.0 |
| N0-02 | v3A | v3A | 183 | `20261216|EV00_SMOKE_D12|N0|02` | 1.0 |
| N0-03 | v3A | v3A | 187 | `20261216|EV00_SMOKE_D12|N0|03` | 1.0 |
| N0-04 | v3A | v3A | 162 | `20261216|EV00_SMOKE_D12|N0|04` | 1.0 |
| N0-05 | v3A | v3A | 225 | `20261216|EV00_SMOKE_D12|N0|05` | 1.0 |
| N1-01 | v3A_if_exch | v3A | 165 | `20261216|EV00_SMOKE_D12|N1|01` | 1.0 |
| N1-02 | v3A_if_exch | v3A | 176 | `20261216|EV00_SMOKE_D12|N1|02` | 1.0 |
| N1-03 | v3A_if_exch | v3A | 181 | `20261216|EV00_SMOKE_D12|N1|03` | 1.0 |
| N1-04 | v3A_if_exch | v3A | 182 | `20261216|EV00_SMOKE_D12|N1|04` | 1.0 |
| N1-05 | v3A_if_exch | v3A | 182 | `20261216|EV00_SMOKE_D12|N1|05` | 1.0 |
| N2-01 | v3B | v3B | 195 | `20261216|EV00_SMOKE_D12|N2|01` | - |
| N2-02 | v3B | v3B | 190 | `20261216|EV00_SMOKE_D12|N2|02` | - |
| N2-03 | v3B | v3B | 175 | `20261216|EV00_SMOKE_D12|N2|03` | - |
| N2-04 | v3B | v3B | 163 | `20261216|EV00_SMOKE_D12|N2|04` | - |
| N2-05 | v3B | v3B | 157 | `20261216|EV00_SMOKE_D12|N2|05` | - |
| N2STEP-01 | v3B | v3B | 149 | `20261216|EV00_SMOKE_D12|N2STEP|01` | - |
| N2STEP-02 | v3B | v3B | 168 | `20261216|EV00_SMOKE_D12|N2STEP|02` | - |
| N2STEP-03 | v3B | v3B | 192 | `20261216|EV00_SMOKE_D12|N2STEP|03` | - |
| N2STEP-04 | v3B | v3B | 155 | `20261216|EV00_SMOKE_D12|N2STEP|04` | - |
| N2STEP-05 | v3B | v3B | 165 | `20261216|EV00_SMOKE_D12|N2STEP|05` | - |
| N3-01 | v3A_if_exch | v3B (exchange weight <0.8 -> reject A) | 191 | `20261216|EV00_SMOKE_D12|N3|01` | 0.17801 |
| N3-02 | v3A_if_exch | v3B (exchange weight <0.8 -> reject A) | 163 | `20261216|EV00_SMOKE_D12|N3|02` | 0.134969 |
| N3-03 | v3A_if_exch | v3B (exchange weight <0.8 -> reject A) | 167 | `20261216|EV00_SMOKE_D12|N3|03` | 0.143713 |
| N3-04 | v3A_if_exch | v3B (exchange weight <0.8 -> reject A) | 198 | `20261216|EV00_SMOKE_D12|N3|04` | 0.212121 |
| N3-05 | v3A_if_exch | v3B (exchange weight <0.8 -> reject A) | 210 | `20261216|EV00_SMOKE_D12|N3|05` | 0.0 |
| N4-01 | v3B | v3B | 181 | `20261216|EV00_SMOKE_D12|N4|01` | - |
| N4-02 | v3B | v3B | 187 | `20261216|EV00_SMOKE_D12|N4|02` | - |
| N4-03 | v3B | v3B | 217 | `20261216|EV00_SMOKE_D12|N4|03` | - |
| N4-04 | v3B | v3B | 205 | `20261216|EV00_SMOKE_D12|N4|04` | - |
| N4-05 | v3B | v3B | 219 | `20261216|EV00_SMOKE_D12|N4|05` | - |
| P1-01 | P1_readout | P1_readout | 190 | `20261216|EV00_SMOKE_D12|P1|01` | - |
| P1-02 | P1_readout | P1_readout | 190 | `20261216|EV00_SMOKE_D12|P1|02` | - |
| P1-03 | P1_readout | P1_readout | 170 | `20261216|EV00_SMOKE_D12|P1|03` | - |
| P1-04 | P1_readout | P1_readout | 173 | `20261216|EV00_SMOKE_D12|P1|04` | - |
| P1-05 | P1_readout | P1_readout | 194 | `20261216|EV00_SMOKE_D12|P1|05` | - |
| P2-01 | v3B | v3B | 176 | `20261216|EV00_SMOKE_D12|P2|01` | - |
| P2-02 | v3B | v3B | 182 | `20261216|EV00_SMOKE_D12|P2|02` | - |
| P2-03 | v3B | v3B | 217 | `20261216|EV00_SMOKE_D12|P2|03` | - |
| P2-04 | v3B | v3B | 197 | `20261216|EV00_SMOKE_D12|P2|04` | - |
| P2-05 | v3B | v3B | 152 | `20261216|EV00_SMOKE_D12|P2|05` | - |

### 接线变异

| 变异 | 应拒 | 实拒 | 通过 |
|---|---|---|---|
| unequal_length_splice | UNEQUAL_BLOCK | UNEQUAL_BLOCK | True |
| cross_fold_donor | CROSS_FOLD_DONOR | CROSS_FOLD_DONOR | True |
| duplicate_or_omission | NOT_BIJECTION | NOT_BIJECTION | True |
| single_side_reselect | ASYMMETRIC_RESELECT | ASYMMETRIC_RESELECT | True |
| frozen_winner | FROZEN_WINNER | FROZEN_WINNER | True |
| label_tamper | LABEL_HASH_MISMATCH | LABEL_HASH_MISMATCH | True |
| no_exchange_space | NO_EXCHANGE_SPACE | NO_EXCHANGE_SPACE | True |
| exchangeable_positive | None | None | True |
| input_change_changes_selection | None | None | True |

## 5 Wilson（人工计数，绝不计作实测）

| 类型 | k | 下界 | 上界 | 期望 | 实判 | 通过 |
|---|---|---|---|---|---|---|
| false_positive | 126 | 0.0531668995 | 0.0745085998 | PASS | PASS | True |
| false_positive | 127 | 0.0536268561 | 0.0750467261 | HOLD | HOLD | True |
| false_positive | 173 | 0.0749594458 | 0.0996259523 | HOLD | HOLD | True |
| false_positive | 174 | 0.0754264732 | 0.1001570078 | FAIL | FAIL | True |
| power | 1564 | 0.7633734089 | 0.7995453764 | FAIL | FAIL | True |
| power | 1565 | 0.7638873866 | 0.8000294817 | HOLD | HOLD | True |
| power | 1635 | 0.7999685144 | 0.8338141606 | HOLD | HOLD | True |
| power | 1636 | 0.8004855285 | 0.8342952294 | PASS | PASS | True |
| 无票:mixed_env | - | - | - | NO_FORMAL_VOTE_MIXED_ENV | NO_FORMAL_VOTE_MIXED_ENV | True |
| 无票:n200 | - | - | - | NO_FORMAL_VOTE_N | NO_FORMAL_VOTE_N | True |
| 无票:dup_rounds | - | - | - | NO_FORMAL_VOTE_ROUNDS | NO_FORMAL_VOTE_ROUNDS | True |
| 无票:missing_rounds | - | - | - | NO_FORMAL_VOTE_ROUNDS | NO_FORMAL_VOTE_ROUNDS | True |

## 6 未运行与边界

- 正式校准（N=2,000）、N=200、20,000 重采、真实行情、模型训练、策略回测：全部 NOT_RUN。
- 科学结论：CALIBRATION_NOT_RUN / MARKET_NOT_TESTED；执行权限：NEXT_NONE。
