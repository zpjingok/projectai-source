"""Multi-scale mesoscopic wave evolution & benign walking corridor sensor (`v1`, `D-59`).

Pure zero-PnL regime recognition across three independent MA triad scales:
  - `5_10_20`  : `(5, 10, 20)`
  - `10_20_35` : `(10, 20, 35)`
  - `20_35_60` : `(20, 35, 60)`

Each scale runs the exact same scale-normalized diffusion physics (`1/sqrt(N)`
velocity floors/ceilings and `(m-f)/2, (s-m)/2` equilibrium spread normalization)
independently without hard-coded bar-count magic constants or cross-scale `OR` mixing.

States (`REGIME_STATES`):
  1. `S1_BENIGN_WALK`     : Aligned corridor inside sustainable walking velocity band.
  2. `S2_BENIGN_RELAY`    : Fast line resting/pulling back while slow/post-arc carrier walks intact.
  3. `S3_DECAY_OR_TS`     : Wave-2 carrier collapse vs Wave-1, SMA window-drop stall, or Turtle Soup sweep-reclaim.
  4. `S4_ARC_REVERSAL`    : Fast/mid lines curving slow carrier bottom/top into reversal arc.
  5. `S5_OVERFAST_CLIMAX` : Parabolic rubber-band over-extension (blocks new chase; never blindly dumps open winners).
  6. `S0_NEUTRAL_CHOP`    : Unresolved / transitional chop.

Hard compliance (`D-68 / D-72 / D-75 / D-76 / D-77`):
  - Pure `stdlib + numpy`; continuous OHLC bar sequence (zero calendar/timestamp parameters).
  - Strictly causal (only bars `<= i`); `p0 = float(c[0])` origin translation for exact
    affine-mirror symmetry (`P' = K - P`, `side -> -side`) and price-scale invariance.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

VERSION = "1.0.0-mwe"

SCALES: Dict[str, Tuple[int, int, int]] = {
    "5_10_20": (5, 10, 20),
    "10_20_35": (10, 20, 35),
    "20_35_60": (20, 35, 60),
}

REGIME_STATES: Tuple[str, ...] = (
    "S0_NEUTRAL_CHOP",
    "S1_BENIGN_WALK",
    "S2_BENIGN_RELAY",
    "S3_DECAY_OR_TS",
    "S4_ARC_REVERSAL",
    "S5_OVERFAST_CLIMAX",
)


def _compute_sma(arr: np.ndarray, period: int) -> np.ndarray:
    """Strictly causal SMA via `sliding_window_view` (zero prefix cumsum drift)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= period and period > 0:
        out[period - 1 :] = sliding_window_view(arr.astype(np.float64), period).mean(axis=1)
    return out


def _compute_ema_causal(arr: np.ndarray, period: int) -> np.ndarray:
    """Strictly causal EMA seeded at SMA(period) on index `period - 1` (zero window-drop echo)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < period or period <= 0:
        return out
    alpha = 2.0 / (float(period) + 1.0)
    prev = float(np.mean(arr[:period]))
    out[period - 1] = prev
    for i in range(period, n):
        prev = alpha * float(arr[i]) + (1.0 - alpha) * prev
        out[i] = prev
    return out


def _compute_atr14(h0: np.ndarray, l0: np.ndarray, c0: np.ndarray) -> np.ndarray:
    """Strictly causal 14-bar SMA of True Range on `p0`-shifted directional arrays."""
    n = len(c0)
    tr = np.zeros(n, dtype=np.float64)
    if n > 0:
        tr[0] = float(h0[0] - l0[0])
    if n > 1:
        pc = c0[:-1]
        tr[1:] = np.maximum(
            h0[1:] - l0[1:],
            np.maximum(np.abs(h0[1:] - pc), np.abs(l0[1:] - pc)),
        )
    return _compute_sma(tr, 14)


def precompute_meso_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    side: int,
) -> Dict[str, Any]:
    """Precompute `p0`-shifted directional OHLC arrays, ATR(14), and SMA/EMA cache for one side."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")

    _ = opens
    h_raw = np.asarray(highs, dtype=np.float64)
    l_raw = np.asarray(lows, dtype=np.float64)
    c_raw = np.asarray(closes, dtype=np.float64)
    n = len(c_raw)
    if len(h_raw) != n or len(l_raw) != n:
        raise ValueError("highs, lows, closes must have identical length")

    p0 = float(c_raw[0]) if n > 0 else 0.0
    if side == 1:
        c0 = c_raw - p0
        h0 = h_raw - p0
        l0 = l_raw - p0
    else:
        c0 = p0 - c_raw
        h0 = p0 - l_raw
        l0 = p0 - h_raw

    atr = _compute_atr14(h0, l0, c0)
    periods = sorted({p for triad in SCALES.values() for p in triad})
    smas = {p: _compute_sma(c0, p) for p in periods}
    emas = {p: _compute_ema_causal(c0, p) for p in periods}

    valid_a = np.isfinite(atr) & (atr > 1e-12)
    v_sma: Dict[int, np.ndarray] = {}
    v_ema: Dict[int, np.ndarray] = {}
    for p in periods:
        for dst, src in ((v_sma, smas[p]), (v_ema, emas[p])):
            v_arr = np.full(n, np.nan, dtype=np.float64)
            if n > 1:
                diff = src[1:] - src[:-1]
                ok = valid_a[1:] & np.isfinite(diff)
                v_arr[1:] = np.where(ok, diff / np.where(ok, atr[1:], 1.0), np.nan)
            dst[p] = v_arr

    return {
        "n": n,
        "side": int(side),
        "p0": p0,
        "c0": c0,
        "h0": h0,
        "l0": l0,
        "atr": atr,
        "valid_a": valid_a,
        "smas": smas,
        "emas": emas,
        "v_sma": v_sma,
        "v_ema": v_ema,
    }


def scan_meso_wave_evolution(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    side: int,
    *,
    scale_key: str = "5_10_20",
    ctx: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Evaluate causal mesoscopic walking-corridor regime states for a single scale."""
    if scale_key not in SCALES:
        raise ValueError(f"Unsupported scale_key={scale_key!r}; expected one of {tuple(SCALES)}")

    mctx = ctx if ctx is not None else precompute_meso_context(opens, highs, lows, closes, side)
    if int(mctx["side"]) != int(side):
        raise ValueError(f"ctx side={mctx['side']} does not match side={side}")

    f, m, s = SCALES[scale_key]
    n = int(mctx["n"])
    c0 = mctx["c0"]
    h0 = mctx["h0"]
    atr = mctx["atr"]
    valid_a = mctx["valid_a"]

    mf, mm, ms = mctx["smas"][f], mctx["smas"][m], mctx["smas"][s]
    vf, vm, vs = mctx["v_sma"][f], mctx["v_sma"][m], mctx["v_sma"][s]
    vef, vem, ves = mctx["v_ema"][f], mctx["v_ema"][m], mctx["v_ema"][s]

    sqrt_f = math.sqrt(float(f))
    sqrt_m = math.sqrt(float(m))
    sqrt_s = math.sqrt(float(s))
    vmin_m = 0.35 / sqrt_m
    vmin_s = 0.35 / sqrt_s
    vmax_f = 1.40 / sqrt_f
    lag_fm = 0.5 * float(m - f)
    lag_ms = 0.5 * float(s - m)

    safe_a = np.where(valid_a, atr, np.nan)
    g_fm = np.where(valid_a, (mf - mm) / safe_a, np.nan)
    g_ms = np.where(valid_a, (mm - ms) / safe_a, np.nan)
    ng_fm = g_fm / lag_fm
    ng_ms = g_ms / lag_ms
    stretch_f = np.where(valid_a, (c0 - mf) / (sqrt_f * safe_a), np.nan)
    stretch_m = np.where(valid_a, (c0 - mm) / (sqrt_m * safe_a), np.nan)

    states: List[str] = ["S0_NEUTRAL_CHOP"] * n
    subtags: List[str] = [""] * n
    allow_trend_entry = np.zeros(n, dtype=bool)
    override_counter_river = np.zeros(n, dtype=bool)
    tighten_open_exit = np.zeros(n, dtype=bool)
    ban_climax_chase = np.zeros(n, dtype=bool)

    w_look = int(max(s + m, round(3.0 * m)))
    w_arc = max(2, int(round(0.4 * f)))

    for i in range(s + w_arc + 1, n):
        if not (
            valid_a[i]
            and np.isfinite(vm[i])
            and np.isfinite(vs[i])
            and np.isfinite(vem[i])
            and np.isfinite(ves[i])
            and np.isfinite(ng_fm[i])
            and np.isfinite(ng_ms[i])
        ):
            continue

        a_i = float(atr[i])

        # 1. Causal same-cycle boundary: walk back while slow corridor wasn't deeply opposite
        cyc_start = i
        lo_cap = max(s + 1, i - w_look)
        for u in range(i, lo_cap - 1, -1):
            if np.isfinite(ng_ms[u]) and ng_ms[u] < -0.08:
                break
            cyc_start = u

        # 2. S4_ARC_REVERSAL: emerging out of bearish/negative slow corridor with slow/mid arc bending
        recent_lo = max(s + 1, i - s)
        was_bearish_ms = float(np.nanmin(ng_ms[recent_lo : i + 1])) < -0.05
        vs_prev = float(vs[i - w_arc])
        vm_prev = float(vm[i - w_arc])
        arc_bending = (
            was_bearish_ms
            and (ng_ms[i] < 0.15)
            and (vef[i] > -0.20 * vmin_m)
            and (c0[i] >= mm[i] - 0.15 * a_i)
            and (
                ((vs[i] > vs_prev + 0.20 * vmin_s) and (vs[i] >= -1.2 * vmin_s))
                or ((vm[i] >= 0.0) and (vm[i] > vm_prev + 0.25 * vmin_m) and (g_fm[i] >= -0.10))
            )
        )

        # 3. Structural Wave-1 -> Pullback -> Wave-2 divider (`ts_active` & `w2_decay`)
        ts_active = False
        w2_decay = False
        if (i - cyc_start) >= (f + 3):
            pb_hi = -1
            for u in range(i - 1, cyc_start + 2, -1):
                if (c0[u] < mm[u]) or ((g_fm[u] <= 0.05) and (vf[u] <= 0.05)):
                    pb_hi = u
                    break
            if pb_hi > cyc_start + 2:
                pk_idx = cyc_start + int(np.argmax(h0[cyc_start : pb_hi + 1]))
                pk_h0 = float(h0[pk_idx])
                if pb_hi >= pk_idx + 2:
                    pb_min_c = float(np.min(c0[pk_idx + 1 : pb_hi + 1]))
                    has_pb = (pk_h0 - pb_min_c) >= 0.65 * sqrt_f * a_i
                    if has_pb:
                        hist_vm_max = float(np.nanmax(vm[cyc_start : pb_hi + 1]))
                        hist_vs_max = float(np.nanmax(vs[cyc_start : pb_hi + 1]))
                        w2_max_h = float(np.max(h0[pb_hi + 1 : i + 1]))
                        swept = w2_max_h > (pk_h0 + 1e-7 * a_i)
                        if (
                            swept
                            and (float(c0[i]) <= pk_h0 + 0.60 * a_i)
                            and ((w2_max_h - float(c0[i])) >= 0.40 * a_i)
                        ):
                            if (
                                (float(c0[i]) <= pk_h0 + 0.05 * a_i)
                                or (vs[i] < vmin_s)
                                or (vm[i] < vmin_m)
                            ):
                                ts_active = True

                        had_strong_w1 = (hist_vm_max >= 1.8 * vmin_m) and (hist_vs_max >= 1.8 * vmin_s)
                        slow_collapsed = (vs[i] < vmin_s) and (vs[i] < 0.45 * hist_vs_max)
                        if (
                            had_strong_w1
                            and slow_collapsed
                            and (float(c0[i]) <= pk_h0 + 0.65 * a_i)
                        ):
                            w2_decay = True

        # 4. S5_OVERFAST_CLIMAX: scale-normalized rubber-band over-extension
        is_overfast = (
            (g_fm[i] > 0.0)
            and (vem[i] > vmin_m)
            and (
                (stretch_m[i] >= 0.85 and stretch_f[i] >= 0.50)
                or (ng_fm[i] >= 0.45 and vf[i] >= vmax_f)
            )
        )

        # 5. S1_BENIGN_WALK: aligned corridor + sustainable walking floor on both SMA & drop-free EMA
        corridor_aligned = (ng_fm[i] >= -0.02) and (ng_ms[i] >= -0.02)
        steady_walk = (
            (vm[i] >= vmin_m)
            and (vs[i] >= vmin_s)
            and (vem[i] >= 0.70 * vmin_m)
            and (ves[i] >= 0.60 * vmin_s)
        )

        # 6. S2_BENIGN_RELAY: slow carrier firmly walking during fast rest, or post-arc mid-carrier climb
        relay_slow_intact = (
            (ng_ms[i] > 0.0)
            and (
                (vs[i] >= vmin_s)
                or (vs[i] >= 0.85 * vmin_s and ves[i] >= 0.85 * vmin_s and vm[i] >= vmin_m)
            )
            and (vem[i] >= -0.60 * vmin_m)
            and (c0[i] >= ms[i] - 0.35 * a_i)
        )
        relay_post_arc_mid = (
            was_bearish_ms
            and (ng_ms[i] > -0.02)
            and (vm[i] >= 1.25 * vmin_m)
            and (vem[i] >= 0.90 * vmin_m)
            and (vs[i] >= -0.35 * vmin_s)
            and (vs[i] >= vs_prev - 0.10 * vmin_s)
            and (c0[i] >= mm[i] - 0.25 * a_i)
        )
        benign_relay = relay_slow_intact or relay_post_arc_mid

        if ts_active or w2_decay:
            st = "S3_DECAY_OR_TS"
            tag = "+".join(x for x in ("TS" if ts_active else "", "W2Decay" if w2_decay else "") if x)
            tighten_open_exit[i] = True
        elif is_overfast:
            st = "S5_OVERFAST_CLIMAX"
            tag = f"strM={stretch_m[i]:.2f},ngFM={ng_fm[i]:.2f}"
            ban_climax_chase[i] = True
        elif corridor_aligned and steady_walk:
            st = "S1_BENIGN_WALK"
            tag = f"vm={vm[i]:.2f},vs={vs[i]:.2f}"
            allow_trend_entry[i] = True
            override_counter_river[i] = True
        elif benign_relay:
            st = "S2_BENIGN_RELAY"
            tag = f"vm={vm[i]:.2f},vs={vs[i]:.2f}"
            allow_trend_entry[i] = True
            override_counter_river[i] = True
        elif arc_bending:
            st = "S4_ARC_REVERSAL"
            tag = f"vs:{vs_prev:.2f}->{vs[i]:.2f}"
            allow_trend_entry[i] = True
            override_counter_river[i] = True
        else:
            st = "S0_NEUTRAL_CHOP"
            tag = ""

        states[i] = st
        subtags[i] = tag

    return {
        "scale_key": scale_key,
        "triad": (f, m, s),
        "side": int(side),
        "states": states,
        "subtags": subtags,
        "allow_trend_entry": allow_trend_entry,
        "override_counter_river": override_counter_river,
        "tighten_open_exit": tighten_open_exit,
        "ban_climax_chase": ban_climax_chase,
        "vm": vm,
        "vs": vs,
        "vem": vem,
        "ves": ves,
        "ng_fm": ng_fm,
        "ng_ms": ng_ms,
        "stretch_m": stretch_m,
    }


def scan_all_scales(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    side: int,
) -> Dict[str, Dict[str, Any]]:
    """Run independent mesoscopic scans across `5_10_20`, `10_20_35`, and `20_35_60`."""
    mctx = precompute_meso_context(opens, highs, lows, closes, side)
    return {
        sk: scan_meso_wave_evolution(opens, highs, lows, closes, side, scale_key=sk, ctx=mctx)
        for sk in SCALES
    }


def evaluate_bar_meso(all_scales_res: Mapping[str, Mapping[str, Any]], idx: int) -> Dict[str, Dict[str, Any]]:
    """Return a clean per-scale summary dictionary at bar index `idx`."""
    out: Dict[str, Dict[str, Any]] = {}
    i = int(idx)
    for sk, res in all_scales_res.items():
        vm_v = float(res["vm"][i])
        vs_v = float(res["vs"][i])
        out[sk] = {
            "state": res["states"][i],
            "subtag": res["subtags"][i],
            "allow_trend_entry": bool(res["allow_trend_entry"][i]),
            "override_counter_river": bool(res["override_counter_river"][i]),
            "tighten_open_exit": bool(res["tighten_open_exit"][i]),
            "ban_climax_chase": bool(res["ban_climax_chase"][i]),
            "vm": vm_v if math.isfinite(vm_v) else None,
            "vs": vs_v if math.isfinite(vs_v) else None,
        }
    return out
