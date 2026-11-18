from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

import sys
HERE = Path(__file__).resolve().parent.parent
PROJECT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import live_monitor_bridge
import model_review
from server import _dataset_for_new_sample, bind_strategy_context, enrich_sample
from store import Store


class TestModelReview(unittest.TestCase):
    """Reads the live monitor state and market data read-only; cards, judgments and samples go to a temp research root.
    (Review datasets are content-addressed snapshots under runtime/state, which is a cache that never overwrites.)"""

    @classmethod
    def setUpClass(cls) -> None:
        events = model_review.live_events(PROJECT)
        if not events:
            raise unittest.SkipTest("no live monitor signals on disk")
        live_sigs = {s.get("signal_id") for s in json.loads((PROJECT / "live_monitor" / "state" / "signals_index.json").read_text(encoding="utf-8")).get("signals", [])}
        multi = [e for e in events if len(e["pairs"]) > 1 and any(p["signal_id"] in live_sigs for p in e["pairs"])]
        cls.event = (multi or events)[0]
        cls.sig_id = next((p["signal_id"] for p in cls.event["pairs"] if p["signal_id"] in live_sigs), cls.event["pairs"][0]["signal_id"])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Store(PROJECT, Path(self._tmp.name) / "research")
        self.sid = self.store.create("S-Trend test", "entry", "ma", [3, 5, 10, 20, 35, 60])["id"]
        self.mr = model_review.ModelReview(PROJECT, self.store.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _file(self, sample):
        return self.mr.file(self.event["id"], {"items": [{"strategy_id": self.sid, "sample": sample}]},
                            self.store, bind_strategy_context, enrich_sample, _dataset_for_new_sample)

    def test_events_are_merged_and_carry_their_own_engine_version(self) -> None:
        events = model_review.live_events(PROJECT)
        ids = [e["id"] for e in events]
        self.assertEqual(len(ids), len(set(ids)), "one card per symbol + micro bar + side")
        sigs = json.loads((PROJECT / "live_monitor" / "state" / "signals_index.json").read_text(encoding="utf-8"))["signals"]
        # live_events also merges the 3-gear candidates and drops filtered signals (counter-river, too-small stop),
        # so pairs no longer equal signals_index one-for-one. Merging must still never duplicate or invent a signal.
        known = ({s.get("signal_id") for s in sigs}
                 | {s.get("signal_id") for s in model_review._candidates_3gear_data(PROJECT)["signals"]}
                 | {s.get("signal_id") for s in model_review._shadow_ledger_data(PROJECT)["signals"]})
        pair_ids = [p["signal_id"] for e in events for p in e["pairs"]]
        self.assertEqual(len(pair_ids), len(set(pair_ids)), "each signal is in exactly one event")
        self.assertTrue(set(pair_ids) <= known, "every merged pair is a real monitor signal")
        run = (sigs[0].get("metrics") or {}).get("strategy_run")
        if run:
            ev = next(e for e in events if any(p["signal_id"] == sigs[0]["signal_id"] for p in e["pairs"]))
            self.assertEqual(ev["engine"]["run"], run, "the version comes from the signal, not the current config")

    def test_list_shows_results_without_judging(self) -> None:
        listed = self.mr.list_cards()
        self.assertTrue(all("result" in c for c in listed["cards"]), "no blind judging: results are always listed")
        self.assertTrue(all(c["status"] == "todo" for c in listed["cards"]))

    def test_card_shows_later_bars_and_the_model_trade_before_any_rating(self) -> None:
        card = self.mr.card(self.event["id"])
        self.assertTrue(card["revealed"])
        self.assertIn("model", card)
        self.assertIn("remark", card)
        self.assertGreater(card["datasets"]["micro"]["bars"][-1]["time"], self.event["signal_time"], "later bars are not hidden")
        self.assertEqual(len(card["micro"]["gates"]["env"]), len(card["micro"]["gates"]["kbar"]))
        self.assertGreater(len(card["micro"]["gates"]["env"]), model_review.GATE_BARS, "gate strips include post-trigger bars")
        self.assertIn("m35_carrier", card["micro"]["gates"])
        self.assertIn("min3_5ma", card["micro"]["gates"])
        # Question bookmark & clear
        qcard = self.mr.judge(self.event["id"], {"label": "question", "reasons": ["🚫 大周期压制/为何入场"], "note": "为何在大均线压制下做多？"})
        self.assertEqual(qcard["judgment"]["label"], "question")
        self.assertEqual(qcard["judgment"]["note"], "为何在大均线压制下做多？")
        listed_q = next(c for c in self.mr.list_cards()["cards"] if c["id"] == self.event["id"])
        self.assertEqual(listed_q["status"], "judged")
        self.assertEqual(listed_q["label"], "question")
        self.assertEqual(listed_q["note"], "为何在大均线压制下做多？")
        ccard = self.mr.judge(self.event["id"], {"label": "clear"})
        self.assertIsNone(ccard["judgment"])
        listed_c = next(c for c in self.mr.list_cards()["cards"] if c["id"] == self.event["id"])
        self.assertEqual(listed_c["status"], "todo")
        # Known at the decision bar: entry at the trigger, initial stop / 1R, the model's MA highlights.
        self.assertEqual(card["entry"]["time"], self.event["signal_time"])
        self.assertIsNotNone(card["entry"]["price"])
        self.assertIsNotNone(card["entry"]["stop0"])
        self.assertIsInstance(card["event"]["machine_pens"], list)
        for pen in card["event"]["machine_pens"]:
            self.assertLessEqual(pen["end_time"], self.event["signal_time"], "model highlights end at the signal bar")
        with self.assertRaises(ValueError):
            self.mr.judge(self.event["id"], {"label": "great"})
        for legacy_lbl in ("good", "bad", "soso"):
            with self.assertRaises(ValueError):
                self.mr.judge(self.event["id"], {"label": legacy_lbl})
        card = self.mr.judge(self.event["id"], {"label": "question", "reasons": ["🚫 大周期压制/为何入场"]})
        self.assertIn(card["model"]["source"], ("ledger", "resim (not in ledger)", "resim (ledger stale)"))
        row = next(r for r in card["remark"]["rows"] if r[0] == self.event["signal_time"])
        if card["model"]["source"] == "ledger" and card["model"]["status"] == "closed":
            self.assertAlmostEqual(float(card["model"]["R"]), row[3], delta=0.02, msg="ledger R = the run's own exit re-simulated")
        listed = next(c for c in self.mr.list_cards()["cards"] if c["id"] == self.event["id"])
        self.assertEqual(listed["status"], "judged")
        self.assertIn("result", listed)

    def test_remark_entry_must_be_in_range_and_bad_without_it_is_a_negative(self) -> None:
        with self.assertRaises(ValueError):
            self.mr.judge(self.event["id"], {"label": "question", "remark_entry_time": 1})
        # Legacy 'bad' records in judgments.jsonl remain readable for backward compatibility
        v, d, card = self.mr._frozen(self.event["id"])
        model_review._append(d / "judgments.jsonl", {"card_id": self.event["id"], "at": model_review._now(), "label": "bad", "reasons": [], "note": "", "remark_entry_time": None, "signal_ids": []})
        self.assertEqual([n["card_id"] for n in self.mr.negatives()["negatives"]], [self.event["id"]])
        later = next(r[0] for r in card["remark"]["rows"] if r[0] > self.event["signal_time"])
        model_review._append(d / "judgments.jsonl", {"card_id": self.event["id"], "at": model_review._now(), "label": "bad", "reasons": [], "note": "", "remark_entry_time": later, "signal_ids": []})
        self.assertEqual(self.mr.negatives()["negatives"], [], "a better entry marked means it is not a pure negative")

    def test_file_without_rating_needs_the_cards_own_frozen_dataset(self) -> None:
        card = self.mr.card(self.event["id"])
        draft = copy.deepcopy(live_monitor_bridge.get_signal_detail(PROJECT, self.sig_id)["enriched_draft"])
        draft.update(dataset_id=card["micro"]["dataset_id"], timeframe=card["micro"]["tf"], contract_id=self.event["contract_id"])
        draft.pop("outcome", None)
        with self.assertRaises(ValueError):
            self._file({**draft, "dataset_id": "tianqin:not-this-card"})
        res = self._file({**draft, "model_review": {"card_id": "forged"}})
        sample = self.store.samples(self.sid)[0]
        self.assertEqual(res["saved"][0]["sample_id"], sample["id"])
        self.assertEqual(sample["outcome"], "pending")
        self.assertNotIn("model_review", sample, "saving a pattern to a strategy is independent of the signal card")
        self.assertEqual(sample["dataset_id"], card["micro"]["dataset_id"])
        listed = next(c for c in self.mr.list_cards()["cards"] if c["id"] == self.event["id"])
        self.assertEqual(listed["status"], "todo", "saving a chart sample to a strategy does not mark the signal card as filed")

    def test_bad_without_better_entry_is_not_filed_as_an_entry_sample(self) -> None:
        v, d, card = self.mr._frozen(self.event["id"])
        draft = copy.deepcopy(live_monitor_bridge.get_signal_detail(PROJECT, self.sig_id)["enriched_draft"])
        draft.update(dataset_id=card["micro"]["dataset_id"], timeframe=card["micro"]["tf"], contract_id=self.event["contract_id"])
        model_review._append(d / "judgments.jsonl", {"card_id": self.event["id"], "at": model_review._now(), "label": "bad", "reasons": [], "note": "", "remark_entry_time": None, "signal_ids": []})
        with self.assertRaises(ValueError):
            self._file(draft)
        self.assertEqual(self.store.samples(self.sid), [])

    def test_card_refreezes_until_its_later_bars_are_full(self) -> None:
        self.assertLess(model_review._age_sec(model_review._now()), 5)
        self.assertEqual(model_review._age_sec(None), float("inf"))
        _, d, frozen = self.mr._frozen(self.event["id"])
        path = self.mr._card_path(d, self.event["id"])
        stale = "2000-01-01T00:00:00+08:00"
        closed = {**frozen["model"], "status": "closed", "source": "ledger"}
        # a closed trade frozen with only a few later bars (e.g. stopped out right before a weekend) keeps growing
        short = {**frozen, "frozen_at": stale, "model": closed, "micro": {**frozen["micro"], "bars_after": 3}}
        model_review._atomic_write(path, short)
        _, _, again = self.mr._frozen(self.event["id"])
        self.assertNotEqual(again["frozen_at"], stale, "a card short of its later bars follows the market")
        self.assertIn(frozen["micro"]["dataset_id"], {**again.get("prior_datasets", {}), **model_review._card_datasets(again)},
                      "pens drawn on the earlier freeze can still be filed")
        # once the window is full and the trade closed, it stays frozen
        full = {**frozen, "frozen_at": stale, "model": closed, "micro": {**frozen["micro"], "bars_after": model_review.MICRO_AFTER}}
        model_review._atomic_write(path, full)
        _, _, kept = self.mr._frozen(self.event["id"])
        self.assertEqual(kept["frozen_at"], stale, "a full closed card stays frozen")

    def test_invalid_card_id_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.mr.card("../../etc")
        with self.assertRaises(KeyError):
            self.mr.card("live_KQ_i_NONE_10m_1700000000_long")

    def test_server_routes_exist(self) -> None:
        src = (HERE / "server.py").read_text(encoding="utf-8")
        for route in ('"/api/model-review/cards"', '"/api/model-review/negatives"', '["api","model-review","cards"]', 'parts[4]=="judgment"', 'parts[4]=="file"'):
            self.assertIn(route, src)

    def test_requirements_a_b_c_d_on_pulp_and_caustic_soda(self) -> None:
        events = model_review.live_events(PROJECT)
        # A & D2: 纸浆 2026-11-09 10:30 120m->30m
        sp_ev = next((e for e in events if "sp" in e["symbol"] and e["micro_tf"] == "30m" and e["trigger_dt"] == "2026-11-09 10:30"), None)
        if sp_ev is not None:
            sp_card = self.mr.card(sp_ev["id"])
            self.assertEqual(sp_card["fingerprint"]["river_state"], "counter_river_headwind")
            self.assertTrue(sp_card["fingerprint"]["is_surge"], "D2: 纸浆 2026-11-09 10:30 应识别为 is_surge=True (急涨撞板)")
            self.assertGreaterEqual(sp_card["fingerprint"]["macro_m20_slope5"], 0.45)
            self.assertGreaterEqual(sp_card["fingerprint"]["macro_sp20_35"], 0.35)
            self.assertEqual(sp_card["cohort_stats"]["cutoff_ts"], sp_ev["decision_time"])
            self.assertGreater(sp_card["cohort_stats"]["all_prior"]["n"], 0)
            self.assertIn("counter_river_headwind", sp_card["cohort_stats"]["river_comparison"])
            self.assertIn("counter_river_surge", sp_card["cohort_stats"]["river_comparison"])
            self.assertIn("counter_river_early", sp_card["cohort_stats"]["river_comparison"])
            self.assertIn("same_river_and_surge", sp_card["cohort_stats"])

        # B: 烧碱 2026-11-06 14:30 60m->15m
        sh_ev = next((e for e in events if "CZCE.SH" in e["symbol"] and e["micro_tf"] == "15m" and e["trigger_dt"] == "2026-11-06 14:30"), None)
        if sh_ev is not None:
            sh_card = self.mr.card(sh_ev["id"])
            post_stop = [r for r in sh_card["near_misses"] if r["kind"] == "post_stop" and "2026-11-06 21:" in r["dt"]]
            self.assertGreater(len(post_stop), 0, "烧碱止损后 21:15~22:45 反弹K线应出现在拦截台账中")
            self.assertTrue(any("f0" in r["failed_gates"] or "f2" in r["failed_gates"] for r in post_stop))
            self.assertIsInstance(sh_card["gate_opportunity_cost"], dict)
            self.assertGreater(len(sh_card["gate_opportunity_cost"]), 0)
            for gk, gstat in sh_card["gate_opportunity_cost"].items():
                self.assertNotIn("se_r", gstat, "D1: 单卡样本少不显示 ±SE")
                self.assertIn("run49_verdict", gstat, "D1: 门控机会成本引用 Run 49 全品种结论")
            # D1: Contiguous near_miss bars deduplicated (no two near_miss rows have adjacent rel_bar)
            nm_indices = [r["rel_bar"] for r in sh_card["near_misses"] if r["kind"] == "near_miss"]
            for a, b in zip(nm_indices, nm_indices[1:]):
                self.assertGreater(b - a, 1, "D1: 连续出现的 near_miss K线应只取第一根")
            # D1: Bars during active position without +2R breakeven are flagged in_position=True
            for r in sh_card["near_misses"]:
                self.assertIn("in_position", r)
                if 0 < r["rel_bar"] <= int(sh_card["model"].get("bars_held") or 0):
                    self.assertTrue(r["in_position"], "D1: 烧碱该单未达+2R保本即止损，持仓期间的K线必须标记为 in_position=True")

        # C & D & D3: Pre-outcome vs Post-outcome bookmark timing & Hypothesis lifecycle from hypotheses.json
        c_pre = self.mr.judge(self.event["id"], {
            "label": "question",
            "reasons": ["📉 离场过早/过晚疑问"],
            "note": "dM20 减速 E1 是否该过滤？",
            "judged_at_ts": int(self.event["signal_time"]) + 10,
        })
        self.assertEqual(c_pre["judgment"]["timing"], "pre_exit")
        self.assertEqual(c_pre["judgment"]["hypothesis_id"], "H-01")
        self.assertTrue(any(h["id"] == "H-01" and h["status"] == "falsified" for h in c_pre["matched_hypotheses"]))
        listed = self.mr.list_cards()
        self.assertIn("intuition_stats", listed)
        self.assertIn("hypotheses", listed)
        self.assertGreaterEqual(listed["intuition_stats"]["pre_exit_marked"]["n"], 0)
        # D3: Verify hypotheses registry file and H-02 status
        self.assertFalse(hasattr(model_review, "HYPOTHESES"), "D3: HYPOTHESES 硬编码常量应从 model_review.py 移除")
        reg_path = PROJECT / "strategy-research-v2" / "MR-模型复盘" / "hypotheses.json"
        self.assertTrue(reg_path.is_file(), "D3: 独立假说注册文件应存在")
        hyps = listed["hypotheses"]
        self.assertGreaterEqual(len(hyps), 4)
        for h in hyps:
            self.assertIn(h["status"], ("falsified", "candidate", "validated", "merged", "tested_pending_review"))  # tested_pending_review: added in hypotheses.json 2026-11-12
            self.assertIn("run_link", h)
            self.assertIn("merged_to_live", h)
            self.assertIn("last_reviewed_at", h)
        h02 = next(h for h in hyps if h["id"] == "H-02")
        # The registry is live (H-02 was merged into live on 2026-11-12): check consistency, not a fixed state.
        self.assertEqual(h02["merged_to_live"], h02["status"] == "merged")
        if h02["status"] == "candidate":
            self.assertIn("候选 · 待前向验证 · 未并入实盘", h02["status_cn"])
        # Clear back to todo
        self.mr.judge(self.event["id"], {"label": "clear"})

    def test_p2_timing_reset_on_clear_and_live_ledger_check(self) -> None:
        events = model_review.live_events(PROJECT)
        led = model_review._ledger_by_signal(PROJECT)
        closed_ev = next(e for e in events if (model_review._model_from_ledger(e, led) or {}).get("status") == "closed")
        cid = closed_ev["id"]

        # Case 1: Mark pre_exit -> clear -> mark again after exit (without explicit judged_at_ts) must be post_exit
        c1 = self.mr.judge(cid, {
            "label": "question",
            "note": "持仓中打标",
            "judged_at_ts": int(closed_ev["signal_time"]) + 10,
        })
        self.assertEqual(c1["judgment"]["timing"], "pre_exit")
        self.mr.judge(cid, {"label": "clear"})
        c2 = self.mr.judge(cid, {"label": "question", "note": "平仓后重标"})
        self.assertEqual(c2["judgment"]["timing"], "post_exit", "clear 之后重新打标不得沿用旧的 pre_exit")
        self.mr.judge(cid, {"label": "clear"})

        # Case 2: Frozen card cached as 'open' (within 300s), but live positions.json is already closed -> must be post_exit
        _, d, frozen = self.mr._frozen(cid)
        path = self.mr._card_path(d, cid)
        stale_open = {
            **frozen,
            "frozen_at": model_review._now(),
            "model": {**frozen["model"], "status": "open", "source": "resim (not in ledger)", "exit_time": None},
        }
        model_review._atomic_write(path, stale_open)
        c3 = self.mr.judge(cid, {"label": "question", "note": "平仓后5分钟内打标"})
        self.assertEqual(c3["judgment"]["timing"], "post_exit", "实时 positions.json 已平仓时，即使冻结卡片未刷新也应判为 post_exit")
        self.mr.judge(cid, {"label": "clear"})


class TestStaleLedger(unittest.TestCase):
    """ZPJ 2026-11-10: a 沪锡 5m short showed 'open +0.10R' from the 14:55 ledger snapshot after the night bars
    had already closed it. An open ledger trade older than the newest complete bar must not be shown as current."""

    def test_open_ledger_trade_behind_the_newest_bar_is_stale(self) -> None:
        open_led = {"source": "ledger", "status": "open", "last_time": 1794322500, "R": 0.102}
        self.assertTrue(model_review._ledger_stale(open_led, 1794349800))
        self.assertFalse(model_review._ledger_stale(open_led, 1794322500), "up to date with the newest bar")
        self.assertFalse(model_review._ledger_stale({**open_led, "status": "closed"}, 1794349800), "closed trades are final")
        self.assertFalse(model_review._ledger_stale({**open_led, "source": "resim (not in ledger)"}, 1794349800))
        self.assertFalse(model_review._ledger_stale(open_led, None), "no local bars: keep the ledger")
        self.assertFalse(model_review._ledger_stale(None, 1794349800))

    def test_open_bridge_row_keeps_its_last_bar_time(self) -> None:
        """ZPJ 2026-11-13: 棕榈油 10m long hit its stop at 14:30 but the card kept 'open' from the 11:20 ledger row.
        The live-monitor bridge stores an open trade's last evaluated bar in last_time (exit_time is blank while open);
        the card must read it, or the stale check above never fires."""
        led = {"S1": {"_status": "open", "entry_price": 9207.0, "sl_price": 9170.0, "risk_points": 37.0,
                      "exit_time": None, "last_time": 1794568800, "last_price": 9207.0}}
        model = model_review._model_from_ledger({"pairs": [{"signal_id": "S1"}]}, led)
        self.assertEqual(model["last_time"], 1794568800)
        self.assertTrue(model_review._ledger_stale(model, 1794581400))


if __name__ == "__main__":
    unittest.main()
