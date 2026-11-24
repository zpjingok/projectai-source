"""Causal D-73 adapter for the frozen Run 196 S-Curve v2.0 base engine (`D-75` / `D-77`).

Wraps `quant_lib.entries.s_curve.v2_dual_track_engine` (SHA12=`ab137549843c`) without
modifying any engine logic. Computes MAs/ATR strictly via continuous OHLC bar order
(`dt <= 0` guard only, `shift_p0=True` for affine mirror invariance) and derives the
unified pullback-extreme stop (`pb_ext +- 1 tick`) on unshifted raw prices.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from e08_backtest.core_v1 import TF_SECONDS  # noqa: E402
from . import v2_dual_track_engine as eng  # noqa: E402
from .v1_core import bars_to_ohlc, compute_unified_stop, safe_tick  # noqa: E402

_TF_SECONDS: Dict[str, int] = {
    **TF_SECONDS,
    "s30m": 1800,
    "s60m": 3600,
    "s120m": 7200,
}

SUPPORTED_SCALES = ("5_10_20", "10_20_35")
SUPPORTED_TRACKS = ("track1_b4", "track2_b5")


def scan_scurve_v2(
    bars: Sequence[Dict[str, Any]],
    symbol: str,
    tf: str = "60m",
    *,
    scale_key: str = "5_10_20",
    track_key: str = "track1_b4",
    min_stop_ticks: float = 8.0,
) -> List[Dict[str, Any]]:
    """Run Run 196 Dual-Track S-Curve v2 causally for a single `(track_key, scale_key)`."""
    if scale_key not in SUPPORTED_SCALES:
        raise ValueError(f"Unsupported scale_key={scale_key!r}; expected one of {SUPPORTED_SCALES}")
    if track_key not in SUPPORTED_TRACKS:
        raise ValueError(f"Unsupported track_key={track_key!r}; expected one of {SUPPORTED_TRACKS}")

    f, m, s = eng.SCALES[scale_key]
    if len(bars) < (s + 15):
        return []

    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return []

    tf_sec = int(_TF_SECONDS.get(tf, 3600))
    ctx = eng.precompute_engine_context(
        o_raw, h_raw, l_raw, c_raw, times, tf_sec=tf_sec, shift_p0=True
    )
    scans = eng.scan_series_dual_track(ctx, scale_key=scale_key, min_j=0)
    hits = sorted(scans[track_key], key=lambda x: (int(x["j"]), int(x["side"])))

    tag = "T1稳加速" if track_key == "track1_b4" else "T2三线载体"
    scale_str = f"{f}-{m}" if track_key == "track1_b4" else f"{f}-{m}-{s}"

    out: List[Dict[str, Any]] = []
    for hit in hits:
        j = int(hit["j"])
        side = int(hit["side"])
        t0 = int(hit["t0"])
        t_pk = int(hit["t_pk"])

        entry_p = float(c_raw[j])
        if not (math.isfinite(entry_p) and entry_p > 0.0):
            continue

        # Must compute unified stop on unshifted raw arrays (ctx arrays are shifted by -c_raw[0])
        sl_eff, risk = compute_unified_stop(h_raw, l_raw, c_raw, t_pk, j, side, tick)
        if not (math.isfinite(sl_eff) and sl_eff > 0.0 and math.isfinite(risk) and risk > 0.0):
            continue
        if (risk / tick) < float(min_stop_ticks):
            continue

        s1_len = int(t_pk - t0)
        s2_len = int(j - t_pk)
        stop_t = int(round(risk / tick))
        out.append({
            "sig_idx": j,
            "side": side,
            "sl_price": sl_eff,
            "entry_idx": j,
            "entry_p": entry_p,
            "note": f"S弯v2·{tag}({scale_str}) s1={s1_len} s2={s2_len} stop={stop_t}t",
        })
    return out
