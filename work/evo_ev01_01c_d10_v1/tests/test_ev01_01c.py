"""Pure Python >= 3.9 stdlib unit tests for LC5-EVO-D1.2 / 01c / EV01 D10 core contracts."""

from __future__ import annotations

import unittest

from ev01.core_contracts import (
    ALLOWED_CLOCK_EDGES_COLUMNS,
    D_CUTOFF_SHANGHAI_SEC,
    DOMESTIC_ALLOWED_10,
    EV01Reject,
    assert_zero_forbidden_modules,
    build_synthetic_d10_edge_twins,
    build_v1_vol_features_with_fallback,
    classify_segment_bar_first_reject,
    compute_causal_indicators_pure,
    compute_cost_envelope_from_atr60,
    compute_d10_pooled_cost_envelope,
    compute_isolated_maturity_upper_bounds,
    compute_parametric_mde_d10,
    compute_sync_30d_block_id,
    evaluate_step_up_tiers,
    guard_01c_market_path,
    guard_clock_edges_columns,
    guard_cutoff_shanghai,
    guard_d10_symbol,
    guard_zero_y_columns,
    inv_norm_cdf,
    norm_cdf,
    resolve_asof_parent_240m,
    ts_to_accounting_year_and_fold,
    verify_conservation_bucket,
)


class TestEV0101CD10Contracts(unittest.TestCase):
    def test_01_d10_symbol_whitelist_allows_all_10_and_blocks_t5_gold_non_d10(self) -> None:
        for s in DOMESTIC_ALLOWED_10:
            self.assertEqual(guard_d10_symbol(s), s)
        self.assertEqual(guard_d10_symbol("CZCE_SA005__2020"), "CZCE.SA")
        self.assertEqual(guard_d10_symbol("DCE.lh2109"), "DCE.lh")
        self.assertEqual(guard_d10_symbol("INE.sc1809"), "INE.sc")
        self.assertEqual(guard_d10_symbol("SHFE_ni1605"), "SHFE.ni")

        for t5 in ("CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"):
            with self.assertRaises(EV01Reject) as ctx:
                guard_d10_symbol(t5)
            self.assertEqual(ctx.exception.code, "FORBIDDEN_TRANSFER_T5_SYMBOL")

        for gs in ("SHFE.au", "SHFE.ag"):
            with self.assertRaises(EV01Reject) as ctx:
                guard_d10_symbol(gs)
            self.assertEqual(ctx.exception.code, "FORBIDDEN_GOLD_SILVER_SYMBOL")

        for bad in ("RB", "SHFE.rb", "CZCE.FG", "CZCE.MA", "DCE.m"):
            with self.assertRaises(EV01Reject) as ctx:
                guard_d10_symbol(bad)
            self.assertEqual(ctx.exception.code, "SYMBOL_NOT_IN_D_WHITELIST_10")

    def test_02_market_path_guard_enforces_symbol_match_and_blocks_locked_domains(self) -> None:
        ok_p = "market-data/tq-pro-archive/raw_tq/futures_contracts/INE_sc/INE_sc1809/1m.parquet"
        self.assertEqual(guard_01c_market_path(ok_p, "INE.sc"), ok_p)

        # Cross-symbol path mismatch blocked
        with self.assertRaises(EV01Reject) as ctx_x:
            guard_01c_market_path(ok_p, "CZCE.SA")
        self.assertEqual(ctx_x.exception.code, "PATH_NOT_IN_01C_D10_WHITELIST")

        for bad in (
            "../secret",
            "/abs/path.parquet",
            "strategy-research-v2/cards.json",
            "market-data/curated/mt4/EURUSD.parquet",
            "runs/wo_inc01_20261215/local_cache/d1_meta.parquet",
            "work/e01_data_bridge_v1/d_only_cache/u_fullbar_60m_endpoint_index_D_only.parquet",
            "work/evo_ev01_01b_pilot_v1/d_only_local/clock_edges.parquet",
            "work/evo_ev00_sandbox_v2/EV00_01A_REV2_REVIEW.zip",
            "market-data/tq-pro-archive/raw_tq/futures_contracts/INE_sc/INE_sc2409__2024/1m.parquet",
        ):
            with self.assertRaises(EV01Reject):
                guard_01c_market_path(bad, "INE.sc")

    def test_03_dual_clock_edges_whitelist_and_forbidden_y_blacklist_adv_01b_rt_02(self) -> None:
        self.assertEqual(guard_clock_edges_columns(ALLOWED_CLOCK_EDGES_COLUMNS), list(ALLOWED_CLOCK_EDGES_COLUMNS))

        # Blacklisted Y/outcome field raises FORBIDDEN_Y_OR_OUTCOME_FIELD first
        for ycol in ("y_primary", "d8", "r_h32", "four_state_proportions", "position_pnl", "split_lot_count", "outer_fold_label"):
            with self.assertRaises(EV01Reject) as ctx_y:
                guard_clock_edges_columns(list(ALLOWED_CLOCK_EDGES_COLUMNS) + [ycol])
            self.assertEqual(ctx_y.exception.code, "FORBIDDEN_Y_OR_OUTCOME_FIELD")

        # Unknown non-Y field raises UNWHITELISTED_CLOCK_EDGES_COLUMN
        with self.assertRaises(EV01Reject) as ctx_u:
            guard_clock_edges_columns(list(ALLOWED_CLOCK_EDGES_COLUMNS) + ["raw_ohlc_close"])
        self.assertEqual(ctx_u.exception.code, "UNWHITELISTED_CLOCK_EDGES_COLUMN")

        # Missing required column raises MISSING_OR_MISORDERED_CLOCK_EDGES_COLUMNS
        with self.assertRaises(EV01Reject) as ctx_m:
            guard_clock_edges_columns(list(ALLOWED_CLOCK_EDGES_COLUMNS[:-1]), require_exact_schema=True)
        self.assertEqual(ctx_m.exception.code, "MISSING_OR_MISORDERED_CLOCK_EDGES_COLUMNS")

    def test_04_cutoff_and_accounting_year_guards(self) -> None:
        self.assertEqual(guard_cutoff_shanghai(D_CUTOFF_SHANGHAI_SEC - 1), D_CUTOFF_SHANGHAI_SEC - 1)
        with self.assertRaises(EV01Reject) as ctx_cut:
            guard_cutoff_shanghai(D_CUTOFF_SHANGHAI_SEC)
        self.assertEqual(ctx_cut.exception.code, "POST_2023_CUTOFF_BREACH")

        # Pre-2016 own-contract warmup bar (is_active_main=False) maps to (2016, train_2016_2019), but active bar before 2016 fails
        self.assertEqual(ts_to_accounting_year_and_fold(1450000000, is_active_main=False), (2016, "train_2016_2019"))
        with self.assertRaises(EV01Reject) as ctx_pre:
            ts_to_accounting_year_and_fold(1450000000, is_active_main=True)
        self.assertEqual(ctx_pre.exception.code, "OUT_OF_D_FOLD_YEAR")

    def test_05_sys_modules_guard_blocks_legacy_packages(self) -> None:
        res = assert_zero_forbidden_modules({"sys": object(), "json": object()})
        self.assertTrue(res["passed"])
        for mod in ("e08_backtest.core_v1", "quant_lib.self_learner", "data_adapter", "test_core_v1"):
            with self.assertRaises(EV01Reject) as ctx:
                assert_zero_forbidden_modules({"sys": object(), mod: object()})
            self.assertEqual(ctx.exception.code, "FORBIDDEN_MODULE_IMPORTED")

    def test_06_causal_indicators_and_cross_contract_splice_block(self) -> None:
        o = [100.0 + i * 0.5 for i in range(70)]
        h = [x + 2.0 for x in o]
        l = [x - 1.0 for x in o]
        c = [x + 0.5 for x in o]
        inds = compute_causal_indicators_pure(o, h, l, c, ["DCE.jm1605"] * 70)
        self.assertIsNone(inds["ATR60"][59])
        self.assertAlmostEqual(float(inds["ATR60"][60]), 3.0, places=12)  # type: ignore[arg-type]
        self.assertIsNone(inds["ATR240"][60])

        with self.assertRaises(EV01Reject) as ctx:
            compute_causal_indicators_pure([100.0, 101.0], [102.0, 103.0], [99.0, 100.0], [101.0, 102.0], ["C1", "C2"])
        self.assertEqual(ctx.exception.code, "CROSS_CONTRACT_SPLICE")

    def test_07_v1_vol_fallback_preserves_u_pool_and_forbids_fake_zero(self) -> None:
        fb = build_v1_vol_features_with_fallback(atr14=2.5, atr60=3.0, atr240=None)
        self.assertTrue(fb["eligible_in_u_pool"])
        self.assertFalse(fb["mask_atr240"])
        self.assertIsNone(fb["log_atr60_over_atr240"])
        self.assertEqual(fb["fallback_mode"], "V0_SHORT_WINDOW_FALLBACK")

    def test_08_asof_parent_240m_supports_parent_available_ts_adv_01b_rt_02(self) -> None:
        # Bar 0 closed & published at 1500014400; Bar 1 closed at 1500028800 but delayed publish until 1500029100
        p_open = [1500000000, 1500014400]
        p_close = [1500014400, 1500028800]
        p_avail = [1500014400, 1500029100]

        res_late = resolve_asof_parent_240m(1500028900, "C1", p_open, p_close, ["C1", "C1"], parent_available_ts=p_avail)
        self.assertTrue(res_late["has_closed_parent_240m"])
        self.assertEqual(res_late["parent_idx"], 0)
        self.assertTrue(res_late["late_published_parent_intercepted"])
        self.assertEqual(res_late["intercepted_late_parent_idx"], 1)

        res_arrived = resolve_asof_parent_240m(1500029100, "C1", p_open, p_close, ["C1", "C1"], parent_available_ts=p_avail)
        self.assertEqual(res_arrived["parent_idx"], 1)
        self.assertFalse(res_arrived["late_published_parent_intercepted"])

        with self.assertRaises(EV01Reject) as ctx_b:
            resolve_asof_parent_240m(1500029100, "C1", [1500000000], [1500014400], parent_available_ts=[1500014300])
        self.assertEqual(ctx_b.exception.code, "PARENT_AVAILABLE_BEFORE_CLOSE")

    def test_09_isolated_maturity_upper_bound_rejects_future_prices(self) -> None:
        cts = [1600000000 + 3600 * i for i in range(50)]
        ub = compute_isolated_maturity_upper_bounds(10, 35, cts)
        self.assertTrue(ub["h8_same_contract_lt2024_upper_bound"])
        self.assertTrue(ub["h32_same_contract_lt2024_upper_bound"])
        self.assertFalse(ub["h32_within_dom_window_upper_bound"])

        with self.assertRaises(EV01Reject) as ctx:
            compute_isolated_maturity_upper_bounds(10, 35, cts, future_prices_forbidden_guard=[100.0])
        self.assertEqual(ctx.exception.code, "FUTURE_PRICE_PASSED_TO_MATURITY_INDEX")

    def test_10_sync_30d_calendar_block_id_and_conservation_verifier(self) -> None:
        self.assertEqual(compute_sync_30d_block_id(1451606400), 0)
        self.assertEqual(compute_sync_30d_block_id(1451606400 + 30 * 86400), 1)

        bkt = {
            "segment_source_bars": 100,
            "active_main_source_bars": 70,
            "eligible_bars": 60,
            "segment_first_rejects": {
                "REJ_01_POST_CUTOFF_OR_BAD_CLOCK": 0,
                "REJ_02_PRE_MAIN_OWN_WARMUP_WINDOW": 20,
                "REJ_03_POST_MAIN_ROLLED_OUT_WINDOW": 10,
                "REJ_04_NONFINITE_OR_NONPOS_OHLC": 0,
                "REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60": 10,
                "REJ_06_NONPOSITIVE_ATR60": 0,
            },
            "active_first_rejects": {
                "REJ_04_NONFINITE_OR_NONPOS_OHLC": 0,
                "REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60": 10,
                "REJ_06_NONPOSITIVE_ATR60": 0,
            },
            "active_bidirectional_candidate_endpoints": 140,
            "eligible_bidirectional_endpoints": 120,
            "rejected_bidirectional_endpoints": 20,
        }
        verify_conservation_bucket(bkt, "TEST_OK")
        with self.assertRaises(EV01Reject) as ctx:
            verify_conservation_bucket(dict(bkt, eligible_bars=59), "TEST_BAD")
        self.assertEqual(ctx.exception.code, "CONSERVATION_IDENTITY_BROKEN")

    def test_11_synthetic_d10_four_edge_twins_all_pass(self) -> None:
        twins = build_synthetic_d10_edge_twins()
        self.assertEqual(len(twins), 4)
        for k, v in twins.items():
            self.assertTrue(v["passed"], msg=k)

    def test_12_step_up_tiers_and_d10_parametric_mde_blind_stops(self) -> None:
        for p in (0.001, 0.025, 0.20, 0.50, 0.80, 0.975, 0.995):
            z = inv_norm_cdf(p)
            self.assertLessEqual(abs(norm_cdf(z) - p), 1e-14)

        su = evaluate_step_up_tiers(se=0.015, z_alpha=inv_norm_cdf(1.0 - 0.05 / 6.0), delta_gate=0.050)
        self.assertIn("d", su["first_passing_tier"])
        self.assertIn("d", su["highest_failing_tier"])

        folds_bars = {"train_2016_2019": 47000, "val_2020": 13300, "val_2021": 15800, "val_2022": 15700, "val_2023": 15700}
        b32_a = {"train_2016_2019": 1470, "val_2020": 418, "val_2021": 495, "val_2022": 492, "val_2023": 493}
        b32_i = {"train_2016_2019": 1462, "val_2020": 410, "val_2021": 486, "val_2022": 483, "val_2023": 493}
        bsym30 = {"train_2016_2019": 340, "val_2020": 108, "val_2021": 121, "val_2022": 121, "val_2023": 121}
        bsync30 = {"train_2016_2019": 49, "val_2020": 12, "val_2021": 12, "val_2022": 12, "val_2023": 12}
        ps = {s: {"eligible_bars_total": 10000, "blocks_32_total": 330, "min_fold_eligible_bars": 1200, "max_val_fold_blocks_32": 50} for s in DOMESTIC_ALLOWED_10}
        ps["DCE.lh"]["min_fold_eligible_bars"] = 0

        mde = compute_parametric_mde_d10(
            n_eligible_bars_by_fold=folds_bars,
            blocks_32_anchor_by_fold=b32_a,
            blocks_32_strict_interior_by_fold=b32_i,
            blocks_sym_30d_by_fold=bsym30,
            blocks_sync_30d_by_fold=bsync30,
            per_symbol_summary=ps,
            d10_layer1_hold_subdomains=["MA600", "dMA600"],
            n_e01_layer2_hold_slots=18,
        )
        self.assertFalse(mde["real_y_used"])
        self.assertFalse(mde["formal_power_claimed"])
        self.assertEqual(len(mde["continuous_g3_mde_curves"]), 180)
        self.assertEqual(len(mde["binary_and_g1_auc_mde_curves"]), 240)
        pg = mde["d12_sec3_4_capacity_gates_and_blind_stops"]["pooled_d10_u60m_primary_branch"]
        self.assertTrue(pg["clears_u20_ev10_ev16_blind_capacity_gates"])
        stops = mde["d12_sec3_4_capacity_gates_and_blind_stops"]["subbranch_blind_stops_and_scientific_holds"]
        self.assertEqual(stops[0]["action"], "BLIND_STOP")
        self.assertTrue(stops[0]["below_sec3_4_gate"])

    def test_13_d10_pooled_cost_envelope_all_10_symbols_strict_monotonic(self) -> None:
        specs = {
            s: {"tick": 1.0 + idx * 0.5, "fee_intraday_ticks": 0.2 + 0.05 * idx, "fee_overnight_ticks": 0.25 + 0.05 * idx}
            for idx, s in enumerate(DOMESTIC_ALLOWED_10)
        }
        atr_map = {s: {"2021": [20.0, 30.0, 40.0], "2022": [25.0, 35.0, 50.0]} for s in DOMESTIC_ALLOWED_10}
        ce = compute_d10_pooled_cost_envelope(specs_by_symbol=specs, atr60_by_symbol_year=atr_map, fee_buffer_mult=1.03)
        self.assertFalse(ce["future_prices_used"])
        self.assertTrue(ce["all_10_symbols_strict_monotonic_0t_lt_1t_lt_2t"])
        ov = ce["d10_pooled_2016_2023"]
        self.assertLess(ov["cost_0t_over_atr60"]["p50"], ov["cost_1t_over_atr60"]["p50"])
        self.assertLess(ov["cost_1t_over_atr60"]["p50"], ov["cost_2t_over_atr60"]["p50"])


if __name__ == "__main__":
    unittest.main()
