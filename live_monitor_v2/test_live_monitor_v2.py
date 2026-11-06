"""Causal/ledger/SDK checks. All writable fixtures stay inside V2, then clean up."""
from __future__ import annotations
import sys
sys.dont_write_bytecode=True
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from live_monitor_v2.paper_ledger_v2 import PaperLedger
from live_monitor_v2.dual_signal_detector import build_snapshot_dataset, signals_from_frame
from live_monitor_v2.monitor_daemon_v2 import serial_df_to_completed_bars, seconds_until_next_5m_boundary, load_monitor_config
ROOT=Path(__file__).resolve().parents[1]

def bars(n=305):
    return [{"time":100000+i*300,"source_time":f"2026-01-01T00:00:00+08:00","open":100.,"high":101.,"low":99.,"close":100.,
             "bar_open_time":100000+i*300,"bar_close_time":100300+i*300,"is_complete":True,"gap_before":False} for i in range(n)]

def signal(row, direction="long", tier="tier1_action"):
    return {"signal_id":"v2_test_"+str(row["time"])+direction,"signal_time":row["time"],"signal_close_time":row["bar_close_time"],
            "symbol":"TEST","contract_id":"test:TEST","name":"测试","timeframe":"5m","direction":direction,
            "signal_source_time":row["source_time"],"signal_close":row["close"],"tier":tier,"engine_source":"aesthetic_sweet"}

class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/"live_monitor_v2/state",prefix="unit-")
        self.ledger=PaperLedger(Path(self.tmp.name))
    def tearDown(self):self.tmp.cleanup()
    def test_freeze_300_no_future_and_repeat_immutable(self):
        bs=bars();sig=signal(bs[-1]);self.ledger.register_signal_and_snapshot(sig,bs)
        path=self.ledger.snapshots_dir/(sig["signal_id"]+".json");before=path.read_bytes()
        self.ledger.mark_reviewed(sig["signal_id"],review_note="保留")
        self.ledger.register_signal_and_snapshot(sig,bs+[dict(bs[-1],time=999999)])
        self.assertEqual(before,path.read_bytes());self.assertEqual(len(json.loads(before)["bars"]),300)
        self.assertEqual(len(self.ledger.load_signals()),1);self.assertEqual(self.ledger.load_signals()[0]["review_note"],"保留")
        self.assertEqual(len(json.loads(before)["ma"]["MA168"]),138)
    def test_next_open_not_confirmation_close_and_replay_idempotent(self):
        bs=bars(3);sig=signal(bs[0]);self.ledger.register_signal_and_snapshot(sig,bs[:1])
        self.ledger.update_open_positions_for_slot("TEST","5m",bs[:1]);self.assertEqual(len(self.ledger.load_positions()["pending_positions"]),1)
        bs[1].update(open=102.,high=103.,low=101.,close=102.)
        self.ledger.update_open_positions_for_slot("TEST","5m",bs[:2]);p=self.ledger.load_positions()["open_positions"][0]
        self.assertEqual(p["entry_price"],102.);before=copy.deepcopy(self.ledger.load_positions())
        self.ledger.update_open_positions_for_slot("TEST","5m",bs[:2]);after=self.ledger.load_positions()
        before.pop("updated_at",None);after.pop("updated_at",None);self.assertEqual(before,after)
    def test_conservative_close_skips_earlier_open(self):
        bs=bars(3);sig=signal(bs[0]);sig["signal_close_time"]=bs[2]["bar_open_time"]
        self.ledger.register_signal_and_snapshot(sig,bs[:1]);self.ledger.update_open_positions_for_slot("TEST","5m",bs[:2])
        self.assertEqual(len(self.ledger.load_positions()["pending_positions"]),1)
        self.ledger.update_open_positions_for_slot("TEST","5m",bs);self.assertEqual(self.ledger.load_positions()["open_positions"][0]["entry_time"],bs[2]["time"])
    def test_stop_uses_previous_mfe_and_gap_does_not_invent_fills(self):
        bs=bars(3);sig=signal(bs[0]);self.ledger.register_signal_and_snapshot(sig,bs[:1])
        bs[1].update(high=110.,low=99.,close=109.)
        self.ledger.update_open_positions_for_slot("TEST","5m",bs[:2]);self.assertEqual(len(self.ledger.load_positions()["open_positions"]),1)
        bs[2].update(open=108.,high=109.,low=103.,close=104.)
        self.ledger.update_open_positions_for_slot("TEST","5m",bs)
        self.assertAlmostEqual(self.ledger.load_positions()["closed_positions"][0]["exit_price"],105.)
    def test_explicit_gap_holds_for_review(self):
        bs=bars(2);sig=signal(bs[0]);self.ledger.register_signal_and_snapshot(sig,bs[:1]);bs[1]["gap_before"]=True
        self.ledger.update_open_positions_for_slot("TEST","5m",bs)
        pos=self.ledger.load_positions();self.assertEqual(len(pos["open_positions"]),0);self.assertEqual(pos["pending_positions"],[]);self.assertEqual(pos["cancelled_positions"][0]["status"],"CANCELLED_DATA_GAP")
    def test_interrupted_commit_recovers_signal_and_position_together(self):
        import live_monitor_v2.paper_ledger_v2 as module
        bs=bars(1);sig=signal(bs[0]);original=module._atomic_write_json
        def interrupt(path,value):
            if Path(path)==self.ledger.positions_path:raise OSError("simulated process interruption")
            return original(path,value)
        with patch.object(module,"_atomic_write_json",side_effect=interrupt):
            with self.assertRaises(OSError):self.ledger.register_signal_and_snapshot(sig,bs)
        self.assertTrue((self.ledger.state_dir/"ledger_transaction.json").exists())
        restarted=PaperLedger(self.ledger.state_dir)
        self.assertEqual(len(restarted.load_signals()),1)
        self.assertEqual(len(restarted.load_positions()["pending_positions"]),1)
        self.assertFalse((self.ledger.state_dir/"ledger_transaction.json").exists())
        restarted.register_signal_and_snapshot(sig,bs)
        self.assertEqual(len(restarted.load_positions()["pending_positions"]),1)

    def test_open_position_freezes_on_gap(self):
        bs=bars(3);sig=signal(bs[0]);self.ledger.register_signal_and_snapshot(sig,bs[:1])
        self.ledger.update_open_positions_for_slot("TEST","5m",bs[:2]);bs[2]["gap_before"]=True
        self.ledger.update_open_positions_for_slot("TEST","5m",bs)
        self.assertEqual(self.ledger.load_positions()["open_positions"][0]["status"],"UNRESOLVED_DATA_GAP")
        self.assertEqual(self.ledger.load_positions()["closed_positions"],[])

    def test_prepared_full_frame_matches_incremental_prefix_ledger(self):
        from e08_backtest.engine import prepare_series
        bs=bars(7);bs[1].update(high=110.,low=99.,close=109.);bs[2].update(open=108.,high=109.,low=103.,close=104.)
        other=PaperLedger(Path(self.tmp.name)/"prepared")
        sig=signal(bs[0]);self.ledger.register_signal_and_snapshot(sig,bs[:1]);other.register_signal_and_snapshot(sig,bs[:1])
        prepared=prepare_series(bs)
        for end in range(2,len(bs)+1):
            self.ledger.update_open_positions_for_slot("TEST","5m",bs[:end])
            other.update_open_positions_for_slot("TEST","5m",bs[:end],prepared=prepared)
        a=self.ledger.load_positions();b=other.load_positions()
        a.pop("updated_at",None);b.pop("updated_at",None);self.assertEqual(a,b)

    def test_string_false_not_a_gap(self):
        bs=bars(2);sig=signal(bs[0]);self.ledger.register_signal_and_snapshot(sig,bs[:1]);bs[1]["gap_before"]="False"
        self.ledger.update_open_positions_for_slot("TEST","5m",bs);self.assertEqual(len(self.ledger.load_positions()["open_positions"]),1)
    def test_watch_never_opens_and_future_snapshot_rejected(self):
        bs=bars(2);sig=signal(bs[0],tier="tier2_watch");self.ledger.register_signal_and_snapshot(sig,bs[:1]);self.ledger.update_open_positions_for_slot("TEST","5m",bs)
        self.assertEqual(self.ledger.load_positions()["open_positions"],[])
        with self.assertRaises(ValueError):self.ledger.register_signal_and_snapshot(signal(bs[1]),bs+[dict(bs[1],time=999999)])
    def test_batch_persists_once_and_concurrent_review(self):
        from concurrent.futures import ThreadPoolExecutor
        bs=bars(3)
        with self.ledger.batch():
            for b in bs:self.ledger.register_signal_and_snapshot(signal(b,tier="tier2_watch"),[b])
        with ThreadPoolExecutor(max_workers=3) as ex:list(ex.map(lambda b:self.ledger.mark_reviewed(signal(b)["signal_id"],review_note="ok"),bs))
        self.assertTrue(all(x["reviewed"] for x in self.ledger.load_signals()))

class LiveFrameSafetyTests(unittest.TestCase):
    setUp=LedgerTests.setUp
    tearDown=LedgerTests.tearDown
    def frame(self,rows):
        from e08_backtest.engine import prepare_series
        return {"dataset":{"bars":rows,"timeframe":"5m"},"prep":prepare_series(rows),"events":{},"close_times":[r["bar_close_time"] for r in rows]}
    def config(self):return {"symbols":[{"symbol":"TEST","contract_id":"test:TEST","name":"测试"}],"timeframes":["5m"],"htf_mapping":{}}
    def test_no_new_closed_bar_skips_ledger_and_ma(self):
        from live_monitor_v2.monitor_daemon_v2 import process_frames
        rows=bars(2);self.ledger.update_open_positions_for_slot("TEST","5m",rows)
        a=self.ledger.signals_path.read_bytes();b=self.ledger.positions_path.read_bytes()
        with patch.object(self.ledger,"batch",side_effect=AssertionError("unchanged slot must not transact")),patch("live_monitor_v2.dual_signal_detector.prepare_snapshot_ma",side_effect=AssertionError("unchanged slot must not rebuild MA")):
            hb=process_frames(self.config(),self.ledger,{("TEST","5m"):self.frame(rows)},mode="live_tianqin_5m_daemon")
        self.assertTrue(hb["slots"][0]["closed_bar_unchanged"]);self.assertEqual(a,self.ledger.signals_path.read_bytes());self.assertEqual(b,self.ledger.positions_path.read_bytes())
    def test_missing_sdk_window_cancels_pending_and_freezes_open(self):
        from live_monitor_v2.monitor_daemon_v2 import process_frames
        for make_open in (False,True):
            target=PaperLedger(Path(self.tmp.name)/str(make_open));old=bars(2);target.register_signal_and_snapshot(signal(old[0]),old[:1]);target.update_open_positions_for_slot("TEST","5m",old if make_open else old[:1])
            new=[{**b,"time":b["time"]+1000000,"bar_open_time":b["bar_open_time"]+1000000,"bar_close_time":b["bar_close_time"]+1000000} for b in bars(3)]
            process_frames(self.config(),target,{("TEST","5m"):self.frame(new)},mode="live_tianqin_5m_daemon")
            value=target.load_positions()
            if make_open:self.assertEqual(value["open_positions"][0]["status"],"UNRESOLVED_DATA_GAP")
            else:self.assertEqual(value["cancelled_positions"][0]["status"],"CANCELLED_DATA_GAP")
            self.assertEqual(value["closed_positions"],[])
    def test_cursor_only_transaction_does_not_rewrite_signal_index(self):
        rows=bars(2);self.ledger.update_open_positions_for_slot("TEST","5m",rows[:1]);before=self.ledger.signals_path.stat().st_mtime_ns
        self.ledger.update_open_positions_for_slot("TEST","5m",rows)
        self.assertEqual(before,self.ledger.signals_path.stat().st_mtime_ns)

class SdkAndScopeTests(unittest.TestCase):
    def test_serial_tail_exclusion_ns_and_close(self):
        import pandas as pd
        stamp=1793450000
        rows=[{"id":i,"datetime":(stamp+i*300)*10**9,"open":100,"high":102,"low":99,"close":101,"volume":2} for i in range(3)]
        out=serial_df_to_completed_bars(pd.DataFrame(rows),"5m")
        self.assertEqual(len(out),2);self.assertEqual(out[-1]["bar_close_time"],stamp+600)
        self.assertEqual(out[-1]["time"],stamp+300+28800)
    def test_scope_is_real_15_and_no_noise(self):
        cfg=load_monitor_config();self.assertEqual(len(cfg["symbols"]),15);self.assertNotIn("1m",cfg["timeframes"]);self.assertEqual(seconds_until_next_5m_boundary(5,current=600),305)

class CausalityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from e08_backtest.dual_engine import load_resources,load_dataset,detect_frame
        cls.resources=load_resources(ROOT)
        ds=load_dataset(ROOT,"KQ.i@DCE.p","30m")
        # A bounded actual-data slice keeps this test fast while preserving a full causal warmup.
        ds={**ds,"bars":ds["bars"][-1800:]};cls.ds=ds;cls.frame=detect_frame(ds,cls.resources)
    def test_detector_prefix_matches_full(self):
        from e08_backtest.dual_engine import detect_frame
        cutoff=1300;prefix=detect_frame({**self.ds,"bars":self.ds["bars"][:cutoff]},self.resources)
        expected={k:v for k,v in self.frame["events"].items() if k[0]<cutoff}
        self.assertEqual(prefix["events"],expected)
    def test_cached_full_ma_and_prepared_prefix_equal_causal_recomputation(self):
        from live_monitor_v2.dual_signal_detector import prepare_snapshot_ma
        full=self.ds["bars"];cache=prepare_snapshot_ma(full)
        for end in (500,1000,1300):
            meta={"symbol":"p","contract_id":"tianqin:KQ.i@DCE.p","name":"p","timeframe":"30m","signal_id":"causal"}
            actual=build_snapshot_dataset(full[:end],ma_cache=cache,**meta)
            expected=build_snapshot_dataset(full[:end],**meta)
            self.assertEqual(actual,expected)
        changed=[dict(b) for b in full]
        for row in changed[1300:]:row.update(close=row["close"]*1.1,high=row["high"]*1.1)
        future_cache=prepare_snapshot_ma(changed)
        self.assertEqual(build_snapshot_dataset(full[:1000],ma_cache=cache,**meta),build_snapshot_dataset(full[:1000],ma_cache=future_cache,**meta))

    def test_three_sources_and_missing_highway_blocks(self):
        rows=bars(305);item={"symbol":"TEST","contract_id":"test:TEST","name":"测试"}
        fake={"dataset":{"bars":rows,"timeframe":"5m"},"prep":{"A":[1.]*305},"close_times":[r['bar_close_time'] for r in rows],"events":{}}
        for i,(aa,bb) in enumerate(((True,True),(False,True),(True,False)),302):
            fake["events"][(i,1)]={"t":i,"direction":"long","a_action":aa,"b_action":bb,"engine_source":"double_resonance" if aa and bb else "e08_adaptive" if bb else "aesthetic_sweet","aesthetic_metrics":{},"veto_reasons":[]}
        out=signals_from_frame(fake,None,item=item,timeframe="5m")
        self.assertEqual({r["engine_source"] for r in out},{"double_resonance","e08_adaptive","aesthetic_sweet"})
        self.assertTrue(all(r["tier"]=="tier2_watch" for r in out));self.assertTrue(all("htf_ma20_slope_or_ma_order_not_aligned" in r["veto_reasons"] for r in out))

from live_monitor_v2.test_web_v2 import WebV2Tests

if __name__=="__main__":unittest.main()
