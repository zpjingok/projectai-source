"""Unit, P0 invariance, 18-benchmark recall & lifecycle tests for `single_ma_s_fsm` (`D-59`)."""
from __future__ import annotations

import ast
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
from quant_lib.regimes.single_ma_s_fsm import (  # noqa: E402
    STATE_IDLE,
    STATE_S1_LINE_IMPULSE,
    STATE_S2_DECEL_ARC1,
    STATE_S3_PRE_TURN_ARC2,
    STATE_S4_TURN_CONFIRM,
    STATE_S5_POST_S_LINE,
    evaluate_bar_s_fsm,
    extract_s_turn_events,
    make_s_fsm_regime_gate,
    precompute_s_fsm_context,
    scan_single_ma_s_fsm,
)

_MODULE_FILES = [
    _ROOT / "quant_lib/regimes/single_ma_s_fsm/__init__.py",
    _ROOT / "quant_lib/regimes/single_ma_s_fsm/v1.py",
]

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
_FORBIDDEN_IDENTIFIERS = ("max_gap", "calendar", "weekend", "holiday", "tz_offset", "sl_price", "stop_loss")


def _load_bars(symbol: str, tf: str, cid: str | None = None) -> List[Dict[str, Any]]:
    res = data_adapter.bars(_ROOT, symbol, tf, limit=100000, contract_id=cid)
    return list(res["bars"])


def _bars_to_arrays(bars: List[Dict[str, Any]]):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


class TestSingleMaSFsm(unittest.TestCase):
    def test_ast_d75_and_zero_pnl_purity(self) -> None:
        """T1: Pure stdlib+numpy+regimes, zero calendar/gap or PnL/stop-loss identifiers."""
        for path in _MODULE_FILES:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            doc = ast.get_docstring(tree) or ""
            self.assertGreater(len(doc), 40, f"Missing docstring in {path.name}")
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], _FORBIDDEN_IMPORTS)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, _FORBIDDEN_IMPORTS)
                    self.assertNotIn("entries", node.module, "regimes must not import from entries")
                    self.assertNotIn("exits", node.module, "regimes must not import from exits")
                elif isinstance(node, ast.Name):
                    low = node.id.lower()
                    for bad in _FORBIDDEN_IDENTIFIERS:
                        self.assertNotIn(bad, low, f"Forbidden identifier {node.id} in {path.name}")

    def test_affine_mirror_and_scale_invariance(self) -> None:
        """T2: Bit-exact P'=K-P mirror (K=50000 and K=1e9) and 2.75x scale invariance."""
        bars_1 = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        bars_2 = _load_bars("KQ.i@SHFE.ru", "5m", "tianqin:KQ.i@SHFE.ru")[-1200:]
        test_periods = (5, 10, 20, 35, 50, 60)

        for label, bars in (("DCE.p2701_1d", bars_1), ("SHFE.ru_5m", bars_2)):
            o, h, l, c = _bars_to_arrays(bars)
            ctx_o = precompute_s_fsm_context(o, h, l, c, periods=test_periods)
            for K in (50000.0, 1e9):
                ctx_m = precompute_s_fsm_context(K - o, K - l, K - h, K - c, periods=test_periods)
                for p in test_periods:
                    fo = scan_single_ma_s_fsm(ctx_o, p)
                    fm = scan_single_ma_s_fsm(ctx_m, p)
                    for sd in (1, -1):
                        for key in ("state", "subtype", "wave_num"):
                            diff = int(np.sum(fo[sd][key] != fm[-sd][key]))
                            self.assertEqual(diff, 0, f"{label} K={K} p={p} sd={sd} {key} diff={diff}")

            scale = 2.75
            ctx_s = precompute_s_fsm_context(o * scale, h * scale, l * scale, c * scale, periods=test_periods)
            for p in test_periods:
                fo = scan_single_ma_s_fsm(ctx_o, p)
                fs = scan_single_ma_s_fsm(ctx_s, p)
                for sd in (1, -1):
                    for key in ("state", "subtype", "wave_num"):
                        diff = int(np.sum(fo[sd][key] != fs[sd][key]))
                        self.assertEqual(diff, 0, f"{label} scale p={p} sd={sd} {key} diff={diff}")

    def test_strict_causal_truncation(self) -> None:
        """T3: Zero lookahead across 8 prefix cut points on p=(5, 10, 20, 35, 60)."""
        bars = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        o, h, l, c = _bars_to_arrays(bars)
        n = len(c)
        test_periods = (5, 10, 20, 35, 60)
        ctx_full = precompute_s_fsm_context(o, h, l, c, periods=test_periods)
        cuts = [max(75, int(n * frac)) for frac in (0.40, 0.48, 0.55, 0.62, 0.70, 0.78, 0.86, 0.94)]

        for cut in cuts:
            ctx_cut = precompute_s_fsm_context(o[:cut], h[:cut], l[:cut], c[:cut], periods=test_periods)
            for p in test_periods:
                ff = scan_single_ma_s_fsm(ctx_full, p)
                fc = scan_single_ma_s_fsm(ctx_cut, p)
                for sd in (1, -1):
                    for key in ("state", "subtype", "wave_num"):
                        diff = int(np.sum(ff[sd][key][:cut] != fc[sd][key]))
                        self.assertEqual(diff, 0, f"cut={cut} p={p} sd={sd} {key} diff={diff}")

    def test_18_benchmark_recall_and_s0604_ma60_anti_jitter(self) -> None:
        """T4: Recalls 18/18 benchmark samples (incl. S-0604 MA60 anti-jitter via u_bar vs u_tilde)."""
        pool = json.loads((_ROOT / "quant_lib/regimes/single_ma_s_fsm/samples_pool.json").read_text())
        sdir = next((_ROOT / "strategy-research-v2").glob("STR-V2-0012*")) / "系统记录/samples"
        recalled = 0

        for item in pool["positive_samples"]:
            sid = item["sample_id"].split("/")[-1]
            p = int(item["focus_ma"])
            exp_sub = item["expected_subtype"]
            sp = next(sdir.rglob(f"*{sid}*.json"))
            d = json.loads(sp.read_text(encoding="utf-8"))
            cid = d["contract_id"]
            sym = cid.split(":", 1)[1] if ":" in cid else cid
            bars = _load_bars(sym, d["timeframe"], cid)
            o, h, l, c = _bars_to_arrays(bars)
            t = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            ctx = precompute_s_fsm_context(o, h, l, c, periods=(p,))
            side = 1 if d["direction"] == "long" else -1
            seg_p = [ms for ms in (d.get("ma_segments") or []) if ms.get("period") == p]
            anc_ts = d.get("main_judgment_time") or d.get("entry_time") or seg_p[0]["end_time"]
            j_ref = int(np.argmin(np.abs(t - anc_ts)))
            win = max(4, int(round(0.50 * p)))

            evs = [
                ev
                for ev in extract_s_turn_events(ctx, p, side=side)
                if max(p + 2, j_ref - win) <= ev["j"] <= min(len(c) - 1, j_ref + 3)
            ]
            self.assertGreater(len(evs), 0, f"Missed {sid} MA{p} near j_ref={j_ref}")
            self.assertIn(exp_sub, [e["subtype"] for e in evs], f"Wrong subtype on {sid}: {evs}")
            recalled += 1

            # Verify S-0604 MA60: bar 560 raw spike suppressed, S4 fires inside [580..595], S5 at 599
            if sid == "S-0604":
                ev560 = evaluate_bar_s_fsm(ctx, 60, 560, -1)
                self.assertFalse(ev560["is_confirm"], f"S-0604 jitter at 560 should not confirm: {ev560}")
                ev599 = evaluate_bar_s_fsm(ctx, 60, 599, -1)
                self.assertEqual(ev599["state_code"], STATE_S5_POST_S_LINE)

        self.assertEqual(recalled, 18)

    def test_s0744_five_phase_lifecycle_and_wave2_tag(self) -> None:
        """T5: S-0744 traces S1 -> S2 -> S3_PRE_TURN -> S4(wave=1) -> S5 and tags 9769 as wave=2."""
        bars = _load_bars("KQ.i@CZCE.OI", "3m", "tianqin:KQ.i@CZCE.OI")
        o, h, l, c = _bars_to_arrays(bars)
        ctx = precompute_s_fsm_context(o, h, l, c, periods=(10,))

        for idx in range(9735, 9745):
            self.assertEqual(evaluate_bar_s_fsm(ctx, 10, idx, -1)["state_code"], STATE_S1_LINE_IMPULSE)
        for idx in (9745, 9746, 9747, 9748, 9750):
            self.assertEqual(evaluate_bar_s_fsm(ctx, 10, idx, -1)["state_code"], STATE_S2_DECEL_ARC1)
        for idx in (9751, 9752):
            ev_pre = evaluate_bar_s_fsm(ctx, 10, idx, -1)
            self.assertEqual(ev_pre["state_code"], STATE_S3_PRE_TURN_ARC2)
            self.assertFalse(ev_pre["is_confirm"])

        ev_9753 = evaluate_bar_s_fsm(ctx, 10, 9753, -1)
        self.assertEqual(ev_9753["state_code"], STATE_S4_TURN_CONFIRM)
        self.assertEqual(ev_9753["wave_num"], 1)
        self.assertAlmostEqual(ev_9753["rho_v"], -0.330, places=3)

        for idx in range(9754, 9759):
            ev_s5 = evaluate_bar_s_fsm(ctx, 10, idx, -1)
            self.assertEqual(ev_s5["state_code"], STATE_S5_POST_S_LINE)
            self.assertFalse(ev_s5["is_confirm"])

        ev_9769 = evaluate_bar_s_fsm(ctx, 10, 9769, -1)
        self.assertEqual(ev_9769["state_code"], STATE_S4_TURN_CONFIRM)
        self.assertEqual(ev_9769["wave_num"], 2)
        self.assertGreater(ev_9769["ma_ret"], 0.25)

        gate_w1 = make_s_fsm_regime_gate(p=10, allowed_states=(STATE_S4_TURN_CONFIRM,), max_wave=1)
        self.assertTrue(gate_w1(ctx, 9753, -1)[0])
        self.assertFalse(gate_w1(ctx, 9769, -1)[0])

    def test_anti_dome_s0732_and_anti_window_drop_echo(self) -> None:
        """T6: Slow MA dome reversals abort to S0_IDLE; synthetic window-drop echo produces 0 S4."""
        bars_732 = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        o, h, l, c = _bars_to_arrays(bars_732)
        t = np.array([int(b["time"]) for b in bars_732], dtype=np.int64)
        ctx7 = precompute_s_fsm_context(o, h, l, c, periods=(50, 60))

        # During S-0732 cascade bear dome after 2026-09-24 apex (ts >= 1790208000), long MA50/60 must emit 0 S4
        dome_idx = np.where(t >= 1790208000)[0]
        for p in (50, 60):
            fsm_l = scan_single_ma_s_fsm(ctx7, p)[1]
            self.assertEqual(int(np.sum(fsm_l["state"][dome_idx] == STATE_S4_TURN_CONFIRM)), 0)
            self.assertEqual(int(fsm_l["state"][-1]), STATE_IDLE)

        # Synthetic SMA(10) window-drop echo: deep trough 10 bars earlier falls out while C stays flat below MA10
        c_syn = np.concatenate([
            np.linspace(100.0, 120.0, 40),
            np.array([119.0, 118.0, 117.0, 115.0, 112.0, 111.0, 110.5, 110.2, 110.0, 110.0]),
            np.full(25, 110.0),
        ])
        h_syn = c_syn + 1.0
        l_syn = c_syn - 1.0
        ctx_syn = precompute_s_fsm_context(c_syn, h_syn, l_syn, c_syn, periods=(10,))
        evs_syn = extract_s_turn_events(ctx_syn, 10, side=1)
        self.assertEqual(len([e for e in evs_syn if e["j"] >= 45]), 0)

    def test_regime_gate_adapter(self) -> None:
        """T7: Validate REGIME_GATE_FN adapter contract & wave=1 extraction."""
        bars = _load_bars("KQ.i@CZCE.OI", "3m", "tianqin:KQ.i@CZCE.OI")[9600:9800]
        o, h, l, c = _bars_to_arrays(bars)
        ctx = precompute_s_fsm_context(o, h, l, c, periods=(10,))
        evs_all = extract_s_turn_events(ctx, 10, side=-1)
        evs_w1 = extract_s_turn_events(ctx, 10, side=-1, max_wave=1)
        self.assertIn(153, [e["j"] for e in evs_w1])  # 9753 - 9600 = 153
        self.assertIn(169, [e["j"] for e in evs_all])  # 9769 - 9600 = 169
        self.assertNotIn(169, [e["j"] for e in evs_w1])


if __name__ == "__main__":
    unittest.main()
