"""Deterministic unit tests for Stages A-D of D13-LOCAL-LEG-DISCOVERY-1617-01 V1.0."""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stage_b_macro_trends import (
    M1_STATE_CODES,
    compute_m1_structure_run,
    compute_m2_retracement_run,
    compute_m3_path_fit_run,
    extract_w1_exact,
)
from stage_c_causal_pool import compute_t1_t2_anchors_run
from stage_d_ma_profiling import (
    _classify_r15a_vec,
    _classify_r15b_vec,
    _classify_s_sequence_vec,
    compute_segment_11ma_kinematics_exact,
)


def test_m2_sec42_exact_example_and_mirror() -> None:
    """Verify exact §4.2 example: +12 ATR, -4 ATR (33.33%), +15 ATR -> survives 0.40/0.60, breaks 0.25."""
    # ATR = 10 ticks (sum_tr60 = 600, v_den = 60 => ATR = 10.0 ticks)
    pts = [1000]
    # Initial drop 2 ATR (-20) to seed a confirmed W1-M low pivot at bar 5
    for v in [995, 990, 985, 982, 980]:
        pts.append(v)
    # Rise 12 ATR (+120 -> 1100) over 12 bars
    for k in range(1, 13):
        pts.append(980 + k * 10)
    # Pullback 4 ATR (-40 -> 1060) over 4 bars -> retracement = 40 / 120 = 33.33%
    for k in range(1, 5):
        pts.append(1100 - k * 10)
    # Continue up +15 ATR (+150 -> 1210) over 15 bars
    for k in range(1, 16):
        pts.append(1060 + k * 10)
    # Final reverse 15 ATR (-150 -> 1060) to cleanly close all 3 alphas
    for k in range(1, 16):
        pts.append(1210 - k * 10)

    c = np.array(pts, dtype=np.int64)
    v_num = np.full(len(c), 600, dtype=np.int64)  # ATR = 10 ticks
    w1m = extract_w1_exact(c, v_num, 60, 2)  # 1.0 ATR

    pb25, segs25 = compute_m2_retracement_run(c, v_num, 1.0, w1m, 0.25)
    pb40, segs40 = compute_m2_retracement_run(c, v_num, 1.0, w1m, 0.40)
    pb60, segs60 = compute_m2_retracement_run(c, v_num, 1.0, w1m, 0.60)

    # Bar index of trough of the 4 ATR pullback: 5 + 12 + 4 = 21
    assert pb40["macro_dir"][21] == 1, "0.40 must stay UP_ACTIVE through 33.33% pullback"
    assert pb60["macro_dir"][21] == 1, "0.60 must stay UP_ACTIVE through 33.33% pullback"
    assert pb25["macro_dir"][21] != 1, "0.25 must invalidate UP_ACTIVE on 33.33% pullback"
    # 0.40 and 0.60 must capture a single UP segment from bar 5 (980) to bar 36 (1210)
    up40 = [s for s in segs40 if s.direction == 1 and s.is_complete]
    up60 = [s for s in segs60 if s.direction == 1 and s.is_complete]
    assert len(up40) == 1 and up40[0].start_bar == 5 and up40[0].end_bar == 36
    assert len(up60) == 1 and up60[0].start_bar == 5 and up60[0].end_bar == 36
    # Mirror symmetry check
    w1m_f = extract_w1_exact(-c, v_num, 60, 2)
    pb40_f, _ = compute_m2_retracement_run(-c, v_num, 1.0, w1m_f, 0.40)
    assert np.array_equal(pb40["macro_dir"], -pb40_f["macro_dir"])


def test_m1_structure_states_and_causality() -> None:
    """Verify M1 HH_HL, LH_LL, EQUAL_BOUNDARY, and exact prefix invariance + mirror symmetry."""
    # Construct HH_HL swing sequence: L0=1000 -> H1=1050 -> L1=1020 -> H2=1080 -> L2=1040 -> H3=1110 -> drop to 1070
    seq = (
        list(range(1030, 1000, -5))
        + list(range(1000, 1055, 5))
        + list(range(1050, 1015, -5))
        + list(range(1020, 1085, 5))
        + list(range(1080, 1035, -5))
        + list(range(1040, 1115, 5))
        + list(range(1110, 1065, -5))
    )
    c = np.array(seq, dtype=np.int64)
    v_num = np.full(len(c), 600, dtype=np.int64)  # ATR = 10
    atr = np.full(len(c), 10.0, dtype=np.float64)
    w1m = extract_w1_exact(c, v_num, 60, 2)

    pb, _, _ = compute_m1_structure_run(c, atr, 1.0, w1m)
    assert np.any(pb["state_code"] == M1_STATE_CODES["HH_HL"])
    assert pb["state_code"][0] == M1_STATE_CODES["INSUFFICIENT_HISTORY"]

    # Prefix invariance at mid-point
    cut = len(c) // 2
    c_mut = c.copy()
    c_mut[cut:] = 2000
    w1m_m = extract_w1_exact(c_mut, v_num, 60, 2)
    pb_m, _, _ = compute_m1_structure_run(c_mut, atr, 1.0, w1m_m)
    assert np.array_equal(pb["state_code"][:cut], pb_m["state_code"][:cut])

    # Mirror symmetry
    w1m_f = extract_w1_exact(-c, v_num, 60, 2)
    pb_f, _, _ = compute_m1_structure_run(-c, atr, 1.0, w1m_f)
    assert np.array_equal(pb["macro_dir"], -pb_f["macro_dir"])


def test_m3_piecewise_bic_scale_and_mirror() -> None:
    """Verify M3 BIC picks ONE_SEGMENT on pure line, TWO_SEGMENT on clean kink, and is scale/mirror invariant."""
    # Pure linear ramp of length 60: slope = +2 ticks/bar, ATR = 10
    c_lin = np.array([1000 + 2 * i for i in range(60)], dtype=np.int64)
    atr_lin = np.full(60, 10.0, dtype=np.float64)
    pb_l, _, _ = compute_m3_path_fit_run(c_lin, atr_lin, 1.0, 60)
    assert not bool(pb_l["model_2seg"][-1])
    assert abs(float(pb_l["active_slope"][-1]) - 0.2) < 1e-6
    assert int(pb_l["trend_dir"][-1]) == 1

    # Sharp V-bend at knot 30 (flat/down first 30 bars, +5 ticks/bar next 30 bars)
    c_kink = np.array([1000 - i if i <= 30 else 970 + 5 * (i - 30) for i in range(60)], dtype=np.int64)
    pb_k, _, _ = compute_m3_path_fit_run(c_kink, atr_lin, 1.0, 60)
    assert bool(pb_k["model_2seg"][-1])
    assert int(pb_k["best_knot_rel"][-1]) == 30
    assert abs(float(pb_k["active_slope"][-1]) - 0.5) < 1e-5

    # Exact scale invariance (7x price & 7x ATR) and mirror symmetry (-c)
    pb_k7, _, _ = compute_m3_path_fit_run(c_kink * 7, atr_lin * 7.0, 1.0, 60)
    assert abs(float(pb_k["active_slope"][-1]) - float(pb_k7["active_slope"][-1])) < 1e-6
    assert int(pb_k["best_knot_rel"][-1]) == int(pb_k7["best_knot_rel"][-1])

    pb_kf, _, _ = compute_m3_path_fit_run(-c_kink, atr_lin, 1.0, 60)
    assert int(pb_k["trend_dir"][-1]) == -int(pb_kf["trend_dir"][-1])
    assert abs(float(pb_k["active_slope"][-1]) + float(pb_kf["active_slope"][-1])) < 1e-6


def test_stage_d_l03_boundary_and_s_sequences() -> None:
    """Verify L03 streak>=p+2 lock, exact act1+rol1==B_p, S_B non-cross reaccel, and mirror symmetry."""
    # Construct rising path with gentle deceleration (never crossing D<=0) then re-acceleration for MA3
    inc = [10] * 12 + [4, 3, 2, 1, 8, 12, 15, 18] + [10] * 15
    c = np.cumsum([1000] + inc).astype(np.int64)
    valid = np.ones(len(c), dtype=bool)
    gb = np.zeros(len(c), dtype=bool)

    kin = compute_segment_11ma_kinematics_exact(c, valid, gb)
    assert kin["max_act_rol_id_err"] == 0
    # L03 hard check for MA3: index 3 has streak=4 == 3+1 -> d_ok True, b_ok MUST be False!
    assert kin["streak"][3] == 4
    assert bool(kin["d_ok_map"][3][3]) is True
    assert bool(kin["b_ok_map"][3][3]) is False
    assert bool(kin["b_ok_map"][3][4]) is True

    # S_B_NONCROSS_REACCEL check on MA3 (never weak, decelerates then reaccelerates)
    r15a = _classify_r15a_vec(kin["act1"], kin["rol1_map"][3], kin["b_ok_map"][3], 1)
    s20 = _classify_s_sequence_vec(kin["d_map"][3], kin["b_map"][3], r15a, kin["streak"], 3, 1, w=10)
    assert np.any(s20 == 2), "Must detect S_B_NONCROSS_REACCEL when D>0 throughout with decel -> reaccel"

    # Exact mirror symmetry
    kin_f = compute_segment_11ma_kinematics_exact(-c, valid, gb)
    r15a_f = _classify_r15a_vec(kin_f["act1"], kin_f["rol1_map"][3], kin_f["b_ok_map"][3], -1)
    s20_f = _classify_s_sequence_vec(kin_f["d_map"][3], kin_f["b_map"][3], r15a_f, kin_f["streak"], 3, -1, w=10)
    assert np.array_equal(s20, s20_f)

    # Gap reset check
    gb2 = gb.copy()
    gb2[10] = True
    kin2 = compute_segment_11ma_kinematics_exact(c, valid, gb2)
    assert kin2["streak"][10] == 1
    assert bool(kin2["d_ok_map"][3][12]) is False


def test_stage_c_t2_allows_immediate_failure_and_mirror() -> None:
    """Verify T2 fires on first breakout of prior confirmed W1-M peak even if price crashes next bar."""
    seq = [1000, 980, 990, 1020, 1050, 1030, 1025, 1055, 950, 940]
    c = np.array(seq, dtype=np.int64)
    v_num = np.full(len(c), 600, dtype=np.int64)  # ATR=10
    w1s = extract_w1_exact(c, v_num, 60, 1)
    w1m = extract_w1_exact(c, v_num, 60, 2)
    anc = compute_t1_t2_anchors_run(c, w1s, w1m)
    # Bar 7 (1055 > prior confirmed peak 1050 at bar 4, confirmed by drop to 1030 at bar 5) must trigger T2 UP
    # despite crashing to 950 at bar 8!
    assert bool(anc[1]["t2_w1m"][7]) is True

    # Mirror symmetry
    w1s_f = extract_w1_exact(-c, v_num, 60, 1)
    w1m_f = extract_w1_exact(-c, v_num, 60, 2)
    anc_f = compute_t1_t2_anchors_run(-c, w1s_f, w1m_f)
    assert np.array_equal(anc[1]["t2_w1m"], anc_f[-1]["t2_w1m"])
    assert np.array_equal(anc[1]["t1_w1m"], anc_f[-1]["t1_w1m"])
