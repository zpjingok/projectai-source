import json,unittest
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from .common import OUT,EVENTS
from .events import classify,build_series,assign_waves,validate,TYPES
from .validation import fold_masks,wall_year,operation_scope
from .ablation import bank,assemble,CHANNELS,SparseGate,design
from .ledger import TrialLedger
from .protocol import PROTOCOL
from ..dataset import WINDOWS,mirror
class FoundationTests(unittest.TestCase):
    def path(self,n=1000):
        rng=np.random.default_rng(24);c=100+np.cumsum(rng.normal(0,.1,n));ts=np.arange(n)*3600+wall_year(2020)
        return pd.DataFrame(dict(open=c-.02,high=c+.3,low=c-.3,close=c,open_ts=ts,close_ts=ts+3600,symbol='TEST',timeframe='60m'))
    def flat(self,n=20):
        f=self.path(n);f[['open','close']]=100.;f.high=100.1;f.low=99.9;return f
    def test_all_six_outcomes(self):
        cases=[]
        f=self.flat();f.loc[2,'high']=102;cases.append((f,'quick_success'))
        f=self.flat();f.loc[6,'high']=102;cases.append((f,'delayed_success'))
        f=self.flat();f.loc[2,'low']=98;cases.append((f,'quick_failure'))
        f=self.flat();f.loc[1,'high']=100.7;f.loc[2,'low']=98;cases.append((f,'failure_after_progress'))
        cases.extend([(self.flat(),'unresolved'),(self.flat(4),'right_censored')])
        for f,expected in cases:self.assertEqual(classify(f,0,1,1)[0],expected)
    def test_same_bar_ambiguity_not_failure(self):
        f=self.flat();f.loc[1,['high','low']]=[102,98];kind,_,reason=classify(f,0,1,1);self.assertEqual(kind,'unresolved');self.assertIn('unknown',reason)
    def test_same_bar_progress_not_assumed_before_failure(self):
        f=self.flat();f.loc[1,['high','low']]=[100.7,98];self.assertEqual(classify(f,0,1,1)[0],'quick_failure')
    def test_outcome_mirror(self):
        f=self.flat();f.loc[2,'high']=102;self.assertEqual(classify(f,0,1,1)[0],classify(mirror(f),0,-1,1)[0])
    def test_trigger_future_invariance(self):
        f=self.path();a=build_series('x',f);g=f.copy();g.loc[700:,['open','high','low','close']]*=2;b=build_series('x',g)
        keys=('event_id','trigger_ts','decision_ts','available_at','side','active_ma_set')
        self.assertEqual([{k:r[k] for k in keys} for r in a if r['end']<700],[{k:r[k] for k in keys} for r in b if r['end']<700])
    def test_real_event_schema_and_pending_labels(self):
        e=pd.read_parquet(OUT/'event_library.parquet');validate(e);self.assertTrue(e.outcome_type.isin(TYPES).all());self.assertTrue(e.loc[e.outcome_type.isin(['unresolved','right_censored']),'resolved_label'].isna().all())
    def test_trigger_prefix(self):
        f=self.path();a=build_series('x',f);b=build_series('x',f.iloc[:700]);self.assertEqual([r['event_id'] for r in a if r['end']<700],[r['event_id'] for r in b])
    def test_outcome_support_wave_overlap_grouped(self):
        e=pd.DataFrame(dict(symbol=['x']*3,side=[1]*3,trigger_ts=[10,15,30],outcome_end_ts=[20,25,40],event_id=['a','b','c'],wave_id=['']*3));g=assign_waves(e);self.assertEqual(g.wave_id.iloc[0],g.wave_id.iloc[1]);self.assertNotEqual(g.wave_id.iloc[1],g.wave_id.iloc[2])
    def test_cross_fold_outcome_purge_and_wave(self):
        b=wall_year(2022);e=pd.DataFrame(dict(decision_ts=[b-10,b-20,b-30,b+10,b-50],outcome_end_ts=[b+1,b-1,b-2,b+20,np.nan],available_at=[b-10,b-20,b-30,b+10,b-50],resolved_label=[1,1,0,1,None],wave_id=['a','b','c','b','d']))
        train,test=fold_masks(e,2022);np.testing.assert_array_equal(train,[False,False,True,False,False]);np.testing.assert_array_equal(test,[False,False,False,True,False])
    def test_unresolved_not_fit_as_negative(self):
        b=wall_year(2022);e=pd.DataFrame(dict(decision_ts=[b-5],outcome_end_ts=[b-1],available_at=[b-5],resolved_label=[None],wave_id=['a']));self.assertFalse(fold_masks(e,2022)[0].any())
    def test_feature_available_guard(self):
        b=wall_year(2022);e=pd.DataFrame(dict(decision_ts=[b-5],outcome_end_ts=[b-1],available_at=[b+1],resolved_label=[1],wave_id=['a']));self.assertFalse(fold_masks(e,2022)[0].any())
    def test_fit_selection_scope(self):
        self.assertTrue(operation_scope([wall_year(2021)],wall_year(2022)))
        for operation in PROTOCOL['training_only_operations']:
            with self.subTest(operation=operation),self.assertRaises(ValueError):operation_scope([wall_year(2022)],wall_year(2022))
    def test_five_outer_fold_design(self):
        self.assertEqual([f['test_year'] for f in PROTOCOL['outer_folds']],list(range(2020,2025)))
        for f in PROTOCOL['outer_folds']:
            self.assertEqual(f['train_start'],2016);self.assertEqual(f['train_end'],f['test_year']-1);self.assertTrue(all(i['validate_year']<f['test_year'] for i in f['inner_folds']))
    def test_all_levels_shape_and_finite(self):
        b,m=bank(self.path());
        for level in CHANNELS:
            x,valid=assemble(b,m,level);self.assertEqual(x.shape[-1],design()['levels'][level]['cumulative_count']);self.assertEqual(x.shape,valid.shape);self.assertTrue(np.isfinite(x).all())
    def test_all_levels_future_perturbation(self):
        f=self.path();b,m=bank(f);g=f.copy();g.loc[800:,['open','high','low','close']]*=2;bb,mm=bank(g)
        for level in CHANNELS:np.testing.assert_allclose(b[level][:800],bb[level][:800],atol=1e-5);np.testing.assert_array_equal(m[level][:800],mm[level][:800])
    def test_all_levels_truncation(self):
        f=self.path();b,m=bank(f);bb,mm=bank(f.iloc[:800])
        for level in CHANNELS:np.testing.assert_allclose(b[level][:800],bb[level],atol=1e-5);np.testing.assert_array_equal(m[level][:800],mm[level])
    def test_all_levels_scale(self):
        f=self.path();b,m=bank(f);g=f.copy();g[['open','high','low','close']]*=3;bb,mm=bank(g)
        for level in CHANNELS:np.testing.assert_allclose(b[level],bb[level],atol=2e-5);np.testing.assert_array_equal(m[level],mm[level])
    def test_mirror_parity(self):
        f=self.path();b,m=bank(f);bb,mm=bank(mirror(f))
        # Mixed-parity contract must not be passed blindly to original33ch mirror map.
        np.testing.assert_allclose(b['M1'],-bb['M1'],atol=2e-5)
        for i in range(10):np.testing.assert_allclose(b['M2'][:,3*i:3*i+2],-bb['M2'][:,3*i:3*i+2],atol=2e-5);np.testing.assert_allclose(b['M2'][:,3*i+2],bb['M2'][:,3*i+2],atol=2e-5)
        for i in range(3):np.testing.assert_allclose(b['M3'][:,5*i:5*i+3],-bb['M3'][:,5*i:5*i+3],atol=2e-5);np.testing.assert_allclose(b['M3'][:,5*i+3:5*i+5],bb['M3'][:,5*i+3:5*i+5],atol=2e-5)
        np.testing.assert_allclose(b['M4'][:,:3],-bb['M4'][:,:3],atol=2e-5);np.testing.assert_allclose(b['M4'][:,3:],bb['M4'][:,3:],atol=2e-5)
    def test_six_windows_same_endpoint(self):
        b,m=bank(self.path());x,_=assemble(b,m,'M4');end=850
        for n in WINDOWS:np.testing.assert_array_equal(x[end-n+1:end+1][-1],x[end]);self.assertEqual(len(x[end-n+1:end+1]),n)
    def test_sparse_gate_missing_and_gradient(self):
        gate=SparseGate();x=torch.randn(2,12,11,3,requires_grad=True);valid=torch.ones_like(x,dtype=torch.bool);valid[:,0]=False;y,mask,w=gate(x,valid);self.assertTrue(torch.isfinite(y).all());self.assertFalse(mask[:,0].any());self.assertTrue(((w>0).sum(-1)<=2).all());y.square().sum().backward();self.assertTrue(torch.isfinite(gate.score.weight.grad).all())
    def test_ledger_alias_does_not_reset(self):
        p=OUT/'ledger_test_scratch.jsonl'
        if p.exists():raise RuntimeError('test scratch exists, refuse overwrite')
        try:
            l=TrialLedger(p)
            for revision in range(4):l.append(family='representation_increment',alias='rename'+str(revision),config={'hypothesis_revision':revision},status='FAIL')
            with self.assertRaises(ValueError):l.append(family='representation_increment',alias='another_name',config={'hypothesis_revision':4},status='FAIL')
            self.assertEqual(len(l.records()),5);self.assertEqual(l.records()[-1]['status'],'BLOCKED_REVISION_LIMIT')
        finally:
            if p.exists():p.unlink() # only this test's disposable scratch file
    def test_ledger_all_attempts_preserved(self):
        p=OUT/'ledger_alias_scratch.jsonl'
        if p.exists():raise RuntimeError('test scratch exists, refuse overwrite')
        try:
            l=TrialLedger(p);l.append(family='baseline_engineering',alias='first',config={'fixed':1},status='FAIL');row=l.append(family='baseline_engineering',alias='second',config={'fixed':1},status='PASS');self.assertEqual(row['revision'],0);self.assertEqual([r['status'] for r in l.records()],['FAIL','PASS'])
        finally:
            if p.exists():p.unlink()
    def test_unregistered_hypothesis_rename_rejected(self):
        with self.assertRaises(ValueError):TrialLedger(OUT/'never_written.jsonl').append(family='rename_to_bypass',alias='new',config={},status='PLANNED')
    def test_b0_wo04_cohort_and_reconciliation(self):
        b=json.loads((OUT/'B0.json').read_text());self.assertEqual(b['train'],1041);self.assertEqual(b['dropped'],3);self.assertEqual(b['metrics']['18D+84D']['2023']['n'],927)
        for arm in b['original_cohort_metrics']:
            for year in ('2022','2023'):self.assertEqual(b['original_cohort_metrics'][arm][year]['max_prediction_difference'],0.)
        self.assertEqual(round(b['original_cohort_metrics']['18D+84D']['2022']['auc'],4),.5079);self.assertEqual(round(b['original_cohort_metrics']['18D+84D']['2023']['auc'],4),.4996)
if __name__=='__main__':unittest.main()
