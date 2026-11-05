"""Tests new orchestration and independent AND simulation, not production edits."""
from __future__ import annotations
import sys
sys.dont_write_bytecode=True
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import unittest
from unittest import mock
from finalize import quality_placeholders
from engine_adapter import select,legacy_run,causal_simulate,legacy_simulate,metrics,scope
from e08_backtest.engine import prepare_series


class UniverseTests(unittest.TestCase):
    def frame(self):
        rows=[dict(time=1_700_000_000+i*3600,source_time=f'test-{i}',bar_open_time=1_699_971_200+i*3600,
                   bar_close_time=1_699_971_200+(i+1)*3600,open=100.,high=100.1,low=99.9,close=100.,
                   is_complete=True,gap_before=False) for i in range(80)]
        rows[30]['low']=94.
        events={}
        for t,b in ((10,False),(20,True)):
            events[(t,1)]={'t':t,'s':1,'direction':'long','a_action':True,'b_action':b,'a_score':.9,'raw_score':.9,
                          'engine_source':'double_resonance' if b else 'aesthetic_sweet','veto_reasons':[],
                          'aesthetic_metrics':{'s_period':5,'s_pullback_len':2},'candidate':{},'e08_metrics':{'S_t':2} if b else {}}
        return {'dataset':{'bars':rows,'symbol':'TEST','timeframe':'60m'},'prep':prepare_series(rows),
                'events':events,'close_times':[r['bar_close_time'] for r in rows],'highway':[]}
    def test_and_is_independently_simulated_not_union_subset(self):
        f=self.frame();item={'symbol':'TEST','name':'synthetic test only','id':'tianqin:TEST','contract_id':'tianqin:TEST'}
        ss,double,audit=select(f,None,item,'60m')
        union=causal_simulate(f,ss['Union_A_or_B'])['trades']
        both=causal_simulate(f,ss['AND_only_A_and_B'])['trades']
        self.assertEqual(len(double),1)
        self.assertEqual(union[0]['entry_bar'],11);self.assertEqual(both[0]['entry_bar'],21)
        self.assertEqual(sum(t['engine_source']=='double_resonance' for t in union),0)
        self.assertEqual(len(both),1)
        self.assertEqual(ss['V2_entry_causal_e08_exit'],ss['Union_A_or_B'])
    def test_original_engine_is_called_unchanged(self):
        f=self.frame();signals=[{'t':20,'s':1,'engine_source':'double_resonance','mtf_context':{},'tag':'x'}]
        direct=legacy_simulate(f['prep'],signals,[],exit_mode='default_plus_ma3x5')
        adapted=legacy_run(f,signals)
        self.assertEqual(adapted['legacy_original_summary'],{k:v for k,v in direct.items() if k!='trades'})
        for a,b in zip(adapted['trades'],direct['trades']):
            self.assertEqual(a['return_pct'],b['return_pct']);self.assertEqual(a['exit_reason'],b['exit_reason'])
    def test_terminal_mark_is_explicitly_separate(self):
        f=self.frame();signals=[{'t':70,'s':1,'engine_source':'aesthetic_sweet','mtf_context':{},'tag':'x'}]
        original=legacy_run(f,signals);causal=causal_simulate(f,signals)
        self.assertEqual(original['terminal_marks'],1);self.assertEqual(len(original['trades']),1)
        self.assertEqual(causal['trades'],[]);self.assertEqual(len(causal['unresolved_positions']),1)
    def test_cost_and_production_scope(self):
        self.assertEqual(scope('10m'),'hypothetical_10m_with_60m_htf')
        self.assertEqual(scope('1m'),'hypothetical_noise_tf_no_htf_mapping')
        self.assertEqual(scope('1w'),'hypothetical_large_tf_no_htf_mapping')
        self.assertEqual(scope('5m'),'production_6tf')
        m=metrics([{'s':1,'return_pct':.002}],10)
        self.assertAlmostEqual(m['avg_ret_pct'],.001);self.assertIsNone(m['profit_factor'])
    def test_non_quality_errors_cannot_be_waived(self):
        with self.assertRaisesRegex(RuntimeError,'Non-quality error'):
            quality_placeholders(Path('unused'),[],[{'error':'KeyError: unexpected implementation bug'}])
    def test_quality_rejection_requires_current_source_confirmation(self):
        item={'symbol':'TEST','id':'tianqin:TEST'}
        err={'symbol':'TEST','timeframe':'1d','error':'RuntimeError(source not admitted: old record)'}
        with mock.patch('finalize.load_dataset',return_value={'research_admission':{'allowed':True}}):
            with self.assertRaisesRegex(RuntimeError,'no longer confirms'):
                quality_placeholders(Path('unused'),[item],[err])


if __name__=='__main__':unittest.main()
