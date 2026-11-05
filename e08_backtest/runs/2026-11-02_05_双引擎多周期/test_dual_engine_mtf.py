"""Meaningful boundary/causality tests; production imports remain read-only."""
from __future__ import annotations
import sys
sys.dont_write_bytecode=True
import copy
import math
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from dual_engine import load_resources, load_dataset, ROOT, detect_frame, mtf_context, normalize_dataset
from dual_simulation import simulate, summarize
from scorer_v5 import score_v5
from engine import prepare_series


class V5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.resources=load_resources()
    def candidate(self,d=0.35,pb=2):
        return {"direction":"long","s_period":10,"features":{"close_minus_slow_atr":d,"s_pullback_len":pb,"s_present":1}}
    def context(self):return dict(open=100,close=100.5,high=100.7,low=99.9,atr=1,consec_same_color_bars=1)
    def test_boundaries_and_chase(self):
        for d in (0,0.8):self.assertTrue(score_v5(self.resources['model'],self.candidate(d),self.context())['actionable'])
        for d in (-0.0001,0.8001):self.assertFalse(score_v5(self.resources['model'],self.candidate(d),self.context())['actionable'])
        for pb in (0,4):self.assertFalse(score_v5(self.resources['model'],self.candidate(pb=pb),self.context())['actionable'])
        m=score_v5(self.resources['model'],self.candidate(),{**self.context(),'consec_same_color_bars':3})
        self.assertIn('blocked_by_chase_veto',m['veto_reasons'])
    def test_exact_coordinate_replacement(self):
        from aesthetic import scorer
        model=self.resources['model'];c=self.candidate();result=score_v5(model,c,self.context())
        v=scorer.vector(c);idx=model['columns'].index('close_sweet_spot');v[idx]=1.
        z=sum((float(x)-mu)/sd*w for x,mu,sd,w in zip(v,model['mean'],model['std'],model['weights']))+model['bias']
        self.assertAlmostEqual(result['v5_score'],1/(1+math.exp(-max(-30,min(30,z)))) ,places=12)
    def test_hard_penalties_survive_zero_weights(self):
        model=copy.deepcopy(self.resources['model']);model['weights']=[0]*len(model['weights']);model['bias']=2
        results=[score_v5(model,self.candidate(d),self.context()) for d in (0.8,1.,2.)]
        self.assertGreater(results[0]['v5_score'],results[1]['v5_score']);self.assertGreater(results[1]['v5_score'],results[2]['v5_score'])
        self.assertLess(score_v5(model,self.candidate(-.01),self.context())['v5_score'],.5)
    def test_invalid_context_and_mirror(self):
        self.assertFalse(score_v5(self.resources['model'],self.candidate(),{**self.context(),'atr':0})['actionable'])
        c=self.candidate();long=score_v5(self.resources['model'],c,self.context());bc=self.context()
        mirror=dict(open=200-bc['open'],close=200-bc['close'],high=200-bc['low'],low=200-bc['high'],atr=1,consec_same_color_bars=1)
        short=score_v5(self.resources['model'],{**c,'direction':'short'},mirror)
        self.assertEqual(long,short)


class CausalTests(unittest.TestCase):
    def test_completed_htf_exact_boundary(self):
        state=lambda score:{1:dict(aligned=True,aesthetic_score=score,ready=True),-1:dict(aligned=False,aesthetic_score=0,ready=True)}
        h={'close_times':[100,200], 'highway':[state(.81),state(.99)], 'dataset':{'bars':[{'bar_close_method':'test'}]*2}}
        f={'close_times':[99,100,199,200], 'dataset':{'timeframe':'5m'}}
        self.assertFalse(mtf_context(f,h,0,1)['htf_aligned'])
        self.assertEqual(mtf_context(f,h,1,1)['htf_index'],0)
        self.assertEqual(mtf_context(f,h,2,1)['htf_aesthetic_score'],.81)
        self.assertEqual(mtf_context(f,h,3,1)['htf_index'],1)
        self.assertFalse(mtf_context(f,None,3,1)['htf_aligned'])
    def test_prefix_invariance_with_actual_source(self):
        r=load_resources();ds=load_dataset(ROOT,'KQ.i@DCE.p','5m')
        ds['bars']=ds['bars'][-400:]
        full=detect_frame(ds,r,True)
        short=detect_frame({**ds,'bars':ds['bars'][:300]},r,True)
        self.assertEqual({k:v for k,v in full['events'].items() if k[0]<300},short['events'])
        self.assertEqual(full['highway'][:300],short['highway'])
        damaged=copy.deepcopy(ds)
        for row in damaged['bars'][300:]:row['low']=row['high']+100
        changed=detect_frame(damaged,r,True)
        self.assertEqual({k:v for k,v in changed['events'].items() if k[0]<300},short['events'])
        self.assertEqual(changed['highway'][:300],short['highway'])
    def frame(self,rows):
        ds={'bars':rows,'timeframe':'5m','symbol':'TEST'}
        return {'dataset':ds,'prep':prepare_series(rows)}
    def bars(self,n=4):
        return [dict(time=i,open=100.,high=100.1,low=99.9,close=100.,is_complete=True,gap_before=False,
                     bar_open_time=i*300,bar_close_time=(i+1)*300) for i in range(n)]
    def test_late_clock_does_not_backfill_earlier_open(self):
        rows=self.bars();rows[0]['bar_close_time']=600
        sim=simulate(self.frame(rows),[dict(t=0,s=1)])
        self.assertEqual(sim['unresolved_positions'][0]['entry_bar'],2)
        self.assertEqual(sim['unresolved_positions'][0]['entry_time'],600)
    def test_no_terminal_close_fill(self):
        rows=self.bars(2)
        sim=simulate(self.frame(rows),[dict(t=1,s=1)])
        self.assertEqual(sim['trades'],[]);self.assertEqual(len(sim['pending_entries']),1)
    def test_stop_mirror_and_cost(self):
        rows=self.bars();rows[2]['low']=94
        long=simulate(self.frame(rows),[dict(t=0,s=1)])['trades']
        mirrored=[{**r,'open':200-r['open'],'high':200-r['low'],'low':200-r['high'],'close':200-r['close']} for r in rows]
        short=simulate(self.frame(mirrored),[dict(t=0,s=-1)])['trades']
        self.assertEqual(long[0]['return_pct'],short[0]['return_pct'])
        self.assertAlmostEqual(summarize(long,5)['avg_ret_pct'],long[0]['return_pct']-.0005)
        self.assertIsNone(summarize([])['profit_factor'])
    def test_gap_exposure_is_unresolved(self):
        rows=self.bars();rows[2]['gap_before']=True
        sim=simulate(self.frame(rows),[dict(t=0,s=1)])
        self.assertEqual(sim['trades'],[])
        self.assertEqual(sim['unresolved_positions'][0]['reason'],'unresolved_gap_or_invalid')
    def test_malformed_bar_resets_b_engine(self):
        rows=self.bars(200);rows[100]['low']=200
        ds=normalize_dataset({'bars':rows,'timeframe':'5m','status':'available'})
        p=prepare_series(ds['bars'])
        self.assertFalse(p['valid'][100]);self.assertEqual(p['contig_run'][100],0)
        self.assertEqual(p['contig_run'][101],1)
        self.assertIsNone(p['M'][60][159])
        self.assertIsNotNone(p['M'][60][160])
    def test_pending_entry_cannot_jump_gap_or_invalid(self):
        for invalid in (False,True):
            rows=self.bars(5);rows[0]['bar_close_time']=900
            if invalid:rows[1]['is_complete']=False
            else:rows[1]['gap_before']=True
            sim=simulate(self.frame(rows),[dict(t=0,s=1)])
            self.assertEqual(sim['trades'],[]);self.assertEqual(sim['unresolved_positions'],[])
            self.assertEqual(sim['cancelled_entries'][0]['reason'],'gap_or_invalid_before_fill')
    def test_next_open_profit_exit_time_and_stop_interval(self):
        rows=self.bars(4);rows[1].update(high=103,close=100.1)
        tr=simulate(self.frame(rows),[dict(t=0,s=1)])['trades'][0]
        self.assertEqual(tr['exit_reason'],'profit_retrace_50pct')
        self.assertEqual(tr['exit_time'],rows[2]['bar_open_time'])
        rows=self.bars(4);rows[2]['low']=94
        tr=simulate(self.frame(rows),[dict(t=0,s=1)])['trades'][0]
        self.assertIsNone(tr['exit_time']);self.assertEqual(tr['exit_time_kind'],'intrabar_stop_interval')


if __name__=='__main__':unittest.main()
