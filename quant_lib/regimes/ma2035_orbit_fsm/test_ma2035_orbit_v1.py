"""Unit tests for `quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v1.py` (`D-75 / D-78 / D-80`)."""
from __future__ import annotations

import ast
import gzip
import importlib.util
import json
import pathlib
import unittest

import numpy as np

from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v1 import (
    ORBIT_FORMULATIONS,
    REGIME_FN,
    STATE_O2_PARALLEL_CRUISE,
    STK_T2_SINGLE_FLOOR_ORBIT,
    STK_T3_DUAL_FLOOR_ORBIT,
    evaluate_bar_four_layer_stack,
    evaluate_bar_ma2035_orbit,
    intrinsic_lever_arm,
    make_regime_gate,
    precompute_four_layer_stack_context,
    precompute_ma2035_orbit_context,
    scan_four_layer_stack_for_side,
    scan_ma2035_orbit_for_side,
)

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_MOD_PATH = pathlib.Path(__file__).resolve().parent / "ma2035_orbit_v1.py"
_SAMPLES_DIR = _ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"

_spec = importlib.util.spec_from_file_location("data_adapter", _ROOT / "research-ui/data_adapter.py")
_da = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(_da)


def _load_sample_bars(sid: str) -> tuple[dict, list[dict]]:
    meta = json.loads((_SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
    segs = meta.get("ma_segments") or []
    t_min = min((int(s["start_time"]) for s in segs), default=0)
    t_max = max((int(s["end_time"]) for s in segs), default=0)
    snap_rel = meta.get("snapshot_path", "")
    if snap_rel:
        snap_p = _ROOT / snap_rel
        if snap_p.exists():
            raw = json.loads(snap_p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "sha256" in raw and "bars" not in raw:
                gz_p = _ROOT / f"strategy-research-v2/_objects/datasets/v1/sha256/{raw['sha256']}.json.gz"
                if gz_p.exists():
                    with gzip.open(gz_p, "rt", encoding="utf-8") as fh:
                        raw = json.loads(fh.read())
            bars = raw.get("bars") or []
            if bars and (t_max == 0 or (int(bars[0]["time"]) <= t_min and int(bars[-1]["time"]) >= t_max)):
                return meta, bars
    cid = meta["contract_id"]
    sym = cid.split(":", 1)[1] if ":" in cid else cid
    bars = _da.bars(_ROOT, sym, meta["timeframe"], limit=12000, contract_id=cid)["bars"]
    return meta, bars


class TestMA2035OrbitV1(unittest.TestCase):
    def test_1_d75_ast_purity_and_decoupling(self) -> None:
        src = _MOD_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src)
        banned = {"datetime", "time", "calendar", "pandas", "zoneinfo", "pytz"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    root_mod = a.name.split(".")[0]
                    self.assertNotIn(root_mod, banned)
                    self.assertFalse(a.name.startswith("quant_lib.entries"))
                    self.assertFalse(a.name.startswith("quant_lib.exits"))
            elif isinstance(node, ast.ImportFrom) and node.module:
                root_mod = node.module.split(".")[0]
                self.assertNotIn(root_mod, banned)
                self.assertFalse(node.module.startswith("quant_lib.entries"))
                self.assertFalse(node.module.startswith("quant_lib.exits"))
                self.assertNotIn("big_ma_background", node.module)

    def test_2_lever_arm_isomorphism_identity(self) -> None:
        n = 260
        t = np.arange(n, dtype=np.float64)
        c = 5000.0 + 1.8 * t
        o = c - 0.6
        h = c + 1.2
        l = c - 1.2
        ctx = precompute_ma2035_orbit_context(o, h, l, c, pair=(20, 35))
        gi = float(ctx["g_iso_pos"][-1])
        geom_u = float(np.sqrt(ctx["uf_pos"][-1] * ctx["us_pos"][-1]))
        self.assertAlmostEqual(intrinsic_lever_arm(20, 35), 15.0 / (2.0 * (700.0**0.25)), places=12)
        self.assertAlmostEqual(gi, geom_u, places=10)
        self.assertEqual(int(ctx["formulations"]["F1_IsoRibbon_EchoFreeOrbit"][1]["state"][-1]), STATE_O2_PARALLEL_CRUISE)
        self.assertEqual(int(ctx["formulations"]["F2_LinearParallel_Channel"][1]["state"][-1]), STATE_O2_PARALLEL_CRUISE)

    def test_3_causality_affine_mirror_and_scale_invariance(self) -> None:
        rng = np.random.default_rng(20261127)
        n = 480
        steps = rng.normal(0.18, 1.1, size=n)
        steps[180:310] += 0.45
        steps[310:420] -= 0.55
        c = 10000.0 + np.cumsum(steps)
        o = c - rng.normal(0.0, 0.5, size=n)
        h = np.maximum(o, c) + np.abs(rng.normal(0.6, 0.3, size=n))
        l = np.minimum(o, c) - np.abs(rng.normal(0.6, 0.3, size=n))

        full_sctx = precompute_four_layer_stack_context(o, h, l, c)

        # 10-cut truncation causality
        for cut in (120, 160, 200, 235, 270, 305, 340, 375, 415, 455):
            sub_sctx = precompute_four_layer_stack_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for fm in ORBIT_FORMULATIONS:
                for sd in (1, -1):
                    np.testing.assert_array_equal(
                        full_sctx["orb2035_ctx"]["formulations"][fm][sd]["state"][:cut],
                        sub_sctx["orb2035_ctx"]["formulations"][fm][sd]["state"],
                    )
                    np.testing.assert_array_equal(
                        full_sctx["stack_by_form"][fm][sd]["stack_tier"][:cut],
                        sub_sctx["stack_by_form"][fm][sd]["stack_tier"],
                    )

        # Affine mirror P' = K - P (K = 1e9) and positive scale P' = 3.7 * P
        big_k = 1.0e9
        mir_sctx = precompute_four_layer_stack_context(big_k - o, big_k - l, big_k - h, big_k - c)
        scl_sctx = precompute_four_layer_stack_context(3.7 * o, 3.7 * h, 3.7 * l, 3.7 * c)
        for fm in ORBIT_FORMULATIONS:
            for sd in (1, -1):
                np.testing.assert_array_equal(
                    full_sctx["orb2035_ctx"]["formulations"][fm][sd]["state"],
                    mir_sctx["orb2035_ctx"]["formulations"][fm][-sd]["state"],
                )
                np.testing.assert_array_equal(
                    full_sctx["stack_by_form"][fm][sd]["stack_tier"],
                    mir_sctx["stack_by_form"][fm][-sd]["stack_tier"],
                )
                np.testing.assert_array_equal(
                    full_sctx["orb2035_ctx"]["formulations"][fm][sd]["state"],
                    scl_sctx["orb2035_ctx"]["formulations"][fm][sd]["state"],
                )
                np.testing.assert_array_equal(
                    full_sctx["stack_by_form"][fm][sd]["stack_tier"],
                    scl_sctx["stack_by_form"][fm][sd]["stack_tier"],
                )

    def test_4_ten_zpj_orbit_samples_recognition(self) -> None:
        sids = ["S-0001", "S-0002", "S-0003", "S-0004", "S-0010", "S-0405", "S-0506", "S-0694", "S-0698", "S-0709"]
        for sid in sids:
            meta, bars = _load_sample_bars(sid)
            ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            side = 1 if meta["evolution_direction"] == "long" else -1

            s20 = [s for s in meta["ma_segments"] if s["period"] == 20]
            s35 = [s for s in meta["ma_segments"] if s["period"] == 35]
            t0 = max(min(int(s["start_time"]) for s in s20), min(int(s["start_time"]) for s in s35))
            t1 = min(max(int(s["end_time"]) for s in s20), max(int(s["end_time"]) for s in s35))
            idx = np.where((ts >= t0) & (ts <= t1))[0]
            i0, i1 = int(idx[0]), int(idx[-1])

            sctx = precompute_four_layer_stack_context(o, h, l, c)
            for fm in ORBIT_FORMULATIONS:
                orb_s = scan_ma2035_orbit_for_side(sctx["orb2035_ctx"], side, formulation=fm)
                orb_o = scan_ma2035_orbit_for_side(sctx["orb2035_ctx"], -side, formulation=fm)
                stk_s = scan_four_layer_stack_for_side(sctx, side, formulation=fm)
                stk_o = scan_four_layer_stack_for_side(sctx, -side, formulation=fm)
                n_act = int(np.sum(orb_s["active"][i0 : i1 + 1]))
                n_stk = int(
                    np.sum(
                        np.isin(
                            stk_s["stack_tier"][i0 : i1 + 1],
                            [STK_T2_SINGLE_FLOOR_ORBIT, STK_T3_DUAL_FLOOR_ORBIT],
                        )
                    )
                )
                # 4-layer stack must have 0 opposite false positives across the entire window (including S-0004's early shakeout)
                n_opp_stk = int(np.sum(stk_o["is_stacked_trend"][i0 : i1 + 1]))
                piv_off = 28 if sid == "S-0004" else 3
                n_opp_orb = int(np.sum(orb_o["active"][i0 + piv_off : i1 + 1]))
                self.assertGreaterEqual(n_act, 15, f"{sid} {fm} orbit active bars={n_act}")
                self.assertGreaterEqual(n_stk, 10, f"{sid} {fm} stacked T2/T3 bars={n_stk}")
                self.assertEqual(n_opp_stk, 0, f"{sid} {fm} opposite stacked FP={n_opp_stk}")
                self.assertEqual(n_opp_orb, 0, f"{sid} {fm} opposite post-pivot orbit FP={n_opp_orb}")

    def test_5_bar_evaluators_and_regime_gate_adapter(self) -> None:
        n = 260
        t = np.arange(n, dtype=np.float64)
        c = 3000.0 + 1.5 * t
        bars = [
            {"time": 1750000000 + i * 60, "open": float(c[i] - 0.5), "high": float(c[i] + 1.0), "low": float(c[i] - 1.0), "close": float(c[i])}
            for i in range(n)
        ]
        self.assertTrue(REGIME_FN(bars, n - 1, 1))
        self.assertFalse(REGIME_FN(bars, n - 1, -1))
        g_t3 = make_regime_gate(mode="dual_floor_t3")
        self.assertTrue(g_t3(bars, n - 1, 1))
        sctx = precompute_four_layer_stack_context(c - 0.5, c + 1.0, c - 1.0, c)
        b_orb = evaluate_bar_ma2035_orbit(sctx["orb2035_ctx"], n - 1, 1)
        b_stk = evaluate_bar_four_layer_stack(sctx, n - 1, 1)
        self.assertTrue(b_orb["is_cruise"])
        self.assertEqual(b_stk["stack_tier"], STK_T3_DUAL_FLOOR_ORBIT)


if __name__ == "__main__":
    unittest.main()
