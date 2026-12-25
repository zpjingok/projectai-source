"""Stage 3: Variable-K (K in 2..11) parametric MA cascade & elastic phase-warp engine.

Work order: D13-FSM-EXT-V2-01 (V1.1), Stage 3 ONLY.
Zero modifications to Stage 0/1/2 code or persisted files.
Exposes:
- CascadeFoundationWorkspace (selective column/key loading, <= 450 MB resident memory delta)
- eval_ma_cascade(ws, periods, direction) -> Dict[str, np.ndarray]
- extract_phase_warp_tensor(ws, periods, direction, anchor_override=None) -> Dict[str, np.ndarray]
- enumerate_coherent_ma_tuples(k_min=2, k_max=6, min_ratio=1.20, max_ratio=3.6, max_period=168)
- run_stage3_audit(...) -> Dict[str, Any] (Gates 1, 2, 3, 4)
"""

from __future__ import annotations

import gc
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pyarrow.parquet as pq

from .binding_v2 import (
    ALL_MA_PAIRS_55,
    CARD_ROOT,
    EXPECTED_DECISION_BARS,
    EXPECTED_OBSERVED_BARS,
    FLOAT_ABS_TOL,
    MA_PERIODS_11,
    REPO_ROOT,
    UPSTREAM_PATHS,
    RuntimeInputFirewall,
)
from .ma11_line_dynamics_v2 import (
    DIRECTIONS_2,
    NPZ_FILENAME as S1_NPZ_FILENAME,
    PARQUET_FILENAME as S1_PARQUET_FILENAME,
    compute_segment_local_npz_payload,
    compute_segment_ma11_dynamics,
    flip_segment_prices,
)
from .pair55_and_adj10_v2 import (
    PAIR55_NPZ_FILENAME as S2_NPZ_FILENAME,
    compute_pair_turn_conduction,
    compute_segment_pair55_clocks,
)
from .segment_stream_loader import (
    SegmentStreamData,
    compute_segment_stream,
    iter_aligned_segments,
)

# ---------------------------------------------------------------------------
# Stage 3 Frozen Constants & Mappings
# ---------------------------------------------------------------------------

_MA_TO_IDX: Dict[int, int] = {p: i for i, p in enumerate(MA_PERIODS_11)}
_PAIR55_TO_IDX: Dict[Tuple[int, int], int] = {pair: i for i, pair in enumerate(ALL_MA_PAIRS_55)}

S1_NPZ_REQUIRED_KEYS_22: Tuple[str, ...] = (
    "ma_periods",
    "block_offsets",
    "obs_run_id",
    "obs_block_start",
    "obs_streak_valid",
    "obs_decision_eligible",
    "obs_high_int",
    "obs_low_int",
    "obs_close_int",
    "obs_atr14_int",
    "obs_safe_atr60_int",
    "ready_mask",
    "cum_ready_count",
    "act_imp_pos",
    "slope_pos",
    "cum_slope_pos",
    "dist_c_pos",
    "cum_dist_c_pos",
    "dist_adv_bilat",
    "cum_dist_adv_bilat",
    "neg_feedback_bilat",
    "cum_neg_feedback_bilat",
)

REQUIRED_COHERENT_TUPLES_8: Tuple[Tuple[int, ...], ...] = (
    (5, 10),
    (10, 20, 35),
    (5, 10, 20, 35),
    (10, 20, 35, 60),
    (20, 35, 50, 60),
    (10, 20, 35, 50, 60),
    (5, 10, 20, 35, 50, 60),
    (20, 35, 50, 60, 120, 168),
)

GATE1_K_SAMPLES_6: Tuple[Tuple[int, ...], ...] = (
    (5, 10),
    (10, 20, 35),
    (10, 20, 35, 60),
    (10, 20, 35, 50, 60),
    (5, 10, 20, 35, 50, 60),
    MA_PERIODS_11,
)

WORKSPACE_MAX_BYTES_MB: float = 450.0
S3_MAX_PEAK_RSS_MB: float = 950.0
EVAL_TARGET_MEAN_MS: float = 80.0
GATE2_MIN_COSINE_SIM: float = 0.94
GATE3_STD_RATIO_BOUNDS: Tuple[float, float] = (0.50, 2.00)
GATE4_FLOAT64_MIRROR_TOL: float = 1e-12
GATE4_FLOAT32_MIRROR_TOL: float = 1e-6
GATE4_MIN_SEGMENTS: int = 10
GATE4_NUM_CUTOFFS: int = 30

# Fast integer floor(log2(L)) lookup table for Sparse Table RMQ (up to L=4096)
_LOG2_LUT = np.zeros(4097, dtype=np.int32)
for _i in range(2, 4097):
    _LOG2_LUT[_i] = _LOG2_LUT[_i >> 1] + 1


# ---------------------------------------------------------------------------
# Workspace Container (Selective Projection Loader <= 450 MB)
# ---------------------------------------------------------------------------


@dataclass
class CascadeFoundationWorkspace:
    """Memory-lean foundation workspace for O(1) variable-K cascade & phase-warp evaluation."""

    # Observed-bar arrays (N_obs = 173,439 on full dataset)
    ma_periods: np.ndarray  # int32[11]
    block_offsets: np.ndarray  # int64[n_blocks + 1]
    obs_run_id: np.ndarray  # int32[N_obs]
    obs_block_start: np.ndarray  # int32[N_obs]
    obs_streak_valid: np.ndarray  # int32[N_obs]
    obs_decision_eligible: np.ndarray  # bool[N_obs]
    obs_high_int: np.ndarray  # int64[N_obs]
    obs_low_int: np.ndarray  # int64[N_obs]
    obs_close_int: np.ndarray  # int64[N_obs]
    obs_atr14_int: np.ndarray  # float64[N_obs]
    obs_safe_atr60_int: np.ndarray  # float64[N_obs]
    ready_mask: np.ndarray  # bool[N_obs, 11]
    cum_ready_count: np.ndarray  # int32[N_obs, 11]
    act_imp_pos: np.ndarray  # float64[N_obs, 11]
    slope_pos: np.ndarray  # float64[N_obs, 11]
    cum_slope_pos: np.ndarray  # float64[N_obs, 11]
    dist_c_pos: np.ndarray  # float64[N_obs, 11]
    cum_dist_c_pos: np.ndarray  # float64[N_obs, 11]
    dist_adv_bilat: np.ndarray  # float64[2, N_obs, 11]
    cum_dist_adv_bilat: np.ndarray  # float64[2, N_obs, 11]
    neg_feedback_bilat: np.ndarray  # float64[2, N_obs, 11]
    cum_neg_feedback_bilat: np.ndarray  # float64[2, N_obs, 11]

    # Precomputed lightweight 1D derived arrays
    log_safe_atr60: np.ndarray  # float64[N_obs]
    cum_log_safe_atr60: np.ndarray  # float64[N_obs]
    cum_close_int: np.ndarray  # int64[N_obs]
    exp_neg_vol_excess: np.ndarray  # float64[N_obs]: exp(-max(0, atr14/safe_atr60 - 1))
    obs_arange: np.ndarray  # int64[N_obs]
    dec_global_obs_idx: np.ndarray  # int64[N_dec]

    # Decision-bar arrays stored C-contiguous along N_dec for O(1) SIMD pair/MA slicing
    # Exposed via zero-copy properties with exact canonical shapes [N_dec, 2, 55, 3], [N_dec, 55], [N_dec, 2, 11]
    _pair55_clocks_t: np.ndarray  # int32[2, 3, 55, N_dec]
    _pair55_ready_t: np.ndarray  # bool[55, N_dec]
    decision_local_obs_idx: np.ndarray  # int32[N_dec]
    _last_turn_up_t: np.ndarray  # int32[2, 11, N_dec]
    _laminar_nw_t: np.ndarray  # bool[2, 11, N_dec]
    _vel_streak_t: np.ndarray  # int32[2, 11, N_dec]

    loaded_npz_keys: Tuple[str, ...] = S1_NPZ_REQUIRED_KEYS_22

    @property
    def pair55_clocks(self) -> np.ndarray:
        """Zero-copy view with canonical shape [N_dec, 2, 55, 3]."""
        return self._pair55_clocks_t.transpose(3, 0, 2, 1)

    @property
    def pair55_ready(self) -> np.ndarray:
        """Zero-copy view with canonical shape [N_dec, 55]."""
        return self._pair55_ready_t.T

    @property
    def last_turn_up_obs_idx(self) -> np.ndarray:
        """Zero-copy view with canonical shape [N_dec, 2, 11]."""
        return self._last_turn_up_t.transpose(2, 0, 1)

    @property
    def laminar_never_weak(self) -> np.ndarray:
        """Zero-copy view with canonical shape [N_dec, 2, 11]."""
        return self._laminar_nw_t.transpose(2, 0, 1)

    @property
    def vel_streak(self) -> np.ndarray:
        """Zero-copy view with canonical shape [N_dec, 2, 11]."""
        return self._vel_streak_t.transpose(2, 0, 1)

    @property
    def n_observed(self) -> int:
        return int(self.obs_close_int.shape[0])

    @property
    def n_decision(self) -> int:
        return int(self.dec_global_obs_idx.shape[0])

    def estimated_bytes(self) -> int:
        total = 0
        for field_name in self.__dataclass_fields__:
            val = getattr(self, field_name)
            if isinstance(val, np.ndarray):
                total += int(val.nbytes)
        return total

    def estimated_mb(self) -> float:
        return self.estimated_bytes() / (1024.0 * 1024.0)

    @classmethod
    def _build_derived(
        cls,
        *,
        block_offsets: np.ndarray,
        obs_streak_valid: np.ndarray,
        obs_decision_eligible: np.ndarray,
        obs_close_int: np.ndarray,
        obs_atr14_int: np.ndarray,
        obs_safe_atr60_int: np.ndarray,
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        n_obs = int(obs_close_int.shape[0])
        rdy61 = obs_streak_valid >= 61
        safe_pos = np.where(rdy61, obs_safe_atr60_int, 1.0)
        log_safe_atr60 = np.where(rdy61, np.log(safe_pos), 0.0).astype(np.float64)
        a14_ratio = np.where(rdy61, obs_atr14_int / safe_pos, 0.0)
        exp_neg_vol_excess = np.where(rdy61, np.exp(-np.maximum(0.0, a14_ratio - 1.0)), 0.0).astype(np.float64)
        obs_arange = np.arange(n_obs, dtype=np.int64)

        cum_log_safe_atr60 = np.zeros(n_obs, dtype=np.float64)
        cum_close_int = np.zeros(n_obs, dtype=np.int64)
        n_blocks = int(block_offsets.shape[0]) - 1
        for bi in range(n_blocks):
            bs = int(block_offsets[bi])
            be = int(block_offsets[bi + 1])
            if be > bs:
                np.cumsum(log_safe_atr60[bs:be], out=cum_log_safe_atr60[bs:be])
                np.cumsum(obs_close_int[bs:be], out=cum_close_int[bs:be])

        dec_global_obs_idx = np.flatnonzero(obs_decision_eligible).astype(np.int64)
        return log_safe_atr60, cum_log_safe_atr60, cum_close_int, exp_neg_vol_excess, obs_arange, dec_global_obs_idx

    @classmethod
    def from_disk(
        cls,
        *,
        card_root: Path = CARD_ROOT,
        firewall: Optional[RuntimeInputFirewall] = None,
    ) -> "CascadeFoundationWorkspace":
        """Selectively load ONLY the 22 Stage 1 .npz arrays, Stage 2 .npz clocks, and 33 Stage 1 Parquet cols."""
        ext_dir = Path(card_root).resolve() / "private_local" / "ext_v2_tables"
        s1_npz_path = ext_dir / S1_NPZ_FILENAME
        s2_npz_path = ext_dir / S2_NPZ_FILENAME
        s1_pq_path = ext_dir / S1_PARQUET_FILENAME

        # 1. Lazy selective extraction from Stage 1 .npz (strictly 22 keys, never loads all 41!)
        s1_data: Dict[str, np.ndarray] = {}
        with open(s1_npz_path, "rb") as fh:
            with np.load(fh, allow_pickle=False) as z:
                for key in S1_NPZ_REQUIRED_KEYS_22:
                    s1_data[key] = z[key]

        log_a60, cum_log_a60, cum_c, exp_nve, obs_ar, dec_g = cls._build_derived(
            block_offsets=s1_data["block_offsets"],
            obs_streak_valid=s1_data["obs_streak_valid"],
            obs_decision_eligible=s1_data["obs_decision_eligible"],
            obs_close_int=s1_data["obs_close_int"],
            obs_atr14_int=s1_data["obs_atr14_int"],
            obs_safe_atr60_int=s1_data["obs_safe_atr60_int"],
        )

        # 2. Load Stage 2 compact 55-pair clocks and transpose once into C-contiguous [2, 3, 55, N_dec]
        with open(s2_npz_path, "rb") as fh:
            with np.load(fh, allow_pickle=False) as z2:
                raw_clocks = z2["pair55_clocks"]
                raw_ready = z2["pair55_ready"]
                decision_local_obs_idx = z2["decision_local_obs_idx"]

        n_dec = int(dec_g.shape[0])
        if raw_clocks.shape[0] != n_dec:
            raise RuntimeError(f"S3_WORKSPACE_DEC_MISMATCH:{raw_clocks.shape[0]}!={n_dec}")

        pair55_clocks_t = np.ascontiguousarray(raw_clocks.transpose(1, 3, 2, 0))
        pair55_ready_t = np.ascontiguousarray(raw_ready.T)
        del raw_clocks, raw_ready
        gc.collect()

        # 3. Project ONLY 33 single-line columns from Stage 1 Parquet into C-contiguous [2, 11, N_dec]
        pq_cols: List[str] = []
        for p in MA_PERIODS_11:
            pq_cols.extend(
                [
                    f"ma{p}_last_turn_up_obs_idx",
                    f"ma{p}_laminar_never_weak",
                    f"ma{p}_vel_streak",
                ]
            )
        if firewall is not None:
            s1_tbl = firewall.open_parquet_table(s1_pq_path, columns=pq_cols)
        else:
            with open(s1_pq_path, "rb") as fh:
                s1_tbl = pq.read_table(fh, columns=pq_cols)

        last_turn_up_t = np.empty((2, 11, n_dec), dtype=np.int32)
        laminar_nw_t = np.empty((2, 11, n_dec), dtype=bool)
        vel_streak_t = np.empty((2, 11, n_dec), dtype=np.int32)
        for p_idx, p in enumerate(MA_PERIODS_11):
            tu = s1_tbl[f"ma{p}_last_turn_up_obs_idx"].to_numpy(zero_copy_only=False).astype(np.int32, copy=False)
            lm = s1_tbl[f"ma{p}_laminar_never_weak"].to_numpy(zero_copy_only=False).astype(bool, copy=False)
            vs = s1_tbl[f"ma{p}_vel_streak"].fill_null(0).to_numpy(zero_copy_only=False).astype(np.int32, copy=False)
            last_turn_up_t[0, p_idx, :] = tu[0::2]
            last_turn_up_t[1, p_idx, :] = tu[1::2]
            laminar_nw_t[0, p_idx, :] = lm[0::2]
            laminar_nw_t[1, p_idx, :] = lm[1::2]
            vel_streak_t[0, p_idx, :] = vs[0::2]
            vel_streak_t[1, p_idx, :] = vs[1::2]
        del s1_tbl
        gc.collect()

        return cls(
            ma_periods=s1_data["ma_periods"],
            block_offsets=s1_data["block_offsets"],
            obs_run_id=s1_data["obs_run_id"],
            obs_block_start=s1_data["obs_block_start"],
            obs_streak_valid=s1_data["obs_streak_valid"],
            obs_decision_eligible=s1_data["obs_decision_eligible"],
            obs_high_int=s1_data["obs_high_int"],
            obs_low_int=s1_data["obs_low_int"],
            obs_close_int=s1_data["obs_close_int"],
            obs_atr14_int=s1_data["obs_atr14_int"],
            obs_safe_atr60_int=s1_data["obs_safe_atr60_int"],
            ready_mask=s1_data["ready_mask"],
            cum_ready_count=s1_data["cum_ready_count"],
            act_imp_pos=s1_data["act_imp_pos"],
            slope_pos=s1_data["slope_pos"],
            cum_slope_pos=s1_data["cum_slope_pos"],
            dist_c_pos=s1_data["dist_c_pos"],
            cum_dist_c_pos=s1_data["cum_dist_c_pos"],
            dist_adv_bilat=s1_data["dist_adv_bilat"],
            cum_dist_adv_bilat=s1_data["cum_dist_adv_bilat"],
            neg_feedback_bilat=s1_data["neg_feedback_bilat"],
            cum_neg_feedback_bilat=s1_data["cum_neg_feedback_bilat"],
            log_safe_atr60=log_a60,
            cum_log_safe_atr60=cum_log_a60,
            cum_close_int=cum_c,
            exp_neg_vol_excess=exp_nve,
            obs_arange=obs_ar,
            dec_global_obs_idx=dec_g,
            _pair55_clocks_t=pair55_clocks_t,
            _pair55_ready_t=pair55_ready_t,
            decision_local_obs_idx=decision_local_obs_idx,
            _last_turn_up_t=last_turn_up_t,
            _laminar_nw_t=laminar_nw_t,
            _vel_streak_t=vel_streak_t,
        )

    @classmethod
    def from_segments(cls, segments: Sequence[SegmentStreamData]) -> "CascadeFoundationWorkspace":
        """Build an exact in-memory workspace from any sequence of SegmentStreamData (synthetic or real)."""
        n_obs = sum(seg.n_observed for seg in segments)
        n_dec = sum(seg.n_decision for seg in segments)
        n_p = len(MA_PERIODS_11)
        n_pairs55 = len(ALL_MA_PAIRS_55)

        block_offsets_list: List[int] = [0]
        obs_run_id = np.full(n_obs, -1, dtype=np.int32)
        obs_block_start = np.full(n_obs, -1, dtype=np.int32)
        obs_streak_valid = np.empty(n_obs, dtype=np.int32)
        obs_decision_eligible = np.empty(n_obs, dtype=bool)
        obs_high_int = np.empty(n_obs, dtype=np.int64)
        obs_low_int = np.empty(n_obs, dtype=np.int64)
        obs_close_int = np.empty(n_obs, dtype=np.int64)
        obs_atr14_int = np.empty(n_obs, dtype=np.float64)
        obs_safe_atr60_int = np.empty(n_obs, dtype=np.float64)

        ready_mask = np.zeros((n_obs, n_p), dtype=bool)
        cum_ready_count = np.zeros((n_obs, n_p), dtype=np.int32)
        act_imp_pos = np.zeros((n_obs, n_p), dtype=np.float64)
        slope_pos = np.zeros((n_obs, n_p), dtype=np.float64)
        cum_slope_pos = np.zeros((n_obs, n_p), dtype=np.float64)
        dist_c_pos = np.zeros((n_obs, n_p), dtype=np.float64)
        cum_dist_c_pos = np.zeros((n_obs, n_p), dtype=np.float64)
        dist_adv_bilat = np.zeros((2, n_obs, n_p), dtype=np.float64)
        cum_dist_adv_bilat = np.zeros((2, n_obs, n_p), dtype=np.float64)
        neg_feedback_bilat = np.zeros((2, n_obs, n_p), dtype=np.float64)
        cum_neg_feedback_bilat = np.zeros((2, n_obs, n_p), dtype=np.float64)

        pair55_clocks = np.full((n_dec, 2, n_pairs55, 3), -1, dtype=np.int32)
        pair55_ready = np.zeros((n_dec, n_pairs55), dtype=bool)
        decision_local_obs_idx = np.empty(n_dec, dtype=np.int32)
        last_turn_up = np.full((n_dec, 2, n_p), -1, dtype=np.int32)
        laminar_nw = np.zeros((n_dec, 2, n_p), dtype=bool)
        vel_streak = np.zeros((n_dec, 2, n_p), dtype=np.int32)

        obs_cur = 0
        dec_cur = 0
        blk_id = 0

        for seg in segments:
            ns = seg.n_observed
            g0, g1 = obs_cur, obs_cur + ns
            dyn = compute_segment_ma11_dynamics(seg)
            loc = compute_segment_local_npz_payload(seg, dyn)
            clks = compute_segment_pair55_clocks(seg)

            obs_streak_valid[g0:g1] = seg.streak_valid
            obs_decision_eligible[g0:g1] = seg.decision_eligible
            obs_high_int[g0:g1] = seg.high_int
            obs_low_int[g0:g1] = seg.low_int
            obs_close_int[g0:g1] = seg.close_int
            obs_atr14_int[g0:g1] = seg.atr14_int
            obs_safe_atr60_int[g0:g1] = seg.safe_atr60_int

            for rs, re in seg.valid_runs:
                obs_run_id[g0 + rs : g0 + re] = blk_id
                obs_block_start[g0 + rs : g0 + re] = g0 + rs
                block_offsets_list.append(g0 + re)
                blk_id += 1

            ready_mask[g0:g1] = loc["ready_mask"]
            cum_ready_count[g0:g1] = loc["cum_ready_count"]
            act_imp_pos[g0:g1] = loc["act_imp_pos"]
            slope_pos[g0:g1] = loc["slope_pos"]
            cum_slope_pos[g0:g1] = loc["cum_slope_pos"]
            dist_c_pos[g0:g1] = loc["dist_c_pos"]
            cum_dist_c_pos[g0:g1] = loc["cum_dist_c_pos"]
            dist_adv_bilat[:, g0:g1, :] = loc["dist_adv_bilat"]
            cum_dist_adv_bilat[:, g0:g1, :] = loc["cum_dist_adv_bilat"]
            neg_feedback_bilat[:, g0:g1, :] = loc["neg_feedback_bilat"]
            cum_neg_feedback_bilat[:, g0:g1, :] = loc["cum_neg_feedback_bilat"]
            obs_cur = g1

            dpos = seg.decision_positions
            nd = int(dpos.shape[0])
            if nd > 0:
                d0, d1 = dec_cur, dec_cur + nd
                pair55_clocks[d0:d1] = clks.pair55_clocks[dpos]
                pair55_ready[d0:d1] = clks.pair55_ready[dpos]
                decision_local_obs_idx[d0:d1] = dpos.astype(np.int32)
                for di in (0, 1):
                    r_d = dyn.ready[dpos]
                    last_turn_up[d0:d1, di, :] = dyn.last_turn_up_obs_idx[di, dpos, :]
                    laminar_nw[d0:d1, di, :] = dyn.laminar_never_weak[di, dpos, :]
                    vel_streak[d0:d1, di, :] = np.where(r_d, dyn.vel_streak[di, dpos, :], 0)
                dec_cur = d1

        block_offsets = np.asarray(block_offsets_list, dtype=np.int64)
        log_a60, cum_log_a60, cum_c, exp_nve, obs_ar, dec_g = cls._build_derived(
            block_offsets=block_offsets,
            obs_streak_valid=obs_streak_valid,
            obs_decision_eligible=obs_decision_eligible,
            obs_close_int=obs_close_int,
            obs_atr14_int=obs_atr14_int,
            obs_safe_atr60_int=obs_safe_atr60_int,
        )

        return cls(
            ma_periods=np.asarray(MA_PERIODS_11, dtype=np.int32),
            block_offsets=block_offsets,
            obs_run_id=obs_run_id,
            obs_block_start=obs_block_start,
            obs_streak_valid=obs_streak_valid,
            obs_decision_eligible=obs_decision_eligible,
            obs_high_int=obs_high_int,
            obs_low_int=obs_low_int,
            obs_close_int=obs_close_int,
            obs_atr14_int=obs_atr14_int,
            obs_safe_atr60_int=obs_safe_atr60_int,
            ready_mask=ready_mask,
            cum_ready_count=cum_ready_count,
            act_imp_pos=act_imp_pos,
            slope_pos=slope_pos,
            cum_slope_pos=cum_slope_pos,
            dist_c_pos=dist_c_pos,
            cum_dist_c_pos=cum_dist_c_pos,
            dist_adv_bilat=dist_adv_bilat,
            cum_dist_adv_bilat=cum_dist_adv_bilat,
            neg_feedback_bilat=neg_feedback_bilat,
            cum_neg_feedback_bilat=cum_neg_feedback_bilat,
            log_safe_atr60=log_a60,
            cum_log_safe_atr60=cum_log_a60,
            cum_close_int=cum_c,
            exp_neg_vol_excess=exp_nve,
            obs_arange=obs_ar,
            dec_global_obs_idx=dec_g,
            _pair55_clocks_t=np.ascontiguousarray(pair55_clocks.transpose(1, 3, 2, 0)),
            _pair55_ready_t=np.ascontiguousarray(pair55_ready.T),
            decision_local_obs_idx=decision_local_obs_idx,
            _last_turn_up_t=np.ascontiguousarray(last_turn_up.transpose(1, 2, 0)),
            _laminar_nw_t=np.ascontiguousarray(laminar_nw.transpose(1, 2, 0)),
            _vel_streak_t=np.ascontiguousarray(vel_streak.transpose(1, 2, 0)),
        )


# ---------------------------------------------------------------------------
# Fast Vectorized Within-Block Primitives (O(N) / O(1) Query)
# ---------------------------------------------------------------------------


def _validate_periods_and_direction(periods: Sequence[int], direction: int) -> Tuple[Tuple[int, ...], int]:
    ps = tuple(int(p) for p in periods)
    k = len(ps)
    if k < 2 or k > 11:
        raise ValueError(f"INVALID_K:{k} (expected 2..11)")
    for i, p in enumerate(ps):
        if p not in _MA_TO_IDX:
            raise ValueError(f"ILLEGAL_MA_PERIOD:{p}")
        if i > 0 and ps[i] <= ps[i - 1]:
            raise ValueError(f"NON_STRICTLY_INCREASING_PERIODS:{ps}")
    if isinstance(direction, bool) or int(direction) not in (1, -1):
        raise ValueError(f"INVALID_DIRECTION:{direction!r}")
    return ps, int(direction)


def _within_block_streak(ok_obs: np.ndarray, obs_block_start: np.ndarray) -> np.ndarray:
    """Exact within-block consecutive True streak (0 where False or invalid)."""
    n = int(ok_obs.shape[0])
    idx = np.arange(n, dtype=np.int32)
    last_false = np.maximum.accumulate(np.where(ok_obs, -1, idx))
    boundary = np.maximum(last_false, obs_block_start - 1)
    return (idx - boundary).astype(np.int32)


def _within_block_last_true(flag_obs: np.ndarray, obs_block_start: np.ndarray) -> np.ndarray:
    """Exact within-block global obs index of most recent True <= i (-1 if none in block)."""
    n = int(flag_obs.shape[0])
    idx = np.arange(n, dtype=np.int32)
    raw = np.maximum.accumulate(np.where(flag_obs, idx, -1))
    return np.where((obs_block_start >= 0) & (raw >= obs_block_start), raw, -1).astype(np.int32)


def _within_block_cumsum_1d(arr: np.ndarray, block_offsets: np.ndarray) -> np.ndarray:
    """Compute within-block inclusive prefix sum of a 1D array."""
    out = np.zeros_like(arr)
    n_blocks = int(block_offsets.shape[0]) - 1
    for bi in range(n_blocks):
        bs = int(block_offsets[bi])
        be = int(block_offsets[bi + 1])
        if be > bs:
            np.cumsum(arr[bs:be], out=out[bs:be])
    return out


def _within_block_cumsum_int(arr_int: np.ndarray, obs_block_start: np.ndarray) -> np.ndarray:
    """Zero-loop exact within-block inclusive prefix sum for integer 1D arrays."""
    c = np.cumsum(arr_int, dtype=np.int64)
    bs = obs_block_start
    prev = np.maximum(bs - 1, 0)
    base = np.where(bs > 0, c[prev], 0)
    return np.where(bs >= 0, c - base, 0)


def _pair_turn_conduction_fast_codes(
    pa_arr: np.ndarray,
    pb_arr: np.ndarray,
    *,
    pair_ready: np.ndarray,
    cur_local_obs_idx: np.ndarray,
    last_break_cross_obs_idx: np.ndarray,
    tau_a: np.ndarray,
    tau_b: np.ndarray,
    laminar_a: np.ndarray,
    laminar_b: np.ndarray,
    vel_streak_b: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Exact int8-coded vectorized twin of Stage 2 compute_pair_turn_conduction (supports 1D or 2D [N, M]).

    Codes: 0=UNREADY, 1=LAMINAR_BACKBONE_HOLD, 2=NONE_IN_EPISODE, 3=RIGHT_CENSORED_B,
           4=ORDERED_AB, 5=SIMULTANEOUS_AB, 6=REVERSED_BA.
    Returns (state_code: int8, lag_ratio: float64).
    """
    rdy = pair_ready
    cur = cur_local_obs_idx.astype(np.int32, copy=False)
    lbrk = last_break_cross_obs_idx
    ta = tau_a
    tb = tau_b
    two_pb = (2 * pb_arr).astype(np.int32)
    tau_mech = (pb_arr - pa_arr).astype(np.float64) * 0.5

    t_ep = np.maximum(lbrk, cur - two_pb)
    a_in_ep = (ta >= 0) & (ta >= t_ep)
    b_in_ep = (tb >= 0) & (tb >= t_ep)
    vs_b_pos = vel_streak_b > 0
    a_linked_to_b = (ta >= 0) & (ta >= np.maximum(lbrk, tb - two_pb)) & (ta < tb)

    code = np.zeros(rdy.shape, dtype=np.int8)
    lag = np.full(rdy.shape, np.nan, dtype=np.float64)

    # Rule 2: LAMINAR_BACKBONE_HOLD (1)
    m2 = rdy & laminar_b & (a_in_ep | laminar_a)
    code[m2] = 1
    lag[m2] = 0.0
    rem = rdy & (~m2)

    # Rule 3: NONE_IN_EPISODE (2)
    m3 = rem & (~a_in_ep) & (~b_in_ep)
    code[m3] = 2
    rem &= ~m3

    # Rule 4: RIGHT_CENSORED_B (3)
    m4 = rem & a_in_ep & ((~b_in_ep) | (~vs_b_pos))
    code[m4] = 3
    rem &= ~m4

    # Rule 5: ORDERED_AB (4), SIMULTANEOUS_AB (5), REVERSED_BA (6)
    m5 = rem & b_in_ep & vs_b_pos & (a_in_ep | a_linked_to_b)
    m5_ord = m5 & (ta < tb)
    m5_sim = m5 & (ta == tb)
    m5_rev = m5 & (tb < ta)

    code[m5_ord] = 4
    code[m5_sim] = 5
    code[m5_rev] = 6

    if np.any(m5_ord):
        denom = np.broadcast_to(tau_mech, rdy.shape)[m5_ord] if tau_mech.ndim > 0 else tau_mech
        lag[m5_ord] = (tb[m5_ord] - ta[m5_ord]).astype(np.float64) / denom
    lag[m5_sim] = 0.0
    if np.any(m5_rev):
        denom = np.broadcast_to(tau_mech, rdy.shape)[m5_rev] if tau_mech.ndim > 0 else tau_mech
        lag[m5_rev] = -(ta[m5_rev] - tb[m5_rev]).astype(np.float64) / denom

    rem &= ~m5

    # Rule 6: laminar_a -> ORDERED_AB (4, lag=NaN); else REVERSED_BA (6, lag=NaN)
    code[rem & laminar_a] = 4
    code[rem & (~laminar_a)] = 6
    return code, lag


def _range_sum_1d(cum: np.ndarray, a: np.ndarray, b: np.ndarray, bstart: np.ndarray) -> np.ndarray:
    """Exact O(1) closed-interval [a, b] sum from within-block prefix sum cum (1D)."""
    prev = np.maximum(a - 1, 0)
    return cum[b] - np.where(a > bstart, cum[prev], 0)


def _range_sum_2d_cols(
    cum: np.ndarray,
    a: np.ndarray,
    b: np.ndarray,
    bstart: np.ndarray,
    col_indices: np.ndarray,
) -> np.ndarray:
    """Exact O(1) closed-interval [a, b] sum from within-block prefix sum cum (2D, selected columns)."""
    prev = np.maximum(a - 1, 0)
    sub_b = cum[b][:, col_indices]
    sub_prev = cum[prev][:, col_indices]
    return sub_b - np.where((a > bstart)[:, None], sub_prev, 0)


def _exact_ma_sum_obs(ws: CascadeFoundationWorkspace, p: int, g_idx: np.ndarray) -> np.ndarray:
    """Exact integer sum of p closes ending at global obs index g_idx (valid where streak_valid >= p)."""
    a = g_idx - p + 1
    bstart = ws.obs_block_start[g_idx]
    prev = np.maximum(a - 1, 0)
    return ws.cum_close_int[g_idx] - np.where(a > bstart, ws.cum_close_int[prev], 0)


def _exact_pair_ordered_obs(ws: CascadeFoundationWorkspace, p_a: int, p_b: int, direction: int) -> np.ndarray:
    """Exact integer s*(MA_a - MA_b) > 0 across all observed bars (False where streak_valid < p_b)."""
    ok_b = ws.obs_streak_valid >= p_b
    g_safe = np.where(ok_b, ws.obs_arange, 0)
    sa = _exact_ma_sum_obs(ws, p_a, g_safe)
    sb = _exact_ma_sum_obs(ws, p_b, g_safe)
    diff = p_b * sa - p_a * sb
    return ok_b & ((diff > 0) if direction == 1 else (diff < 0))


def _sparse_table_rmq_min(vals: np.ndarray, a: np.ndarray, b: np.ndarray, max_window: int) -> np.ndarray:
    """Exact O(1) per-query range minimum over closed intervals [a[i], b[i]] with b - a + 1 <= max_window."""
    n = int(vals.shape[0])
    max_len = min(max(1, int(max_window)), n)
    levels = max_len.bit_length()
    st = np.empty((levels, n), dtype=np.float64)
    st[0] = vals
    for lv in range(1, levels):
        step = 1 << (lv - 1)
        prev = st[lv - 1]
        st[lv, : n - step] = np.minimum(prev[: n - step], prev[step:])
        st[lv, n - step :] = prev[n - step :]

    lengths = (b - a + 1).astype(np.int64)
    k = _LOG2_LUT[lengths]
    span = 1 << k
    return np.minimum(st[k, a], st[k, b - span + 1])


def _compute_coil_width_obs(ws: CascadeFoundationWorkspace, chain_periods: Sequence[int]) -> np.ndarray:
    """Mean adjacent |MA_{q_j} - MA_{q_{j+1}}| / A_tau over chain_periods on all observed bars."""
    n = ws.n_observed
    m = len(chain_periods) - 1
    assert m >= 1
    acc = np.zeros(n, dtype=np.float64)
    for j in range(m):
        i0 = _MA_TO_IDX[chain_periods[j]]
        i1 = _MA_TO_IDX[chain_periods[j + 1]]
        acc += np.abs(ws.dist_c_pos[:, i1] - ws.dist_c_pos[:, i0])
    acc /= float(m)
    return acc


# ---------------------------------------------------------------------------
# Core Interface 1: eval_ma_cascade (Variable K in 2..11)
# ---------------------------------------------------------------------------


def eval_ma_cascade(
    ws: CascadeFoundationWorkspace,
    periods: Sequence[int],
    direction: int,
) -> Dict[str, np.ndarray]:
    """Vectorized variable-K (2 <= K <= 11) bilateral MA cascade evaluation over all decision bars."""
    ps, d_int = _validate_periods_and_direction(periods, direction)
    k = len(ps)
    d_idx = 0 if d_int == 1 else 1
    sf = float(d_int)

    n_obs = ws.n_observed
    n_dec = ws.n_decision
    dec_g = ws.dec_global_obs_idx
    dec_local = ws.decision_local_obs_idx

    # Adaptive 0-based role indices: c = ceil((K + 1) / 2) - 1 == K // 2
    lead_idx = 0
    camp_idx = (k + 1) // 2 if k == 2 else ((k + 2) // 2 - 1)
    mid_idx = max(0, camp_idx - 1)

    p_lead = ps[lead_idx]
    p_mid = ps[mid_idx]
    p_camp = ps[camp_idx]

    idx_lead = _MA_TO_IDX[p_lead]
    idx_mid = _MA_TO_IDX[p_mid]
    idx_camp = _MA_TO_IDX[p_camp]
    idx_last = _MA_TO_IDX[ps[-1]]

    # 1. Readiness masks (C-contiguous lookups via _pair55_ready_t / _pair55_clocks_t)
    full_k_ready = ws.ready_mask[dec_g, idx_last].copy()
    if k == 11:
        subset_ready = ws.ready_mask[dec_g, _MA_TO_IDX[60]].copy()
    elif k == 2:
        subset_ready = full_k_ready.copy()
    else:
        tail_pair_idx = _PAIR55_TO_IDX[(ps[k - 2], ps[k - 1])]
        subset_ready = ws._pair55_ready_t[tail_pair_idx].copy()

    # 2. Base alignment, base_age_norm, base_min_margin_atr60
    clks_ord_d = ws._pair55_clocks_t[d_idx, 0]  # C-contiguous [55, N_dec]
    clks_aln_d = ws._pair55_clocks_t[d_idx, 1]  # C-contiguous [55, N_dec]
    clks_brk_d = ws._pair55_clocks_t[d_idx, 2]  # C-contiguous [55, N_dec]

    if k == 2:
        base_ok_obs = (
            ws.ready_mask[:, idx_camp]
            & (sf * ws.slope_pos[:, idx_camp] >= 0.0)
            & (sf * ws.dist_c_pos[:, idx_camp] > 0.0)
        )
        streak_base_obs = _within_block_streak(base_ok_obs, ws.obs_block_start)
        streak_base_dec = streak_base_obs[dec_g]
        base_denom_dec = np.full(n_dec, float(ps[1]), dtype=np.float64)
    elif k == 11:
        p_t1, p_t2 = ps[k - 2], ps[k - 1]  # (300, 600)
        p_b1, p_b2 = 35, 60
        tail_idx_55 = _PAIR55_TO_IDX[(p_t1, p_t2)]
        bb_idx_55 = _PAIR55_TO_IDX[(p_b1, p_b2)]

        ord_tail_dec = clks_ord_d[tail_idx_55]
        ord_bb_dec = clks_ord_d[bb_idx_55]

        tail_ok_dec = (ord_tail_dec > 0) & (sf * ws.slope_pos[dec_g, _MA_TO_IDX[p_t2]] >= 0.0)
        bb_ok_dec = (ord_bb_dec > 0) & (sf * ws.slope_pos[dec_g, _MA_TO_IDX[p_b2]] >= 0.0)

        streak_base_dec = np.where(
            full_k_ready,
            np.where(tail_ok_dec, ord_tail_dec, 0),
            np.where(bb_ok_dec, ord_bb_dec, 0),
        ).astype(np.int32)
        base_denom_dec = np.where(full_k_ready, float(p_t2), float(p_b2))

        full_rdy_obs = ws.ready_mask[:, _MA_TO_IDX[p_t2]]
        base_ok_tail_obs = full_rdy_obs & _exact_pair_ordered_obs(ws, p_t1, p_t2, d_int) & (sf * ws.slope_pos[:, _MA_TO_IDX[p_t2]] >= 0.0)
        base_ok_bb_obs = ws.ready_mask[:, _MA_TO_IDX[p_b2]] & _exact_pair_ordered_obs(ws, p_b1, p_b2, d_int) & (sf * ws.slope_pos[:, _MA_TO_IDX[p_b2]] >= 0.0)
        base_ok_obs = np.where(full_rdy_obs, base_ok_tail_obs, base_ok_bb_obs)
    else:
        p_t1, p_t2 = ps[k - 2], ps[k - 1]
        tail_idx_55 = _PAIR55_TO_IDX[(p_t1, p_t2)]
        ord_tail_dec = clks_ord_d[tail_idx_55]
        tail_ok_dec = (ord_tail_dec > 0) & (sf * ws.slope_pos[dec_g, _MA_TO_IDX[p_t2]] >= 0.0)
        streak_base_dec = np.where(tail_ok_dec, ord_tail_dec, 0).astype(np.int32)
        base_denom_dec = np.full(n_dec, float(p_t2), dtype=np.float64)
        base_ok_obs = (
            ws.ready_mask[:, _MA_TO_IDX[p_t2]]
            & _exact_pair_ordered_obs(ws, p_t1, p_t2, d_int)
            & (sf * ws.slope_pos[:, _MA_TO_IDX[p_t2]] >= 0.0)
        )

    base_age_norm = np.full(n_dec, np.nan, dtype=np.float64)
    base_age_norm[subset_ready] = streak_base_dec[subset_ready].astype(np.float64) / base_denom_dec[subset_ready]

    # base_min_margin_atr60: min dist_adv_camp over lookback min(max(streak_base, 1), p_camp), not crossing obs_block_start
    camp_ready_obs = ws.ready_mask[:, idx_camp]
    camp_ready_off = max(p_camp + 1, 61) - 1
    dist_adv_camp_safe = np.where(camp_ready_obs, ws.dist_adv_bilat[d_idx, :, idx_camp], np.inf)

    base_min_margin_atr60 = np.full(n_dec, np.nan, dtype=np.float64)
    if np.any(subset_ready):
        g_sub = dec_g[subset_ready]
        win_len = np.minimum(np.maximum(streak_base_dec[subset_ready], 1), p_camp).astype(np.int64)
        blk_rdy_start = ws.obs_block_start[g_sub].astype(np.int64) + camp_ready_off
        a_min = np.maximum(blk_rdy_start, g_sub - win_len + 1)
        base_min_margin_atr60[subset_ready] = _sparse_table_rmq_min(dist_adv_camp_safe, a_min, g_sub, max_window=p_camp)

    # 3. Coil width, hold score (single np.exp via precomputed exp_neg_vol_excess), dwell streak, dwell ratio
    front_chain = ps[: camp_idx + 1]
    coil_width_obs = _compute_coil_width_obs(ws, front_chain)

    c_vs_prev_camp_obs = sf * float(p_camp) * ws.act_imp_pos[:, idx_camp]
    hold_gate = camp_ready_obs & (c_vs_prev_camp_obs >= -0.35)
    coil_hold_obs = np.zeros(n_obs, dtype=np.float64)
    coil_hold_obs[hold_gate] = np.exp(-coil_width_obs[hold_gate]) * ws.exp_neg_vol_excess[hold_gate]

    dwell_flag_obs = hold_gate & (coil_hold_obs >= 0.45)
    dwell_streak_obs = _within_block_streak(dwell_flag_obs, ws.obs_block_start)

    w_dwell = max(p_mid, 5)
    cum_dwell_obs = _within_block_cumsum_int(dwell_flag_obs, ws.obs_block_start)

    g_all = ws.obs_arange
    blk_s_all = ws.obs_block_start.astype(np.int64)
    blk_camp_start_all = blk_s_all + camp_ready_off
    a_dw_all = np.maximum(blk_camp_start_all, g_all - w_dwell + 1)
    a_dw_safe = np.where(camp_ready_obs, a_dw_all, 0)
    b_dw_safe = np.where(camp_ready_obs, g_all, 0)
    bs_safe = np.where(camp_ready_obs, blk_s_all, 0)
    dw_sum_all = _range_sum_1d(cum_dwell_obs, a_dw_safe, b_dw_safe, bs_safe)
    dw_len_all = np.maximum(1, b_dw_safe - a_dw_safe + 1)
    coil_dwell_ratio_obs = np.where(camp_ready_obs, dw_sum_all.astype(np.float64) / dw_len_all.astype(np.float64), 0.0)

    coil_width_atr60 = np.full(n_dec, np.nan, dtype=np.float64)
    coil_hold_score = np.full(n_dec, np.nan, dtype=np.float64)
    coil_dwell_streak = np.zeros(n_dec, dtype=np.int32)
    coil_dwell_ratio = np.full(n_dec, np.nan, dtype=np.float64)

    dec_g_sub = dec_g[subset_ready]
    coil_width_atr60[subset_ready] = coil_width_obs[dec_g_sub]
    coil_hold_score[subset_ready] = coil_hold_obs[dec_g_sub]
    coil_dwell_streak[subset_ready] = dwell_streak_obs[dec_g_sub]
    coil_dwell_ratio[subset_ready] = coil_dwell_ratio_obs[dec_g_sub]

    # 4. Fan order agreement over all K*(K-1)/2 pairs (C-contiguous [n_pairs, N_dec] -> ~1 ms!)
    if k == 11:
        sub_rdy = ws._pair55_ready_t
        sub_ord = clks_ord_d > 0
    else:
        sub_pair_indices = np.array(
            [_PAIR55_TO_IDX[(ps[i], ps[j])] for i in range(k) for j in range(i + 1, k)],
            dtype=np.int64,
        )
        sub_rdy = ws._pair55_ready_t[sub_pair_indices]
        sub_ord = clks_ord_d[sub_pair_indices] > 0
    n_rdy_pairs = np.sum(sub_rdy, axis=0)
    n_ord_pairs = np.sum(sub_rdy & sub_ord, axis=0)
    fan_order_agreement = np.full(n_dec, np.nan, dtype=np.float64)
    has_p = subset_ready & (n_rdy_pairs > 0)
    fan_order_agreement[has_p] = n_ord_pairs[has_p].astype(np.float64) / n_rdy_pairs[has_p].astype(np.float64)

    # 5. Adjacent ordered turn ratio over K-1 adjacent pairs (C-contiguous [K-1, N_dec] -> ~2 ms!)
    adj_pa = np.array(ps[:-1], dtype=np.int32)
    adj_pb = np.array(ps[1:], dtype=np.int32)
    adj_pidx = np.array([_PAIR55_TO_IDX[(ps[j], ps[j + 1])] for j in range(k - 1)], dtype=np.int64)
    adj_ia = np.array([_MA_TO_IDX[p] for p in ps[:-1]], dtype=np.int64)
    adj_ib = np.array([_MA_TO_IDX[p] for p in ps[1:]], dtype=np.int64)

    adj_pr = ws._pair55_ready_t[adj_pidx]  # [K-1, N_dec]
    adj_codes, _ = _pair_turn_conduction_fast_codes(
        adj_pa[:, None],
        adj_pb[:, None],
        pair_ready=adj_pr,
        cur_local_obs_idx=dec_local[None, :],
        last_break_cross_obs_idx=clks_brk_d[adj_pidx],
        tau_a=ws._last_turn_up_t[d_idx, adj_ia],
        tau_b=ws._last_turn_up_t[d_idx, adj_ib],
        laminar_a=ws._laminar_nw_t[d_idx, adj_ia],
        laminar_b=ws._laminar_nw_t[d_idx, adj_ib],
        vel_streak_b=ws._vel_streak_t[d_idx, adj_ib],
    )
    adj_rdy_cnt = np.sum(adj_pr, axis=0)
    adj_good_cnt = np.sum(adj_pr & ((adj_codes == 4) | (adj_codes == 1)), axis=0)

    adjacent_ordered_turn_ratio = np.full(n_dec, np.nan, dtype=np.float64)
    has_adj = subset_ready & (adj_rdy_cnt > 0)
    adjacent_ordered_turn_ratio[has_adj] = adj_good_cnt[has_adj].astype(np.float64) / adj_rdy_cnt[has_adj].astype(np.float64)

    # 6. lead_to_camp_lag_ratio (C-contiguous 1D views)
    lc_pidx = _PAIR55_TO_IDX[(p_lead, p_camp)]
    _, lc_lag = _pair_turn_conduction_fast_codes(
        np.int32(p_lead),
        np.int32(p_camp),
        pair_ready=ws._pair55_ready_t[lc_pidx],
        cur_local_obs_idx=dec_local,
        last_break_cross_obs_idx=clks_brk_d[lc_pidx],
        tau_a=ws._last_turn_up_t[d_idx, idx_lead],
        tau_b=ws._last_turn_up_t[d_idx, idx_camp],
        laminar_a=ws._laminar_nw_t[d_idx, idx_lead],
        laminar_b=ws._laminar_nw_t[d_idx, idx_camp],
        vel_streak_b=ws._vel_streak_t[d_idx, idx_camp],
    )
    lead_to_camp_lag_ratio = np.where(subset_ready, lc_lag, np.nan)

    # 7. follow_gain_lead_to_camp (ignition pair = (p_lead, p_mid) if p_mid > p_lead else (p_lead, p_camp))
    ign_pair = (p_lead, p_mid) if p_mid > p_lead else (p_lead, p_camp)
    ign_pidx = _PAIR55_TO_IDX[ign_pair]
    tau_ign_local = clks_aln_d[ign_pidx]  # C-contiguous 1D view
    seg_g_start = dec_g - dec_local.astype(np.int64)
    g_ign = seg_g_start + tau_ign_local.astype(np.int64)

    valid_ign = (
        subset_ready
        & (tau_ign_local >= 0)
        & (tau_ign_local < dec_local)
        & (g_ign >= ws.obs_block_start[dec_g])
    )
    g_ign_safe = np.where(valid_ign, g_ign, 0)
    valid_ign = valid_ign & (ws.obs_streak_valid[g_ign_safe] >= p_camp)

    follow_gain_lead_to_camp = np.full(n_dec, np.nan, dtype=np.float64)
    if np.any(valid_ign):
        gt_v = dec_g[valid_ign]
        gi_v = g_ign[valid_ign]
        camp_adv = sf * (_exact_ma_sum_obs(ws, p_camp, gt_v) - _exact_ma_sum_obs(ws, p_camp, gi_v)).astype(np.float64)
        lead_adv = sf * (_exact_ma_sum_obs(ws, p_lead, gt_v) - _exact_ma_sum_obs(ws, p_lead, gi_v)).astype(np.float64)
        a_t_v = ws.obs_safe_atr60_int[gt_v]

        advanced = lead_adv > 0.0
        fg_vals = np.full(gt_v.shape[0], np.nan, dtype=np.float64)
        fg_vals[advanced] = camp_adv[advanced] / np.maximum(lead_adv[advanced], 0.25 * a_t_v[advanced])
        follow_gain_lead_to_camp[valid_ign] = fg_vals

    # 8. camp_neg_feedback
    camp_neg_feedback = np.full(n_dec, np.nan, dtype=np.float64)
    camp_neg_feedback[subset_ready] = ws.neg_feedback_bilat[d_idx, dec_g_sub, idx_camp]

    # 9. coil_abort_break (int8)
    cum_coil30_obs = _within_block_cumsum_int(coil_dwell_ratio_obs >= 0.30, ws.obs_block_start)
    cum_baseok_obs = _within_block_cumsum_int(base_ok_obs, ws.obs_block_start)

    dec_bs = ws.obs_block_start[dec_g].astype(np.int64)
    has_prev_bar = subset_ready & (dec_g > dec_bs)
    prev_b = np.where(has_prev_bar, dec_g - 1, 0)
    prev_a = np.where(has_prev_bar, np.maximum(dec_bs, dec_g - w_dwell), 0)
    prev_bs = np.where(has_prev_bar, dec_bs, 0)

    had_coil30 = has_prev_bar & (_range_sum_1d(cum_coil30_obs, prev_a, prev_b, prev_bs) > 0)
    had_base_ok = has_prev_bar & (_range_sum_1d(cum_baseok_obs, prev_a, prev_b, prev_bs) > 0)

    mc_pidx = _PAIR55_TO_IDX[(p_mid, p_camp)]
    mc_not_ordered = clks_ord_d[mc_pidx] == 0
    below_camp = (sf * ws.dist_c_pos[dec_g, idx_camp]) < -0.35

    coil_abort_break = (subset_ready & had_coil30 & had_base_ok & mc_not_ordered & below_camp).astype(np.int8)

    # 10. Ebb 3-stage warnings (ebb1_camp_div, ebb2_lead_stall, ebb3_mid_kill, ebb_ordered_stage 0..3)
    lead_camp_gap_obs = sf * (ws.dist_c_pos[:, idx_camp] - ws.dist_c_pos[:, idx_lead])
    slope_lead_obs = sf * ws.slope_pos[:, idx_lead]
    slope_mid_obs = sf * ws.slope_pos[:, idx_mid]
    slope_camp_obs = sf * ws.slope_pos[:, idx_camp]
    dist_c_camp_obs = sf * ws.dist_c_pos[:, idx_camp]
    mid_camp_ord_obs = _exact_pair_ordered_obs(ws, p_mid, p_camp, d_int)

    ebb1_obs = (
        camp_ready_obs
        & (lead_camp_gap_obs > 0.0)
        & (slope_camp_obs > 0.0)
        & ((slope_lead_obs < slope_camp_obs) | (ws.neg_feedback_bilat[d_idx, :, idx_camp] >= 0.85))
    )
    ebb2_obs = (
        camp_ready_obs
        & (slope_lead_obs <= 0.0)
        & ((lead_camp_gap_obs >= 0.0) | (dist_c_camp_obs >= -0.50))
    )
    if mid_idx == lead_idx:
        ebb3_obs = (
            camp_ready_obs
            & (slope_lead_obs < 0.0)
            & ((~mid_camp_ord_obs) | ((dist_c_camp_obs < -0.25) & (slope_camp_obs <= 0.0)))
        )
    else:
        ebb3_obs = (
            camp_ready_obs
            & (slope_mid_obs <= 0.0)
            & ((~mid_camp_ord_obs) | (dist_c_camp_obs < -0.25))
        )

    last_e1 = _within_block_last_true(ebb1_obs, ws.obs_block_start)
    ebb2_after_1 = ebb2_obs & (last_e1 >= 0)
    last_e2 = _within_block_last_true(ebb2_after_1, ws.obs_block_start)
    e1_at_e2 = np.where(last_e2 >= 0, last_e1[np.maximum(last_e2, 0)], -1)

    ebb3_after_2 = ebb3_obs & (last_e2 >= 0)
    last_e3 = _within_block_last_true(ebb3_after_2, ws.obs_block_start)
    e2_at_e3 = np.where(last_e3 >= 0, last_e2[np.maximum(last_e3, 0)], -1)
    e1_at_e3 = np.where(last_e3 >= 0, e1_at_e2[np.maximum(last_e3, 0)], -1)

    lc_last_brk_local = clks_brk_d[lc_pidx]
    t_ep_local = np.maximum(lc_last_brk_local.astype(np.int64), dec_local.astype(np.int64) - 2 * p_camp)
    g_ep = seg_g_start + np.maximum(t_ep_local, 0)
    w_lo = np.maximum(dec_bs + camp_ready_off, np.maximum(g_ep, dec_g - p_camp))

    s1_hit = subset_ready & (last_e1[dec_g] >= w_lo)
    s2_hit = subset_ready & (last_e2[dec_g] >= w_lo) & (e1_at_e2[dec_g] >= w_lo)
    s3_hit = subset_ready & (last_e3[dec_g] >= w_lo) & (e2_at_e3[dec_g] >= w_lo) & (e1_at_e3[dec_g] >= w_lo)

    ebb_ordered_stage = np.zeros(n_dec, dtype=np.int8)
    ebb_ordered_stage[s1_hit] = 1
    ebb_ordered_stage[s2_hit] = 2
    ebb_ordered_stage[s3_hit] = 3

    ebb1_camp_div = (subset_ready & ebb1_obs[dec_g]).astype(np.int8)
    ebb2_lead_stall = (subset_ready & ebb2_obs[dec_g]).astype(np.int8)
    ebb3_mid_kill = (subset_ready & ebb3_obs[dec_g]).astype(np.int8)

    return {
        "subset_ready": subset_ready,
        "full_k_ready": full_k_ready,
        "base_age_norm": base_age_norm,
        "base_min_margin_atr60": base_min_margin_atr60,
        "coil_width_atr60": coil_width_atr60,
        "coil_hold_score": coil_hold_score,
        "coil_dwell_streak": coil_dwell_streak,
        "coil_dwell_ratio": coil_dwell_ratio,
        "fan_order_agreement": fan_order_agreement,
        "adjacent_ordered_turn_ratio": adjacent_ordered_turn_ratio,
        "lead_to_camp_lag_ratio": lead_to_camp_lag_ratio,
        "follow_gain_lead_to_camp": follow_gain_lead_to_camp,
        "camp_neg_feedback": camp_neg_feedback,
        "coil_abort_break": coil_abort_break,
        "ebb1_camp_div": ebb1_camp_div,
        "ebb2_lead_stall": ebb2_lead_stall,
        "ebb3_mid_kill": ebb3_mid_kill,
        "ebb_ordered_stage": ebb_ordered_stage,
    }


# ---------------------------------------------------------------------------
# Core Interface 2: extract_phase_warp_tensor ([N_dec, 7, K, 6] float32)
# ---------------------------------------------------------------------------


def extract_phase_warp_tensor(
    ws: CascadeFoundationWorkspace,
    periods: Sequence[int],
    direction: int,
    anchor_override: Optional[Tuple[int, int]] = None,
) -> Dict[str, np.ndarray]:
    """Extract elastic 7-slot x K-line x 6-channel causal phase-warp tensor (zero NaN/Inf).

    Tie-breaking: extrema ties ALWAYS pick the bar closest to g_t (deterministic).
    Returns dict with keys: 'tensor' (float32 [N_dec, 7, K, 6]),
    'anchors_local_obs' (int32 [N_dec, 4]), 'line_ready_mask' (bool [N_dec, K]),
    and 'anchor_ready' (bool [N_dec]).
    """
    ps, d_int = _validate_periods_and_direction(periods, direction)
    k = len(ps)
    d_idx = 0 if d_int == 1 else 1
    sf = float(d_int)

    n_dec = ws.n_decision
    dec_g = ws.dec_global_obs_idx
    dec_local = ws.decision_local_obs_idx
    p_indices = np.array([_MA_TO_IDX[p] for p in ps], dtype=np.int64)
    p_vec = np.array(ps, dtype=np.float64)

    # Determine anchor pair (p_al, p_ac)
    if anchor_override is not None:
        p_al, p_ac = int(anchor_override[0]), int(anchor_override[1])
        if (p_al, p_ac) not in _PAIR55_TO_IDX:
            raise ValueError(f"ILLEGAL_ANCHOR_OVERRIDE:{anchor_override}")
    elif k == 11:
        p_al, p_ac = 5, 35
    else:
        camp_idx = (k + 1) // 2 if k == 2 else ((k + 2) // 2 - 1)
        p_al, p_ac = ps[0], ps[camp_idx]

    idx_al = _MA_TO_IDX[p_al]
    idx_ac = _MA_TO_IDX[p_ac]
    ac_ready_off = max(p_ac + 1, 61) - 1

    anchor_ready = ws.ready_mask[dec_g, idx_ac].copy()
    line_ready_mask = (ws.ready_mask[dec_g][:, p_indices] & anchor_ready[:, None]).copy()

    tensor = np.zeros((n_dec, 7, k, 6), dtype=np.float32)
    anchors_local_obs = np.full((n_dec, 4), -1, dtype=np.int32)

    if not np.any(anchor_ready):
        return {
            "tensor": tensor,
            "anchors_local_obs": anchors_local_obs,
            "line_ready_mask": line_ready_mask,
            "anchor_ready": anchor_ready,
        }

    # Build anchor-search 1D signals on all observed bars
    sig_gap = sf * (ws.dist_c_pos[:, idx_ac] - ws.dist_c_pos[:, idx_al])
    sig_lead_slope = sf * ws.slope_pos[:, idx_al]
    if p_al in ps and p_ac in ps:
        ia_pos = ps.index(p_al)
        ic_pos = ps.index(p_ac)
        coil_chain = ps[ia_pos : ic_pos + 1]
    else:
        coil_chain = (p_al, p_ac)
    sig_coil = _compute_coil_width_obs(ws, coil_chain)

    # Batched 2D offset window [0 .. 2*p_ac] (col 0 = g_t -> argmax/argmin tie-breaks closest to g_t!)
    rdy_indices = np.flatnonzero(anchor_ready)
    n_rdy = int(rdy_indices.shape[0])
    w_max = 2 * p_ac
    back_offsets = np.arange(0, w_max + 1, dtype=np.int64)

    g_win_r = np.empty(n_rdy, dtype=np.int64)
    tau1_r = np.empty(n_rdy, dtype=np.int64)
    tau2_r = np.empty(n_rdy, dtype=np.int64)
    tau3_r = np.empty(n_rdy, dtype=np.int64)
    gt_r = dec_g[rdy_indices]
    bs_r = ws.obs_block_start[gt_r].astype(np.int64)
    blk_rdy_start_r = bs_r + ac_ready_off
    g_win_r[:] = np.maximum(blk_rdy_start_r, gt_r - w_max)

    # Adaptive batch size to keep temporary 2D grid <= ~10 MB regardless of p_ac (L2 cache friendly)
    batch_size = max(1024, min(8192, (1000000 // max(1, w_max + 1))))
    for b_start in range(0, n_rdy, batch_size):
        b_end = min(n_rdy, b_start + batch_size)
        gt_b = gt_r[b_start:b_end]
        gw_b = g_win_r[b_start:b_end]

        g_grid = gt_b[:, None] - back_offsets[None, :]
        valid_win = g_grid >= gw_b[:, None]
        g_safe = np.where(valid_win, g_grid, 0)

        # tau1: argmax s*(MA_lead - MA_camp)/A_tau on [g_win, g_t]
        sc1 = np.where(valid_win, sig_gap[g_safe], -np.inf)
        off1 = np.argmax(sc1, axis=1)
        t1_b = gt_b - off1

        # tau3: argmin coil_width_atr60 on [tau1, g_t] (i.e. back_offsets <= off1)
        in_1_t = back_offsets[None, :] <= off1[:, None]
        sc3 = np.where(in_1_t, sig_coil[g_safe], np.inf)
        off3 = np.argmin(sc3, axis=1)
        t3_b = gt_b - off3

        # tau2: argmin s*slope_lead on [tau1, tau3] (i.e. off3 <= back_offsets <= off1)
        in_1_3 = (back_offsets[None, :] >= off3[:, None]) & in_1_t
        sc2 = np.where(in_1_3, sig_lead_slope[g_safe], np.inf)
        off2 = np.argmin(sc2, axis=1)
        t2_b = gt_b - off2

        tau1_r[b_start:b_end] = t1_b
        tau2_r[b_start:b_end] = t2_b
        tau3_r[b_start:b_end] = t3_b

    # Segment-local anchor coordinates [tau1, tau2, tau3, tau4==cur_local]
    seg_g_start_r = gt_r - dec_local[rdy_indices].astype(np.int64)
    anchors_local_obs[rdy_indices, 0] = (tau1_r - seg_g_start_r).astype(np.int32)
    anchors_local_obs[rdy_indices, 1] = (tau2_r - seg_g_start_r).astype(np.int32)
    anchors_local_obs[rdy_indices, 2] = (tau3_r - seg_g_start_r).astype(np.int32)
    anchors_local_obs[rdy_indices, 3] = dec_local[rdy_indices]

    # Populate 7 slots x K lines x 6 channels one channel at a time (minimal transient RAM)
    inv_p_ac = 1.0 / float(p_ac)
    log_a_t = ws.log_safe_atr60[gt_r]
    span_by_slot: Tuple[np.ndarray, ...] = (
        (tau1_r - g_win_r).astype(np.float64) * inv_p_ac,   # Slot 0
        (gt_r - tau1_r).astype(np.float64) * inv_p_ac,      # Slot 1
        (tau2_r - tau1_r).astype(np.float64) * inv_p_ac,    # Slot 2
        (tau3_r - tau2_r).astype(np.float64) * inv_p_ac,    # Slot 3
        (gt_r - tau3_r).astype(np.float64) * inv_p_ac,      # Slot 4
        (gt_r - tau3_r).astype(np.float64) * inv_p_ac,      # Slot 5
        np.zeros(n_rdy, dtype=np.float64),                  # Slot 6
    )

    is_full11 = k == 11
    point_slots = ((0, g_win_r), (1, tau1_r), (3, tau2_r), (4, tau3_r), (6, gt_r))
    dist_adv_d = ws.dist_adv_bilat[d_idx]
    neg_fb_d = ws.neg_feedback_bilat[d_idx]

    for slot_i, g_slot in point_slots:
        s_rdy = ws.ready_mask[g_slot] if is_full11 else ws.ready_mask[g_slot][:, p_indices]
        src0 = ws.dist_c_pos[g_slot] if is_full11 else ws.dist_c_pos[g_slot][:, p_indices]
        tensor[rdy_indices, slot_i, :, 0] = np.where(s_rdy, sf * src0, 0.0).astype(np.float32)
        src1 = dist_adv_d[g_slot] if is_full11 else dist_adv_d[g_slot][:, p_indices]
        tensor[rdy_indices, slot_i, :, 1] = np.where(s_rdy, src1, 0.0).astype(np.float32)
        src2 = ws.slope_pos[g_slot] if is_full11 else ws.slope_pos[g_slot][:, p_indices]
        tensor[rdy_indices, slot_i, :, 2] = np.where(s_rdy, p_vec[None, :] * sf * src2, 0.0).astype(np.float32)
        src3 = neg_fb_d[g_slot] if is_full11 else neg_fb_d[g_slot][:, p_indices]
        tensor[rdy_indices, slot_i, :, 3] = np.where(s_rdy, src3, 0.0).astype(np.float32)
        if slot_i != 6:
            tensor[rdy_indices, slot_i, :, 4] = np.where(s_rdy, (ws.log_safe_atr60[g_slot] - log_a_t)[:, None], 0.0).astype(np.float32)
            tensor[rdy_indices, slot_i, :, 5] = np.where(s_rdy, span_by_slot[slot_i][:, None], 0.0).astype(np.float32)

    # Interval slots: 2 (mean[tau1, tau2]) and 5 (mean[tau3, g_t]) via O(1) prefix sums
    interval_slots = ((2, tau1_r, tau2_r), (5, tau3_r, gt_r))
    cum_adv_d = ws.cum_dist_adv_bilat[d_idx]
    cum_nf_d = ws.cum_neg_feedback_bilat[d_idx]

    for slot_i, a_iv, b_iv in interval_slots:
        prev_iv = np.maximum(a_iv - 1, 0)
        has_prev = (a_iv > bs_r)[:, None]

        def _rsum(cum_arr: np.ndarray) -> np.ndarray:
            sb = cum_arr[b_iv] if is_full11 else cum_arr[b_iv][:, p_indices]
            sp = cum_arr[prev_iv] if is_full11 else cum_arr[prev_iv][:, p_indices]
            return sb - np.where(has_prev, sp, 0)

        cnt = _rsum(ws.cum_ready_count)
        has_r = cnt > 0
        inv_cnt = np.where(has_r, 1.0 / np.where(has_r, cnt, 1).astype(np.float64), 0.0)

        tensor[rdy_indices, slot_i, :, 0] = (sf * _rsum(ws.cum_dist_c_pos) * inv_cnt).astype(np.float32)
        tensor[rdy_indices, slot_i, :, 1] = (_rsum(cum_adv_d) * inv_cnt).astype(np.float32)
        tensor[rdy_indices, slot_i, :, 2] = (p_vec[None, :] * sf * _rsum(ws.cum_slope_pos) * inv_cnt).astype(np.float32)
        tensor[rdy_indices, slot_i, :, 3] = (_rsum(cum_nf_d) * inv_cnt).astype(np.float32)

        iv_len = (b_iv - a_iv + 1).astype(np.float64)
        mean_log_a = _range_sum_1d(ws.cum_log_safe_atr60, a_iv, b_iv, bs_r) / iv_len
        tensor[rdy_indices, slot_i, :, 4] = np.where(has_r, (mean_log_a - log_a_t)[:, None], 0.0).astype(np.float32)
        tensor[rdy_indices, slot_i, :, 5] = np.where(has_r, span_by_slot[slot_i][:, None], 0.0).astype(np.float32)

    return {
        "tensor": tensor,
        "anchors_local_obs": anchors_local_obs,
        "line_ready_mask": line_ready_mask,
        "anchor_ready": anchor_ready,
    }


# ---------------------------------------------------------------------------
# Core Interface 3: enumerate_coherent_ma_tuples (Pure Geometric Enumeration)
# ---------------------------------------------------------------------------


def enumerate_coherent_ma_tuples(
    k_min: int = 2,
    k_max: int = 6,
    min_ratio: float = 1.20,
    max_ratio: float = 3.6,
    max_period: int = 168,
) -> List[Tuple[int, ...]]:
    """Pure geometric enumeration of coherent MA tuples whose adjacent ratios lie in [min_ratio, max_ratio].

    Note: default min_ratio=1.20 (approved) covers exact 60/50=1.20 with zero hardcoded special cases.
    """
    pool = [p for p in MA_PERIODS_11 if p <= int(max_period)]
    out: List[Tuple[int, ...]] = []

    def _dfs(path: List[int], start_idx: int) -> None:
        if len(path) >= k_min:
            out.append(tuple(path))
        if len(path) == k_max:
            return
        for idx in range(start_idx, len(pool)):
            cand = pool[idx]
            if not path:
                _dfs([cand], idx + 1)
            else:
                ratio = float(cand) / float(path[-1])
                if min_ratio - 1e-12 <= ratio <= max_ratio + 1e-12:
                    _dfs(path + [cand], idx + 1)

    _dfs([], 0)
    out.sort(key=lambda t: (len(t), t))
    return out


# ---------------------------------------------------------------------------
# Stage 3 Synthetic Benchmarks (Gate 2 & Gate 4 Synthetic)
# ---------------------------------------------------------------------------


def _cosine_similarity(u: np.ndarray, v: np.ndarray) -> float:
    uf = np.asarray(u, dtype=np.float64).ravel()
    vf = np.asarray(v, dtype=np.float64).ravel()
    nu = float(np.linalg.norm(uf))
    nv = float(np.linalg.norm(vf))
    if nu == 0.0 or nv == 0.0:
        return 0.0
    return float(np.dot(uf, vf) / (nu * nv))


def _make_washout_segment(
    seg_id: str,
    dwell_bars: int,
    *,
    scale_factor: float = 1.0,
) -> Tuple[SegmentStreamData, int, int, int]:
    """Build synthetic 'impulse rally -> pullback to camp -> narrow coil dwell -> re-ignition' bull-flag sequence.

    Returns (seg, peak_bar_idx, coil_end_idx, reignite_bar_idx).
    """
    closes: List[float] = []
    highs: List[float] = []
    lows: List[float] = []
    opens: List[float] = []

    px = 1000.0
    # Warmup 90 bars gentle steady uptrend so MA35/60 are smoothly aligned and ATR60 is stable
    for i in range(90):
        px += 0.35 * scale_factor
        opens.append(px - 0.15 * scale_factor)
        highs.append(px + 0.90 * scale_factor)
        lows.append(px - 0.90 * scale_factor)
        closes.append(px)

    # Phase 1: Impulse rally (18 bars strong bull surge)
    for i in range(18):
        px += 2.20 * scale_factor
        opens.append(px - 1.00 * scale_factor)
        highs.append(px + 0.60 * scale_factor)
        lows.append(px - 1.30 * scale_factor)
        closes.append(px)
    peak_idx = len(closes) - 1  # bar 107

    # Phase 2: Pullback toward camp MA35 (10 bars)
    for i in range(10):
        px -= 1.00 * scale_factor
        opens.append(px + 0.50 * scale_factor)
        highs.append(px + 0.90 * scale_factor)
        lows.append(px - 0.60 * scale_factor)
        closes.append(px)

    # Phase 3: Narrow coil dwell (3 vs 19 bars) drifting gently along camp support
    coil_base = px
    for i in range(dwell_bars):
        px = coil_base + 0.25 * scale_factor * i + (0.10 if (i % 2 == 0) else -0.10) * scale_factor
        opens.append(px - 0.10 * scale_factor)
        highs.append(px + 0.85 * scale_factor)
        lows.append(px - 0.85 * scale_factor)
        closes.append(px)
    coil_end_idx = len(closes) - 1

    # Phase 4: Re-ignition breakout (10 bars upward acceleration)
    for i in range(10):
        px += 2.20 * scale_factor
        opens.append(px - 1.00 * scale_factor)
        highs.append(px + 0.60 * scale_factor)
        lows.append(px - 1.30 * scale_factor)
        closes.append(px)
    reignite_idx = len(closes) - 1

    n = len(closes)
    seg = compute_segment_stream(
        segment_id=seg_id,
        symbol="SYNTH.W",
        contract_id="SYNTH.W01",
        d10_segment_seq=1,
        tick_size=0.1,
        bar_idx_in_segment=list(range(n)),
        open_ts=list(range(0, n * 1800, 1800)),
        close_ts=list(range(1800, (n + 1) * 1800, 1800)),
        available_at=list(range(1800, (n + 1) * 1800, 1800)),
        open_prices=opens,
        high_prices=highs,
        low_prices=lows,
        close_prices=closes,
        valid_ohlc=[True] * n,
        gap_break=[False] * n,
        decision_eligible=[True] * n,
    )
    return seg, peak_idx, coil_end_idx, reignite_idx


def run_gate2_elastic_phase_alignment() -> Dict[str, Any]:
    """Gate 2: Fast washout (3-bar coil) vs slow washout (19-bar coil) + self-similar amplitude scale test."""
    periods = (5, 10, 20, 35, 50, 60)
    seg_fast, pk_f, ce_f, trig_f = _make_washout_segment("SYNTH.FAST|01", dwell_bars=3, scale_factor=1.0)
    seg_slow, pk_s, ce_s, trig_s = _make_washout_segment("SYNTH.SLOW|01", dwell_bars=19, scale_factor=1.0)
    seg_scaled, _, _, trig_sc = _make_washout_segment("SYNTH.SCALED|01", dwell_bars=19, scale_factor=3.5)

    ws_fast = CascadeFoundationWorkspace.from_segments([seg_fast])
    ws_slow = CascadeFoundationWorkspace.from_segments([seg_slow])
    ws_scaled = CascadeFoundationWorkspace.from_segments([seg_scaled])

    pw_fast = extract_phase_warp_tensor(ws_fast, periods, 1)
    pw_slow = extract_phase_warp_tensor(ws_slow, periods, 1)
    pw_scaled = extract_phase_warp_tensor(ws_scaled, periods, 1)

    # Non-duration 5 channels: tensor[trig, :, :, 0:5]
    t_fast = pw_fast["tensor"][trig_f, :, :, :5]
    t_slow = pw_slow["tensor"][trig_s, :, :, :5]
    t_scaled = pw_scaled["tensor"][trig_sc, :, :, :5]

    cos_fast_vs_slow = _cosine_similarity(t_fast, t_slow)
    cos_slow_vs_scaled = _cosine_similarity(t_slow, t_scaled)

    # Fixed uniform sliding-window baseline (7 equally spaced slots across [trig - 50, trig] for same 5 channels)
    def _uniform_window_5ch(ws: CascadeFoundationWorkspace, trig: int) -> np.ndarray:
        p_idx = np.array([_MA_TO_IDX[p] for p in periods], dtype=np.int64)
        p_vec = np.array(periods, dtype=np.float64)
        slots = np.linspace(trig - 50, trig, 7).round().astype(np.int64)
        out = np.zeros((7, len(periods), 5), dtype=np.float64)
        log_at = ws.log_safe_atr60[trig]
        for si, g in enumerate(slots):
            out[si, :, 0] = ws.dist_c_pos[g, p_idx]
            out[si, :, 1] = ws.dist_adv_bilat[0, g, p_idx]
            out[si, :, 2] = p_vec * ws.slope_pos[g, p_idx]
            out[si, :, 3] = ws.neg_feedback_bilat[0, g, p_idx]
            out[si, :, 4] = ws.log_safe_atr60[g] - log_at
        return out

    cos_uniform_baseline = _cosine_similarity(_uniform_window_5ch(ws_fast, trig_f), _uniform_window_5ch(ws_slow, trig_s))

    # Anchor alignment checks: Slot 1 (tau1) near impulse peak, Slot 4 (tau3) inside/near coil trough
    a_fast = [int(x) for x in pw_fast["anchors_local_obs"][trig_f]]
    a_slow = [int(x) for x in pw_slow["anchors_local_obs"][trig_s]]
    peak_aligned_fast = abs(a_fast[0] - pk_f) <= 4
    peak_aligned_slow = abs(a_slow[0] - pk_s) <= 4
    coil_aligned_fast = (pk_f < a_fast[2] <= trig_f) and (abs(a_fast[2] - ce_f) <= 7)
    coil_aligned_slow = (pk_s < a_slow[2] <= trig_s) and (abs(a_slow[2] - ce_s) <= 7)

    passed = (
        cos_fast_vs_slow >= GATE2_MIN_COSINE_SIM
        and cos_fast_vs_slow > cos_uniform_baseline + 0.05
        and cos_slow_vs_scaled >= 0.999
        and peak_aligned_fast
        and peak_aligned_slow
        and coil_aligned_fast
        and coil_aligned_slow
    )
    return {
        "periods": list(periods),
        "fast_dwell_bars": 3,
        "slow_dwell_bars": 19,
        "fast_anchors_local": a_fast,
        "slow_anchors_local": a_slow,
        "fast_peak_and_coil_end": [pk_f, ce_f, trig_f],
        "slow_peak_and_coil_end": [pk_s, ce_s, trig_s],
        "phase_warp_cosine_fast_vs_slow": round(cos_fast_vs_slow, 6),
        "uniform_window_baseline_cosine": round(cos_uniform_baseline, 6),
        "cosine_gain_over_uniform": round(cos_fast_vs_slow - cos_uniform_baseline, 6),
        "self_similar_scale_cosine": round(cos_slow_vs_scaled, 6),
        "peak_aligned_to_slot1": peak_aligned_fast and peak_aligned_slow,
        "coil_trough_aligned_to_slot4": coil_aligned_fast and coil_aligned_slow,
        "passed": passed,
    }


def run_gate4_synthetic_abort_and_ebb() -> Dict[str, Any]:
    """Gate 4 synthetic check: verify coil_abort_break==1, coil_dwell_streak>0, and ebb_ordered_stage 0->1->2->3."""
    periods = (5, 10, 20, 35)
    # Part A: Coil abort break sequence: steady base uptrend -> tight coil dwell -> sudden sharp breakdown below MA20
    closes_a: List[float] = []
    highs_a: List[float] = []
    lows_a: List[float] = []
    opens_a: List[float] = []
    px = 1000.0
    for i in range(95):
        px += 0.6
        opens_a.append(px - 0.2)
        highs_a.append(px + 0.8)
        lows_a.append(px - 0.8)
        closes_a.append(px)
    # 12 bars narrow coil right on MA20 so coil_dwell_streak builds and coil_dwell_ratio >= 0.30
    coil_px = px
    for i in range(12):
        px = coil_px + (0.05 if i % 2 == 0 else -0.05)
        opens_a.append(coil_px)
        highs_a.append(px + 0.15)
        lows_a.append(px - 0.15)
        closes_a.append(px)
    # 10 bars sharp abort breakdown -> (MA10, MA20) breaks non-ordered & s*dist_c_20 < -0.35
    for i in range(10):
        px -= 3.0
        opens_a.append(px + 1.5)
        highs_a.append(px + 1.7)
        lows_a.append(px - 0.3)
        closes_a.append(px)
    na = len(closes_a)
    seg_a = compute_segment_stream(
        segment_id="SYNTH.ABORT|01", symbol="SYNTH.A", contract_id="SYNTH.A01",
        d10_segment_seq=1, tick_size=0.1,
        bar_idx_in_segment=list(range(na)), open_ts=list(range(0, na * 1800, 1800)),
        close_ts=list(range(1800, (na + 1) * 1800, 1800)), available_at=list(range(1800, (na + 1) * 1800, 1800)),
        open_prices=opens_a, high_prices=highs_a, low_prices=lows_a, close_prices=closes_a,
        valid_ohlc=[True] * na, gap_break=[False] * na, decision_eligible=[True] * na,
    )
    ws_a = CascadeFoundationWorkspace.from_segments([seg_a])
    res_a = eval_ma_cascade(ws_a, periods, 1)
    max_dwell_streak = int(np.max(res_a["coil_dwell_streak"]))
    abort_hits = int(np.sum(res_a["coil_abort_break"] == 1))

    # Part B: Ebb ordered stage progression 0 -> 1 -> 2 -> 3
    closes_b: List[float] = []
    highs_b: List[float] = []
    lows_b: List[float] = []
    opens_b: List[float] = []
    px = 1000.0
    # Bars 0..84: steady accelerating uptrend (stage 0)
    for i in range(85):
        step = 1.0 + 0.04 * i
        px += step
        opens_b.append(px - 0.5)
        highs_b.append(px + 0.6)
        lows_b.append(px - 0.8)
        closes_b.append(px)
    # Bars 85..92: clear deceleration (still rising gently -> slope_5 < slope_20 while slope_20 > 0 -> ebb1=1, stage=1)
    for i in range(8):
        px += 0.25
        opens_b.append(px - 0.1)
        highs_b.append(px + 0.5)
        lows_b.append(px - 0.5)
        closes_b.append(px)
    # Bars 93..98: lead rolls over (small declines -> slope_5 <= 0 -> ebb2=1, stage=2)
    for i in range(6):
        px -= 1.2
        opens_b.append(px + 0.6)
        highs_b.append(px + 0.9)
        lows_b.append(px - 0.4)
        closes_b.append(px)
    # Bars 99..115: mid & camp break down (steep drop -> slope_10 <= 0 & close < MA20 -> ebb3=1, stage=3)
    for i in range(17):
        px -= 4.5
        opens_b.append(px + 2.0)
        highs_b.append(px + 2.2)
        lows_b.append(px - 0.5)
        closes_b.append(px)
    nb = len(closes_b)
    seg_b = compute_segment_stream(
        segment_id="SYNTH.EBB|01", symbol="SYNTH.E", contract_id="SYNTH.E01",
        d10_segment_seq=1, tick_size=0.1,
        bar_idx_in_segment=list(range(nb)), open_ts=list(range(0, nb * 1800, 1800)),
        close_ts=list(range(1800, (nb + 1) * 1800, 1800)), available_at=list(range(1800, (nb + 1) * 1800, 1800)),
        open_prices=opens_b, high_prices=highs_b, low_prices=lows_b, close_prices=closes_b,
        valid_ohlc=[True] * nb, gap_break=[False] * nb, decision_eligible=[True] * nb,
    )
    ws_b = CascadeFoundationWorkspace.from_segments([seg_b])
    res_b = eval_ma_cascade(ws_b, periods, 1)
    stages_b = res_b["ebb_ordered_stage"]

    # Find first occurrence of stages 0 (after warmup bar 65), 1, 2, 3
    idx_s0 = [i for i in range(65, nb) if int(stages_b[i]) == 0]
    idx_s1 = [i for i in range(65, nb) if int(stages_b[i]) == 1]
    idx_s2 = [i for i in range(65, nb) if int(stages_b[i]) == 2]
    idx_s3 = [i for i in range(65, nb) if int(stages_b[i]) == 3]
    ordered_progression = (
        bool(idx_s0 and idx_s1 and idx_s2 and idx_s3)
        and (idx_s0[0] < idx_s1[0] < idx_s2[0] < idx_s3[0])
    )

    passed = (max_dwell_streak >= 5) and (abort_hits >= 1) and ordered_progression
    return {
        "max_coil_dwell_streak": max_dwell_streak,
        "coil_abort_break_hits": abort_hits,
        "ebb_first_bar_0_1_2_3": [
            idx_s0[0] if idx_s0 else -1,
            idx_s1[0] if idx_s1 else -1,
            idx_s2[0] if idx_s2 else -1,
            idx_s3[0] if idx_s3 else -1,
        ],
        "ebb_ordered_0_1_2_3_progression": ordered_progression,
        "passed": passed,
    }


# ---------------------------------------------------------------------------
# Full Stage 3 Audit Runner (Gates 1, 2, 3, 4 + Census)
# ---------------------------------------------------------------------------


def run_stage3_audit(
    *,
    repo_root: Path = REPO_ROOT,
    card_root: Path = CARD_ROOT,
    firewall: Optional[RuntimeInputFirewall] = None,
    get_rss_mb_fn: Any = None,
) -> Dict[str, Any]:
    """Execute complete Stage 3 verification across Gates 1, 2, 3, 4 and emit audit metrics."""
    repo_root = Path(repo_root).resolve()
    card_root = Path(card_root).resolve()

    rss_before_ws = float(get_rss_mb_fn()) if get_rss_mb_fn is not None else 0.0
    t_ws0 = time.perf_counter()
    ws = CascadeFoundationWorkspace.from_disk(card_root=card_root, firewall=firewall)
    ws_load_sec = time.perf_counter() - t_ws0
    rss_after_ws = float(get_rss_mb_fn()) if get_rss_mb_fn is not None else 0.0
    ws_bytes_mb = ws.estimated_mb()
    ws_rss_delta_mb = max(0.0, rss_after_ws - rss_before_ws)

    # 0. Coherent tuple enumeration check
    coherent_tuples = enumerate_coherent_ma_tuples()
    coherent_set = set(coherent_tuples)
    missing_req_tuples = [list(t) for t in REQUIRED_COHERENT_TUPLES_8 if t not in coherent_set]
    tuples_by_k: Dict[str, int] = {}
    for t in coherent_tuples:
        kk = str(len(t))
        tuples_by_k[kk] = tuples_by_k.get(kk, 0) + 1
    enum_report = {
        "params": {"k_min": 2, "k_max": 6, "min_ratio": 1.20, "max_ratio": 3.6, "max_period": 168},
        "total_tuples": len(coherent_tuples),
        "counts_by_k": tuples_by_k,
        "required_8_all_present": len(missing_req_tuples) == 0,
        "missing_required_tuples": missing_req_tuples,
        "sample_tuples": [list(t) for t in coherent_tuples[:12]],
        "passed": len(missing_req_tuples) == 0 and len(coherent_tuples) > 0,
    }

    # -----------------------------------------------------------------------
    # Gate 1: K in {2,3,4,5,6,11} bilateral full run, zero NaN/Inf, K=11 61..600 check, latency & memory
    # Gate 3: Slot 1 vs Slot 6 ch0..ch3 variance balance [0.50, 2.00]
    # -----------------------------------------------------------------------
    always_finite_keys = (
        "base_age_norm",
        "base_min_margin_atr60",
        "coil_width_atr60",
        "coil_hold_score",
        "coil_dwell_ratio",
        "fan_order_agreement",
        "adjacent_ordered_turn_ratio",
        "camp_neg_feedback",
    )
    conditional_float_keys = ("lead_to_camp_lag_ratio", "follow_gain_lead_to_camp")

    eval_times_ms: List[float] = []
    pw_times_ms: List[float] = []
    gate1_per_k: Dict[str, Any] = {}
    gate1_total_nan = 0
    gate1_total_inf = 0
    gate1_k11_mid_streak_ok = False

    gate3_per_k: Dict[str, Any] = {}
    gate3_all_in_bounds = True

    dec_streak = ws.obs_streak_valid[ws.dec_global_obs_idx]
    k11_mid_mask = (dec_streak >= 61) & (dec_streak < 601)

    for tup in GATE1_K_SAMPLES_6:
        k_len = len(tup)
        k_label = f"K{k_len}_{'_'.join(str(x) for x in tup)}"
        k_entry: Dict[str, Any] = {"periods": list(tup), "directions": {}}

        for d_int in DIRECTIONS_2:
            d_key = "+1" if d_int == 1 else "-1"
            t0 = time.perf_counter()
            ev_res = eval_ma_cascade(ws, tup, d_int)
            ev_ms = (time.perf_counter() - t0) * 1000.0
            eval_times_ms.append(ev_ms)

            rdy = ev_res["subset_ready"]
            ev_nan = 0
            ev_inf = 0
            for fk in always_finite_keys:
                v = ev_res[fk][rdy]
                ev_nan += int(np.sum(np.isnan(v)))
                ev_inf += int(np.sum(np.isinf(v)))
            for fk in conditional_float_keys:
                v = ev_res[fk]
                ev_inf += int(np.sum(np.isinf(v)))

            n_rdy_bars = max(1, int(np.sum(rdy)))
            ev_stats = {
                "subset_ready_bars": int(np.sum(rdy)),
                "full_k_ready_bars": int(np.sum(ev_res["full_k_ready"])),
                "eval_ms": round(ev_ms, 2),
                "eval_ready_nan": ev_nan,
                "eval_inf": ev_inf,
                "coil_dwell_ge3_rate": round(float(np.sum(rdy & (ev_res["coil_dwell_streak"] >= 3))) / n_rdy_bars, 4),
                "coil_abort_break_count": int(np.sum(ev_res["coil_abort_break"] == 1)),
                "ebb_stage1_plus_rate": round(float(np.sum(rdy & (ev_res["ebb_ordered_stage"] >= 1))) / n_rdy_bars, 4),
                "ebb_stage3_count": int(np.sum(ev_res["ebb_ordered_stage"] == 3)),
            }
            mid_sub_rdy_all_true = bool(np.all(rdy[k11_mid_mask])) if (k_len == 11 and d_int == 1) else False
            del ev_res, rdy

            t1 = time.perf_counter()
            pw_res = extract_phase_warp_tensor(ws, tup, d_int)
            pw_ms = (time.perf_counter() - t1) * 1000.0
            pw_times_ms.append(pw_ms)

            tens = pw_res["tensor"]
            ar = pw_res["anchor_ready"]
            lrm = pw_res["line_ready_mask"]
            anc = pw_res["anchors_local_obs"]

            pw_nan = int(np.sum(np.isnan(tens)))
            pw_inf = int(np.sum(np.isinf(tens)))
            pulse_top_cnt = int(np.sum(ar & (anc[:, 0] == anc[:, 3])))
            gate1_total_nan += ev_nan + pw_nan
            gate1_total_inf += ev_inf + pw_inf

            # K=11 check on 61 <= streak < 601 bars
            if k_len == 11 and d_int == 1:
                mid_ar_all_true = bool(np.all(ar[k11_mid_mask]))
                mid_first7_all_true = bool(np.all(lrm[k11_mid_mask, :7]))
                mid_ma600_all_false = bool(np.all(~lrm[k11_mid_mask, 10]))
                mid_ma300_partial = bool(np.any(~lrm[k11_mid_mask, 9]) and np.any(lrm[k11_mid_mask, 9]))
                gate1_k11_mid_streak_ok = (
                    mid_ar_all_true
                    and mid_sub_rdy_all_true
                    and mid_first7_all_true
                    and mid_ma600_all_false
                    and mid_ma300_partial
                )

            # Gate 3: Slot 1 vs Slot 6 mean std ratio across ch0..ch3 on fully ready lines
            full_ar = ar & np.all(lrm, axis=1)
            s1_dyn = tens[full_ar, 1, :, :4].astype(np.float64)
            s6_dyn = tens[full_ar, 6, :, :4].astype(np.float64)
            std_s1 = np.std(s1_dyn, axis=(0, 1))  # per channel ch0..ch3
            std_s6 = np.std(s6_dyn, axis=(0, 1))
            del s1_dyn, s6_dyn
            mean_std_ratio = float(np.mean(std_s1 / np.maximum(std_s6, 1e-12)))
            in_bounds = GATE3_STD_RATIO_BOUNDS[0] <= mean_std_ratio <= GATE3_STD_RATIO_BOUNDS[1]
            gate3_all_in_bounds = gate3_all_in_bounds and in_bounds
            gate3_per_k[f"{k_label}_{d_key}"] = {
                "valid_bars": int(np.sum(full_ar)),
                "slot1_ch0_3_std": [round(float(x), 4) for x in std_s1],
                "slot6_ch0_3_std": [round(float(x), 4) for x in std_s6],
                "mean_std_ratio_slot1_over_slot6": round(mean_std_ratio, 4),
                "passed": in_bounds,
            }

            ev_stats["phase_warp_ms"] = round(pw_ms, 2)
            ev_stats["tensor_nan"] = pw_nan
            ev_stats["tensor_inf"] = pw_inf
            ev_stats["pulse_top_tau1_eq_gt_bars"] = pulse_top_cnt
            k_entry["directions"][d_key] = ev_stats
            del pw_res, tens, ar, lrm, anc
            if k_len >= 6:
                gc.collect()
        gate1_per_k[k_label] = k_entry

    mean_eval_ms = float(np.mean(eval_times_ms))
    mean_pw_ms = float(np.mean(pw_times_ms))
    rss_after_g1 = float(get_rss_mb_fn()) if get_rss_mb_fn is not None else 0.0

    gate1_report = {
        "workspace_arrays_mb": round(ws_bytes_mb, 2),
        "workspace_rss_delta_mb": round(ws_rss_delta_mb, 2),
        "workspace_budget_mb": WORKSPACE_MAX_BYTES_MB,
        "workspace_load_sec": round(ws_load_sec, 3),
        "loaded_npz_key_count": len(ws.loaded_npz_keys),
        "peak_rss_after_gate1_mb": round(rss_after_g1, 2),
        "peak_rss_budget_mb": S3_MAX_PEAK_RSS_MB,
        "mean_eval_cascade_ms": round(mean_eval_ms, 2),
        "eval_target_mean_ms": EVAL_TARGET_MEAN_MS,
        "mean_phase_warp_ms": round(mean_pw_ms, 2),
        "total_nan_count": gate1_total_nan,
        "total_inf_count": gate1_total_inf,
        "k11_61_to_600_mask_verified": gate1_k11_mid_streak_ok,
        "per_k_census": gate1_per_k,
        "passed": (
            ws_bytes_mb <= WORKSPACE_MAX_BYTES_MB
            and ws_rss_delta_mb <= WORKSPACE_MAX_BYTES_MB
            and rss_after_g1 <= S3_MAX_PEAK_RSS_MB
            and mean_eval_ms <= EVAL_TARGET_MEAN_MS
            and gate1_total_nan == 0
            and gate1_total_inf == 0
            and gate1_k11_mid_streak_ok
        ),
    }

    gate3_report = {
        "bounds": list(GATE3_STD_RATIO_BOUNDS),
        "per_k_direction": gate3_per_k,
        "passed": gate3_all_in_bounds,
    }

    # Release full workspace before loading 12 segments for Gate 4 mirror & 30-cutoff tampering to keep peak RSS low!
    del ws
    gc.collect()

    # -----------------------------------------------------------------------
    # Gate 2: Fast vs Slow Washout Elastic Phase Alignment
    # -----------------------------------------------------------------------
    gate2_report = run_gate2_elastic_phase_alignment()

    # -----------------------------------------------------------------------
    # Gate 4: Synthetic Abort/Ebb + >=10 Real Segment Mirror (K=2,4,6) + 30-Cutoff Tampering
    # -----------------------------------------------------------------------
    gate4_synth = run_gate4_synthetic_abort_and_ebb()

    # Stream all 106 segments once cleanly through firewall to pick 12 mirror segs + 30 tampering segs
    all_segments = list(iter_aligned_segments(repo_root=repo_root, firewall=firewall))

    segs_by_sym: Dict[str, List[SegmentStreamData]] = {}
    for seg in all_segments:
        segs_by_sym.setdefault(seg.symbol, []).append(seg)
    mirror_segs: List[SegmentStreamData] = []
    for sym in sorted(segs_by_sym.keys()):
        mirror_segs.append(sorted(segs_by_sym[sym], key=lambda s: -s.n_observed)[0])
    picked_ids = {s.segment_id for s in mirror_segs}
    for seg in all_segments:
        if seg.segment_id not in picked_ids and bool(np.any(seg.gap_break)):
            mirror_segs.append(seg)
            picked_ids.add(seg.segment_id)
    for seg in sorted(all_segments, key=lambda s: -s.n_observed):
        if len(mirror_segs) >= 12:
            break
        if seg.segment_id not in picked_ids:
            mirror_segs.append(seg)
            picked_ids.add(seg.segment_id)

    ws_orig = CascadeFoundationWorkspace.from_segments(mirror_segs)
    ws_flip = CascadeFoundationWorkspace.from_segments([flip_segment_prices(s) for s in mirror_segs])

    mirror_tuples_3 = ((5, 10), (10, 20, 35, 60), (5, 10, 20, 35, 50, 60))
    m_f64_max_err = 0.0
    m_int_bool_null_diff = 0
    m_f32_tens_max_err = 0.0
    m_anchor_diff = 0

    for tup in mirror_tuples_3:
        eo = eval_ma_cascade(ws_orig, tup, -1)
        ef = eval_ma_cascade(ws_flip, tup, 1)
        for key in eo:
            v0, v1 = eo[key], ef[key]
            if np.issubdtype(v0.dtype, np.floating):
                n0, n1 = np.isnan(v0), np.isnan(v1)
                m_int_bool_null_diff += int(np.sum(n0 != n1))
                vb = (~n0) & (~n1)
                if np.any(vb):
                    m_f64_max_err = max(m_f64_max_err, float(np.max(np.abs(v0[vb] - v1[vb]))))
            else:
                m_int_bool_null_diff += int(np.sum(v0 != v1))

        po = extract_phase_warp_tensor(ws_orig, tup, -1)
        pf = extract_phase_warp_tensor(ws_flip, tup, 1)
        m_anchor_diff += int(np.sum(po["anchors_local_obs"] != pf["anchors_local_obs"]))
        m_int_bool_null_diff += int(np.sum(po["line_ready_mask"] != pf["line_ready_mask"]))
        m_f32_tens_max_err = max(m_f32_tens_max_err, float(np.max(np.abs(po["tensor"] - pf["tensor"]))))

    del ws_orig, ws_flip
    gc.collect()

    # 30-cutoff future tampering zero-leakage test across 30 real segments
    eligible_g4 = [s for s in all_segments if s.n_observed >= 200]
    step_s = max(1, len(eligible_g4) // GATE4_NUM_CUTOFFS)
    tam_segs = eligible_g4[::step_s][:GATE4_NUM_CUTOFFS]
    assert len(tam_segs) == GATE4_NUM_CUTOFFS

    tam_tuples = ((5, 10), (10, 20, 35, 60), (5, 10, 20, 35, 50, 60))
    t_eval_max_diff = 0.0
    t_tens_max_diff = 0.0
    t_int_bool_null_diff = 0

    for c_i, seg in enumerate(tam_segs):
        frac = 0.25 + 0.55 * ((c_i % 6) / 5.0)
        t0 = max(70, min(seg.n_observed - 25, int(seg.n_observed * frac)))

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

        seg_t = compute_segment_stream(
            segment_id=seg.segment_id, symbol=seg.symbol, contract_id=seg.contract_id,
            d10_segment_seq=seg.d10_segment_seq, tick_size=seg.tick_size,
            bar_idx_in_segment=seg.bar_idx_in_segment, open_ts=seg.open_ts,
            close_ts=seg.close_ts, available_at=seg.available_at,
            open_int=o_tam, high_int=h_tam, low_int=l_tam, close_int=c_tam,
            valid_ohlc=seg.valid_ohlc, gap_break=seg.gap_break,
            decision_eligible=seg.decision_eligible, decision_bar_ids=list(seg.decision_bar_ids),
        )
        ws_o = CascadeFoundationWorkspace.from_segments([seg])
        ws_t = CascadeFoundationWorkspace.from_segments([seg_t])
        pref_dec = ws_o.decision_local_obs_idx <= t0
        if not np.any(pref_dec):
            continue

        tup_c = tam_tuples[c_i % len(tam_tuples)]
        for d_int in DIRECTIONS_2:
            eo = eval_ma_cascade(ws_o, tup_c, d_int)
            et = eval_ma_cascade(ws_t, tup_c, d_int)
            for key in eo:
                v0, v1 = eo[key][pref_dec], et[key][pref_dec]
                if np.issubdtype(v0.dtype, np.floating):
                    n0, n1 = np.isnan(v0), np.isnan(v1)
                    t_int_bool_null_diff += int(np.sum(n0 != n1))
                    vb = (~n0) & (~n1)
                    if np.any(vb):
                        t_eval_max_diff = max(t_eval_max_diff, float(np.max(np.abs(v0[vb] - v1[vb]))))
                else:
                    t_int_bool_null_diff += int(np.sum(v0 != v1))

            po = extract_phase_warp_tensor(ws_o, tup_c, d_int)
            pt = extract_phase_warp_tensor(ws_t, tup_c, d_int)
            t_int_bool_null_diff += int(np.sum(po["anchors_local_obs"][pref_dec] != pt["anchors_local_obs"][pref_dec]))
            t_int_bool_null_diff += int(np.sum(po["line_ready_mask"][pref_dec] != pt["line_ready_mask"][pref_dec]))
            t_tens_max_diff = max(t_tens_max_diff, float(np.max(np.abs(po["tensor"][pref_dec] - pt["tensor"][pref_dec]))))

    gate4_report = {
        "synthetic_abort_and_ebb": gate4_synth,
        "bilateral_mirror_check": {
            "segments_tested_count": len(mirror_segs),
            "min_segments_required": GATE4_MIN_SEGMENTS,
            "tuples_tested": [list(t) for t in mirror_tuples_3],
            "float64_feature_max_abs_error": m_f64_max_err,
            "float64_tolerance": GATE4_FLOAT64_MIRROR_TOL,
            "int_bool_null_diff_count": m_int_bool_null_diff,
            "anchor_diff_count": m_anchor_diff,
            "float32_tensor_max_abs_error": m_f32_tens_max_err,
            "float32_tolerance": GATE4_FLOAT32_MIRROR_TOL,
            "passed": (
                len(mirror_segs) >= GATE4_MIN_SEGMENTS
                and m_f64_max_err <= GATE4_FLOAT64_MIRROR_TOL
                and m_int_bool_null_diff == 0
                and m_anchor_diff == 0
                and m_f32_tens_max_err <= GATE4_FLOAT32_MIRROR_TOL
            ),
        },
        "causal_prefix_tampering_30": {
            "cutoffs_tested": len(tam_segs),
            "eval_prefix_max_abs_diff": t_eval_max_diff,
            "tensor_prefix_max_abs_diff": t_tens_max_diff,
            "int_bool_null_diff_count": t_int_bool_null_diff,
            "passed": (
                len(tam_segs) == GATE4_NUM_CUTOFFS
                and t_eval_max_diff == 0.0
                and t_tens_max_diff == 0.0
                and t_int_bool_null_diff == 0
            ),
        },
        "passed": False,
    }
    gate4_report["passed"] = (
        gate4_synth["passed"]
        and gate4_report["bilateral_mirror_check"]["passed"]
        and gate4_report["causal_prefix_tampering_30"]["passed"]
    )

    rss_final = float(get_rss_mb_fn()) if get_rss_mb_fn is not None else 0.0
    if rss_final > S3_MAX_PEAK_RSS_MB:
        gate1_report["passed"] = False

    all_passed = (
        enum_report["passed"]
        and gate1_report["passed"]
        and gate2_report["passed"]
        and gate3_report["passed"]
        and gate4_report["passed"]
    )

    return {
        "coherent_tuple_enumeration": enum_report,
        "gate1_variable_k_zero_nan_latency_memory": gate1_report,
        "gate2_elastic_phase_alignment": gate2_report,
        "gate3_slot1_vs_slot6_variance_balance": gate3_report,
        "gate4_abort_ebb_mirror_and_tampering": gate4_report,
        "all_passed": all_passed,
    }
