import copy, gzip, hashlib, json, math, os, sys, tempfile, time, unittest, threading, urllib.request
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox_http import sandbox_http_server, temporary_directory

HERE=Path(__file__).parents[1]
REVIEW_ROOT=Path(os.environ.get("RESEARCH_UI_TEST_TMP", HERE/"runtime"/"tests"))/"matching"
REVIEW_ROOT.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(HERE))
from rule_engine import scan_dataset, validate_rule, _feature
from matching_store import MatchingStore, _box
from store import Store
from quality import condition_window_start
from frozen_datasets import canonical_json_bytes, object_root, read_dataset_file
import server
from server import _trusted_manual_capture_source

RULE={"schema":"research.rule/v1","rule_id":"ma-rule","version":"v1","name":"test","status":"candidate","purpose":"entry","directions":["long","short"],"decision":"completed_bar_close","conditions":[{"feature":"close_ma_gap","params":{"period":2},"op":"gt","threshold":0,"offset":0}],"boxes":{"context":{"bars_before":2,"bars_after":1},"entry_ma":{"bars_before":1,"bars_after":0}}}

def dataset(closes):
    return {"dataset_id":"fixture:v1","contract_id":"mt4:TEST","symbol":"TEST","timeframe":"60m","source":"fixture","time_basis":"fixture","bars":[{"time":i+1,"source_time":i+1,"open":c,"high":c+1,"low":c-1,"close":c,"is_complete":True} for i,c in enumerate(closes)]}

class RuleValidationAndMatchTests(unittest.TestCase):
    def test_unknown_operation_positive_offset_and_nonfinite_rejected(self):
        for mutate in (lambda r:r.update(extra=True),lambda r:r["conditions"][0].update(op="eval"),lambda r:r["conditions"][0].update(offset=1),lambda r:r["conditions"][0].update(threshold=float("nan"))):
            r=copy.deepcopy(RULE); mutate(r)
            with self.assertRaises(ValueError): validate_rule(r)

    def test_quality_gate_is_optional_and_strictly_boolean(self):
        for value in ("true", 1, None):
            r=copy.deepcopy(RULE); r["quality"]={"require_warmup_sufficient":value}
            with self.assertRaisesRegex(ValueError,"must be boolean"): validate_rule(r)
        r=copy.deepcopy(RULE); r["quality"]={"unknown":True}
        with self.assertRaisesRegex(ValueError,"quality may contain only"): validate_rule(r)
        # Old rules and an explicit false gate retain the pre-extension behavior.
        d=dataset([5,6,7,8,9])
        d["bars"][2].pop("warmup_sufficient",None)
        self.assertTrue(scan_dataset(RULE,d)[0])
        r=copy.deepcopy(RULE); r["quality"]={"require_warmup_sufficient":False}
        self.assertTrue(scan_dataset(r,d)[0])

    def test_warmup_gate_checks_only_signal_bar_and_rejects_missing_flag(self):
        r=copy.deepcopy(RULE); r["directions"]=["long"]; r["quality"]={"require_warmup_sufficient":True}
        d=dataset([5,6,7,8,9])
        for bar in d["bars"]: bar["warmup_sufficient"]=False
        d["bars"][2]["warmup_sufficient"]=True
        hits,errors=scan_dataset(r,d)
        self.assertIn(3,[x["signal_time"] for x in hits])
        self.assertFalse(errors)
        d["bars"][2].pop("warmup_sufficient")
        hits,errors=scan_dataset(r,d)
        self.assertNotIn(3,[x["signal_time"] for x in hits])
        self.assertEqual(errors[0]["type"],"quality_metadata_missing")
        self.assertIn("non-boolean",errors[0]["message"])

    def test_reserved_rule_directory_names_rejected(self):
        for reserved in ("inbox", "INBOX", "scans", "ScAnS"):
            r=copy.deepcopy(RULE); r["rule_id"]=reserved
            with self.assertRaisesRegex(ValueError,"reserved"): validate_rule(r)

    def test_future_changes_do_not_change_prefix_matches(self):
        base=dataset([10,11,12,13,14,15,16,17]); changed=dataset([10,11,12,13,14,999,1,700])
        first,_=scan_dataset(RULE,{**base,"bars":base["bars"][:5]})
        second,_=scan_dataset(RULE,changed)
        self.assertEqual([x["signal_time"] for x in first],[x["signal_time"] for x in second if x["signal_time"]<=5])

    def test_directional_mirror(self):
        r=copy.deepcopy(RULE); r["directions"]=["long"]
        long_hits,_=scan_dataset(r,dataset([5,6,7,8,9]))
        r["directions"]=["short"]
        short_hits,_=scan_dataset(r,dataset([9,8,7,6,5]))
        self.assertTrue(long_hits); self.assertEqual(len(long_hits),len(short_hits))

    def test_pair_slope_min_handles_either_ma_recovering_and_short_mirror(self):
        params={"period":5,"other_period":10,"lookback":2}
        cases=(
            # MA5 has turned up while MA10 still slopes down.
            ([100,98,96,94,92,90,88,86,85,87,89,90], 0.1, -0.95),
            # MA10 has turned up while MA5 is still slightly down.
            ([100,98,96,95,97,99,101,99,97,97,99,100], -0.1, 0.05),
        )
        for closes,slope5,slope10 in cases:
            rows=dataset(closes)["bars"]
            condition={"feature":"ma_pair_slope_min","params":params,"op":"lte","threshold":0,"offset":0}
            self.assertAlmostEqual(_feature(rows,len(rows)-1,condition,1),min(slope5,slope10))
            mirrored=[{**row,"open":200-row["open"],"high":200-row["low"],"low":200-row["high"],"close":200-row["close"]} for row in rows]
            self.assertAlmostEqual(_feature(mirrored,len(rows)-1,condition,-1),min(slope5,slope10))

    def test_pair_slope_min_requires_distinct_periods_and_clean_full_window(self):
        rule=copy.deepcopy(RULE)
        rule["conditions"]=[{"feature":"ma_pair_slope_min","params":{"period":5,"other_period":10,"lookback":2},"op":"gt","threshold":0,"offset":0}]
        rows=dataset(list(range(1,13)))["bars"]
        for field,value in (("is_complete",False),("gap_before",True),("close",float("nan"))):
            dirty=copy.deepcopy(rows); dirty[5][field]=value
            hits,_=scan_dataset(rule,{"bars":dirty})
            self.assertNotIn(12,[hit["signal_time"] for hit in hits],field)
        same=copy.deepcopy(rule); same["conditions"][0]["params"]["other_period"]=5
        with self.assertRaisesRegex(ValueError,"periods must differ"): validate_rule(same)
        self.assertEqual(condition_window_start(20,rule["conditions"][0]),9,"the dependency window starts lookback bars before the longer SMA window")

    def test_new_relative_and_window_features_are_causal_and_mirrored(self):
        closes=[100,102,104,106,108,110,112,114,116,118,120,122,122,122,122,122,122]
        rows=dataset(closes)["bars"]
        idx=12
        condition=lambda feature,params:{"feature":feature,"params":params,"op":"gte","threshold":0,"offset":0}
        rel=condition("ma_relative_spread",{"period":2,"other_period":4})
        raw=condition("ma_spread",{"period":2,"other_period":4})
        sma=lambda end,n:sum(closes[end-n+1:end+1])/n
        self.assertAlmostEqual(_feature(rows,idx,raw,1),sma(idx,2)-sma(idx,4))
        self.assertAlmostEqual(_feature(rows,idx,rel,1),(sma(idx,2)-sma(idx,4))/sma(idx,4))
        self.assertEqual(_feature(rows,idx,rel,1),-_feature(rows,idx,rel,-1))

        slope_window=condition("ma_slope_window_min",{"period":2,"lookback":3,"window":7})
        prior_slopes=[(sma(end,2)-sma(end-3,2))/sma(end-3,2) for end in range(idx-7,idx)]
        window_min=_feature(rows,idx,slope_window,1)
        self.assertAlmostEqual(window_min,min(prior_slopes))
        self.assertGreater(window_min,0.01,"the historical minimum uses relative change, not price-units-per-bar")
        self.assertGreater(_feature(rows,idx,slope_window,1),0,"the current flat slope at idx=12 is excluded from the historical seven bars")
        mirrored_slope=condition("ma_slope_window_min",{"period":2,"lookback":3,"window":7})
        self.assertAlmostEqual(_feature(rows,idx,mirrored_slope,-1),min(-x for x in prior_slopes))
        scaled_rows=dataset([10*x for x in closes])["bars"]
        self.assertAlmostEqual(_feature(scaled_rows,idx,slope_window,1),window_min,"relative slope is invariant to positive price scaling")

        spread_window=condition("ma_spread_window_min",{"period":2,"other_period":4,"window":8})
        prior_spreads=[(sma(end,2)-sma(end,4))/sma(end,4) for end in range(idx-7,idx+1)]
        self.assertAlmostEqual(_feature(rows,idx,spread_window,1),min(prior_spreads))
        change=condition("ma_spread_change",{"period":2,"other_period":4,"lookback":3})
        expected=(sma(idx,2)-sma(idx,4))/sma(idx,4)-(sma(idx-3,2)-sma(idx-3,4))/sma(idx-3,4)
        self.assertAlmostEqual(_feature(rows,idx,change,1),expected)

        relative=condition("ma_relative_slope",{"period":2,"lookback":3})
        relative_value=(sma(idx,2)-sma(idx-3,2))/sma(idx-3,2)
        self.assertAlmostEqual(_feature(rows,idx,relative,1),relative_value)
        pair_relative=condition("ma_pair_relative_slope_min",{"period":2,"other_period":4,"lookback":3})
        slopes=[(sma(idx,n)-sma(idx-3,n))/sma(idx-3,n) for n in (2,4)]
        self.assertAlmostEqual(_feature(rows,idx,pair_relative,1),min(slopes))

    def test_new_feature_dependencies_reject_gaps_and_truncated_history(self):
        features=[
            ("ma_relative_spread",{"period":2,"other_period":4},9),
            ("ma_spread_change",{"period":2,"other_period":4,"lookback":3},6),
            ("ma_spread_window_min",{"period":2,"other_period":4,"window":8},2),
            ("ma_relative_slope",{"period":2,"lookback":3},8),
            ("ma_pair_relative_slope_min",{"period":2,"other_period":4,"lookback":3},6),
            ("ma_slope_window_min",{"period":2,"lookback":3,"window":7},1),
        ]
        rows=dataset([100+i for i in range(20)])["bars"]
        for feature,params,expected_start in features:
            c={"feature":feature,"params":params,"op":"gte","threshold":0,"offset":0}
            self.assertEqual(condition_window_start(12,c),expected_start)
            self.assertIsNotNone(_feature(rows,12,c,1))
            full_value=_feature(rows,12,c,1)
            prefix_value=_feature(rows[:13],12,c,1)
            self.assertAlmostEqual(prefix_value,full_value,msg=feature)
            short_end=2
            self.assertIsNone(_feature(rows[:short_end+1],short_end,c,1),feature+" requires its complete history")
            dirty=copy.deepcopy(rows)
            dirty[expected_start+1]["gap_before"]=True
            self.assertIsNone(_feature(dirty,12,c,1),feature)

        bad={"feature":"ma_relative_slope","params":{"period":2,"lookback":3},"op":"gte","threshold":0,"offset":0}
        negative=dataset([-9,-8,-7,-6,-5,-4,-3,-2,-1,0,1,2,3])["bars"]
        self.assertIsNone(_feature(negative,12,bad,1),"relative slope has no positive reference denominator")

    def test_new_feature_parameter_validation_and_version_stability(self):
        rule=copy.deepcopy(RULE)
        rule["conditions"]=[{"feature":"ma_relative_spread","params":{"period":2,"other_period":4},"op":"gt","threshold":0,"offset":0}]
        self.assertEqual(validate_rule(rule)["conditions"],rule["conditions"])
        for feature,params in (("ma_spread_window_min",{"period":2,"other_period":2,"window":8}),("ma_slope_window_min",{"period":2,"lookback":3,"window":0}),("ma_relative_slope",{"period":2,"lookback":3,"window":7})):
            invalid=copy.deepcopy(rule); invalid["conditions"][0]={**invalid["conditions"][0],"feature":feature,"params":params}
            with self.assertRaises(ValueError): validate_rule(invalid)
        previous={"feature":"ma_slope","params":{"period":5,"lookback":3},"op":"gt","threshold":0,"offset":0}
        unchanged=copy.deepcopy(RULE); unchanged["conditions"]=[previous]
        self.assertEqual(validate_rule(unchanged)["conditions"][0],previous)

    def test_existing_v2_feature_values_and_matches_are_unchanged(self):
        rows=dataset([5,6,7,8,9])["bars"]
        self.assertAlmostEqual(_feature(rows,4,RULE["conditions"][0],1),0.5)
        hits,_=scan_dataset(RULE,dataset([5,6,7,8,9]))
        self.assertEqual([x["signal_time"] for x in hits],[2,3,4,5])

    def test_incomplete_gap_and_source_conflict_bars_are_not_used(self):
        d=dataset([5,6,7,8,9]); d["bars"][3]["gap_before"]=True; d["bars"][4]["is_complete"]=False
        d["conflicts"]=[{"time":2}]
        hits,_=scan_dataset(RULE,d)
        self.assertFalse(any(x["signal_time"] in (2,3,4,5) for x in hits))

    def test_candle_body_and_wick_ratios_and_zero_range(self):
        r=copy.deepcopy(RULE); r["directions"]=["long"]
        r["conditions"]=[{"feature":"candle_body_ratio","params":{},"op":"eq","threshold":0.5,"offset":0}]
        d=dataset([1,2,3]); d["bars"][2].update(open=1,close=2,high=3,low=1)
        hits,_=scan_dataset(r,d); self.assertEqual([x["signal_time"] for x in hits],[3])
        r["conditions"]=[{"feature":"candle_wick_balance","params":{},"op":"eq","threshold":-0.5,"offset":0}]
        hits,_=scan_dataset(r,d); self.assertEqual([x["signal_time"] for x in hits],[3])
        d["bars"][2].update(open=2,close=2,high=2,low=2)
        hits,_=scan_dataset(r,d); self.assertFalse(hits)

    def test_ma_annotation_box_includes_warmed_sma_values(self):
        d=dataset([100+10*i for i in range(70)])
        box=_box(d["bars"],69,{"bars_before":0,"bars_after":0},include_ma=True)
        self.assertEqual(box["start_time"],70)
        self.assertAlmostEqual(box["low"],100+10*((10+69)/2))

class MatchingPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="matching-test-",dir=REVIEW_ROOT)
        self.project=Path(self.temp.name)/"project"; self.project.mkdir()
        self.store=Store(self.project,self.project/"strategy-research")
        self.sid=self.store.create("fixture") ["id"]
        self.live=dataset([5,6,7,8,9])
        self.ms=MatchingStore(self.store,lambda *_:copy.deepcopy(self.live))
        self.ms.put_rule(self.sid,RULE)
    def tearDown(self): self.temp.cleanup()

    def wait_run(self,rid):
        for _ in range(200):
            x=self.ms.get_run(self.sid,rid)
            if x["run"]["status"] not in ("queued","running"): return x
            time.sleep(.01)
        self.fail("scan timed out")

    def test_compressed_scan_creates_run_dataset_directory_and_reopens(self):
        store=Store(self.project)
        sid=store.create("compressed-fixture")["id"]
        live=dataset([5,6,7,8,9])
        matching=MatchingStore(store,lambda *_:copy.deepcopy(live))
        matching.put_rule(sid,RULE)
        request={"rule_id":"ma-rule","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]}

        with patch.dict(os.environ,{"RESEARCH_FROZEN_DATASET_COMPRESSION":"1"}):
            run=matching.start_scan(sid,request)
            result=self._wait_for_run(matching,sid,run["run_id"])
            reopened=MatchingStore(Store(self.project),lambda *_:None,recover=True)
            frozen=reopened.dataset_for_match(sid,run["run_id"],result["matches"][0]["match_id"])["dataset"]

        dataset_path=store._machine_dir(store._item(sid),"scans")/run["run_id"]/"datasets"/"D-001.json"
        self.assertTrue(dataset_path.is_file())
        self.assertEqual(frozen,live)
        reference=json.loads(dataset_path.read_text(encoding="utf-8"))
        raw=canonical_json_bytes(live)
        self.assertEqual(read_dataset_file(self.project,dataset_path,store.root),live)
        self.assertEqual(reference["sha256"],hashlib.sha256(raw).hexdigest())
        object_path=object_root(self.project)/f"{reference['sha256']}.json.gz"
        self.assertEqual(gzip.decompress(object_path.read_bytes()),raw)

    @staticmethod
    def _wait_for_run(matching,sid,run_id):
        for _ in range(300):
            result=matching.get_run(sid,run_id)
            if result["run"]["status"] not in ("queued","running"):
                return result
            time.sleep(.01)
        raise AssertionError("scan timed out")

    def test_version_is_immutable_and_idempotent(self):
        self.assertEqual(self.ms.put_rule(self.sid,RULE)["rule_id"],"ma-rule")
        changed=copy.deepcopy(RULE); changed["name"]="changed"
        with self.assertRaisesRegex(ValueError,"different content"): self.ms.put_rule(self.sid,changed)

    def test_manual_capture_resolves_frozen_match_version_and_rejects_forged_identity(self):
        run=self.ms.start_scan(self.sid,{"rule_id":"ma-rule","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        result=self.wait_run(run["run_id"]); hit=result["matches"][0]
        frozen=self.ms.dataset_for_match(self.sid,run["run_id"],hit["match_id"])["dataset"]
        self.live={**self.live,"dataset_id":"live:new-version","bars":[{**self.live["bars"][0],"close":999}]}
        payload={"contract_id":hit["contract_id"],"timeframe":hit["timeframe"],"dataset_id":hit["dataset_id"],"source_match_capture":{"strategy_id":self.sid,"run_id":run["run_id"],"match_id":hit["match_id"],"contract_id":hit["contract_id"],"timeframe":hit["timeframe"],"dataset_id":hit["dataset_id"]}}
        trusted=_trusted_manual_capture_source(self.ms,self.sid,payload)
        self.assertEqual(trusted["dataset_id"],frozen["dataset_id"])
        self.assertEqual(trusted["bars"][0]["close"],frozen["bars"][0]["close"])
        self.assertNotEqual(trusted["bars"][0]["close"],self.live["bars"][0]["close"])
        self.assertEqual(payload["manual_capture_source"]["schema"],"manual-capture-from-match/v1")
        self.assertNotIn("source_match_capture",payload)
        for field,value in (("dataset_id","forged"),("contract_id","mt4:OTHER"),("timeframe","1d")):
            forged={"contract_id":hit["contract_id"],"timeframe":hit["timeframe"],"dataset_id":hit["dataset_id"],"source_match_capture":{"strategy_id":self.sid,"run_id":run["run_id"],"match_id":hit["match_id"],"contract_id":hit["contract_id"],"timeframe":hit["timeframe"],"dataset_id":hit["dataset_id"]}}
            forged[field]=value
            with self.assertRaisesRegex(ValueError,"does not match"):
                _trusted_manual_capture_source(self.ms,self.sid,forged)
        forged={"contract_id":hit["contract_id"],"timeframe":hit["timeframe"],"dataset_id":hit["dataset_id"],"source_match_capture":{"strategy_id":"STR-FORGED","run_id":run["run_id"],"match_id":hit["match_id"],"contract_id":hit["contract_id"],"timeframe":hit["timeframe"],"dataset_id":hit["dataset_id"]}}
        with self.assertRaisesRegex(ValueError,"invalid strategy"):
            _trusted_manual_capture_source(self.ms,self.sid,forged)

    def test_scan_freezes_dataset_and_feedback_uses_cas(self):
        run=self.ms.start_scan(self.sid,{"rule_id":"ma-rule","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        result=self.wait_run(run["run_id"]); self.assertEqual(result["run"]["status"],"completed")
        hit=result["matches"][0]
        self.live["bars"][0]["close"]=-999
        frozen=self.ms.dataset_for_match(self.sid,run["run_id"],hit["match_id"])
        self.assertEqual(frozen["dataset"]["bars"][0]["close"],5)
        payload={"pattern_fit":"match","note":"shape fits","box_notes":{},"expected_revision":0}
        self.ms.add_feedback(self.sid,run["run_id"],hit["match_id"],payload)
        with self.assertRaisesRegex(ValueError,"revision_conflict"):
            self.ms.add_feedback(self.sid,run["run_id"],hit["match_id"],payload)
        next_payload={**payload,"pattern_fit":"uncertain","expected_revision":1}
        self.ms.add_feedback(self.sid,run["run_id"],hit["match_id"],next_payload)
        reread=self.ms.get_run(self.sid,run["run_id"])
        self.assertEqual([x["revision"] for x in reread["feedback"]],[1,2])
        self.assertEqual(reread["summary"]["uncertain"],1)

    def test_sparse_feedback_keeps_independent_axes_and_current_projection_updates_on_refresh(self):
        run=self.ms.start_scan(self.sid,{"rule_id":"ma-rule","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        result=self.wait_run(run["run_id"]); hit=result["matches"][0]; mid=hit["match_id"]; total=len(result["matches"])
        legacy={"pattern_fit":"uncertain","note":"legacy note","box_notes":{"context":"old context"},"expected_revision":0}
        self.ms.add_feedback(self.sid,run["run_id"],mid,legacy)
        self.assertNotIn("outcome",self.ms.get_run(self.sid,run["run_id"])["feedback"][-1])
        self.assertEqual(self.ms.get_run(self.sid,run["run_id"])["summary"]["outcome_counts"],{"unreviewed":total,"success":0,"failure":0,"pending":0})
        second=self.ms.add_feedback(self.sid,run["run_id"],mid,{"outcome":"success","expected_revision":1})["feedback"]
        self.assertEqual((second["outcome"],second["pattern_fit"],second["note"],second["box_notes"]),("success","uncertain","legacy note",{"context":"old context"}))
        third=self.ms.add_feedback(self.sid,run["run_id"],mid,{"pattern_fit":"mismatch","expected_revision":2})["feedback"]
        self.assertEqual((third["outcome"],third["pattern_fit"]),("success","mismatch"))
        fourth=self.ms.add_feedback(self.sid,run["run_id"],mid,{"outcome":"pending","expected_revision":3})["feedback"]
        self.assertEqual((fourth["outcome"],fourth["pattern_fit"],fourth["note"]),("pending","mismatch","legacy note"))
        summary=self.ms.get_run(self.sid,run["run_id"])["summary"]
        self.assertEqual(summary["mismatch"],1)
        self.assertEqual(summary["outcome_counts"],{"unreviewed":total-1,"success":0,"failure":0,"pending":1})
        self.assertEqual(summary["outcome_reviewed_count"],1)
        refreshed=self.store.refresh_research(self.sid)
        evidence_path=Path(refreshed["paths"]["reviewed_evidence"]["absolute_path"])
        frozen=json.loads(evidence_path.read_text(encoding="utf-8"))["runs"][0]
        self.assertEqual([x["revision"] for x in frozen["feedback_history"]],[1,2,3,4])
        self.assertEqual(frozen["latest_feedback"][0]["outcome"],"pending")
        self.assertEqual(refreshed["reviewed_count"],1)
        progress=Path(refreshed["paths"]["progress"]["absolute_path"]).read_text(encoding="utf-8")
        self.assertNotIn("outcome=待判断",progress)
        self.ms.add_feedback(self.sid,run["run_id"],mid,{"outcome":"failure","expected_revision":4})
        before_refresh=json.loads(evidence_path.read_text(encoding="utf-8"))["runs"][0]
        self.assertEqual(before_refresh["latest_feedback"][0]["outcome"],"pending","projection changes only when explicitly refreshed")
        refreshed=self.store.refresh_research(self.sid)
        after=json.loads(Path(refreshed["paths"]["reviewed_evidence"]["absolute_path"]).read_text(encoding="utf-8"))["runs"][0]
        self.assertEqual(after["latest_feedback"][0]["outcome"],"failure")

    def test_concurrent_sparse_feedback_compare_and_swap_appends_once(self):
        run=self.ms.start_scan(self.sid,{"rule_id":"ma-rule","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        result=self.wait_run(run["run_id"]); mid=result["matches"][0]["match_id"]
        barrier=threading.Barrier(2); outcomes=[]
        def submit(body):
            barrier.wait()
            try: outcomes.append(self.ms.add_feedback(self.sid,run["run_id"],mid,{**body,"expected_revision":0})["feedback"])
            except ValueError as exc: outcomes.append(exc)
        threads=[threading.Thread(target=submit,args=({"outcome":"success"},)),threading.Thread(target=submit,args=({"pattern_fit":"match"},))]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertEqual(sum(isinstance(x,dict) for x in outcomes),1)
        self.assertEqual(sum(isinstance(x,ValueError) and "revision_conflict" in str(x) for x in outcomes),1)
        self.assertEqual(len(self.ms.get_run(self.sid,run["run_id"])["feedback"]),1)

    def test_http_feedback_commits_even_when_markdown_refresh_fails(self):
        run=self.ms.start_scan(self.sid,{"rule_id":"ma-rule","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        result=self.wait_run(run["run_id"]); hit=result["matches"][0]
        old_store,old_matching=server.Handler.store,server.Handler._matching
        httpd=sandbox_http_server(server.Handler)
        thread=threading.Thread(target=httpd.serve_forever,daemon=True)
        try:
            server.Handler.store=self.store; server.Handler._matching=self.ms
            thread.start()
            url=f"http://127.0.0.1:{httpd.server_port}/api/strategies/{self.sid}/scans/{run['run_id']}/matches/{hit['match_id']}/feedback"
            request=urllib.request.Request(url,data=json.dumps({"outcome":"success","expected_revision":0}).encode(),headers={"Content-Type":"application/json"},method="POST")
            with patch.object(self.store,"refresh_markdown",side_effect=OSError("fixture markdown failure")):
                with urllib.request.urlopen(request,timeout=3) as response:
                    body=json.loads(response.read().decode())
                    self.assertEqual(response.status,200)
            self.assertEqual(body["feedback"]["outcome"],"success")
            self.assertIn("markdown_refresh_warning",body)
            persisted=self.ms.get_run(self.sid,run["run_id"])["feedback"]
            self.assertEqual(len(persisted),1)
            self.assertEqual(persisted[0]["revision"],1)
        finally:
            httpd.shutdown(); thread.join(timeout=2); httpd.server_close()
            server.Handler.store=old_store; server.Handler._matching=old_matching

    def test_process_rule_scan_persists_stage_boxes_and_reconciled_diagnostics(self):
        process={"schema":"research.process-rule/v1","rule_id":"process-fixture","version":"v1","name":"process fixture","status":"candidate","purpose":"entry","directions":["long"],"decision":"completed_bar_close","dedup":"first_confirmation","stages":[{"id":"flat","name":"flat stage","min_bars":2,"max_bars":3,"max_failures":0,"conditions":[{"feature":"candle_body_ratio","params":{},"op":"eq","threshold":0.0}]}]}
        self.ms.put_rule(self.sid,process)
        run=self.ms.start_scan(self.sid,{"rule_id":"process-fixture","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        result=self.wait_run(run["run_id"]); self.assertEqual(result["run"]["status"],"completed")
        hit=result["matches"][0]
        self.assertEqual(hit["process_stages"][0]["box"]["start_time"],1)
        self.assertIn("conditions_evaluated",hit["process_stages"][0])
        diag=result["run"]["diagnostics"]
        self.assertEqual(diag["in_range_rows"]*diag["direction_count"],diag["excluded_candidates"]+diag["evaluated_candidates"]+diag["unprocessed_candidates"])
        self.assertEqual(diag["evaluated_candidates"],diag["matched_candidates"]+diag["nonmatching_candidates"]+diag["reasons"].get("dedup_suppressed",0))
        self.assertEqual(result["run"]["coverage"][0]["diagnostics"]["matched_candidates"],diag["matched_candidates"])
        first_feedback={"pattern_fit":"match","note":"stage looks right","box_notes":{"overall_range":"whole move","stage:flat":"flat segment"},"expected_revision":0}
        self.ms.add_feedback(self.sid,run["run_id"],hit["match_id"],first_feedback)
        with self.assertRaisesRegex(ValueError,"known box keys"):
            self.ms.add_feedback(self.sid,run["run_id"],hit["match_id"],{"pattern_fit":"match","note":"bad key","box_notes":{"stage:unknown":"no"},"expected_revision":1})
        refreshed=self.store.refresh_research(self.sid)
        evidence_path=Path(refreshed["paths"]["reviewed_evidence"]["absolute_path"])
        frozen=json.loads(evidence_path.read_text(encoding="utf-8"))["runs"]
        frozen_run=next(x for x in frozen if x["manifest"]["run_id"]==run["run_id"])
        self.assertEqual(frozen_run["latest_feedback"][0]["box_notes"]["stage:flat"],"flat segment")
        second={**first_feedback,"pattern_fit":"uncertain","note":"revised","expected_revision":1}
        self.ms.add_feedback(self.sid,run["run_id"],hit["match_id"],second)
        updated=self.ms.get_run(self.sid,run["run_id"])
        self.assertEqual([x["revision"] for x in updated["feedback"]],[1,2])
        before_refresh=json.loads(evidence_path.read_text(encoding="utf-8"))["runs"]
        before_run=next(x for x in before_refresh if x["manifest"]["run_id"]==run["run_id"])
        self.assertEqual(before_run["latest_feedback"][0]["box_notes"]["stage:flat"],"flat segment")
        refreshed=self.store.refresh_research(self.sid)
        after=json.loads(Path(refreshed["paths"]["reviewed_evidence"]["absolute_path"]).read_text(encoding="utf-8"))["runs"]
        after_run=next(x for x in after if x["manifest"]["run_id"]==run["run_id"])
        self.assertEqual(after_run["latest_feedback"][0]["note"],"revised")

    def test_current_projection_keeps_feedback_state_until_refresh(self):
        run=self.ms.start_scan(self.sid,{"rule_id":"ma-rule","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        result=self.wait_run(run["run_id"]); hit=result["matches"][0]
        self.ms.add_feedback(self.sid,run["run_id"],hit["match_id"],{"pattern_fit":"match","note":"first","box_notes":{},"expected_revision":0})
        refreshed=self.store.refresh_research(self.sid)
        path=Path(refreshed["paths"]["reviewed_evidence"]["absolute_path"])
        frozen=json.loads(path.read_text(encoding="utf-8"))["runs"][0]
        self.ms.add_feedback(self.sid,run["run_id"],hit["match_id"],{"pattern_fit":"mismatch","note":"later","box_notes":{},"expected_revision":1})
        prior=json.loads(path.read_text(encoding="utf-8"))["runs"][0]
        self.assertEqual(prior["latest_feedback"][0]["note"],"first")
        self.assertEqual(frozen["latest_feedback"][0]["note"],"first")
        refreshed=self.store.refresh_research(self.sid)
        after=json.loads(Path(refreshed["paths"]["reviewed_evidence"]["absolute_path"]).read_text(encoding="utf-8"))["runs"][0]
        self.assertEqual(after["latest_feedback"][0]["note"],"later")

    def test_markdown_uses_exact_snapshot_wall_clock_per_boundary_without_timezone_shift(self):
        item=self.store._item(self.sid); folder=self.store._folder_path(item)
        snapshot={"time_basis":"Asia/Shanghai","bars":[
            {"time":1111,"source_time":"2026-09-23T09:30:00","open":1,"high":2,"low":0,"close":1,"is_complete":True},
            {"time":2222,"bar_end":"2026-09-23T09:35:00","open":1,"high":2,"low":0,"close":1,"is_complete":True},
        ]}
        snapshot_path=self.store._machine_dir(self.store._item(self.sid),"datasets")/"time-fixture.json"; self.store._write(snapshot_path,snapshot)
        sample={"id":"S-0001","revision":1,"snapshot_path":str(snapshot_path.relative_to(self.project)).replace("\\","/"),"contract_id":"mt4:TEST","timeframe":"5m","context":{"start_time":1111,"end_time":2222,"low":0,"high":2},"entry_stop_loss":{"start_time":1111,"end_time":2222,"reference_time":2222,"price":0.5,"price_source":"manual"}}
        lookup=Store._snapshot_source_time_lookup(sample,str(folder.relative_to(self.project)),self.project)
        self.assertEqual(lookup["1111"]["value"],"2026-09-23T09:30:00")
        self.assertEqual(lookup["2222"]["value"],"2026-09-23T09:35:00")
        self.assertEqual(lookup["2222"]["kind"],"bar_end")
        self.assertEqual(lookup["1111"]["time_basis"],"Asia/Shanghai")

    def test_match_cap_reports_actual_coverage_and_unscanned_targets(self):
        self.ms.MATCH_LIMIT=1
        run=self.ms.start_scan(self.sid,{"rule_id":"ma-rule","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"},{"contract_id":"mt4:NOT-ATTEMPTED","timeframe":"60m"}]})
        result=self.wait_run(run["run_id"])
        self.assertEqual(result["run"]["status"],"partial")
        self.assertEqual(result["run"]["progress"],{"done":1,"total":2})
        self.assertEqual(result["run"]["coverage"][0]["scanned_row_count"],3)
        self.assertEqual(len(result["run"]["unscanned_targets"]),1)
        hit=result["matches"][0]
        with self.assertRaisesRegex(ValueError,"box_notes"):
            self.ms.add_feedback(self.sid,run["run_id"],hit["match_id"],{"pattern_fit":"match","note":"test","box_notes":{"entry_ma":{"invalid":"nested object"}},"expected_revision":0})

    def test_markdown_evidence_read_does_not_interrupt_running_scan(self):
        entered=threading.Event(); release=threading.Event()
        def slow_loader(*_):
            entered.set(); release.wait(2); return copy.deepcopy(self.live)
        slow=MatchingStore(self.store,slow_loader,recover=False)
        run=slow.start_scan(self.sid,{"rule_id":"ma-rule","rule_version":"v1","targets":[{"contract_id":"mt4:TEST","timeframe":"60m"}]})
        self.assertTrue(entered.wait(1))
        item=self.store._item(self.sid)
        evidence=self.store._current_matching_evidence(item)
        self.assertNotIn("warning",evidence)
        self.assertEqual(slow.get_run(self.sid,run["run_id"])["run"]["status"],"running")
        release.set(); self.wait_run(run["run_id"])

    def test_concurrent_first_handler_requests_share_one_matching_store(self):
        old_store,old_matching=server.Handler.store,server.Handler._matching
        try:
            server.Handler.store=self.store; server.Handler._matching=None
            barrier=threading.Barrier(8); results=[]
            def get_matching():
                handler=object.__new__(server.Handler); barrier.wait(); results.append(handler.matching())
            threads=[threading.Thread(target=get_matching) for _ in range(8)]
            for t in threads:t.start()
            for t in threads:t.join()
            self.assertEqual(len(results),8)
            self.assertTrue(all(x is results[0] for x in results))
        finally:
            server.Handler.store=old_store; server.Handler._matching=old_matching

if __name__=="__main__": unittest.main()
