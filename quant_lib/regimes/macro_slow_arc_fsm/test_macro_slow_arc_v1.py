"""Unit tests for `macro_slow_arc_v1.py` (causality, mirror symmetry, scale invariance, real anchor S-0794)."""
from __future__ import annotations

import sys
from pathlib import Path
import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from quant_lib.regimes.macro_slow_arc_fsm.macro_slow_arc_v1 import (
    ALL_MSA_FORMULATIONS,
    MSA3_RESONANCE_BOTH,
    MSA_F1_ARC120_168_RELAY,
    MSA_F2_MA50_168_STAGE1,
    MSA_F3_RESONANCE_BOTH,
    evaluate_bar_macro_slow_arc_v1,
    precompute_macro_slow_arc_v1_context,
    scan_macro_slow_arc_v1_for_side,
)


def _synth_ohlc(n: int = 450, seed: int = 42):
    rng = np.random.default_rng(seed)
    t = np.linspace(0.0, 1.0, n)
    # Down then smooth rounded bottom then up
    trend = 1000.0 - 120.0 * np.sin(np.pi * np.clip(t * 1.4, 0.0, 1.0)) + 260.0 * np.maximum(0.0, t - 0.35) ** 1.3
    noise = rng.normal(0.0, 3.0, size=n)
    c = trend + noise
    o = np.roll(c, 1)
    o[0] = c[0]
    spread = rng.uniform(1.0, 5.0, size=n)
    h = np.maximum(o, c) + spread
    l = np.minimum(o, c) - spread
    return o, h, l, c


def test_causality_truncation():
    o, h, l, c = _synth_ohlc(450, seed=7)
    full_ctx = precompute_macro_slow_arc_v1_context(o, h, l, c)
    full_res = scan_macro_slow_arc_v1_for_side(full_ctx, 1, formulation=MSA_F3_RESONANCE_BOTH)
    for cut in (260, 320, 380, 449):
        sub_ctx = precompute_macro_slow_arc_v1_context(o[: cut + 1], h[: cut + 1], l[: cut + 1], c[: cut + 1])
        sub_res = scan_macro_slow_arc_v1_for_side(sub_ctx, 1, formulation=MSA_F3_RESONANCE_BOTH)
        assert int(sub_res["state"][cut]) == int(full_res["state"][cut]), f"Causality mismatch at {cut}"
        assert bool(sub_res["is_active"][cut]) == bool(full_res["is_active"][cut])


def test_mirror_symmetry_and_scale_invariance():
    o, h, l, c = _synth_ohlc(450, seed=19)
    ctx = precompute_macro_slow_arc_v1_context(o, h, l, c)

    # Mirror: P' = K - P, H' = K - L, L' = K - H, sgn -> -sgn
    K = 5000.0
    m_ctx = precompute_macro_slow_arc_v1_context(K - o, K - l, K - h, K - c)

    # Scale: P' = alpha * P
    alpha = 7.3
    s_ctx = precompute_macro_slow_arc_v1_context(alpha * o, alpha * h, alpha * l, alpha * c)

    for fm in ALL_MSA_FORMULATIONS:
        r_long = scan_macro_slow_arc_v1_for_side(ctx, 1, formulation=fm)
        r_mirr = scan_macro_slow_arc_v1_for_side(m_ctx, -1, formulation=fm)
        r_scal = scan_macro_slow_arc_v1_for_side(s_ctx, 1, formulation=fm)
        assert np.array_equal(r_long["state"], r_mirr["state"]), f"Mirror state mismatch on {fm}"
        assert np.array_equal(r_long["is_active"], r_mirr["is_active"]), f"Mirror active mismatch on {fm}"
        assert np.array_equal(r_long["state"], r_scal["state"]), f"Scale state mismatch on {fm}"
        assert np.array_equal(r_long["is_active"], r_scal["is_active"]), f"Scale active mismatch on {fm}"


def test_real_anchor_s0794():
    import data_adapter

    res = data_adapter.bars(ROOT, "KQ.i@DCE.p", "15m", limit=50000, contract_id="tianqin:KQ.i@DCE.p")
    bars = res["bars"][-2500:]
    ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    o = np.array([float(b["open"]) for b in bars], dtype=float)
    h = np.array([float(b["high"]) for b in bars], dtype=float)
    l = np.array([float(b["low"]) for b in bars], dtype=float)
    c = np.array([float(b["close"]) for b in bars], dtype=float)
    idx = int(np.searchsorted(ts, 1796218200))
    assert ts[idx] == 1796218200

    ctx = precompute_macro_slow_arc_v1_context(o, h, l, c)
    ev_long = evaluate_bar_macro_slow_arc_v1(ctx, idx, 1, formulation=MSA_F3_RESONANCE_BOTH)
    ev_short = evaluate_bar_macro_slow_arc_v1(ctx, idx, -1, formulation=MSA_F3_RESONANCE_BOTH)
    assert ev_long["is_f1_arc120_168"] is True, f"Expected F1 True on S-0794: {ev_long}"
    assert ev_long["is_f2_ma50_168"] is True, f"Expected F2 True on S-0794: {ev_long}"
    assert ev_long["state"] == MSA3_RESONANCE_BOTH
    assert ev_short["is_active"] is False and ev_short["is_f1_arc120_168"] is False


if __name__ == "__main__":
    test_causality_truncation()
    test_mirror_symmetry_and_scale_invariance()
    test_real_anchor_s0794()
    print("ALL 3 TESTS PASSED (macro_slow_arc_v1)")
