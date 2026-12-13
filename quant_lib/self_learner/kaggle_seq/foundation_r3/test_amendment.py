import json,unittest
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score
from .common import ROOT,OUT,V2,sha,snapshot
from .references import load_reference,assert_primary_reference
from .statistics import paired_delta_auc,validate_pair,aggregate_seeds,resampling_matrix,bootstrap_auc_matrix,run_shared,summarize,romano_wolf,holm
from .adapter import numerical_domain,features89
class AmendmentTests(unittest.TestCase):
    def pair(self,n=20):
        f=pd.DataFrame({'event_id':[f'e{i}' for i in range(n)],'fold':[2022]*n,'label':np.tile([0,1],n//2),'probability':np.linspace(.1,.9,n),'wave_id':np.arange(n)//4});return f
    def test_all_saved_oof_hashes_and_values(self):
        protocol=json.loads((OUT/'PROTOCOL.json').read_text());source=pd.read_parquet(V2/'B0_OOF.parquet');self.assertEqual(sha(V2/'B0_OOF.parquet'),protocol['b0_reference']['source_sha256'])
        for model,files in protocol['b0_reference']['files'].items():
            for fold,item in files.items():
                path=OUT/item['file'];self.assertEqual(sha(path),item['sha256']);new=pd.read_parquet(path);old=source[source.model==model].drop(columns='model').sort_values(['fold','event_index'],kind='stable').reset_index(drop=True)
                if fold!='pooled':old=old[old.fold==int(fold)].reset_index(drop=True)
                pd.testing.assert_frame_equal(new,old)
    def test_reference_cannot_be_replaced(self):
        f=load_reference();self.assertTrue(assert_primary_reference(f));f.loc[0,'probability']+=1e-12
        with self.assertRaises(ValueError):assert_primary_reference(f)
    def test_paired_length_order_label_event_fold_reject(self):
        a=self.pair();self.assertEqual(paired_delta_auc(a,a),0)
        invalid=[a.iloc[:-1],a.iloc[::-1].reset_index(drop=True)]
        for key in ('event_id','fold','label'):
            b=a.copy();b.loc[0,key]='wrong' if key=='event_id' else (2023 if key=='fold' else 1);invalid.append(b)
        for b in invalid:
            with self.assertRaises(ValueError):paired_delta_auc(b,a)
    def test_paired_one_class_not_nan(self):
        a=self.pair();a.label=0
        with self.assertRaises(ValueError):paired_delta_auc(a,a)
    def test_paired_known_delta(self):
        a=self.pair(4);a.label=[0,0,1,1];a.probability=[.1,.2,.3,.4];b=a.copy();b.probability=[.1,.3,.2,.4];self.assertAlmostEqual(paired_delta_auc(a,b),.25)
    def test_same_event_cross_fold_seed_reject(self):
        p=pd.DataFrame([{'event_id':'e','fold':fold,'seed':seed,'probability':.5} for fold in (2022,2023) for seed in (17,43,89)])
        with self.assertRaises(ValueError):aggregate_seeds(p)
    def test_matrix_count_and_reproducibility(self):
        wave=np.arange(40)//4;fold=np.repeat([2022,2023],20);a,g=resampling_matrix(wave,fold);b,h=resampling_matrix(wave,fold);self.assertEqual(a.shape[0],20000);np.testing.assert_array_equal(a,b);np.testing.assert_array_equal(g,h)
        with self.assertRaises(ValueError):resampling_matrix(wave,fold,draws=2000)
    def test_optimized_weighted_auc_matches_old_and_sklearn(self):
        from ..foundation_v2.statistics import weighted_auc
        rng=np.random.default_rng(2);n=40;y=np.tile([0,1],20);scores=np.round(rng.random((n,3)),1);wave=np.arange(n)//4;fold=np.repeat([2022,2023],20);counts,g=resampling_matrix(wave,fold);obs,boot,valid=bootstrap_auc_matrix(y,scores,counts,g)
        for draw in (0,1,19,17000):
            w=counts[draw,g]
            for model in range(3):
                self.assertAlmostEqual(boot[draw,model],weighted_auc(y,scores[:,model],w),places=15);self.assertAlmostEqual(boot[draw,model],roc_auc_score(y,scores[:,model],sample_weight=w),places=15)
    def test_20000_p_floor_and_strong_rw(self):
        y=np.tile([0,1],20);scores=np.c_[np.full(40,.5),y*.8+.1];pairs=[(1,0)]*90;counts,g=resampling_matrix(np.arange(40)//4,np.repeat([2022,2023],20));result,rep=run_shared(y,scores,pairs,np.arange(40)//4,np.repeat([2022,2023],20),counts,g)
        self.assertEqual(result['p_raw'][0],1/20001);self.assertAlmostEqual(result['p_holm'][0],90/20001);self.assertTrue(np.all(result['p_maxT_diagnostic']<=result['p_holm']));np.testing.assert_array_equal(result['p_maxT_diagnostic'],romano_wolf(result['observed'],rep))
    def test_holm_only_even_if_rw_passes(self):
        observed=np.ones(90)*.03;reps=np.ones((20000,90))*.03;reps[:20]=.1;r=summarize(observed,reps);self.assertTrue((r['p_maxT_diagnostic']<.05).all());self.assertTrue((r['p_holm']>.05).all());self.assertFalse(r['promotable_holm_only'].any())
    def test_rw_matches_independent_stepdown_loop(self):
        rng=np.random.default_rng(11);observed=np.array([.04,.01,0]);rep=rng.normal(0,.03,(20000,3))+observed;sd=rep.std(0,ddof=1);order=np.argsort(-observed/sd);center=(rep-observed)/sd;expected=np.zeros(3);previous=0
        for k,i in enumerate(order):
            raw=(1+np.sum(np.max(center[:,order[k:]],axis=1)>=observed[i]/sd[i]))/20001;previous=max(previous,raw);expected[i]=previous
        np.testing.assert_array_equal(romano_wolf(observed,rep),expected)
    def test_numeric_domain_explicit_reject(self):
        n=700;c=np.ones(n)*2e9;f=pd.DataFrame(dict(open=c,high=c+.5,low=c-.5,close=c))
        with self.assertRaises(ValueError):features89(f)
        c=np.ones(n)*100;f=pd.DataFrame(dict(open=c,high=c,low=c,close=c))
        with self.assertRaises(ValueError):numerical_domain(f)
    def test_real_domain_not_affected(self):
        r=json.loads((OUT/'P4_AUDIT.json').read_text());self.assertEqual(len(r['real_source_domain']),6);self.assertTrue(all(x['max_price_atr']<=1e5 for x in r['real_source_domain']))
    def test_264_history_gap_counterexample(self):
        from quant_lib.self_learner.phase3_atlas.wide_context_features import SeriesFeatureCache,compute_wide_context_18d
        n=501;c=np.ones(n)*100;c[237]=50;h=c+.5;l=c-.5;h[-1]=100.55;l[-1]=99.45;ts=np.arange(n)
        def feature(keep):
            start=n-keep;cache=SeriesFeatureCache.from_arrays(open_ts=ts[start:],close_ts=ts[start:]+1,open_p=c[start:],high_p=h[start:],low_p=l[start:],close_p=c[start:]);return compute_wide_context_18d(cache,keep-1,1)[17]
        full=feature(n);self.assertGreater(abs(feature(263)-full),.003);self.assertAlmostEqual(feature(264),full,places=12)
    def test_history_cohort_unchanged(self):
        e=pd.read_parquet(V2/'event_library_features.parquet');self.assertEqual(int((e.end==262).sum()),0);new=json.loads((OUT/'COVERAGE_WARMUP_AUDIT.json').read_text());old=json.loads((V2/'COVERAGE_WARMUP_AUDIT.json').read_text())
        for a,b in zip(new['warmup'],old['warmup']):
            if a['model']!='84D':self.assertEqual(a['full_history_bound_bars'],264)
            self.assertEqual(a['partial_history_rows'],b['partial_history_rows'])
    def test_atr_schema_distinguishes_firstbar(self):
        s=json.loads((OUT/'EVENT_SCHEMA.json').read_text());self.assertIn('prevC0=C0',s['ATR_event']);self.assertIn('TR0=max(0,H0-L0)',s['TR_frozen_feature_library'])
    def test_protocol_only_allowed_diff(self):
        diff=json.loads((OUT/'PROTOCOL_DIFF.json').read_text());allowed=('version','revision_from_v1','amendment','bootstrap.draws','b0_reference','b0_refit_audit_only','diagnostic_maxT','P4_contract')
        self.assertTrue(all(any(k==a or k.startswith(a+'.') for a in allowed) for k in diff));p=json.loads((OUT/'PROTOCOL.json').read_text());self.assertEqual(p['bootstrap']['draws'],20000);self.assertEqual(p['family_size'],90)
    def test_frozen_hashes(self):
        f=json.loads((OUT/'FREEZE.json').read_text());self.assertEqual(sha(OUT/'PROTOCOL.json'),f['sha256_json']);self.assertEqual(sha(OUT/'PROTOCOL.md'),f['sha256_md'])
    def test_protected_prior_artifacts(self):self.assertEqual(snapshot(),json.loads((OUT/'PROTECTED_BEFORE.json').read_text()))
    def test_benchmark_full90x20000(self):
        b=json.loads((OUT/'BENCHMARK.json').read_text());self.assertEqual(b['comparisons'],90);self.assertEqual(b['draws'],20000);self.assertTrue(b['synthetic_only']);self.assertGreater(b['shared_engine_ci_p_holm_rw_seconds'],0)
if __name__=='__main__':unittest.main()
