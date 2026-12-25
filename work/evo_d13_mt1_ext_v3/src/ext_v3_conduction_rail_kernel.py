"""Stage 3 V2.2 B_cruise-first 7-state conduction FSM, closed-form variance coil tightness,
and self-normalized rail geometry kernel for D13-MT1-EXT-V3-01 (V2.2).

Strictly Stage 3 scope only (no Stage 4 Parquet export or verify.py here).
Enforces:
- FORBID_55_PAIR_PARQUET_MATERIALIZATION = True (55 pairs maintained strictly in compact in-memory arrays / .npz).
- V2.2 Revision 1: B_cruise-first 7 active states + state 0 (BROKEN_OR_OPPOSITE), continuous
  PULLBACK_IN_CRUISE_AB -> S_RELAY_AB transition via tau_pb_start = max(tau_weak_a, tau_joint),
  and dual-side laminar_from_ready left-censoring in ORDERED_AB.
- V2.2 Revision 3: Rail inside-piercing depth rho_adv = -dist_adv_a / G === 1 - dist_adv_b / G
  paired with Brownian-normalized outside-rail hover cap z_adv_a <= z_hover_max (zero 1/G distortion).
- Zero-latency structural rail_break = (dist_c_b < 0.0) or (G <= 0.0).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .binding_mt1_v3 import MA_PERIODS_11, PRE20_CUTOFF_TS
from .ext_v3_ma11_kernel import (
    MA11BilateralResult,
    MA11SideResult,
    compute_ma11_bilateral_kernel,
    phi_spread_var,
)
from .mt1_stream_loader import ObsBlockStream

# ---------------------------------------------------------------------------
# Governance & Conduction State Constants
# ---------------------------------------------------------------------------

FORBID_55_PAIR_PARQUET_MATERIALIZATION: bool = True

AUTHORIZED_ADJACENT_PAIRS_10: Tuple[Tuple[int, int], ...] = (
    (3, 5),
    (5, 10),
    (10, 20),
    (20, 35),
    (35, 50),
    (50, 60),
    (60, 120),
    (120, 168),
    (168, 300),
    (300, 600),
)
ALL_MA_PAIRS_55: Tuple[Tuple[int, int], ...] = tuple(
    (a, b) for i, a in enumerate(MA_PERIODS_11) for b in MA_PERIODS_11[i + 1 :]
)
PAIR55_TO_IDX: Dict[Tuple[int, int], int] = {pair: idx for idx, pair in enumerate(ALL_MA_PAIRS_55)}

STATE_NOT_READY: int = -1
STATE_BROKEN_OR_OPPOSITE: int = 0
STATE_STEADY_CRUISE_AB: int = 1
STATE_PULLBACK_IN_CRUISE_AB: int = 2
STATE_S_RELAY_AB: int = 3
STATE_RIGHT_CENSORED_B: int = 4
STATE_ORDERED_AB: int = 5
STATE_SIMULTANEOUS_AB: int = 6
STATE_TRUE_REVERSED_BA: int = 7

CONDUCTION_STATE_NAMES: Dict[int, str] = {
    STATE_NOT_READY: "NOT_READY",
    STATE_BROKEN_OR_OPPOSITE: "BROKEN_OR_OPPOSITE",
    STATE_STEADY_CRUISE_AB: "STEADY_CRUISE_AB",
    STATE_PULLBACK_IN_CRUISE_AB: "PULLBACK_IN_CRUISE_AB",
    STATE_S_RELAY_AB: "S_RELAY_AB",
    STATE_RIGHT_CENSORED_B: "RIGHT_CENSORED_B",
    STATE_ORDERED_AB: "ORDERED_AB",
    STATE_SIMULTANEOUS_AB: "SIMULTANEOUS_AB",
    STATE_TRUE_REVERSED_BA: "TRUE_REVERSED_BA",
}


def _clean_neg_zero(arr: np.ndarray) -> np.ndarray:
    return np.where(arr == 0.0, 0.0, arr)


# ---------------------------------------------------------------------------
# Coherent MA Tuple Enumeration (192 tuples, seamlessly including (50, 60))
# ---------------------------------------------------------------------------


def enumerate_coherent_ma_tuples(
    k_min: int = 2,
    k_max: int = 6,
    min_ratio: float = 1.20,
    max_ratio: float = 3.60,
    max_period: int = 168,
) -> List[Tuple[int, ...]]:
    """Pure geometric enumeration of coherent MA tuples whose adjacent ratios lie in [min_ratio, max_ratio].

    Default parameters match EXT_V2 exactly (192 tuples, including (50, 60) where 60/50 == 1.20).
    """
    pool = [p for p in MA_PERIODS_11 if p <= int(max_period)]
    out: List[Tuple[int, ...]] = []

    def _dfs(path: List[int], start_idx: int) -> None:
        if len(path) >= int(k_min):
            out.append(tuple(path))
        if len(path) == int(k_max):
            return
        for idx in range(start_idx, len(pool)):
            cand = pool[idx]
            if not path:
                _dfs([cand], idx + 1)
            else:
                ratio = float(cand) / float(path[-1])
                if float(min_ratio) - 1e-12 <= ratio <= float(max_ratio) + 1e-12:
                    _dfs(path + [cand], idx + 1)

    _dfs([], 0)
    out.sort(key=lambda t: (len(t), t))
    return out


# ---------------------------------------------------------------------------
# 55-Pair Compact Conduction & Break Clock Result
# ---------------------------------------------------------------------------


@dataclass
class Pair55SideConduction:
    """Compact 55-pair conduction tensor for one direction (+1 or -1); never materialized to Parquet wide table."""

    direction: int
    n_bars: int
    pairs: Tuple[Tuple[int, int], ...]
    pair_to_idx: Dict[Tuple[int, int], int]

    # Compact shape (n_pairs, n_bars)
    state_code: np.ndarray         # int8 (-1 not ready, 0..7 states)
    ratio: np.ndarray              # float64 (NaN when undefined)
    gap_g: np.ndarray              # float64 (directed spread s*(SMA_a - SMA_b)/A_t)
    tau_break_obs_idx: np.ndarray  # int64 (-1 if never broken since ready in obs_block)

    def pair_view(self, p_a: int, p_b: int) -> Dict[str, np.ndarray]:
        idx = self.pair_to_idx[(int(p_a), int(p_b))]
        return {
            "state_code": self.state_code[idx],
            "ratio": self.ratio[idx],
            "gap_g": self.gap_g[idx],
            "tau_break_obs_idx": self.tau_break_obs_idx[idx],
        }


@dataclass
class Pair55BilateralConduction:
    """Bilateral (+1 long and -1 short) compact 55-pair conduction result."""

    symbol: str
    timeframe: str
    n_bars: int
    max_close_ts: Optional[int]
    pairs: Tuple[Tuple[int, int], ...]
    forbid_55_pair_parquet_materialization: bool
    long: Pair55SideConduction
    short: Pair55SideConduction

    def side(self, direction: int) -> Pair55SideConduction:
        if isinstance(direction, bool) or int(direction) not in (1, -1):
            raise ValueError(f"INVALID_DIRECTION:{direction!r}")
        return self.long if int(direction) == 1 else self.short


def _compute_side_pair_conduction(
    stream: ObsBlockStream,
    ma11_side: MA11SideResult,
    *,
    pairs: Tuple[Tuple[int, int], ...],
    denom_int: np.ndarray,
) -> Pair55SideConduction:
    """Compute exact V2.2 B_cruise-first 7-state conduction classification across ordered pairs."""
    s_int = int(ma11_side.direction)
    n = stream.n_bars
    n_pairs = len(pairs)
    ci = stream.close_int

    state_code = np.full((n_pairs, n), STATE_NOT_READY, dtype=np.int8)
    ratio = np.full((n_pairs, n), np.nan, dtype=np.float64)
    gap_g = np.full((n_pairs, n), np.nan, dtype=np.float64)
    tau_break_obs_idx = np.full((n_pairs, n), -1, dtype=np.int64)

    pair_to_idx = {pair: idx for idx, pair in enumerate(pairs)}
    needed_periods = sorted({p for pair in pairs for p in pair})

    for blk_s, blk_e in stream.valid_blocks:
        length = blk_e - blk_s
        if length <= 0:
            continue
        c_run = ci[blk_s:blk_e]
        a_run = denom_int[blk_s:blk_e]
        pref_c = np.empty(length + 1, dtype=np.int64)
        pref_c[0] = 0
        np.cumsum(c_run, out=pref_c[1:])

        # Precompute exact int64 rolling sums for needed periods inside this obs_block
        sum_map: Dict[int, np.ndarray] = {}
        for p in needed_periods:
            if length >= p:
                s_arr = np.zeros(length, dtype=np.int64)
                s_arr[p - 1 : length] = pref_c[p : length + 1] - pref_c[0 : length + 1 - p]
                sum_map[p] = s_arr

        for p_idx, (p_a, p_b) in enumerate(pairs):
            j_ready = max(p_b, 60)  # streak_valid >= max(p_b + 1, 61)
            if length <= j_ready:
                continue

            sum_a = sum_map[p_a][j_ready:length]
            sum_b = sum_map[p_b][j_ready:length]
            a_v = a_run[j_ready:length]

            # Exact int64 spread numerator: s * (p_b * sum_a - p_a * sum_b)
            # Zero cancellation error at SMA_a == SMA_b & exact 0.0 bilateral mirror symmetry
            g_num_int = s_int * (p_b * sum_a - p_a * sum_b)
            g_vals = _clean_neg_zero(g_num_int.astype(np.float64) / (float(p_a) * float(p_b) * a_v))

            g_start = blk_s + j_ready
            gap_g[p_idx, g_start:blk_e] = g_vals

            la_v = ma11_side.l_act[p_a][g_start:blk_e]
            lb_v = ma11_side.l_act[p_b][g_start:blk_e]
            taa_v = ma11_side.tau_act_obs_idx[p_a][g_start:blk_e]
            tab_v = ma11_side.tau_act_obs_idx[p_b][g_start:blk_e]
            twa_v = ma11_side.tau_weak_obs_idx[p_a][g_start:blk_e]
            lama_v = ma11_side.laminar_from_ready[p_a][g_start:blk_e]
            lamb_v = ma11_side.laminar_from_ready[p_b][g_start:blk_e]

            m_len = length - j_ready
            st_buf = np.empty(m_len, dtype=np.int8)
            rat_buf = np.full(m_len, np.nan, dtype=np.float64)
            tb_buf = np.empty(m_len, dtype=np.int64)

            tau_mech = 0.5 * float(p_b - p_a)
            half_pa = 0.5 * float(p_a)
            tau_break = -1

            for off in range(m_len):
                obs_j = j_ready + off
                if g_num_int[off] <= 0:
                    tau_break = obs_j
                    st_buf[off] = STATE_BROKEN_OR_OPPOSITE
                    tb_buf[off] = tau_break
                    continue

                tb_buf[off] = tau_break
                la = int(la_v[off])
                lb = int(lb_v[off])
                taa = int(taa_v[off])
                tab = int(tab_v[off])
                twa = int(twa_v[off])

                tau_joint = tab if tab >= (tau_break + 1) else (tau_break + 1)
                b_cruise = (lb == 1) and ((obs_j - tau_joint) >= tau_mech)

                if b_cruise:
                    tau_pb_start = twa if twa >= tau_joint else tau_joint
                    if la == 1 and taa <= tau_joint:
                        st_buf[off] = STATE_STEADY_CRUISE_AB
                        rat_buf[off] = 0.0
                    elif la == 0:
                        st_buf[off] = STATE_PULLBACK_IN_CRUISE_AB
                        rat_buf[off] = float(obs_j - tau_pb_start) / half_pa
                    else:
                        # V2.2 R1 invariant: la == 1 and taa > tau_joint => taa > max(twa, tau_joint)
                        if taa <= tau_pb_start:
                            raise RuntimeError(
                                f"V2_2_R1_RELAY_INVARIANT_BREACH:taa={taa},pb_start={tau_pb_start},pair={(p_a,p_b)}"
                            )
                        st_buf[off] = STATE_S_RELAY_AB
                        rat_buf[off] = float(taa - tau_pb_start) / half_pa
                else:
                    if lb == 0:
                        st_buf[off] = STATE_RIGHT_CENSORED_B
                        if la == 1:
                            rat_buf[off] = float(obs_j - taa) / tau_mech
                    elif la == 1 and taa < tab:
                        st_buf[off] = STATE_ORDERED_AB
                        if not (bool(lama_v[off]) or bool(lamb_v[off])):
                            rat_buf[off] = float(tab - taa) / tau_mech
                    elif la == 1 and taa == tab:
                        st_buf[off] = STATE_SIMULTANEOUS_AB
                        rat_buf[off] = 0.0
                    else:
                        st_buf[off] = STATE_TRUE_REVERSED_BA

            state_code[p_idx, g_start:blk_e] = st_buf
            ratio[p_idx, g_start:blk_e] = rat_buf
            tau_break_obs_idx[p_idx, g_start:blk_e] = tb_buf

    return Pair55SideConduction(
        direction=s_int,
        n_bars=n,
        pairs=pairs,
        pair_to_idx=pair_to_idx,
        state_code=state_code,
        ratio=ratio,
        gap_g=gap_g,
        tau_break_obs_idx=tau_break_obs_idx,
    )


def compute_pair55_conduction(
    stream: ObsBlockStream,
    ma11: Optional[MA11BilateralResult] = None,
    *,
    pairs: Sequence[Tuple[int, int]] = ALL_MA_PAIRS_55,
    cutoff_ts: int = PRE20_CUTOFF_TS,
    denom_override_int: Optional[np.ndarray] = None,
) -> Pair55BilateralConduction:
    """Compute bilateral 55-pair (or subset) compact conduction state machine & break clocks."""
    if stream.max_close_ts is not None and stream.max_close_ts >= int(cutoff_ts):
        raise RuntimeError(f"PAIR55_PRE20_CUTOFF_VIOLATION:{stream.max_close_ts}>={cutoff_ts}")

    pairs_tuple = tuple((int(a), int(b)) for a, b in pairs)
    for a, b in pairs_tuple:
        if a < 2 or b <= a:
            raise ValueError(f"INVALID_ORDERED_PAIR:{(a, b)!r}")

    if ma11 is None:
        req_periods = tuple(sorted({p for pair in pairs_tuple for p in pair}))
        ma11 = compute_ma11_bilateral_kernel(
            stream, periods=req_periods, cutoff_ts=cutoff_ts, denom_override_int=denom_override_int
        )

    denom = stream.safe_atr60_int if denom_override_int is None else np.asarray(denom_override_int, dtype=np.float64)
    long_c = _compute_side_pair_conduction(stream, ma11.long, pairs=pairs_tuple, denom_int=denom)
    short_c = _compute_side_pair_conduction(stream, ma11.short, pairs=pairs_tuple, denom_int=denom)

    return Pair55BilateralConduction(
        symbol=stream.symbol,
        timeframe=stream.timeframe,
        n_bars=stream.n_bars,
        max_close_ts=stream.max_close_ts,
        pairs=pairs_tuple,
        forbid_55_pair_parquet_materialization=FORBID_55_PAIR_PARQUET_MATERIALIZATION,
        long=long_c,
        short=short_c,
    )


# ---------------------------------------------------------------------------
# Closed-Form Variance Normalized Coil Tightness w_coil_tilde
# ---------------------------------------------------------------------------


def compute_w_coil_tilde(
    stream: ObsBlockStream,
    periods: Sequence[int],
    *,
    denom_override_int: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Compute dimensionless closed-form variance normalized coil tightness for any ordered MA tuple q_1 < ... < q_{M+1}.

    Formula: w_coil_tilde = mean_{j=1..M} ( |SMA_{q_{j+1}} - SMA_{q_j}| / (sqrt(phi_spread_var(q_j, q_{j+1})) * A_t) ).
    Defined where streak_valid >= max(q_{M+1}, 61); NaN otherwise.
    """
    q_tuple = tuple(int(q) for q in periods)
    if len(q_tuple) < 2:
        raise ValueError(f"COIL_TUPLE_TOO_SHORT:{q_tuple!r}")
    for j in range(len(q_tuple) - 1):
        if q_tuple[j] < 2 or q_tuple[j + 1] <= q_tuple[j]:
            raise ValueError(f"COIL_TUPLE_NOT_STRICTLY_INCREASING:{q_tuple!r}")

    n = stream.n_bars
    out = np.full(n, np.nan, dtype=np.float64)
    ci = stream.close_int
    denom = stream.safe_atr60_int if denom_override_int is None else np.asarray(denom_override_int, dtype=np.float64)
    m_pairs = len(q_tuple) - 1
    q_max = q_tuple[-1]
    j_ready = max(q_max - 1, 60)

    pair_scales = [
        (q_tuple[j], q_tuple[j + 1], float(q_tuple[j]) * float(q_tuple[j + 1]) * math.sqrt(phi_spread_var(q_tuple[j], q_tuple[j + 1])))
        for j in range(m_pairs)
    ]

    for blk_s, blk_e in stream.valid_blocks:
        length = blk_e - blk_s
        if length <= j_ready:
            continue
        c_run = ci[blk_s:blk_e]
        a_v = denom[blk_s + j_ready : blk_e]
        pref_c = np.empty(length + 1, dtype=np.int64)
        pref_c[0] = 0
        np.cumsum(c_run, out=pref_c[1:])

        acc = np.zeros(length - j_ready, dtype=np.float64)
        for qa, qb, scale_ab in pair_scales:
            sum_a = pref_c[j_ready + 1 : length + 1] - pref_c[j_ready + 1 - qa : length + 1 - qa]
            sum_b = pref_c[j_ready + 1 : length + 1] - pref_c[j_ready + 1 - qb : length + 1 - qb]
            abs_num = np.abs(qb * sum_a - qa * sum_b)
            acc += abs_num.astype(np.float64) / (scale_ab * a_v)

        out[blk_s + j_ready : blk_e] = acc / float(m_pairs)

    return out


# ---------------------------------------------------------------------------
# Rail Self-Normalized Relative Geometry, V2.2 R3 Hover Cap & Zero-Latency Break
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RailQuantileConfig:
    """Dimensionless rail-geometry quantile thresholds (calibrated strictly on < 2020-01-01 unlabeled distributions).

    - c_open: minimum rail opening in units of sqrt(Phi(a, b))
    - beta: minimum slow-rail moat fraction (guarantees dist_adv_b >= beta * G > 0)
    - z_hover_max: V2.2 R3 Brownian-normalized outside-rail hover cap on z_adv_a (0.0 => strict fast-rail pierce)
    - z_max: Patch D Brownian-normalized exhaustion-island cap on z_close_a
    """

    c_open: float
    beta: float
    z_hover_max: float
    z_max: float

    def __post_init__(self) -> None:
        if self.c_open < 0.0:
            raise ValueError(f"INVALID_C_OPEN:{self.c_open}")
        if not (0.0 <= self.beta < 1.0):
            raise ValueError(f"INVALID_BETA:{self.beta}")
        if self.z_hover_max < 0.0:
            raise ValueError(f"INVALID_Z_HOVER_MAX:{self.z_hover_max}")
        if self.z_max <= 0.0:
            raise ValueError(f"INVALID_Z_MAX:{self.z_max}")


@dataclass
class RailGeometryResult:
    """Per-bar self-normalized rail geometry & zero-latency break output for one ordered pair (a < b) and direction."""

    pair: Tuple[int, int]
    direction: int
    config: RailQuantileConfig
    n_bars: int

    rail_ready: np.ndarray        # bool (streak_valid >= max(b, 61))
    gap_g: np.ndarray             # float64 (s * (SMA_a - SMA_b) / A_t)
    rail_open: np.ndarray         # bool (v_valid & G >= max(c_open * sqrt(Phi(a,b)), 3 * eta_t))
    rho_adv: np.ndarray           # float64 (NaN if not rail_open, else -dist_adv_a / G === 1 - dist_adv_b / G)
    z_adv_a: np.ndarray           # float64 (from Stage 2: dist_adv_a / sqrt(Psi(a)))
    z_close_a: np.ndarray         # float64 (from Stage 2: dist_c_a / sqrt(Psi(a)))

    deep_pierce_ok: np.ndarray    # bool (rail_open & rho_adv <= 1 - beta)
    hover_ok: np.ndarray          # bool (rail_open & z_adv_a <= z_hover_max)
    close_island_ok: np.ndarray   # bool (rail_open & 0 < z_close_a <= z_max)
    impulse_ok: np.ndarray        # bool (rail_open & bar_body_atr60 > 0 & clv_dir > 0)
    rail_touch_valid: np.ndarray  # bool (all four rail sub-gates pass)
    rail_break: np.ndarray        # bool (rail_ready & ((dist_c_b < 0) | (G <= 0)))


def calibrate_rail_quantiles_pre20(
    streams: Sequence[ObsBlockStream],
    pair: Tuple[int, int],
    *,
    q_open: float = 0.25,
    beta: float = 0.10,
    q_hover: float = 0.50,
    q_close_upper: float = 0.95,
    cutoff_ts: int = PRE20_CUTOFF_TS,
) -> RailQuantileConfig:
    """Calibrate RailQuantileConfig strictly from < 2020-01-01 unlabeled stream distributions (zero Y access)."""
    p_a, p_b = int(pair[0]), int(pair[1])
    sqrt_phi = math.sqrt(phi_spread_var(p_a, p_b))
    g_norm_samples: List[np.ndarray] = []
    z_adv_pos_samples: List[np.ndarray] = []
    z_close_pos_samples: List[np.ndarray] = []

    for st in streams:
        if st.max_close_ts is not None and st.max_close_ts >= int(cutoff_ts):
            raise RuntimeError(f"CALIBRATE_PRE20_CUTOFF_VIOLATION:{st.max_close_ts}>={cutoff_ts}")
        ma = compute_ma11_bilateral_kernel(st, periods=(p_a, p_b), cutoff_ts=cutoff_ts)
        for sd in (ma.long, ma.short):
            rdy = sd.ready_dist[p_b] & st.v_valid
            if not np.any(rdy):
                continue
            g_pos = (float(sd.direction) * (sd.sma_int[p_a][rdy] - sd.sma_int[p_b][rdy])) / st.safe_atr60_int[rdy]
            pos_m = g_pos > 0.0
            if np.any(pos_m):
                g_norm_samples.append(g_pos[pos_m] / sqrt_phi)
                za = sd.z_adv[p_a][rdy][pos_m]
                zc = sd.z_close[p_a][rdy][pos_m]
                za_pos = za[za > 0.0]
                zc_pos = zc[zc > 0.0]
                if za_pos.size > 0:
                    z_adv_pos_samples.append(za_pos)
                if zc_pos.size > 0:
                    z_close_pos_samples.append(zc_pos)

    c_open = float(np.quantile(np.concatenate(g_norm_samples), q_open)) if g_norm_samples else 0.25
    z_hover_max = float(np.quantile(np.concatenate(z_adv_pos_samples), q_hover)) if z_adv_pos_samples else 0.50
    z_max = float(np.quantile(np.concatenate(z_close_pos_samples), q_close_upper)) if z_close_pos_samples else 2.50
    return RailQuantileConfig(
        c_open=max(0.0, c_open),
        beta=float(beta),
        z_hover_max=max(0.0, z_hover_max),
        z_max=max(1e-6, z_max),
    )


def compute_rail_geometry(
    stream: ObsBlockStream,
    ma11_side: MA11SideResult,
    pair: Tuple[int, int],
    config: RailQuantileConfig,
    *,
    denom_override_int: Optional[np.ndarray] = None,
) -> RailGeometryResult:
    """Compute self-normalized rail depth rho_adv, V2.2 R3 hover guard, Patch D island guard, and zero-latency rail_break."""
    p_a, p_b = int(pair[0]), int(pair[1])
    if p_a < 2 or p_b <= p_a:
        raise ValueError(f"INVALID_RAIL_PAIR:{pair!r}")
    s_int = int(ma11_side.direction)
    n = stream.n_bars
    ci = stream.close_int
    denom = stream.safe_atr60_int if denom_override_int is None else np.asarray(denom_override_int, dtype=np.float64)

    rail_ready = ma11_side.ready_dist[p_b].copy()
    gap_g = np.full(n, np.nan, dtype=np.float64)
    g_le_zero = np.zeros(n, dtype=bool)
    j_ready = max(p_b - 1, 60)

    # Exact int64 numerator for G so G <= 0.0 and rho_adv have exact 0.0 mirror symmetry
    for blk_s, blk_e in stream.valid_blocks:
        length = blk_e - blk_s
        if length <= j_ready:
            continue
        c_run = ci[blk_s:blk_e]
        a_v = denom[blk_s + j_ready : blk_e]
        pref_c = np.empty(length + 1, dtype=np.int64)
        pref_c[0] = 0
        np.cumsum(c_run, out=pref_c[1:])
        sum_a = pref_c[j_ready + 1 : length + 1] - pref_c[j_ready + 1 - p_a : length + 1 - p_a]
        sum_b = pref_c[j_ready + 1 : length + 1] - pref_c[j_ready + 1 - p_b : length + 1 - p_b]
        g_num = s_int * (p_b * sum_a - p_a * sum_b)
        g_start = blk_s + j_ready
        gap_g[g_start:blk_e] = _clean_neg_zero(g_num.astype(np.float64) / (float(p_a) * float(p_b) * a_v))
        g_le_zero[g_start:blk_e] = g_num <= 0

    sqrt_phi = math.sqrt(phi_spread_var(p_a, p_b))
    min_open_thresh = np.maximum(config.c_open * sqrt_phi, 3.0 * stream.eta_t)
    rail_open = rail_ready & stream.v_valid & (~g_le_zero) & (gap_g >= min_open_thresh)

    rho_adv = np.full(n, np.nan, dtype=np.float64)
    dist_adv_a = ma11_side.dist_adv[p_a]
    if np.any(rail_open):
        rho_adv[rail_open] = _clean_neg_zero(-dist_adv_a[rail_open] / gap_g[rail_open])

    z_adv_a = ma11_side.z_adv[p_a]
    z_close_a = ma11_side.z_close[p_a]
    dist_c_b = ma11_side.dist_c[p_b]

    deep_pierce_ok = np.zeros(n, dtype=bool)
    hover_ok = np.zeros(n, dtype=bool)
    close_island_ok = np.zeros(n, dtype=bool)
    impulse_ok = np.zeros(n, dtype=bool)

    if np.any(rail_open):
        deep_pierce_ok[rail_open] = rho_adv[rail_open] <= (1.0 - config.beta)
        hover_ok[rail_open] = z_adv_a[rail_open] <= config.z_hover_max
        close_island_ok[rail_open] = (z_close_a[rail_open] > 0.0) & (z_close_a[rail_open] <= config.z_max)
        impulse_ok[rail_open] = (ma11_side.bar_body_atr60[rail_open] > 0.0) & (ma11_side.clv_dir[rail_open] > 0.0)

    rail_touch_valid = rail_open & deep_pierce_ok & hover_ok & close_island_ok & impulse_ok
    rail_break = rail_ready & ((dist_c_b < 0.0) | g_le_zero)

    return RailGeometryResult(
        pair=(p_a, p_b),
        direction=s_int,
        config=config,
        n_bars=n,
        rail_ready=rail_ready,
        gap_g=gap_g,
        rail_open=rail_open,
        rho_adv=rho_adv,
        z_adv_a=z_adv_a,
        z_close_a=z_close_a,
        deep_pierce_ok=deep_pierce_ok,
        hover_ok=hover_ok,
        close_island_ok=close_island_ok,
        impulse_ok=impulse_ok,
        rail_touch_valid=rail_touch_valid,
        rail_break=rail_break,
    )
