"""P0 & Gate-1 unit tests for `quant_lib/regimes/forefront_ma_sync_fsm/v1.py` (`D-75 / D-78`)."""
from __future__ import annotations

import ast
import pathlib
import sys
import unittest

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

from quant_lib.regimes.forefront_ma_sync_fsm.v1 import (  # noqa: E402
    K_COMP_MODES,
    STATE_S1_SYNC_OK,
    STATE_S4_HARD_DESYNC,
    SYNC_FORMULATIONS,
    classify_signal_forefront_sync,
    find_causal_resync_bar,
    precompute_forefront_sync_context,
    scan_forefront_sync_for_side,
)

V1_PATH = pathlib.Path(__file__).resolve().parent / "v1.py"


def _synth_ohlc(n: int = 360, seed: int = 42) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    steps = rng.normal(0.15, 1.8, size=n) + 1.4 * np.sin(np.linspace(0.0, 11.0 * np.pi, n))
    c = 5000.0 + np.cumsum(steps)
    o = np.empty(n, dtype=np.float64)
    o[0] = c[0] - 0.3
    o[1:] = c[:-1] + rng.normal(0.0, 0.4, size=n - 1)
    h = np.maximum(o, c) + np.abs(rng.normal(0.8, 0.5, size=n))
    l = np.minimum(o, c) - np.abs(rng.normal(0.8, 0.5, size=n))
    return o, h, l, c


class TestForefrontMaSyncFsmV1(unittest.TestCase):
    def test_1_ast_zero_calendar_zero_entries_exits(self) -> None:
        src = V1_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src)
        banned_imports = {"pandas", "datetime", "time", "zoneinfo", "pytz"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_mod = alias.name.split(".")[0]
                    self.assertNotIn(root_mod, banned_imports)
                    self.assertNotIn(".entries", alias.name)
                    self.assertNotIn(".exits", alias.name)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                root_mod = mod.split(".")[0]
                self.assertNotIn(root_mod, banned_imports)
                self.assertNotIn("quant_lib.entries", mod)
                self.assertNotIn("quant_lib.exits", mod)

    def test_2_strict_causal_truncation_zero_diff(self) -> None:
        o, h, l, c = _synth_ohlc(380, seed=7)
        ctx_full = precompute_forefront_sync_context(o, h, l, c)
        for tr in ("10_20_35", "5_10_20"):
            for sd in (1, -1):
                full_scan = scan_forefront_sync_for_side(ctx_full, sd, triad=tr)
                for cut in (95, 130, 175, 210, 250, 290, 320, 345, 360, 375):
                    ctx_cut = precompute_forefront_sync_context(o[:cut], h[:cut], l[:cut], c[:cut])
                    cut_scan = scan_forefront_sync_for_side(ctx_cut, sd, triad=tr)
                    for fm in SYNC_FORMULATIONS:
                        np.testing.assert_array_equal(full_scan["modes"][fm][:cut], cut_scan["modes"][fm])
                    for km in ("K1_Frozen_SK_TB2", "K2_DirReject_075", "K3_LongWick_Pin"):
                        np.testing.assert_array_equal(full_scan["kcomp"][km][:cut], cut_scan["kcomp"][km])

    def test_3_affine_mirror_invariance_1e9(self) -> None:
        o, h, l, c = _synth_ohlc(340, seed=19)
        k_const = 1_000_000_000.0
        om, hm, lm, cm = k_const - o, k_const - l, k_const - h, k_const - c
        ctx1 = precompute_forefront_sync_context(o, h, l, c)
        ctx2 = precompute_forefront_sync_context(om, hm, lm, cm)
        for tr in ("10_20_35", "5_10_20"):
            s_pos = scan_forefront_sync_for_side(ctx1, 1, triad=tr)
            s_mir = scan_forefront_sync_for_side(ctx2, -1, triad=tr)
            for fm in SYNC_FORMULATIONS:
                np.testing.assert_array_equal(s_pos["modes"][fm], s_mir["modes"][fm])
            for km in ("K1_Frozen_SK_TB2", "K2_DirReject_075", "K3_LongWick_Pin"):
                np.testing.assert_array_equal(s_pos["kcomp"][km], s_mir["kcomp"][km])

    def test_4_positive_scale_invariance_3_7x(self) -> None:
        o, h, l, c = _synth_ohlc(340, seed=31)
        scale = 3.7
        ctx1 = precompute_forefront_sync_context(o, h, l, c)
        ctx2 = precompute_forefront_sync_context(o * scale, h * scale, l * scale, c * scale)
        for tr in ("10_20_35", "5_10_20"):
            for sd in (1, -1):
                s1 = scan_forefront_sync_for_side(ctx1, sd, triad=tr)
                s2 = scan_forefront_sync_for_side(ctx2, sd, triad=tr)
                for fm in SYNC_FORMULATIONS:
                    np.testing.assert_array_equal(s1["modes"][fm], s2["modes"][fm])
                for km in K_COMP_MODES:
                    if km == "K0_None":
                        continue
                    np.testing.assert_array_equal(s1["kcomp"][km], s2["kcomp"][km])

    def test_5_real_ni5m_and_s0584_gate1_verification(self) -> None:
        import data_adapter
        from quant_lib.strategies.scurve_evo2_full_routed_5m_1d_v2 import _filter_valid_completed_bars

        raw_ni = data_adapter.bars(_ROOT, "KQ.i@SHFE.ni", "5m", limit=1500, contract_id="tianqin:KQ.i@SHFE.ni")
        bars_ni = _filter_valid_completed_bars(raw_ni["bars"], keep_metadata=True)[-500:]
        times_ni = np.array([int(b["time"]) for b in bars_ni], dtype=np.int64)
        idx_arr = np.where(times_ni == 1795775700)[0]
        if len(idx_arr) == 1:
            j_ni = int(idx_arr[0])
            o = np.array([float(b["open"]) for b in bars_ni])
            h = np.array([float(b["high"]) for b in bars_ni])
            l = np.array([float(b["low"]) for b in bars_ni])
            c = np.array([float(b["close"]) for b in bars_ni])
            ctx_ni = precompute_forefront_sync_context(o, h, l, c)
            for fm in SYNC_FORMULATIONS:
                res = classify_signal_forefront_sync(ctx_ni, j_ni, 1, "10_20_35", formulation=fm, k_mode="K2_DirReject_075")
                self.assertEqual(res["state_code"], STATE_S4_HARD_DESYNC, msg=f"NI 5m should hit S4 in {fm}")
                self.assertFalse(res["has_goodk"])
                self.assertEqual(res["bucket"], "DESYNC_WEAKK_BAN")
            rs = find_causal_resync_bar(ctx_ni, j_ni, 1, "10_20_35")
            self.assertFalse(rs["resynced"], msg="NI 5m dead-crossed and broke low without resyncing")

        raw_lc = data_adapter.bars(_ROOT, "KQ.i@GFEX.lc", "s60m", limit=4000, contract_id="tianqin:KQ.i@GFEX.lc")
        bars_lc = _filter_valid_completed_bars(raw_lc["bars"], keep_metadata=True)
        times_lc = np.array([int(b["time"]) for b in bars_lc], dtype=np.int64)
        j0_lc = int(np.argmin(np.abs(times_lc - 1761123600)))
        sub_lc = bars_lc[max(0, j0_lc - 300) : j0_lc + 15]
        j_lc = j0_lc - max(0, j0_lc - 300)
        ctx_lc = precompute_forefront_sync_context(
            [float(b["open"]) for b in sub_lc],
            [float(b["high"]) for b in sub_lc],
            [float(b["low"]) for b in sub_lc],
            [float(b["close"]) for b in sub_lc],
        )
        for fm in SYNC_FORMULATIONS:
            res_lc = classify_signal_forefront_sync(ctx_lc, j_lc, 1, "10_20_35", formulation=fm, k_mode="K2_DirReject_075")
            self.assertEqual(res_lc["state_code"], STATE_S1_SYNC_OK, msg=f"S-0584 should be S1_SYNC_OK in {fm}")
            self.assertTrue(res_lc["allow"])


if __name__ == "__main__":
    unittest.main()
