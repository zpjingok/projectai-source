"""Unit tests for Component 1 (contracts.py) and Component 2 (scale_atr60.py)."""

from __future__ import annotations

import math
import unittest

from contracts import (
    Bar,
    ClockSpec,
    D_CUTOFF_TS,
    DomainCutoffViolationError,
    DuplicateKeyError,
    FeatureSpec,
    FutureAccessError,
    HTFBar,
    PROJECT_SHANGHAI_WALL_SEC,
    SchemaViolationError,
    WorldLayerContaminationError,
    admit,
    check_unique_keys,
    enumerate_u_allbar_endpoints,
    prefix,
    remove_feature_roots_transitive,
    validate_time_chain,
    validate_world_payload,
)
from scale_atr60 import (
    compute_atr_at,
    decompose_contraction,
    extract_geometry_snapshot,
    mirror_bars_around_close,
    scale_bars_and_cost,
)
from synthetic_data import YEAR_START_TS, make_htf_bars_from_ltf, make_synthetic_bar_series


class TestContractsAndScale(unittest.TestCase):
    def test_admit_blocks_non_s_domain_and_post_cutoff(self) -> None:
        seg_ok = make_synthetic_bar_series(n_bars=20, seed=1, start_ts=YEAR_START_TS[2020], domain="S")
        self.assertEqual(len(admit([seg_ok])), 1)

        seg_d = make_synthetic_bar_series(n_bars=20, seed=2, start_ts=YEAR_START_TS[2020], domain="D")
        with self.assertRaises(DomainCutoffViolationError) as ctx:
            admit([seg_d])
        self.assertEqual(ctx.exception.code, "FORBIDDEN_DOMAIN_ACCESS")

        seg_2024 = make_synthetic_bar_series(n_bars=20, seed=3, start_ts=YEAR_START_TS[2024], domain="S")
        with self.assertRaises(DomainCutoffViolationError) as ctx2:
            admit([seg_2024], cutoff_ts=D_CUTOFF_TS)
        self.assertEqual(ctx2.exception.code, "SEGMENT_EXCEEDS_CUTOFF")

    def test_prefix_blocks_future_access_and_unclosed_htf(self) -> None:
        seg = make_synthetic_bar_series(n_bars=40, seed=11, start_ts=YEAR_START_TS[2020])
        htf = make_htf_bars_from_ltf(seg.bars, ratio=4)
        unclosed = HTFBar("240m", seg.bars[20].open_ts, seg.bars[20].close_ts + 7200, seg.bars[20].close_ts + 7200, 1000.0, 1020.0, 990.0, 1010.0, False)
        bp = prefix(seg, 20, htf_bars=htf + [unclosed])
        self.assertGreaterEqual(bp.rejected_htf_count, 1)
        with self.assertRaises(FutureAccessError):
            bp.get_bar(21)
        with self.assertRaises(FutureAccessError):
            prefix(seg, 20, htf_bars=[unclosed], reject_unclosed_htf=True)

    def test_world_layer_rejects_account_id_future_and_calendar_fields(self) -> None:
        for bad_key in ("equity", "open_risk", "lots", "symbol_id", "future_return", "clock_hour"):
            with self.assertRaises((WorldLayerContaminationError, FutureAccessError)):
                validate_world_payload({"ret1": 0.5, bad_key: 1.0})

    def test_transitive_ablation_removes_all_descendants(self) -> None:
        specs = [
            FeatureSpec("price_a", (), "PRICE_GEOM"),
            FeatureSpec("F", (), "MA_F"),
            FeatureSpec("f1", ("F",), "MA_F"),
            FeatureSpec("f_role", ("f1",), "MA_ROLE", is_role=True),
            FeatureSpec("f_filter", ("f_role",), "FILTER_MASK", is_filter=True),
        ]
        kept, removed, trace = remove_feature_roots_transitive(specs, ("F",))
        self.assertEqual([s.name for s in kept], ["price_a"])
        self.assertEqual({s.name for s in removed}, {"F", "f1", "f_role", "f_filter"})
        self.assertIn("f_filter", trace)

    def test_time_chain_and_duplicate_key_guards(self) -> None:
        validate_time_chain(100, 100, 100, 100, 101, 102)
        with self.assertRaises(FutureAccessError):
            validate_time_chain(105, 100, 100, 100)
        with self.assertRaises(DuplicateKeyError):
            check_unique_keys([{"id": "A"}, {"id": "A"}], lambda x: x["id"], "t")

    def test_atr60_strict_prewarm_mirror_scale_and_contraction(self) -> None:
        seg60 = make_synthetic_bar_series(n_bars=60, seed=22)
        self.assertEqual(compute_atr_at(seg60.bars, 59, 60).missing_reason, "PREWARM_INSUFFICIENT")
        seg80 = make_synthetic_bar_series(n_bars=80, seed=22)
        atr = compute_atr_at(seg80.bars, 75, 60)
        self.assertTrue(atr.valid and atr.value is not None and atr.value > 0.0)

        mir = mirror_bars_around_close(seg80.bars, 75, side=1)
        s_l = extract_geometry_snapshot(seg80.bars, 75, side=1)
        s_s = extract_geometry_snapshot(mir.bars, 75, side=-1)
        self.assertEqual(s_l["role"], s_s["role"])
        for k in s_l["features"]:
            self.assertLessEqual(abs(s_l["features"][k] - s_s["features"][k]), 1e-12)

        scaled_bars, _, _ = scale_bars_and_cost(seg80.bars, 1.0, 0.5, 12.5)
        s_k = extract_geometry_snapshot(scaled_bars, 75, side=1)
        for k in s_l["features"]:
            self.assertLessEqual(abs(s_l["features"][k] - s_k["features"][k]), 1e-12)

        dc = decompose_contraction(g_prev=10.0, g_curr=10.0, a_prev=4.0, a_curr=8.0, fast_delta=0.2, mid_delta=0.2)
        self.assertEqual(dc.geom_term, 0.0)
        self.assertAlmostEqual(dc.denom_term, -1.25, places=12)
        self.assertFalse(dc.is_geometric_contraction)
        self.assertTrue(dc.denom_only_false_contraction)


if __name__ == "__main__":
    unittest.main()
