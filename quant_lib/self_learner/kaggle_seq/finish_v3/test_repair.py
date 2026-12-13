import collections,json,unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from .common import V2,OUT,OLD,snapshot,sha
from .phase import conservative_available_at,bucket_audit
from .build import canonical_content_hash
from .candidate_dataset import training_view
from ..finish_v2.phase import aligned
class RepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.phase=json.loads((OUT/'phase_reconciliation.json').read_text());cls.result=json.loads((OUT/'candidate_reconciliation.json').read_text());cls.manifest=json.loads((OUT/'upload_candidate/manifest.json').read_text());cls.local=json.loads((OUT/'private_local/sensitive_mapping.json').read_text())['entries']
    def test_all_availability_bounds(self):
        for path in (OUT/'aligned').glob('*.parquet'):
            f=pd.read_parquet(path);bound=conservative_available_at(f.member_days);np.testing.assert_array_equal(f.available_at,bound);self.assertTrue((f.available_at>bound-9*3600).all());self.assertTrue((f.available_at>=f.close_ts).all())
    def test_all_original_night_symbols(self):
        expected={'INE.sc','SHFE.ag','SHFE.al','SHFE.au','SHFE.cu','SHFE.ni','SHFE.sn'};self.assertEqual(set(self.phase['affected_symbols']),expected)
        for code in expected:
            for tf in ('2d','4d'):
                f=pd.read_parquet(OUT/'aligned'/(code.replace('.','_')+'_'+tf+'.parquet'));self.assertTrue((f.available_at>=conservative_available_at(f.member_days)).all())
    def test_all_fields_except_available(self):
        for path in (OUT/'aligned').glob('*.parquet'):
            a=pd.read_parquet(path);b=pd.read_parquet(V2/'aligned'/path.name);pd.testing.assert_frame_equal(a.drop(columns='available_at'),b.drop(columns='available_at'))
    def test_jm_oi_members_ohlc(self):
        for code in ('DCE_jm','CZCE_OI'):
            for tf in ('2d','4d'):
                a=pd.read_parquet(OUT/'aligned'/(code+'_'+tf+'.parquet'));b=pd.read_parquet(V2/'aligned'/(code+'_'+tf+'.parquet'));pd.testing.assert_frame_equal(a[['member_days','member_day_ids','open','high','low','close']],b[['member_days','member_day_ids','open','high','low','close']])
    def test_actual_edges_and_holidays(self):
        self.assertEqual(self.phase['incomplete_edge_buckets'],87);self.assertEqual(self.phase['internal_missing_buckets'],0)
        for path in (OUT/'aligned').glob('*.parquet'):
            f=pd.read_parquet(path);self.assertTrue((np.diff(f.phase_group_id)==1).all())
            self.assertTrue(all(pd.Timestamp(dates[-1])+pd.Timedelta(days=1)==pd.Timestamp(int(ts),unit='s') for dates,ts in zip(f.member_days,f.available_at)))
    def test_synthetic_missing_parent_and_partial_edges(self):
        # Explicit holiday gap is a calendar gap, not a missing required parent.
        calendar=['2020-01-02','2020-01-03','2020-01-06','2020-01-07','2020-01-09','2020-01-10']
        t=[int(pd.Timestamp(d).timestamp()) for d in calendar];f=pd.DataFrame(dict(open_ts=t,close_ts=np.array(t)+3600,open=1.,high=2.,low=.5,close=1.5,eval_mask=True));a=aligned(f,2,calendar,calendar[0]);self.assertEqual(len(a),3)
        missing=f.drop(2);b=aligned(missing,2,calendar,calendar[0]);self.assertEqual(len(b),2);self.assertEqual(bucket_audit(missing,2,calendar,calendar[0])['internal_missing_buckets'],1)
        partial=f.iloc[1:-1];self.assertEqual(bucket_audit(partial,2,calendar,calendar[0])['incomplete_edge_buckets'],2)
    def test_prior_results_preserved(self):
        self.assertEqual(snapshot(),json.loads((OUT/'preserved_before.json').read_text()))
    def test_content_multiset(self):
        a=collections.Counter(canonical_content_hash(p) for p in (V2/'upload_candidate').glob('*.npz'));b=collections.Counter(canonical_content_hash(p) for p in (OUT/'upload_candidate').glob('*.npz'));self.assertEqual(a,b)
    def test_manifest_allowlist_and_no_identifiers(self):
        allowed={'file','sha256'}
        for e in self.manifest['files']:self.assertEqual(set(e),allowed)
        text=json.dumps(self.manifest)
        for info in self.local.values():
            self.assertNotIn(info['symbol'],text);self.assertNotIn(info['source'],text);self.assertNotIn(info['v2_candidate'],text)
        self.assertNotIn('seed',text.lower());self.assertNotIn('salt',text.lower());self.assertNotIn('/Users/',text)
    def test_random_order_and_local_mapping(self):
        self.assertNotEqual([self.local[n]['source'] for n in sorted(self.local)],sorted(v['source'] for v in self.local.values()))
        self.assertNotEqual([self.local[e['file']]['source'] for e in self.manifest['files']],sorted(v['source'] for v in self.local.values()))
        self.assertFalse((OUT/'upload_candidate/sensitive_mapping.json').exists());self.assertEqual((OUT/'private_local/sensitive_mapping.json').stat().st_mode&0o777,0o600)
    def test_schema_and_counts(self):
        counts={str(n):0 for n in (64,128,200,256,300,384)};ends=0
        for p in (OUT/'upload_candidate').glob('*.npz'):
            with np.load(p,allow_pickle=False) as a:
                self.assertEqual(set(a.files),{'features','valid_bits','feature_count','window_ends'});self.assertTrue(all(a[k].dtype.kind not in 'OUS' for k in a.files));ends+=len(a['window_ends'])
                for n in counts:counts[n]+=int((a['window_ends']>=int(n)-1).sum())
        self.assertEqual(ends,986803);self.assertEqual(counts,self.manifest['window_totals_by_length']);self.assertEqual(len(list((OUT/'upload_candidate').iterdir())),280)
    def test_all_multiday_from_new_exports(self):
        count=0
        from ..dataset import channels
        for name,info in self.local.items():
            source=__import__('pathlib').Path(info['source'])
            if source.parent!=OUT/'aligned':continue
            count+=1;f=pd.read_parquet(source);f=f[f.close_ts<1640995200];x,m=channels(f)
            with np.load(OUT/'upload_candidate'/name,allow_pickle=False) as a:
                np.testing.assert_array_equal(x.astype('float16'),a['features']);np.testing.assert_array_equal(np.packbits(m,axis=-1),a['valid_bits'])
        self.assertEqual(count,55)
    def test_loader_detached_from_raw(self):
        for entry in self.manifest['files']:
            p=OUT/'upload_candidate'/entry['file']
            with np.load(p) as d:ends=d['window_ends'][d['window_ends']>=383]
            if len(ends):break
        with patch('pandas.read_parquet',side_effect=AssertionError('Raw input access forbidden')):
            v=training_view(p,int(ends[0]),384,np.random.default_rng(7))
        self.assertEqual(v['input'].shape,(384,33));self.assertTrue((v['input'][~v['visible']]==0).all())
    def test_training_boundary_and_skipped(self):
        self.assertTrue(all(v['last_close_ts']<1640995200 for v in self.local.values()));self.assertEqual(self.result['skipped_v2_unchanged'][0]['rows'],59);self.assertEqual(self.result['skipped_v2_unchanged'][0]['timeframe'],'4d')
    def test_byte_totals(self):
        self.assertEqual(sum(p.stat().st_size for p in (OUT/'upload_candidate').iterdir()),self.result['new_total_bytes']);self.assertEqual(self.result['npz_bytes'],351968601)
if __name__=='__main__':unittest.main()
