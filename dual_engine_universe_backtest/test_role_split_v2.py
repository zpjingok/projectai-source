"""Synthetic integration boundaries; never mixed into historical outputs."""
from __future__ import annotations
import sys
sys.dont_write_bytecode=True
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import copy
import unittest
from engine_adapter_v2 import selections,policy
from run_v2 import table


class RoleIntegrationTests(unittest.TestCase):
    def fixture(self):
        base={'t':10,'a_score':.9,'raw_score':.9,'aesthetic_metrics':{'s_period':5},'e08_metrics':{},'veto_reasons':[]}
        ev={(10,1):{**base,'s':1,'direction':'long','a_action':False,'b_action':True,'engine_source':'e08_adaptive'},
            (10,-1):{**base,'s':-1,'direction':'short','a_action':True,'b_action':False,'engine_source':'aesthetic_sweet'}}
        f={'dataset':{'timeframe':'5m','research_admission':{'allowed':True},'bars':[{'bar_close_time':200,'source_time':'synthetic'}]*11},
           'events':ev,'close_times':[200]*11}
        state={1:{'aligned':True,'aesthetic_score':.9,'ready':True},-1:{'aligned':False,'aesthetic_score':0.,'ready':True}}
        h={'dataset':{'timeframe':'60m','research_admission':{'allowed':True},'bars':[{'bar_close_method':'synthetic'} for _ in range(64)]},
           'close_times':list(range(64)),'highway':[copy.deepcopy(state) for _ in range(64)],
           'prep':{'valid':[True]*64,'contig_run':list(range(1,65)),
                   'M':{20:[20+i*.1 for i in range(64)],35:[10+i*.1 for i in range(64)],60:[5+i*.1 for i in range(64)]}}}
        return f,h
    def test_non_primary_opposite_does_not_veto_b_action(self):
        f,h=self.fixture();selected,flow,_,_=selections(f,h,'5m')
        self.assertEqual([x['s'] for x in selected['role_ma_order']],[1])
        self.assertEqual(flow['role_ma_order']['conflict_downgrades'],0)
    def test_primary_role_split_and_noise_exclusion(self):
        f,h=self.fixture();f['dataset']['timeframe']='60m'
        selected,_,_,_=selections(f,None,'60m')
        self.assertEqual([x['s'] for x in selected['role_no_htf']],[-1])
        f['dataset']['timeframe']='1m';selected,_,_,_=selections(f,None,'1m')
        self.assertEqual(selected['role_ma_order'],[])
        self.assertEqual(len(selected['B_base']),1)
    def test_no_score_or_close_side_gate_and_strict_flat_veto(self):
        f,h=self.fixture();h['highway']=[{1:{'aligned':False,'aesthetic_score':0.,'ready':True},-1:{'aligned':False,'aesthetic_score':0.,'ready':True}} for _ in range(64)]
        c=policy.mtf_context(f,h,10,1);self.assertTrue(c['htf_aligned'])
        self.assertFalse(c['requires_recent_aesthetic_signal']);self.assertFalse(c['requires_close_side'])
        h['prep']['M'][20][-1]=h['prep']['M'][20][-4]
        self.assertFalse(policy.mtf_context(f,h,10,1)['htf_aligned'])
    def test_aggregate_not_applicable_is_not_a_zero_trade_row(self):
        text=table({'role_ma_order__causal':{'gross':None}},['role_ma_order__causal'])
        self.assertIn('不适用',text);self.assertNotIn('| 0 |',text)


if __name__=='__main__':unittest.main()
