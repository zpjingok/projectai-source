"""Unit tests for Component 3 (world_targets_fp.py) and Component 4 (vol_baselines_b0_b1.py)."""

from __future__ import annotations

import unittest

from contracts import Bar, ContractViolationError, LeakageViolationError, SchemaViolationError
from synthetic_data import generate_smoke_scenario_dataset
from vol_baselines_b0_b1 import (
    BASELINE_CONTRACT_R2,
    ModelRow,
    ShallowTreeConfig,
    ShallowTreeControlAdapter,
    VolBaselineTransform,
    assert_no_outer_baseline_swap,
    fit_weighted_l2_logistic,
    weighted_auc,
)
from world_targets_fp import (
    ORIGIN_R2_NEXT_NET,
    ORIGIN_WORLD_CLOSE,
    STATE_AMBIGUOUS_SAME_BAR,
    STATE_CLEAN_ADVANCE,
    STATE_EARLY_BREAKDOWN,
    STATE_RIGHT_CENSORED,
    STATE_UNRESOLVED_DRIFT,
    SubBar,
    build_sensitivity_table,
    evaluate_first_passage,
    evaluate_post_exit_world_continuation,
    evaluate_trade_fill_parity,
)


def _bar(j: int, o: float, h: float, l: float, c: float, contract: str = "C1") -> Bar:
    return Bar(j, j * 3600, (j + 1) * 3600, (j + 1) * 3600, o, h, l, c, contract, "K1")


class TestWorldTargetsAndVolBaselines(unittest.TestCase):
    def test_p1_02_exact_physical_adverse_wall_cost_sweep(self) -> None:
        A, P = 4.0, 100.0
        bars = [_bar(1, 100.0, 110.0, 100.0, 100.0)] + [_bar(j, 100.0, 100.0, 100.0, 100.0) for j in range(2, 33)]
        expected = [
            (0.2, STATE_CLEAN_ADVANCE, False),
            (0.6, STATE_CLEAN_ADVANCE, False),
            (1.0, STATE_CLEAN_ADVANCE, True),
            (1.1, STATE_UNRESOLVED_DRIFT, True),
            (1.2, STATE_UNRESOLVED_DRIFT, True),
        ]
        for ratio, exp_state, exp_cost_wall in expected:
            out = evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, P, A, bars, horizon=32, cost_price=ratio * A)
            self.assertEqual(out.state, exp_state, f"ratio={ratio}")
            self.assertEqual(out.cost_at_or_above_wall_at_entry, exp_cost_wall)
            self.assertEqual(out.max_d_price, 0.0)
            self.assertAlmostEqual(out.max_d_net_diag or 0.0, ratio, places=12)

        # H1=111 with c=4.4 -> CLEAN_ADVANCE; L1=96 -> EARLY_BREAKDOWN
        bars_111 = [_bar(1, 100.0, 111.0, 100.0, 100.0)] + bars[1:]
        self.assertEqual(evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, P, A, bars_111, 32, 4.4).state, STATE_CLEAN_ADVANCE)
        bars_96 = [_bar(1, 100.0, 100.0, 96.0, 100.0)] + bars[1:]
        self.assertEqual(evaluate_first_passage(ORIGIN_R2_NEXT_NET, 1, P, A, bars_96, 32, 0.0).state, STATE_EARLY_BREAKDOWN)

    def test_dual_touch_sensitivity_and_post_exit_continuation(self) -> None:
        A, P = 4.0, 100.0
        dual = _bar(1, 100.0, 107.0, 95.0, 100.0)
        flat = [_bar(j, 100.0, 100.0, 100.0, 100.0) for j in range(2, 33)]
        o_amb = evaluate_first_passage(ORIGIN_WORLD_CLOSE, 1, P, A, [dual] + flat, 32, 0.0)
        self.assertEqual(o_amb.state, STATE_AMBIGUOUS_SAME_BAR)
        sb = {1: [SubBar(3600, 5400, 100.0, 107.0, 99.0, 106.0), SubBar(5400, 7200, 106.0, 106.0, 95.0, 100.0)]}
        o_res = evaluate_first_passage(ORIGIN_WORLD_CLOSE, 1, P, A, [dual] + flat, 32, 0.0, subbars_by_bar_idx=sb)
        self.assertEqual(o_res.state, STATE_CLEAN_ADVANCE)
        sens = build_sensitivity_table([o_amb, o_res])
        self.assertAlmostEqual(sens["primary_rate"], 0.5, places=12)
        self.assertAlmostEqual(sens["ambiguous_all_up_upper_bound"], 1.0, places=12)

        # Post-exit continuation does not truncate world path
        bars_late = [_bar(j, 100.0, 108.0 if j == 10 else 100.5, 99.5, 100.0) for j in range(1, 33)]
        pe = evaluate_post_exit_world_continuation(ORIGIN_WORLD_CLOSE, 1, P, A, bars_late, simulated_exit_bar_j=3)
        self.assertEqual(pe["world_full_outcome"]["state"], STATE_CLEAN_ADVANCE)
        self.assertEqual(pe["world_full_outcome"]["first_event_bar"], 10)

        # Trade fill parity does not double-charge roundtrip c
        tf = evaluate_trade_fill_parity(1, 100.0, 110.0, 0.25, 0.25, 0.5, 0.5, A)
        self.assertAlmostEqual(tf["net_px"], 8.5, places=12)
        self.assertFalse(tf["double_charged_roundtrip_c"])

    def test_vol_baselines_train_only_fit_and_tree_parity(self) -> None:
        ds = generate_smoke_scenario_dataset("N2_STEP", seed=77, waves_per_year=10)
        tr = [r for r in ds["model_rows"] if r.year < 2020]
        va = [r for r in ds["model_rows"] if r.year == 2020]
        prep = VolBaselineTransform(BASELINE_CONTRACT_R2, "OUTER_2020", 2020).fit(tr, ds["cand_col_names"])
        names, x_tr = prep.transform_v1(tr)
        _, x_va = prep.transform_v1(va)
        m = fit_weighted_l2_logistic(x_tr, [int(r.y) for r in tr], [r.weight for r in tr], 0.1, names, "OUTER_2020", "V1")
        auc = weighted_auc([int(r.y) for r in va], m.predict_proba(x_va), [r.weight for r in va])
        self.assertIsNotNone(auc)

        # Val row in fit raises LeakageViolationError
        with self.assertRaises(LeakageViolationError):
            VolBaselineTransform(BASELINE_CONTRACT_R2, "OUTER_2020", 2020).fit(tr + [va[0]], ds["cand_col_names"])
        with self.assertRaises(ContractViolationError):
            assert_no_outer_baseline_swap("V1", "V1_spline")
        with self.assertRaises(ContractViolationError):
            ShallowTreeControlAdapter.assert_same_budget_parity(
                ShallowTreeConfig(max_depth=3, n_estimators=50),
                ShallowTreeConfig(max_depth=3, n_estimators=100),
            )


if __name__ == "__main__":
    unittest.main()
