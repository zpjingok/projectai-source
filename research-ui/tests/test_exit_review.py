import copy, json, os, subprocess, tempfile, unittest
from pathlib import Path
from exit_review import project_exit_evidence
from schema import validate_structure
from server import enrich_sample
from store import Store
from tests.test_ma_annotations import make_rows, make_payload

class ExitReviewTests(unittest.TestCase):
    def payload(self, rows=None):
        rows = rows or make_rows()
        p = make_payload(rows)
        p.update(purpose='exit', ma_segments=[], exit_review={'judgment_time':3,'intent':None,'note':''})
        return p
    def enrich(self,p,rows):
        return enrich_sample(p, {'dataset_id':p['dataset_id'],'contract_id':p['contract_id'],'timeframe':p['timeframe'],'bars':rows})
    def test_four_intents_null_direction_and_just_point(self):
        rows=make_rows()
        for direction in ('long','short'):
            for intent in (None,'hold','reduce','exit','unsure'):
                p=self.payload(rows);p['direction']=direction;p['exit_review']['intent']=intent
                out=self.enrich(p,rows);validate_structure(out)
                self.assertEqual(out['exit_review']['intent'],intent)
                self.assertIsNone(out['entry_time']);self.assertIsNone(out['exit_time'])
        p=self.payload(rows);p['exit_review']['judgment_time']=None
        with self.assertRaises(ValueError): validate_structure(self.enrich(p,rows))
    def test_validation(self):
        rows=make_rows(); p=self.payload(rows)
        for change in ({'judgment_time':999,'intent':None,'note':''},{'judgment_time':3,'intent':'bad','note':''},{'judgment_time':3,'intent':None,'note':'','derived':1}):
            p['exit_review']=change
            with self.assertRaises(ValueError): self.enrich(p,rows)
        p=self.payload(rows);p['purpose']='entry'
        with self.assertRaises(ValueError): self.enrich(p,rows)
        for bad in (None,float('nan'),float('inf'),True):
            rows=make_rows();rows[3]['close']=bad
            with self.assertRaises(ValueError): self.enrich(self.payload(rows),rows)
        rows=make_rows();rows[3]['is_complete']=False
        with self.assertRaises(ValueError): self.enrich(self.payload(rows),rows)
    def test_projection_future_independence(self):
        rows=make_rows();p=self.payload(rows);p['ma_segments']=[{'id':'x','period':3,'start_time':2,'end_time':6,'note':'future note','research_points':[{'time':3,'value':999}]}]
        out=self.enrich(p,rows);out.update(id='S-0001',revision=1,snapshot_path='snapshot',note='用户样本说明',research_meta={'event_id':'event-1'})
        a=project_exit_evidence(out,{'bars':rows})
        self.assertEqual([x['time'] for x in a['ma_attention'][0]['research_points']],[2,3])
        self.assertEqual(a['human_annotations']['sample_note'],'用户样本说明');self.assertEqual(a['human_annotations']['event_id'],'event-1');self.assertNotIn('note',a['ma_attention'][0]);self.assertEqual(a['human_annotations']['segments'][0]['note'],'future note');self.assertEqual(a['human_annotations']['status'],'user_statement_not_machine_evidence');self.assertNotEqual(a['ma_attention'][0]['research_points'][-1]['value'],999)
        later=copy.deepcopy(rows);later[5]['close']+=100
        q=self.enrich(p,later);q.update(id='S-0001',revision=1,snapshot_path='snapshot',note='用户样本说明',research_meta={'event_id':'event-1'})
        self.assertEqual(a,project_exit_evidence(q,{'bars':later}))
        out['exit_review']['judgment_time']=None
        pending=project_exit_evidence(out,{'bars':rows});self.assertEqual(pending['status'],'pending');self.assertEqual(pending['bars'],[])
    def test_store_restart_and_clear(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);store=Store(root,root/'store');st=store.create('离场','exit','ma'); rows=make_rows()
            p=self.enrich(self.payload(rows),rows);saved=store.add_sample(st['id'],p)
            index=json.loads(Path(store.research_contract(st['id'])['paths']['sample_index']['absolute_path']).read_text())
            projection_path=Path(st['folder_path'])/index['samples'][0]['exit_review_evidence_path']; projection=json.loads(projection_path.read_text())
            revision_one=projection_path.read_bytes()
            self.assertEqual(projection['cutoff'],3);self.assertEqual(projection['source_revision'],1);self.assertEqual(projection['direction'],'long');self.assertEqual(projection['timeframe'],'1d');self.assertTrue(projection['evidence_id'].startswith('exit-review-evidence:'))
            from saved_annotation_geometry import build_saved_annotation_geometry
            from snapshot_resolver import load_verified_snapshot
            _, frozen = load_verified_snapshot(root, Path(st['folder_path']), saved)
            geometry=build_saved_annotation_geometry(saved,frozen)
            self.assertEqual(geometry['geometry']['exit_review']['judgment_time'],3)
            self.assertTrue(any(bar['time']==3 for window in geometry['dependencies'] for bar in window['bars']))
            reopened=Store(root,root/'store');self.assertEqual(reopened.samples(st['id'])[0]['exit_review'],saved['exit_review'])
            self.assertEqual(reopened.update_sample(st['id'],saved['id'],{})['revision'],1)
            from snapshot_resolver import load_verified_snapshot
            _, snapshot = load_verified_snapshot(root, Path(st['folder_path']), saved)
            self.assertEqual(reopened.update_sample(st['id'],saved['id'],enrich_sample(saved,snapshot))['revision'],1)
            changed=reopened.update_sample(st['id'],saved['id'],{'exit_review':{'judgment_time':None,'intent':'hold','note':''},'ma_segments':[{'id':'x','period':3,'start_time':3,'end_time':4}]})
            self.assertEqual(changed['revision'],2)
            index=json.loads(Path(reopened.research_contract(st['id'])['paths']['sample_index']['absolute_path']).read_text())
            projection=json.loads((Path(st['folder_path'])/index['samples'][0]['exit_review_evidence_path']).read_text())
            self.assertEqual(projection['status'],'pending');self.assertEqual(projection['source_revision'],2)
            self.assertTrue(projection_path.name.endswith('.r000001.json'));self.assertEqual(projection_path.read_bytes(),revision_one)
            self.assertTrue(index['samples'][0]['exit_review_evidence_path'].endswith('.r000002.json'))
            basis=json.loads(Path(reopened.research_contract(st['id'])['paths']['research_basis']['absolute_path']).read_text())
            self.assertEqual(basis['sample_refs'][0]['exit_review_evidence_path'],index['samples'][0]['exit_review_evidence_path'])

    def test_legacy_ui_payload_roundtrip_does_not_create_revision(self):
        project = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);store=Store(root,root/'store');st=store.create('旧离场','exit','ma');rows=make_rows()
            seed=self.payload(rows);seed['ma_segments']=[{'id':'old','period':3,'start_time':3,'end_time':5,'note':'原备注'}];seed.update(id='S-0001',strategy_id=st['id'],outcome='pending',note='')
            input_path=root/'input.json';output_path=root/'payload.json'
            def serialize(sample):
                input_path.write_text(json.dumps(sample),encoding='utf-8')
                env={**os.environ,'EXIT_ROUNDTRIP_INPUT':str(input_path),'EXIT_ROUNDTRIP_OUTPUT':str(output_path)}
                subprocess.run(['node','research-ui/tests/test_frontend.cjs'],cwd=project,env=env,check=True,capture_output=True,text=True)
                return json.loads(output_path.read_text())
            raw=serialize(seed);raw['purpose']='exit';raw['research_object']='ma';raw['focus_ma_periods']=[];raw['ma_segments'][0].pop('semantic_role')
            saved=store.add_sample(st['id'],self.enrich(raw,rows))
            self.assertNotIn('semantic_role',saved['ma_segments'][0])
            ui_patch=serialize(saved);self.assertEqual(ui_patch['ma_segments'][0]['semantic_role'],'unclassified')
            from snapshot_resolver import load_verified_snapshot
            _,snapshot=load_verified_snapshot(root,Path(st['folder_path']),saved)
            merged={**saved,**ui_patch}
            revised=store.update_sample(st['id'],saved['id'],enrich_sample(merged,snapshot))
            self.assertEqual(revised['revision'],1, [(k,saved.get(k),revised.get(k)) for k in set(saved)|set(revised) if saved.get(k)!=revised.get(k)])
            self.assertNotIn('semantic_role',revised['ma_segments'][0])
            ui_patch['ma_segments'][0]['note']='修改后的备注'
            revised=store.update_sample(st['id'],saved['id'],enrich_sample({**saved,**ui_patch},snapshot))
            self.assertEqual(revised['revision'],2)

if __name__=='__main__':unittest.main()
