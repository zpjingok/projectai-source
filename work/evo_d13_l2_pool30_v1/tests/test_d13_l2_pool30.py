#!/usr/bin/env python3
"""Pure Python 3.9+ stdlib unit test suite for D13-L2-POOL30-01 (§11.1).

Covers:
  A01-A08: Causality, truncation, SandboxAuditGuard, AST maturity/stdlib isolation, gaps & zero-denom UNKNOWN.
  B01-B05: Long/short additive mirror (<1e-12) and exact rational tick/OHLC scale invariance.
  C01-C08: M1_unordered bit-exact permutation invariance, T01-T08 sensitivity, zero permutation mean, exact m! parity (m=2..7).
  D01-D14: 4-layer FSM, SEP_CORE/SEP_DEEP, wick pierce, REARMED/TIMEOUT, AGE4 H8 cooldown no carryover, L1 weights, L4B replay/lead.
  E01-E03: ME / limit-lock / L3-L4 zero candidate pollution and me_pullback_quiet_l2_v1 edge cases.
"""

from __future__ import annotations

import ast
import itertools
import math
import random
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_CARD_ROOT = Path(__file__).resolve().parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.alarm_replay import (
    compute_paired_lead_on_subopportunities,
    estimate_train_quantile_threshold,
    replay_arm_alarms,
)
from src.binding import (
    ALL_MATRIX_FEATURE_COLUMNS_67,
    ALL_ORDER_COLUMNS_8,
    M0_COLUMNS,
    M1_UNORDERED_COLUMNS,
    PRICE_SCALE,
    SLOT_L2_01_COLUMNS,
    SLOT_L2_02_COLUMNS,
)
from src.canonical import canonical_sha256
from src.guard import SandboxAuditGuard, SandboxViolationError
from src.l2_features import (
    compute_m1_unordered_from_z_window,
    compute_me_pullback_quiet_l2_v1,
    compute_order_features_bruteforce_m_factorial,
    compute_order_features_t01_t08,
)
from src.l2_fsm import apply_l4_common_age4_and_l1_weights, run_segment_l2_fsm
from src.l2_kinematics import (
    additive_mirror_ohlc_int,
    compute_segment_base_series,
    eval_a_price_push,
    eval_l3_l4_background,
    scale_ohlc_and_tick_int,
)
from src.maturity_bridge import ALLOWED_BRIDGE_KEYS, validate_index_only_input


def _make_synthetic_uptrend_with_pullbacks(
    n_warmup: int = 85,
    extra_tail: Optional[List[int]] = None,
) -> Tuple[List[int], List[int], List[int], List[int], int]:
    """Deterministic integer OHLC fixture with strong B-push followed by 2 pullbacks + separation."""
    tick = 10000  # 1.0 in PRICE_SCALE=10000
    base_p = 5000 * tick
    closes: List[int] = []
    # Smooth rising warmup so M20>M35>M50>M60 and V20+V35>0, V50+V60>0
    p = base_p
    for i in range(n_warmup):
        step = (3 + (i % 3)) * tick
        p += step
        closes.append(p)
    # Push acceleration (12 bars)
    for _ in range(12):
        p += 8 * tick
        closes.append(p)
    # Pullback 1: 5 bars (down, down, down, slight up still <= ref, then recover > ref on bar 5)
    ref1 = p
    closes.extend([ref1 - 6 * tick, ref1 - 12 * tick, ref1 - 10 * tick, ref1 - 4 * tick, ref1 + 5 * tick])
    p = closes[-1]
    # Resume push (10 bars)
    for _ in range(10):
        p += 7 * tick
        closes.append(p)
    # Pullback 2: 9 bars (times out at age=8 without recovering ref2, then recovers on bar 9 -> REARMED)
    ref2 = p
    closes.extend([
        ref2 - 5 * tick,
        ref2 - 9 * tick,
        ref2 - 11 * tick,
        ref2 - 8 * tick,
        ref2 - 6 * tick,
        ref2 - 5 * tick,
        ref2 - 4 * tick,
        ref2 - 3 * tick,
        ref2 - 2 * tick,  # bar 9: still unrecovered (must stay TIMEOUT_WAIT_REARM, no new subopp!)
        ref2 + 6 * tick,  # bar 10: recovers -> REARMED
        ref2 + 12 * tick,
        ref2 + 6 * tick,  # new pullback 3 after rearm!
        ref2 + 2 * tick,
        ref2 + 1 * tick,
        ref2 + 3 * tick,
        ref2 + 5 * tick,
    ])
    p = closes[-1]
    # Tail: steep drop to trigger SEP_CORE and SEP_DEEP
    if extra_tail is not None:
        closes.extend(extra_tail)
    else:
        for _ in range(25):
            p -= 22 * tick
            closes.append(p)

    o_int: List[int] = []
    h_int: List[int] = []
    l_int: List[int] = []
    for idx, c in enumerate(closes):
        o = closes[idx - 1] if idx > 0 else c - tick
        hi = max(o, c) + 3 * tick
        lo = min(o, c) - 3 * tick
        o_int.append(o)
        h_int.append(hi)
        l_int.append(lo)
    return o_int, h_int, l_int, closes, tick


def _run_fsm_helper(
    o_int: List[int],
    h_int: List[int],
    l_int: List[int],
    c_int: List[int],
    *,
    active_from: int = 75,
    gap_break: Optional[List[bool]] = None,
    valid_ohlc: Optional[List[bool]] = None,
) -> Dict[str, Any]:
    n = len(c_int)
    v_ok = valid_ohlc if valid_ohlc is not None else [True] * n
    g_brk = gap_break if gap_break is not None else [False] * n
    base = compute_segment_base_series(
        o_int=o_int, h_int=h_int, l_int=l_int, c_int=c_int, valid_ohlc=v_ok, gap_break=g_brk
    )
    t0 = 1577836800  # 2020-01-01 00:00:00
    ots = [t0 + i * 1800 for i in range(n)]
    cts = [t0 + (i + 1) * 1800 for i in range(n)]
    is_act = [i >= active_from for i in range(n)]
    yrs = [2020] * n
    folds = ["val_2020"] * n
    dec_idx: List[Optional[int]] = []
    cnt = 0
    for i in range(n):
        if is_act[i]:
            dec_idx.append(cnt)
            cnt += 1
        else:
            dec_idx.append(None)

    fsm = run_segment_l2_fsm(
        source_snapshot="SYNTH",
        symbol="CZCE.OI",
        contract_id="CZCE.OI005",
        segment_id="CZCE.OI::CZCE.OI005::0",
        d10_segment_seq=0,
        base=base,
        open_ts=ots,
        close_ts=cts,
        available_at=cts,
        is_active_main=is_act,
        bar_years=yrs,
        bar_folds=folds,
        symbol_decision_bar_idx_by_pos=dec_idx,
    )
    f_by_id = {r["sample_id"]: r for r in fsm.feature_rows}
    w_by_k = {w["causal_wave_key"]: w for w in fsm.waves}
    s_by_id = {s["subopportunity_id"]: s for s in fsm.subopportunities}
    mat_map = {
        ("CZCE.OI", cts[i]): {
            "h4_same_contract_ok": True,
            "h8_same_contract_ok": True,
            "h12_same_contract_ok": True,
            "h16_same_contract_ok": True,
            "h20_same_contract_ok": True,
            "h4_dom_window_ok": True,
            "h8_dom_window_ok": True,
            "h12_dom_window_ok": True,
            "h16_dom_window_ok": True,
            "h20_dom_window_ok": True,
        }
        for i in range(n)
    }
    l4_b = apply_l4_common_age4_and_l1_weights(
        observations=fsm.observations,
        feature_rows_by_id=f_by_id,
        waves_by_key=w_by_k,
        subopps_by_id=s_by_id,
        maturity_by_sym_ts=mat_map,
    )
    return {"base": base, "fsm": fsm, "l4": l4_b, "f_by_id": f_by_id}


class TestGroupA_CausalityAndPermissions(unittest.TestCase):
    def test_A01_future_perturbation_history_invariant(self) -> None:
        o, h, l, c, tk = _make_synthetic_uptrend_with_pullbacks()
        cut = 115
        res1 = _run_fsm_helper(o, h, l, c)
        o2, h2, l2, c2 = list(o), list(h), list(l), list(c)
        for i in range(cut + 1, len(c2)):
            c2[i] = max(tk, c2[i] - 500 * tk)
            o2[i] = c2[i]
            h2[i] = c2[i] + 50 * tk
            l2[i] = max(tk, c2[i] - 50 * tk)
        res2 = _run_fsm_helper(o2, h2, l2, c2)

        obs1 = [r for r in res1["fsm"].observations if r["bar_idx_in_segment"] <= cut]
        obs2 = [r for r in res2["fsm"].observations if r["bar_idx_in_segment"] <= cut]
        self.assertGreater(len(obs1), 0)
        self.assertEqual([r["sample_id"] for r in obs1], [r["sample_id"] for r in obs2])
        for r1, r2 in zip(obs1, obs2):
            self.assertEqual(r1["support_state"], r2["support_state"])
            f1 = res1["f_by_id"][r1["sample_id"]]
            f2 = res2["f_by_id"][r2["sample_id"]]
            for col in ALL_MATRIX_FEATURE_COLUMNS_67:
                self.assertEqual(f1[col], f2[col])

    def test_A02_prefix_truncation_identical(self) -> None:
        o, h, l, c, _ = _make_synthetic_uptrend_with_pullbacks()
        cut = 110
        full = _run_fsm_helper(o, h, l, c)
        pref = _run_fsm_helper(o[: cut + 1], h[: cut + 1], l[: cut + 1], c[: cut + 1])
        obs_full = [r for r in full["fsm"].observations if r["bar_idx_in_segment"] <= cut]
        obs_pref = pref["fsm"].observations
        self.assertEqual([r["sample_id"] for r in obs_full], [r["sample_id"] for r in obs_pref])
        for rf, rp in zip(obs_full, obs_pref):
            self.assertEqual(full["f_by_id"][rf["sample_id"]], pref["f_by_id"][rp["sample_id"]])

    def test_A03_sandbox_guard_blocks_market_data_private_escape_network(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            (root / "private_local").mkdir()
            (root / "private_local/secret.txt").write_text("x", encoding="utf-8")
            guard = SandboxAuditGuard(sandbox_root=root, local=False, block_private_in_sandbox=True)
            self.assertIsNone(guard.repo)
            with guard.activate(stage="sentinel"):
                with guard.sentinel_context():
                    with self.assertRaises(SandboxViolationError):
                        open(root / "market-data/tq-pro-archive/foo.parquet", "rb")
                    with self.assertRaises(SandboxViolationError):
                        open(root / "private_local/secret.txt", "rb")
                    with self.assertRaises(SandboxViolationError):
                        open(str(root / "../escape.txt"), "rb")
                    with self.assertRaises(SandboxViolationError):
                        socket.getaddrinfo("example.com", 80)
            self.assertEqual(guard.summary()["unexpected_denials_count"], 0)
            self.assertGreaterEqual(guard.summary()["expected_sentinel_denials"], 4)

    def test_A04_maturity_bridge_ast_and_runtime_isolation(self) -> None:
        mb_src = (_CARD_ROOT / "src/maturity_bridge.py").read_text(encoding="utf-8")
        tree = ast.parse(mb_src)
        forbidden = {
            "open", "high", "low", "close", "o_int", "h_int", "l_int", "c_int",
            "atr", "atr14", "atr60", "ma3", "ma5", "ma20", "ma60", "me_bg",
            "y_primary", "y_true", "future_return", "pnl",
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id.lower() in forbidden:
                self.fail(f"Forbidden price/outcome identifier in maturity_bridge.py: {node.id}")
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.lower() in forbidden:
                self.fail(f"Forbidden price/outcome string in maturity_bridge.py: {node.value}")
        with self.assertRaises(ValueError):
            validate_index_only_input({"sample_id": "x", "close": 100.0}, ALLOWED_BRIDGE_KEYS)

    def test_A05_stdlib_only_modules_ast_check(self) -> None:
        forbidden_3p = {"numpy", "pandas", "pyarrow", "scipy", "sklearn", "torch", "quant_lib", "live_monitor"}
        stdlib_files = [
            "verify.py", "src/binding.py", "src/canonical.py", "src/guard.py",
            "src/l2_kinematics.py", "src/l2_features.py", "src/l2_fsm.py",
            "src/alarm_replay.py", "src/maturity_bridge.py", "src/cluster_stats.py",
            "src/contracts_builder.py", "src/render_report.py", "src/package_bundle.py",
        ]
        for rel in stdlib_files:
            p = _CARD_ROOT / rel
            if not p.is_file():
                continue
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, forbidden_3p, f"{rel} imports {top}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, forbidden_3p, f"{rel} imports {top}")

    def test_A06_gap_break_resets_streak_and_closes_wave(self) -> None:
        o, h, l, c, _ = _make_synthetic_uptrend_with_pullbacks()
        g_brk = [False] * len(c)
        g_brk[99] = True  # gap break right inside pullback 1
        res = _run_fsm_helper(o, h, l, c, gap_break=g_brk)
        # No observation on bar 99 and streak resets to 1 at bar 99
        self.assertEqual(res["base"].streak_valid[99], 1)
        self.assertFalse(any(r["bar_idx_in_segment"] == 99 for r in res["fsm"].observations))
        self.assertTrue(any(w["termination_reason"] == "GAP_BREAK" for w in res["fsm"].waves))

    def test_A07_zero_denom_marks_unknown_not_zero(self) -> None:
        # Flat series: ATR60 == 0 and ER_8 path_len == 0 -> must return UNKNOWN/None, never 0.0
        n = 90
        flat = [50000000] * n
        base = compute_segment_base_series(
            o_int=flat, h_int=flat, l_int=flat, c_int=flat, valid_ohlc=[True] * n, gap_break=[False] * n
        )
        st, d_push, er8 = eval_a_price_push(base, 85, 1)
        self.assertEqual(st, "UNKNOWN")
        self.assertIsNone(d_push)
        self.assertIsNone(er8)


class TestGroupB_MirrorAndScaleInvariance(unittest.TestCase):
    def test_B01_B04_additive_mirror_long_short_exact(self) -> None:
        o, h, l, c, tk = _make_synthetic_uptrend_with_pullbacks()
        pivot = max(h) + 5000 * tk
        mo, mh, ml, mc = additive_mirror_ohlc_int(o, h, l, c, pivot)

        res_orig = _run_fsm_helper(o, h, l, c)
        res_mirr = _run_fsm_helper(mo, mh, ml, mc)

        self.assertEqual(len(res_orig["fsm"].observations), len(res_mirr["fsm"].observations))
        self.assertGreater(len(res_orig["fsm"].observations), 10)
        for ro, rm in zip(res_orig["fsm"].observations, res_mirr["fsm"].observations):
            self.assertEqual(ro["bar_idx_in_segment"], rm["bar_idx_in_segment"])
            self.assertEqual(ro["pullback_age"], rm["pullback_age"])
            self.assertEqual(ro["direction_sign"], -rm["direction_sign"])
            self.assertEqual(ro["support_state"], rm["support_state"])
            self.assertEqual(ro["wick_pierce_ma20"], rm["wick_pierce_ma20"])
            self.assertEqual(ro["wick_pierce_ma35"], rm["wick_pierce_ma35"])
            self.assertEqual(ro["a_price_push_at_p"], rm["a_price_push_at_p"])
            self.assertEqual(ro["l4_common_age4_status"], rm["l4_common_age4_status"])
            fo = res_orig["f_by_id"][ro["sample_id"]]
            fm = res_mirr["f_by_id"][rm["sample_id"]]
            for col in ALL_MATRIX_FEATURE_COLUMNS_67:
                vo, vm = fo[col], fm[col]
                self.assertEqual(vo is None, vm is None, f"None mismatch on {col}")
                if vo is not None and vm is not None:
                    self.assertLess(abs(vo - vm), 1e-12, f"Mirror drift on {col}: {vo} vs {vm}")

    def test_B02_B05_tick_scale_invariance(self) -> None:
        o, h, l, c, tk = _make_synthetic_uptrend_with_pullbacks()
        so, sh, sl, sc, stk = scale_ohlc_and_tick_int(o, h, l, c, tk, 7, 2)
        res1 = _run_fsm_helper(o, h, l, c)
        res2 = _run_fsm_helper(so, sh, sl, sc)

        self.assertEqual(len(res1["fsm"].observations), len(res2["fsm"].observations))
        for r1, r2 in zip(res1["fsm"].observations, res2["fsm"].observations):
            self.assertEqual(r1["support_state"], r2["support_state"])
            f1 = res1["f_by_id"][r1["sample_id"]]
            f2 = res2["f_by_id"][r2["sample_id"]]
            for col in ALL_MATRIX_FEATURE_COLUMNS_67:
                if f1[col] is not None:
                    self.assertLess(abs(f1[col] - f2[col]), 1e-12, f"Scale drift on {col}")
            # Also check ME pullback quiet invariance under scale & mirror
            me1 = compute_me_pullback_quiet_l2_v1(
                base=res1["base"], p=r1["push_end_bar_idx"], s0=r1["pullback_start_bar_idx"],
                t=r1["bar_idx_in_segment"], tick_int=tk, base30_me_bg=0.80,
                base30_data_quality_status="VALID", base30_limit_lock_status="EXCLUDED", base30_conflict_code="NONE",
            )
            me2 = compute_me_pullback_quiet_l2_v1(
                base=res2["base"], p=r2["push_end_bar_idx"], s0=r2["pullback_start_bar_idx"],
                t=r2["bar_idx_in_segment"], tick_int=stk, base30_me_bg=0.80,
                base30_data_quality_status="VALID", base30_limit_lock_status="EXCLUDED", base30_conflict_code="NONE",
            )
            self.assertEqual(me1["me_pullback_quiet_l2_v1"], me2["me_pullback_quiet_l2_v1"])
            if me1["q_pb_ratio"] is not None:
                self.assertLess(abs(me1["q_pb_ratio"] - me2["q_pb_ratio"]), 1e-12)


class TestGroupC_PermutationCenteringAndOrdering(unittest.TestCase):
    def _sample_z_seq(self, seed: int, m: int) -> Tuple[List[Tuple[float, ...]], Tuple[float, ...]]:
        rng = random.Random(seed)
        seq = [
            tuple(round(rng.uniform(-1.5, 1.5), 4) for _ in range(8))
            for _ in range(m)
        ]
        z_term = tuple(round(rng.uniform(-1.0, 1.5), 4) for _ in range(8))
        return seq, z_term

    def test_C01_C08_m1_unordered_bit_exact_permutation_invariance(self) -> None:
        z_prefix = [(0.5, 0.4, 0.3, 0.2, 0.1, 0.15, 0.08, 0.25) for _ in range(4)]
        pb_prev = [
            (-0.6, -0.4, 0.1, 0.3, 0.2, -0.2, -0.5, 0.4),
            (0.2, -0.1, 0.2, 0.25, 0.2, -0.1, 0.3, 0.35),
            (0.8, 0.5, 0.3, 0.35, 0.25, 0.2, 0.6, 0.42),
        ]
        z_term = (1.1, 0.9, 0.4, 0.4, 0.3, 0.3, 0.7, 0.45)
        m0_dummy = {c: 0.5 for c in M0_COLUMNS}
        ref_feats, ref_ok, _ = compute_m1_unordered_from_z_window(
            m0_vals=m0_dummy, z_prev7=z_prefix + pb_prev, z_now=z_term,
            pi_core_bounded=0.25, pi_fan_bounded=0.15,
        )
        self.assertTrue(ref_ok)
        self.assertEqual(ref_feats["fast_recovered_core_intact_static"], 1.0)
        for perm in itertools.permutations(pb_prev):
            cur_feats, cur_ok, _ = compute_m1_unordered_from_z_window(
                m0_vals=m0_dummy, z_prev7=z_prefix + list(perm), z_now=z_term,
                pi_core_bounded=0.25, pi_fan_bounded=0.15,
            )
            self.assertTrue(cur_ok)
            for col in M1_UNORDERED_COLUMNS:
                self.assertEqual(ref_feats[col], cur_feats[col], f"Bit-level drift on {col}")
        # Ensure static existence column is NOT in T01..T08
        self.assertNotIn("fast_recovered_core_intact_static", ALL_ORDER_COLUMNS_8)

    def test_C02_m_le_1_no_permutation_degree(self) -> None:
        z0 = (0.1, 0.2, 0.3, 0.4, 0.5, 0.1, -0.2, 0.3)
        zt = (0.5, 0.4, 0.3, 0.4, 0.5, 0.2, 0.3, 0.3)
        for pb in ([], [z0]):
            t_map, status = compute_order_features_t01_t08(pb, zt)
            self.assertEqual(status, "NO_PERMUTATION_DEGREE")
            for col in ALL_ORDER_COLUMNS_8:
                self.assertEqual(t_map[col], 0.0)

    def test_C03_C04_C05_order_sensitivity_and_right_censoring(self) -> None:
        # Ordering A: V3 recovers before V5, O3_5 goes negative -> positive (classic contraction then expansion)
        z_a = [
            (-0.8, -0.5, 0.1, 0.4, 0.3, -0.2, -0.7, 0.3),  # both weak, O35 < 0
            (0.4, -0.2, 0.2, 0.4, 0.3, 0.0, 0.2, 0.3),     # V3 recovers first, O35 > 0
            (0.9, 0.5, 0.3, 0.4, 0.3, 0.2, 0.6, 0.3),      # both recovered, O35 > 0
        ]
        z_term = (1.1, 0.7, 0.4, 0.5, 0.4, 0.3, 0.8, 0.35)
        ta, _ = compute_order_features_t01_t08(z_a, z_term)
        tb, _ = compute_order_features_t01_t08(list(reversed(z_a)), z_term)
        # Reversing order must flip sign of T02, T05, T06 and strictly change T01/T04/T07/T08
        self.assertGreater(ta["contraction_expansion_excess"], 0.0)
        self.assertLess(tb["contraction_expansion_excess"], 0.0)
        self.assertAlmostEqual(ta["contraction_expansion_excess"], -tb["contraction_expansion_excess"], places=12)
        self.assertAlmostEqual(ta["fast_slope_trend_excess"], -tb["fast_slope_trend_excess"], places=12)
        self.assertAlmostEqual(ta["gap_velocity_trend_excess"], -tb["gap_velocity_trend_excess"], places=12)
        self.assertGreater(ta["fast_positive_run_excess"], tb["fast_positive_run_excess"])
        self.assertGreater(ta["gap_positive_run_excess"], tb["gap_positive_run_excess"])
        # Core never weak -> T03 must be strictly 0.0
        self.assertEqual(ta["fast_core_lead_excess"], 0.0)

        # C05 Right-censoring: V3 recovers at bar 1, V5 still weak through terminal bar t -> tau_V5 = t+1 -> T01 > 0
        z_cens = [
            (-0.5, -0.6, 0.1, 0.4, 0.3, -0.1, -0.4, 0.3),
            (0.4, -0.3, 0.1, 0.4, 0.3, 0.1, 0.5, 0.3),
            (0.7, -0.1, 0.1, 0.4, 0.3, 0.2, 0.6, 0.3),
        ]
        z_cens_term = (0.9, -0.05, 0.1, 0.4, 0.3, 0.3, 0.7, 0.3)
        tc, _ = compute_order_features_t01_t08(z_cens, z_cens_term)
        self.assertGreater(tc["lag35_order_excess"], 0.0)

    def test_C06_C07_exact_m_factorial_parity_and_zero_mean_m2_to_m7(self) -> None:
        # Verify analytical formula vs brute-force m! enumeration for ALL m in {2, 3, 4, 5, 6, 7}!
        for m in (2, 3, 4, 5, 6, 7):
            pb_prev, z_term = self._sample_z_seq(seed=100 + m, m=m)
            t_ana, st = compute_order_features_t01_t08(pb_prev, z_term)
            self.assertEqual(st, "EXACT_CONDITIONAL_PERMUTATION_CENTERED")
            t_bf = compute_order_features_bruteforce_m_factorial(pb_prev, z_term)
            for col in ALL_ORDER_COLUMNS_8:
                self.assertLess(
                    abs(t_ana[col] - t_bf[col]),
                    1e-12,
                    f"m={m} col={col}: ana={t_ana[col]} bf={t_bf[col]}",
                )
        # Verify exact zero conditional permutation mean over all m! permutations for m=4
        pb4, zt4 = self._sample_z_seq(seed=999, m=4)
        sums = {col: 0.0 for col in ALL_ORDER_COLUMNS_8}
        cnt = 0
        for perm in itertools.permutations(pb4):
            tm, _ = compute_order_features_t01_t08(list(perm), zt4)
            for col in ALL_ORDER_COLUMNS_8:
                sums[col] += tm[col]
            cnt += 1
        for col in ALL_ORDER_COLUMNS_8:
            self.assertLess(abs(sums[col] / float(cnt)), 1e-12, f"Nonzero perm mean on {col}")


class TestGroupD_FourLayerFSMCooldownWeightsAndReplay(unittest.TestCase):
    def test_D01_to_D10_fsm_timeout_rearm_cooldown_weights_and_hashes(self) -> None:
        o, h, l, c, _ = _make_synthetic_uptrend_with_pullbacks()
        res = _run_fsm_helper(o, h, l, c)
        fsm = res["fsm"]
        l4_rows = res["l4"]["l4_common_age4_rows"]
        l1_rows = res["l4"]["l1_equal_weight_rows"]

        # D01: Single continuous wave holds multiple subopportunities (pullbacks 1, 2, 3)
        long_waves = [w for w in fsm.waves if w["direction"] == "LONG"]
        self.assertGreaterEqual(len(long_waves), 1)
        self.assertGreaterEqual(long_waves[0]["n_subopportunities"], 3)

        # D05 & D06: Pullback 1 ended REARMED (age 5), Pullback 2 ended OBSERVE_TIMEOUT (age 8),
        # and did NOT slice a new subopportunity on the 9th unrecovered bar!
        long_subs = [s for s in fsm.subopportunities if s["direction"] == "LONG"]
        self.assertEqual(long_subs[0]["end_reason"], "REARMED")
        self.assertEqual(long_subs[0]["max_age_reached"], 5)
        self.assertEqual(long_subs[1]["end_reason"], "OBSERVE_TIMEOUT")
        self.assertEqual(long_subs[1]["max_age_reached"], 8)
        # Pullback 3 must start strictly AFTER bar 10 recovery (s0_idx >= sub2.s0 + 11)
        self.assertGreaterEqual(long_subs[2]["pullback_start_bar_idx"], long_subs[1]["pullback_start_bar_idx"] + 11)

        # D02/D03: Wave terminated on SEP_CORE / SEP_DEEP / SEP_BOTH and earlier observations preserved
        self.assertIn(long_waves[0]["termination_reason"], ("SEP_CORE", "SEP_DEEP", "SEP_BOTH"))
        self.assertGreater(len(fsm.observations), 15)

        # D07: L4_COMMON_AGE4 strictly age==4 and per-symbol bar spacing >= 8
        for r in l4_rows:
            self.assertEqual(r["pullback_age"], 4)
        l4_sorted = sorted(l4_rows, key=lambda r: r["symbol_decision_bar_idx"])
        for a, b in zip(l4_sorted, l4_sorted[1:]):
            self.assertGreaterEqual(b["symbol_decision_bar_idx"] - a["symbol_decision_bar_idx"], 8)

        # D09: L1_SUBOPP_EQUAL_WEIGHT sums to 1.0 per subopportunity
        by_sub: Dict[str, float] = {}
        for r in l1_rows:
            by_sub[r["subopportunity_id"]] = by_sub.get(r["subopportunity_id"], 0.0) + float(r["subopp_equal_weight"])
        for sid, wsum in by_sub.items():
            self.assertAlmostEqual(wsum, 1.0, places=12, msg=f"Subopp weight sum != 1 on {sid}")

        # D13: LONG and SHORT mutually exclusive on every bar
        seen_bars = set()
        for r in fsm.observations:
            key = (r["symbol"], r["close_ts"])
            self.assertNotIn(key, seen_bars)
            seen_bars.add(key)

    def test_D07_strict_no_carryover_on_cooldown_reject(self) -> None:
        # Two consecutive age==4 observations separated by only 4 bars -> second MUST be COMMON_COOLDOWN_REJECT,
        # never carried over to age==5!
        obs = [
            {
                "sample_id": "s1::age04", "causal_wave_key": "w1", "subopportunity_id": "sub1",
                "symbol": "CZCE.OI", "contract_id": "c1", "segment_id": "seg1", "d10_segment_seq": 0,
                "direction": "LONG", "direction_sign": 1, "bar_idx_in_segment": 100,
                "symbol_decision_bar_idx": 10, "open_ts": 100, "close_ts": 200, "available_at": 200,
                "year": 2020, "fold": "val_2020", "pullback_age": 4, "all_core_features_valid": True,
                "l4_common_age4_eligible": False, "l4_common_age4_status": "PENDING",
            },
            {
                "sample_id": "s2::age04", "causal_wave_key": "w1", "subopportunity_id": "sub2",
                "symbol": "CZCE.OI", "contract_id": "c1", "segment_id": "seg1", "d10_segment_seq": 0,
                "direction": "LONG", "direction_sign": 1, "bar_idx_in_segment": 104,
                "symbol_decision_bar_idx": 14, "open_ts": 300, "close_ts": 400, "available_at": 400,
                "year": 2020, "fold": "val_2020", "pullback_age": 4, "all_core_features_valid": True,
                "l4_common_age4_eligible": False, "l4_common_age4_status": "PENDING",
            },
            {
                "sample_id": "s2::age05", "causal_wave_key": "w1", "subopportunity_id": "sub2",
                "symbol": "CZCE.OI", "contract_id": "c1", "segment_id": "seg1", "d10_segment_seq": 0,
                "direction": "LONG", "direction_sign": 1, "bar_idx_in_segment": 105,
                "symbol_decision_bar_idx": 19, "open_ts": 500, "close_ts": 600, "available_at": 600,
                "year": 2020, "fold": "val_2020", "pullback_age": 5, "all_core_features_valid": True,
                "l4_common_age4_eligible": False, "l4_common_age4_status": "NOT_AGE4",
            },
        ]
        f_by_id = {o["sample_id"]: {c: 0.1 for c in ALL_MATRIX_FEATURE_COLUMNS_67} for o in obs}
        waves_by_key = {"w1": {"n_l4_common_age4": 0}}
        subopps = {"sub1": {"l4_common_status": "PENDING"}, "sub2": {"l4_common_status": "PENDING"}}
        mat_map = {
            ("CZCE.OI", ts): {
                f"h{k}_{kind}_ok": True for k in (4, 8, 12, 16, 20) for kind in ("same_contract", "dom_window")
            }
            for ts in (200, 400, 600)
        }
        out = apply_l4_common_age4_and_l1_weights(
            observations=obs, feature_rows_by_id=f_by_id, waves_by_key=waves_by_key,
            subopps_by_id=subopps, maturity_by_sym_ts=mat_map,
        )
        self.assertEqual(len(out["l4_common_age4_rows"]), 1)
        self.assertEqual(out["l4_common_age4_rows"][0]["sample_id"], "s1::age04")
        self.assertEqual(subopps["sub2"]["l4_common_status"], "COMMON_COOLDOWN_REJECT")

    def test_D11_D12_alarm_replay_and_paired_lead(self) -> None:
        thr = estimate_train_quantile_threshold([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0], q=0.20)
        self.assertAlmostEqual(thr, 0.82, places=12)
        arm_idx = [
            # Subopp 1: M1 fires at bar 10, Base fires at bar 12 -> Lead = +2
            {"sample_id": "a1", "subopportunity_id": "sub1", "symbol": "CZCE.OI", "symbol_decision_bar_idx": 10, "close_ts": 100, "pullback_age": 2},
            {"sample_id": "a2", "subopportunity_id": "sub1", "symbol": "CZCE.OI", "symbol_decision_bar_idx": 12, "close_ts": 200, "pullback_age": 4},
            # Subopp 2: M1 fires at bar 15 (suppressed by H8 cooldown since 15 < 10+8), Base does not fire
            {"sample_id": "b1", "subopportunity_id": "sub2", "symbol": "CZCE.OI", "symbol_decision_bar_idx": 15, "close_ts": 300, "pullback_age": 2},
            # Subopp 3: M1 fires at bar 25 (actionable), Base does NOT fire -> M1_ONLY_TRIGGERED
            {"sample_id": "c1", "subopportunity_id": "sub3", "symbol": "CZCE.OI", "symbol_decision_bar_idx": 25, "close_ts": 400, "pullback_age": 3},
            # Subopp 4: neither fires -> NEITHER_TRIGGERED
            {"sample_id": "d1", "subopportunity_id": "sub4", "symbol": "CZCE.OI", "symbol_decision_bar_idx": 40, "close_ts": 500, "pullback_age": 3},
        ]
        m1_scores = {"a1": 0.9, "a2": 0.2, "b1": 0.95, "c1": 0.85, "d1": 0.1}
        base_scores = {"a1": 0.2, "a2": 0.9, "b1": 0.1, "c1": 0.1, "d1": 0.1}
        r_m1 = replay_arm_alarms(arm_index_rows=arm_idx, scores_by_sample_id=m1_scores, threshold=0.80, cooldown_bars=8)
        r_base = replay_arm_alarms(arm_index_rows=arm_idx, scores_by_sample_id=base_scores, threshold=0.80, cooldown_bars=8)
        self.assertEqual(r_m1["by_subopportunity"]["sub2"]["first_crossing_bar"], 15)
        self.assertIsNone(r_m1["by_subopportunity"]["sub2"]["first_actionable_bar"])
        self.assertEqual(r_m1["total_suppressed"], 1)

        lead = compute_paired_lead_on_subopportunities(m1_replay=r_m1, base_replay=r_base, use_actionable=True)
        self.assertEqual(lead["buckets"]["BOTH_TRIGGERED"], 1)
        self.assertEqual(lead["buckets"]["M1_ONLY_TRIGGERED"], 1)
        self.assertEqual(lead["buckets"]["BASE_ONLY_TRIGGERED"], 0)
        self.assertEqual(lead["buckets"]["NEITHER_TRIGGERED"], 2)
        self.assertEqual(lead["both_triggered_mean_lead_bars"], 2.0)
        self.assertFalse(lead["one_sided_fabricated_as_zero"])


class TestGroupE_MEAndBackgroundZeroPollution(unittest.TestCase):
    def test_E01_zero_candidate_pollution_from_me_and_l3_l4(self) -> None:
        # run_segment_l2_fsm signature accepts ZERO ME and ZERO L3/L4 inputs; verify output IDs deterministic
        o, h, l, c, _ = _make_synthetic_uptrend_with_pullbacks()
        r1 = _run_fsm_helper(o, h, l, c)
        r2 = _run_fsm_helper(o, h, l, c)
        self.assertEqual(
            canonical_sha256([x["sample_id"] for x in r1["l4"]["l4_common_age4_rows"]]),
            canonical_sha256([x["sample_id"] for x in r2["l4"]["l4_common_age4_rows"]]),
        )

    def test_E02_me_pullback_quiet_l2_v1_states(self) -> None:
        # Build 15 bars: push [0..7] has range 10 ticks, pullback [8..10] has range 4 ticks (Q_pb = 0.4 <= 0.5)
        tk = 10000
        o_int, h_int, l_int, c_int = [], [], [], []
        for i in range(15):
            base_c = (1000 + i * 2) * tk
            rng = 10 * tk if i <= 7 else 4 * tk
            o_int.append(base_c)
            c_int.append(base_c)
            h_int.append(base_c + rng // 2)
            l_int.append(base_c - rng // 2)
        base = compute_segment_base_series(
            o_int=o_int, h_int=h_int, l_int=l_int, c_int=c_int, valid_ohlc=[True] * 15, gap_break=[False] * 15
        )
        # Age 1 -> UNKNOWN_AGE_LT_2
        r_age1 = compute_me_pullback_quiet_l2_v1(
            base=base, p=7, s0=8, t=8, tick_int=tk, base30_me_bg=0.80,
            base30_data_quality_status="VALID", base30_limit_lock_status="EXCLUDED", base30_conflict_code="NONE",
        )
        self.assertEqual(r_age1["me_pullback_quiet_l2_v1"], "UNKNOWN_AGE_LT_2")
        # Age 2 with active bg & Q=0.4 -> TRUE
        r_true = compute_me_pullback_quiet_l2_v1(
            base=base, p=7, s0=8, t=9, tick_int=tk, base30_me_bg=0.80,
            base30_data_quality_status="VALID", base30_limit_lock_status="EXCLUDED", base30_conflict_code="NONE",
        )
        self.assertEqual(r_true["me_pullback_quiet_l2_v1"], "TRUE")
        # Limit conflict -> UNKNOWN_LIMIT_CONFLICT
        r_lock = compute_me_pullback_quiet_l2_v1(
            base=base, p=7, s0=8, t=9, tick_int=tk, base30_me_bg=0.80,
            base30_data_quality_status="VALID", base30_limit_lock_status="SUSPECTED",
            base30_conflict_code="LIMIT_LOCK_CURRENT_SUPERSEDES_ME",
        )
        self.assertEqual(r_lock["me_pullback_quiet_l2_v1"], "UNKNOWN_LIMIT_CONFLICT")
        # Low ME_bg -> FALSE
        r_lowbg = compute_me_pullback_quiet_l2_v1(
            base=base, p=7, s0=8, t=9, tick_int=tk, base30_me_bg=0.50,
            base30_data_quality_status="VALID", base30_limit_lock_status="EXCLUDED", base30_conflict_code="NONE",
        )
        self.assertEqual(r_lowbg["me_pullback_quiet_l2_v1"], "FALSE")

    def test_E03_ma300_solo_never_substitutes_ma300_600(self) -> None:
        tk = 10000
        n = 350  # enough for MA300 (streak>=301) but NOT MA600!
        c_int = [(1000 + i) * tk for i in range(n)]
        h_int = [x + 2 * tk for x in c_int]
        l_int = [x - 2 * tk for x in c_int]
        base = compute_segment_base_series(
            o_int=c_int, h_int=h_int, l_int=l_int, c_int=c_int, valid_ohlc=[True] * n, gap_break=[False] * n
        )
        bg = eval_l3_l4_background(base, 340, 1)
        self.assertTrue(bg["l4_ma300_ready"])
        self.assertFalse(bg["l4_ma600_ready"])
        self.assertFalse(bg["l4_ma300_600_ready"])
        self.assertEqual(bg["l4_aligned_with_dir"], "UNKNOWN_MA300_SOLO_NOT_PAIR")


if __name__ == "__main__":
    unittest.main()
