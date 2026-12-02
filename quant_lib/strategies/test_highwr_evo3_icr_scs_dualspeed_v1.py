from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from quant_lib.strategies.highwr_evo3_icr_scs_dualspeed_v1 import (  # noqa: E402
    ENTRY_FN,
    EXIT_FN,
    REGIME_FN,
    REGIME_GATE_FN,
)


class TestHighWREvo3IcrScsDualSpeedV1(unittest.TestCase):
    def test_s0790_routed_entry_and_exit_interface(self) -> None:
        bars = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@CZCE.SH", "5m", limit=3000, contract_id="tianqin:KQ.i@CZCE.SH"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-650:]
        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        j_790 = t2i[1796205000]

        reg = REGIME_FN("KQ.i@CZCE.SH", "5m", bars)
        sigs = ENTRY_FN("KQ.i@CZCE.SH", "5m", bars)
        by_idx = {s["sig_idx"]: s for s in sigs}
        self.assertIn(j_790, by_idx)
        s0 = by_idx[j_790]
        self.assertTrue(REGIME_GATE_FN(s0, reg))
        self.assertEqual(s0["sub_source"], "EVO3")

        tr = dict(s0, symbol="KQ.i@CZCE.SH", micro_tf="5m")
        ex = EXIT_FN(tr, bars, {}, regime_ctx=reg)
        self.assertGreaterEqual(ex["exit_idx"], j_790)

    def test_15m_explicitly_muted(self) -> None:
        bars = sorted(
            data_adapter.bars(
                ROOT, "KQ.i@CZCE.SH", "15m", limit=500, contract_id="tianqin:KQ.i@CZCE.SH"
            )["bars"],
            key=lambda b: int(b["time"]),
        )[-200:]
        self.assertEqual(ENTRY_FN("KQ.i@CZCE.SH", "15m", bars), [])


if __name__ == "__main__":
    unittest.main()
