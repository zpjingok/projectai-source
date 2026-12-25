"""Unit tests for Component 5 (split.py) and Component 7 (action_fork_stub.py)."""

from __future__ import annotations

import copy
import unittest

from action_fork_stub import (
    ActionSnapshot,
    MissingFillBridgeError,
    RiskBudgetViolationError,
    RiskDenominatorError,
    assert_fork_isolation,
    compute_max_new_risk_rmb,
    compute_paired_delta_r,
    fork_snapshot,
    request_new_entry_order,
    score_world_layer_guarded,
    settle_leg_exit,
)
from contracts import ContractViolationError, D_CUTOFF_TS, DomainCutoffViolationError, WorldLayerContaminationError
from split import (
    SplitEvent,
    assign_u_fixed_32bar_blocks,
    assign_wave_weights_fixed_pool,
    build_expanding_folds,
    naive_transitive_chain_counterexample,
)
from synthetic_data import YEAR_START_TS


class TestSplitAndActionFork(unittest.TestCase):
    def test_split_purges_unmatured_and_embargo_and_blocks_2024(self) -> None:
        ev_train = SplitEvent(
            "E1", "S", "VSYM_00", "C1", "60m", 1, 2019, 100, "SEG1", "W1", "W1",
            YEAR_START_TS[2019], YEAR_START_TS[2019] + 3600, YEAR_START_TS[2019] + 3600, YEAR_START_TS[2019] + 3600,
            YEAR_START_TS[2019] + 33 * 3600, YEAR_START_TS[2019] + 33 * 3600,
        )
        ev_unmat = SplitEvent(
            "E2", "S", "VSYM_00", "C1", "60m", 1, 2019, 190, "SEG1", "W2", "W2",
            YEAR_START_TS[2020] - 50 * 3600, YEAR_START_TS[2020] - 10 * 3600, YEAR_START_TS[2020] - 10 * 3600, YEAR_START_TS[2020] - 10 * 3600,
            YEAR_START_TS[2020] + 22 * 3600, YEAR_START_TS[2020] + 22 * 3600,
        )
        ev_emb = SplitEvent(
            "E3", "S", "VSYM_00", "C1", "60m", 1, 2019, 198, "SEG1", "W3", "W3",
            YEAR_START_TS[2020] - 80 * 3600, YEAR_START_TS[2020] - 40 * 3600, YEAR_START_TS[2020] - 40 * 3600, YEAR_START_TS[2020] - 40 * 3600,
            YEAR_START_TS[2020] - 8 * 3600, YEAR_START_TS[2020] - 8 * 3600,
        )
        ev_val = SplitEvent(
            "E4", "S", "VSYM_00", "C1", "60m", 1, 2020, 200, "SEG1", "W4", "W4",
            YEAR_START_TS[2020], YEAR_START_TS[2020] + 3600, YEAR_START_TS[2020] + 3600, YEAR_START_TS[2020] + 3600,
            YEAR_START_TS[2020] + 33 * 3600, YEAR_START_TS[2020] + 33 * 3600,
        )
        evs = assign_wave_weights_fixed_pool([ev_train, ev_unmat, ev_emb, ev_val])
        proof = build_expanding_folds(evs, outer_val_years=(2020,), embargo_bars=4)
        s = proof["fold_summaries"]["OUTER_2020"]
        self.assertEqual(s["n_train"], 1)
        self.assertEqual(s["n_val"], 1)
        self.assertEqual(s["purged_counts"]["PURGED_UNMATURED_LABEL"], 1)
        self.assertEqual(s["purged_counts"]["PURGED_EMBARGO_4BAR"], 1)

        ev_2024 = ev_val.with_updates(event_id="E2024", year=2024, signal_close_ts=D_CUTOFF_TS + 3600, available_at_ts=D_CUTOFF_TS + 3600, maturity_at_ts=D_CUTOFF_TS + 33 * 3600)
        with self.assertRaises(DomainCutoffViolationError):
            build_expanding_folds([ev_2024], outer_val_years=(2020,))

    def test_dense_u_fixed_blocks_prevent_year_chaining(self) -> None:
        u_ev = [
            SplitEvent(
                f"U_{i}", "S", "VSYM_00", "C1", "60m", 1, 2021, i, "SEG_U", "U", "U",
                YEAR_START_TS[2021] + i * 3600, YEAR_START_TS[2021] + i * 3600, YEAR_START_TS[2021] + i * 3600, YEAR_START_TS[2021] + i * 3600,
                YEAR_START_TS[2021] + (i + 32) * 3600, YEAR_START_TS[2021] + (i + 32) * 3600,
            )
            for i in range(160)
        ]
        fixed = assign_u_fixed_32bar_blocks(u_ev, block_size=32)
        self.assertEqual(len({e.overlap_group_id for e in fixed}), 5)
        self.assertEqual(naive_transitive_chain_counterexample(u_ev), 1)

    def test_action_fork_isolation_and_p1_06_no_profit_scaling(self) -> None:
        sha = "b" * 64
        root = ActionSnapshot("S1", "D1", "VSYM_00", "C1", sha, 1000000.0, 1000000.0, 5000.0, 5000.0, open_positions=[{"order_id": "P0", "side": 1, "lots": 1, "unprotected_risk_rmb": 0.0}])
        arms, r_fp = fork_snapshot(root, ("CTRL", "CAND"))
        c_fp = arms["CTRL"].fingerprint()
        arms["CAND"].open_positions[0]["lots"] = 5
        assert_fork_isolation(root, r_fp, arms["CTRL"], c_fp)

        # Missing fill_bridge_g0_sha rejected
        with self.assertRaises(MissingFillBridgeError):
            fork_snapshot(ActionSnapshot("S2", "D2", "VSYM_00", "C1", "", 1e6, 1e6), ("A", "B"))

        # Prior profit NEVER expands re-entry risk budget!
        sp = ActionSnapshot("S3", "D3", "VSYM_00", "C1", sha, 1e6, 1e6, 5000.0, 5000.0)
        self.assertTrue(request_new_entry_order(sp, 5000.0, "O1", 1)["admitted"])
        settle_leg_exit(sp, "O1", +10000.0)
        self.assertEqual(compute_max_new_risk_rmb(sp), 5000.0)
        with self.assertRaises(RiskBudgetViolationError) as ctx:
            request_new_entry_order(sp, 5500.0, "O2", 1, strict_raise=True)
        self.assertEqual(ctx.exception.code, "RISK_BUDGET_EXCEEDED_NO_PROFIT_SCALING")

        # World scorer physically refuses ActionSnapshot
        with self.assertRaises(WorldLayerContaminationError):
            score_world_layer_guarded(root)

        # R_ref drift rejected
        arms2, _ = fork_snapshot(root, ("CTRL", "CAND"))
        arms2["CAND"].r_ref_rmb = 4000.0
        with self.assertRaises(RiskDenominatorError):
            compute_paired_delta_r(arms2["CAND"], arms2["CTRL"], 5000.0)


if __name__ == "__main__":
    unittest.main()
