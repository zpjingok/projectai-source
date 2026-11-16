"""Three mutually independent K-bar recognizers for S-trend (v2.1, Run 99, antigravity 2026-11-15).

Upgrades from Run 97 (`s_kbar_recognizers.py`) after Claude Run 98 verification and ZPJ Round 1 review (`kbar_strend_round1`):
1. `recognize_single_entry_k` (H-22 + H-19):
   - Optional `allow_hammer_probe` (`min_probe_body_atr <= t_body < min_body_atr` and `t_R1 >= min_probe_r1`).
   - Round 1 visual review calibration (`ROUND2_SINGLE_KWARGS`, 1 variable per step):
     * Step 1 (Probe standout): `min_probe_body_atr=0.38`, `min_probe_r1=0.25`, `min_probe_rng_ratio=0.85` (bar range >= 0.85x mean of prior 4 bars, "脱颖而出"), `require_probe_slope3_pos=True` (`MA3` 1-bar slope > 0).
     * Step 2 (3-bar close breakout & MA5 support): `nbar_extreme_n=3, nbar_extreme_mode="close"` (`close_ext_3 == 1`) and `require_close_above_ma5=True` (`C[e] > M[5][e]`).
     * Step 3 (Anti-chasing): `reject_chasing_after_strong_prev=True` — rejects `up_run == 2` when `e - 1` already fired a strong bald/near-bald bar (`prev_body >= 0.80` and `prev_R4 <= 0.086`, shifting entry to `-1 bar`), and rejects `up_run >= 3` when bar open is already stretched `o_m10 >= 1.35 ATR` above `MA10`.
2. `recognize_multi_entry_k` (H-23):
   - Round 1 visual review calibration (`ROUND2_MULTI_KWARGS`, 1 variable per step):
     * Step 1 (Box-dependent pause + box breakout): `require_box_pause_and_breakout=True` — requires at least 1 pullback/doji pause bar in `[a..e-1]` (`pause_share > 0.0`) AND `box_close_ext == 1.0` (`C[e] >= max(C[a+1..e])`, "创新高/创新低"), making the recognizer genuinely box-dependent on `a = e - box_len + 1`.
     * Step 2 (Close on with-trend side of MA5 & MA10): `require_close_above_ma5_10=True` (`C[e] > M[5][e]` and `C[e] > M[10][e]`, intercepting `#K14` and `#K18`).
     * Step 3 (Anti-chasing): `reject_chasing_after_strong_prev=True` (intercepting `#K16` at `0 bar` where `-1 bar` already triggered).
   - `exclude_single_entry: bool = False` (and always flags `"is_also_single"` and `"exclusive_multi"`) so that in D-61 layered backtests (`+ 多根入场` layer), hits already triggered by Single-Bar (`H-22`) are never double-counted.
3. `recognize_exit_danger_k` (H-24):
   - Strictly causal (`<= e`) exit / danger K against an open position in direction `d` (`7/8 = 87.5%` approved in Round 1; frozen as-is).

Strict causality & conventions:
- All logic is written once in mirrored-to-long coordinates (`d = +1`); for short (`d = -1`),
  OHLC and all MAs are negated (`O, H, L, C = -o, -l, -h, -c`, `M[p] = -ma[p]`).
- `ATR` = 14-bar simple moving average of True Range, evaluated at `e - 1` (`A = atr[e - 1]`).
- `MA` = simple moving averages of Close (`3, 5, 10, 20, 35, 60, 120`).
- Slopes / accelerations / gaps use 3-bar differences divided by `A = atr[e - 1]`.
- Only data completed at or before decision bar `e` close (`<= e`) is ever accessed.
"""
from __future__ import annotations

from typing import Any
import numpy as np

MAS = (3, 5, 10, 20, 35, 60, 120)
ATR_N = 14
CHAN_BACK = 30
TROUGH_W = 10


def sma(x: np.ndarray, n: int) -> np.ndarray:
    """Simple moving average matching Run 95 / Run 96 `extract.sma`."""
    x = np.asarray(x, dtype=float)
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.insert(x, 0, 0.0))
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def prepare_kbar_series(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
) -> dict[str, Any]:
    """Precompute 14-bar SMA True Range (`atr`) and Close SMAs (`ma`)."""
    o = np.asarray(o, dtype=float)
    h = np.asarray(h, dtype=float)
    l = np.asarray(l, dtype=float)
    c = np.asarray(c, dtype=float)
    prev_c = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.vstack([h - l, np.abs(h - prev_c), np.abs(l - prev_c)]), axis=0)
    if len(tr) > 0:
        tr[0] = h[0] - l[0]
    atr = sma(tr, ATR_N)
    ma = {n: sma(c, n) for n in MAS}
    return {"o": o, "h": h, "l": l, "c": c, "atr": atr, "ma": ma}


def mirror_series(
    series: dict[str, Any],
    d: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[int, np.ndarray]]:
    """Mirror series to long (`d = +1`) or short (`d = -1`)."""
    o, h, l, c, atr, ma = (
        series["o"],
        series["h"],
        series["low"] if "low" in series else series["l"],
        series["c"],
        series["atr"],
        series["ma"],
    )
    if d > 0:
        return o, h, l, c, atr, ma
    return -o, -l, -h, -c, atr, {p: -v for p, v in ma.items()}


def chan_merge(H: np.ndarray, L: np.ndarray, a: int, b: int) -> list[list[float | int]]:
    """Chan containment on bars `a..b` inclusive (strictly causal up to `b`).
    Returns list of `[hi, lo, first_idx, last_idx]` per merged bar.
    """
    m: list[list[float | int]] = []
    a_clamped = max(0, int(a))
    b_clamped = int(b)
    for i in range(a_clamped, b_clamped + 1):
        hi, lo = float(H[i]), float(L[i])
        if m and ((hi <= m[-1][0] and lo >= m[-1][1]) or (hi >= m[-1][0] and lo <= m[-1][1])):
            up = len(m) < 2 or m[-1][0] > m[-2][0]
            if up:
                m[-1][0], m[-1][1] = max(float(m[-1][0]), hi), max(float(m[-1][1]), lo)
            else:
                m[-1][0], m[-1][1] = min(float(m[-1][0]), hi), min(float(m[-1][1]), lo)
            m[-1][3] = i
        else:
            m.append([hi, lo, i, i])
    return m


def compute_ma_dynamics(
    M: dict[int, np.ndarray],
    e: int,
    A: float,
) -> dict[str, float]:
    """MA slopes, accelerations, and gaps at bar `e`, scaled by `A = atr[e - 1]`."""
    def sl(p: int, k: int) -> float:
        if k - 3 < 0:
            return float("nan")
        return float((M[p][k] - M[p][k - 3]) / A)

    s5, s10, s20 = sl(5, e), sl(10, e), sl(20, e)
    s5_prev = sl(5, e - 3)
    s10_prev = sl(10, e - 3)
    s20_prev = sl(20, e - 3)
    g510 = float((M[5][e] - M[10][e]) / A)
    g1020 = float((M[10][e] - M[20][e]) / A)
    g510_prev = float((M[5][e - 3] - M[10][e - 3]) / A) if e >= 3 else float("nan")
    g1020_prev = float((M[10][e - 3] - M[20][e - 3]) / A) if e >= 3 else float("nan")
    s3_1 = float((M[3][e] - M[3][e - 1]) / A) if e >= 1 else float("nan")
    s5_1 = float((M[5][e] - M[5][e - 1]) / A) if e >= 1 else float("nan")
    s10_1 = float((M[10][e] - M[10][e - 1]) / A) if e >= 1 else float("nan")
    s20_1 = float((M[20][e] - M[20][e - 1]) / A) if e >= 1 else float("nan")
    return {
        "slope3_1": s3_1,
        "slope5_1": s5_1,
        "slope10_1": s10_1,
        "slope20_1": s20_1,
        "slope5": s5,
        "slope10": s10,
        "slope20": s20,
        "acc5": float(s5 - s5_prev),
        "acc10": float(s10 - s10_prev),
        "acc20": float(s20 - s20_prev),
        "gap510": g510,
        "gap1020": g1020,
        "dgap510": float(g510 - g510_prev),
        "dgap1020": float(g1020 - g1020_prev),
        "fan": float(M[5][e] > M[10][e] > M[20][e]),
    }


# ============================================================================
# Recognizer 1: Single-Bar Entry K (H-22, with H-19 shape & hammer probe options)
# ============================================================================

def extract_single_entry_features(
    series: dict[str, Any],
    e: int,
    d: int,
    min_history_bars: int = 22,
) -> dict[str, float] | None:
    """Extract strictly causal (`<= e`) features for Single-Bar Entry K at bar `e`."""
    O, H, L, C, atr, M = mirror_series(series, d)
    if e < min_history_bars or e >= len(C):
        return None
    A = float(atr[e - 1])
    r = float(H[e] - L[e])
    if not (np.isfinite(A) and A > 0.0 and r > 0.0):
        return None
    if not np.isfinite(M[20][e - 3]):
        return None

    t_body = float((C[e] - O[e]) / A)
    t_R1 = float((min(O[e], C[e]) - L[e]) / r)
    t_R4 = float((H[e] - max(O[e], C[e])) / r)
    prev4_rng = float(np.mean(H[max(0, e - 4) : e] - L[max(0, e - 4) : e])) if e >= 1 else r
    rng_ratio = float(r / max(prev4_rng, 1e-9))

    prev_body = float((C[e - 1] - O[e - 1]) / A)
    prev_r = max(float(H[e - 1] - L[e - 1]), 1e-9)
    prev_R4 = float((H[e - 1] - max(O[e - 1], C[e - 1])) / prev_r)

    c_m5 = float((C[e] - M[5][e]) / A)
    c_m10 = float((C[e] - M[10][e]) / A)
    o_m10 = float((O[e] - M[10][e]) / A)

    dyn = compute_ma_dynamics(M, e, A)

    ext_feats: dict[str, float] = {}
    for N in (3, 4, 5, 8):
        if e - N + 1 >= 0:
            ext_feats[f"high_ext_{N}"] = float(H[e] >= np.max(H[e - N + 1 : e + 1]))
            ext_feats[f"close_ext_{N}"] = float(C[e] >= np.max(C[e - N + 1 : e + 1]))
        else:
            ext_feats[f"high_ext_{N}"] = 0.0
            ext_feats[f"close_ext_{N}"] = 0.0

    up_run = 0
    k = e
    while k >= 0 and C[k] > O[k]:
        up_run += 1
        k -= 1

    close_above_ma = float(sum(C[e] > M[p][e] for p in (5, 10, 20)))

    return {
        "t_body": t_body,
        "t_R1": t_R1,
        "t_R4": t_R4,
        "rng_ratio": rng_ratio,
        "prev_body": prev_body,
        "prev_R4": prev_R4,
        "c_m5": c_m5,
        "c_m10": c_m10,
        "o_m10": o_m10,
        "h19": float(0.1 <= t_R1 <= 0.5 and 0.0 < t_R4 <= 0.10),
        "close_above_ma": close_above_ma,
        "up_run": float(up_run),
        **dyn,
        **ext_feats,
    }


def recognize_single_entry_k(
    series: dict[str, Any],
    e: int,
    d: int,
    *,
    min_body_atr: float = 0.6,
    max_body_atr: float | None = None,
    max_t_R4: float | None = 0.086,
    min_slope20: float | None = 0.021,
    # Hammer / Small-Body + Long Open-End Wick Probe branch (Run 98 Issue 4 + Round 1 calibration):
    allow_hammer_probe: bool = False,
    min_probe_body_atr: float = 0.20,
    min_probe_r1: float = 0.30,
    min_probe_rng_ratio: float = 0.0,
    require_probe_slope3_pos: bool = False,
    # Round 1 & Round 2 calibrated breakout, non-cap & anti-chasing switches (default off in v1 baseline):
    require_close_above_ma5: bool = False,
    require_close_above_ma5_10: bool = False,
    min_slope5_1: float | None = None,
    fast_ma_period: int | None = None,
    require_fast_ma_slope1_pos: bool = False,
    reject_chasing_after_strong_prev: bool = False,
    max_prev_strong_body_atr: float = 0.80,
    max_prev_strong_r4: float = 0.086,
    max_up3_open_dist_ma10_atr: float = 1.35,
    reject_climax_stretch: bool = False,
    max_climax_body_atr: float = 1.85,
    max_climax_c_m10_atr: float = 2.20,
    # Toggleable parameters (all default off in v1 baseline):
    t_R1_range: tuple[float, float] | None = None,
    require_non_bald: bool = False,
    min_gap1020: float | None = None,
    nbar_extreme_n: int | None = None,
    nbar_extreme_mode: str = "high",
    require_fan: bool = False,
    min_close_above_ma: int | None = None,
    min_history_bars: int = 22,
    return_features_on_fail: bool = True,
) -> dict[str, Any]:
    """Recognizer 1 — Single-Bar Entry K (`H-22`, with `H-19` shape, hammer-probe & Round 1 calibrated options)."""
    if not return_features_on_fail:
        c_arr, o_arr, atr_arr = series["c"], series["o"], series["atr"]
        if e < min_history_bars or e >= len(c_arr):
            return {"passed": False, "sub_type": None, "reason": "insufficient_history", "features": None}
        body_raw = d * (c_arr[e] - o_arr[e])
        if body_raw <= 0.0:
            return {"passed": False, "sub_type": None, "reason": "not_with_trend", "features": None}
        A_raw = atr_arr[e - 1]
        eff_min_body = min(min_body_atr, min_probe_body_atr) if allow_hammer_probe else min_body_atr
        if not (A_raw > 0.0) or (body_raw / A_raw) < eff_min_body:
            return {"passed": False, "sub_type": None, "reason": "t_body_low", "features": None}

    f = extract_single_entry_features(series, e, d, min_history_bars=min_history_bars)
    if f is None:
        return {"passed": False, "sub_type": None, "reason": "insufficient_history_or_zero_range", "features": None}

    reasons: list[str] = []
    sub_type: str | None = None
    if f["t_body"] <= 0.0:
        reasons.append("not_with_trend")
    elif max_body_atr is not None and f["t_body"] >= max_body_atr:
        reasons.append(f"t_body>={max_body_atr}")
    elif f["t_body"] >= min_body_atr:
        sub_type = "strong_body"
    elif allow_hammer_probe and f["t_body"] >= min_probe_body_atr and f["t_R1"] >= min_probe_r1:
        if min_probe_rng_ratio > 0.0 and f["rng_ratio"] < min_probe_rng_ratio:
            reasons.append(f"probe_rng_ratio<{min_probe_rng_ratio}")
        elif require_probe_slope3_pos and f["slope3_1"] <= 0.0:
            reasons.append("probe_slope3_1<=0")
        else:
            sub_type = "hammer_probe"
    else:
        reasons.append(f"t_body<{min_body_atr}")

    if max_t_R4 is not None and f["t_R4"] > max_t_R4:
        reasons.append(f"t_R4>{max_t_R4}")

    if require_non_bald and f["t_R4"] <= 0.0:
        reasons.append("t_R4==0_bald")

    if t_R1_range is not None:
        r1_lo, r1_hi = t_R1_range
        if not (r1_lo <= f["t_R1"] <= r1_hi):
            reasons.append(f"t_R1_not_in_{r1_lo}_{r1_hi}")

    if min_slope20 is not None and f["slope20"] < min_slope20:
        reasons.append(f"slope20<{min_slope20}")

    if min_gap1020 is not None and f["gap1020"] < min_gap1020:
        reasons.append(f"gap1020<{min_gap1020}")

    if nbar_extreme_n is not None:
        key = f"{nbar_extreme_mode}_ext_{nbar_extreme_n}"
        if f.get(key, 0.0) < 1.0:
            reasons.append(f"not_{key}")

    if require_close_above_ma5 and f["c_m5"] <= 0.0:
        reasons.append("c_below_ma5")

    if require_close_above_ma5_10 and (f["c_m5"] <= 0.0 or f["c_m10"] <= 0.0):
        reasons.append("c_below_ma5_or_ma10")

    if min_slope5_1 is not None and f["slope5_1"] < min_slope5_1:
        reasons.append(f"slope5_1<{min_slope5_1}")

    if require_fast_ma_slope1_pos and fast_ma_period in (5, 10, 20):
        slf_val = f.get(f"slope{fast_ma_period}_1", 1.0)
        if slf_val <= 0.0:
            reasons.append(f"fast_ma{fast_ma_period}_slope1<=0")

    if reject_chasing_after_strong_prev:
        up = int(f["up_run"])
        if up == 2 and f["prev_body"] >= max_prev_strong_body_atr and f["prev_R4"] <= max_prev_strong_r4:
            reasons.append("chasing_after_strong_prev_bar")
        elif up >= 3 and f["o_m10"] >= max_up3_open_dist_ma10_atr:
            reasons.append("chasing_up3_far_from_ma10")

    if reject_climax_stretch and f["t_body"] >= max_climax_body_atr and f["c_m10"] >= max_climax_c_m10_atr:
        reasons.append("climax_stretch_bar")

    if require_fan and f["fan"] < 1.0:
        reasons.append("no_fan_5_10_20")

    if min_close_above_ma is not None and f["close_above_ma"] < min_close_above_ma:
        reasons.append(f"close_above_ma<{min_close_above_ma}")

    passed = len(reasons) == 0
    return {
        "passed": passed,
        "sub_type": sub_type if passed else None,
        "reason": "ok" if passed else ",".join(reasons),
        "features": f,
    }


# ============================================================================
# Recognizer 2: Multi-Bar Entry K Group (H-23)
# ============================================================================

def extract_multi_entry_features(
    series: dict[str, Any],
    e: int,
    d: int,
    start_idx: int | None = None,
    box_len: int = 4,
    min_history_bars: int = 22,
    compute_fractal: bool = True,
) -> dict[str, float] | None:
    """Extract strictly causal (`<= e`) features for Multi-Bar Entry K Group `[a..e]`."""
    O, H, L, C, atr, M = mirror_series(series, d)
    a = (e - box_len + 1) if start_idx is None else int(start_idx)
    n = e - a + 1
    if a < 0 or n < 2 or e < min_history_bars or e >= len(C):
        return None
    A = float(atr[e - 1])
    r = float(H[e] - L[e])
    bh = float(np.max(H[a : e + 1]))
    bl = float(np.min(L[a : e + 1]))
    br = bh - bl
    if not (np.isfinite(A) and A > 0.0 and r > 0.0 and br > 0.0):
        return None
    if not np.isfinite(M[20][e - 3]):
        return None

    t_body = float((C[e] - O[e]) / A)
    t_R1 = float((min(O[e], C[e]) - L[e]) / r)
    t_R4 = float((H[e] - max(O[e], C[e])) / r)

    b_body = float((C[e] - O[a]) / A)
    b_R1 = float((min(O[a], C[e]) - bl) / br)
    b_R4 = float((bh - max(O[a], C[e])) / br)
    t_share = float(r / br)
    counter_share = float(np.mean(C[a:e] < O[a:e]))
    pause_share = float(np.mean(C[a:e] <= O[a:e]))
    box_close_ext = float(C[e] >= np.max(C[a + 1 : e + 1]))

    prev_body = float((C[e - 1] - O[e - 1]) / A)
    prev_r = max(float(H[e - 1] - L[e - 1]), 1e-9)
    prev_R4 = float((H[e - 1] - max(O[e - 1], C[e - 1])) / prev_r)

    c_m5 = float((C[e] - M[5][e]) / A)
    c_m10 = float((C[e] - M[10][e]) / A)
    o_m10 = float((O[e] - M[10][e]) / A)

    up_run = 0
    k = e
    while k >= 0 and C[k] > O[k]:
        up_run += 1
        k -= 1

    chan_now = 0.0
    inside_fractal_any = 0.0
    inside_fractal_last = 0.0
    inside_fractal_earlier = 0.0
    chan_box = 0.0
    if compute_fractal:
        m = chan_merge(H, L, max(0, e - CHAN_BACK), e)
        chan_now = float(len(m) >= 3 and m[-2][1] < m[-3][1] and m[-2][1] < m[-1][1])
        for j in range(1, len(m) - 1):
            if m[j - 1][2] >= a and m[j][1] < m[j - 1][1] and m[j][1] < m[j + 1][1]:
                inside_fractal_any = 1.0
                if j == len(m) - 2:
                    inside_fractal_last = 1.0
                else:
                    inside_fractal_earlier = 1.0
        for j in range(len(m) - 2, 0, -1):
            if m[j + 1][3] < a:
                break
            if m[j][1] < m[j - 1][1] and m[j][1] < m[j + 1][1]:
                chan_box = 1.0
                break

    dyn = compute_ma_dynamics(M, e, A)
    close_above_ma = float(sum(C[e] > M[p][e] for p in (5, 10, 20)))

    return {
        "n": float(n),
        "t_body": t_body,
        "t_R1": t_R1,
        "t_R4": t_R4,
        "b_body": b_body,
        "b_R1": b_R1,
        "b_R4": b_R4,
        "t_share": t_share,
        "counter_share": counter_share,
        "pause_share": pause_share,
        "box_close_ext": box_close_ext,
        "prev_body": prev_body,
        "prev_R4": prev_R4,
        "c_m5": c_m5,
        "c_m10": c_m10,
        "o_m10": o_m10,
        "up_run": float(up_run),
        "chan_now": chan_now,
        "chan_box": chan_box,
        "inside_fractal_any": inside_fractal_any,
        "inside_fractal_last": inside_fractal_last,
        "inside_fractal_earlier": inside_fractal_earlier,
        "close_above_ma": close_above_ma,
        **dyn,
    }


def recognize_multi_entry_k(
    series: dict[str, Any],
    e: int,
    d: int,
    *,
    start_idx: int | None = None,
    box_len: int = 4,
    min_body_atr: float = 0.6,
    max_up_run: int | None = 2,
    min_slope20: float | None = 0.097,
    # Box-dependent & overlap-exclusion parameters (Run 98 Issue 2 + Round 1 & Round 2 calibration):
    min_counter_share: float | None = None,
    require_box_pause_and_breakout: bool = False,
    require_close_above_ma5_10: bool = False,
    min_slope5_1: float | None = None,
    fast_ma_period: int | None = None,
    require_fast_ma_slope1_pos: bool = False,
    reject_chasing_after_strong_prev: bool = False,
    max_prev_strong_body_atr: float = 0.80,
    max_prev_strong_r4: float = 0.086,
    max_up3_open_dist_ma10_atr: float = 1.35,
    reject_climax_stretch: bool = False,
    max_climax_body_atr: float = 1.85,
    max_climax_c_m10_atr: float = 2.20,
    exclude_single_entry: bool = False,
    single_entry_kwargs: dict[str, Any] | None = None,
    # Toggleable parameters (all default off in v1 baseline):
    fractal_mode: str | None = None,
    require_fan: bool = False,
    min_close_above_ma: int | None = None,
    min_t_share: float | None = None,
    min_b_R1: float | None = None,
    min_slope10: float | None = None,
    max_t_R4: float | None = None,
    min_history_bars: int = 22,
    return_features_on_fail: bool = True,
) -> dict[str, Any]:
    """Recognizer 2 — Multi-Bar Entry K Group (`H-23`)."""
    if not return_features_on_fail:
        c_arr, o_arr, atr_arr = series["c"], series["o"], series["atr"]
        if e < min_history_bars or e >= len(c_arr):
            return {
                "passed": False,
                "is_also_single": False,
                "exclusive_multi": False,
                "reason": "insufficient_history",
                "features": None,
            }
        body_raw = d * (c_arr[e] - o_arr[e])
        if body_raw <= 0.0:
            return {
                "passed": False,
                "is_also_single": False,
                "exclusive_multi": False,
                "reason": "not_with_trend",
                "features": None,
            }
        A_raw = atr_arr[e - 1]
        if not (A_raw > 0.0) or (body_raw / A_raw) < min_body_atr:
            return {
                "passed": False,
                "is_also_single": False,
                "exclusive_multi": False,
                "reason": "t_body_low",
                "features": None,
            }

    f = extract_multi_entry_features(
        series,
        e,
        d,
        start_idx=start_idx,
        box_len=box_len,
        min_history_bars=min_history_bars,
        compute_fractal=(return_features_on_fail or fractal_mode is not None),
    )
    if f is None:
        return {
            "passed": False,
            "is_also_single": False,
            "exclusive_multi": False,
            "reason": "insufficient_history_or_invalid_box",
            "features": None,
        }

    # Check whether Single-Bar Entry K (H-22) also triggers on this bar `e`
    s_kw = single_entry_kwargs or {}
    is_also_single = bool(
        recognize_single_entry_k(
            series,
            e,
            d,
            min_history_bars=min_history_bars,
            return_features_on_fail=False,
            **s_kw,
        )["passed"]
    )

    reasons: list[str] = []
    if f["t_body"] <= 0.0:
        reasons.append("not_with_trend")
    elif f["t_body"] < min_body_atr:
        reasons.append(f"t_body<{min_body_atr}")

    if max_up_run is not None and f["up_run"] > max_up_run:
        reasons.append(f"up_run>{max_up_run}")

    if min_slope20 is not None and f["slope20"] < min_slope20:
        reasons.append(f"slope20<{min_slope20}")

    if min_counter_share is not None and f["counter_share"] < min_counter_share:
        reasons.append(f"counter_share<{min_counter_share}")

    if require_box_pause_and_breakout:
        if f["pause_share"] <= 0.0:
            reasons.append("no_pause_bar_in_box")
        if f["box_close_ext"] < 1.0:
            reasons.append("not_box_close_ext")

    if require_close_above_ma5_10:
        if f["c_m5"] <= 0.0 or f["c_m10"] <= 0.0:
            reasons.append("c_below_ma5_or_ma10")

    if min_slope5_1 is not None and f["slope5_1"] < min_slope5_1:
        reasons.append(f"slope5_1<{min_slope5_1}")

    if require_fast_ma_slope1_pos and fast_ma_period in (5, 10, 20):
        slf_val = f.get(f"slope{fast_ma_period}_1", 1.0)
        if slf_val <= 0.0:
            reasons.append(f"fast_ma{fast_ma_period}_slope1<=0")

    if reject_chasing_after_strong_prev:
        up = int(f["up_run"])
        if up == 2 and f["prev_body"] >= max_prev_strong_body_atr and f["prev_R4"] <= max_prev_strong_r4:
            reasons.append("chasing_after_strong_prev_bar")
        elif up >= 3 and f["o_m10"] >= max_up3_open_dist_ma10_atr:
            reasons.append("chasing_up3_far_from_ma10")

    if reject_climax_stretch and f["t_body"] >= max_climax_body_atr and f["c_m10"] >= max_climax_c_m10_atr:
        reasons.append("climax_stretch_bar")

    if fractal_mode is not None:
        if fractal_mode == "inside_any" and f["inside_fractal_any"] < 1.0:
            reasons.append("no_inside_fractal_any")
        elif fractal_mode == "inside_last" and f["inside_fractal_last"] < 1.0:
            reasons.append("no_inside_fractal_last")
        elif fractal_mode == "inside_earlier" and f["inside_fractal_earlier"] < 1.0:
            reasons.append("no_inside_fractal_earlier")
        elif fractal_mode == "chan_box" and f["chan_box"] < 1.0:
            reasons.append("no_chan_box")
        elif fractal_mode == "chan_now" and f["chan_now"] < 1.0:
            reasons.append("no_chan_now")

    if require_fan and f["fan"] < 1.0:
        reasons.append("no_fan_5_10_20")

    if min_close_above_ma is not None and f["close_above_ma"] < min_close_above_ma:
        reasons.append(f"close_above_ma<{min_close_above_ma}")

    if min_t_share is not None and f["t_share"] < min_t_share:
        reasons.append(f"t_share<{min_t_share}")

    if min_b_R1 is not None and f["b_R1"] < min_b_R1:
        reasons.append(f"b_R1<{min_b_R1}")

    if min_slope10 is not None and f["slope10"] < min_slope10:
        reasons.append(f"slope10<{min_slope10}")

    if max_t_R4 is not None and f["t_R4"] > max_t_R4:
        reasons.append(f"t_R4>{max_t_R4}")

    if exclude_single_entry and is_also_single:
        reasons.append("already_single_entry")

    passed = len(reasons) == 0
    return {
        "passed": passed,
        "is_also_single": is_also_single,
        "exclusive_multi": bool(passed and not is_also_single),
        "reason": "ok" if passed else ",".join(reasons),
        "features": f,
    }


# ============================================================================
# Recognizer 3: Exit K / Danger K (H-24)
# ============================================================================

def extract_exit_danger_features(
    series: dict[str, Any],
    e: int,
    d: int,
    min_history_bars: int = 25,
) -> dict[str, float] | None:
    """Extract strictly causal (`<= e`) features for Exit / Danger K at bar `e`
    when holding a position in direction `d` (`+1` long, `-1` short).
    In mirrored coordinates, the position is long (`+1`) and the danger K at `e`
    is a counter bar (`C[e] < O[e]`).
    """
    O, H, L, C, atr, M = mirror_series(series, d)
    if e < min_history_bars or e >= len(C):
        return None
    A = float(atr[e - 1])
    r = float(H[e] - L[e])
    if not (np.isfinite(A) and A > 0.0 and r > 0.0):
        return None
    if C[e] >= O[e]:
        return None
    if not np.isfinite(M[20][e - 3]):
        return None

    run = 0
    k = e - 1
    while k >= 0 and C[k] > O[k]:
        run += 1
        k -= 1
    i0 = e - run
    hmax = float(np.max(H[i0 : e + 1]))
    leg_gain = float((hmax - O[i0]) / A)

    x_body = float((O[e] - C[e]) / A)
    x_R1 = float((H[e] - O[e]) / r)
    x_R4 = float((C[e] - L[e]) / r)

    ext5 = float((C[e - 1] - M[5][e - 1]) / A)
    ext10 = float((C[e - 1] - M[10][e - 1]) / A)
    below5 = float(C[e] < M[5][e])
    at_high20 = float(hmax >= np.max(H[max(0, e - 20) : e + 1]))

    dyn = compute_ma_dynamics(M, e, A)
    return {
        "x_body": x_body,
        "x_R1": x_R1,
        "x_R4": x_R4,
        "run": float(run),
        "leg_gain": leg_gain,
        "ext5": ext5,
        "ext10": ext10,
        "below5": below5,
        "at_high20": at_high20,
        **dyn,
    }


def recognize_exit_danger_k(
    series: dict[str, Any],
    e: int,
    d: int,
    *,
    min_run: int = 1,
    min_leg_gain: float | None = 2.067,
    # Toggleable parameters (all default off in v1 baseline):
    min_ext5: float | None = None,
    min_acc5: float | None = None,
    require_at_high20: bool = False,
    min_slope20: float | None = None,
    min_counter_body_atr: float = 0.0,
    min_history_bars: int = 25,
) -> dict[str, Any]:
    """Recognizer 3 — Exit K / Danger K (`H-24`).

    v1 Baseline (frozen after 7/8 = 87.5% Round 1 confirmation):
      - First counter bar (`C[e] < O[e]`) after consecutive with-position bars (`run >= 1`)
      - Leg gain from start of the consecutive with-position run to highest high:
        `leg_gain >= 2.067` (2.07 ATR)
      - Does NOT require closing below MA5 (`below5` is not a condition).
    """
    f = extract_exit_danger_features(series, e, d, min_history_bars=min_history_bars)
    if f is None:
        return {"passed": False, "reason": "not_counter_bar_or_insufficient_history", "features": None}

    reasons: list[str] = []
    if f["run"] < min_run:
        reasons.append(f"run<{min_run}")

    if min_leg_gain is not None and f["leg_gain"] < min_leg_gain:
        reasons.append(f"leg_gain<{min_leg_gain}")

    if min_ext5 is not None and f["ext5"] < min_ext5:
        reasons.append(f"ext5<{min_ext5}")

    if min_acc5 is not None and f["acc5"] < min_acc5:
        reasons.append(f"acc5<{min_acc5}")

    if require_at_high20 and f["at_high20"] < 1.0:
        reasons.append("not_at_high20")

    if min_slope20 is not None and f["slope20"] < min_slope20:
        reasons.append(f"slope20<{min_slope20}")

    if min_counter_body_atr > 0.0 and f["x_body"] < min_counter_body_atr:
        reasons.append(f"x_body<{min_counter_body_atr}")

    return {
        "passed": len(reasons) == 0,
        "reason": "ok" if not reasons else ",".join(reasons),
        "features": f,
    }


# ============================================================================
# Round 2 Calibrated Default Presets (after ZPJ Round 1 review `kbar_strend_round1`)
# ============================================================================

ROUND2_SINGLE_KWARGS: dict[str, Any] = {
    "allow_hammer_probe": True,
    "min_probe_body_atr": 0.38,
    "min_probe_r1": 0.25,
    "min_probe_rng_ratio": 0.85,
    "require_probe_slope3_pos": True,
    "nbar_extreme_n": 3,
    "nbar_extreme_mode": "close",
    "require_close_above_ma5": True,
    "reject_chasing_after_strong_prev": True,
}

ROUND2_MULTI_KWARGS: dict[str, Any] = {
    "require_box_pause_and_breakout": True,
    "require_close_above_ma5_10": True,
    "reject_chasing_after_strong_prev": True,
    "single_entry_kwargs": ROUND2_SINGLE_KWARGS,
}

# ============================================================================
# Final Frozen Presets (v2.2, after ZPJ Round 2 review `kbar_strend_round2`)
# ============================================================================

FINAL_FROZEN_SINGLE_KWARGS: dict[str, Any] = {
    **ROUND2_SINGLE_KWARGS,
    "require_close_above_ma5_10": True,
    "min_slope5_1": -0.15,
    "require_fast_ma_slope1_pos": True,
    "reject_climax_stretch": True,
}

FINAL_FROZEN_MULTI_KWARGS: dict[str, Any] = {
    **ROUND2_MULTI_KWARGS,
    "min_slope5_1": -0.15,
    "require_fast_ma_slope1_pos": True,
    "reject_climax_stretch": True,
    "single_entry_kwargs": FINAL_FROZEN_SINGLE_KWARGS,
}
