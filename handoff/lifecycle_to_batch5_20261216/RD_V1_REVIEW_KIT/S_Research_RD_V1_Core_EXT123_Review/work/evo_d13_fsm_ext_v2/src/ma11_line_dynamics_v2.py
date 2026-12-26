"""Stage 1: Equal-weight 11-MA bilateral dynamics table and observed-bar local kinematics prefix-sum base.

Work order: D13-FSM-EXT-V2-01 (V1.1), Stage 1 ONLY.
Outputs inside work/evo_d13_fsm_ext_v2/private_local/ext_v2_tables/:
- ma11_line_dynamics_v2.parquet (182,048 rows x 117 columns)
- ma11_local_kinematics_cum_v2.npz (173,439 observed bars local self-A_tau normalized features & within-block prefix sums)
"""

from __future__ import annotations

import gc
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from .binding_v2 import (
    CARD_ROOT,
    EXPECTED_BILATERAL_ROWS,
    EXPECTED_DECISION_BARS,
    EXPECTED_OBSERVED_BARS,
    EXPECTED_SEGMENTS,
    FLOAT_ABS_TOL,
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    REPO_ROOT,
    UPSTREAM_PATHS,
    RuntimeInputFirewall,
)
from .segment_stream_loader import (
    SegmentStreamData,
    compute_segment_er,
    compute_segment_stream,
    get_deduct_tailwind,
    iter_aligned_segments,
)

# ---------------------------------------------------------------------------
# Stage 1 Frozen Column & Spectrum Constants (All 11 MAs Equal)
# ---------------------------------------------------------------------------

MA11_ER_WINDOWS_7: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60)
MA11_DEDUCT_K3_PERIODS_7: Tuple[int, ...] = (5, 10, 20, 35, 50, 60, 120)
_DEDUCT_K3_SET = frozenset(MA11_DEDUCT_K3_PERIODS_7)
DIRECTIONS_2: Tuple[int, int] = (1, -1)

S1_IDENTITY_COL_SPECS: Tuple[Tuple[str, str], ...] = (
    ("bar_id", "string"),
    ("symbol", "string"),
    ("symbol_group", "string"),
    ("contract_id", "string"),
    ("segment_id", "string"),
    ("bar_idx_in_segment", "int64"),
    ("close_ts", "int64"),
    ("available_at", "int64"),
    ("decision_at", "int64"),
    ("year", "int32"),
    ("direction", "int8"),
)

GATE1_IDENTITY_TOL: float = 1e-13
GATE2_MIRROR_TOL: float = 1e-12
GATE2_MIN_SEGMENTS: int = 10
GATE4_NUM_CUTOFFS: int = 30

PARQUET_FILENAME: str = "ma11_line_dynamics_v2.parquet"
NPZ_FILENAME: str = "ma11_local_kinematics_cum_v2.npz"


def ma11_table_col_specs() -> List[Tuple[str, str]]:
    """Return exact 117-column schema for ma11_line_dynamics_v2.parquet."""
    cols: List[Tuple[str, str]] = list(S1_IDENTITY_COL_SPECS)
    for p in MA_PERIODS_11:
        cols.extend(
            [
                (f"ma{p}_ready", "bool"),
                (f"ma{p}_act_imp_atr60", "float64"),
                (f"ma{p}_drop_imp_atr60", "float64"),
                (f"ma{p}_dist_c_atr60", "float64"),
                (f"ma{p}_dist_adv_atr60", "float64"),
                (f"ma{p}_vel_streak", "int32"),
                (f"ma{p}_last_turn_up_obs_idx", "int32"),
                (f"ma{p}_laminar_never_weak", "bool"),
                (f"ma{p}_neg_feedback", "float64"),
            ]
        )
    for p in MA11_DEDUCT_K3_PERIODS_7:
        cols.append((f"ma{p}_deduct_tw_k3", "float64"))
    assert len(cols) == 117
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
# Per-Segment Exact Bilateral 11-MA Computation Engine
# ---------------------------------------------------------------------------


@dataclass
class SegmentMA11Dynamics:
    """Bilateral (dir_idx 0 -> +1, dir_idx 1 -> -1) 11-MA dynamics over all observed bars of a segment."""

    n_observed: int
    # Shape: (n_observed, 11)
    ready: np.ndarray  # bool
    # Shape: (2, n_observed, 11) — NaN where not ready (for Parquet null export)
    act_imp: np.ndarray  # float64
    drop_imp: np.ndarray  # float64
    slope: np.ndarray  # float64: s * (C_t - C_{t-p}) / (p * A_t)
    dist_c: np.ndarray  # float64
    dist_adv: np.ndarray  # float64
    neg_feedback: np.ndarray  # float64
    # Shape: (2, n_observed, 11)
    vel_sign: np.ndarray  # int8 in {-1, 0, +1}; 0 when unready
    vel_streak: np.ndarray  # int32 (meaningful when ready; masked to null on Parquet when unready)
    last_turn_up_obs_idx: np.ndarray  # int32 (-1 if not occurred or unready)
    laminar_never_weak: np.ndarray  # bool (False if unready)
    # Shape: (2, n_observed, 7) for MA11_DEDUCT_K3_PERIODS_7 — NaN where not ready
    deduct_tw_k3: np.ndarray  # float64


def compute_segment_ma11_dynamics(seg: SegmentStreamData) -> SegmentMA11Dynamics:
    """Compute all 11-MA equal-weight bilateral dynamics over all observed bars of one segment.

    Zero hardcoded MA combinations: identical loop over MA_PERIODS_11.
    Uses integer-domain price arithmetic and safe_atr60_int (A_t) denominator.
    """
    n = seg.n_observed
    n_p = len(MA_PERIODS_11)
    n_k3 = len(MA11_DEDUCT_K3_PERIODS_7)
    k3_idx_map = {p: idx for idx, p in enumerate(MA11_DEDUCT_K3_PERIODS_7)}

    ready = np.zeros((n, n_p), dtype=bool)
    act_imp = np.full((2, n, n_p), np.nan, dtype=np.float64)
    drop_imp = np.full((2, n, n_p), np.nan, dtype=np.float64)
    slope = np.full((2, n, n_p), np.nan, dtype=np.float64)
    dist_c = np.full((2, n, n_p), np.nan, dtype=np.float64)
    dist_adv = np.full((2, n, n_p), np.nan, dtype=np.float64)
    neg_feedback = np.full((2, n, n_p), np.nan, dtype=np.float64)
    vel_sign = np.zeros((2, n, n_p), dtype=np.int8)
    vel_streak = np.zeros((2, n, n_p), dtype=np.int32)
    last_turn_up_obs_idx = np.full((2, n, n_p), -1, dtype=np.int32)
    laminar_never_weak = np.zeros((2, n, n_p), dtype=bool)
    deduct_tw_k3 = np.full((2, n, n_k3), np.nan, dtype=np.float64)

    # Exact ER for all 7 unique w(p) = min(p, 60) windows including w=50
    er_by_w = compute_segment_er(seg, windows=MA11_ER_WINDOWS_7)

    hi = seg.high_int
    li = seg.low_int
    ci = seg.close_int
    a14 = seg.atr14_int
    a60_safe = seg.safe_atr60_int

    for run_s, run_e in seg.valid_runs:
        length = run_e - run_s
        if length < 4:
            # Even smallest MA (p=3) requires streak_valid >= 4 for velocity
            continue

        c_run = ci[run_s:run_e]
        h_run = hi[run_s:run_e]
        l_run = li[run_s:run_e]
        a14_run = a14[run_s:run_e]
        a_run = a60_safe[run_s:run_e]

        pref_c = np.empty(length + 1, dtype=np.int64)
        pref_c[0] = 0
        np.cumsum(c_run, out=pref_c[1:])

        for p_idx, p in enumerate(MA_PERIODS_11):
            # Velocity exists starting at local index j = p (streak_valid = p + 1)
            if length <= p:
                continue

            # Exact integer velocity sign for +1: C_t - C_{t-p} for j in [p, length)
            diff_pos = c_run[p:length] - c_run[0 : length - p]
            m_vel = int(diff_pos.shape[0])
            idx_range = np.arange(m_vel, dtype=np.int32)
            obs_indices = np.arange(run_s + p, run_e, dtype=np.int32)

            # Readiness threshold: streak_valid >= max(p + 1, 61) => local j >= max(p, 60)
            ready_j_start = max(p, 60)
            has_ready = length > ready_j_start
            if has_ready:
                ready[run_s + ready_j_start : run_e, p_idx] = True

                # Local indices j in [ready_j_start, length)
                c_r = c_run[ready_j_start:length]
                c_lag_r = c_run[ready_j_start - p : length - p]
                h_r = h_run[ready_j_start:length]
                l_r = l_run[ready_j_start:length]
                a_r = a_run[ready_j_start:length]
                a14_r = a14_run[ready_j_start:length]

                # Exact integer MA sums:
                # ma_sum_t    = sum(C_{t-p+1..t})   = pref_c[j+1] - pref_c[j+1-p]
                # ma_sum_prev = sum(C_{t-p..t-1})   = pref_c[j]   - pref_c[j-p]
                ma_sum_t = pref_c[ready_j_start + 1 : length + 1] - pref_c[ready_j_start + 1 - p : length + 1 - p]
                ma_sum_prev = pref_c[ready_j_start:length] - pref_c[ready_j_start - p : length - p]

                # Exact integer numerators for s = +1 (scaled by p)
                num_act_pos = p * c_r - ma_sum_prev
                num_drop_pos = p * c_lag_r - ma_sum_prev
                num_dist_c_pos = p * c_r - ma_sum_t
                num_slope_pos = c_r - c_lag_r

                denom_p2_a = float(p * p) * a_r
                denom_p_a = float(p) * a_r

                # ER_{min(p, 60), t} and Term 1 of neg_feedback (direction-independent)
                w_er = min(p, 60)
                er_r = er_by_w[w_er][run_s + ready_j_start : run_e]
                one_minus_er = np.maximum(0.0, 1.0 - er_r)
                term1 = one_minus_er * (a14_r / a_r)

                # k=3 deduction rollout sum for authorized 7 periods:
                # sum_out = sum(C_{t-p+1..t-p+3}) = pref_c[j+1-p+3] - pref_c[j+1-p]
                k3_col = k3_idx_map.get(p)
                if k3_col is not None:
                    sum_out_k3 = pref_c[ready_j_start + 4 - p : length + 4 - p] - pref_c[ready_j_start + 1 - p : length + 1 - p]
                    num_tw_k3_pos = 3 * c_r - sum_out_k3
                    denom_3_a = 3.0 * a_r

            # Track both directions independently with exact nonlinear semantics
            for d_idx, s in enumerate(DIRECTIONS_2):
                v_s = diff_pos if s == 1 else (-diff_pos)
                sgn_s = np.sign(v_s).astype(np.int8)

                # Velocity streak (int32): +k for consecutive >0, -k for consecutive <0, 0 for ==0
                pos_mask = sgn_s > 0
                neg_mask = sgn_s < 0
                last_non_pos = np.maximum.accumulate(np.where(pos_mask, -1, idx_range))
                last_non_neg = np.maximum.accumulate(np.where(neg_mask, -1, idx_range))
                streak_run = (idx_range - last_non_pos) - (idx_range - last_non_neg)

                # Last turn-up from <=0 to >0 (segment-local obs_idx; -1 if not occurred)
                turn_vals = np.full(m_vel, -1, dtype=np.int32)
                if m_vel >= 2:
                    turn_mask = (sgn_s[:-1] <= 0) & (sgn_s[1:] > 0)
                    turn_vals[1:][turn_mask] = obs_indices[1:][turn_mask]
                last_turn_run = np.maximum.accumulate(turn_vals)

                # Laminar never weak: s*vel > 0 uninterrupted since MA velocity became available in this run
                laminar_run = np.logical_and.accumulate(pos_mask)

                if has_ready:
                    # Slice offset inside velocity array [p .. length) corresponding to ready_j_start
                    vel_off = ready_j_start - p
                    g_s = run_s + ready_j_start

                    vel_sign[d_idx, g_s:run_e, p_idx] = sgn_s[vel_off:]
                    vel_streak[d_idx, g_s:run_e, p_idx] = streak_run[vel_off:]
                    last_turn_up_obs_idx[d_idx, g_s:run_e, p_idx] = last_turn_run[vel_off:]
                    laminar_never_weak[d_idx, g_s:run_e, p_idx] = laminar_run[vel_off:]

                    sf = float(s)
                    i_act = (sf * num_act_pos.astype(np.float64)) / denom_p2_a
                    i_drop = (sf * num_drop_pos.astype(np.float64)) / denom_p2_a
                    slp = (sf * num_slope_pos.astype(np.float64)) / denom_p_a
                    dc = (sf * num_dist_c_pos.astype(np.float64)) / denom_p_a

                    # Adverse extreme: Low for s=+1, High for s=-1!
                    x_adv = l_r if s == 1 else h_r
                    num_dist_adv = s * (p * x_adv - ma_sum_t)
                    da = num_dist_adv.astype(np.float64) / denom_p_a

                    # neg_feedback = (1 - ER_{min(p,60)})*(atr14/A_t)
                    #              + max(0, -p*I_drop) * max(0, -s*(C_t - MA_{p,t-1})/A_t)
                    neg_p_idrop = np.maximum(0.0, -float(p) * i_drop)
                    neg_s_c_prevma = np.maximum(0.0, -(sf * num_act_pos.astype(np.float64)) / denom_p_a)
                    nf = term1 + neg_p_idrop * neg_s_c_prevma

                    act_imp[d_idx, g_s:run_e, p_idx] = i_act
                    drop_imp[d_idx, g_s:run_e, p_idx] = i_drop
                    slope[d_idx, g_s:run_e, p_idx] = slp
                    dist_c[d_idx, g_s:run_e, p_idx] = dc
                    dist_adv[d_idx, g_s:run_e, p_idx] = da
                    neg_feedback[d_idx, g_s:run_e, p_idx] = nf

                    if k3_col is not None:
                        tw_k3 = (sf * num_tw_k3_pos.astype(np.float64)) / denom_3_a
                        deduct_tw_k3[d_idx, g_s:run_e, k3_col] = tw_k3

    return SegmentMA11Dynamics(
        n_observed=n,
        ready=ready,
        act_imp=act_imp,
        drop_imp=drop_imp,
        slope=slope,
        dist_c=dist_c,
        dist_adv=dist_adv,
        neg_feedback=neg_feedback,
        vel_sign=vel_sign,
        vel_streak=vel_streak,
        last_turn_up_obs_idx=last_turn_up_obs_idx,
        laminar_never_weak=laminar_never_weak,
        deduct_tw_k3=deduct_tw_k3,
    )


def compute_segment_local_npz_payload(
    seg: SegmentStreamData,
    dyn: SegmentMA11Dynamics,
) -> Dict[str, np.ndarray]:
    """Build zero-NaN local self-A_tau normalized features & within-block prefix sums for one segment.

    Used both for full 173,439-bar .npz assembly and for Gate 4 causal tampering checks.
    """
    n = seg.n_observed
    n_p = len(MA_PERIODS_11)
    r_mask = dyn.ready  # (n, 11) bool

    # Replace NaN on unready slots with 0.0 so prefix sums are strictly finite everywhere
    act_pos = np.where(r_mask, dyn.act_imp[0], 0.0)
    drop_pos = np.where(r_mask, dyn.drop_imp[0], 0.0)
    slope_pos = np.where(r_mask, dyn.slope[0], 0.0)
    abs_slope = np.abs(slope_pos)
    dist_c_pos = np.where(r_mask, dyn.dist_c[0], 0.0)

    r_mask_2 = np.broadcast_to(r_mask[None, :, :], (2, n, n_p))
    dist_adv_bilat = np.where(r_mask_2, dyn.dist_adv, 0.0)
    dist_adv_breach_bilat = np.maximum(0.0, -dist_adv_bilat)
    neg_fb_bilat = np.where(r_mask_2, dyn.neg_feedback, 0.0)

    vel_pos_bilat = (r_mask_2 & (dyn.vel_sign > 0)).astype(np.int32)
    vel_neg_bilat = (r_mask_2 & (dyn.vel_sign < 0)).astype(np.int32)
    ready_int = r_mask.astype(np.int32)

    # Within-block causal prefix sums (reset to 0 at every continuous valid run start)
    cum_ready = np.zeros((n, n_p), dtype=np.int32)
    cum_act_pos = np.zeros((n, n_p), dtype=np.float64)
    cum_drop_pos = np.zeros((n, n_p), dtype=np.float64)
    cum_slope_pos = np.zeros((n, n_p), dtype=np.float64)
    cum_abs_slope = np.zeros((n, n_p), dtype=np.float64)
    cum_dist_c_pos = np.zeros((n, n_p), dtype=np.float64)
    cum_dist_adv_bilat = np.zeros((2, n, n_p), dtype=np.float64)
    cum_dist_adv_breach_bilat = np.zeros((2, n, n_p), dtype=np.float64)
    cum_neg_fb_bilat = np.zeros((2, n, n_p), dtype=np.float64)
    cum_vel_pos_bilat = np.zeros((2, n, n_p), dtype=np.int32)
    cum_vel_neg_bilat = np.zeros((2, n, n_p), dtype=np.int32)

    for rs, re in seg.valid_runs:
        np.cumsum(ready_int[rs:re], axis=0, out=cum_ready[rs:re])
        np.cumsum(act_pos[rs:re], axis=0, out=cum_act_pos[rs:re])
        np.cumsum(drop_pos[rs:re], axis=0, out=cum_drop_pos[rs:re])
        np.cumsum(slope_pos[rs:re], axis=0, out=cum_slope_pos[rs:re])
        np.cumsum(abs_slope[rs:re], axis=0, out=cum_abs_slope[rs:re])
        np.cumsum(dist_c_pos[rs:re], axis=0, out=cum_dist_c_pos[rs:re])
        np.cumsum(dist_adv_bilat[:, rs:re, :], axis=1, out=cum_dist_adv_bilat[:, rs:re, :])
        np.cumsum(dist_adv_breach_bilat[:, rs:re, :], axis=1, out=cum_dist_adv_breach_bilat[:, rs:re, :])
        np.cumsum(neg_fb_bilat[:, rs:re, :], axis=1, out=cum_neg_fb_bilat[:, rs:re, :])
        np.cumsum(vel_pos_bilat[:, rs:re, :], axis=1, out=cum_vel_pos_bilat[:, rs:re, :])
        np.cumsum(vel_neg_bilat[:, rs:re, :], axis=1, out=cum_vel_neg_bilat[:, rs:re, :])

    return {
        "ready_mask": r_mask,
        "act_imp_pos": act_pos,
        "drop_imp_pos": drop_pos,
        "slope_pos": slope_pos,
        "dist_c_pos": dist_c_pos,
        "dist_adv_bilat": dist_adv_bilat,
        "neg_feedback_bilat": neg_fb_bilat,
        "vel_sign_pos": dyn.vel_sign[0],
        "cum_ready_count": cum_ready,
        "cum_act_imp_pos": cum_act_pos,
        "cum_drop_imp_pos": cum_drop_pos,
        "cum_slope_pos": cum_slope_pos,
        "cum_abs_slope": cum_abs_slope,
        "cum_dist_c_pos": cum_dist_c_pos,
        "cum_dist_adv_bilat": cum_dist_adv_bilat,
        "cum_dist_adv_breach_bilat": cum_dist_adv_breach_bilat,
        "cum_neg_feedback_bilat": cum_neg_fb_bilat,
        "cum_vel_pos_count_bilat": cum_vel_pos_bilat,
        "cum_vel_neg_count_bilat": cum_vel_neg_bilat,
    }


def flip_segment_prices(seg: SegmentStreamData) -> SegmentStreamData:
    """Create exact integer-domain mirror-flipped segment P' = 2*P0 - P with High/Low swapped."""
    p0_int = int(np.max(seg.high_int)) + 100000
    two_p0 = 2 * p0_int
    return compute_segment_stream(
        segment_id=seg.segment_id + "|FLIP",
        symbol=seg.symbol,
        contract_id=seg.contract_id,
        d10_segment_seq=seg.d10_segment_seq,
        tick_size=seg.tick_size,
        bar_idx_in_segment=seg.bar_idx_in_segment,
        open_ts=seg.open_ts,
        close_ts=seg.close_ts,
        available_at=seg.available_at,
        open_int=two_p0 - seg.open_int,
        high_int=two_p0 - seg.low_int,
        low_int=two_p0 - seg.high_int,
        close_int=two_p0 - seg.close_int,
        valid_ohlc=seg.valid_ohlc,
        gap_break=seg.gap_break,
        decision_eligible=seg.decision_eligible,
        decision_bar_ids=list(seg.decision_bar_ids),
    )


# ---------------------------------------------------------------------------
# Full Stage 1 Builder + 4 Acceptance Gates
# ---------------------------------------------------------------------------


def _read_table(path: Path, columns: Sequence[str], firewall: Optional[RuntimeInputFirewall]) -> pa.Table:
    if firewall is not None:
        return firewall.open_parquet_table(path, columns=columns)
    with open(path, "rb") as fh:
        return pq.read_table(fh, columns=list(columns))


def _float_array_with_nan_nulls(arr: np.ndarray) -> pa.Array:
    """Convert float64 numpy array to PyArrow float64 array where NaN becomes true Parquet null."""
    return pa.array(arr, type=pa.float64(), from_pandas=True)


def _int32_array_with_mask(arr: np.ndarray, valid_mask: np.ndarray) -> pa.Array:
    """Convert int32 numpy array to PyArrow int32 array where ~valid_mask becomes true Parquet null."""
    return pa.array(arr, type=pa.int32(), mask=~valid_mask)


def build_and_audit_stage1(
    *,
    repo_root: Path = REPO_ROOT,
    card_root: Path = CARD_ROOT,
    firewall: Optional[RuntimeInputFirewall] = None,
) -> Dict[str, Any]:
    """Build ma11_line_dynamics_v2.parquet and ma11_local_kinematics_cum_v2.npz and run all 4 gates."""
    repo_root = Path(repo_root).resolve()
    card_root = Path(card_root).resolve()
    out_dir = card_root / "private_local" / "ext_v2_tables"
    out_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = out_dir / PARQUET_FILENAME
    npz_path = out_dir / NPZ_FILENAME

    # Load bar_index identity & core columns through firewall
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
    n_obs = EXPECTED_OBSERVED_BARS
    n_p = len(MA_PERIODS_11)
    n_k3 = len(MA11_DEDUCT_K3_PERIODS_7)

    # Pre-allocate bilateral decision arrays (interleaved: row 2*i -> +1, row 2*i+1 -> -1)
    dec_ready = np.zeros((n_bilat, n_p), dtype=bool)
    dec_act_imp = np.full((n_bilat, n_p), np.nan, dtype=np.float64)
    dec_drop_imp = np.full((n_bilat, n_p), np.nan, dtype=np.float64)
    dec_slope_ref = np.full((n_bilat, n_p), np.nan, dtype=np.float64)
    dec_dist_c = np.full((n_bilat, n_p), np.nan, dtype=np.float64)
    dec_dist_adv = np.full((n_bilat, n_p), np.nan, dtype=np.float64)
    dec_vel_streak = np.zeros((n_bilat, n_p), dtype=np.int32)
    dec_last_turn_up = np.full((n_bilat, n_p), -1, dtype=np.int32)
    dec_laminar = np.zeros((n_bilat, n_p), dtype=bool)
    dec_neg_fb = np.full((n_bilat, n_p), np.nan, dtype=np.float64)
    dec_deduct_tw_k3 = np.full((n_bilat, n_k3), np.nan, dtype=np.float64)

    # Pre-allocate observed-bar .npz arrays (173,439 bars)
    seg_ids_list: List[str] = []
    seg_d10_seqs: List[int] = []
    seg_tick_ints: List[int] = []
    seg_offsets = np.zeros(EXPECTED_SEGMENTS + 1, dtype=np.int64)
    block_offsets_list: List[int] = [0]

    obs_segment_idx = np.empty(n_obs, dtype=np.int32)
    obs_bar_idx_in_segment = np.empty(n_obs, dtype=np.int32)
    obs_run_id = np.full(n_obs, -1, dtype=np.int32)
    obs_block_start = np.full(n_obs, -1, dtype=np.int32)
    obs_streak_valid = np.empty(n_obs, dtype=np.int32)
    obs_close_ts = np.empty(n_obs, dtype=np.int64)
    obs_decision_eligible = np.empty(n_obs, dtype=bool)
    obs_open_int = np.empty(n_obs, dtype=np.int64)
    obs_high_int = np.empty(n_obs, dtype=np.int64)
    obs_low_int = np.empty(n_obs, dtype=np.int64)
    obs_close_int = np.empty(n_obs, dtype=np.int64)
    obs_atr14_int = np.empty(n_obs, dtype=np.float64)
    obs_atr60_int = np.empty(n_obs, dtype=np.float64)
    obs_safe_atr60_int = np.empty(n_obs, dtype=np.float64)
    obs_is_zero_atr60 = np.empty(n_obs, dtype=bool)

    npz_ready_mask = np.zeros((n_obs, n_p), dtype=bool)
    npz_act_imp_pos = np.zeros((n_obs, n_p), dtype=np.float64)
    npz_drop_imp_pos = np.zeros((n_obs, n_p), dtype=np.float64)
    npz_slope_pos = np.zeros((n_obs, n_p), dtype=np.float64)
    npz_dist_c_pos = np.zeros((n_obs, n_p), dtype=np.float64)
    npz_dist_adv_bilat = np.zeros((2, n_obs, n_p), dtype=np.float64)
    npz_neg_fb_bilat = np.zeros((2, n_obs, n_p), dtype=np.float64)
    npz_vel_sign_pos = np.zeros((n_obs, n_p), dtype=np.int8)

    # Retain segment objects for Gate 2 (>=10 segments) and Gate 4 (30 cutoffs) without re-reading disk
    all_segments: List[SegmentStreamData] = []
    emitted_bar_ids: List[str] = []

    obs_cursor = 0
    dec_cursor = 0
    block_counter = 0

    for seg_i, seg in enumerate(
        iter_aligned_segments(
            repo_root=repo_root,
            firewall=firewall,
            bar_index_table=bar_index_table,
            observed_table=observed_table,
        )
    ):
        all_segments.append(seg)
        dyn = compute_segment_ma11_dynamics(seg)

        ns = seg.n_observed
        g0 = obs_cursor
        g1 = obs_cursor + ns

        seg_ids_list.append(seg.segment_id)
        seg_d10_seqs.append(seg.d10_segment_seq)
        seg_tick_ints.append(seg.tick_int)
        seg_offsets[seg_i + 1] = g1

        obs_segment_idx[g0:g1] = seg_i
        obs_bar_idx_in_segment[g0:g1] = seg.bar_idx_in_segment
        obs_streak_valid[g0:g1] = seg.streak_valid
        obs_close_ts[g0:g1] = seg.close_ts
        obs_decision_eligible[g0:g1] = seg.decision_eligible
        obs_open_int[g0:g1] = seg.open_int
        obs_high_int[g0:g1] = seg.high_int
        obs_low_int[g0:g1] = seg.low_int
        obs_close_int[g0:g1] = seg.close_int
        obs_atr14_int[g0:g1] = seg.atr14_int
        obs_atr60_int[g0:g1] = seg.atr60_int
        obs_safe_atr60_int[g0:g1] = seg.safe_atr60_int
        obs_is_zero_atr60[g0:g1] = seg.is_zero_atr60

        for rs, re in seg.valid_runs:
            obs_run_id[g0 + rs : g0 + re] = block_counter
            obs_block_start[g0 + rs : g0 + re] = g0 + rs
            block_offsets_list.append(g0 + re)
            block_counter += 1

        r_m = dyn.ready
        r_m2 = np.broadcast_to(r_m[None, :, :], (2, ns, n_p))
        npz_ready_mask[g0:g1] = r_m
        npz_act_imp_pos[g0:g1] = np.where(r_m, dyn.act_imp[0], 0.0)
        npz_drop_imp_pos[g0:g1] = np.where(r_m, dyn.drop_imp[0], 0.0)
        npz_slope_pos[g0:g1] = np.where(r_m, dyn.slope[0], 0.0)
        npz_dist_c_pos[g0:g1] = np.where(r_m, dyn.dist_c[0], 0.0)
        npz_dist_adv_bilat[:, g0:g1, :] = np.where(r_m2, dyn.dist_adv, 0.0)
        npz_neg_fb_bilat[:, g0:g1, :] = np.where(r_m2, dyn.neg_feedback, 0.0)
        npz_vel_sign_pos[g0:g1] = dyn.vel_sign[0]

        obs_cursor = g1

        # Slice decision rows into interleaved bilateral rows: [2*i] = +1, [2*i+1] = -1
        dpos = seg.decision_positions
        nd = int(dpos.shape[0])
        if nd > 0:
            emitted_bar_ids.extend(seg.decision_bar_ids)
            b0 = 2 * dec_cursor
            b1 = 2 * (dec_cursor + nd)
            ev = slice(b0, b1, 2)
            od = slice(b0 + 1, b1, 2)

            r_dec = dyn.ready[dpos]
            dec_ready[ev] = r_dec
            dec_ready[od] = r_dec

            dec_act_imp[ev] = dyn.act_imp[0, dpos]
            dec_act_imp[od] = dyn.act_imp[1, dpos]
            dec_drop_imp[ev] = dyn.drop_imp[0, dpos]
            dec_drop_imp[od] = dyn.drop_imp[1, dpos]
            dec_slope_ref[ev] = dyn.slope[0, dpos]
            dec_slope_ref[od] = dyn.slope[1, dpos]
            dec_dist_c[ev] = dyn.dist_c[0, dpos]
            dec_dist_c[od] = dyn.dist_c[1, dpos]
            dec_dist_adv[ev] = dyn.dist_adv[0, dpos]
            dec_dist_adv[od] = dyn.dist_adv[1, dpos]
            dec_vel_streak[ev] = dyn.vel_streak[0, dpos]
            dec_vel_streak[od] = dyn.vel_streak[1, dpos]
            dec_last_turn_up[ev] = dyn.last_turn_up_obs_idx[0, dpos]
            dec_last_turn_up[od] = dyn.last_turn_up_obs_idx[1, dpos]
            dec_laminar[ev] = dyn.laminar_never_weak[0, dpos]
            dec_laminar[od] = dyn.laminar_never_weak[1, dpos]
            dec_neg_fb[ev] = dyn.neg_feedback[0, dpos]
            dec_neg_fb[od] = dyn.neg_feedback[1, dpos]
            dec_deduct_tw_k3[ev] = dyn.deduct_tw_k3[0, dpos]
            dec_deduct_tw_k3[od] = dyn.deduct_tw_k3[1, dpos]

            dec_cursor += nd

    assert obs_cursor == n_obs
    assert dec_cursor == n_dec

    # Verify exact deterministic bar_index order alignment
    bi_bar_ids = bar_index_table["bar_id"].to_pylist()
    if emitted_bar_ids != bi_bar_ids:
        raise RuntimeError("S1_BAR_INDEX_ORDER_MISMATCH")

    del observed_table
    gc.collect()

    # Phase A: Build & persist 117-column ma11_line_dynamics_v2.parquet, then free decision buffers
    col_specs = ma11_table_col_specs()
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

    for p_idx, p in enumerate(MA_PERIODS_11):
        r_col = dec_ready[:, p_idx]
        pa_arrays.append(pa.array(r_col, type=pa.bool_()))
        pa_arrays.append(_float_array_with_nan_nulls(dec_act_imp[:, p_idx]))
        pa_arrays.append(_float_array_with_nan_nulls(dec_drop_imp[:, p_idx]))
        pa_arrays.append(_float_array_with_nan_nulls(dec_dist_c[:, p_idx]))
        pa_arrays.append(_float_array_with_nan_nulls(dec_dist_adv[:, p_idx]))
        pa_arrays.append(_int32_array_with_mask(dec_vel_streak[:, p_idx], r_col))
        pa_arrays.append(pa.array(dec_last_turn_up[:, p_idx], type=pa.int32()))
        pa_arrays.append(pa.array(dec_laminar[:, p_idx], type=pa.bool_()))
        pa_arrays.append(_float_array_with_nan_nulls(dec_neg_fb[:, p_idx]))

    for k3_idx, p in enumerate(MA11_DEDUCT_K3_PERIODS_7):
        pa_arrays.append(_float_array_with_nan_nulls(dec_deduct_tw_k3[:, k3_idx]))

    pa_schema = pa.schema([pa.field(c, _pa_dtype(dt_tag), nullable=True) for c, dt_tag in col_specs])
    out_table = pa.Table.from_arrays(pa_arrays, schema=pa_schema)
    assert out_table.num_rows == EXPECTED_BILATERAL_ROWS
    assert out_table.num_columns == 117

    with open(parquet_path, "wb") as pq_fh:
        pq.write_table(out_table, pq_fh, compression="zstd", compression_level=3, use_dictionary=True)
    parquet_bytes = int(parquet_path.stat().st_size)

    del out_table, pa_arrays, bar_index_table, dec_ready, dec_act_imp, dec_drop_imp, dec_dist_c, dec_dist_adv
    del dec_vel_streak, dec_last_turn_up, dec_laminar, dec_neg_fb, dec_deduct_tw_k3
    gc.collect()

    # Phase B: Compute within-block causal prefix sums & persist ma11_local_kinematics_cum_v2.npz
    block_offsets_arr = np.asarray(block_offsets_list, dtype=np.int64)
    npz_cum_ready = np.zeros((n_obs, n_p), dtype=np.int32)
    npz_cum_act_pos = np.zeros((n_obs, n_p), dtype=np.float64)
    npz_cum_drop_pos = np.zeros((n_obs, n_p), dtype=np.float64)
    npz_cum_slope_pos = np.zeros((n_obs, n_p), dtype=np.float64)
    npz_cum_abs_slope = np.zeros((n_obs, n_p), dtype=np.float64)
    npz_cum_dist_c_pos = np.zeros((n_obs, n_p), dtype=np.float64)
    npz_cum_dist_adv_bilat = np.zeros((2, n_obs, n_p), dtype=np.float64)
    npz_cum_dist_adv_breach_bilat = np.zeros((2, n_obs, n_p), dtype=np.float64)
    npz_cum_neg_fb_bilat = np.zeros((2, n_obs, n_p), dtype=np.float64)
    npz_cum_vel_pos_bilat = np.zeros((2, n_obs, n_p), dtype=np.int32)
    npz_cum_vel_neg_bilat = np.zeros((2, n_obs, n_p), dtype=np.int32)

    for b_i in range(block_counter):
        bs = int(block_offsets_arr[b_i])
        be = int(block_offsets_arr[b_i + 1])
        r_blk = npz_ready_mask[bs:be]
        np.cumsum(r_blk.astype(np.int32), axis=0, out=npz_cum_ready[bs:be])
        np.cumsum(npz_act_imp_pos[bs:be], axis=0, out=npz_cum_act_pos[bs:be])
        np.cumsum(npz_drop_imp_pos[bs:be], axis=0, out=npz_cum_drop_pos[bs:be])
        np.cumsum(npz_slope_pos[bs:be], axis=0, out=npz_cum_slope_pos[bs:be])
        np.cumsum(np.abs(npz_slope_pos[bs:be]), axis=0, out=npz_cum_abs_slope[bs:be])
        np.cumsum(npz_dist_c_pos[bs:be], axis=0, out=npz_cum_dist_c_pos[bs:be])
        np.cumsum(npz_dist_adv_bilat[:, bs:be, :], axis=1, out=npz_cum_dist_adv_bilat[:, bs:be, :])
        np.cumsum(np.maximum(0.0, -npz_dist_adv_bilat[:, bs:be, :]), axis=1, out=npz_cum_dist_adv_breach_bilat[:, bs:be, :])
        np.cumsum(npz_neg_fb_bilat[:, bs:be, :], axis=1, out=npz_cum_neg_fb_bilat[:, bs:be, :])

        vs_pos_blk = npz_vel_sign_pos[bs:be]
        np.cumsum((r_blk & (vs_pos_blk > 0)).astype(np.int32), axis=0, out=npz_cum_vel_pos_bilat[0, bs:be, :])
        np.cumsum((r_blk & (vs_pos_blk < 0)).astype(np.int32), axis=0, out=npz_cum_vel_pos_bilat[1, bs:be, :])
        np.cumsum((r_blk & (vs_pos_blk < 0)).astype(np.int32), axis=0, out=npz_cum_vel_neg_bilat[0, bs:be, :])
        np.cumsum((r_blk & (vs_pos_blk > 0)).astype(np.int32), axis=0, out=npz_cum_vel_neg_bilat[1, bs:be, :])

    # Verify .npz finiteness (zero NaN, zero Inf across all local kinematics & prefix-sum arrays & ready safe_atr60)
    npz_float_arrays = {
        "act_imp_pos": npz_act_imp_pos,
        "drop_imp_pos": npz_drop_imp_pos,
        "slope_pos": npz_slope_pos,
        "dist_c_pos": npz_dist_c_pos,
        "dist_adv_bilat": npz_dist_adv_bilat,
        "neg_feedback_bilat": npz_neg_fb_bilat,
        "cum_act_imp_pos": npz_cum_act_pos,
        "cum_drop_imp_pos": npz_cum_drop_pos,
        "cum_slope_pos": npz_cum_slope_pos,
        "cum_abs_slope": npz_cum_abs_slope,
        "cum_dist_c_pos": npz_cum_dist_c_pos,
        "cum_dist_adv_bilat": npz_cum_dist_adv_bilat,
        "cum_dist_adv_breach_bilat": npz_cum_dist_adv_breach_bilat,
        "cum_neg_feedback_bilat": npz_cum_neg_fb_bilat,
    }
    npz_nan_total = 0
    npz_inf_total = 0
    for arr_v in npz_float_arrays.values():
        npz_nan_total += int(np.sum(np.isnan(arr_v)))
        npz_inf_total += int(np.sum(np.isinf(arr_v)))
    ready_a60 = obs_safe_atr60_int[obs_streak_valid >= 61]
    npz_nan_total += int(np.sum(np.isnan(ready_a60)))
    npz_inf_total += int(np.sum(np.isinf(ready_a60)))
    if npz_nan_total != 0 or npz_inf_total != 0 or bool(np.any(ready_a60 <= 0.0)):
        raise RuntimeError(f"S1_NPZ_NON_FINITE:nan={npz_nan_total},inf={npz_inf_total}")

    npz_payload: Dict[str, Any] = {
        "ma_periods": np.asarray(MA_PERIODS_11, dtype=np.int32),
        "directions": np.asarray(DIRECTIONS_2, dtype=np.int8),
        "segment_ids": np.asarray(seg_ids_list, dtype="U64"),
        "segment_d10_seq": np.asarray(seg_d10_seqs, dtype=np.int64),
        "segment_offsets": seg_offsets,
        "segment_tick_int": np.asarray(seg_tick_ints, dtype=np.int64),
        "block_offsets": block_offsets_arr,
        "obs_segment_idx": obs_segment_idx,
        "obs_bar_idx_in_segment": obs_bar_idx_in_segment,
        "obs_run_id": obs_run_id,
        "obs_block_start": obs_block_start,
        "obs_streak_valid": obs_streak_valid,
        "obs_close_ts": obs_close_ts,
        "obs_decision_eligible": obs_decision_eligible,
        "obs_open_int": obs_open_int,
        "obs_high_int": obs_high_int,
        "obs_low_int": obs_low_int,
        "obs_close_int": obs_close_int,
        "obs_atr14_int": obs_atr14_int,
        "obs_atr60_int": obs_atr60_int,
        "obs_safe_atr60_int": obs_safe_atr60_int,
        "obs_is_zero_atr60": obs_is_zero_atr60,
        "ready_mask": npz_ready_mask,
        "vel_sign_pos": npz_vel_sign_pos,
        "cum_ready_count": npz_cum_ready,
        "cum_vel_pos_count_bilat": npz_cum_vel_pos_bilat,
        "cum_vel_neg_count_bilat": npz_cum_vel_neg_bilat,
    }
    npz_payload.update(npz_float_arrays)
    npz_key_count = len(npz_payload)
    with open(npz_path, "wb") as npz_fh:
        np.savez(npz_fh, **npz_payload)
    npz_bytes = int(npz_path.stat().st_size)

    obs_zero_atr60_total = int(np.sum(obs_is_zero_atr60))
    obs_ready_slots_total = int(np.sum(npz_ready_mask))
    del npz_payload, npz_float_arrays
    del npz_ready_mask, npz_act_imp_pos, npz_drop_imp_pos, npz_slope_pos, npz_dist_c_pos
    del npz_dist_adv_bilat, npz_neg_fb_bilat, npz_vel_sign_pos
    del npz_cum_ready, npz_cum_act_pos, npz_cum_drop_pos, npz_cum_slope_pos, npz_cum_abs_slope
    del npz_cum_dist_c_pos, npz_cum_dist_adv_bilat, npz_cum_dist_adv_breach_bilat
    del npz_cum_neg_fb_bilat, npz_cum_vel_pos_bilat, npz_cum_vel_neg_bilat
    gc.collect()

    # Read back persisted Parquet table via firewall for Gate 1, Gate 3, and upstream cross-checks
    persisted = _read_table(parquet_path, [c for c, _ in col_specs], firewall)
    if persisted.num_rows != EXPECTED_BILATERAL_ROWS or persisted.num_columns != 117:
        raise RuntimeError(f"S1_PARQUET_SHAPE_MISMATCH:{persisted.num_rows}x{persisted.num_columns}")

    # Verify primary key uniqueness (symbol, contract_id, bar_idx_in_segment, direction)
    pk_sym = persisted["symbol"].to_pylist()
    pk_cid = persisted["contract_id"].to_pylist()
    pk_bidx = persisted["bar_idx_in_segment"].to_pylist()
    pk_dir = persisted["direction"].to_pylist()
    pk_unique = len(set(zip(pk_sym, pk_cid, pk_bidx, pk_dir)))
    if pk_unique != EXPECTED_BILATERAL_ROWS:
        raise RuntimeError(f"S1_DUPLICATE_PRIMARY_KEY:{pk_unique}!={EXPECTED_BILATERAL_ROWS}")
    max_cts = int(np.max(persisted["close_ts"].to_numpy(zero_copy_only=False)))
    if max_cts >= PRE20_CUTOFF_TS:
        raise RuntimeError(f"S1_PRE20_VIOLATION:{max_cts}")

    # -----------------------------------------------------------------------
    # Acceptance Gate 1: 11-MA Active-Drop Slope Identity <= 1e-13 (0 violations)
    # -----------------------------------------------------------------------
    gate1_per_ma: Dict[str, Dict[str, Any]] = {}
    gate1_total_slots = 0
    gate1_total_violations = 0
    gate1_max_err = 0.0

    for p_idx, p in enumerate(MA_PERIODS_11):
        r_arr = persisted[f"ma{p}_ready"].to_numpy(zero_copy_only=False).astype(bool)
        act_arr = persisted[f"ma{p}_act_imp_atr60"].to_numpy(zero_copy_only=False).astype(np.float64)
        drop_arr = persisted[f"ma{p}_drop_imp_atr60"].to_numpy(zero_copy_only=False).astype(np.float64)
        slp_arr = dec_slope_ref[:, p_idx]

        diff = np.abs(slp_arr[r_arr] - (act_arr[r_arr] - drop_arr[r_arr]))
        n_r = int(diff.shape[0])
        n_viol = int(np.sum((~np.isfinite(diff)) | (diff > GATE1_IDENTITY_TOL)))
        m_err = float(np.max(diff)) if n_r > 0 else 0.0

        gate1_total_slots += n_r
        gate1_total_violations += n_viol
        gate1_max_err = max(gate1_max_err, m_err)
        gate1_per_ma[f"ma{p}"] = {
            "ready_slots": n_r,
            "max_abs_error": m_err,
            "violation_count": n_viol,
            "passed": n_viol == 0 and m_err <= GATE1_IDENTITY_TOL,
        }

    gate1_report = {
        "tolerance": GATE1_IDENTITY_TOL,
        "total_ready_slots_checked": gate1_total_slots,
        "violation_count": gate1_total_violations,
        "overall_max_abs_error": gate1_max_err,
        "per_ma": gate1_per_ma,
        "passed": gate1_total_violations == 0 and gate1_max_err <= GATE1_IDENTITY_TOL,
    }
    del dec_slope_ref

    # -----------------------------------------------------------------------
    # Acceptance Gate 3: Zero-Amplitude & Finiteness (Ready NaN==0, Inf==0, Unready Null==exact)
    # -----------------------------------------------------------------------
    gate3_ready_nan = 0
    gate3_ready_inf = 0
    gate3_ready_null = 0
    gate3_unready_nonnull_numeric = 0
    gate3_ready_slots_checked = 0

    float_suffixes = ("act_imp_atr60", "drop_imp_atr60", "dist_c_atr60", "dist_adv_atr60", "neg_feedback")
    for p in MA_PERIODS_11:
        r_col_pa = persisted[f"ma{p}_ready"]
        if r_col_pa.null_count != 0:
            raise RuntimeError(f"S1_READY_COL_HAS_NULL:ma{p}_ready")
        r_arr = r_col_pa.to_numpy(zero_copy_only=False).astype(bool)
        n_r = int(np.sum(r_arr))
        gate3_ready_slots_checked += n_r

        # Check all float64 columns for this MA
        fcols = [f"ma{p}_{sfx}" for sfx in float_suffixes]
        if p in _DEDUCT_K3_SET:
            fcols.append(f"ma{p}_deduct_tw_k3")
        for fc in fcols:
            pa_c = persisted[fc]
            null_mask = pa_c.is_null().to_numpy(zero_copy_only=False).astype(bool)
            vals = pa_c.to_numpy(zero_copy_only=False).astype(np.float64)
            gate3_ready_null += int(np.sum(null_mask[r_arr]))
            gate3_ready_nan += int(np.sum(np.isnan(vals[r_arr])))
            gate3_ready_inf += int(np.sum(np.isinf(vals[r_arr])))
            gate3_unready_nonnull_numeric += int(np.sum(~null_mask[~r_arr]))

        # Check vel_streak int32 null semantics (non-null on ready, null on unready)
        vs_pa = persisted[f"ma{p}_vel_streak"]
        vs_null = vs_pa.is_null().to_numpy(zero_copy_only=False).astype(bool)
        gate3_ready_null += int(np.sum(vs_null[r_arr]))
        gate3_unready_nonnull_numeric += int(np.sum(~vs_null[~r_arr]))

        # Check last_turn_up_obs_idx (int32 non-null, -1 on unready) and laminar_never_weak (bool non-null, False on unready)
        tu_pa = persisted[f"ma{p}_last_turn_up_obs_idx"]
        lm_pa = persisted[f"ma{p}_laminar_never_weak"]
        if tu_pa.null_count != 0 or lm_pa.null_count != 0:
            raise RuntimeError(f"S1_INDEX_OR_BOOL_NULL:ma{p}")
        tu_arr = tu_pa.to_numpy(zero_copy_only=False)
        lm_arr = lm_pa.to_numpy(zero_copy_only=False).astype(bool)
        if np.any(tu_arr[~r_arr] != -1) or np.any(lm_arr[~r_arr]):
            raise RuntimeError(f"S1_UNREADY_SENTINEL_VIOLATION:ma{p}")

    gate3_report = {
        "parquet_ready_slots_checked": gate3_ready_slots_checked,
        "parquet_ready_null_count": gate3_ready_null,
        "parquet_ready_nan_count": gate3_ready_nan,
        "parquet_ready_inf_count": gate3_ready_inf,
        "parquet_unready_nonnull_numeric_count": gate3_unready_nonnull_numeric,
        "npz_observed_ready_slots": obs_ready_slots_total,
        "npz_observed_zero_atr60_bars_floored": obs_zero_atr60_total,
        "npz_nan_count": npz_nan_total,
        "npz_inf_count": npz_inf_total,
        "passed": (
            gate3_ready_null == 0
            and gate3_ready_nan == 0
            and gate3_ready_inf == 0
            and gate3_unready_nonnull_numeric == 0
            and npz_nan_total == 0
            and npz_inf_total == 0
        ),
    }

    # -----------------------------------------------------------------------
    # Upstream Cross-Check: dist_c (+1), dist_adv (+1), deduct_tw_k3 (+1/-1) vs EXT_V1
    # -----------------------------------------------------------------------
    fm_cols = (
        ["bar_id"]
        + [f"dist_close_ma{p}_atr60" for p in MA_PERIODS_11]
        + [f"dist_adverse_ma{p}_atr60" for p in MA_PERIODS_11]
    )
    fm_table = _read_table(repo_root / UPSTREAM_PATHS["fluid_micro_derived_v1"], fm_cols, firewall)
    bar_id_to_bi = {bid: i for i, bid in enumerate(bi_bar_ids)}
    fm_perm = np.empty(n_dec, dtype=np.int64)
    for ti, bid in enumerate(fm_table["bar_id"].to_pylist()):
        fm_perm[bar_id_to_bi[bid]] = ti

    up_dist_c_max_err = 0.0
    up_dist_adv_max_err = 0.0
    for p in MA_PERIODS_11:
        r_pos = persisted[f"ma{p}_ready"].to_numpy(zero_copy_only=False)[0::2].astype(bool)
        dc_pos = persisted[f"ma{p}_dist_c_atr60"].to_numpy(zero_copy_only=False)[0::2].astype(np.float64)
        da_pos = persisted[f"ma{p}_dist_adv_atr60"].to_numpy(zero_copy_only=False)[0::2].astype(np.float64)
        fm_dc = fm_table[f"dist_close_ma{p}_atr60"].to_numpy(zero_copy_only=False).astype(np.float64)[fm_perm]
        fm_da = fm_table[f"dist_adverse_ma{p}_atr60"].to_numpy(zero_copy_only=False).astype(np.float64)[fm_perm]
        up_dist_c_max_err = max(up_dist_c_max_err, float(np.max(np.abs(dc_pos[r_pos] - fm_dc[r_pos]))))
        up_dist_adv_max_err = max(up_dist_adv_max_err, float(np.max(np.abs(da_pos[r_pos] - fm_da[r_pos]))))
    del fm_table, fm_perm

    md_cols = ["bar_id"] + [f"deduct_threshold_atr60_ma{p}_k3" for p in MA11_DEDUCT_K3_PERIODS_7]
    md_table = _read_table(repo_root / UPSTREAM_PATHS["ma_deduction_projection_v1"], md_cols, firewall)
    md_perm = np.empty(n_dec, dtype=np.int64)
    for ti, bid in enumerate(md_table["bar_id"].to_pylist()):
        md_perm[bar_id_to_bi[bid]] = ti

    up_deduct_max_err = 0.0
    for p in MA11_DEDUCT_K3_PERIODS_7:
        r_pos = persisted[f"ma{p}_ready"].to_numpy(zero_copy_only=False)[0::2].astype(bool)
        tw_pos = persisted[f"ma{p}_deduct_tw_k3"].to_numpy(zero_copy_only=False)[0::2].astype(np.float64)
        tw_neg = persisted[f"ma{p}_deduct_tw_k3"].to_numpy(zero_copy_only=False)[1::2].astype(np.float64)
        up_th = md_table[f"deduct_threshold_atr60_ma{p}_k3"].to_numpy(zero_copy_only=False).astype(np.float64)[md_perm]
        up_deduct_max_err = max(
            up_deduct_max_err,
            float(np.max(np.abs(tw_pos[r_pos] - (-up_th[r_pos])))),
            float(np.max(np.abs(tw_neg[r_pos] - up_th[r_pos]))),
        )
    # Spot-check get_deduct_tailwind helper agreement
    spot_row = {f"deduct_threshold_atr60_ma{p}_k3": float(md_table[f"deduct_threshold_atr60_ma{p}_k3"][int(md_perm[500])].as_py()) for p in MA11_DEDUCT_K3_PERIODS_7}
    for p in MA11_DEDUCT_K3_PERIODS_7:
        assert abs(get_deduct_tailwind(spot_row, p, 3, 1) - float(persisted[f"ma{p}_deduct_tw_k3"][2 * 500].as_py())) <= FLOAT_ABS_TOL
        assert abs(get_deduct_tailwind(spot_row, p, 3, -1) - float(persisted[f"ma{p}_deduct_tw_k3"][2 * 500 + 1].as_py())) <= FLOAT_ABS_TOL
    del md_table, md_perm, persisted
    gc.collect()

    upstream_reconcile = {
        "dist_c_plus1_vs_fluid_micro_max_err": up_dist_c_max_err,
        "dist_adv_plus1_vs_fluid_micro_max_err": up_dist_adv_max_err,
        "deduct_tw_k3_bilat_vs_ma_deduction_max_err": up_deduct_max_err,
        "passed": (
            up_dist_c_max_err <= FLOAT_ABS_TOL
            and up_dist_adv_max_err <= FLOAT_ABS_TOL
            and up_deduct_max_err <= FLOAT_ABS_TOL
        ),
    }

    # -----------------------------------------------------------------------
    # Acceptance Gate 2: Bilateral Short Nonlinearity & Exact Price-Flip Mirror Gate (>= 10 real segments)
    # -----------------------------------------------------------------------
    # Select 12 real segments spanning all 9 symbols (including segments with net downtrends & gap_break)
    selected_mirror_segs: List[SegmentStreamData] = []
    seen_syms: set[str] = set()
    # First pick at least 1 segment per symbol (preferring net downtrend segments where available)
    segs_by_sym: Dict[str, List[SegmentStreamData]] = {}
    for seg in all_segments:
        segs_by_sym.setdefault(seg.symbol, []).append(seg)
    for sym in sorted(segs_by_sym.keys()):
        cands = segs_by_sym[sym]
        # Prefer segment with negative net close change and >= 650 bars so all 11 MAs including MA600 are ready
        cands_sorted = sorted(
            cands,
            key=lambda s: (
                0 if (s.n_observed >= 650 and int(s.close_int[-1]) < int(s.close_int[0])) else 1,
                -s.n_observed,
            ),
        )
        selected_mirror_segs.append(cands_sorted[0])
        seen_syms.add(sym)
    # Add 3 more real segments (including the segment with gap_break == True) to reach 12 segments (>= 10)
    picked_ids = {s.segment_id for s in selected_mirror_segs}
    for seg in all_segments:
        if seg.segment_id not in picked_ids and bool(np.any(seg.gap_break)):
            selected_mirror_segs.append(seg)
            picked_ids.add(seg.segment_id)
    for seg in sorted(all_segments, key=lambda s: int(s.close_int[-1]) - int(s.close_int[0])):
        if len(selected_mirror_segs) >= 12:
            break
        if seg.segment_id not in picked_ids and seg.n_observed >= 700:
            selected_mirror_segs.append(seg)
            picked_ids.add(seg.segment_id)

    mirror_cont_max_err = 0.0
    mirror_null_mismatches = 0
    mirror_int_mismatches = 0
    mirror_bool_mismatches = 0
    mirror_rows_checked = 0
    downtrend_short_pos_streak_bars = 0
    downtrend_short_max_vel_streak = 0
    short_dist_adv_high_max_err = 0.0
    short_dist_adv_differs_from_low_bars = 0
    short_dist_adv_le_dist_c_violations = 0
    downtrend_segments_checked = 0

    for seg in selected_mirror_segs:
        orig_dyn = compute_segment_ma11_dynamics(seg)
        flipped_seg = flip_segment_prices(seg)
        flip_dyn = compute_segment_ma11_dynamics(flipped_seg)

        dpos = seg.decision_positions
        mirror_rows_checked += int(dpos.shape[0])

        # Compare original direction=-1 (index 1) vs flipped direction=+1 (index 0) on ALL columns
        r_orig = orig_dyn.ready[dpos]
        r_flip = flip_dyn.ready[dpos]
        mirror_bool_mismatches += int(np.sum(r_orig != r_flip))
        mirror_bool_mismatches += int(
            np.sum(orig_dyn.laminar_never_weak[1, dpos] != flip_dyn.laminar_never_weak[0, dpos])
        )
        mirror_int_mismatches += int(
            np.sum(orig_dyn.vel_streak[1, dpos][r_orig] != flip_dyn.vel_streak[0, dpos][r_flip])
        )
        mirror_int_mismatches += int(
            np.sum(orig_dyn.last_turn_up_obs_idx[1, dpos] != flip_dyn.last_turn_up_obs_idx[0, dpos])
        )

        for orig_arr, flip_arr in (
            (orig_dyn.act_imp[1, dpos], flip_dyn.act_imp[0, dpos]),
            (orig_dyn.drop_imp[1, dpos], flip_dyn.drop_imp[0, dpos]),
            (orig_dyn.dist_c[1, dpos], flip_dyn.dist_c[0, dpos]),
            (orig_dyn.dist_adv[1, dpos], flip_dyn.dist_adv[0, dpos]),
            (orig_dyn.neg_feedback[1, dpos], flip_dyn.neg_feedback[0, dpos]),
            (orig_dyn.deduct_tw_k3[1, dpos], flip_dyn.deduct_tw_k3[0, dpos]),
        ):
            o_nan = np.isnan(orig_arr)
            f_nan = np.isnan(flip_arr)
            mirror_null_mismatches += int(np.sum(o_nan != f_nan))
            valid_both = (~o_nan) & (~f_nan)
            if np.any(valid_both):
                mirror_cont_max_err = max(
                    mirror_cont_max_err,
                    float(np.max(np.abs(orig_arr[valid_both] - flip_arr[valid_both]))),
                )

        # Verify real downtrend short semantics: vel_streak > 0 and dist_adv uses High (NOT Low)
        if int(seg.close_int[-1]) < int(seg.close_int[0]):
            downtrend_segments_checked += 1
            vs_short = orig_dyn.vel_streak[1, dpos]
            downtrend_short_pos_streak_bars += int(np.sum(r_orig & (vs_short > 0)))
            if np.any(r_orig):
                downtrend_short_max_vel_streak = max(
                    downtrend_short_max_vel_streak,
                    int(np.max(vs_short[r_orig])),
                )

            # Check dist_adv uses High on short rows & dist_adv <= dist_c
            da_short = orig_dyn.dist_adv[1, dpos]
            dc_short = orig_dyn.dist_c[1, dpos]
            short_dist_adv_le_dist_c_violations += int(np.sum(da_short[r_orig] > dc_short[r_orig] + 1e-15))

            # Independent check for MA20 on this downtrend segment
            p_chk = 20
            p_chk_idx = MA_PERIODS_11.index(p_chk)
            for rs, re in seg.valid_runs:
                if re - rs <= 60:
                    continue
                c_run = seg.close_int[rs:re]
                pref_c = np.empty(re - rs + 1, dtype=np.int64)
                pref_c[0] = 0
                np.cumsum(c_run, out=pref_c[1:])
                for loc_j in range(60, re - rs):
                    g_pos = rs + loc_j
                    if not seg.decision_eligible[g_pos]:
                        continue
                    ma20_sum = int(pref_c[loc_j + 1] - pref_c[loc_j + 1 - p_chk])
                    a_val = float(seg.safe_atr60_int[g_pos])
                    exp_high = float(-(p_chk * int(seg.high_int[g_pos]) - ma20_sum)) / (float(p_chk) * a_val)
                    exp_low = float(-(p_chk * int(seg.low_int[g_pos]) - ma20_sum)) / (float(p_chk) * a_val)
                    got_da = float(orig_dyn.dist_adv[1, g_pos, p_chk_idx])
                    short_dist_adv_high_max_err = max(short_dist_adv_high_max_err, abs(got_da - exp_high))
                    if int(seg.high_int[g_pos]) > int(seg.low_int[g_pos]) and abs(got_da - exp_low) > 1e-12:
                        short_dist_adv_differs_from_low_bars += 1

    gate2_report = {
        "segments_tested_count": len(selected_mirror_segs),
        "min_segments_required": GATE2_MIN_SEGMENTS,
        "symbols_covered_count": len(seen_syms),
        "segment_ids_tested": [s.segment_id for s in selected_mirror_segs],
        "decision_bars_mirrored": mirror_rows_checked,
        "continuous_max_abs_error": mirror_cont_max_err,
        "continuous_tolerance": GATE2_MIRROR_TOL,
        "null_mismatch_count": mirror_null_mismatches,
        "int_mismatch_count": mirror_int_mismatches,
        "bool_mismatch_count": mirror_bool_mismatches,
        "downtrend_short_check": {
            "downtrend_segments_checked": downtrend_segments_checked,
            "short_positive_vel_streak_slots": downtrend_short_pos_streak_bars,
            "short_max_vel_streak": downtrend_short_max_vel_streak,
            "short_dist_adv_vs_high_max_err": short_dist_adv_high_max_err,
            "short_dist_adv_strictly_differs_from_low_bars": short_dist_adv_differs_from_low_bars,
            "short_dist_adv_le_dist_c_violations": short_dist_adv_le_dist_c_violations,
        },
        "passed": (
            len(selected_mirror_segs) >= GATE2_MIN_SEGMENTS
            and mirror_cont_max_err <= GATE2_MIRROR_TOL
            and mirror_null_mismatches == 0
            and mirror_int_mismatches == 0
            and mirror_bool_mismatches == 0
            and downtrend_segments_checked > 0
            and downtrend_short_pos_streak_bars > 0
            and downtrend_short_max_vel_streak > 0
            and short_dist_adv_high_max_err <= GATE2_MIRROR_TOL
            and short_dist_adv_differs_from_low_bars > 0
            and short_dist_adv_le_dist_c_violations == 0
        ),
    }

    # -----------------------------------------------------------------------
    # Acceptance Gate 4: Causal Prefix Tampering Zero-Diff (30 cutoffs)
    # -----------------------------------------------------------------------
    # Select 30 deterministic cutoffs across segments with enough future bars to tamper
    eligible_segs_for_g4 = [s for s in all_segments if s.n_observed >= 200]
    step_s = max(1, len(eligible_segs_for_g4) // GATE4_NUM_CUTOFFS)
    g4_segs = eligible_segs_for_g4[::step_s][:GATE4_NUM_CUTOFFS]
    assert len(g4_segs) == GATE4_NUM_CUTOFFS

    g4_bilat_max_err = 0.0
    g4_npz_max_err = 0.0
    g4_int_bool_null_mismatches = 0
    g4_cutoffs_detail: List[Dict[str, Any]] = []

    for c_i, seg in enumerate(g4_segs):
        # Pick deterministic cutoff t0 inside [70, n_observed - 25]
        frac = 0.25 + 0.55 * ((c_i % 6) / 5.0)
        t0 = max(70, min(seg.n_observed - 25, int(seg.n_observed * frac)))

        orig_dyn = compute_segment_ma11_dynamics(seg)
        orig_npz = compute_segment_local_npz_payload(seg, orig_dyn)

        # Aggressively tamper ALL bars strictly after t0 (tau > t0)
        o_tam = seg.open_int.copy()
        h_tam = seg.high_int.copy()
        l_tam = seg.low_int.copy()
        c_tam = seg.close_int.copy()

        fut_len = seg.n_observed - (t0 + 1)
        wave = ((np.arange(fut_len, dtype=np.int64) % 5) - 2) * 350000
        base_shift = (1 if (c_i % 2 == 0) else -1) * 500000
        # Keep tampered prices strictly positive and valid OHLC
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
        tam_npz = compute_segment_local_npz_payload(tam_seg, tam_dyn)

        # Prefix slice <= t0 (inclusive)
        pref = slice(0, t0 + 1)
        g4_int_bool_null_mismatches += int(np.sum(orig_dyn.ready[pref] != tam_dyn.ready[pref]))
        g4_int_bool_null_mismatches += int(np.sum(orig_dyn.vel_streak[:, pref, :] != tam_dyn.vel_streak[:, pref, :]))
        g4_int_bool_null_mismatches += int(
            np.sum(orig_dyn.last_turn_up_obs_idx[:, pref, :] != tam_dyn.last_turn_up_obs_idx[:, pref, :])
        )
        g4_int_bool_null_mismatches += int(
            np.sum(orig_dyn.laminar_never_weak[:, pref, :] != tam_dyn.laminar_never_weak[:, pref, :])
        )

        seg_bilat_err = 0.0
        for a0, a1 in (
            (orig_dyn.act_imp[:, pref, :], tam_dyn.act_imp[:, pref, :]),
            (orig_dyn.drop_imp[:, pref, :], tam_dyn.drop_imp[:, pref, :]),
            (orig_dyn.dist_c[:, pref, :], tam_dyn.dist_c[:, pref, :]),
            (orig_dyn.dist_adv[:, pref, :], tam_dyn.dist_adv[:, pref, :]),
            (orig_dyn.neg_feedback[:, pref, :], tam_dyn.neg_feedback[:, pref, :]),
            (orig_dyn.deduct_tw_k3[:, pref, :], tam_dyn.deduct_tw_k3[:, pref, :]),
        ):
            n0 = np.isnan(a0)
            n1 = np.isnan(a1)
            g4_int_bool_null_mismatches += int(np.sum(n0 != n1))
            vb = (~n0) & (~n1)
            if np.any(vb):
                seg_bilat_err = max(seg_bilat_err, float(np.max(np.abs(a0[vb] - a1[vb]))))
        g4_bilat_max_err = max(g4_bilat_max_err, seg_bilat_err)

        seg_npz_err = 0.0
        for key in orig_npz:
            o_v = orig_npz[key]
            t_v = tam_npz[key]
            if o_v.ndim == 2:
                o_s, t_s = o_v[pref, :], t_v[pref, :]
            else:
                o_s, t_s = o_v[:, pref, :], t_v[:, pref, :]
            if np.issubdtype(o_s.dtype, np.floating):
                seg_npz_err = max(seg_npz_err, float(np.max(np.abs(o_s - t_s))))
            else:
                g4_int_bool_null_mismatches += int(np.sum(o_s != t_s))
        g4_npz_max_err = max(g4_npz_max_err, seg_npz_err)

        g4_cutoffs_detail.append(
            {
                "segment_id": seg.segment_id,
                "t0_obs_idx": int(t0),
                "tampered_future_bars": int(fut_len),
                "bilat_prefix_max_abs_diff": seg_bilat_err,
                "npz_prefix_max_abs_diff": seg_npz_err,
            }
        )

    gate4_report = {
        "cutoffs_tested": len(g4_cutoffs_detail),
        "bilateral_prefix_max_abs_diff": g4_bilat_max_err,
        "npz_prefix_max_abs_diff": g4_npz_max_err,
        "int_bool_null_mismatch_count": g4_int_bool_null_mismatches,
        "passed": (
            len(g4_cutoffs_detail) == GATE4_NUM_CUTOFFS
            and g4_bilat_max_err == 0.0
            and g4_npz_max_err == 0.0
            and g4_int_bool_null_mismatches == 0
        ),
        "sample_cutoffs": g4_cutoffs_detail[:5],
    }

    all_passed = (
        gate1_report["passed"]
        and gate2_report["passed"]
        and gate3_report["passed"]
        and gate4_report["passed"]
        and upstream_reconcile["passed"]
    )

    return {
        "outputs": {
            "parquet_rel_path": f"private_local/ext_v2_tables/{PARQUET_FILENAME}",
            "parquet_rows": EXPECTED_BILATERAL_ROWS,
            "parquet_columns": 117,
            "parquet_unique_primary_keys": pk_unique,
            "parquet_size_bytes": parquet_bytes,
            "parquet_max_close_ts": max_cts,
            "npz_rel_path": f"private_local/ext_v2_tables/{NPZ_FILENAME}",
            "npz_observed_bars": EXPECTED_OBSERVED_BARS,
            "npz_segments": EXPECTED_SEGMENTS,
            "npz_continuous_blocks": block_counter,
            "npz_array_count": npz_key_count,
            "npz_size_bytes": npz_bytes,
        },
        "gate1_slope_active_drop_identity": gate1_report,
        "gate2_bilateral_mirror_and_short_nonlinearity": gate2_report,
        "gate3_zero_amplitude_and_finiteness": gate3_report,
        "gate4_causal_prefix_tampering_zero_diff": gate4_report,
        "upstream_ext_v1_cross_check": upstream_reconcile,
        "all_passed": all_passed,
    }
