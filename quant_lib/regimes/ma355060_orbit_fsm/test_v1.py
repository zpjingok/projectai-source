"""P0, bug-regression, and STR-V2-0015 benchmark tests for `quant_lib/regimes/ma355060_orbit_fsm/v1.py`."""
from __future__ import annotations

import ast
import gzip
import json
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from quant_lib.regimes.ma355060_orbit_fsm import v1 as fsm  # noqa: E402
from signal_detector import normalize_completed_bars  # noqa: E402

SAMPLE_DIR = (
    PROJECT_ROOT
    / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"
)

EXPECTED_10_EPISODES: Dict[str, Dict[str, Any]] = {
    "S-0436": {"fa": 28, "fb": 34, "hcov": 100.0, "elag": 10},
    "S-0688": {"fa": None, "fb": 24, "hcov": 100.0, "elag": 13},
    "S-0694": {"fa": 15, "fb": 30, "hcov": 100.0, "elag": 19},
    "S-0696_Ep1": {"fa": 7, "fb": 17, "hcov": 100.0, "elag": 11},
    "S-0696_Ep2": {"fa": None, "fb": 7, "hcov": 100.0, "elag": 20},
    "S-0698": {"fa": None, "fb": 33, "hcov": 94.05, "elag": -5},
    "S-0700": {"fa": 15, "fb": 25, "hcov": 82.61, "elag": 9},
    "S-0702": {"fa": 19, "fb": 25, "hcov": 100.0, "elag": 16},
    "S-0705": {"fa": 15, "fb": 23, "hcov": 100.0, "elag": 9},
    "S-0707": {"fa": 29, "fb": 40, "hcov": 100.0, "elag": 5},
    "S-0709": {"fa": None, "fb": 27, "hcov": 100.0, "elag": 8},
}


def _load_sample_bars(sample_id: str) -> tuple[Dict[str, Any], List[Dict[str, Any]]]:
    meta = json.loads((SAMPLE_DIR / f"{sample_id}.json").read_text(encoding="utf-8"))
    snap_p = PROJECT_ROOT / meta["snapshot_path"]
    raw = json.loads(snap_p.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "sha256" in raw and "bars" not in raw:
        gz_p = (
            PROJECT_ROOT
            / f"strategy-research-v2/_objects/datasets/v1/sha256/{raw['sha256']}.json.gz"
        )
        with gzip.open(gz_p, "rt", encoding="utf-8") as fh:
            raw = json.loads(fh.read())
    return meta, raw["bars"]


class TestMA355060OrbitFSM(unittest.TestCase):
    def test_d75_ast_purity(self) -> None:
        src_path = Path(fsm.__file__).resolve()
        tree = ast.parse(src_path.read_text(encoding="utf-8"))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        nums = {
            n.value
            for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))
        }
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])

        self.assertNotIn("pandas", imports)
        self.assertNotIn("datetime", imports)
        self.assertNotIn("max_gap", names)
        self.assertNotIn(86400, nums)

    def test_real_market_truncation_mirror_and_scale(self) -> None:
        for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@SHFE.ni", "10m")):
            raw = (
                data_adapter.bars(
                    PROJECT_ROOT,
                    sym,
                    tf,
                    limit=1200,
                    contract_id=f"tianqin:{sym}",
                    copy_result=False,
                ).get("bars")
                or []
            )
            bars = normalize_completed_bars(raw, max_bars=1200)
            self.assertGreater(len(bars), 250)

            reg = fsm.REGIME_FN(sym, tf, bars)
            self.assertTrue(reg["ready"])
            ctx_full = reg["orbit_fsm_ctx"]
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            n = len(c)

            # 1. Right-truncation causal invariance across 5 cuts per symbol (10 total)
            for off in range(1, 6):
                k_end = n - off * 11
                ctx_sub = fsm.precompute_orbit_fsm_context(
                    o[:k_end], h[:k_end], l[:k_end], c[:k_end]
                )
                self.assertTrue(
                    np.array_equal(ctx_full["state_long"][:k_end], ctx_sub["state_long"])
                )
                self.assertTrue(
                    np.array_equal(ctx_full["state_short"][:k_end], ctx_sub["state_short"])
                )
                for j_chk in (k_end - 1, k_end - 25):
                    for sd in (1, -1):
                        self.assertEqual(
                            fsm.evaluate_bar_orbit_fsm(ctx_full, j_chk, sd),
                            fsm.evaluate_bar_orbit_fsm(ctx_sub, j_chk, sd),
                        )

            # 2. Exact affine mirror invariance P' = K - P (including extreme K = 1e9)
            k_med = 2.0 * float(np.median(c))
            for k_ref in (k_med, 1.0e9):
                ctx_mir = fsm.precompute_orbit_fsm_context(
                    k_ref - o, k_ref - l, k_ref - h, k_ref - c
                )
                self.assertTrue(np.array_equal(ctx_full["state_long"], ctx_mir["state_short"]))
                self.assertTrue(np.array_equal(ctx_full["state_short"], ctx_mir["state_long"]))
                for j_chk in range(80, n, 23):
                    for sd in (1, -1):
                        r_o = fsm.evaluate_bar_orbit_fsm(ctx_full, j_chk, sd)
                        r_m = fsm.evaluate_bar_orbit_fsm(ctx_mir, j_chk, -sd)
                        self.assertEqual(r_o["state_code"], r_m["state_code"])
                        self.assertEqual(r_o["suggested_weight"], r_m["suggested_weight"])
                        if r_o["z1"] is not None:
                            self.assertAlmostEqual(r_o["z1"], r_m["z1"], places=5)
                            self.assertAlmostEqual(r_o["zh1"], r_m["zh1"], places=5)

            # 3. Positive price-scale invariance P' = 3.7 * P
            scale = 3.7
            ctx_sc = fsm.precompute_orbit_fsm_context(
                scale * o, scale * h, scale * l, scale * c
            )
            self.assertTrue(np.array_equal(ctx_full["state_long"], ctx_sc["state_long"]))
            self.assertTrue(np.array_equal(ctx_full["state_short"], ctx_sc["state_short"]))

    def test_bug1_and_bug2_regressions(self) -> None:
        # Bug 1 regression on synthetic FSM array: ign_enter followed by (ign_enter & cruise_enter)
        # must enter State A on bar 1 rather than wiping a_streak to 0.
        n = 5
        valid = np.ones(n, dtype=bool)
        c_ent = np.array([False, True, False, True, True], dtype=bool)
        c_hld = np.array([False, False, False, True, True], dtype=bool)
        i_ent = np.array([True, True, False, False, False], dtype=bool)
        i_hld = np.array([True, True, True, True, True], dtype=bool)
        st = fsm._run_side_fsm(valid, c_ent, c_hld, i_ent, i_hld, start_t=0)
        self.assertEqual(st.tolist(), [0, 1, 1, 1, 2])

        # Bug 1 real market evidence on S-0700 (bar 1660..1668 short State A recovered)
        if (SAMPLE_DIR / "S-0700.json").exists():
            _, bars700 = _load_sample_bars("S-0700")
            reg700 = fsm.REGIME_FN("KQ.i@DCE.p", "s60m", bars700)
            st_short = reg700["orbit_fsm_ctx"]["state_short"]
            self.assertTrue(np.all(st_short[1660:1669] == fsm.STATE_A_IGNITION))

        # Bug 2 regression: while in State A, if a single unconfirmed cruise_enter bar occurs
        # while ign_hold is False (e.g. bias > bias_max), State A must drop to IDLE immediately,
        # yet preserve b_streak=1 so a second consecutive cruise_enter enters State B.
        valid2 = np.ones(6, dtype=bool)
        c_ent2 = np.array([False, False, True, True, False, False], dtype=bool)
        c_hld2 = np.array([False, False, False, True, True, False], dtype=bool)
        i_ent2 = np.array([True, True, False, False, False, False], dtype=bool)
        i_hld2 = np.array([True, True, False, False, False, False], dtype=bool)
        st2 = fsm._run_side_fsm(valid2, c_ent2, c_hld2, i_ent2, i_hld2, start_t=0)
        self.assertEqual(st2.tolist(), [0, 1, 0, 2, 2, 0])

    def test_str_v2_0015_10snapshots_benchmark_and_gate(self) -> None:
        if not (SAMPLE_DIR / "S-0436.json").exists():
            self.skipTest("STR-V2-0015 samples not found locally")

        sids = [
            "S-0436",
            "S-0688",
            "S-0694",
            "S-0696",
            "S-0698",
            "S-0700",
            "S-0702",
            "S-0705",
            "S-0707",
            "S-0709",
        ]
        gate_b = fsm.make_regime_gate(min_state=fsm.STATE_B_CRUISE, block_opposite_active=True)

        for sid in sids:
            meta, bars = _load_sample_bars(sid)
            reg = fsm.REGIME_FN(meta["contract_id"], meta["timeframe"], bars)
            ctx = reg["orbit_fsm_ctx"]
            sgn = 1 if meta["evolution_direction"] == "long" else -1
            st = ctx["state_long"] if sgn == 1 else ctx["state_short"]
            t2i = {int(b["time"]): i for i, b in enumerate(bars)}

            segs_35 = sorted(
                [s for s in meta["ma_segments"] if s["period"] == 35],
                key=lambda x: x["start_time"],
            )
            segs_50 = sorted(
                [s for s in meta["ma_segments"] if s["period"] == 50],
                key=lambda x: x["start_time"],
            )
            segs_60 = sorted(
                [s for s in meta["ma_segments"] if s["period"] == 60],
                key=lambda x: x["start_time"],
            )

            for ep_idx, s35 in enumerate(segs_35):
                s50 = min(segs_50, key=lambda x: abs(x["start_time"] - s35["start_time"]))
                s60 = min(segs_60, key=lambda x: abs(x["start_time"] - s35["start_time"]))
                u0 = min(
                    t2i[int(s35["start_time"])],
                    t2i[int(s50["start_time"])],
                    t2i[int(s60["start_time"])],
                )
                ov0 = max(
                    t2i[int(s35["start_time"])],
                    t2i[int(s50["start_time"])],
                    t2i[int(s60["start_time"])],
                )
                ov1 = min(
                    t2i[int(s35["end_time"])],
                    t2i[int(s50["end_time"])],
                    t2i[int(s60["end_time"])],
                )
                ep_id = sid if len(segs_35) == 1 else f"{sid}_Ep{ep_idx + 1}"
                exp = EXPECTED_10_EPISODES[ep_id]

                off = max(0, u0 - 3)
                ps = st[off : ov1 + 1]
                ai = np.where(ps == fsm.STATE_A_IGNITION)[0] + off
                bi = np.where(ps == fsm.STATE_B_CRUISE)[0] + off

                fa = int(ai[0] - u0) if len(ai) else None
                fb = int(bi[0] - u0) if len(bi) else None
                b0 = max(ov0, fb + u0)
                hcov = round(float(np.mean(st[b0 : ov1 + 1] == fsm.STATE_B_CRUISE)) * 100.0, 2)
                if st[ov1] == fsm.STATE_B_CRUISE:
                    after = st[ov1:]
                    non_b = np.where(after != fsm.STATE_B_CRUISE)[0]
                    elag = int(non_b[0]) if len(non_b) else len(after)
                else:
                    elag = int(bi[-1] - ov1)

                self.assertEqual(fa, exp["fa"], f"{ep_id} LagA mismatch")
                self.assertEqual(fb, exp["fb"], f"{ep_id} LagB mismatch")
                self.assertEqual(hcov, exp["hcov"], f"{ep_id} HoldB mismatch")
                self.assertEqual(elag, exp["elag"], f"{ep_id} ExitLag mismatch")

                # Verify strategy gate allows at bi[0] and blocks opposite direction
                j_b = int(bi[0])
                self.assertTrue(gate_b({"bar_idx": j_b, "side": sgn}, reg))
                self.assertFalse(gate_b({"bar_idx": j_b, "side": -sgn}, reg))


if __name__ == "__main__":
    unittest.main()
