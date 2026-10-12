import copy
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).parents[1]
sys.path.insert(0,str(HERE))
from quality import gap_flag, gap_before_row, row_quality, research_admission, window_quality
from process_rule_engine import scan_dataset as scan_process
from rule_engine import scan_dataset as scan_regular
from evolution_rule_engine import scan_dataset as scan_evolution

PROCESS={"schema":"research.process-rule/v1","rule_id":"warmup-test","version":"v1","name":"warmup test","status":"candidate","purpose":"entry","directions":["long"],"decision":"completed_bar_close","dedup":"first_confirmation","quality":{"require_warmup_sufficient":True},"stages":[{"id":"s","name":"signal","min_bars":1,"max_bars":1,"max_failures":0,"conditions":[{"feature":"ma_slope","params":{"period":5,"lookback":1},"op":"gt","threshold":0}]}]}

def _bars(n):
    out=[]
    for i in range(n):
        close=100+i
        out.append({"time":i+1,"open":close-0.5,"high":close+1,"low":close-1,"close":close,"is_complete":True,"gap_before":None if i==0 else "0"})
    return out

class ScanAdmissionQualityTests(unittest.TestCase):
    def test_gap_values_preserve_unknown_zero_and_positive_boundaries(self):
        self.assertIsNone(gap_flag(None))
        self.assertIs(gap_flag("0"),False)
        self.assertIs(gap_flag(False),False)
        self.assertIs(gap_flag(1),True)
        self.assertIs(gap_flag("2"),True)
        self.assertTrue(row_quality({**_bars(1)[0],"gap_before":2})[0] is False)
        row={**_bars(1)[0],"gap_before":None}
        self.assertFalse(row_quality(row)[0])
        self.assertTrue(row_quality(row,research_context=True)[0])

    def test_gap_is_local_to_dependency_window(self):
        rows=_bars(8); rows[4]["gap_before"]=2
        self.assertEqual(gap_before_row(rows[4]),True)
        self.assertTrue(window_quality(rows,4,6,research_context=True)[0])
        self.assertEqual(window_quality(rows,3,6,research_context=True),(False,"gap"))

    def test_review_required_warmup_is_derived_and_explicit_false_vetoes(self):
        data={"dataset_id":"fixture","status":"review_required","review_flags":["historical_sessions_not_independently_verified"],"bars":_bars(60)}
        self.assertTrue(research_admission(data)["allowed"])
        hits,errors=scan_process(PROCESS,data,quality_context={"admitted":True})
        self.assertFalse(errors)
        self.assertTrue(hits)
        veto=copy.deepcopy(data); veto["bars"][40]["warmup_sufficient"]=False
        veto_hits,_=scan_process(PROCESS,veto,quality_context={"admitted":True})
        self.assertNotIn(41,[x["signal_time"] for x in veto_hits])
        self.assertIn(47,[x["signal_time"] for x in veto_hits])

    def test_unapproved_flags_and_malformed_ohlc_block_admission(self):
        data={"status":"review_required","review_flags":["future_unknown_review_flag"],"bars":_bars(2)}
        self.assertFalse(research_admission(data)["allowed"])
        data={"status":"review_required","review_flags":[],"bars":_bars(2)}
        data["bars"][0]["open"]=float("nan")
        self.assertIn("required_ohlc_invalid",research_admission(data)["blocking_reasons"])

    def test_required_warmup_false_on_signal_blocks_negative_offset(self):
        rule={"schema":"research.rule/v1","rule_id":"warm-offset","version":"v1","name":"warm offset","status":"candidate","purpose":"entry","directions":["long"],"decision":"completed_bar_close","quality":{"require_warmup_sufficient":True},"conditions":[{"feature":"close_ma_gap","params":{"period":2},"op":"gt","threshold":0,"offset":-1}]}
        rows=_bars(10)
        rows[4]["warmup_sufficient"]=False
        data={"status":"review_required","review_flags":["historical_sessions_not_independently_verified"],"bars":rows}
        hits,_=scan_regular(rule,data,quality_context={"admitted":True})
        self.assertNotIn(5,[x["signal_time"] for x in hits])
        rows[4]["warmup_sufficient"]="mystery"
        hits,_=scan_regular(rule,{**data,"bars":rows},quality_context={"admitted":True})
        self.assertNotIn(5,[x["signal_time"] for x in hits])

    def test_evolution_signal_warmup_false_and_invalid_are_vetoes(self):
        rule={"schema":"research.evolution-rule/v1","rule_id":"evo-warm","version":"v1","name":"evo warm","status":"candidate","purpose":"evolution","decision":"completed_bar_close","orientations":["up"],"dedup":"first_confirmation","quality":{"require_warmup_sufficient":True},"stages":[{"id":"prior","name":"prior","start_offset":-1,"end_offset":-1,"conditions":[{"feature":"ma_slope","params":{"period":2,"lookback":1},"op":"gt","threshold":0}]}]}
        for veto in (False,"mystery"):
            rows=_bars(6); rows[3]["warmup_sufficient"]=veto
            data={"status":"review_required","review_flags":["historical_sessions_not_independently_verified"],"bars":rows}
            hits,_=scan_evolution(rule,data,quality_context={"admitted":True})
            self.assertNotIn(4,[x["confirmation_time"] for x in hits])

    def test_process_known_path_cache_keeps_origin_and_stage_boundary_gap(self):
        rule=copy.deepcopy(PROCESS); rule["quality"]={}
        rule["stages"]=[
            {"id":"a","name":"a","min_bars":1,"max_bars":1,"max_failures":0,"conditions":[{"feature":"candle_body_ratio","params":{},"op":"gt","threshold":100}]},
            {"id":"b","name":"b","min_bars":1,"max_bars":2,"max_failures":0,"conditions":[{"feature":"candle_body_ratio","params":{},"op":"gt","threshold":100}]},
            {"id":"c","name":"c","min_bars":1,"max_bars":1,"max_failures":0,"conditions":[{"feature":"candle_body_ratio","params":{},"op":"gt","threshold":100}]},
        ]
        rows=_bars(4); rows[1]["gap_before"]=2
        diag={"total_rows":0,"direction_count":0,"in_range_rows":0,"evaluated_candidates":0,"matched_candidates":0,"nonmatching_candidates":0,"excluded_candidates":0,"unprocessed_candidates":0,"reasons":{}}
        hits,_=scan_process(rule,{"bars":rows},quality_context={"admitted":True},diagnostics=diag)
        self.assertFalse(hits)
        self.assertGreater(diag["evaluated_candidates"],0)

    def test_window_cache_returns_same_boundary_decision(self):
        rows=_bars(8); rows[5]["gap_before"]="2"
        expected=window_quality(rows,3,6,research_context=True)
        cache={}
        self.assertEqual(window_quality(rows,3,6,research_context=True,cache=cache),expected)
        self.assertEqual(window_quality(rows,3,6,research_context=True,cache=cache),expected)
        self.assertIn(("window",3,6,True,False),cache)

if __name__=="__main__": unittest.main()
