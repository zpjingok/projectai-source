"""预备役状态观察轨：成熟多棒爆冲离轨 v2 (`quant_lib.regimes.climax_orbit_fsm.v2`)，零离场/零盈亏。"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.regimes.climax_orbit_fsm.v2 import (  # noqa: E402
    STATE_R3_CLIMAX_DETACH,
    precompute_climax_orbit_v2_context,
    scan_climax_orbit_v2_fsm,
)

STRATEGY_ID = "regime_climax_orbit_v2"
LABEL = "成熟爆冲v2·观察"
START_DATE = "2026-11-25"
TIMEFRAMES = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "EXIT_ALERT"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Emit pure `EXIT_ALERT` markers on purified `R3_CLIMAX_DETACH` onset and `MA3` cross."""
    _ = (symbol, tf, bars_by_tf)
    n = len(bars)
    if n < 60:
        return []

    off = max(0, n - 550)
    sub = bars[off:]
    o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
    h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
    l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
    c = np.array([float(b["close"]) for b in sub], dtype=np.float64)

    ctx = precompute_climax_orbit_v2_context(o, h, l, c)
    fsm = scan_climax_orbit_v2_fsm(ctx)
    j_min_sub = 0 if off == 0 else 190
    m = len(sub)
    out: list[dict[str, Any]] = []

    for side in (1, -1):
        sub_fsm = fsm[side]
        st = sub_fsm["state"]
        ma3_sig = sub_fsm["climax_ma3_exit_sig"]
        was_silky = sub_fsm["climax_was_silky"]
        strict_silky = sub_fsm["strict_silky_orbit"]
        trend_age = sub_fsm["trend_age"]
        dc_f = sub_fsm["dc_f"]
        vk3 = sub_fsm["vk3"]

        j = max(1, j_min_sub)
        while j < m:
            if int(st[j]) == STATE_R3_CLIMAX_DETACH and int(st[j - 1]) != STATE_R3_CLIMAX_DETACH:
                silky = bool(was_silky[j]) or bool(strict_silky[j])
                silky_cn = "丝滑轨" if silky else "非丝滑"
                age_v = int(trend_age[j])
                dc_v = float(dc_f[j])
                vk3_v = float(vk3[j])
                out.append({
                    "sig_idx": off + j,
                    "side": int(side),
                    "trig": "r3_onset_silky" if silky else "r3_onset_nonsilky",
                    "note": f"成熟爆冲起点 age={age_v}b dc10={dc_v:.2f} vk3={vk3_v:.2f} {silky_cn}",
                })

                ep_end = j
                cross_done = False
                while ep_end < m and int(st[ep_end]) == STATE_R3_CLIMAX_DETACH:
                    if (not cross_done) and bool(ma3_sig[ep_end]):
                        cross_done = True
                        silky_x = bool(was_silky[ep_end]) or bool(strict_silky[ep_end])
                        out.append({
                            "sig_idx": off + ep_end,
                            "side": int(side),
                            "trig": "r3_ma3_cross",
                            "note": (
                                f"爆冲回穿MA3 age={int(trend_age[ep_end])}b "
                                f"dc10={float(dc_f[ep_end]):.2f} {'丝滑轨' if silky_x else '非丝滑'}"
                            ),
                        })
                    ep_end += 1
                j = max(j + 1, ep_end)
            else:
                j += 1

    out.sort(key=lambda r: (int(r["sig_idx"]), -int(r["side"]), str(r["trig"])))
    return out
