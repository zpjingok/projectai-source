"""Pure Python >= 3.9 stdlib unit tests for LC5-EVO-D1.2 / 01b / EV01 core contracts."""

from __future__ import annotations

import math
import unittest

from ev01.core_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    EV01Reject,
    SEGMENT_FIRST_REJECT_ORDER,
    assert_zero_forbidden_modules,
    build_synthetic_three_edge_twins,
    build_v1_vol_features_with_fallback,
    classify_segment_bar_first_reject,
    compute_causal_indicators_pure,
    compute_cost_envelope_from_atr60,
    compute_isolated_maturity_upper_bounds,
    compute_parametric_mde_grid,
    guard_01b_market_path,
    guard_01b_symbol,
    guard_cutoff_shanghai,
    guard_zero_y_columns,
    inv_norm_cdf,
    norm_cdf,
    resolve_asof_parent_240m,
    verify_conservation_bucket,
)


class TestEV0101BContracts(unittest.TestCase):
    def test_01_symbol_whitelist_blocks_rb_t5_gold_and_other_d10(self) -> None:
        self.assertEqual(guard_01b_symbol("CZCE.OI"), "CZCE.OI")
        self.assertEqual(guard_01b_symbol("CZCE_OI905__2019"), "CZCE.OI")

        with self.assertRaises(EV01Reject) as ctx_rb:
            guard_01b_symbol("RB")
        self.assertEqual(ctx_rb.exception.code, "SYMBOL_NOT_IN_D_WHITELIST_10")

        with self.assertRaises(EV01Reject) as ctx_shfe_rb:
            guard_01b_symbol("SHFE.rb")
        self.assertEqual(ctx_shfe_rb.exception.code, "SYMBOL_NOT_IN_D_WHITELIST_10")

        with self.assertRaises(EV01Reject) as ctx_t5:
            guard_01b_symbol("CFFEX.IM")
        self.assertEqual(ctx_t5.exception.code, "FORBIDDEN_TRANSFER_T5_SYMBOL")

        with self.assertRaises(EV01Reject) as ctx_au:
            guard_01b_symbol("SHFE.au")
        self.assertEqual(ctx_au.exception.code, "FORBIDDEN_GOLD_SILVER_SYMBOL")

        with self.assertRaises(EV01Reject) as ctx_sa:
            guard_01b_symbol("CZCE.SA")
        self.assertEqual(ctx_sa.exception.code, "OUT_OF_01B_SINGLE_SYMBOL_SCOPE")

    def test_02_market_path_guard_blocks_locked_domains_and_siblings(self) -> None:
        ok_p = "market-data/tq-pro-archive/raw_tq/futures_contracts/CZCE_OI/CZCE_OI001/1m.parquet"
        self.assertEqual(guard_01b_market_path(ok_p), ok_p)

        for bad in (
            "../secret",
            "strategy-research-v2/cards.json",
            "market-data/curated/mt4/EURUSD.parquet",
            "runs/wo_inc01_20261215/local_cache/d1_meta.parquet",
            "work/e01_data_bridge_v1/d_only_cache/u_fullbar_60m_endpoint_index_D_only.parquet",
            "work/evo_ev00_sandbox_v1/EV00_01A_REVIEW.zip",
            "work/evo_ev00_sandbox_v2/EV00_01A_REV2_REVIEW.zip",
            "market-data/tq-pro-archive/raw_tq/futures_contracts/CZCE_OI/CZCE_OI409__2024/1m.parquet",
            "market-data/tq-pro-archive/raw_tq/futures_contracts/DCE_p/DCE_p2005/1m.parquet",
        ):
            with self.assertRaises(EV01Reject):
                guard_01b_market_path(bad)

    def test_03_cutoff_and_zero_y_column_guards(self) -> None:
        self.assertEqual(guard_cutoff_shanghai(D_CUTOFF_SHANGHAI_SEC - 1), D_CUTOFF_SHANGHAI_SEC - 1)
        with self.assertRaises(EV01Reject) as ctx_cut:
            guard_cutoff_shanghai(D_CUTOFF_SHANGHAI_SEC)
        self.assertEqual(ctx_cut.exception.code, "POST_2023_CUTOFF_BREACH")

        self.assertEqual(guard_zero_y_columns(["open_ts", "close_ts", "open"]), ["open_ts", "close_ts", "open"])
        for ycol in ("y_primary", "outcome_end_ts", "d8", "r_h32", "forensic_class_strict", "lots_split_count"):
            with self.assertRaises(EV01Reject) as ctx_y:
                guard_zero_y_columns(["open_ts", ycol])
            self.assertEqual(ctx_y.exception.code, "FORBIDDEN_Y_OR_OUTCOME_FIELD")

    def test_04_sys_modules_guard_blocks_legacy_packages(self) -> None:
        res = assert_zero_forbidden_modules({"sys": object(), "json": object()})
        self.assertTrue(res["passed"])
        for mod in ("e08_backtest.core_v1", "quant_lib.self_learner", "data_adapter", "test_core_v1"):
            with self.assertRaises(EV01Reject) as ctx:
                assert_zero_forbidden_modules({"sys": object(), mod: object()})
            self.assertEqual(ctx.exception.code, "FORBIDDEN_MODULE_IMPORTED")

    def test_05_causal_indicators_and_cross_contract_splice_block(self) -> None:
        o = [100.0 + i * 0.5 for i in range(70)]
        h = [x + 2.0 for x in o]
        l = [x - 1.0 for x in o]
        c = [x + 0.5 for x in o]
        inds = compute_causal_indicators_pure(o, h, l, c, ["CZCE.OI901"] * 70)
        self.assertIsNone(inds["ATR60"][59])
        self.assertIsNotNone(inds["ATR60"][60])
        self.assertAlmostEqual(float(inds["ATR60"][60]), 3.0, places=12)  # type: ignore[arg-type]
        self.assertIsNone(inds["ATR240"][60])

        with self.assertRaises(EV01Reject) as ctx:
            compute_causal_indicators_pure([100.0, 101.0], [102.0, 103.0], [99.0, 100.0], [101.0, 102.0], ["C1", "C2"])
        self.assertEqual(ctx.exception.code, "CROSS_CONTRACT_SPLICE")

    def test_06_v1_vol_fallback_preserves_u_pool_and_forbids_fake_zero(self) -> None:
        fb = build_v1_vol_features_with_fallback(atr14=2.5, atr60=3.0, atr240=None)
        self.assertTrue(fb["eligible_in_u_pool"])
        self.assertFalse(fb["mask_atr240"])
        self.assertIsNone(fb["log_atr60_over_atr240"])
        self.assertEqual(fb["fallback_mode"], "V0_SHORT_WINDOW_FALLBACK")

    def test_07_asof_parent_240m_intercepts_unclosed_and_falls_back(self) -> None:
        res = resolve_asof_parent_240m(1500018000, "C1", [1500000000, 1500014400], [1500014400, 1500028800], ["C1", "C1"])
        self.assertTrue(res["has_closed_parent_240m"])
        self.assertEqual(res["parent_idx"], 0)
        self.assertEqual(res["clock_delay_sec"], 3600)
        self.assertTrue(res["unclosed_current_240m_intercepted"])

        with self.assertRaises(EV01Reject) as ctx_x:
            resolve_asof_parent_240m(1500018000, "C1", [1500000000], [1500014400], ["C2"])
        self.assertEqual(ctx_x.exception.code, "CROSS_CONTRACT_PARENT_FORBIDDEN")

    def test_08_isolated_maturity_upper_bound_rejects_future_prices(self) -> None:
        cts = [1600000000 + 3600 * i for i in range(50)]
        ub = compute_isolated_maturity_upper_bounds(10, 35, cts)
        self.assertTrue(ub["h8_same_contract_lt2024_upper_bound"])
        self.assertTrue(ub["h32_same_contract_lt2024_upper_bound"])
        self.assertFalse(ub["h32_within_dom_window_upper_bound"])  # 35 - 10 = 25 < 32

        with self.assertRaises(EV01Reject) as ctx:
            compute_isolated_maturity_upper_bounds(10, 35, cts, future_prices_forbidden_guard=[100.0])
        self.assertEqual(ctx.exception.code, "FUTURE_PRICE_PASSED_TO_MATURITY_INDEX")

    def test_09_first_reject_priority_and_conservation_verifier(self) -> None:
        cls_pre = classify_segment_bar_first_reject(
            open_ts=900, close_ts=1000, prev_close_ts=None, dom_start_ts=2000, dom_end_excl=5000, bar_idx_strict=5, ohlc_valid=True, atr60_val=None
        )
        self.assertEqual(cls_pre, "REJ_02_PRE_MAIN_OWN_WARMUP_WINDOW")

        cls_warm = classify_segment_bar_first_reject(
            open_ts=2500, close_ts=2600, prev_close_ts=2500, dom_start_ts=2000, dom_end_excl=5000, bar_idx_strict=20, ohlc_valid=True, atr60_val=None
        )
        self.assertEqual(cls_warm, "REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60")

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
        bkt_bad = dict(bkt, eligible_bars=59)
        with self.assertRaises(EV01Reject) as ctx:
            verify_conservation_bucket(bkt_bad, "TEST_BAD")
        self.assertEqual(ctx.exception.code, "CONSERVATION_IDENTITY_BROKEN")

    def test_10_synthetic_three_edge_twins_all_pass(self) -> None:
        twins = build_synthetic_three_edge_twins()
        for k, v in twins.items():
            self.assertTrue(v["passed"], msg=k)

    def test_11_inv_norm_cdf_precision_and_parametric_mde_monotonicity(self) -> None:
        for p in (0.001, 0.025, 0.20, 0.50, 0.80, 0.975, 0.995):
            z = inv_norm_cdf(p)
            self.assertLessEqual(abs(norm_cdf(z) - p), 1e-14)

        mde = compute_parametric_mde_grid(
            n_eligible_bars_total=12315,
            n_blocks_32_total=385,
            n_blocks_32_by_fold={"train_2016_2019": 208, "val_2020": 42, "val_2021": 45, "val_2022": 45, "val_2023": 45},
            n_eligible_bars_by_fold={"train_2016_2019": 6669, "val_2020": 1324, "val_2021": 1444, "val_2022": 1438, "val_2023": 1440},
        )
        self.assertFalse(mde["real_y_used"])
        c_m1 = [r for r in mde["continuous_g3_mde_curves"] if r["m_family_slots"] == 1 and r["sigma_atr60_assumed"] == 1.0 and r["icc_assumed"] == 0.0][0]
        c_m12 = [r for r in mde["continuous_g3_mde_curves"] if r["m_family_slots"] == 12 and r["sigma_atr60_assumed"] == 1.0 and r["icc_assumed"] == 0.0][0]
        self.assertLess(c_m1["clustered_mde_reject_zero_atr60"], c_m12["clustered_mde_reject_zero_atr60"])

    def test_12_cost_envelope_strict_monotonicity(self) -> None:
        ce = compute_cost_envelope_from_atr60(
            symbol="CZCE.OI",
            tick=1.0,
            fee_intraday_ticks=0.4,
            fee_overnight_ticks=0.4,
            fee_buffer_mult=1.03,
            atr60_by_year={"2020": [20.0, 30.0, 40.0], "2021": [25.0, 35.0, 50.0]},
        )
        self.assertFalse(ce["future_prices_used"])
        ov = ce["overall_2016_2023"]
        self.assertLess(ov["cost_0t_over_atr60"]["p50"], ov["cost_1t_over_atr60"]["p50"])
        self.assertLess(ov["cost_1t_over_atr60"]["p50"], ov["cost_2t_over_atr60"]["p50"])


if __name__ == "__main__":
    unittest.main()
