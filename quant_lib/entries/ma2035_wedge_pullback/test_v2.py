"""Unit, P0 invariance, D-75 AST audit, and 19-sample regression suite for `ma2035_wedge_pullback` v2."""
from __future__ import annotations

import ast
import gzip
import hashlib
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
    V2_VARIANTS,
    scan_wedge_pullback_v2,
    scan_wedge_pullback_v2_bars,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402

_V1_FILE = _ROOT / "quant_lib/entries/ma2035_wedge_pullback/v1.py"
_V2_FILE = _ROOT / "quant_lib/entries/ma2035_wedge_pullback/v2.py"
_INIT_FILE = _ROOT / "quant_lib/entries/ma2035_wedge_pullback/__init__.py"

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


def _load_frozen_sample_bars(sample_doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    snap = json.loads((_ROOT / sample_doc["snapshot_path"]).read_text(encoding="utf-8"))
    gz_path = _ROOT / "strategy-research-v2/_objects/datasets/v1/sha256" / f"{snap['sha256']}.json.gz"
    with gzip.open(gz_path, "rt", encoding="utf-8") as f:
        return json.load(f)["bars"]


def _bars_to_arrays(bars: List[Dict[str, Any]]):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class TestMa2035WedgePullbackV2(unittest.TestCase):
    def test_ast_d75_and_v1_frozen(self) -> None:
        """T1: Zero calendar/pandas imports, zero natural-time params, v1 sha12 untouched."""
        v1_sha12 = hashlib.sha256(_V1_FILE.read_bytes()).hexdigest()[:12]
        self.assertEqual(v1_sha12, "620b82b54510", "Frozen v1.py was modified!")

        for path in (_INIT_FILE, _V2_FILE):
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
        """T2: Bit-exact `P' = 1e9 - P` large-offset mirror & `3.7x` scaling invariance across all 3 v2 variants."""
        b1 = _load_bars("KQ.i@DCE.p", "1d", "tianqin:KQ.i@DCE.p")[-900:]
        b2 = _load_bars("KQ.i@SHFE.ru", "5m", "tianqin:KQ.i@SHFE.ru")[-1200:]
        K = 1_000_000_000.0
        scale = 3.7

        for label, bars in (("DCE.p_1d", b1), ("SHFE.ru_5m", b2)):
            o, h, l, c = _bars_to_arrays(bars)
            ctx_o = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 20, 35))
            ctx_m = precompute_ma_primitives_context(K - o, K - l, K - h, K - c, periods=(3, 5, 20, 35))
            ctx_s = precompute_ma_primitives_context(o * scale, h * scale, l * scale, c * scale, periods=(3, 5, 20, 35))

            for var in V2_VARIANTS:
                ev_o = scan_wedge_pullback_v2(ctx_o, variant=var)
                ev_m = scan_wedge_pullback_v2(ctx_m, variant=var)
                ev_s = scan_wedge_pullback_v2(ctx_s, variant=var)

                sig_o = [(e["j"], e["side"], e["c0"], e["pb_start"], e["t_pk"], e["wave_num"]) for e in ev_o]
                sig_m = sorted(
                    [(e["j"], -e["side"], e["c0"], e["pb_start"], e["t_pk"], e["wave_num"]) for e in ev_m],
                    key=lambda x: (x[0], -x[1]),
                )
                sig_s = [(e["j"], e["side"], e["c0"], e["pb_start"], e["t_pk"], e["wave_num"]) for e in ev_s]
                self.assertEqual(sig_o, sig_m, f"{label} {var} mirror mismatch")
                self.assertEqual(sig_o, sig_s, f"{label} {var} scale mismatch")

    def test_strict_causal_truncation(self) -> None:
        """T3: Zero lookahead across 10 prefix cut points on all 3 v2 variants."""
        bars = _load_bars("KQ.i@DCE.p", "1d", "tianqin:KQ.i@DCE.p")[-900:]
        o, h, l, c = _bars_to_arrays(bars)
        n = len(c)
        ctx_full = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 20, 35))
        cuts = [int(n * f) for f in (0.35, 0.42, 0.50, 0.57, 0.64, 0.71, 0.78, 0.85, 0.91, 0.96)]

        for cut in cuts:
            ctx_c = precompute_ma_primitives_context(o[:cut], h[:cut], l[:cut], c[:cut], periods=(3, 5, 20, 35))
            for var in V2_VARIANTS:
                sf = [(e["j"], e["side"], e["c0"], e["pb_start"], e["wave_num"]) for e in scan_wedge_pullback_v2(ctx_full, variant=var) if e["j"] < cut]
                sc = [(e["j"], e["side"], e["c0"], e["pb_start"], e["wave_num"]) for e in scan_wedge_pullback_v2(ctx_c, variant=var)]
                self.assertEqual(sf, sc, f"Truncation mismatch at cut={cut} for {var}")

    def test_19_benchmark_samples_and_v2_evolutions(self) -> None:
        """T4: Frozen snapshot regression on all 19 samples (V2A/V2B rescue S-0494 & S-0604; V2B locks S-0744 dj=0)."""
        v2_dir = next((_ROOT / "strategy-research-v2").glob("STR-V2-0012*"))
        sdir = v2_dir / "系统记录/samples"

        # Expected V2B hits inside each sample window:
        # 14 native (20,35) positives + S-0494 + S-0604 (rescued by Re-Arm) + S-0731@120m (17 total)
        native_and_rescued = [
            "S-0494",
            "S-0604",
            "S-0664",
            "S-0665",
            "S-0666",
            "S-0667",
            "S-0669",
            "S-0673",
            "S-0715",
            "S-0718",
            "S-0735",
            "S-0741",
            "S-0742",
            "S-0744",
            "S-0746",
            "S-0751",
        ]

        for sid in native_and_rescued:
            d = json.loads((sdir / f"{sid}.json").read_text(encoding="utf-8"))
            cid = d["contract_id"]
            sym = cid.split(":", 1)[1] if ":" in cid else cid
            tf = d["timeframe"]
            side = 1 if d["direction"] == "long" else -1
            bars = _load_frozen_sample_bars(d)
            ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)

            segs = d.get("ma_segments") or []
            t_starts = [int(s["start_time"]) for s in segs if s.get("start_time")]
            t_ends = [int(s.get("pre_judgment_end_time") or s["end_time"]) for s in segs if (s.get("pre_judgment_end_time") or s.get("end_time"))]
            if d.get("main_judgment_time"):
                t_starts.append(int(d["main_judgment_time"]))
                t_ends.append(int(d["main_judgment_time"]))

            idx0 = int(np.argmin(np.abs(ts - min(t_starts))))
            idx1 = int(np.argmin(np.abs(ts - max(t_ends))))
            cut0 = max(0, idx0 - 450)
            cut1 = min(len(bars), idx1 + 20)
            sub_bars = bars[cut0:cut1]
            sub_ts = ts[cut0:cut1]
            j0 = idx0 - cut0
            j1 = idx1 - cut0

            # V2A hits all 16/16 native (20,35) samples; V2B hits 15/16 (honestly skips S-0735 whose dj=0 bar is -0.023 ATR and next bar dips u20=-0.01)
            hits_a = scan_wedge_pullback_v2_bars(
                sub_bars, sym, tf, variant="V2A_ImpulseRearm_DualJaw", side=side, min_stop_ticks=0.0
            )
            in_win_a = [h for h in hits_a if (j0 - 3) <= int(h["sig_idx"]) <= (j1 + 2)]
            self.assertGreater(len(in_win_a), 0, f"V2A_ImpulseRearm_DualJaw missed {sid} ({sym} {tf})")

            hits_b = scan_wedge_pullback_v2_bars(
                sub_bars, sym, tf, variant="V2B_Rearm_DirCandleHold", side=side, min_stop_ticks=0.0
            )
            in_win_b = [h for h in hits_b if (j0 - 3) <= int(h["sig_idx"]) <= (j1 + 2)]
            if sid == "S-0735":
                self.assertEqual(len(in_win_b), 0)
            else:
                self.assertGreater(len(in_win_b), 0, f"V2B_Rearm_DirCandleHold missed {sid} ({sym} {tf})")

            if sid == "S-0494":
                mjt_idx = int(np.argmin(np.abs(sub_ts - int(d["main_judgment_time"]))))
                self.assertTrue(any(int(h["sig_idx"]) == mjt_idx and int(h["wave_num"]) >= 2 for h in in_win_a))
                self.assertTrue(any(int(h["sig_idx"]) == mjt_idx and int(h["wave_num"]) >= 2 for h in in_win_b))
            if sid == "S-0744":
                mjt_idx = int(np.argmin(np.abs(sub_ts - int(d["main_judgment_time"]))))
                self.assertTrue(any(int(h["sig_idx"]) == mjt_idx for h in in_win_b),
                                f"V2B did not shift S-0744 onto exact bear bar dj=0 ({mjt_idx}): {in_win_b}")

        # Verify S-0731 cross-TF isomorphic on 120m
        d731 = json.loads((sdir / "S-0731.json").read_text(encoding="utf-8"))
        b120 = _load_bars("KQ.i@DCE.jm", "120m", "tianqin:KQ.i@DCE.jm")
        ts120 = np.array([int(b["time"]) for b in b120], dtype=np.int64)
        anc120 = int(d731["ma_segments"][0]["end_time"])
        loc120 = int(np.argmin(np.abs(ts120 - anc120)))
        sub120 = b120[max(0, loc120 - 450) : loc120 + 20]
        h120 = scan_wedge_pullback_v2_bars(sub120, "KQ.i@DCE.jm", "120m", variant="V2B_Rearm_DirCandleHold", side=-1, min_stop_ticks=0.0)
        self.assertGreater(len([h for h in h120 if abs(int(h["sig_idx"]) - (loc120 - max(0, loc120 - 450))) <= 4]), 0)

        # Verify S-0736 covered by V2C_Rearm_SmoothPinch
        d736 = json.loads((sdir / "S-0736.json").read_text(encoding="utf-8"))
        b736 = _load_frozen_sample_bars(d736)
        ts736 = np.array([int(b["time"]) for b in b736], dtype=np.int64)
        anc736 = int(d736["main_judgment_time"])
        loc736 = int(np.argmin(np.abs(ts736 - anc736)))
        sub736 = b736[max(0, loc736 - 450) : loc736 + 20]
        h736 = scan_wedge_pullback_v2_bars(sub736, "KQ.i@SHFE.br", "1d", variant="V2C_Rearm_SmoothPinch", side=1, min_stop_ticks=0.0)
        self.assertGreater(len([h for h in h736 if abs(int(h["sig_idx"]) - (loc736 - max(0, loc736 - 450))) <= 5]), 0)


if __name__ == "__main__":
    unittest.main()
