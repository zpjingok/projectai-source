"""
F4_DuckHead_Kinematics: Pure-SMA Zero-Magic-Number Dual-Branch Geometric Detector
=================================================================================
Branches (Cleanly Decoupled, Complementary, Non-Overlapping):
    1. STANDARD_DUCKHEAD (标准老鸭头 — Deep/Standard Pullback):
       - Gap retrace >= 1/3, time ratio s2/s1 in [1/3, 1].
       - Fast line F genuinely yields toward M; M stays steady/accelerating;
         S bends into a convex arc; Stage 3 anti-stall resonance trigger.
    2. SHALLOW_AERIAL_REFUEL (高架浅回调 / 空中加油 — e.g. S-0624, S-0638):
       - Gap retrace in (0, 1/3), short pullback s2 in [1, N_F // 2 + 1],
         F never reverses (vF > 0 throughout S2) — pullback shifts one scale down
         to (U, F) where ultra-fast U dips below F and reclaims above F at t.
       - Requires already-established Mid-Slow backbone (2 * g_ms[t] >= g_fm[t_pk])
         and STRICT Triple-Line Positive Acceleration Resonance at trigger bar t:
         aF[t] > 0 AND aM[t] > 0 AND aS[t] > 0.

Cross-Scale Triad Support (all integers):
    - Standard:   (10, 20, 35)  with N_U = 5
    - Micro:      (5, 10, 20)   with N_U = 3
    - Mid-Macro:  (35, 50, 60)  with N_U = 20
    - Macro:      (60, 120, 168) with N_U = 30

Hard Constraints Honored:
    1. Pure OHLC + Pure Simple Moving Average (SMA) ONLY. No EMA, no volume/OI.
    2. Zero empirical magic float constants: only signs (>0), period integers,
       and exact integer ratios (1/3, 1/2, 3/4, 1, 2).
    3. Strictly causal: evaluation at index t uses ONLY data[:t+1].
    4. Exact long/short mirror symmetry via directional sign d in {+1, -1}.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional
import numpy as np
import pandas as pd


RegimeType = Literal["STANDARD_DUCKHEAD", "SHALLOW_AERIAL_REFUEL"]


@dataclass(frozen=True)
class DuckHeadTriad:
    """Scale-invariant SMA triad specification (all integers)."""
    n_f: int = 10
    n_m: int = 20
    n_s: int = 35
    n_u: Optional[int] = None  # defaults to max(3, n_f // 2)

    @property
    def ultra_fast(self) -> int:
        return self.n_u if self.n_u is not None else max(3, self.n_f // 2)

    @property
    def s1_min_bars(self) -> int:
        # Minimum bars for Stage 1-1 + 1-2 expansion: half of fast period
        return max(3, self.n_f // 2)

    @property
    def s1_max_bars(self) -> int:
        # Maximum bars for Stage 1 expansion: mid period
        return self.n_m

    @property
    def s2_std_min_bars(self) -> int:
        # Standard branch: minimum pullback bars = 1/3 of fast period (>= 2)
        return max(2, self.n_f // 3)

    @property
    def s2_std_max_bars(self) -> int:
        # Standard branch: maximum pullback bars = fast period
        return self.n_f

    @property
    def s2_shallow_min_bars(self) -> int:
        # Shallow branch: can be as brief as 1 bar (e.g. S-0638) or 2 bars (S-0624)
        return 1

    @property
    def s2_shallow_max_bars(self) -> int:
        # Shallow branch: capped at (N_F // 2 + 1) bars (e.g. 6 bars for N_F=10)
        return self.n_f // 2 + 1


@dataclass
class DuckHeadSignal:
    bar_index: int
    direction: str  # "long" or "short"
    regime: RegimeType
    t_start: int    # Stage 1-1 onset
    t_mid: int      # Stage 1-1 -> 1-2 inflection (peak expansion speed)
    t_pk: int       # Stage 1-2 -> 2 peak fast-mid gap
    t_tr: int       # Stage 2 trough (deepest fast-mid gap contraction before trigger)
    s1_len: int
    s2_len: int
    gap_retrace_ratio: float
    trigger_tags: List[str] = field(default_factory=list)
    diagnostics: Dict[str, float] = field(default_factory=dict)


def compute_sma_kinematics(close: np.ndarray, triad: DuckHeadTriad) -> Dict[str, np.ndarray]:
    """Strictly causal Pure SMA values, 1st differences (velocity), 2nd differences (acceleration)."""
    s = pd.Series(close, dtype=float)
    u = s.rolling(triad.ultra_fast, min_periods=triad.ultra_fast).mean().to_numpy()
    f = s.rolling(triad.n_f, min_periods=triad.n_f).mean().to_numpy()
    m = s.rolling(triad.n_m, min_periods=triad.n_m).mean().to_numpy()
    sl = s.rolling(triad.n_s, min_periods=triad.n_s).mean().to_numpy()

    def diff1(arr: np.ndarray) -> np.ndarray:
        out = np.full_like(arr, np.nan)
        out[1:] = arr[1:] - arr[:-1]
        return out

    vf, vm, vs, vu = diff1(f), diff1(m), diff1(sl), diff1(u)
    af, am, as_ = diff1(vf), diff1(vm), diff1(vs)
    return {
        "U": u, "F": f, "M": m, "S": sl,
        "vU": vu, "vF": vf, "vM": vm, "vS": vs,
        "aF": af, "aM": am, "aS": as_,
    }


def _is_pin_bar(o: float, h: float, l: float, c: float, d: float) -> bool:
    """Zero-magic directional pin bar: rejecting tail >= 1/2 of bar range, body <= 1/3 of range."""
    rng = h - l
    if rng <= 0:
        return False
    body = abs(c - o)
    wick = (min(o, c) - l) if d > 0 else (h - max(o, c))
    return (wick * 2 >= rng) and (body * 3 <= rng)


def _locate_stage1_onset(
    t_pk: int,
    g_fm: np.ndarray,
    dg_fm: np.ndarray,
    triad: DuckHeadTriad,
) -> int:
    """Walk backward from t_pk to find Stage 1 onset t_start where g_fm began expanding."""
    start_lo = max(triad.n_s, t_pk - triad.s1_max_bars)
    t_start = t_pk
    for k in range(t_pk, start_lo, -1):
        if dg_fm[k] > 0:
            t_start = k - 1
        else:
            # Allow at most 1 single-bar pause inside S1 if prior bar was expanding
            if k - 1 > start_lo and dg_fm[k - 1] > 0 and g_fm[k - 1] < g_fm[k]:
                t_start = k - 1
            else:
                break
    return t_start


# ==============================================================================
# BRANCH 1: STANDARD DUCK-HEAD DETECTOR (标准老鸭头：回撤 >= 1/3)
# ==============================================================================
def detect_duckhead_standard(
    t: int,
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    kin: Dict[str, np.ndarray],
    triad: DuckHeadTriad,
    direction: str,
) -> Optional[DuckHeadSignal]:
    """Strictly causal Standard Duck-Head detector (gap_retrace >= 1/3, s2/s1 in [1/3, 1])."""
    d = 1.0 if direction == "long" else -1.0
    min_hist = triad.n_s + triad.s1_max_bars + triad.s2_std_max_bars
    if t < min_hist:
        return None

    U, F, M, S = kin["U"], kin["F"], kin["M"], kin["S"]
    vU, vF, vM, vS = d * kin["vU"], d * kin["vF"], d * kin["vM"], d * kin["vS"]
    aF, aM, aS = d * kin["aF"], d * kin["aM"], d * kin["aS"]

    if np.isnan(S[t]) or np.isnan(aS[t]) or np.isnan(U[t]):
        return None

    g_fm = d * (F - M)
    g_ms = d * (M - S)
    dg_fm = np.empty_like(g_fm)
    dg_fm[0] = np.nan
    dg_fm[1:] = g_fm[1:] - g_fm[:-1]

    # Stage 3 pre-filter: M above S, both moving in trend direction, no dual stall
    if not (g_ms[t] > 0 and vM[t] > 0 and vS[t] > 0):
        return None
    if (aM[t] < 0) and (aS[t] < 0):
        return None

    t1_fast_resume = (vF[t] > 0) and (aF[t] > 0)
    t2_vanguard_cross = (d * (U[t] - F[t]) > 0) and (d * (U[t - 1] - F[t - 1]) <= 0) and (vU[t] > 0)
    t3_pin_bar = _is_pin_bar(open_[t], high[t], low[t], close[t], d) and (vF[t] > vF[t - 1])

    trigger_tags = []
    if t1_fast_resume:
        trigger_tags.append("T1_FastResume")
    if t2_vanguard_cross:
        trigger_tags.append("T2_VanguardCross")
    if t3_pin_bar:
        trigger_tags.append("T3_PinBar")
    if not trigger_tags:
        return None

    # Locate t_pk and Stage 1 onset
    pk_lo = max(triad.n_s, t - triad.s2_std_max_bars)
    pk_hi = t - triad.s2_std_min_bars
    if pk_hi < pk_lo:
        return None

    t_pk = pk_lo + int(np.argmax(g_fm[pk_lo : pk_hi + 1]))
    s2_len = t - t_pk
    if not (triad.s2_std_min_bars <= s2_len <= triad.s2_std_max_bars):
        return None
    if g_fm[t_pk] <= 0 or g_fm[t_pk] <= g_fm[t]:
        return None

    t_tr = t_pk + 1 + int(np.argmin(g_fm[t_pk + 1 : t + 1]))
    t_start = _locate_stage1_onset(t_pk, g_fm, dg_fm, triad)
    s1_len = t_pk - t_start
    if not (triad.s1_min_bars <= s1_len <= triad.s1_max_bars):
        return None

    # Invariant 1: Time-ratio symmetry 1/3 <= s2/s1 <= 1
    if not (s2_len * 3 >= s1_len and s2_len <= s1_len):
        return None

    # Invariant 2: Stage 1-1 -> 1-2 two-beat deceleration
    dg_s1 = dg_fm[t_start + 1 : t_pk + 1]
    t_mid = t_start + 1 + int(np.argmax(dg_s1))
    if not (t_mid < t_pk and dg_fm[t_pk] < dg_fm[t_mid]):
        return None

    # Invariant 3: Genuine fast-line sensitivity & pullback (gap_retrace >= 1/3)
    gap_retrace = (g_fm[t_pk] - g_fm[t_tr]) / g_fm[t_pk]
    if gap_retrace * 3 < 1.0:
        return None
    vf_s1_peak = float(np.max(vF[t_start + 1 : t_pk + 1]))
    vf_s2_min = float(np.min(vF[t_pk + 1 : t + 1]))
    if not (vf_s1_peak > 0 and vf_s2_min * 2 < vf_s1_peak):
        return None
    if not (np.min(d * (U[t_pk + 1 : t + 1] - F[t_pk + 1 : t + 1])) < d * (U[t_pk] - F[t_pk])):
        return None

    # Invariant 4: Mid-line rigid track — no front-loaded stall / round-bottom
    vm_s1 = vM[t_start + 1 : t_pk + 1]
    vm_s2 = vM[t_pk + 1 : t + 1]
    if not np.all(vm_s2 > 0):
        return None
    mean_vm_s1, mean_vm_s2 = float(np.mean(vm_s1)), float(np.mean(vm_s2))
    if mean_vm_s1 <= 0 or (mean_vm_s2 * 4 < mean_vm_s1 * 3) or (vM[t] * 2 < mean_vm_s2):
        return None

    # Invariant 5: Slow-line convex arc ("慢线必须有弧度")
    if not (g_ms[t] > g_ms[t_pk]):
        return None
    mean_vs_s1 = float(np.mean(vS[t_start + 1 : t_pk + 1]))
    mean_vs_s2 = float(np.mean(vS[t_pk + 1 : t + 1]))
    if not (mean_vs_s2 > mean_vs_s1 and vS[t] > mean_vs_s1):
        return None

    return DuckHeadSignal(
        bar_index=t,
        direction=direction,
        regime="STANDARD_DUCKHEAD",
        t_start=t_start,
        t_mid=t_mid,
        t_pk=t_pk,
        t_tr=t_tr,
        s1_len=s1_len,
        s2_len=s2_len,
        gap_retrace_ratio=float(gap_retrace),
        trigger_tags=trigger_tags,
        diagnostics={
            "s2_s1_ratio": round(s2_len / s1_len, 4),
            "mean_vm_s2_over_s1": round(mean_vm_s2 / mean_vm_s1, 4),
            "g_ms_over_pk_g": round(float(g_ms[t] / g_fm[t_pk]), 4),
            "mean_vs_s1": round(mean_vs_s1, 6),
            "mean_vs_s2": round(mean_vs_s2, 6),
        },
    )


# ==============================================================================
# BRANCH 2: SHALLOW AERIAL-REFUEL DETECTOR (高架浅回调分支: S-0624 / S-0638)
# ==============================================================================
def detect_duckhead_shallow(
    t: int,
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    kin: Dict[str, np.ndarray],
    triad: DuckHeadTriad,
    direction: str,
) -> Optional[DuckHeadSignal]:
    """
    Strictly causal Shallow Aerial-Refuel detector (complementary to Standard Duck-Head).
    Captures S-0624 / S-0638 / R3-OI_15m while rejecting shallow noise (R3 sn_60m / sp_2d / sp_60m / lc_5m / OI_5m).

    Five Zero-Magic Geometric Invariants for Shallow Branch:
      S-1. Disjoint Shallow Band: 0 < gap_retrace < 1/3, s2 in [1, N_F//2 + 1], s1 >= N_F // 2.
      S-2. Scale-Down Washout on (U, F): Ultra-fast U dips below/touches F during S2
           (min g_uf <= 0) and RECLAIMS strictly above F at trigger bar t (g_uf[t] > 0, vU[t] > 0).
      S-3. Fast Aerial Yield: F decelerates cleanly (2 * min(vF_s2) < max(vF_s1)) while
           remaining trend-aligned (vF > 0 throughout S2 — never reverses).
      S-4. Already-Roaring Mid-Slow Backbone: 2 * g_ms[t] >= g_fm[t_pk], g_ms[t] > g_ms[t_pk],
           and M accelerates/holds (mean(vM_s2) >= mean(vM_s1), all vM_s2 > 0).
      S-5. Strict Triple-Line Positive Acceleration Resonance + Slow Convex Arc:
           At trigger bar t: vF[t], vM[t], vS[t] > 0 AND aF[t] > 0 AND aM[t] > 0 AND aS[t] > 0,
           with vS[t] > mean(vS_s1) (slow line actively bending into steeper arc).
    """
    d = 1.0 if direction == "long" else -1.0
    min_hist = triad.n_s + triad.s1_max_bars + triad.s2_shallow_max_bars
    if t < min_hist:
        return None

    U, F, M, S = kin["U"], kin["F"], kin["M"], kin["S"]
    vU, vF, vM, vS = d * kin["vU"], d * kin["vF"], d * kin["vM"], d * kin["vS"]
    aF, aM, aS = d * kin["aF"], d * kin["aM"], d * kin["aS"]

    if np.isnan(S[t]) or np.isnan(aS[t]) or np.isnan(U[t]):
        return None

    g_uf = d * (U - F)
    g_fm = d * (F - M)
    g_ms = d * (M - S)
    dg_fm = np.empty_like(g_fm)
    dg_fm[0] = np.nan
    dg_fm[1:] = g_fm[1:] - g_fm[:-1]

    # S-5 Pre-filter: STRICT Triple-Line Positive Velocity & Acceleration Resonance at bar t
    if not (vF[t] > 0 and vM[t] > 0 and vS[t] > 0):
        return None
    if not (aF[t] > 0 and aM[t] > 0 and aS[t] > 0):
        return None
    # S-2 Pre-filter: Ultra-fast U must have RECLAIMED above F at trigger bar t
    if not (g_uf[t] > 0 and vU[t] > 0):
        return None
    if not (g_fm[t] > 0 and g_ms[t] > 0):
        return None

    # Locate t_pk within shallow S2 window [t - s2_shallow_max_bars, t - s2_shallow_min_bars]
    pk_lo = max(triad.n_s, t - triad.s2_shallow_max_bars)
    pk_hi = t - triad.s2_shallow_min_bars
    if pk_hi < pk_lo:
        return None

    t_pk = pk_lo + int(np.argmax(g_fm[pk_lo : pk_hi + 1]))
    s2_len = t - t_pk
    if not (triad.s2_shallow_min_bars <= s2_len <= triad.s2_shallow_max_bars):
        return None
    if g_fm[t_pk] <= 0:
        return None

    # Must have experienced at least 1 bar of gap contraction after t_pk
    # (note: in 1-bar micro-shallow like S-0638, t_tr can be t-1 with g_fm[t_tr] < g_fm[t_pk])
    t_tr = t_pk + 1 + int(np.argmin(g_fm[t_pk + 1 : t + 1]))
    if not (g_fm[t_tr] < g_fm[t_pk]):
        return None

    # S-1: Disjoint shallow retrace band 0 < gap_retrace < 1/3
    gap_retrace = (g_fm[t_pk] - g_fm[t_tr]) / g_fm[t_pk]
    if not (0.0 < gap_retrace and gap_retrace * 3 < 1.0):
        return None

    # Locate Stage 1 onset and require strong full-length S1 impulse (s1 >= N_F // 2)
    t_start = _locate_stage1_onset(t_pk, g_fm, dg_fm, triad)
    s1_len = t_pk - t_start
    if not (triad.s1_min_bars <= s1_len <= triad.s1_max_bars):
        return None

    # Stage 1-1 -> 1-2 two-beat check
    dg_s1 = dg_fm[t_start + 1 : t_pk + 1]
    t_mid = t_start + 1 + int(np.argmax(dg_s1))
    if not (t_mid < t_pk and dg_fm[t_pk] < dg_fm[t_mid]):
        return None

    # S-2: Ultra-fast U must have actually dipped to/below F (or contracted below U-F at t_pk)
    # during (t_pk, t-1] — proving a genuine price-level pullback happened on the micro scale
    u_dipped = bool(np.min(g_uf[t_pk : t]) <= 0)
    if not u_dipped:
        return None

    # S-3: Fast aerial yield — F slowed significantly during S2 yet never reversed negative
    vf_s1_peak = float(np.max(vF[t_start + 1 : t_pk + 1]))
    vf_s2_slice = vF[t_pk + 1 : t + 1]
    if not (vf_s1_peak > 0 and np.all(vf_s2_slice > 0)):
        return None
    if not (float(np.min(vf_s2_slice)) * 2 < vf_s1_peak):
        return None

    # S-4: Mid-Slow backbone already wide & roaring (kills R3 sn_60m / sp_2d)
    if not (g_ms[t] * 2 >= g_fm[t_pk] and g_ms[t] > g_ms[t_pk]):
        return None
    vm_s1 = vM[t_start + 1 : t_pk + 1]
    vm_s2 = vM[t_pk + 1 : t + 1]
    if not np.all(vm_s2 > 0):
        return None
    mean_vm_s1, mean_vm_s2 = float(np.mean(vm_s1)), float(np.mean(vm_s2))
    if mean_vm_s1 <= 0 or mean_vm_s2 < mean_vm_s1:
        return None

    # S-5: Slow-line convex arc (kills R3 lc_5m "ma35 慢线没有弧度")
    mean_vs_s1 = float(np.mean(vS[t_start + 1 : t_pk + 1]))
    if not (vS[t] > mean_vs_s1):
        return None

    trigger_tags = ["T_TripleAccelResonance", "T_UltraFastReclaim"]
    if _is_pin_bar(open_[t], high[t], low[t], close[t], d):
        trigger_tags.append("T3_PinBar")

    return DuckHeadSignal(
        bar_index=t,
        direction=direction,
        regime="SHALLOW_AERIAL_REFUEL",
        t_start=t_start,
        t_mid=t_mid,
        t_pk=t_pk,
        t_tr=t_tr,
        s1_len=s1_len,
        s2_len=s2_len,
        gap_retrace_ratio=float(gap_retrace),
        trigger_tags=trigger_tags,
        diagnostics={
            "s2_s1_ratio": round(s2_len / s1_len, 4),
            "mean_vm_s2_over_s1": round(mean_vm_s2 / mean_vm_s1, 4),
            "g_ms_over_pk_g": round(float(g_ms[t] / g_fm[t_pk]), 4),
            "min_g_uf_s2": round(float(np.min(g_uf[t_pk : t])), 6),
            "g_uf_t": round(float(g_uf[t]), 6),
            "aF_t": round(float(aF[t]), 6),
            "aM_t": round(float(aM[t]), 6),
            "aS_t": round(float(aS[t]), 6),
        },
    )


def scan_series(
    df: pd.DataFrame,
    triad: DuckHeadTriad = DuckHeadTriad(10, 20, 35),
    mode: Literal["standard", "shallow", "both"] = "both",
) -> List[DuckHeadSignal]:
    """
    Scan an OHLC DataFrame causally bar-by-bar for long & short signals.
    Because Standard (retrace >= 1/3) and Shallow (0 < retrace < 1/3) are strictly
    disjoint, `mode="both"` will never double-fire on the same bar and direction.
    """
    o = df["open"].to_numpy(dtype=float)
    h = df["high"].to_numpy(dtype=float)
    l = df["low"].to_numpy(dtype=float)
    c = df["close"].to_numpy(dtype=float)
    kin = compute_sma_kinematics(c, triad)

    signals: List[DuckHeadSignal] = []
    for t in range(len(df)):
        for direction in ("long", "short"):
            if mode in ("standard", "both"):
                sig = detect_duckhead_standard(t, o, h, l, c, kin, triad, direction)
                if sig is not None:
                    signals.append(sig)
                    continue
            if mode in ("shallow", "both"):
                sig = detect_duckhead_shallow(t, o, h, l, c, kin, triad, direction)
                if sig is not None:
                    signals.append(sig)
    return signals


if __name__ == "__main__":
    triad = DuckHeadTriad(10, 20, 35)

    # 1. Standard Duck-Head mirror test
    base = np.full(80, 100.0)
    c_std_l = np.concatenate([
        base,
        np.linspace(100.0, 114.0, 6),
        np.linspace(114.5, 118.0, 6),
        np.array([116.5, 115.0, 114.0, 113.5, 113.8, 114.5]),
        np.array([116.5, 118.5, 121.0, 123.0]),
    ])
    c_std_s = 200.0 - c_std_l
    df_std_l = pd.DataFrame({"open": np.r_[c_std_l[0], c_std_l[:-1]], "high": c_std_l + 0.5, "low": c_std_l - 0.5, "close": c_std_l})
    df_std_s = pd.DataFrame({"open": np.r_[c_std_s[0], c_std_s[:-1]], "high": c_std_s + 0.5, "low": c_std_s - 0.5, "close": c_std_s})

    std_l = scan_series(df_std_l, triad, mode="both")
    std_s = scan_series(df_std_s, triad, mode="both")
    print("Standard Long :", [(s.bar_index, s.regime, round(s.gap_retrace_ratio, 3), s.trigger_tags) for s in std_l])
    print("Standard Short:", [(s.bar_index, s.regime, round(s.gap_retrace_ratio, 3), s.trigger_tags) for s in std_s])
    assert len(std_l) > 0 and [s.bar_index for s in std_l] == [s.bar_index for s in std_s]

    # 2. Shallow Aerial-Refuel mirror test (strong S1 -> brief 2-bar micro-dip where MA5 dips <= MA10 -> triple accel)
    c_sh_l = np.concatenate([
        base,
        np.linspace(100.0, 118.0, 6),
        np.linspace(119.0, 125.0, 6),
        np.array([120.0, 118.0, 119.5, 121.0]),
        np.array([127.0, 131.0, 135.0]),
    ])
    c_sh_s = 250.0 - c_sh_l
    df_sh_l = pd.DataFrame({"open": np.r_[c_sh_l[0], c_sh_l[:-1]], "high": c_sh_l + 0.5, "low": c_sh_l - 0.5, "close": c_sh_l})
    df_sh_s = pd.DataFrame({"open": np.r_[c_sh_s[0], c_sh_s[:-1]], "high": c_sh_s + 0.5, "low": c_sh_s - 0.5, "close": c_sh_s})

    sh_l = scan_series(df_sh_l, triad, mode="both")
    sh_s = scan_series(df_sh_s, triad, mode="both")
    print("Shallow Long :", [(s.bar_index, s.regime, round(s.gap_retrace_ratio, 3), s.trigger_tags) for s in sh_l])
    print("Shallow Short:", [(s.bar_index, s.regime, round(s.gap_retrace_ratio, 3), s.trigger_tags) for s in sh_s])
    assert len(sh_l) > 0 and [s.bar_index for s in sh_l] == [s.bar_index for s in sh_s]
    print("Dual-branch causal & mirror-symmetry self-test PASSED.")