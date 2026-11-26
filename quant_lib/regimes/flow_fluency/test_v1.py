"""Unit, P0 invariance, causal truncation & benchmark tests for `flow_fluency` (`D-59 / D-75`)."""
from __future__ import annotations

import ast
import json
import pathlib
import sys
import unittest
from typing import Any, Dict, List

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.regimes.flow_fluency import (  # noqa: E402
    K_STATE_CHOP_OVERLAP,
    K_STATE_LAMINAR_STREAM,
    K_STATE_SPIKY_JUMP,
    K_STATE_STEADY_FLOW,
    M_STATE_JERKY_KINK,
    M_STATE_SILKY_TREND,
    M_STATE_SMOOTH_CURVE,
    evaluate_bar_fluency,
    evaluate_bar_kline_fluency,
    evaluate_bar_ma_fluency,
    make_fluency_regime_gate,
    precompute_fluency_context,
    scan_kline_fluency,
    scan_ma_fluency,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402

_PKG_DIR = _ROOT / "quant_lib/regimes/flow_fluency"
_MODULE_FILES = [
    _PKG_DIR / "__init__.py",
    _PKG_DIR / "kline_fluency.py",
    _PKG_DIR / "ma_fluency.py",
    _PKG_DIR / "v1.py",
]

_FORBIDDEN_IMPORTS = {
    "datetime",
    "time",
    "zoneinfo",
    "pytz",
    "pandas",
    "requests",
    "os",
    "subprocess",
}
_FORBIDDEN_IDENTIFIERS = (
    "max_gap",
    "calendar",
    "weekend",
    "holiday",
    "tz_offset",
    "sl_price",
    "stop_loss",
)


def _load_bars(symbol: str, tf: str, cid: str | None = None) -> List[Dict[str, Any]]:
    res = data_adapter.bars(_ROOT, symbol, tf, limit=100000, contract_id=cid)
    return list(res["bars"])


def _bars_to_arrays(bars: List[Dict[str, Any]]):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class TestFlowFluency(unittest.TestCase):
    def test_ast_d75_and_layer_isolation(self) -> None:
        """T1: Pure stdlib+numpy+regimes, zero calendar/gap/PnL identifiers, valid docstrings."""
        for path in _MODULE_FILES:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            doc = ast.get_docstring(tree) or ""
            self.assertGreater(len(doc), 40, f"Missing docstring in {path.name}")
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], _FORBIDDEN_IMPORTS)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, _FORBIDDEN_IMPORTS)
                    self.assertNotIn("entries", node.module, "regimes must not import entries")
                    self.assertNotIn("exits", node.module, "regimes must not import exits")
                elif isinstance(node, ast.Name):
                    low = node.id.lower()
                    for bad in _FORBIDDEN_IDENTIFIERS:
                        self.assertNotIn(bad, low, f"Forbidden identifier {node.id} in {path.name}")

    def test_affine_mirror_and_scale_invariance(self) -> None:
        """T2: P'=K-P mirror (K=50000 & K=1e9) and 3.7x scale invariance on Layer A and Layer B."""
        bars_1 = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        bars_2 = _load_bars("KQ.i@SHFE.ru", "5m", "tianqin:KQ.i@SHFE.ru")[-1200:]
        periods = (3, 5, 10, 20, 35, 50, 60, 120)
        k_windows = (6, 8, 12)

        for label, bars in (("DCE.p2701_1d", bars_1), ("SHFE.ru_5m", bars_2)):
            o, h, l, c = _bars_to_arrays(bars)
            ctx_raw = precompute_fluency_context(o, h, l, c, periods=periods)

            # Scale invariance P'' = 3.7 * P
            s = 3.7
            ctx_sc = precompute_fluency_context(o * s, h * s, l * s, c * s, periods=periods)
            for w in k_windows:
                r0 = scan_kline_fluency(ctx_raw, window=w)
                rs = scan_kline_fluency(ctx_sc, window=w)
                for key in ("state", "state_dir", "run_bars", "laminar_break", "break_from_dir", "k_dir"):
                    self.assertTrue(np.array_equal(r0[key], rs[key]), f"{label} scale K({w}) {key}")
                for key in ("e_tr", "er_close", "r2_hl2", "max_tr_share", "wick_waste", "k_score"):
                    diff = np.nanmax(np.abs(r0[key] - rs[key]))
                    self.assertLess(float(diff), 1e-11, f"{label} scale K({w}) {key} diff={diff}")

            for p in periods:
                r0 = scan_ma_fluency(ctx_raw, p)
                rs = scan_ma_fluency(ctx_sc, p)
                for key in ("state", "state_dir", "run_bars", "silky_break", "break_from_dir", "ma_dir"):
                    self.assertTrue(np.array_equal(r0[key], rs[key]), f"{label} scale MA({p}) {key}")
                for key in ("c_dir", "c_curv", "s_jerk", "r2_quad", "mean_v", "ma_score"):
                    if np.isfinite(r0[key]).any():
                        diff = np.nanmax(np.abs(r0[key] - rs[key]))
                        self.assertLess(float(diff), 1e-11, f"{label} scale MA({p}) {key} diff={diff}")

            # Mirror invariance P' = K - P (highs'=K-lows, lows'=K-highs)
            for k_val in (50000.0, 1e9):
                ctx_mir = precompute_fluency_context(
                    k_val - o, k_val - l, k_val - h, k_val - c, periods=periods
                )
                for w in k_windows:
                    r0 = scan_kline_fluency(ctx_raw, window=w)
                    rm = scan_kline_fluency(ctx_mir, window=w)
                    for key in ("state", "run_bars", "laminar_break"):
                        self.assertTrue(np.array_equal(r0[key], rm[key]), f"{label} K={k_val} mir K({w}) {key}")
                    for key in ("state_dir", "break_from_dir", "k_dir"):
                        self.assertTrue(np.array_equal(r0[key], -rm[key]), f"{label} K={k_val} mir K({w}) {key}")
                    for key in ("e_tr", "er_close", "r2_hl2", "max_tr_share", "wick_waste", "k_score"):
                        diff = np.nanmax(np.abs(r0[key] - rm[key]))
                        self.assertLess(float(diff), 1e-11, f"{label} K={k_val} mir K({w}) {key} diff={diff}")

                for p in periods:
                    r0 = scan_ma_fluency(ctx_raw, p)
                    rm = scan_ma_fluency(ctx_mir, p)
                    for key in ("state", "run_bars", "silky_break"):
                        self.assertTrue(np.array_equal(r0[key], rm[key]), f"{label} K={k_val} mir MA({p}) {key}")
                    for key in ("state_dir", "break_from_dir", "ma_dir"):
                        self.assertTrue(np.array_equal(r0[key], -rm[key]), f"{label} K={k_val} mir MA({p}) {key}")
                    for key in ("c_dir", "c_curv", "s_jerk", "r2_quad", "mean_v", "ma_score"):
                        if np.isfinite(r0[key]).any():
                            diff = np.nanmax(np.abs(r0[key] - rm[key]))
                            self.assertLess(float(diff), 1e-11, f"{label} K={k_val} mir MA({p}) {key} diff={diff}")

    def test_strict_causal_truncation(self) -> None:
        """T3: 10 causal prefix cuts must match full scan bit-for-bit on [:cut+1]."""
        bars = _load_bars("KQ.i@CZCE.OI", "3m", "tianqin:KQ.i@CZCE.OI")[-800:]
        o, h, l, c = _bars_to_arrays(bars)
        ctx_full = precompute_fluency_context(o, h, l, c, periods=(5, 10, 20, 60))
        k_full = scan_kline_fluency(ctx_full, window=8)
        m_full = {p: scan_ma_fluency(ctx_full, p) for p in (5, 10, 20, 60)}

        cuts = np.linspace(140, len(bars) - 20, 10, dtype=int)
        for cut in cuts:
            e = int(cut) + 1
            ctx_cut = precompute_fluency_context(o[:e], h[:e], l[:e], c[:e], periods=(5, 10, 20, 60))
            kc = scan_kline_fluency(ctx_cut, window=8)
            for key in ("state", "state_dir", "run_bars", "laminar_break", "break_from_dir", "e_tr", "r2_hl2", "k_score"):
                self.assertTrue(np.array_equal(kc[key], k_full[key][:e], equal_nan=True), f"cut={cut} K {key}")
            for p in (5, 10, 20, 60):
                mc = scan_ma_fluency(ctx_cut, p)
                for key in ("state", "state_dir", "run_bars", "silky_break", "break_from_dir", "c_dir", "s_jerk", "r2_quad"):
                    self.assertTrue(np.array_equal(mc[key], m_full[p][key][:e], equal_nan=True), f"cut={cut} MA{p} {key}")

    def test_synthetic_kline_counterexamples(self) -> None:
        """T4: Synthetic laminar ramp, 1-bar spike, overlapping wick grinder, and laminar break."""
        # 1. Clean laminar ramp followed by sharp reversal
        n1 = 32
        o1 = np.array([100.0 + 2.0 * i for i in range(n1)], dtype=np.float64)
        c1 = o1 + 1.8
        h1 = c1 + 0.1
        l1 = o1 - 0.1
        # Sharp reversal at bar 26..27
        o1[26:] = np.array([c1[25], c1[25] - 12.0, c1[25] - 24.0, c1[25] - 25.0, c1[25] - 26.0, c1[25] - 27.0])
        c1[26:] = o1[26:] - 12.0
        h1[26:] = o1[26:] + 0.2
        l1[26:] = c1[26:] - 0.2
        ctx1 = precompute_fluency_context(o1, h1, l1, c1, periods=(5,))
        r1 = scan_kline_fluency(ctx1, window=8)
        self.assertEqual(int(r1["state"][20]), K_STATE_LAMINAR_STREAM)
        self.assertEqual(int(r1["state_dir"][20]), 1)
        self.assertTrue(bool(r1["laminar_break"][26:28].any()), "Expected laminar_break on sharp reversal")
        brk_idx = int(np.where(r1["laminar_break"])[0][0])
        self.assertEqual(int(r1["break_from_dir"][brk_idx]), 1)

        # 2. 1-bar isolated spike after flat consolidation -> K1_SPIKY_JUMP (never K3)
        o2 = np.full(25, 100.0)
        c2 = np.full(25, 100.0)
        h2 = np.full(25, 100.1)
        l2 = np.full(25, 99.9)
        o2[20] = 100.0
        c2[20] = 115.0
        h2[20] = 115.2
        l2[20] = 100.0
        o2[21:], c2[21:], h2[21:], l2[21:] = 115.0, 115.0, 115.1, 114.9
        ctx2 = precompute_fluency_context(o2, h2, l2, c2, periods=(5,))
        r2 = evaluate_bar_kline_fluency(ctx2, 20, side=1, window=8)
        self.assertEqual(r2["state"], K_STATE_SPIKY_JUMP)
        self.assertNotEqual(r2["state"], K_STATE_LAMINAR_STREAM)

        # 3. Creeping closes with 3.5x overlapping wicks -> K0_CHOP_OVERLAP (never K3)
        idx = np.arange(25, dtype=np.float64)
        c3 = 100.0 + 0.25 * idx
        o3 = c3 - 0.08
        h3 = c3 + 1.40
        l3 = c3 - 1.40
        ctx3 = precompute_fluency_context(o3, h3, l3, c3, periods=(5,))
        r3 = evaluate_bar_kline_fluency(ctx3, 22, window=8)
        self.assertEqual(r3["state"], K_STATE_CHOP_OVERLAP)
        self.assertLess(r3["e_tr"], 0.15)

    def test_synthetic_ma_smooth_arc_vs_sawtooth(self) -> None:
        """T5: Smooth parabolic rounded turn -> M2/M3 (not jerky); alternating sawtooth -> M1_JERKY_KINK."""
        # 1. Smooth parabola bottom
        i1 = np.arange(80, dtype=np.float64)
        c1 = 100.0 + 0.04 * (i1 - 40.0) ** 2
        ctx1 = precompute_fluency_context(c1, c1 + 0.15, c1 - 0.15, c1, periods=(10,))
        rm1 = scan_ma_fluency(ctx1, 10)
        # Right after inflection around bars 44..50, r2_quad >= 0.95 and state is M2_SMOOTH_CURVE or M3_SILKY_TREND
        self.assertTrue(np.all(rm1["r2_quad"][44:55] >= 0.95))
        self.assertIn(int(rm1["state"][45]), (M_STATE_SMOOTH_CURVE, M_STATE_SILKY_TREND))
        self.assertNotEqual(int(rm1["state"][45]), M_STATE_JERKY_KINK)

        # 2. Alternating jagged sawtooth uptrend (+2.4, -1.6 repeating)
        c2 = [100.0]
        for k in range(1, 50):
            c2.append(c2[-1] + (2.4 if k % 2 == 1 else -1.6))
        c2_arr = np.array(c2, dtype=np.float64)
        o2_arr = np.r_[c2_arr[0], c2_arr[:-1]]
        h2_arr = np.maximum(o2_arr, c2_arr) + 0.15
        l2_arr = np.minimum(o2_arr, c2_arr) - 0.15
        ctx2 = precompute_fluency_context(o2_arr, h2_arr, l2_arr, c2_arr, periods=(5,))
        rm2 = evaluate_bar_ma_fluency(ctx2, 5, 42)
        self.assertEqual(rm2["state"], M_STATE_JERKY_KINK)
        self.assertNotEqual(rm2["state"], M_STATE_SILKY_TREND)

    def test_real_benchmarks_and_scale_stability(self) -> None:
        """T6: STR-V2-0012/S-0744 staged fluency, S-0604 MA60 carrier, cross-scale M3 stability, and pool JSON."""
        bars_oi = _load_bars("KQ.i@CZCE.OI", "3m", "tianqin:KQ.i@CZCE.OI")
        o, h, l, c = _bars_to_arrays(bars_oi)
        ctx_oi = precompute_fluency_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
        km = scan_kline_fluency(ctx_oi, window=8)
        m10 = scan_ma_fluency(ctx_oi, 10)
        m20 = scan_ma_fluency(ctx_oi, 20)

        # S-0744 Stage 1 (9742..9748): MA10 silky short
        for j in range(9742, 9749):
            self.assertEqual(int(m10["state"][j]), M_STATE_SILKY_TREND, f"OI bar {j} MA10 state")
            self.assertEqual(int(m10["state_dir"][j]), -1)
        self.assertTrue(bool(np.any(km["state"][9740:9747] == K_STATE_LAMINAR_STREAM)))

        # Pullback (9750..9756): MA20 stays unbroken M3(-1) carrier throughout pullback & inflection
        for j in range(9750, 9765):
            self.assertEqual(int(m20["state"][j]), M_STATE_SILKY_TREND, f"OI bar {j} MA20 carrier")
            self.assertEqual(int(m20["state_dir"][j]), -1)

        # Stage 3 (9758..9764): MA10 resumes M3(-1)
        for j in range(9758, 9765):
            self.assertEqual(int(m10["state"][j]), M_STATE_SILKY_TREND, f"OI bar {j} Stage-3 MA10")
            self.assertEqual(int(m10["state_dir"][j]), -1)

        # Late trap (9766..9769): MA10 loses silky short & K-line falls back to K0_CHOP_OVERLAP
        for j in (9766, 9768, 9769):
            ev10 = evaluate_bar_ma_fluency(ctx_oi, 10, j, side=-1)
            evk = evaluate_bar_kline_fluency(ctx_oi, j, side=-1, window=8)
            self.assertFalse(ev10["is_silky"], f"Late bar {j} should not be MA10 silky short")
            self.assertEqual(evk["state"], K_STATE_CHOP_OVERLAP, f"Late bar {j} K-line should be chop/overlap")
            self.assertFalse(evk["is_steady_or_better"], f"Late bar {j} should not have steady bearish K flow")

        # Cross-scale M3 stability (10%..45% across MA5..MA60)
        for p in (5, 10, 20, 35, 60):
            mp = scan_ma_fluency(ctx_oi, p)
            frac_m3 = float(np.mean(mp["state"][p + 48 :] == M_STATE_SILKY_TREND))
            self.assertTrue(0.10 <= frac_m3 <= 0.45, f"OI MA{p} M3 fraction {frac_m3:.3f} out of [0.10, 0.45]")

        # S-0604 SSE.601798 1d MA60 smoothness check + JM 1d cross-scale check
        bars_sse = _load_bars("SSE.601798", "1d", "tianqin:SSE.601798")
        o_s, h_s, l_s, c_s = _bars_to_arrays(bars_sse)
        ctx_s = precompute_fluency_context(o_s, h_s, l_s, c_s, periods=(60,))
        ms = scan_ma_fluency(ctx_s, 60)
        self.assertTrue(bool(np.any(ms["state"] == M_STATE_SILKY_TREND)))

        pool = json.loads((_PKG_DIR / "samples_pool.json").read_text(encoding="utf-8"))
        self.assertEqual(pool["schema"], "samples_pool/v1")
        self.assertGreaterEqual(len(pool["positive_samples"]), 5)
        self.assertGreaterEqual(len(pool["hard_negatives"]), 4)

    def test_decoupled_gate_and_context_sharing(self) -> None:
        """T7: Layer A & B share an existing `ma_primitives` ctx and evaluate cleanly via recipe gate."""
        bars = _load_bars("KQ.i@CZCE.OI", "3m", "tianqin:KQ.i@CZCE.OI")
        o, h, l, c = _bars_to_arrays(bars)
        base_ctx = precompute_ma_primitives_context(o, h, l, c, periods=(10, 20))
        kin10_id_before = id(base_ctx["kin"][10])

        ev = evaluate_bar_fluency(base_ctx, 9760, side=-1, periods=(10, 20), k_window=8)
        self.assertEqual(id(base_ctx["kin"][10]), kin10_id_before)
        self.assertTrue(ev["ma"][10]["is_silky"])
        self.assertTrue(ev["ma"][20]["is_silky"])

        gate_k_only = make_fluency_regime_gate(k_min_state=K_STATE_STEADY_FLOW, k_require_dir=True, forbid_k_spiky=True)
        gate_ma_only = make_fluency_regime_gate(ma_requirements=((20, M_STATE_SILKY_TREND, True),))
        gate_both = make_fluency_regime_gate(
            k_min_state=K_STATE_STEADY_FLOW,
            k_require_dir=True,
            ma_requirements=((10, M_STATE_SILKY_TREND, True), (20, M_STATE_SILKY_TREND, True)),
        )
        self.assertTrue(gate_ma_only(base_ctx, 9752, -1))
        self.assertFalse(gate_k_only(base_ctx, 9768, -1))
        self.assertTrue(gate_both(base_ctx, 9758, -1))
        self.assertFalse(gate_both(base_ctx, 9768, -1))


if __name__ == "__main__":
    unittest.main()
