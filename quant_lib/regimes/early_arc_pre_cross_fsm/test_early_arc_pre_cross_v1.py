"""Unit tests for `early_arc_pre_cross_v1` (causality, mirror/scale invariance, S-0795 anchor)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
if str(_PROJECT_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT / "research-ui"))

from quant_lib.entries.s_curve.v1_core import bars_to_ohlc  # noqa: E402
from quant_lib.regimes.early_arc_pre_cross_fsm.early_arc_pre_cross_v1 import (  # noqa: E402
    precompute_early_arc_pre_cross_context,
)


def _make_synthetic_turn(n: int = 120, seed: int = 11):
    rng = np.random.default_rng(seed)
    c = np.zeros(n, dtype=np.float64)
    c[0] = 5000.0
    for i in range(1, n):
        step = 10.0 if i < 65 else -18.0
        c[i] = c[i - 1] + step + rng.normal(0.0, 2.0)
    o = np.roll(c, 1)
    o[0] = c[0]
    h = np.maximum(o, c) + np.abs(rng.normal(3.0, 1.0, n))
    l = np.minimum(o, c) - np.abs(rng.normal(3.0, 1.0, n))
    return o, h, l, c


def test_causality_and_invariance():
    o, h, l, c = _make_synthetic_turn(120, seed=11)
    ctx = precompute_early_arc_pre_cross_context(o, h, l, c)
    f2_s = ctx["by_side"][-1]["F2"]
    assert int(np.sum(f2_s)) >= 1, "Expected >=1 synthetic early-arc short bar"

    # Causality truncation
    cut = int(np.flatnonzero(f2_s)[0]) + 1
    ctx_sub = precompute_early_arc_pre_cross_context(o[:cut], h[:cut], l[:cut], c[:cut])
    for key in ("F1", "F2", "F3"):
        assert np.array_equal(ctx["by_side"][-1][key][:cut], ctx_sub["by_side"][-1][key])

    # Affine mirror symmetry
    M = 20000.0
    ctx_m = precompute_early_arc_pre_cross_context(M - o, M - l, M - h, M - c)
    for key in ("F1", "F2", "F3"):
        assert np.array_equal(ctx["by_side"][-1][key], ctx_m["by_side"][1][key])

    # Scale invariance
    k, off = 3.2, 777.0
    ctx_k = precompute_early_arc_pre_cross_context(o * k + off, h * k + off, l * k + off, c * k + off)
    for key in ("F1", "F2", "F3"):
        assert np.array_equal(ctx["by_side"][-1][key], ctx_k["by_side"][-1][key])


def test_s0795_anchor():
    import data_adapter

    bs = data_adapter.bars(
        _PROJECT_ROOT, "KQ.i@CFFEX.IM", "5m", limit=15000, contract_id="tianqin:KQ.i@CFFEX.IM"
    )["bars"]
    times = np.array([int(b["time"]) for b in bs])
    idx = int(np.searchsorted(times, 1794481800))
    assert idx < len(bs) and times[idx] == 1794481800
    o, h, l, c = bars_to_ohlc(bs)
    ctx = precompute_early_arc_pre_cross_context(o, h, l, c)
    assert bool(ctx["by_side"][-1]["F1"][idx]), "S-0795 must hit F1"
    assert bool(ctx["by_side"][-1]["F2"][idx]), "S-0795 must hit F2"
    assert bool(ctx["by_side"][-1]["F3"][idx]), "S-0795 must hit F3"
    assert not bool(ctx["by_side"][1]["F1"][idx]), "S-0795 reverse side must be False"


if __name__ == "__main__":
    test_causality_and_invariance()
    test_s0795_anchor()
    print("ALL_OK: test_early_arc_pre_cross_v1")
