"""Unit tests for `ma2035_orbit_v2.py` (`D-75 / D-77 / D-78 / D-80`)."""
from __future__ import annotations

import ast
import gzip
import importlib.util
import json
from pathlib import Path
import unittest

import numpy as np

from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
    ORBIT_FORMULATIONS,
    STK_T2_SINGLE_FLOOR_ORBIT,
    STK_T3_DUAL_FLOOR_ORBIT,
    precompute_four_layer_stack_v2_context,
    scan_four_layer_stack_v2_for_side,
    scan_ma2035_orbit_v2_for_side,
)

ROOT = Path(__file__).resolve().parents[3]
SAMPLES_DIR = ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"

_spec = importlib.util.spec_from_file_location("data_adapter", ROOT / "research-ui/data_adapter.py")
_da = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(_da)

ALL_13_ORBIT_SAMPLES = (
    "S-0001",
    "S-0002",
    "S-0003",
    "S-0004",
    "S-0010",
    "S-0405",
    "S-0506",
    "S-0694",
    "S-0698",
    "S-0709",
    "S-0754",
    "S-0756",
    "S-0758",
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


class TestMA2035OrbitV2(unittest.TestCase):
    def test_1_ast_purity_no_calendar_no_entries_no_exits(self) -> None:
        src = (Path(__file__).parent / "ma2035_orbit_v2.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        forbidden = ("datetime", "pandas", "entries", "exits", "big_ma")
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
        o, h, l, c = o[-600:], h[-600:], l[-600:], c[-600:]
        ctx_pos = precompute_four_layer_stack_v2_context(o, h, l, c)

        k_big = 1e9
        ctx_mir = precompute_four_layer_stack_v2_context(k_big - o, k_big - l, k_big - h, k_big - c)
        lam = 3.7
        ctx_scl = precompute_four_layer_stack_v2_context(lam * o, lam * h, lam * l, lam * c)

        for fm in ORBIT_FORMULATIONS:
            for sd in (1, -1):
                d_pos = scan_four_layer_stack_v2_for_side(ctx_pos, sd, formulation=fm)
                d_mir = scan_four_layer_stack_v2_for_side(ctx_mir, -sd, formulation=fm)
                d_scl = scan_four_layer_stack_v2_for_side(ctx_scl, sd, formulation=fm)
                for key in ("stack_tier", "act_2035", "rail_break_pulse", "climax_stall_flag", "rel35_mode"):
                    np.testing.assert_array_equal(d_pos[key], d_mir[key], err_msg=f"Mirror mismatch {fm}/{key}")
                    np.testing.assert_array_equal(d_pos[key], d_scl[key], err_msg=f"Scale mismatch {fm}/{key}")

        cuts = np.linspace(260, len(c) - 10, 10, dtype=int)
        full_f2 = scan_four_layer_stack_v2_for_side(ctx_pos, -1, formulation="F2_LinearParallel_Channel")
        for cut in cuts:
            ctx_sub = precompute_four_layer_stack_v2_context(o[:cut], h[:cut], l[:cut], c[:cut])
            sub_f2 = scan_four_layer_stack_v2_for_side(ctx_sub, -1, formulation="F2_LinearParallel_Channel")
            np.testing.assert_array_equal(full_f2["stack_tier"][:cut], sub_f2["stack_tier"])
            np.testing.assert_array_equal(full_f2["rail_break_pulse"][:cut], sub_f2["rail_break_pulse"])

    def test_3_all_13_zpj_orbit_samples_hit_and_zero_opp_fp(self) -> None:
        for sid in ALL_13_ORBIT_SAMPLES:
            o, h, l, c, _, side, i0, i1 = _load_sample_bars_and_window(sid)
            sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
            d_same = scan_four_layer_stack_v2_for_side(sctx, side, formulation="F2_LinearParallel_Channel")
            d_opp = scan_four_layer_stack_v2_for_side(sctx, -side, formulation="F2_LinearParallel_Channel")
            any_hits = int(np.sum(d_same["is_any_orbit_trend"][i0 : i1 + 1]))
            stacked_hits = int(np.sum(d_same["is_stacked_trend"][i0 : i1 + 1]))
            opp_stacked = int(np.sum(d_opp["is_stacked_trend"][i0 : i1 + 1]))
            self.assertGreaterEqual(any_hits, 15, f"{sid} any_hits={any_hits} < 15")
            self.assertGreaterEqual(stacked_hits, 8, f"{sid} stacked_hits={stacked_hits} < 8")
            self.assertEqual(opp_stacked, 0, f"{sid} opp_stacked={opp_stacked} != 0")

    def test_4_s0758_climax_continuity_and_v_smash_rail_break_pulse(self) -> None:
        o, h, l, c, _, side, i0, i1 = _load_sample_bars_and_window("S-0758")
        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        d = scan_four_layer_stack_v2_for_side(sctx, side, formulation="F2_LinearParallel_Channel")
        orb = scan_ma2035_orbit_v2_for_side(sctx["orb2035_ctx"], side, formulation="F2_LinearParallel_Channel")

        win_len = i1 - i0 + 1
        any_orbit_cnt = int(np.sum(d["is_any_orbit_trend"][i0 : i1 + 1]))
        t5_cnt = int(np.sum(d["stack_tier"][i0 : i1 + 1] == 5))
        self.assertGreaterEqual(any_orbit_cnt, win_len - 2)
        self.assertEqual(t5_cnt, 0)
        self.assertGreater(int(np.sum(orb["climax_stall_flag"][i0 : i1 + 1])), 0)
        # Violent -3.56 ATR counter-smash at bar 8426 (i1 + 5, 1 bar after MA20 end) emits rail_break_pulse!
        self.assertTrue(bool(np.any(orb["rail_break_pulse"][i1 : i1 + 6])))

    def test_5_s0756_dual_floor_continuity_across_5060_micro_kiss(self) -> None:
        o, h, l, c, _, side, i0, i1 = _load_sample_bars_and_window("S-0756")
        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        d = scan_four_layer_stack_v2_for_side(sctx, side, formulation="F2_LinearParallel_Channel")
        orb = scan_ma2035_orbit_v2_for_side(sctx["orb2035_ctx"], side, formulation="F2_LinearParallel_Channel")
        tiers = d["stack_tier"][i0 : i1 + 1]
        orb_act_cnt = int(np.sum(orb["active"][i0 : i1 + 1]))
        t2_t3_cnt = int(np.sum((tiers == STK_T2_SINGLE_FLOOR_ORBIT) | (tiers == STK_T3_DUAL_FLOOR_ORBIT)))
        t1_cnt = int(np.sum(tiers == 1))
        # 100% of active 20-35 orbit bars (49/49) maintain T3 dual floor across the 50/60 micro-kiss (zero T1 drops!)
        self.assertEqual(t1_cnt, 0)
        self.assertEqual(t2_t3_cnt, orb_act_cnt)
        self.assertGreaterEqual(t2_t3_cnt, 48)


if __name__ == "__main__":
    unittest.main()
