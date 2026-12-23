"""Stage 2: 55-pair compact cross-clock tensor and 10-adjacent-pair bilateral turn conduction table.

Work order: D13-FSM-EXT-V2-01 (V1.1), Stage 2 ONLY.
Outputs inside work/evo_d13_fsm_ext_v2/private_local/ext_v2_tables/:
- pair55_clocks_v2.npz (compressed int32 [91024, 2, 55, 3] clocks + bool [91024, 55] ready, <= 25 MB)
- adj10_pair_dynamics_v2.parquet (182,048 rows x 51 columns; forbid_55_pair_materialization: true)
"""

from __future__ import annotations

import gc
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from .binding_v2 import (
    ALL_MA_PAIRS_55,
    AUTHORIZED_ADJACENT_PAIRS_10,
    CARD_ROOT,
    EXPECTED_BILATERAL_ROWS,
    EXPECTED_DECISION_BARS,
    FLOAT_ABS_TOL,
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    REPO_ROOT,
    UPSTREAM_PATHS,
    RuntimeInputFirewall,
)
from .ma11_line_dynamics_v2 import (
    DIRECTIONS_2,
    PARQUET_FILENAME as S1_PARQUET_FILENAME,
    S1_IDENTITY_COL_SPECS,
    SegmentMA11Dynamics,
    compute_segment_ma11_dynamics,
    flip_segment_prices,
)
from .segment_stream_loader import (
    SegmentStreamData,
    compute_segment_stream,
    iter_aligned_segments,
)

# ---------------------------------------------------------------------------
# Stage 2 Frozen Constants & Schema Specs
# ---------------------------------------------------------------------------

FORBID_55_PAIR_MATERIALIZATION: bool = True
PAIR55_NPZ_FILENAME: str = "pair55_clocks_v2.npz"
ADJ10_PARQUET_FILENAME: str = "adj10_pair_dynamics_v2.parquet"
PAIR55_NPZ_MAX_BYTES: int = 25 * 1024 * 1024  # 25 MiB

CLOCK_CHANNELS_3: Tuple[str, str, str] = (
    "ordered_streak",
    "last_align_cross_obs_idx",
    "last_break_cross_obs_idx",
)

TURN_CONDUCTION_STATES_7: Tuple[str, ...] = (
    "UNREADY",
    "LAMINAR_BACKBONE_HOLD",
    "NONE_IN_EPISODE",
    "RIGHT_CENSORED_B",
    "ORDERED_AB",
    "SIMULTANEOUS_AB",
    "REVERSED_BA",
)

_PERIOD_TO_IDX: Dict[int, int] = {p: i for i, p in enumerate(MA_PERIODS_11)}
_PAIR55_TO_IDX: Dict[Tuple[int, int], int] = {pair: i for i, pair in enumerate(ALL_MA_PAIRS_55)}
_ADJ10_INDICES_IN_55: Tuple[int, ...] = tuple(_PAIR55_TO_IDX[pair] for pair in AUTHORIZED_ADJACENT_PAIRS_10)

GATE2_MIN_SEGMENTS: int = 10
GATE2_MIRROR_TOL: float = 1e-12
GATE3_NUM_CUTOFFS: int = 30

# 15 non-adjacent pairs sampled for Gate 2 mirror check (explicitly includes (5,20),(10,35),(20,60),(35,60))
GATE2_NON_ADJ_SAMPLE_15: Tuple[Tuple[int, int], ...] = (
    (3, 10),
    (3, 20),
    (5, 20),
    (5, 35),
    (10, 35),
    (10, 50),
    (10, 60),
    (20, 50),
    (20, 60),
    (20, 120),
    (35, 60),
    (35, 168),
    (50, 120),
    (60, 168),
    (120, 300),
)


def adj10_table_col_specs() -> List[Tuple[str, str]]:
    """Return exact 51-column schema for adj10_pair_dynamics_v2.parquet (11 identity + 10*4 pair cols)."""
    cols: List[Tuple[str, str]] = list(S1_IDENTITY_COL_SPECS)
    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
        cols.extend(
            [
                (f"pair_{a}_{b}_ordered_age_norm", "float64"),
                (f"pair_{a}_{b}_turn_state", "string"),
                (f"pair_{a}_{b}_turn_lag_ratio", "float64"),
                (f"pair_{a}_{b}_turn_wait_ratio", "float64"),
            ]
        )
    assert len(cols) == 51
    return cols


def _pa_dtype(tag: str) -> pa.DataType:
    mapping = {
        "string": pa.string(),
        "int64": pa.int64(),
        "int32": pa.int32(),
        "int8": pa.int8(),
        "float64": pa.float64(),
        "bool": pa.bool_(),
    }
    return mapping[tag]


# ---------------------------------------------------------------------------
# Per-Segment Exact 55-Pair Clock Tensor Engine
# ---------------------------------------------------------------------------


@dataclass
class SegmentPair55Clocks:
    """Bilateral 55-pair causal cross clocks over all observed bars of one segment."""

    n_observed: int
    # Shape: (n_observed, 55) — True iff streak_valid >= max(p_b + 1, 61)
    pair55_ready: np.ndarray  # bool
    # Shape: (n_observed, 2, 55, 3) int32:
    #   ch0 = ordered_streak (0 when ready & not ordered; -1 when unready)
    #   ch1 = last_align_cross_obs_idx (<=0 -> >0 segment-local obs_idx; -1 if none/unready)
    #   ch2 = last_break_cross_obs_idx (>=0 -> <0 segment-local obs_idx; -1 if none/unready)
    pair55_clocks: np.ndarray  # int32


def compute_segment_pair55_clocks(seg: SegmentStreamData) -> SegmentPair55Clocks:
    """Compute exact integer-domain causal cross clocks for all 55 MA pairs over one segment.

    Strictly resets at every valid_runs start (segment boundary, gap_break, valid_ohlc=False).
    Uses segment-local observed index 0 .. seg.n_observed - 1.
    """
    n = seg.n_observed
    n_pairs = len(ALL_MA_PAIRS_55)
    ready = np.zeros((n, n_pairs), dtype=bool)
    clocks = np.full((n, 2, n_pairs, 3), -1, dtype=np.int32)
    ci = seg.close_int

    for run_s, run_e in seg.valid_runs:
        length = run_e - run_s
        if length < 61:
            # Minimum pair readiness is max(p_b + 1, 61) >= 61
            continue

        c_run = ci[run_s:run_e]
        pref_c = np.empty(length + 1, dtype=np.int64)
        pref_c[0] = 0
        np.cumsum(c_run, out=pref_c[1:])

        for pair_idx, (p_a, p_b) in enumerate(ALL_MA_PAIRS_55):
            # Pair readiness: streak_valid >= max(p_b + 1, 61) => local index j >= max(p_b, 60)
            ready_j_start = max(p_b, 60)
            if length <= ready_j_start:
                continue

            # Both MA_a and MA_b exist starting at local index j = p_b - 1 (streak_valid = p_b)
            # ma_sum_a[k] = sum of last p_a closes ending at local index j = (p_b - 1) + k
            # ma_sum_b[k] = sum of last p_b closes ending at local index j = (p_b - 1) + k
            sa = pref_c[p_b : length + 1] - pref_c[p_b - p_a : length + 1 - p_a]
            sb = pref_c[p_b : length + 1] - pref_c[0 : length + 1 - p_b]

            # Exact integer difference for direction +1: p_b * sum_a - p_a * sum_b (max ~2.7e14 << int64 max)
            diff_pos = p_b * sa - p_a * sb
            m = int(diff_pos.shape[0])
            idx_range = np.arange(m, dtype=np.int32)
            obs_indices = np.arange(run_s + p_b - 1, run_e, dtype=np.int32)

            off = ready_j_start - (p_b - 1)
            g_s = run_s + ready_j_start
            ready[g_s:run_e, pair_idx] = True

            for d_idx, s in enumerate(DIRECTIONS_2):
                gsgn = np.sign(diff_pos if s == 1 else (-diff_pos)).astype(np.int8)

                # ch0: ordered_streak (consecutive bars with s*(MA_a - MA_b) > 0; 0 if <= 0)
                pos_mask = gsgn > 0
                last_non_pos = np.maximum.accumulate(np.where(pos_mask, -1, idx_range))
                ord_streak = idx_range - last_non_pos

                # ch1: last_align_cross_obs_idx (<=0 -> >0)
                align_vals = np.full(m, -1, dtype=np.int32)
                if m >= 2:
                    am = (gsgn[:-1] <= 0) & (gsgn[1:] > 0)
                    align_vals[1:][am] = obs_indices[1:][am]
                last_align = np.maximum.accumulate(align_vals)

                # ch2: last_break_cross_obs_idx (>=0 -> <0)
                break_vals = np.full(m, -1, dtype=np.int32)
                if m >= 2:
                    bm = (gsgn[:-1] >= 0) & (gsgn[1:] < 0)
                    break_vals[1:][bm] = obs_indices[1:][bm]
                last_break = np.maximum.accumulate(break_vals)

                clocks[g_s:run_e, d_idx, pair_idx, 0] = ord_streak[off:]
                clocks[g_s:run_e, d_idx, pair_idx, 1] = last_align[off:]
                clocks[g_s:run_e, d_idx, pair_idx, 2] = last_break[off:]

    return SegmentPair55Clocks(
        n_observed=n,
        pair55_ready=ready,
        pair55_clocks=clocks,
    )


# ---------------------------------------------------------------------------
# General Vectorized Pure Function: Pair Turn Conduction (All 55 Pairs Supported)
# ---------------------------------------------------------------------------


def compute_pair_turn_conduction(
    p_a: int,
    p_b: int,
    direction: int,
    *,
    pair_ready: np.ndarray,
    cur_local_obs_idx: np.ndarray,
    last_break_cross_obs_idx: np.ndarray,
    tau_a: np.ndarray,
    tau_b: np.ndarray,
    laminar_a: np.ndarray,
    laminar_b: np.ndarray,
    vel_streak_b: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized pure turn-conduction classifier supporting any ordered pair (p_a < p_b) in ALL_MA_PAIRS_55.

    Returns (turn_state: object/str ndarray, turn_lag_ratio: float64 ndarray, turn_wait_ratio: float64 ndarray).
    NaN in float64 arrays represents Parquet null (None).

    Episode boundary & locked clarifications:
    - t_ep = max(last_break_cross_obs_idx, cur_local_obs_idx - 2 * p_b).
    - Sentinel guard: a_in_ep = (tau_a >= 0) & (tau_a >= t_ep); b_in_ep = (tau_b >= 0) & (tau_b >= t_ep).
    - Rule 5 same-episode lookback (A1): when b_in_ep & (vel_streak_b > 0) & (~a_in_ep) &
      (tau_a >= 0) & (tau_a >= max(last_break_cross_obs_idx, tau_b - 2 * p_b)) & (tau_a < tau_b),
      keep as ORDERED_AB with lag_ratio = (tau_b - tau_a) / tau_mech (prevents window-edge flip to REVERSED_BA).
    - Rule 6 laminar_a boundary (A2): when (~a_in_ep) & b_in_ep & laminar_a, classify as ORDERED_AB
      with lag_ratio = NaN (left-censored fast lead), wait_ratio = 0.0.
    """
    pa_i, pb_i = int(p_a), int(p_b)
    if (pa_i, pb_i) not in _PAIR55_TO_IDX:
        raise ValueError(f"ILLEGAL_MA_PAIR:({p_a},{p_b})")
    if isinstance(direction, bool) or int(direction) not in (1, -1):
        raise ValueError(f"INVALID_DIRECTION:{direction!r}")

    rdy = np.asarray(pair_ready, dtype=bool)
    cur = np.asarray(cur_local_obs_idx, dtype=np.int64)
    lbrk = np.asarray(last_break_cross_obs_idx, dtype=np.int64)
    ta = np.asarray(tau_a, dtype=np.int64)
    tb = np.asarray(tau_b, dtype=np.int64)
    lam_a = np.asarray(laminar_a, dtype=bool)
    lam_b = np.asarray(laminar_b, dtype=bool)
    vs_b = np.asarray(vel_streak_b, dtype=np.int64)

    n = int(rdy.shape[0])
    tau_mech = float(pb_i - pa_i) / 2.0

    states = np.full(n, "UNREADY", dtype=object)
    lag_ratio = np.full(n, np.nan, dtype=np.float64)
    wait_ratio = np.full(n, np.nan, dtype=np.float64)

    if not np.any(rdy):
        return states, lag_ratio, wait_ratio

    t_ep = np.maximum(lbrk, cur - 2 * pb_i)
    a_in_ep = (ta >= 0) & (ta >= t_ep)
    b_in_ep = (tb >= 0) & (tb >= t_ep)
    vs_b_pos = vs_b > 0

    # Same-episode A-turn lookback anchored on tau_b (approved A1)
    a_linked_to_b = (ta >= 0) & (ta >= np.maximum(lbrk, tb - 2 * pb_i)) & (ta < tb)

    # Rule 2: LAMINAR_BACKBONE_HOLD
    m_rule2 = rdy & lam_b & (a_in_ep | lam_a)
    states[m_rule2] = "LAMINAR_BACKBONE_HOLD"
    lag_ratio[m_rule2] = 0.0
    wait_ratio[m_rule2] = 0.0

    rem = rdy & (~m_rule2)

    # Rule 3: NONE_IN_EPISODE
    m_rule3 = rem & (~a_in_ep) & (~b_in_ep)
    states[m_rule3] = "NONE_IN_EPISODE"
    wait_ratio[m_rule3] = 0.0

    rem = rem & (~m_rule3)

    # Rule 4: RIGHT_CENSORED_B
    m_rule4 = rem & a_in_ep & ((~b_in_ep) | (~vs_b_pos))
    states[m_rule4] = "RIGHT_CENSORED_B"
    wait_ratio[m_rule4] = (cur[m_rule4] - ta[m_rule4]).astype(np.float64) / tau_mech

    rem = rem & (~m_rule4)

    # Rule 5: Both turns active in same episode and slow line currently positive
    m_rule5 = rem & b_in_ep & vs_b_pos & (a_in_ep | a_linked_to_b)
    m_r5_ord = m_rule5 & (ta < tb)
    m_r5_sim = m_rule5 & (ta == tb)
    m_r5_rev = m_rule5 & (tb < ta)

    states[m_r5_ord] = "ORDERED_AB"
    lag_ratio[m_r5_ord] = (tb[m_r5_ord] - ta[m_r5_ord]).astype(np.float64) / tau_mech
    wait_ratio[m_r5_ord] = 0.0

    states[m_r5_sim] = "SIMULTANEOUS_AB"
    lag_ratio[m_r5_sim] = 0.0
    wait_ratio[m_r5_sim] = 0.0

    states[m_r5_rev] = "REVERSED_BA"
    lag_ratio[m_r5_rev] = -(ta[m_r5_rev] - tb[m_r5_rev]).astype(np.float64) / tau_mech
    wait_ratio[m_r5_rev] = 0.0

    rem = rem & (~m_rule5)

    # Rule 6: Remaining ready boundary (only b_in_ep without linked tau_a)
    m_r6_lam_a = rem & lam_a
    m_r6_rev = rem & (~lam_a)

    # Approved A2: laminar_a -> ORDERED_AB (left-censored lag_ratio = NaN, wait_ratio = 0.0)
    states[m_r6_lam_a] = "ORDERED_AB"
    wait_ratio[m_r6_lam_a] = 0.0

    states[m_r6_rev] = "REVERSED_BA"
    wait_ratio[m_r6_rev] = 0.0

    return states, lag_ratio, wait_ratio


def compute_pair_outputs_for_segment(
    seg: SegmentStreamData,
    dyn: SegmentMA11Dynamics,
    clks: SegmentPair55Clocks,
    p_a: int,
    p_b: int,
    direction: int,
    positions: Optional[np.ndarray] = None,
) -> Dict[str, np.ndarray]:
    """Evaluate ordered_age_norm and turn conduction for any pair (p_a < p_b) on a segment."""
    pair_idx = _PAIR55_TO_IDX[(int(p_a), int(p_b))]
    ia = _PERIOD_TO_IDX[int(p_a)]
    ib = _PERIOD_TO_IDX[int(p_b)]
    d_idx = 0 if int(direction) == 1 else 1

    if positions is None:
        pos = np.arange(seg.n_observed, dtype=np.int64)
    else:
        pos = np.asarray(positions, dtype=np.int64)

    rdy = clks.pair55_ready[pos, pair_idx]
    ord_streak = clks.pair55_clocks[pos, d_idx, pair_idx, 0]
    last_brk = clks.pair55_clocks[pos, d_idx, pair_idx, 2]

    age_norm = np.full(pos.shape[0], np.nan, dtype=np.float64)
    age_norm[rdy] = ord_streak[rdy].astype(np.float64) / float(p_b)

    turn_state, turn_lag, turn_wait = compute_pair_turn_conduction(
        p_a,
        p_b,
        direction,
        pair_ready=rdy,
        cur_local_obs_idx=pos.astype(np.int32),
        last_break_cross_obs_idx=last_brk,
        tau_a=dyn.last_turn_up_obs_idx[d_idx, pos, ia],
        tau_b=dyn.last_turn_up_obs_idx[d_idx, pos, ib],
        laminar_a=dyn.laminar_never_weak[d_idx, pos, ia],
        laminar_b=dyn.laminar_never_weak[d_idx, pos, ib],
        vel_streak_b=dyn.vel_streak[d_idx, pos, ib],
    )
    return {
        "ordered_age_norm": age_norm,
        "turn_state": turn_state,
        "turn_lag_ratio": turn_lag,
        "turn_wait_ratio": turn_wait,
    }


# ---------------------------------------------------------------------------
# Benchmarks (Gate 1a & Gate 1b)
# ---------------------------------------------------------------------------


def run_benchmark_gate1a() -> Dict[str, Any]:
    """Gate 1a: Flat 100 (t=0..99), step jump to 103 (t=100..145); verify t=101 SIMULTANEOUS_AB & lag==0.0."""
    n = 146
    closes = [100.0 if t <= 99 else 103.0 for t in range(n)]
    seg = compute_segment_stream(
        segment_id="BENCH.GATE1A|01",
        symbol="BENCH.1A",
        contract_id="BENCH.1A01",
        d10_segment_seq=1,
        tick_size=1.0,
        bar_idx_in_segment=list(range(n)),
        open_ts=list(range(0, n * 1800, 1800)),
        close_ts=list(range(1800, (n + 1) * 1800, 1800)),
        available_at=list(range(1800, (n + 1) * 1800, 1800)),
        open_prices=closes,
        high_prices=closes,
        low_prices=closes,
        close_prices=closes,
        valid_ohlc=[True] * n,
        gap_break=[False] * n,
        decision_eligible=[True] * n,
    )
    dyn = compute_segment_ma11_dynamics(seg)
    clks = compute_segment_pair55_clocks(seg)

    # Also verify exact mirror short step-drop (103 -> 100 at t=100) for direction=-1
    seg_short = flip_segment_prices(seg)
    dyn_short = compute_segment_ma11_dynamics(seg_short)
    clks_short = compute_segment_pair55_clocks(seg_short)

    t_check = np.array([101], dtype=np.int64)
    pairs_check = ((5, 10), (10, 20), (20, 35))
    per_pair: Dict[str, Any] = {}
    all_ok = True
    for a, b in pairs_check:
        res_long = compute_pair_outputs_for_segment(seg, dyn, clks, a, b, 1, positions=t_check)
        res_short = compute_pair_outputs_for_segment(seg_short, dyn_short, clks_short, a, b, -1, positions=t_check)
        st_l = str(res_long["turn_state"][0])
        lag_l = float(res_long["turn_lag_ratio"][0])
        wait_l = float(res_long["turn_wait_ratio"][0])
        st_s = str(res_short["turn_state"][0])
        lag_s = float(res_short["turn_lag_ratio"][0])
        ok = (st_l == "SIMULTANEOUS_AB") and (lag_l == 0.0) and (wait_l == 0.0) and (st_s == "SIMULTANEOUS_AB") and (lag_s == 0.0)
        all_ok = all_ok and ok
        per_pair[f"{a}_{b}"] = {
            "t_check": 101,
            "long_state": st_l,
            "long_lag_ratio": lag_l,
            "long_wait_ratio": wait_l,
            "mirror_short_state": st_s,
            "mirror_short_lag_ratio": lag_s,
            "passed": ok,
        }
    return {"t_check": 101, "per_pair": per_pair, "passed": all_ok}


def run_benchmark_gate1b() -> Dict[str, Any]:
    """Gate 1b: Symmetric V-bottom (t=0..100 -1/bar, t=101..155 +1/bar); verify t=125 ORDERED_AB & [0.80, 1.25]."""
    n = 156
    closes = [200.0 - float(t) if t <= 100 else 100.0 + float(t - 100) for t in range(n)]
    seg = compute_segment_stream(
        segment_id="BENCH.GATE1B|01",
        symbol="BENCH.1B",
        contract_id="BENCH.1B01",
        d10_segment_seq=1,
        tick_size=1.0,
        bar_idx_in_segment=list(range(n)),
        open_ts=list(range(0, n * 1800, 1800)),
        close_ts=list(range(1800, (n + 1) * 1800, 1800)),
        available_at=list(range(1800, (n + 1) * 1800, 1800)),
        open_prices=closes,
        high_prices=closes,
        low_prices=closes,
        close_prices=closes,
        valid_ohlc=[True] * n,
        gap_break=[False] * n,
        decision_eligible=[True] * n,
    )
    dyn = compute_segment_ma11_dynamics(seg)
    clks = compute_segment_pair55_clocks(seg)

    # Also verify exact mirror inverted-V top for direction=-1
    seg_short = flip_segment_prices(seg)
    dyn_short = compute_segment_ma11_dynamics(seg_short)
    clks_short = compute_segment_pair55_clocks(seg_short)

    t_check = np.array([125], dtype=np.int64)
    expected_theory = {
        (5, 10): 3.0 / 2.5,       # 1.20
        (10, 20): 5.0 / 5.0,      # 1.00
        (20, 35): 7.0 / 7.5,      # 0.9333333333333333
    }
    per_pair: Dict[str, Any] = {}
    all_ok = True
    for (a, b), theory_val in expected_theory.items():
        res_long = compute_pair_outputs_for_segment(seg, dyn, clks, a, b, 1, positions=t_check)
        res_short = compute_pair_outputs_for_segment(seg_short, dyn_short, clks_short, a, b, -1, positions=t_check)
        st_l = str(res_long["turn_state"][0])
        lag_l = float(res_long["turn_lag_ratio"][0])
        wait_l = float(res_long["turn_wait_ratio"][0])
        st_s = str(res_short["turn_state"][0])
        lag_s = float(res_short["turn_lag_ratio"][0])
        err_l = abs(lag_l - theory_val)
        err_s = abs(lag_s - theory_val)
        ok = (
            st_l == "ORDERED_AB"
            and 0.80 <= lag_l <= 1.25
            and err_l <= FLOAT_ABS_TOL
            and wait_l == 0.0
            and st_s == "ORDERED_AB"
            and err_s <= FLOAT_ABS_TOL
        )
        all_ok = all_ok and ok
        per_pair[f"{a}_{b}"] = {
            "t_check": 125,
            "theoretical_lag_ratio": round(theory_val, 6),
            "long_state": st_l,
            "long_lag_ratio": lag_l,
            "long_theory_abs_err": err_l,
            "long_wait_ratio": wait_l,
            "mirror_short_state": st_s,
            "mirror_short_lag_ratio": lag_s,
            "passed": ok,
        }
    return {"t_check": 125, "lag_ratio_bounds": [0.80, 1.25], "per_pair": per_pair, "passed": all_ok}


# ---------------------------------------------------------------------------
# Full Stage 2 Builder + Acceptance Gates 1a, 1b, 2, 3
# ---------------------------------------------------------------------------


def _read_table(path: Path, columns: Sequence[str], firewall: Optional[RuntimeInputFirewall]) -> pa.Table:
    if firewall is not None:
        return firewall.open_parquet_table(path, columns=columns)
    with open(path, "rb") as fh:
        return pq.read_table(fh, columns=list(columns))


def _float_array_with_nan_nulls(arr: np.ndarray) -> pa.Array:
    return pa.array(arr, type=pa.float64(), from_pandas=True)


def build_and_audit_stage2(
    *,
    repo_root: Path = REPO_ROOT,
    card_root: Path = CARD_ROOT,
    firewall: Optional[RuntimeInputFirewall] = None,
) -> Dict[str, Any]:
    """Build pair55_clocks_v2.npz & adj10_pair_dynamics_v2.parquet and run all Stage 2 acceptance gates."""
    repo_root = Path(repo_root).resolve()
    card_root = Path(card_root).resolve()
    out_dir = card_root / "private_local" / "ext_v2_tables"
    out_dir.mkdir(parents=True, exist_ok=True)
    npz_path = out_dir / PAIR55_NPZ_FILENAME
    parquet_path = out_dir / ADJ10_PARQUET_FILENAME
    s1_parquet_path = out_dir / S1_PARQUET_FILENAME

    # Load bar_index & observed_bars through firewall
    bi_cols = [
        "bar_id",
        "symbol",
        "symbol_group",
        "contract_id",
        "segment_id",
        "d10_segment_seq",
        "bar_idx_in_segment",
        "open_ts",
        "close_ts",
        "available_at",
        "decision_at",
        "year",
        "open_int",
        "high_int",
        "low_int",
        "close_int",
        "price_scale",
        "tick_size",
        "valid_ohlc",
        "gap_break",
        "streak_valid",
        "atr14_raw",
        "atr60_raw",
    ]
    bar_index_table = _read_table(repo_root / UPSTREAM_PATHS["bar_index"], bi_cols, firewall)

    ob_cols = [
        "symbol",
        "contract_id",
        "segment_id",
        "d10_segment_seq",
        "bar_idx_in_segment",
        "open_ts",
        "close_ts",
        "available_at",
        "open",
        "high",
        "low",
        "close",
        "valid_ohlc",
        "gap_break",
        "decision_eligible",
    ]
    observed_table = _read_table(repo_root / UPSTREAM_PATHS["observed_bars"], ob_cols, firewall)

    n_dec = EXPECTED_DECISION_BARS
    n_bilat = EXPECTED_BILATERAL_ROWS
    n_pairs55 = len(ALL_MA_PAIRS_55)
    n_adj10 = len(AUTHORIZED_ADJACENT_PAIRS_10)

    # Pre-allocate compact 55-pair decision-bar tensors
    dec_pair55_clocks = np.full((n_dec, 2, n_pairs55, 3), -1, dtype=np.int32)
    dec_pair55_ready = np.zeros((n_dec, n_pairs55), dtype=bool)
    dec_local_obs_idx = np.empty(n_dec, dtype=np.int32)

    # Pre-allocate 10-adjacent-pair interleaved bilateral arrays (row 2*i -> +1, row 2*i+1 -> -1)
    adj_age_norm = np.full((n_bilat, n_adj10), np.nan, dtype=np.float64)
    adj_turn_state = np.full((n_bilat, n_adj10), "UNREADY", dtype=object)
    adj_turn_lag = np.full((n_bilat, n_adj10), np.nan, dtype=np.float64)
    adj_turn_wait = np.full((n_bilat, n_adj10), np.nan, dtype=np.float64)

    all_segments: List[SegmentStreamData] = []
    emitted_bar_ids: List[str] = []
    dec_cursor = 0

    for seg in iter_aligned_segments(
        repo_root=repo_root,
        firewall=firewall,
        bar_index_table=bar_index_table,
        observed_table=observed_table,
    ):
        all_segments.append(seg)
        dpos = seg.decision_positions
        nd = int(dpos.shape[0])
        if nd == 0:
            continue

        dyn = compute_segment_ma11_dynamics(seg)
        clks = compute_segment_pair55_clocks(seg)

        d0 = dec_cursor
        d1 = dec_cursor + nd
        emitted_bar_ids.extend(seg.decision_bar_ids)

        dec_pair55_clocks[d0:d1] = clks.pair55_clocks[dpos]
        dec_pair55_ready[d0:d1] = clks.pair55_ready[dpos]
        dec_local_obs_idx[d0:d1] = dpos.astype(np.int32)

        b0 = 2 * d0
        b1 = 2 * d1
        ev = slice(b0, b1, 2)
        od = slice(b0 + 1, b1, 2)

        for adj_idx, (p_a, p_b) in enumerate(AUTHORIZED_ADJACENT_PAIRS_10):
            res_pos = compute_pair_outputs_for_segment(seg, dyn, clks, p_a, p_b, 1, positions=dpos)
            res_neg = compute_pair_outputs_for_segment(seg, dyn, clks, p_a, p_b, -1, positions=dpos)

            adj_age_norm[ev, adj_idx] = res_pos["ordered_age_norm"]
            adj_age_norm[od, adj_idx] = res_neg["ordered_age_norm"]
            adj_turn_state[ev, adj_idx] = res_pos["turn_state"]
            adj_turn_state[od, adj_idx] = res_neg["turn_state"]
            adj_turn_lag[ev, adj_idx] = res_pos["turn_lag_ratio"]
            adj_turn_lag[od, adj_idx] = res_neg["turn_lag_ratio"]
            adj_turn_wait[ev, adj_idx] = res_pos["turn_wait_ratio"]
            adj_turn_wait[od, adj_idx] = res_neg["turn_wait_ratio"]

        dec_cursor = d1

    assert dec_cursor == n_dec
    bi_bar_ids = bar_index_table["bar_id"].to_pylist()
    if emitted_bar_ids != bi_bar_ids:
        raise RuntimeError("S2_BAR_INDEX_ORDER_MISMATCH")

    del observed_table
    gc.collect()

    # 1. Persist compressed pair55_clocks_v2.npz via Python open()
    with open(npz_path, "wb") as npz_fh:
        np.savez_compressed(
            npz_fh,
            pair55_clocks=dec_pair55_clocks,
            pair55_ready=dec_pair55_ready,
            pairs_55=np.asarray(ALL_MA_PAIRS_55, dtype=np.int32),
            directions=np.asarray(DIRECTIONS_2, dtype=np.int8),
            channel_names=np.asarray(CLOCK_CHANNELS_3, dtype="U32"),
            decision_local_obs_idx=dec_local_obs_idx,
        )
    npz_bytes = int(npz_path.stat().st_size)
    npz_mb = npz_bytes / (1024.0 * 1024.0)
    pair55_ready_total_slots = int(np.sum(dec_pair55_ready))

    # Sanity-check clocks invariant: ch0 == -1 iff ~ready; ch0 >= 0 iff ready
    rdy_2 = np.broadcast_to(dec_pair55_ready[:, None, :], (n_dec, 2, n_pairs55))
    ch0 = dec_pair55_clocks[:, :, :, 0]
    ch1 = dec_pair55_clocks[:, :, :, 1]
    ch2 = dec_pair55_clocks[:, :, :, 2]
    clock_invariants_ok = (
        bool(np.all(ch0[rdy_2] >= 0))
        and bool(np.all(ch0[~rdy_2] == -1))
        and bool(np.all(ch1[~rdy_2] == -1))
        and bool(np.all(ch2[~rdy_2] == -1))
        and bool(np.all((ch1 <= dec_local_obs_idx[:, None, None])[rdy_2]))
        and bool(np.all((ch2 <= dec_local_obs_idx[:, None, None])[rdy_2]))
    )
    if not clock_invariants_ok:
        raise RuntimeError("S2_PAIR55_CLOCK_INVARIANT_VIOLATION")

    del dec_pair55_clocks, dec_pair55_ready, dec_local_obs_idx, rdy_2, ch0, ch1, ch2
    gc.collect()

    # 2. Build & persist 51-column adj10_pair_dynamics_v2.parquet
    col_specs = adj10_table_col_specs()
    repeat_idx = np.repeat(np.arange(n_dec, dtype=np.int64), 2)
    dir_arr = np.tile(np.array([1, -1], dtype=np.int8), n_dec)

    pa_arrays: List[pa.Array] = []
    for col_name, dtype_tag in S1_IDENTITY_COL_SPECS:
        if col_name == "direction":
            pa_arrays.append(pa.array(dir_arr, type=pa.int8()))
        else:
            src_arr = bar_index_table[col_name].combine_chunks()
            taken = src_arr.take(pa.array(repeat_idx, type=pa.int64()))
            if taken.type != _pa_dtype(dtype_tag):
                taken = taken.cast(_pa_dtype(dtype_tag))
            pa_arrays.append(taken)

    for adj_idx in range(n_adj10):
        pa_arrays.append(_float_array_with_nan_nulls(adj_age_norm[:, adj_idx]))
        pa_arrays.append(pa.array(adj_turn_state[:, adj_idx].tolist(), type=pa.string()))
        pa_arrays.append(_float_array_with_nan_nulls(adj_turn_lag[:, adj_idx]))
        pa_arrays.append(_float_array_with_nan_nulls(adj_turn_wait[:, adj_idx]))

    pa_schema = pa.schema([pa.field(c, _pa_dtype(dt_tag), nullable=True) for c, dt_tag in col_specs])
    out_table = pa.Table.from_arrays(pa_arrays, schema=pa_schema)
    assert out_table.num_rows == EXPECTED_BILATERAL_ROWS
    assert out_table.num_columns == 51

    with open(parquet_path, "wb") as pq_fh:
        pq.write_table(out_table, pq_fh, compression="zstd", compression_level=3, use_dictionary=True)
    parquet_bytes = int(parquet_path.stat().st_size)

    del out_table, pa_arrays, bar_index_table, adj_age_norm, adj_turn_state, adj_turn_lag, adj_turn_wait
    gc.collect()

    # 3. Read back persisted Parquet & verify exact 11-identity alignment with Stage 1 Parquet + finiteness + state census
    persisted = _read_table(parquet_path, [c for c, _ in col_specs], firewall)
    if persisted.num_rows != EXPECTED_BILATERAL_ROWS or persisted.num_columns != 51:
        raise RuntimeError(f"S2_PARQUET_SHAPE_MISMATCH:{persisted.num_rows}x{persisted.num_columns}")

    id_col_names = [c for c, _ in S1_IDENTITY_COL_SPECS]
    s1_id_table = _read_table(s1_parquet_path, id_col_names, firewall)
    s1_identity_exact_match = all(persisted[c].equals(s1_id_table[c]) for c in id_col_names)
    if not s1_identity_exact_match:
        raise RuntimeError("S2_S1_IDENTITY_ROW_ORDER_MISMATCH")
    del s1_id_table

    # Verify forbid_55_pair_materialization: only 10 authorized adjacent pairs materialized
    pair_cols_in_pq = [c for c in persisted.schema.names if c.startswith("pair_")]
    allowed_prefixes = tuple(f"pair_{a}_{b}_" for a, b in AUTHORIZED_ADJACENT_PAIRS_10)
    non_adj_materialized = [c for c in pair_cols_in_pq if not c.startswith(allowed_prefixes)]
    max_cts = int(np.max(persisted["close_ts"].to_numpy(zero_copy_only=False)))
    if max_cts >= PRE20_CUTOFF_TS:
        raise RuntimeError(f"S2_PRE20_VIOLATION:{max_cts}")

    # Verify Parquet finiteness (0 Inf, 0 NaN-non-null), legal state enum, and state distribution
    allowed_states = frozenset(TURN_CONDUCTION_STATES_7)
    pq_inf_count = 0
    pq_illegal_state_count = 0
    state_counts_total: Dict[str, int] = {st: 0 for st in TURN_CONDUCTION_STATES_7}
    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
        st_list = persisted[f"pair_{a}_{b}_turn_state"].to_pylist()
        for st_val in st_list:
            if st_val not in allowed_states:
                pq_illegal_state_count += 1
            else:
                state_counts_total[st_val] += 1
        for sfx in ("ordered_age_norm", "turn_lag_ratio", "turn_wait_ratio"):
            arr = persisted[f"pair_{a}_{b}_{sfx}"].to_numpy(zero_copy_only=False).astype(np.float64)
            pq_inf_count += int(np.sum(np.isinf(arr)))
    del persisted
    gc.collect()

    # -----------------------------------------------------------------------
    # Acceptance Gate 1a & Gate 1b: Synthetic Mechanical Benchmarks
    # -----------------------------------------------------------------------
    gate1a_report = run_benchmark_gate1a()
    gate1b_report = run_benchmark_gate1b()

    # -----------------------------------------------------------------------
    # Acceptance Gate 2: 55-Pair Completeness, Size <= 25 MB, & Bilateral Price-Flip Mirror Gate
    # -----------------------------------------------------------------------
    selected_mirror_segs: List[SegmentStreamData] = []
    segs_by_sym: Dict[str, List[SegmentStreamData]] = {}
    for seg in all_segments:
        segs_by_sym.setdefault(seg.symbol, []).append(seg)
    for sym in sorted(segs_by_sym.keys()):
        cands = sorted(segs_by_sym[sym], key=lambda s: -s.n_observed)
        selected_mirror_segs.append(cands[0])
    picked_ids = {s.segment_id for s in selected_mirror_segs}
    for seg in all_segments:
        if seg.segment_id not in picked_ids and bool(np.any(seg.gap_break)):
            selected_mirror_segs.append(seg)
            picked_ids.add(seg.segment_id)
    for seg in sorted(all_segments, key=lambda s: -s.n_observed):
        if len(selected_mirror_segs) >= 12:
            break
        if seg.segment_id not in picked_ids:
            selected_mirror_segs.append(seg)
            picked_ids.add(seg.segment_id)

    gate2_pairs_25 = list(AUTHORIZED_ADJACENT_PAIRS_10) + list(GATE2_NON_ADJ_SAMPLE_15)
    assert len(gate2_pairs_25) == 25

    g2_clock55_diff = 0
    g2_ready55_diff = 0
    g2_state_diff = 0
    g2_null_diff = 0
    g2_cont_max_err = 0.0
    g2_dec_bars_mirrored = 0

    for seg in selected_mirror_segs:
        dpos = seg.decision_positions
        g2_dec_bars_mirrored += int(dpos.shape[0])

        orig_dyn = compute_segment_ma11_dynamics(seg)
        orig_clks = compute_segment_pair55_clocks(seg)

        flip_seg = flip_segment_prices(seg)
        flip_dyn = compute_segment_ma11_dynamics(flip_seg)
        flip_clks = compute_segment_pair55_clocks(flip_seg)

        # All 55 pairs: orig s=-1 (dir_idx=1) vs flip s=+1 (dir_idx=0)
        g2_ready55_diff += int(np.sum(orig_clks.pair55_ready[dpos] != flip_clks.pair55_ready[dpos]))
        g2_clock55_diff += int(np.sum(orig_clks.pair55_clocks[dpos, 1, :, :] != flip_clks.pair55_clocks[dpos, 0, :, :]))

        # 10 adjacent + 15 sampled non-adjacent = 25 pairs turn conduction & ordered_age_norm
        for p_a, p_b in gate2_pairs_25:
            r_orig = compute_pair_outputs_for_segment(seg, orig_dyn, orig_clks, p_a, p_b, -1, positions=dpos)
            r_flip = compute_pair_outputs_for_segment(flip_seg, flip_dyn, flip_clks, p_a, p_b, 1, positions=dpos)
            g2_state_diff += int(np.sum(r_orig["turn_state"] != r_flip["turn_state"]))
            for k_f in ("ordered_age_norm", "turn_lag_ratio", "turn_wait_ratio"):
                a0 = r_orig[k_f]
                a1 = r_flip[k_f]
                n0 = np.isnan(a0)
                n1 = np.isnan(a1)
                g2_null_diff += int(np.sum(n0 != n1))
                vb = (~n0) & (~n1)
                if np.any(vb):
                    g2_cont_max_err = max(g2_cont_max_err, float(np.max(np.abs(a0[vb] - a1[vb]))))

    gate2_report = {
        "segments_tested_count": len(selected_mirror_segs),
        "min_segments_required": GATE2_MIN_SEGMENTS,
        "symbols_covered_count": len(segs_by_sym),
        "decision_bars_mirrored": g2_dec_bars_mirrored,
        "pair55_clock_tensor_diff_count": g2_clock55_diff,
        "pair55_ready_diff_count": g2_ready55_diff,
        "conduction_pairs_checked_count": len(gate2_pairs_25),
        "non_adjacent_pairs_sampled_15": [list(p) for p in GATE2_NON_ADJ_SAMPLE_15],
        "conduction_state_diff_count": g2_state_diff,
        "conduction_null_diff_count": g2_null_diff,
        "conduction_continuous_max_abs_error": g2_cont_max_err,
        "continuous_tolerance": GATE2_MIRROR_TOL,
        "npz_size_bytes": npz_bytes,
        "npz_size_mb": round(npz_mb, 3),
        "npz_budget_mb": 25.0,
        "npz_within_25mb_budget": npz_bytes <= PAIR55_NPZ_MAX_BYTES,
        "forbid_55_pair_materialization": FORBID_55_PAIR_MATERIALIZATION,
        "parquet_column_count": 51,
        "non_adjacent_columns_in_parquet": non_adj_materialized,
        "s1_identity_exact_row_match": s1_identity_exact_match,
        "passed": (
            len(selected_mirror_segs) >= GATE2_MIN_SEGMENTS
            and g2_clock55_diff == 0
            and g2_ready55_diff == 0
            and g2_state_diff == 0
            and g2_null_diff == 0
            and g2_cont_max_err <= GATE2_MIRROR_TOL
            and npz_bytes <= PAIR55_NPZ_MAX_BYTES
            and len(non_adj_materialized) == 0
            and s1_identity_exact_match
        ),
    }

    # -----------------------------------------------------------------------
    # Acceptance Gate 3: 30-Cutoff Future Tampering Zero-Leakage
    # -----------------------------------------------------------------------
    eligible_segs_for_g3 = [s for s in all_segments if s.n_observed >= 200]
    step_s = max(1, len(eligible_segs_for_g3) // GATE3_NUM_CUTOFFS)
    g3_segs = eligible_segs_for_g3[::step_s][:GATE3_NUM_CUTOFFS]
    assert len(g3_segs) == GATE3_NUM_CUTOFFS

    g3_clock55_diff = 0
    g3_ready55_diff = 0
    g3_adj10_state_null_diff = 0
    g3_adj10_max_abs_diff = 0.0
    g3_sample_cutoffs: List[Dict[str, Any]] = []

    for c_i, seg in enumerate(g3_segs):
        frac = 0.25 + 0.55 * ((c_i % 6) / 5.0)
        t0 = max(70, min(seg.n_observed - 25, int(seg.n_observed * frac)))

        orig_dyn = compute_segment_ma11_dynamics(seg)
        orig_clks = compute_segment_pair55_clocks(seg)

        o_tam = seg.open_int.copy()
        h_tam = seg.high_int.copy()
        l_tam = seg.low_int.copy()
        c_tam = seg.close_int.copy()

        fut_len = seg.n_observed - (t0 + 1)
        wave = ((np.arange(fut_len, dtype=np.int64) % 5) - 2) * 350000
        base_shift = (1 if (c_i % 2 == 0) else -1) * 500000
        c_new = np.maximum(50000, c_tam[t0 + 1 :] + base_shift + wave)
        o_new = np.maximum(50000, c_new + ((c_i % 3) - 1) * 20000)
        h_new = np.maximum(o_new, c_new) + 120000
        l_new = np.maximum(10000, np.minimum(o_new, c_new) - 90000)
        o_tam[t0 + 1 :] = o_new
        h_tam[t0 + 1 :] = h_new
        l_tam[t0 + 1 :] = l_new
        c_tam[t0 + 1 :] = c_new

        tam_seg = compute_segment_stream(
            segment_id=seg.segment_id,
            symbol=seg.symbol,
            contract_id=seg.contract_id,
            d10_segment_seq=seg.d10_segment_seq,
            tick_size=seg.tick_size,
            bar_idx_in_segment=seg.bar_idx_in_segment,
            open_ts=seg.open_ts,
            close_ts=seg.close_ts,
            available_at=seg.available_at,
            open_int=o_tam,
            high_int=h_tam,
            low_int=l_tam,
            close_int=c_tam,
            valid_ohlc=seg.valid_ohlc,
            gap_break=seg.gap_break,
            decision_eligible=seg.decision_eligible,
            decision_bar_ids=list(seg.decision_bar_ids),
        )
        tam_dyn = compute_segment_ma11_dynamics(tam_seg)
        tam_clks = compute_segment_pair55_clocks(tam_seg)

        pref = slice(0, t0 + 1)
        c55_d = int(np.sum(orig_clks.pair55_clocks[pref] != tam_clks.pair55_clocks[pref]))
        r55_d = int(np.sum(orig_clks.pair55_ready[pref] != tam_clks.pair55_ready[pref]))
        g3_clock55_diff += c55_d
        g3_ready55_diff += r55_d

        dec_pref_pos = seg.decision_positions[seg.decision_positions <= t0]
        seg_adj_err = 0.0
        if dec_pref_pos.size > 0:
            for p_a, p_b in AUTHORIZED_ADJACENT_PAIRS_10:
                for d_s in DIRECTIONS_2:
                    ro = compute_pair_outputs_for_segment(seg, orig_dyn, orig_clks, p_a, p_b, d_s, positions=dec_pref_pos)
                    rt = compute_pair_outputs_for_segment(tam_seg, tam_dyn, tam_clks, p_a, p_b, d_s, positions=dec_pref_pos)
                    g3_adj10_state_null_diff += int(np.sum(ro["turn_state"] != rt["turn_state"]))
                    for k_f in ("ordered_age_norm", "turn_lag_ratio", "turn_wait_ratio"):
                        a0, a1 = ro[k_f], rt[k_f]
                        n0, n1 = np.isnan(a0), np.isnan(a1)
                        g3_adj10_state_null_diff += int(np.sum(n0 != n1))
                        vb = (~n0) & (~n1)
                        if np.any(vb):
                            seg_adj_err = max(seg_adj_err, float(np.max(np.abs(a0[vb] - a1[vb]))))
        g3_adj10_max_abs_diff = max(g3_adj10_max_abs_diff, seg_adj_err)

        if len(g3_sample_cutoffs) < 5:
            g3_sample_cutoffs.append(
                {
                    "segment_id": seg.segment_id,
                    "t0_obs_idx": int(t0),
                    "tampered_future_bars": int(fut_len),
                    "pair55_clock_diff": c55_d,
                    "adj10_prefix_max_abs_diff": seg_adj_err,
                }
            )

    gate3_report = {
        "cutoffs_tested": len(g3_segs),
        "pair55_clock_prefix_diff_count": g3_clock55_diff,
        "pair55_ready_prefix_diff_count": g3_ready55_diff,
        "adj10_state_null_prefix_diff_count": g3_adj10_state_null_diff,
        "adj10_continuous_prefix_max_abs_diff": g3_adj10_max_abs_diff,
        "passed": (
            len(g3_segs) == GATE3_NUM_CUTOFFS
            and g3_clock55_diff == 0
            and g3_ready55_diff == 0
            and g3_adj10_state_null_diff == 0
            and g3_adj10_max_abs_diff == 0.0
        ),
        "sample_cutoffs": g3_sample_cutoffs,
    }

    all_passed = (
        clock_invariants_ok
        and pq_inf_count == 0
        and pq_illegal_state_count == 0
        and gate1a_report["passed"]
        and gate1b_report["passed"]
        and gate2_report["passed"]
        and gate3_report["passed"]
    )

    return {
        "outputs": {
            "pair55_npz_rel_path": f"private_local/ext_v2_tables/{PAIR55_NPZ_FILENAME}",
            "pair55_clocks_shape": [EXPECTED_DECISION_BARS, 2, n_pairs55, 3],
            "pair55_ready_shape": [EXPECTED_DECISION_BARS, n_pairs55],
            "pair55_ready_true_slots": pair55_ready_total_slots,
            "pair55_npz_size_bytes": npz_bytes,
            "pair55_npz_size_mb": round(npz_mb, 3),
            "adj10_parquet_rel_path": f"private_local/ext_v2_tables/{ADJ10_PARQUET_FILENAME}",
            "adj10_parquet_rows": EXPECTED_BILATERAL_ROWS,
            "adj10_parquet_columns": 51,
            "adj10_parquet_size_bytes": parquet_bytes,
            "adj10_parquet_max_close_ts": max_cts,
            "adj10_parquet_inf_count": pq_inf_count,
            "adj10_parquet_illegal_state_count": pq_illegal_state_count,
            "adj10_state_census_all_10_pairs": state_counts_total,
        },
        "gate1a_flat_step_gap_benchmark": gate1a_report,
        "gate1b_symmetric_v_bottom_benchmark": gate1b_report,
        "gate2_pair55_completeness_size_and_mirror": gate2_report,
        "gate3_causal_prefix_tampering_zero_leakage": gate3_report,
        "all_passed": all_passed,
    }
