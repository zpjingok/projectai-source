"""Tests for D-73 forward incubator plugin `cand_ma_spoon_v1_1.py`."""
from __future__ import annotations

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
for _p in (HERE, PROJECT_ROOT, RESEARCH_UI_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
from incubator.runner import update_incubator_ledgers  # noqa: E402
from incubator.strategies import cand_ma_spoon_v1_1 as spoon  # noqa: E402


class TestCandMaSpoonV11(unittest.TestCase):
    def test_causality_right_truncation(self) -> None:
        rng = random.Random(2026112101)
        tick = float(core.get_symbol_tick("KQ.i@DCE.p"))
        for tf in ("15m", "60m", "1d"):
            bars = (data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", tf, limit=2500, contract_id="tianqin:KQ.i@DCE.p").get("bars") or [])
            self.assertGreater(len(bars), 80)
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            cuts = sorted(rng.sample(range(50, len(bars)), 5))
            for side in (-1, 1):
                full_idx = [e["j"] for e in spoon.scan_ma_spoon_v1_1(o, h, l, c, tick, side)]
                for cut in cuts:
                    sub_idx = [
                        e["j"]
                        for e in spoon.scan_ma_spoon_v1_1(o[: cut + 1], h[: cut + 1], l[: cut + 1], c[: cut + 1], tick, side)
                    ]
                    self.assertEqual(sub_idx, [j for j in full_idx if j <= cut], f"Mismatch on {tf} side={side} cut={cut}")

    def test_exact_price_mirror_symmetry(self) -> None:
        for tf in ("15m", "60m", "1d"):
            bars = (data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", tf, limit=2500, contract_id="tianqin:KQ.i@DCE.p").get("bars") or [])
            self.assertGreater(len(bars), 80)
            k_off = max(float(b["high"]) for b in bars) + 20.0
            mirr_bars = [
                {
                    **b,
                    "open": k_off - float(b["open"]),
                    "high": k_off - float(b["low"]),
                    "low": k_off - float(b["high"]),
                    "close": k_off - float(b["close"]),
                }
                for b in bars
            ]
            orig = spoon.detect_signals("KQ.i@DCE.p", tf, bars, {})
            mirr = spoon.detect_signals("KQ.i@DCE.p", tf, mirr_bars, {})
            self.assertGreater(len(orig), 0)
            orig_pairs = sorted((s["sig_idx"], s["side"]) for s in orig)
            mirr_pairs = sorted((s["sig_idx"], -s["side"]) for s in mirr)
            self.assertEqual(orig_pairs, mirr_pairs, f"Mirror asymmetry on {tf}")

    def test_run168_round1_review_alignment(self) -> None:
        q_path = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/research_queues/run168_ma_spoon_exhaust_exit_r1.json"
        j_path = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/research_queues/run168_ma_spoon_exhaust_exit_r1.judgments.jsonl"
        q = json.loads(q_path.read_text(encoding="utf-8"))
        latest: dict[str, str | None] = {}
        for line in j_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            d = json.loads(line)
            cid = d["card_id"]
            if cid not in latest:
                latest[cid] = None
            if d.get("entry_rating") is not None:
                latest[cid] = d["entry_rating"]
            elif "entry_rating" in d and d.get("note") == "" and d.get("entry_rating") is None:
                latest[cid] = None

        good_kept, good_tot = 0, 0
        ng_kept, ng_tot = 0, 0
        for s in q["signals"]:
            rating = latest.get(s["signal_id"])
            sym, tf, ts = s["symbol"], s["timeframe"], int(s["signal_time"])
            trend_side = 1 if s["direction"] == "long" else -1
            bars = (data_adapter.bars(PROJECT_ROOT, sym, tf, limit=200000, contract_id=s["contract_id"]).get("bars") or [])
            j = {int(b["time"]): i for i, b in enumerate(bars)}[ts]
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            tick = float(core.get_symbol_tick(sym))
            evs = spoon.scan_ma_spoon_v1_1(o, h, l, c, tick, trend_side=trend_side, min_j=max(30, j - 5), cooldown=5)
            hit_pm1 = any(abs(e["j"] - j) <= 1 for e in evs)
            if rating == "good":
                good_tot += 1
                if hit_pm1:
                    good_kept += 1
            elif rating == "not_good":
                ng_tot += 1
                if hit_pm1:
                    ng_kept += 1

        self.assertEqual(ng_tot, 3)
        self.assertEqual(ng_kept, 0, f"Expected 0/3 not_good kept, got {ng_kept}/{ng_tot}")
        self.assertEqual(good_tot, 19)
        self.assertGreaterEqual(good_kept, 15)

    def test_incubator_runner_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            sdir = tpath / "strategies"
            sdir.mkdir()
            (sdir / "cand_ma_spoon_v1_1.py").write_text(Path(spoon.__file__).read_text(encoding="utf-8"), encoding="utf-8")
            state_dir = tpath / "state"
            cfg = {
                "symbols": [
                    {"symbol": "KQ.i@CZCE.SH", "contract_id": "tianqin:KQ.i@CZCE.SH", "name": "烧碱加权指数"},
                    {"symbol": "KQ.i@DCE.jm", "contract_id": "tianqin:KQ.i@DCE.jm", "name": "焦煤加权指数"},
                ],
                "timeframes": ["120m", "240m"],
                "lookback_bars": 900,
                "kline_length": 600,
            }
            res = update_incubator_ledgers(cfg, state_dir, None, strategies_dir=sdir)
            self.assertEqual(len(res["strategies"]), 1)
            self.assertEqual(res["strategies"][0]["id"], "cand_ma_spoon_v1_1")
            self.assertGreater(len(res["signals"]), 0)
            self.assertEqual(list((state_dir / "incubator").glob("*.md")), [])
            for sig in res["signals"]:
                ep = float(sig["entry"]["price"])
                sl = float(sig["entry"]["stop0"])
                if sig["direction"] == "long":
                    self.assertGreater(ep, sl)
                else:
                    self.assertLess(ep, sl)


if __name__ == "__main__":
    unittest.main()
