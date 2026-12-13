import json,tempfile,unittest
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from sklearn.metrics import roc_auc_score
from .common import ROOT,OUT,V1,sha,protected_snapshot
from .statistics import weighted_auc,paired_delta_auc,paired_wave_bootstrap,holm,sample_gate,evaluate_family,aggregate_seeds
from .adapter import contract,Encoder89,mirror89,features89,masked_view
from .freeze import COMPARISONS
from .inner import assert_scope,inner_folds
from ..foundation_v1.validation import wall_year
from ..dataset import mirror
class RepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):torch.set_num_threads(2);torch.manual_seed(7)
    def frame(self,n=1500):
        rng=np.random.default_rng(38);c=100+np.cumsum(rng.normal(0,.2,n));t=np.arange(n)*900+wall_year(2016)
        return pd.DataFrame(dict(open=c-.05,high=c+.4,low=c-.4,close=c,open_ts=t,close_ts=t+900))
    def test_known_delta_auc(self):self.assertAlmostEqual(paired_delta_auc([0,0,1,1],[0,1,2,3],[0,2,1,3]),.25)
    def test_weighted_auc_ties(self):
        y=np.array([0,1,0,1,1]);p=np.array([.1,.5,.5,.8,.8]);w=np.array([2,1,3,2,1]);self.assertAlmostEqual(weighted_auc(y,p,w),roc_auc_score(y,p,sample_weight=w))
    def test_bootstrap_reproducible(self):
        y=np.tile([0,1],100);a=np.tile([.1,.9],100);b=np.linspace(0,1,200);waves=np.repeat(np.arange(40),5);fold=np.repeat([2022,2023],100)
        x=paired_wave_bootstrap(y,a,b,waves,fold);z=paired_wave_bootstrap(y,a,b,waves,fold);self.assertEqual(x,z);self.assertEqual(x['valid_draws'],2000);self.assertGreater(x['ci_low'],0)
    def test_bootstrap_zero_increment(self):
        y=np.tile([0,1],40);p=np.arange(80)/80;v=paired_wave_bootstrap(y,p,p,np.repeat(np.arange(20),4),np.ones(80,int)*2022);self.assertEqual(v['delta_auc'],0);self.assertEqual(v['ci_low'],0);self.assertEqual(v['p_one_sided'],1)
    def test_holm_known_example(self):np.testing.assert_allclose(holm([.01,.04,.03]),[.03,.06,.06])
    def test_holm_preserves90_missing_hypotheses(self):
        p=[.0001]+[1.]*89;self.assertAlmostEqual(holm(p)[0],.009)
    def test_sample_minimum_rejection(self):
        x=evaluate_family([0,1],['a','b'],[2022,2022],{},{});self.assertEqual(x['status'],'INSUFFICIENT_EVIDENCE');self.assertEqual(x['family_size'],90)
    def test_unregistered_comparison_rejected(self):
        with self.assertRaises(ValueError):evaluate_family([0,1],['a','b'],[2022]*2,{}, {'renamed_to_bypass':([.1,.9],[.1,.9])})
    def test_fixed_family_dimensions(self):self.assertEqual(len(COMPARISONS),90);self.assertEqual(len(set(COMPARISONS)),90)
    def test_seed_aggregation_and_cohort(self):
        f=pd.DataFrame([dict(event_id='a',fold=2022,seed=s,probability=p) for s,p in [(17,.1),(43,.4),(89,.7)]]);self.assertAlmostEqual(aggregate_seeds(f).probability.iloc[0],.4)
        with self.assertRaises(ValueError):aggregate_seeds(f.iloc[:2])
    def test_full90_family_positive_and_null_controls(self):
        fold=np.repeat(np.arange(2020,2025),500);y=np.tile([0,1],1250);waves=np.arange(2500)//5
        training={str(year):{'n':1000,'class_counts':[500,500],'wave_groups':200} for year in range(2020,2025)}
        perfect=y*.8+.1;reference=np.ones(2500)*.5
        result=evaluate_family(y,waves,fold,training,{COMPARISONS[0]:(perfect,reference)})
        self.assertEqual(len(result['results']),90);self.assertTrue(result['results'][COMPARISONS[0]]['promotable'])
        result=evaluate_family(y,waves,fold,training,{COMPARISONS[0]:(reference,reference)})
        self.assertFalse(result['results'][COMPARISONS[0]]['promotable'])
    def test_train_only_preprocessing_saved_parameters(self):
        from ..foundation_v1.validation import fold_masks
        e=pd.read_parquet(OUT/'event_library_features.parquet');train,_=fold_masks(e,2020);x=e.loc[train,[f'x{i}' for i in range(18)]].to_numpy()
        with np.load(OUT/'B0_2020_18D.npz') as model:np.testing.assert_allclose(model['mean'],x.mean(0),atol=1e-12)
    def test_feature_prefix_causality_at_real_event(self):
        from quant_lib.self_learner.phase3_atlas.wide_context_features import SeriesFeatureCache,compute_wide_context_18d,compute_process_trajectory_84d
        from .common import PACKAGE
        e=pd.read_parquet(OUT/'event_library_features.parquet');row=e.iloc[10];f=pd.read_parquet(PACKAGE/row.file).iloc[:int(row.end)+1]
        cache=SeriesFeatureCache.from_arrays(open_ts=f.open_ts.to_numpy(),close_ts=f.close_ts.to_numpy(),open_p=f.open.to_numpy(),high_p=f.high.to_numpy(),low_p=f.low.to_numpy(),close_p=f.close.to_numpy(),extra_periods=(250,))
        actual=np.r_[compute_wide_context_18d(cache,int(row.end),int(row.side)),compute_process_trajectory_84d(cache,int(row.end),int(row.side))];expected=row[[f'x{i}' for i in range(102)]].to_numpy(float);np.testing.assert_allclose(actual,expected,atol=1e-12)
    def test_contract_involution(self):
        c=contract();self.assertEqual(len(c['channels']),89);self.assertEqual(max(c['dependency_horizons']),603);x=torch.randn(2,64,89);m=torch.ones_like(x,dtype=torch.bool);a,b=mirror89(x,m);xx,mm=mirror89(a,b);torch.testing.assert_close(x,xx,rtol=0,atol=0);self.assertTrue(torch.equal(m,mm))
    def test_mask_horizon_boundaries(self):
        x=np.ones((1000,89),'float32');m=np.ones_like(x,bool);h=np.zeros(1000,bool);h[100]=True;_,v,_=masked_view(x,m,h)
        for col,d in enumerate(contract()['dependency_horizons']):self.assertFalse(v[100:100+d,col].any());self.assertTrue(v[100+d,col])
    def test_hidden_ohlc_changes_cannot_leak(self):
        f=self.frame();g=f.copy();g.loc[650:659,['open','high','low','close']]+=.17;x,m=features89(f);y,n=features89(g);h=np.zeros(len(f),bool);h[650:660]=True;a,am,_=masked_view(x,m,h);b,bm,_=masked_view(y,n,h);np.testing.assert_array_equal(am,bm);np.testing.assert_allclose(a,b,atol=2e-5)
    def test_feature_mirror_and_scale(self):
        f=self.frame();x,m=features89(f);y,n=features89(mirror(f));z=f.copy();z[['open','high','low','close']]*=3;s,sm=features89(z);np.testing.assert_allclose(x,s,atol=2e-5);np.testing.assert_array_equal(m,sm);xx,mm=mirror89(torch.tensor(x),torch.tensor(m));np.testing.assert_allclose(xx.numpy(),y,atol=2e-5);np.testing.assert_array_equal(mm.numpy(),n)
    def test_encoder_even_odd_and_gradient(self):
        f=self.frame(400);x,m=features89(f);h=np.zeros(384,bool);h[150:165]=True;x,m,_=masked_view(x[:384],m[:384],h);model=Encoder89();tx=torch.tensor(x[None]);tm=torch.tensor(m[None]);z,_,r=model(tx,tm);xm,mm=mirror89(tx,tm);zm,_,_=model(xm,mm);torch.testing.assert_close(z[:,:112],zm[:,:112],atol=0,rtol=0);torch.testing.assert_close(z[:,112:],-zm[:,112:],atol=0,rtol=0);(z.square().mean()+r.square().mean()).backward();self.assertTrue(all(p.grad is None or torch.isfinite(p.grad).all() for p in model.parameters()))
    def test_future_perturbation_after_mask_zero(self):
        f=self.frame(1000);g=f.copy();g.loc[800:,['open','high','low','close']]*=2;x,m=features89(f);y,n=features89(g);h=np.zeros(384,bool);h[100:140]=True;a,am,_=masked_view(x[416:800],m[416:800],h);b,bm,_=masked_view(y[416:800],n[416:800],h);np.testing.assert_array_equal(a,b);model=Encoder89().eval()
        with torch.no_grad():za=model(torch.tensor(a[None]),torch.tensor(am[None]))[0];zb=model(torch.tensor(b[None]),torch.tensor(bm[None]))[0]
        torch.testing.assert_close(za,zb,atol=0,rtol=0)
    def test_real_warmup_smoke(self):
        r=json.loads((OUT/'ADAPTER_SMOKE.json').read_text());self.assertEqual(r['case_count'],36);self.assertTrue(all(0<c['valid_fraction']<1 for c in r['cases']));self.assertEqual(r['optimizer_steps'],0)
    def test_inner_scope_rejects_future(self):
        b=wall_year(2023);bad=pd.DataFrame(dict(decision_ts=[b-1],outcome_end_ts=[b+1],available_at=[b-1]));
        with self.assertRaises(ValueError):assert_scope(bad,b,wall_year(2024))
    def test_actual_inner_ranges(self):
        e=pd.read_parquet(OUT/'event_library_features.parquet');r=json.loads((OUT/'INNER_SPLITS_AUDIT.json').read_text());self.assertEqual(len(r['folds']),20)
        for f in r['folds']:
            a=e.loc[f['train_indices']];b=e.loc[f['selection_indices']];self.assertTrue((a.outcome_end_ts<f['train_end_exclusive']).all());self.assertTrue((b.outcome_end_ts<f['selection_end_exclusive']).all());self.assertLessEqual(f['selection_end_exclusive'],wall_year(f['outer_test_year']));self.assertFalse(set(a.wave_id)&set(b.wave_id))
    def test_freeze_hash_and_fit_time(self):
        b=json.loads((OUT/'EVENT_B0.json').read_text());r1=json.loads((OUT/'FREEZE.json').read_text());r2=json.loads((OUT/'protocol_r2/FREEZE.json').read_text());self.assertEqual(sha(OUT/'PROTOCOL.json'),r1['sha256_json']);self.assertEqual(sha(OUT/'protocol_r2/PROTOCOL.json'),r2['sha256_json'])
        for f in b['folds']:
            for model in f['models'].values():self.assertGreater(model['fit_started'],r1['frozen_at_utc'])
    def test_protocol_amendment_only_numerical(self):
        a=json.loads((OUT/'PROTOCOL.json').read_text());b=json.loads((OUT/'protocol_r2/PROTOCOL.json').read_text())
        for k in a:
            if k not in ('version','revision_from_v1'):self.assertEqual(a[k],b[k])
    def test_event_cohort_identity_and_ma35_removal(self):
        a=pd.read_parquet(V1/'event_library.parquet');b=pd.read_parquet(OUT/'event_library_features.parquet');pd.testing.assert_frame_equal(a.drop(columns='active_ma_set'),b[a.columns].drop(columns='active_ma_set'));self.assertTrue(all(list(s)==[10,20] for s in b.active_ma_set));schema=json.loads((OUT/'EVENT_SCHEMA.json').read_text());self.assertNotIn('fixed MA35 context',schema['trigger']);self.assertIn('ATR14',schema['ATR'])
    def test_b0_oof_counts_coverage(self):
        e=pd.read_parquet(OUT/'event_library_features.parquet');p=pd.read_parquet(OUT/'B0_OOF.parquet');b=json.loads((OUT/'EVENT_B0.json').read_text());self.assertEqual(len(e),10969)
        for f in b['folds']:
            n=f['test']['resolved'];self.assertLessEqual(n,f['test']['all_events'])
            for name in ('18D','84D','18D+84D'):self.assertEqual(len(p[(p.fold==f['year'])&(p.model==name)]),n)
        self.assertFalse(e.loc[e.resolved_label.isna()].event_id.isin(p.event_id).any())
    def test_b0_metrics_reproduce_from_oof(self):
        p=pd.read_parquet(OUT/'B0_OOF.parquet');b=json.loads((OUT/'EVENT_B0.json').read_text())
        for name,g in p.groupby('model'):self.assertEqual(roc_auc_score(g.label,g.probability),b['pooled'][name]['auc'])
    def test_old_files_unchanged(self):self.assertEqual(protected_snapshot(),json.loads((OUT/'PROTECTED_BEFORE.json').read_text()))
    def test_new_ledger_ids_contiguous_unique(self):
        rows=[json.loads(s) for s in (OUT/'ATTEMPT_LEDGER.jsonl').read_text().splitlines()];ids=[r['trial_id'] for r in rows];self.assertEqual(ids,list(range(ids[0],ids[0]+len(ids))));self.assertEqual(len(set(ids)),len(ids))
if __name__=='__main__':unittest.main()
