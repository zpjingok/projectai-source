"""Stage 3 tests for D13-FSM-EXT-V2-01 (V1.1): variable-K cascade engine, elastic phase warp, and 4 gates."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

CARD_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding_v2 import MA_PERIODS_11
from src.parametric_cascade_engine_v2 import (
    EVAL_TARGET_MEAN_MS,
    GATE2_MIN_COSINE_SIM,
    GATE3_STD_RATIO_BOUNDS,
    GATE4_FLOAT32_MIRROR_TOL,
    GATE4_FLOAT64_MIRROR_TOL,
    GATE4_NUM_CUTOFFS,
    REQUIRED_COHERENT_TUPLES_8,
    S3_MAX_PEAK_RSS_MB,
    WORKSPACE_MAX_BYTES_MB,
    CascadeFoundationWorkspace,
    enumerate_coherent_ma_tuples,
    eval_ma_cascade,
    extract_phase_warp_tensor,
    run_gate2_elastic_phase_alignment,
    run_gate4_synthetic_abort_and_ebb,
)
from src.segment_stream_loader import compute_segment_stream


# ---------------------------------------------------------------------------
# 1. Pure Geometric Enumeration of Coherent MA Tuples
# ---------------------------------------------------------------------------


def test_enumerate_coherent_ma_tuples_includes_all_required_8() -> None:
    tuples = enumerate_coherent_ma_tuples()
    assert len(tuples) == 192
    t_set = set(tuples)
    for req in REQUIRED_COHERENT_TUPLES_8:
        assert req in t_set, f"Missing required coherent tuple: {req}"
    for t in tuples:
        assert 2 <= len(t) <= 6
        assert max(t) <= 168
        for a, b in zip(t[:-1], t[1:]):
            ratio = b / a
            assert 1.20 - 1e-12 <= ratio <= 3.6 + 1e-12


# ---------------------------------------------------------------------------
# 2. Validation, Pulse-Top Tie-Breaking, O(1) Interval Means & ch2*p_j Scaling
# ---------------------------------------------------------------------------


def test_phase_warp_tie_breaking_interval_mean_and_channel_identities() -> None:
    # Monotone rally up to bar 120 so tau1 == g_t (pulse-top edge case) and check tie-break closest to g_t
    n = 130
    closes = [1000.0 + 1.5 * i for i in range(n)]
    seg = compute_segment_stream(
        segment_id="SYNTH.PW|01", symbol="SYNTH.P", contract_id="SYNTH.P01",
        d10_segment_seq=1, tick_size=0.1,
        bar_idx_in_segment=list(range(n)), open_ts=list(range(0, n * 1800, 1800)),
        close_ts=list(range(1800, (n + 1) * 1800, 1800)), available_at=list(range(1800, (n + 1) * 1800, 1800)),
        open_prices=[c - 0.5 for c in closes], high_prices=[c + 1.0 for c in closes],
        low_prices=[c - 1.0 for c in closes], close_prices=closes,
        valid_ohlc=[True] * n, gap_break=[False] * n, decision_eligible=[True] * n,
    )
    ws = CascadeFoundationWorkspace.from_segments([seg])
    periods = (5, 10, 20, 35)
    pw = extract_phase_warp_tensor(ws, periods, 1)
    tens = pw["tensor"]
    anc = pw["anchors_local_obs"]
    ar = pw["anchor_ready"]

    assert tens.shape == (n, 7, 4, 6)
    assert tens.dtype == np.float32
    assert not np.any(np.isnan(tens))
    assert not np.any(np.isinf(tens))

    # On monotone linear rally, gap and coil_width are constant after warmup -> tie-breaking picks closest to g_t!
    t_bar = 115
    assert bool(ar[t_bar]) is True
    assert list(anc[t_bar]) == [t_bar, t_bar, t_bar, t_bar]
    # Slot 6 ch4 (log A_slot - log A_t) and ch5 (span/p_camp) MUST be 0.0
    assert np.all(tens[t_bar, 6, :, 4] == 0.0)
    assert np.all(tens[t_bar, 6, :, 5] == 0.0)

    # Verify ch2 == p_j * s * slope_pos (must multiply by p_j!)
    for j, p in enumerate(periods):
        idx_p = MA_PERIODS_11.index(p)
        exp_ch2 = float(p) * float(ws.slope_pos[t_bar, idx_p])
        assert abs(float(tens[t_bar, 6, j, 2]) - exp_ch2) <= 1e-5

    # Verify K=11 on bars 61..129 (61 <= streak < 601): anchor_ready True, first 7 lines True, MA120..600 False!
    pw11 = extract_phase_warp_tensor(ws, MA_PERIODS_11, 1)
    assert not np.any(np.isnan(pw11["tensor"]))
    assert bool(pw11["anchor_ready"][80]) is True
    assert list(pw11["line_ready_mask"][80]) == ([True] * 7 + [False] * 4)
    # Unready slow lines MA300/600 must be exact 0.0 in tensor
    assert np.all(pw11["tensor"][80, :, 9:, :] == 0.0)

    # Validation checks
    with pytest.raises(ValueError):
        eval_ma_cascade(ws, (5,), 1)
    with pytest.raises(ValueError):
        eval_ma_cascade(ws, (20, 10), 1)
    with pytest.raises(ValueError):
        eval_ma_cascade(ws, (5, 10), 0)

    # Exact bit-for-bit equivalence between _pair_turn_conduction_fast_codes and Stage 2 compute_pair_turn_conduction
    from src.pair55_and_adj10_v2 import TURN_CONDUCTION_STATES_7, compute_pair_turn_conduction
    from src.parametric_cascade_engine_v2 import _pair_turn_conduction_fast_codes

    rng = np.random.default_rng(42)
    m_n = 500
    pr = rng.random(m_n) > 0.1
    cur = rng.integers(50, 400, size=m_n, dtype=np.int32)
    lbrk = np.where(rng.random(m_n) > 0.3, cur - rng.integers(1, 50, size=m_n), -1).astype(np.int32)
    ta = np.where(rng.random(m_n) > 0.2, cur - rng.integers(0, 45, size=m_n), -1).astype(np.int32)
    tb = np.where(rng.random(m_n) > 0.2, cur - rng.integers(0, 45, size=m_n), -1).astype(np.int32)
    la = rng.random(m_n) > 0.85
    lb = rng.random(m_n) > 0.85
    vsb = rng.integers(-10, 15, size=m_n, dtype=np.int32)

    st_ref, lag_ref, _ = compute_pair_turn_conduction(
        5, 20, 1,
        pair_ready=pr, cur_local_obs_idx=cur, last_break_cross_obs_idx=lbrk,
        tau_a=ta, tau_b=tb, laminar_a=la, laminar_b=lb, vel_streak_b=vsb,
    )
    code_fast, lag_fast = _pair_turn_conduction_fast_codes(
        np.int32(5), np.int32(20),
        pair_ready=pr, cur_local_obs_idx=cur, last_break_cross_obs_idx=lbrk,
        tau_a=ta, tau_b=tb, laminar_a=la, laminar_b=lb, vel_streak_b=vsb,
    )
    st_from_code = [TURN_CONDUCTION_STATES_7[int(c)] for c in code_fast]
    assert st_from_code == list(st_ref)
    assert np.array_equal(np.isnan(lag_fast), np.isnan(lag_ref))
    vm = ~np.isnan(lag_ref)
    assert float(np.max(np.abs(lag_fast[vm] - lag_ref[vm]))) == 0.0


# ---------------------------------------------------------------------------
# 3. Gate 2 & Gate 4 Synthetic Benchmarks
# ---------------------------------------------------------------------------


def test_gate2_elastic_phase_alignment_fast_vs_slow_washout() -> None:
    rep = run_gate2_elastic_phase_alignment()
    assert rep["passed"] is True
    assert rep["phase_warp_cosine_fast_vs_slow"] >= GATE2_MIN_COSINE_SIM
    assert rep["phase_warp_cosine_fast_vs_slow"] > rep["uniform_window_baseline_cosine"] + 0.05
    assert rep["self_similar_scale_cosine"] >= 0.999
    assert rep["peak_aligned_to_slot1"] is True
    assert rep["coil_trough_aligned_to_slot4"] is True


def test_gate4_synthetic_coil_abort_and_ebb_progression() -> None:
    rep = run_gate4_synthetic_abort_and_ebb()
    assert rep["passed"] is True
    assert rep["max_coil_dwell_streak"] >= 5
    assert rep["coil_abort_break_hits"] >= 1
    assert rep["ebb_ordered_0_1_2_3_progression"] is True


# ---------------------------------------------------------------------------
# 4. Persisted Stage 3 Audit Verification (Runs after --stage S3)
# ---------------------------------------------------------------------------


def test_persisted_stage3_audit_all_gates() -> None:
    audit_file = CARD_ROOT / "evidence" / "s3_parametric_engine_audit.json"
    assert audit_file.is_file(), "Run '--stage S3' first to generate Stage 3 audit evidence."

    audit = json.loads(audit_file.read_text(encoding="utf-8"))
    assert audit["overall_passed"] is True
    assert audit["upstream_sha256_dual_check"]["all_passed"] is True
    assert audit["runtime_input_firewall"]["passed"] is True

    # Enumeration
    en = audit["coherent_tuple_enumeration"]
    assert en["passed"] is True
    assert en["required_8_all_present"] is True

    # Gate 1: K in {2,3,4,5,6,11} zero NaN/Inf, K=11 61..600 mask, memory & latency
    g1 = audit["gate1_variable_k_zero_nan_latency_memory"]
    assert g1["passed"] is True
    assert g1["loaded_npz_key_count"] == 22
    assert g1["workspace_arrays_mb"] <= WORKSPACE_MAX_BYTES_MB
    assert g1["workspace_rss_delta_mb"] <= WORKSPACE_MAX_BYTES_MB
    assert g1["mean_eval_cascade_ms"] <= EVAL_TARGET_MEAN_MS
    assert g1["total_nan_count"] == 0
    assert g1["total_inf_count"] == 0
    assert g1["k11_61_to_600_mask_verified"] is True
    assert len(g1["per_k_census"]) == 6

    # Gate 2: Elastic phase alignment
    g2 = audit["gate2_elastic_phase_alignment"]
    assert g2["passed"] is True
    assert g2["phase_warp_cosine_fast_vs_slow"] >= GATE2_MIN_COSINE_SIM

    # Gate 3: Slot 1 vs Slot 6 variance balance [0.50, 2.00]
    g3 = audit["gate3_slot1_vs_slot6_variance_balance"]
    assert g3["passed"] is True
    for item in g3["per_k_direction"].values():
        assert GATE3_STD_RATIO_BOUNDS[0] <= item["mean_std_ratio_slot1_over_slot6"] <= GATE3_STD_RATIO_BOUNDS[1]

    # Gate 4: Synthetic abort/ebb + >=10 real segment mirror + 30-cutoff tampering
    g4 = audit["gate4_abort_ebb_mirror_and_tampering"]
    assert g4["passed"] is True
    assert g4["synthetic_abort_and_ebb"]["passed"] is True
    mir = g4["bilateral_mirror_check"]
    assert mir["passed"] is True
    assert mir["segments_tested_count"] >= 10
    assert mir["float64_feature_max_abs_error"] <= GATE4_FLOAT64_MIRROR_TOL
    assert mir["int_bool_null_diff_count"] == 0
    assert mir["anchor_diff_count"] == 0
    assert mir["float32_tensor_max_abs_error"] <= GATE4_FLOAT32_MIRROR_TOL
    tam = g4["causal_prefix_tampering_30"]
    assert tam["passed"] is True
    assert tam["cutoffs_tested"] == GATE4_NUM_CUTOFFS
    assert tam["eval_prefix_max_abs_diff"] == 0.0
    assert tam["tensor_prefix_max_abs_diff"] == 0.0
    assert tam["int_bool_null_diff_count"] == 0

    # Peak RSS budget <= 950 MB
    perf = audit["performance"]
    assert perf["peak_rss_mb"] <= S3_MAX_PEAK_RSS_MB
    assert perf["peak_rss_within_budget"] is True
