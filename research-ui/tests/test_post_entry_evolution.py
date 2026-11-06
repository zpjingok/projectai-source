import copy
import json
import tempfile
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox_http import sandbox_http_server, temporary_directory
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import patch

from post_entry_evolution import project_observation, resolve_link
from schema import validate_structure
from server import Handler, enrich_sample
from store import Store
from tests.test_ma_annotations import make_payload


def rows():
    return [{'time': i, 'open': 100+i, 'high': 102+i, 'low': 99+i, 'close': 101+i,
             'is_complete': True, 'gap_before': False} for i in range(50)]


def payload():
    p = make_payload(rows())
    p.update(purpose='exit', direction='unknown', client_request_id='request-0001',
             exit_review={'judgment_time': None, 'intent': 'hold', 'note': ''},
             post_entry_evolution={'state': 'healthy', 'direction_mode': 'auto', 'linked_entry': None},
             ma_segments=[{'id': 'e', 'period': 3, 'start_time': 25, 'end_time': 35, 'semantic_role': 'post_entry_evolution'},
                          {'id': 'b', 'period': 5, 'start_time': 20, 'end_time': 24, 'semantic_role': 'entry_background'},
                          {'id': 'c', 'period': 10, 'start_time': 20, 'end_time': 24, 'semantic_role': 'entry_background'}])
    return p


def enrich(p):
    return enrich_sample(p, p['dataset_snapshot'])


class PostEntryEvolutionTests(unittest.TestCase):
    def store(self, root):
        store = Store(root, root/'store')
        entry = store.create('entry', 'entry', 'ma')
        index = store._load(); index['next'] = 14; store._save(index)
        target = store.create('observation', 'exit', 'ma')
        self.assertEqual(target['id'], 'STR-V2-0014')
        return store, entry, target

    def test_cutoff_range_independent_labels_and_causal_direction(self):
        p = enrich(payload()); validate_structure(p)
        self.assertEqual(p['direction'], 'long')
        self.assertEqual(p['post_entry_evolution']['overall_range'], {'start_time': 20, 'end_time': 35})
        self.assertEqual(p['post_entry_evolution']['evidence_cutoff'], 35)
        p['direction'] = 'short'; p['post_entry_evolution']['direction_mode'] = 'manual'
        self.assertEqual(enrich(p)['direction'], 'short')
        p = payload(); p['ma_segments'] = p['ma_segments'][:1]
        self.assertEqual(enrich(p)['direction'], 'unknown')

    def test_earlier_point_excludes_future_state_segments_and_values(self):
        p = payload(); p['exit_review']['judgment_time'] = 28
        p['ma_segments'].append({'id': 'future', 'period': 20, 'start_time': 30, 'end_time': 40, 'semantic_role': 'entry_background'})
        a = enrich(p); a.update(id='S-0001', revision=1, strategy_id='STR-V2-0014')
        projection = project_observation(a, p['dataset_snapshot'])
        self.assertEqual(projection['human_review']['state_status'], 'after_cutoff')
        self.assertIsNone(projection['human_review']['state'])
        self.assertEqual(projection['bars'][-1]['time'], 28)
        self.assertNotIn('future', [s['id'] for s in projection['ma_attention']])
        altered = copy.deepcopy(p)
        for bar in altered['dataset_snapshot']['bars'][29:]:
            bar['close'] += 900
        altered['post_entry_evolution']['state'] = 'adverse'
        b = enrich(altered); b.update(id='S-0001', revision=1, strategy_id='STR-V2-0014')
        self.assertEqual(projection, project_observation(b, altered['dataset_snapshot']))
        p['exit_review']['judgment_time'] = 22
        with self.assertRaisesRegex(ValueError, 'include an evolution'):
            enrich(p)

    def test_direction_period_configuration_can_mix_roles_and_staggered_starts(self):
        p = payload(); p['ma_segments'] = [p['ma_segments'][0], p['ma_segments'][1]]
        result = enrich(p)
        self.assertEqual(result['direction'], 'long')
        self.assertEqual(result['post_entry_evolution']['direction_basis']['time'], 24)
        self.assertEqual(result['post_entry_evolution']['direction_basis']['slow_period'], 5)
        p['ma_segments'][1].update(semantic_role='post_entry_evolution', start_time=26, end_time=35)
        result = enrich(p)
        self.assertEqual(result['direction'], 'long')
        self.assertEqual(result['post_entry_evolution']['direction_basis']['time'], 25)
        p['exit_review']['judgment_time'] = 25
        result = enrich(p)
        self.assertEqual(result['direction'], 'unknown')

    def test_store_retry_revisions_indexes_and_legacy_scope(self):
        with temporary_directory() as td:
            store, _, target = self.store(Path(td))
            p = enrich(payload()); saved = store.add_sample(target['id'], p)
            self.assertEqual(store.add_sample(target['id'], p)['id'], saved['id'])
            changed = copy.deepcopy(p); changed['post_entry_evolution']['state'] = 'adverse'
            with self.assertRaisesRegex(ValueError, 'different content'):
                store.add_sample(target['id'], changed)
            self.assertEqual(store.update_sample(target['id'], saved['id'], {})['revision'], 1)
            revised = store.update_sample(target['id'], saved['id'], {'post_entry_evolution': changed['post_entry_evolution']}, expected_revision=1)
            self.assertEqual(revised['revision'], 2)
            folder = Path(target['folder_path']); base = store._machine_dir(store._item(target['id']), 'samples')
            self.assertEqual(json.loads((base/'revisions'/f"{saved['id']}.r000001.json").read_text())['post_entry_evolution']['state'], 'healthy')
            index = json.loads(Path(store.research_contract(target['id'])['paths']['sample_index']['absolute_path']).read_text())['samples'][0]
            self.assertEqual(len(index['automatic_intervals']), 2)
            projection = json.loads((folder/index['post_entry_evolution_evidence_path']).read_text())
            self.assertEqual(projection['human_review']['state'], 'adverse')
            legacy = payload(); legacy.pop('post_entry_evolution')
            with self.assertRaises(ValueError):
                validate_structure(legacy)
            other = store.create('other exit', 'exit', 'ma')
            with self.assertRaisesRegex(ValueError, 'STR-V2-0014'):
                store.add_sample(other['id'], p)

    def test_link_resolves_historical_revision_and_freeze_without_parent_write(self):
        with temporary_directory() as td:
            store, entry, target = self.store(Path(td))
            source_p = make_payload(rows()); source_p['main_judgment_time'] = 24
            source = store.add_sample(entry['id'], enrich(source_p))
            store.update_sample(entry['id'], source['id'], {'direction': 'short'})
            source_path = store._machine_dir(store._item(entry['id']), 'samples')/f"{source['id']}.json"
            before = source_path.read_bytes()
            p = payload(); p['post_entry_evolution']['linked_entry'] = {'strategy_id': entry['id'], 'sample_id': source['id'], 'revision': 1, 'direction': 'short', 'snapshot_path': 'forged'}
            resolved, snapshot = resolve_link(store, target['id'], p)
            self.assertEqual(resolved['post_entry_evolution']['linked_entry']['direction'], 'long')
            self.assertEqual(resolved['post_entry_evolution']['linked_entry']['entry_cutoff'], 24)
            saved = store.add_sample(target['id'], enrich_sample(resolved, snapshot))
            self.assertEqual(saved['direction'], 'long')
            self.assertEqual(source_path.read_bytes(), before)
            self.assertEqual(store.update_sample(target['id'], saved['id'], {})['revision'], 1)
            for link in (None, {**saved['post_entry_evolution']['linked_entry'], 'revision': 2}):
                with self.assertRaisesRegex(ValueError, 'provenance is immutable'):
                    store.update_sample(target['id'], saved['id'], {'post_entry_evolution': {**saved['post_entry_evolution'], 'linked_entry': link}})
            backwards = copy.deepcopy(resolved)
            backwards['post_entry_evolution']['direction_mode'] = 'manual'
            backwards['exit_review']['judgment_time'] = 26
            backwards['post_entry_evolution']['linked_entry']['entry_cutoff'] = 30
            with self.assertRaisesRegex(ValueError, 'cannot precede'):
                enrich_sample(backwards, snapshot)
            backwards['exit_review']['judgment_time'] = None
            with self.assertRaisesRegex(ValueError, 'must start at or after'):
                enrich_sample(backwards, snapshot)
            p['post_entry_evolution']['linked_entry']['revision'] = 999
            with self.assertRaisesRegex(ValueError, 'revision not found'):
                resolve_link(store, target['id'], p)
            p['post_entry_evolution']['linked_entry']['revision'] = 1; p['dataset_id'] = 'other'
            with self.assertRaisesRegex(ValueError, 'dataset_id'):
                resolve_link(store, target['id'], p)

    def test_open_entry_source_preserves_intrabar_information_contract(self):
        with temporary_directory() as td:
            store, entry, target = self.store(Path(td))
            p = make_payload(rows()); p.update(entry_time=24, entry_price_mode='open')
            source = store.add_sample(entry['id'], enrich(p))
            child = payload(); child['post_entry_evolution']['linked_entry'] = {'strategy_id': entry['id'], 'sample_id': source['id'], 'revision': 1}
            result, _ = resolve_link(store, target['id'], child)
            link = result['post_entry_evolution']['linked_entry']
            self.assertEqual(link['entry_cutoff'], 24)
            self.assertEqual(link['entry_price_mode'], 'open')
            self.assertEqual(link['entry_feature_cutoff'], 'previous_completed_bar_plus_open')

    def test_http_linked_post_retry_and_patch_roundtrip(self):
        with temporary_directory() as td:
            store, entry, target = self.store(Path(td))
            source = store.add_sample(entry['id'], enrich(make_payload(rows())))
            class LocalHandler(Handler):
                def log_message(self, *_):
                    pass
            LocalHandler.store = store
            http = sandbox_http_server(LocalHandler)
            worker = threading.Thread(target=http.serve_forever, daemon=True); worker.start()
            def request(method, path, data):
                req = Request(f'http://127.0.0.1:{http.server_port}{path}', data=json.dumps(data).encode(), headers={'Content-Type': 'application/json'}, method=method)
                with urlopen(req) as response:
                    return json.loads(response.read())
            try:
                entry_p = make_payload(rows())
                entry_data = entry_p.pop('dataset_snapshot')
                entry_p['client_request_id'] = 'entry-retry-0001'
                entry_base = f"/api/strategies/{entry['id']}/samples"
                with patch('server._dataset_for_new_sample', return_value=entry_data) as loader:
                    first = request('POST', entry_base, entry_p)['sample']
                    self.assertEqual(loader.call_count, 1)
                # Simulate a lost response followed by a live feed change:
                # retry must use the first persisted frozen market view.
                with patch('server._dataset_for_new_sample', side_effect=AssertionError('live feed must not be loaded for retry')):
                    self.assertEqual(request('POST', entry_base, entry_p)['sample']['id'], first['id'])
                ordinary = {k: v for k, v in entry_p.items() if k != 'client_request_id'}
                with patch('server._dataset_for_new_sample', return_value=entry_data):
                    normal_a = request('POST', entry_base, ordinary)['sample']
                    normal_b = request('POST', entry_base, ordinary)['sample']
                    self.assertNotEqual(normal_a['id'], normal_b['id'])
                independent = payload(); independent.pop('dataset_snapshot')
                independent['client_request_id'] = 'independent-retry-0001'
                observation_base = f"/api/strategies/{target['id']}/samples"
                with patch('server._dataset_for_new_sample', return_value=entry_data):
                    independent_saved = request('POST', observation_base, independent)['sample']
                with patch('server._dataset_for_new_sample', side_effect=AssertionError('retry must use saved snapshot')):
                    self.assertEqual(request('POST', observation_base, independent)['sample']['id'], independent_saved['id'])
                    with self.assertRaises(HTTPError) as conflict:
                        request('POST', observation_base, {**independent, 'context_note': 'changed background note'})
                    self.assertEqual(conflict.exception.code, 409)
                p = payload(); p.pop('dataset_snapshot')
                p['post_entry_evolution']['linked_entry'] = {'strategy_id': entry['id'], 'sample_id': source['id'], 'revision': 1}
                base = f"/api/strategies/{target['id']}/samples"
                saved = request('POST', base, p)['sample']
                self.assertEqual(request('POST', base, p)['sample']['id'], saved['id'])
                update = {k: saved[k] for k in ('post_entry_evolution', 'ma_segments', 'direction', 'exit_review')}
                update['expected_revision'] = 1
                self.assertEqual(request('PATCH', base+'/'+saved['id'], update)['sample']['revision'], 1)
            finally:
                http.shutdown(); http.server_close(); worker.join()


if __name__ == '__main__':
    unittest.main()
