"""Unit, AST purity, mirror symmetry, causal truncation & sample behavior tests for `scurve_evolved_v1`."""
from __future__ import annotations

import ast
import datetime as dt
import hashlib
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
from quant_lib.entries.s_curve.scurve_evolved_v1 import (  # noqa: E402
    EVO_TIER_A_V2_ALIGNED,
    EVO_TIER_B_V2_EARLY_REV,
    EVO_TIER_C_FSM_REFINED,
    scan_scurve_evolved_v1,
)
from quant_lib.regimes.multi_ma_s_fsm.gate1_samples_check import _parse_ui_ts, _resolve_str_sample  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v5_ignition_refined import (  # noqa: E402
    eval_premature_5_10_20_guard,
    precompute_multi_s_v5_context,
)

_FORBIDDEN_IMPORTS = {"datetime", "time", "zoneinfo", "pytz", "pandas", "requests", "os", "subprocess"}
_FORBIDDEN_IDENTIFIERS = ("max_gap", "calendar", "weekend", "holiday", "tz_offset", "sl_price", "stop_loss", "tp_price")


def _load_bars(symbol: str, tf: str) -> List[Dict[str, Any]]:
    return list(data_adapter.bars(_ROOT, symbol, tf, limit=100000, contract_id=f"tianqin:{symbol}")["bars"])


def _bars_to_arrays(bars: List[Dict[str, Any]]):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class TestScurveEvolvedV1(unittest.TestCase):
    def test_no_exits_and_no_calendar_params(self) -> None:
        path = _ROOT / "quant_lib/entries/s_curve/scurve_evolved_v1.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        doc = ast.get_docstring(tree) or ""
        self.assertGreater(len(doc), 60)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], _FORBIDDEN_IMPORTS)
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertNotIn(top, _FORBIDDEN_IMPORTS)
                self.assertNotIn("exits", node.module)
            elif isinstance(node, ast.Name):
                low = node.id.lower()
                for bad in _FORBIDDEN_IDENTIFIERS:
                    self.assertNotIn(bad, low, f"Forbidden identifier {node.id}")

        v2_sha = hashlib.sha256((_ROOT / "quant_lib/entries/s_curve/v2_dual_track_engine.py").read_bytes()).hexdigest()[:12]
        self.assertEqual(v2_sha, "ab137549843c")

    def test_causal_truncation_and_mirror_symmetry(self) -> None:
        bars = _load_bars("KQ.i@DCE.jm", "3m")[-900:]
        o, h, l, c = _bars_to_arrays(bars)

        res_o = scan_scurve_evolved_v1(o, h, l, c, mode="full_abc", min_j=200)
        res_m = scan_scurve_evolved_v1(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c, mode="full_abc", min_j=200)
        sig_o = [(ev["j"], ev["side"], ev["evo_tier"], ev["scale"], ev["track"]) for ev in res_o["events"]]
        sig_m = [(ev["j"], -ev["side"], ev["evo_tier"], ev["scale"], ev["track"]) for ev in res_m["events"]]
        self.assertEqual(sorted(sig_o), sorted(sig_m))

        for cut in (420, 650, 820):
            res_c = scan_scurve_evolved_v1(o[:cut], h[:cut], l[:cut], c[:cut], mode="full_abc", min_j=200)
            exp_c = [(ev["j"], ev["side"], ev["evo_tier"]) for ev in res_o["events"] if ev["j"] < cut]
            got_c = [(ev["j"], ev["side"], ev["evo_tier"]) for ev in res_c["events"]]
            self.assertEqual(got_c, exp_c, f"Causal mismatch at cut={cut}")

    def test_evo1_preserves_s0659_and_blocks_jm_premature(self) -> None:
        # 1. STR-V2-0012/S-0659 (CZCE.OI 30m short): must survive Track-2 D4+D9 normalization in Tier B
        meta = _resolve_str_sample("STR-V2-0012/S-0659")
        self.assertIsNotNone(meta)
        bs_oi = _load_bars("KQ.i@CZCE.OI", meta["tf"])
        ts_oi = np.array([int(b["time"]) for b in bs_oi], dtype=np.int64)
        j_oi = int(np.argmin(np.abs(ts_oi - int(meta["anchor_ts"]))))
        sub_oi = bs_oi[max(0, j_oi - 400) : j_oi + 10]
        jr_oi = min(400, j_oi)
        res_oi = scan_scurve_evolved_v1(*_bars_to_arrays(sub_oi), mode="full_abc", min_j=200)
        hits_oi = [ev for ev in res_oi["events"] if ev["side"] == -1 and abs(ev["j"] - jr_oi) <= 3]
        self.assertTrue(
            any(ev["evo_tier"] == EVO_TIER_B_V2_EARLY_REV and ev["d4_d9_normalized"] for ev in hits_oi),
            (hits_oi, res_oi["vetoed_v2"]),
        )

        # 2. KQ.i@DCE.jm 3m [-1500:]: verify genuine V2 vetoed events are non-empty and never leak into active events
        bs_jm15 = _load_bars("KQ.i@DCE.jm", "3m")[-1500:]
        res_jm15 = scan_scurve_evolved_v1(*_bars_to_arrays(bs_jm15), mode="full_abc", min_j=200)
        self.assertGreater(len(res_jm15["vetoed_v2"]), 0)
        self.assertTrue(
            any(ev["eff_defects"] >= 2 or ev["is_premature_5_10_20"] for ev in res_jm15["vetoed_v2"]),
            res_jm15["vetoed_v2"],
        )
        active_keys = {(ev["j"], ev["side"], ev["scale"]) for ev in res_jm15["events"]}
        for vev in res_jm15["vetoed_v2"]:
            self.assertNotIn((vev["j"], vev["side"], vev["scale"]), active_keys)

        # 3. KQ.i@DCE.jm 3m [-500:]: premature guard True @ 09:30, zero active 5_10_20 long near 09:30 & 14:21,
        #    and 09:45 & 14:39 captured in Tier C (10_20_35)
        bs_jm = bs_jm15[-500:]
        ts_jm = np.array([int(b["time"]) for b in bs_jm], dtype=np.int64)
        o_jm, h_jm, l_jm, c_jm = _bars_to_arrays(bs_jm)
        ctx_jm_r = precompute_multi_s_v5_context(o_jm, h_jm, l_jm, c_jm)
        res_jm = scan_scurve_evolved_v1(o_jm, h_jm, l_jm, c_jm, mode="full_abc", min_j=200)

        jj_0930 = int(np.argmin(np.abs(ts_jm - int(_parse_ui_ts("2026-11-26 09:30")))))
        self.assertTrue(eval_premature_5_10_20_guard(ctx_jm_r, 1, jj_0930))

        for ts_str in ("2026-11-26 09:30", "2026-11-26 14:21"):
            jj = int(np.argmin(np.abs(ts_jm - int(_parse_ui_ts(ts_str)))))
            active_bad = [ev for ev in res_jm["events"] if ev["side"] == 1 and abs(ev["j"] - jj) <= 1 and ev["scale"] == "5_10_20"]
            self.assertEqual(active_bad, [], f"Premature trap {ts_str} was not blocked: {active_bad}")

        for ts_str in ("2026-11-26 09:45", "2026-11-26 14:39"):
            jj = int(np.argmin(np.abs(ts_jm - int(_parse_ui_ts(ts_str)))))
            hits = [ev for ev in res_jm["events"] if ev["side"] == 1 and ev["j"] == jj]
            self.assertTrue(any(ev["evo_tier"] == EVO_TIER_C_FSM_REFINED and ev["scale"] == "10_20_35" for ev in hits), hits)

    def test_mutual_complementarity_on_jm_and_s0005(self) -> None:
        # S-0005 -> Tier A with FSM consensus
        meta = _resolve_str_sample("STR-V2-0012/S-0005")
        self.assertIsNotNone(meta)
        bs_lc = _load_bars("KQ.i@GFEX.lc", meta["tf"])
        ts_lc = np.array([int(b["time"]) for b in bs_lc], dtype=np.int64)
        j_lc = int(np.argmin(np.abs(ts_lc - int(meta["anchor_ts"]))))
        sub_lc = bs_lc[max(0, j_lc - 400) : j_lc + 10]
        jr_lc = min(400, j_lc)
        res_lc = scan_scurve_evolved_v1(*_bars_to_arrays(sub_lc), mode="aligned_ac", min_j=200)
        hits_lc = [ev for ev in res_lc["events"] if ev["side"] == 1 and abs(ev["j"] - jr_lc) <= 2]
        self.assertTrue(any(ev["evo_tier"] == EVO_TIER_A_V2_ALIGNED and ev["has_fsm_consensus"] for ev in hits_lc), hits_lc)

        # JM 5m 22:55 -> Tier C (via v5 IT3_REFINED)
        bs_jm5 = _load_bars("KQ.i@DCE.jm", "5m")[-600:]
        ts_jm5 = np.array([int(b["time"]) for b in bs_jm5], dtype=np.int64)
        jj5 = int(np.argmin(np.abs(ts_jm5 - int(_parse_ui_ts("2026-11-24 22:55")))))
        res_jm5 = scan_scurve_evolved_v1(*_bars_to_arrays(bs_jm5), mode="aligned_ac", min_j=200)
        hits_jm5 = [ev for ev in res_jm5["events"] if ev["side"] == 1 and ev["j"] == jj5]
        self.assertTrue(any(ev["evo_tier"] == EVO_TIER_C_FSM_REFINED and ev["track"] == "v5_it3" for ev in hits_jm5), hits_jm5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
