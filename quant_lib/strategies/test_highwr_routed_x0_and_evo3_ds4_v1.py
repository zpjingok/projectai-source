"""Unit tests for `highwr_routed_v2_x0_3m_1d_v1` & `highwr_evo3_ds4_3m_1d_v1` thin recipes."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from quant_lib.strategies import highwr_evo3_ds4_3m_1d_v1 as s_evo3  # noqa: E402
from quant_lib.strategies import highwr_routed_v2_x0_3m_1d_v1 as s_rtd  # noqa: E402


class TestHighWRRecipesV1(unittest.TestCase):
    def test_interface_and_real_bars_smoke(self) -> None:
        sym = "KQ.i@CZCE.SH"
        res = data_adapter.bars(ROOT, sym, "5m", limit=1_000_000, contract_id=f"tianqin:{sym}")
        bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))[-800:]
        self.assertGreaterEqual(len(bars), 400)

        for mod in (s_rtd, s_evo3):
            self.assertNotIn("15m", mod.TIMEFRAMES)
            rctx = mod.REGIME_FN(sym, "5m", bars)
            self.assertTrue(rctx["ready"])
            sigs = mod.ENTRY_FN(sym, "5m", bars)
            self.assertIsInstance(sigs, list)
            if sigs:
                s0 = sigs[0]
                self.assertTrue(mod.REGIME_GATE_FN(s0, rctx))
                tr = dict(s0, symbol=sym, micro_tf="5m")
                ex = mod.EXIT_FN(tr, bars, {}, regime_ctx=rctx)
                self.assertIn(ex["status"], ("OPEN", "CLOSED"))
                self.assertGreaterEqual(int(ex["exit_idx"]), int(s0["entry_idx"]))


if __name__ == "__main__":
    unittest.main()
