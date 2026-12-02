"""Unit tests for `cascade_v3_p3_fs3_swing_60m_1d_v2` (Run 257 winning Swing recipe)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.strategies import cascade_v3_p3_fs3_swing_60m_1d_v2 as strat


def _make_synthetic_bars(n: int = 320, seed: int = 42) -> list[dict]:
    rng = np.random.default_rng(seed)
    t0 = 1735689600
    bars = []
    px = 3000.0
    for i in range(n):
        drift = 4.0 if 180 <= i <= 260 else (0.5 if i > 260 else 0.0)
        if i in (215, 216, 238, 239):
            drift = -6.0
        o = px
        c = max(100.0, px + drift + float(rng.normal(0.0, 6.0)))
        h = max(o, c) + abs(float(rng.normal(4.0, 2.0)))
        l = min(o, c) - abs(float(rng.normal(4.0, 2.0)))
        bars.append({"time": t0 + i * 3600, "open": round(o, 2), "high": round(h, 2), "low": round(l, 2), "close": round(c, 2)})
        px = c
    return bars


class TestCascadeV3P3SwingV2(unittest.TestCase):
    def test_contract_and_no_coil_leaks(self) -> None:
        bars = _make_synthetic_bars(340, seed=7)
        ctx = strat.REGIME_FN("KQ.i@SHFE.rb", "60m", bars)
        self.assertTrue(ctx["ready"])
        sigs = strat.ENTRY_FN("KQ.i@SHFE.rb", "60m", bars)
        for s in sigs:
            if strat.REGIME_GATE_FN(s, ctx):
                j = int(s["sig_idx"])
                sd = int(s["side"])
                self.assertFalse(bool(ctx["d_by_sd"][sd]["in_unbroken_coil"][j]))
                ex = strat.EXIT_FN(
                    {"symbol": "KQ.i@SHFE.rb", "micro_tf": "60m", **s},
                    bars,
                    {},
                    regime_ctx=ctx,
                )
                self.assertIn(ex["status"], ("OPEN", "CLOSED"))

    def test_causal_truncation_invariance(self) -> None:
        bars = _make_synthetic_bars(320, seed=11)
        cut = 280
        ctx_full = strat.REGIME_FN("KQ.i@SHFE.rb", "60m", bars)
        ctx_cut = strat.REGIME_FN("KQ.i@SHFE.rb", "60m", bars[:cut])
        keys_full = {k for k in ctx_full["gated_keys"] if k[0] < cut}
        keys_cut = set(ctx_cut["gated_keys"])
        self.assertEqual(keys_full, keys_cut)


if __name__ == "__main__":
    unittest.main()
