"""Stage 1 strict close_ts dual-track causal bridge & zero-leakage Running_HTF synthesizer
for D13-MT1-EXT-V3-01 (V2.2).

Key invariants enforced:
1. Pure close_ts alignment ONLY for any same-symbol & same-contract (LTF, HTF) pair
   (zero calendar-day coupling, zero fixed bar-count ratios, zero reliance on higher-timeframe open timestamps).
2. Same-timestamp close idempotence gate (Patch F1):
   has_running_htf = (tau > htf.close_ts[u_last]). When tau == htf.close_ts[u_last],
   Running_HTF === Confirmed_HTF[u_last] exactly without double-pushing C_tau.
3. Cross-block / roll isolation gate (Patch F2):
   Running synthesis requires no contract switch or DATA_GAP_OR_ROLL after htf.close_ts[u_last]
   and confirmed HTF streak_valid >= max(p, 61) so rollout index (u_last - p + 1) lies inside
   the exact same continuous HTF obs_block.
4. Zero-omission intrabar aggregation (Patch F3):
   Online aggregation strictly over the half-open close_ts interval
   htf.close_ts[u_last] < ltf.close_ts[j] <= tau, capturing the first bar (e.g. 21:00-21:15) 100%.
5. Strict causal volatility denominator:
   Uses locked A_prev = safe_atr60_int_htf[u_last] exclusively during running synthesis (zero end-of-bar peek).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .binding_mt1_v3 import MA_PERIODS_11, PRE20_CUTOFF_TS
from .mt1_stream_loader import GAP_CLASS_DATA_GAP_OR_ROLL, ObsBlockStream

_POST_INVALID_REASON = "POST_INVALID_RESTART"


@dataclass
class ConfirmedHTFPrecomp:
    """Strictly causal per-bar confirmed HTF MA and ATR60-normalized kinematics (canonical s = +1)."""

    periods: Tuple[int, ...]
    n_htf: int
    sma_sum_int: Dict[int, np.ndarray]      # int64 exact rolling sum (0 where streak_valid < p)
    sma_int: Dict[int, np.ndarray]          # float64 (NaN if streak_valid < p)
    conf_ready: Dict[int, np.ndarray]       # bool (streak_valid >= max(p, 61))
    conf_vel_ready: Dict[int, np.ndarray]   # bool (streak_valid >= max(p + 1, 61))
    i_act: Dict[int, np.ndarray]            # float64 canonical s=+1
    i_drop: Dict[int, np.ndarray]           # float64 canonical s=+1
    vel: Dict[int, np.ndarray]              # float64 canonical s=+1 (vel == i_act - i_drop)
    dist_c: Dict[int, np.ndarray]           # float64 canonical s=+1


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

    # Per-LTF-bar bridge alignment & audit columns
    ltf_close_ts: np.ndarray            # int64
    u_last: np.ndarray                  # int64 (-1 if no confirmed HTF bar <= tau for same contract_id)
    htf_ready: np.ndarray               # bool (u_last >= 0 and htf.valid_ohlc[u_last])
    has_running_htf: np.ndarray         # bool (htf_ready and ltf_close_ts > htf.close_ts[u_last])
    ltf_window_clean: np.ndarray        # bool (True when no gap/roll/invalid occurred in (htf_close_ts[u_last], tau])

    confirmed_close_ts: np.ndarray      # int64 (-1 if not htf_ready)
    confirmed_obs_block_id: np.ndarray  # int64 (-1 if not htf_ready)
    confirmed_streak_valid: np.ndarray  # int64 (0 if not htf_ready)
    confirmed_v_valid: np.ndarray       # bool
    confirmed_atr60_denom_int: np.ndarray  # float64 (NaN if confirmed_streak_valid < 61)
    confirmed_open_int: np.ndarray      # int64
    confirmed_high_int: np.ndarray      # int64
    confirmed_low_int: np.ndarray       # int64
    confirmed_close_int: np.ndarray     # int64

    # Running OHLC (identical to confirmed_*_int when has_running_htf == False)
    run_bar_count: np.ndarray           # int64 (0 if not htf_ready or not has_running_htf or window broken)
    run_open_int: np.ndarray            # int64
    run_high_int: np.ndarray            # int64
    run_low_int: np.ndarray             # int64
    run_close_int: np.ndarray           # int64

    # Per-period Confirmed_HTF outputs mapped onto LTF grid (canonical s = +1)
    confirmed_ready: Dict[int, np.ndarray]
    confirmed_vel_ready: Dict[int, np.ndarray]
    confirmed_sma_int: Dict[int, np.ndarray]
    confirmed_i_act: Dict[int, np.ndarray]
    confirmed_i_drop: Dict[int, np.ndarray]
    confirmed_vel: Dict[int, np.ndarray]
    confirmed_dist_c: Dict[int, np.ndarray]

    # Per-period Running_HTF outputs mapped onto LTF grid (canonical s = +1; === Confirmed_HTF when has_running_htf == False)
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
            # Normalize -0.0 to +0.0 without touching NaN
            out = np.where(out == 0.0, 0.0, out)
            return out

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


def precompute_confirmed_htf(
    htf: ObsBlockStream,
    periods: Sequence[int] = MA_PERIODS_11,
) -> ConfirmedHTFPrecomp:
    """Precompute strictly causal confirmed HTF SMA and ATR60-normalized kinematics per continuous obs_block."""
    p_tuple = tuple(int(p) for p in periods)
    n = htf.n_bars
    ci = htf.close_int
    safe_a60 = htf.safe_atr60_int

    sma_sum_int: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=np.int64) for p in p_tuple}
    sma_int: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in p_tuple}
    conf_ready: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=bool) for p in p_tuple}
    conf_vel_ready: Dict[int, np.ndarray] = {p: np.zeros(n, dtype=bool) for p in p_tuple}
    i_act: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in p_tuple}
    i_drop: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in p_tuple}
    vel: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in p_tuple}
    dist_c: Dict[int, np.ndarray] = {p: np.full(n, np.nan, dtype=np.float64) for p in p_tuple}

    for blk_s, blk_e in htf.valid_blocks:
        length = blk_e - blk_s
        if length <= 0:
            continue
        c_run = ci[blk_s:blk_e]
        a_run = safe_a60[blk_s:blk_e]
        pref = np.empty(length + 1, dtype=np.int64)
        pref[0] = 0
        np.cumsum(c_run, out=pref[1:])

        for p in p_tuple:
            if length < p:
                continue
            # Exact int64 rolling sum and SMA_int for local index j in [p - 1, length)
            sums = pref[p : length + 1] - pref[0 : length + 1 - p]
            sma_sum_int[p][blk_s + p - 1 : blk_e] = sums
            sma_slice = sums.astype(np.float64) / float(p)
            sma_int[p][blk_s + p - 1 : blk_e] = sma_slice

            # Confirmed SMA + dist_c ready when streak_valid >= max(p, 61) => local j >= max(p - 1, 60)
            j_ready = max(p - 1, 60)
            if length > j_ready:
                g_start = blk_s + j_ready
                conf_ready[p][g_start:blk_e] = True
                c_r = c_run[j_ready:length]
                s_sum_r = sma_sum_int[p][g_start:blk_e]
                a_r = a_run[j_ready:length]
                dist_c[p][g_start:blk_e] = (p * c_r - s_sum_r).astype(np.float64) / (float(p) * a_r)

            # Confirmed vel / i_act / i_drop ready when streak_valid >= max(p + 1, 61) => local j >= max(p, 60)
            j_vel = max(p, 60)
            if length > j_vel:
                g_vstart = blk_s + j_vel
                conf_vel_ready[p][g_vstart:blk_e] = True
                c_cur = c_run[j_vel:length]
                c_old = c_run[j_vel - p : length - p]
                sum_prev = sma_sum_int[p][g_vstart - 1 : blk_e - 1]
                a_v = a_run[j_vel:length]
                pf = float(p)
                i_act[p][g_vstart:blk_e] = (p * c_cur - sum_prev).astype(np.float64) / (pf * pf * a_v)
                i_drop[p][g_vstart:blk_e] = (p * c_old - sum_prev).astype(np.float64) / (pf * pf * a_v)
                vel[p][g_vstart:blk_e] = (c_cur - c_old).astype(np.float64) / (pf * a_v)

    return ConfirmedHTFPrecomp(
        periods=p_tuple,
        n_htf=n,
        sma_sum_int=sma_sum_int,
        sma_int=sma_int,
        conf_ready=conf_ready,
        conf_vel_ready=conf_vel_ready,
        i_act=i_act,
        i_drop=i_drop,
        vel=vel,
        dist_c=dist_c,
    )


def _index_htf_by_contract(htf: ObsBlockStream) -> Dict[str, Tuple[np.ndarray, np.ndarray]]:
    """Group HTF bar positions and close_ts strictly by contract_id, ordered ascending by close_ts."""
    grouped: Dict[str, List[int]] = {}
    for u in range(htf.n_bars):
        cid = htf.contract_id[u]
        if cid not in grouped:
            grouped[cid] = []
        grouped[cid].append(u)

    index: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    for cid, pos_list in grouped.items():
        pos_arr = np.asarray(pos_list, dtype=np.int64)
        cts_arr = htf.close_ts[pos_arr]
        if pos_arr.size > 1 and np.any(cts_arr[1:] < cts_arr[:-1]):
            order = np.argsort(cts_arr, kind="mergesort")
            pos_arr = pos_arr[order]
            cts_arr = cts_arr[order]
        index[cid] = (pos_arr, cts_arr)
    return index


def build_htf_causal_bridge(
    ltf: ObsBlockStream,
    htf: ObsBlockStream,
    *,
    periods: Sequence[int] = MA_PERIODS_11,
    cutoff_ts: int = PRE20_CUTOFF_TS,
) -> HTFBridgeResult:
    """Bridge LTF ObsBlockStream to same-symbol, same-contract HTF ObsBlockStream using close_ts ONLY.

    Guarantees zero future leakage, exact same-timestamp idempotence, zero first-bar omission,
    and full roll/gap isolation.
    """
    if ltf.symbol != htf.symbol:
        raise ValueError(f"CROSS_SYMBOL_BRIDGE_FORBIDDEN:{ltf.symbol}!={htf.symbol}")
    if ltf.price_scale != htf.price_scale:
        raise ValueError(f"PRICE_SCALE_MISMATCH:{ltf.price_scale}!={htf.price_scale}")
    if ltf.max_close_ts is not None and ltf.max_close_ts >= int(cutoff_ts):
        raise RuntimeError(f"LTF_PRE20_CUTOFF_VIOLATION:{ltf.max_close_ts}>={cutoff_ts}")
    if htf.max_close_ts is not None and htf.max_close_ts >= int(cutoff_ts):
        raise RuntimeError(f"HTF_PRE20_CUTOFF_VIOLATION:{htf.max_close_ts}>={cutoff_ts}")

    p_tuple = tuple(int(p) for p in periods)
    n_ltf = ltf.n_bars
    n_htf = htf.n_bars

    htf_pre = precompute_confirmed_htf(htf, periods=p_tuple)
    htf_idx_by_cid = _index_htf_by_contract(htf)

    # Allocate output arrays aligned to LTF grid
    u_last_arr = np.full(n_ltf, -1, dtype=np.int64)
    htf_ready_arr = np.zeros(n_ltf, dtype=bool)
    has_running_arr = np.zeros(n_ltf, dtype=bool)
    ltf_win_clean_arr = np.zeros(n_ltf, dtype=bool)

    conf_cts_arr = np.full(n_ltf, -1, dtype=np.int64)
    conf_blk_arr = np.full(n_ltf, -1, dtype=np.int64)
    conf_sv_arr = np.zeros(n_ltf, dtype=np.int64)
    conf_vvalid_arr = np.zeros(n_ltf, dtype=bool)
    conf_a60_arr = np.full(n_ltf, np.nan, dtype=np.float64)
    conf_o_arr = np.zeros(n_ltf, dtype=np.int64)
    conf_h_arr = np.zeros(n_ltf, dtype=np.int64)
    conf_l_arr = np.zeros(n_ltf, dtype=np.int64)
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

    # Step 1: Locate u_last via binary search strictly within same contract_id using close_ts ONLY
    for i in range(n_ltf):
        cid = ltf.contract_id[i]
        entry = htf_idx_by_cid.get(cid)
        if entry is None:
            continue
        pos_arr, cts_arr = entry
        tau = int(ltf.close_ts[i])
        idx_right = int(np.searchsorted(cts_arr, tau, side="right")) - 1
        if idx_right < 0:
            continue
        u = int(pos_arr[idx_right])
        u_last_arr[i] = u
        if not bool(htf.valid_ohlc[u]):
            continue
        htf_ready_arr[i] = True
        u_cts = int(htf.close_ts[u])
        conf_cts_arr[i] = u_cts
        conf_blk_arr[i] = int(htf.obs_block_id[u])
        conf_sv_arr[i] = int(htf.streak_valid[u])
        conf_vvalid_arr[i] = bool(htf.v_valid[u])
        conf_a60_arr[i] = float(htf.safe_atr60_int[u])
        conf_o_arr[i] = int(htf.open_int[u])
        conf_h_arr[i] = int(htf.high_int[u])
        conf_l_arr[i] = int(htf.low_int[u])
        conf_c_arr[i] = int(htf.close_int[u])
        has_running_arr[i] = tau > u_cts

    # Step 2: Online causal intrabar OHLC aggregator over htf.close_ts[u_last] < ltf.close_ts[j] <= tau
    #         Enforces zero first-bar omission (Patch F3) & cross-block/roll isolation (Patch F2).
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
            # Patch F1: tau == htf.close_ts[u_last] -> idempotent Confirmed_HTF[u_last], reset running window
            active_key = None
            win_broken = False
            win_cnt = 0
            ltf_win_clean_arr[i] = bool(ltf.valid_ohlc[i])
            run_cnt_arr[i] = 0
            run_o_arr[i] = conf_o_arr[i]
            run_h_arr[i] = conf_h_arr[i]
            run_l_arr[i] = conf_l_arr[i]
            run_c_arr[i] = conf_c_arr[i]
            continue

        key = (cid, u)
        is_ltf_valid = bool(ltf.valid_ohlc[i])
        g_cls = ltf.gap_class[i]
        g_rsn = ltf.gap_reason[i]
        blk_i = int(ltf.obs_block_id[i])

        if key != active_key:
            # First LTF bar strictly inside (htf.close_ts[u_last], tau] for this (contract_id, u_last)
            active_key = key
            if not is_ltf_valid:
                win_broken = True
                win_cnt = 0
            elif i > 0 and (g_cls == GAP_CLASS_DATA_GAP_OR_ROLL or g_rsn == _POST_INVALID_REASON):
                # Roll, gap drop, or invalid bar occurred crossing into/after htf.close_ts[u_last]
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
            # Subsequent LTF bar inside same running window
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

    # Step 3: Vectorized mapping of Confirmed_HTF and closed-form Running_HTF synthesis per MA period
    ready_pos = np.flatnonzero(htf_ready_arr)
    if ready_pos.size > 0:
        u_ready = u_last_arr[ready_pos]
        eq_pos = ready_pos[~has_running_arr[ready_pos]]
        run_cand_mask = has_running_arr[ready_pos] & ltf_win_clean_arr[ready_pos]
        run_pos_all = ready_pos[run_cand_mask]

        for p in p_tuple:
            # Confirmed_HTF mapped onto all htf_ready positions
            c_rdy = htf_pre.conf_ready[p][u_ready]
            c_vrdy = htf_pre.conf_vel_ready[p][u_ready]
            confirmed_ready[p][ready_pos] = c_rdy
            confirmed_vel_ready[p][ready_pos] = c_vrdy
            confirmed_sma_int[p][ready_pos] = htf_pre.sma_int[p][u_ready]
            confirmed_i_act[p][ready_pos] = htf_pre.i_act[p][u_ready]
            confirmed_i_drop[p][ready_pos] = htf_pre.i_drop[p][u_ready]
            confirmed_vel[p][ready_pos] = htf_pre.vel[p][u_ready]
            confirmed_dist_c[p][ready_pos] = htf_pre.dist_c[p][u_ready]

            # Patch F1: When tau == htf.close_ts[u_last], Running_HTF === Confirmed_HTF[u_last] identically
            if eq_pos.size > 0:
                running_ready[p][eq_pos] = confirmed_ready[p][eq_pos]
                running_vel_ready[p][eq_pos] = confirmed_vel_ready[p][eq_pos]
                sma_run_int[p][eq_pos] = confirmed_sma_int[p][eq_pos]
                i_act_run[p][eq_pos] = confirmed_i_act[p][eq_pos]
                i_drop_open[p][eq_pos] = confirmed_i_drop[p][eq_pos]
                vel_run[p][eq_pos] = confirmed_vel[p][eq_pos]
                dist_c_run[p][eq_pos] = confirmed_dist_c[p][eq_pos]

            # Patch F2 & closed-form Running_HTF synthesis when has_running_htf == True & clean window
            if run_pos_all.size > 0:
                u_run_all = u_last_arr[run_pos_all]
                min_sv = max(p, 61)
                sv_ok = htf.streak_valid[u_run_all] >= min_sv
                if np.any(sv_ok):
                    r_pos = run_pos_all[sv_ok]
                    u_r = u_run_all[sv_ok]
                    roll_idx = u_r - p + 1  # u_last == D - 1 => D - p == u_last - p + 1
                    # Hard invariant: rollout bar must belong to exact same HTF obs_block as u_last
                    if not np.array_equal(htf.obs_block_id[roll_idx], htf.obs_block_id[u_r]):
                        raise RuntimeError(f"HTF_ROLLOUT_BLOCK_BOUNDARY_BREACH:p={p}")

                    sum_prev_i = htf_pre.sma_sum_int[p][u_r]
                    a_prev = htf.safe_atr60_int[u_r]
                    c_roll_i = htf.close_int[roll_idx]
                    c_tau_i = run_c_arr[r_pos]
                    pf = float(p)

                    # Exact int64 rolling update: sum_run_i = sum_prev_i + (c_tau_i - c_roll_i)
                    # Eliminates double-division float ULP drift on large integer prices (e.g. ~1e8)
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
        htf_timeframe=htf.timeframe,
        periods=p_tuple,
        n_ltf=n_ltf,
        n_htf=n_htf,
        max_ltf_close_ts=ltf.max_close_ts,
        max_htf_close_ts=htf.max_close_ts,
        ltf_close_ts=ltf.close_ts.copy(),
        u_last=u_last_arr,
        htf_ready=htf_ready_arr,
        has_running_htf=has_running_arr,
        ltf_window_clean=ltf_win_clean_arr,
        confirmed_close_ts=conf_cts_arr,
        confirmed_obs_block_id=conf_blk_arr,
        confirmed_streak_valid=conf_sv_arr,
        confirmed_v_valid=conf_vvalid_arr,
        confirmed_atr60_denom_int=conf_a60_arr,
        confirmed_open_int=conf_o_arr,
        confirmed_high_int=conf_h_arr,
        confirmed_low_int=conf_l_arr,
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
