import copy, json, os, subprocess, tempfile, unittest
from pathlib import Path
from exit_review import project_exit_evidence
from schema import validate_structure
from server import enrich_sample
from store import Store
from tests.test_ma_annotations import make_rows, make_payload


def make_many_rows(n=50):
    return [
        {"time": i, "source_time": f"2026-01-01T{i:02d}:00:00+08:00", "open": 100.0 + i, "high": 102.0 + i,
         "low": 98.0 + i, "close": 100.0 + i, "is_complete": True,
         "gap_before": False}
        for i in range(n)
    ]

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

    def test_warning_type_and_exit_semantic_roles(self):
        rows = make_rows()
        p = self.payload(rows)
        for wt in ('slowdown', 'sprint', 'none', 'other'):
            p['exit_review']['warning_type'] = wt
            out = self.enrich(p, rows)
            self.assertEqual(out['exit_review']['warning_type'], wt)
        p['exit_review']['warning_type'] = 'invalid_type'
        with self.assertRaises(ValueError):
            self.enrich(p, rows)

        # Exit roles in exit purpose
        many_rows = make_many_rows(50)
        p = self.payload(many_rows)
        p['exit_review']['judgment_time'] = 30
        p['ma_segments'] = [
            {'id': 'w', 'period': 20, 'start_time': 22, 'end_time': 28, 'semantic_role': 'exit_warning'},
            {'id': 't', 'period': 5, 'start_time': 25, 'end_time': 30, 'semantic_role': 'exit_trigger'},
            {'id': 'r', 'period': 20, 'start_time': 20, 'end_time': 25, 'semantic_role': 'exit_reference_leg'},
        ]
        out = self.enrich(p, many_rows)
        self.assertEqual([x['semantic_role'] for x in out['ma_segments']], ['exit_warning', 'exit_trigger', 'exit_reference_leg'])

        # Cross-purpose rejection: exit roles in entry purpose
        p_entry = copy.deepcopy(p)
        p_entry['purpose'] = 'entry'
        p_entry.pop('exit_review')
        p_entry['main_judgment_time'] = 28
        with self.assertRaises(ValueError):
            self.enrich(p_entry, many_rows)

        # Cross-purpose rejection: entry roles in exit purpose
        p_bad_exit = self.payload(many_rows)
        p_bad_exit['exit_review']['judgment_time'] = 30
        p_bad_exit['ma_segments'] = [{'id': 'tc', 'period': 20, 'start_time': 22, 'end_time': 28, 'semantic_role': 'trend_context'}]
        with self.assertRaises(ValueError):
            self.enrich(p_bad_exit, many_rows)

    def test_s_anchor_and_linked_entry_validation(self):
        rows = make_rows()
        p = self.payload(rows)
        # Valid anchor
        p['exit_review']['s_anchor'] = {'time': 2, 's_period': 20, 'source': 'manual', 'linked_entry': None}
        out = self.enrich(p, rows)
        self.assertEqual(out['exit_review']['s_anchor']['time'], 2)
        self.assertEqual(out['exit_review']['s_anchor']['s_period'], 20)

        # Anchor later than judgment_time
        p['exit_review']['s_anchor']['time'] = 5
        with self.assertRaisesRegex(ValueError, "earlier than or equal"):
            self.enrich(p, rows)

        # Anchor time missing from bars
        p['exit_review']['s_anchor']['time'] = 999
        with self.assertRaisesRegex(ValueError, "real bar"):
            self.enrich(p, rows)

        # Incomplete anchor bar
        rows_inc = copy.deepcopy(rows)
        rows_inc[2]['is_complete'] = False
        p['exit_review']['s_anchor']['time'] = 2
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.enrich(p, rows_inc)

        # Linked entry contract / timeframe mismatch
        p['exit_review']['s_anchor'] = {
            'time': 2, 's_period': 20, 'source': 'linked_entry',
            'linked_entry': {'strategy_id': 'STR-V2-0012', 'sample_id': 'S-0001', 'revision': 1, 'contract_id': 'different_contract', 'timeframe': '1d'}
        }
        with self.assertRaisesRegex(ValueError, "contract_id"):
            self.enrich(p, rows)

    def test_exit_measurements_causality_and_synthetic(self):
        # Build synthetic 70 bars with steep pre-leg, pullback, gentle post-leg
        bars = []
        price = 100.0
        # Bars 0-25: steep upward trend (+2.0 per bar)
        for i in range(26):
            price += 2.0
            bars.append({'time': i, 'open': price - 1.0, 'high': price + 1.5, 'low': price - 1.5, 'close': price, 'is_complete': True, 'gap_before': False})
        # Bars 26-32: pullback (-1.0 per bar)
        for i in range(26, 33):
            price -= 1.0
            bars.append({'time': i, 'open': price + 0.5, 'high': price + 1.0, 'low': price - 1.0, 'close': price, 'is_complete': True, 'gap_before': False})
        # Bars 33-50: gentle resumption (+0.5 per bar)
        for i in range(33, 51):
            price += 0.5
            bars.append({'time': i, 'open': price - 0.3, 'high': price + 0.8, 'low': price - 0.8, 'close': price, 'is_complete': True, 'gap_before': False})
        # Bars 51-65: future bars that should NOT affect measurements
        for i in range(51, 66):
            price += (5.0 if i % 2 == 0 else -4.0)
            bars.append({'time': i, 'open': price - 2.0, 'high': price + 3.0, 'low': price - 3.0, 'close': price, 'is_complete': True, 'gap_before': False})

        sample = {
            'id': 'S-SYNTH', 'strategy_id': 'STR-V2-0014', 'revision': 1, 'purpose': 'exit', 'research_object': 'ma',
            'direction': 'long', 'contract_id': 'tianqin:TEST', 'timeframe': '1d', 'dataset_id': 'D-TEST',
            'exit_review': {
                'judgment_time': 50,
                'intent': 'exit',
                'warning_type': 'slowdown',
                's_anchor': {'time': 33, 's_period': 20, 'source': 'manual', 'linked_entry': None},
                'looked_at': ['ma20.slope_mean'],
                'note': '减缓离场'
            },
            'ma_segments': [
                {'id': 'w1', 'period': 20, 'start_time': 33, 'end_time': 50, 'semantic_role': 'exit_warning', 'research_points': [{'time': i, 'value': 100} for i in range(33, 51)]},
                {'id': 'w2', 'period': 35, 'start_time': 33, 'end_time': 50, 'semantic_role': 'exit_warning', 'research_points': [{'time': i, 'value': 100} for i in range(33, 51)]},
                {'id': 't1', 'period': 5, 'start_time': 45, 'end_time': 50, 'semantic_role': 'exit_trigger', 'research_points': [{'time': i, 'value': 100} for i in range(45, 51)]},
            ]
        }

        from exit_measurements import compute_exit_measurements
        res1 = compute_exit_measurements(sample, bars)
        self.assertEqual(res1['status'], 'ready')
        self.assertEqual(res1['reference_leg']['status'], 'ready')
        self.assertEqual(res1['posterior_leg']['status'], 'ready')
        self.assertEqual(res1['posterior_leg']['bars'], 50 - 33 + 1)

        # Check slope_mean ratio < 1.0 (since post leg slope +0.5 is gentler than pre leg +2.0)
        slope_item = next((it for it in res1['items'] if it['id'] == 'ma20.slope_mean'), None)
        self.assertIsNotNone(slope_item)
        self.assertIsNotNone(slope_item['ratio'])
        self.assertLess(slope_item['ratio'], 1.0, f"slope ratio should be < 1.0, got {slope_item['ratio']}")

        # Future independence: modify future bars (index 51 onwards)
        future_modified = copy.deepcopy(bars)
        for i in range(51, 66):
            future_modified[i]['close'] += 1000.0
            future_modified[i]['high'] += 1000.0
        res2 = compute_exit_measurements(sample, future_modified)
        self.assertEqual(res1, res2, "measurements must strictly ignore future bars")

    def test_refresh_research_sample_index_exit_fields(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = Store(root, root / 'store')
            st = store.create('离场MA完整测试', 'exit', 'ma')
            rows = make_many_rows(50)
            p = self.payload(rows)
            p['exit_review'] = {
                'judgment_time': 28,
                'intent': 'hold',
                'warning_type': 'slowdown',
                's_anchor': {'time': 25, 's_period': 20, 'source': 'manual', 'linked_entry': None},
                'looked_at': ['ma20.slope_mean'],
                'note': '继续持有测试'
            }
            p['research_meta'] = {'event_id': 'evt-101'}
            p['ma_segments'] = [
                {'id': 'w', 'period': 20, 'start_time': 22, 'end_time': 28, 'semantic_role': 'exit_warning'}
            ]
            saved = store.add_sample(st['id'], self.enrich(p, rows))
            refresh_res = store.refresh_research(st['id'])
            self.assertTrue(refresh_res['refreshed'])

            index = json.loads(Path(store.research_contract(st['id'])['paths']['sample_index']['absolute_path']).read_text())
            sample_row = index['samples'][0]
            self.assertEqual(sample_row['warning_type'], 'slowdown')
            self.assertEqual(sample_row['intent'], 'hold')
            self.assertEqual(sample_row['s_anchor'], {'time': 25, 's_period': 20})
            self.assertEqual(sample_row['event_id'], 'evt-101')
            self.assertEqual(sample_row['looked_at'], ['ma20.slope_mean'])
            self.assertIn('measurements_summary', sample_row)
            self.assertIn('items_count', sample_row['measurements_summary'])

            projection_path = Path(st['folder_path']) / sample_row['exit_review_evidence_path']
            projection = json.loads(projection_path.read_text())
            self.assertEqual(projection['schema'], 'exit-review-evidence/v2')
            self.assertIn('measurements', projection)
            self.assertEqual(projection['human_review']['warning_type'], 'slowdown')
            self.assertEqual(projection['human_review']['looked_at'], ['ma20.slope_mean'])

if __name__=='__main__':unittest.main()
