"""Unit tests for `distilled_presets_v1.py` (`T1` Causality, `T2` Affine Mirror Symmetry,
`T3` Positive Scale Invariance, `T4` Bit-Exact 18D Observable Parity, `T5` Carrier-Decoupled
Box/Pinch Guard, `T6` Free-Parameter Budget `<= 5` & Friction Precondition, `T7` State Lifecycle).
"""
from __future__ import annotations

from dataclasses import fields
import unittest

import numpy as np

from quant_lib.regimes.distilled_c0_microvalley_fsm import (
    ALL_SC0_FORMULATIONS,
    ALL_SMV_FORMULATIONS,
    ALL_SRS_FORMULATIONS,
    BPG2_PINCH_VETO,
    BPG3_COIL_BOX_VETO,
    BoxPinchGuardParams,
    SC0_1_BASE_COILING,
    SC0_3_ACTIVE_GOLDMINE,
    SC0_F1_CROSSMARKET_COMPRESSEDFAN,
    SMV_1_CHASING_SPIKE,
    SMV_3_VALLEY_ACTIVE,
    SMV_F1_STRICT_PRERIVERFLIP_02,
    SMV_F2_NONOVERHEATED_YOUTH_VALLEY,
    SRS_1_WIDE_CRUISE,
    SRS_2_SQUAT_DIPPING,
    SRS_3_SQUAT_ARC_ACTIVE,
    SRS_F1_CROSSMARKET_RIVERSQUAT,
    ShortMicroValleyParams,
    SwingC0Params,
    SwingRiverSquatParams,
    check_short_microvalley_execution_gate,
    check_swing_c0_execution_gate,
    evaluate_bar_box_pinch_guard,
    evaluate_bar_short_microvalley,
    evaluate_bar_swing_c0,
    evaluate_bar_swing_river_squat,
    make_box_pinch_guard_gate,
    make_short_microvalley_gate,
    make_swing_c0_gate,
    make_swing_river_squat_gate,
    precompute_distilled_presets_v1_context,
    scan_box_pinch_guard_for_side,
    scan_short_microvalley_for_side,
    scan_swing_c0_for_side,
    scan_swing_river_squat_for_side,
)
from quant_lib.self_learner.phase3_atlas.wide_context_features import (
    CORE_18_FEATURE_NAMES,
    SeriesFeatureCache,
    compute_wide_context_18d,
)


def _make_synthetic_regime_ohlc(n: int = 420, seed: int = 20261208) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate realistic multi-regime OHLC: tight box -> compressed breakout -> trend with micro-valleys -> climax."""
    rng = np.random.default_rng(seed)
    c = np.empty(n, dtype=np.float64)
    o = np.empty(n, dtype=np.float64)
    h = np.empty(n, dtype=np.float64)
    l = np.empty(n, dtype=np.float64)

    lvl = 2500.0
    for i in range(n):
        if i < 140:
            # Downtrend so MA120 - MA250 < 0 initially
            drift = -1.1
            vol = 3.2
        elif i < 200:
            # Tight sideways accumulation box
            drift = 0.08 * np.sin(i * 0.45)
            vol = 1.1
        elif i < 340:
            # Vigorous pro-trend expansion with periodic 4-bar gentle micro-valleys
            cyc = (i - 200) % 22
            if cyc in (15, 16, 17, 18):
                drift = -0.35
                vol = 2.0
            else:
                drift = 2.45
                vol = 3.0
        else:
            # Late climax shock & reversal
            drift = 7.5 if i < 365 else -5.0
            vol = 8.5

        shock = rng.normal(0.0, vol * 0.35)
        prev = lvl
        lvl = prev + drift + shock
        o[i] = prev + rng.normal(0.0, vol * 0.12)
        c[i] = lvl
        hi_ext = abs(rng.normal(vol * 0.45, vol * 0.15))
        lo_ext = abs(rng.normal(vol * 0.45, vol * 0.15))
        h[i] = max(o[i], c[i]) + hi_ext
        l[i] = min(o[i], c[i]) - lo_ext
    return o, h, l, c


class TestDistilledPresetsV1(unittest.TestCase):
    def test_t1_strict_causality_future_spike_zero_leakage(self) -> None:
        """Mutating future bars `[j+1 .. n-1]` by `+5000` must have 0.0 effect at bar `j`."""
        o, h, l, c = _make_synthetic_regime_ohlc(360, seed=7)
        ctx_full = precompute_distilled_presets_v1_context(o, h, l, c)

        for j in (160, 225, 275, 320):
            o_mut, h_mut, l_mut, c_mut = o.copy(), h.copy(), l.copy(), c.copy()
            o_mut[j + 1 :] += 5000.0
            h_mut[j + 1 :] += 5500.0
            l_mut[j + 1 :] += 4500.0
            c_mut[j + 1 :] += 5200.0
            ctx_mut = precompute_distilled_presets_v1_context(o_mut, h_mut, l_mut, c_mut)

            for sgn in (1, -1):
                g_a = evaluate_bar_box_pinch_guard(ctx_full, j, sgn, carrier_pair=(5, 10))
                g_b = evaluate_bar_box_pinch_guard(ctx_mut, j, sgn, carrier_pair=(5, 10))
                self.assertEqual(g_a, g_b)

                for fm in ALL_SC0_FORMULATIONS:
                    s_a = evaluate_bar_swing_c0(ctx_full, j, sgn, formulation=fm)
                    s_b = evaluate_bar_swing_c0(ctx_mut, j, sgn, formulation=fm)
                    self.assertEqual(s_a["state"], s_b["state"])
                    self.assertEqual(s_a["is_active"], s_b["is_active"])
                    self.assertAlmostEqual(s_a["fan_order_score"], s_b["fan_order_score"], places=12)
                    self.assertAlmostEqual(s_a["pre_break_comp_ratio"], s_b["pre_break_comp_ratio"], places=12)

                for fm in ALL_SMV_FORMULATIONS:
                    v_a = evaluate_bar_short_microvalley(ctx_full, j, sgn, formulation=fm)
                    v_b = evaluate_bar_short_microvalley(ctx_mut, j, sgn, formulation=fm)
                    self.assertEqual(v_a["state"], v_b["state"])
                    self.assertEqual(v_a["is_active"], v_b["is_active"])
                    self.assertAlmostEqual(v_a["f_slope_norm"], v_b["f_slope_norm"], places=12)

                for fm in ALL_SRS_FORMULATIONS:
                    r_a = evaluate_bar_swing_river_squat(ctx_full, j, sgn, formulation=fm)
                    r_b = evaluate_bar_swing_river_squat(ctx_mut, j, sgn, formulation=fm)
                    self.assertEqual(r_a["state"], r_b["state"])
                    self.assertEqual(r_a["is_active"], r_b["is_active"])
                    self.assertAlmostEqual(r_a["k_trigger_quality"], r_b["k_trigger_quality"], places=12)

    def test_t2_exact_affine_mirror_symmetry(self) -> None:
        """Under `P' = K - P` (with High/Low swapped) and `sgn -> -sgn`, all states & floats match `< 1e-10`."""
        o, h, l, c = _make_synthetic_regime_ohlc(400, seed=19)
        K = 10000.0
        o_m = K - o
        h_m = K - l
        l_m = K - h
        c_m = K - c

        ctx = precompute_distilled_presets_v1_context(o, h, l, c)
        ctx_m = precompute_distilled_presets_v1_context(o_m, h_m, l_m, c_m)

        for cp in ((5, 10), (10, 20), None):
            g_pos = scan_box_pinch_guard_for_side(ctx, 1, carrier_pair=cp)
            g_neg = scan_box_pinch_guard_for_side(ctx_m, -1, carrier_pair=cp)
            np.testing.assert_array_equal(g_pos["state"], g_neg["state"])
            np.testing.assert_array_equal(g_pos["allow"], g_neg["allow"])
            np.testing.assert_allclose(g_pos["recommended_risk_mult"], g_neg["recommended_risk_mult"], atol=1e-12)

        for fm in ALL_SC0_FORMULATIONS:
            s_pos = scan_swing_c0_for_side(ctx, 1, formulation=fm)
            s_neg = scan_swing_c0_for_side(ctx_m, -1, formulation=fm)
            np.testing.assert_array_equal(s_pos["state"], s_neg["state"])
            np.testing.assert_array_equal(s_pos["is_active"], s_neg["is_active"])
            for k in ("pre_break_comp_ratio", "fan_order_score", "fm_gap_norm", "htf1_trend_align", "htf_extension_z"):
                np.testing.assert_allclose(s_pos[k], s_neg[k], atol=1e-10)

        for fm in ALL_SMV_FORMULATIONS:
            v_pos = scan_short_microvalley_for_side(ctx, 1, formulation=fm)
            v_neg = scan_short_microvalley_for_side(ctx_m, -1, formulation=fm)
            np.testing.assert_array_equal(v_pos["state"], v_neg["state"])
            np.testing.assert_array_equal(v_pos["is_active"], v_neg["is_active"])
            for k in ("fan_order_score", "f_slope_norm", "f_curv_norm", "fm_gap_norm", "htf2_trend_align"):
                np.testing.assert_allclose(v_pos[k], v_neg[k], atol=1e-10)

        for fm in ALL_SRS_FORMULATIONS:
            r_pos = scan_swing_river_squat_for_side(ctx, 1, formulation=fm)
            r_neg = scan_swing_river_squat_for_side(ctx_m, -1, formulation=fm)
            np.testing.assert_array_equal(r_pos["state"], r_neg["state"])
            np.testing.assert_array_equal(r_pos["is_active"], r_neg["is_active"])
            for k in ("htf2_trend_align", "fan_order_score", "fm_gap_norm", "f_slope_norm", "k_trigger_quality"):
                np.testing.assert_allclose(r_pos[k], r_neg[k], atol=1e-10)

    def test_t3_exact_positive_scale_invariance(self) -> None:
        """Under `P' = alpha * P` (`alpha > 0`), all states & dimensionless observables match `< 1e-10`."""
        o, h, l, c = _make_synthetic_regime_ohlc(380, seed=31)
        ctx_base = precompute_distilled_presets_v1_context(o, h, l, c)

        for alpha in (0.0025, 47.8, 12500.0):
            ctx_sc = precompute_distilled_presets_v1_context(o * alpha, h * alpha, l * alpha, c * alpha)
            for sgn in (1, -1):
                s0 = scan_swing_c0_for_side(ctx_base, sgn)
                s1 = scan_swing_c0_for_side(ctx_sc, sgn)
                np.testing.assert_array_equal(s0["state"], s1["state"])
                np.testing.assert_allclose(s0["pre_break_comp_ratio"], s1["pre_break_comp_ratio"], atol=1e-10)
                np.testing.assert_allclose(s0["fan_order_score"], s1["fan_order_score"], atol=1e-10)

                v0 = scan_short_microvalley_for_side(ctx_base, sgn, formulation=SMV_F2_NONOVERHEATED_YOUTH_VALLEY)
                v1 = scan_short_microvalley_for_side(ctx_sc, sgn, formulation=SMV_F2_NONOVERHEATED_YOUTH_VALLEY)
                np.testing.assert_array_equal(v0["state"], v1["state"])
                np.testing.assert_allclose(v0["f_slope_norm"], v1["f_slope_norm"], atol=1e-10)
                np.testing.assert_allclose(v0["htf2_trend_align"], v1["htf2_trend_align"], atol=1e-10)

                r0 = scan_swing_river_squat_for_side(ctx_base, sgn, formulation=SRS_F1_CROSSMARKET_RIVERSQUAT)
                r1 = scan_swing_river_squat_for_side(ctx_sc, sgn, formulation=SRS_F1_CROSSMARKET_RIVERSQUAT)
                np.testing.assert_array_equal(r0["state"], r1["state"])
                np.testing.assert_allclose(r0["k_trigger_quality"], r1["k_trigger_quality"], atol=1e-10)

    def test_t4_bit_exact_parity_with_v603_18d_feature_engine(self) -> None:
        """Dimensionless observables inside `distilled_presets_v1` must match `compute_wide_context_18d` `< 1e-11`."""
        o, h, l, c = _make_synthetic_regime_ohlc(360, seed=43)
        open_ts = np.arange(360, dtype=np.int64) * 300
        close_ts = open_ts + 300
        sfc = SeriesFeatureCache.from_arrays(
            open_ts=open_ts, close_ts=close_ts, open_p=o, high_p=h, low_p=l, close_p=c
        )
        ctx = precompute_distilled_presets_v1_context(o, h, l, c)
        idx_map = {name: idx for idx, name in enumerate(CORE_18_FEATURE_NAMES)}

        for fms in ((5, 10, 20), (10, 20, 35), (20, 35, 50)):
            for sgn in (1, -1):
                sc = scan_swing_c0_for_side(ctx, sgn, fms=fms)
                mv = scan_short_microvalley_for_side(ctx, sgn, fms=fms)
                rs = scan_swing_river_squat_for_side(ctx, sgn, fms=fms)
                # Exact 0-bar same-ladder active overlap between Preset A (fm_gap >= 0.05) and Preset C (fm_gap <= 0.0)
                self.assertEqual(int(np.sum(sc["is_active"] & rs["is_active"])), 0)
                for t in (85, 175, 220, 290, 355):
                    vec18 = compute_wide_context_18d(sfc, t, sgn, fms=fms)
                    self.assertAlmostEqual(mv["f_slope_norm"][t], vec18[idx_map["f_slope_norm"]], places=11)
                    self.assertAlmostEqual(mv["f_curv_norm"][t], vec18[idx_map["f_curv_norm"]], places=11)
                    self.assertAlmostEqual(sc["fm_gap_norm"][t], vec18[idx_map["fm_gap_norm"]], places=11)
                    self.assertAlmostEqual(sc["fan_order_score"][t], vec18[idx_map["fan_order_score"]], places=11)
                    self.assertAlmostEqual(rs["k_trigger_quality"][t], vec18[idx_map["k_trigger_quality"]], places=11)
                    self.assertAlmostEqual(
                        sc["pre_break_comp_ratio"][t], vec18[idx_map["pre_break_comp_ratio"]], places=11
                    )
                    self.assertAlmostEqual(sc["htf1_trend_align"][t], vec18[idx_map["htf1_trend_align"]], places=11)
                    self.assertAlmostEqual(mv["htf2_trend_align"][t], vec18[idx_map["htf2_trend_align"]], places=11)
                    self.assertAlmostEqual(sc["htf_extension_z"][t], vec18[idx_map["htf_extension_z"]], places=11)

    def test_t5_free_parameter_budget_and_execution_gate_decoupling(self) -> None:
        """Iron Rule 4 & 6: Every parameter dataclass has `<= 5` parameters; LowCost6 gate blocks Other9."""
        self.assertLessEqual(len(fields(BoxPinchGuardParams)), 5)
        self.assertLessEqual(len(fields(SwingC0Params)), 5)
        self.assertLessEqual(len(fields(ShortMicroValleyParams)), 5)
        self.assertLessEqual(len(fields(SwingRiverSquatParams)), 5)

        ok_im = check_short_microvalley_execution_gate("tianqin:KQ.i@CFFEX.IM", "5m", stop_ticks=18.0, cost_1t_r=0.11)
        self.assertTrue(ok_im["passed"])

        bad_sym = check_short_microvalley_execution_gate("KQ.m@DCE.lh", "5m", stop_ticks=22.0, cost_1t_r=0.09)
        self.assertFalse(bad_sym["passed"])
        self.assertFalse(bad_sym["symbol_in_lowcost6"])

        bad_stop = check_short_microvalley_execution_gate("SHFE.ni2405", "10m", stop_ticks=11.0, cost_1t_r=0.12)
        self.assertFalse(bad_stop["passed"])
        self.assertFalse(bad_stop["stop_ticks_ok"])

        bad_tf = check_short_microvalley_execution_gate("INE.sc", "15m", stop_ticks=20.0, cost_1t_r=0.10)
        self.assertFalse(bad_tf["passed"])
        self.assertFalse(bad_tf["timeframe_ok"])

    def test_t6_state_lifecycle_and_bar_dict_gates(self) -> None:
        """Verify synthetic lifecycle reaches active/coiling/spike/veto states and `make_*_gate` callables work."""
        o, h, l, c = _make_synthetic_regime_ohlc(420, seed=20261208)
        ctx = precompute_distilled_presets_v1_context(o, h, l, c)

        sc0 = scan_swing_c0_for_side(ctx, 1, formulation=SC0_F1_CROSSMARKET_COMPRESSEDFAN)
        self.assertTrue(bool(np.any(sc0["state"] == SC0_1_BASE_COILING)))
        self.assertTrue(bool(np.any(sc0["state"] == SC0_3_ACTIVE_GOLDMINE)))

        smv1 = scan_short_microvalley_for_side(ctx, 1, formulation=SMV_F1_STRICT_PRERIVERFLIP_02)
        smv2 = scan_short_microvalley_for_side(ctx, 1, formulation=SMV_F2_NONOVERHEATED_YOUTH_VALLEY)
        self.assertTrue(bool(np.any(smv1["state"] == SMV_1_CHASING_SPIKE)))
        self.assertTrue(
            bool(np.any(smv1["state"] == SMV_3_VALLEY_ACTIVE) or np.any(smv2["state"] == SMV_3_VALLEY_ACTIVE))
        )

        g_scan = scan_box_pinch_guard_for_side(ctx, 1, carrier_pair=(5, 10))
        self.assertTrue(
            bool(np.any(g_scan["state"] == BPG3_COIL_BOX_VETO) or np.any(g_scan["state"] == BPG2_PINCH_VETO))
        )

        # Verify bar-dict gate wrappers match direct array evaluation
        bars = [
            {"time": 1700000000 + i * 3600, "open": float(o[i]), "high": float(h[i]), "low": float(l[i]), "close": float(c[i])}
            for i in range(len(c))
        ]
        g_fn = make_box_pinch_guard_gate(carrier_pair=(10, 20))
        sc_fn = make_swing_c0_gate()
        mv_fn = make_short_microvalley_gate(formulation=SMV_F2_NONOVERHEATED_YOUTH_VALLEY)
        rs_fn = make_swing_river_squat_gate(fms=(10, 20, 35))
        rs_scan = scan_swing_river_squat_for_side(ctx, 1, fms=(10, 20, 35))
        self.assertTrue(
            bool(
                np.any(rs_scan["state"] == SRS_1_WIDE_CRUISE)
                or np.any(rs_scan["state"] == SRS_2_SQUAT_DIPPING)
                or np.any(rs_scan["state"] == SRS_3_SQUAT_ARC_ACTIVE)
            )
        )
        active_idx = int(np.flatnonzero(sc0["is_active"])[0])
        self.assertTrue(g_fn(bars, active_idx, 1))
        self.assertTrue(sc_fn(bars, active_idx, 1))
        self.assertEqual(mv_fn(bars, active_idx, 1), bool(smv2["is_active"][active_idx]))
        self.assertEqual(rs_fn(bars, active_idx, 1), bool(rs_scan["is_active"][active_idx]))

    def test_t7_singular_limit_lock_zero_atr_veto_and_execution_gate(self) -> None:
        """2022-03-10 SHFE.ni-style multi-bar limit-locked zero-ATR stall MUST be vetoed by Guard G & SwingC0."""
        o, h, l, c = _make_synthetic_regime_ohlc(320, seed=99)
        # Inject 16 consecutive one-word limit-locked zero-range bars (`H == L == O == C`) collapsing ATR14 -> 0
        lock_px = float(c[279]) * 1.12
        for k in range(280, 296):
            o[k] = h[k] = l[k] = c[k] = lock_px
        ctx = precompute_distilled_presets_v1_context(o, h, l, c)
        for sgn in (1, -1):
            g = scan_box_pinch_guard_for_side(ctx, sgn, carrier_pair=(10, 20))
            sc = scan_swing_c0_for_side(ctx, sgn)
            self.assertTrue(bool(np.all(g["is_singular_flat_veto"][280:296])))
            self.assertFalse(bool(np.any(g["allow"][280:296])))
            self.assertFalse(bool(np.any(sc["is_active"][280:296])))

        # Verify mirror symmetry & positive scale invariance on the limit-locked series
        K = 20000.0
        ctx_m = precompute_distilled_presets_v1_context(K - o, K - l, K - h, K - c)
        ctx_s = precompute_distilled_presets_v1_context(o * 17.5, h * 17.5, l * 17.5, c * 17.5)
        np.testing.assert_array_equal(
            scan_box_pinch_guard_for_side(ctx, 1)["is_singular_flat_veto"],
            scan_box_pinch_guard_for_side(ctx_m, -1)["is_singular_flat_veto"],
        )
        np.testing.assert_array_equal(
            scan_box_pinch_guard_for_side(ctx, 1)["is_singular_flat_veto"],
            scan_box_pinch_guard_for_side(ctx_s, 1)["is_singular_flat_veto"],
        )

        # Execution gate blocks sub-10-tick ATR14 denominators (KF-02)
        self.assertFalse(check_swing_c0_execution_gate(atr14=0.0, tick_size=10.0)["passed"])
        self.assertFalse(check_swing_c0_execution_gate(atr14=85.0, tick_size=10.0)["passed"])
        self.assertTrue(check_swing_c0_execution_gate(atr14=120.0, tick_size=10.0)["passed"])


if __name__ == "__main__":
    unittest.main()
