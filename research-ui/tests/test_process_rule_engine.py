import copy, sys, unittest
import inspect
import re
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).parents[1]
sys.path.insert(0,str(HERE))
import process_rule_engine as process_engine
from process_rule_engine import scan_dataset, validate_rule
from quality import parse_flag, row_quality, new_diagnostics

RULE={"schema":"research.process-rule/v1","rule_id":"process-test","version":"v1","name":"bounded process","status":"candidate","purpose":"entry","directions":["long"],"decision":"completed_bar_close","dedup":"first_confirmation","stages":[{"id":"rise","name":"rise","min_bars":2,"max_bars":3,"max_failures":1,"conditions":[{"feature":"candle_body_ratio","params":{},"op":"gt","threshold":0.5}]}]}

def bars(pass_flags):
    out=[]
    for i,passed in enumerate(pass_flags):
        lo=100+i*2
        out.append({"time":i+1,"source_time":i+1,"open":lo,"close":lo+(1 if passed else 0),"low":lo,"high":lo+1,"is_complete":True,"gap_before":"0","is_gap":0,"conflict":"false","has_conflict":0,"source_conflict":False})
    return out

def ds(flags): return {"dataset_id":"fixture:v1","contract_id":"mt4:T","timeframe":"1d","bars":bars(flags)}

def unoptimized_reference():
    """Compile an old-search reference by reversing the local pruning and scan gate."""
    source=inspect.getsource(process_engine)
    gate="        if not (in_ranges[end] or (end+1<len(in_ranges) and in_ranges[end+1])):\n            continue\n"
    assert gate in source
    source=source.replace(gate,"",1)
    bounded="        return range(lo,hi+1) if lo<=hi else ()"
    assert source.count(bounded)==1
    source=source.replace(bounded,'        return range(spec["min_bars"],spec["max_bars"]+1)',1)
    source,count=re.subn(r"(?m)^(\s*)a=cursor; z=a\+length-1$",r"\1a=cursor; z=a+length-1\n\1if z>end: break",source)
    assert count==2
    namespace=process_engine.__dict__.copy()
    exec(compile(source,process_engine.__file__+"<unoptimized-reference>","exec"),namespace)
    return namespace["scan_dataset"]

class ProcessRuleTests(unittest.TestCase):
    def test_process_schema_accepts_new_historical_window_feature_and_rejects_bad_params(self):
        rule=copy.deepcopy(RULE)
        rule["stages"][0]["min_bars"]=1; rule["stages"][0]["max_bars"]=1; rule["stages"][0]["max_failures"]=0
        rule["stages"][0]["conditions"]=[{"feature":"ma_slope_window_min","params":{"period":2,"lookback":3,"window":7},"op":"gt","threshold":0}]
        data=ds([True]*24)
        closes=[100+2*i for i in range(24)]
        for row,close in zip(data["bars"],closes): row.update(open=close,close=close,low=close-1,high=close+1)
        hits,errors=scan_dataset(rule,data)
        self.assertFalse(errors)
        self.assertEqual([x["signal_time"] for x in hits],[12],"the historical feature first has enough data at t-7..t-1; the signal bar is not in that window")
        invalid=copy.deepcopy(rule); invalid["stages"][0]["conditions"][0]["params"]["window"]=0
        with self.assertRaises(ValueError): validate_rule(invalid)

    def test_pair_slope_process_condition_then_both_ma_confirmation(self):
        rule=copy.deepcopy(RULE)
        rule["directions"]=["long"]
        rule["stages"]=[
            {"id":"either-turn","name":"either average still needs recovery","min_bars":1,"max_bars":1,"max_failures":0,"conditions":[{"feature":"ma_pair_slope_min","params":{"period":5,"other_period":10,"lookback":1},"op":"lte","threshold":0}]},
            {"id":"both-recover","name":"both averages recover","min_bars":1,"max_bars":1,"max_failures":0,"conditions":[{"feature":"ma_slope","params":{"period":5,"lookback":1},"op":"gt","threshold":0},{"feature":"ma_slope","params":{"period":10,"lookback":1},"op":"gt","threshold":0}]},
        ]
        closes=[100,90,80,70,60,50,45,55,65,75,85,95]
        data=ds([True]*len(closes))
        for row,close in zip(data["bars"],closes): row.update(open=close,close=close,low=close-1,high=close+1)
        hits,_=scan_dataset(rule,data)
        self.assertEqual([hit["signal_time"] for hit in hits],[12],"the prior stage accepts either average as still weak, and the final stage requires both slopes to recover")

    def test_tristate_false_and_unknown_quality(self):
        for value in (False,0,0.0,"0","false"): self.assertIs(parse_flag(value),False)
        row=bars([True])[0]; row["gap_before"]="mystery"
        valid,reasons,_=row_quality(row)
        self.assertFalse(valid); self.assertIn("unknown_quality",reasons)
        row=bars([True])[0]; row["gap_before"]="0"
        self.assertTrue(row_quality(row)[0])

    def test_variable_duration_and_tolerated_failure(self):
        hits,errors=scan_dataset(RULE,ds([True,False,True]))
        self.assertFalse(errors); self.assertEqual([x["signal_time"] for x in hits],[2])
        self.assertEqual(hits[0]["process_stages"][0]["box"]["start_time"],1)
        self.assertEqual(hits[0]["process_stages"][0]["failures"],1)

    def test_invalid_bar_interrupts_and_future_does_not_change_prefix(self):
        data=ds([True,True,True,True]); data["bars"][1]["gap_before"]="unknown"
        hits,_=scan_dataset(RULE,data)
        self.assertEqual([x["signal_time"] for x in hits],[4])
        first,_=scan_dataset(RULE,ds([True,True]))
        later,_=scan_dataset(RULE,ds([True,True,False,True]))
        self.assertEqual([x["signal_time"] for x in first],[x["signal_time"] for x in later if x["signal_time"]<=2])

    def test_unavailable_feature_breaks_dedup_transition(self):
        data=ds([True,True,True,True,True])
        middle=data["bars"][2]
        middle.update(open=middle["close"],low=middle["close"],high=middle["close"])
        hits,_=scan_dataset(RULE,data)
        self.assertEqual([x["signal_time"] for x in hits],[2,5])
        self.assertEqual(hits[0]["process_stages"][0]["failures"],0)

    def test_mirror_direction_and_diagnostics_reconcile(self):
        long_data=ds([True,True]); a,_=scan_dataset(RULE,long_data)
        short_rule=copy.deepcopy(RULE); short_rule["directions"]=["short"]
        mirrored=ds([True,True])
        for row in mirrored["bars"]:
            row["open"],row["close"]=row["close"],row["open"]
        b,_=scan_dataset(short_rule,mirrored)
        self.assertEqual(len(a),len(b))
        diag=new_diagnostics(); scan_dataset(RULE,ds([True,False,True]),diagnostics=diag)
        self.assertEqual(diag["evaluated_candidates"],diag["matched_candidates"]+diag["nonmatching_candidates"]+diag["reasons"].get("dedup_suppressed",0))

    def test_bound_rejects_oversized_search(self):
        bad=copy.deepcopy(RULE); bad["stages"][0]["max_bars"]=257
        with self.assertRaises(ValueError): validate_rule(bad)

    def test_diagnostics_reconcile_in_range_rows_exclusions_and_dedup(self):
        data=ds([True]*180)
        data["bars"][49]["gap_before"]="unknown"
        diag=new_diagnostics(); hits,errors=scan_dataset(RULE,data,from_time=20,to_time=170,diagnostics=diag)
        self.assertFalse(errors)
        total=diag["in_range_rows"]*diag["direction_count"]
        self.assertEqual(total,diag["excluded_candidates"]+diag["evaluated_candidates"]+diag["unprocessed_candidates"])
        self.assertEqual(diag["evaluated_candidates"],diag["matched_candidates"]+diag["nonmatching_candidates"]+diag["reasons"].get("dedup_suppressed",0))
        self.assertEqual(diag["in_range_rows"],151)

    def test_match_cap_reports_unprocessed_candidate_separately(self):
        cap_rule=copy.deepcopy(RULE); cap_rule["stages"][0]["max_failures"]=0
        diag=new_diagnostics(); hits,errors=scan_dataset(cap_rule,ds([True,True,False,True,True]+[True]*195),match_limit=1,diagnostics=diag)
        self.assertEqual(len(hits),1); self.assertEqual(errors[0]["type"],"match_limit")
        self.assertEqual(diag["unprocessed_candidates"],196)
        total=diag["in_range_rows"]*diag["direction_count"]
        self.assertEqual(total,diag["excluded_candidates"]+diag["evaluated_candidates"]+diag["unprocessed_candidates"])

    def test_window_gate_only_matches_preceding_and_in_range_rows(self):
        data=ds([True]*1000)
        calls=[]
        original=process_engine._match_at
        def counted(*args,**kwargs):
            calls.append(args[1])
            return original(*args,**kwargs)
        with patch.object(process_engine,"_match_at",side_effect=counted):
            hits,errors=scan_dataset(RULE,data,from_time=500,to_time=501)
        self.assertFalse(errors)
        self.assertEqual(calls,[498,499,500])
        self.assertEqual(hits,[])

    def test_window_gate_preserves_bad_time_errors_outside_range_in_order(self):
        data=ds([True]*12)
        data["bars"][1]["time"]="bad-a"
        data["bars"][8]["time"]="bad-b"
        hits,errors=scan_dataset(RULE,data,from_time=5,to_time=6)
        self.assertEqual([e["signal_time"] for e in errors],["bad-a","bad-b"])
        self.assertEqual(hits,[])

    def test_window_gate_keeps_prior_bar_for_dedup_across_range_start(self):
        data=ds([True]*8)
        hits,errors=scan_dataset(RULE,data,from_time=3,to_time=4)
        self.assertFalse(errors)
        # The hit starts before the requested window and remains active at its edge.
        self.assertEqual(hits,[])

    def test_stage_budget_optimization_preserves_multistage_evidence(self):
        rule=copy.deepcopy(RULE)
        rule["stages"]=[
            {"id":"first","name":"first","min_bars":1,"max_bars":3,"max_failures":0,"conditions":[{"feature":"candle_body_ratio","params":{},"op":"gt","threshold":0.5}]},
            {"id":"last","name":"last","min_bars":1,"max_bars":2,"max_failures":0,"conditions":[{"feature":"candle_wick_balance","params":{},"op":"gt","threshold":-1}]},
        ]
        data=ds([True]*6)
        hits,errors=scan_dataset(rule,data)
        self.assertFalse(errors)
        # Earliest start and ascending feasible lengths choose the first 1+1 fit.
        self.assertEqual([x["signal_time"] for x in hits],[2])
        for hit in hits:
            stages=hit["process_stages"]
            self.assertEqual([(s["id"],s["box"]["start_index"],s["box"]["end_index"]) for s in stages],[("first",0,0),("last",1,1)])
            self.assertEqual([c["offset"] for s in stages for c in s["conditions_evaluated"]],[-1,0])

    def test_optimized_scan_matches_unoptimized_reference_exactly(self):
        reference=unoptimized_reference()
        multistage=copy.deepcopy(RULE)
        multistage["stages"]=[
            {"id":"first","name":"first","min_bars":1,"max_bars":3,"max_failures":1,"conditions":[{"feature":"candle_body_ratio","params":{},"op":"gt","threshold":0.5}]},
            {"id":"last","name":"last","min_bars":1,"max_bars":2,"max_failures":1,"conditions":[{"feature":"candle_wick_balance","params":{},"op":"gt","threshold":-1}]},
        ]
        cases=[]
        plain=ds([True,False,True,True,False,True,True,True])
        cases.append((RULE,plain,{}))
        unknown=ds([True]*10); unknown["bars"][4]["gap_before"]="unknown"
        cases.append((multistage,unknown,{}))
        discontinuous=ds([True,True,False,True,True,False,True,True])
        discontinuous["bars"][2]["time"],discontinuous["bars"][3]["time"]=70,4
        discontinuous["bars"][6]["time"]="bad-time"
        cases.append((multistage,discontinuous,{"from_time":4,"to_time":6}))
        cap=ds([True,True,False,True,True]+[True]*12)
        cases.append((RULE,cap,{"match_limit":1}))
        for rule,data,kwargs in cases:
            optimized_diag=new_diagnostics()
            reference_diag=new_diagnostics()
            actual=scan_dataset(copy.deepcopy(rule),copy.deepcopy(data),diagnostics=optimized_diag,**kwargs)
            expected=reference(copy.deepcopy(rule),copy.deepcopy(data),diagnostics=reference_diag,**kwargs)
            self.assertEqual(actual,expected)
            self.assertEqual(optimized_diag,reference_diag)

if __name__=="__main__": unittest.main()
