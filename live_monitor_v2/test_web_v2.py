"""Real HTTP and real Store integration; all mutable evidence stays in V2 sandbox."""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import concurrent.futures
import copy
import hashlib
import shutil
import subprocess
import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from live_monitor_v2.paper_ledger_v2 import _atomic_write_json
from live_monitor_v2.web_server_v2 import API, PROJECT_ROOT, MonitorHTTPServer, Workbench, _research_modules, MA_META


class WebV2Tests(unittest.TestCase):
    def setUp(self):
        base = PROJECT_ROOT / "live_monitor_v2" / "runtime" / "tests"
        base.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="http-export-", dir=base)
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {"RESEARCH_FROZEN_DATASET_COMPRESSION": "0"})
        self.env.start()
        Store, _ = _research_modules(PROJECT_ROOT)
        self.store = Store(PROJECT_ROOT, self.root / "strategy-store")
        self.strategy = self.store.create("V2 isolated HTTP fixture", research_object="ma", focus_ma_periods=[5,20,60])
        self.workbench = Workbench(PROJECT_ROOT, self.root / "state", store_factory=lambda _: self.store)
        self.signal_id = "fixture-long-60m-001"
        self.rows = [{"time":1700000000+i*3600,"source_time":f"fixture:{i}","open":100+i/10,
                      "high":102+i/10,"low":99+i/10,"close":101+i/10,"is_complete":True,"gap_before":False}
                     for i in range(300)]
        digest = hashlib.sha256(json.dumps(self.rows,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()[:24]
        self.dataset = {"dataset_id":f"live_snapshot_v2:{self.signal_id}:{digest}","signal_id":self.signal_id, "contract_id":"tianqin:KQ.i@DCE.p",
                        "symbol":"p", "timeframe":"60m", "source":"synthetic_test_fixture", "source_paths":["test/fixture.csv"],
                        "source_manifest":{"batch_id":"fixture-not-market-data"},"time_basis":{"timezone":"Asia/Shanghai"},
                        "bars":self.rows,"ma_meta":MA_META,"ma":{m["key"]:[{"time":b["time"],"value":b["close"]-.05*(m["period"]-1)} for b in self.rows] for m in MA_META}}
        self.signal = {"signal_id":self.signal_id,"signal_time":self.rows[-1]["time"],"symbol":"p","name":"fixture 棕榈油",
                       "timeframe":"60m","contract_id":self.dataset["contract_id"],"dataset_id":self.dataset["dataset_id"],
                       "direction":"long","engine_source":"double_resonance","tier":"tier1_action","reviewed":False,
                       "snapshot_path":f"snapshots/{self.signal_id}.json", "prefilled_sample_draft":{
                           "direction":"long","main_judgment_time":self.rows[-1]["time"],"entry_time":self.rows[-1]["time"],
                           "ma_segments":[{"id":"s5","period":5,"start_time":self.rows[-4]["time"],"end_time":self.rows[-1]["time"],
                                           "semantic_role":"pullback_end_evidence","points":[{"value":999999}]}],"note":"fixture"}}
        _atomic_write_json(self.workbench.ledger.snapshots_dir / f"{self.signal_id}.json", self.dataset)
        self.workbench.ledger.save_signals([self.signal])
        self.server = MonitorHTTPServer(("127.0.0.1",0), self.workbench)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)
        self.env.stop()
        self.temp.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        hdr = {"Content-Type":"application/json", "X-Live-Monitor-V2-Token":self.workbench.csrf_token}
        if headers: hdr.update(headers)
        connection.request(method,path,body=json.dumps(body).encode() if body is not None else None,headers=hdr)
        response=connection.getresponse(); data=response.read()
        status=response.status; mime=response.getheader("Content-Type","")
        result=json.loads(data) if mime.startswith("application/json") else data.decode()
        connection.close()
        return status,result

    def test_real_http_summary_detail_and_redirect_only(self):
        status, summary=self.request("GET",API+"/summary")
        self.assertEqual(status,200); self.assertEqual(summary["counts"]["double_resonance"],1)
        self.assertEqual(summary["counts"]["tier1_action"],1)
        status,detail=self.request("GET",API+f"/signals/{self.signal_id}")
        self.assertEqual(status,200); self.assertEqual(len(detail["dataset"]["bars"]),300)
        self.assertEqual(detail["enriched_draft"]["entry_time"],self.signal["signal_time"])
        self.assertEqual(len(detail["ma_meta"]),9)
        segment=detail["enriched_draft"]["ma_segments"][0]
        self.assertNotEqual(segment.get("points"),[{"value":999999}])
        self.assertEqual(self.request("GET","/")[0],302)
        for path in ("/app_v2.js","/vendor/lightweight-charts.js"):
            self.assertEqual(self.request("GET",path)[0],404)

    def test_http_export_uses_real_store_freezes_source_and_remains_pending(self):
        status,result=self.request("POST",API+f"/signals/{self.signal_id}/export-to-strategy",{"strategy_id":self.strategy["id"],"note":"人工待核实"})
        self.assertEqual((status,result.get("already_exists")),(200,False),result)
        sample=result["sample"]
        self.assertEqual(sample["category"],"pending");self.assertEqual(sample["outcome"],"pending")
        self.assertEqual(sample["entry_reference_kind"],"signal_bar_close_research_only")
        self.assertEqual(sample["entry_price"],self.rows[-1]["close"])
        self.assertEqual(sample["focus_ma_periods"],[5,20,60]);self.assertEqual(sample["entry_time"],self.signal["signal_time"])
        self.assertEqual(sample["source_manifest"],self.dataset["source_manifest"])
        frozen=json.loads((PROJECT_ROOT/sample["snapshot_path"]).read_text(encoding="utf-8"))
        self.assertEqual(frozen,self.dataset)
        self.assertEqual(sample["snapshot_status"],"created")
        self.assertEqual(sample["note"],"人工待核实")
        self.assertFalse(result["signal"]["reviewed"])  # export never claims human review
        self.assertEqual(len(sample["source_match"]["fingerprint"]),64)
        self.assertEqual(len(list(self.store._machine_dir(self.store._item(self.strategy["id"]),"samples").glob("S-*.json"))),1)

    def test_concurrent_http_exports_are_idempotent_without_overwrite(self):
        path=API+f"/signals/{self.signal_id}/export-to-strategy"
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results=list(pool.map(lambda _:self.request("POST",path,{"strategy_id":self.strategy["id"]}),range(6)))
        self.assertEqual([s for s,_ in results],[200]*6,results)
        samples=[v["sample"] for _,v in results]
        self.assertEqual(len({s["id"] for s in samples}),1)
        self.assertEqual(sum(not v["already_exists"] for _,v in results),1)
        before=self.store.samples(self.strategy["id"])[0]
        self.request("POST",path,{"strategy_id":self.strategy["id"],"note":"attempted overwrite"})
        self.assertEqual(self.store.samples(self.strategy["id"])[0],before)

    def test_export_rejects_client_evidence_and_never_falls_back_strategy(self):
        path=API+f"/signals/{self.signal_id}/export-to-strategy"
        for body in ({"strategy_id":"STR-V2-9999"},{"strategy_id":self.strategy["id"],"sample":{"category":"positive"}},
                     {"strategy_id":self.strategy["id"],"dataset_snapshot":{}},{"strategy_id":"../../outside"}):
            self.assertEqual(self.request("POST",path,body)[0],422)
        self.assertEqual(self.store.samples(self.strategy["id"]),[])
        other=self.store.create("wrong purpose",purpose="exit")
        self.assertEqual(self.request("POST",path,{"strategy_id":other["id"]})[0],422)

    def test_http_write_protection_host_origin_token_and_media_type(self):
        path=API+f"/signals/{self.signal_id}/mark-reviewed"
        for headers in ({"X-Live-Monitor-V2-Token":"wrong"},{"Origin":"https://attacker.invalid"},
                        {"Host":f"attacker.invalid:{self.port}"}):
            self.assertEqual(self.request("POST",path,{"reviewed":True},headers)[0],403)
        self.assertEqual(self.request("POST",path,{}, {"Content-Type":"text/plain"})[0],415)
        self.assertFalse(self.workbench.ledger.load_signals()[0]["reviewed"])
        self.assertEqual(self.request("GET",API+"/summary",headers={"Host":f"attacker.invalid:{self.port}"})[0],403)
        self.assertEqual(self.request("POST",path,{"reviewed":True,"review_note":"review fixture"},
                                      {"Origin":"http://127.0.0.1:8780"})[0],200)
        self.assertEqual(self.workbench.ledger.load_signals()[0]["review_note"],"review fixture")

    def test_white_list_and_snapshot_path_boundaries(self):
        for path in ("/vendor/LICENSE.txt","/vendor/provenance.json","/vendor/../store.py", "/vendor/%2e%2e/server.py", "/api/live-monitor/summary"):
            self.assertIn(self.request("GET",path)[0],(404,422))
        self.workbench.ledger.update_signal(self.signal_id,{"snapshot_path":"../../../../research-ui/store.py"})
        self.assertEqual(self.request("GET",API+f"/signals/{self.signal_id}")[0],422)

    def test_export_rejects_short_future_or_corrupt_snapshot(self):
        path=API+f"/signals/{self.signal_id}/export-to-strategy"
        cases=[]
        short={**self.dataset,"bars":self.rows[1:]}; cases.append(short)
        future={**self.dataset,"bars":[dict(b) for b in self.rows]};future["bars"][-1]["time"]+=3600;cases.append(future)
        incomplete={**self.dataset,"bars":[dict(b) for b in self.rows]};incomplete["bars"][-1]["is_complete"]=False;cases.append(incomplete)
        wrong_contract={**self.dataset,"contract_id":"different"};cases.append(wrong_contract)
        for data in cases:
            _atomic_write_json(self.workbench.ledger.snapshots_dir/f"{self.signal_id}.json",data)
            self.assertEqual(self.request("POST",path,{"strategy_id":self.strategy["id"]})[0],422)
        self.assertEqual(self.store.samples(self.strategy["id"]),[])

    def test_canonical_digest_blocks_valid_ohlc_tampering_after_export(self):
        path=API+f"/signals/{self.signal_id}/export-to-strategy"
        status,result=self.request("POST",path,{"strategy_id":self.strategy["id"]})
        self.assertEqual(status,200,result)
        saved=copy.deepcopy(self.store.samples(self.strategy["id"]))
        changed=copy.deepcopy(self.dataset)
        changed["bars"][-1]["close"]+=.01  # still inside valid low/high
        _atomic_write_json(self.workbench.ledger.snapshots_dir/f"{self.signal_id}.json",changed)
        status,result=self.request("POST",path,{"strategy_id":self.strategy["id"]})
        self.assertEqual(status,422,result)
        self.assertIn("canonical bars",result["error"])
        self.assertEqual(self.store.samples(self.strategy["id"]),saved)

    def test_snapshot_signal_identity_and_dataset_id_grammar_are_verified(self):
        digest=self.dataset["dataset_id"].rsplit(":",1)[1]
        invalid_ids=(f"live_snapshot_v2:another-signal:{digest}",f"live_snapshot_v2:{self.signal_id}:{digest[:-1]}",
                     f"live_snapshot_v2:{self.signal_id}:{'f'*24}",f"live_snapshot_v2:{self.signal_id}:{digest}\n")
        for invalid in invalid_ids:
            dataset={**self.dataset,"dataset_id":invalid}
            self.workbench.ledger.update_signal(self.signal_id,{"dataset_id":invalid})
            _atomic_write_json(self.workbench.ledger.snapshots_dir/f"{self.signal_id}.json",dataset)
            status,result=self.request("POST",API+f"/signals/{self.signal_id}/export-to-strategy",{"strategy_id":self.strategy["id"]})
            self.assertEqual(status,422,result)
        self.workbench.ledger.update_signal(self.signal_id,{"dataset_id":self.dataset["dataset_id"]})
        dataset={**self.dataset,"signal_id":"another-signal"}
        _atomic_write_json(self.workbench.ledger.snapshots_dir/f"{self.signal_id}.json",dataset)
        status,result=self.request("GET",API+f"/signals/{self.signal_id}")
        self.assertEqual(status,422,result);self.assertIn("signal_id",result["error"])
        self.assertEqual(self.store.samples(self.strategy["id"]),[])

    def test_valid_short_snapshot_remains_inspectable_but_not_exportable(self):
        dataset=copy.deepcopy(self.dataset);dataset["bars"]=dataset["bars"][-100:];dataset["ma"]={key:[point for point in points if point["time"]>=dataset["bars"][0]["time"]] for key,points in dataset["ma"].items()}
        digest=hashlib.sha256(json.dumps(dataset["bars"],sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()[:24]
        dataset["dataset_id"]=f"live_snapshot_v2:{self.signal_id}:{digest}"
        self.workbench.ledger.update_signal(self.signal_id,{"dataset_id":dataset["dataset_id"]})
        _atomic_write_json(self.workbench.ledger.snapshots_dir/f"{self.signal_id}.json",dataset)
        status,result=self.request("GET",API+f"/signals/{self.signal_id}")
        self.assertEqual(status,200,result);self.assertFalse(result["exportable"]);self.assertEqual(result["snapshot_bar_count"],100)
        status,result=self.request("POST",API+f"/signals/{self.signal_id}/export-to-strategy",{"strategy_id":self.strategy["id"]})
        self.assertEqual(status,422,result);self.assertEqual(self.store.samples(self.strategy["id"]),[])

    @unittest.skipUnless(shutil.which("node"),"Node.js is required for async frontend behavior checks")
    def test_frontend_slow_selection_and_inflight_action_races(self):
        result=subprocess.run([shutil.which("node"),str(PROJECT_ROOT/"live_monitor_v2"/"test_live_panel_v2.js")],
                              cwd=PROJECT_ROOT,capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_exact_cors_preflight_and_origin_rejection(self):
        connection=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        connection.request("OPTIONS",API+"/summary",headers={"Origin":"http://localhost:8780","Access-Control-Request-Method":"POST","Access-Control-Request-Headers":"content-type,x-live-monitor-v2-token"})
        response=connection.getresponse();response.read()
        self.assertEqual(response.status,204)
        self.assertEqual(response.getheader("Access-Control-Allow-Origin"),"http://localhost:8780")
        self.assertNotIn("*",response.getheader("Access-Control-Allow-Headers"));connection.close()
        for origin in ("https://localhost:8780","http://localhost:8781","http://127.0.0.1:8780.attacker.invalid","null"):
            self.assertEqual(self.request("GET",API+"/summary",headers={"Origin":origin})[0],403)
        self.assertEqual(self.request("POST",API+f"/signals/{self.signal_id}/mark-reviewed",{},headers={"Origin":"http://127.0.0.1:8780","X-Live-Monitor-V2-Token":""})[0],403)

    def test_position_adapter_keeps_wall_clock_and_uncertain_exit_interval(self):
        p=Workbench.present_position({"entry_time":1700000000,"entry_source_time":"2026-01-01T09:00:00+08:00","exit_time":None,
                                      "exit_time_kind":"intrabar_stop_interval","exit_time_interval":[1700000000,1700003600],
                                      "return_pct":.02,"hold_bars":4})
        self.assertEqual(p["entry_dt"],"2026-01-01T09:00:00+08:00")
        self.assertIn("2023-11-15 06:13:20",p["exit_dt"]);self.assertIn("精确时刻未知",p["exit_dt"])
        self.assertEqual(p["pnl_pct"],2);self.assertEqual(p["bars_held"],4)

    def test_summary_pages_are_lightweight_with_global_counts(self):
        signals=[]
        for i in range(123):
            item=copy.deepcopy(self.signal);item["signal_id"]=f"fixture-{i}";item["prefilled_sample_draft"]["note"]="heavy"*5000
            signals.append(item)
        self.workbench.ledger.save_signals(signals)
        status,result=self.request("GET",API+"/summary?page=2&page_size=40&filter=double_resonance")
        self.assertEqual(status,200);self.assertEqual(len(result["signals"]),40)
        self.assertEqual(result["pagination"],{"page":2,"page_size":40,"pages":4,"total":123})
        self.assertEqual(result["counts"]["total_signals"],123)
        self.assertNotIn("prefilled_sample_draft",result["signals"][0]);self.assertLess(len(json.dumps(result)),100000)

    def manual_payload(self):
        detail=self.workbench.detail(self.signal_id)
        draft=detail["enriched_draft"]
        return {k:copy.deepcopy(draft[k]) for k in ("schema_version","contract_id","timeframe","dataset_id","direction","category","outcome","ma_config","entry_time","exit_time","entry_price_mode","exit_price_mode","ma_segments","main_judgment_time","note") if k in draft}

    def test_manual_annotations_are_preserved_recalculated_and_idempotent(self):
        payload=self.manual_payload();payload["note"]="人工修改";payload["entry_time"]=self.rows[-2]["time"]
        payload["context"]={"start_time":self.rows[-12]["time"],"end_time":self.rows[-1]["time"],"low":99,"high":133,"note":"人工背景框"}
        payload["ma_segments"][0]["points"]=[{"time":1,"value":99999}]
        path=API+f"/signals/{self.signal_id}/save-reviewed-sample"
        body={"strategy_id":self.strategy["id"],"sample":payload}
        status,result=self.request("POST",path,body,headers={"Origin":"http://127.0.0.1:8780"})
        self.assertEqual(status,200,result);sample=result["sample"]
        self.assertEqual(sample["note"],"人工修改");self.assertEqual(sample["entry_price"],self.rows[-2]["close"])
        self.assertEqual(sample["context"]["note"],"人工背景框")
        self.assertEqual(sample["outcome"],"pending");self.assertNotEqual(sample["ma_segments"][0].get("points"),[{"time":1,"value":99999}])
        status,again=self.request("POST",path,body);self.assertEqual(status,200,again);self.assertTrue(again["already_exists"])
        self.assertEqual(again["sample"]["id"],sample["id"])
        self.assertEqual(json.loads((PROJECT_ROOT/sample["snapshot_path"]).read_text()),self.dataset)

    def test_export_fixed_signal_identity_across_manual_and_auto_endpoints(self):
        auto=API+f"/signals/{self.signal_id}/export-to-strategy"
        manual=API+f"/signals/{self.signal_id}/save-reviewed-sample"
        status,first=self.request("POST",auto,{"strategy_id":self.strategy["id"]})
        self.assertEqual(status,200,first)
        status,same=self.request("POST",manual,{"strategy_id":self.strategy["id"],"sample":self.manual_payload()})
        self.assertEqual(status,200,same);self.assertTrue(same["already_exists"]);self.assertEqual(same["sample"]["id"],first["sample"]["id"])
        changed=self.manual_payload();changed["note"]="different annotations"
        status,conflict=self.request("POST",manual,{"strategy_id":self.strategy["id"],"sample":changed})
        self.assertEqual(status,409,conflict);self.assertEqual(conflict["sample_id"],first["sample"]["id"])
        status,conflict=self.request("POST",auto,{"strategy_id":self.strategy["id"],"note":"changed auto note"})
        self.assertEqual(status,409,conflict)
        self.assertEqual(len(self.store.samples(self.strategy["id"])),1)
        self.assertEqual(self.workbench.ledger.load_signals()[0]["saved_sample_id"],first["sample"]["id"])
        self.assertEqual(self.store.samples(self.strategy["id"])[0],first["sample"])

    def test_existing_legacy_source_association_is_not_duplicated(self):
        path=API+f"/signals/{self.signal_id}/export-to-strategy"
        status,result=self.request("POST",path,{"strategy_id":self.strategy["id"]})
        self.assertEqual(status,200,result);sample=result["sample"]
        legacy=copy.deepcopy(sample)
        raw=json.dumps({"schema":"live-monitor-v2-export/v1","signal_id":self.signal_id,"snapshot":self.dataset},ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
        legacy["source_match"]["fingerprint"]=hashlib.sha256(raw).hexdigest();legacy["source_match"]["rule_version"]="1"
        base=self.store._machine_dir(self.store._item(self.strategy["id"]),"samples")
        self.store._write(base/f"{sample['id']}.json",legacy)
        self.store._write(base/"revisions"/f"{sample['id']}.r000001.json",legacy)
        self.workbench.ledger.update_signal(self.signal_id,{"saved_sample_id":None,"saved_strategy_id":None})
        status,again=self.request("POST",path,{"strategy_id":self.strategy["id"]})
        self.assertEqual(status,200,again);self.assertTrue(again["already_exists"]);self.assertEqual(again["sample"],legacy)
        self.assertEqual(len(self.store.samples(self.strategy["id"])),1)
        edit=self.manual_payload();edit["note"]="explicit legacy edit"
        status,updated=self.request("POST",API+f"/strategies/{self.strategy['id']}/samples/{sample['id']}/update-reviewed-sample",{"sample":edit,"expected_revision":1})
        self.assertEqual(status,200,updated);self.assertEqual(updated["sample"]["revision"],2)
        self.assertEqual(updated["sample"]["source_match"],legacy["source_match"])

    def test_ma168_first_four_bars_export_and_explicit_revision_preserve_frozen_source(self):
        payload=self.manual_payload();payload["note"]="early MA168"
        payload["ma_segments"]=[{"id":"early168","period":168,"start_time":self.rows[0]["time"],"end_time":self.rows[3]["time"],"semantic_role":"trend_context","display_points":[{"time":self.rows[0]["time"],"value":99999}]}]
        status,first=self.request("POST",API+f"/signals/{self.signal_id}/save-reviewed-sample",{"strategy_id":self.strategy["id"],"sample":payload})
        self.assertEqual(status,200,first);sample=first["sample"]
        self.assertEqual([p["value"] for p in sample["ma_segments"][0]["display_points"]],[p["value"] for p in self.dataset["ma"]["MA168"][:4]])
        snapshot_path=PROJECT_ROOT/sample["snapshot_path"];before=snapshot_path.read_bytes()
        update=API+f"/strategies/{self.strategy['id']}/samples/{sample['id']}/update-reviewed-sample"
        payload["note"]="explicit edit";payload["ma_segments"][0]["end_time"]=self.rows[4]["time"]
        body={"sample":payload,"expected_revision":1}
        status,edited=self.request("POST",update,body)
        self.assertEqual(status,200,edited);self.assertEqual(edited["sample"]["revision"],2)
        self.assertEqual(edited["sample"]["snapshot_path"],sample["snapshot_path"])
        self.assertEqual(snapshot_path.read_bytes(),before)
        self.assertEqual(edited["sample"]["source_match"],sample["source_match"])
        self.assertEqual(len(edited["sample"]["ma_segments"][0]["display_points"]),5)
        archived=self.store._machine_dir(self.store._item(self.strategy["id"]),"samples")/"revisions"/f"{sample['id']}.r000001.json"
        self.assertEqual(json.loads(archived.read_text()),sample)
        from snapshot_resolver import load_verified_snapshot
        _,reopened=load_verified_snapshot(self.store.project,self.store._folder_path(self.store._item(self.strategy["id"])),edited["sample"])
        self.assertEqual(reopened,self.dataset);self.assertEqual(len(reopened["ma"]["MA168"]),300)
        status,stale=self.request("POST",update,body);self.assertEqual(status,409,stale)
        self.assertEqual(self.store.samples(self.strategy["id"])[0],edited["sample"])
        body["expected_revision"]=2
        status,same=self.request("POST",update,body);self.assertEqual(status,200,same);self.assertTrue(same["already_exists"]);self.assertEqual(same["sample"]["revision"],2)

    def test_saved_v2_concurrent_edits_use_expected_revision_lock(self):
        status,first=self.request("POST",API+f"/signals/{self.signal_id}/export-to-strategy",{"strategy_id":self.strategy["id"]})
        self.assertEqual(status,200,first);sample=first["sample"]
        path=API+f"/strategies/{self.strategy['id']}/samples/{sample['id']}/update-reviewed-sample"
        def edit(note):
            payload=self.manual_payload();payload["note"]=note
            return self.request("POST",path,{"sample":payload,"expected_revision":1})
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(edit,["edit A","edit B"]))
        self.assertEqual(sorted(status for status,_ in results),[200,409],results)
        saved=self.store.samples(self.strategy["id"])[0]
        self.assertEqual(saved["revision"],2);self.assertIn(saved["note"],["edit A","edit B"])
        self.assertEqual(saved["source_match"],sample["source_match"])
        self.assertEqual(len(self.store.samples(self.strategy["id"])),1)

    def test_saved_v2_update_rejects_wrong_target_source_and_client_evidence(self):
        status,first=self.request("POST",API+f"/signals/{self.signal_id}/export-to-strategy",{"strategy_id":self.strategy["id"]})
        self.assertEqual(status,200,first);sample=first["sample"]
        path=API+f"/strategies/{self.strategy['id']}/samples/{sample['id']}/update-reviewed-sample"
        payload=self.manual_payload();payload["note"]="edited"
        body={"sample":payload,"expected_revision":1}
        self.assertEqual(self.request("POST",path,{"sample":payload})[0],422)
        bad=copy.deepcopy(body);bad["sample"]["source"]="forged"
        self.assertEqual(self.request("POST",path,bad)[0],422)
        wrong=self.store.create("another target")
        self.assertEqual(self.request("POST",path.replace(self.strategy["id"],wrong["id"]),body)[0],404)
        self.assertEqual(self.request("POST",path.replace(sample["id"],"S-9999"),body)[0],404)
        base=self.store._machine_dir(self.store._item(self.strategy["id"]),"samples")
        corrupted=copy.deepcopy(sample);corrupted["source_match"]["fingerprint"]="0"*64
        self.store._write(base/f"{sample['id']}.json",corrupted)
        status,result=self.request("POST",path,body);self.assertEqual(status,409,result)
        self.assertIn("指纹",result["error"])
        self.assertEqual(self.store.samples(self.strategy["id"])[0],corrupted)

    @unittest.skipUnless(shutil.which("node"),"Node.js required for frozen MA workbench regression")
    def test_frozen_full_prefix_ma_cache_reopen_and_v1_boundaries(self):
        result=subprocess.run([shutil.which("node"),str(PROJECT_ROOT/"live_monitor_v2"/"test_frozen_ma_v2.js")],cwd=PROJECT_ROOT,capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_manual_forged_sources_and_invalid_anchors_are_rejected(self):
        path=API+f"/signals/{self.signal_id}/save-reviewed-sample"
        for patch in ({"dataset_id":"forged"},{"source":"forged"},{"entry_time":999},{"main_judgment_time":999},
                      {"context":{"start_time":999,"end_time":self.rows[-1]["time"],"low":99,"high":133}},
                      {"entry_stop_loss":{"start_time":self.rows[-2]["time"],"end_time":self.rows[-1]["time"],"reference_time":self.rows[-2]["time"],"price_source":"low","price":9999}}):
            payload={**self.manual_payload(),**patch}
            status,result=self.request("POST",path,{"strategy_id":self.strategy["id"],"sample":payload})
            self.assertEqual(status,422,result)
        self.assertEqual(self.store.samples(self.strategy["id"]),[])

    def test_snapshot_details_and_review_do_not_mutate_frozen_evidence(self):
        target=self.workbench.ledger.snapshots_dir/f"{self.signal_id}.json"
        before=target.read_bytes()
        self.request("GET",API+f"/signals/{self.signal_id}")
        self.request("POST",API+f"/signals/{self.signal_id}/mark-reviewed",{"reviewed":True,"review_note":"independent note"})
        self.assertEqual(target.read_bytes(),before)


if __name__ == "__main__":
    unittest.main()
