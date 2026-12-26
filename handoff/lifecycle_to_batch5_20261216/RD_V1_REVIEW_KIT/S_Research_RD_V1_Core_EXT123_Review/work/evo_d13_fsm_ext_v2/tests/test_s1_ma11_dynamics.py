"""Stage 1 tests for D13-FSM-EXT-V2-01 (V1.1): 11-MA bilateral dynamics, 4 acceptance gates, and .npz prefix base."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pyarrow.parquet as pq
import pytest

CARD_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding_v2 import (
    EXPECTED_BILATERAL_ROWS,
    EXPECTED_OBSERVED_BARS,
    EXPECTED_SEGMENTS,
    FLOAT_ABS_TOL,
    MA_PERIODS_11,
)
from src.ma11_line_dynamics_v2 import (
    GATE1_IDENTITY_TOL,
    GATE2_MIRROR_TOL,
    GATE4_NUM_CUTOFFS,
    MA11_DEDUCT_K3_PERIODS_7,
    NPZ_FILENAME,
    PARQUET_FILENAME,
    compute_segment_local_npz_payload,
    compute_segment_ma11_dynamics,
    flip_segment_prices,
    ma11_table_col_specs,
)
from src.segment_stream_loader import compute_segment_stream


# ---------------------------------------------------------------------------
# 1. Schema & Equal-Weight 11-MA Specification Test
# ---------------------------------------------------------------------------


def test_ma11_schema_exact_117_columns() -> None:
    specs = ma11_table_col_specs()
    assert len(specs) == 117
    names = [c for c, _ in specs]
    assert len(set(names)) == 117
    # 11 identity cols including int8 direction
    assert names[:11] == [
        "bar_id",
        "symbol",
        "symbol_group",
        "contract_id",
        "segment_id",
        "bar_idx_in_segment",
        "close_ts",
        "available_at",
        "decision_at",
        "year",
        "direction",
    ]
    assert dict(specs)["direction"] == "int8"
    for p in MA_PERIODS_11:
        for sfx, dt_tag in (
            ("ready", "bool"),
            ("act_imp_atr60", "float64"),
            ("drop_imp_atr60", "float64"),
            ("dist_c_atr60", "float64"),
            ("dist_adv_atr60", "float64"),
            ("vel_streak", "int32"),
            ("last_turn_up_obs_idx", "int32"),
            ("laminar_never_weak", "bool"),
            ("neg_feedback", "float64"),
        ):
            assert dict(specs)[f"ma{p}_{sfx}"] == dt_tag
    for p in MA11_DEDUCT_K3_PERIODS_7:
        assert dict(specs)[f"ma{p}_deduct_tw_k3"] == "float64"


# ---------------------------------------------------------------------------
# 2. Pure-Python Reference Oracle Cross-Check (Streaks, Turn-Up, Laminar, Neg-Feedback, w=50 ER)
# ---------------------------------------------------------------------------


def test_synthetic_oracle_streaks_turnup_laminar_neg_feedback_and_w50() -> None:
    # Construct 140 bars with clear uptrend, flat pause, pullback, reversal, and a gap_break at bar 85
    n = 140
    o_int: List[int] = []
    h_int: List[int] = []
    l_int: List[int] = []
    c_int: List[int] = []
    gb = [False] * n
    gb[85] = True

    price = 2000000
    for i in range(n):
        if i < 25:
            delta = 4000  # steady uptrend -> laminar_never_weak stays True for early bars
        elif i < 30:
            delta = 0  # flat -> velocity drops to 0 / <= 0
        elif i < 45:
            delta = -5000  # downtrend -> negative streak for +1, positive streak for -1
        elif i < 85:
            delta = 6000  # turn-up -> last_turn_up_obs_idx recorded!
        else:
            delta = -3000 if (i % 4 != 0) else 1000
        price += delta
        o_int.append(price - 1000)
        h_int.append(price + 8000)
        l_int.append(price - 7000)
        c_int.append(price)

    seg = compute_segment_stream(
        segment_id="SYNTH.ORACLE|01",
        symbol="SYNTH.O",
        contract_id="SYNTH.O01",
        d10_segment_seq=1,
        tick_size=1.0,
        bar_idx_in_segment=list(range(n)),
        open_ts=list(range(0, n * 1800, 1800)),
        close_ts=list(range(1800, (n + 1) * 1800, 1800)),
        available_at=list(range(1800, (n + 1) * 1800, 1800)),
        open_int=o_int,
        high_int=h_int,
        low_int=l_int,
        close_int=c_int,
        valid_ohlc=[True] * n,
        gap_break=gb,
        decision_eligible=[True] * n,
    )
    dyn = compute_segment_ma11_dynamics(seg)

    # Pure-Python bar-by-bar oracle for p=50 (explicitly testing w(50)=50 ER!) and p=5 across both directions
    for p in (5, 50):
        p_idx = MA_PERIODS_11.index(p)
        w_er = min(p, 60)
        for d_idx, s in enumerate((1, -1)):
            run_c: List[int] = []
            prev_sgn: Optional[int] = None
            cur_streak = 0
            cur_turn_up = -1
            cur_laminar = True

            for i in range(n):
                if gb[i]:
                    run_c.clear()
                    prev_sgn = None
                    cur_streak = 0
                    cur_turn_up = -1
                    cur_laminar = True

                run_c.append(c_int[i])
                st = len(run_c)
                if st >= p + 1:
                    v = s * (run_c[-1] - run_c[-1 - p])
                    sgn = 1 if v > 0 else (-1 if v < 0 else 0)
                    if sgn > 0:
                        cur_streak = cur_streak + 1 if cur_streak > 0 else 1
                    elif sgn < 0:
                        cur_streak = cur_streak - 1 if cur_streak < 0 else -1
                    else:
                        cur_streak = 0
                    if prev_sgn is not None and prev_sgn <= 0 and sgn > 0:
                        cur_turn_up = i
                    cur_laminar = cur_laminar and (sgn > 0)
                    prev_sgn = sgn

                exp_ready = st >= max(p + 1, 61)
                assert bool(dyn.ready[i, p_idx]) == exp_ready
                if not exp_ready:
                    assert math.isnan(float(dyn.act_imp[d_idx, i, p_idx]))
                    assert math.isnan(float(dyn.neg_feedback[d_idx, i, p_idx]))
                    assert int(dyn.last_turn_up_obs_idx[d_idx, i, p_idx]) == -1
                    assert bool(dyn.laminar_never_weak[d_idx, i, p_idx]) is False
                else:
                    assert int(dyn.vel_streak[d_idx, i, p_idx]) == cur_streak
                    assert int(dyn.last_turn_up_obs_idx[d_idx, i, p_idx]) == cur_turn_up
                    assert bool(dyn.laminar_never_weak[d_idx, i, p_idx]) == cur_laminar

                    # Manual formula check
                    a_t = float(seg.safe_atr60_int[i])
                    a14_t = float(seg.atr14_int[i])
                    ma_prev = sum(run_c[-p - 1 : -1]) / float(p)
                    ma_cur = sum(run_c[-p:]) / float(p)
                    i_act = float(s) * (c_int[i] - ma_prev) / (float(p) * a_t)
                    i_drop = float(s) * (run_c[-1 - p] - ma_prev) / (float(p) * a_t)
                    d_ma = float(s) * (ma_cur - ma_prev) / a_t
                    assert abs(d_ma - (i_act - i_drop)) <= GATE1_IDENTITY_TOL
                    assert abs(float(dyn.act_imp[d_idx, i, p_idx]) - i_act) <= FLOAT_ABS_TOL
                    assert abs(float(dyn.drop_imp[d_idx, i, p_idx]) - i_drop) <= FLOAT_ABS_TOL

                    # Adverse extreme check (Low for +1, High for -1)
                    x_adv = l_int[i] if s == 1 else h_int[i]
                    exp_adv = float(s) * (x_adv - ma_cur) / a_t
                    assert abs(float(dyn.dist_adv[d_idx, i, p_idx]) - exp_adv) <= FLOAT_ABS_TOL

                    # ER_{min(p,60)} & neg_feedback
                    net = abs(run_c[-1] - run_c[-1 - w_er])
                    plen = sum(abs(run_c[k] - run_c[k - 1]) for k in range(len(run_c) - w_er, len(run_c)))
                    er = 0.0 if plen == 0 else float(net) / float(plen)
                    exp_nf = (1.0 - er) * (a14_t / a_t) + max(0.0, -p * i_drop) * max(0.0, -float(s) * (c_int[i] - ma_prev) / a_t)
                    assert abs(float(dyn.neg_feedback[d_idx, i, p_idx]) - exp_nf) <= FLOAT_ABS_TOL


# ---------------------------------------------------------------------------
# 3. Synthetic Zero-Amplitude Finiteness & Mirror Symmetry Tests
# ---------------------------------------------------------------------------


def test_synthetic_zero_amplitude_all_ready_finite() -> None:
    n = 75
    flat = [500.0] * n
    seg = compute_segment_stream(
        segment_id="SYNTH.ZERO|01",
        symbol="SYNTH.Z",
        contract_id="SYNTH.Z01",
        d10_segment_seq=1,
        tick_size=0.5,
        bar_idx_in_segment=list(range(n)),
        open_ts=list(range(0, n * 1800, 1800)),
        close_ts=list(range(1800, (n + 1) * 1800, 1800)),
        available_at=list(range(1800, (n + 1) * 1800, 1800)),
        open_prices=flat,
        high_prices=flat,
        low_prices=flat,
        close_prices=flat,
        valid_ohlc=[True] * n,
        gap_break=[False] * n,
        decision_eligible=[True] * n,
    )
    dyn = compute_segment_ma11_dynamics(seg)
    npz = compute_segment_local_npz_payload(seg, dyn)

    # For p <= 60, bars 60..74 are ready; must have ZERO NaN and ZERO Inf (safe_atr60_int == tick_int)
    for p_idx, p in enumerate(MA_PERIODS_11):
        if p <= 60:
            assert np.all(dyn.ready[60:, p_idx])
            for arr in (dyn.act_imp, dyn.drop_imp, dyn.dist_c, dyn.dist_adv, dyn.neg_feedback):
                vals = arr[:, 60:, p_idx]
                assert np.all(np.isfinite(vals))
                assert np.all(vals == 0.0)
            assert np.all(dyn.vel_streak[:, 60:, p_idx] == 0)
            assert np.all(dyn.last_turn_up_obs_idx[:, 60:, p_idx] == -1)
            assert np.all(~dyn.laminar_never_weak[:, 60:, p_idx])
    for arr in npz.values():
        if np.issubdtype(arr.dtype, np.floating):
            assert np.all(np.isfinite(arr))


def test_synthetic_mirror_symmetry_and_short_high_adversity() -> None:
    # Asymmetric volatile downtrend so High != Low and neg_feedback nonlinear terms activate
    n = 90
    rng = np.random.default_rng(20261223)
    closes = [3000000]
    for _ in range(n - 1):
        closes.append(closes[-1] + int(rng.integers(-25000, 18000)))
    opens = [c + int(rng.integers(-6000, 6000)) for c in closes]
    highs = [max(o, c) + int(rng.integers(3000, 20000)) for o, c in zip(opens, closes)]
    lows = [min(o, c) - int(rng.integers(1000, 12000)) for o, c in zip(opens, closes)]

    seg = compute_segment_stream(
        segment_id="SYNTH.MIRROR|01",
        symbol="SYNTH.M",
        contract_id="SYNTH.M01",
        d10_segment_seq=1,
        tick_size=1.0,
        bar_idx_in_segment=list(range(n)),
        open_ts=list(range(0, n * 1800, 1800)),
        close_ts=list(range(1800, (n + 1) * 1800, 1800)),
        available_at=list(range(1800, (n + 1) * 1800, 1800)),
        open_int=opens,
        high_int=highs,
        low_int=lows,
        close_int=closes,
        valid_ohlc=[True] * n,
        gap_break=[False] * n,
        decision_eligible=[True] * n,
    )
    flipped = flip_segment_prices(seg)
    d_orig = compute_segment_ma11_dynamics(seg)
    d_flip = compute_segment_ma11_dynamics(flipped)

    assert np.array_equal(d_orig.ready, d_flip.ready)
    assert np.array_equal(d_orig.vel_streak[1], d_flip.vel_streak[0])
    assert np.array_equal(d_orig.last_turn_up_obs_idx[1], d_flip.last_turn_up_obs_idx[0])
    assert np.array_equal(d_orig.laminar_never_weak[1], d_flip.laminar_never_weak[0])
    for a0, a1 in (
        (d_orig.act_imp[1], d_flip.act_imp[0]),
        (d_orig.drop_imp[1], d_flip.drop_imp[0]),
        (d_orig.dist_c[1], d_flip.dist_c[0]),
        (d_orig.dist_adv[1], d_flip.dist_adv[0]),
        (d_orig.neg_feedback[1], d_flip.neg_feedback[0]),
        (d_orig.deduct_tw_k3[1], d_flip.deduct_tw_k3[0]),
    ):
        assert np.array_equal(np.isnan(a0), np.isnan(a1))
        m = ~np.isnan(a0)
        if np.any(m):
            assert float(np.max(np.abs(a0[m] - a1[m]))) <= GATE2_MIRROR_TOL


# ---------------------------------------------------------------------------
# 4. Persisted Stage 1 Artifacts & Audit Verification (Runs after --stage S1)
# ---------------------------------------------------------------------------


def test_persisted_stage1_artifacts_and_audit_gates() -> None:
    audit_file = CARD_ROOT / "evidence" / "s1_ma11_dynamics_audit.json"
    parquet_file = CARD_ROOT / "private_local" / "ext_v2_tables" / PARQUET_FILENAME
    npz_file = CARD_ROOT / "private_local" / "ext_v2_tables" / NPZ_FILENAME

    assert audit_file.is_file(), "Run '--stage S1' first to generate Stage 1 artifacts and audit."
    assert parquet_file.is_file()
    assert npz_file.is_file()

    audit = json.loads(audit_file.read_text(encoding="utf-8"))
    assert audit["overall_passed"] is True
    assert audit["upstream_sha256_dual_check"]["all_passed"] is True
    assert audit["runtime_input_firewall"]["passed"] is True
    assert audit["upstream_ext_v1_cross_check"]["passed"] is True

    # Gate 1: Active-drop slope identity <= 1e-13, 0 violations
    g1 = audit["gate1_slope_active_drop_identity"]
    assert g1["passed"] is True
    assert g1["violation_count"] == 0
    assert g1["overall_max_abs_error"] <= GATE1_IDENTITY_TOL

    # Gate 2: Bilateral mirror & short nonlinearity (>= 10 segments)
    g2 = audit["gate2_bilateral_mirror_and_short_nonlinearity"]
    assert g2["passed"] is True
    assert g2["segments_tested_count"] >= 10
    assert g2["continuous_max_abs_error"] <= GATE2_MIRROR_TOL
    assert g2["int_mismatch_count"] == 0
    assert g2["bool_mismatch_count"] == 0
    assert g2["null_mismatch_count"] == 0
    assert g2["downtrend_short_check"]["short_positive_vel_streak_slots"] > 0
    assert g2["downtrend_short_check"]["short_dist_adv_vs_high_max_err"] <= GATE2_MIRROR_TOL
    assert g2["downtrend_short_check"]["short_dist_adv_strictly_differs_from_low_bars"] > 0

    # Gate 3: Ready NaN==0, Inf==0
    g3 = audit["gate3_zero_amplitude_and_finiteness"]
    assert g3["passed"] is True
    assert g3["parquet_ready_nan_count"] == 0
    assert g3["parquet_ready_inf_count"] == 0
    assert g3["parquet_ready_null_count"] == 0
    assert g3["parquet_unready_nonnull_numeric_count"] == 0
    assert g3["npz_nan_count"] == 0
    assert g3["npz_inf_count"] == 0

    # Gate 4: 30 cutoffs causal tampering max_diff == 0.0
    g4 = audit["gate4_causal_prefix_tampering_zero_diff"]
    assert g4["passed"] is True
    assert g4["cutoffs_tested"] == GATE4_NUM_CUTOFFS
    assert g4["bilateral_prefix_max_abs_diff"] == 0.0
    assert g4["npz_prefix_max_abs_diff"] == 0.0
    assert g4["int_bool_null_mismatch_count"] == 0

    # Direct verification of persisted Parquet metadata and .npz prefix-slice exactness
    pf = pq.ParquetFile(parquet_file)
    assert pf.metadata.num_rows == EXPECTED_BILATERAL_ROWS
    assert len(pf.schema_arrow.names) == 117

    with np.load(npz_file, allow_pickle=False) as z:
        assert int(z["segment_offsets"][-1]) == EXPECTED_OBSERVED_BARS
        assert int(z["segment_ids"].shape[0]) == EXPECTED_SEGMENTS
        assert z["ready_mask"].shape == (EXPECTED_OBSERVED_BARS, 11)
        assert z["cum_act_imp_pos"].shape == (EXPECTED_OBSERVED_BARS, 11)
        assert z["cum_neg_feedback_bilat"].shape == (2, EXPECTED_OBSERVED_BARS, 11)

        # Spot-check O(1) prefix-sum window slice == direct sum inside a continuous block
        s0 = int(z["segment_offsets"][0])
        a, b = s0 + 70, s0 + 115
        assert int(z["obs_run_id"][a]) == int(z["obs_run_id"][b]) >= 0
        slice_sum_act = z["cum_act_imp_pos"][b] - z["cum_act_imp_pos"][a - 1]
        direct_sum_act = np.sum(z["act_imp_pos"][a : b + 1], axis=0)
        assert float(np.max(np.abs(slice_sum_act - direct_sum_act))) <= 1e-12

        slice_sum_nf = z["cum_neg_feedback_bilat"][:, b, :] - z["cum_neg_feedback_bilat"][:, a - 1, :]
        direct_sum_nf = np.sum(z["neg_feedback_bilat"][:, a : b + 1, :], axis=1)
        assert float(np.max(np.abs(slice_sum_nf - direct_sum_nf))) <= 1e-12
