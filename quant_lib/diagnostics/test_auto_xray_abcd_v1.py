"""Unit & P0 invariant tests for `quant_lib.diagnostics.auto_xray_abcd_v1` (`D-75 / D-80`)."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from quant_lib.diagnostics import auto_xray_abcd_v1 as xray


class TestAutoXrayAbcdV1(unittest.TestCase):
    def _make_synthetic_ohlc(self, n: int = 260, seed: int = 42) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        rng = np.random.default_rng(seed)
        c = np.empty(n, dtype=np.float64)
        c[0] = 2000.0
        for i in range(1, n):
            drift = 1.8 if 40 <= i < 150 else (-1.4 if 170 <= i < 230 else 0.1)
            c[i] = c[i - 1] + drift + rng.normal(0.0, 2.2)
        o = np.roll(c, 1)
        o[0] = c[0] - 0.5
        sp_up = np.abs(rng.normal(2.5, 1.0, size=n))
        sp_dn = np.abs(rng.normal(2.5, 1.0, size=n))
        h = np.maximum(o, c) + sp_up
        l = np.minimum(o, c) - sp_dn
        return o, h, l, c

    def test_five_bucket_partition_is_mutually_exclusive_and_zero_diff(self) -> None:
        raw = [
            {"sym": "KQ.i@DCE.p", "tf": "60m", "side": 1, "entry_close_ts": 100, "exit_close_ts": 110, "bars_held": 3, "mfe_r": 0.15, "net_2t_r": -1.04},
            {"sym": "KQ.i@SHFE.ru", "tf": "30m", "side": -1, "entry_close_ts": 120, "exit_close_ts": 150, "bars_held": 12, "mfe_r": 2.92, "net_2t_r": 0.10},
            {"sym": "KQ.i@SHFE.sn", "tf": "15m", "side": 1, "entry_close_ts": 160, "exit_close_ts": 220, "bars_held": 26, "mfe_r": 0.65, "net_2t_r": -0.35},
            {"sym": "KQ.i@GFEX.lc", "tf": "120m", "side": 1, "entry_close_ts": 230, "exit_close_ts": 400, "bars_held": 42, "mfe_r": 7.40, "net_2t_r": 5.80},
            {"sym": "KQ.i@CZCE.SA", "tf": "60m", "side": -1, "entry_close_ts": 250, "exit_close_ts": 310, "bars_held": 14, "mfe_r": 1.85, "net_2t_r": 1.15},
            {"sym": "KQ.i@SHFE.au", "tf": "60m", "side": 1, "entry_close_ts": 260, "exit_close_ts": 320, "bars_held": 15, "mfe_r": 6.00, "net_2t_r": 4.90},
            {"sym": "KQ.i@SHFE.ag", "tf": "15m", "side": -1, "entry_close_ts": 270, "exit_close_ts": 280, "bars_held": 2, "mfe_r": 0.10, "net_2t_r": -1.05},
        ]
        rep = xray.build_l1_ledger_report(raw, span_years=1.5)
        self.assertEqual(rep["excluded_auag_count"], 2)
        self.assertEqual(rep["n_closed"], 5)
        self.assertTrue(rep["reconciliation"]["exact_zero_diff"])
        self.assertEqual(rep["buckets"][xray.BUCKET_A_INSTANT_STOP]["n"], 1)
        self.assertEqual(rep["buckets"][xray.BUCKET_B_GIVEBACK]["n"], 1)
        self.assertEqual(rep["buckets"][xray.BUCKET_C_SLOT_ZOMBIE]["n"], 1)
        self.assertEqual(rep["buckets"][xray.BUCKET_D_FAT_TAIL]["n"], 1)
        self.assertEqual(rep["buckets"][xray.BUCKET_N_NORMAL]["n"], 1)

    def test_milestone_t_star_mutual_exclusivity_and_causal_truncation(self) -> None:
        # Case 1: intrabar wick hits +2.7R while close drops to +1.1R -> T_WICK25_REJ locked even if later bar closes +3.2R
        o = np.array([100.0, 100.0, 105.0, 111.0, 130.0, 132.0], dtype=np.float64)
        h = np.array([101.0, 108.0, 127.0, 135.0, 136.0, 133.0], dtype=np.float64)
        l = np.array([99.0, 99.5, 104.0, 110.0, 128.0, 125.0], dtype=np.float64)
        c = np.array([100.0, 106.0, 111.0, 132.0, 134.0, 126.0], dtype=np.float64)
        t_full = xray.extract_causal_holding_trajectory(
            o, h, l, c, j_entry=0, exit_idx=5, side=1, entry_price=100.0, risk_denom=10.0, exit_reason="trail"
        )
        self.assertEqual(t_full["milestone_25_type"], xray.MILESTONE_WICK25_REJ)
        self.assertEqual(t_full["milestone_25_idx"], 2)

        # Truncate future bars after exit_idx=3 (still alive at bar 2 close) -> milestone_25 must be 0-diff
        t_trunc = xray.extract_causal_holding_trajectory(
            o[:4], h[:4], l[:4], c[:4], j_entry=0, exit_idx=3, side=1, entry_price=100.0, risk_denom=10.0, exit_reason="trail"
        )
        self.assertEqual(t_trunc["milestone_25_type"], t_full["milestone_25_type"])
        self.assertEqual(t_trunc["milestone_25_idx"], t_full["milestone_25_idx"])
        self.assertEqual(t_trunc["milestone_25_close_r"], t_full["milestone_25_close_r"])

        # Case 2: stopped out intrabar on bar 1 -> high of bar 1 is NOT credited to MFE
        t_sl = xray.extract_causal_holding_trajectory(
            np.array([100.0, 99.0]),
            np.array([101.0, 140.0]),
            np.array([99.0, 88.0]),
            np.array([100.0, 89.0]),
            j_entry=0,
            exit_idx=1,
            side=1,
            entry_price=100.0,
            risk_denom=10.0,
            exit_reason="sl_normal",
        )
        self.assertEqual(t_sl["mfe_r"], 0.0)
        self.assertEqual(t_sl["milestone_25_type"], xray.MILESTONE_NONE)

    def test_l2_causal_truncation_and_affine_mirror_scale_invariance(self) -> None:
        o, h, l, c = self._make_synthetic_ohlc(260, seed=7)
        tick = 0.5
        ctx_full = xray.precompute_l2_frozen_regime_tags(o, h, l, c, tick=tick)

        # 1. Causal truncation invariance at random cut points
        for cut in (195, 225):
            ctx_cut = xray.precompute_l2_frozen_regime_tags(o[:cut], h[:cut], l[:cut], c[:cut], tick=tick)
            for idx in (180, cut - 1):
                for sd in (1, -1):
                    self.assertEqual(
                        xray.tag_bar_l2_frozen_regimes(ctx_full, idx, sd),
                        xray.tag_bar_l2_frozen_regimes(ctx_cut, idx, sd),
                    )

        # 2. Affine mirror P' = K - P and positive scale P'' = alpha * P invariance (K = 1e9, alpha = 3.5)
        k_mirror = 1e9
        o_m, h_m, l_m, c_m = k_mirror - o, k_mirror - l, k_mirror - h, k_mirror - c
        ctx_mirror = xray.precompute_l2_frozen_regime_tags(o_m, h_m, l_m, c_m, tick=tick)

        alpha = 3.5
        ctx_scale = xray.precompute_l2_frozen_regime_tags(
            alpha * o, alpha * h, alpha * l, alpha * c, tick=alpha * tick
        )

        for idx in (185, 210, 245):
            for sd in (1, -1):
                t_orig = xray.tag_bar_l2_frozen_regimes(ctx_full, idx, sd)
                t_mir = xray.tag_bar_l2_frozen_regimes(ctx_mirror, idx, -sd)
                t_scl = xray.tag_bar_l2_frozen_regimes(ctx_scale, idx, sd)
                self.assertEqual(t_orig, t_mir, f"Mirror mismatch at idx={idx}, sd={sd}")
                self.assertEqual(t_orig, t_scl, f"Scale mismatch at idx={idx}, sd={sd}")

    def test_cap_freebe_shadow_crowding_attribution(self) -> None:
        cands = [
            {"sym": "KQ.i@DCE.p", "tf": "60m", "side": 1, "entry_close_ts": 100, "exit_close_ts": 500, "breakeven_close_ts": None, "bars_held": 25, "mfe_r": 0.4, "net_2t_r": -0.2},
            {"sym": "KQ.i@SHFE.ru", "tf": "60m", "side": 1, "entry_close_ts": 110, "exit_close_ts": 500, "breakeven_close_ts": None, "bars_held": 24, "mfe_r": 0.5, "net_2t_r": -0.1},
            {"sym": "KQ.i@GFEX.lc", "tf": "60m", "side": 1, "entry_close_ts": 200, "exit_close_ts": 350, "breakeven_close_ts": 240, "bars_held": 15, "mfe_r": 4.8, "net_2t_r": 3.6},
        ]
        sim = xray.simulate_cap_freebe_with_shadow(cands, cap_freebe=2)
        self.assertEqual(len(sim["accepted_trades"]), 2)
        self.assertEqual(sim["rejected_by_cap_n"], 1)
        self.assertAlmostEqual(sim["blocked_signal_sum_2t_r"], 3.6, places=4)
        z_crowd = sim["shadow_crowding_by_holder_bucket"][xray.BUCKET_C_SLOT_ZOMBIE]
        self.assertEqual(z_crowd["holder_n"], 2)
        self.assertAlmostEqual(z_crowd["crowded_shadow_sum_2t_r"], 3.6, places=4)

    def test_d75_ast_zero_calendar_time_and_bucket_m_audit(self) -> None:
        src_path = Path(xray.__file__).resolve()
        src = src_path.read_text(encoding="utf-8")
        tree = ast.parse(src)
        forbidden_mods = {"datetime", "calendar", "zoneinfo", "pytz"}
        forbidden_attrs = {"weekday", "isoweekday", "hour", "minute", "month", "day", "max_gap"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for al in node.names:
                    self.assertNotIn(al.name.split(".")[0], forbidden_mods)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden_mods)
            elif isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, forbidden_attrs)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "samples_pool.json"
            p.write_text(
                json.dumps(
                    {
                        "positive_samples": [
                            {"sample_id": "S-1", "contract": "KQ.i@DCE.p", "tf": "1d"},
                            {"sample_id": "S-2", "contract": "KQ.i@SHFE.au", "tf": "60m"},
                        ],
                        "missed_or_blocked_samples": [
                            {
                                "sample_id": "S-3",
                                "contract": "DCE.p2701",
                                "tf": "5m",
                                "block_reason": "crown_ratio > 0.80 due to missing t0",
                            }
                        ],
                        "hard_negative_samples": [],
                    }
                ),
                encoding="utf-8",
            )
            m_rep = xray.audit_samples_pools_static([p], universe_15=["KQ.i@DCE.p"])
            self.assertEqual(m_rep["u15_positive_entries"], 1)
            self.assertEqual(m_rep["u15_missed_or_blocked_entries"], 1)
            self.assertEqual(m_rep["excluded_auag_entries"], 1)
            self.assertEqual(
                m_rep["missed_cause_split_15"]["Class_I_Mechanism_Or_Boundary_Bug"], 1
            )


if __name__ == "__main__":
    unittest.main()
