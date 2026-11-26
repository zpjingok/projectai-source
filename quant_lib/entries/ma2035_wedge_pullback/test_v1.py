"""Unit, P0 invariance, regression, and 14-sample benchmark suite for `ma2035_wedge_pullback`."""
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
from quant_lib.entries.ma2035_wedge_pullback import (  # noqa: E402
    VARIANTS,
    scan_wedge_pullback,
    scan_wedge_pullback_bars,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402

_MODULE_FILES = [
    _ROOT / "quant_lib/entries/ma2035_wedge_pullback/__init__.py",
    _ROOT / "quant_lib/entries/ma2035_wedge_pullback/v1.py",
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


def _load_bars(symbol: str, tf: str, cid: str) -> List[Dict[str, Any]]:
    res = data_adapter.bars(_ROOT, symbol, tf, limit=130000, contract_id=cid)
    out: List[Dict[str, Any]] = []
    for b in res["bars"]:
        t = int(b["time"])
        if not out or t > int(out[-1]["time"]):
            out.append(b)
    return out


def _bars_to_arrays(bars: List[Dict[str, Any]]):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class TestMa2035WedgePullback(unittest.TestCase):
    def test_ast_d75_and_docstrings(self) -> None:
        """T1: Zero calendar/pandas imports, zero natural-time params, formula docstrings present."""
        for path in _MODULE_FILES:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            doc = ast.get_docstring(tree) or ""
            self.assertGreater(len(doc), 100, f"Missing docstring in {path.name}")
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], _FORBIDDEN_IMPORTS)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], _FORBIDDEN_IMPORTS)
                elif isinstance(node, ast.Name):
                    low = node.id.lower()
                    for bad in _FORBIDDEN_IDENTIFIERS:
                        self.assertNotIn(bad, low, f"Forbidden identifier {node.id} in {path.name}")

    def test_affine_mirror_and_scale_invariance(self) -> None:
        """T2: Bit-exact `P' = K - P` mirror & `3.7x` scaling invariance across all 5 variants."""
        b1 = _load_bars("KQ.i@DCE.p", "1d", "tianqin:KQ.i@DCE.p")[-900:]
        b2 = _load_bars("KQ.i@SHFE.ru", "5m", "tianqin:KQ.i@SHFE.ru")[-1200:]
        K = 80000.0
        scale = 3.7

        for label, bars in (("DCE.p_1d", b1), ("SHFE.ru_5m", b2)):
            o, h, l, c = _bars_to_arrays(bars)
            ctx_o = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 20, 35))
            ctx_m = precompute_ma_primitives_context(K - o, K - l, K - h, K - c, periods=(3, 5, 20, 35))
            ctx_s = precompute_ma_primitives_context(o * scale, h * scale, l * scale, c * scale, periods=(3, 5, 20, 35))

            for var in VARIANTS:
                ev_o = scan_wedge_pullback(ctx_o, variant=var)
                ev_m = scan_wedge_pullback(ctx_m, variant=var)
                ev_s = scan_wedge_pullback(ctx_s, variant=var)

                sig_o = [(e["j"], e["side"], e["c0"], e["pb_start"], e["t_pk"]) for e in ev_o]
                sig_m = sorted(
                    [(e["j"], -e["side"], e["c0"], e["pb_start"], e["t_pk"]) for e in ev_m],
                    key=lambda x: (x[0], -x[1]),
                )
                sig_s = [(e["j"], e["side"], e["c0"], e["pb_start"], e["t_pk"]) for e in ev_s]
                self.assertEqual(sig_o, sig_m, f"{label} {var} mirror mismatch")
                self.assertEqual(sig_o, sig_s, f"{label} {var} scale mismatch")

            # Also verify raw bars wrapper stop mirror symmetry
            raw_o = scan_wedge_pullback_bars(bars, "KQ.i@DCE.p", "1d", variant="W2_DualForwardJaw", min_stop_ticks=0.0)
            mir_bars = [
                {"time": b["time"], "open": K - float(b["open"]), "high": K - float(b["low"]), "low": K - float(b["high"]), "close": K - float(b["close"])}
                for b in bars
            ]
            raw_m = scan_wedge_pullback_bars(mir_bars, "KQ.i@DCE.p", "1d", variant="W2_DualForwardJaw", min_stop_ticks=0.0)
            map_m = {(r["sig_idx"], -r["side"]): r for r in raw_m}
            self.assertEqual(len(raw_o), len(raw_m))
            for r in raw_o:
                rm = map_m.get((r["sig_idx"], r["side"]))
                self.assertIsNotNone(rm)
                self.assertAlmostEqual(K - r["sl_price"], rm["sl_price"], places=6)

    def test_strict_causal_truncation(self) -> None:
        """T3: Zero lookahead across 10 prefix cut points on all 5 variants."""
        bars = _load_bars("KQ.i@DCE.p", "1d", "tianqin:KQ.i@DCE.p")[-900:]
        o, h, l, c = _bars_to_arrays(bars)
        n = len(c)
        ctx_full = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 20, 35))
        cuts = [int(n * f) for f in (0.35, 0.42, 0.50, 0.57, 0.64, 0.71, 0.78, 0.85, 0.91, 0.96)]

        for cut in cuts:
            ctx_c = precompute_ma_primitives_context(o[:cut], h[:cut], l[:cut], c[:cut], periods=(3, 5, 20, 35))
            for var in VARIANTS:
                sf = [(e["j"], e["side"], e["c0"], e["pb_start"]) for e in scan_wedge_pullback(ctx_full, variant=var) if e["j"] < cut]
                sc = [(e["j"], e["side"], e["c0"], e["pb_start"]) for e in scan_wedge_pullback(ctx_c, variant=var)]
                self.assertEqual(sf, sc, f"Truncation mismatch at cut={cut} for {var}")

    def test_anti_dropout_and_12_benchmark_recall(self) -> None:
        """T4: Regression guard on SMA3/5 window-dropout false crosses + 12/12 native/isomorphic recall."""
        v2_dir = next((_ROOT / "strategy-research-v2").glob("STR-V2-0012*"))
        sdir = v2_dir / "系统记录/samples"

        # 11 native (MA20, MA35) samples + S-0731 isomorphic on 120m
        targets = [
            ("S-0664", None),
            ("S-0665", None),
            ("S-0666", None),
            ("S-0667", None),
            ("S-0669", None),
            ("S-0673", None),
            ("S-0715", None),
            ("S-0731", "120m"),
            ("S-0735", None),
            ("S-0741", None),
            ("S-0742", None),
            ("S-0744", None),
        ]

        for sid, tf_override in targets:
            d = json.loads((sdir / f"{sid}.json").read_text(encoding="utf-8"))
            cid = d["contract_id"]
            sym = cid.split(":", 1)[1] if ":" in cid else cid
            tf = tf_override or d["timeframe"]
            side = 1 if d["direction"] == "long" else -1
            bars = _load_bars(sym, tf, cid)
            ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)

            st_list = d.get("process_stages", [])
            segs = d.get("ma_segments", [])
            anc_ts = (
                int(d["main_judgment_time"])
                if d.get("main_judgment_time")
                else (int(st_list[0]["box"]["end_time"]) if st_list else max(int(s["end_time"]) for s in segs))
            )
            loc_e = int(np.searchsorted(ts, anc_ts))
            cut0 = max(0, loc_e - 450)
            cut1 = min(len(bars), loc_e + 30)
            sub_bars = bars[cut0:cut1]
            sub_ts = ts[cut0:cut1]
            sub_loc = int(np.searchsorted(sub_ts, anc_ts))

            hits = scan_wedge_pullback_bars(
                sub_bars, sym, tf, variant="W2_DualForwardJaw", side=side, min_stop_ticks=0.0
            )
            near = [h for h in hits if abs(int(h["sig_idx"]) - sub_loc) <= 4]
            self.assertGreater(len(near), 0, f"W2 missed {sid} ({sym} {tf}) near sub_loc={sub_loc}; hits={hits}")

            # Verify anti-dropout regression on S-0664 & S-0667 (skipped early fake cross, hit post-cross turn)
            if sid == "S-0664":
                self.assertEqual(int(near[0]["sig_idx"]) - sub_loc, 1)
            if sid == "S-0667":
                self.assertEqual(int(near[0]["sig_idx"]) - sub_loc, 1)


if __name__ == "__main__":
    unittest.main()
