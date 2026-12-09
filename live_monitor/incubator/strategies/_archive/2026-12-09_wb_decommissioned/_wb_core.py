"""Shared pure-OHLC causal runner helper for the 4 orthogonal white-box seats."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
    BC2_BOX_BREAKOUT,
    precompute_box_ma_comp_context,
    scan_box_ma_comp,
)
from quant_lib.regimes.distilled_c0_microvalley_fsm.distilled_presets_v1 import (
    BPG2_PINCH_VETO,
    BPG3_COIL_BOX_VETO,
    LOWCOST6_CANONICAL_SYMBOLS,
    SMV_3_VALLEY_ACTIVE,
    SRS_3_SQUAT_ARC_ACTIVE,
    check_short_microvalley_execution_gate,
    precompute_distilled_presets_v1_context,
    scan_box_pinch_guard_for_side,
    scan_short_microvalley_for_side,
    scan_swing_river_squat_for_side,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (
    POOL_20_35_50,
    TYV_F2_YOUTHDIP1_VIGOR,
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
)


def extract_ohlc_and_atr(bars: list[dict[str, Any]], atr_period: int = 14) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Extract pure OHLC arrays and causal Wilder/SMA ATR(14) from completed bars."""
    opens = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    highs = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    lows = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    closes = np.array([float(b["close"]) for b in bars], dtype=np.float64)

    n = len(closes)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = highs[0] - lows[0]
    if n > 1:
        prev_c = closes[:-1]
        tr[1:] = np.maximum(
            highs[1:] - lows[1:],
            np.maximum(np.abs(highs[1:] - prev_c), np.abs(lows[1:] - prev_c)),
        )
    atr = np.full(n, np.nan, dtype=np.float64)
    if n >= atr_period:
        csum = np.cumsum(tr, dtype=np.float64)
        atr[atr_period - 1 :] = (csum[atr_period - 1 :] - np.concatenate(([0.0], csum[:-atr_period]))) / float(atr_period)
    return opens, highs, lows, closes, atr


def _causal_sl_price(side: int, idx: int, highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, atr: np.ndarray) -> float:
    a = float(atr[idx])
    if not np.isfinite(a) or a <= 0.0:
        a = max(float(highs[idx] - lows[idx]), abs(float(closes[idx])) * 0.005)
    c = float(closes[idx])
    dist = 1.5 * a
    if side == 1:
        swing_low = float(np.min(lows[max(0, idx - 2) : idx + 1]))
        return min(c - dist, swing_low - 0.2 * a)
    swing_high = float(np.max(highs[max(0, idx - 2) : idx + 1]))
    return max(c + dist, swing_high + 0.2 * a)


def scan_whitebox_seat(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    *,
    seat_kind: str,
    allowed_tfs: tuple[str, ...],
    min_bars: int = 260,
) -> list[dict[str, Any]]:
    """Run one orthogonal white-box seat on completed bars (strictly causal, 100% mirror-symmetric)."""
    if tf not in allowed_tfs or len(bars) < min_bars:
        return []
    if seat_kind == "short_microvalley":
        clean_sym = symbol.replace("KQ.i@", "").replace("KQ.m@", "")
        if clean_sym not in LOWCOST6_CANONICAL_SYMBOLS:
            return []

    opens, highs, lows, closes, atr = extract_ohlc_and_atr(bars)
    dctx = precompute_distilled_presets_v1_context(opens, highs, lows, closes)
    pctx = dctx["pctx"]

    # Shared Guard G (BoxPinchGuard) for swing box_breakout & youth_vigor
    def _guard_ok_masks() -> tuple[np.ndarray, np.ndarray]:
        g_long = scan_box_pinch_guard_for_side(dctx, 1)["state"]
        g_short = scan_box_pinch_guard_for_side(dctx, -1)["state"]
        ok_l = (g_long != BPG2_PINCH_VETO) & (g_long != BPG3_COIL_BOX_VETO)
        ok_s = (g_short != BPG2_PINCH_VETO) & (g_short != BPG3_COIL_BOX_VETO)
        return ok_l, ok_s

    if seat_kind == "swing_box_breakout":
        bctx = precompute_box_ma_comp_context(opens, highs, lows, closes)
        res = scan_box_ma_comp(bctx)
        ok_l, ok_s = _guard_ok_masks()
        long_hit = res["is_box_breakout_bull"] & ok_l
        short_hit = res["is_box_breakout_bear"] & ok_s
    elif seat_kind == "swing_youth_vigor":
        yctx = precompute_trend_youth_vigor_context(opens, highs, lows, closes)
        st_l = scan_trend_youth_vigor_for_side(yctx, 1)["state"]
        st_s = scan_trend_youth_vigor_for_side(yctx, -1)["state"]
        ok_l, ok_s = _guard_ok_masks()
        long_hit = (st_l == TYV_F2_YOUTHDIP1_VIGOR) & ok_l
        short_hit = (st_s == TYV_F2_YOUTHDIP1_VIGOR) & ok_s
    elif seat_kind == "swing_river_squat":
        st_l = scan_swing_river_squat_for_side(dctx, 1)["state"]
        st_s = scan_swing_river_squat_for_side(dctx, -1)["state"]
        long_hit = st_l == SRS_3_SQUAT_ARC_ACTIVE
        short_hit = st_s == SRS_3_SQUAT_ARC_ACTIVE
    elif seat_kind == "short_microvalley":
        st_l = scan_short_microvalley_for_side(dctx, 1)["state"]
        st_s = scan_short_microvalley_for_side(dctx, -1)["state"]
        long_hit = st_l == SMV_3_VALLEY_ACTIVE
        short_hit = st_s == SMV_3_VALLEY_ACTIVE
    else:
        raise ValueError(f"Unknown seat_kind: {seat_kind}")

    signals: list[dict[str, Any]] = []
    n = len(bars)
    # Trigger on rising edge (first bar entering active state after >=250 warmup bars)
    for i in range(max(250, min_bars - 10), n):
        for side, hit_arr in ((1, long_hit), (-1, short_hit)):
            if not bool(hit_arr[i]):
                continue
            if i > 0 and bool(hit_arr[i - 1]):
                continue
            sl_p = _causal_sl_price(side, i, highs, lows, closes, atr)
            if seat_kind == "short_microvalley":
                try:
                    ok_gate, _ = check_short_microvalley_execution_gate(
                        symbol=symbol.replace("KQ.i@", "").replace("KQ.m@", ""),
                        stop_dist_price=abs(float(closes[i]) - sl_p),
                    )
                    if not ok_gate:
                        continue
                except Exception:
                    pass
            signals.append({
                "sig_idx": i,
                "side": side,
                "sl_price": float(sl_p),
                "note": f"{seat_kind}:{'L' if side == 1 else 'S'}",
            })
    return signals
