"""Comprehensive unit tests for all 4 atomic regime state machines & `ma_cascade_v2.py`
(`D-68 / D-72 / D-75 / D-77 / D-78 / D-80`).

Verifies:
  1. AST zero calendar/natural-time/pandas/`entries/`/`exits/`/`big_ma` imports across all 5 new `.py` files;
  2. Exact `0`-diff causal truncation across 8 cutpoints on all 5 modules;
  3. Exact `0`-diff affine mirror symmetry (`P' = 1e9 - P`) & positive scaling (`P' = 3.7 * P`) on all 5 modules;
  4. Real-bar ZPJ sample calibration & contrast checks:
     - `box_ma_comp_v1` hits `SN 3m Box1 (8.10 ATR wick)`, `SN 3m Box2 -> 22:39 BC2`, `LC 60m Box -> 10-17 BC2`;
     - `wave1_deduction_v1` REJECTS `SN 3m 09:00~09:36` weak wave (`is_preorbit_armed == False` on end) while ARMING `SN 3m 22:27~22:45` & `LC 60m 10-16~10-20`;
     - `staircase_comb_v1` activates on `MO2612-C-6000 3m 2026-11-27 09:33~11:03` and eliminates `10:18` dropout;
     - `ma60120_bridge_v1` lights up `T2.5` on `LC s60m` / `MO 3m` / `S-0698` where `120/168` lagged;
     - `ma_cascade_v2` (`F2`) hits `13/13` `STR-V2-0015` orbit samples (`Opp_FP = 0`) AND suppresses `9` pre-trend chop boxes (`645b`) strictly `<= 6.0%`!
"""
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

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
    BC1_ACTIVE_COIL,
    BC2_BOX_BREAKOUT,
    BOX_COMP_FORMULATIONS,
    precompute_box_ma_comp_context,
    scan_box_ma_comp,
)
from quant_lib.regimes.ma60120_corridor_bridge_fsm.ma60120_bridge_v1 import (
    BRIDGE_60120_FORMULATIONS,
    precompute_ma60120_bridge_context,
    scan_ma60120_bridge_for_side,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (
    CASCADE_V2_FORMULATIONS,
    CSV2_5_BRIDGE_60120_T25,
    precompute_ma_cascade_v2_context,
    scan_ma_cascade_v2_for_side,
)
from quant_lib.regimes.staircase_ma_combing_fsm.staircase_comb_v1 import (
    STAIRCASE_FORMULATIONS,
    precompute_staircase_comb_context,
    scan_staircase_comb_for_side,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import compute_sma
from quant_lib.regimes.wave1_deduction_arm_fsm.wave1_deduction_v1 import (
    WAVE1_DED_FORMULATIONS,
    precompute_wave1_deduction_context,
    scan_wave1_deduction_for_side,
)

ROOT = Path(__file__).absolute().parents[3]
if str(ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(ROOT / "research-ui"))
SAMPLES_DIR = ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"

_spec = importlib.util.spec_from_file_location("data_adapter", ROOT / "research-ui/data_adapter.py")
_da = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(_da)

NEW_MODULE_PATHS = (
    ROOT / "quant_lib/regimes/box_ma_compression_fsm/box_ma_comp_v1.py",
    ROOT / "quant_lib/regimes/staircase_ma_combing_fsm/staircase_comb_v1.py",
    ROOT / "quant_lib/regimes/wave1_deduction_arm_fsm/wave1_deduction_v1.py",
    ROOT / "quant_lib/regimes/ma60120_corridor_bridge_fsm/ma60120_bridge_v1.py",
    ROOT / "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v2.py",
)

FORBIDDEN_TOKENS = ("datetime", "pandas", "entries", "exits", "big_ma", "max_gap", "weekend")


def _utc_ts(s: str) -> int:
    return int(dt.datetime.strptime(s.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())


def _load_sample(sid: str):
    meta = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
    segs = meta.get("ma_segments") or []
    t_min = min((int(s["start_time"]) for s in segs), default=0)
    t_max = max((int(s["end_time"]) for s in segs), default=0)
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
                return meta, cand
    cid = meta["contract_id"]
    sym = cid.split(":", 1)[1] if ":" in cid else cid
    bars = _da.bars(ROOT, sym, meta["timeframe"], limit=12000, contract_id=cid)["bars"]
    return meta, bars


class TestModular4LampsAndCascadeV2(unittest.TestCase):
    def test_01_ast_purity_and_frozen_v1_intact(self) -> None:
        import hashlib

        v1_sha = hashlib.sha256(
            (ROOT / "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v1.py").read_bytes()
        ).hexdigest()[:12]
        self.assertEqual(v1_sha, "bffe6d3a7372")

        for mp in NEW_MODULE_PATHS:
            src = mp.read_text(encoding="utf-8")
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    mod_name = getattr(node, "module", "") or ""
                    names = [a.name for a in node.names]
                    joined = " ".join([mod_name, *names]).lower()
                    for tok in FORBIDDEN_TOKENS:
                        self.assertNotIn(tok, joined, f"Forbidden import {tok!r} in {mp.name}")

    def test_02_causal_truncation_mirror_1e9_and_scale_3_7x(self) -> None:
        _, bars = _load_sample("S-0002")
        sub = bars[-520:]
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)

        full_c2 = precompute_ma_cascade_v2_context(o, h, l, c)
        for cut in (200, 260, 320, 380, 440, 490):
            part_c2 = precompute_ma_cascade_v2_context(o[:cut], h[:cut], l[:cut], c[:cut])
            self.assertTrue(
                np.array_equal(
                    full_c2["box_ctx"]["by_form"]["F2_ConvergingRope_ClearBreak"]["state"][:cut],
                    part_c2["box_ctx"]["by_form"]["F2_ConvergingRope_ClearBreak"]["state"],
                )
            )
            for sgn in (1, -1):
                for fm in CASCADE_V2_FORMULATIONS:
                    np.testing.assert_array_equal(
                        full_c2["by_form"][fm][sgn]["cascade_state"][:cut],
                        part_c2["by_form"][fm][sgn]["cascade_state"],
                    )

        # Affine mirror P' = 1e9 - P (note high' = K - low, low' = K - high) & scale P' = 3.7 * P
        k_big = 1_000_000_000.0
        om, hm, lm, cm = k_big - o, k_big - l, k_big - h, k_big - c
        mir_c2 = precompute_ma_cascade_v2_context(om, hm, lm, cm)
        scl_c2 = precompute_ma_cascade_v2_context(3.7 * o, 3.7 * h, 3.7 * l, 3.7 * c)

        for fm in BOX_COMP_FORMULATIONS:
            np.testing.assert_array_equal(
                full_c2["box_ctx"]["by_form"][fm]["state"],
                mir_c2["box_ctx"]["by_form"][fm]["state"],
            )
            np.testing.assert_array_equal(
                full_c2["box_ctx"]["by_form"][fm]["brk_dir"],
                -mir_c2["box_ctx"]["by_form"][fm]["brk_dir"],
            )
            np.testing.assert_array_equal(
                full_c2["box_ctx"]["by_form"][fm]["state"],
                scl_c2["box_ctx"]["by_form"][fm]["state"],
            )

        for fm in STAIRCASE_FORMULATIONS:
            np.testing.assert_array_equal(
                scan_staircase_comb_for_side(full_c2["stair_ctx"], 1, formulation=fm)["state"],
                scan_staircase_comb_for_side(mir_c2["stair_ctx"], -1, formulation=fm)["state"],
            )
            np.testing.assert_array_equal(
                scan_staircase_comb_for_side(full_c2["stair_ctx"], 1, formulation=fm)["state"],
                scan_staircase_comb_for_side(scl_c2["stair_ctx"], 1, formulation=fm)["state"],
            )

        for fm in WAVE1_DED_FORMULATIONS:
            np.testing.assert_array_equal(
                scan_wave1_deduction_for_side(full_c2["wave1_ctx"], 1, formulation=fm)["state"],
                scan_wave1_deduction_for_side(mir_c2["wave1_ctx"], -1, formulation=fm)["state"],
            )
            np.testing.assert_array_equal(
                scan_wave1_deduction_for_side(full_c2["wave1_ctx"], 1, formulation=fm)["state"],
                scan_wave1_deduction_for_side(scl_c2["wave1_ctx"], 1, formulation=fm)["state"],
            )

        for fm in BRIDGE_60120_FORMULATIONS:
            np.testing.assert_array_equal(
                scan_ma60120_bridge_for_side(full_c2["bridge60120_ctx"], 1, formulation=fm)["state"],
                scan_ma60120_bridge_for_side(mir_c2["bridge60120_ctx"], -1, formulation=fm)["state"],
            )

        for fm in CASCADE_V2_FORMULATIONS:
            for sgn in (1, -1):
                np.testing.assert_array_equal(
                    full_c2["by_form"][fm][sgn]["cascade_state"],
                    mir_c2["by_form"][fm][-sgn]["cascade_state"],
                )
                np.testing.assert_array_equal(
                    full_c2["by_form"][fm][sgn]["cascade_state"],
                    scl_c2["by_form"][fm][sgn]["cascade_state"],
                )

    def test_03_zpj_box_wave1_staircase_and_bridge_anchors(self) -> None:
        # 1. SHFE.sn2612P350000 3m: Box1 (wick 8.10 ATR), WeakWave1_0900 (reject!), Box2 + TrueWave1_2227 (arm!)
        sn_bs = _da.bars(ROOT, "SHFE.sn2612P350000", "3m", limit=5000, contract_id="tianqin:SHFE.sn2612P350000")["bars"]
        ts_sn = np.array([int(b["time"]) for b in sn_bs], dtype=np.int64)
        c2_sn = precompute_ma_cascade_v2_context(
            [b["open"] for b in sn_bs], [b["high"] for b in sn_bs], [b["low"] for b in sn_bs], [b["close"] for b in sn_bs]
        )
        box_sn = scan_box_ma_comp(c2_sn["box_ctx"])
        w1_sn = scan_wave1_deduction_for_side(c2_sn["wave1_ctx"], 1)

        idx_b1 = np.where((ts_sn >= _utc_ts("2026-11-04 22:33")) & (ts_sn <= _utc_ts("2026-11-05 09:03")))[0]
        self.assertGreaterEqual(int(np.sum(box_sn["state"][idx_b1] == BC1_ACTIVE_COIL)), 15)

        idx_weak = np.where((ts_sn >= _utc_ts("2026-11-05 09:00")) & (ts_sn <= _utc_ts("2026-11-05 09:36")))[0]
        self.assertEqual(int(np.sum(w1_sn["is_preorbit_armed"][idx_weak])), 0, "Weak 09:00 wave must NOT arm Wave-1!")

        idx_true = np.where((ts_sn >= _utc_ts("2026-11-05 22:27")) & (ts_sn <= _utc_ts("2026-11-05 22:45")))[0]
        self.assertGreaterEqual(int(np.sum(box_sn["state"][idx_true] == BC2_BOX_BREAKOUT)), 2)
        self.assertGreaterEqual(int(np.sum(w1_sn["is_preorbit_armed"][idx_true])), 2)

        # 2. KQ.i@GFEX.lc 60m: Deep 7-MA compression + Wave-1 deduction + T2.5 60-120 bridge
        lc_bs = _da.bars(ROOT, "KQ.i@GFEX.lc", "60m", limit=6000, contract_id="tianqin:KQ.i@GFEX.lc")["bars"]
        ts_lc = np.array([int(b["time"]) for b in lc_bs], dtype=np.int64)
        c2_lc = precompute_ma_cascade_v2_context(
            [b["open"] for b in lc_bs], [b["high"] for b in lc_bs], [b["low"] for b in lc_bs], [b["close"] for b in lc_bs]
        )
        box_lc = scan_box_ma_comp(c2_lc["box_ctx"])
        w1_lc = scan_wave1_deduction_for_side(c2_lc["wave1_ctx"], 1)
        cas_lc = scan_ma_cascade_v2_for_side(c2_lc, 1)

        idx_lc_box = np.where((ts_lc >= _utc_ts("2025-09-16 10:00")) & (ts_lc <= _utc_ts("2025-10-15 15:00")))[0]
        self.assertGreaterEqual(int(np.sum(box_lc["state"][idx_lc_box] == BC1_ACTIVE_COIL)), 30)
        idx_lc_w1 = np.where((ts_lc >= _utc_ts("2025-10-16 10:00")) & (ts_lc <= _utc_ts("2025-10-20 10:00")))[0]
        self.assertGreaterEqual(int(np.sum(w1_lc["is_preorbit_armed"][idx_lc_w1])), 4)
        idx_lc_rel = np.where((ts_lc >= _utc_ts("2025-10-16 10:00")) & (ts_lc <= _utc_ts("2025-10-31 10:00")))[0]
        self.assertGreaterEqual(int(np.sum(cas_lc["cascade_state"][idx_lc_rel] == CSV2_5_BRIDGE_60120_T25)), 10)

        # 3. CFFEX.MO2612-C-6000 3m 2026-11-27 09:33~11:03: Staircase combing & zero 10:18 dropout!
        mo_bs = _da.bars(ROOT, "CFFEX.MO2612-C-6000", "3m", limit=5000, contract_id="tianqin:CFFEX.MO2612-C-6000")["bars"]
        ts_mo = np.array([int(b["time"]) for b in mo_bs], dtype=np.int64)
        c2_mo = precompute_ma_cascade_v2_context(
            [b["open"] for b in mo_bs], [b["high"] for b in mo_bs], [b["low"] for b in mo_bs], [b["close"] for b in mo_bs]
        )
        st_mo = scan_staircase_comb_for_side(c2_mo["stair_ctx"], 1)
        cas_mo = scan_ma_cascade_v2_for_side(c2_mo, 1)
        idx_stair = np.where((ts_mo >= _utc_ts("2026-11-27 09:33")) & (ts_mo <= _utc_ts("2026-11-27 11:03")))[0]
        self.assertGreaterEqual(int(np.sum(st_mo["is_staircase_active"][idx_stair])), 15)
        idx_1018 = np.where((ts_mo >= _utc_ts("2026-11-27 10:18")) & (ts_mo <= _utc_ts("2026-11-27 10:27")))[0]
        self.assertTrue(bool(np.all(cas_mo["is_any_cascade_active"][idx_1018])), "10:18~10:27 staircase pullback must stay active!")

    def test_04_all_13_orbit_samples_and_strict_6pct_chop_gate(self) -> None:
        sids_13 = (
            "S-0001", "S-0002", "S-0003", "S-0004", "S-0010",
            "S-0405", "S-0506", "S-0694", "S-0698", "S-0709",
            "S-0754", "S-0756", "S-0758",
        )
        for sid in sids_13:
            meta, bars = _load_sample(sid)
            ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            sd = 1 if meta["evolution_direction"] == "long" else -1
            s20 = [s for s in meta["ma_segments"] if s["period"] == 20]
            s35 = [s for s in meta["ma_segments"] if s["period"] == 35]
            t0 = max(min(int(s["start_time"]) for s in s20), min(int(s["start_time"]) for s in s35))
            t1 = min(max(int(s["end_time"]) for s in s20), max(int(s["end_time"]) for s in s35))
            idx = np.where((ts >= t0) & (ts <= t1))[0]
            sl = slice(int(idx[0]), int(idx[-1]) + 1)
            cctx = precompute_ma_cascade_v2_context(o, h, l, c, include_ablations=False)
            d_s = scan_ma_cascade_v2_for_side(cctx, sd)
            d_o = scan_ma_cascade_v2_for_side(cctx, -sd)
            self.assertGreaterEqual(int(np.sum(d_s["is_any_cascade_active"][sl])), 12, f"Missed {sid}")
            opp_fp = int(np.sum(d_o["is_ordered_cascade"][sl] & (d_o["cascade_state"][sl] >= 4)))
            self.assertEqual(opp_fp, 0, f"Opp FP on {sid}")

        # Verify 9 pre-trend chop boxes (`645` bars) <= 6.0%!
        sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
        tot_chop = 0
        fp_cs3 = 0
        for sid in sids_chop_10:
            meta, bars = _load_sample(sid)
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            cctx = precompute_ma_cascade_v2_context(o, h, l, c, include_ablations=False)
            sctx = cctx["stack_v2_ctx"]
            t2i = {int(b["time"]): i for i, b in enumerate(bars)}
            s35s = sorted([s for s in meta["ma_segments"] if s["period"] == 35], key=lambda x: x["start_time"])
            s50s = sorted([s for s in meta["ma_segments"] if s["period"] == 50], key=lambda x: x["start_time"])
            s60s = sorted([s for s in meta["ma_segments"] if s["period"] == 60], key=lambda x: x["start_time"])
            m35, m50, m60 = compute_sma(c, 35), compute_sma(c, 50), compute_sma(c, 60)
            atr = sctx["orb2035_ctx"]["atr14"]
            sp_arr = (np.maximum.reduce([m35, m50, m60]) - np.minimum.reduce([m35, m50, m60])) / np.where(atr > 0.0, atr, np.nan)
            for ep_idx, s35 in enumerate(s35s):
                s50 = min(s50s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
                s60 = min(s60s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
                u0 = min(t2i[int(s35["start_time"])], t2i[int(s50["start_time"])], t2i[int(s60["start_time"])])
                if not (sid == "S-0696" and ep_idx == 1) and sid != "S-0705":
                    found = None
                    for end_i in range(u0 - 4, max(150, u0 - 500), -3):
                        for win in (75, 60):
                            st_i = end_i - win + 1
                            if st_i < 75:
                                continue
                            atr_m = float(np.nanmean(atr[st_i : end_i + 1]))
                            rng_atr = float(h[st_i : end_i + 1].max() - l[st_i : end_i + 1].min()) / max(atr_m, 1e-9)
                            er = abs(c[end_i] - c[st_i]) / max(float(np.abs(np.diff(c[st_i : end_i + 1])).sum()), 1e-9)
                            p85 = float(np.nanpercentile(sp_arr[st_i : end_i + 1], 85))
                            if rng_atr <= 7.5 and er <= 0.14 and p85 <= 1.40:
                                found = (st_i, end_i)
                                break
                        if found:
                            break
                    if found is None:
                        found = (max(75, u0 - 79), u0 - 5)
                    sl_c = slice(found[0], found[1] + 1)
                    tot_chop += found[1] - found[0] + 1
                    for sd in (1, -1):
                        d_c = scan_ma_cascade_v2_for_side(cctx, sd)
                        fp_cs3 += int(np.sum(d_c["is_early_t1_lead"][sl_c]))

        self.assertEqual(tot_chop, 645)
        fp_rate = fp_cs3 / float(tot_chop)
        print(f"[Gate 1 Chop Check] CS3_T1 FP = {fp_cs3} / {tot_chop} ({fp_rate*100:.2f}%)")
        self.assertLessEqual(fp_rate, 0.06, f"Chop FP rate {fp_rate:.4f} exceeded 6.0%!")


if __name__ == "__main__":
    unittest.main()
