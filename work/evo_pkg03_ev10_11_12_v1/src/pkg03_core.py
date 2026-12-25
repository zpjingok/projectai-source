"""Pure Python 3.9.6 standard-library contracts and reference feature operators for
LC5-EVO-D1.2 / CP-3 / Container 3B / Package 03 (`EV10`, `EV11`, `EV12`, `SEC10_3`).

ZERO third-party imports: used by offline `/tmp` replay (`verify_pkg03.py`, unit tests) and as the
pure-Python parity reference for the vectorized NumPy feature builder.

Every candidate feature here is:
  * pure OHLC, bar-order only (ZERO clock / hour / weekday / symbol one-hots: ADV-RT-U20-01),
  * strictly causal (uses bars <= t of the SAME contract only, zero cross-contract stitching),
  * mirror-symmetric under (O,H,L,C) -> (2c-O, 2c-L, 2c-H, 2c-C), s -> -s,
  * normalised by A = ATR60(t) of the same contract (decision-time denominator, never moved),
  * equipped with explicit missingness masks (missing values are set to 0 AND flagged; the mask column
    carries the information, never a silent fake zero).
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

SANDBOX_REL = "work/evo_pkg03_ev10_11_12_v1"
U20_REL = "work/evo_u20_mother_baseline_v1"

D_CUTOFF_SHANGHAI_EXCLUSIVE = 1704067200
P_TRAIN_END_SHANGHAI_EXCLUSIVE = 1577836800
OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)
SEED_ROOT = 20261216
P1_N_ROUNDS = 2000
P2_BOOTSTRAP_B = 20000
FAMILY_M_U = 6
ALPHA_FAMILY = 0.05
ALPHA_BONF_U = ALPHA_FAMILY / FAMILY_M_U

G1_DELTA = 0.015
G1_2DELTA = 0.030
G2_DELTA_AUC = 0.020
G2_DELTA_BS = 0.020
G2_MIN_CLS_FLOOR = -0.010
LOSO_RETENTION_MIN = 0.60
ACTIVE_OVR_CLASSES: Tuple[int, ...] = (0, 1)
RARE_DISCLOSED_CLASSES: Tuple[int, ...] = (2, 3)

# --- Upstream anchors (read-only, verified byte-exact before every stage) ---
U20_MOTHER_POOL_SHA256 = "8ba0af05a5cbdba8ee61ec1a32ebfc634c5bf91e50efaac0e0a9c7b4f8ac4967"
U20_MOTHER_POOL_ROWS = 214184
U20_BLINDED_TRAIN_Y_SHA256 = "0148c6cbc920d5243932a7900901529a13edd0937b83dbd26f92dae3da9874f8"
U20_OUTER_FORECASTS_SHA256 = "66a10fdba011ff04061a4a413492f0f1c0d8b280cfbf66d8ae613c0e784245c0"
U20_OUTER_FORECAST_ROWS = 118542
U20_ELIGIBLE_BARS = 107092

# --- Ledger locks ---
LEDGER_PRE_CP3_LINES = 319
LEDGER_PRE_CP3_BYTES = 212541
LEDGER_PRE_CP3_SHA256 = "3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a"
LEDGER_PRE_3B_LINES = 321
LEDGER_PRE_3B_BYTES = 215817
LEDGER_PRE_3B_SHA256 = "228ad95f82cda9e5c9dcaeba64e16391a2a8058902c2887ad857b494d982f271"
LEDGER_3A_LINES_320_321_SHA256 = "431f3bb2a98f1c18f3726dde65d08f0240342264a86fb8340ad9fe20b1159271"
FIRST_TRIAL_ID = 413

# --- Fixed protocol constants (single values, zero search) ---
EV10_N_SEG = 4
EV10_SEG_LEN = 8
EV10_WINDOW = EV10_N_SEG * EV10_SEG_LEN  # 32
EV12_LONG_SEG_LEN = 32
EV12_LONG_WINDOW = 128
EV11_WINDOW = 32
EV11_PROGRESS_LEVELS: Tuple[float, ...] = (0.25, 0.50, 0.75)
EV11_FLAT_Q = 1.0 / 3.0      # |dC|/A train-fold quantile below which a bar is "flat"
EV11_DOJI_Q = 0.20           # body-fraction train-fold quantile below which a bar is "doji"
EV11_STRONG_Q = 0.60         # body-fraction train-fold quantile at/above which a bar is "strong_body"
EV11_RANGE_Q: Tuple[float, float] = (1.0 / 3.0, 2.0 / 3.0)  # range/A train-fold tertiles
EV11_SMOOTH_ALPHA = 0.5      # additive smoothing for 1st/2nd order transition counts
EV11_N_DIR = 3
EV11_N_SHAPE = 4
EV11_N_RBIN = 3
EV11_N_SYM = EV11_N_DIR * EV11_N_SHAPE * EV11_N_RBIN  # 36

EV10_SEG_COLS: Tuple[str, ...] = tuple(
    "seg%d_%s" % (k, q) for k in range(EV10_N_SEG) for q in ("disp", "range", "path")
)
EV10_MICRO_ORDERED_COLS: Tuple[str, ...] = ("m5_hbl_order_s", "m5_path_eff_s", "m5_exc_ratio_s", "m5_mask_missing")
EV10_MICRO_UNORDERED_COLS: Tuple[str, ...] = ("m5u_mean_range", "m5u_max_range", "m5u_abs_body_sum", "m5_mask_missing")
ENDPOINT32_COLS: Tuple[str, ...] = ("ep32_tot_disp", "ep32_range", "ep32_path", "ep32_mask_missing")
EV11_SHAPE_COLS: Tuple[str, ...] = (
    "sh_net_disp", "sh_max_adverse", "sh_rel_pos", "sh_lvl25", "sh_lvl50", "sh_lvl75", "sh_mask_no_shape",
)
EV11_PACE_COLS: Tuple[str, ...] = ("pace_elapsed", "pace_t50", "pace_last_quarter")
EV11_GRAMMAR_COLS: Tuple[str, ...] = (
    "gr_mean_lp1", "gr_mean_lp2", "gr_tilt1", "gr_tilt2", "gr_dwell_signed", "gr_mean_run",
)


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_hash(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def tr_at(H: Sequence[float], L: Sequence[float], C: Sequence[float], j: int) -> float:
    h, l, pc = float(H[j]), float(L[j]), float(C[j - 1])
    return max(h - l, abs(h - pc), abs(l - pc))


def atr_at(H: Sequence[float], L: Sequence[float], C: Sequence[float], period: int, j: int) -> Optional[float]:
    if j < period:
        return None
    v = sum(tr_at(H, L, C, i) for i in range(j - period + 1, j + 1)) / float(period)
    return v if (math.isfinite(v) and v > 0.0) else None


def mirror_ohlc(O: Sequence[float], H: Sequence[float], L: Sequence[float], C: Sequence[float], c_ref: float):
    """Additive reflection about c_ref with high/low swap (D1.2 §3.1)."""
    return (
        [2.0 * c_ref - float(x) for x in O],
        [2.0 * c_ref - float(x) for x in L],
        [2.0 * c_ref - float(x) for x in H],
        [2.0 * c_ref - float(x) for x in C],
    )


# =============================================================================================
# EV10 / EV12: consecutive equal-length segment triples (old -> new), start from C_{t-W}
# =============================================================================================

def segment_triples(
    H: Sequence[float], L: Sequence[float], C: Sequence[float], t: int, side: int, A: float,
    n_seg: int = EV10_N_SEG, seg_len: int = EV10_SEG_LEN,
) -> Tuple[List[float], int]:
    """Return ([d_0, r_0, p_0, ..., d_{n-1}, r_{n-1}, p_{n-1}], mask_missing).

    Segment k covers closes C[t-W+k*L] -> C[t-W+(k+1)*L] (bars t-W+k*L+1 .. t-W+(k+1)*L), W = n*L:
      d_k = s * (C_end - C_start) / A        (signed close displacement)
      r_k = (max H - min L over the L bars) / A
      p_k = sum |C_j - C_{j-1}| / A          (absolute close path)
    Missing (fewer than W prior same-contract bars): all zeros and mask = 1 (fallback to B).
    """
    W = n_seg * seg_len
    if t - W < 0:
        return [0.0] * (3 * n_seg), 1
    s = float(side)
    out: List[float] = []
    for k in range(n_seg):
        a = t - W + k * seg_len
        b = a + seg_len
        d = s * (float(C[b]) - float(C[a])) / A
        hi = max(float(H[j]) for j in range(a + 1, b + 1))
        lo = min(float(L[j]) for j in range(a + 1, b + 1))
        p = sum(abs(float(C[j]) - float(C[j - 1])) for j in range(a + 1, b + 1)) / A
        out.extend([d, (hi - lo) / A, p])
    return out, 0


def lexsort_triples(triples_flat: Sequence[float], n_seg: int = EV10_N_SEG) -> List[float]:
    """B0: stable lexicographic sort of the n triples by (disp, range, path), ascending."""
    tr = [tuple(float(x) for x in triples_flat[3 * k: 3 * k + 3]) for k in range(n_seg)]
    idx = sorted(range(n_seg), key=lambda k: (tr[k][0], tr[k][1], tr[k][2], k))
    out: List[float] = []
    for k in idx:
        out.extend(tr[k])
    return out


def endpoint32(H: Sequence[float], L: Sequence[float], C: Sequence[float], t: int, side: int, A: float) -> List[float]:
    """Common-baseline B endpoint block: total displacement, window high-low range, absolute path (32 bars)."""
    if t - 32 < 0:
        return [0.0, 0.0, 0.0, 1.0]
    s = float(side)
    tot = s * (float(C[t]) - float(C[t - 32])) / A
    rng = (max(float(H[j]) for j in range(t - 31, t + 1)) - min(float(L[j]) for j in range(t - 31, t + 1))) / A
    pth = sum(abs(float(C[j]) - float(C[j - 1])) for j in range(t - 31, t + 1)) / A
    return [tot, rng, pth, 0.0]


def micro5m_features(
    subs: Sequence[Tuple[float, float, float, float]], side: int, A: float
) -> Dict[str, float]:
    """Causal closed 5m summaries strictly inside bar t (caller guarantees sub_open_ts >= bar_open_ts AND
    sub_close_ts <= bar_close_ts). `subs` = chronological (o, h, l, c). Needs >= 2 sub-bars.

    Ordered (B1):  signed high-before-low order, signed intra-bar path efficiency, signed MFE/MAE ratio.
    Unordered (B0 counterpart, permutation-invariant over sub-bars): mean / max sub-bar range and
    absolute body sum (all / A).
    """
    s = float(side)
    n = len(subs)
    zero = {
        "m5_hbl_order_s": 0.0, "m5_path_eff_s": 0.0, "m5_exc_ratio_s": 0.0,
        "m5u_mean_range": 0.0, "m5u_max_range": 0.0, "m5u_abs_body_sum": 0.0, "m5_mask_missing": 1.0,
    }
    if n < 2:
        return zero
    hs = [float(x[1]) for x in subs]
    ls = [float(x[2]) for x in subs]
    o0 = float(subs[0][0])
    c_last = float(subs[-1][3])
    i_hi = max(range(n), key=lambda i: (hs[i], -i))
    i_lo = min(range(n), key=lambda i: (ls[i], i))
    if i_lo < i_hi:
        order = 1.0
    elif i_hi < i_lo:
        order = -1.0
    else:
        order = 0.0
    path = abs(float(subs[0][3]) - o0) + sum(abs(float(subs[k][3]) - float(subs[k - 1][3])) for k in range(1, n))
    eff = (c_last - o0) / path if path > 0.0 else 0.0
    mx, mn = max(hs), min(ls)
    rng = mx - mn
    exc = (mx + mn - 2.0 * o0) / rng if rng > 0.0 else 0.0
    rngs = [hs[i] - ls[i] for i in range(n)]
    return {
        "m5_hbl_order_s": s * order,
        "m5_path_eff_s": s * eff,
        "m5_exc_ratio_s": s * exc,
        "m5u_mean_range": (sum(rngs) / float(n)) / A,
        "m5u_max_range": max(rngs) / A,
        "m5u_abs_body_sum": sum(abs(float(x[3]) - float(x[0])) for x in subs) / A,
        "m5_mask_missing": 0.0,
    }


# =============================================================================================
# EV11: shape-progress (B_pace) and pace/duration (challenger) from the last 32-bar directional low
# =============================================================================================

def ev11_shape_pace(C: Sequence[float], t: int, side: int, A: float) -> Dict[str, float]:
    """Directional low m* = the LATEST bar in [t-32, t] minimising s*C. Progress along cumulative absolute
    close change from m* to t; level q is read at the FIRST bar whose cumulative path >= q * total.
    Only the already-travelled part is described (no suffix estimate, no future completion time).
    """
    s = float(side)
    zero = {k: 0.0 for k in EV11_SHAPE_COLS + EV11_PACE_COLS}
    zero["sh_mask_no_shape"] = 1.0
    lo_i = t - EV11_WINDOW
    if lo_i < 0:
        return zero
    sc = [s * float(C[j]) for j in range(lo_i, t + 1)]
    mn = min(sc)
    m_rel = max(i for i in range(len(sc)) if sc[i] == mn)
    m = lo_i + m_rel
    mx = max(sc)
    rel_pos = (2.0 * (sc[-1] - mn) / (mx - mn) - 1.0) if mx > mn else 0.0
    if m == t:
        out = dict(zero)
        out["sh_rel_pos"] = rel_pos
        return out
    cum = [0.0]
    for j in range(m + 1, t + 1):
        cum.append(cum[-1] + abs(float(C[j]) - float(C[j - 1])))
    P = cum[-1]
    if P <= 0.0:
        out = dict(zero)
        out["sh_rel_pos"] = rel_pos
        return out
    net = s * (float(C[t]) - float(C[m])) / A
    run_max = s * float(C[m])
    max_adv = 0.0
    for j in range(m, t + 1):
        v = s * float(C[j])
        if v > run_max:
            run_max = v
        max_adv = max(max_adv, (run_max - v) / A)
    lv: Dict[float, Tuple[float, int]] = {}
    for q in EV11_PROGRESS_LEVELS:
        k = next(i for i in range(len(cum)) if cum[i] >= q * P)
        j = m + k
        lv[q] = (s * (float(C[j]) - float(C[m])) / A, j)
    return {
        "sh_net_disp": net,
        "sh_max_adverse": max_adv,
        "sh_rel_pos": rel_pos,
        "sh_lvl25": lv[0.25][0],
        "sh_lvl50": lv[0.50][0],
        "sh_lvl75": lv[0.75][0],
        "sh_mask_no_shape": 0.0,
        "pace_elapsed": (t - m) / float(EV11_WINDOW),
        "pace_t50": (lv[0.50][1] - m) / float(EV11_WINDOW),
        "pace_last_quarter": (t - lv[0.75][1]) / float(EV11_WINDOW),
    }


def ev11_bar_symbol(
    O: Sequence[float], H: Sequence[float], L: Sequence[float], C: Sequence[float], j: int, side: int, A_t: float,
    thr: Dict[str, float],
) -> int:
    """Discrete s-relative bar alphabet (3 dir x 4 shape x 3 range bins = 36) with train-fold thresholds.

    dir   : flat if |dC|/A_t < thr['flat'] else up/down by s*dC (0=down, 1=flat, 2=up)
    shape : 0=doji (body_frac < thr['doji'] or zero range), 1=strong_body (body_frac >= thr['strong']),
            2=tail_with_s (s*(lower_wick-upper_wick) >= 0), 3=tail_against_s
    rbin  : range/A_t tertiles thr['r1'], thr['r2']
    """
    s = float(side)
    dc = float(C[j]) - float(C[j - 1])
    x = s * dc / A_t
    if abs(dc) / A_t < thr["flat"]:
        d = 1
    else:
        d = 2 if x > 0.0 else 0
    rng = float(H[j]) - float(L[j])
    if rng <= 0.0:
        sh = 0
    else:
        bf = abs(float(C[j]) - float(O[j])) / rng
        if bf < thr["doji"]:
            sh = 0
        elif bf >= thr["strong"]:
            sh = 1
        else:
            lw = min(float(O[j]), float(C[j])) - float(L[j])
            uw = float(H[j]) - max(float(O[j]), float(C[j]))
            sh = 2 if s * (lw - uw) >= 0.0 else 3
    rr = rng / A_t
    rb = 0 if rr < thr["r1"] else (1 if rr < thr["r2"] else 2)
    return (d * EV11_N_SHAPE + sh) * EV11_N_RBIN + rb


def sym_dir(sym: int) -> int:
    return sym // (EV11_N_SHAPE * EV11_N_RBIN)


# =============================================================================================
# T01 synthetic fixture (D1.2 §8.2 T01 full-B0 counterexample)
# =============================================================================================

def build_t01_fixture(swap_first_two_segments: bool) -> Dict[str, List[float]]:
    """Common warm-up (300 bars of a deterministic non-zero path), then a 32-bar window whose first two
    8-bar segments each contain ONLY a first-bar intra-bar round trip (100->103->100 or 100->99->100) with
    all other bars flat at 100; the last 16 bars share a non-zero path. Swapping the two segments keeps the
    last 20 bars, TR14, ATR60/ATR240 sums, total displacement, total path, window range and the segment
    MULTISET identical, so B0 must be bit-identical while B1 (ordered ranges) changes.
    """
    O: List[float] = []
    H: List[float] = []
    L: List[float] = []
    C: List[float] = []
    px = 100.0
    for i in range(300):
        step = [0.6, -0.4, 0.3, -0.5, 0.2, 0.4, -0.3, -0.3][i % 8]
        o = px
        c = px + step
        O.append(o)
        H.append(max(o, c) + 0.25)
        L.append(min(o, c) - 0.25)
        C.append(c)
        px = c
    # Re-anchor to exactly 100 with a flat bar so the window starts from C_{t-32} = 100
    O.append(px)
    H.append(max(px, 100.0) + 0.25)
    L.append(min(px, 100.0) - 0.25)
    C.append(100.0)
    seg_a = [(100.0, 103.0, 100.0, 100.0)] + [(100.0, 100.0, 100.0, 100.0)] * 7
    seg_b = [(100.0, 100.0, 99.0, 100.0)] + [(100.0, 100.0, 100.0, 100.0)] * 7
    first, second = (seg_b, seg_a) if swap_first_two_segments else (seg_a, seg_b)
    for (o, h, l, c) in first + second:
        O.append(o)
        H.append(h)
        L.append(l)
        C.append(c)
    tail_steps = [0.5, 0.7, -0.4, 0.9, -0.6, 0.3, 0.8, -0.2, 0.4, -0.7, 0.6, 0.2, -0.3, 0.5, 0.1, 0.4]
    px = 100.0
    for st in tail_steps:
        o = px
        c = px + st
        O.append(o)
        H.append(max(o, c) + 0.3)
        L.append(min(o, c) - 0.3)
        C.append(c)
        px = c
    return {"O": O, "H": H, "L": L, "C": C}
