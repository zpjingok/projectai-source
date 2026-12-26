"""Stage 2 tests for D13-FSM-EXT-V2-01 (V1.1): 55-pair cross clocks, adj10 conduction, and benchmarks."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import List, Optional

import numpy as np
import pyarrow.parquet as pq
import pytest

CARD_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding_v2 import (
    ALL_MA_PAIRS_55,
    AUTHORIZED_ADJACENT_PAIRS_10,
    EXPECTED_BILATERAL_ROWS,
    EXPECTED_DECISION_BARS,
    FLOAT_ABS_TOL,
)
from src.ma11_line_dynamics_v2 import PARQUET_FILENAME as S1_PARQUET_FILENAME, S1_IDENTITY_COL_SPECS
from src.pair55_and_adj10_v2 import (
    ADJ10_PARQUET_FILENAME,
    FORBID_55_PAIR_MATERIALIZATION,
    GATE2_MIRROR_TOL,
    GATE3_NUM_CUTOFFS,
    PAIR55_NPZ_FILENAME,
    PAIR55_NPZ_MAX_BYTES,
    adj10_table_col_specs,
    compute_pair_turn_conduction,
    compute_segment_pair55_clocks,
    run_benchmark_gate1a,
    run_benchmark_gate1b,
)
from src.segment_stream_loader import compute_segment_stream


# ---------------------------------------------------------------------------
# 1. Schema & Materialization Constraint Test
# ---------------------------------------------------------------------------


def test_adj10_schema_exact_51_columns_and_forbid_55_materialization() -> None:
    assert FORBID_55_PAIR_MATERIALIZATION is True
    specs = adj10_table_col_specs()
    assert len(specs) == 51
    names = [c for c, _ in specs]
    assert len(set(names)) == 51
    assert names[:11] == [c for c, _ in S1_IDENTITY_COL_SPECS]
    dtype_map = dict(specs)
    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
        assert dtype_map[f"pair_{a}_{b}_ordered_age_norm"] == "float64"
        assert dtype_map[f"pair_{a}_{b}_turn_state"] == "string"
        assert dtype_map[f"pair_{a}_{b}_turn_lag_ratio"] == "float64"
        assert dtype_map[f"pair_{a}_{b}_turn_wait_ratio"] == "float64"


# ---------------------------------------------------------------------------
# 2. Pure-Python Oracle Cross-Check for 55-Pair Cross Clocks & Resets
# ---------------------------------------------------------------------------


def test_pair55_clocks_oracle_with_gap_break_and_invalid_reset() -> None:
    n = 160
    closes: List[int] = []
    gb = [False] * n
    valid = [True] * n
    gb[75] = True
    valid[145] = False

    price = 1500000
    for i in range(n):
        if i < 20:
            price += 5000
        elif i < 45:
            price -= 7000
        elif i < 75:
            price += 8000
        elif i < 110:
            price -= 4000
        else:
            price += 6000
        closes.append(price)

    seg = compute_segment_stream(
        segment_id="SYNTH.P55|01",
        symbol="SYNTH.P",
        contract_id="SYNTH.P01",
        d10_segment_seq=1,
        tick_size=1.0,
        bar_idx_in_segment=list(range(n)),
        open_ts=list(range(0, n * 1800, 1800)),
        close_ts=list(range(1800, (n + 1) * 1800, 1800)),
        available_at=list(range(1800, (n + 1) * 1800, 1800)),
        open_int=closes,
        high_int=[c + 5000 for c in closes],
        low_int=[c - 5000 for c in closes],
        close_int=closes,
        valid_ohlc=valid,
        gap_break=gb,
        decision_eligible=[True] * n,
    )
    clks = compute_segment_pair55_clocks(seg)

    # Pure-Python bar-by-bar oracle for selected pairs including adjacent & non-adjacent
    for p_a, p_b in ((3, 5), (5, 20), (10, 35), (20, 60)):
        pair_idx = ALL_MA_PAIRS_55.index((p_a, p_b))
        for d_idx, s in enumerate((1, -1)):
            run_c: List[int] = []
            prev_sgn: Optional[int] = None
            ord_streak = 0
            last_align = -1
            last_break = -1
            for i in range(n):
                if gb[i] or not valid[i]:
                    run_c.clear()
                    prev_sgn = None
                    ord_streak = 0
                    last_align = -1
                    last_break = -1
                    if not valid[i]:
                        assert bool(clks.pair55_ready[i, pair_idx]) is False
                        assert list(clks.pair55_clocks[i, d_idx, pair_idx]) == [-1, -1, -1]
                        continue
                run_c.append(closes[i])
                st = len(run_c)
                if st >= p_b:
                    sa = sum(run_c[-p_a:])
                    sb = sum(run_c[-p_b:])
                    diff = s * (p_b * sa - p_a * sb)
                    sgn = 1 if diff > 0 else (-1 if diff < 0 else 0)
                    ord_streak = (ord_streak + 1) if sgn > 0 else 0
                    if prev_sgn is not None:
                        if prev_sgn <= 0 and sgn > 0:
                            last_align = i
                        if prev_sgn >= 0 and sgn < 0:
                            last_break = i
                    prev_sgn = sgn

                exp_ready = st >= max(p_b + 1, 61)
                assert bool(clks.pair55_ready[i, pair_idx]) == exp_ready
                if not exp_ready:
                    assert list(clks.pair55_clocks[i, d_idx, pair_idx]) == [-1, -1, -1]
                else:
                    assert int(clks.pair55_clocks[i, d_idx, pair_idx, 0]) == ord_streak
                    assert int(clks.pair55_clocks[i, d_idx, pair_idx, 1]) == last_align
                    assert int(clks.pair55_clocks[i, d_idx, pair_idx, 2]) == last_break


# ---------------------------------------------------------------------------
# 3. Exhaustive Rule 1..6 Unit Tests for compute_pair_turn_conduction
# ---------------------------------------------------------------------------


def test_turn_conduction_all_rules_and_edge_guards() -> None:
    # Pair (5, 10) -> tau_mech = 2.5, 2*p_b = 20
    # Cases:
    # 0: UNREADY
    # 1: Sentinel guard when cur < 2*p_b (cur=15, lbrk=-1 => t_ep=-1) and tau_a=-1, tau_b=-1 -> NONE_IN_EPISODE!
    # 2: LAMINAR_BACKBONE_HOLD (laminar_b=True, laminar_a=True)
    # 3: LAMINAR_BACKBONE_HOLD (laminar_b=True, tau_a >= t_ep)
    # 4: NONE_IN_EPISODE (tau_a < t_ep and tau_b < t_ep)
    # 5: RIGHT_CENSORED_B (tau_a >= t_ep, tau_b < t_ep)
    # 6: RIGHT_CENSORED_B (tau_a >= t_ep, tau_b >= t_ep, vel_streak_b <= 0)
    # 7: ORDERED_AB standard (tau_a < tau_b, both >= t_ep, vs_b > 0)
    # 8: SIMULTANEOUS_AB (tau_a == tau_b >= t_ep, vs_b > 0)
    # 9: REVERSED_BA standard (tau_b < tau_a, both >= t_ep, vs_b > 0)
    # 10: Approved A1 same-episode lookback: cur=125, t_ep=105, lbrk=-1, tau_a=103, tau_b=106, vs_b=20 -> ORDERED_AB (1.20)
    # 11: Approved A1 blocked by break cross: cur=125, t_ep=105, lbrk=104, tau_a=103 (<lbrk), tau_b=106, vs_b=20 -> REVERSED_BA (None)
    # 12: Approved A2 laminar_a with only tau_b >= t_ep -> ORDERED_AB (None, wait=0.0)
    # 13: Rule 6 non-laminar_a with only tau_b >= t_ep -> REVERSED_BA (None, wait=0.0)
    states, lag, wait = compute_pair_turn_conduction(
        5,
        10,
        1,
        pair_ready=np.array([False] + [True] * 13, dtype=bool),
        cur_local_obs_idx=np.array([50, 15, 100, 100, 100, 100, 100, 100, 100, 100, 125, 125, 100, 100], dtype=np.int32),
        last_break_cross_obs_idx=np.array([-1, -1, -1, -1, 90, 80, 80, 80, 80, 80, -1, 104, 80, 80], dtype=np.int32),
        tau_a=np.array([-1, -1, -1, 95, 70, 90, 90, 90, 92, 96, 103, 103, -1, 70], dtype=np.int32),
        tau_b=np.array([-1, -1, -1, -1, 75, 70, 95, 95, 92, 91, 106, 106, 95, 95], dtype=np.int32),
        laminar_a=np.array([False, False, True, False, False, False, False, False, False, False, False, False, True, False], dtype=bool),
        laminar_b=np.array([False, False, True, True, False, False, False, False, False, False, False, False, False, False], dtype=bool),
        vel_streak_b=np.array([0, -5, 100, 100, -3, -2, 0, 5, 8, 9, 20, 20, 5, 5], dtype=np.int32),
    )

    exp_states = [
        "UNREADY",
        "NONE_IN_EPISODE",
        "LAMINAR_BACKBONE_HOLD",
        "LAMINAR_BACKBONE_HOLD",
        "NONE_IN_EPISODE",
        "RIGHT_CENSORED_B",
        "RIGHT_CENSORED_B",
        "ORDERED_AB",
        "SIMULTANEOUS_AB",
        "REVERSED_BA",
        "ORDERED_AB",
        "REVERSED_BA",
        "ORDERED_AB",
        "REVERSED_BA",
    ]
    assert list(states) == exp_states

    # Check lag_ratio
    assert math.isnan(lag[0]) and math.isnan(wait[0])
    assert math.isnan(lag[1]) and wait[1] == 0.0
    assert lag[2] == 0.0 and wait[2] == 0.0
    assert lag[3] == 0.0 and wait[3] == 0.0
    assert math.isnan(lag[4]) and wait[4] == 0.0
    assert math.isnan(lag[5]) and wait[5] == pytest.approx(10.0 / 2.5, abs=FLOAT_ABS_TOL)
    assert math.isnan(lag[6]) and wait[6] == pytest.approx(10.0 / 2.5, abs=FLOAT_ABS_TOL)
    assert lag[7] == pytest.approx(5.0 / 2.5, abs=FLOAT_ABS_TOL) and wait[7] == 0.0
    assert lag[8] == 0.0 and wait[8] == 0.0
    assert lag[9] == pytest.approx(-5.0 / 2.5, abs=FLOAT_ABS_TOL) and wait[9] == 0.0
    assert lag[10] == pytest.approx(3.0 / 2.5, abs=FLOAT_ABS_TOL) and wait[10] == 0.0
    assert math.isnan(lag[11]) and wait[11] == 0.0
    assert math.isnan(lag[12]) and wait[12] == 0.0
    assert math.isnan(lag[13]) and wait[13] == 0.0

    # Non-adjacent pair validation & illegal pair rejection
    st_na, lag_na, wait_na = compute_pair_turn_conduction(
        5,
        20,
        -1,
        pair_ready=np.array([True]),
        cur_local_obs_idx=np.array([120], dtype=np.int32),
        last_break_cross_obs_idx=np.array([-1], dtype=np.int32),
        tau_a=np.array([103], dtype=np.int32),
        tau_b=np.array([111], dtype=np.int32),
        laminar_a=np.array([False]),
        laminar_b=np.array([False]),
        vel_streak_b=np.array([10], dtype=np.int32),
    )
    assert st_na[0] == "ORDERED_AB" and lag_na[0] == pytest.approx(8.0 / 7.5, abs=FLOAT_ABS_TOL) and wait_na[0] == 0.0

    with pytest.raises(ValueError):
        compute_pair_turn_conduction(
            20, 10, 1,
            pair_ready=np.array([True]), cur_local_obs_idx=np.array([100]),
            last_break_cross_obs_idx=np.array([-1]), tau_a=np.array([90]), tau_b=np.array([95]),
            laminar_a=np.array([False]), laminar_b=np.array([False]), vel_streak_b=np.array([5]),
        )


# ---------------------------------------------------------------------------
# 4. Gate 1a & Gate 1b Synthetic Mechanical Benchmarks
# ---------------------------------------------------------------------------


def test_benchmark_gate1a_flat_step_gap() -> None:
    rep = run_benchmark_gate1a()
    assert rep["passed"] is True
    for k in ("5_10", "10_20", "20_35"):
        assert rep["per_pair"][k]["long_state"] == "SIMULTANEOUS_AB"
        assert rep["per_pair"][k]["long_lag_ratio"] == 0.0
        assert rep["per_pair"][k]["mirror_short_state"] == "SIMULTANEOUS_AB"
        assert rep["per_pair"][k]["mirror_short_lag_ratio"] == 0.0


def test_benchmark_gate1b_symmetric_v_bottom() -> None:
    rep = run_benchmark_gate1b()
    assert rep["passed"] is True
    for k, exp_v in (("5_10", 1.20), ("10_20", 1.00), ("20_35", 7.0 / 7.5)):
        item = rep["per_pair"][k]
        assert item["long_state"] == "ORDERED_AB"
        assert 0.80 <= item["long_lag_ratio"] <= 1.25
        assert abs(item["long_lag_ratio"] - exp_v) <= FLOAT_ABS_TOL
        assert item["mirror_short_state"] == "ORDERED_AB"
        assert abs(item["mirror_short_lag_ratio"] - exp_v) <= FLOAT_ABS_TOL


# ---------------------------------------------------------------------------
# 5. Persisted Stage 2 Artifacts, Audit Gates & On-the-Fly Non-Adjacent Check
# ---------------------------------------------------------------------------


def test_persisted_stage2_artifacts_and_audit() -> None:
    audit_file = CARD_ROOT / "evidence" / "s2_pair55_audit.json"
    npz_file = CARD_ROOT / "private_local" / "ext_v2_tables" / PAIR55_NPZ_FILENAME
    pq_file = CARD_ROOT / "private_local" / "ext_v2_tables" / ADJ10_PARQUET_FILENAME
    s1_pq_file = CARD_ROOT / "private_local" / "ext_v2_tables" / S1_PARQUET_FILENAME

    assert audit_file.is_file(), "Run '--stage S2' first to generate Stage 2 artifacts and audit."
    assert npz_file.is_file()
    assert pq_file.is_file()
    assert npz_file.stat().st_size <= PAIR55_NPZ_MAX_BYTES

    audit = json.loads(audit_file.read_text(encoding="utf-8"))
    assert audit["overall_passed"] is True
    assert audit["upstream_sha256_dual_check"]["all_passed"] is True
    assert audit["runtime_input_firewall"]["passed"] is True
    assert audit["gate1a_flat_step_gap_benchmark"]["passed"] is True
    assert audit["gate1b_symmetric_v_bottom_benchmark"]["passed"] is True

    g2 = audit["gate2_pair55_completeness_size_and_mirror"]
    assert g2["passed"] is True
    assert g2["segments_tested_count"] >= 10
    assert g2["pair55_clock_tensor_diff_count"] == 0
    assert g2["pair55_ready_diff_count"] == 0
    assert g2["conduction_state_diff_count"] == 0
    assert g2["conduction_null_diff_count"] == 0
    assert g2["conduction_continuous_max_abs_error"] <= GATE2_MIRROR_TOL
    assert g2["npz_within_25mb_budget"] is True
    assert g2["parquet_column_count"] == 51
    assert g2["s1_identity_exact_row_match"] is True

    g3 = audit["gate3_causal_prefix_tampering_zero_leakage"]
    assert g3["passed"] is True
    assert g3["cutoffs_tested"] == GATE3_NUM_CUTOFFS
    assert g3["pair55_clock_prefix_diff_count"] == 0
    assert g3["pair55_ready_prefix_diff_count"] == 0
    assert g3["adj10_state_null_prefix_diff_count"] == 0
    assert g3["adj10_continuous_prefix_max_abs_diff"] == 0.0

    # Verify persisted Parquet schema & exact row alignment with Stage 1 Parquet
    pf = pq.ParquetFile(pq_file)
    assert pf.metadata.num_rows == EXPECTED_BILATERAL_ROWS
    assert len(pf.schema_arrow.names) == 51

    # Verify persisted pair55_clocks_v2.npz exact shapes and direct non-adjacent conduction call
    with np.load(npz_file, allow_pickle=False) as z:
        clocks = z["pair55_clocks"]
        ready = z["pair55_ready"]
        cur_obs = z["decision_local_obs_idx"]
        assert clocks.shape == (EXPECTED_DECISION_BARS, 2, 55, 3)
        assert clocks.dtype == np.int32
        assert ready.shape == (EXPECTED_DECISION_BARS, 55)
        assert ready.dtype == np.bool_

        # On-the-fly check for non-adjacent pair (5, 20) from persisted S1 Parquet + S2 .npz
        p_a, p_b = 5, 20
        pair_idx = ALL_MA_PAIRS_55.index((p_a, p_b))
        s1_cols = [
            f"ma{p_a}_last_turn_up_obs_idx",
            f"ma{p_b}_last_turn_up_obs_idx",
            f"ma{p_a}_laminar_never_weak",
            f"ma{p_b}_laminar_never_weak",
            f"ma{p_b}_vel_streak",
            f"ma{p_b}_ready",
        ]
        s1_tbl = pq.read_table(s1_pq_file, columns=s1_cols)
        # Verify pair55_ready[:, pair_idx] == Stage 1 ma20_ready (even rows = +1)
        s1_rdy_b = s1_tbl[f"ma{p_b}_ready"].to_numpy(zero_copy_only=False)[0::2].astype(bool)
        assert np.array_equal(ready[:, pair_idx], s1_rdy_b)

        # Evaluate direction = -1 (odd rows) on non-adjacent pair (5, 20)
        vs_b_neg = s1_tbl[f"ma{p_b}_vel_streak"].fill_null(0).to_numpy(zero_copy_only=False)[1::2].astype(np.int32)
        st_5_20, lag_5_20, wait_5_20 = compute_pair_turn_conduction(
            p_a,
            p_b,
            -1,
            pair_ready=ready[:, pair_idx],
            cur_local_obs_idx=cur_obs,
            last_break_cross_obs_idx=clocks[:, 1, pair_idx, 2],
            tau_a=s1_tbl[f"ma{p_a}_last_turn_up_obs_idx"].to_numpy(zero_copy_only=False)[1::2],
            tau_b=s1_tbl[f"ma{p_b}_last_turn_up_obs_idx"].to_numpy(zero_copy_only=False)[1::2],
            laminar_a=s1_tbl[f"ma{p_a}_laminar_never_weak"].to_numpy(zero_copy_only=False)[1::2].astype(bool),
            laminar_b=s1_tbl[f"ma{p_b}_laminar_never_weak"].to_numpy(zero_copy_only=False)[1::2].astype(bool),
            vel_streak_b=vs_b_neg,
        )
        assert st_5_20.shape == (EXPECTED_DECISION_BARS,)
        assert not np.any(np.isinf(lag_5_20))
        assert not np.any(np.isinf(wait_5_20))
        assert np.any(st_5_20 == "ORDERED_AB")
        assert np.any(st_5_20 == "RIGHT_CENSORED_B")
