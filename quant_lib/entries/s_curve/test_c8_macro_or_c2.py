"""Tests for pure `quant_lib.entries.s_curve.c8_macro_or_c2` & `scurve_c8_3m_early_climax_v1`."""
from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R219_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_219_scurve_v3_calibrated_slowline_ag_explore"
R222_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore"
for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R219_DIR, R222_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run219_scurve_v3_calibrated_slowline as r219  # noqa: E402
import run222_v3_c8_s0584_rescue_and_c2_exits as r222  # noqa: E402

from quant_lib.entries.s_curve import c8_macro_or_c2 as c8_eng, v3_unified as eng3  # noqa: E402
from quant_lib.regimes.consolidation_breakout_fsm import v1 as cons_fsm  # noqa: E402
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.single_ma_s_fsm import v1 as s_fsm  # noqa: E402
from quant_lib.strategies import scurve_c8_3m_early_climax_v1 as strat_c8_3m  # noqa: E402


class C8MacroOrC2Tests(unittest.TestCase):
    def test_ast_d75_and_decoupling(self) -> None:
        src_path = Path(__file__).resolve().with_name("c8_macro_or_c2.py")
        src = src_path.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], {"pandas", "time", "zoneinfo", "pytz", "calendar", "e08_backtest"})
                    self.assertFalse(alias.name.startswith("quant_lib.exits"))
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                self.assertNotIn(mod.split(".")[0], {"pandas", "time", "zoneinfo", "pytz", "calendar", "e08_backtest"})
                self.assertFalse(mod.startswith("quant_lib.exits"))
        for bad_tok in ("max_gap", "dt_hours", "weekday", "source_time"):
            self.assertNotIn(bad_tok, src.lower())

    def test_mirror_scale_and_causal_truncation(self) -> None:
        bars = list(data_adapter.bars(PROJECT_ROOT, "KQ.i@CZCE.OI", "3m", limit=0, contract_id="tianqin:KQ.i@CZCE.OI")["bars"])
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        j0 = int(np.where(times == 1795467780)[0][0])
        sub = bars[max(0, j0 - 600) : j0 + 25]
        o, h, l, c = r171.bars_to_arrays(sub)
        tick = 1.0

        orig = c8_eng.scan_c8_macro_or_c2(o, h, l, c, "3m", tick=tick)
        k_big = 1_000_000_000.0
        mir = c8_eng.scan_c8_macro_or_c2(k_big - o, k_big - l, k_big - h, k_big - c, "3m", tick=tick)
        self.assertEqual([(r["j"], -r["side"], r["scale_key"]) for r in mir], [(r["j"], r["side"], r["scale_key"]) for r in orig])

        scale = 3.7
        sc = c8_eng.scan_c8_macro_or_c2(o * scale, h * scale, l * scale, c * scale, "3m", tick=tick * scale)
        self.assertEqual([(r["j"], r["side"], r["scale_key"]) for r in sc], [(r["j"], r["side"], r["scale_key"]) for r in orig])
        for a, b in zip(orig, sc):
            self.assertAlmostEqual(a["stop_ticks"], b["stop_ticks"], places=9)

        # Causal right truncation check on 4 cut points around anchor
        j_local = j0 - max(0, j0 - 600)
        for cut_rel in (j_local - 5, j_local + 1, j_local + 5, len(c)):
            sub_hits = c8_eng.scan_c8_macro_or_c2(o[:cut_rel], h[:cut_rel], l[:cut_rel], c[:cut_rel], "3m", tick=tick)
            expected = [(r["j"], r["side"], r["scale_key"]) for r in orig if r["j"] < cut_rel - 1]
            got = [(r["j"], r["side"], r["scale_key"]) for r in sub_hits]
            self.assertEqual(got, expected, f"Causal drift at cut_rel={cut_rel}")

    def test_parity_vs_run222_and_three_anchors(self) -> None:
        cost_table = r172.r147.r123.load_full_cost_table()
        anchors = [
            ("S-0744", "KQ.i@CZCE.OI", "tianqin:KQ.i@CZCE.OI", "3m", 1795467780, -1),
            ("S-0584", "KQ.i@GFEX.lc", "tianqin:KQ.i@GFEX.lc", "60m", 1761123600, 1),
            ("S-0746", "KQ.i@CFFEX.IM", "tianqin:KQ.i@CFFEX.IM", "3m", 1795606020, -1),
        ]
        for sid, sym, cid, tf, jt, sd in anchors:
            tick = float(cost_table[sym.split("@", 1)[1]]["tick"])
            bars = list(data_adapter.bars(PROJECT_ROOT, sym, tf, limit=0, contract_id=cid)["bars"])
            times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            j0 = int(np.where(times == jt)[0][0])
            off = max(0, j0 - 500)
            sub = bars[off:]
            j0s = j0 - off
            o, h, l, c = r171.bars_to_arrays(sub)

            hits = c8_eng.scan_c8_macro_or_c2(o, h, l, c, tf, tick=tick, min_stop_ticks=8.0)
            self.assertTrue(any(r["side"] == sd and abs(int(r["j"]) - j0s) <= 2 for r in hits), f"Anchor miss {sid}")

            # Parity vs r219/r222 on full slice
            ch = r172.r147.r123.prepare_chart_arrays(sub)
            ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
            cons_fsm.scan_consolidation_fsm(ctx_mp)
            fsm_by_f = {f: s_fsm.scan_single_ma_s_fsm(ctx_mp, f) for f in (5, 10, 20)}
            by_sc = {}
            for sk in ("10_20_35", "5_10_20", "20_35_60"):
                evs = eng3.scan_v3_unified(ctx_mp, sk, variant="V3b_RoleAndBar")
                lst = []
                for ev in evs:
                    jv, ev_sd, tpk = int(ev["j"]), int(ev["side"]), int(ev["t_pk"])
                    if not (0 <= jv < len(sub) - 1) or tpk < 0 or tpk > jv:
                        continue
                    sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk, jv, ev_sd, tick)
                    if float(rk_v / tick) < 8.0:
                        continue
                    lst.append({"j": jv, "side": ev_sd, "sl": sl_v, "risk": rk_v, "ev": ev})
                by_sc[sk] = lst
            seen = set()
            ref_hits = []
            for sk in ("10_20_35", "5_10_20", "20_35_60"):
                for raw in by_sc[sk]:
                    key = (raw["j"], raw["side"])
                    if key in seen:
                        continue
                    seen.add(key)
                    ev = raw["ev"]
                    jv, ev_sd = raw["j"], raw["side"]
                    feats = r219._extract_features(ctx_mp, ev)
                    mpos = r219._classify_macro_pos(ch, jv, ev_sd)
                    wave_c = int(np.max(fsm_by_f[int(ev["f"])][ev_sd]["wave_num"][max(0, jv - 2) : jv + 1]))
                    if not r222._passes_c8_nobar_superset(feats, tf, mpos, wave_c):
                        continue
                    c_info = cons_fsm.evaluate_bar_consolidation(ctx_mp, jv, side=ev_sd)
                    is_c2 = bool(c_info["state_code"] == cons_fsm.STATE_C2_POST_CONS_DEPARTURE and c_info["same_dir"] and int(c_info["cons_len"]) >= 10)
                    if r222._passes_part_a({"tf": tf, "macro_pos": mpos, "is_c2_cons": is_c2, "feats": feats}, "C8_MacroOrC2"):
                        ref_hits.append((jv, ev_sd, str(ev["scale_key"])))
            ref_hits.sort(key=lambda x: (x[0], -x[1]))
            new_hits = [(r["j"], r["side"], r["scale_key"]) for r in hits]
            self.assertEqual(new_hits, ref_hits, f"Parity mismatch vs Run 222 on {sid}")

            # Verify recipe routing: 3m -> EC4_Early6_Pre3R_MA3Cross, 60m -> Base
            self.assertEqual(strat_c8_3m.resolve_policy_for_tf("3m"), "EC4_Early6_Pre3R_MA3Cross")
            self.assertEqual(strat_c8_3m.resolve_policy_for_tf("60m"), "Base")


if __name__ == "__main__":
    unittest.main()
