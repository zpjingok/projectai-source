"""Unit & P0 invariance + 17-benchmark verification suite for MA Lego Primitives (`D-59`)."""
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
from quant_lib.entries.s_curve.single_ma_scurve import (  # noqa: E402
    evaluate_bar_scurve,
    scan_single_ma_scurve,
)
from quant_lib.regimes.ma_primitives import (  # noqa: E402
    precompute_ma_primitives_context,
    scan_ma_lego_combo,
)
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc  # noqa: E402
from quant_lib.regimes.ma_primitives.line import scan_ma_line  # noqa: E402
from quant_lib.strategies import ma_lego_arc60_line35_s20  # noqa: E402

_MODULE_FILES = [
    _ROOT / "quant_lib/regimes/ma_primitives/__init__.py",
    _ROOT / "quant_lib/regimes/ma_primitives/line.py",
    _ROOT / "quant_lib/regimes/ma_primitives/arc.py",
    _ROOT / "quant_lib/entries/s_curve/single_ma_scurve.py",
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
_FORBIDDEN_IDENTIFIERS = ("max_gap", "calendar", "weekend", "holiday", "tz_offset")


def _load_bars(symbol: str, tf: str, cid: str | None = None) -> List[Dict[str, Any]]:
    res = data_adapter.bars(_ROOT, symbol, tf, limit=100000, contract_id=cid)
    return list(res["bars"])


def _bars_to_arrays(bars: List[Dict[str, Any]]):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class TestMaPrimitivesAndLego(unittest.TestCase):
    def test_ast_d75_and_docstrings(self) -> None:
        """T1: Pure stdlib+numpy+quant_lib, zero calendar/gap parameters, formula docstrings present."""
        for path in _MODULE_FILES:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            doc = ast.get_docstring(tree) or ""
            self.assertGreater(len(doc), 100, f"Missing formula docstring in {path.name}")
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, _FORBIDDEN_IMPORTS, f"Forbidden import {top} in {path.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, _FORBIDDEN_IMPORTS, f"Forbidden import {top} in {path.name}")
                elif isinstance(node, ast.Name):
                    low = node.id.lower()
                    for bad in _FORBIDDEN_IDENTIFIERS:
                        self.assertNotIn(bad, low, f"Forbidden identifier {node.id} in {path.name}")

    def test_affine_mirror_and_scale_invariance(self) -> None:
        """T2: Exact P' = K - P mirror symmetry and P'' = 2.75 * P scale invariance across p=(5..60)."""
        bars_1 = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        bars_2 = _load_bars("KQ.i@SHFE.ru", "5m", "tianqin:KQ.i@SHFE.ru")[-1200:]
        K = 50000.0
        scale = 2.75
        test_periods = (5, 10, 20, 35, 50, 60)

        for label, bars in (("DCE.p2701_1d", bars_1), ("SHFE.ru_5m", bars_2)):
            o, h, l, c = _bars_to_arrays(bars)
            ctx_orig = precompute_ma_primitives_context(o, h, l, c, periods=test_periods)
            ctx_mir = precompute_ma_primitives_context(K - o, K - l, K - h, K - c, periods=test_periods)
            ctx_scl = precompute_ma_primitives_context(o * scale, h * scale, l * scale, c * scale, periods=test_periods)

            for p in test_periods:
                l_orig = scan_ma_line(ctx_orig, p)
                l_mir = scan_ma_line(ctx_mir, p)
                l_scl = scan_ma_line(ctx_scl, p)
                self.assertEqual(int(np.sum(l_orig["line_up"] != l_mir["line_dn"])), 0, f"{label} p={p} line up/dn mirror")
                self.assertEqual(int(np.sum(l_orig["line_dn"] != l_mir["line_up"])), 0, f"{label} p={p} line dn/up mirror")
                self.assertEqual(int(np.sum(l_orig["line_up"] != l_scl["line_up"])), 0, f"{label} p={p} line scale up")
                self.assertEqual(int(np.sum(l_orig["line_dn"] != l_scl["line_dn"])), 0, f"{label} p={p} line scale dn")

                a_orig = scan_ma_arc(ctx_orig, p)
                a_mir = scan_ma_arc(ctx_mir, p)
                a_scl = scan_ma_arc(ctx_scl, p)
                for k_up, k_dn in (
                    ("arc_up", "arc_dn"),
                    ("rev_arc_up", "rev_arc_dn"),
                    ("arc_to_line_up", "arc_to_line_dn"),
                ):
                    self.assertEqual(int(np.sum(a_orig[k_up] != a_mir[k_dn])), 0, f"{label} p={p} {k_up} mirror")
                    self.assertEqual(int(np.sum(a_orig[k_dn] != a_mir[k_up])), 0, f"{label} p={p} {k_dn} mirror")
                    self.assertEqual(int(np.sum(a_orig[k_up] != a_scl[k_up])), 0, f"{label} p={p} {k_up} scale")
                    self.assertEqual(int(np.sum(a_orig[k_dn] != a_scl[k_dn])), 0, f"{label} p={p} {k_dn} scale")

                s_orig = scan_single_ma_scurve(ctx_orig, p, dedup_same_valley=True)
                s_mir = scan_single_ma_scurve(ctx_mir, p, dedup_same_valley=True)
                s_scl = scan_single_ma_scurve(ctx_scl, p, dedup_same_valley=True)
                self.assertEqual(len(s_orig), len(s_mir), f"{label} p={p} scurve mirror count")
                self.assertEqual(len(s_orig), len(s_scl), f"{label} p={p} scurve scale count")
                for ev_o, ev_s in zip(s_orig, s_scl):
                    self.assertEqual((ev_o["j"], ev_o["side"], ev_o["subtype"]), (ev_s["j"], ev_s["side"], ev_s["subtype"]))
                    self.assertLess(abs(ev_o["sl_price"] * scale - ev_s["sl_price"]), 1e-6)
                mir_map = {(ev["j"], ev["side"]): ev for ev in s_mir}
                for ev_o in s_orig:
                    ev_m = mir_map.get((ev_o["j"], -ev_o["side"]))
                    self.assertIsNotNone(ev_m, f"{label} p={p} missing mirror event {ev_o}")
                    self.assertEqual(ev_o["subtype"], ev_m["subtype"])
                    self.assertLess(abs((K - ev_o["sl_price"]) - ev_m["sl_price"]), 1e-6)

    def test_strict_causal_truncation(self) -> None:
        """T3: Zero lookahead across 6 prefix cut points on p=(5, 10, 20, 35, 60)."""
        bars = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        o, h, l, c = _bars_to_arrays(bars)
        n = len(c)
        test_periods = (5, 10, 20, 35, 60)
        ctx_full = precompute_ma_primitives_context(o, h, l, c, periods=test_periods)
        cuts = [max(75, int(n * frac)) for frac in (0.45, 0.55, 0.65, 0.75, 0.85, 0.95)]

        for cut in cuts:
            ctx_cut = precompute_ma_primitives_context(o[:cut], h[:cut], l[:cut], c[:cut], periods=test_periods)
            for p in test_periods:
                lf, lc = scan_ma_line(ctx_full, p), scan_ma_line(ctx_cut, p)
                self.assertEqual(int(np.sum(lf["line_up"][:cut] != lc["line_up"])), 0)
                self.assertEqual(int(np.sum(lf["line_dn"][:cut] != lc["line_dn"])), 0)
                af, ac = scan_ma_arc(ctx_full, p), scan_ma_arc(ctx_cut, p)
                for k in ("arc_up", "arc_dn", "rev_arc_up", "rev_arc_dn", "arc_to_line_up", "arc_to_line_dn"):
                    self.assertEqual(int(np.sum(af[k][:cut] != ac[k])), 0)
                sf = [ev for ev in scan_single_ma_scurve(ctx_full, p) if ev["j"] < cut]
                sc = scan_single_ma_scurve(ctx_cut, p)
                self.assertEqual([(e["j"], e["side"], e["subtype"]) for e in sf], [(e["j"], e["side"], e["subtype"]) for e in sc])

    def test_16_scurve_benchmark_recall(self) -> None:
        """T4: Single-MA S-curve Lego recalls 16/16 STR-V2-0012 samples across MA5/10/20/60."""
        v2_dir = next((_ROOT / "strategy-research-v2").glob("STR-V2-0012*"))
        sdir = v2_dir / "系统记录/samples"
        targets = [
            ("S-0607", 5, "SHALLOW_S"),
            ("S-0728", 5, "SHALLOW_S"),
            ("S-0585", 5, "SHALLOW_S"),
            ("S-0005", 5, "SHALLOW_S"),
            ("S-0584", 10, "SHALLOW_S"),
            ("S-0628", 10, "SHALLOW_S"),
            ("S-0388", 10, "DEEP_S"),
            ("S-0060", 10, "SHALLOW_S"),
            ("S-0659", 10, "DEEP_S"),
            ("S-0675", 10, "DEEP_S"),
            ("S-0676", 10, "DEEP_S"),
            ("S-0686", 10, "DEEP_S"),
            ("S-0476", 10, "DEEP_S"),
            ("S-0086", 20, "SHALLOW_S"),
            ("S-0687", 20, "DEEP_S"),
            ("S-0604", 60, "DEEP_S"),
        ]
        recalled = 0
        for sid, p, expected_sub in targets:
            sp = next(sdir.rglob(f"*{sid}*.json"))
            d = json.loads(sp.read_text(encoding="utf-8"))
            cid = d["contract_id"]
            sym = cid.split(":", 1)[1] if ":" in cid else cid
            bars = _load_bars(sym, d["timeframe"], cid)
            o, h, l, c = _bars_to_arrays(bars)
            t = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            ctx = precompute_ma_primitives_context(o, h, l, c, periods=(p,))
            side = 1 if d["direction"] == "long" else -1
            seg_p = [ms for ms in (d.get("ma_segments") or []) if ms.get("period") == p]
            anc_ts = d.get("main_judgment_time") or d.get("entry_time") or seg_p[0]["end_time"]
            j_ref = int(np.argmin(np.abs(t - anc_ts)))
            win = 6 if p >= 35 else 4

            hits = []
            for jj in range(max(p + 6, j_ref - win), min(len(c), j_ref + 3)):
                ev = evaluate_bar_scurve(ctx, p, jj, side)
                if ev is not None:
                    hits.append(ev)
            self.assertGreater(len(hits), 0, f"Missed {sid} MA{p} near j_ref={j_ref}")
            recalled += 1
            self.assertIn(expected_sub, [x["subtype"] for x in hits], f"Unexpected subtype for {sid}: {hits}")

        self.assertEqual(recalled, 16)

    def test_s0732_cascade_dome_and_lego_combos(self) -> None:
        """T5: S-0732 4-arc cascade dome ordering + S-0732/S-0728 Lego composition + ratio guard + 60-35-20 recipe."""
        bars_732 = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        o7, h7, l7, c7 = _bars_to_arrays(bars_732)
        t7 = np.array([int(b["time"]) for b in bars_732], dtype=np.int64)
        ctx7 = precompute_ma_primitives_context(o7, h7, l7, c7, periods=(5, 10, 20, 35, 50, 60))

        first_rev = []
        for p in (20, 35, 50, 60):
            ar = scan_ma_arc(ctx7, p)
            rev_idx = np.where(ar["rev_arc_dn"] & (t7 >= 1787000000))[0]
            a2l_idx = np.where(ar["arc_to_line_dn"] & (t7 >= 1787000000))[0]
            self.assertGreaterEqual(len(rev_idx), 5, f"S-0732 MA{p} rev_arc_dn count too low")
            self.assertGreaterEqual(len(a2l_idx), 10, f"S-0732 MA{p} arc_to_line_dn count too low")
            first_rev.append(int(rev_idx[0]))
        self.assertLessEqual(first_rev[0], first_rev[1])
        self.assertLessEqual(first_rev[1], first_rev[2])
        self.assertLessEqual(first_rev[2], first_rev[3])

        # S-0732 downstream combo: MA35(arc_or_line) + MA20(line_dn) + MA10(short S-curve)
        combo_732 = scan_ma_lego_combo(
            ctx7,
            bg_p=35,
            bg_mode="arc_or_line",
            carry_p=20,
            carry_mode="line",
            entry_p=10,
            side=-1,
        )
        oct_hits = [ev for ev in combo_732 if 175 <= ev["j"] <= 190]
        self.assertGreater(len(oct_hits), 0, "Expected MA35(arc/line)+MA20(line)+MA10(S) hit in Oct 2026 on S-0732")

        # S-0728 combo: MA35(arc_or_line) + MA10(line_up) + MA5(long S-curve)
        bars_728 = _load_bars("DCE.p2701", "5m", "tianqin:DCE.p2701")
        o8, h8, l8, c8 = _bars_to_arrays(bars_728)
        ctx8 = precompute_ma_primitives_context(o8, h8, l8, c8, periods=(5, 10, 35))
        combo_728 = scan_ma_lego_combo(
            ctx8,
            bg_p=35,
            bg_mode="arc_or_line",
            carry_p=10,
            carry_mode="line",
            entry_p=5,
            side=1,
        )
        launch_hits = [ev for ev in combo_728 if 9914 <= ev["j"] <= 9920]
        self.assertGreater(len(launch_hits), 0, "Expected MA35(arc/line)+MA10(line)+MA5(S) hit on S-0728")

        # Ratio guard rejects 12x period mismatch (60 -> 5)
        with self.assertRaises(ValueError):
            scan_ma_lego_combo(ctx7, bg_p=60, carry_p=None, entry_p=5, enforce_ratio_guard=True)

        # Thin recipe MA60(arc->line) + MA35(line) + MA20(S) executes cleanly on real bars
        recipe_hits = ma_lego_arc60_line35_s20.ENTRY_FN("DCE.p2701", "1d", bars_732)
        self.assertIsInstance(recipe_hits, list)

    def test_s0734_ma10_arc_to_line_plus_ma5_scurve(self) -> None:
        """T6: S-0734 KQ.i@DCE.p 2d validates non-refreshing MA10 arc_to_line + deduped MA5 S-curve."""
        bars_734 = _load_bars("KQ.i@DCE.p", "2d", "tianqin:KQ.i@DCE.p")
        o, h, l, c = _bars_to_arrays(bars_734)
        ctx = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35))

        ar10 = scan_ma_arc(ctx, 10)
        for idx in range(1048, 1052):
            self.assertTrue(bool(ar10["rev_arc_up"][idx]), f"MA10 rev_arc_up expected True at {idx}")
        for idx in range(1053, 1065):
            self.assertFalse(bool(ar10["rev_arc_up"][idx]), f"MA10 rev_arc_up should not refresh at {idx}")
            self.assertTrue(bool(ar10["arc_to_line_up"][idx]), f"MA10 arc_to_line_up expected True at {idx}")
        self.assertEqual(int(ar10["bars_since_rev_up"][1057]), 8)
        self.assertFalse(bool(ar10["arc_to_line_up"][1065]))

        s5 = [ev for ev in scan_single_ma_scurve(ctx, 5, side=1, dedup_same_valley=True) if 1045 <= ev["j"] <= 1064]
        self.assertEqual(len(s5), 1, f"Expected single deduped MA5 S-curve event, got {s5}")
        self.assertEqual(s5[0]["j"], 1057)
        self.assertEqual(s5[0]["subtype"], "DEEP_S")
        self.assertAlmostEqual(s5[0]["rho_v"], -0.397, places=3)

        combo_734 = scan_ma_lego_combo(
            ctx,
            bg_p=None,
            bg_mode="none",
            carry_p=10,
            carry_mode="arc_to_line",
            entry_p=5,
            side=1,
        )
        hits = [ev for ev in combo_734 if 1045 <= ev["j"] <= 1064]
        self.assertEqual([ev["j"] for ev in hits], [1057])


if __name__ == "__main__":
    unittest.main()
