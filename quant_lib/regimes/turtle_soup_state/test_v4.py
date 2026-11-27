"""Unit tests for `quant_lib/regimes/turtle_soup_state/v4.py` (`D-75` / `D-78` P0 + SSE.000852 Gate-1 anatomy)."""
from __future__ import annotations

import ast
import pathlib
import sys
import unittest
from datetime import datetime, timezone

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

from quant_lib.regimes.turtle_soup_state.v4 import (
    STATE_L2_STEADY_ORBIT,
    STATE_L3_POST_SPOON_CORRIDOR,
    STATE_L4_ANCHOR_SWEEP_DANGER,
    V4_FORMULATIONS,
    classify_ts_v4_from_htf,
    classify_ts_v4_same_tf,
    precompute_turtle_soup_v4,
)


def _synth_series(n: int = 320, seed: int = 19) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    c = np.empty(n, dtype=np.float64)
    c[0] = 5000.0
    for i in range(1, n):
        if i < 110:
            drift = -8.5
        elif i < 120:
            drift = +28.0
        elif i < 145:
            drift = -11.0
        elif i < 220:
            drift = +9.0
        elif i < 230:
            drift = -30.0
        else:
            drift = +10.0
        c[i] = c[i - 1] + drift + rng.normal(0.0, 6.0)
    o = np.r_[c[0], c[:-1]] + rng.normal(0.0, 2.5, size=n)
    span = np.abs(rng.normal(12.0, 4.0, size=n)) + 2.0
    h = np.maximum(o, c) + 0.55 * span
    l = np.minimum(o, c) - 0.55 * span
    return o, h, l, c


class TestTurtleSoupV4(unittest.TestCase):
    def test_ast_pure_continuous_ohlc_zero_forbidden_imports(self) -> None:
        v4_path = pathlib.Path(__file__).resolve().parent / "v4.py"
        src = v4_path.read_text(encoding="utf-8")
        tree = ast.parse(src)
        forbidden_mods = {"datetime", "time", "calendar", "pandas"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden_mods)
                    self.assertNotIn("entries", alias.name)
                    self.assertNotIn("exits", alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden_mods)
                self.assertNotIn("entries", node.module)
                self.assertNotIn("exits", node.module)

    def test_strict_causality_10_truncations(self) -> None:
        o, h, l, c = _synth_series(320, seed=31)
        full = precompute_turtle_soup_v4(o, h, l, c)
        for cut in (55, 80, 115, 125, 138, 160, 200, 228, 245, 290):
            sub = precompute_turtle_soup_v4(o[:cut], h[:cut], l[:cut], c[:cut])
            for m in V4_FORMULATIONS:
                for key in ("state_up", "state_down", "l3_onset_up", "l3_onset_down", "l4_onset_up", "l4_onset_down"):
                    np.testing.assert_array_equal(full["modes"][m][key][:cut], sub["modes"][m][key])

    def test_exact_affine_mirror_invariance_1e9(self) -> None:
        o, h, l, c = _synth_series(320, seed=47)
        K = 1_000_000_000.0
        om, hm, lm, cm = K - o, K - l, K - h, K - c
        r1 = precompute_turtle_soup_v4(o, h, l, c)
        r2 = precompute_turtle_soup_v4(om, hm, lm, cm)
        for m in V4_FORMULATIONS:
            np.testing.assert_array_equal(r1["modes"][m]["state_up"], r2["modes"][m]["state_down"])
            np.testing.assert_array_equal(r1["modes"][m]["state_down"], r2["modes"][m]["state_up"])
            np.testing.assert_array_equal(r1["modes"][m]["l3_onset_up"], r2["modes"][m]["l3_onset_down"])
            np.testing.assert_array_equal(r1["modes"][m]["l4_onset_down"], r2["modes"][m]["l4_onset_up"])
            for j in range(45, 315):
                self.assertEqual(classify_ts_v4_same_tf(r1, m, j, -1), classify_ts_v4_same_tf(r2, m, j, 1))
                self.assertEqual(classify_ts_v4_from_htf(r1, m, j, -1), classify_ts_v4_from_htf(r2, m, j, 1))

    def test_exact_scale_invariance(self) -> None:
        o, h, l, c = _synth_series(300, seed=63)
        alpha = 3.7
        r1 = precompute_turtle_soup_v4(o, h, l, c)
        r2 = precompute_turtle_soup_v4(o * alpha, h * alpha, l * alpha, c * alpha)
        for m in V4_FORMULATIONS:
            np.testing.assert_array_equal(r1["modes"][m]["state_up"], r2["modes"][m]["state_up"])
            np.testing.assert_array_equal(r1["modes"][m]["state_down"], r2["modes"][m]["state_down"])

    def test_sse_000852_multi_tf_gate1_anatomy(self) -> None:
        import data_adapter

        def load_tf(tf: str):
            bs = data_adapter.bars(_ROOT, "SSE.000852", tf, contract_id="tianqin", limit=2500)["bars"]
            ts = [datetime.fromtimestamp(int(b["time"]), tz=timezone.utc).strftime("%Y-%m-%d %H:%M") for b in bs]
            o = np.array([float(b["open"]) for b in bs])
            h = np.array([float(b["high"]) for b in bs])
            l = np.array([float(b["low"]) for b in bs])
            c = np.array([float(b["close"]) for b in bs])
            return ts, precompute_turtle_soup_v4(o, h, l, c)

        # 1. 120m / s120m: single MA5 spoon -> L3 corridor during 11-24..11-25 09:30 -> L4 at 11-25 13:00..11-26 13:00
        ts_120s, r_120s = load_tf("s120m")
        st_f1_120s = r_120s["modes"]["F1_SingleSpoon_Corridor"]["state_down"]
        idx_corridor = [i for i, t in enumerate(ts_120s) if "2026-11-24 09:30" <= t <= "2026-11-25 09:30"]
        idx_sweep = [i for i, t in enumerate(ts_120s) if "2026-11-25 13:00" <= t <= "2026-11-26 13:00"]
        self.assertTrue(any(st_f1_120s[i] == STATE_L3_POST_SPOON_CORRIDOR for i in idx_corridor))
        self.assertTrue(any(st_f1_120s[i] == STATE_L4_ANCHOR_SWEEP_DANGER for i in idx_sweep))
        # Check asymmetric rule: L3 bans same-TF short, allows sub-TF short; L4 bans both!
        j_l3 = [i for i in idx_corridor if st_f1_120s[i] == STATE_L3_POST_SPOON_CORRIDOR][0]
        j_l4 = [i for i in idx_sweep if st_f1_120s[i] == STATE_L4_ANCHOR_SWEEP_DANGER][0]
        self.assertEqual(classify_ts_v4_same_tf(r_120s, "F1_SingleSpoon_Corridor", j_l3, -1), "L3_SpoonHollow_SameBan")
        self.assertEqual(classify_ts_v4_from_htf(r_120s, "F1_SingleSpoon_Corridor", j_l3, -1), "HTF_L3_ChildCorridor_Allow")
        self.assertEqual(classify_ts_v4_from_htf(r_120s, "F1_SingleSpoon_Corridor", j_l4, -1), "HTF_L4_SweepAllBan")

        # 2. 30m: early/mid orbit (11-16..11-19) stays out of L4, while 11-24 10:00..11-25 10:30 hits F2 hollow L3 & 11-25 14:30..11-26 hits L4
        ts_30, r_30 = load_tf("30m")
        st_f2_30 = r_30["modes"]["F2_MA20_NoSuppress_Hollow"]["state_down"]
        idx_early_30 = [i for i, t in enumerate(ts_30) if "2026-11-14 09:30" <= t <= "2026-11-19 11:00"]
        idx_hollow_30 = [i for i, t in enumerate(ts_30) if "2026-11-24 10:00" <= t <= "2026-11-25 10:30"]
        idx_bot_30 = [i for i, t in enumerate(ts_30) if "2026-11-25 14:00" <= t <= "2026-11-26 14:00"]
        self.assertTrue(all(st_f2_30[i] < STATE_L3_POST_SPOON_CORRIDOR for i in idx_early_30))
        self.assertTrue(any(st_f2_30[i] == STATE_L3_POST_SPOON_CORRIDOR for i in idx_hollow_30))
        self.assertTrue(any(st_f2_30[i] == STATE_L4_ANCHOR_SWEEP_DANGER for i in idx_bot_30))

        # 3. 1d: 11-13..11-19 post-sufficient-pullback orbit is L2_STEADY_ORBIT (not L3/L4!)
        ts_1d, r_1d = load_tf("1d")
        st_f3_1d = r_1d["modes"]["F3_Combo_SpoonOrHollow"]["state_down"]
        idx_1d_orbit = [i for i, t in enumerate(ts_1d) if "2026-11-16 00:00" <= t <= "2026-11-19 00:00"]
        self.assertTrue(all(st_f3_1d[i] == STATE_L2_STEADY_ORBIT for i in idx_1d_orbit))

        # 4. 60m / s60m: 11-25 14:00..11-26 13:00 4-bar trend_k trap is caught in L4!
        ts_60s, r_60s = load_tf("s60m")
        st_f3_60s = r_60s["modes"]["F3_Combo_SpoonOrHollow"]["state_down"]
        idx_trap_60s = [i for i, t in enumerate(ts_60s) if "2026-11-25 14:00" <= t <= "2026-11-26 13:00"]
        self.assertTrue(all(st_f3_60s[i] == STATE_L4_ANCHOR_SWEEP_DANGER for i in idx_trap_60s))


if __name__ == "__main__":
    unittest.main()
