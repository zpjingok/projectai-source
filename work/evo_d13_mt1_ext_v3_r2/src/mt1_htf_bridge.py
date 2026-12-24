"""Zero-fixed-pair multi-level causal HTF bridge & zero-redundancy anchor cache
for D13-MT1-EXT-V3-02 (V2.3).

Core Stage 1 closed-form Running_HTF math is 100% conserved from V2.2:
1. Pure close_ts alignment ONLY for any same-symbol & same-contract (LTF, HTF) pair.
2. Same-timestamp close idempotence gate:
   has_running_htf = (tau > htf_close_ts[u_last]). When tau == htf_close_ts[u_last],
   Running_HTF === Confirmed_HTF[u_last] without double-pushing C_tau.
3. Zero-redundancy single-side HTFAnchorCache:
   Stores ONLY (close_ts, contract_vocab, contract_code, obs_block_id, streak_valid,
   close_int, safe_atr60_int, sma11_int). STRICTLY FORBIDS redundant [N, 11] c_roll11 matrix;
   rollout price is indexed O(1) directly from 1D close_int[u_last - p + 1] under same-block lock.
4. Universal multi-level pyramid API:
   eval_dynamic_htf_bridge(ltf, htf_anchors_list, periods=...) dynamically evaluates ANY
   single or multi-level higher timeframe tuple (e.g. 10m -> (30m, 120m, 1d) or
   5m -> (15m, 60m, 240m)) in O(N) vectorized time per level.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

import numpy as np

from .binding_mt1_v3 import (
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    REPO_ROOT,
    TIMEFRAME_SECONDS,
    RuntimeInputFirewall,
)
from .mt1_stream_loader import (
    GAP_CLASS_DATA_GAP_OR_ROLL,
    ObsBlockStream,
    load_mt4_oilusd_stream,
    load_tq_contract_stream,
)

_POST_INVALID_REASON = "POST_INVALID_RESTART"

HTF_ANCHOR_CACHE_TFS_11: Tuple[str, ...] = (
    "10m",
    "15m",
    "30m",
    "60m",
    "120m",
    "240m",
    "1d",
    "H4",
    "D1",
    "2d",
    "W1",
)
HTF_ANCHOR_CACHE_MAX_TOTAL_MB: float = 120.0
HTF_ANCHOR_CACHE_MAX_TOTAL_BYTES: int = int(HTF_ANCHOR_CACHE_MAX_TOTAL_MB * 1024 * 1024)
HTF_ANCHOR_REQUIRED_KEYS: Tuple[str, ...] = (
    "timeframe",
    "periods",
    "contract_vocab",
    "contract_code",
    "close_ts",
    "obs_block_id",
    "streak_valid",
    "close_int",
    "safe_atr60_int",
    "sma11_int",
)


@dataclass
class HTFAnchorCache:
    """Zero-redundancy single-side HTF anchor cache for O(N) dynamic multi-level bridging.

    Strictly omits any redundant [N, 11] c_roll11 matrix; rollout price C_roll is indexed O(1)
    from 1D close_int[u_last - p + 1] after verifying obs_block_id parity.
    """

    timeframe: str
    timeframe_sec: int
    periods: Tuple[int, ...]
    contract_vocab: Tuple[str, ...]
    contract_code: np.ndarray     # int16[N]
    close_ts: np.ndarray          # int64[N]
    obs_block_id: np.ndarray      # int32[N] (globally unique per contract inside partition; -1 invalid)
    streak_valid: np.ndarray      # int32[N] (0 invalid, 1+ inside block)
    close_int: np.ndarray         # int64[N]
    safe_atr60_int: np.ndarray    # float64[N]
    sma11_int: np.ndarray         # float64[N, len(periods)]

    @property
    def n_bars(self) -> int:
        return int(self.close_ts.shape[0])

    @property
    def max_close_ts(self) -> Optional[int]:
        return int(np.max(self.close_ts)) if self.n_bars > 0 else None


@dataclass
class HTFBridgeResult:
    """Aligned dual-track Confirmed_HTF + Running_HTF output on every LTF bar (canonical s = +1)."""

    symbol: str
    ltf_timeframe: str
    htf_timeframe: str
    periods: Tuple[int, ...]
    n_ltf: int
    n_htf: int
    max_ltf_close_ts: Optional[int]
    max_htf_close_ts: Optional[int]

    ltf_close_ts: np.ndarray
    u_last: np.ndarray
    htf_ready: np.ndarray
    has_running_htf: np.ndarray
    ltf_window_clean: np.ndarray

    confirmed_close_ts: np.ndarray
    confirmed_obs_block_id: np.ndarray
    confirmed_streak_valid: np.ndarray
    confirmed_atr60_denom_int: np.ndarray
    confirmed_close_int: np.ndarray

    run_bar_count: np.ndarray
    run_open_int: np.ndarray
    run_high_int: np.ndarray
    run_low_int: np.ndarray
    run_close_int: np.ndarray

    confirmed_ready: Dict[int, np.ndarray]
    confirmed_vel_ready: Dict[int, np.ndarray]
    confirmed_sma_int: Dict[int, np.ndarray]
    confirmed_i_act: Dict[int, np.ndarray]
    confirmed_i_drop: Dict[int, np.ndarray]
    confirmed_vel: Dict[int, np.ndarray]
    confirmed_dist_c: Dict[int, np.ndarray]

    running_ready: Dict[int, np.ndarray]
    running_vel_ready: Dict[int, np.ndarray]
    sma_run_int: Dict[int, np.ndarray]
    i_act_run: Dict[int, np.ndarray]
    i_drop_open: Dict[int, np.ndarray]
    vel_run: Dict[int, np.ndarray]
    dist_c_run: Dict[int, np.ndarray]

    def directional_running(self, period: int, direction: int) -> Dict[str, np.ndarray]:
        """Return bilateral (direction in (+1, -1)) running & confirmed views for one MA period."""
        if isinstance(direction, bool) or int(direction) not in (1, -1):
            raise ValueError(f"INVALID_DIRECTION:{direction!r}")
        p = int(period)
        if p not in self.sma_run_int:
            raise KeyError(f"PERIOD_NOT_IN_BRIDGE:{p}")
        s = float(int(direction))

        def _flip(arr: np.ndarray) -> np.ndarray:
            if s > 0.0:
                return arr.copy()
            out = -arr
            return np.where(out == 0.0, 0.0, out)

        return {
            "confirmed_ready": self.confirmed_ready[p],
            "confirmed_vel_ready": self.confirmed_vel_ready[p],
            "confirmed_sma_int": self.confirmed_sma_int[p],
            "confirmed_i_act": _flip(self.confirmed_i_act[p]),
            "confirmed_i_drop": _flip(self.confirmed_i_drop[p]),
            "confirmed_vel": _flip(self.confirmed_vel[p]),
            "confirmed_dist_c": _flip(self.confirmed_dist_c[p]),
            "running_ready": self.running_ready[p],
            "running_vel_ready": self.running_vel_ready[p],
            "sma_run_int": self.sma_run_int[p],
            "i_act_run": _flip(self.i_act_run[p]),
            "i_drop_open": _flip(self.i_drop_open[p]),
            "vel_run": _flip(self.vel_run[p]),
            "dist_c_run": _flip(self.dist_c_run[p]),
        }


@dataclass
class DynamicHTFPyramidResult:
    """Multi-level pyramid dynamic causal bridge outputs for one LTF stream across arbitrary HTF tuple."""

    symbol: str
    ltf_timeframe: str
    htf_timeframes: Tuple[str, ...]
    periods: Tuple[int, ...]
    n_ltf: int
    levels: Dict[str, HTFBridgeResult]

    def level(self, htf_tf: str) -> HTFBridgeResult:
        return self.levels[htf_tf]

    def bilateral_view(self, htf_tf: str, period: int, direction: int) -> Dict[str, np.ndarray]:
        return self.levels[htf_tf].directional_running(period, direction)


# ---------------------------------------------------------------------------
# Zero-Redundancy HTFAnchorCache Builder, Saver & Loader
# ---------------------------------------------------------------------------


def _compute_sma_matrix_for_stream(stream: ObsBlockStream, periods: Tuple[int, ...]) -> np.ndarray:
    """Compute exact float64 sma11_int[n_bars, len(periods)] inside continuous obs_blocks."""
    n = stream.n_bars
    k = len(periods)
    sma_mat = np.full((n, k), np.nan, dtype=np.float64)
    ci = stream.close_int
    for blk_s, blk_e in stream.valid_blocks:
        length = blk_e - blk_s
        if length <= 0:
            continue
        pref = np.empty(length + 1, dtype=np.int64)
        pref[0] = 0
        np.cumsum(ci[blk_s:blk_e], out=pref[1:])
        for p_idx, p in enumerate(periods):
            if length < p:
                continue
            sums = pref[p : length + 1] - pref[0 : length + 1 - p]
            sma_mat[blk_s + p - 1 : blk_e, p_idx] = sums.astype(np.float64) / float(p)
    return sma_mat


def build_htf_anchor_cache_from_streams(
    timeframe: str,
    streams: Sequence[ObsBlockStream],
    *,
    periods: Sequence[int] = MA_PERIODS_11,
    cutoff_ts: int = PRE20_CUTOFF_TS,
) -> HTFAnchorCache:
    """Construct compact zero-redundancy single-side HTFAnchorCache from one or more ObsBlockStreams."""
    p_tuple = tuple(int(p) for p in periods)
    tf_sec = int(TIMEFRAME_SECONDS[timeframe])

    vocab: List[str] = []
    vocab_map: Dict[str, int] = {}
    ccode_chunks: List[np.ndarray] = []
    cts_chunks: List[np.ndarray] = []
    blk_chunks: List[np.ndarray] = []
    sv_chunks: List[np.ndarray] = []
    ci_chunks: List[np.ndarray] = []
    a60_chunks: List[np.ndarray] = []
    sma_chunks: List[np.ndarray] = []

    next_block_offset = 0

    for st in streams:
        if st.n_bars == 0:
            continue
        if st.timeframe != timeframe:
            raise ValueError(f"ANCHOR_STREAM_TF_MISMATCH:{st.timeframe}!={timeframe}")
        if st.max_close_ts is not None and st.max_close_ts >= int(cutoff_ts):
            raise RuntimeError(f"ANCHOR_PRE20_CUTOFF_VIOLATION:{st.max_close_ts}>={cutoff_ts}")

        codes = np.empty(st.n_bars, dtype=np.int16)
        for i, cid in enumerate(st.contract_id):
            c_idx = vocab_map.get(cid)
            if c_idx is None:
                c_idx = len(vocab)
                vocab.append(cid)
                vocab_map[cid] = c_idx
            codes[i] = c_idx

        # Make obs_block_id globally unique across contracts inside this partition (-1 preserved for invalid)
        raw_blk = st.obs_block_id
        adj_blk = np.where(raw_blk >= 0, raw_blk + next_block_offset, -1).astype(np.int32)
        if np.any(raw_blk >= 0):
            next_block_offset = int(np.max(adj_blk)) + 1

        sma_mat = _compute_sma_matrix_for_stream(st, p_tuple)

        ccode_chunks.append(codes)
        cts_chunks.append(st.close_ts.astype(np.int64, copy=False))
        blk_chunks.append(adj_blk)
        sv_chunks.append(st.streak_valid.astype(np.int32, copy=False))
        ci_chunks.append(st.close_int.astype(np.int64, copy=False))
        a60_chunks.append(st.safe_atr60_int.astype(np.float64, copy=False))
        sma_chunks.append(sma_mat)

    if not cts_chunks:
        return HTFAnchorCache(
            timeframe=timeframe,
            timeframe_sec=tf_sec,
            periods=p_tuple,
            contract_vocab=(),
            contract_code=np.empty(0, dtype=np.int16),
            close_ts=np.empty(0, dtype=np.int64),
            obs_block_id=np.empty(0, dtype=np.int32),
            streak_valid=np.empty(0, dtype=np.int32),
            close_int=np.empty(0, dtype=np.int64),
            safe_atr60_int=np.empty(0, dtype=np.float64),
            sma11_int=np.empty((0, len(p_tuple)), dtype=np.float64),
        )

    return HTFAnchorCache(
        timeframe=timeframe,
        timeframe_sec=tf_sec,
        periods=p_tuple,
        contract_vocab=tuple(vocab),
        contract_code=np.concatenate(ccode_chunks, axis=0),
        close_ts=np.concatenate(cts_chunks, axis=0),
        obs_block_id=np.concatenate(blk_chunks, axis=0),
        streak_valid=np.concatenate(sv_chunks, axis=0),
        close_int=np.concatenate(ci_chunks, axis=0),
        safe_atr60_int=np.concatenate(a60_chunks, axis=0),
        sma11_int=np.concatenate(sma_chunks, axis=0),
    )


def save_htf_anchor_cache(cache: HTFAnchorCache, npz_path: Path) -> int:
    """Persist zero-redundancy single-side HTFAnchorCache to compressed .npz; returns file bytes."""
    npz_path = Path(npz_path)
    npz_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        npz_path,
        timeframe=np.array(cache.timeframe),
        periods=np.asarray(cache.periods, dtype=np.int32),
        contract_vocab=np.asarray(cache.contract_vocab, dtype=str),
        contract_code=cache.contract_code.astype(np.int16, copy=False),
        close_ts=cache.close_ts.astype(np.int64, copy=False),
        obs_block_id=cache.obs_block_id.astype(np.int32, copy=False),
        streak_valid=cache.streak_valid.astype(np.int32, copy=False),
        close_int=cache.close_int.astype(np.int64, copy=False),
        safe_atr60_int=cache.safe_atr60_int.astype(np.float64, copy=False),
        sma11_int=cache.sma11_int.astype(np.float64, copy=False),
    )
    return int(npz_path.stat().st_size)


def load_htf_anchor_cache(npz_path: Path, *, cutoff_ts: int = PRE20_CUTOFF_TS) -> HTFAnchorCache:
    """Load and validate a zero-redundancy HTFAnchorCache from compressed .npz."""
    with np.load(npz_path, allow_pickle=False) as data:
        keys = set(data.files)
        for k in keys:
            if "c_roll" in k.lower():
                raise ValueError(f"FORBIDDEN_REDUNDANT_C_ROLL_MATRIX_IN_ANCHOR_CACHE:{k}")
        missing = [k for k in HTF_ANCHOR_REQUIRED_KEYS if k not in keys]
        if missing:
            raise ValueError(f"MISSING_ANCHOR_CACHE_KEYS:{missing}")

        tf = str(data["timeframe"].item())
        periods = tuple(int(x) for x in data["periods"].tolist())
        vocab = tuple(str(x) for x in data["contract_vocab"].tolist())
        cts = data["close_ts"].astype(np.int64, copy=False)
        if cts.size > 0 and int(np.max(cts)) >= int(cutoff_ts):
            raise RuntimeError(f"ANCHOR_CACHE_PRE20_CUTOFF_VIOLATION:{int(np.max(cts))}>={cutoff_ts}")

        return HTFAnchorCache(
            timeframe=tf,
            timeframe_sec=int(TIMEFRAME_SECONDS[tf]),
            periods=periods,
            contract_vocab=vocab,
            contract_code=data["contract_code"].astype(np.int16, copy=False),
            close_ts=cts,
            obs_block_id=data["obs_block_id"].astype(np.int32, copy=False),
            streak_valid=data["streak_valid"].astype(np.int32, copy=False),
            close_int=data["close_int"].astype(np.int64, copy=False),
            safe_atr60_int=data["safe_atr60_int"].astype(np.float64, copy=False),
            sma11_int=data["sma11_int"].astype(np.float64, copy=False),
        )


# ---------------------------------------------------------------------------
# Core O(N) Causal Bridge Against HTFAnchorCache (Zero Redundancy, Exact Int64)
# ---------------------------------------------------------------------------


def _index_anchor_by_contract(anchor: HTFAnchorCache) -> Dict[str, Tuple[np.ndarray, np.ndarray]]:
    """Group anchor positions and close_ts strictly by contract_id, ascending by close_ts."""
    index: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    if anchor.n_bars == 0:
        return index
    codes = anchor.contract_code
    cts = anchor.close_ts
    for c_idx, cid in enumerate(anchor.contract_vocab):
        pos = np.flatnonzero(codes == c_idx).astype(np.int64)
        if pos.size == 0:
            continue
        c_arr = cts[pos]
        if pos.size > 1 and np.any(c_arr[1:] < c_arr[:-1]):
            order = np.argsort(c_arr, kind="mergesort")
            pos = pos[order]
            c_arr = c_arr[order]
        index[cid] = (pos, c_arr)
    return index


def _bridge_ltf_against_anchor(
    ltf: ObsBlockStream,
    anchor: HTFAnchorCache,
    *,
    periods: Sequence[int] = MA_PERIODS_11,
    cutoff_ts: int = PRE20_CUTOFF_TS,
    allow_same_tf_for_test: bool = False,
) -> HTFBridgeResult:
    """Evaluate exact close_ts dual-track Confirmed_HTF + Running_HTF on LTF using HTFAnchorCache."""
    if not allow_same_tf_for_test and anchor.timeframe_sec <= ltf.timeframe_sec:
        raise ValueError(
            f"HTF_MUST_BE_STRICTLY_LARGER_THAN_LTF:ltf={ltf.timeframe}({ltf.timeframe_sec}s),"
            f"htf={anchor.timeframe}({anchor.timeframe_sec}s)"
        )
    if ltf.max_close_ts is not None and ltf.max_close_ts >= int(cutoff_ts):
        raise RuntimeError(f"LTF_PRE20_CUTOFF_VIOLATION:{ltf.max_close_ts}>={cutoff_ts}")
    if anchor.max_close_ts is not None and anchor.max_close_ts >= int(cutoff_ts):
        raise RuntimeError(f"HTF_PRE20_CUTOFF_VIOLATION:{anchor.max_close_ts}>={cutoff_ts}")

    p_tuple = tuple(int(p) for p in periods)
    anchor_p_idx: Dict[int, int] = {int(p): i for i, p in enumerate(anchor.periods)}
    for p in p_tuple:
        if p not in anchor_p_idx:
            raise KeyError(f"PERIOD_NOT_IN_HTF_ANCHOR_CACHE:{p}")

    n_ltf = ltf.n_bars
    n_htf = anchor.n_bars
    htf_idx_by_cid = _index_anchor_by_contract(anchor)

    u_last_arr = np.full(n_ltf, -1, dtype=np.int64)
    htf_ready_arr = np.zeros(n_ltf, dtype=bool)
    has_running_arr = np.zeros(n_ltf, dtype=bool)
    ltf_win_clean_arr = np.zeros(n_ltf, dtype=bool)

    conf_cts_arr = np.full(n_ltf, -1, dtype=np.int64)
    conf_blk_arr = np.full(n_ltf, -1, dtype=np.int64)
    conf_sv_arr = np.zeros(n_ltf, dtype=np.int64)
    conf_a60_arr = np.full(n_ltf, np.nan, dtype=np.float64)
    conf_c_arr = np.zeros(n_ltf, dtype=np.int64)

    run_cnt_arr = np.zeros(n_ltf, dtype=np.int64)
    run_o_arr = np.zeros(n_ltf, dtype=np.int64)
    run_h_arr = np.zeros(n_ltf, dtype=np.int64)
    run_l_arr = np.zeros(n_ltf, dtype=np.int64)
    run_c_arr = np.zeros(n_ltf, dtype=np.int64)

    confirmed_ready: Dict[int, np.ndarray] = {p: np.zeros(n_ltf, dtype=bool) for p in p_tuple}
    confirmed_vel_ready: Dict[int, np.ndarray] = {p: np.zeros(n_ltf, dtype=bool) for p in p_tuple}
    confirmed_sma_int: Dict[int, np.ndarray] = {p: np.full(n_ltf, np.nan, dtype=np.float64) for p in p_tuple}
    confirmed_i_act: Dict[int, np.ndarray] = {p: np.full(n_ltf, np.nan, dtype=np.float64) for p in p_tuple}
    confirmed_i_drop: Dict[int, np.ndarray] = {p: np.full(n_ltf, np.nan, dtype=np.float64) for p in p_tuple}
    confirmed_vel: Dict[int, np.ndarray] = {p: np.full(n_ltf, np.nan, dtype=np.float64) for p in p_tuple}
    confirmed_dist_c: Dict[int, np.ndarray] = {p: np.full(n_ltf, np.nan, dtype=np.float64) for p in p_tuple}

    running_ready: Dict[int, np.ndarray] = {p: np.zeros(n_ltf, dtype=bool) for p in p_tuple}
    running_vel_ready: Dict[int, np.ndarray] = {p: np.zeros(n_ltf, dtype=bool) for p in p_tuple}
    sma_run_int: Dict[int, np.ndarray] = {p: np.full(n_ltf, np.nan, dtype=np.float64) for p in p_tuple}
    i_act_run: Dict[int, np.ndarray] = {p: np.full(n_ltf, np.nan, dtype=np.float64) for p in p_tuple}
    i_drop_open: Dict[int, np.ndarray] = {p: np.full(n_ltf, np.nan, dtype=np.float64) for p in p_tuple}
    vel_run: Dict[int, np.ndarray] = {p: np.full(n_ltf, np.nan, dtype=np.float64) for p in p_tuple}
    dist_c_run: Dict[int, np.ndarray] = {p: np.full(n_ltf, np.nan, dtype=np.float64) for p in p_tuple}

    # Step 1: Vectorized searchsorted per contract_id on close_ts ONLY
    if n_ltf > 0 and htf_idx_by_cid:
        # Group LTF indices by contract_id
        ltf_groups: Dict[str, List[int]] = {}
        for i, cid in enumerate(ltf.contract_id):
            if cid in htf_idx_by_cid:
                ltf_groups.setdefault(cid, []).append(i)

        for cid, ltf_pos_list in ltf_groups.items():
            lpos = np.asarray(ltf_pos_list, dtype=np.int64)
            h_pos_arr, h_cts_arr = htf_idx_by_cid[cid]
            taus = ltf.close_ts[lpos]
            idx_r = np.searchsorted(h_cts_arr, taus, side="right") - 1
            valid_m = idx_r >= 0
            if not np.any(valid_m):
                continue
            lp_v = lpos[valid_m]
            u_v = h_pos_arr[idx_r[valid_m]]
            u_last_arr[lp_v] = u_v

            sv_v = anchor.streak_valid[u_v]
            ok_v = sv_v >= 1
            if not np.any(ok_v):
                continue
            lp_ok = lp_v[ok_v]
            u_ok = u_v[ok_v]
            u_cts = anchor.close_ts[u_ok]

            htf_ready_arr[lp_ok] = True
            conf_cts_arr[lp_ok] = u_cts
            conf_blk_arr[lp_ok] = anchor.obs_block_id[u_ok]
            conf_sv_arr[lp_ok] = anchor.streak_valid[u_ok]
            conf_a60_arr[lp_ok] = anchor.safe_atr60_int[u_ok]
            conf_c_arr[lp_ok] = anchor.close_int[u_ok]
            has_running_arr[lp_ok] = ltf.close_ts[lp_ok] > u_cts

    # Step 2: Online causal intrabar OHLC aggregator strictly over (htf_close_ts[u_last], tau]
    active_key: Optional[Tuple[str, int]] = None
    win_ltf_block_id: int = -1
    win_broken: bool = False
    win_cnt: int = 0
    win_o: int = 0
    win_h: int = 0
    win_l: int = 0
    win_c: int = 0

    for i in range(n_ltf):
        if not htf_ready_arr[i]:
            active_key = None
            win_broken = False
            win_cnt = 0
            continue

        u = int(u_last_arr[i])
        cid = ltf.contract_id[i]

        if not has_running_arr[i]:
            # Same-timestamp close idempotence: tau == htf.close_ts[u_last] -> Confirmed_HTF[u_last]
            active_key = None
            win_broken = False
            win_cnt = 0
            ltf_win_clean_arr[i] = bool(ltf.valid_ohlc[i])
            run_cnt_arr[i] = 0
            run_c_arr[i] = conf_c_arr[i]
            continue

        key = (cid, u)
        is_ltf_valid = bool(ltf.valid_ohlc[i])
        g_cls = ltf.gap_class[i]
        g_rsn = ltf.gap_reason[i]
        blk_i = int(ltf.obs_block_id[i])

        if key != active_key:
            active_key = key
            if not is_ltf_valid:
                win_broken = True
                win_cnt = 0
            elif i > 0 and (g_cls == GAP_CLASS_DATA_GAP_OR_ROLL or g_rsn == _POST_INVALID_REASON):
                win_broken = True
                win_cnt = 0
            else:
                win_broken = False
                win_ltf_block_id = blk_i
                win_cnt = 1
                win_o = int(ltf.open_int[i])
                win_h = int(ltf.high_int[i])
                win_l = int(ltf.low_int[i])
                win_c = int(ltf.close_int[i])
        else:
            if (
                win_broken
                or not is_ltf_valid
                or g_cls == GAP_CLASS_DATA_GAP_OR_ROLL
                or blk_i != win_ltf_block_id
            ):
                win_broken = True
            else:
                win_cnt += 1
                hi_i = int(ltf.high_int[i])
                lo_i = int(ltf.low_int[i])
                if hi_i > win_h:
                    win_h = hi_i
                if lo_i < win_l:
                    win_l = lo_i
                win_c = int(ltf.close_int[i])

        if not win_broken and win_cnt > 0:
            ltf_win_clean_arr[i] = True
            run_cnt_arr[i] = win_cnt
            run_o_arr[i] = win_o
            run_h_arr[i] = win_h
            run_l_arr[i] = win_l
            run_c_arr[i] = win_c
        else:
            ltf_win_clean_arr[i] = False
            run_cnt_arr[i] = 0

    # Step 3: Vectorized Confirmed_HTF + closed-form Running_HTF using 1D close_int[u - p + 1] O(1) indexing
    ready_pos = np.flatnonzero(htf_ready_arr)
    if ready_pos.size > 0:
        u_ready = u_last_arr[ready_pos]
        sv_ready = anchor.streak_valid[u_ready]
        blk_ready = anchor.obs_block_id[u_ready]
        a_ready = anchor.safe_atr60_int[u_ready]
        c_ready = anchor.close_int[u_ready]

        eq_pos = ready_pos[~has_running_arr[ready_pos]]
        run_cand_mask = has_running_arr[ready_pos] & ltf_win_clean_arr[ready_pos]
        run_pos_all = ready_pos[run_cand_mask]

        for p in p_tuple:
            pf = float(p)
            p_col = anchor_p_idx[p]
            sma_col = anchor.sma11_int[:, p_col]

            # Confirmed SMA & dist_c (streak_valid >= max(p, 61))
            sma_u = sma_col[u_ready]
            confirmed_sma_int[p][ready_pos] = sma_u
            c_rdy_m = sv_ready >= max(p, 61)
            confirmed_ready[p][ready_pos] = c_rdy_m
            if np.any(c_rdy_m):
                rp_d = ready_pos[c_rdy_m]
                sum_u = np.rint(sma_u[c_rdy_m] * pf).astype(np.int64)
                confirmed_dist_c[p][rp_d] = (p * c_ready[c_rdy_m] - sum_u).astype(np.float64) / (pf * a_ready[c_rdy_m])

            # Confirmed vel / i_act / i_drop (streak_valid >= max(p + 1, 61))
            c_vrdy_m = sv_ready >= max(p + 1, 61)
            confirmed_vel_ready[p][ready_pos] = c_vrdy_m
            if np.any(c_vrdy_m):
                rp_v = ready_pos[c_vrdy_m]
                u_v = u_ready[c_vrdy_m]
                u_prev_v = u_v - 1
                u_old_v = u_v - p
                if not (
                    np.array_equal(anchor.obs_block_id[u_old_v], blk_ready[c_vrdy_m])
                    and np.array_equal(anchor.obs_block_id[u_prev_v], blk_ready[c_vrdy_m])
                ):
                    raise RuntimeError(f"HTF_CONFIRMED_BLOCK_BOUNDARY_BREACH:p={p}")
                c_cur_v = anchor.close_int[u_v]
                c_old_v = anchor.close_int[u_old_v]
                sum_prev_v = np.rint(sma_col[u_prev_v] * pf).astype(np.int64)
                a_v = anchor.safe_atr60_int[u_v]
                confirmed_i_act[p][rp_v] = (p * c_cur_v - sum_prev_v).astype(np.float64) / (pf * pf * a_v)
                confirmed_i_drop[p][rp_v] = (p * c_old_v - sum_prev_v).astype(np.float64) / (pf * pf * a_v)
                confirmed_vel[p][rp_v] = (c_cur_v - c_old_v).astype(np.float64) / (pf * a_v)

            # Same-timestamp close idempotence: Running_HTF === Confirmed_HTF[u_last]
            if eq_pos.size > 0:
                running_ready[p][eq_pos] = confirmed_ready[p][eq_pos]
                running_vel_ready[p][eq_pos] = confirmed_vel_ready[p][eq_pos]
                sma_run_int[p][eq_pos] = confirmed_sma_int[p][eq_pos]
                i_act_run[p][eq_pos] = confirmed_i_act[p][eq_pos]
                i_drop_open[p][eq_pos] = confirmed_i_drop[p][eq_pos]
                vel_run[p][eq_pos] = confirmed_vel[p][eq_pos]
                dist_c_run[p][eq_pos] = confirmed_dist_c[p][eq_pos]

            # Intrabar Running_HTF synthesis via O(1) 1D close_int[u_last - p + 1] & locked A_prev
            if run_pos_all.size > 0:
                u_run_all = u_last_arr[run_pos_all]
                sv_ok = anchor.streak_valid[u_run_all] >= max(p, 61)
                if np.any(sv_ok):
                    r_pos = run_pos_all[sv_ok]
                    u_r = u_run_all[sv_ok]
                    roll_idx = u_r - p + 1
                    if not np.array_equal(anchor.obs_block_id[roll_idx], anchor.obs_block_id[u_r]):
                        raise RuntimeError(f"HTF_ROLLOUT_BLOCK_BOUNDARY_BREACH:p={p}")

                    sum_prev_i = np.rint(sma_col[u_r] * pf).astype(np.int64)
                    a_prev = anchor.safe_atr60_int[u_r]
                    c_roll_i = anchor.close_int[roll_idx]
                    c_tau_i = run_c_arr[r_pos]

                    sum_run_i = sum_prev_i + (c_tau_i - c_roll_i)
                    s_run = sum_run_i.astype(np.float64) / pf
                    ia_run = (p * c_tau_i - sum_prev_i).astype(np.float64) / (pf * pf * a_prev)
                    id_open = (p * c_roll_i - sum_prev_i).astype(np.float64) / (pf * pf * a_prev)
                    v_run = (c_tau_i - c_roll_i).astype(np.float64) / (pf * a_prev)
                    dc_run = (p * c_tau_i - sum_run_i).astype(np.float64) / (pf * a_prev)

                    running_ready[p][r_pos] = True
                    running_vel_ready[p][r_pos] = True
                    sma_run_int[p][r_pos] = s_run
                    i_act_run[p][r_pos] = ia_run
                    i_drop_open[p][r_pos] = id_open
                    vel_run[p][r_pos] = v_run
                    dist_c_run[p][r_pos] = dc_run

    return HTFBridgeResult(
        symbol=ltf.symbol,
        ltf_timeframe=ltf.timeframe,
        htf_timeframe=anchor.timeframe,
        periods=p_tuple,
        n_ltf=n_ltf,
        n_htf=n_htf,
        max_ltf_close_ts=ltf.max_close_ts,
        max_htf_close_ts=anchor.max_close_ts,
        ltf_close_ts=ltf.close_ts.copy(),
        u_last=u_last_arr,
        htf_ready=htf_ready_arr,
        has_running_htf=has_running_arr,
        ltf_window_clean=ltf_win_clean_arr,
        confirmed_close_ts=conf_cts_arr,
        confirmed_obs_block_id=conf_blk_arr,
        confirmed_streak_valid=conf_sv_arr,
        confirmed_atr60_denom_int=conf_a60_arr,
        confirmed_close_int=conf_c_arr,
        run_bar_count=run_cnt_arr,
        run_open_int=run_o_arr,
        run_high_int=run_h_arr,
        run_low_int=run_l_arr,
        run_close_int=run_c_arr,
        confirmed_ready=confirmed_ready,
        confirmed_vel_ready=confirmed_vel_ready,
        confirmed_sma_int=confirmed_sma_int,
        confirmed_i_act=confirmed_i_act,
        confirmed_i_drop=confirmed_i_drop,
        confirmed_vel=confirmed_vel,
        confirmed_dist_c=confirmed_dist_c,
        running_ready=running_ready,
        running_vel_ready=running_vel_ready,
        sma_run_int=sma_run_int,
        i_act_run=i_act_run,
        i_drop_open=i_drop_open,
        vel_run=vel_run,
        dist_c_run=dist_c_run,
    )


def build_htf_causal_bridge(
    ltf: ObsBlockStream,
    htf: ObsBlockStream,
    *,
    periods: Sequence[int] = MA_PERIODS_11,
    cutoff_ts: int = PRE20_CUTOFF_TS,
) -> HTFBridgeResult:
    """Pairwise causal bridge convenience wrapper (same-symbol, same-contract, strict close_ts)."""
    if ltf.symbol != htf.symbol:
        raise ValueError(f"CROSS_SYMBOL_BRIDGE_FORBIDDEN:{ltf.symbol}!={htf.symbol}")
    if ltf.price_scale != htf.price_scale:
        raise ValueError(f"PRICE_SCALE_MISMATCH:{ltf.price_scale}!={htf.price_scale}")
    anchor = build_htf_anchor_cache_from_streams(htf.timeframe, [htf], periods=periods, cutoff_ts=cutoff_ts)
    return _bridge_ltf_against_anchor(ltf, anchor, periods=periods, cutoff_ts=cutoff_ts)


HTFAnchorInput = Union[HTFAnchorCache, ObsBlockStream, Path, str]


def eval_dynamic_htf_bridge(
    ltf_stream_or_tf: Union[ObsBlockStream, str],
    htf_anchors_list: Union[HTFAnchorInput, Sequence[HTFAnchorInput]],
    *,
    periods: Sequence[int] = MA_PERIODS_11,
    symbol: Optional[str] = None,
    contract_id: Optional[str] = None,
    tables_root: Optional[Path] = None,
    repo_root: Path = REPO_ROOT,
    firewall: Optional[RuntimeInputFirewall] = None,
    cutoff_ts: int = PRE20_CUTOFF_TS,
) -> DynamicHTFPyramidResult:
    """Zero-fixed-pair multi-level pyramid dynamic causal bridge API.

    Dynamically attaches ANY single or multi-level strictly larger HTF tuple
    (e.g. 10m -> (30m, 120m, 1d) or 5m -> (15m, 60m, 240m)) onto an LTF stream in O(N) time.

    Args:
        ltf_stream_or_tf: Loaded ObsBlockStream OR LTF timeframe string (with symbol & contract_id).
        htf_anchors_list: One or a sequence of HTFAnchorCache, ObsBlockStream, .npz Path,
                          or HTF timeframe string (resolved from tables_root/tf={htf}/htf_anchor_cache.npz).
        periods: MA periods subset of MA_PERIODS_11 to evaluate.
    """
    if isinstance(ltf_stream_or_tf, ObsBlockStream):
        ltf = ltf_stream_or_tf
    else:
        if not symbol:
            raise ValueError("SYMBOL_REQUIRED_WHEN_LTF_IS_TIMEFRAME_STR")
        if symbol == "OILUSD":
            ltf = load_mt4_oilusd_stream(str(ltf_stream_or_tf), repo_root=repo_root)
        else:
            if not contract_id:
                raise ValueError("CONTRACT_ID_REQUIRED_FOR_DOMESTIC_LTF_STR")
            ltf = load_tq_contract_stream(
                symbol, contract_id, str(ltf_stream_or_tf), repo_root=repo_root, firewall=firewall
            )

    if isinstance(htf_anchors_list, (HTFAnchorCache, ObsBlockStream, Path, str)):
        items: Sequence[HTFAnchorInput] = [htf_anchors_list]
    else:
        items = list(htf_anchors_list)
    if not items:
        raise ValueError("EMPTY_HTF_ANCHORS_LIST")

    p_tuple = tuple(int(p) for p in periods)
    levels: Dict[str, HTFBridgeResult] = {}
    ordered_tfs: List[str] = []

    for item in items:
        if isinstance(item, HTFAnchorCache):
            anchor = item
        elif isinstance(item, ObsBlockStream):
            if item.symbol != ltf.symbol:
                raise ValueError(f"CROSS_SYMBOL_BRIDGE_FORBIDDEN:{ltf.symbol}!={item.symbol}")
            anchor = build_htf_anchor_cache_from_streams(item.timeframe, [item], periods=MA_PERIODS_11, cutoff_ts=cutoff_ts)
        elif isinstance(item, Path):
            anchor = load_htf_anchor_cache(item, cutoff_ts=cutoff_ts)
        elif isinstance(item, str):
            p_cand = Path(item)
            if p_cand.suffix == ".npz" and p_cand.is_file():
                anchor = load_htf_anchor_cache(p_cand, cutoff_ts=cutoff_ts)
            else:
                if tables_root is None:
                    raise ValueError(f"TABLES_ROOT_REQUIRED_TO_RESOLVE_HTF_STR:{item!r}")
                npz_fp = Path(tables_root) / f"tf={item}" / "htf_anchor_cache.npz"
                anchor = load_htf_anchor_cache(npz_fp, cutoff_ts=cutoff_ts)
        else:
            raise TypeError(f"UNSUPPORTED_HTF_ANCHOR_INPUT:{type(item).__name__}")

        if anchor.timeframe in levels:
            raise ValueError(f"DUPLICATE_HTF_LEVEL:{anchor.timeframe!r}")
        res = _bridge_ltf_against_anchor(ltf, anchor, periods=p_tuple, cutoff_ts=cutoff_ts)
        levels[anchor.timeframe] = res
        ordered_tfs.append(anchor.timeframe)

    return DynamicHTFPyramidResult(
        symbol=ltf.symbol,
        ltf_timeframe=ltf.timeframe,
        htf_timeframes=tuple(ordered_tfs),
        periods=p_tuple,
        n_ltf=ltf.n_bars,
        levels=levels,
    )
