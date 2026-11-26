"""Unit, AST purity, mirror/truncation invariance & Gate-1 anchor tests for `scurve_evolved_v2`."""
from __future__ import annotations

import ast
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
from quant_lib.entries.s_curve.scurve_evolved_v2 import (  # noqa: E402
    EVO_TIER_A_V2_ALIGNED,
    EVO_TIER_B_V2_EARLY_REV,
    EVO_TIER_C_IT_REFINED,
    EVO_TIER_D_V4_G1,
    scan_scurve_evolved_v2,
)
from quant_lib.regimes.multi_ma_s_fsm.gate1_samples_check import _parse_ui_ts, _resolve_str_sample  # noqa: E402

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


class TestScurveEvolvedV2(unittest.TestCase):
    def test_ast_purity_and_v1_sha_unchanged(self) -> None:
        path = _ROOT / "quant_lib/entries/s_curve/scurve_evolved_v2.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        doc = ast.get_docstring(tree) or ""
        self.assertGreater(len(doc), 50)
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

        v1_sha = hashlib.sha256((_ROOT / "quant_lib/entries/s_curve/scurve_evolved_v1.py").read_bytes()).hexdigest()[:12]
        self.assertEqual(v1_sha, "f048033c3117")

    def test_mirror_and_causal_truncation_invariance(self) -> None:
        bars = _load_bars("KQ.i@DCE.jm", "3m")[-900:]
        o, h, l, c = _bars_to_arrays(bars)

        for mode in ("gold_a_it", "aligned_a_it_g1"):
            res_o = scan_scurve_evolved_v2(o, h, l, c, mode=mode, min_j=200)
            res_m = scan_scurve_evolved_v2(1e9 - o, 1e9 - l, 1e9 - h, 1e9 - c, mode=mode, min_j=200)
            sig_o = sorted((ev["j"], ev["side"], ev["evo_tier"], ev["scale"], ev["track"]) for ev in res_o["events"])
            sig_m = sorted((ev["j"], -ev["side"], ev["evo_tier"], ev["scale"], ev["track"]) for ev in res_m["events"])
            self.assertEqual(sig_o, sig_m, f"mirror mismatch for mode={mode}")

            for cut in (420, 650, 820):
                res_c = scan_scurve_evolved_v2(o[:cut], h[:cut], l[:cut], c[:cut], mode=mode, min_j=200)
                exp_c = [(ev["j"], ev["side"], ev["evo_tier"]) for ev in res_o["events"] if ev["j"] < cut]
                got_c = [(ev["j"], ev["side"], ev["evo_tier"]) for ev in res_c["events"]]
                self.assertEqual(got_c, exp_c, f"causal mismatch mode={mode} cut={cut}")

    def test_sample_tiers_across_gold_and_g1_modes(self) -> None:
        # 1. S-0005 -> Tier A
        m_05 = _resolve_str_sample("STR-V2-0012/S-0005")
        bs_lc = _load_bars("KQ.i@GFEX.lc", m_05["tf"])
        ts_lc = np.array([int(b["time"]) for b in bs_lc], dtype=np.int64)
        j_lc = int(np.argmin(np.abs(ts_lc - int(m_05["anchor_ts"]))))
        sub_lc = bs_lc[max(0, j_lc - 400) : j_lc + 10]
        jr_lc = min(400, j_lc)
        res_lc = scan_scurve_evolved_v2(*_bars_to_arrays(sub_lc), mode="gold_a_it", min_j=200)
        self.assertTrue(any(ev["side"] == 1 and abs(ev["j"] - jr_lc) <= 2 and ev["evo_tier"] == EVO_TIER_A_V2_ALIGNED for ev in res_lc["events"]))

        # 2. S-0659 -> Tier B in full_ab_it, absent in gold_a_it
        m_659 = _resolve_str_sample("STR-V2-0012/S-0659")
        bs_oi = _load_bars("KQ.i@CZCE.OI", m_659["tf"])
        ts_oi = np.array([int(b["time"]) for b in bs_oi], dtype=np.int64)
        j_oi = int(np.argmin(np.abs(ts_oi - int(m_659["anchor_ts"]))))
        sub_oi = bs_oi[max(0, j_oi - 400) : j_oi + 10]
        jr_oi = min(400, j_oi)
        res_oi_full = scan_scurve_evolved_v2(*_bars_to_arrays(sub_oi), mode="full_ab_it", min_j=200)
        self.assertTrue(any(ev["side"] == -1 and abs(ev["j"] - jr_oi) <= 3 and ev["evo_tier"] == EVO_TIER_B_V2_EARLY_REV for ev in res_oi_full["events"]))

        # 3. JM 5m 22:55 -> Tier C_IT in gold_a_it
        bs_jm5 = _load_bars("KQ.i@DCE.jm", "5m")[-600:]
        ts_jm5 = np.array([int(b["time"]) for b in bs_jm5], dtype=np.int64)
        jj5 = int(np.argmin(np.abs(ts_jm5 - int(_parse_ui_ts("2026-11-24 22:55")))))
        res_jm5 = scan_scurve_evolved_v2(*_bars_to_arrays(bs_jm5), mode="gold_a_it", min_j=200)
        self.assertTrue(any(ev["side"] == 1 and ev["j"] == jj5 and ev["evo_tier"] == EVO_TIER_C_IT_REFINED for ev in res_jm5["events"]))

        # 4. JM 3m 09:45 & 14:39 -> Tier D_V4_G1 in aligned_a_it_g1
        bs_jm3 = _load_bars("KQ.i@DCE.jm", "3m")[-500:]
        ts_jm3 = np.array([int(b["time"]) for b in bs_jm3], dtype=np.int64)
        res_jm3 = scan_scurve_evolved_v2(*_bars_to_arrays(bs_jm3), mode="aligned_a_it_g1", min_j=200)
        for ts_str in ("2026-11-26 09:45", "2026-11-26 14:39"):
            jj = int(np.argmin(np.abs(ts_jm3 - int(_parse_ui_ts(ts_str)))))
            self.assertTrue(any(ev["side"] == 1 and ev["j"] == jj and ev["evo_tier"] == EVO_TIER_D_V4_G1 for ev in res_jm3["events"]), ts_str)


if __name__ == "__main__":
    unittest.main(verbosity=2)
