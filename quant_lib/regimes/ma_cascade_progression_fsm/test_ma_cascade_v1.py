"""Unit tests for `ma_cascade_v1.py` (`D-68 / D-75 / D-77 / D-78 / D-80`)."""
from __future__ import annotations

import ast
import datetime as dt
import gzip
import importlib.util
import json
from pathlib import Path
import sys
import unittest

import numpy as np

from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v1 import (
    CASCADE_FORMULATIONS,
    CS3_EARLY_T1_ORBIT_LEAD,
    CS6_T4_SQUAT_FLOOR_RESUME,
    GEN_BOTH,
    GEN_SWEEP_OR_ARC,
    precompute_ma_cascade_context,
    scan_ma_cascade_for_side,
)

ROOT = Path(__file__).absolute().parents[3]
if str(ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(ROOT / "research-ui"))
SAMPLES_DIR = ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"

_spec = importlib.util.spec_from_file_location("data_adapter", ROOT / "research-ui/data_adapter.py")
_da = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(_da)

ALL_13_ORBIT_SAMPLES = (
    "S-0001", "S-0002", "S-0003", "S-0004", "S-0010",
    "S-0405", "S-0506", "S-0694", "S-0698", "S-0709",
    "S-0754", "S-0756", "S-0758",
)


def _load_sample_bars_and_window(sid: str):
    meta = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
    segs = meta.get("ma_segments") or []
    t_min = min((int(s["start_time"]) for s in segs), default=0)
    t_max = max((int(s["end_time"]) for s in segs), default=0)
    bars = None
    snap_rel = meta.get("snapshot_path", "")
    if snap_rel:
        snap_p = ROOT / snap_rel
        if snap_p.exists():
            raw = json.loads(snap_p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "sha256" in raw and "bars" not in raw:
                gz_p = ROOT / f"strategy-research-v2/_objects/datasets/v1/sha256/{raw['sha256']}.json.gz"
                if gz_p.exists():
                    with gzip.open(gz_p, "rt", encoding="utf-8") as fh:
                        raw = json.loads(fh.read())
            cand = raw.get("bars") or []
            if cand and (t_max == 0 or (int(cand[0]["time"]) <= t_min and int(cand[-1]["time"]) >= t_max)):
                bars = cand
    if not bars:
        cid = meta["contract_id"]
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        bars = _da.bars(ROOT, sym, meta["timeframe"], limit=12000, contract_id=cid)["bars"]

    ma20 = next(m for m in segs if int(m.get("period", 0)) == 20)
    ma35 = next(m for m in segs if int(m.get("period", 0)) == 35)
    ev_dir = str(meta.get("evolution_direction", meta.get("direction", "long"))).lower()
    side = 1 if ev_dir in ("up", "long", "bull") else -1
    t0 = max(int(ma20["start_time"]), int(ma35["start_time"]))
    t1 = min(int(ma20["end_time"]), int(ma35["end_time"]))

    times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    i0 = int(np.searchsorted(times, t0, side="left"))
    i1 = int(np.searchsorted(times, t1, side="right")) - 1
    return o, h, l, c, times, side, i0, i1


def _utc_ts(s: str) -> int:
    return int(dt.datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())


class TestMACascadeProgressionV1(unittest.TestCase):
    def test_1_ast_purity_no_calendar_no_entries_no_exits_no_big_ma(self) -> None:
        src = (Path(__file__).parent / "ma_cascade_v1.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        forbidden = ("datetime", "calendar", "pandas", "entries", "exits", "big_ma")
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for bad in forbidden:
                    self.assertNotIn(bad, node.module)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    for bad in forbidden:
                        self.assertNotIn(bad, alias.name)

    def test_2_mirror_scale_and_10cut_causal_invariance(self) -> None:
        o, h, l, c, _, _, _, _ = _load_sample_bars_and_window("S-0756")
        o, h, l, c = o[-550:], h[-550:], l[-550:], c[-550:]
        ctx_pos = precompute_ma_cascade_context(o, h, l, c)

        k_big = 1e9
        ctx_mir = precompute_ma_cascade_context(k_big - o, k_big - l, k_big - h, k_big - c)
        lam = 3.7
        ctx_scl = precompute_ma_cascade_context(lam * o, lam * h, lam * l, lam * c)

        keys = (
            "cascade_state",
            "genesis_kind",
            "is_ordered_cascade",
            "is_early_t1_lead",
            "is_t4_squat_resume",
            "is_fresh_cascade",
            "is_late_exhaust",
        )
        for fm in CASCADE_FORMULATIONS:
            for sd in (1, -1):
                d_pos = scan_ma_cascade_for_side(ctx_pos, sd, formulation=fm)
                d_mir = scan_ma_cascade_for_side(ctx_mir, -sd, formulation=fm)
                d_scl = scan_ma_cascade_for_side(ctx_scl, sd, formulation=fm)
                for key in keys:
                    np.testing.assert_array_equal(d_pos[key], d_mir[key], err_msg=f"Mirror mismatch {fm}/{key}")
                    np.testing.assert_array_equal(d_pos[key], d_scl[key], err_msg=f"Scale mismatch {fm}/{key}")

        cuts = np.linspace(260, len(c) - 10, 10, dtype=int)
        full_f2 = scan_ma_cascade_for_side(ctx_pos, -1, formulation="F2_CrossScale_FluxGradient")
        for cut in cuts:
            ctx_sub = precompute_ma_cascade_context(o[:cut], h[:cut], l[:cut], c[:cut])
            sub_f2 = scan_ma_cascade_for_side(ctx_sub, -1, formulation="F2_CrossScale_FluxGradient")
            for key in keys:
                np.testing.assert_array_equal(full_f2[key][:cut], sub_f2[key], err_msg=f"Causal diff cut={cut} {key}")

    def test_3_all_13_orbit_benchmarks_hit_and_zero_opp_ordered_fp(self) -> None:
        for sid in ALL_13_ORBIT_SAMPLES:
            o, h, l, c, _, side, i0, i1 = _load_sample_bars_and_window(sid)
            cctx = precompute_ma_cascade_context(o, h, l, c)
            for fm in CASCADE_FORMULATIONS:
                d_same = scan_ma_cascade_for_side(cctx, side, formulation=fm)
                d_opp = scan_ma_cascade_for_side(cctx, -side, formulation=fm)
                act = int(np.sum(d_same["is_any_cascade_active"][i0 : i1 + 1]))
                opp = int(np.sum(d_opp["is_ordered_cascade"][i0 : i1 + 1] & (d_opp["cascade_state"][i0 : i1 + 1] >= 4)))
                self.assertGreaterEqual(act, 12, f"{sid} {fm} act={act} < 12")
                self.assertEqual(opp, 0, f"{sid} {fm} opp={opp} != 0")

    def test_4_sse_g0b_genesis_and_early_t1_and_t4_squat_anchors(self) -> None:
        # 1. SSE.000852 1m: Turtle Soup + MA Arc Genesis (`GEN_SWEEP_OR_ARC`) -> CS3(T1) -> CS4(T2) -> CS5(T3)
        bs_sse = list(_da.bars(ROOT, "SSE.000852", "1m", limit=25000, contract_id="tianqin:SSE.000852")["bars"])
        ts_sse = np.array([int(b["time"]) for b in bs_sse], dtype=np.int64)
        idx_t1 = int(np.searchsorted(ts_sse, _utc_ts("2026-11-27 09:30"), side="left"))
        lo = max(0, idx_t1 - 420)
        sub = bs_sse[lo : idx_t1 + 160]
        j_t1 = idx_t1 - lo
        cctx_sse = precompute_ma_cascade_context(
            [b["open"] for b in sub], [b["high"] for b in sub], [b["low"] for b in sub], [b["close"] for b in sub]
        )
        d_sse = scan_ma_cascade_for_side(cctx_sse, 1, formulation="F2_CrossScale_FluxGradient")
        self.assertTrue(bool(np.any(d_sse["cascade_state"][j_t1 : j_t1 + 6] == CS3_EARLY_T1_ORBIT_LEAD)))
        t1_pos = int(j_t1 + np.where(d_sse["cascade_state"][j_t1 : j_t1 + 6] == CS3_EARLY_T1_ORBIT_LEAD)[0][0])
        self.assertIn(int(d_sse["genesis_kind"][t1_pos]), (GEN_SWEEP_OR_ARC, GEN_BOTH))
        self.assertTrue(bool(np.any(d_sse["cascade_state"][j_t1 : j_t1 + 140] == 5)))

        # 2. GFEX.lc 15m 2025-10-16 14:30 & SHFE.sn2612P350000 3m 23:00: early CS3_EARLY_T1_ORBIT_LEAD
        for sym, tf, dt_s in (
            ("KQ.i@GFEX.lc", "15m", "2025-10-16 14:30"),
            ("SHFE.sn2612P350000", "3m", "2026-11-05 23:00"),
        ):
            bs = list(_da.bars(ROOT, sym, tf, limit=25000, contract_id=f"tianqin:{sym}")["bars"])
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            idx = int(np.where(ts == _utc_ts(dt_s))[0][0])
            lo_b = max(0, idx - 400)
            sub_b = bs[lo_b : idx + 15]
            j_b = idx - lo_b
            cctx = precompute_ma_cascade_context(
                [b["open"] for b in sub_b], [b["high"] for b in sub_b],
                [b["low"] for b in sub_b], [b["close"] for b in sub_b],
            )
            d = scan_ma_cascade_for_side(cctx, 1, formulation="F2_CrossScale_FluxGradient")
            self.assertEqual(int(d["cascade_state"][j_b]), CS3_EARLY_T1_ORBIT_LEAD, f"Missed T1 on {sym} {tf}")

        # 3. CFFEX.MO2612-C-6000 1m 2026-11-27 11:09: CS6_T4_SQUAT_FLOOR_RESUME
        bs_mo = list(_da.bars(ROOT, "CFFEX.MO2612-C-6000", "1m", limit=20000, contract_id="tianqin:CFFEX.MO2612-C-6000")["bars"])
        ts_mo = np.array([int(b["time"]) for b in bs_mo], dtype=np.int64)
        idx_mo = int(np.where(ts_mo == _utc_ts("2026-11-27 11:09"))[0][0])
        lo_mo = max(0, idx_mo - 420)
        sub_mo = bs_mo[lo_mo : idx_mo + 15]
        j_mo = idx_mo - lo_mo
        cctx_mo = precompute_ma_cascade_context(
            [b["open"] for b in sub_mo], [b["high"] for b in sub_mo],
            [b["low"] for b in sub_mo], [b["close"] for b in sub_mo],
        )
        d_mo = scan_ma_cascade_for_side(cctx_mo, 1, formulation="F2_CrossScale_FluxGradient")
        self.assertEqual(int(d_mo["cascade_state"][j_mo]), CS6_T4_SQUAT_FLOOR_RESUME)


if __name__ == "__main__":
    unittest.main()
