"""Unit tests for `macro_trend_bg_v1.py` (causality, mirror symmetry, scale invariance, exact passthrough)."""
from __future__ import annotations

import sys
from pathlib import Path
import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from quant_lib.regimes.macro_trend_bg_fsm.macro_trend_bg_v1 import (
    MTB0_NONE,
    MTB1_EARLY_MACRO,
    MTB2_DUAL_FLOOR,
    evaluate_bar_macro_trend_bg_v1,
    precompute_macro_trend_bg_v1_context,
    scan_macro_trend_bg_v1_for_side,
)


def _synth_ohlc(n: int = 450, seed: int = 11):
    rng = np.random.default_rng(seed)
    t = np.linspace(0.0, 1.0, n)
    trend = 1000.0 - 110.0 * np.sin(np.pi * np.clip(t * 1.3, 0.0, 1.0)) + 280.0 * np.maximum(0.0, t - 0.30) ** 1.25
    c = trend + rng.normal(0.0, 2.5, size=n)
    o = np.roll(c, 1)
    o[0] = c[0]
    sp = rng.uniform(1.0, 4.0, size=n)
    h = np.maximum(o, c) + sp
    l = np.minimum(o, c) - sp
    return o, h, l, c


def test_causality_and_invariance():
    o, h, l, c = _synth_ohlc(450, seed=11)
    ctx = precompute_macro_trend_bg_v1_context(o, h, l, c)
    full = scan_macro_trend_bg_v1_for_side(ctx, 1)

    for cut in (250, 320, 400, 449):
        sub = scan_macro_trend_bg_v1_for_side(
            precompute_macro_trend_bg_v1_context(o[: cut + 1], h[: cut + 1], l[: cut + 1], c[: cut + 1]), 1
        )
        assert int(sub["tier"][cut]) == int(full["tier"][cut]), f"Causality fail at {cut}"

    # Mirror & scale invariance
    K = 5000.0
    m = scan_macro_trend_bg_v1_for_side(precompute_macro_trend_bg_v1_context(K - o, K - l, K - h, K - c), -1)
    alpha = 4.25
    s = scan_macro_trend_bg_v1_for_side(
        precompute_macro_trend_bg_v1_context(alpha * o, alpha * h, alpha * l, alpha * c), 1
    )
    assert np.array_equal(full["tier"], m["tier"]), "Mirror tier mismatch"
    assert np.array_equal(full["tier"], s["tier"]), "Scale tier mismatch"


def test_tier_logic_consistency():
    o, h, l, c = _synth_ohlc(450, seed=23)
    ctx = precompute_macro_trend_bg_v1_context(o, h, l, c)
    r = scan_macro_trend_bg_v1_for_side(ctx, 1)
    dual = r["flag_floor_5060"] & r["flag_floor_120168"]
    early = (r["flag_msa_f3"] | r["flag_bridge_60120"]) & (~dual)
    assert np.all(r["tier"][dual] == MTB2_DUAL_FLOOR)
    assert np.all(r["tier"][early] == MTB1_EARLY_MACRO)
    assert np.all(r["tier"][(~dual) & (~early)] == MTB0_NONE)


def test_real_s0794_passthrough():
    import data_adapter

    res = data_adapter.bars(ROOT, "KQ.i@DCE.p", "15m", limit=50000, contract_id="tianqin:KQ.i@DCE.p")
    bars = res["bars"][-2500:]
    ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    idx = int(np.searchsorted(ts, 1796218200))
    ctx = precompute_macro_trend_bg_v1_context(o, h, l, c)
    ev = evaluate_bar_macro_trend_bg_v1(ctx, idx, 1)
    assert ev["flag_msa_f3"] is True and ev["tier"] >= 1, f"Expected S-0794 tier>=1: {ev}"


if __name__ == "__main__":
    test_causality_and_invariance()
    test_tier_logic_consistency()
    test_real_s0794_passthrough()
    print("ALL 3 TESTS PASSED (macro_trend_bg_v1)")
