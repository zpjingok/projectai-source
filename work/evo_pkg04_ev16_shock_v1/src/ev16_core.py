"""Pure Python 3.9.6 standard-library contracts and reference feature operators for
LC5-EVO-D1.2 / CP-3 / Container 3C / Package 04 (`EV16` Big-Bar Shock First-Wave & Evolution).

ZERO third-party imports so offline `/tmp` replay (`verify_ev16.py`, unit tests) is 100% self-contained
and serves as the bit-exact parity reference for the vectorized NumPy feature builder.

Every candidate delta feature here is:
  * 100% pure OHLC, bar-order only (ZERO clock / hour / weekday / symbol one-hots),
  * strictly causal (uses bars <= t of the SAME contract only; shock trigger uses lagged ATR_24(t-1)),
  * 100% mirror-symmetric under (O,H,L,C) -> (2c-O, 2c-L, 2c-H, 2c-C), which flips s = sign(C_t - O_t) -> -s,
  * normalized by decision-time A = ATR60(t) (trigger uses strictly lagged ATR24(t-1)),
  * equipped with explicit missingness masks (zero fake-zero).
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

SANDBOX_REL = "work/evo_pkg04_ev16_shock_v1"
U20_REL = "work/evo_u20_mother_baseline_v1"
PKG03_REL = "work/evo_pkg03_ev10_11_12_v1"

D_CUTOFF_SHANGHAI_EXCLUSIVE = 1704067200
P_TRAIN_END_SHANGHAI_EXCLUSIVE = 1577836800
OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)
SEED_ROOT = 20261216
P1_N_ROUNDS = 2000
P2_BOOTSTRAP_B = 20000
FAMILY_M_U = 6
ALPHA_FAMILY = 0.05
ALPHA_BONF_U = ALPHA_FAMILY / FAMILY_M_U

SHOCK_TRIGGER_THRESHOLD = 1.5
G2_DELTA_AUC = 0.020
G2_2DELTA_AUC = 0.040
G2_DELTA_BS = 0.020
G2_MIN_CLS_FLOOR = -0.010
LOSO_RETENTION_MIN = 0.60
ACTIVE_OVR_CLASSES: Tuple[int, ...] = (0, 1)
RARE_DISCLOSED_CLASSES: Tuple[int, ...] = (2, 3)
SUBBRANCH_05_MIN_CLASS_N = 100

# --- Upstream sealed anchors (read-only, verified byte-exact before every stage) ---
U20_MOTHER_POOL_SHA256 = "8ba0af05a5cbdba8ee61ec1a32ebfc634c5bf91e50efaac0e0a9c7b4f8ac4967"
U20_MOTHER_POOL_ROWS = 214184
U20_BLINDED_TRAIN_Y_SHA256 = "0148c6cbc920d5243932a7900901529a13edd0937b83dbd26f92dae3da9874f8"
U20_OUTER_FORECASTS_SHA256 = "66a10fdba011ff04061a4a413492f0f1c0d8b280cfbf66d8ae613c0e784245c0"
U20_OUTER_FORECAST_ROWS = 118542
U20_ELIGIBLE_BARS = 107092

PKG03_FAMILY_MANIFEST_SHA256 = "a2cff6cd3ec50fb823bb80a5eb37a23afbf309c911f96469ae939a8b6751975a"
PKG03_REVIEW_ZIP_SHA256 = "8a0f66a7ae421e124097f09907a0961db96461d61694ffe4a8528e0a445609cf"
PKG03_EV11_SLOT_P = 0.6890155492225388

# --- Ledger locks ---
LEDGER_PRE_CP3_LINES = 319
LEDGER_PRE_CP3_BYTES = 212541
LEDGER_PRE_CP3_SHA256 = "3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a"
LEDGER_PRE_3C_LINES = 329
LEDGER_PRE_3C_BYTES = 224702
LEDGER_PRE_3C_SHA256 = "62013540617ef51bfcd0d7aad4391526a5e17eb3cd202467bdf62010f374f400"
LEDGER_3A_3B_LINES_320_329_SHA256 = "17195a3e0654610e4965614360cf97148b48dc0587f673a527d4db7a36631785"
FIRST_TRIAL_ID = 421

# --- Fixed protocol feature definitions (zero search) ---
EV16_N_SEG = 4
EV16_SEG_LEN = 8
EV16_PRE_WINDOW = EV16_N_SEG * EV16_SEG_LEN  # 32 bars ending at t-1 (C_{t-33} -> C_{t-1})
EV16_CONSEC_CAP = 32

# Same-pool baseline B_shock continuous columns (plus 14 unsigned sym/sess one-hots in B_shock; omitted in B_shock_no_clock)
B_SHOCK_CONT_COLS: Tuple[str, ...] = (
    "bar_shock_d8",
    "b_std",
    "mask_missing_atr240",
    "q_std",
    "b_sq",
    "q_sq",
    "b_q",
    "log_atr24_prev_atr60",
)

# Candidate Block 1: Causal intra-bar 5m microstructure of shock bar t (6 cols, 0 clock/symbol)
EV16_MICRO5M_COLS: Tuple[str, ...] = (
    "m5_peak_time_frac",
    "m5_max_counter_exc",
    "m5_late_vs_early_push",
    "m5_close_near_extreme",
    "m5_path_eff",
    "m5_mask_missing",
)

# Candidate Block 2: Causal pre-shock background & shock-bar structure (20 cols, 0 clock/symbol)
EV16_PRE_SEG_COLS: Tuple[str, ...] = tuple(
    "pre_seg%d_%s" % (k, q) for k in range(EV16_N_SEG) for q in ("disp", "range", "path")
)
EV16_PRE_STRUCT_COLS: Tuple[str, ...] = EV16_PRE_SEG_COLS + (
    "pre_seg32_mask_missing",
    "pre_comp_atr14_atr60",
    "pre_comp_mask_missing",
    "shock_fav_wick_atr",
    "shock_adv_wick_atr",
    "shock_close_pos",
    "pre_consec_same_dir",
    "pre_post_vs_pre_path_ratio",
)

EV16_CANDIDATE_DELTA_COLS: Tuple[str, ...] = EV16_MICRO5M_COLS + EV16_PRE_STRUCT_COLS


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


def causal_bar_shock_d8(
    O: Sequence[float], H: Sequence[float], L: Sequence[float], C: Sequence[float], t: int
) -> Tuple[Optional[float], int]:
    """Strictly causal single-bar shock D8_shock = |C_t - O_t| / ATR_24(t-1) and direction s = sign(C_t - O_t).

    NEVER includes current bar t in the ATR_24 denominator.
    """
    a24_prev = atr_at(H, L, C, 24, t - 1)
    if a24_prev is None or a24_prev <= 0.0:
        return None, 0
    body = float(C[t]) - float(O[t])
    d8_shock = abs(body) / a24_prev
    s = 1 if body > 0.0 else (-1 if body < 0.0 else 0)
    return d8_shock, s


def shock_micro5m_features(
    subs: Sequence[Tuple[float, float, float, float]], side: int, A: float
) -> Dict[str, float]:
    """Causal closed 5m microstructure strictly inside shock bar t (sub_open_ts >= bar_open_ts AND
    sub_close_ts <= bar_close_ts). `subs` = chronological (o, h, l, c). Requires >= 2 sub-bars.

    100% mirror-symmetric under reflection (o,h,l,c) -> (2c-o, 2c-l, 2c-h, 2c-c) and side -> -side.
    """
    zero = {
        "m5_peak_time_frac": 0.0,
        "m5_max_counter_exc": 0.0,
        "m5_late_vs_early_push": 0.0,
        "m5_close_near_extreme": 0.0,
        "m5_path_eff": 0.0,
        "m5_mask_missing": 1.0,
    }
    n = len(subs)
    if n < 2 or A <= 0.0:
        return zero
    s = float(side)
    o0 = float(subs[0][0])
    c_last = float(subs[-1][3])

    # 1. Peak timing fraction (earliest sub-bar achieving max favorable excursion)
    fav_vals = [float(x[1]) if side == 1 else float(x[2]) for x in subs]
    adv_vals = [float(x[2]) if side == 1 else float(x[1]) for x in subs]
    fav_exc = [s * (v - o0) for v in fav_vals]
    adv_exc = [s * (o0 - v) for v in adv_vals]
    best_fav = max(fav_exc)
    i_peak = next(i for i, v in enumerate(fav_exc) if v == best_fav)
    peak_time_frac = (float(i_peak) + 0.5) / float(n)

    # 2. Max counter-excursion inside shock bar before close, normalized by A = ATR60(t)
    max_counter_exc = max(0.0, max(adv_exc)) / A

    # 3. Late-vs-early push ratio normalized by sub-bar range
    hs = [float(x[1]) for x in subs]
    ls = [float(x[2]) for x in subs]
    sub_rng = max(hs) - min(ls)
    mid = n // 2
    c_mid = float(subs[mid - 1][3])
    early_push = s * (c_mid - o0)
    late_push = s * (c_last - c_mid)
    late_vs_early = (late_push - early_push) / sub_rng if sub_rng > 0.0 else 0.0

    # 4. Close-near-favorable-extreme in [-1, 1]
    if sub_rng > 0.0:
        if side == 1:
            close_near = 2.0 * (c_last - min(ls)) / sub_rng - 1.0
        else:
            close_near = 2.0 * (max(hs) - c_last) / sub_rng - 1.0
    else:
        close_near = 0.0

    # 5. Intra-bar 5m signed path efficiency in [-1, 1]
    path = abs(float(subs[0][3]) - o0) + sum(
        abs(float(subs[k][3]) - float(subs[k - 1][3])) for k in range(1, n)
    )
    path_eff = s * (c_last - o0) / path if path > 0.0 else 0.0

    return {
        "m5_peak_time_frac": peak_time_frac,
        "m5_max_counter_exc": max_counter_exc,
        "m5_late_vs_early_push": late_vs_early,
        "m5_close_near_extreme": close_near,
        "m5_path_eff": path_eff,
        "m5_mask_missing": 0.0,
    }


def pre_shock_structure_features(
    O: Sequence[float], H: Sequence[float], L: Sequence[float], C: Sequence[float],
    t: int, side: int, A: float,
) -> Dict[str, float]:
    """Causal pre-shock background structure (<= t) + shock-bar wick/close position.

    - EV10 4x8 ordered segments ending at t-1 (bars t-32..t-1 from anchor C_{t-33})
    - Pre-shock compression log(ATR14(t-1) / ATR60(t-1)) with explicit missing mask
    - Shock-bar favorable wick / A, adverse wick / A, signed close position in [-1, 1]
    - Consecutive same-direction closes in shock direction s ending at t-1 (capped at 32, /32)
    - Signed post-half vs pre-half absolute path ratio over bars t-32..t-1
    """
    out: Dict[str, float] = {k: 0.0 for k in EV16_PRE_STRUCT_COLS}
    s = float(side)
    # 1. EV10 4x8 ordered segments ending at t-1 (t_end = t - 1, needs t_end - 32 >= 0 => t >= 33)
    t_end = t - 1
    if t_end - EV16_PRE_WINDOW >= 0 and A > 0.0:
        for k in range(EV16_N_SEG):
            a = t_end - EV16_PRE_WINDOW + k * EV16_SEG_LEN
            b = a + EV16_SEG_LEN
            d = s * (float(C[b]) - float(C[a])) / A
            hi = max(float(H[j]) for j in range(a + 1, b + 1))
            lo = min(float(L[j]) for j in range(a + 1, b + 1))
            p = sum(abs(float(C[j]) - float(C[j - 1])) for j in range(a + 1, b + 1)) / A
            out["pre_seg%d_disp" % k] = d
            out["pre_seg%d_range" % k] = (hi - lo) / A
            out["pre_seg%d_path" % k] = p
        out["pre_seg32_mask_missing"] = 0.0
        # Signed post-half (bars t-16..t-1) vs pre-half (bars t-32..t-17) absolute close path ratio
        pre_p = sum(abs(float(C[j]) - float(C[j - 1])) for j in range(t_end - 31, t_end - 15))
        post_p = sum(abs(float(C[j]) - float(C[j - 1])) for j in range(t_end - 15, t_end + 1))
        tot_p = pre_p + post_p
        out["pre_post_vs_pre_path_ratio"] = (post_p - pre_p) / tot_p if tot_p > 0.0 else 0.0
    else:
        out["pre_seg32_mask_missing"] = 1.0
        out["pre_post_vs_pre_path_ratio"] = 0.0

    # 2. Pre-shock compression log(ATR14(t-1) / ATR60(t-1))
    a14_p = atr_at(H, L, C, 14, t - 1)
    a60_p = atr_at(H, L, C, 60, t - 1)
    if a14_p is not None and a60_p is not None and a14_p > 0.0 and a60_p > 0.0:
        out["pre_comp_atr14_atr60"] = math.log(a14_p / a60_p)
        out["pre_comp_mask_missing"] = 0.0
    else:
        out["pre_comp_atr14_atr60"] = 0.0
        out["pre_comp_mask_missing"] = 1.0

    # 3. Shock-bar favorable & adverse wick (/A) and signed close position
    ot, ht, lt, ct = float(O[t]), float(H[t]), float(L[t]), float(C[t])
    uw = ht - max(ot, ct)
    lw = min(ot, ct) - lt
    if side == 1:
        out["shock_fav_wick_atr"] = uw / A
        out["shock_adv_wick_atr"] = lw / A
    else:
        out["shock_fav_wick_atr"] = lw / A
        out["shock_adv_wick_atr"] = uw / A
    rng_t = ht - lt
    if rng_t > 0.0:
        out["shock_close_pos"] = s * (2.0 * (ct - lt) / rng_t - 1.0)
    else:
        out["shock_close_pos"] = 0.0

    # 4. Consecutive same-direction closes in shock direction s ending at t-1 (capped at 32)
    consec = 0
    j = t - 1
    while j >= 1 and consec < EV16_CONSEC_CAP:
        if s * (float(C[j]) - float(C[j - 1])) > 0.0:
            consec += 1
            j -= 1
        else:
            break
    out["pre_consec_same_dir"] = float(consec) / float(EV16_CONSEC_CAP)
    return out


def weighted_ap_grouped_pure(
    y_true: Sequence[int], scores: Sequence[float], weights: Sequence[float]
) -> float:
    """D1.2 §5 EV16 exact wave-weighted Average Precision with descending grouped ties:
    AP = sum_g (recall_g - recall_{g-1}) * precision_g where tied scores are grouped together.
    """
    pairs = sorted(zip(scores, y_true, weights), key=lambda x: -x[0])
    total_pos = sum(w for _, y, w in pairs if y == 1)
    if total_pos <= 0.0:
        return float("nan")
    cum_pos = 0.0
    cum_all = 0.0
    ap = 0.0
    i = 0
    n = len(pairs)
    while i < n:
        j = i + 1
        sv = pairs[i][0]
        while j < n and pairs[j][0] == sv:
            j += 1
        g_pos = 0.0
        g_all = 0.0
        for k in range(i, j):
            w = float(pairs[k][2])
            g_all += w
            if int(pairs[k][1]) == 1:
                g_pos += w
        cum_pos += g_pos
        cum_all += g_all
        if g_pos > 0.0 and cum_all > 0.0:
            ap += (g_pos / total_pos) * (cum_pos / cum_all)
        i = j
    return ap


def build_synthetic_shock_fixture() -> Dict[str, Any]:
    """Deterministic OHLC + 5m sub-bar fixture with a causal shock bar at t = 120 (D8_shock >= 1.5)."""
    O: List[float] = []
    H: List[float] = []
    L: List[float] = []
    C: List[float] = []
    px = 100.0
    for i in range(120):
        step = [0.4, -0.3, 0.2, -0.35, 0.25, -0.15, 0.3, -0.2][i % 8]
        o = px
        c = px + step
        O.append(o)
        H.append(max(o, c) + 0.35)
        L.append(min(o, c) - 0.35)
        C.append(c)
        px = c
    # Shock bar at t = 120: big bullish body >= 2.5 * ATR24(119)
    o_s = px
    c_s = px + 3.2
    O.append(o_s)
    H.append(c_s + 0.4)
    L.append(o_s - 0.5)
    C.append(c_s)
    # 12 chronological 5m sub-bars inside shock bar t = 120
    subs = [
        (o_s, o_s + 0.2, o_s - 0.5, o_s - 0.2),
        (o_s - 0.2, o_s + 0.3, o_s - 0.4, o_s + 0.1),
        (o_s + 0.1, o_s + 0.6, o_s, o_s + 0.5),
        (o_s + 0.5, o_s + 0.9, o_s + 0.4, o_s + 0.8),
        (o_s + 0.8, o_s + 1.3, o_s + 0.7, o_s + 1.1),
        (o_s + 1.1, o_s + 1.6, o_s + 1.0, o_s + 1.4),
        (o_s + 1.4, o_s + 1.9, o_s + 1.3, o_s + 1.8),
        (o_s + 1.8, o_s + 2.3, o_s + 1.7, o_s + 2.2),
        (o_s + 2.2, o_s + 2.7, o_s + 2.1, o_s + 2.6),
        (o_s + 2.6, o_s + 3.1, o_s + 2.5, o_s + 3.0),
        (o_s + 3.0, c_s + 0.4, o_s + 2.9, c_s + 0.1),
        (c_s + 0.1, c_s + 0.3, c_s - 0.1, c_s),
    ]
    # Add 10 future bars so prefix-truncation tamper can corrupt bars > 120
    px = c_s
    for i in range(10):
        o = px
        c = px + (0.5 if i % 2 == 0 else -0.4)
        O.append(o); H.append(max(o, c) + 0.3); L.append(min(o, c) - 0.3); C.append(c)
        px = c
    return {"O": O, "H": H, "L": L, "C": C, "t": 120, "subs": subs}
