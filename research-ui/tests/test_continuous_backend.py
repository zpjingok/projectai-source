import copy
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox_http import sandbox_http_server, temporary_directory

HERE=Path(__file__).parents[1]
sys.path.insert(0,str(HERE))
from matching_store import MatchingStore
from store import Store
from server import enrich_sample

RULE={"schema":"research.rule/v1","rule_id":"continuous-ma","version":"v1","name":"continuous test","status":"candidate","purpose":"entry","directions":["long"],"decision":"completed_bar_close","conditions":[{"feature":"close_ma_gap","params":{"period":2},"op":"gt","threshold":0,"offset":0}],"boxes":{"context":{"bars_before":1,"bars_after":0},"entry_ma":{"bars_before":1,"bars_after":0}}}

def fixture_dataset():
    closes=[5,6,7,8,9]
    return {"dataset_id":"fixture:continuous:v1","contract_id":"mt4:TEST","symbol":"TEST","timeframe":"60m","source":"fixture","time_basis":"fixture","bars":[{"time":i+1,"source_time":i+1,"open":c,"high":c+1,"low":c-1,"close":c,"is_complete":True} for i,c in enumerate(closes)]}

class ContinuousBackendTests(unittest.TestCase):
    def setUp(self):
        self.temp=temporary_directory(prefix="continuous-backend-")
        self.project=Path(self.temp.name)/"project"; self.project.mkdir()
        self.store=Store(self.project,self.project/"strategy-research-v2")
        self.strategy=self.store.create("continuous fixture")
        self.sid=self.strategy["id"]
        self.dataset=fixture_dataset()
        self.matching=MatchingStore(self.store,lambda *_:copy.deepcopy(self.dataset))

    def tearDown(self): self.temp.cleanup()

    def wait_run(self,run_id):
        for _ in range(250):
            result=self.matching.get_run(self.sid,run_id)
            if result["run"]["status"] not in ("queued","running"): return result
            time.sleep(.01)
        self.fail("scan did not finish")

    def test_new_layout_refresh_and_epoch_are_continuous(self):
        root=Path(self.strategy["folder_path"])
        self.assertEqual(self.strategy["storage_layout"],"continuous/v1")
        self.assertEqual({p.name for p in root.iterdir()},{"研究进度.md","样本总览.md","当前研究","系统记录"})
        first=self.store.research_contract(self.sid)
        refreshed=self.store.refresh_research(self.sid)
        refreshed_again=self.store.refresh_research(self.sid)
        self.assertEqual(first["storage_epoch"],refreshed["storage_epoch"])
        self.assertEqual(refreshed["storage_epoch"],refreshed_again["storage_epoch"])
        self.assertEqual(refreshed_again["sample_index_count"],0)
        self.assertEqual(refreshed_again["reviewed_count"],0)
        self.assertEqual(json.loads(Path(first["paths"]["candidate_rule"]["absolute_path"]).read_text(encoding="utf-8")),{"strategy_id":self.sid,"rule":None})
        self.assertIn("continuous-research/v2",Path(refreshed["paths"]["prompt"]["absolute_path"]).read_text(encoding="utf-8"))
        prompt=Path(refreshed["paths"]["prompt"]["absolute_path"]).read_text(encoding="utf-8")
        self.assertIn("`当前研究/研究说明.md`",prompt)
        self.assertNotIn("research/<batch_id>",prompt)
        self.assertNotIn("每批次以其",prompt)
        self.assertNotIn("将本轮结果写入对应 `research/<batch_id>/`",prompt)

    def test_reset_helper_recreates_only_fresh_continuous_tree_and_preserves_strategy_context(self):
        original={key:self.store._item(self.sid).get(key) for key in ("id","name","purpose","research_object","focus_ma_periods")}
        root=Path(self.strategy["folder_path"])
        shutil.rmtree(root)
        reset=self.store.reset_continuous_strategy(self.sid,folder_path=root)
        item=self.store._item(self.sid)
        self.assertEqual({key:item.get(key) for key in original},original)
        self.assertEqual(reset["storage_layout"],"continuous/v1")
        self.assertEqual({p.name for p in root.iterdir()},{"研究进度.md","样本总览.md","当前研究","系统记录"})
        machine=root/"系统记录"
        self.assertEqual({p.name for p in machine.iterdir()},{"samples","datasets","snapshots","rules","scans","history","持续研究提示词.md"})
        self.assertEqual(self.store.samples(self.sid),[])

    def test_fingerprint_inheritance_disposition_cas_and_candidate_validation(self):
        self.matching.put_rule(self.sid,RULE)
        run1=self.matching.start_scan(self.sid,{"rule_id":"continuous-ma","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}],"from_time":3})
        first=self.wait_run(run1["run_id"]); hit1=first["matches"][0]
        self.assertEqual(len(hit1["fingerprint"]),64)
        self.assertEqual((hit1["queue_state"],hit1["review_revision"]),("pending",0))
        self.matching.add_feedback(self.sid,run1["run_id"],hit1["match_id"],{"pattern_fit":"match","expected_revision":0})
        skipped=self.matching.set_disposition(self.sid,run1["run_id"],hit1["match_id"],{"action":"skip","expected_revision":1})
        self.assertEqual((skipped["match"]["queue_state"],skipped["match"]["review_revision"]),("skipped",2))
        with self.assertRaisesRegex(ValueError,"revision_conflict"):
            self.matching.set_disposition(self.sid,run1["run_id"],hit1["match_id"],{"action":"restore","expected_revision":1})
        self.matching.set_disposition(self.sid,run1["run_id"],hit1["match_id"],{"action":"undo","expected_revision":2})
        run2=self.matching.start_scan(self.sid,{"rule_id":"continuous-ma","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        second=self.wait_run(run2["run_id"]); hit2=next(x for x in second["matches"] if x["signal_time"]==hit1["signal_time"])
        self.assertEqual(hit1["fingerprint"],hit2["fingerprint"])
        self.assertNotEqual(hit1["match_id"],hit2["match_id"])
        self.assertEqual(hit2["queue_state"],"reviewed")
        self.assertEqual(hit2["latest_feedback"]["pattern_fit"],"match")
        reviewed=self.matching.reviewed_evidence(self.sid)
        self.assertEqual(reviewed["reviewed_count"],1)
        projection=reviewed["runs"][0]
        self.assertEqual(projection["matches"][0]["match_id"],hit2["match_id"])
        self.assertEqual(projection["latest_feedback"][0]["run_id"],run2["run_id"])
        self.assertEqual(projection["latest_feedback"][0]["match_id"],hit2["match_id"])
        self.assertEqual(projection["latest_feedback"][0]["source_run_id"],run1["run_id"])
        self.assertEqual(projection["latest_feedback"][0]["source_match_id"],hit1["match_id"])

        changed_dataset=fixture_dataset(); changed_dataset["bars"][0]["close"]+=0.25
        changed_matching=MatchingStore(self.store,lambda *_:copy.deepcopy(changed_dataset),recover=False)
        changed_run=changed_matching.start_scan(self.sid,{"rule_id":"continuous-ma","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        changed=next(x for x in self.wait_run(changed_run["run_id"])["matches"] if x["signal_time"]==hit1["signal_time"])
        self.assertNotEqual(changed["fingerprint"],hit1["fingerprint"])
        self.assertEqual(changed["queue_state"],"pending")

        candidate_path=Path(self.store.research_contract(self.sid)["paths"]["candidate_rule"]["absolute_path"])
        candidate_path.write_text(json.dumps({"strategy_id":self.sid,"rule":RULE}),encoding="utf-8")
        listed=self.matching.list_rules(self.sid)
        self.assertEqual(listed["candidate_status"]["state"],"current")
        self.assertEqual(listed["candidate_status"]["current_rule_version"],"v1")
        changed={**RULE,"name":"mutated old version"}
        candidate_path.write_text(json.dumps({"strategy_id":self.sid,"rule":changed}),encoding="utf-8")
        rejected=self.matching.list_rules(self.sid)
        self.assertEqual(rejected["candidate_status"]["state"],"invalid")
        self.assertIn("differs",rejected["candidate_status"]["error"])
        self.assertEqual(next(r for r in rejected["rules"] if r["version"]=="v1")["name"],RULE["name"])

    def test_scan_window_independent_fingerprint_and_undo_restores_both_axes(self):
        self.matching.put_rule(self.sid,RULE)
        first_run=self.matching.start_scan(self.sid,{"rule_id":"continuous-ma","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}],"from_time":1,"to_time":5})
        first=self.wait_run(first_run["run_id"])["matches"][0]
        second_run=self.matching.start_scan(self.sid,{"rule_id":"continuous-ma","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}],"from_time":2,"to_time":4})
        second=next(x for x in self.wait_run(second_run["run_id"])["matches"] if x["signal_time"]==first["signal_time"])
        self.assertEqual(first["fingerprint"],second["fingerprint"])
        self.assertEqual(self.store.review_progress(self.sid)["filter"],"pending")
        self.matching.add_feedback(self.sid,first_run["run_id"],first["match_id"],{"outcome":"success","expected_revision":0})
        self.matching.add_feedback(self.sid,first_run["run_id"],first["match_id"],{"pattern_fit":"match","expected_revision":1})
        undo=self.matching.set_disposition(self.sid,first_run["run_id"],first["match_id"],{"action":"undo","expected_revision":2})
        restored=self.matching.dataset_for_match(self.sid,first_run["run_id"],first["match_id"])["feedback"]
        self.assertEqual(undo["match"]["queue_state"],"reviewed")
        self.assertEqual(restored["outcome"],"success")
        self.assertEqual(restored["pattern_fit"],"pending")
        disposition=self.matching.set_disposition(self.sid,first_run["run_id"],first["match_id"],{"action":"skip","expected_revision":3})
        self.assertEqual(disposition["match"]["queue_state"],"skipped")
        restored_queue=self.matching.set_disposition(self.sid,first_run["run_id"],first["match_id"],{"action":"restore","expected_revision":4})
        self.assertEqual(restored_queue["match"]["queue_state"],"pending")
        self.assertIsNone(self.matching.dataset_for_match(self.sid,first_run["run_id"],first["match_id"])["feedback"])
        restored_run=self.matching.get_run(self.sid,first_run["run_id"])
        self.assertIsNone(next(x for x in restored_run["matches"] if x["match_id"]==first["match_id"])["latest_feedback"])

    def test_collect_is_idempotent_under_concurrent_calls_and_requires_fingerprint(self):
        from concurrent.futures import ThreadPoolExecutor
        self.matching.put_rule(self.sid,RULE)
        run=self.matching.start_scan(self.sid,{"rule_id":"continuous-ma","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        match=self.wait_run(run["run_id"])["matches"][0]
        provenance={"fingerprint":match["fingerprint"],"run_id":run["run_id"],"match_id":match["match_id"],"rule_id":match["rule_id"],"rule_version":match["rule_version"]}
        payload={"contract_id":"mt4:TEST","timeframe":"60m","dataset_id":self.dataset["dataset_id"],"dataset_snapshot":self.dataset,"direction":"long","ma_config":{"periods":[3]},"context":{"start_time":1,"end_time":3,"low":4,"high":8},"entry_time":match["signal_time"]}
        def collect(_): return self.store.add_sample(self.sid,copy.deepcopy(payload),source_match=provenance,idempotent=True)
        with ThreadPoolExecutor(max_workers=6) as pool: results=list(pool.map(collect,range(6)))
        self.assertEqual(sum(not x["already_exists"] for x in results),1)
        self.assertEqual(len({x["sample"]["id"] for x in results}),1)
        self.assertEqual(len(self.store.samples(self.sid)),1)
        invalid={**provenance,"fingerprint":""}
        with self.assertRaisesRegex(ValueError,"fingerprint"):
            self.store.add_sample(self.sid,copy.deepcopy(payload),source_match=invalid,idempotent=True)

    def test_index_and_version_archive_preserve_attention_and_input_revisions(self):
        self.matching.put_rule(self.sid,RULE)
        run=self.matching.start_scan(self.sid,{"rule_id":"continuous-ma","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        match=self.wait_run(run["run_id"])["matches"][0]
        self.matching.add_feedback(self.sid,run["run_id"],match["match_id"],{"pattern_fit":"match","expected_revision":0})
        sample_payload=enrich_sample({"contract_id":"mt4:TEST","timeframe":"60m","dataset_id":self.dataset["dataset_id"],"dataset_snapshot":self.dataset,"direction":"long","context":{"start_time":3,"end_time":5,"low":5,"high":10},"ma_config":{"periods":[3]},"ma_segments":[{"id":"attention-1","period":3,"start_time":3,"end_time":5,"note":"watch the slope"}]},self.dataset)
        self.store.add_sample(self.sid,sample_payload)
        refreshed=self.store.refresh_research(self.sid)
        paths=refreshed["paths"]
        index=json.loads(Path(paths["sample_index"]["absolute_path"]).read_text(encoding="utf-8"))
        sample=index["samples"][0]
        self.assertEqual(sample["sample_path"],"系统记录/samples/S-0001.json")
        self.assertEqual(sample["ma_attention"][0],{"id":"attention-1","period":3,"start_time":3,"end_time":5,"semantic_role":"unclassified"})
        self.assertNotIn("note",sample["ma_attention"][0])
        root=Path(self.strategy["folder_path"])
        saved=json.loads((root/sample["sample_path"]).read_text(encoding="utf-8"))
        self.assertEqual(saved["ma_segments"][0]["note"],"watch the slope")
        self.assertIn("research_points",saved["ma_segments"][0])
        state_path=root/"系统记录"/"history"/"research-version-state.json"
        self.store.refresh_research(self.sid)
        self.assertFalse(state_path.exists(),"sample/basis changes without a research result must not create an archive version")
        note=Path(paths["study_note"]["absolute_path"]); note.write_text("conclusion revision one",encoding="utf-8")
        self.store.refresh_research(self.sid)
        state=json.loads(state_path.read_text(encoding="utf-8"))
        version=root/"系统记录"/"history"/"research-versions"/state["latest"]
        manifest=json.loads((version/"manifest.json").read_text(encoding="utf-8"))
        self.assertIn("研究说明.md",manifest["changed_files"])
        archived_ref=next(x for x in manifest["input_samples"] if x["sample_id"]=="S-0001")
        self.assertEqual(archived_ref["sample_path"],"系统记录/samples/revisions/S-0001.r000001.json")
        self.assertTrue((root/archived_ref["sample_path"]).is_file())

    def test_http_contract_review_progress_refresh_and_collect(self):
        import server
        from http.server import ThreadingHTTPServer
        self.matching.put_rule(self.sid,RULE)
        run=self.matching.start_scan(self.sid,{"rule_id":"continuous-ma","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        result=self.wait_run(run["run_id"]); match=result["matches"][0]
        old_store,old_matching=server.Handler.store,server.Handler._matching
        httpd=sandbox_http_server(server.Handler)
        thread=__import__("threading").Thread(target=httpd.serve_forever,daemon=True)
        try:
            server.Handler.store=self.store; server.Handler._matching=self.matching; thread.start()
            base=f"http://127.0.0.1:{httpd.server_port}/api/strategies/{self.sid}"
            def request(path,method="GET",body=None):
                import urllib.request
                data=None if body is None else json.dumps(body).encode()
                req=urllib.request.Request(base+path,data=data,headers={"Content-Type":"application/json"} if data is not None else {},method=method)
                with urllib.request.urlopen(req,timeout=4) as response: return json.loads(response.read().decode())
            progress={"run_id":run["run_id"],"match_id":match["match_id"],"filter":"pending"}
            self.assertEqual(request("/review-progress","PUT",progress)["review_progress"],progress)
            self.assertEqual(request("/review-progress")["review_progress"],progress)
            refreshed=request("/research/refresh","POST",{})
            self.assertTrue(refreshed["refreshed"])
            first=request(f"/scans/{run['run_id']}/matches/{match['match_id']}/collect","POST",{})
            second=request(f"/scans/{run['run_id']}/matches/{match['match_id']}/collect","POST",{})
            self.assertFalse(first["already_exists"]); self.assertTrue(second["already_exists"])
            self.assertEqual(first["sample"]["source_match"]["fingerprint"],match["fingerprint"])
        finally:
            httpd.shutdown(); httpd.server_close(); thread.join(timeout=2)
            server.Handler.store=old_store; server.Handler._matching=old_matching

    def test_collect_process_match_preserves_candidate_geometry_feedback_and_confirmation_only(self):
        import server
        from http.server import ThreadingHTTPServer
        process_rule={"schema":"research.process-rule/v1","rule_id":"process-collect","version":"v1","name":"process collect","status":"candidate","purpose":"entry","directions":["long"],"decision":"completed_bar_close","dedup":"first_confirmation","stages":[{"id":"flat","name":"flat","min_bars":2,"max_bars":3,"max_failures":0,"conditions":[{"feature":"candle_body_ratio","params":{},"op":"eq","threshold":0.0}]}]}
        self.matching.put_rule(self.sid,process_rule)
        run=self.matching.start_scan(self.sid,{"rule_id":"process-collect","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        match=self.wait_run(run["run_id"])["matches"][0]
        self.matching.add_feedback(self.sid,run["run_id"],match["match_id"],{"outcome":"failure","pattern_fit":"mismatch","expected_revision":0})
        old_store,old_matching=server.Handler.store,server.Handler._matching
        httpd=sandbox_http_server(server.Handler); thread=__import__("threading").Thread(target=httpd.serve_forever,daemon=True)
        try:
            server.Handler.store=self.store; server.Handler._matching=self.matching; thread.start()
            import urllib.request
            base=f"http://127.0.0.1:{httpd.server_port}/api/strategies/{self.sid}/scans/{run['run_id']}/matches/{match['match_id']}/collect"
            request=urllib.request.Request(base,data=b"{}",headers={"Content-Type":"application/json"},method="POST")
            with urllib.request.urlopen(request,timeout=4) as response: result=json.loads(response.read().decode())
            sample=result["sample"]
            self.assertIsNone(sample["entry_time"]); self.assertIsNone(sample["exit_time"])
            self.assertEqual(sample["confirmation_time"],match["signal_time"])
            self.assertTrue(sample["process_stages"]); self.assertEqual(sample["overall_range"],match["overall_range"])
            annotation=sample["source_annotation"]
            self.assertEqual(annotation["original_match"]["process_stages"],match["process_stages"])
            self.assertEqual(annotation["latest_user_feedback"]["outcome"],"failure")
            self.assertEqual(annotation["latest_user_feedback"]["pattern_fit"],"mismatch")
        finally:
            httpd.shutdown(); httpd.server_close(); thread.join(timeout=2)
            server.Handler.store=old_store; server.Handler._matching=old_matching

if __name__=="__main__": unittest.main()
