"""Unit tests for `orbit2035_lead_reentry_v1` (causality, mirror/scale invariance, campaign anchors)."""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
if str(_PROJECT_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT / "research-ui"))

from quant_lib.entries.midtrend_orbit_scurve.orbit2035_lead_reentry_v1 import (  # noqa: E402
    precompute_orbit2035_lead_reentry_context,
    scan_orbit2035_lead_reentry_both_sides,
    scan_orbit2035_lead_reentry_v1,
)
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402


def _make_synthetic_orbit_ohlc(n: int = 160, seed: int = 42):
    rng = np.random.default_rng(seed)
    c = np.zeros(n, dtype=np.float64)
    c[0] = 3000.0
    for i in range(1, n):
        # Smooth upward orbit with periodic 3-bar pullbacks
        if 55 <= i <= 58 or 95 <= i <= 98 or 125 <= i <= 128:
            step = -12.0 + rng.normal(0.0, 2.0)
        elif i in (59, 60, 99, 100, 129, 130):
            step = 24.0 + rng.normal(0.0, 2.0)
        else:
            step = 6.0 + rng.normal(0.0, 3.0)
        c[i] = c[i - 1] + step
    o = np.roll(c, 1)
    o[0] = c[0] - 2.0
    h = np.maximum(o, c) + np.abs(rng.normal(4.0, 1.5, n))
    l = np.minimum(o, c) - np.abs(rng.normal(4.0, 1.5, n))
    return o, h, l, c


def test_causality_truncation():
    o, h, l, c = _make_synthetic_orbit_ohlc(160, seed=7)
    full_ctx = precompute_orbit2035_lead_reentry_context(o, h, l, c)
    full_ev = scan_orbit2035_lead_reentry_both_sides(full_ctx, tick=1.0)
    assert len(full_ev) >= 1, f"Expected >=1 synthetic signal, got {len(full_ev)}"

    cut = full_ev[0]["j"] + 1
    sub_ctx = precompute_orbit2035_lead_reentry_context(o[:cut], h[:cut], l[:cut], c[:cut])
    sub_ev = scan_orbit2035_lead_reentry_both_sides(sub_ctx, tick=1.0)
    expected = [e for e in full_ev if e["j"] < cut]
    assert len(sub_ev) == len(expected) and len(sub_ev) >= 1
    for a, b in zip(sub_ev, expected):
        assert a["j"] == b["j"] and a["side"] == b["side"]
        assert abs(a["entry_p"] - b["entry_p"]) < 1e-9
        assert abs(a["sl_p"] - b["sl_p"]) < 1e-9


def test_affine_mirror_and_scale_invariance():
    o, h, l, c = _make_synthetic_orbit_ohlc(160, seed=19)
    ctx = precompute_orbit2035_lead_reentry_context(o, h, l, c)
    ev_l = scan_orbit2035_lead_reentry_v1(ctx, 1, tick=1.0)
    assert len(ev_l) >= 1

    # Mirror: (-o + M, -l + M, -h + M, -c + M)
    M = 10000.0
    ctx_m = precompute_orbit2035_lead_reentry_context(M - o, M - l, M - h, M - c)
    ev_s = scan_orbit2035_lead_reentry_v1(ctx_m, -1, tick=1.0)
    assert [e["j"] for e in ev_l] == [e["j"] for e in ev_s]
    for a, b in zip(ev_l, ev_s):
        assert abs(a["risk"] - b["risk"]) < 1e-8

    # Scale: k * OHLC + offset, tick * k
    k, off = 2.5, 500.0
    ctx_k = precompute_orbit2035_lead_reentry_context(
        o * k + off, h * k + off, l * k + off, c * k + off
    )
    ev_k = scan_orbit2035_lead_reentry_v1(ctx_k, 1, tick=1.0 * k)
    assert [e["j"] for e in ev_l] == [e["j"] for e in ev_k]
    for a, b in zip(ev_l, ev_k):
        assert abs(a["risk"] * k - b["risk"]) < 1e-7


def test_real_market_campaign_anchors():
    import data_adapter

    def _dates_for(sym: str, tf: str, sgn: int):
        res = data_adapter.bars(_PROJECT_ROOT, sym, tf, limit=12000, contract_id=f"tianqin:{sym}")
        bars = res.get("bars", [])
        assert len(bars) > 100, f"Missing bars for {sym} {tf}"
        o, h, l, c = bars_to_ohlc(bars)
        tick = safe_tick(sym, bars)
        ctx = precompute_orbit2035_lead_reentry_context(o, h, l, c)
        ev = scan_orbit2035_lead_reentry_v1(ctx, sgn, tick=tick)
        return {
            dt.datetime.fromtimestamp(int(bars[e["j"]]["time"]), tz=dt.timezone.utc).strftime("%Y-%m-%d")
            for e in ev
        }

    # DCE.p 1d short campaign anchors
    p_dates = _dates_for("KQ.i@DCE.p", "1d", -1)
    for d in ("2026-10-26", "2026-11-04", "2026-11-17"):
        assert d in p_dates, f"DCE.p 1d anchor {d} missing from {sorted(p_dates)[-15:]}"

    # CZCE.SH 2d short campaign anchors & hard rejections
    sh_dates = _dates_for("KQ.i@CZCE.SH", "2d", -1)
    for d in ("2025-11-20", "2026-01-09"):
        assert d in sh_dates, f"CZCE.SH 2d anchor {d} missing"
    for d in ("2026-01-05", "2026-02-04"):
        assert d not in sh_dates, f"CZCE.SH 2d rejected date {d} falsely triggered"


if __name__ == "__main__":
    test_causality_truncation()
    test_affine_mirror_and_scale_invariance()
    test_real_market_campaign_anchors()
    print("ALL_OK: test_orbit2035_lead_reentry_v1")
