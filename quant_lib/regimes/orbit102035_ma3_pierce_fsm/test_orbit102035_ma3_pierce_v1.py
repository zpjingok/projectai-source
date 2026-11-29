"""Unit tests for `orbit102035_ma3_pierce_v1.py` (`D-75 / D-78 / D-80`)."""
from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from quant_lib.regimes.orbit102035_ma3_pierce_fsm import (  # noqa: E402
    ALL_OMP_MODES,
    F1_BODY_PIERCE2_SMA5_STALL,
    F2_NONCOLLAPSE_EMA5_TURN,
    F3_TRIPLE_SWEEP_STRICT,
    OMP3_PIERCE_RESUME_CONFIRM,
    OMP_FORMULATIONS,
    REGIME_FN,
    evaluate_bar_orbit102035_ma3_pierce,
    make_orbit102035_ma3_pierce_gate,
    precompute_orbit102035_ma3_pierce_context,
    scan_orbit102035_ma3_pierce_for_side,
)

MOD_PATH = Path(__file__).resolve().parent / "orbit102035_ma3_pierce_v1.py"


class TestOrbit102035Ma3PierceV1(unittest.TestCase):
    def test_ast_purity_zero_forbidden_imports(self) -> None:
        src = MOD_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src)
        forbidden = (
            "entries",
            "exits",
            "strategies",
            "big_ma_background",
            "pandas",
            "datetime",
            "calendar",
            "live_monitor",
        )
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for bad in forbidden:
                        self.assertNotIn(bad, alias.name)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for bad in forbidden:
                    self.assertNotIn(bad, mod)
        for bad_num in ("100", "175", "300"):
            self.assertNotIn(f"compute_sma(c0, {bad_num})", src)

    def test_affine_mirror_and_positive_scale_invariance(self) -> None:
        ds = data_adapter.bars(ROOT, "KQ.i@DCE.p", "1d", limit=600, contract_id="tianqin:KQ.i@DCE.p")
        bars = [b for b in ds["bars"] if b.get("is_complete") is not False]
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)

        base_ctx = precompute_orbit102035_ma3_pierce_context(o, h, l, c, include_ablations=True)

        for k_mirror in (50_000.0, 1_000_000_000.0):
            m_ctx = precompute_orbit102035_ma3_pierce_context(
                k_mirror - o, k_mirror - l, k_mirror - h, k_mirror - c, include_ablations=True
            )
            for mode in ALL_OMP_MODES:
                np.testing.assert_array_equal(
                    base_ctx["by_mode"][mode][1]["state"],
                    m_ctx["by_mode"][mode][-1]["state"],
                )
                np.testing.assert_array_equal(
                    base_ctx["by_mode"][mode][-1]["state"],
                    m_ctx["by_mode"][mode][1]["state"],
                )

        alpha = 3.7
        s_ctx = precompute_orbit102035_ma3_pierce_context(alpha * o, alpha * h, alpha * l, alpha * c, include_ablations=True)
        for mode in ALL_OMP_MODES:
            for sgn in (1, -1):
                np.testing.assert_array_equal(
                    base_ctx["by_mode"][mode][sgn]["state"],
                    s_ctx["by_mode"][mode][sgn]["state"],
                )

    def test_causal_right_truncation_zero_lookahead(self) -> None:
        ds = data_adapter.bars(ROOT, "KQ.i@DCE.p", "1d", limit=500, contract_id="tianqin:KQ.i@DCE.p")
        bars = [b for b in ds["bars"] if b.get("is_complete") is not False]
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)

        full_ctx = precompute_orbit102035_ma3_pierce_context(o, h, l, c, include_ablations=True)
        n = len(c)
        for cut in np.linspace(120, n - 1, 10, dtype=int):
            sub_ctx = precompute_orbit102035_ma3_pierce_context(o[:cut], h[:cut], l[:cut], c[:cut], include_ablations=True)
            for mode in ALL_OMP_MODES:
                for sgn in (1, -1):
                    np.testing.assert_array_equal(
                        full_ctx["by_mode"][mode][sgn]["state"][:cut],
                        sub_ctx["by_mode"][mode][sgn]["state"],
                    )

    def test_dcep_1d_2026_11_17_archetype_and_hard_negatives(self) -> None:
        ds = data_adapter.bars(ROOT, "KQ.i@DCE.p", "1d", limit=3000, contract_id="tianqin:KQ.i@DCE.p")
        bars = [b for b in ds["bars"] if b.get("is_complete") is not False]
        dates = [str(b.get("source_time", ""))[:10] for b in bars]
        j_1117 = dates.index("2026-11-17")

        r_ctx = REGIME_FN("KQ.i@DCE.p", "1d", bars)
        for fm in OMP_FORMULATIONS:
            ev = evaluate_bar_orbit102035_ma3_pierce(r_ctx, j_1117, -1, formulation=fm)
            self.assertEqual(ev["state_code"], OMP3_PIERCE_RESUME_CONFIRM, f"{fm} missed 2026-11-17")
            self.assertTrue(ev["is_pierce_confirm"])
            self.assertEqual(ev["side"], -1)
            # Opposite long side must NEVER trigger on 2026-11-17
            ev_long = evaluate_bar_orbit102035_ma3_pierce(r_ctx, j_1117, 1, formulation=fm)
            self.assertFalse(ev_long["is_pierce_confirm"])

            gate = make_orbit102035_ma3_pierce_gate(fm)
            self.assertTrue(gate({"j": j_1117, "side": -1}, r_ctx))
            self.assertFalse(gate({"j": j_1117, "side": 1}, r_ctx))

        # Check OI 1d 2026-11-25 big-pressure-spike hard negative is blocked by F2 & F3 non-collapse guard
        ds_oi = data_adapter.bars(ROOT, "KQ.i@CZCE.OI", "1d", limit=3000, contract_id="tianqin:KQ.i@CZCE.OI")
        bars_oi = [b for b in ds_oi["bars"] if b.get("is_complete") is not False]
        dates_oi = [str(b.get("source_time", ""))[:10] for b in bars_oi]
        j_oi = dates_oi.index("2026-11-25")
        ctx_oi = REGIME_FN("KQ.i@CZCE.OI", "1d", bars_oi)
        for fm in (F2_NONCOLLAPSE_EMA5_TURN, F3_TRIPLE_SWEEP_STRICT):
            d_oi = scan_orbit102035_ma3_pierce_for_side(ctx_oi, -1, formulation=fm)
            self.assertFalse(bool(d_oi["is_pierce_confirm"][j_oi]), f"{fm} falsely triggered on OI 1d 2026-11-25")


if __name__ == "__main__":
    unittest.main()
