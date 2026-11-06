"""Frozen role/HTF semantics, conflict, identity and ledger isolation checks."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from live_monitor_v2.active_state import active_state, bind_ledger
from live_monitor_v2.strategy_policy_v3 import (POLICY_VERSION, event_decision,
    mtf_context, apply_action_conflicts)
from live_monitor_v2.test_live_monitor_v2 import bars, signal
from live_monitor_v2.paper_ledger_v2 import PaperLedger

ROOT=Path(__file__).resolve().parents[1]


def frame(tf="5m"):
    return {"dataset":{"timeframe":tf,"research_admission":{"allowed":True}},"close_times":[3600]}


def event(a=False,b=False,s=1):
    return {"t":0,"s":s,"direction":"long" if s==1 else "short","a_action":a,"b_action":b,"veto_reasons":[]}


def highway(side=1):
    n=64
    return {"dataset":{"timeframe":"60m","bars":[{"bar_close_method":"explicit"} for _ in range(n)],"research_admission":{"allowed":True}},
            "close_times":[i*60 for i in range(n)],
            "prep":{"M":{20:[100+side*i for i in range(n)],35:[90+side*i if side==1 else 110+side*i for i in range(n)],60:[80+side*i if side==1 else 120+side*i for i in range(n)]},
                    "contig_run":list(range(1,n+1)),"valid":[True]*n}}


class PolicyTests(unittest.TestCase):
    def test_role_matrix_and_raw_signals_unchanged(self):
        for tf in ("5m","10m","15m","30m"):
            for a,b in ((False,False),(True,False),(False,True),(True,True)):
                raw=event(a,b);before=copy.deepcopy(raw)
                d=event_decision(frame(tf),raw,{"htf_aligned":True})
                self.assertEqual(d["actionable"],b);self.assertEqual(raw,before)
                self.assertEqual(d["engine_source"]=="double_resonance",a and b)
        for tf in ("60m","120m","240m","1d","2d","4d","5d","8d","20d","1w","2w","1mo"):
            self.assertTrue(event_decision(frame(tf),event(True,False))["actionable"])
            self.assertFalse(event_decision(frame(tf),event(False,True))["actionable"])
        for tf in ("1m","3m"):
            self.assertFalse(event_decision(frame(tf),event(True,True),apply_htf=False)["actionable"])

    def test_htf_closed_boundary_strict_order_slope_and_mirror(self):
        for side in (1,-1):
            f=frame();h=highway(side);d=mtf_context(f,h,0,side)
            self.assertTrue(d["htf_aligned"]);self.assertEqual(d["htf_index"],60)
            self.assertEqual(d["htf_close_time"],3600)
            future=copy.deepcopy(h);future["prep"]["M"][20][61]=-999
            self.assertEqual(mtf_context(f,future,0,side),d)
            f["close_times"]=[3599];self.assertEqual(mtf_context(f,h,0,side)["htf_index"],59)
            h["prep"]["contig_run"][59]=59
            self.assertFalse(mtf_context(f,h,0,side)["htf_aligned"])
            f["close_times"]=[3600];h["prep"]["M"][20][60]=h["prep"]["M"][20][57]
            self.assertFalse(mtf_context(f,h,0,side)["htf_aligned"])

    def test_no_score_or_close_side_gate_and_missing_admission_blocks(self):
        f=frame();h=highway();h["dataset"]["bars"][60]["close"]=-99999
        self.assertTrue(mtf_context(f,h,0,1)["htf_aligned"])
        h["prep"]["M"][35][60]=h["prep"]["M"][20][60]
        self.assertFalse(mtf_context(f,h,0,1)["htf_aligned"])
        self.assertFalse(event_decision({"dataset":{"timeframe":"60m"}},event(True,True))["actionable"])

    def test_only_two_eligible_opposites_conflict(self):
        same=[{"t":3,"s":1,"actionable":True},{"t":3,"s":-1,"actionable":False}]
        apply_action_conflicts(same);self.assertTrue(same[0]["actionable"])
        same[1]["actionable"]=True;apply_action_conflicts(same)
        self.assertTrue(all(not s["actionable"] for s in same))

    def test_versioned_sid_snapshot_and_position(self):
        from live_monitor_v2.dual_signal_detector import signals_from_frame
        bs=bars(64);f={**frame("60m"),"prep":{"A":[1.]*64},"events":{(63,1):event(True,False)}}
        f["events"][(63,1)]["t"]=63;f["dataset"]["bars"]=bs
        f["close_times"]=[b["bar_close_time"] for b in bs]
        sig=signals_from_frame(f,None,item={"symbol":"TEST","contract_id":"test:TEST","name":"test"},timeframe="60m")[0]
        self.assertEqual(sig["policy_version"],POLICY_VERSION)
        with tempfile.TemporaryDirectory(dir=ROOT/"runtime/tests") as tmp:
            state=Path(tmp);bind_ledger(state,POLICY_VERSION);l=PaperLedger(state)
            l.register_signal_and_snapshot(sig,bs)
            self.assertEqual(l.load_positions()["pending_positions"][0]["policy_version"],POLICY_VERSION)
            snap=json.loads((state/l.load_signals()[0]["snapshot_path"]).read_text())
            self.assertEqual(snap["policy_version"],POLICY_VERSION)
            with self.assertRaises(ValueError):bind_ledger(state,"other")
            bad={**sig,"signal_id":"other","policy_version":"other"}
            with self.assertRaises(ValueError):l.register_signal_and_snapshot(bad,bs)
            wrong={**snap,"policy_version":"other"}
            with self.assertRaisesRegex(ValueError,"snapshot policy"):
                l.register_signal_and_snapshot({**sig,"signal_id":"other"},bs,snapshot=wrong)

    def test_pointer_default_and_traversal_rejection(self):
        with tempfile.TemporaryDirectory(dir=ROOT/"runtime/tests") as tmp:
            project=Path(tmp);control=project/"live_monitor_v2/state";control.mkdir(parents=True)
            self.assertEqual(active_state(project)[0],control)
            (control/"active_strategy.json").write_text(json.dumps({"schema":"live-monitor-v2-active/v1","policy_version":POLICY_VERSION,"state_path":"../../bad"}))
            with self.assertRaises(ValueError):active_state(project)

    def test_live_cutover_does_not_import_historical_signals_or_positions(self):
        from e08_backtest.engine import prepare_series
        from live_monitor_v2.monitor_daemon_v2 import process_frames
        bs=bars(305)
        f={**frame("60m"),"prep":prepare_series(bs),"events":{(304,1):{**event(True),"t":304}}}
        f["dataset"]["bars"]=bs;f["close_times"]=[b["bar_close_time"] for b in bs]
        cfg={"symbols":[{"symbol":"TEST","contract_id":"test:TEST","name":"test"}],"timeframes":["60m"],"live_start_utc":bs[-1]["bar_close_time"]}
        with tempfile.TemporaryDirectory(dir=ROOT/"runtime/tests") as tmp:
            ledger=PaperLedger(Path(tmp));bind_ledger(Path(tmp),POLICY_VERSION)
            process_frames(cfg,ledger,{("TEST","60m"):f},mode="live_tianqin_5m_daemon",lookback_bars=1)
            self.assertEqual(ledger.load_signals(),[])
            self.assertEqual(ledger.load_positions()["pending_positions"],[])
            self.assertEqual(ledger.load_positions()["open_positions"],[])

    def test_first_live_poll_collects_all_post_cutover_bars_not_only_tail(self):
        from e08_backtest.engine import prepare_series
        from live_monitor_v2.monitor_daemon_v2 import process_frames
        bs=bars(305)
        f={**frame("60m"),"prep":prepare_series(bs),"events":{(i,1):{**event(True),"t":i} for i in (302,303,304)}}
        f["dataset"]["bars"]=bs;f["close_times"]=[b["bar_close_time"] for b in bs]
        cfg={"symbols":[{"symbol":"TEST","contract_id":"test:TEST","name":"test"}],"timeframes":["60m"],"live_start_utc":bs[302]["bar_close_time"]}
        with tempfile.TemporaryDirectory(dir=ROOT/"runtime/tests") as tmp:
            ledger=PaperLedger(Path(tmp));bind_ledger(Path(tmp),POLICY_VERSION)
            process_frames(cfg,ledger,{("TEST","60m"):f},mode="live_tianqin_5m_daemon",lookback_bars=1)
            self.assertEqual({s["signal_time"] for s in ledger.load_signals()},{bs[303]["time"],bs[304]["time"]})

    def test_active_ledger_replay_and_missing_cutover_are_rejected_before_write(self):
        from live_monitor_v2.monitor_daemon_v2 import main
        with tempfile.TemporaryDirectory(dir=ROOT/"runtime/tests") as tmp:
            target=Path(tmp)/"not_created"
            with patch("live_monitor_v2.monitor_daemon_v2.active_state",return_value=(target,{"policy_version":POLICY_VERSION})):
                with self.assertRaisesRegex(RuntimeError,"historical replay"):main(["--replay-local"])
                with self.assertRaisesRegex(RuntimeError,"cutover"):main([])
            self.assertFalse(target.exists())

    def test_api_checks_manifest_and_rejects_stale_post_before_any_write(self):
        from live_monitor_v2.web_server_v2 import Workbench
        with tempfile.TemporaryDirectory(dir=ROOT/"runtime/tests") as tmp:
            project=Path(tmp);control=project/"live_monitor_v2/state";selected=control/"versions"/POLICY_VERSION
            selected.mkdir(parents=True);bind_ledger(selected,POLICY_VERSION)
            pointer={"schema":"live-monitor-v2-active/v1","policy_version":POLICY_VERSION,"state_path":str(selected.relative_to(project)),"live_start_utc":1.}
            target=control/"active_strategy.json";target.write_text(json.dumps(pointer))
            wb=Workbench(project);wb.assert_active_write()
            target.write_text(json.dumps({**pointer,"live_start_utc":2.}))
            for call in (lambda:wb.mark_reviewed("x",{}),lambda:wb.export("x",{}),lambda:wb.update_saved("x","x",{})):
                with self.assertRaisesRegex(RuntimeError,"active strategy changed"):call()
            target.write_text(json.dumps({**pointer,"policy_version":"wrong"}))
            with self.assertRaisesRegex(RuntimeError,"must match"):Workbench(project)
            historical=Workbench(project,state_dir=control)
            with self.assertRaisesRegex(RuntimeError,"active strategy changed"):historical.mark_reviewed("x",{})

    def test_pinned_resources_are_identical_and_tampering_never_falls_back(self):
        from live_monitor_v2.frozen_resources import load_policy_resources
        from live_monitor_v2.monitor_daemon_v2 import load_monitor_config
        cfg=load_monitor_config();actual=load_policy_resources(ROOT,cfg)
        frozen=json.loads((ROOT/"e08_backtest/runs/2026-11-02_06_双引擎全宇宙/runs/full-universe-v1/frozen_resources.json").read_text())
        self.assertEqual(actual["model"],frozen["model"]);self.assertEqual(actual["k_bundle"],frozen["k_bundle"])
        self.assertEqual(actual["resource_identity"]["template_count"],81)
        with self.assertRaisesRegex(ValueError,"fingerprint mismatch"):
            load_policy_resources(ROOT,{**cfg,"frozen_resources_sha256":"0"*64})
        with self.assertRaises(FileNotFoundError):
            load_policy_resources(ROOT,{**cfg,"frozen_resources_path":"live_monitor_v2/runtime/policies/missing.json"})
        with self.assertRaisesRegex(ValueError,"path and fingerprint"):
            load_policy_resources(ROOT,{})
        with tempfile.TemporaryDirectory(dir=ROOT/"runtime/tests") as tmp:
            state=Path(tmp);bind_ledger(state,POLICY_VERSION,actual["resource_identity"])
            bind_ledger(state,POLICY_VERSION,actual["resource_identity"])
            with self.assertRaisesRegex(ValueError,"resources mismatch"):
                bind_ledger(state,POLICY_VERSION,{"resources_sha256":"changed"})


if __name__=="__main__":unittest.main()
