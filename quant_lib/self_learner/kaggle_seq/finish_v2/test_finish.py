import json,unittest
import numpy as np
import pandas as pd
from ..dataset import channels
from .masking import apply_mask,horizons
from .phase import aligned,adapter,rows_from_frame
from .baseline import choose_ends
from .common import OUT,CUTOFF,TRAIN_END
class CompletionTests(unittest.TestCase):
    def frame(self,n=1500):
        rng=np.random.default_rng(32); c=100+np.cumsum(rng.normal(0,.1,n));days=pd.bdate_range('2017-01-02',periods=n)
        return pd.DataFrame(dict(open=c-.02,high=c+.4,low=c-.4,close=c,open_ts=days.astype('int64')//10**9,close_ts=days.astype('int64')//10**9+86400,eval_mask=True))
    def test_hidden_price_nonidentifiability(self):
        f=self.frame();x,m=channels(f);hidden=np.zeros(len(f),bool);hidden[650:680]=True
        a,am,_=apply_mask(x,m,hidden)
        # Two distinct valid OHLC paths yield identical observable inputs, including mask.
        g=f.copy();g.loc[650:679,'close']+=.17;gx,gm=channels(g);b,bm,_=apply_mask(gx,gm,hidden)
        self.assertTrue(np.any(gx[650:680]!=x[650:680]));np.testing.assert_array_equal(am,bm);np.testing.assert_allclose(a,b,atol=1e-6)
    def test_all_ohlc_nonidentifiability(self):
        f=self.frame();x,m=channels(f);hidden=np.zeros(len(f),bool);hidden[620:630]=True
        g=f.copy();g.loc[620:629,['open','high','low','close']]+=.13;gx,gm=channels(g)
        a,am,_=apply_mask(x,m,hidden);b,bm,_=apply_mask(gx,gm,hidden)
        np.testing.assert_array_equal(am,bm);np.testing.assert_allclose(a,b,atol=1e-6)
    def test_dependency_horizon(self):
        x=np.ones((1500,33),'float32');m=np.ones_like(x,bool);h=np.zeros(1500,bool);h[650]=True
        _,v,_=apply_mask(x,m,h)
        for col,history in enumerate(horizons()):
            self.assertFalse(v[650:650+history,col].any());self.assertTrue(v[650+history,col])
    def test_masked_values_zero(self):
        x,m=channels(self.frame());h=np.zeros(len(x),bool);h[700]=True;a,v,_=apply_mask(x,m,h);self.assertTrue((a[~v]==0).all())
    def test_batch_matches_single(self):
        x,m=channels(self.frame());h=np.zeros(len(x),bool);h[700]=True
        a,v,t=apply_mask(x,m,h);b,bv,bt=apply_mask(x[None],m[None],h[None]);np.testing.assert_array_equal(a,b[0]);np.testing.assert_array_equal(v,bv[0]);np.testing.assert_array_equal(t,bt[0])
    def test_phase_reference(self):
        f=self.frame(200);ui=adapter();calendar=pd.to_datetime(f.open_ts,unit='s').dt.strftime('%Y-%m-%d').tolist()
        for n in (2,4):
            a=aligned(f,n,calendar,'2017-01-04');b=[r for r in ui._trading_day_group_rows(rows_from_frame(f),n,calendar,'2017-01-04') if r['is_complete']]
            self.assertEqual(a.member_days.tolist(),[r['member_days'] for r in b]);np.testing.assert_array_equal(a.high,[r['high'] for r in b])
    def test_phase_gap_and_tail(self):
        f=self.frame(201);calendar=pd.to_datetime(f.open_ts,unit='s').dt.strftime('%Y-%m-%d').tolist();f=f.drop(17);a=aligned(f,4,calendar,'2017-01-02');self.assertTrue(all(len(x)==4 for x in a.member_days));self.assertFalse(any(calendar[17] in x for x in a.member_days))
    def test_event_nonoverlap(self):
        ends=choose_ends([10,11,12,23,24,36,37]);self.assertTrue((np.diff(ends)>12).all())
    def test_actual_phase(self):
        r=json.loads((OUT/'phase.json').read_text());self.assertEqual(len(r['checks']),56);self.assertTrue(all(x['all_groups_equal'] and x['ohlc_equal'] for x in r['checks']))
    def test_actual_b0_purge(self):
        f=pd.read_parquet(OUT/'b0_events.parquet');self.assertTrue((f.outcome_end_ts>f.decision_ts).all());self.assertTrue((f.loc[f.split=='train','outcome_end_ts']<TRAIN_END).all())
        for year in ('2022','2023'):
            a=f[f.split==year];start=int(pd.Timestamp(year+'-01-01').timestamp());end=int(pd.Timestamp(str(int(year)+1)+'-01-01').timestamp());self.assertTrue((a.decision_ts>=start).all());self.assertTrue((a.outcome_end_ts<end).all())
            for _,g in a.groupby('file'):self.assertTrue((g.decision_ts.sort_values().to_numpy()[1:]>g.sort_values('decision_ts').outcome_end_ts.to_numpy()[:-1]).all())
    def test_candidate_schema(self):
        m=json.loads((OUT/'upload_candidate/manifest.json').read_text());self.assertTrue(m['files']);local=json.loads((OUT/'tensor_local_mapping.json').read_text());self.assertTrue(all(x['symbol'] not in json.dumps(m) for x in local.values()))
        for item in m['files']:
            d=np.load(OUT/'upload_candidate'/item['file'],allow_pickle=False);self.assertEqual(set(d.files),{'features','valid_bits','feature_count','window_ends'});self.assertEqual(d['features'].dtype,np.float16);self.assertTrue(np.isfinite(d['features']).all())
    def test_candidate_loader(self):
        from .candidate_dataset import training_view
        m=json.loads((OUT/'upload_candidate/manifest.json').read_text())
        item=next(x for x in m['files'] if x['valid_windows_by_length']['384']>0)
        path=OUT/'upload_candidate'/item['file']
        with np.load(path) as data: end=int(next(x for x in data['window_ends'] if x>=383))
        view=training_view(path,end,384,np.random.default_rng(4));self.assertEqual(view['input'].shape,(384,33));self.assertTrue((view['input'][~view['visible']]==0).all())
    def test_local_candidate_boundary(self):
        m=json.loads((OUT/'tensor_local_mapping.json').read_text());self.assertTrue(all(x['last_close_ts']<TRAIN_END for x in m.values()))
if __name__=='__main__':unittest.main()
